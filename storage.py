"""Motion Studio storage layer (v17 foundation).

v17 data-loss সুরক্ষা:
- load ব্যর্থ হলে (corrupt row / DB error) save আটকে যায় — খালি default
  store দিয়ে আসল data overwrite করা যাবে না। ইচ্ছা করে reset করতে হলে
  ``save(store, force=True)`` (SQLite-এ আগে .bak backup)।
- প্রতিটা save-এ ``store_version`` conflict check: অন্য process/instance
  মাঝখানে save করে থাকলে পুরনো copy দিয়ে overwrite নয়, conflict error।
- পুরো store DELETE+reinsert নয়: বদলানো row-ই upsert, মুছে যাওয়া row-ই
  delete — সব এক transaction-এ (SQLite BEGIN IMMEDIATE / Postgres BEGIN)।
- Postgres fallback-এ থাকলে backend() মাঝে মাঝে আবার চেষ্টা করে; দুই
  জায়গায়ই data থাকলে চুপচাপ switch নয়, status-এ warning। Postgres
  চলতে চলতে মরলেও একইভাবে SQLite fallback + সৎ warning।
- status()-এ load_error / save_blocked / store_version / warning থাকে।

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
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse


class StorageError(RuntimeError):
    """Storage-এর সৎ ব্যর্থতা — data বাঁচাতে save আটকানো হয়েছে।"""


class StorageLoadError(StorageError):
    """Load ব্যর্থ; এই অবস্থায় save করলে আসল data মুছে যেত।"""


class StorageConflictError(StorageError):
    """অন্য কেউ মাঝখানে save করেছে; পুরনো copy দিয়ে overwrite নয়।"""

BASE = Path(__file__).resolve().parent

COLLECTIONS = ("projects", "triggers", "queue", "publish_queue",
               "custom_styles", "favorites", "used_topics", "assistant_log")


def voice_sample_file_status(manifest, voice_dir):
    """Manifest-এ লেখা master/segment file সত্যিই disk-এ আছে কিনা।
    Manifest থাকা মানেই sample আছে নয় (ephemeral disk-এ file মুছতে
    পারে) — missing থাকলে state সৎভাবে সেটাই বলবে।"""
    manifest = manifest if isinstance(manifest, dict) else {}
    d = Path(voice_dir) if voice_dir else None
    names = []
    if manifest.get("master_file"):
        names.append(str(manifest["master_file"]))
    for seg in manifest.get("segments") or []:
        if isinstance(seg, dict) and seg.get("file"):
            names.append(str(seg["file"]))
    if not names:
        return {"state": "no_manifest", "missing_files": [], "present_files": []}
    present, missing = [], []
    for name in names:
        # শুধু file নামটাই নেওয়া হয়, path traversal নয়
        ok = bool(d) and (d / Path(name).name).exists()
        (present if ok else missing).append(name)
    state = "ok" if not missing else (
        "manifest_without_files" if not present else "some_files_missing")
    out = {"state": state, "missing_files": missing, "present_files": present}
    if missing:
        out["warning"] = ("Voice manifest আছে কিন্তু audio file নেই: "
                          + ", ".join(missing)
                          + " — sample আবার upload করতে হবে, clone তৈরি নয়।")
    return out


def _schema(prefix):
    return f"""
