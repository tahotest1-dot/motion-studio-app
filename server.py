#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Motion Studio (আলাদা অ্যাপ, Phase 1 local build) — Tahsan Ahmmed-এর নিজের অ্যাপ।
Master Agent থেকে সম্পূর্ণ আলাদা। সম্পূর্ণ ফ্রি route: Python stdlib only, কোনো paid dependency নেই।
AI: Gemini -> Groq -> OpenRouter -> Z.AI -> Cloudflare rotation (env key থাকলে তবেই চালু)।
সব limit শেষ / key না থাকলে template fallback দিয়ে draft + queue-তে retry — কাজ থামবে না।
কোনো আসল key এই code-এ নেই; সব env থেকে পড়ে।
"""
import base64, json, os, re, shutil, subprocess, threading, time, urllib.request, urllib.error, uuid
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
LOCK = threading.Lock()

APP_NAME = os.environ.get("APP_NAME", "মোশন কারিগর")  # placeholder নিজের নাম; তাহসান পরে final করবে

# ---------- ৭২টা style (studio_data.py, নিজের design) ----------
STYLE_BY_ID = {s["id"]: s for s in STYLES}
SIZES = {"9:16": [1080, 1920], "16:9": [1920, 1080], "1:1": [1080, 1080], "4:5": [1080, 1350]}
EMOTIONS = ["উৎসাহী", "বন্ধুসুলভ", "অবাক", "সিরিয়াস", "হাসিখুশি CTA"]
VIDEO_TYPES = ["tutorial", "news", "list", "documentary", "phone-review", "advertising", "story"]
LAYOUTS = ["text", "text-icon", "text-image", "chart", "phone"]
ICONS = ["bolt", "gift", "shield", "cart", "phone", "star", "check", "bell", "heart", "play"]  # remotion-template-এর IconName-এর সাথে মিলিয়ে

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
        key = os.environ["GEMINI_API_KEY"]
        model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
        d = _http_json(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
                       {"contents": [{"parts": [{"text": prompt}]}]}, {})
        return d["candidates"][0]["content"]["parts"][0]["text"]
    if pid in ("groq", "openrouter", "zai"):
        cfg = {
            "groq": ("https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY",
                     os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")),
            "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY",
                           os.environ.get("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")),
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
6) নিজে score করো /100, 90-এর নিচে হলে দুর্বল scene আগে ঠিক করো।
শুধু JSON দাও, অন্য কিছু নয়:
{{"script":"পুরো voiceover লেখা","scenes":[{{"type":"hook|point|step|warning|cta","kicker":"ছোট উপরের লেখা","title":"বড় লেখা","sub":"নিচের লেখা","seconds":3.5,"layout":"text-icon","icon":"bolt","emotion":"উৎসাহী","voice_line":"এই scene-এ যা বলা হবে"}}]}}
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
            "icon": s.get("icon") if s.get("icon") in ICONS else "bolt",
            "emotion": str(s.get("emotion", "বন্ধুসুলভ"))[:30],
            "voice_line": str(s.get("voice_line", s.get("title", "")))[:300],
        })
    for i in range(1, len(clean)):  # পরপর একই icon/layout নয়
        if clean[i]["icon"] == clean[i-1]["icon"]:
            clean[i]["icon"] = next(x for x in ICONS if x != clean[i]["icon"])
        if clean[i]["layout"] == clean[i-1]["layout"]:
            clean[i]["layout"] = next(x for x in LAYOUTS if x != clean[i]["layout"])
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
                         "style_order": [s["id"] for s in STYLES],
                         "section_order": ["new", "projects", "editor", "voice", "triggers", "queue", "ai"]}}

def load_store():
    if DATA_FILE.exists():
        try:
            d = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            base = default_store(); base.update(d)
            base["settings"] = {**default_store()["settings"], **d.get("settings", {})}
            return base
        except Exception:
            pass
    return default_store()

def save_store(store):
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(DATA_FILE)

STORE = load_store()

def now_str():
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M")

def generate(topic, kind, vtype, emotion, seconds):
    """Rotation: ক্রম অনুযায়ী AI চেষ্টা, সব ব্যর্থ হলে template fallback + retry queue নোট।"""
    attempts = []
    prompt = AI_PROMPT.format(topic=topic, kind=kind, vtype=vtype, emotion=emotion, seconds=seconds)
    for st in provider_status(STORE["settings"]["provider_order"]):
        if not st["key_set"]:
            attempts.append({"provider": st["id"], "result": "key নেই, বাদ"})
            continue
        try:
            script, scenes = parse_ai_scenes(call_provider(st["id"], prompt))
            attempts.append({"provider": st["id"], "result": "সফল"})
            return script, scenes, st["id"], attempts, False
        except Exception as e:  # limit/error — নীরবে পরের AI
            attempts.append({"provider": st["id"], "result": f"ব্যর্থ/limit: {type(e).__name__} {getattr(e, 'code', '')}".strip()})
    script, scenes = template_fallback(topic, kind, vtype, emotion, seconds)
    return script, scenes, "template-fallback", attempts, True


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

def create_project(topic, kind="motion", vtype="tutorial", size="9:16", style="neon-circuit",
                   emotion="উৎসাহী", seconds=30, source="manual"):
    script, scenes, used, attempts, fallback = generate(topic, kind, vtype, emotion, seconds)
    st, style_reason = choose_style(topic, kind, vtype, emotion)  # manual style নয়, AI বাছে
    proj = {
        "id": uuid.uuid4().hex[:10], "topic": topic, "kind": kind, "video_type": vtype,
        "size": size if size in SIZES else "9:16", "style": st["id"], "style_reason": style_reason, "emotion": emotion,
        "script": script, "scenes": scenes, "stage": "scene",
        "colors": {"bg": st["bg"], "bg2": st["bg2"], "text": st["text"], "accent": st["accent"]},
        "voice": VOICES[0], "music": st.get("music_suggestion", MUSICS[0]), "music_volume": 30,
        "logo": {"text": "", "image": "", "corner": "top-right", "size": 64},
        "ai_used": used, "ai_attempts": attempts, "source": source,
        "created": now_str(), "updated": now_str(),
    }
    if kind == "cartoon":
        proj["cartoon"] = cartoon_plan(topic, scenes)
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
    d = BASE / "data" / "voice-samples"; out = []
    for i, slot in enumerate(CLONE_SLOTS):
        f = next((x for x in d.glob(f"slot-{i}.*")), None) if d.exists() else None
        out.append({"slot": i, "emotion": slot, "present": bool(f),
                    "file": f.name if f else None,
                    "note": "sample আছে" if f else "sample বাকি — ১০-১৫ সেকেন্ড শান্ত ঘরে রেকর্ড"})
    return out

def build_project_audio(proj):
    """Voice (fallback guide) + music synth + auto-duck mix; sync planসহ।"""
    outdir = BASE / "data" / "audio"; outdir.mkdir(parents=True, exist_ok=True)
    total = sum(s["seconds"] for s in proj["scenes"])
    profile = next((v for v in VOICE_PROFILES if v["name"] == proj["voice"]), VOICE_PROFILES[0])
    voice_path, plan = audio_engine.synth_guide_voice(
        proj["scenes"], outdir / f"{proj['id']}-voice.wav", pitch=profile["pitch"])
    music_path = audio_engine.synth_music(proj["music"], total,
        outdir / f"{proj['id']}-music.wav", volume=1.0)
    mixed = audio_engine.mix_duck(voice_path, music_path,
        outdir / f"{proj['id']}-mixed.wav", music_volume=proj["music_volume"]/100)
    lips = audio_engine.lipsync_frames(voice_path)
    return {"voice_file": str(voice_path), "music_file": str(music_path),
            "mixed_file": str(mixed), "seconds": round(total,2), "sync_plan": plan,
            "lipsync_frames": lips, "voice_route": profile["route"],
            "honest_note": "key/sample ছাড়া guide-voice fallback; আসল বাংলা TTS/clone key বা sample এলে"}

def remotion_export(proj):
    """remotion-template-এর scene JSON আকারে export (Phase 0 proof-এর একই কাঠামো)।"""
    scenes, subs, t = [], [], 0.0
    for s in proj["scenes"]:
        scenes.append({"type": s["type"], "kicker": s.get("kicker", ""), "title": s["title"],
                       "sub": s.get("sub", ""), "seconds": s["seconds"], "icon": s.get("icon", "bolt"),
                       "highlight": [], "character": s.get("character"),
                       "speaker": s.get("speaker")})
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
            "cartoon": proj.get("cartoon")}


# ---------- Render queue -> আসল MP4 (local Remotion) ----------
REMOTION_DIR = Path(os.environ.get("REMOTION_DIR", BASE.parent / "remotion-template"))
COMP_BY_SIZE = {"9:16": "Short", "16:9": "Long", "1:1": "Square", "4:5": "Portrait45"}

def run_render_job(job_id):
    """Queue job চালাও: audio build -> props -> Remotion render -> MP4 project-এ জোড়া।"""
    with LOCK:
        job = next((q for q in STORE["queue"] if q["id"] == job_id), None)
        proj = next((x for x in STORE["projects"] if job and x["id"] == job["project_id"]), None)
        if not job or not proj:
            return
        job["status"] = "render চলছে…"; save_store(STORE)
    try:
        audio = build_project_audio(proj)
        props = remotion_export(proj)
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
        with LOCK:
            proj["render"] = {"mp4": str(out_mp4), "size": proj["size"],
                              "bytes": out_mp4.stat().st_size, "at": now_str(),
                              "audio_note": audio["honest_note"]}
            job["status"] = "তৈরি — MP4 download করা যাবে"; job["mp4"] = str(out_mp4)
            save_store(STORE)
    except Exception as e:
        with LOCK:
            job["status"] = f"render ব্যর্থ: {e} — আবার চেষ্টা করা যাবে"; save_store(STORE)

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
        except Exception:
            pass
        time.sleep(20)

def run_trigger(tr):
    made = []
    for i in range(max(1, min(10, int(tr.get("count", 1))))):
        topic = tr.get("topic") or f"আজকের {tr.get('video_type','tutorial')} ভিডিও {i+1}"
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
 "পাবলিশ":"publish","আপলোড":"publish","পোস্ট":"publish","উত্সাহী":"উৎসাহী","উৎসাহি":"উৎসাহী",
 "বন্ধুসুলভ":"বন্ধুসুলভ","বিস্ময়":"অবাক","সিরিয়াস":"সিরিয়াস","হাসিখুশি":"হাসিখুশি",
 "টিউটোরিয়াল":"tutorial","খবর":"news","ডকুমেন্টারি":"documentary","বিজ্ঞাপন":"advertising",
 "গল্প":"story","লিস্ট":"list","টপ":"list","মোশন":"motion","সকাল":"সকাল","রাত":"রাত",
 "দুপুর":"দুপুর","বিকেল":"বিকেল","বিকাল":"বিকেল","সন্ধ্যা":"সন্ধ্যা","প্রতিদিন":"প্রতিদিন"}
def _norm(text):
    t = str(text or "").translate(_BN_DIGITS).lower()
    t = re.sub(r"[।,!?;:'\"()\[\]{}]", " ", t)
    words = [_FIX.get(w, w) for w in t.split()]
    return " ".join(words)
def _has(t, *keys):
    return any(k in t for k in keys)
def _parse_times(t):
    """সকাল ৯টা / রাত ৯:৩০ / নয়টা / 9 baje / 21:00 — সব রকম থেকে 24h time list।"""
    out = []
    def add(h, m=0, period=""):
        h, m = int(h), int(m)
        if period in ("রাত","সন্ধ্যা","বিকেল") and h < 12: h += 12
        if period == "দুপুর" and h < 12: h += 12
        if period == "সকাল" and h == 12: h = 0
        if 0 <= h <= 23 and 0 <= m <= 59:
            v = f"{h:02d}:{m:02d}"
            if v not in out: out.append(v)
    for m in re.finditer(r"(সকাল|দুপুর|বিকেল|সন্ধ্যা|রাত)?\s*(\d{1,2})[:.](\d{2})", t):
        add(m.group(2), m.group(3), m.group(1) or "")
    for m in re.finditer(r"(সকাল|দুপুর|বিকেল|সন্ধ্যা|রাত)\s*(\d{1,2})(?:টা|টায়| baje)?", t):
        add(m.group(2), 0, m.group(1))
    for m in re.finditer(r"(?<!\d)(\d{1,2})\s*(?:টায়|টা(?!র)|baje|বাজে)(?!\d)", t):
        h = int(m.group(1))
        # period ছাড়া ১-৭টা হলে বিকেল/রাত ধরা (ভিডিও posting-এর স্বাভাবিক সময়), ৮-১২ সকাল/দুপুর যেমন আছে
        add(h + 12 if 1 <= h <= 7 else h)
    for word, num in _BN_NUM.items():
        if num and re.search(rf"(সকাল|দুপুর|বিকেল|সন্ধ্যা|রাত)?\s*{word}টা", t):
            m = re.search(rf"(সকাল|দুপুর|বিকেল|সন্ধ্যা|রাত)?\s*{word}টা", t)
            period = m.group(1) or ""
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
    m = re.search(r"(\d+)\s*(?:সেকেন্ড|second|sec)", t)
    if m: return max(15, min(60, int(m.group(1))))
    if "এক মিনিট" in t or "1 মিনিট" in t: return 60
    if "আধা মিনিট" in t: return 30
    return None
def _defaults():
    d = STORE["settings"].setdefault("assistant_defaults",
        {"emotion":"উৎসাহী","kind":"motion","video_type":"tutorial","size":"9:16","seconds":30})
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

    # --- publish: কখনো নিজে publish নয়, Final OK gate + confirm ---
    if wants_publish:
        if not confirmed:
            return _reply("বুঝেছি: ভিডিও publish করতে চাও। Publish-এর আগে তোমার Final OK লাগবে, আর YouTube/Facebook এখনো যুক্ত নয় — তাই এখন publish করা যাবে না। ঠিক বুঝেছি?",
                          action="publish_blocked", confirm={"command": raw})
        return _reply("Publish হয়নি: YouTube/Facebook যুক্ত নয়, Final OK ছাড়া publish হবে না। ভিডিও queue-তে তৈরি রাখা আছে।",
                      action="publish_blocked")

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
    if (emotion or kind or vtype or seconds) and _has(t, "ইমোশন", "emotion", "করো", "দাও", "বদল", "style", "স্টাইল") and not wants_video:
        with LOCK:
            if emotion: d["emotion"] = emotion
            if kind: d["kind"] = kind
            if vtype: d["video_type"] = vtype
            if seconds: d["seconds"] = seconds
            applied = ""
            if _has(t, "এই ভিডিও", "শেষ ভিডিও", "এটার") and STORE["projects"]:
                p = STORE["projects"][0]
                if emotion: p["emotion"] = emotion
                if kind: p["kind"] = kind
                if vtype: p["video_type"] = vtype
                p["updated"] = now_str(); applied = f" শেষ ভিডিওতেও বসিয়েছি ({p['topic'][:40]})।"
            save_store(STORE)
        return _reply(f"✅ সেট হয়েছে: emotion {d['emotion']}, ধরন {d['kind']}, type {d['video_type']}, {d['seconds']} সেকেন্ড।{applied}",
                      action="defaults_set", data={"defaults": dict(d)})

    # --- ভিডিও বানাও (বিষয়সহ / auto) ---
    if wants_video:
        topic = ""
        m = re.search(r"(?:বিষয়|topic)[:\s]+(.+)$", t)
        if m: topic = m.group(1).strip()
        if not topic:
            m = re.search(r"^(.+?)\s+নিয়ে\s+(?:একটা\s+)?(?:কার্টুন\s+|motion\s+)?ভিডিও", t)
            if m: topic = m.group(1).strip()
        if not topic:
            m = re.search(r"ভিডিও বানাও[:\s]+(.+)$", t)
            if m and not _has(m.group(1), "কার্টুন", "motion"): topic = m.group(1).strip()
        auto = _has(t, "auto", "ট্রেন্ডিং", "আজকের", "নিজে বেছে", "তুমি বেছে")
        if not topic and not auto:
            return _reply("ভিডিও বানাবো — বিষয়টা বলো, নাকি আজকের auto বিষয়ে বানাবো?",
                          action="video_clarify", clarify="বিষয় নাকি auto?")
        if auto and not topic:
            topic = "আজকের ফ্রি AI টুল আপডেট"
        # নির্দেশের শব্দ বিষয় থেকে পরিষ্কার
        topic = re.sub(r"\b(কার্টুন|motion|tutorial|news|story|list|documentary|advertising)\b", "", topic).strip(" -") or topic
        p = create_project(topic[:200], kind or d["kind"], vtype or d["video_type"], d["size"],
                           "auto", emotion or d["emotion"], seconds or d["seconds"], source="assistant")
        with LOCK:
            STORE["queue"].insert(0, {"id": uuid.uuid4().hex[:8], "kind": "video-package",
                "project_id": p["id"], "topic": p["topic"],
                "status": "তৈরি — তাহসানের OK-এর জন্য অপেক্ষা", "created": now_str()})
            save_store(STORE)
        return _reply(f"✅ ভিডিও তৈরি: “{p['topic']}” — {len(p['scenes'])} scene, emotion {p['emotion']}, "
                      f"AI: {p['ai_used']}। Queue-তে আছে, তোমার OK-এর জন্য অপেক্ষা।",
                      action="video_created", data={"project_id": p["id"], "topic": p["topic"],
                      "scenes": len(p["scenes"]), "ai_used": p["ai_used"]})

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
                      "“কার্টুন ভিডিও বানাও, emotion হাসিখুশি”, “schedule দেখাও”, “রাত ৯টার trigger মুছো”।",
                      action="help")
    # সত্যি ambiguous — ভুল কাজ না করে ছোট প্রশ্ন
    return _reply(f"ঠিক বুঝিনি: “{str(raw)[:60]}” — ভিডিও বানাবো, trigger সেট করবো, নাকি schedule দেখাবো?",
                  action="clarify", clarify="ভিডিও / trigger / schedule?")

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
                "triggers": len(STORE["triggers"]), "queue": len(STORE["queue"]), "assistant": True, "assistant_defaults": _defaults()})
        if path == "/api/bootstrap":
            order = STORE["settings"]["style_order"]
            styles = sorted(STYLES, key=lambda s: order.index(s["id"]) if s["id"] in order else 99)
            return self._send(200, {"app": APP_NAME, "styles": styles, "sizes": list(SIZES),
                "voices": VOICES, "musics": MUSICS, "emotions": EMOTIONS,
                "video_types": VIDEO_TYPES, "layouts": LAYOUTS, "icons": ICONS,
                "providers": provider_status(STORE["settings"]["provider_order"]),
                "voice_profiles": VOICE_PROFILES, "music_tracks": MUSIC_TRACKS,
                "clone_slots": clone_status(), "characters": CHARACTERS,
                "backgrounds": BACKGROUNDS, "mouth_states": MOUTH_STATES,
                "custom_styles": STORE.get("custom_styles", []),
                "favorites": STORE.get("favorites", []),
                "projects": STORE["projects"], "triggers": STORE["triggers"],
                "queue": STORE["queue"], "settings": STORE["settings"]})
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
        if path == "/api/projects":
            topic = str(b.get("topic", "")).strip()
            if not topic:
                return self._send(400, {"error": "বিষয় লিখুন"})
            p = create_project(topic, b.get("kind", "motion"), b.get("video_type", "tutorial"),
                               b.get("size", "9:16"), b.get("style", "neon-circuit"),
                               b.get("emotion", "উৎসাহী"), int(b.get("seconds", 30)))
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
                       "topic": p["topic"], "status": "render queue-তে আছে (Remotion)",
                       "created": now_str()}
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
        m = re.match(r"^/api/clone-samples/(\d)$", path)
        if m:
            idx = int(m.group(1))
            if idx >= len(CLONE_SLOTS) or not b.get("data_base64"):
                return self._send(400, {"error": "sample file লাগবে"})
            ext = "mp3" if "mp3" in str(b.get("filename", "")) else "wav"
            d = BASE / "data" / "voice-samples"; d.mkdir(parents=True, exist_ok=True)
            (d / f"slot-{idx}.{ext}").write_bytes(base64.b64decode(b["data_base64"]))
            return self._send(201, {"clone_slots": clone_status()})
        m = re.match(r"^/api/projects/([\w-]+)/audio$", path)
        if m:
            p = next((x for x in STORE["projects"] if x["id"] == m.group(1)), None)
            if not p:
                return self._send(404, {"error": "project নেই"})
            audio = build_project_audio(p)
            with LOCK:
                p["audio"] = {k: audio[k] for k in ("seconds", "sync_plan", "voice_route", "honest_note")}
                save_store(STORE)
            return self._send(200, audio)
        if path == "/api/store/backup":
            d = BASE / "data" / "backups"; d.mkdir(parents=True, exist_ok=True)
            f = d / f"store-{datetime.now(TZ).strftime('%Y%m%d-%H%M%S')}.json"
            with LOCK:
                f.write_text(json.dumps(STORE, ensure_ascii=False, indent=1), encoding="utf-8")
            return self._send(201, {"backup": str(f), "projects": len(STORE["projects"]),
                                    "triggers": len(STORE["triggers"]), "queue": len(STORE["queue"]), "assistant": True, "assistant_defaults": _defaults()})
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
                      "scenes", "stage", "colors", "voice", "music", "music_volume", "logo", "cartoon"):
                if k in b:
                    p[k] = b[k]
            p["updated"] = now_str(); save_store(STORE)
        return self._send(200, p)

    def do_DELETE(self):
        path = self.path.split("?")[0]
        m = re.match(r"^/api/(projects|triggers|queue)/([\w-]+)$", path)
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
    print(f"{APP_NAME} চলছে: http://127.0.0.1:{port}  (data: {DATA_FILE})")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
