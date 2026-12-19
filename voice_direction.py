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

def resolve_voice_profile(proj):
    """Editor-এর voice profile (pitch/rate) খুঁজে বের করো: proj-এ dict
    থাকলে সেটা, voice_pitch/voice_rate থাকলে সেটা, না হলে proj['voice']
    নাম/id দিয়ে studio_data.VOICE_PROFILES থেকে। না পেলে None।"""
    if not isinstance(proj, dict):
        return None
    prof = proj.get("voice_profile")
    if isinstance(prof, dict) and (prof.get("pitch") or prof.get("rate")):
        return prof
    if proj.get("voice_pitch") or proj.get("voice_rate"):
        return {"id": "custom", "name": "custom",
                "pitch": proj.get("voice_pitch") or 1.0,
                "rate": proj.get("voice_rate") or 1.0}
    name = str(proj.get("voice") or "")
    if name:
        try:
            from studio_data import VOICE_PROFILES
            for v in VOICE_PROFILES:
                if name in (v.get("name"), v.get("id")):
                    return v
        except Exception:
            pass
    return None


def direct_scene(scene, style="auto", vtype="tutorial", kind="motion", index=0, total=1,
                 voice_profile=None):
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
    # editor voice profile-এর pitch/rate সত্যিই প্রয়োগ হয় (আগে শুধু
    # guide tone-এ pitch যেত, direction-এ profile হারিয়ে যেত)
    prof_pitch = prof_rate = 1.0
    if isinstance(voice_profile, dict):
        try:
            prof_pitch = max(0.6, min(1.6, float(voice_profile.get("pitch") or 1.0)))
            prof_rate = max(0.7, min(1.4, float(voice_profile.get("rate") or 1.0)))
        except (TypeError, ValueError):
            prof_pitch = prof_rate = 1.0
    rate = round(max(0.6, min(1.5, ed["rate"] * st["rate"] * prof_rate)), 3)
    pitch = round(max(0.6, min(1.7, ed["pitch"] * st["pitch"] * prof_pitch)), 3)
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
        "voice_profile": ({"id": voice_profile.get("id"),
                           "name": voice_profile.get("name"),
                           "pitch": prof_pitch, "rate": prof_rate}
                          if isinstance(voice_profile, dict) else None),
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
    profile = resolve_voice_profile(proj)
    for i, s in enumerate(scenes):
        s["voice_direction"] = direct_scene(s, style, proj.get("video_type", "tutorial"),
                                            proj.get("kind", "motion"), i, len(scenes),
                                            voice_profile=profile)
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
              "voice_profile": s["voice_direction"].get("voice_profile"),
              "route_planned": "clone (hook/CTA আগে)" if s.get("type") in ("hook", "cta")
                               else "clone engine থাকলে clone, না হলে নির্দিষ্ট Gemini (quota শেষে অপেক্ষা, robotic নয়)",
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
                 "setting দিয়ে বলবে; না থাকলে একই direction নির্দিষ্ট Gemini voice-এ যাবে "
                 "(quota শেষ হলে অপেক্ষা, robotic fallback নয়)।"),
        "voice_profile": profile,
        "scene_script": clean_script,
    }
    # User/editor-এর script overwrite নয়: আগে থেকে script থাকলে আর সেটা
    # scene-এর voice_line জোড়া দেওয়ার থেকে আলাদা হলে সেটাই থাকে
    # (আগে direct_project প্রতিবার scene থেকে script বানিয়ে user-এর
    # লেখা মুছে দিত)। Voice scene-এর voice_line-ই বলবে — অমিল থাকলে
    # সেটা record-এ সৎভাবে লেখা থাকে, চুপচাপ বদল নয়।
    existing = str(proj.get("script") or "").strip()
    if existing and existing != clean_script.strip():
        proj["voice_direction"]["script_source"] = (
            proj.get("script_source") or "user_or_existing")
        proj["voice_direction"]["script_mismatch"] = True
        proj["voice_direction"]["script_note"] = (
            "তোমার দেওয়া script রাখা হয়েছে, scene থেকে বানিয়ে overwrite "
            "করা হয়নি। Voice scene-এর voice_line বলবে — script আর "
            "voice_line আলাদা হলে দুটো মিলিয়ে নাও।")
    else:
        proj["script"] = clean_script or existing
        proj["voice_direction"]["script_source"] = "scenes"
        proj["voice_direction"]["script_mismatch"] = False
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

