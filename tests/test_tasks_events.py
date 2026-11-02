import pytest
from sqlmodel import Session, SQLModel, create_engine
from backend.app.tasks.manager import TaskManager
from backend.app.events.bus import EventBus, Event

@pytest.mark.asyncio
async def test_task_manager_and_event_bus():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    
    event_bus = EventBus()
    received_events = []

    async def sample_handler(event: Event):
        received_events.append(event)

    event_bus.subscribe("task.created", sample_handler)

    task_mgr = TaskManager()
    task_mgr.event_bus = event_bus

    with Session(engine) as session:
        task = await task_mgr.create_task(
            session=session,
            title="Verify DB Migration",
            description="Test task creation and event bus",
            assigned_to="arjun"
        )
        assert task.task_id.startswith("TASK-")
        assert task.assigned_to == "arjun"
        assert len(received_events) == 1
        assert received_events[0].payload["task_id"] == task.task_id
