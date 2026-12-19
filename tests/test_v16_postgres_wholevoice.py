#!/usr/bin/env python3
"""v16: (1) DATABASE_URL থাকলে Postgres backend (fake wire, আসল SQL logic),
না থাকলে SQLite, Postgres না পেলে SQLite + সৎ warning।
(2) পুরো script এক request-এ voice, আসল duration মেপে scene-ভাগ,
quota ব্যর্থ হলে gate থামে (robotic নয়, scene-retry-ও নয়)।
কোনো আসল key/network লাগে না।"""
import json, math, os, sqlite3, sys, tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
results = []
def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))

tmp = Path(tempfile.mkdtemp())
os.environ["MOTION_DATA"] = str(tmp / "store.json")
os.environ["MOTION_VOICE_DIR"] = str(tmp / "voice")
for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
          "DATABASE_URL", "MOTION_ALLOW_GUIDE_VOICE"):
    os.environ.pop(k, None)

import storage

# ---------- Postgres backend: fake wire (sqlite দিয়ে SQL চালানো) ----------
# আসল pg8000 wire test হয় না এখানে; backend-এর SQL/placeholder/prefix/
# migration logic যাচাই হয়। Live Supabase-এ প্রথম deploy-এ status দেখে নিতে হবে।
fake_db = tmp / "fake_pg.db"
class FakeProgrammingError(Exception):
    pass
class FakeCursor:
    """আসল pg8000-এর আচরণ: result-হীন statement-এ description None,
    fetchall() ProgrammingError তোলে। আগের fake sqlite-এর মতো fetchall
    সবসময় চলত বলে live-এর ProgrammingError ধরা পড়েনি।"""
    def __init__(self, con): self.con = con; self.cur = None
    @property
    def description(self):
        return self.cur.description if self.cur else None
    def execute(self, sql, params=()):
        sql = sql.replace("%s", "?")
        sql = sql.replace('ON CONFLICT ("key") DO NOTHING', "")
        if "motion_meta" in sql and sql.strip().upper().startswith("INSERT"):
            sql = sql.replace("INSERT INTO", "INSERT OR IGNORE INTO", 1)
        self.cur = self.con.execute(sql, params)
    def fetchall(self):
        if self.description is None:
            raise FakeProgrammingError("A query hasn't been issued.")
        return self.cur.fetchall()
    def close(self):
        pass
class FakeCon:
    def __init__(self): self.con = sqlite3.connect(str(fake_db))
    def cursor(self): return FakeCursor(self.con)
    def commit(self): self.con.commit()
    def rollback(self): self.con.rollback()
    def close(self): self.con.close()

# আগে local SQLite-এ data রাখো (migration পরীক্ষা)
local = storage.SQLiteBackend(tmp / "local.db")
os.environ["MOTION_DB_PATH"] = str(tmp / "local.db")
local.save({"projects": [{"id": "p9", "topic": "আগের data"}],
            "settings": {"fixed_voice": "gemini"}})
local.save_voice_metadata({"a": 1}, [{"slot": 0, "filled": True}])

pg = storage.PostgresBackend(
    "postgresql://user:pass@db.example.supabase.co:5432/postgres",
    connect=lambda **kw: FakeCon())
check("Postgres backend তৈরি, host ঠিক", pg.host == "db.example.supabase.co")
check("Postgres খালি থাকলে local SQLite থেকে migrate",
      pg.migrate_from_sqlite() and pg.load()["projects"][0]["id"] == "p9")
check("voice metadata-ও migrate",
      pg.load_voice_metadata()["slots"][0]["filled"])
pg.save({"projects": [{"id": "p10"}], "triggers": [{"id": "t1"}],
         "settings": {"fixed_voice": "gemini"}})
loaded = pg.load()
check("Postgres save/load roundtrip",
      loaded["projects"][0]["id"] == "p10"
      and loaded["triggers"][0]["id"] == "t1"
      and loaded["settings"]["fixed_voice"] == "gemini")
st = pg.status()
check("status postgres + motion_ prefix note",
      st["backend"] == "postgres" and "motion_" in st["note"]
      and st["counts"].get("projects") == 1, str(st))
