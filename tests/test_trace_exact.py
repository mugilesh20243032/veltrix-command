import pytest
from backend.app.agents.runtime import AgentRuntime
from backend.app.agents.graph import langgraph_agentic_workflow

@pytest.mark.asyncio
async def test_trace_exact_execution():
    print("==================================================")
    print("EXACT EXECUTION TRACE FOR REQUEST A AND REQUEST B")
    print("==================================================")

    runtime = AgentRuntime("maya")

    # REQUEST A
    req_a = "my project code is blue Orbit 555"
    res_a = await langgraph_agentic_workflow.ainvoke({
        "user_input": req_a,
        "current_agent": "maya",
        "conversation_history": []
    })

    print("\n--- REQUEST A: 'my project code is blue Orbit 555' ---")
    print(f"intent: {res_a.get('intent')}")
    print(f"sub_intent: {res_a.get('sub_intent')}")
    print(f"current_agent: {res_a.get('current_agent')}")
    print(f"target_agent: {res_a.get('target_agent')}")
    print(f"selected_tools: {res_a.get('selected_tools')}")
    print(f"agent_response: {res_a.get('agent_response')}")

    # REQUEST B
    req_b = "what is my project code"
    history_b = [
        {"speaker": "user", "message": "my project code is blue Orbit 555"},
        {"speaker": "Maya", "message": res_a.get("agent_response", "")}
    ]
    res_b = await langgraph_agentic_workflow.ainvoke({
        "user_input": req_b,
        "current_agent": "maya",
        "conversation_history": history_b
    })

    print("\n--- REQUEST B: 'what is my project code' ---")
    print(f"intent: {res_b.get('intent')}")
    print(f"sub_intent: {res_b.get('sub_intent')}")
    print(f"current_agent: {res_b.get('current_agent')}")
    print(f"target_agent: {res_b.get('target_agent')}")
    print(f"selected_tools: {res_b.get('selected_tools')}")
    print(f"agent_response: {res_b.get('agent_response')}")

if __name__ == "__main__":
    asyncio.run(trace_exact_execution())
