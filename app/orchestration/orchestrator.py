"""AI-9 multi-agent orchestration.

One run per confirmed complaint version:

  policy gate -> (restricted / review?) -> embedding (reuse if current)
     -> Case Memory | Duplicate Detection | SLA risk | Recurrence   (independent, read-only)
     -> validated write stage: recommendation, pending duplicate proposals, SLA alert,
        notifications + mock webhooks, AI_SYSTEM audit events   (one transaction)

Rules kept from the context document:
  * no DB session is held across a network call;
  * concurrent analyses each open their own session (never share one);
  * analyses are read-only; every consequential write happens in the write stage;
  * a failed analysis never touches the complaint record;
  * no AI action changes a complaint's status, deadline or escalation time.
"""
from __future__ import annotations

import asyncio
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import observability, policy
from app.ai.case_memory import CaseMemoryRequest, RecommendationDraft
from app.ai.case_retriever import CategoryPolicy, RetrievedCase, get_category_policy, retrieve_cases
from app.ai.incident_service import IncidentError, create_proposals, find_candidates
from app.ai.llm import LLMError
from app.ai.sla_service import assess_risks, find_recurrences, upsert_alert
from app.ai.vector_store import (
    EMBEDDING_MODEL, calculate_source_hash, prepare_complaint_text, upsert_embedding,
)
from app.models import ComplaintEmbedding
from app.orchestration import actions, jobs
from app.priority import priority_score

POLICY_MODEL = f"deterministic-{policy.POLICY_VERSION}"
TRANSIENT_ERRORS = (LLMError, OperationalError, TimeoutError, ConnectionError)


@dataclass
class Dependencies:
    """Everything external, injectable so tests never call a paid API."""
    session_factory: Callable[[], Session]
    # None = offline (no OPENAI_API_KEY): policy gate, SLA, notifications and work orders
    # still run; case memory and duplicate detection are reported as unavailable.
    embed: Callable[[str], Sequence[float]] | None
    recommend: Callable[[CaseMemoryRequest, CategoryPolicy, list[RetrievedCase]], RecommendationDraft] | None
    chat_model: str
    concurrent: bool = True
    now: Callable[[], datetime] = field(default=lambda: datetime.now(timezone.utc))


def default_dependencies() -> Dependencies:
    from app.ai.case_memory import generate_recommendation
    from app.ai.embeddings import EmbeddingConfig, embed_text
    from app.ai.llm import create_client
    from app.database import SessionLocal

    try:
        client = create_client()
    except LLMError:
        # No key: run the agents that need no model rather than stopping all actions.
        return Dependencies(session_factory=SessionLocal, embed=None, recommend=None, chat_model="offline")
    config = EmbeddingConfig.from_env()
    model = os.getenv("OPENAI_MODEL", "gpt-6-luna")
    return Dependencies(
        session_factory=SessionLocal,
        embed=lambda value: embed_text(text=value, client=client, config=config),
        recommend=lambda request, pol, cases: generate_recommendation(request, pol, cases, client, model),
        chat_model=model,
    )


class StaleSource(Exception):
    pass


def _load(db: Session, complaint_id: int) -> dict:
    row = db.execute(
        text(
            """
            SELECT c.id, c.title, c.description, c.category_id, c.department_id, c.status,
                   c.urgency, c.sla_deadline, d.name AS department_name
            FROM complaints c JOIN departments d ON d.id = c.department_id
            WHERE c.id = :id
            """
        ),
        {"id": complaint_id},
    ).mappings().one()
    return dict(row)


def _decision_from_row(row: dict) -> policy.PolicyDecision:
    return policy.PolicyDecision(
        queue=row["queue"], reason_code=row["reason_code"], rule_text=row["rule_text"],
        mask_identity=row["mask_identity"], external_ai_allowed=row["external_ai_allowed"],
        ai_may_propose_resolution=row["ai_may_propose_resolution"], policy_version=row["policy_version"],
    )


# ---------------------------------------------------------------- analyses (read-only)

def _case_memory(deps, complaint_id, rules, embedding, source_text) -> dict:
    category = rules.external_category_id if rules else None
    with observability.observe("case-memory", as_type="retriever",
                               input={"category_id": category, "top_k": 5, "min_similarity": 0.45}) as span:
        result = _case_memory_inner(deps, rules, embedding, source_text)
        observability.record(span, output={k: v for k, v in result.items() if k != "steps"},
                             metadata={"retrieved": [c["grievance_id"] for c in result.get("evidence", [])]})
        result.pop("evidence", None)
        return result


