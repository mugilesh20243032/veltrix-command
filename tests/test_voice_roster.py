"""Every agent has its own voice, matching its gender; blends never mix accents."""
import pytest

from backend.app.agents.registry import global_agent_registry
from backend.app.voice.voice_roster import (
    AGENT_VOICES, ALL_STOCK_VOICES, STOCK_FEMALE, STOCK_MALE, get_agent_voice,
)


@pytest.fixture(scope="module")
def agent_ids():
    global_agent_registry.load_definitions()
    return set(global_agent_registry.definitions)


def test_roster_covers_exactly_the_registered_agents(agent_ids):
    assert set(AGENT_VOICES) == agent_ids
    assert len(AGENT_VOICES) == 38


def test_every_agent_has_a_unique_voice():
    voices = [v.voice for v in AGENT_VOICES.values()]
    assert len(voices) == len(set(voices))


def test_voice_components_are_real_kokoro_voices():
    for agent, v in AGENT_VOICES.items():
        assert set(v.components) <= ALL_STOCK_VOICES, agent


def test_voice_gender_matches_agent_gender():
    for agent, v in AGENT_VOICES.items():
        allowed = STOCK_FEMALE if v.gender == "female" else STOCK_MALE
        assert set(v.components) <= allowed, f"{agent}: {v.gender} agent with {v.voice}"


def test_blends_do_not_mix_accents():
    for agent, v in AGENT_VOICES.items():
        assert len({c[0] for c in v.components}) == 1, f"{agent}: {v.voice} mixes accents"


def test_speeds_are_sane():
    assert all(0.85 <= v.speed <= 1.15 for v in AGENT_VOICES.values())


def test_gender_split_and_stock_voice_usage():
    assert sum(v.gender == "female" for v in AGENT_VOICES.values()) == 15
    assert sum(v.gender == "male" for v in AGENT_VOICES.values()) == 23
    singles = [v.voice for v in AGENT_VOICES.values() if "," not in v.voice]
    assert len(singles) == len(set(singles))  # no stock voice reused by two agents


def test_lang_code_follows_accent():
    assert get_agent_voice("maya").lang_code == "a"
    assert get_agent_voice("warren").lang_code == "b"


def test_unknown_agent_gets_mayas_voice():
    assert get_agent_voice("does_not_exist") == AGENT_VOICES["maya"]
