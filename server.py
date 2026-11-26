"""Headless FastAPI server and WebSocket voice interface for Durga Telugu AI Agent."""

from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from contextlib import asynccontextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import time
from typing import Any

for _env_key in (
    "HF_HUB_OFFLINE",
    "TRANSFORMERS_OFFLINE",
    "HF_HUB_DISABLE_TELEMETRY",
    "DO_NOT_TRACK",
):
    os.environ[_env_key] = "1"

import psutil
from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import CFG, ROOT
from app.dialogue import Session
from app.storage import Repository
from app.web_voice import (
    ModelRegistry,
    WebVoiceSession,
    bridge_queue_sender,
    pcm16_bytes_to_wav,
)


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(ROOT / ".env")

WEB_DIR = ROOT / "web"
SAMPLES_DIR = ROOT / "artifacts" / "voice_samples"


class RateLimiter:
    """In-memory sliding-window rate limiter keyed by client IP."""

    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        bucket = self._hits[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(now)
        return True


class TokenManager:
    """Constant-time access token check and HMAC-signed short-lived session tickets."""

    def __init__(self, access_token: str, ttl_seconds: int = 28800):
        self.access_token = access_token
        self.ttl_seconds = ttl_seconds
        self._signing_key = hashlib.sha256(
            (access_token + ":" + secrets.token_hex(16)).encode("utf8")
        ).digest()

    def verify_access_token(self, candidate: str | None) -> bool:
        if not candidate or not self.access_token:
            return False
        return hmac.compare_digest(candidate.encode("utf8"), self.access_token.encode("utf8"))

    def issue_session_token(self) -> str:
        exp = str(int(time.time()) + self.ttl_seconds)
        nonce = secrets.token_urlsafe(12)
        payload = f"{exp}.{nonce}"
        sig = hmac.new(self._signing_key, payload.encode("utf8"), hashlib.sha256).hexdigest()
        return f"{payload}.{sig}"

    def verify_session_token(self, token: str | None) -> bool:
        if not token:
            return False
        parts = token.split(".")
        if len(parts) != 3:
            return False
        exp_str, nonce, sig = parts
        if not exp_str.isdigit() or int(exp_str) < int(time.time()):
            return False
        payload = f"{exp_str}.{nonce}"
        expected = hmac.new(self._signing_key, payload.encode("utf8"), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)

    def verify_any(self, token: str | None) -> bool:
        return self.verify_access_token(token) or self.verify_session_token(token)


class LoginRequest(BaseModel):
    token: str = Field(..., min_length=1, max_length=512)


class PreviewRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=200)
    speed: float = Field(default=CFG["speed"], ge=0.7, le=1.4)


def _client_ip(request: Request | WebSocket) -> str:
    client_host = request.client.host if request.client else "unknown"
    # Trust X-Forwarded-For only when behind loopback reverse proxy or cloudflared
    if client_host in ("127.0.0.1", "::1"):
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return client_host


