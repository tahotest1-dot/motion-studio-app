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
import colorsys, hashlib, re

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
  "bg_top": (76, 29, 149), "bg_bottom": (219, 39, 119), "accent": (253, 224, 71),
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
  "bg_top": (69, 10, 10), "bg_bottom": (194, 65, 12), "accent": (255, 213, 79),
  "highlight": (253, 224, 71), "text": (255, 255, 255), "sub": (255, 237, 213),
  "badge_ink": (67, 20, 7), "chip_ink": (67, 20, 7),
  "subtitle_bg": (42, 8, 4, 205), "subtitle_text": (255, 237, 213),
  "karaoke": (255, 255, 255), "pattern": "stripes", "light": False},
]
TEMPLATE_BY_ID = {t["id"]: t for t in TEMPLATES}
TEMPLATE_IDS = [t["id"] for t in TEMPLATES]

def template_by_id(tid):
    return TEMPLATE_BY_ID.get(str(tid or "")) or _DYNAMIC_TEMPLATES.get(str(tid or ""))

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
        if (given in TEMPLATE_BY_ID or given in _DYNAMIC_TEMPLATES) and given != prev:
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

# ---------- ৪৫টা vector icon (আঁকা builtin_render-এ) ----------
ICON_NAMES = ["bolt", "gift", "shield", "star", "phone", "money", "chart",
 "clock", "check", "warning", "play", "mic", "camera", "globe", "lock",
 "rocket", "heart", "bell", "search", "download", "upload", "settings",
 "user", "message", "video", "music", "book", "idea", "trophy", "target",
 "calendar", "map", "cloud", "wifi", "battery", "thumbs", "cart", "sun",
 "moon", "fire", "leaf", "car", "home", "key", "doc"]

