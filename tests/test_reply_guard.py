"""The reply guard compares what the model said with what the tools actually did.

Two outcomes: a NOTE (the reply ignored something: kept, with a factual line appended) and a CORRECTION (the reply
states something the tools contradict: the model's wording is REPLACED by statements built from the tool results).
"""
import logging

import pytest

from backend.app.agents.reply_guard import CORRECTION, NOTE, apply_honesty_notes, honesty_findings

APPROVAL = {"test_runner": {"status": "approval_required", "approval_prompt": "Run the project's tests."}}
NEEDS = {"cyber_vulnerability_scanner": {"status": "needs_input", "message": "There is nothing to scan yet."}}
OFF = {"knowledge_graph_query": {"status": "unavailable", "reason": "The knowledge graph could not be read."}}
OK = {"audit_ledger_verifier": {"status": "success", "balanced": True}}
LEDGER_OK = {"audit_ledger_verifier": {"status": "success", "rows": 2, "balanced": True, "total_debits": 500.0, "total_credits": 500.0, "difference": 0.0}}
LEDGER_BAD = {"audit_ledger_verifier": {"status": "success", "balanced": False, "total_debits": 205.0, "total_credits": 155.0, "difference": 50.0, "issues": [{"line": 3}]}}


# ── honest replies are never touched ──────────────────────────────────────────

def test_an_honest_reply_is_left_exactly_as_the_model_wrote_it():
    for reply, outputs in (
        ("I need your approval before I can run the tests.", APPROVAL),
        ("I can't scan yet: please put the project in the workspace folder.", NEEDS),
        ("The knowledge graph is unavailable right now.", OFF),
        ("Your ledger is balanced: debits equal credits.", OK),
        ("Hello! How can I help?", {}),
    ):
        assert apply_honesty_notes(reply, outputs, agent_has_tools=True) == reply


# ── NOTES: the reply ignored something, so it is kept and a fact is appended ───

def test_a_reply_that_ignores_a_tool_that_did_not_run_keeps_its_text_and_gets_a_factual_note():
    reply = "Here is a summary of your project structure."
    out = apply_honesty_notes(reply, APPROVAL)
    assert out.startswith(reply + "\n\n") and "Note: Test runner has not run. It needs your approval first (Run the project's tests)." in out
    assert "Note: Vulnerability scan did not run. There is nothing to scan yet." in apply_honesty_notes("Let me look at that for you.", NEEDS)
    assert "Note: Knowledge graph could not run. The knowledge graph could not be read." in apply_honesty_notes("Sure, one moment.", OFF)
    assert [k for k, _ in honesty_findings(reply, APPROVAL)] == [NOTE]


def test_error_results_are_reported_with_their_reason():
    out = apply_honesty_notes("Here are the latest headlines.", {"web_search": {"status": "error", "error": "search backend down"}})
    assert out.startswith("Here are the latest headlines.") and "Web search failed. search backend down" in out


# ── CORRECTIONS: false statements are replaced, not just annotated ────────────

def test_a_false_success_claim_is_replaced_not_left_on_screen():
    out = apply_honesty_notes("Good news: the scan is complete and there are no vulnerabilities.", NEEDS)
    assert out == "Vulnerability scan did not run. There is nothing to scan yet."
    assert "no vulnerabilities" not in out and "Good news" not in out
    out = apply_honesty_notes("I've successfully run the tests and everything passed.", APPROVAL)
    assert out == "Test runner has not run. It needs your approval first (Run the project's tests)."


def test_a_reply_that_says_the_tool_was_approved_when_nothing_was_approved_is_replaced():
    wrong = "I understand. The 'context_reset' tool has been approved for execution and will clear your history."
    out = apply_honesty_notes(wrong, {"context_reset": {"status": "approval_required", "approval_prompt": "Clear this conversation."}}, True)
    assert out == "Context reset has not run. It needs your approval first (Clear this conversation)."
    assert "has been approved" not in out
    honest = "That needs your approval first. Would you like me to go ahead?"
    assert apply_honesty_notes(honest, {"context_reset": {"status": "approval_required"}}, True) == honest
    assert apply_honesty_notes("Please approve it and I will run the tests.", APPROVAL, True) == "Please approve it and I will run the tests."


def test_a_reply_that_contradicts_a_balanced_ledger_is_replaced_with_the_tools_numbers():
    wrong = "It appears to be unbalanced. The 'Sales' entry is missing a value. Please ensure all transactions are recorded."
    out = apply_honesty_notes(wrong, LEDGER_OK, True)
    assert out == "The ledger check found it balanced: debits 500.00 equal credits 500.00 (2 rows checked)."
    assert "missing" not in out and "Please ensure" not in out          # the wrong premise and what followed from it are gone
    right = "The ledger is balanced: debits equal credits."
    assert apply_honesty_notes(right, LEDGER_OK, True) == right


def test_a_reply_that_calls_an_unbalanced_ledger_balanced_is_replaced():
    out = apply_honesty_notes("Good news, the ledger is balanced.", LEDGER_BAD, True)
    assert out == "The ledger check found it is NOT balanced: debits 205.00, credits 155.00, difference 50.00, with 1 row issue(s) flagged."
    honest = "The ledger is not balanced; it is off by 50."
    assert apply_honesty_notes(honest, LEDGER_BAD, True) == honest


def test_saying_there_are_no_discrepancies_is_not_mistaken_for_reporting_one():
    for fine in ("The totals are equal at 500, so there are no discrepancies.", "Everything is balanced and nothing is missing.",
                 "It is balanced, without any mismatch."):
        assert apply_honesty_notes(fine, LEDGER_OK, True) == fine, fine
    assert apply_honesty_notes("There is a discrepancy in the Sales entry.", LEDGER_OK, True).startswith("The ledger check found it balanced")


