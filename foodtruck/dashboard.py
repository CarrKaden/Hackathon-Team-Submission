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
HOURS = ["6 AM", "7 AM", "8 AM", "9 AM", "10 AM", "11 AM", "12 PM", "1 PM", "2 PM", "3 PM", "4 PM", "5 PM",
         "6 PM", "7 PM", "8 PM", "9 PM", "10 PM", "11 PM", "12 AM", "1 AM", "2 AM", "3 AM"]
NUMS = {"type": "array", "items": NUM}

# Two smaller schemas, built by two parallel calls (one big one exceeds the structured-output grammar limit).
MAP_SCHEMA = _obj({
    "headline": STR,
    "top_pick": _obj({"spot": STR, "when": STR, "why": STR, "source": STR}),
    "alerts": {"type": "array", "items": _obj({"text": STR, "source": STR})},
    "traffic": {"type": "array", "items": _obj({
        "place": STR, "address": STR, "lat": NUM, "lng": NUM,
        "day": STR, "time_window": STR, "peak": STR, "level": LEVEL,
        "people_low": NUM, "people_high": NUM, "crowd_basis": STR,
        "demand_score": NUM, "trucks_nearby": NUM,
        "why": STR, "source": STR})},
    "comparison": _obj({
        "day": STR, "time_window": STR, "hours": NUM,
        "usual_spot": STR, "usual_people_low": NUM, "usual_people_high": NUM, "usual_basis": STR, "usual_source": STR,
        "best_spot": STR, "best_people_low": NUM, "best_people_high": NUM, "best_basis": STR, "best_source": STR,
    }),
})
OVERVIEW_SCHEMA = _obj({
    "hourly_day": STR, "hourly_predicted": NUMS, "hourly_baseline": NUMS, "hourly_basis": STR,
    "weather": _obj({"temp_f": NUM, "summary": STR, "source": STR}),
    "selling_windows": STR,
    "surge": _obj({"pct": NUM, "reason": STR}),
    "insights": {"type": "array", "items": _obj({"label": STR, "text": STR})},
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

    context = f"""Today is {time.strftime('%A, %B %d, %Y')}. You are building a dashboard for this Austin food truck.

Truck profile:
{json.dumps(profile, indent=2, ensure_ascii=False)}

The truck's own history (what it has reported):
{memory.as_prompt()}

Live web data (Tavily):
{json.dumps(live, ensure_ascii=False)}

Only use facts from the live data or history. Never invent a published figure. Keep every text field short (under 20 words)."""

    map_rules = f"""Build the map part.
- traffic: 6 to 10 rows of when and where customers are expected over the next few days (real events from the data plus the truck's usual spots), with level low/medium/high and a one-line why (event, weather, day of week, their history). One row per place and time window, so the same place can appear on different days. Every row needs a source URL from the data ("history" for the truck's own reports).
- For each row estimate people walking past per hour within about a block (people_low to people_high). Base it on numbers in the data when there are any (published attendance, capacity, visitor counts, spread over the event hours) and quote that number in crowd_basis. If there is no number, use typical patterns for that kind of place and time and write "Estimate:" plus the reasoning in crowd_basis.
- Each row also needs: peak (e.g. "7:30-9:30 PM"), demand_score 0-10 for THIS truck (foot traffic x menu fit x competition), trucks_nearby (food trucks likely there from the data; 0 if none known), the street address if the data has one (else the venue or landmark name), and your best lat/lng in Austin.
- comparison: the single best spot vs the truck's usual spot ({profile.get('usual_night_spot', 'their usual spot')}) for the SAME day and time window, with hours open, people per hour for each, and the basis and source for each.
- top_pick: the best move; alerts: closures, weather or risks with sources; headline: one line for the owner."""

    overview_rules = f"""Build the overview part.
- hourly: pick the busiest upcoming day (hourly_day, e.g. "Saturday"). Give people per hour across Austin's main food truck areas combined, exactly {len(HOURS)} numbers for these hours: {", ".join(HOURS)}. hourly_predicted = with the live events and weather; hourly_baseline = a typical day of that weekday without these events. Explain both in hourly_basis (these are estimates).
- weather: the forecast high (or current) temperature in F and a 2-4 word summary from the weather data, with source.
- selling_windows: the best 1-2 time windows to be open, e.g. "11:30 AM-2 PM · 6-10 PM".
- surge: percent more foot traffic than a typical day because of live events, and which events cause it.
- insights: exactly 3, labels "Event impact", "Timing", "Menu demand" (what to prep more or less of, given weather and crowds). One sentence each.
- competitors: up to 8 real trucks or food truck parks found in the data, with cuisine, where, menu overlap and source.
- learned: 2 to 5 short lessons from the truck's history; if there is none, say the dashboard gets smarter as they log days."""

    def ask(rules, schema):
        response = agent._client.messages.create(
            model=agent.MODEL,
            max_tokens=8000,
            system=context,
            cache_control={"type": "ephemeral"},
            messages=[{"role": "user", "content": rules}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
        )
        return json.loads(next(b.text for b in response.content if b.type == "text"))

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_map, f_over = pool.submit(ask, map_rules, MAP_SCHEMA), pool.submit(ask, overview_rules, OVERVIEW_SCHEMA)
        data, over = f_map.result(), f_over.result()

    n = min(len(HOURS), len(over["hourly_predicted"]), len(over["hourly_baseline"]))
    data["hourly"] = {"day": over.pop("hourly_day"), "basis": over.pop("hourly_basis"),
                      "points": [{"hour": HOURS[i], "predicted": over["hourly_predicted"][i], "baseline": over["hourly_baseline"][i]}
                                 for i in range(n)]}
    over.pop("hourly_predicted"); over.pop("hourly_baseline")
    data.update(over)
    place_on_map(data["traffic"])
    data["history"] = mem[-10:][::-1]
    data["stats"] = {"seconds": round(time.time() - started, 1), "tavily_credits": STATS["credits"] - credits_before}
    _cache.update(key=key, at=time.time(), data=data)
    return {**data, "cached": False}
