"""The search gateway must be gentle: free engines throttle clients that repeat or burst."""
import json

import pytest

from backend.app.services import search_service
from backend.app.services.search_service import SearchService


def make_results(prefix, n):
    return [{"title": f"{prefix} {i}", "url": f"https://example.org/{prefix}/{i}", "snippet": "s", "source": "test"} for i in range(n)]


@pytest.fixture
def svc(monkeypatch):
    s = SearchService("http://searx.invalid")
    s.calls = {"searx": 0, "fallback": 0}

    def searx(query, category="general", max_results=10, time_range=None):
        s.calls["searx"] += 1
        return make_results("searx", 3) if "hit" in query else []

    def fallback(query, max_results=10):
        s.calls["fallback"] += 1
        return make_results("fallback", 2) if "wiki" in query else []
    monkeypatch.setattr(s, "_search_searxng", searx)
    monkeypatch.setattr(s, "_search_duckduckgo_fallback", fallback)
    monkeypatch.setattr(search_service, "VARIANT_GAP_SECONDS", 0)
    return s


def test_a_repeated_search_is_answered_from_memory(svc):
    first = svc.search("hit one")
    second = svc.search("  HIT   One ")                      # same search, different spacing and case
    assert first == second and svc.calls == {"searx": 1, "fallback": 0}


def test_cached_results_cannot_be_changed_by_a_caller(svc):
    svc.search("hit one")[0]["title"] = "tampered"
    assert svc.search("hit one")[0]["title"] == "searx 0"


def test_the_fallback_is_used_only_when_the_main_engine_finds_nothing(svc):
    assert [r["source"] for r in svc.search("wiki topic")] == ["test", "test"] and svc.calls == {"searx": 1, "fallback": 1}


def test_an_empty_answer_is_never_remembered_so_it_is_retried(svc):
    assert svc.search("nothing here") == [] and svc.search("nothing here") == []
    assert svc.calls["searx"] == 2


@pytest.mark.asyncio
async def test_variants_are_deduplicated_and_tried_only_until_there_are_enough_results(svc, monkeypatch):
    # 3 unique results < 4 wanted, so the other two variants are tried (they return the same URLs, which are dropped)
    out = await svc.multi_query_search("hit topic", max_results_per_query=2)
    assert len(out) == 3 and svc.calls["searx"] == 3
    # with a lower target the first variant is enough and the other two are never sent
    svc.calls["searx"] = 0
    svc._cache.clear()
    out = await svc.multi_query_search("hit topic", max_results_per_query=1)
    assert len(out) == 3 and svc.calls["searx"] == 1


@pytest.mark.asyncio
async def test_a_failing_variant_does_not_lose_the_others(svc, monkeypatch):
    calls = []

    def flaky(query, category="general", max_results=10, time_range=None):
        calls.append(query)
        if len(calls) == 1:
            raise RuntimeError("engine down")
        return make_results(f"v{len(calls)}", 2)
    monkeypatch.setattr(svc, "search", flaky)
    out = await svc.multi_query_search("anything", max_results_per_query=4)
    assert len(calls) == 3 and len(out) == 4


class FakeResponse:
    def __init__(self, body):
        self.body = body if isinstance(body, bytes) else body.encode("utf-8")

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


