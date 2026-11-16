"""Answers to "who are you / what do you do", built from the agent's own definition and its real tools.

A small model asked "what do you monitor?" answers from whatever is in its context. In testing, Atlas (system health) described
"AI model releases and geopolitical indicators" because the platform event log, full of other agents' background chatter, was in
front of it. The question has one right answer and it is written down in the agent's definition, so it is answered from there:
no model call, no tools, nothing to drift.
"""
import re
from typing import Optional

# "who are you", "what do you monitor", "Hi Atlas, what can you do?" ... but not "what do you think about X".
_IDENTITY = re.compile(
    r"\b(?:who\s+are\s+you|what\s+are\s+you|introduce\s+yourself|tell\s+me\s+about\s+yourself|"
    r"what(?:'s|\s+is)\s+your\s+(?:role|job|specialt(?:y|ies)|speciali[sz]ation|purpose)|"
    r"what\s+(?:do|can|will|are)\s+you\s+(?:do|monitor|handle|cover|track|manage|offer|specialis[ez]e?\s+in|help(?:\s+(?:me\s+)?with)?|good\s+at|able\s+to\s+do)|"
    r"how\s+can\s+you\s+help(?:\s+me)?|what\s+can\s+i\s+ask\s+you)\b", re.I)
MAX_WORDS = 14      # a long message that merely contains these words is a real task, not an introduction request


def is_identity_question(message: str) -> bool:
    text = (message or "").strip()
    return bool(text) and len(text.split()) <= MAX_WORDS and bool(_IDENTITY.search(text))


def _join(items) -> str:
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _short(description: str, limit: int = 90) -> str:
    first = re.split(r"(?<=[.!?])\s", (description or "").strip(), maxsplit=1)[0].rstrip(".")
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "..."


def identity_reply(agent_key: str) -> Optional[str]:
    from backend.app.agents.registry import global_agent_registry
    from backend.app.tools.registry import get_spec
    d = global_agent_registry.get_agent_definition(agent_key)
    if not d:
        return None
    name, role = d.get("name", agent_key.capitalize()), d.get("role", "specialist")
    caps = [str(c).replace("_", " ") for c in d.get("capabilities") or []]
    parts = [f"I'm {name}, the {role}."]
    if caps:
        parts.append(f"My focus is {_join(caps)}.")
    tools = [get_spec(t) for t in d.get("tools") or []]
    tools = [t for t in tools if t]
    if tools:
        # Some descriptions are written for the tool selector ("Use when ..."); those are not a description for the user.
        listing = "; ".join(t.label if t.description.startswith("Use") else f"{t.label} ({_short(t.description)})" for t in tools)
        parts.append(f"I work with {len(tools)} tool{'s' if len(tools) != 1 else ''}: {listing}.")
    else:
        parts.append("I answer from my own knowledge; I have no tools to run.")
    parts.append("Ask me about any of that, and for anything outside it I'll point you to the right specialist.")
    return " ".join(parts)
