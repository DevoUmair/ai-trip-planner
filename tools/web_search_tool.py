"""Web search (Tavily). Output is sanitised here, at the trust boundary, before any LLM sees it."""
from __future__ import annotations

import httpx

from config.settings import Settings
from security.injection import sanitize_untrusted
from tools.resilience import TTLCache, retry

_cache = TTLCache(ttl=900)


def make_web_search(settings: Settings):
    @retry(times=2, exceptions=(httpx.HTTPError,))
    def _call(query: str) -> list[dict]:
        r = httpx.post("https://api.tavily.com/search", timeout=20,
                       headers={"Authorization": f"Bearer {settings.tavily_api_key}"},
                       json={"query": query[:300], "max_results": 5, "search_depth": "basic"})
        r.raise_for_status()
        return r.json().get("results", [])

    def web_search(query: str) -> list[dict]:
        """-> [{title, url, content}] with content sanitised; [] if no key / on failure."""
        if not settings.tavily_api_key:
            return []
        if (hit := _cache.get(query)) is not None:
            return hit
        try:
            raw = _call(query)
        except Exception:
            return []
        out = [{"title": sanitize_untrusted(x.get("title", ""), 120),
                "url": x.get("url", "") if str(x.get("url", "")).startswith("https://") else "",
                "content": sanitize_untrusted(x.get("content", ""), 600)} for x in raw]
        _cache.set(query, out)
        return out

    return web_search
