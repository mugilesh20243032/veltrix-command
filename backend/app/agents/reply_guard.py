"""
Reply honesty guard: compare what the model SAID with what the tools actually DID.

A language model narrates; it can say "scan complete" about a scan that never ran. This module is deterministic and
independent of the model. It looks at the tool outputs and, when the reply contradicts or omits what happened, appends a
short factual note (or a correction). It never rewrites the model's words and never adds anything the tools did not report.
"""
import re
from typing import Any, Dict, List, Optional

NOT_DONE = ("unavailable", "needs_input", "blocked", "approval_required", "error")

# Words that show the reply already tells the user about this kind of problem.
_ACKNOWLEDGES = {
    "approval_required": ("your approval", "need approval", "needs approval", "require approval", "requires approval", "awaiting approval",
                          "waiting for approval", "pending approval", "approve it", "approve this", "approve the", "permission", "confirm"),
    "unavailable": ("unavailable", "not available", "isn't available", "unable", "cannot", "can't", "not able", "offline", "not connected", "not set up"),
    "needs_input": ("need", "provide", "specify", "which ", "paste", "name the", "tell me", "share", "workspace", "folder", "please"),
    "blocked": ("blocked", "not allowed", "refus", "cannot", "can't", "unable", "outside"),
    "error": ("error", "failed", "couldn't", "could not", "unable", "problem", "wasn't able", "not able"),
}

# Claims of success that would be false if the tool did not complete.
_SUCCESS = re.compile(
    r"\b(?:no (?:vulnerabilit|issues|problems|errors)|all (?:tests )?pass|tests? passed|successfully|has been (?:run|reset|cleared|restarted|completed|scanned|created|saved)|"
    r"have (?:run|reset|cleared|restarted|scanned|created|saved)|scan (?:is )?complete|is secure|looks clean|verified)\b", re.I)

# "has been approved" / "I approved it": nobody has approved anything while the tool is waiting for approval.
_FALSE_APPROVAL = re.compile(r"\b(?:has|have|had|been|was|were|is|are|got|already|now)\s+(?:been\s+|already\s+|now\s+)*(?:approved|authorized|authorised|cleared for)\b|\bi(?:'ve| have)?\s+approved\b", re.I)

# First-person claims of an action having been performed.
_ACTION_CLAIM = re.compile(
    r"\b(?:i(?:'ve| have| just| already)|i(?:'ll| will) now|has been|have been|is now|are now)\s+"
    r"(?:reset|cleared|restarted|deleted|removed|run|executed|scanned|saved|sent|installed|dispatched|queued)\b", re.I)   # not "written/created": prose is not a tool action


def did_not_run(result: Any) -> bool:
    """True when the tool never produced a result. A runner that executed and reported failures (it has an exit_code)
    did run: its failure is a finding, not a missing result."""
    if not isinstance(result, dict) or result.get("status") not in NOT_DONE:
        return False
    return not (result.get("status") == "error" and "exit_code" in result)


def _label(name: str) -> str:
    from backend.app.tools.registry import get_spec
    spec = get_spec(name)
    return spec.label if spec else name


def _reason(status: str, result: Dict[str, Any]) -> str:
    text = (result.get("reason") or result.get("message") or result.get("error") or result.get("approval_prompt") or "").strip()
    return text[:200]


# ── contradictions with a tool that DID run ──────────────────────────────────────────────────────────────────
# Only for results where a wrong sentence would mislead the user on something that matters. Each rule looks at the
# tool's own numbers and the reply's wording; when they disagree the correction quotes the tool, not the model.

_NEGATED_BALANCE = re.compile(r"\b(?:unbalanced|not\s+balanced|out\s+of\s+balance|doesn'?t\s+balance|does\s+not\s+balance|missing|discrepanc\w+|mismatch\w*)\b", re.I)
_CLAIMS_BALANCED = re.compile(r"(?<!un)(?<!not )\b(?:is|are|looks?|appears?|seems?)\s+(?:to be\s+)?balanced\b|\bdebits (?:and|equal|match)", re.I)
_CLAIMS_ALL_PASS = re.compile(r"\b(?:all|every)\s+(?:the\s+)?tests?\s+(?:passed|pass)\b|\bno\s+(?:test\s+)?failures?\b|\beverything\s+passed\b", re.I)
_CLAIMS_CLEAN = re.compile(r"\bno\s+(?:vulnerabilit\w+|security\s+(?:issues|problems)|secrets?|issues\s+found)\b|\b(?:is|looks?)\s+(?:secure|clean|safe)\b", re.I)
_CLAIMS_TRUE = re.compile(r"\b(?:is|was|are)\s+(?:true|correct|accurate|confirmed|verified)\b|\bconfirmed\b|\bsupported by\b", re.I)


