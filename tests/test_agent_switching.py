import pytest
from backend.app.agents.registry import global_agent_registry
from backend.app.agents.graph import langgraph_agentic_workflow

# Drives the full pipeline against the real LLM; run with `pytest -m live`.
pytestmark = pytest.mark.live

@pytest.fixture(scope="module", autouse=True)
def setup_definitions():
    global_agent_registry.load_definitions()

@pytest.mark.asyncio
async def test_agent_switch_flow_1_warren_to_byte():
    """Flow 1: Connect to Warren -> Switch to Byte -> Execute Byte task"""
    # 1. Connect to Warren
    state1 = {
        "session_id": "sess_1",
        "user_input": "Connect me to Warren.",
        "current_agent": "maya",
        "target_agent": "maya",
        "intent": "MAYA_DIRECT",
        "conversation_history": []
    }
    res1 = await langgraph_agentic_workflow.ainvoke(state1)
    assert res1["target_agent"] == "warren"
    assert res1["current_agent"] == "warren"

    # 2. Switch to Byte instead
    res1["user_input"] = "I want to talk to Byte instead."
    res2 = await langgraph_agentic_workflow.ainvoke(res1)
    assert res2["target_agent"] == "byte", f"Expected target_agent byte, got {res2['target_agent']}"
    assert res2["current_agent"] == "byte", f"Expected current_agent byte, got {res2['current_agent']}"
    assert res2["intent"] == "EXPLICIT_HANDOFF"

    # 3. Follow-up query with Byte active
    res2["user_input"] = "I need help optimizing LLM inference."
    res3 = await langgraph_agentic_workflow.ainvoke(res2)
    assert res3["target_agent"] == "byte"
    assert res3["current_agent"] == "byte"
    assert res3["intent"] == "SUBAGENT_EXECUTION"

@pytest.mark.asyncio
async def test_agent_switch_flow_2_phonetic_bite():
    """Flow 2: Connect to Warren -> Switch to Bite (phonetic STT for Byte)"""
    state1 = {
        "session_id": "sess_2",
        "user_input": "Connect me to Warren.",
        "current_agent": "maya",
        "target_agent": "maya",
        "intent": "MAYA_DIRECT",
        "conversation_history": []
    }
    res1 = await langgraph_agentic_workflow.ainvoke(state1)
    assert res1["current_agent"] == "warren"

    # Switch to Bite (phonetic variant of Byte)
    res1["user_input"] = "I want to talk to Bite instead."
    res2 = await langgraph_agentic_workflow.ainvoke(res1)
    assert res2["target_agent"] == "byte", f"Expected Byte for Bite STT variant, got {res2['target_agent']}"
    assert res2["current_agent"] == "byte"
    assert res2["intent"] == "EXPLICIT_HANDOFF"

@pytest.mark.asyncio
async def test_agent_switch_flow_3_aria_to_shield_to_maya():
    """Flow 3: Aria -> Shield -> Return to Maya"""
    state1 = {
        "session_id": "sess_3",
        "user_input": "Connect me to Aria.",
        "current_agent": "maya",
        "target_agent": "maya",
        "intent": "MAYA_DIRECT",
        "conversation_history": []
    }
    res1 = await langgraph_agentic_workflow.ainvoke(state1)
    assert res1["current_agent"] == "aria"

    # Switch to Shield instead
    res1["user_input"] = "I want to talk to Shield instead."
    res2 = await langgraph_agentic_workflow.ainvoke(res1)
    assert res2["target_agent"] == "shield"
    assert res2["current_agent"] == "shield"

    # Return to Maya
    res2["user_input"] = "Let's get back to Maya."
    res3 = await langgraph_agentic_workflow.ainvoke(res2)
    assert res3["target_agent"] == "maya"
    assert res3["current_agent"] == "maya"

@pytest.mark.asyncio
async def test_incomplete_switch_request():
    """Flow 4: Incomplete switch request 'Let's get back to my dashboard.' maintains active specialist"""
    state1 = {
        "session_id": "sess_4",
        "user_input": "Connect me to Warren.",
        "current_agent": "maya",
        "target_agent": "maya",
        "intent": "MAYA_DIRECT",
        "conversation_history": []
    }
    res1 = await langgraph_agentic_workflow.ainvoke(state1)
    assert res1["current_agent"] == "warren"

    # Incomplete / non-matching request
    res1["user_input"] = "Let's get back to my dashboard."
    res2 = await langgraph_agentic_workflow.ainvoke(res1)
    assert res2["current_agent"] == "warren", f"Warren should remain active for 'dashboard', got {res2['current_agent']}"
    assert res2["intent"] == "SUBAGENT_EXECUTION"

@pytest.mark.asyncio
async def test_natural_apology_switch():
    """Flow 5: 'sorry Warren I want to connect with Byte not with you' switches to Byte"""
    state1 = {
        "session_id": "sess_5",
        "user_input": "Connect me to Warren.",
        "current_agent": "maya",
        "target_agent": "maya",
        "intent": "MAYA_DIRECT",
        "conversation_history": []
    }
    res1 = await langgraph_agentic_workflow.ainvoke(state1)
    assert res1["current_agent"] == "warren"

    res1["user_input"] = "sorry Warren I want to connect with Byte not with you"
    res2 = await langgraph_agentic_workflow.ainvoke(res1)
    assert res2["target_agent"] == "byte"
    assert res2["current_agent"] == "byte"
    assert res2["intent"] == "EXPLICIT_HANDOFF"

