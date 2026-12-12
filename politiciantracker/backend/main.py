"""PoliticianTrackerATX API.

Run from the repo root:
    uv run uvicorn main:app --reload --port 8000 --app-dir politiciantracker/backend

Routes:
    GET /api/health
    GET /api/zips                               Austin zip code boundaries (GeoJSON)
    GET /api/elections?zip=78701                Upcoming elections for a zip
    GET /api/elections/{id}/candidates          Candidates in each race of that election
    GET /api/politicians/{id}/track-record      Sourced track record for one candidate
    GET /api/database                           Which database is in use and what it holds
Add ?refresh=true to any lookup to skip the database and look it up again.
"""

from __future__ import annotations

import json
import os
import re
from functools import wraps
from pathlib import Path

import anthropic
import tavily.errors
from dotenv import find_dotenv, load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

load_dotenv(find_dotenv())

import db  # noqa: E402  (env must be loaded first)
import lookups  # noqa: E402

ZIPS_FILE = Path(__file__).parent / "data" / "austin_zips.geojson"

db.init()
app = FastAPI(title="PoliticianTrackerATX API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

_zips = json.loads(ZIPS_FILE.read_text())
_austin_zips = {f["properties"]["zip"] for f in _zips["features"]}


def plain_errors(fn):
    """Turn API failures into one readable line for the client."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except LookupError as exc:
            raise HTTPException(404, str(exc))
        except anthropic.AuthenticationError:
            raise HTTPException(500, "Claude rejected ANTHROPIC_API_KEY. Check .env.")
        except (tavily.errors.InvalidAPIKeyError, tavily.errors.MissingAPIKeyError):
            raise HTTPException(500, "TAVILY_API_KEY is missing or invalid. Check .env.")
        except tavily.errors.UsageLimitExceededError:
            raise HTTPException(503, "The Tavily key is out of credits.")
        except anthropic.APIStatusError as exc:
            raise HTTPException(502, f"Claude API error: {exc.message}")
        except (RuntimeError, json.JSONDecodeError) as exc:
            raise HTTPException(502, f"Lookup failed: {exc}")

    return wrapper


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "anthropic_key": bool(os.getenv("ANTHROPIC_API_KEY")),
        "tavily_key": bool(os.getenv("TAVILY_API_KEY")),
        "database": db.stats(),
    }


@app.get("/api/database")
def database():
    return db.overview()


@app.get("/api/zips")
def zips():
    return _zips


@app.get("/api/elections")
@plain_errors
def get_elections(zip: str = Query(..., description="5-digit Austin-area zip code"), refresh: bool = False):
    if not re.fullmatch(r"\d{5}", zip):
        raise HTTPException(400, "Enter a 5-digit zip code.")
    if zip not in _austin_zips:
        raise HTTPException(404, f"{zip} is outside the Austin area this app covers.")
    return lookups.elections(zip, refresh)


@app.get("/api/elections/{election_id}/candidates")
@plain_errors
def get_candidates(election_id: str, refresh: bool = False):
    return lookups.candidates(election_id, refresh)


@app.get("/api/politicians/{politician_id}/track-record")
@plain_errors
def get_track_record(politician_id: str, refresh: bool = False):
    return lookups.track_record(politician_id, refresh)


# ---------- serve the built React app (one process, one port, easy to put online) ----------
# After `npm run build` in client/, this server also serves the web app, so a single
# tunnel or host exposes everything. In development, Vite on :5173 is used instead.
CLIENT_DIST = Path(__file__).parent.parent / "client" / "dist"

if CLIENT_DIST.exists():
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    app.mount("/assets", StaticFiles(directory=CLIENT_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        file = (CLIENT_DIST / path).resolve()
        if path and file.is_file() and CLIENT_DIST.resolve() in file.parents:
            return FileResponse(file)
        return FileResponse(CLIENT_DIST / "index.html")  # React Router handles the URL
