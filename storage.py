"""Motion Studio storage layer (v16).

Hybrid, বাস্তব রূপে:
- ``DATABASE_URL`` env থাকলে external Postgres (Supabase) সরাসরি primary —
  redeploy/server বদলালেও data থাকে। Driver pg8000 (pure Python, binary
  compile লাগে না, Render free-তে চলে)।
- ``DATABASE_URL`` না থাকলে আগের SQLite (stdlib) fallback।
- DATABASE_URL আছে কিন্তু Postgres-এ পৌঁছানো যাচ্ছে না হলে app থামবে না:
  SQLite-এ নেমে যাবে, কিন্তু status-এ সৎভাবে warning দেখাবে (চুপচাপ নয়)।
- Postgres table-গুলোর নাম ``motion_`` prefix-সহ, যাতে একই Supabase
  project-এ n8n-এর table-এর সঙ্গে ধাক্কা না লাগে। নতুন schema/project
  লাগে না; প্রথম চালুতে table নিজে তৈরি হয়।
- Postgres খালি থাকলে পুরনো local data (SQLite বা legacy store.json)
  একবার migrate হয়ে ওঠে, যাতে live করার দিন data হারায় না।

বাকি app শুধু ``load``/``save`` + voice-metadata helper ব্যবহার করে,
backend বদলালে server.py ছোঁয়া লাগে না।
"""
import json
import os
import sqlite3
import threading
from pathlib import Path
from urllib.parse import unquote, urlparse

BASE = Path(__file__).resolve().parent

COLLECTIONS = ("projects", "triggers", "queue", "publish_queue",
               "custom_styles", "favorites", "used_topics", "assistant_log")


def _schema(prefix):
    return f"""
CREATE TABLE IF NOT EXISTS {prefix}meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS {prefix}collections (
    name TEXT NOT NULL, position INTEGER NOT NULL, item_id TEXT,
    data TEXT NOT NULL, PRIMARY KEY (name, position));
CREATE INDEX IF NOT EXISTS idx_{prefix}collections_item
    ON {prefix}collections (name, item_id);
CREATE TABLE IF NOT EXISTS {prefix}kv (key TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS {prefix}voice_samples (
    slot TEXT PRIMARY KEY, data TEXT NOT NULL);
"""


def db_path():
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


def database_url():
    return os.environ.get("DATABASE_URL", "").strip()


class _StoreLogic:
    """load/save/voice-metadata-এর সাধারণ logic; backend শুধু _run/_query
    আর placeholder দেয়। এক transaction-এ পুরো store লেখা হয়।"""
    prefix = ""
    ph = "?"

    def _exec(self, con, sql, params=()):
        raise NotImplementedError

    def _many(self, con, sql, rows):
        for r in rows:
            self._exec(con, sql, r)

    def _tx(self):
        raise NotImplementedError

    def load(self):
        with self._tx() as con:
            rows = self._exec(con, f"SELECT key, data FROM {self.prefix}kv")
            coll = self._exec(
                con, f"SELECT name, data FROM {self.prefix}collections "
                     "ORDER BY name, position")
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
        p = self.ph
        with self._lock, self._tx() as con:
            self._exec(con, f"DELETE FROM {self.prefix}collections")
            self._exec(con, f"DELETE FROM {self.prefix}kv")
            for name in COLLECTIONS:
                items = store.get(name) or []
                self._many(
                    con,
                    f"INSERT INTO {self.prefix}collections VALUES ({p},{p},{p},{p})",
                    [(name, i,
                      str(it.get("id")) if isinstance(it, dict) and it.get("id") else None,
                      json.dumps(it, ensure_ascii=False))
                     for i, it in enumerate(items)])
            self._many(
                con, f"INSERT INTO {self.prefix}kv VALUES ({p},{p})",
                [(k, json.dumps(v, ensure_ascii=False))
                 for k, v in store.items() if k not in COLLECTIONS])

    def _meta_set(self, key, value):
        p = self.ph
        with self._tx() as con:
            self._exec(con, f"DELETE FROM {self.prefix}meta WHERE key={p}", (key,))
            self._exec(con, f"INSERT INTO {self.prefix}meta VALUES ({p},{p})",
                       (key, value))

    def _meta(self):
        with self._tx() as con:
            return dict(self._exec(
                con, f"SELECT key, value FROM {self.prefix}meta"))

    def migrate_legacy_json(self, json_path=None):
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
        self._meta_set("migrated_from", str(p))
        return True

    def save_voice_metadata(self, manifest, slots):
        p = self.ph
        with self._lock, self._tx() as con:
            self._exec(con, f"DELETE FROM {self.prefix}voice_samples")
            self._exec(
                con, f"INSERT INTO {self.prefix}voice_samples VALUES ({p},{p})",
                ("manifest", json.dumps(manifest or {}, ensure_ascii=False)))
            self._many(
                con, f"INSERT INTO {self.prefix}voice_samples VALUES ({p},{p})",
                [(f"slot-{s.get('slot')}",
                  json.dumps(s, ensure_ascii=False)) for s in slots or []])

    def load_voice_metadata(self):
        with self._tx() as con:
            rows = dict(self._exec(
                con, f"SELECT slot, data FROM {self.prefix}voice_samples"))
        if not rows:
            return None
        manifest = json.loads(rows.get("manifest") or "{}")
        slots = [json.loads(v) for k, v in sorted(rows.items())
                 if k.startswith("slot-")]
        return {"manifest": manifest, "slots": slots}

    def _counts(self):
        with self._tx() as con:
            return {name: int(n) for name, n in self._exec(
                con, f"SELECT name, COUNT(*) FROM {self.prefix}collections "
                     "GROUP BY name")}


