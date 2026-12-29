import pytest

from app.policy import (
    CategoryRules, evaluate_policy, find_personal_data, redact_personal_data
)


def rules(**overrides):
    base = dict(
        category_id=1, code="C003", external_category_id="C003", mapped=True,
        sensitive=False, identity_hiding=False, auto_resolution_allowed=True,
        default_priority="HIGH", policy_note="note", external_department_id="D002",
    )
    base.update(overrides)
    return CategoryRules(**base)


def test_eligible_routine_case():
    d = evaluate_policy(rules(), text_value="Pipeline leaking near the bus stand")
    assert d.queue == "ROUTINE"
    assert d.reason_code == "ELIGIBLE_ROUTINE"
    assert d.external_ai_allowed and d.ai_may_propose_resolution
    assert d.requires_citizen_confirmation  # closure always needs the citizen


@pytest.mark.parametrize("value", [None, rules(mapped=False)])
def test_unmapped_category_goes_to_human_review_without_external_ai(value):
    d = evaluate_policy(value)
    assert d.queue == "HUMAN_REVIEW"
    assert d.reason_code == "UNMAPPED_CATEGORY"
    assert not d.external_ai_allowed


@pytest.mark.parametrize("confidence", [None, 0.1, 0.99])
@pytest.mark.parametrize("hint", [False, True])
def test_sensitive_is_always_restricted(confidence, hint):
    d = evaluate_policy(rules(sensitive=True, identity_hiding=True, auto_resolution_allowed=False),
                        confidence=confidence, model_sensitive_hint=hint)
    assert d.queue == "RESTRICTED_REVIEW"
    assert d.restricted
    assert not d.external_ai_allowed
    assert not d.ai_may_propose_resolution
    assert d.mask_identity


def test_identity_hiding_masks_identity():
    d = evaluate_policy(rules(identity_hiding=True))
    assert d.queue == "RESTRICTED_REVIEW" and d.mask_identity


def test_model_hint_can_only_make_policy_stricter():
    d = evaluate_policy(rules(), model_sensitive_hint=True)
    assert d.queue == "HUMAN_REVIEW"
    assert d.reason_code == "MODEL_FLAGGED_SENSITIVE"
    assert not d.external_ai_allowed


def test_high_confidence_cannot_unlock_a_sensitive_category():
    d = evaluate_policy(rules(sensitive=True), confidence=1.0)
    assert d.queue == "RESTRICTED_REVIEW"


def test_low_confidence_requires_review():
    d = evaluate_policy(rules(), confidence=0.4)
    assert d.queue == "HUMAN_REVIEW" and d.reason_code == "LOW_CONFIDENCE"
    assert not d.ai_may_propose_resolution


def test_not_auto_resolution_eligible():
    d = evaluate_policy(rules(auto_resolution_allowed=False), confidence=0.95)
    assert d.queue == "ROUTINE" and d.reason_code == "NOT_AUTO_RESOLUTION_ELIGIBLE"
    assert not d.ai_may_propose_resolution


def test_personal_data_blocks_external_ai():
    d = evaluate_policy(rules(), text_value="Call me on 9876543210")
    assert d.reason_code == "PERSONAL_DATA_IN_TEXT"
    assert not d.external_ai_allowed


def test_every_decision_explains_itself():
    for value in [None, rules(), rules(sensitive=True), rules(auto_resolution_allowed=False)]:
        d = evaluate_policy(value)
        assert d.reason_code and d.rule_text and d.policy_version


def test_personal_data_detection_and_redaction():
    sample = "Ph +91 9876543210, mail a.b@x.in, Aadhaar 1234 5678 9012"
    assert set(find_personal_data(sample)) == {"PHONE", "EMAIL", "AADHAAR"}
    redacted = redact_personal_data(sample)
    for secret in ("9876543210", "a.b@x.in", "1234 5678 9012"):
        assert secret not in redacted
    assert find_personal_data("Water pipeline leaking for 3 days near ward 12") == []
