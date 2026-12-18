#!/usr/bin/env python3
"""v9 voice direction: এক বড় sample -> ৮ emotion reference, script emotion/
pronunciation direction (voiceover/podcast/documentary/storyteller/news),
clone hook + সৎ fallback status, clean UI অপরিবর্তিত।"""
import base64, json, math, os, subprocess, sys, tempfile, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import voice_direction as vd

results = []
def check(n, c, d=""):
    results.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (f" — {d}" if d else ""))

SR = 22050
def tone(seconds, freq=180, amp=0.4):
    return [amp * math.sin(2 * math.pi * freq * i / SR) *
            (0.7 + 0.3 * math.sin(2 * math.pi * 3 * i / SR)) for i in range(int(seconds * SR))]

def master_wav():
    """৮ অংশ, প্রতি অংশে বাক্যের ফাঁক ০.৩s, অংশের মাঝে ২s চুপ — আসল record-এর মতো।"""
    samples = []
    for sec in range(8):
        for sent in range(3):
            samples += tone(3.6, 140 + sec * 25, 0.32 + sec * 0.02)
            samples += [0.0] * int(0.3 * SR)
        samples += [0.0] * int(2.0 * SR)
    return vd.encode_wav_bytes(samples, SR), len(samples) / SR

def unit_tests(tmp):
    # pronunciation + numbers
    spoken, used = vd.pronounce_text("Claude AI দিয়ে ৫ মিনিটে 1080p MP4, ১০০% Free!")
    check("উচ্চারণ respelling", "ক্লড" in spoken and "এআই" in spoken and "পাঁচ" in spoken
          and "একশো শতাংশ" in spoken and "ফ্রি" in spoken, spoken)
    check("সংখ্যা কথায়", vd.number_to_bangla(2026) == "দুই হাজার ছাব্বিশ"
          and vd.number_to_bangla(15) == "পনেরো" and vd.number_to_bangla(100000) == "এক লাখ")
    check("chunk ১-২ বাক্য", all(len(c) <= 200 for c in vd.split_chunks("এক। " * 40)))
    # direction styles
    for style, slot in (("documentary", 5), ("podcast", 6), ("storyteller", 7), ("news", 7)):
        d = vd.direct_scene({"voice_line": "এটা সত্যিই অবাক করা খবর।", "emotion": "বন্ধুসুলভ",
                             "type": "point"}, style)
        check(f"style {style} reference slot {slot}", d["reference_slot"] == slot
              and d["style"] == style and d["clone_settings"]["temperature"] > 0)
    hook = vd.direct_scene({"voice_line": "থামুন! মাত্র ৫ মিনিটে Free!", "emotion": "উৎসাহী",
                            "type": "hook"}, "documentary")
    check("hook নিজের emotion reference", hook["reference_slot"] == 0 and "পাঁচ" in hook["spoken_text"]
          and hook["emphasis"])
    # project direction sheet
    proj = {"video_type": "documentary", "kind": "motion", "voice_style": "auto",
            "scenes": [{"type": "hook", "emotion": "উৎসাহী", "voice_line": "থামুন, এটা দেখুন!"},
                       {"type": "warning", "emotion": "সিরিয়াস", "voice_line": "তবে limit আছে, মনে রাখবেন।"},
                       {"type": "cta", "emotion": "হাসিখুশি CTA", "voice_line": "Subscribe করে পাশে থাকুন!"}]}
    info = vd.direct_project(proj)
    check("director+clean script+sheet", info["score"] == 100 and "[" in info["director_script"]
          and "[" not in info["clean_script"] and len(info["generation_sheet"]) == 3
          and proj["scenes"][0]["subtitle"] == "থামুন, এটা দেখুন!")
    # sample split + analysis + clean
    data, secs = master_wav()
    check("master ~২ মিনিট", 100 < secs < 130, f"{secs:.0f}s")
    out = Path(tmp) / "voice"
    manifest = vd.process_master_sample(data, "amar-sample.wav", out)
    check("৮টা emotion segment ভাগ", manifest["split_done"] and len(manifest["segments"]) == 8
          and all((out / f"slot-{i}.wav").exists() for i in range(8)))
    check("segment ক্রম/সময় ঠিক", all(8 < x["seconds"] < 20 for x in manifest["segments"])
          and manifest["segments"][0]["start"] < manifest["segments"][7]["start"],
          str([(x["start"], x["seconds"]) for x in manifest["segments"]]))
    seg, sr = vd.decode_wav_bytes((out / "slot-0.wav").read_bytes())
    a = vd.analyze_samples(seg, sr)
    check("segment পরিষ্কার+loudness সমান", -24 < a["rms_db"] < -12 and a["clipping_pct"] == 0,
          str(a))
    check("analysis সৎ warning ব্যবস্থা", "warnings" in manifest["analysis"]
          and manifest["analysis"]["grade"] in ("ভালো", "চলবে", "দুর্বল"))
    # ভুয়া mp3 -> split হয়নি, সৎ note (ffmpeg থাকলেও fail হবে)
    m2 = vd.process_master_sample(b"not-audio" * 5000, "x.mp3", Path(tmp) / "voice2")
    check("non-wav ভুয়া split নয়", m2["split_done"] is False and bool(m2["note"]))
    check("পড়ার script ৮ অংশ", len(vd.SAMPLE_SECTIONS) == 8
          and sum(len(x["text"].split()) for x in vd.SAMPLE_SECTIONS) > 250)

