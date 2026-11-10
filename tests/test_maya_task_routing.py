"""Task creation is Maya's own job; it must not be mistaken for a request about the task's subject."""
import pytest

from backend.app.agents.graph import TASK_REQUEST


@pytest.mark.parametrize("sentence", [
    "Create a task to audit the login flow, assign to shield", "create task: write release notes", "Please add a new task for the backup check",
    "Make a to-do to renew the domain", "can you queue another task for tomorrow", "New task: fix the footer", "Remind me to call the bank",
    "open a ticket for the broken export", "set up a task to rotate the keys",
])
def test_these_are_requests_to_record_a_task(sentence):
    assert TASK_REQUEST.search(sentence.lower())


@pytest.mark.parametrize("sentence", [
    "What tasks are running right now?", "Show me my tasks", "How do I audit the login flow?", "Tell me about task management",
    "Who handles security audits?", "The task failed, please fix it", "Check GPU status",
])
def test_these_are_not(sentence):
    assert not TASK_REQUEST.search(sentence.lower())
