"""
VELTRIX P1.8 — Phase 6B Reflection Engine
Transforms validated and confirmed failure patterns into structured, evidence-backed
analytical reflection records without autonomous system mutation.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid
from loguru import logger
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.intelligence.config import (
    ReflectionConfig,
    calculate_hypothesis_confidence,
    determine_actionability,
)
from backend.app.models.entities_p18 import (
    EvaluationResultRecord,
    FailurePatternRecord,
    FailureRecordModel,
    ReflectionRecord,
)
from backend.app.repositories.failure_pattern_repository import FailurePatternRepository
from backend.app.repositories.reflection_repository import ReflectionRepository
from backend.app.repositories.trajectory_repository import TrajectoryRepository
from backend.app.schemas.p18_contracts import (
    ActionabilityLevel,
    HypothesisStatus,
    P18EventEnvelope,
    P18EventType,
    PatternStatus,
    ReflectionStatus,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class ReflectionContext:
    """Immutable snapshot of authoritative data for reflection synthesis."""
    pattern_id: str
    fingerprint: str
    pattern_status: str
    metric_family: str
    metrics: List[str]
    agents: List[str]
    occurrence_count: int
    distinct_trajectories: int
    distinct_sessions: int
    pattern_confidence: float
    severity: str
    first_seen_at: datetime
    last_seen_at: datetime
    failures: List[Dict[str, Any]]
    trajectory_ids: List[str]
    session_ids: List[str]
    evaluator_versions: List[str]
    tool_names: List[str]
    guard_check_ids: List[str]
    counterexamples: List[Dict[str, Any]]


class InsufficientPatternMaturityError(ValueError):
    """Raised when reflection is attempted on a non-mature (e.g. CANDIDATE) pattern."""
    pass


class ReflectionEngine:
    """
    Authoritative intelligence service for synthesizing structured reflections
    from validated and confirmed recurring failure patterns.
    """

    def __init__(
        self,
        config: Optional[ReflectionConfig] = None,
        event_sink: Optional[Callable[[P18EventEnvelope], Any]] = None,
    ):
        self.config = config or ReflectionConfig.load()
        self._event_sink = event_sink

    def _dispatch_event(
        self,
        event_type: P18EventType,
        payload: Dict[str, Any],
        trajectory_id: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> None:
        """Dispatches canonical P18EventEnvelope for reflection events."""
        effective_traj = trajectory_id or "traj_system"
        effective_sess = session_id or (f"sess_{effective_traj}" if effective_traj else "sess_system")

        envelope = P18EventEnvelope(
            event_id=str(uuid.uuid4()),
            event_type=event_type,
            schema_version=1,
            timestamp=utc_now(),
            session_id=effective_sess,
            trajectory_id=effective_traj,
            sequence=0,
            agent_key="reflection_engine",
            source="intelligence_engine",
            payload=payload,
        )

        if self._event_sink:
            try:
                self._event_sink(envelope)
            except Exception as e:
                logger.warning(f"Error dispatching reflection event to custom sink: {e}")
        else:
            try:
                from backend.app.persistence.service import global_trajectory_persistence
                global_trajectory_persistence.schedule_persist_event(envelope)
            except Exception as e:
                logger.debug(f"Direct outbox dispatch for reflection event skipped: {e}")

    def build_context(self, session: Session, pattern_id: str) -> ReflectionContext:
        """Constructs an immutable ReflectionContext snapshot from PostgreSQL."""
        pattern_repo = FailurePatternRepository(session)
        pattern = pattern_repo.get_pattern(pattern_id)
        if not pattern:
            raise ValueError(f"FailurePattern '{pattern_id}' not found")

        # Fetch associated failures
        failures_raw = pattern_repo.get_pattern_failures(pattern_id)
        failures_data: List[Dict[str, Any]] = []
        for f in failures_raw:
            failures_data.append({
                "failure_id": f.failure_id,
                "evaluation_id": f.evaluation_id,
                "trajectory_id": f.trajectory_id,
                "session_id": f.session_id,
                "metric_id": f.metric_id,
                "metric_family": f.metric_family,
                "evaluator_version": f.evaluator_version,
                "agent_key": f.agent_key,
                "severity": f.severity,
                "failure_class": f.failure_class,
                "fingerprint": f.fingerprint,
                "evidence_references": f.evidence_references or [],
                "metadata": f.failure_metadata or {},
                "occurred_at": f.occurred_at,
            })

        traj_ids = sorted(list({f["trajectory_id"] for f in failures_data if f["trajectory_id"]}))
        sess_ids = sorted(list({f["session_id"] for f in failures_data if f["session_id"]}))
        eval_vers = sorted(list({f["evaluator_version"] for f in failures_data if f["evaluator_version"]}))

        # Extract tools and guard checks mentioned in failures
        tool_names = set()
        guard_checks = set()
        for f in failures_data:
            meta = f["metadata"]
            if meta.get("tool_name"):
                tool_names.add(str(meta.get("tool_name")).lower())
            if meta.get("guard_check_id"):
                guard_checks.add(str(meta.get("guard_check_id")))
            for ev in f["evidence_references"]:
                if isinstance(ev, str):
                    if ev.startswith("tool:") or ev.startswith("tool_"):
                        tool_names.add(ev.split(":")[-1].lower())
                    elif ev.startswith("guard:") or ev.startswith("G-"):
                        guard_checks.add(ev.split(":")[-1])
                elif isinstance(ev, dict):
                    if ev.get("tool_name"):
                        tool_names.add(str(ev.get("tool_name")).lower())
                    if ev.get("check_id"):
                        guard_checks.add(str(ev.get("check_id")))

        # Search for counterexamples:
        # Trajectories with same agent or tools where corresponding evaluation passed
        counterexamples = self._search_counterexamples(
            session=session,
            metrics=pattern.metric_ids if isinstance(pattern.metric_ids, list) else [pattern.metric_ids],
            agents=pattern.agent_keys if isinstance(pattern.agent_keys, list) else [pattern.agent_keys],
            failure_traj_ids=set(traj_ids),
        )

        return ReflectionContext(
            pattern_id=pattern.pattern_id,
            fingerprint=pattern.fingerprint,
            pattern_status=pattern.status,
            metric_family=pattern.metric_family,
            metrics=pattern.metric_ids if isinstance(pattern.metric_ids, list) else [pattern.metric_ids],
            agents=pattern.agent_keys if isinstance(pattern.agent_keys, list) else [pattern.agent_keys],
            occurrence_count=pattern.occurrence_count,
            distinct_trajectories=pattern.distinct_trajectory_count,
            distinct_sessions=pattern.distinct_session_count,
            pattern_confidence=pattern.confidence,
            severity=pattern.severity,
            first_seen_at=pattern.first_seen_at,
            last_seen_at=pattern.last_seen_at,
            failures=failures_data,
            trajectory_ids=traj_ids,
            session_ids=sess_ids,
            evaluator_versions=eval_vers,
            tool_names=sorted(list(tool_names)),
            guard_check_ids=sorted(list(guard_checks)),
            counterexamples=counterexamples,
        )

    def _search_counterexamples(
        self,
        session: Session,
        metrics: List[str],
        agents: List[str],
        failure_traj_ids: set[str],
    ) -> List[Dict[str, Any]]:
        """
        Actively queries for contradictory evidence:
        trajectories where the evaluated metric passed under otherwise similar conditions.
        """
        counterexamples: List[Dict[str, Any]] = []
        try:
            # Query evaluation results where metric passed
            stmt = (
                select(EvaluationResultRecord)
                .where(
                    EvaluationResultRecord.metric_id.in_(metrics),
                    EvaluationResultRecord.status == "PASS",
                )
                .order_by(EvaluationResultRecord.created_at.desc())
                .limit(20)
            )
            pass_results = list(session.execute(stmt).scalars().all())
            for pr in pass_results:
                if pr.trajectory_id not in failure_traj_ids:
                    counterexamples.append({
                        "counter_type": "PASSING_EVALUATION",
                        "trajectory_id": pr.trajectory_id,
                        "metric_id": pr.metric_id,
                        "evaluation_id": pr.evaluation_id,
                        "evaluated_at": pr.created_at.isoformat() if pr.created_at else None,
                        "details": f"Metric '{pr.metric_id}' evaluated PASS in trajectory '{pr.trajectory_id}'",
                    })
        except Exception as e:
            logger.debug(f"Counterexample search encountered ignorable query notice: {e}")

        return counterexamples

    def synthesize_observations(self, ctx: ReflectionContext) -> List[str]:
        """
        Generates purely FACTUAL observations directly supported by authoritative evidence.
        Strictly avoids causal language or speculative conclusions.
        """
        total = max(1, len(ctx.failures))
        observations: List[str] = []

        # 1. Metric recurrence facts
        metrics_str = ", ".join(ctx.metrics)
        observations.append(
            f"Metric(s) [{metrics_str}] failed {ctx.occurrence_count} times "
            f"across {ctx.distinct_trajectories} distinct trajectories and {ctx.distinct_sessions} sessions."
        )

        # 2. Evaluator versions
        eval_vers_str = ", ".join(ctx.evaluator_versions) if ctx.evaluator_versions else "unknown"
        observations.append(
            f"Failures recorded under evaluator version(s): [{eval_vers_str}]."
        )

        # 3. Agent distribution facts
        agent_counts: Dict[str, int] = {}
        for f in ctx.failures:
            ak = f.get("agent_key") or "unspecified"
            agent_counts[ak] = agent_counts.get(ak, 0) + 1

        for ag, cnt in sorted(agent_counts.items(), key=lambda x: x[1], reverse=True):
            pct = (cnt / float(total)) * 100.0
            observations.append(
                f"Agent '{ag}' was active in {cnt} out of {total} observed failures ({pct:.1f}%)."
            )

        # 4. Tool usage facts
        if ctx.tool_names:
            tools_str = ", ".join(ctx.tool_names)
            observations.append(
                f"Tool invocation metadata references tool(s): [{tools_str}] in failure context."
            )

        # 5. Guard check facts
        if ctx.guard_check_ids:
            guards_str = ", ".join(ctx.guard_check_ids)
            observations.append(
                f"Runtime Guard check(s) [{guards_str}] were triggered across failure trajectories."
            )

        # 6. Temporal bounds
        observations.append(
            f"First failure occurred at {ctx.first_seen_at.isoformat()}, "
            f"most recent failure occurred at {ctx.last_seen_at.isoformat()}."
        )

        return observations

    def gather_evidence(self, ctx: ReflectionContext) -> List[Dict[str, Any]]:
        """Compiles concrete, traceable structured evidence items."""
        evidence: List[Dict[str, Any]] = []

        # Top representative failures
        for f in ctx.failures[:10]:
            evidence.append({
                "evidence_id": f"ev_fail_{f['failure_id']}",
                "evidence_type": "FAILURE_RECORD",
                "reference_id": f["failure_id"],
                "trajectory_id": f["trajectory_id"],
                "metric_id": f["metric_id"],
                "evaluator_version": f["evaluator_version"],
                "agent_key": f["agent_key"],
                "occurred_at": f["occurred_at"].isoformat() if hasattr(f["occurred_at"], "isoformat") else str(f["occurred_at"]),
                "details": {
                    "severity": f["severity"],
                    "failure_class": f["failure_class"],
                    "fingerprint": f["fingerprint"],
                },
            })

        # Trajectory evidence
        for tid in ctx.trajectory_ids[:5]:
            evidence.append({
                "evidence_id": f"ev_traj_{tid}",
                "evidence_type": "TRAJECTORY",
                "reference_id": tid,
                "metric_id": ctx.metrics[0] if ctx.metrics else "UNKNOWN",
                "details": {
                    "pattern_id": ctx.pattern_id,
                },
            })

        return evidence

    def evaluate_counterevidence(self, ctx: ReflectionContext) -> List[Dict[str, Any]]:
        """
        Compiles counterevidence that challenges leading hypotheses.
        Returns empty list if no contradictory evidence exists in available window.
        """
        counterevidence: List[Dict[str, Any]] = []
        for ce in ctx.counterexamples:
            counterevidence.append({
                "counterevidence_id": f"counter_{ce.get('trajectory_id')}_{ce.get('metric_id')}",
                "type": ce.get("counter_type", "PASSING_EVALUATION"),
                "reference_id": ce.get("trajectory_id"),
                "metric_id": ce.get("metric_id"),
                "details": ce.get("details"),
            })
        return counterevidence

    def generate_hypotheses(
        self,
        ctx: ReflectionContext,
        evidence: List[Dict[str, Any]],
        counterevidence: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        Synthesizes candidate hypotheses from structured correlations in evidence.
        Does NOT state causal certainty; phrases as evidence-backed possibilities.
        """
        hypotheses: List[Dict[str, Any]] = []
        total_failures = max(1, len(ctx.failures))
        failure_ids = [f["failure_id"] for f in ctx.failures]

        # 1. Tool-Specific Hypothesis
        if ctx.tool_names:
            primary_tool = ctx.tool_names[0]
            supporting = [
                f["failure_id"] for f in ctx.failures
                if primary_tool in str(f.get("metadata", {})).lower()
                or any(primary_tool in str(ev).lower() for ev in f.get("evidence_references", []))
            ]
            if not supporting:
                supporting = failure_ids  # Tool referenced pattern-wide

            # Counterevidence specific to tool
            tool_counter = [ce["reference_id"] for ce in counterevidence]
            conf, basis = calculate_hypothesis_confidence(
                supporting_evidence_count=len(supporting),
                total_failures=total_failures,
                counterevidence_count=len(tool_counter),
            )
            status = HypothesisStatus.WEAKENED.value if tool_counter else HypothesisStatus.SUPPORTED.value

            hypotheses.append({
                "hypothesis_id": f"hyp_tool_{uuid.uuid4().hex[:8]}",
                "statement": (
                    f"Evidence suggests recurring execution failure involving tool '{primary_tool}' "
                    f"under metric family '{ctx.metric_family}'."
                ),
                "supporting_evidence": supporting[:10],
                "counterevidence": tool_counter[:5],
                "confidence": conf,
                "confidence_basis": basis,
                "falsification_signal": (
                    f"Consistent successful execution of tool '{primary_tool}' under identical "
                    f"interaction parameters would weaken this hypothesis."
                ),
                "status": status,
            })

        # 2. Agent-Specific Correlation Hypothesis
        if ctx.agents and len(ctx.agents) == 1:
            primary_agent = ctx.agents[0]
            supporting_agent = [
                f["failure_id"] for f in ctx.failures
                if (f.get("agent_key") or "").lower() == primary_agent.lower()
            ]
            agent_counter = [ce["reference_id"] for ce in counterevidence]
            conf, basis = calculate_hypothesis_confidence(
                supporting_evidence_count=len(supporting_agent),
                total_failures=total_failures,
                counterevidence_count=len(agent_counter),
            )
            status = HypothesisStatus.WEAKENED.value if agent_counter else HypothesisStatus.SUPPORTED.value

            hypotheses.append({
                "hypothesis_id": f"hyp_agent_{uuid.uuid4().hex[:8]}",
                "statement": (
                    f"Evidence suggests behavioral pattern correlated with agent '{primary_agent}' "
                    f"across {len(supporting_agent)} observed failure turns."
                ),
                "supporting_evidence": supporting_agent[:10],
                "counterevidence": agent_counter[:5],
                "confidence": conf,
                "confidence_basis": basis,
                "falsification_signal": (
                    f"Observation of identical failure under alternative agents or 100% compliant turns "
                    f"under '{primary_agent}' would falsify agent-specific causality."
                ),
                "status": status,
            })

        # 3. Guard Check Hypothesis
        if ctx.guard_check_ids:
            primary_guard = ctx.guard_check_ids[0]
            supporting_guard = [
                f["failure_id"] for f in ctx.failures
                if primary_guard in str(f.get("metadata", {}))
                or any(primary_guard in str(ev) for ev in f.get("evidence_references", []))
            ]
            conf, basis = calculate_hypothesis_confidence(
                supporting_evidence_count=len(supporting_guard) or total_failures,
                total_failures=total_failures,
                counterevidence_count=0,
            )
            hypotheses.append({
                "hypothesis_id": f"hyp_guard_{uuid.uuid4().hex[:8]}",
                "statement": (
                    f"Evidence indicates recurring violation of Runtime Guard assertion '{primary_guard}'."
                ),
                "supporting_evidence": (supporting_guard or failure_ids)[:10],
                "counterevidence": [],
                "confidence": conf,
                "confidence_basis": basis,
                "falsification_signal": (
                    f"Demonstration of compliant candidate responses passing assertion '{primary_guard}' "
                    f"would clarify guard boundary condition."
                ),
                "status": HypothesisStatus.SUPPORTED.value,
            })

        # 4. Canonical Deterministic Evaluator Correlation (Baseline Hypothesis)
        metric_name = ctx.metrics[0] if ctx.metrics else "DETERMINISTIC_METRIC"
        eval_counter = [ce["reference_id"] for ce in counterevidence]
        conf, basis = calculate_hypothesis_confidence(
            supporting_evidence_count=total_failures,
            total_failures=total_failures,
            counterevidence_count=len(eval_counter),
        )
        hypotheses.append({
            "hypothesis_id": f"hyp_eval_{uuid.uuid4().hex[:8]}",
            "statement": (
                f"Evidence demonstrates consistent evaluation failure for metric '{metric_name}' "
                f"with deterministic fingerprint '{ctx.fingerprint[:16]}...'."
            ),
            "supporting_evidence": failure_ids[:10],
            "counterevidence": eval_counter[:5],
            "confidence": conf,
            "confidence_basis": basis,
            "falsification_signal": (
                f"Evaluation runs evaluating PASS on identical trajectory metadata with evaluator "
                f"'{ctx.evaluator_versions[0] if ctx.evaluator_versions else 'deterministic-v1'}'."
            ),
            "status": HypothesisStatus.SUPPORTED.value if not eval_counter else HypothesisStatus.WEAKENED.value,
        })

        return hypotheses

    def identify_unknowns(self, ctx: ReflectionContext) -> List[str]:
        """
        Explicitly identifies information that cannot be determined from available telemetry.
        Unknowns are treated as first-class findings rather than hidden assumptions.
        """
        unknowns: List[str] = []

        # Telemetry gaps
        has_tool_duration = any(
            isinstance(f.get("metadata"), dict) and f["metadata"].get("duration_ms") is not None
            for f in ctx.failures
        )
        if ctx.tool_names and not has_tool_duration:
            unknowns.append("Tool execution duration/latency not captured in structured telemetry for failure records.")

        # Intent confidence
        has_intent_confidence = any(
            isinstance(f.get("metadata"), dict) and f["metadata"].get("intent_confidence") is not None
            for f in ctx.failures
        )
        if not has_intent_confidence:
            unknowns.append("User intent interpretation confidence score was not preserved in trajectory metadata.")

        # Model configuration telemetry
        unknowns.append("Underlying model temperature and sampling parameters not recorded in trajectory event envelope.")

        # Counterexample sample adequacy
        if len(ctx.counterexamples) < 3:
            unknowns.append(
                f"Counterexample sample size is limited ({len(ctx.counterexamples)} passing comparisons identified in current window)."
            )

        return unknowns

    def reflect_on_pattern(
        self,
        session: Session,
        pattern_id: str,
        force: bool = False,
    ) -> Dict[str, Any]:
        """
        Executes end-to-end analytical reflection on a pattern.
        Returns a dictionary containing the saved ReflectionRecord or maturity status.
        """
        pattern_repo = FailurePatternRepository(session)
        refl_repo = ReflectionRepository(session)

        pattern = pattern_repo.get_pattern(pattern_id)
        if not pattern:
            raise ValueError(f"Pattern '{pattern_id}' not found")

        # 1. Input boundary check: Only VALIDATED and CONFIRMED patterns
        mature_statuses = {PatternStatus.VALIDATED.value, PatternStatus.CONFIRMED.value}
        if pattern.status not in mature_statuses and not force:
            logger.info(
                f"Pattern '{pattern_id}' has status '{pattern.status}' (maturity insufficient for reflection). Skipping."
            )
            return {
                "status": "INSUFFICIENT_PATTERN_MATURITY",
                "pattern_id": pattern_id,
                "pattern_status": pattern.status,
                "reflection": None,
            }

        # 2. Check idempotency: If reflection exists for this pattern and version, return existing
        existing_refl = refl_repo.get_reflection_by_pattern_and_version(
            pattern_id=pattern_id,
            reflection_version=self.config.reflection_version,
        )
        if existing_refl and not force:
            logger.info(
                f"Idempotent reflection '{existing_refl.reflection_id}' already exists for pattern '{pattern_id}' at version '{self.config.reflection_version}'."
            )
            return {
                "status": "EXISTING",
                "pattern_id": pattern_id,
                "reflection": existing_refl,
            }

        # 3. Construct immutable ReflectionContext
        ctx = self.build_context(session=session, pattern_id=pattern_id)

        # 4. Synthesize observations
        observations = self.synthesize_observations(ctx)

        # 5. Gather supporting evidence
        evidence = self.gather_evidence(ctx)

        # 6. Evaluate counterevidence
        counterevidence = self.evaluate_counterevidence(ctx)

        # 7. Generate candidate hypotheses
        hypotheses = self.generate_hypotheses(
            ctx=ctx, evidence=evidence, counterevidence=counterevidence
        )

        # 8. Identify unknowns
        unknowns = self.identify_unknowns(ctx)

        # 9. Compute overall reflection confidence (average of supported hypotheses)
        supported_confs = [h["confidence"] for h in hypotheses if h["status"] == HypothesisStatus.SUPPORTED.value]
        reflection_confidence = (
            round(sum(supported_confs) / float(len(supported_confs)), 4)
            if supported_confs else 0.0
        )

        # 10. Determine actionability
        actionability = determine_actionability(
            occurrence_count=ctx.occurrence_count,
            distinct_trajectory_count=ctx.distinct_trajectories,
            confidence=reflection_confidence,
            config=self.config,
        )

        # 11. Supersede any prior version reflections for this pattern
        refl_repo.supersede_prior_reflections(
            pattern_id=pattern_id,
            current_version=self.config.reflection_version,
        )

        # 12. Persist new ReflectionRecord
        supporting_fids = [f["failure_id"] for f in ctx.failures]
        refl_record = ReflectionRecord(
            reflection_id=f"refl_{uuid.uuid4().hex[:12]}",
            pattern_id=pattern_id,
            reflection_version=self.config.reflection_version,
            status=ReflectionStatus.CREATED.value,
            generated_at=utc_now(),
            pattern_status=pattern.status,
            observation_summary={"items": observations},
            evidence=evidence,
            counterevidence=counterevidence if counterevidence else [{"note": "No contradictory evidence identified in available window."}],
            hypotheses=hypotheses,
            unknowns=unknowns,
            confidence=reflection_confidence,
            actionability=actionability,
            supporting_failure_ids=supporting_fids,
            supporting_trajectory_ids=ctx.trajectory_ids,
            evaluator_versions=ctx.evaluator_versions,
            reflection_metadata={
                "metric_family": ctx.metric_family,
                "distinct_trajectories": ctx.distinct_trajectories,
                "distinct_sessions": ctx.distinct_sessions,
                "occurrence_count": ctx.occurrence_count,
            },
            created_at=utc_now(),
            updated_at=utc_now(),
        )

        saved_refl = refl_repo.save_reflection(refl_record)
        session.flush()

        # 13. Dispatch canonical reflection.created event
        self._dispatch_event(
            event_type=P18EventType.REFLECTION_CREATED,
            trajectory_id=ctx.trajectory_ids[0] if ctx.trajectory_ids else None,
            session_id=ctx.session_ids[0] if ctx.session_ids else None,
            payload={
                "reflection_id": saved_refl.reflection_id,
                "pattern_id": pattern_id,
                "reflection_version": saved_refl.reflection_version,
                "status": saved_refl.status,
                "pattern_status": saved_refl.pattern_status,
                "confidence": saved_refl.confidence,
                "actionability": saved_refl.actionability,
                "hypotheses_count": len(hypotheses),
                "unknowns_count": len(unknowns),
            },
        )

        # 14. Optional non-blocking, failure-isolated Langfuse projection
        try:
            self._project_to_langfuse(saved_refl, ctx)
        except Exception as lf_err:
            logger.debug(f"Langfuse projection skipped due to error: {lf_err}")

        return {
            "status": "CREATED",
            "pattern_id": pattern_id,
            "reflection": saved_refl,
        }

    def _project_to_langfuse(self, reflection: ReflectionRecord, ctx: ReflectionContext) -> None:
        """Asynchronous, failure-isolated observability trace projection."""
        try:
            from backend.app.observability import is_langfuse_enabled, global_tracer
            if is_langfuse_enabled() and global_tracer and getattr(global_tracer, "is_enabled", False):
                sanitized_meta = {
                    "reflection_id": reflection.reflection_id,
                    "pattern_id": reflection.pattern_id,
                    "confidence": reflection.confidence,
                    "actionability": reflection.actionability,
                    "pattern_status": reflection.pattern_status,
                    "hypotheses_count": len(reflection.hypotheses if isinstance(reflection.hypotheses, list) else []),
                }
                logger.debug(
                    f"Observability projection for reflection '{reflection.reflection_id}': {sanitized_meta}"
                )
        except Exception as e:
            logger.debug(f"Langfuse observability projection for reflection skipped: {e}")


# Global singleton instance
global_reflection_engine = ReflectionEngine()
