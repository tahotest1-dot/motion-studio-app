"""Post-render quality gate (v17 foundation): black/blank frame, contrast,
loudness, frame rate, resolution, duration.

Pass/fail is honest and specific: every check returns its measured value and
the threshold it was judged against, so a failure says exactly why.
``check_mp4`` কখনো raise করে না — timeout/parse/template missing সবই
FAIL + কারণ হয়ে ফেরত আসে। fps gate render-এর আসল fps মানে: project/
render record-এ fps থাকলে সেটা, না থাকলে 24/30 দুটোই যুক্তিসংগত।
User colors/custom style-এর contrast ``colors_contrast`` /
``contrast_check_templates`` দিয়ে যাচাই হয় (template dict দিলেই হবে)।
"""
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import motion_design as md

# WCAG contrast thresholds: large/bold text 3:1, normal text 4.5:1.
CONTRAST_RULES = (("title", 3.0), ("sub", 4.5), ("subtitle", 4.5),
                  ("karaoke", 4.5), ("chip", 3.0))
LOUDNESS_MEAN_DB = (-34.0, -10.0)   # volumedetect mean_volume window
LOUDNESS_MAX_DB = 0.0               # never clip above 0 dBFS
BLACK_MEAN_MAX = 10.0               # 0-255 mean luma of a sampled frame
BLACK_STD_MAX = 5.0
BLACK_RATIO_MAX = 0.34              # >1/3 sampled frames black = fail
ACCEPTED_FPS = (24, 30)             # render-এর যুক্তিসংগত fps (record না থাকলে)
FPS_TOLERANCE = 0.6
# project size -> প্রত্যাশিত aspect (builtin render 540x960 ইত্যাদি; আসল
# pixel নয়, অনুপাত মিললেই হবে যাতে 1080x1920-ও pass করে)
SIZE_ASPECTS = {"9:16": 9 / 16, "16:9": 16 / 9, "1:1": 1.0, "4:5": 4 / 5}
MIN_SHORT_SIDE = 360                # এর চেয়ে ছোট হলে লেখা পড়া যাবে না


def _ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _ffprobe():
    exe = shutil.which("ffprobe")
    if exe:
        return exe
    ff = _ffmpeg()
    if ff:
        cand = Path(ff).with_name("ffprobe")
        if cand.exists():
            return str(cand)
    return None


