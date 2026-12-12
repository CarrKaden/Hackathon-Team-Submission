"""SQLite storage so the same question never calls Claude or Tavily twice.

Two layers of caching:
1. lookups: the finished answer for a lookup (elections for a zip, candidates for
   an election, a politician's track record). A repeat request is answered from here.
2. tavily_calls: every raw Tavily search/extract, keyed by its exact arguments.
   Different lookups that run the same search reuse the stored result.

Elections and politicians are also stored as rows with stable ids, so the client
can link to /election/<id> and /politician/<id>.

SQLite is one file, needs no server, and handles a hackathon's traffic easily.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "politiciantracker.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS lookups (
    kind       TEXT NOT NULL,          -- 'elections' | 'candidates' | 'track_record'
    key        TEXT NOT NULL,          -- e.g. zip code, election id, politician id
    data       TEXT NOT NULL,          -- JSON answer
    created_at REAL NOT NULL,
    PRIMARY KEY (kind, key)
);
CREATE TABLE IF NOT EXISTS tavily_calls (
    hash       TEXT PRIMARY KEY,       -- sha256 of tool name + arguments
    tool       TEXT NOT NULL,
    args       TEXT NOT NULL,
    result     TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS elections (
    id         TEXT PRIMARY KEY,
    zip        TEXT NOT NULL,
    data       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS politicians (
    id          TEXT PRIMARY KEY,
    election_id TEXT NOT NULL,
    data        TEXT NOT NULL
);
"""


def make_id(*parts: str) -> str:
    """Short stable id from text, e.g. make_id('78704', 'Runoff', '2026-12-12')."""
    text = "|".join(" ".join(p.lower().split()) for p in parts)
    return hashlib.sha256(text.encode()).hexdigest()[:12]


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL")  # readers don't block the writer
        conn.executescript(SCHEMA)


# ---------- finished lookups ----------

# Counts since the server started, shown on the Database page.
counters = {"lookup_hits": 0, "lookup_misses": 0, "tavily_hits": 0, "tavily_misses": 0}
_locks: dict[tuple[str, str], threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(kind: str, key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault((kind, key), threading.Lock())


def get_lookup(kind: str, key: str, max_age: float) -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT data, created_at FROM lookups WHERE kind = ? AND key = ?", (kind, key)
        ).fetchone()
    if row and time.time() - row[1] < max_age:
        return json.loads(row[0])
    return None


def save_lookup(kind: str, key: str, data: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO lookups (kind, key, data, created_at) VALUES (?, ?, ?, ?)",
            (kind, key, json.dumps(data), time.time()),
        )


def cached_lookup(kind: str, key: str, max_age: float, compute, refresh: bool = False) -> dict:
    """Return the stored answer, or compute it once and store it.

    A per-key lock means two people clicking the same zip at once trigger one
    Claude run; the second waits and then reads the stored answer.
    """
    if not refresh and (hit := get_lookup(kind, key, max_age)):
        counters["lookup_hits"] += 1
        return {**hit, "cached": True, "storage": "SQLite"}
    with _lock_for(kind, key):
        if not refresh and (hit := get_lookup(kind, key, max_age)):
            counters["lookup_hits"] += 1
            return {**hit, "cached": True, "storage": "SQLite"}
        counters["lookup_misses"] += 1
        data = compute()
        save_lookup(kind, key, data)
        return {**data, "cached": False, "storage": "SQLite"}


# ---------- raw Tavily calls ----------

TAVILY_MAX_AGE = 24 * 60 * 60


def tavily_cached(tool: str, args: dict, call) -> dict:
    """Return a stored Tavily result for these exact arguments, or call Tavily and store it."""
    args_json = json.dumps(args, sort_keys=True)
    digest = hashlib.sha256(f"{tool}:{args_json}".encode()).hexdigest()
    with connect() as conn:
        row = conn.execute("SELECT result, created_at FROM tavily_calls WHERE hash = ?", (digest,)).fetchone()
    if row and time.time() - row[1] < TAVILY_MAX_AGE:
        counters["tavily_hits"] += 1
        return json.loads(row[0])
    counters["tavily_misses"] += 1
    result = call()
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO tavily_calls (hash, tool, args, result, created_at) VALUES (?, ?, ?, ?, ?)",
            (digest, tool, args_json, json.dumps(result), time.time()),
        )
    return result


# ---------- elections and politicians ----------

def save_election(election_id: str, zip_code: str, election: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO elections (id, zip, data) VALUES (?, ?, ?)",
            (election_id, zip_code, json.dumps(election)),
        )


def get_election(election_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT zip, data FROM elections WHERE id = ?", (election_id,)).fetchone()
    return {**json.loads(row[1]), "zip": row[0]} if row else None


def save_politician(politician_id: str, election_id: str, politician: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO politicians (id, election_id, data) VALUES (?, ?, ?)",
            (politician_id, election_id, json.dumps(politician)),
        )


def get_politician(politician_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT election_id, data FROM politicians WHERE id = ?", (politician_id,)).fetchone()
    return {**json.loads(row[1]), "election_id": row[0]} if row else None


def stats() -> dict:
    with connect() as conn:
        lookups = dict(conn.execute("SELECT kind, COUNT(*) FROM lookups GROUP BY kind").fetchall())
        tavily = conn.execute("SELECT COUNT(*) FROM tavily_calls").fetchone()[0]
    return {"lookups": lookups, "tavily_calls": tavily}


def overview() -> dict:
    """Everything the Database page shows: which database, its size, and what is stored."""
    with connect() as conn:
        tables = {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("lookups", "tavily_calls", "elections", "politicians")
        }
        rows = conn.execute(
            """
            SELECT l.kind, l.key, l.created_at,
                   json_extract(e.data, '$.name') AS election_name,
                   json_extract(p.data, '$.name') AS politician_name
            FROM lookups l
            LEFT JOIN elections e ON l.kind = 'candidates' AND e.id = l.key
            LEFT JOIN politicians p ON l.kind = 'track_record' AND p.id = l.key
            ORDER BY l.created_at DESC
            """
        ).fetchall()
        searches = conn.execute(
            "SELECT tool, args, created_at FROM tavily_calls ORDER BY created_at DESC LIMIT 25"
        ).fetchall()
    files = [DB_PATH, DB_PATH.with_name(DB_PATH.name + "-wal")]
    return {
        "engine": "SQLite",
        "version": sqlite3.sqlite_version,
        "file": str(DB_PATH.relative_to(Path(__file__).parent.parent)),
        "size_bytes": sum(f.stat().st_size for f in files if f.exists()),
        "tables": tables,
        "since_server_start": counters,
        "lookups": [
            {
                "kind": kind,
                "key": key,
                "label": {"elections": f"Zip {key}"}.get(kind) or election_name or politician_name or key,
                "saved_at": created_at,
            }
            for kind, key, created_at, election_name, politician_name in rows
        ],
        "recent_tavily_calls": [
            {"tool": tool, "args": json.loads(args), "saved_at": created_at} for tool, args, created_at in searches
        ],
    }
