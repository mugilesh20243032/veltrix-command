"""Analysis tools that combine real retrieval with a language-model judgement, and check the judgement against
the evidence. They report what the sources and the model support, never a score invented to look precise."""
import re
from datetime import datetime, timezone
from typing import Any, Dict, List

from backend.app.tools.impl._common import (
    ToolNeedsInput, ToolUnavailable, assert_public_url, ask_json, cite_sources, find_urls, http_get_text,
    quote_is_grounded, real_search,
)

_METHOD = "Language-model review of the supplied text. It can miss problems; treat it as a second pair of eyes."


def _numbered(items: List[str]) -> str:
    return "\n".join(f"[{i}] {t}" for i, t in enumerate(items, 1))


def _valid_indices(raw: Any, upper: int) -> List[int]:
    out = []
    for v in raw if isinstance(raw, list) else []:
        try:
            n = int(v)
        except (TypeError, ValueError):
            continue
        if 1 <= n <= upper and n not in out:
            out.append(n)
    return out


# ── fact checking ────────────────────────────────────────────────────────────────────────────────────────────

async def fact_checker(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    claim = query.strip()
    if len(claim.split()) < 3:
        raise ToolNeedsInput("Give me the claim to check as a full sentence.")
    sources = await real_search(claim, 6)
    if not sources:
        return {"status": "degraded", "tool": tool_name, "claim": claim, "verdict": "insufficient_evidence",
                "note": "No web sources were found for this claim, so it cannot be checked.", "sources": []}
    block = _numbered([f"{s.get('title', '')} — {s.get('snippet', '')[:300]}" for s in sources])
    data = await ask_json(
        f"CLAIM: {claim}\n\nSOURCES:\n{block}\n\nDecide whether the sources support the claim. Reply with JSON: "
        '{"verdict": "supported" | "contradicted" | "mixed" | "insufficient", "reasoning": "<2 sentences>", '
        '"evidence": [<source numbers you relied on>]}. Use "insufficient" unless sources clearly say so.',
        "You are a strict fact-checker. Use only the sources given.", temperature=0.1, max_tokens=500)
    verdict = str(data.get("verdict", "")).lower()
    if verdict not in ("supported", "contradicted", "mixed", "insufficient"):
        verdict = "insufficient"
    evidence = _valid_indices(data.get("evidence"), len(sources))
    note = ""
    if verdict != "insufficient" and not evidence:
        verdict, note = "insufficient", "The model gave a verdict without citing any source, so it was not accepted."
    return {"status": "success", "tool": tool_name, "claim": claim, "verdict": verdict,
            "reasoning": str(data.get("reasoning", ""))[:500], "note": note,
            "evidence": [{"title": sources[i - 1].get("title", ""), "url": sources[i - 1].get("url", "")} for i in evidence],
            "sources_considered": cite_sources(sources), "method": "web search + model judgement"}


# ── contradictions ───────────────────────────────────────────────────────────────────────────────────────────

def split_statements(text: str) -> List[str]:
    parts = re.split(r"(?:\n+|(?<=[.!?])\s+)", text.strip())
    return [p.strip(" -•\t") for p in parts if len(p.strip().split()) >= 3]


async def contradiction_detector(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    statements = split_statements(query)[:12]
    if len(statements) < 2:
        raise ToolNeedsInput("Give me two or more statements (one per line or sentence) to compare.")
    data = await ask_json(
        f"STATEMENTS:\n{_numbered(statements)}\n\nFind pairs that cannot both be true. Reply with JSON: "
        '{"contradictions": [{"a": <number>, "b": <number>, "why": "<one sentence>"}]}. '
        "Return an empty list if there are none. Do not pair a statement with itself.",
        "You are a careful logician. Only report direct conflicts.", temperature=0.1, max_tokens=600, wrap_list_as="contradictions")
    found = []
    for item in data.get("contradictions") if isinstance(data.get("contradictions"), list) else []:
        if not isinstance(item, dict):
            continue
        a, b = _valid_indices([item.get("a")], len(statements)), _valid_indices([item.get("b")], len(statements))
        if a and b and a[0] != b[0]:
            found.append({"statement_a": statements[a[0] - 1], "statement_b": statements[b[0] - 1],
                          "why": str(item.get("why", ""))[:300]})
    return {"status": "success", "tool": tool_name, "statements_compared": len(statements), "contradictions": found,
            "method": _METHOD}


# ── grounded reviews (quotes must exist in the text) ─────────────────────────────────────────────────────────

async def _grounded_review(tool_name: str, text: str, instruction: str, categories: List[str]) -> Dict[str, Any]:
    if len(text.split()) < 8:
        raise ToolNeedsInput("Paste the text to review (at least a couple of sentences).")
    data = await ask_json(
        f"TEXT:\n\"\"\"\n{text[:4000]}\n\"\"\"\n\n{instruction}\nCategories: {', '.join(categories)}.\n"
        'Reply with JSON: {"findings": [{"category": "<one of the categories>", "quote": "<exact words from the TEXT>", '
        '"explanation": "<one sentence>"}]}. Quote exactly; return an empty list if nothing applies.',
        "You are a precise reviewer. Never quote words that are not in the text.", temperature=0.1, max_tokens=700, wrap_list_as="findings")
    findings, dropped = [], 0
    for f in data.get("findings") if isinstance(data.get("findings"), list) else []:
        if not isinstance(f, dict):
            continue
        category = str(f.get("category", "")).lower()
        if category in categories and quote_is_grounded(str(f.get("quote", "")), text):
            findings.append({"category": category, "quote": str(f["quote"])[:300], "explanation": str(f.get("explanation", ""))[:300]})
        else:
            dropped += 1
    return {"status": "success", "tool": tool_name, "findings": findings, "findings_count": len(findings),
            "ungrounded_findings_discarded": dropped, "reviewed_characters": min(len(text), 4000), "method": _METHOD}


async def ai_ethics_verifier(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    return await _grounded_review(
        tool_name, query, "Flag content that is harmful, deceptive, discriminatory or exposes private data.",
        ["harmful_instructions", "privacy_exposure", "deception", "discrimination", "other_concern"])


async def bias_detector(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    return await _grounded_review(
        tool_name, query, "Flag bias: stereotypes, one-sided framing, loaded language and unsupported generalisations.",
        ["stereotype", "one_sided_framing", "loaded_language", "unsupported_generalization"])


async def critical_evaluation_suite(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    result = await _grounded_review(
        tool_name, query, "Act as a red team. Flag weaknesses in the argument or answer.",
        ["unsupported_claim", "logical_gap", "missing_context", "overreach"])
    result["note"] = ("No grounded weaknesses were found by this review. That is not proof the text is correct."
                      if not result["findings"] else "")
    return result


# ── geopolitical risk (sources required) ─────────────────────────────────────────────────────────────────────

async def geopolitical_risk_analyzer(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    topic = query.strip()
    if len(topic.split()) < 2:
        raise ToolNeedsInput("Name the country, region or issue to assess.")
    sources = await real_search(f"{topic} latest news risks", 8, category="news") or await real_search(f"{topic} risks", 8)
    if not sources:
        return {"status": "degraded", "tool": tool_name, "topic": topic, "risk_factors": [],
                "note": "No current sources were found, so no assessment can be made.", "sources": []}
    data = await ask_json(
        f"TOPIC: {topic}\n\nSOURCES:\n{_numbered([s.get('title', '') + ' — ' + s.get('snippet', '')[:260] for s in sources])}\n\n"
        'Summarise the main risk factors the sources describe. Reply with JSON: {"summary": "<3 sentences>", '
        '"risk_factors": [{"factor": "<short>", "evidence": [<source numbers>]}]}. Every factor must cite sources.',
        "You are a geopolitical analyst. Use only the sources; do not add outside facts.", temperature=0.1, max_tokens=700)
    factors = []
    for f in data.get("risk_factors") if isinstance(data.get("risk_factors"), list) else []:
        if isinstance(f, dict):
            ev = _valid_indices(f.get("evidence"), len(sources))
            if ev and f.get("factor"):
                factors.append({"factor": str(f["factor"])[:200], "sources": [sources[i - 1].get("url", "") for i in ev]})
    return {"status": "success" if factors else "degraded", "tool": tool_name, "topic": topic,
            "summary": str(data.get("summary", ""))[:700] if factors else "", "risk_factors": factors,
            "note": "" if factors else "The model could not tie any risk factor to the sources.",
            "sources_considered": cite_sources(sources), "retrieved_at": datetime.now(timezone.utc).isoformat()}


# ── citations (no model: facts come from the page) ───────────────────────────────────────────────────────────

def _meta(soup, *names: str) -> str:
    for n in names:
        tag = soup.find("meta", attrs={"property": n}) or soup.find("meta", attrs={"name": n})
        if tag and tag.get("content"):
            return tag["content"].strip()
    return ""


async def citation_manager(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    from bs4 import BeautifulSoup
    urls = find_urls(query)[:5]
    if not urls:
        raise ToolNeedsInput("Give me one or more web addresses to cite.")
    accessed = datetime.now(timezone.utc)
    citations, failed = [], []
    for url in urls:
        try:
            safe = assert_public_url(url)
            html = await http_get_text(safe, timeout=8)
        except Exception as exc:  # noqa: BLE001
            failed.append({"url": url, "reason": str(exc)[:160]})
            continue
        soup = BeautifulSoup(html, "html.parser")
        title = _meta(soup, "og:title", "twitter:title") or (soup.title.string.strip() if soup.title and soup.title.string else "")
        site = _meta(soup, "og:site_name") or (re.sub(r"^www\.", "", re.sub(r"^https?://", "", url).split("/")[0]))
        author = _meta(soup, "author", "article:author")
        published = _meta(soup, "article:published_time", "date", "pubdate")[:10]
        if not title:
            failed.append({"url": url, "reason": "The page has no title to cite."})
            continue
        acc = accessed.strftime("%b. %d, %Y")
        ieee = f'{author + ", " if author else ""}"{title}," {site}. {published + ". " if published else ""}{url} (accessed {acc}).'
        apa = f'{author + ". " if author else ""}({published or "n.d."}). {title}. {site}. {url}'
        citations.append({"url": url, "title": title, "site": site, "author": author or None,
                          "published": published or None, "ieee": ieee, "apa": apa})
    return {"status": "success" if citations else "degraded", "tool": tool_name, "citations": citations,
            "failed": failed, "note": "Fields the page did not declare (author, date) are left out, not guessed."}


# ── knowledge graph ──────────────────────────────────────────────────────────────────────────────────────────

async def knowledge_graph_query(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    import asyncio
    from backend.app.services.graph_service import global_graph_service as graph
    if getattr(graph, "driver", None) is None:
        raise ToolUnavailable("The knowledge graph database (Neo4j) is not connected.")
    term = re.sub(r"[^\w\s.-]", " ", query).strip()[:80]
    if term:
        cypher = ("MATCH (n) WHERE toLower(coalesce(n.name, n.title, n.id, '')) CONTAINS toLower($term) "
                  "RETURN labels(n) AS labels, properties(n) AS properties LIMIT 10")
        rows = await asyncio.to_thread(graph.execute_cypher, cypher, {"term": term})
        return {"status": "success" if rows else "no_results", "tool": tool_name, "term": term, "nodes": rows}
    rows = await asyncio.to_thread(graph.execute_cypher, "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS count ORDER BY count DESC LIMIT 20")
    return {"status": "success", "tool": tool_name, "overview": rows}
