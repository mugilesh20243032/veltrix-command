import re
import urllib.request
import urllib.parse
import json
import xml.etree.ElementTree as ET
import logging
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

_FILLER = {"find", "search", "look", "get", "show", "give", "me", "please", "recent", "latest", "new", "newest", "papers", "paper", "arxiv",
           "research", "studies", "study", "articles", "article", "publications", "on", "about", "for", "the", "a", "an", "of", "any", "some",
           "can", "you", "i", "want", "need", "to", "and", "in", "with", "literature", "survey", "write", "short", "note"}


def topic_of(request: str) -> str:
    """The subject of a request: 'Find recent arXiv papers on mixture of experts models' -> 'mixture experts models'."""
    words = [w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-+.]*", request or "") if w.lower() not in _FILLER]
    return " ".join(words) or (request or "").strip()


class AcademicService:
    """
    Unified Academic & Scientific Research Gateway.
    Aggregates open research papers from ArXiv, OpenAlex, Semantic Scholar, and SearXNG.
    Deduplicates, ranks, and normalizes findings into standard schema:
    [
      {
        "title": str,
        "authors": List[str],
        "abstract": str,
        "url": str,
        "doi": Optional[str],
        "published": str,
        "source": str,
        "citation_count": int
      }
    ]
    """
    def search_academic(self, query: str, max_results: int = 5) -> List[Dict[str, Any]]:
        """Searches academic repositories (ArXiv + OpenAlex) and returns deduplicated research paper metadata."""
        query = topic_of(query)
        arxiv_results = self._search_arxiv(query, max_results=max_results)
        openalex_results = self._search_openalex(query, max_results=max_results)

        combined = arxiv_results + openalex_results

        # Deduplicate papers by lowercased title
        seen = set()
        deduped = []
        for paper in combined:
            title_norm = paper["title"].lower().strip()
            if title_norm not in seen and len(title_norm) > 5:
                seen.add(title_norm)
                deduped.append(paper)

        deduped.sort(key=lambda x: x.get("citation_count", 0), reverse=True)
        return deduped[:max_results]

    def _search_arxiv(self, query: str, max_results: int = 5) -> List[Dict[str, Any]]:
        """Queries ArXiv XML API."""
        try:
            # arXiv's `all:` field takes ONE term; a sentence would silently search only its first word. Require each key term.
            terms = [w for w in query.split() if len(w) > 2][:4] or [query]
            search = "+AND+".join("all:" + urllib.parse.quote(w) for w in terms)
            url = f"http://export.arxiv.org/api/query?search_query={search}&start=0&max_results={max_results}"
            req = urllib.request.Request(url, headers={"User-Agent": "VELTRIX AI Corp Academic Bot"})

            with urllib.request.urlopen(req, timeout=8) as response:
                xml_data = response.read().decode("utf-8")

            root = ET.fromstring(xml_data)
            ns = {"atom": "http://www.w3.org/2005/Atom"}

            papers = []
            for entry in root.findall("atom:entry", ns):
                title = entry.find("atom:title", ns).text.strip().replace("\n", " ")
                summary = entry.find("atom:summary", ns).text.strip().replace("\n", " ")
                published = entry.find("atom:published", ns).text[:10] if entry.find("atom:published", ns) is not None else ""
                paper_id = entry.find("atom:id", ns).text if entry.find("atom:id", ns) is not None else ""

                authors = []
                for author in entry.findall("atom:author", ns):
                    name_elem = author.find("atom:name", ns)
                    if name_elem is not None:
                        authors.append(name_elem.text)

                papers.append({
                    "title": title,
                    "authors": authors[:3],
                    "abstract": summary[:600],
                    "url": paper_id,
                    "doi": None,
                    "published": published,
                    "source": "ArXiv Academic Open API",
                    "citation_count": 0
                })

            return papers
        except Exception as e:
            logger.debug(f"ArXiv search error: {e}")
            return []

    def _search_openalex(self, query: str, max_results: int = 5) -> List[Dict[str, Any]]:
        """Queries OpenAlex Open Science API."""
        try:
            encoded = urllib.parse.quote(query)
            url = f"https://api.openalex.org/works?search={encoded}&per_page={max_results}"
            req = urllib.request.Request(url, headers={"User-Agent": "VELTRIX AI Corp Academic Bot"})

            with urllib.request.urlopen(req, timeout=8) as response:
                if response.status == 200:
                    data = json.loads(response.read().decode("utf-8"))
                    results = data.get("results", [])
                    
                    papers = []
                    for work in results:
                        title = work.get("title", "")
                        if not title:
                            continue

                        authors = [a.get("author", {}).get("display_name", "") for a in work.get("authorships", []) if a.get("author")]
                        published = str(work.get("publication_year", ""))
                        doi = work.get("doi")
                        url = doi or work.get("id", "")
                        citations = work.get("cited_by_count", 0)

                        papers.append({
                            "title": title,
                            "authors": authors[:3],
                            "abstract": f"Academic publication from {published}. Cited by {citations} papers across scientific literature.",
                            "url": url,
                            "doi": doi,
                            "published": published,
                            "source": "OpenAlex Science",
                            "citation_count": citations
                        })
                    return papers
        except Exception as e:
            logger.debug(f"OpenAlex search error: {e}")
            return []

global_academic_service = AcademicService()
