#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v17 Drive sync: তৈরি video Google Drive-এ পাঠানোর app-side প্রস্তুতি।

সৎ নিয়ম:
- Credential env না থাকলে state='waiting_credential' — fake success নয়,
  upload হয়নি বলে স্পষ্ট status। Credential এলে একই item pending হয়ে যাবে।
- Secret শুধু env থেকে, কখনো log/item/history-তে নয় (error-এ এলেও scrub)।
- Background thread নয়: sync একটা queue item; server-এর scheduler tick
  run_next_sync() ডাকবে, একবারে একটা (serial)।
- একই project+একই file content আবার enqueue হলে duplicate upload নয়
  (idempotency key, queue_engine-এর নিয়ম)।

Env:
- DRIVE_SYNC_ACCESS_TOKEN            — সরাসরি OAuth2 access token (স্বল্পমেয়াদি)
  অথবা তিনটাই: DRIVE_SYNC_CLIENT_ID + DRIVE_SYNC_CLIENT_SECRET
               + DRIVE_SYNC_REFRESH_TOKEN  — দীর্ঘমেয়াদি, token নিজে refresh হবে
- DRIVE_SYNC_FOLDER_ID               — ঐচ্ছিক; থাকলে ওই folder-এ upload
- DRIVE_SYNC_MAX_ATTEMPTS            — ঐচ্ছিক retry সীমা (default ৩)

