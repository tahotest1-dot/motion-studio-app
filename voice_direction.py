# -*- coding: utf-8 -*-
"""Voice Direction System (v9).

লক্ষ্য: তাহসান শুধু একটা বড় (২-৩ মিনিট) sample দেবে। সেখান থেকে emotion/style
অনুযায়ী reference segment নিজে ভাগ হবে। প্রতিটা script/scene-এ deterministic
direction বসবে — emotion, delivery style (voiceover/podcast/documentary/
storyteller/news), গতি, pitch, energy, বিরতি, জোরের শব্দ, সঠিক উচ্চারণের
respelling, clone model setting ও কোন reference segment ব্যবহার হবে।

সৎ সীমা: এই module নিজে clone model নয়। Clone synthesis হয় বাইরের hook
(CLONE_TTS_URL) যুক্ত থাকলে; না থাকলে status-এ সেটা পরিষ্কার বলা হয় এবং
Gemini/Google/guide fallback চলে। Direction tag clone model সরাসরি নাও বুঝতে
পারে — তাই tag-এর পাশাপাশি reference segment + model setting + যতিচিহ্ন/
respelling দিয়ে direction কার্যকর করা হয়।
"""
import io, json, math, re, struct, wave
from pathlib import Path

# ---------- এক বড় sample: পড়ার script (৮ অংশ, মোট ~২-৩ মিনিট) ----------
# প্রতিটা অংশের মাঝে ২ সেকেন্ড চুপ থাকতে হবে — ওই বিরতি দেখেই auto-split হয়।
# উচ্চারণ নিখুঁত হওয়া জরুরি নয়: sample থেকে শুধু গলার রং (timbre) নেওয়া হয়,
# উচ্চারণ/emotion পরে direction দিয়ে শেখানো হয়।
SAMPLE_SECTIONS = [
    {"id": "hook", "emotion": "উৎসাহী hook", "label": "জোরালো hook",
     "instruction": "জোরে, প্রাণবন্ত, যেন দর্শক থেমে যায়",
     "text": "থামুন! এই ভিডিওটা শেষ পর্যন্ত দেখলে আপনি নিজেই অবাক হয়ে যাবেন! সম্পূর্ণ ফ্রিতে, মাত্র কয়েক মিনিটে, মোবাইল দিয়েই এমন ভিডিও বানানো যায়, যেটা দেখে সবাই ভাববে বড় কোনো টিম বানিয়েছে! আজকের এই ভিডিওটাই আপনার সব ধারণা বদলে দেবে, কথা দিচ্ছি!"},
    {"id": "friendly", "emotion": "বন্ধুসুলভ স্বাভাবিক", "label": "বন্ধুর মতো স্বাভাবিক",
     "instruction": "শান্ত, বন্ধুসুলভ, সহজ করে বোঝানোর ভঙ্গিতে",
     "text": "আজকে আমি খুব সহজ করে দেখাবো, কীভাবে আপনি নিজেই এটা করতে পারবেন। ভয় পাওয়ার কিছু নেই, আমি প্রতিটা ধাপ একটা একটা করে দেখিয়ে দেবো, যাতে নতুন হলেও আপনি ঠিকমতো বুঝতে পারেন। কোথাও আটকে গেলে আবার পেছনে গিয়ে দেখে নেবেন, তাড়াহুড়োর কিছু নেই।"},
    {"id": "surprise", "emotion": "অবাক/প্রশ্ন", "label": "অবাক আর প্রশ্ন",
     "instruction": "অবাক ভাব, প্রশ্নে গলা একটু উপরে",
     "text": "বিশ্বাস হচ্ছে না? এত সহজে হয়ে গেল? আপনি কি আগে জানতেন, এই কাজটা এত কম সময়ে করা যায়? সত্যি বলতে, প্রথমবার দেখে আমিও অবাক হয়ে গিয়েছিলাম! তাহলে এতদিন আমরা কেন এত কষ্ট করে কাজটা করতাম, বলুন তো?"},
    {"id": "serious", "emotion": "সিরিয়াস সতর্ক", "label": "গম্ভীর সতর্কতা",
     "instruction": "ধীরে, গম্ভীর, প্রতিটা শব্দ স্পষ্ট করে",
     "text": "তবে একটা কথা মনে রাখবেন। ফ্রি মানে কিন্তু সীমা আছে। তাই প্রথমে ছোট করে শুরু করবেন, নিয়মগুলো ভালো করে বুঝবেন, তারপর ধীরে ধীরে বড় কাজে হাত দেবেন। তাড়াহুড়ো করলেই ভুল হবে, আর ভুল হলেই সময় নষ্ট হবে, এটা মনে রাখবেন।"},
    {"id": "cta", "emotion": "হাসিখুশি CTA", "label": "হাসিমুখে CTA",
     "instruction": "হাসিমুখে, উৎসাহ দিয়ে, আমন্ত্রণের ভঙ্গিতে",
     "text": "ভালো লাগলে সাবস্ক্রাইব করে পাশে থাকুন, আর বন্ধুকে শেয়ার করে জানিয়ে দিন! আপনার একটা কমেন্টই আমাকে পরের ভিডিওটা আরও ভালো করে বানাতে সাহায্য করবে! চলুন তাহলে, আর দেরি না করে এখনই শুরু করা যাক, সবাই মিলে একসাথে!"},
    {"id": "documentary", "emotion": "ডকুমেন্টারি গভীর", "label": "ডকুমেন্টারি narrator",
     "instruction": "গভীর, ধীর, ভারী গলায়, যেন তথ্যচিত্রের বর্ণনা",
     "text": "বহু বছর ধরে মানুষ এই প্রশ্নের উত্তর খুঁজেছে। প্রতিটা প্রজন্ম নতুন করে ভেবেছে, নতুন করে চেষ্টা করেছে। আর আজ, সেই দীর্ঘ যাত্রার একটা নতুন অধ্যায় শুরু হতে চলেছে আমাদের চোখের সামনেই। এই গল্প শুধু প্রযুক্তির নয়, এই গল্প মানুষের স্বপ্ন আর সাহসের।"},
    {"id": "podcast", "emotion": "পডকাস্ট আড্ডা", "label": "পডকাস্ট আড্ডা",
     "instruction": "কাছের মানুষের সঙ্গে আড্ডার মতো, স্বাভাবিক ওঠানামা",
     "text": "আসলে ব্যাপারটা হলো, আমরা অনেকেই শুরু করতে ভয় পাই। মনে হয়, আমার দ্বারা হবে না। কিন্তু সত্যি কথা বলতে, শুরুটা করলেই অর্ধেক কাজ হয়ে যায়, বাকিটা পথে পথে শেখা যায়। আমার নিজের অভিজ্ঞতা থেকেই বলছি, ভুল করতে করতেই মানুষ সবচেয়ে বেশি শেখে।"},
    {"id": "storyteller", "emotion": "গল্প/সংবাদ উপস্থাপক", "label": "গল্পকার ও সংবাদ উপস্থাপক",
     "instruction": "স্পষ্ট, আত্মবিশ্বাসী, খবর পড়ার মতো পরিষ্কার উচ্চারণে",
     "text": "আজকের সবচেয়ে বড় খবর হলো, প্রযুক্তি এখন সবার হাতের মুঠোয়। ছোট্ট একটা গ্রাম থেকে শুরু করে বড় শহর পর্যন্ত, সবাই এখন নিজের গল্প নিজেই বলতে পারছে, নিজের ভাষায়, নিজের মতো করে। বিস্তারিত জানতে আমাদের সঙ্গেই থাকুন, কারণ সামনে আরও অনেক কিছু আসছে।"},
]
CLONE_SLOTS = [s["emotion"] for s in SAMPLE_SECTIONS]
SAMPLE_GUIDE = {
    "ideal_seconds": [120, 180],
    "instruction": ("শান্ত ঘরে, ফ্যান বন্ধ করে, ফোন মুখ থেকে ১৫-২০ সেমি দূরে রেখে "
                    "একটানা ২-৩ মিনিট পড়ো। প্রতিটা অংশের মাঝে ২ সেকেন্ড চুপ থাকো। "
                    "উচ্চারণ নিখুঁত না হলেও চলবে — sample থেকে শুধু তোমার গলার রং নেওয়া হবে, "
                    "সঠিক উচ্চারণ আর emotion পরে direction দিয়ে শেখানো হবে।"),
    "sections": SAMPLE_SECTIONS,
}

