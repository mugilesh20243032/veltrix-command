"""
VELTRIX P1.8 — G-R05: Required Evidence Check
Detects cases where an interpreted intent explicitly requires authoritative
evidence, but no corresponding tool execution or evidence exists.
"""

from typing import Dict, List, Set
from backend.app.guards.context import GuardContext
from backend.app.schemas.p18_contracts import (
    GuardCheckId,
    GuardCheckResult,
    GuardRepairAction,
    GuardStatus,
    Severity,
)

INTENTS_REQUIRING_TOOL_EVIDENCE: Dict[str, List[str]] = {
    "CURRENT_GPU_VRAM": ["vram_quantization_analyzer"],
    "VRAM_USAGE": ["vram_quantization_analyzer"],
    "GPU_STATUS": ["vram_quantization_analyzer"],
}


def check_required_evidence(ctx: GuardContext) -> GuardCheckResult:
    """
    Evaluates G-R05.
    Verifies that required tools have executed when demanded by explicit intent contracts.
    """
    # 1. Check explicit required_tools in context
    if ctx.required_tools:
        missing_explicit = [t for t in ctx.required_tools if t not in (ctx.tool_outputs or {})]
        if missing_explicit:
            return GuardCheckResult(
                check_id=GuardCheckId.G_R05,
                status=GuardStatus.REPAIR,
                severity=Severity.HIGH,
                evidence=f"Required diagnostic tool(s) {missing_explicit} were not executed in context.",
                action=GuardRepairAction.EXECUTE_REQUIRED_TOOL,
                details={"missing_tools": missing_explicit},
            )

    # 2. Check intent-based requirements
    intent_key = (ctx.intent or "").upper()
    if intent_key in INTENTS_REQUIRING_TOOL_EVIDENCE:
        expected = INTENTS_REQUIRING_TOOL_EVIDENCE[intent_key]
        has_any = any(t in (ctx.tool_outputs or {}) for t in expected)
        if not has_any:
            return GuardCheckResult(
                check_id=GuardCheckId.G_R05,
                status=GuardStatus.REPAIR,
                severity=Severity.HIGH,
                evidence=f"Intent '{intent_key}' requires authoritative evidence from {expected}, but none was provided.",
                action=GuardRepairAction.EXECUTE_REQUIRED_TOOL,
                details={"intent": intent_key, "expected_tools": expected},
            )

    return GuardCheckResult(
        check_id=GuardCheckId.G_R05,
        status=GuardStatus.PASS,
        severity=Severity.INFO,
        details={"evidence_sufficient": True},
    )
