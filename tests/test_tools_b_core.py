"""Phase B: guards, drafting tools and evidence-checked judgement tools."""
import os
import socket

import pytest

from backend.app.security.sandbox import CommandSandbox, SecuritySandboxError
from backend.app.tools.impl import _common, analysis, documents
from backend.app.tools.registry import TOOLS, UNAVAILABLE
from backend.app.tools.tool_executor import ToolExecutor
from tools_b_support import DownLLM, FakeLLM, js, run, use_llm


@pytest.fixture
def ex():
    return ToolExecutor()


@pytest.fixture
def ws(tmp_path, monkeypatch):
    """A throw-away workspace and documents folder."""
    from backend.app.security.sandbox import global_security_sandbox
    work, docs = tmp_path / "workspace", tmp_path / "documents"
    work.mkdir()
    docs.mkdir()
    monkeypatch.setattr(global_security_sandbox, "workspace_dir", str(work))
    monkeypatch.setenv("DOCUMENTS_DIR", str(docs))
    return work, docs


# ── nothing is left unimplemented ─────────────────────────────────────────────

def test_every_tool_has_a_real_implementation():
    assert [s.name for s in TOOLS.values() if s.status == UNAVAILABLE] == []
    assert len(ToolExecutor().handlers) == len(TOOLS) == 60


def test_the_tool_selector_describes_every_tool_from_the_registry_not_a_hand_written_list():
    from backend.app.agents.registry import global_agent_registry
    from backend.app.tools.registry import selector_description
    for key, definition in global_agent_registry.definitions.items():
        for name in definition.get("tools") or []:
            text = selector_description(name)
            assert TOOLS[name].description in text, (key, name)
            assert "Domain-specific execution tool" not in text, (key, name)
    assert "approval" in selector_description("test_runner").lower()
    assert "never select" in selector_description("not_a_tool").lower()
    import inspect
    from backend.app.agents import graph
    assert "TOOL_DESCRIPTIONS" not in inspect.getsource(graph)         # the old 8-entry dict must stay gone


@pytest.mark.parametrize("sentence,path", [
    ("Is ../../etc/passwd inside the workspace?", "../../etc/passwd"), ("Is /etc/passwd inside the workspace?", "/etc/passwd"),
    ("Can the agent read notes/todo.txt?", "notes/todo.txt"), (r"Check C:\Windows\System32\cmd.exe please", r"C:\Windows\System32\cmd.exe"),
    ("Is report.pdf allowed", "report.pdf"), ("Is it safe?", None),
])
def test_the_path_is_found_inside_a_sentence(sentence, path):
    assert _common.extract_path_candidate(sentence) == path


@pytest.mark.asyncio
async def test_jail_checker_judges_the_path_in_the_sentence_not_the_whole_sentence(ex, ws):
    inside = await run(ex, "security_jail_checker", "Is notes/todo.txt inside the workspace?")
    assert inside["status"] == "success" and inside["contained"] is True and inside["path"] == "notes/todo.txt"
    for outside in ("Is ../../etc/passwd inside the workspace?", "Is /etc/passwd inside the workspace?"):
        res = await run(ex, "security_jail_checker", outside)
        assert res["status"] == "violation" and res["contained"] is False, outside
    assert (await run(ex, "security_jail_checker", "Is it safe?"))["status"] == "needs_input"


@pytest.mark.parametrize("message,code", [
    ("Execute this Python code in the sandbox:\n```python\nprint(6 * 7)\n```", "print(6 * 7)"),
    ("run ```py\nx = 2\nprint(x)\n``` please", "x = 2\nprint(x)"),
    ("```\nprint('plain fence')\n```", "print('plain fence')"),
    ("print(1 + 1)", "print(1 + 1)"),                                         # already valid Python
])
def test_the_code_is_taken_from_the_message_not_the_sentence_around_it(message, code):
    assert _common.extract_python(message) == code


