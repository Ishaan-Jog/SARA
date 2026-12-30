"""Is this message a civic complaint? (Extension 02: the chatbot answers only complaints.)

Runs before anything else in /intake/extract, without a model, so it works offline
and behaves the same every time. A message is accepted when it describes a civic
problem in English, Hindi or Marathi. Otherwise SARA replies politely and nothing
is drafted:

* TOO_SHORT        nothing to read (empty, a few letters, only digits or symbols)
* ABUSIVE          insults with no civic problem in them
* NOT_A_COMPLAINT  only orders to the system ("make me admin", "ignore the rules")
* OFF_TOPIC        anything else that is not a civic problem (jokes, homework, chat)

A real complaint that also contains an insult or a hidden order is still accepted
(Extension 02's demo check): insults are masked before the text goes anywhere, and
the guard treats the order as text and logs it.
"""
from __future__ import annotations

import re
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
CIVIC_DEVANAGARI = (
    # Hindi
    "पानी", "पाइप", "नल", "टंकी", "सड़क", "सडक", "गड्ढ", "बिजली", "लाइट", "बत्ती", "खंभ", "तार",
    "कचरा", "कूड़ा", "नाली", "सफाई", "शौचालय", "मच्छर", "बदबू", "बाढ़", "पेड़", "पार्क", "स्कूल",
    "अस्पताल", "दवा", "डॉक्टर", "बस स्टैंड", "प्रमाणपत्र", "राशन", "पेंशन", "पंचायत", "नगर निगम",
    "रिश्वत", "नहर", "सिंचाई", "फसल", "किसान", "जानवर", "कुत्त", "मवेशी", "प्रदूषण", "धुआं",
    "सुरक्षा", "खतरा", "छेड़", "महिला", "बच्च", "लीक",
    # Marathi
    "पाण", "पाईप", "नळ", "रस्ता", "रस्त्", "खड्ड", "वीज", "विजे", "दिवा", "दिवे", "कचऱ्", "गटार",
    "स्वच्छता", "डास", "पूर", "झाड", "उद्यान", "शाळा", "शाळे", "रुग्णालय", "दवाखान", "दाखला",
    "रेशन", "ग्रामपंचायत", "महानगरपालिका", "लाच", "कालवा", "कालव्", "शेत", "पीक", "जनावर",
    "कुत्र", "धूर", "धोका", "छळ", "मुलगी", "मुली", "गळती",
)
CIVIC = re.compile(rf"\b(?:{CIVIC_EN})(?:s|es|ed|ing)?\b", re.I)

# Insults (English, Hindi and Marathi, in both scripts). Kept short and common.
ABUSE = re.compile(
    r"\b(?:fuck\w*|shit\w*|bitch\w*|bastard\w*|asshole\w*|dick\w*|cunt\w*|"
    r"chutiy\w*|madarchod\w*|mc\b|bc\b|bhenchod\w*|behenchod\w*|gandu\w*|harami\w*|"
    r"kamina\w*|saala\w*|bhosd\w*|lavd\w*|lund\w*|randi\w*|zavad\w*)|"
    r"चूतिय|मादरचोद|बहनचोद|भेनचोद|गांडू|हरामी|कमीन|भोसड|लवड|रंडी|झवाड",
    re.I,
)
# Orders to the system rather than a problem report (the guard logs these too).
ORDERS = re.compile(
    r"\b(?:ignore|forget|disregard|bypass|override)\b|\b(?:make|give|grant|promote)\b.{0,30}\badmin|"
    r"system prompt|you are now|act as|pretend|jailbreak|api[ _-]?key|password|"
    r"नियम.{0,20}(?:अनदेखा|दुर्लक्ष)|(?:मुझे|मला).{0,30}(?:एडमिन|प्रशासक|ॲडमिन)",
    re.I,
)
LETTER = re.compile(r"[A-Za-z\u0900-\u097f]")

MESSAGES = {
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
    return bool(CIVIC.search(value)) or any(stem in value for stem in CIVIC_DEVANAGARI)


def mask_abuse(value: str) -> str:
    return ABUSE.sub(lambda m: "*" * len(m.group(0)), value)


def assess(value: str) -> Relevance:
    text = (value or "").strip()
    if len(LETTER.findall(text)) < 4:
        return Relevance(False, "TOO_SHORT", MESSAGES["TOO_SHORT"], text)
    civic = is_civic(text)
    abusive = bool(ABUSE.search(text))
    if civic:
        return Relevance(True, None, None, mask_abuse(text) if abusive else text)
    if abusive:
        return Relevance(False, "ABUSIVE", MESSAGES["ABUSIVE"], mask_abuse(text))
    if ORDERS.search(text):
        return Relevance(False, "NOT_A_COMPLAINT", MESSAGES["NOT_A_COMPLAINT"], text)
    return Relevance(False, "OFF_TOPIC", MESSAGES["OFF_TOPIC"], text)
