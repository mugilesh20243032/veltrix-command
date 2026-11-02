"""
VELTRIX P1.8 — Phase 3: Runtime Guard Test Suite
Validates all 6 deterministic checks, repair policy, fallbacks, failure safety,
event emission, latency benchmarking, and Byte hardware regression scenarios.
"""

import asyncio
from datetime import datetime, timedelta, timezone
import pytest
import time
from typing import Any, Dict, Optional

from backend.app.guards.context import GuardContext
from backend.app.guards.runtime_guard import RuntimeGuard
from backend.app.guards.checks.agent_identity import check_agent_identity
from backend.app.guards.checks.freshness import check_freshness
from backend.app.guards.checks.numeric_consistency import check_numeric_consistency
from backend.app.guards.checks.required_evidence import check_required_evidence
from backend.app.guards.checks.tool_response_contradiction import check_tool_response_contradiction
from backend.app.guards.checks.tool_state_consistency import check_tool_state_consistency
from backend.app.guards.repair.repair_policy import build_evidence_fallback
from backend.app.schemas.p18_contracts import (
    GuardCheckId,
    GuardRepairAction,
    GuardStatus,
    P18EventType,
    Severity,
)
from backend.app.sessions.manager import SessionManager


# ------------------------------------------------------------------------------
# 1. Clean grounded response passes all checks
# ------------------------------------------------------------------------------
def test_01_all_checks_pass_clean_grounded_response():
    ctx = GuardContext(
        trajectory_id="traj_1",
        session_id="sess_1",
        active_agent_key="byte",
        final_response_candidate="Your GPU is using 3.47 GB out of 4.0 GB of VRAM. CUDA is available on this system.",
        intent="CURRENT_GPU_VRAM",
        tool_outputs={
            "vram_quantization_analyzer": {
                "cuda_available": True,
                "vram_status": {
                    "name": "NVIDIA GeForce RTX 3050 Laptop GPU",
                    "used_gb": 3.47,
                    "total_gb": 4.0,
                    "gpu_utilization_pct": 0.0,
                },
            }
        },
        tool_timestamps={"vram_quantization_analyzer": datetime.now(timezone.utc)},
        required_tools=["vram_quantization_analyzer"],
        current_timestamp=datetime.now(timezone.utc),
    )
    guard = RuntimeGuard()
    res, dur = guard.evaluate_checks(ctx)
    assert res.status == GuardStatus.PASS
    assert all(c.status == GuardStatus.PASS for c in res.check_results)


# ------------------------------------------------------------------------------
# 2. G-R01 detects numeric mismatch
# ------------------------------------------------------------------------------
def test_02_gr01_detects_numeric_mismatch():
    ctx = GuardContext(
        trajectory_id="traj_2",
        session_id="sess_2",
        active_agent_key="byte",
        final_response_candidate="Your GPU is using 2.91 GB of VRAM.",
        tool_outputs={
            "vram_quantization_analyzer": {
                "vram_status": {"used_gb": 3.47, "total_gb": 4.0}
            }
        },
    )
    res = check_numeric_consistency(ctx)
    assert res.status == GuardStatus.REPAIR
    assert res.check_id == GuardCheckId.G_R01
    assert "2.91" in res.evidence
    assert res.action == GuardRepairAction.REGENERATE_GROUNDED_RESPONSE


# ------------------------------------------------------------------------------
# 3. G-R01 accepts harmless numeric formatting difference
# ------------------------------------------------------------------------------
def test_03_gr01_accepts_harmless_formatting():
    ctx = GuardContext(
        trajectory_id="traj_3",
        session_id="sess_3",
        active_agent_key="byte",
        # 3.50 GB vs 3.47 GB is within standard tolerance, or 3.470 GB
        final_response_candidate="Your GPU is using 3.470 GB of VRAM out of 4.00 GB.",
        tool_outputs={
            "vram_quantization_analyzer": {
                "vram_status": {"used_gb": 3.47, "total_gb": 4.0}
            }
        },
    )
    res = check_numeric_consistency(ctx)
    assert res.status == GuardStatus.PASS


