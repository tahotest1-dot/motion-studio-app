#!/usr/bin/env python3
"""v17 foundation: storage data-loss সুরক্ষা, quality gate raise করে না,
quality_report সৎ হিসাব, clone sample split সৎ, script overwrite নয়,
voice profile প্রয়োগ, music scale। কোনো key/network লাগে না।"""
import json, math, os, sqlite3, sys, tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
for k in ("DATABASE_URL", "GEMINI_API_KEY", "GROQ_API_KEY"):
    os.environ.pop(k, None)

results = []
def check(name, cond, detail=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))

tmp = Path(tempfile.mkdtemp())
import storage, quality, instructions as ins, voice_direction as vd, audio_engine

# ---------- storage: load ব্যর্থ হলে overwrite বন্ধ ----------
db = tmp / "store.db"
a = storage.SQLiteBackend(db)
check("খালি DB load None", a.load() is None)
v1 = a.save({"projects": [{"id": "p1"}], "settings": {"x": 1}})
check("save version ফেরত", v1 == 1 and a.load()["projects"][0]["id"] == "p1")
b = storage.SQLiteBackend(db)
b.load()
a.save({"projects": [{"id": "p2"}], "settings": {"x": 2}})
try:
    b.save({"projects": [], "settings": {}})
    check("version conflict-এ save আটকায়", False)
except storage.StorageConflictError:
    check("version conflict-এ save আটকায়", True)
check("conflict-এর পর data অক্ষত", a.load()["projects"][0]["id"] == "p2")

con = sqlite3.connect(db)
con.execute("UPDATE kv SET data='not-json' WHERE key='settings'")
con.commit(); con.close()
c = storage.SQLiteBackend(db)
try:
    c.load()
    check("corrupt row-এ load সৎ error", False)
except storage.StorageLoadError:
    check("corrupt row-এ load সৎ error", True)
try:
    c.save({"projects": [], "settings": {}})
    check("load ব্যর্থ হলে default দিয়ে overwrite বন্ধ", False)
except storage.StorageLoadError:
    check("load ব্যর্থ হলে default দিয়ে overwrite বন্ধ", True)
st = c.status()
check("status-এ load_error/save_blocked সৎ",
      st["save_blocked"] and st["load_error"] and "warning" in st, str(st)[:200])
c.save({"projects": [], "settings": {}}, force=True)
check("force reset-এ backup থাকে",
      Path(str(db) + ".bak").exists() and c.load()["projects"] == [])

# manifest আছে file নেই -> সৎ status
mf = storage.voice_sample_file_status(
    {"master_file": "master.wav",
     "segments": [{"slot": 0, "file": "slot-0.wav"}]}, tmp / "voice-none")
check("manifest আছে file নেই = সৎ warning",
      mf["state"] == "manifest_without_files" and "warning" in mf, str(mf))

# ---------- quality: কখনো raise নয় ----------
q = quality.check_mp4(tmp / "নেই.mp4")
check("check_mp4 file না থাকলে FAIL, raise নয়", not q["pass"] and q["failures"])
garbage = tmp / "garbage.mp4"
garbage.write_bytes(b"not an mp4" * 3000)
q = quality.check_mp4(garbage, {"size": "9:16", "scenes": [{"template": "অজানা-xyz"}]})
check("check_mp4 নষ্ট file/template-এ FAIL কারণসহ, raise নয়",
      not q["pass"] and q["failures"], str(q["failures"]))
check("fps 24/30 দুটোই pass, অন্য নয়",
      quality._fps_accepted(24)[0] and quality._fps_accepted(30)[0]
      and not quality._fps_accepted(12)[0])
check("fps record মানা হয়",
      quality._fps_accepted(25, project={"render": {"fps": 25}})[0])
bad = quality.colors_contrast({"bg": "#ffffff", "bg2": "#ffffff",
                               "text": "#ffff00", "accent": "#eeeeee"})
good = quality.colors_contrast({"bg": "#0b1026", "bg2": "#1a1040",
                                "text": "#ffffff", "accent": "#ffd400"})
check("custom রঙ contrast: খারাপ fail, ভালো pass",
      not bad["pass"] and good["pass"], f"{bad} {good}")
check("template dict অসম্পূর্ণ হলে FAIL, raise নয়",
      not quality.template_dict_contrast({"id": "x"})["pass"])
check("সব builtin template contrast pass", quality.contrast_check()["pass"])

# ---------- quality_report সৎ ----------
scenes = [{"type": t, "title": "এক দুই", "sub": "ছোট", "icon": i,
           "voice_line": "লাইন।", "subtitle": "লাইন।",
           "visual_cues": [1], "kicker": "পরের ট্রিক"}
          for i, t in enumerate(["hook", "point", "step", "warning", "cta"])]
