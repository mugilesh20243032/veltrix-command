import pytest
import asyncio
from backend.app.services.conversation_normalizer import (
    global_conversation_normalizer,
    ConversationalIntent
)
from backend.app.sessions import global_session_manager, AgentSessionStatus
from backend.app.agents.graph import langgraph_agentic_workflow
from backend.app.agents.registry import global_agent_registry
from backend.app.agents.context_compiler import global_context_compiler


@pytest.fixture(autouse=True)
def setup_registry():
    global_agent_registry.load_definitions()


# =========================================================================
# A. TECHNICAL NORMALIZATION TESTS
# =========================================================================
class TestTechnicalNormalization:
    def test_vram_phonetic_normalization(self):
        """V-ZAM, V RAM, V-RAM, and vee ram must normalize to VRAM in Byte/GPU context."""
        test_cases = [
            ("I want to know how much V-ROM actually my GPU is consuming now.", "how much VRAM"),
            ("How much V-ZAM am I using it now?", "How much VRAM am I using it now?"),
            ("Check V RAM usage", "Check VRAM usage"),
            ("What is my current V-RAM?", "What is my current VRAM?"),
            ("How much vee ram do I have?", "How much VRAM do I have?"),
        ]
        for raw, expected in test_cases:
            res = global_conversation_normalizer.normalize_transcript(raw, active_agent="byte", task_context="GPU diagnostics")
            assert expected.lower() in res["normalized_text"].lower(), f"Failed on '{raw}' -> got '{res['normalized_text']}'"
            assert any(c["replacement"] == "VRAM" for c in res["corrections"]), f"No VRAM correction in corrections for '{raw}'"

    def test_cuda_phonetic_normalization(self):
        """CODA, Coda, and coda availability must normalize to CUDA in GPU context."""
        test_cases = [
            ("Can you check whether my device have the CODA availability?", "CUDA availability"),
            ("Is Coda enabled on my machine?", "CUDA enabled"),
            ("Check coda availability please", "CUDA availability"),
        ]
        for raw, snippet in test_cases:
            res = global_conversation_normalizer.normalize_transcript(raw, active_agent="byte", task_context="GPU diagnostics")
            assert snippet.lower() in res["normalized_text"].lower(), f"Failed on '{raw}' -> got '{res['normalized_text']}'"
            assert any("CUDA" in c["replacement"] for c in res["corrections"])

    def test_specialist_name_normalization_when_active(self):
        """bite -> Byte when Byte is active; arya -> Aria; sheild -> Shield; Mayana -> Maya."""
        # 1. Byte active
        res_byte = global_conversation_normalizer.normalize_transcript(
            "No, thank you, bite. This is enough for me.",
            active_agent="byte",
            task_context="GPU diagnostics"
        )
        assert "Byte" in res_byte["normalized_text"] or "byte" in res_byte["normalized_text"].lower()
        assert any(c["replacement"] == "Byte" for c in res_byte["corrections"])

        # 2. Shield
        res_shield = global_conversation_normalizer.normalize_transcript("Ask sheild to audit", active_agent="maya")
        assert "Shield" in res_shield["normalized_text"]

        # 3. Mayana -> Maya in return context
        res_maya = global_conversation_normalizer.normalize_transcript(
            "This will be enough bite. Thank you. Just get back to Mayana.",
            active_agent="byte",
            task_context="GPU diagnostics"
        )
        assert "Maya" in res_maya["normalized_text"]
        assert "Byte" in res_maya["normalized_text"]


# =========================================================================
# B. CONTEXTUAL NORMALIZATION TESTS
# =========================================================================
class TestContextualNormalization:
    def test_freedom_usage_stt_corruption_in_byte_context(self):
        """'How much freedom am I using it now?' in Byte/GPU context must be interpreted as GPU resource/VRAM query."""
        res = global_conversation_normalizer.normalize_transcript(
            "How much freedom am I using it now?",
            active_agent="byte",
            task_context="Check GPU status and VRAM usage"
        )
        norm_text = res["normalized_text"].lower()
        assert "gpu resource" in norm_text or "vram" in norm_text

        # Intent classification
        intent_data = global_conversation_normalizer.classify_conversational_intent(
            norm_text,
            active_agent="byte"
        )
        assert intent_data["requires_tool"] is True
        assert "vram" in intent_data["interpreted_request"].lower() or "resource" in intent_data["interpreted_request"].lower()


