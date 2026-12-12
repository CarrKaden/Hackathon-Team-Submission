# PoliticianTrackerATX: presenter guide

Open `PoliticianTrackerATX.key` in Keynote (or the `.pptx` in PowerPoint / Google Slides). These notes are also in each slide's presenter notes, so use Play → Rehearse or presenter view to see them while you present.

About 5 minutes total: about 75 s for the demo video and about 25 s for each other slide. The demo video on slide 4 plays and loops by itself.

## 1. Title

Hi, we're the PoliticianTrackerATX team. (Say names.)
One line: type or click your Austin zip code and see what's on your ballot, who's running, and what they've actually done. Every fact has a source, found live.
Built today with Claude and Tavily running inside the app, on a FastAPI backend and a React front end, with a SQLite cache.

## 2. Why we built it

The problem. Local elections decide a lot: council, county, school board. But the information is spread over at least four places: County Clerk, City Clerk, Secretary of State, local news.
Austin zip codes cross council and legislative lines, so even "what's on my ballot?" is hard to answer.
Track records are buried in council minutes and news stories, and many local races are nonpartisan, so there's no party label to lean on.
Hook: Austin's council runoff is today, December 12. We wanted one place for your races, your candidates, and a record you can check yourself.

## 3. What it does

What it does: three clicks from zip code to track record.
1. Pick your area on a map of 50 Austin-area zip codes, or type it.
2. See upcoming elections: dates, early voting, the races on your ballot, and a note if your zip spans districts.
3. Open an election: candidates grouped by race, with party or Nonpartisan, incumbent, and current role.
4. Open a candidate: offices held, votes and official actions, stated positions. Every item links to its source.
No sign-up and nothing hand-entered. Every answer is found live, then saved so the next person gets it instantly.

## 4. Live demo (video)

DEMO. The video plays by itself (click it if it doesn't). About 75 seconds. Talk over it:
- Click 78704 on the map. Today's runoff and the May 2027 election appear, with sources.
- Open the runoff. Candidates grouped by race.
- Open Neha Shah: offices, votes, positions, each with a link. Back, then Ryan Alter, same format, so they're easy to compare.
- Back to the May 2027 election: no candidates yet because filing opens January 13, and the app says that instead of making something up.
- Jump to 78745, another part of town. Then the Database page: what's saved in SQLite and the cache hit rate.
If the Wi-Fi works, you can also show the live site.

## 5. Architecture

Architecture: Claude reasons, Tavily fetches, SQLite remembers.
Left: the React client. A Leaflet map with official City of Austin zip boundaries, three pages (elections, candidates, track record), and a Database page. No API keys in the browser.
Middle: the FastAPI server, one route per lookup. It checks the SQLite cache first.
Right: one shared agent loop with three prompts. Claude (claude-sonnet-5-5) plans searches and returns JSON that matches a strict schema. Tavily search and extract pull live pages from votetravis.gov, austintexas.gov, sos.texas.gov, Ballotpedia and local news.
Then a source filter drops any link that Tavily didn't actually return.

## 6. One lookup, step by step

One lookup, step by step:
1. Check SQLite. If the answer is saved, it comes back in milliseconds.
2. Otherwise Claude plans what to search and which official sites to prefer.
3. Tavily runs the searches and page reads in parallel. Each call is cached by its exact arguments.
4. Claude answers in structured JSON: races, candidates, votes, positions, sources.
5. The server keeps only the source URLs Tavily returned during this run.
6. The answer is saved with stable ids so pages can link to each other.
Numbers: 11 to 22 seconds the first time, about 7 milliseconds after that, and at most 7 Claude rounds per lookup, so cost and time stay bounded.

## 7. Design decisions

Why we built it this way:
- Claude decides the searches. Election sites change and every race is different, so hard-coded scrapers would break. Claude adapts to each question.
- Structured output, not chat. A strict JSON schema means the UI always gets races, candidates and sources it can render.
- SQLite with two cache layers: saved answers and saved Tavily calls. One file, no database server, survives restarts, and it protects the shared event credits.
- One lock per question. If ten people click the same zip at once, Claude runs once and everyone gets the saved answer.

## 8. Trust and neutrality

Trust and neutrality. A political app has to earn trust.
- Every fact has a source. It searches before it answers and never answers from memory. Links Tavily didn't return are removed. "Look up again" refreshes any answer.
- Same treatment for everyone: one prompt for every candidate, facts only (votes, offices, statements), no ratings, rankings or adjectives.
- Honest about gaps: shows "Nonpartisan" for local races, notes when a zip spans districts, and says so when a record is thin or unconfirmed.

## 9. How it meets the Build Day criteria

How we meet the judging criteria:
- Uses Claude and Tavily: both run inside the app on every lookup.
- Local problem, working solution: Austin and Travis County voters, today's runoff, real candidates, real records.
- Fits the City Hall Decoded track: what council decided (votes) and who represents you.
- Stacks Tavily capabilities: search with domain filters plus full-page extract in one tool loop.
- Working live demo: runs end to end, and cached answers keep it fast on bad Wi-Fi.
- Useful to real residents: no sign-up, plain language, every claim checkable in one click.

## 10. Limits and what's next

Be upfront about limits:
- Districts come from the zip code, not your exact address.
- The first lookup for a new question takes 11 to 22 seconds.
- Records are only as good as the public sources Tavily finds.
Next steps: exact districts from your address (official council boundaries plus Open States), side-by-side candidate comparison, Spanish, and alerts when your ballot changes.

## 11. Thank you + Q&A

Thank you. The code is at github.com/CarrKaden/Hackathon-Team-Submission.
Then take questions. Likely ones:
- Hallucinations? Search comes first, every claim has a source, and links Tavily didn't return are removed.
- Cost? Answers are cached for 6 hours to 7 days, and repeat clicks cost nothing.
- Bias? Same prompt for every candidate, facts only, no adjectives.

## If something goes wrong

- **Video won't play in the .pptx:** use the `.key`, or play `demo.mp4` from this folder.
- **Live site is down:** the demo video covers the full flow. The live link only works while the laptop running the server and tunnel is awake.
- **Projector only takes a PDF:** use `PoliticianTrackerATX.pdf`. It shows a still frame where the video would be.
