"""AI Decision Receipt: what SARA decided about one grievance, and why.

Every line is read from records SARA already stored while handling the case:
the intake report, the policy decision, the agent run's own output, retrieved
historical cases, duplicate proposals, the SLA formula, the outboxes, human
reviews and the audit log. Nothing here is written by a language model, and
each item names the record it came from (``source``) so it can be checked.

Staff only (officer of the owning department, or admin), with the same access
rules as the case itself: a restricted case stays restricted.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import services
from app.ai.location import extract_location
from app.ai.sla_service import assess_risks

# Human-readable meaning of the reason codes the agents record.
REASONS = {
    "NO_EMBEDDING_MODEL": "the embedding model was not available (no AI key or the AI service was down)",
    "UNMAPPED_CATEGORY": "the category has no official mapping, so no history could be searched",
    "NOT_RISK_ELIGIBLE": "the case is not open, so no SLA risk was scored",
    "AGENT_ERROR": "the agent failed and the run continued without it",
}
DUPLICATE_RULE = "same category, within 72 hours, nearby location, semantic similarity at least 0.80"
SLA_FORMULA = "R = 0.4·T (time used) + 0.3·D (department load) + 0.2·H (history of late cases) + 0.1·B (backlog)"


def _rows(db: Session, sql: str, **params) -> list[dict]:
    return [dict(r) for r in db.execute(text(sql), params).mappings().all()]


def _one(db: Session, sql: str, **params) -> dict | None:
    row = db.execute(text(sql), params).mappings().first()
    return dict(row) if row else None


def _iso(value):
    return value.isoformat() if isinstance(value, datetime) else value


def _explain(reason: str | None) -> str | None:
    return REASONS.get(reason or "", reason)


def build_receipt(db: Session, complaint_id: int, user) -> dict:
    if user.role not in ("officer", "admin"):
        raise services.ServiceError(403, "The decision receipt is for staff")
    complaint = services.find_complaint(db, complaint_id, user)  # same access rules as the case
    cid = complaint.id
    uncertain: list[dict] = []

    # ---------------------------------------------------------------- understanding
    intake = _one(db, "SELECT id, original_text, requires_review, created_at FROM intake_reports "
                      "WHERE complaint_id = :c ORDER BY created_at DESC LIMIT 1", c=cid)
    saved_location = {"locality": complaint.locality, "taluka": complaint.taluka, "pincode": complaint.pincode}
    read_location = extract_location(intake["original_text"]) if intake else None
    if read_location:  # saved place names are written in English letters (app.transcription)
        from app.transcription import transcribe
        read_location = {k: (transcribe(v) if k != "pincode" and v and not v.isascii() else v)
                         for k, v in read_location.items()}
    location_notes = []
    if read_location:
        for field, value in saved_location.items():
            found = read_location.get(field)
            if found and value and found.casefold() != str(value).casefold():
                location_notes.append(f"{field}: read '{found}' from the citizen's words, saved '{value}' (confirmed or edited by the citizen)")
            elif not found and value:
                location_notes.append(f"{field}: not in the first message; given by the citizen when asked")
    if not complaint.pincode:
        uncertain.append({"item": "PIN code", "why": "the citizen did not give one", "source": f"complaints#{cid}"})
    if intake and intake["requires_review"]:
        uncertain.append({"item": "Category at intake", "why": "SARA could not tell the category or flagged the text, "
                          "so an officer reviews it", "source": f"intake_reports#{intake['id']}"})
    category = complaint.category
    understanding = {
        "category": {"code": category.code if category else None, "name": category.name if category else None,
                     "official_id": getattr(category, "external_category_id", None),
                     "how": "confirmed by the citizen before submitting", "source": f"complaints#{cid}"},
        "location": {**saved_location, "read_from_words": read_location, "notes": location_notes,
                     "how": "Read on SARA's server from the citizen's words; the AI never sees place names",
                     "source": f"intake_reports#{intake['id']}" if intake else f"complaints#{cid}"},
        "urgency": complaint.urgency,
    }

    # ---------------------------------------------------------------- policy
    decision = _one(db, "SELECT queue, reason_code, rule_text, mask_identity, external_ai_allowed, "
                        "ai_may_propose_resolution, external_category_id, policy_version, decided_at "
                        "FROM complaint_policy_decisions WHERE complaint_id = :c", c=cid)
    history = _rows(db, "SELECT id, policy_version, previous_dept_id, new_dept_id, previous_deadline, new_deadline, "
                        "reason_code, missing_fields, created_at FROM complaint_policy_history "
                        "WHERE complaint_id = :c ORDER BY created_at, id", c=cid)
    escalations = _rows(db, "SELECT id, trigger_type, from_level, to_level, new_owner_role, reason, triggered_by, "
                            "new_deadline, created_at FROM complaint_escalations WHERE complaint_id = :c "
                            "ORDER BY created_at, id", c=cid)
    if decision:
        verdict = ("restricted" if decision["queue"] == "RESTRICTED_REVIEW" else
                   "sent to human review" if decision["queue"] == "HUMAN_REVIEW" else "allowed (routine)")
    else:
        verdict = "restricted" if complaint.restricted else "not yet decided"
    policy = {
        "verdict": verdict,
        "rule": ({**{k: _iso(v) for k, v in decision.items()}, "source": f"complaint_policy_decisions#{cid}"}
                 if decision else None),
        "restricted": bool(complaint.restricted),
        "policy_version_at_registration": complaint.policy_version,
        "later_policy_changes": [{**{k: _iso(v) for k, v in h.items()}, "source": f"complaint_policy_history#{h['id']}"}
                                 for h in history],
        "escalations": [{**{k: _iso(v) for k, v in e.items()}, "source": f"complaint_escalations#{e['id']}"}
                        for e in escalations],
    }
    if complaint.missing_fields:
        uncertain.append({"item": "Policy questions", "why": "still unanswered: " + ", ".join(complaint.missing_fields),
                          "source": f"complaints#{cid}"})

    # ---------------------------------------------------------------- agent run
    run = _one(db, "SELECT id, run_id, status, attempts, last_error_code, result, created_at, updated_at "
                   "FROM agent_runs WHERE complaint_id = :c ORDER BY id DESC LIMIT 1", c=cid)
    result = (run or {}).get("result") or {}
    run_source = f"agent_runs#{run['id']}" if run else None
    if not run:
        uncertain.append({"item": "AI analysis", "why": "no agent run has been recorded for this case yet",
                          "source": None})
    elif run["status"] != "completed":
        uncertain.append({"item": "AI analysis", "why": f"the agent run is {run['status']}"
                          + (f" ({run['last_error_code']})" if run["last_error_code"] else ""), "source": run_source})
    for agent, status in (result.get("agents") or {}).items():
        if status in ("unavailable", "skipped", "failed", "error"):
            reason = (result.get(agent) or {}).get("reason") if isinstance(result.get(agent), dict) else None
            uncertain.append({"item": agent.replace("_", " ").capitalize(),
                              "why": f"{status}" + (f": {_explain(reason)}" if reason else ""), "source": run_source})

    # ---------------------------------------------------------------- historical cases
    memory = result.get("case_memory") or {}
    recommendation = _one(db, "SELECT id, status, steps, source_ids, model, created_at FROM case_recommendations "
                              "WHERE complaint_id = :c ORDER BY created_at DESC, id DESC LIMIT 1", c=cid)
    cited = set((recommendation or {}).get("source_ids") or memory.get("source_ids") or [])
    evidence = memory.get("evidence") or []
    refs = {}
    if evidence:
        ids = [e["grievance_id"] for e in evidence]
        for r in _rows(db, "SELECT grievance_id, category, subcategory, broad_location_taluka AS taluka, status, "
                           "resolution_date FROM demo_grievances WHERE grievance_id = ANY(:ids)", ids=ids):
            refs[r["grievance_id"]] = r
    retrieved = [{"reference": e["grievance_id"], "similarity": e["similarity"],
                  "cited_in_recommendation": e["grievance_id"] in cited,
                  **{k: _iso(v) for k, v in (refs.get(e["grievance_id"]) or {}).items() if k != "grievance_id"},
                  "source": run_source}
                 for e in sorted(evidence, key=lambda e: -e["similarity"])]
    history_section = {
        "status": memory.get("status") or ("not run" if not run else "not recorded"),
        "explanation": _explain(memory.get("reason")),
        "search": "Top 5 resolved cases of the same official category, similarity at least 0.45; sensitive cases are never searched",
        "retrieved": retrieved,
        "recommendation": ({"status": recommendation["status"], "steps": recommendation["steps"],
                            "cited_references": recommendation["source_ids"], "model": recommendation["model"],
                            "advisory_only": True, "source": f"case_recommendations#{recommendation['id']}"}
                           if recommendation else None),
    }
    if memory.get("top_similarity") is not None and memory["top_similarity"] < 0.6:
        uncertain.append({"item": "Historical cases", "why": f"weak match: best similarity {memory['top_similarity']}",
                          "source": run_source})

    # ---------------------------------------------------------------- duplicates
    proposals = _rows(db, """
        SELECT p.id, p.incoming_id, p.anchor_id, p.semantic_similarity, p.hours_apart, p.duplicate_score,
               p.status, p.proposed_at, p.reviewed_at, p.review_note, p.incident_id, u.username AS reviewed_by
        FROM duplicate_proposals p LEFT JOIN users u ON u.id = p.reviewed_by
        WHERE p.incoming_id = :c OR p.anchor_id = :c ORDER BY p.proposed_at, p.id""", c=cid)
    dup = result.get("duplicates") or {}
    items = []
    for p in proposals:
        other = p["anchor_id"] if p["incoming_id"] == cid else p["incoming_id"]
        if p["status"] == "pending":
            why = "suggested: passed every duplicate check; waiting for an admin"
        elif p["status"] in ("approved", "accepted", "linked"):
            why = f"confirmed as a duplicate by {p['reviewed_by'] or 'an admin'}"
        else:
            why = f"rejected by {p['reviewed_by'] or 'an admin'}" + (f": {p['review_note']}" if p["review_note"] else "")
        items.append({"other_case": other, "similarity": p["semantic_similarity"], "hours_apart": p["hours_apart"],
                      "score": p["duplicate_score"], "status": p["status"], "why": why, "reviewed_by": p["reviewed_by"],
                      **{k: _iso(p[k]) for k in ("proposed_at", "reviewed_at", "incident_id")},
                      "source": f"duplicate_proposals#{p['id']}"})
    if items:
        dup_summary = f"{len(items)} possible duplicate(s)"
    elif dup.get("status") == "none":
        dup_summary = f"No duplicate suggested: no other case met the rule ({DUPLICATE_RULE})"
    elif dup.get("status"):
        dup_summary = f"Not checked: {_explain(dup.get('reason')) or dup['status']}"
    else:
        dup_summary = "Not checked yet"
    duplicates = {"summary": dup_summary, "rule": DUPLICATE_RULE, "proposals": items,
                  "agent_status": dup.get("status"), "source": run_source}

    # ---------------------------------------------------------------- SLA risk
    alert = _one(db, "SELECT risk_score, risk_level, alert_details, active, first_seen_at, last_evaluated_at "
                     "FROM sla_risk_alerts WHERE complaint_id = :c", c=cid)
    current = assess_risks(db, complaint_id=cid, now=datetime.now(timezone.utc))
    risk = current[0]["risk"] if current else None
    sla = {
        "formula": SLA_FORMULA,
        "deadline": _iso(complaint.sla_deadline),
        "score_at_analysis": (result.get("sla") or {}).get("risk"),
        "current": ({k: risk[k] for k in ("score", "level", "factors", "contributions", "elapsed_hours",
                                          "remaining_hours", "overdue", "department_samples", "category_samples",
                                          "alert_reasons", "recommendation", "warnings")}
                    if risk else None),
        "current_source": "recomputed now from the same formula and data" if risk else None,
        "alert": ({**{k: _iso(v) for k, v in alert.items()}, "source": f"sla_risk_alerts#{cid}"} if alert else None),
        "note": "a heuristic attention score, not a probability of breach",
    }
    if risk:
        for warning in risk.get("warnings") or []:
            uncertain.append({"item": "SLA risk", "why": warning, "source": "sla formula"})
        if (risk.get("department_samples") or 0) < 5:
            uncertain.append({"item": "SLA risk", "why": "fewer than 5 past cases for this department, so the "
                              "history factor is a rough estimate", "source": "sla formula"})
    elif complaint.status not in ("Resolved", "Closed"):
        uncertain.append({"item": "SLA risk", "why": "could not be scored for this case", "source": "sla formula"})

    # ---------------------------------------------------------------- actions
    ai_events = _rows(db, "SELECT id, agent, action, model, confidence, reason_code, reasoning, created_at "
                          "FROM ai_audit_events WHERE complaint_id = :c ORDER BY created_at, id", c=cid)
    proposed = []
    if recommendation and recommendation["status"] == "recommendation":
        proposed.append({"action": f"Resolution steps ({len(recommendation['steps'] or [])}) for the officer",
                         "decided_by": "officer decides; AI never closes a case",
                         "source": f"case_recommendations#{recommendation['id']}"})
    for p in items:
        proposed.append({"action": f"Link with case #{p['other_case']} as a duplicate", "status": p["status"],
                         "source": p["source"]})
    if alert and alert.get("active"):
        proposed.append({"action": f"SLA attention ({alert['risk_level']})", "status": "raised to the supervisor",
                         "source": f"sla_risk_alerts#{cid}"})

    approved = [{"decision": p["why"], "by": p["reviewed_by"], "at": p["reviewed_at"], "source": p["source"]}
                for p in items if p["status"] != "pending"]
    for r in _rows(db, """SELECT e.id, e.verdict, e.status, e.review_note, e.decided_at, u.username
                          FROM evidence_reviews e LEFT JOIN users u ON u.id = e.reviewer_id
                          WHERE e.complaint_id = :c AND e.decided_at IS NOT NULL ORDER BY e.decided_at""", c=cid):
        approved.append({"decision": f"photo evidence {r['status']} (check said: {r['verdict']})", "by": r["username"],
                         "at": _iso(r["decided_at"]), "source": f"evidence_reviews#{r['id']}"})
    for a in _rows(db, "SELECT id, action, actor, created_at FROM audit_logs WHERE complaint_id = :c "
                       "AND actor NOT LIKE 'AI%' AND actor NOT LIKE 'SYSTEM%' ORDER BY created_at, id", c=cid):
        approved.append({"decision": a["action"], "by": a["actor"], "at": _iso(a["created_at"]),
                         "source": f"audit_logs#{a['id']}"})

    executed = [{"action": f"{e['agent']}: {e['action']}", "why": e["reasoning"], "model": e["model"],
                 "confidence": e["confidence"], "reason_code": e["reason_code"], "at": _iso(e["created_at"]),
                 "source": f"ai_audit_events#{e['id']}"} for e in ai_events]
    for n in _rows(db, "SELECT id, audience, template, channel, status, delivered_at FROM notification_outbox "
                       "WHERE complaint_id = :c ORDER BY id", c=cid):
        executed.append({"action": f"notify {n['audience']} ({n['template']}, {n['channel']})", "status": n["status"],
                         "at": _iso(n["delivered_at"]), "source": f"notification_outbox#{n['id']}"})
    for w in _rows(db, "SELECT id, event, mock_webhook_id, status, last_error, delivered_at FROM webhook_outbox "
                       "WHERE complaint_id = :c ORDER BY id", c=cid):
        executed.append({"action": f"webhook {w['event']} to {w['mock_webhook_id']}", "status": w["status"],
                         "error": w["last_error"], "at": _iso(w["delivered_at"]), "source": f"webhook_outbox#{w['id']}"})
    for e in escalations:
        if not str(e["triggered_by"] or "").startswith(("officer", "admin")):
            executed.append({"action": f"escalated {e['from_level']} → {e['to_level']}", "why": e["reason"],
                             "at": _iso(e["created_at"]), "source": f"complaint_escalations#{e['id']}"})

    # ---------------------------------------------------------------- evidence
    photos = _rows(db, "SELECT id, kind, uploader_role, taken_at, gps_lat FROM field_evidence WHERE complaint_id = :c", c=cid)
    if not photos:
        uncertain.append({"item": "Photo evidence", "why": "no photos uploaded", "source": None})
    elif not any(p["gps_lat"] is not None for p in photos):
        uncertain.append({"item": "Photo evidence", "why": "photos have no GPS location", "source": "field_evidence"})
    for r in _rows(db, "SELECT id, verdict, status FROM evidence_reviews WHERE complaint_id = :c AND decided_at IS NULL", c=cid):
        uncertain.append({"item": "Photo evidence", "why": f"check says '{r['verdict']}', waiting for a human",
                          "source": f"evidence_reviews#{r['id']}"})

    return {
        "complaint_id": cid,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "built_from": "stored agent outputs and audit records only; no language model writes this receipt",
        "agent_run": ({"status": run["status"], "attempts": run["attempts"], "run_id": str(run["run_id"]),
                       "queue": result.get("queue"), "reason_code": result.get("reason_code"),
                       "finished_at": _iso(run["updated_at"]), "source": run_source} if run else None),
        "understanding": understanding,
        "policy": policy,
        "history": history_section,
        "duplicates": duplicates,
        "sla": sla,
        "actions": {"proposed": proposed, "approved_by_human": approved, "executed": executed},
        "uncertain": uncertain,
    }
