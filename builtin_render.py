"""Built-in MP4 renderer (Pillow + ffmpeg). Remotion না থাকলেও live server-এ
video render হয় — এটাই আগে ভাঙা ছিল: Render-এ remotion-template/node নেই বলে
queue-render সবসময় ব্যর্থ হতো। ffmpeg: system-এরটা, না হলে imageio-ffmpeg-এর
bundled binary (requirements.txt)।"""
import math, shutil, subprocess
from pathlib import Path

BASE = Path(__file__).resolve().parent
SIZES = {"9:16": (540, 960), "16:9": (960, 540), "1:1": (720, 720), "4:5": (720, 900)}
PALETTES = [((13, 17, 45), (88, 28, 135), (250, 204, 21)),
            ((4, 47, 46), (13, 148, 136), (251, 191, 36)),
            ((69, 10, 10), (185, 28, 28), (253, 224, 71)),
            ((12, 30, 64), (37, 99, 235), (52, 211, 153)),
            ((40, 7, 60), (147, 51, 234), (244, 114, 182))]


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


def _scene_frame(scene, idx, total, size_key, t_in, dur, elapsed, total_dur):
    from PIL import Image, ImageDraw
    W, H = SIZES.get(size_key, (540, 960))
    bg, accent, hl = PALETTES[idx % len(PALETTES)]
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img, "RGBA")
    # gradient-ish bands + moving glow circle (movement)
    for y in range(0, H, 4):
        f = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(bg[i] + (accent[i] - bg[i]) * f * 0.55) for i in range(3)))
    prog = min(1.0, t_in / max(dur, 0.1))
    cx = int(W * (0.2 + 0.6 * prog)); cy = int(H * 0.22 + 30 * math.sin(prog * 6.28))
    r = int(W * 0.34)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=accent + (70,))
    # pop-in scale for title block
    pop = min(1.0, t_in / 0.35); pop = 1 - (1 - pop) ** 3
    margin = int(W * 0.08)
    kicker = str(scene.get("kicker") or f"ধাপ {idx+1}")
    kf = _font(max(20, W // 22))
    d.rounded_rectangle([margin, int(H * 0.10), margin + _text_w(d, kicker, kf) + 36,
                         int(H * 0.10) + kf.size + 22], radius=18, fill=hl)
    _draw_text(d, (margin + 18, int(H * 0.10) + 8), kicker, kf, (20, 20, 20))
    title = str(scene.get("title") or "")
    tf = _font(int(W * 0.085 * (0.7 + 0.3 * pop)))
    lines = _wrap(d, title, tf, W - 2 * margin)[:4]
    y = int(H * 0.30)
    for ln in lines:
        _draw_text(d, (margin, y), ln, tf, (255, 255, 255),
                   stroke_width=2, stroke_fill=(0, 0, 0))
        y += int(tf.size * 1.25)
    sub = str(scene.get("sub") or "")
    if sub:
        sf = _font(max(20, W // 24), bold=False)
        y += 14
        for ln in _wrap(d, sub, sf, W - 2 * margin)[:3]:
            _draw_text(d, (margin, y), ln, sf, (226, 232, 240)); y += int(sf.size * 1.3)
    # subtitle bar (voice_line) — bottom, synced
    line = str(scene.get("subtitle") or scene.get("voice_line") or "")
    if line:
        bf = _font(max(21, W // 23))
        blines = _wrap(d, line, bf, W - 2 * margin - 24)[:3]
        bh = len(blines) * int(bf.size * 1.3) + 28
        by = H - bh - int(H * 0.07)
        d.rounded_rectangle([margin, by, W - margin, by + bh], radius=16, fill=(0, 0, 0, 190))
        yy = by + 14
        for ln in blines:
            _draw_text(d, ((W - _text_w(d, ln, bf)) / 2, yy), ln, bf, (255, 255, 120))
            yy += int(bf.size * 1.3)
    # scene dots + progress bar
    for i in range(total):
        x = W / 2 + (i - (total - 1) / 2) * 22
        d.ellipse([x - 6, H - 34, x + 6, H - 22], fill=hl if i == idx else (255, 255, 255, 110))
    d.rectangle([0, H - 8, W, H], fill=(255, 255, 255, 60))
    d.rectangle([0, H - 8, int(W * min(1, elapsed / max(total_dur, 0.1))), H], fill=hl)
    return img


def render_mp4(project, audio_file, out_mp4, fps=12):
    """Scene + mixed audio -> MP4। সফল হলে Path, না হলে exception (সৎ)।"""
    exe = _ffmpeg()
    if not exe:
        raise RuntimeError("ffmpeg নেই (system/imageio-ffmpeg কোনোটাই নয়)")
    scenes = project.get("scenes") or []
    if not scenes:
        raise RuntimeError("scene নেই")
    size_key = project.get("size", "9:16")
    W, H = SIZES.get(size_key, (540, 960))
    total_dur = sum(float(s.get("seconds", 5)) for s in scenes)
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
    try:
        for idx, scene in enumerate(scenes):
            dur = float(scene.get("seconds", 5))
            frames = max(1, int(round(dur * fps)))
            for f in range(frames):
                img = _scene_frame(scene, idx, len(scenes), size_key,
                                   f / fps, dur, elapsed + f / fps, total_dur)
                proc.stdin.write(img.tobytes())
            elapsed += dur
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode("utf-8", "ignore")[-500:]
    if proc.wait() != 0 or not Path(out_mp4).exists():
        raise RuntimeError(f"builtin render ব্যর্থ: {err}")
    return Path(out_mp4)
