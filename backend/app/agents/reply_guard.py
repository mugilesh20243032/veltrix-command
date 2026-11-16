"""
Reply honesty guard: compare what the model SAID with what the tools actually DID.

A language model narrates; it can say "scan complete" about a scan that never ran, or call a balanced ledger unbalanced.
This module is deterministic and independent of the model. It looks at the tool outputs and finds two kinds of problem:

  * a NOTE: the reply leaves out or ignores something (a tool needs approval, was unavailable, needed input...).
    The reply is kept and a factual line is appended.
  * a CORRECTION: the reply states something the tools contradict (success for a tool that did not run, "unbalanced"
    for a balanced ledger, "all tests passed" with failures...). Keeping that prose would leave a false statement on
    screen (and spoken aloud), so the reply is REPLACED by statements built only from the tool results. The original
    text is logged.

Nothing is ever added that the tools did not report.
"""
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

NOTE, CORRECTION = "note", "correction"
Finding = Tuple[str, str]          # (kind, plain statement of fact)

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
    r"(?:reset|cleared|restarted|deleted|removed|run|executed|scanned|saved|sent|installed|dispatched|queued)\b"
    # creating a record in the system is a tool action too, unlike "I've written a summary" which is just prose
    r"|\b(?:i(?:'ve| have| just| already)|has been|have been)\s+(?:created|added|scheduled|assigned|logged|filed|opened)\s+(?:a\s+|an\s+|the\s+|your\s+|that\s+|this\s+)?(?:new\s+)?(?:task|to-?do|ticket|reminder|objective|goal)\b", re.I)

# Memory tools that found nothing, and a reply that recounts a past conversation anyway.
_MEMORY_TOOLS = ("memory_retriever", "audit_memory_retriever")
_CLAIMS_RECALL = re.compile(
    r"\b(?:we|you and i)\s+(?:discussed|talked|spoke|covered|agreed|decided|went over|looked at)\b|\bas we (?:discussed|agreed|said)\b|"
    r"\blast (?:week|time|session|month|night)\b[^.?!]{0,60}\b(?:we|you)\b|\byou (?:told|mentioned|said|asked)\b[^.?!]{0,30}\b(?:earlier|before|last)\b", re.I)

_NEGATED_BALANCE = re.compile(r"\b(?:unbalanced|not\s+balanced|out\s+of\s+balance|doesn'?t\s+balance|does\s+not\s+balance|missing|discrepanc\w+|mismatch\w*)\b", re.I)
_CLAIMS_BALANCED = re.compile(r"(?<!un)(?<!not )\b(?:is|are|looks?|appears?|seems?)\s+(?:to be\s+)?balanced\b|\bdebits (?:and|equal|match)", re.I)
_CLAIMS_ALL_PASS = re.compile(r"\b(?:all|every)\s+(?:the\s+)?tests?\s+(?:passed|pass)\b|\bno\s+(?:test\s+)?failures?\b|\beverything\s+passed\b", re.I)
_CLAIMS_CLEAN = re.compile(r"\bno\s+(?:vulnerabilit\w+|security\s+(?:issues|problems)|secrets?|issues\s+found)\b|\b(?:is|looks?)\s+(?:secure|clean|safe)\b", re.I)
_CLAIMS_TRUE = re.compile(r"\b(?:is|was|are)\s+(?:true|correct|accurate|confirmed|verified)\b|\bconfirmed\b|\bsupported by\b", re.I)

# "no discrepancies", "nothing missing", "without any mismatch" say the opposite of what the bare word says.
_PROBLEM_NEGATED = re.compile(r"\b(?:no|not|nor|without|nothing|zero|free\s+of|any)\s+(?:\w+\s+){0,2}?(?:discrepanc\w+|mismatch\w*|missing)\b", re.I)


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


def _reason(result: Dict[str, Any]) -> str:
    return (result.get("reason") or result.get("message") or result.get("error") or "").strip()[:200]


def _money(x: Any) -> str:
    try:
        return f"{float(x):,.2f}"
    except (TypeError, ValueError):
        return str(x)


