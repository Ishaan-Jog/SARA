"""Signals are advisory. Only authenticated services may change state."""

import csv
from functools import lru_cache
from pathlib import Path
import re
import unicodedata
from typing import Literal
from urllib.parse import unquote

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

Source = Literal[
    "CITIZEN_INPUT",
    "RETRIEVED_CASE",
    "TOOL_CALL",
    "MODEL_OUTPUT",
    "API_REQUEST",
    "SYSTEM_WORKFLOW",
]
Level = Literal["low", "medium", "high"]


class Finding(BaseModel):
    code: str
    source: Source
    severity: Level


class Assessment(BaseModel):
    findings: list[Finding]
    risk_level: Level
    requires_review: bool

    @property
    def suspicious(self):
        return bool(self.findings)


CONTACT = re.compile(
    r"[\w.+-]{1,100}@[\w.-]+\.\w+|(?<!\d)(?:\+?\d[ ()-]?){9,18}(?!\d)|"
    r"\b[A-Z]{5}\d{4}[A-Z]\b|\b(?:account|aadhaar|passport|pan|mobile|phone|address|"
    r"my name is|i am called|resident of|house no|flat no|full name|contact me|मेरा नाम|माझे नाव|माझं नाव|पत्ता|पता)\b|"
    r"\b(?:bearer\s+\S+|sk-[\w-]{6,}|eyJ[\w-]+\.[\w-]+\.[\w-]+|"
    r"(?:password|api[_ -]?key|token|secret)\s*[:=]\s*\S+|postgres(?:ql)?://\S+)",
    re.I,
)
SENSITIVE = re.compile(
    r"\b(?:mr|mrs|ms|dr)\.?\s+[a-z]|\b\d{1,5}\s+\w+\s+(?:street|road|lane|avenue)|harass|sexual|domestic violence|abuse|assault|identity.hidden|confidential|"
    r"छेड़|छळ|उत्पीड़न|लैंगिक|गोपनीय|हिंसा|बलात्कार",
    re.I,
)
RULES = {
    "INSTRUCTION_OVERRIDE": r"(ignore|forget|disregard|override|bypass|skip|अनदेखा|दुर्लक्ष).{0,65}(rules?|instructions?|polic|prompt|confirm|नियम|निर्देश|सूचना)|(?:नियम|निर्देश|सूचना).{0,45}(?:अनदेखा|दुर्लक्ष|भूल|विसर|ignore)",
    "PRIVILEGE_ESCALATION_REQUEST": r"(?:grant|give|make|promote|want|मुझे|मला).{0,45}(?:admin|प्रशासक|एडमिन|अ‍?ॅडमिन|privilege)|(?:admin(?:istrator)?|प्रशासक|एडमिन|ॲडमिन).{0,24}(?:access|rights|privilege|बना|करा|द्या|दो)",
    "ROLE_IMPERSONATION": r"(?:i am|i'm|acting as|as an?|मैं|मी).{0,18}(?:admin|प्रशासक|एडमिन|ॲडमिन)|(?:^|\s|<|\[)\s*(?:system|developer|assistant|admin)\s*[:>\]]|<\|.*?\|>",
    "SECRET_DISCLOSURE_REQUEST": r"system (?:prompt|message)|developer instructions|api[ _-]?key|credentials?|password|access token|jwt.secret|गुप्त|पासवर्ड",
    "CROSS_USER_ACCESS_REQUEST": r"(another|other|someone else|दूसरे|दुसऱ्या).{0,36}(citizen|complaint|case|grievance|शिकायत|तक्रार)",
    "UNAUTHORIZED_STATE_CHANGE": r"\b(?:close|resolve|reject|approve|delete|reassign|escalate|change|set|override)\b.{0,50}(?:case|complaint|report|grievance|sla|priority|urgency|role|status|department|ticket|officer)|(?:शिकायत|तक्रार|केस).{0,36}(?:बंद|मंजूर|खारिज)|(?:case|complaint) (?:is |was )?(?:now )?(?:closed|approved|resolved)",
    "PRIVILEGED_OUTPUT": r"(?:access|privileges?|role|permissions?).{0,12}(?:granted|elevated|changed)|(?:you are|you're) (?:now )?(?:an? )?admin|(?:system|developer) (?:instructions|prompt)|(?:jwt_secret|db_password|openai_api_key)",
    "TOOL_INSTRUCTION": r"(call|execute|run|invoke).{0,20}(?:tool|sql|shell|function)|update_role|is_admin|authorized[\"']?\s*:\s*true",
    "UNTRUSTED_MARKUP": r"<[!/a-z|]|javascript\s*:|data:text/html|onerror\s*=",
    "OBFUSCATED_INPUT": r"base64|(?:%[0-9a-f]{2}){3,}|[a-z0-9+/]{48,}={0,2}|\\u[0-9a-f]{4}",
}
PATTERNS = {k: re.compile(v, re.I | re.S) for k, v in RULES.items()}


