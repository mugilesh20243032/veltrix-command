import logging
import uuid
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
from sqlmodel import Session, select
from backend.app.models.entities import Task
from backend.app.events.bus import global_event_bus

logger = logging.getLogger(__name__)

class TaskManager:
    """
    Manages task lifecycles, states, priority, and dependency handling.
    """
    def __init__(self):
        self.event_bus = global_event_bus

    @staticmethod
    def _next_task_id(session: Session) -> str:
        """One counter for all users (task ids are globally unique). Counting rows would reuse an id after a delete."""
        highest = 0
        for existing in session.exec(select(Task.task_id)).all():
            try:
                highest = max(highest, int(str(existing).rsplit("-", 1)[-1]))
            except ValueError:
                continue
        return f"TASK-{highest + 1:03d}"

    async def create_task(
        self,
        session: Session,
        title: str,
        description: str,
        created_by: str = "user",
        assigned_to: Optional[str] = None,
        priority: int = 1,
        parent_task_id: Optional[str] = None,
        user_id: str = "local"
    ) -> Task:
        task_id = self._next_task_id(session)

        task = Task(
            task_id=task_id,
            title=title,
            description=description,
            created_by=created_by,
            assigned_to=assigned_to,
            status="QUEUED" if assigned_to else "CREATED",
            priority=priority,
            parent_task_id=parent_task_id,
            user_id=user_id,
            created_at=datetime.now(timezone.utc)
        )
        session.add(task)
        session.commit()
        session.refresh(task)

        await self.event_bus.emit(
            event_type="task.created",
            source=created_by,
            payload={
                "task_id": task.task_id,
                "title": title,
                "assigned_to": assigned_to,
                "status": task.status,
                "summary": f"Created task {task.task_id}: '{title}'"
            }
        )
        return task

    async def update_task_status(
        self,
        session: Session,
        task_id: str,
        status: str,
        result: Optional[str] = None,
        error: Optional[str] = None
    ) -> Optional[Task]:
        task = session.exec(select(Task).where(Task.task_id == task_id)).first()
        if not task:
            return None

        old_status = task.status
        task.status = status
        if status == "IN_PROGRESS" and not task.started_at:
            task.started_at = datetime.now(timezone.utc)
        elif status in ["COMPLETED", "FAILED", "CANCELLED"]:
            task.completed_at = datetime.now(timezone.utc)
            
        if result is not None:
            task.result = result
        if error is not None:
            task.error = error

        session.add(task)
        session.commit()
        session.refresh(task)

        event_type = f"task.{status.lower()}"
        await self.event_bus.emit(
            event_type=event_type,
            source=task.assigned_to or "system",
            payload={
                "task_id": task.task_id,
                "title": task.title,
                "old_status": old_status,
                "new_status": status,
                "result": result,
                "error": error,
                "summary": f"Task {task.task_id} transitioned to {status}"
            }
        )
        return task

    async def delete_task(self, session: Session, task_id: str, user_id: Optional[str] = None) -> bool:
        """user_id limits the delete to that user's task; None (internal callers) does not."""
        query = select(Task).where(Task.task_id == task_id)
        if user_id is not None:
            query = query.where(Task.user_id == user_id)
        task = session.exec(query).first()
        if not task:
            return False
        session.delete(task)
        session.commit()
        await self.event_bus.emit(
            event_type="task.deleted",
            source="user",
            payload={"task_id": task_id, "summary": f"Deleted task {task_id}"}
        )
        return True

    async def clear_all_tasks(self, session: Session, user_id: Optional[str] = None) -> int:
        """Clear the queue. With user_id, only that user's tasks; one user must never wipe another's."""
        query = select(Task)
        if user_id is not None:
            query = query.where(Task.user_id == user_id)
        tasks = session.exec(query).all()
        count = len(tasks)
        for task in tasks:
            session.delete(task)
        session.commit()
        await self.event_bus.emit(
            event_type="task.cleared_all",
            source="user",
            payload={"deleted_count": count, "summary": f"Cleared all {count} tasks from queue"}
        )
        return count

global_task_manager = TaskManager()