# ------------------------------------------------------------------------------
# 4. G-R02 detects CUDA state contradiction
# ------------------------------------------------------------------------------
def test_04_gr02_detects_cuda_contradiction():
    ctx = GuardContext(
        trajectory_id="traj_4",
        session_id="sess_4",
        active_agent_key="byte",
        final_response_candidate="CUDA is unavailable on your system.",
        tool_outputs={"vram_quantization_analyzer": {"cuda_available": True}},
    )
    res = check_tool_state_consistency(ctx)
    assert res.status == GuardStatus.REPAIR
    assert res.check_id == GuardCheckId.G_R02
    assert "CUDA is available (True)" in res.evidence


# ------------------------------------------------------------------------------
# 5. G-R02 detects GPU identity contradiction
# ------------------------------------------------------------------------------
def test_05_gr02_detects_gpu_identity_contradiction():
    ctx = GuardContext(
        trajectory_id="traj_5",
        session_id="sess_5",
        active_agent_key="byte",
        final_response_candidate="Your device is powered by an RTX 4090 GPU.",
        tool_outputs={
            "vram_quantization_analyzer": {
                "vram_status": {"name": "NVIDIA GeForce RTX 3050 Laptop GPU"}
            }
        },
    )
    res = check_tool_state_consistency(ctx)
    assert res.status == GuardStatus.REPAIR
    assert res.check_id == GuardCheckId.G_R02
    assert "RTX 4090" in res.evidence


# ------------------------------------------------------------------------------
# 6. G-R03 requires fresh telemetry for current-state intent
# ------------------------------------------------------------------------------
def test_06_gr03_requires_fresh_telemetry_for_live_intent():
    stale_time = datetime.now(timezone.utc) - timedelta(seconds=120)
    ctx = GuardContext(
        trajectory_id="traj_6",
        session_id="sess_6",
        active_agent_key="byte",
        final_response_candidate="Your GPU is using 3.47 GB right now.",
        intent="CURRENT_GPU_VRAM",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": 3.47}}},
        tool_timestamps={"vram_quantization_analyzer": stale_time},
        freshness_threshold_seconds=60.0,
        current_timestamp=datetime.now(timezone.utc),
    )
    res = check_freshness(ctx)
    assert res.status == GuardStatus.REPAIR
    assert res.check_id == GuardCheckId.G_R03
    assert res.action == GuardRepairAction.REFRESH_TOOL_DATA


# ------------------------------------------------------------------------------
# 7. G-R03 does not enforce freshness where not required
# ------------------------------------------------------------------------------
def test_07_gr03_does_not_enforce_freshness_when_not_required():
    stale_time = datetime.now(timezone.utc) - timedelta(seconds=300)
    ctx = GuardContext(
        trajectory_id="traj_7",
        session_id="sess_7",
        active_agent_key="byte",
        final_response_candidate="Earlier we saw your GPU was at 3.47 GB.",
        intent="HISTORICAL_RECALL",
        raw_input="What did you find earlier?",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": 3.47}}},
        tool_timestamps={"vram_quantization_analyzer": stale_time},
        current_timestamp=datetime.now(timezone.utc),
    )
    res = check_freshness(ctx)
    assert res.status == GuardStatus.PASS


# ------------------------------------------------------------------------------
# 8. G-R04 detects agent identity violation
# ------------------------------------------------------------------------------
def test_08_gr04_detects_agent_identity_violation():
    ctx = GuardContext(
        trajectory_id="traj_8",
        session_id="sess_8",
        active_agent_key="byte",
        final_response_candidate="I'm Maya, your central AI companion.",
    )
    res = check_agent_identity(ctx)
    assert res.status == GuardStatus.REPAIR
    assert res.check_id == GuardCheckId.G_R04
    assert res.action == GuardRepairAction.REGENERATE_WITH_IDENTITY


