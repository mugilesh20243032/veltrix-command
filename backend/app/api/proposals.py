"""
VELTRIX P1.8 — Phase 7A Improvement Proposal Query API
Read-only inspection endpoints for advisory, evidence-backed improvement proposals.
Human review remains mandatory; proposals are advisory recommendations only.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.models.entities_p18 import ImprovementProposalRecord
from backend.app.repositories.failure_pattern_repository import FailurePatternRepository
from backend.app.repositories.proposal_repository import ProposalRepository
from backend.app.repositories.reflection_repository import ReflectionRepository


proposals_router = APIRouter(prefix="", tags=["intelligence", "proposals"])


def get_db():
    from backend.app.main import get_db_session
    db = get_db_session()
    try:
        yield db
    finally:
        db.close()


def _format_proposal(p: ImprovementProposalRecord) -> Dict[str, Any]:
    return {
        "proposal_id": p.proposal_id,
        "proposal_version": p.proposal_version,
        "pattern_id": p.pattern_id,
        "reflection_id": p.reflection_id,
        "status": p.status,
        "change_type": p.change_type,
        "title": p.title,
        "problem": p.problem,
        "evidence": p.evidence or {},
        "reflection_summary": p.reflection_summary or {},
        "proposed_change": p.proposed_change,
        "scope": p.scope or {},
        "expected_impact": p.expected_impact,
        "risk": p.risk or {},
        "validation_plan": p.validation_plan or {},
        "rollback_plan": p.rollback_plan or {},
        "why_now": p.why_now,
        "confidence": p.confidence,
        "metadata": p.proposal_metadata or {},
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


@proposals_router.get("/proposals")
def list_proposals(
    pattern_id: Optional[str] = Query(None, description="Filter by failure pattern ID"),
    reflection_id: Optional[str] = Query(None, description="Filter by reflection ID"),
    status: Optional[str] = Query(None, description="Filter by ProposalStatus: DRAFT, PENDING_REVIEW, APPROVED, REJECTED, DEFERRED, SUPERSEDED"),
    change_type: Optional[str] = Query(None, description="Filter by ChangeType: CONFIGURATION, PROMPT, ROUTING, TOOL_CONTRACT, etc."),
    min_confidence: Optional[float] = Query(None, ge=0.0, le=1.0, description="Minimum confidence filter"),
    from_date: Optional[datetime] = Query(None, description="Filter created after timestamp"),
    to_date: Optional[datetime] = Query(None, description="Filter created before timestamp"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Lists improvement proposals with filtering and pagination."""
    repo = ProposalRepository(db)
    records = repo.list_proposals(
        pattern_id=pattern_id,
        reflection_id=reflection_id,
        status=status,
        change_type=change_type,
        min_confidence=min_confidence,
        from_date=from_date,
        to_date=to_date,
        limit=limit,
        offset=offset,
    )
    return {
        "proposals": [_format_proposal(p) for p in records],
        "count": len(records),
        "limit": limit,
        "offset": offset,
    }


@proposals_router.get("/proposals/{proposal_id}")
def get_proposal(proposal_id: str, db: Session = Depends(get_db)):
    """Retrieves a specific improvement proposal by ID."""
    repo = ProposalRepository(db)
    prop = repo.get_proposal(proposal_id)
    if not prop:
        raise HTTPException(status_code=404, detail=f"Proposal '{proposal_id}' not found")
    return _format_proposal(prop)


@proposals_router.get("/patterns/{pattern_id}/proposals")
def get_pattern_proposals(pattern_id: str, db: Session = Depends(get_db)):
    """Retrieves all improvement proposals associated with a specific pattern."""
    pat_repo = FailurePatternRepository(db)
    if not pat_repo.get_pattern(pattern_id):
        raise HTTPException(status_code=404, detail=f"Pattern '{pattern_id}' not found")

    repo = ProposalRepository(db)
    records = repo.get_proposals_for_pattern(pattern_id)
    return {
        "pattern_id": pattern_id,
        "proposals": [_format_proposal(p) for p in records],
        "count": len(records),
    }


@proposals_router.get("/reflections/{reflection_id}/proposals")
def get_reflection_proposals(reflection_id: str, db: Session = Depends(get_db)):
    """Retrieves all improvement proposals associated with a specific reflection."""
    refl_repo = ReflectionRepository(db)
    if not refl_repo.get_reflection(reflection_id):
        raise HTTPException(status_code=404, detail=f"Reflection '{reflection_id}' not found")

    repo = ProposalRepository(db)
    records = repo.get_proposals_for_reflection(reflection_id)
    return {
        "reflection_id": reflection_id,
        "proposals": [_format_proposal(p) for p in records],
        "count": len(records),
    }