# =========================================================================
# C. FOLLOW-UP & SESSION RESOLUTION TESTS
# =========================================================================
class TestFollowUpResolution:
    def test_short_followup_resolution(self):
        """'How much VRAM?' following a GPU status request maintains GPU context."""
        session_id = "test_sess_followup"
        global_session_manager.reset_session(session_id)
        sess = global_session_manager.create_specialist_session(
            session_id=session_id,
            agent_key="byte",
            original_request="Can you check my GPU status?",
            task_objective="Check GPU status and VRAM usage"
        )
        intent = global_conversation_normalizer.classify_conversational_intent(
            "How much VRAM?",
            active_agent="byte",
            session=sess
        )
        assert intent["intent"] == ConversationalIntent.FRESH_TELEMETRY
        assert intent["requires_fresh_data"] is True


# =========================================================================
# D. PRONOUN RESOLUTION TESTS
# =========================================================================
class TestPronounResolution:
    def test_pronoun_it_resolves_to_gpu(self):
        """'How hot is it?' resolves 'it' to GPU when Byte is active."""
        session_id = "test_sess_pronoun"
        global_session_manager.reset_session(session_id)
        sess = global_session_manager.create_specialist_session(
            session_id=session_id,
            agent_key="byte",
            original_request="Check my GPU",
            task_objective="Inspect local GPU temperature and status"
        )
        resolved = global_conversation_normalizer.resolve_pronoun_followup(
            "How hot is it?",
            active_agent="byte",
            session=sess
        )
        assert "gpu" in resolved.lower() or "temperature" in resolved.lower()

    def test_pronoun_it_resolves_to_cuda(self):
        """'Is it available?' with recent CUDA context resolves to CUDA availability."""
        recent_history = [
            {"speaker": "User", "role": "user", "message": "Does this machine support CUDA?"},
            {"speaker": "Byte", "role": "assistant", "message": "I can check your CUDA runtime."}
        ]
        resolved = global_conversation_normalizer.resolve_pronoun_followup(
            "Is it available?",
            active_agent="byte",
            recent_history=recent_history
        )
        assert "cuda" in resolved.lower()


# =========================================================================
# E. FRESH TELEMETRY VS HISTORICAL DATA TESTS
# =========================================================================
class TestFreshVsHistoricalTelemetry:
    def test_fresh_telemetry_detection(self):
        """'What temperature is it now?' and 'How much VRAM am I using currently?' must require fresh telemetry."""
        for text in [
            "What is my GPU temperature now?",
            "How much VRAM am I using currently?",
            "Check my GPU status."
        ]:
            intent = global_conversation_normalizer.classify_conversational_intent(text, active_agent="byte")
            assert intent["intent"] == ConversationalIntent.FRESH_TELEMETRY
            assert intent["requires_tool"] is True
            assert intent["requires_fresh_data"] is True

        # CUDA Check
        cuda_intent = global_conversation_normalizer.classify_conversational_intent("Is CUDA available right now?", active_agent="byte")
        assert cuda_intent["intent"] in (ConversationalIntent.CUDA_CHECK, ConversationalIntent.FRESH_TELEMETRY)
        assert cuda_intent["requires_tool"] is True
        assert cuda_intent["requires_fresh_data"] is True

    def test_historical_reference_detection(self):
        """'What temperature did you tell me earlier?' and 'Remind me again' must use previous findings."""
        for text in [
            "What temperature did you tell me earlier?",
            "Remind me again.",
            "What did you find?",
            "What were my GPU stats?"
        ]:
            intent = global_conversation_normalizer.classify_conversational_intent(text, active_agent="byte")
            assert intent["intent"] == ConversationalIntent.REFERENCE_PREVIOUS_RESULT
            assert intent["requires_fresh_data"] is False


