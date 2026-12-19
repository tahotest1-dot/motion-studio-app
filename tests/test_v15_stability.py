#!/usr/bin/env python3
"""v15 stability: SQLite migration+restart, raqm shaping, overflow gate,
word timing, fixed-voice gate, provider rotation, quality gate.
কোনো আসল key লাগে না; network ডাকা হয় না (rotation mock)।"""
import json, os, subprocess, sys, tempfile, time, urllib.request, urllib.error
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
for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
    os.environ.pop(k, None)

# ---------- ধাপ ১: legacy JSON migration ----------
legacy = {"projects": [{"id": "p1", "topic": "পুরনো project"}],
          "triggers": [{"id": "t1", "time": "09:00"}],
          "queue": [], "publish_queue": [{"id": "q1"}],
          "custom_styles": [{"id": "cs1"}], "favorites": ["neon"],
          "used_topics": ["আগের বিষয়"], "assistant_log": [{"text": "হাই"}],
          "topics_cache": {"items": []},
          "settings": {"provider_order": ["groq", "gemini", "openrouter"],
                       "fixed_voice": "gemini",
                       "custom_instructions": [{"id": "ci1", "text": "নিয়ম"}],
                       "instruction_overrides": {}}}
(tmp / "store.json").write_text(json.dumps(legacy, ensure_ascii=False),
                                encoding="utf-8")
import storage
be = storage.backend()
check("legacy store.json SQLite-এ migrate", be.status()["migrated_from"] is not None,
      str(be.status()))
loaded = be.load()
check("migrate-এ project/trigger/queue/style/settings সব আছে",
      loaded["projects"][0]["id"] == "p1" and loaded["triggers"][0]["id"] == "t1"
      and loaded["publish_queue"][0]["id"] == "q1"
      and loaded["custom_styles"][0]["id"] == "cs1"
      and loaded["settings"]["custom_instructions"][0]["id"] == "ci1")
check("DB path MOTION_DATA পাশে .db", str(be.path).endswith("store.db"))
os.environ["MOTION_DB_PATH"] = str(tmp / "custom.db")
check("MOTION_DB_PATH env দিয়ে DB path বদলায়",
      storage.db_path() == tmp / "custom.db")
del os.environ["MOTION_DB_PATH"]

# voice metadata DB-তে
be.save_voice_metadata({"slots": {"0": {"file": "slot-0.wav"}}},
                       [{"slot": 0, "file": "slot-0.wav", "filled": True}])
meta = be.load_voice_metadata()
check("voice sample metadata DB-তে থাকে",
      meta["manifest"]["slots"]["0"]["file"] == "slot-0.wav"
      and meta["slots"][0]["filled"])