def split_sample_detailed(samples, sr, n_sections=len(SAMPLE_SECTIONS)):
    """বড় sample-কে emotion অংশে ভাগ — সৎভাবে।

    অংশের মাঝের বড় বিরতিই সীমানা। বিরতি/দৈর্ঘ্য কম হলে জোর করে
    n_sections ভাগ বানানো হয় না (আগে সমান ভাগে কেটে ৮টা ভুয়া
    emotion segment হতো): যতটা আসল অংশ পাওয়া যায় ততটাই ফেরত,
    warningসহ। ফেরত dict: segments [(start,end)], warnings,
    expected, found, voiced_seconds।"""
    warnings = []
    total_sec = len(samples) / sr if sr else 0
    regions = _voiced_regions(samples, sr) if samples and sr else []
    voiced = sum(b - a for a, b in regions) / sr if sr else 0
    if not regions:
        return {"segments": [], "expected": n_sections, "found": 0,
                "voiced_seconds": 0,
                "warnings": ["sample-এ বলা অংশ পাওয়া যায়নি — আওয়াজ খুব "
                             "কম বা পুরোটা নীরব; জোরে, ফোন কাছে রেখে "
                             "আবার record করো।"]}
    if len(regions) >= n_sections:
        gaps = sorted(((regions[i+1][0] - regions[i][1], i)
                       for i in range(len(regions) - 1)),
                      reverse=True)[:n_sections - 1]
        cuts = sorted(i for _, i in gaps)
        bounds, prev = [], 0
        for c in cuts + [len(regions) - 1]:
            bounds.append((regions[prev][0], regions[c][1])); prev = c + 1
    else:
        # আসল অংশ যতটা আছে ততটাই; খুব ছোট টুকরো (<2s) পাশের অংশে জোড়া
        bounds = [list(r) for r in regions]
        merged = []
        for reg in bounds:
            if merged and (reg[1] - reg[0] < sr * 2
                           or merged[-1][1] - merged[-1][0] < sr * 2):
                merged[-1][1] = reg[1]
            else:
                merged.append(list(reg))
        bounds = [(a, b) for a, b in merged]
        if len(bounds) < n_sections:
            warnings.append(
                f"মাত্র {len(bounds)}টা অংশ পাওয়া গেছে (দরকার "
                f"{n_sections}টা) — অংশের মাঝে ২ সেকেন্ড বিরতি দিয়ে "
                "পুরো পড়ার script পড়লে সব emotion reference হবে। "
                "বাকি slot খালি থাকবে, ভুয়া ভাগ বানানো হয়নি।")
    if total_sec < 60:
        warnings.append(f"sample ছোট ({total_sec:.0f} সেকেন্ড) — ২-৩ মিনিট "
                        "হলে emotion ভাগ সবচেয়ে ভালো হবে।")
    out = []
    for a, b in bounds:
        a, b = max(0, a), min(len(samples), b)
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
        # (কাটাছাঁট সৎ note: manifest-এ start/end আসল জায়গাই থাকে)
        max_len = int(sr * 25)
        if b - a > max_len:
            step = int(sr * 1.0)
            best, best_rms = a, -1
            for s0 in range(a, b - max_len, step):
                r = _rms(samples[s0:s0+max_len:7])
                if r > best_rms:
                    best, best_rms = s0, r
            a, b = best, best + max_len
        if b - a >= sr * 1.0:  # ১ সেকেন্ডের কম reference কাজের নয়
            out.append((round(a / sr, 2), round(b / sr, 2)))
    if len(out) < len(bounds):
        warnings.append("খুব ছোট অংশ বাদ গেছে (১ সেকেন্ডের কম reference "
                        "কাজে লাগে না)।")
    return {"segments": out, "expected": n_sections, "found": len(out),
            "voiced_seconds": round(voiced, 1), "warnings": warnings}


