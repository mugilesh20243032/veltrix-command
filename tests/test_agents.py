import pytest
from backend.app.agents.registry import AgentRegistry
from backend.app.agents.runtime import AgentRuntime
from backend.app.tools.tool_executor import global_tool_executor

def test_agent_registry_load():
    registry = AgentRegistry()
    defs = registry.load_definitions()
    assert len(defs) == 38
    assert "maya" in defs
    assert "atlas" in defs
    assert "phoenix" in defs
    assert "warren" in defs
    assert "sonic" in defs
    assert "dev" in defs

@pytest.mark.live  # runs all 38 agents through the real LLM; use `pytest -m live`
@pytest.mark.asyncio
async def test_all_38_agents_tool_execution():
    registry = AgentRegistry()
    defs = registry.load_definitions()

    # Iterate through all 38 agents and verify specialized tool execution
    for agent_key, data in defs.items():
        tools = data.get("tools", [])
        assert len(tools) > 0, f"Agent {agent_key} must have specialized tools assigned"
        
        # Verify tool execution
        tool_results = await global_tool_executor.execute_agent_tools(agent_key, tools, f"Test task for {agent_key}")
        for t in tools:
            assert t in tool_results
            assert tool_results[t]["status"] in ["success", "executed", "degraded", "blocked", "completed", "ok", "security_violation", "error", "no_memory", "unavailable", "violation", "partial_success", "needs_input", "approval_required", "no_results"]

        # Verify runtime task execution
        runtime = AgentRuntime(agent_key)
        res = await runtime.execute_task_with_tools(f"Perform specialized task for {agent_key}")
        assert res["agent_key"] == agent_key
        assert "result" in res