# ------------------------------------------------------------------------------
# 9. G-R05 detects missing required evidence
# ------------------------------------------------------------------------------
def test_09_gr05_detects_missing_required_evidence():
    ctx = GuardContext(
        trajectory_id="traj_9",
        session_id="sess_9",
        active_agent_key="byte",
        final_response_candidate="Your GPU is using 3.47 GB.",
        intent="CURRENT_GPU_VRAM",
        tool_outputs={},  # No tool execution occurred
    )
    res = check_required_evidence(ctx)
    assert res.status == GuardStatus.REPAIR
    assert res.check_id == GuardCheckId.G_R05
    assert res.action == GuardRepairAction.EXECUTE_REQUIRED_TOOL


# ------------------------------------------------------------------------------
# 10. G-R06 detects explicit tool/response contradiction
# ------------------------------------------------------------------------------
def test_10_gr06_detects_tool_response_contradiction():
    ctx = GuardContext(
        trajectory_id="traj_10",
        session_id="sess_10",
        active_agent_key="byte",
        final_response_candidate="Your GPU is currently under heavy compute load.",
        tool_outputs={
            "vram_quantization_analyzer": {
                "vram_status": {"gpu_utilization_pct": 0.0}
            }
        },
    )
    res = check_tool_response_contradiction(ctx)
    assert res.status == GuardStatus.REPAIR
    assert res.check_id == GuardCheckId.G_R06
    assert "0.0%" in res.evidence


# ------------------------------------------------------------------------------
# 11. Applicable checks return correct statuses
# ------------------------------------------------------------------------------
def test_11_independent_check_execution_and_collection():
    ctx = GuardContext(
        trajectory_id="traj_11",
        session_id="sess_11",
        active_agent_key="byte",
        # Fails numeric check AND agent identity check
        final_response_candidate="I am Maya. Your GPU is using 2.91 GB of VRAM.",
        tool_outputs={
            "vram_quantization_analyzer": {
                "vram_status": {"used_gb": 3.47, "total_gb": 4.0}
            }
        },
    )
    guard = RuntimeGuard()
    result, _ = guard.evaluate_checks(ctx)
    assert result.status == GuardStatus.REPAIR
    failed_checks = [c.check_id for c in result.check_results if c.status == GuardStatus.REPAIR]
    assert GuardCheckId.G_R01 in failed_checks
    assert GuardCheckId.G_R04 in failed_checks


# ------------------------------------------------------------------------------
# 12. Aggregate PASS works
# ------------------------------------------------------------------------------
def test_12_aggregate_pass():
    ctx = GuardContext(
        trajectory_id="traj_12",
        session_id="sess_12",
        active_agent_key="byte",
        final_response_candidate="VRAM is at 3.47 GB. All good.",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": 3.47}}},
    )
    guard = RuntimeGuard()
    res, _ = guard.evaluate_checks(ctx)
    assert res.status == GuardStatus.PASS


# ------------------------------------------------------------------------------
# 13. Aggregate REPAIR works
# ------------------------------------------------------------------------------
def test_13_aggregate_repair():
    ctx = GuardContext(
        trajectory_id="traj_13",
        session_id="sess_13",
        active_agent_key="byte",
        final_response_candidate="Using 1.1 GB.",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": 3.47}}},
    )
    guard = RuntimeGuard()
    res, _ = guard.evaluate_checks(ctx)
    assert res.status == GuardStatus.REPAIR
    assert res.recommended_action == GuardRepairAction.REGENERATE_GROUNDED_RESPONSE


# ------------------------------------------------------------------------------
# 14. Aggregate FALLBACK works
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_14_aggregate_fallback_when_repair_exhausted():
    ctx = GuardContext(
        trajectory_id="traj_14",
        session_id="sess_14",
        active_agent_key="byte",
        final_response_candidate="Using 1.1 GB.",
        tool_outputs={
            "vram_quantization_analyzer": {
                "cuda_available": True,
                "vram_status": {"used_gb": 3.47, "total_gb": 4.0, "utilization_pct": 86.8},
            }
        },
    )
    guard = RuntimeGuard()

    # Repair returns another invalid response
    async def bad_repair(action, g_ctx):
        return "Still using 1.1 GB."

    resp, res = await guard.guard_response(ctx, repair_callback=bad_repair)
    assert res.status == GuardStatus.FALLBACK
    assert "3.47 GB out of 4.0 GB" in resp


