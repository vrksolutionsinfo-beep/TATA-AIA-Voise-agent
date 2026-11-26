import hashlib
import re
import sys
import wave
import numpy as np
from .config import CFG, ROOT, load

DIGITS = "సున్నా ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది".split()
WORDS = load("config/pronunciation.json")
PATTERN = re.compile(
    r"(?<![A-Za-z])("
    + "|".join(map(re.escape, sorted(WORDS, key=len, reverse=True)))
    + r")(?![A-Za-z])",
    re.I,
)
LOOKUP = {key.lower(): value for key, value in WORDS.items()}


def normalize(text):
    if re.search(r"[<>{}\[\]`#*_]", text):
        raise ValueError("Speech requires plain text")
    text = PATTERN.sub(lambda m: LOOKUP[m[0].lower()], text)
    return re.sub(
        r"(?<!\d)\d{10}(?!\d)", lambda m: " ".join(DIGITS[int(n)] for n in m[0]), text
    )


def write_wav(path, samples, rate):
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, rate, 0, "NONE", ""))
        out.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


class FemaleVoice:
    def __init__(self):
        folder = ROOT / "models/indic"
        if not (folder / "onnx/vocoder.onnx").is_file():
            raise FileNotFoundError(
                "Install the Indic female model with scripts/download_models.ps1"
            )
        sys.path.insert(0, str(folder))
        from indic_tiny_tts import TinyTTSOnnx

        self.backend = TinyTTSOnnx(
            folder, threads=CFG["threads"], providers=["CPUExecutionProvider"]
        )
        self.rate = self.backend.sample_rate

    def render(self, text, speed=None, cache=False):
        text = normalize(text)
        speed = speed or CFG["speed"]
        key = hashlib.sha256(f"fb552545: female:{speed}:{text}".encode()).hexdigest()
        path = ROOT / f"cached_audio/{key}.npy"
        if cache and path.exists():
            return np.load(path, allow_pickle=False)
        samples = self.backend.synthesize(text, voice="female", speed=speed, seed=42)
        if cache:
            path.parent.mkdir(exist_ok=True)
            np.save(path, samples)
        return samples


class Recognizer:
    def __init__(self, name=None):
        from faster_whisper import WhisperModel

        self.tuned = name == "telugu-small"
        path = ROOT / "models" / (name or "base")
        if not (path / "model.bin").is_file():
            raise FileNotFoundError(f"Install local Whisper model at {path}")
        self.model = WhisperModel(
            str(path),
            device="cpu",
            compute_type="int8",
            cpu_threads=CFG["threads"],
            local_files_only=True,
        )

    def transcribe(self, audio):
        segments, _ = self.model.transcribe(
            audio,
            language="te",
            beam_size=1 if self.tuned else 3,
            temperature=0 if self.tuned else (0, 0.2, 0.4, 0.6, 0.8, 1),
            initial_prompt=None if self.tuned else "తెలుగు సంభాషణ. నమస్కారమండి. మీ పేరు ఏమిటి?",
            condition_on_previous_text=False,
        )
        segments = list(segments)
        self.confidence = min(
            (float(np.exp(min(0, s.avg_logprob))) for s in segments), default=0.0
        )
        self.reliable = bool(segments) and all(
            s.no_speech_prob < 0.25 and s.avg_logprob > -0.65 for s in segments
        )
        if not segments or any(
            s.no_speech_prob > 0.55 or s.avg_logprob < -1 for s in segments
        ):
            return ""
        return " ".join(s.text.strip() for s in segments)


class TeluguRecognizer:
    """A new Kaldi decoder per turn shares a single small offline acoustic model."""

    def __init__(self):
        import vosk

        self.api = vosk
        folder = ROOT / "models/vosk-model-small-te-0.42"
        if not (folder / "am/final.mdl").exists():
            raise FileNotFoundError("Install the local Vosk Telugu model")
        vosk.SetLogLevel(-1)
        self.model = vosk.Model(str(folder))
        # Only reconsider orphan amount/timing fragments. Free speech always runs first.
        self.recover_topics = True
        import json

        phrases = [
            "కమిషన్ ఎంత",
            "కమిషన్ ఎప్పుడు వస్తుంది",
            "కమీషన్ ఎంత",
            "జీతం ఎంత",
            "ఫీజు",
            "టార్గెట్",
            "ఎంత",
            "ఎప్పుడు వస్తుంది",
            "[unk]",
        ]
        self.topic_grammar = json.dumps(phrases, ensure_ascii=False)

    def transcribe(self, audio):
        import json

        decoder = self.api.KaldiRecognizer(self.model, 16000)
        decoder.SetWords(True)
        pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        chunks = []
        for start in range(0, len(pcm), 8000):
            if decoder.AcceptWaveform(pcm[start : start + 8000]):
                chunks.extend(json.loads(decoder.Result()).get("result", []))
        chunks.extend(json.loads(decoder.FinalResult()).get("result", []))
        self.reliable = bool(chunks) and min(w["conf"] for w in chunks) >= 0.80
        self.confidence = min((w["conf"] for w in chunks), default=0.0)
        original = " ".join(w["word"] for w in chunks)
        if self.recover_topics and original in {
            "ఎంత",
            "ఎప్పుడు వస్తుంది",
            "ఎప్పుడూ వస్తుంది",
        }:
            alternate = self.api.KaldiRecognizer(self.model, 16000, self.topic_grammar)
            alternate.SetWords(True)
            alternate.AcceptWaveform(bytes(12800) + pcm + bytes(12800))
            words = json.loads(alternate.FinalResult()).get("result", [])
            if (
                len(words) > 1
                and words[0]["word"] in {"కమిషన్", "కమీషన్", "జీతం", "ఫీజు", "టార్గెట్"}
                and words[0]["end"] - words[0]["start"] >= 0.18
                and words[0]["end"] <= chunks[0]["start"] + 0.5
                and min(w["conf"] for w in words) >= 0.75
                and " ".join(w["word"] for w in words[1:])
                == original.replace("ఎప్పుడూ", "ఎప్పుడు")
            ):
                self.confidence = min(w["conf"] for w in words)
                self.reliable = self.confidence >= 0.8
                return " ".join(w["word"] for w in words)
        if not chunks or np.mean([w["conf"] for w in chunks]) < 0.65:
            return ""
        return " ".join(w["word"] for w in chunks)


def recognizer(name):
    return TeluguRecognizer() if name == "vosk" else Recognizer(name)
