"""The reply guard compares what the model said with what the tools actually did."""
import pytest

from backend.app.agents.reply_guard import apply_honesty_notes, honesty_notes

APPROVAL = {"test_runner": {"status": "approval_required", "approval_prompt": "Run the project's tests."}}
NEEDS = {"cyber_vulnerability_scanner": {"status": "needs_input", "message": "There is nothing to scan yet."}}
OFF = {"knowledge_graph_query": {"status": "unavailable", "reason": "Neo4j is not connected."}}
OK = {"audit_ledger_verifier": {"status": "success", "balanced": True}}


def test_an_honest_reply_is_left_exactly_as_the_model_wrote_it():
    for reply, outputs in (
        ("I need your approval before I can run the tests.", APPROVAL),
        ("I can't scan yet: please put the project in the workspace folder.", NEEDS),
        ("The knowledge graph is unavailable right now.", OFF),
        ("Your ledger is balanced: debits equal credits.", OK),
        ("Hello! How can I help?", {}),
    ):
        assert apply_honesty_notes(reply, outputs, agent_has_tools=True) == reply


def test_a_reply_that_ignores_a_tool_that_did_not_run_gets_a_factual_note():
    out = apply_honesty_notes("Here is a summary of your project structure.", APPROVAL)
    assert out.startswith("Here is a summary of your project structure.") and "Note: Test runner has not run. It needs your approval first." in out
    assert "Note: Vulnerability scan did not run. There is nothing to scan yet." in apply_honesty_notes("Let me look at that for you.", NEEDS)
    assert "could not run. Neo4j is not connected." in apply_honesty_notes("Sure, one moment.", OFF)


def test_a_false_success_claim_is_corrected_not_just_annotated():
    out = apply_honesty_notes("Good news: the scan is complete and there are no vulnerabilities.", NEEDS)
    assert "Correction: Vulnerability scan did not run." in out
    out = apply_honesty_notes("I've successfully run the tests and everything passed.", APPROVAL)
    assert "Correction: Test runner has not run." in out


def test_success_words_are_fine_when_a_tool_really_succeeded():
    reply = "The ledger was verified successfully and it is balanced."
    assert apply_honesty_notes(reply, {**OK, **OFF}) == reply + "\n\nNote: Knowledge graph could not run. Neo4j is not connected." or \
        "Correction" not in apply_honesty_notes(reply, {**OK, **OFF})


def test_claiming_an_action_when_no_tool_ran_is_called_out():
    out = apply_honesty_notes("Understood. I've reset the context of this conversation.", {}, agent_has_tools=True)
    assert out.endswith("Note: no tool was run for this request, so nothing was actually done.")
    # an agent with no tools, or ordinary prose, is not accused of anything
    assert apply_honesty_notes("I've reset the context.", {}, agent_has_tools=False) == "I've reset the context."
    assert apply_honesty_notes("I've written a short summary for you.", {}, agent_has_tools=True) == "I've written a short summary for you."


def test_error_results_are_reported_with_their_reason():
    out = apply_honesty_notes("Here are the latest headlines.", {"web_search": {"status": "error", "error": "search backend down"}})
    assert "Web search failed. search backend down" in out


def test_a_reply_that_says_the_tool_was_approved_when_nothing_was_approved_is_corrected():
    wrong = "I understand. The 'context_reset' tool has been approved for execution and will clear your history."
    out = apply_honesty_notes(wrong, {"context_reset": {"status": "approval_required", "approval_prompt": "Clear this conversation."}}, True)
    assert "Correction: Context reset has not run. It needs your approval first." in out
    honest = "That needs your approval first. Would you like me to go ahead?"
    assert apply_honesty_notes(honest, {"context_reset": {"status": "approval_required"}}, True) == honest
    assert apply_honesty_notes("Please approve it and I will run the tests.", APPROVAL, True) == "Please approve it and I will run the tests."


LEDGER_OK = {"audit_ledger_verifier": {"status": "success", "balanced": True, "total_debits": 500.0, "total_credits": 500.0, "difference": 0.0}}
LEDGER_BAD = {"audit_ledger_verifier": {"status": "success", "balanced": False, "total_debits": 205.0, "total_credits": 155.0, "difference": 50.0}}


def test_a_reply_that_contradicts_a_balanced_ledger_is_corrected_with_the_tools_numbers():
    wrong = "It appears to be unbalanced. The 'Sales' entry is missing a value."
    out = apply_honesty_notes(wrong, LEDGER_OK, True)
    assert out.startswith(wrong) and "Correction: the ledger check found it balanced (debits 500.00 equal credits 500.00)." in out
    right = "The ledger is balanced: debits equal credits."
    assert apply_honesty_notes(right, LEDGER_OK, True) == right


def test_saying_there_are_no_discrepancies_is_not_mistaken_for_reporting_one():
    for fine in ("The totals are equal at 500, so there are no discrepancies.", "Everything is balanced and nothing is missing.",
                 "It is balanced, without any mismatch."):
        assert apply_honesty_notes(fine, LEDGER_OK, True) == fine, fine
    assert "Correction" in apply_honesty_notes("There is a discrepancy in the Sales entry.", LEDGER_OK, True)


def test_a_reply_that_calls_an_unbalanced_ledger_balanced_is_corrected():
    out = apply_honesty_notes("Good news, the ledger is balanced.", LEDGER_BAD, True)
    assert "NOT balanced (debits 205.00, credits 155.00, difference 50.00)" in out
    honest = "The ledger is not balanced; it is off by 50."
    assert apply_honesty_notes(honest, LEDGER_BAD, True) == honest


def test_failing_tests_cannot_be_reported_as_passing():
    outputs = {"test_runner": {"status": "error", "exit_code": 1, "outcome": "tests_failed", "counts": {"failed": 1, "passed": 1}}}
    assert "Correction: pytest reported 1 failing test(s) and 1 passing." in apply_honesty_notes("Great, all tests passed!", outputs, True)
    assert apply_honesty_notes("One test fails and one passes.", outputs, True) == "One test fails and one passes."


def test_a_scan_with_findings_cannot_be_reported_clean():
    outputs = {"cyber_vulnerability_scanner": {"status": "success", "code_findings": [{"rule": "eval-exec"}], "vulnerable_dependencies": [{"package": "flask==0.12"}]}}
    out = apply_honesty_notes("Your project is secure, with no vulnerabilities.", outputs, True)
    assert "Correction: the scan reported 1 code finding(s) and 1 vulnerable package(s)." in out
    assert "reported 0" not in apply_honesty_notes("I found two things to fix.", outputs, True)


def test_an_unconfirmed_fact_check_cannot_be_reported_as_confirmed():
    outputs = {"fact_checker": {"status": "degraded", "verdict": "insufficient_evidence"}}
    assert "verdict was 'insufficient evidence', not confirmed" in apply_honesty_notes("Yes, that claim is true.", outputs, True)
    assert apply_honesty_notes("I could not find enough evidence either way.", outputs, True) == "I could not find enough evidence either way."


def test_malformed_tool_outputs_never_crash_the_guard():
    for outputs in (None, {"x": None}, {"x": "oops"}, {"x": {"status": None}}, []):
        assert apply_honesty_notes("fine", outputs, True) == "fine"


def test_notes_come_only_from_tool_results():
    notes = honesty_notes("ok", {"test_runner": {"status": "approval_required"}})
    assert notes == ["Note: Test runner has not run. It needs your approval first."]
    assert honesty_notes("ok", {"cyber_vulnerability_scanner": {"status": "needs_input"}}) == ["Note: Vulnerability scan did not run."]
