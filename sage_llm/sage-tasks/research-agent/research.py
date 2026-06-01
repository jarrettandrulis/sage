"""
Research tools for LLM agents on the Sage cluster.

Zero-dependency (stdlib only). Provides four tools:
  - web_search(query) — via SearXNG (self-hosted or public instance)
  - wikipedia(topic)  — via Wikipedia REST API
  - duckduckgo(query) — via DuckDuckGo Instant Answer API
  - fetch_url(url)    — download + strip HTML to plain text

Configure via env vars:
  SEARXNG_URL   — URL of a self-hosted SearXNG instance. If unset or
                  unreachable, falls back to a list of public instances.
  USER_AGENT    — default "Sage-Research/1.0"
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

SEARXNG_URL = os.environ.get("SEARXNG_URL", "").rstrip("/")
USER_AGENT = os.environ.get("USER_AGENT", "Sage-Research/1.0")
# Browser-like UA for fetching web pages (many sites block non-browser agents)
BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"

# Public SearXNG instances used as fallbacks if no private one is configured
# or if the private one is unreachable. These come and go, so we try several.
PUBLIC_SEARXNG = [
    "https://searx.be",
    "https://search.inetol.net",
    "https://paulgo.io",
    "https://priv.au",
]


def _http_json(url: str, timeout: float = 10.0) -> object:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _http_text(url: str, timeout: float = 15.0, ua: str = None) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": ua or USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    # Try declared encoding, fall back to utf-8
    ct = resp.headers.get("Content-Type", "")
    m = re.search(r"charset=([a-zA-Z0-9\-_]+)", ct)
    enc = m.group(1).lower() if m else "utf-8"
    try:
        return raw.decode(enc, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _http_text_with_redirects(url: str, timeout: float = 15.0, max_hops: int = 6, ua: str = None) -> str:
    """Fetch text, manually following redirects (including 308 which urllib
    doesn't handle by default)."""
    current = url
    for _ in range(max_hops):
        req = urllib.request.Request(current, headers={"User-Agent": ua or USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            ct = resp.headers.get("Content-Type", "")
            m = re.search(r"charset=([a-zA-Z0-9\-_]+)", ct)
            enc = m.group(1).lower() if m else "utf-8"
            try:
                return raw.decode(enc, errors="replace")
            except LookupError:
                return raw.decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308):
                loc = e.headers.get("Location")
                if not loc:
                    raise
                current = urllib.parse.urljoin(current, loc)
                continue
            raise
    raise RuntimeError(f"Too many redirects fetching {url}")


# --- web_search via SearXNG ---

def web_search(query: str, num_results: int = 5) -> list[dict]:
    """Search the web via SearXNG. Returns a list of {title, url, snippet, engine}."""
    num_results = int(num_results)  # coerce string args from LLMs
    candidates = []
    if SEARXNG_URL:
        candidates.append(SEARXNG_URL)
    candidates.extend(PUBLIC_SEARXNG)

    qs = urllib.parse.urlencode(
        {"q": query, "format": "json", "safesearch": "0", "language": "en"}
    )

    last_err: str | None = None
    for base in candidates:
        try:
            data = _http_json(f"{base}/search?{qs}", timeout=8)
        except Exception as e:
            last_err = f"{base}: {e}"
            continue

        if not isinstance(data, dict):
            last_err = f"{base}: unexpected response shape"
            continue

        results = data.get("results", [])
        if not results and data.get("number_of_results", 0) == 0:
            last_err = f"{base}: zero results"
            continue

        out = []
        for r in results[:num_results]:
            out.append(
                {
                    "title": r.get("title", "").strip(),
                    "url": r.get("url", ""),
                    "snippet": (r.get("content") or "").strip(),
                    "engine": r.get("engine", ""),
                }
            )
        return out

    return [{"error": f"All SearXNG instances failed. Last: {last_err}"}]


# --- wikipedia ---

def wikipedia(topic: str, sentences: int = 5) -> dict:
    """Get a Wikipedia article summary. Returns {title, summary, url} or {error}."""
    sentences = int(sentences)
    # First try the REST summary endpoint (clean, fast)
    title_path = urllib.parse.quote(topic.replace(" ", "_"))
    try:
        data = _http_json(
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{title_path}",
            timeout=8,
        )
        extract = data.get("extract", "") or ""
        # Optionally trim to N sentences
        if sentences and extract:
            parts = re.split(r"(?<=[.!?])\s+", extract)
            extract = " ".join(parts[:sentences])
        return {
            "title": data.get("title", topic),
            "summary": extract,
            "url": (data.get("content_urls") or {})
            .get("desktop", {})
            .get("page", f"https://en.wikipedia.org/wiki/{title_path}"),
        }
    except urllib.error.HTTPError as e:
        if e.code == 404:
            # Fall back to search to suggest a correction
            return _wikipedia_search(topic)
        return {"error": f"Wikipedia HTTP {e.code}: {e.reason}"}
    except Exception as e:
        return {"error": f"Wikipedia failed: {e}"}


def _wikipedia_search(query: str) -> dict:
    qs = urllib.parse.urlencode(
        {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "format": "json",
            "srlimit": 3,
        }
    )
    try:
        data = _http_json(f"https://en.wikipedia.org/w/api.php?{qs}", timeout=8)
        hits = data.get("query", {}).get("search", [])
        suggestions = [h.get("title", "") for h in hits]
        return {
            "error": f"No article found for '{query}'",
            "suggestions": suggestions,
        }
    except Exception as e:
        return {"error": f"Wikipedia search failed: {e}"}


# --- duckduckgo ---

def duckduckgo(query: str) -> dict:
    """Get a DuckDuckGo instant answer. Best for definitions, simple facts."""
    qs = urllib.parse.urlencode(
        {
            "q": query,
            "format": "json",
            "no_html": "1",
            "skip_disambig": "1",
            "t": "sage-research",
        }
    )
    try:
        data = _http_json(f"https://api.duckduckgo.com/?{qs}", timeout=8)
    except Exception as e:
        return {"error": f"DuckDuckGo failed: {e}"}

    abstract = data.get("AbstractText", "") or ""
    answer = data.get("Answer", "") or ""
    definition = data.get("Definition", "") or ""
    related = []
    for r in data.get("RelatedTopics", [])[:5]:
        if isinstance(r, dict) and r.get("Text"):
            related.append(r["Text"])

    if not (abstract or answer or definition or related):
        return {"error": f"No instant answer for '{query}'"}

    return {
        "heading": data.get("Heading", ""),
        "abstract": abstract,
        "answer": answer,
        "definition": definition,
        "related": related,
        "url": data.get("AbstractURL", ""),
    }


# --- fetch_url ---

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.S | re.I)
_WHITESPACE_RE = re.compile(r"\s+")


def fetch_url(url: str, max_chars: int = 4000) -> dict:
    """Fetch a URL and return stripped plain text. Returns {url, title, text} or {error}."""
    max_chars = int(max_chars)
    # Basic URL safety: allow only http/https
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return {"error": f"Only http(s) URLs allowed, got: {parsed.scheme}"}

    try:
        html = _http_text_with_redirects(url, timeout=15, ua=BROWSER_UA)
    except Exception as e:
        return {"error": f"Fetch failed: {e}"}

    # Extract title
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    title = title_match.group(1).strip() if title_match else ""
    title = _TAG_RE.sub("", title)

    # Strip scripts/styles, then all tags
    text = _SCRIPT_RE.sub(" ", html)
    text = _TAG_RE.sub(" ", text)
    # Decode common HTML entities
    text = (
        text.replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&nbsp;", " ")
    )
    text = _WHITESPACE_RE.sub(" ", text).strip()

    return {
        "url": url,
        "title": title,
        "text": text[:max_chars],
        "truncated": len(text) > max_chars,
    }


# --- Tool registry for the agent loop ---

TOOLS = {
    "web_search": {
        "fn": web_search,
        "description": "Search the web via SearXNG. Use for current events, general queries, or to find URLs to fetch.",
        "args": {"query": "search query", "num_results": "optional int, default 5"},
    },
    "wikipedia": {
        "fn": wikipedia,
        "description": "Look up a Wikipedia article summary. Best for established facts, people, places, concepts.",
        "args": {"topic": "article title", "sentences": "optional int, default 5"},
    },
    "duckduckgo": {
        "fn": duckduckgo,
        "description": "DuckDuckGo instant answer. Best for definitions, simple facts, calculations.",
        "args": {"query": "the question"},
    },
    "fetch_url": {
        "fn": fetch_url,
        "description": "Fetch a URL and return its plain text (first ~4000 chars). Use after web_search to read a specific result.",
        "args": {"url": "absolute http(s) URL", "max_chars": "optional int, default 4000"},
    },
}


def run_tool(name: str, args: dict) -> object:
    """Dispatch a tool call by name. Returns the tool's result dict or an error dict."""
    tool = TOOLS.get(name)
    if not tool:
        return {"error": f"Unknown tool '{name}'. Available: {list(TOOLS.keys())}"}
    try:
        return tool["fn"](**args)
    except TypeError as e:
        return {"error": f"Bad arguments for {name}: {e}"}
    except Exception as e:
        return {"error": f"{name} raised: {e}"}


if __name__ == "__main__":
    # Quick CLI smoke test: python research.py <tool> <query>
    import sys

    if len(sys.argv) < 3:
        print("Usage: python research.py <web_search|wikipedia|duckduckgo|fetch_url> <query>")
        print("Available tools:")
        for name, meta in TOOLS.items():
            print(f"  {name}: {meta['description']}")
        sys.exit(0)

    tool_name = sys.argv[1]
    arg = " ".join(sys.argv[2:])
    key = "url" if tool_name == "fetch_url" else ("topic" if tool_name == "wikipedia" else "query")
    result = run_tool(tool_name, {key: arg})
    print(json.dumps(result, indent=2, default=str))
