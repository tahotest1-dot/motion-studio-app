#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Motion Studio (আলাদা অ্যাপ, Phase 1 local build) — Tahsan Ahmmed-এর নিজের অ্যাপ।
Master Agent থেকে সম্পূর্ণ আলাদা। সম্পূর্ণ ফ্রি route: Python stdlib only, কোনো paid dependency নেই।
AI: Gemini -> Groq -> OpenRouter -> Z.AI -> Cloudflare rotation (env key থাকলে তবেই চালু)।
সব limit শেষ / key না থাকলে template fallback দিয়ে draft + queue-তে retry — কাজ থামবে না।
কোনো আসল key এই code-এ নেই; সব env থেকে পড়ে।
"""
import base64, copy, html as _html, json, os, re, shutil, subprocess, sys, threading, time, urllib.request, urllib.error, urllib.parse, uuid
import xml.etree.ElementTree as ET
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
DATA_FILE = Path(os.environ.get("MOTION_DATA", BASE / "data" / "store.json"))
TZ = ZoneInfo("Asia/Dhaka")
import sys; sys.path.insert(0, str(BASE))
from studio_data import (STYLES, VOICE_PROFILES, VOICES, MUSIC_TRACKS, MUSICS,
    CLONE_SLOTS, CHARACTERS, BACKGROUNDS, MOUTH_STATES, character_svg)
import audio_engine
import voice_direction as vd
import instructions as ins
import motion_design as md  # v14: ১০ template + ৪৫ icon + মিথ্যা দাবির gate
import quality  # v15: render-পরের quality gate
import storage  # v16: DATABASE_URL থাকলে Postgres, না হলে SQLite
import queue_engine as qe  # v16: queue retry/DLQ/alert (একটা আটকালে বাকি চলবে)
import truth_check as tc  # v17: script truth gate + topic gate + rotation fix
import drive_sync as ds  # v17: তৈরি video Drive sync queue (credential না থাকলে waiting)
LOCK = threading.Lock()
RENDER_LOCK = threading.Lock()  # free server: একটা করে render, parallel নয়
CLONE_SLOTS = vd.CLONE_SLOTS  # v9: ৮টা emotion/style reference (এক বড় sample থেকে ভাগ)
VOICE_DIR = Path(os.environ.get("MOTION_VOICE_DIR", BASE / "data" / "voice-samples"))

APP_NAME = os.environ.get("APP_NAME", "মোশন কারিগর")  # placeholder নিজের নাম; তাহসান পরে final করবে

# ---------- ৭২টা style (studio_data.py, নিজের design) ----------
STYLE_BY_ID = {s["id"]: s for s in STYLES}
SIZES = {"9:16": [1080, 1920], "16:9": [1920, 1080], "1:1": [1080, 1080], "4:5": [1080, 1350]}
# v17 সৎ resolution: builtin renderer আসলে এই মাপে render করে (1080p নয়);
# SIZES শুধু Remotion export-এর canvas। Status-এ দুটোই আলাদা করে বলা হয়।
RENDER_SIZES = {"9:16": [540, 960], "16:9": [960, 540], "1:1": [720, 720], "4:5": [720, 900]}
PUBLISHER_IMPLEMENTED = False  # token থাকলেও আসল upload code নেই — fake done নয়
AUTH_WARNING = ("login/licence এখনো নেই — এই server link যার কাছে আছে সে-ই "
                "ব্যবহার করতে পারবে; ব্যক্তিগত তথ্য/secret এখানে রাখো না।")
EMOTIONS = ["উৎসাহী", "বন্ধুসুলভ", "অবাক", "সিরিয়াস", "হাসিখুশি CTA"]
VIDEO_TYPES = ["tutorial", "news", "list", "documentary", "phone-review", "advertising", "story"]
LAYOUTS = ["text", "text-icon", "text-image", "chart", "phone"]
ICONS = md.ICON_NAMES  # v14: ৪৫টা vector icon (motion_design.py)
TEMPLATES = md.TEMPLATE_IDS  # v14: ১০টা colour/template style

# ---------- Strict Rules (app-এ দৃশ্যমান + code-এ প্রয়োগ) ----------
RULES = [
 "HOOK: প্রথম ৩ সেকেন্ডে ফলাফল/সমস্যা+সংখ্যা, সালাম বা 'আজকে আমরা' দিয়ে শুরু নয়।",
 "গঠন: Hook → Promise+সৎ ফ্রি limit → নম্বরসহ step (শূন্য থেকে শেষ) → Warning → CTA+Loop।",
 "মাঝের step-এ rehook: 'আসল ট্রিক পরের ধাপে' ধরনের kicker থাকবে।",
 "শব্দসীমা: title সর্বোচ্চ ৮ শব্দ, sub সর্বোচ্চ ১২ শব্দ, সহজ বাংলা + AI/Free keyword।",
 "সততা: প্রমাণ ছাড়া 'unlimited free' বলা যাবে না, আসল limit warning scene-এ বলতে হবে।",
 "Visual: পরপর একই icon/layout নয়, মুখে যা বলা হবে স্ক্রিনে তাই দেখা যাবে।",
 "Design v14: ১০টা template + ৪৫টা icon থেকে app নিজে scene অনুযায়ী বাছে, পরপর একই template/icon/layout নয়।",
 "মিথ্যা দাবি নিষেধ: '১০০% ফ্রি'/'ওয়াটারমার্ক নাই'/'unlimited'/'শূন্য টাকায় সব' প্রমাণ ছাড়া নয়; code নিজে বদলে সৎ লেখা বসায়, warning scene-এ আসল limit বলা বাধ্যতামূলক।",
 "Auto idea: প্রতিদিন trending থেকে বিষয় আসবে, আগের বিষয় repeat হবে না, তোমাকে idea দিতে হবে না।",
 "Publish gate: তোমার Final OK ছাড়া কিছু publish হবে না।",
 "Quality gate: প্রতিটা ভিডিও code দিয়ে /100 score হবে, দুর্বল হলে auto-repair হবে।",
 "Voice direction: প্রতিটা scene-এ emotion/style/গতি/বিরতি/জোর/উচ্চারণ direction বসবে; clone হলে emotion অনুযায়ী reference segment, না হলে একই direction Gemini/Google voice-এ যাবে।",
 "Clone সততা: sample থাকলেই clone চালু বলা যাবে না — clone engine (hook) যুক্ত ও test না হলে status-এ পরিষ্কার বলতে হবে।",
] + [f"Stage {i+1} {x['title']}: {x['goal']}" for i, x in enumerate(ins.all_stages())]
def quality_gate(scenes, research=None, packaging=None, voice_score=None,
                 audio_score=None):
    """v10 weighted gate: research/script/audio/voice/sync/packaging, code দিয়ে /100।
    Direction score = audio_score (audio script-এর প্রমাণ); voice_score শুধু
    আসল voice তৈরি হওয়ার পর তার মাপা মান — এক score দুবার গোনা নয়।"""
    return ins.quality_report(scenes, research, packaging, voice_score,
                              audio_score=audio_score)
def repair_scenes(scenes):
    """Gate ভাঙলে নিজে ঠিক করো: hook/cta type, শব্দসীমা, icon বৈচিত্র্য, warning যোগ।"""
    if not scenes:
        return scenes
    scenes[0]["type"] = "hook"; scenes[-1]["type"] = "cta"
    for s in scenes:
        # v14 মিথ্যা দাবির gate: AI লিখলেও code বদলে সৎ লেখা বসায়
        for field in ("kicker", "title", "sub", "voice_line"):
            if s.get(field):
                s[field], _hits = md.sanitize_claims(s[field])
        s["title"] = " ".join(str(s.get("title","")).split()[:8]) or "শিরোনাম"
        s["sub"] = " ".join(str(s.get("sub","")).split()[:12])
        if not str(s.get("voice_line","")).strip():
            s["voice_line"] = s["title"]
    if not any(s.get("type") == "warning" for s in scenes):
        if len(scenes) < 10:
            scenes.insert(len(scenes) - 1, {"id": uuid.uuid4().hex[:8], "type": "warning",
                "kicker": "সতর্ক থাকুন", "title": "ফ্রি limit আছে", "sub": "limit শেষ হলে অপেক্ষা বা পরের উপায়",
                "seconds": 3.0, "layout": "text-icon", "icon": "warning", "emotion": "সিরিয়াস",
                "template": "news-red", "voice_line": md.HONEST_LIMIT_LINE})
        else:  # লম্বা ভিডিও: scene সংখ্যা না বদলে মাঝের একটাকে warning করো
            w = scenes[(len(scenes) * 2) // 3]
            w["type"] = "warning"; w["icon"] = "warning"; w["template"] = "news-red"
            if not md.has_honest_limit(w.get("voice_line", "")):
                w["voice_line"] = (str(w.get("voice_line", "")).rstrip() + " " + md.HONEST_LIMIT_LINE).strip()
    for s in scenes:  # warning থাকলেও সৎ limit লাইন বাধ্যতামূলক
        if s.get("type") == "warning" and not md.has_honest_limit(s.get("voice_line", "")):
            s["voice_line"] = (str(s.get("voice_line", "")).rstrip() + " " + md.HONEST_LIMIT_LINE).strip()
    for i in range(1, len(scenes)):
        # v17: next_icon ঘূর্ণন নয় — icon ঠিক হবে sync_scenes-এর icon gate-এ
        # (বিষয়ের প্রমাণ দেখে), যেকোনো পরের icon বসিয়ে নয়।
        if scenes[i].get("template") and scenes[i]["template"] == scenes[i-1].get("template"):
            scenes[i]["template"] = None  # sync/render নিজে আলাদা বাছবে
    if len(scenes) >= 4 and not any("ট্রিক" in str(x.get("kicker","")) for x in scenes):
        scenes[len(scenes)//2]["kicker"] = "আসল ট্রিক পরের ধাপে"
    return scenes

# ---------- AI providers (env key থাকলেই চালু; না থাকলে সৎভাবে "key নেই") ----------
PROVIDERS = [
    {"id": "gemini",     "name": "Gemini",              "env": "GEMINI_API_KEY"},
    {"id": "groq",       "name": "Groq",                "env": "GROQ_API_KEY"},
    {"id": "openrouter", "name": "OpenRouter",          "env": "OPENROUTER_API_KEY"},
    {"id": "zai",        "name": "Z.AI GLM",            "env": "ZAI_API_KEY"},
    {"id": "cloudflare", "name": "Cloudflare Workers AI","env": "CLOUDFLARE_API_TOKEN"},
]

def provider_status(order=None):
    """Rotation ক্রম নিরাপদ: অজানা/duplicate id crash নয় (truth_check)।"""
    known = [p["id"] for p in PROVIDERS]
    by_id = {p["id"]: p for p in PROVIDERS}
    out = []
    for pid in tc.rotation_order(order, known):
        p = by_id[pid]
        key = os.environ.get(p["env"], "").strip().strip('"').strip("'").strip()
        extra_ok = True
        if pid == "cloudflare":
            extra_ok = bool(os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip())
        key_set = bool(key) and extra_ok
        out.append({"id": pid, "name": p["name"], "env": p["env"],
                    "key_set": key_set,
                    # সৎ: key থাকা মানেই চালু প্রমাণ নয়, আসল call-এ যাচাই হবে
                    "note": ("key আছে — আসল call-এ যাচাই হবে" if key_set
                             else "key নেই — key এলে চেষ্টা হবে")})
    return out

def _provider_order():
    return tc.rotation_order((STORE.get("settings") or {}).get("provider_order"),
                             [p["id"] for p in PROVIDERS])

def _keyed_providers(order=None):
    return [x for x in provider_status(order or _provider_order()) if x["key_set"]]

class HttpJsonError(RuntimeError):
    """HTTP error, codeসহ (key কখনো নয়) — quota/model/key আলাদা বোঝা যায়।"""
    def __init__(self, code, message=""):
        super().__init__(f"HTTP {code} {message}".strip()[:300])
        self.code = code

def _http_json(url, payload, headers, timeout=45):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "MotionKarigor/1.0", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read(2000).decode("utf-8", "ignore")
        except Exception:
            pass
        # body-তে quota/model কারণ থাকতে পারে; key থাকে না (header-এ ছিল)
        raise HttpJsonError(e.code, re.sub(r"\s+", " ", body)[:200]) from None

def call_provider(pid, prompt):
    """একটা provider ডাকো (truth_check.call_provider_fixed: key পরিষ্কার,
    সব text part, error-এ আসল কারণ)। ব্যর্থ হলে ProviderError, rotation
    পরেরটায় যাবে। Test-এ এই নামটাই monkeypatch করা যায়।"""
    return tc.call_provider_fixed(pid, prompt)

AI_PROMPT = """তুমি বাংলা motion-graphics ভিডিওর script+scene লেখক। বিষয়: {topic}
{instructions}
ধরন: {kind} ({vtype}), emotion: {emotion}, দৈর্ঘ্য প্রায় {seconds} সেকেন্ড।
STRICT GATES (একটা ভাঙলে নিজে rewrite করে তারপর উত্তর):
1) HOOK প্রথম 3 সেকেন্ডে ফলাফল/সমস্যা+সংখ্যা/Free শব্দ, সালাম/"আজকে আমরা" নিষেধ।
2) গঠন: hook -> promise+সৎ ফ্রি limit -> নম্বরসহ step (শূন্য থেকে শেষ: টুল কোথায়,
কোন বাটনে click, বাংলা ভয়েস কোথা থেকে, export কীভাবে) -> warning (আসল limit,
প্রমাণ ছাড়া "unlimited" নিষেধ) -> CTA (Subscribe/Follow+Save), শেষ লাইন hook-এ loop।
3) মাঝের step-এ rehook kicker ("আসল ট্রিক পরের ধাপে")।
4) title সর্বোচ্চ 8 শব্দ, sub 12, সহজ বাংলা+AI/Free keyword, যুক্তাক্ষর ঠিক,
রোবোটিক লাইন নিষেধ, এক scene-এ এক idea।
5) Visual বৈচিত্র্য: পরপর একই icon/layout নয়, মুখে যা স্ক্রিনে তাই।
5a) {design_rules}
5b) Voice direction (Gemini TTS-এ script-এর সাথেই যাবে): প্রতি scene-এ আলাদা emotion দাও (hook=উৎসাহী, step=বন্ধুসুলভ, বিস্ময়=অবাক, warning=সিরিয়াস, CTA=হাসিখুশি CTA); voice_line ছোট বাক্যে, সংখ্যা ও ইংরেজি নাম এমনভাবে লেখো যাতে উচ্চারণ পরিষ্কার হয়; রোবোটিক একঘেয়ে লাইন নিষেধ; script type অনুযায়ী tone ঠিক করো (মজার=বন্ধুসুলভ প্রাণবন্ত, documentary/news=গম্ভীর স্পষ্ট, গল্প=স্বাভাবিক আবেগী), voice_line-এ বিরতির জায়গায় দাঁড়ি/কমা ঠিকমতো দাও যাতে pause ও emphasis স্বাভাবিক হয়।
6) নিজে score করো /100, 90-এর নিচে হলে দুর্বল scene আগে ঠিক করো।
শুধু JSON দাও, অন্য কিছু নয়:
{{"script":"পুরো voiceover লেখা","scenes":[{{"type":"hook|point|step|warning|cta","kicker":"ছোট উপরের লেখা","title":"বড় লেখা","sub":"নিচের লেখা","seconds":3.5,"layout":"text-icon","icon":"bolt","template":"dark-neon","emotion":"উৎসাহী","voice_line":"এই scene-এ যা বলা হবে"}}]}}
৬-৯টা scene দাও।"""

def parse_ai_scenes(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("JSON পাওয়া যায়নি")
    d = json.loads(m.group(0))
    scenes = d.get("scenes") or []
    if len(scenes) < 3:
        raise ValueError("scene কম")
    clean = []
    for s in scenes[:10]:
        clean.append({
            "id": uuid.uuid4().hex[:8],
            "type": s.get("type") if s.get("type") in ("hook", "point", "step", "warning", "cta") else "point",
            "kicker": str(s.get("kicker", ""))[:60],
            "title": str(s.get("title", ""))[:90] or "শিরোনাম",
            "sub": str(s.get("sub", ""))[:140],
            "seconds": max(1.5, min(12.0, float(s.get("seconds", 3.5)))),
            "layout": s.get("layout") if s.get("layout") in LAYOUTS else "text-icon",
            "icon": s.get("icon") if s.get("icon") in ICONS else md.detect_icon(
                str(s.get("voice_line", "")) + " " + str(s.get("title", ""))),
            "template": s.get("template") if s.get("template") in TEMPLATES else None,
            "emotion": str(s.get("emotion", "বন্ধুসুলভ"))[:30],
            "voice_line": str(s.get("voice_line", s.get("title", "")))[:300],
        })
    for c in clean:  # v14: মিথ্যা দাবি code-এই বদলে সৎ লেখা
        for field in ("kicker", "title", "sub", "voice_line"):
            c[field], _h = md.sanitize_claims(c[field])
    for i in range(1, len(clean)):  # পরপর একই layout/template নয়;
        # icon-এর পরপর-একই সমস্যা sync_scenes-এর icon gate প্রমাণ দেখে ঠিক করবে
        if clean[i]["layout"] == clean[i-1]["layout"]:
            clean[i]["layout"] = next(x for x in LAYOUTS if x != clean[i]["layout"])
        if clean[i].get("template") and clean[i]["template"] == clean[i-1].get("template"):
            clean[i]["template"] = None
    return str(d.get("script", ""))[:4000], clean

def template_fallback(topic, kind, vtype, emotion, seconds):
    """AI ছাড়াই draft — limit শেষ হলেও কাজ থামবে না।"""
    per = round(max(12, seconds) / 5, 2)
    t = topic.strip() or "নতুন বিষয়"
    rows = [
        ("hook", "থামুন, এটা দেখুন!", f"{t}", "শুরু থেকে শেষ পর্যন্ত সহজ বাংলায়", "bolt"),
        # v17: fallback-এর নিজের লেখায় শক্ত দাবি (ফ্রি/টাকা) নয় — source ছাড়া
        # truth gate সেটা বাদ দিলে draft অকারণে ভাঙত। সৎ limit warning-এ থাকবে।
        ("point", "প্রথম ধাপ", "কোথা থেকে শুরু করবেন", "সহজ উপায়ে শুরু করুন", "check"),
        ("point", "দ্বিতীয় ধাপ", "ধাপে ধাপে করে দেখুন", "কোন বাটনে কী হবে, সব পরিষ্কার", "star"),
        ("point", "মনে রাখুন", "সাধারণ ভুল এড়িয়ে চলুন", "এই জায়গাটায় সবাই আটকে যায়", "shield"),
        ("cta", "এখনই শুরু করুন", "আজই নিজে চেষ্টা করুন", "ভালো লাগলে follow/subscribe করুন", "bell"),
    ]
    scenes = [{"id": uuid.uuid4().hex[:8], "type": ty, "kicker": k, "title": ti, "sub": su,
               "seconds": per, "layout": "text-icon", "icon": ic, "emotion": emotion,
               "voice_line": f"{k}। {ti}। {su}।"} for ty, k, ti, su, ic in rows]
    script = " ".join(s["voice_line"] for s in scenes)
    return script, scenes

# ---------- Store ----------
STORE_LOAD_ERROR = None
STORE_SAVE_ERROR = None

def default_store():
    return {"projects": [], "triggers": [], "queue": [], "publish_queue": [],
            "drive_queue": [], "custom_styles": [], "favorites": [],
            "used_topics": [], "assistant_log": [],
            "settings": {"provider_order": [p["id"] for p in PROVIDERS],
                         "fixed_voice": "gemini",  # v15: নির্দিষ্ট voice, চুপচাপ বদল নয়
                         "style_order": [s["id"] for s in STYLES],
                         "section_order": ["new", "projects", "editor", "voice", "triggers", "queue", "ai"]}}

def _normalize_store(d):
    base = default_store(); base.update(d)
    base["settings"] = {**default_store()["settings"],
                        **(d.get("settings") or {})}
    for k, v in default_store().items():
        if not isinstance(base.get(k), type(v)):
            base[k] = v
    return base

def load_store():
    # v15: SQLite/Postgres থেকে; পুরনো data/store.json থাকলে প্রথমবার migrate হয়
    # (storage.backend())। DB খালি হলে default। Load ব্যর্থ হলে খালি store
    # দেখানো হলেও save storage-ই আটকাবে (data overwrite নয়) + warning থাকবে।
    global STORE_LOAD_ERROR
    try:
        d = storage.backend().load()
        STORE_LOAD_ERROR = None
    except Exception as e:
        STORE_LOAD_ERROR = f"{type(e).__name__}: {e}"[:300]
        d = None
    if isinstance(d, dict):
        return _normalize_store(d)
    return default_store()

def save_store(store):
    """এক transaction-এ save। Load ব্যর্থ হলে storage save আটকায়
    (data overwrite নয়)। Version conflict হলে (অন্য instance/process
    মাঝখানে save করেছে, যেমন redeploy-এর পুরনো copy) নিরাপদ recovery:
    DB থেকে fresh store আবার load করে তার projects/queue-সহ সব নতুন
    data অক্ষত রেখে শুধু in-memory settings (fixed_voice-সহ) মিশিয়ে
    একবার retry। সফল হলে global STORE-ও fresh+merged অবস্থায় আসে,
    যাতে Cartesia-র মতো settings পছন্দ Gemini-তে ফিরে না যায়।
    Retry-ও ব্যর্থ হলে কারণ STORE_SAVE_ERROR-এ থাকে, status/bootstrap-এর
    storage warning-এ সৎভাবে দেখায়। Return True/False।"""
    global STORE, STORE_SAVE_ERROR
    try:
        storage.backend().save(store)
    except storage.StorageConflictError as conflict:
        try:
            fresh_raw = storage.backend().load()
            if not isinstance(fresh_raw, dict):
                raise storage.StorageLoadError(
                    "conflict-এর পর DB থেকে fresh store পাওয়া যায়নি")
            fresh = _normalize_store(fresh_raw)
            mem_settings = store.get("settings") \
                if isinstance(store, dict) else None
            if isinstance(mem_settings, dict) and mem_settings:
                fresh["settings"].update(copy.deepcopy(mem_settings))
            storage.backend().save(fresh)  # একবারই retry
        except (storage.StorageLoadError,
                storage.StorageConflictError) as e:
            STORE_SAVE_ERROR = f"{type(e).__name__}: {e}"[:300]
            print(f"[storage] save আটকানো: {STORE_SAVE_ERROR}",
                  file=sys.stderr)
            return False
        # global STORE in-place বদলাও: অন্য thread/closure-এর ধরে রাখা
        # reference-ও নতুন অবস্থা দেখবে; caller-এর dict-ও মেলাও।
        STORE.clear(); STORE.update(copy.deepcopy(fresh))
        if isinstance(store, dict) and store is not STORE:
            store.clear(); store.update(copy.deepcopy(fresh))
        print(f"[storage] conflict recovery সফল: {conflict}",
              file=sys.stderr)
    except storage.StorageLoadError as e:
        STORE_SAVE_ERROR = f"{type(e).__name__}: {e}"[:300]
        print(f"[storage] save আটকানো: {STORE_SAVE_ERROR}", file=sys.stderr)
        return False
    STORE_SAVE_ERROR = None
    return True

def sync_voice_metadata():
    """Voice sample metadata (manifest + slot অবস্থা) DB-তে রাখো; audio
    file disk-এই থাকে। ব্যর্থ হলেও মূল কাজ থামবে না।"""
    try:
        manifest = vd.read_manifest(VOICE_DIR) if VOICE_DIR.exists() else None
        storage.backend().save_voice_metadata(manifest, clone_status())
    except Exception:
        pass

def restore_voice_metadata():
    """Restart-এর পর manifest.json হারালে DB থেকে ফিরিয়ে আনো।"""
    try:
        if VOICE_DIR.exists() and (VOICE_DIR / "manifest.json").exists():
            return
        meta = storage.backend().load_voice_metadata()
        if meta and meta.get("manifest"):
            VOICE_DIR.mkdir(parents=True, exist_ok=True)
            (VOICE_DIR / "manifest.json").write_text(
                json.dumps(meta["manifest"], ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass

STORE = load_store()
restore_voice_metadata()

# ---------- v10 editable instructions: default backend-এ, Settings থেকে যোগ/বদল ----------
# Override store-এ থাকে (settings.instruction_overrides / custom_instructions);
# AI prompt সবসময় effective version পায়। Reset করলে default ফিরে আসে।
def _instr_store():
    st = STORE["settings"]
    st.setdefault("instruction_overrides", {})
    st.setdefault("custom_instructions", [])
    return st
def effective_stages():
    st = _instr_store(); out = []
    for sid in ins.STAGE_ORDER:
        base = dict(ins.STAGES[sid]); ov = st["instruction_overrides"].get(sid) or {}
        if ov.get("goal"): base["goal"] = str(ov["goal"])[:500]
        if isinstance(ov.get("rules"), list) and ov["rules"]:
            base["rules"] = [str(x)[:500] for x in ov["rules"] if str(x).strip()][:40]
        extra = [c["text"] for c in st["custom_instructions"]
                 if c.get("stage") in (sid, "all") and c.get("enabled", True)]
        out.append({"id": sid, **base, "extra_rules": extra,
                    "edited": bool(ov), "custom_count": len(extra)})
    return out
def effective_prompt_block(stage_ids):
    eff = {x["id"]: x for x in effective_stages()}; out = []
    for sid in stage_ids:
        st = eff[sid]
        out.append(f"[{st['title']}] লক্ষ্য: {st['goal']}")
        out += [f"- {r}" for r in st["rules"]]
        out += [f"- (তাহসানের যোগ করা নিয়ম) {r}" for r in st["extra_rules"]]
        out.append("Gate (সব হ্যাঁ হতে হবে): " + " ".join(st["gate"]))
        out.append("ব্যর্থ হলে: " + st["fail"])
    return "\n".join(out)
def save_instruction_edit(stage_id, rules=None, goal=None, reset=False):
    if stage_id not in ins.STAGES: raise ValueError("stage নেই")
    st = _instr_store()
    if reset:
        st["instruction_overrides"].pop(stage_id, None)
    else:
        ov = st["instruction_overrides"].setdefault(stage_id, {})
        if rules is not None:
            ov["rules"] = [str(x).strip()[:500] for x in rules if str(x).strip()][:40]
        if goal is not None: ov["goal"] = str(goal).strip()[:500]
    with LOCK: save_store(STORE)
    return next(x for x in effective_stages() if x["id"] == stage_id)
def add_custom_instruction(text, stage_id="all"):
    text = str(text).strip()[:500]
    if not text: raise ValueError("লেখা খালি")
    if stage_id not in ins.STAGES and stage_id != "all": raise ValueError("stage নেই")
    item = {"id": uuid.uuid4().hex[:8], "stage": stage_id, "text": text,
            "enabled": True, "created": now_str()}
    _instr_store()["custom_instructions"].append(item)
    with LOCK: save_store(STORE)
    return item

def now_str():
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M")

def _source_records(sources=None, research=None, topic_info=None):
    """Truth gate-এর source তালিকা: RSS/trending link + research evidence link।
    Return [{"url","title","snippet"}] (duplicate ছাড়া, শুধু http/https)।"""
    out, seen = [], set()
    def take(v, title="", snippet=""):
        if isinstance(v, str):
            v = v.strip()
            if v.startswith(("http://", "https://")) and v not in seen:
                seen.add(v); out.append({"url": v, "title": title, "snippet": snippet})
        elif isinstance(v, (list, tuple)):
            for x in v:
                take(x, title, snippet)
        elif isinstance(v, dict):
            take(v.get("url") or v.get("link") or v.get("href"),
                 str(v.get("title") or title), str(v.get("snippet") or v.get("text") or snippet))
            for k in ("urls", "links", "evidence_links", "evidence"):
                take(v.get(k), title, snippet)
    take(sources)
    if isinstance(research, dict):
        take(research.get("evidence"))
        for k in ("url", "link", "urls", "links", "evidence_links"):
            take(research.get(k))
    if isinstance(topic_info, dict):
        take(topic_info.get("url") or topic_info.get("link"))
        take(topic_info.get("evidence_links"))
        take(topic_info.get("evidence"))
        if isinstance(topic_info.get("research"), dict):
            take(topic_info["research"].get("evidence"))
    return out

def _apply_truth_gate(script, scenes, sources=None, draft_provider=None,
                      allow_rewrite=True, use_ai_verify=True, fetcher=None):
    """v17 script truth gate: source link খুলে claim যাচাই, দ্বিতীয় AI
    (rotation-এর পরের keyed provider) verify, unverified claim AI rewrite
    সর্বোচ্চ ২বার, তারপর বাক্য বাদ। Source না থাকলে শক্ত claim বাদ যাবে —
    সেটাই সৎ আচরণ। Code-এর বাধ্যতামূলক সৎ-limit warning gate-এর পর
    repair দিয়ে ফিরে আসে (ওটা বাইরের তথ্য-দাবি নয়, disclaimer)।"""
    records = _source_records(sources)
    keyed = [x["id"] for x in _keyed_providers()]
    others = [pid for pid in keyed if pid != draft_provider]
    ai_pid = others[0] if (use_ai_verify and others) else None
    rewrite_pid = None
    if allow_rewrite:
        rewrite_pid = ai_pid or (draft_provider if draft_provider in keyed else None)
    verify_calls = {"n": 0}
    def ai_verify(prompt):
        verify_calls["n"] += 1
        if verify_calls["n"] > 6:  # quota বাঁচাতে: বাকি claim link/content মিলেই
            return '{"verdict":"unclear","reason":"second-AI যাচাই সীমা (quota) শেষ"}'
        return call_provider(ai_pid, prompt)
    def rewrite(cur_script, cur_scenes, unverified, attempt):
        bad = "\n".join(f"- {r['text']} (কারণ: {r.get('reason')})" for r in unverified)
        src = "\n".join(f"- {r['url']}" for r in records) or "(কোনো source নেই)"
        raw = call_provider(rewrite_pid,
            "তুমি কঠোর বাংলা ভিডিও সম্পাদক। নিচের draft-এর unverified দাবিগুলো "
            "source দিয়ে প্রমাণিত নয়। সেগুলো বাদ দাও অথবা প্রমাণ ছাড়া চলবে এমন "
            "নিরপেক্ষ কথায় বদলাও; নতুন কোনো সংখ্যা/দাম/ফ্রি-limit/তারিখ/feature "
            "দাবি যোগ করবে না। গঠন (hook/warning/CTA) আর scene সংখ্যা একই রাখো। "
            "শুধু একই JSON আকারে উত্তর দাও, অন্য কিছু নয়।\n"
            f"Unverified দাবি:\n{bad}\nSource:\n{src}\nDraft:\n"
            + json.dumps({"script": cur_script, "scenes": cur_scenes},
                         ensure_ascii=False)[:7000])
        return parse_ai_scenes(raw)
    result = tc.truth_gate(
        script, scenes, sources=records, fetcher=fetcher,
        ai_verify=ai_verify if ai_pid else None,
        rewrite=rewrite if rewrite_pid else None, max_rewrites=2)
    scenes2 = repair_scenes(result["scenes"])
    script2 = str(result["script"] or "").strip()
    if md.HONEST_LIMIT_LINE not in script2:
        script2 = (script2 + " " + md.HONEST_LIMIT_LINE).strip()
    record = {
        "summary": result["summary"], "claims": result["claims"],
        "history": result["history"], "dropped": result["dropped"],
        "rewrites_used": result["rewrites_used"],
        "passed_without_drop": result["passed_without_drop"],
        "sources": [r["url"] for r in records],
        "ai_verify_provider": ai_pid, "rewrite_provider": rewrite_pid,
        "note": ("source link খুলে claim যাচাই হয়েছে; unverified দাবি rewrite/"
                 "বাদ গেছে। সৎ-limit warning code-এর disclaimer, বাইরের দাবি নয়।"
                 if records else
                 "কোনো source link ছিল না — শক্ত দাবি (সংখ্যা/দাম/ফ্রি-limit/"
                 "তারিখ/feature) বাদ গেছে, অনুমান করে রাখা হয়নি।"),
    }
    return script2, scenes2, record

def generate_with_truth(topic, kind, vtype, emotion, seconds, sources=None,
                        research=None, topic_info=None, fetcher=None):
    """Rotation: ক্রম অনুযায়ী AI চেষ্টা, দ্বিতীয় AI critique, তারপর truth
    gate; সব ব্যর্থ হলে template fallback + retry queue নোট।"""
    attempts = []
    src_records = _source_records(sources, research, topic_info)
    prompt = AI_PROMPT.format(topic=topic, kind=kind, vtype=vtype, emotion=emotion, seconds=seconds,
        design_rules=md.DESIGN_PROMPT_RULES,
        # v17: voice + schedule stage-সহ সব ৮ stage-ই generate prompt-এ যাবে
        instructions=effective_prompt_block(ins.STAGE_ORDER))
    if src_records:
        prompt += ("\nSource link (দাবি করলে এগুলোর বাইরে নয়; link-এ না থাকলে "
                   "সংখ্যা/দাম/ফ্রি-limit দাবি করবে না):\n"
                   + "\n".join(f"- {r['url']}" for r in src_records))
    for st in provider_status(_provider_order()):
        if not st["key_set"]:
            attempts.append({"provider": st["id"], "result": "key নেই, বাদ"})
            continue
        try:
            raw = call_provider(st["id"], prompt)
            script, scenes = parse_ai_scenes(raw)
            attempts.append({"provider": st["id"], "result": "draft সফল"})
            # v10 debate: পরের keyed AI critique+rewrite; গৃহীত না হলে সৎ লেখা
            others = [x for x in _keyed_providers() if x["id"] != st["id"]]
            if others:
                try:
                    crit = call_provider(others[0]["id"],
                        "তুমি কঠোর বাংলা ভিডিও সম্পাদক। নিচের draft-কে instruction অনুযায়ী যাচাই করে "
                        "দুর্বল scene ঠিক করে একই JSON আকারে শুধু উন্নত version দাও, অন্য কিছু নয়।\n"
                        + effective_prompt_block(ins.STAGE_ORDER)
                        + "\nDraft:\n" + raw[:6000])
                    script2, scenes2 = parse_ai_scenes(crit)
                    before = quality_gate(repair_scenes(copy.deepcopy(scenes)))["score"]
                    after = quality_gate(repair_scenes(scenes2))["score"]
                    if after > before:
                        script, scenes = script2, scenes2
                        attempts.append({"provider": others[0]["id"],
                            "result": f"critique গৃহীত (debate, score {before}->{after})"})
                    else:
                        attempts.append({"provider": others[0]["id"],
                            "result": f"critique গৃহীত হয়নি (score {before}->{after}), আগের draft রাখা"})
                except Exception as e:
                    attempts.append({"provider": others[0]["id"],
                                     "result": f"critique ব্যর্থ, draft রাখা: {e}"[:240]})
            script, scenes, truth = _apply_truth_gate(
                script, repair_scenes(scenes), src_records,
                draft_provider=st["id"], fetcher=fetcher)
            return {"script": script, "scenes": scenes, "used": st["id"],
                    "attempts": attempts, "fallback": False, "truth": truth}
        except Exception as e:  # limit/error — সৎ কারণসহ পরের AI
            attempts.append({"provider": st["id"], "result": f"ব্যর্থ/limit: {e}"[:240]})
    script, scenes = template_fallback(topic, kind, vtype, emotion, seconds)
    # fallback-এ AI rewrite নয় (AI-ই নেই/ব্যর্থ); শক্ত দাবি বাদ, গঠন অটুট
    script, scenes, truth = _apply_truth_gate(
        script, repair_scenes(scenes), src_records, draft_provider=None,
        allow_rewrite=False, use_ai_verify=False, fetcher=fetcher)
    return {"script": script, "scenes": scenes, "used": "template-fallback",
            "attempts": attempts, "fallback": True, "truth": truth}

def generate(topic, kind, vtype, emotion, seconds, sources=None, research=None,
             topic_info=None, fetcher=None):
    out = generate_with_truth(topic, kind, vtype, emotion, seconds,
                              sources=sources, research=research,
                              topic_info=topic_info, fetcher=fetcher)
    return out["script"], out["scenes"], out["used"], out["attempts"], out["fallback"]


# ---------- AI auto style বাছাই (হাতে বাছার option নেই — তাহসানের সিদ্ধান্ত) ----------
_STYLE_KEYWORDS = {
 "Promo": ["অফার","ছাড়","ঈদ","বিক্রি","দাম","offer","sale","discount","eid","price","কিনুন"],
 "News": ["খবর","আপডেট","ব্রেকিং","news","update","ঘোষণা","সতর্ক"],
 "Education": ["শিখুন","শেখা","কোর্স","পরীক্ষা","tutorial","learn","course","কীভাবে","ধাপ"],
 "Cartoon": ["গল্প","কার্টুন","story","cartoon","বন্ধু","রূপকথা"],
 "Documentary": ["ইতিহাস","তথ্য","documentary","বিজ্ঞান","মানচিত্র","জীবনী"],
 "Tech/AI": ["ai","টেক","অ্যাপ","সফটওয়্যার","chatgpt","gemini","claude","মোবাইল","ফোন","phone"],
 "Social": ["রিল","শর্ট","viral","reel","shorts","মজা","top","সেরা"],
 "Business": ["ব্যবসা","অফিস","রেস্টুরেন্ট","বাড়ি","ভ্রমণ","fitness","fashion","business"],
}
_VTYPE_CAT = {"tutorial":"Education","news":"News","list":"Social","documentary":"Documentary",
 "phone-review":"Tech/AI","advertising":"Promo","story":"Cartoon"}
_EMOTION_CAT = {"উৎসাহী":"Promo","বন্ধুসুলভ":"Education","অবাক":"Social",
 "সিরিয়াস":"News","হাসিখুশি CTA":"Social"}

def choose_style(topic, kind="motion", vtype="tutorial", emotion="উৎসাহী"):
    """বিষয়/type/emotion দেখে AI নিজে style বাছে; একই বিষয়ে একই ফল (deterministic)।"""
    text = (topic or "").lower(); scores = {}
    for cat, words in _STYLE_KEYWORDS.items():
        scores[cat] = sum(3 for w in words if w in text)
    if kind == "cartoon": scores["Cartoon"] = scores.get("Cartoon",0) + 6
    scores[_VTYPE_CAT.get(vtype,"Tech/AI")] = scores.get(_VTYPE_CAT.get(vtype,"Tech/AI"),0) + 2
    scores[_EMOTION_CAT.get(emotion,"Social")] = scores.get(_EMOTION_CAT.get(emotion,"Social"),0) + 1
    best_cat = max(scores, key=lambda c: scores[c])
    pool = [st for st in STYLES if st["category"] == best_cat]
    # বিষয়ের hash দিয়ে category-র ভিতরে নির্দিষ্ট style (প্রতিটা ভিডিওতে আলাদা হতে পারে)
    idx = sum(ord(c)*(i+7) for i,c in enumerate(text)) % len(pool)
    chosen = pool[idx]
    reason = f"AI বেছেছে: বিষয়/type({vtype})/emotion({emotion}) দেখে {best_cat} category"
    return chosen, reason

# ---------- Duration options + audio-script-icon/image/movement sync (A-Z auto) ----------
DURATION_OPTIONS = [15, 30, 45, 60, 240, 300, 600, 1200]  # সেকেন্ড; 240=4মি 300=5মি 600=10মি 1200=20মি
_ICON_KEYWORDS = md.ICON_KEYWORDS  # v14: ৪৫ icon-এর keyword
_MOVEMENTS = ["zoom-in", "pan-left", "pop", "pan-right", "zoom-out", "slide-up"]
def _icon_for(text, fallback="bolt"):
    return md.detect_icon(text, fallback)
def sync_scenes(scenes, topic="", vtype="tutorial", kind="motion"):
    """প্রতিটা scene-এ start/end, subtitle, icon, image keyword, movement —
    voice_line-এর সাথে sync। শেষে icon gate: বিষয়ের keyword প্রমাণ ছাড়া
    ভুল icon render হবে না (next_icon ঘূর্ণন নয়)।"""
    t = 0.0
    for i, s in enumerate(scenes):
        line = str(s.get("voice_line") or s.get("title") or "")
        s["icon"] = ("warning" if s.get("type") == "warning" else
                     _icon_for(line + " " + str(s.get("title", "")), s.get("icon", "bolt")))
        # image: নিজের generated visual-এর keyword (placeholder নয়, render-এ gradient+icon দিয়ে তৈরি)
        s["image_keyword"] = (topic + " " + str(s.get("title", ""))).strip()[:80]
        s["image_source"] = "own-generated"
        # layout বৈচিত্র্য: chart/phone/text ঘুরিয়ে, পরপর একই নয়
        s["layout"] = ("phone" if s["icon"] == "phone" else
                       "chart" if s["icon"] in ("chart", "money", "target") else
                       "text" if i % 5 == 4 and s.get("type") in ("point", "step") else
                       "text-image" if i % 3 == 1 else "text-icon")
        if i and s["layout"] == scenes[i-1].get("layout"):
            s["layout"] = "text-icon" if s["layout"] != "text-icon" else "text-image"
        s["movement"] = _MOVEMENTS[i % len(_MOVEMENTS)]
        # v10: voice_line-এর প্রতিটা বিষয় auto-detect -> visual cue (সময় ভাগসহ)
        cues = [{"word": hit, "icon": icon,
                 "visual": f"{hit} বলার সময় {icon} icon বড় করে দেখাও"}
                for icon, hit in md.detect_icons(line)[:4]]
        if not cues:
            cues = [{"word": str(s.get("title", ""))[:30], "icon": s["icon"],
                     "visual": "title-এর বিষয় iconসহ দেখাও"}]
        dur = float(s["seconds"])
        for j, c in enumerate(cues):
            c["at"] = round(dur * j / len(cues), 2)
            c["until"] = round(dur * (j + 1) / len(cues), 2)
        s["visual_cues"] = cues
        s["detected_items"] = [c["word"] for c in cues]
        s["start"] = round(t, 3); t += float(s["seconds"]); s["end"] = round(t, 3)
        s["subtitle"] = line
    # v14 template: scene type/বিষয় অনুযায়ী app নিজে বাছে, পরপর একই নয়
    for s, tid in zip(scenes, md.choose_templates(scenes, vtype, kind, topic)):
        s["template"] = tid
    # v17 icon gate (শেষ দেয়াল): প্রমাণহীন/ভুল icon বদলে সঠিক/নিরপেক্ষ,
    # সিদ্ধান্ত scene["icon_gate"]-এ record থাকে।
    md.apply_icon_gate(scenes, topic=topic)
    return scenes

_CHAPTER_BEATS = ["কেন এটা দরকার", "কোথা থেকে শুরু", "প্রথম সেটআপ", "আসল কাজের ধাপ",
 "উদাহরণ দিয়ে দেখুন", "সাধারণ ভুল", "ভালো ফল পাওয়ার ট্রিক", "নিজে যাচাই করুন"]
MAX_CHAPTER_AI_CALLS = 8  # quota সুরক্ষা: এর বেশি chapter AI call এক project-এ নয়

def _chapter_ai_scenes(topic, chapter_no, beats, need, emotion, vtype, kind,
                       used_lines, exhausted, sources):
    """এক chapter-এর আলাদা AI generation চেষ্টা। সফল হলে (scenes, provider),
    না হলে (None, কারণ)। Quota-তে ব্যর্থ provider বাকি chapter-এ আর ডাকা
    হয় না (exhausted set)। একই voice_line repeat হলে সেই scene বাদ।"""
    keyed = [x["id"] for x in _keyed_providers() if x["id"] not in exhausted]
    if not keyed:
        return None, "AI key নেই/সব provider quota-তে আটকা"
    src_note = ""
    if sources:
        src_note = ("\nSource link (এর বাইরে সংখ্যা/দাম/ফ্রি-limit দাবি নয়):\n"
                    + "\n".join(f"- {r['url']}" for r in sources))
    prompt = (
        f"তুমি বাংলা motion-graphics ভিডিওর script+scene লেখক। বিষয়: {topic}\n"
        f"এটা লম্বা ভিডিওর chapter {chapter_no}। এই chapter-এর beat ক্রম: "
        + " -> ".join(beats) + f"\nঠিক {need}টা scene দাও, প্রতি beat-এ একটা। "
        "প্রতি scene-এর voice_line সম্পূর্ণ আলাদা হবে, আগের chapter-এর লাইন "
        "repeat নয়, একই লাইন ঘুরিয়ে নয়। সহজ বাংলা, title সর্বোচ্চ ৮ শব্দ, "
        "sub ১২ শব্দ। প্রমাণ ছাড়া সংখ্যা/দাম/'১০০% ফ্রি'/unlimited দাবি নিষেধ; "
        "যে বাটন/ধাপ নিশ্চিত জানো না বানিয়ে লিখবে না।\n"
        + effective_prompt_block(["viral_script", "audio_script_clone", "voice",
                                  "scene_icon_sync", "quality_gates"])
        + "\n" + md.DESIGN_PROMPT_RULES + src_note
        + '\nশুধু JSON দাও: {"script":"...","scenes":[{"type":"point|step|warning",'
          '"kicker":"...","title":"...","sub":"...","seconds":8,'
          '"layout":"text-icon","icon":"bolt","template":"dark-neon",'
          f'"emotion":"{emotion}","voice_line":"..."}}]}}')
    errors = []
    for pid in keyed:
        try:
            _script, scenes = parse_ai_scenes(call_provider(pid, prompt))
        except Exception as e:
            errors.append(f"{pid}: {e}"[:160])
            if qe.classify_error(e) == "hard":
                exhausted.add(pid)  # quota/login: বাকি chapter-এ আর পোড়ানো নয়
            continue
        fresh = []
        for sc in scenes:
            key = re.sub(r"\s+", " ", str(sc.get("voice_line", "")).strip().lower())
            if not key or key in used_lines:
                continue  # একই voice_line বারবার নয়
            used_lines.add(key)
            fresh.append(sc)
        if len(fresh) >= max(2, need // 2):
            return fresh[:need], pid
        errors.append(f"{pid}: আলাদা scene কম ({len(fresh)}/{need})")
    return None, "; ".join(errors) or "AI chapter হয়নি"

def expand_to_duration(scenes, topic, seconds, emotion="উৎসাহী", vtype="tutorial",
                       kind="motion", sources=None, return_info=False):
    """Long video: chapter ধরে আলাদা AI generation চেষ্টা; AI না থাকলে/ব্যর্থ
    হলে সৎভাবে কম scene (base scene-ই লম্বা করে target মেলানো) + সতর্কতা।
    একই voice_line ঘুরিয়ে বাড়ানো হয় না।"""
    seconds = int(seconds)
    info = {"target_seconds": seconds, "ai_chapters": 0, "ai_providers": [],
            "warnings": [], "truth": None}
    if seconds <= 60:
        total = sum(s["seconds"] for s in scenes) or 1
        for s in scenes:
            s["seconds"] = round(max(1.5, s["seconds"] * seconds / total), 2)
        out = sync_scenes(repair_scenes(scenes), topic, vtype, kind)
        info.update(actual_seconds=round(sum(x["seconds"] for x in out), 1),
                    scene_count=len(out))
        return (out, info) if return_info else out
    per_scene = 8.0
    n_target = max(12, round(seconds / per_scene))
    hook = dict(scenes[0]); cta = dict(scenes[-1])
    used_lines = {re.sub(r"\s+", " ", str(x.get("voice_line", "")).strip().lower())
                  for x in (hook, cta)}
    middle, exhausted = [], set()
    src_records = _source_records(sources)
    chapter_no = 0
    while len(middle) + 2 < n_target and chapter_no < MAX_CHAPTER_AI_CALLS:
        chapter_no += 1
        need = min(len(_CHAPTER_BEATS), n_target - 2 - len(middle))
        if need < 3:
            break
        beats = [_CHAPTER_BEATS[(chapter_no - 1 + i) % len(_CHAPTER_BEATS)]
                 for i in range(need)]
        got, how = _chapter_ai_scenes(topic, chapter_no, beats, need, emotion,
                                      vtype, kind, used_lines, exhausted,
                                      src_records)
        if not got:
            info["warnings"].append(
                f"Chapter {chapter_no} AI generation হয়নি: {how}")
            break
        info["ai_chapters"] += 1
        if how not in info["ai_providers"]:
            info["ai_providers"].append(how)
        middle.extend(got)
    if middle:
        # chapter scene-এর শক্ত দাবিও truth gate পার হবে (rewrite ছাড়া:
        # quota বাঁচাতে unverified বাক্য সরাসরি বাদ)
        _s, middle, truth = _apply_truth_gate(
            " ".join(x["voice_line"] for x in middle), middle, src_records,
            draft_provider=info["ai_providers"][0] if info["ai_providers"] else None,
            allow_rewrite=False)
        info["truth"] = truth
        out = [hook] + middle + [cta]
    else:
        out = [dict(x) for x in scenes]
        info["warnings"].append(
            "AI chapter generation পাওয়া যায়নি — একই লাইন ঘুরিয়ে scene "
            "বাড়ানো হয়নি; কম scene-ই লম্বা করে target সময় মেলানো হয়েছে, "
            "voice-এর পর বিরতি বেশি থাকতে পারে। AI key/quota এলে আবার "
            "বানালে chapter ধরে আলাদা scene আসবে।")
    if len(out) < n_target and middle:
        info["warnings"].append(
            f"Target {n_target} scene-এর বদলে {len(out)} scene হয়েছে "
            "(AI chapter সীমা/quota) — scene লম্বা করে সময় মেলানো হয়েছে।")
    # মোট সময় target-এ মেলাও (scene কম হলে প্রতি scene লম্বা, সতর্কতাসহ)
    total = sum(float(x["seconds"]) for x in out) or 1
    for x in out:
        x["seconds"] = round(max(2.0, float(x["seconds"]) * seconds / total), 2)
    out = sync_scenes(repair_scenes(out), topic, vtype, kind)
    info.update(actual_seconds=round(sum(x["seconds"] for x in out), 1),
                scene_count=len(out), target_scene_count=n_target)
    return (out, info) if return_info else out

def render_estimate(seconds, size="9:16"):
    """সৎ render হিসাব: builtin renderer 540x960/24fps (1080p নয়), free
    CPU-তে ধীর; লম্বা ভিডিও chunk ধরে render হয়।"""
    seconds = int(seconds)
    lo, hi = seconds * 2, seconds * 6
    chunks = max(1, (seconds + 299) // 300)
    res = RENDER_SIZES.get(size, RENDER_SIZES["9:16"])
    return {"video_seconds": seconds, "size": size,
        "resolution": res, "fps": 24,
        "estimate_minutes": [round(lo/60), round(hi/60)], "chunks_5min": chunks,
        "note": (f"Render হবে {res[0]}x{res[1]} (1080p নয়), 24fps। "
                 + ("Short render কয়েক মিনিটে হবে।" if seconds <= 60 else
                 f"লম্বা ভিডিও free CPU-তে আনুমানিক {round(lo/60)}-{round(hi/60)} মিনিট "
                 f"render লাগতে পারে; {chunks}টা ৫-মিনিটের chunk-এ ভাগ করে "
                 "render হবে, একটানা নয়।"))}

def _normalize_colors(style, defaults=None):
    """Style-এর রং validate/normalize: '#rgb'/নাম/tuple -> '#rrggbb'।
    অবৈধ হলে ValueError (নীরবে কালো নয়)।"""
    defaults = defaults or {"bg": "#111111", "bg2": "#222222",
                            "text": "#ffffff", "accent": "#ffd400"}
    out = {}
    for field in ("bg", "bg2", "text", "accent"):
        raw = (style or {}).get(field, defaults[field])
        rgb = md.parse_color(raw)
        if rgb is None:
            raise ValueError(f"style-এর {field} রং ঠিক নয়: {raw!r} "
                             "(যেমন #112233 দাও)")
        out[field] = md.color_hex(rgb)
    return out

def _custom_style_by_id(style_id):
    return next((x for x in STORE.get("custom_styles", [])
                 if x.get("id") == style_id), None)

def resolve_style(style_param, topic="", kind="motion", vtype="tutorial",
                  emotion="উৎসাহী"):
    """Style parameter মানো: 'auto'/খালি হলে AI বাছে; 'favorite' হলে
    favorite তালিকার প্রথমটা; custom style id / ৭২ style-এর id হলে সেটাই।
    অজানা id হলে crash নয়, AI বেছে কারণ লিখে দেয়।
    Return (style_dict, reason, custom_style_or_None)।"""
    sid = str(style_param or "auto").strip()
    if sid in ("", "auto", "ai"):
        st, reason = choose_style(topic, kind, vtype, emotion)
        return dict(st), reason, None
    if sid in ("favorite", "favorites", "প্রিয়"):
        for fav in STORE.get("favorites", []):
            st, reason, custom = resolve_style(fav, topic, kind, vtype, emotion)
            if "অজানা" not in reason:
                return st, f"favorite থেকে বাছা: {st.get('name', fav)}", custom
        st, reason = choose_style(topic, kind, vtype, emotion)
        return dict(st), "favorite তালিকা খালি/অবৈধ — " + reason, None
    custom = _custom_style_by_id(sid)
    if custom:
        st = dict(custom)
        st.update(_normalize_colors(st))
        return st, f"নিজের custom style বাছা হয়েছে: {st.get('name', sid)}", dict(st)
    if sid in STYLE_BY_ID:
        st = dict(STYLE_BY_ID[sid])
        return st, f"বাছা style ব্যবহার হয়েছে: {st['name']} ({st['category']})", None
    st, reason = choose_style(topic, kind, vtype, emotion)
    return dict(st), f"অজানা style {sid!r} বাদ — " + reason, None

def build_prompt_pack(topic, scenes, packaging=None):
    """আসল ready prompt pack: প্রতি scene-এর copy-paste prompt। Packaging-এ
    'ready prompt pack' দাবি থাকলে এটা project-এ সত্যিই থাকবে।"""
    prompts = []
    for i, sc in enumerate(scenes or []):
        prompts.append({
            "scene_id": sc.get("id"), "scene_index": i,
            "title": sc.get("title", ""),
            "prompt": (f"Motion graphics scene, বিষয়: {topic}. "
                       f"Title: {sc.get('title','')}. Sub: {sc.get('sub','')}. "
                       f"Voice line: {sc.get('voice_line','')}. "
                       f"Icon: {sc.get('icon','bolt')}, layout: {sc.get('layout','text-icon')}, "
                       f"template: {sc.get('template','dark-neon')}, "
                       f"movement: {sc.get('movement','zoom-in')}, "
                       f"emotion: {sc.get('emotion','বন্ধুসুলভ')}. "
                       "সহজ বাংলা, বড় পড়া-যায় এমন লেখা, পরপর একই icon/layout নয়, "
                       "প্রমাণ ছাড়া ফ্রি/unlimited দাবি নয়।")})
    copy_text = "\n\n".join(
        f"Scene {x['scene_index'] + 1} — {x['title']}\n{x['prompt']}"
        for x in prompts)
    return {"ready": True, "count": len(prompts), "prompts": prompts,
            "copy_text": copy_text,
            "note": "প্রতি scene-এর ready prompt; copy করে যেকোনো AI-তে বসানো যাবে।"}

def create_project(topic, kind="motion", vtype="tutorial", size="9:16", style="auto",
                   emotion="উৎসাহী", seconds=30, source="manual", voice_style="auto",
                   sources=None, topic_info=None, research=None, fetcher=None):
    seconds = int(seconds) if int(seconds) in DURATION_OPTIONS else min(DURATION_OPTIONS, key=lambda x: abs(x-int(seconds)))
    src_records = _source_records(sources, research, topic_info)
    gen = generate_with_truth(topic, kind, vtype, emotion, seconds,
                              sources=src_records, fetcher=fetcher)
    script, scenes, used, attempts, fallback = (gen["script"], gen["scenes"],
        gen["used"], gen["attempts"], gen["fallback"])
    scenes, duration_info = expand_to_duration(
        scenes, topic, seconds, emotion, vtype, kind,
        sources=src_records, return_info=True)
    script = " ".join(s["voice_line"] for s in scenes)
    st, style_reason, custom_style = resolve_style(style, topic, kind, vtype, emotion)
    size = size if size in SIZES else "9:16"
    research = research or (topic_info or {}).get("research") or \
        ins.research_score(topic, source)
    if src_records and isinstance(research, dict):
        research = copy.deepcopy(research)
        ev = research.setdefault("evidence", {})
        ev["links"] = [r["url"] for r in src_records]
    packaging = ins.packaging_for(topic, scenes, seconds, vtype)
    prompt_pack = build_prompt_pack(topic, scenes, packaging)
    packaging["prompt_pack_ready"] = True
    packaging["prompt_pack_count"] = prompt_pack["count"]
    proj = {
        "id": uuid.uuid4().hex[:10], "topic": topic, "kind": kind, "video_type": vtype,
        "size": size, "style": st["id"], "style_reason": style_reason, "emotion": emotion,
        "script": script, "scenes": scenes, "stage": "scene",
        "colors": _normalize_colors(st),
        "voice": VOICES[0], "voice_style": voice_style if voice_style in vd.VOICE_STYLES else "auto",
        "music": st.get("music_suggestion", MUSICS[0]), "music_volume": 30,
        "logo": {"text": "", "image": "", "corner": "top-right", "size": 64},
        "ai_used": used, "ai_attempts": attempts, "source": source,
        "research": research, "packaging": packaging, "prompt_pack": prompt_pack,
        "truth": gen["truth"],
        "topic_gate": (topic_info or {}).get("topic_gate"),
        "sources": [r["url"] for r in src_records],
        "duration_plan": duration_info,
        "instruction_stages": ins.STAGE_ORDER, "quality": quality_gate(scenes),
        "duration_seconds": seconds, "total_seconds": round(sum(x["seconds"] for x in scenes), 1),
        "render_estimate": render_estimate(seconds, size),
        "created": now_str(), "updated": now_str(),
    }
    if custom_style:
        proj["custom_style"] = custom_style
    if duration_info.get("truth"):
        proj["truth_chapters"] = duration_info["truth"]
    if kind == "cartoon":
        proj["cartoon"] = cartoon_plan(topic, scenes)
    vd.direct_project(proj)  # v9: প্রতিটা scene-এ emotion/pronunciation direction
    proj["quality"] = quality_gate(scenes, proj["research"], proj["packaging"],
                                   audio_score=proj["voice_direction"]["score"])
    with LOCK:
        STORE["projects"].insert(0, proj)
        if fallback:
            _enqueue_queue_item({
                "id": uuid.uuid4().hex[:8], "kind": "ai-retry",
                "project_id": proj["id"], "topic": topic,
                "status": "অপেক্ষা — AI limit/key এলে আবার চেষ্টা হবে",
                "created": now_str(), **qe.new_item_fields()}, project=proj)
        save_store(STORE)
    return proj


def cartoon_plan(topic, scenes):
    """2.5D cartoon: দুই চরিত্রের সংলাপ, আলাদা voice, background, parallax, camera।"""
    chars = [CHARACTERS[0], CHARACTERS[1]]
    dialogue = []
    for i, s in enumerate(scenes):
        ch = chars[i % 2]
        dialogue.append({"scene_id": s["id"], "character": ch["id"], "character_name": ch["name"],
            "voice": ch["voice"], "line": s.get("voice_line") or s["title"],
            "pose": ch["poses"][i % len(ch["poses"])], "mouth_states": MOUTH_STATES,
            "camera": ["পুরো দৃশ্য", "কাছ থেকে মুখ", "দুজনের মাঝামাঝি"][i % 3]})
        s["character"] = ch["id"]; s["speaker"] = ch["name"]
    return {"characters": [c["id"] for c in chars], "background": "gram",
            "daypart": "দিন", "parallax": {"far": 0.3, "mid": 0.6, "near": 1.0},
            "dialogue": dialogue,
            "story_arc": ["শুরু (সমস্যা)", "মাঝখান (কথোপকথন)", "শেষ (শিক্ষা/মজার মোড়)"]}

def duplicate_project(proj):
    """কপি: নতুন id, render/audio/drive record ছাড়া (অন্যের MP4 share নয়),
    stage আবার scene — নিজে render/quality pass করে তবেই approve।"""
    q = copy.deepcopy(proj)
    q["id"] = uuid.uuid4().hex[:10]
    q["topic"] = str(q.get("topic", "")) + " (কপি)"
    q["created"] = q["updated"] = now_str()
    q["duplicated_from"] = proj["id"]
    for k in ("render", "audio", "drive_sync", "thumbnail"):
        q.pop(k, None)
    q["render_stale"] = True
    q["stage"] = "scene"
    with LOCK:
        STORE["projects"].insert(0, q)
        save_store(STORE)
    return q

def clone_status():
    """Slot অবস্থা manifest + আসল file মিলিয়ে (vd.manifest_status):
    manifest-এ segment থাকলেও file না থাকলে present নয়, সৎ note।"""
    d = VOICE_DIR; out = []
    ms = vd.manifest_status(d)
    manifest = ms.get("manifest") or {}
    seg_by_slot = {x.get("slot"): x for x in manifest.get("segments", [])
                   if isinstance(x, dict)}
    missing = set(ms.get("missing_files") or [])
    for i, slot in enumerate(CLONE_SLOTS):
        f = next((x for x in d.glob(f"slot-{i}.*")), None) if d.exists() else None
        seg = seg_by_slot.get(i) or {}
        seg_missing = bool(seg.get("file")) and seg["file"] in missing
        if seg_missing and not f:
            note = ("manifest-এ reference আছে কিন্তু file নেই "
                    f"({seg['file']}) — sample আবার upload করতে হবে")
        elif seg and f:
            note = f"reference তৈরি ({seg.get('seconds')} সেকেন্ড)"
        elif f:
            note = "sample আছে"
        else:
            note = "বাকি — এক বড় ২-৩ মিনিটের sample দিলে নিজে ভাগ হবে"
        out.append({"slot": i, "emotion": slot, "present": bool(f),
                    "file": f.name if f else None,
                    "seconds": seg.get("seconds") if f else None,
                    "source": (seg.get("source") or "master-split") if seg and f
                              else ("আলাদা upload" if f else None),
                    "manifest_state": ms.get("state"),
                    "note": note})
    return out

def clone_engine_status():
    """সৎ clone অবস্থা: sample থাকা আর clone engine চালু থাকা এক কথা নয়।"""
    slots = clone_status()
    ready = sum(1 for x in slots if x["present"])
    d = VOICE_DIR
    ms = vd.manifest_status(d)
    manifest = ms.get("manifest")
    master = next((x.name for x in d.glob("master.*")), None) if d.exists() else None
    hook = bool(os.environ.get("CLONE_TTS_URL", "").strip())
    if ms.get("state") == "manifest_corrupt":
        state, note = "manifest_corrupt", (
            "Voice manifest নষ্ট — কোন sample কোন emotion জানা নেই। "
            + str(ms.get("warning") or "Master sample আবার দাও।"))
    elif hook and ready >= 5:
        state, note = "ready", "Clone engine যুক্ত ও reference তৈরি — hook/CTA-তে clone আগে চলবে।"
    elif ready >= 5:
        state, note = "sample_ready_engine_missing", ("Reference sample তৈরি, কিন্তু clone engine এখনো যুক্ত নয় — "
            "তাই এখন Gemini/Google voice direction মেনে বলবে, তোমার গলা নয়। Engine যুক্ত হলেই clone চলবে।")
    elif master:
        state, note = "master_saved_split_pending", ("বড় sample save হয়েছে, কিন্তু emotion ভাগ সম্পূর্ণ হয়নি — "
            + str((manifest or {}).get("note") or "WAV দিলে নিজে ভাগ হবে।"))
    else:
        state, note = "no_sample", "Clone sample এখনো দেওয়া হয়নি — Settings-এ একটা বড় ২-৩ মিনিটের sample দিলেই ৮টা emotion reference নিজে ভাগ হবে।"
    return {"state": state, "note": note, "slots_ready": ready, "slots_total": len(CLONE_SLOTS),
            "master_present": bool(master), "master_file": master,
            "split_done": bool((manifest or {}).get("split_done")),
            "analysis": (manifest or {}).get("analysis"),
            "manifest_status": {"state": ms.get("state"),
                                "missing_files": ms.get("missing_files") or [],
                                "present_files": ms.get("present_files") or [],
                                "slot_files": ms.get("slot_files") or [],
                                "master_files": ms.get("master_files") or [],
                                "warning": ms.get("warning")},
            "engine_hook_configured": hook,
            "engine_ready": bool(hook and ready >= 5),
            "fallback": "নির্দিষ্ট voice route-ই চলবে (Settings); quota শেষে থামবে, robotic/guide দিয়ে চুপচাপ নয়",
            "storage_note": "Free server restart/redeploy-এ sample মুছতে পারে — আসল record ফোনেও রেখে দাও।",
            "sample_guide": vd.SAMPLE_GUIDE}

def _clone_tts(text, direction):
    """Clone hook: CLONE_TTS_URL-এ POST {text, directed_text, emotion, style,
    reference_slot, reference_audio_base64, settings}। উত্তর audio bytes অথবা
    JSON {audio_base64, content_type}। Token থাকলে CLONE_TTS_TOKEN header-এ যায়,
    কখনো status/UI-তে দেখানো হয় না।"""
    url = os.environ.get("CLONE_TTS_URL", "").strip()
    if not url:
        raise ValueError("clone engine যুক্ত নয় (CLONE_TTS_URL নেই)")
    slot = direction.get("reference_slot", 1)
    ref = next((x for x in VOICE_DIR.glob(f"slot-{slot}.*")), None)
    payload = {"text": text, "directed_text": direction.get("directed_text", text),
               "emotion": direction.get("emotion"), "style": direction.get("style"),
               "reference_slot": slot, "reference_emotion": direction.get("reference_emotion"),
               "settings": direction.get("clone_settings") or {},
               "rate": direction.get("rate"), "pitch": direction.get("pitch"),
               "pause_after": direction.get("pause_after"),
               "emphasis": direction.get("emphasis") or [],
               "language": "bn"}
    if ref and ref.exists() and ref.stat().st_size <= 4_000_000:
        payload["reference_audio_base64"] = base64.b64encode(ref.read_bytes()).decode()
        payload["reference_filename"] = ref.name
    headers = {"Content-Type": "application/json", "User-Agent": "MotionKarigor/1.0"}
    tok = os.environ.get("CLONE_TTS_TOKEN", "").strip()
    if tok:
        headers["Authorization"] = "Bearer " + tok
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=90) as r:
        ctype = r.headers.get("Content-Type", "")
        body = r.read()
    if "json" in ctype:
        d = json.loads(body.decode())
        if not d.get("audio_base64"):
            raise ValueError("clone hook audio দেয়নি")
        return base64.b64decode(d["audio_base64"]), d.get("content_type", "audio/wav"), "clone-hook"
    if len(body) < 500:
        raise ValueError("clone hook খালি audio দিয়েছে")
    return body, ctype or "audio/wav", "clone-hook"

def _decode_to_samples(data, ctype=""):
    """WAV সরাসরি; MP3/অন্য format ffmpeg থাকলে। না পারলে exception (সৎ fallback)।"""
    if data[:4] == b"RIFF" or "wav" in ctype:
        return vd.decode_wav_bytes(data)
    import tempfile
    ffmpeg = _ffmpeg_exe()  # system, না হলে imageio-ffmpeg bundled
    if not ffmpeg:
        raise ValueError("MP3 decode-এর ffmpeg এই server-এ নেই "
                         "(system/imageio-ffmpeg কোনোটাই নয়)")
    with tempfile.TemporaryDirectory() as td:
        src, dst = Path(td) / "in.audio", Path(td) / "out.wav"
        src.write_bytes(data)
        r = subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(src),
                            "-ac", "1", "-ar", "22050", str(dst)],
                           capture_output=True, timeout=60)
        if r.returncode != 0 or not dst.exists():
            raise ValueError("audio decode হয়নি")
        return vd.decode_wav_bytes(dst.read_bytes())

def _fit_samples(samples, sr, seconds):
    """Scene সময়ে বসাও: resample 22050, loudness সমান, কম হলে বিরতি, বেশি হলে
    হালকা গতি বদল (pitch সামান্য) নয়তো ছাঁটা — sync plan-এ সৎভাবে লেখা থাকে।"""
    target_sr = audio_engine.SR
    if sr != target_sr and samples:
        n = max(1, int(len(samples) * target_sr / sr))
        samples = [samples[min(len(samples) - 1, int(i * sr / target_sr))] for i in range(n)]
        sr = target_sr
    samples = vd.clean_segment(samples, sr)
    want = int(seconds * sr)
    note = "ঠিক সময়ে"
    if len(samples) > want:
        ratio = len(samples) / want
        if ratio <= 1.18:
            samples = [samples[min(len(samples) - 1, int(i * ratio))] for i in range(want)]
            note = "হালকা গতি বাড়িয়ে scene-এ মেলানো"
        else:
            samples = samples[:want]; note = "লম্বা হওয়ায় শেষ ছাঁটা — script ছোট করলে ভালো"
    elif len(samples) < want:
        samples = samples + [0.0] * (want - len(samples)); note = "শেষে স্বাভাবিক বিরতি"
    return samples, note

WHOLE_SCRIPT_MAX_CHARS = 3000  # এক Gemini TTS request-এ নিরাপদ সীমা

def _whole_script_voice(proj):
    """v16: পুরো script এক request-এ Gemini TTS (scene ধরে ধরে নয়)।
    quota বাঁচে, গলার ধারাবাহিকতা থাকে। লম্বা script হলে সবচেয়ে কম
    সংখ্যক group-এ ভাগ হয় (প্রতি group এক request)। আসল audio duration
    মেপে scene অনুযায়ী সময় ভাগ হয় (লেখার দৈর্ঘ্যের ওজনে)।
    ব্যর্থ হলে VoiceGateError — scene ধরে retry করে quota পোড়ানো নয়,
    robotic fallback-ও নয়।
    ফেরত: (per-scene [(samples, route, fit_note, speech_seconds)], requests)"""
    scenes = proj["scenes"]
    groups, cur, cur_len = [], [], 0
    for i, s in enumerate(scenes):
        text = s["voice_direction"]["spoken_text"]
        if cur and cur_len + len(text) > WHOLE_SCRIPT_MAX_CHARS:
            groups.append(cur); cur, cur_len = [], 0
        cur.append(i); cur_len += len(text) + 1
    if cur:
        groups.append(cur)
    out = [None] * len(scenes)
    for group in groups:
        texts = [scenes[i]["voice_direction"]["spoken_text"] for i in group]
        direction = dict(scenes[group[0]]["voice_direction"])
        direction["scene_emotions"] = [
            scenes[i]["voice_direction"].get("emotion", "বন্ধুসুলভ")
            for i in group]
        emphasis = []
        for i in group:
            for w in scenes[i]["voice_direction"].get("emphasis") or []:
                if w not in emphasis:
                    emphasis.append(w)
        direction["emphasis"] = emphasis
        try:
            data, ctype, route = synth_speech(
                "\n".join(texts), direction, allow_google_fallback=True,
                max_chars=WHOLE_SCRIPT_MAX_CHARS + 500)
            raw, sr = _decode_to_samples(data, ctype)
        except Exception as e:
            raise VoiceGateError(
                "পুরো script-এর নির্দিষ্ট voice পাওয়া যায়নি — video থামলো, "
                "robotic/guide voice দিয়ে চুপচাপ বানানো হবে না। কারণ: "
                f"{type(e).__name__} {getattr(e, 'code', '')}".strip()
                + "। quota reset হলে আবার চেষ্টা করো।")
        if not raw or not sr:
            raise VoiceGateError(
                "পুরো script-এর voice খালি এসেছে — video থামলো, "
                "robotic fallback নয়। quota reset হলে আবার চেষ্টা করো।")
        # আসল duration মেপে scene-ভাগ: লেখার দৈর্ঘ্যের ওজনে সীমানা
        weights = [len(t) + 10 for t in texts]
        total_w = float(sum(weights))
        bounds, acc = [0], 0.0
        for w in weights[:-1]:
            acc += w
            bounds.append(int(len(raw) * acc / total_w))
        bounds.append(len(raw))
        for j, i in enumerate(group):
            seg = raw[bounds[j]:bounds[j + 1]]
            speech_seconds = round(len(seg) / float(sr), 3)
            samples, fit_note = _fit_samples(
                seg, sr, float(scenes[i]["seconds"]))
            out[i] = (samples, route + " whole-script",
                      fit_note + "; পুরো script এক request-এ voice, "
                      "আসল duration মেপে scene-ভাগ", speech_seconds)
    return out, len(groups)

def _real_voice_score(samples, sr, routes_used):
    """আসল voice তৈরি হওয়ার পর মাপা score (loudness/clipping/নীরবতা)।
    Guide tone আসল voice নয় — তখন None (voice stage unknown থাকবে,
    direction score দিয়ে voice-এর নম্বর বানানো নয়)।"""
    routes = set(routes_used or [])
    if not samples or not sr or routes <= {"guide-voice-fallback"}:
        return None, None
    analysis = vd.analyze_samples(samples, sr, segment=True)
    score = 100.0
    rms_db = analysis.get("rms_db")
    if rms_db is not None:
        score -= min(40.0, abs(float(rms_db) + 16.0) * 3.0)
    clip = float(analysis.get("clipping_pct") or 0)
    if clip > 0.1:
        score -= min(30.0, clip * 10.0)
    silence = float(analysis.get("silence_pct") or 0)
    if silence > 45:
        score -= min(25.0, silence - 45.0)
    return max(0, min(100, round(score))), analysis

def build_project_audio(proj):
    """Directed voice, v15 gate + v16 whole-script: clone (engine থাকলে)
    scene ধরে; না হলে পুরো script এক request-এ নির্দিষ্ট voice
    (default Gemini TTS)। quota শেষ/route ব্যর্থ হলে থামবে — robotic
    Google voice বা guide tone দিয়ে চুপচাপ finished video নয়। Google
    free শুধু Settings-এ তাহসান নিজে বাছলে; guide tone শুধু test env
    MOTION_ALLOW_GUIDE_VOICE=1 হলে।"""
    if not proj.get("voice_direction"):
        vd.direct_project(proj)
    outdir = BASE / "data" / "audio"; outdir.mkdir(parents=True, exist_ok=True)
    total = sum(s["seconds"] for s in proj["scenes"])
    profile = next((v for v in VOICE_PROFILES if v["name"] == proj["voice"]), VOICE_PROFILES[0])
    clone = clone_engine_status()
    want_clone_all = profile["id"] == "bn-clone" or os.environ.get("CLONE_FULL") == "1"
    # v17: 180s/24-scene বাধা নেই — long video-তেও whole-script group voice
    # (প্রতি group এক request, _whole_script_voice নিজে ভাগ করে)।
    all_samples, plan, t = [], [], 0.0
    clone_used = 0
    # v16: clone engine না থাকলে পুরো script এক request-এ (quota বাঁচে,
    # ধারাবাহিকতা থাকে)। clone থাকলে আগের scene-পথ (hook/CTA clone আগে)।
    whole, voice_requests = None, 0
    if not clone["engine_ready"] \
            and fixed_voice_route() != "clone" \
            and os.environ.get("MOTION_DISABLE_REAL_TTS") != "1" \
            and os.environ.get("MOTION_ALLOW_GUIDE_VOICE") != "1":
        whole, voice_requests = _whole_script_voice(proj)
    for i, s in enumerate(proj["scenes"]):
        d = s["voice_direction"]
        if whole is not None:
            samples, used_route, fit_note, speech_seconds = whole[i]
            errors = []
            import builtin_render as _br
            caption = str(s.get("subtitle") or s.get("voice_line") or "")
            s["word_timings"] = _br.word_timings(
                caption, float(s["seconds"]), speech_seconds)
            s["speech_seconds"] = speech_seconds
            all_samples.extend(samples)
            plan.append({"scene_id": s.get("id"), "start": round(t, 3),
                         "end": round(t + float(s["seconds"]), 3),
                         "emotion": d["emotion"], "style": d["style"],
                         "reference_slot": d["reference_slot"],
                         "rate": d["rate"], "pitch": d["pitch"],
                         "pause_after": d["pause_after"],
                         "emphasis": d["emphasis"],
                         "pronunciation": d["pronunciation"],
                         "route_used": used_route, "fit": fit_note,
                         "errors": errors,
                         "speech_seconds": speech_seconds,
                         "word_timings": s.get("word_timings"),
                         "text": d["clean_text"]})
            t += float(s["seconds"])
            sheet = proj["voice_direction"]["generation_sheet"]
            if i < len(sheet):
                sheet[i]["route_used"] = used_route
            continue
        routes = []
        clone_first = want_clone_all or s.get("type") in ("hook", "cta") \
            or fixed_voice_route() == "clone"
        if clone["engine_ready"] and clone_first:
            routes.append(("clone", lambda d=d: _clone_tts(d["spoken_text"], d)))
        if os.environ.get("MOTION_DISABLE_REAL_TTS") != "1" \
                and fixed_voice_route() != "clone":
            routes.append(("fixed-voice", lambda d=d: synth_speech(
                d["spoken_text"], d, allow_google_fallback=True)))
        if clone["engine_ready"] and not clone_first:
            # নির্দিষ্ট voice ব্যর্থ হলে নিজের clone-ই পরের পথ (robotic নয়)
            routes.append(("clone", lambda d=d: _clone_tts(d["spoken_text"], d)))
        samples, used_route, fit_note, errors, speech_seconds = None, None, "", [], None
        for name, fn in routes:
            try:
                data, ctype, route = fn()
                raw, sr = _decode_to_samples(data, ctype)
                speech_seconds = round(len(raw) / float(sr), 3) if sr else None
                samples, fit_note = _fit_samples(raw, sr, float(s["seconds"]))
                used_route = route; break
            except Exception as e:
                errors.append(f"{name}: {type(e).__name__}")
        if samples is None and os.environ.get("MOTION_ALLOW_GUIDE_VOICE") != "1":
            raise VoiceGateError(
                f"Scene {i + 1}-এর নির্দিষ্ট voice পাওয়া যায়নি — video থামলো, "
                "robotic/guide voice দিয়ে চুপচাপ বানানো হবে না। কারণ: "
                + ("; ".join(errors) or "voice route বন্ধ আছে")
                + "। quota reset হলে আবার চেষ্টা করো।")
        if samples is None:
            # guide tone শুধু test env-এ (উপরে gate)
            tmp = outdir / f"{proj['id']}-guide-{i}.wav"
            audio_engine.synth_guide_voice([s], tmp, pitch=profile["pitch"])
            raw, sr = vd.decode_wav_bytes(tmp.read_bytes())
            samples, fit_note = _fit_samples(raw, sr, float(s["seconds"]))
            used_route = "guide-voice-fallback"
        if used_route == "clone-hook":
            clone_used += 1
        import builtin_render as _br
        caption = str(s.get("subtitle") or s.get("voice_line") or "")
        s["word_timings"] = _br.word_timings(
            caption, float(s["seconds"]), speech_seconds)
        s["speech_seconds"] = speech_seconds
        all_samples.extend(samples)
        plan.append({"scene_id": s.get("id"), "start": round(t, 3),
                     "end": round(t + float(s["seconds"]), 3),
                     "emotion": d["emotion"], "style": d["style"],
                     "reference_slot": d["reference_slot"],
                     "rate": d["rate"], "pitch": d["pitch"],
                     "pause_after": d["pause_after"], "emphasis": d["emphasis"],
                     "pronunciation": d["pronunciation"],
                     "route_used": used_route, "fit": fit_note, "errors": errors,
                     "speech_seconds": speech_seconds,
                     "word_timings": s.get("word_timings"),
                     "text": d["clean_text"]})
        t += float(s["seconds"])
        sheet = proj["voice_direction"]["generation_sheet"]
        if i < len(sheet):
            sheet[i]["route_used"] = used_route
    voice_path = outdir / f"{proj['id']}-voice.wav"
    voice_path.write_bytes(vd.encode_wav_bytes(all_samples, audio_engine.SR))
    music_path = audio_engine.synth_music(proj["music"], total,
        outdir / f"{proj['id']}-music.wav", volume=1.0)
    mixed = audio_engine.mix_duck(voice_path, music_path,
        outdir / f"{proj['id']}-mixed.wav", music_volume=proj["music_volume"]/100)
    lips = audio_engine.lipsync_frames(voice_path)
    routes_used = sorted({x["route_used"] for x in plan})
    if clone_used:
        note = f"Clone voice চলেছে {clone_used}/{len(plan)} scene-এ (hook/CTA আগে); বাকি scene-এ directed fallback।"
    elif not clone["engine_ready"]:
        note = ("সৎ কথা: clone এখনো চলেনি — " + clone["note"] +
                " Direction মেনে " + ", ".join(routes_used) + " চলেছে।")
    else:
        note = "Clone engine আছে কিন্তু এই build-এ clone route সফল হয়নি; directed fallback চলেছে।"
    if total > 180:
        note += (f" লম্বা ভিডিও ({round(total)}s): voice group ধরে হয়েছে, "
                 "render chunk ধরে হবে।")
    if whole is not None:
        note += (f" পুরো script {voice_requests} request-এ voice হয়েছে "
                 f"({len(plan)} scene-এর জন্য আলাদা আলাদা নয়)।")
    voice_score, voice_analysis = _real_voice_score(
        all_samples, audio_engine.SR, routes_used)
    return {"voice_file": str(voice_path), "music_file": str(music_path),
            "voice_score": voice_score, "voice_analysis": voice_analysis,
            "mixed_file": str(mixed), "seconds": round(total,2), "sync_plan": plan,
            "voice_requests": voice_requests,
            "lipsync_frames": lips, "voice_route": ", ".join(routes_used),
            "clone_used_scenes": clone_used, "clone_status": clone,
            "voice_plan": voice_route_plan(proj),
            "voice_direction_score": proj["voice_direction"]["score"],
            "honest_note": note}

def remotion_export(proj):
    """remotion-template-এর scene JSON আকারে export (Phase 0 proof-এর একই কাঠামো)।"""
    scenes, subs, t = [], [], 0.0
    for s in proj["scenes"]:
        scenes.append({"type": s["type"], "kicker": s.get("kicker", ""), "title": s["title"],
                       "sub": s.get("sub", ""), "seconds": s["seconds"], "icon": s.get("icon", "bolt"),
                       "start": s.get("start"), "end": s.get("end"), "layout": s.get("layout"),
                       "movement": s.get("movement"), "image_keyword": s.get("image_keyword"),
                       "image_source": s.get("image_source"),
                       "highlight": (s.get("voice_direction") or {}).get("emphasis", []),
                       "character": s.get("character"),
                       "speaker": s.get("speaker"),
                       "voice_direction": s.get("voice_direction")})
        subs.append({"start": round(t, 3), "end": round(t + s["seconds"], 3),
                     "text": s.get("voice_line") or s["title"]})
        t += s["seconds"]
    w, h = SIZES[proj["size"]]
    vtype = {"list": "listicle", "documentary": "other", "story": "other"}.get(
        proj["video_type"], proj["video_type"])
    return {"topic": proj["topic"], "videoType": vtype, "kind": proj["kind"], "voice": None,
            "style": proj["style"], "width": w, "height": h, "fps": 30,
            "accent": proj["colors"]["accent"], "bg": proj["colors"]["bg"],
            "music": proj["music"] != "কোনো music নয়", "music_name": proj["music"],
            "music_volume": proj["music_volume"], "voice_name": proj["voice"],
            "logo": proj["logo"], "sfx": False, "scenes": scenes, "subtitles": subs,
            "bg2": proj["colors"].get("bg2"), "text_color": proj["colors"].get("text"),
            "font": STYLE_BY_ID.get(proj["style"], {}).get("font", "Hind Siliguri"),
            "anim": STYLE_BY_ID.get(proj["style"], {}).get("anim", "pop"),
            "transition": STYLE_BY_ID.get(proj["style"], {}).get("transition", "fade"),
            "voice_style": proj.get("voice_style", "auto"),
            "director_script": (proj.get("voice_direction") or {}).get("director_script"),
            "cartoon": proj.get("cartoon")}


# ---------- Render queue -> আসল MP4 (local Remotion) ----------
REMOTION_DIR = Path(os.environ.get("REMOTION_DIR", BASE.parent / "remotion-template"))
COMP_BY_SIZE = {"9:16": "Short", "16:9": "Long", "1:1": "Square", "4:5": "Portrait45"}

def _stamp_existing_queue(queue_name="queue"):
    """পুরনো queue item-এ idempotency key না থাকলে project দিয়ে stamp করো,
    যাতে নতুন duplicate enqueue পুরনোটাকেই চিনতে পারে।"""
    projects = {x["id"]: x for x in STORE.get("projects", [])}
    for item in STORE.get(queue_name, []):
        if not item.get("idempotency_key"):
            qe.stamp_idempotency(item, project=projects.get(item.get("project_id")))

def _enqueue_queue_item(item, project=None, queue_name="queue"):
    """Idempotent enqueue, STORE-এর insert(0) (নতুন আগে) convention মেনে।
    Caller-কে LOCK ধরে save করতে হবে। Return (action, item):
    enqueued | already_active | return_previous।"""
    queue = STORE.setdefault(queue_name, [])
    _stamp_existing_queue(queue_name)
    action, got = qe.enqueue_idempotent(queue, item, project=project)
    if action == "enqueued":
        queue.remove(got)
        queue.insert(0, got)
    return action, got

def enqueue_render_job(proj, source="manual"):
    """Render job idempotent enqueue: একই content আবার render নয় —
    চলমান থাকলে সেটাই, হয়ে গেলে আগের ফল। Return (action, job)।"""
    job = {"id": uuid.uuid4().hex[:8], "kind": "render",
           "project_id": proj["id"], "topic": proj["topic"],
           "status": "render queue-তে আছে", "created": now_str(),
           "source": source, **qe.new_item_fields()}
    with LOCK:
        action, got = _enqueue_queue_item(job, project=proj)
        if action == "return_previous":
            got["status"] = "আগেই তৈরি — একই content আবার render হয়নি, আগের MP4-ই আছে"
        elif action == "already_active":
            got["status"] = got.get("status") or "render queue-তে আছে"
        save_store(STORE)
    return action, got

def _render_out_path(proj):
    """প্রতি project-এর আলাদা render path (duplicate অন্যের MP4 share নয়;
    content বদলালে নতুন path)।"""
    digest = qe.project_content_hash(proj)[:8]
    return BASE / "data" / "renders" / f"{proj['id']}-{digest}.mp4"

def _prepare_render_style(proj):
    """Render-এর আগে custom style data project-এ বসাও (builtin renderer
    proj["custom_style"] পড়ে)। ৭২ style id দিয়েই পৌঁছায়।"""
    custom = _custom_style_by_id(proj.get("style"))
    if custom:
        st = dict(custom)
        try:
            st.update(_normalize_colors(st))
        except ValueError:
            pass  # পুরনো অবৈধ রং: renderer contrast fix করবে, record থাকবে
        proj["custom_style"] = st
    return proj

def _render_mp4_chunked(proj, audio_file, out_part):
    """Builtin render; লম্বা ভিডিও (>৫ মিনিট) chunk ধরে render + concat।
    Return route note। Chunk না পারলে সৎ exception (ভুয়া সফল নয়)।"""
    import builtin_render
    total = sum(float(x["seconds"]) for x in proj["scenes"])
    if total <= 300:
        # ffmpeg .part extension দেখে format বোঝে না — temp .mp4-তে render
        # করে .part-এ সরাও; আসল নাম আসবে atomic finalize-এই।
        tmp_mp4 = Path(str(out_part) + ".tmp.mp4")
        builtin_render.render_mp4(proj, audio_file, tmp_mp4)
        os.replace(tmp_mp4, out_part)
        return "builtin (Pillow+ffmpeg)"
    ffmpeg = _ffmpeg_exe()
    if not ffmpeg:
        raise RuntimeError("লম্বা ভিডিও chunk render-এর ffmpeg নেই "
                           "(system/imageio-ffmpeg কোনোটাই নয়)")
    chunks, cur, cur_total = [], [], 0.0
    for sc in proj["scenes"]:
        if cur and cur_total + float(sc["seconds"]) > 300:
            chunks.append(cur); cur, cur_total = [], 0.0
        cur.append(sc); cur_total += float(sc["seconds"])
    if cur:
        chunks.append(cur)
    rdir = Path(out_part).parent
    part_files, elapsed = [], 0.0
    try:
        for i, chunk_scenes in enumerate(chunks):
            chunk_dur = sum(float(x["seconds"]) for x in chunk_scenes)
            sub = copy.deepcopy(proj)
            sub["scenes"] = copy.deepcopy(chunk_scenes)
            chunk_mp4 = rdir / f"{proj['id']}-chunk{i}.mp4"
            chunk_audio = rdir / f"{proj['id']}-chunk{i}.wav"
            r = subprocess.run(
                [ffmpeg, "-y", "-v", "error", "-ss", str(elapsed),
                 "-t", str(chunk_dur), "-i", str(audio_file),
                 "-ac", "1", "-ar", "22050", str(chunk_audio)],
                capture_output=True, text=True, timeout=300)
            if r.returncode != 0 or not chunk_audio.exists():
                raise RuntimeError(f"chunk {i + 1} audio কাটা যায়নি: "
                                   f"{(r.stderr or '')[-200:]}")
            builtin_render.render_mp4(sub, str(chunk_audio), chunk_mp4)
            if i == 0 and sub.get("render_design"):
                proj["render_design"] = sub["render_design"]
            part_files.append(chunk_mp4)
            elapsed += chunk_dur
        list_file = rdir / f"{proj['id']}-chunks.txt"
        list_file.write_text("".join(f"file '{f.name}'\n" for f in part_files),
                             encoding="utf-8")
        r = subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0",
             "-i", str(list_file), "-c", "copy", "-f", "mp4", str(out_part)],
            capture_output=True, text=True, timeout=600)
        if r.returncode != 0 or not Path(out_part).exists():
            raise RuntimeError(f"chunk জোড়া যায়নি: {(r.stderr or '')[-300:]}")
        return f"builtin chunk render ({len(chunks)} chunk, Pillow+ffmpeg)"
    finally:
        for f in part_files:
            try:
                f.unlink()
            except OSError:
                pass
        for i in range(len(chunks)):
            for suffix in (f"-chunk{i}.wav",):
                try:
                    (rdir / f"{proj['id']}{suffix}").unlink()
                except OSError:
                    pass
        try:
            (rdir / f"{proj['id']}-chunks.txt").unlink()
        except OSError:
            pass

def run_render_job(job_id):
    """Queue job একবার চালাও (একটা করে, RENDER_LOCK): audio -> render -> MP4।

    v17: rerun-এর আগে partial পরিষ্কার, render .part-এ, শেষে atomic
    finalize; সফল হলে apply_success(result) + Drive sync queue।
    ব্যর্থ হলে queue_engine-এর নিয়ম: transient সর্বোচ্চ ৩বার (অপেক্ষা
    বাড়ে); তারপর/শক্ত ব্যর্থতায় DLQ + alert, পরের item চলবে।
    """
    with RENDER_LOCK:
        with LOCK:
            job = next((q for q in STORE["queue"] if q["id"] == job_id), None)
            proj = next((x for x in STORE["projects"] if job and x["id"] == job["project_id"]), None)
            if not job or not proj or job.get("state") in ("done", "dlq", "running"):
                return job
            job["state"] = "running"
            job["status"] = "render চলছে…"; save_store(STORE)
        out_mp4 = _render_out_path(proj)
        part = qe.part_path_for(out_mp4)
        try:
            audio = build_project_audio(proj)
            out_mp4.parent.mkdir(parents=True, exist_ok=True)
            qe.clean_before_rerun(out_mp4)
            _prepare_render_style(proj)
            try:
                route = _render_mp4_chunked(proj, audio["mixed_file"], part)
            except Exception as be:
                if not (REMOTION_DIR / "package.json").exists():
                    raise RuntimeError(f"builtin render ব্যর্থ: {be}")
                route = f"remotion (builtin ব্যর্থ: {be})"
                tmp_mp4 = out_mp4.parent / f"{proj['id']}-remotion-tmp.mp4"
                _remotion_render(proj, audio, remotion_export(proj), tmp_mp4)
                os.replace(tmp_mp4, part)
            qe.finalize_output(part, out_mp4)
            q = quality.check_mp4(out_mp4, proj)  # v15 post-render gate
            with LOCK:
                proj["render"] = {"mp4": str(out_mp4), "size": proj["size"],
                                  "resolution": RENDER_SIZES.get(proj["size"]),
                                  "bytes": out_mp4.stat().st_size, "at": now_str(),
                                  "route": route, "audio_note": audio["honest_note"],
                                  "voice_route": audio.get("voice_route"),
                                  "voice_plan": audio.get("voice_plan"),
                                  "render_design": proj.get("render_design"),
                                  "quality": q}
                proj.pop("render_stale", None)
                proj["audio"] = {k: audio.get(k) for k in
                                 ("seconds", "sync_plan", "voice_route",
                                  "honest_note", "clone_used_scenes",
                                  "voice_score")}
                # আসল voice হয়ে গেছে — এখনই voice_score গোনা যায়;
                # direction আলাদা audio_score হিসেবে
                if not proj.get("voice_direction"):
                    vd.direct_project(proj)
                proj["quality"] = quality_gate(
                    proj["scenes"], proj.get("research"),
                    proj.get("packaging"),
                    voice_score=audio.get("voice_score"),
                    audio_score=proj["voice_direction"]["score"])
                job["quality"] = q
                job["mp4"] = str(out_mp4)
                if q["pass"]:
                    qe.apply_success(job, result={
                        "mp4": str(out_mp4), "bytes": out_mp4.stat().st_size,
                        "project_id": proj["id"], "quality_pass": True})
                    job["status"] = "তৈরি — quality pass, MP4 download করা যাবে"
                    # Drive sync queue (credential না থাকলে waiting, fake নয়)
                    item = ds.new_sync_item(proj["id"], out_mp4, proj["topic"])
                    action, sync_item = ds.enqueue_sync(
                        STORE.setdefault("drive_queue", []), item)
                    proj["drive_sync"] = {
                        "item_id": sync_item["id"], "state": sync_item["state"],
                        "status": sync_item["status"], "action": action,
                        "drive_link": sync_item.get("drive_link")}
                    job["drive_sync"] = dict(proj["drive_sync"])
                else:
                    # quality FAIL: একই render আবার করে লাভ নেই — DLQ + alert
                    job["state"] = "dlq"; job["alert"] = True
                    job["alert_reason"] = "quality FAIL: " + "; ".join(q["failures"])
                    job["last_error"] = job["alert_reason"]
                    job["status"] = "তৈরি কিন্তু " + job["alert_reason"]
                save_store(STORE)
            return job
        except Exception as e:
            qe.clean_partial_outputs([part])
            with LOCK:
                qe.apply_failure(job, e)
                if job["state"] == "retry_wait":
                    job["status"] = (f"render ব্যর্থ (চেষ্টা {job['attempts']}/{qe.MAX_ATTEMPTS}): {e} "
                                     f"— {job['retry_delay_seconds']} সেকেন্ড পর আবার চেষ্টা হবে, "
                                     "বাকি queue চলবে")
                    delay = job["retry_delay_seconds"]
                else:
                    job["status"] = f"⚠ DLQ: render ব্যর্থ — {job['alert_reason']}"
                    delay = None
                save_store(STORE)
            if delay is not None:
                t = threading.Timer(delay, run_render_job, args=(job_id,))
                t.daemon = True; t.start()
            return job

def resume_due_retries():
    """Restart-এর পরও retry_wait item সময় হলে আবার চলবে (DLQ চলবে না)।"""
    due = []
    with LOCK:
        for job in STORE["queue"]:
            if (job.get("kind") == "render" and job.get("state") == "retry_wait"
                    and qe.is_due(job)):
                job["state"] = "queued"; due.append(job["id"])
        if due: save_store(STORE)
    for job_id in due:
        threading.Thread(target=run_render_job, args=(job_id,), daemon=True).start()
    return due

def queue_summary():
    return qe.queue_summary(STORE["queue"], STORE.get("publish_queue", []),
                            STORE.get("drive_queue", []))

def requeue_item(queue_name, item_id):
    """DLQ/retry item হাতে আবার queue-তে (attempts/alert reset)।"""
    with LOCK:
        item = next((x for x in STORE.get(queue_name, []) if x["id"] == item_id), None)
        if not item:
            return None
        qe.requeue(item)
        if queue_name == "publish_queue":
            item["status"] = "approved_ready"; item["note"] = "আবার queue-তে দেওয়া হয়েছে।"
        elif queue_name == "drive_queue":
            item["state"] = "pending" if ds.drive_config()["configured"] \
                else "waiting_credential"
            item["status"] = ds.WAITING_NOTE if item["state"] == "waiting_credential" \
                else "আবার Drive sync queue-তে দেওয়া হয়েছে"
        else:
            item["status"] = "আবার queue-তে দেওয়া হয়েছে"
        save_store(STORE)
    if queue_name == "queue" and item.get("kind") == "render":
        threading.Thread(target=run_render_job, args=(item_id,), daemon=True).start()
    return item

def _remotion_render(proj, audio, props, out_mp4):
        # mixed audio (voice+ducked music) একটাই track হিসেবে render-এ যাবে
        pub = REMOTION_DIR / "public"; pub.mkdir(parents=True, exist_ok=True)
        audio_name = f"motion-{proj['id']}.wav"
        shutil.copy(audio["mixed_file"], pub / audio_name)
        props["voice"] = audio_name; props["music"] = False
        props["lipsync"] = audio["lipsync_frames"]
        rdir = BASE / "data" / "renders"; rdir.mkdir(parents=True, exist_ok=True)
        props_file = rdir / f"{proj['id']}-props.json"
        props_file.write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")
        out_mp4 = Path(out_mp4)
        comp = COMP_BY_SIZE.get(proj["size"], "Short")
        cmd = ["npx", "remotion", "render", "src/index.ts", comp, str(out_mp4),
               f"--props={props_file}", "--concurrency=2"]
        r = subprocess.run(cmd, cwd=REMOTION_DIR, capture_output=True, text=True, timeout=900)
        if r.returncode != 0 or not out_mp4.exists():
            raise RuntimeError((r.stderr or r.stdout)[-500:])

# ---------- Auto idea: trending থেকে বিষয় (তাহসানকে idea দিতে হবে না) ----------
# Free signal: Google Trends BD RSS + Google News BD RSS (AI/টেক খোঁজ)। কোনো key/card লাগে না।
TRENDS_URL = os.environ.get("TRENDS_RSS_URL", "https://trends.google.com/trending/rss?geo=BD")
NEWS_URL = os.environ.get("NEWS_RSS_URL",
    "https://news.google.com/rss/search?q=AI%20OR%20ChatGPT%20OR%20Gemini&hl=bn&gl=BD&ceid=BD:bn")
_NICHE = {"ai":5,"chatgpt":5,"gemini":5,"claude":5,"ফ্রি":4,"free":4,"টুল":4,"tool":4,"ভিডিও":3,
 "video":3,"অ্যাপ":3,"app":3,"ফোন":3,"phone":3,"youtube":3,"ইউটিউব":3,"facebook":2,
 "ফেসবুক":2,"টেক":3,"tech":3,"google":3,"গুগল":3,"মোবাইল":3,"ছবি":2,"voice":2,"ভয়েস":2}
_EVERGREEN = ["ফ্রি AI দিয়ে মোশন ভিডিও বানানো", "মোবাইলে ফ্রি AI ছবি বানানো",
 "বাংলা ভয়েস ফ্রি AI দিয়ে বানানো", "ChatGPT ফ্রি ব্যবহারের সহজ উপায়",
 "Gemini দিয়ে ফ্রি ভিডিও script বানানো", "ফ্রি AI টুল দিয়ে thumbnail বানানো",
 "মুখ না দেখিয়ে AI ভিডিও বানানোর উপায়", "YouTube Shorts ফ্রি AI দিয়ে বানানো"]
def _topic_key(t):
    return re.sub(r"[^0-9a-zঀ-৿]+", " ", str(t).lower()).strip()
def parse_rss_topics(xml_text, source):
    """RSS XML থেকে title+link list (namespace-নিরপেক্ষ)। Link-ই evidence।"""
    out = []
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return out
    for item in root.iter():
        if item.tag.rsplit("}", 1)[-1] != "item":
            continue
        title, link = "", ""
        for child in item:
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "title" and child.text and not title:
                title = _html.unescape(child.text).strip()
            elif tag == "link" and child.text and not link:
                link = _html.unescape(child.text).strip()
            elif tag == "link" and child.get("href") and not link:
                link = child.get("href").strip()
        # Google News title-এ " - সূত্র" থাকে, কেটে ফেলো
        title = re.sub(r"\s+-\s+[^-]{2,40}$", "", title).strip()
        if 4 <= len(title) <= 160:
            item_out = {"title": title, "source": source}
            if link.startswith(("http://", "https://")):
                item_out["url"] = link
            out.append(item_out)
    return out
def score_topic(title, rank=0):
    t = title.lower()
    score = sum(v for k, v in _NICHE.items() if k in t)
    score += max(0, 10 - rank)          # উপরের trending = বেশি score
    if any(w in t for w in ("ক্রিকেট","ফুটবল","cricket","football")): score -= 6
    return score

def _annotate_topic_gate(item, rank=0):
    """Trending item-এ research + topic_gate সিদ্ধান্ত record বসাও।"""
    rs = ins.research_score(item["title"], item.get("source", ""), rank)
    item["score"] = score_topic(item["title"], rank)
    item["research_score"] = rs["score"]
    item["verdict"] = rs["verdict"]
    item["research"] = rs
    item["topic_gate"] = tc.topic_gate(
        item, score=item["score"], research=rs,
        evidence_links=[item["url"]] if item.get("url") else None,
        source=item.get("source"))
    return item

def fetch_trending(force=False):
    """Cache ৩০ মিনিট; network ব্যর্থ হলে cache/evergreen — কাজ থামবে না।
    প্রতিটা item-এ url (evidence) + topic_gate সিদ্ধান্ত থাকে।"""
    cache = STORE.get("topics_cache") or {}
    if not force and cache.get("items") and time.time() - cache.get("at", 0) < 1800:
        return cache["items"]
    items, seen = [], set()
    for url, src in ((TRENDS_URL, "Google Trends BD"), (NEWS_URL, "Google News BD")):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 MotionKarigor"})
            with urllib.request.urlopen(req, timeout=12) as r:
                raw = r.read().decode("utf-8", "ignore")
            for rank, it in enumerate(parse_rss_topics(raw, src)):
                k = _topic_key(it["title"])
                if k and k not in seen:
                    seen.add(k)
                    items.append(_annotate_topic_gate(it, rank))
        except Exception:
            continue
    if items:
        items.sort(key=lambda x: -x["score"])
        with LOCK:
            STORE["topics_cache"] = {"at": time.time(), "items": items[:30]}
            save_store(STORE)
        return items[:30]
    if cache.get("items"):
        return cache["items"]
    return [_annotate_topic_gate(
        {"title": t, "source": "evergreen (নেটওয়ার্ক ব্যর্থ)"}, i)
        for i, t in enumerate(_EVERGREEN)]

def pick_auto_topic():
    """সেরা বিষয় বাছো topic gate মেনে: reject কখনো নয় (niche-বাইরে
    bridge ছাড়া reject), evidence link ছাড়া accept নয় — accept না
    থাকলে সেরা queue বিষয় সতর্কতাসহ (সিদ্ধান্ত record-এ থাকে)।
    আগের project/used-এর সাথে dedupe।"""
    used = {_topic_key(t) for t in STORE.get("used_topics", [])}
    used |= {_topic_key(p.get("topic", "")) for p in STORE.get("projects", [])}
    candidates = []
    for it in fetch_trending():
        gate = it.get("topic_gate") or _annotate_topic_gate(dict(it))["topic_gate"]
        if gate["decision"] == "reject":
            continue
        title = it["title"]
        topic = title if score_topic(title) >= 5 else f"{title} — সহজ বাংলায় জানুন"
        if _topic_key(topic) in used or _topic_key(title) in used:
            continue
        candidates.append((0 if gate["decision"] == "accept" else 1,
                           -it.get("score", 0), it, topic, gate))
    candidates.sort(key=lambda x: (x[0], x[1]))
    if candidates:
        _rank, _neg, it, topic, gate = candidates[0]
        with LOCK:
            STORE.setdefault("used_topics", []).append(topic)
            del STORE["used_topics"][:-200]; save_store(STORE)
        return {"topic": topic, "source": it["source"],
                "score": it.get("score", 0),
                "research": it.get("research") or
                    ins.research_score(it["title"], it["source"]),
                "raw_title": it["title"], "url": it.get("url"),
                "evidence_links": gate.get("evidence_links") or
                    ([it["url"]] if it.get("url") else []),
                "topic_gate": gate,
                "warning": ("" if gate["decision"] == "accept" else
                            "topic gate: evidence/score যথেষ্ট নয় বলে accept "
                            "হয়নি (queue সিদ্ধান্ত) — শক্ত দাবি script-এ "
                            "truth gate বাদ দেবে।")}
    for t in _EVERGREEN:
        if _topic_key(t) not in used:
            item = _annotate_topic_gate({"title": t, "source": "evergreen"})
            if item["topic_gate"]["decision"] == "reject":
                continue
            with LOCK:
                STORE.setdefault("used_topics", []).append(t); save_store(STORE)
            return {"topic": t, "source": "evergreen",
                    "score": item["score"], "raw_title": t,
                    "research": item["research"],
                    "evidence_links": [], "topic_gate": item["topic_gate"],
                    "warning": "evergreen বিষয়, evidence link নেই — accept নয় "
                               "(queue সিদ্ধান্ত), শক্ত দাবি truth gate বাদ দেবে।"}
    # সব used হলেও থামবে না: তারিখসহ নতুন angle
    topic = f"{_EVERGREEN[0]} — {now_str()[:10]} আপডেট"
    item = _annotate_topic_gate({"title": topic, "source": "evergreen-new-angle"})
    return {"topic": topic, "source": "evergreen-new-angle",
            "score": item["score"], "raw_title": topic,
            "research": item["research"], "evidence_links": [],
            "topic_gate": item["topic_gate"],
            "warning": "evidence link নেই — accept নয় (queue সিদ্ধান্ত)।"}


# ---------- Publish queue: একবার batch approve, তারপর serially সময়মতো ----------
# সৎ gate: শুধু rendered + quality-pass project approve হবে। YouTube/Facebook
# token থাকলেও আসল publisher code এখনো নেই — waiting_publisher, fake done নয়।
def publish_connected():
    return {"youtube": bool(os.environ.get("YT_REFRESH_TOKEN", "").strip()),
            "facebook": bool(os.environ.get("FB_PAGE_TOKEN", "").strip())}
def _publish_slots(times, count):
    """আজ থেকে serial slot: প্রতিটা time-এ একটা করে, পার হয়ে গেলে পরের দিন।"""
    from datetime import timedelta
    now = datetime.now(TZ); slots = []
    day = 0
    while len(slots) < count:
        for tm in sorted(times):
            h, m = map(int, tm.split(":"))
            dt = (now + timedelta(days=day)).replace(hour=h, minute=m, second=0, microsecond=0)
            if dt > now:
                slots.append(dt)
                if len(slots) >= count: break
        day += 1
    return slots

def project_approve_ready(proj):
    """Approve gate: render হয়েছে + MP4 file আছে + post-render quality pass।"""
    reasons = []
    render = proj.get("render") or {}
    if proj.get("render_stale"):
        reasons.append("edit-এর পর render stale — আবার render করো")
    if not render.get("mp4"):
        reasons.append("এখনো render হয়নি")
    elif not Path(render["mp4"]).exists() or Path(render["mp4"]).stat().st_size == 0:
        reasons.append("render MP4 file নেই/খালি")
    quality = render.get("quality") or {}
    if not quality.get("pass"):
        reasons.append("post-render quality pass হয়নি"
                       + (": " + "; ".join(quality.get("failures") or [])
                          if quality.get("failures") else ""))
    return (not reasons), reasons

def approve_batch_detailed(times=None, platform="both", project_ids=None):
    """শুধু rendered+quality-pass project Final OK + publish queue (serial,
    idempotent)। বাকিরা skipped, কারণসহ — চুপচাপ approve নয়।"""
    if platform not in ("both", "youtube", "facebook"):
        raise ValueError("platform হতে হবে both/youtube/facebook")
    times = [t for t in (times or []) if qe.parse_hhmm(str(t))] or \
        [t["time"] for t in STORE["triggers"]
         if t.get("enabled", True) and qe.parse_hhmm(t.get("time", ""))] or \
        ["19:30", "21:00"]
    made, skipped = [], []
    with LOCK:
        projects = [x for x in STORE["projects"]
                    if not project_ids or x["id"] in project_ids]
        queued_ids = {q["project_id"] for q in STORE.setdefault("publish_queue", [])
                      if q.get("status") in ("approved_ready",
                                             "ready_waiting_connection",
                                             "waiting_publisher")}
        todo = []
        for proj in projects:
            if proj["id"] in queued_ids:
                skipped.append({"project_id": proj["id"], "topic": proj["topic"],
                                "reasons": ["আগেই publish queue-তে আছে"]})
                continue
            ready, reasons = project_approve_ready(proj)
            if not ready:
                skipped.append({"project_id": proj["id"], "topic": proj["topic"],
                                "reasons": reasons})
                continue
            todo.append(proj)
        slots = _publish_slots(times, len(todo))
        for proj, slot in zip(todo, slots):
            item = {"id": uuid.uuid4().hex[:8], "kind": "publish",
                    "project_id": proj["id"], "topic": proj["topic"],
                    "platform": platform,
                    "publish_at": slot.strftime("%Y-%m-%d %H:%M"),
                    "status": "approved_ready", "approved_at": now_str(),
                    "note": "", **qe.new_item_fields()}
            item["idempotency_key"] = qe.idempotency_key(
                proj["id"], "publish",
                content={"platform": platform,
                         "content": qe.project_content_hash(proj)})
            action, got = _enqueue_queue_item(item, project=proj,
                                              queue_name="publish_queue")
            if action == "enqueued":
                proj["stage"] = "final_ok"; proj["updated"] = now_str()
                made.append(got)
            else:
                skipped.append({"project_id": proj["id"], "topic": proj["topic"],
                                "reasons": ["একই content আগেই publish queue-তে/"
                                            "হয়ে গেছে (duplicate নয়)"]})
        STORE["publish_queue"].sort(key=lambda q: q["publish_at"])
        save_store(STORE)
    return {"approved": made, "skipped": skipped, "times": times}

def approve_batch(times=None, platform="both", project_ids=None):
    out = approve_batch_detailed(times, platform, project_ids)
    return out["approved"], out["times"]

def _publish_attempt(q, conn):
    """একটা publish item-এর চেষ্টা। Token না থাকলে waiting_connection;
    token থাকলেও publisher code না থাকলে waiting_publisher — কোনো
    অবস্থাতেই fake done/published নয়।"""
    need = ["youtube", "facebook"] if q["platform"] == "both" else [q["platform"]]
    missing = [n for n in need if not conn.get(n)]
    if missing:
        q["status"] = "ready_waiting_connection"; q["state"] = "waiting"
        q["note"] = ("সময় হয়েছে, ভিডিও ready — কিন্তু " + "/".join(missing) +
                     " এখনো যুক্ত নয়, তাই publish হয়নি। যুক্ত হলেই এই queue থেকে যাবে।")
    elif not PUBLISHER_IMPLEMENTED:
        q["status"] = "waiting_publisher"; q["state"] = "waiting"
        q["note"] = ("Token যুক্ত আছে, কিন্তু আসল publisher (upload code) এখনো "
                     "যুক্ত নয় — তাই publish হয়নি, ভুয়া done দেখানো হচ্ছে না। "
                     "Publisher এলে এই queue থেকেই serially যাবে।")
    else:  # ভবিষ্যতে publisher এলে এখানে আসল upload বসবে
        q["status"] = "waiting_publisher"; q["state"] = "waiting"
        q["note"] = "Publisher চালু হলেই যাবে।"

def publish_due_check():
    """সময় হলে serially একটা item; ব্যর্থ হলে retry/DLQ-তে সরিয়ে পরের
    due item চলবে — পুরো queue আটকাবে না।"""
    now = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    conn = publish_connected(); acted = []
    with LOCK:
        for q in sorted(STORE.get("publish_queue", []), key=lambda x: x["publish_at"]):
            if q["publish_at"] > now:
                continue
            if q["status"] == "ready_waiting_connection":
                need = ["youtube", "facebook"] if q["platform"] == "both" \
                    else [q["platform"]]
                if not all(conn.get(n) for n in need):
                    continue  # এখনো যুক্ত নয়, অপেক্ষাই সৎ অবস্থা
            elif q["status"] == "waiting_publisher":
                if not PUBLISHER_IMPLEMENTED:
                    continue
            elif q["status"] != "approved_ready":
                continue
            if q.get("state") == "retry_wait" and not qe.is_due(q):
                continue
            try:
                _publish_attempt(q, conn)
                acted.append(q)
                break  # serial: একবারে একটা item
            except Exception as e:
                qe.apply_failure(q, e)
                if q["state"] == "dlq":
                    q["status"] = "dlq"
                    q["note"] = "⚠ DLQ: publish ব্যর্থ — " + q["alert_reason"]
                else:
                    q["note"] = (f"publish ব্যর্থ (চেষ্টা {q['attempts']}/{qe.MAX_ATTEMPTS}): {e} "
                                 f"— {q['retry_delay_seconds']} সেকেন্ড পর আবার চেষ্টা হবে")
                acted.append(q)
                continue
        if acted: save_store(STORE)
    return acted
def _fmt_publish_queue():
    q = STORE.get("publish_queue", [])
    if not q: return "Publish queue খালি।"
    conn = publish_connected()
    head = "Publish queue (serial): "
    body = " · ".join(f"{x['publish_at']} {x['topic'][:30]} [{x['status']}]" for x in q[:8])
    if not all(conn.values()):
        tail = " YouTube/Facebook যুক্ত না হওয়া পর্যন্ত ready হয়ে অপেক্ষা করবে, publish হবে না।"
    elif not PUBLISHER_IMPLEMENTED:
        tail = " Token থাকলেও আসল publisher এখনো যুক্ত নয় — waiting_publisher, publish হয়নি।"
    else:
        tail = ""
    return head + body + tail

# ---------- Trigger / scheduler / catch-up / wake (Asia/Dhaka) ----------
def run_trigger(tr, slot=None):
    """Trigger পূর্ণ পথ: topic (auto হলে topic gate) -> project (truth gate)
    -> render queue। শুধু video-package নয়; publish Final OK ছাড়া নয়।"""
    made = []
    for i in range(max(1, min(10, int(tr.get("count", 1))))):
        picked = None
        if not str(tr.get("topic") or "").strip() or \
                str(tr.get("topic")).strip().lower() == "auto":
            picked = pick_auto_topic()
            topic = picked["topic"]
            sources = picked.get("evidence_links") or []
            topic_info = picked
        else:
            topic = tr["topic"]
            sources = tr.get("evidence_links") or tr.get("sources") or \
                ([tr["url"]] if tr.get("url") else [])
            topic_info = {"topic_gate": {
                "decision": "manual", "evidence_links": list(sources),
                "reasons": ["নিজে বাছা trigger বিষয় — auto gate নয়, "
                            "script-এ truth gate চলবে"]}}
        p = create_project(topic, tr.get("kind", "motion"),
                           tr.get("video_type", "tutorial"),
                           tr.get("size", "9:16"), tr.get("style", "auto"),
                           tr.get("emotion", "উৎসাহী"),
                           int(tr.get("seconds", 30)),
                           source=f"trigger {tr.get('time','')}",
                           sources=sources, topic_info=topic_info)
        made.append(p["id"])
        with LOCK:
            _enqueue_queue_item({
                "id": uuid.uuid4().hex[:8], "kind": "video-package",
                "project_id": p["id"], "topic": p["topic"],
                "status": "তৈরি — তাহসানের OK-এর জন্য অপেক্ষা",
                "created": now_str(), **qe.new_item_fields()}, project=p)
            save_store(STORE)
        # voice/render queue পর্যন্ত: scheduler render job তুলবে
        enqueue_render_job(p, source=f"trigger {tr.get('time','')}")
    with LOCK:
        tr["last_run_at"] = now_str()
        tr["last_made_project_ids"] = made
        if slot:
            tr["last_slot_run"] = slot
        save_store(STORE)
    return made

def run_catchup_job(job):
    """একটা missed trigger slot serially চালাও (run_trigger দিয়ে)।"""
    with LOCK:
        tr = qe.trigger_for_job(STORE["triggers"], job)
        if job.get("state") in ("done", "dlq", "running"):
            return job
        job["state"] = "running"
        job["status"] = "catch-up trigger চলছে…"
        save_store(STORE)
    try:
        if not tr:
            raise RuntimeError("catch-up trigger আর নেই (মুছে গেছে)")
        made = run_trigger(tr, slot=job.get("slot"))
        with LOCK:
            qe.apply_success(job, result={"made_project_ids": made,
                                          "slot": job.get("slot")})
            job["status"] = f"catch-up শেষ — {len(made)}টা ভিডিও render queue-তে"
            save_store(STORE)
    except Exception as e:
        with LOCK:
            qe.apply_failure(job, e)
            job["status"] = (f"catch-up ব্যর্থ: {job.get('alert_reason') or e}")
            save_store(STORE)
    return job

def run_ai_retry_job(item):
    """ai-retry item: AI key/quota এলে draft আবার AI দিয়ে বানাও।
    Key না থাকলে attempts না পুড়িয়ে waiting (১ ঘণ্টা পর আবার দেখবে)।"""
    with LOCK:
        proj = next((x for x in STORE["projects"]
                     if x["id"] == item.get("project_id")), None)
        if not proj:
            qe.apply_failure(item, RuntimeError("ai-retry project নেই"))
            item["status"] = "⚠ DLQ: " + item["alert_reason"]
            save_store(STORE)
            return item
        if not _keyed_providers():
            item["state"] = "waiting"
            item["status"] = "অপেক্ষা — AI key নেই, key এলে আবার চেষ্টা হবে"
            item["next_retry_at"] = time.time() + 3600
            save_store(STORE)
            return item
        item["state"] = "running"
        item["status"] = "AI দিয়ে আবার draft চেষ্টা চলছে…"
        save_store(STORE)
    gen = generate_with_truth(proj["topic"], proj["kind"], proj["video_type"],
                              proj["emotion"], proj.get("duration_seconds", 30),
                              sources=proj.get("sources") or [])
    with LOCK:
        if gen["fallback"]:
            err = "; ".join(a["result"] for a in gen["attempts"]
                            if "ব্যর্থ" in a["result"]) or "AI এখনো পাওয়া যায়নি"
            qe.apply_failure(item, RuntimeError(err))
            item["status"] = (f"AI আবার ব্যর্থ (চেষ্টা {item['attempts']}/"
                              f"{qe.MAX_ATTEMPTS}): {err}")
        else:
            scenes, info = expand_to_duration(
                gen["scenes"], proj["topic"],
                proj.get("duration_seconds", 30), proj["emotion"],
                proj["video_type"], proj["kind"],
                sources=proj.get("sources") or [], return_info=True)
            proj["scenes"] = scenes
            proj["script"] = " ".join(x["voice_line"] for x in scenes)
            proj["ai_used"] = gen["used"]
            proj["ai_attempts"] = gen["attempts"]
            proj["truth"] = gen["truth"]
            proj["duration_plan"] = info
            proj["packaging"] = ins.packaging_for(
                proj["topic"], scenes, proj.get("duration_seconds", 30),
                proj["video_type"])
            proj["prompt_pack"] = build_prompt_pack(proj["topic"], scenes)
            proj["packaging"]["prompt_pack_ready"] = True
            proj["packaging"]["prompt_pack_count"] = proj["prompt_pack"]["count"]
            proj.pop("render", None); proj.pop("audio", None)
            proj["render_stale"] = True
            if proj.get("stage") == "final_ok":
                proj["stage"] = "scene"
            vd.direct_project(proj)
            proj["quality"] = quality_gate(
                scenes, proj.get("research"), proj["packaging"],
                audio_score=proj["voice_direction"]["score"])
            proj["total_seconds"] = round(sum(x["seconds"] for x in scenes), 1)
            proj["updated"] = now_str()
            qe.apply_success(item, result={"ai_used": gen["used"],
                                           "project_id": proj["id"]})
            item["status"] = f"AI draft তৈরি হয়েছে ({gen['used']}) — render queue-তে যাবে"
        save_store(STORE)
    if item.get("state") == "done":
        enqueue_render_job(proj, source="ai-retry")
    return item

def scheduler_tick(now=None):
    """এক tick-এর সব কাজ, প্রতিটা আলাদা try-তে: একটা ব্যর্থ হলে বাকি
    বাদ নয়। Return actions dict (test-এ যাচাই করা যায়)।"""
    now = qe.coerce_now(now)
    actions = {"triggers_fired": [], "catchup_enqueued": [],
               "catchup_ran": None, "ai_retry_ran": None,
               "render_started": None, "publish_acted": 0,
               "drive_sync": None, "errors": []}
    def step(name, fn):
        try:
            return fn()
        except Exception as e:
            actions["errors"].append(f"{name}: {type(e).__name__}: {e}"[:240])
            return None
    # ১) ঠিক সময়ের trigger
    def due_triggers():
        hm = now.strftime("%H:%M")
        for tr in list(STORE["triggers"]):
            if not tr.get("enabled", True) or tr.get("time") != hm:
                continue
            slot_dt = now.replace(second=0, microsecond=0)
            if tr.get("last_fired_slot") == qe.fmt_dt(slot_dt):
                continue
            with LOCK:
                qe.mark_trigger_fired(tr, slot_dt, now=now)
                save_store(STORE)
            try:
                run_trigger(tr, slot=qe.fmt_dt(slot_dt))
                actions["triggers_fired"].append(tr["id"])
            except Exception as e:
                with LOCK:
                    tr["last_error"] = f"{type(e).__name__}: {e}"[:240]
                    save_store(STORE)
                actions["errors"].append(f"trigger {tr['id']}: {e}"[:240])
    step("triggers", due_triggers)
    # ২) missed slot catch-up queue + serially একটা চালাও
    def catchup():
        with LOCK:
            status = qe.handle_wake(STORE["triggers"], STORE["queue"],
                                    STORE.get("publish_queue", []), now=now)
            actions["catchup_enqueued"] = status["catchup_enqueued"]
            save_store(STORE)
        job = qe.next_serial_job(STORE["queue"], now=now)
        if job:
            run_catchup_job(job)
            actions["catchup_ran"] = job["id"]
    step("catchup", catchup)
    # ৩) ai-retry due item একটা
    def ai_retry():
        item = next((x for x in STORE["queue"]
                     if x.get("kind") == "ai-retry"
                     and x.get("state") in ("queued", "retry_wait", "waiting")
                     and qe.is_due(x, now.timestamp())), None)
        if item:
            run_ai_retry_job(item)
            actions["ai_retry_ran"] = item["id"]
    step("ai_retry", ai_retry)
    # ৪) queue-render run:false job scheduler তুলবে (একটা করে, thread-এ)
    def render_pick():
        if any(x.get("kind") == "render" and x.get("state") == "running"
               for x in STORE["queue"]):
            return
        job = next((x for x in reversed(STORE["queue"])
                    if x.get("kind") == "render"
                    and x.get("state") in ("queued", "retry_wait")
                    and qe.is_due(x, now.timestamp())), None)
        if job:
            threading.Thread(target=run_render_job, args=(job["id"],),
                             daemon=True).start()
            actions["render_started"] = job["id"]
    step("render", render_pick)
    # ৫) publish due
    def publish():
        actions["publish_acted"] = len(publish_due_check())
    step("publish", publish)
    # ৬) Drive sync একটা (credential না থাকলে waiting-ই থাকবে)
    def drive():
        item = ds.run_next_sync(STORE.setdefault("drive_queue", []))
        if item:
            actions["drive_sync"] = {"id": item["id"], "state": item["state"]}
            with LOCK:
                proj = next((x for x in STORE["projects"]
                             if x["id"] == item.get("project_id")), None)
                if proj:
                    proj["drive_sync"] = {
                        "item_id": item["id"], "state": item["state"],
                        "status": item["status"],
                        "drive_link": item.get("drive_link")}
                save_store(STORE)
    step("drive", drive)
    return actions

def handle_wake_request(token=None, run_tick=True):
    """GET /api/wake-এর logic: token যাচাই, missed slot catch-up queue,
    save; তারপর tick thread-এ serial কাজ শুরু। Return (code, dict)।"""
    if not qe.wake_authorized(token):
        return 401, {"error": "wake token ঠিক নয়"}
    with LOCK:
        status = qe.handle_wake(STORE["triggers"], STORE["queue"],
                                STORE.get("publish_queue", []))
        save_store(STORE)
    status["drive_sync"] = ds.sync_summary(STORE.get("drive_queue", []))
    if run_tick:
        threading.Thread(target=scheduler_tick, daemon=True).start()
    return 200, status

def scheduler():
    while True:
        try:
            scheduler_tick()
        except Exception:
            pass  # tick-এর ভিতরে প্রতিটা ধাপ আলাদা try-তে আছে
        time.sleep(20)


# ---------- সহজ Assistant: বাংলা chat/voice command বুঝে নিজে কাজ করে ----------
# নিয়ম: ভুল transcription থেকেও intent বোঝা; শুধু সত্যি ambiguous হলে ছোট প্রশ্ন।
# এক নির্দেশ = পুরো শেষ করে একবার report; বারবার confirmation নয়।
# শুধু destructive (মুছা) / publish-এর আগে একবার Bangla-তে বুঝে confirm; publish-এ Final OK gate থাকবেই।
_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_BN_NUM = {"এক":1,"দুই":2,"তিন":3,"চার":4,"পাঁচ":5,"ছয়":6,"সাত":7,"আট":8,"নয়":9,"দশ":10,
 "এগারো":11,"বারো":12,"তেরো":13,"চৌদ্দ":14,"পনেরো":15,"ষোলো":16,"সতেরো":17,"আঠারো":18,
 "উনিশ":19,"বিশ":20,"ত্রিশ":30,"চল্লিশ":40,"পঞ্চাশ":50,"ষাট":60,"আধা":0}
# voice transcription-এ প্রায়ই ভুল হওয়া শব্দ -> ঠিক শব্দ (তাহসানের নিজের উদাহরণসহ)
_FIX = {"টিকার":"ট্রিগার","টাইগার":"ট্রিগার","ত্রিগার":"ট্রিগার","ট্রিগের":"ট্রিগার","ট্রিগারটা":"ট্রিগার",
 "বিডিও":"ভিডিও","ভিডো":"ভিডিও","ভিডিওটা":"ভিডিও","বানাউ":"বানাও","বানান":"বানাও","বানাবো":"বানাও",
 "কার্টোন":"কার্টুন","কার্টুনটা":"কার্টুন","ইমোসন":"ইমোশন","ইমোশান":"ইমোশন","সমই":"সময়",
 "মুচো":"মুছো","মুছে":"মুছো","মুছুন":"মুছো","বাদদাও":"বাদ","সিডিউল":"schedule","শিডিউল":"schedule",
 "স্কেজুল":"schedule","টাইমটা":"টাইম","টপিকটা":"টপিক","বিষয়টা":"বিষয়","রেন্ডার":"render",
 "পাবলিশ":"publish","আপলোড":"publish","পোস্ট":"publish","অ্যাপ্রুভ":"approve","এপ্রুভ":"approve","ওকে":"ok","রেন্ডার":"render","ডাউনলোড":"download","উত্সাহী":"উৎসাহী","উৎসাহি":"উৎসাহী",
 "বন্ধুসুলভ":"বন্ধুসুলভ","বিস্ময়":"অবাক","সিরিয়াস":"সিরিয়াস","হাসিখুশি":"হাসিখুশি",
 "টিউটোরিয়াল":"tutorial","খবর":"news","ডকুমেন্টারি":"documentary","বিজ্ঞাপন":"advertising",
 "গল্প":"story","লিস্ট":"list","টপ":"list","মোশন":"motion","সকাল":"সকাল","রাত":"রাত",
 "দুপুর":"দুপুর","বিকেল":"বিকেল","বিকাল":"বিকেল","সন্ধ্যা":"সন্ধ্যা","প্রতিদিন":"প্রতিদিন"}
def _norm(text):
    t = str(text or "").translate(_BN_DIGITS).lower()
    t = re.sub(r"(?<!\d):|:(?!\d)", " ", t)
    t = re.sub(r"[।,!?;'\"()\[\]{}]", " ", t)
    words = [_FIX.get(w, w) for w in t.split()]
    return " ".join(words)
def _has(t, *keys):
    return any(k in t for k in keys)
def _parse_times(t):
    """সকাল ৯টা / রাত ৯:৩০ / নয়টা / 21:00 — duplicate ছাড়া 24h time list।"""
    out, spans = [], []
    def taken(m):
        return any(m.start() < b and m.end() > a for a, b in spans)
    def add(h, mnt=0, period=""):
        h, mnt = int(h), int(mnt)
        if period in ("রাত","সন্ধ্যা","বিকেল","দুপুর") and h < 12: h += 12
        if period == "সকাল" and h == 12: h = 0
        if 0 <= h <= 23 and 0 <= mnt <= 59:
            v = f"{h:02d}:{mnt:02d}"
            if v not in out: out.append(v)
    for m in re.finditer(r"(সকাল|দুপুর|বিকেল|সন্ধ্যা|রাত)?\s*(\d{1,2})[:.](\d{2})", t):
        spans.append(m.span()); add(m.group(2), m.group(3), m.group(1) or "")
    for m in re.finditer(r"(সকাল|দুপুর|বিকেল|সন্ধ্যা|রাত)\s*(\d{1,2})(?:টা|টায়| baje)?", t):
        if taken(m): continue
        spans.append(m.span()); add(m.group(2), 0, m.group(1))
    for m in re.finditer(r"(?<!\d)(\d{1,2})\s*(?:টায়|টা(?!র)|baje|বাজে)(?!\d)", t):
        if taken(m): continue
        spans.append(m.span()); h = int(m.group(1))
        add(h + 12 if 1 <= h <= 7 else h)
    for word, num in _BN_NUM.items():
        if not num: continue
        for m in re.finditer(rf"(সকাল|দুপুর|বিকেল|সন্ধ্যা|রাত)?\s*{word}টা", t):
            if taken(m): continue
            spans.append(m.span()); period = m.group(1) or ""
            if period: add(num, 0, period)
            else: add(num + 12 if 1 <= num <= 7 else num)
    return out
def _emotion_of(t):
    for e in EMOTIONS:
        if e.split()[0] in t: return e
    return None
def _kind_of(t):
    if "কার্টুন" in t or "cartoon" in t: return "cartoon"
    if "motion" in t: return "motion"
    return None
def _vtype_of(t):
    for v in VIDEO_TYPES:
        if v in t: return v
    if "ফোন" in t and "রিভিউ" in t: return "phone-review"
    return None
def _seconds_of(t):
    m = re.search(r"(\d+)\s*(?:মিনিট|minute|min)", t)
    if m:
        v = int(m.group(1)) * 60
        return min(DURATION_OPTIONS, key=lambda x: abs(x - v))
    for word, num in _BN_NUM.items():
        if num and f"{word} মিনিট" in t:
            return min(DURATION_OPTIONS, key=lambda x: abs(x - num * 60))
    m = re.search(r"(\d+)\s*(?:সেকেন্ড|second|sec)", t)
    if m: return min(DURATION_OPTIONS, key=lambda x: abs(x - int(m.group(1))))
    if "এক মিনিট" in t: return 60
    if "আধা মিনিট" in t: return 30
    return None
def _defaults():
    d = STORE["settings"].setdefault("assistant_defaults",
        {"emotion":"উৎসাহী","kind":"motion","video_type":"tutorial","size":"9:16","seconds":30,
         "voice_style":"auto"})
    d.setdefault("voice_style", "auto")
    return d
def _fmt_triggers():
    if not STORE["triggers"]: return "এখন কোনো trigger/time সেট নেই।"
    return "Schedule: " + " · ".join(
        f"{x['time']} ({x.get('topic') or 'auto বিষয়'}, {x.get('count',1)}টা)" for x in STORE["triggers"])
def _reply(reply, action="none", data=None, confirm=None, clarify=None):
    out = {"reply": reply, "action": action, "data": data or {},
           "needs_confirmation": bool(confirm), "needs_clarification": bool(clarify)}
    if confirm: out["confirm"] = confirm
    if clarify: out["clarify"] = clarify
    with LOCK:
        log = STORE.setdefault("assistant_log", [])
        log.append({"at": now_str(), "action": action, "reply": reply[:300]})
        del log[:-50]
        save_store(STORE)
    return out

def assistant_command(raw, confirmed=False):
    """এক নির্দেশে পুরো কাজ; destructive/publish ছাড়া confirmation নয়।"""
    t = _norm(raw)
    if not t:
        return _reply("কিছু শুনতে পাইনি — আবার বলো?", clarify="কী করতে হবে?")
    d = _defaults()
    times = _parse_times(t)
    emotion, kind, vtype, seconds = _emotion_of(t), _kind_of(t), _vtype_of(t), _seconds_of(t)
    wants_delete = _has(t, "মুছো", "বাদ", "delete", "বন্ধ করো", "সরাও", "hatao")
    wants_publish = _has(t, "publish", "আপলোড করো", "ছেড়ে দাও")
    wants_list = _has(t, "দেখাও", "কি কি", "কী কী", "list", "dekhao", "কয়টা", "কখন")
    wants_video = _has(t, "ভিডিও বানাও", "ভিডিও তৈরি", "video banao", "video bana", "ভিডিও করো", "বানাও")
    wants_trigger = _has(t, "ট্রিগার", "trigger", "টাইম", "time", "schedule", "সময় সেট", "প্রতিদিন")

    # --- Clone voice / sample / voice direction (সৎ অবস্থা, লুকানো নয়) ---
    if _has(t, "clone", "ক্লোন", "আমার গলা", "sample", "স্যাম্পল", "ভয়েস sample"):
        c = clone_engine_status()
        if _has(t, "কিভাবে", "কীভাবে", "কি দিতে", "কী দিতে", "record", "রেকর্ড", "পড়বো", "দেবো", "দিবো"):
            lines = " ".join(f"{i+1}) {x['label']}: {x['instruction']}।"
                             for i, x in enumerate(vd.SAMPLE_SECTIONS))
            return _reply("একটাই বড় record লাগবে, ২-৩ মিনিট। " + vd.SAMPLE_GUIDE["instruction"] +
                          " Settings-এ গিয়ে “বড় sample দাও” চাপো। পড়ার অংশগুলো: " + lines,
                          action="clone_sample_guide", data={"tab": "settings", "clone": c})
        return _reply(f"Clone অবস্থা: {c['slots_ready']}/{c['slots_total']} emotion reference তৈরি। {c['note']} {c['storage_note']}",
                      action="clone_status", data={"tab": "settings", "clone": c})
    _style_words = {"documentary": ("documentary voice", "ডকুমেন্টারি voice", "ডকুমেন্টারি গলা"),
                    "podcast": ("podcast voice", "পডকাস্ট voice", "পডকাস্ট গলা"),
                    "storyteller": ("storyteller", "গল্পকার", "গল্পের গলা"),
                    "news": ("news voice", "সংবাদ গলা", "খবরের গলা", "presenter"),
                    "voiceover": ("voiceover", "ভয়েসওভার", "pro voice", "পেশাদার গলা")}
    _vstyle = next((k for k, words in _style_words.items() if _has(t, *words)), None)
    if _vstyle and _has(t, "করো", "দাও", "বদল", "style", "স্টাইল", "গলা", "voice") and not wants_video:
        with LOCK:
            d["voice_style"] = _vstyle
            applied = ""
            if STORE["projects"]:
                proj = STORE["projects"][0]
                proj["voice_style"] = _vstyle; vd.direct_project(proj)
                applied = f" শেষ ভিডিওতেও direction বসিয়েছি ({proj['topic'][:40]})।"
            save_store(STORE)
        return _reply(f"✅ Voice style: {vd.VOICE_STYLES[_vstyle]['label']} — {vd.VOICE_STYLES[_vstyle]['desc']}।{applied}",
                      action="voice_style_set", data={"voice_style": _vstyle})
    if _has(t, "direction দেখাও", "director script", "ভয়েস direction", "উচ্চারণ দেখাও"):
        if not STORE["projects"]:
            return _reply("আগে একটা ভিডিও বানাও, তারপর প্রতি scene-এর voice direction দেখাবো।",
                          action="direction_none")
        proj = STORE["projects"][0]
        if not proj.get("voice_direction"):
            vd.direct_project(proj)
        vdinfo = proj["voice_direction"]
        return _reply(f"Voice direction ({vdinfo['style_label']}, score {vdinfo['score']}/100): " +
                      vdinfo["director_script"][:1200],
                      action="voice_direction", data={"tab": "video", "project_id": proj["id"]})

    # --- Publish queue: একবার batch approve, serially সময়মতো (ঘুমালেও) ---
    wants_approve = _has(t, "approve", "final ok", "সব ok", "সবগুলো ok", "queue সেট", "publish সেট", "publish queue")
    if wants_approve or (wants_publish and _has(t, "সব", "queue", "serial", "একটা করে", "সময়মতো")):
        if not STORE["projects"]:
            return _reply("Approve করার মতো ভিডিও নেই — আগে একটা ভিডিও বানাই?", action="approve_none")
        platform = "youtube" if "youtube" in t or "ইউটিউব" in t else ("facebook" if "facebook" in t or "ফেসবুক" in t else "both")
        only_last = _has(t, "শেষ ভিডিও", "এই ভিডিও", "এটা")
        out = approve_batch_detailed(times or None, platform,
                                   [STORE["projects"][0]["id"]] if only_last else None)
        made, used, skipped = out["approved"], out["times"], out["skipped"]
        skip_note = ""
        if skipped:
            skip_note = (" Approve হয়নি " + str(len(skipped)) + "টা: "
                         + "; ".join(f"{x['topic'][:30]} ({', '.join(x['reasons'])})"
                                     for x in skipped[:3]) + "।")
        if not made:
            return _reply("কোনো ভিডিও approve হয়নি — শুধু rendered + quality-pass "
                          "ভিডিওই approve হবে।" + skip_note + " " + _fmt_publish_queue(),
                          action="approve_not_ready",
                          data={"approved": 0, "skipped": skipped})
        conn = publish_connected()
        if not all(conn.values()):
            honest = " সৎ কথা: YouTube/Facebook এখনো যুক্ত নয়, তাই সময় হলে ready হয়ে অপেক্ষা করবে — যুক্ত হলেই এই queue থেকে একটা করে যাবে, তোমাকে আর approve করতে হবে না।"
        elif not PUBLISHER_IMPLEMENTED:
            honest = " সৎ কথা: token থাকলেও আসল publisher এখনো যুক্ত নয়, তাই waiting_publisher হয়ে থাকবে — publish হয়নি।"
        else:
            honest = ""
        return _reply(f"✅ একবারে {len(made)}টা ভিডিও approve করে publish queue-তে সাজিয়েছি ({', '.join(used)}-এ একটা করে, serially)। "
                      + _fmt_publish_queue() + honest + skip_note,
                      action="publish_approved",
                      data={"approved": len(made), "times": used, "skipped": skipped})
    if wants_publish and wants_list:
        return _reply(_fmt_publish_queue(), action="publish_queue")
    if wants_publish:
        return _reply("Publish queue তৈরি আছে। শুধু বলো “সব approve করে রাত ৯টায় publish সেট করো” — একবার approve করলেই সময়মতো একটা করে যাবে। "
                      "তবে YouTube/Facebook এখনো যুক্ত নয়, যুক্ত না হলে ready হয়ে অপেক্ষা করবে। " + _fmt_publish_queue(),
                      action="publish_explain")

    # --- Full app control: render/audio/open/duplicate/backup/queue/trigger run ---
    last = STORE["projects"][0] if STORE["projects"] else None
    if _has(t, "download", "ডাউনলোড"):
        # download বললে download-এর পথ, render নয়
        if not last:
            return _reply("Download করার ভিডিও নেই।", action="download_none")
        render = last.get("render") or {}
        if render.get("mp4") and Path(render["mp4"]).exists():
            url = f"/api/projects/{last['id']}/mp4"
            return _reply(f"⬇ MP4 তৈরি আছে: {url} — এই link-এ চাপলেই "
                          f"“{last['topic'][:50]}” download হবে।",
                          action="download_ready",
                          data={"project_id": last["id"], "download_url": url})
        return _reply("MP4 এখনো তৈরি হয়নি, তাই download-এর link নেই। "
                      "আগে বলো “render করো”, তৈরি হলে download link দেবো।",
                      action="download_not_ready",
                      data={"project_id": last["id"]})
    if _has(t, "render", "mp4 বানাও"):
        if not last: return _reply("Render করার ভিডিও নেই।", action="render_none")
        action, job = enqueue_render_job(last, source="assistant")
        if action == "return_previous":
            return _reply(f"🎞 “{last['topic'][:50]}” আগেই তৈরি — একই content "
                          "আবার render করিনি। Download: "
                          f"/api/projects/{last['id']}/mp4",
                          action="render_already_done",
                          data={"project_id": last["id"],
                                "download_url": f"/api/projects/{last['id']}/mp4"})
        if action == "enqueued":
            threading.Thread(target=run_render_job, args=(job["id"],),
                             daemon=True).start()
        return _reply(f"🎞 “{last['topic'][:50]}” render "
                      + ("শুরু করেছি" if action == "enqueued" else "আগেই queue-তে আছে")
                      + "। শেষ হলে MP4 download করা যাবে।",
                      action="render_started", data={"project_id": last["id"], "tab": "video"})
    if _has(t, "voice বানাও", "audio বানাও", "গান বসাও", "music বসাও"):
        if not last: return _reply("ভিডিও নেই।", action="audio_none")
        try:
            audio = build_project_audio(last)
            with LOCK:
                last["audio"] = {k: audio[k] for k in ("seconds", "sync_plan", "voice_route", "honest_note", "clone_used_scenes")}
                save_store(STORE)
            return _reply(f"🎙 Voice+music তৈরি ({audio['seconds']} সেকেন্ড)। {audio['honest_note']}", action="audio_done",
                          data={"project_id": last["id"]})
        except Exception as e:
            return _reply(f"Voice বানাতে সমস্যা: {e}", action="audio_fail")
    if _has(t, "খোলো", "খুলো", "open") and _has(t, "ভিডিও", "project", "প্রজেক্ট", "শেষ"):
        if not last: return _reply("খোলার মতো ভিডিও নেই।", action="open_none")
        return _reply(f"খুলছি: “{last['topic'][:60]}”।", action="open_project",
                      data={"project_id": last["id"], "tab": "video"})
    if _has(t, "কপি করো", "duplicate"):
        if not last: return _reply("কপি করার ভিডিও নেই।", action="dup_none")
        q = duplicate_project(last)
        return _reply(f"✅ কপি হয়েছে: “{q['topic'][:60]}”। কপির নিজের render "
                      "আলাদা হবে, আগের MP4 share হবে না।",
                      action="duplicated", data={"project_id": q["id"]})
    if wants_delete and _has(t, "ভিডিও", "project", "প্রজেক্ট") and not wants_trigger:
        if not last: return _reply("মুছার ভিডিও নেই।", action="delete_none")
        if not confirmed:
            return _reply(f"বুঝেছি: শেষ ভিডিও “{last['topic'][:50]}” মুছে ফেলবো। ঠিক আছে?",
                          action="project_delete_confirm", confirm={"command": raw})
        with LOCK:
            STORE["projects"] = [x for x in STORE["projects"] if x["id"] != last["id"]]
            save_store(STORE)
        return _reply("✅ ভিডিও মুছে ফেলেছি।", action="project_deleted")
    if _has(t, "queue দেখাও", "কাজের লাইন", "queue list"):
        alerts = queue_summary()["alerts"]
        alert_note = (" ⚠ Alert: " + "; ".join(
            f"{a['topic'][:30]} — {a['reason'][:80]}" for a in alerts[:3]) + "।") if alerts else ""
        if not STORE["queue"]: return _reply("Queue খালি। " + _fmt_publish_queue() + alert_note, action="queue_list")
        return _reply("Queue: " + " · ".join(f"{q['topic'][:30]} [{q['status']}]" for q in STORE["queue"][:6])
                      + "। " + _fmt_publish_queue() + alert_note, action="queue_list")
    if _has(t, "trigger চালাও", "এখনই চালাও", "trigger run"):
        if not STORE["triggers"]: return _reply("Trigger নেই — আগে time সেট করো।", action="trigger_none")
        tr = next((x for x in STORE["triggers"] if x["time"] in times), STORE["triggers"][0])
        made = run_trigger(tr)
        return _reply(f"✅ {tr['time']}-এর trigger এখনই চালিয়েছি, {len(made)}টা "
                      "ভিডিও তৈরি হয়ে render queue-তে গেছে। Publish তোমার "
                      "Final OK ছাড়া হবে না।",
                      action="trigger_ran", data={"made": made})
    if _has(t, "trigger বন্ধ", "trigger চালু", "pause", "resume"):
        on = _has(t, "চালু", "resume")
        with LOCK:
            for x in STORE["triggers"]:
                if not times or x["time"] in times: x["enabled"] = on
            save_store(STORE)
        return _reply(("✅ Trigger চালু করেছি। " if on else "⏸ Trigger বন্ধ করেছি। ") + _fmt_triggers(),
                      action="trigger_toggle")
    if _has(t, "backup", "ব্যাকআপ"):
        d = BASE / "data" / "backups"; d.mkdir(parents=True, exist_ok=True)
        f = d / f"store-{datetime.now(TZ).strftime('%Y%m%d-%H%M%S')}.json"
        with LOCK: f.write_text(json.dumps(STORE, ensure_ascii=False, indent=1), encoding="utf-8")
        return _reply(f"✅ Backup নিয়েছি ({len(STORE['projects'])} project, "
                      f"{len(STORE['triggers'])} trigger)। সৎ সতর্কতা: backup "
                      "server-এর disk-এ আছে, redeploy-এ মুছতে পারে — "
                      "/api/store/export link থেকে download করে ফোনে রেখে দাও।",
                      action="backup",
                      data={"download_url": "/api/store/export",
                            "backup_file": f.name})
    if _has(t, "আওয়াজ বাড়াও", "জোরে বলো", "volume বাড়াও"):
        return _reply("🔊 আওয়াজ বাড়িয়ে দিলাম, এখন জোরে স্পষ্ট শুনবে।", action="voice_volume",
                      data={"client_action": "volume_up"})
    if _has(t, "আওয়াজ কমাও", "আস্তে বলো", "volume কমাও"):
        return _reply("🔉 আওয়াজ কমিয়ে দিলাম।", action="voice_volume",
                      data={"client_action": "volume_down"})
    if _has(t, "মুখে বলা বন্ধ", "চুপ করো", "voice বন্ধ"):
        return _reply("ঠিক আছে, মুখে বলা বন্ধ — লিখে উত্তর দেবো।", action="voice_off",
                      data={"client_action": "speak_off"})
    if _has(t, "মুখে বলো চালু", "voice চালু", "কথা বলো"):
        return _reply("🔊 মুখে বলা চালু করলাম।", action="voice_on",
                      data={"client_action": "speak_on"})
    if _has(t, "settings খোলো", "সেটিংস"):
        return _reply("⚙️ Settings খুলছি।", action="open_tab", data={"tab": "settings"})
    if _has(t, "schedule খোলো", "trigger খোলো"):
        return _reply("⏰ Schedule খুলছি।", action="open_tab", data={"tab": "schedule"})

    # --- destructive: মুছা — একবার confirm, তারপর পুরো শেষ ---
    if wants_delete and (wants_trigger or times or _has(t, "সব")):
        targets = [x for x in STORE["triggers"] if not times or x["time"] in times]
        if not targets:
            return _reply("মুছার মতো trigger পাইনি। " + _fmt_triggers(), action="trigger_delete_none")
        if not confirmed:
            return _reply(f"বুঝেছি: {', '.join(x['time']+'-এর trigger' for x in targets)} মুছে ফেলবো। ঠিক আছে?",
                          action="trigger_delete_confirm", confirm={"command": raw})
        with LOCK:
            ids = {x["id"] for x in targets}
            STORE["triggers"] = [x for x in STORE["triggers"] if x["id"] not in ids]
            save_store(STORE)
        return _reply(f"✅ মুছে ফেলেছি: {', '.join(x['time'] for x in targets)}। " + _fmt_triggers(),
                      action="trigger_deleted", data={"deleted": sorted(ids)})

    # --- trigger/time সেট (এক বা একাধিক time এক নির্দেশে) ---
    if wants_trigger and times and not wants_list:
        count_m = re.search(r"(\d+)\s*টা ভিডিও", t)
        count = max(1, min(10, int(count_m.group(1)))) if count_m else 1
        topic_m = re.search(r"বিষয়[:\s]+(.+?)(?:\s+প্রতিদিন|\s+ট্রিগার|$)", t)
        topic = topic_m.group(1).strip()[:200] if topic_m else ""
        made, existed = [], []
        with LOCK:
            for tm in times:
                if any(x["time"] == tm for x in STORE["triggers"]):
                    existed.append(tm); continue
                tr = {"id": uuid.uuid4().hex[:8], "time": tm, "topic": topic,
                      "kind": kind or d["kind"], "video_type": vtype or d["video_type"],
                      "size": d["size"], "style": "auto",
                      "emotion": emotion or d["emotion"], "count": count,
                      "seconds": seconds or d["seconds"], "enabled": True}
                STORE["triggers"].append(tr); made.append(tm)
            STORE["triggers"].sort(key=lambda x: x["time"]); save_store(STORE)
        parts = []
        if made: parts.append(f"✅ Trigger সেট হয়েছে: {', '.join(made)} (প্রতিদিন, {count}টা ভিডিও, emotion {emotion or d['emotion']})")
        if existed: parts.append(f"আগে থেকেই ছিল: {', '.join(existed)}")
        return _reply(" ".join(parts) + "। " + _fmt_triggers(), action="trigger_added",
                      data={"added": made, "existed": existed})

    # --- schedule/trigger list ---
    if (wants_trigger or "schedule" in t) and wants_list:
        return _reply(_fmt_triggers(), action="trigger_list",
                      data={"triggers": STORE["triggers"]})

    # --- emotion/style/kind/type বদল (পরের ভিডিওর জন্য, বললে শেষ ভিডিওতেও) ---
    size_m = re.search(r"(9:16|16:9|1:1|4:5)", t)
    if (emotion or kind or vtype or seconds or size_m) and _has(t, "ইমোশন", "emotion", "করো", "দাও", "বদল", "style", "স্টাইল", "size", "সাইজ") and not wants_video:
        with LOCK:
            if emotion: d["emotion"] = emotion
            if kind: d["kind"] = kind
            if vtype: d["video_type"] = vtype
            if seconds: d["seconds"] = seconds
            if size_m: d["size"] = size_m.group(1)
            applied = ""
            if _has(t, "এই ভিডিও", "শেষ ভিডিও", "এটার") and STORE["projects"]:
                p = STORE["projects"][0]
                if emotion: p["emotion"] = emotion
                if kind: p["kind"] = kind
                if vtype: p["video_type"] = vtype
                p["updated"] = now_str(); applied = f" শেষ ভিডিওতেও বসিয়েছি ({p['topic'][:40]})।"
            save_store(STORE)
        return _reply(f"✅ সেট হয়েছে: emotion {d['emotion']}, ধরন {d['kind']}, type {d['video_type']}, {d['seconds']} সেকেন্ড, voice style {vd.VOICE_STYLES[d.get('voice_style','auto')]['label']}।{applied}",
                      action="defaults_set", data={"defaults": dict(d)})

    # --- ভিডিও বানাও (বিষয়সহ / auto) ---
    if wants_video:
        topic = ""
        m = re.search(r"(?:বিষয়|topic)[:\s]+(.+)$", t)
        if m: topic = m.group(1).strip()
        if not topic:
            m = re.search(r"^(.+?)\s+নিয়ে\s+(?:একটা\s+)?(?:\S+\s+মিনিটের\s+|\d+\s*(?:মিনিটের|সেকেন্ডের)\s+)?(?:কার্টুন\s+|motion\s+)?ভিডিও", t)
            if m: topic = m.group(1).strip()
        if not topic:
            m = re.search(r"ভিডিও বানাও[:\s]+(.+)$", t)
            if m and not _has(m.group(1), "কার্টুন", "motion"): topic = m.group(1).strip()
        auto = _has(t, "auto", "ট্রেন্ডিং", "আজকের", "নিজে বেছে", "তুমি বেছে")
        if not topic and not auto:
            return _reply("ভিডিও বানাবো — বিষয়টা বলো, নাকি আজকের auto বিষয়ে বানাবো?",
                          action="video_clarify", clarify="বিষয় নাকি auto?")
        picked = None
        if auto and not topic:
            picked = pick_auto_topic(); topic = picked["topic"]
        # নির্দেশের শব্দ বিষয় থেকে পরিষ্কার
        topic = re.sub(r"\b(কার্টুন|motion|tutorial|news|story|list|documentary|advertising)\b", "", topic).strip(" -") or topic
        p = create_project(topic[:200], kind or d["kind"], vtype or d["video_type"], d["size"],
                           "auto", emotion or d["emotion"], seconds or d["seconds"], source="assistant",
                           voice_style=_vstyle or d.get("voice_style", "auto"),
                           sources=(picked.get("evidence_links") if picked else None),
                           topic_info=picked)
        with LOCK:
            _enqueue_queue_item({"id": uuid.uuid4().hex[:8], "kind": "video-package",
                "project_id": p["id"], "topic": p["topic"],
                "status": "তৈরি — তাহসানের OK-এর জন্য অপেক্ষা", "created": now_str(),
                **qe.new_item_fields()}, project=p)
            save_store(STORE)
        truth_note = ""
        if p.get("truth", {}).get("dropped"):
            truth_note = (f" Truth gate-এ {len(p['truth']['dropped'])}টা unverified "
                          "দাবি বাদ গেছে।")
        warn_note = ""
        if picked and picked.get("warning"):
            warn_note = " " + picked["warning"]
        if p.get("duration_plan", {}).get("warnings"):
            warn_note += " " + p["duration_plan"]["warnings"][0]
        return _reply(f"✅ ভিডিও তৈরি: “{p['topic']}” — {len(p['scenes'])} scene, emotion {p['emotion']}, "
                      f"AI: {p['ai_used']}" + (f", বিষয় এসেছে {picked['source']} থেকে" if picked else "") +
                      f", quality {p['quality']['score']}/100, দৈর্ঘ্য {p['duration_seconds']} সেকেন্ড "
                      f"(scene মোট {p['total_seconds']:.0f} সেকেন্ড)। "
                      + (p["render_estimate"]["note"] + " " if p["duration_seconds"] > 60 else "")
                      + "Queue-তে আছে, তোমার OK-এর জন্য অপেক্ষা।"
                      + truth_note + warn_note,
                      action="video_created", data={"project_id": p["id"], "topic": p["topic"],
                      "scenes": len(p["scenes"]), "ai_used": p["ai_used"]})

    # --- auto idea / trending list ---
    if _has(t, "আইডিয়া", "idea", "ট্রেন্ডিং", "trending", "বিষয় দেখাও", "আজকের বিষয়"):
        items = fetch_trending()
        top = items[:5]
        return _reply("আজকের auto বিষয় (trending থেকে, তোমাকে idea দিতে হবে না): " +
                      " · ".join(f"{x['title']} [{x['source']}, score {x['score']}]" for x in top),
                      action="topic_list", data={"topics": top})
    if _has(t, "instruction যোগ", "নিয়ম যোগ", "instruction add"):
        m = re.search(r"(?:যোগ করো|যোগ)[:\s]+(.+)$", str(raw))
        text = (m.group(1).strip() if m else "")
        if not text:
            return _reply("কোন instruction যোগ করবো, লেখাটা বলো।", action="instruction_clarify",
                          clarify="instruction-এর লেখা?")
        item = add_custom_instruction(text)
        return _reply(f"✅ Instruction যোগ হয়েছে, এখন থেকে app-এর সব AI এটা মানবে: “{item['text'][:120]}”",
                      action="instruction_added", data={"instruction": item, "tab": "settings"})
    if _has(t, "instruction", "ইনস্ট্রাকশন", "stage গুলো", "ধাপের নিয়ম"):
        eff = effective_stages()
        return _reply("App-এর AI-দের জন্য ৮ stage-এর instruction backend-এ আছে: " +
                      " · ".join(f"{i+1}) {x['title']} ({len(x['rules'])} নিয়ম"
                                 + (f"+{x['custom_count']} যোগ করা" if x["custom_count"] else "")
                                 + (", বদলানো" if x["edited"] else "") + ")"
                                 for i, x in enumerate(eff)) +
                      "। Settings-এ গিয়ে যেকোনোটা বদলাতে/যোগ করতে পারো, বা বলো “instruction যোগ করো: …”।",
                      action="instructions", data={"tab": "settings",
                      "stages": [{"id": x["id"], "title": x["title"]} for x in eff]})
    if _has(t, "packaging", "title দেখাও", "tags", "ট্যাগ", "thumbnail"):
        if not STORE["projects"]:
            return _reply("আগে একটা ভিডিও বানাও, তারপর title/tags/thumbnail দেখাবো।", action="packaging_none")
        proj0 = STORE["projects"][0]
        pk = proj0.get("packaging") or ins.packaging_for(
            proj0["topic"], proj0["scenes"], proj0.get("duration_seconds", 30))
        if not proj0.get("prompt_pack"):
            with LOCK:
                proj0["prompt_pack"] = build_prompt_pack(proj0["topic"], proj0["scenes"])
                pk["prompt_pack_ready"] = True
                pk["prompt_pack_count"] = proj0["prompt_pack"]["count"]
                proj0["packaging"] = pk
                save_store(STORE)
        return _reply(f"Title: {pk['chosen_title']}। Thumbnail লেখা: {pk['thumbnail']['text']}। "
                      f"Tags: {', '.join(pk['tags'][:8])}। Hashtags: {' '.join(pk['hashtags'])}। "
                      f"Ready prompt pack তৈরি আছে ({proj0['prompt_pack']['count']} scene-এর prompt, "
                      f"/api/projects/{proj0['id']}/prompt-pack)। "
                      f"Pinned comment: {pk['pinned_comment']}",
                      action="packaging",
                      data={"packaging": pk,
                            "prompt_pack_url": f"/api/projects/{proj0['id']}/prompt-pack",
                            "thumbnail_url": f"/api/projects/{proj0['id']}/thumbnail.png"})
    if _has(t, "research দেখাও", "গবেষণা দেখাও", "কেন এই বিষয়"):
        if not STORE["projects"]:
            return _reply("আগে একটা ভিডিও বানাও, তারপর research প্রমাণ দেখাবো।", action="research_none")
        rs = STORE["projects"][0].get("research") or ins.research_score(STORE["projects"][0]["topic"])
        return _reply(f"Research score {rs['score']}/100 ({rs['verdict']}), source: {rs['source']}। "
                      f"Angle: {rs['chosen_angle']}। Keyword: {rs['keyword_plan']['primary']}। "
                      f"প্রমাণ: {rs['evidence']['note']}",
                      action="research", data={"research": rs})
    if _has(t, "নিয়ম", "rules", "gate"):
        return _reply("Strict নিয়ম: " + " ".join(f"{i+1}) {r}" for i, r in enumerate(RULES)),
                      action="rules", data={"rules": RULES})
    # --- status/help/project list ---
    if _has(t, "status", "অবস্থা", "কি চলছে", "কী চলছে"):
        ready = [p["name"] for p in provider_status(_provider_order()) if p["key_set"]]
        drive = ds.sync_summary(STORE.get("drive_queue", []))
        return _reply(f"AI key আছে: {', '.join(ready) if ready else 'কারো key নেই, template draft চলবে'}"
                      " (key থাকা মানেই চালু প্রমাণ নয়, আসল call-এ যাচাই হয়)। "
                      f"Project {len(STORE['projects'])}টা, queue {len(STORE['queue'])}টা। "
                      f"Drive sync: {drive['note']} " + _fmt_triggers(),
                      action="status")
    if _has(t, "project", "প্রজেক্ট") and wants_list:
        if not STORE["projects"]: return _reply("এখনো কোনো project নেই।", action="project_list")
        return _reply("Project: " + " · ".join(p["topic"][:40] for p in STORE["projects"][:5]),
                      action="project_list", data={"projects": [p["id"] for p in STORE["projects"][:5]]})
    if _has(t, "help", "সাহায্য", "কি পারো", "কী পারো", "কিভাবে"):
        return _reply("বললেই হবে: “সকাল ৯টা আর রাত ৯টায় trigger সেট করো”, “ফ্রি AI নিয়ে ভিডিও বানাও”, "
                      "“কার্টুন ভিডিও বানাও, emotion হাসিখুশি”, “schedule দেখাও”, “clone অবস্থা বলো”, “documentary voice style করো”।",
                      action="help")
    # --- সাধারণ কথা/প্রশ্ন: সত্যিকারের helpful assistant ---
    if _has(t, "আসসালামু", "হ্যালো", "হাই", "hello", "কেমন আছো", "কেমন আছেন"):
        return _reply("ওয়ালাইকুম আসসালাম! আমি ভালো আছি। বলো, আজ কী করবো — ভিডিও বানাবো, trigger সেট করবো, নাকি schedule দেখাবো?", action="greeting")
    if _has(t, "ধন্যবাদ", "thanks", "শুকরিয়া"):
        return _reply("স্বাগতম! আর কিছু লাগলে শুধু বলো, আমি করে দেবো।", action="thanks")
    if _has(t, "কয়টা বাজে", "সময় কত", "আজ কি বার", "আজ কী বার", "তারিখ"):
        return _reply(f"এখন ঢাকার সময় {now_str()}।", action="time")
    if _has(t, "তুমি কে", "তোমার নাম"):
        return _reply("আমি মোশন কারিগরের assistant। তুমি বললেই ভিডিও, trigger, schedule — সব কাজ আমি নিজে করি।", action="identity")
    # command নয় এমন প্রশ্নে AI দিয়ে ছোট, সহজ বাংলায় উত্তর (key থাকলে)
    if _has(t, "কি", "কী", "কেন", "কিভাবে", "কীভাবে", "কখন", "কোথায়", "কোন", "বলো তো", "?") or len(t.split()) >= 4:
        for pid in _provider_order():
            st = next((x for x in provider_status() if x["id"] == pid), None)
            if not st or not st["key_set"]: continue
            try:
                ans = call_provider(pid,
                    "তুমি মোশন কারিগর app-এর বন্ধুসুলভ assistant। ব্যবহারকারী সহজ বাংলায় কথা বলে, "
                    "voice transcription-এ ভুল থাকতে পারে — আসল মানেটা বুঝে নাও। "
                    "সর্বোচ্চ ৩-৪ লাইনে সহজ, স্পষ্ট বাংলায় উত্তর দাও। ভিডিও/trigger/schedule-এর "
                    "কাজ হলে বলো শুধু বললেই তুমি করে দেবে। App-এর instruction মেনে চলো:\n" + effective_prompt_block(["schedule_automation","quality_gates"])[:2000] + "\nপ্রশ্ন: " + str(raw)[:500])
                ans = re.sub(r"[*#`]", "", ans).strip()
                if ans:
                    return _reply(ans[:900], action="ai_answer", data={"provider": pid})
            except Exception:
                continue
    # সত্যি ambiguous — ভুল কাজ না করে ছোট প্রশ্ন
    return _reply(f"ঠিক বুঝিনি: “{str(raw)[:60]}” — ভিডিও বানাবো, trigger সেট করবো, নাকি schedule দেখাবো?",
                  action="clarify", clarify="ভিডিও / trigger / schedule?")


# ---------- জোরে, স্পষ্ট বাংলা voice output (assistant-এর মুখের উত্তর) ----------
# ক্রম: Gemini TTS (key থাকলে, সবচেয়ে স্পষ্ট) -> Google free Bangla TTS -> client native/web speech।
# Gemini PCM peak-normalize করে জোরে করা হয়, যাতে দুর্বল/ভেজা না শোনায়।
import io, struct, wave as _wave
def _pcm_to_loud_wav(pcm, rate=24000):
    n = len(pcm)//2
    if not n: raise ValueError("empty pcm")
    samples = list(struct.unpack(f"<{n}h", pcm[:n*2]))
    peak = max(1, max(abs(x) for x in samples))
    rms = (sum(x*x for x in samples)/len(samples)) ** 0.5 or 1
    # RMS target -15 dBFS (জোরে, স্পষ্ট), peak clip নয়
    gain = min(24.0, (0.18*32767)/rms, (0.97*32767)/peak)
    samples = [max(-32767, min(32767, int(x*gain))) for x in samples]
    buf = io.BytesIO()
    with _wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return buf.getvalue(), round(gain, 2)

def _ffmpeg_exe():
    """ffmpeg: system-এরটা, না হলে imageio-ffmpeg-এর bundled binary।"""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None

def _is_quota_error(e):
    code = getattr(e, "code", None) or getattr(e, "status", None)
    text = str(e).lower()
    return code == 429 or "429" in text or "quota" in text or \
        "resource_exhausted" in text or "rate limit" in text

def _gemini_tts(text, direction=None):
    # Render env-এ ভুল করে quote/spaceসহ key বসলে পরিষ্কার করে নাও
    key = os.environ.get("GEMINI_API_KEY", "").strip().strip('"').strip("'").strip()
    if not key: raise ValueError("no gemini key")
    voice = os.environ.get("GEMINI_TTS_VOICE", "Kore")
    d = direction or {}
    # Script type অনুযায়ী delivery: instruction script-এর সাথেই Gemini TTS-এ যায়,
    # যাতে professional মানের voice হয় (শুধু লেখা পড়া নয়)।
    style_guide = {
        "documentary": "গম্ভীর, ধীর, গভীর documentary narrator-এর মতো",
        "news": "সংবাদ উপস্থাপকের মতো স্পষ্ট, আত্মবিশ্বাসী, পরিষ্কার উচ্চারণে",
        "storyteller": "গল্পকারের মতো স্বাভাবিক, আবেগী, টানটান",
        "podcast": "কাছের মানুষের সঙ্গে আড্ডার মতো স্বাভাবিক ওঠানামায়",
        "tutorial": "বন্ধুর মতো প্রাণবন্ত, সহজ করে বোঝানোর ভঙ্গিতে",
        "voiceover": "পেশাদার voiceover শিল্পীর মতো জোরালো ও স্পষ্ট",
        "cartoon": "প্রাণবন্ত কার্টুন চরিত্রের মতো মজার টানে",
    }.get(d.get("style", ""), "বন্ধুসুলভ, প্রাণবন্ত পেশাদার ভঙ্গিতে")
    prompt = ("তুমি একজন পেশাদার বাংলা voiceover শিল্পী। নিচে 'SCRIPT:'-এর পরের লেখাটাই শুধু বলবে, "
              "এই instruction নিজে পড়বে না। "
              f"Delivery: {style_guide} ({d.get('style_label','বন্ধুসুলভ')} ধাঁচ), "
              f"emotion {d.get('emotion','বন্ধুসুলভ')}, energy {d.get('energy','মাঝারি')}। "
              f"গতি স্বাভাবিকের {d.get('rate',1.0)} গুণ (প্রায় {d.get('wpm_target',145)} শব্দ/মিনিট), "
              f"pitch স্বাভাবিকের {d.get('pitch',1.0)} গুণ, সুরের ওঠানামা: {d.get('contour','স্বাভাবিক ওঠানামা')}। "
              f"শুরুতে {d.get('pause_before',0.2)} সেকেন্ড, বাক্যের ফাঁকে স্বাভাবিক বিরতি, "
              f"শেষে {d.get('pause_after',0.35)} সেকেন্ড বিরতি; {d.get('breath','ছোট বিরতিতে শ্বাস')}। "
              + (f"এই শব্দগুলোতে স্পষ্ট জোর দাও: {', '.join(d.get('emphasis') or [])}। " if d.get("emphasis") else "")
              + (("পুরো script একটানা বলবে, scene অনুযায়ী emotion বদলাবে এই ক্রমে: "
                  + " -> ".join(str(e) for e in d["scene_emotions"])
                  + "; scene-এর ফাঁকে ছোট স্বাভাবিক বিরতি। ")
                 if d.get("scene_emotions") else "")
              + "সংখ্যা ও ইংরেজি নাম পরিষ্কার উচ্চারণে, কোনো জড়তা/তোতলানো/অকারণ ফাঁক নয়, "
                "রোবোটিক নয় — মানুষের মতো fluent, আত্মবিশ্বাসী।\nSCRIPT: " + text)
    # মূল voice Gemini AI Studio TTS; এক model quota/retire হলে পরের Gemini model
    models = [os.environ.get("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts"),
              "gemini-3.1-flash-tts-preview",
              "gemini-2.5-pro-preview-tts"]
    last = None
    for model in dict.fromkeys(models):
        try:
            d = _http_json(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                {"contents": [{"parts": [{"text": prompt}]}],
                 "generationConfig": {"responseModalities": ["AUDIO"],
                   "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}},
                {"x-goog-api-key": key}, timeout=60)
            part = d["candidates"][0]["content"]["parts"][0]["inlineData"]
            pcm = base64.b64decode(part["data"])
            rate = 24000
            m = re.search(r"rate=(\d+)", part.get("mimeType", ""))
            if m: rate = int(m.group(1))
            wav, gain = _pcm_to_loud_wav(pcm, rate)
            return wav, "audio/wav", f"gemini-tts model={model} gain={gain}"
        except Exception as e:
            last = e
            if _is_quota_error(e):
                # quota শেষ: অন্য model ঘুরিয়ে quota আর পোড়ানো নয়, থামো
                raise VoiceGateError(
                    f"Gemini TTS quota শেষ (model={model}): {e} — অন্য model "
                    "চেষ্টা করে quota পোড়ানো হয়নি, quota reset হলে আবার হবে।")
    raise last

def _cartesia_tts(text, direction=None):
    """Cartesia Sonic TTS (CARTESIA_API_KEY env থাকলে)। Default ছেলেদের voice
    (Daniel - Modern Assistant); CARTESIA_VOICE_ID env দিয়ে বদলানো যায়।"""
    key = os.environ.get("CARTESIA_API_KEY", "").strip().strip('"').strip("'").strip()
    if not key: raise ValueError("no cartesia key (CARTESIA_API_KEY env নেই)")
    voice_id = os.environ.get("CARTESIA_VOICE_ID",
                              "47c38ca4-5f35-497b-b1a3-415245fb35e1").strip()
    model = os.environ.get("CARTESIA_MODEL", "sonic-3.5").strip()
    payload = {"model_id": model, "transcript": text,
               "voice": {"mode": "id", "id": voice_id},
               "output_format": {"container": "mp3", "sample_rate": 44100,
                                 "bit_rate": 128000},
               "language": "bn"}
    req = urllib.request.Request(
        "https://api.cartesia.ai/tts/bytes",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key,
                 "Cartesia-Version": "2026-03-01",
                 "User-Agent": "MotionKarigor/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            audio = r.read()
    except urllib.error.HTTPError as e:
        body = e.read(500).decode("utf-8", "ignore") if e.fp else ""
        raise HttpJsonError(e.code, re.sub(r"\s+", " ", body)[:200]) from None
    if len(audio) < 500: raise ValueError("cartesia tts empty")
    return audio, "audio/mpeg", f"cartesia-tts model={model} voice={voice_id[:8]}"


def _google_tts(text, direction=None):
    # free, key লাগে না; লম্বা লেখা টুকরো করে সবগুলো জোড়া (নীরব কাটা নয়)
    chunks, cur = [], ""
    for word in str(text).split():
        while len(word) > 180:  # একটানা লম্বা শব্দও ভাগ হবে, বাদ নয়
            if cur:
                chunks.append(cur); cur = ""
            chunks.append(word[:180]); word = word[180:]
        if len(cur) + len(word) + 1 > 180:
            chunks.append(cur); cur = word
        else:
            cur = (cur + " " + word).strip()
    if cur: chunks.append(cur)
    if not chunks:
        raise ValueError("google tts: লেখা খালি")
    audio = b""
    for c in chunks:
        url = ("https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl=bn&q="
               + urllib.parse.quote(c))
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            audio += r.read()
    if len(audio) < 500: raise ValueError("google tts empty")
    return audio, "audio/mpeg", f"google-free-tts chunks={len(chunks)}"

LAST_TTS_ERRORS = []
class VoiceGateError(RuntimeError):
    """নির্দিষ্ট voice পাওয়া যায়নি — robotic fallback দিয়ে চুপচাপ এগোনো নয়।"""

def fixed_voice_route():
    """Settings-এ বেছে রাখা নির্দিষ্ট voice route (default Gemini TTS)।
    'google-free' শুধু তাহসান নিজে বাছলেই; quota শেষে নিজে থেকে নয়।"""
    route = str((STORE.get("settings") or {}).get("fixed_voice") or "gemini").lower()
    return route if route in ("gemini", "google-free", "clone", "cartesia") else "gemini"

def voice_route_plan(proj=None):
    """Video তৈরির আগেই স্পষ্ট: কোন route-এ voice আসবে, ব্যর্থ হলে কী হবে।
    Clone fixed বাছা থাকলে engine না থাকার আগাম সতর্কতা এখানেই।"""
    route = fixed_voice_route()
    clone = clone_engine_status()
    warning = ""
    if route == "clone" and not clone["engine_ready"]:
        warning = ("⚠ Clone voice বাছা আছে কিন্তু clone engine এখনো যুক্ত নয় — "
                   "voice তৈরি থামবে, Gemini/Google দিয়ে চুপচাপ বদলে যাবে না। "
                   + clone["note"])
    elif route == "gemini" and not os.environ.get("GEMINI_API_KEY", "").strip():
        warning = "⚠ Gemini voice বাছা আছে কিন্তু GEMINI_API_KEY নেই — voice থামবে।"
    elif route == "google-free":
        warning = "Google free voice তুমি নিজে বেছেছো — মান Gemini-র চেয়ে কম হতে পারে।"
    elif route == "cartesia" and not os.environ.get("CARTESIA_API_KEY", "").strip():
        warning = "⚠ Cartesia voice বাছা আছে কিন্তু CARTESIA_API_KEY নেই — Render Environment-এ key বসাতে হবে, নাহলে voice থামবে।"
    return {"fixed_voice": route,
            "route_label": {"gemini": "Gemini TTS (Google AI Studio)",
                            "google-free": "Google free TTS (তুমি নিজে বেছেছো)",
                            "clone": "তোমার clone voice",
                            "cartesia": "Cartesia Voice (ছেলেদের voice)"}[route],
            "clone_engine_ready": clone["engine_ready"],
            "warning": warning,
            "mode": ("scene ধরে (clone hook/CTA আগে)" if clone["engine_ready"]
                     else "পুরো script group ধরে (প্রতি group এক request, quota বাঁচে)"),
            "on_failure": "থামবে — অন্য voice দিয়ে চুপচাপ video হবে না; কারণ জানানো হবে"}

def synth_speech(text, direction=None, allow_google_fallback=False,
                 max_chars=900):
    """নির্দিষ্ট voice route-ই মানবে (/api/tts-সহ সব জায়গায়)। লেখা সীমার
    বেশি হলে নীরবে কাটা নয় — স্পষ্ট error, group ভাগ করে পাঠাতে হবে।"""
    text = re.sub(r"[*#`_>]", "", str(text or "")).strip()
    if not text: raise ValueError("empty text")
    if len(text) > max_chars:
        raise VoiceGateError(
            f"লেখা {len(text)} অক্ষর, এক request-এর সীমা {max_chars} — "
            "নীরবে কেটে voice বানানো হয়নি। Script group ভাগ করে পাঠাও।")
    if direction is None:
        spoken, _ = vd.pronounce_text(text)
        text = spoken
        if len(text) > max_chars:
            raise VoiceGateError(
                f"উচ্চারণ-রূপসহ লেখা {len(text)} অক্ষর, সীমা {max_chars} — "
                "নীরবে কাটা হয়নি।")
    errors = []
    route = fixed_voice_route()
    if route == "clone":
        if not clone_engine_status()["engine_ready"]:
            raise VoiceGateError(
                "Clone voice বাছা আছে কিন্তু clone engine যুক্ত নয় — "
                "Gemini/Google দিয়ে চুপচাপ বদলে voice বানানো হবে না।")
        fns = (_clone_tts,)
    elif route == "google-free":
        fns = (_google_tts,)  # তাহসান নিজে বেছেছে — সবসময় এটাই
    elif route == "cartesia":
        fns = (_cartesia_tts,)  # তাহসান নিজে বেছেছে — key না থাকলে থামবে
    elif allow_google_fallback and os.environ.get("MOTION_ALLOW_GOOGLE_FALLBACK") == "1":
        fns = (_gemini_tts, _google_tts)  # শুধু স্পষ্ট অনুমতি/env থাকলে
    else:
        fns = (_gemini_tts,)  # v15 gate: quota শেষ = থামো, robotic নয়
    for fn in fns:
        if fn is _google_tts and os.environ.get("MOTION_DISABLE_GOOGLE_TTS") == "1":
            errors.append("_google_tts: disabled"); continue
        try:
            if fn is _clone_tts:
                out = fn(text, direction or vd.direct_scene(
                    {"voice_line": text, "emotion": "বন্ধুসুলভ",
                     "type": "point"}, "auto"))
            else:
                out = fn(text, direction)
            LAST_TTS_ERRORS[:] = errors
            return out
        except VoiceGateError:
            raise
        except Exception as e:
            code = getattr(e, "code", "")
            errors.append(f"{fn.__name__}: {e}"[:240] if str(e)
                          else f"{fn.__name__}: {type(e).__name__} {code}".strip())
    LAST_TTS_ERRORS[:] = errors
    raise VoiceGateError(
        f"নির্দিষ্ট voice ({route}) পাওয়া যায়নি — অন্য voice দিয়ে "
        "চুপচাপ video বানানো হবে না। কারণ: " + "; ".join(errors) +
        "। quota reset হলে আবার চেষ্টা করো, বা Settings-এ নিজে voice বদলাও।")


def make_thumbnail(proj):
    """Thumbnail spec-এর পাশাপাশি আসল thumbnail image (Pillow, builtin
    renderer-এর বাংলা font)। Long 1280x720, Short/অন্য 720x1280।
    Return (png_bytes, meta); file data/thumbnails/-এ save হয়।"""
    from PIL import Image, ImageDraw
    import builtin_render as br
    _prepare_render_style(proj)
    style = proj.get("custom_style") or STYLE_BY_ID.get(proj.get("style")) or {}
    colors = _normalize_colors({**style, **(proj.get("colors") or {})})
    bg = md.parse_color(colors["bg"], (17, 24, 39))
    bg2 = md.parse_color(colors["bg2"], bg)
    text_c = md.parse_color(colors["text"], (255, 255, 255))
    accent = md.parse_color(colors["accent"], (255, 212, 0))
    if proj.get("size") == "16:9" or (proj.get("duration_seconds") or 0) > 60:
        W, H = 1280, 720
    elif proj.get("size") == "1:1":
        W, H = 1080, 1080
    else:
        W, H = 720, 1280
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(H):  # gradient
        t = y / max(1, H - 1)
        d.line([(0, y), (W, y)],
               fill=tuple(round(bg[i] + (bg2[i] - bg[i]) * t) for i in range(3)))
    # accent আকার: বড় বৃত্ত + নিচের বার (ভিড় নয়, একটা বড় বস্তু)
    r = int(min(W, H) * 0.34)
    d.ellipse([W - r, -r // 2, W + r // 2, r], fill=accent + (90,))
    d.rectangle([0, H - int(H * 0.045), W, H], fill=accent)
    pk = proj.get("packaging") or {}
    thumb_text = str((pk.get("thumbnail") or {}).get("text") or
                     " ".join(str(proj.get("topic", "")).split()[:3]) or "ফ্রি AI")
    thumb_text, _ = md.sanitize_claims(thumb_text)
    margin = int(W * 0.07)
    max_w = W - 2 * margin
    size = int(min(W, H) * 0.16)
    while size > 28:
        font = br._font(size)
        lines = br._wrap(d, thumb_text, font, max_w)
        if len(lines) <= 3 and all(br._text_w(d, ln, font) <= max_w
                                   for ln in lines):
            break
        size = int(size * 0.88)
    font = br._font(size)
    lines = br._wrap(d, thumb_text, font, max_w)[:3]
    line_h = int(size * 1.25)
    y = (H - line_h * len(lines)) // 2
    for ln in lines:
        w = br._text_w(d, ln, font)
        br._draw_text(d, ((W - w) / 2, y), ln, font, text_c,
                      stroke_width=max(2, size // 18), stroke_fill=(0, 0, 0))
        y += line_h
    # topic ছোট করে উপরে (title হুবহু নয়, প্রসঙ্গ)
    small = br._font(max(24, int(min(W, H) * 0.045)))
    topic_line = " ".join(str(proj.get("topic", "")).split()[:8])
    if topic_line and topic_line != thumb_text:
        w = br._text_w(d, topic_line, small)
        if w <= max_w:
            br._draw_text(d, ((W - w) / 2, int(H * 0.06)), topic_line,
                          small, accent, stroke_width=2, stroke_fill=(0, 0, 0))
    import io as _io
    buf = _io.BytesIO()
    img.save(buf, "PNG")
    data = buf.getvalue()
    tdir = BASE / "data" / "thumbnails"; tdir.mkdir(parents=True, exist_ok=True)
    path = tdir / f"{proj['id']}.png"
    path.write_bytes(data)
    meta = {"path": str(path), "bytes": len(data), "size": [W, H],
            "text": thumb_text, "at": now_str(),
            "url": f"/api/projects/{proj['id']}/thumbnail.png"}
    with LOCK:
        proj["thumbnail"] = meta
        save_store(STORE)
    return data, meta


PROJECT_STAGES = ("idea", "script", "scene", "draft", "voice", "render",
                  "review", "final_ok")

def _validate_scenes(raw_scenes):
    """PUT scene validation: ধরন/seconds/icon/layout/template যাচাই,
    মিথ্যা দাবি sanitize। অবৈধ হলে ValueError (কারণসহ)।"""
    if not isinstance(raw_scenes, list) or not (1 <= len(raw_scenes) <= 220):
        raise ValueError("scenes হতে হবে ১-২২০টা scene-এর list")
    out = []
    for i, raw in enumerate(raw_scenes):
        if not isinstance(raw, dict):
            raise ValueError(f"scene {i + 1} ঠিক আকারে নেই")
        sc = dict(raw)
        sc["id"] = str(sc.get("id") or uuid.uuid4().hex[:8])
        if sc.get("type") not in ("hook", "point", "step", "warning", "cta"):
            sc["type"] = "point"
        for field, limit in (("kicker", 60), ("title", 120), ("sub", 200),
                             ("voice_line", 600), ("emotion", 30)):
            sc[field] = str(sc.get(field) or "")[:limit]
            if field != "emotion":
                sc[field], _h = md.sanitize_claims(sc[field])
        if not sc["voice_line"].strip():
            sc["voice_line"] = sc["title"] or "এই ধাপটা সহজভাবে দেখুন।"
        if not sc["title"].strip():
            sc["title"] = " ".join(sc["voice_line"].split()[:8])
        try:
            seconds = float(sc.get("seconds", 3.5))
        except (TypeError, ValueError):
            raise ValueError(f"scene {i + 1}-এর seconds সংখ্যা নয়")
        if not (0.5 <= seconds <= 900):
            raise ValueError(f"scene {i + 1}-এর seconds ০.৫-৯০০-এর মধ্যে হতে হবে")
        sc["seconds"] = round(seconds, 2)
        if sc.get("icon") not in ICONS:
            sc["icon"] = md.detect_icon(sc["voice_line"] + " " + sc["title"])
        if sc.get("layout") not in LAYOUTS:
            raise ValueError(f"scene {i + 1}-এর layout ঠিক নয়: "
                             f"{sc.get('layout')!r} (চলবে: {', '.join(LAYOUTS)})")
        if sc.get("template") is not None and sc.get("template") not in TEMPLATES:
            raise ValueError(f"scene {i + 1}-এর template ঠিক নয়: "
                             f"{sc.get('template')!r}")
        out.append(sc)
    return out

def _resync_timing(scenes):
    """Edit-এর পর start/end/subtitle নতুন করে; icon gate শেষ দেয়াল।
    Editor-এর layout/template বাছাই অকারণে বদলানো হয় না।"""
    t = 0.0
    for sc in scenes:
        sc["start"] = round(t, 3)
        t += float(sc["seconds"])
        sc["end"] = round(t, 3)
        sc["subtitle"] = sc["voice_line"]
    md.apply_icon_gate(scenes)
    return scenes

def _validate_packaging(raw, old_packaging=None):
    """PUT packaging whitelist + validation: বাছা title save থাকবে,
    কিন্তু যেকোনো লেখা/আকার নয়। Return পরিষ্কার dict (partial চলবে);
    prompt_pack_ready/count server-এর হিসাব, client বসাতে পারবে না।"""
    if not isinstance(raw, dict):
        raise ValueError("packaging object হতে হবে")
    old = old_packaging if isinstance(old_packaging, dict) else {}
    out = {}
    def clean_text(v, limit, field):
        if not isinstance(v, str):
            raise ValueError(f"packaging.{field} লেখা হতে হবে")
        text, _hits = md.sanitize_claims(v.strip()[:limit])
        return text
    if "titles" in raw:
        titles = raw["titles"]
        if not isinstance(titles, list) or not (1 <= len(titles) <= 10):
            raise ValueError("packaging.titles ১-১০টা title-এর list হতে হবে")
        out["titles"] = [clean_text(t, 120, "titles") for t in titles]
        if any(not t for t in out["titles"]):
            raise ValueError("packaging.titles-এ খালি title চলবে না")
    if "chosen_title" in raw:
        chosen = clean_text(raw["chosen_title"], 120, "chosen_title")
        if not chosen:
            raise ValueError("packaging.chosen_title খালি হতে পারে না")
        allowed = out.get("titles") or old.get("titles") or []
        if allowed and chosen not in allowed:
            raise ValueError("বাছা title titles তালিকায় নেই — তালিকা থেকে বাছো")
        out["chosen_title"] = chosen
    if "description" in raw:
        out["description"] = clean_text(raw["description"], 5000, "description")
    if "pinned_comment" in raw:
        out["pinned_comment"] = clean_text(raw["pinned_comment"], 500,
                                           "pinned_comment")
    for field, max_items, limit in (("tags", 30, 60), ("hashtags", 10, 40)):
        if field in raw:
            vals = raw[field]
            if not isinstance(vals, list) or len(vals) > max_items:
                raise ValueError(f"packaging.{field} সর্বোচ্চ {max_items}টার list")
            out[field] = [clean_text(v, limit, field) for v in vals
                          if isinstance(v, str) and v.strip()]
    if "thumbnail" in raw:
        th = raw["thumbnail"]
        if not isinstance(th, dict):
            raise ValueError("packaging.thumbnail object হতে হবে")
        thumb = dict(old.get("thumbnail") or {})
        if "text" in th:
            thumb["text"] = clean_text(th["text"], 60, "thumbnail.text")
        if "spec" in th:
            thumb["spec"] = clean_text(th["spec"], 300, "thumbnail.spec")
        if "size" in th:
            thumb["size"] = clean_text(th["size"], 60, "thumbnail.size")
        out["thumbnail"] = thumb
    if "chapters" in raw:
        chapters = raw["chapters"]
        if not isinstance(chapters, list) or len(chapters) > 30:
            raise ValueError("packaging.chapters সর্বোচ্চ ৩০টার list")
        clean_chapters = []
        for ch in chapters:
            if not isinstance(ch, dict):
                raise ValueError("packaging.chapters-এর প্রতিটা object হতে হবে")
            try:
                at = float(ch.get("at_seconds", 0))
            except (TypeError, ValueError):
                raise ValueError("chapter at_seconds সংখ্যা হতে হবে")
            if at < 0:
                raise ValueError("chapter at_seconds ঋণাত্মক হতে পারে না")
            clean_chapters.append({
                "at_seconds": int(at),
                "title": clean_text(ch.get("title", ""), 120, "chapters.title")})
        out["chapters"] = clean_chapters
    if "cta" in raw:
        if not isinstance(raw["cta"], dict):
            raise ValueError("packaging.cta object হতে হবে")
        out["cta"] = {k: clean_text(raw["cta"][k], 40, f"cta.{k}")
                      for k in ("youtube", "facebook") if k in raw["cta"]}
    if "keyword_plan" in raw:
        kp = raw["keyword_plan"]
        if not isinstance(kp, dict) or len(json.dumps(kp, ensure_ascii=False)) > 4000:
            raise ValueError("packaging.keyword_plan ঠিক আকারে নেই/খুব বড়")
        out["keyword_plan"] = kp
    return out

def update_project(proj, body):
    """Script editor PUT: validation + stale invalidation।
    - script overwrite নয়: scene voice_line বদলালেই script scene থেকে
      আবার বানানো হয়; না বদলালে পাঠানো/আগের script-ই থাকে।
    - stage সরাসরি final_ok নয় (rendered+quality-pass ছাড়া)।
    - content বদলালে stale render/audio বাদ, packaging/prompt pack/
      quality নতুন করে, truth record stale বলে চিহ্নিত।"""
    if not isinstance(body, dict):
        raise ValueError("project update JSON object হতে হবে")
    old = copy.deepcopy(proj)
    warnings = []
    pkg_in = None
    if "packaging" in body:
        pkg_in = _validate_packaging(body["packaging"], old.get("packaging"))
    # --- সরল field validation ---
    if "topic" in body:
        topic = str(body["topic"]).strip()
        if not topic:
            raise ValueError("বিষয় খালি হতে পারে না")
        proj["topic"] = topic[:200]
    if "kind" in body:
        if body["kind"] not in ("motion", "cartoon"):
            raise ValueError("kind হতে হবে motion/cartoon")
        proj["kind"] = body["kind"]
    if "video_type" in body:
        if body["video_type"] not in VIDEO_TYPES:
            raise ValueError(f"video_type ঠিক নয়: {body['video_type']!r}")
        proj["video_type"] = body["video_type"]
    if "size" in body:
        if body["size"] not in SIZES:
            raise ValueError(f"size ঠিক নয়: {body['size']!r}")
        proj["size"] = body["size"]
    if "emotion" in body:
        if body["emotion"] not in EMOTIONS:
            raise ValueError(f"emotion ঠিক নয়: {body['emotion']!r}")
        proj["emotion"] = body["emotion"]
    if "voice" in body:
        if body["voice"] not in VOICES:
            raise ValueError("voice তালিকায় নেই")
        proj["voice"] = body["voice"]
    if "voice_style" in body:
        if body["voice_style"] not in vd.VOICE_STYLES:
            raise ValueError("voice_style ঠিক নয়")
        proj["voice_style"] = body["voice_style"]
    if "music" in body:
        if body["music"] not in MUSICS:
            raise ValueError("music তালিকায় নেই")
        proj["music"] = body["music"]
    if "music_volume" in body:
        try:
            vol = float(body["music_volume"])
        except (TypeError, ValueError):
            raise ValueError("music_volume সংখ্যা হতে হবে")
        if not (0 <= vol <= 100):
            raise ValueError("music_volume ০-১০০-এর মধ্যে হতে হবে")
        proj["music_volume"] = vol
    if "logo" in body:
        if not isinstance(body["logo"], dict):
            raise ValueError("logo object হতে হবে")
        logo = dict(proj.get("logo") or {})
        if "text" in body["logo"]:
            logo["text"] = str(body["logo"]["text"] or "")[:100]
        if "corner" in body["logo"]:
            if body["logo"]["corner"] not in ("top-right", "top-left",
                                              "bottom-right", "bottom-left"):
                raise ValueError("logo corner হতে হবে top-right/top-left/"
                                 "bottom-right/bottom-left")
            logo["corner"] = body["logo"]["corner"]
        if "image" in body["logo"]:
            image = str(body["logo"]["image"] or "")
            if image:
                m_img = re.match(
                    r"^data:image/(png|jpeg|webp|gif);base64,([A-Za-z0-9+/=\s]+)$",
                    image)
                if not m_img:
                    raise ValueError("logo image হতে হবে data:image/...;base64 "
                                     "(png/jpeg/webp/gif) অথবা খালি")
                if len(image) > 2_800_000:
                    raise ValueError("logo ছবি খুব বড় (প্রায় ২MB-এর বেশি) — "
                                     "ছোট ছবি দাও")
            logo["image"] = image
        if "size" in body["logo"]:
            try:
                logo["size"] = max(16, min(256, int(body["logo"]["size"])))
            except (TypeError, ValueError):
                raise ValueError("logo size সংখ্যা হতে হবে")
        proj["logo"] = logo
    if "cartoon" in body:
        if body["cartoon"] is not None and not isinstance(body["cartoon"], dict):
            raise ValueError("cartoon object হতে হবে")
        proj["cartoon"] = body["cartoon"]
    # --- style/colors ---
    if "style" in body and str(body["style"]) != str(old.get("style")):
        st, reason, custom = resolve_style(
            body["style"], proj["topic"], proj["kind"], proj["video_type"],
            proj["emotion"])
        if "অজানা style" in reason:
            raise ValueError(reason)
        proj["style"] = st["id"]
        proj["style_reason"] = reason
        if custom:
            proj["custom_style"] = custom
        else:
            proj.pop("custom_style", None)
        if "colors" not in body:
            proj["colors"] = _normalize_colors(st)
    if "colors" in body:
        if not isinstance(body["colors"], dict):
            raise ValueError("colors object হতে হবে")
        proj["colors"] = _normalize_colors(
            {**(proj.get("colors") or {}), **body["colors"]})
    # --- scenes/script ---
    scenes_changed = False
    voice_changed = False
    if "scenes" in body:
        new_scenes = _validate_scenes(body["scenes"])
        old_lines = [str(x.get("voice_line", "")) for x in old.get("scenes", [])]
        new_lines = [x["voice_line"] for x in new_scenes]
        voice_changed = old_lines != new_lines
        # editor পাঠানো scene-এ sync field থাকতে পারে; timing নতুন করে
        proj["scenes"] = _resync_timing(repair_scenes(new_scenes))
        scenes_changed = proj["scenes"] != old.get("scenes")
    if voice_changed:
        # scene বদলেছে: script voice_line থেকে আবার (পাঠানো পুরনো script নয়)
        proj["script"] = " ".join(x["voice_line"] for x in proj["scenes"])
    elif "script" in body:
        script = str(body["script"] or "").strip()
        if not script:
            raise ValueError("script খালি হতে পারে না")
        script, hits = md.sanitize_claims(script[:20000])
        if hits:
            warnings.append("script-এর মিথ্যা/অপ্রমাণিত দাবি সৎ লেখায় বদলানো হয়েছে")
        proj["script"] = script
    # --- stage gate ---
    if "stage" in body:
        stage = str(body["stage"])
        if stage not in PROJECT_STAGES:
            raise ValueError(f"stage ঠিক নয়: {stage!r}")
        if stage == "final_ok":
            ready, reasons = project_approve_ready(proj)
            if not ready:
                raise ValueError("সরাসরি final_ok করা যাবে না — "
                                 + "; ".join(reasons))
        proj["stage"] = stage
    # --- stale invalidation ---
    content_keys = ("topic", "kind", "video_type", "size", "style", "emotion",
                    "script", "scenes", "colors", "voice", "voice_style",
                    "music", "music_volume", "logo", "cartoon", "custom_style")
    changed = [k for k in content_keys if proj.get(k) != old.get(k)]
    if changed:
        proj.pop("render", None)
        proj.pop("audio", None)
        proj.pop("thumbnail", None)
        proj["render_stale"] = True
        if proj.get("stage") == "final_ok":
            proj["stage"] = "scene"
            warnings.append("content বদলেছে বলে final_ok বাতিল — আবার "
                            "render+quality pass করে approve করতে হবে")
        proj["packaging"] = ins.packaging_for(
            proj["topic"], proj["scenes"],
            proj.get("duration_seconds", 30), proj["video_type"])
        proj["prompt_pack"] = build_prompt_pack(proj["topic"], proj["scenes"])
        proj["packaging"]["prompt_pack_ready"] = True
        proj["packaging"]["prompt_pack_count"] = proj["prompt_pack"]["count"]
        if scenes_changed or "script" in changed:
            proj["truth_stale"] = True
            warnings.append("script/scene বদলেছে — আগের truth যাচাই stale; "
                            "মিথ্যা দাবি sanitize হয়েছে, পুরো truth gate "
                            "আবার চালাতে AI retry/regenerate করো")
    if pkg_in is not None:
        # content বদলে packaging নতুন হয়েছে; client পুরনো packaging-এর
        # হুবহু copy পাঠালে (editor সবসময় পুরো project পাঠায়) সেটা দিয়ে
        # নতুন packaging মুছো না। সত্যিকারের packaging edit হলে merge।
        try:
            unchanged_copy = bool(changed) and pkg_in == _validate_packaging(
                old.get("packaging") or {}, old.get("packaging"))
        except ValueError:
            unchanged_copy = False
        if not unchanged_copy:
            merged = {**(proj.get("packaging") or {}), **pkg_in}
            # prompt pack-এর হিসাব server-এরই থাকবে
            for k in ("prompt_pack_ready", "prompt_pack_count"):
                if (proj.get("packaging") or {}).get(k) is not None:
                    merged[k] = proj["packaging"][k]
            proj["packaging"] = merged
    vd.direct_project(proj)
    # edit-এর পর আসল voice আর নেই (audio stale) — voice unknown,
    # direction শুধু audio_score হিসেবে
    proj["quality"] = quality_gate(
        proj["scenes"], proj.get("research"), proj.get("packaging"),
        audio_score=proj["voice_direction"]["score"])
    proj["total_seconds"] = round(sum(float(x["seconds"])
                                      for x in proj["scenes"]), 1)
    proj["render_estimate"] = render_estimate(
        int(proj["total_seconds"]) or proj.get("duration_seconds", 30),
        proj["size"])
    proj["updated"] = now_str()
    if warnings:
        proj["validation_warnings"] = warnings
    else:
        proj.pop("validation_warnings", None)
    return proj

def update_trigger(tr, body):
    """PUT /api/triggers/:id — enabled toggle + edit, POST-এর একই
    validation। অজানা field উপেক্ষা; খালি body হলে সৎ error।"""
    if not isinstance(body, dict) or not body:
        raise ValueError("trigger update-এ অন্তত একটা field লাগবে "
                         "(যেমন {\"enabled\": false})")
    known = {"time", "topic", "kind", "video_type", "size", "style",
             "emotion", "count", "seconds", "enabled",
             "evidence_links", "sources"}
    if not (set(body) & known):
        raise ValueError("trigger-এর কোনো চেনা field নেই: "
                         + ", ".join(sorted(known)))
    if "enabled" in body:
        if not isinstance(body["enabled"], bool):
            raise ValueError("enabled true/false হতে হবে")
        tr["enabled"] = body["enabled"]
    if "time" in body:
        t = str(body["time"]).strip()
        if not qe.parse_hhmm(t):
            raise ValueError("সময় ঠিক করে দিন (যেমন 09:00, ঘণ্টা ০০-২৩, "
                             "মিনিট ০০-৫৯)")
        tr["time"] = t
    if "topic" in body:
        tr["topic"] = str(body["topic"] or "")[:200]
    if "kind" in body:
        if body["kind"] not in ("motion", "cartoon"):
            raise ValueError("kind হতে হবে motion/cartoon")
        tr["kind"] = body["kind"]
    if "video_type" in body:
        if body["video_type"] not in VIDEO_TYPES:
            raise ValueError(f"video_type ঠিক নয়: {body['video_type']!r}")
        tr["video_type"] = body["video_type"]
    if "size" in body:
        if body["size"] not in SIZES:
            raise ValueError(f"size ঠিক নয়: {body['size']!r}")
        tr["size"] = body["size"]
    if "emotion" in body:
        if body["emotion"] not in EMOTIONS:
            raise ValueError(f"emotion ঠিক নয়: {body['emotion']!r}")
        tr["emotion"] = body["emotion"]
    if "style" in body:
        style = str(body["style"] or "auto")
        if style not in ("auto", "favorite", "favorites") and \
                style not in STYLE_BY_ID and not _custom_style_by_id(style):
            raise ValueError(f"style পাওয়া যায়নি: {style!r}")
        tr["style"] = style
    if "count" in body:
        try:
            count = int(body["count"])
        except (TypeError, ValueError):
            raise ValueError("count সংখ্যা হতে হবে")
        if not (1 <= count <= 10):
            raise ValueError("count ১-১০-এর মধ্যে হতে হবে")
        tr["count"] = count
    if "seconds" in body:
        try:
            seconds = int(body["seconds"])
        except (TypeError, ValueError):
            raise ValueError("seconds সংখ্যা হতে হবে")
        if seconds not in DURATION_OPTIONS:
            raise ValueError("seconds হতে হবে "
                             + "/".join(str(x) for x in DURATION_OPTIONS))
        tr["seconds"] = seconds
    links = body.get("evidence_links", body.get("sources"))
    if links is not None:
        if not isinstance(links, list) or \
                any(not isinstance(x, str) for x in links):
            raise ValueError("evidence_links link-এর list হতে হবে")
        tr["evidence_links"] = [x[:500] for x in links[:20]]
    return tr

def _storage_status():
    try:
        st = storage.backend().status(voice_dir=VOICE_DIR)
    except Exception as e:
        st = {"backend": "unknown", "warning": f"storage status পড়া যায়নি: {e}"}
    warnings = [st.get("warning") or ""]
    if STORE_LOAD_ERROR:
        warnings.append(f"Store load ব্যর্থ ছিল: {STORE_LOAD_ERROR} — "
                        "আসল data বাঁচাতে save আটকানো থাকতে পারে।")
    if STORE_SAVE_ERROR:
        warnings.append(f"শেষ save আটকানো হয়েছে: {STORE_SAVE_ERROR} — "
                        "বদলগুলো স্থায়ীভাবে save হয়নি, data overwrite-ও হয়নি।")
    warning = " ".join(w for w in warnings if w).strip()
    if warning:
        st = {**st, "warning": warning}
    if STORE_LOAD_ERROR:
        st["load_error"] = STORE_LOAD_ERROR
    if STORE_SAVE_ERROR:
        st["save_error"] = STORE_SAVE_ERROR
        st["save_blocked"] = True
    return st

def _honest_status_fields():
    """Status/bootstrap-এর সৎ অংশ: storage warning, unauthenticated
    সতর্কতা, আসল render resolution, Drive/publish/clone অবস্থা।"""
    storage_st = _storage_status()
    plan = voice_route_plan()
    return {
        "storage": storage_st,
        "storage_warning": storage_st.get("warning") or storage_st.get("note") or "",
        "auth": {"authenticated": False, "login_implemented": False,
                 "warning": AUTH_WARNING},
        "render_sizes": RENDER_SIZES,
        "render_resolution_note": "builtin render আসলে 540x960 (9:16) — 1080p নয়; "
                                  "1080x1920 শুধু Remotion export canvas",
        "export_sizes": SIZES,
        "drive_sync": ds.sync_summary(STORE.get("drive_queue", [])),
        "publish": {"connected": publish_connected(),
                    "publisher_implemented": PUBLISHER_IMPLEMENTED,
                    "note": ("আসল publisher এখনো যুক্ত নয় — token থাকলেও "
                             "waiting_publisher, publish হয়নি।")},
        "voice_warning": plan.get("warning", ""),
    }

# ---------- HTTP ----------
MAX_BODY_BYTES = int(os.environ.get("MOTION_MAX_BODY_BYTES", 45_000_000))

class BodyError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        raw_len = self.headers.get("Content-Length")
        try:
            n = int(raw_len) if raw_len is not None else 0
        except ValueError:
            raise BodyError(400, "Content-Length ঠিক নয়")
        if n < 0:
            raise BodyError(400, "Content-Length ঠিক নয়")
        if n > MAX_BODY_BYTES:
            raise BodyError(413, f"body খুব বড় ({n} byte, সীমা "
                                 f"{MAX_BODY_BYTES} byte)")
        raw = self.rfile.read(n) if n else b""
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            raise BodyError(400, "ভুল JSON — ঠিক JSON পাঠাও")
        if not isinstance(data, dict):
            raise BodyError(400, "JSON object পাঠাতে হবে")
        return data

    def _dispatch(self, handler):
        """Global exception handler: connection drop নয়, JSON error।"""
        try:
            handler()
        except BodyError as e:
            self._safe_send(e.code, {"error": str(e)})
        except ValueError as e:
            self._safe_send(400, {"error": str(e)})
        except (storage.StorageLoadError, storage.StorageConflictError) as e:
            self._safe_send(503, {
                "error": "storage-এ save আটকানো হয়েছে — data overwrite "
                         "হয়নি, বদলটা স্থায়ীভাবে save হয়নি",
                "storage_warning": f"{type(e).__name__}: {e}"[:300]})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            print(f"[server error] {type(e).__name__}: {e}", file=sys.stderr)
            self._safe_send(500, {"error": "server-এ সমস্যা হয়েছে",
                                  "detail": f"{type(e).__name__}: {e}"[:300]})

    def _safe_send(self, code, body):
        try:
            self._send(code, body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        self._dispatch(self._do_get)
    def do_POST(self):
        self._dispatch(self._do_post)
    def do_PUT(self):
        self._dispatch(self._do_put)
    def do_DELETE(self):
        self._dispatch(self._do_delete)

    def _do_get(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            return self._send(200, (BASE / "static" / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/sw.js":
            # মূল "/" scope-এর service worker: static/sw.js-ই, সঠিক headerসহ
            return self._send(200, (BASE / "static" / "sw.js").read_bytes(),
                              "text/javascript; charset=utf-8",
                              extra={"Service-Worker-Allowed": "/",
                                     "Cache-Control": "no-cache"})
        if path == "/manifest.json":
            return self._send(200, (BASE / "static" / "manifest.json").read_bytes(),
                              "application/manifest+json; charset=utf-8",
                              extra={"Cache-Control": "no-cache"})
        if path.startswith("/static/"):
            f = BASE / "static" / Path(path).name
            if f.exists():
                ct = {".js": "text/javascript", ".css": "text/css", ".json": "application/json",
                      ".svg": "image/svg+xml", ".png": "image/png"}.get(f.suffix, "application/octet-stream")
                extra = ({"Service-Worker-Allowed": "/",
                          "Cache-Control": "no-cache"}
                         if f.name == "sw.js" else None)
                return self._send(200, f.read_bytes(), ct + "; charset=utf-8",
                                  extra=extra)
            return self._send(404, {"error": "পাওয়া যায়নি"})
        if path == "/api/status":
            return self._send(200, {"app": APP_NAME, "time_dhaka": now_str(),
                "providers": provider_status(_provider_order()),
                "styles": len(STYLES), "projects": len(STORE["projects"]),
                "triggers": len(STORE["triggers"]), "queue": len(STORE["queue"]),
                "queue_summary": queue_summary(), "assistant": True,
                "assistant_defaults": _defaults(), "rules": RULES,
                "duration_options": DURATION_OPTIONS,
                "voice": {"recognition": "bn-BD", "spoken_reply_default": True,
                          "tts": "নির্দিষ্ট voice gate: Settings-এর route-ই; quota শেষে থামে, অন্য voice নয়",
                          "voice_plan": voice_route_plan(),
                          "loud_normalized": True, "clone": clone_engine_status(),
                          "voice_styles": list(vd.VOICE_STYLES)},
                "instructions": {"stages": len(ins.STAGE_ORDER),
                                 "custom": len(_instr_store()["custom_instructions"]),
                                 "edited": list(_instr_store()["instruction_overrides"])},
                **_honest_status_fields()})
        if path == "/api/wake":
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query)
            token = (q.get("token") or [self.headers.get("X-Wake-Token")])[0]
            code, status = handle_wake_request(token)
            return self._send(code, status)
        if path == "/api/topics":
            return self._send(200, {"topics": fetch_trending(),
                "note": "Google Trends BD + Google News BD থেকে auto; প্রতি বিষয়ে "
                        "evidence link + topic_gate সিদ্ধান্ত আছে, reject বিষয় "
                        "auto বাছা হয় না, আগের বিষয় repeat হবে না"})
        if path == "/api/publish-queue":
            return self._send(200, {"publish_queue": STORE.get("publish_queue", []),
                                    "connected": publish_connected(),
                                    "publisher_implemented": PUBLISHER_IMPLEMENTED,
                                    "note": "আসল publisher এখনো যুক্ত নয় — token "
                                            "থাকলেও waiting_publisher, publish হয়নি।",
                                    "queue_summary": queue_summary()})
        if path == "/api/rules":
            return self._send(200, {"rules": RULES, "stages": ins.summary()})
        if path == "/api/instructions":
            return self._send(200, {"stages": effective_stages(),
                "custom_instructions": _instr_store()["custom_instructions"],
                "note": "এগুলো app-এর AI-দের instruction (backend-এ থাকে); Settings থেকে যোগ/বদল/reset করা যায়।"})
        m = re.match(r"^/api/instructions/([\w-]+)$", path)
        if m and m.group(1) in ins.STAGES:
            return self._send(200, next(x for x in effective_stages() if x["id"] == m.group(1)))
        if path == "/api/clone/status":
            return self._send(200, {"clone": clone_engine_status(), "clone_slots": clone_status()})
        if path == "/api/bootstrap":
            order = STORE["settings"]["style_order"]
            styles = sorted(STYLES, key=lambda s: order.index(s["id"]) if s["id"] in order else 99)
            return self._send(200, {"app": APP_NAME, "styles": styles, "sizes": list(SIZES),
                "voices": VOICES, "musics": MUSICS, "emotions": EMOTIONS,
                "video_types": VIDEO_TYPES, "layouts": LAYOUTS, "icons": ICONS,
                "templates": md.template_summaries(), "duration_options": DURATION_OPTIONS,
                "providers": provider_status(_provider_order()),
                "voice_profiles": VOICE_PROFILES, "music_tracks": MUSIC_TRACKS,
                "clone_slots": clone_status(), "clone": clone_engine_status(),
                "voice_styles": [{"id": k, **v} for k, v in vd.VOICE_STYLES.items()],
                "characters": CHARACTERS,
                "backgrounds": BACKGROUNDS, "mouth_states": MOUTH_STATES,
                "custom_styles": STORE.get("custom_styles", []),
                "favorites": STORE.get("favorites", []),
                "projects": STORE["projects"], "triggers": STORE["triggers"], "rules": RULES,
                "queue": STORE["queue"], "publish_queue": STORE.get("publish_queue", []),
                "drive_queue": STORE.get("drive_queue", []),
                "queue_summary": queue_summary(),
                "instructions": effective_stages(),
                "custom_instructions": _instr_store()["custom_instructions"],
                "publish_connected": publish_connected(), "settings": STORE["settings"],
                **_honest_status_fields()})
        m = re.match(r"^/api/characters/([\w-]+)\.svg$", path)
        if m:
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query)
            ch = next((c for c in CHARACTERS if c["id"] == m.group(1)), CHARACTERS[0])
            svg = character_svg(ch, q.get("mouth", ["বন্ধ"])[0], q.get("pose", ["সাধারণ"])[0],
                                blink=q.get("blink", ["0"])[0] == "1",
                                cloth=q.get("cloth", [None])[0])
            return self._send(200, svg.encode(), "image/svg+xml; charset=utf-8")
        m = re.match(r"^/api/projects/([\w-]+)/audio$", path)
        if m:
            p = next((x for x in STORE["projects"] if x["id"] == m.group(1)), None)
            if not p:
                return self._send(404, {"error": "project নেই"})
            if not p.get("audio"):
                return self._send(404, {"error": "audio এখনো তৈরি হয়নি"})
            adir = BASE / "data" / "audio"
            f = next((x for x in (adir / f"{p['id']}-mixed.wav",
                                  adir / f"{p['id']}-voice.wav")
                      if x.exists() and x.stat().st_size > 0), None)
            if not f:
                return self._send(404, {"error": "audio record আছে কিন্তু "
                                        "file নেই — আবার audio বানাও"})
            return self._send(200, f.read_bytes(), "audio/wav", extra={
                "Content-Disposition":
                    f'inline; filename="motion-{p["id"]}-audio.wav"'})
        m = re.match(r"^/api/projects/([\w-]+)/thumbnail(?:\.png)?$", path)
        if m:
            p = next((x for x in STORE["projects"] if x["id"] == m.group(1)), None)
            if not p:
                return self._send(404, {"error": "project নেই"})
            thumb = p.get("thumbnail") or {}
            f = Path(thumb["path"]) if thumb.get("path") else None
            if f and f.exists():
                return self._send(200, f.read_bytes(), "image/png")
            data, _meta = make_thumbnail(p)
            return self._send(200, data, "image/png")
        m = re.match(r"^/api/projects/([\w-]+)/prompt-pack$", path)
        if m:
            p = next((x for x in STORE["projects"] if x["id"] == m.group(1)), None)
            if not p:
                return self._send(404, {"error": "project নেই"})
            if not p.get("prompt_pack"):
                with LOCK:
                    p["prompt_pack"] = build_prompt_pack(p["topic"], p["scenes"])
                    save_store(STORE)
            return self._send(200, p["prompt_pack"], extra={
                "Content-Disposition": f'attachment; filename="prompt-pack-{p["id"]}.json"'})
        m = re.match(r"^/api/projects/([\w-]+)/mp4$", path)
        if m:
            p = next((x for x in STORE["projects"] if x["id"] == m.group(1)), None)
            f = Path(p["render"]["mp4"]) if p and p.get("render") else None
            if not f or not f.exists():
                return self._send(404, {"error": "MP4 এখনো তৈরি হয়নি"})
            return self._send(200, f.read_bytes(), "video/mp4", extra={
                "Content-Disposition": f'attachment; filename="motion-{p["id"]}.mp4"'})
        if path == "/api/store/export":
            return self._send(200, STORE, extra={
                "Content-Disposition": 'attachment; filename="motion-studio-store.json"'})
        m = re.match(r"^/api/projects/([\w-]+)/export$", path)
        if m:
            p = next((x for x in STORE["projects"] if x["id"] == m.group(1)), None)
            if not p:
                return self._send(404, {"error": "project নেই"})
            return self._send(200, remotion_export(p), extra={
                "Content-Disposition": f'attachment; filename="motion-{p["id"]}.json"'})
        return self._send(404, {"error": "পাওয়া যায়নি"})

    def _do_post(self):
        path = self.path.split("?")[0]
        b = self._body()
        if path == "/api/instructions/custom":
            try:
                item = add_custom_instruction(b.get("text", ""), str(b.get("stage", "all")))
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            return self._send(201, {"instruction": item})
        m = re.match(r"^/api/instructions/([\w-]+)$", path)
        if m:
            try:
                st = save_instruction_edit(m.group(1), b.get("rules"), b.get("goal"),
                                           bool(b.get("reset")))
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            return self._send(200, {"stage": st})
        m = re.match(r"^/api/(queue|publish_queue|drive_queue)/([\w-]+)/retry$", path)
        if m:  # DLQ/retry item হাতে আবার queue-তে
            item = requeue_item(m.group(1), m.group(2))
            if not item:
                return self._send(404, {"error": "item নেই"})
            return self._send(200, {"item": item, "queue_summary": queue_summary()})
        if path == "/api/projects":
            topic = str(b.get("topic", "")).strip()
            if not topic:
                return self._send(400, {"error": "বিষয় লিখুন"})
            kind = b.get("kind", "motion")
            vtype = b.get("video_type", "tutorial")
            size = b.get("size", "9:16")
            emotion = b.get("emotion", "উৎসাহী")
            style = str(b.get("style", "auto") or "auto")
            if kind not in ("motion", "cartoon"):
                return self._send(400, {"error": "kind হতে হবে motion/cartoon"})
            if vtype not in VIDEO_TYPES:
                return self._send(400, {"error": f"video_type ঠিক নয়: {vtype!r}"})
            if size not in SIZES:
                return self._send(400, {"error": f"size ঠিক নয়: {size!r}"})
            if emotion not in EMOTIONS:
                return self._send(400, {"error": f"emotion ঠিক নয়: {emotion!r}"})
            if style not in ("auto", "favorite", "favorites") and \
                    style not in STYLE_BY_ID and not _custom_style_by_id(style):
                return self._send(400, {"error": f"style পাওয়া যায়নি: {style!r} "
                                        "(auto/favorite/custom/৭২ style-এর id দাও)"})
            try:
                seconds = int(b.get("seconds", 30))
            except (TypeError, ValueError):
                return self._send(400, {"error": "seconds সংখ্যা হতে হবে"})
            voice_style = str(b.get("voice_style", "auto"))
            if voice_style not in vd.VOICE_STYLES:
                return self._send(400, {"error": "voice_style ঠিক নয়"})
            sources = b.get("sources") or b.get("evidence_links") or \
                ([b["url"]] if b.get("url") else None)
            p = create_project(topic, kind, vtype, size, style, emotion, seconds,
                               voice_style=voice_style, sources=sources)
            return self._send(201, p)
        m = re.match(r"^/api/projects/([\w-]+)/thumbnail$", path)
        if m:
            p = next((x for x in STORE["projects"] if x["id"] == m.group(1)), None)
            if not p:
                return self._send(404, {"error": "project নেই"})
            _data, meta = make_thumbnail(p)
            return self._send(201, {"thumbnail": meta,
                                    "spec": (p.get("packaging") or {}).get("thumbnail")})
        m = re.match(r"^/api/projects/([\w-]+)/(duplicate|queue-render|ai-retry)$", path)
        if m:
            p = next((x for x in STORE["projects"] if x["id"] == m.group(1)), None)
            if not p:
                return self._send(404, {"error": "project নেই"})
            if m.group(2) == "duplicate":
                return self._send(201, duplicate_project(p))
            if m.group(2) == "queue-render":
                action, job = enqueue_render_job(p, source="manual")
                if b.get("run") and action == "enqueued":
                    threading.Thread(target=run_render_job, args=(job["id"],),
                                     daemon=True).start()
                    job = {**job, "status": "render চলছে…"}
                # run:false হলেও scheduler tick job তুলবে
                return self._send(201, {**job, "enqueue_action": action})
            # ai-retry: queue item দিয়ে scheduler-এর একই পথে আবার AI চেষ্টা
            item = {"id": uuid.uuid4().hex[:8], "kind": "ai-retry",
                    "project_id": p["id"], "topic": p["topic"],
                    "status": "AI retry queue-তে আছে", "created": now_str(),
                    **qe.new_item_fields()}
            with LOCK:
                action, item = _enqueue_queue_item(item, project=p)
                save_store(STORE)
            if action == "enqueued":
                item = run_ai_retry_job(item)
            return self._send(200, {"ai_used": p.get("ai_used"),
                                    "fallback": p.get("ai_used") == "template-fallback",
                                    "enqueue_action": action, "item": item,
                                    "project": p})
        if path == "/api/styles/custom":
            name = str(b.get("name", "")).strip()[:60]
            if not name:
                return self._send(400, {"error": "style-এর নাম দিন"})
            try:
                colors = _normalize_colors(b)
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            anim = str(b.get("anim", "pop"))
            if anim not in ("pop", "slide", "fade", "type"):
                return self._send(400, {"error": f"anim ঠিক নয়: {anim!r}"})
            transition = str(b.get("transition", "fade"))
            if transition not in ("fade", "slide-left", "zoom", "wipe"):
                return self._send(400, {"error": f"transition ঠিক নয়: {transition!r}"})
            st = {"id": "custom-" + uuid.uuid4().hex[:8], "name": name,
                  "category": "আমার style", **colors,
                  "font": str(b.get("font", "Hind Siliguri"))[:60],
                  "anim": anim, "transition": transition,
                  "music_suggestion": str(b.get("music_suggestion",
                                                "Energetic Promo"))[:60]}
            with LOCK:
                STORE.setdefault("custom_styles", []).append(st); save_store(STORE)
            return self._send(201, st)
        if path == "/api/styles/favorite":
            sid = str(b.get("style_id", ""))
            if sid and sid not in STYLE_BY_ID and not _custom_style_by_id(sid):
                return self._send(400, {"error": f"style পাওয়া যায়নি: {sid!r}"})
            with LOCK:
                fav = STORE.setdefault("favorites", [])
                if sid in fav: fav.remove(sid)
                elif sid: fav.append(sid)
                save_store(STORE)
            return self._send(200, {"favorites": STORE["favorites"]})
        if path == "/api/clone-samples/master":
            if not b.get("data_base64"):
                return self._send(400, {"error": "একটা বড় sample file লাগবে (২-৩ মিনিট)"})
            try:
                data = base64.b64decode(b["data_base64"], validate=True)
            except Exception:
                return self._send(400, {"error": "sample file পড়া যায়নি"})
            if len(data) < 20000:
                return self._send(400, {"error": "sample খুব ছোট — ২-৩ মিনিটের একটা বড় record দাও"})
            if len(data) > 30_000_000:
                return self._send(400, {"error": "sample খুব বড় (৩০MB-এর বেশি) — ছোট করে দাও"})
            manifest = vd.process_master_sample(
                data, str(b.get("filename", "sample.wav")), VOICE_DIR)
            sync_voice_metadata()
            return self._send(201, {"manifest": manifest, "clone": clone_engine_status(),
                                    "clone_slots": clone_status()})
        m = re.match(r"^/api/clone-samples/(\d+)$", path)
        if m:
            idx = int(m.group(1))
            if idx >= len(CLONE_SLOTS) or not b.get("data_base64"):
                return self._send(400, {"error": "sample file লাগবে"})
            try:
                data = base64.b64decode(b["data_base64"], validate=True)
            except Exception:
                return self._send(400, {"error": "sample file পড়া যায়নি"})
            # type/size/duration/analysis যাচাইসহ; ব্যর্থ হলে পুরনো slot অটুট
            out = vd.replace_slot_sample(
                data, str(b.get("filename", "sample.wav")), VOICE_DIR, idx)
            if not out.get("ok"):
                return self._send(400, {"error": out.get("error") or
                                        "sample save হয়নি",
                                        "analysis": out.get("analysis")})
            sync_voice_metadata()
            return self._send(201, {"slot": out["slot"],
                                    "seconds": out.get("seconds"),
                                    "analysis": out.get("analysis"),
                                    "manifest": out.get("manifest"),
                                    "clone_slots": clone_status(),
                                    "clone": clone_engine_status()})
        m = re.match(r"^/api/projects/([\w-]+)/audio$", path)
        if m:
            p = next((x for x in STORE["projects"] if x["id"] == m.group(1)), None)
            if not p:
                return self._send(404, {"error": "project নেই"})
            try:
                audio = build_project_audio(p)
            except VoiceGateError as e:
                return self._send(503, {"error": str(e),
                                        "voice_plan": voice_route_plan(p)})
            with LOCK:
                p["audio"] = {k: audio.get(k) for k in ("seconds", "sync_plan", "voice_route", "honest_note", "clone_used_scenes", "voice_score")}
                if not p.get("voice_direction"):
                    vd.direct_project(p)
                p["quality"] = quality_gate(
                    p["scenes"], p.get("research"), p.get("packaging"),
                    voice_score=audio.get("voice_score"),
                    audio_score=p["voice_direction"]["score"])
                save_store(STORE)
            return self._send(200, audio)
        if path == "/api/store/backup":
            d = BASE / "data" / "backups"; d.mkdir(parents=True, exist_ok=True)
            f = d / f"store-{datetime.now(TZ).strftime('%Y%m%d-%H%M%S')}.json"
            with LOCK:
                f.write_text(json.dumps(STORE, ensure_ascii=False, indent=1), encoding="utf-8")
            return self._send(201, {"backup": str(f), "backup_file": f.name,
                                    "download_url": "/api/store/export",
                                    "warning": "backup server disk-এ আছে, redeploy-এ "
                                               "মুছতে পারে — export download করে রেখে দাও।",
                                    "projects": len(STORE["projects"]),
                                    "triggers": len(STORE["triggers"]),
                                    "queue": len(STORE["queue"])})
        if path == "/api/store/import":
            if not isinstance(b.get("projects"), list):
                return self._send(400, {"error": "ঠিক store JSON লাগবে"})
            with LOCK:
                for k in ("projects", "triggers", "queue", "publish_queue",
                          "drive_queue", "custom_styles", "favorites", "settings"):
                    if k in b: STORE[k] = b[k]
                save_store(STORE)
            return self._send(200, {"projects": len(STORE["projects"])})
        if path == "/api/triggers":
            t = str(b.get("time", "")).strip()
            if not qe.parse_hhmm(t):
                return self._send(400, {"error": "সময় ঠিক করে দিন (যেমন 09:00, "
                                        "ঘণ্টা ০০-২৩, মিনিট ০০-৫৯)"})
            kind = b.get("kind", "motion")
            vtype = b.get("video_type", "tutorial")
            size = b.get("size", "9:16")
            emotion = b.get("emotion", "উৎসাহী")
            style = str(b.get("style", "auto") or "auto")
            if kind not in ("motion", "cartoon"):
                return self._send(400, {"error": "kind হতে হবে motion/cartoon"})
            if vtype not in VIDEO_TYPES:
                return self._send(400, {"error": f"video_type ঠিক নয়: {vtype!r}"})
            if size not in SIZES:
                return self._send(400, {"error": f"size ঠিক নয়: {size!r}"})
            if emotion not in EMOTIONS:
                return self._send(400, {"error": f"emotion ঠিক নয়: {emotion!r}"})
            if style not in ("auto", "favorite", "favorites") and \
                    style not in STYLE_BY_ID and not _custom_style_by_id(style):
                return self._send(400, {"error": f"style পাওয়া যায়নি: {style!r}"})
            try:
                count = max(1, min(10, int(b.get("count", 1))))
                seconds = int(b.get("seconds", 30))
            except (TypeError, ValueError):
                return self._send(400, {"error": "count/seconds সংখ্যা হতে হবে"})
            tr = {"id": uuid.uuid4().hex[:8], "time": t,
                  "topic": str(b.get("topic", ""))[:200],
                  "kind": kind, "video_type": vtype, "size": size,
                  "style": style, "emotion": emotion, "count": count,
                  "seconds": seconds, "enabled": True}
            if b.get("evidence_links") or b.get("sources"):
                tr["evidence_links"] = b.get("evidence_links") or b.get("sources")
            with LOCK:
                STORE["triggers"].append(tr)
                STORE["triggers"].sort(key=lambda x: x["time"]); save_store(STORE)
            return self._send(201, tr)
        m = re.match(r"^/api/triggers/([\w-]+)/run$", path)
        if m:
            tr = next((x for x in STORE["triggers"] if x["id"] == m.group(1)), None)
            if not tr:
                return self._send(404, {"error": "trigger নেই"})
            return self._send(200, {"made_project_ids": run_trigger(tr)})
        if path == "/api/publish/approve-batch":
            raw_times = b.get("times") or []
            if not isinstance(raw_times, list) or \
                    any(not qe.parse_hhmm(str(t)) for t in raw_times):
                return self._send(400, {"error": "times ঠিক সময় হতে হবে (যেমন 19:30)"})
            platform = str(b.get("platform", "both"))
            if platform not in ("both", "youtube", "facebook"):
                return self._send(400, {"error": "platform হতে হবে both/youtube/facebook"})
            if b.get("project_ids") is not None and \
                    not isinstance(b.get("project_ids"), list):
                return self._send(400, {"error": "project_ids list হতে হবে"})
            out = approve_batch_detailed(raw_times or None, platform,
                                         b.get("project_ids") or None)
            return self._send(200, {"approved": out["approved"],
                "skipped": out["skipped"], "times": out["times"],
                "publish_queue": STORE.get("publish_queue", []),
                "connected": publish_connected(),
                "publisher_implemented": PUBLISHER_IMPLEMENTED,
                "note": "শুধু rendered+quality-pass ভিডিও approve হয়েছে; "
                        "সময়মতো serially যাবে। YouTube/Facebook যুক্ত না হলে "
                        "ready হয়ে অপেক্ষা করবে, token থাকলেও publisher না "
                        "থাকলে waiting_publisher — publish হয়নি।"})
        if path == "/api/publish/check":
            return self._send(200, {"acted": publish_due_check(),
                                    "publish_queue": STORE.get("publish_queue", [])})
        if path == "/api/topics/refresh":
            return self._send(200, {"topics": fetch_trending(force=True)})
        if path == "/api/tts":
            try:
                direction = None
                if b.get("emotion") or b.get("voice_style"):
                    direction = vd.direct_scene(
                        {"voice_line": str(b.get("text", "")), "emotion": b.get("emotion", "বন্ধুসুলভ"),
                         "type": "point"}, str(b.get("voice_style", "auto")))
                    audio, ctype, route = synth_speech(direction["spoken_text"], direction)
                else:
                    audio, ctype, route = synth_speech(b.get("text", ""))
                return self._send(200, audio, ctype, {"X-Voice-Route": route, "X-Voice-Errors": "; ".join(LAST_TTS_ERRORS)[:200]})
            except Exception as e:
                return self._send(503, {"error": "server voice হয়নি, ফোনের voice চলবে", "detail": str(e)[:200]})
        if path == "/api/assistant":
            text = str(b.get("text", "")).strip()
            if not text:
                return self._send(400, {"error": "কিছু বলো/লেখো"})
            return self._send(200, assistant_command(text, confirmed=bool(b.get("confirmed"))))
        if path in ("/api/settings", "/api/agent/arrange"):
            # drag-drop সাজানো মানুষও পারবে, agent-ও পারবে (একই কাঠামো);
            # অজানা id crash নয়, স্পষ্ট 400
            updates = {}
            if "provider_order" in b:
                order = b["provider_order"]
                known = [p["id"] for p in PROVIDERS]
                if not isinstance(order, list) or not order or \
                        any(str(x) not in known for x in order):
                    return self._send(400, {"error": "provider_order-এ শুধু "
                                            f"এই id চলবে: {', '.join(known)}"})
                updates["provider_order"] = tc.rotation_order(
                    [str(x) for x in order], known)
            if "style_order" in b:
                order = b["style_order"]
                known_styles = set(STYLE_BY_ID) | \
                    {x["id"] for x in STORE.get("custom_styles", [])}
                if not isinstance(order, list) or \
                        any(str(x) not in known_styles for x in order):
                    return self._send(400, {"error": "style_order-এ অজানা style id আছে"})
                updates["style_order"] = [str(x) for x in order]
            if "section_order" in b:
                order = b["section_order"]
                known_sections = {"new", "projects", "editor", "voice",
                                  "triggers", "queue", "ai", "assistant",
                                  "schedule", "settings", "video", "home"}
                if not isinstance(order, list) or \
                        any(str(x) not in known_sections for x in order):
                    return self._send(400, {"error": "section_order-এ অজানা section আছে"})
                updates["section_order"] = [str(x) for x in order]
            if "fixed_voice" in b:
                if b["fixed_voice"] not in ("gemini", "google-free", "clone", "cartesia"):
                    return self._send(400, {"error": "fixed_voice হতে হবে "
                                            "gemini/cartesia/google-free/clone"})
                updates["fixed_voice"] = b["fixed_voice"]
            with LOCK:
                STORE["settings"].update(updates)
                save_store(STORE)
            return self._send(200, {"settings": STORE["settings"],
                                    "providers": provider_status(_provider_order()),
                                    "voice_plan": voice_route_plan()})
        return self._send(404, {"error": "পাওয়া যায়নি"})

    def _do_put(self):
        path = self.path.split("?")[0]
        m = re.match(r"^/api/triggers/([\w-]+)$", path)
        if m:
            b = self._body()
            with LOCK:
                tr = next((x for x in STORE["triggers"]
                           if x["id"] == m.group(1)), None)
                if not tr:
                    return self._send(404, {"error": "trigger নেই"})
                snapshot = copy.deepcopy(tr)
                try:
                    update_trigger(tr, b)
                except ValueError as e:
                    tr.clear(); tr.update(snapshot)  # অর্ধেক edit save নয়
                    return self._send(400, {"error": str(e)})
                STORE["triggers"].sort(key=lambda x: x.get("time", ""))
                save_store(STORE)
            return self._send(200, tr)
        m = re.match(r"^/api/projects/([\w-]+)$", path)
        if not m:
            return self._send(404, {"error": "পাওয়া যায়নি"})
        b = self._body()
        with LOCK:
            p = next((x for x in STORE["projects"] if x["id"] == m.group(1)), None)
            if not p:
                return self._send(404, {"error": "project নেই"})
            snapshot = copy.deepcopy(p)
            try:
                update_project(p, b)
            except ValueError as e:
                p.clear(); p.update(snapshot)  # অর্ধেক edit save নয়
                return self._send(400, {"error": str(e)})
            save_store(STORE)
        return self._send(200, p)

    def _do_delete(self):
        path = self.path.split("?")[0]
        m = re.match(r"^/api/instructions/custom/([\w-]+)$", path)
        if m:
            st = _instr_store()
            before = len(st["custom_instructions"])
            st["custom_instructions"] = [x for x in st["custom_instructions"] if x["id"] != m.group(1)]
            deleted = before - len(st["custom_instructions"])
            if not deleted:
                return self._send(404, {"error": "custom instruction নেই"})
            with LOCK: save_store(STORE)
            return self._send(200, {"deleted": deleted})
        if path == "/api/clone-samples/master":
            d = VOICE_DIR
            removed = 0
            if d.exists():
                for f in list(d.glob("master.*")) + list(d.glob("slot-*.*")) + [d / "manifest.json"]:
                    if f.exists():
                        f.unlink(); removed += 1
            if not removed:
                return self._send(404, {"error": "clone sample নেই"})
            sync_voice_metadata()
            return self._send(200, {"deleted": removed, "clone": clone_engine_status(),
                                    "clone_slots": clone_status()})
        m = re.match(r"^/api/(projects|triggers|queue|publish_queue|drive_queue|custom_styles)/([\w-]+)$", path)
        if not m:
            return self._send(404, {"error": "পাওয়া যায়নি"})
        with LOCK:
            before = len(STORE.get(m.group(1), []))
            STORE[m.group(1)] = [x for x in STORE.get(m.group(1), [])
                                 if x.get("id") != m.group(2)]
            deleted = before - len(STORE[m.group(1)])
            if not deleted:
                return self._send(404, {"error": "পাওয়া যায়নি — মুছার কিছু নেই"})
            save_store(STORE)
        return self._send(200, {"deleted": deleted})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8765"))
    threading.Thread(target=scheduler, daemon=True).start()
    print(f"{APP_NAME} চলছে: http://127.0.0.1:{port}  (db: {storage.db_path()})")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