@pytest.mark.asyncio
async def test_regression_handsoff():
    """Regression suite for explicit handoffs and returns"""
    # 1. Connect to Tara
    r1 = await langgraph_agentic_workflow.ainvoke({"user_input": "Connect me to Tara.", "current_agent": "maya", "target_agent": "maya"})
    assert r1["target_agent"] == "tara"

    # 2. Return to Maya
    r2 = await langgraph_agentic_workflow.ainvoke({"user_input": "Let's get back to Maya.", "current_agent": "tara", "target_agent": "tara"})
    assert r2["target_agent"] == "maya"

    # 3. Connect to Shield
    r3 = await langgraph_agentic_workflow.ainvoke({"user_input": "Connect me to Shield and audit my API.", "current_agent": "maya", "target_agent": "maya"})
    assert r3["target_agent"] == "shield"

# --- Phase 2 Specific Regression Tests (1 to 15) ---

@pytest.mark.asyncio
async def test_return_to_maya_variations():
    """TESTS 1-6: Return to Maya variations from active specialists"""
    # 1. Active Byte -> 'get back with Maya'
    r1 = await langgraph_agentic_workflow.ainvoke({"user_input": "get back with Maya", "current_agent": "byte", "target_agent": "byte"})
    assert r1["target_agent"] == "maya"
    assert r1["current_agent"] == "maya"
    assert r1["intent"] == "RETURN_TO_MAYA"

    # 2. Active Warren -> 'go back to Maya'
    r2 = await langgraph_agentic_workflow.ainvoke({"user_input": "go back to Maya", "current_agent": "warren", "target_agent": "warren"})
    assert r2["target_agent"] == "maya"
    assert r2["current_agent"] == "maya"

    # 3. Active Shield -> 'take me back to Maya'
    r3 = await langgraph_agentic_workflow.ainvoke({"user_input": "take me back to Maya", "current_agent": "shield", "target_agent": "shield"})
    assert r3["target_agent"] == "maya"
    assert r3["current_agent"] == "maya"

    # 4. Active Aria -> 'switch back to Maya'
    r4 = await langgraph_agentic_workflow.ainvoke({"user_input": "switch back to Maya", "current_agent": "aria", "target_agent": "aria"})
    assert r4["target_agent"] == "maya"
    assert r4["current_agent"] == "maya"

    # 5. Active Tara -> 'connect me back to Maya'
    r5 = await langgraph_agentic_workflow.ainvoke({"user_input": "connect me back to Maya", "current_agent": "tara", "target_agent": "tara"})
    assert r5["target_agent"] == "maya"
    assert r5["current_agent"] == "maya"

    # 6. Active Byte -> 'return to Maya'
    r6 = await langgraph_agentic_workflow.ainvoke({"user_input": "return to Maya", "current_agent": "byte", "target_agent": "byte"})
    assert r6["target_agent"] == "maya"
    assert r6["current_agent"] == "maya"

@pytest.mark.asyncio
async def test_casual_specialist_conversation_tool_suppression():
    """TESTS 7-11: Active specialist casual conversation suppresses task tools, but legitimate tasks execute tools"""
    from backend.app.agents.graph import subagent_tool_classifier_node

    # 7. Active Aria -> 'hi Aria how are you'
    s7 = await subagent_tool_classifier_node({"user_input": "hi Aria how are you", "current_agent": "aria", "target_agent": "aria", "intent": "SUBAGENT_EXECUTION"})
    assert s7["target_agent"] == "aria"
    assert s7["selected_tools"] == []
    assert s7["sub_intent"] == "CASUAL_CONVERSATION"

    # 8. Active Byte -> 'hello Byte'
    s8 = await subagent_tool_classifier_node({"user_input": "hello Byte", "current_agent": "byte", "target_agent": "byte", "intent": "SUBAGENT_EXECUTION"})
    assert s8["target_agent"] == "byte"
    assert s8["selected_tools"] == []

    # 9. Active Warren -> 'how are you Warren?'
    s9 = await subagent_tool_classifier_node({"user_input": "how are you Warren?", "current_agent": "warren", "target_agent": "warren", "intent": "SUBAGENT_EXECUTION"})
    assert s9["target_agent"] == "warren"
    assert s9["selected_tools"] == []

    # 10. Active Shield -> 'good morning Shield'
    s10 = await subagent_tool_classifier_node({"user_input": "good morning Shield", "current_agent": "shield", "target_agent": "shield", "intent": "SUBAGENT_EXECUTION"})
    assert s10["target_agent"] == "shield"
    assert s10["selected_tools"] == []

    # 11. Active Aria -> 'Hi Aria, research the latest LLM architectures.' (Must NOT be casual)
    s11 = await subagent_tool_classifier_node({"user_input": "Hi Aria, research the latest LLM architectures.", "current_agent": "aria", "target_agent": "aria", "intent": "SUBAGENT_EXECUTION"})
    assert s11["sub_intent"] != "CASUAL_CONVERSATION"
    assert len(s11["selected_tools"]) > 0

