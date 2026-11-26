"""Server benchmark script measuring WebSocket voice latency, caching, and resource usage."""

from __future__ import annotations

import json
import statistics
import tempfile
import time
import numpy as np
import psutil
from fastapi.testclient import TestClient

from app.config import ROOT
from app.dialogue import INTRO
from app.storage import Repository
from app.web_voice import ModelRegistry
from server import create_app


class _BenchVoice:
    rate = 24000

    def render(self, text, speed=None, cache=False):
        return np.zeros(4800, dtype=np.float32)


class _BenchSTT:
    confidence = 0.94
    reliable = True

    def transcribe(self, audio):
        return "పార్ట్ టైమ్"


class _BenchVAD:
    def speech(self, frame):
        return float(np.max(np.abs(frame))) > 0.05


def main() -> None:
    use_real = (ROOT / "models/indic/onnx/vocoder.onnx").is_file() and (
        ROOT / "models/vosk-model-small-te-0.42/am/final.mdl"
    ).is_file()

    if use_real:
        registry = ModelRegistry()
    else:
        registry = ModelRegistry(
            voice_factory=_BenchVoice,
            stt_factory=lambda _name: _BenchSTT(),
            vad_factory=_BenchVAD,
        )

    proc = psutil.Process()
    with tempfile.TemporaryDirectory() as tmp:
        token = "benchmark-secret-token-1234567890"
        app = create_app(
            registry=registry,
            repo=Repository(tmp),
            access_token=token,
            warmup=True,
        )
        with TestClient(app) as client:
            health = client.get("/health").json()

            # Measure TTS cache hit latency
            cache_times_ms = []
            registry.render_tts(INTRO, cache=True)
            for _ in range(20):
                t0 = time.perf_counter()
                registry.render_tts(INTRO, cache=True)
                cache_times_ms.append((time.perf_counter() - t0) * 1000)

            # Measure WebSocket session start -> first audio chunk
            ws_start = time.perf_counter()
            first_audio_ms = None
            turn_latencies_ms = []
            with client.websocket_connect(f"/ws/voice?token={token}") as ws:
                while True:
                    msg = ws.receive()
                    if msg.get("bytes"):
                        if first_audio_ms is None:
                            first_audio_ms = (time.perf_counter() - ws_start) * 1000
                    elif msg.get("text"):
                        data = json.loads(msg["text"])
                        if data.get("type") == "audio_end":
                            break

                t1 = time.perf_counter()
                ws.send_text(json.dumps({"type": "text", "text": "కమిషన్ ఎంత"}))
                while True:
                    msg = ws.receive()
                    if msg.get("text"):
                        data = json.loads(msg["text"])
                        if data.get("type") == "audio_end":
                            turn_latencies_ms.append((time.perf_counter() - t1) * 1000)
                            break
                ws.send_text(json.dumps({"type": "stop"}))

            report = {
                "mode": "real_local_models" if use_real else "synthetic_engines",
                "health": health,
                "warmup_seconds": registry.warmup_seconds,
                "median_tts_cache_hit_ms": round(statistics.median(cache_times_ms), 4),
                "ws_intro_first_audio_ms": round(first_audio_ms or 0.0, 2),
                "ws_faq_turn_ms": round(statistics.median(turn_latencies_ms), 2),
                "rss_mb": round(proc.memory_info().rss / 1e6, 1),
                "cpu_percent": round(psutil.cpu_percent(), 1),
                "available_ram_gb": round(psutil.virtual_memory().available / 1e9, 2),
            }

    out_path = ROOT / "artifacts" / "benchmarks" / "server.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