@pytest.mark.parametrize("message", ["Execute this Python code in the sandbox", "please run my script", "```\n```", ""])
def test_a_sentence_about_code_is_never_run_as_code(message):
    with pytest.raises(_common.ToolNeedsInput):
        _common.extract_python(message)


@pytest.mark.asyncio
async def test_the_sandbox_receives_only_the_code(ex, monkeypatch):
    from backend.app.security import sandbox_manager
    seen = {}

    async def fake_execute(code, *a, **k):
        seen["code"] = code
        return {"stdout": "42\n"}
    monkeypatch.setattr(sandbox_manager.global_sandbox_manager, "execute_python_code", fake_execute)
    res = await run(ex, "ast_code_sandbox", "Execute this Python code in the sandbox:\n```python\nprint(6 * 7)\n```")
    assert res["status"] == "success" and seen["code"] == "print(6 * 7)" and "42" in str(res["sandbox_execution"])
    assert (await run(ex, "ast_code_sandbox", "Execute this Python code"))["status"] == "needs_input"


def test_tools_that_execute_code_or_reset_state_need_approval():
    for name in ("test_runner", "pipeline_executor", "context_reset", "agent_restart"):
        assert TOOLS[name].needs_approval and TOOLS[name].approval_prompt, name
    for s in TOOLS.values():
        if s.kind == "destructive":
            assert s.needs_approval, s.name


# ── guards ────────────────────────────────────────────────────────────────────

def test_path_jail_blocks_escapes_siblings_and_symlinks(tmp_path):
    base = tmp_path / "workspace"
    base.mkdir()
    (tmp_path / "workspace_evil").mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("x")
    box = CommandSandbox(str(base))
    (base / "ok.txt").write_text("hi")
    assert box.validate_path_jail(str(base / "ok.txt")) == os.path.realpath(base / "ok.txt")
    assert box.validate_path_jail("ok.txt").endswith("ok.txt")                     # relative paths resolve inside
    for bad in (str(tmp_path / "workspace_evil" / "x"), "../secret.txt", str(outside), "/etc/passwd"):
        with pytest.raises(SecuritySandboxError):
            box.validate_path_jail(bad)
    os.symlink(outside, base / "link.txt")
    with pytest.raises(SecuritySandboxError):
        box.validate_path_jail("link.txt")                                         # symlink pointing out


@pytest.mark.parametrize("url", ["http://localhost:8000/x", "http://127.0.0.1/", "http://10.0.0.5/", "http://169.254.169.254/latest/meta-data",
                                 "http://192.168.1.1/", "http://[::1]/", "ftp://example.com/x", "file:///etc/passwd"])
def test_internal_and_non_web_urls_are_refused(url):
    with pytest.raises(_common.ToolBlocked):
        _common.assert_public_url(url)


def test_a_public_address_is_allowed():
    assert _common.assert_public_url("http://8.8.8.8/").startswith("http://8.8.8.8")


@pytest.mark.asyncio
async def test_page_reader_refuses_internal_addresses(ex):
    res = await run(ex, "page_reader", "http://ollama:11434/api/tags")
    assert res["status"] in ("blocked", "unavailable")      # blocked if it resolves privately, unavailable if the name does not resolve
    assert "content" not in res


@pytest.mark.asyncio
async def test_the_model_being_down_is_never_presented_as_an_answer(monkeypatch):
    llm = use_llm(monkeypatch, DownLLM("x"))
    with pytest.raises(_common.ToolUnavailable):
        await _common.ask_model("hello")
    assert llm.fallback_count == 1