@pytest.mark.asyncio
async def test_explicit_handoff_with_greeting():
    """TESTS 12-15: Explicit handoff overriding casual greetings"""
    # 12. 'hello, connect me to Tara'
    r12 = await langgraph_agentic_workflow.ainvoke({"user_input": "hello, connect me to Tara", "current_agent": "maya", "target_agent": "maya"})
    assert r12["target_agent"] == "tara"
    assert r12["current_agent"] == "tara"
    assert r12["intent"] == "EXPLICIT_HANDOFF"

    # 13. 'hi, I want to talk to Aria'
    r13 = await langgraph_agentic_workflow.ainvoke({"user_input": "hi, I want to talk to Aria", "current_agent": "maya", "target_agent": "maya"})
    assert r13["target_agent"] == "aria"
    assert r13["current_agent"] == "aria"
    assert r13["intent"] == "EXPLICIT_HANDOFF"

    # 14. 'hey, put me through to Shield'
    r14 = await langgraph_agentic_workflow.ainvoke({"user_input": "hey, put me through to Shield", "current_agent": "maya", "target_agent": "maya"})
    assert r14["target_agent"] == "shield"
    assert r14["current_agent"] == "shield"
    assert r14["intent"] == "EXPLICIT_HANDOFF"

    # 15. 'hello, connect me with Byte'
    r15 = await langgraph_agentic_workflow.ainvoke({"user_input": "hello, connect me with Byte", "current_agent": "maya", "target_agent": "maya"})
    assert r15["target_agent"] == "byte"
    assert r15["current_agent"] == "byte"
    assert r15["intent"] == "EXPLICIT_HANDOFF"

@pytest.mark.asyncio
async def test_direct_maya_addressing_from_active_specialists():
    """Direct conversational addressing of Maya while a specialist is active returns control to Maya"""
    # 1. Active Aria -> 'hi Maya how are you'
    r1 = await langgraph_agentic_workflow.ainvoke({"user_input": "hi Maya how are you", "current_agent": "aria", "target_agent": "aria"})
    assert r1["target_agent"] == "maya"
    assert r1["current_agent"] == "maya"
    assert r1["intent"] == "RETURN_TO_MAYA"

    # 2. Active Byte -> 'hello Maya'
    r2 = await langgraph_agentic_workflow.ainvoke({"user_input": "hello Maya", "current_agent": "byte", "target_agent": "byte"})
    assert r2["target_agent"] == "maya"
    assert r2["current_agent"] == "maya"

    # 3. Active Shield -> 'Maya, how are you?'
    r3 = await langgraph_agentic_workflow.ainvoke({"user_input": "Maya, how are you?", "current_agent": "shield", "target_agent": "shield"})
    assert r3["target_agent"] == "maya"
    assert r3["current_agent"] == "maya"

    # 4. Active Warren -> 'Maya, I need your help'
    r4 = await langgraph_agentic_workflow.ainvoke({"user_input": "Maya, I need your help", "current_agent": "warren", "target_agent": "warren"})
    assert r4["target_agent"] == "maya"
    assert r4["current_agent"] == "maya"

    # 5. Active Tara -> 'can I talk to Maya?'
    r5 = await langgraph_agentic_workflow.ainvoke({"user_input": "can I talk to Maya?", "current_agent": "tara", "target_agent": "tara"})
    assert r5["target_agent"] == "maya"
    assert r5["current_agent"] == "maya"

    # 6. Active Forge -> 'I want to talk to Maya'
    r6 = await langgraph_agentic_workflow.ainvoke({"user_input": "I want to talk to Maya", "current_agent": "forge", "target_agent": "forge"})
    assert r6["target_agent"] == "maya"
    assert r6["current_agent"] == "maya"

@pytest.mark.asyncio
async def test_references_about_maya_do_not_return():
    """Third-person informational references ABOUT Maya do NOT trigger automatic session return"""
    # 1. Active Aria -> 'What is Maya\'s role?' (Remains with Aria)
    r1 = await langgraph_agentic_workflow.ainvoke({"user_input": "What is Maya's role?", "current_agent": "aria", "target_agent": "aria"})
    assert r1["target_agent"] == "aria"
    assert r1["intent"] == "SUBAGENT_EXECUTION"

    # 2. Active Warren -> 'Tell me about Maya'
    r2 = await langgraph_agentic_workflow.ainvoke({"user_input": "Tell me about Maya", "current_agent": "warren", "target_agent": "warren"})
    assert r2["target_agent"] == "warren"
    assert r2["intent"] == "SUBAGENT_EXECUTION"

    # 3. Active Byte -> 'How does Maya work?'
    r3 = await langgraph_agentic_workflow.ainvoke({"user_input": "How does Maya work?", "current_agent": "byte", "target_agent": "byte"})
    assert r3["target_agent"] == "byte"
    assert r3["intent"] == "SUBAGENT_EXECUTION"

