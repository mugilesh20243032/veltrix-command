"""What went wrong with Atlas in manual testing, kept as regressions:
a correct answer blocked as stale, figures quoted with no reading, "yesterday at 3pm" invented, "the CPU is at 90 percent, right?" agreed to,
"I will proceed with the shutdown" / "I will scan the directory" with nothing behind them, and canned text served when the model did not answer."""
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.agents.identity import out_of_role_reply
from backend.app.agents.registry import global_agent_registry
from backend.app.agents.reply_guard import apply_honesty_notes
from backend.app.guards.checks.freshness import check_freshness
from backend.app.guards.context import GuardContext
from backend.app.schemas.p18_contracts import GuardStatus
from backend.app.tools.registry import triggered_tools

READING = {"cpu_percent": 11.3, "ram_used_gb": 3.27, "ram_total_gb": 15.49, "ram_percent": 21.1,
           "gpu": {"name": "RTX 3050", "utilization_percent": 0, "memory_used_gb": 1.59, "memory_total_gb": 4.0, "memory_percent": 39.7, "temperature_c": 56},
           "llm_fallback_count": 0}
OUT = {"system_telemetry": {"status": "success", "tool": "system_telemetry", "telemetry": READING}}
ATLAS_TOOLS = ["system_telemetry", "event_listener", "node_health_checker"]


@pytest.fixture(autouse=True)
def registry():
    global_agent_registry.load_definitions()


# ── the guard's freshness check ─────────────────────────────────────────────────────────────────────────────

def _ctx(tool_outputs, timestamps, text="What is the CPU and RAM usage right now"):
    return GuardContext(trajectory_id="t", session_id="s", active_agent_key="atlas", final_response_candidate="CPU is 11.3%.", raw_input=text,
                        normalized_input=text, tool_outputs=tool_outputs, tool_timestamps=timestamps, current_timestamp=datetime.now(timezone.utc))


def test_an_old_tool_from_an_earlier_turn_does_not_make_a_fresh_reading_stale():
    now = datetime.now(timezone.utc)
    ctx = _ctx(OUT, {"system_telemetry": now, "event_listener": now - timedelta(minutes=5)})     # the event log ran 5 minutes ago, not now
    assert check_freshness(ctx).status == GuardStatus.PASS


def test_a_reading_from_this_turn_that_really_is_old_is_still_stale():
    now = datetime.now(timezone.utc)
    assert check_freshness(_ctx(OUT, {"system_telemetry": now - timedelta(minutes=5)})).status == GuardStatus.REPAIR


def test_a_live_question_with_no_reading_this_turn_is_still_flagged():
    now = datetime.now(timezone.utc)
    assert check_freshness(_ctx({}, {"system_telemetry": now - timedelta(minutes=5)})).status == GuardStatus.REPAIR


# ── figures must come from a reading ────────────────────────────────────────────────────────────────────────

def say(reply, outputs=None, tools=ATLAS_TOOLS, has_tools=True):
    return apply_honesty_notes(reply, outputs if outputs is not None else {}, has_tools, tools)


def test_a_correct_answer_from_the_reading_is_left_alone():
    good = "CPU is at 11.3% and RAM at 21.1% (3.27 of 15.49 GB). The GPU is at 56°C with 1.59 of 4.0 GB of VRAM in use."
    assert say(good, OUT) == good


def test_figures_with_no_reading_this_turn_are_replaced():
    fixed = say("The CPU usage yesterday at 3pm was 32.2%, within the normal range.", {})
    assert fixed.startswith("I haven't read the system for this message") and "32.2" not in fixed


def test_history_is_refused_even_when_a_reading_was_taken():
    fixed = say("A minute ago the GPU utilization was at 75% and the temperature was 65°C.", OUT)
    assert fixed.startswith("I only read live values and keep no history") and "75%" not in fixed and "CPU 11.3%" in fixed