CREATE TABLE IF NOT EXISTS {prefix}meta ("key" TEXT PRIMARY KEY, "value" TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS {prefix}collections (
    "name" TEXT NOT NULL, "position" INTEGER NOT NULL, item_id TEXT,
    data TEXT NOT NULL, PRIMARY KEY ("name", "position"));
CREATE INDEX IF NOT EXISTS idx_{prefix}collections_item
    ON {prefix}collections ("name", item_id);
CREATE TABLE IF NOT EXISTS {prefix}kv ("key" TEXT PRIMARY KEY, data TEXT NOT NULL);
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
    """load/save/voice-metadata-এর সাধারণ logic; backend শুধু _exec/_tx
    আর placeholder দেয়। Save এক transaction-এ, row-diff দিয়ে।"""
    prefix = ""
    ph = "?"

    def _init_state(self):
        self._load_error = None      # শেষ load ব্যর্থতার কারণ (save আটকায়)
        self._version = None         # শেষ জানা store_version (None=অজানা)
        self._last_backup = None

    def _exec(self, con, sql, params=()):
        raise NotImplementedError

    def _many(self, con, sql, rows):
        for r in rows:
            self._exec(con, sql, r)

    def _tx(self):
        raise NotImplementedError

    def _read_version(self, con):
        rows = self._exec(
            con, f'SELECT "value" FROM {self.prefix}meta WHERE "key"={self.ph}',
            ("store_version",))
        try:
            return int(rows[0][0]) if rows else 0
        except (TypeError, ValueError, IndexError):
            return 0

    def load(self):
        """Store পড়ো; খালি DB হলে None। ব্যর্থ হলে StorageLoadError —
        caller যেন খালি default বানিয়ে পরে save করে data না মোছে,
        তাই ব্যর্থ load-এর পর save() আটকে থাকে (force ছাড়া)।"""
        try:
            with self._tx() as con:
                rows = self._exec(con, f'SELECT "key", data FROM {self.prefix}kv')
                coll = self._exec(
                    con, f'SELECT "name", data FROM {self.prefix}collections '
                         "ORDER BY \"name\", \"position\"")
                version = self._read_version(con)
            if not rows and not coll:
                self._load_error = None
                self._version = version
                return None
            store = {}
            for name, data in coll:
                store.setdefault(name, []).append(json.loads(data))
            for name in COLLECTIONS:
                store.setdefault(name, [])
            for key, data in rows:
                store[key] = json.loads(data)
        except StorageError:
            raise
        except Exception as e:
            self._load_error = f"{type(e).__name__}: {e}"[:300]
            raise StorageLoadError(
                "store load ব্যর্থ (" + self._load_error + ") — data বাঁচাতে "
                "save আটকানো আছে; DB ঠিক করে আবার load করো, নয়তো "
                "ইচ্ছা করে reset হলে save(force=True)।") from e
        self._load_error = None
        self._version = version
        return store

    def _backup_before_force(self):
        """Force reset-এর আগে যতটা পারো backup রাখো (SQLite file copy)।"""
        path = getattr(self, "path", None)
        if path and Path(path).exists():
            bak = Path(str(path) + ".bak")
            try:
                shutil.copy2(path, bak)
                self._last_backup = str(bak)
                return str(bak)
            except Exception:
                return None
        return None

    def save(self, store, expected_version=None, force=False):
        """Row-diff save, এক transaction-এ, version conflict checkসহ।

        - আগের load ব্যর্থ হয়ে থাকলে force ছাড়া save হবে না।
        - expected_version দেওয়া থাকলে (নয়তো শেষ load/save-এর version)
          DB-র version তার চেয়ে এগিয়ে থাকলে conflict — overwrite নয়।
        - force=True শুধু ইচ্ছাকৃত reset-এর জন্য; আগে backup চেষ্টা হয়।
        ফেরত: নতুন store_version।"""
        if not isinstance(store, dict):
            raise StorageError("store dict নয় — save আটকানো হলো")
        if self._load_error and not force:
            raise StorageLoadError(
                "আগের load ব্যর্থ ছিল (" + self._load_error + ") — খালি/default "
                "store দিয়ে আসল data overwrite আটকানো হলো। DB ঠিক করে "
                "আবার load করো, নয়তো ইচ্ছা করে reset হলে save(force=True)।")
        if force:
            self._backup_before_force()
        p = self.ph
        want_coll = {}
        for name in COLLECTIONS:
            for i, it in enumerate(store.get(name) or []):
                want_coll[(name, i)] = (
                    str(it.get("id")) if isinstance(it, dict) and it.get("id") else None,
                    json.dumps(it, ensure_ascii=False))
        want_kv = {k: json.dumps(v, ensure_ascii=False)
                   for k, v in store.items() if k not in COLLECTIONS}
        expected = self._version if expected_version is None else expected_version
        with self._lock, self._tx() as con:
            current = self._read_version(con)
            if not force and expected is not None and current != expected:
                raise StorageConflictError(
                    f"store conflict: DB version {current}, তোমার copy "
                    f"version {expected} — মাঝখানে অন্য save হয়েছে, পুরনো "
                    "copy দিয়ে overwrite আটকানো হলো। আবার load করে মেলাও।")
            have_coll = {(n, int(pos)): (iid, data) for n, pos, iid, data in
                         self._exec(con, f'SELECT "name","position",item_id,data '
                                         f'FROM {self.prefix}collections')}
            for key in have_coll:
                if key not in want_coll:
                    self._exec(con, f'DELETE FROM {self.prefix}collections '
                                    f'WHERE "name"={p} AND "position"={p}', key)
            upsert_coll = (
                f'INSERT INTO {self.prefix}collections '
                f'("name","position",item_id,data) VALUES ({p},{p},{p},{p}) '
                f'ON CONFLICT ("name","position") DO UPDATE SET '
                f'item_id=excluded.item_id, data=excluded.data')
            self._many(con, upsert_coll,
                       [(n, pos, iid, data) for (n, pos), (iid, data)
                        in want_coll.items() if have_coll.get((n, pos)) != (iid, data)])
            have_kv = dict(self._exec(
                con, f'SELECT "key", data FROM {self.prefix}kv'))
            for key in have_kv:
                if key not in want_kv:
                    self._exec(con, f'DELETE FROM {self.prefix}kv WHERE "key"={p}',
                               (key,))
            self._many(
                con,
                f'INSERT INTO {self.prefix}kv ("key",data) VALUES ({p},{p}) '
                f'ON CONFLICT ("key") DO UPDATE SET data=excluded.data',
                [(k, v) for k, v in want_kv.items() if have_kv.get(k) != v])
            new_version = current + 1
            self._exec(con, f'DELETE FROM {self.prefix}meta WHERE "key"={p}',
                       ("store_version",))
            self._exec(con, f'INSERT INTO {self.prefix}meta ("key","value") '
                            f'VALUES ({p},{p})', ("store_version", str(new_version)))
        self._version = new_version
        self._load_error = None
        return new_version

    def _meta_set(self, key, value):
        p = self.ph
        with self._tx() as con:
            self._exec(con, f'DELETE FROM {self.prefix}meta WHERE "key"={p}', (key,))
            self._exec(con, f"INSERT INTO {self.prefix}meta (\"key\",\"value\") VALUES ({p},{p})",
                       (key, value))

    def _meta(self):
        with self._tx() as con:
            return dict(self._exec(
                con, f'SELECT "key", "value" FROM {self.prefix}meta'))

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
                con, f"INSERT INTO {self.prefix}voice_samples (slot,data) VALUES ({p},{p})",
                ("manifest", json.dumps(manifest or {}, ensure_ascii=False)))
            self._many(
                con, f"INSERT INTO {self.prefix}voice_samples (slot,data) VALUES ({p},{p})",
                [(f"slot-{s.get('slot')}",
                  json.dumps(s, ensure_ascii=False)) for s in slots or []])

    def load_voice_metadata(self):
        try:
            with self._tx() as con:
                rows = dict(self._exec(
                    con, f"SELECT slot, data FROM {self.prefix}voice_samples"))
            if not rows:
                return None
            manifest = json.loads(rows.get("manifest") or "{}")
            slots = [json.loads(v) for k, v in sorted(rows.items())
                     if k.startswith("slot-")]
        except Exception as e:
            raise StorageLoadError(
                f"voice metadata load ব্যর্থ ({type(e).__name__}: {e}) — "
                "manifest নষ্ট হতে পারে, চুপচাপ খালি ধরা হলো না।") from e
        if not isinstance(manifest, dict):
            raise StorageLoadError("voice manifest dict নয় — নষ্ট metadata।")
        return {"manifest": manifest, "slots": slots}

    def voice_file_status(self, voice_dir):
        """DB-তে manifest আছে কিন্তু audio file disk-এ নেই হলে সৎ status।
        Server VOICE_DIR পাঠালে status-এ missing file ধরা পড়বে।"""
        try:
            meta = self.load_voice_metadata()
        except StorageError as e:
            return {"state": "metadata_error", "error": str(e),
                    "missing_files": [], "present_files": []}
        if not meta or not meta.get("manifest"):
            return {"state": "no_manifest", "missing_files": [],
                    "present_files": []}
        return voice_sample_file_status(meta["manifest"], voice_dir)

    def _status_extra(self):
        return {"store_version": self._version,
                "load_error": self._load_error,
                "save_blocked": bool(self._load_error),
                "last_backup": self._last_backup}

    def _counts(self):
        with self._tx() as con:
            return {name: int(n) for name, n in self._exec(
                con, f'SELECT "name", COUNT(*) FROM {self.prefix}collections '
                     "GROUP BY \"name\"")}