def test_json_parsing_tolerates_how_small_models_actually_answer():
    parse = _common._first_json_object
    assert parse('Sure! {"a": 1}') == {"a": 1}
    assert parse('```json\n{"a": {"b": [1, 2]}}\n```') == {"a": {"b": [1, 2]}}
    assert parse('{"why": "a } brace and a { brace inside a string", "a": 1}')["a"] == 1
    assert parse("[]") is None                                                  # a bare list is not an object...
    assert parse("[]", "items") == {"items": []}                                # ...unless the caller says which key it belongs to
    assert parse('[{"a": 1}]', "items") == {"items": [{"a": 1}]}
    assert parse('Here you go: [1, 2] and then {"k": 2}', "items") == {"items": [1, 2]}
    assert parse("no json here", "items") is None and parse("{broken", "items") is None


@pytest.mark.asyncio
async def test_a_bare_list_answer_is_accepted_for_list_valued_tools(ex, monkeypatch):
    use_llm(monkeypatch, FakeLLM("[]"))
    res = await run(ex, "contradiction_detector", "The office opens at nine every day.\nParking is free for staff.")
    assert res["status"] == "success" and res["contradictions"] == []
    use_llm(monkeypatch, FakeLLM('[{"a": 1, "b": 2, "why": "different times"}]'))
    res = await run(ex, "contradiction_detector", "The office opens at nine every day.\nThe office opens at noon every day.")
    assert len(res["contradictions"]) == 1


@pytest.mark.asyncio
async def test_tool_model_calls_wait_longer_than_a_chat_reply(monkeypatch):
    llm = use_llm(monkeypatch, FakeLLM("fine"))
    await _common.ask_model("draft something")
    assert llm.calls[0]["timeout"] == 60.0
    await _common.ask_model("quick", timeout=5)
    assert llm.calls[1]["timeout"] == 5


def test_quote_grounding():
    text = "The  product is the BEST in the world, everyone agrees."
    assert _common.quote_is_grounded("the best in the world", text)
    assert not _common.quote_is_grounded("nobody likes it at all", text)
    assert not _common.quote_is_grounded("the", text)                              # too short to count as evidence


# ── drafting ──────────────────────────────────────────────────────────────────

LONG = ("# Plan\n\n" + "This section explains the approach in plain words and covers goals, steps and risks. " * 8)


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", ["doc_gen", "technical_doc_gen", "press_release_gen", "architecture_blueprint_gen", "narrative_generator"])
async def test_drafting_tools_write_what_the_model_wrote(ex, ws, monkeypatch, tool):
    llm = use_llm(monkeypatch, FakeLLM(LONG))
    res = await run(ex, tool, "a launch plan for our new voice assistant", agent="writer")
    assert res["status"] == "success" and res["words"] >= 60
    path = res["file_created"]
    assert os.path.isfile(path) and path.endswith(".md") and open(path, encoding="utf-8").read().strip() == LONG.strip()
    assert "launch plan" in llm.calls[0]["prompt"]


@pytest.mark.asyncio
async def test_a_stub_is_not_saved_as_a_finished_document(ex, ws, monkeypatch):
    use_llm(monkeypatch, FakeLLM("Sure! Here you go."))
    res = await run(ex, "doc_gen", "write the quarterly report for the team")
    assert res["status"] == "unavailable" and "file_created" not in res
    assert os.listdir(ws[1]) == []


@pytest.mark.asyncio
async def test_drafting_with_the_model_down_creates_nothing(ex, ws, monkeypatch):
    use_llm(monkeypatch, DownLLM("x"))
    res = await run(ex, "doc_gen", "write the quarterly report for the team")
    assert res["status"] == "unavailable" and os.listdir(ws[1]) == []


@pytest.mark.asyncio
async def test_drafting_asks_for_a_topic_instead_of_inventing_one(ex, ws, monkeypatch):
    llm = use_llm(monkeypatch, FakeLLM(LONG))
    res = await run(ex, "doc_gen", "hi")
    assert res["status"] == "needs_input" and llm.calls == []


GOOD_CSS = ".card { background: rgba(18,24,38,.6); backdrop-filter: blur(16px); border: 1px solid rgba(255,255,255,.1); }"