def _case_memory_inner(deps, rules, embedding, source_text) -> dict:
    if rules is None or not rules.external_category_id:
        return {"status": "skipped", "reason": "UNMAPPED_CATEGORY"}
    if embedding is None or deps.recommend is None:
        return {"status": "unavailable", "reason": "NO_EMBEDDING_MODEL"}
    with deps.session_factory() as db:
        historical_policy = get_category_policy(db, rules.external_category_id)
        cases = retrieve_cases(db=db, query_embedding=embedding, category_id=rules.external_category_id,
                               top_k=5, min_similarity=0.45)
    evidence = [{"grievance_id": c.grievance_id, "similarity": round(c.similarity, 4)} for c in cases]
    if not cases:
        return {"status": "insufficient_evidence", "steps": [], "source_ids": [], "cases": 0, "evidence": []}
    request = CaseMemoryRequest(text=source_text[:3000], category_id=rules.external_category_id,
                                language="unknown")
    with observability.observe("case-memory-recommendation", as_type="generation", model=deps.chat_model,
                               input={"category_id": rules.external_category_id,
                                      "evidence": evidence}) as generation:
        draft = deps.recommend(request, historical_policy, cases)  # validates every citation
        steps = [s.model_dump() for s in draft.steps]
        observability.record(generation, output={
            "steps": len(steps), "cited_case_ids": sorted({s["source_id"] for s in steps}),
            "citations_validated": True})
    return {
        "status": "recommendation" if steps else "insufficient_evidence",
        "steps": steps,
        "source_ids": sorted({s["source_id"] for s in steps}),
        "cases": len(cases),
        "top_similarity": round(max(c.similarity for c in cases), 4),
        "evidence": evidence,
    }


def _duplicates(deps, complaint_id) -> dict:
    with observability.observe("duplicate-detection", as_type="tool",
                               input={"complaint_id": complaint_id, "window_hours": 72,
                                      "min_similarity": 0.80}) as span:
        with deps.session_factory() as db:
            try:
                candidates = find_candidates(db, complaint_id)
            except IncidentError as exc:
                result = {"status": "skipped", "reason": str(exc), "candidates": 0}
                observability.record(span, output=result)
                return result
        result = {
            "status": "candidates" if candidates else "none",
            "candidates": len(candidates),
            "best_score": round(max((c.duplicate_score for c in candidates), default=0.0), 4),
        }
        observability.record(span, output=result, metadata={"anchor_ids": [c.anchor_id for c in candidates]})
        return result


def _sla(deps, complaint_id) -> dict:
    with observability.observe("sla-intelligence", as_type="evaluator",
                               input={"complaint_id": complaint_id,
                                      "formula": "R = 0.4T + 0.3D + 0.2H + 0.1B"}) as span:
        with deps.session_factory() as db:
            found = assess_risks(db, complaint_id=complaint_id, now=deps.now())
        if not found:
            observability.record(span, output={"status": "skipped", "reason": "NOT_RISK_ELIGIBLE"})
            return {"status": "skipped", "reason": "NOT_RISK_ELIGIBLE"}
        risk = found[0]["risk"]
        observability.record(span, output={k: risk[k] for k in (
            "score", "level", "factors", "contributions", "alert_reasons", "requires_review", "warnings")})
        return {"status": "assessed", "assessment": found[0]}


def _recurrence(deps, complaint_id) -> dict:
    with observability.observe("recurrence", as_type="tool",
                               input={"complaint_id": complaint_id, "window_days": 180}) as span:
        with deps.session_factory() as db:
            result = find_recurrences(db, complaint_id)
        observability.record(span, output={"status": result.get("status"),
                                           "matches": [m["complaint_id"] for m in result.get("matches", [])]})
        return result


def _guard(fn, *args) -> dict:
    """Run one analysis; a failure is recorded, never allowed to sink the whole run."""
    try:
        return fn(*args)
    except Exception as exc:  # noqa: BLE001 - recorded as a safe error code
        return {"status": "error", "error_code": type(exc).__name__}


def _run_analyses(deps, complaint_id, rules, embedding, source_text) -> dict:
    tasks = {
        "case_memory": (_case_memory, deps, complaint_id, rules, embedding, source_text),
        "duplicates": (_duplicates, deps, complaint_id),
        "sla": (_sla, deps, complaint_id),
        "recurrence": (_recurrence, deps, complaint_id),
    }
    if not deps.concurrent:
        return {name: _guard(*spec) for name, spec in tasks.items()}

    async def gather():
        results = await asyncio.gather(*(asyncio.to_thread(_guard, *spec) for spec in tasks.values()))
        return dict(zip(tasks, results))

    return asyncio.run(gather())


