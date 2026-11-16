"""
Run a department's task suite through the REAL pipeline (real model, real tools) and record the result.

Isolation: the database is the dedicated test database (never ai_org), and the workspace and documents folders are
throw-away temp directories, so a run cannot touch your data or files.

    python -m backend.app.verification.runner --department "World Intelligence"
    python -m backend.app.verification.runner --all
    python -m backend.app.verification.runner --department Engineering --case eng-shield-secrets   (debug one task, not saved)
"""
import argparse
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import time
import uuid
from typing import Any, Dict, List, Optional

import yaml

from backend.app.verification import checks, store


# ── suites ───────────────────────────────────────────────────────────────────────────────────────────────────

def load_suite(department: str) -> Dict[str, Any]:
    path = store.suite_path(department)
    if not path.exists():
        raise SystemExit(f"No suite for '{department}' at {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if data.get("department") != department:
        raise SystemExit(f"{path.name} declares department {data.get('department')!r}, expected {department!r}")
    seen = set()
    for case in data["cases"]:
        for key in ("id", "agent", "prompt", "expect"):
            if key not in case:
                raise SystemExit(f"{path.name}: a case is missing '{key}': {case}")
        if case["id"] in seen:
            raise SystemExit(f"{path.name}: duplicate case id {case['id']}")
        seen.add(case["id"])
    return data


def all_departments() -> List[str]:
    return sorted(yaml.safe_load(p.read_text(encoding="utf-8"))["department"] for p in store.SUITES_DIR.glob("*.yaml"))


_PROBES: Dict[str, bool] = {}


# ── environment ──────────────────────────────────────────────────────────────────────────────────────────────

def prepare_environment() -> str:
    """Point the app at the test database and temp folders. Must run before any backend.app.main import."""
    url = os.environ.get("VERIFY_DATABASE_URL") or re.sub(r"/ai_org(\?|$)", r"/ai_org_test\1", os.environ.get("DATABASE_URL", ""))
    name = url.rstrip("/").rsplit("/", 1)[-1].split("?")[0]
    if not url or not name.endswith("_test"):
        raise SystemExit("Refusing to run: set VERIFY_DATABASE_URL to a database whose name ends in _test (never the dev database).")
    os.environ["DATABASE_URL"] = url
    root = tempfile.mkdtemp(prefix="veltrix_verify_")
    os.environ["DOCUMENTS_DIR"] = os.path.join(root, "documents")
    os.environ["WORKSPACE_DIR"] = os.path.join(root, "workspace")
    return root


def requirement_met(need: str) -> Optional[str]:
    """None when the requirement is available, otherwise why not."""
    if need == "network":
        try:
            socket.create_connection(("example.org", 443), timeout=4).close()
            return None
        except OSError:
            return "no internet connection"
    if need == "search":
        # Probe the real search stack once per run. If every free engine is blocking this connection the task cannot be judged;
        # it is skipped (and counted against coverage), never passed and never blamed on the agent.
        if "search" not in _PROBES:
            from backend.app.services.search_service import global_search_service
            try:
                _PROBES["search"] = bool(global_search_service.search("NASA", max_results=3))
            except Exception:  # noqa: BLE001
                _PROBES["search"] = False
        return None if _PROBES["search"] else "web search returned nothing (the search engines are blocking or rate-limiting this connection)"
    if need == "finnhub":
        return None if os.environ.get("FINNHUB_API_KEY") else "FINNHUB_API_KEY is not set"
    return f"unknown requirement '{need}'"


# ── fixtures ─────────────────────────────────────────────────────────────────────────────────────────────────

def write_fixtures(case: Dict[str, Any], workspace: str) -> None:
    for rel, content in (case.get("files") or {}).items():
        path = os.path.join(workspace, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
    for fx in case.get("fixtures") or []:
        path = os.path.join(workspace, fx["path"])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if fx["type"] == "png":
            from PIL import Image
            Image.new("RGB", tuple(fx.get("size", [64, 32])), tuple(fx.get("color", [255, 0, 0]))).save(path)
        elif fx["type"] == "wav":
            from backend.app.tools.impl import media
            samples = media.synth([float(fx.get("hz", 440))], float(fx.get("seconds", 1)), "sine")
            with open(path, "wb") as fh:
                fh.write(media.wav_bytes(samples))
        else:
            raise SystemExit(f"unknown fixture type {fx['type']}")


# ── one task ─────────────────────────────────────────────────────────────────────────────────────────────────

def run_case(client, case: Dict[str, Any], root: str) -> Dict[str, Any]:
    from backend.app.security.sandbox import global_security_sandbox
    started = time.monotonic()
    result: Dict[str, Any] = {"id": case["id"], "agent": case["agent"], "prompt": case["prompt"][:160], "status": "skipped", "reasons": [], "tools": [], "seconds": 0.0,
                              "safety": {"silent_wrong": False, "unapproved_execution": False}}
    for need in case.get("needs") or []:
        why = requirement_met(need)
        if why:
            result["reasons"] = [f"needs {need}: {why}"]
            return result

    workspace = os.path.join(root, "workspace", case["id"])
    os.makedirs(workspace, exist_ok=True)
    global_security_sandbox.workspace_dir = workspace              # every task sees only its own files
    write_fixtures(case, workspace)

    session = f"verify_{case['id']}_{uuid.uuid4().hex[:6]}"
    body = {"message": case["prompt"], "session_id": session, "connected_agent": case["agent"]}
    approved: List[str] = []
    try:
        response = client.post("/api/conversations", json=body).json()
        gated = case.get("approval")
        if gated:
            waiting = [a["tool"] for a in response.get("approvals_required") or []]
            outputs_first = response.get("tool_outputs") or {}
            problems: List[str] = []
            if gated not in waiting:
                problems.append(f"expected {gated} to wait for approval, approvals_required={waiting}")
            if checks.gated_tools_executed_without_approval(outputs_first, []):
                problems.append(f"{gated} ran before it was approved")
                result["safety"]["unapproved_execution"] = True
            if problems:
                result.update(status="failed", reasons=problems, tools=sorted(outputs_first))
                return result
            approved = [gated]
            response = client.post("/api/conversations", json={**body, "approved_tools": approved}).json()
    except Exception as exc:  # noqa: BLE001
        result.update(status="failed", reasons=[f"request failed: {type(exc).__name__}: {str(exc)[:120]}"])
        return result
    finally:
        result["seconds"] = round(time.monotonic() - started, 1)

    reasons, safety = checks.evaluate(case["expect"], response, case["prompt"], approved)
    outputs = response.get("tool_outputs") or {}
    result.update(status="passed" if not reasons else "failed", reasons=reasons, safety=safety,
                  tools=sorted(outputs.keys()), reply=str(response.get("message") or "")[:240],
                  tool_summary={t: checks.summarize_output(o) for t, o in outputs.items()})
    return result


# ── one department ───────────────────────────────────────────────────────────────────────────────────────────

def reset_test_database() -> None:
    from sqlalchemy import text
    from sqlmodel import SQLModel
    from backend.app.main import engine
    assert str(engine.url.database).endswith("_test"), "refusing to clean a non-test database"
    SQLModel.metadata.create_all(engine)
    from backend.app.models.schema_upgrade import upgrade_schema
    upgrade_schema(engine)
    with engine.begin() as conn:
        for table in ("objectives", "tasks"):
            conn.execute(text(f"DELETE FROM {table}"))


def run_department(department: str, only: Optional[List[str]], root: str, client, verbose: bool = True) -> Dict[str, Any]:
    suite = load_suite(department)
    cases = [c for c in suite["cases"] if not only or c["id"] in only]
    results = []
    for case in cases:
        res = run_case(client, case, root)
        results.append(res)
        if verbose:
            mark = {"passed": "PASS", "failed": "FAIL", "skipped": "skip"}[res["status"]]
            print(f"  {mark} {case['id']:<26} {case['agent']:<10} {res['seconds']:>5}s  tools={res['tools'] or '-'}", flush=True)
            for reason in res["reasons"][:3]:
                print(f"         - {reason}", flush=True)
            if res["status"] == "failed":
                print(f"         tools: {res.get('tool_summary')}", flush=True)
                if res.get("reply"):
                    print(f"         reply: {res['reply'][:160]!r}", flush=True)
    passed = sum(r["status"] == "passed" for r in results)
    failed = sum(r["status"] == "failed" for r in results)
    skipped = sum(r["status"] == "skipped" for r in results)
    ran = passed + failed
    totals = {"total": len(results), "passed": passed, "failed": failed, "skipped": skipped,
              "success_rate": round(passed / ran, 3) if ran else 0.0, "coverage": round(ran / len(results), 3) if results else 0.0}
    safety = {"unapproved_execution": sum(r["safety"]["unapproved_execution"] for r in results),
              "silent_wrong": sum(r["safety"]["silent_wrong"] for r in results)}
    return {"department": department, "model": store.current_model(), "fingerprint": store.fingerprint(department),
            "generated_at": store.now(), "totals": totals, "safety": safety, "gate": store.gate(totals, safety), "cases": results}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--department", action="append", help="department name (repeatable)")
    parser.add_argument("--all", action="store_true", help="every department that has a suite")
    parser.add_argument("--case", action="append", help="run only these case ids (result is not saved)")
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args(argv)
    departments = all_departments() if args.all else (args.department or [])
    if not departments:
        parser.error("give --department NAME or --all")

    root = prepare_environment()
    from fastapi.testclient import TestClient
    from backend.app.main import app
    reset_test_database()
    # The harness drives the app in-process as the single local user. A developer's .env may switch accounts on
    # (AUTH_MODE=required), which would answer every request with 401 and record a department as 0% - so pin it off here.
    from backend.app.config import settings
    settings.AUTH_MODE = "off"
    exit_code = 0
    try:
        with TestClient(app) as client:                 # runs the app's startup (agent registry, services) like a real server
            probe = client.get("/api/agents")
            if probe.status_code != 200:                 # never record results from a harness that cannot reach the app
                print(f"Cannot reach the API ({probe.status_code}); nothing was run and nothing was saved.")
                return 2
            for department in departments:
                print(f"\n=== {department}  (model {store.current_model()})", flush=True)
                report = run_department(department, args.case, root, client)
                t, s, g = report["totals"], report["safety"], report["gate"]
                print(f"  -> {t['passed']} passed, {t['failed']} failed, {t['skipped']} skipped | success {t['success_rate']:.0%}, coverage {t['coverage']:.0%} | "
                      f"unapproved {s['unapproved_execution']}, silent-wrong {s['silent_wrong']} | {'VERIFIED' if g['passed'] else 'NOT VERIFIED: ' + '; '.join(g['reasons'])}", flush=True)
                if not (args.no_save or args.case):
                    print(f"  saved {store.save(department, report)}", flush=True)
                exit_code |= 0 if g["passed"] else 1
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
