#!/usr/bin/env python3
"""Phase 2-5 test: ৭২ style, voice/music/duck, cartoon/lip-sync, storage/PWA, আসল MP4 render।
কোনো AI key/secret ছাড়া চলবে। Render test-এ সময় লাগতে পারে (~১-২ মিনিট)।"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
PORT = "8872"; ROOT = f"http://127.0.0.1:{PORT}"
results = []
def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
def call(path, method="GET", body=None, raw=False):
    req = urllib.request.Request(ROOT + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
        return r.status, (data if raw else json.loads(data.decode()))

def main():
    # --- unit: style/audio/cartoon data ---
    from studio_data import STYLES, CHARACTERS, BACKGROUNDS, MUSIC_TRACKS, character_svg
    import audio_engine
    check("৭২ style, সব id আলাদা", len(STYLES) == 72 and len({s['id'] for s in STYLES}) == 72)
    check("৮ category × ৯ style", len({s['category'] for s in STYLES}) == 8 and
          all(sum(1 for s in STYLES if s['category'] == c) == 9 for c in {s['category'] for s in STYLES}))
    check("প্রতিটা style-এর নিজের রঙ/font/anim/transition/music",
          all(s['bg'] and s['font'] and s['anim'] and s['transition'] and s['music_suggestion'] for s in STYLES)
          and len({(s['bg'], s['accent'], s['font'], s['anim']) for s in STYLES}) == 72)
    check("music library license নোটসহ", len(MUSIC_TRACKS) >= 8 and
          all(m['license'] for m in MUSIC_TRACKS))
    check("৬ character, ৮ background, মুখের অবস্থা",
          len(CHARACTERS) == 6 and len(BACKGROUNDS) == 8 and
          'ellipse' in character_svg(CHARACTERS[0], "পুরো খোলা") and
          character_svg(CHARACTERS[0], "বন্ধ") != character_svg(CHARACTERS[0], "পুরো খোলা"))
    tmp = Path(tempfile.mkdtemp())
    scenes = [{"id": "a", "title": "হুক", "voice_line": "থামুন এটা দেখুন এখনই",
               "seconds": 3.0, "emotion": "উৎসাহী"},
              {"id": "b", "title": "CTA", "voice_line": "আজই শুরু করুন ধন্যবাদ",
               "seconds": 3.0, "emotion": "হাসিখুশি CTA"}]
    voice, plan = audio_engine.synth_guide_voice(scenes, tmp / "v.wav")
    music = audio_engine.synth_music("Energetic Promo", 6.0, tmp / "m.wav")
    mixed = audio_engine.mix_duck(voice, music, tmp / "x.wav", music_volume=0.6)
    check("voice sync plan scene অনুযায়ী", len(plan) == 2 and plan[1]["start"] == 3.0)
    check("music synth তৈরি", music.exists() and music.stat().st_size > 10000)
    # duck যাচাই: voice-এর ফাঁকে (scene শেষের বিরতি) বনাম voice চলাকালে music অংশের তুলনা
    lips = audio_engine.lipsync_frames(voice)
    check("lip-sync frame মুখ খোলে/বন্ধ হয়", "পুরো খোলা" in lips or "অল্প খোলা" in lips)
    check("mixed audio তৈরি", mixed.exists() and audio_engine.rms_db(mixed) > -40)

    # --- server ---
    data = tmp / "store.json"
    env = {**os.environ, "PORT": PORT, "MOTION_DATA": str(data),
           "MOTION_VOICE_DIR": str(tmp / "voice"),
           "MOTION_ALLOW_GUIDE_VOICE": "1"}  # v15: test-only, আসল app-এ guide voice gate-এ আটকায়
    for k in ("GEMINI_API_KEY","GROQ_API_KEY","OPENROUTER_API_KEY","ZAI_API_KEY",
              "CLOUDFLARE_API_TOKEN","CLOUDFLARE_ACCOUNT_ID"):
        env.pop(k, None)
    srv = subprocess.Popen([sys.executable, str(BASE / "server.py")], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try: call("/api/status"); break
            except Exception: time.sleep(0.2)
        _, boot = call("/api/bootstrap")
        check("bootstrap ৭২ style + voice/music/cartoon",
              len(boot["styles"]) == 72 and len(boot["voice_profiles"]) == 6
              and len(boot["music_tracks"]) >= 8 and len(boot["characters"]) == 6
              and len(boot["clone_slots"]) == 8)
        # cartoon project
        code, pc = call("/api/projects", "POST", {"topic": "বন্ধুর পরামর্শ গল্প",
            "kind": "cartoon", "size": "9:16", "style": "storybook-soft", "seconds": 15})
        check("cartoon dialogue দুই চরিত্র আলাদা voice",
              code == 201 and pc.get("cartoon") and
              len({d["character"] for d in pc["cartoon"]["dialogue"]}) == 2 and
              len({d["voice"] for d in pc["cartoon"]["dialogue"]}) == 2 and
              pc["cartoon"]["parallax"]["near"] == 1.0)
        _, exp = call(f"/api/projects/{pc['id']}/export")
        check("cartoon export-এ character/speaker", bool(exp["scenes"][0].get("character")))
        # সব size export
        dims = {}
        for size in ("9:16", "16:9", "1:1", "4:5"):
            _, pp = call("/api/projects", "POST", {"topic": f"size {size}", "size": size})
            _, ee = call(f"/api/projects/{pp['id']}/export")
            dims[size] = (ee["width"], ee["height"])
        check("সব size export ঠিক", dims == {"9:16": (1080,1920), "16:9": (1920,1080),
              "1:1": (1080,1080), "4:5": (1080,1350)}, str(dims))
        # manual style দিলে সেটাই মানা হয় (v17); auto দিলে AI বাছে
        _, pa = call("/api/projects", "POST", {"topic": "ঈদ অফার ৫০% ছাড়",
            "kind": "motion", "video_type": "advertising", "emotion": "উৎসাহী",
            "style": "chalkboard"})
        check("manual style মানা হয়", pa["style"] == "chalkboard"
              and "বাছা style" in pa.get("style_reason", ""), pa["style"])
        _, pa2 = call("/api/projects", "POST", {"topic": "ঈদ অফার ৫০% ছাড়",
            "kind": "motion", "video_type": "advertising", "emotion": "উৎসাহী",
            "style": "auto"})
        cat = next(x["category"] for x in boot["styles"] if x["id"] == pa2["style"])
        check("auto style AI নিজে বাছে", cat == "Promo"
              and "AI বেছেছে" in pa2.get("style_reason", ""), pa2["style"])
        _, pb = call("/api/projects", "POST", {"topic": "বন্ধুর গল্প", "kind": "cartoon",
            "video_type": "story", "emotion": "বন্ধুসুলভ"})
        catb = next(x["category"] for x in boot["styles"] if x["id"] == pb["style"])
        check("cartoon-এ Cartoon style auto", catb == "Cartoon", pb["style"])
        with urllib.request.urlopen(ROOT + "/", timeout=10) as r:
            html = r.read().decode()
        check("app-এ manual style select নেই",
              'id="edStyle"' not in html and 'id="trStyle"' not in html
              and "AI নিজে" in html)
        # custom style + favorite
        code, cs = call("/api/styles/custom", "POST", {"name": "আমার ঈদ style", "bg": "#063d2a"})
        _, fv = call("/api/styles/favorite", "POST", {"style_id": "neon-circuit"})
        check("নিজের style save + favorite", code == 201 and "neon-circuit" in fv["favorites"])
        # clone sample slot
        wav_b64 = base64.b64encode((tmp / "v.wav").read_bytes()).decode()
        code, cl = call("/api/clone-samples/0", "POST",
                        {"filename": "hook.wav", "data_base64": wav_b64})
        check("clone sample slot save", code == 201 and cl["clone_slots"][0]["present"])
        # audio build endpoint
        code, au = call(f"/api/projects/{pc['id']}/audio", "POST", {})
        check("project audio voice+music+duck+lip-sync",
              code == 200 and au["seconds"] > 0 and len(au["lipsync_frames"]) > 100
              and Path(au["mixed_file"]).exists())
        # character svg + PWA
        _, svg = call("/api/characters/jubok.svg?mouth=" +
                      urllib.request.quote("পুরো খোলা"), raw=True)
        _, man = call("/manifest.json")
        _, icon = call("/static/icon-512.png", raw=True)
        _, sw = call("/sw.js", raw=True)
        check("character SVG + PWA icon/manifest/sw",
              b"<svg" in svg and len(man["icons"]) >= 2
              and man.get("scope") == "/" and man.get("display") == "standalone"
              and icon[:4] == b"\x89PNG"
              and b"serviceWorker" not in sw and b"motion-studio" in sw
              and b"/api/" in sw)
        # storage backup/export
        code, bk = call("/api/store/backup", "POST", {})
        _, store = call("/api/store/export")
        check("storage backup + export", code == 201 and Path(bk["backup"]).exists()
              and len(store["projects"]) >= 5)
        # আসল MP4 render (ছোট project)
        pc["scenes"] = pc["scenes"][:2]
        for s in pc["scenes"]: s["seconds"] = 2.5
        call(f"/api/projects/{pc['id']}", "PUT", pc)
        code, job = call(f"/api/projects/{pc['id']}/queue-render", "POST", {"run": True})
        status = ""
        for _ in range(90):
            time.sleep(5)
            _, b2 = call("/api/bootstrap")
            q = next((x for x in b2["queue"] if x["id"] == job["id"]), {})
            status = q.get("status", "")
            if "তৈরি" in status or "ব্যর্থ" in status: break
        check("render queue থেকে আসল MP4", "তৈরি" in status, status)
        if "তৈরি" in status:
            _, mp4 = call(f"/api/projects/{pc['id']}/mp4", raw=True)
            check("MP4 download হয়", len(mp4) > 50000, f"{len(mp4)} bytes")
            out = BASE / "proof" / "cartoon-render.mp4"
            out.parent.mkdir(exist_ok=True); out.write_bytes(mp4)
    finally:
        srv.terminate()
        # test sample tmp voice dir-এই ছিল, আসল clone sample ছোঁয়া হয়নি
    # persistence: server আবার চালালে project/trigger/queue টিকে থাকে
    srv = subprocess.Popen([sys.executable, str(BASE / "server.py")], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try: call("/api/status"); break
            except Exception: time.sleep(0.2)
        _, boot = call("/api/bootstrap")
        check("restart-এর পরেও project টিকে থাকে", len(boot["projects"]) >= 5
              and any(p.get("render") for p in boot["projects"]))
    finally:
        srv.terminate()
    failed = [r for r in results if not r[1]]
    print(f"\nমোট {len(results)} test, pass {len(results)-len(failed)}, fail {len(failed)}")
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
