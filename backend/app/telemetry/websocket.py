import logging
import asyncio
import json
from typing import List
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from backend.app.services.llm_provider import global_llm_provider
from backend.app.events.bus import global_event_bus

logger = logging.getLogger(__name__)

telemetry_ws_router = APIRouter(tags=["Telemetry WebSocket"])

class TelemetryConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info(f"WebSocket client connected. Total active: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
            logger.info("WebSocket client disconnected.")

    async def broadcast(self, message: dict):
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception as e:
                logger.error(f"Error broadcasting to WebSocket client: {e}")

global_telemetry_ws_manager = TelemetryConnectionManager()

@telemetry_ws_router.websocket("/ws/telemetry")
async def websocket_telemetry_endpoint(websocket: WebSocket):
    await global_telemetry_ws_manager.connect(websocket)
    try:
        while True:
            # Gather telemetry + recent events
            telemetry = global_llm_provider.get_telemetry()
            recent_events = [e.dict() for e in global_event_bus.history[-5:]]
            
            payload = {
                "telemetry": telemetry,
                "recent_events": recent_events,
                "active_connections": len(global_telemetry_ws_manager.active_connections)
            }
            await websocket.send_json(jsonable_encoder(payload))
            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        global_telemetry_ws_manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"WebSocket connection error: {e}")
        global_telemetry_ws_manager.disconnect(websocket)
