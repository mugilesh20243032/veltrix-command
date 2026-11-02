"""
VELTRIX P1.8 — Phase 7B Proposal Governance Repository
Durable, append-only persistence operations for proposal reviews and audit events.
PostgreSQL remains authoritative.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.models.entities_p18 import (
    GovernanceAuditEventRecord,
    ImprovementProposalRecord,
    ProposalReviewRecord,
)
from backend.app.schemas.p18_contracts import ProposalStatus, ReviewDecision


class GovernanceRepository:
    """Repository managing P1.8 Phase 7B proposal reviews and governance audit trail."""

    def __init__(self, session: Session):
        self.session = session

    # --------------------------------------------------------------------------
    # 1. REVIEWS
    # --------------------------------------------------------------------------

    def save_review(self, review: ProposalReviewRecord) -> ProposalReviewRecord:
        """Saves a review record idempotently; returns existing if idempotency_key matches."""
        if review.idempotency_key:
            existing = self.get_review_by_idempotency_key(review.idempotency_key)
            if existing:
                return existing

        self.session.add(review)
        self.session.flush()
        return review

    def get_review(self, review_id: str) -> Optional[ProposalReviewRecord]:
        stmt = select(ProposalReviewRecord).where(ProposalReviewRecord.review_id == review_id)
        return self.session.execute(stmt).scalar_one_or_none()

    def get_review_by_idempotency_key(self, idempotency_key: str) -> Optional[ProposalReviewRecord]:
        stmt = select(ProposalReviewRecord).where(ProposalReviewRecord.idempotency_key == idempotency_key)
        return self.session.execute(stmt).scalar_one_or_none()

    def list_reviews_for_proposal(
        self, proposal_id: str, version: Optional[int] = None
    ) -> List[ProposalReviewRecord]:
        stmt = select(ProposalReviewRecord).where(ProposalReviewRecord.proposal_id == proposal_id)
        if version is not None:
            stmt = stmt.where(ProposalReviewRecord.proposal_version == version)
        stmt = stmt.order_by(desc(ProposalReviewRecord.created_at))
        return list(self.session.execute(stmt).scalars().all())

    def get_approvals_for_version(
        self, proposal_id: str, version: int
    ) -> List[ProposalReviewRecord]:
        """Returns all approval reviews for a specific proposal version."""
        stmt = (
            select(ProposalReviewRecord)
            .where(
                ProposalReviewRecord.proposal_id == proposal_id,
                ProposalReviewRecord.proposal_version == version,
                ProposalReviewRecord.decision == ReviewDecision.APPROVE.value,
            )
            .order_by(ProposalReviewRecord.created_at.asc())
        )
        return list(self.session.execute(stmt).scalars().all())

    # --------------------------------------------------------------------------
    # 2. AUDIT EVENTS
    # --------------------------------------------------------------------------

    def record_audit_event(self, event: GovernanceAuditEventRecord) -> GovernanceAuditEventRecord:
        """Persists an immutable governance audit record."""
        self.session.add(event)
        self.session.flush()
        return event

    def list_audit_events_for_proposal(
        self, proposal_id: str, version: Optional[int] = None
    ) -> List[GovernanceAuditEventRecord]:
        stmt = select(GovernanceAuditEventRecord).where(GovernanceAuditEventRecord.proposal_id == proposal_id)
        if version is not None:
            stmt = stmt.where(GovernanceAuditEventRecord.proposal_version == version)
        stmt = stmt.order_by(desc(GovernanceAuditEventRecord.created_at))
        return list(self.session.execute(stmt).scalars().all())

    # --------------------------------------------------------------------------
    # 3. PROPOSAL STATE UPDATES
    # --------------------------------------------------------------------------

    def update_proposal_status(
        self, proposal_id: str, status: ProposalStatus
    ) -> Optional[ImprovementProposalRecord]:
        stmt = select(ImprovementProposalRecord).where(ImprovementProposalRecord.proposal_id == proposal_id)
        prop = self.session.execute(stmt).scalar_one_or_none()
        if prop:
            prop.status = status.value if hasattr(status, "value") else str(status)
            self.session.flush()
        return prop
