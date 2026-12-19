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
import os, time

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
            "alert_reason": "", "last_error": "", "next_retry_at": None}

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

def apply_success(item):
    item["state"] = "done"
    item["alert"] = False
    item["alert_reason"] = ""
    item["next_retry_at"] = None
    return item

def requeue(item):
    """DLQ/retry item হাতে আবার queue-তে: attempts/alert reset।"""
    item.update(new_item_fields())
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
