#!/usr/bin/env python3
"""Assistant test: ভুল transcription, এক নির্দেশে পুরো কাজ, destructive confirm, publish gate।"""
import json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
BASE = Path(__file__).resolve().parent.parent
PORT, ROOT = "8873", "http://127.0.0.1:8873"
results = []
def check(name, cond, detail=""):
    results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
def call(path, body=None, method=None):
    req = urllib.request.Request(ROOT + path,
        method=method or ("POST" if body is not None else "GET"),
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())
def ask(text, confirmed=False):
    return call("/api/assistant", {"text": text, "confirmed": confirmed})

def main():
    tmp = tempfile.mkdtemp()
    env = {**os.environ, "PORT": PORT, "MOTION_DATA": f"{tmp}/store.json",
           "MOTION_VOICE_DIR": f"{tmp}/voice",
           "MOTION_ALLOW_GUIDE_VOICE": "1"}  # test-only guide voice, render proof-এর জন্য
    for k in list(env):
        if k.endswith("_API_KEY") or k.startswith("CLOUDFLARE"): env.pop(k)
    srv = subprocess.Popen([sys.executable, str(BASE / "server.py")], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try: call("/api/status"); break
            except Exception: time.sleep(0.2)
        st = call("/api/status")
        check("status-এ assistant চালু", st.get("assistant") is True)
        # ভুল transcription: টিকার -> trigger, এক নির্দেশে ৪ time
        out = ask("সকাল ৯টা দুপুর ১টা বিকেল ৫টা রাত ৯টায় টিকার সেট করো")
        check("টিকার বুঝে ৪ trigger একবারে", out["action"] == "trigger_added"
              and out["data"]["added"] == ["09:00", "13:00", "17:00", "21:00"], out["reply"])
        check("বারবার confirmation চায়নি", not out["needs_confirmation"])
        out = ask("সকাল নয়টায় আবার trigger সেট করো")
        check("আগে থাকলে duplicate নয়", out["data"]["existed"] == ["09:00"] and not out["data"]["added"])
        out = ask("schedule দেখাও")
        check("schedule list", out["action"] == "trigger_list" and len(out["data"]["triggers"]) == 4, out["reply"])
        # emotion বদল
        out = ask("ইমোসন হাসিখুশি করো")
        check("ভুল ইমোসন বুঝে emotion সেট", out["action"] == "defaults_set"
              and out["data"]["defaults"]["emotion"] == "হাসিখুশি CTA", out["reply"])
        # ভিডিও বিষয়সহ, ভুল শব্দসহ
        out = ask("ফ্রি AI টুল নিয়ে কার্টোন বিডিও বানাউ")
        check("কার্টুন ভিডিও তৈরি + queue proof", out["action"] == "video_created"
              and out["data"]["scenes"] > 0, out["reply"])
        st = call("/api/status")
        check("project+queue বেড়েছে", st["projects"] == 1 and st["queue"] >= 1, str(st))
        # বিষয় ছাড়া ভিডিও = সত্যি ambiguous, ছোট প্রশ্ন, ভুল কাজ নয়
        out = ask("ভিডিও বানাও")
        check("বিষয় না থাকলে clarification, কাজ নয়", out["needs_clarification"]
              and call("/api/status")["projects"] == 1, out["reply"])
        # destructive: আগে confirm, confirm ছাড়া মুছবে না
        out = ask("রাত ৯টার trigger মুচো")
        check("মুছার আগে Bangla confirm", out["needs_confirmation"]
              and len(call("/api/status")["assistant_defaults"]) > 0
              and ask("schedule দেখাও")["data"]["triggers"][-1]["time"] == "21:00", out["reply"])
        out = ask("রাত ৯টার trigger মুচো", confirmed=True)
        check("confirm-এর পর মুছেছে + proof", out["action"] == "trigger_deleted"
              and all(x["time"] != "21:00" for x in ask("schedule দেখাও")["data"]["triggers"]), out["reply"])
        # publish gate
        out = ask("ভিডিওটা publish করো")
        check("publish সহজে বোঝায়, ভুয়া publish নয়", out["action"] == "publish_explain" and "যুক্ত নয়" in out["reply"])
        # approve gate: render ছাড়া approve আটকাবে, queue খালি থাকবে
        out = ask("সব approve করে রাত ৯টায় publish সেট করো")
        check("approve gate render ছাড়া আটকায়",
              out["action"] == "approve_not_ready" and out["data"]["approved"] == 0
              and out["data"]["skipped"]
              and call("/api/publish-queue")["publish_queue"] == [], out["reply"])
        # আসল render (ছোট করে) + quality pass-এর পরই batch approve হবে
        proj = call("/api/bootstrap")["projects"][0]
        proj["scenes"] = proj["scenes"][:2]
        for sc in proj["scenes"]: sc["seconds"] = 2.5
        call(f"/api/projects/{proj['id']}", proj, method="PUT")
        call(f"/api/projects/{proj['id']}/queue-render", {"run": True})
        rendered = None
        for _ in range(60):
            time.sleep(2)
            rendered = call("/api/bootstrap")["projects"][0]
            if (rendered.get("render") or {}).get("quality", {}).get("pass"):
                break
        check("render+quality pass হয়েছে",
              bool((rendered.get("render") or {}).get("quality", {}).get("pass")),
              str((rendered.get("render") or {}).get("quality")))
        out = ask("সব approve করে রাত ৯টায় publish সেট করো")
        check("একবার batch approve serial queue", out["action"] == "publish_approved" and out["data"]["approved"] >= 1, out["reply"])
        # অজানা কথা = ভুল কাজ নয়, ছোট প্রশ্ন
        out = ask("আজ আবহাওয়া কেমন")
        check("অজানা কথায় clarification", out["needs_clarification"], out["reply"])
        # UI proof
        html = urllib.request.urlopen(ROOT + "/", timeout=10).read().decode()
        js = urllib.request.urlopen(ROOT + "/static/app.js", timeout=10).read().decode()
        check("UI-তে assistant সবার উপরে + mic", 'data-section="assistant"' in html
              and html.index("assistant") < html.index('data-section="new"') and "micBtn" in html)
        check("voice bn-BD recognition+synthesis+fallback",
              "SpeechRecognition" in js and 'rec.lang="bn-BD"' in js
              and "speechSynthesis" in js and "লিখেও বলা যাবে" in js)
        print(f"\n{sum(results)}/{len(results)} pass")
        return 0 if all(results) else 1
    finally:
        srv.terminate()
if __name__ == "__main__":
    sys.exit(main())