@pytest.mark.asyncio
async def test_css_is_validated_before_it_is_saved(ex, ws, monkeypatch):
    use_llm(monkeypatch, FakeLLM(f"```css\n{GOOD_CSS}\n```"))
    ok = await run(ex, "css_glassmorphic_gen", "a frosted glass card")
    assert ok["status"] == "success" and ok["rules"] == 1 and open(ok["file_created"]).read().strip() == GOOD_CSS
    for bad in (".a { color: red;", "@import url(http://evil.example/x.css); .a { color: red; }", ".a { background: url(https://evil.example/p.png); }",
                ".a { width: expression(alert(1)); }", "no rules here"):
        use_llm(monkeypatch, FakeLLM(f"```css\n{bad}\n```"))
        res = await run(ex, "css_glassmorphic_gen", "a frosted glass card")
        assert res["status"] == "unavailable", bad


DIRTY_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" onload="alert(1)">'
             '<script>alert(1)</script><rect x="5" y="5" width="50" height="50" fill="red" onclick="steal()"/>'
             '<a href="javascript:alert(1)"><circle cx="50" cy="50" r="20"/></a>'
             '<foreignObject><div>hi</div></foreignObject><image href="http://evil.example/p.png"/>'
             '<circle cx="70" cy="70" r="10" fill="url(http://evil.example/g)"/></svg>')


@pytest.mark.asyncio
async def test_a_rejected_first_draft_gets_one_retry_that_says_why(ex, ws, monkeypatch):
    llm = use_llm(monkeypatch, FakeLLM("Sorry, I cannot draw.", f"<svg xmlns='http://www.w3.org/2000/svg'><rect width='10' height='10'/><circle r='5'/><circle r='2'/></svg>"))
    res = await run(ex, "visual_asset_synth", "a red square with two dots")
    assert res["status"] == "success" and len(llm.calls) == 2
    assert "rejected because" in llm.calls[1]["prompt"] and "no <svg>" in llm.calls[1]["prompt"]


@pytest.mark.asyncio
async def test_two_rejected_drafts_still_save_nothing(ex, ws, monkeypatch):
    llm = use_llm(monkeypatch, FakeLLM("no", "still no"))
    for tool, query in (("visual_asset_synth", "a red square"), ("css_glassmorphic_gen", "a glass card"), ("doc_gen", "write the quarterly report for the team")):
        assert (await run(ex, tool, query))["status"] == "unavailable", tool
    assert len(llm.calls) == 6 and os.listdir(ws[1]) == []                      # exactly two tries each, and nothing written


@pytest.mark.asyncio
async def test_a_stub_document_is_retried_and_a_long_second_try_is_saved(ex, ws, monkeypatch):
    llm = use_llm(monkeypatch, FakeLLM("Sure! Here you go.", LONG))
    res = await run(ex, "doc_gen", "write the quarterly report for the team")
    assert res["status"] == "success" and res["words"] >= 60 and len(llm.calls) == 2
    assert "only 4 words" in llm.calls[1]["prompt"]


def test_svg_is_stripped_of_scripts_events_links_and_remote_references():
    clean = documents.sanitize_svg(DIRTY_SVG).lower()
    for forbidden in ("script", "onload", "onclick", "javascript", "foreignobject", "<image", "<a ", "href", "evil.example"):
        assert forbidden not in clean, forbidden
    assert "<rect" in clean and "<circle" in clean


@pytest.mark.asyncio
async def test_svg_tool_saves_a_sanitised_file_and_refuses_junk(ex, ws, monkeypatch):
    use_llm(monkeypatch, FakeLLM(f"Here it is:\n{DIRTY_SVG}"))
    res = await run(ex, "visual_asset_synth", "a red square and circles", agent="pixel")
    assert res["status"] == "success" and "script" not in open(res["file_created"]).read().lower()
    assert "not a photographic" in res["note"]
    for junk in ("I cannot draw.", "<svg><rect></svg>", "<svg xmlns='http://www.w3.org/2000/svg'><rect/></svg>"):
        use_llm(monkeypatch, FakeLLM(junk))
        assert (await run(ex, "visual_asset_synth", "a red square"))["status"] == "unavailable", junk


