"""The three lookups: elections for a zip, candidates for an election, a politician's track record.

Each one is cached in SQLite (see db.py), so a repeat request costs no API calls.
"""

from __future__ import annotations

import agent
import db

HOUR = 60 * 60
ELECTIONS_MAX_AGE = 6 * HOUR
CANDIDATES_MAX_AGE = 6 * HOUR
TRACK_RECORD_MAX_AGE = 7 * 24 * HOUR

OFFICIAL_SOURCES = (
    "Prefer official sources: votetravis.gov (Travis County Clerk), austintexas.gov (City Clerk), "
    "sos.texas.gov (Texas Secretary of State). Ballotpedia and local news are fine as backup."
)

# ---------- 1. Elections for a zip ----------

ELECTIONS_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "description": "One or two plain sentences."},
        "elections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "date": {"type": "string", "description": "YYYY-MM-DD, or empty if not set yet."},
                    "kind": {
                        "type": "string",
                        "enum": ["primary", "primary_runoff", "general", "runoff", "special", "local", "other"],
                    },
                    "level": {"type": "string", "enum": ["federal", "state", "county", "city", "school", "mixed"]},
                    "early_voting": {"type": "string", "description": "Dates as written, or empty."},
                    "races": {"type": "array", "items": {"type": "string"}},
                    "source_urls": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["name", "date", "kind", "level", "early_voting", "races", "source_urls"],
                "additionalProperties": False,
            },
        },
        "district_note": {
            "type": "string",
            "description": "Which districts this zip falls in, and a warning if it spans more than one.",
        },
    },
    "required": ["summary", "elections", "district_note"],
    "additionalProperties": False,
}

ELECTIONS_SYSTEM = f"""You find upcoming elections for a zip code in Austin / Travis County, Texas.
{OFFICIAL_SOURCES}
- Only list elections dated today or later. If none are scheduled, return an empty list and say so in the summary.
- List the races on the ballot for this zip when sources show them (for example "U.S. House TX-37", \
"Austin City Council District 9"). Only include races voters in this zip could have on their ballot.
- Zip codes can span several districts. Say so in district_note when that applies.
- Every election needs at least one source URL."""


def elections(zip_code: str, refresh: bool = False) -> dict:
    def compute():
        data = agent.run(ELECTIONS_SYSTEM, f"List upcoming elections for Austin, TX zip code {zip_code}.", ELECTIONS_SCHEMA)
        data["zip"] = zip_code
        for election in data["elections"]:
            election["id"] = db.make_id(zip_code, election["name"], election["date"])
            db.save_election(election["id"], zip_code, {**election, "district_note": data["district_note"]})
        return data

    return db.cached_lookup("elections", zip_code, ELECTIONS_MAX_AGE, compute, refresh)


# ---------- 2. Candidates for an election ----------

SOURCE_LIST = {"type": "array", "items": {"type": "string"}}

CANDIDATES_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "description": "One or two plain sentences."},
        "races": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "race": {"type": "string", "description": 'e.g. "Austin City Council District 9"'},
                    "partisan": {"type": "boolean", "description": "False for nonpartisan races like city council."},
                    "candidates": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "party": {
                                    "type": "string",
                                    "description": 'e.g. "Republican", "Democratic", "Libertarian", "Green", '
                                    '"Independent", or "Nonpartisan" for nonpartisan races.',
                                },
                                "incumbent": {"type": "boolean"},
                                "current_role": {"type": "string", "description": "Current job or office, or empty."},
                                "website": {"type": "string", "description": "Campaign site URL, or empty."},
                                "source_urls": SOURCE_LIST,
                            },
                            "required": ["name", "party", "incumbent", "current_role", "website", "source_urls"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["race", "partisan", "candidates"],
                "additionalProperties": False,
            },
        },
        "note": {"type": "string", "description": "Anything the voter should know, e.g. filing not closed yet."},
    },
    "required": ["summary", "races", "note"],
    "additionalProperties": False,
}

CANDIDATES_SYSTEM = f"""You list the candidates on the ballot for one election in Austin / Travis County, Texas.
{OFFICIAL_SOURCES}
- Group candidates by race. Only include races voters in the given zip could have on their ballot.
- List every candidate in a race, in ballot order if sources give it.
- Use "Nonpartisan" as the party for nonpartisan races (Austin City Council, school boards and similar).
- If candidate filing has not closed or no candidates are known yet, return an empty races list and explain in note.
- Every candidate needs at least one source URL."""