# table সত্যিই motion_ prefix-এ তৈরি (n8n table-এর সঙ্গে ধাক্কা নয়)
names = [r[0] for r in sqlite3.connect(str(fake_db)).execute(
    "SELECT name FROM sqlite_master WHERE type='table'")]
check("table নাম motion_ prefix-সহ",
      "motion_collections" in names and "motion_kv" in names, str(names))
del os.environ["MOTION_DB_PATH"]

# DATABASE_URL ভুল/অপৌঁছানো -> SQLite fallback + সৎ warning, app থামে না
storage._BACKEND = None; storage._FALLBACK_WARNING = None
os.environ["DATABASE_URL"] = "postgresql://u:p@127.0.0.1:1/postgres"
os.environ["MOTION_DB_PATH"] = str(tmp / "fallback.db")
be = storage.backend()
check("Postgres না পেলে SQLite fallback + warning",
      be.status()["backend"] == "sqlite"
      and "warning" in be.status()
      and "DATABASE_URL" in be.status()["warning"], str(be.status()))
check("fallback status-এও ssl + error ধরন আছে",
      "ssl" in be.status() and be.status()["error"]["type"],
      str(be.status()))
del os.environ["DATABASE_URL"], os.environ["MOTION_DB_PATH"]
storage._BACKEND = None; storage._FALLBACK_WARNING = None

# ---------- পুরো script এক request-এ voice ----------
import server, voice_direction as vd
proj = server.create_project("পরীক্ষা বিষয়", seconds=30)
n_scenes = len(proj["scenes"])
total_sec = sum(s["seconds"] for s in proj["scenes"])
calls = []
def fake_synth(text, direction=None, allow_google_fallback=False,
               max_chars=900):
    calls.append({"text": text, "direction": direction,
                  "max_chars": max_chars})
    # আসল duration: scene মোটের কাছাকাছি ২৭ সেকেন্ডের tone
    sr = 22050
    samples = [0.3 * math.sin(2 * math.pi * 220 * i / sr)
               for i in range(int(27 * sr))]
    return vd.encode_wav_bytes(samples, sr), "audio/wav", "gemini-tts model=fake"
server.synth_speech = fake_synth
audio = server.build_project_audio(proj)
check("পুরো script মাত্র ১ request-এ voice",
      len(calls) == 1 and audio["voice_requests"] == 1,
      f"calls={len(calls)} scenes={n_scenes}")
check("এক request-এ সব scene-এর লেখা একসাথে",
      all(s["voice_direction"]["spoken_text"][:12] in calls[0]["text"]
          for s in proj["scenes"]))
check("scene emotion ক্রম direction-এ গেছে",
      len(calls[0]["direction"].get("scene_emotions") or []) == n_scenes)
check("max_chars 900-এর বেশি (script কাটা নয়)",
      calls[0]["max_chars"] > 900)
plan = audio["sync_plan"]
check("সব scene-এ whole-script route",
      all("whole-script" in p["route_used"] for p in plan))
speech_sum = sum(p["speech_seconds"] for p in plan)
check("আসল duration মেপে scene-ভাগ (যোগফল ≈ ২৭s)",
      abs(speech_sum - 27.0) < 0.05, f"sum={speech_sum}")
check("word timing প্রতিটা scene-এ আছে",
      all(p["word_timings"] for p in plan))
check("honest note-এ request সংখ্যা",
      "1 request" in audio["honest_note"], audio["honest_note"][-120:])

# quota ব্যর্থ: gate থামে, scene ধরে retry নয়, robotic নয়
calls.clear()
def failing_synth(text, direction=None, allow_google_fallback=False,
                  max_chars=900):
    calls.append(text)
    raise server.VoiceGateError("429 quota")
server.synth_speech = failing_synth
try:
    server.build_project_audio(proj)
    check("quota ব্যর্থ হলে gate থামে", False, "exception আসেনি")
except server.VoiceGateError as e:
    check("quota ব্যর্থ হলে gate থামে, robotic নয়",
          "robotic" in str(e) and len(calls) == 1,
          f"calls={len(calls)} err={e}")

# SSL: Supabase pooler cert default CA-তে যাচাই ব্যর্থ হলে unverified fallback
import ssl as _ssl
import types as _types
import storage as _storage

