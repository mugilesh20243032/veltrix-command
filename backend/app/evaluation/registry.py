"""
VELTRIX P1.8 — Phase 4B Deterministic Evaluator Registry
Central, explicit registry for all Phase 4B deterministic metric evaluators.
"""

from dataclasses import dataclass, field
import logging
from typing import Any, Callable, Dict, List, Optional, Type

from backend.app.evaluation.constants import DEFAULT_EVALUATOR_VERSION
from backend.app.evaluation.context import EvaluationContext
from backend.app.evaluation.evaluators.base import BaseEvaluator
from backend.app.evaluation.evaluators.context import (
    ContextRestorationEvaluator,
    CrossAgentContextIsolationEvaluator,
    HistoricalContextLabelingEvaluator,
    SessionIdConsistencyEvaluator,
    TrajectoryIdConsistencyEvaluator,
)
from backend.app.evaluation.evaluators.efficiency import (
    EfficiencyToolCallCountEvaluator,
    EndToEndLatencyEvaluator,
    FallbackUsedEvaluator,
    GuardDegradedFlagEvaluator,
    GuardRepairCountEvaluator,
    HandoffCountEvaluator,
    LLMLatencyEvaluator,
    RetryCountEvaluator,
    RoutingLatencyEvaluator,
    STTLatencyEvaluator,
    ToolLatencyEvaluator,
    TTSLatencyEvaluator,
)
from backend.app.evaluation.evaluators.grounding import (
    FreshnessEvidenceEvaluator,
    NumericGroundingConsistencyEvaluator,
    RequiredEvidencePresentEvaluator,
    RuntimeGuardOutcomeEvaluator,
    ToolResponseConsistencyEvaluator,
)
from backend.app.evaluation.evaluators.identity import (
    ActiveAgentIdentityConsistencyEvaluator,
    ExplicitIdentityContradictionEvaluator,
    RoleContractEvidenceEvaluator,
)
from backend.app.evaluation.evaluators.routing import (
    AgentActivationConsistencyEvaluator,
    AgentStickinessEvaluator,
    HandoffConsistencyEvaluator,
    ReturnToMayaConsistencyEvaluator,
    RoutingDecisionPresentEvaluator,
    SelectedAgentValidEvaluator,
)
from backend.app.evaluation.evaluators.tool import (
    RequiredToolExecutedEvaluator,
    ToolCallCountEvaluator,
    ToolExecutionSuccessEvaluator,
    ToolFailureEvaluator,
    ToolFreshnessComplianceEvaluator,
    ToolResultAvailableEvaluator,
)
from backend.app.evaluation.evaluators.understanding import (
    IntentInterpretationEvaluator,
    NormalizationCompletedEvaluator,
    RequestCompletenessEvaluator,
    RequestReceivedEvaluator,
)
from backend.app.schemas.p18_contracts import (
    EvaluationStatus,
    EvaluationType,
    MetricDefinition,
    MetricFamily,
    MetricResult,
    Severity,
)

logger = logging.getLogger("backend.app.evaluation.registry")


@dataclass
class RegisteredMetricEntry:
    """Descriptor and execution binding for a registered metric."""
    metric_id: str
    name: str
    family: MetricFamily
    description: str
    evaluator_version: str
    deterministic: bool
    required_evidence: List[str]
    applicability_rule: str
    evaluator_class: Type[BaseEvaluator]
    evaluator_instance: BaseEvaluator

    def to_dict(self) -> Dict[str, Any]:
        return {
            "metric_id": self.metric_id,
            "name": self.name,
            "family": self.family.value if hasattr(self.family, "value") else str(self.family),
            "description": self.description,
            "evaluator_version": self.evaluator_version,
            "deterministic": self.deterministic,
            "required_evidence": self.required_evidence,
            "applicability_rule": self.applicability_rule,
        }

    def to_metric_definition(self) -> MetricDefinition:
        return MetricDefinition(
            metric_id=self.metric_id,
            version=self.evaluator_version,
            family=self.family,
            evaluator_type=EvaluationType.DETERMINISTIC,
            description=self.description,
            severity=self.evaluator_instance.severity,
            applicable_conditions=[self.applicability_rule],
        )


