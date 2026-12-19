#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v16 queue retry/DLQ: একটা item আটকালে পুরো queue থামবে না।

নিয়ম (তাহসানের সঙ্গে ঠিক করা):
- transient ব্যর্থতা (network/timeout/সাময়িক): সর্বোচ্চ ৩বার চেষ্টা,
  প্রতিবার অপেক্ষা বাড়বে (default ৬০s → ৩০০s; MOTION_RETRY_DELAYS env-এ বদলানো যায়)।
- ৩বারের পরও ব্যর্থ, অথবা শক্ত ব্যর্থতা (quota/login/key/permission):
  item DLQ-তে সরবে, alert=True + স্পষ্ট কারণ — চুপচাপ নয়, পরের item চলবে।
- Free server: একটা করে process (server.py-তে RENDER_LOCK), parallel worker নয়।
  অপেক্ষার সময় lock ধরে রাখা হয় না, তাই retry-অপেক্ষা বাকি queue আটকায় না।
"""
import hashlib, hmac, json, os, time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Dhaka")  # সব schedule হিসাব এই timezone-এ (server.py-র TZ-এর সঙ্গে মিলিয়ে)

MAX_ATTEMPTS = 3
DEFAULT_DELAYS = (60, 300, 900)  # সেকেন্ড; ৩য় চেষ্টা ব্যর্থ হলে DLQ, তাই প্রথম দুটোই লাগে

_HARD_PATTERNS = (
    "429", "quota", "401", "403", "unauthorized", "forbidden",
    "api key", "api_key", "invalid key", "login", "permission",
    "সীমা শেষ", "quota শেষ",
)

def retry_delays():
    raw = os.environ.get("MOTION_RETRY_DELAYS", "").strip()
    if raw:
        try:
            vals = tuple(max(0, int(x)) for x in raw.split(",") if x.strip() != "")
            if vals:
                return vals
        except ValueError:
            pass
    return DEFAULT_DELAYS

def classify_error(error):
    """'hard' (quota/login — retry করে লাভ নেই, সঙ্গে সঙ্গে alert) নাকি 'transient'।"""
    text = f"{type(error).__name__}: {error}".lower() if isinstance(error, BaseException) \
        else str(error).lower()
    return "hard" if any(p in text for p in _HARD_PATTERNS) else "transient"

def new_item_fields():
    return {"state": "queued", "attempts": 0, "alert": False,
            "alert_reason": "", "last_error": "", "next_retry_at": None,
            "idempotency_key": None, "content_hash": None}

def apply_failure(item, error, now_ts=None):
    """ব্যর্থ item-এ retry/DLQ নিয়ম বসাও (item-ই বদলে যায়, ফেরতও item)।

    state: 'retry_wait' (আবার চেষ্টা হবে) অথবা 'dlq' (alertসহ সরানো)।
    """
    now_ts = time.time() if now_ts is None else now_ts
    kind = classify_error(error)
    item["attempts"] = int(item.get("attempts") or 0) + 1
    item["last_error"] = str(error)[:500]
    item.setdefault("history", []).append(
        {"attempt": item["attempts"], "kind": kind,
         "error": item["last_error"][:200], "at": int(now_ts)})
    del item["history"][:-10]
    if kind == "hard" or item["attempts"] >= MAX_ATTEMPTS:
        item["state"] = "dlq"
        item["alert"] = True
        item["next_retry_at"] = None
        item["alert_reason"] = (
            ("শক্ত ব্যর্থতা (quota/login) — retry করে লাভ নেই: " if kind == "hard"
             else f"{MAX_ATTEMPTS}বার চেষ্টার পরও ব্যর্থ: ") + item["last_error"])
    else:
        delays = retry_delays()
        delay = delays[min(item["attempts"] - 1, len(delays) - 1)]
        item["state"] = "retry_wait"
        item["alert"] = False
        item["alert_reason"] = ""
        item["next_retry_at"] = now_ts + delay
        item["retry_delay_seconds"] = delay
    return item

def apply_success(item, result=None, now_ts=None):
    item["state"] = "done"
    item["alert"] = False
    item["alert_reason"] = ""
    item["next_retry_at"] = None
    if result is not None:
        # v17 idempotency: সফল ফল জমা থাকে, একই key আবার এলে এটাই ফেরত যাবে
        record_result(item, result, now_ts=now_ts)
    return item

def requeue(item):
    """DLQ/retry item হাতে আবার queue-তে: attempts/alert reset।"""
    keep_key, keep_hash = item.get("idempotency_key"), item.get("content_hash")
    item.update(new_item_fields())
    item["idempotency_key"], item["content_hash"] = keep_key, keep_hash
    item.pop("result", None)  # হাতে rerun মানে পুরনো ফল আর ফেরত নয়
    item["history"] = []
    return item

def is_due(item, now_ts=None):
    now_ts = time.time() if now_ts is None else now_ts
    nxt = item.get("next_retry_at")
    return nxt is None or nxt <= now_ts

def queue_summary(*queues):
    """সব queue মিলিয়ে অবস্থা + alert তালিকা (/api/status-এ দেখানোর জন্য)।"""
    counts, alerts = {}, []
    for q in queues:
        for item in q or []:
            state = item.get("state") or "queued"
            counts[state] = counts.get(state, 0) + 1
            if item.get("alert"):
                alerts.append({"id": item.get("id"), "kind": item.get("kind", "publish"),
                               "topic": str(item.get("topic", ""))[:80],
                               "attempts": item.get("attempts", 0),
                               "reason": item.get("alert_reason") or item.get("last_error", "")})
    return {"counts": counts, "alerts": alerts, "alert_count": len(alerts),
            "rule": f"transient ব্যর্থতায় সর্বোচ্চ {MAX_ATTEMPTS}বার চেষ্টা (অপেক্ষা বাড়ে); "
                    "তারপর/শক্ত ব্যর্থতায় (quota/login) DLQ + alert; একটা আটকালে বাকি queue চলবে"}

# =====================================================================
# v17: idempotency + schedule catch-up + wake helper
# নিয়ম: একই কাজ retry/duplicate হলে দ্বিতীয়বার generation/post নয়;
# server ঘুম থেকে উঠলে missed trigger slot serial queue-তে একবারই যাবে।
# সব function-এ now inject করা যায় (test-এ fake time), default Asia/Dhaka।
# =====================================================================

# ---------- সময় ----------
def coerce_now(now=None):
    """now যেভাবেই আসুক (None/datetime/epoch/ISO string) → Asia/Dhaka aware datetime।"""
    if now is None:
        return datetime.now(TZ)
    if isinstance(now, (int, float)):
        return datetime.fromtimestamp(now, TZ)
    if isinstance(now, str):
        text = now.strip().replace("T", " ")
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                return datetime.strptime(text[:len(fmt) + 2], fmt).replace(tzinfo=TZ)
            except ValueError:
                continue
        raise ValueError(f"সময় বোঝা যায়নি: {now!r}")
    if isinstance(now, datetime):
        return now.replace(tzinfo=TZ) if now.tzinfo is None else now.astimezone(TZ)
    raise TypeError(f"now-এর ধরন চলবে না: {type(now).__name__}")

def fmt_dt(dt):
    """STORE-এর বর্তমান shape: 'YYYY-MM-DD HH:MM' (server.now_str-এর মতো)।"""
    return coerce_now(dt).strftime("%Y-%m-%d %H:%M")

# ---------- Idempotency ----------
def content_hash(payload):
    """content-এর স্থির hash: dict/list → canonical JSON, str/bytes → সরাসরি।"""
    if isinstance(payload, bytes):
        raw = payload
    elif isinstance(payload, str):
        raw = payload.encode("utf-8")
    else:
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                         default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]

_SCENE_HASH_KEYS = ("voice_line", "title", "sub", "icon", "template",
                    "layout", "seconds", "text")

def project_content_hash(project):
    """Render output বদলায় এমন অংশের hash — script/scene/size/style/duration।
    শুধু topic বদলালে rerender নয়; script বদলালে নতুন key, নতুন কাজ।"""
    project = project or {}
    scenes = [{k: s.get(k) for k in _SCENE_HASH_KEYS if k in s}
              if isinstance(s, dict) else str(s)
              for s in project.get("scenes") or []]
    return content_hash({
        "script": project.get("script", ""), "scenes": scenes,
        "size": project.get("size", ""), "style": project.get("style", ""),
        "duration_seconds": project.get("duration_seconds"),
        "voice_style": project.get("voice_style", ""),
    })

def idempotency_key(project_id, kind, content=None, extra=""):
    """একই project + একই কাজের ধরন + একই content = একই key।
    content dict/str/bytes হতে পারে; না দিলে extra দিয়ে আলাদা করা যায়।"""
    digest = content_hash(content) if content is not None else content_hash(str(extra))
    return f"{kind}:{project_id}:{digest}"

def job_idempotency_key(job, project=None):
    """Queue/publish item থেকে key: আগের stamp থাকলে সেটাই, না হলে হিসাব।
    render → project content hash; publish → platform+content; বাকি → topic/extra।"""
    if job.get("idempotency_key"):
        return job["idempotency_key"]
    kind = job.get("kind") or ("publish" if "publish_at" in job else "job")
    if project is not None:
        digest = project_content_hash(project)
    elif job.get("content_hash"):
        digest = job["content_hash"]
    elif kind == "publish" or "publish_at" in job:
        digest = content_hash({"platform": job.get("platform", ""),
                               "topic": job.get("topic", "")})
    else:
        digest = content_hash({"topic": job.get("topic", ""),
                               "slot": job.get("slot", "")})
    return f"{kind}:{job.get('project_id', '')}:{digest}"

def stamp_idempotency(item, key=None, project=None):
    """Item-এ key + content_hash বসাও (enqueue-এর সময় server ডাকবে)।"""
    if project is not None and not item.get("content_hash"):
        item["content_hash"] = project_content_hash(project)
    item["idempotency_key"] = key or job_idempotency_key(item, project)
    return item["idempotency_key"]

def record_result(item, result, now_ts=None):
    """সফল ফল item-এ জমা রাখো — duplicate এলে generation না করে এটাই ফেরত।"""
    item["result"] = dict(result) if isinstance(result, dict) else {"value": result}
    item["result_at"] = fmt_dt(coerce_now(now_ts)) if now_ts is not None \
        else fmt_dt(datetime.now(TZ))
    return item

def previous_result(item):
    """আগের সফল ফল (result dict) অথবা None। mp4/status থাকলে সেগুলোও মেশানো।"""
    if not item or item.get("state") != "done":
        return None
    out = dict(item.get("result") or {})
    for field in ("mp4", "status", "quality", "drive_file_id", "drive_link"):
        if field in item and field not in out:
            out[field] = item[field]
    out.setdefault("item_id", item.get("id"))
    out.setdefault("idempotency_key", item.get("idempotency_key"))
    return out

_ACTIVE_STATES = ("queued", "running", "retry_wait", "pending", "uploading",
                  "waiting", "waiting_credential")

def check_idempotency(queue, key, exclude_id=None):
    """নতুন job enqueue করার আগে দেখো একই key আগে আছে কিনা।

    ফেরত: {"action": ..., "item": আগের item বা None, "result": আগের ফল বা None}
    - "return_previous": আগেরটা done — নতুন কাজ নয়, আগের ফলই ব্যবহার করো।
    - "already_active": একই কাজ queue-তে/চলছে — duplicate enqueue নয়।
    - "proceed": নেই, অথবা আগেরটা DLQ/failed — নতুন চেষ্টা চলবে।
    """
    if not key:
        return {"action": "proceed", "item": None, "result": None}
    for item in queue or []:
        if exclude_id is not None and item.get("id") == exclude_id:
            continue
        if job_idempotency_key(item) != key:
            continue
        if item.get("state") == "done":
            return {"action": "return_previous", "item": item,
                    "result": previous_result(item)}
        if item.get("state") in _ACTIVE_STATES or item.get("state") is None:
            return {"action": "already_active", "item": item, "result": None}
        # dlq/failed: ব্যর্থ কাজ আবার চেষ্টা করা যাবে — খোঁজ চালিয়ে যাও,
        # পরে done/active থাকলে সেটাই জিতবে
    return {"action": "proceed", "item": None, "result": None}

def enqueue_idempotent(queue, item, project=None):
    """Stamp + check + দরকার হলে enqueue, একসঙ্গে।

    ফেরত (action, item): action 'enqueued' হলে নতুন item queue-র শেষে
    (serial order থাকে); 'return_previous'/'already_active' হলে আগের
    item-টাই ফেরত, queue বদলায় না।"""
    key = stamp_idempotency(item, project=project)
    verdict = check_idempotency(queue, key, exclude_id=item.get("id"))
    if verdict["action"] != "proceed":
        return verdict["action"], verdict["item"]
    queue.append(item)
    return "enqueued", item

# ---------- Partial output পরিষ্কার / atomic finalize ----------
_PARTIAL_SUFFIXES = (".part", ".tmp", ".partial", ".crdownload")

def partial_paths_for(out_path):
    """Output file + তার আধা-তৈরি সঙ্গী file-গুলোর সম্ভাব্য পথ।"""
    out = Path(out_path)
    paths = [out]
    for suffix in _PARTIAL_SUFFIXES:
        paths.append(Path(str(out) + suffix))
        paths.append(out.with_suffix(suffix))
    seen, uniq = set(), []
    for p in paths:
        if str(p) not in seen:
            seen.add(str(p)); uniq.append(p)
    return uniq

def is_probably_partial(path, min_bytes=1024):
    """File নেই/খুব ছোট, অথবা .part সঙ্গী আছে → আধা তৈরি ধরে নাও।"""
    p = Path(path)
    if any(Path(str(p) + s).exists() for s in _PARTIAL_SUFFIXES):
        return True
    try:
        return not p.is_file() or p.stat().st_size < min_bytes
    except OSError:
        return True

def clean_partial_outputs(paths, keep=()):
    """Rerun-এর আগে আধা তৈরি file মুছো। শুধু regular file/symlink মোছে,
    directory কখনো নয়। ফেরত {"removed": [...], "errors": [...]}।"""
    keep_set = {str(Path(k)) for k in keep}
    removed, errors = [], []
    for raw in paths or []:
        p = Path(raw)
        if str(p) in keep_set:
            continue
        try:
            if p.is_dir() and not p.is_symlink():
                errors.append(f"{p}: directory মোছা হয়নি")
                continue
            if p.exists() or p.is_symlink():
                p.unlink()
                removed.append(str(p))
        except OSError as e:
            errors.append(f"{p}: {e}")
    return {"removed": removed, "errors": errors}

def clean_before_rerun(out_path, extra_paths=()):
    """একটা output-এর rerun প্রস্তুতি: output + .part/.tmp সঙ্গী + extra মুছো,
    যাতে আধা file-এর ওপর নতুন render বসে ভুল 'সফল' না দেখায়।"""
    return clean_partial_outputs(partial_paths_for(out_path) + list(extra_paths))

def part_path_for(out_path):
    """Render এই .part পথে লিখবে; শেষ হলে finalize_output দিয়ে আসল নাম।"""
    return Path(str(out_path) + ".part")

def finalize_output(part_path, out_path):
    """Atomic rename: আধা file কখনো আসল output নামে দেখা যাবে না।"""
    part, out = Path(part_path), Path(out_path)
    if not part.is_file() or part.stat().st_size == 0:
        raise FileNotFoundError(f"তৈরি file নেই বা খালি: {part}")
    out.parent.mkdir(parents=True, exist_ok=True)
    os.replace(part, out)
    return out

# ---------- Schedule catch-up (Asia/Dhaka) ----------
def parse_hhmm(text):
    try:
        h, m = str(text).strip().split(":")
        h, m = int(h), int(m)
        return (h, m) if 0 <= h <= 23 and 0 <= m <= 59 else None
    except (ValueError, AttributeError):
        return None

def slot_key(trigger_id, slot_dt):
    """একটা নির্দিষ্ট দিনের নির্দিষ্ট trigger slot-এর স্থায়ী পরিচয়।"""
    return f"trigger:{trigger_id}@{fmt_dt(slot_dt)}"

def _trigger_baseline(trigger):
    """শেষ কবে এই trigger চলেছে: last_fired_slot > last_run_at > None।"""
    for field in ("last_fired_slot", "last_run_at", "last_run"):
        raw = trigger.get(field)
        if raw:
            try:
                return coerce_now(raw)
            except (ValueError, TypeError):
                continue
    return None

def missed_slots(trigger, now=None, lookback_hours=72, max_slots=3):
    """এই trigger-এর পেরিয়ে যাওয়া slot যেগুলো এখনো চলেনি (পুরনো→নতুন)।

    - enabled নয় / time ভুল → খালি।
    - আগে চলার রেকর্ড থাকলে: শেষ slot-এর পর থেকে এখন পর্যন্ত, lookback-এর ভিতরে।
    - রেকর্ড না থাকলে (নতুন trigger/প্রথম deploy): শুধু সবচেয়ে recent
      missed slot-টা — হঠাৎ অনেক দিনের burst নয়।
    - max_slots-এর বেশি হলে সবচেয়ে recent গুলো থাকে (বাকি plan-এ skipped)।"""
    now = coerce_now(now)
    if not trigger.get("enabled", True):
        return []
    hm = parse_hhmm(trigger.get("time", ""))
    if hm is None:
        return []
    baseline = _trigger_baseline(trigger)
    window_start = now - timedelta(hours=max(1, int(lookback_hours)))
    slots, day = [], window_start.date() - timedelta(days=1)
    while day <= now.date():
        slot = datetime(day.year, day.month, day.day, hm[0], hm[1], tzinfo=TZ)
        if slot <= now and slot > window_start:
            if baseline is None or slot > baseline:
                slots.append(slot)
        day += timedelta(days=1)
    if baseline is None:
        slots = slots[-1:]
    if max_slots is not None and len(slots) > max_slots:
        slots = slots[-max_slots:]
    return slots

def mark_trigger_fired(trigger, slot_dt, now=None):
    """Trigger চলল/queue-তে গেল — স্থায়ী রেকর্ড, যাতে restart-এ duplicate নয়।
    server-কে এরপর save_store করতে হবে।"""
    trigger["last_fired_slot"] = fmt_dt(slot_dt)
    trigger["last_run_at"] = fmt_dt(coerce_now(now))
    return trigger

def plan_catchup(triggers, now=None, existing_items=(), lookback_hours=72,
                 max_per_trigger=3, max_total=10):
    """Missed slot খুঁজে serial catch-up job-এর plan বানাও (কিছু বদলায় না)।

    Job shape STORE["queue"] item-এর মতোই: kind='trigger-catchup',
    trigger_id, slot, slot_key, serial_order (পুরনো slot আগে), id স্থির
    (slot_key থেকে) — একই slot দুবার plan হলেও একই id/key, duplicate ধরা পড়ে।
    existing_items-এ একই slot_key done/active থাকলে সেই slot বাদ।"""
    now = coerce_now(now)
    taken = set()
    for item in existing_items or []:
        key = item.get("slot_key") or item.get("idempotency_key")
        if key and item.get("state") not in ("dlq", "failed"):
            taken.add(key)
    candidates, skipped = [], []
    for tr in triggers or []:
        all_missed = missed_slots(tr, now, lookback_hours, max_slots=None)
        kept = missed_slots(tr, now, lookback_hours, max_slots=max_per_trigger)
        for slot in all_missed:
            if slot not in kept:
                skipped.append({"trigger_id": tr.get("id"), "slot": fmt_dt(slot),
                                "reason": f"এক trigger-এ সর্বোচ্চ {max_per_trigger}টা catch-up"})
        for slot in kept:
            key = slot_key(tr.get("id"), slot)
            if key in taken:
                skipped.append({"trigger_id": tr.get("id"), "slot": fmt_dt(slot),
                                "reason": "একই slot আগেই queue-তে/হয়ে গেছে"})
                continue
            candidates.append((slot, tr, key))
    candidates.sort(key=lambda x: (x[0], str(x[1].get("id"))))
    if max_total is not None and len(candidates) > max_total:
        for slot, tr, _ in candidates[max_total:]:
            skipped.append({"trigger_id": tr.get("id"), "slot": fmt_dt(slot),
                            "reason": f"একবারে সর্বোচ্চ {max_total}টা catch-up"})
        candidates = candidates[:max_total]
    jobs = []
    for i, (slot, tr, key) in enumerate(candidates, start=1):
        jobs.append({
            "id": "cu-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:10],
            "kind": "trigger-catchup", "trigger_id": tr.get("id"),
            "project_id": "", "topic": tr.get("topic") or "auto বিষয়",
            "slot": fmt_dt(slot), "slot_key": key, "serial_order": i,
            "status": f"catch-up queue-তে আছে — {fmt_dt(slot)}-এর missed trigger, serially চলবে",
            "created": fmt_dt(now), **new_item_fields(),
            "idempotency_key": key,
        })
    return {"jobs": jobs, "skipped": skipped, "checked_at": fmt_dt(now),
            "timezone": "Asia/Dhaka"}

def apply_catchup_plan(triggers, queue, plan, now=None):
    """Plan queue-তে বসাও + trigger-এ last_fired_slot মার্ক করো।
    দুবার apply করলেও duplicate নয় (slot_key দেখে বাদ)। ফেরত যোগ হওয়া job।
    server-কে এরপর save_store করতে হবে — মার্ক+enqueue একসঙ্গে save হলেই
    restart-এর পরও একই slot আবার আসবে না।"""
    now = coerce_now(now)
    by_id = {t.get("id"): t for t in triggers or []}
    existing = {i.get("slot_key") or i.get("idempotency_key") for i in queue}
    added = []
    for job in plan.get("jobs", []):
        if job["slot_key"] in existing:
            continue
        queue.append(job)
        existing.add(job["slot_key"])
        added.append(job)
        tr = by_id.get(job["trigger_id"])
        if tr is not None:
            mark_trigger_fired(tr, coerce_now(job["slot"]), now=now)
    return added

def next_serial_job(queue, kind="trigger-catchup", now=None):
    """Serial নিয়ম: একই kind-এর একটা চললে পরেরটা নয়; due হলে সবচেয়ে
    কম serial_order-এর queued job। না থাকলে None।"""
    now_ts = coerce_now(now).timestamp()
    items = [i for i in queue or [] if i.get("kind") == kind]
    if any(i.get("state") == "running" for i in items):
        return None
    due = [i for i in items if i.get("state") in ("queued", "retry_wait")
           and is_due(i, now_ts)]
    if not due:
        return None
    return min(due, key=lambda i: (i.get("serial_order") or 0, i.get("slot") or ""))

def trigger_for_job(triggers, job):
    return next((t for t in triggers or [] if t.get("id") == job.get("trigger_id")), None)

def next_trigger_at(triggers, now=None):
    """পরের trigger কখন (Asia/Dhaka 'YYYY-MM-DD HH:MM') অথবা None।"""
    now = coerce_now(now)
    upcoming = []
    for tr in triggers or []:
        if not tr.get("enabled", True):
            continue
        hm = parse_hhmm(tr.get("time", ""))
        if hm is None:
            continue
        slot = now.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
        if slot <= now:
            slot += timedelta(days=1)
        upcoming.append(slot)
    return fmt_dt(min(upcoming)) if upcoming else None

# ---------- Wake / health helper (external ping-এর জন্য) ----------
def wake_authorized(provided_token=None, env=None):
    """MOTION_WAKE_TOKEN env থাকলে মিলতে হবে; না থাকলে health খোলা
    (কোনো secret ফেরত যায় না)। Token কখনো log/return হয় না।"""
    env = os.environ if env is None else env
    expected = (env.get("MOTION_WAKE_TOKEN") or "").strip()
    if not expected:
        return True
    return hmac.compare_digest(str(provided_token or "").encode("utf-8"),
                               expected.encode("utf-8"))

def wake_status(triggers, queue, publish_queue=(), now=None, lookback_hours=72):
    """Health/wake উত্তরের logic: server জেগে আছে, missed কিছু আছে কিনা।
    কিছু বদলায় না।"""
    now = coerce_now(now)
    plan = plan_catchup(triggers, now, existing_items=queue,
                        lookback_hours=lookback_hours)
    due_retries = sum(1 for i in list(queue or []) + list(publish_queue or [])
                      if i.get("state") == "retry_wait" and is_due(i, now.timestamp()))
    return {"ok": True, "now": fmt_dt(now), "timezone": "Asia/Dhaka",
            "missed_catchup": len(plan["jobs"]),
            "next_trigger_at": next_trigger_at(triggers, now),
            "due_retries": due_retries,
            "queue": queue_summary(queue, publish_queue),
            "action": "catchup_needed" if plan["jobs"] else "idle"}

def handle_wake(triggers, queue, publish_queue=(), now=None, apply=True,
                lookback_hours=72, max_per_trigger=3, max_total=10):
    """External ping এলে server এটা ডাকবে: missed slot serial queue-তে
    সাজিয়ে দেবে (apply=True), status ফেরত দেবে। Job চালানো server-এর
    কাজ (next_serial_job দিয়ে একটা করে)। save_store server করবে।"""
    now = coerce_now(now)
    plan = plan_catchup(triggers, now, existing_items=queue,
                        lookback_hours=lookback_hours,
                        max_per_trigger=max_per_trigger, max_total=max_total)
    added = apply_catchup_plan(triggers, queue, plan, now=now) if apply else []
    status = wake_status(triggers, queue, publish_queue, now=now,
                         lookback_hours=lookback_hours)
    status.update({
        "catchup_enqueued": [{"id": j["id"], "trigger_id": j["trigger_id"],
                              "slot": j["slot"], "serial_order": j["serial_order"]}
                             for j in added],
        "catchup_skipped": plan["skipped"],
        "applied": bool(apply),
    })
    return status
