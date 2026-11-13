"""Shared pieces for the tool implementations: model calls that cannot silently fake, strict path and URL guards."""
import asyncio
import contextvars
import ipaddress
import json
import os
import re
import socket
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse


class ToolUnavailable(Exception):
    """A real tool could not do its job right now (model offline, service unreachable). Reported as 'unavailable'."""


class ToolNeedsInput(Exception):
    """The user has not given the tool what it needs. Reported as 'needs_input' with what to provide."""


class ToolBlocked(Exception):
    """The request was refused by a safety rule. Reported as 'blocked'."""


# The tool call currently executing in this task, so a tool can report progress without knowing its own id.
_current_call: contextvars.ContextVar[Optional[Dict[str, str]]] = contextvars.ContextVar("veltrix_tool_call", default=None)


def report_progress(message: str, step: Optional[int] = None, total: Optional[int] = None) -> None:
    """Tell the UI what the tool is doing right now. No-op outside a run."""
    call = _current_call.get()
    if call:
        from backend.app.events import run_events
        run_events.emit("tool.progress", call_id=call["call_id"], tool=call["tool"], message=message, step=step, total=total)


# ── the language model ───────────────────────────────────────────────────────────────────────────────────────

def get_llm():
    from backend.app.services.llm_provider import global_llm_provider
    return global_llm_provider


TOOL_MODEL_TIMEOUT = 60.0     # seconds. A tool drafting a document or weighing evidence needs longer than a chat reply's 15 s.


async def ask_model(prompt: str, system: str = "", temperature: float = 0.2, max_tokens: int = 1100,
                    timeout: float = TOOL_MODEL_TIMEOUT) -> str:
    """One model call. If the provider served its canned fallback (model down), that is NOT an answer: raise."""
    llm = get_llm()
    before = getattr(llm, "fallback_count", 0)
    text = await llm.generate(prompt, system, temperature, max_tokens, timeout=timeout)
    if getattr(llm, "fallback_count", 0) != before:
        raise ToolUnavailable("The language model is not responding, so this analysis cannot be produced right now.")
    text = (text or "").strip()
    if not text:
        raise ToolUnavailable("The language model returned nothing.")
    return text


def _first_json_object(text: str, wrap_list_as: Optional[str] = None) -> Optional[dict]:
    """The first JSON object in the text. With ``wrap_list_as``, a bare JSON array is accepted too and returned as
    {wrap_list_as: array} (small models often answer ``[]`` or ``[{...}]`` instead of ``{"key": [...]}``)."""
    decoder = json.JSONDecoder()
    for pos, ch in enumerate(text):
        if ch not in "{[":
            continue
        try:
            value, _ = decoder.raw_decode(text[pos:])
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
        if isinstance(value, list) and wrap_list_as:
            return {wrap_list_as: value}
    return None


async def ask_json(prompt: str, system: str = "", attempts: int = 2, wrap_list_as: Optional[str] = None, **kw) -> dict:
    """Ask for a JSON object; retry once with a reminder. Malformed output is a failure, not a guess."""
    last = ""
    for attempt in range(attempts):
        reminder = "" if attempt == 0 else "\n\nYour previous reply was not valid JSON. Reply with ONLY one JSON object."
        last = await ask_model(prompt + reminder, system, **kw)
        data = _first_json_object(last, wrap_list_as)
        if data is not None:
            return data
    raise ToolUnavailable("The language model did not return a usable structured answer.")


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def quote_is_grounded(quote: str, source: str) -> bool:
    """True when the model's quoted evidence really appears in the text it was given."""
    q = normalize(quote).strip(" .\"'")
    return len(q) >= 6 and q in normalize(source)


# ── files ────────────────────────────────────────────────────────────────────────────────────────────────────

def _acting_user(user_id: Optional[str] = None) -> str:
    """The user whose files are meant: the one named, else the owner of the run in progress, else the local owner."""
    if user_id:
        return user_id
    from backend.app.events import run_events
    ctx = run_events.current_run()
    return ctx.user_id if ctx else "local"


def user_folder(base: str, user_id: Optional[str] = None) -> str:
    """Each signed-in user works in their own folder under <base>/users/<id>, so one user's tools can neither read nor
    overwrite another's files. The local owner (single-user installs, the platform owner) keeps the base folder itself.
    The id is reduced to safe characters, and two different ids can never share a folder."""
    import hashlib
    uid = _acting_user(user_id)
    if uid == "local":
        return base
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", uid)[:64] or "user"
    if safe != uid:
        safe += "-" + hashlib.sha1(uid.encode("utf-8")).hexdigest()[:8]
    path = os.path.join(base, "users", safe)
    os.makedirs(path, exist_ok=True)
    return path


def workspace_dir(user_id: Optional[str] = None) -> str:
    from backend.app.security.sandbox import global_security_sandbox
    return user_folder(global_security_sandbox.workspace_dir, user_id)


def documents_dir(user_id: Optional[str] = None) -> str:
    path = os.path.abspath(os.environ.get("DOCUMENTS_DIR") or os.path.join(os.getcwd(), "documents"))
    os.makedirs(path, exist_ok=True)
    return user_folder(path, user_id)


def _contained(base: str, target: str) -> Optional[str]:
    base = os.path.realpath(base)
    resolved = os.path.realpath(target if os.path.isabs(target) else os.path.join(base, target))
    try:
        return resolved if os.path.commonpath([base, resolved]) == base else None
    except ValueError:
        return None


def resolve_readable(path: str, user_id: Optional[str] = None) -> str:
    """A path the user named, accepted only inside that user's workspace or documents folder."""
    if not path or not path.strip():
        raise ToolNeedsInput("Tell me which file or folder (inside the workspace) to use.")
    for base in (workspace_dir(user_id), documents_dir(user_id)):
        resolved = _contained(base, path.strip())
        if resolved:
            return resolved
    raise ToolBlocked(f"'{path}' is outside the workspace; tools may only read files inside it.")


