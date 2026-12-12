"""Dashboard data: one Claude call with structured output over live Tavily data
(events, closures, weather, competitors) plus what the truck has reported before."""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from foodtruck import agent
from foodtruck.features import memory, scout
from foodtruck.tools import STATS, search

LEVEL = {"type": "string", "enum": ["low", "medium", "high"]}


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


STR = {"type": "string"}
NUM = {"type": "number"}

# Austin metro bounding box, to reject bad coordinates.
AUSTIN = {"lat": (30.05, 30.60), "lng": (-98.05, -97.50)}
_geo_cache: dict[str, tuple[float, float] | None] = {}


def _in_austin(lat, lng) -> bool:
    return AUSTIN["lat"][0] <= lat <= AUSTIN["lat"][1] and AUSTIN["lng"][0] <= lng <= AUSTIN["lng"][1]


def geocode(query: str) -> tuple[float, float] | None:
    """Look up a place with OpenStreetMap's free geocoder, limited to Austin.
    Cached forever and spaced 1s apart, per the service's usage policy."""
    if query in _geo_cache:
        return _geo_cache[query]
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode({
        "q": query, "format": "json", "limit": 1, "bounded": 1,
        "viewbox": f"{AUSTIN['lng'][0]},{AUSTIN['lat'][1]},{AUSTIN['lng'][1]},{AUSTIN['lat'][0]}",
    })
    result = None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "TruckScout-demo/0.1"})
        hits = json.loads(urllib.request.urlopen(req, timeout=5).read())
        if hits:
            result = (float(hits[0]["lat"]), float(hits[0]["lon"]))
        time.sleep(1)
    except Exception:
        result = None
    _geo_cache[query] = result
    return result


def place_on_map(rows: list[dict]) -> None:
    """Prefer a real geocode of the address; fall back to Claude's estimate if it's inside Austin."""
    for r in rows:
        found = None
        for q in (r.get("address"), r.get("place")):
            if q:
                found = geocode(f"{q}, Austin, TX")
                if found:
                    break
        if found:
            r["lat"], r["lng"], r["located"] = found[0], found[1], "address"
        elif _in_austin(r.get("lat", 0), r.get("lng", 0)):
            r["located"] = "approximate"
        else:
            r["lat"] = r["lng"] = None
            r["located"] = "unknown"
SCHEMA = _obj({
    "headline": STR,
    "top_pick": _obj({"spot": STR, "when": STR, "why": STR, "source": STR}),
    "alerts": {"type": "array", "items": _obj({"text": STR, "source": STR})},
    "traffic": {"type": "array", "items": _obj({
        "place": STR, "address": STR, "lat": NUM, "lng": NUM,
        "day": STR, "time_window": STR, "level": LEVEL, "why": STR, "source": STR})},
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
- traffic: 6 to 10 rows of when and where customers are expected over the next few days (real events from the data plus the truck's usual spots), with level low/medium/high and a one-line why (event, weather, day of week, their history). These are estimates; say what they are based on. One row per place and time window, so the same place can appear on different days.
- For each traffic row give the street address if the data has one (else the venue or landmark name, e.g. "Rainey St & Davis St"), and your best lat/lng in Austin. They will be plotted on a map.
- competitors: up to 8 real trucks or food truck parks found in the data, with cuisine, where, and how much they overlap with this menu.
- learned: 2 to 5 short lessons from the truck's history; if there is none, say the dashboard gets smarter as they log days.
- Keep every text field short (under 20 words)."""

    response = agent._client.messages.create(
        model=agent.MODEL,
        max_tokens=6000,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    text = next(b.text for b in response.content if b.type == "text")
    data = json.loads(text)
    place_on_map(data["traffic"])
    data["history"] = mem[-10:][::-1]
    data["stats"] = {"seconds": round(time.time() - started, 1), "tavily_credits": STATS["credits"] - credits_before}
    _cache.update(key=key, at=time.time(), data=data)
    return {**data, "cached": False}
