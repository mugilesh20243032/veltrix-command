"""Finance tools: real arithmetic on figures the user provides, and real prices from a free public feed.
Nothing here is financial advice and nothing is invented: missing figures produce 'needs input'."""
import asyncio
import csv
import io
import json
import os
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from backend.app.tools.impl._common import (
    ToolNeedsInput, ToolUnavailable, find_path_token, http_get_text, report_progress, resolve_readable,
)

_STOP = {"I", "A", "AND", "OR", "THE", "FOR", "OF", "IN", "ON", "TO", "MY", "IS", "AT", "BY", "USD", "ETF", "IPO", "CEO", "CFO", "AI", "US", "UK", "EU", "OK", "VS"}
_TICKER = re.compile(r"\b([A-Z]{1,5}(?:\.[A-Z])?)\b")
_HOLDING_A = re.compile(r"\b([A-Za-z]{1,5}(?:\.[A-Za-z])?)\s*(?:[:x×*=]|shares?\s+of)?\s*(\d+(?:\.\d+)?)\b(?!\s*%)")
_HOLDING_B = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:shares?\s+(?:of\s+)?|x\s*)?([A-Za-z]{1,5}(?:\.[A-Za-z])?)\b")


def money(value: Decimal) -> str:
    return f"{value:,.2f}"


def parse_tickers(query: str) -> List[str]:
    seen: List[str] = []
    for m in _TICKER.finditer(query):
        t = m.group(1)
        if t not in _STOP and t not in seen:
            seen.append(t)
    return seen[:10]


def parse_holdings(query: str) -> List[Tuple[str, Decimal]]:
    """'AAPL 10, MSFT 5', '10 AAPL' and 'TSLA x 3' all work. Tickers must be written in capitals."""
    found: Dict[str, Decimal] = {}
    for rx, ticker_group in ((_HOLDING_A, 1), (_HOLDING_B, 2)):
        for m in rx.finditer(query):
            ticker = m.group(ticker_group)
            qty = m.group(2 if ticker_group == 1 else 1)
            if ticker.upper() != ticker or ticker in _STOP or not ticker.isalpha() and "." not in ticker:
                continue
            try:
                found.setdefault(ticker, Decimal(qty))
            except InvalidOperation:
                continue
    return list(found.items())[:15]


NO_KEY = ("Market prices need a free Finnhub API key. Create one at finnhub.io (free tier) and set FINNHUB_API_KEY in .env, "
          "then restart the backend.")


async def fetch_quote(ticker: str) -> Optional[Dict[str, Any]]:
    """Latest quote from Finnhub (free tier, your own API key). None when Finnhub does not know the symbol."""
    key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not key:
        raise ToolUnavailable(NO_KEY)
    try:
        text = await http_get_text(f"https://finnhub.io/api/v1/quote?symbol={ticker}", timeout=8, max_bytes=4000, headers={"X-Finnhub-Token": key})
        data = json.loads(text)
    except Exception as exc:  # noqa: BLE001
        raise ToolUnavailable(f"The price feed (Finnhub) could not be reached: {type(exc).__name__}") from exc   # never echo the URL or key
    if not isinstance(data, dict) or not data.get("c"):          # Finnhub answers 0 for symbols it does not know
        return None
    from datetime import datetime, timezone
    when = datetime.fromtimestamp(data["t"], tz=timezone.utc).date().isoformat() if data.get("t") else None
    return {"ticker": ticker, "date": when, "open": data.get("o"), "high": data.get("h"), "low": data.get("l"),
            "close": data["c"], "previous_close": data.get("pc"), "source": "finnhub.io"}


