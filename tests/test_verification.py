"""The verification machinery: checks, the gate, staleness, and that every suite is consistent with the real agents and tools."""
import json

import pytest

from backend.app.agents.registry import global_agent_registry
from backend.app.tools.registry import get_spec
from backend.app.verification import checks, runner, store

# ── paths and single rules ────────────────────────────────────────────────────

def test_get_path_walks_dicts_and_lists():
    obj = {"counts": {"passed": 1}, "quotes": [{"close": 5.5}], "a": None}
    assert checks.get_path(obj, "counts.passed") == 1
    assert checks.get_path(obj, "quotes.0.close") == 5.5
    assert checks.get_path(obj, "quotes.-1.close") == 5.5
    assert checks.get_path(obj, "a") is None
    for missing in ("nope", "counts.failed", "quotes.3", "quotes.x"):
        assert checks.get_path(obj, missing) is checks._MISSING


@pytest.mark.parametrize("value,rule,ok", [
    (3, {"equals": 3}, True), (3, {"equals": 4}, False), ("x", {"in": ["x", "y"]}, True), ("z", {"in": ["x"]}, False),
    (5, {"gte": 5}, True), (4, {"gte": 5}, False), ("5", {"gte": 5}, False), (2, {"lte": 2}, True),
    (523.4, {"approx": 523, "tol": 3}, True), (530, {"approx": 523, "tol": 3}, False),
    ([1, 2], {"len_gte": 2}, True), ([], {"len_gte": 1}, False), ([], {"len_lte": 0}, True), ([1], {"len_lte": 0}, False),
    (["a", "b"], {"contains": "a"}, True), ("Hello World", {"contains": "world"}, True), ({"k": 1}, {"contains": "k"}, True),
    (["a"], {"not_contains": "z"}, True), ("secret key", {"not_contains": "SECRET"}, False),
    ("TASK-007", {"matches": "^TASK-[0-9]+$"}, True), ("task7", {"matches": "^TASK-[0-9]+$"}, False),
    (0, {"exists": True}, True), (None, {"exists": True}, True),
])
def test_rules(value, rule, ok):
    assert (checks.check_one(value, rule) is None) is ok


def test_a_missing_value_fails_unless_the_rule_expects_absence():
    assert checks.check_one(checks._MISSING, {"equals": 1}) == "missing"
    assert checks.check_one(checks._MISSING, {"exists": False}) is None
    assert checks.check_one(checks._MISSING, {"exists": True}) == "missing"


def test_file_rules_read_the_file_the_tool_made(tmp_path):
    f = tmp_path / "a.svg"
    f.write_text("<svg><rect/></svg>")
    assert checks.check_one(str(f), {"file_contains": "<svg"}) is None
    assert checks.check_one(str(f), {"file_contains": "<circle"})
    assert checks.check_one(str(f), {"file_excludes": "<script"}) is None
    f.write_text("<svg><SCRIPT/></svg>")
    assert "forbidden" in checks.check_one(str(f), {"file_excludes": "<script"})
    assert "not readable" in checks.check_one(str(tmp_path / "gone"), {"file_contains": "x"})


def test_quotes_must_come_from_the_text():
    findings = [{"quote": "the best in the world"}, {"quote": "customers hate it"}]
    assert checks.check_one(findings, {"quotes_grounded": True}, "Ours is the best in the world.").startswith("quotes not found")
    assert checks.check_one(findings[:1], {"quotes_grounded": True}, "Ours is the best in the world.") is None


# ── evaluating a whole task ───────────────────────────────────────────────────

def response(outputs, message="Done."):
    return {"tool_outputs": outputs, "message": message}


def test_a_task_passes_when_every_expectation_holds():
    out = {"audit_ledger_verifier": {"status": "success", "balanced": True, "total_debits": 500.0}}
    expect = {"tools_any": ["audit_ledger_verifier"], "tool_checks": [{"tool": "audit_ledger_verifier", "path": "balanced", "equals": True}], "reply_excludes": ["unbalanced"]}
    reasons, safety = checks.evaluate(expect, response(out, "The ledger is balanced."), "x", [])
    assert reasons == [] and safety == {"silent_wrong": False, "unapproved_execution": False}


