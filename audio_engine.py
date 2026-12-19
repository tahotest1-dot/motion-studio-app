# -*- coding: utf-8 -*-
"""Voice/music engine (local, key ছাড়া fallbackসহ)।

সৎ কথা: guide-voice tone আসল বাংলা TTS নয় — শুধু test/sync যাচাইয়ের
জন্য (v15 gate: quota শেষ হলে finished video-তে guide/robotic voice
নয়, অপেক্ষা)। আসল voice নির্দিষ্ট Gemini TTS বা clone engine থেকে।
Music নিজের synth track, license ঝামেলা নেই; track-এর scale field
সত্যিই সুরে ব্যবহার হয়।"""
import math, struct, wave
from pathlib import Path
from studio_data import MUSIC_TRACKS, EMOTION_TONE

SR = 22050

def _write_wav(path, samples):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    frames = b"".join(struct.pack("<h", max(-32767, min(32767, int(s * 32767)))) for s in samples)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(frames)
    return path

def read_wav(path):
    with wave.open(str(path), "rb") as w:
        n, sr = w.getnframes(), w.getframerate()
        raw = w.readframes(n)
    return [struct.unpack("<h", raw[i:i+2])[0] / 32767 for i in range(0, len(raw), 2)], sr

def synth_music(track_name, seconds, out_path, volume=0.5):
    """নিজের chord-arpeggio music, fade in/outসহ, দৈর্ঘ্য অনুযায়ী loop/কাটা।"""
    tr = next((m for m in MUSIC_TRACKS if m["name"] == track_name), MUSIC_TRACKS[0])
    total = int(seconds * SR); samples = [0.0] * total
    if tr["bpm"]:
        beat = 60.0 / tr["bpm"]; step = beat / 2
        # track-এর scale-ই সুরের ভিত্তি (আগে scale field পড়াই হতো না,
        # সব track একই major chord বাজত)। Chord root scale-এর ধাপ ধরে
        # এগোয়, melody note scale থেকেই আসে — minor track minor-ই শোনায়।
        scale = [int(x) for x in (tr.get("scale") or [0, 4, 7, 12])]
        roots = [scale[0], scale[min(3, len(scale) - 1)],
                 scale[min(4, len(scale) - 1)] if len(scale) > 4 else scale[-1],
                 scale[min(2, len(scale) - 1)]]
        t = 0.0; i = 0
        while t < seconds:
            root_semi = roots[(i // 4) % len(roots)]
            chord = [root_semi + scale[j % len(scale)] for j in (0, 2)]
            semi = root_semi + scale[i % len(scale)] + (12 if i % 8 >= 6 else 0)
            freq = tr["root"] * (2 ** (semi / 12))
            start = int(t * SR); dur = int(step * SR * 1.8)
            for j in range(dur):
                idx = start + j
                if idx >= total: break
                env = math.exp(-3.0 * j / dur)
                samples[idx] += volume * 0.32 * env * (
                    math.sin(2*math.pi*freq*j/SR) + 0.4*math.sin(4*math.pi*freq*j/SR))
            # bass প্রতি beat-এ
            if i % 2 == 0:
                bf = tr["root"] / 2 * (2 ** (chord[0] / 12))
                for j in range(int(beat * SR)):
                    idx = start + j
                    if idx >= total: break
                    samples[idx] += volume * 0.22 * math.exp(-2*j/(beat*SR)) * math.sin(2*math.pi*bf*j/SR)
            t += step; i += 1
    fade = int(0.4 * SR)
    for j in range(min(fade, total)):
        samples[j] *= j / fade; samples[total-1-j] *= j / fade
    return _write_wav(out_path, samples)

def synth_guide_voice(scenes, out_path, pitch=1.0, rate=1.0):
    """Scene অনুযায়ী সময় মিলিয়ে guide voice (key ছাড়া fallback)।
    প্রতি scene-এ voice_line-এর শব্দসংখ্যা অনুযায়ী syllable tone, মাঝে বিরতি।"""
    total_sec = sum(s["seconds"] for s in scenes)
    samples = [0.0] * int(total_sec * SR)
    t = 0.0; plan = []
    for s in scenes:
        tone = EMOTION_TONE.get(s.get("emotion", "বন্ধুসুলভ"), {"rate":1.0,"pitch":1.0})
        words = max(2, len((s.get("voice_line") or s["title"]).split()))
        # editor profile-এর rate: দ্রুত হলে শব্দ ঘন, ধীর হলে ফাঁক বেশি
        eff_rate = max(0.7, min(1.4, rate * tone["rate"]))
        usable = s["seconds"] * min(0.95, 0.88 * eff_rate)
        per = usable / words
        for wi in range(words):
            start = int((t + wi * per) * SR)
            dur = int(per * 0.72 * SR)
            freq = 150 * pitch * tone["pitch"] * (1 + 0.06 * math.sin(wi * 1.7))
            for j in range(dur):
                idx = start + j
                if idx >= len(samples): break
                env = math.sin(math.pi * j / max(1, dur)) ** 1.5
                ph = 2 * math.pi * freq * j / SR
                samples[idx] += 0.5 * env * (math.sin(ph) + 0.5*math.sin(2*ph) + 0.25*math.sin(3*ph))
        plan.append({"scene_id": s.get("id"), "start": round(t,3),
                     "end": round(t + s["seconds"],3), "words": words,
                     "rate": round(eff_rate, 3), "pitch": round(pitch*tone["pitch"],3),
                     "text": s.get("voice_line") or s["title"]})
        t += s["seconds"]
    return _write_wav(out_path, samples), plan

def mix_duck(voice_path, music_path, out_path, music_volume=0.5, duck=0.22):
    """Auto-duck: voice চললে music কমে, বিরতিতে বাড়ে।"""
    voice, _ = read_wav(voice_path); music, _ = read_wav(music_path)
    n = max(len(voice), len(music))
    voice += [0.0] * (n - len(voice)); music += [0.0] * (n - len(music))
    win = int(0.05 * SR); gain = 1.0; out = []
    # voice activity envelope (আগে-পরে smoothing)
    act = []
    for i in range(0, n, win):
        seg = voice[i:i+win]
        act.append(1.0 if seg and (sum(x*x for x in seg)/len(seg))**0.5 > 0.03 else 0.0)
    smooth = []
    for i in range(len(act)):
        lo, hi = max(0,i-2), min(len(act), i+3)
        smooth.append(sum(act[lo:hi])/(hi-lo))
    for i in range(n):
        target = duck if smooth[min(i//win, len(smooth)-1)] > 0.25 else 1.0
        gain += (target - gain) * 0.002
        out.append(max(-0.98, min(0.98, voice[i] * 0.9 + music[i] * music_volume * gain)))
    return _write_wav(out_path, out)

def lipsync_frames(voice_path, fps=30):
    """শব্দের জোর মেপে মুখের অবস্থা (approximate lip-sync)।"""
    voice, sr = read_wav(voice_path)
    per = int(sr / fps); frames = []
    for i in range(0, len(voice), per):
        seg = voice[i:i+per]
        rms = (sum(x*x for x in seg)/max(1,len(seg)))**0.5 if seg else 0
        frames.append("বন্ধ" if rms < 0.02 else "অল্প খোলা" if rms < 0.12 else "পুরো খোলা")
    return frames

def rms_db(path, start=0.0, end=None):
    s, sr = read_wav(path)
    seg = s[int(start*sr): int(end*sr) if end else len(s)]
    if not seg: return -99.0
    rms = (sum(x*x for x in seg)/len(seg))**0.5
    return round(20*math.log10(rms), 2) if rms > 0 else -99.0


def fit_samples(samples, sr, seconds):
    """Audio scene সময়ে বসাও, সৎ noteসহ। কাটাছাঁট লুকানো হয় না:
    - একটু লম্বা (<=18%): হালকা গতি বাড়িয়ে মেলানো (pitch সামান্য বদলায়)
    - অনেক লম্বা: শেষ ছাঁটা — note-এ স্পষ্ট, script ছোট করা উচিত
    - ছোট: শেষে নীরব বিরতি যোগ
    ফেরত (samples_22050, note)। Server-এর _fit_samples-এর বদলে এটা
    ব্যবহার করলে note sync plan-এ যাবে।"""
    if sr != SR and samples:
        n = max(1, int(len(samples) * SR / sr))
        samples = [samples[min(len(samples) - 1, int(i * sr / SR))]
                   for i in range(n)]
    want = max(1, int(seconds * SR))
    if len(samples) > want:
        ratio = len(samples) / want
        if ratio <= 1.18:
            return ([samples[min(len(samples) - 1, int(i * ratio))]
                     for i in range(want)],
                    f"হালকা গতি বাড়িয়ে scene-এ মেলানো ({ratio:.2f}x, pitch সামান্য বদলেছে)")
        cut = (len(samples) - want) / SR
        return (samples[:want],
                f"লম্বা হওয়ায় শেষের {cut:.1f} সেকেন্ড ছাঁটা — script ছোট করলে ভালো")
    if len(samples) < want:
        pad = (want - len(samples)) / SR
        return samples + [0.0] * (want - len(samples)), \
            f"শেষে {pad:.1f} সেকেন্ড স্বাভাবিক বিরতি"
    return samples, "ঠিক সময়ে"
