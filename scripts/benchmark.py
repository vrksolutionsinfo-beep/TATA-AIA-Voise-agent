import json
import time
from rapidfuzz.distance import Levenshtein
from app.speech import Recognizer
from app.config import ROOT
from app.dialogue import Knowledge, FIELDS
import psutil


def run():
    results = []
    entries = Knowledge().by_id
    for model in ("base", "tiny"):
        engine = Recognizer(model)
        for sample, reference in (
            ("part_time", entries["KB-04"]["answer"]),
            ("training", entries["KB-14"]["answer"]),
            ("name", FIELDS["full_name"]),
        ):
            start = time.perf_counter()
            text = engine.transcribe(
                str(ROOT / f"artifacts/voice_samples/{sample}.wav")
            )
            results.append(
                dict(
                    model=model,
                    fixture=sample,
                    text=text,
                    reference=reference,
                    character_error_rate=Levenshtein.distance(text, reference)
                    / len(reference),
                    seconds=time.perf_counter() - start,
                    rss_mb=psutil.Process().memory_info().rss / 1e6,
                )
            )
        del engine
    (ROOT / "artifacts/benchmarks/recognition.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf8"
    )


if __name__ == "__main__":
    run()