class SQLiteBackend(_StoreLogic):
    """এক operation-এ এক connection: ThreadingHTTPServer-safe, WAL।"""
    prefix = ""
    ph = "?"

    def __init__(self, path=None):
        self.path = Path(path) if path else db_path()
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.executescript(_schema(""))
            con.execute("INSERT OR IGNORE INTO meta VALUES ('schema','1')")
            con.execute("INSERT OR IGNORE INTO meta VALUES ('backend','sqlite')")

    def _connect(self):
        con = sqlite3.connect(str(self.path), timeout=30)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        return con

    def _tx(self):
        return _SqliteTx(self._connect())

    def _exec(self, con, sql, params=()):
        return con.execute(sql, params).fetchall()

    def status(self):
        meta = self._meta()
        return {"backend": "sqlite", "path": str(self.path),
                "counts": self._counts(),
                "migrated_from": meta.get("migrated_from"),
                "note": ("SQLite process restart-এ data রাখে; Render free "
                         "ephemeral disk-এ redeploy-এ file মুছতে পারে — "
                         "স্থায়ী storage-এর জন্য DATABASE_URL (Postgres) বসাও।")}


class _SqliteTx:
    def __init__(self, con):
        self.con = con

    def __enter__(self):
        return self.con

    def __exit__(self, exc, *a):
        try:
            if exc is None:
                self.con.commit()
            else:
                self.con.rollback()
        finally:
            self.con.close()
        return False


