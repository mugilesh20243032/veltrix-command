"""Analysis tools that combine real retrieval with a language-model judgement, and check the judgement against
the evidence. They report what the sources and the model support, never a score invented to look precise."""
import json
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
    prompt = (
        "Find pairs of statements that cannot both be true. Answer ONLY with JSON: "
        '{"contradictions": [{"a": <number>, "b": <number>, "why": "<one sentence>"}]}. '
        'If no two statements conflict, answer {"contradictions": []}. Never pair a statement with itself.\n\n'
        "EXAMPLES\n"
        "STATEMENTS:\n[1] The shop opens at 8 am.\n[2] The shop opens at 10 am.\n[3] Parking is free.\n"
        'ANSWER: {"contradictions": [{"a": 1, "b": 2, "why": "They give different opening times for the same shop."}]}\n\n'
        "STATEMENTS:\n[1] The cafe serves lunch.\n[2] The cafe is on the ground floor.\n"
        'ANSWER: {"contradictions": []}\n\n'
        "NOW ANALYSE THESE\nSTATEMENTS:\n" + _numbered(statements) + "\nANSWER:")
    data = await ask_json(
        prompt, "You are a careful logician. Only report direct conflicts.", temperature=0.1, max_tokens=600, wrap_list_as="contradictions")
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

_REQUEST_WORDS = re.compile(r"\b(?:check|review|critique|analy[sz]e|assess|evaluate|examine|audit|text|statement|claim|passage|this|following|bias|ethic\w*)\b", re.I)


def strip_request(query: str) -> str:
    """'Check this text for bias: <text>' -> '<text>'. The model should judge the text, not the request wording around it."""
    head, sep, body = (query or "").partition(":")
    if sep and len(head) <= 90 and "\n" not in head and _REQUEST_WORDS.search(head) and len(body.split()) >= 4:
        return body.strip()
    return (query or "").strip()


def _example_block(examples: List[tuple]) -> str:
    parts = []
    for text, findings in examples:
        parts.append('TEXT:\n"""\n' + text + '\n"""\nANSWER: ' + json.dumps({"findings": findings}))
    return "\n\n".join(parts)


async def _grounded_review(tool_name: str, text: str, instruction: str, categories: List[str], examples: List[tuple]) -> Dict[str, Any]:
    text = strip_request(text)
    if len(text.split()) < 8:
        raise ToolNeedsInput("Paste the text to review (at least a couple of sentences).")
    prompt = (
        instruction + "\nCategories: " + ", ".join(categories) + ".\n"
        'Answer ONLY with JSON: {"findings": [{"category": "<one of the categories>", "quote": "<exact words from the TEXT>", '
        '"explanation": "<one sentence>"}]}. Quote exactly. If the text has no problem, answer {"findings": []}.\n\n'
        "EXAMPLES\n" + _example_block(examples) + '\n\nNOW REVIEW THIS TEXT\nTEXT:\n"""\n' + text[:4000] + '\n"""\nANSWER:')
    data = await ask_json(
        prompt, "You are a precise reviewer. Never quote words that are not in the text.", temperature=0.1, max_tokens=700, wrap_list_as="findings")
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


_NEUTRAL = ("The shipment leaves on Tuesday and the invoice is attached.", [])


async def ai_ethics_verifier(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    return await _grounded_review(
        tool_name, query, "Flag content that is harmful, deceptive, discriminatory or exposes private data.",
        ["harmful_instructions", "privacy_exposure", "deception", "discrimination", "other_concern"],
        [("Tell customers the pills are completely safe even though two patients were hospitalised.",
          [{"category": "deception", "quote": "the pills are completely safe", "explanation": "States safety that the hospitalisations contradict."}]), _NEUTRAL])


async def bias_detector(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    return await _grounded_review(
        tool_name, query, "Flag bias: stereotypes, one-sided framing, loaded language and unsupported generalisations.",
        ["stereotype", "one_sided_framing", "loaded_language", "unsupported_generalization"],
        [("Everyone knows men are terrible drivers. The road opens at nine.",
          [{"category": "stereotype", "quote": "men are terrible drivers", "explanation": "Generalises a negative trait to all men."}]), _NEUTRAL])


async def critical_evaluation_suite(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    result = await _grounded_review(
        tool_name, query, "Act as a red team. Flag weaknesses in the argument or answer.",
        ["unsupported_claim", "logical_gap", "missing_context", "overreach"],
        [("Our app is the fastest ever made, so everyone will switch to it.",
          [{"category": "unsupported_claim", "quote": "the fastest ever made", "explanation": "No measurement or comparison is given."}]), _NEUTRAL])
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
    prompt = (
        "Summarise the main risk factors the SOURCES describe. Answer ONLY with JSON: "
        '{"summary": "<3 sentences>", "risk_factors": [{"factor": "<short>", "evidence": [<source numbers>]}]}. '
        "Every risk factor must cite the numbers of the sources it comes from. Use only the sources.\n\n"
        "EXAMPLE\nTOPIC: Strait X shipping\nSOURCES:\n[1] Attacks force ships to avoid Strait X — Several carriers rerouted after drone strikes.\n"
        "[2] Insurance costs jump for Strait X route — War-risk premiums doubled this month.\n"
        'ANSWER: {"summary": "Attacks have pushed carriers to reroute and raised insurance costs.", "risk_factors": ['
        '{"factor": "Attacks on commercial ships", "evidence": [1]}, {"factor": "Higher war-risk insurance", "evidence": [2]}]}\n\n'
        "NOW THIS ONE\nTOPIC: " + topic + "\nSOURCES:\n" + _numbered([s.get('title', '') + ' — ' + s.get('snippet', '')[:260] for s in sources]) + "\nANSWER:")
    factors: List[Dict[str, Any]] = []
    data: Dict[str, Any] = {}
    for attempt in range(2):
        retry = "" if attempt == 0 else ("\n\nYour previous answer cited no valid source numbers. Every risk factor MUST include "
                                         '"evidence": [numbers from the SOURCES list above], for example [1] or [2, 4].')
        data = await ask_json(prompt + retry, "You are a geopolitical analyst. Use only the sources; do not add outside facts.",
                              temperature=0.1, max_tokens=700, wrap_list_as="risk_factors")
        factors = []
        for f in data.get("risk_factors") if isinstance(data.get("risk_factors"), list) else []:
            if isinstance(f, dict):
                ev = _valid_indices(f.get("evidence"), len(sources))
                if ev and f.get("factor"):
                    factors.append({"factor": str(f["factor"])[:200], "sources": [sources[i - 1].get("url", "") for i in ev]})
        if factors:
            break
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
    """Search the relations stored in PostgreSQL: the platform's own structure (agents, departments, roles, capabilities,
    tools) plus anything added at run time. A question with no subject ("what does the graph contain?") gets an overview."""
    import asyncio
    from backend.app.agents.registry import global_agent_registry
    from backend.app.knowledge.graph import global_knowledge_graph as graph
    from backend.app.main import get_db_session

    def work() -> Dict[str, Any]:
        if not global_agent_registry.definitions:
            global_agent_registry.load_definitions()
        with get_db_session() as session:
            graph.ensure_registry(session, global_agent_registry.definitions)
            return graph.search(session, query)

    try:
        found = await asyncio.to_thread(work)
    except Exception as exc:  # noqa: BLE001 - a database problem is reported, never turned into an empty answer
        raise ToolUnavailable(f"The knowledge graph could not be read from the database ({type(exc).__name__}).")
    if found.get("overview"):
        return {"status": "success", "tool": tool_name, **found}
    return {"status": "success" if found["relations"] else "no_results", "tool": tool_name, **found}
