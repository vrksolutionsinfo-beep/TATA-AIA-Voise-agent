import json

import pytest
from app.config import ROOT
from app.dialogue import Knowledge, Session, INTEREST
from app.storage import Repository


@pytest.fixture
def session(tmp_path):
    return Session(Repository(tmp_path))


@pytest.mark.parametrize(
    "query,k",
    [
        ("Team leader fixed salary ఎంత?", 21),
        ("work from home చేయవచ్చా అండి", 28),
        ("కమిషన్ ఎప్పుడు వస్తుందండి", 22),
        ("నాకు ఇన్సూరెన్స్ అనుభవం లేదు అండి", 16),
        ("నా దగ్గర జాబ్ ఉంది", 4),
        ("team leader exam అవసరమా", 13),
        ("exam fees entha", 17),
        ("joining ki enni rojulu", 12),
        ("fast-track promotion criteria", 24),
        ("How do I find clients?", 26),
        ("MPA అంటే ఏంటి", 21),
        ("New Year Bonanza contest ఇప్పటికీ ఉందా", 25),
        ("commission eppudu vasthundi", 22),
        ("ట్రైనింగ్ ఫీజు ఎంత", 17),
        ("ఎవరైనా IRDAI గురించి వివరించగలరా", 9),
        ("commision", 20),
        ("Early Advantage reward ఉందా", 23),
        ("నేను ఉద్యోగం చేస్తున్నాను", 4),
        ("MDRT అంటే ఏంటి", 18),
        ("promotion target ఎంత", 19),
        ("మీరు మనిషా", 36),
        ("why collect details", 30),
        ("PTE model", 6),
    ],
)
def test_independent_queries(query, k):
    assert Knowledge().find(query)["id"] == f"KB-{k:02}"


def test_every_source_alias():
    kb = Knowledge()
    for row in kb.entries:
        for alias in row["variants"]:
            answer = kb.find(alias)
            assert answer and answer["id"] == row["id"], (alias, row["id"], answer)


@pytest.mark.parametrize(
    "subject,follow,topic",
    [
        ("commission", "ఎప్పుడు వస్తుంది", 22),
        ("joining process", "how many days", 12),
        ("training", "ఎన్ని రోజులు", 14),
        ("foreign trips", "గ్యారంటీనా", 25),
        ("salary", "ఎంత", 21),
        ("exam fee", "how much", 17),
    ],
)
def test_follow_up(session, subject, follow, topic):
    session.turn(subject)
    reply = session.turn(follow)
    assert session.intent == f"KB-{topic:02}" and reply.endswith(INTEREST)
    assert not session.consent and not session.fields


def test_role_exam_scope(session):
    session.turn("full time")
    assert "టీమ్ లీడర్ పాత్రకు ఎగ్జామ్ అవసరమా" in session.turn("ఎగ్జామ్ రాయాలా")
    assert session.state == "interest"


def test_ambiguous_amount(session):
    assert Knowledge().find("ఎంత") is None
    assert "నిర్ధారించి" in session.turn("ఎంత")
    assert not session.consent


def test_question_interrupts_collection(session):
    for t in ("part time", "yes", "yes"):
        session.turn(t)
    original = session.question
    for t in ("commission", "ఎప్పుడు", "నా వివరాలు ఎందుకు"):
        assert session.turn(t).endswith(original)
        assert "full_name" not in session.fields and session.field == "full_name"
    session.turn("name: కల్పన")
    assert session.fields["full_name"] == "కల్పన"


@pytest.mark.parametrize("phrase", ["మళ్లీ కాల్ చేయొద్దు", "don't call again", "రాంగ్ నంబర్"])
def test_stop_interrupts_faq(session, phrase):
    session.turn("commission")
    session.turn(phrase + " salary")
    assert session.state == "ended"


def test_candidate_corpus_and_review_sources():
    kb = Knowledge()
    actions = json.loads((ROOT / "business_review/workflow_mapping.json").read_text())
    assert set(actions) | set(kb.by_id) == {f"KB-{n:02}" for n in range(1, 37)}
    assert not set(actions) & set(kb.by_id)
    for row in kb.entries:
        assert row["approval"] == "development_draft" and row["id"] in row["source"]
        assert all(
            x not in row["answer"]
            for x in ("₹", "%", "Internal:", "Note:", "సహాయకుడిని", "దుర్గాప్రసాద్")
        )
    assert "సహాయకురాలిని" in kb.by_id["KB-01"]["answer"]


@pytest.mark.parametrize(
    "claim",
    [
        "Is 38.5% commission guaranteed?",
        "₹35,000 fixed salary?",
        "42 lakh promotion target?",
        "New Year Bonanza ₹2,50,000 reward?",
        "August Edge foreign trip guaranteed?",
        "10 days commission payout?",
        "2 lakh fast track promotion?",
        "Is the training period guaranteed two days?",
    ],
)
def test_unapproved_claims(session, claim):
    reply = session.turn(claim)
    assert not any(c.isdigit() or c in "₹%" for c in reply)
    assert session.intent.startswith("KB-")
    assert not session.consent and not session.fields


def test_role_follow_up_does_not_overwrite_preference(session):
    session.turn("part time")
    session.turn("commission")
    reply = session.turn("మరి ఫుల్ టైమ్ అయితే")
    assert session.intent == "KB-20" and "టీమ్ లీడర్" in reply
    assert session.preference == "part_time" and session.state == "interest"


def test_existing_job_title_is_a_field_answer(session):
    for value in (
        "both",
        "yes",
        "yes",
        "name: కల్పన",
        "skip",
        "skip",
        "skip",
        "team leader",
    ):
        session.turn(value)
    assert session.fields["current_occupation"] == "team leader"


def test_restricted_sources_cannot_be_used_as_faq(monkeypatch):
    from app.config import CFG

    for source in (ROOT / "business_review/sources").iterdir():
        monkeypatch.setitem(CFG, "knowledge_path", str(source))
        assert Knowledge().find("commission") is None


def test_missing_spoken_subject_is_not_a_candidate_field(session):
    for value in ("part time", "yes", "yes"):
        session.turn(value)
    prompt = session.question
    for fragment in ("ఎంత", "ఎప్పుడూ వస్తుంది"):
        assert "దేని గురించి" in session.turn(fragment)
        assert session.intent == "clarify_topic" and session.question == prompt
        assert "full_name" not in session.fields
