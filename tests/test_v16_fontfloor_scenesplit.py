#!/usr/bin/env python3
"""v16 font floor + scene split: লেখা floor-এও বাক্সে না ধরলে font
আর ছোট নয়, scene ভাগ হয়। শব্দ হারায় না, যুক্তাক্ষর ভাঙে না,
seconds/speech_seconds যোগফল একই থাকে (audio sync অটুট)।"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
results = []
def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))

import builtin_render as br
from PIL import Image, ImageDraw
d = ImageDraw.Draw(Image.new("RGB", (8, 8)))

# ---------- floor সংখ্যা (540x960) ----------
check("floor: title 30 / subtitle 20 / sub 19 / kicker 18",
      (br.font_floor("title", 540), br.font_floor("subtitle", 540),
       br.font_floor("sub", 540), br.font_floor("kicker", 540))
      == (30, 20, 19, 18))
check("floor প্রস্থের অনুপাতে scale হয় (720 -> title 40)",
      br.font_floor("title", 720) == 40)

def chosen_sizes(parts):
    """প্রতি ভাগে প্রতি লেখার বাছাই করা font size + overflow।"""
    out = {}
    for p in parts:
        for k, s in br._text_specs(p, 540).items():
            f, _lines, ov = br.fit_text(d, s["text"], s["base"], s["max_w"],
                                        s["max_lines"], bold=s["bold"],
                                        min_size=s["floor"])
            out.setdefault(k, []).append((f.size, ov))
    return out

# ---------- খুব লম্বা বাক্য: scene ভাগ, font floor-এর নিচে নয় ----------
long_line = ("ক্ষত্রিয় স্ত্রী কৃষ্ণ যুক্তাক্ষর বাংলাদেশের সবচেয়ে বড় পরীক্ষা "
             "এখানেই হচ্ছে আজ এবং আগামীকাল আবার নতুন করে সবাই মিলে দেখবো "
             "কীভাবে এই ফ্রি টুল দিয়ে মোবাইল ফোনেই প্রফেশনাল মানের মোশন "
             "গ্রাফিক্স ভিডিও বানানো যায় একদম শুরু থেকে শেষ পর্যন্ত ধাপে ধাপে।")
scene = {"type": "step", "kicker": "এবার দেখুন",
         "title": "ফোনেই প্রফেশনাল ভিডিও বানানোর পুরো নিয়ম আজই শিখে নিন সহজে",
         "sub": "কোনো কম্পিউটার লাগবে না শুধু মোবাইল ফোন আর ইন্টারনেট থাকলেই চলবে",
         "voice_line": long_line, "seconds": 12.0, "speech_seconds": 10.5,
         "layout": "text-icon", "icon": "phone"}
parts = br.split_scene_for_readability(scene, "9:16")
check("লম্বা বাক্যে scene ভাগ হয়", len(parts) >= 2, f"parts={len(parts)}")
sizes = chosen_sizes(parts)
check("কোনো font floor-এর নিচে নামে না",
      all(size >= br.font_floor(k, 540)
          for k, vals in sizes.items() for size, _ov in vals),
      str(sizes))
check("ভাগের পর কোনো লেখা বাক্স ছাড়ায় না (overflow নেই)",
      all(not ov for vals in sizes.values() for _size, ov in vals),
      str(sizes))
check("সব শব্দ থাকে, ক্রম একই (যুক্তাক্ষর অক্ষত)",
      " ".join(p["voice_line"] for p in parts).split() == long_line.split())
check("seconds যোগফল হুবহু আগেরটা (audio sync)",
      abs(sum(p["seconds"] for p in parts) - 12.0) < 0.001,
      str([p["seconds"] for p in parts]))
check("speech_seconds যোগফল হুবহু আগেরটা",
      abs(sum(p["speech_seconds"] for p in parts) - 10.5) < 0.001,
      str([p["speech_seconds"] for p in parts]))
check("word_timings প্রতি ভাগে নিজের speech দৈর্ঘ্যে শেষ",
      all(p["word_timings"] and
          abs(p["word_timings"][-1]["end"] - p["speech_seconds"]) < 0.01
          for p in parts))
check("ছোট title প্রতি ভাগে একই থাকে (প্রসঙ্গ হারায় না)",
      all(p["title"] == scene["title"] for p in parts))

# ---------- শুধু title লম্বা: title ভাগ, voice repeat নয় ----------
long_title = " ".join(["বাংলাদেশের"] * 30)
scene2 = {"title": long_title, "voice_line": "ছোট কথা বলছি এখন",
          "seconds": 6.0, "speech_seconds": 5.0}
parts2 = br.split_scene_for_readability(scene2, "9:16")
check("লম্বা title-এ scene ভাগ হয়", len(parts2) >= 2,
      f"parts={len(parts2)}")
check("title-এর সব শব্দ থাকে",
      " ".join(p["title"] for p in parts2).split() == long_title.split())
check("voice শব্দ repeat হয় না, হারায়ও না",
      " ".join(p["voice_line"] for p in parts2).split()
      == scene2["voice_line"].split(),
      str([p["voice_line"] for p in parts2]))
sizes2 = chosen_sizes(parts2)
check("title font floor 30-এর নিচে নয়, overflow নেই",
      all(size >= 30 and not ov for size, ov in sizes2["title"]),
      str(sizes2["title"]))

# ---------- ছোট scene ভাগ হয় না ----------
short = {"title": "ছোট শিরোনাম", "voice_line": "ছোট কথা", "seconds": 3.0}
check("ছোট scene একটাই থাকে",
      len(br.split_scene_for_readability(short, "9:16")) == 1)

# ---------- fit_text সরাসরি: floor-এ থামে ----------
f, lines, ov = br.fit_text(d, long_line, 47, 440, max_lines=3,
                           min_size=br.font_floor("title", 540))
check("fit_text floor-এ থামে, নিচে নামে না, overflow সৎভাবে জানায়",
      f.size == 30 and ov and " ".join(lines).split() == long_line.split(),
      f"size={f.size} overflow={ov}")

# ---------- render pipeline: split render_mp4-এর ভিতরে চালু ----------
import inspect
check("render_mp4 split চালায়",
      "split_scenes_for_readability" in inspect.getsource(br.render_mp4))
check("আঁকার জায়গায় floor বসানো (title/subtitle/sub/kicker)",
      all(f'font_floor("{k}", W)' in inspect.getsource(br)
          for k in ("title", "subtitle", "sub", "kicker")))

# ---------- split ভাগের frame আঁকা যায় ----------
import motion_design as md
img = br._scene_frame(parts[0], 0, len(parts), "9:16", 1.0,
                      parts[0]["seconds"], 1.0, 12.0, md.TEMPLATES[0])
check("split ভাগের frame আঁকা যায় 540x960", img.size == (540, 960))

failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} pass")
sys.exit(1 if failed else 0)
