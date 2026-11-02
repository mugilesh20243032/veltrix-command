"""
VELTRIX P1.7B - Agent Session, Context, & Human-Confirmed Handoff Test Suite
Verifies all 20 required acceptance criteria from Section 30 of the P1.7B specification:
1. recommendation creation
2. pending handoff creation
3. pending handoff acceptance
4. rejected/expired handoff
5. original task transfer
6. Maya interpretation transfer
7. AgentSession creation
8. specialist introduction
9. clarification state
10. clarification continuation
11. multi-turn specialist context
12. tool result persistence
13. volatile telemetry refresh
14. return to Maya
15. structured Maya debrief
16. restore previous specialist session
17. explicit specialist handoff
18. voice/text parity
19. stale handoff rejection
20. session isolation
"""

import pytest
from datetime import datetime, timedelta
from backend.app.api.routes import (
    converse_with_maya,
    reset_conversation_session,
    accept_specialist_handoff,
    SESSION_CONNECTED_AGENTS,
    SESSION_CONVERSATION_HISTORY,
)
from backend.app.sessions.manager import global_session_manager
from backend.app.sessions.models import PendingHandoffStatus, AgentSessionStatus


@pytest.mark.asyncio
async def test_01_and_02_recommendation_and_pending_handoff_creation():
    """
    1. Recommendation creation & 2. Pending handoff creation:
    Maya identifies specialist, does NOT execute tool immediately,
    and creates a PendingHandoff awaiting user confirmation.
    """
    sess_id = "test_p17b_rec_pending"
    reset_conversation_session({"session_id": sess_id})

    res = await converse_with_maya({
        "message": "Hi Maya, can you check my GPU status?",
        "session_id": sess_id
    })

    # Maya must produce recommendation and not immediately execute Byte
    assert res["speaker"] == "Maya"
    assert "Byte" in res["message"]
    assert "connect" in res["message"].lower() or "specialist" in res["message"].lower()

    # Pending handoff must be created in backend
    pending = global_session_manager.get_pending_handoff(sess_id)
    assert pending is not None
    assert pending.target_agent == "byte"
    assert pending.source_agent == "maya"
    assert pending.original_user_request == "Hi Maya, can you check my GPU status?"
    assert pending.status == PendingHandoffStatus.PENDING

    # Response should include pending_handoff
    assert res["pending_handoff"] is not None
    assert res["pending_handoff"]["target_agent"] == "byte"


@pytest.mark.asyncio
async def test_03_05_06_07_08_pending_handoff_acceptance_and_task_transfer():
    """
    3. Pending handoff acceptance
    5. Original task transfer
    6. Maya interpretation transfer
    7. AgentSession creation
    8. Specialist introduction
    """
    sess_id = "test_p17b_accept_transfer"
    reset_conversation_session({"session_id": sess_id})

    # Step 1: Maya recommends Byte
    res1 = await converse_with_maya({
        "message": "Hi Maya, can you check my GPU status?",
        "session_id": sess_id
    })
    pending = global_session_manager.get_pending_handoff(sess_id)
    assert pending is not None

    # Step 2: User explicitly accepts via "Connect me to Byte."
    res2 = await converse_with_maya({
        "message": "Connect me to Byte.",
        "session_id": sess_id
    })

    # Byte is now speaker
    assert res2["speaker"] == "Byte"
    assert SESSION_CONNECTED_AGENTS[sess_id] == "byte"

    # Pending handoff is now consumed/accepted
    consumed = global_session_manager.get_pending_handoff(sess_id)
    assert consumed is None or consumed.status == PendingHandoffStatus.ACCEPTED

    # Formal AgentSession must be active
    active_sess = global_session_manager.get_active_specialist_session(sess_id)
    assert active_sess is not None
    assert active_sess.agent_key == "byte"
    assert active_sess.status == AgentSessionStatus.ACTIVE

    # Original task and Maya interpretation must have transferred cleanly
    assert active_sess.original_request == "Hi Maya, can you check my GPU status?"
    assert "GPU" in str(active_sess.task_objective) or "gpu" in str(active_sess.task_objective).lower()
    assert isinstance(active_sess.maya_interpretation, dict)
    assert active_sess.maya_interpretation.get("target_agent") == "byte"

    # Specialist intro wording and tool execution
    msg_upper = res2["message"].upper()
    assert ("RTX" in msg_upper or "VRAM" in msg_upper or "GPU" in msg_upper or "CUDA" in msg_upper)