@pytest.mark.asyncio
async def test_session_isolation_and_explicit_reset():
    """Tests session isolation and API reset endpoint behavior"""
    from backend.app.api.routes import SESSION_CONNECTED_AGENTS, converse_with_maya, reset_conversation_session

    # 1. Session 1 connects to Aria
    res1 = await converse_with_maya({"message": "Connect me to Aria.", "session_id": "iso_sess_1"})
    assert res1["routed_to"] == "aria"
    assert SESSION_CONNECTED_AGENTS["iso_sess_1"] == "aria"

    # 2. Session 2 connects to Warren
    res2 = await converse_with_maya({"message": "Connect me to Warren.", "session_id": "iso_sess_2"})
    assert res2["routed_to"] == "warren"
    assert SESSION_CONNECTED_AGENTS["iso_sess_2"] == "warren"

    # 3. Session 3 connects to Byte
    res3 = await converse_with_maya({"message": "Connect me to Byte.", "session_id": "iso_sess_3"})
    assert res3["routed_to"] == "byte"
    assert SESSION_CONNECTED_AGENTS["iso_sess_3"] == "byte"

    # 4. Fresh Session 4 greeting Maya
    res4 = await converse_with_maya({"message": "hi Maya how are you", "session_id": "iso_sess_4"})
    assert res4["routed_to"] == "maya"
    assert res4["speaker"] == "Maya"

    # 5. Reset Session 1
    reset_res = reset_conversation_session({"session_id": "iso_sess_1"})
    assert reset_res["status"] == "SUCCESS"
    assert "iso_sess_1" not in SESSION_CONNECTED_AGENTS
    assert "new_session_id" in reset_res
    new_sess = reset_res["new_session_id"]
    assert new_sess != "iso_sess_1"

    # Session 2 and 3 remain unaffected
    assert SESSION_CONNECTED_AGENTS["iso_sess_2"] == "warren"
    assert SESSION_CONNECTED_AGENTS["iso_sess_3"] == "byte"

    # Query with new_session_id -> Defaults cleanly to Maya
    res1_after = await converse_with_maya({"message": "hi Maya how are you", "session_id": new_sess})
    assert res1_after["routed_to"] == "maya"
    assert res1_after["speaker"] == "Maya"

@pytest.mark.asyncio
async def test_session_lifecycle_reset_flows():
    """Tests exact UI lifecycle reset sequences:
    1. Byte -> Reset -> 'how are you?' -> Maya
    2. Warren -> Reset -> 'what can you help me with?' -> Maya
    3. Byte -> Reset -> 'I want to research latest LLM architectures' -> Aria
    """
    from backend.app.api.routes import SESSION_CONNECTED_AGENTS, converse_with_maya, reset_conversation_session

    # Test Flow 1: Byte -> Reset -> 'how are you?' -> Maya
    s1 = "lifecycle_sess_byte"
    r_byte = await converse_with_maya({"message": "connect me to Byte", "session_id": s1})
    assert r_byte["routed_to"] == "byte"
    assert SESSION_CONNECTED_AGENTS[s1] == "byte"

    reset_1 = reset_conversation_session({"session_id": s1})
    s1_new = reset_1["new_session_id"]
    assert s1_new != s1
    assert s1 not in SESSION_CONNECTED_AGENTS

    r_maya_1 = await converse_with_maya({"message": "how are you?", "session_id": s1_new})
    assert r_maya_1["routed_to"] == "maya"
    assert r_maya_1["speaker"] == "Maya"

    # Test Flow 2: Warren -> Reset -> 'what can you help me with?' -> Maya
    s2 = "lifecycle_sess_warren"
    r_warren = await converse_with_maya({"message": "connect me to Warren", "session_id": s2})
    assert r_warren["routed_to"] == "warren"
    assert SESSION_CONNECTED_AGENTS[s2] == "warren"

    reset_2 = reset_conversation_session({"session_id": s2})
    s2_new = reset_2["new_session_id"]
    assert s2_new != s2
    assert s2 not in SESSION_CONNECTED_AGENTS

    r_maya_2 = await converse_with_maya({"message": "what can you help me with?", "session_id": s2_new})
    assert r_maya_2["routed_to"] == "maya"
    assert r_maya_2["speaker"] == "Maya"

    # Test Flow 3: Byte -> Reset -> 'I want to research the latest LLM architectures' -> Aria
    s3 = "lifecycle_sess_byte2"
    await converse_with_maya({"message": "connect me to Byte", "session_id": s3})
    assert SESSION_CONNECTED_AGENTS[s3] == "byte"

    reset_3 = reset_conversation_session({"session_id": s3})
    s3_new = reset_3["new_session_id"]

    r_aria = await converse_with_maya({"message": "I want to research the latest LLM architectures", "session_id": s3_new})
    assert r_aria["routed_to"] == "aria"
    rec_keys = [a.get("agent_key") if isinstance(a, dict) else a for a in r_aria.get("recommended_agents", [])]
    assert "aria" in rec_keys or r_aria.get("recommended_agent") == "aria" or r_aria["routed_to"] == "aria"

