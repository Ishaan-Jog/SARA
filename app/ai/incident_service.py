from app.authorization import protected
from typing import Literal
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.ai.vector_store import (
    prepare_complaint_text,
    calculate_source_hash
)
from app.ai.duplicate_scoring import (
    WINDOW_HOURS,
    calculate_duplicate_score
)


class IncidentError(Exception):
    def __init__(
        self,
        message: str,
        status_code: int = 409
    ):
        super().__init__(message)

        self.status_code = status_code


class DuplicateCandidate(BaseModel):

    incoming_id: int

    anchor_id: int

    semantic_similarity: float

    temporal_similarity: float

    hours_apart: float

    duplicate_score: float


class ProposalResult(BaseModel):

    id: int

    incoming_id: int

    anchor_id: int

    semantic_similarity: float

    hours_apart: float

    duplicate_score: float

    status: Literal[
        "pending",
        "approved",
        "rejected"
    ]


def has_current_embedding(row) -> bool:

    source_text = prepare_complaint_text(
        row["title"],
        row["description"]
    )

    return (
        row["source_hash"]
        ==
        calculate_source_hash(source_text)
    )


def get_membership(
    db: Session,
    complaint_id: int
):

    return db.execute(
        text(
            """
            SELECT
                m.incident_id,
                i.root_complaint_id

            FROM incident_members m

            JOIN incidents i
                ON i.id = m.incident_id

            WHERE m.complaint_id = :complaint_id
            """
        ),
        {
            "complaint_id": complaint_id
        }
    ).mappings().one_or_none()


def find_candidates(
    db: Session,
    incoming_id: int
) -> list[DuplicateCandidate]:

    incoming = db.execute(
        text(
            """
            SELECT
                id,
                title,
                description,
                source_hash

            FROM duplicate_eligible

            WHERE id = :incoming_id
              AND NOT EXISTS (SELECT FROM complaints WHERE id = :incoming_id AND restricted)
              AND EXISTS (SELECT FROM duplicate_category_policy p
                          JOIN demo_categories m ON m.category_id=p.demo_category_id
                          WHERE p.category_id=duplicate_eligible.category_id AND m.auto_resolution_allowed)
            """
        ),
        {
            "incoming_id": incoming_id
        }
    ).mappings().one_or_none()

    if incoming is None:
        raise IncidentError(
            "Complaint is not eligible, does not exist, "
            "or has not been indexed"
        )

    if not has_current_embedding(incoming):
        raise IncidentError(
            "Complaint embedding is outdated"
        )

    if get_membership(db, incoming_id):
        raise IncidentError(
            "Complaint already belongs to an incident"
        )

    rows = db.execute(
        text(
            """
            SELECT
                c.id AS anchor_id,
                c.title,
                c.description,
                c.source_hash,
                1 - (c.embedding <=> q.embedding)
                    AS similarity,
                EXTRACT(
                    EPOCH FROM (
                        q.created_at - c.created_at
                    )
                ) / 3600.0 AS hours_apart
            FROM duplicate_eligible q
            JOIN duplicate_eligible c
                ON c.category_id = q.category_id
                AND c.department_id = q.department_id
                AND c.taluka_key = q.taluka_key
                AND c.locality_key = q.locality_key
            WHERE q.id = :incoming_id
              AND c.id <> q.id
              AND NOT EXISTS (SELECT FROM complaints a WHERE a.id=c.id AND a.restricted)
              AND c.locality_key <> ''
              AND c.taluka_key <> ''
              AND (
                    c.pincode_key IS NULL
                    OR q.pincode_key IS NULL
                    OR c.pincode_key = q.pincode_key
              )
              AND (
                    c.created_at < q.created_at
                    OR (
                        c.created_at = q.created_at
                        AND c.id < q.id
                    )
              )

              AND c.created_at >=
                    q.created_at
                    - (
                        :window_hours
                        * INTERVAL '1 hour'
                    )

              AND NOT EXISTS (

                    SELECT 1

                    FROM incident_members m

                    JOIN incidents i

                        ON i.id = m.incident_id

                    WHERE m.complaint_id = c.id

                      AND i.root_complaint_id <> c.id
              )
            """
        ),
        {
            "incoming_id": incoming_id,
            "window_hours": WINDOW_HOURS
        }
    ).mappings().all()

    candidates = []

    for row in rows:
        if not has_current_embedding(row):
            continue

        similarity = max(
            -1.0,
            min(
                1.0,
                float(row["similarity"])
            )
        )

        score = calculate_duplicate_score(
            similarity=similarity,
            hours_apart=float(
                row["hours_apart"]
            )
        )

        if not score.qualifies:
            continue

        candidates.append(
            DuplicateCandidate(
                incoming_id=incoming_id,

                anchor_id=row["anchor_id"],

                semantic_similarity=(
                    score.semantic_similarity
                ),

                temporal_similarity=(
                    score.temporal_similarity
                ),

                hours_apart=score.hours_apart,

                duplicate_score=score.score
            )
        )

    candidates.sort(
        key=lambda candidate: (
            -candidate.duplicate_score,
            candidate.anchor_id
        )
    )

    return candidates


