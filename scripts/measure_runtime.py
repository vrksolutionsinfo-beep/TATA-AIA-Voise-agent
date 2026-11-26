"""Measure response preparation and CPU footprint on this host using the real engines."""

import audioop
import json
import platform
import shutil
import statistics
import time
import tempfile
import numpy as np
import psutil
from app.config import ROOT, CFG
from app.speech import FemaleVoice, TeluguRecognizer
from app.dialogue import Session, INTRO
from app.storage import Repository


def main():
    host = dict(
        system=platform.platform(),
        python=platform.python_version(),
        architecture=platform.architecture()[0],
        cores=psutil.cpu_count(logical=False),
        logical_cores=psutil.cpu_count(),
        ram_bytes=psutil.virtual_memory().total,
        available_bytes=psutil.virtual_memory().available,
        disk_free=shutil.disk_usage(ROOT).free,
    )
    report = dict(host=host, threads=[], device_audio_latency="requires target headset")
    for n in (1, 2):
        CFG["threads"] = n
        v = FemaleVoice()
        start = time.perf_counter()
        audio = v.render("నమస్కారమండి. మీ పూర్తి పేరు చెబుతారా?")
        report["threads"].append(
            dict(
                count=n,
                tts_seconds=time.perf_counter() - start,
                audio_seconds=len(audio) / v.rate,
            )
        )
        del v
    v, r = FemaleVoice(), TeluguRecognizer()
    cache = []
    v.render(INTRO, cache=True)
    for _ in range(15):
        start = time.perf_counter()
        v.render(INTRO, cache=True)
        cache.append(time.perf_counter() - start)
    report["median_cached_audio_ready_ms"] = statistics.median(cache) * 1000
    a = v.render("ఈ అవకాశం గురించి వివరాలు చెప్పండి")
    pcm, _ = audioop.ratecv(
        (a * 32767).astype("<i2").tobytes(), 2, 1, v.rate, 16000, None
    )
    fixture = np.frombuffer(pcm, "<i2").astype("float32") / 32768
    with tempfile.TemporaryDirectory() as tmp:
        session = Session(Repository(tmp))
        start = time.perf_counter()
        heard = r.transcribe(fixture)
        assert heard
        response = session.turn(heard)
        v.render(response, cache=True)
        report["end_of_input_to_buffer_ready_seconds"] = time.perf_counter() - start
    report["rss_mb_with_both_engines"] = psutil.Process().memory_info().rss / 1e6
    (ROOT / "artifacts/benchmarks/runtime.json").write_text(
        json.dumps(report, indent=2)
    )


if __name__ == "__main__":
    main()
