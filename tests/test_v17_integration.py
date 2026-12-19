#!/usr/bin/env python3
"""v17 শেষ integration ফাঁক: /sw.js, manifest, packaging PUT, trigger PUT,
audio/thumbnail GET, storage warning, slot upload যাচাই, quality
audio/voice আলাদা score, MP4 logo, bootstrap summary।
কোনো আসল key/network লাগে না (guide voice শুধু এই test env-এ)।"""
import base64, io, json, math, os, sys, tempfile, threading, urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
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
os.environ["MOTION_DB_PATH"] = str(tmp / "motion.db")
os.environ["MOTION_ALLOW_GUIDE_VOICE"] = "1"
for k in list(os.environ):
    if k.endswith("_API_KEY") or k.startswith(
            ("CLOUDFLARE", "DRIVE_SYNC", "YT_", "FB_", "DATABASE_URL",
             "MOTION_WAKE", "CLONE_")):
        os.environ.pop(k, None)

import server
import storage
import voice_direction as vd
import builtin_render as br

srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ROOT = f"http://127.0.0.1:{srv.server_address[1]}"

def call(path, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(ROOT + path, method=method, data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            payload = r.read()
            try:
                return r.status, json.loads(payload.decode()), r.headers
            except Exception:
                return r.status, payload, r.headers
    except urllib.error.HTTPError as e:
        payload = e.read()
        try:
            return e.code, json.loads(payload.decode()), e.headers
        except Exception:
            return e.code, payload, e.headers

# 1) /sw.js + /manifest.json
code, sw, hdr = call("/sw.js")
check("/sw.js মূল scope headerসহ", code == 200
      and hdr.get("Service-Worker-Allowed") == "/"
      and "no-cache" in (hdr.get("Cache-Control") or "")
      and b"motion-studio" in sw, str(hdr.get("Service-Worker-Allowed")))
code, man, hdr = call("/manifest.json")
static_man = json.loads((BASE / "static" / "manifest.json").read_text())
check("/manifest.json static file থেকেই", code == 200 and man == static_man
      and man.get("scope") == "/")

# project তৈরি (key ছাড়া template fallback)
code, proj, _ = call("/api/projects", "POST",
                     {"topic": "ফ্রি AI টুল", "seconds": 15})
pid = proj["id"]
check("project তৈরি", code == 201 and proj["packaging"]["titles"])

# 7) direction = audio_score, voice এখনো unknown (আসল voice হয়নি)
q = proj["quality"]
check("quality: direction audio-তে, voice unknown",
      q["stage_scores"]["audio_script_clone"] is not None
      and q["stage_scores"]["voice"] is None
      and "voice" in q["unknown_stages"] and not q["passed"], str(q["stage_scores"]))
score, _an = server._real_voice_score(
    [0.3 * math.sin(2 * math.pi * 220 * i / 22050) for i in range(22050)],
    22050, ["gemini-tts"])
gscore, _ = server._real_voice_score([0.3] * 22050, 22050,
                                     ["guide-voice-fallback"])
check("voice_score শুধু আসল voice-এর পর", score is not None and gscore is None,
      f"gemini={score} guide={gscore}")

# 2) packaging PUT: বাছা title save থাকে, অবৈধ বাছাই 400
titles = proj["packaging"]["titles"]
code, out, _ = call(f"/api/projects/{pid}", "PUT",
                    {"packaging": {"chosen_title": titles[1]}})
check("packaging chosen_title save", code == 200
      and out["packaging"]["chosen_title"] == titles[1])
code, boot, _ = call("/api/bootstrap")
saved = next(x for x in boot["projects"] if x["id"] == pid)
check("bootstrap-এও বাছা title থাকে",
      saved["packaging"]["chosen_title"] == titles[1])
code, out, _ = call(f"/api/projects/{pid}", "PUT",
                    {"packaging": {"chosen_title": "তালিকায় নেই এমন title"}})
check("তালিকার বাইরের title 400", code == 400 and "error" in out, str(out))
code, out, _ = call(f"/api/projects/{pid}", "PUT",
                    {"packaging": {"titles": "list নয়"}})
check("packaging ভুল আকার 400", code == 400)

# 3) trigger PUT toggle + edit + validation
code, tr, _ = call("/api/triggers", "POST", {"time": "09:00", "count": 1})
tid = tr["id"]
code, out, _ = call(f"/api/triggers/{tid}", "PUT", {"enabled": False})
check("trigger toggle বন্ধ", code == 200 and out["enabled"] is False)
code, out, _ = call(f"/api/triggers/{tid}", "PUT",
                    {"enabled": True, "time": "21:30", "count": 2,
                     "topic": "নতুন বিষয়"})
check("trigger edit", code == 200 and out["enabled"] is True
      and out["time"] == "21:30" and out["count"] == 2
      and out["topic"] == "নতুন বিষয়", str(out))
for bad in ({"time": "25:99"}, {"enabled": "yes"}, {"count": 99},
            {"video_type": "bogus"}, {}):
    code, out, _ = call(f"/api/triggers/{tid}", "PUT", bad)
    if code != 400:
        break
check("trigger অবৈধ edit 400", code == 400, str(bad))
code, out, _ = call("/api/triggers/nonexist123", "PUT", {"enabled": False})
check("trigger না থাকলে 404", code == 404)

# 4) audio GET: আগে 404 JSON, audio বানানোর পর wav; thumbnail alias
code, out, _ = call(f"/api/projects/{pid}/audio")
check("audio না থাকলে 404 JSON", code == 404 and "error" in out, str(out))
code, au, _ = call(f"/api/projects/{pid}/audio", "POST", {})
check("audio তৈরি (guide, test env)", code == 200 and au["seconds"] > 0)
code, wav, hdr = call(f"/api/projects/{pid}/audio")
check("audio GET wav serve", code == 200
      and "audio" in (hdr.get("Content-Type") or "")
      and wav[:4] == b"RIFF", str(hdr.get("Content-Type")))
code, png, hdr = call(f"/api/projects/{pid}/thumbnail")
check("thumbnail alias image", code == 200
      and "image/png" in (hdr.get("Content-Type") or "")
      and png[:4] == b"\x89PNG")
code, out, _ = call("/api/projects/nonexist123/audio")
check("project না থাকলে audio 404", code == 404 and "error" in out)

# 6) slot upload যাচাই: junk 400, ঠিক sample 201 + manifest
junk = base64.b64encode(b"junk" * 3000).decode()
code, out, _ = call("/api/clone-samples/0", "POST",
                    {"filename": "x.wav", "data_base64": junk})
check("slot junk upload 400", code == 400 and "error" in out, str(out)[:120])
tone = [0.4 * math.sin(2 * math.pi * 200 * i / 22050)
        for i in range(22050 * 5)]
good = base64.b64encode(vd.encode_wav_bytes(tone, 22050)).decode()
code, out, _ = call("/api/clone-samples/0", "POST",
                    {"filename": "hook.wav", "data_base64": good})
check("slot ঠিক sample save + manifest", code == 201
      and out["clone_slots"][0]["present"]
      and out["manifest"]["segments"], str(out.get("seconds")))
code, out, _ = call("/api/clone-samples/0", "POST",
                    {"filename": "x.wav", "data_base64": junk})
code2, clone_out, _ = call("/api/clone/status")
check("ব্যর্থ upload-এ পুরনো slot অটুট", code == 400
      and clone_out["clone_slots"][0]["present"]
      and clone_out["clone"]["manifest_status"]["state"] in
      ("ok", "some_files_missing"), str(clone_out["clone"]["manifest_status"]))

# 8) logo overlay: text/image, corner অনুযায়ী অবস্থান
from PIL import Image
buf = io.BytesIO()
Image.new("RGBA", (120, 60), (255, 0, 0, 255)).save(buf, "PNG")
data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
ov, x, y, rec = br._logo_overlay(
    {"logo": {"text": "", "image": data_url, "corner": "bottom-left",
              "size": 64}}, 540, 960)
check("logo image overlay bottom-left", ov is not None and rec["applied"]
      and rec["kind"] == "image" and x < 100 and y > 600, str(rec))
ov, x, y, rec = br._logo_overlay(
    {"logo": {"text": "The Digital Creator", "image": "",
              "corner": "top-right", "size": 64}}, 540, 960)
check("logo text overlay top-right", ov is not None and rec["kind"] == "text"
      and x > 200 and y < 60, str(rec))
ov, _x, _y, rec = br._logo_overlay(
    {"logo": {"text": "নাম", "image": "data:image/png;base64,@@@",
              "corner": "top-left"}}, 540, 960)
check("logo ছবি নষ্ট হলে text fallback + warning",
      ov is not None and rec["kind"] == "text" and rec["warning"], str(rec))
# logo PUT validation: data URL কাটা নয়, অবৈধ corner/image 400
code, out, _ = call(f"/api/projects/{pid}", "PUT",
                    {"logo": {"text": "নাম", "image": data_url,
                              "corner": "bottom-right", "size": 64}})
check("logo PUT data URL পুরোটা থাকে", code == 200
      and out["logo"]["image"] == data_url
      and out["logo"]["corner"] == "bottom-right")
code, out, _ = call(f"/api/projects/{pid}", "PUT",
                    {"logo": {"corner": "মাঝখানে"}})
check("logo অবৈধ corner 400", code == 400)
code, out, _ = call(f"/api/projects/{pid}", "PUT",
                    {"logo": {"image": "javascript:alert(1)"}})
check("logo অবৈধ image 400", code == 400)

# 11) bootstrap/status summary
code, boot, _ = call("/api/bootstrap")
check("bootstrap drive/queue/storage summary",
      isinstance(boot.get("drive_sync"), dict)
      and isinstance(boot.get("queue_summary"), dict)
      and isinstance(boot.get("storage"), dict)
      and "storage_warning" in boot)
code, st, _ = call("/api/status")
check("status storage voice_filesসহ",
      isinstance(st.get("storage"), dict)
      and "voice_files" in st["storage"], str(st["storage"].keys()))

# 5) storage save ব্যর্থ: crash নয়, status-এ সৎ warning
backend = storage.backend()
orig_save = backend.save
def boom(store):
    raise storage.StorageLoadError("test load ব্যর্থ")
backend.save = boom
try:
    ok = server.save_store(server.STORE)
    code, st, _ = call("/api/status")
    check("save ব্যর্থ ধরা + status warning", ok is False and code == 200
          and "save আটকানো" in (st.get("storage_warning") or ""),
          st.get("storage_warning", "")[:160])
finally:
    backend.save = orig_save
check("save আবার চললে warning মুছে", server.save_store(server.STORE) is True
      and server.STORE_SAVE_ERROR is None)

failed = [r for r in results if not r[1]]
print(f"\nমোট {len(results)} test, pass {len(results) - len(failed)}, "
      f"fail {len(failed)}")
sys.exit(1 if failed else 0)
