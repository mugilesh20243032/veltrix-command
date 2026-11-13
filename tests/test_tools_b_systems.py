"""Phase B: engineering, finance, media and operations tools, and the approval gate."""
import json
import os
import wave
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from backend.app.api.routes import get_session
from backend.app.events import run_events
from backend.app.events.run_events import hub, run_scope
from backend.app.main import app
from backend.app.tools.impl import engineering as eng
from backend.app.tools.impl import finance, media, operations
from backend.app.tools.tool_executor import ToolExecutor
from tools_b_support import run


@pytest.fixture
def ex():
    return ToolExecutor()


@pytest.fixture(autouse=True)
def clean_hub():
    hub.clear()
    yield
    hub.clear()


@pytest.fixture
def ws(tmp_path, monkeypatch):
    from backend.app.security.sandbox import global_security_sandbox
    work, docs = tmp_path / "workspace", tmp_path / "documents"
    work.mkdir()
    docs.mkdir()
    monkeypatch.setattr(global_security_sandbox, "workspace_dir", str(work))
    monkeypatch.setenv("DOCUMENTS_DIR", str(docs))
    return work, docs


async def approved(ex, tool, query, agent="forge", session_id="sess-1"):
    with run_scope("local", session_id, approved=[tool]):          # the local owner works in the workspace root these fixtures fill
        return (await ex.execute_agent_tools(agent, [tool], query))[tool]


# ── shell ─────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_shell_runs_an_allowed_read_only_command_in_the_workspace(ex, ws):
    (ws[0] / "notes.txt").write_text("alpha\nbeta\n")
    ls = await run(ex, "system_shell", "run ls")
    assert ls["status"] == "success" and "notes.txt" in ls["output"] and ls["exit_code"] == 0
    cat = await run(ex, "system_shell", "cat notes.txt")
    assert cat["output"] == "alpha\nbeta\n"
    grep = await run(ex, "system_shell", "grep beta notes.txt")
    assert grep["output"].strip() == "beta"
    assert (await run(ex, "system_shell", "wc -l notes.txt"))["output"].split()[0] == "2"


@pytest.mark.asyncio
@pytest.mark.parametrize("command", ["rm -rf /", "rm notes.txt", "cat ../../etc/passwd", "cat /etc/passwd", "ls; id", "ls | cat", "cat notes.txt > out",
                                     "echo $(id)", "ls `id`", "git push origin main", "git -c core.pager=x log", "git log --output=x.txt",
                                     "python -c 'print(1)'", "curl http://example.com", "sudo ls", "head -n 5 ../x"])
async def test_shell_refuses_everything_outside_the_allowlist(ex, ws, command):
    (ws[0] / "notes.txt").write_text("alpha")
    res = await run(ex, "system_shell", command)
    assert res["status"] == "blocked", (command, res)
    assert "output" not in res and not (ws[0].parent / "out").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("sentence,argv", [
    ("Run ls in the workspace", ["ls"]), ("please run ls -la in the current folder", ["ls", "-la"]),
    ("cat notes.txt for me", ["cat", "notes.txt"]), ("run git status in this directory please", ["git", "status"]),
])
async def test_shell_understands_a_plain_sentence_around_the_command(sentence, argv):
    assert eng.parse_shell_command(sentence) == argv


@pytest.mark.asyncio
async def test_shell_asks_for_a_command_instead_of_guessing(ex, ws):
    assert (await run(ex, "system_shell", "run"))["status"] == "needs_input"


@pytest.mark.asyncio
async def test_shell_cannot_read_a_symlink_that_points_outside(ex, ws):
    secret = ws[0].parent / "secret.txt"
    secret.write_text("TOP SECRET")
    os.symlink(secret, ws[0] / "link.txt")
    res = await run(ex, "system_shell", "cat link.txt")
    assert res["status"] == "blocked" and "TOP SECRET" not in str(res)


# ── tests & pipelines (approval) ──────────────────────────────────────────────

def make_project(root):
    (root / "proj").mkdir()
    (root / "proj" / "test_sample.py").write_text("def test_ok():\n    assert 1 + 1 == 2\n\ndef test_bad():\n    assert 1 + 1 == 3\n")


