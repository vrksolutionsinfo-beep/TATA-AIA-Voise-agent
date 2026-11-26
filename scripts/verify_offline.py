"""Run after installation. Python audit guard rejects socket connections and DNS requests."""

import audioop
import json
import socket
import sys
import tempfile
import time
import numpy as np
from rapidfuzz.distance import Levenshtein
from app.config import ROOT
from app.speech import FemaleVoice, TeluguRecognizer
from app.dialogue import Session, FIELDS, PART, TRAIN
from app.storage import Repository
from app.audio import Detector


def run():
    attempts = []

    def guard(event, args):
        if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto") and (
            event == "socket.getaddrinfo"
            or args[0].family in (socket.AF_INET, socket.AF_INET6)
        ):
            attempts.append(event)
            raise RuntimeError("Network disabled for offline verification")

    sys.addaudithook(guard)
    report = {}
    with tempfile.TemporaryDirectory() as tmp:
        s = Session(Repository(tmp))
        for answer in (
            "part time",
            "yes",
            "yes",
            "name: పరీక్ష, mobile: 9000000000",
            "yes",
            "skip",
            "skip",
            "skip",
            "tomorrow 5pm",
            "yes",
            "yes",
        ):
            s.turn(answer)
        with s.repo.connect() as db:
            assert db.execute("SELECT qualified_lead FROM leads").fetchone() == (1,)
        assert s.kb.find("salary")
        report["workflow_sqlite_retrieval"] = "passed"
        voice = FemaleVoice()
        rec = TeluguRecognizer()
        vad = Detector()
        results = []
        for name, ref in (
            ("name", FIELDS["full_name"]),
            ("part_time", PART),
            ("training", TRAIN),
            ("yes", "అవును"),
            ("no", "వద్దు"),
        ):
            audio = voice.render(ref)
            raw, _ = audioop.ratecv(
                (audio * 32767).astype("<i2").tobytes(), 2, 1, voice.rate, 16000, None
            )
            pcm = np.frombuffer(raw, "<i2").astype("float32") / 32768
            assert any(
                vad.speech(pcm[i : i + 512]) for i in range(0, len(pcm) - 512, 512)
            )
            start = time.perf_counter()
            text = rec.transcribe(pcm)
            results.append(
                dict(
                    sample=name,
                    reference=ref,
                    text=text,
                    seconds=time.perf_counter() - start,
                    cer=Levenshtein.distance(ref, text) / len(ref),
                )
            )
        report["vosk"] = results
        assert any(row["text"] for row in results)
        try:
            import tkinter as tk
            from app.main import Desktop

            root = tk.Tk()
        except tk.TclError as exc:
            report["gui"] = str(exc)
        else:
            ui = Desktop(root, s.repo)
            ui.start()
            ui.entry.insert(0, "part time")
            ui.send()
            assert ui.session.state == "interest"
            ui.reset()
            root.update()
            root.destroy()
            report["gui"] = "started, text turn, reset"
    report["external_socket_attempts"] = attempts
    report["isolation"] = (
        "Python socket audit guard; repeat with network adapter disconnected for OS-level verification"
    )
    assert not attempts
    path = ROOT / "artifacts/test_reports/offline.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(path)


if __name__ == "__main__":
    run()
