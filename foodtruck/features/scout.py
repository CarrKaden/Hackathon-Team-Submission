"""Where should I park? Pulls live Austin events, road closures, weather and
food truck events in parallel so Claude can rank spots with sources."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

TOOL = {
    "name": "scout_parking_spots",
    "description": (
        "Gather live Austin data for deciding where a food truck should park: upcoming "
        "events and festivals, road closures, weather and heat, and food truck events. "
        "Call this whenever the owner asks where to park, where to go this weekend, or "
        "which event is worth it. Then rank 3 spots using the results and cite URLs."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "when": {
                "type": "string",
                "description": "Time window in plain words, e.g. 'this weekend', 'tomorrow', 'Saturday Dec 12'.",
            },
            "area": {
                "type": "string",
                "description": "Optional part of town to focus on, e.g. 'East Austin', 'downtown'.",
            },
        },
        "required": ["when"],
    },
}


def run(args: dict, ctx: dict) -> dict:
    from foodtruck.tools import search  # local import avoids a circular import

    tavily = ctx["tavily"]
    when = args.get("when", "this weekend")
    area = args.get("area") or "Austin"

    queries = {
        "events": (f"{area} Austin TX events festivals concerts markets {when}", "week"),
        "road_closures": (f"Austin TX road closures street closures {when}", "week"),
        "weather": (f"Austin TX weather forecast heat {when}", "day"),
        "food_truck_events": (f"Austin food truck events pop-ups vendors wanted {when}", "month"),
    }

    def go(item):
        key, (query, time_range) = item
        try:
            return key, search(tavily, query, time_range=time_range)
        except Exception as exc:  # one failed search should not sink the rest
            return key, [{"error": str(exc)}]

    with ThreadPoolExecutor(max_workers=len(queries)) as pool:
        results = dict(pool.map(go, queries.items()))

    return {"when": when, "area": area, **results}
