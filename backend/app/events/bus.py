import logging
import asyncio
from typing import Dict, List, Callable, Awaitable, Any
from datetime import datetime, timezone
from backend.app.models.entities import Event

logger = logging.getLogger(__name__)

EventHandler = Callable[[Event], Awaitable[None]]

class EventBus:
    """
    In-memory and Redis-backed Pub/Sub Event Bus for real-time operation tracing.
    """
    def __init__(self):
        self.subscribers: Dict[str, List[EventHandler]] = {}
        self.history: List[Event] = []

    def subscribe(self, event_type: str, handler: EventHandler):
        if event_type not in self.subscribers:
            self.subscribers[event_type] = []
        self.subscribers[event_type].append(handler)

    async def emit(self, event_type: str, source: str, payload: Dict[str, Any]) -> Event:
        event = Event(
            event_type=event_type,
            source=source,
            payload=payload,
            created_at=datetime.now(timezone.utc)
        )
        self.history.append(event)
        if len(self.history) > 1000:
            self.history = self.history[-1000:]
            
        logger.info(f"⚡ [EVENT:{event_type}] Source: {source} | {payload.get('summary', payload)}")

        # Notify exact subscribers & wildcard subscribers
        handlers = self.subscribers.get(event_type, []) + self.subscribers.get("*", [])
        for handler in handlers:
            try:
                if asyncio.iscoroutinefunction(handler):
                    await handler(event)
                else:
                    handler(event)
            except Exception as e:
                logger.error(f"Error executing event handler for {event_type}: {e}")

        return event

global_event_bus = EventBus()
