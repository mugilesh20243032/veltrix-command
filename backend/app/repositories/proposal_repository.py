"""
VELTRIX P1.8 — Phase 7A Improvement Proposal Repository
Durable persistence operations for structured, advisory improvement proposals.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.models.entities_p18 import ImprovementProposalRecord
from backend.app.schemas.p18_contracts import ProposalStatus


class ProposalRepository:
    """Repository managing P1.8 Phase 7A improvement proposal persistence."""

    def __init__(self, session: Session):
        self.session = session

    def save_proposal(self, proposal: ImprovementProposalRecord) -> ImprovementProposalRecord:
        """Saves a proposal idempotently; returns existing if already present for (pattern_id, reflection_id, proposal_version)."""
        existing = self.get_proposal_by_pattern_reflection_version(
            pattern_id=proposal.pattern_id,
            reflection_id=proposal.reflection_id,
            version=proposal.proposal_version,
        )
        if existing:
            return existing
        self.session.add(proposal)
        self.session.flush()
        return proposal

    def get_proposal(self, proposal_id: str) -> Optional[ImprovementProposalRecord]:
        stmt = select(ImprovementProposalRecord).where(ImprovementProposalRecord.proposal_id == proposal_id)
        return self.session.execute(stmt).scalar_one_or_none()

    def get_proposal_by_pattern_reflection_version(
        self, pattern_id: str, reflection_id: str, version: int = 1
    ) -> Optional[ImprovementProposalRecord]:
        stmt = select(ImprovementProposalRecord).where(
            ImprovementProposalRecord.pattern_id == pattern_id,
            ImprovementProposalRecord.reflection_id == reflection_id,
            ImprovementProposalRecord.proposal_version == version,
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def get_proposals_for_pattern(self, pattern_id: str) -> List[ImprovementProposalRecord]:
        stmt = (
            select(ImprovementProposalRecord)
            .where(ImprovementProposalRecord.pattern_id == pattern_id)
            .order_by(desc(ImprovementProposalRecord.created_at))
        )
        return list(self.session.execute(stmt).scalars().all())

    def get_proposals_for_reflection(self, reflection_id: str) -> List[ImprovementProposalRecord]:
        stmt = (
            select(ImprovementProposalRecord)
            .where(ImprovementProposalRecord.reflection_id == reflection_id)
            .order_by(desc(ImprovementProposalRecord.created_at))
        )
        return list(self.session.execute(stmt).scalars().all())

    def list_proposals(
        self,
        pattern_id: Optional[str] = None,
        reflection_id: Optional[str] = None,
        status: Optional[str] = None,
        change_type: Optional[str] = None,
        min_confidence: Optional[float] = None,
        from_date: Optional[datetime] = None,
        to_date: Optional[datetime] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[ImprovementProposalRecord]:
        stmt = select(ImprovementProposalRecord)
        if pattern_id:
            stmt = stmt.where(ImprovementProposalRecord.pattern_id == pattern_id)
        if reflection_id:
            stmt = stmt.where(ImprovementProposalRecord.reflection_id == reflection_id)
        if status:
            stmt = stmt.where(ImprovementProposalRecord.status == status)
        if change_type:
            stmt = stmt.where(ImprovementProposalRecord.change_type == change_type)
        if min_confidence is not None:
            stmt = stmt.where(ImprovementProposalRecord.confidence >= min_confidence)
        if from_date:
            stmt = stmt.where(ImprovementProposalRecord.created_at >= from_date)
        if to_date:
            stmt = stmt.where(ImprovementProposalRecord.created_at <= to_date)

        stmt = stmt.order_by(desc(ImprovementProposalRecord.created_at)).offset(offset).limit(limit)
        return list(self.session.execute(stmt).scalars().all())

    def supersede_prior_proposals(self, pattern_id: str, reflection_id: str, current_version: int) -> int:
        """Transitions older versions of proposals for the same pattern & reflection to SUPERSEDED."""
        stmt = select(ImprovementProposalRecord).where(
            ImprovementProposalRecord.pattern_id == pattern_id,
            ImprovementProposalRecord.reflection_id == reflection_id,
            ImprovementProposalRecord.proposal_version != current_version,
            ImprovementProposalRecord.status != ProposalStatus.SUPERSEDED.value,
        )
        priors = list(self.session.execute(stmt).scalars().all())
        for p in priors:
            p.status = ProposalStatus.SUPERSEDED.value
        if priors:
            self.session.flush()
        return len(priors)