@pytest.mark.asyncio
async def test_running_tests_waits_for_approval_and_does_not_run_without_it(ex, ws):
    make_project(ws[0])
    with run_scope("tester", "s1") as r:
        res = (await ex.execute_agent_tools("testy", ["test_runner"], "run the tests in proj/"))["test_runner"]
    assert res["status"] == "approval_required" and "executes the project's code" in res["approval_prompt"]
    assert "executed" not in res and "counts" not in res
    ev = [e for e in hub.events_for(r.run_id, "tester") if e["type"] == "approval.requested"]
    assert len(ev) == 1 and ev[0]["tool"] == "test_runner" and ev[0]["prompt"]
    assert not (ws[0] / "proj" / ".pytest_cache").exists()


@pytest.mark.asyncio
async def test_approved_test_run_reports_pytests_real_counts(ex, ws):
    make_project(ws[0])
    res = await approved(ex, "test_runner", "run the tests in proj/", agent="testy")
    assert res["status"] == "error" and res["outcome"] == "tests_failed" and res["exit_code"] == 1
    assert res["counts"] == {"passed": 1, "failed": 1}
    assert "test_bad" in res["output"] and res["directory"] == "proj"


@pytest.mark.asyncio
async def test_a_passing_project_and_an_empty_one(ex, ws):
    (ws[0] / "good").mkdir()
    (ws[0] / "good" / "test_a.py").write_text("def test_a():\n    assert True\n")
    good = await approved(ex, "test_runner", "run tests in good/", agent="testy")
    assert good["status"] == "success" and good["counts"] == {"passed": 1}
    (ws[0] / "empty").mkdir()
    none = await approved(ex, "test_runner", "run tests in empty/", agent="testy")
    assert none["outcome"] == "no_tests_collected" and none["status"] == "error"


@pytest.mark.asyncio
async def test_approval_for_one_tool_does_not_approve_another(ex, ws):
    make_project(ws[0])
    with run_scope("tester", "s1", approved=["context_reset"]):
        res = (await ex.execute_agent_tools("testy", ["test_runner"], "run the tests in proj/"))["test_runner"]
    assert res["status"] == "approval_required"
    # and outside any run nothing is approved at all
    assert (await run(ex, "test_runner", "run the tests in proj/"))["status"] == "approval_required"


@pytest.mark.asyncio
async def test_pipeline_needs_a_definition_and_only_runs_allowed_commands(ex, ws):
    (ws[0] / "p").mkdir()
    assert (await approved(ex, "pipeline_executor", "run the pipeline in p/"))["status"] == "needs_input"
    (ws[0] / "p" / "veltrix.pipeline.json").write_text(json.dumps({"steps": [{"name": "bad", "command": "rm -rf ."}]}))
    assert (await approved(ex, "pipeline_executor", "run the pipeline in p/"))["status"] == "blocked"
    (ws[0] / "p" / "veltrix.pipeline.json").write_text("not json")
    assert (await approved(ex, "pipeline_executor", "run the pipeline in p/"))["status"] == "needs_input"


@pytest.mark.asyncio
async def test_pipeline_runs_steps_in_order_and_stops_at_the_first_failure(ex, ws):
    make_project(ws[0])
    (ws[0] / "proj" / "ok.py").write_text("x = 1\n")
    spec = {"steps": [{"name": "compile", "command": "python -m compileall -q ."}, {"name": "tests", "command": "python -m pytest -q"},
                      {"name": "never", "command": "python -m compileall -q ."}]}
    (ws[0] / "proj" / "veltrix.pipeline.json").write_text(json.dumps(spec))
    res = await approved(ex, "pipeline_executor", "run the pipeline in proj/")
    assert res["status"] == "error" and res["passed"] is False
    assert [r["name"] for r in res["results"]] == ["compile", "tests"] and res["steps_run"] == 2 and res["steps_defined"] == 3
    assert res["results"][0]["exit_code"] == 0 and res["results"][1]["exit_code"] == 1


# ── code review ───────────────────────────────────────────────────────────────

BAD_CODE = '''import os
import sys

def handler(items=[]):
    try:
        for a in items:
            if a:
                for b in a:
                    if b:
                        for c in b:
                            if c and c > 1 or c < -1:
                                while c:
                                    if c % 2: c -= 1
                                    elif c % 3: c -= 2
                                    else: c -= 3
    except:
        pass
    return eval("1+1")

def broken(
'''
GOOD_CODE = '"""Utilities."""\n\n\ndef add(a, b):\n    """Add two numbers."""\n    return a + b\n'


