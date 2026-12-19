"""Built-in MP4 renderer (Pillow + ffmpeg) — v14 international motion edition।

App নিজে automatically চালায় (হাতে বানানো video নয়):
- ১০টা template/colour system (motion_design.py): dark neon, clean light,
  gradient bold, news red, documentary warm, cartoon bright, minimal white,
  purple tech, teal fresh, sunset promo — scene/script type অনুযায়ী app
  নিজে বাছে, পরপর একই template নয়; প্রতি template-এর নিজের background
  pattern (orbs/grid/diagonal/dots/waves/rings/stripes/confetti/minimal/news)
- ৪৪টা code-এ আঁকা vector icon (emoji font-এর ওপর নির্ভর নয়, live/local
  একই দেখায়), keyword অনুযায়ী voice_line থেকে auto-detect (server sync)
- kinetic typography: শব্দ একে একে pop/slide (overshoot easing), শেষ শব্দ
  highlight + draw-on underline, তারপর ধীর zoom
- icon badge pop/float/pulse/sway; layout বৈচিত্র্য (text/chart/phone/icon)
- subtitle karaoke: চলতি শব্দ highlight+বড়, voice sync ভাব
- scene transition slide/fade/zoom ঘুরিয়ে, 24fps মসৃণ
- নিচে dot indicator নেই, page/scene সংখ্যাও নেই; শুধু সরু progress bar

ffmpeg: system-এরটা, না হলে imageio-ffmpeg-এর bundled binary।

v17: render-এর আগে icon mismatch gate (motion_design.apply_icon_gate),
project-এর style (72 style / custom_style / colors) থেকে প্রতি scene-এর
template (style_to_template) — style বদলালে palette/pattern/layout
ঝোঁক/anim/transition সত্যিই বদলায়; সিদ্ধান্তের record
project["render_design"]-এ থাকে।"""
import base64, io, math, random, re, shutil, subprocess, sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))
import motion_design as md
import studio_data as sd  # v17: 72 style render-এ পৌঁছায়

SIZES = {"9:16": (540, 960), "16:9": (960, 540), "1:1": (720, 720), "4:5": (720, 900)}


def _ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _font(size, bold=True):
    from PIL import ImageFont
    name = "NotoSansBengali-Bold.ttf" if bold else "NotoSansBengali-Regular.ttf"
    for p in (BASE / "assets" / name,
              Path("/usr/share/fonts/truetype/noto") / name):
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()