# ---------- Delivery style: pro voiceover / podcast / documentary / storyteller / news ----------
VOICE_STYLES = {
    "auto":         {"label": "Auto (ভিডিও অনুযায়ী)", "rate": 1.0, "pitch": 1.0, "energy": 0.7,
                     "pause": 0.35, "intimacy": 0.5, "desc": "ভিডিওর ধরন দেখে নিজে বাছে"},
    "voiceover":    {"label": "Pro Voiceover Artist", "rate": 1.03, "pitch": 1.0, "energy": 0.85,
                     "pause": 0.3, "intimacy": 0.45, "desc": "স্পষ্ট, প্রাণবন্ত, বিজ্ঞাপন/টিউটোরিয়াল ধাঁচ"},
    "podcast":      {"label": "Podcast আড্ডা", "rate": 0.97, "pitch": 0.98, "energy": 0.6,
                     "pause": 0.45, "intimacy": 0.9, "desc": "কাছের মানুষের মতো, স্বাভাবিক ওঠানামা"},
    "documentary":  {"label": "Documentary Narrator", "rate": 0.9, "pitch": 0.92, "energy": 0.55,
                     "pause": 0.6, "intimacy": 0.35, "desc": "গভীর, ধীর, ভারী বর্ণনা"},
    "storyteller":  {"label": "Storyteller গল্পকার", "rate": 0.95, "pitch": 1.02, "energy": 0.75,
                     "pause": 0.55, "intimacy": 0.7, "desc": "গল্পের টান, জায়গামতো বিরতি ও বিস্ময়"},
    "news":         {"label": "News Presenter সংবাদ", "rate": 1.02, "pitch": 0.96, "energy": 0.7,
                     "pause": 0.3, "intimacy": 0.3, "desc": "পরিষ্কার উচ্চারণ, আত্মবিশ্বাসী, মাপা গতি"},
    "tutorial":     {"label": "Tutorial বন্ধুসুলভ", "rate": 1.0, "pitch": 1.0, "energy": 0.7,
                     "pause": 0.4, "intimacy": 0.75, "desc": "ধাপে ধাপে সহজ করে বোঝানো"},
    "cartoon":      {"label": "Cartoon চরিত্র", "rate": 1.06, "pitch": 1.12, "energy": 0.9,
                     "pause": 0.3, "intimacy": 0.6, "desc": "বাড়তি প্রাণ, চরিত্র অনুযায়ী pitch"},
}
_STYLE_BY_VTYPE = {"tutorial": "tutorial", "news": "news", "list": "voiceover",
                   "documentary": "documentary", "phone-review": "voiceover",
                   "advertising": "voiceover", "story": "storyteller"}