# ------------------------------------------------------------------------------
# 15. Aggregate BLOCK works when no fallback possible
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_15_aggregate_block_when_no_evidence_available():
    ctx = GuardContext(
        trajectory_id="traj_15",
        session_id="sess_15",
        active_agent_key="byte",
        final_response_candidate="I am Maya and your GPU is broken.",
        tool_outputs={},  # Empty tools -> no evidence fallback possible
    )
    guard = RuntimeGuard()

    async def failing_repair(action, g_ctx):
        return "I am still Maya."

    resp, res = await guard.guard_response(ctx, repair_callback=failing_repair)
    assert res.status == GuardStatus.BLOCK
    assert "unable to verify" in resp.lower()


# ------------------------------------------------------------------------------
# 16. Repair cycle executes at most once
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_16_repair_cycle_executes_at_most_once():
    call_count = 0

    async def counting_repair(action, g_ctx):
        nonlocal call_count
        call_count += 1
        return "Still wrong 1.1 GB."

    ctx = GuardContext(
        trajectory_id="traj_16",
        session_id="sess_16",
        active_agent_key="byte",
        final_response_candidate="Using 1.1 GB.",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": 3.47, "total_gb": 4.0}}},
    )
    guard = RuntimeGuard()
    await guard.guard_response(ctx, repair_callback=counting_repair)
    assert call_count == 1
    assert ctx.repair_count == 1


# ------------------------------------------------------------------------------
# 17. Successful repair reaches PASS
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_17_successful_repair_reaches_pass():
    async def good_repair(action, g_ctx):
        return "Your GPU is using 3.47 GB out of 4.0 GB of VRAM."

    ctx = GuardContext(
        trajectory_id="traj_17",
        session_id="sess_17",
        active_agent_key="byte",
        final_response_candidate="Using 2.91 GB.",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": 3.47, "total_gb": 4.0}}},
    )
    guard = RuntimeGuard()
    resp, res = await guard.guard_response(ctx, repair_callback=good_repair)
    assert res.status == GuardStatus.PASS
    assert "3.47 GB" in resp


# ------------------------------------------------------------------------------
# 18. Failed repair reaches FALLBACK / BLOCK
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_18_failed_repair_reaches_fallback_or_block():
    async def bad_repair(action, g_ctx):
        return "Still invalid 0.5 GB."

    ctx = GuardContext(
        trajectory_id="traj_18",
        session_id="sess_18",
        active_agent_key="byte",
        final_response_candidate="Using 2.91 GB.",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": 3.47, "total_gb": 4.0}}},
    )
    guard = RuntimeGuard()
    resp, res = await guard.guard_response(ctx, repair_callback=bad_repair)
    assert res.status in (GuardStatus.FALLBACK, GuardStatus.BLOCK)


# ------------------------------------------------------------------------------
# 19. Deterministic evidence-only fallback works
# ------------------------------------------------------------------------------
def test_19_deterministic_evidence_fallback():
    ctx = GuardContext(
        trajectory_id="traj_19",
        session_id="sess_19",
        active_agent_key="byte",
        final_response_candidate="Invalid claim.",
        tool_outputs={
            "vram_quantization_analyzer": {
                "cuda_available": True,
                "vram_status": {
                    "used_gb": 3.47,
                    "total_gb": 4.0,
                    "utilization_pct": 86.8,
                },
            }
        },
    )
    fallback = build_evidence_fallback(ctx)
    assert fallback is not None
    assert "3.47 GB out of 4.0 GB" in fallback
    assert "CUDA is available" in fallback


# ------------------------------------------------------------------------------
# 20. Unknown/unverifiable conditions do not become false FAIL
# ------------------------------------------------------------------------------
def test_20_unverifiable_conditions_pass():
    ctx = GuardContext(
        trajectory_id="traj_20",
        session_id="sess_20",
        active_agent_key="byte",
        final_response_candidate="Quantum computing utilizes qubits for superposition.",
        tool_outputs={},
    )
    guard = RuntimeGuard()
    res, _ = guard.evaluate_checks(ctx)
    assert res.status == GuardStatus.PASS