Upload পথ: Drive API resumable session (POST uploadType=resumable →
Location header → PUT file bytes)। Transport inject করা যায় test-এর জন্য:
transport(request: dict) -> {"status": int, "headers": dict, "json": dict|None,
"text": str}। আসল network default transport-এ (urllib, stdlib only)।
"""
import hashlib, json, os, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

import queue_engine as qe

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = ("https://www.googleapis.com/upload/drive/v3/files"
              "?uploadType=resumable&fields=id,name,size,webViewLink")
WAITING_NOTE = ("Drive credential যুক্ত নেই — video অপেক্ষায় আছে, upload হয়নি। "
                "DRIVE_SYNC_* env বসালেই এই queue থেকে নিজে যাবে।")

def _env(env):
    return os.environ if env is None else env

def max_attempts(env=None):
    try:
        return max(1, int(_env(env).get("DRIVE_SYNC_MAX_ATTEMPTS", "") or qe.MAX_ATTEMPTS))
    except ValueError:
        return qe.MAX_ATTEMPTS

def drive_config(env=None):
    """Credential অবস্থা — কোনো secret value ফেরত যায় না, শুধু আছে/নেই।"""
    env = _env(env)
    has_access = bool((env.get("DRIVE_SYNC_ACCESS_TOKEN") or "").strip())
    refresh_parts = ["DRIVE_SYNC_CLIENT_ID", "DRIVE_SYNC_CLIENT_SECRET",
                     "DRIVE_SYNC_REFRESH_TOKEN"]
    missing_refresh = [k for k in refresh_parts if not (env.get(k) or "").strip()]
    mode = "access_token" if has_access else \
        ("refresh_token" if not missing_refresh else None)
    return {
        "configured": mode is not None,
        "mode": mode,
        "folder_id_set": bool((env.get("DRIVE_SYNC_FOLDER_ID") or "").strip()),
        "missing": [] if mode else ["DRIVE_SYNC_ACCESS_TOKEN অথবা "
                                    + "+".join(refresh_parts)],
        "max_attempts": max_attempts(env),
        "note": "Drive যুক্ত আছে, sync চলবে।" if mode else WAITING_NOTE,
    }

def _file_digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()[:32]

def new_sync_item(project_id, file_path, topic="", drive_name=None, env=None,
                  now=None):
    """Drive sync queue item। File থাকলে content hash দিয়ে স্থির id/key —
    একই video দুবার enqueue হলেও একটাই item, একবারই upload।"""
    p = Path(file_path)
    exists = p.is_file()
    digest = _file_digest(p) if exists else qe.content_hash(str(p))
    key = qe.idempotency_key(project_id, "drive-sync", content=digest)
    configured = drive_config(env)["configured"]
    return {
        "id": "ds-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:10],
        "kind": "drive-sync", "project_id": project_id, "topic": topic,
        "file_path": str(p), "file_name": drive_name or p.name,
        "bytes": p.stat().st_size if exists else None,
        "state": "pending" if configured else "waiting_credential",
        "status": "Drive sync queue-তে আছে" if configured else WAITING_NOTE,
        "attempts": 0, "alert": False, "alert_reason": "", "last_error": "",
        "next_retry_at": None, "history": [],
        "idempotency_key": key, "content_hash": digest,
        "drive_file_id": None, "drive_link": None, "uploaded_at": None,
        "created": qe.fmt_dt(qe.coerce_now(now)),
    }

def enqueue_sync(queue, item):
    """Dedupeসহ enqueue। ফেরত (action, item): 'enqueued' /
    'already_active' / 'return_previous' (আগেই Drive-এ গেছে)।
    Failed item আবার enqueue হলে reset হয়ে pending/waiting হবে।"""
    # id স্থির (একই video = একই id), তাই exclude নয় — মিলটাই duplicate প্রমাণ
    verdict = qe.check_idempotency(queue, item["idempotency_key"])
    if verdict["action"] != "proceed":
        return verdict["action"], verdict["item"]
    old = next((i for i in queue
                if i.get("idempotency_key") == item["idempotency_key"]), None)
    if old is not None:  # failed ছিল — একই item reset, duplicate নয়
        old.update({k: item[k] for k in
                    ("state", "status", "file_path", "file_name", "bytes")})
        old.update({"attempts": 0, "alert": False, "alert_reason": "",
                    "last_error": "", "next_retry_at": None})
        return "enqueued", old
    queue.append(item)
    return "enqueued", item

def refresh_waiting(queue, env=None):
    """Credential এসে গেলে waiting item pending করো। ফেরত কয়টা বদলালো।"""
    if not drive_config(env)["configured"]:
        return 0
    changed = 0
    for item in queue or []:
        if item.get("kind") == "drive-sync" and item.get("state") == "waiting_credential":
            item["state"] = "pending"
            item["status"] = "Drive যুক্ত হয়েছে — sync queue-তে আছে"
            changed += 1
    return changed

def sync_summary(queue, env=None):
    counts, alerts = {}, []
    for item in queue or []:
        if item.get("kind") != "drive-sync":
            continue
        counts[item.get("state", "pending")] = counts.get(item.get("state", "pending"), 0) + 1
        if item.get("alert"):
            alerts.append({"id": item.get("id"), "topic": str(item.get("topic", ""))[:80],
                           "attempts": item.get("attempts", 0),
                           "reason": item.get("alert_reason") or item.get("last_error", "")})
    cfg = drive_config(env)
    return {"counts": counts, "alerts": alerts, "alert_count": len(alerts),
            "configured": cfg["configured"], "mode": cfg["mode"],
            "folder_id_set": cfg["folder_id_set"], "note": cfg["note"]}

# ---------- Transport (আসল network শুধু এখানে; test-এ fake inject) ----------
def _default_transport(request):
    data, headers = None, dict(request.get("headers") or {})
    if request.get("json_body") is not None:
        data = json.dumps(request["json_body"]).encode("utf-8")
        headers.setdefault("Content-Type", "application/json; charset=UTF-8")
    elif request.get("form_body") is not None:
        data = urllib.parse.urlencode(request["form_body"]).encode("utf-8")
        headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif request.get("file_path"):
        data = open(request["file_path"], "rb")  # stream, পুরো file memory-তে নয়
        if request.get("content_length") is not None:
            headers["Content-Length"] = str(request["content_length"])
        headers.setdefault("Content-Type", request.get("content_type") or "video/mp4")
    req = urllib.request.Request(request["url"], data=data, headers=headers,
                                 method=request.get("method", "GET"))
    try:
        with urllib.request.urlopen(req, timeout=request.get("timeout", 120)) as resp:
            body = resp.read().decode("utf-8", "replace")
            return {"status": resp.status, "headers": dict(resp.headers),
                    "json": _try_json(body), "text": body[:2000]}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        return {"status": e.code, "headers": dict(e.headers or {}),
                "json": _try_json(body), "text": body[:2000]}
    finally:
        if hasattr(data, "close"):
            data.close()

def _try_json(text):
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None

def _scrub(text, env):
    """Error লেখায় secret ঢুকে গেলে মুছে দাও — log/item-এ কখনো নয়।"""
    out = str(text)
    for name in ("DRIVE_SYNC_ACCESS_TOKEN", "DRIVE_SYNC_CLIENT_SECRET",
                 "DRIVE_SYNC_REFRESH_TOKEN"):
        value = (_env(env).get(name) or "").strip()
        if value:
            out = out.replace(value, "***")
    return out[:500]

def _access_token(env, transport):
    env = _env(env)
    direct = (env.get("DRIVE_SYNC_ACCESS_TOKEN") or "").strip()
    if direct:
        return direct
    resp = transport({"method": "POST", "url": TOKEN_URL, "headers": {},
                      "form_body": {
                          "client_id": (env.get("DRIVE_SYNC_CLIENT_ID") or "").strip(),
                          "client_secret": (env.get("DRIVE_SYNC_CLIENT_SECRET") or "").strip(),
                          "refresh_token": (env.get("DRIVE_SYNC_REFRESH_TOKEN") or "").strip(),
                          "grant_type": "refresh_token"}})
    token = (resp.get("json") or {}).get("access_token")
    if resp.get("status", 0) >= 400 or not token:
        raise RuntimeError(f"Drive token refresh ব্যর্থ (HTTP {resp.get('status')}): "
                           f"{(resp.get('text') or '')[:200]}")
    return token

def _apply_sync_failure(item, error, env, now_ts, force_hard=False):
    """queue_engine-এর retry নিয়ম, state নাম sync-এর: pending (আবার হবে)
    অথবা failed+alert+কারণ (সীমা শেষ/শক্ত ব্যর্থতা)।"""
    kind = "hard" if force_hard else qe.classify_error(error)
    item["attempts"] = int(item.get("attempts") or 0) + 1
    item["last_error"] = _scrub(error, env)
    item.setdefault("history", []).append(
        {"attempt": item["attempts"], "kind": kind,
         "error": item["last_error"][:200], "at": int(now_ts)})
    del item["history"][:-10]
    if kind == "hard" or item["attempts"] >= max_attempts(env):
        item["state"] = "failed"
        item["alert"] = True
        item["next_retry_at"] = None
        item["alert_reason"] = (
            ("শক্ত ব্যর্থতা (quota/login) — retry করে লাভ নেই: " if kind == "hard"
             else f"{max_attempts(env)}বার চেষ্টার পরও ব্যর্থ: ") + item["last_error"])
        item["status"] = "⚠ Drive sync ব্যর্থ — " + item["alert_reason"]
    else:
        delays = qe.retry_delays()
        delay = delays[min(item["attempts"] - 1, len(delays) - 1)]
        item["state"] = "pending"
        item["alert"] = False
        item["alert_reason"] = ""
        item["next_retry_at"] = now_ts + delay
        item["retry_delay_seconds"] = delay
        item["status"] = (f"Drive sync ব্যর্থ (চেষ্টা {item['attempts']}/"
                          f"{max_attempts(env)}): {item['last_error']} "
                          f"— {delay} সেকেন্ড পর আবার চেষ্টা হবে")
    return item

def upload_file(item, transport=None, env=None, now_ts=None):
    """একটা sync item-এর একবার upload চেষ্টা। Item-ই বদলে ফেরত।

    credential নেই → waiting_credential (attempt বাড়ে না, fake success নয়)।
    সফল → done + drive_file_id/link। ব্যর্থ → pending (retry) / failed+কারণ।"""
    env = _env(env)
    transport = transport or _default_transport
    now_ts = time.time() if now_ts is None else now_ts
    if item.get("state") == "done" and item.get("drive_file_id"):
        return item  # idempotent: হয়ে গেছে, আবার upload নয়
    if not drive_config(env)["configured"]:
        item["state"] = "waiting_credential"
        item["status"] = WAITING_NOTE
        return item
    path = Path(item.get("file_path") or "")
    if not path.is_file():
        return _apply_sync_failure(
            item, f"file নেই, upload করা যাবে না: {path.name}", env, now_ts,
            force_hard=True)
    item["state"] = "uploading"
    item["status"] = "Drive-এ upload চলছে…"
    try:
        token = _access_token(env, transport)
        metadata = {"name": item.get("file_name") or path.name}
        folder = (env.get("DRIVE_SYNC_FOLDER_ID") or "").strip()
        if folder:
            metadata["parents"] = [folder]
        size = path.stat().st_size
        init = transport({
            "method": "POST", "url": UPLOAD_URL,
            "headers": {"Authorization": f"Bearer {token}",
                        "X-Upload-Content-Type": "video/mp4",
                        "X-Upload-Content-Length": str(size)},
            "json_body": metadata})
        if init.get("status", 0) >= 400:
            raise RuntimeError(f"Drive upload শুরু ব্যর্থ (HTTP {init.get('status')}): "
                               f"{(init.get('text') or '')[:200]}")
        headers = {k.lower(): v for k, v in (init.get("headers") or {}).items()}
        session_url = headers.get("location")
        if not session_url:
            raise RuntimeError("Drive resumable session URL পাওয়া যায়নি")
        put = transport({
            "method": "PUT", "url": session_url,
            "headers": {"Content-Length": str(size)},
            "file_path": str(path), "content_length": size,
            "content_type": "video/mp4", "timeout": 600})
        if put.get("status", 0) >= 400:
            raise RuntimeError(f"Drive upload ব্যর্থ (HTTP {put.get('status')}): "
                               f"{(put.get('text') or '')[:200]}")
        info = put.get("json") or {}
        file_id = info.get("id")
        if not file_id:
            raise RuntimeError("Drive upload শেষ হলেও file id পাওয়া যায়নি")
    except Exception as e:  # network/token/HTTP — সবই retry/DLQ নিয়মে
        return _apply_sync_failure(item, _scrub(e, env), env, now_ts)
    item["state"] = "done"
    item["alert"] = False
    item["alert_reason"] = ""
    item["last_error"] = ""
    item["next_retry_at"] = None
    item["bytes"] = size
    item["drive_file_id"] = file_id
    item["drive_link"] = info.get("webViewLink") or \
        f"https://drive.google.com/file/d/{file_id}/view"
    item["uploaded_at"] = qe.fmt_dt(qe.coerce_now(now_ts))
    item["status"] = "Drive-এ upload হয়ে গেছে"
    qe.record_result(item, {"drive_file_id": file_id,
                            "drive_link": item["drive_link"], "bytes": size},
                     now_ts=now_ts)
    return item

def run_next_sync(queue, transport=None, env=None, now_ts=None):
    """Scheduler tick-এ server ডাকবে: serially একটা due pending item চালাও।
    একটা uploading থাকলে আরেকটা নয়। চালানো item বা None ফেরত।
    Credential না থাকলে waiting item ছোঁয়া হয় না (honest অপেক্ষা)।"""
    now_ts = time.time() if now_ts is None else now_ts
    refresh_waiting(queue, env=env)
    items = [i for i in queue or [] if i.get("kind") == "drive-sync"]
    if any(i.get("state") == "uploading" for i in items):
        return None
    due = [i for i in items if i.get("state") == "pending" and qe.is_due(i, now_ts)]
    if not due:
        return None
    return upload_file(due[0], transport=transport, env=env, now_ts=now_ts)
