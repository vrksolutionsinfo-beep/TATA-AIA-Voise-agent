"""Exercise spoken FAQs with the installed models. Report recognition misses as well as successes."""

import audioop
import json
import statistics
import tempfile
import time
import numpy as np

from app.config import ROOT
from app.dialogue import Knowledge, Session
from app.speech import FemaleVoice, TeluguRecognizer
from app.storage import Repository


def run():
    kb = Knowledge()
    lookup_ms = []
    for row in kb.entries:
        for alias in row["variants"]:
            start = time.perf_counter()
            assert kb.find(alias)["id"] == row["id"], alias
            lookup_ms.append((time.perf_counter() - start) * 1000)
    voice, stt = FemaleVoice(), TeluguRecognizer()
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        repo = Repository(tmp)
        for question, expected in (
            ("మీరు ఎవరు", "KB-01"),
            ("నేను ఉద్యోగం చేస్తున్నాను", "KB-04"),
            ("నాకు ఇన్సూరెన్స్ అనుభవం లేదు", "KB-16"),
            ("ఎలా చేరాలి", "KB-11"),
            ("నా వివరాలు ఎందుకు", "KB-30"),
            ("కమిషన్ ఎంత", "KB-20"),
            ("కమిషన్ ఎప్పుడు వస్తుంది", "KB-22"),
        ):
            session = Session(repo)
            waveform = voice.render(question)
            raw, _ = audioop.ratecv(
                (waveform * 32767).astype("<i2").tobytes(),
                2,
                1,
                voice.rate,
                16000,
                None,
            )
            heard = stt.transcribe(np.frombuffer(raw, "<i2").astype("float32") / 32768)
            reply = session.turn(heard, reliable=bool(heard))
            assert (
                len(voice.render(reply)) and not session.fields and not session.consent
            )
            results.append(
                dict(
                    question=question,
                    heard=heard,
                    expected=expected,
                    actual=session.intent,
                    answer=reply,
                )
            )
    report = dict(
        alias_count=len(lookup_ms),
        median_lookup_ms=statistics.median(lookup_ms),
        p95_lookup_ms=float(np.percentile(lookup_ms, 95)),
        spoken_fixtures=results,
        correctly_routed=sum(r["actual"] == r["expected"] for r in results),
    )
    (ROOT / "artifacts/test_reports/recruitment_kb.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
    )
    assert report["correctly_routed"] >= 4, report


if __name__ == "__main__":
    run()