class SQLiteBackend(_StoreLogic):
    """এক operation-এ এক connection: ThreadingHTTPServer-safe, WAL।"""
    prefix = ""
    ph = "?"

    def __init__(self, path=None):
        self._init_state()
        self.path = Path(path) if path else db_path()
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.executescript(_schema(""))
            con.execute("INSERT OR IGNORE INTO meta (\"key\",\"value\") VALUES ('schema','1')")
            con.execute("INSERT OR IGNORE INTO meta (\"key\",\"value\") VALUES ('backend','sqlite')")

    def _connect(self):
        con = sqlite3.connect(str(self.path), timeout=30)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        return con

    def _tx(self):
        return _SqliteTx(self._connect())

    def _exec(self, con, sql, params=()):
        return con.execute(sql, params).fetchall()

    def status(self, voice_dir=None):
        try:
            meta = self._meta()
            counts = self._counts()
        except Exception as e:
            return {"backend": "sqlite", "path": str(self.path),
                    "error": f"{type(e).__name__}: {e}"[:300],
                    "warning": "SQLite পড়া যাচ্ছে না — data নিরাপদ কিনা অজানা।",
                    **self._status_extra()}
        out = {"backend": "sqlite", "path": str(self.path),
               "counts": counts,
               "migrated_from": meta.get("migrated_from"),
               "note": ("SQLite process restart-এ data রাখে; Render free "
                        "ephemeral disk-এ redeploy-এ file মুছতে পারে — "
                        "স্থায়ী storage-এর জন্য DATABASE_URL (Postgres) বসাও।"),
               **self._status_extra()}
        if voice_dir:
            out["voice_files"] = self.voice_file_status(voice_dir)
        if self._load_error:
            out["warning"] = ("শেষ load ব্যর্থ: " + self._load_error
                              + " — save আটকানো আছে, data overwrite হবে না।")
        return out


