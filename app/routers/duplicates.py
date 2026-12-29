from typing import Literal
from app.authorization import authorize
from app.ai.guard import event, inspect_input
from fastapi import (
    APIRouter,
    HTTPException,
    Path,
    Query
)
from pydantic import (
    BaseModel,
    ConfigDict,
    Field
)
from sqlalchemy import text
from sqlalchemy.exc import (
    IntegrityError,
    SQLAlchemyError
)
from app.database import DatabaseSession
from app.security import CurrentUser
from app.ai.incident_service import (
    IncidentError,
    ProposalResult,
    DecisionResult,
    create_proposals,
    review_proposal
)

router = APIRouter(
    prefix="/duplicates",
    tags=["Duplicate Detection"]
)


class ReviewRequest(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    decision: Literal[
        "approve",
        "reject"
    ]

    note: str = Field(
        min_length=5,
        max_length=1000
    )


def require_admin(db, user):
    authorize(db, user, "incident")


@router.post(
    "/{complaint_id}/propose",
    response_model=list[ProposalResult]
)
def propose_duplicates(
    db: DatabaseSession,
    user: CurrentUser,
    complaint_id: int = Path(gt=0),
    top_k: int = Query(
        default=5,
        ge=1,
        le=20
    )
):

    require_admin(db, user)

    try:

        results = create_proposals(
            db=db,
            incoming_id=complaint_id,
            top_k=top_k
        )

        db.commit()

        return results

    except IncidentError as exc:
        event(db, "INCIDENT_UNAVAILABLE", actor=user.id, action="incident")

        db.rollback()

        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc)
        ) from exc

    except IntegrityError as exc:

        db.rollback()

        raise HTTPException(
            status_code=409,
            detail="Conflicting duplicate proposal"
        ) from exc

    except SQLAlchemyError:

        db.rollback()

        raise


@router.get(
    "/proposals",
    response_model=list[ProposalResult]
)
def list_pending_proposals(
    db: DatabaseSession,
    user: CurrentUser,
    limit: int = Query(
        default=50,
        ge=1,
        le=100
    )
):

    require_admin(db, user)

    rows = db.execute(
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

            WHERE status = 'pending'

            ORDER BY
                duplicate_score DESC,
                id ASC

            LIMIT :limit
            """
        ),
        {
            "limit": limit
        }
    ).mappings().all()

    return [
        ProposalResult.model_validate(
            dict(row)
        )
        for row in rows
    ]


@router.post(
    "/proposals/{proposal_id}/decision",
    response_model=DecisionResult
)
def decide_proposal(
    data: ReviewRequest,
    db: DatabaseSession,
    user: CurrentUser,
    proposal_id: int = Path(gt=0)
):

    require_admin(db, user)

    try:

        inspect_input(db, user.id, data.note, 'review')
        result = review_proposal(
            db=db,
            proposal_id=proposal_id,
            reviewer_id=user.id,
            decision=data.decision,
            note=data.note
        )

        db.commit()

        return result

    except IncidentError as exc:
        event(db, "INCIDENT_UNAVAILABLE", actor=user.id, action="incident")

        db.rollback()

        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc)
        ) from exc

    except IntegrityError as exc:

        db.rollback()

        raise HTTPException(
            status_code=409,
            detail="Conflicting incident membership"
        ) from exc

    except ValueError as exc:

        db.rollback()

        raise HTTPException(
            status_code=422,
            detail=str(exc)
        ) from exc

    except SQLAlchemyError:

        db.rollback()

        raise


@router.get(
    "/incidents/{incident_id}"
)
def get_incident(
    db: DatabaseSession,
    user: CurrentUser,
    incident_id: int = Path(gt=0)
):

    require_admin(db, user)

    incident = db.execute(
        text(
            """
            SELECT
                id,
                root_complaint_id,
                created_at

            FROM incidents

            WHERE id = :incident_id
            """
        ),
        {
            "incident_id": incident_id
        }
    ).mappings().one_or_none()

    if incident is None:

        raise HTTPException(
            status_code=404,
            detail="Incident not found"
        )

    members = db.execute(
        text(
            """
            SELECT
                c.id AS complaint_id,
                c.status,
                c.urgency,
                c.sla_deadline,
                m.added_at

            FROM incident_members m

            JOIN complaints c

                ON c.id = m.complaint_id

            WHERE m.incident_id = :incident_id

            ORDER BY c.id
            """
        ),
        {
            "incident_id": incident_id
        }
    ).mappings().all()

    return {
        **dict(incident),

        "members": [
            dict(member)
            for member in members
        ]
    }