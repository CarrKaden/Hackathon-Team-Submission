"""Dashboard data: one Claude call with structured output over live Tavily data
(events, closures, weather, competitors) plus what the truck has reported before."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor

from foodtruck import agent
from foodtruck.features import memory, scout
from foodtruck.tools import STATS, search

LEVEL = {"type": "string", "enum": ["low", "medium", "high"]}


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


STR = {"type": "string"}
SCHEMA = _obj({
    "headline": STR,
    "top_pick": _obj({"spot": STR, "when": STR, "why": STR, "source": STR}),
    "alerts": {"type": "array", "items": _obj({"text": STR, "source": STR})},
    "traffic": {"type": "array", "items": _obj({
        "place": STR, "day": STR, "time_window": STR, "level": LEVEL, "why": STR, "source": STR})},
    "competitors": {"type": "array", "items": _obj({
        "name": STR, "cuisine": STR, "where": STR, "overlap": LEVEL, "source": STR})},
    "learned": {"type": "array", "items": STR},
})

_cache: dict = {}
TTL = 30 * 60


def build(force: bool = False) -> dict:
    mem = memory.load()
    key = len(mem)  # rebuild when the truck reports something new
    if not force and _cache.get("key") == key and time.time() - _cache.get("at", 0) < TTL:
        return {**_cache["data"], "cached": True}

    started, credits_before = time.time(), STATS["credits"]
    profile = agent.load_profile()
    ctx = {"tavily": agent._tavily, "profile": profile}
    spots = ", ".join(profile.get("usual_spots", []))

    def competitors():
        q1 = f"Austin TX {profile.get('cuisine', 'food')} food trucks East Austin East 6th Rainey St"
        q2 = f"Austin food truck parks vendors lineup {spots}"
        return [r for q in (q1, q2) for r in search(agent._tavily, q, ttl_seconds=24 * 3600, search_depth="advanced")]

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_scout = pool.submit(scout.run, {"when": "this weekend"}, ctx)
        f_comp = pool.submit(competitors)
        live = {"this_weekend": f_scout.result(), "competitor_search": f_comp.result()}

    prompt = f"""Today is {time.strftime('%A, %B %d, %Y')}. Build a dashboard for this Austin food truck.

Truck profile:
{json.dumps(profile, indent=2, ensure_ascii=False)}

The truck's own history (what it has reported):
{memory.as_prompt()}

Live web data (Tavily):
{json.dumps(live, ensure_ascii=False)}

Rules:
- Only use facts from the live data or history. Every alert, traffic row and competitor needs a source URL from the data (use "history" for the truck's own reports).
- traffic: 4 to 8 rows of when and where customers are expected over the next few days (the truck's usual spots and real events), with level low/medium/high and a one-line why (event, weather, day of week, their history). These are estimates; say what they are based on.
- competitors: up to 8 real trucks or food truck parks found in the data, with cuisine, where, and how much they overlap with this menu.
- learned: 2 to 5 short lessons from the truck's history; if there is none, say the dashboard gets smarter as they log days.
- Keep every text field short (under 20 words)."""

    response = agent._client.messages.create(
        model=agent.MODEL,
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    text = next(b.text for b in response.content if b.type == "text")
    data = json.loads(text)
    data["history"] = mem[-10:][::-1]
    data["stats"] = {"seconds": round(time.time() - started, 1), "tavily_credits": STATS["credits"] - credits_before}
    _cache.update(key=key, at=time.time(), data=data)
    return {**data, "cached": False}