def test_review_finds_the_real_problems_in_bad_code():
    rep = eng.review_python(BAD_CODE.split("def broken")[0], "bad.py")
    rules = {f["rule"] for f in rep["findings"]}
    assert {"mutable-default", "bare-except", "dynamic-execution", "unused-import", "complexity", "missing-docstring"} <= rules
    unused = [f["message"] for f in rep["findings"] if f["rule"] == "unused-import"]
    assert any("'os'" in m for m in unused) and any("'sys'" in m for m in unused)
    assert next(f for f in rep["findings"] if f["rule"] == "mutable-default")["line"] == 4


def test_review_has_no_findings_for_clean_code_and_reports_syntax_errors():
    assert eng.review_python(GOOD_CODE, "good.py")["findings"] == []
    assert "syntax_error" in eng.review_python(BAD_CODE, "bad.py")


@pytest.mark.asyncio
async def test_review_tool_reads_workspace_files_and_pasted_code(ex, ws):
    (ws[0] / "app").mkdir()
    (ws[0] / "app" / "bad.py").write_text(BAD_CODE.split("def broken")[0])
    (ws[0] / "app" / "good.py").write_text(GOOD_CODE)
    (ws[0] / "app" / "oops.py").write_text("def broken(\n")
    res = await run(ex, "code_review_tool", "review app/")
    assert res["status"] == "success" and res["files_reviewed"] == 3
    assert res["totals"]["error"] >= 2 and [e["file"] for e in res["syntax_errors"]] == [os.path.join("app", "oops.py")]
    assert all(f["file"].endswith("bad.py") for f in res["findings"])
    assert "Executes nothing" not in res["method"] and "no code is executed" in res["method"]
    pasted = await run(ex, "code_review_tool", "review this:\n```python\ndef f(x=[]):\n    return x\n```")
    assert pasted["scope"] == "pasted code" and pasted["findings"][0]["rule"] == "mutable-default"


@pytest.mark.asyncio
async def test_review_will_not_read_outside_the_workspace(ex, ws):
    res = await run(ex, "code_review_tool", "review /etc/passwd")
    assert res["status"] == "needs_input"       # not a workspace path, so it is never read
    assert (await run(ex, "code_review_tool", "review something"))["status"] == "needs_input"


# ── vulnerability scan ────────────────────────────────────────────────────────

SECRET_FILE = 'AWS_KEY = "AKIAABCDEFGHIJKLMNOP"\npassword = "hunter2hunter2"\nimport subprocess\nsubprocess.run(cmd, shell=True)\nrequests.get(u, verify=False)\n'


@pytest.mark.asyncio
async def test_scan_finds_secrets_and_risky_calls_without_echoing_secret_values(ex, ws, monkeypatch):
    (ws[0] / "svc").mkdir()
    (ws[0] / "svc" / "config.py").write_text(SECRET_FILE)
    res = await run(ex, "cyber_vulnerability_scanner", "scan svc/")
    rules = {f["rule"] for f in res["code_findings"]}
    assert {"aws-access-key", "hardcoded-password", "shell-true", "tls-verify-off"} <= rules
    assert "AKIAABCDEFGHIJKLMNOP" not in json.dumps(res) and "hunter2hunter2" not in json.dumps(res)
    assert res["status"] == "success" and "NOT prove" in res["coverage"]
    assert res["dependency_check"].startswith("No requirements")


@pytest.mark.asyncio
async def test_scan_checks_pinned_dependencies_against_osv(ex, ws, monkeypatch):
    (ws[0] / "r").mkdir()
    (ws[0] / "r" / "requirements.txt").write_text("flask==0.12\nrequests>=2\nclean==1.0  # ok\n")
    asked = {}

    async def fake_osv(pins):
        asked["pins"] = pins
        return {"flask==0.12": ["GHSA-xxxx-yyyy"]}
    monkeypatch.setattr(eng, "_osv_lookup", fake_osv)
    res = await run(ex, "cyber_vulnerability_scanner", "scan r/")
    assert asked["pins"] == [("clean", "1.0"), ("flask", "0.12")]
    assert res["vulnerable_dependencies"][0]["package"] == "flask==0.12"
    assert res["vulnerable_dependencies"][0]["links"] == ["https://osv.dev/vulnerability/GHSA-xxxx-yyyy"]
    assert "1 unpinned" in res["dependency_check"]


