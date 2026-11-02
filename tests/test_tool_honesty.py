"""Tools without a real backend must say so instead of returning fabricated results."""
import pytest

from backend.app.memory import embeddings
from backend.app.tools.tool_executor import SIMULATED_TOOLS, ToolExecutor

# Fields the old canned handlers invented. None may appear in a simulated result.
FABRICATED_FIELDS = {
    "verification_status", "confidence", "vulnerabilities_found", "alignment_check", "safety_score",
    "passed", "failed", "result", "bias_score", "code_quality_score", "okr_status", "progress",
    "risk_index", "contradictions_found", "new_status", "assigned_task", "context",
}


@pytest.fixture
def executor():
    return ToolExecutor()


def test_every_simulated_tool_is_a_registered_tool(executor):
    assert SIMULATED_TOOLS <= set(executor.handlers), SIMULATED_TOOLS - set(executor.handlers)


@pytest.mark.asyncio
async def test_simulated_tools_report_simulated_with_no_fabricated_data(executor):
    out = await executor.execute_agent_tools("shield", sorted(SIMULATED_TOOLS), "scan the server")
    assert set(out) == set(SIMULATED_TOOLS)
    for name, res in out.items():
        assert res["status"] == "simulated" and res["simulated"] is True, name
        assert not (FABRICATED_FIELDS & set(res)), (name, FABRICATED_FIELDS & set(res))


@pytest.mark.asyncio
async def test_security_scanner_never_claims_secure(executor):
    res = (await executor.execute_agent_tools("shield", ["cyber_vulnerability_scanner"], "x"))["cyber_vulnerability_scanner"]
    assert "SECURE" not in str(res).upper().replace("NOT ", "")  # note text may say "no check was performed"
    assert res["status"] == "simulated"


@pytest.mark.asyncio
async def test_memory_retriever_is_degraded_without_embeddings_not_a_fake_hit(executor):
    embeddings.set_embedding_provider(None)
    try:
        res = (await executor.execute_agent_tools("byte", ["memory_retriever"], "gpu temperature"))["memory_retriever"]
    finally:
        embeddings.set_embedding_provider(None)
    assert res["status"] in ("degraded", "no_memory")
    assert res["memories"] == []
