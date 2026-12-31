"""Local transcription for editable complaint fields. Never send addresses to a provider."""
import re
import unicodedata

from anyascii import anyascii

from app.ai.location import TALUKAS

_NAMES = {alias: name for name, aliases in TALUKAS.items() for alias in aliases}
_NAMES.update({
    "पुणे": "Pune", "पुने": "Pune", "चिंचवड": "Chinchwad", "चिंचवड़": "Chinchwad",
    "पिंपरी": "Pimpri", "हवेली": "Haveli", "मुंबई": "Mumbai", "नाशिक": "Nashik",
    "शिवाजी": "Shivaji", "गांधी": "Gandhi", "चौक": "Chowk", "नगर": "Nagar",
    "बस": "Bus", "स्थानक": "Station", "स्टैंड": "Stand", "स्टँड": "Stand",
    "रोड": "Road", "मार्ग": "Marg", "बाजार": "Bazar", "वाडी": "Wadi",
})
_CONSONANTS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ",
                       "k kh g gh ng ch chh j jh ny t th d dh n t th d dh n p ph b bh m y r l v sh sh s h l".split(), strict=True))
_SIGNS = dict(zip("ािीुूृेैोौॉॅ्ंँः", ["a","i","i","u","u","ri","e","ai","o","au","o","e","","n","n","h"], strict=True))


def _word(match: re.Match) -> str:
    word = match.group()
    if word in _NAMES:
        return _NAMES[word]
    # Keep the inherent vowel between consonants, except at viramas and word ends.
    letters = []
    for i, c in enumerate(word):
        if c in _CONSONANTS:
            letters.append(_CONSONANTS[c])
            if i+1 < len(word) and word[i+1] in _CONSONANTS:
                letters.append("a")
        else:
            letters.append(_SIGNS.get(c, anyascii(c)))
    return "".join(letters).capitalize()


def transcribe(value: str) -> str:
    if value.isascii():
        return value
    value = unicodedata.normalize("NFC", value)
    value = re.sub("[ऀ-ॿ]+", _word, value)
    return anyascii(value).strip()


def english_title(value: str) -> str:
    titles = {"पाणी गळती": "Water leakage", "पानी का रिसाव": "Water leakage",
              "पाणी नाही": "No water supply", "पानी नहीं आ रहा": "No water supply"}
    return titles.get(value.strip()) or transcribe(value)
