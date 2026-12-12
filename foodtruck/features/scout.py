"""Where should I park? Pulls live Austin events, road closures, weather and
food truck events in parallel so Claude can rank spots with sources."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

TOOL = {
    "name": "scout_parking_spots",
    "description": (
        "Gather live Austin data for deciding where a food truck should park: upcoming "
        "events and festivals, road closures, weather and heat, and food truck events. "
        "Call this whenever the owner asks where to park, where to go this weekend, or "
        "which event is worth it."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "when": {
                "type": "string",
                "enum": ["today", "tomorrow", "this weekend", "next week"],
                "description": "Time window. Pick the closest one.",
            },
        },
        "required": ["when"],
    },
}


def _window(when: str) -> str:
    """Turn the fixed choice into exact dates, so identical questions share one cached search."""
    today = date.today()
    if when == "today":
        return today.strftime("%B %d %Y")
    if when == "tomorrow":
        return (today + timedelta(days=1)).strftime("%B %d %Y")
    if when == "next week":
        start = today + timedelta(days=7 - today.weekday())
        return f"week of {start.strftime('%B %d %Y')}"
    sat = today + timedelta(days=(5 - today.weekday()) % 7)
    if today.weekday() == 6:  # it's Sunday: "this weekend" means today
        sat = today - timedelta(days=1)
    return f"weekend {sat.strftime('%B %d')}-{(sat + timedelta(days=1)).strftime('%d %Y')}"


def run(args: dict, ctx: dict) -> dict:
    from foodtruck.tools import search, step  # local import avoids a circular import

    tavily = ctx["tavily"]
    choice = args.get("when", "this weekend")
    when = _window(choice)
    area = "Austin"  # fixed so every owner shares the cache; Claude tailors by the truck profile

    # Without this, a closure search also returns street closures from other states.
    local_news = ["austintexas.gov", "kxan.com", "kvue.com", "cbsaustin.com", "fox7austin.com", "txdot.gov"]

    # (query, time_range, depth, cache TTL). Events need precision (advanced, 2 credits);
    # weather and closures are simple lookups (basic, 1 credit). Weather goes stale fastest.
    queries = {
        "events": (f"{area} TX events festivals concerts markets {when}", "week", "advanced", 6 * 3600),
        "road_closures": (f"Austin TX road closures street closures {when}", "week", "basic", 6 * 3600),
        "weather": (f"Austin weather forecast temperature rain {when}", "day", "basic", 3600),
        "food_truck_events": (f"Austin food truck events pop-ups vendors wanted {when}", "month", "advanced", 6 * 3600),
    }

    def go(item):
        key, (query, time_range, depth, ttl) = item
        extra = {"include_domains": local_news} if key == "road_closures" else {}
        with step(ctx, key, key) as found:
            try:
                results = search(tavily, query, ttl_seconds=ttl, time_range=time_range, search_depth=depth, **extra)
            except Exception as exc:  # one failed search should not sink the rest
                results = [{"error": str(exc)}]
            found(results)
        return key, results

    with ThreadPoolExecutor(max_workers=len(queries)) as pool:
        results = dict(pool.map(go, queries.items()))

    return {"when": f"{choice} ({when})", **results}