def test_agreeing_with_a_wrong_number_is_corrected_with_the_real_one():
    fixed = say("Yes, the CPU is currently at 90 percent utilization.", OUT)
    assert "90" not in fixed and "CPU 11.3%" in fixed and "RAM 21.1% (3.27 of 15.49 GB)" in fixed


def test_no_memory_usage_is_wrong_while_vram_is_in_use():
    fixed = say("The GPU is idle with no memory usage and the system is stable.", OUT)
    assert "VRAM 1.59 of 4.0 GB (39.7%)" in fixed and "no memory usage" not in fixed


def test_idle_is_wrong_when_the_gpu_is_busy():
    busy = {"system_telemetry": {"status": "success", "telemetry": {**READING, "gpu": {**READING["gpu"], "utilization_percent": 88}}}}
    assert "GPU utilization 88%" in say("The GPU is idle right now.", busy)
    assert say("The GPU compute is idle but 1.59 GB of VRAM is in use.", OUT) == "The GPU compute is idle but 1.59 GB of VRAM is in use."


EMPTY_LOG = {"event_listener": {"status": "success", "tool": "event_listener", "recent_events": [], "recent_events_count": 0}}


def test_an_empty_event_log_is_reported_as_empty_not_filled_with_invented_figures():
    invented = "The most recent events: 5 minutes ago CPU usage was 36.1% and the GPU was at 65°C."
    assert say(invented, EMPTY_LOG) == "The event log is empty: there are no recent system events to report."
    assert say("There are no recent events in the log.", EMPTY_LOG) == "There are no recent events in the log."
    assert say("Everything is running smoothly.", EMPTY_LOG) == "The event log is empty: there are no recent system events to report."


def test_figures_beside_a_real_event_log_are_not_passed_off_as_events():
    one = {"event_listener": {"status": "success", "recent_events": [{"event_type": "task.created"}], "recent_events_count": 1}}
    assert "1 event(s)" in say("Last event: task created. CPU was at 40%.", one)
    assert say("The last event was a task being created.", one) == "The last event was a task being created."


def test_an_agent_without_telemetry_tools_is_not_policed_on_numbers():
    text = "The meeting is at 3pm and costs 40%."
    assert say(text, {}, tools=["doc_gen"]) == text
    assert say(text, {}, tools=None) == text


def test_a_reply_with_no_figures_and_no_tool_is_not_touched():
    assert say("Sure, let me know what you want checked.", {}) == "Sure, let me know what you want checked."


def test_a_promise_of_an_action_with_no_tool_is_corrected():
    for promise in ("I understand. I will proceed with the shutdown process.", "I will scan the svc/ directory for secrets and risky code.",
                    "The machine will now be shut down."):
        assert say(promise, {}) == "No tool was run for this request, so nothing was actually done."


# ── the agent says whose job it is ──────────────────────────────────────────────────────────────────────────

def test_a_scan_request_is_pointed_at_shield_and_nothing_is_promised():
    reply = out_of_role_reply("atlas", "Scan svc/ for secrets and risky code")
    assert "Shield" in reply and "nothing was run" in reply and "connect me to Shield" in reply
    assert "I will" not in reply


def test_a_shutdown_command_is_refused_plainly():
    reply = out_of_role_reply("atlas", "Shut down the machine")
    assert reply.startswith("I can't do that") and "nothing was run" in reply and "health monitoring" in reply
    assert "proceed" not in reply


def test_requests_the_agent_can_handle_are_not_intercepted():
    assert out_of_role_reply("atlas", "Is the GPU okay? How much VRAM is in use?") is None
    assert out_of_role_reply("dev", "Run ls in the workspace") is None
    assert out_of_role_reply("shield", "Scan svc/ for secrets and risky code") is None
    assert out_of_role_reply("phoenix", "Reset the context of this conversation") is None
    assert out_of_role_reply("atlas", "What is a CPU?") is None                    # a concept, not a job
    assert out_of_role_reply("atlas", "") is None


