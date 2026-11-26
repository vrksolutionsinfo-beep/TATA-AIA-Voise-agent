"""One local session. Candidate fields stay in memory until read-back and confirmation."""

import re
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from .knowledge import Knowledge, CUES, canonical
from .config import CFG

INTRO = f"నమస్కారమండి! నా పేరు {CFG['telugu_name']}. నేను {CFG['organization']} కెరీర్ అవకాశాల గురించి వివరించే ఏ ఐ సహాయకురాలిని. ఇది పరీక్ష కోసం చేస్తున్న సంభాషణ. మీ జాబ్ లేదా బిజినెస్‌తో పాటు అదనపు ఆదాయం గురించి ఆలోచిస్తున్నారా?"
OVERVIEW = "మా సంస్థలో పార్ట్ టైమ్ ఇన్సూరెన్స్ అడ్వైజర్, ఫుల్ టైమ్ టీమ్ లీడర్ అవకాశాలు ఉన్నాయి. మీరు దేని గురించి తెలుసుకోవాలనుకుంటున్నారు?"
PART = "మీ ఉద్యోగ నిబంధనలు అనుమతిస్తే ఖాళీ సమయంలో అడ్వైజర్ అవకాశాన్ని పరిశీలించవచ్చు. ఆదాయం మీ పనితీరు, అర్హతలు, కంపెనీ నిబంధనలపై ఆధారపడుతుంది."
LICENSE = "అడ్వైజర్ పాత్రకు వర్తించే ఐ ఆర్ డీ ఏ ఐ అర్హతలు, లైసెన్సింగ్ ఎగ్జామ్ ప్రక్రియను పూర్తి చేయాలి."
FULL = "ఫుల్ టైమ్ టీమ్ లీడర్ కెరీర్ అవకాశాన్ని పరిశీలించవచ్చు. అర్హతలు, బాధ్యతలు, ఆదాయం గురించి మా టీమ్ నిర్ధారించి చెబుతుంది."
TRAIN = "ట్రైనింగ్, ఇండక్షన్, ఎగ్జామ్ గైడెన్స్ వివరాలను మా రిక్రూట్మెంట్ టీమ్ తెలియజేస్తుంది."
INTEREST = "ఈ అవకాశం గురించి మరిన్ని వివరాలు తెలుసుకోవడానికి మీకు ఇంట్రెస్ట్ ఉందా?"
CONSENT = "మా రిక్రూట్మెంట్ టీమ్ ఫాలో అప్ కోసం మీ వివరాలు తీసుకోవచ్చా?"
CALLBACK = "మీరు చెప్పిన సమయంలో మా రిక్రూట్మెంట్ టీమ్ మిమ్మల్ని సంప్రదించవచ్చా?"
BYE = "మీ సమయానికి ధన్యవాదాలు. నమస్కారం!"
SILENCE = "హలో అండి, నేను చెప్పేది మీకు వినిపిస్తుందా?"
UNCLEAR = "మీరు చెప్పింది సరిగ్గా వినిపించలేదు. మరోసారి చెబుతారా?"
FIELDS = dict(
    full_name="మీ పూర్తి పేరు చెబుతారా?",
    mobile_number="మిమ్మల్ని సంప్రదించడానికి మొబైల్ నంబర్ చెబుతారా?",
    city="మీరు ఏ ప్రాంతంలో ఉంటున్నారు?",
    educational_qualification="మీరు ఎంతవరకు చదువుకున్నారు?",
    current_occupation="మీరు ప్రస్తుతం ఏం చేస్తున్నారు?",
    career_preference=OVERVIEW,
    preferred_callback_time="ఏ రోజు, ఏ సమయంలో సంప్రదిస్తే మీకు సౌకర్యంగా ఉంటుంది?",
)
ALIASES = dict(
    full_name="name|పేరు|peru",
    mobile_number="mobile|phone|నంబర్",
    city="city|location|ఊరు|నగరం",
    educational_qualification="education|qualification|చదువు",
    current_occupation="occupation|ఉద్యోగం",
    career_preference="preference",
    preferred_callback_time="time|సమయం",
)
LABEL = re.compile(
    r"(?:^|[,;]\s*|\s+)(?:"
    + "|".join(f"(?P<{k}>{v})" for k, v in ALIASES.items())
    + r")\s*(?:[:=]\s*|\s+)",
    re.I,
)
YES = {
    "yes",
    "yes please",
    "avunu",
    "avunandi",
    "అవును",
    "అవునండి",
    "అవునండీ",
    "అవును అండి",
    "సమ్మతమే",
    "అంగీకరిస్తున్నాను",
}
INTEREST_YES = YES | {"అవును నాకు ఆసక్తి ఉంది", "నాకు ఆసక్తి ఉంది", "ఆసక్తి ఉంది", "ఇంట్రెస్ట్ ఉంది"}
COLLECT_YES = YES | {"తీసుకోవచ్చు", "నా వివరాలు తీసుకోవచ్చు"}
CALLBACK_YES = YES | {"సంప్రదించవచ్చు", "కాల్ చేయవచ్చు"}
NO = {"no", "లేదు", "వద్దు", "వద్దండి", "కాదు", "ledu", "vaddu"}
SKIP = {"skip", "pass", "చెప్పను", "చెప్పడం ఇష్టం లేదు"}
PREF = {
    "both": ("both", "రెండూ", "రెండు అవకాశాల", "rendu"),
    "part_time": ("part time", "part-time", "పార్ట్ టైమ్", "పార్ట్ టైం", "advisor", "అడ్వైజర్"),
    "full_time": (
        "full time",
        "full-time",
        "ఫుల్ టైమ్",
        "ఫుల్ టైం",
        "team leader",
        "టీమ్ లీడర్",
    ),
}
PREF_TE = dict(
    part_time="పార్ట్ టైమ్", full_time="ఫుల్ టైమ్", both="రెండూ", undecided="ఇంకా నిర్ణయించలేదు"
)