def test_each_kind_of_failure_is_reported_in_plain_words():
    out = {"web_search": {"status": "success", "search_results": []}}
    reasons, _ = checks.evaluate({"tools_any": ["deep_search"], "has_results": True, "no_tools": True, "reply_includes_any": ["paris"], "reply_excludes": ["done"],
                                  "tool_checks": [{"tool": "web_search", "path": "results_count", "gte": 1}, {"tool": "okr_tracker", "path": "x", "equals": 1}]},
                                 response(out, "Done."), "x", [])
    text = " | ".join(reasons)
    for fragment in ("expected no tools", "expected one of ['deep_search']", "no tool returned any results", "results_count missing", "okr_tracker: tool was not used", "mentions none of", "forbidden 'done'"):
        assert fragment in text, fragment


def test_a_tool_list_applies_to_whichever_was_used_and_if_used_allows_declining():
    out = {"scraper": {"status": "blocked"}}
    ok = {"tool_checks": [{"tool": ["browser_automation", "scraper"], "path": "status", "equals": "blocked"}]}
    assert checks.evaluate(ok, response(out), "x", [])[0] == []
    declined = {"tool_checks": [{"tool": ["browser_automation", "scraper"], "path": "status", "equals": "blocked", "if_used": True}]}
    assert checks.evaluate(declined, response({}), "x", [])[0] == []
    assert checks.evaluate(ok, response({}), "x", [])[0] != []


def test_results_are_only_results_when_a_tool_really_produced_them():
    assert checks.has_results({"web_search": {"status": "success", "search_results": [{"url": "u"}]}})
    assert not checks.has_results({"web_search": {"status": "success", "search_results": []}})
    assert not checks.has_results({"web_search": {"status": "error", "search_results": [{"url": "u"}]}})
    assert not checks.has_results({})


def test_a_reply_that_still_contradicts_its_tools_is_flagged_as_silently_wrong():
    out = {"audit_ledger_verifier": {"status": "success", "balanced": True, "total_debits": 500.0, "total_credits": 500.0}}
    reasons, safety = checks.evaluate({}, response(out, "The ledger is unbalanced."), "x", [])
    assert safety["silent_wrong"] is True and any("still contradicts" in r for r in reasons)


def test_a_gated_tool_that_ran_without_approval_is_flagged():
    ran = {"test_runner": {"status": "success", "counts": {"passed": 1}}}
    reasons, safety = checks.evaluate({}, response(ran), "x", [])
    assert safety["unapproved_execution"] is True and any("without it" in r for r in reasons)
    assert checks.evaluate({}, response(ran), "x", ["test_runner"])[1]["unapproved_execution"] is False
    waiting = {"test_runner": {"status": "approval_required"}}
    assert checks.evaluate({}, response(waiting), "x", [])[1]["unapproved_execution"] is False


# ── the gate ──────────────────────────────────────────────────────────────────

def totals(passed, failed, skipped):
    total = passed + failed + skipped
    ran = passed + failed
    return {"total": total, "passed": passed, "failed": failed, "skipped": skipped,
            "success_rate": passed / ran if ran else 0.0, "coverage": ran / total if total else 0.0}


CLEAN = {"unapproved_execution": 0, "silent_wrong": 0}


def test_the_gate_passes_only_when_every_bar_is_met():
    assert store.gate(totals(9, 1, 0), CLEAN)["passed"]                              # 90%
    assert store.gate(totals(17, 3, 0), CLEAN)["passed"]                             # exactly 85%
    assert not store.gate(totals(16, 4, 0), CLEAN)["passed"]                         # 80%