class _SqliteTx:
    def __init__(self, con):
        self.con = con

    def __enter__(self):
        # BEGIN IMMEDIATE: লেখার lock আগেই, মাঝপথে অন্য writer ঢুকবে না;
        # পুরো save atomic — অর্ধেক লেখা অবস্থা কখনো দেখা যাবে না।
        self.con.execute("BEGIN IMMEDIATE")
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



def _scrub(text, url=""):
    """Error message থেকে secret মুছো: পুরো URL আর password কখনো status-এ নয়।"""
    out = str(text or "")
    if url:
        out = out.replace(url, "[DATABASE_URL]")
        try:
            pw = unquote(urlparse(url).password or "")
        except Exception:
            pw = ""
        if len(pw) >= 4:  # ছোট password message-এর অক্ষর মুছে ফেলবে
            out = out.replace(pw, "[password]")
    return out[:300]


def error_summary(e, url=""):
    """আসল কারণ status-এ দেখানোর মতো করে: ধরন + SQLSTATE + server message।
    pg8000 প্রায় সব server error-কেই ProgrammingError বানায় (শুধু 28000 ->
    InterfaceError, 23505 -> IntegrityError), আসল তথ্য থাকে args[0] dict-এ
    (C=SQLSTATE, M=message, D=detail, H=hint) — শুধু type নাম দেখালে
    auth/permission/syntax আলাদা করা যায় না, অনুমান করতে হয়।"""
    info = {"type": type(e).__name__}
    arg = e.args[0] if getattr(e, "args", None) else None
    if isinstance(arg, dict):
        if arg.get("C"):
            info["sqlstate"] = str(arg["C"])
        msg = arg.get("M") or ""
        if arg.get("D"):
            msg = f"{msg} | {arg['D']}" if msg else str(arg["D"])
        if arg.get("H"):
            msg = f"{msg} | hint: {arg['H']}" if msg else f"hint: {arg['H']}"
        info["message"] = _scrub(msg, url)
    elif arg:
        info["message"] = _scrub(arg, url)
    return info


