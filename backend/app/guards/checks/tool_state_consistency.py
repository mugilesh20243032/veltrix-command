"""
VELTRIX P1.8 — G-R02: Tool State Consistency Check
Detects direct contradictions between authoritative tool state (CUDA availability,
GPU hardware model) and statements in the candidate response.
"""

import re
from typing import Any, Dict, Optional

from backend.app.guards.context import GuardContext
from backend.app.schemas.p18_contracts import (
    GuardCheckId,
    GuardCheckResult,
    GuardRepairAction,
    GuardStatus,
    Severity,
)


def extract_tool_state(tool_outputs: Dict[str, Any]) -> Dict[str, Any]:
    """Extract authoritative binary/state flags from tool outputs."""
    state: Dict[str, Any] = {}

    for tool_name, data in tool_outputs.items():
        if not isinstance(data, dict):
            continue

        if "cuda_available" in data:
            state["cuda_available"] = bool(data["cuda_available"])

        v_status = data.get("vram_status") if isinstance(data.get("vram_status"), dict) else data
        if isinstance(v_status, dict) and "name" in v_status:
            state["gpu_name"] = str(v_status["name"])
        elif "gpu_name" in data:
            state["gpu_name"] = str(data["gpu_name"])

    return state


def check_tool_state_consistency(ctx: GuardContext) -> GuardCheckResult:
    """
    Evaluates G-R02.
    Detects contradictions on CUDA presence or GPU hardware model.
    """
    if not ctx.tool_outputs or not ctx.final_response_candidate:
        return GuardCheckResult(
            check_id=GuardCheckId.G_R02,
            status=GuardStatus.PASS,
            severity=Severity.INFO,
            details={"reason": "No tool outputs or candidate text to evaluate."},
        )

    state = extract_tool_state(ctx.tool_outputs)
    candidate = ctx.final_response_candidate
    candidate_lower = candidate.lower()

    # 1. CUDA Availability Contradiction Check
    if "cuda_available" in state:
        actual_cuda = state["cuda_available"]

        # Check for claims of CUDA unavailability
        claims_unavailable = bool(re.search(
            r'\b(?:cuda\s+is\s+(?:not\s+available|unavailable|not\s+supported|disabled)|no\s+cuda|does\s+not\s+have\s+(?:the\s+)?cuda)\b',
            candidate_lower
        ))

        # Check for claims of CUDA availability
        claims_available = bool(re.search(
            r'\b(?:cuda\s+is\s+(?:available|supported|enabled|active)|have\s+(?:the\s+)?cuda\s+availability)\b',
            candidate_lower
        ))

        if actual_cuda is True and claims_unavailable:
            return GuardCheckResult(
                check_id=GuardCheckId.G_R02,
                status=GuardStatus.REPAIR,
                severity=Severity.HIGH,
                evidence="Candidate response claims CUDA is unavailable, but authoritative hardware telemetry verifies CUDA is available (True).",
                action=GuardRepairAction.REGENERATE_GROUNDED_RESPONSE,
                details={"actual_cuda": True, "claimed_unavailable": True},
            )

        if actual_cuda is False and claims_available:
            return GuardCheckResult(
                check_id=GuardCheckId.G_R02,
                status=GuardStatus.REPAIR,
                severity=Severity.HIGH,
                evidence="Candidate response claims CUDA is available, but authoritative hardware telemetry verifies CUDA is unavailable (False).",
                action=GuardRepairAction.REGENERATE_GROUNDED_RESPONSE,
                details={"actual_cuda": False, "claimed_available": True},
            )

    # 2. GPU Hardware Model Contradiction Check
    if "gpu_name" in state:
        actual_gpu = state["gpu_name"]
        
        # If actual GPU is an RTX 3050, check if candidate claims a flagship/different generation
        if "3050" in actual_gpu:
            conflicting_models = ["rtx 4090", "rtx 4080", "rtx 3090", "a100", "h100", "gtx 1080"]
            for conflict in conflicting_models:
                if conflict in candidate_lower and "3050" not in candidate_lower:
                    return GuardCheckResult(
                        check_id=GuardCheckId.G_R02,
                        status=GuardStatus.REPAIR,
                        severity=Severity.HIGH,
                        evidence=f"Candidate response claims GPU model '{conflict.upper()}', but authoritative device reading is '{actual_gpu}'.",
                        action=GuardRepairAction.REGENERATE_GROUNDED_RESPONSE,
                        details={"actual_gpu": actual_gpu, "claimed_gpu": conflict},
                    )

    return GuardCheckResult(
        check_id=GuardCheckId.G_R02,
        status=GuardStatus.PASS,
        severity=Severity.INFO,
        details={"checked_state": list(state.keys())},
    )