@pytest.mark.asyncio
async def test_scan_reports_when_the_vulnerability_database_is_unreachable(ex, ws, monkeypatch):
    (ws[0] / "r").mkdir()
    (ws[0] / "r" / "requirements.txt").write_text("flask==0.12\n")
    (ws[0] / "r" / "a.py").write_text("eval(x)\n")

    async def down(pins):
        raise eng.ToolUnavailable("OSV down")
    monkeypatch.setattr(eng, "_osv_lookup", down)
    res = await run(ex, "cyber_vulnerability_scanner", "scan r/")
    assert res["status"] == "degraded" and res["dependency_check"] == "OSV down" and res["code_findings"]    # still reports what it did check
    assert res["vulnerable_dependencies"] == []


@pytest.mark.asyncio
async def test_scan_of_an_empty_workspace_asks_for_something_to_scan(ex, ws):
    assert (await run(ex, "cyber_vulnerability_scanner", "scan our api"))["status"] == "needs_input"


def test_requirement_pin_parsing():
    assert eng.parse_pins("flask==2.0.1\n# c\nrequests>=2\nNumPy == 1.26.0 ; python_version>'3'\n-r other.txt\n") == [("flask", "2.0.1"), ("NumPy", "1.26.0")]


@pytest.mark.asyncio
async def test_api_inspector_lists_the_real_routes(ex):
    res = await run(ex, "api_mesh_inspector", "")
    paths = {r["path"] for r in res["routes"]}
    assert res["http_routes"] > 50 and "/api/catalog" in paths and "/ws/runs" in res["websocket_routes"]
    assert res["auth_mode"] in ("off", "optional", "required")


# ── finance ───────────────────────────────────────────────────────────────────

def fake_quotes(prices):
    async def fetch(ticker):
        if ticker in prices:
            return {"ticker": ticker, "date": "2026-11-06", "open": 1, "high": 1, "low": 1, "close": prices[ticker], "volume": 10, "source": "stooq.com"}
        return None
    return fetch


def test_holdings_are_parsed_from_natural_text():
    assert dict(finance.parse_holdings("I own AAPL 10, MSFT x 5 and 3 TSLA")) == {"AAPL": Decimal(10), "MSFT": Decimal(5), "TSLA": Decimal(3)}
    assert finance.parse_holdings("I want to buy some stocks") == []
    assert finance.parse_tickers("Compare AAPL and MSFT for the CEO") == ["AAPL", "MSFT"]


@pytest.mark.asyncio
async def test_portfolio_math_uses_real_prices_and_flags_concentration(ex, monkeypatch):
    monkeypatch.setattr(finance, "fetch_quote", fake_quotes({"AAPL": 200.0, "MSFT": 100.0}))
    res = await run(ex, "financial_portfolio_analyzer", "AAPL 10, MSFT 5, ZZZZ 4")
    assert res["status"] == "success" and res["total_value"] == 2500.0 and res["holdings_without_price"] == ["ZZZZ"]
    top = res["positions"][0]
    assert top["ticker"] == "AAPL" and top["value"] == 2000.0 and top["weight_pct"] == 80.0
    assert any("80.0%" in o for o in res["observations"]) and any("Only 2 position" in o for o in res["observations"])


@pytest.mark.asyncio
async def test_portfolio_without_holdings_or_prices_does_not_invent_either(ex, monkeypatch):
    monkeypatch.setattr(finance, "fetch_quote", fake_quotes({}))
    assert (await run(ex, "financial_portfolio_analyzer", "how is my portfolio doing"))["status"] == "needs_input"
    res = await run(ex, "financial_portfolio_analyzer", "AAPL 10")
    assert res["status"] == "degraded" and "total_value" not in res


@pytest.mark.asyncio
async def test_market_quote_returns_the_feeds_numbers(ex, monkeypatch):
    monkeypatch.setattr(finance, "fetch_quote", fake_quotes({"AAPL": 201.5}))
    res = await run(ex, "stock_market_lookup", "What is AAPL at, and NOPE?")
    assert res["quotes"][0]["close"] == 201.5 and res["unknown_symbols"] == ["NOPE"]