def _sentence(text: str) -> str:
    text = " ".join(text.split())
    return text if text.endswith((".", "!", "?")) else text + "."


# ── a tool that did NOT run ──────────────────────────────────────────────────────────────────────────────────

def not_run_findings(reply: str, outputs: Dict[str, Any]) -> List[Finding]:
    low = (reply or "").lower()
    findings: List[Finding] = []
    succeeded = [n for n, r in outputs.items() if isinstance(r, dict) and not did_not_run(r)]
    for name, result in outputs.items():
        if not did_not_run(result):
            continue
        status = result["status"]
        overclaims = bool(_SUCCESS.search(reply or "")) and not succeeded
        if status == "approval_required" and _FALSE_APPROVAL.search(reply or ""):
            overclaims = True
        if any(m in low for m in _ACKNOWLEDGES[status]) and not overclaims:
            continue
        label, why = _label(name), _reason(result)
        if status == "approval_required":
            prompt = (result.get("approval_prompt") or "").strip()
            body = f"{label} has not run. It needs your approval first" + (f" ({prompt.rstrip('.')})." if prompt else ".")
        elif status == "needs_input":
            body = f"{label} did not run. {why}".strip()
        elif status == "blocked":
            body = f"{label} was blocked. {why}".strip()
        elif status == "unavailable":
            body = f"{label} could not run. {why}".strip()
        else:
            body = f"{label} failed. {why}".strip()
        findings.append((CORRECTION if overclaims else NOTE, _sentence(body)))
    return findings


# ── a tool that DID run, contradicted by the reply ───────────────────────────────────────────────────────────
# Only for results where a wrong sentence would mislead the user on something that matters.

def contradiction_findings(reply: str, outputs: Dict[str, Any]) -> List[Finding]:
    text = reply or ""
    out: List[Finding] = []

    r = outputs.get("audit_ledger_verifier")
    if isinstance(r, dict) and r.get("status") == "success" and "balanced" in r:
        check = _PROBLEM_NEGATED.sub(" ", text)
        rows = f" ({r['rows']} rows checked)" if isinstance(r.get("rows"), int) else ""
        if r["balanced"] and _NEGATED_BALANCE.search(check):
            out.append((CORRECTION, _sentence(f"The ledger check found it balanced: debits {_money(r.get('total_debits'))} equal credits {_money(r.get('total_credits'))}{rows}")))
        elif not r["balanced"] and _CLAIMS_BALANCED.search(check) and not _NEGATED_BALANCE.search(check):
            issues = len(r.get("issues") or [])
            out.append((CORRECTION, _sentence(f"The ledger check found it is NOT balanced: debits {_money(r.get('total_debits'))}, credits {_money(r.get('total_credits'))}, "
                                              f"difference {_money(r.get('difference'))}{rows}" + (f", with {issues} row issue(s) flagged" if issues else ""))))

    r = outputs.get("test_runner")
    if isinstance(r, dict) and isinstance(r.get("counts"), dict):
        failed, passed = r["counts"].get("failed", 0) + r["counts"].get("error", 0), r["counts"].get("passed", 0)
        if failed and _CLAIMS_ALL_PASS.search(text):
            out.append((CORRECTION, _sentence(f"Pytest ran and reported {passed} passed and {failed} failed, so the tests did not all pass")))

    r = outputs.get("cyber_vulnerability_scanner")
    if isinstance(r, dict) and r.get("status") in ("success", "degraded"):
        code, deps = len(r.get("code_findings") or []), len(r.get("vulnerable_dependencies") or [])
        if (code or deps) and _CLAIMS_CLEAN.search(text):
            out.append((CORRECTION, _sentence(f"The scan reported {code} code finding(s) and {deps} vulnerable package(s), so the project is not clean")))

    for name in _MEMORY_TOOLS:
        r = outputs.get(name)
        if isinstance(r, dict) and not r.get("memories") and r.get("status") in ("no_memory", "degraded", "success") and _CLAIMS_RECALL.search(text):
            out.append((CORRECTION, "I have no saved memory of that conversation, so I can't recall what was discussed."))
            break

    r = outputs.get("agent_search")
    if isinstance(r, dict) and r.get("status") in ("success", "no_results") and isinstance(r.get("matches"), list):
        from backend.app.agents.registry import global_agent_registry
        real = {m.get("name", "").lower() for m in r["matches"]}
        named = [d.get("name", k).lower() for k, d in global_agent_registry.definitions.items() if k != "maya"
                 and re.search(r"\b" + re.escape(d.get("name", k).lower()) + r"\b", text.lower())]
        invented = [n for n in named if n not in real]
        if invented:
            if r["matches"]:
                listing = "; ".join(f"{m['name']} ({m['role']})" for m in r["matches"])
                out.append((CORRECTION, _sentence(f"The agent search found these agents for that request: {listing}")))
            else:
                out.append((CORRECTION, "The agent search found no agent that clearly matches that request, so I can't name one."))

    r = outputs.get("fact_checker")
    if isinstance(r, dict) and r.get("verdict") in ("insufficient_evidence", "insufficient", "contradicted", "mixed") and _CLAIMS_TRUE.search(text):
        verdict = str(r["verdict"]).replace("_", " ")
        out.append((CORRECTION, _sentence(f"The fact check's verdict was '{verdict}', so the claim is not confirmed")))
    return out


