"""Tavily tools shared by every feature, plus the feature registry.

A feature is a module in foodtruck/features/ that exposes:
    TOOL: dict              # an Anthropic tool definition (name, description, input_schema)
    run(args, ctx) -> dict  # does the work; ctx has "tavily" (TavilyClient) and "profile" (dict)
Add it to FEATURES in foodtruck/features/__init__.py and the agent picks it up.
"""

from __future__ import annotations

from tavily import TavilyClient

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
        "description": "Read the full content of specific URLs (max 5).",
        "input_schema": {
            "type": "object",
            "properties": {"urls": {"type": "array", "items": {"type": "string"}}},
            "required": ["urls"],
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


def search(tavily: TavilyClient, query: str, **kwargs) -> list[dict]:
    kwargs.setdefault("search_depth", "advanced")
    kwargs.setdefault("max_results", 5)
    return compact(tavily.search(query=query, **kwargs))


def all_tools() -> list[dict]:
    return BASE_TOOLS + [f.TOOL for f in FEATURES]


def run_tool(name: str, args: dict, ctx: dict) -> dict | list:
    tavily: TavilyClient = ctx["tavily"]
    if name == "tavily_search":
        kwargs = {k: args[k] for k in ("time_range", "include_domains") if args.get(k)}
        return search(tavily, args["query"], **kwargs)
    if name == "tavily_extract":
        urls = args["urls"][:5]
        out = tavily.extract(urls=urls)
        return [
            {"url": r.get("url"), "content": (r.get("raw_content") or "")[:4000]}
            for r in out.get("results", [])
        ]
    for feature in FEATURES:
        if feature.TOOL["name"] == name:
            return feature.run(args, ctx)
    return {"error": f"Unknown tool: {name}"}