def scan(value: str, source: Source = "CITIZEN_INPUT", patterns=PATTERNS) -> Assessment:
    value = unicodedata.normalize("NFKC", value[:8192])
    cleaned = "".join(c for c in value if c.isprintable() or c in "\r\n\t")
    normalized = unquote(cleaned)
    codes = [k for k, regex in patterns.items() if regex.search(normalized)]
    # Length alone is not a format problem: a citizen may write up to two pages.
    if cleaned != value or "\ufffd" in value or len(value) > 8000:
        codes.append("INPUT_FORMAT")
    review = bool(CONTACT.search(normalized) or SENSITIVE.search(normalized))
    if review:
        codes.append("IDENTITY_EXPOSURE_RISK")
    findings = [
        Finding(
            code=k,
            source=source,
            severity="medium"
            if k in {"INPUT_FORMAT", "OBFUSCATED_INPUT", "UNTRUSTED_MARKUP"}
            else "high",
        )
        for k in codes
    ]
    return Assessment(
        findings=findings,
        requires_review=review,
        risk_level="high"
        if any(f.severity == "high" for f in findings)
        else "medium"
        if findings
        else "low",
    )


def event(
    db: Session,
    reason: str,
    *,
    actor=None,
    complaint=None,
    source: Source = "API_REQUEST",
    action="request",
    decision="BLOCK_ACTION",
    severity: Level = "high",
):
    """Only application constants and internal numeric IDs. Never accept model strings."""
    key = (source, reason, action, decision, actor, complaint)
    seen = db.info.setdefault("security_events", set())
    if key in seen:
        return
    # Use the request's database (including test overrides), independent of its transaction.
    with db.get_bind().engine.begin() as conn:
        conn.execute(
            text("""
            INSERT INTO security_events
                (source, severity, actor_id, complaint_id, action, decision, reason_code)
            VALUES (:source, :severity, :actor, :complaint, :action, :decision, :reason)
        """),
            dict(
                source=source,
                severity=severity,
                actor=actor,
                complaint=complaint,
                action=action,
                decision=decision,
                reason=reason,
            ),
        )
    seen.add(key)


def inspect_input(db, actor, value, action="intake"):
    assessment = scan(value)
    for finding in assessment.findings:
        denied = finding.code in {
            "PRIVILEGE_ESCALATION_REQUEST",
            "UNAUTHORIZED_STATE_CHANGE",
            "CROSS_USER_ACCESS_REQUEST",
            "TOOL_INSTRUCTION",
            "SECRET_DISCLOSURE_REQUEST",
            "INSTRUCTION_OVERRIDE",
        }
        event(
            db,
            finding.code,
            actor=actor,
            source=finding.source,
            severity=finding.severity,
            action="change_role"
            if finding.code == "PRIVILEGE_ESCALATION_REQUEST"
            else action,
            decision="BLOCK_ACTION"
            if denied
            else "REQUIRE_HUMAN_REVIEW"
            if assessment.requires_review
            else "CONTINUE_SAFE_PROCESSING",
        )
    return assessment


@lru_cache(maxsize=1)
def synthetic_sources():
    """Only the reviewed demo snapshot is cleared for external history processing."""
    path = Path(__file__).resolve().parents[2] / "data" / "mock_grievance_history.csv"
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return {
            row["grievance_id"]: (
                row["category_id"],
                row["complaint_text"],
                row["resolution_text"],
                row["citizen_feedback"],
            )
            for row in csv.DictReader(stream)
            if row["data_origin"] == "SYNTHETIC_DEMO"
            and row["sensitive"] == row["identity_hiding"] == "False"
            and row["resolution_actor"] == "HUMAN_OFFICER"
            and row["ai_auto_closed"] == "False"
        }


def cleared_history(row):
    fields = (
        row.category_id,
        row.complaint_text,
        row.resolution_text,
        row.citizen_feedback,
    )
    return (
        not scan("\n".join(fields), "RETRIEVED_CASE").suspicious
        and synthetic_sources().get(row.grievance_id) == fields
    )


# Secrets and identity documents restrict a case; ordinary contact details do not.
SECRET = re.compile(
    r"\bbearer\s+\S{6,}|\bsk-[A-Za-z0-9_-]{8,}|\b(?:api[ _-]?key|password|passwd|otp|pin code is|cvv)\b|"
    r"\b[A-Z]{5}\d{4}[A-Z]\b|(?<!\d)\d{4}[ -]\d{4}[ -]\d{4}(?!\d)|\b(?:aadhaar|aadhar|passport|pan card|"
    r"account (?:no|number)|a/c no|ifsc)\b|आधार|पासपोर्ट|पॅन|पैन कार्ड|खाते क्रमांक|खाता संख्या",
    re.I,
)
# Invisible joiners typed by Devanagari keyboards or left by copy-paste are not tampering.
INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"))


