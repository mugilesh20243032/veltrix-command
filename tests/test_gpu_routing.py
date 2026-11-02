import pytest
import asyncio
from backend.app.agents.registry import global_agent_registry
from backend.app.agents.graph import langgraph_agentic_workflow
from backend.app.knowledge.manager import global_knowledge_manager
from backend.app.sessions import global_session_manager

@pytest.fixture(scope="module", autouse=True)
def setup_definitions():
    global_agent_registry.load_definitions()

@pytest.mark.asyncio
async def test_case_1_hi_maya_check_current_gpu_status():
    """1. 'Hi Maya, can you check the current GPU status?' -> Maya recommends Byte -> User confirms -> Byte executes telemetry"""
    session_id = "test_gpu_flow_1"
    global_session_manager.reset_session(session_id)

    # Turn 1: Maya recommends Byte and presents pending recommendation
    state1 = await langgraph_agentic_workflow.ainvoke({
        "session_id": session_id,
        "user_input": "Hi Maya, can you check the current GPU status?",
        "current_agent": "maya"
    })
    assert state1["intent"] == "SPECIALIST_RECOMMENDATION"
    assert state1["current_agent"] == "maya"
    recs = state1.get("recommended_agents", [])
    assert any(r.get("agent_key") == "byte" for r in recs), "Expected Byte in recommended agents"
    assert "byte is the specialist" in state1.get("agent_response", "").lower()

    # Pending handoff must exist on server
    pending = global_session_manager.get_pending_handoff(session_id)
    assert pending is not None, "Expected pending handoff to be created"
    assert pending.target_agent == "byte"
    assert "GPU status" in pending.original_user_request

    # Turn 2: User confirms "Connect me to Byte." -> Byte accepts, inherits task, executes telemetry
    state2 = await langgraph_agentic_workflow.ainvoke({
        "session_id": session_id,
        "user_input": "Connect me to Byte.",
        "current_agent": "maya"
    })
    assert state2["intent"] == "EXPLICIT_HANDOFF"
    assert state2["current_agent"] == "byte"
    assert "vram_quantization_analyzer" in state2.get("selected_tools", [])
    assert "vram_quantization_analyzer" in state2.get("tool_outputs", {})
    resp2 = state2.get("agent_response", "").lower()
    assert any(w in resp2 for w in ["byte", "gpu", "vram", "active", "temperature", "rtx"])

@pytest.mark.asyncio
async def test_case_2_how_much_vram_am_i_using_currently():
    """2. 'How much VRAM I am using currently?' when Byte is active -> Byte executes telemetry output"""
    session_id = "test_gpu_flow_2"
    global_session_manager.reset_session(session_id)

    # Set Byte as active specialist
    global_session_manager.set_active_agent(session_id, "byte")
    global_session_manager.create_specialist_session(session_id, "byte", "VRAM inspection", "Inspect VRAM")

    state = await langgraph_agentic_workflow.ainvoke({
        "session_id": session_id,
        "user_input": "How much VRAM I am using currently?",
        "current_agent": "byte"
    })
    assert state["current_agent"] == "byte"
    assert "vram_quantization_analyzer" in state.get("selected_tools", [])
    t_output = state.get("tool_outputs", {}).get("vram_quantization_analyzer", {})
    assert "vram_status" in t_output, "Expected vram_status in tool output"
    resp = state.get("agent_response", "").lower()
    assert "vram" in resp or "gb" in resp or "using" in resp

@pytest.mark.asyncio
async def test_case_3_what_are_the_latest_nvidia_gpu_releases():
    """3. 'What are the latest NVIDIA GPU releases?' -> Maya recommends Aria without stale data"""
    session_id = "test_gpu_flow_3"
    global_session_manager.reset_session(session_id)

    state = await langgraph_agentic_workflow.ainvoke({
        "session_id": session_id,
        "user_input": "What are the latest NVIDIA GPU releases?",
        "current_agent": "maya"
    })
    assert state["intent"] == "SPECIALIST_RECOMMENDATION"
    recs = state.get("recommended_agents", [])
    assert any(r.get("agent_key") == "aria" for r in recs)