# keyword -> icon; নির্দিষ্ট/জরুরি আগে (warning, টাকা...), সাধারণ পরে।
# বাংলা + English দুটোই, কারণ voice_line-এ দুটোই থাকে।
# v17: English keyword শব্দ-সীমানা মেনে মেলে (_kw_hit) — "topic"-এ "top",
# "stop"-এ "top", "window"-তে "win" আর ভুল icon দেবে না। বাংলা substring
# (প্রত্যয় লেগে থাকে বলে), তাই generic ফাঁদ ("মন"->মনে রাখুন, "করুন",
# "আপনি", "দেখুন", "নতুন") সরানো হয়েছে।
ICON_KEYWORDS = [
 ("warning", ["সতর্ক", "সাবধান", "warning", "ঝুঁকি", "বিপদ", "সাধারণ ভুল", "ভুল এড়া", "ভুল করলে", "খেয়াল", "alert", "caution", "প্রতারণা", "scam", "ফাঁদ", "সমস্যা", "error"]),
 ("shield", ["নিরাপদ", "security", "সুরক্ষা", "privacy", "গোপনীয়তা", "secure", "protection", "হ্যাক", "ভাইরাস", "virus", "antivirus"]),
 ("money", ["টাকা", "money", "আয় করুন", "আয় হবে", "আয়ের", "income", "ডলার", "dollar", "পয়সা", "খরচ", "বাজেট", "budget", "পেমেন্ট", "payment", "বেতন", "salary", "লাভ", "profit", "earning", "earn", "রোজগার", "উপার্জন", "ক্যাশ", "cash", "বিকাশ"]),
 ("gift", ["ফ্রি", "free", "উপহার", "অফার", "মূল্যছাড়", "ছাড় পাবেন", "offer", "discount", "বোনাস", "bonus", "বিনামূল্যে", "gift", "কুপন", "coupon", "promo"]),
 ("rocket", ["শুরু করুন", "লঞ্চ", "launch", "উড়ান", "সাফল্য", "বাড়ান", "grow", "growth", "ভাইরাল", "viral", "boost", "বুস্ট", "উন্নতি", "progress"]),
 ("mic", ["ভয়েস", "voice", "কণ্ঠ", "মাইক", "mic", "microphone", "অডিও", "audio", "শুনুন", "রেকর্ড", "record", "ক্লোন", "clone", "tts", "উচ্চারণ"]),
 ("camera", ["ক্যামেরা", "camera", "ছবি", "photo", "ইমেজ", "image", "thumbnail", "থাম্বনেইল", "পিকচার", "picture", "সেলফি", "selfie"]),
 ("chart", ["চার্ট", "chart", "গ্রাফ", "graph", "পরিসংখ্যান", "analytics", "ভিউ", "views", "সংখ্যা", "হিসাব", "ডেটা", "data", "রিপোর্ট", "report", "শতাংশ", "percent", "statistics", "result"]),
 ("video", ["ভিডিও", "video", "রিল", "reel", "shorts", "শর্টস", "youtube", "ইউটিউব", "facebook", "ফেসবুক", "tiktok", "টিকটক", "এডিট", "edit", "editing", "অ্যানিমেশন", "animation", "মোশন", "motion", "ক্লিপ", "clip"]),
 ("music", ["গানের", "গানটা", "গান বাজা", "music", "সুর", "বাজনা", "মিউজিক", "song", "beat"]),
 ("phone", ["ফোন", "মোবাইল", "phone", "স্ক্রিন", "screen", "অ্যান্ড্রয়েড", "android", "iphone", "আইফোন", "স্মার্টফোন", "smartphone", "ডিভাইস", "device", "tablet"]),
 ("download", ["ডাউনলোড", "download", "নামিয়ে", "নামান", "সেভ করুন", "save", "ইনস্টল", "install", "apk"]),
 ("upload", ["আপলোড", "upload", "পোস্ট করুন", "post", "publish", "প্রকাশ"]),
 ("search", ["খুঁজুন", "search", "সার্চ", "খোঁজ", "find", "খুঁজে", "google search", "browse"]),
 ("settings", ["সেটিং", "settings", "সেটআপ", "setup", "অপশন", "option", "configure", "adjust"]),
 ("lock", ["লক", "lock", "পাসওয়ার্ড", "password", "login", "লগইন", "অ্যাকাউন্ট", "account", "sign in", "সাইন ইন", "otp", "ভেরিফাই", "verify", "verification"]),
 ("key", ["চাবি", "api key", "key", "api", "টোকেন", "token", "secret", "সিক্রেট", "credential"]),
 ("globe", ["বিশ্ব", "globe", "ইন্টারনেট", "internet", "ওয়েবসাইট", "website", "ওয়েব", "web", "অনলাইন", "online", "দেশের", "সারা দেশ", "global", "আন্তর্জাতিক"]),
 ("map", ["মানচিত্র", "map", "ম্যাপ", "location", "ঠিকানা", "লোকেশন", "এলাকা", "দিকনির্দেশ", "direction", "gps"]),
 ("cloud", ["ক্লাউড", "cloud", "google drive", "গুগল ড্রাইভ", "drive", "ড্রাইভ", "স্টোরেজ", "storage", "backup", "ব্যাকআপ", "সার্ভার", "server", "hosting", "হোস্টিং"]),
 ("wifi", ["wifi", "ওয়াইফাই", "নেটওয়ার্ক", "network", "সংযোগ", "connect", "connection"]),
 ("battery", ["ব্যাটারি", "battery", "চার্জার", "charger", "চার্জ", "charge", "charging"]),
 ("clock", ["সময়", "clock", "ঘণ্টা", "মিনিট", "সেকেন্ড", "time", "দেরি", "অপেক্ষা", "wait", "টাইমার", "timer", "deadline", "সময়সীমা"]),
 ("calendar", ["তারিখ", "calendar", "ক্যালেন্ডার", "প্রতিদিন", "daily", "সপ্তাহ", "প্রতি মাস", "মাসিক", "schedule", "শিডিউল", "রুটিন", "routine", "আগামীকাল", "সাপ্তাহিক", "monthly"]),
 ("bell", ["subscribe", "follow", "বেল", "নোটিফিকেশন", "notification", "সাবস্ক্রাইব", "ফলো", "reminder", "রিমাইন্ডার"]),
 ("thumbs", ["লাইক", "like", "কমেন্ট", "comment", "শেয়ার", "share", "ভালো লেগেছে", "react"]),
 ("heart", ["ভালোবাসা", "পছন্দ", "heart", "প্রিয়", "ভালোবাসি", "love", "মনের", "আবেগ"]),
 ("message", ["মেসেজ", "message", "চ্যাট", "chat", "কথা বলুন", "জিজ্ঞাসা", "প্রশ্ন", "question", "উত্তর", "answer", "কথোপকথন", "whatsapp", "মেসেঞ্জার", "messenger", "ইমেইল", "email", "gmail", "জিমেইল"]),
 ("book", ["গল্প", "কাহিনি", "বই", "book", "শিখুন", "শেখা", "learn", "কোর্স", "course", "পড়ুন", "tutorial", "টিউটোরিয়াল", "পাঠ্য", "lesson", "শিক্ষা", "education", "জ্ঞান", "study", "পড়াশোনা", "স্কুল", "school", "ক্লাস", "class", "পরীক্ষা", "exam"]),
 ("idea", ["আইডিয়া", "idea", "বুদ্ধি", "ট্রিক", "trick", "কৌশল", "ভাবুন", "টিপস", "tips", "tip", "উপায়", "method", "পদ্ধতি", "সমাধান", "solution"]),
 ("trophy", ["সেরা", "best", "top", "জয়", "win", "winner", "পুরস্কার", "রেটিং", "rating", "চ্যাম্পিয়ন", "champion", "award", "অ্যাওয়ার্ড"]),
 ("target", ["লক্ষ্য", "target", "goal", "উদ্দেশ্য", "মনোযোগ", "focus", "ফোকাস", "পরিকল্পনা", "plan", "planning"]),
 ("star", ["তারকা", "star", "ঝলক", "প্রিমিয়াম", "premium", "অসাধারণ", "দারুণ", "চমৎকার", "amazing", "awesome"]),
 ("user", ["ব্যবহারকারী", "user", "প্রোফাইল", "profile", "creator", "ক্রিয়েটর", "দর্শক", "audience", "subscriber", "সাবস্ক্রাইবার", "ছাত্র", "student", "শিক্ষক", "teacher"]),
 ("cart", ["কিনুন", "দাম", "বিক্রি", "price", "shop", "শপ", "বাজার", "কেনাকাটা", "shopping", "অর্ডার", "order", "পণ্য", "product", "দোকান", "store", "কাস্টমার", "customer", "ক্রেতা"]),
 ("check", ["ধাপ", "step", "ক্লিক", "click", "বাটন", "button", "সম্পূর্ণ", "হয়ে গেছে", "ঠিক আছে", "সমাপ্ত", "done", "complete", "সফলভাবে", "টিক চিহ্ন", "check", "নির্বাচন করুন", "select", "চাপুন", "press", "tap", "ট্যাপ"]),
 ("play", ["play", "প্লে", "চালু", "চালাও", "start", "শুরু করা যাক"]),
 ("fire", ["আগুন", "fire", "হট", "hot", "ট্রেন্ডিং", "trending", "জনপ্রিয়", "popular", "trend", "ট্রেন্ড"]),
 ("sun", ["সকাল", "sun", "রোদ", "দিনের আলো", "সূর্য", "sunrise", "দুপুর"]),
 ("moon", ["রাত", "moon", "ঘুম", "চাঁদ", "রাতের", "night", "অন্ধকার"]),
 ("leaf", ["প্রকৃতি", "leaf", "সবুজ", "গাছ", "পরিবেশ", "nature", "বাগান", "garden", "ফুল", "flower"]),
 ("car", ["গাড়ি", "car", "ভ্রমণ", "travel", "যাত্রা", "বাসে", "bus", "ট্রেন", "train", "বিমান", "flight", "সাইকেল", "bike", "রাস্তা", "road"]),
 ("home", ["বাড়ি", "home", "ঘর", "হোম", "গ্রামাঞ্চল", "village", "বাসা", "পরিবার", "family", "রুম", "room"]),
 ("doc", ["ডকুমেন্ট", "document", "ফাইল", "file", "script", "স্ক্রিপ্ট", "লেখা", "নোট", "note", "প্রম্পট", "prompt", "টেক্সট", "text", "আর্টিকেল", "article", "pdf", "কপি", "copy", "পেস্ট", "paste"]),
 ("bolt", ["ai", "দ্রুত", "শক্তি", "আপডেট", "update", "gemini", "chatgpt", "claude", "টুল", "tool", "অ্যাপ", "app", "সফটওয়্যার", "software", "প্রযুক্তি", "technology", "tech", "টেক", "মডেল", "model", "জেনারেট", "generate", "generation", "চ্যাটবট", "chatbot", "automation", "অটোমেশন"]),
]

