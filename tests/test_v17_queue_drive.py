#!/usr/bin/env python3
"""v17: queue idempotency (duplicate generation/post নয়, partial clean),
schedule catch-up (missed slot একবারই, serial, Asia/Dhaka, fake time),
Drive sync (credential না থাকলে honest waiting, fake transport-এ
upload success/fail/retry)। আসল key/network লাগে না, server import নয়।"""
import json, os, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
results = []
def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))

os.environ["MOTION_RETRY_DELAYS"] = "0,0,0"
tmp = Path(tempfile.mkdtemp())
import queue_engine as qe
import drive_sync as ds

# ================= Idempotency =================
proj = {"id": "p1", "topic": "AI টুল", "script": "স্ক্রিপ্ট এক",
        "scenes": [{"voice_line": "লাইন এক", "seconds": 5}],
        "size": "9:16", "style": "neon", "duration_seconds": 15}
def render_job(jid, project=proj):
    return {"id": jid, "kind": "render", "project_id": project["id"],
            "topic": project["topic"], "status": "queue-তে আছে",
            "created": "2026-12-19 09:00", **qe.new_item_fields()}

queue, generations = [], {"n": 0}
action, job1 = qe.enqueue_idempotent(queue, render_job("j1"), project=proj)
check("প্রথম job enqueue", action == "enqueued" and len(queue) == 1
      and job1["idempotency_key"].startswith("render:p1:"))
action2, dup = qe.enqueue_idempotent(queue, render_job("j2"), project=proj)
check("চলমান/queued থাকতে duplicate enqueue নয়",
      action2 == "already_active" and dup["id"] == "j1" and len(queue) == 1)

# generation একবারই: সফল ফল জমা, duplicate এলে সেটাই ফেরত
generations["n"] += 1
qe.apply_success(job1, result={"mp4": "/data/renders/p1.mp4", "bytes": 12345})
action3, prev = qe.enqueue_idempotent(queue, render_job("j3"), project=proj)
check("done-এর পর একই key: আগের ফল ফেরত, নতুন generation নয়",
      action3 == "return_previous" and len(queue) == 1
      and qe.previous_result(prev)["mp4"] == "/data/renders/p1.mp4"
      and generations["n"] == 1)
check("check_idempotency সরাসরি: return_previous + result",
      qe.check_idempotency(queue, job1["idempotency_key"])["result"]["bytes"] == 12345)

proj2 = {**proj, "script": "স্ক্রিপ্ট বদলেছে"}
action4, job_new = qe.enqueue_idempotent(queue, render_job("j4", proj2), project=proj2)
check("script বদলালে নতুন key, নতুন কাজ চলবে",
      action4 == "enqueued" and job_new["idempotency_key"] != job1["idempotency_key"])

# DLQ হলে আবার চেষ্টা চলবে; requeue-তে পুরনো ফল থাকে না
qe.apply_failure(job_new, RuntimeError("429 quota"), now_ts=1000)
check("quota ব্যর্থতা DLQ (পুরনো আচরণ অটুট)", job_new["state"] == "dlq" and job_new["alert"])
action5, _ = qe.enqueue_idempotent(queue, render_job("j5", proj2), project=proj2)
check("DLQ-এর পর একই key আবার enqueue চলবে", action5 == "enqueued")
qe.requeue(job1)
check("requeue: key থাকে, পুরনো result মুছে যায়",
      job1["idempotency_key"] and "result" not in job1 and job1["state"] == "queued")

# publish: platform আলাদা হলে key আলাদা, একই হলে একই
pub = {"id": "pub1", "project_id": "p1", "topic": "AI টুল", "platform": "youtube",
       "publish_at": "2026-12-19 19:30", "status": "approved_ready",
       **qe.new_item_fields()}
pubq = []
a, p1 = qe.enqueue_idempotent(pubq, dict(pub))
b, _ = qe.enqueue_idempotent(pubq, {**pub, "id": "pub2"})
c, _ = qe.enqueue_idempotent(pubq, {**pub, "id": "pub3", "platform": "facebook"})
check("publish duplicate আটকায়, অন্য platform আলাদা",
      (a, b, c) == ("enqueued", "already_active", "enqueued") and len(pubq) == 2)

