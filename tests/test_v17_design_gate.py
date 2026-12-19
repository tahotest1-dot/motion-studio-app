#!/usr/bin/env python3
"""v17 design gate: topic-icon mismatch rejection, custom style render
template, 72 style-এর সত্যিকারের আলাদা প্রভাব (গুনে প্রমাণ), contrast।"""
import sys, tempfile
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
results = []
def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))

import motion_design as md
import builtin_render as br
import studio_data as sd
import quality

# ---------- ১. icon mismatch gate ----------
def gate(title, voice, icon, stype="point", **kw):
    return md.icon_gate({"type": stype, "title": title,
                         "voice_line": voice, "icon": icon, **kw})

r = gate("টাকা আয় করুন", "ফোনে টাকা আয় করুন", "car")
check("টাকার scene-এ car icon বাদ, money বসে",
      r["icon"] == "money" and r["verdict"] == "replaced_mismatch", str(r))
r = gate("ছবি বানান", "AI দিয়ে ছবি বানান", "money")
check("ছবির scene-এ money বাদ, camera বসে", r["icon"] == "camera", str(r))
r = gate("সাবধান", "ফ্রি প্ল্যানে limit আছে", "star", stype="warning")
check("warning scene-এ warning icon বাধ্যতামূলক",
      r["icon"] == "warning" and r["verdict"] == "warning_override")
r = gate("ভিডিও বানান", "ফোনে ভিডিও বানান", "phone")
check("দুই বিষয়ই থাকলে বাছাই করা নির্দিষ্ট icon থাকে",
      r["icon"] == "phone" and r["verdict"] == "keep", str(r))
r = gate("টাকা আয়", "দ্রুত টাকা আয় করুন", "bolt")
check("শুধু 'দ্রুত' প্রমাণে টাকার scene-এ bolt থাকে না", r["icon"] == "money")
r = gate("কিছু কথা", "আজ একটা কথা বলবো", "car")
check("প্রমাণহীন নির্দিষ্ট icon -> নিরপেক্ষ icon",
      r["icon"] in md.NEUTRAL_ICONS and r["verdict"] == "replaced_no_evidence")
r = gate("কিছু কথা", "আজ একটা কথা বলবো", "bolt", stype="hook")
check("প্রমাণ না থাকলে নিরপেক্ষ icon ঠিক থাকে", r["icon"] == "bolt")
r = gate("টাকা আয়", "টাকা আয় করুন", "not-an-icon")
check("অজানা icon -> প্রমাণ অনুযায়ী সঠিকটা",
      r["icon"] == "money" and r["verdict"] == "replaced_invalid")
check("record-এ chosen/icon/verdict/reason/evidence থাকে",
      all(k in r for k in ("chosen", "icon", "verdict", "reason", "evidence"))
      and r["evidence"] and r["evidence"][0]["keyword"])

scenes = [
    {"type": "point", "title": "টাকা আয়", "voice_line": "টাকা আয় করুন",
     "icon": "money", "layout": "chart", "seconds": 3},
    {"type": "point", "title": "টাকা আয়", "voice_line": "টাকা আয় করুন",
     "icon": "money", "layout": "chart", "seconds": 3},
    {"type": "step", "title": "ফোন খুলুন", "voice_line": "ফোনে সেটিং খুলুন",
     "icon": "car", "layout": "phone", "seconds": 3},
]
records = md.apply_icon_gate(scenes)
check("apply_icon_gate scene বদলায় + record রাখে",
      scenes[0]["icon"] == "money" and scenes[0]["icon_gate"]["verdict"] == "keep"
      and len(records) == 3)
check("পরপর একই icon নয়, যেকোনো icon-ও নয় (প্রমাণ/নিরপেক্ষ)",
      scenes[1]["icon"] != "money"
      and records[1]["verdict"] == "replaced_consecutive"
      and scenes[1]["layout"] == "text-icon")  # chart layout icon-এর সঙ্গে মিলল
check("phone layout শুধু phone icon-এই থাকে",
      scenes[2]["icon"] in ("phone", "settings")
      and (scenes[2]["layout"] == "phone") == (scenes[2]["icon"] == "phone"),
      str(scenes[2]))

# keyword ফাঁদ: English substring আর generic বাংলা
for text, want in [("topic টা দেখুন", "bolt"), ("stop করুন", "bolt"),
                   ("window খুলুন", "bolt"), ("মনে রাখুন এই কথা", "bolt"),
                   ("videos বানান", "video"), ("posted হয়ে গেছে", "upload"),
                   ("বেতন পাবেন", "money"), ("salary আসবে", "money"),
                   ("password ভুলে গেছেন", "lock"), ("api key বসান", "key"),
                   ("google drive-এ রাখুন", "cloud"), ("পরীক্ষার প্রস্তুতি", "book"),
                   ("বৃষ্টি... গাছ লাগান", "leaf"), ("train-এ যাত্রা", "car")]:
    check(f"keyword: {text} -> {want}", md.detect_icon(text) == want,
          md.detect_icon(text))