# emotion -> reference slot + clone model setting (voice-direction-plan অনুযায়ী)
EMOTION_DIRECTION = {
    "উৎসাহী":      {"slot": 0, "tag": "হুক: জোরে, দ্রুত", "rate": 1.08, "pitch": 1.06, "energy": 0.95,
                     "pause_before": 0.1, "pause_after": 0.3, "contour": "শুরুতে জোর, শেষে উপরে",
                     "clone": {"exaggeration": 0.7, "temperature": 0.7, "cfg": 0.4}},
    "বন্ধুসুলভ":   {"slot": 1, "tag": "স্বাভাবিক: বন্ধুর মতো", "rate": 1.0, "pitch": 1.0, "energy": 0.65,
                     "pause_before": 0.25, "pause_after": 0.4, "contour": "স্বাভাবিক ওঠানামা",
                     "clone": {"exaggeration": 0.5, "temperature": 0.65, "cfg": 0.45}},
    "অবাক":        {"slot": 2, "tag": "বিস্ময়/প্রশ্ন", "rate": 0.98, "pitch": 1.14, "energy": 0.85,
                     "pause_before": 0.35, "pause_after": 0.45, "contour": "শেষে গলা উপরে",
                     "clone": {"exaggeration": 0.6, "temperature": 0.65, "cfg": 0.4}},
    "সিরিয়াস":    {"slot": 3, "tag": "সতর্ক: গম্ভীর, ধীরে", "rate": 0.92, "pitch": 0.9, "energy": 0.55,
                     "pause_before": 0.45, "pause_after": 0.6, "contour": "নিচু, স্থির, প্রতিটা শব্দ স্পষ্ট",
                     "clone": {"exaggeration": 0.45, "temperature": 0.55, "cfg": 0.5}},
    "হাসিখুশি CTA": {"slot": 4, "tag": "উৎসাহ: হাসিমুখে", "rate": 1.05, "pitch": 1.1, "energy": 0.9,
                     "pause_before": 0.3, "pause_after": 0.35, "contour": "হাসির টান, শেষে আমন্ত্রণ",
                     "clone": {"exaggeration": 0.6, "temperature": 0.65, "cfg": 0.4}},
}
_STYLE_SLOT = {"documentary": 5, "podcast": 6, "storyteller": 7, "news": 7}

