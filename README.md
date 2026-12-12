# PoliticianTrackerATX

**Austin | Claude × Tavily Build Day, Dec 12, 2026 · Track: City Hall Decoded**

Click your Austin zip code to see upcoming elections. Open an election to see the candidates in each race. Open a candidate to see a sourced track record: offices held, votes and actions, and stated positions.

**Live demo:** https://association-boc-immediately-sold.trycloudflare.com
(This is a temporary tunnel to a team laptop. It only works while that laptop is awake and running the server.)

## How it works

- **Claude** (`claude-sonnet-5-5`) plans the searches and returns JSON that matches a strict schema for each lookup.
- **Tavily** provides two tools that Claude calls in one tool loop:
  - `search`: advanced search, limited to official and news sites
  - `extract`: full page text
- **Source filter:** any link that Tavily didn't return during that run is dropped, so every source shown is a real page.
- **SQLite cache** (`politiciantracker/backend/data/politiciantracker.db`, created automatically, not committed):
  - Finished answers are saved: elections per zip (6 h), candidates per election (6 h), track records (7 days).
  - Every raw Tavily call is saved by its exact arguments (24 h).
  - A per-question lock means ten people clicking the same zip trigger one Claude run.
  - The app shows whether each page came from the cache or a live lookup. The **Database** page (`/database`) lists everything stored.
- **Client:** React (Vite) + React Router + a Leaflet map of 50 Austin-area zip codes. Works on phones.

## Run it

Needs [uv](https://docs.astral.sh/uv/), Node 18+, and two API keys.

```bash
uv sync
cp .env.example .env          # add ANTHROPIC_API_KEY and TAVILY_API_KEY
cd politiciantracker/client && npm install && npm run build && cd ../..
uv run uvicorn main:app --port 8000 --app-dir politiciantracker/backend
```

Open http://localhost:8000, or link straight to a zip: http://localhost:8000/?zip=78704

**Developing the client:** run `npm run dev` in `politiciantracker/client` and open http://localhost:5173. It forwards `/api` to the server on :8000.

**Sharing it publicly:** `brew install cloudflared`, then `cloudflared tunnel --url http://localhost:8000`. New lookups from visitors use your API credits.

## API

Add `?refresh=true` to any lookup to skip the cache.

| Route | Returns |
|---|---|
| `GET /api/health` | Whether both keys are set, plus database counts |
| `GET /api/database` | Database in use, table counts, cache hits, saved answers, recent Tavily calls |
| `GET /api/zips` | Austin-area zip boundaries (GeoJSON) |
| `GET /api/elections?zip=78704` | Upcoming elections for that zip |
| `GET /api/elections/{id}/candidates` | Races in that election, with candidates |
| `GET /api/politicians/{id}/track-record` | Offices, votes and actions, positions, all sourced |

## Repo layout

```
politiciantracker/
  backend/
    main.py        FastAPI routes; also serves the built client
    lookups.py     The three lookups: prompts, schemas, cache lifetimes
    agent.py       Shared Claude + Tavily tool loop and source filter
    db.py          SQLite cache, Tavily call cache, per-question locks
    fetch_zips.py  Rebuilds data/austin_zips.geojson from City of Austin open data
  client/src/
    App.jsx        Top bar, zip search, routes
    pages/         Home (map), Election, Politician, Database
    components/    Zip map, sources, loading and error states, back link
  slides/          Keynote deck (+ .pptx, .pdf), demo video, presenter guide
```

## Slides

[`politiciantracker/slides/`](politiciantracker/slides/) has the Build Day deck (`.key`, with `.pptx` and `.pdf` exports), the 76-second demo video, and `PRESENTER-GUIDE.md`.

## Next steps

1. Exact districts from your address instead of the zip (Open States plus council district boundaries).
2. Side-by-side candidate comparison.
3. Spanish, and alerts when your ballot changes (Tavily Monitor).
4. Permanent hosting (Render or Railway) instead of a temporary tunnel.

Started from the [Tavily hackathon starter](https://github.com/lakshyaag-tavily/tavily-hackathon-starter) (MIT, see `LICENSE`).