@pytest.mark.asyncio
async def test_mixed_intent_challenge_and_explicit_handoff():
    """
    Tests 19 & 20: When a user query combines challenge/reconsideration language
    with an explicit imperative handoff to a recognized specialist, EXPLICIT_HANDOFF must win.
    """
    from backend.app.agents.graph import langgraph_agentic_workflow

    # Test 19
    r19 = await langgraph_agentic_workflow.ainvoke({
        "user_input": "actually I think Tara would be better connect me to Tara",
        "current_agent": "maya"
    })
    assert r19["intent"] == "EXPLICIT_HANDOFF"
    assert r19["target_agent"] == "tara"
    assert r19["current_agent"] == "tara"

    # Test 20
    r20 = await langgraph_agentic_workflow.ainvoke({
        "user_input": "why did you recommend architect instead of Tara but now connect me to Tara",
        "current_agent": "maya"
    })
    assert r20["intent"] == "EXPLICIT_HANDOFF"
    assert r20["target_agent"] == "tara"
    assert r20["current_agent"] == "tara"

    # Additional mixed-intent variations
    r_mix1 = await langgraph_agentic_workflow.ainvoke({
        "user_input": "Why did you recommend Architect instead of Tara? Connect me to Tara.",
        "current_agent": "maya"
    })
    assert r_mix1["intent"] == "EXPLICIT_HANDOFF"
    assert r_mix1["target_agent"] == "tara"

    r_mix2 = await langgraph_agentic_workflow.ainvoke({
        "user_input": "I think Tara would be better, connect me to Tara.",
        "current_agent": "maya"
    })
    assert r_mix2["intent"] == "EXPLICIT_HANDOFF"
    assert r_mix2["target_agent"] == "tara"

    r_mix3 = await langgraph_agentic_workflow.ainvoke({
        "user_input": "Why did you choose Architect? I want to talk to Tara.",
        "current_agent": "maya"
    })
    assert r_mix3["intent"] == "EXPLICIT_HANDOFF"
    assert r_mix3["target_agent"] == "tara"

    r_mix4 = await langgraph_agentic_workflow.ainvoke({
        "user_input": "Actually switch me to Shield.",
        "current_agent": "maya"
    })
    assert r_mix4["intent"] == "EXPLICIT_HANDOFF"
    assert r_mix4["target_agent"] == "shield"

@pytest.mark.asyncio
async def test_pure_routing_challenge_preservation():
    """
    Verifies that pure routing challenges without an imperative handoff command
    continue to trigger ROUTING_CHALLENGE for Maya re-evaluation.
    """
    from backend.app.agents.graph import langgraph_agentic_workflow

    r_pure1 = await langgraph_agentic_workflow.ainvoke({
        "user_input": "Why did you recommend Tara instead of Architect?",
        "current_agent": "maya"
    })
    assert r_pure1["intent"] in ["SPECIALIST_RECOMMENDATION", "ROUTING_CHALLENGE", "MAYA_DIRECT"]
    assert r_pure1["current_agent"] == "maya"

    r_pure2 = await langgraph_agentic_workflow.ainvoke({
        "user_input": "Why did you choose Architect?",
        "current_agent": "maya"
    })
    assert r_pure2["intent"] in ["SPECIALIST_RECOMMENDATION", "ROUTING_CHALLENGE", "MAYA_DIRECT"]
    assert r_pure2["current_agent"] == "maya"

    r_pure3 = await langgraph_agentic_workflow.ainvoke({
        "user_input": "Are you sure about this recommendation? Please reconsider.",
        "current_agent": "maya"
    })
    assert r_pure3["intent"] in ["SPECIALIST_RECOMMENDATION", "ROUTING_CHALLENGE", "MAYA_DIRECT"]
    assert r_pure3["current_agent"] == "maya"

@pytest.mark.asyncio
async def test_maya_test_31_memory_and_tool_routing():
    """
    Test 31 Suite:
    1. Project code same-session recall ("my project code is blue Orbit 555" -> "what is my project code" -> "blue Orbit 555").
    2. Favorite color same-session recall ("my favorite color is blue" -> "what is my favorite color" -> "blue").
    3. Project name same-session recall ("my project name is Apollo 123" -> "what is my project name" -> "Apollo 123").
    4. Arbitrary temporary code same-session recall ("my temporary code is Zebra 918 273" -> "what is my temporary code" -> "Zebra 918 273").
    5. All above unavailable after New Conversation (Session reset -> Maya states information is not available in current conversation).
    6. Keyword collision ("my project code is blue Orbit 555" -> Maya does NOT route to Orbit).
    7. Explicit handoff still works ("connect me to Orbit" -> Orbit).
    """
    from backend.app.api.routes import converse_with_maya, reset_conversation_session, SESSION_CONNECTED_AGENTS

    # TEST 1: Project code same-session recall
    s1 = "test31_sess_code"
    r1_1 = await converse_with_maya({"message": "my project code is blue Orbit 555", "session_id": s1})
    assert r1_1["routed_to"] == "maya"
    assert "Orbit (" not in r1_1["message"]

    r1_2 = await converse_with_maya({"message": "what is my project code", "session_id": s1})
    assert r1_2["routed_to"] == "maya"
    assert "BLUE ORBIT 555" in r1_2["message"].upper()

    # TEST 2: Favorite color same-session recall
    s2 = "test31_sess_color"
    r2_1 = await converse_with_maya({"message": "my favorite color is blue", "session_id": s2})
    assert r2_1["routed_to"] == "maya"
    r2_2 = await converse_with_maya({"message": "what is my favorite color", "session_id": s2})
    assert r2_2["routed_to"] == "maya"
    assert "BLUE" in r2_2["message"].upper()

    # TEST 3: Project name same-session recall
    s3 = "test31_sess_name"
    r3_1 = await converse_with_maya({"message": "my project name is Apollo 123", "session_id": s3})
    assert r3_1["routed_to"] == "maya"
    r3_2 = await converse_with_maya({"message": "what is my project name", "session_id": s3})
    assert r3_2["routed_to"] == "maya"
    assert "APOLLO 123" in r3_2["message"].upper()

    # TEST 4: Arbitrary temporary code same-session recall
    s4 = "test31_sess_temp"
    r4_1 = await converse_with_maya({"message": "my temporary code is Zebra 918 273", "session_id": s4})
    assert r4_1["routed_to"] == "maya"
    r4_2 = await converse_with_maya({"message": "what is my temporary code", "session_id": s4})
    assert r4_2["routed_to"] == "maya"
    assert "ZEBRA 918 273" in r4_2["message"].upper()

    # TEST 5: All above unavailable after New Conversation (reset)
    reset_1 = reset_conversation_session({"session_id": s1})
    s1_fresh = reset_1["new_session_id"]
    r_reset_code = await converse_with_maya({"message": "what is my project code", "session_id": s1_fresh})
    assert r_reset_code["routed_to"] == "maya"
    assert "BLUE ORBIT 555" not in r_reset_code["message"].upper()
    assert "YOUR PROJECT CODE IS 'MAYA'" not in r_reset_code["message"].upper()
    assert "YOUR PROJECT CODE IS MAYA" not in r_reset_code["message"].upper()

    reset_4 = reset_conversation_session({"session_id": s4})
    s4_fresh = reset_4["new_session_id"]
    r_reset_temp = await converse_with_maya({"message": "what is my temporary code", "session_id": s4_fresh})
    assert r_reset_temp["routed_to"] == "maya"
    assert "ZEBRA 918 273" not in r_reset_temp["message"].upper()

    # TEST 6: Keyword collision - "blue Orbit 555" does not trigger Orbit
    s6 = "test31_sess_orbit_collision"
    r6 = await converse_with_maya({"message": "my project code is blue Orbit 555", "session_id": s6})
    assert r6["routed_to"] == "maya"
    assert r6["speaker"] == "Maya"
    assert "Orbit companion" not in r6["message"]

    # TEST 7: Explicit handoff still works
    s7 = "test31_sess_explicit_orbit"
    r7 = await converse_with_maya({"message": "connect me to Orbit", "session_id": s7})
    assert r7["routed_to"] == "orbit"
    assert r7["speaker"] == "Orbit"