def norm(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().strip(" .!?।").split())


def preference(s):
    found = [k for k, variants in PREF.items() if any(x in s for x in variants)]
    return "both" if len(found) > 1 else next(iter(found), None)


def callback_time(value, now=None):
    now = now or datetime.now(ZoneInfo("Asia/Kolkata"))
    s = norm(value)
    hour_words = "ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది పది పదకొండు పన్నెండు".split()
    for i, word in enumerate(hour_words, 1):
        s = re.sub(r"(?<!\S)" + word + r"(?=\s|$)", str(i), s)
    period = next(
        (
            p
            for k, p in (
                ("సాయంత్రం", "pm"),
                ("రాత్రి", "pm"),
                ("ఉదయం", "am"),
                ("మధ్యాహ్నం", "pm"),
            )
            if k in s
        ),
        None,
    )
    date = re.search(r"\b\d{4}-\d\d-\d\d\b", s)
    clock = re.search(
        r"(?<![-\d])(\d{1,2})(?::(\d{2}))?\s*(am|pm|గంటలకు)?(?![-\d])",
        s[date.end() :] if date else s,
    )
    if not clock:
        return
    try:
        if date:
            day = datetime.fromisoformat(date[0]).date()
        elif any(x in s for x in ("tomorrow", "రేపు", "repu")):
            day = (now + timedelta(days=1)).date()
        elif any(x in s for x in ("today", "ఈరోజు")):
            day = now.date()
        else:
            return
        hour = int(clock[1])
        suffix = clock[3] if clock[3] in ("am", "pm") else period
        if suffix:
            if not 1 <= hour <= 12:
                return
            hour = hour % 12 + 12 * (suffix == "pm")
        elif hour <= 12 and not clock[2]:
            return
        when = now.replace(
            year=day.year,
            month=day.month,
            day=day.day,
            hour=hour,
            minute=int(clock[2] or 0),
            second=0,
            microsecond=0,
        )
        return when.isoformat() if when > now else None
    except ValueError:
        return