# =========================================================================
# F. CONVERSATION CONTROL TESTS
# =========================================================================
class TestConversationControl:
    def test_return_to_maya(self):
        """'Get back to Maya' or 'Go back to Maya' classified as RETURN_TO_MAYA."""
        for phrase in ["Get back to Maya.", "Go back to Maya.", "Return to Maya."]:
            intent = global_conversation_normalizer.classify_conversational_intent(phrase, active_agent="byte")
            assert intent["intent"] == ConversationalIntent.RETURN_TO_MAYA

    def test_session_restore(self):
        """'Go back to Byte' or 'Connect me to Byte' classified as SESSION_RESTORE."""
        for phrase in ["Go back to Byte.", "Connect me to Byte.", "Let's continue with Byte."]:
            intent = global_conversation_normalizer.classify_conversational_intent(phrase, active_agent="maya")
            assert intent["intent"] == ConversationalIntent.SESSION_RESTORE


# =========================================================================
# G. CONVERSATION CLOSE TESTS
# =========================================================================
class TestConversationClose:
    def test_close_detection(self):
        """'That's enough' and 'Thank you Byte, that's enough' classified as CONVERSATION_CLOSE."""
        for phrase in [
            "That's enough.",
            "This will be enough for now.",
            "This is enough for now.",
            "No, thank you, bite. This is enough for me.",
            "I'm done.",
            "No thanks.",
            "That's all."
        ]:
            norm_res = global_conversation_normalizer.normalize_transcript(phrase, active_agent="byte")
            intent = global_conversation_normalizer.classify_conversational_intent(
                norm_res["normalized_text"],
                active_agent="byte"
            )
            assert intent["intent"] == ConversationalIntent.CONVERSATION_CLOSE
            assert intent["requires_tool"] is False

    @pytest.mark.asyncio
    async def test_close_does_not_repeat_telemetry(self):
        """Conversation close must NOT trigger fresh telemetry or dump GPU stats."""
        session_id = "test_sess_close_no_telemetry"
        global_session_manager.reset_session(session_id)
        # Create active Byte session
        global_session_manager.create_specialist_session(
            session_id=session_id,
            agent_key="byte",
            original_request="Check GPU status",
            task_objective="Check GPU status"
        )
        state = {
            "session_id": session_id,
            "user_input": "No, thank you, bite. This is enough for me.",
            "raw_user_input": "No, thank you, bite. This is enough for me.",
            "current_agent": "byte",
            "target_agent": "byte",
            "intent": "SUBAGENT_EXECUTION",
            "conversation_history": []
        }
        res = await langgraph_agentic_workflow.ainvoke(state)
        # Must produce clean polite closure without tool outputs
        assert res.get("selected_tools") == [] or not res.get("tool_outputs")
        resp = res.get("agent_response", "").lower()
        assert "you're welcome" in resp or "welcome" in resp or "here if you need" in resp
        assert "temperature is" not in resp
        assert "vram in use" not in resp


# =========================================================================
# H. CONTEXT COMPILER TESTS
# =========================================================================
class TestContextCompiler:
    def test_compiler_formats_compact_relevant_context(self):
        """ContextCompiler produces structured, compact context for specialist prompt."""
        session_id = "test_compiler_sess"
        global_session_manager.reset_session(session_id)
        sess = global_session_manager.create_specialist_session(
            session_id=session_id,
            agent_key="byte",
            original_request="Can you check my GPU status?",
            task_objective="Check local GPU status, VRAM, and CUDA",
            maya_interpretation={"target_agent": "byte", "interpreted_goal": "Inspect GPU metrics"}
        )
        sess.latest_findings = {
            "gpu_name": "NVIDIA GeForce RTX 3050 Laptop GPU",
            "vram_used_gb": 1.3,
            "vram_total_gb": 4.0,
            "temperature_c": 62,
            "cuda": "available"
        }
        compiled = global_context_compiler.compile_specialist_context(
            session=sess,
            turn_intent="REFERENCE_PREVIOUS_RESULT",
            is_restoration=False
        )
        assert "ACTIVE SPECIALIST: Byte" in compiled
        assert "RTX 3050" in compiled
        assert "62" in compiled
        assert "CUDA: available" in compiled