# ---------- Partial clean / atomic finalize ----------
out = tmp / "p1.mp4"
out.write_bytes(b"x" * 10)                       # আধা তৈরি output
Path(str(out) + ".part").write_bytes(b"y" * 5)   # আধা সঙ্গী
(tmp / "p1.tmp").write_bytes(b"z")
check("আধা file ধরা পড়ে", qe.is_probably_partial(out))
cleaned = qe.clean_before_rerun(out)
check("rerun-এর আগে partial clean",
      not out.exists() and not Path(str(out) + ".part").exists()
      and not (tmp / "p1.tmp").exists() and len(cleaned["removed"]) == 3,
      str(cleaned))
keep = tmp / "keep.mp4"; keep.write_bytes(b"k" * 5000)
folder = tmp / "adir"; folder.mkdir()
res = qe.clean_partial_outputs([keep, folder], keep=[keep])
check("keep file থাকে, directory মোছে না",
      keep.exists() and folder.exists() and res["removed"] == [])
part = qe.part_path_for(out); part.write_bytes(b"real-mp4-bytes")
qe.finalize_output(part, out)
check("atomic finalize: .part থেকে আসল নাম", out.read_bytes() == b"real-mp4-bytes"
      and not part.exists() and not qe.is_probably_partial(out, min_bytes=5))
try:
    qe.finalize_output(tmp / "nope.part", tmp / "nope.mp4"); raised = False
except FileNotFoundError:
    raised = True
check("খালি/নেই .part finalize হয় না", raised)

# ================= Catch-up (fake time, Asia/Dhaka) =================
NOW = "2026-12-19 10:04"  # ঢাকা সময়
trig = {"id": "t1", "time": "09:00", "topic": "AI খবর", "count": 1,
        "enabled": True, "last_fired_slot": "2026-12-17 09:00",
        "last_run_at": "2026-12-17 09:00"}
plan = qe.plan_catchup([trig], now=NOW)
check("ঘুমের মধ্যে missed ২ slot (১৮+১৯ তারিখ)",
      [j["slot"] for j in plan["jobs"]] == ["2026-12-18 09:00", "2026-12-19 09:00"],
      str([j["slot"] for j in plan["jobs"]]))
check("serial order পুরনো আগে, job shape queue item-এর মতো",
      [j["serial_order"] for j in plan["jobs"]] == [1, 2]
      and all(j["kind"] == "trigger-catchup" and j["state"] == "queued"
              and j["slot_key"].startswith("trigger:t1@") for j in plan["jobs"]))
q2 = []
added = qe.apply_catchup_plan([trig], q2, plan, now=NOW)
added2 = qe.apply_catchup_plan([trig], q2, plan, now=NOW)
check("একই plan দুবার apply: duplicate নয়",
      len(added) == 2 and added2 == [] and len(q2) == 2)
check("trigger-এ last_fired_slot মার্ক হয়েছে",
      trig["last_fired_slot"] == "2026-12-19 09:00")
plan_again = qe.plan_catchup([trig], now=NOW, existing_items=q2)
check("restart-এর পর আবার plan: একই slot আর আসে না", plan_again["jobs"] == [])

# queue-তে আগেই slot থাকলে (মার্ক হারালেও) duplicate নয়
trig_b = {"id": "t1", "time": "09:00", "enabled": True,
          "last_fired_slot": "2026-12-17 09:00"}
plan_b = qe.plan_catchup([trig_b], now=NOW, existing_items=q2)
check("queue-তে থাকা slot skipped, কারণসহ",
      plan_b["jobs"] == [] and len(plan_b["skipped"]) == 2
      and all(s["reason"] for s in plan_b["skipped"]))

