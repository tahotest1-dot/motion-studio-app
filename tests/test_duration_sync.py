#!/usr/bin/env python3
"""Duration 4/5/10/20 min + audio-script-icon/image/movement sync + render estimate test।"""
import json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
BASE = Path(__file__).resolve().parent.parent
PORT, ROOT = "8875", "http://127.0.0.1:8875"
results = []
def check(name, cond, detail=""):
    results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
def call(path, body=None):
    req = urllib.request.Request(ROOT + path, method="POST" if body is not None else "GET",
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())

def main():
    tmp = tempfile.mkdtemp()
    env = {**os.environ, "PORT": PORT, "MOTION_DATA": f"{tmp}/store.json"}
    for k in list(env):
        if k.endswith("_API_KEY") or k.startswith("CLOUDFLARE"): env.pop(k)
    srv = subprocess.Popen([sys.executable, str(BASE / "server.py")], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try: call("/api/status"); break
            except Exception: time.sleep(0.2)
        st = call("/api/status")
        check("duration options 4/5/10/20 min আছে",
              all(x in st["duration_options"] for x in (240, 300, 600, 1200)), str(st["duration_options"]))
        for secs in (240, 300, 600, 1200):
            p = call("/api/projects", {"topic": "ফ্রি AI ভিডিও টুল", "seconds": secs})
            total = sum(s["seconds"] for s in p["scenes"])
            check(f"{secs//60} মিনিট: মোট সময় target ±৫%",
                  abs(total - secs) <= secs * 0.05 and p["duration_seconds"] == secs,
                  f"total={total} scenes={len(p['scenes'])}")
            check(f"{secs//60} মিনিট: hook প্রথম, CTA শেষ, warning আছে",
                  p["scenes"][0]["type"] == "hook" and p["scenes"][-1]["type"] == "cta"
                  and any(s["type"] == "warning" for s in p["scenes"]))
            # draft অবস্থায় আসল voice হয়নি: voice unknown, তাই pass নয়
            # (direction score audio stage-এ, voice-এ দ্বিগুণ গণনা নয়);
            # জানা stage-গুলোতে প্রায় পুরো নম্বর + hard gate ঠিক থাকবে
            q = p["quality"]
            check(f"{secs//60} মিনিট: quality সৎ (voice unknown, pass নয়)",
                  q["hard_gates_ok"] and not q["passed"]
                  and q["stage_scores"]["voice"] is None
                  and q["stage_scores"]["audio_script_clone"] is not None
                  and q["score"] >= 0.9 * q["score_max_known"], str(q))
        p = call("/api/projects", {"topic": "মোবাইল অ্যাপ ফ্রি AI", "seconds": 300})
        sc = p["scenes"]
        check("sync: start/end পরপর, ফাঁক নেই",
              all(abs(sc[i]["start"] - sc[i-1]["end"]) < 0.01 for i in range(1, len(sc)))
              and sc[0]["start"] == 0)
        check("sync: subtitle = voice_line প্রতিটা scene-এ",
              all(s["subtitle"] == s["voice_line"] and s["voice_line"] for s in sc))
        check("sync: icon/image/movement প্রতিটা scene-এ",
              all(s.get("icon") and s.get("image_keyword") and s.get("movement")
                  and s.get("image_source") == "own-generated" for s in sc))
        check("sync: পরপর একই icon/movement নয়",
              all(sc[i]["icon"] != sc[i-1]["icon"] and sc[i]["movement"] != sc[i-1]["movement"]
                  for i in range(1, len(sc))))
        check("render estimate সৎ: chunk + সময়ের হিসাব",
              p["render_estimate"]["chunks_5min"] == 1
              and p["render_estimate"]["estimate_minutes"][1] > p["render_estimate"]["estimate_minutes"][0]
              and "chunk" in p["render_estimate"]["note"], p["render_estimate"]["note"])
        exp = call(f"/api/projects/{p['id']}/export")
        check("export-এ sync field (start/movement/image)",
              all("movement" in s and "start" in s for s in exp["scenes"])
              and exp["subtitles"][1]["start"] == sc[1]["start"])
        # assistant বাংলা মিনিট বোঝে
        out = call("/api/assistant", {"text": "ফ্রি AI নিয়ে পাঁচ মিনিটের ভিডিও বানাও"})
        check("assistant 'পাঁচ মিনিট' বুঝে 300s ভিডিও",
              out["action"] == "video_created" and "300 সেকেন্ড" in out["reply"], out["reply"])
        out = call("/api/assistant", {"text": "আজকের auto বিষয়ে ২০ মিনিটের ভিডিও বানাও"})
        check("assistant ২০ মিনিট auto + render সতর্কতা",
              out["action"] == "video_created" and "1200 সেকেন্ড" in out["reply"]
              and "chunk" in out["reply"], out["reply"][:200])
        html = urllib.request.urlopen(ROOT + "/", timeout=10).read().decode()
        check("UI-তে ৪/৫/১০/২০ মিনিট option",
              all(f'value="{x}"' in html for x in (240, 300, 600, 1200)))
        print(f"\n{sum(results)}/{len(results)} pass")
        return 0 if all(results) else 1
    finally:
        srv.terminate()
if __name__ == "__main__":
    sys.exit(main())
