"""SQLite-backed user store: accounts, preferences (explicit + inferred) and trip history.

Every query is parameterised and scoped by user_id. user_id only ever comes from the verified
JWT (never from request bodies or LLM output), so one user can't read another's memory.
"""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone

from config.settings import Settings
from schemas import ALL_PREF_FIELDS, Preferences

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, pw_hash TEXT NOT NULL,
  tier TEXT NOT NULL DEFAULT 'standard', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS prefs(
  user_id TEXT NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL,
  source TEXT NOT NULL CHECK(source IN ('explicit','inferred')),
  confidence REAL NOT NULL DEFAULT 1.0, evidence INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL,
  PRIMARY KEY(user_id, field), FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS trips(
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, destination TEXT, days INTEGER, season TEXT,
  hotel_stars INTEGER, budget_level TEXT, cabin TEXT, total_usd REAL, created_at TEXT NOT NULL,
  FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS idx_trips_user ON trips(user_id, created_at);
"""

# Preference fields that can be inferred from past trips (value is categorical).
_INFERABLE = {"hotel_stars": "hotel_stars", "season": "season", "budget_level": "budget_level", "cabin": "cabin"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class UserStore:
    def __init__(self, settings: Settings, db_path: str | None = None):
        self.s = settings
        self.path = db_path or settings.db_path
        if self.path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        self._keep = sqlite3.connect(self.path, check_same_thread=False) if self.path == ":memory:" else None
        with self._conn() as c:
            c.executescript(_SCHEMA)

    @contextmanager
    def _conn(self):
        conn = self._keep or sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            if not self._keep:
                conn.close()

    # ---- accounts -------------------------------------------------------------------------
    def create_user(self, email: str, pw_hash: str, tier: str = "standard") -> str:
        uid = uuid.uuid4().hex
        with self._conn() as c:
            c.execute("INSERT INTO users(id,email,pw_hash,tier,created_at) VALUES(?,?,?,?,?)",
                      (uid, email.lower().strip(), pw_hash, tier, _now()))
        return uid

    def get_user_by_email(self, email: str) -> dict | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM users WHERE email=?", (email.lower().strip(),)).fetchone()
        return dict(r) if r else None

    # ---- preferences ----------------------------------------------------------------------
    def get_preferences(self, user_id: str) -> dict[str, dict]:
        """{field: {value, source, confidence, evidence}}"""
        with self._conn() as c:
            rows = c.execute("SELECT * FROM prefs WHERE user_id=?", (user_id,)).fetchall()
        return {r["field"]: {"value": json.loads(r["value"]), "source": r["source"],
                             "confidence": r["confidence"], "evidence": r["evidence"]} for r in rows}

    def set_explicit(self, user_id: str, prefs: Preferences | dict) -> list[str]:
        known = prefs.known() if isinstance(prefs, Preferences) else Preferences(**prefs).known()
        with self._conn() as c:
            for f, v in known.items():
                if f not in ALL_PREF_FIELDS:
                    continue
                c.execute(
                    "INSERT INTO prefs(user_id,field,value,source,confidence,evidence,updated_at) "
                    "VALUES(?,?,?, 'explicit',1.0,0,?) ON CONFLICT(user_id,field) DO UPDATE SET "
                    "value=excluded.value, source='explicit', confidence=1.0, updated_at=excluded.updated_at",
                    (user_id, f, json.dumps(v), _now()))
        return list(known)

    def delete_preference(self, user_id: str, field: str) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM prefs WHERE user_id=? AND field=?", (user_id, field))

    def delete_user_data(self, user_id: str, keep_account: bool = True) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM prefs WHERE user_id=?", (user_id,))
            c.execute("DELETE FROM trips WHERE user_id=?", (user_id,))
            if not keep_account:
                c.execute("DELETE FROM users WHERE id=?", (user_id,))

    # ---- trips (episodic memory) ----------------------------------------------------------
    def record_trip(self, user_id: str, trip: dict) -> str:
        tid = uuid.uuid4().hex
        with self._conn() as c:
            c.execute(
                "INSERT INTO trips(id,user_id,destination,days,season,hotel_stars,budget_level,cabin,total_usd,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (tid, user_id, trip.get("destination"), trip.get("days"), trip.get("season"),
                 trip.get("hotel_stars"), trip.get("budget_level"), trip.get("cabin"),
                 trip.get("total_usd"), _now()))
        self.infer_preferences(user_id)
        return tid

    def list_trips(self, user_id: str, limit: int = 10) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM trips WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
                             (user_id, limit)).fetchall()
        return [dict(r) for r in rows]

    # ---- inference ------------------------------------------------------------------------
    def infer_preferences(self, user_id: str) -> dict[str, dict]:
        """Learn from approved trips: need >= min_evidence trips AND a dominant (>= min_share) value.
        Never overwrites an explicit preference."""
        trips = self.list_trips(user_id, limit=50)
        existing = self.get_preferences(user_id)
        learned: dict[str, dict] = {}
        with self._conn() as c:
            for field, col in _INFERABLE.items():
                if existing.get(field, {}).get("source") == "explicit":
                    continue
                vals = [t[col] for t in trips if t.get(col) is not None]
                if len(vals) < self.s.infer_min_evidence:
                    continue
                value, count = Counter(vals).most_common(1)[0]
                share = count / len(vals)
                if share < self.s.infer_min_share:
                    c.execute("DELETE FROM prefs WHERE user_id=? AND field=? AND source='inferred'", (user_id, field))
                    continue
                c.execute(
                    "INSERT INTO prefs(user_id,field,value,source,confidence,evidence,updated_at) "
                    "VALUES(?,?,?, 'inferred',?,?,?) ON CONFLICT(user_id,field) DO UPDATE SET "
                    "value=excluded.value, confidence=excluded.confidence, evidence=excluded.evidence, "
                    "updated_at=excluded.updated_at WHERE prefs.source='inferred'",
                    (user_id, field, json.dumps(value), round(share, 2), len(vals), _now()))
                learned[field] = {"value": value, "confidence": round(share, 2), "evidence": len(vals)}
        return learned
