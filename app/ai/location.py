"""Read where a problem is from the citizen's own words, without a model.

The location never leaves SARA (the model only sees public keywords), so this is
what fills locality, taluka and PIN. It understands English, Hindi and Marathi,
in Devanagari or typed in English letters:

    "Pipeline burst near Shivaji Chowk, Nanded 431601"  -> Shivaji Chowk / Nanded / 431601
    "Islapur madhe light nahi"                          -> Islapur / Kinwat (taluka from the village)
    "शिवाजी चौकाजवळ पाणी गळत आहे, भोकर तालुका"           -> शिवाजी चौक / Bhokar
    "गांधी चौक के पास सड़क पर गड्ढा है"                   -> गांधी चौक

Talukas are the 16 in the official department directory; villages and their
talukas come from the history data, so naming only a village fills the taluka too.
A value found here is a suggestion: the citizen sees it and can change it.
"""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

DEV = "\u0900-\u097f"
DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# English name -> other spellings (Marathi, Hindi, common typing).
TALUKAS: dict[str, tuple[str, ...]] = {
    "Nanded": ("नांदेड", "नांदेड़", "नान्देड"),
    "Ardhapur": ("अर्धापूर", "अर्धापुर"),
    "Mudkhed": ("मुदखेड", "मुदखेड़"),
    "Bhokar": ("भोकर",),
    "Biloli": ("बिलोली",),
    "Degloor": ("देगलूर", "देगलुर", "Deglur"),
    "Kandhar": ("कंधार", "कन्धार"),
    "Loha": ("लोहा",),
    "Naigaon": ("नायगाव", "नायगांव", "Naigaon Bazar"),
    "Hadgaon": ("हदगाव", "हदगांव", "Hadgao"),
    "Kinwat": ("किनवट",),
    "Mahur": ("माहूर", "माहुर", "Mahoor"),
    "Dharmabad": ("धर्माबाद",),
    "Umri": ("उमरी",),
    "Himayatnagar": ("हिमायतनगर", "Himayat Nagar"),
    "Mukhed": ("मुखेड", "मुखेड़"),
}
# "लोहा" is also the Hindi word for iron: only a whole word counts, never "लोहे".
WHOLE_WORD_ONLY = {"लोहा", "उमरी"}

PLACE_EN = (r"nagar|chowk|chauk|colony|road|marg|peth|wadi|wada|galli|gali|lane|market|bazar|bazaar|ward|"
            r"sector|society|layout|square|circle|bus stand|bus stop|bus station|station|naka|phata|tanda|"
            r"temple|mandir|masjid|school|hospital|office|bank|park|ground|garden|bridge|chauraha")
PLACE_DEV = (r"नगर|चौक|कॉलनी|कालनी|रोड|मार्ग|पेठ|वाडी|वाडा|गल्ली|गली|बाजार|बाज़ार|वार्ड|मोहल्ला|स्टँड|स्टैंड|"
             r"स्थानक|नाका|फाटा|तांडा|मंदिर|मस्जिद|शाळा|स्कूल|रुग्णालय|अस्पताल|कार्यालय|बँक|बैंक|मैदान|पूल|पुल|चौराहा")
# Words that end a place name in an English sentence.
STOP_EN = (r"in|at|on|since|for|from|and|is|are|was|has|have|had|taluka|tal|tehsil|pin|pincode|which|where|"
           r"there|the water|water|road is|not|no|nahi|nahin|hai|aahe|ahe|madhe|mein|me|pe|par|se|la|kadun|"
           r"near|opposite|behind|beside|but|because|so|it|its|it's|please|kindly|sir|madam")
LEAD_STOP = {"the", "a", "an", "our", "my", "this", "that", "main", "big", "small", "old", "new", "one",
             "of", "on", "in", "at", "hamare", "hamari", "mere", "amchya", "majhya", "maza"}
