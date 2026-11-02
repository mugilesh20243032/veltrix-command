import pytest
import asyncio
from backend.app.voice.stt_corrector import global_stt_corrector
from backend.app.agents.graph import langgraph_agentic_workflow
from backend.app.agents.registry import global_agent_registry

@pytest.fixture(autouse=True)
def setup_registry():
    global_agent_registry.load_definitions()

def test_stt_technical_normalization():
    """Verifies technical AI and hardware terms are safely corrected while preserving raw text."""
    cases = [
        ("my LLM is using too much veeram", "my LLM is using too much VRAM"),
        ("my model needs 18 GB of v ram", "my model needs 18 GB of VRAM"),
        ("check my system run usage", "check my system RAM usage"),
        ("we should test el el em models", "we should test LLM models"),
        ("what is q four k m quantization", "what is Q4_K_M quantization"),
        ("how does faster whisper work", "how does Faster-Whisper work"),
        ("how to optimize k v cache", "how to optimize KV cache"),
    ]
    for raw, expected_norm in cases:
        res = global_stt_corrector.process_transcript(raw)
        assert res["raw_transcript"] == raw, f"raw_transcript must be preserved untouched for '{raw}'"
        assert res["normalized_transcript"] == expected_norm, f"Expected '{expected_norm}' but got '{res['normalized_transcript']}'"

def test_stt_contextual_agent_normalization():
    """Verifies agent names are normalized only during handoff commands and never corrupt normal sentences."""
    handoff_cases = [
        ("connect me to bite", "connect me to Byte"),
        ("connect me to arya", "connect me to Aria"),
        ("switch to terra", "switch to Tara"),
        ("talk to varan", "talk to Warren"),
        ("transfer to sheild", "transfer to Shield"),
        ("get back to maia", "get back to Maya"),
        ("put me through to 4ge", "put me through to Forge"),
    ]
    for raw, expected_norm in handoff_cases:
        res = global_stt_corrector.process_transcript(raw)
        assert res["raw_transcript"] == raw
        assert res["normalized_transcript"] == expected_norm, f"Expected '{expected_norm}' but got '{res['normalized_transcript']}'"

    # Strict Safety Non-Handoff Contexts
    safe_cases = [
        ("I got bitten by a dog", "I got bitten by a dog"),
        ("my project code is blue Orbit 555", "my project code is blue Orbit 555"),
        ("my project is called Orbit", "my project is called Orbit"),
        ("my python script processes byte buffers", "my python script processes byte buffers"),
        ("LLM research papers are interesting", "LLM research papers are interesting"),
    ]
    for raw, expected_norm in safe_cases:
        res = global_stt_corrector.process_transcript(raw)
        assert res["raw_transcript"] == raw
        assert res["normalized_transcript"] == expected_norm, f"Expected unchanged '{expected_norm}' but got '{res['normalized_transcript']}'"