_KW_PATTERNS = {}

def _kw_hit(text_lower, word):
    """Keyword মিল: English শব্দ-সীমানা মেনে (topic/stop/window-তে top/win
    নয়; বহুবচন/ক্রিয়া রূপ videos/posted চলবে), বাংলা substring (প্রত্যয়সহ)।"""
    if not word.isascii():
        return word in text_lower
    pat = _KW_PATTERNS.get(word)
    if pat is None:
        suffix = r"(?:s|es)?" if len(word) <= 3 else r"(?:s|es|d|ed|ing)?"
        pat = re.compile(r"(?<![a-z0-9])" + re.escape(word) + suffix + r"(?![a-z0-9])")
        _KW_PATTERNS[word] = pat
    return bool(pat.search(text_lower))

def icon_evidence(title="", voice_line="", sub=""):
    """Scene লেখায় কোন icon-এর কতটা প্রমাণ: {icon: {"score": float,
    "hits": [{"keyword":..,"field":..}]}}। Title-এর মিলের ওজন বেশি,
    নির্দিষ্ট (তালিকায় আগে) icon-এর হালকা অগ্রাধিকার।"""
    fields = (("title", str(title or "").lower(), 1.5),
              ("voice_line", str(voice_line or "").lower(), 1.0),
              ("sub", str(sub or "").lower(), 0.6))
    out = {}
    for rank, (icon, words) in enumerate(ICON_KEYWORDS):
        hits, score = [], 0.0
        for field, text, weight in fields:
            if not text:
                continue
            for w in words:
                if _kw_hit(text, w):
                    hits.append({"keyword": w, "field": field})
                    score += weight * (8.0 + min(len(w), 10))
        if hits:
            score += (len(ICON_KEYWORDS) - rank) * 0.15
            out[icon] = {"score": round(score, 2), "hits": hits}
    return out

