"""Post-render quality gate (v15): black/blank frame, contrast, loudness,
frame rate.  Stdlib + Pillow + ffmpeg/ffprobe only; no new dependency.

Pass/fail is honest and specific: every check returns its measured value and
the threshold it was judged against, so a failure says exactly why.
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


def contrast_check(template_ids=None):
    ids = list(template_ids) if template_ids else list(md.TEMPLATE_IDS)
    details, failures = {}, []
    for tid in ids:
        tpl = md.template_by_id(tid)
        if not tpl:
            failures.append(f"অজানা template: {tid}")
            continue
        ratios = template_contrast(tpl)
        details[tid] = {k: round(v, 2) for k, v in ratios.items()}
        for name, threshold in CONTRAST_RULES:
            if ratios[name] < threshold:
                failures.append(
                    f"{tid} {name} contrast {ratios[name]:.2f}:1 "
                    f"< দরকার {threshold}:1")
    return {"pass": not failures, "ratios": details, "failures": failures}


# ---------- probe / frames / loudness ----------
def probe_mp4(path):
    exe = _ffprobe()
    if not exe:
        return None
    r = subprocess.run(
        [exe, "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        return None
    return json.loads(r.stdout or "{}")


def _fps_of(stream):
    raw = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "0/1"
    try:
        num, den = raw.split("/")
        return round(int(num) / max(1, int(den)), 3)
    except Exception:
        return 0.0


def frame_stats(path, duration):
    """Sample ~1 frame/sec at thumbnail size; return per-frame mean/std."""
    exe = _ffmpeg()
    if not exe or duration <= 0:
        return []
    w, h = 54, 96
    r = subprocess.run(
        [exe, "-v", "error", "-i", str(path), "-vf",
         f"fps=1,scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
        capture_output=True, timeout=180)
    data, size, out = r.stdout, w * h, []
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
    r = subprocess.run(
        [exe, "-hide_banner", "-i", str(path), "-map", "0:a:0",
         "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True, text=True, timeout=180)
    text = r.stderr or ""
    mean = re.search(r"mean_volume:\s*(-?[\d.]+) dB", text)
    peak = re.search(r"max_volume:\s*(-?[\d.]+) dB", text)
    if not mean or not peak:
        return None
    return {"mean_db": float(mean.group(1)), "max_db": float(peak.group(1))}


def check_mp4(path, project=None, expected_fps=24):
    """Full gate. Returns {pass, checks, failures}; never raises."""
    path = Path(path)
    failures, checks = [], {}
    if not path.exists() or path.stat().st_size < 10000:
        return {"pass": False, "checks": {},
                "failures": ["MP4 file নেই বা খুব ছোট"]}
    probe = probe_mp4(path)
    if not probe:
        return {"pass": False, "checks": {},
                "failures": ["ffprobe দিয়ে MP4 পড়া যায়নি"]}
    streams = probe.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float((probe.get("format") or {}).get("duration") or 0)
    checks["duration_seconds"] = round(duration, 3)
    checks["bytes"] = path.stat().st_size
    if not video:
        failures.append("video stream নেই")
    else:
        fps = _fps_of(video)
        checks["fps"] = fps
        checks["size"] = [video.get("width"), video.get("height")]
        if abs(fps - expected_fps) > 0.6:
            failures.append(f"frame rate {fps}fps, দরকার {expected_fps}fps")
    if not audio:
        failures.append("audio stream নেই — voice আসেনি")
    # black / blank frames
    frames = frame_stats(path, duration)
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
        failures.append("frame sample বের করা যায়নি")
    # loudness
    if audio:
        loud = loudness(path)
        if not loud:
            failures.append("loudness মাপা যায়নি")
        else:
            checks["loudness"] = loud
            lo, hi = LOUDNESS_MEAN_DB
            if not lo <= loud["mean_db"] <= hi:
                failures.append(
                    f"loudness mean {loud['mean_db']} dB, দরকার {lo}..{hi} dB")
            if loud["max_db"] > LOUDNESS_MAX_DB:
                failures.append(f"audio clip: max {loud['max_db']} dB > 0 dB")
    # contrast of the templates actually used
    tpl_ids = None
    if project and project.get("scenes"):
        tpl_ids = sorted({s.get("template") for s in project["scenes"]
                          if s.get("template")}) or None
    contrast = contrast_check(tpl_ids)
    checks["contrast"] = contrast["ratios"]
    failures.extend(contrast["failures"])
    return {"pass": not failures, "checks": checks, "failures": failures}
