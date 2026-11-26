"""Headset transport. Capture/VAD remains live while inference or playback is busy."""

import audioop
import queue
import threading
import time
from collections import deque
from typing import Protocol
import numpy as np
from .config import CFG
from .dialogue import INTRO
from .speech import recognizer, FemaleVoice


class AudioTransport(Protocol):
    def capture(self, callback): ...
    def play(self, audio, rate, valid): ...


class EchoReference:
    """Reject close delayed copies of playback. Keep dissimilar near-end speech."""

    def __init__(self):
        self.reference = np.empty(0, np.float32)
        self.updated = 0.0
        self.state = None

    def add(self, samples, rate):
        pcm = np.clip(samples * 32767, -32768, 32767).astype("<i2").tobytes()
        raw, self.state = audioop.ratecv(pcm, 2, 1, rate, 16000, self.state)
        block = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
        self.reference = np.concatenate((self.reference, block))[-6400:]
        self.updated = time.monotonic()

    def matches(self, x):
        ref = self.reference
        if time.monotonic() - self.updated > 0.4 or len(ref) < len(x):
            return False
        energy = float(x @ x)
        if energy < 1e-6:
            return False
        sums = np.r_[0.0, np.cumsum(ref * ref, dtype=np.float64)]
        powers = sums[len(x) :] - sums[: -len(x)]
        scores = np.correlate(ref, x) / np.sqrt(np.maximum(1e-10, energy * powers))
        return np.max(np.abs(scores)) > 0.85


class Headset:
    def __init__(self, mic=None, speaker=None):
        import sounddevice

        self.sd, self.mic, self.speaker = sounddevice, mic, speaker
        self.echo = EchoReference()

    def capture(self, callback):
        return self.sd.InputStream(
            device=self.mic,
            channels=1,
            samplerate=16000,
            blocksize=512,
            dtype="float32",
            callback=callback,
        )

    def play(self, audio, rate, valid):
        with self.sd.OutputStream(
            device=self.speaker,
            channels=1,
            samplerate=rate,
            blocksize=480,
            dtype="float32",
            latency="low",
        ) as out:
            for i in range(0, len(audio), 480):
                if not valid():
                    out.abort()
                    break
                block = audio[i : i + 480]
                self.echo.add(block, rate)
                out.write(block)


class Detector:
    def __init__(self):
        from faster_whisper.vad import get_vad_model

        self.model = get_vad_model()
        self.state = np.zeros((2, 1, 128), np.float32)
        self.context = np.zeros(64, np.float32)

    def speech(self, x):
        raw = np.concatenate((self.context, x))[None, :]
        self.context = x[-64:]
        encoded = self.model.encoder_session.run(None, {"input": raw})[0]
        out, self.state = self.model.decoder_session.run(
            None, {"input": encoded.reshape(1, 128), "state": self.state}
        )
        return float(out.item()) >= CFG["vad_threshold"]


class VoiceSession:
    def __init__(self, session, transport, notify, model, speed):
        self.session, self.transport, self.notify = session, transport, notify
        self.model, self.speed = model, speed
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.busy = threading.Event()
        self.frames = queue.Queue(64)
        self.turns = queue.Queue(2)
        self.epoch = 0
        self.failed = threading.Event()

    def invalidate(self):
        self.epoch += 1

    def run(self):
        import psutil

        if psutil.virtual_memory().available < 800_000_000:
            raise MemoryError("Insufficient available RAM for local speech models")
        self.notify("Loading local models")
        voice, stt, vad = FemaleVoice(), recognizer(self.model), Detector()

        if self.stop.is_set():
            return

        def capture(data, n, t, status):
            if status or self.frames.full():
                self.failed.set()
            elif not self.paused.is_set():
                self.frames.put_nowait(data[:, 0].copy())

        def worker():
            try:
                while not self.stop.is_set():
                    try:
                        token, audio = self.turns.get(timeout=0.1)
                    except queue.Empty:
                        continue

                    def valid():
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
                        if audio is None:
                            reply = INTRO
                        else:
                            start = time.monotonic()
                            heard = stt.transcribe(audio) if len(audio) else ""
                            if not valid():
                                continue
                            self.notify(
                                f"STT {time.monotonic() - start:.2f}s · Confidence {getattr(stt, 'confidence', 0):.0%} · {heard}"
                            )
                            reply = self.session.turn(
                                heard,
                                reliable=(
                                    bool(heard)
                                    and (
                                        getattr(stt, "reliable", True)
                                        or self.session.state
                                        in ("opening", "choice", "collect")
                                    )
                                )
                                or not len(audio),
                            )
                        self.notify(self.session.state + " · " + reply)
                        start = time.monotonic()
                        waveform = voice.render(
                            reply,
                            self.speed,
                            cache=not self.session.consent
                            and self.session.state != "ended",
                        )
                        if valid():
                            self.notify(
                                f"Speaking · TTS {time.monotonic() - start:.2f}s · Response ready {time.monotonic() - response_start:.2f}s"
                            )
                            self.transport.play(waveform, voice.rate, valid)
                        if self.session.state == "ended":
                            self.stop.set()
                    finally:
                        self.busy.clear()
                    if not self.stop.is_set():
                        self.notify("Listening")
            except Exception as exc:
                self.notify(str(exc))
                self.stop.set()

        def submit(audio):
            if self.turns.full():
                self.turns.get_nowait()
            self.turns.put_nowait((self.epoch, audio))

        with self.transport.capture(capture):
            thread = threading.Thread(target=worker)
            thread.start()
            try:
                submit(None)
                pre = deque(maxlen=10)
                speech = []
                onset = quiet = 0
                start = last = time.monotonic()
                while (
                    not self.stop.is_set()
                    and time.monotonic() - start < CFG["session_seconds"]
                ):
                    if self.failed.is_set():
                        raise RuntimeError(
                            "Microphone overflow or disconnection. Restart the session."
                        )
                    try:
                        frame = self.frames.get(timeout=0.15)
                    except queue.Empty:
                        if self.paused.is_set():
                            last = time.monotonic()
                        elif time.monotonic() - last > max(
                            10, CFG["silence_seconds"] * 2
                        ):
                            raise RuntimeError(
                                "No microphone frames received. Check the selected input device."
                            )
                        continue
                    if self.paused.is_set():
                        speech.clear()
                        pre.clear()
                        last = time.monotonic()
                        continue
                    if not CFG["barge_in"] and self.busy.is_set():
                        last = time.monotonic()
                        continue
                    echo = getattr(self.transport, "echo", None)
                    if echo and echo.matches(frame):
                        frame = np.zeros_like(frame)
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
                            submit([])
                            last = time.monotonic()
                    else:
                        speech.append(frame)
                        quiet = 0 if voiced else quiet + 1
                        if quiet * 32 >= CFG["end_silence_ms"] or len(speech) >= 625:
                            submit(np.concatenate(speech))
                            speech.clear()
                            pre.clear()
                            onset = 0
                            last = time.monotonic()
            finally:
                self.stop.set()
                thread.join()