def detect_icon(text, fallback="bolt"):
    """voice_line/title থেকে সবচেয়ে মানানসই icon (keyword মিল)।"""
    t = str(text or "").lower()
    for icon, words in ICON_KEYWORDS:
        if any(_kw_hit(t, w) for w in words):
            return icon
    return fallback if fallback in ICON_NAMES else "bolt"

def detect_icons(text):
    """লেখায় যত বিষয়, তত icon (visual cue-এর জন্য), ক্রম অনুযায়ী।"""
    t = str(text or "").lower()
    out = []
    for icon, words in ICON_KEYWORDS:
        hit = next((w for w in words if _kw_hit(t, w)), None)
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

# ---------- v17: topic-to-icon mismatch rejection gate ----------
# AI/server যে icon-ই বাছুক, render-এর আগে code যাচাই করে: scene-এর
# title/voice_line-এ সেই বিষয়ের keyword প্রমাণ আছে কিনা। প্রমাণ না থাকলে
# বা অন্য বিষয়ের প্রমাণ অনেক শক্তিশালী হলে ভুল icon render হবে না —
# সঠিকটা বসবে, প্রমাণই না থাকলে নিরপেক্ষ icon যাবে। সিদ্ধান্তের record
# ফেরত আসে (scene["icon_gate"]) যাতে পরে দেখা/যাচাই করা যায়।
NEUTRAL_ICONS = ("bolt", "check", "idea", "star", "play", "rocket", "target")
_NEUTRAL_BY_TYPE = {"hook": "bolt", "step": "check", "point": "idea",
                    "warning": "warning", "cta": "rocket"}
# layout যে icon-এর সঙ্গে অর্থ বহন করে; gate icon বদলালে layout-ও মেলাতে হয়
_LAYOUT_ICONS = {"chart": ("chart", "money", "target"), "phone": ("phone",)}

def icon_gate(scene, prev_icon=None, avoid_consecutive=True):
    """এক scene-এর icon যাচাই। scene বদলায় না; record ফেরত দেয়:
    {chosen, icon, verdict, reason, detected, evidence:[{icon,keyword,field}]}
    verdict: keep | replaced_mismatch | replaced_no_evidence |
             replaced_invalid | replaced_consecutive | warning_override"""
    scene = scene or {}
    chosen = str(scene.get("icon") or "")
    stype = str(scene.get("type") or "point")
    evidence = icon_evidence(scene.get("title", ""),
                             scene.get("voice_line") or scene.get("subtitle", ""),
                             scene.get("sub", ""))
    ranked = sorted(evidence.items(), key=lambda kv: -kv[1]["score"])
    best = ranked[0][0] if ranked else None
    best_score = ranked[0][1]["score"] if ranked else 0.0
    chosen_score = evidence.get(chosen, {}).get("score", 0.0)
    neutral = _NEUTRAL_BY_TYPE.get(stype, "idea")

    if stype == "warning":
        icon, verdict = "warning", ("keep" if chosen == "warning"
                                    else "warning_override")
        reason = "warning scene-এ warning icon বাধ্যতামূলক"
    elif chosen not in ICON_NAMES:
        icon = best or neutral
        verdict = "replaced_invalid"
        reason = f"অজানা/খালি icon {chosen!r} — প্রমাণ অনুযায়ী {icon}"
    elif best and chosen == best:
        icon, verdict, reason = chosen, "keep", "বাছাই করা icon-ই সবচেয়ে শক্তিশালী প্রমাণ"
    elif best and chosen_score >= (0.65 if chosen in NEUTRAL_ICONS else 0.35) * best_score:
        # নির্দিষ্ট icon-এর নিজের প্রমাণ থাকলে সেটা বিষয়ের মধ্যেই আছে
        # (ফোনে ভিডিও: phone-ও ঠিক); নিরপেক্ষ icon-এর বেলায় বার উঁচু,
        # নইলে "দ্রুত" শুনেই টাকার scene-এ bolt থেকে যেত।
        icon, verdict = chosen, "keep"
        reason = f"scene-এ {chosen}-এরও যথেষ্ট প্রমাণ আছে (সেরা {best})"
    elif best:
        icon, verdict = best, "replaced_mismatch"
        reason = (f"লেখার বিষয় {best} (score {best_score}), বাছাই করা "
                  f"{chosen}-এর প্রমাণ {chosen_score} — ভুল icon বাদ")
    elif chosen in NEUTRAL_ICONS:
        icon, verdict, reason = chosen, "keep", "কোনো নির্দিষ্ট বিষয়ের প্রমাণ নেই, নিরপেক্ষ icon ঠিক আছে"
    else:
        icon, verdict = neutral, "replaced_no_evidence"
        reason = f"{chosen}-এর কোনো keyword প্রমাণ লেখায় নেই — নিরপেক্ষ {neutral}"

    if avoid_consecutive and prev_icon and icon == prev_icon:
        # পরপর একই icon নয় — কিন্তু next_icon-এর মতো যেকোনো icon নয়:
        # প্রমাণ আছে এমন পরের সেরা, না হলে নিরপেক্ষ ঘূর্ণন।
        cand = next((ic for ic, ev in ranked
                     if ic != prev_icon and ev["score"] >= 0.4 * best_score), None)
        if cand is None:
            cand = next((ic for ic in (neutral,) + NEUTRAL_ICONS
                         if ic != prev_icon), "idea")
        reason += f"; পরপর একই ({prev_icon}) এড়াতে {cand}"
        icon, verdict = cand, "replaced_consecutive"

    flat = [{"icon": ic, **hit} for ic, ev in ranked[:4] for hit in ev["hits"][:3]]
    return {"chosen": chosen or None, "icon": icon, "verdict": verdict,
            "reason": reason, "detected": best, "evidence": flat}