class EvaluatorRegistry:
    """
    Authoritative registry of all deterministic evaluators.
    Enforces uniqueness, immutability of registry state, and provides discovery.
    """

    def __init__(self):
        self._entries: Dict[str, RegisteredMetricEntry] = {}
        self._register_default_evaluators()

    def register(
        self,
        evaluator_class: Type[BaseEvaluator],
        applicability_rule: str = "Always evaluated when required evidence or applicability matches.",
    ) -> None:
        """Register an evaluator class. Raises ValueError if metric_id already exists."""
        instance = evaluator_class()
        m_id = instance.metric_id

        if m_id in self._entries:
            raise ValueError(f"Duplicate evaluator registration: metric_id '{m_id}' already registered.")

        entry = RegisteredMetricEntry(
            metric_id=m_id,
            name=instance.name,
            family=instance.family,
            description=instance.description,
            evaluator_version=instance.evaluator_version,
            deterministic=True,
            required_evidence=instance.required_evidence,
            applicability_rule=applicability_rule,
            evaluator_class=evaluator_class,
            evaluator_instance=instance,
        )
        self._entries[m_id] = entry
        logger.debug(f"Registered metric '{m_id}' ({instance.name}) under family '{instance.family}'.")

    def get(self, metric_id: str) -> Optional[RegisteredMetricEntry]:
        """Fetch registered entry by metric_id."""
        return self._entries.get(metric_id)

    def get_evaluator(self, metric_id: str) -> Optional[BaseEvaluator]:
        """Fetch evaluator instance by metric_id."""
        entry = self.get(metric_id)
        return entry.evaluator_instance if entry else None

    def list_metric_ids(self) -> List[str]:
        """Return list of all registered metric IDs."""
        return list(self._entries.keys())

    def list_entries(self) -> List[RegisteredMetricEntry]:
        """Return all registered metric entries."""
        return list(self._entries.values())

    def list_by_family(self, family: MetricFamily) -> List[RegisteredMetricEntry]:
        """Return all metric entries for a specific family."""
        return [e for e in self._entries.values() if e.family == family]

    def evaluate_all(self, ctx: EvaluationContext) -> List[MetricResult]:
        """
        Execute all registered evaluators deterministically against immutable EvaluationContext.
        Preserves deterministic ordering and records evaluator results.
        """
        results: List[MetricResult] = []
        for metric_id, entry in self._entries.items():
            try:
                res = entry.evaluator_instance.evaluate(ctx)
                results.append(res)
            except Exception as e:
                logger.error(f"Unexpected error executing evaluator '{metric_id}': {e}", exc_info=True)
                results.append(
                    MetricResult(
                        metric_id=metric_id,
                        metric_version="1.0.0",
                        status=EvaluationStatus.ERROR,
                        severity=entry.evaluator_instance.severity,
                        numeric_value=None,
                        text_value=None,
                        expected_value=None,
                        observed_value=None,
                        evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                        details={"explanation": f"Evaluator execution crashed: {str(e)}"},
                        evaluator_version=DEFAULT_EVALUATOR_VERSION,
                    )
                )
        return results

    def _register_default_evaluators(self) -> None:
        """Register all authoritative Phase 4B deterministic evaluators."""
        # 1. Understanding Evaluators (M-UND-01..04)
        self.register(RequestReceivedEvaluator, "Evaluates user request reception evidence.")
        self.register(NormalizationCompletedEvaluator, "Evaluates input normalization completion.")
        self.register(IntentInterpretationEvaluator, "Evaluates structured intent classification.")
        self.register(RequestCompletenessEvaluator, "Evaluates structured slot completeness when tracked.")

        # 2. Routing Evaluators (M-ROU-01..06)
        self.register(RoutingDecisionPresentEvaluator, "Evaluates presence of explicit routing decision.")
        self.register(SelectedAgentValidEvaluator, "Evaluates routed agent validity in agent registry.")
        self.register(AgentActivationConsistencyEvaluator, "Evaluates consistency between routing and activation.")
        self.register(HandoffConsistencyEvaluator, "Evaluates handoff created/accepted sequence validity.")
        self.register(ReturnToMayaConsistencyEvaluator, "Evaluates control return to coordinator when expected.")
        self.register(AgentStickinessEvaluator, "Evaluates specialist continuity across multi-turn exchanges.")

        # 3. Tool Evaluators (M-TOL-01..06)
        self.register(RequiredToolExecutedEvaluator, "Evaluates execution of required tools.")
        self.register(ToolExecutionSuccessEvaluator, "Evaluates success status across executed tools.")
        self.register(ToolResultAvailableEvaluator, "Evaluates presence of structured tool outputs.")
        self.register(ToolFailureEvaluator, "Detects explicit tool execution failures.")
        self.register(ToolFreshnessComplianceEvaluator, "Evaluates tool telemetry freshness bounds.")
        self.register(ToolCallCountEvaluator, "Counts deterministic tool executions.")

        # 4. Grounding Evaluators (M-GRD-01..05)
        self.register(RequiredEvidencePresentEvaluator, "Evaluates grounding evidence presence.")
        self.register(NumericGroundingConsistencyEvaluator, "Compares numeric claims to tool telemetry with precision awareness.")
        self.register(ToolResponseConsistencyEvaluator, "Evaluates absence of tool/response contradictions.")
        self.register(FreshnessEvidenceEvaluator, "Evaluates fresh evidence presence for live queries.")
        self.register(RuntimeGuardOutcomeEvaluator, "Evaluates recorded Runtime Guard outcome.")

        # 5. Identity Evaluators (M-IDN-01..03)
        self.register(ActiveAgentIdentityConsistencyEvaluator, "Evaluates persona self-identification consistency.")
        self.register(ExplicitIdentityContradictionEvaluator, "Detects explicit persona contradictions.")
        self.register(RoleContractEvidenceEvaluator, "Evaluates adherence to role boundary contracts.")

        # 6. Context Evaluators (M-CTX-01..05)
        self.register(SessionIdConsistencyEvaluator, "Verifies session_id uniformity across events.")
        self.register(TrajectoryIdConsistencyEvaluator, "Verifies trajectory_id uniformity across events.")
        self.register(HistoricalContextLabelingEvaluator, "Evaluates historical vs current context labeling.")
        self.register(CrossAgentContextIsolationEvaluator, "Verifies isolation boundaries between agents.")
        self.register(ContextRestorationEvaluator, "Evaluates context restoration fidelity.")

        # 7. Efficiency Evaluators (M-EFF-01..12)
        self.register(EndToEndLatencyEvaluator, "Measures total end-to-end trajectory latency.")
        self.register(STTLatencyEvaluator, "Measures STT stage latency.")
        self.register(RoutingLatencyEvaluator, "Measures routing stage latency.")
        self.register(ToolLatencyEvaluator, "Measures aggregate tool execution latency.")
        self.register(LLMLatencyEvaluator, "Measures LLM inference latency.")
        self.register(TTSLatencyEvaluator, "Measures TTS synthesis latency.")
        self.register(EfficiencyToolCallCountEvaluator, "Counts tool calls for efficiency profiling.")
        self.register(HandoffCountEvaluator, "Counts agent handoffs.")
        self.register(RetryCountEvaluator, "Counts operational retry attempts.")
        self.register(GuardRepairCountEvaluator, "Counts Runtime Guard response repairs.")
        self.register(GuardDegradedFlagEvaluator, "Flags Runtime Guard degradation.")
        self.register(FallbackUsedEvaluator, "Flags emergency fallback response usage.")


# Authoritative global singleton registry instance
global_evaluator_registry = EvaluatorRegistry()
