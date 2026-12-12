# PoliticianTrackerATX

Click an Austin zip code → see upcoming elections → click an election to see the candidates in each race → click a candidate to see a sourced track record (offices held, votes and actions, stated positions).

- **client/**: React (Vite) + React Router + Leaflet map
- **backend/**: FastAPI. Claude decides what to search, Tavily fetches live pages, and Claude returns structured JSON. Any source link Tavily didn't return is dropped.
- **Database**: SQLite (`backend/data/politiciantracker.db`, created automatically and not committed). The same question is never answered twice:
  - **Finished lookups** are saved: elections per zip (6 h), candidates per election (6 h), track records per politician (7 days). Repeat requests return in milliseconds.
  - **Every raw Tavily call** is saved by its exact arguments (24 h), so different lookups that run the same search share one result.
  - **A per-key lock** means two people clicking the same thing at once trigger one Claude run.
  - **You can see it in the app:** the top-bar chip names the database and how many answers it holds; every page says "⚡ Served from SQLite cache" or "🔎 Live lookup · saved to SQLite"; the **Database** page (`/database`) lists everything stored.
  - **Elections and politicians** are stored with stable ids, which the pages link to (`/election/<id>`, `/politician/<id>`).

## Run it

Needs `ANTHROPIC_API_KEY` and `TAVILY_API_KEY` in the repo root `.env`.

```bash
# Terminal 1: API on :8000 (from the repo root)
uv sync
uv run uvicorn main:app --reload --port 8000 --app-dir politiciantracker/backend

# Terminal 2: web app on :5173 (add --host to share on your Wi-Fi)
cd politiciantracker/client
npm install
npm run dev
```

Open http://localhost:5173, or link straight to a zip: http://localhost:5173/?zip=78704

## API

Add `?refresh=true` to any lookup to skip the database and look it up again.

| Route | Returns |
|---|---|
| `GET /api/health` | Whether both keys are set, plus database counts |
| `GET /api/database` | Which database is in use (SQLite version, file, size), table counts, cache hits since start, saved answers, latest Tavily calls |
| `GET /api/zips` | Austin-area zip boundaries (GeoJSON, 50 zips) |
| `GET /api/elections?zip=78704` | Upcoming elections for that zip, each with an `id` |
| `GET /api/elections/{id}/candidates` | Races in that election with candidates (party, incumbent, role), each with an `id` |
| `GET /api/politicians/{id}/track-record` | Summary, offices held, record (votes/actions), stated positions, all sourced |

## Files

| File | What it does |
|---|---|
| `backend/main.py` | FastAPI routes and plain error messages |
| `backend/lookups.py` | The three lookups: prompts, output schemas, how long each answer is kept |
| `backend/agent.py` | Shared Claude + Tavily tool loop; drops unverified source links |
| `backend/db.py` | SQLite tables, lookup cache, Tavily call cache, per-key locks |
| `backend/fetch_zips.py` | Rebuilds `data/austin_zips.geojson` from City of Austin open data |
| `client/src/App.jsx` | Top bar, zip search, routes |
| `client/src/pages/HomePage.jsx` | Map + upcoming elections for the selected zip |
| `client/src/pages/ElectionPage.jsx` | Candidates grouped by race |
| `client/src/pages/PoliticianPage.jsx` | Track record for one candidate |
| `client/src/pages/DatabasePage.jsx` | Shows the current database and what it has cached |
| `client/src/api.js` | `useLookup` hook and API URLs |

## Next steps

1. Look up districts from the clicked point instead of the zip (Open States `/people.geo` plus council district polygons), because one zip can span several districts.
2. Warm the database before a demo by opening the demo zips, elections and candidates once.
