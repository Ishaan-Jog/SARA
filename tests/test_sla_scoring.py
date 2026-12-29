from datetime import datetime, timedelta, timezone

import pytest

from app.ai.sla_scoring import (
    calculate_backlog, calculate_sla_risk, smoothed_breach_rate, time_consumed
)
from app.priority import priority_score

T0 = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
DEADLINE = T0 + timedelta(hours=100)


def risk(hours, **kw):
    args = dict(created_at=T0, sla_deadline=DEADLINE, now=T0 + timedelta(hours=hours), urgency=3,
                department_breaches=32, department_total=46, category_breaches=11, category_total=17,
                work_units=7, capacity=20)
    args.update(kw)
    return calculate_sla_risk(**args)


def test_context_document_worked_example():
    # T=0.75, D=33/48, H=12/19, B=0.35  ->  R ~= 0.668 (section 11.1)
    r = risk(75)
    assert r.factors.T == pytest.approx(0.75)
    assert r.factors.D == pytest.approx(0.6875)
    assert r.factors.H == pytest.approx(12 / 19)
    assert r.factors.B == pytest.approx(0.35)
    assert r.score == pytest.approx(0.6675658, abs=1e-6)
    assert r.level == "watch"
    assert sum(r.contributions.values()) == pytest.approx(r.score)


def test_smoothing_without_history_is_neutral_with_warning():
    assert smoothed_breach_rate(0, 0) == 0.5
    r = risk(10, department_breaches=0, department_total=0)
    assert any("department" in w for w in r.warnings)


@pytest.mark.parametrize("breaches,total", [(-1, 3), (4, 3), (1.5, 3), (True, 3)])
def test_invalid_counts_rejected(breaches, total):
    with pytest.raises(ValueError):
        smoothed_breach_rate(breaches, total)


def test_backlog_bounds_and_missing_capacity():
    assert calculate_backlog(50, 10) == (1.0, None)
    value, warning = calculate_backlog(3, None)
    assert value == 0.5 and warning


def test_time_requires_aware_datetimes_and_valid_window():
    with pytest.raises(ValueError):
        time_consumed(datetime(2026, 1, 1), DEADLINE, T0)
    with pytest.raises(ValueError):
        time_consumed(T0, T0, T0)


def test_deadline_semantics():
    at = risk(100)
    assert at.deadline_reached and not at.overdue and "deadline_reached" in at.alert_reasons
    past = risk(101)
    assert past.overdue and "overdue" in past.alert_reasons


def test_overrides_trigger_review_even_with_low_score():
    calm = risk(1, department_breaches=0, department_total=40, category_breaches=0,
                category_total=40, work_units=0)
    assert not calm.requires_review
    critical = risk(1, urgency=5, department_breaches=0, department_total=40, category_breaches=0,
                    category_total=40, work_units=0)
    assert critical.requires_review and "critical_urgency" in critical.alert_reasons


def test_risk_output_is_labelled_as_heuristic():
    assert "not a probability" in risk(50).as_dict()["disclaimer"]


def test_priority_is_not_driven_by_report_count():
    one_severe = priority_score("CRITICAL", 5, 1)["score"]
    many_minor = priority_score("LOW", 2, 20)["score"]
    assert one_severe > many_minor
    assert priority_score("HIGH", 4, 500)["score"] > priority_score("HIGH", 4, 2)["score"]
    with pytest.raises(ValueError):
        priority_score("HIGH", 0)