# =========================================================================
# I. SESSION RESTORATION & MULTI-TURN INTEGRATION
# =========================================================================
class TestMultiTurnAndRestoration:
    @pytest.mark.asyncio
    async def test_byte_session_restore_and_reminder(self):
        """
        Verify:
        1. Maya handoff recommendation
        2. Acceptance & Byte execution
        3. Follow-up reminder
        4. Return to Maya
        5. Restoration of Byte with context
        6. 'What were we checking?' answered from session findings
        7. Clean conversation close
        """
        session_id = "test_sess_full_pipeline"
        global_session_manager.reset_session(session_id)

        # Turn 1: User asks Maya to check GPU
        s1 = {
            "session_id": session_id,
            "user_input": "Hi Maya, can you check my GPU status?",
            "raw_user_input": "Hi Maya, can you check my GPU status?",
            "current_agent": "maya",
            "target_agent": "maya",
            "intent": "MAYA_DIRECT",
            "conversation_history": []
        }
        r1 = await langgraph_agentic_workflow.ainvoke(s1)
        assert r1["intent"] == "SPECIALIST_RECOMMENDATION"
        assert r1["target_agent"] == "byte"

        # Turn 2: User accepts handoff
        pending = global_session_manager.get_pending_handoff(session_id)
        assert pending is not None
        sess = global_session_manager.accept_pending_handoff(pending.handoff_id)
        assert sess.agent_key == "byte"

        s2 = {
            "session_id": session_id,
            "user_input": "Connect me to Byte.",
            "current_agent": "byte",
            "target_agent": "byte",
            "intent": "EXPLICIT_HANDOFF",
            "inherited_task": sess.original_request,
            "is_handoff_intro": True,
            "conversation_history": []
        }
        r2 = await langgraph_agentic_workflow.ainvoke(s2)
        assert r2["current_agent"] == "byte"
        assert "vram_quantization_analyzer" in r2.get("selected_tools", [])

        # Turn 3: User asks for reminder
        s3 = {
            "session_id": session_id,
            "user_input": "Remind me again.",
            "raw_user_input": "Remind me again.",
            "current_agent": "byte",
            "target_agent": "byte",
            "intent": "SUBAGENT_EXECUTION",
            "conversation_history": []
        }
        r3 = await langgraph_agentic_workflow.ainvoke(s3)
        # Should NOT execute fresh tool
        assert "vram_quantization_analyzer" not in r3.get("selected_tools", [])
        assert "3050" in r3["agent_response"] or "gpu" in r3["agent_response"].lower()

        # Turn 4: User returns to Maya
        s4 = {
            "session_id": session_id,
            "user_input": "Get back to Maya.",
            "raw_user_input": "Get back to Maya.",
            "current_agent": "byte",
            "target_agent": "byte",
            "intent": "SUBAGENT_EXECUTION",
            "conversation_history": []
        }
        r4 = await langgraph_agentic_workflow.ainvoke(s4)
        assert r4["intent"] == "RETURN_TO_MAYA"
        assert r4["current_agent"] == "maya"
        assert r4.get("maya_debrief") is not None

        # Turn 5: User restores Byte
        s5 = {
            "session_id": session_id,
            "user_input": "Go back to Byte so I can discuss with it.",
            "raw_user_input": "Go back to Byte so I can discuss with it.",
            "current_agent": "maya",
            "target_agent": "maya",
            "intent": "MAYA_DIRECT",
            "conversation_history": []
        }
        r5 = await langgraph_agentic_workflow.ainvoke(s5)
        assert r5["current_agent"] == "byte"
        assert r5.get("is_session_restored") is True

        # Turn 6: User asks what were we checking
        s6 = {
            "session_id": session_id,
            "user_input": "What were we checking?",
            "raw_user_input": "What were we checking?",
            "current_agent": "byte",
            "target_agent": "byte",
            "intent": "SUBAGENT_EXECUTION",
            "conversation_history": []
        }
        r6 = await langgraph_agentic_workflow.ainvoke(s6)
        resp6 = r6["agent_response"].lower()
        assert "gpu" in resp6
        # Does NOT repeat canned greeting
        assert "hi, i'm byte. maya connected me" not in resp6

        # Turn 7: Clean closing
        s7 = {
            "session_id": session_id,
            "user_input": "No thanks Byte, that's enough.",
            "raw_user_input": "No thanks Byte, that's enough.",
            "current_agent": "byte",
            "target_agent": "byte",
            "intent": "SUBAGENT_EXECUTION",
            "conversation_history": []
        }
        r7 = await langgraph_agentic_workflow.ainvoke(s7)
        resp7 = r7["agent_response"].lower()
        assert "you're welcome" in resp7 or "welcome" in resp7 or "here if you need" in resp7
        assert "temperature is" not in resp7
        assert "vram in use" not in resp7


