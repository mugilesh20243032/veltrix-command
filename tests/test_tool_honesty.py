"""Tools without a real backend must say so instead of returning fabricated results."""
import pytest

from backend.app.memory import embeddings
from backend.app.tools.registry import unavailable_tool_names
from backend.app.tools.tool_executor import ToolExecutor

# Fields the old canned handlers invented. None may appear in an unavailable result.
FABRICATED_FIELDS = {
    "verification_status", "confidence", "vulnerabilities_found", "alignment_check", "safety_score",
    "passed", "failed", "result", "bias_score", "code_quality_score", "okr_status", "progress",
    "risk_index", "contradictions_found", "new_status", "assigned_task", "context",
    "validation", "file_created", "hash", "graph_nodes", "waveform", "dimensions",
}


@pytest.fixture
def executor():
    return ToolExecutor()


@pytest.mark.asyncio
async def test_unavailable_tools_say_so_and_carry_no_fabricated_data(executor):
    names = unavailable_tool_names()
    assert names, "expected some tools to still be unavailable"
    out = await executor.execute_agent_tools("shield", names, "scan the server")
    assert set(out) == set(names)
    for name, res in out.items():
        assert res["status"] == "unavailable" and res["unavailable"] is True, name
        assert not (FABRICATED_FIELDS & set(res)), (name, FABRICATED_FIELDS & set(res))


@pytest.mark.asyncio
async def test_unknown_tool_is_unavailable_never_a_success(executor):
    res = (await executor.execute_agent_tools("byte", ["made_up_tool"], "x"))["made_up_tool"]
    assert res["status"] == "unavailable"
    assert "success" not in str(res.get("status"))


@pytest.mark.asyncio
async def test_security_scanner_never_claims_secure(executor):
    res = (await executor.execute_agent_tools("shield", ["cyber_vulnerability_scanner"], "x"))["cyber_vulnerability_scanner"]
    assert "SECURE" not in str(res).upper().replace("NOT ", "")  # note text may say "no check was performed"
    assert res["status"] == "unavailable"


@pytest.mark.asyncio
async def test_shell_is_not_executed_nor_approved(executor):
    res = (await executor.execute_agent_tools("dev", ["system_shell"], "rm -rf /"))["system_shell"]
    assert res["status"] == "unavailable"
    assert "APPROVED" not in str(res)


@pytest.mark.asyncio
async def test_memory_retriever_is_degraded_without_embeddings_not_a_fake_hit(executor):
    embeddings.set_embedding_provider(None)
    try:
        res = (await executor.execute_agent_tools("byte", ["memory_retriever"], "gpu temperature"))["memory_retriever"]
    finally:
        embeddings.set_embedding_provider(None)
    assert res["status"] in ("degraded", "no_memory")
    assert res["memories"] == []


@pytest.mark.asyncio
async def test_schema_inspector_reads_real_tables_and_hides_credentials(executor):
    res = (await executor.execute_agent_tools("arjun", ["db_schema_inspector"], ""))["db_schema_inspector"]
    assert res["status"] == "success"
    assert "agents" in res["tables"] and "users" not in res["tables"]
    assert any(c["name"] == "id" for c in res["columns"]["agents"])


@pytest.mark.asyncio
async def test_hash_tool_names_the_algorithm_it_really_uses(executor):
    res = (await executor.execute_agent_tools("shield", ["cipher_encryption_tool"], "abc"))["cipher_encryption_tool"]
    assert res["algorithm"] == "SHA-256"
    assert res["hash"] == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
