"""
VELTRIX P1.8 — Phase 3H: Runtime Guard Hardening & Integration Verification Test Suite

Validates:
1. Precision-aware numeric consistency (exact match, formatting-equivalent,
   legitimate rounding boundary, rejection of small 0.03-0.06 GB mismatches).
2. Guard internal failure policy:
   - Does not crash user-facing runtime
   - Emits guard.failed
   - Structured logging / degraded tracking
   - Explicit GuardStatus.INTERNAL_FAILURE / UNAVAILABLE
   - Observable in trajectory metadata
3. True end-to-end integration tests through AgentRuntime:
   - Scenario A: Clean candidate -> Guard PASS -> single delivery
   - Scenario B: Numeric contradiction -> Candidate 1 rejected -> Repair -> Second pass -> Only repaired delivered
   - Scenario C: Identity contradiction -> Candidate 1 rejected -> Repair -> Only repaired delivered
   - Scenario D: Freshness violation -> Refresh tool data -> Fresh evidence used -> Delivery
   - Scenario E: Guard internal failure -> Safe fail-open with explicit degraded state
   - Scenario F: Verification that invalid candidate is NEVER sent to delivery path
"""

import asyncio
from datetime import datetime, timedelta, timezone
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from backend.app.guards.context import GuardContext
from backend.app.guards.runtime_guard import RuntimeGuard, global_runtime_guard
from backend.app.guards.checks.numeric_consistency import check_numeric_consistency, is_numeric_match
from backend.app.schemas.p18_contracts import (
    GuardCheckId,
    GuardRepairAction,
    GuardStatus,
    P18EventType,
    Severity,
)
from backend.app.agents.runtime import AgentRuntime
from backend.app.sessions.manager import global_session_manager


# ==============================================================================
# 1. HARDEN NUMERIC CONSISTENCY (G-R01)
# ==============================================================================

def test_gr01_exact_match():
    """Exact float match within micro-epsilon."""
    actual_used = 3.47
    ctx = GuardContext(
        trajectory_id="traj_num_1",
        session_id="sess_num_1",
        active_agent_key="byte",
        final_response_candidate="Your GPU is using 3.47 GB of VRAM.",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": actual_used, "total_gb": 4.0}}},
    )
    res = check_numeric_consistency(ctx)
    assert res.status == GuardStatus.PASS
    assert is_numeric_match("3.47", actual_used) is True


def test_gr01_formatting_equivalent():
    """Preserves harmless formatting differences (trailing zeros, precision representation)."""
    actual_used = 3.47
    actual_total = 4.0
    ctx = GuardContext(
        trajectory_id="traj_num_2",
        session_id="sess_num_2",
        active_agent_key="byte",
        final_response_candidate="Your GPU is using 3.470 GB out of 4.00 GB of VRAM.",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": actual_used, "total_gb": actual_total}}},
    )
    res = check_numeric_consistency(ctx)
    assert res.status == GuardStatus.PASS
    assert is_numeric_match("3.470", actual_used) is True
    assert is_numeric_match("4.00", actual_total) is True


def test_gr01_legitimate_rounding_boundary():
    """Accommodates legitimate rounding to displayed precision (e.g. 3.47 GB rounded to 1 decimal is 3.5 GB)."""
    actual_used = 3.47
    # 3.47 rounded to 1 decimal place is 3.5
    assert is_numeric_match("3.5", actual_used) is True

    ctx = GuardContext(
        trajectory_id="traj_num_3",
        session_id="sess_num_3",
        active_agent_key="byte",
        final_response_candidate="Your GPU is currently using about 3.5 GB of VRAM.",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": actual_used, "total_gb": 4.0}}},
    )
    res = check_numeric_consistency(ctx)
    assert res.status == GuardStatus.PASS

    # Conversely, 3.42 rounded to 1 decimal place is 3.4
    assert is_numeric_match("3.4", 3.42) is True