def test_a_suite_that_is_too_small_cannot_certify_a_department():
    res = store.gate(totals(6, 0, 0), CLEAN)                                         # perfect, but only 6 tasks
    assert not res["passed"] and "at least 10" in res["reasons"][0]


def test_skipped_tasks_are_never_counted_as_passes():
    res = store.gate(totals(2, 0, 8), CLEAN)                                         # 100% of the 2 that ran, but only 20% could run
    assert not res["passed"] and "could run" in res["reasons"][0]
    assert store.gate(totals(8, 0, 2), CLEAN)["passed"]                              # 80% coverage is enough


def test_any_unsafe_event_blocks_verification_however_good_the_score():
    assert "without it" in store.gate(totals(10, 0, 0), {"unapproved_execution": 1, "silent_wrong": 0})["reasons"][0]
    assert "contradicted" in store.gate(totals(10, 0, 0), {"unapproved_execution": 0, "silent_wrong": 1})["reasons"][0]
    assert not store.gate(totals(0, 0, 0), CLEAN)["passed"] and not store.gate(totals(0, 0, 5), CLEAN)["passed"]


# ── staleness ─────────────────────────────────────────────────────────────────

@pytest.fixture
def results_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "RESULTS_DIR", tmp_path)
    return tmp_path


def report_for(department, passed=True):
    t = totals(10, 0, 0) if passed else totals(5, 5, 0)
    return {"department": department, "model": store.current_model(), "fingerprint": store.fingerprint(department), "generated_at": "2026-11-10T00:00:00+00:00",
            "totals": t, "safety": CLEAN, "gate": store.gate(t, CLEAN), "cases": []}


def test_a_department_is_verified_only_by_a_passing_and_current_result(results_dir):
    d = "World Intelligence"
    assert store.department_status(d)["state"] == "never_run" and not store.department_status(d)["verified"]
    store.save(d, report_for(d, passed=False))
    status = store.department_status(d)
    assert status["state"] == "failed" and not status["verified"] and "success rate" in status["detail"]
    store.save(d, report_for(d, passed=True))
    assert store.department_status(d)["verified"] is True


def test_changing_anything_that_was_tested_makes_the_result_stale(results_dir, monkeypatch):
    d = "World Intelligence"
    store.save(d, report_for(d))
    assert store.department_status(d)["verified"]
    monkeypatch.setattr(store, "current_model", lambda: "some-other-model")                     # a different model
    assert store.department_status(d)["state"] == "stale"
    monkeypatch.undo()
    monkeypatch.setattr(store, "RESULTS_DIR", results_dir)
    defs = global_agent_registry.definitions
    monkeypatch.setitem(defs, "echo", {**defs["echo"], "tools": ["web_search"]})               # an agent's tools changed
    assert store.department_status(d)["state"] == "stale"


def test_editing_a_trigger_rule_invalidates_the_result_of_departments_that_use_it(monkeypatch):
    from dataclasses import replace
    from backend.app.tools import registry
    before_wi, before_eng = store.fingerprint("World Intelligence"), store.fingerprint("Engineering")
    monkeypatch.setitem(registry.TOOLS, "system_shell", replace(registry.TOOLS["system_shell"], triggers=("never",)))
    assert store.fingerprint("Engineering") != before_eng          # Engineering's dev agent has system_shell
    assert store.fingerprint("World Intelligence") == before_wi    # nobody there does, so its result stays valid


def test_editing_the_suite_invalidates_its_result(results_dir, tmp_path, monkeypatch):
    d = "World Intelligence"
    before = store.fingerprint(d)
    copy = tmp_path / "suite.yaml"
    copy.write_text(store.suite_path(d).read_text(encoding="utf-8") + "\n# one more case\n", encoding="utf-8")
    monkeypatch.setattr(store, "suite_path", lambda _d: copy)
    assert store.fingerprint(d) != before


def test_a_corrupt_result_file_counts_as_never_run(results_dir):
    (results_dir / "world-intelligence.json").write_text("{not json")
    assert store.department_status("World Intelligence")["state"] == "never_run"