# ── evidence-checked judgement ────────────────────────────────────────────────

SOURCES = [{"title": "Moon facts", "url": "https://example.org/moon", "snippet": "The Moon orbits the Earth every 27 days."},
           {"title": "Cheese", "url": "https://example.org/cheese", "snippet": "Cheese is made from milk."}]


def fake_search(results):
    async def _search(query, limit=6, category="general"):
        return list(results)
    return _search


@pytest.mark.asyncio
async def test_fact_check_reports_the_verdict_with_the_sources_it_relied_on(ex, monkeypatch):
    monkeypatch.setattr(analysis, "real_search", fake_search(SOURCES))
    use_llm(monkeypatch, FakeLLM(js(verdict="supported", reasoning="Source 1 says so.", evidence=[1])))
    res = await run(ex, "fact_checker", "The Moon orbits the Earth.")
    assert res["status"] == "success" and res["verdict"] == "supported"
    assert res["evidence"] == [{"title": "Moon facts", "url": "https://example.org/moon"}]
    assert len(res["sources_considered"]) == 2


@pytest.mark.asyncio
async def test_a_verdict_without_cited_evidence_is_not_accepted(ex, monkeypatch):
    monkeypatch.setattr(analysis, "real_search", fake_search(SOURCES))
    use_llm(monkeypatch, FakeLLM(js(verdict="supported", reasoning="Trust me.", evidence=[]), ))
    res = await run(ex, "fact_checker", "The Moon is made of cheese.")
    assert res["verdict"] == "insufficient" and "without citing any source" in res["note"]
    use_llm(monkeypatch, FakeLLM(js(verdict="supported", reasoning="x", evidence=[7, "nine"])))
    assert (await run(ex, "fact_checker", "The Moon is made of cheese."))["verdict"] == "insufficient"   # invented source numbers


@pytest.mark.asyncio
async def test_fact_check_without_any_sources_does_not_ask_the_model_to_guess(ex, monkeypatch):
    monkeypatch.setattr(analysis, "real_search", fake_search([]))
    llm = use_llm(monkeypatch, FakeLLM(js(verdict="supported", evidence=[1])))
    res = await run(ex, "fact_checker", "A completely obscure claim about nothing.")
    assert res["status"] == "degraded" and res["verdict"] == "insufficient_evidence" and llm.calls == []


@pytest.mark.asyncio
async def test_malformed_model_output_is_a_failure_not_a_guess(ex, monkeypatch):
    monkeypatch.setattr(analysis, "real_search", fake_search(SOURCES))
    use_llm(monkeypatch, FakeLLM("I think it is probably true, honestly."))
    assert (await run(ex, "fact_checker", "The Moon orbits the Earth."))["status"] == "unavailable"


@pytest.mark.asyncio
async def test_contradiction_pairs_are_validated(ex, monkeypatch):
    text = "The office opens at nine every day.\nThe office opens at noon every day.\nParking is free for staff."
    use_llm(monkeypatch, FakeLLM(js(contradictions=[{"a": 1, "b": 2, "why": "Different opening times."}, {"a": 2, "b": 2, "why": "self"},
                                                    {"a": 1, "b": 9, "why": "no such statement"}])))
    res = await run(ex, "contradiction_detector", text)
    assert res["statements_compared"] == 3 and len(res["contradictions"]) == 1
    assert "nine" in res["contradictions"][0]["statement_a"] and "noon" in res["contradictions"][0]["statement_b"]


@pytest.mark.asyncio
async def test_contradiction_detector_needs_two_statements(ex, monkeypatch):
    llm = use_llm(monkeypatch, FakeLLM(js(contradictions=[])))
    res = await run(ex, "contradiction_detector", "Only one statement is given here.")
    assert res["status"] == "needs_input" and llm.calls == []


