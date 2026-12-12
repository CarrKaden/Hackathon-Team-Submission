"""Download Austin-area zip code boundaries once and save them as data/austin_zips.geojson.

Source: City of Austin Open Data, "Boundaries: US Zip Codes" (dataset 24mx-z6v2).
The full dataset covers the whole US (~300 MB), so we ask the API for Austin-area zips only.

Run:
    uv run politiciantracker/backend/fetch_zips.py
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

URL = "https://data.austintexas.gov/resource/24mx-z6v2.geojson"
# 787xx is Austin proper; the rest are Travis County communities around it.
EXTRA_ZIPS = ["78617", "78645", "78652", "78653", "78660", "78669"]
OUT = Path(__file__).parent / "data" / "austin_zips.geojson"


def round_coords(value, places: int = 5):
    if isinstance(value, float):
        return round(value, places)
    if isinstance(value, list):
        return [round_coords(v, places) for v in value]
    return value


def main() -> None:
    extras = ", ".join(f"'{z}'" for z in EXTRA_ZIPS)
    where = f"state='TX' AND (starts_with(zipcode, '787') OR zipcode in ({extras}))"
    query = urllib.parse.urlencode({"$where": where, "$limit": 500})
    with urllib.request.urlopen(f"{URL}?{query}", timeout=60) as resp:
        data = json.load(resp)

    features = []
    for f in data["features"]:
        props = f["properties"]
        features.append(
            {
                "type": "Feature",
                "properties": {"zip": props["zipcode"], "city": props.get("city", "")},
                "geometry": {
                    "type": f["geometry"]["type"],
                    "coordinates": round_coords(f["geometry"]["coordinates"]),
                },
            }
        )
    features.sort(key=lambda f: f["properties"]["zip"])

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")))
    print(f"Saved {len(features)} zip codes to {OUT}")


if __name__ == "__main__":
    main()