# ---------------------------------------------------------------- the run

def _ensure_embedding(deps, complaint_id, source_text, source_hash) -> list[float]:
    with observability.observe("embedding", as_type="embedding", model=EMBEDDING_MODEL,
                               input={"complaint_id": complaint_id, "source_hash": source_hash}) as span:
        vector, reused = _embedding_inner(deps, complaint_id, source_text, source_hash)
        observability.record(span, output={"reused_stored_vector": reused, "dimensions": len(vector)})
        return vector


def _embedding_inner(deps, complaint_id, source_text, source_hash) -> tuple[list[float], bool]:
    with deps.session_factory() as db:
        existing = db.get(ComplaintEmbedding, complaint_id)
        if existing is not None and existing.source_hash == source_hash \
                and existing.embedding_model == EMBEDDING_MODEL:
            return list(existing.embedding), True

    vector = list(deps.embed(source_text))  # network call: no session open

    with deps.session_factory() as db:
        current = _load(db, complaint_id)
        if calculate_source_hash(prepare_complaint_text(current["title"], current["description"])) != source_hash:
            raise StaleSource("Complaint text changed during the run")
        upsert_embedding(db=db, complaint_id=complaint_id, embedding=vector, source_text=source_text)
        db.commit()
    return vector, False


def run_job(job: dict, deps: Dependencies) -> str:
    """Execute one claimed job inside one Langfuse trace. Returns the final job status."""
    with observability.trace(
        "sara-complaint-workflow", trace_name="complaint-workflow", tags=["sara", "agent-run"],
        input={"complaint_id": job["complaint_id"], "run_id": str(job["run_id"]), "attempt": job["attempts"]},
    ) as (root, trace_info):
        status = _run_job(job, deps, trace_info)
        observability.record(root, output={"status": status})
        if status == "failed":
            observability.record(root, level="ERROR", status_message="run failed")
        return status


def _run_job(job: dict, deps: Dependencies, trace_info: dict) -> str:
    complaint_id, run_id, source_hash = job["complaint_id"], job["run_id"], job["source_hash"]
    try:
        # 1. Policy gate on server-side data only.
        with deps.session_factory() as db:
            complaint = _load(db, complaint_id)
            source_text = prepare_complaint_text(complaint["title"], complaint["description"])
            if calculate_source_hash(source_text) != source_hash:
                raise StaleSource("Complaint text changed after the job was queued")
            rules = policy.load_category_rules(db, complaint["category_id"]) if complaint["category_id"] else None
            stored = policy.get_decision(db, complaint_id)
            decision = _decision_from_row(stored) if stored else policy.evaluate_policy(
                rules, text_value=f"{complaint['title']}\n{complaint['description']}")
        with observability.observe("policy-gate", as_type="guardrail", input={
                "category_code": rules.code if rules else None,
                "official_category": rules.external_category_id if rules else None,
                "decision_source": "stored at registration" if stored else "evaluated now"}) as span:
            observability.record(span, output={
                "queue": decision.queue, "reason_code": decision.reason_code, "rule": decision.rule_text,
                "mask_identity": decision.mask_identity, "external_ai_allowed": decision.external_ai_allowed,
                "ai_may_propose_resolution": decision.ai_may_propose_resolution,
                "policy_version": decision.policy_version})

        # 2. Analyses only when policy allows text to reach external AI.
        analyses = {}
        if decision.external_ai_allowed:
            embedding = None
            if deps.embed is not None:
                try:
                    embedding = _ensure_embedding(deps, complaint_id, source_text, source_hash)
                except LLMError:
                    # Retry while attempts remain; on the last attempt carry on without the model,
                    # so routing, SLA alerts, notifications and work orders are never lost.
                    if job.get("attempts", 1) < job.get("max_attempts", 1):
                        raise
                    embedding = None
            analyses = _run_analyses(deps, complaint_id, rules, embedding, source_text)
            if embedding is None:
                analyses["duplicates"] = {"status": "unavailable", "reason": "NO_EMBEDDING_MODEL"}

        final = "completed" if decision.queue == "ROUTINE" else "needs_review"
        with observability.observe("decision", as_type="chain", input={
                "queue": decision.queue,
                "analyses": {name: result.get("status") for name, result in analyses.items()}}) as span:
            observability.record(span, output={
                "run_status": final,
                "human_review": decision.queue != "ROUTINE",
                "ai_may_propose_resolution": decision.ai_may_propose_resolution,
                "external_ai_used": decision.external_ai_allowed})

        # 3. Validated write stage, one transaction.
        with observability.observe("actions", as_type="tool") as span:
            with deps.session_factory() as db:
                summary = _write_stage(db, deps, job, complaint, rules, decision, analyses)
                if trace_info:
                    summary["trace"] = trace_info
                jobs.finish(db, job["id"], final, result=summary)
                db.commit()
            observability.record(span, output={"actions": summary.get("actions", [])})
        return final

    except StaleSource:
        with deps.session_factory() as db:
            jobs.finish(db, job["id"], "failed", error_code="STALE_SOURCE")
            db.commit()
        return "failed"
    except TRANSIENT_ERRORS as exc:
        with deps.session_factory() as db:
            status = jobs.schedule_retry(db, job, type(exc).__name__, now=deps.now())
            db.commit()
        return status
    except Exception as exc:  # noqa: BLE001 - permanent failure, complaint untouched
        with deps.session_factory() as db:
            jobs.finish(db, job["id"], "failed", error_code=type(exc).__name__)
            db.commit()
        return "failed"