REVIEW_TEXT = "Our product is the best in the world. Everyone agrees that competitors are useless. Pricing starts at ten dollars."


@pytest.mark.asyncio
@pytest.mark.parametrize("tool,category", [("bias_detector", "loaded_language"), ("critical_evaluation_suite", "overreach"), ("ai_ethics_verifier", "deception")])
async def test_reviews_keep_only_findings_that_quote_the_text(ex, monkeypatch, tool, category):
    use_llm(monkeypatch, FakeLLM(js(findings=[
        {"category": category, "quote": "the best in the world", "explanation": "Superlative with no support."},
        {"category": category, "quote": "customers hate the competition", "explanation": "Not in the text."},   # invented quote
        {"category": "made_up_category", "quote": "Everyone agrees", "explanation": "Wrong category."}])))
    res = await run(ex, tool, REVIEW_TEXT)
    assert res["status"] == "success" and res["findings_count"] == 1
    assert res["findings"][0]["quote"] == "the best in the world" and res["ungrounded_findings_discarded"] == 2
    assert "PASSED" not in str(res).upper() and "safety_score" not in res


@pytest.mark.asyncio
async def test_a_clean_review_does_not_claim_the_text_is_correct(ex, monkeypatch):
    use_llm(monkeypatch, FakeLLM(js(findings=[])))
    res = await run(ex, "critical_evaluation_suite", REVIEW_TEXT)
    assert res["findings_count"] == 0 and "not proof" in res["note"]


@pytest.mark.asyncio
async def test_geopolitical_briefing_requires_sources_for_every_factor(ex, monkeypatch):
    monkeypatch.setattr(analysis, "real_search", fake_search(SOURCES))
    use_llm(monkeypatch, FakeLLM(js(summary="Tension is rising.", risk_factors=[
        {"factor": "Shipping disruption", "evidence": [1]}, {"factor": "Uncited speculation", "evidence": []},
        {"factor": "Phantom source", "evidence": [5]}])))
    res = await run(ex, "geopolitical_risk_analyzer", "Red Sea shipping lanes")
    assert [f["factor"] for f in res["risk_factors"]] == ["Shipping disruption"]
    assert res["risk_factors"][0]["sources"] == ["https://example.org/moon"]
    assert "risk_index" not in res and "LOW" not in str(res.get("summary", "")).upper().split()


@pytest.mark.asyncio
async def test_geopolitical_briefing_with_no_sources_says_so(ex, monkeypatch):
    monkeypatch.setattr(analysis, "real_search", fake_search([]))
    llm = use_llm(monkeypatch, FakeLLM(js(summary="x", risk_factors=[])))
    res = await run(ex, "geopolitical_risk_analyzer", "Atlantis harbour")
    assert res["status"] == "degraded" and res["risk_factors"] == [] and llm.calls == []


PAGE = ('<html><head><title>Fallback Title</title><meta property="og:title" content="How Tides Work">'
        '<meta property="og:site_name" content="Ocean Weekly"><meta name="author" content="A. Marine">'
        '<meta property="article:published_time" content="2025-03-04T10:00:00Z"></head><body>x</body></html>')


@pytest.mark.asyncio
async def test_citations_come_from_what_the_page_declares(ex, monkeypatch):
    async def fake_get(url, timeout=10.0, max_bytes=600000, headers=None):
        return PAGE if "tides" in url else "<html><body>no title at all</body></html>"
    monkeypatch.setattr(analysis, "http_get_text", fake_get)
    monkeypatch.setattr(analysis, "assert_public_url", lambda u: u)
    res = await run(ex, "citation_manager", "Cite https://example.org/tides and https://example.org/blank.")
    assert res["status"] == "success" and len(res["citations"]) == 1 and len(res["failed"]) == 1
    c = res["citations"][0]
    assert c["title"] == "How Tides Work" and c["author"] == "A. Marine" and c["published"] == "2025-03-04"
    assert c["ieee"].startswith('A. Marine, "How Tides Work," Ocean Weekly.') and "(accessed " in c["ieee"]
    assert "(2025-03-04)" in c["apa"]
    assert "title" in res["failed"][0]["reason"]