LEAD_STOP_DEV = {"हमारे", "हमारी", "मेरे", "मेरी", "आमच्या", "माझ्या", "इस", "उस", "या", "त्या", "घर", "घरा", "मुख्य"}
# Sentence words before a Devanagari place name: everything up to the last one is dropped.
VERB_DEV = {"है", "हैं", "था", "थी", "गया", "गयी", "गई", "रहा", "रही", "नहीं", "और", "पर", "में", "से", "को",
            "आहे", "आहेत", "होते", "नाही", "आणि", "मध्ये", "वर", "गेला", "गेली", "पडला", "पडली"}
# English words before a place name: everything up to the last one is dropped ("pothole on Station Road").
CUT_EN = {"on", "in", "at", "of", "near", "opposite", "behind", "beside", "to", "from", "is", "are", "and",
          "hai", "aahe", "ahe", "pe", "par", "madhe", "mein", "la"}
NOT_A_PLACE = {"house", "home", "shop", "building", "area", "place", "side", "street", "road", "lane"}
# Postpositions fused to or following a Devanagari place name.
TRAIL_FUSED = re.compile(r"(?:च्या|ाच्या)?(?:जवळ|समोर|मागे|मागील|शेजारी|मध्ये|येथे|पासून)$")
TRAIL_WORD = re.compile(r"(?:\s+(?:च्या|जवळ|समोर|मागे|शेजारी|मध्ये|येथे|के\s*पास|के\s*सामने|के\s*पीछे|के\s*बगल|"
                        r"में|पर|से|का|की|के|ला))+$")


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", value.translate(DIGITS)).strip()


def _title(value: str) -> str:
    value = re.sub(r"\s+", " ", value).strip(" ,.-")
    return " ".join(w[:1].upper() + w[1:] if re.match(r"[a-z]", w) else w for w in value.split(" "))


def _word(name: str, *, trailing_ok: bool) -> str:
    """A pattern for one place name with word edges (Devanagari aware)."""
    body = re.escape(name).replace(r"\ ", r"\s*")
    if re.search(f"[{DEV}]", name):
        tail = "" if not trailing_ok or name in WHOLE_WORD_ONLY else f"[{DEV}]*"
        end = f"(?![{DEV}])" if not tail else ""
        return rf"(?<![{DEV}]){body}{tail}{end}"
    return rf"\b{body}\b"


@lru_cache(maxsize=1)
def _taluka_patterns() -> list[tuple[str, re.Pattern]]:
    out = []
    for english, others in TALUKAS.items():
        names = (english, *others)
        out.append((english, re.compile("|".join(_word(n, trailing_ok=True) for n in names), re.I)))
    return out


@lru_cache(maxsize=1)
def known_villages() -> dict[str, str]:
    """Village -> taluka from the history data (skips short or ambiguous names)."""
    path = Path(__file__).resolve().parents[2] / "data" / "mock_grievance_history.csv"
    villages: dict[str, str] = {}
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                taluka = (row.get("broad_location_taluka") or "").strip()
                place = (row.get("broad_location_locality") or "").strip()
                if taluka in TALUKAS and len(place) >= 4 and place.lower() not in {"ravi"}:
                    villages[place] = taluka
    except (OSError, csv.Error):
        pass
    return villages


def find_taluka(text: str) -> str | None:
    # Labelled first: "taluka Bhokar", "Bhokar taluka", "तालुका भोकर", "भोकर तालुक्यात".
    for english, pattern in _taluka_patterns():
        for match in pattern.finditer(text):
            around = text[max(0, match.start() - 15): match.end() + 15]
            if re.search(r"taluka|taluk|tehsil|tahsil|tal\.|तालुक|तहसील", around, re.I):
                return english
    for english, pattern in _taluka_patterns():
        if pattern.search(text):
            return english
    return None


def find_village(text: str) -> tuple[str, str] | None:
    for village, taluka in sorted(known_villages().items(), key=lambda kv: -len(kv[0])):
        if village.lower().endswith(" town"):
            continue
        if re.search(_word(village, trailing_ok=False), text, re.I):
            return village, taluka
    return None


def _clean_en(words: str) -> str | None:
    parts = [w for w in re.split(r"\s+", words.strip(" ,.-")) if w]
    cut = max((i for i, w in enumerate(parts) if w.lower() in CUT_EN), default=-1)
    parts = parts[cut + 1:]
    while parts and parts[0].lower() in LEAD_STOP:
        parts.pop(0)
    value = " ".join(parts)
    if len(re.findall(r"[A-Za-z]", value)) < 3 or value.lower() in NOT_A_PLACE:
        return None
    return _title(value)[:100]


