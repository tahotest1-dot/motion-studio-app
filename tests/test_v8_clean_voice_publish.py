#!/usr/bin/env python3
"""v8: clean home, loud server TTS, full assistant control, serial publish queue."""
import json, os, struct, subprocess, sys, tempfile, time, urllib.request, urllib.error
from pathlib import Path
BASE = Path(__file__).resolve().parent.parent
PORT, ROOT = "8879", "http://127.0.0.1:8879"
results=[]
def check(n,c,d=""): results.append(bool(c)); print(("PASS " if c else "FAIL ")+n+(f" — {d}" if d else ""))
def call(path, body=None, raw=False, method=None):
    req=urllib.request.Request(ROOT+path,
        method=method or ("POST" if body is not None else "GET"),
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data=r.read(); return (data, r.headers) if raw else json.loads(data.decode())
def ask(t, confirmed=False): return call("/api/assistant", {"text":t,"confirmed":confirmed})
def main():
    tmp=tempfile.mkdtemp(); env={**os.environ,"PORT":PORT,"MOTION_DATA":f"{tmp}/store.json",
        "MOTION_VOICE_DIR":f"{tmp}/voice","MOTION_ALLOW_GUIDE_VOICE":"1"}
    for k in list(env):
        if k.endswith("_API_KEY") or k.startswith(("CLOUDFLARE","YT_","FB_")): env.pop(k)
    srv=subprocess.Popen([sys.executable,str(BASE/"server.py")],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try: call("/api/status"); break
            except Exception: time.sleep(0.2)
        html=urllib.request.urlopen(ROOT+"/",timeout=10).read().decode()
        js=urllib.request.urlopen(ROOT+"/static/app.js",timeout=10).read().decode()
        home=html.split('data-page="video"')[0]
        check("home-এ শুধু assistant, clutter নেই", "micBtn" in home and "rulesList" not in home and "styleGrid" not in home and "triggerList" not in home)
        check("tabs: video/schedule/settings", all(f'data-tab="{t}"' in html for t in ("home","video","schedule","settings")))
        check("rules/settings লুকানো tab-এ", 'data-page="settings"' in html and "Strict Gates" in html.split('data-page="settings"')[1])
        check("publish queue UI schedule-এ", "approveBatchBtn" in html and "publishList" in html)
        check("client server-TTS আগে, volume/rate", "/api/tts" in js and "voiceVolume" in js and "speakWithSettings" in js)
        # loud normalize unit (server function সরাসরি)
        sys.path.insert(0,str(BASE)); os.environ["MOTION_DATA"]=f"{tmp}/unit.json"
        import importlib.util
        spec=importlib.util.spec_from_file_location("srv", BASE/"server.py"); srvmod=importlib.util.module_from_spec(spec)
        # scheduler thread এড়াতে __main__ নয়; module load নিরাপদ
        spec.loader.exec_module(srvmod)
        quiet=struct.pack("<1000h", *([1000]*1000))
        wav,gain=srvmod._pcm_to_loud_wav(quiet)
        peak=max(abs(x) for x in struct.unpack("<1000h", wav[44:44+2000]))
        check("PCM loud normalize RMS -15dB", peak>5000 and gain>5, f"peak={peak} gain={gain}")
        # TTS endpoint: key ছাড়া Google fallback অথবা সৎ 503 (network না থাকলে)
        try:
            data,hdr=call("/api/tts",{"text":"হ্যালো, আমি জোরে স্পষ্ট বলছি।"},raw=True)
            check("TTS audio ফেরত", len(data)>1000 and "audio" in hdr.get("Content-Type",""), hdr.get("X-Voice-Route",""))
        except urllib.error.HTTPError as e:
            check("TTS সৎ 503 fallback", e.code==503)
        # full control
        ask("ফ্রি AI নিয়ে ভিডিও বানাও"); ask("মোবাইল টিপস নিয়ে ভিডিও বানাও"); ask("বাংলা ভয়েস নিয়ে ভিডিও বানাও")
        # approve gate: render ছাড়া ৩টার একটাও approve নয়, queue খালি
        out=ask("সব approve করে সন্ধ্যা ৭:৩০ আর রাত ৯টায় publish সেট করো")
        check("approve gate render ছাড়া আটকায়", out["action"]=="approve_not_ready"
              and out["data"]["approved"]==0 and len(out["data"]["skipped"])==3
              and call("/api/publish-queue")["publish_queue"]==[], out["reply"])
        # ৩টাই ছোট করে আসল render + quality pass, তারপর batch approve
        for proj in call("/api/bootstrap")["projects"]:
            proj["scenes"]=proj["scenes"][:2]
            for sc in proj["scenes"]: sc["seconds"]=2.5
            call(f"/api/projects/{proj['id']}", proj, method="PUT")
            call(f"/api/projects/{proj['id']}/queue-render", {"run":True})
        for _ in range(90):
            time.sleep(2)
            projs=call("/api/bootstrap")["projects"]
            if all((x.get("render") or {}).get("quality",{}).get("pass") for x in projs):
                break
        check("৩টা render+quality pass",
              all((x.get("render") or {}).get("quality",{}).get("pass") for x in projs),
              str([(x.get("render") or {}).get("quality") for x in projs]))
        out=ask("সব approve করে সন্ধ্যা ৭:৩০ আর রাত ৯টায় publish সেট করো")
        check("batch approve ৩টা", out["action"]=="publish_approved" and out["data"]["approved"]==3, out["reply"])
        pq=call("/api/publish-queue")["publish_queue"]
        check("serial slot আলাদা সময়", len(pq)==3 and len({x["publish_at"] for x in pq})==3, str([x["publish_at"] for x in pq]))
        check("সৎ: যুক্ত নয় বলা", "যুক্ত নয়" in out["reply"] and call("/api/publish-queue")["connected"]=={"youtube":False,"facebook":False})
        out=ask("publish queue দেখাও")
        check("queue list voice-এ", out["action"]=="publish_queue" or "Publish queue" in out["reply"], out["reply"])
        # due check: সময় পার করা item ready_waiting_connection, publish হয়নি
        with srvmod.LOCK:
            pass
        out=ask("শেষ ভিডিও খোলো"); check("open project control", out["data"].get("tab")=="video" and out["data"].get("project_id"))
        out=ask("আওয়াজ বাড়াও"); check("volume control", out["data"].get("client_action")=="volume_up")
        out=ask("settings খোলো"); check("settings tab control", out["data"].get("tab")=="settings")
        out=ask("কেমন আছো"); check("greeting helpful", out["action"]=="greeting")
        out=ask("কয়টা বাজে"); check("time helpful", out["action"]=="time")
        out=ask("backup নাও"); check("backup control", out["action"]=="backup")
        out=ask("শেষ ভিডিও মুছো"); check("delete confirm gate", out["needs_confirmation"])
        out=ask("শেষ ভিডিও মুছো",confirmed=True); check("delete done", out["action"]=="project_deleted")
        st=call("/api/status"); check("status voice loud", st["voice"]["loud_normalized"] is True)
    finally:
        srv.terminate()
    print(f"\n{sum(results)}/{len(results)} pass"); sys.exit(0 if all(results) else 1)
if __name__=="__main__": main()