# ---------- উচ্চারণ: ইংরেজি/টুলের নাম যেভাবে বলতে হবে ----------
PRONUNCIATION = {
    "chatgpt": "চ্যাটজিপিটি", "claude": "ক্লড", "gemini": "জেমিনাই", "remotion": "রিমোশন",
    "youtube": "ইউটিউব", "facebook": "ফেসবুক", "hugging face": "হাগিং ফেস",
    "openrouter": "ওপেনরাউটার", "groq": "গ্রক", "render": "রেন্ডার", "github": "গিটহাব",
    "api": "এপিআই", "ai": "এআই", "mp4": "এমপি ফোর", "1080p": "টেন এইটি পি",
    "4k": "ফোর কে", "shorts": "শর্টস", "reels": "রিলস", "free": "ফ্রি",
    "subscribe": "সাবস্ক্রাইব", "follow": "ফলো", "click": "ক্লিক", "download": "ডাউনলোড",
    "upload": "আপলোড", "export": "এক্সপোর্ট", "thumbnail": "থাম্বনেইল",
    "script": "স্ক্রিপ্ট", "voiceover": "ভয়েসওভার", "podcast": "পডকাস্ট",
    "documentary": "ডকুমেন্টারি", "motion": "মোশন", "graphics": "গ্রাফিক্স",
    "android": "অ্যান্ড্রয়েড", "google": "গুগল", "chrome": "ক্রোম",
    "prompt": "প্রম্পট", "template": "টেমপ্লেট", "trigger": "ট্রিগার",
    "schedule": "শিডিউল", "queue": "কিউ", "limit": "লিমিট", "online": "অনলাইন",
    "video": "ভিডিও", "audio": "অডিও", "music": "মিউজিক", "style": "স্টাইল",
    "emotion": "ইমোশন", "clone": "ক্লোন", "sample": "স্যাম্পল", "app": "অ্যাপ",
    "smartphone": "স্মার্টফোন", "phone": "ফোন", "camera": "ক্যামেরা",
    "internet": "ইন্টারনেট", "website": "ওয়েবসাইট", "login": "লগইন",
    "account": "অ্যাকাউন্ট", "settings": "সেটিংস", "button": "বাটন",
    "ok": "ওকে", "cta": "সিটিএ", "seo": "এসইও", "url": "ইউআরএল",
}
_BN_ONES = ["শূন্য", "এক", "দুই", "তিন", "চার", "পাঁচ", "ছয়", "সাত", "আট", "নয়", "দশ",
            "এগারো", "বারো", "তেরো", "চৌদ্দ", "পনেরো", "ষোলো", "সতেরো", "আঠারো", "উনিশ", "বিশ",
            "একুশ", "বাইশ", "তেইশ", "চব্বিশ", "পঁচিশ", "ছাব্বিশ", "সাতাশ", "আঠাশ", "ঊনত্রিশ", "ত্রিশ",
            "একত্রিশ", "বত্রিশ", "তেত্রিশ", "চৌত্রিশ", "পঁয়ত্রিশ", "ছত্রিশ", "সাঁইত্রিশ", "আটত্রিশ",
            "ঊনচল্লিশ", "চল্লিশ", "একচল্লিশ", "বিয়াল্লিশ", "তেতাল্লিশ", "চুয়াল্লিশ", "পঁয়তাল্লিশ",
            "ছেচল্লিশ", "সাতচল্লিশ", "আটচল্লিশ", "ঊনপঞ্চাশ", "পঞ্চাশ", "একান্ন", "বাহান্ন",
            "তিপ্পান্ন", "চুয়ান্ন", "পঞ্চান্ন", "ছাপ্পান্ন", "সাতান্ন", "আটান্ন", "ঊনষাট", "ষাট",
            "একষট্টি", "বাষট্টি", "তেষট্টি", "চৌষট্টি", "পঁয়ষট্টি", "ছেষট্টি", "সাতষট্টি",
            "আটষট্টি", "ঊনসত্তর", "সত্তর", "একাত্তর", "বাহাত্তর", "তিয়াত্তর", "চুয়াত্তর",
            "পঁচাত্তর", "ছিয়াত্তর", "সাতাত্তর", "আটাত্তর", "ঊনআশি", "আশি", "একাশি", "বিরাশি",
            "তিরাশি", "চুরাশি", "পঁচাশি", "ছিয়াশি", "সাতাশি", "আটাশি", "ঊননব্বই", "নব্বই",
            "একানব্বই", "বিরানব্বই", "তিরানব্বই", "চুরানব্বই", "পঁচানব্বই", "ছিয়ানব্বই",
            "সাতানব্বই", "আটানব্বই", "নিরানব্বই"]
_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

def number_to_bangla(n):
    n = int(n)
    if n < 0:
        return "মাইনাস " + number_to_bangla(-n)
    if n < 100:
        return _BN_ONES[n]
    if n < 1000:
        h, r = divmod(n, 100)
        return _BN_ONES[h] + "শো" + ((" " + number_to_bangla(r)) if r else "")
    if n < 100000:
        t, r = divmod(n, 1000)
        return number_to_bangla(t) + " হাজার" + ((" " + number_to_bangla(r)) if r else "")
    l, r = divmod(n, 100000)
    return number_to_bangla(l) + " লাখ" + ((" " + number_to_bangla(r)) if r else "")

def pronounce_text(text):
    """বলার জন্য respelling: সংখ্যা কথায়, ইংরেজি নাম বাংলা উচ্চারণে।
    ফেরত: (বলার লেখা, ব্যবহৃত উচ্চারণের তালিকা)। মূল লেখা subtitle-এর জন্য অপরিবর্তিত থাকে।"""
    t = str(text or "")
    used = []
    # শতকরা / দশমিক আগে
    def _pct(m):
        used.append(m.group(0) + " → " + number_to_bangla(m.group(1).translate(_DIGITS)) + " শতাংশ")
        return number_to_bangla(m.group(1).translate(_DIGITS)) + " শতাংশ"
    t = re.sub(r"([0-9০-৯]+)\s*%", _pct, t)
    def _dec(m):
        a, b = m.group(1).translate(_DIGITS), m.group(2).translate(_DIGITS)
        words = number_to_bangla(a) + " দশমিক " + " ".join(_BN_ONES[int(c)] for c in b)
        used.append(m.group(0) + " → " + words)
        return words
    t = re.sub(r"([0-9০-৯]+)[.]([0-9০-৯]+)", _dec, t)
    for key in sorted(PRONUNCIATION, key=len, reverse=True):
        pat = re.compile(r"(?<![A-Za-z])" + re.escape(key) + r"(?![A-Za-z])", re.I)
        if pat.search(t):
            used.append(key + " → " + PRONUNCIATION[key])
            t = pat.sub(PRONUNCIATION[key], t)
    def _num(m):
        words = number_to_bangla(m.group(0).translate(_DIGITS))
        used.append(m.group(0) + " → " + words)
        return words
    t = re.sub(r"[0-9০-৯]{1,7}", _num, t)
    return t, used