def resolve_in_workspace(path: str = "") -> str:
    from backend.app.security.sandbox import SecuritySandboxError, global_security_sandbox
    try:
        return global_security_sandbox.validate_path_jail(path or ".", workspace=workspace_dir())
    except SecuritySandboxError as exc:
        raise ToolBlocked(str(exc)) from exc


_PATH_TOKEN = re.compile(r"""(?<![\w/.-])((?:\.{0,2}/)?[\w.\-]+(?:/[\w.\-]+)*(?:\.\w{1,6}|/))(?![\w/-])""")


_FENCE = re.compile(r"```[ \t]*(?:python|py)?[ \t]*\r?\n?(.*?)```", re.S | re.I)


def extract_python(message: str) -> str:
    """The Python code a message asks to run: the ``` block if there is one, else the whole message if it already is valid
    Python. A sentence about code ('Execute this Python code in the sandbox') is never run as code."""
    import ast
    block = _FENCE.search(message or "")
    code = block.group(1).strip() if block else (message or "").strip()
    if not code:
        raise ToolNeedsInput("Put the Python code in a ``` block and I will run it in the sandbox.")
    try:
        ast.parse(code)
    except SyntaxError as exc:
        raise ToolNeedsInput("I could not find runnable Python code. Put the code in a ``` block and I will run it in the sandbox.") from exc
    return code


_PATHISH = re.compile(r"""[A-Za-z]:\\[^\s'"?,;]+|(?:\.{1,2}/|~/|/)[^\s'"?,;]*|[\w.\-]+(?:/[\w.\-]+)+/?|[\w\-]+\.\w{1,6}\b""")


def extract_path_candidate(query: str) -> Optional[str]:
    """The path a sentence is talking about ('Is ../../etc/passwd inside the workspace?' -> '../../etc/passwd'),
    whether or not it exists. None when the sentence names no path."""
    match = _PATHISH.search(query or "")
    return match.group(0).rstrip(".,;:?!)") if match else None


def find_path_token(query: str, must_exist: bool = True) -> Optional[str]:
    """The first thing in a sentence that looks like a path and exists in the workspace/documents."""
    for match in _PATH_TOKEN.finditer(query or ""):
        token = match.group(1)
        if "." not in token and "/" not in token:
            continue
        for base in (workspace_dir(), documents_dir()):
            candidate = _contained(base, token)
            if candidate and (not must_exist or os.path.exists(candidate)):
                return candidate
    return None


def save_document(agent_key: str, label: str, ext: str, content: str, subdir: str = "") -> Dict[str, Any]:
    import time
    folder = os.path.join(documents_dir(), subdir) if subdir else documents_dir()
    os.makedirs(folder, exist_ok=True)
    safe = re.sub(r"[^a-z0-9_]+", "_", f"{agent_key}_{label}".lower()).strip("_")
    filename = f"{safe}_{int(time.time())}.{ext}"
    path = os.path.join(folder, filename)
    mode = "wb" if isinstance(content, (bytes, bytearray)) else "w"
    with open(path, mode, **({} if mode == "wb" else {"encoding": "utf-8"})) as fh:
        fh.write(content)
    return {"file_created": path, "filename": os.path.join(subdir, filename) if subdir else filename}


# ── the network ──────────────────────────────────────────────────────────────────────────────────────────────

def assert_public_url(url: str) -> str:
    """Refuse URLs that point inside our own network (databases, the model server, cloud metadata): an agent
    must not be turned into a way to reach internal services."""
    parsed = urlparse(url if "://" in url else f"https://{url}")
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ToolBlocked("Only http and https web addresses can be fetched.")
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise ToolUnavailable(f"Could not resolve {parsed.hostname}.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise ToolBlocked(f"{parsed.hostname} resolves to a private network address; fetching it is not allowed.")
    return parsed.geturl()


_URL = re.compile(r"https?://[^\s<>\"')\]]+", re.I)


def find_urls(text: str) -> List[str]:
    return [u.rstrip(".,;") for u in _URL.findall(text or "")]


def user_agent() -> str:
    """Who we say we are. Set HTTP_USER_AGENT to include your contact details (some sites, e.g. Wikimedia, require it)."""
    return os.environ.get("HTTP_USER_AGENT") or "VELTRIX/1.0 (research assistant)"


async def http_get_text(url: str, timeout: float = 10.0, max_bytes: int = 600_000, headers: Optional[dict] = None) -> str:
    import httpx
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, headers={"User-Agent": user_agent(), **(headers or {})}) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.text[:max_bytes]


async def http_post_json(url: str, payload: dict, timeout: float = 15.0) -> dict:
    import httpx
    async with httpx.AsyncClient(timeout=timeout, headers={"User-Agent": user_agent()}) as client:
        response = await client.post(url, json=payload)
        response.raise_for_status()
        return response.json()


async def real_search(query: str, limit: int = 6, category: str = "general") -> List[Dict[str, Any]]:
    """Web search results that have a URL and text. An empty list means nothing was found."""
    from backend.app.services.search_service import global_search_service
    try:
        results = await asyncio.to_thread(global_search_service.search, query, category, limit)
    except Exception as exc:  # noqa: BLE001
        raise ToolUnavailable(f"Web search is not reachable: {exc}") from exc
    return [r for r in results if r.get("url") and (r.get("snippet") or r.get("title"))][:limit]


def cite_sources(results: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    return [{"title": r.get("title", ""), "url": r.get("url", "")} for r in results]
