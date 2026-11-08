"""Engineering tools. Everything that runs a process is confined to the workspace, has a time limit, runs without a
shell, and (when it executes project code) needs the user's approval."""
import ast
import asyncio
import json
import os
import re
import shlex
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple

from backend.app.tools.impl._common import (
    ToolBlocked, ToolNeedsInput, ToolUnavailable, find_path_token, http_post_json, resolve_in_workspace,
    resolve_readable, workspace_dir,
)

MAX_OUTPUT = 8000
SHELL_TIMEOUT = 10
TEST_TIMEOUT = 120


def _clip(text: str, limit: int = MAX_OUTPUT) -> str:
    return text if len(text) <= limit else text[:limit] + f"\n… [{len(text) - limit} more characters cut]"


def _minimal_env() -> Dict[str, str]:
    return {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": workspace_dir(), "LANG": "C.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1"}


def _limits():  # pragma: no cover - runs in the child process on Linux only
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (TEST_TIMEOUT, TEST_TIMEOUT))
        resource.setrlimit(resource.RLIMIT_FSIZE, (50_000_000, 50_000_000))
    except Exception:
        pass


def _run(argv: List[str], cwd: str, timeout: int) -> Tuple[int, str, bool]:
    """Run without a shell. Returns (exit_code, combined_output, timed_out)."""
    try:
        proc = subprocess.run(argv, cwd=cwd, env=_minimal_env(), capture_output=True, text=True, timeout=timeout,
                              preexec_fn=_limits if os.name == "posix" else None)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or ""), False
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b"") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        return -1, out.decode("utf-8", "replace") if isinstance(out, bytes) else str(out), True
    except FileNotFoundError:
        return 127, f"{argv[0]}: command not found", False


# ── shell: a small read-only allowlist ───────────────────────────────────────────────────────────────────────

_PATH_COMMANDS = {"ls", "cat", "head", "tail", "wc", "grep", "stat", "file"}
_PLAIN_COMMANDS = {"pwd", "date", "whoami", "uname", "df", "free", "uptime"}
_GIT_SUBCOMMANDS = {"status", "log", "diff", "show", "branch", "rev-parse", "ls-files"}
_FORBIDDEN_CHARS = set(";|&<>`$()\n\\{}")
_FLAG = re.compile(r"^-{1,2}[A-Za-z][\w-]*(=[\w.,:/-]*)?$|^-\d+$")
ALLOWED_SUMMARY = ("ls cat head tail wc grep stat file pwd date whoami uname df free uptime, "
                   "and git status/log/diff/show/branch/rev-parse/ls-files")


def parse_shell_command(query: str) -> List[str]:
    text = query.strip().strip("`").strip()
    text = re.sub(r"^(please\s+)?(run|execute|shell|command|exec)\s*[:\-]?\s+", "", text, flags=re.I).strip().strip("`").strip()
    if text.startswith("$"):
        text = text[1:].strip()
    # "ls in the workspace", "list files in the current folder": the place is already the workspace, drop the filler
    polite = r"\s+(?:for me|please|now)\s*$"
    place = r"\s+(?:in|inside|within|from|of|on)\s+(?:the\s+|my\s+|this\s+)?(?:current\s+)?(?:workspace|work\s*space|folder|directory|dir)\b\s*$"
    for pattern in (polite, place, polite):
        text = re.sub(pattern, "", text, flags=re.I).strip()
    if not text or text.lower() in ("run", "execute", "shell", "command", "exec", "please"):
        raise ToolNeedsInput(f"Give me the exact command to run. Allowed: {ALLOWED_SUMMARY}.")
    if any(c in _FORBIDDEN_CHARS for c in text):
        raise ToolBlocked("Pipes, redirects, substitutions and command chaining are not allowed; run one plain command.")
    try:
        argv = shlex.split(text)
    except ValueError as exc:
        raise ToolBlocked(f"Could not parse the command: {exc}") from exc
    return argv