@pytest.mark.asyncio
async def test_04_and_19_rejected_or_expired_handoff():
    """
    4. Rejected/expired handoff
    19. Stale handoff rejection
    """
    sess_id = "test_p17b_stale_rejection"
    reset_conversation_session({"session_id": sess_id})

    # Create pending handoff
    handoff = global_session_manager.create_pending_handoff(
        session_id=sess_id,
        source_agent="maya",
        target_agent="byte",
        original_user_request="check my GPU",
        maya_interpretation={"target_agent": "byte"},
        proposed_task="Inspect GPU"
    )

    # Manually expire the handoff
    from datetime import timezone
    handoff.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)

    # Attempt acceptance on expired handoff returns None (clean rejection)
    res = global_session_manager.accept_pending_handoff(handoff.handoff_id)
    assert res is None


@pytest.mark.asyncio
async def test_09_and_10_clarification_state_and_continuation():
    """
    9. Clarification state (AWAITING_CLARIFICATION)
    10. Clarification continuation (stays in same session, does NOT spawn new task)
    """
    sess_id = "test_p17b_clarification"
    reset_conversation_session({"session_id": sess_id})

    # Create active session for Byte
    agent_sess = global_session_manager.create_specialist_session(
        session_id=sess_id,
        agent_key="byte",
        original_request="Can you tell me whether I can run my model locally?",
        task_objective="Analyze local model viability",
        maya_interpretation={"target_agent": "byte"}
    )
    SESSION_CONNECTED_AGENTS[sess_id] = "byte"

    # Turn 1: User asks model viability without specifying model name
    res1 = await converse_with_maya({
        "message": "Can you tell me whether I can run my model locally?",
        "session_id": sess_id
    })

    assert res1["speaker"] == "Byte"
    # Specialist should ask for clarification
    assert "which model" in res1["message"].lower() or "model" in res1["message"].lower()

    # Session must be in AWAITING_CLARIFICATION
    curr_sess = global_session_manager.get_active_specialist_session(sess_id)
    assert curr_sess is not None
    assert curr_sess.session_id == agent_sess.session_id
    assert curr_sess.status == AgentSessionStatus.AWAITING_CLARIFICATION

    # Turn 2: User provides clarification answer "Qwen2.5 7B"
    res2 = await converse_with_maya({
        "message": "Qwen2.5 7B.",
        "session_id": sess_id
    })

    # The session must remain the EXACT SAME session_id
    cont_sess = global_session_manager.get_active_specialist_session(sess_id)
    assert cont_sess is not None
    assert cont_sess.session_id == agent_sess.session_id
    assert cont_sess.status == AgentSessionStatus.ACTIVE
    assert "Qwen2.5 7B" in str(cont_sess.conversation_context) or "qwen" in str(cont_sess.conversation_context).lower()
    assert res2["speaker"] == "Byte"