# রেকর্ড নেই এমন trigger: burst নয়, শুধু recent slot
fresh = {"id": "t2", "time": "09:00", "enabled": True}
check("নতুন trigger: শুধু সবচেয়ে recent missed slot",
      [qe.fmt_dt(s) for s in qe.missed_slots(fresh, now=NOW)] == ["2026-12-19 09:00"])
check("বন্ধ/ভুল time trigger catch-up নয়",
      qe.missed_slots({"id": "x", "time": "09:00", "enabled": False}, now=NOW) == []
      and qe.missed_slots({"id": "x", "time": "ভুল", "enabled": True}, now=NOW) == [])
check("আজকের slot এখনো আসেনি: missed নয়",
      qe.missed_slots({"id": "x", "time": "21:00", "enabled": True,
                       "last_fired_slot": "2026-12-18 21:00"}, now=NOW) == [])

# cap + একাধিক trigger serial সাজানো
old = {"id": "t3", "time": "08:00", "enabled": True,
       "last_fired_slot": "2026-12-10 08:00"}
plan_cap = qe.plan_catchup([old], now=NOW, lookback_hours=24 * 30,
                           max_per_trigger=2)
check("cap: সর্বোচ্চ ২টা, বাকি skipped কারণসহ",
      len(plan_cap["jobs"]) == 2 and len(plan_cap["skipped"]) >= 5)
two = [{"id": "ta", "time": "21:00", "enabled": True,
        "last_fired_slot": "2026-12-17 21:00"},
       {"id": "tb", "time": "09:00", "enabled": True,
        "last_fired_slot": "2026-12-17 09:00"}]
plan_two = qe.plan_catchup(two, now=NOW)
check("একাধিক trigger: slot সময় অনুযায়ী serial",
      [j["slot"] for j in plan_two["jobs"]] ==
      ["2026-12-18 09:00", "2026-12-18 21:00", "2026-12-19 09:00"])

# serial runner helper: একটা চললে পরেরটা নয়
q3 = []
qe.apply_catchup_plan(two, q3, plan_two, now=NOW)
first = qe.next_serial_job(q3, now=NOW)
first["state"] = "running"
check("serial: চলমান থাকলে পরেরটা দেওয়া হয় না",
      first["serial_order"] == 1 and qe.next_serial_job(q3, now=NOW) is None)
qe.apply_success(first, result={"projects": ["px"]})
check("serial: শেষ হলে পরেরটা",
      qe.next_serial_job(q3, now=NOW)["serial_order"] == 2)

# wake helper + timezone
check("UTC সময় ঢাকায় রূপান্তর",
      qe.fmt_dt(qe.coerce_now(datetime(2026, 12, 19, 4, 4, tzinfo=timezone.utc)))
      == "2026-12-19 10:04")
trig_w = {"id": "tw", "time": "09:00", "enabled": True,
          "last_fired_slot": "2026-12-18 09:00"}
q4 = []
wake = qe.handle_wake([trig_w], q4, now=NOW)
check("wake: missed slot queue-তে, status-এ হিসাব",
      wake["ok"] and len(wake["catchup_enqueued"]) == 1 and len(q4) == 1
      and wake["next_trigger_at"] == "2026-12-20 09:00"
      and wake["timezone"] == "Asia/Dhaka")
wake2 = qe.handle_wake([trig_w], q4, now=NOW)
check("দ্বিতীয় wake ping: duplicate catch-up নয়",
      wake2["catchup_enqueued"] == [] and len(q4) == 1)
check("wake token: env না থাকলে খোলা, থাকলে মিলতে হবে",
      qe.wake_authorized(None, env={})
      and qe.wake_authorized("abc", env={"MOTION_WAKE_TOKEN": "abc"})
      and not qe.wake_authorized("ভুল", env={"MOTION_WAKE_TOKEN": "abc"}))

# ================= Drive sync =================
video = tmp / "video1.mp4"; video.write_bytes(b"fake-mp4-content" * 100)
NO_ENV = {}
item = ds.new_sync_item("p1", video, topic="AI টুল", env=NO_ENV, now=NOW)
check("credential নেই: waiting_credential, fake success নয়",
      item["state"] == "waiting_credential" and item["drive_file_id"] is None
      and "upload হয়নি" in item["status"])
