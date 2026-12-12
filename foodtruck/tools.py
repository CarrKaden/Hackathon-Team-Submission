"""Tavily tools shared by every feature, plus the feature registry.

A feature is a module in foodtruck/features/ that exposes:
    TOOL: dict              # an Anthropic tool definition (name, description, input_schema)
    run(args, ctx) -> dict  # does the work; ctx has "tavily" (TavilyClient) and "profile" (dict)
Add it to FEATURES in foodtruck/features/__init__.py and the agent picks it up.
"""

from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager

from tavily import TavilyClient

from foodtruck import cards
from foodtruck.features import FEATURES

BASE_TOOLS = [
    {
        "name": "tavily_search",
        "description": (
            "Search the live web for current facts: Austin events, city rules, news, weather. "
            "Supports recency and domain filters."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Focused search query."},
                "time_range": {
                    "type": "string",
                    "enum": ["day", "week", "month", "year"],
                    "description": "Optional recency filter.",
                },
                "include_domains": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional domains to restrict to, e.g. austintexas.gov.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "tavily_extract",
        "description": (
            "Read specific URLs (max 5) and return only the passages relevant to `query`. "
            "Use only when a search snippet is missing a key detail (address, date, vendor signup)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "urls": {"type": "array", "items": {"type": "string"}},
                "query": {"type": "string", "description": "What you need from the page."},
            },
            "required": ["urls", "query"],
        },
    },
]


def compact(results: dict, max_chars: int = 700) -> list[dict]:
    """Keep only what Claude needs from a Tavily search response."""
    return [
        {
            "title": r.get("title"),
            "url": r.get("url"),
            "content": (r.get("content") or "")[:max_chars],
        }
        for r in results.get("results", [])
    ]


# In-memory cache: the same search within its TTL costs 0 credits and ~0 seconds.
# Events and closures don't change minute to minute, so many owners asking about
# "this weekend" share one set of searches.
_CACHE: dict[str, tuple[float, list[dict]]] = {}
_LOCK = threading.Lock()
STATS = {"searches": 0, "cache_hits": 0, "credits": 0}
CREDITS = {"advanced": 2, "basic": 1, "fast": 1, "ultra-fast": 1}


@contextmanager
def step(ctx: dict, step_id: str, label: str, detail: str = ""):
    """Show one lookup as a line of live progress in the app. Call the yielded function with the results."""
    emit = ctx.get("emit") or (lambda event: None)
    event = {"type": "step", "id": step_id, "label": label, "detail": detail}
    outcome = {"count": 0, "failed": True}

    def found(results: list[dict]) -> None:
        outcome["count"] = sum("error" not in r for r in results)
        outcome["failed"] = any("error" in r for r in results)

    emit({**event, "status": "running"})
    try:
        yield found
    finally:
        emit({**event, "status": "failed" if outcome["failed"] else "done", "count": outcome["count"]})


def search(tavily: TavilyClient, query: str, ttl_seconds: int = 3 * 3600, max_chars: int = 700, **kwargs) -> list[dict]:
    kwargs.setdefault("search_depth", "advanced")
    kwargs.setdefault("max_results", 5)
    kwargs.setdefault("country", "united states")
    if kwargs["search_depth"] in ("advanced", "fast"):
        kwargs.setdefault("chunks_per_source", 2)  # fewer, more relevant snippets = fewer Claude tokens
    key = json.dumps({"q": query, "chars": max_chars, **kwargs}, sort_keys=True)
    now = time.time()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and now - hit[0] < ttl_seconds:
            STATS["cache_hits"] += 1
            return hit[1]
    results = compact(tavily.search(query=query, **kwargs), max_chars)
    with _LOCK:
        _CACHE[key] = (now, results)
        STATS["searches"] += 1
        STATS["credits"] += CREDITS.get(kwargs["search_depth"], 1)
    return results


def all_tools() -> list[dict]:
    return BASE_TOOLS + [f.TOOL for f in FEATURES] + [cards.TOOL]


def run_tool(name: str, args: dict, ctx: dict) -> dict | list:
    tavily: TavilyClient = ctx["tavily"]
    if name == "tavily_search":
        kwargs = {k: args[k] for k in ("time_range", "include_domains") if args.get(k)}
        with step(ctx, f"search:{args['query']}", "search", detail=args["query"]) as found:
            results = search(tavily, args["query"], **kwargs)
            found(results)
        return results
    if name == "tavily_extract":
        urls = args["urls"][:5]
        # query + chunks_per_source returns only the relevant passages, not whole pages
        with step(ctx, f"read:{urls}", "read") as found:
            out = tavily.extract(urls=urls, query=args.get("query") or "food truck event details", chunks_per_source=3)
            found(out.get("results", []))
        with _LOCK:
            STATS["credits"] += max(1, (len(urls) + 4) // 5)
        return [
            {"url": r.get("url"), "content": (r.get("raw_content") or "")[:2000]}
            for r in out.get("results", [])
        ]
    for feature in FEATURES:
        if feature.TOOL["name"] == name:
            return feature.run(args, ctx)
    return {"error": f"Unknown tool: {name}"}