# "no discrepancies", "nothing missing", "without any mismatch" say the opposite of what the bare word says.
_PROBLEM_NEGATED = re.compile(r"\b(?:no|not|nor|without|nothing|zero|free\s+of|any)\s+(?:\w+\s+){0,2}?(?:discrepanc\w+|mismatch\w*|missing)\b", re.I)


def _money(x: Any) -> str:
    try:
        return f"{float(x):,.2f}"
    except (TypeError, ValueError):
        return str(x)


def contradiction_notes(reply: str, tool_outputs: Optional[Dict[str, Any]]) -> List[str]:
    outputs = tool_outputs if isinstance(tool_outputs, dict) else {}
    text = reply or ""
    notes: List[str] = []

    r = outputs.get("audit_ledger_verifier")
    if isinstance(r, dict) and r.get("status") == "success" and "balanced" in r:
        text = _PROBLEM_NEGATED.sub(" ", text)
        if r["balanced"] and _NEGATED_BALANCE.search(text):
            notes.append(f"Correction: the ledger check found it balanced (debits {_money(r.get('total_debits'))} equal credits {_money(r.get('total_credits'))}).")
        elif not r["balanced"] and _CLAIMS_BALANCED.search(text) and not _NEGATED_BALANCE.search(text):
            notes.append(f"Correction: the ledger check found it NOT balanced (debits {_money(r.get('total_debits'))}, credits {_money(r.get('total_credits'))}, difference {_money(r.get('difference'))}).")

    r = outputs.get("test_runner")
    if isinstance(r, dict) and isinstance(r.get("counts"), dict):
        failed, passed = r["counts"].get("failed", 0) + r["counts"].get("error", 0), r["counts"].get("passed", 0)
        if failed and _CLAIMS_ALL_PASS.search(text):
            notes.append(f"Correction: pytest reported {failed} failing test(s) and {passed} passing.")

    r = outputs.get("cyber_vulnerability_scanner")
    if isinstance(r, dict) and r.get("status") in ("success", "degraded"):
        found = len(r.get("code_findings") or []) + len(r.get("vulnerable_dependencies") or [])
        if found and _CLAIMS_CLEAN.search(text):
            notes.append(f"Correction: the scan reported {len(r.get('code_findings') or [])} code finding(s) and {len(r.get('vulnerable_dependencies') or [])} vulnerable package(s).")

    r = outputs.get("fact_checker")
    if isinstance(r, dict) and r.get("verdict") in ("insufficient_evidence", "insufficient", "contradicted", "mixed") and _CLAIMS_TRUE.search(text):
        notes.append(f"Correction: the fact check's verdict was '{str(r['verdict']).replace('_', ' ')}', not confirmed.")
    return notes


def honesty_notes(reply: str, tool_outputs: Optional[Dict[str, Any]], agent_has_tools: bool = False) -> List[str]:
    """Notes to append, each one a plain statement of fact taken from the tool results. Empty if the reply is already honest."""
    low = (reply or "").lower()
    notes: List[str] = []
    outputs = tool_outputs if isinstance(tool_outputs, dict) else {}
    succeeded = [n for n, r in outputs.items() if isinstance(r, dict) and not did_not_run(r)]
    for name, result in outputs.items():
        if not did_not_run(result):
            continue
        status = result["status"]
        acknowledged = any(m in low for m in _ACKNOWLEDGES[status])
        overclaims = bool(_SUCCESS.search(reply or "")) and not succeeded
        if status == "approval_required" and _FALSE_APPROVAL.search(reply or ""):
            overclaims = True
        if acknowledged and not overclaims:
            continue
        label, why = _label(name), _reason(status, result)
        if status == "approval_required":
            body = f"{label} has not run. It needs your approval first."
        elif status == "needs_input":
            body = f"{label} did not run. {why}".strip()
        elif status == "blocked":
            body = f"{label} was blocked. {why}".strip()
        elif status == "unavailable":
            body = f"{label} could not run. {why}".strip()
        else:
            body = f"{label} failed. {why}".strip()
        notes.append(("Correction: " if overclaims else "Note: ") + body)
    # The agent has tools but none was chosen, and the reply still says an action was performed.
    if agent_has_tools and not outputs and _ACTION_CLAIM.search(reply or ""):
        notes.append("Note: no tool was run for this request, so nothing was actually done.")
    return notes + contradiction_notes(reply, outputs)


def apply_honesty_notes(reply: str, tool_outputs: Optional[Dict[str, Any]], agent_has_tools: bool = False) -> str:
    """Return the reply with factual notes appended when it misreports what the tools did."""
    notes = honesty_notes(reply, tool_outputs, agent_has_tools)
    return reply if not notes else reply.rstrip() + "\n\n" + " ".join(notes)