# ---------- server restart persistence ----------
PORT = "8891"; ROOT = f"http://127.0.0.1:{PORT}"
def call(path, method="GET", body=None):
    req = urllib.request.Request(ROOT + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")
def start():
    env = {**os.environ, "PORT": PORT, "MOTION_DATA": str(tmp / "store.json")}
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
        env.pop(k, None)
    srv = subprocess.Popen([sys.executable, str(BASE / "server.py")], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            call("/api/status"); return srv
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("server ওঠেনি")

srv = start()
try:
    st, status = call("/api/status")
    check("status-এ storage sqlite + সৎ সীমা",
          status["storage"]["backend"] == "sqlite"
          and "ephemeral" in status["storage"]["note"])
    check("status-এ voice plan স্পষ্ট (gemini, থামবে)",
          status["voice"]["voice_plan"]["fixed_voice"] == "gemini"
          and "থামবে" in status["voice"]["voice_plan"]["on_failure"])
    st, proj = call("/api/projects", "POST",
                    {"topic": "যুক্তাক্ষর পরীক্ষা", "seconds": 15})
    check("project তৈরি", st in (200, 201) and proj.get("id"), str(st))
    pid = proj["id"]
    st, tr = call("/api/triggers", "POST", {"time": "08:30", "topic": "সকাল"})
    check("trigger তৈরি", st == 201)
    st, _ = call("/api/settings", "POST", {"fixed_voice": "gemini"})
    check("fixed voice settings-এ বসে", st == 200)
    # voice gate: key নেই -> robotic fallback নয়, স্পষ্ট 503
    st, audio = call(f"/api/projects/{pid}/audio", "POST", {})
    check("voice gate: Gemini না পেলে থামে, robotic নয়",
          st == 503 and "robotic" in audio.get("error", ""), f"{st} {audio}")
finally:
    srv.terminate(); srv.wait(timeout=10)

srv = start()  # restart
try:
    st, boot = call("/api/bootstrap")
    ids = [p["id"] for p in boot["projects"]]
    check("restart-এর পর project থাকে (SQLite)", pid in ids and "p1" in ids)
    check("restart-এর পর trigger থাকে",
          any(t["time"] == "08:30" for t in boot["triggers"]))
    check("restart-এর পর fixed voice থাকে",
          boot["settings"].get("fixed_voice") == "gemini")
finally:
    srv.terminate(); srv.wait(timeout=10)

# ---------- ধাপ ২: typography ----------
import builtin_render as br
shape = br.shaping_check()
check("বাংলা যুক্তাক্ষর raqm shaping", shape["pass"], shape["note"])
from PIL import Image, ImageDraw
d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
long_title = "ক্ষত্রিয় স্ত্রী কৃষ্ণ যুক্তাক্ষর বাংলাদেশের সবচেয়ে বড় পরীক্ষা এখানেই হচ্ছে আজ"
font, lines, overflow = br.fit_text(d, long_title, 48, 440, max_lines=3)
check("overflow gate: লম্বা title shrink/wrap, শব্দ হারায় না",
      " ".join(lines).split() == long_title.split()
      and all(br._text_w(d, ln, font) <= 440 for ln in lines),
      f"size={font.size} lines={len(lines)} overflow={overflow}")
wt = br.word_timings("ক্ষত্রিয় যুক্তাক্ষর, বাংলাদেশ। পরের কথা শোনো", 5.0, 3.2)
check("word timing আসল speech দৈর্ঘ্যে শেষ, ক্রম ঠিক",
      wt[-1]["end"] == 3.2 and all(wt[i]["end"] <= wt[i + 1]["start"] + 0.001
                                   for i in range(len(wt) - 1)))
check("বিরতি চিহ্নে বেশি সময়", wt[2]["end"] - wt[2]["start"]
      > wt[3]["end"] - wt[3]["start"])

# ---------- ধাপ ৩: rotation + quality ----------
import server
calls = []
DRAFT = json.dumps({"script": "পরীক্ষা", "scenes": [
    {"type": "hook", "title": "হুক", "voice_line": "থামুন দেখুন", "seconds": 3},
    {"type": "warning", "title": "সতর্ক", "voice_line": "ফ্রি limit আছে", "seconds": 3},
    {"type": "cta", "title": "শুরু", "voice_line": "আজই শুরু করুন", "seconds": 3}]},
    ensure_ascii=False)
def fake_provider(pid, prompt):
    calls.append(pid)
    if pid == "gemini" and "সম্পাদক" not in prompt:
        raise RuntimeError("429 quota")
    return DRAFT
server.call_provider = fake_provider
os.environ["GEMINI_API_KEY"] = os.environ["GROQ_API_KEY"] = "test-only"
os.environ["OPENROUTER_API_KEY"] = "test-only"
server.STORE["settings"]["provider_order"] = ["gemini", "groq", "openrouter"]
try:
    script, scenes, used, attempts, fallback = server.generate(
        "পরীক্ষা", "motion", "tutorial", "উৎসাহী", 15)
    check("rotation: Gemini fail -> Groq draft",
          used == "groq" and not fallback and calls[0] == "gemini"
          and "groq" in calls, str(calls))
    calls.clear()
    def fake2(pid, prompt):
        calls.append(pid)
        if pid in ("gemini", "groq") and "সম্পাদক" not in prompt:
            raise RuntimeError("limit")
        return DRAFT
    server.call_provider = fake2
    script, scenes, used, attempts, fallback = server.generate(
        "পরীক্ষা", "motion", "tutorial", "উৎসাহী", 15)
    check("rotation: Groq fail -> OpenRouter draft",
          used == "openrouter" and not fallback
          and calls[:3] == ["gemini", "groq", "openrouter"], str(calls))
finally:
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
        os.environ.pop(k, None)

import quality
con = quality.contrast_check()
check("১০ template contrast pass (WCAG)", con["pass"], str(con["failures"]))

# black video quality fail + আসল proof pass
proof = BASE / "proof" / "test-video-v15.mp4"
if proof.exists():
    q = quality.check_mp4(proof)
    check("v15 proof quality pass + 24fps", q["pass"] and abs(q["checks"]["fps"] - 24) < 0.6,
          json.dumps(q, ensure_ascii=False)[:300])
else:
    check("v15 proof আছে", False, "proof/test-video-v15.mp4 নেই")
black = tmp / "black.mp4"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                "-i", "color=black:s=270x480:r=24:d=2", "-f", "lavfi",
                "-i", "sine=frequency=440:d=2", "-shortest",
                "-c:v", "libx264", "-c:a", "aac", str(black)], check=True)
q = quality.check_mp4(black)
check("কালো video quality FAIL কারণসহ",
      not q["pass"] and any("কালো" in f for f in q["failures"]), str(q["failures"]))

print(f"\n{sum(1 for _, ok in results if ok)}/{len(results)} pass")
sys.exit(0 if all(ok for _, ok in results) else 1)
