#!/usr/bin/env python3
"""v10: strict stage instructions (backend, editable) + research/packaging/gates."""
import json, os, sys, tempfile, threading, urllib.request
from pathlib import Path
BASE = Path(__file__).resolve().parent.parent
os.environ["MOTION_DATA"] = tempfile.mktemp(suffix=".json")
os.environ["MOTION_VOICE_DIR"] = tempfile.mkdtemp()
for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
    os.environ.pop(k, None)
sys.path.insert(0, str(BASE))
import instructions as ins
import server
from http.server import ThreadingHTTPServer

fails = []
def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" :: {extra}"))
    if not cond: fails.append(name)

# ৮ stage, প্রতিটার rules/gate/fail, doc ফাইল আছে
check("৮টা stage", len(ins.STAGE_ORDER) == 8)
check("প্রতি stage-এ নিয়ম+gate+fail",
      all(len(ins.STAGES[s]["rules"]) >= 8 and ins.STAGES[s]["gate"] and ins.STAGES[s]["fail"]
          for s in ins.STAGE_ORDER))
check("stage doc ফাইল backend-এ",
      all((BASE / "instructions" / f"{s}.md").exists() for s in ins.STAGE_ORDER))
check("prompt block-এ সব stage",
      all(ins.STAGES[s]["title"] in ins.prompt_block(ins.STAGE_ORDER) for s in ins.STAGE_ORDER))

# research scoring
good = ins.research_score("ফ্রি AI দিয়ে মোশন ভিডিও বানানো সহজ বাংলায়", "Google Trends BD", 0)
bad = ins.research_score("ক্রিকেট খেলা", "Google Trends BD", 0)
check("ভালো বিষয় score বেশি + verdict", good["score"] >= 70 and good["verdict"] == "এখনই বানাও", str(good))
check("নিচের বাইরের বিষয় বাদ/কম", bad["score"] < good["score"] and bad["verdict"] != "এখনই বানাও")
check("প্রমাণ সৎ (unknown, বানানো নয়)", good["evidence"]["competitor_views"] == "unknown")
check("keyword plan + ৫ angle", good["keyword_plan"]["primary"] and len(good["angles"]) == 5)

# project: research/packaging/quality/visual cues
p = server.create_project("ফ্রি AI দিয়ে ভিডিও বানানো", seconds=30)
check("project-এ research", p["research"]["score"] > 0 and p["research"]["chosen_angle"])
check("project-এ packaging", len(p["packaging"]["titles"]) == 5 and p["packaging"]["tags"]
      and p["packaging"]["thumbnail"]["text"] and p["packaging"]["pinned_comment"])
# draft-এ আসল voice হয়নি: voice stage unknown, pass দাবি নয়;
# direction audio stage-এ গোনা, জানা অংশে প্রায় পুরো নম্বর
q = p["quality"]
check("quality weighted gate সৎ (voice unknown)",
      q["hard_gates_ok"] and not q["passed"]
      and q["stage_scores"]["voice"] is None
      and q["stage_scores"]["audio_script_clone"] == 15
      and q["score"] >= 0.9 * q["score_max_known"], str(q))
check("stage score ভাঙন", set(p["quality"]["stage_scores"]) >=
      {"trending_research", "viral_script", "scene_icon_sync", "packaging"})
check("visual cue auto-detect", all(s.get("visual_cues") and s.get("detected_items")
      for s in p["scenes"]))
check("subtitle=voice sync", all(s["subtitle"] == s["voice_line"] for s in p["scenes"]))
check("instruction stages project-এ", p["instruction_stages"] == ins.STAGE_ORDER)

# editable instructions: যোগ/বদল/reset, prompt-এ প্রতিফলন
item = server.add_custom_instruction("প্রতি ভিডিওতে শেষে save করতে বলো", "viral_script")
check("custom instruction prompt-এ", "save করতে বলো" in server.effective_prompt_block(["viral_script"]))
server.save_instruction_edit("packaging", rules=["শুধু একটাই পরীক্ষার নিয়ম"])
eff = {x["id"]: x for x in server.effective_stages()}
check("stage নিয়ম বদলানো যায়", eff["packaging"]["rules"] == ["শুধু একটাই পরীক্ষার নিয়ম"]
      and eff["packaging"]["edited"])
server.save_instruction_edit("packaging", reset=True)
eff = {x["id"]: x for x in server.effective_stages()}
check("reset-এ default ফিরে", not eff["packaging"]["edited"]
      and len(eff["packaging"]["rules"]) >= 8)

# assistant
out = server.assistant_command("instruction দেখাও")
check("assistant instruction বলে", out["action"] == "instructions" and "৮ stage" in out["reply"], out["reply"])
out = server.assistant_command("instruction যোগ করো: thumbnail-এ বড় লেখা রাখো")
check("assistant দিয়ে instruction যোগ", out["action"] == "instruction_added", out["reply"])
out = server.assistant_command("packaging দেখাও")
check("assistant packaging বলে", out["action"] == "packaging" and "Title:" in out["reply"])
out = server.assistant_command("research দেখাও")
check("assistant research প্রমাণ বলে", out["action"] == "research" and "/100" in out["reply"])

# API
srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_address[1]
def call(path, method="GET", body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())
d = call("/api/instructions")
check("API instructions ৮ stage", len(d["stages"]) == 8 and d["custom_instructions"])
d = call("/api/instructions/custom", "POST", {"text": "পরীক্ষার নিয়ম", "stage": "voice"})
cid = d["instruction"]["id"]
check("API custom যোগ", bool(cid))
d = call(f"/api/instructions/custom/{cid}", "DELETE")
check("API custom বাদ", d["deleted"] == 1)
d = call("/api/instructions/viral_script", "POST", {"rules": ["এক লাইন নিয়ম"]})
check("API stage বদল", d["stage"]["rules"] == ["এক লাইন নিয়ম"])
d = call("/api/instructions/viral_script", "POST", {"reset": True})
check("API stage reset", not d["stage"]["edited"])
d = call("/api/status")
check("status-এ instructions", d["instructions"]["stages"] == 8)
home = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10).read().decode()
check("home পরিষ্কার + settings-এ editor", "instrEditor" in home and "Assistant" in home)
srv.shutdown()
print(f"\n{ 'সব pass' if not fails else 'FAIL: '+str(fails)}")
sys.exit(1 if fails else 0)
