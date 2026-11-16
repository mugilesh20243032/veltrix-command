"""'Which agents can help with UI work?' must be answered from the agents that really fit, not from leftovers or invention."""
import pytest

from backend.app.agents.hybrid_router import global_hybrid_router as router
from backend.app.agents.registry import global_agent_registry
from backend.app.agents.reply_guard import apply_honesty_notes
from backend.app.tools.tool_executor import ToolExecutor

QUESTION = "can you list out the agents available  for UI related works?"


@pytest.fixture(autouse=True)
def registry():
    global_agent_registry.load_definitions()


def test_two_letter_subjects_are_kept_and_filler_words_are_dropped():
    assert {"ui", "ux"} <= router._short_terms()
    tokens = router._extract_task_signals(QUESTION)["tokens"]
    assert tokens == ["ui"]                                    # "list out ... available ... related works" says nothing about the subject
    assert "ux" in router._extract_task_signals("who handles UX research?")["tokens"]


def test_ordinary_two_letter_words_are_still_ignored():
    assert router._extract_task_signals("is it ok to go on")["tokens"] == []


@pytest.mark.asyncio
async def test_the_agent_search_tool_returns_the_ranked_agents():
    result = (await ToolExecutor().execute_agent_tools("maya", ["agent_search"], QUESTION))["agent_search"]
    assert result["status"] == "success" and result["matches"][0]["agent_key"] == "tara"
    assert all({"agent_key", "name", "role", "department", "score"} <= set(m) for m in result["matches"])
    assert len(result["matches"]) <= 5


@pytest.mark.asyncio
async def test_the_agent_search_tool_says_so_when_nothing_fits():
    result = (await ToolExecutor().execute_agent_tools("maya", ["agent_search"], "zzqx plorf wibble"))["agent_search"]
    assert result["status"] == "no_results" and result["matches"] == []


TARA = {"agent_search": {"status": "success", "matches": [{"agent_key": "tara", "name": "Tara", "role": "Frontend & UI/UX Specialist", "score": 0.49}]}}


def test_a_reply_that_names_agents_the_search_did_not_return_is_replaced():
    wrong = "Absolutely! Here are the agents available for UI-related works: Architect (architect) Connector (connector)."
    fixed = apply_honesty_notes(wrong, TARA)
    assert fixed == "The agent search found these agents for that request: Tara (Frontend & UI/UX Specialist)."
    assert "Architect" not in fixed and "Connector" not in fixed


def test_a_reply_that_names_only_the_returned_agents_is_left_alone():
    good = "For UI work, Tara (Frontend & UI/UX Specialist) is the right person."
    assert apply_honesty_notes(good, TARA) == good


def test_naming_an_agent_when_the_search_found_none_is_corrected():
    empty = {"agent_search": {"status": "no_results", "matches": []}}
    fixed = apply_honesty_notes("Byte can handle that.", empty)
    assert "found no agent" in fixed and "Byte" not in fixed