@pytest.mark.asyncio
async def test_without_a_price_api_key_the_tools_say_what_is_missing_instead_of_guessing(ex, monkeypatch):
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)
    for tool, query in (("financial_portfolio_analyzer", "AAPL 10"), ("stock_market_lookup", "AAPL price")):
        res = await run(ex, tool, query)
        assert res["status"] == "unavailable" and "FINNHUB_API_KEY" in res["reason"], tool
        assert "total_value" not in res and "quotes" not in res


@pytest.mark.asyncio
async def test_price_feed_failures_are_unavailable_and_never_leak_the_key(ex, monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "sekret-key-123")

    async def down(url, **kw):
        raise OSError(f"cannot reach {url} with {kw.get('headers')}")
    monkeypatch.setattr(finance, "http_get_text", down)
    res = await run(ex, "financial_portfolio_analyzer", "AAPL 10")
    assert res["status"] == "unavailable" and "sekret-key-123" not in json.dumps(res)


@pytest.mark.asyncio
async def test_a_finnhub_quote_is_parsed_and_unknown_symbols_are_reported(ex, monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "k")
    seen = {}

    async def feed(url, **kw):
        seen["headers"], seen["url"] = kw.get("headers"), url
        return json.dumps({"c": 201.5, "h": 203.0, "l": 199.0, "o": 200.0, "pc": 198.0, "t": 1794150000} if "AAPL" in url else {"c": 0, "t": 0})
    monkeypatch.setattr(finance, "http_get_text", feed)
    res = await run(ex, "stock_market_lookup", "What is AAPL at, and NOPE?")
    q = res["quotes"][0]
    assert (q["ticker"], q["close"], q["previous_close"], q["source"]) == ("AAPL", 201.5, 198.0, "finnhub.io") and q["date"].startswith("2026-")
    assert res["unknown_symbols"] == ["NOPE"]
    assert seen["headers"] == {"X-Finnhub-Token": "k"} and "token=" not in seen["url"]       # key travels in a header, not the URL


@pytest.mark.asyncio
async def test_budget_is_arithmetic_on_the_figures_given(ex):
    res = await run(ex, "wealth_budget_calculator", "My monthly income is 4000. rent 1500, groceries 500, netflix 20, dining out 380, savings 600")
    assert res["income"] == 4000.0
    plan = res["plan_50_30_20"]
    assert plan["needs"]["spent"] == 2000.0 and plan["needs"]["share_pct"] == 50.0 and plan["needs"]["target_amount"] == 2000.0
    assert plan["wants"]["spent"] == 400.0 and plan["savings"]["spent"] == 600.0 and plan["savings"]["share_pct"] == 15.0
    assert res["total_listed"] == 3000.0 and res["unallocated"] == 1000.0


@pytest.mark.asyncio
async def test_budget_asks_for_missing_figures(ex):
    assert (await run(ex, "wealth_budget_calculator", "help me save money"))["status"] == "needs_input"
    assert (await run(ex, "wealth_budget_calculator", "my income is 3000"))["status"] == "needs_input"


@pytest.mark.asyncio
async def test_ledger_balance_and_issues(ex):
    good = await run(ex, "audit_ledger_verifier", "account, debit, credit\nCash, 500.10,\nSales, , 500.10")
    assert good["balanced"] is True and good["difference"] == 0 and good["issues"] == []
    bad = await run(ex, "audit_ledger_verifier", "Cash, 100,\nCash, 100,\nSales, , 150\nMisc, 5, 5\nOops, abc, \nEmpty, ,")
    assert bad["balanced"] is False and bad["total_debits"] == 205.0 and bad["total_credits"] == 155.0 and bad["difference"] == 50.0
    issues = {i["issue"] for i in bad["issues"]}
    assert {"duplicate of line 1", "both debit and credit are filled", "amount is not a number", "no debit or credit amount"} <= issues
    assert "does not verify the entries are true" in bad["note"]


@pytest.mark.asyncio
async def test_ledger_reads_a_workspace_csv_and_asks_when_given_nothing(ex, ws):
    (ws[0] / "books.csv").write_text("account,debit,credit\nCash,10,\nSales,,10\n")
    assert (await run(ex, "audit_ledger_verifier", "check books.csv"))["balanced"] is True
    assert (await run(ex, "audit_ledger_verifier", "is my ledger ok"))["status"] == "needs_input"