def validate_shell_argv(argv: List[str]) -> List[str]:
    cmd, args = argv[0], argv[1:]
    if cmd == "git":
        if not args or args[0] not in _GIT_SUBCOMMANDS:
            raise ToolBlocked(f"Only read-only git commands are allowed (status, log, diff, show, branch, rev-parse, ls-files).")
        for a in args[1:]:
            if a.startswith("-"):
                if not _FLAG.match(a) or any(x in a for x in ("output", "exec", "upload", "ext-diff", "textconv")):
                    raise ToolBlocked(f"The git option '{a}' is not allowed.")
            else:
                resolve_in_workspace(a)
        return ["git", "--no-pager", "-c", "core.pager=cat", *args]
    if cmd in _PLAIN_COMMANDS:
        for a in args:
            if not _FLAG.match(a):
                raise ToolBlocked(f"'{cmd}' only accepts simple options, not '{a}'.")
        return argv
    if cmd in _PATH_COMMANDS:
        out = [cmd]
        pattern_pending = cmd == "grep"        # grep's first plain argument is the pattern, not a path
        for a in args:
            if a.startswith("-"):
                if not _FLAG.match(a):
                    raise ToolBlocked(f"The option '{a}' is not allowed.")
                out.append(a)
            elif pattern_pending:
                out.append(a)
                pattern_pending = False
            else:
                out.append(os.path.relpath(resolve_in_workspace(a), workspace_dir()))
        if cmd == "grep" and pattern_pending:
            raise ToolNeedsInput("grep needs a pattern and a file inside the workspace.")
        return out
    raise ToolBlocked(f"'{cmd}' is not an allowed command. Allowed: {ALLOWED_SUMMARY}.")