_EMPHASIS_WORDS = ["ফ্রি", "সম্পূর্ণ", "মাত্র", "এখনই", "অবশ্যই", "মনে রাখবেন", "সতর্ক",
                   "কখনোই না", "সবচেয়ে", "প্রথমে", "শেষে", "আসল", "গোপন", "নতুন"]
def emphasis_words(text):
    t = str(text or "")
    out = [m.group(1) for m in re.finditer(r"\*\*(.+?)\*\*", t)]
    for w in _EMPHASIS_WORDS:
        if w in t and w not in out:
            out.append(w)
    for m in re.finditer(r"[0-9০-৯]+", t):
        if m.group(0) not in out:
            out.append(m.group(0))
    return out[:5]

def split_chunks(text, max_chars=180):
    """Generation chunk: ১-২ বাক্য করে ভাগ (একবারে পুরো script নয়)।"""
    sentences = [s.strip() for s in re.split(r"(?<=[।!?])\s+", str(text or "").strip()) if s.strip()]
    if not sentences:
        return [str(text or "").strip()] if str(text or "").strip() else []
    chunks, cur = [], ""
    for s in sentences:
        if cur and (len(cur) + len(s) + 1 > max_chars or cur.count("।") + cur.count("!") + cur.count("?") >= 2):
            chunks.append(cur); cur = s
        else:
            cur = (cur + " " + s).strip()
        while len(cur) > max_chars:  # খুব লম্বা বাক্য শব্দ ধরে কাটো
            cut = cur.rfind(" ", 0, max_chars)
            if cut < 40:
                cut = max_chars
            chunks.append(cur[:cut].strip()); cur = cur[cut:].strip()
    if cur:
        chunks.append(cur)
    return chunks

def resolve_style(style, vtype="tutorial", kind="motion"):
    if style and style != "auto" and style in VOICE_STYLES:
        return style
    if kind == "cartoon":
        return "cartoon"
    return _STYLE_BY_VTYPE.get(vtype, "voiceover")

def direct_scene(scene, style="auto", vtype="tutorial", kind="motion", index=0, total=1):
    """একটা scene-এর পূর্ণ voice direction।"""
    emotion = scene.get("emotion") or "বন্ধুসুলভ"
    if emotion not in EMOTION_DIRECTION:
        emotion = "বন্ধুসুলভ"
    st_id = resolve_style(style, vtype, kind)
    st, ed = VOICE_STYLES[st_id], EMOTION_DIRECTION[emotion]
    clean = re.sub(r"\*\*(.+?)\*\*", r"\1", str(scene.get("voice_line") or scene.get("title") or "")).strip()
    spoken, pron = pronounce_text(clean)
    emph = emphasis_words(scene.get("voice_line") or clean)
    # style-এর reference (documentary/podcast/story/news) emotion slot-এর উপর প্রাধান্য
    # পায় শুধু মাঝের scene-এ; hook/CTA সবসময় নিজের emotion reference ব্যবহার করে।
    slot = ed["slot"]
    if st_id in _STYLE_SLOT and scene.get("type") not in ("hook", "cta"):
        slot = _STYLE_SLOT[st_id]
    rate = round(ed["rate"] * st["rate"], 3)
    pitch = round(ed["pitch"] * st["pitch"], 3)
    energy = round(min(1.0, (ed["energy"] + st["energy"]) / 2), 2)
    pause_before = ed["pause_before"] if index else 0.05
    pause_after = round((ed["pause_after"] + st["pause"]) / 2, 2)
    if scene.get("type") == "warning":
        pause_before = max(pause_before, 0.45)
    directed = f"[{ed['tag']} | {st['label']} | গতি {rate} | বিরতি {pause_after}] {spoken}"
    chunks = split_chunks(spoken)
    return {
        "emotion": emotion, "style": st_id, "style_label": st["label"],
        "tag": ed["tag"], "rate": rate, "pitch": pitch, "energy": energy,
        "intimacy": st["intimacy"], "contour": ed["contour"],
        "pause_before": pause_before, "pause_after": pause_after,
        "breath": "বাক্যের ফাঁকে স্বাভাবিক শ্বাস" if st_id in ("podcast", "documentary", "storyteller") else "ছোট বিরতিতে শ্বাস",
        "emphasis": emph, "pronunciation": pron,
        "clean_text": clean, "spoken_text": spoken, "directed_text": directed,
        "reference_slot": slot, "reference_emotion": CLONE_SLOTS[slot],
        "clone_settings": dict(ed["clone"]),
        "chunks": chunks, "chunk_count": len(chunks),
        "wpm_target": round(145 * rate),
    }