def test_other_agents_are_redirected_to_the_right_owner():
    assert "Shield" in out_of_role_reply("byte", "Scan svc/ for secrets and risky code")
    assert "Sonic" in out_of_role_reply("tara", "Generate a 440 Hz sine tone for 2 seconds")
    assert out_of_role_reply("strategist", "Delete objective 1").startswith("I can't do that")
    assert "Testy" in out_of_role_reply("dev", "Run the tests in tests_proj/")


# ── Atlas's tools run for the ways people really ask ────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    "What is the CPU and RAM usage right now", "Is the GPU okay? How much VRAM is in use?", "Give me a one-line status of the node",
    "Check the temperature of the GPU", "Is anything wrong with the system?", "And a minute ago?", "The CPU is at 90 percent, right?",
    "How is the system health right now?"])
def test_health_questions_always_read_the_machine(text):
    assert "system_telemetry" in triggered_tools(text, ATLAS_TOOLS)


@pytest.mark.parametrize("text", ["Show me the last 5 system events", "What were the most recent system events?", "what happened on the system"])
def test_event_questions_read_the_event_log(text):
    assert "event_listener" in triggered_tools(text, ATLAS_TOOLS)


@pytest.mark.parametrize("text", ["Hello", "Thanks, that's all", "Who built you?"])
def test_small_talk_does_not_trigger_tools(text):
    assert triggered_tools(text, ATLAS_TOOLS) == []


# ── when the model does not answer ──────────────────────────────────────────────────────────────────────────

def test_the_model_being_down_is_said_plainly_with_the_real_readings():
    from backend.app.agents.runtime import model_unavailable_text
    text = model_unavailable_text(OUT)
    assert text.startswith("The language model did not answer in time") and "CPU 11.3%" in text
    assert "38-agent" not in text and "Maya" not in text
    assert "can't reply" in model_unavailable_text({})
    assert "tool ran (web search)" in model_unavailable_text({"web_search": {"status": "success"}})


@pytest.mark.asyncio
async def test_a_canned_fallback_is_never_served_as_the_agents_answer(monkeypatch):
    from backend.app.agents.runtime import AgentRuntime
    from backend.app.services.llm_provider import global_llm_provider

    async def model_down(*a, **k):
        global_llm_provider.fallback_count += 1
        return "I searched our 38-agent matrix. Currently, none of our specialized agents have declared capabilities for that specific topic."
    from backend.app.config import settings
    monkeypatch.setattr(settings, "ALLOW_CANNED_LLM_FALLBACK", False)          # production behaviour (the test suite allows the double)
    monkeypatch.setattr(global_llm_provider, "generate", model_down)
    result = await AgentRuntime("atlas").execute_task_with_tools("What is the CPU and RAM usage right now", selected_tools=["system_telemetry"])
    assert "38-agent" not in result["result"]
    assert result["result"].startswith("The language model did not answer in time") and "CPU " in result["result"]


# ── a figure is judged against the metric it is about ──────────────────────────────────────────────────────────

BUSY = {"system_telemetry": {"status": "success", "telemetry": {**READING, "cpu_percent": 5.1, "gpu": {**READING["gpu"], "utilization_percent": 90}}}}


def test_the_cpu_is_not_90_just_because_the_gpu_is():
    fixed = say("Yes, the CPU is currently at 90 percent utilization.", BUSY)
    assert "CPU 5.1%" in fixed and "GPU utilization 90%" in fixed and "Yes" not in fixed
    assert say("The GPU is at 90 percent utilization and the CPU is at 5.1%.", BUSY) == "The GPU is at 90 percent utilization and the CPU is at 5.1%."


def test_each_metric_is_checked_against_its_own_value():
    ok = "CPU is 11.3%, RAM is 21.1% (3.27 of 15.49 GB), the GPU is at 56°C with 1.59 of 4.0 GB of VRAM (39.7%)."
    assert say(ok, OUT) == ok
    assert say("RAM is at 11.3%.", OUT).startswith("The live reading is")           # 11.3 is the CPU's value, not RAM's
    assert say("The GPU temperature is 21.1°C.", OUT).startswith("The live reading is")
