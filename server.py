#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Motion Studio (আলাদা অ্যাপ, Phase 1 local build) — Tahsan Ahmmed-এর নিজের অ্যাপ।
Master Agent থেকে সম্পূর্ণ আলাদা। সম্পূর্ণ ফ্রি route: Python stdlib only, কোনো paid dependency নেই।
AI: Gemini -> Groq -> OpenRouter -> Z.AI -> Cloudflare rotation (env key থাকলে তবেই চালু)।
সব limit শেষ / key না থাকলে template fallback দিয়ে draft + queue-তে retry — কাজ থামবে না।
কোনো আসল key এই code-এ নেই; সব env থেকে পড়ে।
"""
import base64, html as _html, json, os, re, shutil, subprocess, threading, time, urllib.request, urllib.error, urllib.parse, uuid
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
LOCK = threading.Lock()
RENDER_LOCK = threading.Lock()  # free server: একটা করে render, parallel নয়
CLONE_SLOTS = vd.CLONE_SLOTS  # v9: ৮টা emotion/style reference (এক বড় sample থেকে ভাগ)
VOICE_DIR = Path(os.environ.get("MOTION_VOICE_DIR", BASE / "data" / "voice-samples"))

APP_NAME = os.environ.get("APP_NAME", "মোশন কারিগর")  # placeholder নিজের নাম; তাহসান পরে final করবে

# ---------- ৭২টা style (studio_data.py, নিজের design) ----------
STYLE_BY_ID = {s["id"]: s for s in STYLES}
SIZES = {"9:16": [1080, 1920], "16:9": [1920, 1080], "1:1": [1080, 1080], "4:5": [1080, 1350]}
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
def quality_gate(scenes, research=None, packaging=None, voice_score=None):
    """v10 weighted gate: research/script/audio/voice/sync/packaging, code দিয়ে /100।"""
    return ins.quality_report(scenes, research, packaging, voice_score)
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
        if scenes[i].get("icon") == scenes[i-1].get("icon"):
            scenes[i]["icon"] = md.next_icon(scenes[i]["icon"], scenes[i-1]["icon"])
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
    out = []
    for pid in (order or [p["id"] for p in PROVIDERS]):
        p = next(x for x in PROVIDERS if x["id"] == pid)
        key = os.environ.get(p["env"], "").strip()
        extra_ok = True
        if pid == "cloudflare":
            extra_ok = bool(os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip())
        out.append({"id": pid, "name": p["name"], "env": p["env"],
                    "key_set": bool(key) and extra_ok,
                    "note": "চালু" if (key and extra_ok) else "key নেই — key এলে চালু হবে"})
    return out

def _http_json(url, payload, headers, timeout=45):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "MotionKarigor/1.0", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

def call_provider(pid, prompt):
    """একটা provider ডাকো; সফল হলে text, ব্যর্থ/limit হলে exception (rotation পরেরটায় যাবে)।"""
    if pid == "gemini":
        key = os.environ["GEMINI_API_KEY"].strip().strip('"').strip("'").strip()
        model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
        d = _http_json(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                       {"contents": [{"parts": [{"text": prompt}]}]}, {"x-goog-api-key": key})
        return d["candidates"][0]["content"]["parts"][0]["text"]
    if pid in ("groq", "openrouter", "zai"):
        cfg = {
            "groq": ("https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY",
                     os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")),
            "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY",
                           os.environ.get("OPENROUTER_MODEL", "openrouter/free")),
            "zai": ("https://api.z.ai/api/paas/v4/chat/completions", "ZAI_API_KEY",
                    os.environ.get("ZAI_MODEL", "glm-4.7-flash")),
        }[pid]
        d = _http_json(cfg[0], {"model": cfg[2], "messages": [{"role": "user", "content": prompt}]},
                       {"Authorization": f"Bearer {os.environ[cfg[1]]}"})
        return d["choices"][0]["message"]["content"]
    if pid == "cloudflare":
        acc = os.environ["CLOUDFLARE_ACCOUNT_ID"]; tok = os.environ["CLOUDFLARE_API_TOKEN"]
        model = os.environ.get("CLOUDFLARE_MODEL", "@cf/meta/llama-3.3-70b-instruct-fp8-fast")
        d = _http_json(f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{model}",
                       {"messages": [{"role": "user", "content": prompt}]},
                       {"Authorization": f"Bearer {tok}"})
        return d["result"]["response"]
    raise ValueError(pid)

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
    for i in range(1, len(clean)):  # পরপর একই icon/layout/template নয়
        if clean[i]["icon"] == clean[i-1]["icon"]:
            clean[i]["icon"] = md.next_icon(clean[i]["icon"], clean[i-1]["icon"])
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
        ("point", "প্রথম ধাপ", "কোথা থেকে শুরু করবেন", "ফ্রি উপায়ে, টাকা ছাড়াই শুরু", "check"),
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
def default_store():
    return {"projects": [], "triggers": [], "queue": [], "custom_styles": [], "favorites": [],
            "settings": {"provider_order": [p["id"] for p in PROVIDERS],
                         "fixed_voice": "gemini",  # v15: নির্দিষ্ট voice, চুপচাপ বদল নয়
                         "style_order": [s["id"] for s in STYLES],
                         "section_order": ["new", "projects", "editor", "voice", "triggers", "queue", "ai"]}}

def load_store():
    # v15: SQLite থেকে; পুরনো data/store.json থাকলে প্রথমবার migrate হয়
    # (storage.backend())। DB খালি হলে default।
    try:
        d = storage.backend().load()
    except Exception:
        d = None
    if isinstance(d, dict):
        base = default_store(); base.update(d)
        base["settings"] = {**default_store()["settings"], **d.get("settings", {})}
        return base
    return default_store()

def save_store(store):
    # v15: এক transaction-এ SQLite-এ; memory/file-এ অর্ধেক লেখা নয়।
    storage.backend().save(store)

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

def generate(topic, kind, vtype, emotion, seconds):
    """Rotation: ক্রম অনুযায়ী AI চেষ্টা, সব ব্যর্থ হলে template fallback + retry queue নোট।"""
    attempts = []
    prompt = AI_PROMPT.format(topic=topic, kind=kind, vtype=vtype, emotion=emotion, seconds=seconds,
        design_rules=md.DESIGN_PROMPT_RULES,
        instructions=effective_prompt_block(["trending_research","viral_script","audio_script_clone","scene_icon_sync","packaging","quality_gates"]))
    for st in provider_status(STORE["settings"]["provider_order"]):
        if not st["key_set"]:
            attempts.append({"provider": st["id"], "result": "key নেই, বাদ"})
            continue
        try:
            raw = call_provider(st["id"], prompt)
            script, scenes = parse_ai_scenes(raw)
            attempts.append({"provider": st["id"], "result": "draft সফল"})
            # v10 debate: পরের keyed AI critique+rewrite, ব্যর্থ হলে draft-ই থাকবে
            others = [x for x in provider_status(STORE["settings"]["provider_order"])
                      if x["key_set"] and x["id"] != st["id"]]
            if others:
                try:
                    crit = call_provider(others[0]["id"],
                        "তুমি কঠোর বাংলা ভিডিও সম্পাদক। নিচের draft-কে instruction অনুযায়ী যাচাই করে "
                        "দুর্বল scene ঠিক করে একই JSON আকারে শুধু উন্নত version দাও, অন্য কিছু নয়।\n"
                        + effective_prompt_block(["viral_script","audio_script_clone","scene_icon_sync","quality_gates"])
                        + "\nDraft:\n" + raw[:6000])
                    script2, scenes2 = parse_ai_scenes(crit)
                    if quality_gate(repair_scenes(scenes2))["score"] >= quality_gate(repair_scenes(scenes))["score"]:
                        script, scenes = script2, scenes2
                    attempts.append({"provider": others[0]["id"], "result": "critique সফল (debate)"})
                except Exception as e:
                    attempts.append({"provider": others[0]["id"],
                                     "result": f"critique ব্যর্থ, draft রাখা: {type(e).__name__}"})
            return script, repair_scenes(scenes), st["id"], attempts, False
        except Exception as e:  # limit/error — নীরবে পরের AI
            attempts.append({"provider": st["id"], "result": f"ব্যর্থ/limit: {type(e).__name__} {getattr(e, 'code', '')}".strip()})
    script, scenes = template_fallback(topic, kind, vtype, emotion, seconds)
    return script, repair_scenes(scenes), "template-fallback", attempts, True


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
    """প্রতিটা scene-এ start/end, subtitle, icon, image keyword, movement — voice_line-এর সাথে sync।"""
    t = 0.0
    for i, s in enumerate(scenes):
        line = str(s.get("voice_line") or s.get("title") or "")
        s["icon"] = ("warning" if s.get("type") == "warning" else
                     _icon_for(line + " " + str(s.get("title","")), s.get("icon", "bolt")))
        if i and s["icon"] == scenes[i-1]["icon"]:
            s["icon"] = md.next_icon(s["icon"], scenes[i-1]["icon"])
        # image: নিজের generated visual-এর keyword (placeholder নয়, render-এ gradient+icon দিয়ে তৈরি)
        s["image_keyword"] = (topic + " " + str(s.get("title",""))).strip()[:80]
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
            cues = [{"word": str(s.get("title",""))[:30], "icon": s["icon"],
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
    return scenes
_CHAPTER_BEATS = ["কেন এটা দরকার", "কোথা থেকে শুরু", "প্রথম সেটআপ", "আসল কাজের ধাপ",
 "উদাহরণ দিয়ে দেখুন", "সাধারণ ভুল", "ভালো ফল পাওয়ার ট্রিক", "নিজে যাচাই করুন"]
def expand_to_duration(scenes, topic, seconds, emotion="উৎসাহী", vtype="tutorial", kind="motion"):
    """Long video: base scene-গুলোকে chapter ধরে beat-এ ভাগ করে target duration পর্যন্ত বাড়াও।
    AI একবারেই ২০ মিনিটের JSON দিতে পারে না — chapter কাঠামো deterministic, প্রতি beat-এ
    আলাদা title/voice/icon/movement, মোট সময় target-এর ±৫%-এর মধ্যে।"""
    seconds = int(seconds)
    if seconds <= 60:
        # short-ও target মেলাও: scene সময় অনুপাতে scale
        total = sum(s["seconds"] for s in scenes) or 1
        for s in scenes:
            s["seconds"] = round(max(1.5, s["seconds"] * seconds / total), 2)
        return sync_scenes(repair_scenes(scenes), topic, vtype, kind)
    per_scene = 6.0
    n = max(12, round(seconds / per_scene))
    hook, cta = scenes[0], scenes[-1]
    middle = [s for s in scenes[1:-1]] or scenes
    out = [dict(hook, seconds=per_scene)]
    for i in range(n - 2):
        base = middle[i % len(middle)]
        beat = _CHAPTER_BEATS[i % len(_CHAPTER_BEATS)]
        chapter = i // len(_CHAPTER_BEATS) + 1
        title = " ".join(beat.split()[:8])
        out.append({"id": uuid.uuid4().hex[:8],
            "type": "warning" if "ভুল" in beat else ("step" if i % 2 else "point"),
            "kicker": beat, "title": title,
            "sub": " ".join(str(base.get("sub") or topic).split()[:12]),
            "seconds": per_scene, "layout": "text-icon", "icon": base.get("icon", "bolt"),
            "emotion": ("সিরিয়াস" if "ভুল" in beat else
                        "অবাক" if "ট্রিক" in beat else
                        "উৎসাহী" if i % 4 == 0 else "বন্ধুসুলভ"),
            "voice_line": f"{beat}। {base.get('voice_line') or topic} এই ধাপটা মন দিয়ে দেখুন।"})
    out.append(dict(cta, seconds=per_scene))
    return sync_scenes(repair_scenes(out), topic, vtype, kind)
def render_estimate(seconds, size="9:16"):
    """সৎ render হিসাব: free CPU-তে 1080p Remotion ধীর; chunk ছাড়া লম্বা ভিডিও ঘণ্টা লাগতে পারে।"""
    seconds = int(seconds)
    # মোটামুটি: 1080p 30fps free/shared CPU-তে প্রতি ভিডিও-সেকেন্ডে ~4-10s render
    lo, hi = seconds * 4, seconds * 10
    chunks = max(1, (seconds + 299) // 300)
    return {"video_seconds": seconds, "size": size,
        "estimate_minutes": [round(lo/60), round(hi/60)], "chunks_5min": chunks,
        "note": ("Short render কয়েক মিনিটে হবে।" if seconds <= 60 else
                 f"লম্বা ভিডিও free CPU-তে আনুমানিক {round(lo/60)}-{round(hi/60)} মিনিট render লাগতে পারে; "
                 f"{chunks}টা ৫-মিনিটের chunk-এ ভাগ করে render করাই নিরাপদ, একটানা নয়। "
                 "Script/scene/voice sync এখনই তৈরি, MP4 render queue-তে chunk অনুযায়ী হবে।")}

def create_project(topic, kind="motion", vtype="tutorial", size="9:16", style="neon-circuit",
                   emotion="উৎসাহী", seconds=30, source="manual", voice_style="auto"):
    seconds = int(seconds) if int(seconds) in DURATION_OPTIONS else min(DURATION_OPTIONS, key=lambda x: abs(x-int(seconds)))
    script, scenes, used, attempts, fallback = generate(topic, kind, vtype, emotion, seconds)
    scenes = expand_to_duration(scenes, topic, seconds, emotion, vtype, kind)
    script = " ".join(s["voice_line"] for s in scenes)
    st, style_reason = choose_style(topic, kind, vtype, emotion)  # manual style নয়, AI বাছে
    proj = {
        "id": uuid.uuid4().hex[:10], "topic": topic, "kind": kind, "video_type": vtype,
        "size": size if size in SIZES else "9:16", "style": st["id"], "style_reason": style_reason, "emotion": emotion,
        "script": script, "scenes": scenes, "stage": "scene",
        "colors": {"bg": st["bg"], "bg2": st["bg2"], "text": st["text"], "accent": st["accent"]},
        "voice": VOICES[0], "voice_style": voice_style if voice_style in vd.VOICE_STYLES else "auto",
        "music": st.get("music_suggestion", MUSICS[0]), "music_volume": 30,
        "logo": {"text": "", "image": "", "corner": "top-right", "size": 64},
        "ai_used": used, "ai_attempts": attempts, "source": source,
        "research": ins.research_score(topic, source),
        "packaging": ins.packaging_for(topic, scenes, seconds, vtype),
        "instruction_stages": ins.STAGE_ORDER, "quality": quality_gate(scenes),
        "duration_seconds": seconds, "total_seconds": round(sum(x["seconds"] for x in scenes), 1),
        "render_estimate": render_estimate(seconds, size if size in SIZES else "9:16"),
        "created": now_str(), "updated": now_str(),
    }
    if kind == "cartoon":
        proj["cartoon"] = cartoon_plan(topic, scenes)
    vd.direct_project(proj)  # v9: প্রতিটা scene-এ emotion/pronunciation direction
    proj["quality"] = quality_gate(scenes, proj["research"], proj["packaging"],
                                   proj["voice_direction"]["score"])
    with LOCK:
        STORE["projects"].insert(0, proj)
        if fallback:
            STORE["queue"].insert(0, {"id": uuid.uuid4().hex[:8], "kind": "ai-retry",
                "project_id": proj["id"], "topic": topic, "status": "অপেক্ষা — AI limit/key এলে আবার চেষ্টা হবে",
                "created": now_str()})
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

def clone_status():
    d = VOICE_DIR; out = []
    manifest = vd.read_manifest(d) if d.exists() else None
    seg_by_slot = {x.get("slot"): x for x in (manifest or {}).get("segments", [])}
    for i, slot in enumerate(CLONE_SLOTS):
        f = next((x for x in d.glob(f"slot-{i}.*")), None) if d.exists() else None
        seg = seg_by_slot.get(i) or {}
        out.append({"slot": i, "emotion": slot, "present": bool(f),
                    "file": f.name if f else None,
                    "seconds": seg.get("seconds"),
                    "source": "master-split" if seg else ("আলাদা upload" if f else None),
                    "note": (f"reference তৈরি ({seg.get('seconds')} সেকেন্ড)" if seg else
                             "sample আছে" if f else
                             "বাকি — এক বড় ২-৩ মিনিটের sample দিলে নিজে ভাগ হবে")})
    return out

def clone_engine_status():
    """সৎ clone অবস্থা: sample থাকা আর clone engine চালু থাকা এক কথা নয়।"""
    slots = clone_status()
    ready = sum(1 for x in slots if x["present"])
    d = VOICE_DIR
    manifest = vd.read_manifest(d) if d.exists() else None
    master = next((x.name for x in d.glob("master.*")), None) if d.exists() else None
    hook = bool(os.environ.get("CLONE_TTS_URL", "").strip())
    if hook and ready >= 5:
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
            "engine_hook_configured": hook,
            "engine_ready": bool(hook and ready >= 5),
            "fallback": "gemini-tts -> google-free-tts -> guide-voice",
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
    import shutil, tempfile
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ValueError("MP3 decode-এর ffmpeg এই server-এ নেই")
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
    real_tts_ok = total <= 180 and len(proj["scenes"]) <= 24
    all_samples, plan, t = [], [], 0.0
    clone_used = 0
    # v16: clone engine না থাকলে পুরো script এক request-এ (quota বাঁচে,
    # ধারাবাহিকতা থাকে)। clone থাকলে আগের scene-পথ (hook/CTA clone আগে)।
    whole, voice_requests = None, 0
    if real_tts_ok and not clone["engine_ready"] \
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
        if real_tts_ok and os.environ.get("MOTION_DISABLE_REAL_TTS") != "1" \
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
                + ("; ".join(errors) or
                   ("লম্বা ভিডিও একবারে voice হয় না, chunk লাগবে" if not real_tts_ok
                    else "voice route বন্ধ আছে"))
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
    if not real_tts_ok:
        note += " লম্বা ভিডিওর voice chunk ধরে বানাতে হবে (একবারে নয়)।"
    if whole is not None:
        note += (f" পুরো script {voice_requests} request-এ voice হয়েছে "
                 f"({len(plan)} scene-এর জন্য আলাদা আলাদা নয়)।")
    return {"voice_file": str(voice_path), "music_file": str(music_path),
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

def run_render_job(job_id):
    """Queue job একবার চালাও (একটা করে, RENDER_LOCK): audio -> render -> MP4।

    ব্যর্থ হলে queue_engine-এর নিয়ম: transient হলে সর্বোচ্চ ৩বার চেষ্টা
    (অপেক্ষা বাড়ে, অপেক্ষার সময় lock ছাড়া — বাকি queue চলবে);
    ৩বারের পর/শক্ত ব্যর্থতায় (quota/login) DLQ + alert, পরের item চলবে।
    """
    with RENDER_LOCK:
        with LOCK:
            job = next((q for q in STORE["queue"] if q["id"] == job_id), None)
            proj = next((x for x in STORE["projects"] if job and x["id"] == job["project_id"]), None)
            if not job or not proj or job.get("state") in ("done", "dlq", "running"):
                return
            job["state"] = "running"
            job["status"] = "render চলছে…"; save_store(STORE)
        try:
            audio = build_project_audio(proj)
            rdir = BASE / "data" / "renders"; rdir.mkdir(parents=True, exist_ok=True)
            out_mp4 = rdir / f"{proj['id']}.mp4"
            # v11 fix: app-এর ভিতরের renderer-ই প্রধান পথ। আগে শুধু Remotion ছিল,
            # live Render server-এ remotion-template/node নেই বলে MP4 কখনোই হতো না।
            try:
                import builtin_render
                builtin_render.render_mp4(proj, audio["mixed_file"], out_mp4)
                route = "builtin (Pillow+ffmpeg)"
            except Exception as be:
                if not (REMOTION_DIR / "package.json").exists():
                    raise RuntimeError(f"builtin render ব্যর্থ: {be}")
                route = f"remotion (builtin ব্যর্থ: {be})"
                props = remotion_export(proj)
                _remotion_render(proj, audio, props, out_mp4)
            q = quality.check_mp4(out_mp4, proj)  # v15 post-render gate
            with LOCK:
                proj["render"] = {"mp4": str(out_mp4), "size": proj["size"],
                                  "bytes": out_mp4.stat().st_size, "at": now_str(),
                                  "route": route, "audio_note": audio["honest_note"],
                                  "voice_route": audio.get("voice_route"),
                                  "voice_plan": audio.get("voice_plan"),
                                  "quality": q}
                job["quality"] = q
                job["mp4"] = str(out_mp4)
                if q["pass"]:
                    qe.apply_success(job)
                    job["status"] = "তৈরি — quality pass, MP4 download করা যাবে"
                else:
                    # quality FAIL: একই render আবার করে লাভ নেই — DLQ + alert
                    job["state"] = "dlq"; job["alert"] = True
                    job["alert_reason"] = "quality FAIL: " + "; ".join(q["failures"])
                    job["last_error"] = job["alert_reason"]
                    job["status"] = "তৈরি কিন্তু " + job["alert_reason"]
                save_store(STORE)
        except Exception as e:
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
    return qe.queue_summary(STORE["queue"], STORE.get("publish_queue", []))

def requeue_item(queue_name, item_id):
    """DLQ/retry item হাতে আবার queue-তে (attempts/alert reset)।"""
    with LOCK:
        item = next((x for x in STORE.get(queue_name, []) if x["id"] == item_id), None)
        if not item:
            return None
        qe.requeue(item)
        if queue_name == "publish_queue":
            item["status"] = "approved_ready"; item["note"] = "আবার queue-তে দেওয়া হয়েছে।"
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
        out_mp4 = rdir / f"{proj['id']}.mp4"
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
    """RSS XML থেকে title list (namespace-নিরপেক্ষ)।"""
    out = []
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return out
    for item in root.iter():
        if item.tag.rsplit("}", 1)[-1] != "item":
            continue
        title = ""
        for child in item:
            if child.tag.rsplit("}", 1)[-1] == "title" and child.text:
                title = _html.unescape(child.text).strip(); break
        # Google News title-এ " - সূত্র" থাকে, কেটে ফেলো
        title = re.sub(r"\s+-\s+[^-]{2,40}$", "", title).strip()
        if 4 <= len(title) <= 160:
            out.append({"title": title, "source": source})
    return out
def score_topic(title, rank=0):
    t = title.lower()
    score = sum(v for k, v in _NICHE.items() if k in t)
    score += max(0, 10 - rank)          # উপরের trending = বেশি score
    if any(w in t for w in ("ক্রিকেট","ফুটবল","cricket","football")): score -= 6
    return score
def fetch_trending(force=False):
    """Cache ৩০ মিনিট; network ব্যর্থ হলে cache/evergreen — কাজ থামবে না।"""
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
                    rs = ins.research_score(it["title"], src, rank)
                    items.append({**it, "score": score_topic(it["title"], rank),
                                  "research_score": rs["score"], "verdict": rs["verdict"]})
        except Exception:
            continue
    if items:
        items.sort(key=lambda x: -x["score"])
        with LOCK:
            STORE["topics_cache"] = {"at": time.time(), "items": items[:30]}
            save_store(STORE)
        return items[:30]
    return cache.get("items") or [{"title": t, "source": "evergreen (নেটওয়ার্ক ব্যর্থ)",
                                   "score": score_topic(t)} for t in _EVERGREEN]
def pick_auto_topic():
    """সেরা score-এর নতুন বিষয়; আগের project/used-এর সাথে dedupe।"""
    used = {_topic_key(t) for t in STORE.get("used_topics", [])}
    used |= {_topic_key(p.get("topic", "")) for p in STORE.get("projects", [])}
    for it in fetch_trending():
        if it.get("research_score", 100) < 50:
            continue  # দুর্বল বিষয় জোর করে নয় (research gate)
        title = it["title"]
        topic = title if score_topic(title) >= 5 else f"{title} — সহজ বাংলায় জানুন"
        if _topic_key(topic) not in used and _topic_key(title) not in used:
            with LOCK:
                STORE.setdefault("used_topics", []).append(topic)
                del STORE["used_topics"][:-200]; save_store(STORE)
            return {"topic": topic, "source": it["source"], "score": it.get("score", 0),
                    "research": ins.research_score(title, it["source"]),
                    "raw_title": title}
    for t in _EVERGREEN:
        if _topic_key(t) not in used:
            with LOCK:
                STORE.setdefault("used_topics", []).append(t); save_store(STORE)
            return {"topic": t, "source": "evergreen", "score": score_topic(t), "raw_title": t}
    # সব used হলেও থামবে না: তারিখসহ নতুন angle
    topic = f"{_EVERGREEN[0]} — {now_str()[:10]} আপডেট"
    return {"topic": topic, "source": "evergreen-new-angle", "score": 1, "raw_title": topic}


# ---------- Publish queue: একবার batch approve, তারপর serially সময়মতো ----------
# সৎ gate: YouTube/Facebook এখনো যুক্ত নয় (env token নেই) — তাই publish হবে না,
# item "ready" হয়ে অপেক্ষা করবে। যুক্ত হলেই একই queue থেকে serially যাবে।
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
def approve_batch(times=None, platform="both", project_ids=None):
    """সব/বাছা project একবারে Final OK + publish queue-তে serial সাজানো।"""
    times = times or [t["time"] for t in STORE["triggers"] if t.get("enabled", True)] or ["19:30", "21:00"]
    with LOCK:
        projects = [x for x in STORE["projects"] if not project_ids or x["id"] in project_ids]
        queued_ids = {q["project_id"] for q in STORE.setdefault("publish_queue", [])
                      if q["status"] in ("approved_ready", "ready_waiting_connection")}
        todo = [x for x in projects if x["id"] not in queued_ids]
        slots = _publish_slots(times, len(todo))
        made = []
        for proj, slot in zip(todo, slots):
            proj["stage"] = "final_ok"; proj["updated"] = now_str()
            item = {"id": uuid.uuid4().hex[:8], "project_id": proj["id"], "topic": proj["topic"],
                    "platform": platform, "publish_at": slot.strftime("%Y-%m-%d %H:%M"),
                    "status": "approved_ready", "approved_at": now_str(), "note": "",
                    **qe.new_item_fields()}
            STORE["publish_queue"].append(item); made.append(item)
        STORE["publish_queue"].sort(key=lambda q: q["publish_at"])
        save_store(STORE)
    return made, times
def _publish_attempt(q, conn):
    """একটা publish item-এর চেষ্টা। ব্যর্থ হলে exception — retry/DLQ উপরে।"""
    need = ["youtube", "facebook"] if q["platform"] == "both" else [q["platform"]]
    missing = [n for n in need if not conn[n]]
    if missing:
        q["status"] = "ready_waiting_connection"; q["state"] = "waiting"
        q["note"] = ("সময় হয়েছে, ভিডিও ready — কিন্তু " + "/".join(missing) +
                     " এখনো যুক্ত নয়, তাই publish হয়নি। যুক্ত হলেই এই queue থেকে যাবে।")
    else:
        q["status"] = "ready_to_publish"; qe.apply_success(q)
        q["note"] = "যুক্ত আছে, publisher চালু হলেই যাবে।"

def publish_due_check():
    """সময় হলে serially একটা করে সফল item; একটা ব্যর্থ হলে retry/DLQ-তে সরিয়ে
    পরের due item চলবে — পুরো queue আটকাবে না। যুক্ত না থাকলে সৎ ready-অপেক্ষা।"""
    now = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    conn = publish_connected(); acted = []
    with LOCK:
        for q in sorted(STORE.get("publish_queue", []), key=lambda x: x["publish_at"]):
            if q["status"] != "approved_ready" or q["publish_at"] > now:
                continue
            if q.get("state") == "retry_wait" and not qe.is_due(q):
                continue  # অপেক্ষার সময় হয়নি; বাকিরা চলুক
            try:
                _publish_attempt(q, conn)
                acted.append(q)
                break  # serial: একবারে একটা সফল/অপেক্ষমাণ item
            except Exception as e:
                qe.apply_failure(q, e)
                if q["state"] == "dlq":
                    q["status"] = "dlq"
                    q["note"] = "⚠ DLQ: publish ব্যর্থ — " + q["alert_reason"]
                else:
                    q["note"] = (f"publish ব্যর্থ (চেষ্টা {q['attempts']}/{qe.MAX_ATTEMPTS}): {e} "
                                 f"— {q['retry_delay_seconds']} সেকেন্ড পর আবার চেষ্টা হবে")
                acted.append(q)
                continue  # ব্যর্থ item সরলো, পরের due item এখনই চলবে
        if acted: save_store(STORE)
    return acted
def _fmt_publish_queue():
    q = STORE.get("publish_queue", [])
    if not q: return "Publish queue খালি।"
    conn = publish_connected()
    head = "Publish queue (serial): "
    body = " · ".join(f"{x['publish_at']} {x['topic'][:30]} [{x['status']}]" for x in q[:8])
    tail = "" if all(conn.values()) else " YouTube/Facebook যুক্ত না হওয়া পর্যন্ত ready হয়ে অপেক্ষা করবে, publish হবে না।"
    return head + body + tail

# ---------- Trigger scheduler (Asia/Dhaka) ----------
def scheduler():
    fired = set()
    while True:
        try:
            now = datetime.now(TZ)
            hm, day = now.strftime("%H:%M"), now.strftime("%Y-%m-%d")
            for tr in list(STORE["triggers"]):
                key = (tr["id"], day, hm)
                if tr.get("enabled", True) and tr.get("time") == hm and key not in fired:
                    fired.add(key)
                    run_trigger(tr)
            publish_due_check()
            resume_due_retries()
        except Exception:
            pass
        time.sleep(20)

def run_trigger(tr):
    made = []
    for i in range(max(1, min(10, int(tr.get("count", 1))))):
        # বিষয় খালি/auto হলে trending থেকে নিজে বাছে (প্রতিটা ভিডিওতে আলাদা, dedupe)
        topic = tr.get("topic") or pick_auto_topic()["topic"]
        p = create_project(topic, tr.get("kind", "motion"), tr.get("video_type", "tutorial"),
                           tr.get("size", "9:16"), tr.get("style", "neon-circuit"),
                           tr.get("emotion", "উৎসাহী"), int(tr.get("seconds", 30)),
                           source=f"trigger {tr.get('time','')}")
        made.append(p["id"])
        with LOCK:
            STORE["queue"].insert(0, {"id": uuid.uuid4().hex[:8], "kind": "video-package",
                "project_id": p["id"], "topic": p["topic"],
                "status": "তৈরি — তাহসানের OK-এর জন্য অপেক্ষা", "created": now_str()})
            save_store(STORE)
    return made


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
        made, used = approve_batch(times or None, platform,
                                   [STORE["projects"][0]["id"]] if only_last else None)
        if not made:
            return _reply("সব ভিডিও আগেই approve হয়ে queue-তে আছে। " + _fmt_publish_queue(), action="publish_queue")
        conn = publish_connected()
        honest = "" if all(conn.values()) else " সৎ কথা: YouTube/Facebook এখনো যুক্ত নয়, তাই সময় হলে ready হয়ে অপেক্ষা করবে — যুক্ত হলেই এই queue থেকে একটা করে যাবে, তোমাকে আর approve করতে হবে না।"
        return _reply(f"✅ একবারে {len(made)}টা ভিডিও approve করে publish queue-তে সাজিয়েছি ({', '.join(used)}-এ একটা করে, serially)। "
                      + _fmt_publish_queue() + honest,
                      action="publish_approved", data={"approved": len(made), "times": used})
    if wants_publish and wants_list:
        return _reply(_fmt_publish_queue(), action="publish_queue")
    if wants_publish:
        return _reply("Publish queue তৈরি আছে। শুধু বলো “সব approve করে রাত ৯টায় publish সেট করো” — একবার approve করলেই সময়মতো একটা করে যাবে। "
                      "তবে YouTube/Facebook এখনো যুক্ত নয়, যুক্ত না হলে ready হয়ে অপেক্ষা করবে। " + _fmt_publish_queue(),
                      action="publish_explain")

    # --- Full app control: render/audio/open/duplicate/backup/queue/trigger run ---
    last = STORE["projects"][0] if STORE["projects"] else None
    if _has(t, "render", "mp4 বানাও", "ভিডিও download"):
        if not last: return _reply("Render করার ভিডিও নেই।", action="render_none")
        job = {"id": uuid.uuid4().hex[:8], "kind": "render", "project_id": last["id"],
               "topic": last["topic"], "status": "render queue-তে আছে", "created": now_str(),
               **qe.new_item_fields()}
        with LOCK: STORE["queue"].insert(0, job); save_store(STORE)
        threading.Thread(target=run_render_job, args=(job["id"],), daemon=True).start()
        return _reply(f"🎞 “{last['topic'][:50]}” render শুরু করেছি। শেষ হলে MP4 download করা যাবে।",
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
        import copy as _copy
        q = _copy.deepcopy(last); q["id"] = uuid.uuid4().hex[:10]
        q["topic"] += " (কপি)"; q["created"] = q["updated"] = now_str()
        with LOCK: STORE["projects"].insert(0, q); save_store(STORE)
        return _reply(f"✅ কপি হয়েছে: “{q['topic'][:60]}”।", action="duplicated", data={"project_id": q["id"]})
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
        return _reply(f"✅ {tr['time']}-এর trigger এখনই চালিয়েছি, {len(made)}টা ভিডিও তৈরি।",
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
        return _reply(f"✅ Backup নিয়েছি ({len(STORE['projects'])} project, {len(STORE['triggers'])} trigger)।",
                      action="backup")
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
                           voice_style=_vstyle or d.get("voice_style", "auto"))
        with LOCK:
            STORE["queue"].insert(0, {"id": uuid.uuid4().hex[:8], "kind": "video-package",
                "project_id": p["id"], "topic": p["topic"],
                "status": "তৈরি — তাহসানের OK-এর জন্য অপেক্ষা", "created": now_str()})
            save_store(STORE)
        return _reply(f"✅ ভিডিও তৈরি: “{p['topic']}” — {len(p['scenes'])} scene, emotion {p['emotion']}, "
                      f"AI: {p['ai_used']}" + (f", বিষয় এসেছে {picked['source']} থেকে" if picked else "") +
                      f", quality {p['quality']['score']}/100, দৈর্ঘ্য {p['total_seconds']:.0f} সেকেন্ড। "
                      + (p["render_estimate"]["note"] + " " if p["duration_seconds"] > 60 else "")
                      + "Queue-তে আছে, তোমার OK-এর জন্য অপেক্ষা।",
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
        pk = STORE["projects"][0].get("packaging") or ins.packaging_for(
            STORE["projects"][0]["topic"], STORE["projects"][0]["scenes"],
            STORE["projects"][0].get("duration_seconds", 30))
        return _reply(f"Title: {pk['chosen_title']}। Thumbnail লেখা: {pk['thumbnail']['text']}। "
                      f"Tags: {', '.join(pk['tags'][:8])}। Hashtags: {' '.join(pk['hashtags'])}। "
                      f"Pinned comment: {pk['pinned_comment']}",
                      action="packaging", data={"packaging": pk})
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
        ready = [p["name"] for p in provider_status(STORE["settings"]["provider_order"]) if p["key_set"]]
        return _reply(f"AI চালু: {', '.join(ready) if ready else 'key নেই, template draft চলবে'}। "
                      f"Project {len(STORE['projects'])}টা, queue {len(STORE['queue'])}টা। " + _fmt_triggers(),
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
        for pid in STORE["settings"]["provider_order"]:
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
    raise last

def _google_tts(text, direction=None):
    # free, key লাগে না; লম্বা লেখা টুকরো করে জোড়া
    chunks, cur = [], ""
    for word in text.split():
        if len(cur) + len(word) + 1 > 180:
            chunks.append(cur); cur = word
        else:
            cur = (cur + " " + word).strip()
    if cur: chunks.append(cur)
    audio = b""
    for c in chunks[:6]:
        url = ("https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl=bn&q="
               + urllib.parse.quote(c))
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            audio += r.read()
    if len(audio) < 500: raise ValueError("google tts empty")
    return audio, "audio/mpeg", "google-free-tts"

LAST_TTS_ERRORS = []
class VoiceGateError(RuntimeError):
    """নির্দিষ্ট voice পাওয়া যায়নি — robotic fallback দিয়ে চুপচাপ এগোনো নয়।"""

def fixed_voice_route():
    """Settings-এ বেছে রাখা নির্দিষ্ট voice route (default Gemini TTS)।
    'google-free' শুধু তাহসান নিজে বাছলেই; quota শেষে নিজে থেকে নয়।"""
    route = str((STORE.get("settings") or {}).get("fixed_voice") or "gemini").lower()
    return route if route in ("gemini", "google-free", "clone") else "gemini"

def voice_route_plan(proj=None):
    """Video তৈরির আগেই স্পষ্ট: কোন route-এ voice আসবে, ব্যর্থ হলে কী হবে।"""
    route = fixed_voice_route()
    clone = clone_engine_status()
    return {"fixed_voice": route,
            "route_label": {"gemini": "Gemini TTS (Google AI Studio)",
                            "google-free": "Google free TTS (তুমি নিজে বেছেছো)",
                            "clone": "তোমার clone voice"}[route],
            "clone_engine_ready": clone["engine_ready"],
            "mode": ("scene ধরে (clone hook/CTA আগে)" if clone["engine_ready"]
                     else "পুরো script এক request-এ (quota বাঁচে, ধারাবাহিকতা থাকে)"),
            "on_failure": "থামবে — robotic Google voice দিয়ে চুপচাপ video হবে না; কারণ জানানো হবে"}

def synth_speech(text, direction=None, allow_google_fallback=False,
                 max_chars=900):
    text = re.sub(r"[*#`_>]", "", str(text or "")).strip()[:max_chars]
    if not text: raise ValueError("empty text")
    if direction is None:
        spoken, _ = vd.pronounce_text(text)
        text = spoken
    errors = []
    route = fixed_voice_route()
    if route == "google-free" and allow_google_fallback:
        fns = (_google_tts,)  # তাহসান নিজে বেছেছে — তবেই
    elif allow_google_fallback and os.environ.get("MOTION_ALLOW_GOOGLE_FALLBACK") == "1":
        fns = (_gemini_tts, _google_tts)  # শুধু স্পষ্ট অনুমতি/env থাকলে
    else:
        fns = (_gemini_tts,)  # v15 gate: quota শেষ = থামো, robotic নয়
    for fn in fns:
        if fn is _google_tts and os.environ.get("MOTION_DISABLE_GOOGLE_TTS") == "1":
            errors.append("_google_tts: disabled"); continue
        try:
            out = fn(text, direction)
            LAST_TTS_ERRORS[:] = errors
            return out
        except Exception as e:
            # HTTP code দেখাও (key কখনো নয়) যাতে 401/404/429 আলাদা বোঝা যায়
            code = getattr(e, "code", "")
            errors.append(f"{fn.__name__}: {type(e).__name__} {code}".strip())
    LAST_TTS_ERRORS[:] = errors
    raise VoiceGateError(
        "নির্দিষ্ট voice (Gemini TTS) পাওয়া যায়নি — robotic Google voice দিয়ে "
        "চুপচাপ video বানানো হবে না। কারণ: " + "; ".join(errors) +
        "। quota reset হলে আবার চেষ্টা করো, বা Settings-এ নিজে voice বদলাও।")

# ---------- HTTP ----------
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
        n = int(self.headers.get("Content-Length", 0))
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return {}

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            return self._send(200, (BASE / "static" / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path.startswith("/static/"):
            f = BASE / "static" / Path(path).name
            if f.exists():
                ct = {".js": "text/javascript", ".css": "text/css", ".json": "application/json",
                      ".svg": "image/svg+xml", ".png": "image/png"}.get(f.suffix, "application/octet-stream")
                return self._send(200, f.read_bytes(), ct + "; charset=utf-8")
            return self._send(404, {"error": "পাওয়া যায়নি"})
        if path == "/manifest.json":
            return self._send(200, {"name": APP_NAME, "short_name": APP_NAME, "start_url": "/",
                                    "display": "standalone", "background_color": "#0b1220",
                                    "theme_color": "#0b1220", "icons": [
                    {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
                    {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"}]})
        if path == "/api/status":
            return self._send(200, {"app": APP_NAME, "time_dhaka": now_str(),
                "providers": provider_status(STORE["settings"]["provider_order"]),
                "styles": len(STYLES), "projects": len(STORE["projects"]),
                "triggers": len(STORE["triggers"]), "queue": len(STORE["queue"]),
                "queue_summary": queue_summary(), "assistant": True, "assistant_defaults": _defaults(), "rules": RULES, "duration_options": DURATION_OPTIONS, "voice": {"recognition": "bn-BD", "spoken_reply_default": True, "tts": "নির্দিষ্ট voice gate: clone/Gemini; quota শেষে থামে, robotic নয়", "voice_plan": voice_route_plan(), "loud_normalized": True, "clone": clone_engine_status(), "voice_styles": list(vd.VOICE_STYLES)}, "storage": storage.backend().status(), "instructions": {"stages": len(ins.STAGE_ORDER), "custom": len(_instr_store()["custom_instructions"]), "edited": list(_instr_store()["instruction_overrides"])}})
        if path == "/api/topics":
            return self._send(200, {"topics": fetch_trending(),
                "note": "Google Trends BD + Google News BD থেকে auto; আগের বিষয় repeat হবে না"})
        if path == "/api/publish-queue":
            return self._send(200, {"publish_queue": STORE.get("publish_queue", []),
                                    "connected": publish_connected(),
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
                "providers": provider_status(STORE["settings"]["provider_order"]),
                "voice_profiles": VOICE_PROFILES, "music_tracks": MUSIC_TRACKS,
                "clone_slots": clone_status(), "clone": clone_engine_status(),
                "voice_styles": [{"id": k, **v} for k, v in vd.VOICE_STYLES.items()],
                "characters": CHARACTERS,
                "backgrounds": BACKGROUNDS, "mouth_states": MOUTH_STATES,
                "custom_styles": STORE.get("custom_styles", []),
                "favorites": STORE.get("favorites", []),
                "projects": STORE["projects"], "triggers": STORE["triggers"], "rules": RULES,
                "queue": STORE["queue"], "publish_queue": STORE.get("publish_queue", []),
                "instructions": effective_stages(),
                "custom_instructions": _instr_store()["custom_instructions"],
                "publish_connected": publish_connected(), "settings": STORE["settings"]})
        m = re.match(r"^/api/characters/([\w-]+)\.svg$", path)
        if m:
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query)
            ch = next((c for c in CHARACTERS if c["id"] == m.group(1)), CHARACTERS[0])
            svg = character_svg(ch, q.get("mouth", ["বন্ধ"])[0], q.get("pose", ["সাধারণ"])[0],
                                blink=q.get("blink", ["0"])[0] == "1",
                                cloth=q.get("cloth", [None])[0])
            return self._send(200, svg.encode(), "image/svg+xml; charset=utf-8")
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

    def do_POST(self):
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
        m = re.match(r"^/api/(queue|publish_queue)/([\w-]+)/retry$", path)
        if m:  # DLQ/retry item হাতে আবার queue-তে
            item = requeue_item(m.group(1), m.group(2))
            if not item:
                return self._send(404, {"error": "item নেই"})
            return self._send(200, {"item": item, "queue_summary": queue_summary()})
        if path == "/api/projects":
            topic = str(b.get("topic", "")).strip()
            if not topic:
                return self._send(400, {"error": "বিষয় লিখুন"})
            p = create_project(topic, b.get("kind", "motion"), b.get("video_type", "tutorial"),
                               b.get("size", "9:16"), b.get("style", "neon-circuit"),
                               b.get("emotion", "উৎসাহী"), int(b.get("seconds", 30)),
                               voice_style=str(b.get("voice_style", "auto")))
            return self._send(201, p)
        m = re.match(r"^/api/projects/([\w-]+)/(duplicate|queue-render|ai-retry)$", path)
        if m:
            p = next((x for x in STORE["projects"] if x["id"] == m.group(1)), None)
            if not p:
                return self._send(404, {"error": "project নেই"})
            if m.group(2) == "duplicate":
                import copy
                q = copy.deepcopy(p); q["id"] = uuid.uuid4().hex[:10]
                q["topic"] += " (কপি)"; q["created"] = q["updated"] = now_str()
                with LOCK:
                    STORE["projects"].insert(0, q); save_store(STORE)
                return self._send(201, q)
            if m.group(2) == "queue-render":
                job = {"id": uuid.uuid4().hex[:8], "kind": "render", "project_id": p["id"],
                       "topic": p["topic"], "status": "render queue-তে আছে",
                       "created": now_str(), **qe.new_item_fields()}
                with LOCK:
                    STORE["queue"].insert(0, job); save_store(STORE)
                if b.get("run"):
                    threading.Thread(target=run_render_job, args=(job["id"],), daemon=True).start()
                    job = {**job, "status": "render চলছে…"}
                return self._send(201, job)
            # ai-retry: আবার AI চেষ্টা; সফল হলে scene বদল, না হলে আগের draft-ই থাকবে
            script, scenes, used, attempts, fallback = generate(
                p["topic"], p["kind"], p["video_type"], p["emotion"], 30)
            if not fallback:
                with LOCK:
                    p["script"], p["scenes"], p["ai_used"] = script, scenes, used
                    p["ai_attempts"] = attempts; p["updated"] = now_str(); save_store(STORE)
            return self._send(200, {"ai_used": used, "fallback": fallback, "project": p})
        if path == "/api/styles/custom":
            name = str(b.get("name", "")).strip()[:60]
            if not name:
                return self._send(400, {"error": "style-এর নাম দিন"})
            st = {"id": "custom-" + uuid.uuid4().hex[:8], "name": name, "category": "আমার style",
                  "bg": b.get("bg", "#111111"), "bg2": b.get("bg2", "#222222"),
                  "text": b.get("text", "#ffffff"), "accent": b.get("accent", "#ffd400"),
                  "font": b.get("font", "Hind Siliguri"), "anim": b.get("anim", "pop"),
                  "transition": "fade", "music_suggestion": "Energetic Promo"}
            with LOCK:
                STORE.setdefault("custom_styles", []).append(st); save_store(STORE)
            return self._send(201, st)
        if path == "/api/styles/favorite":
            sid = str(b.get("style_id", ""))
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
            ext = Path(str(b.get("filename", "sample.wav"))).suffix.lower().lstrip(".") or "wav"
            if ext not in ("wav", "mp3", "m4a", "aac", "ogg", "webm", "flac"):
                ext = "wav"
            d = VOICE_DIR; d.mkdir(parents=True, exist_ok=True)
            for old in d.glob(f"slot-{idx}.*"):
                old.unlink()
            (d / f"slot-{idx}.{ext}").write_bytes(data)
            sync_voice_metadata()
            return self._send(201, {"clone_slots": clone_status(), "clone": clone_engine_status()})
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
                p["audio"] = {k: audio[k] for k in ("seconds", "sync_plan", "voice_route", "honest_note", "clone_used_scenes")}
                save_store(STORE)
            return self._send(200, audio)
        if path == "/api/store/backup":
            d = BASE / "data" / "backups"; d.mkdir(parents=True, exist_ok=True)
            f = d / f"store-{datetime.now(TZ).strftime('%Y%m%d-%H%M%S')}.json"
            with LOCK:
                f.write_text(json.dumps(STORE, ensure_ascii=False, indent=1), encoding="utf-8")
            return self._send(201, {"backup": str(f), "projects": len(STORE["projects"]),
                                    "triggers": len(STORE["triggers"]), "queue": len(STORE["queue"]), "assistant": True, "assistant_defaults": _defaults(), "rules": RULES, "duration_options": DURATION_OPTIONS, "voice": {"recognition": "bn-BD", "spoken_reply_default": True}})
        if path == "/api/store/import":
            if not isinstance(b.get("projects"), list):
                return self._send(400, {"error": "ঠিক store JSON লাগবে"})
            with LOCK:
                for k in ("projects", "triggers", "queue", "custom_styles", "favorites", "settings"):
                    if k in b: STORE[k] = b[k]
                save_store(STORE)
            return self._send(200, {"projects": len(STORE["projects"])})
        if path == "/api/triggers":
            t = str(b.get("time", "")).strip()
            if not re.match(r"^\d{2}:\d{2}$", t):
                return self._send(400, {"error": "সময় ঠিক করে দিন (যেমন 09:00)"})
            tr = {"id": uuid.uuid4().hex[:8], "time": t, "topic": str(b.get("topic", ""))[:200],
                  "kind": b.get("kind", "motion"), "video_type": b.get("video_type", "tutorial"),
                  "size": b.get("size", "9:16"), "style": b.get("style", "neon-circuit"),
                  "emotion": b.get("emotion", "উৎসাহী"), "count": max(1, min(10, int(b.get("count", 1)))),
                  "seconds": int(b.get("seconds", 30)), "enabled": True}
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
            times = [t for t in b.get("times", []) if re.match(r"^\d{2}:\d{2}$", str(t))]
            made, used = approve_batch(times or None, str(b.get("platform", "both")),
                                       b.get("project_ids") or None)
            return self._send(200, {"approved": made, "times": used,
                "publish_queue": STORE.get("publish_queue", []),
                "connected": publish_connected(),
                "note": "একবার approve হয়েছে; সময়মতো serially যাবে। YouTube/Facebook যুক্ত না হলে ready হয়ে অপেক্ষা করবে।"})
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
            # drag-drop সাজানো মানুষও পারবে, agent-ও পারবে (একই কাঠামো)
            with LOCK:
                for k in ("provider_order", "style_order", "section_order"):
                    if isinstance(b.get(k), list) and b[k]:
                        STORE["settings"][k] = [str(x) for x in b[k]]
                if b.get("fixed_voice") in ("gemini", "google-free", "clone"):
                    STORE["settings"]["fixed_voice"] = b["fixed_voice"]
                save_store(STORE)
            return self._send(200, {"settings": STORE["settings"],
                                    "providers": provider_status(STORE["settings"]["provider_order"])})
        return self._send(404, {"error": "পাওয়া যায়নি"})

    def do_PUT(self):
        m = re.match(r"^/api/projects/([\w-]+)$", self.path.split("?")[0])
        if not m:
            return self._send(404, {"error": "পাওয়া যায়নি"})
        b = self._body()
        with LOCK:
            p = next((x for x in STORE["projects"] if x["id"] == m.group(1)), None)
            if not p:
                return self._send(404, {"error": "project নেই"})
            for k in ("topic", "kind", "video_type", "size", "style", "emotion", "script",
                      "scenes", "stage", "colors", "voice", "voice_style", "music", "music_volume", "logo", "cartoon"):
                if k in b:
                    p[k] = b[k]
            if p.get("voice_style") not in vd.VOICE_STYLES:
                p["voice_style"] = "auto"
            vd.direct_project(p)  # edit হলেই direction নতুন করে বসে
            p["updated"] = now_str(); save_store(STORE)
        return self._send(200, p)

    def do_DELETE(self):
        path = self.path.split("?")[0]
        m = re.match(r"^/api/instructions/custom/([\w-]+)$", path)
        if m:
            st = _instr_store()
            before = len(st["custom_instructions"])
            st["custom_instructions"] = [x for x in st["custom_instructions"] if x["id"] != m.group(1)]
            with LOCK: save_store(STORE)
            return self._send(200, {"deleted": before - len(st["custom_instructions"])})
        if path == "/api/clone-samples/master":
            d = VOICE_DIR
            removed = 0
            if d.exists():
                for f in list(d.glob("master.*")) + list(d.glob("slot-*.*")) + [d / "manifest.json"]:
                    if f.exists():
                        f.unlink(); removed += 1
            sync_voice_metadata()
            return self._send(200, {"deleted": removed, "clone": clone_engine_status(),
                                    "clone_slots": clone_status()})
        m = re.match(r"^/api/(projects|triggers|queue|publish_queue)/([\w-]+)$", path)
        if not m:
            return self._send(404, {"error": "পাওয়া যায়নি"})
        with LOCK:
            before = len(STORE[m.group(1)])
            STORE[m.group(1)] = [x for x in STORE[m.group(1)] if x["id"] != m.group(2)]
            save_store(STORE)
        return self._send(200, {"deleted": before - len(STORE[m.group(1)])})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8765"))
    threading.Thread(target=scheduler, daemon=True).start()
    print(f"{APP_NAME} চলছে: http://127.0.0.1:{port}  (db: {storage.db_path()})")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
