"""Who should a task go to? Picked from each agent's designation, and only when the match is clear.

An agent's designation is what its definition says it is for: its role, capabilities and routing keywords, plus the tools it owns.
"Monitor system health every night" fits Atlas (Operations & Health Monitoring Specialist; tools: system telemetry, node health) far better
than anyone else, so it is assigned to Atlas. "Clean the kitchen" fits nobody and stays unassigned: a wrong confident assignment is worse
than none, so the rules are deliberately strict:

  * words that many agents share ("system", "review") count for little or nothing, words only one or two agents own count fully;
  * a phrase that triggers a tool owned by one agent (budget -> Finley, scan for secrets -> Shield) counts most;
  * the winner needs a minimum score AND a clear lead over the runner-up, otherwise nobody is chosen.
"""
import re
from collections import Counter
from typing import Any, Dict, List, Optional

_STOP = frozenset(
    "a an the to for of and or in on at by with from my our your please create add make new task todo need needs do does is are be this that it its into "
    "out up down over about every each all any".split())
MIN_SCORE = 4.0          # roughly: two designation words, or one tool this agent alone owns
LEAD_FACTOR = 1.5        # the winner must beat the runner-up by half again


def _stem(word: str) -> str:
    word = word.lower()
    for suffix in ("ings", "ing", "ies", "es", "s", "ed", "ly"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return word


def _words(text: str) -> List[str]:
    return [_stem(w) for w in re.findall(r"[a-zA-Z]{3,}", (text or "").lower()) if w.lower() not in _STOP]


def _profile(definition: Dict[str, Any]) -> Dict[str, float]:
    """word -> how strongly it says "this is my job": routing keywords 3, capabilities and role 2."""
    weights: Dict[str, float] = {}
    for phrase in definition.get("routing_keywords") or []:
        for w in _words(phrase):
            weights[w] = max(weights.get(w, 0), 3.0)
    for cap in definition.get("capabilities") or []:
        for w in _words(str(cap).replace("_", " ")):
            weights[w] = max(weights.get(w, 0), 2.0)
    for w in _words(definition.get("role", "")):
        weights[w] = max(weights.get(w, 0), 2.0)
    return weights


def rank_agents(text: str) -> List[Dict[str, Any]]:
    """Every agent that matches the task at all, best first, with the reasons."""
    from backend.app.agents.registry import global_agent_registry
    from backend.app.tools.triggers import TRIGGERS
    definitions = {k: v for k, v in global_agent_registry.definitions.items() if k != "maya"}
    profiles = {k: _profile(v) for k, v in definitions.items()}
    # How many agents share a word: shared words say little about who should do the work.
    frequency = Counter(w for p in profiles.values() for w in p)
    owners: Dict[str, List[str]] = {}
    for key, d in definitions.items():
        for tool in d.get("tools") or []:
            owners.setdefault(tool, []).append(key)

    task_words = set(_words(text))
    ranked = []
    for key, d in definitions.items():
        score, reasons = 0.0, []
        for w in sorted(task_words):
            base = profiles[key].get(w)
            if not base:
                continue
            share = 1.0 if frequency[w] <= 2 else 0.5 if frequency[w] <= 4 else 0.0
            if share:
                score += base * share
                reasons.append(w)
        for tool in d.get("tools") or []:
            patterns = TRIGGERS.get(tool, ())
            if patterns and any(re.search(p, text, re.I) for p in patterns):
                score += 6.0 / len(owners.get(tool, [key]))      # a tool only this agent has is the strongest sign
                reasons.append(tool.replace("_", " "))
        if score > 0:
            ranked.append({"agent_key": key, "name": d.get("name", key.capitalize()), "role": d.get("role", ""), "score": round(score, 2), "reasons": reasons})
    return sorted(ranked, key=lambda r: -r["score"])


def suggest_assignee(text: str) -> Optional[Dict[str, Any]]:
    """The agent a task clearly belongs to, or None when it is unclear (the task is then left unassigned)."""
    ranked = rank_agents(text)
    if not ranked:
        return None
    best = ranked[0]
    runner_up = ranked[1]["score"] if len(ranked) > 1 else 0.0
    if best["score"] < MIN_SCORE or best["score"] < LEAD_FACTOR * runner_up:
        return None
    return best