RSS = """<?xml version="1.0"?><rss><channel>
<item><title>NASA delays Artemis III</title><link>https://news.example/a</link><pubDate>Mon, 09 Nov 2026 10:00:00 GMT</pubDate></item>
<item><title>Orion capsule tested</title><link>https://news.example/b</link><pubDate>Sun, 08 Nov 2026 09:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_the_news_fallback_really_parses_the_rss_feed(monkeypatch):
    """Regression: `ET` was never imported, so this path raised NameError (swallowed) on every call."""
    import urllib.request
    seen = []

    def fake_open(req, timeout=5):
        url = getattr(req, "full_url", req)
        seen.append(url)
        return FakeResponse(RSS if "news.google.com" in url else '{"query": {"search": []}}')
    monkeypatch.setattr(urllib.request, "urlopen", fake_open)
    out = SearchService("http://searx.invalid")._search_duckduckgo_fallback("artemis", max_results=5)
    assert [r["title"] for r in out] == ["NASA delays Artemis III", "Orion capsule tested"]
    assert out[0]["url"] == "https://news.example/a" and out[0]["source"] == "Google Live News RSS"


BRAVE = json.dumps({"web": {"results": [{"title": "Webb finds <b>new</b> galaxy", "url": "https://sci.example/webb", "description": "A <strong>distant</strong> galaxy.", "age": "2 days ago"},
                                          {"title": "Second", "url": "https://sci.example/2", "description": "More."}]}})
TAVILY = json.dumps({"results": [{"title": "Webb update", "url": "https://t.example/1", "content": "Webb observed a galaxy. " * 40, "score": 0.91, "published_date": "2026-11-08"}]})


def keyed(monkeypatch, response, seen):
    import urllib.request

    def fake_open(req, timeout=5):
        seen.append(req)
        if isinstance(response, Exception):
            raise response
        return FakeResponse(response)
    monkeypatch.setattr(urllib.request, "urlopen", fake_open)


def test_without_a_key_no_paid_service_is_ever_contacted(svc, monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    seen = []
    keyed(monkeypatch, BRAVE, seen)
    assert svc._search_api("webb", 5) == [] and seen == []


def test_brave_results_are_read_from_its_documented_format_and_the_key_goes_in_a_header(svc, monkeypatch):
    monkeypatch.setenv("BRAVE_API_KEY", "brave-secret")
    seen = []
    keyed(monkeypatch, BRAVE, seen)
    out = svc._search_api("webb telescope", 5)
    assert [r["url"] for r in out] == ["https://sci.example/webb", "https://sci.example/2"]
    assert out[0]["snippet"] == "A distant galaxy." and out[0]["title"] == "Webb finds <b>new</b> galaxy" and out[0]["source"] == "Brave Search API"
    req = seen[0]
    assert req.get_header("X-subscription-token") == "brave-secret" and "brave-secret" not in req.full_url
    assert "q=webb+telescope" in req.full_url and "count=5" in req.full_url


def test_tavily_is_used_when_only_its_key_is_set(svc, monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.setenv("TAVILY_API_KEY", "tav-secret")
    seen = []
    keyed(monkeypatch, TAVILY, seen)
    out = svc._search_api("webb", 3)
    assert out[0]["url"] == "https://t.example/1" and len(out[0]["snippet"]) <= 400 and out[0]["source"] == "Tavily"
    req = seen[0]
    assert req.get_header("Authorization") == "Bearer tav-secret" and json.loads(req.data) == {"query": "webb", "max_results": 3}


def test_a_failing_provider_falls_back_to_the_free_engines_and_never_leaks_its_key(svc, monkeypatch, caplog):
    import logging
    monkeypatch.setenv("BRAVE_API_KEY", "brave-secret")
    keyed(monkeypatch, OSError("could not reach https://api.search.brave.com?token=brave-secret"), [])
    with caplog.at_level(logging.WARNING):
        out = svc.search("hit one")                           # the API fails, so the (fake) SearXNG engine answers
    assert [r["source"] for r in out] == ["test"] * 3
    assert "brave-secret" not in caplog.text and "OSError" in caplog.text


def test_a_keyed_answer_is_used_and_cached(svc, monkeypatch):
    monkeypatch.setenv("BRAVE_API_KEY", "k")
    seen = []
    keyed(monkeypatch, BRAVE, seen)
    first, second = svc.search("webb telescope"), svc.search("webb telescope")
    assert first == second and len(seen) == 1 and svc.calls == {"searx": 0, "fallback": 0}


@pytest.mark.asyncio
async def test_nothing_found_stays_nothing_found(svc):
    assert await svc.multi_query_search("zzz", max_results_per_query=4) == []