async def stock_market_lookup(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    tickers = parse_tickers(query)
    if tickers:
        report_progress(f"Fetching quotes for {', '.join(tickers[:4])}")
        quotes = await asyncio.gather(*(fetch_quote(t) for t in tickers))
        known = [q for q in quotes if q]
        if known:
            return {"status": "success", "tool": tool_name, "quotes": known,
                    "unknown_symbols": [t for t, q in zip(tickers, quotes) if not q],
                    "note": "Latest quote from Finnhub (free tier; may be delayed). Not financial advice."}
    from modules.search_module import SearchModule
    snippets = await asyncio.to_thread(SearchModule().search, f"{query} stock price market cap financial metrics")
    return {"status": "success" if snippets else "degraded", "tool": tool_name, "quotes": [], "unknown_symbols": tickers,
            "note": ("No price was found for " + ", ".join(tickers) + ", so this is a web search instead of a quote." if tickers
                     else "No ticker symbol in capitals was found (e.g. AAPL), so this is a web search instead of a quote."),
            "web_results": snippets[:500]}


async def financial_portfolio_analyzer(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    holdings = parse_holdings(query)
    if not holdings:
        raise ToolNeedsInput("List your holdings with quantities, e.g. 'AAPL 10, MSFT 5, VOO 3' (tickers in capitals).")
    quotes = await asyncio.gather(*(fetch_quote(t) for t, _ in holdings))
    rows, missing = [], []
    for (ticker, qty), quote in zip(holdings, quotes):
        if not quote:
            missing.append(ticker)
            continue
        value = qty * Decimal(str(quote["close"]))
        rows.append({"ticker": ticker, "quantity": float(qty), "price": quote["close"], "price_date": quote["date"], "value": value})
    if not rows:
        return {"status": "degraded", "tool": tool_name, "holdings_without_price": missing,
                "note": "None of those symbols could be priced (US-listed symbols only)."}
    total = sum((r["value"] for r in rows), Decimal(0))
    for r in rows:
        r["weight_pct"] = float((r["value"] / total * 100).quantize(Decimal("0.1")))
        r["value"] = float(r["value"].quantize(Decimal("0.01")))
    rows.sort(key=lambda r: -r["value"])
    top = rows[0]
    flags = []
    if top["weight_pct"] > 40:
        flags.append(f"{top['ticker']} is {top['weight_pct']}% of the portfolio (concentration above 40%).")
    if len(rows) < 5:
        flags.append(f"Only {len(rows)} position(s): little diversification across holdings.")
    return {"status": "success", "tool": tool_name, "total_value": float(total.quantize(Decimal("0.01"))), "currency": "USD",
            "positions": rows, "holdings_without_price": missing, "observations": flags,
            "note": "Values use the latest daily close. Rules used: concentration > 40% in one holding; fewer than 5 positions. Not financial advice."}


# ── budget ───────────────────────────────────────────────────────────────────────────────────────────────────

_NEEDS = ("rent", "mortgage", "utilit", "electric", "water", "gas", "grocer", "food", "insurance", "transport", "commute",
          "fuel", "loan", "debt", "emi", "medical", "health", "tuition", "childcare", "internet", "phone")
_SAVINGS = ("saving", "invest", "sip", "retirement", "emergency", "pension", "401k")
_NUM = r"(\d[\d,]*(?:\.\d+)?)"


def _dec(text: str) -> Decimal:
    return Decimal(text.replace(",", ""))


async def wealth_budget_calculator(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    income_m = re.search(rf"(?:income|salary|earn\w*|take[- ]home|pay)\D{{0,25}}?[$₹€£]?\s*{_NUM}", query, re.I)
    if not income_m:
        raise ToolNeedsInput("Tell me your monthly income and expenses, e.g. 'income 4000, rent 1200, food 400, netflix 15, savings 300'.")
    income = _dec(income_m.group(1))
    if income <= 0:
        raise ToolNeedsInput("Income must be more than zero.")
    rest = query[:income_m.start()] + " " + query[income_m.end():]
    # Expenses are what the user LISTS. Questions ("How does that compare to a 50/30/20 budget?") and ratios like 50/30/20 are not.
    rest = re.sub(r"\b\d{1,3}\s*/\s*\d{1,3}(?:\s*/\s*\d{1,3})?\b", " ", rest)
    rest = " ".join(part for part in re.split(r"(?<=[.?!])\s+", rest) if not part.rstrip().endswith("?"))
    items: List[Dict[str, Any]] = []
    for m in re.finditer(rf"([A-Za-z][A-Za-z &/-]{{1,28}}?)\s*[:=]?\s*[$₹€£]?\s*{_NUM}(?!\s*%)", rest):
        label = m.group(1).strip(" -&/").lower()
        if label in ("and", "my", "per", "a month", "monthly") or len(label) < 2:
            continue
        amount = _dec(m.group(2))
        bucket = "savings" if any(k in label for k in _SAVINGS) else "needs" if any(k in label for k in _NEEDS) else "wants"
        items.append({"item": label, "amount": float(amount), "bucket": bucket})
    if not items:
        raise ToolNeedsInput("I found your income but no expenses. List them like 'rent 1200, food 400, savings 300'.")
    totals = {b: sum((Decimal(str(i["amount"])) for i in items if i["bucket"] == b), Decimal(0)) for b in ("needs", "wants", "savings")}
    spent = sum(totals.values(), Decimal(0))
    target = {"needs": Decimal("0.50"), "wants": Decimal("0.30"), "savings": Decimal("0.20")}
    plan = {b: {"spent": float(totals[b]), "share_pct": float((totals[b] / income * 100).quantize(Decimal("0.1"))),
                "target_pct": float(target[b] * 100), "target_amount": float((income * target[b]).quantize(Decimal("0.01")))}
            for b in totals}
    return {"status": "success", "tool": tool_name, "income": float(income), "total_listed": float(spent),
            "unallocated": float((income - spent).quantize(Decimal("0.01"))), "plan_50_30_20": plan, "items": items,
            "note": "Items are sorted into needs/wants/savings by keyword (rent, food, insurance… = needs; saving, invest… = savings; the rest = wants). Review the buckets."}


# ── ledger ───────────────────────────────────────────────────────────────────────────────────────────────────

def parse_ledger(text: str) -> List[Dict[str, Any]]:
    """Rows of 'account, debit, credit' (header optional). Amount cells may be empty."""
    rows = []
    for raw in csv.reader(io.StringIO(text)):
        cells = [c.strip() for c in raw]
        if len(cells) < 3 or cells[0].lower() in ("account", "name", "entry"):
            continue
        def num(c: str) -> Optional[Decimal]:
            c = c.replace(",", "").replace("$", "")
            if c == "":
                return None
            return Decimal(c)
        try:
            rows.append({"account": cells[0], "debit": num(cells[1]), "credit": num(cells[2]), "line": len(rows) + 1})
        except InvalidOperation:
            rows.append({"account": cells[0], "debit": None, "credit": None, "line": len(rows) + 1, "bad": True})
    return rows


async def audit_ledger_verifier(agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
    token = find_path_token(query)
    if token and os.path.isfile(token):
        text = open(resolve_readable(token), encoding="utf-8", errors="replace").read()
        source = os.path.basename(token)
    else:
        text = "\n".join(ln for ln in query.splitlines() if ln.count(",") >= 2)
        source = "pasted rows"
    rows = parse_ledger(text)
    if not rows:
        raise ToolNeedsInput("Give me ledger rows as 'account, debit, credit' (one per line), or name a .csv file in the workspace.")
    issues: List[Dict[str, Any]] = []
    debits = credits = Decimal(0)
    seen = {}
    for r in rows:
        if r.get("bad"):
            issues.append({"line": r["line"], "issue": "amount is not a number", "account": r["account"]})
            continue
        d, c = r["debit"], r["credit"]
        if d is None and c is None:
            issues.append({"line": r["line"], "issue": "no debit or credit amount", "account": r["account"]})
        if d is not None and c is not None and d != 0 and c != 0:
            issues.append({"line": r["line"], "issue": "both debit and credit are filled", "account": r["account"]})
        if (d or 0) < 0 or (c or 0) < 0:
            issues.append({"line": r["line"], "issue": "negative amount", "account": r["account"]})
        debits += d or 0
        credits += c or 0
        key = (r["account"], d, c)
        if key in seen:
            issues.append({"line": r["line"], "issue": f"duplicate of line {seen[key]}", "account": r["account"]})
        seen.setdefault(key, r["line"])
    diff = debits - credits
    return {"status": "success", "tool": tool_name, "source": source, "rows": len(rows), "total_debits": float(debits),
            "total_credits": float(credits), "difference": float(diff), "balanced": diff == 0, "issues": issues[:50],
            "note": "Checks arithmetic only: debits equal credits, no empty/duplicate/negative rows. It does not verify the entries are true."}