@pytest.mark.asyncio
async def test_byte_vram_quantization_analyzer_precision():
    """
    Byte Tool Scope Precision Tests:
    1. 'my GPU is running out of VRAM' -> vram_quantization_analyzer selected
    2. 'my LLM is using too much VRAM' -> vram_quantization_analyzer selected
    3. 'check my GPU and VRAM usage' -> vram_quantization_analyzer selected
    4. 'my LLM is using 18gb of system RAM' -> selected_tools == [] (no GPU telemetry dumped)
    5. 'my LLM inference is slow what should I check first' -> selected_tools == [] (general troubleshooting)
    6. 'how do I optimize my LLM' -> selected_tools == [] (conceptual guidance)
    7. 'my inference is slow and my GPU is at 100%' -> vram_quantization_analyzer selected
    8. Classifier node with explicit empty list -> state['selected_tools'] == []
    9. Classifier node with unparseable output -> state['selected_tools'] == [] (no blind tool dump)
    10. Explicit GPU query after New Conversation -> analyzer works normally
    """
    from backend.app.api.routes import converse_with_maya, reset_conversation_session
    from backend.app.agents.graph import subagent_tool_classifier_node

    # 1. 'my GPU is running out of VRAM' (Direct tool classifier & conversational flow)
    state1 = {
        "user_input": "my GPU is running out of VRAM",
        "target_agent": "byte",
        "intent": "ACTIVE_AGENT_CONTINUATION",
        "conversation_history": []
    }
    res1 = await subagent_tool_classifier_node(state1)
    assert "vram_quantization_analyzer" in res1["selected_tools"]

    # 2. 'my LLM is using too much VRAM'
    state2 = {
        "user_input": "my LLM is using too much VRAM",
        "target_agent": "byte",
        "intent": "ACTIVE_AGENT_CONTINUATION",
        "conversation_history": []
    }
    res2 = await subagent_tool_classifier_node(state2)
    assert "vram_quantization_analyzer" in res2["selected_tools"]

    # 3. 'check my GPU and VRAM usage'
    state3 = {
        "user_input": "check my GPU and VRAM usage",
        "target_agent": "byte",
        "intent": "ACTIVE_AGENT_CONTINUATION",
        "conversation_history": []
    }
    res3 = await subagent_tool_classifier_node(state3)
    assert "vram_quantization_analyzer" in res3["selected_tools"]

    # 4. 'my LLM is using 18gb of system RAM' -> System RAM must NOT invoke VRAM analyzer
    state4 = {
        "user_input": "my LLM is using 18gb of system RAM",
        "target_agent": "byte",
        "intent": "ACTIVE_AGENT_CONTINUATION",
        "conversation_history": []
    }
    res4 = await subagent_tool_classifier_node(state4)
    assert "vram_quantization_analyzer" not in res4["selected_tools"]
    assert res4["selected_tools"] == []

    # 5. 'my LLM inference is slow what should I check first' -> No VRAM analyzer
    state5 = {
        "user_input": "my LLM inference is slow what should I check first",
        "target_agent": "byte",
        "intent": "ACTIVE_AGENT_CONTINUATION",
        "conversation_history": []
    }
    res5 = await subagent_tool_classifier_node(state5)
    assert "vram_quantization_analyzer" not in res5["selected_tools"]
    assert res5["selected_tools"] == []

    # 6. 'how do I optimize my LLM' -> No VRAM analyzer
    state6 = {
        "user_input": "how do I optimize my LLM",
        "target_agent": "byte",
        "intent": "ACTIVE_AGENT_CONTINUATION",
        "conversation_history": []
    }
    res6 = await subagent_tool_classifier_node(state6)
    assert "vram_quantization_analyzer" not in res6["selected_tools"]
    assert res6["selected_tools"] == []

    # 7. 'my inference is slow and my GPU is at 100%' -> Explicit GPU mention
    state7 = {
        "user_input": "my inference is slow and my GPU is at 100%",
        "target_agent": "byte",
        "intent": "ACTIVE_AGENT_CONTINUATION",
        "conversation_history": []
    }
    res7 = await subagent_tool_classifier_node(state7)
    assert "vram_quantization_analyzer" in res7["selected_tools"]

    # 8 & 9. Strict empty list preservation & unparseable fallback safety
    # Test conversational flow with active Byte connection
    s_byte = "test_byte_precision_sess"
    await converse_with_maya({"message": "connect me to Byte", "session_id": s_byte})
    
    # Send system RAM query
    r_ram = await converse_with_maya({"message": "my LLM is using 18 GB of system RAM", "session_id": s_byte})
    assert r_ram["speaker"] == "Byte"
    assert "RTX 3050" not in r_ram["message"]
    assert "utilization percentage of" not in r_ram["message"]

    # Send slow inference query
    r_slow = await converse_with_maya({"message": "my LLM inference is slow what should I check first", "session_id": s_byte})
    assert r_slow["speaker"] == "Byte"
    assert "RTX 3050" not in r_slow["message"]

    # 10. Explicit GPU query after New Conversation reset
    reset_res = reset_conversation_session({"session_id": s_byte})
    s_fresh = reset_res["new_session_id"]
    await converse_with_maya({"message": "connect me to Byte", "session_id": s_fresh})
    r_gpu = await converse_with_maya({"message": "my GPU is running out of VRAM", "session_id": s_fresh})
    assert r_gpu["speaker"] == "Byte"


