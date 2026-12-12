"""The agent learns over time: it saves what the owner reports about each day
(where they parked, sales, sell-outs, crowd) and reads it back on every request."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

MEMORY_PATH = Path(__file__).resolve().parent.parent / "memory.json"
_LOCK = threading.Lock()

TOOL = {
    "name": "remember_outcome",
    "description": (
        "Save something the owner reported about how a day or spot went, so future advice "
        "learns from it. Call this whenever the owner mentions sales, a sell-out, a slow or "
        "busy spot, a crowd, a problem, or a preference. One short factual note per call."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "spot": {"type": "string", "description": "Where, e.g. 'Rainey St' (empty if not about a spot)."},
            "note": {"type": "string", "description": "The fact, e.g. 'Sold out of al pastor by 1:30pm, ~$1,400'."},
            "rating": {
                "type": "string",
                "enum": ["great", "good", "slow", "bad", "info"],
                "description": "How it went, or 'info' for a preference or fact.",
            },
        },
        "required": ["note", "rating"],
    },
}


def load() -> list[dict]:
    try:
        return json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def add(note: str, rating: str = "info", spot: str = "") -> dict:
    entry = {"date": time.strftime("%Y-%m-%d"), "day": time.strftime("%A"),
             "spot": spot.strip(), "note": note.strip(), "rating": rating}
    with _LOCK:
        items = load()
        items.append(entry)
        MEMORY_PATH.write_text(json.dumps(items[-200:], indent=2, ensure_ascii=False), encoding="utf-8")
    return entry


def as_prompt(limit: int = 40) -> str:
    items = load()[-limit:]
    if not items:
        return "No history yet."
    return "\n".join(
        f"- {m['date']} ({m['day']}) {m['spot'] or 'general'} [{m['rating']}]: {m['note']}" for m in items
    )


def run(args: dict, ctx: dict) -> dict:
    return {"saved": add(args.get("note", ""), args.get("rating", "info"), args.get("spot", ""))}