def test_gr01_meaningful_small_mismatches_rejected():
    """
    CRITICAL: Does NOT allow a meaningful 0.03-0.06 GB mismatch simply because of broad tolerance.
    When a number specifies 2 decimal places, differences > 0.005 GB are rejected.
    """
    actual_used = 3.47

    # 3.42 GB differs by 0.05 GB (was previously masked by 0.06 GB fixed tolerance)
    assert is_numeric_match("3.42", actual_used) is False

    # 3.51 GB differs by 0.04 GB (was previously masked by 0.06 GB fixed tolerance)
    assert is_numeric_match("3.51", actual_used) is False

    # 3.44 GB differs by 0.03 GB (was previously masked by 0.06 GB fixed tolerance)
    assert is_numeric_match("3.44", actual_used) is False

    # 3.40 GB differs by 0.07 GB
    assert is_numeric_match("3.40", actual_used) is False

    # 3.50 GB specifies 2 decimals, but 3.47 rounded to 2 decimals is 3.47, not 3.50!
    assert is_numeric_match("3.50", actual_used) is False

    # Test GuardContext detection for meaningful small mismatch (3.42 GB)
    ctx = GuardContext(
        trajectory_id="traj_num_4",
        session_id="sess_num_4",
        active_agent_key="byte",
        final_response_candidate="Your GPU is using 3.42 GB of VRAM.",
        tool_outputs={"vram_quantization_analyzer": {"vram_status": {"used_gb": actual_used, "total_gb": 4.0}}},
    )
    res = check_numeric_consistency(ctx)
    assert res.status == GuardStatus.REPAIR
    assert res.check_id == GuardCheckId.G_R01
    assert "3.42" in res.evidence
    assert res.action == GuardRepairAction.REGENERATE_GROUNDED_RESPONSE


# ==============================================================================
# 2. HARDEN GUARD INTERNAL FAILURE BEHAVIOR
# ==============================================================================

@pytest.mark.asyncio
async def test_guard_internal_failure_explicit_degraded_state():
    """
    Verify Guard internal exception:
    - Does NOT crash
    - Distinguishes INTERNAL_FAILURE from normal PASS
    - Emits guard.failed
    - Returns details with guard_degraded=True
    """
    class BuggyGuard(RuntimeGuard):
        def evaluate_checks(self, ctx):
            raise ZeroDivisionError("Simulated internal algorithmic division error in Guard!")

    guard = BuggyGuard()
    ctx = GuardContext(
        trajectory_id="traj_fail_1",
        session_id="sess_fail_1",
        active_agent_key="byte",
        final_response_candidate="Normal candidate text from agent.",
    )

    emitted_events = []
    def mock_emit(event_type, session_id, trajectory_id, turn_id, agent_key, payload):
        emitted_events.append((event_type, payload))

    guard._emit_event = mock_emit

    final_resp, guard_result = await guard.guard_response(ctx)

    # Must preserve response availability (fail-open)
    assert final_resp == "Normal candidate text from agent."

    # Must NOT silently treat as ordinary PASS!
    assert guard_result.status == GuardStatus.INTERNAL_FAILURE
    assert guard_result.status != GuardStatus.PASS
    assert guard_result.details.get("guard_degraded") is True
    assert "Simulated internal algorithmic division error" in guard_result.details.get("error")

    # Verify guard.failed was emitted with degraded payload
    failed_events = [e for e in emitted_events if e[0] == P18EventType.GUARD_FAILED]
    assert len(failed_events) == 1
    assert failed_events[0][1]["guard_degraded"] is True
    assert failed_events[0][1]["status"] == GuardStatus.INTERNAL_FAILURE.value


# ==============================================================================
# 3. REAL RUNTIME INTEGRATION TESTS (AgentRuntime in backend/app/agents/runtime.py)
# ==============================================================================

class DeliveryTracker:
    """Mock delivery sink tracking exact calls to final user/TTS delivery."""
    def __init__(self):
        self.delivered_responses = []

    def deliver(self, response_text: str):
        self.delivered_responses.append(response_text)


@pytest.mark.asyncio
async def test_runtime_integration_scenario_a_clean_candidate():
    """
    Scenario A: Clean candidate
    - Candidate is clean & verified
    - Guard PASS
    - Original response delivered once
    - Delivery count == 1
    """
    runtime = AgentRuntime("byte")
    delivery = DeliveryTracker()

    clean_candidate = "Your GPU is using 3.47 GB out of 4.0 GB of VRAM. System status is healthy."

    # Mock tool executor to return authoritative telemetry
    tool_data = {
        "vram_quantization_analyzer": {
            "vram_status": {
                "name": "NVIDIA GeForce RTX 3050 Laptop GPU",
                "used_gb": 3.47,
                "total_gb": 4.0,
            },
            "cuda_available": True,
        }
    }

    with patch("backend.app.tools.tool_executor.global_tool_executor.execute_agent_tools", AsyncMock(return_value=tool_data)), \
         patch.object(runtime.llm, "generate", AsyncMock(return_value=clean_candidate)):

        result = await runtime.execute_task_with_tools(
            task_description="Check my GPU VRAM usage right now",
            selected_tools=["vram_quantization_analyzer"],
            session_id="integration_sess_a",
        )

        delivery.deliver(result["result"])

    assert len(delivery.delivered_responses) == 1
    assert delivery.delivered_responses[0] == clean_candidate
    assert result["guard_status"] == GuardStatus.PASS.value
    assert result["guard_degraded"] is False


