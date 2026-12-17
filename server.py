#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Motion Studio (আলাদা অ্যাপ, Phase 1 local build) — Tahsan Ahmmed-এর নিজের অ্যাপ।
Master Agent থেকে সম্পূর্ণ আলাদা। সম্পূর্ণ ফ্রি route: Python stdlib only, কোনো paid dependency নেই।
AI: Gemini -> Groq -> OpenRouter -> Z.AI -> Cloudflare rotation (env key থাকলে তবেই চালু)।
সব limit শেষ / key না থাকলে template fallback দিয়ে draft + queue-তে retry — কাজ থামবে না।
কোনো আসল key এই code-এ নেই; সব env থেকে পড়ে।
"""
import json, os, re, threading, time, urllib.request, urllib.error, uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
DATA_FILE = Path(os.environ.get("MOTION_DATA", BASE / "data" / "store.json"))
TZ = ZoneInfo("Asia/Dhaka")
LOCK = threading.Lock()

APP_NAME = os.environ.get("APP_NAME", "মোশন কারিগর")  # placeholder নিজের নাম; তাহসান পরে final করবে

# ---------- প্রথম ১২টা style (03 document-এর ৭২টার মধ্যে প্রতি category থেকে অন্তত ১টা) ----------
STYLES = [
    {"id": "neon-circuit",   "name": "Neon Circuit",   "category": "Tech/AI",    "bg": "#06121f", "bg2": "#0b2a3f", "text": "#ffffff", "accent": "#2effa8", "anim": "pop"},
    {"id": "clean-saas",     "name": "Clean SaaS",     "category": "Tech/AI",    "bg": "#f4f8ff", "bg2": "#dbe9ff", "text": "#12233f", "accent": "#2470ff", "anim": "fade"},
    {"id": "big-sale-burst", "name": "Big Sale Burst", "category": "Promo",      "bg": "#c4001d", "bg2": "#ff5a00", "text": "#ffffff", "accent": "#ffd400", "anim": "pop"},
    {"id": "eid-festive",    "name": "Eid Festive",    "category": "Promo",      "bg": "#063d2a", "bg2": "#0a6b45", "text": "#fff8e6", "accent": "#f5c542", "anim": "slide"},
    {"id": "breaking-bar",   "name": "Breaking Bar",   "category": "News",       "bg": "#101418", "bg2": "#1d2733", "text": "#ffffff", "accent": "#ff2e2e", "anim": "slide"},
    {"id": "calm-update",    "name": "Calm Update",    "category": "News",       "bg": "#e8f2fb", "bg2": "#c3ddf5", "text": "#14324f", "accent": "#1f7ac2", "anim": "fade"},
    {"id": "chalkboard",     "name": "Chalkboard",     "category": "Education",  "bg": "#1e4634", "bg2": "#2a5c45", "text": "#ffffff", "accent": "#ffe98a", "anim": "type"},
    {"id": "kids-learning",  "name": "Kids Learning",  "category": "Education",  "bg": "#fff3d6", "bg2": "#ffd9ec", "text": "#3a2a6b", "accent": "#ff7a1a", "anim": "pop"},
    {"id": "storybook-soft", "name": "Storybook Soft", "category": "Cartoon",    "bg": "#fdf0dc", "bg2": "#f7d9b0", "text": "#4a2f1b", "accent": "#e0672a", "anim": "fade"},
    {"id": "village-day",    "name": "Village Day",    "category": "Cartoon",    "bg": "#bfe8ff", "bg2": "#8fd694", "text": "#173d1e", "accent": "#ff9f1c", "anim": "slide"},
    {"id": "cinematic-dark", "name": "Cinematic Dark", "category": "Documentary","bg": "#0a0a0c", "bg2": "#23232b", "text": "#f5f0e6", "accent": "#c9a45c", "anim": "fade"},
    {"id": "bold-caption",   "name": "Bold Caption",   "category": "Social",     "bg": "#111111", "bg2": "#2b2b2b", "text": "#ffffff", "accent": "#ffe600", "anim": "pop"},
]
STYLE_BY_ID = {s["id"]: s for s in STYLES}
SIZES = {"9:16": [1080, 1920], "16:9": [1920, 1080], "1:1": [1080, 1080], "4:5": [1080, 1350]}
VOICES = ["বাংলা বন্ধুসুলভ (Gemini/Google free)", "বাংলা সংবাদ ধাঁচ", "আমার clone voice (সীমিত)", "কার্টুন চরিত্র ১", "কার্টুন চরিত্র ২"]
MUSICS = ["Energetic Promo", "Startup Pop", "Calm Ambient", "Festive Beat", "কোনো music নয়"]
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
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

def call_provider(pid, prompt):
    """একটা provider ডাকো; সফল হলে text, ব্যর্থ/limit হলে exception (rotation পরেরটায় যাবে)।"""
    if pid == "gemini":
        key = os.environ["GEMINI_API_KEY"]
        model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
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
নিয়ম: সহজ বাংলা, বন্ধুসুলভ আসল মানুষের tone, প্রথম scene-এ শক্ত hook, শেষে CTA,
beginner-এর জন্য A-to-Z, যুক্তাক্ষর ঠিক, দাম/limit-এর দাবি প্রমাণ ছাড়া নিশ্চিত করে বলবে না।
শুধু JSON দাও, অন্য কিছু নয়:
{{"script":"পুরো voiceover লেখা","scenes":[{{"type":"hook|point|cta","kicker":"ছোট উপরের লেখা","title":"বড় লেখা","sub":"নিচের লেখা","seconds":3.5,"layout":"text-icon","icon":"bolt","emotion":"উৎসাহী","voice_line":"এই scene-এ যা বলা হবে"}}]}}
৫-৭টা scene দাও।"""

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
            "type": s.get("type") if s.get("type") in ("hook", "point", "cta") else "point",
            "kicker": str(s.get("kicker", ""))[:60],
            "title": str(s.get("title", ""))[:90] or "শিরোনাম",
            "sub": str(s.get("sub", ""))[:140],
            "seconds": max(1.5, min(12.0, float(s.get("seconds", 3.5)))),
            "layout": s.get("layout") if s.get("layout") in LAYOUTS else "text-icon",
            "icon": s.get("icon") if s.get("icon") in ICONS else "bolt",
            "emotion": str(s.get("emotion", "বন্ধুসুলভ"))[:30],
            "voice_line": str(s.get("voice_line", s.get("title", "")))[:300],
        })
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
    return {"projects": [], "triggers": [], "queue": [],
            "settings": {"provider_order": [p["id"] for p in PROVIDERS],
                         "style_order": [s["id"] for s in STYLES],
                         "section_order": ["new", "projects", "editor", "triggers", "queue", "ai"]}}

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
            attempts.append({"provider": st["id"], "result": f"ব্যর্থ/limit: {type(e).__name__}"})
    script, scenes = template_fallback(topic, kind, vtype, emotion, seconds)
    return script, scenes, "template-fallback", attempts, True

