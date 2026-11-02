"""Agents whose names are ordinary words must not hijack normal sentences."""
import pytest

from backend.app.agents.graph import resolve_explicit_imperative_handoff
from backend.app.agents.registry import global_agent_registry as registry


@pytest.fixture(scope="module", autouse=True)
def _defs():
    registry.load_definitions()


@pytest.mark.parametrize("text", [
    "tell me a story about the sea",
    "can you open the report",
    "write a story for me",
    "the pulse of the market is weak",
    "what is the library of congress",
    "check the orbit of mars",
    "dev ops pipeline is down",
    "echo this back to me",
    "focus the lens on the problem",
])
def test_common_words_in_sentences_do_not_route(text):
    assert registry.find_agent_by_name_or_alias(text) is None


@pytest.mark.parametrize("text,agent", [
    ("Story", "story"),
    ("hey Pulse", "pulse"),
    ("Open", "open"),
    ("Byte", "byte"),
    ("Aria", "aria"),
    ("warren", "warren"),
])
def test_bare_name_still_routes(text, agent):
    assert registry.find_agent_by_name_or_alias(text) == agent


@pytest.mark.parametrize("text,agent", [
    ("connect me to story", "story"),
    ("please talk to open", "open"),
    ("switch me to forge", "forge"),
    ("can you connect me with pulse", "pulse"),
    ("I want to speak with echo", "echo"),
])
def test_explicit_handoff_phrase_still_routes(text, agent):
    assert resolve_explicit_imperative_handoff(text, text.lower(), registry) == agent