# =========================================================================
# J. METRIC SEMANTICS SEPARATION TESTS
# =========================================================================
class TestMetricSemantics:
    def test_vram_does_not_equal_gpu_utilization(self):
        """VRAM inquiry must report memory (GB / % of memory), not compute utilization."""
        from backend.app.services.llm_provider import global_llm_provider
        system_prompt = (
            "You are Byte, the GPU Specialist.\n"
            "verified tool research & execution data:\n"
            "vram_quantization_analyzer: {\"vram_status\": {\"name\": \"NVIDIA GeForce RTX 3050 Laptop GPU\", "
            "\"memory_used_gb\": 2.46, \"memory_total_gb\": 4.0, \"memory_percent\": 61.5, "
            "\"utilization_percent\": 15.0, \"temperature_c\": 58, \"cuda_available\": true}}"
        )
        resp = global_llm_provider._fallback_completion("How much VRAM am I using currently?", system_prompt)
        assert "2.46 gb" in resp.lower() or "2.46" in resp
        assert "4.0 gb" in resp.lower() or "4.0" in resp or "4 gb" in resp.lower()
        # Must NOT assert that GPU is 15% VRAM or 100% occupied
        assert "100% utilization" not in resp.lower()
        assert "fully occupied" not in resp.lower()

    def test_gpu_utilization_does_not_equal_vram(self):
        """GPU utilization inquiry must report compute activity %, not memory GB."""
        from backend.app.services.llm_provider import global_llm_provider
        system_prompt = (
            "You are Byte, the GPU Specialist.\n"
            "verified tool research & execution data:\n"
            "vram_quantization_analyzer: {\"vram_status\": {\"name\": \"NVIDIA GeForce RTX 3050 Laptop GPU\", "
            "\"memory_used_gb\": 2.46, \"memory_total_gb\": 4.0, \"memory_percent\": 61.5, "
            "\"utilization_percent\": 22.0, \"temperature_c\": 58, \"cuda_available\": true}}"
        )
        resp = global_llm_provider._fallback_completion("How busy is my GPU compute utilization?", system_prompt)
        assert "22" in resp or "22.0" in resp
        assert "utilization" in resp.lower()

    def test_cuda_request_does_not_report_gpu_utilization(self):
        """CUDA request answers deterministic CUDA support without extraneous compute utilization stats."""
        from backend.app.services.llm_provider import global_llm_provider
        system_prompt = (
            "You are Byte, the GPU Specialist.\n"
            "verified tool research & execution data:\n"
            "vram_quantization_analyzer: {\"vram_status\": {\"name\": \"NVIDIA GeForce RTX 3050 Laptop GPU\", "
            "\"memory_used_gb\": 2.46, \"memory_total_gb\": 4.0, \"memory_percent\": 61.5, "
            "\"utilization_percent\": 82.0, \"temperature_c\": 58, \"cuda_available\": true}}"
        )
        resp = global_llm_provider._fallback_completion("Does my device have CUDA availability?", system_prompt)
        assert "cuda is available" in resp.lower() or "supports cuda" in resp.lower()
        # Must NOT report "currently at 82% utilization" when answering a CUDA availability question
        assert "82% utilization" not in resp.lower()


