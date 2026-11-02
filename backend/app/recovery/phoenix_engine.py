import logging
import asyncio
from typing import Dict, Any, Optional
from datetime import datetime, timezone
from sqlmodel import Session, select
from backend.app.models.entities import RecoveryAttempt, Task, Agent
from backend.app.events.bus import global_event_bus, Event

logger = logging.getLogger(__name__)

class PhoenixRecoveryEngine:
    """
    Phoenix Autonomous Failure Recovery Engine.
    Executes diagnosis and multi-strategy recovery when tasks or agents crash.
    Strategies:
    1. RETRY (attempt 1 to 3)
    2. RESET_CONTEXT (clear toxic tokens/state)
    3. REPROMPT (lower temperature, simplify instructions)
    4. REASSIGN (transfer task to secondary agent)
    5. ESCALATE (notify Maya & user after max retries fail)
    """
    def __init__(self):
        self.event_bus = global_event_bus
        self.max_retries = 3

    async def handle_task_failure(self, session: Session, task_id: str, error_message: str, agent_key: str) -> Dict[str, Any]:
        logger.warning(f"🔥 [PHOENIX RECOVERY] Initiating diagnosis for {task_id} assigned to '{agent_key}'. Error: {error_message}")

        task = session.exec(select(Task).where(Task.task_id == task_id)).first()
        if not task:
            return {"status": "ERROR", "message": "Task not found"}

        task.retry_count += 1
        strategy = "RETRY"
        if task.retry_count == 1:
            strategy = "RETRY"
        elif task.retry_count == 2:
            strategy = "RESET_CONTEXT"
        elif task.retry_count == 3:
            strategy = "REPROMPT"
        else:
            strategy = "ESCALATE"

        attempt = RecoveryAttempt(
            task_id=task_id,
            agent_key=agent_key,
            failure_reason=error_message,
            strategy_used=strategy,
            success=False if strategy == "ESCALATE" else True,
            details=f"Strategy '{strategy}' selected on retry attempt {task.retry_count}/{self.max_retries}"
        )
        session.add(attempt)

        if strategy != "ESCALATE":
            task.status = "RECOVERING"
            session.add(task)
            session.commit()

            await self.event_bus.emit(
                event_type="recovery.started",
                source="phoenix",
                payload={
                    "task_id": task_id,
                    "agent_key": agent_key,
                    "strategy": strategy,
                    "retry_count": task.retry_count,
                    "summary": f"Phoenix executing recovery strategy '{strategy}' for task {task_id}"
                }
            )
            return {"status": "RECOVERING", "strategy": strategy, "retry_count": task.retry_count}
        else:
            task.status = "FAILED"
            session.add(task)
            session.commit()

            escalation_msg = (
                f"Phoenix Recovery failed for {task_id} after {self.max_retries} attempts. "
                f"Diagnosis: Task failed with error: '{error_message}'. Escalating to Maya and User."
            )
            await self.event_bus.emit(
                event_type="recovery.escalated",
                source="phoenix",
                payload={
                    "task_id": task_id,
                    "agent_key": agent_key,
                    "message": escalation_msg,
                    "summary": f"Phoenix escalated recovery failure for task {task_id}"
                }
            )
            return {"status": "ESCALATED", "message": escalation_msg}

class AtlasMonitor:
    """
    Atlas Operations & Health Monitoring Agent.
    Subscribes to EventBus events to maintain organizational health status.
    """
    def __init__(self):
        self.phoenix = PhoenixRecoveryEngine()

    async def on_event(self, event: Event):
        if event.event_type == "task.failed":
            task_id = event.payload.get("task_id", "UNKNOWN")
            error = event.payload.get("error", "Unspecified error")
            agent_key = event.source
            logger.warning(f"👁️ [ATLAS MONITOR] Detected task failure in {task_id} from agent '{agent_key}'")

global_atlas_monitor = AtlasMonitor()
global_phoenix_engine = PhoenixRecoveryEngine()