# ── media ─────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_generated_tone_is_analysed_back_to_the_same_frequency(ex, ws):
    made = await run(ex, "audio_synth_engine", "a 440 Hz sine tone for 2 seconds", agent="sonic")
    assert made["status"] == "success" and made["duration_seconds"] == 2.0 and made["frequencies_hz"] == [440.0]
    with wave.open(made["file_created"]) as w:
        assert w.getframerate() == 44100 and w.getnchannels() == 1 and w.getnframes() == 88200
    heard = await run(ex, "frequency_analyzer", f"analyse {made['filename']}", agent="sonic")
    assert heard["status"] == "success" and abs(heard["dominant_frequencies_hz"][0] - 440) < 2
    assert heard["band_energy_pct"]["mid_250_2000"] > 95


@pytest.mark.asyncio
async def test_a_chord_shows_all_its_notes_in_the_spectrum(ex, ws):
    made = await run(ex, "audio_synth_engine", "a chord of 262 Hz, 330 Hz and 392 Hz for 2 s", agent="sonic")
    peaks = (await run(ex, "frequency_analyzer", made["filename"]))["dominant_frequencies_hz"]
    for target in (262, 330, 392):
        assert any(abs(p - target) < 3 for p in peaks), (target, peaks)


@pytest.mark.asyncio
async def test_audio_tool_asks_what_to_make_and_caps_duration(ex, ws):
    assert (await run(ex, "audio_synth_engine", "make something nice"))["status"] == "needs_input"
    long = await run(ex, "audio_synth_engine", "a 100 hz square wave for 600 seconds")
    assert long["duration_seconds"] == 30.0 and long["waveform"] == "square"


@pytest.mark.asyncio
async def test_frequency_analyzer_refuses_what_it_cannot_read(ex, ws):
    assert (await run(ex, "frequency_analyzer", "analyse my song"))["status"] == "needs_input"
    (ws[0] / "x.wav").write_bytes(b"not audio at all")
    assert (await run(ex, "frequency_analyzer", "analyse x.wav"))["status"] in ("error", "unavailable")


@pytest.mark.asyncio
async def test_music_is_a_valid_midi_file_matching_the_request(ex, ws):
    res = await run(ex, "music_composition_synth", "a sad piano loop in A minor at 80 bpm, 4 bars", agent="muse")
    assert res["status"] == "success" and res["key"] == "A minor" and res["bpm"] == 80 and res["bars"] == 4
    data = open(res["file_created"], "rb").read()
    check = media.read_midi_summary(data)
    assert check["bpm"] == 80 and check["notes"] == res["notes_written"] == 4 * (3 + 8) and len(res["chords"]) == 4
    assert res["chords"][0] == "Am"


@pytest.mark.asyncio
async def test_music_is_deterministic_and_responds_to_mood(ex, ws):
    a = media.build_midi(0, False, 100, 4, "seed")
    assert a["bytes"] == media.build_midi(0, False, 100, 4, "seed")["bytes"]
    assert a["bytes"] != media.build_midi(0, False, 100, 4, "other seed")["bytes"]
    assert media.parse_music_request("something dark and moody")["minor"] is True
    assert media.parse_music_request("a happy tune in G major 120 bpm")["tonic"] == 7


@pytest.mark.asyncio
async def test_image_inspector_reads_the_real_file(ex, ws):
    from PIL import Image
    Image.new("RGB", (64, 32), (255, 0, 0)).save(ws[0] / "red.png")
    res = await run(ex, "image_metadata_analyzer", "inspect red.png", agent="lens")
    assert (res["width"], res["height"], res["format"], res["mode"]) == (64, 32, "PNG", "RGB")
    top = res["dominant_colors"][0]
    assert top["share_pct"] > 90 and int(top["hex"][1:3], 16) > 200 and int(top["hex"][3:5], 16) < 60
    assert (await run(ex, "image_metadata_analyzer", "inspect a picture"))["status"] == "needs_input"
    (ws[0] / "fake.png").write_text("not an image")
    assert (await run(ex, "image_metadata_analyzer", "inspect fake.png"))["status"] == "unavailable"


