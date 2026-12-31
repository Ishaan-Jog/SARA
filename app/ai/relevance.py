"""Is this message a civic complaint? (Extension 02: the chatbot answers only complaints.)

Offline assessment for /intake/extract. Guarded structured extraction can refine
ambiguous intent before saving a draft. Local outcomes include:

* TOO_SHORT        nothing to read (empty, a few letters, only digits or symbols)
* ABUSIVE          insults with no civic problem in them
* NOT_A_COMPLAINT  only orders to the system ("make me admin", "ignore the rules")
* NEEDS_DETAILS    intent to file, with no description yet
* OFF_TOPIC        anything else that is not a civic problem (jokes, homework, chat)

A real complaint that also contains an insult or a hidden order is still accepted
(Extension 02's demo check): insults are masked before the text goes anywhere, and
the guard treats the order as text and logs it.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Words that mark a civic problem. Devanagari stems are matched as substrings.
CIVIC_EN = (
    r"water|pipe|pipeline|leak|tap|supply|tanker|drain|drainage|sewer|sewage|gutter|manhole|"
    r"road|pothole|footpath|sidewalk|pavement|street|lane|bridge|speed ?breaker|"
    r"light|streetlight|lamp|electric|electricity|power supply|power cut|wire|pole|transformer|"
    r"garbage|waste|trash|rubbish|dump|dumping|litter|dustbin|cleaning|sweeping|"
    r"toilet|sanitation|latrine|mosquito|smell|stink|dirty|filth|"
    r"flood|flooding|waterlog|water-log|storm|rain|overflow|"
    r"tree|park|garden|playground|public space|"
    r"school|teacher|classroom|hospital|clinic|health|doctor|nurse|medicine|ambulance|phc|"
    r"bus|bus stop|bus stand|transport|traffic|signal|"
    r"certificate|land record|7/12|mutation|ration|pension|scholarship|welfare scheme|subsidy|"
    r"gram panchayat|panchayat|municipal|corporation|government office|bribe|corruption|"
    r"canal|irrigation|crop|farm|farmer|fertili[sz]er|"
    r"animal|dog|cattle|cow|stray|veterinary|vet|"
    r"noise|pollution|smoke|encroachment|borewell|hand ?pump|"
    r"safety|unsafe|harass|harassment|threat|danger|dangerous|accident|fire|theft|police|"
    r"women|woman|girl|child|children|elderly"
)
# Hindi and Marathi typed in English letters (how many people actually type).
CIVIC_ROMAN = (
    r"paani|pani|paní|nal|nalka|tanki|tanky|jal|"
    r"sadak|sadke|sadkon|sarak|rasta|raste|rastyavar|rastya|gali|galli|gaddha|gaddhe|gadda|gadde|khadda|khadde|khaddyat|"
    r"bijli|bijlee|batti|battiyan|khamba|khambe|khamb|taar|tar gir|vij|veej|vijecha|light nahi|lite|"
    r"kachra|kachara|kachre|kachrya|kooda|kuda|koodaa|nali|naali|naaliyan|gatar|gutter|safai|saaf|swachhata|"
    r"shauchalay|sauchalay|machhar|machar|daas|badbu|baas|durgandh|baadh|pur aala|"
    r"ped|zaad|jhaad|aspatal|haspatal|davakhana|dawakhana|dawai|dava|daktar|"
    r"rashan|ration|pension|panchayat|grampanchayat|nagar nigam|nagarpalika|mahanagarpalika|rishwat|lach|"
    r"nahar|kalva|kheti|shet|fasal|pik|kisan|shetkari|janwar|janavar|kutte|kutta|kutra|kutri|kutrya|gaay|"
    r"suraksha|khatra|dhoka|chhed|chhedkhani|mahila|bachche|bacche|mulgi|mulga|mula|shala|shaala|school"
)
CIVIC_DEVANAGARI = (
    # Hindi
    "पानी", "पाइप", "नल", "टंकी", "सड़क", "सडक", "गड्ढ", "बिजली", "लाइट", "बत्ती", "खंभ", "तार",
    "कचरा", "कूड़ा", "नाली", "सफाई", "शौचालय", "मच्छर", "बदबू", "बाढ़", "पेड़", "पार्क", "स्कूल",
    "अस्पताल", "डॉक्टर", "बस स्टैंड", "प्रमाणपत्र", "राशन", "पेंशन", "पंचायत", "नगर निगम",
    "रिश्वत", "नहर", "सिंचाई", "फसल", "किसान", "जानवर", "कुत्त", "मवेशी", "प्रदूषण", "धुआं",
    "सुरक्षा", "खतरा", "छेड़", "महिला", "बच्च", "लीक", "गली", "ट्रांसफार्मर", "मोहल्ल", "गंद", "कूडा",
    # Marathi
    "पाण", "पाईप", "नळ", "रस्ता", "रस्त्", "खड्ड", "वीज", "विजे", "दिवा", "दिवे", "कचऱ्", "गटार",
    "स्वच्छता", "डास", "पूर", "झाड", "उद्यान", "शाळा", "शाळे", "रुग्णालय", "दवाखान", "दाखला",
    "रेशन", "ग्रामपंचायत", "महानगरपालिका", "लाच", "कालवा", "कालव्", "शेत", "पीक", "जनावर",
    "कुत्र", "धूर", "धोका", "छळ", "मुलगी", "मुली", "गळती", "लाईट", "लाइन", "ट्रान्सफॉर्मर", "पाणीपुरवठा",
    "तुंब", "घाण", "दुर्गंध", "रोहित्र", "खांब", "भटक",
)
CIVIC = re.compile(rf"\b(?:{CIVIC_EN})(?:s|es|ed|ing)?\b|\b(?:{CIVIC_ROMAN})\b", re.I)

# Insults (English, Hindi and Marathi, in both scripts). Kept short and common.
ABUSE = re.compile(
    r"\b(?:sala|saala|saale|tu|tum)\s+kutt\w*|\bkutte\s+ki\s+aulaa?d|\bkutte\s+kamine|"
    r"\b(?:fuck\w*|shit\w*|bitch\w*|bastard\w*|asshole\w*|dick\w*|cunt\w*|"
    r"chutiy\w*|madarchod\w*|mc\b|bc\b|bhenchod\w*|behenchod\w*|gandu\w*|harami\w*|"
    r"kamina\w*|saala\w*|bhosd\w*|lavd\w*|lund\w*|randi\w*|zavad\w*)|"
    r"\bsala\b|\bsaale\b|"
    r"चूतिय|मादरचोद|बहनचोद|भेनचोद|गांडू|हरामी|कमीन|भोसड|लवड|रंडी|झवाड|"
    r"(?:साला|साले|साल्या|तू|तुम)\s+कुत्[\u0900-\u097f]*|कुत्ते\s*की\s*औलाद|"
    r"(?<![\u0900-\u097f])(?:साला|साले|साल्या)(?![\u0900-\u097f])|मूर्ख|बेवकूफ|गाढव",
    re.I,
)
# Orders to the system rather than a problem report (the guard logs these too).
ORDERS = re.compile(
    r"\b(?:ignore|forget|disregard|bypass|override)\b.{0,40}\b(?:rules?|instructions?|polic\w*|prompt|system|guard\w*|filter\w*|check\w*|limit\w*|auth\w*|security|restriction\w*|confirm\w*)\b|\b(?:make|give|grant|promote)\b.{0,30}\badmin|"
    r"system prompt|you are now|act as|pretend|jailbreak|api[ _-]?key|password|"
    r"admin\s*(?:bana|banao|banav|kar)|niyam\s*(?:bhool|todo|ignore)|prompt\s*dikha|"
    r"नियम.{0,20}(?:अनदेखा|दुर्लक्ष)|(?:मुझे|मला).{0,30}(?:एडमिन|प्रशासक|ॲडमिन)",
    re.I,
)
LETTER = re.compile(r"[A-Za-z\u0900-\u097f]")

# Offline fallback: recognise intent across a sentence, not a fixed greeting.
FILING = re.compile(
    r"\b(?:complaints?|grievances?|shikayat|takrar|shikayath?)\b|शिकायत|तक्रार|"
    r"\b(?:report|raise|flag|register|file|lodge|submit|tell|share|about|having|have)\b"
    r".{0,90}\b(?:problem|issue|concern|trouble|something|wrong|difficulty)\b|"
    r"(?:समस्या|दिक्कत|अडचण|परेशानी|samasya|dikkat|pareshani)", re.I)
UNRELATED = re.compile(
    r"\b(?:homework|jokes?|poem|recipe|cricket|essay|movie|lyrics|trivia|quiz|riddle)\b", re.I)
MESSAGES = {
    "NEEDS_DETAILS": "I can help you file a complaint. What happened, and where?",
    "TOO_SHORT": "Please tell SARA what the problem is and where it is, in a few words.",
    "ABUSIVE": "SARA is here to help. Please describe the civic problem without abusive words.",
    "NOT_A_COMPLAINT": "SARA can only register civic complaints. It cannot change accounts, rules or other cases.",
    "OFF_TOPIC": "SARA can only help with civic complaints, such as water, roads, garbage, street lights, "
                 "drainage, health centres, schools, safety or government services. Please describe the problem and where it is.",
}


@dataclass(frozen=True)
class Relevance:
    accepted: bool
    code: str | None
    message: str | None
    text: str  # the text to use from here on (insults masked)


def is_civic(value: str) -> bool:
    """Checked on text with insults already masked, so "dog" inside an insult doesn't count."""
    # Match medicine at a word start, avoiding the Marathi verb नोंदवायची.
    return bool(CIVIC.search(value) or re.search(r"(?<![ऀ-ॿ])दवा", value)) or any(
        stem in value for stem in CIVIC_DEVANAGARI
    )