def candidates(election_id: str, refresh: bool = False) -> dict:
    election = db.get_election(election_id)
    if election is None:
        raise LookupError("Election not found. Look up its zip code first.")

    def compute():
        races = ", ".join(election["races"]) or "not listed yet"
        prompt = (
            f"Election: {election['name']} on {election['date'] or 'a date not yet set'}. "
            f"Voter's zip code: {election['zip']} (Austin, TX). Known races: {races}. "
            f"District note: {election.get('district_note', '')} "
            "List the candidates in each race on this voter's ballot."
        )
        data = agent.run(CANDIDATES_SYSTEM, prompt, CANDIDATES_SCHEMA, max_rounds=7)
        for race in data["races"]:
            for person in race["candidates"]:
                person["id"] = db.make_id(person["name"], race["race"])
                db.save_politician(person["id"], election_id, {**person, "race": race["race"], "election": election["name"]})
        return data

    data = db.cached_lookup("candidates", election_id, CANDIDATES_MAX_AGE, compute, refresh)
    return {**data, "election": election}


# ---------- 3. A politician's track record ----------

TRACK_RECORD_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "description": "Two or three neutral sentences: who they are and their main record."},
        "offices_held": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "years": {"type": "string", "description": 'e.g. "2023–present"'},
                    "source_urls": SOURCE_LIST,
                },
                "required": ["title", "years", "source_urls"],
                "additionalProperties": False,
            },
        },
        "record": {
            "type": "array",
            "description": "Votes cast, bills or ordinances sponsored, and other official actions. Most important first.",
            "items": {
                "type": "object",
                "properties": {
                    "date": {"type": "string", "description": "YYYY-MM-DD, YYYY-MM or YYYY, or empty."},
                    "action": {"type": "string", "description": 'e.g. "Voted yes", "Sponsored", "Voted no"'},
                    "item": {"type": "string", "description": "What the vote or action was about, in plain words."},
                    "topic": {"type": "string", "description": 'One or two words, e.g. "Housing", "Budget".'},
                    "source_urls": SOURCE_LIST,
                },
                "required": ["date", "action", "item", "topic", "source_urls"],
                "additionalProperties": False,
            },
        },
        "positions": {
            "type": "array",
            "description": "Stated positions from their campaign site, questionnaires or interviews.",
            "items": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string"},
                    "position": {"type": "string", "description": "Their position in plain, neutral words."},
                    "source_urls": SOURCE_LIST,
                },
                "required": ["topic", "position", "source_urls"],
                "additionalProperties": False,
            },
        },
        "note": {"type": "string", "description": "Gaps in the record, e.g. first-time candidate with no votes."},
    },
    "required": ["summary", "offices_held", "record", "positions", "note"],
    "additionalProperties": False,
}

TRACK_RECORD_SYSTEM = """You build a neutral, sourced track record for one political candidate in Austin / Travis County, Texas.
Good sources: official meeting minutes and votes (austintexas.gov, capitol.texas.gov, congress.gov), \
Ballotpedia, the candidate's own campaign site, League of Women Voters guides, and local news.
- record: up to 8 votes, sponsored measures or official actions, most significant first. Only incumbents and \
former officeholders have these; leave empty for first-time candidates.
- positions: up to 6 stated positions, in their own framing, from their site, questionnaires or interviews.
- Be sure the sources are about this person and not someone with the same name.
- Do not rate, rank or characterize the candidate. Describe what they did or said."""


def track_record(politician_id: str, refresh: bool = False) -> dict:
    person = db.get_politician(politician_id)
    if person is None:
        raise LookupError("Politician not found. Open their election first.")

    def compute():
        prompt = (
            f"Candidate: {person['name']} ({person['party']}), running for {person['race']} "
            f"in the {person['election']}. Incumbent: {'yes' if person['incumbent'] else 'no'}. "
            f"Current role: {person['current_role'] or 'unknown'}. Build their track record."
        )
        return agent.run(TRACK_RECORD_SYSTEM, prompt, TRACK_RECORD_SCHEMA, max_rounds=7)

    data = db.cached_lookup("track_record", politician_id, TRACK_RECORD_MAX_AGE, compute, refresh)
    return {**data, "politician": person}