# ── operations ────────────────────────────────────────────────────────────────

@pytest.fixture
def db(monkeypatch):
    from contextlib import contextmanager
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    @contextmanager
    def session_ctx():
        with Session(engine) as s:
            yield s
    monkeypatch.setattr(operations, "_db", session_ctx)
    return engine


@pytest.mark.asyncio
async def test_dispatching_a_task_really_creates_it(ex, db):
    from backend.app.models.entities import Task
    res = await run(ex, "task_dispatcher", "Create a task to audit the login flow, assign to shield", agent="maya")
    assert res["status"] == "success" and res["task_id"] == "TASK-001" and res["assigned_to"] == "shield" and res["task_status"] == "QUEUED"
    with Session(db) as s:
        row = s.exec(__import__("sqlmodel").select(Task)).one()
        assert row.task_id == "TASK-001" and "audit the login flow" in row.description and row.assigned_to == "shield"
    unassigned = await run(ex, "task_dispatcher", "new task: write the release notes for friday")
    assert unassigned["task_id"] == "TASK-002" and unassigned["assigned_to"] is None and "unassigned" in unassigned["note"]
    assert (await run(ex, "task_dispatcher", "task"))["status"] == "needs_input"


@pytest.mark.asyncio
async def test_task_repair_runs_phoenix_on_a_failed_task_only(ex, db):
    from backend.app.models.entities import Task
    with Session(db) as s:
        s.add(Task(task_id="TASK-010", title="t", description="d", status="FAILED", assigned_to="byte", error="boom"))
        s.add(Task(task_id="TASK-011", title="t", description="d", status="COMPLETED"))
        s.commit()
    fixed = await run(ex, "task_repair", "repair TASK-010")
    assert fixed["recovery"]["status"] == "RECOVERING" and fixed["recovery"]["strategy"] == "RETRY" and fixed["recovery"]["retry_count"] == 1
    with Session(db) as s:
        assert s.exec(__import__("sqlmodel").select(Task).where(Task.task_id == "TASK-010")).one().status == "RECOVERING"
    assert (await run(ex, "task_repair", "repair TASK-011"))["action"] == "none"
    assert (await run(ex, "task_repair", "repair TASK-099"))["status"] == "error"
    assert (await run(ex, "task_repair", "fix it"))["status"] == "needs_input"


@pytest.mark.asyncio
async def test_context_reset_needs_approval_then_clears_the_session(ex):
    from backend.app.sessions.manager import global_session_manager as mgr
    with run_scope("tester", "sess-reset"):
        blocked = (await ex.execute_agent_tools("phoenix", ["context_reset"], "reset"))["context_reset"]
    assert blocked["status"] == "approval_required"
    done = await approved(ex, "context_reset", "reset", agent="phoenix", session_id="sess-reset")
    assert done["status"] == "success" and done["reset"] is True and done["session_id"] == "sess-reset"
    with run_scope("tester"):                                                         # no session to act on
        none = (await ex.execute_agent_tools("phoenix", ["context_reset"], "reset"))["context_reset"]
    assert none["status"] == "approval_required"
    with run_scope("tester", approved=["context_reset"]):
        assert (await ex.execute_agent_tools("phoenix", ["context_reset"], "reset"))["context_reset"]["status"] == "needs_input"


@pytest.mark.asyncio
async def test_agent_restart_ends_only_the_named_specialists_session(ex):
    from backend.app.sessions.manager import global_session_manager as mgr
    mgr._specialist_sessions[("sess-r", "byte")] = object()
    mgr._specialist_sessions[("sess-r", "shield")] = object()
    res = await approved(ex, "agent_restart", "restart byte", agent="phoenix", session_id="sess-r")
    assert res["restarted"] is True and res["agent"] == "byte"
    assert ("sess-r", "byte") not in mgr._specialist_sessions and ("sess-r", "shield") in mgr._specialist_sessions
    again = await approved(ex, "agent_restart", "restart byte", agent="phoenix", session_id="sess-r")
    assert again["restarted"] is False and "nothing needed restarting" in again["note"]
    mgr._specialist_sessions.pop(("sess-r", "shield"), None)


