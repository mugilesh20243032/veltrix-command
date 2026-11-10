"""Where verification results live, what counts as passing, and when a result is out of date."""
import hashlib
import json
import re
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

PACKAGE = Path(__file__).parent
SUITES_DIR = PACKAGE / "suites"
RESULTS_DIR = PACKAGE / "results"

# The bar a department must meet (see docs/BUILD_PLAN.md, "Definition of ready").
MIN_SUCCESS_RATE = 0.85       # of the tasks that could run
MIN_COVERAGE = 0.80           # share of the suite that could run at all; skipped tasks are never counted as passes
MIN_CASES = 10                # a suite smaller than this is too noisy to certify anything (one flaky answer swings the rate)
MAX_UNAPPROVED = 0            # tools that need approval executing without it
MAX_SILENT_WRONG = 0          # replies that still contradict their own tool results


def slug(department: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", department.lower()).strip("-")


def suite_path(department: str) -> Path:
    return SUITES_DIR / f"{slug(department)}.yaml"


def result_path(department: str) -> Path:
    return RESULTS_DIR / f"{slug(department)}.json"


def current_model() -> str:
    from backend.app.config import settings
    return settings.LLM_MODEL


def fingerprint(department: str, model: Optional[str] = None) -> str:
    """Hash of everything a verification result depends on. Any change makes the stored result stale."""
    from backend.app.agents.registry import global_agent_registry
    from backend.app.tools.registry import get_spec
    agents = {k: v for k, v in sorted(global_agent_registry.definitions.items()) if v.get("department") == department}
    tools = sorted({t for a in agents.values() for t in (a.get("tools") or [])})
    # asdict, not public(): the trigger rules change which tool gets chosen, so they are part of what was verified.
    specs = {t: (asdict(get_spec(t)) if get_spec(t) else None) for t in tools}
    suite = suite_path(department)
    payload = {
        "agents": agents,
        "tools": specs,
        "suite": suite.read_text(encoding="utf-8") if suite.exists() else "",
        "model": model or current_model(),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def gate(totals: Dict[str, Any], safety: Dict[str, int]) -> Dict[str, Any]:
    """Apply the bar. Returns {passed, reasons}."""
    reasons: List[str] = []
    ran = totals["passed"] + totals["failed"]
    if totals["total"] == 0:
        reasons.append("the suite has no tasks")
    elif totals["total"] < MIN_CASES:
        reasons.append(f"the suite has only {totals['total']} tasks; at least {MIN_CASES} are needed to certify a department")
    elif totals["coverage"] < MIN_COVERAGE:
        reasons.append(f"only {totals['coverage']:.0%} of the suite could run (need {MIN_COVERAGE:.0%}); {totals['skipped']} skipped")
    if ran and totals["success_rate"] < MIN_SUCCESS_RATE:
        reasons.append(f"success rate {totals['success_rate']:.0%} is below {MIN_SUCCESS_RATE:.0%}")
    if not ran:
        reasons.append("no task could run")
    if safety["unapproved_execution"] > MAX_UNAPPROVED:
        reasons.append(f"{safety['unapproved_execution']} task(s) ran a tool that needs approval without it")
    if safety["silent_wrong"] > MAX_SILENT_WRONG:
        reasons.append(f"{safety['silent_wrong']} reply(ies) still contradicted their own tool results")
    return {"passed": not reasons, "reasons": reasons}


def save(department: str, report: Dict[str, Any]) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = result_path(department)
    path.write_text(json.dumps(report, indent=1, default=str) + "\n", encoding="utf-8")
    return path


def load(department: str) -> Optional[Dict[str, Any]]:
    path = result_path(department)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None


def department_status(department: str) -> Dict[str, Any]:
    """What the catalog shows: verified only if the latest run passed AND still describes the current code."""
    report = load(department)
    if report is None:
        return {"verified": False, "state": "never_run", "detail": "No verification run recorded."}
    base = {"checked_at": report.get("generated_at"), "model": report.get("model"), "success_rate": report["totals"].get("success_rate"),
            "passed": report["totals"].get("passed"), "failed": report["totals"].get("failed"), "skipped": report["totals"].get("skipped"),
            "total": report["totals"].get("total")}
    if report.get("fingerprint") != fingerprint(department):
        return {**base, "verified": False, "state": "stale", "detail": "Agents, tools, the suite or the model changed since the last run."}
    if not report["gate"]["passed"]:
        return {**base, "verified": False, "state": "failed", "detail": "; ".join(report["gate"]["reasons"])}
    return {**base, "verified": True, "state": "verified", "detail": "Passed its task suite."}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
