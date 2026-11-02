"""Per-agent Kokoro voices: one distinct voice for each of the 38 agents, chosen by gender and character.

Kokoro v1.0 ships 28 English voices (15 female, 13 male). All 15 female agents get a stock voice of
their own. The 23 male agents outnumber the 13 male stock voices, so the remaining ten use a blend of
two same-accent voices (Kokoro averages the voice packs), which yields a distinct, consistent timbre.
Blends never mix American and British packs: the text-to-phoneme stage is accent-specific.

`speed` is the agent's baseline pace (1.0 = normal); the emotion of each line adjusts it further.
"""
from dataclasses import dataclass
from typing import Dict

STOCK_FEMALE = frozenset({
    "af_alloy", "af_aoede", "af_bella", "af_heart", "af_jessica", "af_kore", "af_nicole", "af_nova",
    "af_river", "af_sarah", "af_sky", "bf_alice", "bf_emma", "bf_isabella", "bf_lily",
})
STOCK_MALE = frozenset({
    "am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam", "am_michael", "am_onyx", "am_puck", "am_santa",
    "bm_daniel", "bm_fable", "bm_george", "bm_lewis",
})
ALL_STOCK_VOICES = STOCK_FEMALE | STOCK_MALE


@dataclass(frozen=True)
class AgentVoice:
    gender: str       # "female" | "male"
    voice: str        # a stock voice, or "voiceA,voiceB" for a blend
    speed: float      # baseline pace
    character: str    # why this voice fits the agent

    @property
    def components(self):
        return self.voice.split(",")

    @property
    def lang_code(self) -> str:
        """Kokoro pipeline language: 'a' = American English, 'b' = British English."""
        return self.components[0][0]


def _f(voice, speed, character):
    return AgentVoice("female", voice, speed, character)


def _m(voice, speed, character):
    return AgentVoice("male", voice, speed, character)


AGENT_VOICES: Dict[str, AgentVoice] = {
    # --- Central operations
    "maya":       _f("af_heart", 1.00, "warm, socially intelligent central companion"),
    "atlas":      _m("am_onyx", 0.93, "deep, steady operations monitor"),
    "phoenix":    _m("am_fenrir,am_adam", 0.96, "resolute recovery engineer"),
    # --- Engineering
    "architect":  _m("am_adam", 0.96, "authoritative systems architect"),
    "arjun":      _m("am_eric", 0.98, "practical backend engineer"),
    "dev":        _m("am_liam,am_eric", 1.00, "easygoing DevOps engineer"),
    "shield":     _m("am_fenrir", 0.95, "stern, vigilant security specialist"),
    "tara":       _f("af_sky", 1.04, "bright, youthful UI/UX designer"),
    "testy":      _f("af_jessica", 1.06, "brisk, sharp-witted QA engineer"),
    # --- AI / technology
    "aria":       _f("af_bella", 0.98, "enthusiastic, curious AI researcher"),
    "byte":       _m("am_puck", 1.04, "playful GPU and CUDA tinkerer"),
    "forge":      _m("am_michael", 0.98, "confident AI systems builder"),
    "open":       _m("am_puck,am_liam", 1.00, "friendly open-source advocate"),
    "pixel":      _f("af_alloy", 1.00, "crisp computer-vision specialist"),
    "robo":       _m("am_echo,am_onyx", 1.08, "fast, mechanical robotics specialist"),
    "sonic":      _m("am_echo,am_puck", 1.02, "expressive audio engineer"),
    # --- Business / economics
    "finley":     _m("bm_daniel", 0.97, "measured macroeconomist"),
    "ledger":     _m("bm_daniel,bm_george", 0.96, "precise business-intelligence analyst"),
    "scout":      _f("af_river", 1.04, "energetic startup and venture scout"),
    "warren":     _m("bm_george", 0.95, "grave, seasoned financial-markets voice"),
    # --- Creative
    "lens":       _f("af_kore", 1.00, "composed visual designer"),
    "muse":       _f("af_nova", 1.00, "imaginative brainstorming partner"),
    "story":      _f("bf_isabella", 0.96, "warm storyteller"),
    "writer":     _m("bm_fable", 0.97, "literary technical writer"),
    # --- World intelligence
    "echo":       _m("am_adam,am_echo", 1.03, "clear technology-news reporter"),
    "luna":       _f("af_aoede", 0.97, "thoughtful scientist"),
    "nova":       _f("bf_emma", 1.00, "poised global-news correspondent"),
    "orbit":      _m("am_echo", 1.00, "wonder-struck space and astronomy guide"),
    "pulse":      _f("af_sarah", 1.05, "quick, plugged-in trends analyst"),
    "sentinel":   _m("bm_lewis", 0.97, "calm geopolitics analyst"),
    # --- Knowledge
    "library":    _f("af_nicole", 0.93, "soft, patient knowledge librarian"),
    "mentor":     _m("am_santa", 0.95, "warm, encouraging career mentor"),
    "sage":       _m("am_onyx,am_michael", 0.93, "deep, unhurried continuous learner"),
    "scholar":    _f("bf_alice", 0.95, "precise academic researcher"),
    # --- Meta intelligence
    "connector":  _m("am_liam", 0.98, "personable cross-agent connector"),
    "historian":  _f("bf_lily", 0.93, "gentle keeper of organizational memory"),
    "skeptic":    _m("bm_lewis,bm_fable", 0.94, "dry, questioning critical thinker"),
    "strategist": _m("bm_george,bm_lewis", 0.95, "deliberate long-term strategist"),
}

DEFAULT_AGENT = "maya"


def get_agent_voice(agent_key: str) -> AgentVoice:
    """Voice for an agent id; unknown ids get Maya's voice."""
    return AGENT_VOICES.get(str(agent_key).lower().strip(), AGENT_VOICES[DEFAULT_AGENT])