def create_app(
    registry: ModelRegistry | None = None,
    repo: Repository | None = None,
    access_token: str | None = None,
    warmup: bool | None = None,
) -> FastAPI:
    effective_token = access_token or os.environ.get("DURGA_ACCESS_TOKEN", "").strip()
    if not effective_token:
        effective_token = secrets.token_urlsafe(32)
        print(
            f"[DURGA] DURGA_ACCESS_TOKEN not set. Generated ephemeral token: {effective_token}",
            flush=True,
        )

    data_dir = os.environ.get("DURGA_DATA_DIR", "").strip() or None
    effective_repo = repo or Repository(data_dir)
    effective_registry = registry or ModelRegistry()
    tokens = TokenManager(effective_token)
    secure_cookies = os.environ.get("DURGA_SECURE_COOKIES", "0") == "1"
    do_warmup = (
        warmup if warmup is not None else os.environ.get("DURGA_WARMUP", "1") == "1"
    )
    allowed_origins = [
        o.strip()
        for o in os.environ.get("DURGA_ALLOWED_ORIGINS", "").split(",")
        if o.strip()
    ]

    login_limiter = RateLimiter(max_requests=10, window_seconds=60)
    api_limiter = RateLimiter(max_requests=60, window_seconds=60)
    ws_limiter = RateLimiter(max_requests=10, window_seconds=60)
    active_lock = asyncio.Lock()
    state = {"active_session": False}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if do_warmup:
            await asyncio.to_thread(effective_registry.warm_up)
        yield

    app = FastAPI(
        title="Devi Telugu Recruitment Voice Agent",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    if allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=allowed_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST"],
            allow_headers=["Authorization", "Content-Type"],
        )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def _extract_token(request: Request) -> str | None:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            return auth_header[7:].strip()
        return request.cookies.get("durga_session")

    def require_auth(request: Request) -> None:
        if not api_limiter.allow(_client_ip(request)):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded",
            )
        if not tokens.verify_any(_extract_token(request)):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
            )

    @app.get("/health")
    @app.get("/healthz")
    async def health():
        return {
            "status": "ok",
            "active_session": state["active_session"],
            "models_ready": effective_registry.models_ready,
        }

    @app.post("/api/auth/login")
    async def login(body: LoginRequest, request: Request, response: Response):
        if not login_limiter.allow(_client_ip(request)):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many login attempts",
            )
        if not tokens.verify_access_token(body.token.strip()):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid access token",
            )
        session_token = tokens.issue_session_token()
        response.set_cookie(
            key="durga_session",
            value=session_token,
            httponly=True,
            samesite="strict",
            secure=secure_cookies,
            max_age=tokens.ttl_seconds,
            path="/",
        )
        return {"authenticated": True, "ws_token": session_token}

    @app.post("/api/auth/logout")
    async def logout(response: Response):
        response.delete_cookie("durga_session", path="/")
        return {"authenticated": False}

    @app.get("/api/auth/check")
    async def auth_check(request: Request):
        return {"authenticated": tokens.verify_any(_extract_token(request))}

    @app.get("/api/status", dependencies=[Depends(require_auth)])
    async def api_status():
        proc = psutil.Process()
        samples = (
            sorted(p.name for p in SAMPLES_DIR.glob("*.wav"))
            if SAMPLES_DIR.is_dir()
            else []
        )
        return {
            "stt_model": CFG["stt"],
            "supported_stt_models": ["vosk", "base", "tiny", "telugu-small"],
            "speed": CFG["speed"],
            "concurrent_conversations": CFG["concurrent_conversations"],
            "active_session": state["active_session"],
            "models_ready": effective_registry.models_ready,
            "warmup_seconds": effective_registry.warmup_seconds,
            "cpu_percent": round(psutil.cpu_percent(), 1),
            "rss_mb": round(proc.memory_info().rss / 1e6, 1),
            "available_gb": round(psutil.virtual_memory().available / 1e9, 2),
            "samples": samples,
        }

    @app.post("/api/preview", dependencies=[Depends(require_auth)])
    async def api_preview(body: PreviewRequest):
        try:
            waveform, rate, _ = await asyncio.to_thread(
                effective_registry.render_tts, body.text, body.speed, False
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        wav_bytes = pcm16_bytes_to_wav(waveform, rate)
        return Response(content=wav_bytes, media_type="audio/wav")

    @app.get("/api/samples/{filename}", dependencies=[Depends(require_auth)])
    async def api_sample(filename: str):
        if (
            "/" in filename
            or "\\" in filename
            or ".." in filename
            or not filename.endswith(".wav")
        ):
            raise HTTPException(status_code=400, detail="Invalid sample name")
        target = (SAMPLES_DIR / filename).resolve()
        if not target.is_file() or target.parent != SAMPLES_DIR.resolve():
            raise HTTPException(status_code=404, detail="Sample not found")
        return FileResponse(target, media_type="audio/wav")

    @app.websocket("/ws/voice")
    async def ws_voice(websocket: WebSocket):
        ip = _client_ip(websocket)
        if not ws_limiter.allow(ip):
            await websocket.close(code=4429, reason="Rate limit exceeded")
            return

        if allowed_origins:
            origin = websocket.headers.get("origin")
            if origin and origin not in allowed_origins:
                await websocket.close(code=4003, reason="Origin not allowed")
                return

        candidate_token = websocket.query_params.get("token") or websocket.cookies.get(
            "durga_session"
        )
        if not tokens.verify_any(candidate_token):
            await websocket.close(code=4001, reason="Unauthorized")
            return

        if active_lock.locked():
            await websocket.close(
                code=4009, reason="Only one active voice conversation is supported"
            )
            return

        requested_model = websocket.query_params.get("model") or CFG["stt"]
        if requested_model not in ("vosk", "base", "tiny", "telugu-small"):
            await websocket.close(code=4002, reason="Unsupported STT model")
            return
        try:
            requested_speed = float(websocket.query_params.get("speed", CFG["speed"]))
        except ValueError:
            requested_speed = float(CFG["speed"])
        requested_speed = max(0.7, min(1.4, requested_speed))

        async with active_lock:
            state["active_session"] = True
            await websocket.accept()
            loop = asyncio.get_running_loop()
            outgoing: asyncio.Queue[tuple[str, Any]] = asyncio.Queue(maxsize=256)

            def enqueue_json(payload: dict[str, Any]) -> None:
                def _put():
                    if outgoing.full():
                        try:
                            outgoing.get_nowait()
                        except asyncio.QueueEmpty:
                            pass
                    try:
                        outgoing.put_nowait(("json", payload))
                    except asyncio.QueueFull:
                        pass

                loop.call_soon_threadsafe(_put)

            def enqueue_bytes(data: bytes) -> None:
                def _put():
                    if not outgoing.full():
                        try:
                            outgoing.put_nowait(("bytes", data))
                        except asyncio.QueueFull:
                            pass

                loop.call_soon_threadsafe(_put)

            dialogue_session = Session(effective_repo)
            bridge = WebVoiceSession(
                session=dialogue_session,
                registry=effective_registry,
                send_json=enqueue_json,
                send_bytes=enqueue_bytes,
                model_name=requested_model,
                speed=requested_speed,
            )
            sender_task = asyncio.create_task(bridge_queue_sender(websocket, outgoing))
            bridge.start()

            try:
                while True:
                    message = await websocket.receive()
                    if message.get("type") == "websocket.disconnect":
                        break
                    if "bytes" in message and message["bytes"] is not None:
                        raw = message["bytes"]
                        if len(raw) > 65536:
                            await websocket.close(code=1009, reason="Frame too large")
                            break
                        bridge.push_pcm16(raw)
                    elif "text" in message and message["text"] is not None:
                        try:
                            cmd = json.loads(message["text"])
                        except json.JSONDecodeError:
                            continue
                        kind = cmd.get("type")
                        if kind == "text":
                            bridge.push_text(str(cmd.get("text", ""))[:500])
                        elif kind == "pause":
                            bridge.set_paused(bool(cmd.get("paused", False)))
                        elif kind == "stop":
                            bridge.close()
                            break
                        elif kind == "ping":
                            enqueue_json({"type": "pong"})
            except WebSocketDisconnect:
                pass
            finally:
                bridge.close()
                await outgoing.put(("close", None))
                try:
                    await sender_task
                except Exception:
                    pass
                state["active_session"] = False

    if WEB_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    @app.get("/")
    async def index():
        index_file = WEB_DIR / "index.html"
        if not index_file.is_file():
            return JSONResponse({"status": "ok", "ui": "not installed"})
        return FileResponse(index_file)

    app.state.registry = effective_registry
    app.state.repo = effective_repo
    app.state.tokens = tokens
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    host = os.environ.get("DURGA_HOST", "127.0.0.1")
    port = int(os.environ.get("DURGA_PORT", "8000"))
    uvicorn.run(app, host=host, port=port, log_level="info")
