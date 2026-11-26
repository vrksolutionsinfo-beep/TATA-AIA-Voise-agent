from app.audio import EchoReference
from app.dialogue import Session
from app.knowledge import Knowledge
from app.storage import Repository
import numpy as np
import pytest


def test_echo_rejects_playback_not_new_voice():
    rng = np.random.default_rng(123)
    signal = rng.normal(0, 0.1, 4800).astype("float32")
    ref = EchoReference()
    ref.add(signal, 16000)
    assert ref.matches(0.38 * signal[800:1312])
    assert not ref.matches(rng.normal(0, 0.1, 512).astype("float32"))
    assert not ref.matches(signal[800:1312] + rng.normal(0, 0.15, 512))


@pytest.mark.parametrize(
    "state", ["consent", "callback", "mobile_confirm", "collect", "verify"]
)
def test_ack_is_not_permission_or_personal_information(tmp_path, state):
    s = Session(Repository(tmp_path))
    s.state = state
    s.field = "full_name"
    s.turn("సరేనండి")
    assert s.state == state and not s.consent and not s.fields


def test_natural_two_details(tmp_path):
    s = Session(Repository(tmp_path))
    for text in ["part time", "yes", "yes", "నా పేరు సునీత నేను వరంగల్ లో ఉంటున్నాను"]:
        s.turn(text)
    assert s.fields["full_name"] == "సునీత" and s.fields["city"] == "వరంగల్"


@pytest.mark.parametrize(
    "query,topic",
    [
        ("kamishan entha", "KB-20"),
        ("licence", "KB-13"),
        ("incentive", "KB-25"),
        ("promoshan", "KB-18"),
    ],
)
def test_loanword_search(query, topic):
    assert Knowledge().find(query)["id"] == topic


def test_acoustic_repair_positive_and_negative_controls():
    import audioop
    from app.config import ROOT
    from app.speech import FemaleVoice, TeluguRecognizer

    if (
        not (ROOT / "models/indic/onnx/vocoder.onnx").exists()
        or not (ROOT / "models/vosk-model-small-te-0.42/am/final.mdl").exists()
    ):
        pytest.skip("install the offline speech models")
    voice, stt = FemaleVoice(), TeluguRecognizer()
    kb = Knowledge()
    for spoken, expected in (
        ("కమిషన్ ఎంత", "KB-20"),
        ("కమిషన్ ఎప్పుడు వస్తుంది", "KB-22"),
        ("ఎంత", None),
        ("ఎప్పుడు వస్తుంది", None),
    ):
        pcm, _ = audioop.ratecv(
            (voice.render(spoken) * 32767).astype("<i2").tobytes(),
            2,
            1,
            voice.rate,
            16000,
            None,
        )
        row = kb.find(
            stt.transcribe(np.frombuffer(pcm, "<i2").astype("float32") / 32768)
        )
        assert (row["id"] if row else None) == expected
