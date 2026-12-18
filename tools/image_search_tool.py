"""Openly licensed destination photos. This never generates or scrapes images.

Providers (tried in order, first usable photo wins):
  1. Wikimedia Commons: no API key needed. Only CC0 / CC BY / CC BY-SA / public-domain files are accepted.
  2. Pexels: optional, only if PEXELS_API_KEY is set (Pexels has paused new keys).

Every result carries photographer, licence and source links, which the UI must display (CC BY / BY-SA require
attribution). Image/page URLs are validated against provider hosts so a tampered response can't inject arbitrary URLs
into the page. Only place names are ever sent to a provider: no user data.
"""
from __future__ import annotations

import html
import logging
import re
from urllib.parse import urlparse

import httpx

from config.settings import Settings
from security.injection import sanitize_untrusted
from tools.resilience import TTLCache, retry

log = logging.getLogger("travel.tools.images")

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
PEXELS_SEARCH = "https://api.pexels.com/v1/search"
COMMONS = {"provider": "Wikimedia Commons", "provider_url": "https://commons.wikimedia.org"}
PEXELS = {"provider": "Pexels", "provider_url": "https://www.pexels.com"}
COMMONS_IMG_HOSTS = ("thumb.wikimedia.org", "upload.wikimedia.org")
PEXELS_IMG_HOST = "images.pexels.com"
MIN_WIDTH = 1000
_cache = TTLCache(ttl=24 * 3600, max_items=512)     # photos for a place rarely change; also spares provider quotas

# Files that are not travel photos (maps, logos, scans...) or are people-centred.
_SKIP_TITLE = re.compile(r"\b(map|logo|flag|diagram|coat of arms|emblem|icon|chart|plan|poster|stamp|banknote|coin|"
                         r"portrait|signature|locator|panorama of the)\b", re.I)
_LICENSE_OK = re.compile(r"^(cc0|cc[ -]by(?:[ -]sa)?\b|public domain|pd\b)", re.I)
_LICENSE_BAD = re.compile(r"\b(nc|nd)\b|non-?commercial|no[ -]?deriv|fair use|copyrighted", re.I)
_TAGS = re.compile(r"<[^>]+>")


def _clean_query(q: str) -> str:
    q = re.sub(r"[^\w\s,\-']", " ", q or "")
    return re.sub(r"\s+", " ", q).strip()[:80]


def _host_ok(url: str | None, exact=None, suffix: str | None = None) -> bool:
    try:
        u = urlparse(url or "")
    except ValueError:
        return False
    h = (u.hostname or "").lower()
    exact = (exact,) if isinstance(exact, str) else (exact or ())
    return u.scheme == "https" and (h in exact or bool(suffix and (h == suffix or h.endswith("." + suffix))))


def _text(value: str | None, limit: int) -> str:
    """Commons metadata is HTML: strip tags/entities, then sanitise as untrusted text."""
    return sanitize_untrusted(html.unescape(_TAGS.sub("", value or "")).strip(), limit)


def _meta(m: dict, key: str) -> str:
    return ((m.get(key) or {}).get("value") or "") if isinstance(m.get(key), dict) else ""


def parse_commons(page: dict) -> dict | None:
    """Commons page object -> the small, validated dict the UI renders. None if unsuitable or not clearly free."""
    ii = (page.get("imageinfo") or [None])[0]
    if not ii or ii.get("mime") != "image/jpeg":
        return None
    w, h = ii.get("width") or 0, ii.get("height") or 0
    if w < MIN_WIDTH or w < h * 1.15:                       # big enough and landscape
        return None
    title = str(page.get("title") or "")
    if _SKIP_TITLE.search(title):
        return None
    m = ii.get("extmetadata") or {}
    if _meta(m, "Restrictions").strip() or _meta(m, "NonFree").strip().lower() in ("true", "1", "yes"):
        return None
    licence = _text(_meta(m, "LicenseShortName"), 40)
    if not _LICENSE_OK.match(licence) or _LICENSE_BAD.search(licence):
        return None
    url = ii.get("thumburl") or ii.get("url")
    page_url = ii.get("descriptionurl")
    if not _host_ok(url, exact=COMMONS_IMG_HOSTS) or not _host_ok(page_url, exact="commons.wikimedia.org"):
        return None
    lic_url = _meta(m, "LicenseUrl")
    name = re.sub(r"^File:|\.\w+$", "", title)
    return {
        "url": url,
        "thumb": url,
        "alt": _text(_meta(m, "ImageDescription"), 140) or sanitize_untrusted(name, 140),
        "credit": _text(_meta(m, "Artist"), 60) or "Wikimedia Commons contributor",
        "credit_url": page_url,                              # the file page lists the author and licence
        "page_url": page_url,
        "license": licence,
        "license_url": lic_url if _host_ok(lic_url, suffix="creativecommons.org") else page_url,
        **COMMONS,
    }


