#!/usr/bin/env python3
"""Phase 1 test — server চালিয়ে প্রতিটা অংশ যাচাই। কোনো AI key ছাড়াই চলবে (fallback পথ)।"""
import json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PORT = "8871"
ROOT = f"http://127.0.0.1:{PORT}"
results = []

def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))

def call(path, method="GET", body=None):
    req = urllib.request.Request(ROOT + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, json.loads(r.read().decode())

def main():
    tmp = tempfile.mkdtemp()
    env = {**os.environ, "PORT": PORT, "MOTION_DATA": f"{tmp}/store.json"}
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "ZAI_API_KEY",
              "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"):
        env.pop(k, None)  # key ছাড়া fallback পথ test
    srv = subprocess.Popen([sys.executable, str(BASE / "server.py")], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                call("/api/status"); break
            except Exception:
                time.sleep(0.2)
        code, st = call("/api/status")
        check("status endpoint", code == 200 and st["styles"] == 72, f"styles={st['styles']}")
        check("সব provider key নেই বলে সৎ report",
              all(not p["key_set"] for p in st["providers"]),
              ",".join(p["id"] for p in st["providers"]))
        check("provider ক্রম ঠিক", [p["id"] for p in st["providers"]] ==
              ["gemini", "groq", "openrouter", "zai", "cloudflare"])

        _, boot = call("/api/bootstrap")
        check("bootstrap: ৭২ style, ৪ size", len(boot["styles"]) == 72 and len(boot["sizes"]) == 4)
        check("প্রতি style-এ রঙ আছে", all(s["bg"] and s["accent"] for s in boot["styles"]))

        # বিষয় দিলে scene তৈরি (key ছাড়া template fallback, কাজ থামবে না)
        code, p = call("/api/projects", "POST", {"topic": "ফ্রি AI দিয়ে ভিডিও বানানো",
            "kind": "motion", "video_type": "tutorial", "size": "9:16",
            "style": "neon-circuit", "emotion": "উৎসাহী", "seconds": 30})
        check("বিষয় থেকে project তৈরি", code == 201 and len(p["scenes"]) >= 4,
              f"scenes={len(p['scenes'])} ai={p['ai_used']}")
        check("fallback হলেও script আছে", bool(p["script"]) and p["ai_used"] == "template-fallback")
        check("rotation চেষ্টার নোট আছে", len(p["ai_attempts"]) == 5)
        _, boot2 = call("/api/bootstrap")
        check("fallback-এ ai-retry queue জমেছে",
              any(q["kind"] == "ai-retry" and q["project_id"] == p["id"] for q in boot2["queue"]))

        # editor বদল save হয় কিনা
        p["scenes"][0]["title"] = "বদলানো শিরোনাম ক্ষমতা"
        p["colors"]["accent"] = "#00ffcc"; p["stage"] = "draft"
        p["logo"]["text"] = "The Digital Creator"
        code, p2 = call(f"/api/projects/{p['id']}", "PUT", p)
        check("editor বদল save", code == 200 and p2["scenes"][0]["title"].startswith("বদলানো")
              and p2["colors"]["accent"] == "#00ffcc" and p2["stage"] == "draft")

        # export Remotion আকারে
        code, exp = call(f"/api/projects/{p['id']}/export")
        check("export scene JSON (Remotion কাঠামো)",
              exp["width"] == 1080 and exp["height"] == 1920 and len(exp["scenes"]) == len(p["scenes"])
              and len(exp["subtitles"]) == len(p["scenes"]) and exp["fps"] == 30,
              f"{exp['width']}x{exp['height']}")
        check("export-এ বদলানো লেখা আছে", exp["scenes"][0]["title"].startswith("বদলানো"))

        # cartoon + অন্য size
        code, pc = call("/api/projects", "POST", {"topic": "গ্রামের গল্প", "kind": "cartoon",
            "size": "16:9", "style": "village-day"})
        _, expc = call(f"/api/projects/{pc['id']}/export")
        check("cartoon 16:9 export", expc["width"] == 1920 and expc["height"] == 1080)

        # trigger: যত খুশি যোগ, run, মুছা
        ids = []
        for t in ("09:00", "13:00", "17:00", "21:00"):
            code, tr = call("/api/triggers", "POST", {"time": t, "topic": f"{t} ভিডিও",
                "count": 1, "emotion": "বন্ধুসুলভ", "style": "bold-caption"})
            ids.append(tr["id"])
        _, boot3 = call("/api/bootstrap")
        check("৪টা trigger যোগ হয়েছে", len(boot3["triggers"]) == 4)
        code, run = call(f"/api/triggers/{ids[0]}/run", "POST", {})
        check("trigger চালালে ভিডিও queue-তে", len(run["made_project_ids"]) == 1)
        _, boot4 = call("/api/bootstrap")
        check("queue-তে OK অপেক্ষার package",
              any(q["kind"] == "video-package" for q in boot4["queue"]))
        code, d = call(f"/api/triggers/{ids[3]}", "DELETE")
        check("trigger মোছা যায়", d["deleted"] == 1)

        # drag-drop / agent arrange
        code, s = call("/api/agent/arrange", "POST",
                       {"provider_order": ["groq", "gemini", "openrouter", "zai", "cloudflare"],
                        "section_order": ["editor", "new", "projects", "triggers", "queue", "ai"]})
        check("agent নিজে সাজাতে পারে", s["settings"]["provider_order"][0] == "groq"
              and s["providers"][0]["id"] == "groq")

        # duplicate + render queue
        code, dup = call(f"/api/projects/{p['id']}/duplicate", "POST", {})
        check("project duplicate", code == 201 and dup["id"] != p["id"])
        code, job = call(f"/api/projects/{p['id']}/queue-render", "POST", {})
        check("render queue job", code == 201 and job["kind"] == "render")

        # frontend file আসে কিনা
        with urllib.request.urlopen(ROOT + "/", timeout=10) as r:
            html = r.read().decode()
        check("frontend page বাংলা", "নতুন ভিডিও" in html and "এক চাপে" in html)
        with urllib.request.urlopen(ROOT + "/static/app.js", timeout=10) as r:
            js = r.read().decode()
        check("frontend JS (editor/undo/drag)", "undoStack" in js and "makeDraggable" in js)
    finally:
        srv.terminate()
    failed = [r for r in results if not r[1]]
    print(f"\nমোট {len(results)} test, pass {len(results)-len(failed)}, fail {len(failed)}")
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
