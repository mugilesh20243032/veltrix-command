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


def test_catalog_marks_real_and_unavailable_tools_honestly(catalog):
    by_agent = {a["key"]: a for a in catalog["agents"]}
    # these agents had only fake tools before Phase A; they must not claim to be equipped
    for key in ("forge", "pixel", "sonic", "finley", "ledger", "phoenix", "muse", "story", "writer", "sage"):
        assert by_agent[key]["ready_tool_count"] == 0, key
        assert by_agent[key]["fully_equipped"] is False, key
    # Warren keeps one real tool (web-sourced market search); his portfolio analyzer is still unavailable
    assert by_agent["warren"]["ready_tool_count"] == 1 and by_agent["warren"]["fully_equipped"] is False
    # and these are backed by real tools
    for key in ("echo", "nova", "pulse", "orbit", "historian", "scout", "open"):
        assert by_agent[key]["fully_equipped"] is True, key
