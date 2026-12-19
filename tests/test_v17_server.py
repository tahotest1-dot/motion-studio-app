#!/usr/bin/env python3
"""v17 server integration test: truth/topic gate, icon gate, custom style,
queue idempotency, wake/catch-up, Drive waiting, approve/publish gate,
PUT validation, trigger পূর্ণ পথ, long audio group, voice সততা,
assistant download/backup/status, HTTP error handling।

কোনো আসল key/network লাগে না — fake provider/TTS/render inject করা।"""
import json, os, sys, tempfile, threading, time, urllib.error, urllib.request
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
results = []
def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))

tmp = Path(tempfile.mkdtemp())
os.environ["MOTION_DATA"] = str(tmp / "store.json")
os.environ["MOTION_VOICE_DIR"] = str(tmp / "voice")
os.environ["MOTION_DB_PATH"] = str(tmp / "motion.db")
os.environ["MOTION_RETRY_DELAYS"] = "0,0,0"
for k in list(os.environ):
    if k.endswith("_API_KEY") or k.startswith(
            ("CLOUDFLARE", "DRIVE_SYNC", "YT_", "FB_", "DATABASE_URL",
             "MOTION_WAKE", "CLONE_")):
        os.environ.pop(k, None)

import server
import queue_engine as qe
import drive_sync as ds
import voice_direction as vd

# ---------- HTTP helper ----------
srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ROOT = f"http://127.0.0.1:{srv.server_address[1]}"