def _clean_dev(words: str) -> str | None:
    value = TRAIL_WORD.sub("", words.strip(" ,.-।"))
    # A postposition fused to the last word: "चौकाजवळ" -> "चौक", "मंदिरासमोर" -> "मंदिर".
    fused = TRAIL_FUSED.sub("", value)
    if fused != value:
        value = re.sub("ा$", "", fused)
    parts = value.split()
    cut = max((i for i, w in enumerate(parts) if w in VERB_DEV), default=-1)
    parts = parts[cut + 1:]
    while parts and parts[0] in LEAD_STOP_DEV:
        parts.pop(0)
    value = " ".join(parts)
    return value[:100] if len(re.findall(f"[{DEV}]", value)) >= 2 else None


def find_locality(text: str) -> str | None:
    # 1. Labelled: "locality Shivaji Nagar", "village Thara", "गाव थारा".
    m = re.search(rf"\b(?:locality|area|colony|village|ward|landmark)\s*(?:is|:|-)?\s+([A-Za-z][\w .'-]{{1,60}}?)(?=\s*(?:[,.;\n]|\b(?:{STOP_EN})\b|\d|$))", text, re.I)
    if m and (value := _clean_en(m.group(1))):
        return value
    # 2. "near / opposite / behind X".
    m = re.search(rf"\b(?:near|opposite|opp\.?|behind|beside|next to|in front of|close to|outside|infront of)\s+(?:the\s+)?"
                  rf"([A-Za-z][\w'.-]*(?:\s+[A-Za-z][\w'.-]*){{0,4}}?)(?=\s*(?:[,.;\n]|\b(?:{STOP_EN})\b|\d|$))", text, re.I)
    if m and (value := _clean_en(m.group(1))):
        return value
    # 3. A named place: "Shivaji Chowk", "station road", "Gandhi Nagar".
    m = re.search(rf"((?:[A-Za-z][\w'.-]*\s+){{1,3}}(?:{PLACE_EN})(?:\s+(?:{PLACE_EN}))?)\b", text, re.I)
    if m and (value := _clean_en(m.group(1))) and len(value.split()) >= 2:
        return value
    # 4. Devanagari: "शिवाजी चौक", "गांधी नगर", "बस स्टैंड के पास", "मंदिराजवळ".
    m = re.search(rf"((?:[{DEV}]+\s+){{0,2}}[{DEV}]*(?:{PLACE_DEV})[{DEV}]*)", text)
    if m and (value := _clean_dev(m.group(1))):
        return value
    m = re.search(rf"((?:[{DEV}]+\s+){{0,2}}[{DEV}]+)\s*(?:के\s*(?:पास|सामने|पीछे|बगल)|च्या\s*(?:जवळ|समोर|मागे))", text)
    if m and (value := _clean_dev(m.group(1))):
        return value
    # 5. A known village from the history data.
    if found := find_village(text):
        return found[0]
    # 6. "<Taluka> town / city / शहर".
    m = re.search(r"\b([A-Za-z]{3,30})\s+(town|city|village|gaon|gav)\b", text, re.I)
    if m and m.group(1).lower() not in LEAD_STOP:
        return _title(f"{m.group(1)} {'Town' if m.group(2).lower() in {'town', 'city'} else m.group(2)}")
    return None


def find_pincode(text: str) -> str | None:
    m = re.search(r"(?<!\d)([1-9]\d{5})(?!\d)", text)
    return m.group(1) if m else None


def extract_location(value: str) -> dict[str, str | None]:
    text = _norm(value or "")
    locality = find_locality(text)
    taluka = find_taluka(text)
    if not taluka and (village := find_village(text)):
        taluka = village[1]
    if locality and taluka and locality.casefold() == taluka.casefold():
        locality = None  # the taluka alone is not a locality; SARA asks for it
    return {"locality": locality, "taluka": taluka, "pincode": find_pincode(text)}
