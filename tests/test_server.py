import json
import socket
import sys
import time
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.storage import Repository
from app.web_voice import ModelRegistry
from server import create_app


class StubVoice:
    rate = 24000

    def __init__(self):
        self.calls = []

    def render(self, text, speed=None, cache=False):
        self.calls.append((text, speed, cache))
        # 0.4s of audio so interruption tests can catch playback mid-stream
        return np.full(9600, 0.05, dtype=np.float32)


class StubSTT:
    def __init__(self, script=None):
        self.script = list(script or [])
        self.confidence = 0.95
        self.reliable = True

    def transcribe(self, audio):
        if not len(audio) or float(np.max(np.abs(audio))) < 1e-4:
            return ""
        return self.script.pop(0) if self.script else "అవును"


class StubVAD:
    def speech(self, frame):
        return float(np.max(np.abs(frame))) > 0.2


@pytest.fixture
def server_ctx(tmp_path):
    script = [
        "కమిషన్ ఎంత",
        "పార్ట్ టైమ్",
        "yes",
        "అవును",
        "name: కల్పన, mobile: 9000000000, city: వరంగల్, education: డిగ్రీ, occupation: ఉద్యోగం, time: tomorrow 6pm",
        "yes",
        "yes",
        "yes",
    ]
    registry = ModelRegistry(
        voice_factory=StubVoice,
        stt_factory=lambda _name: StubSTT(script),
        vad_factory=StubVAD,
    )
    repo = Repository(tmp_path)
    token = "test-access-token-32-chars-minimum"
    app = create_app(registry=registry, repo=repo, access_token=token, warmup=True)
    with TestClient(app) as client:
        yield client, token, repo, registry


def test_health_is_minimal_and_unauthenticated(server_ctx):
    client, _, _, _ = server_ctx
    for path in ("/health", "/healthz"):
        res = client.get(path)
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "ok"
        assert set(body.keys()) == {"status", "active_session", "models_ready"}
        assert body["models_ready"] is True


def test_unauthenticated_endpoints_blocked(server_ctx):
    client, _, _, _ = server_ctx
    assert client.get("/api/status").status_code == 401
    assert client.post("/api/preview", json={"text": "నమస్కారం"}).status_code == 401
    assert client.get("/api/samples/greeting.wav").status_code == 401
    with pytest.raises(Exception):
        with client.websocket_connect("/ws/voice"):
            pass


def test_login_cookie_and_bearer_auth(server_ctx):
    client, token, _, _ = server_ctx
    assert client.post("/api/auth/login", json={"token": "wrong"}).status_code == 401
    res = client.post("/api/auth/login", json={"token": token})
    assert res.status_code == 200
    assert res.json()["authenticated"] is True
    assert "durga_session" in res.cookies

    status_res = client.get("/api/status")
    assert status_res.status_code == 200
    assert status_res.json()["concurrent_conversations"] == 1

    bearer_res = client.get(
        "/api/status", headers={"Authorization": f"Bearer {token}"}
    )
    assert bearer_res.status_code == 200


def test_rate_limiting_on_login(server_ctx):
    client, _, _, _ = server_ctx
    codes = [
        client.post("/api/auth/login", json={"token": "bad"}).status_code
        for _ in range(11)
    ]
    assert codes[-1] == 429


def test_preview_rejects_markup_and_does_not_cache(server_ctx):
    client, token, _, registry = server_ctx
    headers = {"Authorization": f"Bearer {token}"}
    bad = client.post("/api/preview", json={"text": "<script>"}, headers=headers)
    assert bad.status_code == 400

    ok = client.post(
        "/api/preview", json={"text": "నమస్కారమండి!"}, headers=headers
    )
    assert ok.status_code == 200
    assert ok.headers["content-type"] == "audio/wav"
    assert ok.content[:4] == b"RIFF"
    assert registry.get_voice().calls[-1][2] is False


