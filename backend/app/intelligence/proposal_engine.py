"""
VELTRIX P1.8 — Phase 7A Improvement Proposal Engine
Transforms mature, evidence-backed reflections into structured, reviewable,
and reversible improvement proposals without autonomous production mutation.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid
from loguru import logger
from sqlalchemy.orm import Session

from backend.app.intelligence.config import (
    ProposalConfig,
    calculate_proposal_confidence,
)
from backend.app.models.entities_p18 import (
    FailurePatternRecord,
    ImprovementProposalRecord,
    ReflectionRecord,
)
from backend.app.repositories.failure_pattern_repository import FailurePatternRepository
from backend.app.repositories.proposal_repository import ProposalRepository
from backend.app.repositories.reflection_repository import ReflectionRepository
from backend.app.schemas.p18_contracts import (
    ChangeType,
    P18EventEnvelope,
    P18EventType,
    PatternStatus,
    ProposalStatus,
    Severity,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class ProposalContext:
    """Immutable snapshot of authoritative reflection data for proposal synthesis."""
    pattern_id: str
    reflection_id: str
    proposal_version: int
    pattern_status: str
    metric_family: str
    metrics: List[str]
    agents: List[str]
    tools: List[str]
    occurrence_count: int
    distinct_trajectories: int
    distinct_sessions: int
    reflection_confidence: float
    actionability: str
    observations: List[str]
    evidence_items: List[Dict[str, Any]]
    counterevidence_items: List[Dict[str, Any]]
    hypotheses: List[Dict[str, Any]]
    unknowns: List[str]
    supporting_failure_ids: List[str]
    supporting_trajectory_ids: List[str]
    evaluator_versions: List[str]


class ProposalEngine:
    """
    Authoritative intelligence service for synthesizing advisory, structured
    improvement proposals from mature reflection records.
    """

    def __init__(
        self,
        config: Optional[ProposalConfig] = None,
        event_sink: Optional[Callable[[P18EventEnvelope], Any]] = None,
    ):
        self.config = config or ProposalConfig.load()
        self._event_sink = event_sink

    def _dispatch_event(
        self,
        event_type: P18EventType,
        payload: Dict[str, Any],
        trajectory_id: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> None:
        """Dispatches canonical P18EventEnvelope for proposal events."""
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
            agent_key="proposal_engine",
            source="intelligence_engine",
            payload=payload,
        )

        if self._event_sink:
            try:
                self._event_sink(envelope)
            except Exception as e:
                logger.warning(f"Error dispatching proposal event to custom sink: {e}")
        else:
            try:
                from backend.app.persistence.service import global_trajectory_persistence
                global_trajectory_persistence.schedule_persist_event(envelope)
            except Exception as e:
                logger.debug(f"Direct outbox dispatch for proposal event skipped: {e}")

    def build_context(
        self, session: Session, reflection_id: str, version: Optional[int] = None
    ) -> ProposalContext:
        """Constructs an immutable ProposalContext snapshot from PostgreSQL."""
        refl_repo = ReflectionRepository(session)
        pat_repo = FailurePatternRepository(session)

        refl = refl_repo.get_reflection(reflection_id)
        if not refl:
            raise ValueError(f"Reflection '{reflection_id}' not found")

        pat = pat_repo.get_pattern(refl.pattern_id)
        if not pat:
            raise ValueError(f"Parent FailurePattern '{refl.pattern_id}' not found")

        tools: List[str] = []
        if isinstance(pat.evidence_summary, dict) and pat.evidence_summary.get("primary_tool"):
            tools.append(str(pat.evidence_summary["primary_tool"]))

        # Extract tools from evidence references
        ev_list = refl.evidence if isinstance(refl.evidence, list) else []
        for ev in ev_list:
            if isinstance(ev, dict) and ev.get("details"):
                t = ev["details"].get("tool_name")
                if t and t not in tools:
                    tools.append(str(t))

        obs_items = (
            refl.observation_summary.get("items", [])
            if isinstance(refl.observation_summary, dict)
            else []
        )

        return ProposalContext(
            pattern_id=pat.pattern_id,
            reflection_id=refl.reflection_id,
            proposal_version=version or self.config.proposal_version,
            pattern_status=pat.status,
            metric_family=pat.metric_family,
            metrics=pat.metric_ids if isinstance(pat.metric_ids, list) else [pat.metric_ids],
            agents=pat.agent_keys if isinstance(pat.agent_keys, list) else [pat.agent_keys],
            tools=tools,
            occurrence_count=pat.occurrence_count,
            distinct_trajectories=pat.distinct_trajectory_count,
            distinct_sessions=pat.distinct_session_count,
            reflection_confidence=refl.confidence,
            actionability=refl.actionability,
            observations=obs_items,
            evidence_items=ev_list,
            counterevidence_items=refl.counterevidence if isinstance(refl.counterevidence, list) else [],
            hypotheses=refl.hypotheses if isinstance(refl.hypotheses, list) else [],
            unknowns=refl.unknowns if isinstance(refl.unknowns, list) else [],
            supporting_failure_ids=refl.supporting_failure_ids if isinstance(refl.supporting_failure_ids, list) else [],
            supporting_trajectory_ids=refl.supporting_trajectory_ids if isinstance(refl.supporting_trajectory_ids, list) else [],
            evaluator_versions=refl.evaluator_versions if isinstance(refl.evaluator_versions, list) else [],
        )

    def generate_proposal(
        self,
        session: Session,
        reflection_id: str,
        proposal_version: Optional[int] = None,
        force: bool = False,
    ) -> Dict[str, Any]:
        """
        Synthesizes a reviewable ImprovementProposal from a reflection record.
        Enforces maturity gating, completeness verification, risk classification,
        validation plans, and rollback procedures.
        """
        refl_repo = ReflectionRepository(session)
        prop_repo = ProposalRepository(session)

        refl = refl_repo.get_reflection(reflection_id)
        if not refl:
            raise ValueError(f"Reflection '{reflection_id}' not found")

        # 1. Maturity Gating: Only VALIDATED and CONFIRMED patterns
        mature_statuses = {PatternStatus.VALIDATED.value, PatternStatus.CONFIRMED.value}
        if refl.pattern_status not in mature_statuses and not force:
            logger.info(
                f"Reflection '{reflection_id}' is tied to status '{refl.pattern_status}'. Skipping proposal generation."
            )
            return {
                "status": "INSUFFICIENT_PATTERN_MATURITY",
                "reflection_id": reflection_id,
                "pattern_status": refl.pattern_status,
                "proposal": None,
            }

        # 2. Critical Unknowns Gating:
        unknowns_count = len(refl.unknowns if isinstance(refl.unknowns, list) else [])
        if unknowns_count > self.config.max_critical_unknowns and not force:
            logger.warning(
                f"Reflection '{reflection_id}' contains {unknowns_count} unresolved unknowns (exceeds limit {self.config.max_critical_unknowns})."
            )
            return {
                "status": "BLOCKED_BY_CRITICAL_UNKNOWNS",
                "reflection_id": reflection_id,
                "unknowns_count": unknowns_count,
                "proposal": None,
            }

        version = proposal_version or self.config.proposal_version

        # 3. Idempotency Check
        existing_prop = prop_repo.get_proposal_by_pattern_reflection_version(
            pattern_id=refl.pattern_id,
            reflection_id=reflection_id,
            version=version,
        )
        if existing_prop and not force:
            logger.info(
                f"Proposal '{existing_prop.proposal_id}' already exists for reflection '{reflection_id}' version {version}."
            )
            return {
                "status": "EXISTING",
                "proposal_id": existing_prop.proposal_id,
                "proposal": existing_prop,
            }

        # 4. Construct immutable ProposalContext
        ctx = self.build_context(session=session, reflection_id=reflection_id, version=version)

        # 5. Synthesize required proposal sections
        problem = self._synthesize_problem(ctx)
        evidence = self._synthesize_evidence(ctx)
        refl_summary = self._synthesize_reflection_summary(ctx)
        change_type, proposed_change = self._determine_change(ctx)
        scope = self._synthesize_scope(ctx, change_type)
        expected_impact = self._synthesize_expected_impact(ctx)
        risk = self._classify_risk(ctx, change_type)
        val_plan = self._construct_validation_plan(ctx)
        rb_plan = self._construct_rollback_plan(ctx, change_type)
        why_now = self._synthesize_why_now(ctx)

        # 6. Calculate deterministic proposal confidence
        conf, conf_basis = calculate_proposal_confidence(
            reflection_confidence=ctx.reflection_confidence,
            supporting_count=len(ctx.supporting_failure_ids),
            counter_count=len(ctx.counterevidence_items),
            risk_level=risk["risk_level"],
        )

        title = f"Improvement Proposal: Mitigate {ctx.metric_family} Failures ({', '.join(ctx.metrics)})"

        # 7. Supersede older proposals for this reflection
        prop_repo.supersede_prior_proposals(
            pattern_id=ctx.pattern_id,
            reflection_id=ctx.reflection_id,
            current_version=version,
        )

        # 8. Persist new ImprovementProposalRecord
        proposal_rec = ImprovementProposalRecord(
            proposal_id=f"prop_{uuid.uuid4().hex[:12]}",
            proposal_version=version,
            pattern_id=ctx.pattern_id,
            reflection_id=ctx.reflection_id,
            status=ProposalStatus.DRAFT.value,
            change_type=change_type.value if hasattr(change_type, "value") else str(change_type),
            title=title,
            problem=problem,
            evidence=evidence,
            reflection_summary=refl_summary,
            proposed_change=proposed_change,
            scope=scope,
            expected_impact=expected_impact,
            risk=risk,
            validation_plan=val_plan,
            rollback_plan=rb_plan,
            why_now=why_now,
            confidence=conf,
            proposal_metadata={
                "confidence_basis": conf_basis,
                "actionability": ctx.actionability,
                "pattern_status": ctx.pattern_status,
                "evaluator_versions": ctx.evaluator_versions,
            },
            created_at=utc_now(),
            updated_at=utc_now(),
        )

        saved_prop = prop_repo.save_proposal(proposal_rec)
        session.flush()

        # 9. Emit canonical proposal.created event
        self._dispatch_event(
            event_type=P18EventType.PROPOSAL_CREATED,
            trajectory_id=ctx.supporting_trajectory_ids[0] if ctx.supporting_trajectory_ids else None,
            payload={
                "proposal_id": saved_prop.proposal_id,
                "pattern_id": saved_prop.pattern_id,
                "reflection_id": saved_prop.reflection_id,
                "proposal_version": saved_prop.proposal_version,
                "status": saved_prop.status,
                "change_type": saved_prop.change_type,
                "confidence": saved_prop.confidence,
                "risk_level": risk["risk_level"],
            },
        )

        # 10. Optional non-blocking, failure-isolated Langfuse projection
        try:
            self._project_to_langfuse(saved_prop, ctx)
        except Exception as e:
            logger.debug(f"Langfuse projection failed safely: {e}")

        return {
            "status": "CREATED",
            "proposal_id": saved_prop.proposal_id,
            "proposal": saved_prop,
        }

    def _synthesize_problem(self, ctx: ProposalContext) -> str:
        """Synthesizes an evidence-grounded problem statement without speculative claims."""
        agents_str = ", ".join(ctx.agents) if ctx.agents else "unspecified agents"
        metrics_str = ", ".join(ctx.metrics)
        tools_str = f" involving tool(s) '{', '.join(ctx.tools)}'" if ctx.tools else ""
        return (
            f"Observed {ctx.occurrence_count} recurring evaluation failure(s) under metric(s) [{metrics_str}] "
            f"across {ctx.distinct_trajectories} distinct trajectory(ies) and {ctx.distinct_sessions} session(s) "
            f"with active agent(s) '{agents_str}'{tools_str}. "
            f"Pattern status is {ctx.pattern_status} with verified reflection confidence {ctx.reflection_confidence:.2f}."
        )

    def _synthesize_evidence(self, ctx: ProposalContext) -> Dict[str, Any]:
        """Compiles authoritative evidence references."""
        return {
            "pattern_id": ctx.pattern_id,
            "reflection_id": ctx.reflection_id,
            "metric_ids": ctx.metrics,
            "evaluator_versions": ctx.evaluator_versions,
            "representative_failure_ids": ctx.supporting_failure_ids[:10],
            "representative_trajectory_ids": ctx.supporting_trajectory_ids[:5],
            "evidence_item_count": len(ctx.evidence_items),
            "counterevidence_summary": [
                ce.get("details", ce.get("note", "counterexample")) for ce in ctx.counterevidence_items[:3]
            ],
        }

    def _synthesize_reflection_summary(self, ctx: ProposalContext) -> Dict[str, Any]:
        """Summarizes reflection findings preserving linguistic uncertainty."""
        hyp_summaries = []
        for h in ctx.hypotheses[:3]:
            hyp_summaries.append({
                "statement": h.get("statement", ""),
                "status": h.get("status", "PROPOSED"),
                "confidence": h.get("confidence", 0.0),
                "falsification_signal": h.get("falsification_signal", ""),
            })

        return {
            "reflection_confidence": ctx.reflection_confidence,
            "actionability": ctx.actionability,
            "leading_hypotheses": hyp_summaries,
            "identified_unknowns": ctx.unknowns[:4],
        }

    def _determine_change(self, ctx: ProposalContext) -> Tuple[ChangeType, str]:
        """Determines bounded, testable change type and specific action recommendation."""
        # Tool failure correlation
        if ctx.tools or ctx.metric_family == "TOOL_USAGE":
            tool_name = ctx.tools[0] if ctx.tools else "specialist_tool"
            return (
                ChangeType.TOOL_BEHAVIOR,
                (
                    f"Refine execution timeout handling, argument validation, and fallback telemetry "
                    f"in '{tool_name}' service adapter to guarantee compliant structured responses."
                ),
            )

        # Identity or conversational failure
        if ctx.metric_family in ("IDENTITY", "CONVERSATION"):
            agent_name = ctx.agents[0] if ctx.agents else "agent"
            return (
                ChangeType.PROMPT_RULE,
                (
                    f"Update prompt system framing for agent '{agent_name}' to reinforce consistent role identification "
                    f"and eliminate ambiguous speaker handoffs."
                ),
            )

        # Grounding / Runtime Guard violation
        if ctx.metric_family == "GROUNDING":
            return (
                ChangeType.GUARD_RULE,
                (
                    f"Strengthen Runtime Guard numerical consistency and evidence extraction assertions "
                    f"for metric(s) [{', '.join(ctx.metrics)}]."
                ),
            )

        # Default configuration / policy refinement
        return (
            ChangeType.CONFIGURATION,
            (
                f"Adjust operational threshold and context propagation parameters for metric family '{ctx.metric_family}'."
            ),
        )

    def _synthesize_scope(self, ctx: ProposalContext, change_type: ChangeType) -> Dict[str, Any]:
        """Explicitly defines affected components, environments, and blast radius."""
        return {
            "affected_agents": ctx.agents,
            "affected_tools": ctx.tools,
            "affected_metrics": ctx.metrics,
            "affected_services": ["backend.app.intelligence", "backend.app.workers"],
            "target_environments": ["staging", "production"],
            "blast_radius": "ISOLATED_COMPONENT" if ctx.tools or ctx.agents else "SUBSYSTEM_WIDE",
        }

    def _synthesize_expected_impact(self, ctx: ProposalContext) -> str:
        """Generates measurable impact expectations without fabricated percentage guarantees."""
        return (
            f"Expected to reduce recurring failure rate across metric(s) [{', '.join(ctx.metrics)}] "
            f"and eliminate anomalous execution patterns observed in {ctx.distinct_trajectories} trajectories. "
            f"Anticipated operational impact: measurable decrease in evaluator FAIL verdicts and reduction in secondary guard repairs."
        )

    def _classify_risk(self, ctx: ProposalContext, change_type: ChangeType) -> Dict[str, Any]:
        """Classifies risk level with technical, behavioral, and regression breakdowns."""
        # Determine risk level based on change scope and unknowns
        unknowns_count = len(ctx.unknowns)
        if unknowns_count >= 3 or change_type == ChangeType.CODE:
            risk_level = "HIGH"
        elif unknowns_count >= 1 or ctx.distinct_trajectories >= 10:
            risk_level = "MEDIUM"
        else:
            risk_level = "LOW"

        return {
            "risk_level": risk_level,
            "technical_risk": "Low risk of side-effects when bounded to specific tool/prompt adapter.",
            "behavioral_risk": "Potential change in response formulation style for affected agent turns.",
            "regression_risk": "Monitored via frozen baseline suites; zero tolerance for regression.",
            "dependency_risk": "Depends on authoritative PostgreSQL telemetry schema.",
        }

    def _construct_validation_plan(self, ctx: ProposalContext) -> Dict[str, Any]:
        """Constructs concrete validation criteria including preservation of frozen baselines."""
        return {
            "required_tests": [
                "tests/test_p18_proposals.py",
                "tests/test_p18_reflection.py",
                "tests/test_p18_failure_patterns.py",
            ],
            "regression_criteria": {
                "p17c_baseline": "108/108 PASS (99 host + 8 VAD container + 1 CUDA STT container)",
                "p18_cumulative_baseline": "264/264 PASS across all evaluation and intelligence suites",
            },
            "replay_trajectories": ctx.supporting_trajectory_ids[:5],
            "success_criteria": f"Zero FAIL verdicts on metric(s) [{', '.join(ctx.metrics)}] during re-evaluation.",
            "failure_criteria": "Any regression in P1.7C, Runtime Guard latency > 20ms, or new evaluation errors.",
        }

    def _construct_rollback_plan(self, ctx: ProposalContext, change_type: ChangeType) -> Dict[str, Any]:
        """Specifies concrete, testable rollback procedure."""
        return {
            "mechanism": "CONFIGURATION_REVERT" if change_type == ChangeType.CONFIGURATION else "GIT_REVERT",
            "procedure": (
                f"1. Immediately revert configuration or adapter commit to previous stable release tag. "
                f"2. Restart worker processes and flush cache. "
                f"3. Verify trajectory evaluation returns to previous baseline state."
            ),
            "estimated_recovery_time_minutes": 2,
            "reversibility_guarantee": "100% reversible; no destructive schema or persistent data mutation.",
        }

    def _synthesize_why_now(self, ctx: ProposalContext) -> str:
        """Synthesizes objective timing justification based on measured recurrence."""
        return (
            f"Recurrence has accumulated {ctx.occurrence_count} failure events across {ctx.distinct_trajectories} distinct trajectories "
            f"and achieved {ctx.pattern_status} maturity with actionability '{ctx.actionability}'. "
            f"Addressing this issue now prevents further downstream pollution of operational telemetry."
        )

    def _project_to_langfuse(self, proposal: ImprovementProposalRecord, ctx: ProposalContext) -> None:
        """Non-blocking, failure-isolated Langfuse observability projection."""
        try:
            from backend.app.observability import is_langfuse_enabled, global_tracer
            if is_langfuse_enabled() and global_tracer and getattr(global_tracer, "is_enabled", False):
                sanitized_meta = {
                    "proposal_id": proposal.proposal_id,
                    "pattern_id": proposal.pattern_id,
                    "reflection_id": proposal.reflection_id,
                    "status": proposal.status,
                    "change_type": proposal.change_type,
                    "confidence": proposal.confidence,
                }
                logger.debug(f"Observability projection for proposal '{proposal.proposal_id}': {sanitized_meta}")
        except Exception as e:
            logger.debug(f"Langfuse observability projection for proposal skipped: {e}")


# Global singleton instance
global_proposal_engine = ProposalEngine()