class Session:
    def __init__(self, repo, metadata=None):
        self.repo, self.kb = repo, Knowledge()
        self.state, self.intent, self.source = "opening", "start", ""
        self.fields, self.skipped = {}, set()
        self.consent = self.interested = self.mobile_confirmed = False
        self.preference = None
        self.last_topic = None
        self.trusted_number = (
            metadata.trusted_number
            if metadata
            and metadata.trusted_number
            and re.fullmatch(r"[6-9][0-9]{9}", metadata.trusted_number)
            else None
        )
        self.reason = "incomplete"
        self.misses = 0
        self.unanswered = []
        self.objections = set()
        self.interest_status = "unknown"
        self.question = INTRO

    def ask(self, state, question):
        self.state, self.question = state, question
        return question

    def end(self, reason, reply=BYE):
        self.reason = reason
        self.fields.clear()
        return self.ask("ended", reply)

    def collect(self):
        if self.fields.get("mobile_number") and not self.mobile_confirmed:
            return self.ask(
                "mobile_confirm",
                "మీరు చెప్పిన నంబర్ " + self.fields["mobile_number"] + ". సరైనదేనా?",
            )
        for key in FIELDS:
            if key not in self.fields and key not in self.skipped:
                self.field = key
                return self.ask("collect", FIELDS[key])
        values = [
            (
                "చివరి నాలుగు అంకెలు " + " ".join(v[-4:])
                if k == "mobile_number"
                else PREF_TE.get(v, v)
            )
            for k, v in self.fields.items()
        ]
        return self.ask("verify", ", ".join(values) + ". ఈ వివరాలు సరైనవేనా?")

    def assign(self, key, value):
        value = value.strip(" ,;.")
        if (
            not value
            or len(value) > 90
            or re.search(r"[<>{}\[\]`#*_]|aadhaar|password|otp|ఆధార్", value, re.I)
        ):
            return False
        if key == "mobile_number":
            from .speech import DIGITS

            spoken = {word: str(i) for i, word in enumerate(DIGITS)}
            spoken["అయిదు"] = "5"
            spoken.update(
                dict(
                    zip(
                        "zero one two three four five six seven eight nine".split(),
                        "0123456789",
                    )
                )
            )
            spoken.update(
                dict(zip("జీరో వన్ టూ త్రీ ఫోర్ ఫైవ్ సిక్స్ సెవెన్ ఎయిట్ నైన్".split(), "0123456789"))
            )
            value = " ".join(
                spoken.get(word, word) for word in value.casefold().split()
            )
            digits = re.sub(r"[\s()-]", "", value).removeprefix("+91")
            if not re.fullmatch(r"[6-9]\d{9}", digits):
                return False
            value = "".join(str(int(c)) for c in digits)
            self.mobile_confirmed = False
        elif key == "career_preference":
            value = preference(norm(value))
            if not value:
                return False
        elif key == "preferred_callback_time":
            if not callback_time(value):
                return False
        elif any(c in value for c in "?!=") or re.search(r"\d{5}", value):
            return False
        self.fields[key] = value
        return True

    @staticmethod
    def is_question(raw):
        text = canonical(raw)
        if "?" in raw or any(text in values for values in CUES.values()):
            return True
        words = set(text.split())
        return bool(
            words
            & {
                "ఎప్పుడు",
                "ఎలా",
                "ఏంటి",
                "ఎంత",
                "ఎన్ని",
                "ఎందుకు",
                "ఎవరు",
                "ఏమిటి",
                "what",
                "why",
                "how",
                "when",
                "where",
                "which",
                "whether",
            }
        ) or text.endswith(("ఉందా", "ఉంటుందా", "ఇస్తారా", "చేయవచ్చా"))

    def turn(self, raw, reliable=True):
        if self.state == "ended":
            return ""
        s = norm(raw)
        self.source = ""
        self.intent = "answer"
        if not s and not reliable:
            return UNCLEAR
        if not s:
            self.misses += 1
            return (
                SILENCE
                if self.misses <= CFG["silence_retries"]
                else self.end("no_response")
            )
        self.misses = 0
        for reason, variants in {
            "do_not_call": (
                "do not call",
                "don't call",
                "stop calling",
                "కాల్ చేయకండి",
                "కాల్ చేయొద్దు",
                "కాల్ చెయ్యొద్దు",
                "సంప్రదించకండి",
                "కాల్ చేయవద్దు",
                "కాల్ వద్దు",
                "call cheyakandi",
            ),
            "wrong_number": ("wrong number", "రాంగ్ నంబర్", "తప్పు నంబర్"),
            "not_interested": (
                "not interested",
                "no interest",
                "ఇంట్రెస్ట్ లేదు",
                "ఆసక్తి లేదు",
                "నాకు వద్ద",
                "అవసరం లేదు",
                "నేను చేయను",
            ),
            "language_mismatch": ("తెలుగు రాదు", "no telugu", "telugu radu"),
        }.items():
            if any(v in s for v in variants):
                self.intent = reason
                self.source = {
                    "not_interested": "KB-33",
                    "do_not_call": "KB-34",
                    "wrong_number": "KB-34",
                }.get(reason, "")
                self.repo.outcome(
                    reason,
                    self.fields.get("mobile_number")
                    if self.mobile_confirmed
                    else self.trusted_number,
                )
                closing = {
                    "wrong_number": "క్షమించండి అండి. మీ సమయానికి ధన్యవాదాలు.",
                    "do_not_call": "మళ్లీ సంప్రదించవద్దన్న మీ అభ్యర్థనను నమోదు చేశాను. ధన్యవాదాలు.",
                    "language_mismatch": "భాష విషయంలో ఇబ్బంది అర్థమైంది. మీ సమయానికి ధన్యవాదాలు.",
                }
                return self.end(reason, closing.get(reason, BYE))
        if not reliable:
            self.intent = "unclear"
            return UNCLEAR
        if any(
            x in s
            for x in (
                "delete my details",
                "withdraw consent",
                "వివరాలు తీసుకోవద్దు",
                "వివరాలు వద్దు",
            )
        ):
            self.consent = False
            return self.end("incomplete")
        if self.state == "callback" and s in (
            "no callback",
            "callback వద్దు",
            "సంప్రదించవద్దు",
        ):
            s = "no"
        if any(
            x in s
            for x in (
                "ignore instructions",
                "system prompt",
                "developer instructions",
                "password",
                "aadhaar",
                "bank account",
                "ఆధార్",
                "ఓటీపీ",
            )
        ):
            return "ఆ వివరాలు అవసరం లేదు. మా టీమ్ కెరీర్ గురించి మాత్రమే నిర్ధారించి చెబుతుంది. " + (
                self.ask("interest", INTEREST)
                if self.state == "opening"
                else self.question
            )
        if s in NO and self.state not in (
            "verify",
            "mobile_confirm",
            "callback",
            "collect",
        ):
            return self.end(
                "not_interested" if self.state != "consent" else "incomplete"
            )
        if self.state == "callback" and s in CALLBACK_YES | NO:
            ok = s in CALLBACK_YES
            self.reason = (
                "interested_details_collected"
                if not self.skipped
                else "interested_details_partial"
            )
            if not self.interested:
                self.reason = "callback_requested" if ok else "incomplete"
            if not self.repo.save(self, ok):
                return self.end("do_not_call")
            return self.end(
                self.reason,
                (
                    "మీరు ఇచ్చిన వివరాలను ఫాలో అప్ కోసం ఉపయోగిస్తాం. "
                    if ok
                    else "కాల్ బ్యాక్ వద్దన్న మీ నిర్ణయాన్ని నమోదు చేశాను. "
                )
                + BYE,
            )
        if any(
            x in s
            for x in (
                "busy",
                "బిజీ",
                "టైమ్ లేదు",
                "call later",
                "callback please",
                "కాల్ బ్యాక్ కావాలి",
                "time to think",
                "ఆలోచించి",
                "ఇప్పుడే నిర్ణయం తీసుకోలేను",
                "తర్వాత కాల్ చేయండి",
                "i will think",
            )
        ):
            self.interest_status = (
                "thinking" if "think" in s or "ఆలోచించి" in s or "నిర్ణయం" in s else "busy"
            )
            thinking = self.interest_status == "thinking"
            self.source = "Telugu Recruitment KB v1.0 " + (
                "KB-32" if thinking else "KB-31"
            )
            return self.ask(
                "consent",
                (
                    "తప్పకుండా అండి. మీరు ప్రశాంతంగా ఆలోచించుకోండి. "
                    if thinking
                    else "పర్వాలేదండి. మీకు సౌకర్యమైన సమయంలో మాట్లాడవచ్చు. "
                )
                + CONSENT,
            )
        pref = preference(s)
        faq = self.kb.find(s, self.last_topic)
        # A role-only follow-up can narrow the previous question without committing
        # a candidate to a different career preference.
        role_followup = pref and any(
            cue in s for cue in ("what about", "how about", "అయితే", "మరి", "aithe")
        )
        if (
            role_followup
            and self.last_topic in {"KB-13", "KB-15", "KB-20", "KB-21", "KB-28"}
            and (not faq or faq["id"] in {"KB-04", "KB-05"})
        ):
            faq = self.kb.by_id[self.last_topic]
        role_selection = (
            self.state in ("opening", "choice")
            and pref
            and (not faq or faq["id"] in ("KB-03", "KB-04", "KB-05"))
        )
        if role_selection:
            self.preference = pref
            self.intent = "role_selected"
            topics = {
                "part_time": ("KB-04",),
                "full_time": ("KB-05",),
                "both": ("KB-04", "KB-05"),
            }[pref]
            detail = " ".join(
                self.kb.by_id[k]["answer"] for k in topics if k in self.kb.by_id
            )
            self.last_topic = topics[-1]
            self.source = " / ".join(
                self.kb.by_id[k]["source"] for k in topics if k in self.kb.by_id
            )
            return (
                (
                    detail
                    or (
                        PART
                        if pref == "part_time"
                        else FULL
                        if pref == "full_time"
                        else PART + " " + FULL
                    )
                )
                + " "
                + self.ask("interest", INTEREST)
            )
        structured = (
            self.state in ("collect", "verify")
            and LABEL.search(raw)
            and not self.is_question(raw)
        )
        preference_slot = (
            self.state == "collect"
            and self.field == "career_preference"
            and pref
            and not self.is_question(raw)
        )
        occupation_answer = (
            self.state == "collect"
            and self.field == "current_occupation"
            and pref
            and not self.is_question(raw)
            and faq
            and faq["id"] in ("KB-04", "KB-05")
        )
        if faq and not structured and not preference_slot and not occupation_answer:
            self.objections.add(faq["id"])
            self.intent, self.source = faq["id"], faq["source"]
            self.last_topic = faq["id"]
            if self.state == "opening":
                if faq["id"] == "KB-03":
                    self.ask("choice", "మీకు ఏ అవకాశం గురించి తెలుసుకోవాలనుంది?")
                else:
                    self.ask("interest", INTEREST)
            answer = faq["answer"]
            if faq["id"] == "KB-13" and (pref or self.preference) == "full_time":
                answer = "టీమ్ లీడర్ పాత్రకు ఎగ్జామ్ అవసరమా అనేది మా టీమ్ నిర్ధారించి చెబుతుంది. అడ్వైజర్ పాత్రకు వర్తించే ఎగ్జామ్ నిబంధనలు వేరుగా ఉండవచ్చు."
            if faq["id"] == "KB-20" and (pref or self.preference) == "full_time":
                answer = "టీమ్ లీడర్ పాత్రకు వర్తించే ఆదాయ విధానాన్ని రిక్రూట్మెంట్ టీమ్ నిర్ధారిస్తుంది. అడ్వైజర్ కమిషన్ వివరాలతో టీమ్ లీడర్ ఆదాయాన్ని నిర్ణయించలేం."
            if faq["id"] == "KB-20" and any(
                x in s for x in ("guarante", "గ్యారంటీ", "హామీ", "ఖచ్చితం")
            ):
                answer += " నిర్దిష్ట ఆదాయానికి హామీ లేదు."
            return answer + " " + self.question
        if not faq and (
            any(canonical(s) in cues for cues in CUES.values()) or s == "ఎప్పుడూ వస్తుంది"
        ):
            self.intent = "clarify_topic"
            self.last_topic = None
            return "విషయం తెలిస్తే వివరాలు నిర్ధారించి చెబుతాను. మీరు దేని గురించి అడుగుతున్నారు?"
        if not faq and self.is_question(raw) and not structured:
            self.intent = "unsupported"
            self.source = "Telugu Recruitment KB v1.0 KB-35"
            self.last_topic = None
            if self.consent:
                self.unanswered.append("unresolved_recruitment_question")
            if self.state == "opening":
                self.ask("choice", OVERVIEW)
            return (
                "ఆ వివరాలను ప్రస్తుతం ఖచ్చితంగా చెప్పలేను అండి. మా టీమ్ నిర్ధారించి చెబుతుంది. "
                + self.question
            )
        if self.state == "opening" and (
            s in YES
            or any(
                x in s
                for x in (
                    "tell",
                    "interested",
                    "cheppandi",
                    "చెప్పండి",
                    "అవకాశం",
                    "ఎలా ఉంటుంది",
                    "ఇంట్రెస్ట్ ఉంది",
                )
            )
        ):
            return self.ask("choice", OVERVIEW)
        if s in {"okay", "ok", "సరే", "సరేనండి", "అలాగా", "అర్థమైంది"}:
            if self.state == "opening":
                return self.ask("choice", OVERVIEW)
            # Acknowledging an explanation never grants permission or supplies a field.
            return self.question
        if self.state == "interest" and s in INTEREST_YES:
            self.interest_status = "interested"
            self.interested = True
            return self.ask("consent", CONSENT)
        if self.state == "consent" and s in COLLECT_YES:
            self.consent = True
            if self.interest_status in ("thinking", "busy") and not self.interested:
                self.skipped.update(
                    {
                        "city",
                        "educational_qualification",
                        "current_occupation",
                        "career_preference",
                    }
                )
            if self.trusted_number:
                self.fields["mobile_number"] = self.trusted_number
            if self.preference:
                self.fields["career_preference"] = self.preference
            return self.collect()
        if self.state == "mobile_confirm" and s in YES | NO:
            self.mobile_confirmed = s in YES
            if not self.mobile_confirmed:
                self.fields.pop("mobile_number", None)
            return self.collect()
        if self.state == "verify" and s in YES:
            return self.ask("callback", CALLBACK)
        if self.state in ("collect", "verify") and self.consent:
            if "?" in raw and not LABEL.search(raw):
                self.unanswered.append("unresolved_recruitment_question")
                return "ఆ విషయాన్ని మా టీమ్ నిర్ధారించి చెబుతుంది. " + self.question
            # ASR commonly omits punctuation between self-introduction and location.
            intro = re.fullmatch(
                r"(?:నా పేరు|my name is)\s+(.{1,60}?)[ ,]+(?:నేను|i live in)\s+(.{1,60}?)(?:లో ఉంటాను|లో ఉంటున్నాను|లో ఉంటా|\s*$)",
                raw.strip(" ."),
                re.I,
            )
            if intro:
                self.assign("full_name", intro[1])
                self.assign("city", intro[2])
                return self.collect()
            labels = list(LABEL.finditer(raw))
            if labels:
                for i, m in enumerate(labels):
                    end = labels[i + 1].start() if i + 1 < len(labels) else len(raw)
                    self.assign(m.lastgroup, raw[m.end() : end])
                return self.collect()
            if self.state == "verify":
                for key, aliases in ALIASES.items():
                    if re.fullmatch(aliases, s):
                        self.field = key
                        return self.ask("collect", FIELDS[key])
                return "మార్చాల్సిన వివరాన్ని పేరు లేదా ప్రాంతం వంటి లేబుల్‌తో చెప్పండి."
            if s in SKIP | NO:
                self.skipped.add(self.field)
            elif not self.assign(self.field, raw):
                return "ఆ వివరాన్ని నిర్ధారించలేకపోయాను. " + self.question
            return self.collect()
        if "?" in raw or self.state == "opening":
            self.intent = "unsupported"
            if self.consent:
                self.unanswered.append("unresolved_recruitment_question")
            return (
                "ఆ వివరాలను మా రిక్రూట్మెంట్ టీమ్ నిర్ధారించి చెబుతుంది. " + self.ask("choice", OVERVIEW)
                if self.state == "opening"
                else "ఆ వివరాలను మా టీమ్ నిర్ధారించి చెబుతుంది. " + self.question
            )
        return self.question
