#!/usr/bin/env python3
"""Voice UI + auto trending idea (dedupe/score) + visible/applied rules test।"""
import json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
BASE = Path(__file__).resolve().parent.parent
PORT, ROOT = "8874", "http://127.0.0.1:8874"
results = []
def check(name, cond, detail=""):
    results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
def call(path, body=None):
    req = urllib.request.Request(ROOT + path, method="POST" if body is not None else "GET",
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())
def ask(text, confirmed=False):
    return call("/api/assistant", {"text": text, "confirmed": confirmed})

RSS = """<?xml version="1.0"?><rss><channel>
<item><title>বাংলাদেশ ক্রিকেট জয়</title></item>
<item><title>Gemini ফ্রি AI ভিডিও টুল আপডেট</title></item>
<item><title>Gemini ফ্রি AI ভিডিও টুল আপডেট</title></item>
<item><title>মোবাইলে ফ্রি AI ছবি বানানো অ্যাপ</title></item>
</channel></rss>"""
NEWS = """<?xml version="1.0"?><rss><channel>
<item><title>ChatGPT নতুন ফ্রি ফিচার - টেক খবর</title></item>
</channel></rss>"""

def main():
    tmp = tempfile.mkdtemp()
    Path(tmp, "trends.xml").write_text(RSS, encoding="utf-8")
    Path(tmp, "news.xml").write_text(NEWS, encoding="utf-8")
    env = {**os.environ, "PORT": PORT, "MOTION_DATA": f"{tmp}/store.json",
           "TRENDS_RSS_URL": Path(tmp, "trends.xml").as_uri(),
           "NEWS_RSS_URL": Path(tmp, "news.xml").as_uri()}
    for k in list(env):
        if k.endswith("_API_KEY") or k.startswith("CLOUDFLARE"): env.pop(k)
    srv = subprocess.Popen([sys.executable, str(BASE / "server.py")], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try: call("/api/status"); break
            except Exception: time.sleep(0.2)
        # --- auto idea: score + dedupe ---
        topics = call("/api/topics")["topics"]
        titles = [t["title"] for t in topics]
        check("trending fetch + duplicate বাদ", len(titles) == len(set(titles)) == 4, str(titles))
        check("niche score: AI বিষয় ক্রিকেটের উপরে",
              topics[0]["score"] > topics[-1]["score"] and "ক্রিকেট" not in topics[0]["title"], str(topics))
        check("news source-এর সূত্র কাটা", any(t["title"] == "ChatGPT নতুন ফ্রি ফিচার" for t in topics))
        out = ask("আজকের আইডিয়া দেখাও")
        check("assistant auto আইডিয়া বলে", out["action"] == "topic_list" and "trending" in out["reply"], out["reply"])
        # auto ভিডিও: fixed বিষয় নয়, trending থেকে
        out = ask("আজকের auto বিষয়ে ভিডিও বানাও")
        check("auto ভিডিও trending বিষয়ে + quality score",
              out["action"] == "video_created" and "Gemini" in out["data"]["topic"]
              and "quality" in out["reply"], out["reply"])
        first_topic = out["data"]["topic"]
        out2 = ask("আজকের auto বিষয়ে ভিডিও বানাও")
        check("দ্বিতীয় auto ভিডিওতে আগের বিষয় repeat নয়",
              out2["data"]["topic"] != first_topic, out2["reply"])
        # trigger auto: বিষয় খালি থাকলে trending থেকে আলাদা বিষয়
        tr = call("/api/triggers", {"time": "09:00", "topic": "", "count": 2})
        made = call(f"/api/triggers/{tr['id']}/run", {})["made_project_ids"]
        boot = call("/api/bootstrap")
        made_topics = [p["topic"] for p in boot["projects"] if p["id"] in made]
        check("trigger auto-pick: ২টা আলাদা বিষয়", len(set(made_topics)) == 2, str(made_topics))
        # draft project-এ voice unknown (আসল voice হয়নি) — pass দাবি নয়,
        # কিন্তু জানা stage-এ প্রায় পুরো নম্বর + hard gate ঠিক
        check("সব project-এ quality gate প্রয়োগ (সৎ)",
              all(p.get("quality", {}).get("hard_gates_ok")
                  and p["quality"]["stage_scores"]["voice"] is None
                  and not p["quality"]["passed"]
                  and p["quality"]["score"] >= 0.9 * p["quality"]["score_max_known"]
                  for p in boot["projects"]),
              str([p.get("quality") for p in boot["projects"]]))
        # --- rules visible + applied ---
        rules = call("/api/rules")["rules"]
        check("rules endpoint gate", len(rules) >= 9 and any("Final OK" in r for r in rules))
        out = ask("নিয়ম দেখাও")
        check("assistant নিয়ম বলে", out["action"] == "rules" and "HOOK" in out["reply"])
        html = urllib.request.urlopen(ROOT + "/", timeout=10).read().decode()
        js = urllib.request.urlopen(ROOT + "/static/app.js", timeout=10).read().decode()
        check("UI-তে rules section দৃশ্যমান", 'data-section="rules"' in html and "Strict Gates" in html)
        # --- voice UI ---
        check("বড় mic বোতাম সবার আগে", "mic-big" in html and "মুখে বলো — এখানে চাপ দাও" in html)
        check("spoken reply default ON + কথোপকথন mode",
              'id="speakToggle" checked' in html and 'id="convToggle" checked' in html)
        check("Chrome link + WebView সতর্কতা", "chromeLink" in html and "WebView" in html
              and "intent://" in js and "com.android.chrome" in js)
        check("bn-BD recognition + interim + Bangla error map",
              'rec.lang="bn-BD"' in js and "interimResults=true" in js
              and "not-allowed" in js and "Mic permission" in js and "service-not-allowed" in js)
        check("spoken reply bn-BD + fallback voice + আবার শোনা",
              'u.lang="bn-BD"' in js and "voicesReady[0]" in js and "maybeListenAgain" in js)
        check("mic permission pre-check getUserMedia", "getUserMedia" in js)
        st = call("/api/status")
        check("status-এ voice+rules তথ্য", st["voice"]["spoken_reply_default"] is True
              and len(st["rules"]) >= 9 and "clone" in st["voice"])
        print(f"\n{sum(results)}/{len(results)} pass")
        return 0 if all(results) else 1
    finally:
        srv.terminate()
if __name__ == "__main__":
    sys.exit(main())