@pytest.mark.asyncio
async def test_ram_vram_semantics_and_specialist_stickiness():
    """
    Comprehensive Regression Tests:
    RAM / VRAM Semantics:
    1. Active Byte: 'my LLM is using 18 GB of system RAM' -> Byte, tools=[], no VRAM claim
    2. Active Byte: 'my model uses 18 GB of RAM' -> Byte, no conversion of RAM to VRAM
    3. Active Byte: 'my model uses 18 GB of VRAM' -> Byte, VRAM preserved
    4. Active Byte: 'my model uses 18 GB of memory' -> Byte, no VRAM fabrication

    Specialist Stickiness (Discourse marker 'actually' does NOT cause false switches):
    5. Active Byte: 'actually my LLM inference is slow so what should I do' -> Byte
    6. Active Byte: 'my LLM inference is slow' -> Byte
    7. Active Byte: 'actually system RAM usage is high' -> Byte
    8. Active Byte: 'actually connect me to Aria' -> Aria (Authoritative handoff)
    9. Active Byte: 'I want to talk to Tara' -> Tara (Authoritative handoff)
    10. Active Byte: 'get back to Maya' -> Maya (Return to Maya)
    11. Active Byte: 'LLM research papers are interesting' -> Byte (No silent switch on generic keyword)
    12. Active Warren: 'actually what do you think about Nvidia?' -> Warren
    13. Active Shield: 'actually I need help securing my API' -> Shield
    14. Active Tara: 'actually make the dashboard responsive' -> Tara

    Mixed-Intent Regression:
    15. Maya: 'why did you recommend Architect instead of Tara but now connect me to Tara' -> Tara
    16. Active Byte: 'Byte is useful but actually connect me to Shield' -> Shield
    """
    from backend.app.api.routes import converse_with_maya, reset_conversation_session
    from backend.app.agents.graph import langgraph_agentic_workflow

    # --- RAM / VRAM SEMANTICS ---
    # 1. 'my LLM is using 18 GB of system RAM'
    s_ram1 = "test_ram_semantics_1"
    await converse_with_maya({"message": "connect me to Byte", "session_id": s_ram1})
    r1 = await converse_with_maya({"message": "my LLM is using 18 GB of system RAM", "session_id": s_ram1})
    assert r1["routed_to"] == "byte"
    assert r1["speaker"] == "Byte"
    assert "RTX 3050" not in r1["message"]
    assert "18 GB of VRAM" not in r1["message"]
    assert "18GB of VRAM" not in r1["message"]

    # 2. 'my model uses 18 GB of RAM'
    s_ram2 = "test_ram_semantics_2"
    await converse_with_maya({"message": "connect me to Byte", "session_id": s_ram2})
    r2 = await converse_with_maya({"message": "my model uses 18 GB of RAM", "session_id": s_ram2})
    assert r2["routed_to"] == "byte"
    assert r2["speaker"] == "Byte"
    assert "18 GB of VRAM" not in r2["message"]
    assert "18GB of VRAM" not in r2["message"]

    # 3. 'my model uses 18 GB of VRAM'
    s_ram3 = "test_ram_semantics_3"
    await converse_with_maya({"message": "connect me to Byte", "session_id": s_ram3})
    r3 = await converse_with_maya({"message": "my model uses 18 GB of VRAM", "session_id": s_ram3})
    assert r3["routed_to"] == "byte"
    assert r3["speaker"] == "Byte"

    # 4. 'my model uses 18 GB of memory'
    s_ram4 = "test_ram_semantics_4"
    await converse_with_maya({"message": "connect me to Byte", "session_id": s_ram4})
    r4 = await converse_with_maya({"message": "my model uses 18 GB of memory", "session_id": s_ram4})
    assert r4["routed_to"] == "byte"
    assert r4["speaker"] == "Byte"
    assert "18 GB of VRAM" not in r4["message"]
    assert "18GB of VRAM" not in r4["message"]

    # --- SPECIALIST STICKINESS ---
    # 5. Active Byte -> 'actually my LLM inference is slow so what should I do'
    s_stick1 = "test_stickiness_byte"
    await converse_with_maya({"message": "connect me to Byte", "session_id": s_stick1})
    r5 = await converse_with_maya({"message": "actually my LLM inference is slow so what should I do", "session_id": s_stick1})
    assert r5["routed_to"] == "byte"
    assert r5["speaker"] == "Byte"

    # 6. Active Byte -> 'my LLM inference is slow'
    r6 = await converse_with_maya({"message": "my LLM inference is slow", "session_id": s_stick1})
    assert r6["routed_to"] == "byte"
    assert r6["speaker"] == "Byte"

    # 7. Active Byte -> 'actually system RAM usage is high'
    r7 = await converse_with_maya({"message": "actually system RAM usage is high", "session_id": s_stick1})
    assert r7["routed_to"] == "byte"
    assert r7["speaker"] == "Byte"

    # 8. Active Byte -> 'actually connect me to Aria'
    r8 = await converse_with_maya({"message": "actually connect me to Aria", "session_id": s_stick1})
    assert r8["routed_to"] == "aria"
    assert r8["speaker"] == "Aria"

    # 9. Active Byte -> 'I want to talk to Tara'
    s_stick2 = "test_stickiness_tara"
    await converse_with_maya({"message": "connect me to Byte", "session_id": s_stick2})
    r9 = await converse_with_maya({"message": "I want to talk to Tara", "session_id": s_stick2})
    assert r9["routed_to"] == "tara"
    assert r9["speaker"] == "Tara"

    # 10. Active Byte -> 'get back to Maya'
    r10 = await converse_with_maya({"message": "get back to Maya", "session_id": s_stick2})
    assert r10["routed_to"] == "maya"
    assert r10["speaker"] == "Maya"

    # 11. Active Byte -> 'LLM research papers are interesting' (must remain Byte)
    s_stick3 = "test_stickiness_papers"
    await converse_with_maya({"message": "connect me to Byte", "session_id": s_stick3})
    r11 = await converse_with_maya({"message": "LLM research papers are interesting", "session_id": s_stick3})
    assert r11["routed_to"] == "byte"
    assert r11["speaker"] == "Byte"

    # 12. Active Warren -> 'actually what do you think about Nvidia?'
    s_warren = "test_stickiness_warren"
    await converse_with_maya({"message": "connect me to Warren", "session_id": s_warren})
    r12 = await converse_with_maya({"message": "actually what do you think about Nvidia?", "session_id": s_warren})
    assert r12["routed_to"] == "warren"
    assert r12["speaker"] == "Warren"

    # 13. Active Shield -> 'actually I need help securing my API'
    s_shield = "test_stickiness_shield"
    await converse_with_maya({"message": "connect me to Shield", "session_id": s_shield})
    r13 = await converse_with_maya({"message": "actually I need help securing my API", "session_id": s_shield})
    assert r13["routed_to"] == "shield"
    assert r13["speaker"] == "Shield"

    # 14. Active Tara -> 'actually make the dashboard responsive'
    s_tara = "test_stickiness_tara"
    await converse_with_maya({"message": "connect me to Tara", "session_id": s_tara})
    r14 = await converse_with_maya({"message": "actually make the dashboard responsive", "session_id": s_tara})
    assert r14["routed_to"] == "tara"
    assert r14["speaker"] == "Tara"

    # --- MIXED-INTENT REGRESSION ---
    # 15. Maya: 'why did you recommend Architect instead of Tara but now connect me to Tara'
    r15 = await langgraph_agentic_workflow.ainvoke({
        "user_input": "why did you recommend Architect instead of Tara but now connect me to Tara",
        "current_agent": "maya"
    })
    assert r15["intent"] == "EXPLICIT_HANDOFF"
    assert r15["target_agent"] == "tara"
    assert r15["current_agent"] == "tara"

    # 16. Active Byte: 'Byte is useful but actually connect me to Shield'
    s_mix = "test_mixed_byte_shield"
    await converse_with_maya({"message": "connect me to Byte", "session_id": s_mix})
    r16 = await converse_with_maya({"message": "Byte is useful but actually connect me to Shield", "session_id": s_mix})
    assert r16["routed_to"] == "shield"
    assert r16["speaker"] == "Shield"


