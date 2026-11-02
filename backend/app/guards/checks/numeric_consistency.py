"""
VELTRIX P1.8 — G-R01: Numeric Consistency Check
Detects high-confidence mismatches between authoritative structured tool values
and numeric claims in the candidate response.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from backend.app.guards.context import GuardContext
from backend.app.schemas.p18_contracts import (
    GuardCheckId,
    GuardCheckResult,
    GuardRepairAction,
    GuardStatus,
    Severity,
)


def extract_vram_metrics(tool_outputs: Dict[str, Any]) -> Dict[str, float]:
    """Extract authoritative VRAM numeric metrics from tool outputs."""
    metrics: Dict[str, float] = {}

    for tool_name, data in tool_outputs.items():
        if not isinstance(data, dict):
            continue

        # Look in vram_status dict or top level
        v_status = data.get("vram_status") if isinstance(data.get("vram_status"), dict) else data

        if "used_gb" in v_status:
            metrics["used_gb"] = float(v_status["used_gb"])
        elif "vram_used_gb" in v_status:
            metrics["used_gb"] = float(v_status["vram_used_gb"])
        elif "vram_used_mb" in v_status:
            metrics["used_gb"] = round(float(v_status["vram_used_mb"]) / 1024.0, 2)

        if "total_gb" in v_status:
            metrics["total_gb"] = float(v_status["total_gb"])
        elif "vram_total_gb" in v_status:
            metrics["total_gb"] = float(v_status["vram_total_gb"])
        elif "vram_total_mb" in v_status:
            metrics["total_gb"] = round(float(v_status["vram_total_mb"]) / 1024.0, 2)

        if "free_gb" in v_status:
            metrics["free_gb"] = float(v_status["free_gb"])

        if "utilization_pct" in v_status:
            metrics["utilization_pct"] = float(v_status["utilization_pct"])
        elif "gpu_utilization_pct" in v_status:
            metrics["utilization_pct"] = float(v_status["gpu_utilization_pct"])

    return metrics


def is_numeric_match(claimed_str: str, actual_val: float) -> bool:
    """
    Precision-aware numeric comparison:
    1. Exact numeric equivalence (e.g. 3.47 == 3.47, 3.470 == 3.47).
    2. Precision-aware rounding boundary check:
       - If claimed has N decimal places (e.g., '3.5' -> 1 dec),
         check if round(actual_val, N) == claimed_val.
         Example: actual=3.47, claimed='3.5' -> round(3.47, 1) is 3.5 -> MATCH.
       - But if claimed is '3.42' (2 dec), round(3.47, 2) is 3.47 != 3.42 -> MISMATCH!
       - If claimed has 0 decimal places (e.g. '3'), check round(actual_val, 0) == claimed_val.
    3. Formatting equivalence: trailing zeros or standard string formatting.
    """
    try:
        claimed_val = float(claimed_str)
    except ValueError:
        return False

    # Exact float match within micro-epsilon
    if abs(claimed_val - actual_val) < 1e-6:
        return True

    # Determine precision of the claimed number string
    if "." in claimed_str:
        num_decimals = len(claimed_str.split(".")[1])
    else:
        num_decimals = 0

    # If the user or agent rounded to num_decimals, does actual round to claimed?
    rounded_actual = round(actual_val, num_decimals)
    if abs(claimed_val - rounded_actual) < 1e-6:
        return True

    # Half-unit rounding boundary tolerance based on displayed precision
    half_unit_tolerance = (0.5 * (10 ** -num_decimals)) + 1e-9
    if abs(claimed_val - actual_val) <= half_unit_tolerance:
        return True

    return False


def check_numeric_consistency(ctx: GuardContext) -> GuardCheckResult:
    """
    Evaluates G-R01.
    Compares extracted numeric claims from candidate response against authoritative tool metrics
    using precision-aware, deterministic validation.
    """
    if not ctx.tool_outputs or not ctx.final_response_candidate:
        return GuardCheckResult(
            check_id=GuardCheckId.G_R01,
            status=GuardStatus.PASS,
            severity=Severity.INFO,
            details={"reason": "No tool outputs or candidate text to compare."},
        )

    metrics = extract_vram_metrics(ctx.tool_outputs)
    if not metrics:
        return GuardCheckResult(
            check_id=GuardCheckId.G_R01,
            status=GuardStatus.PASS,
            severity=Severity.INFO,
            details={"reason": "No authoritative numeric metrics found in tool outputs."},
        )

    candidate = ctx.final_response_candidate

    # 1. Check VRAM usage claims (e.g., "using 2.91 GB", "2.91 GB of VRAM", "3.47 GB / 4.0 GB")
    vram_matches = re.findall(r'(\d+(?:\.\d+)?)\s*(?:GB|gigabytes)', candidate, flags=re.IGNORECASE)
    
    if vram_matches and "used_gb" in metrics:
        actual_used = metrics["used_gb"]
        actual_total = metrics.get("total_gb")
        actual_free = metrics.get("free_gb")

        for match_str in vram_matches:
            is_matching_used = is_numeric_match(match_str, actual_used)
            is_matching_total = actual_total is not None and is_numeric_match(match_str, actual_total)
            is_matching_free = actual_free is not None and is_numeric_match(match_str, actual_free)

            if not is_matching_used and not is_matching_total and not is_matching_free:
                claimed_val = float(match_str)
                diff = abs(claimed_val - actual_used)
                return GuardCheckResult(
                    check_id=GuardCheckId.G_R01,
                    status=GuardStatus.REPAIR,
                    severity=Severity.HIGH,
                    evidence=f"Claimed VRAM value {claimed_val} GB contradicts authoritative tool reading of {actual_used} GB.",
                    action=GuardRepairAction.REGENERATE_GROUNDED_RESPONSE,
                    details={
                        "claimed_value": claimed_val,
                        "claimed_str": match_str,
                        "actual_used_gb": actual_used,
                        "actual_total_gb": actual_total,
                        "difference": diff,
                    },
                )

    return GuardCheckResult(
        check_id=GuardCheckId.G_R01,
        status=GuardStatus.PASS,
        severity=Severity.INFO,
        details={"checked_metrics": list(metrics.keys())},
    )