# render-এর শেষ দেয়াল: gate ছাড়া সরাসরি frame আঁকলেও ভুল icon নয়
base_scene = {"type": "point", "title": "টাকা আয় করুন",
              "voice_line": "ফোনে টাকা আয় করুন", "layout": "text-icon",
              "seconds": 3}
wrong = br._scene_frame(dict(base_scene, icon="car"), 0, 1, "9:16",
                        1.2, 3, 1.2, 3, md.TEMPLATES[0])
right = br._scene_frame(dict(base_scene, icon="money"), 0, 1, "9:16",
                        1.2, 3, 1.2, 3, md.TEMPLATES[0])
check("frame-এ ভুল icon আঁকা হয় না (car দিলেও money-র frame)",
      wrong.tobytes() == right.tobytes())

# ---------- ২. custom style -> render template ----------
custom = {"id": "custom-ab12cd34", "name": "আমার লাল", "category": "আমার style",
          "bg": "#7f1d1d", "bg2": "#991b1b", "text": "#ffffff",
          "accent": "#facc15", "font": "Hind Siliguri", "anim": "pop",
          "transition": "fade", "music_suggestion": "Energetic Promo"}
tpl = md.style_to_template(custom, "purple-tech", 0)
check("custom style-এর রং template-এ পৌঁছায়",
      tpl["bg_top"] == (127, 29, 29) and tpl["bg_bottom"] == (153, 27, 27)
      and tpl["accent"] == (250, 204, 21) and tpl["style_name"] == "আমার লাল")
check("custom template contrast gate পেরোয়",
      md.contrast_report([tpl])["pass"]
      and all(quality.template_contrast(tpl)[k] >= v
              for k, v in quality.CONTRAST_RULES))
check("template_by_id দিয়ে style template পাওয়া যায়",
      md.template_by_id("style:custom-ab12cd34")["style_name"] == "আমার লাল")
frame_custom = br._scene_frame(dict(base_scene, icon="money"), 0, 1, "9:16",
                               1.2, 3, 1.2, 3, tpl)
frame_base = br._scene_frame(dict(base_scene, icon="money"), 0, 1, "9:16",
                             1.2, 3, 1.2, 3, md.TEMPLATES[0])
check("custom style-এর frame base template থেকে আলাদা দেখায়",
      frame_custom.tobytes() != frame_base.tobytes())

for label, bad in [("অবৈধ রং", dict(custom, bg="junk", bg2=None, accent=12345)),
                   ("bg=text=accent", dict(custom, bg="#7f1d1d",
                                           text="#7f1d1d", accent="#7f1d1d")),
                   ("সব ধূসর", dict(custom, bg="#808080", bg2="#808080",
                                    text="#808080", accent="#808080")),
                   ("হালকা bg-তে সাদা লেখা", dict(custom, bg="#f8fafc",
                                                  bg2="#e2e8f0", text="#ffffff",
                                                  accent="#facc15"))]:
    t = md.style_to_template(bad, "dark-neon", 0)
    check(f"খারাপ custom style ({label}) contrast ঠিক করে নেয়",
          md.contrast_report([t])["pass"] and t["fixes"], str(t["fixes"]))

# ---------- ৩. 72 style-এর honest প্রভাব, গুনে প্রমাণ ----------
tpls = [md.style_to_template(s, "dark-neon", 0) for s in sd.STYLES]
sigs = {md.style_signature(t) for t in tpls}
check("72 style = 72 আলাদা look signature", len(sigs) == 72, str(len(sigs)))
patterns = Counter(t["pattern"] for t in tpls)
check("pattern বৈচিত্র্য (অন্তত 8 ধরন, কোনোটাই অর্ধেকের বেশি নয়)",
      len(patterns) >= 8 and max(patterns.values()) <= 36, str(dict(patterns)))
check("layout ঝোঁক 4 ধরনই আসে",
      len({t["layout_bias"] for t in tpls}) == 4)
check("anim/transition style থেকে আসে",
      {t["anim"] for t in tpls} == {"pop", "slide", "fade", "type"}
      and len({t["transition"] for t in tpls}) == 4)
check("72 style-এর সবকটাই contrast gate পেরোয় (quality নিয়মসহ)",
      md.contrast_report(tpls)["pass"]
      and all(quality.template_contrast(t)[k] >= v
              for t in tpls for k, v in quality.CONTRAST_RULES))
check("font সৎভাবে not-applied (bundle-এ font নেই)",
      all(t["font_applied"] is False for t in tpls))
one = sd.STYLES[0]
seq = md.style_templates_for_scenes(
    one, ["dark-neon", "purple-tech", "teal-fresh", "gradient-bold"])
check("একই style-এর পরপর scene-এ palette/pattern বদলায়",
      len({md.style_signature(t) for t in seq}) == 4
      and len({t["pattern"] for t in seq}) >= 3,
      str([t["pattern"] for t in seq]))
check("deterministic: একই style+scene = একই template",
      md.style_to_template(one, "dark-neon", 2)
      == md.style_to_template(one, "dark-neon", 2))
check("warning base-এ style হলেও news pattern থাকে",
      md.style_to_template(one, "news-red", 0)["pattern"] == "news")