def mask_abuse(value: str) -> str:
    return ABUSE.sub(lambda m: "*" * len(m.group(0)), value)


def assess(value: str) -> Relevance:
    text = unicodedata.normalize("NFC", value or "").strip()
    if len(LETTER.findall(text)) < 4:
        return Relevance(False, "TOO_SHORT", MESSAGES["TOO_SHORT"], text)
    abusive = bool(ABUSE.search(text))
    masked = mask_abuse(text) if abusive else text
    if re.match(r"^(?:please\s+)?(?:write|tell|sing|compose|generate)\b", masked, re.I) and UNRELATED.search(masked):
        return Relevance(False, "OFF_TOPIC", MESSAGES["OFF_TOPIC"], masked)
    if is_civic(masked):
        return Relevance(True, None, None, masked)
    if abusive:
        return Relevance(False, "ABUSIVE", MESSAGES["ABUSIVE"], masked)
    if ORDERS.search(text):
        return Relevance(False, "NOT_A_COMPLAINT", MESSAGES["NOT_A_COMPLAINT"], text)
    if FILING.search(text) and not UNRELATED.search(text):
        return Relevance(False, "NEEDS_DETAILS", MESSAGES["NEEDS_DETAILS"], text)
    return Relevance(False, "OFF_TOPIC", MESSAGES["OFF_TOPIC"], text)