class PostgresBackend(_StoreLogic):
    """External Postgres (Supabase) via pg8000 — pure Python driver,
    Render free-তে binary ছাড়াই চলে। Table নাম motion_ prefix-সহ।"""
    prefix = "motion_"
    ph = "%s"

    def __init__(self, url=None, connect=None):
        self.url = url or database_url()
        if not self.url:
            raise ValueError("DATABASE_URL নেই")
        self._connect_fn = connect  # test-এ fake বসানো যায়
        self._lock = threading.Lock()
        u = urlparse(self.url)
        self.host = u.hostname or ""
        self._params = {
            "user": unquote(u.username or ""),
            "password": unquote(u.password or ""),
            "host": self.host,
            "port": u.port or 5432,
            "database": (u.path or "/postgres").lstrip("/") or "postgres",
        }
        # Supabase pooler/direct দুটোতেই SSL লাগে; localhost test-এ নয়
        self._ssl = self.host not in ("localhost", "127.0.0.1", "")
        self._ssl_unverified = False  # cert যাচাই ব্যর্থ হলে True হয় (নিচে দেখো)
        with self._tx() as con:
            for stmt in _schema(self.prefix).split(";"):
                if stmt.strip():
                    self._exec(con, stmt)
            self._exec(con, "INSERT INTO motion_meta VALUES (%s,%s) "
                            "ON CONFLICT (key) DO NOTHING", ("schema", "1"))
            self._exec(con, "INSERT INTO motion_meta VALUES (%s,%s) "
                            "ON CONFLICT (key) DO NOTHING", ("backend", "postgres"))

    def _ssl_context(self, verified=True):
        import ssl
        if not verified:
            # Supabase pooler-এর cert Supabase-এর নিজস্ব CA দিয়ে সই করা,
            # system default CA bundle-এ নেই — তাই default context-এ
            # SSLCertVerificationError হয় (live v16-তে প্রমাণিত; n8n-ও
            # একই কারণে DB_POSTGRESDB_SSL_REJECT_UNAUTHORIZED=false চালায়)।
            # এখানে unverified শুধু DATABASE_URL-এর এই host-এর connection-এই
            # ব্যবহার হয়, তাও প্রথমে verified চেষ্টা ব্যর্থ হলেই; encryption
            # থাকে, শুধু cert-এর পরিচয় যাচাই হয় না। MOTION_DB_SSL_CA env-এ
            # Supabase CA cert-এর path বসালে পুরো যাচাইসহই চলবে।
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            return ctx
        ca = os.environ.get("MOTION_DB_SSL_CA", "").strip()
        return ssl.create_default_context(cafile=ca or None)

    def _connect(self):
        if self._connect_fn:
            return self._connect_fn(**self._params)
        import pg8000
        import ssl
        kw = dict(self._params, timeout=20)
        if not self._ssl:
            return pg8000.connect(**kw)
        if self._ssl_unverified:
            kw["ssl_context"] = self._ssl_context(verified=False)
            return pg8000.connect(**kw)
        kw["ssl_context"] = self._ssl_context(verified=True)
        try:
            return pg8000.connect(**kw)
        except ssl.SSLCertVerificationError:
            # শুধু cert যাচাই ব্যর্থ হলেই unverified-এ নামো (কারণ উপরে);
            # অন্য error (password/network) আগের মতোই উপরে যাবে।
            self._ssl_unverified = True
            kw["ssl_context"] = self._ssl_context(verified=False)
            return pg8000.connect(**kw)

    def _tx(self):
        return _PgTx(self._connect())

    def _exec(self, con, sql, params=()):
        cur = con.cursor()
        cur.execute(sql, params)
        try:
            return cur.fetchall()
        except Exception:
            return []  # INSERT/DELETE-এ result নেই

    def migrate_from_sqlite(self):
        """Postgres খালি থাকলে পুরনো local SQLite/JSON একবার তুলে নাও।"""
        if self.load() is not None:
            return False
        try:
            local = SQLiteBackend()
            data = local.load()
            if data:
                self.save(data)
                meta = local.load_voice_metadata()
                if meta:
                    self.save_voice_metadata(meta["manifest"], meta["slots"])
                self._meta_set("migrated_from", f"sqlite:{local.path}")
                return True
        except Exception:
            pass
        return self.migrate_legacy_json()

    def status(self):
        meta = self._meta()
        return {"backend": "postgres", "host": self.host,
                "ssl": ("unverified (Supabase CA default bundle-এ নেই)"
                        if self._ssl_unverified else
                        "verified" if self._ssl else "off (local)"),
                "counts": self._counts(),
                "migrated_from": meta.get("migrated_from"),
                "note": ("External Postgres (Supabase) — redeploy/server "
                         "বদলালেও data থাকে। Table: motion_* prefix।")}


class _PgTx:
    def __init__(self, con):
        self.con = con

    def __enter__(self):
        return self.con

    def __exit__(self, exc, *a):
        try:
            if exc is None:
                self.con.commit()
            else:
                self.con.rollback()
        finally:
            self.con.close()
        return False


_BACKEND = None
_BACKEND_LOCK = threading.Lock()
_FALLBACK_WARNING = None


def backend():
    """DATABASE_URL থাকলে Postgres; পৌঁছানো না গেলে SQLite + সৎ warning।
    না থাকলে SQLite।"""
    global _BACKEND, _FALLBACK_WARNING
    with _BACKEND_LOCK:
        if _BACKEND is None:
            if database_url():
                try:
                    _BACKEND = PostgresBackend()
                    _BACKEND.migrate_from_sqlite()
                except Exception as e:
                    # pipeline থামবে না, কিন্তু চুপচাপও নয়
                    _FALLBACK_WARNING = (
                        "DATABASE_URL আছে কিন্তু Postgres-এ পৌঁছানো যায়নি "
                        f"({type(e).__name__}) — আপাতত SQLite চলছে, "
                        "data স্থায়ী নয়। DATABASE_URL যাচাই করো।")
                    _BACKEND = None
            if _BACKEND is None:
                _BACKEND = SQLiteBackend()
                _BACKEND.migrate_legacy_json()
                if _FALLBACK_WARNING:
                    base_status = _BACKEND.status
                    _BACKEND.status = lambda: {**base_status(),
                                               "warning": _FALLBACK_WARNING}
        return _BACKEND