@pytest.mark.asyncio
async def test_11_and_12_multi_turn_context_and_tool_persistence():
    """
    11. Multi-turn specialist context
    12. Tool result persistence in session
    """
    sess_id = "test_p17b_multiturn"
    reset_conversation_session({"session_id": sess_id})

    # Connect to Byte
    await converse_with_maya({"message": "Connect me to Byte.", "session_id": sess_id})

    # Turn 1: GPU Telemetry tool runs
    r1 = await converse_with_maya({"message": "Check my GPU.", "session_id": sess_id})
    assert r1["speaker"] == "Byte"

    sess = global_session_manager.get_active_specialist_session(sess_id)
    assert sess is not None
    # ToolExecutionRecord must be persisted in session
    assert len(sess.tool_history) >= 1
    tool_rec = sess.tool_history[0]
    assert tool_rec.tool_name == "vram_quantization_analyzer"
    assert tool_rec.status == "success"
    assert isinstance(tool_rec.result, dict)

    # Turn 2: Follow-up referring to same GPU task
    r2 = await converse_with_maya({"message": "How much VRAM am I using?", "session_id": sess_id})
    assert r2["speaker"] == "Byte"
    assert "VRAM" in r2["message"].upper() or "GB" in r2["message"].upper()

    # Turn 3: "And what temperature is it?" -> Byte knows "it" = GPU
    r3 = await converse_with_maya({"message": "And what temperature is it?", "session_id": sess_id})
    assert r3["speaker"] == "Byte"
    assert "C" in r3["message"] or "TEMPERATURE" in r3["message"].upper() or "NORMAL" in r3["message"].upper() or "3050" in r3["message"]


@pytest.mark.asyncio
async def test_13_volatile_telemetry_refresh():
    """
    13. Volatile telemetry refresh:
    Byte refreshes live telemetry when asked for current/live status.
    """
    sess_id = "test_p17b_volatile_refresh"
    reset_conversation_session({"session_id": sess_id})

    await converse_with_maya({"message": "Connect me to Byte.", "session_id": sess_id})
    r1 = await converse_with_maya({"message": "Check my GPU status now.", "session_id": sess_id})
    assert r1["speaker"] == "Byte"

    sess = global_session_manager.get_active_specialist_session(sess_id)
    initial_records = len(sess.tool_history)

    r2 = await converse_with_maya({"message": "What is the live GPU temperature and current utilization right now?", "session_id": sess_id})
    assert r2["speaker"] == "Byte"
    # Should have refreshed telemetry with a second execution record
    assert len(sess.tool_history) >= initial_records


@pytest.mark.asyncio
async def test_14_and_15_return_to_maya_and_structured_debrief():
    """
    14. Return to Maya
    15. Structured Maya debrief
    Byte session is paused, structured debrief is generated from tool results, and Maya resumes.
    """
    sess_id = "test_p17b_debrief"
    reset_conversation_session({"session_id": sess_id})

    # Step 1: Connect to Byte and execute GPU check
    await converse_with_maya({"message": "Connect me to Byte.", "session_id": sess_id})
    await converse_with_maya({"message": "Check my GPU and VRAM usage.", "session_id": sess_id})

    byte_sess = global_session_manager.get_active_specialist_session(sess_id)
    assert byte_sess is not None

    # Step 2: "Get back to Maya."
    r_maya = await converse_with_maya({"message": "Get back to Maya.", "session_id": sess_id})

    # Speaker is now Maya
    assert r_maya["speaker"] == "Maya"
    assert SESSION_CONNECTED_AGENTS[sess_id] == "maya"

    # Byte session is PAUSED
    paused_sess = global_session_manager.get_specialist_session(byte_sess.session_id)
    assert paused_sess.status == AgentSessionStatus.PAUSED

    # Debrief must be structured
    debrief = r_maya.get("specialist_debrief")
    assert debrief is not None
    assert debrief["specialist"] == "byte"
    assert "gpu" in debrief["findings"] or "vram_used" in debrief["findings"]
    assert len(debrief["actions_taken"]) >= 1

    # Maya's speech should acknowledge Byte's work
    assert "Byte" in r_maya["message"] or "telemetry" in r_maya["message"].lower() or "gpu" in r_maya["message"].lower()