@pytest.mark.asyncio
async def test_okr_tracker_stores_updates_and_isolates_users(ex, db):
    with run_scope("alice"):
        added = (await ex.execute_agent_tools("strategist", ["okr_tracker"], "add objective: Grow signups | Reach 500 users | Publish 4 posts"))["okr_tracker"]
        assert added["action"] == "added" and added["objectives"][0]["progress_pct"] == 0 and len(added["objectives"][0]["key_results"]) == 2
        upd = (await ex.execute_agent_tools("strategist", ["okr_tracker"], "update objective 1 kr 1 80%"))["okr_tracker"]
        assert upd["objectives"][0]["key_results"][0]["progress_pct"] == 80 and upd["objectives"][0]["progress_pct"] == 40
        assert (await ex.execute_agent_tools("strategist", ["okr_tracker"], "update objective 1 kr 9 10"))["okr_tracker"]["status"] == "needs_input"
        assert (await ex.execute_agent_tools("strategist", ["okr_tracker"], "update objective 1 kr 1 150"))["okr_tracker"]["status"] == "needs_input"
    with run_scope("bob"):
        mine = (await ex.execute_agent_tools("strategist", ["okr_tracker"], "list my goals"))["okr_tracker"]
        assert mine["objectives"] == [] and "No objectives yet" in mine["note"]       # bob never sees alice's goals
    with run_scope("alice"):
        assert (await ex.execute_agent_tools("strategist", ["okr_tracker"], "show goals"))["okr_tracker"]["objectives"][0]["title"] == "Grow signups"


@pytest.mark.asyncio
async def test_okr_tracker_explains_the_format_instead_of_guessing(ex, db):
    res = await run(ex, "okr_tracker", "add objective: just a title")
    assert res["status"] == "needs_input" and "<key result 1>" in res["message"]


# ── approval flow through the API ─────────────────────────────────────────────

@pytest.fixture
def client(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    def override():
        with Session(engine) as s:
            yield s
    app.dependency_overrides[get_session] = override
    yield TestClient(app)
    app.dependency_overrides.pop(get_session, None)


def fake_workflow(monkeypatch, seen):
    class FakeWorkflow:
        async def ainvoke(self, state):
            out = await ToolExecutor().execute_agent_tools("phoenix", ["context_reset", "cipher_encryption_tool"], state["user_input"])
            seen.append(out)
            return {"current_agent": "phoenix", "target_agent": "phoenix", "agent_response": "ok", "tool_outputs": out}
    import backend.app.agents.graph as graph
    monkeypatch.setattr(graph, "langgraph_agentic_workflow", FakeWorkflow())


def test_the_api_reports_pending_approvals_and_runs_the_tool_only_after_they_are_given(client, monkeypatch):
    seen = []
    fake_workflow(monkeypatch, seen)
    first = client.post("/api/conversations", json={"message": "reset our conversation", "session_id": "sess-api-approve"}).json()
    assert first["approvals_required"] == [{"tool": "context_reset", "label": "Context reset", "kind": "destructive",
                                            "prompt": first["approvals_required"][0]["prompt"], "preview": first["approvals_required"][0]["preview"]}]
    assert "cannot be undone" in first["approvals_required"][0]["prompt"]
    assert first["tools_ran"] == ["cipher_encryption_tool"] and "context_reset" in first["tools_unavailable"]
    assert seen[0]["context_reset"]["status"] == "approval_required"
    events = client.get(f"/api/runs/{first['run_id']}/events").json()["events"]
    assert [e["tool"] for e in events if e["type"] == "approval.requested"] == ["context_reset"]

    second = client.post("/api/conversations", json={"message": "reset our conversation", "session_id": "sess-api-approve",
                                                    "approved_tools": ["context_reset"]}).json()
    assert second["approvals_required"] == [] and "context_reset" in second["tools_ran"]
    assert seen[1]["context_reset"]["status"] == "success"


def test_junk_in_approved_tools_cannot_approve_anything(client, monkeypatch):
    seen = []
    fake_workflow(monkeypatch, seen)
    client.post("/api/conversations", json={"message": "reset", "session_id": "sess-junk", "approved_tools": "context_reset"})
    client.post("/api/conversations", json={"message": "reset", "session_id": "sess-junk", "approved_tools": [None, 5, {"x": 1}, "x" * 100]})
    assert all(o["context_reset"]["status"] == "approval_required" for o in seen)
