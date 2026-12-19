#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Motion design system (v14) — template + icon library + সৎ দাবির gate।

Tahsan-এর নির্দেশ: international মানের motion — অনেক template/colour,
বড় icon library, smooth animation; app নিজে scene/script অনুযায়ী বেছে
নেবে, পরপর একই design নয়, মিথ্যা দাবি (100% free/no watermark/no limit)
নয়, honest warning বাধ্যতামূলক।

এই module শুধু data+নিয়ম; আঁকার কাজ builtin_render.py-এর, scene সাজানোর
কাজ server.py-এর। কোনো বাইরের dependency নেই (Render free CPU-তে চলবে)।
"""
import hashlib, re

# ---------- ১০টা template ----------
# প্রতিটা: bg gradient (top->bottom), accent, highlight (badge/chip/progress),
# text/sub রঙ, badge ink, subtitle box+লেখা+karaoke রঙ, pattern, light কিনা।
# pattern: orbs/grid/diagonal/dots/waves/rings/stripes/confetti/minimal/news
TEMPLATES = [
 {"id": "dark-neon", "name": "Dark Neon", "name_bn": "গাঢ় নিয়ন",
  "bg_top": (7, 10, 32), "bg_bottom": (22, 12, 58), "accent": (34, 211, 238),
  "highlight": (250, 204, 21), "text": (255, 255, 255), "sub": (203, 225, 255),
  "badge_ink": (24, 18, 4), "chip_ink": (24, 18, 4),
  "subtitle_bg": (4, 6, 20, 205), "subtitle_text": (203, 213, 225),
  "karaoke": (255, 235, 130), "pattern": "orbs", "light": False},
 {"id": "clean-light", "name": "Clean Light", "name_bn": "পরিষ্কার হালকা",
  "bg_top": (240, 246, 255), "bg_bottom": (205, 226, 252), "accent": (37, 99, 235),
  "highlight": (37, 99, 235), "text": (15, 32, 64), "sub": (51, 72, 110),
  "badge_ink": (255, 255, 255), "chip_ink": (255, 255, 255),
  "subtitle_bg": (15, 32, 64, 225), "subtitle_text": (219, 234, 254),
  "karaoke": (253, 224, 71), "pattern": "dots", "light": True},
 {"id": "gradient-bold", "name": "Gradient Bold", "name_bn": "সাহসী গ্রেডিয়েন্ট",
  "bg_top": (76, 29, 149), "bg_bottom": (219, 39, 119), "accent": (251, 146, 60),
  "highlight": (255, 255, 255), "text": (255, 255, 255), "sub": (255, 255, 255),
  "badge_ink": (131, 24, 67), "chip_ink": (131, 24, 67),
  "subtitle_bg": (40, 6, 44, 200), "subtitle_text": (252, 231, 243),
  "karaoke": (253, 224, 71), "pattern": "diagonal", "light": False},
 {"id": "news-red", "name": "News Red", "name_bn": "খবরের লাল",
  "bg_top": (24, 8, 12), "bg_bottom": (88, 10, 18), "accent": (239, 68, 68),
  "highlight": (239, 68, 68), "text": (255, 255, 255), "sub": (254, 215, 215),
  "badge_ink": (255, 255, 255), "chip_ink": (255, 255, 255),
  "subtitle_bg": (10, 4, 6, 215), "subtitle_text": (254, 226, 226),
  "karaoke": (253, 224, 71), "pattern": "news", "light": False},
 {"id": "documentary-warm", "name": "Documentary Warm", "name_bn": "ডকুমেন্টারি উষ্ণ",
  "bg_top": (43, 30, 18), "bg_bottom": (96, 58, 28), "accent": (217, 164, 65),
  "highlight": (217, 164, 65), "text": (253, 243, 226), "sub": (235, 214, 178),
  "badge_ink": (48, 32, 10), "chip_ink": (48, 32, 10),
  "subtitle_bg": (26, 17, 9, 210), "subtitle_text": (245, 230, 200),
  "karaoke": (251, 191, 36), "pattern": "waves", "light": False},
 {"id": "cartoon-bright", "name": "Cartoon Bright", "name_bn": "কার্টুন উজ্জ্বল",
  "bg_top": (12, 102, 216), "bg_bottom": (124, 58, 237), "accent": (74, 222, 128),
  "highlight": (253, 224, 71), "text": (255, 255, 255), "sub": (255, 255, 255),
  "badge_ink": (66, 32, 6), "chip_ink": (66, 32, 6),
  "subtitle_bg": (12, 24, 70, 200), "subtitle_text": (224, 242, 254),
  "karaoke": (253, 224, 71), "pattern": "confetti", "light": False},
 {"id": "minimal-white", "name": "Minimal White", "name_bn": "সাদা মিনিমাল",
  "bg_top": (255, 255, 255), "bg_bottom": (241, 245, 249), "accent": (15, 23, 42),
  "highlight": (15, 23, 42), "text": (15, 23, 42), "sub": (71, 85, 105),
  "badge_ink": (255, 255, 255), "chip_ink": (255, 255, 255),
  "subtitle_bg": (15, 23, 42, 235), "subtitle_text": (226, 232, 240),
  "karaoke": (250, 204, 21), "pattern": "minimal", "light": True},
 {"id": "purple-tech", "name": "Purple Tech", "name_bn": "বেগুনি টেক",
  "bg_top": (26, 8, 52), "bg_bottom": (67, 20, 112), "accent": (192, 132, 252),
  "highlight": (244, 114, 182), "text": (255, 255, 255), "sub": (233, 213, 255),
  "badge_ink": (59, 7, 60), "chip_ink": (59, 7, 60),
  "subtitle_bg": (18, 6, 38, 205), "subtitle_text": (233, 213, 255),
  "karaoke": (250, 204, 21), "pattern": "grid", "light": False},
 {"id": "teal-fresh", "name": "Teal Fresh", "name_bn": "সবুজ-নীল তাজা",
  "bg_top": (4, 47, 46), "bg_bottom": (8, 94, 88), "accent": (45, 212, 191),
  "highlight": (251, 191, 36), "text": (255, 255, 255), "sub": (204, 251, 241),
  "badge_ink": (42, 28, 4), "chip_ink": (42, 28, 4),
  "subtitle_bg": (3, 30, 30, 205), "subtitle_text": (204, 251, 241),
  "karaoke": (253, 224, 71), "pattern": "rings", "light": False},
 {"id": "sunset-promo", "name": "Sunset Promo", "name_bn": "সূর্যাস্ত অফার",
  "bg_top": (69, 10, 10), "bg_bottom": (194, 65, 12), "accent": (251, 146, 60),
  "highlight": (253, 224, 71), "text": (255, 255, 255), "sub": (255, 237, 213),
  "badge_ink": (67, 20, 7), "chip_ink": (67, 20, 7),
  "subtitle_bg": (42, 8, 4, 205), "subtitle_text": (255, 237, 213),
  "karaoke": (255, 255, 255), "pattern": "stripes", "light": False},
]
TEMPLATE_BY_ID = {t["id"]: t for t in TEMPLATES}
TEMPLATE_IDS = [t["id"] for t in TEMPLATES]

def template_by_id(tid):
    return TEMPLATE_BY_ID.get(str(tid or ""))

def template_summaries():
    return [{"id": t["id"], "name": t["name"], "name_bn": t["name_bn"],
             "pattern": t["pattern"], "light": t["light"]} for t in TEMPLATES]

# scene type / video type অনুযায়ী পছন্দের template (আগেরটা = বেশি মানানসই)
_TYPE_PREF = {
 "hook":    ["gradient-bold", "dark-neon", "cartoon-bright", "sunset-promo", "purple-tech"],
 "step":    ["purple-tech", "clean-light", "teal-fresh", "dark-neon", "minimal-white"],
 "point":   ["teal-fresh", "dark-neon", "clean-light", "purple-tech", "gradient-bold"],
 "warning": ["news-red", "documentary-warm", "sunset-promo", "dark-neon"],
 "cta":     ["sunset-promo", "cartoon-bright", "gradient-bold", "teal-fresh", "dark-neon"],
}
_VTYPE_PREF = {
 "tutorial": ["purple-tech", "clean-light", "dark-neon", "teal-fresh"],
 "news": ["news-red", "dark-neon", "minimal-white", "clean-light"],
 "list": ["gradient-bold", "cartoon-bright", "dark-neon", "sunset-promo"],
 "documentary": ["documentary-warm", "dark-neon", "minimal-white", "teal-fresh"],
 "phone-review": ["teal-fresh", "dark-neon", "clean-light", "purple-tech"],
 "advertising": ["sunset-promo", "gradient-bold", "cartoon-bright", "news-red"],
 "story": ["cartoon-bright", "documentary-warm", "gradient-bold", "teal-fresh"],
}
_KEYWORD_PREF = [
 (("খবর", "ব্রেকিং", "news", "ঘোষণা", "সতর্ক", "warning"), "news-red"),
 (("গল্প", "কার্টুন", "story", "cartoon", "মজা"), "cartoon-bright"),
 (("ইতিহাস", "ডকুমেন্টারি", "documentary", "জীবনী"), "documentary-warm"),
 (("অফার", "ছাড়", "offer", "sale", "কিনুন", "দাম"), "sunset-promo"),
 (("ai", "টেক", "অ্যাপ", "gemini", "chatgpt", "claude", "সফটওয়্যার"), "purple-tech"),
 (("ফোন", "মোবাইল", "phone"), "teal-fresh"),
]

def _hash_int(text):
    return int(hashlib.md5(str(text).encode("utf-8")).hexdigest()[:8], 16)

def choose_templates(scenes, vtype="tutorial", kind="motion", topic=""):
    """প্রতি scene-এর template বাছো — type/বিষয় মিলিয়ে, পরপর একই নয়,
    সম্ভব হলে আগের আগেরটাও নয়। Scene-এ AI-এর দেওয়া বৈধ template থাকলে
    সেটাই সম্মান করা হয় (পরপর একই হলে বদলে দেওয়া হয়)।"""
    out, prev, prev2 = [], None, None
    for i, s in enumerate(scenes):
        given = s.get("template")
        if given in TEMPLATE_BY_ID and given != prev:
            chosen = given
        else:
            scores = {tid: 0 for tid in TEMPLATE_IDS}
            for rank, tid in enumerate(_TYPE_PREF.get(s.get("type"), _TYPE_PREF["point"])):
                scores[tid] += 18 - rank * 3
            for rank, tid in enumerate(_VTYPE_PREF.get(vtype, [])):
                scores[tid] += 6 - rank
            if kind == "cartoon":
                scores["cartoon-bright"] += 8
            text = (str(topic) + " " + str(s.get("title", "")) + " "
                    + str(s.get("voice_line", ""))).lower()
            for words, tid in _KEYWORD_PREF:
                if any(w in text for w in words):
                    scores[tid] += 4
            # একই video-র ভিতরে বৈচিত্র্য: topic+scene hash দিয়ে হালকা ঘূর্ণন,
            # যাতে প্রতিটা video-তে একই ক্রম না আসে (deterministic)
            scores[TEMPLATE_IDS[(_hash_int(topic) + i * 3) % len(TEMPLATE_IDS)]] += 3
            for used_tid in out:  # একই template বারবার নয়, বৈচিত্র্য
                scores[used_tid] -= 4
            if prev:
                scores[prev] -= 100
            if prev2:
                scores[prev2] -= 12
            chosen = max(TEMPLATE_IDS, key=lambda tid: scores[tid])
        out.append(chosen)
        prev2, prev = prev, chosen
    return out

# ---------- ৪৪টা vector icon (আঁকা builtin_render-এ) ----------
ICON_NAMES = ["bolt", "gift", "shield", "star", "phone", "money", "chart",
 "clock", "check", "warning", "play", "mic", "camera", "globe", "lock",
 "rocket", "heart", "bell", "search", "download", "upload", "settings",
 "user", "message", "video", "music", "book", "idea", "trophy", "target",
 "calendar", "map", "cloud", "wifi", "battery", "thumbs", "cart", "sun",
 "moon", "fire", "leaf", "car", "home", "key", "doc"]

# keyword -> icon; নির্দিষ্ট/জরুরি আগে (warning, টাকা...), সাধারণ পরে।
# বাংলা + English দুটোই, কারণ voice_line-এ দুটোই থাকে।
ICON_KEYWORDS = [
 ("warning", ["সতর্ক", "সাবধান", "warning", "ভুল", "ঝুঁকি", "বিপদ", "খেয়াল"]),
 ("shield", ["নিরাপদ", "security", "সুরক্ষা", "privacy", "গোপনীয়তা"]),
 ("money", ["টাকা", "money", "আয়", "income", "ডলার", "পয়সা", "খরচ", "বাজেট", "পেমেন্ট", "payment"]),
 ("gift", ["ফ্রি", "free", "উপহার", "অফার", "ছাড়", "offer", "discount", "বোনাস"]),
 ("rocket", ["শুরু করুন", "লঞ্চ", "launch", "উড়ান", "সাফল্য", "বাড়ান", "grow", "ভাইরাল", "viral"]),
 ("mic", ["ভয়েস", "voice", "কণ্ঠ", "মাইক", "mic", "অডিও", "audio", "শুনুন"]),
 ("camera", ["ক্যামেরা", "camera", "ছবি", "photo", "ইমেজ", "image", "thumbnail", "থাম্বনেইল"]),
 ("chart", ["চার্ট", "chart", "গ্রাফ", "graph", "পরিসংখ্যান", "analytics", "ভিউ", "views", "সংখ্যা", "হিসাব"]),
 ("video", ["ভিডিও", "video", "রিল", "reel", "shorts", "শর্টস", "youtube", "ইউটিউব"]),
 ("music", ["গান", "music", "সুর", "বাজনা", "মিউজিক"]),
 ("phone", ["ফোন", "মোবাইল", "phone", "স্ক্রিন", "screen", "অ্যান্ড্রয়েড", "android"]),
 ("download", ["ডাউনলোড", "download", "নামিয়ে", "সেভ করুন", "save"]),
 ("upload", ["আপলোড", "upload", "পোস্ট করুন", "post", "publish", "প্রকাশ"]),
 ("search", ["খুঁজুন", "search", "সার্চ", "খোঁজ", "find"]),
 ("settings", ["সেটিং", "settings", "সেটআপ", "setup", "অপশন", "option"]),
 ("lock", ["লক", "lock", "পাসওয়ার্ড", "password", "login", "লগইন", "অ্যাকাউন্ট", "account"]),
 ("key", ["চাবি", "key", "api", "টোকেন", "token"]),
 ("globe", ["বিশ্ব", "globe", "ইন্টারনেট", "internet", "ওয়েব", "web", "অনলাইন", "online", "দেশ"]),
 ("map", ["মানচিত্র", "map", "ম্যাপ", "জায়গা", "location", "ঠিকানা"]),
 ("cloud", ["ক্লাউড", "cloud", "drive", "ড্রাইভ", "স্টোরেজ", "storage"]),
 ("wifi", ["wifi", "ওয়াইফাই", "নেটওয়ার্ক", "network", "সংযোগ", "connect"]),
 ("battery", ["ব্যাটারি", "battery", "চার্জ", "charge", "শক্তি শেষ"]),
 ("clock", ["সময়", "clock", "ঘণ্টা", "মিনিট", "সেকেন্ড", "time", "দেরি", "অপেক্ষা"]),
 ("calendar", ["তারিখ", "calendar", "ক্যালেন্ডার", "প্রতিদিন", "daily", "সপ্তাহ", "মাস", "schedule", "শিডিউল"]),
 ("bell", ["subscribe", "follow", "বেল", "নোটিফিকেশন", "notification", "সাবস্ক্রাইব", "ফলো"]),
 ("thumbs", ["লাইক", "like", "ভালো লেগেছে", "কমেন্ট", "comment", "শেয়ার", "share"]),
 ("heart", ["ভালোবাসা", "পছন্দ", "heart", "প্রিয়", "মন"]),
 ("message", ["মেসেজ", "message", "চ্যাট", "chat", "কথা বলুন", "জিজ্ঞাসা", "প্রশ্ন"]),
 ("user", ["ব্যবহারকারী", "user", "মানুষ", "আপনি", "নিজে", "প্রোফাইল", "profile"]),
 ("book", ["গল্প", "কাহিনি", "বই", "book", "শিখুন", "শেখা", "learn", "কোর্স", "course", "পড়ুন", "tutorial", "টিউটোরিয়াল"]),
 ("idea", ["আইডিয়া", "idea", "বুদ্ধি", "ট্রিক", "trick", "কৌশল", "ভাবুন", "টিপস", "tips"]),
 ("trophy", ["সেরা", "best", "টপ", "top", "জয়", "win", "পুরস্কার", "রেটিং", "rating"]),
 ("target", ["লক্ষ্য", "target", "গোল", "goal", "উদ্দেশ্য", "মনোযোগ"]),
 ("star", ["তারকা", "star", "বিশেষ", "ঝলক", "প্রিমিয়াম", "premium"]),
 ("cart", ["কিনুন", "দাম", "বিক্রি", "price", "shop", "শপ", "বাজার"]),
 ("check", ["ধাপ", "step", "করুন", "click", "ক্লিক", "বাটন", "button", "শেষ", "হয়ে গেছে", "সম্পূর্ণ", "ঠিক আছে"]),
 ("play", ["চালাও", "play", "দেখুন", "শুরু", "start", "চালু"]),
 ("fire", ["আগুন", "fire", "হট", "hot", "ট্রেন্ডিং", "trending", "জনপ্রিয়"]),
 ("sun", ["সকাল", "sun", "রোদ", "দিনের", "আলো"]),
 ("moon", ["রাত", "moon", "ঘুম", "চাঁদ"]),
 ("leaf", ["প্রকৃতি", "leaf", "সবুজ", "গাছ", "পরিবেশ"]),
 ("car", ["গাড়ি", "car", "ভ্রমণ", "travel", "যাত্রা"]),
 ("home", ["বাড়ি", "home", "ঘর", "হোম"]),
 ("doc", ["ডকুমেন্ট", "document", "ফাইল", "file", "script", "স্ক্রিপ্ট", "লেখা", "নোট"]),
 ("bolt", ["ai", "দ্রুত", "শক্তি", "নতুন", "আপডেট", "update", "gemini", "chatgpt", "claude", "টুল", "tool", "অ্যাপ", "app"]),
]

def detect_icon(text, fallback="bolt"):
    """voice_line/title থেকে সবচেয়ে মানানসই icon (keyword মিল)।"""
    t = str(text or "").lower()
    for icon, words in ICON_KEYWORDS:
        if any(w in t for w in words):
            return icon
    return fallback if fallback in ICON_NAMES else "bolt"

def detect_icons(text):
    """লেখায় যত বিষয়, তত icon (visual cue-এর জন্য), ক্রম অনুযায়ী।"""
    t = str(text or "").lower()
    out = []
    for icon, words in ICON_KEYWORDS:
        hit = next((w for w in words if w in t), None)
        if hit:
            out.append((icon, hit))
    return out

def next_icon(icon, avoid=None):
    """পরপর একই icon এড়াতে পরেরটা (ঘূর্ণন)।"""
    i = ICON_NAMES.index(icon) if icon in ICON_NAMES else 0
    for k in range(1, len(ICON_NAMES) + 1):
        cand = ICON_NAMES[(i + k) % len(ICON_NAMES)]
        if cand != avoid:
            return cand
    return "bolt"

# ---------- মিথ্যা দাবির gate ----------
# AI draft-এ বারবার এসেছে: "১০০% ফ্রি, ওয়াটারমার্ক নাই, সীমা নেই" — প্রমাণ ছাড়া
# এসব চলবে না। Code নিজে বদলে সৎ লেখা বসায় (শুধু prompt-এ বললেই হয় না)।
_FALSE_CLAIMS = [
 (re.compile(r"১০০\s*%?\s*(ফ্রি|free)|100\s*%\s*free|শতভাগ\s*ফ্রি", re.I),
  "ফ্রি প্ল্যানে (limit আছে)"),
 (re.compile(r"ওয়াটারমার্ক\s*(ছাড়া|নেই|নাই|থাকবে না)|watermark\s*(ছাড়া|নেই|free)|no\s*watermark|without\s*watermark", re.I),
  "ওয়াটারমার্কের শর্ত যাচাই করে"),
 (re.compile(r"unlimited|আনলিমিটেড|সীমা\s*(নেই|নাই)|কোনো\s*limit\s*(নেই|নাই)|limit\s*(নেই|নাই|ছাড়া)", re.I),
  "limit মেনে"),
 (re.compile(r"একটাও\s*পয়সা\s*না\s*দিয়ে|শূন্য\s*টাকায়\s*সব|একদম\s*বিনামূল্যে\s*সব", re.I),
  "ফ্রি প্ল্যানে"),
 (re.compile(r"সারাজীবন\s*ফ্রি|lifetime\s*free|চিরকাল\s*ফ্রি", re.I),
  "ফ্রি প্ল্যান যতদিন থাকে"),
]
HONEST_LIMIT_LINE = "মনে রাখুন, ফ্রি প্ল্যানে limit আছে — limit শেষ হলে অপেক্ষা বা পরের উপায় লাগবে।"

def sanitize_claims(text):
    """মিথ্যা/অপ্রমাণিত দাবি বদলে সৎ লেখা। Return (clean_text, [কী বদলাল])।"""
    out, hits = str(text or ""), []
    for pat, repl in _FALSE_CLAIMS:
        if pat.search(out):
            hits.append(pat.pattern[:24])
            out = pat.sub(repl, out)
    out = re.sub(r"(limit মেনে)(\s+\1)+", r"\1", out)
    return out, hits

def has_honest_limit(text):
    t = str(text or "").lower()
    return ("limit" in t or "সীমা" in t) and any(
        w in t for w in ("আছে", "মেনে", "শেষ হলে", "অপেক্ষা"))

# AI prompt-এ যাবে এমন design নিয়ম (server AI_PROMPT-এ বসায়)
DESIGN_PROMPT_RULES = (
 "Design (scene plan): প্রতি scene-এ icon+template+layout মিলিয়ে দাও। "
 f"icon এই তালিকা থেকে, voice_line-এ যে বিষয় বলা হচ্ছে তার সাথে মিলিয়ে: {', '.join(ICON_NAMES)}। "
 f"template এই তালিকা থেকে, scene type অনুযায়ী (warning=news-red, cta=sunset-promo/cartoon-bright, "
 f"documentary=documentary-warm, news=news-red, tutorial=purple-tech/clean-light): {', '.join(TEMPLATE_IDS)}। "
 "পরপর একই icon/template/layout নয়। "
 "মিথ্যা দাবি সম্পূর্ণ নিষেধ: '১০০% ফ্রি', 'ওয়াটারমার্ক নাই/ছাড়া', 'unlimited/সীমা নেই', "
 "'শূন্য টাকায় সব', 'সারাজীবন ফ্রি' — প্রমাণ ছাড়া এসব লেখা যাবে না। "
 "Warning scene বাধ্যতামূলক: আসল ফ্রি limit সৎভাবে বলতে হবে "
 "('ফ্রি প্ল্যানে limit আছে, limit শেষ হলে অপেক্ষা/পরের উপায়')। "
 "যে বাটন/ধাপ নিশ্চিত জানো না, বানিয়ে লিখবে না — সাধারণভাবে বলো। "
 "Kicker-এ page/scene/ধাপের সংখ্যা লেখা নিষেধ (যেমন 'ধাপ ১', '1/6') — "
 "শুধু ছোট অর্থবহ লেখা দাও।"
)
