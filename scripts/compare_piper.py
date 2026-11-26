"""Optional offline listening evaluation using a local Padmavathi ONNX and its JSON."""

import argparse
import audioop
import json
import time
import wave
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    args = parser.parse_args()
    import onnxruntime as ort
    from piper import PiperVoice, SynthesisConfig
    from piper.config import PiperConfig
    from app.speech import normalize
    from scripts.speed_samples import PASSAGE

    root = Path(__file__).resolve().parents[1]
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    voice = PiperVoice(
        session=ort.InferenceSession(
            str(args.model), sess_options=opts, providers=["CPUExecutionProvider"]
        ),
        config=PiperConfig.from_dict(
            json.loads(Path(str(args.model) + ".json").read_text())
        ),
    )
    report = []
    for speed in (0.9, 0.95, 1.0):
        path = root / f"artifacts/voice_samples/padmavathi_{speed:.2f}.wav"
        start = time.perf_counter()
        with wave.open(str(path), "wb") as w:
            voice.synthesize_wav(
                normalize(PASSAGE),
                w,
                syn_config=SynthesisConfig(
                    length_scale=voice.config.length_scale / speed
                ),
            )
        elapsed = time.perf_counter() - start
        with wave.open(str(path)) as w:
            rate = w.getframerate()
            raw = w.readframes(w.getnframes())
        narrow, _ = audioop.ratecv(raw, 2, 1, rate, 8000, None)
        with wave.open(str(path.with_stem(path.stem + "_8k")), "wb") as w:
            w.setparams((1, 2, 8000, 0, "NONE", ""))
            w.writeframes(audioop.ulaw2lin(audioop.lin2ulaw(narrow, 2), 2))
        report.append(
            dict(speed=speed, duration=len(raw) / (rate * 2), synthesis_seconds=elapsed)
        )
    (root / "artifacts/benchmarks/padmavathi.json").write_text(
        json.dumps(report, indent=2)
    )


if __name__ == "__main__":
    main()