def direct_project(proj):
    """Project-এর সব scene-এ direction + clean/director script + generation sheet।"""
    scenes = proj.get("scenes") or []
    style = proj.get("voice_style") or "auto"
    # emotion একঘেয়ে হলে type অনুযায়ী সাজাও (hook/warning/CTA নিজের emotion পাবেই)
    if len({x.get("emotion") for x in scenes}) < min(3, len(scenes)):
        for i, x in enumerate(scenes):
            x["emotion"] = {"hook": "উৎসাহী", "warning": "সিরিয়াস",
                            "cta": "হাসিখুশি CTA"}.get(x.get("type"),
                            "অবাক" if i % 3 == 2 else "বন্ধুসুলভ")
    for i, s in enumerate(scenes):
        s["voice_direction"] = direct_scene(s, style, proj.get("video_type", "tutorial"),
                                            proj.get("kind", "motion"), i, len(scenes))
        s["subtitle"] = s["voice_direction"]["clean_text"]  # subtitle-এ tag/respelling নয়
    clean_script = " ".join(s["voice_direction"]["clean_text"] for s in scenes)
    director_script = "\n".join(
        f"{i+1}. {s['voice_direction']['directed_text']}" for i, s in enumerate(scenes))
    sheet = [{"scene": i + 1, "type": s.get("type"), "emotion": s["voice_direction"]["emotion"],
              "style": s["voice_direction"]["style"],
              "reference_slot": s["voice_direction"]["reference_slot"],
              "reference_emotion": s["voice_direction"]["reference_emotion"],
              "rate": s["voice_direction"]["rate"], "pitch": s["voice_direction"]["pitch"],
              "pause_after": s["voice_direction"]["pause_after"],
              "clone_settings": s["voice_direction"]["clone_settings"],
              "chunks": s["voice_direction"]["chunk_count"],
              "route_planned": "clone (hook/CTA আগে)" if s.get("type") in ("hook", "cta")
                               else "clone/Gemini/Google — যেটা চালু",
              "route_used": None} for i, s in enumerate(scenes)]
    checks = {
        "every_scene_directed": all(s.get("voice_direction") for s in scenes) and bool(scenes),
        "subtitle_clean": all("[" not in str(s.get("subtitle", "")) for s in scenes),
        "pronunciation_applied": True,
        "reference_mapped": all(0 <= s["voice_direction"]["reference_slot"] < len(CLONE_SLOTS) for s in scenes),
        "chunks_small": all(len(c) <= 200 for s in scenes for c in s["voice_direction"]["chunks"]),
        "emotion_variety": len({s["voice_direction"]["emotion"] for s in scenes}) >= min(3, len(scenes)),
    }
    proj["voice_direction"] = {
        "style": resolve_style(style, proj.get("video_type", "tutorial"), proj.get("kind", "motion")),
        "style_label": VOICE_STYLES[resolve_style(style, proj.get("video_type", "tutorial"),
                                                 proj.get("kind", "motion"))]["label"],
        "clean_script": clean_script, "director_script": director_script,
        "generation_sheet": sheet, "checks": checks,
        "score": round(100 * sum(checks.values()) / len(checks)) if checks else 0,
        "note": ("Direction প্রতিটা scene-এ বসানো। Clone engine যুক্ত থাকলে reference segment + "
                 "setting দিয়ে বলবে; না থাকলে একই direction Gemini/Google voice-এ যাবে।"),
    }
    proj["script"] = clean_script or proj.get("script", "")
    return proj["voice_direction"]

