import pytest
from sqlmodel import Session, SQLModel, create_engine
from backend.app.recovery.phoenix_engine import PhoenixRecoveryEngine
from backend.app.tasks.manager import TaskManager

@pytest.mark.asyncio
async def test_phoenix_multi_strategy_recovery():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)

    task_mgr = TaskManager()
    phoenix = PhoenixRecoveryEngine()

    with Session(engine) as session:
        task = await task_mgr.create_task(session=session, title="Failing Task", description="Testing recovery", assigned_to="arjun")

        # Retry 1: RETRY
        res1 = await phoenix.handle_task_failure(session, task.task_id, "Connection Timeout", "arjun")
        assert res1["status"] == "RECOVERING"
        assert res1["strategy"] == "RETRY"

        # Retry 2: RESET_CONTEXT
        res2 = await phoenix.handle_task_failure(session, task.task_id, "Memory Error", "arjun")
        assert res2["status"] == "RECOVERING"
        assert res2["strategy"] == "RESET_CONTEXT"

        # Retry 3: REPROMPT
        res3 = await phoenix.handle_task_failure(session, task.task_id, "Malformed Output", "arjun")
        assert res3["status"] == "RECOVERING"
        assert res3["strategy"] == "REPROMPT"

        # Retry 4: ESCALATE
        res4 = await phoenix.handle_task_failure(session, task.task_id, "Persistent Failure", "arjun")
        assert res4["status"] == "ESCALATED"
