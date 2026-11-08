"""A tool that cannot do its job must say so instead of returning fabricated results."""
import pytest

from backend.app.memory import embeddings
from backend.app.tools import registry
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


@pytest.fixture
def ghost(monkeypatch):
    """A tool that is declared but has no honest implementation (none exist today; this proves the machinery)."""
    monkeypatch.setitem(registry.TOOLS, "ghost_scanner", registry._off("ghost_scanner", "Ghost scanner", "x", "Security", "Not built yet."))
    return "ghost_scanner"


@pytest.mark.asyncio
async def test_a_declared_but_unimplemented_tool_says_so_and_carries_no_data(executor, ghost):
    executor.handlers[ghost] = lambda *a: (_ for _ in ()).throw(AssertionError("an unavailable tool must never run"))
    res = (await executor.execute_agent_tools("shield", [ghost], "scan the server"))[ghost]
    assert res["status"] == "unavailable" and res["unavailable"] is True and res["reason"] == "Not built yet."
    assert not (FABRICATED_FIELDS & set(res))


@pytest.mark.asyncio
async def test_unknown_tool_is_unavailable_never_a_success(executor):
    res = (await executor.execute_agent_tools("byte", ["made_up_tool"], "x"))["made_up_tool"]
    assert res["status"] == "unavailable"
    assert "success" not in str(res.get("status"))


@pytest.mark.asyncio
async def test_security_scan_of_nothing_asks_for_a_target_instead_of_reporting_secure(executor, tmp_path, monkeypatch):
    from backend.app.security.sandbox import global_security_sandbox
    (tmp_path / "ws").mkdir()
    monkeypatch.setattr(global_security_sandbox, "workspace_dir", str(tmp_path / "ws"))
    res = (await executor.execute_agent_tools("shield", ["cyber_vulnerability_scanner"], "x"))["cyber_vulnerability_scanner"]
    assert res["status"] == "needs_input" and "SECURE" not in str(res).upper().replace("NOT ", "")
    assert not (FABRICATED_FIELDS & set(res))


@pytest.mark.asyncio
async def test_shell_never_approves_or_runs_a_dangerous_command(executor):
    res = (await executor.execute_agent_tools("dev", ["system_shell"], "rm -rf /"))["system_shell"]
    assert res["status"] == "blocked"
    assert "APPROVED" not in str(res) and "output" not in res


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


def test_search_never_invents_a_result_when_nothing_is_found(monkeypatch):
    import urllib.request
    from backend.app.services import search_service

    def offline(*args, **kwargs):
        raise OSError("no network")
    monkeypatch.setattr(urllib.request, "urlopen", offline)
    svc = search_service.SearchService()
    monkeypatch.setattr(svc, "_search_searxng", lambda *a, **k: [])
    assert svc.search("zzzz nothing matches this") == []          # used to return a made-up 'Search Query:' result
