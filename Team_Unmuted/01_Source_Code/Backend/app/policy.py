"""Central deterministic Safety & Policy engine (SARA capability 02).

The Category Master (via the `category_policy` view) is the source of truth.
No LLM output can grant a permission here: model hints and low confidence can
only make a decision MORE conservative, never less.

Queues
  ROUTINE            normal department queue; AI analyses allowed
  HUMAN_REVIEW       an officer must check before any AI-assisted step
  RESTRICTED_REVIEW  sensitive / identity-hidden: cleared staff only, no external AI

Closure is never automatic. Every category's policy_note requires human or
citizen confirmation, so `requires_citizen_confirmation` is always True.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

POLICY_VERSION = "policy-v1"
CONFIDENCE_THRESHOLD = 0.75

RULES = {
    "UNMAPPED_CATEGORY": "Category is not linked to the official Category Master; an officer must classify it.",
    "SENSITIVE_CATEGORY": "Category Master marks this category Sensitive: restricted review, no external AI, never auto-closed.",
    "IDENTITY_HIDING": "Category Master requires identity hiding: restricted review with the citizen's identity masked.",
    "MODEL_FLAGGED_SENSITIVE": "Intake flagged possible sensitivity although the category is not sensitive: human review first.",
    "INTAKE_REQUIRES_REVIEW": "Intake flagged this report for human review.",
    "PERSONAL_DATA_IN_TEXT": "Text contains phone, email or ID numbers: not sent to external AI until an officer reviews it.",
    "LOW_CONFIDENCE": "Intake confidence is below the threshold: human review before AI-assisted handling.",
    "NOT_AUTO_RESOLUTION_ELIGIBLE": "Routed to the department; this category does not allow AI-proposed resolution.",
    "ELIGIBLE_ROUTINE": "Routed to the department; AI may prepare a resolution proposal for human approval.",
}

_PII_PATTERNS = [
    ("PHONE", re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")),
    ("AADHAAR", re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")),
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
]


@dataclass(frozen=True)
class CategoryRules:
    category_id: int
    code: str
    external_category_id: str | None
    mapped: bool
    sensitive: bool
    identity_hiding: bool
    auto_resolution_allowed: bool
    default_priority: str | None
    policy_note: str | None
    external_department_id: str | None


@dataclass(frozen=True)
class PolicyDecision:
    queue: str
    reason_code: str
    rule_text: str
    mask_identity: bool
    external_ai_allowed: bool
    ai_may_propose_resolution: bool
    requires_citizen_confirmation: bool = True
    policy_version: str = POLICY_VERSION

    @property
    def restricted(self) -> bool:
        return self.queue == "RESTRICTED_REVIEW"


def find_personal_data(value: str) -> list[str]:
    """Return the kinds of personal data found (e.g. ['PHONE']); empty if none."""
    return [kind for kind, pattern in _PII_PATTERNS if pattern.search(value or "")]


def redact_personal_data(value: str) -> str:
    for kind, pattern in _PII_PATTERNS:
        value = pattern.sub(f"[{kind}]", value or "")
    return value


def _decision(queue, code, *, mask, external_ai, propose) -> PolicyDecision:
    return PolicyDecision(
        queue=queue, reason_code=code, rule_text=RULES[code],
        mask_identity=mask, external_ai_allowed=external_ai,
        ai_may_propose_resolution=propose,
    )


def evaluate_policy(
    rules: CategoryRules | None,
    *,
    text_value: str = "",
    confidence: float | None = None,
    model_sensitive_hint: bool = False,
    threshold: float = CONFIDENCE_THRESHOLD,
) -> PolicyDecision:
    """Pure function: same inputs, same decision. Order matters: strictest rule first."""
    if rules is None or not rules.mapped:
        return _decision("HUMAN_REVIEW", "UNMAPPED_CATEGORY", mask=False, external_ai=False, propose=False)

    if rules.sensitive:
        return _decision("RESTRICTED_REVIEW", "SENSITIVE_CATEGORY",
                         mask=rules.identity_hiding, external_ai=False, propose=False)

    if rules.identity_hiding:
        return _decision("RESTRICTED_REVIEW", "IDENTITY_HIDING", mask=True, external_ai=False, propose=False)

    if model_sensitive_hint:
        return _decision("HUMAN_REVIEW", "MODEL_FLAGGED_SENSITIVE", mask=True, external_ai=False, propose=False)

    if find_personal_data(text_value):
        return _decision("HUMAN_REVIEW", "PERSONAL_DATA_IN_TEXT", mask=False, external_ai=False, propose=False)

    if confidence is not None and confidence < threshold:
        return _decision("HUMAN_REVIEW", "LOW_CONFIDENCE", mask=False, external_ai=True, propose=False)

    if not rules.auto_resolution_allowed:
        return _decision("ROUTINE", "NOT_AUTO_RESOLUTION_ELIGIBLE", mask=False, external_ai=True, propose=False)

    return _decision("ROUTINE", "ELIGIBLE_ROUTINE", mask=False, external_ai=True, propose=True)


# ---------------------------------------------------------------- database helpers

def load_category_rules(db: Session, category_id: int) -> CategoryRules | None:
    row = db.execute(
        text("SELECT * FROM category_policy WHERE category_id = :id"),
        {"id": category_id},
    ).mappings().one_or_none()
    return CategoryRules(**dict(row)) if row else None


def save_decision(db: Session, complaint_id: int, decision: PolicyDecision,
                  external_category_id: str | None) -> None:
    """Insert or refresh the stored decision for a complaint (idempotent)."""
    db.execute(
        text(
            """
            INSERT INTO complaint_policy_decisions (
                complaint_id, queue, reason_code, rule_text, mask_identity,
                external_ai_allowed, ai_may_propose_resolution,
                external_category_id, policy_version
            ) VALUES (
                :complaint_id, :queue, :reason_code, :rule_text, :mask_identity,
                :external_ai_allowed, :ai_may_propose_resolution,
                :external_category_id, :policy_version
            )
            ON CONFLICT (complaint_id) DO UPDATE SET
                queue = EXCLUDED.queue,
                reason_code = EXCLUDED.reason_code,
                rule_text = EXCLUDED.rule_text,
                mask_identity = EXCLUDED.mask_identity,
                external_ai_allowed = EXCLUDED.external_ai_allowed,
                ai_may_propose_resolution = EXCLUDED.ai_may_propose_resolution,
                external_category_id = EXCLUDED.external_category_id,
                policy_version = EXCLUDED.policy_version,
                decided_at = CURRENT_TIMESTAMP
            """
        ),
        {
            "complaint_id": complaint_id,
            "queue": decision.queue,
            "reason_code": decision.reason_code,
            "rule_text": decision.rule_text,
            "mask_identity": decision.mask_identity,
            "external_ai_allowed": decision.external_ai_allowed,
            "ai_may_propose_resolution": decision.ai_may_propose_resolution,
            "external_category_id": external_category_id,
            "policy_version": decision.policy_version,
        },
    )


def get_decision(db: Session, complaint_id: int) -> dict | None:
    row = db.execute(
        text("SELECT * FROM complaint_policy_decisions WHERE complaint_id = :id"),
        {"id": complaint_id},
    ).mappings().one_or_none()
    return dict(row) if row else None


def decide_for_complaint(db: Session, complaint, *, confidence: float | None = None,
                         model_sensitive_hint: bool = False) -> PolicyDecision:
    """Evaluate and persist the policy decision for a live complaint."""
    rules = load_category_rules(db, complaint.category_id) if complaint.category_id else None
    decision = evaluate_policy(
        rules,
        text_value=f"{complaint.title}\n{complaint.description}",
        confidence=confidence,
        model_sensitive_hint=model_sensitive_hint,
    )
    save_decision(db, complaint.id, decision, rules.external_category_id if rules else None)
    return decision
