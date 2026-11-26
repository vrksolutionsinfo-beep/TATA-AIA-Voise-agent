"""Headless web voice engine, model warm-up/caching, and WebSocket audio bridge."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass, field
import gc
import io
import os
import queue
import threading
import time
from typing import Any, Callable
import wave
import numpy as np
import psutil

from .config import CFG, ROOT
from .dialogue import BYE, CONSENT, INTRO, OVERVIEW, SILENCE, UNCLEAR, Session
from .speech import FemaleVoice, normalize, recognizer

STATIC_PROMPTS = frozenset({INTRO, OVERVIEW, CONSENT, BYE, SILENCE, UNCLEAR})
MAX_MEMORY_CACHE_ITEMS = 64
SAMPLE_RATE_IN = 16000
VAD_FRAME_SAMPLES = 512
TTS_CHUNK_SAMPLES = 4800  # 200 ms at 24 kHz


def mask_mobile(number: str | None) -> str | None:
    if not number:
        return number
    digits = "".join(ch for ch in number if ch.isdigit())
    if len(digits) <= 4:
        return "****"
    return "*" * (len(digits) - 4) + digits[-4:]


def safe_fields(fields: dict[str, Any]) -> dict[str, Any]:
    masked = dict(fields)
    if "mobile_number" in masked and masked["mobile_number"]:
        masked["mobile_number"] = mask_mobile(str(masked["mobile_number"]))
    return masked


def pcm16_bytes_to_wav(samples: np.ndarray, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((1, 2, rate, 0, "NONE", ""))
        out.writeframes((np.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


@dataclass
class ModelRegistry:
    """Thread-safe singleton cache for offline speech models and static prompt audio."""

    voice_factory: Callable[[], Any] = FemaleVoice
    stt_factory: Callable[[str], Any] = recognizer
    vad_factory: Callable[[], Any] | None = None

    _lock: threading.Lock = field(default_factory=threading.Lock)
    _voice: Any = None
    _stt_models: dict[str, Any] = field(default_factory=dict)
    _audio_cache: OrderedDict[tuple[str, float], np.ndarray] = field(
        default_factory=OrderedDict
    )
    models_ready: bool = False
    warmup_error: str | None = None
    warmup_seconds: float = 0.0

    def _default_vad_factory(self):
        from .audio import Detector

        return Detector()

    def ensure_memory(self) -> None:
        min_bytes = int(os.environ.get("DURGA_MIN_FREE_RAM_BYTES", "800000000"))
        if psutil.virtual_memory().available < min_bytes:
            raise MemoryError("Insufficient available RAM for local speech models")

    def get_voice(self) -> Any:
        with self._lock:
            if self._voice is None:
                self.ensure_memory()
                self._voice = self.voice_factory()
            return self._voice

    def get_stt(self, model_name: str) -> Any:
        with self._lock:
            if model_name not in self._stt_models:
                self.ensure_memory()
                self._stt_models[model_name] = self.stt_factory(model_name)
            return self._stt_models[model_name]

    def new_vad(self) -> Any:
        factory = self.vad_factory or self._default_vad_factory
        return factory()

    def render_tts(
        self, text: str, speed: float | None = None, cache: bool = False
    ) -> tuple[np.ndarray, int, bool]:
        """Render Telugu female audio. Never caches candidate-specific text."""
        voice = self.get_voice()
        effective_speed = float(speed or CFG["speed"])
        normalized = normalize(text)
        key = (normalized, round(effective_speed, 2))
        if cache:
            with self._lock:
                cached = self._audio_cache.get(key)
                if cached is not None:
                    self._audio_cache.move_to_end(key)
                    return cached, voice.rate, True
        samples = voice.render(normalized, speed=effective_speed, cache=cache)
        if cache:
            with self._lock:
                self._audio_cache[key] = samples
                self._audio_cache.move_to_end(key)
                while len(self._audio_cache) > MAX_MEMORY_CACHE_ITEMS:
                    self._audio_cache.popitem(last=False)
        return samples, voice.rate, False

    def warm_up(self, stt_name: str | None = None) -> dict[str, Any]:
        start = time.perf_counter()
        target_stt = stt_name or CFG["stt"]
        try:
            self.ensure_memory()
            self.render_tts(INTRO, speed=CFG["speed"], cache=True)
            stt = self.get_stt(target_stt)
            stt.transcribe(np.zeros(8000, dtype=np.float32))
            vad = self.new_vad()
            vad.speech(np.zeros(VAD_FRAME_SAMPLES, dtype=np.float32))
            self.models_ready = True
            self.warmup_error = None
        except Exception as exc:
            self.models_ready = False
            self.warmup_error = str(exc)
        self.warmup_seconds = round(time.perf_counter() - start, 3)
        return {
            "models_ready": self.models_ready,
            "warmup_seconds": self.warmup_seconds,
            "error": self.warmup_error,
        }


class WebVoiceSession:
    """Runs one isolated voice conversation over a WebSocket connection."""

    def __init__(
        self,
        session: Session,
        registry: ModelRegistry,
        send_json: Callable[[dict[str, Any]], None],
        send_bytes: Callable[[bytes], None],
        model_name: str | None = None,
        speed: float | None = None,
    ):
        self.session = session
        self.registry = registry
        self._send_json = send_json
        self._send_bytes = send_bytes
        self.model_name = model_name or CFG["stt"]
        self.speed = float(speed or CFG["speed"])
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.busy = threading.Event()
        self.frames: queue.Queue[np.ndarray] = queue.Queue(maxsize=128)
        self.turns: queue.Queue[tuple[int, Any]] = queue.Queue(maxsize=4)
        self.text_inputs: queue.Queue[str] = queue.Queue(maxsize=8)
        self.epoch = 0
        self._pcm_buffer = bytearray()
        self._worker_thread: threading.Thread | None = None
        self._vad_thread: threading.Thread | None = None

    def invalidate(self) -> None:
        self.epoch += 1
        self._emit_json({"type": "interrupt", "epoch": self.epoch})

    def _emit_json(self, payload: dict[str, Any]) -> None:
        if not self.stop.is_set():
            self._send_json(payload)

    def _emit_state(self) -> None:
        self._emit_json(
            {
                "type": "state",
                "state": self.session.state,
                "intent": self.session.intent,
                "source": self.session.source,
                "reason": self.session.reason,
                "consent": self.session.consent,
                "mobile_confirmed": self.session.mobile_confirmed,
                "interest_status": self.session.interest_status,
                "fields": safe_fields(self.session.fields),
            }
        )

    def push_pcm16(self, data: bytes) -> None:
        if self.stop.is_set() or self.paused.is_set():
            return
        self._pcm_buffer.extend(data)
        frame_bytes = VAD_FRAME_SAMPLES * 2
        while len(self._pcm_buffer) >= frame_bytes:
            chunk = bytes(self._pcm_buffer[:frame_bytes])
            del self._pcm_buffer[:frame_bytes]
            arr = np.frombuffer(chunk, dtype="<i2").astype(np.float32) / 32768.0
            try:
                self.frames.put_nowait(arr)
            except queue.Full:
                try:
                    self.frames.get_nowait()
                except queue.Empty:
                    pass
                try:
                    self.frames.put_nowait(arr)
                except queue.Full:
                    pass

    def push_text(self, text: str) -> None:
        if self.stop.is_set() or self.session.state == "ended":
            return
        cleaned = text.strip()
        if not cleaned:
            return
        self.invalidate()
        try:
            self.text_inputs.put_nowait(cleaned)
        except queue.Full:
            pass

    def set_paused(self, paused: bool) -> None:
        if paused:
            self.paused.set()
            self.invalidate()
            self._emit_json({"type": "status", "status": "Paused"})
        else:
            self.paused.clear()
            self._emit_json({"type": "status", "status": "Listening"})

    def start(self) -> None:
        self._vad_thread = threading.Thread(target=self._run_loop, daemon=True)
        self._vad_thread.start()

    def close(self) -> None:
        self.stop.set()
        if self.session.state != "ended":
            self.session.end("incomplete")
        for thread in (self._vad_thread, self._worker_thread):
            if thread and thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=2.0)
        gc.collect()

    def _submit_turn(self, payload: Any) -> None:
        if self.turns.full():
            try:
                self.turns.get_nowait()
            except queue.Empty:
                pass
        try:
            self.turns.put_nowait((self.epoch, payload))
        except queue.Full:
            pass

    def _play_audio(
        self, waveform: np.ndarray, rate: int, valid: Callable[[], bool]
    ) -> None:
        epoch = self.epoch
        self._emit_json(
            {
                "type": "audio_start",
                "rate": rate,
                "channels": 1,
                "format": "pcm16",
                "epoch": epoch,
            }
        )
        pcm = (np.clip(waveform, -1.0, 1.0) * 32767).astype("<i2")
        chunk_duration = TTS_CHUNK_SAMPLES / float(rate)
        for idx in range(0, len(pcm), TTS_CHUNK_SAMPLES):
            if not valid():
                return
            chunk = pcm[idx : idx + TTS_CHUNK_SAMPLES].tobytes()
            self._send_bytes(chunk)
            # Pace slightly faster than real-time so browser jitter buffer stays full
            # while still allowing rapid barge-in cancellation.
            time.sleep(min(0.05, chunk_duration * 0.25))
        if valid():
            self._emit_json({"type": "audio_end", "epoch": epoch})

    def _worker(self, stt: Any) -> None:
        try:
            while not self.stop.is_set():
                try:
                    token, payload = self.turns.get(timeout=0.1)
                except queue.Empty:
                    continue

                def valid() -> bool:
                    return (
                        token == self.epoch
                        and not self.stop.is_set()
                        and not self.paused.is_set()
                    )

                if not valid():
                    continue
                response_start = time.monotonic()
                self.busy.set()
                try:
                    stt_elapsed = 0.0
                    confidence = 1.0
                    if payload is None:
                        reply = INTRO
                    elif isinstance(payload, str):
                        heard = payload
                        self._emit_json(
                            {
                                "type": "transcript",
                                "role": "candidate",
                                "text": heard,
                                "stt_seconds": 0.0,
                                "confidence": 1.0,
                            }
                        )
                        reply = self.session.turn(heard, reliable=True)
                    else:
                        audio = payload
                        t0 = time.monotonic()
                        heard = stt.transcribe(audio) if len(audio) else ""
                        stt_elapsed = round(time.monotonic() - t0, 3)
                        confidence = float(getattr(stt, "confidence", 0.0))
                        if not valid():
                            continue
                        if heard:
                            self._emit_json(
                                {
                                    "type": "transcript",
                                    "role": "candidate",
                                    "text": heard,
                                    "stt_seconds": stt_elapsed,
                                    "confidence": round(confidence, 3),
                                }
                            )
                        reliable = (
                            bool(heard)
                            and (
                                getattr(stt, "reliable", True)
                                or self.session.state in ("opening", "choice", "collect")
                            )
                        ) or not len(audio)
                        reply = self.session.turn(heard, reliable=reliable)

                    self._emit_state()
                    if not reply:
                        if self.session.state == "ended":
                            self._emit_json({"type": "status", "status": "Ended"})
                            self.stop.set()
                        continue

                    self._emit_json(
                        {
                            "type": "transcript",
                            "role": "durga",
                            "text": reply,
                        }
                    )
                    tts_start = time.monotonic()
                    use_cache = (
                        not self.session.consent and self.session.state != "ended"
                    ) or reply in STATIC_PROMPTS
                    waveform, rate, cache_hit = self.registry.render_tts(
                        reply, speed=self.speed, cache=use_cache
                    )
                    tts_elapsed = round(time.monotonic() - tts_start, 3)
                    ready_elapsed = round(time.monotonic() - response_start, 3)
                    if valid():
                        self._emit_json(
                            {
                                "type": "status",
                                "status": "Speaking",
                                "stt_seconds": stt_elapsed,
                                "tts_seconds": tts_elapsed,
                                "response_seconds": ready_elapsed,
                                "cache_hit": cache_hit,
                            }
                        )
                        self._play_audio(waveform, rate, valid)
                    if self.session.state == "ended":
                        self._emit_json({"type": "status", "status": "Ended"})
                        self.stop.set()
                finally:
                    self.busy.clear()
                if not self.stop.is_set() and not self.paused.is_set():
                    self._emit_json({"type": "status", "status": "Listening"})
        except Exception as exc:
            self._emit_json({"type": "error", "message": str(exc)})
            self.stop.set()

    def _run_loop(self) -> None:
        from collections import deque

        try:
            self._emit_json({"type": "status", "status": "Loading local models"})
            self.registry.ensure_memory()
            self.registry.get_voice()
            stt = self.registry.get_stt(self.model_name)
            vad = self.registry.new_vad()
            self.registry.models_ready = True
        except Exception as exc:
            self._emit_json({"type": "error", "message": str(exc)})
            self.stop.set()
            return

        if self.stop.is_set():
            return

        self._worker_thread = threading.Thread(
            target=self._worker, args=(stt,), daemon=True
        )
        self._worker_thread.start()

        try:
            self._submit_turn(None)
            pre: deque[np.ndarray] = deque(maxlen=10)
            speech: list[np.ndarray] = []
            onset = quiet = 0
            start = last = last_metrics = time.monotonic()
            proc = psutil.Process()

            while (
                not self.stop.is_set()
                and time.monotonic() - start < CFG["session_seconds"]
            ):
                now = time.monotonic()
                if now - last_metrics >= 2.0:
                    self._emit_json(
                        {
                            "type": "metrics",
                            "cpu_percent": round(psutil.cpu_percent(), 1),
                            "rss_mb": round(proc.memory_info().rss / 1e6, 1),
                            "available_gb": round(
                                psutil.virtual_memory().available / 1e9, 2
                            ),
                        }
                    )
                    last_metrics = now

                try:
                    text_turn = self.text_inputs.get_nowait()
                except queue.Empty:
                    text_turn = None
                if text_turn is not None:
                    speech.clear()
                    pre.clear()
                    onset = quiet = 0
                    self._submit_turn(text_turn)
                    last = time.monotonic()
                    continue

                try:
                    frame = self.frames.get(timeout=0.1)
                except queue.Empty:
                    if self.paused.is_set() or self.busy.is_set():
                        last = time.monotonic()
                    elif (
                        not speech
                        and time.monotonic() - last > CFG["silence_seconds"]
                    ):
                        self._submit_turn(np.empty(0, dtype=np.float32))
                        last = time.monotonic()
                    continue

                if self.paused.is_set():
                    speech.clear()
                    pre.clear()
                    onset = quiet = 0
                    last = time.monotonic()
                    continue

                if not CFG["barge_in"] and self.busy.is_set():
                    last = time.monotonic()
                    continue

                voiced = vad.speech(frame)
                if not speech:
                    pre.append(frame)
                    onset = onset + 1 if voiced else 0
                    if onset >= 3:
                        self.invalidate()
                        speech = list(pre)
                        quiet = 0
                    elif self.busy.is_set():
                        last = time.monotonic()
                    elif time.monotonic() - last > CFG["silence_seconds"]:
                        self._submit_turn(np.empty(0, dtype=np.float32))
                        last = time.monotonic()
                else:
                    speech.append(frame)
                    quiet = 0 if voiced else quiet + 1
                    if quiet * 32 >= CFG["end_silence_ms"] or len(speech) >= 625:
                        self._submit_turn(np.concatenate(speech))
                        speech.clear()
                        pre.clear()
                        onset = 0
                        last = time.monotonic()
        finally:
            self.stop.set()
            if self._worker_thread and self._worker_thread.is_alive():
                self._worker_thread.join(timeout=2.0)


async def bridge_queue_sender(
    websocket: Any, outgoing: asyncio.Queue[tuple[str, Any]]
) -> None:
    while True:
        kind, payload = await outgoing.get()
        if kind == "close":
            break
        if kind == "json":
            await websocket.send_json(payload)
        elif kind == "bytes":
            await websocket.send_bytes(payload)
