"""
VELTRIX P1.8 — Phase 6A Failure Pattern Repository
Durable persistence operations for failure records, failure patterns, and pattern memberships.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from backend.app.models.entities_p18 import (
    FailurePatternRecord,
    FailureRecordModel,
    PatternMembershipRecord,
)


class FailurePatternRepository:
    """Repository managing P1.8 Phase 6A failure intelligence persistence."""

    def __init__(self, session: Session):
        self.session = session

    # -------------------------------------------------------------------------
    # Failure Records
    # -------------------------------------------------------------------------

    def save_failure_record(self, record: FailureRecordModel) -> FailureRecordModel:
        """Saves a failure record idempotently; returns existing if already present."""
        existing = self.get_failure_record_by_eval_metric(record.evaluation_id, record.metric_id)
        if existing:
            return existing
        self.session.add(record)
        self.session.flush()
        return record

    def get_failure_record(self, failure_id: str) -> Optional[FailureRecordModel]:
        stmt = select(FailureRecordModel).where(FailureRecordModel.failure_id == failure_id)
        return self.session.execute(stmt).scalar_one_or_none()

    def get_failure_record_by_eval_metric(self, evaluation_id: str, metric_id: str) -> Optional[FailureRecordModel]:
        stmt = select(FailureRecordModel).where(
            FailureRecordModel.evaluation_id == evaluation_id,
            FailureRecordModel.metric_id == metric_id,
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def list_failure_records(
        self,
        metric_id: Optional[str] = None,
        metric_family: Optional[str] = None,
        agent_key: Optional[str] = None,
        severity: Optional[str] = None,
        trajectory_id: Optional[str] = None,
        session_id: Optional[str] = None,
        fingerprint: Optional[str] = None,
        from_date: Optional[datetime] = None,
        to_date: Optional[datetime] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[FailureRecordModel]:
        stmt = select(FailureRecordModel)
        if metric_id:
            stmt = stmt.where(FailureRecordModel.metric_id == metric_id)
        if metric_family:
            stmt = stmt.where(FailureRecordModel.metric_family == metric_family)
        if agent_key:
            stmt = stmt.where(FailureRecordModel.agent_key == agent_key)
        if severity:
            stmt = stmt.where(FailureRecordModel.severity == severity)
        if trajectory_id:
            stmt = stmt.where(FailureRecordModel.trajectory_id == trajectory_id)
        if session_id:
            stmt = stmt.where(FailureRecordModel.session_id == session_id)
        if fingerprint:
            stmt = stmt.where(FailureRecordModel.fingerprint == fingerprint)
        if from_date:
            stmt = stmt.where(FailureRecordModel.occurred_at >= from_date)
        if to_date:
            stmt = stmt.where(FailureRecordModel.occurred_at <= to_date)

        stmt = stmt.order_by(desc(FailureRecordModel.occurred_at)).offset(offset).limit(limit)
        return list(self.session.execute(stmt).scalars().all())

    def get_failures_by_fingerprint(self, fingerprint: str) -> List[FailureRecordModel]:
        stmt = (
            select(FailureRecordModel)
            .where(FailureRecordModel.fingerprint == fingerprint)
            .order_by(FailureRecordModel.occurred_at.asc())
        )
        return list(self.session.execute(stmt).scalars().all())

    # -------------------------------------------------------------------------
    # Failure Patterns
    # -------------------------------------------------------------------------

    def save_pattern(self, pattern: FailurePatternRecord) -> FailurePatternRecord:
        """Saves or updates a failure pattern record."""
        self.session.add(pattern)
        self.session.flush()
        return pattern

    def get_pattern(self, pattern_id: str) -> Optional[FailurePatternRecord]:
        stmt = select(FailurePatternRecord).where(FailurePatternRecord.pattern_id == pattern_id)
        return self.session.execute(stmt).scalar_one_or_none()

    def get_pattern_by_fingerprint(self, fingerprint: str, pattern_version: int = 1) -> Optional[FailurePatternRecord]:
        stmt = select(FailurePatternRecord).where(
            FailurePatternRecord.fingerprint == fingerprint,
            FailurePatternRecord.pattern_version == pattern_version,
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def list_patterns(
        self,
        status: Optional[str] = None,
        metric_family: Optional[str] = None,
        severity: Optional[str] = None,
        from_date: Optional[datetime] = None,
        to_date: Optional[datetime] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[FailurePatternRecord]:
        stmt = select(FailurePatternRecord)
        if status:
            stmt = stmt.where(FailurePatternRecord.status == status)
        if metric_family:
            stmt = stmt.where(FailurePatternRecord.metric_family == metric_family)
        if severity:
            stmt = stmt.where(FailurePatternRecord.severity == severity)
        if from_date:
            stmt = stmt.where(FailurePatternRecord.first_seen_at >= from_date)
        if to_date:
            stmt = stmt.where(FailurePatternRecord.last_seen_at <= to_date)

        stmt = stmt.order_by(desc(FailurePatternRecord.last_seen_at)).offset(offset).limit(limit)
        return list(self.session.execute(stmt).scalars().all())

    # -------------------------------------------------------------------------
    # Pattern Memberships
    # -------------------------------------------------------------------------

    def add_membership(
        self,
        pattern_id: str,
        failure_id: str,
        match_method: str = "EXACT_FINGERPRINT",
        confidence: Optional[float] = None,
    ) -> PatternMembershipRecord:
        """Adds a failure to a pattern idempotently."""
        stmt = select(PatternMembershipRecord).where(
            PatternMembershipRecord.pattern_id == pattern_id,
            PatternMembershipRecord.failure_id == failure_id,
        )
        existing = self.session.execute(stmt).scalar_one_or_none()
        if existing:
            return existing

        membership = PatternMembershipRecord(
            pattern_id=pattern_id,
            failure_id=failure_id,
            match_method=match_method,
            confidence=confidence,
        )
        self.session.add(membership)
        self.session.flush()
        return membership

    def get_memberships_for_pattern(self, pattern_id: str) -> List[PatternMembershipRecord]:
        stmt = select(PatternMembershipRecord).where(PatternMembershipRecord.pattern_id == pattern_id)
        return list(self.session.execute(stmt).scalars().all())

    def get_pattern_failures(self, pattern_id: str) -> List[FailureRecordModel]:
        """Fetches all failure records associated with a pattern via memberships."""
        stmt = (
            select(FailureRecordModel)
            .join(PatternMembershipRecord, FailureRecordModel.failure_id == PatternMembershipRecord.failure_id)
            .where(PatternMembershipRecord.pattern_id == pattern_id)
            .order_by(desc(FailureRecordModel.occurred_at))
        )
        return list(self.session.execute(stmt).scalars().all())
