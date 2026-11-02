"""
VELTRIX P1.8 — G-R06: Tool / Response Contradiction Check
Detects explicit semantic/field-level contradictions between known structured tool fields
and claims made in the candidate response.
"""

import re
from typing import Any, Dict
from backend.app.guards.context import GuardContext
from backend.app.schemas.p18_contracts import (
    GuardCheckId,
    GuardCheckResult,
    GuardRepairAction,
    GuardStatus,
    Severity,
)


def check_tool_response_contradiction(ctx: GuardContext) -> GuardCheckResult:
    """
    Evaluates G-R06.
    Detects deterministic contradictions between tool metrics and qualitative narrative claims.
    """
    if not ctx.tool_outputs or not ctx.final_response_candidate:
        return GuardCheckResult(
            check_id=GuardCheckId.G_R06,
            status=GuardStatus.PASS,
            severity=Severity.INFO,
            details={"reason": "No tool outputs or candidate text to evaluate."},
        )

    candidate_lower = ctx.final_response_candidate.lower()

    # 1. GPU Compute Utilization vs Heavy Load Narrative
    # If utilization is low (e.g. 0% - 10%), but response claims "heavy load", "fully pegged", "under heavy compute load"
    util_pct = None
    for tool_name, data in ctx.tool_outputs.items():
        if isinstance(data, dict):
            v_status = data.get("vram_status") if isinstance(data.get("vram_status"), dict) else data
            if "gpu_utilization_pct" in v_status:
                util_pct = float(v_status["gpu_utilization_pct"])
            elif "utilization_pct" in v_status:
                util_pct = float(v_status["utilization_pct"])

    if util_pct is not None and util_pct <= 10.0:
        heavy_load_claims = [
            "heavy compute load", "heavily utilized", "running at maximum capacity",
            "under heavy load", "fully pegged", "maximum load"
        ]
        if any(claim in candidate_lower for claim in heavy_load_claims):
            return GuardCheckResult(
                check_id=GuardCheckId.G_R06,
                status=GuardStatus.REPAIR,
                severity=Severity.HIGH,
                evidence=f"Authoritative GPU compute utilization is only {util_pct:.1f}%, but response claims GPU is under heavy load.",
                action=GuardRepairAction.REGENERATE_GROUNDED_RESPONSE,
                details={"actual_utilization_pct": util_pct, "contradiction": "heavy_load_claimed"},
            )

    # 2. Tool Error vs Success Narrative
    # If any tool failed with an error, but response claims complete success
    has_failed_tool = False
    error_msg = ""
    for tool_name, data in ctx.tool_outputs.items():
        if isinstance(data, dict) and data.get("status") in ["failed", "error"]:
            has_failed_tool = True
            error_msg = data.get("error", "tool failed")

    if has_failed_tool:
        success_claims = [
            "everything succeeded smoothly", "completed without any errors",
            "no issues detected", "all diagnostic tools passed"
        ]
        if any(sc in candidate_lower for sc in success_claims):
            return GuardCheckResult(
                check_id=GuardCheckId.G_R06,
                status=GuardStatus.REPAIR,
                severity=Severity.HIGH,
                evidence=f"A tool returned failure ('{error_msg}'), but response claims everything succeeded without errors.",
                action=GuardRepairAction.REGENERATE_GROUNDED_RESPONSE,
                details={"tool_error": error_msg},
            )

    return GuardCheckResult(
        check_id=GuardCheckId.G_R06,
        status=GuardStatus.PASS,
        severity=Severity.INFO,
        details={"contradictions_found": False},
    )
