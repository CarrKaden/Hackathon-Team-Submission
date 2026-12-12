"""The food truck assistant: one Claude tool loop over Tavily + feature tools.

CLI:
    uv run python -m foodtruck.agent "Where should I park this weekend?"
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from anthropic import Anthropic
from dotenv import find_dotenv, load_dotenv
from tavily import TavilyClient

from foodtruck.tools import all_tools, run_tool

load_dotenv(find_dotenv())

MODEL = "claude-sonnet-5-5"
PROFILE_PATH = Path(__file__).with_name("profile.json")


def load_profile() -> dict:
    return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))


def system_prompt(profile: dict) -> str:
    return f"""Today is {time.strftime('%A, %B %d, %Y')}. You are the business assistant for an Austin, Texas food truck, texting with the owner.

Truck profile:
{json.dumps(profile, indent=2, ensure_ascii=False)}

How to work:
- Use live data. For where-to-park questions call scout_parking_spots. For city rules, permits, or anything recent, use tavily_search (prefer austintexas.gov for city rules) and tavily_extract.
- Never invent events, dates, addresses or rules. If the search did not find it, say so.
- Cite a source link for every fact you looked up.
- Reply like a sharp business partner over text: short, concrete, skimmable. No long essays.
- Reply in the language the owner writes in (English or Spanish).

When recommending where to park, give the top 3 options. For each: the spot or event, when, why it fits this truck (crowd, competition, fit with the menu), any risk (road closure, heat, rain), and a source link. End with one prep tip (for example, how much more of the best seller to prep)."""


def chat(history: list[dict], profile: dict | None = None, max_turns: int = 6) -> dict:
    """history: [{"role": "user"|"assistant", "content": str}, ...] ending with the user's message.
    Returns {"reply": str, "tools": [names of tools called]}."""
    profile = profile or load_profile()
    client = Anthropic()
    ctx = {"tavily": TavilyClient(), "profile": profile}
    messages: list = [{"role": m["role"], "content": m["content"]} for m in history]
    tools_called: list[str] = []

    for turn in range(max_turns):
        use_tools = turn < max_turns - 1
        response = client.messages.create(
            model=MODEL,
            max_tokens=2048,
            system=system_prompt(profile),
            messages=messages,
            **({"tools": all_tools()} if use_tools else {}),
        )
        messages.append({"role": "assistant", "content": response.content})
        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if not tool_uses:
            reply = "\n".join(b.text for b in response.content if b.type == "text").strip()
            return {"reply": reply, "tools": tools_called}

        results = []
        for block in tool_uses:
            tools_called.append(block.name)
            print(f"-> {block.name} {json.dumps(block.input, ensure_ascii=False)}", file=sys.stderr)
            try:
                output = run_tool(block.name, block.input, ctx)
            except Exception as exc:
                output = {"error": str(exc)}
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(output, ensure_ascii=False),
                }
            )
        messages.append({"role": "user", "content": results})

    return {"reply": "Sorry, I ran out of steps on that one. Try asking more narrowly.", "tools": tools_called}


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "Where should I park this weekend?"
    print(chat([{"role": "user", "content": question}])["reply"])
