"""Live run events (what the pipeline is doing right now) and the catalog of agents, departments and tools."""
import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder

from backend.app.catalog import build_catalog
from backend.app.events.run_events import hub
from backend.app.security.dependencies import Principal, current_principal

logger = logging.getLogger(__name__)

runs_router = APIRouter(tags=["Runs"])
runs_ws_router = APIRouter(tags=["Runs WebSocket"])

HEARTBEAT_SECONDS = 20


@runs_router.get("/catalog")
def catalog():
    """Agents, departments and tools, built from the agent files and the tool registry."""
    return build_catalog()


@runs_router.get("/runs")
def list_runs(limit: int = Query(20, ge=1, le=100), principal: Principal = Depends(current_principal)):
    """The caller's recent runs, newest first."""
    return {"runs": hub.recent_runs(principal.user_id, limit)}


@runs_router.get("/runs/{run_id}/events")
def run_events(run_id: str, after: int = Query(0, ge=0), principal: Principal = Depends(current_principal)):
    """Replay the events of one of the caller's runs. Another user's run is indistinguishable from a missing one."""
    events = hub.events_for(run_id, principal.user_id, after)
    if events is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return {"run_id": run_id, "events": events}


@runs_ws_router.websocket("/ws/runs")
async def runs_socket(websocket: WebSocket):
    """Push the caller's run events as they happen. Only events of runs the caller owns are ever sent."""
    try:
        principal: Optional[Principal] = current_principal(websocket)
    except HTTPException:
        await websocket.close(code=4401)
        return
    await websocket.accept()
    queue = hub.subscribe(principal.user_id)
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_SECONDS)
                await websocket.send_json(jsonable_encoder(event))
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "heartbeat"})
    except (WebSocketDisconnect, RuntimeError):
        pass
    except Exception as exc:  # noqa: BLE001
        logger.warning("runs socket closed: %s", exc)
    finally:
        hub.unsubscribe(principal.user_id, queue)