# ---------- contrast (WCAG relative luminance) ----------
def _luminance(rgb):
    def f(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (f(c) for c in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg, bg):
    a, b = sorted((_luminance(fg), _luminance(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def _composite(fg_rgba, bg_rgb):
    a = (fg_rgba[3] / 255.0) if len(fg_rgba) > 3 else 1.0
    return tuple(round(fg_rgba[i] * a + bg_rgb[i] * (1 - a)) for i in range(3))


def template_contrast(tpl):
    """Worst-case ratios for one template (gradient: both ends checked)."""
    sub_bg = _composite(tpl["subtitle_bg"], tpl["bg_bottom"])
    return {
        "title": min(contrast_ratio(tpl["text"], tpl["bg_top"]),
                     contrast_ratio(tpl["text"], tpl["bg_bottom"])),
        "sub": min(contrast_ratio(tpl["sub"], tpl["bg_top"]),
                   contrast_ratio(tpl["sub"], tpl["bg_bottom"])),
        "subtitle": contrast_ratio(tpl["subtitle_text"], sub_bg),
        "karaoke": contrast_ratio(tpl["karaoke"], sub_bg),
        "chip": contrast_ratio(tpl["chip_ink"], tpl["highlight"]),
    }


def parse_color(value):
    """'#rrggbb' / '#rgb' / (r,g,b[,a]) -> (r,g,b[,a]) অথবা None।"""
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try:
            return tuple(max(0, min(255, int(c))) for c in value[:4])
        except (TypeError, ValueError):
            return None
    if isinstance(value, str):
        h = value.strip().lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) in (6, 8):
            try:
                return tuple(int(h[i:i + 2], 16) for i in range(0, len(h), 2))
            except ValueError:
                return None
    return None


def template_dict_contrast(tpl):
    """যেকোনো template dict-এর contrast — key missing/রং অবৈধ হলে
    raise নয়, failures-এ কারণ। Custom style থেকে বানানো template
    (motion_design.style_to_template) আর হাতে দেওয়া dict দুটোই চলবে।"""
    tpl = tpl if isinstance(tpl, dict) else {}
    tid = str(tpl.get("id") or tpl.get("name") or "custom")
    need = ("bg_top", "bg_bottom", "text", "sub", "subtitle_bg",
            "subtitle_text", "karaoke", "chip_ink", "highlight")
    colors, failures = {}, []
    for key in need:
        colors[key] = parse_color(tpl.get(key))
        if colors[key] is None:
            failures.append(f"{tid}: {key} রং নেই/অবৈধ ({tpl.get(key)!r})")
    if failures:
        return {"pass": False, "id": tid, "ratios": {}, "failures": failures}
    try:
        ratios = template_contrast(colors)
    except Exception as e:
        return {"pass": False, "id": tid, "ratios": {},
                "failures": [f"{tid}: contrast হিসাব ব্যর্থ ({type(e).__name__})"]}
    for name, threshold in CONTRAST_RULES:
        if ratios[name] < threshold:
            failures.append(f"{tid} {name} contrast {ratios[name]:.2f}:1 "
                            f"< দরকার {threshold}:1")
    return {"pass": not failures, "id": tid,
            "ratios": {k: round(v, 2) for k, v in ratios.items()},
            "failures": failures}


def colors_contrast(colors):
    """User colors {bg,bg2,text,accent} (hex বা tuple) contrast যাচাই।
    Title/sub লেখা bg ও bg2 দুটোর বিপরীতেই পড়া যেতে হবে; accent
    chip/badge হিসেবে text-এর বিপরীতে।"""
    colors = colors if isinstance(colors, dict) else {}
    parsed = {k: parse_color(colors.get(k))
              for k in ("bg", "bg2", "text", "accent")}
    failures = [f"রং নেই/অবৈধ: {k} ({colors.get(k)!r})"
                for k, v in parsed.items() if v is None and k != "bg2"]
    if parsed["bg2"] is None:
        parsed["bg2"] = parsed["bg"]
    if failures or parsed["bg"] is None:
        return {"pass": False, "ratios": {}, "failures": failures}
    ratios = {
        "title": min(contrast_ratio(parsed["text"], parsed["bg"]),
                     contrast_ratio(parsed["text"], parsed["bg2"])),
        "accent_on_bg": min(contrast_ratio(parsed["accent"], parsed["bg"]),
                            contrast_ratio(parsed["accent"], parsed["bg2"])),
    }
    if ratios["title"] < 3.0:
        failures.append(f"custom রঙে title contrast {ratios['title']:.2f}:1 "
                        "< দরকার 3:1 — লেখা পড়া যাবে না")
    if ratios["accent_on_bg"] < 3.0:
        failures.append(f"custom রঙে accent contrast "
                        f"{ratios['accent_on_bg']:.2f}:1 < দরকার 3:1")
    return {"pass": not failures,
            "ratios": {k: round(v, 2) for k, v in ratios.items()},
            "failures": failures}


def contrast_check_templates(templates):
    """Template dict-এর তালিকার contrast (custom/style templateসহ)।"""
    details, failures = {}, []
    for tpl in templates or []:
        r = template_dict_contrast(tpl)
        details[r["id"]] = r["ratios"]
        failures.extend(r["failures"])
    if not templates:
        failures.append("contrast যাচাইয়ের template নেই")
    return {"pass": not failures, "ratios": details, "failures": failures}


def contrast_check(template_ids=None):
    ids = list(template_ids) if template_ids else list(md.TEMPLATE_IDS)
    details, failures = {}, []
    for tid in ids:
        try:
            tpl = md.template_by_id(tid)
        except Exception:
            tpl = None
        if not tpl:
            failures.append(f"অজানা template: {tid}")
            continue
        r = template_dict_contrast(tpl)
        details[tid] = r["ratios"]
        failures.extend(r["failures"])
    return {"pass": not failures, "ratios": details, "failures": failures}


# ---------- probe / frames / loudness ----------
def _probe_detail(path):
    """(probe_dict, error) — timeout/parse/ffprobe না থাকা সব ধরা হয়।"""
    exe = _ffprobe()
    if not exe:
        return None, "ffprobe পাওয়া যায়নি (system/imageio-ffmpeg কোনোটাতেই নয়)"
    try:
        r = subprocess.run(
            [exe, "-v", "error", "-show_streams", "-show_format",
             "-of", "json", str(path)], capture_output=True, text=True,
            timeout=60)
    except subprocess.TimeoutExpired:
        return None, "ffprobe timeout (60s) — MP4 নষ্ট/অস্বাভাবিক বড় হতে পারে"
    except OSError as e:
        return None, f"ffprobe চালানো যায়নি: {e}"
    if r.returncode != 0:
        return None, "ffprobe দিয়ে MP4 পড়া যায়নি (file নষ্ট বা MP4 নয়)"
    try:
        return json.loads(r.stdout or "{}"), None
    except (ValueError, TypeError):
        return None, "ffprobe output parse হয়নি"


def probe_mp4(path):
    return _probe_detail(path)[0]


def _fps_of(stream):
    raw = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "0/1"
    try:
        num, den = raw.split("/")
        return round(int(num) / max(1, int(den)), 3)
    except Exception:
        return 0.0


def _fps_accepted(fps, expected_fps=None, project=None):
    """Render-এর আসল fps মেনে gate: record-এ fps থাকলে সেটা, caller
    expected দিলে সেটা, না হলে 24/30 দুটোই। ফেরত (pass, accepted_list)।"""
    accepted = []
    for cand in (expected_fps,
                 (project or {}).get("fps"),
                 ((project or {}).get("render") or {}).get("fps")
                 if isinstance((project or {}).get("render"), dict) else None):
        try:
            if cand and float(cand) > 0:
                accepted.append(float(cand))
        except (TypeError, ValueError):
            pass
    if not accepted:
        accepted = [float(f) for f in ACCEPTED_FPS]
    return any(abs(fps - a) <= FPS_TOLERANCE for a in accepted), accepted


def frame_stats(path, duration):
    """Sample ~1 frame/sec at thumbnail size; return per-frame mean/std.
    ব্যর্থ হলে [] (caller FAIL কারণ লিখবে), raise নয়।"""
    exe = _ffmpeg()
    if not exe or not duration or duration <= 0:
        return []
    w, h = 54, 96
    try:
        r = subprocess.run(
            [exe, "-v", "error", "-i", str(path), "-vf",
             f"fps=1,scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
            capture_output=True, timeout=180)
    except (subprocess.TimeoutExpired, OSError):
        return []
    data, size, out = r.stdout or b"", w * h, []
    for i in range(0, len(data) - size + 1, size):
        frame = data[i:i + size]
        mean = sum(frame) / size
        var = sum((px - mean) ** 2 for px in frame) / size
        out.append({"mean": round(mean, 2), "std": round(math.sqrt(var), 2)})
    return out


def loudness(path):
    exe = _ffmpeg()
    if not exe:
        return None
    try:
        r = subprocess.run(
            [exe, "-hide_banner", "-i", str(path), "-map", "0:a:0",
             "-af", "volumedetect", "-f", "null", "-"],
            capture_output=True, text=True, timeout=180)
    except (subprocess.TimeoutExpired, OSError):
        return None
    text = r.stderr or ""
    mean = re.search(r"mean_volume:\s*(-?[\d.]+) dB", text)
    peak = re.search(r"max_volume:\s*(-?[\d.]+) dB", text)
    if not mean or not peak:
        return None
    return {"mean_db": float(mean.group(1)), "max_db": float(peak.group(1))}


def _expected_duration(project):
    if not project:
        return None
    for key in ("total_seconds", "duration_seconds"):
        try:
            if project.get(key):
                return float(project[key])
        except (TypeError, ValueError):
            pass
    scenes = project.get("scenes") or []
    total = 0.0
    for sc in scenes:
        try:
            total += float(sc.get("seconds") or 0)
        except (TypeError, ValueError):
            pass
    return total or None


def check_mp4(path, project=None, expected_fps=None):
    """Full gate. Returns {pass, checks, failures}; কখনো raise করে না —
    যেকোনো ব্যর্থতা FAIL + কারণ। fps: record/caller-এর fps, না হলে
    24/30 দুটোই pass, checks-এ কোনটা মানা হলো লেখা থাকে।"""
    failures, checks = [], {}
    try:
        return _check_mp4(path, project, expected_fps, checks, failures)
    except Exception as e:  # শেষ সুরক্ষা: gate নিজে ভাঙলেও FAIL, crash নয়
        failures.append(f"quality gate নিজেই ব্যর্থ ({type(e).__name__}: {e})")
        return {"pass": False, "checks": checks, "failures": failures}


def _check_mp4(path, project, expected_fps, checks, failures):
    path = Path(path)
    try:
        size_bytes = path.stat().st_size if path.exists() else 0
    except OSError:
        size_bytes = 0
    if size_bytes < 10000:
        return {"pass": False, "checks": {},
                "failures": ["MP4 file নেই বা খুব ছোট"]}
    probe, probe_err = _probe_detail(path)
    if not probe:
        return {"pass": False, "checks": {}, "failures": [probe_err]}
    streams = probe.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    try:
        duration = float((probe.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    checks["duration_seconds"] = round(duration, 3)
    checks["bytes"] = size_bytes
    # duration যাচাই
    expected_dur = _expected_duration(project)
    if duration <= 0.5:
        failures.append(f"duration অস্বাভাবিক ছোট: {duration:.2f}s")
    elif expected_dur:
        tol = max(1.5, expected_dur * 0.10)
        checks["duration_expected"] = round(expected_dur, 2)
        checks["duration_tolerance"] = round(tol, 2)
        if abs(duration - expected_dur) > tol:
            failures.append(
                f"duration {duration:.1f}s, প্রত্যাশিত {expected_dur:.1f}s "
                f"(±{tol:.1f}s) — scene/voice sync ভাঙতে পারে")
    if not video:
        failures.append("video stream নেই")
    else:
        fps = _fps_of(video)
        fps_ok, accepted = _fps_accepted(fps, expected_fps, project)
        checks["fps"] = fps
        checks["fps_accepted"] = accepted
        checks["fps_pass"] = fps_ok
        if not fps_ok:
            failures.append(
                f"frame rate {fps}fps, মানা হবে "
                + "/".join(str(int(a)) for a in accepted) + "fps")
        # resolution যাচাই: অনুপাত + ন্যূনতম মাপ
        try:
            w, h = int(video.get("width") or 0), int(video.get("height") or 0)
        except (TypeError, ValueError):
            w, h = 0, 0
        checks["size"] = [w or None, h or None]
        if not w or not h:
            failures.append("resolution পড়া যায়নি")
        else:
            if min(w, h) < MIN_SHORT_SIDE:
                failures.append(
                    f"resolution {w}x{h} খুব ছোট (ছোট দিক অন্তত "
                    f"{MIN_SHORT_SIDE}px দরকার)")
            size_key = (project or {}).get("size")
            aspect = SIZE_ASPECTS.get(str(size_key or ""))
            if aspect:
                actual = w / h
                checks["aspect_expected"] = size_key
                checks["aspect_actual"] = round(actual, 3)
                if abs(actual - aspect) / aspect > 0.03:
                    failures.append(
                        f"resolution অনুপাত {w}x{h} project size "
                        f"{size_key}-এর সঙ্গে মেলে না")
    if not audio:
        failures.append("audio stream নেই — voice আসেনি")
    # black / blank frames
    try:
        frames = frame_stats(path, duration)
    except Exception:
        frames = []
    if frames:
        black = [f for f in frames
                 if f["mean"] <= BLACK_MEAN_MAX and f["std"] <= BLACK_STD_MAX]
        ratio = len(black) / len(frames)
        checks["frames_sampled"] = len(frames)
        checks["black_frames"] = len(black)
        checks["black_ratio"] = round(ratio, 3)
        checks["frame_mean_min"] = min(f["mean"] for f in frames)
        if ratio > BLACK_RATIO_MAX:
            failures.append(
                f"কালো/খালি frame {len(black)}/{len(frames)} "
                f"({ratio:.0%}) — সীমা {BLACK_RATIO_MAX:.0%}")
    else:
        failures.append("frame sample বের করা যায়নি (ffmpeg ব্যর্থ/timeout)")
    # loudness
    if audio:
        try:
            loud = loudness(path)
        except Exception:
            loud = None
        if not loud:
            failures.append("loudness মাপা যায়নি (ffmpeg ব্যর্থ/timeout)")
        else:
            checks["loudness"] = loud
            lo, hi = LOUDNESS_MEAN_DB
            if not lo <= loud["mean_db"] <= hi:
                failures.append(
                    f"loudness mean {loud['mean_db']} dB, দরকার {lo}..{hi} dB")
            if loud["max_db"] > LOUDNESS_MAX_DB:
                failures.append(f"audio clip: max {loud['max_db']} dB > 0 dB")
    # contrast: scene template + custom/user colors (যেটা আছে)
    tpl_ids = None
    if project and project.get("scenes"):
        tpl_ids = sorted({s.get("template") for s in project["scenes"]
                          if s.get("template")}) or None
    design_templates = ((project or {}).get("render_design") or {}).get(
        "templates") if isinstance((project or {}).get("render_design"), dict) else None
    _need = ("bg_top", "bg_bottom", "text", "sub", "subtitle_bg",
             "subtitle_text", "karaoke", "chip_ink", "highlight")
    if design_templates and all(
            isinstance(t, dict) and all(t.get(k) is not None for k in _need)
            for t in design_templates):
        # render record-এ আসল template-এর পুরো রং আছে — সেটাই সত্য
        contrast = contrast_check_templates(design_templates)
        checks["contrast"] = contrast["ratios"]
        checks["contrast_source"] = "render_design"
        failures.extend(contrast["failures"])
    elif design_templates:
        # record-এ শুধু bg/highlight আছে (text/sub নেই) — অসম্পূর্ণ রং
        # দিয়ে ভুল FAIL নয়; base template-এর contrast যাচাই হয়, আর
        # record অসম্পূর্ণ সেটা checks-এ সৎভাবে লেখা থাকে। পুরো রং
        # record করতে builtin_render-এ template dict পুরোটা রাখতে হবে।
        base_ids = sorted({t.get("base_template") or t.get("id")
                           for t in design_templates if isinstance(t, dict)
                           and (t.get("base_template") or t.get("id"))}) or None
        contrast = contrast_check(base_ids)
        checks["contrast"] = contrast["ratios"]
        checks["contrast_source"] = "render_design_base_template"
        checks["contrast_note"] = ("render record-এ template-এর পুরো রং "
                                   "নেই, base template দিয়ে যাচাই হয়েছে")
        failures.extend(contrast["failures"])
    elif tpl_ids:
        contrast = contrast_check(tpl_ids)
        checks["contrast"] = contrast["ratios"]
        checks["contrast_source"] = "scene_templates"
        failures.extend(contrast["failures"])
    else:
        contrast = contrast_check()
        checks["contrast"] = contrast["ratios"]
        checks["contrast_source"] = "all_templates"
        failures.extend(contrast["failures"])
    colors = (project or {}).get("colors")
    if isinstance(colors, dict) and colors:
        cc = colors_contrast(colors)
        checks["colors_contrast"] = cc["ratios"]
        checks["colors_contrast_pass"] = cc["pass"]
        if not design_templates:
            # render record না থাকলে project colors-ই render-এর রং ধরা হয়;
            # record থাকলে আসল template উপরে যাচাই হয়েছে (style রং
            # render-এ contrast-fix হয়ে বদলাতে পারে, দ্বিগুণ FAIL নয়)
            failures.extend(cc["failures"])
    return {"pass": not failures, "checks": checks, "failures": failures}
