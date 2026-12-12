"""Shared Claude + Tavily loop.

Claude decides what to search, Tavily fetches live pages (through the SQLite cache),
and Claude returns JSON that matches the schema it is given. Every "source_urls"
list in the answer is filtered to URLs Tavily actually returned during this run,
so the app never shows a link Claude made up.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

from anthropic import Anthropic
from tavily import TavilyClient

import db

MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")

TOOLS = [
    {
        "name": "tavily_search",
        "description": "Search the live web. Use for election dates, ballots, candidates, votes and news.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Focused search query."},
                "include_domains": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of domains to restrict the search to.",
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

COMMON_RULES = """
Rules for every answer:
- Search before answering. Do not state dates, candidates, votes or positions from memory.
- Copy every source URL exactly from the search or extract results.
- Stay neutral. Report facts (dates, votes, offices, statements) without praise, criticism or adjectives \
about parties or people. Treat every party and candidate the same way.
- If sources do not show something, leave it out or say so. Never guess."""

_clients: dict = {}


def _client() -> Anthropic:
    if "claude" not in _clients:
        _clients["claude"] = Anthropic()
    return _clients["claude"]


def _tavily() -> TavilyClient:
    if "tavily" not in _clients:
        _clients["tavily"] = TavilyClient()
    return _clients["tavily"]


def _result_urls(result: dict) -> list[str]:
    return [r["url"] for r in result.get("results", []) if r.get("url")]


def _run_tool(name: str, args: dict) -> dict:
    """Run one Tavily tool through the cache. Errors go back to Claude instead of failing the run."""
    try:
        if name == "tavily_search":
            kwargs = {"query": args["query"], "max_results": 5, "search_depth": "advanced"}
            if args.get("include_domains"):
                kwargs["include_domains"] = sorted(args["include_domains"])
            return db.tavily_cached(name, kwargs, lambda: _tavily().search(**kwargs))
        if name == "tavily_extract":
            urls = args["urls"]
            urls = sorted([urls] if isinstance(urls, str) else urls[:5])
            return db.tavily_cached(name, {"urls": urls}, lambda: _tavily().extract(urls=urls))
        return {"error": f"Unknown tool: {name}"}
    except Exception as exc:
        return {"error": str(exc)}


def _filter_sources(value, allowed: set[str]):
    """Recursively drop URLs in any 'source_urls' list that Tavily did not return."""
    if isinstance(value, dict):
        return {
            k: [u for u in v if u in allowed] if k == "source_urls" and isinstance(v, list) else _filter_sources(v, allowed)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_filter_sources(v, allowed) for v in value]
    return value


def run(system: str, prompt: str, schema: dict, max_rounds: int = 6) -> dict:
    """Run the tool loop and return the parsed JSON answer plus metadata."""
    messages: list = [{"role": "user", "content": f"Today is {time.strftime('%Y-%m-%d')}. {prompt}"}]
    seen_urls: set[str] = set()
    started = time.time()

    for round_no in range(max_rounds):
        last_round = round_no == max_rounds - 1  # no tools on the last call, so Claude must answer
        response = _client().beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=system + "\n" + COMMON_RULES,
            messages=messages,
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            **({} if last_round else {"tools": TOOLS}),
        )
        if response.stop_reason == "refusal":
            raise RuntimeError("Claude declined this request.")
        messages.append({"role": "assistant", "content": response.content})

        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if not tool_uses:
            text = "".join(b.text for b in response.content if b.type == "text")
            data = _filter_sources(json.loads(text), seen_urls)
            data["model"] = response.model
            data["seconds"] = round(time.time() - started, 1)
            data["retrieved"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            return data

        # Run Claude's tool calls in parallel; send all results back in one message.
        with ThreadPoolExecutor(max_workers=len(tool_uses)) as pool:
            outputs = list(pool.map(lambda b: _run_tool(b.name, b.input), tool_uses))
        results = []
        for block, result in zip(tool_uses, outputs):
            seen_urls.update(_result_urls(result))
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result)[:60000],
                    **({"is_error": True} if "error" in result else {}),
                }
            )
        messages.append({"role": "user", "content": results})

    raise RuntimeError("Claude did not finish within the round limit.")