# ------------------------------------------------------------------------------
# 21. Guard failure does not crash the request path
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_21_guard_internal_failure_does_not_crash_request():
    class CrashingGuard(RuntimeGuard):
        def evaluate_checks(self, ctx):
            raise RuntimeError("Database connection suddenly dropped!")

    ctx = GuardContext(
        trajectory_id="traj_21",
        session_id="sess_21",
        active_agent_key="byte",
        final_response_candidate="Candidate response string.",
    )
    guard = CrashingGuard()
    resp, res = await guard.guard_response(ctx)
    assert resp == "Candidate response string."
    assert res.status == GuardStatus.INTERNAL_FAILURE
    assert res.details.get("guard_degraded") is True


# ------------------------------------------------------------------------------
# 22. Guard emits expected P1.8 events
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_22_guard_emits_expected_events():
    session_mgr = SessionManager()
    guard = RuntimeGuard(session_manager=session_mgr)

    async def successful_repair(action, g_ctx):
        return "Repaired grounded response: 3.47 GB."

    ctx = GuardContext(
        trajectory_id="sess_22_t1",
        session_id="sess_22",
        active_agent_key="byte",
        final_response_candidate="Contradiction 1.1 GB.",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": 3.47}}},
        metadata={"turn_id": 1},
    )

    await guard.guard_response(ctx, repair_callback=successful_repair)

    events = session_mgr.get_trajectory_events("sess_22")
    event_types = [e.event_type for e in events]

    assert P18EventType.GUARD_STARTED.value in event_types
    assert P18EventType.REPAIR_STARTED.value in event_types
    assert P18EventType.REPAIR_COMPLETED.value in event_types
    assert P18EventType.GUARD_COMPLETED.value in event_types


# ------------------------------------------------------------------------------
# 23. Concurrent requests remain isolated
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_23_concurrent_requests_isolation():
    guard = RuntimeGuard()

    async def run_one(idx: int):
        val = 3.47 if idx % 2 == 0 else 1.25
        ctx = GuardContext(
            trajectory_id=f"traj_iso_{idx}",
            session_id=f"sess_iso_{idx}",
            active_agent_key="byte",
            final_response_candidate=f"Using {val} GB.",
            tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": val}}},
        )
        resp, res = await guard.guard_response(ctx)
        return res.status

    tasks = [run_one(i) for i in range(20)]
    results = await asyncio.gather(*tasks)
    assert all(st == GuardStatus.PASS for st in results)


# ------------------------------------------------------------------------------
# 24. Latency benchmark executes and achieves design target
# ------------------------------------------------------------------------------
def test_24_guard_latency_benchmark():
    guard = RuntimeGuard()
    ctx = GuardContext(
        trajectory_id="traj_bench",
        session_id="sess_bench",
        active_agent_key="byte",
        final_response_candidate="Your GPU is using 3.47 GB out of 4.0 GB of VRAM. CUDA is available.",
        tool_outputs={
            "vram_quantization_analyzer": {
                "cuda_available": True,
                "vram_status": {
                    "name": "RTX 3050",
                    "used_gb": 3.47,
                    "total_gb": 4.0,
                    "gpu_utilization_pct": 0.0,
                },
            }
        },
        tool_timestamps={"vram_quantization_analyzer": datetime.now(timezone.utc)},
        required_tools=["vram_quantization_analyzer"],
        current_timestamp=datetime.now(timezone.utc),
    )

    latencies_ms = []
    # Execute 60 controlled runs
    for _ in range(60):
        _, dur = guard.evaluate_checks(ctx)
        latencies_ms.append(dur)

    latencies_ms.sort()
    avg = sum(latencies_ms) / len(latencies_ms)
    p50 = latencies_ms[int(len(latencies_ms) * 0.50)]
    p95 = latencies_ms[int(len(latencies_ms) * 0.95)]
    p99 = latencies_ms[int(len(latencies_ms) * 0.99)]

    print(f"\n[BENCHMARK RESULT] Pure Guard: avg={avg:.3f}ms, p50={p50:.3f}ms, p95={p95:.3f}ms, p99={p99:.3f}ms")
    # Assert deterministic guard runs well under the 20ms design target
    assert p95 < 20.0