def create_project(topic, kind="motion", vtype="tutorial", size="9:16", style="neon-circuit",
                   emotion="উৎসাহী", seconds=30, source="manual"):
    script, scenes, used, attempts, fallback = generate(topic, kind, vtype, emotion, seconds)
    st = STYLE_BY_ID.get(style, STYLES[0])
    proj = {
        "id": uuid.uuid4().hex[:10], "topic": topic, "kind": kind, "video_type": vtype,
        "size": size if size in SIZES else "9:16", "style": st["id"], "emotion": emotion,
        "script": script, "scenes": scenes, "stage": "scene",
        "colors": {"bg": st["bg"], "bg2": st["bg2"], "text": st["text"], "accent": st["accent"]},
        "voice": VOICES[0], "music": MUSICS[0], "music_volume": 30,
        "logo": {"text": "", "image": "", "corner": "top-right", "size": 64},
        "ai_used": used, "ai_attempts": attempts, "source": source,
        "created": now_str(), "updated": now_str(),
    }
    with LOCK:
        STORE["projects"].insert(0, proj)
        if fallback:
            STORE["queue"].insert(0, {"id": uuid.uuid4().hex[:8], "kind": "ai-retry",
                "project_id": proj["id"], "topic": topic, "status": "অপেক্ষা — AI limit/key এলে আবার চেষ্টা হবে",
                "created": now_str()})
        save_store(STORE)
    return proj

def remotion_export(proj):
    """remotion-template-এর scene JSON আকারে export (Phase 0 proof-এর একই কাঠামো)।"""
    scenes, subs, t = [], [], 0.0
    for s in proj["scenes"]:
        scenes.append({"type": s["type"], "kicker": s.get("kicker", ""), "title": s["title"],
                       "sub": s.get("sub", ""), "seconds": s["seconds"], "icon": s.get("icon", "bolt"),
                       "highlight": []})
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
            "logo": proj["logo"], "sfx": False, "scenes": scenes, "subtitles": subs}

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
                      ".svg": "image/svg+xml"}.get(f.suffix, "application/octet-stream")
                return self._send(200, f.read_bytes(), ct + "; charset=utf-8")
            return self._send(404, {"error": "পাওয়া যায়নি"})
        if path == "/manifest.json":
            return self._send(200, {"name": APP_NAME, "short_name": APP_NAME, "start_url": "/",
                                    "display": "standalone", "background_color": "#0b1220",
                                    "theme_color": "#0b1220", "icons": []})
        if path == "/api/status":
            return self._send(200, {"app": APP_NAME, "time_dhaka": now_str(),
                "providers": provider_status(STORE["settings"]["provider_order"]),
                "styles": len(STYLES), "projects": len(STORE["projects"]),
                "triggers": len(STORE["triggers"]), "queue": len(STORE["queue"])})
        if path == "/api/bootstrap":
            order = STORE["settings"]["style_order"]
            styles = sorted(STYLES, key=lambda s: order.index(s["id"]) if s["id"] in order else 99)
            return self._send(200, {"app": APP_NAME, "styles": styles, "sizes": list(SIZES),
                "voices": VOICES, "musics": MUSICS, "emotions": EMOTIONS,
                "video_types": VIDEO_TYPES, "layouts": LAYOUTS, "icons": ICONS,
                "providers": provider_status(STORE["settings"]["provider_order"]),
                "projects": STORE["projects"], "triggers": STORE["triggers"],
                "queue": STORE["queue"], "settings": STORE["settings"]})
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
                return self._send(201, job)
            # ai-retry: আবার AI চেষ্টা; সফল হলে scene বদল, না হলে আগের draft-ই থাকবে
            script, scenes, used, attempts, fallback = generate(
                p["topic"], p["kind"], p["video_type"], p["emotion"], 30)
            if not fallback:
                with LOCK:
                    p["script"], p["scenes"], p["ai_used"] = script, scenes, used
                    p["ai_attempts"] = attempts; p["updated"] = now_str(); save_store(STORE)
            return self._send(200, {"ai_used": used, "fallback": fallback, "project": p})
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
                      "scenes", "stage", "colors", "voice", "music", "music_volume", "logo"):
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