async def system_shell(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    argv = validate_shell_argv(parse_shell_command(query))
    code, output, timed_out = await asyncio.to_thread(_run, argv, workspace_dir(), SHELL_TIMEOUT)
    return {"status": "success" if code == 0 else "error", "tool": tool_name, "command": " ".join(argv),
            "exit_code": code, "timed_out": timed_out, "output": _clip(output),
            "note": "Read-only commands only, run without a shell inside the workspace."}


# ── tests and pipelines (execute project code: approval required) ────────────────────────────────────────────

def _project_dir(query: str) -> str:
    token = find_path_token(query)
    path = token if token and os.path.isdir(token) else (os.path.dirname(token) if token else workspace_dir())
    return resolve_readable(path)


_SUMMARY = re.compile(r"(\d+)\s+(passed|failed|errors?|skipped|xfailed|xpassed|warnings?|deselected)")


def parse_pytest_summary(output: str) -> Dict[str, int]:
    """Counts from pytest's own summary line ('1 failed, 1 passed in 0.03s'), wherever it sits in the output."""
    for line in reversed([ln for ln in output.splitlines() if ln.strip()]):
        if re.search(r"\bin\s+\d+(?:\.\d+)?s\b", line) and _SUMMARY.search(line):
            counts: Dict[str, int] = {}
            for n, word in _SUMMARY.findall(line):
                counts["error" if word.startswith("error") else word] = int(n)
            return counts
    return {}


async def test_runner(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    folder = _project_dir(query)
    code, output, timed_out = await asyncio.to_thread(
        _run, [sys.executable, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider", "--maxfail=50"], folder, TEST_TIMEOUT)
    counts = parse_pytest_summary(output)
    outcome = {0: "passed", 1: "tests_failed", 2: "interrupted", 3: "internal_error", 4: "usage_error", 5: "no_tests_collected"}.get(code, "error")
    if timed_out:
        outcome = "timed_out"
    return {"status": "success" if code == 0 else "error", "tool": tool_name, "directory": os.path.relpath(folder, workspace_dir()) or ".",
            "outcome": outcome, "exit_code": code, "counts": counts, "timed_out": timed_out, "output": _clip(output, 6000),
            "note": "Real pytest run. Counts come from pytest's own summary line."}


_PIPELINE_RUNNERS = [("python", "-m", "pytest"), ("python", "-m", "compileall"), ("python", "-m", "unittest"), ("python", "-m", "py_compile")]
PIPELINE_EXAMPLE = '{"steps": [{"name": "compile", "command": "python -m compileall -q ."}, {"name": "tests", "command": "python -m pytest -q"}]}'


async def pipeline_executor(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    folder = _project_dir(query)
    spec_path = os.path.join(folder, "veltrix.pipeline.json")
    if not os.path.isfile(spec_path):
        raise ToolNeedsInput(f"No veltrix.pipeline.json in that folder. Create one like {PIPELINE_EXAMPLE}")
    try:
        steps = json.load(open(spec_path, encoding="utf-8"))["steps"]
        assert isinstance(steps, list) and 0 < len(steps) <= 10
    except Exception as exc:  # noqa: BLE001
        raise ToolNeedsInput(f"veltrix.pipeline.json is not valid ({exc}). Expected like {PIPELINE_EXAMPLE}") from exc
    results: List[Dict[str, Any]] = []
    for step in steps:
        argv = shlex.split(str(step.get("command", "")))
        if tuple(argv[:3]) not in _PIPELINE_RUNNERS:
            raise ToolBlocked(f"Step '{step.get('name')}' uses a command that pipelines may not run. Allowed: python -m pytest|compileall|unittest|py_compile.")
        argv[0] = sys.executable
        code, output, timed_out = await asyncio.to_thread(_run, argv, folder, TEST_TIMEOUT)
        results.append({"name": str(step.get("name", argv[-1])), "exit_code": code, "timed_out": timed_out, "output": _clip(output, 1500)})
        if code != 0:
            break
    ok = len(results) == len(steps) and all(r["exit_code"] == 0 for r in results)
    return {"status": "success" if ok else "error", "tool": tool_name, "steps_defined": len(steps), "steps_run": len(results),
            "passed": ok, "results": results}


# ── static code review ───────────────────────────────────────────────────────────────────────────────────────

MAX_FILES, MAX_BYTES = 40, 200_000
_BRANCHES = (ast.If, ast.For, ast.While, ast.AsyncFor, ast.ExceptHandler, ast.With, ast.AsyncWith, ast.IfExp, ast.comprehension)


def _complexity(fn: ast.AST) -> int:
    score = 1
    for node in ast.walk(fn):
        if isinstance(node, _BRANCHES):
            score += 1
        elif isinstance(node, ast.BoolOp):
            score += len(node.values) - 1
    return score


def _depth(node: ast.AST, level: int = 0) -> int:
    deeper = [_depth(c, level + 1) for c in ast.iter_child_nodes(node) if isinstance(c, (ast.If, ast.For, ast.While, ast.Try, ast.With, ast.AsyncFor, ast.AsyncWith))]
    return max([level] + deeper)


def review_python(source: str, name: str) -> Dict[str, Any]:
    findings: List[Dict[str, Any]] = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return {"file": name, "syntax_error": f"line {exc.lineno}: {exc.msg}", "findings": [], "functions": 0, "lines": source.count("\n") + 1}

    def add(line: int, severity: str, rule: str, message: str) -> None:
        findings.append({"file": name, "line": line, "severity": severity, "rule": rule, "message": message})

    imported: Dict[str, int] = {}
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.value.id for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
    exported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets) and isinstance(node.value, (ast.List, ast.Tuple)):
            exported |= {e.value for e in node.value.elts if isinstance(e, ast.Constant)}
    functions = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                imported[(a.asname or a.name).split(".")[0]] = node.lineno
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                if a.name == "*":
                    add(node.lineno, "warning", "star-import", f"'from {node.module} import *' hides where names come from.")
                else:
                    imported[a.asname or a.name] = node.lineno
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions += 1
            length = (node.end_lineno or node.lineno) - node.lineno + 1
            cc, depth = _complexity(node), _depth(node)
            if cc > 10:
                add(node.lineno, "warning" if cc <= 20 else "error", "complexity", f"'{node.name}' has cyclomatic complexity {cc} (over 10); consider splitting it.")
            if length > 60:
                add(node.lineno, "info", "long-function", f"'{node.name}' is {length} lines long.")
            if depth > 4:
                add(node.lineno, "info", "deep-nesting", f"'{node.name}' nests control flow {depth} levels deep.")
            if not node.name.startswith("_") and not ast.get_docstring(node):
                add(node.lineno, "info", "missing-docstring", f"Public function '{node.name}' has no docstring.")
            for d in node.args.defaults + [d for d in node.args.kw_defaults if d is not None]:
                if isinstance(d, (ast.List, ast.Dict, ast.Set)):
                    add(d.lineno, "error", "mutable-default", f"'{node.name}' uses a mutable default argument; it is shared between calls.")
        elif isinstance(node, ast.ExceptHandler):
            if node.type is None:
                add(node.lineno, "warning", "bare-except", "A bare 'except:' also catches KeyboardInterrupt and SystemExit.")
            elif len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                add(node.lineno, "warning", "swallowed-exception", "The exception is caught and silently ignored.")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):
            add(node.lineno, "error", "dynamic-execution", f"'{node.func.id}()' executes arbitrary code.")
        elif isinstance(node, ast.Compare) and any(isinstance(op, (ast.Is, ast.IsNot)) for op in node.ops) and any(isinstance(c, ast.Constant) and isinstance(c.value, (int, str)) and not isinstance(c.value, bool) for c in node.comparators):
            add(node.lineno, "warning", "is-literal", "'is' compared with a literal; use '=='.")
    for imp, line in imported.items():
        if imp not in used and imp not in exported and not name.endswith("__init__.py"):
            add(line, "info", "unused-import", f"'{imp}' is imported but never used.")
    todo = sum(1 for ln in source.splitlines() if re.search(r"#\s*(TODO|FIXME|XXX)", ln))
    long_lines = sum(1 for ln in source.splitlines() if len(ln) > 120)
    if long_lines:
        add(1, "info", "long-lines", f"{long_lines} line(s) are longer than 120 characters.")
    return {"file": name, "functions": functions, "lines": source.count("\n") + 1, "todo_markers": todo, "findings": findings}


def _python_files(target: str) -> List[str]:
    if os.path.isfile(target):
        return [target]
    out: List[str] = []
    for root, dirs, files in os.walk(target):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build")]
        out += [os.path.join(root, f) for f in sorted(files) if f.endswith(".py")]
        if len(out) >= MAX_FILES:
            break
    return out[:MAX_FILES]


_CODE_FENCE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.S)


async def code_review_tool(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    fence = _CODE_FENCE.search(query)
    reports: List[Dict[str, Any]] = []
    if fence:
        reports.append(review_python(fence.group(1), "<pasted code>"))
        scope = "pasted code"
    else:
        token = find_path_token(query)
        if not token:
            raise ToolNeedsInput("Paste Python code in a ``` block, or name a file or folder inside the workspace to review.")
        files = _python_files(token)
        if not files:
            raise ToolNeedsInput("No Python files found there. This reviewer reads .py files.")
        for f in files:
            if os.path.getsize(f) > MAX_BYTES:
                reports.append({"file": os.path.relpath(f, workspace_dir()), "skipped": "file larger than 200 KB", "findings": []})
                continue
            reports.append(review_python(open(f, encoding="utf-8", errors="replace").read(), os.path.relpath(f, workspace_dir())))
        scope = f"{len(files)} Python file(s)"
    findings = [f for r in reports for f in r["findings"]]
    order = {"error": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: (order[f["severity"]], f["file"], f["line"]))
    by_sev = {s: sum(1 for f in findings if f["severity"] == s) for s in order}
    return {"status": "success", "tool": tool_name, "scope": scope, "files_reviewed": len(reports),
            "syntax_errors": [{"file": r["file"], "error": r["syntax_error"]} for r in reports if r.get("syntax_error")],
            "totals": by_sev, "findings": findings[:60], "findings_omitted": max(0, len(findings) - 60),
            "method": "Static analysis with Python's ast module (no code is executed). It does not find logic bugs or run tests."}


# ── vulnerability scan ───────────────────────────────────────────────────────────────────────────────────────

_SECRETS = [
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("hardcoded-password", re.compile(r"""(?i)\b(?:password|passwd|secret|api[_-]?key|token)\s*=\s*['"][^'"\s]{8,}['"]""")),
]
_CODE_RISKS = [
    ("shell-true", re.compile(r"subprocess\.\w+\([^)]*shell\s*=\s*True"), "high", "subprocess with shell=True allows command injection."),
    ("eval-exec", re.compile(r"\b(?:eval|exec)\s*\("), "high", "eval/exec runs arbitrary code."),
    ("pickle-load", re.compile(r"\bpickle\.loads?\s*\("), "high", "pickle can execute code when loading untrusted data."),
    ("yaml-unsafe-load", re.compile(r"\byaml\.load\s*\((?![^)]*Safe)"), "high", "yaml.load without SafeLoader can construct arbitrary objects."),
    ("tls-verify-off", re.compile(r"verify\s*=\s*False"), "medium", "TLS certificate verification is disabled."),
    ("weak-hash", re.compile(r"hashlib\.(?:md5|sha1)\s*\("), "low", "MD5/SHA-1 are unsuitable for security purposes."),
    ("debug-on", re.compile(r"(?i)\bDEBUG\s*=\s*True\b"), "low", "Debug mode enabled."),
    ("sql-string-format", re.compile(r"""(?i)execute\s*\(\s*f?['"].*(?:%s|\{|\+).*(?:select|insert|update|delete)"""), "medium", "SQL built by string formatting may allow injection."),
]
_PIN = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*==\s*([A-Za-z0-9_.\-+!]+)\s*(?:;.*)?$")


def scan_text(source: str, name: str) -> List[Dict[str, Any]]:
    """Pattern findings for one file. Secret values are never echoed, only their type and location."""
    findings = []
    for i, line in enumerate(source.splitlines(), 1):
        for rule, rx in _SECRETS:
            if rx.search(line):
                findings.append({"file": name, "line": i, "severity": "high", "rule": rule, "message": "Looks like a committed secret (value not shown)."})
        for rule, rx, sev, msg in _CODE_RISKS:
            if rx.search(line):
                findings.append({"file": name, "line": i, "severity": sev, "rule": rule, "message": msg})
    return findings


def parse_pins(text: str) -> List[Tuple[str, str]]:
    return [(m.group(1), m.group(2)) for ln in text.splitlines() if (m := _PIN.match(ln.split("#")[0]))]


async def _osv_lookup(pins: List[Tuple[str, str]]) -> Dict[str, List[str]]:
    payload = {"queries": [{"package": {"name": n, "ecosystem": "PyPI"}, "version": v} for n, v in pins]}
    try:
        data = await http_post_json("https://api.osv.dev/v1/querybatch", payload)
    except Exception as exc:  # noqa: BLE001
        raise ToolUnavailable(f"The OSV vulnerability database could not be reached: {exc}") from exc
    out: Dict[str, List[str]] = {}
    for (name, version), res in zip(pins, data.get("results", [])):
        ids = [v["id"] for v in res.get("vulns", [])]
        if ids:
            out[f"{name}=={version}"] = ids
    return out


async def cyber_vulnerability_scanner(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    token = find_path_token(query)
    target = token or workspace_dir()
    files: List[str] = []
    if os.path.isfile(target):
        files = [target]
    else:
        for root, dirs, names in os.walk(target):
            dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build")]
            files += [os.path.join(root, n) for n in sorted(names) if n.endswith((".py", ".js", ".ts", ".env", ".yml", ".yaml", ".json", ".txt", ".cfg", ".ini", ".toml"))]
            if len(files) >= 300:
                break
    if not files:
        raise ToolNeedsInput("There is nothing to scan yet. Put the project in the workspace folder, or name a file or folder inside it.")
    findings: List[Dict[str, Any]] = []
    pins: List[Tuple[str, str]] = []
    unpinned = 0
    for f in files[:300]:
        if os.path.getsize(f) > MAX_BYTES:
            continue
        rel = os.path.relpath(f, workspace_dir())
        text = open(f, encoding="utf-8", errors="replace").read()
        findings += scan_text(text, rel)
        if os.path.basename(f).startswith("requirements") and f.endswith(".txt"):
            found = parse_pins(text)
            pins += found
            unpinned += sum(1 for ln in text.splitlines() if ln.strip() and not ln.strip().startswith(("#", "-")) and not _PIN.match(ln.split("#")[0]))
    vulnerable: Dict[str, List[str]] = {}
    dependency_note = "No requirements files with pinned versions were found, so dependencies were not checked."
    status = "success"
    if pins:
        try:
            vulnerable = await _osv_lookup(sorted(set(pins))[:500])
            dependency_note = f"{len(set(pins))} pinned package(s) checked against OSV.dev; {unpinned} unpinned requirement(s) could not be checked."
        except ToolUnavailable as exc:
            dependency_note, status = str(exc), "degraded"
    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: (order[f["severity"]], f["file"], f["line"]))
    return {"status": status, "tool": tool_name, "files_scanned": min(len(files), 300),
            "code_findings": findings[:60], "code_findings_omitted": max(0, len(findings) - 60),
            "vulnerable_dependencies": [{"package": p, "advisories": ids, "links": [f"https://osv.dev/vulnerability/{i}" for i in ids[:5]]} for p, ids in vulnerable.items()],
            "dependency_check": dependency_note,
            "coverage": "Pattern checks for secrets and risky calls, plus known-vulnerability lookup for pinned Python packages. "
                        "Finding nothing does NOT prove the code is secure."}


# ── API routes ───────────────────────────────────────────────────────────────────────────────────────────────

def _websocket_paths(routes, prefix: str = "") -> List[str]:
    """WebSocket routes are not in the OpenAPI schema, so walk the router tree defensively."""
    found: List[str] = []
    for r in routes:
        path = getattr(r, "path", None)
        if path is not None and r.__class__.__name__ == "APIWebSocketRoute":
            found.append(prefix + path)
        inner = getattr(r, "original_router", None)
        if inner is not None:
            found += _websocket_paths(inner.routes, prefix + (getattr(getattr(r, "include_context", None), "prefix", "") or ""))
    return found


async def api_mesh_inspector(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    from backend.app.config import settings
    from backend.app.main import app
    schema = await asyncio.to_thread(app.openapi)
    routes = [{"path": path, "methods": sorted(m.upper() for m in ops if m in ("get", "post", "put", "patch", "delete")),
               "name": next((o.get("summary", "") for o in ops.values() if isinstance(o, dict)), "")}
              for path, ops in sorted(schema.get("paths", {}).items())]
    try:
        sockets = sorted(set(_websocket_paths(app.routes)))
    except Exception:  # noqa: BLE001  (best effort: the HTTP list above is authoritative)
        sockets = []
    groups: Dict[str, int] = {}
    for r in routes:
        parts = r["path"].strip("/").split("/")
        key = "/".join(parts[:2]) if len(parts) > 1 else parts[0]
        groups[key] = groups.get(key, 0) + 1
    term = query.strip().lower()
    shown = [r for r in routes if term in r["path"].lower()] if (len(term) > 2 and " " not in term) else routes
    return {"status": "success", "tool": tool_name, "api_prefix": settings.API_PREFIX, "auth_mode": settings.AUTH_MODE,
            "http_routes": len(routes), "websocket_routes": sockets, "groups": dict(sorted(groups.items())),
            "routes": shown[:150], "routes_omitted": max(0, len(shown) - 150)}