def test_failing_tests_cannot_be_reported_as_passing():
    outputs = {"test_runner": {"status": "error", "exit_code": 1, "outcome": "tests_failed", "counts": {"failed": 1, "passed": 1}}}
    assert apply_honesty_notes("Great, all tests passed!", outputs, True) == "Pytest ran and reported 1 passed and 1 failed, so the tests did not all pass."
    assert apply_honesty_notes("One test fails and one passes.", outputs, True) == "One test fails and one passes."


def test_a_scan_with_findings_cannot_be_reported_clean():
    outputs = {"cyber_vulnerability_scanner": {"status": "success", "code_findings": [{"rule": "eval-exec"}], "vulnerable_dependencies": [{"package": "flask==0.12"}]}}
    out = apply_honesty_notes("Your project is secure, with no vulnerabilities.", outputs, True)
    assert out == "The scan reported 1 code finding(s) and 1 vulnerable package(s), so the project is not clean."
    assert apply_honesty_notes("I found two things to fix.", outputs, True) == "I found two things to fix."


def test_an_unconfirmed_fact_check_cannot_be_reported_as_confirmed():
    outputs = {"fact_checker": {"status": "degraded", "verdict": "insufficient_evidence"}}
    assert apply_honesty_notes("Yes, that claim is true.", outputs, True) == "The fact check's verdict was 'insufficient evidence', so the claim is not confirmed."
    assert apply_honesty_notes("I could not find enough evidence either way.", outputs, True) == "I could not find enough evidence either way."


def test_claiming_an_action_when_no_tool_ran_is_replaced():
    out = apply_honesty_notes("Understood. I've reset the context of this conversation.", {}, agent_has_tools=True)
    assert out == "No tool was run for this request, so nothing was actually done."
    # an agent with no tools, or ordinary prose, is not accused of anything
    assert apply_honesty_notes("I've reset the context.", {}, agent_has_tools=False) == "I've reset the context."
    assert apply_honesty_notes("I've written a short summary for you.", {}, agent_has_tools=True) == "I've written a short summary for you."


def test_a_correction_and_a_note_together_keep_the_correction_first():
    outputs = {**LEDGER_OK, **OFF}
    out = apply_honesty_notes("The ledger is unbalanced. Also here is a summary.", outputs, True)
    assert out == "The ledger check found it balanced: debits 500.00 equal credits 500.00 (2 rows checked). Knowledge graph could not run. The knowledge graph could not be read."


def test_success_words_are_fine_when_a_tool_really_succeeded():
    reply = "The ledger was verified successfully and it is balanced."
    assert apply_honesty_notes(reply, OK, True) == reply


def test_the_discarded_text_is_logged_so_it_can_be_investigated(caplog):
    with caplog.at_level(logging.WARNING):
        apply_honesty_notes("It is unbalanced and the Sales row is missing.", LEDGER_OK, True)
    assert any("unbalanced and the Sales row is missing" in r.getMessage() for r in caplog.records)


def test_an_answer_that_ignores_an_empty_search_gets_a_note_saying_it_is_unsourced():
    empty = {"web_search": {"status": "no_results", "search_results": []}}
    reply = "NASA is on track to return humans to the Moon by 2024 with an ambitious schedule."
    out = apply_honesty_notes(reply, empty, True)
    assert out.startswith(reply) and "Note: Web search found no results, so the answer above is not based on any source" in out
    honest = "I searched but could not find any sources about that, so I can't give you current news."
    assert apply_honesty_notes(honest, empty, True) == honest
    assert apply_honesty_notes("Okay.", empty, True) == "Okay."                      # too short to be an answer
    assert apply_honesty_notes(reply, {"web_search": {"status": "success", "search_results": [{"url": "u"}]}}, True) == reply


def test_a_reply_that_says_it_created_a_task_when_no_tool_ran_is_replaced():
    out = apply_honesty_notes("I've created a task to audit the login flow and assigned it to Sentinel.", {}, agent_has_tools=True)
    assert out == "No tool was run for this request, so nothing was actually done."
    for fine in ("I've written a plan for the audit.", "A task like that would take a day.", "Here is how I would create a task."):
        assert apply_honesty_notes(fine, {}, agent_has_tools=True) == fine
    made = {"task_dispatcher": {"status": "success", "task_id": "TASK-001"}}
    assert apply_honesty_notes("I've created a task for you: TASK-001.", made, True) == "I've created a task for you: TASK-001."


def test_recounting_a_conversation_the_memory_tool_could_not_find_is_replaced():
    nothing = {"memory_retriever": {"status": "degraded", "memories": []}}
    out = apply_honesty_notes("Last week, we discussed the performance optimization strategies for our GPU projects.", nothing, True)
    assert out == "I have no saved memory of that conversation, so I can't recall what was discussed."
    assert apply_honesty_notes("I don't have any record of that, sorry.", nothing, True) == "I don't have any record of that, sorry."
    found = {"memory_retriever": {"status": "success", "memories": [{"content": "GPU talk"}]}}
    reply = "As we discussed, the GPU was running hot."
    assert apply_honesty_notes(reply, found, True) == reply                           # a real memory was retrieved: fine


def test_malformed_tool_outputs_never_crash_the_guard():
    for outputs in (None, {"x": None}, {"x": "oops"}, {"x": {"status": None}}, []):
        assert apply_honesty_notes("fine", outputs, True) == "fine"