class PostgresBackend(_StoreLogic):
    """External Postgres (Supabase) via pg8000 — pure Python driver,
    Render free-তে binary ছাড়াই চলে। Table নাম motion_ prefix-সহ।"""
    prefix = "motion_"
    ph = "%s"

    def __init__(self, url=None, connect=None):
        self._init_state()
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
        # Supabase pooler/direct দুটোতেই SSL লাগে; localhost test-এ নয়।
        # URL-এ sslmode=disable থাকলে সেটাই মানো (আগে query উপেক্ষা হতো)।
        sslmode = (parse_qs(u.query).get("sslmode") or [""])[0].lower()
        self._ssl = (sslmode != "disable"
                     and self.host not in ("localhost", "127.0.0.1", ""))
        self._ssl_unverified = False  # cert যাচাই ব্যর্থ হলে True হয় (নিচে দেখো)
        try:
            self._init_schema()
        except Exception as e:
            # fallback status-এও ssl অবস্থা দেখাতে হবে, তাই exception-এ বেঁধে দাও
            e._motion_ssl = self.ssl_label()
            e._motion_host = self.host
            raise

    def ssl_label(self):
        if not self._ssl:
            return "off (local)"
        return ("unverified (Supabase CA default bundle-এ নেই)"
                if self._ssl_unverified else "verified")

    def _init_schema(self):
        with self._tx() as con:
            for stmt in _schema(self.prefix).split(";"):
                if stmt.strip():
                    self._exec(con, stmt)
            self._exec(con, "INSERT INTO motion_meta (\"key\",\"value\") VALUES (%s,%s) "
                            "ON CONFLICT (\"key\") DO NOTHING", ("schema", "1"))
            self._exec(con, "INSERT INTO motion_meta (\"key\",\"value\") VALUES (%s,%s) "
                            "ON CONFLICT (\"key\") DO NOTHING", ("backend", "postgres"))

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
        try:
            cur.execute(sql, params)
            # pg8000-তে result-হীন statement (INSERT/DELETE/CREATE)-এ
            # description None থাকে আর fetchall() ProgrammingError তোলে
            # ("A query hasn't been issued.") — আগে except দিয়ে ঢাকা হতো,
            # এখন description দেখেই ঠিক করা হয়, আসল error ঢাকা পড়ে না।
            if getattr(cur, "description", None) is None:
                return []
            return [tuple(r) for r in cur.fetchall()]
        finally:
            try:
                cur.close()
            except Exception:
                pass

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

    def status(self, voice_dir=None):
        try:
            meta = self._meta()
            counts = self._counts()
        except Exception as e:
            info = error_summary(e, self.url)
            return {"backend": "postgres", "host": self.host,
                    "ssl": self.ssl_label(), "error": info,
                    "warning": ("Postgres-এ পৌঁছানো যাচ্ছে না — backend() "
                                "পরের চেষ্টায় SQLite fallback-এ নামবে, "
                                "ততক্ষণ save ব্যর্থ হতে পারে।"),
                    **self._status_extra()}
        out = {"backend": "postgres", "host": self.host,
               "ssl": self.ssl_label(),
               "counts": counts,
               "migrated_from": meta.get("migrated_from"),
               "note": ("External Postgres (Supabase) — redeploy/server "
                        "বদলালেও data থাকে। Table: motion_* prefix।"),
               **self._status_extra()}
        if voice_dir:
            out["voice_files"] = self.voice_file_status(voice_dir)
        if self._load_error:
            out["warning"] = ("শেষ load ব্যর্থ: " + self._load_error
                              + " — save আটকানো আছে, data overwrite হবে না।")
        return out

    def ping(self):
        with self._tx() as con:
            self._exec(con, "SELECT 1")
        return True


