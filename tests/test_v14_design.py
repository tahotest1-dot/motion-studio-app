#!/usr/bin/env python3
"""v14 test — ১০ template, ৪৫ icon, auto-detect, মিথ্যা দাবির gate, render frame।"""
import json, os, sys, tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
os.environ.setdefault("MOTION_DATA", str(Path(tempfile.mkdtemp()) / "store.json"))
import motion_design as md
import builtin_render as br
import server

results = []
def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))

check("১০টা template", len(md.TEMPLATES) == 10, ", ".join(md.TEMPLATE_IDS))
check("৪০+ icon", len(md.ICON_NAMES) >= 40, str(len(md.ICON_NAMES)))
check("সব icon-এর keyword আছে",
      all(any(ic == name for ic, _ in md.ICON_KEYWORDS) or name == "bolt"
          for name in md.ICON_NAMES))
for text, want in [("টাকা আয় করুন", "money"), ("বাংলা ভয়েস বানান", "mic"),
                   ("সতর্ক থাকুন", "warning"), ("ডাউনলোড করুন", "download"),
                   ("subscribe করে বেল বাজান", "bell"), ("ফোনে অ্যাপ খুলুন", "phone"),
                   ("ভিউ বাড়বে", "chart"), ("গল্প পড়ুন", "book")]:
    check(f"icon detect: {text} -> {want}", md.detect_icon(text) == want,
          md.detect_icon(text))

scenes = [{"type": t, "title": "AI ভিডিও", "voice_line": "x"}
          for t in ["hook", "step", "step", "point", "warning", "cta"]]
tpls = md.choose_templates(scenes, "tutorial", "motion", "Gemini AI ভিডিও")
check("পরপর একই template নয়", all(tpls[i] != tpls[i-1] for i in range(1, len(tpls))),
      str(tpls))
check("warning scene-এ news-red", tpls[4] == "news-red", tpls[4])
many = md.choose_templates([{"type": "point", "title": "x", "voice_line": "y"}] * 10,
                           "tutorial", "motion", "AI টুল")
check("১০ scene-এ অন্তত ৪ template বৈচিত্র্য", len(set(many)) >= 4, str(many))

clean, hits = md.sanitize_claims("১০০% ফ্রি, ওয়াটারমার্ক নাই, unlimited, শূন্য টাকায় সব!")
check("মিথ্যা দাবি বদলায়", hits and "১০০%" not in clean and "unlimited" not in clean
      and "ওয়াটারমার্ক নাই" not in clean, clean)

raw = json.dumps({"script": "x", "scenes": [
    {"type": "hook", "kicker": "থামুন", "title": "১০০% ফ্রি AI ভিডিও",
     "sub": "ওয়াটারমার্ক ছাড়া", "seconds": 3.5, "layout": "text-icon",
     "icon": "bolt", "template": "dark-neon", "emotion": "উৎসাহী",
     "voice_line": "১০০% ফ্রি unlimited ভিডিও বানান!"},
    {"type": "step", "kicker": "ধাপ ১", "title": "ফোনে অ্যাপ খুলুন",
     "sub": "সেটিং ঠিক করুন", "seconds": 3.5, "layout": "text-icon",
     "icon": "phone", "template": "dark-neon", "emotion": "বন্ধুসুলভ",
     "voice_line": "ফোনে অ্যাপ খুলে সেটিং ঠিক করুন।"},
    {"type": "cta", "kicker": "শেষ", "title": "subscribe করুন", "sub": "বেল বাজান",
     "seconds": 3.5, "layout": "text-icon", "icon": "bell",
     "template": "sunset-promo", "emotion": "হাসিখুশি CTA",
     "voice_line": "subscribe করে বেল বাজান।"}]}, ensure_ascii=False)
_, parsed = server.parse_ai_scenes(raw)
scenes = server.expand_to_duration(parsed, "Gemini AI ভিডিও", 24, "উৎসাহী",
                                   "tutorial", "motion")
check("AI draft-এর মিথ্যা দাবি scene-এ নেই",
      all("১০০%" not in s["voice_line"] and "unlimited" not in s["voice_line"]
          for s in scenes))
check("warning scene + সৎ limit লাইন বাধ্যতামূলক",
      any(s["type"] == "warning" and md.has_honest_limit(s["voice_line"])
          for s in scenes))
check("সব scene-এ template+icon, পরপর একই নয়",
      all(s.get("template") in md.TEMPLATE_IDS and s.get("icon") in md.ICON_NAMES
          for s in scenes)
      and all(scenes[i]["template"] != scenes[i-1]["template"]
              and scenes[i]["icon"] != scenes[i-1]["icon"]
              for i in range(1, len(scenes))),
      str([(s["icon"], s["template"]) for s in scenes]))
check("prompt-এ design নিয়ম আছে", "dark-neon" in server.AI_PROMPT.format(
    topic="x", kind="motion", vtype="tutorial", emotion="উৎসাহী", seconds=30,
    instructions="", design_rules=md.DESIGN_PROMPT_RULES))

from PIL import Image, ImageDraw
img = Image.new("RGBA", (300, 300)); d = ImageDraw.Draw(img, "RGBA")
ok = True
for name in md.ICON_NAMES:
    r = 1.0
    while r < 60:
        try:
            br._draw_icon(d, name, 150, 150, r, (0, 0, 0), (255, 0, 0), (250, 204, 21))
        except Exception:
            ok = False; break
        r += 1.7
check("সব icon সব আকারে আঁকা যায় (pop-in crash নয়)", ok)
frame_ok = True
for i, tpl in enumerate(md.TEMPLATES):
    try:
        f = br._scene_frame(scenes[0], i, len(scenes), "9:16", 1.2, 4, 1.2, 24, tpl)
        frame_ok = frame_ok and f.size == (540, 960)
    except Exception as e:
        frame_ok = False; print("frame fail", tpl["id"], e)
check("১০ template-এরই frame render হয়", frame_ok)

check("kicker-এ page/scene সংখ্যা নেই",
      br._clean_kicker({"kicker": "ধাপ ১"}) == "এবার দেখুন"
      or "১" not in br._clean_kicker({"kicker": "ধাপ ১"}))
check("counter আকারের kicker সরানো হয়",
      "/" not in br._clean_kicker({"kicker": "1/6", "type": "hook"})
      and br._clean_kicker({"kicker": "অধ্যায় ২ · ধাপ ৩", "type": "warning"})
      == "সতর্ক থাকুন")
import inspect
check("renderer-এ scene counter chip নেই",
      "{idx+1}/{total}" not in inspect.getsource(br._scene_frame))

failed = [n for n, okk in results if not okk]
print(f"\nমোট {len(results)} test, pass {len(results)-len(failed)}, fail {len(failed)}")
sys.exit(1 if failed else 0)