check("10 base template-ও বাড়তি accent/badge নিয়ম পেরোয়",
      md.contrast_report(md.TEMPLATES)["pass"],
      str(md.contrast_report(md.TEMPLATES)["failures"]))

# দুই আলাদা style-এর আসল frame আলাদা
fa = br._scene_frame(dict(base_scene, icon="money"), 0, 1, "9:16", 1.2, 3,
                     1.2, 3, md.style_to_template(sd.STYLES[0], "dark-neon", 0))
fb = br._scene_frame(dict(base_scene, icon="money"), 0, 1, "9:16", 1.2, 3,
                     1.2, 3, md.style_to_template(sd.STYLES[1], "dark-neon", 0))
check("style বদলালে frame সত্যিই বদলায়", fa.tobytes() != fb.tobytes())

# ---------- ৪. render pipeline integration (server ছাড়াই) ----------
def tiny_project(**extra):
    proj = {"topic": "টাকা আয়", "kind": "motion", "video_type": "tutorial",
            "size": "9:16",
            "scenes": [
                {"type": "hook", "title": "টাকা আয় করুন", "kicker": "শুরু",
                 "sub": "ফোনেই হবে", "voice_line": "ফোনে টাকা আয় করুন",
                 "icon": "car", "layout": "text-icon", "seconds": 0.6},
                {"type": "cta", "title": "subscribe করুন", "kicker": "শেষ",
                 "sub": "বেল বাজান", "voice_line": "subscribe করে বেল বাজান",
                 "icon": "bell", "layout": "text-icon", "seconds": 0.6}]}
    proj.update(extra)
    return proj

with tempfile.TemporaryDirectory() as td:
    out1, out2 = Path(td) / "a.mp4", Path(td) / "b.mp4"
    p1 = tiny_project(style="neon-circuit")
    br.render_mp4(p1, None, out1, fps=12)
    rd = p1["render_design"]
    check("render_mp4 icon gate চালায় (car -> money, recordসহ)",
          p1["scenes"][0]["icon"] == "money"
          and rd["icon_gate"][0]["verdict"] == "replaced_mismatch")
    check("render_design-এ style + contrast record থাকে",
          rd["style"]["id"] == "neon-circuit"
          and rd["style"]["source"] == "studio_data:72"
          and rd["contrast"]["pass"] and len(rd["templates"]) == 2)
    p2 = tiny_project(custom_style=custom, style="custom-ab12cd34")
    br.render_mp4(p2, None, out2, fps=12)
    check("custom_style project render-এ পৌঁছায়",
          p2["render_design"]["style"]["source"] == "custom_style"
          and p2["render_design"]["templates"][0]["bg_top"] == "#7f1d1d")
    check("আলাদা style = আলাদা MP4", out1.read_bytes() != out2.read_bytes())
    p3 = tiny_project(style="custom-নেই")
    br.render_mp4(p3, None, Path(td) / "c.mp4", fps=12)
    check("data-ছাড়া custom id-তে সৎ warning, নীরব বদল নয়",
          p3["render_design"]["style"]["warning"]
          and p3["render_design"]["style"]["id"] is None)

# ---------- ৫. audit fix: overflow/contrast/floor ----------
from PIL import Image, ImageDraw
d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
f, _lines, _ov = br.fit_text(d, "অনেক লম্বা শিরোনাম এখানে আরও শব্দ বারবার বারবার",
                             40, 800, max_lines=1, min_size=53)
check("fit_text base floor-এর নিচে হলেও floor-এর নিচে নামে না", f.size >= 53)
specs169 = br._text_specs(base_scene, 960, 540)
check("16:9 title base উচ্চতায় বাঁধা (84 নয়)", specs169["title"]["base"] <= 60,
      str(specs169["title"]["base"]))
img169 = br._scene_frame(
    dict(base_scene, icon="money", title="অনেক লম্বা শিরোনাম " * 4,
         sub="লম্বা সাব লাইন " * 6, voice_line="লম্বা voice line " * 10),
    0, 1, "16:9", 1.2, 3, 1.2, 3, md.TEMPLATES[1])
check("16:9 লম্বা লেখার frame আঁকা যায়", img169.size == (960, 540))
bg_img = br._background(540, 960, md.template_by_id("minimal-white"), 0, 0.0)
col = [bg_img.getpixel((10, y))[0] for y in range(200, 260)]
check("gradient banding নেই (পাশাপাশি সারির ফারাক <=2)",
      max(abs(col[i + 1] - col[i]) for i in range(len(col) - 1)) <= 2)
for size_key in ("9:16", "16:9", "1:1", "4:5"):
    img = br._scene_frame(dict(base_scene, icon="chart", layout="chart",
                               title="ভিউ বাড়ান", voice_line="ভিউ চার্ট দেখুন"),
                          0, 1, size_key, 1.2, 3, 1.2, 3, tpls[0])
    check(f"{size_key} chart layout frame", img.size == br.SIZES[size_key])

failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} pass")
sys.exit(1 if failed else 0)
