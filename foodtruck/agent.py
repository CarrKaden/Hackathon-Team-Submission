"""The food truck assistant: one Claude tool loop over Tavily + feature tools.

CLI:
    uv run python -m foodtruck.agent "Where should I park this weekend?"
"""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from anthropic import Anthropic
from dotenv import find_dotenv, load_dotenv
from tavily import TavilyClient

from foodtruck.features import memory
from foodtruck.tools import STATS, all_tools, run_tool

load_dotenv(find_dotenv())

MODEL = "claude-sonnet-5-5"
EFFORT = os.getenv("FOODTRUCK_EFFORT", "low")  # low | medium | high
PROFILE_PATH = Path(__file__).with_name("profile.json")

# Reuse clients across requests (keeps HTTP connections warm).
_client = Anthropic()
_tavily = TavilyClient()


def load_profile() -> dict:
    return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))


def system_prompt(profile: dict) -> str:
    return f"""Today is {time.strftime('%A, %B %d, %Y')}. You are the business assistant for an Austin, Texas food truck, texting with the owner.

Truck profile:
{json.dumps(profile, indent=2, ensure_ascii=False)}

What this truck has reported before (learn from it: favor spots and days that went well, warn about ones that went badly, and say when a suggestion is based on their own history):
{memory.as_prompt()}
- When the owner tells you how a day or spot went, save it with remember_outcome, then reply.

How to work:
- Use live data. For where-to-park questions call scout_parking_spots once; its results are usually enough, so answer from them. For city rules, permits, or anything recent, use tavily_search (prefer austintexas.gov for city rules). Use tavily_extract only when a snippet is missing a detail the owner needs.
- When you need several lookups, request them in the same turn so they run in parallel.
- Never invent events, dates, addresses or rules. If the search did not find it, say so.
- Cite a source link for every fact you looked up.
- The owner is reading on a phone in a busy truck. Lead with the answer in 3 short lines or fewer, then brief details. No long essays, no tables.
- Reply in the language the owner writes in: English, Spanish, or Spanglish. Never ask them to pick a language.
- Give suggestions with the reason; the owner knows their city and makes the call.

When recommending where to park: first line is your top pick and why, second line is a backup. Then up to 3 options, each with when, why it fits this truck (crowd, competition, menu fit), any risk (road closure, heat, rain), and a source link. End with one prep tip (for example, how much more of the best seller to prep)."""


def chat(history: list[dict], profile: dict | None = None, max_turns: int = 6) -> dict:
    """history: [{"role": "user"|"assistant", "content": str}, ...] ending with the user's message.
    Returns {"reply": str, "tools": [names of tools called]}."""
    profile = profile or load_profile()
    ctx = {"tavily": _tavily, "profile": profile}
    messages: list = [{"role": m["role"], "content": m["content"]} for m in history]
    tools_called: list[str] = []
    started, credits_before = time.time(), STATS["credits"]
    usage = {"input": 0, "cached": 0, "output": 0}

    def done(reply: str) -> dict:
        stats = {
            "seconds": round(time.time() - started, 1),
            "tavily_credits": STATS["credits"] - credits_before,
            "claude_input_tokens": usage["input"],
            "claude_cached_tokens": usage["cached"],
            "claude_output_tokens": usage["output"],
        }
        print(f"[stats] {json.dumps(stats)}", file=sys.stderr)
        return {"reply": reply, "tools": tools_called, "stats": stats}

    for turn in range(max_turns):
        use_tools = turn < max_turns - 1
        response = _client.messages.create(
            model=MODEL,
            max_tokens=2048,
            system=system_prompt(profile),
            messages=messages,
            # Prompt caching: tools + system prompt + earlier turns are re-read at ~10% price
            # on every later step of the tool loop and every follow-up message.
            cache_control={"type": "ephemeral"},
            # Chat-style answers don't need deep deliberation; lower effort = faster, fewer tokens.
            output_config={"effort": EFFORT},
            **({"tools": all_tools()} if use_tools else {}),
        )
        u = response.usage
        usage["input"] += u.input_tokens + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0)
        usage["cached"] += u.cache_read_input_tokens or 0
        usage["output"] += u.output_tokens
        messages.append({"role": "assistant", "content": response.content})
        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if not tool_uses:
            return done("\n".join(b.text for b in response.content if b.type == "text").strip())

        def call(block):
            print(f"-> {block.name} {json.dumps(block.input, ensure_ascii=False)}", file=sys.stderr)
            try:
                output, is_error = run_tool(block.name, block.input, ctx), False
            except Exception as exc:
                output, is_error = {"error": str(exc)}, True
            return {
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": json.dumps(output, ensure_ascii=False),
                "is_error": is_error,
            }

        tools_called.extend(b.name for b in tool_uses)
        # Run parallel tool calls at the same time, and return all results in one message.
        with ThreadPoolExecutor(max_workers=len(tool_uses)) as pool:
            results = list(pool.map(call, tool_uses))
        messages.append({"role": "user", "content": results})

    return done("Sorry, I ran out of steps on that one. Try asking more narrowly.")


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "Where should I park this weekend?"
    print(chat([{"role": "user", "content": question}])["reply"])
