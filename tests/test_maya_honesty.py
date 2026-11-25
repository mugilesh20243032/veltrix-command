"""What went wrong with Maya in manual testing, kept as regressions: a task assigned to Shield reported as "Sentinel", an unassigned task reported as
"assigned to the Connector specialist", "right away" promises, "I've created a task" when nothing ran, "I do remember" with an empty memory, and
a health question answered with a recommendation instead of her own health audit."""
import pytest

from backend.app.agents.registry import global_agent_registry
from backend.app.agents.reply_guard import apply_honesty_notes

MAYA_TOOLS = ["agent_search", "task_dispatcher", "memory_retriever", "system_health_audit"]


@pytest.fixture(autouse=True)
def registry():
    global_agent_registry.load_definitions()


def task(assigned, **extra):
    return {"task_dispatcher": {"status": "success", "tool": "task_dispatcher", "task_id": "TASK-001", "title": "audit the login flow",
                                "task_status": "QUEUED" if assigned else "CREATED", "assigned_to": assigned,
                                "assignment": "named" if assigned else "none", "assignment_reason": None, **extra}}


def say(reply, outputs):
    return apply_honesty_notes(reply, outputs, True, MAYA_TOOLS)


# ── what a created task is, stated from the tool ────────────────────────────────────────────────────────────

def test_a_task_assigned_to_shield_is_never_reported_as_sentinel():
    fixed = say("Great! I've created a task to audit the login flow and assigned it to Sentinel. They will be on it right away.", task("shield"))
    assert fixed == ("Task TASK-001 was created: \"audit the login flow\". It is assigned to Shield (Security & Compliance Specialist) and queued; "
                     "it has not started.") or ("Shield" in fixed and "Sentinel" not in fixed and "has not started" in fixed)
    assert "right away" not in fixed


def test_an_unassigned_task_is_not_given_an_invented_owner():
    fixed = say("I've created the task to call the supplier. It has been assigned to the Connector specialist for cross-agent intelligence synthesis.", task(None))
    assert "unassigned" in fixed and "Connector" not in fixed and "TASK-001" in fixed


def test_promising_that_work_has_begun_is_replaced_even_with_the_right_name():
    fixed = say("I've created the task. It has been assigned to Shield. They will take care of it right away.", task("shield"))
    assert "has not started" in fixed and "right away" not in fixed


def test_a_designation_assignment_says_why():
    fixed = say("Assigned to Byte, who will start now.", task("atlas", assignment="designation",
                                                              assignment_reason="Atlas (Operations & Health Monitoring Specialist) fits this task: health, monitor."))
    assert "Atlas" in fixed and "Chosen by designation" in fixed and "health, monitor" in fixed and "Byte" not in fixed


def test_a_correct_plain_reply_is_left_alone():
    good = "Done. TASK-001 is assigned to Shield and queued."
    assert say(good, task("shield")) == good
    plain = "Created TASK-001 and left it unassigned."
    assert say(plain, task(None)) == plain


def test_a_failed_task_is_not_claimed_as_created():
    out = {"task_dispatcher": {"status": "needs_input", "tool": "task_dispatcher", "reason": "Describe the task in a sentence (what needs doing)."}}
    fixed = say("Great! I've created a task for you. What would you like the task to be about?", out)
    assert "I've created" not in fixed and "did not run" in fixed and "Describe the task" in fixed


# ── memory ──────────────────────────────────────────────────────────────────────────────────────────────────

def test_claiming_to_remember_with_an_empty_memory_is_replaced():
    out = {"memory_retriever": {"status": "no_memory", "tool": "memory_retriever", "memories": []}}
    for reply in ("I do remember discussing your project earlier. Could you provide the details?", "I recall we talked about it.", "Yes, I remember."):
        assert say(reply, out) == "I have no saved memory of that conversation, so I can't recall what was discussed."
    assert say("I don't have any saved memory of that.", out) == "I don't have any saved memory of that."


# ── Maya's health audit figures must match her reading ──────────────────────────────────────────────────────

READING = {"cpu_percent": 11.3, "ram_used_gb": 3.27, "ram_total_gb": 15.49, "ram_percent": 21.1,
           "gpu": {"utilization_percent": 0, "memory_used_gb": 1.59, "memory_total_gb": 4.0, "memory_percent": 39.7, "temperature_c": 56}}
AUDIT = {"system_health_audit": {"status": "success", "tool": "system_health_audit", "telemetry": READING}}


def test_a_wrong_figure_in_mayas_health_answer_is_replaced_with_the_reading():
    fixed = say("The CPU is at 90%, the system is fine.", AUDIT)
    assert "90" not in fixed and "CPU 11.3%" in fixed
    ok = "CPU is 11.3% and RAM 21.1%."
    assert say(ok, AUDIT) == ok


def test_maya_talking_about_gpus_in_passing_is_not_policed_without_a_reading():
    text = "A 4 GB card like yours can run a 3B model."
    assert say(text, {}) == text


# ── routing: her own tools first ────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_health_question_runs_mayas_own_audit_instead_of_recommending_a_specialist():
    from backend.app.agents.graph import langgraph_agentic_workflow
    state = await langgraph_agentic_workflow.ainvoke({"user_input": "How healthy is the system right now?", "current_agent": "maya"})
    assert state["intent"] != "SPECIALIST_RECOMMENDATION" and "system_health_audit" in state.get("selected_tools", [])
    state = await langgraph_agentic_workflow.ainvoke({"user_input": "Run a full system health audit", "current_agent": "maya"})
    assert "system_health_audit" in state.get("selected_tools", [])


@pytest.mark.asyncio
async def test_asking_which_specialist_handles_something_still_recommends_one():
    from backend.app.agents.graph import langgraph_agentic_workflow
    state = await langgraph_agentic_workflow.ainvoke({"user_input": "Which specialist handles database design?", "current_agent": "maya"})
    assert state["intent"] == "SPECIALIST_RECOMMENDATION"
    assert [r["agent_key"] for r in state["recommended_agents"]][:1] == ["arjun"]


# ── an audit answer is the audit's figures ─────────────────────────────────────────────────────────────────────

def test_a_health_audit_reply_with_raw_json_or_a_promise_is_replaced_by_the_figures():
    for bad in ('The system health audit is currently running, and the outcome is as follows: {"outcome": "success", "tool": "systemhealthaudit". All is well.',
                "Great! Let's run a full system health audit. I'll initiate the audit right away.",
                "The system is functioning within normal parameters."):
        fixed = say(bad, AUDIT)
        assert fixed.startswith("The audit read the system just now. The live reading is: CPU 11.3%"), bad
        assert "{" not in fixed and "initiate" not in fixed


@pytest.mark.asyncio
async def test_a_task_about_the_gpu_is_still_a_task_not_a_hardware_check():
    from backend.app.api.routes import converse_with_maya
    from backend.app.sessions import global_session_manager
    res = await converse_with_maya({"message": "Create a task to check GPU temperature", "session_id": "sess_gpu_task_test"})
    global_session_manager.reset_session("sess_gpu_task_test")
    outputs = res["tool_outputs"] or {}
    assert res["tools_ran"] == ["task_dispatcher"] and "system_health_audit" not in outputs
    from backend.app.main import get_db_session
    from backend.app.models.entities import Task
    from sqlmodel import select
    with get_db_session() as s:                                   # this test really created a task: remove it
        for t in s.exec(select(Task).where(Task.task_id == outputs["task_dispatcher"].get("task_id"))).all():
            s.delete(t)
        s.commit()