@pytest.mark.asyncio
async def test_stt_phase_9_full_matrix():
    """
    Tests the complete 12-case test matrix required by Maya Local STT implementation:
    1. 'connect me to bite' -> Byte
    2. 'connect me to arya' -> Aria
    3. 'my project code is blue Orbit 555' -> Maya (no Orbit handoff)
    4. 'what is my project code' -> exact session fact
    5. 'my LLM is using too much veeram' -> normalized VRAM
    6. 'my LLM is using 18 GB of system RAM' -> remains System RAM
    7. 'actually my LLM inference is slow' while Byte active -> Byte
    8. 'actually connect me to Aria' while Byte active -> Aria
    9. 'my project is called Orbit' -> no Orbit handoff
    10. 'LLM research papers are interesting' while Byte active -> Byte remains active
    11. 'what is VRAM' -> no unnecessary hardware telemetry
    12. 'my GPU is using too much VRAM' -> VRAM analyzer may execute
    """
    session_id = "test_phase_9_matrix"

    # Helper function simulating full STT pipeline -> LangGraph router
    async def process_voice_turn(raw_utterance: str, current_agent: str, history: list):
        stt_res = global_stt_corrector.process_transcript(raw_utterance)
        user_input = stt_res["normalized_transcript"]

        init_state = {
            "session_id": session_id,
            "user_input": user_input,
            "current_agent": current_agent,
            "target_agent": "maya",
            "intent": "RECOMMENDATION",
            "maya_intro": None,
            "agent_response": "",
            "tool_outputs": {},
            "maya_silent_audit": None,
            "recommended_agents": [],
            "conversation_history": history
        }
        final_state = await langgraph_agentic_workflow.ainvoke(init_state)
        return stt_res, final_state

    # 1. "connect me to bite" -> Byte
    stt1, state1 = await process_voice_turn("connect me to bite", "maya", [])
    assert stt1["normalized_transcript"] == "connect me to Byte"
    assert state1["intent"] == "EXPLICIT_HANDOFF"
    assert state1["current_agent"] == "byte"

    # 2. "connect me to arya" -> Aria
    stt2, state2 = await process_voice_turn("connect me to arya", "maya", [])
    assert stt2["normalized_transcript"] == "connect me to Aria"
    assert state2["intent"] == "EXPLICIT_HANDOFF"
    assert state2["current_agent"] == "aria"

    # 3. "my project code is blue Orbit 555" -> Maya (No Orbit handoff)
    stt3, state3 = await process_voice_turn("my project code is blue Orbit 555", "maya", [])
    assert stt3["normalized_transcript"] == "my project code is blue Orbit 555"
    assert state3["intent"] == "MAYA_DIRECT"
    assert state3["current_agent"] == "maya"

    # 4. "what is my project code" -> exact session fact
    history4 = [
        {"speaker": "User", "role": "user", "message": "my project code is blue Orbit 555"},
        {"speaker": "Maya", "role": "assistant", "message": "Got it! Your project code is blue Orbit 555."}
    ]
    stt4, state4 = await process_voice_turn("what is my project code", "maya", history4)
    assert state4["intent"] == "MAYA_DIRECT"
    assert state4["current_agent"] == "maya"

    # 5. "my LLM is using too much veeram" -> normalized VRAM
    stt5, state5 = await process_voice_turn("my LLM is using too much veeram", "byte", [])
    assert "VRAM" in stt5["normalized_transcript"]
    assert "veeram" not in stt5["normalized_transcript"].lower()
    assert state5["current_agent"] == "byte"

    # 6. "my LLM is using 18 GB of system RAM" -> remains System RAM
    stt6, state6 = await process_voice_turn("my LLM is using 18 GB of system RAM", "byte", [])
    assert "system RAM" in stt6["normalized_transcript"]
    assert state6["current_agent"] == "byte"
    assert "vram_quantization_analyzer" not in state6.get("selected_tools", [])

    # 7. "actually my LLM inference is slow" while Byte active -> Byte
    stt7, state7 = await process_voice_turn("actually my LLM inference is slow", "byte", [])
    assert state7["current_agent"] == "byte"
    assert state7["intent"] == "SUBAGENT_EXECUTION"

    # 8. "actually connect me to Aria" while Byte active -> Aria
    stt8, state8 = await process_voice_turn("actually connect me to Aria", "byte", [])
    assert state8["current_agent"] == "aria"
    assert state8["intent"] == "EXPLICIT_HANDOFF"

    # 9. "my project is called Orbit" -> no Orbit handoff
    stt9, state9 = await process_voice_turn("my project is called Orbit", "maya", [])
    assert state9["current_agent"] == "maya"
    assert state9["intent"] == "MAYA_DIRECT"

    # 10. "LLM research papers are interesting" while Byte active -> Byte remains active
    stt10, state10 = await process_voice_turn("LLM research papers are interesting", "byte", [])
    assert state10["current_agent"] == "byte"

    # 11. "what is VRAM" -> no unnecessary hardware telemetry unless requested
    stt11, state11 = await process_voice_turn("what is VRAM", "byte", [])
    assert state11["current_agent"] == "byte"
    assert "vram_quantization_analyzer" not in state11.get("selected_tools", [])

    # 12. "my GPU is using too much VRAM" -> VRAM analyzer allowed
    stt12, state12 = await process_voice_turn("my GPU is using too much VRAM", "byte", [])
    assert state12["current_agent"] == "byte"
    # When explicit GPU/VRAM hardware telemetry is requested, tool guard permits selection
    assert state12.get("intent") == "SUBAGENT_EXECUTION"
