"""Local phrase index for candidate-facing recruitment answers."""

import unicodedata

from rapidfuzz.fuzz import ratio

from .config import CFG, load


# Search-only loanword variants. Candidate fields retain the original spelling.
SPELLINGS = {
    "కమిషను": "కమిషన్",
    "kamishan": "commission",
    "kameeshan": "commission",
    "insurens": "insurance",
    "ఇన్సురెన్స్": "ఇన్సూరెన్స్",
    "adviser": "advisor",
    "teamleader": "team leader",
    "secondincome": "second income",
    "parttime": "part time",
    "fulltime": "full time",
    "salari": "salary",
    "trainingu": "training",
    "licence": "license",
    "lainsens": "license",
    "ఐఆర్డిఏఐ": "irdai",
    "kwalifikeshan": "qualification",
    "targat": "target",
    "promoshan": "promotion",
    "incentive": "reward",
    "ఇన్సెంటివ్": "రివార్డ్",
    "recruitmentu": "recruitment",
    "callbak": "callback",
}


def canonical(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    text = text.replace("\u200c", "").replace("\u200d", "")
    words = "".join(
        c if unicodedata.category(c)[0] in "LMN" else " " for c in text
    ).split()
    return " ".join(SPELLINGS.get(w, w) for w in words)


# Short follow-ups require a known topic; never guess the subject of "how much".
FOLLOWUPS = {
    "when": {
        "KB-20": "KB-22",
        "KB-22": "KB-22",
        "KB-11": "KB-12",
        "KB-12": "KB-12",
        "KB-14": "KB-14",
        "KB-25": "KB-25",
    },
    "amount": {
        "KB-20": "KB-20",
        "KB-21": "KB-21",
        "KB-17": "KB-17",
        "KB-19": "KB-19",
        "KB-25": "KB-25",
        "KB-23": "KB-23",
    },
    "guarantee": {
        "KB-04": "KB-20",
        "KB-05": "KB-21",
        "KB-07": "KB-20",
        "KB-18": "KB-19",
        "KB-24": "KB-24",
        "KB-25": "KB-25",
        "KB-20": "KB-20",
        "KB-21": "KB-21",
        "KB-28": "KB-28",
    },
}
CUES = {
    "when": (
        "when",
        "how long",
        "how many days",
        "ఎప్పుడు",
        "ఎప్పుడు వస్తుంది",
        "ఎన్ని రోజులు",
        "ఎన్ని రోజుల్లో",
        "eppudu",
        "enni rojulu",
    ),
    "amount": ("how much", "ఎంత", "ఎంత వస్తుంది", "entha"),
    "guarantee": (
        "guaranteed",
        "is it guaranteed",
        "ఖచ్చితంగానా",
        "గ్యారంటీనా",
        "guarantee unda",
    ),
}


class Knowledge:
    def __init__(self):
        self.entries = []
        try:
            for row in load(CFG["knowledge_path"]):
                if row["category"] != "candidate_facing" or row["approval"] not in (
                    "development_draft",
                    "approved",
                ):
                    continue
                if isinstance(row["variants"], list) and all(
                    isinstance(v, str) for v in row["variants"]
                ):
                    self.entries.append(
                        dict(
                            row,
                            answer=row["answer"].replace("{name}", CFG["telugu_name"]),
                        )
                    )
        except (OSError, TypeError, ValueError, KeyError):
            self.entries = []
        self.by_id = {r["id"]: r for r in self.entries}
        self.index = [
            (r, tuple({canonical(v) for v in r["variants"] if canonical(v)}))
            for r in self.entries
        ]

    def find(self, text, previous=None):
        query = canonical(text)
        if not query:
            return None
        for kind, cues in CUES.items():
            if query in cues:
                return self.by_id.get(FOLLOWUPS[kind].get(previous))
        # Exact > bounded phrase > conservative whole-utterance typo match.
        padded = f" {query} "
        candidates = []
        for row, aliases in self.index:
            best = (0, 0)
            for alias in aliases:
                if alias == query:
                    return row
                if len(alias) > 2 and f" {alias} " in padded:
                    score = (98 if row["id"] in ("KB-04", "KB-05") else 100, len(alias))
                elif len(alias) >= 5 and abs(len(alias) - len(query)) <= max(
                    2, len(query) // 4
                ):
                    score = (ratio(alias, query), 0)
                else:
                    continue
                best = max(best, score)
            if best[0] >= CFG["faq_threshold"]:
                candidates.append((best, row))
        candidates.sort(key=lambda item: item[0], reverse=True)
        if (
            not candidates
            or len(candidates) > 1
            and candidates[0][0] == candidates[1][0]
        ):
            return None
        return candidates[0][1]
