import audioop
import threading
import time
from contextlib import contextmanager
import numpy as np
import pytest
from app.config import ROOT
from app.audio import VoiceSession, Detector
from app.speech import FemaleVoice, Recognizer, TeluguRecognizer
from app.dialogue import Session
from app.storage import Repository


def test_noise():
    vad = Detector()
    rng = np.random.default_rng(42)
    assert not any(
        vad.speech(rng.normal(0, 0.001, 512).astype("float32")) for _ in range(30)
    )


def test_missing_model():
    with pytest.raises(FileNotFoundError):
        Recognizer("uninstalled")


def test_memory(monkeypatch, tmp_path):
    import psutil

    monkeypatch.setattr(
        psutil, "virtual_memory", lambda: type("Memory", (), {"available": 1})()
    )
    with pytest.raises(MemoryError):
        VoiceSession(Session(Repository(tmp_path)), None, print, "vosk", 0.95).run()


def test_missing_tts(tmp_path, monkeypatch):
    import app.speech

    monkeypatch.setattr(app.speech, "ROOT", tmp_path)
    with pytest.raises(FileNotFoundError):
        FemaleVoice()


def test_missing_kb(monkeypatch):
    from app.dialogue import Knowledge
    from app.config import CFG

    monkeypatch.setitem(CFG, "knowledge_path", "uninstalled.json")
    assert Knowledge().find("salary") is None


@pytest.mark.skipif(
    not (ROOT / "models/vosk-model-small-te-0.42/am/final.mdl").exists(),
    reason="install local Vosk weights",
)
def test_voice_interruption(tmp_path):
    """Real TTS, VAD, STT and state machine. Timed in-memory headset replaces hardware."""
    import json

    voice = FemaleVoice()
    raw, _ = audioop.ratecv(
        (voice.render("మళ్ళీ కాల్ చేయకండి") * 32767).astype("<i2").tobytes(),
        2,
        1,
        voice.rate,
        16000,
        None,
    )
    candidate = np.frombuffer(raw, "<i2").astype("float32") / 32768
    assert "కాల్" in TeluguRecognizer().transcribe(candidate)
    speaking = threading.Event()
    stopped = threading.Event()
    metrics = {}

    class Fixture:
        @contextmanager
        def capture(self, callback):
            def feed():
                if not speaking.wait(10):
                    return
                data = np.pad(candidate, (1600, 18000))
                for i in range(0, len(data) - 512, 512):
                    if stopped.is_set():
                        break
                    callback(data[i : i + 512, None], 512, None, False)
                    time.sleep(0.032)

            thread = threading.Thread(target=feed)
            thread.start()
            try:
                yield
            finally:
                stopped.set()
                thread.join()

        def play(self, audio, rate, valid):
            if speaking.is_set():
                return
            speaking.set()
            until = time.monotonic() + len(audio) / rate
            while valid() and time.monotonic() < until:
                time.sleep(0.01)
            metrics["playback_stopped"] = time.perf_counter()

    s = Session(Repository(tmp_path))
    pipeline = VoiceSession(s, Fixture(), lambda _: None, "vosk", 0.95)
    invalidate = pipeline.invalidate

    def interrupt():
        metrics["detection"] = time.perf_counter()
        invalidate()

    pipeline.invalidate = interrupt
    timer = threading.Timer(20, pipeline.stop.set)
    timer.start()
    try:
        pipeline.run()
    finally:
        timer.cancel()
    assert s.reason == "do_not_call"
    latency = (metrics["playback_stopped"] - metrics["detection"]) * 1000
    assert 0 <= latency < 300
    (ROOT / "artifacts/benchmarks/interruption.json").write_text(
        json.dumps(
            dict(
                in_memory_playback_cancellation_ms=latency,
                physical_device_latency="pending",
            )
        )
    )


def test_disconnected_microphone(tmp_path, monkeypatch):
    import app.audio as audio

    class Disconnected:
        def capture(self, callback):
            raise OSError("Microphone disconnected")

    for name in ("FemaleVoice", "recognizer", "Detector"):
        monkeypatch.setattr(audio, name, lambda *args: None)
    with pytest.raises(OSError, match="disconnected"):
        VoiceSession(
            Session(Repository(tmp_path)), Disconnected(), print, "vosk", 0.95
        ).run()
