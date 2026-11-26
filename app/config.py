import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for key in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_HUB_DISABLE_TELEMETRY"):
    os.environ[key] = "1"


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf8"))


CFG = load("config/settings.json")
if CFG["speaker"] != "female" or any(
    CFG[k]
    for k in (
        "telephone_enabled",
        "llm_enabled",
        "production_campaigns",
        "recording",
        "persistent_transcripts",
    )
):
    raise ValueError(
        "Unsupported runtime configuration. Use offline female prototype settings."
    )

for key, minimum, maximum in (
    ("threads", 1, 8),
    ("speed", 0.7, 1.4),
    ("silence_seconds", 1, 60),
    ("session_seconds", 10, 3600),
    ("end_silence_ms", 200, 3000),
    ("silence_retries", 0, 5),
    ("vad_threshold", 0.1, 0.95),
    ("retention_days", 1, 3650),
    ("faq_threshold", 50, 100),
):
    if not isinstance(CFG[key], (int, float)) or not minimum <= CFG[key] <= maximum:
        raise ValueError(f"Invalid {key}, expected {minimum} to {maximum}")
if (
    CFG["stt"] not in ("vosk", "base", "tiny", "telugu-small")
    or CFG["concurrent_conversations"] != 1
):
    raise ValueError(
        "Select vosk, base, tiny or telugu-small and one active conversation"
    )