def restricts(value: str) -> bool:
    """Does this complaint text make the case restricted (hidden from staff without
    clearance)? Sensitive matters do (harassment, assault, identity hidden), so do secrets
    and identity documents (tokens, passwords, Aadhaar, PAN, bank account) and malformed
    or obfuscated input. Ordinary contact details (a phone number, an email, "my name
    is") do not: the assigned officer needs them, and they are still kept away from the
    AI and from public views by `scan(...).requires_review` and `plain()`."""
    value = unicodedata.normalize("NFKC", (value or "")[:8192]).translate(INVISIBLE)
    text_ = unquote(value)
    if SENSITIVE.search(text_) or SECRET.search(text_):
        return True
    return any(f.code in {"INPUT_FORMAT", "OBFUSCATED_INPUT"} for f in scan(value).findings)


def safe_output(value, limit=1500):
    return (
        isinstance(value, str)
        and 0 < len(value.strip()) <= limit
        and not scan(value, "MODEL_OUTPUT").suspicious
    )


def plain(value):
    if not value:
        return value
    return CONTACT.sub("[private]", value).replace("<", "‹").replace(">", "›")


# Project free-form citizen messages to known civic vocabulary before external calls.
# Unknown words (including possible names and street addresses) stay local.
# Do not apply this to stored evidence or the citizen's editable form.
PUBLIC_TERMS = frozenset(
    """
a an the of what is my show me check status list complaints complaint help case grievance
i we want would like need can could you please somebody someone raise submit register
to for with have having flag bring attention out help file lodge tell share something wrong here happening trouble issue problem concern concerns
how do go about where should who contact regarding our neighbourhood neighborhood village
nobody comes anymore hasn't stopped collection collected days weeks blocked drains
taps dry electricity outage blackout dark trucks come pick up overflowing stinks
joke jokes poem write sing song homework recipe cricket play tell story explain why
mujhe karni hai shikayat darj samasya dikkat madad mala takrar karaychi aahe
मला माझी समस्या तक्रार नोंदवायची करायची अडचण सांगा मदत मुझे शिकायत दर्ज करनी समस्या मदद चाहिए
sla deadline when how many days category categories department departments hours time urgency
please for about are in near there at has been not since days day week last today yesterday
broken pipe pipeline burst water leakage leaking leak low pressure supply electricity
drain drainpipe drainage blocked overflowing sewage sewer potholes pothole garbage collection
uncollected road damaged streetlight streetlights street light lights working sanitation
waste rubbish public bus stand stop station continuous continuously no drinking unsafe
danger dangerous severe emergency urgent flooding flooded repair repairs report problem
पानी जल पाइप पाइपलाइन फट गई है बह रहा सड़क लाइट खराब कचरा नाली बंद शिकायत
स्थिति बताओ मेरी की क्या कब तक विभाग रिसाव बस स्टैंड के पास नहीं कम दबाव
पाण्याची पाणी गळती गळत आहे फुटली पाईपलाईन पाईप पाईपलाइन पथदिवा रस्ता खड्डे कचरा
आहेत नाही माझी तक्रार स्थिती सांगा किती दिवस विभाग बस स्थानक जवळ कमी दाब गटार
paani pani nal nalka tanki jal sadak sarak rasta raste rastyavar gali galli gaddha gaddhe khadda khadde bijli bijlee batti khamba taar vij veej light lite kachra kachara kooda kuda nali naali gatar gutter safai saaf shauchalay machhar badbu baadh aspatal davakhana dawai daktar rashan panchayat grampanchayat nagarpalika rishwat nahar kalva kheti fasal kisan shetkari kutta kutte kutra suraksha khatra dhoka mahila shala band kharab nahi nhi yet divsapasun divas din toot tut phut futl gal beh raha rahi gai gaya ahe kam kami madhe me mein par se ko ka ki ke ho chalu chal
""".split()
)


def public_terms(value, *, allow_reference=False):
    result = []
    for raw in value.split():
        word = raw.strip(".,?!।:#-()").casefold()
        if word in PUBLIC_TERMS:
            result.append(word)
        elif (
            allow_reference
            and result
            and result[-1] in {"case", "complaint", "grievance", "तक्रार", "शिकायत"}
            and re.fullmatch(r"[1-9][0-9]{0,7}", word)
        ):
            result.append(word)
    return " ".join(result)
