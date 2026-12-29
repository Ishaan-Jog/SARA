from pydantic import BaseModel

# Hard-blocked categories from grievance_category_master.csv
# sensitive=True, identity_hiding=True, auto_resolution_allowed=False
SENSITIVE_CATEGORY_IDS: frozenset[str] = frozenset({
    "C010",  # Exposed wire / electrical hazard (SLA: 1 day)
    "C017",  # Women safety / harassment concern (SLA: 1 day)
    "C018",  # Child safety / protection concern (SLA: 1 day)
    "C026",  # Threat / immediate public safety concern (SLA: 1 day)
    "C030",  # Confidential medical-service access concern (SLA: 3 days)
})

# Operational code -> Master CSV category_id bridge
CATEGORY_CODE_TO_MASTER_ID: dict[str, str] = {
    "pothole": "C001",
    "water_leakage": "C003",
    "low_water_pressure": "C004",
    "drainage": "C008",
    "streetlight": "C009",
    "garbage": "C011",
    "exposed_wire": "C010",
    "women_safety": "C017",
    "child_safety": "C018",
    "public_safety_threat": "C026",
    "confidential_medical": "C030",
}

DEFAULT_CONFIDENCE_THRESHOLD = 0.80


class PolicyDecision(BaseModel):
    master_category_id: str | None
    sensitive: bool
    identity_hiding: bool
    auto_resolution_allowed: bool
    route_to: str  # "auto_resolve_eligible" | "human_review"
    reason: str


def evaluate_policy(
    category_code: str | None = None,
    master_category_id: str | None = None,
    confidence: float = 0.0,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> PolicyDecision:
    resolved_id = master_category_id or (
        CATEGORY_CODE_TO_MASTER_ID.get(category_code) if category_code else None
    )

    if resolved_id in SENSITIVE_CATEGORY_IDS:
        return PolicyDecision(
            master_category_id=resolved_id,
            sensitive=True,
            identity_hiding=True,
            auto_resolution_allowed=False,
            route_to="human_review",
            reason=f"Category {resolved_id} is flagged Sensitive/Identity-Hiding. Auto-closure is strictly prohibited.",
        )

    if resolved_id is None:
        return PolicyDecision(
            master_category_id=None,
            sensitive=False,
            identity_hiding=False,
            auto_resolution_allowed=False,
            route_to="human_review",
            reason="Unknown or unmapped category. Routed to human review.",
        )

    if confidence < confidence_threshold:
        return PolicyDecision(
            master_category_id=resolved_id,
            sensitive=False,
            identity_hiding=False,
            auto_resolution_allowed=False,
            route_to="human_review",
            reason=f"Confidence {confidence:.2f} is below threshold {confidence_threshold:.2f}. Routed to human review.",
        )

    return PolicyDecision(
        master_category_id=resolved_id,
        sensitive=False,
        identity_hiding=False,
        auto_resolution_allowed=True,
        route_to="auto_resolve_eligible",
        reason=f"Category {resolved_id} passed policy gate and confidence threshold ({confidence:.2f}).",
    )