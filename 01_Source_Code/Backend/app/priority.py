"""Holistic priority (Responsible AI rule 02): severity + urgency + affected population.

Separate from SLA risk. The number of duplicate reports only counts through the
affected population, on a log scale, so many reports of a minor issue do not
outrank one urgent, severe case.
"""
import math

SEVERITY = {"LOW": 0.25, "MEDIUM": 0.5, "HIGH": 0.75, "CRITICAL": 1.0}
WEIGHTS = {"severity": 0.4, "urgency": 0.3, "affected": 0.3}


def priority_score(default_priority: str | None, urgency: int, affected_people: int = 1) -> dict:
    if not isinstance(urgency, int) or not 1 <= urgency <= 5:
        raise ValueError("urgency must be an integer from 1 (least) to 5 (critical)")
    if not isinstance(affected_people, int) or affected_people < 1:
        raise ValueError("affected_people must be a positive integer")
    severity = SEVERITY.get((default_priority or "").upper(), 0.5)
    urgency_scaled = (urgency - 1) / 4
    affected_scaled = min(math.log10(affected_people) / 3, 1.0)  # 1 person = 0, 1000+ people = 1
    score = (WEIGHTS["severity"] * severity + WEIGHTS["urgency"] * urgency_scaled
             + WEIGHTS["affected"] * affected_scaled)
    return {
        "score": round(score, 4),
        "severity": severity,
        "urgency_scaled": round(urgency_scaled, 4),
        "affected_scaled": round(affected_scaled, 4),
        "affected_people": affected_people,
    }