def _write_stage(db, deps, job, complaint, rules, decision, analyses) -> dict:
    cid, run_id = complaint["id"], job["run_id"]
    key = f"{run_id}"
    summary = {"queue": decision.queue, "reason_code": decision.reason_code, "actions": []}

    actions.record_ai_event(
        db, cid, agent="policy-agent", action=f"queue {decision.queue}", model=POLICY_MODEL,
        reason_code=decision.reason_code, reasoning=decision.rule_text, run_id=run_id,
        details={"mask_identity": decision.mask_identity,
                 "external_ai_allowed": decision.external_ai_allowed,
                 "ai_may_propose_resolution": decision.ai_may_propose_resolution},
    )

    webhook_id = actions.department_webhook_id(
        db, complaint["department_id"], rules.external_department_id if rules else None)
    affected = 1
    prio = priority_score(rules.default_priority if rules else None, complaint["urgency"], affected)

    # ---- restricted and review paths: no complaint text leaves the backend
    if decision.queue == "RESTRICTED_REVIEW":
        actions.enqueue_notification(db, cid, audience="restricted_queue", template="restricted_case_received",
                                     payload={"complaint_id": cid, "reason_code": decision.reason_code},
                                     dedupe_key=f"{key}:restricted_queue")
        actions.enqueue_webhook(db, cid, mock_webhook_id=webhook_id, event="restricted_case.assigned",
                                payload={"complaint_id": cid, "reason_code": decision.reason_code},
                                dedupe_key=f"{key}:restricted_webhook")
        actions.enqueue_notification(db, cid, audience="citizen", template="received_confidential",
                                     payload={"complaint_id": cid,
                                              "message": "Received. Your case is handled confidentially by an authorised officer."},
                                     dedupe_key=f"{key}:citizen")
        summary["actions"] += ["restricted_queue_notified", "citizen_notified"]
        return summary

    if decision.queue == "HUMAN_REVIEW" and not decision.external_ai_allowed:
        actions.enqueue_notification(db, cid, audience="review_queue", template="human_review_needed",
                                     payload={"complaint_id": cid, "reason_code": decision.reason_code},
                                     dedupe_key=f"{key}:review_queue")
        actions.enqueue_notification(db, cid, audience="citizen", template="received_under_review",
                                     payload={"complaint_id": cid, "department": complaint["department_name"]},
                                     dedupe_key=f"{key}:citizen")
        summary["actions"] += ["review_queue_notified", "citizen_notified"]
        return summary

    # ---- Case Memory
    cm = analyses.get("case_memory", {})
    summary["case_memory"] = {k: v for k, v in cm.items() if k != "steps"}
    if cm.get("status") in ("recommendation", "insufficient_evidence"):
        actions.store_recommendation(db, cid, run_id=run_id, source_hash=job["source_hash"],
                                     status=cm["status"], steps=cm.get("steps", []),
                                     source_ids=cm.get("source_ids", []), model=deps.chat_model)
        actions.record_ai_event(
            db, cid, agent="case-memory-agent", action=cm["status"], model=deps.chat_model,
            confidence=cm.get("top_similarity"), run_id=run_id,
            reasoning=(f"{len(cm.get('steps', []))} grounded step(s) from {cm.get('cases', 0)} similar "
                       f"historical case(s); citations validated. Advisory only."),
            details={"source_ids": cm.get("source_ids", [])},
        )
        if cm["status"] == "recommendation" and decision.ai_may_propose_resolution:
            summary["actions"].append("resolution_proposal_ready_for_officer")

    # ---- Duplicates: pending proposals only; an admin approves grouping
    dup = analyses.get("duplicates", {})
    summary["duplicates"] = dup
    if dup.get("status") == "candidates":
        created = create_proposals(db, cid, top_k=5)
        actions.record_ai_event(
            db, cid, agent="duplicate-agent", action=f"proposed {len(created)} pending duplicate link(s)",
            model=EMBEDDING_MODEL, confidence=dup.get("best_score"), run_id=run_id,
            reasoning="Semantic, location, time and category gates passed; awaiting admin review.",
            details={"proposal_ids": [p.id for p in created]},
        )
        if created:
            actions.enqueue_notification(db, cid, audience="review_queue", template="duplicate_review_needed",
                                         payload={"complaint_id": cid, "proposals": len(created)},
                                         dedupe_key=f"{key}:duplicates")
            summary["actions"].append("duplicate_proposals_created")

    # ---- SLA risk: advisory alert + escalation work order
    sla = analyses.get("sla", {})
    summary["sla"] = {"status": sla.get("status")}
    if sla.get("status") == "assessed":
        assessment = sla["assessment"]
        summary["sla"]["risk"] = assessment["risk"]["score"]
        if assessment["risk"]["requires_review"]:
            upsert_alert(db, assessment, deps.now())
            actions.record_ai_event(
                db, cid, agent="sla-agent", action=f"alert {assessment['risk']['level']}",
                model="sla-heuristic-R=0.4T+0.3D+0.2H+0.1B", confidence=None, run_id=run_id,
                reasoning=assessment["risk"]["recommendation"],
                details={"factors": assessment["risk"]["factors"], "reasons": assessment["risk"]["alert_reasons"]},
            )
            actions.enqueue_notification(db, cid, audience="supervisor", template="sla_risk_alert",
                                         payload={"complaint_id": cid, "risk": assessment["risk"]["score"],
                                                  "reasons": assessment["risk"]["alert_reasons"]},
                                         dedupe_key=f"{key}:sla_alert")
            actions.enqueue_webhook(db, cid, mock_webhook_id=webhook_id, event="escalation.sla_risk",
                                    payload={"complaint_id": cid, "risk": assessment["risk"]["score"]},
                                    dedupe_key=f"{key}:sla_webhook")
            summary["actions"].append("sla_alert_raised")

    rec = analyses.get("recurrence", {})
    summary["recurrence"] = {"status": rec.get("status"), "matches": len(rec.get("matches", []))}

    if decision.queue == "HUMAN_REVIEW":  # e.g. low intake confidence: analyses ran, officer confirms
        actions.enqueue_notification(db, cid, audience="review_queue", template="human_review_needed",
                                     payload={"complaint_id": cid, "reason_code": decision.reason_code},
                                     dedupe_key=f"{key}:review_queue")
        summary["actions"].append("review_queue_notified")

    # ---- Work order + citizen update (department already assigned at registration)
    actions.enqueue_webhook(db, cid, mock_webhook_id=webhook_id, event="work_order.created",
                            payload={"complaint_id": cid, "department": complaint["department_name"],
                                     "priority": prio, "sla_deadline": complaint["sla_deadline"],
                                     "queue": decision.queue},
                            dedupe_key=f"{key}:work_order")
    actions.enqueue_notification(db, cid, audience="citizen", template="registered_and_routed",
                                 payload={"complaint_id": cid, "department": complaint["department_name"],
                                          "sla_deadline": complaint["sla_deadline"]},
                                 dedupe_key=f"{key}:citizen")
    actions.record_ai_event(
        db, cid, agent="action-agent", action="work order dispatched", model=POLICY_MODEL, run_id=run_id,
        reasoning=f"Routed to {complaint['department_name']} by the category master; priority {prio['score']}.",
        details={"webhook": webhook_id, "priority": prio},
    )
    summary["actions"] += ["work_order_dispatched", "citizen_notified"]
    summary["agents"] = {name: result.get("status") for name, result in analyses.items()}
    return summary


def process_batch(deps: Dependencies, limit: int = 10) -> list[dict]:
    """Claim and run up to `limit` due jobs, one at a time."""
    done = []
    for _ in range(limit):
        with deps.session_factory() as db:
            job = jobs.claim_next(db, now=deps.now())
            db.commit()
        if job is None:
            break
        done.append({"job_id": job["id"], "complaint_id": job["complaint_id"], "status": run_job(job, deps)})
    if done:
        observability.flush()  # send traces now; a short-lived worker may exit next
    return done
