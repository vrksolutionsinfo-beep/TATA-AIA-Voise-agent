"""Exercise the real CPU models through a synthetic, consented full lead."""

import audioop
import json
import tempfile
import numpy as np
from app.config import ROOT
from app.dialogue import Session
from app.speech import FemaleVoice, TeluguRecognizer
from app.storage import Repository


def run():
    voice, stt = FemaleVoice(), TeluguRecognizer()
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        session = Session(Repository(tmp))
        turns = [
            ("ఈ అవకాశం గురించి వివరాలు చెప్పండి", "choice"),
            ("ఆ రెండు అవకాశాల గురించి తెలుసుకోవాలి", "interest"),
            ("అవును నాకు ఆసక్తి ఉంది", "consent"),
            ("తీసుకోవచ్చు", "collect"),
            ("నా పేరు సునీత", "collect"),
            ("తొమ్మిది ఎనిమిది ఏడు ఆరు ఐదు నాలుగు మూడు రెండు ఒకటి రెండు", "mobile_confirm"),
            ("అంగీకరిస్తున్నాను", "collect"),
            ("హైదరాబాద్", "collect"),
            ("చెప్పడం ఇష్టం లేదు", "collect"),
            ("చెప్పడం ఇష్టం లేదు", "collect"),
            ("రేపు ఉదయం పది గంటలకు", "verify"),
            ("అంగీకరిస్తున్నాను", "callback"),
            ("సంప్రదించవచ్చు", "ended"),
        ]
        for text, expected in turns:
            audio = voice.render(text)
            raw, _ = audioop.ratecv(
                (audio * 32767).astype("<i2").tobytes(), 2, 1, voice.rate, 16000, None
            )
            heard = stt.transcribe(np.frombuffer(raw, "<i2").astype("float32") / 32768)
            before = session.state
            reply = session.turn(
                heard,
                reliable=bool(heard)
                and (stt.reliable or before in ("opening", "choice", "collect")),
            )
            voice.render(reply)
            results.append(
                dict(
                    before=before,
                    utterance=text,
                    transcript=heard,
                    after=session.state,
                    expected=expected,
                )
            )
            if session.state != expected:
                break
        with session.repo.connect() as db:
            matched = db.execute(
                "SELECT count(*) FROM leads WHERE full_name=? AND mobile_number=? AND city=? AND career_preference=? AND qualified_lead=1",
                ("సునీత", "9876543212", "హైదరాబాద్", "both"),
            ).fetchone()[0]
    (ROOT / "artifacts/test_reports/voice_journey.json").write_text(
        json.dumps(
            dict(
                synthetic=True, qualified_rows_matching_fixture=matched, turns=results
            ),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf8",
    )
    assert matched == 1, results[-1]


if __name__ == "__main__":
    run()