class _PgTx:
    def __init__(self, con):
        self.con = con

    def __enter__(self):
        # স্পষ্ট BEGIN: driver autocommit যাই হোক, পুরো save এক
        # transaction-এ atomic থাকবে (আগে থেকে transaction থাকলে
        # Postgres শুধু warning দেয়, error নয়)।
        cur = self.con.cursor()
        try:
            cur.execute("BEGIN")
        finally:
            try:
                cur.close()
            except Exception:
                pass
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
_FALLBACK_EXTRA = {}
_LAST_PG_ATTEMPT = 0.0     # fallback থেকে Postgres আবার চেষ্টার সময়
_LAST_HEALTH = 0.0         # চলমান Postgres health check-এর সময়


def _retry_seconds():
    try:
        return max(5.0, float(os.environ.get("MOTION_DB_RETRY_SECONDS", "60")))
    except ValueError:
        return 60.0


def _health_seconds():
    try:
        return max(5.0, float(os.environ.get("MOTION_DB_HEALTH_SECONDS", "30")))
    except ValueError:
        return 30.0


def _fallback_detail(e):
    info = error_summary(e, database_url())
    detail = info["type"]
    if info.get("sqlstate"):
        detail += f" SQLSTATE {info['sqlstate']}"
    if info.get("message"):
        detail += f": {info['message']}"
    return info, detail


def _make_sqlite_fallback(warning, extra):
    """SQLite backend বানাও; status()-এ fallback warning সবসময় থাকবে
    (voice_dir পাঠালেও), আর warning বদলালে status-ও বদলাবে।"""
    be = SQLiteBackend()
    try:
        be.migrate_legacy_json()
    except Exception as e:  # corrupt DB: backend দাও, save আটকানো থাকবে
        be._load_error = f"{type(e).__name__}: {e}"[:300]
    base_status = be.status

    def status(voice_dir=None, _base=base_status):
        out = _base(voice_dir=voice_dir)
        out.update(_FALLBACK_EXTRA)
        out["fallback"] = True
        if _FALLBACK_WARNING:
            out["warning"] = _FALLBACK_WARNING
        return out

    be.status = status
    return be


def _store_has_data(be):
    try:
        return be.load() is not None
    except Exception:
        return True  # পড়া না গেলে data আছে ধরে নাও — মুছো না


def _try_postgres_recovery(sqlite_be):
    """Fallback চলাকালে Postgres ফিরেছে কিনা দেখো। ফিরলে:
    - Postgres খালি + SQLite-এ data: data তুলে Postgres-এ switch।
    - দুই জায়গায়ই data: চুপচাপ switch নয় (একদিকের লেখা হারাত),
      SQLite-ই চলবে + status-এ স্পষ্ট warning।
    ফেরত: নতুন backend অথবা None (fallback-ই থাকবে)।"""
    global _FALLBACK_WARNING, _FALLBACK_EXTRA
    pg = PostgresBackend()
    pg_data = pg.load()
    sqlite_data = None
    try:
        sqlite_data = sqlite_be.load()
    except Exception:
        sqlite_data = None
    if pg_data is not None and sqlite_data is not None:
        _FALLBACK_WARNING = (
            "Postgres ফিরে এসেছে, কিন্তু SQLite fallback-এও আলাদা data "
            "আছে — কোনটা রাখবে ঠিক না করে চুপচাপ switch করা হলো না, "
            "আপাতত SQLite-ই চলছে। দুই জায়গার data মিলিয়ে তারপর "
            "restart করো।")
        _FALLBACK_EXTRA = {**_FALLBACK_EXTRA, "postgres_recovered": True,
                           "postgres_host": pg.host, "ssl": pg.ssl_label()}
        return None
    if pg_data is None and sqlite_data is not None:
        pg.save(sqlite_data)
        try:
            meta = sqlite_be.load_voice_metadata()
            if meta:
                pg.save_voice_metadata(meta["manifest"], meta["slots"])
        except Exception:
            pass
        pg._meta_set("migrated_from", f"sqlite-fallback:{sqlite_be.path}")
    _FALLBACK_WARNING = None
    _FALLBACK_EXTRA = {}
    return pg


