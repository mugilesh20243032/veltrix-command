"""A task with no named assignee goes to the agent whose designation clearly fits it, and to nobody when the fit is unclear."""
import pytest

from backend.app.agents.registry import global_agent_registry
from backend.app.tools.assignment import MIN_SCORE, rank_agents, suggest_assignee


@pytest.fixture(autouse=True)
def registry():
    global_agent_registry.load_definitions()


@pytest.mark.parametrize("task,agent", [
    ("monitor system health every night", "atlas"),
    ("check the system health every morning", "atlas"),
    ("watch CPU and RAM usage for anomalies", "atlas"),
    ("track system telemetry daily", "atlas"),
    ("review the quarterly budget", "finley"),
    ("scan the code for secrets and risky code", "shield"),
    ("run the tests every night", "testy"),
    ("check the ledger for errors", "ledger"),
    ("analyze stock performance of NVDA", "warren"),
    ("recover the failed task", "phoenix"),
    ("plan a short story", "story"),
    ("compose a short tune", "muse"),
])
def test_a_task_that_clearly_fits_one_designation_goes_to_that_agent(task, agent):
    match = suggest_assignee(task)
    assert match and match["agent_key"] == agent, rank_agents(task)[:3]
    assert match["reasons"] and match["score"] >= MIN_SCORE


@pytest.mark.parametrize("task", [
    "clean the kitchen", "call the supplier", "check the nightly backup", "write the release notes for friday",
    "check GPU temperature",                      # Atlas and Byte fit equally well: a tie is not a choice
    "audit the login flow", "design the architecture of the new service", "",
])
def test_an_unclear_task_is_left_unassigned(task):
    assert suggest_assignee(task) is None


def test_words_every_agent_shares_do_not_decide():
    # "system" and "review" belong to several agents' vocabulary, so they cannot pick one.
    assert suggest_assignee("review the system") is None


def test_the_reasons_name_what_matched():
    assert {"health", "monitor"} <= set(suggest_assignee("monitor system health every night")["reasons"])
    assert "wealth budget calculator" in suggest_assignee("review the quarterly budget")["reasons"]


MAYA_TOOLS = ["agent_search", "task_dispatcher", "memory_retriever", "system_health_audit"]


def test_a_task_description_does_not_trigger_other_tools():
    from backend.app.tools.registry import triggered_tools
    assert triggered_tools("Create a task to monitor system health every night", MAYA_TOOLS) == ["task_dispatcher"]
    assert triggered_tools("Create a task to check the logs and also tell me the system health", MAYA_TOOLS) == ["task_dispatcher", "system_health_audit"]
    assert triggered_tools("How healthy is the system right now?", MAYA_TOOLS) == ["system_health_audit"]


# ── through the real tool ───────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def cleanup():
    created = []
    yield created
    from sqlmodel import select
    from backend.app.main import get_db_session
    from backend.app.models.entities import Task
    with get_db_session() as s:
        for task_id in created:
            for t in s.exec(select(Task).where(Task.task_id == task_id)).all():
                s.delete(t)
        s.commit()


async def dispatch(text, cleanup):
    from backend.app.tools.tool_executor import ToolExecutor
    from tools_b_support import run
    res = await run(ToolExecutor(), "task_dispatcher", text, agent="maya")
    if res.get("task_id"):
        cleanup.append(res["task_id"])
    return res


@pytest.mark.asyncio
async def test_the_dispatcher_assigns_by_designation_and_says_why(cleanup):
    res = await dispatch("Create a task to monitor system health every night", cleanup)
    assert res["status"] == "success" and res["assigned_to"] == "atlas" and res["assignment"] == "designation"
    assert res["task_status"] == "QUEUED"
    assert "Atlas (Operations & Health Monitoring Specialist)" in res["assignment_reason"] and "assigned by designation" in res["note"]


@pytest.mark.asyncio
async def test_a_named_agent_always_wins_over_the_designation(cleanup):
    res = await dispatch("Create a task to monitor system health every night, assign to byte", cleanup)
    assert res["assigned_to"] == "byte" and res["assignment"] == "named" and res["assignment_reason"] is None


@pytest.mark.asyncio
async def test_a_display_name_works_for_naming_the_assignee(cleanup):
    res = await dispatch("Create a task to tidy the staging notes, assign to Devon", cleanup)
    assert res["assigned_to"] == "dev" and res["assignment"] == "named"


@pytest.mark.asyncio
async def test_an_unclear_task_stays_unassigned_and_says_so(cleanup):
    res = await dispatch("Create a task to clean the kitchen after the party", cleanup)
    assert res["assigned_to"] is None and res["assignment"] == "none" and res["task_status"] == "CREATED"
    assert "unassigned" in res["note"]
