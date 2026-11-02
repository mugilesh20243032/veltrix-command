import pytest
from backend.app.agents.registry import global_agent_registry
from backend.app.agents.hybrid_router import global_hybrid_router

@pytest.fixture(scope="module", autouse=True)
def setup_definitions():
    global_agent_registry.load_definitions()

def test_case_1_react_dashboard():
    """1. 'Build a React dashboard.' -> Tara"""
    res = global_hybrid_router.route_query("Build a React dashboard.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert "Tara" in recs, f"Expected Tara, got {recs}"

def test_case_2_llm_architectures():
    """2. 'Research the latest LLM architectures.' -> Aria primarily"""
    res = global_hybrid_router.route_query("I want to research the latest LLM architectures and understand which approaches are most promising.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Aria", f"Expected Aria as primary, got {recs}"
    assert len(recs) <= 2, f"Expected at most 2 recommendations, got {len(recs)}"

def test_case_3_nvidia_stock_performance():
    """3. 'Analyze NVIDIA stock performance.' -> Warren"""
    res = global_hybrid_router.route_query("Analyze NVIDIA stock performance and understand the current market trends.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Warren", f"Expected Warren, got {recs}"
    assert "Parker" not in recs, f"Parker should NOT be recommended for stock performance analysis"

def test_case_4_nvidia_gpu_architecture():
    """4. 'Analyze NVIDIA GPU architecture.' -> Byte"""
    res = global_hybrid_router.route_query("Analyze NVIDIA GPU architecture.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Byte", f"Expected Byte, got {recs}"

def test_case_5_multi_domain_stock_and_gpu():
    """5. 'Analyze NVIDIA stock performance and GPU architecture.' -> Warren + Byte"""
    res = global_hybrid_router.route_query("Analyze NVIDIA stock performance and GPU architecture.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert "Warren" in recs, f"Expected Warren in multi-domain request, got {recs}"
    assert "Byte" in recs, f"Expected Byte in multi-domain request, got {recs}"

def test_case_6_security_audit():
    """6. 'Perform a security audit of my FastAPI application.' -> Shield"""
    res = global_hybrid_router.route_query("Perform a security audit of my FastAPI application and identify potential vulnerabilities.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Shield", f"Expected Shield, got {recs}"
    assert "Felix" not in recs, f"Felix should NOT be primary for security audit"

def test_case_7_api_vulnerabilities():
    """7. 'Find vulnerabilities in my API.' -> Shield"""
    res = global_hybrid_router.route_query("Find vulnerabilities in my API.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Shield", f"Expected Shield, got {recs}"

def test_case_8_agent_pipeline():
    """8. 'Design an AI agent pipeline.' -> Felix"""
    res = global_hybrid_router.route_query("Design an AI agent pipeline.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Felix", f"Expected Felix, got {recs}"

def test_case_9_platform_architecture():
    """9. 'Design the architecture of my AI platform.' -> Architect"""
    res = global_hybrid_router.route_query("Design the architecture of my AI platform.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Architect", f"Expected Architect, got {recs}"

def test_case_10_optimize_inference():
    """10. 'Optimize LLM inference performance.' -> Byte"""
    res = global_hybrid_router.route_query("Optimize LLM inference performance.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Byte", f"Expected Byte, got {recs}"

def test_case_11_social_media_trends():
    """11. 'Analyze social media trends around NVIDIA.' -> Parker"""
    res = global_hybrid_router.route_query("Analyze social media trends around NVIDIA.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Parker", f"Expected Parker for social media trends, got {recs}"

def test_case_12_ambiguous_optimize_ai_system():
    """12. 'I want to optimize my AI system.' -> clarification"""
    res = global_hybrid_router.route_query("I want to optimize my AI system.")
    assert len(res.get("recommended_agents", [])) == 0, "Ambiguous query should return 0 recommendations and trigger clarification"
    assert res.get("agent_response") is not None, "Expected clarification response text"
    assert "what would you like to optimize" in res.get("agent_response").lower()

def test_case_13_ambiguous_who_should_i_talk_to():
    """13. 'Who should I talk to?' -> clarification"""
    res = global_hybrid_router.route_query("Who should I talk to?")
    assert len(res.get("recommended_agents", [])) == 0, "Ambiguous query should return 0 recommendations and trigger clarification"
    assert res.get("agent_response") is not None, "Expected clarification response text"

def test_case_14_self_correction_challenge():
    """14. 'Are you sure Parker is the right specialist for stock analysis?' -> re-evaluate and correct to Warren"""
    res = global_hybrid_router.route_query("Are you sure Parker is the right specialist for stock analysis?")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert "Warren" in recs, f"Expected Warren after self-correction challenge, got {recs}"
    assert res.get("agent_response") is not None

# --- FOCUSED TESTS A THROUGH E ---

def test_a_llm_inference_vram_quantization():
    """TEST A: Capability specificity for LLM inference, quantization, VRAM -> Byte over Aria"""
    prompt = "My LLM inference is too slow and uses too much VRAM. I want to optimize quantization, inference speed and memory usage."
    res = global_hybrid_router.route_query(prompt)
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Byte", f"Expected Byte as primary specialist for quantization & VRAM optimization, got {recs}"

def test_b_architecture_decided_security_weaknesses():
    """TEST B: Security audit with architecture already decided -> Shield over Architect"""
    prompt = "My application architecture is already decided. I specifically need someone to identify authentication problems, authorization issues, API vulnerabilities and security weaknesses."
    res = global_hybrid_router.route_query(prompt)
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Shield", f"Expected Shield as primary for security weakness audit, got {recs}"
    assert "Architect" not in recs or recs.index("Architect") > 0, f"Architect should not outrank Shield when architecture is already decided"

def test_c_stock_analysis_challenge_reconsideration():
    """TEST C: User challenge to financial stock analysis recommendation -> re-evaluates & confirms Warren"""
    history = [
        {"role": "user", "content": "I want to analyze NVIDIA stock performance."},
        {"role": "assistant", "content": "I recommend Warren (Financial Markets Specialist)."}
    ]
    challenge_prompt = "Are you sure that's the right specialist for financial market analysis? Please reconsider the request."
    res = global_hybrid_router.route_query(challenge_prompt, conversation_history=history)
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert "Warren" in recs, f"Expected Warren after re-evaluation, got {recs}"
    assert res.get("agent_response") is not None
    assert "warren" in res.get("agent_response").lower()

def test_d_security_vulnerabilities_challenge_reconsideration():
    """TEST D: User challenge on security vulnerabilities -> re-evaluates & updates recommendation to Shield"""
    history = [
        {"role": "user", "content": "My application architecture is already decided. I need help identifying API security vulnerabilities."},
        {"role": "assistant", "content": "I recommend Architect for this."}
    ]
    challenge_prompt = "I think Shield is better for this."
    res = global_hybrid_router.route_query(challenge_prompt, conversation_history=history)
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Shield", f"Expected Shield after re-evaluation, got {recs}"
    assert res.get("agent_response") is not None
    assert "shield" in res.get("agent_response").lower()

def test_e_optimize_ai_system_clarification():
    """TEST E: Ambiguous 'I want to optimize my AI system.' -> returns clarification"""
    prompt = "I want to optimize my AI system."
    res = global_hybrid_router.route_query(prompt)
    assert len(res.get("recommended_agents", [])) == 0, f"Expected 0 recommendations for ambiguous query, got {res.get('recommended_agents')}"
    assert res.get("agent_response") is not None
    assert "what would you like to optimize" in res.get("agent_response").lower()

def test_f_react_dashboard_challenge_reconsideration():
    """TEST F: Routing challenge for React dashboard connected to Architect -> Maya re-evaluates to Tara"""
    history = [
        {"role": "user", "content": "I want to build a react dashboard for my project with charts and clean UI."},
        {"role": "assistant", "content": "I recommend Architect (System Architecture Specialist)."}
    ]
    challenge_prompt = "actually I said before that I want to build a react dashboard for my project but why you actually connected me with the architect instead of Tara"
    res = global_hybrid_router.route_query(challenge_prompt, conversation_history=history)
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert "Tara" in recs, f"Expected Tara after re-evaluation, got {recs}"
    assert res.get("agent_response") is not None
    assert "tara" in res.get("agent_response").lower()

def test_g_real_react_dashboard_prompt():
    """TEST G: Complex natural React dashboard prompt with 'so what should I talk to' -> Tara"""
    prompt = "actually I want to build a react dashboard for my project with the charts filters responsive design and clean UI so what should I talk to"
    res = global_hybrid_router.route_query(prompt)
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Tara", f"Expected Tara as top match for React dashboard, got {recs}"

# --- Comprehensive Direct-Answer vs Specialist Routing Tests (1 to 14) ---

def test_req_test_1_math_direct_answer():
    """TEST 1: 'What is 2 + 2?' -> MAYA_DIRECT (no specialist, agent_response is None)"""
    res = global_hybrid_router.route_query("What is 2 + 2?")
    assert res.get("intent") == "MAYA_DIRECT"
    assert res.get("target_agent") == "maya"
    assert len(res.get("recommended_agents", [])) == 0
    assert res.get("agent_response") is None

def test_req_test_2_capital_france_direct_answer():
    """TEST 2: 'What is the capital of France?' -> MAYA_DIRECT"""
    res = global_hybrid_router.route_query("What is the capital of France?")
    assert res.get("intent") == "MAYA_DIRECT"
    assert res.get("target_agent") == "maya"
    assert len(res.get("recommended_agents", [])) == 0
    assert res.get("agent_response") is None

def test_req_test_3_largest_planet_direct_answer():
    """TEST 3: 'What is the largest planet in our solar system?' -> MAYA_DIRECT (not optimization clarification)"""
    res = global_hybrid_router.route_query("What is the largest planet in our solar system?")
    assert res.get("intent") == "MAYA_DIRECT"
    assert res.get("target_agent") == "maya"
    assert len(res.get("recommended_agents", [])) == 0
    assert res.get("agent_response") is None

def test_req_test_4_romeo_juliet_direct_answer():
    """TEST 4: 'Who wrote Romeo and Juliet?' -> MAYA_DIRECT"""
    res = global_hybrid_router.route_query("Who wrote Romeo and Juliet?")
    assert res.get("intent") == "MAYA_DIRECT"
    assert res.get("target_agent") == "maya"
    assert len(res.get("recommended_agents", [])) == 0
    assert res.get("agent_response") is None

def test_req_test_5_joke_direct_answer():
    """TEST 5: 'Tell me a short joke.' -> MAYA_DIRECT"""
    res = global_hybrid_router.route_query("Tell me a short joke.")
    assert res.get("intent") == "MAYA_DIRECT"
    assert res.get("target_agent") == "maya"
    assert len(res.get("recommended_agents", [])) == 0
    assert res.get("agent_response") is None

def test_req_test_6_optimize_ai_system_clarification():
    """TEST 6: 'I want to optimize my AI system.' -> Clarification question"""
    res = global_hybrid_router.route_query("I want to optimize my AI system.")
    assert len(res.get("recommended_agents", [])) == 0
    assert res.get("agent_response") is not None
    assert "what would you like to optimize" in res.get("agent_response").lower()

def test_req_test_7_llm_inference_vram_byte():
    """TEST 7: 'My LLM inference is slow and uses too much VRAM.' -> Byte"""
    res = global_hybrid_router.route_query("My LLM inference is slow and uses too much VRAM.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Byte", f"Expected Byte, got {recs}"

def test_req_test_8_multi_agent_pipeline_forge():
    """TEST 8: 'My multi-agent pipeline is inefficient.' -> Felix"""
    res = global_hybrid_router.route_query("My multi-agent pipeline is inefficient.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Felix", f"Expected Felix, got {recs}"

def test_req_test_9_architecture_ai_platform_architect():
    """TEST 9: 'I want to design the overall architecture of my AI platform.' -> Architect"""
    res = global_hybrid_router.route_query("I want to design the overall architecture of my AI platform.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Architect", f"Expected Architect, got {recs}"

def test_req_test_10_api_security_audit_shield():
    """TEST 10: 'I want to perform an API security audit.' -> Shield"""
    res = global_hybrid_router.route_query("I want to perform an API security audit.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Shield", f"Expected Shield, got {recs}"

def test_req_test_11_react_dashboard_tara():
    """TEST 11: 'I want to build a React dashboard with charts and responsive UI.' -> Tara"""
    res = global_hybrid_router.route_query("I want to build a React dashboard with charts and responsive UI.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Tara", f"Expected Tara, got {recs}"

def test_req_test_12_latest_llm_research_aria():
    """TEST 12: 'I want to research the latest LLM architectures.' -> Aria"""
    res = global_hybrid_router.route_query("I want to research the latest LLM architectures.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Aria", f"Expected Aria, got {recs}"

def test_req_test_13_nvidia_stock_warren():
    """TEST 13: 'I want to analyze NVIDIA stock performance and valuation.' -> Warren"""
    res = global_hybrid_router.route_query("I want to analyze NVIDIA stock performance and valuation.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Warren", f"Expected Warren, got {recs}"

def test_req_test_14_online_discussions_pulse():
    """TEST 14: 'I want to analyze online discussions and viral narratives around NVIDIA.' -> Parker"""
    res = global_hybrid_router.route_query("I want to analyze online discussions and viral narratives around NVIDIA.")
    recs = [r["name"] for r in res.get("recommended_agents", [])]
    assert recs[0] == "Parker", f"Expected Parker, got {recs}"

