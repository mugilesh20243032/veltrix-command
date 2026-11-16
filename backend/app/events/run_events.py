"""
Run events: a live, per-user record of what the pipeline is doing right now.

The pipeline (graph nodes, the agent runtime, the tool executor) calls ``emit`` from the real code path. Nothing
here guesses; if the code did not reach a line, no event exists for it. Events are:

  * kept per run (bounded) so a client can replay a run it joined late or reloaded the page during;
  * pushed to subscribers, but only to subscribers who own the run, so users never see each other's activity.

``emit`` is synchronous and safe to call anywhere. Outside a run it does nothing.

Event types (every event also carries ``run_id``, ``seq`` and ``ts``):
  run.started       agent, session_id, summary
  stage.entered     stage (classify | plan_tools | execute | format | audit), label
  agent.handoff     from, to, reason
  tool.started      call_id, tool, label, agent, input_summary
  tool.progress     call_id, tool, step, done, total, message
  tool.finished     call_id, tool, status (ok|error|unavailable|blocked|degraded), duration_ms, summary
  approval.requested / approval.resolved   (reserved; emitted once write tools need approval)
  run.finished      outcome (ok|error), duration_ms, agent
"""
import asyncio
import contextvars
import itertools
import logging
import re
import time
import uuid
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional, Tuple

logger = logging.getLogger(__name__)

MAX_RUNS = 200
MAX_EVENTS_PER_RUN = 500
SUBSCRIBER_QUEUE_SIZE = 500
_RUN_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


@dataclass(frozen=True)
class RunContext:
    run_id: str
    user_id: str
    session_id: Optional[str] = None
    approved: frozenset = frozenset()    # tool names the user approved for this run
    is_admin: bool = False               # the platform owner: may read platform-wide data such as the event log


_current: contextvars.ContextVar[Optional[RunContext]] = contextvars.ContextVar("veltrix_run", default=None)


def current_run() -> Optional[RunContext]:
    return _current.get()


def new_run_id() -> str:
    return f"run_{uuid.uuid4().hex[:16]}"


class RunEventHub:
    def __init__(self) -> None:
        self._events: "OrderedDict[str, List[dict]]" = OrderedDict()
        self._owners: Dict[str, str] = {}
        self._seq: Dict[str, "itertools.count[int]"] = {}
        # (owner, queue, loop the queue belongs to). Events may be emitted from any thread, so delivery is
        # always handed to the subscriber's own loop.
        self._subscribers: List[Tuple[str, "asyncio.Queue[dict]", asyncio.AbstractEventLoop]] = []

    # ── publishing ───────────────────────────────────────────────────────────────────────────────────────────
    def emit(self, event_type: str, **payload: Any) -> Optional[dict]:
        ctx = _current.get()
        if ctx is None:
            return None
        return self.emit_for(ctx, event_type, **payload)

    def emit_for(self, ctx: RunContext, event_type: str, **payload: Any) -> dict:
        events = self._events.get(ctx.run_id)
        if events is None:
            events = self._events[ctx.run_id] = []
            self._owners[ctx.run_id] = ctx.user_id
            self._seq[ctx.run_id] = itertools.count(1)
            while len(self._events) > MAX_RUNS:
                old, _ = self._events.popitem(last=False)
                self._owners.pop(old, None)
                self._seq.pop(old, None)
        event = {
            "run_id": ctx.run_id,
            "seq": next(self._seq[ctx.run_id]),
            "type": event_type,
            "ts": datetime.now(timezone.utc).isoformat(),
            **payload,
        }
        if len(events) < MAX_EVENTS_PER_RUN:
            events.append(event)
        for user_id, queue, loop in list(self._subscribers):
            if user_id != ctx.user_id:
                continue
            try:
                loop.call_soon_threadsafe(self._deliver, queue, event)
            except RuntimeError:  # the subscriber's loop is already closed
                pass
        return event

    @staticmethod
    def _deliver(queue: "asyncio.Queue[dict]", event: dict) -> None:
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            logger.warning("run event subscriber is too slow; dropped %s", event.get("type"))

    # ── reading ──────────────────────────────────────────────────────────────────────────────────────────────
    def events_for(self, run_id: str, user_id: str, after_seq: int = 0) -> Optional[List[dict]]:
        """Events of a run the user owns. None if the run is unknown or belongs to someone else."""
        if self._owners.get(run_id) != user_id:
            return None
        return [e for e in self._events.get(run_id, []) if e["seq"] > after_seq]

    def recent_runs(self, user_id: str, limit: int = 20) -> List[dict]:
        out: List[dict] = []
        for run_id in reversed(self._events):
            if self._owners.get(run_id) != user_id:
                continue
            events = self._events[run_id]
            started = next((e for e in events if e["type"] == "run.started"), None)
            finished = next((e for e in reversed(events) if e["type"] == "run.finished"), None)
            tools = [e for e in events if e["type"] == "tool.finished"]
            out.append({
                "run_id": run_id,
                "started_at": started["ts"] if started else None,
                "agent": (finished or started or {}).get("agent"),
                "summary": (started or {}).get("summary", ""),
                "outcome": finished["outcome"] if finished else "running",
                "duration_ms": finished.get("duration_ms") if finished else None,
                "tool_count": len(tools),
            })
            if len(out) >= limit:
                break
        return out

    # ── subscriptions ────────────────────────────────────────────────────────────────────────────────────────
    def subscribe(self, user_id: str) -> "asyncio.Queue[dict]":
        queue: "asyncio.Queue[dict]" = asyncio.Queue(maxsize=SUBSCRIBER_QUEUE_SIZE)
        self._subscribers.append((user_id, queue, asyncio.get_running_loop()))
        return queue

    def unsubscribe(self, user_id: str, queue: "asyncio.Queue[dict]") -> None:
        self._subscribers = [s for s in self._subscribers if s[1] is not queue]

    def clear(self) -> None:
        self._events.clear()
        self._owners.clear()
        self._seq.clear()
        self._subscribers = []


hub = RunEventHub()


def emit(event_type: str, **payload: Any) -> Optional[dict]:
    return hub.emit(event_type, **payload)


class RunHandle:
    """Yielded by run_scope. Set ``agent`` to the agent that answered before the scope closes."""

    def __init__(self, ctx: RunContext, agent: str) -> None:
        self.run_id = ctx.run_id
        self.agent = agent


@contextmanager
def run_scope(user_id: str, session_id: Optional[str] = None, run_id: Optional[str] = None,
              agent: str = "maya", summary: str = "", approved: Optional[List[str]] = None, is_admin: bool = False) -> Iterator[RunHandle]:
    """Open a run: sets the context, emits run.started, and always emits run.finished (ok or error)."""
    # A client may choose its run id (so it can subscribe before the request returns), but never one that is
    # malformed or that another user already owns.
    if not run_id or not _RUN_ID.match(run_id) or hub._owners.get(run_id, user_id) != user_id:
        run_id = new_run_id()
    ctx = RunContext(run_id=run_id, user_id=user_id, session_id=session_id, approved=frozenset(approved or []), is_admin=is_admin)
    handle = RunHandle(ctx, agent)
    token = _current.set(ctx)
    started = time.monotonic()
    hub.emit_for(ctx, "run.started", agent=agent, session_id=session_id, summary=summary[:200])
    outcome = "ok"
    try:
        yield handle
    except BaseException:
        outcome = "error"
        raise
    finally:
        hub.emit_for(ctx, "run.finished", outcome=outcome, agent=handle.agent,
                     duration_ms=int((time.monotonic() - started) * 1000))
        _current.reset(token)