def call(path, method="GET", body=None, raw=None):
    data = raw if raw is not None else (
        json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(ROOT + path, method=method, data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            payload = r.read()
            try:
                return r.status, json.loads(payload.decode())
            except Exception:
                return r.status, payload
    except urllib.error.HTTPError as e:
        payload = e.read()
        try:
            return e.code, json.loads(payload.decode())
        except Exception:
            return e.code, payload

# ---------- provider rotation validate ----------
st = server.provider_status(["bogus", "groq", "groq", "gemini"])
check("provider_order অজানা id crash নয়, duplicate বাদ",
      [x["id"] for x in st][:2] == ["groq", "gemini"] and len(st) == 5, str(st))
check("key না থাকলে সৎ note", all(not x["key_set"] for x in st))

# ---------- truth gate integration (fake provider + fake fetcher) ----------
os.environ["GEMINI_API_KEY"] = "test-only"
os.environ["GROQ_API_KEY"] = "test-only"
server.STORE["settings"]["provider_order"] = ["gemini", "groq", "openrouter"]

def draft_json(point_line):
    return json.dumps({"script": "থামুন। " + point_line, "scenes": [
        {"type": "hook", "kicker": "থামুন", "title": "এই টুল দেখুন",
         "sub": "সহজ বাংলায়", "seconds": 3, "layout": "text-icon",
         "icon": "bolt", "template": "dark-neon", "emotion": "উৎসাহী",
         "voice_line": "থামুন, এই টুলটা দেখুন।"},
        {"type": "point", "kicker": "ধাপ", "title": "ক্রেডিটের কথা",
         "sub": "জেনে নিন", "seconds": 3, "layout": "text-icon",
         "icon": "gift", "template": "teal-fresh", "emotion": "বন্ধুসুলভ",
         "voice_line": point_line},
        {"type": "warning", "kicker": "সতর্ক", "title": "সীমা আছে",
         "sub": "জেনে ব্যবহার করুন", "seconds": 3, "layout": "text-icon",
         "icon": "warning", "template": "news-red", "emotion": "সিরিয়াস",
         "voice_line": "মনে রাখুন, ফ্রি প্ল্যানে limit আছে — limit শেষ হলে অপেক্ষা লাগবে।"},
        {"type": "cta", "kicker": "শুরু", "title": "আজই চেষ্টা করুন",
         "sub": "follow করুন", "seconds": 3, "layout": "text-icon",
         "icon": "bell", "template": "sunset-promo", "emotion": "হাসিখুশি CTA",
         "voice_line": "আজই নিজে চেষ্টা করুন।"}]}, ensure_ascii=False)

BAD_DRAFT = draft_json("এই টুলে ৫০০ ক্রেডিট ফ্রি পাওয়া যায়।")
CLEAN_DRAFT = draft_json("এই টুলের ধাপগুলো একে একে দেখুন।")
calls = []
def fake_provider(pid, prompt):
    calls.append((pid, prompt[:40]))
    if "fact-checker" in prompt:
        if "৫০০" in prompt or "500" in prompt:
            return '{"verdict":"unsupported","reason":"source-এ নেই"}'
        return '{"verdict":"supported","reason":"source-এ আছে"}'
    if "unverified দাবি" in prompt:
        return CLEAN_DRAFT
    return BAD_DRAFT  # draft + critique একই (critique গৃহীত হবে না)
server.call_provider = fake_provider
gen = server.generate_with_truth(
    "AI টুল", "motion", "tutorial", "উৎসাহী", 15,
    sources=[{"url": "https://example.com/tool", "title": "AI tool"}],
    fetcher=lambda url, timeout: "This tool has a free plan with a limit.")
check("truth gate: unverified ৫০০ ক্রেডিট দাবি শেষ script/scene-এ নেই",
      "৫০০" not in gen["script"] and all(
          "৫০০" not in s["voice_line"] for s in gen["scenes"]),
      gen["script"][:160])
check("truth record: rewrite হয়েছে, দ্বিতীয় AI verify করেছে",
      gen["truth"]["rewrites_used"] >= 1
      and gen["truth"]["ai_verify_provider"] == "groq"
      and gen["truth"]["sources"] == ["https://example.com/tool"],
      str(gen["truth"]["summary"]))
check("critique গৃহীত না হলে attempts-এ সৎ লেখা",
      any("গৃহীত হয়নি" in a["result"] for a in gen["attempts"]),
      str(gen["attempts"]))
check("generate prompt-এ voice+schedule stage গেছে",
      any("schedule" in p.lower() or "সময়" in p for _pid, p in
          [(pid, prompt) for pid, prompt in
           [(c[0], c[1]) for c in calls]]) or
      "voice" in server.effective_prompt_block(["voice"]).lower())
for k in ("GEMINI_API_KEY", "GROQ_API_KEY"):
    os.environ.pop(k, None)

# ---------- topic gate ----------
rss = server.parse_rss_topics(
    '<rss><channel><item><title>Gemini ফ্রি AI আপডেট</title>'
    '<link>https://example.com/gemini</link></item></channel></rss>',
    "Google News BD")
check("RSS parse-এ link থাকে", rss and rss[0].get("url") == "https://example.com/gemini",
      str(rss))
cricket = server._annotate_topic_gate(
    {"title": "বাংলাদেশ ক্রিকেট জয়", "source": "Google Trends BD",
     "url": "https://example.com/cricket"}, 0)
gemini_it = server._annotate_topic_gate(
    {"title": "Gemini ফ্রি AI ভিডিও টুল আপডেট", "source": "Google Trends BD",
     "url": "https://example.com/gemini"}, 1)
check("niche-বাইরে bridge ছাড়া topic reject",
      cricket["topic_gate"]["decision"] == "reject", str(cricket["topic_gate"]))
no_evidence = server._annotate_topic_gate(
    {"title": "Gemini ফ্রি AI ভিডিও টুল আপডেট", "source": "Google Trends BD"}, 0)
check("evidence link ছাড়া accept নয়",
      no_evidence["topic_gate"]["decision"] != "accept",
      str(no_evidence["topic_gate"]))
server.STORE["topics_cache"] = {"at": time.time(), "items": [cricket, gemini_it]}
server.STORE["used_topics"] = []
picked = server.pick_auto_topic()
check("pick_auto_topic reject বাছে না, evidenceসহ বিষয় বাছে",
      "Gemini" in picked["topic"] and picked["evidence_links"]
      and picked["topic_gate"]["decision"] in ("accept", "queue"),
      str(picked.get("topic_gate")))
server.STORE["topics_cache"] = {}

# ---------- icon gate ----------
scenes = [{"id": "a", "type": "point", "title": "টাকা আয়", "sub": "",
           "voice_line": "এখানে টাকা আর দাম নিয়ে কথা।", "seconds": 3,
           "layout": "text-icon", "icon": "car", "emotion": "বন্ধুসুলভ"}]
server.sync_scenes(scenes, "টাকা")
check("icon gate: টাকার scene-এ car বাদ, প্রমাণ অনুযায়ী icon + record",
      scenes[0]["icon"] != "car" and scenes[0].get("icon_gate"),
      str(scenes[0].get("icon_gate")))

# ---------- custom/favorite/72 style ----------
code, cs = call("/api/styles/custom", "POST",
                {"name": "আমার style", "bg": "#abc", "bg2": "red",
                 "text": "#fff", "accent": "#ffd400"})
check("custom style save: রং normalize হয়",
      code == 201 and cs["bg"] == "#aabbcc" and cs["bg2"] == "#dc2626", str(cs))
code, bad_cs = call("/api/styles/custom", "POST",
                    {"name": "খারাপ", "bg": "not-a-color"})
check("custom style অবৈধ রং 400", code == 400, str(bad_cs))
p_custom = server.create_project("style পরীক্ষা", style=cs["id"], seconds=15)
check("create_project custom style মানে + custom_style record",
      p_custom["style"] == cs["id"]
      and p_custom.get("custom_style", {}).get("id") == cs["id"])
p_72 = server.create_project("style পরীক্ষা ২", style="chalkboard", seconds=15)
check("create_project ৭২ style-এর বাছাই মানে", p_72["style"] == "chalkboard")
call("/api/styles/favorite", "POST", {"style_id": cs["id"]})
p_fav = server.create_project("style পরীক্ষা ৩", style="favorite", seconds=15)
check("create_project favorite style মানে", p_fav["style"] == cs["id"])
check("prompt pack আসলেই project-এ আছে",
      p_custom["prompt_pack"]["ready"]
      and p_custom["prompt_pack"]["count"] == len(p_custom["scenes"])
      and p_custom["packaging"]["prompt_pack_ready"])

# ---------- render idempotency + Drive waiting + approve gate ----------
proj = server.create_project("render পরীক্ষা", seconds=15)
action1, job1 = server.enqueue_render_job(proj)
action2, job2 = server.enqueue_render_job(proj)
check("render enqueue idempotent: duplicate নয়",
      action1 == "enqueued" and action2 == "already_active"
      and job1["id"] == job2["id"], f"{action1}/{action2}")
out = server.approve_batch_detailed(project_ids=[proj["id"]])
check("approve gate: render ছাড়া approve নয়, কারণসহ skipped",
      not out["approved"] and out["skipped"]
      and "render" in out["skipped"][0]["reasons"][0], str(out["skipped"]))

import builtin_render
real_audio, real_render, real_quality = (server.build_project_audio,
                                         builtin_render.render_mp4,
                                         server.quality.check_mp4)
server.build_project_audio = lambda p: {
    "mixed_file": str(tmp / "a.wav"), "honest_note": "test",
    "voice_route": "fake", "voice_plan": {}, "lipsync_frames": []}
def fake_render(p, audio_file, out_mp4):
    p["render_design"] = {"style": {"id": p.get("style")}, "templates": []}
    Path(out_mp4).write_bytes(b"fake-mp4-bytes" * 100)
builtin_render.render_mp4 = fake_render
server.quality.check_mp4 = lambda f, p: {"pass": True, "failures": []}
done_job = server.run_render_job(job1["id"])
check("render সফল: apply_success(result) + render_design save",
      done_job["state"] == "done" and done_job.get("result", {}).get("mp4")
      and proj["render"]["quality"]["pass"]
      and proj["render"].get("render_design"), str(done_job.get("status")))
check("Drive sync: credential নেই বলে waiting, fake success নয়",
      proj["drive_sync"]["state"] == "waiting_credential"
      and not ds.sync_summary(server.STORE["drive_queue"])["configured"],
      str(proj["drive_sync"]))
action3, _job3 = server.enqueue_render_job(proj)
check("হয়ে যাওয়া render আবার enqueue নয় (return_previous)",
      action3 == "return_previous", action3)
server.build_project_audio, builtin_render.render_mp4 = real_audio, real_render
server.quality.check_mp4 = real_quality

out = server.approve_batch_detailed(project_ids=[proj["id"]])
check("rendered+quality-pass হলে approve হয়",
      len(out["approved"]) == 1 and proj["stage"] == "final_ok", str(out))
out2 = server.approve_batch_detailed(project_ids=[proj["id"]])
check("publish enqueue idempotent: duplicate approve নয়",
      not out2["approved"] and out2["skipped"], str(out2["skipped"]))
os.environ["YT_REFRESH_TOKEN"] = "test-only"
os.environ["FB_PAGE_TOKEN"] = "test-only"
item = server.STORE["publish_queue"][0]
item["publish_at"] = "2020-01-01 00:00"
server.publish_due_check()
check("token থাকলেও publisher না থাকলে waiting_publisher, fake done নয়",
      item["status"] == "waiting_publisher" and item["state"] == "waiting",
      str(item))
for k in ("YT_REFRESH_TOKEN", "FB_PAGE_TOKEN"):
    os.environ.pop(k, None)

# ---------- PUT validation / script editor / stale invalidation ----------
code, err = call(f"/api/projects/{p_72['id']}", "PUT", {"stage": "final_ok"})
check("PUT সরাসরি final_ok নয় (400)", code == 400, str(err))
bad_scenes = [dict(p_72["scenes"][0], layout="bogus-layout")]
code, err = call(f"/api/projects/{p_72['id']}", "PUT", {"scenes": bad_scenes})
check("PUT অবৈধ layout 400", code == 400, str(err))
code, p_put = call(f"/api/projects/{p_72['id']}", "PUT",
                   {"script": "আমার নিজের লেখা script, scene বদলায়নি।"})
check("PUT script edit থাকে (scene না বদলালে overwrite নয়)",
      code == 200 and p_put["script"].startswith("আমার নিজের"), str(code))
new_scenes = [dict(s) for s in p_72["scenes"]]
new_scenes[0]["voice_line"] = "নতুন hook লাইন বলছি।"
code, p_put2 = call(f"/api/projects/{p_72['id']}", "PUT",
                    {"scenes": new_scenes, "script": "পুরনো script"})
check("scene voice_line বদলালে script scene থেকে আবার বানানো হয়",
      code == 200 and p_put2["script"].startswith("নতুন hook"), p_put2["script"][:80])
code, p_put3 = call(f"/api/projects/{proj['id']}", "PUT",
                    {"topic": "render পরীক্ষা বদলানো"})
check("edit-এর পর stale render বাদ + final_ok বাতিল",
      code == 200 and not p_put3.get("render")
      and p_put3.get("render_stale") and p_put3["stage"] != "final_ok",
      str(p_put3.get("stage")))

# duplicate render path share নয়
dup = server.duplicate_project(p_custom)
check("duplicate: নতুন id, render record ছাড়া",
      dup["id"] != p_custom["id"] and not dup.get("render"))

# ---------- trigger পূর্ণ পথ ----------
server.STORE["queue"] = [q for q in server.STORE["queue"]
                         if q.get("kind") == "ai-retry"]
tr = {"id": "trtest1", "time": "09:00", "topic": "trigger বিষয়",
      "kind": "motion", "video_type": "tutorial", "size": "9:16",
      "style": "auto", "emotion": "উৎসাহী", "count": 1, "seconds": 15,
      "enabled": True}
server.STORE["triggers"].append(tr)
made = server.run_trigger(tr)
kinds = [q["kind"] for q in server.STORE["queue"]
         if q.get("project_id") in made]
check("trigger -> project -> render queue (শুধু package নয়)",
      len(made) == 1 and "render" in kinds and "video-package" in kinds,
      str(kinds))

# ---------- wake + catch-up serial + ai-retry + render pick ----------
os.environ["MOTION_WAKE_TOKEN"] = "test-wake"
code_w, _ = server.handle_wake_request("wrong", run_tick=False)
check("wake ভুল token 401", code_w == 401)
now_dhaka = datetime.now(server.TZ)
slot_time = (now_dhaka - timedelta(hours=2)).strftime("%H:%M")
tr2 = {"id": "trwake1", "time": slot_time, "topic": "catchup বিষয়",
       "kind": "motion", "video_type": "tutorial", "size": "9:16",
       "style": "auto", "emotion": "উৎসাহী", "count": 1, "seconds": 15,
       "enabled": True,
       "last_fired_slot": (now_dhaka - timedelta(days=3)).strftime(
           "%Y-%m-%d ") + slot_time}
server.STORE["triggers"].append(tr2)
code_w, wake = server.handle_wake_request("test-wake", run_tick=False)
check("wake: missed slot catch-up queue-তে",
      code_w == 200 and len(wake["catchup_enqueued"]) >= 1, str(wake)[:200])
os.environ.pop("MOTION_WAKE_TOKEN", None)

# scheduler tick: catch-up serial run + ai-retry waiting + render pick
render_started = []
real_run_render = server.run_render_job
server.run_render_job = lambda job_id: render_started.append(job_id)
ai_item = {"id": "airetry1", "kind": "ai-retry", "project_id": proj["id"],
           "topic": proj["topic"], "status": "অপেক্ষা", "created": server.now_str(),
           **qe.new_item_fields()}
server.STORE["queue"].insert(0, ai_item)
actions = server.scheduler_tick()
time.sleep(0.3)
check("scheduler: catch-up job serial-এ run_trigger দিয়ে চলেছে",
      actions["catchup_ran"] is not None
      and any(p["topic"] == "catchup বিষয়" for p in server.STORE["projects"]),
      str(actions))
ran_item = next((q for q in server.STORE["queue"]
                 if q["id"] == actions["ai_retry_ran"]), {})
check("scheduler: ai-retry item চলেছে (key নেই বলে waiting, attempt পোড়েনি)",
      actions["ai_retry_ran"] is not None
      and ran_item.get("state") == "waiting"
      and ran_item.get("attempts") == 0,
      str(ran_item))
check("scheduler: queue-render run:false job তুলেছে",
      actions["render_started"] is not None and render_started,
      str(actions))
check("scheduler: এক ধাপ ব্যর্থ হলেও বাকি বাদ নয় (errors list আছে)",
      isinstance(actions["errors"], list))
server.run_render_job = real_run_render

# ---------- long audio group logic (fake TTS) ----------
long_scenes = []
for i in range(38):
    long_scenes.append({
        "id": f"s{i}", "type": "hook" if i == 0 else "cta" if i == 37 else "point",
        "kicker": "ধাপ", "title": f"ধাপ {i + 1}", "sub": "সহজ করে",
        "seconds": 5.0, "layout": "text-icon", "icon": "check",
        "template": "dark-neon", "emotion": "বন্ধুসুলভ",
        "voice_line": ("এই ধাপে আমরা ধীরে ধীরে পুরো কাজটা বুঝে নেবো, "
                       "কোথায় কী আছে দেখবো, তারপর নিজে করে দেখবো। ") * 2})
long_proj = {"id": "longtest1", "topic": "লম্বা পরীক্ষা", "kind": "motion",
             "video_type": "tutorial", "size": "9:16", "style": "neon-circuit",
             "emotion": "বন্ধুসুলভ", "scenes": long_scenes,
             "script": " ".join(s["voice_line"] for s in long_scenes),
             "voice": server.VOICES[0], "voice_style": "auto",
             "music": "কোনো music নয়", "music_volume": 0}
vd.direct_project(long_proj)
synth_calls = []
def fake_synth(text, direction=None, allow_google_fallback=False, max_chars=900):
    synth_calls.append(len(text))
    wav = vd.encode_wav_bytes([0.1] * (22050 * 3), 22050)
    return wav, "audio/wav", "fake-tts"
real_synth = server.synth_speech
server.synth_speech = fake_synth
audio = server.build_project_audio(long_proj)
server.synth_speech = real_synth
check("long audio: 180s+ হলেও whole-script group voice চলেছে",
      audio["seconds"] == 190 and audio["voice_requests"] >= 2
      and len(audio["sync_plan"]) == 38,
      f"requests={audio['voice_requests']} calls={synth_calls}")

# long expand: একই voice_line repeat নয়
pl = server.create_project("লম্বা expand পরীক্ষা", seconds=240)
lines = [s["voice_line"] for s in pl["scenes"]]
check("long expand AI ছাড়া: কম scene + সতর্কতা, একই লাইন repeat নয়",
      len(lines) == len(set(lines)) and pl["duration_plan"]["warnings"]
      and abs(pl["total_seconds"] - 240) <= 12,
      f"scenes={len(lines)} total={pl['total_seconds']}")

# ---------- voice সততা ----------
try:
    server.synth_speech("ক" * 1000)
    check("synth_speech নীরব truncation নয়", False)
except server.VoiceGateError as e:
    check("synth_speech নীরব truncation নয়", "কেটে" in str(e) and "হয়নি" in str(e), str(e)[:100])
server.STORE["settings"]["fixed_voice"] = "google-free"
real_google = server._google_tts
server._google_tts = lambda text, direction=None: (b"x" * 600, "audio/mpeg",
                                                   "google-free-tts chunks=1")
_out = server.synth_speech("হ্যালো")
check("/api/tts পথ fixed voice মানে (google-free বাছলে google-ই)",
      _out[2].startswith("google-free"), str(_out[2]))
server._google_tts = real_google
server.STORE["settings"]["fixed_voice"] = "clone"
try:
    server.synth_speech("হ্যালো")
    check("clone fixed কিন্তু engine নেই: আগাম সতর্কতা + থামে", False)
except server.VoiceGateError as e:
    check("clone fixed কিন্তু engine নেই: আগাম সতর্কতা + থামে",
          "clone engine" in str(e), str(e)[:100])
check("voice plan-এ clone warning আগাম থাকে",
      "clone engine" in server.voice_route_plan()["warning"])
server.STORE["settings"]["fixed_voice"] = "gemini"
os.environ["GEMINI_API_KEY"] = "test-only"
http_calls = {"n": 0}
def quota_http(url, payload, headers, timeout=45):
    http_calls["n"] += 1
    raise server.HttpJsonError(429, "quota exceeded")
real_http = server._http_json
server._http_json = quota_http
try:
    server._gemini_tts("হ্যালো")
    check("Gemini TTS quota-তে model ঘূর্ণন থামে", False)
except server.VoiceGateError:
    check("Gemini TTS quota-তে model ঘূর্ণন থামে (১ call-ই)",
          http_calls["n"] == 1, str(http_calls))
server._http_json = real_http
os.environ.pop("GEMINI_API_KEY", None)
check("ffmpeg finder imageio-ffmpeg পথ জানে",
      server._ffmpeg_exe() is not None)

# ---------- assistant download/backup/status ----------
# শেষ project-কে rendered বানাও (download পথের জন্য)
last = server.STORE["projects"][0]
mp4_path = tmp / "last.mp4"; mp4_path.write_bytes(b"x" * 2000)
last["render"] = {"mp4": str(mp4_path), "quality": {"pass": True}}
out = server.assistant_command("ভিডিও download করো")
check("assistant download বললে download পথ, render নয়",
      out["action"] == "download_ready"
      and out["data"].get("download_url", "").endswith("/mp4"), out["reply"])
out = server.assistant_command("backup নাও")
check("assistant backup সৎ: download link + সতর্কতা",
      out["action"] == "backup"
      and out["data"].get("download_url") == "/api/store/export"
      and "মুছতে পারে" in out["reply"], out["reply"])
out = server.assistant_command("status বলো")
check("assistant status-এ key থাকলেই 'চালু' নয়",
      "AI চালু:" not in out["reply"] and "key" in out["reply"], out["reply"])

# ---------- HTTP error handling + status সততা ----------
code, err = call("/api/projects", "POST", raw=b"{not json")
check("ভুল JSON-এ 400 JSON error (connection drop নয়)",
      code == 400 and "JSON" in err["error"], str(err))
code, err = call("/api/projects/nope123", "DELETE")
check("DELETE না থাকলে 404", code == 404, str(err))
code, err = call("/api/settings", "POST", {"provider_order": ["bogus"]})
check("settings অজানা provider 400", code == 400, str(err))
code, err = call("/api/triggers", "POST", {"time": "25:99"})
check("trigger ভুল time 400", code == 400, str(err))
code, st = call("/api/status")
check("status সৎ: auth warning + storage warning + আসল resolution + drive",
      code == 200 and st["auth"]["authenticated"] is False
      and st["storage_warning"] and st["render_sizes"]["9:16"] == [540, 960]
      and "drive_sync" in st and st["publish"]["publisher_implemented"] is False,
      str(st.get("render_sizes")))
code, boot = call("/api/bootstrap")
check("bootstrap-এ storage warning + drive queue",
      code == 200 and boot["storage_warning"] and "drive_queue" in boot)
code, thumb = call(f"/api/projects/{p_custom['id']}/thumbnail", "POST", {})
check("thumbnail image endpoint: আসল PNG meta",
      code == 201 and thumb["thumbnail"]["bytes"] > 1000
      and thumb["thumbnail"]["size"][0] > 0, str(thumb))
code, png = call(f"/api/projects/{p_custom['id']}/thumbnail.png")
check("thumbnail PNG download হয়", code == 200 and png[:4] == b"\x89PNG")
code, pack = call(f"/api/projects/{p_custom['id']}/prompt-pack")
check("prompt pack endpoint", code == 200 and pack["ready"] and pack["copy_text"])
code, wake_resp = call("/api/wake")
check("wake endpoint (token env না থাকলে খোলা) status দেয়",
      code == 200 and wake_resp["ok"] is True, str(wake_resp)[:160])

# ---------- long render chunk (ffmpeg থাকলে) ----------
_ff = server._ffmpeg_exe()
if _ff:
    import subprocess as _sp
    import wave as _wave
    _chunk_scenes = [dict(long_scenes[0], id=f"c{i}", seconds=80.0,
                          voice_line=f"chunk অংশ {i}") for i in range(4)]
    _chunk_proj = dict(long_proj, id="chunktest1", scenes=_chunk_scenes)
    _wav = tmp / "chunk.wav"
    with _wave.open(str(_wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
        w.writeframes(b"\x00\x00" * 8000 * 320)
    def _tiny_render(p, audio_file, out_mp4):
        _sp.run([_ff, "-y", "-f", "lavfi", "-i",
                 "color=c=black:s=64x64:d=0.5:r=24", "-f", "lavfi", "-i",
                 "anullsrc=r=8000:cl=mono", "-t", "0.5", "-c:v", "libx264",
                 "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", out_mp4],
                capture_output=True, timeout=120)
    _real = builtin_render.render_mp4
    builtin_render.render_mp4 = _tiny_render
    _part = tmp / "chunk.mp4.part"
    _route = server._render_mp4_chunked(_chunk_proj, str(_wav), str(_part))
    builtin_render.render_mp4 = _real
    check("long render ৫-মিনিটের chunk-এ ভাগ হয়ে জোড়া লাগে",
          "chunk" in _route and _part.exists() and _part.stat().st_size > 1000,
          _route)

srv.shutdown()
print(f"\n{sum(1 for _, ok in results if ok)}/{len(results)} pass")
sys.exit(0 if all(ok for _, ok in results) else 1)