def test_websocket_synthetic_conversation_and_extraction(server_ctx):
    client, token, repo, _ = server_ctx

    def recv_until_audio_end(ws):
        audio_bytes = 0
        events = []
        while True:
            msg = ws.receive()
            if msg.get("bytes"):
                audio_bytes += len(msg["bytes"])
            elif msg.get("text"):
                data = json.loads(msg["text"])
                events.append(data)
                if data.get("type") in ("audio_end", "error"):
                    return audio_bytes, events
                if data.get("type") == "status" and data.get("status") == "Ended":
                    return audio_bytes, events

    with client.websocket_connect(f"/ws/voice?token={token}") as ws:
        intro_bytes, intro_events = recv_until_audio_end(ws)
        assert intro_bytes > 0
        assert any(e.get("type") == "transcript" and e.get("role") == "durga" for e in intro_events)

        # Turn 1: Voice audio (16kHz PCM16 voiced + trailing silence) -> triggers StubSTT[0] = "కమిషన్ ఎంత"
        voiced = (np.full(512 * 5, 0.5, dtype=np.float32) * 32767).astype("<i2").tobytes()
        silence = np.zeros(512 * 25, dtype="<i2").tobytes()
        ws.send_bytes(voiced + silence)
        faq_bytes, faq_events = recv_until_audio_end(ws)
        assert faq_bytes > 0
        states = [e for e in faq_events if e.get("type") == "state"]
        assert states and states[-1]["intent"] == "KB-20"

        # Complete workflow via text fallback turns in the same WebSocket session
        # Note: after KB-20 FAQ, state is "interest", so "yes" moves to "consent", then "అవును" to "collect".
        for turn_text in (
            "yes",
            "అవును",
            "name: కల్పన, mobile: 9000000000, city: వరంగల్, education: డిగ్రీ, occupation: ఉద్యోగం, preference: part time, time: tomorrow 6pm",
            "yes",
            "yes",
            "yes",
        ):
            ws.send_text(json.dumps({"type": "text", "text": turn_text}))
            _, evs = recv_until_audio_end(ws)
            for e in evs:
                if e.get("type") == "state" and e.get("fields", {}).get("mobile_number"):
                    assert "9000000000" not in e["fields"]["mobile_number"]

    with repo.connect() as db:
        row = db.execute(
            "SELECT full_name, city, career_preference, qualified_lead FROM leads"
        ).fetchone()
        assert row == ("కల్పన", "వరంగల్", "part_time", 1)


def test_websocket_interruption_barge_in(server_ctx):
    client, token, _, _ = server_ctx
    with client.websocket_connect(f"/ws/voice?token={token}") as ws:
        # Wait for audio_start of INTRO, then immediately send loud voiced frames to barge in
        got_start = False
        for _ in range(20):
            msg = ws.receive()
            if msg.get("text"):
                data = json.loads(msg["text"])
                if data.get("type") == "audio_start":
                    got_start = True
                    break
        assert got_start

        voiced = (np.full(512 * 4, 0.6, dtype=np.float32) * 32767).astype("<i2").tobytes()
        ws.send_bytes(voiced)

        interrupted = False
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            msg = ws.receive()
            if msg.get("text"):
                data = json.loads(msg["text"])
                if data.get("type") == "interrupt":
                    interrupted = True
                    break
        assert interrupted
        ws.send_text(json.dumps({"type": "stop"}))


def test_single_active_conversation_enforced(server_ctx):
    client, token, _, _ = server_ctx
    with client.websocket_connect(f"/ws/voice?token={token}") as ws1:
        # Consume initial status/intro start so ws1 is definitely active
        ws1.receive()
        with pytest.raises(Exception):
            with client.websocket_connect(f"/ws/voice?token={token}"):
                pass
        ws1.send_text(json.dumps({"type": "stop"}))


def test_offline_zero_external_network(tmp_path):
    attempts = []

    def guard(event, args):
        if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto") and (
            event == "socket.getaddrinfo"
            or args[0].family in (socket.AF_INET, socket.AF_INET6)
        ):
            target = args[1][0] if len(args) > 1 and isinstance(args[1], tuple) else str(args[0])
            if target not in ("127.0.0.1", "::1", "localhost"):
                attempts.append((event, target))
                raise RuntimeError("External network disabled")

    sys.addaudithook(guard)
    registry = ModelRegistry(
        voice_factory=StubVoice,
        stt_factory=lambda _name: StubSTT(),
        vad_factory=StubVAD,
    )
    app = create_app(
        registry=registry,
        repo=Repository(tmp_path),
        access_token="offline-test-token-1234567890",
        warmup=True,
    )
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
    assert not attempts
