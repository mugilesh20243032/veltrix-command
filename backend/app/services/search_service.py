import os
import urllib.request
import urllib.parse
import json
import re
import time
import xml.etree.ElementTree as ET     # was used by the Google News RSS fallback but never imported, so that path always failed silently
import logging
from typing import Dict, Any, List, Optional
from backend.app.config import settings

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 600.0


def _user_agent() -> str:
    """An honest client name (HTTP_USER_AGENT when set, with contact details, as Wikipedia's policy asks); never a browser disguise."""
    return os.environ.get("HTTP_USER_AGENT", "").strip() or "VELTRIX/1.0 (open-source research assistant)"

VARIANT_GAP_SECONDS = 0.6


class SearchService:
    """
    Unified Open-Source Search Gateway.
    Primary metasearch backend: SearXNG (self-hosted container, no API key, no account).
    Fallbacks, also free and keyless: Google News RSS and the Wikipedia API.
    Normalizes search results into standardized schema:
    [
      {
        "title": str,
        "url": str,
        "snippet": str,
        "source": str,
        "published_date": Optional[str],
        "score": float
      }
    ]
    """
    def __init__(self, searxng_url: Optional[str] = None):
        self.searxng_url = (searxng_url or settings.SEARXNG_URL).rstrip("/")
        # Free search engines throttle or CAPTCHA a client that repeats itself, so identical searches are answered from here.
        self._cache: Dict[tuple, tuple] = {}

    def search(
        self,
        query: str,
        category: str = "general",
        max_results: int = 10,
        time_range: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Executes search across SearXNG categories ('general', 'news', 'science', 'images', 'videos').
        Falls back seamlessly to DuckDuckGo if SearXNG is unreachable.
        """
        key = (category, " ".join(query.lower().split()), max_results, time_range)
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached[0] < CACHE_TTL_SECONDS:
            return [dict(r) for r in cached[1]]

        results = self._search_searxng(query, category=category, max_results=max_results, time_range=time_range)
        if not results:
            logger.info("[SEARCH GATEWAY] SearXNG returned nothing; utilizing the news/Wikipedia fallback.")
            results = self._search_duckduckgo_fallback(query, max_results=max_results)
        if results:                                   # only real results are remembered; an empty answer is retried next time
            self._cache[key] = (time.monotonic(), [dict(r) for r in results])
            if len(self._cache) > 200:
                self._cache.pop(next(iter(self._cache)))
        return results

    async def multi_query_search(
        self,
        query: str,
        category: str = "general",
        max_results_per_query: int = 4
    ) -> List[Dict[str, Any]]:
        """
        Executes 3 paraphrased search queries in parallel for comprehensive information retrieval.
        Deduplicates results by URL and title.
        """
        import asyncio
        from datetime import datetime

        current_year = datetime.now().year
        clean_q = re.sub(r'^(yeah|so|actually|can you|tell me|find|search)\s+', '', query, flags=re.IGNORECASE).strip()

        variations = [
            clean_q,
            f"latest {clean_q} {current_year} release notes",
            f"new {clean_q} news announcements overview"
        ]

        logger.info(f"[SEARCH GATEWAY] Executing 3 parallel paraphrased web searches: {variations}")

        # One variant at a time with a short gap, stopping as soon as there is enough. Firing all three at once is what
        # gets a home IP rate-limited by the free engines.
        combined: List[Dict[str, Any]] = []
        seen_urls = set()
        seen_titles = set()
        loop = asyncio.get_running_loop()
        for n, variant in enumerate(variations):
            if n:
                await asyncio.sleep(VARIANT_GAP_SECONDS)
            try:
                found = await loop.run_in_executor(None, self.search, variant, category, max_results_per_query, None)
            except Exception as exc:  # noqa: BLE001
                logger.debug(f"[SEARCH GATEWAY] variant failed: {exc}")
                continue
            for item in found:
                url = item.get("url", "").strip().lower()
                title = item.get("title", "").strip().lower()
                if url and url not in seen_urls and title not in seen_titles:
                    seen_urls.add(url)
                    seen_titles.add(title)
                    combined.append(item)
            if len(combined) >= 2 * max_results_per_query:
                break

        return combined[:10]

    def _search_searxng(
        self,
        query: str,
        category: str = "general",
        max_results: int = 10,
        time_range: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """SearXNG JSON API call."""
        params = {
            "q": query,
            "format": "json",
            "categories": category if category != "science" else "science",
            "language": "en"
        }
        if time_range:
            params["time_range"] = time_range

        url = f"{self.searxng_url}/search?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={"User-Agent": _user_agent()})

        try:
            with urllib.request.urlopen(req, timeout=6) as response:
                if response.status == 200:
                    data = json.loads(response.read().decode("utf-8"))
                    raw_results = data.get("results", [])
                    
                    normalized = []
                    for idx, item in enumerate(raw_results[:max_results]):
                        normalized.append({
                            "title": item.get("title", ""),
                            "url": item.get("url", ""),
                            "snippet": item.get("content", item.get("snippet", "")),
                            "source": item.get("engine", "SearXNG"),
                            "published_date": item.get("publishedDate"),
                            "score": item.get("score", round(1.0 - (idx * 0.05), 2))
                        })
                    return normalized
        except Exception as e:
            logger.debug(f"SearXNG search error: {e}")

        return []

    def _search_duckduckgo_fallback(self, query: str, max_results: int = 10) -> List[Dict[str, Any]]:
        """Open-Source Web Search Gateway using Google News RSS & Wikipedia API."""
        results = []
        
        # 1. Google News RSS Live Web Search
        try:
            encoded_q = urllib.parse.quote(query)
            url = f"https://news.google.com/rss/search?q={encoded_q}&hl=en-US&gl=US&ceid=US:en"
            headers = {"User-Agent": _user_agent()}
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as resp:
                xml_text = resp.read().decode('utf-8', errors='ignore')
                root = ET.fromstring(xml_text)
                items = root.findall('.//item')
                for idx, item in enumerate(items[:max_results]):
                    title = item.find('title').text if item.find('title') is not None else ""
                    link = item.find('link').text if item.find('link') is not None else ""
                    pub_date = item.find('pubDate').text if item.find('pubDate') is not None else ""
                    if title:
                        results.append({
                            "title": title,
                            "url": link,
                            "snippet": f"Real-time news report ({pub_date}): {title}",
                            "source": "Google Live News RSS",
                            "published_date": pub_date,
                            "score": round(1.0 - (idx * 0.05), 2)
                        })
        except Exception as e:
            logger.debug(f"Google News RSS search error: {e}")

        # 2. Wikipedia Knowledge API Search
        if len(results) < max_results:
            try:
                wiki_url = f"https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={urllib.parse.quote(query)}&format=json"
                req_wiki = urllib.request.Request(wiki_url, headers={"User-Agent": _user_agent()})
                with urllib.request.urlopen(req_wiki, timeout=5) as resp_wiki:
                    data = json.loads(resp_wiki.read().decode('utf-8'))
                    search_items = data.get("query", {}).get("search", [])
                    for idx, item in enumerate(search_items[:3]):
                        title = item.get("title", "")
                        snippet = re.sub(r'<[^>]+>', '', item.get("snippet", ""))
                        if title:
                            results.append({
                                "title": f"Wikipedia: {title}",
                                "url": f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title)}",
                                "snippet": snippet,
                                "source": "Wikipedia Knowledge Base",
                                "published_date": None,
                                "score": 0.8
                            })
            except Exception as e:
                logger.debug(f"Wikipedia search error: {e}")

        if results:
            return results

        return []   # nothing found is reported as nothing found, never as a made-up result

global_search_service = SearchService()