r = ins.quality_report(scenes)
check("প্রমাণ ছাড়া stage unknown, default নম্বর নয়",
      r["stage_scores"]["trending_research"] is None
      and r["stage_scores"]["voice"] is None
      and r["stage_scores"]["packaging"] is None
      and not r["passed"] and r["score"] == 45, str(r["stage_scores"]))
check("pass_mark একটাই 90", r["pass_mark"] == 90 and ins.PASS_MARK == 90)
r2 = ins.quality_report(scenes, voice_score=100)
check("voice score দিয়ে audio দ্বিগুণ গণনা নয়",
      r2["stage_scores"]["voice"] == 15
      and r2["stage_scores"]["audio_script_clone"] is None)
pack = {"titles": ["t"], "tags": ["x"], "thumbnail": {"text": "থাম্ব"},
        "description": "d", "pinned_comment": "c"}
r3 = ins.quality_report(scenes, {"score": 100}, pack,
                        voice_score=100, audio_score=100)
check("সব প্রমাণ থাকলে 100 pass", r3["score"] == 100 and r3["passed"], str(r3))
r4 = ins.quality_report(scenes, {"score": 0}, pack,
                        voice_score=80, audio_score=100)
check("90-এর নিচে pass নয় (85-89 repair)",
      not r4["passed"] and r4["needs_repair"] and 85 <= r4["score"] < 90,
      str(r4["score"]))

# voice instruction-এ stale fallback লেখা নেই
voice_text = ins.prompt_block(["voice"])
check("voice gate: নীরব fallback/guide finished নয়",
      "নীরবে পরেরটা" not in voice_text and "অপেক্ষা" in voice_text
      and "robotic" in voice_text)

# ---------- script overwrite নয় + voice profile ----------
proj = {"voice": "বাংলা মহিলা কণ্ঠ",
        "script": "আমার নিজের লেখা script, এটা মুছবে না।",
        "scenes": [{"type": "hook", "emotion": "উৎসাহী",
                    "voice_line": "থামুন, দেখুন!"},
                   {"type": "cta", "emotion": "হাসিখুশি CTA",
                    "voice_line": "Subscribe করুন!"}]}
info = vd.direct_project(proj)
check("user script overwrite হয় না",
      proj["script"] == "আমার নিজের লেখা script, এটা মুছবে না।"
      and info["script_mismatch"])
check("editor voice profile pitch/rate direction-এ প্রয়োগ",
      proj["scenes"][0]["voice_direction"]["voice_profile"]["pitch"] == 1.18
      and proj["scenes"][0]["voice_direction"]["pitch"] > 1.18)

# ---------- clone sample split সৎ ----------
SR = 22050
def tone(sec, freq=180, amp=0.4):
    return [amp * math.sin(2 * math.pi * freq * i / SR)
            for i in range(int(sec * SR))]

def master(n_sections):
    samples = []
    for i in range(n_sections):
        samples += tone(6, 140 + i * 20)
        samples += [0.0] * int(2 * SR)
    return vd.encode_wav_bytes(samples, SR)

out = tmp / "voice8"
m = vd.process_master_sample(master(8), "sample.wav", out)
check("৮ অংশ থাকলে ৮ slot split_done",
      m["split_done"] and len(m["segments"]) == 8
      and all((out / f"slot-{i}.wav").exists() for i in range(8)), str(m.get("note")))
out2 = tmp / "voice2"
m2 = vd.process_master_sample(master(2), "sample.wav", out2)
check("২ অংশ থাকলে জোর করে ৮ ভাগ নয়, সৎ warning",
      not m2["split_done"] and len(m2["segments"]) == 2
      and m2["split"]["warnings"] and not (out2 / "slot-7.wav").exists(),
      str(m2.get("note")))
# নতুন master fail হলে পুরনো slot মেশে না
m3 = vd.process_master_sample(b"not-audio" * 5000, "x.mp3", out)
check("নতুন master fail হলে পুরনো set অক্ষত",
      m3.get("kept_previous") and (out / "slot-7.wav").exists()
      and vd.read_manifest(out)["split_done"], str(m3.get("note")))
# slot replace validation
bad_slot = vd.replace_slot_sample(b"junk" * 3000, "x.wav", out, 0)
check("slot replace: নষ্ট file বাতিল, পুরনো থাকে",
      not bad_slot["ok"] and (out / "slot-0.wav").exists(), str(bad_slot))
