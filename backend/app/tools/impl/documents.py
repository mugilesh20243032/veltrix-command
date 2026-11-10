"""Drafting tools: the language model writes the content; this module checks it and saves a real file."""
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict

from backend.app.tools.impl._common import (
    ToolNeedsInput, ToolUnavailable, ask_model, save_document,
)

MIN_WORDS = 60

_STYLE = ("Write in clear, professional Markdown with a title and section headings. Do not invent statistics, quotes, "
          "customers or dates; where a fact is needed that the request does not provide, write a bracketed "
          "placeholder such as [add figure]. Output only the document.")

_KINDS = {
    "doc_gen": ("document", "You are a careful business writer. " + _STYLE),
    "technical_doc_gen": ("technical", "You are a senior technical writer. Include purpose, prerequisites, steps or "
                                       "API details, examples and caveats. " + _STYLE),
    "press_release_gen": ("press_release", "You are a PR professional. Use the standard press release structure: "
                                           "headline, dateline placeholder, lead paragraph, body, boilerplate "
                                           "placeholder, contact placeholder. " + _STYLE),
    "architecture_blueprint_gen": ("architecture", "You are a software architect. Cover context, goals, components and "
                                                   "responsibilities, data flow, key decisions with trade-offs, risks "
                                                   "and open questions. " + _STYLE),
    "narrative_generator": ("story", "You are a story developer. Produce a narrative plan: premise, main characters, "
                                     "setting, three-act outline with concrete beats, themes and an opening scene "
                                     "draft. Output Markdown."),
}


async def _validated(prompt: str, system: str, validate, attempts: int = 2, **kw):
    """Ask the model, check what came back, and if the check rejects it ask once more saying exactly why. A small model's first
    draft is often close; the second try, told what was wrong, usually fixes it. Nothing invalid is ever saved either way."""
    problem = ""
    for _ in range(attempts):
        retry = f"\n\nYour previous attempt was rejected because: {problem} Fix exactly that and answer again." if problem else ""
        text = await ask_model(prompt + retry, system, **kw)
        try:
            return validate(text)
        except ToolUnavailable as exc:
            problem = str(exc)
    raise ToolUnavailable(problem)


def _strip_fence(text: str) -> str:
    m = re.match(r"^```(?:markdown|md)?\s*\n(.*?)\n```\s*$", text.strip(), re.S)
    return m.group(1).strip() if m else text.strip()


async def draft_document(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    if len(query.split()) < 3:
        raise ToolNeedsInput("Tell me what the document should cover (a sentence or two is enough).")
    label, system = _KINDS[tool_name]
    def long_enough(text: str) -> str:
        body = _strip_fence(text)
        if len(body.split()) < MIN_WORDS:
            raise ToolUnavailable(f"it was only {len(body.split())} words; write a complete document of at least {MIN_WORDS} words.")
        return body

    body = await _validated(f"Request: {query}", system, long_enough, temperature=0.4, max_tokens=1400)
    words = len(body.split())
    saved = save_document(agent_key, label, "md", body)
    return {"status": "success", "tool": tool_name, "format": "markdown", "words": words,
            "preview": body[:400], **saved}


# ── CSS ──────────────────────────────────────────────────────────────────────────────────────────────────────

_CSS_BAD = re.compile(r"expression\s*\(|javascript:|@import|behavior\s*:|-moz-binding|url\s*\(\s*['\"]?\s*(?:https?:|//)", re.I)


def validate_css(css: str) -> str:
    css = css.strip()
    if css.count("{") != css.count("}") or css.count("{") == 0:
        raise ToolUnavailable("The generated stylesheet has unbalanced braces; discarded.")
    if _CSS_BAD.search(css):
        raise ToolUnavailable("The generated stylesheet contained disallowed constructs (imports, scripts or remote urls); discarded.")
    if not re.search(r"[^{}]+\{[^{}]*:[^{}]*\}", css):
        raise ToolUnavailable("The generated stylesheet has no complete rule; discarded.")
    return css


async def generate_css(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    if len(query.split()) < 2:
        raise ToolNeedsInput("Describe the style or component you want (e.g. 'a frosted glass card with a neon border').")
    def extract(text: str) -> str:
        m = re.search(r"```(?:css)?\s*\n(.*?)```", text, re.S)
        return validate_css(m.group(1) if m else text)

    css = await _validated(
        f"Write CSS for: {query}\nUse CSS custom properties for colours. No @import, no external urls, no scripts. "
        "Output only one ```css block.", "You are a front-end engineer.", extract, temperature=0.3, max_tokens=900)
    saved = save_document(agent_key, "style", "css", css + "\n")
    rules = css.count("{")
    return {"status": "success", "tool": tool_name, "rules": rules, "css": css[:2000], **saved}


# ── SVG ──────────────────────────────────────────────────────────────────────────────────────────────────────

_FORBIDDEN_TAGS = {"script", "foreignobject", "iframe", "object", "embed", "image", "use", "a", "style"}


def sanitize_svg(svg: str) -> str:
    """Parse and rebuild the SVG without scripts, event handlers, links or external references."""
    if len(svg) > 60_000:
        raise ToolUnavailable("The generated SVG is too large; discarded.")
    try:
        root = ET.fromstring(svg)
    except ET.ParseError as exc:
        raise ToolUnavailable(f"The model's SVG is not valid XML ({exc}); discarded.") from exc
    if not root.tag.lower().endswith("svg"):
        raise ToolUnavailable("The model did not return an <svg> document.")

    def clean(el: ET.Element) -> None:
        for child in list(el):
            tag = child.tag.split("}")[-1].lower()
            if tag in _FORBIDDEN_TAGS:
                el.remove(child)
                continue
            clean(child)
        for attr in list(el.attrib):
            name = attr.split("}")[-1].lower()
            value = el.attrib[attr].lower()
            if name.startswith("on") or name in ("href", "src") or "javascript:" in value or "url(http" in value.replace(" ", ""):
                del el.attrib[attr]

    clean(root)
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    if "viewBox" not in root.attrib:
        root.set("viewBox", "0 0 400 400")
    shapes = [e for e in root.iter() if e.tag.split("}")[-1].lower() in ("path", "circle", "rect", "ellipse", "polygon", "line", "polyline", "text", "g")]
    if len(shapes) < 2:
        raise ToolUnavailable("The generated SVG has almost no drawable content; discarded.")
    return ET.tostring(root, encoding="unicode")


async def generate_svg(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    if len(query.split()) < 2:
        raise ToolNeedsInput("Describe the image you want (subject, style, colours).")
    def extract(text: str) -> str:
        m = re.search(r"<svg\b.*?</svg>", text, re.S | re.I)
        if not m:
            raise ToolUnavailable("the answer contained no <svg>...</svg> element.")
        return sanitize_svg(m.group(0))

    svg = await _validated(
        f"Draw: {query}\nReturn ONE self-contained SVG (viewBox 0 0 400 400) using only basic shapes (rect, circle, ellipse, polygon, path), "
        "gradients and text. At least three shapes. No scripts, no images, no external references. Output only the <svg> element.",
        "You are an illustrator who writes clean SVG.", extract, temperature=0.5, max_tokens=1500)
    saved = save_document(agent_key, "illustration", "svg", svg, subdir="images")
    return {"status": "success", "tool": tool_name, "format": "svg", "bytes": len(svg.encode("utf-8")),
            "note": "Vector illustration drawn by the language model, not a photographic or diffusion image.", **saved}