def create_proposals(
    db: Session,
    incoming_id: int,
    top_k: int = 5
) -> list[ProposalResult]:

    if not 1 <= top_k <= 20:

        raise ValueError(
            "top_k must be between 1 and 20"
        )

    candidates = find_candidates(
        db,
        incoming_id
    )

    results = []

    for candidate in candidates[:top_k]:

        db.execute(
            text(
                """
                INSERT INTO duplicate_proposals (

                    incoming_id,
                    anchor_id,
                    semantic_similarity,
                    hours_apart,
                    duplicate_score

                )

                VALUES (

                    :incoming_id,
                    :anchor_id,
                    :semantic_similarity,
                    :hours_apart,
                    :duplicate_score

                )

                ON CONFLICT (
                    incoming_id,
                    anchor_id
                )

                DO NOTHING
                """
            ),

            candidate.model_dump(
                exclude={
                    "temporal_similarity"
                }
            )
        )

        row = db.execute(
            text(
                """
                SELECT

                    id,
                    incoming_id,
                    anchor_id,
                    semantic_similarity,
                    hours_apart,
                    duplicate_score,
                    status

                FROM duplicate_proposals

                WHERE incoming_id = :incoming_id

                  AND anchor_id = :anchor_id
                """
            ),
            {
                "incoming_id": (
                    candidate.incoming_id
                ),

                "anchor_id": (
                    candidate.anchor_id
                )
            }
        ).mappings().one()

        if row["status"] == "pending":

            results.append(
                ProposalResult.model_validate(
                    dict(row)
                )
            )

    return results


class DecisionResult(BaseModel):

    proposal_id: int

    status: Literal[
        "approved",
        "rejected"
    ]

    incident_id: int | None


def add_member(
    db: Session,
    incident_id: int,
    complaint_id: int,
    reviewer_id: int
) -> None:

    db.execute(
        text(
            """
            INSERT INTO incident_members (
                complaint_id,
                incident_id,
                added_by
            )
            VALUES (
                :complaint_id,
                :incident_id,
                :reviewer_id
            )
            """
        ),
        {
            "complaint_id": complaint_id,

            "incident_id": incident_id,

            "reviewer_id": reviewer_id
        }
    )


def review_proposal(
    db: Session,
    proposal_id: int,
    reviewer_id: int,
    decision: Literal["approve", "reject"],
    note: str
) -> DecisionResult:

    note = note.strip()

    if decision not in {
        "approve",
        "reject"
    }:

        raise ValueError("Invalid decision")

    if not note or len(note) > 1000:

        raise ValueError(
            "A valid review note is required"
        )

    proposal = db.execute(
        text(
            """
            SELECT
                id,
                incoming_id,
                anchor_id,
                status

            FROM duplicate_proposals

            WHERE id = :proposal_id

            FOR UPDATE
            """
        ),
        {
            "proposal_id": proposal_id
        }
    ).mappings().one_or_none()

    if proposal is None:

        raise IncidentError(
            "Proposal not found",
            status_code=404
        )

    if proposal["status"] != "pending":

        raise IncidentError(
            "Proposal has already been reviewed"
        )

    incoming_id = proposal["incoming_id"]

    anchor_id = proposal["anchor_id"]

    incident_id = None

    if decision == "approve":

        # Acquire complaint locks in a stable order.

        locked_ids = db.execute(
            text(
                """
                SELECT id

                FROM complaints

                WHERE id IN (
                    :incoming_id,
                    :anchor_id
                )

                ORDER BY id

                FOR UPDATE
                """
            ),
            {
                "incoming_id": incoming_id,

                "anchor_id": anchor_id
            }
        ).scalars().all()

        if len(locked_ids) != 2:

            raise IncidentError(
                "A complaint no longer exists"
            )

        for cid in locked_ids:
            row = db.execute(text("SELECT category_id, restricted FROM complaints WHERE id=:id"),
                             {"id": cid}).one()
            if row.restricted or protected(db, row.category_id, lock=True):
                raise IncidentError("Proposal is no longer eligible")
        # Recalculate candidate eligibility.
        # Never trust an old proposal blindly.

        candidates = find_candidates(
            db,
            incoming_id
        )

        still_valid = any(

            candidate.anchor_id == anchor_id

            for candidate in candidates
        )

        if not still_valid:

            raise IncidentError(
                "Proposal is no longer eligible"
            )

        # Incoming complaint must remain ungrouped.

        if get_membership(
            db,
            incoming_id
        ):

            raise IncidentError(
                "Complaint already belongs to "
                "an incident"
            )

        anchor_membership = get_membership(
            db,
            anchor_id
        )

        if anchor_membership is not None:

            if (
                anchor_membership["root_complaint_id"]
                != anchor_id
            ):

                raise IncidentError(
                    "Anchor is not the incident root"
                )

            incident_id = (
                anchor_membership["incident_id"]
            )

        else:

            incident_id = db.execute(
                text(
                    """
                    INSERT INTO incidents (
                        root_complaint_id,
                        created_by
                    )
                    VALUES (
                        :anchor_id,
                        :reviewer_id
                    )
                    RETURNING id
                    """
                ),
                {
                    "anchor_id": anchor_id,

                    "reviewer_id": reviewer_id
                }
            ).scalar_one()

            add_member(
                db=db,

                incident_id=incident_id,

                complaint_id=anchor_id,

                reviewer_id=reviewer_id
            )

        add_member(
            db=db,

            incident_id=incident_id,

            complaint_id=incoming_id,

            reviewer_id=reviewer_id
        )

        new_status = "approved"

    else:

        new_status = "rejected"

    db.execute(
        text(
            """
            UPDATE duplicate_proposals

            SET

                status = :status,

                reviewed_by = :reviewer_id,

                reviewed_at = NOW(),

                review_note = :review_note,

                incident_id = :incident_id

            WHERE id = :proposal_id
            """
        ),
        {
            "status": new_status,

            "reviewer_id": reviewer_id,

            "review_note": note,

            "incident_id": incident_id,

            "proposal_id": proposal_id
        }
    )

    return DecisionResult(
        proposal_id=proposal_id,
        status=new_status,
        incident_id=incident_id
    )