def apply_icon_gate(scenes, topic="", avoid_consecutive=True):
    """সব scene-এ gate চালাও (render/server sync-এর আগের শেষ দেয়াল)।
    Scene-এর icon বদলে সঠিকটা বসে, scene["icon_gate"]-এ record থাকে,
    chart/phone layout icon-এর সঙ্গে না মিললে text-icon হয়।
    topic প্রমাণ হিসেবে ধরা হয় না — নইলে প্রতি scene-এ একই icon জায়েজ হতো।
    ফেরত: records list (scene ক্রমে)।"""
    records, prev = [], None
    for i, scene in enumerate(scenes or []):
        rec = icon_gate(scene, prev_icon=prev,
                        avoid_consecutive=avoid_consecutive)
        rec["scene_index"] = i
        layout = str(scene.get("layout") or "")
        if layout in _LAYOUT_ICONS and rec["icon"] not in _LAYOUT_ICONS[layout]:
            rec["layout_fixed"] = f"{layout} -> text-icon (icon {rec['icon']})"
            scene["layout"] = "text-icon"
        scene["icon"] = rec["icon"]
        scene["icon_gate"] = rec
        records.append(rec)
        prev = rec["icon"]
    return records

# ---------- v17: রং + contrast (quality.py-র একই WCAG নিয়ম) ----------
# quality.py এই module import করে, তাই উল্টো import নয় — নিয়ম এখানে
# হুবহু একই সংখ্যায় রাখা: title/chip 3:1, sub/subtitle/karaoke 4.5:1।
# বাড়তি: badge icon ink 3:1, accent (শেষ শব্দ/pattern) 3:1।
CONTRAST_MIN = {"title": 3.0, "sub": 4.5, "subtitle": 4.5,
                "karaoke": 4.5, "chip": 3.0, "badge": 3.0, "accent": 3.0}
_NAMED_COLORS = {"black": (0, 0, 0), "white": (255, 255, 255),
                 "red": (220, 38, 38), "green": (22, 163, 74),
                 "blue": (37, 99, 235), "yellow": (250, 204, 21),
                 "orange": (249, 115, 22), "purple": (147, 51, 234),
                 "pink": (236, 72, 153), "gray": (107, 114, 128),
                 "grey": (107, 114, 128)}

def parse_color(value, default=None):
    """Style-এর রং -> (r,g,b)। Custom style save-এ যাচাই হয় না, তাই
    '#rgb'/'#rrggbb'/'#rrggbbaa', tuple/list, পরিচিত নাম — বাকি সব
    default (ভুল রঙে render ভাঙবে না, নীরবে কালোও হবে না)।"""
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try:
            return tuple(max(0, min(255, int(round(float(c))))) for c in value[:3])
        except (TypeError, ValueError):
            return default
    if isinstance(value, str):
        v = value.strip().lower()
        if v in _NAMED_COLORS:
            return _NAMED_COLORS[v]
        m = re.fullmatch(r"#?([0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})", v)
        if m:
            h = m.group(1)
            if len(h) == 3:
                h = "".join(c * 2 for c in h)
            return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    return default

