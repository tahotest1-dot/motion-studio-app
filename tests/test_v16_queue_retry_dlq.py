#!/usr/bin/env python3
"""v16 queue retry/DLQ: একটা item আটকালে বাকি queue চলবে;
transient ব্যর্থতায় সর্বোচ্চ ৩বার চেষ্টা (অপেক্ষা বাড়ে);
৩বারের পর/শক্ত ব্যর্থতায় (quota/login) DLQ + alert কারণসহ;
render একটা করে (parallel নয়)। কোনো আসল key/network লাগে না।"""
import os, sys, tempfile, threading, time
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
os.environ["MOTION_RETRY_DELAYS"] = "0,0,0"  # test-এ অপেক্ষা নয়
for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
          "DATABASE_URL", "MOTION_ALLOW_GUIDE_VOICE",
          "YT_REFRESH_TOKEN", "FB_PAGE_TOKEN"):
    os.environ.pop(k, None)

import queue_engine as qe
import server

# ---------- নিয়ম: classify + retry/DLQ ----------
check("quota = শক্ত ব্যর্থতা", qe.classify_error(RuntimeError("429 quota শেষ")) == "hard")
check("login = শক্ত ব্যর্থতা", qe.classify_error(RuntimeError("401 unauthorized login")) == "hard")
check("network timeout = transient",
      qe.classify_error(RuntimeError("network timeout")) == "transient")

item = {"id": "x1", "kind": "render", "topic": "পরীক্ষা", **qe.new_item_fields()}
qe.apply_failure(item, RuntimeError("timeout"), now_ts=1000)
check("১ম transient ব্যর্থতা: retry_wait, alert নয়",
      item["state"] == "retry_wait" and not item["alert"] and item["attempts"] == 1)
d1 = item["retry_delay_seconds"]
qe.apply_failure(item, RuntimeError("timeout"), now_ts=1000)
check("২য় ব্যর্থতা: আবার retry_wait", item["state"] == "retry_wait" and item["attempts"] == 2)
qe.apply_failure(item, RuntimeError("timeout"), now_ts=1000)
check("৩য় ব্যর্থতা: DLQ + alert কারণসহ",
      item["state"] == "dlq" and item["alert"] and bool(item["alert_reason"]),
      item["alert_reason"])
os.environ.pop("MOTION_RETRY_DELAYS")
delays = qe.retry_delays()
check("default অপেক্ষা বাড়ে (৬০→৩০০)", delays[0] == 60 and delays[1] == 300, str(delays))
os.environ["MOTION_RETRY_DELAYS"] = "0,0,0"

hard = {"id": "x2", "kind": "render", "topic": "quota", **qe.new_item_fields()}
qe.apply_failure(hard, RuntimeError("429 quota"), now_ts=1000)
check("শক্ত ব্যর্থতা: ১বারেই DLQ + alert, retry নয়",
      hard["state"] == "dlq" and hard["alert"] and hard["attempts"] == 1
      and "quota" in hard["alert_reason"])

# ---------- render queue: একটা ব্যর্থ, পরেরটা সফল; একটা করে চলে ----------
p_bad = server.create_project("খারাপ বিষয়", seconds=15)
p_good = server.create_project("ভালো বিষয়", seconds=15)
concurrency = {"now": 0, "max": 0}
clock = threading.Lock()
def fake_audio(proj):
    if proj["id"] == p_bad["id"]:
        raise server.VoiceGateError("429 quota শেষ — robotic নয়")
    return {"mixed_file": str(tmp / "a.wav"), "honest_note": "test",
            "voice_route": "fake", "voice_plan": {}}
import builtin_render
def fake_render(proj, audio_file, out_mp4):
    with clock:
        concurrency["now"] += 1
        concurrency["max"] = max(concurrency["max"], concurrency["now"])
    time.sleep(0.05)
    Path(out_mp4).write_bytes(b"fake-mp4")
    with clock:
        concurrency["now"] -= 1
server.build_project_audio = fake_audio
builtin_render.render_mp4 = fake_render
server.quality.check_mp4 = lambda f, proj: {"pass": True, "failures": []}