@pytest.mark.asyncio
async def test_case_4_what_does_gpu_mean():
    """4. 'What does GPU mean?' -> Direct conceptual answer without hardware tool execution or card"""
    state = await langgraph_agentic_workflow.ainvoke({"user_input": "What does GPU mean?", "current_agent": "maya"})
    assert state["intent"] == "CONCEPTUAL_EXPLANATION"
    assert "vram_quantization_analyzer" not in state.get("selected_tools", [])
    assert "graphics processing unit" in state.get("agent_response", "").lower()

@pytest.mark.asyncio
async def test_case_5_what_is_vram():
    """5. 'What is VRAM?' -> Direct conceptual answer"""
    state = await langgraph_agentic_workflow.ainvoke({"user_input": "What is VRAM?", "current_agent": "maya"})
    assert state["intent"] == "CONCEPTUAL_EXPLANATION"
    assert "vram_quantization_analyzer" not in state.get("selected_tools", [])
    assert "video ram" in state.get("agent_response", "").lower()

@pytest.mark.asyncio
async def test_case_6_what_is_cuda():
    """6. 'What is CUDA?' -> Direct conceptual answer"""
    state = await langgraph_agentic_workflow.ainvoke({"user_input": "What is CUDA?", "current_agent": "maya"})
    assert state["intent"] == "CONCEPTUAL_EXPLANATION"
    assert "nvidia" in state.get("agent_response", "").lower() or "parallel" in state.get("agent_response", "").lower()

@pytest.mark.asyncio
async def test_case_7_get_back_to_maya():
    """7. 'Get back to Maya.' -> Existing return to Maya behavior intact with debrief"""
    session_id = "test_return_flow"
    global_session_manager.reset_session(session_id)
    global_session_manager.set_active_agent(session_id, "byte")
    global_session_manager.create_specialist_session(session_id, "byte", "Inspect GPU", "Inspect GPU")

    state = await langgraph_agentic_workflow.ainvoke({
        "session_id": session_id,
        "user_input": "Get back to Maya.",
        "current_agent": "byte"
    })
    assert state["intent"] == "RETURN_TO_MAYA"
    assert state["target_agent"] == "maya"
    assert state["current_agent"] == "maya"

@pytest.mark.asyncio
async def test_case_8_research_latest_nvidia_gpu_releases():
    """8. 'Research the latest NVIDIA GPU releases.' -> Maya recommends Aria for research"""
    session_id = "test_research_rec"
    global_session_manager.reset_session(session_id)

    state = await langgraph_agentic_workflow.ainvoke({
        "session_id": session_id,
        "user_input": "Research the latest NVIDIA GPU releases.",
        "current_agent": "maya"
    })
    assert state["intent"] == "SPECIALIST_RECOMMENDATION"
    assert any(r.get("agent_key") == "aria" for r in state.get("recommended_agents", []))

@pytest.mark.asyncio
async def test_case_9_check_my_current_gpu():
    """9. 'Check my current GPU.' -> Maya recommends Byte -> User accepts -> Byte runs local telemetry"""
    session_id = "test_gpu_check_flow"
    global_session_manager.reset_session(session_id)

    state1 = await langgraph_agentic_workflow.ainvoke({
        "session_id": session_id,
        "user_input": "Check my current GPU.",
        "current_agent": "maya"
    })
    assert state1["intent"] == "SPECIALIST_RECOMMENDATION"

    state2 = await langgraph_agentic_workflow.ainvoke({
        "session_id": session_id,
        "user_input": "Connect me to Byte.",
        "current_agent": "maya"
    })
    assert state2["current_agent"] == "byte"
    assert "vram_quantization_analyzer" in state2.get("selected_tools", [])

@pytest.mark.asyncio
async def test_case_10_what_is_the_latest_nvidia_gpu():
    """10. 'What is the latest NVIDIA GPU?' -> External research recommendation, not local telemetry"""
    assert global_knowledge_manager.is_temporal_query("What is the latest NVIDIA GPU?")
    session_id = "test_latest_rec"
    global_session_manager.reset_session(session_id)

    state = await langgraph_agentic_workflow.ainvoke({
        "session_id": session_id,
        "user_input": "What is the latest NVIDIA GPU?",
        "current_agent": "maya"
    })
    assert state["intent"] == "SPECIALIST_RECOMMENDATION"