# =========================================================================
# K. SOURCE OF TRUTH & DETERMINISTIC CUDA TESTS
# =========================================================================
class TestSourceOfTruth:
    @pytest.mark.asyncio
    async def test_current_vram_executes_live_tool(self):
        """Current VRAM query triggers real vram_quantization_analyzer tool."""
        session_id = "test_sess_live_vram"
        global_session_manager.reset_session(session_id)
        global_session_manager.create_specialist_session(
            session_id=session_id,
            agent_key="byte",
            original_request="Check VRAM",
            task_objective="Check VRAM"
        )
        state = {
            "session_id": session_id,
            "user_input": "How much VRAM am I using now?",
            "raw_user_input": "How much VRAM am I using now?",
            "current_agent": "byte",
            "target_agent": "byte",
            "intent": "SUBAGENT_EXECUTION",
            "conversation_history": []
        }
        res = await langgraph_agentic_workflow.ainvoke(state)
        assert "vram_quantization_analyzer" in res.get("selected_tools", [])
        tool_out = res.get("tool_outputs", {}).get("vram_quantization_analyzer", {})
        assert tool_out.get("status") == "success"
        assert "vram_status" in tool_out

    @pytest.mark.asyncio
    async def test_cuda_uses_deterministic_check(self):
        """Tool vram_quantization_analyzer must deterministically check torch.cuda.is_available()."""
        pytest.importorskip("torch")
        from backend.app.tools.tool_executor import global_tool_executor
        res_map = await global_tool_executor.execute_agent_tools("byte", ["vram_quantization_analyzer"], "check cuda")
        res = res_map.get("vram_quantization_analyzer", {})
        assert res["status"] == "success"
        assert "cuda_available" in res
        import torch
        assert res["cuda_available"] == torch.cuda.is_available()


# =========================================================================
# L. CANONICAL AGENT IDENTITY TESTS
# =========================================================================
class TestCanonicalAgentIdentity:
    def test_byte_canonical_identity(self):
        """Byte's identity must come from canonical metadata (GPU, VRAM & CUDA Diagnostics Specialist)."""
        from backend.app.services.llm_provider import global_llm_provider
        resp = global_llm_provider._fallback_completion(
            "Who are you and what is your name actually?",
            "You are Byte, the GPU Specialist."
        )
        assert "Byte" in resp
        assert "GPU" in resp or "VRAM" in resp or "CUDA" in resp
        # Must not describe itself as exclusively a "prompt engineering" specialist
        assert "prompt engineering and model quantization for llms" not in resp.lower()


# =========================================================================
# M. DANGEROUS HARDCODING AUDIT TESTS (CATEGORY D PREVENTION)
# =========================================================================
class TestHardcodedResponsesAudit:
    def test_no_dangerous_hardcoded_numbers_in_llm_provider(self):
        """Verify no static fake temperature or VRAM values exist in llm_provider source code."""
        import inspect
        from backend.app.services import llm_provider
        source = inspect.getsource(llm_provider)

        # Ensure no static 45°C or 57°C or 62°C in return statements
        assert 'return "Your NVIDIA GPU temperature is currently 45°C."' not in source
        assert 'return "Your NVIDIA GPU temperature is currently 57°C."' not in source
        assert 'active with 1.3 GB of 4.0 GB VRAM in use at 62°C' not in source
        assert 'using about 0.8 GB of your 4.0 GB VRAM' not in source
