"""Real-time in-memory audio benchmark with real CPU models and bounded waits."""

import audioop
import json
import tempfile
import threading
import time
from contextlib import contextmanager
import numpy as np
import psutil
from app.config import ROOT
from app.audio import VoiceSession
from app.storage import Repository
from app.dialogue import Session
from app.speech import FemaleVoice


def main():
    v = FemaleVoice()
    buf = v.render("మళ్ళీ కాల్ చేయకండి")
    raw, _ = audioop.ratecv(
        (buf * 32767).astype("<i2").tobytes(), 2, 1, v.rate, 16000, None
    )
    del v
    candidate = np.pad(
        np.frombuffer(raw, "<i2").astype("float32") / 32768, (1600, 24000)
    )
    last_signal = int(np.flatnonzero(abs(candidate) > 0.012)[-1])
    start = time.monotonic()
    events = {}
    speaking = threading.Event()
    done = threading.Event()
    proc = psutil.Process()

    def cpu():
        t = proc.cpu_times()
        return t.user + t.system

    cpu0 = cpu()
    rss = []

    def monitor():
        while not done.is_set():
            rss.append(proc.memory_info().rss)
            done.wait(0.02)

    mon = threading.Thread(target=monitor)
    mon.start()

    class Transport:
        @contextmanager
        def capture(self, callback):
            def feed():
                if not speaking.wait(15):
                    return
                for i in range(0, len(candidate) - 512, 512):
                    if done.is_set():
                        return
                    if i <= last_signal < i + 512:
                        events["last_signal"] = time.monotonic()
                    callback(candidate[i : i + 512, None], 512, None, False)
                    time.sleep(0.032)

            worker = threading.Thread(target=feed)
            worker.start()
            try:
                yield
            finally:
                done.set()
                worker.join()

        def play(self, audio, rate, valid):
            if speaking.is_set():
                events["first_reply_audio"] = time.monotonic()
                return
            events["startup_to_first_audio"] = time.monotonic() - start
            speaking.set()
            while valid() and not done.wait(0.008):
                pass
            events["cancel"] = time.monotonic()

    def notify(message):
        if message.startswith("STT "):
            events["stt_end"] = time.monotonic()

    with tempfile.TemporaryDirectory() as tmp:
        sess = Session(Repository(tmp))
        runner = VoiceSession(sess, Transport(), notify, "vosk", 0.95)
        invalidate = runner.invalidate

        def interrupt():
            events["onset"] = time.monotonic()
            invalidate()

        runner.invalidate = interrupt
        original = runner.turns.put_nowait

        def submit(item):
            if item[1] is not None:
                events["endpoint"] = time.monotonic()
            original(item)

        runner.turns.put_nowait = submit
        timer = threading.Timer(25, runner.stop.set)
        timer.start()
        try:
            runner.run()
        finally:
            done.set()
            timer.cancel()
            mon.join()
        assert sess.reason == "do_not_call"

    def ms(end, begin):
        return round(1000 * (events[end] - events[begin]), 1)

    report = dict(
        startup_to_first_buffer_s=events["startup_to_first_audio"],
        peak_sampled_rss_mb=max(rss) / 1e6,
        process_cpu_percent=100 * (cpu() - cpu0) / (time.monotonic() - start),
        last_signal_to_endpoint_ms=ms("endpoint", "last_signal"),
        endpoint_to_first_reply_buffer_ms=ms("first_reply_audio", "endpoint"),
        endpoint_to_stt_done_ms=ms("stt_end", "endpoint"),
        onset_to_cancel_ms=ms("cancel", "onset"),
    )
    (ROOT / "artifacts/benchmarks/phase3_latency.json").write_text(
        json.dumps(report, indent=2)
    )


if __name__ == "__main__":
    main()
