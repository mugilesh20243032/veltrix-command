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


# ── jobs that belong to someone else ──────────────────────────────────────────────────────────────────────────

# Read-only readings anyone may be asked about in passing; they are not redirected.
_NOT_REDIRECTED = {"system_telemetry", "event_listener", "node_health_checker"}
_CONCEPTUAL = re.compile(r"^\s*(?:what\s+(?:is|are|does)|explain|how\s+does|why\s+(?:is|do|does)|define|tell\s+me\s+about)\b", re.I)
_DESTRUCTIVE_COMMAND = re.compile(
    r"^\s*(?:(?:please|now|can\s+you|could\s+you|just)\s+)*(?:shut\s*down|power\s*off|reboot|wipe|erase|format|uninstall|kill|terminate|delete|drop)\b", re.I)
_SHELL_LIKE = {"system_shell", "pipeline_executor", "ast_code_sandbox"}


def out_of_role_reply(agent_key: str, message: str) -> Optional[str]:
    """An honest answer to a request the agent has no tool for.

    Found in testing: asked to "scan svc/ for secrets", a health-monitoring agent said "I will scan the directory", and asked to
    "shut down the machine" it said "I will proceed with the shutdown". It had no scanner and no shutdown ability, and nothing ran.
    When the request matches another agent's tool, say whose job it is; when it is a destructive command nobody here can run, say so.
    Returns None when the agent can handle the request itself (the normal pipeline takes over)."""
    from backend.app.agents.registry import global_agent_registry
    from backend.app.tools.registry import get_spec, triggered_tools
    from backend.app.tools.triggers import TRIGGERS
    d = global_agent_registry.get_agent_definition(agent_key)
    text = (message or "").strip()
    if not d or not text or _CONCEPTUAL.search(text):
        return None
    own = list(d.get("tools") or [])
    if triggered_tools(text, own):
        return None                                           # one of its own tools fits: let it run
    for tool, patterns in TRIGGERS.items():
        if tool in own or tool in _NOT_REDIRECTED or not any(re.search(p, text, re.I) for p in patterns):
            continue
        owners = [v for k, v in global_agent_registry.definitions.items()
                  if k not in (agent_key, "maya") and tool in (v.get("tools") or [])]
        spec = get_spec(tool)
        if owners and spec:
            names = _join([v.get("name", "") for v in owners[:3]])
            return (f"That's a job for {names} ({spec.label}). I don't have that tool, so I can't do it here and nothing was run. "
                    f"Say \"connect me to {owners[0].get('name', '')}\" and ask again.")
    if _DESTRUCTIVE_COMMAND.search(text) and not (set(own) & _SHELL_LIKE):
        caps = _join([str(c).replace("_", " ") for c in d.get("capabilities") or []])
        return ("I can't do that: I have no tool that shuts down, deletes or changes anything on the machine, and nothing was run." +
                (f" What I can do is {caps}." if caps else ""))
    return None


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
