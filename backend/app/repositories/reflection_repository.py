"""
VELTRIX P1.8 — Phase 6B Reflection Repository
Durable persistence operations for structured reflections on recurring failure patterns.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.models.entities_p18 import ReflectionRecord
from backend.app.schemas.p18_contracts import ReflectionStatus


class ReflectionRepository:
    """Repository managing P1.8 Phase 6B reflection persistence."""

    def __init__(self, session: Session):
        self.session = session

    def save_reflection(self, reflection: ReflectionRecord) -> ReflectionRecord:
        """Saves a reflection idempotently; returns existing if already present for (pattern_id, reflection_version)."""
        existing = self.get_reflection_by_pattern_and_version(
            pattern_id=reflection.pattern_id,
            reflection_version=reflection.reflection_version,
        )
        if existing:
            return existing
        self.session.add(reflection)
        self.session.flush()
        return reflection

    def get_reflection(self, reflection_id: str) -> Optional[ReflectionRecord]:
        stmt = select(ReflectionRecord).where(ReflectionRecord.reflection_id == reflection_id)
        return self.session.execute(stmt).scalar_one_or_none()

    def get_reflection_by_pattern_and_version(
        self, pattern_id: str, reflection_version: str = "reflection-v1"
    ) -> Optional[ReflectionRecord]:
        stmt = select(ReflectionRecord).where(
            ReflectionRecord.pattern_id == pattern_id,
            ReflectionRecord.reflection_version == reflection_version,
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def get_reflections_for_pattern(self, pattern_id: str) -> List[ReflectionRecord]:
        stmt = (
            select(ReflectionRecord)
            .where(ReflectionRecord.pattern_id == pattern_id)
            .order_by(desc(ReflectionRecord.generated_at))
        )
        return list(self.session.execute(stmt).scalars().all())

    def list_reflections(
        self,
        pattern_id: Optional[str] = None,
        status: Optional[str] = None,
        actionability: Optional[str] = None,
        reflection_version: Optional[str] = None,
        min_confidence: Optional[float] = None,
        max_confidence: Optional[float] = None,
        from_date: Optional[datetime] = None,
        to_date: Optional[datetime] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[ReflectionRecord]:
        stmt = select(ReflectionRecord)
        if pattern_id:
            stmt = stmt.where(ReflectionRecord.pattern_id == pattern_id)
        if status:
            stmt = stmt.where(ReflectionRecord.status == status)
        if actionability:
            stmt = stmt.where(ReflectionRecord.actionability == actionability)
        if reflection_version:
            stmt = stmt.where(ReflectionRecord.reflection_version == reflection_version)
        if min_confidence is not None:
            stmt = stmt.where(ReflectionRecord.confidence >= min_confidence)
        if max_confidence is not None:
            stmt = stmt.where(ReflectionRecord.confidence <= max_confidence)
        if from_date:
            stmt = stmt.where(ReflectionRecord.generated_at >= from_date)
        if to_date:
            stmt = stmt.where(ReflectionRecord.generated_at <= to_date)

        stmt = stmt.order_by(desc(ReflectionRecord.generated_at)).offset(offset).limit(limit)
        return list(self.session.execute(stmt).scalars().all())

    def update_reflection_status(self, reflection_id: str, new_status: str) -> Optional[ReflectionRecord]:
        refl = self.get_reflection(reflection_id)
        if refl:
            refl.status = new_status
            self.session.flush()
        return refl

    def supersede_prior_reflections(self, pattern_id: str, current_version: str) -> int:
        """Transitions previous reflections of different versions for the same pattern to SUPERSEDED."""
        stmt = select(ReflectionRecord).where(
            ReflectionRecord.pattern_id == pattern_id,
            ReflectionRecord.reflection_version != current_version,
            ReflectionRecord.status != ReflectionStatus.SUPERSEDED.value,
        )
        priors = list(self.session.execute(stmt).scalars().all())
        for p in priors:
            p.status = ReflectionStatus.SUPERSEDED.value
        if priors:
            self.session.flush()
        return len(priors)
