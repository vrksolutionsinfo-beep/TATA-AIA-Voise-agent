import audioop
import json
import time
import numpy as np
import psutil
from app.dialogue import (
    INTRO,
    OVERVIEW,
    FIELDS,
    Knowledge,
    BYE,
    INTEREST,
    CONSENT,
    CALLBACK,
    SILENCE,
    UNCLEAR,
)
from app.speech import FemaleVoice, write_wav
from app.config import ROOT, CFG


def generate():
    voice = FemaleVoice()
    kb = Knowledge()
    samples = dict(
        greeting=INTRO,
        overview=OVERVIEW,
        part_time=kb.by_id["KB-04"]["answer"],
        full_time=kb.by_id["KB-05"]["answer"],
        licensing=kb.by_id["KB-13"]["answer"],
        training=kb.by_id["KB-14"]["answer"],
        name=FIELDS["full_name"],
        number="మీరు చెప్పిన నంబర్ 9000000000. సరైనదేనా?",
        objection=kb.by_id["KB-20"]["answer"],
        closing=BYE,
    )
    samples["comparison_script"] = (
        f"నమస్కారమండి! నా పేరు {CFG['telugu_name']}. నేను టాటా ఏ ఐ ఏ లైఫ్ ఇన్సూరెన్స్ తరఫున మాట్లాడుతున్న ఏ ఐ సహాయకురాలిని. "
        "మీరు ప్రస్తుతం చేస్తున్న జాబ్ లేదా బిజినెస్‌తో పాటు అదనపు ఆదాయం సంపాదించాలని ఆలోచిస్తున్నారా అండి? "
        "మా సంస్థలో రెండు కెరీర్ అవకాశాలు ఉన్నాయండి. ఒకటి పార్ట్ టైమ్ ఇన్సూరెన్స్ అడ్వైజర్. రెండోది ఫుల్ టైమ్ టీమ్ లీడర్. "
        "వీటిలో మీరు ఏ అవకాశం గురించి తెలుసుకోవాలనుకుంటున్నారు అండి? చాలా ధన్యవాదాలండి. మీ విలువైన సమయాన్ని కేటాయించినందుకు సంతోషంగా ఉంది. నమస్కారం అండి!"
    )
    report = []
    for key, text in samples.items():
        start = time.perf_counter()
        audio = voice.render(text)
        elapsed = time.perf_counter() - start
        folder = ROOT / "artifacts/voice_samples"
        write_wav(folder / f"{key}.wav", audio, voice.rate)
        pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        narrow, _ = audioop.ratecv(pcm, 2, 1, voice.rate, 8000, None)
        decoded = audioop.ulaw2lin(audioop.lin2ulaw(narrow, 2), 2)
        write_wav(
            folder / f"{key}_8k_mulaw.wav", np.frombuffer(decoded, "<i2") / 32768, 8000
        )
        report.append(
            dict(
                sample=key,
                seconds=elapsed,
                duration=len(audio) / voice.rate,
                rss_mb=psutil.Process().memory_info().rss / 1e6,
                clipped=int((abs(audio) >= 1).sum()),
            )
        )
    for text in [
        *samples.values(),
        *[row["answer"] + " " + INTEREST for row in Knowledge().entries],
        *FIELDS.values(),
        CONSENT,
        CALLBACK,
        INTEREST,
        SILENCE,
        UNCLEAR,
    ]:
        voice.render(text, cache=True)
    (ROOT / "artifacts/benchmarks/synthesis.json").write_text(
        json.dumps(report, indent=2)
    )


if __name__ == "__main__":
    generate()
