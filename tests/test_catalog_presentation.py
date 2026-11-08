"""Portraits and browser voices now live in each agent's YAML (presentation:), served by /api/catalog."""
import pytest

from backend.app.catalog import DEPARTMENT_META, build_catalog

HAIR = {"short", "long", "bob", "mohawk", "buzz", "bun", "spiky", "slick", "afro", "ponytail", "hood", "none"}
FACIAL = {"none", "stubble", "beard", "goatee", "longbeard"}
BROWS = {"flat", "angled", "raised"}
ACC = {"visor", "glasses", "headset", "earpiece", "mask", "antenna", "halo", "cap", "monocle", "cyberEye", "tie",
       "scarf", "cheekLines", "plates", "gogglesUp"}
SKIN_TONE_COUNT = 7   # frontend/src/config/agentProfiles.js SKIN_TONES


@pytest.fixture(scope="module")
def catalog():
    return build_catalog()


def test_every_agent_has_a_complete_portrait(catalog):
    assert len(catalog["agents"]) == 38
    for a in catalog["agents"]:
        p = a["presentation"].get("avatar")
        assert p, f"{a['key']} has no presentation.avatar"
        assert p["gender"] in ("f", "m"), a["key"]
        assert 0 <= p["skin"] < SKIN_TONE_COUNT, a["key"]
        assert p["hair"] in HAIR and p["facial"] in FACIAL and p["brow"] in BROWS, a["key"]
        assert set(p["acc"]) <= ACC, (a["key"], set(p["acc"]) - ACC)
        for color in (p["hairColor"], p["eye"], p["jacket"]):
            assert color.startswith("#") and len(color) == 7, (a["key"], color)


def test_every_agent_looks_different(catalog):
    sigs = [str([p["gender"], p["skin"], p["hair"], p["hairColor"], p["facial"], p["eye"], sorted(p["acc"])])
            for p in (a["presentation"]["avatar"] for a in catalog["agents"])]
    assert len(set(sigs)) == len(sigs)


def test_portrait_genders_match_the_voices(catalog):
    gender = {a["key"]: a["presentation"]["avatar"]["gender"] for a in catalog["agents"]}
    assert gender["maya"] == "f" and gender["story"] == "f"
    assert gender["echo"] == "m" and gender["writer"] == "m"
    # the browser fallback voice must agree with the portrait
    for a in catalog["agents"]:
        voice = a["presentation"].get("browser_voice")
        assert voice, f"{a['key']} has no presentation.browser_voice"
        assert voice["gender"] == {"f": "female", "m": "male"}[a["presentation"]["avatar"]["gender"]], a["key"]
        assert voice["voiceKeywords"] and 0.5 < voice["pitch"] < 1.5 and 0.5 < voice["rate"] < 1.5, a["key"]


def test_departments_are_complete_ordered_and_coloured(catalog):
    names = [d["name"] for d in catalog["departments"]]
    assert len(names) == 8 and set(names) == set(DEPARTMENT_META)
    orders = [DEPARTMENT_META[n]["order"] for n in names]
    assert orders == sorted(orders)
    for d in catalog["departments"]:
        assert len(d["agents"]) == d["agent_count"] > 0
        assert d["ready_tool_count"] <= d["tool_count"]


def test_every_agent_is_fully_equipped_with_real_tools(catalog):
    for a in catalog["agents"]:
        assert a["tool_count"] > 0 and a["fully_equipped"] is True, a["key"]
        assert all(t["status"] == "ready" and t["reason"] == "" for t in a["tools"]), a["key"]
    assert all(d["ready_tool_count"] == d["tool_count"] for d in catalog["departments"])
    # tools that execute code or reset state tell the UI to ask first
    needs = {t["name"] for t in catalog["tools"] if t["needs_approval"]}
    assert needs == {"test_runner", "pipeline_executor", "context_reset", "agent_restart"}