def color_hex(rgb):
    return "#%02x%02x%02x" % tuple(int(c) for c in rgb[:3])

def _luminance(rgb):
    def f(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (f(c) for c in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b

def contrast_ratio(fg, bg):
    a, b = sorted((_luminance(fg), _luminance(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)

def _blend(c1, c2, p):
    return tuple(int(round(c1[i] + (c2[i] - c1[i]) * p)) for i in range(3))

def _composite(fg_rgba, bg_rgb):
    a = (fg_rgba[3] / 255.0) if len(fg_rgba) > 3 else 1.0
    return tuple(round(fg_rgba[i] * a + bg_rgb[i] * (1 - a)) for i in range(3))

def ensure_contrast(fg, backgrounds, min_ratio):
    """fg-কে সব background-এর বিপরীতে min_ratio-তে আনো, সবচেয়ে কম
    বদলে (কালো/সাদার দিকে ধাপে ধাপে)। ফেরত (রং, বদলেছে কিনা)।
    Gradient-এর দুই প্রান্ত খুব আলাদা হলে কোনো fg-ই পারবে না — তখন
    সেরা চেষ্টাটা ফেরত আসে, caller background ঠিক করে আবার ডাকে।"""
    bgs = list(backgrounds)
    if all(contrast_ratio(fg, bg) >= min_ratio for bg in bgs):
        return tuple(fg[:3]), False
    best = None
    for pole in ((0, 0, 0), (255, 255, 255)):
        for step in range(1, 51):
            cand = _blend(fg, pole, step / 50.0)
            worst = min(contrast_ratio(cand, bg) for bg in bgs)
            if worst >= min_ratio:
                if best is None or step < best[0]:
                    best = (step, cand)
                break
    if best:
        return best[1], True
    poles = [_blend(fg, pole, 1.0) for pole in ((0, 0, 0), (255, 255, 255))]
    return max(poles, key=lambda c: min(contrast_ratio(c, bg) for bg in bgs)), True

def template_contrast_ratios(tpl):
    """quality.template_contrast-এর একই হিসাব + badge/accent।"""
    sub_bg = _composite(tpl["subtitle_bg"], tpl["bg_bottom"])
    return {
        "title": min(contrast_ratio(tpl["text"], tpl["bg_top"]),
                     contrast_ratio(tpl["text"], tpl["bg_bottom"])),
        "sub": min(contrast_ratio(tpl["sub"], tpl["bg_top"]),
                   contrast_ratio(tpl["sub"], tpl["bg_bottom"])),
        "subtitle": contrast_ratio(tpl["subtitle_text"], sub_bg),
        "karaoke": contrast_ratio(tpl["karaoke"], sub_bg),
        "chip": contrast_ratio(tpl["chip_ink"], tpl["highlight"]),
        "badge": contrast_ratio(tpl["badge_ink"], tpl["highlight"]),
        "accent": min(contrast_ratio(tpl["accent"], tpl["bg_top"]),
                      contrast_ratio(tpl["accent"], tpl["bg_bottom"])),
    }

def contrast_report(templates):
    """আসল render template dict-গুলোর gate (id নয় — style template-এর
    রং id দিয়ে খুঁজলে ভুল হিসাব হতো)। {pass, ratios, failures}।"""
    ratios, failures = {}, []
    for tpl in templates or []:
        r = template_contrast_ratios(tpl)
        ratios[tpl.get("id", "?")] = {k: round(v, 2) for k, v in r.items()}
        for name, need in CONTRAST_MIN.items():
            if r[name] < need:
                failures.append(f"{tpl.get('id')} {name} contrast "
                                f"{r[name]:.2f}:1 < দরকার {need}:1")
    return {"pass": not failures, "ratios": ratios, "failures": failures}

def fix_template_contrast(tpl):
    """Template-এর রং contrast নিয়মে আনো (কপি বদলায়, আসলটা নয়)।
    Gradient প্রান্ত দুটো এত আলাদা যে কোনো লেখার রঙই দুটোতে পড়া যায়
    না হলে bg_bottom-কে bg_top-এর দিকে টেনে আনা হয়। ফেরত (tpl, fixes)।"""
    t = dict(tpl)
    fixes = []
    for _ in range(24):
        sub_bg = _composite(t["subtitle_bg"], t["bg_bottom"])
        jobs = (("text", (t["bg_top"], t["bg_bottom"]), 4.5),
                ("sub", (t["bg_top"], t["bg_bottom"]), CONTRAST_MIN["sub"]),
                ("accent", (t["bg_top"], t["bg_bottom"]), CONTRAST_MIN["accent"]),
                ("subtitle_text", (sub_bg,), CONTRAST_MIN["subtitle"]),
                ("karaoke", (sub_bg,), CONTRAST_MIN["karaoke"]),
                ("chip_ink", (t["highlight"],), CONTRAST_MIN["chip"]),
                ("badge_ink", (t["highlight"],), CONTRAST_MIN["badge"]))
        changed = False
        for field, bgs, need in jobs:
            new, did = ensure_contrast(t[field], bgs, need)
            if did and new != tuple(t[field][:3]):
                if field not in fixes:
                    fixes.append(field)
                t[field], changed = new, True
        if contrast_report([t])["pass"]:
            return t, fixes
        if not changed:
            # fg আর এগোতে পারছে না: gradient প্রান্ত কাছাকাছি আনো
            t["bg_bottom"] = _blend(t["bg_bottom"], t["bg_top"], 0.18)
            if "bg_bottom" not in fixes:
                fixes.append("bg_bottom")
    return t, fixes

# ---------- v17: 72 style + custom style -> render template ----------
# আগে style (72টা/custom) শুধু UI preview-তে ছিল, render চলত 10 template
# দিয়ে — style বদলালে video বদলাত না। এখন style-এর আসল রং (bg/bg2/
# text/accent) থেকে প্রতি scene-এর render template তৈরি হয়:
# palette style-এরই, pattern category অনুযায়ী deterministic ঘূর্ণন,
# highlight accent থেকে hue ঘুরিয়ে, layout ঝোঁক/anim/transition style
# থেকে। সৎ সীমা: style-এর font নাম render-এ বসে না (bundle-এ শুধু
# Noto Bengali + DejaVu আছে) — font থেকে শুধু title মাপের ঝোঁক আসে,
# record-এ font_applied=False স্পষ্ট থাকে।
_CATEGORY_PATTERNS = {
 "Tech/AI": ("grid", "orbs", "diagonal", "rings"),
 "Promo": ("stripes", "confetti", "diagonal", "orbs"),
 "News": ("news", "minimal", "diagonal", "grid"),
 "Education": ("dots", "minimal", "waves", "grid"),
 "Cartoon": ("confetti", "orbs", "dots", "waves"),
 "Documentary": ("waves", "minimal", "rings", "diagonal"),
 "Social": ("confetti", "diagonal", "stripes", "orbs"),
 "Business": ("minimal", "grid", "dots", "diagonal"),
}
_ALL_PATTERNS = ("orbs", "grid", "diagonal", "dots", "waves", "rings",
                 "stripes", "confetti", "minimal", "news")
_LAYOUT_BIASES = ("center", "top", "side-chip", "low")
_ANIMS = ("pop", "slide", "fade", "type")
_TRANSITIONS = ("fade", "slide-left", "zoom", "wipe")
_FONT_TITLE_SCALE = {"Hind Siliguri": 1.0, "Noto Sans Bengali": 0.97,
                     "Baloo Da 2": 1.05, "Tiro Bangla": 0.94}
_DYNAMIC_TEMPLATES = {}

def register_dynamic_template(tpl):
    """Style template id দিয়ে খুঁজে পাওয়ার জন্য (একই process-এ)।
    Contrast যাচাইয়ের জন্য id নয়, contrast_report([tpl]) ব্যবহার করো —
    প্রতি scene-এ palette সামান্য বদলায়।"""
    if tpl and tpl.get("id"):
        _DYNAMIC_TEMPLATES[tpl["id"]] = tpl
    return tpl

def _shift_lightness(rgb, delta):
    h, l, s = colorsys.rgb_to_hls(*(c / 255.0 for c in rgb[:3]))
    r, g, b = colorsys.hls_to_rgb(h, max(0.02, min(0.98, l + delta)), s)
    return tuple(int(round(c * 255)) for c in (r, g, b))

def _rotate_hue(rgb, turns, min_sat=0.55):
    h, l, s = colorsys.rgb_to_hls(*(c / 255.0 for c in rgb[:3]))
    r, g, b = colorsys.hls_to_rgb((h + turns) % 1.0,
                                  max(0.32, min(0.72, l)),
                                  max(s, min_sat))
    return tuple(int(round(c * 255)) for c in (r, g, b))

def style_to_template(style, base_template_id=None, scene_index=0):
    """একটা style dict (72 style-এর একটা, custom style, বা শুধু
    {bg,bg2,text,accent} colors) -> render template dict (TEMPLATES-এর
    একই shape + style_id/style_name/pattern/layout_bias/anim/transition/
    title_scale/fixes)। base_template_id scene-type-এর পছন্দ (warning-এ
    news pattern ধরে রাখা হয়)। Contrast gate না পেরোলে রং ঠিক করে
    নেওয়া হয়, কী বদলাল tpl["fixes"]-এ থাকে। Deterministic: একই
    style+scene_index-এ একই ফল।"""
    style = style or {}
    base = template_by_id(base_template_id) or TEMPLATES[0]
    sid = str(style.get("id") or "custom-colors")
    name = str(style.get("name") or sid)
    category = str(style.get("category") or "")
    seed = _hash_int(sid + "|" + name + "|" + category)
    fixes = []

    def _color(field, fallback):
        raw = style.get(field)
        parsed = parse_color(raw)
        if parsed is None:
            if raw not in (None, ""):
                fixes.append(f"{field}:অবৈধ রং {raw!r} -> {color_hex(fallback)}")
            return fallback
        return parsed

    bg = _color("bg", base["bg_top"])
    bg2 = _color("bg2", _shift_lightness(bg, 0.08))
    text = _color("text", base["text"])
    accent = _color("accent", base["accent"])
    # প্রতি scene-এ হালকা palette নড়াচড়া: style চেনা যায়, scene একঘেয়ে নয়
    wobble = (0.0, 0.035, -0.03, 0.055, -0.05)[scene_index % 5]
    bg_top = _shift_lightness(bg, wobble)
    bg_bottom = _shift_lightness(bg2, -wobble)
    accent_scene = _rotate_hue(accent, (scene_index % 5) * 0.018) \
        if scene_index else accent
    # highlight: accent থেকে deterministic hue ঘূর্ণন (style ভেদে আলাদা)
    highlight = _rotate_hue(accent_scene, 0.10 + (seed % 40) / 100.0)
    light = _luminance(_blend(bg_top, bg_bottom, 0.5)) > 0.32
    ink = (17, 20, 28) if contrast_ratio((17, 20, 28), highlight) >= \
        contrast_ratio((255, 255, 255), highlight) else (255, 255, 255)
    sub = _blend(text, _blend(bg_top, bg_bottom, 0.5), 0.22)
    subtitle_base = _blend(_blend(bg_top, bg_bottom, 0.5), (0, 0, 0), 0.78)
    patterns = _CATEGORY_PATTERNS.get(category, _ALL_PATTERNS)
    if base["id"] == "news-red":
        pattern = "news"  # warning/news scene-এর চেনা রূপ style-এও থাকে
    else:
        # pattern style-এর নিজের (seed) — base template-এর pattern নিলে
        # সব style-এর প্রথম scene একই pattern পেত, style বদল বোঝা যেত না
        pattern = patterns[(seed + scene_index) % len(patterns)]
    anim = style.get("anim") if style.get("anim") in _ANIMS \
        else _ANIMS[seed % len(_ANIMS)]
    transition = style.get("transition") if style.get("transition") in _TRANSITIONS \
        else _TRANSITIONS[(seed // 7) % len(_TRANSITIONS)]
    tpl = {
        "id": f"style:{sid}", "name": name, "name_bn": name,
        "bg_top": bg_top, "bg_bottom": bg_bottom, "accent": accent_scene,
        "highlight": highlight, "text": text, "sub": sub,
        "badge_ink": ink, "chip_ink": ink,
        "subtitle_bg": subtitle_base + (218,),
        "subtitle_text": (255, 255, 255) if not light else (240, 244, 255),
        "karaoke": highlight, "pattern": pattern, "light": light,
        "style_id": sid, "style_name": name, "category": category,
        "base_template": base["id"], "scene_index": scene_index,
        "layout_bias": _LAYOUT_BIASES[seed % len(_LAYOUT_BIASES)],
        "anim": anim, "transition": transition,
        "title_scale": _FONT_TITLE_SCALE.get(str(style.get("font") or ""), 1.0),
        "font_name": str(style.get("font") or ""), "font_applied": False,
        "pattern_seed": seed % 100000,
    }
    tpl, contrast_fixes = fix_template_contrast(tpl)
    tpl["fixes"] = fixes + [f"contrast:{f}" for f in contrast_fixes]
    return register_dynamic_template(tpl)

def style_templates_for_scenes(style, base_template_ids):
    """প্রতি scene-এর style template (base template ক্রম অনুযায়ী)।"""
    return [style_to_template(style, base_id, i)
            for i, base_id in enumerate(base_template_ids or [])]

def style_signature(tpl):
    """দুই style-এর look সত্যিই আলাদা কিনা মাপার চাবি।"""
    return (tpl["bg_top"], tpl["bg_bottom"], tpl["text"], tpl["accent"],
            tpl["highlight"], tpl["pattern"], tpl["layout_bias"],
            tpl["anim"], tpl["transition"])