ds.upload_file(item, transport=lambda req: (_ for _ in ()).throw(
    AssertionError("network ডাকা উচিত নয়")), env=NO_ENV, now_ts=1000)
check("waiting অবস্থায় upload চেষ্টাই হয় না, attempt বাড়ে না",
      item["state"] == "waiting_credential" and item["attempts"] == 0)
summ = ds.sync_summary([item], env=NO_ENV)
check("summary সৎ: configured নয়, note-এ কারণ",
      not summ["configured"] and summ["counts"] == {"waiting_credential": 1}
      and "credential" in summ["note"])

# fake transport: resumable init → PUT
calls = []
def fake_ok(req):
    calls.append(req)
    if req["method"] == "POST":
        return {"status": 200, "headers": {"Location": "https://upload.example/session1"},
                "json": None, "text": ""}
    return {"status": 200, "headers": {},
            "json": {"id": "drive-file-123", "name": "video1.mp4",
                     "webViewLink": "https://drive.google.com/file/d/drive-file-123/view"},
            "text": ""}
ENV = {"DRIVE_SYNC_ACCESS_TOKEN": "secret-token-xyz",
       "DRIVE_SYNC_FOLDER_ID": "folder-9"}
item2 = ds.new_sync_item("p1", video, topic="AI টুল", env=ENV, now=NOW)
check("credential আছে: pending", item2["state"] == "pending")
dq = []
a, _ = ds.enqueue_sync(dq, item2)
b, dup_item = ds.enqueue_sync(dq, ds.new_sync_item("p1", video, env=ENV, now=NOW))
check("একই video দুবার enqueue: duplicate নয়",
      (a, b) == ("enqueued", "already_active") and len(dq) == 1)
done_item = ds.run_next_sync(dq, transport=fake_ok, env=ENV, now_ts=2000)
check("fake upload success: done + file id/link",
      done_item["state"] == "done" and done_item["drive_file_id"] == "drive-file-123"
      and done_item["drive_link"].endswith("/view") and done_item["uploaded_at"])
check("resumable পথ: init-এ folder+auth, PUT-এ file",
      calls[0]["json_body"]["parents"] == ["folder-9"]
      and calls[0]["headers"]["Authorization"] == "Bearer secret-token-xyz"
      and calls[1]["method"] == "PUT" and calls[1]["file_path"] == str(video))
check("secret item-এ কোথাও নেই",
      "secret-token-xyz" not in json.dumps(done_item, ensure_ascii=False))
c, prev = ds.enqueue_sync(dq, ds.new_sync_item("p1", video, env=ENV, now=NOW))
check("upload হয়ে গেলে আবার enqueue: আগের ফল, duplicate upload নয়",
      c == "return_previous" and prev["drive_file_id"] == "drive-file-123"
      and len(dq) == 1)
ds.upload_file(done_item, transport=fake_ok, env=ENV, now_ts=3000)
check("done item আবার upload ডাকলেও network নয়", len(calls) == 2)

# fake fail: transient retry → সীমা শেষে failed+কারণ; hard সঙ্গে সঙ্গে failed
def fake_500(req):
    return {"status": 500, "headers": {}, "json": None, "text": "server error"}
video2 = tmp / "video2.mp4"; video2.write_bytes(b"v2" * 500)
fail_item = ds.new_sync_item("p2", video2, env=ENV, now=NOW)
ds.upload_file(fail_item, transport=fake_500, env=ENV, now_ts=1000)
check("transient fail: pending-এ ফেরত, retry সময়সহ",
      fail_item["state"] == "pending" and fail_item["attempts"] == 1
      and fail_item["next_retry_at"] is not None and not fail_item["alert"])
ds.upload_file(fail_item, transport=fake_500, env=ENV, now_ts=1000)
ds.upload_file(fail_item, transport=fake_500, env=ENV, now_ts=1000)
check("৩বার fail: failed + alert + কারণ",
      fail_item["state"] == "failed" and fail_item["alert"]
      and "500" in fail_item["alert_reason"] and fail_item["attempts"] == 3)