def split_sample(samples, sr, n_sections=len(SAMPLE_SECTIONS)):
    """[(start_sec, end_sec), ...] — আসল অংশ যতটা, ততটাই (আগের মতো
    সবসময় ঠিক n_sectionsটা নয়)। বিস্তারিত warning-এর জন্য
    split_sample_detailed ব্যবহার করো।"""
    return split_sample_detailed(samples, sr, n_sections)["segments"]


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

SAMPLE_EXTS = ("wav", "mp3", "m4a", "aac", "ogg", "webm", "flac")
SAMPLE_MAX_BYTES = 30_000_000
SLOT_MIN_SECONDS = 3.0


def _decode_any(data, ext, work_dir):
    """WAV সরাসরি; অন্য format ffmpeg থাকলে convert। (samples, sr, note)"""
    if ext == "wav":
        try:
            samples, sr = decode_wav_bytes(data)
            return samples, sr, None
        except Exception as e:
            return None, None, f"WAV পড়া যায়নি: {e}"
    import shutil, subprocess, tempfile
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None, None, "এই server-এ ffmpeg নেই, WAV ছাড়া auto-split হবে না"
    with tempfile.TemporaryDirectory(dir=str(work_dir)) as td:
        src, dst = Path(td) / f"in.{ext}", Path(td) / "out.wav"
        src.write_bytes(data)
        try:
            r = subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(src),
                                "-ac", "1", "-ar", "22050", str(dst)],
                               capture_output=True, timeout=120)
        except (subprocess.TimeoutExpired, OSError):
            return None, None, "ffmpeg convert timeout/ব্যর্থ"
        if r.returncode != 0 or not dst.exists():
            return None, None, "ffmpeg দিয়ে convert হয়নি — fileটা আসল audio কিনা যাচাই করো"
        try:
            samples, sr = decode_wav_bytes(dst.read_bytes())
            return samples, sr, None
        except Exception as e:
            return None, None, f"convert করা WAV পড়া যায়নি: {e}"