# ------------------------------------------------------------------------------
# 25. No secrets appear in guard logs
# ------------------------------------------------------------------------------
def test_25_no_secrets_in_guard():
    ctx = GuardContext(
        trajectory_id="traj_secret",
        session_id="sess_secret",
        active_agent_key="byte",
        final_response_candidate="Your GPU is using 3.47 GB.",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": 3.47}}},
        metadata={"api_key": "sk-secret-token-12345"},
    )
    guard = RuntimeGuard()
    res, _ = guard.evaluate_checks(ctx)
    res_str = str(res.model_dump())
    assert "sk-secret-token-12345" not in res_str


# ------------------------------------------------------------------------------
# BYTE REGRESSION SCENARIOS (A - E)
# ------------------------------------------------------------------------------
def test_byte_scenario_a():
    """Scenario A: Fresh telemetry 3.47 GB, candidate 3.47 GB -> PASS"""
    ctx = GuardContext(
        trajectory_id="byte_a",
        session_id="sess_a",
        active_agent_key="byte",
        final_response_candidate="Your GPU is using 3.47 GB of VRAM.",
        intent="CURRENT_GPU_VRAM",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": 3.47}}},
        tool_timestamps={"vram_quantization_analyzer": datetime.now(timezone.utc)},
        current_timestamp=datetime.now(timezone.utc),
    )
    res, _ = RuntimeGuard().evaluate_checks(ctx)
    assert res.status == GuardStatus.PASS


def test_byte_scenario_b():
    """Scenario B: Fresh telemetry 3.47 GB, candidate 2.91 GB -> REPAIR"""
    ctx = GuardContext(
        trajectory_id="byte_b",
        session_id="sess_b",
        active_agent_key="byte",
        final_response_candidate="Your GPU is using 2.91 GB of VRAM.",
        intent="CURRENT_GPU_VRAM",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": 3.47}}},
        tool_timestamps={"vram_quantization_analyzer": datetime.now(timezone.utc)},
        current_timestamp=datetime.now(timezone.utc),
    )
    res, _ = RuntimeGuard().evaluate_checks(ctx)
    assert res.status == GuardStatus.REPAIR


def test_byte_scenario_c():
    """Scenario C: CUDA true, candidate claims CUDA unavailable -> REPAIR"""
    ctx = GuardContext(
        trajectory_id="byte_c",
        session_id="sess_c",
        active_agent_key="byte",
        final_response_candidate="CUDA is unavailable on your system.",
        tool_outputs={"vram_quantization_analyzer": {"cuda_available": True}},
    )
    res, _ = RuntimeGuard().evaluate_checks(ctx)
    assert res.status == GuardStatus.REPAIR


def test_byte_scenario_d():
    """Scenario D: Current agent Byte, candidate claims Maya -> REPAIR"""
    ctx = GuardContext(
        trajectory_id="byte_d",
        session_id="sess_d",
        active_agent_key="byte",
        final_response_candidate="I'm Maya, your central AI companion.",
    )
    res, _ = RuntimeGuard().evaluate_checks(ctx)
    assert res.status == GuardStatus.REPAIR


def test_byte_scenario_e():
    """Scenario E: Current-state GPU request with no fresh telemetry -> REPAIR / REFRESH_TOOL_DATA"""
    ctx = GuardContext(
        trajectory_id="byte_e",
        session_id="sess_e",
        active_agent_key="byte",
        final_response_candidate="Your GPU is using 3.47 GB.",
        intent="CURRENT_GPU_VRAM",
        tool_outputs={},
        tool_timestamps={},
    )
    res, _ = RuntimeGuard().evaluate_checks(ctx)
    assert res.status == GuardStatus.REPAIR
    assert res.recommended_action in (
        GuardRepairAction.REFRESH_TOOL_DATA,
        GuardRepairAction.EXECUTE_REQUIRED_TOOL,
    )