# ---------- WAV পড়া / লেখা / বিশ্লেষণ / ভাগ ----------
def decode_wav_bytes(data):
    with wave.open(io.BytesIO(data), "rb") as w:
        ch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    samples = []
    if sw == 1:
        vals = [(b - 128) / 128 for b in raw]
    elif sw == 2:
        vals = [x / 32768 for x in struct.unpack(f"<{len(raw)//2}h", raw[:len(raw)//2*2])]
    elif sw == 3:
        vals = []
        for i in range(0, len(raw) - 2, 3):
            v = raw[i] | (raw[i+1] << 8) | (raw[i+2] << 16)
            if v & 0x800000:
                v -= 1 << 24
            vals.append(v / 8388608)
    elif sw == 4:
        vals = [x / 2147483648 for x in struct.unpack(f"<{len(raw)//4}i", raw[:len(raw)//4*4])]
    else:
        raise ValueError(f"অজানা WAV format (sampwidth={sw})")
    if ch > 1:
        samples = [sum(vals[i:i+ch]) / ch for i in range(0, len(vals) - ch + 1, ch)]
    else:
        samples = vals
    return samples, sr

def encode_wav_bytes(samples, sr):
    frames = b"".join(struct.pack("<h", max(-32767, min(32767, int(s * 32767)))) for s in samples)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(frames)
    return buf.getvalue()

def _rms(seg):
    return math.sqrt(sum(x * x for x in seg) / len(seg)) if seg else 0.0

def _db(v):
    return round(20 * math.log10(v), 1) if v > 0 else -99.0

def analyze_samples(samples, sr, segment=False):
    if not samples or not sr:
        return {"seconds": 0, "grade": "খালি", "warnings": ["audio খালি"]}
    seconds = len(samples) / sr
    peak = max(abs(x) for x in samples)
    rms = _rms(samples)
    clip_pct = round(100 * sum(1 for x in samples if abs(x) >= 0.999) / len(samples), 3)
    frame = max(1, int(sr * 0.02))
    frms = sorted(_rms(samples[i:i+frame]) for i in range(0, len(samples), frame))
    noise = frms[max(0, int(len(frms) * 0.1) - 1)] if frms else 0
    silence_pct = round(100 * sum(1 for r in frms if r < 0.01) / max(1, len(frms)), 1)
    warnings = []
    if segment and seconds < 5:
        warnings.append("reference segment ছোট — ওই অংশটা আরেকটু লম্বা পড়লে ভালো")
    elif not segment and seconds < 60:
        warnings.append("sample ছোট — ২-৩ মিনিট হলে emotion ভাগ সবচেয়ে ভালো হবে")
    elif not segment and seconds < 110:
        warnings.append("sample একটু ছোট — চলবে, তবে ২ মিনিটের বেশি হলে ভালো")
    if seconds > 300:
        warnings.append("sample লম্বা — সেরা অংশটুকুই reference হিসেবে নেওয়া হবে")
    if clip_pct > 0.1:
        warnings.append("আওয়াজ ফেটেছে (clipping) — ফোন একটু দূরে রেখে আবার রেকর্ড করলে ভালো")
    if rms < 0.02:
        warnings.append("আওয়াজ খুব কম — ফোন মুখের কাছে রেখে জোরে বলো")
    if noise > 0.02:
        warnings.append("পেছনে শব্দ আছে — শান্ত ঘরে, ফ্যান বন্ধ করে রেকর্ড করলে পরিষ্কার হবে")
    if not segment and silence_pct > 45:
        warnings.append("অনেকটা চুপচাপ অংশ — পড়ার script একটানা পড়ো, অংশের মাঝে শুধু ২ সেকেন্ড বিরতি")
    grade = "ভালো" if not warnings else ("চলবে" if (segment or seconds >= 60) and clip_pct <= 1 else "দুর্বল")
    return {"seconds": round(seconds, 1), "sample_rate": sr, "peak_db": _db(peak),
            "rms_db": _db(rms), "noise_db": _db(noise), "clipping_pct": clip_pct,
            "silence_pct": silence_pct, "grade": grade, "warnings": warnings}

def _voiced_regions(samples, sr):
    frame = max(1, int(sr * 0.02))
    frms = [_rms(samples[i:i+frame]) for i in range(0, len(samples), frame)]
    if not frms:
        return []
    ordered = sorted(frms)
    noise = ordered[max(0, int(len(ordered) * 0.1) - 1)]
    thresh = max(0.008, noise * 3, max(frms) * 0.06)
    regions, start = [], None
    for i, r in enumerate(frms):
        if r >= thresh and start is None:
            start = i
        elif r < thresh and start is not None:
            regions.append([start * frame, i * frame]); start = None
    if start is not None:
        regions.append([start * frame, len(samples)])
    # ০.৮ সেকেন্ডের কম ফাঁক জোড়া দাও (বাক্যের ভিতরের বিরতি), ছোট টুকরো বাদ
    merged = []
    for reg in regions:
        if merged and reg[0] - merged[-1][1] < sr * 0.8:
            merged[-1][1] = reg[1]
        else:
            merged.append(list(reg))
    return [r for r in merged if r[1] - r[0] >= sr * 0.35]

def split_sample(samples, sr, n_sections=len(SAMPLE_SECTIONS)):
    """বড় sample-কে emotion অংশে ভাগ। অংশের মাঝের বড় বিরতিগুলোই সীমানা;
    বিরতি কম থাকলে সমান ভাগ। ফেরত: [(start_sec, end_sec), ...] ঠিক n_sectionsটা।"""
    total = len(samples)
    regions = _voiced_regions(samples, sr)
    bounds = []
    if len(regions) >= n_sections:
        gaps = sorted(((regions[i+1][0] - regions[i][1], i) for i in range(len(regions) - 1)),
                      reverse=True)[:n_sections - 1]
        cuts = sorted(i for _, i in gaps)
        groups, prev = [], 0
        for c in cuts + [len(regions) - 1]:
            groups.append((regions[prev][0], regions[c][1])); prev = c + 1
        bounds = groups
    elif regions:
        # voiced অংশগুলোকে সমান সময়ে ভাগ করে সীমানা বসাও
        start, end = regions[0][0], regions[-1][1]
        bounds = [(int(start + (end - start) * i / n_sections),
                   int(start + (end - start) * (i + 1) / n_sections)) for i in range(n_sections)]
    else:
        bounds = [(int(total * i / n_sections), int(total * (i + 1) / n_sections))
                  for i in range(n_sections)]
    out = []
    for a, b in bounds:
        a, b = max(0, a), min(total, b)
        # ধারের নীরবতা ছাঁটো
        seg = samples[a:b]
        frame = max(1, int(sr * 0.02))
        lo = 0
        while lo + frame < len(seg) and _rms(seg[lo:lo+frame]) < 0.01:
            lo += frame
        hi = len(seg)
        while hi - frame > lo and _rms(seg[hi-frame:hi]) < 0.01:
            hi -= frame
        a, b = a + lo, a + hi
        # reference ২৫ সেকেন্ডের বেশি নয় — সবচেয়ে জোরালো জানালা নাও
        max_len = int(sr * 25)
        if b - a > max_len:
            step = int(sr * 1.0)
            best, best_rms = a, -1
            for s0 in range(a, b - max_len, step):
                r = _rms(samples[s0:s0+max_len:7])
                if r > best_rms:
                    best, best_rms = s0, r
            a, b = best, best + max_len
        out.append((round(a / sr, 2), round(b / sr, 2)))
    return out

def clean_segment(samples, sr):
    """Reference পরিষ্কার: DC সরানো, হালকা noise gate, loudness সমান (-18dB RMS),
    ধারে fade — যাতে sample-এর পেছনের শব্দ output-এ না আসে।"""
    if not samples:
        return samples
    mean = sum(samples) / len(samples)
    seg = [x - mean for x in samples]
    frame = max(1, int(sr * 0.02))
    frms = sorted(_rms(seg[i:i+frame]) for i in range(0, len(seg), frame))
    noise = frms[max(0, int(len(frms) * 0.1) - 1)] if frms else 0
    gate = min(0.02, noise * 1.5)
    if gate > 0.002:
        seg = [x if abs(x) >= gate else x * 0.25 for x in seg]
    rms = _rms(seg) or 1
    peak = max(abs(x) for x in seg) or 1
    gain = min(12.0, (10 ** (-18 / 20)) / rms, 0.97 / peak)
    seg = [max(-0.98, min(0.98, x * gain)) for x in seg]
    fade = min(int(sr * 0.03), len(seg) // 2)
    for i in range(fade):
        seg[i] *= i / fade; seg[-1-i] *= i / fade
    return seg

def process_master_sample(data, filename, out_dir):
    """Master sample save + বিশ্লেষণ + emotion segment ভাগ + manifest।
    WAV সরাসরি; অন্য format হলে ffmpeg থাকলে convert, না থাকলে সৎ pending।"""
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(filename or "sample.wav").suffix.lower().lstrip(".") or "wav"
    if ext not in ("wav", "mp3", "m4a", "aac", "ogg", "webm", "flac"):
        ext = "wav"
    for old in out_dir.glob("master.*"):
        old.unlink()
    master = out_dir / f"master.{ext}"
    master.write_bytes(data)
    wav_data = data if ext == "wav" else None
    convert_note = None
    if wav_data is None:
        import shutil, subprocess, tempfile
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            with tempfile.TemporaryDirectory() as td:
                dst = Path(td) / "master.wav"
                r = subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(master),
                                    "-ac", "1", "-ar", "22050", str(dst)],
                                   capture_output=True, timeout=120)
                if r.returncode == 0 and dst.exists():
                    wav_data = dst.read_bytes()
                else:
                    convert_note = "ffmpeg দিয়ে convert হয়নি"
        else:
            convert_note = "এই server-এ ffmpeg নেই, WAV ছাড়া auto-split হবে না"
    manifest = {"master_file": master.name, "source_format": ext, "segments": [],
                "split_done": False, "note": convert_note}
    if wav_data:
        try:
            samples, sr = decode_wav_bytes(wav_data)
        except Exception as e:
            manifest["note"] = f"WAV পড়া যায়নি: {e}"
            samples = None
        if samples:
            manifest["analysis"] = analyze_samples(samples, sr)
            bounds = split_sample(samples, sr)
            for i, (a, b) in enumerate(bounds):
                seg = clean_segment(samples[int(a * sr):int(b * sr)], sr)
                for old in out_dir.glob(f"slot-{i}.*"):
                    old.unlink()
                (out_dir / f"slot-{i}.wav").write_bytes(encode_wav_bytes(seg, sr))
                manifest["segments"].append({
                    "slot": i, "emotion": CLONE_SLOTS[i], "start": a, "end": b,
                    "seconds": round(b - a, 1), "file": f"slot-{i}.wav",
                    "analysis": analyze_samples(seg, sr, segment=True)})
            manifest["split_done"] = len(manifest["segments"]) == len(SAMPLE_SECTIONS)
            manifest["note"] = ("এক বড় sample থেকে ৮টা emotion/style reference ভাগ হয়েছে, "
                                "প্রতিটা পরিষ্কার + loudness সমান করা।")
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest

def read_manifest(out_dir):
    f = Path(out_dir) / "manifest.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            pass
    return None