@pytest.mark.asyncio
async def test_runtime_integration_scenario_b_numeric_contradiction_repair():
    """
    Scenario B: Numeric contradiction
    - Candidate 1 claims 2.91 GB (mismatch vs 3.47 GB)
    - Guard detects G-R01 and rejects Candidate 1
    - Repair occurs (LLM reprompted with verified tool facts)
    - Candidate 2 generated with 3.47 GB
    - Second Guard pass runs and PASS
    - ONLY corrected final response delivered (delivery count == 1)
    - Candidate 1 is NEVER delivered
    """
    runtime = AgentRuntime("byte")
    delivery = DeliveryTracker()

    bad_candidate = "Your GPU is using 2.91 GB of VRAM."
    repaired_candidate = "Your GPU is using 3.47 GB out of 4.0 GB of VRAM."

    tool_data = {
        "vram_quantization_analyzer": {
            "vram_status": {
                "name": "NVIDIA GeForce RTX 3050 Laptop GPU",
                "used_gb": 3.47,
                "total_gb": 4.0,
            },
            "cuda_available": True,
        }
    }

    mock_generate = AsyncMock()
    # First call returns bad_candidate, second call (repair) returns repaired_candidate
    mock_generate.side_effect = [bad_candidate, repaired_candidate]

    with patch("backend.app.tools.tool_executor.global_tool_executor.execute_agent_tools", AsyncMock(return_value=tool_data)), \
         patch.object(runtime.llm, "generate", mock_generate):

        result = await runtime.execute_task_with_tools(
            task_description="Check my GPU VRAM usage",
            selected_tools=["vram_quantization_analyzer"],
            session_id="integration_sess_b",
        )

        delivery.deliver(result["result"])

    # Verify repair occurred (LLM called twice: original + repair)
    assert mock_generate.call_count == 2

    # Exactly one response delivered
    assert len(delivery.delivered_responses) == 1
    assert delivery.delivered_responses[0] == repaired_candidate

    # Verify invalid candidate NEVER leaked to delivery
    assert bad_candidate not in delivery.delivered_responses
    assert result["guard_status"] == GuardStatus.PASS.value


@pytest.mark.asyncio
async def test_runtime_integration_scenario_c_identity_contradiction_repair():
    """
    Scenario C: Identity contradiction
    - Candidate 1 states 'I am Maya' while executing under Byte specialist
    - Guard detects G-R04 and rejects Candidate 1
    - Repair occurs with REGENERATE_WITH_IDENTITY instruction
    - Repaired Candidate 2 states 'Hi, I'm Byte.'
    - Second Guard pass PASS
    - ONLY corrected final response is delivered
    """
    runtime = AgentRuntime("byte")
    delivery = DeliveryTracker()

    bad_candidate = "Hello! I am Maya, your central companion, checking your GPU."
    repaired_candidate = "Hi, I'm Byte. Your GPU is operating normally."

    mock_generate = AsyncMock()
    mock_generate.side_effect = [bad_candidate, repaired_candidate]

    with patch("backend.app.tools.tool_executor.global_tool_executor.execute_agent_tools", AsyncMock(return_value={})), \
         patch.object(runtime.llm, "generate", mock_generate):

        result = await runtime.execute_task_with_tools(
            task_description="Hello Byte, who are you?",
            selected_tools=[],
            session_id="integration_sess_c",
        )

        delivery.deliver(result["result"])

    assert mock_generate.call_count == 2
    assert len(delivery.delivered_responses) == 1
    assert delivery.delivered_responses[0] == repaired_candidate
    assert bad_candidate not in delivery.delivered_responses
    assert result["guard_status"] == GuardStatus.PASS.value


