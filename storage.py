"""Motion Studio storage layer (v15).

SQLite (Python stdlib only) is the default backend.  The rest of the app only
talks to ``load_store``/``save_store`` plus the small voice-metadata helpers,
so a future Postgres backend can implement the same three operations without
touching server.py's business logic.

Honest limit: on Render's free ephemeral disk the SQLite file itself can be
wiped by a redeploy/restart of the instance.  SQLite fixes restart-of-process
persistence, concurrent-write corruption and gives a real schema; permanent
storage still needs an external Postgres (MOTION_DB_PATH points elsewhere, or
swap this backend).  Legacy ``data/store.json`` is migrated once, on first
open, when the database is still empty.
"""
import json
import os
import sqlite3
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parent

# Collections stored as ordered JSON rows; everything else in the store dict
# (settings, topics_cache, ...) goes to the kv table as JSON.
COLLECTIONS = ("projects", "triggers", "queue", "publish_queue",
               "custom_styles", "favorites", "used_topics", "assistant_log")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS collections (
    name TEXT NOT NULL, position INTEGER NOT NULL, item_id TEXT,
    data TEXT NOT NULL, PRIMARY KEY (name, position));
CREATE INDEX IF NOT EXISTS idx_collections_item
    ON collections (name, item_id);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS voice_samples (
    slot TEXT PRIMARY KEY, data TEXT NOT NULL);
"""


def db_path():
    """MOTION_DB_PATH wins; else beside a custom MOTION_DATA (tests), else
    the app folder's data/motion.db."""
    env = os.environ.get("MOTION_DB_PATH", "").strip()
    if env:
        return Path(env)
    legacy = os.environ.get("MOTION_DATA", "").strip()
    if legacy:
        return Path(legacy).with_suffix(".db")
    return BASE / "data" / "motion.db"


def legacy_json_path():
    env = os.environ.get("MOTION_DATA", "").strip()
    return Path(env) if env else BASE / "data" / "store.json"


class SQLiteBackend:
    """One connection per operation: ThreadingHTTPServer-safe, WAL so a
    render thread saving never blocks a status read for long."""

    def __init__(self, path=None):
        self.path = Path(path) if path else db_path()
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.executescript(_SCHEMA)
            con.execute("INSERT OR IGNORE INTO meta VALUES ('schema','1')")
            con.execute("INSERT OR IGNORE INTO meta VALUES ('backend','sqlite')")

    def _connect(self):
        con = sqlite3.connect(str(self.path), timeout=30)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        return con

    # -- whole-store load/save (the interface server.py uses) --------------
    def load(self):
        """Return the stored dict, or None when the DB has no store yet."""
        with self._connect() as con:
            rows = con.execute("SELECT key, data FROM kv").fetchall()
            coll = con.execute(
                "SELECT name, data FROM collections ORDER BY name, position"
            ).fetchall()
        if not rows and not coll:
            return None
        store = {}
        for name, data in coll:
            store.setdefault(name, []).append(json.loads(data))
        for name in COLLECTIONS:
            store.setdefault(name, [])
        for key, data in rows:
            store[key] = json.loads(data)
        return store

    def save(self, store):
        with self._lock, self._connect() as con:
            with con:  # single transaction: never a half-written store
                con.execute("DELETE FROM collections")
                con.execute("DELETE FROM kv")
                for name in COLLECTIONS:
                    items = store.get(name) or []
                    con.executemany(
                        "INSERT INTO collections VALUES (?,?,?,?)",
                        [(name, i,
                          str(it.get("id")) if isinstance(it, dict) and it.get("id") else None,
                          json.dumps(it, ensure_ascii=False))
                         for i, it in enumerate(items)])
                con.executemany(
                    "INSERT INTO kv VALUES (?,?)",
                    [(k, json.dumps(v, ensure_ascii=False))
                     for k, v in store.items() if k not in COLLECTIONS])

    def migrate_legacy_json(self, json_path=None):
        """First open only: import data/store.json if the DB is empty.
        Returns True when a migration happened."""
        if self.load() is not None:
            return False
        p = Path(json_path) if json_path else legacy_json_path()
        if not p.exists():
            return False
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return False
        if not isinstance(data, dict):
            return False
        self.save(data)
        with self._connect() as con:
            with con:
                con.execute("INSERT OR REPLACE INTO meta VALUES "
                            "('migrated_from', ?)", (str(p),))
        return True

    # -- voice sample metadata (audio files stay on disk) ------------------
    def save_voice_metadata(self, manifest, slots):
        with self._lock, self._connect() as con:
            with con:
                con.execute("DELETE FROM voice_samples")
                con.execute("INSERT INTO voice_samples VALUES ('manifest', ?)",
                            (json.dumps(manifest or {}, ensure_ascii=False),))
                con.executemany(
                    "INSERT INTO voice_samples VALUES (?,?)",
                    [(f"slot-{s.get('slot')}",
                      json.dumps(s, ensure_ascii=False)) for s in slots or []])

    def load_voice_metadata(self):
        with self._connect() as con:
            rows = dict(con.execute(
                "SELECT slot, data FROM voice_samples").fetchall())
        if not rows:
            return None
        manifest = json.loads(rows.get("manifest") or "{}")
        slots = [json.loads(v) for k, v in sorted(rows.items())
                 if k.startswith("slot-")]
        return {"manifest": manifest, "slots": slots}

    def status(self):
        with self._connect() as con:
            counts = dict(con.execute(
                "SELECT name, COUNT(*) FROM collections GROUP BY name"))
            meta = dict(con.execute("SELECT key, value FROM meta"))
        return {"backend": "sqlite", "path": str(self.path),
                "counts": counts, "migrated_from": meta.get("migrated_from"),
                "note": ("SQLite process restart-এ data রাখে; Render free "
                         "ephemeral disk-এ redeploy-এ file মুছতে পারে — "
                         "স্থায়ী storage-এর জন্য বাইরের Postgres লাগবে।")}


_BACKEND = None
_BACKEND_LOCK = threading.Lock()


def backend():
    global _BACKEND
    with _BACKEND_LOCK:
        if _BACKEND is None:
            _BACKEND = SQLiteBackend()
            _BACKEND.migrate_legacy_json()
        return _BACKEND