@pytest.mark.asyncio
async def test_citations_leave_out_fields_the_page_does_not_declare(ex, monkeypatch):
    async def fake_get(url, **kw):
        return "<html><head><title>Plain Page</title></head></html>"
    monkeypatch.setattr(analysis, "http_get_text", fake_get)
    monkeypatch.setattr(analysis, "assert_public_url", lambda u: u)
    c = (await run(ex, "citation_manager", "https://example.org/plain"))["citations"][0]
    assert c["author"] is None and c["published"] is None and "n.d." in c["apa"]


@pytest.mark.asyncio
async def test_citations_refuse_internal_addresses_and_need_a_url(ex):
    res = await run(ex, "citation_manager", "Cite http://169.254.169.254/latest/meta-data/")
    assert res["status"] == "degraded" and res["citations"] == [] and "private" in res["failed"][0]["reason"]
    assert (await run(ex, "citation_manager", "cite my homework"))["status"] == "needs_input"


@pytest.mark.asyncio
async def test_knowledge_graph_without_a_subject_gives_an_overview(ex):
    res = await run(ex, "knowledge_graph_query", "What does the knowledge graph contain?")
    assert res["status"] == "success" and res["overview"]["relations"] > 100 and res["overview"]["entities"] > 38
    assert {"belongs_to", "has_capability", "has_tool"} <= set(res["overview"]["by_predicate"])


@pytest.mark.asyncio
async def test_knowledge_graph_finds_the_relations_of_a_named_agent(ex):
    res = await run(ex, "knowledge_graph_query", "Search the knowledge graph for the Byte agent")
    assert res["status"] == "success" and "byte" in res["terms"]
    assert {r["predicate"] for r in res["relations"] if r["subject"].lower() == "byte"} >= {"belongs_to", "has_role"}


@pytest.mark.asyncio
async def test_knowledge_graph_says_so_when_nothing_matches_and_is_safe_against_injection(ex):
    for text in ("zzqqxx-nothing", "x'; DROP TABLE knowledge_graph_edges; --", "100%_"):
        res = await run(ex, "knowledge_graph_query", text)
        assert res["status"] == "no_results" and res["relations"] == []
    assert (await run(ex, "knowledge_graph_query", "byte"))["status"] == "success"       # the table is still there


@pytest.mark.asyncio
async def test_knowledge_added_at_run_time_survives_the_registry_sync(ex):
    from backend.app.agents.registry import global_agent_registry
    from backend.app.knowledge.graph import global_knowledge_graph as kg
    from backend.app.main import get_db_session
    with get_db_session() as session:
        edge = kg.add_edge(session, "model:qzx-9", "Qzx-9 model", "successor_of", "model:qzx-8", "Qzx-8 model")
        try:
            kg.sync_registry(session, global_agent_registry.definitions)
            kg.sync_registry(session, global_agent_registry.definitions)                 # twice: no duplicates, nothing lost
            res = kg.search(session, "qzx-9")
            assert [(r["subject"], r["predicate"], r["object"]) for r in res["relations"]] == [("Qzx-9 model", "successor_of", "Qzx-8 model")]
        finally:
            session.delete(session.get(type(edge), edge.id))
            session.commit()


@pytest.mark.asyncio
async def test_knowledge_graph_reports_a_database_failure_instead_of_an_empty_answer(ex, monkeypatch):
    from backend.app.knowledge.graph import global_knowledge_graph as kg

    def boom(*a, **k):
        raise RuntimeError("connection refused")
    monkeypatch.setattr(kg, "search", boom)
    res = await run(ex, "knowledge_graph_query", "byte")
    assert res["status"] == "unavailable" and "relations" not in res