def backend():
    """DATABASE_URL থাকলে Postgres; পৌঁছানো না গেলে SQLite + সৎ warning।
    না থাকলে SQLite। Cache চিরস্থায়ী নয়: fallback-এ থাকলে মাঝে মাঝে
    Postgres আবার চেষ্টা হয়, Postgres চলতে চলতে মরলে fallback-এ নামে —
    দুটোই status()-এর warning-এ স্পষ্ট থাকে, চুপচাপ নয়।"""
    global _BACKEND, _FALLBACK_WARNING, _FALLBACK_EXTRA
    global _LAST_PG_ATTEMPT, _LAST_HEALTH
    with _BACKEND_LOCK:
        now = time.monotonic()
        if _BACKEND is not None and database_url():
            if isinstance(_BACKEND, PostgresBackend):
                if now - _LAST_HEALTH >= _health_seconds():
                    _LAST_HEALTH = now
                    try:
                        _BACKEND.ping()
                    except Exception as e:
                        info, detail = _fallback_detail(e)
                        _FALLBACK_WARNING = (
                            "Postgres চলতে চলতে পৌঁছানো যাচ্ছে না "
                            f"({detail}) — SQLite fallback-এ নামা হলো। "
                            "Postgres-এর data ওখানেই আছে; fallback-এ "
                            "নতুন লেখা গেলে দুই জায়গায় data ভাগ হবে, "
                            "status-এ warning থাকবে।")
                        _FALLBACK_EXTRA = {"ssl": _BACKEND.ssl_label(),
                                           "postgres_host": _BACKEND.host,
                                           "error": info}
                        _LAST_PG_ATTEMPT = now
                        _BACKEND = _make_sqlite_fallback(
                            _FALLBACK_WARNING, _FALLBACK_EXTRA)
                return _BACKEND
            # SQLite fallback চলছে: সময় হলে Postgres আবার চেষ্টা
            if now - _LAST_PG_ATTEMPT >= _retry_seconds():
                _LAST_PG_ATTEMPT = now
                try:
                    recovered = _try_postgres_recovery(_BACKEND)
                except Exception as e:
                    info, detail = _fallback_detail(e)
                    _FALLBACK_WARNING = (
                        "DATABASE_URL আছে কিন্তু Postgres-এ এখনো "
                        f"পৌঁছানো যাচ্ছে না ({detail}) — আপাতত SQLite "
                        "চলছে, data স্থায়ী নয়। আবার চেষ্টা হবে।")
                    _FALLBACK_EXTRA = {
                        **_FALLBACK_EXTRA,
                        "ssl": getattr(e, "_motion_ssl", None)
                               or _FALLBACK_EXTRA.get("ssl", "unknown"),
                        "postgres_host": getattr(e, "_motion_host", "")
                               or _FALLBACK_EXTRA.get("postgres_host", ""),
                        "error": info}
                    return _BACKEND
                if recovered is not None:
                    _BACKEND = recovered
                    _LAST_HEALTH = now
            return _BACKEND
        if _BACKEND is None:
            if database_url():
                _LAST_PG_ATTEMPT = now
                try:
                    _BACKEND = PostgresBackend()
                    _BACKEND.migrate_from_sqlite()
                    _LAST_HEALTH = now
                except Exception as e:
                    # pipeline থামবে না, কিন্তু চুপচাপও নয়: আসল কারণ
                    # (SQLSTATE + server message, secret ছাড়া) status-এ থাকবে
                    info, detail = _fallback_detail(e)
                    _FALLBACK_WARNING = (
                        "DATABASE_URL আছে কিন্তু Postgres-এ পৌঁছানো যায়নি "
                        f"({detail}) — আপাতত SQLite চলছে, "
                        "data স্থায়ী নয়। DATABASE_URL যাচাই করো, "
                        "কিছুক্ষণ পর আবার চেষ্টা হবে।")
                    _FALLBACK_EXTRA = {
                        "ssl": getattr(e, "_motion_ssl", None) or "unknown",
                        "postgres_host": getattr(e, "_motion_host", ""),
                        "error": info,
                    }
                    _BACKEND = None
            if _BACKEND is None:
                if _FALLBACK_WARNING:
                    _BACKEND = _make_sqlite_fallback(
                        _FALLBACK_WARNING, _FALLBACK_EXTRA)
                else:
                    _BACKEND = SQLiteBackend()
                    try:
                        _BACKEND.migrate_legacy_json()
                    except Exception as e:
                        _BACKEND._load_error = f"{type(e).__name__}: {e}"[:300]
        return _BACKEND
