"""Explainable SLA risk scoring (AI-8). Pure functions only: no database, no network.

    R = 0.4T + 0.3D + 0.2H + 0.1B

T  fraction of the complaint's own SLA window already used, clamped to [0, 1]
D  department's historical breach rate, Laplace-smoothed: (b + 1) / (n + 2)
H  category's historical breach rate, Laplace-smoothed
B  current department work units / illustrative capacity, clamped to [0, 1]

R is a composite heuristic for attention ranking, NOT a probability of breach.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

WEIGHTS = {"T": 0.4, "D": 0.3, "H": 0.2, "B": 0.1}
WATCH_THRESHOLD = 0.60
HIGH_THRESHOLD = 0.75
NEAR_DEADLINE_T = 0.8
CRITICAL_URGENCY = 5
MIN_SAMPLES = 10
NEUTRAL = 0.5


@dataclass(frozen=True)
class RiskFactors:
    T: float
    D: float
    H: float
    B: float


@dataclass
class RiskMetrics:
    factors: RiskFactors
    contributions: dict
    score: float
    level: str
    elapsed_hours: float
    remaining_hours: float
    deadline_reached: bool
    overdue: bool
    department_samples: int
    category_samples: int
    warnings: list = field(default_factory=list)
    alert_reasons: list = field(default_factory=list)
    recommendation: str = ""
    requires_review: bool = False

    def as_dict(self) -> dict:
        return {
            "score": round(self.score, 4),
            "level": self.level,
            "factors": {k: round(v, 4) for k, v in vars(self.factors).items()},
            "contributions": {k: round(v, 4) for k, v in self.contributions.items()},
            "elapsed_hours": round(self.elapsed_hours, 2),
            "remaining_hours": round(self.remaining_hours, 2),
            "deadline_reached": self.deadline_reached,
            "overdue": self.overdue,
            "department_samples": self.department_samples,
            "category_samples": self.category_samples,
            "warnings": self.warnings,
            "alert_reasons": self.alert_reasons,
            "recommendation": self.recommendation,
            "requires_review": self.requires_review,
            "disclaimer": "Heuristic attention score, not a probability of breach.",
        }


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def require_aware_datetime(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be a timezone-aware datetime")
    return value


def smoothed_breach_rate(breaches: int, total: int) -> float:
    if isinstance(breaches, bool) or isinstance(total, bool):
        raise ValueError("counts must be integers")
    if not isinstance(breaches, int) or not isinstance(total, int):
        raise ValueError("counts must be integers")
    if total < 0 or breaches < 0 or breaches > total:
        raise ValueError("require 0 <= breaches <= total")
    return (breaches + 1) / (total + 2)


def calculate_backlog(work_units: int, capacity: int | None) -> tuple[float, str | None]:
    if not isinstance(work_units, int) or isinstance(work_units, bool) or work_units < 0:
        raise ValueError("work_units must be a non-negative integer")
    if capacity is None or capacity <= 0:
        return NEUTRAL, "No capacity configured: backlog set to neutral 0.5"
    return clamp(work_units / capacity), None


def time_consumed(created_at: datetime, sla_deadline: datetime, now: datetime) -> float:
    for value, name in ((created_at, "created_at"), (sla_deadline, "sla_deadline"), (now, "now")):
        require_aware_datetime(value, name)
    window = (sla_deadline - created_at).total_seconds()
    if window <= 0:
        raise ValueError("sla_deadline must be after created_at")
    return clamp((now - created_at).total_seconds() / window)


def calculate_sla_risk(*, created_at: datetime, sla_deadline: datetime, now: datetime, urgency: int,
                       department_breaches: int, department_total: int,
                       category_breaches: int, category_total: int,
                       work_units: int, capacity: int | None) -> RiskMetrics:
    if not isinstance(urgency, int) or not 1 <= urgency <= 5:
        raise ValueError("urgency must be an integer from 1 (least) to 5 (critical)")

    T = time_consumed(created_at, sla_deadline, now)
    D = smoothed_breach_rate(department_breaches, department_total)
    H = smoothed_breach_rate(category_breaches, category_total)
    B, backlog_warning = calculate_backlog(work_units, capacity)

    factors = RiskFactors(T=T, D=D, H=H, B=B)
    contributions = {k: WEIGHTS[k] * getattr(factors, k) for k in WEIGHTS}
    score = clamp(sum(contributions.values()))
    level = "high" if score >= HIGH_THRESHOLD else "watch" if score >= WATCH_THRESHOLD else "normal"

    warnings = []
    if department_total < MIN_SAMPLES:
        warnings.append(f"Only {department_total} historical department cases: D is weakly supported")
    if category_total < MIN_SAMPLES:
        warnings.append(f"Only {category_total} historical category cases: H is weakly supported")
    if backlog_warning:
        warnings.append(backlog_warning)

    deadline_reached = now >= sla_deadline
    overdue = now > sla_deadline
    reasons = []
    if level != "normal":
        reasons.append(f"risk_{level}")
    if T >= NEAR_DEADLINE_T:
        reasons.append("near_deadline")
    if urgency == CRITICAL_URGENCY:
        reasons.append("critical_urgency")
    if overdue:
        reasons.append("overdue")
    elif deadline_reached:
        reasons.append("deadline_reached")

    top = max(contributions, key=contributions.get)
    labels = {"T": "time already used", "D": "department's past delays",
              "H": "category's past delays", "B": "current backlog"}
    recommendation = (
        f"Supervisor review suggested. Largest factor: {labels[top]}." if reasons
        else "No intervention suggested."
    )

    return RiskMetrics(
        factors=factors, contributions=contributions, score=score, level=level,
        elapsed_hours=(now - created_at).total_seconds() / 3600,
        remaining_hours=(sla_deadline - now).total_seconds() / 3600,
        deadline_reached=deadline_reached, overdue=overdue,
        department_samples=department_total, category_samples=category_total,
        warnings=warnings, alert_reasons=reasons, recommendation=recommendation,
        requires_review=bool(reasons),
    )