def add_job(proj):
    job = {"id": f"job-{proj['id'][:6]}", "kind": "render", "project_id": proj["id"],
           "topic": proj["topic"], "status": "render queue-তে আছে",
           "created": server.now_str(), **qe.new_item_fields()}
    with server.LOCK:
        server.STORE["queue"].insert(0, job); server.save_store(server.STORE)
    return job
job_bad, job_good = add_job(p_bad), add_job(p_good)
threads = [threading.Thread(target=server.run_render_job, args=(j["id"],))
           for j in (job_bad, job_good)]
for t in threads: t.start()
for t in threads: t.join(timeout=10)
check("quota ব্যর্থ job DLQ + alert", job_bad["state"] == "dlq" and job_bad["alert"]
      and "quota" in job_bad["alert_reason"], job_bad["status"])
check("পরের job আটকায়নি, সফল", job_good["state"] == "done" and not job_good["alert"],
      job_good["status"])
check("render একটা করে (parallel নয়)", concurrency["max"] == 1,
      f"max={concurrency['max']}")

# transient: ৩বার চেষ্টার পর DLQ (timer delay 0)
p_flaky = server.create_project("অস্থির বিষয়", seconds=15)
calls = {"n": 0}
def flaky_audio(proj):
    calls["n"] += 1
    raise RuntimeError("network timeout")
server.build_project_audio = flaky_audio
job_flaky = add_job(p_flaky)
server.run_render_job(job_flaky["id"])
for _ in range(100):
    if job_flaky["state"] == "dlq":
        break
    time.sleep(0.05)
check("transient: ঠিক ৩বার চেষ্টা, তারপর DLQ + alert",
      calls["n"] == 3 and job_flaky["state"] == "dlq" and job_flaky["alert"]
      and job_flaky["attempts"] == 3,
      f"calls={calls['n']} state={job_flaky['state']}")

# DLQ থেকে হাতে আবার queue
server.build_project_audio = lambda proj: {"mixed_file": str(tmp / "a.wav"),
    "honest_note": "test", "voice_route": "fake", "voice_plan": {}}
back = server.requeue_item("queue", job_flaky["id"])
for _ in range(100):
    if job_flaky["state"] == "done":
        break
    time.sleep(0.05)
check("DLQ item আবার queue-তে দিয়ে সফল",
      back is not None and job_flaky["state"] == "done" and not job_flaky["alert"])

# ---------- publish queue: একটা ব্যর্থ হলে পরের due item চলবে ----------
server.STORE["publish_queue"] = []
def pub_item(pid, topic):
    return {"id": pid, "project_id": pid, "topic": topic, "platform": "both",
            "publish_at": "2020-01-01 00:00", "status": "approved_ready",
            "approved_at": server.now_str(), "note": "", **qe.new_item_fields()}
pub_bad, pub_good = pub_item("pub1", "publish খারাপ"), pub_item("pub2", "publish ভালো")
server.STORE["publish_queue"] = [pub_bad, pub_good]
real_attempt = server._publish_attempt
def attempt(q, conn):
    if q["id"] == "pub1":
        raise RuntimeError("403 login permission নেই")
    q["status"] = "ready_to_publish"; qe.apply_success(q); q["note"] = "ok"
server._publish_attempt = attempt
acted = server.publish_due_check()
check("publish শক্ত ব্যর্থতা: DLQ + alert",
      pub_bad["state"] == "dlq" and pub_bad["status"] == "dlq" and pub_bad["alert"]
      and "login" in pub_bad["alert_reason"], pub_bad["note"])
check("publish পরের item একই check-এ চলেছে",
      pub_good["status"] == "ready_to_publish" and len(acted) == 2)
server._publish_attempt = real_attempt

# ---------- summary: status-এ alert স্পষ্ট ----------
summ = server.queue_summary()
check("queue_summary-তে alert তালিকা কারণসহ",
      summ["alert_count"] >= 2
      and all(a["reason"] for a in summ["alerts"])
      and summ["counts"].get("dlq", 0) >= 2, str(summ["counts"]))

print(f"\n{sum(1 for _, ok in results if ok)}/{len(results)} pass")
sys.exit(0 if all(ok for _, ok in results) else 1)
