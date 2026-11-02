import pytest
from backend.app.agents.registry import global_agent_registry
from backend.app.agents.graph import langgraph_agentic_workflow

@pytest.fixture(scope="module", autouse=True)
def setup_definitions():
    global_agent_registry.load_definitions()

@pytest.mark.parametrize("prompt,expected_agent", [
    ("connect me to Aria", "aria"),
    ("connect me to Arya", "aria"),
    ("connect me to Byte", "byte"),
    ("connect me to Bite", "byte"),
    ("connect me to Shield", "shield"),
    ("connect me to Sheild", "shield"),
    ("connect me to Warren", "warren"),
    ("connect me to Tara", "tara"),
    ("connect me to Forge", "forge"),
    ("connect me to 4ge", "forge"),
    ("talk to Aria", "aria"),
    ("I want to speak with Arya", "aria"),
    ("put me through to Forge", "forge"),
])
@pytest.mark.asyncio
async def test_mandatory_real_world_initial_handoffs(prompt, expected_agent):
    """Verifies fresh Maya session initial handoff for canonical and STT phonetic variants."""
    state = {
        "session_id": "test_fresh_session",
        "user_input": prompt,
        "current_agent": "maya",
        "target_agent": "maya",
        "intent": "MAYA_DIRECT",
        "conversation_history": []
    }
    result = await langgraph_agentic_workflow.ainvoke(state)
    assert result["target_agent"] == expected_agent, f"For prompt '{prompt}', expected {expected_agent}, got {result['target_agent']}"
    assert result["current_agent"] == expected_agent, f"For prompt '{prompt}', expected current_agent {expected_agent}, got {result['current_agent']}"
    assert result["intent"] == "EXPLICIT_HANDOFF"
