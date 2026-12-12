# Truck Scout: an AI business partner for Austin food trucks

Food truck owners run their business from a phone in a hot truck. Truck Scout is an assistant they text in English or Spanish. It answers with **live Austin data from Tavily**, reasoned over by Claude, with a source link for every fact.

**Built so far**
- **Where should I park?** Four live Tavily searches run in parallel (events, road closures, weather, food truck events). Claude ranks the top 3 spots for this truck's menu and crowd, flags risks, and gives a prep tip.
- **Can I park there?** Each candidate spot is checked for vendor info and contacts, plus the city's rules, then labeled **Trucks confirmed**, **Ask first** or **Not allowed**. "Confirmed" means a source says trucks operate there, not that this truck has a space.
- **Spot cards:** directions, one-tap call or email, proof links and live search progress, in English and Spanish.
- **Claims are checked in code, not just prompted:** `cards.py` removes any card link or contact the searches didn't return, and turns "confirmed" or "not allowed" into "ask first" if its proof link wasn't in the results. It checks that the source is real, not that Claude read it correctly, so the proof link is always shown.

## Run it

```bash
uv sync
cp .env.example .env      # add ANTHROPIC_API_KEY and TAVILY_API_KEY
uv run python -m foodtruck.app
# open http://localhost:8000
```

On your phone (same Wi-Fi): start it with `HOST=0.0.0.0` (PowerShell: `$env:HOST="0.0.0.0"; uv run python -m foodtruck.app`). It prints the phone URL. Allow Python through Windows Firewall if asked, then use Share → Add to Home Screen to open it like an app.

CLI: `uv run python -m foodtruck.agent "Where should I park this weekend?"`

## Demo (2 minutes)

Shortly before presenting, record a fresh backup: `uv run python -m foodtruck.save_demo`

1. **The problem:** "A food truck owner picks a spot by guesswork, from a phone, in a hot truck."
2. Tap **Where should I park this weekend?** While it runs, point at the live checks: events, closures, weather, then "can trucks park there?"
3. Show the top card: the label, **See proof**, and the call or email button. "It tells you what it couldn't confirm, instead of sending you to a spot where you can't sell."
4. Tap **New**, then **Español**, and ask the same thing. The searches are cached, so it uses few or no Tavily credits.
5. Ask "What permits do I need to sell at a private lot?" for an answer from official city pages.

**If the Wi-Fi or an API fails:** tap **Show a saved answer**. It is a real earlier answer, labeled with its time and "Not live". Load the page before you go on stage, because the backup loads with it. To open the backup directly: `http://localhost:8000/#saved`

## Layout

| File | What it does |
|---|---|
| `agent.py` | The Claude tool loop and system prompt. `chat(history)` returns `{"reply", "tools"}` |
| `tools.py` | Shared Tavily tools (`tavily_search`, `tavily_extract`), the `search()` helper and tool routing |
| `features/` | One module per feature. **This is where teammates plug in** |
| `features/scout.py` | Where to park: parallel live searches |
| `features/vendor_access.py` | Can I park there: vendor info and contacts per spot, plus city rules |
| `cards.py` | The spot card format, and the check that removes unproven links and labels |
| `save_demo.py` + `saved_answers.json` | Records real answers as the demo backup |
| `test_cards.py` | Offline tests: `uv run python -m unittest foodtruck.test_cards` |
| `profile.json` | The sample truck (menu, usual spots, notes). Edit it for the demo |
| `app.py` + `static/index.html` | Phone-style chat demo, standard library only (no new dependencies) |

## Speed and cost

Measured live on "Where should I park this weekend?", before the vendor access check was added:

| | Before | After (first ask) | After (repeat ask) |
|---|---|---|---|
| Time | 27.7 s | 12–17 s | 9.7 s |
| Tavily credits | ~9 | 6 | **0** |

With the vendor access check, test runs took 13–19 s. The first ask used 15 Tavily credits; a repeat using the cache used 2.

What changed:
- **Search cache with a TTL per data type:** weather 1 h, events and closures 6 h. Every owner asking about "this weekend" shares one set of searches. The `when` choice is a fixed list (today / tomorrow / this weekend / next week), so cache keys match.
- **Right depth per search:** `advanced` (2 credits) for events, where precision matters. `basic` (1 credit) for weather and closures. `chunks_per_source=2` keeps snippets short.
- **Targeted extract:** `query` + `chunks_per_source` returns only the relevant passages, not whole pages.
- **Claude prompt caching:** top-level `cache_control` re-reads the tools, system prompt and earlier turns at about 10% of the price.
- **`effort: low`** (override with `FOODTRUCK_EFFORT`): short chat answers don't need deep thinking.
- **Fewer steps:** the prompt says scout results are usually enough. Parallel tool calls run at the same time. Clients are reused across requests.

Every reply logs `[stats]` (seconds, Tavily credits, Claude tokens), and the chat shows time and credits under each answer.

## Adding your feature (for merging)

1. Create `foodtruck/features/<your_feature>.py` with two things:

   ```python
   TOOL = {
       "name": "check_compliance",
       "description": "When to call this and what it returns.",
       "input_schema": {"type": "object", "properties": {...}, "required": [...]},
   }

   def run(args: dict, ctx: dict) -> dict:
       from foodtruck.tools import search, step    # shared Tavily helper and live progress
       tavily, profile = ctx["tavily"], ctx["profile"]
       with step(ctx, "permits", "Permit rules") as found:   # shows as a progress line in the app
           results = search(tavily, "Austin mobile food vendor permit", include_domains=["austintexas.gov"])
           found(results)
       return {"results": results}
   ```

2. Add one line to `foodtruck/features/__init__.py`: import your module and append it to `FEATURES`.

That's it: Claude sees your tool and calls it when the owner's message fits its description. Because each feature is its own file, branches merge without conflicts. The only shared line is the `FEATURES` list.

Feature ideas that cover the other tracks:
- **Compliance** (City Hall Decoded): permit and inspection checklist from austintexas.gov, cited
- **What changed** (Tavily monitor): re-check city rules and event calendars, report only what's new
- **Competitors**: which trucks are already at a spot and what they sell
- **Heat/storm alerts** (Ready for Anything): should I close early today?
