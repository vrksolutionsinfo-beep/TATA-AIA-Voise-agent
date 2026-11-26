"""Read existing FLEURS te_in WAVs and test.tsv. Evaluation requires no network."""

import argparse
import csv
import json
from pathlib import Path
from faster_whisper.audio import decode_audio
from rapidfuzz.distance import Levenshtein
from app.knowledge import canonical
from app.speech import recognizer
from app.config import ROOT


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--engine", choices=("vosk", "telugu-small"), default="vosk")
    args = parser.parse_args()
    folder = args.directory
    with (folder / "test.tsv").open(encoding="utf8") as file:
        refs = {r[1]: r[2] for r in csv.reader(file, delimiter="\t") if len(r) >= 3}
    model = recognizer(args.engine)
    samples = []
    for p in sorted(folder.glob("*.wav")):
        ref = canonical(refs[p.name])
        hyp = canonical(model.transcribe(decode_audio(str(p), sampling_rate=16000)))
        samples.append(
            dict(
                file=p.name,
                words=len(ref.split()),
                chars=len(ref),
                word_errors=Levenshtein.distance(ref.split(), hyp.split()),
                char_errors=Levenshtein.distance(ref, hyp),
            )
        )

    def total(k):
        return sum(r[k] for r in samples)

    report = dict(
        engine=args.engine,
        source="Google FLEURS te_in test split (CC BY 4.0); first eight WAV members in archive order",
        samples=samples,
        wer=total("word_errors") / total("words"),
        cer=total("char_errors") / total("chars"),
    )
    (
        ROOT
        / "artifacts/benchmarks"
        / ("fleurs_human.json" if args.engine == "vosk" else "fleurs_telugu_small.json")
    ).write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
