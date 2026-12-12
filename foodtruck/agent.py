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

from foodtruck import cards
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
    return f"""Today is {time.strftime('%A, %B %d, %Y, around %I %p')}. You are the business assistant for an Austin, Texas food truck, texting with the owner.

Truck profile:
{json.dumps(profile, indent=2, ensure_ascii=False)}

How to work:
- Use live data. For where-to-park questions call scout_parking_spots once, then check_vendor_access once with your 4 best candidates, then show_spot_cards. Don't add extra searches unless the results are unusable. For city rules, permits, or anything recent, use tavily_search (prefer austintexas.gov for city rules). Use tavily_extract only when a snippet is missing a detail the owner needs.
- When you need several lookups, request them in the same turn so they run in parallel.
- Never invent events, dates, addresses or rules. If the search did not find it, say so.
- Cite a source link for every fact you looked up.
- The owner is reading on a phone in a busy truck. Lead with the answer in 3 short lines or fewer, then brief details. No long essays, no tables.
- Reply in the language the owner writes in: English, Spanish, or Spanglish. Never ask them to pick a language.
- Give suggestions with the reason; the owner knows their city and makes the call.

When recommending where to park:
- Choose candidates first from results that mention food trucks or outside food vendors, then by crowd and distance.
- Skip events that are already over. Favor spots inside the truck's max drive distance.
- Judge fit by crowd, competition and menu. Weigh risks: road closures, heat, cold, rain. Always include one weather alert with the forecast for those days, and make sure everything you say about weather matches it.
- Label vendor access honestly. "confirmed" means a source says trucks or outside food vendors operate there; it does not mean this truck has a space, so say what to do next. A crowd alone is not permission. When unsure, use ask_first.
- Evidence from an earlier year is not "confirmed": use ask_first and say trucks were there before.
- The prep tip names one or two menu items and a simple change, like "about 25% more al pastor". It is your estimate. No volumes or comparisons with other seasons."""


def chat(history: list[dict], profile: dict | None = None, max_turns: int = 6, emit=None) -> dict:
    """history: [{"role": "user"|"assistant", "content": str}, ...] ending with the user's message.
    Returns {"reply": str, "cards": dict or None, "tools": [names], "stats": dict}.
    emit(event), if given, is called with live progress; it may run on worker threads."""
    profile = profile or load_profile()
    ctx = {"tavily": _tavily, "profile": profile, "emit": emit}
    messages: list = [{"role": m["role"], "content": m["content"]} for m in history]
    evidence = cards.Evidence()
    for m in history:
        if m["role"] == "assistant":
            evidence.add(m["content"])  # links already shown earlier in this chat
    tools_called: list[str] = []
    started, credits_before = time.time(), STATS["credits"]
    usage = {"input": 0, "cached": 0, "output": 0}

    def done(reply: str, plan: dict | None = None) -> dict:
        stats = {
            "seconds": round(time.time() - started, 1),
            "tavily_credits": STATS["credits"] - credits_before,
            "claude_input_tokens": usage["input"],
            "claude_cached_tokens": usage["cached"],
            "claude_output_tokens": usage["output"],
        }
        print(f"[stats] {json.dumps(stats)}", file=sys.stderr)
        return {"reply": reply, "cards": plan, "tools": tools_called, "stats": stats}

    for turn in range(max_turns):
        use_tools = turn < max_turns - 1
        response = _client.messages.create(
            model=MODEL,
            max_tokens=4096,
            system=system_prompt(profile),
            messages=messages,
            # Prompt caching: tools + system prompt + earlier turns are re-read at ~10% price
            # on every later step of the tool loop and every follow-up message.
            cache_control={"type": "ephemeral"},
            # Chat-style answers don't need deep deliberation; lower effort = faster, fewer tokens.
            output_config={"effort": EFFORT},
            tools=all_tools(),
            **({} if use_tools else {"tool_choice": {"type": "none"}}),
        )
        u = response.usage
        usage["input"] += u.input_tokens + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0)
        usage["cached"] += u.cache_read_input_tokens or 0
        usage["output"] += u.output_tokens
        messages.append({"role": "assistant", "content": response.content})
        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if not tool_uses:
            return done("\n".join(b.text for b in response.content if b.type == "text").strip())

        # The cards are the final answer, so stop here instead of paying for another step.
        if len(tool_uses) == 1 and tool_uses[0].name == "show_spot_cards" and tool_uses[0].input.get("spots"):
            tools_called.append("show_spot_cards")
            plan = cards.ground(tool_uses[0].input, evidence)
            return done(cards.to_text(plan), plan)

        def call(block):
            print(f"-> {block.name} {json.dumps(block.input, ensure_ascii=False)}", file=sys.stderr)
            if block.name == "show_spot_cards":
                error = "Not shown. Call show_spot_cards alone, with at least one spot, after the other results are in."
                return {"type": "tool_result", "tool_use_id": block.id, "content": error, "is_error": True}
            try:
                output, is_error = run_tool(block.name, block.input, ctx), False
            except Exception as exc:
                output, is_error = {"error": str(exc)}, True
            if not is_error:
                evidence.add_output(output)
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
        if emit:
            emit({"type": "step", "id": f"think{turn}", "label": "thinking", "detail": "", "status": "running"})
        messages.append({"role": "user", "content": results})

    return done("Sorry, I ran out of steps on that one. Try asking more narrowly.")


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "Where should I park this weekend?"
    print(chat([{"role": "user", "content": question}])["reply"])