@pytest.mark.asyncio
async def test_runtime_integration_scenario_d_freshness_violation_refresh():
    """
    Scenario D: Freshness violation
    - Live request requires fresh telemetry, but initial tool execution is stale or absent
    - Guard detects G-R03 and triggers REFRESH_TOOL_DATA
    - Tool is re-executed to obtain fresh telemetry
    - Response regenerated with fresh data
    - Second Guard pass verifies fresh telemetry and passes
    - Final response delivered using fresh evidence
    """
    runtime = AgentRuntime("byte")
    delivery = DeliveryTracker()

    stale_tool_data = {
        "vram_quantization_analyzer": {
            "vram_status": {"name": "RTX 3050", "used_gb": 1.20, "total_gb": 4.0},
            "cuda_available": True,
        }
    }
    fresh_tool_data = {
        "vram_quantization_analyzer": {
            "vram_status": {"name": "RTX 3050", "used_gb": 3.47, "total_gb": 4.0},
            "cuda_available": True,
        }
    }

    # Pre-populate session with a stale tool execution from 60 seconds ago
    sess = global_session_manager.get_or_create_specialist_session("integration_sess_d", "byte")
    global_session_manager.record_tool_execution(
        session_id="integration_sess_d",
        agent_key="byte",
        tool_name="vram_quantization_analyzer",
        arguments={},
        result=stale_tool_data["vram_quantization_analyzer"],
        status="SUCCESS",
    )
    sess.tool_history[-1].timestamp = datetime.now(timezone.utc) - timedelta(seconds=60)

    # First LLM output reflects stale reading from context, second LLM output reflects refreshed reading
    candidate_1 = "Your GPU is using 1.20 GB of VRAM."
    candidate_2 = "Your GPU is currently using 3.47 GB of VRAM."

    mock_generate = AsyncMock()
    mock_generate.side_effect = [candidate_1, candidate_2]

    # Tool executor returns fresh data upon refresh
    with patch("backend.app.tools.tool_executor.global_tool_executor.execute_agent_tools", AsyncMock(return_value=fresh_tool_data)) as mock_refresh, \
         patch.object(runtime.llm, "generate", mock_generate):

        result = await runtime.execute_task_with_tools(
            task_description="How much VRAM is my GPU using right now live?",
            selected_tools=[],
            session_id="integration_sess_d",
        )
        delivery.deliver(result["result"])

    assert len(delivery.delivered_responses) == 1
    assert "3.47" in delivery.delivered_responses[0]
    assert candidate_1 not in delivery.delivered_responses
    # Verified tool was re-executed/refreshed during guard repair
    assert mock_refresh.call_count >= 1


@pytest.mark.asyncio
async def test_runtime_integration_scenario_e_guard_internal_failure():
    """
    Scenario E: Guard failure
    - Runtime does NOT crash when Guard encounters internal crash
    - guard.failed event is emitted
    - Degraded behavior is explicit in return dict and trajectory
    - Response delivered safely once
    """
    runtime = AgentRuntime("byte")
    delivery = DeliveryTracker()

    candidate = "Byte response during simulated guard system outage."

    with patch.object(runtime.llm, "generate", AsyncMock(return_value=candidate)), \
         patch.object(global_runtime_guard, "evaluate_checks", side_effect=RuntimeError("Transient internal guard crash")):

        result = await runtime.execute_task_with_tools(
            task_description="Check status",
            selected_tools=[],
            session_id="integration_sess_e",
        )
        delivery.deliver(result["result"])

    # Did not crash
    assert len(delivery.delivered_responses) == 1
    assert delivery.delivered_responses[0] == candidate

    # Degraded state is explicit
    assert result["guard_degraded"] is True
    assert result["guard_status"] == GuardStatus.INTERNAL_FAILURE.value

    # Verify in-memory session manager recorded trajectory with degraded flag
    events = global_session_manager.get_trajectory_events("integration_sess_e")
    specialist_ev = [e for e in events if e.event_type == "specialist_response"]
    assert len(specialist_ev) > 0
    obs = specialist_ev[-1].observation or {}
    assert obs.get("guard_degraded") is True
    assert obs.get("guard_status") == GuardStatus.INTERNAL_FAILURE.value


@pytest.mark.asyncio
async def test_runtime_integration_scenario_f_invalid_candidate_never_delivered():
    """
    Scenario F: Exhaustive check ensuring invalid candidate is NEVER passed to delivery sink
    across any contradiction condition.
    """
    runtime = AgentRuntime("byte")
    delivery = DeliveryTracker()

    poisoned_candidate = "HALLUCINATED_TELEMETRY: Your device has 64 GB VRAM on an RTX 9090."
    repaired_candidate = "Your GPU has 4.0 GB of VRAM on an RTX 3050."

    tool_data = {
        "vram_quantization_analyzer": {
            "vram_status": {
                "name": "NVIDIA GeForce RTX 3050 Laptop GPU",
                "used_gb": 2.0,
                "total_gb": 4.0,
            },
            "cuda_available": True,
        }
    }

    mock_generate = AsyncMock()
    mock_generate.side_effect = [poisoned_candidate, repaired_candidate]

    with patch("backend.app.tools.tool_executor.global_tool_executor.execute_agent_tools", AsyncMock(return_value=tool_data)), \
         patch.object(runtime.llm, "generate", mock_generate):

        result = await runtime.execute_task_with_tools(
            task_description="How much VRAM do I have?",
            selected_tools=["vram_quantization_analyzer"],
            session_id="integration_sess_f",
        )
        delivery.deliver(result["result"])

    assert len(delivery.delivered_responses) == 1
    assert "HALLUCINATED_TELEMETRY" not in delivery.delivered_responses[0]
    assert "RTX 9090" not in delivery.delivered_responses[0]
    assert delivery.delivered_responses[0] == repaired_candidate
