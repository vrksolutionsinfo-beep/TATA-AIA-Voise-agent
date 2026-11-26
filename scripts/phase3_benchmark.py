"""Synthetic CPU benchmark. All engines receive the same resampled noisy/clean audio."""

import audioop
import json
import time
import tempfile
import sys
import numpy as np
import psutil
from rapidfuzz.distance import Levenshtein
from app.config import ROOT
from app.dialogue import Session
from app.storage import Repository
from app.knowledge import canonical
from app.speech import FemaleVoice, TeluguRecognizer, Recognizer

OUT = ROOT / "artifacts/benchmarks"
FIELDS = {
    "city",
    "full_name",
    "current_occupation",
    "educational_qualification",
    "preferred_callback_time",
    "mobile_number",
}


def evaluate(repo, kind, text, ref, reliable):
    s = Session(repo)
    if kind in FIELDS:
        s.consent = True
        s.state = "collect"
        s.field = kind
    elif kind.startswith("consent_"):
        s.state = "consent"
    s.turn(
        text,
        reliable=reliable or bool(text) and s.state in ("opening", "collect", "choice"),
    )
    if kind.startswith("KB"):
        return s.intent == kind or s.intent == "role_selected" and kind in s.source
    if kind in FIELDS:
        return s.fields.get(kind) == ("9876543212" if kind == "mobile_number" else ref)
    if kind == "choice":
        return s.state == "choice"
    if kind.startswith("consent_"):
        return (
            s.consent if kind == "consent_yes" else s.state == "ended" and not s.consent
        )
    return kind in (s.reason, s.interest_status)


def run():
    corpus = [
        line.split("\t")
        for line in (ROOT / "tests/speech_corpus.tsv")
        .read_text(encoding="utf8")
        .splitlines()
    ]
    voice = FemaleVoice()
    audio = []
    rng = np.random.default_rng(11)
    for i, (_, ref) in enumerate(corpus):
        raw, _ = audioop.ratecv(
            (voice.render(ref) * 32767).astype("<i2").tobytes(),
            2,
            1,
            voice.rate,
            16000,
            None,
        )
        x = np.frombuffer(raw, "<i2").astype("float32") / 32768
        if i % 5 == 3:
            x += rng.normal(0, np.sqrt(np.mean(x * x)) / 8, len(x)).astype("float32")
        audio.append(x)
    del voice
    with tempfile.TemporaryDirectory() as temp:
        repo = Repository(temp)
        for name in sys.argv[1:] or ["baseline", "enhanced", "tiny", "base"]:
            start = time.perf_counter()
            model = (
                TeluguRecognizer()
                if name in ("baseline", "enhanced")
                else Recognizer(name)
            )
            model.recover_topics = name == "enhanced"
            load = time.perf_counter() - start
            rows = []
            for i, ((kind, ref), x) in enumerate(zip(corpus, audio)):
                start = time.perf_counter()
                if name in ("base", "tiny", "telugu-small"):
                    segments, _ = model.model.transcribe(
                        x,
                        language="te",
                        beam_size=1,
                        temperature=0,
                        condition_on_previous_text=False,
                        max_new_tokens=40,
                    )
                    segments = list(segments)
                    heard = " ".join(s.text.strip() for s in segments)
                    reliable = bool(segments) and all(
                        s.avg_logprob > -0.65 and s.no_speech_prob < 0.25
                        for s in segments
                    )
                else:
                    heard = model.transcribe(x)
                    reliable = model.reliable
                elapsed = time.perf_counter() - start
                rows.append(
                    dict(
                        kind=kind,
                        reference=ref,
                        heard=heard,
                        reliable=reliable,
                        correct=evaluate(repo, kind, heard, ref, reliable)
                        if heard
                        else False,
                        seconds=elapsed,
                        noisy=i % 5 == 3,
                    )
                )
            metrics = {}
            for key, fn in (
                ("wer", lambda x: canonical(x).split()),
                ("cer", lambda x: canonical(x)),
            ):
                metrics[key] = sum(
                    Levenshtein.distance(fn(r["reference"]), fn(r["heard"]))
                    for r in rows
                ) / sum(len(fn(r["reference"])) for r in rows)
            for key, subset in (
                ("faq", [r for r in rows if r["kind"].startswith("KB")]),
                ("intent", [r for r in rows if r["kind"] not in FIELDS]),
                ("extraction", [r for r in rows if r["kind"] in FIELDS]),
            ):
                metrics[key] = [sum(r["correct"] for r in subset), len(subset)]
            metrics.update(
                load_seconds=load,
                median_stt_seconds=float(np.median([r["seconds"] for r in rows])),
                rss_mb=psutil.Process().memory_info().rss / 1e6,
            )
            (OUT / f"phase3_{name}.json").write_text(
                json.dumps(
                    dict(metrics=metrics, rows=rows), ensure_ascii=False, indent=2
                ),
                encoding="utf8",
            )
            del model


if __name__ == "__main__":
    run()
