"""Operations tools: they act on the platform's real state (tasks, sessions, goals)."""
import asyncio
import re
from datetime import datetime, timezone
from typing import Any, Dict, List

from sqlmodel import select

from backend.app.events import run_events
from backend.app.tools.impl._common import ToolNeedsInput, ToolUnavailable

TASK_ID = re.compile(r"\bTASK-\d{3,}\b", re.I)


def _db():
    from backend.app.main import get_db_session
    return get_db_session()


def _owner() -> str:
    ctx = run_events.current_run()
    return ctx.user_id if ctx else "local"


# ── tasks ────────────────────────────────────────────────────────────────────────────────────────────────────

async def task_dispatcher(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    from backend.app.agents.registry import global_agent_registry
    from backend.app.tasks.manager import global_task_manager
    text = re.sub(r"^(please\s+)?(create|add|dispatch|queue|new)\s+(a\s+)?(new\s+)?task\s*(to|for|:)?\s*", "", query.strip(), flags=re.I).strip()
    if len(text.split()) < 3:
        raise ToolNeedsInput("Describe the task in a sentence (what needs doing).")
    assignee, how, why = None, "none", ""
    m = re.search(r"\b(?:assign(?:ed)?(?: it)? to|for)\s+([A-Za-z]+)\b", text, re.I)
    if m:
        named = m.group(1).lower()
        if named in global_agent_registry.definitions:
            assignee = named
        else:                                        # a display name such as "Devon" for the dev agent
            found = global_agent_registry.find_agent_by_name_or_alias(m.group(1))
            assignee = found if found and found != "maya" else None
        if assignee:
            how = "named"
    if not assignee:
        # Nobody was named: if the task clearly belongs to one agent's designation, give it to that agent.
        from backend.app.tools.assignment import suggest_assignee
        match = suggest_assignee(text)
        if match:
            assignee, how = match["agent_key"], "designation"
            why = f"{match['name']} ({match['role']}) fits this task: {', '.join(match['reasons'][:4])}."
    title = re.sub(r"\s+", " ", text)[:80]
    try:
        with _db() as session:
            task = await global_task_manager.create_task(session, title=title, description=text, created_by=agent_key, assigned_to=assignee, user_id=_owner())
            result = {"task_id": task.task_id, "title": task.title, "task_status": task.status, "assigned_to": task.assigned_to}
    except Exception as exc:  # noqa: BLE001
        raise ToolUnavailable(f"The task could not be saved: {exc}") from exc
    if how == "designation":
        note = f"Task created in the task centre and assigned by designation. {why} Name another agent in the request to choose someone else."
    elif how == "named":
        note = "Task created in the task centre and assigned to the agent you named."
    else:
        note = "Task created in the task centre. No agent was named and none clearly fits, so it is unassigned."
    return {"status": "success", "tool": tool_name, **result, "assignment": how, "assignment_reason": why or None, "note": note}


async def task_repair(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    from backend.app.models.entities import Task
    from backend.app.recovery.phoenix_engine import global_phoenix_engine
    m = TASK_ID.search(query)
    if not m:
        raise ToolNeedsInput("Which task should Phoenix recover? Give its id, like TASK-004.")
    task_id = m.group(0).upper()
    with _db() as session:
        task = session.exec(select(Task).where(Task.task_id == task_id, Task.user_id == _owner())).first()     # another user's task does not exist for this caller
        if not task:
            return {"status": "error", "tool": tool_name, "error": f"No task {task_id} exists."}
        if task.status not in ("FAILED", "BLOCKED", "RECOVERING", "IN_PROGRESS", "WAITING"):
            return {"status": "success", "tool": tool_name, "task_id": task_id, "action": "none",
                    "note": f"{task_id} is {task.status}; recovery only applies to failed or stuck tasks."}
        before = task.retry_count
        outcome = await global_phoenix_engine.handle_task_failure(session, task_id, task.error or "Recovery requested by user", task.assigned_to or agent_key)
    return {"status": "success", "tool": tool_name, "task_id": task_id, "previous_retry_count": before, "recovery": outcome}


# ── sessions (approval required) ─────────────────────────────────────────────────────────────────────────────

def _session_id() -> str:
    ctx = run_events.current_run()
    if not ctx or not ctx.session_id:
        raise ToolNeedsInput("There is no active conversation session to act on.")
    return ctx.session_id


async def context_reset(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    from backend.app.sessions.manager import global_session_manager
    session_id = _session_id()
    await asyncio.to_thread(global_session_manager.reset_session, session_id)
    return {"status": "success", "tool": tool_name, "session_id": session_id, "reset": True,
            "note": "Conversation history, pending handoffs and specialist sessions for this session were cleared."}


async def agent_restart(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    from backend.app.agents.registry import global_agent_registry
    from backend.app.sessions.manager import global_session_manager
    session_id = _session_id()
    named = next((w.lower() for w in re.findall(r"[A-Za-z]+", query) if w.lower() in global_agent_registry.definitions and w.lower() != "maya"), agent_key)
    ended = await asyncio.to_thread(global_session_manager.end_specialist_session, session_id, named)
    return {"status": "success", "tool": tool_name, "agent": named, "session_id": session_id, "restarted": ended,
            "note": f"{named}'s working session was ended; it starts fresh on the next request." if ended
                    else f"{named} had no active session in this conversation, so nothing needed restarting."}


# ── goals (OKRs) ─────────────────────────────────────────────────────────────────────────────────────────────

def _avg(krs: List[Dict[str, Any]]) -> int:
    return round(sum(k["progress"] for k in krs) / len(krs)) if krs else 0


def _view(index: int, obj) -> Dict[str, Any]:
    return {"number": index, "title": obj.title, "progress_pct": _avg(obj.key_results),
            "key_results": [{"number": i + 1, "text": k["text"], "progress_pct": k["progress"]} for i, k in enumerate(obj.key_results)]}


async def okr_tracker(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    from backend.app.models.entities import Objective
    owner = _owner()
    text = query.strip()
    add = re.match(r"^(?:please\s+)?(?:add|new|create|set)\s+(?:an?\s+)?(?:objective|okr|goal)\s*[:\-]?\s*(.+)$", text, re.I | re.S)
    upd = re.search(r"update\s+(?:objective|okr|goal)\s+(\d+)\s+(?:kr|key result)\s*(\d+)\s*(?:to|=|:)?\s*(\d{1,3})\s*%?", text, re.I)
    with _db() as session:
        if add:
            parts = [p.strip() for p in add.group(1).split("|") if p.strip()]
            if len(parts) < 2:
                raise ToolNeedsInput("Write it as: add objective: <objective> | <key result 1> | <key result 2>")
            session.add(Objective(owner=owner, title=parts[0][:200], key_results=[{"text": p[:200], "progress": 0} for p in parts[1:8]]))
            session.commit()
            action = "added"
        elif upd:
            n, k, pct = int(upd.group(1)), int(upd.group(2)), int(upd.group(3))
            rows = session.exec(select(Objective).where(Objective.owner == owner).order_by(Objective.created_at)).all()
            if not (1 <= n <= len(rows)) or not (1 <= k <= len(rows[n - 1].key_results)):
                raise ToolNeedsInput(f"There is no objective {n} with key result {k}. List them first.")
            if not 0 <= pct <= 100:
                raise ToolNeedsInput("Progress must be between 0 and 100.")
            obj = rows[n - 1]
            krs = [dict(x) for x in obj.key_results]
            krs[k - 1]["progress"] = pct
            obj.key_results, obj.updated_at = krs, datetime.now(timezone.utc)
            session.add(obj)
            session.commit()
            action = "updated"
        else:
            action = "listed"
        rows = session.exec(select(Objective).where(Objective.owner == owner).order_by(Objective.created_at)).all()
        objectives = [_view(i + 1, o) for i, o in enumerate(rows)]
    note = "" if objectives else "No objectives yet. Add one: 'add objective: Grow signups | Reach 500 users | Publish 4 posts'."
    return {"status": "success", "tool": tool_name, "action": action, "objectives": objectives, "note": note,
            "usage": "add objective: <title> | <KR> | <KR>   ·   update objective <n> kr <m> <percent>"}