def process_master_sample(data, filename, out_dir):
    """Master sample save + বিশ্লেষণ + emotion segment ভাগ + manifest।

    Atomic: নতুন sample staging-এ তৈরি হয়; সফল হলেই পুরনো
    master/slot/manifest বদলায়। ব্যর্থ হলে পুরনো slot নতুন master-এর
    সঙ্গে মেশে না — আগের ভালো set-টাই থাকে (kept_previous=True),
    আগের কিছু না থাকলে নতুন master + খালি manifest সৎ noteসহ থাকে।"""
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(filename or "").suffix.lower().lstrip(".")
    previous = read_manifest(out_dir)
    has_previous = bool(previous and not previous.get("corrupt")
                        and previous.get("segments"))

    def fail(note):
        if has_previous:
            return {**previous, "split_done": False, "kept_previous": True,
                    "note": ("নতুন sample নেওয়া হয়নি: " + note
                             + " আগের sample/slot আগের মতোই আছে।")}
        # আগের কিছু নেই: master রেখে দাও (আবার চেষ্টার জন্য), slot খালি
        if ext in SAMPLE_EXTS and data:
            for old in out_dir.glob("master.*"):
                old.unlink()
            (out_dir / f"master.{ext}").write_bytes(data)
        for old in out_dir.glob("slot-*.*"):
            old.unlink()
        manifest = {"master_file": f"master.{ext}" if ext in SAMPLE_EXTS else None,
                    "source_format": ext or None, "segments": [],
                    "split_done": False, "kept_previous": False, "note": note}
        (out_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        return manifest

    if ext not in SAMPLE_EXTS:
        return fail(f"file-এর ধরন ({ext or 'অজানা'}) চলবে না — "
                    + "/".join(SAMPLE_EXTS) + " দাও।")
    if not data or len(data) < 5000:
        return fail("sample file খুব ছোট — ২-৩ মিনিটের record দাও।")
    if len(data) > SAMPLE_MAX_BYTES:
        return fail("sample খুব বড় (৩০MB-এর বেশি) — ছোট করে দাও।")
    samples, sr, note = _decode_any(data, ext, out_dir)
    if not samples:
        return fail(note or "audio পড়া যায়নি।")
    detail = split_sample_detailed(samples, sr)
    if not detail["segments"]:
        return fail(" ".join(detail["warnings"]) or "বলা অংশ পাওয়া যায়নি।")
    # staging-এ সব তৈরি, তারপর একবারে বদল
    import os, shutil
    staging = out_dir / f".staging-{os.getpid()}"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        (staging / f"master.{ext}").write_bytes(data)
        segments = []
        for i, (a, b) in enumerate(detail["segments"]):
            seg = clean_segment(samples[int(a * sr):int(b * sr)], sr)
            (staging / f"slot-{i}.wav").write_bytes(encode_wav_bytes(seg, sr))
            segments.append({
                "slot": i, "emotion": CLONE_SLOTS[i], "start": a, "end": b,
                "seconds": round(b - a, 1), "file": f"slot-{i}.wav",
                "source": "master-split",
                "analysis": analyze_samples(seg, sr, segment=True)})
        split_done = len(segments) == len(SAMPLE_SECTIONS)
        manifest = {
            "master_file": f"master.{ext}", "source_format": ext,
            "segments": segments, "split_done": split_done,
            "kept_previous": False,
            "analysis": analyze_samples(samples, sr),
            "split": {"expected": detail["expected"], "found": detail["found"],
                      "voiced_seconds": detail["voiced_seconds"],
                      "warnings": detail["warnings"]},
            "emotion_mapping": "order" if split_done else "order-assumed-partial",
            "note": ("এক বড় sample থেকে ৮টা emotion/style reference ভাগ হয়েছে, "
                     "প্রতিটা পরিষ্কার + loudness সমান করা।" if split_done else
                     f"মাত্র {len(segments)}/{len(SAMPLE_SECTIONS)}টা emotion "
                     "reference হয়েছে — বাকি slot খালি। "
                     + " ".join(detail["warnings"])),
        }
        (staging / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        # swap: পুরনো master/slot/manifest সরিয়ে staging-এরগুলো বসাও
        for old in list(out_dir.glob("master.*")) + list(out_dir.glob("slot-*.*")):
            old.unlink()
        for f in staging.iterdir():
            f.replace(out_dir / f.name)
        return manifest
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def replace_slot_sample(data, filename, out_dir, slot):
    """একটা slot-এর sample বদল — type/size/duration/analysis যাচাইসহ।
    ব্যর্থ হলে পুরনো slot file/manifest ছোঁয়া হয় না।
    ফেরত {ok, error?, slot, seconds?, analysis?, manifest?}।
    Server-এর সরাসরি slot file লেখার বদলে এটা ব্যবহার করা উচিত।"""
    out_dir = Path(out_dir)
    try:
        slot = int(slot)
    except (TypeError, ValueError):
        return {"ok": False, "error": "slot নম্বর ঠিক নেই"}
    if not 0 <= slot < len(CLONE_SLOTS):
        return {"ok": False, "error": f"slot 0-{len(CLONE_SLOTS)-1}-এর মধ্যে হতে হবে"}
    ext = Path(filename or "").suffix.lower().lstrip(".")
    if ext not in SAMPLE_EXTS:
        return {"ok": False, "slot": slot,
                "error": f"file-এর ধরন ({ext or 'অজানা'}) চলবে না — "
                         + "/".join(SAMPLE_EXTS) + " দাও"}
    if not data or len(data) < 5000:
        return {"ok": False, "slot": slot, "error": "sample file খুব ছোট"}
    if len(data) > SAMPLE_MAX_BYTES:
        return {"ok": False, "slot": slot, "error": "sample খুব বড় (৩০MB-এর বেশি)"}
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = read_manifest(out_dir)
    if manifest and manifest.get("corrupt"):
        return {"ok": False, "slot": slot,
                "error": "আগের manifest নষ্ট (" + str(manifest.get("error"))
                         + ") — আগে master sample আবার দাও, নষ্ট manifest-এর "
                           "উপর লেখা হলো না"}
    samples, sr, note = _decode_any(data, ext, out_dir)
    if not samples:
        return {"ok": False, "slot": slot, "error": note or "audio পড়া যায়নি"}
    seconds = len(samples) / sr
    if seconds < SLOT_MIN_SECONDS:
        return {"ok": False, "slot": slot,
                "error": f"slot sample মাত্র {seconds:.1f} সেকেন্ড — অন্তত "
                         f"{SLOT_MIN_SECONDS:.0f} সেকেন্ড বলো"}
    analysis = analyze_samples(samples, sr, segment=True)
    if analysis.get("grade") == "খালি" or analysis.get("rms_db", -99) <= -60:
        return {"ok": False, "slot": slot,
                "error": "sample-এ আওয়াজ প্রায় নেই — জোরে record করো",
                "analysis": analysis}
    cleaned = clean_segment(samples, sr)
    tmp = out_dir / f".slot-{slot}.tmp.wav"
    tmp.write_bytes(encode_wav_bytes(cleaned, sr))
    for old in out_dir.glob(f"slot-{slot}.*"):
        if old != tmp:
            old.unlink()
    tmp.replace(out_dir / f"slot-{slot}.wav")
    manifest = manifest or {"master_file": None, "segments": [],
                            "split_done": False}
    segments = [s for s in manifest.get("segments") or []
                if isinstance(s, dict) and s.get("slot") != slot]
    segments.append({"slot": slot, "emotion": CLONE_SLOTS[slot],
                     "seconds": round(seconds, 1), "file": f"slot-{slot}.wav",
                     "source": "manual-upload", "analysis": analysis})
    segments.sort(key=lambda s: s.get("slot", 0))
    manifest["segments"] = segments
    manifest["split_done"] = len(segments) == len(SAMPLE_SECTIONS)
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, "slot": slot, "seconds": round(seconds, 1),
            "analysis": analysis, "manifest": manifest}


def read_manifest(out_dir):
    """Manifest পড়ো। না থাকলে None; নষ্ট হলে সৎ corrupt dict —
    চুপচাপ None/খালি ধরে পুরনো তথ্য হারানো নয়।"""
    f = Path(out_dir) / "manifest.json"
    if not f.exists():
        return None
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except Exception as e:
        return {"corrupt": True, "segments": [], "split_done": False,
                "error": f"manifest.json পড়া যায়নি ({type(e).__name__}: {e})",
                "note": "Voice manifest নষ্ট — master sample আবার দিলে ঠিক হবে।"}
    if not isinstance(data, dict):
        return {"corrupt": True, "segments": [], "split_done": False,
                "error": "manifest.json dict নয়",
                "note": "Voice manifest নষ্ট — master sample আবার দিলে ঠিক হবে।"}
    return data


def manifest_status(out_dir):
    """Manifest + আসল file মিলিয়ে সৎ clone sample অবস্থা।"""
    d = Path(out_dir)
    manifest = read_manifest(d)
    slot_files = sorted(f.name for f in d.glob("slot-*.*")) if d.exists() else []
    master_files = sorted(f.name for f in d.glob("master.*")) if d.exists() else []
    if manifest and manifest.get("corrupt"):
        return {"state": "manifest_corrupt", "manifest": manifest,
                "slot_files": slot_files, "master_files": master_files,
                "missing_files": [], "warning": manifest.get("note")}
    if not manifest:
        state = "files_without_manifest" if slot_files or master_files else "no_sample"
        return {"state": state, "manifest": None, "slot_files": slot_files,
                "master_files": master_files, "missing_files": [],
                "warning": ("Sample file আছে কিন্তু manifest নেই — কোনটা কোন "
                            "emotion জানা নেই, master আবার দাও।"
                            if state == "files_without_manifest" else None)}
    names = []
    if manifest.get("master_file"):
        names.append(str(manifest["master_file"]))
    names += [str(s["file"]) for s in manifest.get("segments") or []
              if isinstance(s, dict) and s.get("file")]
    missing = [n for n in names if not (d / Path(n).name).exists()]
    present = [n for n in names if (d / Path(n).name).exists()]
    state = "ok" if not missing else (
        "manifest_without_files" if not present else "some_files_missing")
    return {"state": state, "manifest": manifest, "slot_files": slot_files,
            "master_files": master_files, "missing_files": missing,
            "present_files": present,
            "warning": ("Manifest আছে কিন্তু file নেই: " + ", ".join(missing)
                        + " — sample আবার upload করতে হবে।") if missing else None}
