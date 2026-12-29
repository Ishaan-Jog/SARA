"""Suggested urgency (1-5) from the citizen's own words and the category's priority.

Why this exists: before text reaches the model, Extension 02 reduces it to public
civic terms, so "live electric wire near the school, children walk here" arrives
as "the road near the dangerous". The model cannot judge urgency from that and
tends to answer 2. This runs on the server over the ORIGINAL text (which never
leaves it), so it can see danger, vulnerable people and how long the problem has
lasted. The model's guess only acts as a lower bound, and the citizen confirms
the final value in the chat.
"""
from __future__ import annotations

import re

PRIORITY_BASE = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}

# Each rule: (level, reason, pattern). English, Hindi, Marathi and romanised forms.
RULES: list[tuple[int, str, re.Pattern]] = [
    (5, "danger to people", re.compile(
        r"live\s*wire|electric\s*(?:wire|shock)|current\s*(?:lag|aa|ye)|shock|spark|short\s*circuit|fire|burning|"
        r"gas\s*leak|collaps|accident|injur|bleed|death|died|dead\b|drown|electrocut|"
        r"करंट|शॉक|आग|अपघात|जखमी|मृत्यू|बुडा|कोसळ|दुर्घटना|घायल|मौत|डूब|गिर\s*गया|ढह", re.I)),
    (4, "safety risk", re.compile(
        r"danger|hazard|unsafe|risk|sewage\s*(?:overflow|in|into)|overflow|flood|water\s*logg|open\s*manhole|"
        r"fell|falling|slipp|blocked\s*road|road\s*blocked|no\s*(?:drinking\s*)?water|contaminat|dirty\s*water|"
        r"धोका|धोकादायक|पूर|गटार\s*तुंब|पाणी\s*नाही|दूषित|खतरा|खतरनाक|बाढ़|पानी\s*नहीं|गंदा\s*पानी|"
        r"pani\s*nahi|paani\s*nahi", re.I)),
    (4, "vulnerable people affected", re.compile(
        r"child|children|kids|school|hospital|elderly|old\s*people|senior\s*citizen|pregnan|disabled|patient|"
        r"मुल|शाळा|रुग्ण|वृद्ध|बच्च|स्कूल|अस्पताल|बुजुर्ग|मरीज", re.I)),
    (2, "described as minor", re.compile(
        r"\bminor\b|\bsmall\b|not\s*urgent|no\s*hurry|whenever|किरकोळ|छोटा|छोटी|जल्दी\s*नहीं", re.I)),
]

DAYS = re.compile(r"(\d{1,3})\s*(?:\+\s*)?(?:days?|दिवस|दिन)", re.I)
WORD_DAYS = {"two": 2, "three": 3, "four": 4, "five": 5, "दोन": 2, "तीन": 3, "चार": 4, "पाच": 5, "दो": 2, "पांच": 5}
LONG = re.compile(r"week|month|weeks|months|आठवड|महिन|हफ्त|महीन", re.I)


def ongoing_days(text: str) -> int:
    best = 0
    for m in DAYS.finditer(text):
        best = max(best, int(m.group(1)))
    for word, n in WORD_DAYS.items():
        if re.search(rf"{word}\s*(?:days?|दिवस|दिन)", text, re.I):
            best = max(best, n)
    if LONG.search(text):
        best = max(best, 7)
    return best


def suggest_urgency(text: str, *, default_priority: str | None = None, model_hint: int | None = None) -> tuple[int, list[str]]:
    """Return (urgency 1-5, short reasons). Never below the category's priority or the model's guess."""
    text = text or ""
    reasons: list[str] = []
    level = PRIORITY_BASE.get((default_priority or "").upper(), 2)
    if default_priority:
        reasons.append(f"category priority {default_priority.upper()}")

    minor_only = True
    for rule_level, reason, pattern in RULES:
        match = pattern.search(text)
        if not match:
            continue
        if rule_level == 2:
            continue
        minor_only = False
        if rule_level > level:
            level = rule_level
        reasons.append(f'{reason} ("{match.group(0).strip()}")')

    days = ongoing_days(text)
    if days >= 3:
        level = min(5, level + 1)
        reasons.append(f"ongoing for {days} days or more" if days < 7 else "ongoing for a week or more")

    if minor_only and RULES[-1][2].search(text) and level > 2 and default_priority not in ("CRITICAL", "HIGH"):
        level = 2
        reasons.append("citizen called it minor")

    if model_hint and model_hint > level:
        level = model_hint
        reasons.append("AI estimate")
    return max(1, min(5, level)), reasons