a, reset = ds.enqueue_sync([fail_item], ds.new_sync_item("p2", video2, env=ENV, now=NOW))
check("failed item আবার enqueue: একই item reset",
      a == "enqueued" and reset is fail_item and reset["state"] == "pending"
      and reset["attempts"] == 0)

def fake_403(req):
    return {"status": 403, "headers": {}, "json": None, "text": "permission denied"}
hard_item = ds.new_sync_item("p3", video2, env=ENV, now=NOW)
ds.upload_file(hard_item, transport=fake_403, env=ENV, now_ts=1000)
check("hard fail (403): ১বারেই failed+alert, retry নয়",
      hard_item["state"] == "failed" and hard_item["alert"]
      and hard_item["attempts"] == 1)

# error-এ secret এলেও scrub
def fake_leak(req):
    raise RuntimeError("network fail token=secret-token-xyz")
leak_item = ds.new_sync_item("p4", video2, env=ENV, now=NOW)
ds.upload_file(leak_item, transport=fake_leak, env=ENV, now_ts=1000)
check("error-এ secret scrub হয়",
      "secret-token-xyz" not in leak_item["last_error"]
      and "***" in leak_item["last_error"])

# refresh-token mode: আগে token, তারপর upload
refresh_calls = []
def fake_refresh(req):
    refresh_calls.append(req["url"])
    if "oauth2" in req["url"]:
        assert req["form_body"]["grant_type"] == "refresh_token"
        return {"status": 200, "headers": {},
                "json": {"access_token": "fresh-token"}, "text": ""}
    return fake_ok(req)
ENV_R = {"DRIVE_SYNC_CLIENT_ID": "cid", "DRIVE_SYNC_CLIENT_SECRET": "csecret",
         "DRIVE_SYNC_REFRESH_TOKEN": "rtoken"}
check("refresh env: configured, mode ঠিক, secret ফেরত নয়",
      ds.drive_config(ENV_R)["mode"] == "refresh_token"
      and "csecret" not in json.dumps(ds.drive_config(ENV_R)))
r_item = ds.new_sync_item("p5", video2, env=ENV_R, now=NOW)
ds.upload_file(r_item, transport=fake_refresh, env=ENV_R, now_ts=1000)
check("refresh mode upload success", r_item["state"] == "done"
      and refresh_calls[0].startswith("https://oauth2.googleapis.com"))

# waiting → credential এলে pending → run_next_sync serial
wait_q = [ds.new_sync_item("p6", video2, env=NO_ENV, now=NOW)]
check("credential ছাড়া run_next_sync কিছু চালায় না",
      ds.run_next_sync(wait_q, transport=fake_ok, env=NO_ENV, now_ts=1000) is None
      and wait_q[0]["state"] == "waiting_credential")
ran = ds.run_next_sync(wait_q, transport=fake_ok, env=ENV, now_ts=1000)
check("credential এলে waiting নিজে pending হয়ে upload হয়",
      ran is not None and ran["state"] == "done")
busy_q = [ds.new_sync_item("p7", video2, env=ENV, now=NOW),
          ds.new_sync_item("p8", video, env=ENV, now=NOW)]
busy_q[0]["state"] = "uploading"
check("একটা uploading থাকলে আরেকটা নয় (serial)",
      ds.run_next_sync(busy_q, transport=fake_ok, env=ENV, now_ts=1000) is None)
missing = ds.new_sync_item("p9", tmp / "nai.mp4", env=ENV, now=NOW)
ds.upload_file(missing, transport=fake_ok, env=ENV, now_ts=1000)
check("file না থাকলে failed+কারণ, fake success নয়",
      missing["state"] == "failed" and "file নেই" in missing["alert_reason"])

print(f"\n{sum(1 for _, ok in results if ok)}/{len(results)} pass")
sys.exit(0 if all(ok for _, ok in results) else 1)