# ---- mock clone hook ----
clone_calls = []
class CloneHook(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        clone_calls.append(body)
        wav = vd.encode_wav_bytes(tone(3.0, 200, 0.35), SR)
        self.send_response(200); self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(wav))); self.end_headers()
        self.wfile.write(wav)

def main():
    tmp = tempfile.mkdtemp()
    unit_tests(tmp)
    hook = ThreadingHTTPServer(("127.0.0.1", 0), CloneHook)
    threading.Thread(target=hook.serve_forever, daemon=True).start()
    port, root = "8881", "http://127.0.0.1:8881"
    env = {**os.environ, "PORT": port, "MOTION_DATA": f"{tmp}/store.json",
           "MOTION_VOICE_DIR": f"{tmp}/voice-samples",
           "CLONE_TTS_URL": f"http://127.0.0.1:{hook.server_address[1]}/clone",
           "MOTION_DISABLE_GOOGLE_TTS": "1"}
    for k in list(env):
        if k.endswith("_API_KEY") or k.startswith(("CLOUDFLARE", "YT_", "FB_")):
            env.pop(k)
    srv = subprocess.Popen([sys.executable, str(BASE / "server.py")], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def call(path, body=None, method=None):
        req = urllib.request.Request(root + path, method=method or ("POST" if body is not None else "GET"),
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.loads(r.read().decode())
    try:
        for _ in range(50):
            try: call("/api/status"); break
            except Exception: time.sleep(0.2)
        html = urllib.request.urlopen(root + "/", timeout=10).read().decode()
        home = html.split('data-page="video"')[0]
        check("clean home অপরিবর্তিত", "micBtn" in home and "masterSample" not in home)
        check("settings-এ বড় sample upload+script", "masterSample" in html and "sampleScript" in html
              and "cloneStatus" in html and html.index("masterSample") > html.index('data-page="settings"'))
        st = call("/api/clone/status")
        check("sample ছাড়া সৎ status", st["clone"]["state"] == "no_sample"
              and st["clone"]["engine_ready"] is False and len(st["clone_slots"]) == 8)
        out = call("/api/assistant", {"text": "clone অবস্থা বলো"})
        check("assistant clone সৎ উত্তর", out["action"] == "clone_status" and "0/8" in out["reply"])
        out = call("/api/assistant", {"text": "sample কিভাবে দেবো"})
        check("assistant sample guide", out["action"] == "clone_sample_guide" and "২-৩ মিনিট" in out["reply"])
        # master upload -> split
        data, _ = master_wav()
        out = call("/api/clone-samples/master",
                   {"filename": "amar.wav", "data_base64": base64.b64encode(data).decode()})
        check("master upload+split API", out["manifest"]["split_done"]
              and out["clone"]["slots_ready"] == 8 and out["clone"]["engine_ready"] is True,
              out["clone"]["state"])
        # project + direction
        p = call("/api/projects", {"topic": "ফ্রি AI দিয়ে ভিডিও", "seconds": 30,
                                   "voice_style": "documentary"})
        check("project voice direction", p["voice_direction"]["style"] == "documentary"
              and all(s.get("voice_direction") for s in p["scenes"])
              and p["voice_direction"]["score"] >= 80, str(p["voice_direction"]["checks"]))
        # audio: clone hook/CTA
        audio = call(f"/api/projects/{p['id']}/audio", {})
        check("clone hook/CTA চলেছে", audio["clone_used_scenes"] >= 2
              and "clone" in audio["honest_note"].lower(), audio["honest_note"])
        check("clone hook-এ reference+direction গেছে", len(clone_calls) >= 2
              and all(c.get("reference_audio_base64") and c.get("settings") for c in clone_calls)
              and {c["reference_slot"] for c in clone_calls} <= {0, 4, 5})
        check("route sheet সৎ", all(x["route_used"] for x in audio["sync_plan"])
              and any(x["route_used"] == "clone-hook" for x in audio["sync_plan"]))
        # assistant style + direction
        out = call("/api/assistant", {"text": "podcast voice style করো"})
        check("assistant voice style", out["action"] == "voice_style_set"
              and out["data"]["voice_style"] == "podcast")
        out = call("/api/assistant", {"text": "voice direction দেখাও"})
        check("assistant direction দেখায়", out["action"] == "voice_direction")
        # delete sample -> সৎ no_sample
        out = call("/api/clone-samples/master", method="DELETE")
        check("sample delete+status", out["clone"]["state"] == "no_sample"
              and out["clone"]["slots_ready"] == 0)
        # ছোট sample reject
        try:
            call("/api/clone-samples/master",
                 {"filename": "x.wav", "data_base64": base64.b64encode(b"x" * 100).decode()})
            check("ছোট sample reject", False)
        except urllib.error.HTTPError as e:
            check("ছোট sample reject", e.code == 400)
    finally:
        srv.terminate(); hook.shutdown()
    print(f"\n{sum(results)}/{len(results)} pass")
    sys.exit(0 if all(results) else 1)

if __name__ == "__main__":
    main()
