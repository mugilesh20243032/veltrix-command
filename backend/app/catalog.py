"""
The catalog: every agent, department and tool as the running system knows them.

It is built from the agent YAML files and the tool registry, so the UI never keeps its own copy. Adding an agent
means adding one YAML file; adding a tool means adding one registry entry.
"""
from typing import Any, Dict, List

from backend.app.agents.registry import global_agent_registry
from backend.app.tools.registry import READY, UNAVAILABLE, all_specs, get_spec
from backend.app.verification import store as verification

# Presentation of each department. Departments themselves come from the agent files; this only adds a colour
# and display order, and falls back gracefully for a department that is not listed.
DEPARTMENT_META: Dict[str, Dict[str, Any]] = {
    "Central Operations": {"color": "#ff2d95", "order": 0},
    "AI / Technology": {"color": "#fcee09", "order": 1},
    "Engineering": {"color": "#ff8a1f", "order": 2},
    "Business / Economics": {"color": "#00f0ff", "order": 3},
    "Creative": {"color": "#00ff9c", "order": 4},
    "World Intelligence": {"color": "#1fe0c0", "order": 5},
    "Meta Intelligence": {"color": "#b26bff", "order": 6},
    "Knowledge": {"color": "#4d7cff", "order": 7},
}
_FALLBACK_COLORS = ["#fcee09", "#00f0ff", "#ff2d95", "#00ff9c", "#ff8a1f", "#4d7cff", "#b26bff", "#1fe0c0"]


def _tool_entry(name: str) -> Dict[str, Any]:
    spec = get_spec(name)
    if spec is None:
        return {"name": name, "label": name, "status": UNAVAILABLE, "kind": "read",
                "reason": "This tool is not registered."}
    return {"name": spec.name, "label": spec.label, "description": spec.description, "category": spec.category,
            "kind": spec.kind, "status": spec.status, "reason": spec.reason, "needs_approval": spec.needs_approval}


def build_catalog() -> Dict[str, Any]:
    agents: List[Dict[str, Any]] = []
    for key, definition in global_agent_registry.definitions.items():
        tools = [_tool_entry(t) for t in (definition.get("tools") or [])]
        ready = [t for t in tools if t["status"] == READY]
        agents.append({
            "key": key,
            "name": definition.get("name", key.capitalize()),
            "role": definition.get("role", ""),
            "department": definition.get("department", "General"),
            "personality": definition.get("personality", ""),
            "tools": tools,
            "ready_tool_count": len(ready),
            "tool_count": len(tools),
            "fully_equipped": bool(tools) and len(ready) == len(tools),
            "presentation": definition.get("presentation") or {},
        })
    agents.sort(key=lambda a: (DEPARTMENT_META.get(a["department"], {}).get("order", 99), a["name"]))

    names = sorted({a["department"] for a in agents},
                   key=lambda d: (DEPARTMENT_META.get(d, {}).get("order", 99), d))
    departments = []
    for index, name in enumerate(names):
        members = [a for a in agents if a["department"] == name]
        status = verification.department_status(name)
        departments.append({
            "name": name,
            "color": DEPARTMENT_META.get(name, {}).get("color") or _FALLBACK_COLORS[index % len(_FALLBACK_COLORS)],
            "agent_count": len(members),
            "agents": [a["key"] for a in members],
            "ready_tool_count": sum(a["ready_tool_count"] for a in members),
            "tool_count": sum(a["tool_count"] for a in members),
            # True only when the latest task-suite run passed AND still describes the current agents, tools and model.
            "verified": status["verified"],
            "verification": status,
        })

    return {
        "agents": agents,
        "departments": departments,
        "tools": [_tool_entry(s.name) for s in all_specs()],
    }