short = vd.replace_slot_sample(vd.encode_wav_bytes(tone(1), SR), "x.wav", out, 0)
check("slot replace: খুব ছোট বাতিল", not short["ok"], str(short))
ok_slot = vd.replace_slot_sample(vd.encode_wav_bytes(tone(5), SR), "x.wav", out, 0)
check("slot replace: ভালো sample analysisসহ বসে",
      ok_slot["ok"] and ok_slot["analysis"]["seconds"] >= 4, str(ok_slot)[:200])
# manifest corrupt সৎ
(out / "manifest.json").write_text("{নষ্ট", encoding="utf-8")
cm = vd.read_manifest(out)
check("manifest corrupt সৎ error",
      cm and cm.get("corrupt") and cm.get("error"), str(cm))
check("manifest_status corrupt বলে",
      vd.manifest_status(out)["state"] == "manifest_corrupt")
check("corrupt manifest-এর উপর slot লেখা নয়",
      not vd.replace_slot_sample(vd.encode_wav_bytes(tone(5), SR),
                                 "x.wav", out, 1)["ok"])
# manifest আছে file মুছে গেলে
out3 = tmp / "voice3"
vd.process_master_sample(master(8), "sample.wav", out3)
(out3 / "slot-3.wav").unlink()
ms = vd.manifest_status(out3)
check("manifest আছে file নেই = some_files_missing",
      ms["state"] == "some_files_missing"
      and "slot-3.wav" in ms["missing_files"], str(ms["state"]))


# ---------- backend(): Postgres ফিরলে recovery, দুই জায়গায় data হলে নয় ----------
class FakePG(storage.SQLiteBackend):
    host = "fake-pg"
    def ssl_label(self):
        return "verified"
    def ping(self):
        return True

pg_db = tmp / "pg.db"
attempts = {"n": 0}
real_pg = storage.PostgresBackend
class FlakyPG(FakePG):
    def __init__(self):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise RuntimeError("postgres down")
        super().__init__(pg_db)
storage.PostgresBackend = FlakyPG
os.environ["DATABASE_URL"] = "postgresql://u:p@fake-pg/db"
os.environ["MOTION_DB_PATH"] = str(tmp / "fallback.db")
os.environ["MOTION_DATA"] = str(tmp / "store.json")
storage._BACKEND = None; storage._FALLBACK_WARNING = None; storage._FALLBACK_EXTRA = {}
try:
    be = storage.backend()
    check("Postgres down হলে SQLite fallback + warning",
          be.status()["backend"] == "sqlite" and be.status().get("fallback")
          and "warning" in be.status())
    be.save({"projects": [{"id": "fb1"}], "settings": {}})
    storage._LAST_PG_ATTEMPT = 0  # retry সময় পার হয়েছে ধরে নাও
    be2 = storage.backend()
    check("Postgres ফিরলে fallback data তুলে switch",
          isinstance(be2, FlakyPG) and be2.load()["projects"][0]["id"] == "fb1",
          str(type(be2)))
    # দুই জায়গায়ই data: fallback-এ ফিরে গিয়ে আবার চেষ্টা
    storage._BACKEND = storage._make_sqlite_fallback("w", {})
    storage._BACKEND.save({"projects": [{"id": "local"}], "settings": {}})
    storage._LAST_PG_ATTEMPT = 0
    be3 = storage.backend()
    check("দুই জায়গায় data থাকলে চুপচাপ switch নয় + warning",
          be3.status()["backend"] == "sqlite"
          and "দুই জায়গার" in be3.status()["warning"], str(be3.status())[:200])
finally:
    storage.PostgresBackend = real_pg
    storage._BACKEND = None; storage._FALLBACK_WARNING = None
    storage._FALLBACK_EXTRA = {}
    os.environ.pop("DATABASE_URL", None); os.environ.pop("MOTION_DB_PATH", None)
    os.environ.pop("MOTION_DATA", None)

# ---------- audio: music scale + fit note ----------
audio_engine.MUSIC_TRACKS.append(
    {"id": "t-major", "name": "Test Major", "bpm": 100, "root": 220.0,
     "scale": [0, 4, 7, 12]})
audio_engine.MUSIC_TRACKS.append(
    {"id": "t-minor", "name": "Test Minor", "bpm": 100, "root": 220.0,
     "scale": [0, 3, 7, 10]})
f1 = audio_engine.synth_music("Test Major", 2, tmp / "maj.wav")
f2 = audio_engine.synth_music("Test Minor", 2, tmp / "min.wav")
check("music scale field সুরে ব্যবহার হয়",
      f1.read_bytes() != f2.read_bytes())
_, note = audio_engine.fit_samples([0.1] * (SR * 3), SR, 1.0)
check("fit ছাঁটার সৎ note", "ছাঁটা" in note, note)

print(f"\n{sum(results)}/{len(results)} pass")
sys.exit(0 if all(results) else 1)
