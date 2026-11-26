import json
from app.config import ROOT
from app.speech import Recognizer


def main():
    records = []
    for name in ("base", "tiny"):
        model = Recognizer(name).model
        for sample in ("name", "training"):
            segments, _ = model.transcribe(
                str(ROOT / f"artifacts/voice_samples/{sample}.wav"),
                language="te",
                beam_size=3,
                initial_prompt="తెలుగు సంభాషణ. నమస్కారమండి. మీ పేరు ఏమిటి?",
                condition_on_previous_text=False,
            )
            parts = [
                dict(
                    text=s.text,
                    no_speech=s.no_speech_prob,
                    average_log_probability=s.avg_logprob,
                )
                for s in segments
            ]
            records.append(
                dict(
                    model=name,
                    sample=sample,
                    segments=parts,
                    rejected=not parts
                    or any(
                        s["no_speech"] > 0.55 or s["average_log_probability"] < -1
                        for s in parts
                    ),
                )
            )
    (ROOT / "artifacts/benchmarks/whisper_diagnostics.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf8"
    )


if __name__ == "__main__":
    main()
