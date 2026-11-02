"""
VELTRIX P1.8 — Phase 7B Proposal Governance & Review Council REST API
Read and mutation endpoints for proposal reviews, consensus tracking, and audit trail.
All mutation endpoints alter governance authorization metadata only; zero production execution.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.governance.identity import GovernanceIdentity, get_governance_identity
from backend.app.governance.service import (
    ConflictOfInterestError,
    GovernanceAuthorizationError,
    MissingAcknowledgementsError,
    ProposalGovernanceService,
    StaleProposalVersionError,
    global_governance_service,
)
from backend.app.models.entities_p18 import (
    GovernanceAuditEventRecord,
    ProposalReviewRecord,
)
from backend.app.repositories.governance_repository import GovernanceRepository
from backend.app.repositories.proposal_repository import ProposalRepository
from backend.app.schemas.p18_contracts import ReviewDecision


governance_router = APIRouter(prefix="", tags=["intelligence", "governance"])


def get_db():
    from backend.app.main import get_db_session
    db = get_db_session()
    try:
        yield db
    finally:
        db.close()


# ------------------------------------------------------------------------------
# REQUEST SCHEMAS
# ------------------------------------------------------------------------------

class SubmitReviewRequest(BaseModel):
    proposal_version: int = Field(ge=1, description="Active proposal version target")
    decision: ReviewDecision = Field(description="Review decision: APPROVE, REJECT, DEFER")
    decision_reason: str = Field(description="Justification for the decision")
    evidence_acknowledged: bool = Field(default=False, description="Explicit acknowledgment of evidence")
    validation_plan_acknowledged: bool = Field(default=False, description="Explicit acknowledgment of validation plan")
    rollback_plan_acknowledged: bool = Field(default=False, description="Explicit acknowledgment of rollback plan")
    risk_assessment: Optional[str] = Field(default=None, description="Assessed risk level")
    idempotency_key: Optional[str] = Field(default=None, description="Unique client idempotency key")
    metadata: Optional[Dict[str, Any]] = Field(default=None, description="Additional governance metadata")


class ApproveProposalRequest(BaseModel):
    proposal_version: int = Field(ge=1, description="Active proposal version target")
    decision_reason: str = Field(default="Approved by authorized reviewer", description="Approval justification")
    evidence_acknowledged: bool = Field(default=True, description="Explicit acknowledgment of evidence")
    validation_plan_acknowledged: bool = Field(default=True, description="Explicit acknowledgment of validation plan")
    rollback_plan_acknowledged: bool = Field(default=True, description="Explicit acknowledgment of rollback plan")
    risk_assessment: Optional[str] = Field(default=None, description="Assessed risk level")
    idempotency_key: Optional[str] = Field(default=None, description="Unique client idempotency key")
    metadata: Optional[Dict[str, Any]] = Field(default=None, description="Additional governance metadata")


class RejectProposalRequest(BaseModel):
    proposal_version: int = Field(ge=1, description="Active proposal version target")
    reason: str = Field(min_length=1, description="Rejection justification")
    idempotency_key: Optional[str] = Field(default=None, description="Unique client idempotency key")
    metadata: Optional[Dict[str, Any]] = Field(default=None, description="Additional governance metadata")


class DeferProposalRequest(BaseModel):
    proposal_version: int = Field(ge=1, description="Active proposal version target")
    reason: str = Field(min_length=1, description="Deferral justification")
    idempotency_key: Optional[str] = Field(default=None, description="Unique client idempotency key")
    metadata: Optional[Dict[str, Any]] = Field(default=None, description="Additional governance metadata")


def _format_review(r: ProposalReviewRecord) -> Dict[str, Any]:
    return {
        "review_id": r.review_id,
        "proposal_id": r.proposal_id,
        "proposal_version": r.proposal_version,
        "reviewer_id": r.reviewer_id,
        "reviewer_role": r.reviewer_role,
        "decision": r.decision,
        "decision_reason": r.decision_reason,
        "risk_assessment": r.risk_assessment,
        "evidence_acknowledged": r.evidence_acknowledged,
        "validation_plan_acknowledged": r.validation_plan_acknowledged,
        "rollback_plan_acknowledged": r.rollback_plan_acknowledged,
        "idempotency_key": r.idempotency_key,
        "metadata": r.review_metadata or {},
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


def _format_audit_event(a: GovernanceAuditEventRecord) -> Dict[str, Any]:
    return {
        "audit_id": a.audit_id,
        "proposal_id": a.proposal_id,
        "proposal_version": a.proposal_version,
        "event_type": a.event_type,
        "actor_id": a.actor_id,
        "actor_role": a.actor_role,
        "action": a.action,
        "decision": a.decision,
        "reason": a.reason,
        "before_state": a.before_state,
        "after_state": a.after_state,
        "metadata": a.audit_metadata or {},
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


# ------------------------------------------------------------------------------
# READ ENDPOINTS
# ------------------------------------------------------------------------------

@governance_router.get("/proposals/{proposal_id}/reviews")
def get_proposal_reviews(
    proposal_id: str,
    version: Optional[int] = Query(None, ge=1, description="Filter by proposal version"),
    db: Session = Depends(get_db),
):
    """Lists all reviews recorded for a specific proposal."""
    prop_repo = ProposalRepository(db)
    if not prop_repo.get_proposal(proposal_id):
        raise HTTPException(status_code=404, detail=f"Proposal '{proposal_id}' not found")

    gov_repo = GovernanceRepository(db)
    reviews = gov_repo.list_reviews_for_proposal(proposal_id=proposal_id, version=version)
    return {
        "proposal_id": proposal_id,
        "count": len(reviews),
        "reviews": [_format_review(r) for r in reviews],
    }


@governance_router.get("/proposals/{proposal_id}/audit")
def get_proposal_audit_trail(
    proposal_id: str,
    version: Optional[int] = Query(None, ge=1, description="Filter by proposal version"),
    db: Session = Depends(get_db),
):
    """Retrieves the complete immutable governance audit trail for a proposal."""
    prop_repo = ProposalRepository(db)
    if not prop_repo.get_proposal(proposal_id):
        raise HTTPException(status_code=404, detail=f"Proposal '{proposal_id}' not found")

    gov_repo = GovernanceRepository(db)
    events = gov_repo.list_audit_events_for_proposal(proposal_id=proposal_id, version=version)
    return {
        "proposal_id": proposal_id,
        "count": len(events),
        "audit_events": [_format_audit_event(e) for e in events],
    }


# ------------------------------------------------------------------------------
# MUTATION ENDPOINTS
# ------------------------------------------------------------------------------

@governance_router.post("/proposals/{proposal_id}/review", status_code=status.HTTP_200_OK)
def submit_proposal_review(
    proposal_id: str,
    req: SubmitReviewRequest,
    identity: GovernanceIdentity = Depends(get_governance_identity),
    db: Session = Depends(get_db),
):
    """Submits an append-only proposal review record."""
    try:
        res = global_governance_service.submit_review(
            session=db,
            proposal_id=proposal_id,
            proposal_version=req.proposal_version,
            identity=identity,
            decision=req.decision,
            decision_reason=req.decision_reason,
            evidence_acknowledged=req.evidence_acknowledged,
            validation_plan_acknowledged=req.validation_plan_acknowledged,
            rollback_plan_acknowledged=req.rollback_plan_acknowledged,
            risk_assessment=req.risk_assessment,
            idempotency_key=req.idempotency_key,
            review_metadata=req.metadata,
        )
        db.commit()
        return {
            "status": res["status"],
            "review_id": res["review_id"],
            "proposal_id": res["proposal_id"],
            "proposal_version": res["proposal_version"],
            "decision": res["decision"],
            "proposal_status": res["proposal_status"],
            "consensus_met": res["consensus_met"],
            "review": _format_review(res["review"]),
        }
    except StaleProposalVersionError as e:
        db.commit()
        raise HTTPException(status_code=409, detail=str(e))
    except (GovernanceAuthorizationError, ConflictOfInterestError) as e:
        db.commit()
        raise HTTPException(status_code=403, detail=str(e))
    except MissingAcknowledgementsError as e:
        db.commit()
        raise HTTPException(status_code=422, detail=str(e))
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@governance_router.post("/proposals/{proposal_id}/approve", status_code=status.HTTP_200_OK)
def approve_proposal(
    proposal_id: str,
    req: ApproveProposalRequest,
    identity: GovernanceIdentity = Depends(get_governance_identity),
    db: Session = Depends(get_db),
):
    """Convenience endpoint authorizing proposal implementation."""
    try:
        res = global_governance_service.submit_review(
            session=db,
            proposal_id=proposal_id,
            proposal_version=req.proposal_version,
            identity=identity,
            decision=ReviewDecision.APPROVE,
            decision_reason=req.decision_reason,
            evidence_acknowledged=req.evidence_acknowledged,
            validation_plan_acknowledged=req.validation_plan_acknowledged,
            rollback_plan_acknowledged=req.rollback_plan_acknowledged,
            risk_assessment=req.risk_assessment,
            idempotency_key=req.idempotency_key,
            review_metadata=req.metadata,
        )
        db.commit()
        return {
            "status": res["status"],
            "review_id": res["review_id"],
            "proposal_id": res["proposal_id"],
            "proposal_version": res["proposal_version"],
            "decision": res["decision"],
            "proposal_status": res["proposal_status"],
            "consensus_met": res["consensus_met"],
            "review": _format_review(res["review"]),
        }
    except StaleProposalVersionError as e:
        db.commit()
        raise HTTPException(status_code=409, detail=str(e))
    except (GovernanceAuthorizationError, ConflictOfInterestError) as e:
        db.commit()
        raise HTTPException(status_code=403, detail=str(e))
    except MissingAcknowledgementsError as e:
        db.commit()
        raise HTTPException(status_code=422, detail=str(e))
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@governance_router.post("/proposals/{proposal_id}/reject", status_code=status.HTTP_200_OK)
def reject_proposal(
    proposal_id: str,
    req: RejectProposalRequest,
    identity: GovernanceIdentity = Depends(get_governance_identity),
    db: Session = Depends(get_db),
):
    """Rejects proposal with immutable justification."""
    try:
        res = global_governance_service.submit_review(
            session=db,
            proposal_id=proposal_id,
            proposal_version=req.proposal_version,
            identity=identity,
            decision=ReviewDecision.REJECT,
            decision_reason=req.reason,
            idempotency_key=req.idempotency_key,
            review_metadata=req.metadata,
        )
        db.commit()
        return {
            "status": res["status"],
            "review_id": res["review_id"],
            "proposal_id": res["proposal_id"],
            "proposal_version": res["proposal_version"],
            "decision": res["decision"],
            "proposal_status": res["proposal_status"],
            "consensus_met": res["consensus_met"],
            "review": _format_review(res["review"]),
        }
    except StaleProposalVersionError as e:
        db.commit()
        raise HTTPException(status_code=409, detail=str(e))
    except GovernanceAuthorizationError as e:
        db.commit()
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@governance_router.post("/proposals/{proposal_id}/defer", status_code=status.HTTP_200_OK)
def defer_proposal(
    proposal_id: str,
    req: DeferProposalRequest,
    identity: GovernanceIdentity = Depends(get_governance_identity),
    db: Session = Depends(get_db),
):
    """Defers proposal with immutable justification."""
    try:
        res = global_governance_service.submit_review(
            session=db,
            proposal_id=proposal_id,
            proposal_version=req.proposal_version,
            identity=identity,
            decision=ReviewDecision.DEFER,
            decision_reason=req.reason,
            idempotency_key=req.idempotency_key,
            review_metadata=req.metadata,
        )
        db.commit()
        return {
            "status": res["status"],
            "review_id": res["review_id"],
            "proposal_id": res["proposal_id"],
            "proposal_version": res["proposal_version"],
            "decision": res["decision"],
            "proposal_status": res["proposal_status"],
            "consensus_met": res["consensus_met"],
            "review": _format_review(res["review"]),
        }
    except StaleProposalVersionError as e:
        db.commit()
        raise HTTPException(status_code=409, detail=str(e))
    except GovernanceAuthorizationError as e:
        db.commit()
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
