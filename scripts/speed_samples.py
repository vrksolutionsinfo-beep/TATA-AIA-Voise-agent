import audioop
import json
import time
import numpy as np
from app.speech import FemaleVoice, write_wav
from app.config import ROOT

PASSAGE = "నమస్కారమండి. Insurance Advisor పాత్ర గురించి తెలుసుకోవాలనుకుంటున్నారా? Training, License, Commission వివరాలను మా టీమ్ నిర్ధారించి చెబుతుంది."


def main():
    v = FemaleVoice()
    text = PASSAGE
    folder = ROOT / "artifacts/voice_samples"
    report = []
    for speed in (0.90, 0.95, 1.0):
        started = time.perf_counter()
        a = v.render(text, speed)
        report.append(
            dict(
                speed=speed,
                synthesis_seconds=time.perf_counter() - started,
                duration=len(a) / v.rate,
                peak=float(np.max(abs(a))),
            )
        )
        name = f"phase3_female_{speed:.2f}"
        write_wav(folder / (name + ".wav"), a, v.rate)
        raw, _ = audioop.ratecv(
            (a * 32767).astype("<i2").tobytes(), 2, 1, v.rate, 8000, None
        )
        decoded = audioop.ulaw2lin(audioop.lin2ulaw(raw, 2), 2)
        write_wav(
            folder / (name + "_8k.wav"), np.frombuffer(decoded, "<i2") / 32768, 8000
        )
    (ROOT / "artifacts/benchmarks/speeds.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