def _latin_font(size):
    from PIL import ImageFont
    for p in (BASE / "assets" / "DejaVuSans-Bold.ttf",
              Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")):
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return _font(size)

def _runs(text):
    """Bangla / Latin আলাদা run — Bengali font-এ Latin glyph নেই (AI ভাঙা দেখাত)।"""
    runs, cur, cur_bn = [], "", None
    for ch in str(text):
        bn = ord(ch) >= 0x980 or ch in " ।,?!:;()-—"
        if cur_bn is None or bn == cur_bn:
            cur += ch; cur_bn = bn
        else:
            runs.append((cur, cur_bn)); cur, cur_bn = ch, bn
    if cur: runs.append((cur, cur_bn))
    return runs

def _text_w(draw, text, font):
    return sum(draw.textlength(t, font=font if bn else _latin_font(font.size))
               for t, bn in _runs(text))

def _draw_text(draw, xy, text, font, fill, stroke_width=0, stroke_fill=None):
    x, y = xy
    for t, bn in _runs(text):
        f = font if bn else _latin_font(font.size)
        draw.text((x, y), t, font=f, fill=fill,
                  stroke_width=stroke_width, stroke_fill=stroke_fill)
        x += draw.textlength(t, font=f)
    return x


def _wrap(draw, text, font, max_w):
    lines, cur = [], ""
    for word in str(text).split():
        trial = (cur + " " + word).strip()
        if _text_w(draw, trial, font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur); cur = word
    if cur:
        lines.append(cur)
    return lines


# ---------- v16 font floor: মোবাইলে পড়া যায় এমন সর্বনিম্ন মাপ ----------
# 540px চওড়া canvas-এর floor; অন্য size-এ প্রস্থের অনুপাতে scale হয়।
# Canvas ফোনের পুরো প্রস্থে (~360-400 CSS px) দেখালে 540-এর 20px ≈
# 13-15 CSS px — subtitle-এর জন্য এটাই পড়ার নিচের সীমা। এর নিচে font
# নামবে না; লেখা তাতেও বাক্সে না ধরলে scene ভাগ হবে (নিচে split)।
FONT_FLOORS_540 = {"title": 30, "subtitle": 20, "sub": 19, "kicker": 18}

def font_floor(kind, W=540):
    return max(12, int(round(FONT_FLOORS_540[kind] * W / 540.0)))


# ---------- v15 typography gate: raqm shaping + overflow auto-shrink ----------
def raqm_available():
    """libraqm থাকলে যুক্তাক্ষর/মাত্রা shaping ঠিক হয়। না থাকলে সৎভাবে
    False — তখন shaping নিখুঁত দাবি করা যাবে না।"""
    try:
        from PIL import features
        return bool(features.check("raqm"))
    except Exception:
        return False

def shaping_check(texts=("ক্ষত্রিয়", "স্ত্রী", "কৃষ্ণ", "বাংলাদেশ", "যুক্তাক্ষর")):
    """যুক্তাক্ষর shaped কিনা মাপো: shaped প্রস্থ অংশগুলোর যোগফলের চেয়ে
    কম হওয়ার কথা (ligature)। raqm না থাকলে pass=False, কারণসহ।"""
    from PIL import Image, ImageDraw
    d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    font = _font(48)
    details = {}
    for t in texts:
        whole = _text_w(d, t, font)
        parts = sum(_text_w(d, ch, font) for ch in t)
        details[t] = {"shaped_w": round(whole, 1), "parts_w": round(parts, 1),
                      "ligature": whole < parts}
    ok = raqm_available() and all(v["ligature"] for v in details.values())
    return {"pass": ok, "raqm": raqm_available(), "details": details,
            "note": ("raqm shaping চালু, যুক্তাক্ষর ligature হচ্ছে" if ok else
                     "raqm নেই/ shaping প্রমাণ হয়নি — typography নিখুঁত দাবি নয়")}

def fit_text(draw, text, base_size, max_w, max_lines, bold=True, min_size=20):
    """লেখা box-এ না ধরলে font ছোট করে wrap করো, কিন্তু min_size
    (font floor)-এর নিচে কখনো নয়; শব্দ কখনো কাটা নয়।
    ফেরত: (font, lines, overflow) — overflow True মানে floor-এও
    বাক্সে ধরেনি; তখন scene ভাগ করাই নিয়ম (split_scenes_for_readability),
    font আরও ছোট করা নয়।"""
    size = max(int(base_size), int(min_size))  # floor-এর নিচে শুরুও নয়
    while True:
        font = _font(size, bold=bold)
        lines = _wrap(draw, text, font, max_w)
        widest = max((_text_w(draw, ln, font) for ln in lines), default=0)
        if (len(lines) <= max_lines and widest <= max_w) or size <= min_size:
            return font, lines, not (len(lines) <= max_lines and widest <= max_w)
        size = max(min_size, int(size * 0.88))

def word_timings(text, duration, speech_seconds=None):
    """শব্দভিত্তিক caption timing: প্রতি শব্দের ওজন = অক্ষর সংখ্যা +
    বিরতি চিহ্নের pause; মোট speech সময়ে ভাগ। speech_seconds আসল
    voice-এর মাপা দৈর্ঘ্য হলে সেটাই সীমানা (scene-এর বাকি সময় বিরতি)।
    সৎ সীমা: এটা forced alignment নয় — Gemini TTS word timestamp দেয়
    না, free STT/alignment এই app-এ নেই; তবে আগের সমান-ভাগ অনুমানের
    চেয়ে আসল voice দৈর্ঘ্য + শব্দের ওজন মেনে চলে।"""
    words = str(text or "").split()
    if not words:
        return []
    dur = max(0.1, float(duration))
    speech = dur if speech_seconds is None else max(0.1, min(dur, float(speech_seconds)))
    weights = []
    for w in words:
        base = max(1.0, len(w.strip("।,.!?;:")))
        pause = 2.2 if w.endswith(("।", ".", "!", "?")) else 1.2 if w.endswith((",", ";", ":")) else 0.0
        weights.append(base + pause)
    total = sum(weights) or 1.0
    out, t = [], 0.0
    for w, wt in zip(words, weights):
        span = speech * wt / total
        out.append({"word": w, "start": round(t, 3), "end": round(t + span, 3)})
        t += span
    out[-1]["end"] = round(speech, 3)
    return out

def spoken_count(timings, t_in):
    """t_in মুহূর্তে কয়টা শব্দ বলা হয়ে গেছে (চলতি শব্দসহ)।"""
    n = 0
    for wt in timings or []:
        if t_in >= wt["start"]:
            n += 1
        else:
            break
    return n


# ---------- v16 scene split: floor-এও না ধরলে scene ভাগ, font নয় ----------
def _text_specs(scene, W, H=None):
    """_scene_frame-এর বাক্সগুলোর হুবহু মাপ — split-এর সিদ্ধান্ত আর
    আঁকার মাপ যেন কখনো আলাদা না হয়। Base মাপ প্রস্থ ও উচ্চতা দুটোতেই
    বাঁধা: 16:9-তে শুধু W ধরলে title 84px হয়ে frame ছাড়িয়ে যেত।"""
    H = H or int(W * 16 / 9)
    margin = int(W * 0.08)
    return {
        "title": {"text": str(scene.get("title") or ""),
                  "base": min(int(W * 0.088), int(H * 0.105)),
                  "max_w": W - 2 * margin,
                  "max_lines": 3, "floor": font_floor("title", W),
                  "bold": True},
        "sub": {"text": str(scene.get("sub") or ""),
                "base": min(max(19, W // 25), max(19, int(H * 0.045))),
                "max_w": W - 2 * margin,
                "max_lines": 2, "floor": font_floor("sub", W),
                "bold": False},
        "subtitle": {"text": str(scene.get("subtitle")
                                 or scene.get("voice_line") or ""),
                     "base": min(max(20, W // 24), max(20, int(H * 0.048))),
                     "max_w": W - 2 * margin - 28,
                     "max_lines": 3, "floor": font_floor("subtitle", W),
                     "bold": True},
        "kicker": {"text": _clean_kicker(scene),
                   "base": min(max(19, W // 24), max(19, int(H * 0.048))),
                   "max_w": W - 2 * margin - 40,
                   "max_lines": 1, "floor": font_floor("kicker", W),
                   "bold": True},
    }

def _fits_at_floor(draw, text, spec):
    """floor মাপে বাক্সে ধরে কিনা। একটানা এক শব্দ বাক্সের চেয়ে চওড়া
    হলে False — শব্দ/যুক্তাক্ষর মাঝখানে কাটা হবে না, সেটা আলাদা সীমা।"""
    if not str(text).strip():
        return True
    font = _font(spec["floor"], bold=spec["bold"])
    lines = _wrap(draw, text, font, spec["max_w"])
    return (len(lines) <= spec["max_lines"]
            and all(_text_w(draw, ln, font) <= spec["max_w"] for ln in lines))

def _greedy_chunks(draw, text, spec):
    """শব্দের সীমানায় ভাগ: যত শব্দ floor-এ বাক্সে ধরে তত এক chunk।
    শব্দ কখনো ভাঙে না, তাই যুক্তাক্ষরও অক্ষত।"""
    words = str(text or "").split()
    if not words:
        return [""]
    chunks, cur = [], []
    for w in words:
        trial = " ".join(cur + [w])
        if cur and not _fits_at_floor(draw, trial, spec):
            chunks.append(" ".join(cur)); cur = [w]
        else:
            cur.append(w)
    if cur:
        chunks.append(" ".join(cur))
    return chunks

def _balanced_chunks(text, parts):
    """শব্দগুলো parts ভাগে ওজন (দৈর্ঘ্য) মিলিয়ে ভাগ — voice timing-এর
    সঙ্গে তাল রাখতে। প্রতিটা ভাগে অন্তত এক শব্দ (parts <= শব্দসংখ্যা)।"""
    words = str(text or "").split()
    if parts <= 1 or not words:
        return [" ".join(words)] * max(1, parts) if not words else [" ".join(words)]
    parts = min(parts, len(words))
    weights = [max(1, len(w.strip("।,.!?;:"))) for w in words]
    total = float(sum(weights))
    chunks, cur, cur_w = [], [], 0.0
    for i, (w, wt) in enumerate(zip(words, weights)):
        left_parts = parts - len(chunks)
        left_words = len(words) - i
        if (cur and left_parts > 1 and left_words > left_parts - 1
                and cur_w + wt / 2 > total / parts):
            chunks.append(" ".join(cur)); cur, cur_w = [], 0.0
        cur.append(w); cur_w += wt
    if cur:
        chunks.append(" ".join(cur))
    while len(chunks) < parts:      # নিরাপত্তা: খালি ভাগ নয়, শেষটা ভাগ করো
        last = chunks[-1].split()
        if len(last) < 2:
            break
        chunks[-1] = " ".join(last[:-1]); chunks.append(last[-1])
    return chunks

def split_scene_for_readability(scene, size_key="9:16"):
    """এক scene -> এক বা একাধিক scene। নিয়ম:
    - কোনো লেখা font floor-এও বাক্সে না ধরলে scene ভাগ হয়; font
      floor-এর নিচে নামে না, শব্দ হারায় না, যুক্তাক্ষর ভাঙে না।
    - যে লেখা এক ভাগেই ধরে (যেমন ছোট title, লম্বা subtitle) সেটা
      প্রতি ভাগে একই থাকে — দর্শক প্রসঙ্গ হারায় না।
    - seconds আর speech_seconds শব্দের ওজনে ভাগ হয়, যোগফল হুবহু
      আগেরটাই — তৈরি audio-র সঙ্গে sync নষ্ট হয় না। word_timings
      প্রতি ভাগে নতুন করে (ভাগের শুরু থেকে) হিসাব হয়।
    - একটানা এক শব্দই বাক্সের চেয়ে চওড়া হলে ভাগে লাভ নেই; তখন
      scene একটাই থাকে, শব্দ কাটা হয় না (সৎ সীমা)।"""
    import copy
    from PIL import Image, ImageDraw
    W, _H = SIZES.get(size_key, (540, 960))
    draw = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    specs = _text_specs(scene, W, _H)
    greedy = {k: _greedy_chunks(draw, s["text"], s)
              for k, s in specs.items()}
    parts = max(len(v) for v in greedy.values())
    if parts <= 1:
        return [scene]
    # ভাগের লেখা: greedy ভাগই parts হলে সেটাই; এক ভাগে ধরলে repeat;
    # মাঝখানে হলে balanced। Balanced ভাগ floor-এ না ধরলে parts বাড়াও।
    while True:
        fields = {}
        ok = True
        for k, spec in specs.items():
            if len(greedy[k]) == parts:
                fields[k] = greedy[k]
            elif len(greedy[k]) == 1 and k != "subtitle":
                fields[k] = greedy[k] * parts
            else:
                fields[k] = _balanced_chunks(spec["text"], parts)
                if len(fields[k]) < parts:
                    # subtitle শব্দ repeat নয় (বলা কথা দুবার দেখাবে না);
                    # title/sub/kicker repeat হলে প্রসঙ্গ থাকে।
                    pad = "" if k == "subtitle" else fields[k][-1]
                    fields[k] += [pad] * (parts - len(fields[k]))
            if any(not _fits_at_floor(draw, c, spec) for c in fields[k]):
                # এক শব্দই বাক্স ছাড়ালে parts বাড়িয়ে লাভ নেই
                single = any(len(c.split()) == 1
                             and not _fits_at_floor(draw, c, spec)
                             for c in fields[k])
                if not single:
                    ok = False
        if ok or parts >= 64:
            break
        parts += 1
    # সময় ভাগ: subtitle/voice শব্দের ওজন, না থাকলে title, না হলে সমান
    timing_text = specs["subtitle"]["text"] or specs["title"]["text"]
    timing_chunks = (fields["subtitle"] if specs["subtitle"]["text"]
                     else fields["title"])
    weights = []
    for c in timing_chunks:
        wt = word_timings(c, 1.0)
        weights.append(sum(x["end"] - x["start"] for x in wt) or 1.0)
    if not timing_text.strip():
        weights = [1.0] * parts
    total_w = sum(weights) or 1.0
    seconds = float(scene.get("seconds", 5) or 5)
    speech = scene.get("speech_seconds")
    speech = seconds if speech is None else max(0.0, min(seconds, float(speech)))
    out, used_s, used_sp = [], 0.0, 0.0
    for i in range(parts):
        sub = copy.deepcopy(scene)
        if i == parts - 1:
            dur = round(seconds - used_s, 3)
            sp = round(speech - used_sp, 3)
        else:
            dur = round(seconds * weights[i] / total_w, 3)
            sp = round(speech * weights[i] / total_w, 3)
            used_s += dur; used_sp += sp
        sub["seconds"] = max(0.1, dur)
        sub["speech_seconds"] = max(0.0, min(sub["seconds"], sp))
        sub["title"] = fields["title"][i]
        sub["sub"] = fields["sub"][i]
        sub["kicker"] = fields["kicker"][i]
        # voice_line/subtitle: যে field-এ আসল লেখা ছিল সেটাই ভাগ হয়;
        # দুটোই থাকলে দুটোই একই ভাগ মেনে চলে (শব্দ হারায় না)।
        if str(scene.get("voice_line") or "").strip():
            vl = (fields["subtitle"] if not str(scene.get("subtitle") or "").strip()
                  else _balanced_chunks(scene["voice_line"], parts))
            sub["voice_line"] = vl[i] if i < len(vl) else ""
        if str(scene.get("subtitle") or "").strip():
            sub["subtitle"] = fields["subtitle"][i]
        caption = sub.get("subtitle") or sub.get("voice_line") or ""
        sub["word_timings"] = word_timings(caption, sub["seconds"],
                                           sub["speech_seconds"])
        sub["split_index"] = i
        sub["split_parts"] = parts
        out.append(sub)
    return out

def split_scenes_for_readability(scenes, size_key="9:16"):
    out = []
    for scene in scenes or []:
        out.extend(split_scene_for_readability(scene, size_key))
    return out


# ---------- easing ----------
def _clamp01(v):
    return max(0.0, min(1.0, v))

def _ease_out_cubic(p):
    p = _clamp01(p)
    return 1 - (1 - p) ** 3

def _ease_in_out(p):
    p = _clamp01(p)
    return p * p * (3 - 2 * p)

def _ease_out_back(p, s=1.9):
    """Pop overshoot — শব্দ/icon লাফ দিয়ে বসে।"""
    p = _clamp01(p)
    return 1 + (s + 1) * (p - 1) ** 3 + s * (p - 1) ** 2

def _lerp(a, b, p):
    return a + (b - a) * p

def _mix(c1, c2, p):
    return tuple(int(_lerp(c1[i], c2[i], p)) for i in range(3))


# ---------- background: template অনুযায়ী pattern + movement ----------
def _background(W, H, tpl, idx, elapsed):
    from PIL import Image, ImageDraw
    top, bot = tpl["bg_top"], tpl["bg_bottom"]
    accent, hl = tpl["accent"], tpl["highlight"]
    light = tpl["light"]
    img = Image.new("RGB", (W, H), top)
    d = ImageDraw.Draw(img, "RGBA")
    # animated vertical gradient (wave দিয়ে ধীরে নড়ে)
    for y in range(0, H, 3):
        f = y / H + 0.05 * math.sin(elapsed * 0.7 + y / H * 3.1)
        d.line([(0, y), (W, y)], fill=_mix(top, bot, _clamp01(f)), width=3)
    pat = tpl["pattern"]
    ink_a = 46 if light else 60
    if pat == "orbs":
        for k, (fx, fy, fr, sp, col) in enumerate((
                (0.78, 0.16, 0.42, 0.45, accent), (0.12, 0.78, 0.36, -0.32, hl))):
            cx = W * fx + W * 0.10 * math.sin(elapsed * sp + k * 2.1)
            cy = H * fy + H * 0.05 * math.cos(elapsed * sp * 1.3 + k)
            r = W * fr * (1 + 0.08 * math.sin(elapsed * 1.1 + k * 3))
            for rr, alpha in ((r, 26), (r * 0.66, 34), (r * 0.4, 44)):
                d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=col + (alpha,))
    elif pat == "grid":
        step = int(W / 9)
        off = int((elapsed * 14) % step)
        for x in range(-step + off, W + step, step):
            d.line([(x, 0), (x - int(H * 0.18), H)], fill=accent + (34,), width=2)
        for y in range(0, H, step):
            d.line([(0, y), (W, y)], fill=accent + (22,), width=2)
        cx, cy = W * 0.82, H * 0.14
        r = W * 0.30 * (1 + 0.07 * math.sin(elapsed * 1.2))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=hl + (30,))
    elif pat == "diagonal":
        off = int((elapsed * 46) % (W * 0.34))
        for k in range(-3, 7):
            x = k * W * 0.34 + off
            d.polygon([(x, 0), (x + W * 0.13, 0), (x - W * 0.22, H),
                       (x - W * 0.35, H)], fill=(255, 255, 255, 20))
    elif pat == "dots":
        step = int(W / 8)
        for gy in range(step, H, step):
            for gx in range(step // 2, W, step):
                ph = 0.5 + 0.5 * math.sin(elapsed * 1.6 + (gx + gy) / 90.0)
                r = 3 + 3.5 * ph
                d.ellipse([gx - r, gy - r, gx + r, gy + r], fill=accent + (ink_a,))
    elif pat == "waves":
        for k in range(4):
            base_y = H * (0.16 + k * 0.22)
            pts = [(x, base_y + 16 * math.sin(elapsed * 0.9 + x / 70.0 + k * 1.4))
                   for x in range(0, W + 24, 24)]
            d.line(pts, fill=accent + (52 - k * 8,), width=3)
    elif pat == "rings":
        cx, cy = W * 0.86, H * 0.12
        for k in range(5):
            r = W * (0.10 + k * 0.11) + 6 * math.sin(elapsed * 1.3 + k)
            d.ellipse([cx - r, cy - r, cx + r, cy + r],
                      outline=accent + (70 - k * 11,), width=3)
        cx, cy = W * 0.08, H * 0.86
        for k in range(4):
            r = W * (0.08 + k * 0.10) + 5 * math.cos(elapsed * 1.1 + k)
            d.ellipse([cx - r, cy - r, cx + r, cy + r],
                      outline=hl + (60 - k * 10,), width=3)
    elif pat == "stripes":
        off = int((elapsed * 30) % (W * 0.22))
        for k in range(-2, 8):
            x = k * W * 0.22 + off
            d.polygon([(x, H), (x + W * 0.09, H), (x + W * 0.30, 0),
                       (x + W * 0.21, 0)], fill=(255, 255, 255, 16))
        r = W * 0.34
        cx, cy = W * 0.5, H * 1.02
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=hl + (36,))
    elif pat == "confetti":
        rng = random.Random(700 + idx + int(tpl.get("pattern_seed") or 0))
        cols = [accent, hl, (255, 255, 255), (244, 114, 182)]
        for n in range(34):
            px = rng.random() * W
            speed = 22 + rng.random() * 42
            py = (rng.random() * H + elapsed * speed) % (H + 30) - 15
            sz = 5 + rng.random() * 8
            rot = elapsed * (1 + rng.random()) + n
            dx, dy = sz * math.cos(rot), sz * math.sin(rot)
            d.line([(px - dx, py - dy), (px + dx, py + dy)],
                   fill=cols[n % len(cols)] + (130,), width=4)
    elif pat == "news":
        # উপরে breaking band + ধীরে চলা slash
        d.rectangle([0, 0, W, int(H * 0.035)], fill=accent + (255,))
        off = int((elapsed * 60) % (W * 0.5))
        for k in range(-2, 5):
            x = k * W * 0.5 + off
            d.polygon([(x, 0), (x + W * 0.06, 0), (x - W * 0.30, H),
                       (x - W * 0.36, H)], fill=(255, 255, 255, 13))
    elif pat == "minimal":
        cx = W * 0.88 + 10 * math.sin(elapsed * 0.5)
        cy = H * 0.10 + 8 * math.cos(elapsed * 0.6)
        r = W * 0.26
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=accent + (36,), width=2)
        d.ellipse([cx - r * 0.6, cy - r * 0.6, cx + r * 0.6, cy + r * 0.6],
                  outline=accent + (26,), width=2)
    # rising particles (সব template-এ হালকা জীবন্ত ভাব; light-এ accent রঙে)
    rng = random.Random(1000 + idx + int(tpl.get("pattern_seed") or 0))
    pcol = accent if light else (255, 255, 255)
    for _ in range(20):
        px = rng.random() * W
        speed = 13 + rng.random() * 28
        py = H - ((rng.random() * H + elapsed * speed) % (H + 40))
        pr = 1.4 + rng.random() * 3.0
        tw = 0.45 + 0.55 * abs(math.sin(elapsed * (1 + rng.random()) + px))
        d.ellipse([px - pr, py - pr, px + pr, py + pr],
                  fill=pcol + (int((70 if light else 90) * tw),))
    # diagonal shine sweep — প্রতি ~3.5s একবার
    sweep = (elapsed % 3.5) / 3.5
    if sweep < 0.32:
        sx = _lerp(-W * 0.5, W * 1.5, sweep / 0.32)
        d.polygon([(sx, 0), (sx + W * 0.22, 0), (sx - W * 0.1, H),
                   (sx - W * 0.32, H)], fill=(255, 255, 255, 12 if light else 16))
    # vignette (নিচে — subtitle পড়া যায়; light template-এ হালকা)
    vmax = 46 if light else 118
    for y in range(int(H * 0.72), H, 3):
        a = int(vmax * (y - H * 0.72) / (H * 0.28))
        d.line([(0, y), (W, y)], fill=(0, 0, 0, a), width=3)
    return img


def _rr(d, box, radius, **kw):
    """rounded_rectangle — ছোট আকারে radius clamp (pop-in-এর শুরুতে crash নয়)।"""
    x0, y0, x1, y1 = box
    radius = max(0, min(int(radius), int((min(x1 - x0, y1 - y0) - 2) // 2)))
    if radius <= 0:
        d.rectangle(box, **kw)
    else:
        d.rounded_rectangle(box, radius=radius, **kw)


# ---------- ৪৫টা vector icon ----------
def _draw_icon(d, icon, cx, cy, r, ink, accent, badge_bg):
    """Badge-এর ভিতরে code-আঁকা icon। ink=প্রধান, accent=দ্বিতীয় রঙ।"""
    s = r * 0.62
    w = max(4, int(r * 0.15))          # মোটা রেখা
    w2 = max(3, int(r * 0.10))         # সরু রেখা
    if icon == "bolt":
        d.polygon([(cx + s * 0.25, cy - s), (cx - s * 0.55, cy + s * 0.15),
                   (cx - s * 0.05, cy + s * 0.15), (cx - s * 0.25, cy + s),
                   (cx + s * 0.55, cy - s * 0.15), (cx + s * 0.05, cy - s * 0.15)], fill=ink)
    elif icon == "star":
        pts = []
        for i in range(10):
            ang = -math.pi / 2 + i * math.pi / 5
            rr = s if i % 2 == 0 else s * 0.45
            pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
        d.polygon(pts, fill=ink)
    elif icon == "heart":
        d.ellipse([cx - s * 0.85, cy - s * 0.75, cx, cy + s * 0.1], fill=ink)
        d.ellipse([cx, cy - s * 0.75, cx + s * 0.85, cy + s * 0.1], fill=ink)
        d.polygon([(cx - s * 0.8, cy - s * 0.15), (cx + s * 0.8, cy - s * 0.15),
                   (cx, cy + s)], fill=ink)
    elif icon == "check":
        d.line([(cx - s * 0.8, cy), (cx - s * 0.25, cy + s * 0.6),
                (cx + s * 0.85, cy - s * 0.65)], fill=ink, width=w)
    elif icon == "play":
        d.polygon([(cx - s * 0.55, cy - s * 0.85), (cx - s * 0.55, cy + s * 0.85),
                   (cx + s * 0.85, cy)], fill=ink)
    elif icon == "bell":
        d.pieslice([cx - s * 0.8, cy - s, cx + s * 0.8, cy + s * 0.6], 180, 360, fill=ink)
        d.rectangle([cx - s * 0.8, cy - s * 0.2, cx + s * 0.8, cy + s * 0.55], fill=ink)
        d.ellipse([cx - s * 0.22, cy + s * 0.6, cx + s * 0.22, cy + s * 1.0], fill=accent)
    elif icon == "shield":
        d.polygon([(cx, cy - s), (cx + s * 0.8, cy - s * 0.6),
                   (cx + s * 0.8, cy + s * 0.25), (cx, cy + s),
                   (cx - s * 0.8, cy + s * 0.25), (cx - s * 0.8, cy - s * 0.6)], fill=ink)
        d.line([(cx - s * 0.38, cy), (cx - s * 0.1, cy + s * 0.34),
                (cx + s * 0.42, cy - s * 0.36)], fill=badge_bg, width=w2)
    elif icon == "gift":
        d.rectangle([cx - s * 0.8, cy - s * 0.25, cx + s * 0.8, cy + s * 0.9], fill=ink)
        d.rectangle([cx - s * 0.92, cy - s * 0.62, cx + s * 0.92, cy - s * 0.25], fill=ink)
        d.rectangle([cx - s * 0.14, cy - s * 0.62, cx + s * 0.14, cy + s * 0.9], fill=accent)
        d.ellipse([cx - s * 0.5, cy - s * 1.0, cx - s * 0.02, cy - s * 0.6], outline=ink, width=w2)
        d.ellipse([cx + s * 0.02, cy - s * 1.0, cx + s * 0.5, cy - s * 0.6], outline=ink, width=w2)
    elif icon == "phone":
        _rr(d, [cx - s * 0.5, cy - s, cx + s * 0.5, cy + s],
                            radius=int(s * 0.18), fill=ink)
        _rr(d, [cx - s * 0.36, cy - s * 0.78, cx + s * 0.36, cy + s * 0.62],
                            radius=int(s * 0.1), fill=accent)
        d.ellipse([cx - s * 0.09, cy + s * 0.72, cx + s * 0.09, cy + s * 0.9], fill=badge_bg)
    elif icon == "cart":
        d.polygon([(cx - s * 0.9, cy - s * 0.7), (cx - s * 0.6, cy - s * 0.7),
                   (cx - s * 0.35, cy + s * 0.45), (cx + s * 0.75, cy + s * 0.45),
                   (cx + s * 0.95, cy - s * 0.45), (cx - s * 0.45, cy - s * 0.45)], fill=ink)
        for wx in (-0.3, 0.62):
            d.ellipse([cx + s * wx - s * 0.16, cy + s * 0.6,
                       cx + s * wx + s * 0.16, cy + s * 0.92], fill=ink)
    elif icon == "money":
        _rr(d, [cx - s, cy - s * 0.62, cx + s, cy + s * 0.62],
                            radius=int(s * 0.14), fill=ink)
        d.ellipse([cx - s * 0.34, cy - s * 0.34, cx + s * 0.34, cy + s * 0.34], fill=accent)
        d.ellipse([cx - s * 0.85, cy - s * 0.2, cx - s * 0.55, cy + s * 0.2], fill=badge_bg)
        d.ellipse([cx + s * 0.55, cy - s * 0.2, cx + s * 0.85, cy + s * 0.2], fill=badge_bg)
    elif icon == "chart":
        d.line([(cx - s * 0.85, cy + s * 0.85), (cx + s * 0.9, cy + s * 0.85)], fill=ink, width=w2)
        for i, bh in enumerate((0.45, 0.8, 1.25)):
            x = cx - s * 0.72 + i * s * 0.55
            d.rectangle([x, cy + s * 0.85 - s * bh, x + s * 0.36, cy + s * 0.85],
                        fill=accent if i == 2 else ink)
        d.line([(cx - s * 0.7, cy - s * 0.1), (cx - s * 0.15, cy - s * 0.45),
                (cx + s * 0.55, cy - s * 0.85)], fill=ink, width=w2)
        d.polygon([(cx + s * 0.85, cy - s * 0.95), (cx + s * 0.38, cy - s * 0.9),
                   (cx + s * 0.72, cy - s * 0.55)], fill=ink)
    elif icon == "clock":
        d.ellipse([cx - s * 0.9, cy - s * 0.9, cx + s * 0.9, cy + s * 0.9],
                  outline=ink, width=w)
        d.line([(cx, cy), (cx, cy - s * 0.58)], fill=ink, width=w2)
        d.line([(cx, cy), (cx + s * 0.42, cy + s * 0.2)], fill=accent, width=w2)
        d.ellipse([cx - s * 0.1, cy - s * 0.1, cx + s * 0.1, cy + s * 0.1], fill=ink)
    elif icon == "warning":
        d.polygon([(cx, cy - s * 0.95), (cx + s * 0.95, cy + s * 0.8),
                   (cx - s * 0.95, cy + s * 0.8)], fill=ink)
        d.line([(cx, cy - s * 0.32), (cx, cy + s * 0.28)], fill=badge_bg, width=w)
        d.ellipse([cx - s * 0.1, cy + s * 0.44, cx + s * 0.1, cy + s * 0.64], fill=badge_bg)
    elif icon == "mic":
        _rr(d, [cx - s * 0.34, cy - s, cx + s * 0.34, cy + s * 0.25],
                            radius=int(s * 0.34), fill=ink)
        d.arc([cx - s * 0.66, cy - s * 0.45, cx + s * 0.66, cy + s * 0.62],
              0, 180, fill=ink, width=w2)
        d.line([(cx, cy + s * 0.62), (cx, cy + s * 0.92)], fill=ink, width=w2)
        d.line([(cx - s * 0.42, cy + s * 0.95), (cx + s * 0.42, cy + s * 0.95)],
               fill=ink, width=w2)
    elif icon == "camera":
        _rr(d, [cx - s, cy - s * 0.62, cx + s, cy + s * 0.72],
                            radius=int(s * 0.16), fill=ink)
        d.rectangle([cx - s * 0.34, cy - s * 0.88, cx + s * 0.34, cy - s * 0.6], fill=ink)
        d.ellipse([cx - s * 0.4, cy - s * 0.36, cx + s * 0.4, cy + s * 0.44], fill=badge_bg)
        d.ellipse([cx - s * 0.22, cy - s * 0.18, cx + s * 0.22, cy + s * 0.26], fill=accent)
        d.ellipse([cx + s * 0.62, cy - s * 0.44, cx + s * 0.8, cy - s * 0.26], fill=accent)
    elif icon == "globe":
        d.ellipse([cx - s * 0.9, cy - s * 0.9, cx + s * 0.9, cy + s * 0.9],
                  outline=ink, width=w2)
        d.ellipse([cx - s * 0.42, cy - s * 0.9, cx + s * 0.42, cy + s * 0.9],
                  outline=ink, width=w2)
        d.line([(cx - s * 0.9, cy), (cx + s * 0.9, cy)], fill=ink, width=w2)
        d.arc([cx - s * 0.9, cy - s * 1.15, cx + s * 0.9, cy - s * 0.1], 15, 165, fill=accent, width=w2)
        d.arc([cx - s * 0.9, cy + s * 0.1, cx + s * 0.9, cy + s * 1.15], 195, 345, fill=accent, width=w2)
    elif icon == "lock":
        _rr(d, [cx - s * 0.72, cy - s * 0.12, cx + s * 0.72, cy + s * 0.9],
                            radius=int(s * 0.14), fill=ink)
        d.arc([cx - s * 0.48, cy - s * 0.95, cx + s * 0.48, cy + s * 0.25],
              180, 360, fill=ink, width=w)
        d.ellipse([cx - s * 0.14, cy + s * 0.16, cx + s * 0.14, cy + s * 0.44], fill=accent)
        d.line([(cx, cy + s * 0.4), (cx, cy + s * 0.66)], fill=accent, width=w2)
    elif icon == "rocket":
        d.polygon([(cx, cy - s), (cx + s * 0.42, cy - s * 0.3), (cx + s * 0.42, cy + s * 0.45),
                   (cx - s * 0.42, cy + s * 0.45), (cx - s * 0.42, cy - s * 0.3)], fill=ink)
        d.ellipse([cx - s * 0.2, cy - s * 0.42, cx + s * 0.2, cy - s * 0.02], fill=accent)
        d.polygon([(cx - s * 0.42, cy + s * 0.1), (cx - s * 0.85, cy + s * 0.75),
                   (cx - s * 0.42, cy + s * 0.6)], fill=accent)
        d.polygon([(cx + s * 0.42, cy + s * 0.1), (cx + s * 0.85, cy + s * 0.75),
                   (cx + s * 0.42, cy + s * 0.6)], fill=accent)
        d.polygon([(cx - s * 0.24, cy + s * 0.55), (cx + s * 0.24, cy + s * 0.55),
                   (cx, cy + s * 1.05)], fill=accent)
    elif icon == "search":
        d.ellipse([cx - s * 0.85, cy - s * 0.85, cx + s * 0.35, cy + s * 0.35],
                  outline=ink, width=w)
        d.line([(cx + s * 0.28, cy + s * 0.28), (cx + s * 0.85, cy + s * 0.85)],
               fill=ink, width=w)
    elif icon == "download":
        d.line([(cx, cy - s * 0.9), (cx, cy + s * 0.3)], fill=ink, width=w)
        d.polygon([(cx - s * 0.42, cy - s * 0.05), (cx + s * 0.42, cy - s * 0.05),
                   (cx, cy + s * 0.5)], fill=ink)
        d.line([(cx - s * 0.8, cy + s * 0.55), (cx - s * 0.8, cy + s * 0.9),
                (cx + s * 0.8, cy + s * 0.9), (cx + s * 0.8, cy + s * 0.55)],
               fill=accent, width=w2)
    elif icon == "upload":
        d.line([(cx, cy + s * 0.35), (cx, cy - s * 0.45)], fill=ink, width=w)
        d.polygon([(cx - s * 0.42, cy - s * 0.35), (cx + s * 0.42, cy - s * 0.35),
                   (cx, cy - s * 0.95)], fill=ink)
        d.line([(cx - s * 0.8, cy + s * 0.55), (cx - s * 0.8, cy + s * 0.9),
                (cx + s * 0.8, cy + s * 0.9), (cx + s * 0.8, cy + s * 0.55)],
               fill=accent, width=w2)
    elif icon == "settings":
        for i in range(8):
            ang = i * math.pi / 4
            x1, y1 = cx + s * 0.62 * math.cos(ang), cy + s * 0.62 * math.sin(ang)
            x2, y2 = cx + s * 0.95 * math.cos(ang), cy + s * 0.95 * math.sin(ang)
            d.line([(x1, y1), (x2, y2)], fill=ink, width=w)
        d.ellipse([cx - s * 0.66, cy - s * 0.66, cx + s * 0.66, cy + s * 0.66], fill=ink)
        d.ellipse([cx - s * 0.3, cy - s * 0.3, cx + s * 0.3, cy + s * 0.3], fill=badge_bg)
    elif icon == "user":
        d.ellipse([cx - s * 0.38, cy - s * 0.92, cx + s * 0.38, cy - s * 0.16], fill=ink)
        d.pieslice([cx - s * 0.85, cy - s * 0.05, cx + s * 0.85, cy + s * 1.35],
                   180, 360, fill=accent)
    elif icon == "message":
        _rr(d, [cx - s * 0.95, cy - s * 0.75, cx + s * 0.95, cy + s * 0.5],
                            radius=int(s * 0.24), fill=ink)
        d.polygon([(cx - s * 0.45, cy + s * 0.45), (cx - s * 0.45, cy + s * 0.95),
                   (cx + s * 0.05, cy + s * 0.45)], fill=ink)
        for dx in (-0.45, 0.0, 0.45):
            d.ellipse([cx + s * dx - s * 0.11, cy - s * 0.24,
                       cx + s * dx + s * 0.11, cy - s * 0.02], fill=badge_bg)
    elif icon == "video":
        _rr(d, [cx - s, cy - s * 0.68, cx + s * 0.45, cy + s * 0.68],
                            radius=int(s * 0.16), fill=ink)
        d.polygon([(cx + s * 0.5, cy - s * 0.3), (cx + s, cy - s * 0.68),
                   (cx + s, cy + s * 0.68), (cx + s * 0.5, cy + s * 0.3)], fill=accent)
        d.polygon([(cx - s * 0.55, cy - s * 0.34), (cx - s * 0.55, cy + s * 0.34),
                   (cx + s * 0.05, cy)], fill=badge_bg)
    elif icon == "music":
        d.line([(cx + s * 0.35, cy - s * 0.9), (cx + s * 0.35, cy + s * 0.55)], fill=ink, width=w2)
        d.line([(cx + s * 0.85, cy - s * 0.75), (cx + s * 0.85, cy + s * 0.4)], fill=ink, width=w2)
        d.polygon([(cx + s * 0.3, cy - s * 0.95), (cx + s * 0.9, cy - s * 0.8),
                   (cx + s * 0.9, cy - s * 0.5), (cx + s * 0.3, cy - s * 0.65)], fill=accent)
        d.ellipse([cx - s * 0.28, cy + s * 0.38, cx + s * 0.38, cy + s * 0.85], fill=ink)
        d.ellipse([cx + s * 0.22, cy + s * 0.23, cx + s * 0.88, cy + s * 0.7], fill=ink)
    elif icon == "book":
        d.polygon([(cx, cy - s * 0.62), (cx - s * 0.85, cy - s * 0.85),
                   (cx - s * 0.85, cy + s * 0.72), (cx, cy + s * 0.5)], fill=ink)
        d.polygon([(cx, cy - s * 0.62), (cx + s * 0.85, cy - s * 0.85),
                   (cx + s * 0.85, cy + s * 0.72), (cx, cy + s * 0.5)], fill=accent)
        d.line([(cx, cy - s * 0.62), (cx, cy + s * 0.5)], fill=badge_bg, width=w2)
    elif icon == "idea":
        d.ellipse([cx - s * 0.58, cy - s * 0.95, cx + s * 0.58, cy + s * 0.22], fill=ink)
        d.rectangle([cx - s * 0.28, cy + s * 0.28, cx + s * 0.28, cy + s * 0.52], fill=accent)
        d.rectangle([cx - s * 0.2, cy + s * 0.62, cx + s * 0.2, cy + s * 0.82], fill=accent)
        for ang in (-2.6, -1.57, -0.55, 0.5, 2.65):
            x1 = cx + s * 0.78 * math.cos(ang); y1 = cy - s * 0.36 + s * 0.78 * math.sin(ang)
            x2 = cx + s * 1.02 * math.cos(ang); y2 = cy - s * 0.36 + s * 1.02 * math.sin(ang)
            d.line([(x1, y1), (x2, y2)], fill=accent, width=w2)
    elif icon == "trophy":
        d.polygon([(cx - s * 0.62, cy - s * 0.9), (cx + s * 0.62, cy - s * 0.9),
                   (cx + s * 0.45, cy + s * 0.1), (cx - s * 0.45, cy + s * 0.1)], fill=ink)
        d.arc([cx - s * 1.0, cy - s * 0.9, cx - s * 0.3, cy - s * 0.1], 90, 270, fill=ink, width=w2)
        d.arc([cx + s * 0.3, cy - s * 0.9, cx + s * 1.0, cy - s * 0.1], 270, 90, fill=ink, width=w2)
        d.rectangle([cx - s * 0.14, cy + s * 0.1, cx + s * 0.14, cy + s * 0.55], fill=accent)
        d.rectangle([cx - s * 0.48, cy + s * 0.58, cx + s * 0.48, cy + s * 0.85], fill=ink)
    elif icon == "target":
        for rr, col in ((0.92, ink), (0.66, badge_bg), (0.42, accent), (0.18, ink)):
            d.ellipse([cx - s * rr, cy - s * rr, cx + s * rr, cy + s * rr], fill=col)
    elif icon == "calendar":
        _rr(d, [cx - s * 0.85, cy - s * 0.72, cx + s * 0.85, cy + s * 0.85],
                            radius=int(s * 0.14), fill=ink)
        d.rectangle([cx - s * 0.85, cy - s * 0.72, cx + s * 0.85, cy - s * 0.28], fill=accent)
        for dx in (-0.45, 0.45):
            d.line([(cx + s * dx, cy - s * 0.95), (cx + s * dx, cy - s * 0.5)],
                   fill=ink, width=w2)
        for gy in (-0.02, 0.34):
            for gx in (-0.5, -0.17, 0.17, 0.5):
                d.ellipse([cx + s * gx - s * 0.07, cy + s * gy - s * 0.07,
                           cx + s * gx + s * 0.07, cy + s * gy + s * 0.07], fill=badge_bg)
    elif icon == "map":
        d.polygon([(cx - s * 0.95, cy - s * 0.55), (cx - s * 0.32, cy - s * 0.8),
                   (cx + s * 0.32, cy - s * 0.55), (cx + s * 0.95, cy - s * 0.8),
                   (cx + s * 0.95, cy + s * 0.55), (cx + s * 0.32, cy + s * 0.8),
                   (cx - s * 0.32, cy + s * 0.55), (cx - s * 0.95, cy + s * 0.8)], fill=ink)
        d.line([(cx - s * 0.32, cy - s * 0.8), (cx - s * 0.32, cy + s * 0.55)],
               fill=badge_bg, width=w2)
        d.line([(cx + s * 0.32, cy - s * 0.55), (cx + s * 0.32, cy + s * 0.8)],
               fill=badge_bg, width=w2)
        d.ellipse([cx - s * 0.2, cy - s * 0.45, cx + s * 0.2, cy - s * 0.05], fill=accent)
        d.polygon([(cx - s * 0.16, cy - s * 0.12), (cx + s * 0.16, cy - s * 0.12),
                   (cx, cy + s * 0.3)], fill=accent)
    elif icon == "cloud":
        d.ellipse([cx - s * 0.95, cy - s * 0.25, cx - s * 0.05, cy + s * 0.55], fill=ink)
        d.ellipse([cx - s * 0.5, cy - s * 0.72, cx + s * 0.42, cy + s * 0.4], fill=ink)
        d.ellipse([cx + s * 0.05, cy - s * 0.3, cx + s * 0.95, cy + s * 0.55], fill=ink)
        d.rectangle([cx - s * 0.8, cy + s * 0.15, cx + s * 0.8, cy + s * 0.58], fill=ink)
    elif icon == "wifi":
        for rr in (0.95, 0.68, 0.42):
            d.arc([cx - s * rr, cy - s * rr + s * 0.35, cx + s * rr, cy + s * rr + s * 0.35],
                  215, 325, fill=ink if rr > 0.5 else accent, width=w)
        d.ellipse([cx - s * 0.13, cy + s * 0.42, cx + s * 0.13, cy + s * 0.68], fill=ink)
    elif icon == "battery":
        _rr(d, [cx - s, cy - s * 0.48, cx + s * 0.78, cy + s * 0.48],
                            radius=int(s * 0.14), outline=ink, width=w2)
        d.rectangle([cx + s * 0.82, cy - s * 0.2, cx + s, cy + s * 0.2], fill=ink)
        _rr(d, [cx - s * 0.86, cy - s * 0.34, cx + s * 0.28, cy + s * 0.34],
                            radius=int(s * 0.08), fill=accent)
    elif icon == "thumbs":
        d.polygon([(cx - s * 0.15, cy + s * 0.85), (cx - s * 0.15, cy - s * 0.05),
                   (cx + s * 0.28, cy - s * 0.85), (cx + s * 0.62, cy - s * 0.8),
                   (cx + s * 0.42, cy - s * 0.18), (cx + s * 0.92, cy - s * 0.18),
                   (cx + s * 0.78, cy + s * 0.85)], fill=ink)
        d.rectangle([cx - s * 0.85, cy - s * 0.05, cx - s * 0.32, cy + s * 0.85], fill=accent)
    elif icon == "sun":
        for i in range(8):
            ang = i * math.pi / 4
            d.line([(cx + s * 0.62 * math.cos(ang), cy + s * 0.62 * math.sin(ang)),
                    (cx + s * 0.95 * math.cos(ang), cy + s * 0.95 * math.sin(ang))],
                   fill=accent, width=w2)
        d.ellipse([cx - s * 0.52, cy - s * 0.52, cx + s * 0.52, cy + s * 0.52], fill=ink)
    elif icon == "moon":
        d.ellipse([cx - s * 0.85, cy - s * 0.9, cx + s * 0.85, cy + s * 0.9], fill=ink)
        d.ellipse([cx - s * 0.25, cy - s * 1.02, cx + s * 1.15, cy + s * 0.62], fill=badge_bg)
        d.polygon([(cx + s * 0.55, cy - s * 0.75), (cx + s * 0.66, cy - s * 0.48),
                   (cx + s * 0.92, cy - s * 0.48), (cx + s * 0.7, cy - s * 0.3),
                   (cx + s * 0.8, cy - s * 0.05), (cx + s * 0.55, cy - s * 0.2),
                   (cx + s * 0.32, cy - s * 0.05), (cx + s * 0.42, cy - s * 0.3),
                   (cx + s * 0.2, cy - s * 0.48), (cx + s * 0.46, cy - s * 0.48)], fill=accent)
    elif icon == "fire":
        d.polygon([(cx, cy - s), (cx + s * 0.3, cy - s * 0.45), (cx + s * 0.72, cy - s * 0.55),
                   (cx + s * 0.78, cy + s * 0.25), (cx + s * 0.45, cy + s * 0.85),
                   (cx - s * 0.45, cy + s * 0.85), (cx - s * 0.78, cy + s * 0.25),
                   (cx - s * 0.55, cy - s * 0.35), (cx - s * 0.22, cy - s * 0.05)], fill=ink)
        d.polygon([(cx, cy - s * 0.18), (cx + s * 0.36, cy + s * 0.3),
                   (cx + s * 0.2, cy + s * 0.8), (cx - s * 0.2, cy + s * 0.8),
                   (cx - s * 0.36, cy + s * 0.3)], fill=accent)
    elif icon == "leaf":
        d.polygon([(cx + s * 0.85, cy - s * 0.9), (cx + s * 0.55, cy + s * 0.35),
                   (cx - s * 0.1, cy + s * 0.72), (cx - s * 0.72, cy + s * 0.6),
                   (cx - s * 0.55, cy - s * 0.25), (cx + s * 0.15, cy - s * 0.72)], fill=ink)
        d.line([(cx - s * 0.75, cy + s * 0.85), (cx + s * 0.72, cy - s * 0.78)],
               fill=badge_bg, width=w2)
    elif icon == "car":
        d.polygon([(cx - s, cy + s * 0.35), (cx - s * 0.85, cy - s * 0.12),
                   (cx - s * 0.45, cy - s * 0.2), (cx - s * 0.22, cy - s * 0.62),
                   (cx + s * 0.45, cy - s * 0.62), (cx + s * 0.72, cy - s * 0.18),
                   (cx + s, cy + s * 0.05), (cx + s, cy + s * 0.35)], fill=ink)
        d.polygon([(cx - s * 0.12, cy - s * 0.5), (cx + s * 0.36, cy - s * 0.5),
                   (cx + s * 0.55, cy - s * 0.2), (cx - s * 0.28, cy - s * 0.2)], fill=accent)
        for wx in (-0.58, 0.58):
            d.ellipse([cx + s * wx - s * 0.24, cy + s * 0.22,
                       cx + s * wx + s * 0.24, cy + s * 0.7], fill=ink)
            d.ellipse([cx + s * wx - s * 0.1, cy + s * 0.36,
                       cx + s * wx + s * 0.1, cy + s * 0.56], fill=badge_bg)
    elif icon == "home":
        d.polygon([(cx, cy - s * 0.95), (cx + s * 0.95, cy - s * 0.1),
                   (cx + s * 0.68, cy - s * 0.1), (cx + s * 0.68, cy + s * 0.85),
                   (cx - s * 0.68, cy + s * 0.85), (cx - s * 0.68, cy - s * 0.1),
                   (cx - s * 0.95, cy - s * 0.1)], fill=ink)
        d.rectangle([cx - s * 0.2, cy + s * 0.18, cx + s * 0.2, cy + s * 0.85], fill=accent)
    elif icon == "key":
        d.ellipse([cx - s * 0.95, cy - s * 0.55, cx - s * 0.1, cy + s * 0.3],
                  outline=ink, width=w)
        d.line([(cx - s * 0.18, cy - s * 0.02), (cx + s * 0.85, cy + s * 0.75)],
               fill=ink, width=w)
        d.line([(cx + s * 0.5, cy + s * 0.48), (cx + s * 0.82, cy + s * 0.3)],
               fill=accent, width=w2)
        d.line([(cx + s * 0.78, cy + s * 0.7), (cx + s * 1.0, cy + s * 0.42)],
               fill=accent, width=w2)
    elif icon == "doc":
        d.polygon([(cx - s * 0.62, cy - s * 0.95), (cx + s * 0.28, cy - s * 0.95),
                   (cx + s * 0.68, cy - s * 0.55), (cx + s * 0.68, cy + s * 0.95),
                   (cx - s * 0.62, cy + s * 0.95)], fill=ink)
        d.polygon([(cx + s * 0.28, cy - s * 0.95), (cx + s * 0.28, cy - s * 0.55),
                   (cx + s * 0.68, cy - s * 0.55)], fill=accent)
        for i, ly in enumerate((-0.25, 0.08, 0.41)):
            d.line([(cx - s * 0.38, cy + s * ly),
                    (cx + s * (0.42 if i < 2 else 0.15), cy + s * ly)],
                   fill=badge_bg, width=w2)
    else:  # অজানা icon হলেও খালি নয়
        d.ellipse([cx - s * 0.8, cy - s * 0.8, cx + s * 0.8, cy + s * 0.8], fill=ink)


def _icon_badge(img, d, scene, tpl, W, H, t_in, elapsed, layout, bias="center"):
    """Icon badge: pop-in, float, pulse ring, হালকা sway। layout অনুযায়ী সাজ।"""
    pop = _ease_out_back(t_in / 0.45)
    if pop <= 0.01 or layout == "text":
        return
    hl = tpl["highlight"]
    cx = W / 2 + 5 * math.sin(elapsed * 1.3)
    cy = H * (0.165 if bias == "top" else 0.205 if bias == "low" else 0.185) \
        + 7 * math.sin(elapsed * 1.6)
    r = W * 0.105 * pop
    if layout == "phone":
        pw, ph = W * 0.32, H * 0.26  # kicker chip-এর সঙ্গে overlap নয়
        _rr(d, [cx - pw / 2, cy - ph / 2, cx + pw / 2, cy + ph / 2],
                            radius=int(W * 0.045), outline=hl + (190,), width=4)
        _rr(d, [cx - pw / 2 + 8, cy - ph / 2 + 8, cx + pw / 2 - 8, cy + ph / 2 - 8],
                            radius=int(W * 0.035), fill=(0, 0, 0, 55) if not tpl["light"]
                            else (255, 255, 255, 90))
        d.ellipse([cx - 5, cy + ph / 2 - 22, cx + 5, cy + ph / 2 - 12], fill=hl + (220,))
    for k in range(2):
        ph = ((elapsed * 0.55 + k * 0.5) % 1.0)
        rr = r * (1.12 + ph * 0.75)
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                  outline=hl + (int(120 * (1 - ph)),), width=3)
    d.ellipse([cx - r, cy - r + 6, cx + r, cy + r + 6], fill=(0, 0, 0, 80))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=hl + (255,))
    d.ellipse([cx - r * 0.86, cy - r * 0.86, cx + r * 0.86, cy + r * 0.86],
              outline=(255, 255, 255, 160) if not tpl["light"] else (255, 255, 255, 200),
              width=3)
    icon = str(scene.get("icon") or "bolt")
    rec = scene.get("icon_gate") or {}
    if rec.get("icon") != icon:
        # render_mp4 gate চালিয়ে থাকলে তার সিদ্ধান্তই শেষ কথা; সরাসরি
        # frame আঁকা হলেও ভুল icon যাবে না (শেষ দেয়াল)।
        icon = md.icon_gate(scene)["icon"]
    _draw_icon(d, icon, cx, cy, r, tpl["badge_ink"], tpl["accent"], hl)


def _chart_bars(d, tpl, W, H, t_in, y_top):
    """layout=chart: animated bar chart (সংখ্যা দাবি নয়, শুধু visual)।"""
    margin = int(W * 0.14)
    gap = int(W * 0.04)
    bw = (W - 2 * margin - gap * 4) // 5  # শেষ bar ডান margin ছাড়াবে না
    base = y_top + int(H * 0.115)
    heights = (0.38, 0.58, 0.46, 0.82, 1.0)
    x = margin
    for i, hf in enumerate(heights):
        p = _ease_out_back((t_in - 0.35 - i * 0.13) / 0.5)
        bh = int(H * 0.105 * hf * max(0.0, p))
        col = tpl["highlight"] if i == len(heights) - 1 else tpl["accent"]
        if bh > 4:
            _rr(d, [x, base - bh, x + bw, base], radius=7, fill=col + (235,))
        x += bw + gap
    d.line([(margin - 8, base + 3), (W - margin + 8, base + 3)],
           fill=tpl["text"] + (170,), width=3)


# ---------- kinetic typography ----------
def _kinetic_title(d, title, tpl, W, H, t_in, dur, y_frac=0.335,
                   base_size=None, anim="pop"):
    margin = int(W * 0.08)
    base = int((base_size or int(W * 0.088)) * float(tpl.get("title_scale") or 1.0))
    # zoom (1.045x) + pop overshoot-এর জায়গা রেখে fit — নইলে পূর্ণ
    # প্রস্থের line zoom-এর সময় দুই পাশ ছাড়িয়ে যেত
    tf, lines, _overflow = fit_text(d, title, base,
                                    (W - 2 * margin) / 1.08, max_lines=3,
                                    min_size=font_floor("title", W))
    base_size = tf.size
    words = [ln.split() for ln in lines]
    total_words = sum(len(w) for w in words) or 1
    span = max(0.5, min(dur * 0.55, 0.16 * total_words + 0.35))
    zoom = 1 + 0.045 * _ease_out_cubic((t_in - span) / max(dur - span, 0.1))
    line_h = int(base_size * 1.28 * zoom)
    y0 = int(H * y_frac)
    hl_word = tpl["accent"] if tpl["highlight"] == tpl["text"] else tpl["highlight"]
    stroke = (255, 255, 255) if tpl["light"] else (0, 0, 0)
    wi = 0
    for li, line_words in enumerate(words):
        widths = [_text_w(d, w, tf) * zoom for w in line_words]
        gap = max(_text_w(d, " ", tf), tf.size * 0.30) * zoom
        line_w = sum(widths) + gap * max(0, len(line_words) - 1)
        x = (W - line_w) / 2
        y = y0 + li * line_h
        for w, ww in zip(line_words, widths):
            start = span * (wi / total_words)
            p = _clamp01((t_in - start) / 0.34)
            if p > 0:
                pop = _ease_out_back(p)
                ease = _ease_out_cubic(p)
                if anim == "slide":
                    size = max(10, int(base_size * zoom))
                    dx, dy = (1 - ease) * (90 if wi % 2 == 0 else -90), 0
                    alpha = int(255 * _clamp01(p * 1.6))
                elif anim == "fade":
                    size = max(10, int(base_size * zoom))
                    dx = dy = 0
                    alpha = int(255 * ease)
                elif anim == "type":
                    size = max(10, int(base_size * zoom))
                    dx = dy = 0
                    alpha = 255 if p > 0.12 else int(255 * p / 0.12)
                else:  # pop
                    size = max(10, int(base_size * zoom * (0.55 + 0.45 * pop)))
                    dy = (1 - ease) * 46
                    dx = (1 - ease) * (26 if wi % 2 == 0 else -26)
                    alpha = int(255 * _clamp01(p * 1.6))
                wf = _font(size)
                w_now = _text_w(d, w, wf)
                last = (wi == total_words - 1)
                col = hl_word if last else tpl["text"]
                _draw_text(d, (x + (ww - w_now) / 2 + dx, y + dy), w, wf,
                           col + (alpha,), stroke_width=2,
                           stroke_fill=stroke + (alpha,))
                if last and p > 0.55:
                    uw = ww * _ease_out_cubic((p - 0.55) / 0.45)
                    uy = y + int(base_size * zoom * 1.16)
                    d.rounded_rectangle([x, uy, x + uw, uy + 6], radius=3,
                                        fill=hl_word + (230,))
            x += ww + gap
            wi += 1
    return y0 + len(words) * line_h


def _clean_kicker(scene):
    """Kicker থেকে page/scene/ধাপের সংখ্যা সরাও; অর্থবহ লেখা না থাকলে
    scene type অনুযায়ী ছোট লেখা দাও। সংখ্যা কখনো দেখাবে না।"""
    import re
    k = str(scene.get("kicker") or "").strip()
    k = re.sub(r"[0-9০-৯]+(?:\s*/\s*[0-9০-৯]+)?", "", k)
    k = re.sub(r"(?i)\b(page|scene|step|part)\b", "", k)
    k = re.sub(r"(ধাপ|অধ্যায়|পৃষ্ঠা)\s*[·\-–—:]?", "", k)
    k = re.sub(r"\s+", " ", k).strip(" ·-–—:।")
    if k:
        return k  # কাটা নয়: লম্বা হলে scene split ভাগ করে দেবে
    return {"hook": "শুরু করা যাক", "warning": "সতর্ক থাকুন",
            "cta": "শেষ কথা", "step": "এবার দেখুন"}.get(
                str(scene.get("type") or ""), "দেখুন")


def _logo_overlay(project, W, H):
    """Editor-এর logo (text/image + corner) থেকে একবার overlay বানাও।
    Return (overlay_rgba, x, y, record) অথবা (None, 0, 0, record)।
    Image data URL decode না হলে text-এ fallback + সৎ warning record-এ;
    চুপচাপ logo বাদ নয়। নিচের corner subtitle বাক্সের উপরে বসে,
    যাতে logo লেখা ঢাকে না।"""
    from PIL import Image, ImageDraw
    logo = (project or {}).get("logo") or {}
    if not isinstance(logo, dict):
        return None, 0, 0, {"applied": False, "warning": "logo ঠিক আকারে নেই"}
    text = str(logo.get("text") or "").strip()[:100]
    image = str(logo.get("image") or "").strip()
    corner = logo.get("corner") if logo.get("corner") in (
        "top-right", "top-left", "bottom-right", "bottom-left") else "top-right"
    if not text and not image:
        return None, 0, 0, {"applied": False, "corner": corner}
    try:
        size = int(logo.get("size") or 64)
    except (TypeError, ValueError):
        size = 64
    size = max(16, min(256, size))
    scale = W / 540.0
    overlay, kind, warning = None, None, None
    if image:
        m = re.match(r"^data:image/(?:png|jpeg|webp|gif);base64,(.+)$",
                     image, re.S)
        if m:
            try:
                raw = base64.b64decode(m.group(1), validate=False)
                img = Image.open(io.BytesIO(raw)).convert("RGBA")
                target_h = max(24, min(int(size * scale),
                                       int(min(W, H) * 0.22)))
                ratio = target_h / max(1, img.height)
                target_w = max(1, int(img.width * ratio))
                if target_w > int(W * 0.45):
                    target_w = int(W * 0.45)
                    target_h = max(1, int(img.height * target_w
                                          / max(1, img.width)))
                overlay = img.resize((target_w, target_h), Image.LANCZOS)
                kind = "image"
            except Exception as e:
                warning = f"logo ছবি পড়া যায়নি ({type(e).__name__})"
        else:
            warning = "logo image data URL নয়"
    if overlay is None and text:
        font_size = max(14, min(64, int(size * 0.42 * scale)))
        font = _font(font_size)
        probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        while font_size > 13 and _text_w(probe, text, font) > W * 0.55:
            font_size = int(font_size * 0.9)
            font = _font(font_size)
        tw = int(_text_w(probe, text, font))
        pad_x, pad_y = int(14 * scale) + 4, int(8 * scale) + 3
        overlay = Image.new("RGBA", (tw + 2 * pad_x,
                                     font_size + 2 * pad_y + 4), (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay, "RGBA")
        d.rounded_rectangle([0, 0, overlay.width - 1, overlay.height - 1],
                            radius=min(16, overlay.height // 2),
                            fill=(0, 0, 0, 150))
        _draw_text(d, (pad_x, pad_y), text, font, (255, 255, 255, 255))
        kind = "text"
    if overlay is None:
        return None, 0, 0, {"applied": False, "corner": corner,
                            "warning": warning or "logo বানানো যায়নি"}
    margin = int(W * 0.035)
    x = margin if corner.endswith("left") else W - margin - overlay.width
    if corner.startswith("top"):
        y = int(H * 0.018)
    else:  # subtitle বাক্সের উপরে — লেখা ঢাকবে না
        y = max(margin, H - int(H * 0.22) - overlay.height)
    record = {"applied": True, "kind": kind, "corner": corner,
              "size_px": [overlay.width, overlay.height],
              "warning": warning}
    return overlay, x, y, record


def _scene_frame(scene, idx, total, size_key, t_in, dur, elapsed, total_dur, tpl,
                 logo=None):
    from PIL import Image, ImageDraw
    W, H = SIZES.get(size_key, (540, 960))
    img = _background(W, H, tpl, idx, elapsed).convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    margin = int(W * 0.08)
    hl = tpl["highlight"]
    layout = str(scene.get("layout") or "text-icon")
    bias = str(tpl.get("layout_bias") or "center")
    specs = _text_specs(scene, W, H)

    # kicker chip: বাঁ দিক থেকে slide-in। Page/scene সংখ্যা কখনো নয় —
    # kicker-এ সংখ্যা থাকলেও (ধাপ ১, 1/6) সরিয়ে অর্থবহ লেখা রাখা হয়।
    kicker = _clean_kicker(scene)
    kf, _klines, _kov = fit_text(d, kicker, specs["kicker"]["base"],
                                 specs["kicker"]["max_w"], max_lines=1,
                                 min_size=font_floor("kicker", W))
    kw = min(_text_w(d, kicker, kf) + 40, W - 2 * margin)  # chip frame-এর বাইরে নয়
    kp = _ease_out_back(t_in / 0.4)
    if bias == "side-chip":
        kx = (W - margin - kw) + (1 - kp) * (kw + margin)
    else:
        kx = margin - (1 - kp) * (kw + margin)
    ky = int(H * 0.055)
    d.rounded_rectangle([kx, ky, kx + kw, ky + kf.size + 20], radius=18, fill=hl)
    _draw_text(d, (kx + 20, ky + 7), kicker, kf, tpl["chip_ink"])
    # scene counter/page সংখ্যা নেই (Tahsan-এর নির্দেশ) — শুধু নিচে progress bar

    _icon_badge(img, d, scene, tpl, W, H, t_in, elapsed, layout, bias)

    title = str(scene.get("title") or "")
    y_frac = (0.30 if layout == "text" else
              0.315 if bias == "top" else 0.355 if bias == "low" else 0.335)
    y = _kinetic_title(d, title, tpl, W, H, t_in, dur, y_frac=y_frac,
                       base_size=specs["title"]["base"],
                       anim=str(tpl.get("anim") or "pop"))

    if layout == "chart":
        _chart_bars(d, tpl, W, H, t_in, y + 8)
        y += int(H * 0.135)

    # sub: fade + slide-up
    sub = str(scene.get("sub") or "")
    if sub:
        sp = _ease_out_cubic((t_in - 0.45) / 0.5)
        if sp > 0:
            sf, sub_lines, _sov = fit_text(d, sub, specs["sub"]["base"],
                                           specs["sub"]["max_w"], max_lines=2,
                                           bold=False, min_size=font_floor("sub", W))
            sy = y + 16 + (1 - sp) * 30
            for ln in sub_lines:
                _draw_text(d, ((W - _text_w(d, ln, sf)) / 2, sy), ln, sf,
                           tpl["sub"] + (int(235 * sp),))
                sy += int(sf.size * 1.32)

    # subtitle karaoke: চলতি শব্দ highlight + একটু বড়
    line = str(scene.get("subtitle") or scene.get("voice_line") or "")
    if line:
        # চলতি শব্দ 1.10x বড় হয় — তার জায়গা রেখে fit, বাক্স ছাড়াবে না
        bf, blines, _bov = fit_text(d, line, specs["subtitle"]["base"],
                                    specs["subtitle"]["max_w"] - 16, max_lines=3,
                                    min_size=font_floor("subtitle", W))
        timings = scene.get("word_timings") or word_timings(line, dur)
        spoken_now = spoken_count(timings, t_in)
        if len(blines) > 3:
            # শব্দ হারাবে না: চলতি শব্দের আশপাশের ৩ line-এর window
            upto, start_line = 0, 0
            for li, ln in enumerate(blines):
                upto += len(ln.split())
                if spoken_now <= upto:
                    start_line = max(0, min(li, len(blines) - 3)); break
            else:
                start_line = len(blines) - 3
            seen_before = sum(len(x.split()) for x in blines[:start_line])
            blines = blines[start_line:start_line + 3]
        else:
            seen_before = 0
        bh = len(blines) * int(bf.size * 1.34) + 30
        by = H - bh - int(H * 0.055)
        d.rounded_rectangle([margin, by, W - margin, by + bh], radius=16,
                            fill=tpl["subtitle_bg"])
        d.rounded_rectangle([margin, by, margin + 7, by + bh], radius=3, fill=hl)
        spoken = max(1, spoken_now)
        yy = by + 15
        seen = seen_before
        for ln in blines:
            ws = ln.split()
            widths = [_text_w(d, w, bf) for w in ws]
            gap = max(_text_w(d, " ", bf), bf.size * 0.30)
            x = (W - (sum(widths) + gap * max(0, len(ws) - 1))) / 2
            for w, ww in zip(ws, widths):
                seen += 1
                current = (seen == spoken)
                col = tpl["karaoke"] if seen <= spoken else tpl["subtitle_text"]
                if current:
                    big = _font(int(bf.size * 1.10))
                    bw_ = _text_w(d, w, big)
                    _draw_text(d, (x + (ww - bw_) / 2, yy - int(bf.size * 0.07)), w, big, col)
                else:
                    _draw_text(d, (x, yy), w, bf, col)
                x += ww + gap
            yy += int(bf.size * 1.34)

    # logo (editor-এর text/image, corner অনুযায়ী) — প্রতি frame-এ
    if logo and logo[0] is not None:
        img.alpha_composite(logo[0], (int(logo[1]), int(logo[2])))

    # progress bar: সরু, গোল মাথা, glow — dot নেই
    bar_y = H - 10
    track = (15, 23, 42, 60) if tpl["light"] else (255, 255, 255, 45)
    d.rounded_rectangle([0, bar_y, W, H], radius=5, fill=track)
    pw = int(W * _clamp01(elapsed / max(total_dur, 0.1)))
    if pw > 4:
        d.rounded_rectangle([0, bar_y, pw, H], radius=5, fill=hl)
        d.ellipse([pw - 7, bar_y - 3, pw + 7, H + 3],
                  fill=(255, 255, 255, 235) if not tpl["light"] else hl + (255,))
    return img.convert("RGB")


def _transition(prev, cur, p, W, H, kind=0):
    """Scene বদল ঘুরিয়ে: 0=slide+fade, 1=fade, 2=zoom+fade।"""
    from PIL import Image
    p = _ease_in_out(p)
    if kind == 1:
        return Image.blend(prev, cur, p)
    if kind == 2:
        scale = _lerp(1.09, 1.0, p)
        nw, nh = int(W * scale), int(H * scale)
        big = cur.resize((nw, nh), Image.BILINEAR)
        x0, y0 = (nw - W) // 2, (nh - H) // 2
        zoomed = big.crop((x0, y0, x0 + W, y0 + H))
        return Image.blend(prev, zoomed, p)
    out = Image.blend(prev, cur, p)
    shift = int((1 - p) * W * 0.16)
    if shift > 0:
        out.paste(cur.crop((0, 0, W - shift, H)), (shift, 0))
    return out


def _project_style(project):
    """Project থেকে render style: custom_style/style_def dict (server
    custom style save থেকে পাঠাবে) > 72 style-এর id > project colors।
    ফেরত (style|None, source|None, warning|None) — custom id আছে কিন্তু
    data আসেনি হলে warning, নীরবে অন্য look নয়।"""
    for key in ("custom_style", "style_def"):
        val = project.get(key)
        if isinstance(val, dict) and (val.get("bg") or val.get("accent")
                                      or val.get("name")):
            return dict(val), key, None
    sid = str(project.get("style") or "")
    found = sd.style_by_id(sid)
    if found:
        return dict(found), "studio_data:72", None
    colors = project.get("colors")
    if isinstance(colors, dict) and any(colors.get(k) for k in
                                        ("bg", "bg2", "text", "accent")):
        style = {"id": sid or "custom-colors",
                 "name": project.get("style_name") or sid or "Custom colors",
                 "category": project.get("style_category") or "",
                 "font": project.get("style_font") or "",
                 "anim": project.get("style_anim") or "",
                 "transition": project.get("style_transition") or "",
                 **{k: colors.get(k) for k in ("bg", "bg2", "text", "accent")}}
        warn = (f"custom style {sid}-এর পুরো data render-এ আসেনি, "
                "project colors দিয়ে render হচ্ছে"
                if sid.startswith("custom-") else None)
        return style, "project.colors", warn
    if sid:
        return None, None, (f"style {sid!r} render-এ পৌঁছায়নি "
                            "(custom style data নেই) — base template দিয়ে render")
    return None, None, None


def render_mp4(project, audio_file, out_mp4, fps=24):
    """Scene + mixed audio -> MP4। সফল হলে Path, না হলে exception (সৎ)।"""
    exe = _ffmpeg()
    if not exe:
        raise RuntimeError("ffmpeg নেই (system/imageio-ffmpeg কোনোটাই নয়)")
    scenes = project.get("scenes") or []
    if not scenes:
        raise RuntimeError("scene নেই")
    fps = int(fps) if str(fps).isdigit() and 12 <= int(fps) <= 60 else 24
    size_key = project.get("size", "9:16")
    # v17: ভুল icon render হবে না — split-এর আগে gate (ভাগগুলো সঠিক
    # icon-ই পায়), সিদ্ধান্তের record project-এ থাকে।
    icon_records = md.apply_icon_gate(scenes)
    # v16: font floor-এও লেখা না ধরলে scene ভাগ (মোট সময় একই থাকে,
    # তাই তৈরি audio sync অটুট); font floor-এর নিচে নামে না।
    scenes = split_scenes_for_readability(scenes, size_key)
    W, H = SIZES.get(size_key, (540, 960))
    def _dur(s):
        try:
            return max(0.1, float(s.get("seconds", 5)))
        except (TypeError, ValueError):
            return 5.0
    total_dur = sum(_dur(s) for s in scenes)
    # template: scene-এ থাকলে সেটা, না হলে app নিজে বাছে (পরপর একই নয়)
    tpl_ids = md.choose_templates(scenes, project.get("video_type", "tutorial"),
                                  project.get("kind", "motion"),
                                  project.get("topic", ""))
    # v17: style থাকলে প্রতি scene-এর template style-এর রং/pattern দিয়ে;
    # না থাকলে আগের 10 template-ই (আচরণ বদলায় না)।
    style, style_source, style_warning = _project_style(project)
    if style:
        templates = md.style_templates_for_scenes(style, tpl_ids)
    else:
        templates = [md.template_by_id(t) or md.TEMPLATES[0] for t in tpl_ids]
    logo_overlay = _logo_overlay(project, W, H)
    project["render_design"] = {
        "logo": logo_overlay[3],
        "icon_gate": icon_records,
        "style": {"id": (style or {}).get("id"), "name": (style or {}).get("name"),
                  "source": style_source, "warning": style_warning,
                  "font_name": templates[0].get("font_name") if style else None,
                  "font_applied": False if style else None,
                  "layout_bias": templates[0].get("layout_bias") if style else None,
                  "anim": templates[0].get("anim") if style else None,
                  "transition": templates[0].get("transition") if style else None},
        "templates": [{"id": t["id"], "base_template": t.get("base_template", t["id"]),
                       "pattern": t["pattern"],
                       "bg_top": md.color_hex(t["bg_top"]),
                       "bg_bottom": md.color_hex(t["bg_bottom"]),
                       "accent": md.color_hex(t["accent"]),
                       "highlight": md.color_hex(t["highlight"]),
                       "fixes": t.get("fixes", [])} for t in templates],
        "contrast": md.contrast_report(templates),
    }
    cmd = [exe, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(fps), "-i", "-"]
    if audio_file and Path(audio_file).exists():
        cmd += ["-i", str(audio_file), "-map", "0:v", "-map", "1:a",
                "-c:a", "aac", "-b:a", "128k", "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast",
            "-crf", "23", "-movflags", "+faststart", str(out_mp4)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    elapsed = 0.0
    prev_last = None
    trans = 0.38
    try:
        for idx, scene in enumerate(scenes):
            dur = _dur(scene)
            frames = max(1, int(round(dur * fps)))
            tpl = templates[idx]
            for f in range(frames):
                t_in = f / fps
                img = _scene_frame(scene, idx, len(scenes), size_key,
                                   t_in, dur, elapsed + t_in, total_dur, tpl,
                                   logo=logo_overlay)
                if prev_last is not None and t_in < trans:
                    kind = {"fade": 1, "zoom": 2}.get(
                        tpl.get("transition"), 0) if style else idx % 3
                    img = _transition(prev_last, img, t_in / trans, W, H, kind)
                proc.stdin.write(img.tobytes())
                if f == frames - 1:
                    prev_last = img
            elapsed += dur
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode("utf-8", "ignore")[-500:]
    if proc.wait() != 0 or not Path(out_mp4).exists():
        raise RuntimeError(f"builtin render ব্যর্থ: {err}")
    return Path(out_mp4)