def parse_pexels(p: dict) -> dict | None:
    """Pexels photo object -> the same validated shape. None if anything looks wrong."""
    src = p.get("src") or {}
    url = src.get("landscape") or src.get("large")
    if not _host_ok(url, exact=PEXELS_IMG_HOST):
        return None
    credit_url, page_url = p.get("photographer_url"), p.get("url")
    return {
        "url": url,
        "thumb": src.get("medium") if _host_ok(src.get("medium"), exact=PEXELS_IMG_HOST) else url,
        "alt": sanitize_untrusted(p.get("alt") or "", 140),
        "credit": sanitize_untrusted(p.get("photographer") or "Pexels contributor", 60),
        "credit_url": credit_url if _host_ok(credit_url, suffix="pexels.com") else PEXELS["provider_url"],
        "page_url": page_url if _host_ok(page_url, suffix="pexels.com") else PEXELS["provider_url"],
        "license": "Pexels License",
        "license_url": "https://www.pexels.com/license/",
        **PEXELS,
    }


def _commons_provider(settings: Settings):
    headers = {"User-Agent": f"BelieveItAI/1.0 (+{settings.brand_url}; travel planner)"}

    @retry(times=1, exceptions=(httpx.TransportError,))
    def _call(query: str) -> list[dict]:
        r = httpx.get(COMMONS_API, timeout=15, headers=headers, params={
            "action": "query", "format": "json", "formatversion": 2, "generator": "search",
            "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": 12,
            "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 1200,
            "iiextmetadatafilter": "Artist|LicenseShortName|LicenseUrl|ImageDescription|Restrictions|NonFree"})
        r.raise_for_status()
        pages = (r.json().get("query") or {}).get("pages") or []
        return sorted(pages, key=lambda p: p.get("index", 99))      # keep Commons' relevance order

    def search(query: str) -> dict | None:
        # Commons needs every word to match, so "<place> <country>" often finds nothing. Retry with trailing words
        # dropped (only for 3+ word queries, so "Lahore Fort" never degrades to a vaguer "Lahore").
        words = query.split()
        for keep in dict.fromkeys([len(words), len(words) - 1, len(words) - 2]):
            if keep < 1 or (keep < len(words) and len(words) < 3):
                continue
            for page in _call(" ".join(words[:keep])):
                if parsed := parse_commons(page):
                    return parsed
        return None

    return search


def _pexels_provider(settings: Settings):
    @retry(times=1, exceptions=(httpx.TransportError,))     # retry network blips only, never 429/4xx
    def _call(query: str) -> list[dict]:
        r = httpx.get(PEXELS_SEARCH, timeout=12, headers={"Authorization": settings.pexels_api_key},
                      params={"query": query, "per_page": 3, "orientation": "landscape"})
        r.raise_for_status()
        return r.json().get("photos", [])

    def search(query: str) -> dict | None:
        for photo in _call(query):
            if parsed := parse_pexels(photo):
                return parsed
        return None

    return search


def make_image_search(settings: Settings):
    """-> image_search(query) -> dict | None, or None when images are disabled (IMAGES_ENABLED=false)."""
    if not settings.images_enabled:
        return None
    providers = [_commons_provider(settings)]
    if settings.pexels_api_key:
        providers.append(_pexels_provider(settings))

    def image_search(query: str) -> dict | None:
        q = _clean_query(query)
        if not q:
            return None
        if (hit := _cache.get(q.lower())) is not None:
            return hit or None
        failed = False
        for search in providers:
            try:
                if found := search(q):
                    _cache.set(q.lower(), found)
                    return found
            except Exception:
                failed = True
                log.info("image provider failed for %r", q)     # transient (429, network): try the next provider
        if not failed:
            _cache.set(q.lower(), {})                           # genuinely no usable photo: remember that
        return None

    return image_search