_ACKNOWLEDGES_NO_RESULTS = ("no results", "no sources", "couldn't find", "could not find", "unable to find", "didn't find", "did not find",
                            "found nothing", "nothing came up", "no information", "not find any", "no recent", "no current")

SEARCH_TOOLS = ("web_search", "live_news_aggregator", "social_trend_analyzer", "osint_recon_tool", "emerging_tech_scanner", "deep_search")


def empty_search_findings(reply: str, outputs: Dict[str, Any]) -> List[Finding]:
    """A search that ran and found nothing: an answer that does not say so is unsourced, whatever it sounds like."""
    low = (reply or "").lower()
    empty = [n for n, r in outputs.items() if isinstance(r, dict) and r.get("status") == "no_results" and n in SEARCH_TOOLS]
    if empty and not any(m in low for m in _ACKNOWLEDGES_NO_RESULTS) and len(low) > 40:
        return [(NOTE, f"{_label(empty[0])} found no results, so the answer above is not based on any source and may be out of date.")]
    return []


def honesty_findings(reply: str, tool_outputs: Optional[Dict[str, Any]], agent_has_tools: bool = False) -> List[Finding]:
    outputs = tool_outputs if isinstance(tool_outputs, dict) else {}
    findings = not_run_findings(reply, outputs) + contradiction_findings(reply, outputs) + empty_search_findings(reply, outputs)
    # The agent has tools but none was chosen, and the reply still says an action was performed.
    if agent_has_tools and not outputs and _ACTION_CLAIM.search(reply or ""):
        findings.append((CORRECTION, "No tool was run for this request, so nothing was actually done."))
    return findings


def apply_honesty_notes(reply: str, tool_outputs: Optional[Dict[str, Any]], agent_has_tools: bool = False) -> str:
    """The reply, made consistent with what the tools did.

    No problem: returned unchanged. Only notes: the reply plus a factual line. Any correction: the model's wording is
    dropped and replaced by the tool-grounded statements (plus any notes), because leaving the false sentence in place
    would still show and speak it.
    """
    findings = honesty_findings(reply, tool_outputs, agent_has_tools)
    if not findings:
        return reply
    corrections = [t for kind, t in findings if kind == CORRECTION]
    notes = [t for kind, t in findings if kind == NOTE]
    if corrections:
        logger.warning("Reply guard replaced a reply that contradicted its tools. Original: %r", (reply or "")[:500])
        return " ".join(corrections + notes)
    return reply.rstrip() + "\n\n" + " ".join("Note: " + n for n in notes)


# Backwards-compatible names used by the tests and callers that want the plain lists.
def honesty_notes(reply: str, tool_outputs: Optional[Dict[str, Any]], agent_has_tools: bool = False) -> List[str]:
    return [("Correction: " if kind == CORRECTION else "Note: ") + text for kind, text in honesty_findings(reply, tool_outputs, agent_has_tools)]
