"""Can I park there? For each candidate spot, looks for vendor rules, sign-ups and contacts,
plus the City of Austin's rules for mobile food vendors, so Claude can label each spot."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

TOOL = {
    "name": "check_vendor_access",
    "description": (
        "Check whether food trucks can actually operate at specific spots: vendor sign-ups, "
        "trucks already listed there, rules, and who to contact. Call this once, with every "
        "spot you are considering, after scout_parking_spots and before show_spot_cards. "
        "Also call it when the owner asks if they can park or sell at a named place."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "spots": {
                "type": "array",
                "maxItems": 4,
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "Event or place name, as the source writes it."},
                        "venue": {"type": "string", "description": "Venue or street address, if known."},
                    },
                    "required": ["name"],
                },
            },
        },
        "required": ["spots"],
    },
}

DAY = 24 * 3600


def run(args: dict, ctx: dict) -> dict:
    from foodtruck.tools import search, step  # local import avoids a circular import

    tavily = ctx["tavily"]

    def spot(s: dict) -> dict:
        name, venue = s["name"], s.get("venue", "")
        with step(ctx, f"access:{name}", "access", detail=name) as found:
            try:
                results = search(
                    tavily,
                    f"{name} {venue} Austin TX food trucks vendors application contact".replace("  ", " "),
                    ttl_seconds=DAY,
                    max_results=4,
                    max_chars=1000,
                )
            except Exception as exc:  # one failed lookup should not sink the rest
                results = [{"error": str(exc)}]
            found(results)
        return {"name": name, "results": results}

    def rules() -> list[dict]:
        with step(ctx, "rules", "rules") as found:
            try:
                results = search(
                    tavily,
                    "Austin mobile food vendor where can operate private property permission street park rules",
                    ttl_seconds=DAY,
                    search_depth="basic",
                    max_results=3,
                    max_chars=1000,
                    include_domains=["austintexas.gov"],
                )
            except Exception as exc:
                results = [{"error": str(exc)}]
            found(results)
        return results

    spots = args["spots"][:4]
    with ThreadPoolExecutor(max_workers=len(spots) + 1) as pool:
        city = pool.submit(rules)
        checked = list(pool.map(spot, spots))
    return {"spots": checked, "city_rules": city.result()}