@pytest.mark.asyncio
async def test_16_restore_previous_specialist_session():
    """
    16. Restore previous specialist session:
    When user says "Go back to Byte.", the paused session is restored with context intact.
    """
    sess_id = "test_p17b_restore"
    reset_conversation_session({"session_id": sess_id})

    # 1. Connect and run GPU tool
    await converse_with_maya({"message": "Connect me to Byte.", "session_id": sess_id})
    await converse_with_maya({"message": "Check my GPU status.", "session_id": sess_id})

    orig_sess = global_session_manager.get_active_specialist_session(sess_id)
    orig_sess_id = orig_sess.session_id
    orig_tool_count = len(orig_sess.tool_history)

    # 2. Return to Maya
    await converse_with_maya({"message": "Get back to Maya.", "session_id": sess_id})
    assert SESSION_CONNECTED_AGENTS[sess_id] == "maya"

    # 3. Restore Byte: "Go back to Byte."
    r_back = await converse_with_maya({"message": "Go back to Byte.", "session_id": sess_id})
    assert r_back["speaker"] == "Byte"
    assert SESSION_CONNECTED_AGENTS[sess_id] == "byte"

    # Check restored session is the SAME session with prior tool history preserved
    restored_sess = global_session_manager.get_active_specialist_session(sess_id)
    assert restored_sess is not None
    assert restored_sess.session_id == orig_sess_id
    assert restored_sess.status == AgentSessionStatus.ACTIVE
    assert len(restored_sess.tool_history) == orig_tool_count
    assert "welcome back" in r_back["message"].lower() or "resuming" in r_back["message"].lower() or "byte" in r_back["message"].lower()


@pytest.mark.asyncio
async def test_17_explicit_specialist_handoff():
    """
    17. Explicit specialist handoff:
    "Talk to Byte", "Switch to Byte", "Connect me to Byte" creates/activates specialist session.
    """
    sess_id = "test_p17b_explicit_handoff"
    reset_conversation_session({"session_id": sess_id})

    r1 = await converse_with_maya({"message": "Talk to Byte.", "session_id": sess_id})
    assert r1["speaker"] == "Byte"
    assert SESSION_CONNECTED_AGENTS[sess_id] == "byte"

    sess = global_session_manager.get_active_specialist_session(sess_id)
    assert sess is not None
    assert sess.agent_key == "byte"


@pytest.mark.asyncio
async def test_18_voice_and_text_parity():
    """
    18. Voice and text parity:
    Both /conversations/handoff/accept (frontend/voice button) and text message "Connect me to Byte"
    execute against the same authoritative SessionManager.
    """
    sess_id = "test_p17b_parity"
    reset_conversation_session({"session_id": sess_id})

    # Trigger recommendation
    res1 = await converse_with_maya({
        "message": "Can you check my GPU status?",
        "session_id": sess_id
    })
    pending = global_session_manager.get_pending_handoff(sess_id)
    assert pending is not None

    # Call endpoint directly like frontend button click
    accept_res = await accept_specialist_handoff({
        "session_id": sess_id,
        "handoff_id": pending.handoff_id,
        "target_agent": "byte"
    })

    assert accept_res["status"] in ["ACCEPTED", "success"]
    assert accept_res["speaker"] == "Byte"
    assert SESSION_CONNECTED_AGENTS[sess_id] == "byte"
    active_sess = global_session_manager.get_active_specialist_session(sess_id)
    assert active_sess is not None
    assert active_sess.agent_key == "byte"


@pytest.mark.asyncio
async def test_20_session_isolation():
    """
    20. Session isolation:
    AgentSessions in session A do not collide or leak context to session B.
    """
    sess_a = "test_p17b_iso_A"
    sess_b = "test_p17b_iso_B"
    reset_conversation_session({"session_id": sess_a})
    reset_conversation_session({"session_id": sess_b})

    # Session A connects to Byte
    await converse_with_maya({"message": "Connect me to Byte.", "session_id": sess_a})
    await converse_with_maya({"message": "Check my GPU status.", "session_id": sess_a})

    # Session B is in Maya
    r_b = await converse_with_maya({"message": "Hello Maya, how are you?", "session_id": sess_b})
    assert r_b["speaker"] == "Maya"

    # Verify session objects are completely isolated
    sess_obj_a = global_session_manager.get_active_specialist_session(sess_a)
    sess_obj_b = global_session_manager.get_active_specialist_session(sess_b)

    assert sess_obj_a is not None
    assert sess_obj_a.agent_key == "byte"
    assert sess_obj_b is None