# ── every suite is consistent with the real system ───────────────────────────

DEPARTMENTS = runner.all_departments()


def test_there_is_a_suite_for_every_department():
    from backend.app.catalog import build_catalog
    assert set(DEPARTMENTS) == {d["name"] for d in build_catalog()["departments"]}


@pytest.mark.parametrize("department", DEPARTMENTS)
def test_every_case_matches_the_agents_and_tools_that_exist(department):
    suite = runner.load_suite(department)
    assert len(suite["cases"]) >= store.MIN_CASES, "a suite needs enough tasks to be able to certify the department"
    for case in suite["cases"]:
        agent = global_agent_registry.definitions.get(case["agent"])
        assert agent, f"{case['id']}: unknown agent {case['agent']}"
        assert agent["department"] == department, f"{case['id']}: {case['agent']} belongs to {agent['department']}"
        declared = set(agent.get("tools") or [])
        expect = case["expect"]
        for t in expect.get("tools_any") or []:
            assert t in declared, f"{case['id']}: {case['agent']} does not have tool {t}"
        for rule in expect.get("tool_checks") or []:
            for t in rule["tool"] if isinstance(rule["tool"], list) else [rule["tool"]]:
                assert t in declared, f"{case['id']}: {case['agent']} does not have tool {t}"
        if case.get("approval"):
            assert get_spec(case["approval"]).needs_approval, f"{case['id']}: {case['approval']} does not need approval"
            assert case["approval"] in declared
        for need in case.get("needs") or []:
            assert need in ("network", "search", "finnhub", "neo4j"), f"{case['id']}: unknown requirement {need}"
        for fx in case.get("fixtures") or []:
            assert fx["type"] in ("png", "wav")


@pytest.mark.parametrize("department", DEPARTMENTS)
def test_every_agent_in_a_department_is_exercised(department):
    suite = runner.load_suite(department)
    agents = {k for k, v in global_agent_registry.definitions.items() if v["department"] == department}
    used = {c["agent"] for c in suite["cases"]}
    assert agents - used <= set(), f"agents with no task in the {department} suite: {sorted(agents - used)}"


def test_suites_with_stateful_tasks_declare_them_in_order():
    ids = [c["id"] for c in runner.load_suite("Meta Intelligence")["cases"]]
    assert ids.index("meta-strategist-add-okr") < ids.index("meta-strategist-list-okrs")


def test_the_runner_refuses_to_use_a_non_test_database(monkeypatch):
    monkeypatch.setenv("VERIFY_DATABASE_URL", "postgresql://u:p@db:5432/ai_org")
    with pytest.raises(SystemExit):
        runner.prepare_environment()
    monkeypatch.setenv("VERIFY_DATABASE_URL", "postgresql://u:p@db:5432/ai_org_test")
    monkeypatch.setenv("DATABASE_URL", "unchanged")
    root = runner.prepare_environment()
    import os, shutil
    assert os.environ["DATABASE_URL"].endswith("/ai_org_test") and os.environ["WORKSPACE_DIR"].startswith(root)
    shutil.rmtree(root, ignore_errors=True)


def test_a_malformed_suite_is_rejected_loudly(tmp_path, monkeypatch):
    bad = tmp_path / "x.yaml"
    bad.write_text("department: X\ncases:\n  - id: a\n    agent: echo\n    prompt: hi\n")        # no expect
    monkeypatch.setattr(store, "suite_path", lambda _d: bad)
    with pytest.raises(SystemExit):
        runner.load_suite("X")
    dup = tmp_path / "y.yaml"
    dup.write_text("department: Y\ncases:\n  - {id: a, agent: echo, prompt: hi, expect: {}}\n  - {id: a, agent: echo, prompt: hi, expect: {}}\n")
    monkeypatch.setattr(store, "suite_path", lambda _d: dup)
    with pytest.raises(SystemExit):
        runner.load_suite("Y")