_ssl_calls = []
class _FakeCon:
    def cursor(self): raise AssertionError("connect-এর পর cursor লাগবে না")
    def commit(self): pass
    def rollback(self): pass
    def close(self): pass

def _fake_pg_connect(**kw):
    _ssl_calls.append(kw.get("ssl_context"))
    if len(_ssl_calls) == 1:
        raise _ssl.SSLCertVerificationError("unable to get local issuer certificate")
    return _FakeCon()

_fake_pg8000 = _types.ModuleType("pg8000")
_fake_pg8000.connect = _fake_pg_connect
_real_pg8000 = sys.modules.get("pg8000")
sys.modules["pg8000"] = _fake_pg8000
try:
    _be = object.__new__(_storage.PostgresBackend)
    _be.host = "aws-1-ap-southeast-1.pooler.supabase.com"
    _be._params = {"user": "u", "password": "p", "host": _be.host,
                   "port": 5432, "database": "postgres"}
    _be._connect_fn = None
    _be._ssl = True
    _be._ssl_unverified = False
    _con = _be._connect()
    check("SSL cert যাচাই ব্যর্থ হলে unverified-এ connect হয়",
          _con is not None and len(_ssl_calls) == 2
          and _ssl_calls[0].verify_mode == _ssl.CERT_REQUIRED
          and _ssl_calls[1].verify_mode == _ssl.CERT_NONE
          and _ssl_calls[1].check_hostname is False)
    _be._connect()
    check("পরের connect সরাসরি unverified (আবার ব্যর্থ চেষ্টা নয়)",
          len(_ssl_calls) == 3
          and _ssl_calls[2].verify_mode == _ssl.CERT_NONE)
    # অন্য error unverified দিয়ে ঢাকা পড়বে না
    def _bad_password(**kw):
        raise RuntimeError("password authentication failed")
    _fake_pg8000.connect = _bad_password
    _be._ssl_unverified = False
    try:
        _be._connect()
        check("password error unverified দিয়ে ঢাকা নয়", False, "exception আসেনি")
    except RuntimeError:
        check("password error unverified দিয়ে ঢাকা নয়", True)
finally:
    if _real_pg8000 is not None:
        sys.modules["pg8000"] = _real_pg8000
    else:
        sys.modules.pop("pg8000", None)

# pg8000 server error: ProgrammingError-এর ভেতরে dict (C/M) — warning-এ
# SQLSTATE + message আসবে, password আসবে না, ssl field থাকবে
class _PgProgrammingError(Exception):
    pass
def _server_error_connect(**kw):
    raise _PgProgrammingError(
        {"S": "FATAL", "C": "28P01",
         "M": "password authentication failed for user \"postgres.x\"",
         "F": "auth.c", "L": "481", "R": "auth_failed"})
_fake_pg8000.connect = _server_error_connect
sys.modules["pg8000"] = _fake_pg8000
try:
    storage._BACKEND = None; storage._FALLBACK_WARNING = None
    storage._FALLBACK_EXTRA = {}
    os.environ["DATABASE_URL"] = (
        "postgresql://postgres.x:s3cret-pw@aws-1-ap-southeast-1."
        "pooler.supabase.com:5432/postgres")
    os.environ["MOTION_DB_PATH"] = str(tmp / "fallback2.db")
    _be2 = storage.backend()
    _st2 = _be2.status()
    check("server error warning-এ SQLSTATE + আসল message",
          "28P01" in _st2["warning"]
          and "password authentication failed" in _st2["warning"]
          and _st2["error"]["sqlstate"] == "28P01", _st2["warning"])
    check("warning/status-এ password নেই, ssl field আছে",
          "s3cret-pw" not in str(_st2) and _st2["ssl"] == "verified"
          and _st2["postgres_host"].endswith("pooler.supabase.com"),
          str(_st2))
finally:
    sys.modules.pop("pg8000", None)
    os.environ.pop("DATABASE_URL", None)
    os.environ.pop("MOTION_DB_PATH", None)
    storage._BACKEND = None; storage._FALLBACK_WARNING = None
    storage._FALLBACK_EXTRA = {}

print(f"\n{sum(1 for _, ok in results if ok)}/{len(results)} pass")
sys.exit(0 if all(ok for _, ok in results) else 1)
