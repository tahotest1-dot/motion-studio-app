#!/usr/bin/env python3
"""v17 truth check: claim যাচাই + rewrite/drop loop + topic gate + rotation
helper। কোনো network/key লাগে না — fake fetcher/callable inject করা।"""
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
results = []
def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))

import truth_check as tc

SRC = "https://example.com/gemini-free"
GOOD = ("Gemini free plan: 100 credits per day, limit resets daily. "
        "Price of Pro is 20 dollar per month. Updated January 2026, "
        "new feature now supports video.")

def scenes_of(*lines):
    return [{"id": f"s{i}", "type": "point", "kicker": "", "title": "শিরোনাম",
             "sub": "", "seconds": 3.5, "layout": "text-icon", "icon": "bolt",
             "template": None, "emotion": "বন্ধুসুলভ", "voice_line": ln}
            for i, ln in enumerate(lines)]

# ---------- claim বের করা ----------
sc = scenes_of(
    "Gemini ফ্রি প্ল্যানে দিনে ১০০ ক্রেডিট পাবেন।",
    "Pro নিলে মাসে ২০ ডলার খরচ হবে।",
    "জানুয়ারি ২০২৬-এ নতুন ফিচার এসেছে, এখন ভিডিও সাপোর্ট করে।",
    "মাত্র ৩টা ধাপে শিখুন।",
    "ভালো লাগলে subscribe করুন।")
claims = tc.extract_claims(sc, " ".join(s["voice_line"] for s in sc),
                           sources=[SRC])
kinds = [c["kind"] for c in claims]
check("claim বের হয়েছে: free_limit/price/date-বা-feature",
      "free_limit" in kinds and "price" in kinds and
      any(k in kinds for k in ("date", "feature")), str(kinds))
check("script+scene একই বাক্য একবারই", len(claims) == 4, str(len(claims)))
check("গঠনমূলক সংখ্যা (৩টা ধাপ) needs_source নয়",
      any(c["kind"] == "number" and not c["needs_source"] for c in claims))
check("একটাই source থাকলে claim-এ বসেছে",
      all(c["source_url"] == SRC for c in claims if c["needs_source"]))
check("Bangla সংখ্যা normalize (১০০->100, ২০->20)",
      any("100" in c["numbers"] for c in claims) and
      any("20" in c["numbers"] for c in claims))

# অনেক source: snippet মিললে সেটা, না মিললে অনুমান নয়
multi = tc.extract_claims(
    scenes_of("Gemini ফ্রি প্ল্যানে দিনে ১০০ ক্রেডিট।", "ChatGPT ফ্রি সীমা আছে।"),
    sources=[{"url": "https://a.example/g", "snippet": "Gemini 100 credits"},
             {"url": "https://b.example/other", "snippet": "unrelated page"}])
check("snippet মিললে ঠিক source বাছে",
      multi[0]["source_url"] == "https://a.example/g")
check("কোনো source না মিললে source_url None (অনুমান নয়)",
      multi[1]["source_url"] is None)

# ---------- যাচাই: pass / mismatch / link fail / timeout / no source ----------
def fetcher_ok(url, timeout):
    return {"ok": True, "url": url, "final_url": url, "status": 200,
            "content_type": "text/html", "text": GOOD, "reason": "ok"}

recs = tc.verify_claims(claims, fetcher=fetcher_ok)
strong = [r for r in recs if r["needs_source"]]
check("সব মিললে verified", all(r["status"] == "verified" for r in strong),
      str([(r["text"][:20], r["status"], r["reason"]) for r in strong]))
check("গঠনমূলক claim not_required",
      any(r["status"] == "not_required" for r in recs))
check("record JSON-যোগ্য", bool(json.dumps(recs, ensure_ascii=False)))

recs = tc.verify_claims(claims, fetcher=lambda u, t: "সম্পূর্ণ অন্য পেজ, কিছুই নেই")
check("content না মিললে unverified (content_mismatch)",
      all(r["status"] == "unverified" and r["reason"] == "content_mismatch"
          for r in recs if r["needs_source"]))

def fetcher_404(url, timeout):
    return {"ok": False, "url": url, "final_url": url, "status": 404,
            "content_type": "", "text": "", "error": "HTTP 404",
            "reason": "http_error"}
recs = tc.verify_claims(claims, fetcher=fetcher_404)
check("link fail (404) হলে unverified, কারণ record-এ",
      all(r["status"] == "unverified" and r["reason"] == "http_error"
          for r in recs if r["needs_source"]))

def fetcher_timeout(url, timeout):
    raise TimeoutError("timed out")
recs = tc.verify_claims(claims, fetcher=fetcher_timeout)
check("timeout হলে unverified (ঝুলে থাকে না)",
      all(r["status"] == "unverified" and r["reason"] == "timeout"
          for r in recs if r["needs_source"]))

no_src = tc.extract_claims(scenes_of("Gemini ফ্রি প্ল্যানে দিনে ১০০ ক্রেডিট।"))
recs = tc.verify_claims(no_src, fetcher=fetcher_ok)
check("source link না থাকলে unverified (no_source)",
      recs[0]["status"] == "unverified" and recs[0]["reason"] == "no_source")

# মোট budget: 0 budget হলে fetch-ই হয় না
called = []
recs = tc.verify_claims(claims, total_budget_s=0,
                        fetcher=lambda u, t: called.append(u) or GOOD)
check("budget শেষ হলে fetch নয়, budget_exhausted",
      not called and all(r["reason"] == "budget_exhausted"
                         for r in recs if r["needs_source"]))

# একই URL একবারই fetch (cache)
calls = []
tc.verify_claims(claims, fetcher=lambda u, t: calls.append(u) or GOOD)
check("একই link একবারই খোলা হয়", len(calls) == 1, str(calls))

# ---------- second-AI hook ----------
recs = tc.verify_claims(claims, fetcher=fetcher_ok,
                        ai_verify=lambda p: '{"verdict":"unsupported","reason":"সংখ্যা মেলে না"}')
check("second-AI unsupported বললে token মিললেও unverified",
      all(r["status"] == "unverified" and r["reason"] == "ai_unsupported"
          for r in recs if r["needs_source"]))

def ai_boom(prompt):
    raise RuntimeError("quota")
recs = tc.verify_claims(claims, fetcher=fetcher_ok, ai_verify=ai_boom)
check("second-AI fail করলে link/content মিলেই সিদ্ধান্ত, record-এ সৎ নোট",
      all(r["status"] == "verified" and r["ai"]["verdict"] == "error"
          for r in recs if r["needs_source"]))

recs = tc.verify_claims(claims, fetcher=lambda u, t: "অন্য পেজ",
                        ai_verify=lambda p: '{"verdict":"supported","reason":"ঠিক আছে"}')
check("AI supported হলেও content না মিললে pass নয়",
      all(r["status"] == "unverified" for r in recs if r["needs_source"]))

recs = tc.verify_claims(claims, fetcher=fetcher_ok,
                        ai_verify=lambda p: '{"verdict":"supported","reason":"মিলেছে"}')
check("content মিল + AI supported = verified",
      all(r["status"] == "verified" for r in recs if r["needs_source"]))

# ---------- fetch_source সীমা (network ছাড়া: bad url / private IP) ----------
check("private IP link বাতিল", tc.fetch_source("http://127.0.0.1/admin")
      ["reason"] == "bad_url")
check("localhost বাতিল", tc.fetch_source("http://localhost:8000/")
      ["reason"] == "bad_url")
check("http/https ছাড়া বাতিল", tc.fetch_source("file:///etc/passwd")
      ["reason"] == "bad_url")

# fetch_source: content-type / size / HTML ছাড়ানো (fake opener, network নয়)
class FakeResp:
    def __init__(self, body, ctype="text/html; charset=utf-8", status=200):
        self._body, self.status = body, status
        self.headers = {"Content-Type": ctype}
    def read(self, n=-1):
        return self._body[:n] if n and n > 0 else self._body
    def geturl(self):
        return "https://example.com/final"
    def getcode(self):
        return self.status
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False

class FakeOpener:
    def __init__(self, resp):
        self.resp = resp
    def open(self, req, timeout=None):
        return self.resp

r = tc.fetch_source("https://example.com/a",
                    opener=FakeOpener(FakeResp(b"%PDF-1.4", "application/pdf")))
check("content-type সীমা: PDF পড়া নয়", r["reason"] == "content_type")
r = tc.fetch_source("https://example.com/a", max_bytes=10,
                    opener=FakeOpener(FakeResp(b"x" * 50, "text/plain")))
check("size সীমা: বড় content বাতিল", r["reason"] == "too_large")
r = tc.fetch_source("https://example.com/a", opener=FakeOpener(FakeResp(
    "<html><script>evil()</script><body><p>Gemini free 100 credits</p>"
    "</body></html>".encode())))
check("HTML থেকে script বাদ দিয়ে text",
      r["ok"] and "100 credits" in r["text"] and "evil" not in r["text"]
      and r["final_url"] == "https://example.com/final")

# redirect সীমা: handler সরাসরি
import urllib.error as _ue
import urllib.request as _ur
handler = tc._RedirectLimit(2)
try:
    for _ in range(3):
        handler.redirect_request(_ur.Request("https://example.com/a"),
                                 None, 302, "Found", {},
                                 "https://example.com/b")
    check("redirect সীমা পার হলে থামে", False)
except _ue.HTTPError:
    check("redirect সীমা পার হলে থামে", handler.count == 3)

# ---------- truth_gate: pass / rewrite সফল / 2 rewrite পর drop ----------
good_sc = scenes_of("Gemini ফ্রি প্ল্যানে দিনে ১০০ ক্রেডিট পাবেন।",
                    "ভালো লাগলে subscribe করুন।")
out = tc.truth_gate(" ".join(s["voice_line"] for s in good_sc), good_sc,
                    sources=[SRC], fetcher=fetcher_ok)
check("সব ঠিক থাকলে pass, rewrite/drop ছাড়া",
      out["ok"] and out["passed_without_drop"] and out["rewrites_used"] == 0
      and not out["dropped"])

bad_sc = scenes_of("Gemini ফ্রি প্ল্যানে দিনে ৯৯৯৯ ক্রেডিট পাবেন।",
                   "ভালো লাগলে subscribe করুন।")
orig_voice = bad_sc[0]["voice_line"]
tries = {"n": 0}
def rewrite_fixes(script, scenes, unverified, attempt):
    tries["n"] += 1
    scenes[0]["voice_line"] = "Gemini ফ্রি প্ল্যানে দিনে ১০০ ক্রেডিট পাবেন।"
    return " ".join(s["voice_line"] for s in scenes), scenes
out = tc.truth_gate(" ".join(s["voice_line"] for s in bad_sc), bad_sc,
                    sources=[SRC], fetcher=fetcher_ok, rewrite=rewrite_fixes)
check("rewrite-এ ঠিক হলে pass, drop নয়",
      out["passed_without_drop"] and out["rewrites_used"] == 1
      and not out["dropped"] and "১০০" in out["script"])
check("caller-এর scenes বদলায়নি", bad_sc[0]["voice_line"] == orig_voice)

def rewrite_never(script, scenes, unverified, attempt):
    return script, scenes  # কিছুই ঠিক করে না
out = tc.truth_gate(" ".join(s["voice_line"] for s in bad_sc), bad_sc,
                    sources=[SRC], fetcher=fetcher_ok, rewrite=rewrite_never)
check("2 rewrite পরও unverified থাকলে বাক্য বাদ, script এগিয়ে যায়",
      out["ok"] and not out["passed_without_drop"]
      and out["rewrites_used"] == 2 and len(out["dropped"]) == 1
      and "৯৯৯৯" not in out["script"]
      and "subscribe" in out["script"], str(out["summary"]))
check("drop-এর পর scene খালি নয় (নিরপেক্ষ লাইন/title)",
      all(s["voice_line"].strip() for s in out["scenes"]))
check("history-তে প্রতিটা ধাপের record",
      [h["action"] for h in out["history"]] ==
      ["verify", "rewrite", "verify_after_rewrite", "rewrite",
       "verify_after_rewrite", "drop_unverified"],
      str([h["action"] for h in out["history"]]))
check("পুরো ফল JSON-যোগ্য (project-এ রাখা যায়)",
      bool(json.dumps(out, ensure_ascii=False)))

out = tc.truth_gate("Gemini ফ্রি প্ল্যানে দিনে ৯৯৯৯ ক্রেডিট।", bad_sc,
                    sources=[SRC], fetcher=fetcher_404)  # rewrite নেই
check("rewrite callable না থাকলে সরাসরি drop, আটকায় না",
      out["ok"] and out["rewrites_used"] == 0 and out["dropped"])

def rewrite_boom(script, scenes, unverified, attempt):
    raise RuntimeError("AI limit")
out = tc.truth_gate(" ".join(s["voice_line"] for s in bad_sc), bad_sc,
                    sources=[SRC], fetcher=fetcher_ok, rewrite=rewrite_boom)
check("rewrite fail করলেও drop দিয়ে এগোয়, কারণ history-তে",
      out["ok"] and out["dropped"] and
      any(h["action"] == "rewrite_failed" for h in out["history"]))

# ---------- topic gate ----------
research = {"score": 82, "verdict": "এখনই বানাও",
            "breakdown": {"niche_fit": 22}, "evidence": {"source": "news"}}
g = tc.topic_gate("ফ্রি AI টুল", research=research,
                  evidence_links=["https://example.com/news"])
check("ভালো score + evidence = accept",
      g["decision"] == "accept" and g["effective_score"] == 82)
g = tc.topic_gate("ফ্রি AI টুল", research=research)
check("evidence link না থাকলে score কমে (-15) ও accept নয়",
      g["decision"] == "queue" and g["effective_score"] == 67
      and g["penalties"][0]["points"] == -15, str(g))
g = tc.topic_gate({"title": "ক্রিকেট ম্যাচ", "source": "trends", "score": 2,
                   "research_score": 85},
                  research={"score": 85, "breakdown": {"niche_fit": 0}},
                  evidence_links=["https://example.com/cricket"])
check("niche-বাইরে, bridge নেই = reject (score ভালো হলেও)",
      g["decision"] == "reject" and g["niche"] == "off")
g = tc.topic_gate({"title": "ক্রিকেট ভিডিও AI দিয়ে বানানো", "score": 2},
                  research={"score": 85, "breakdown": {"niche_fit": 0}},
                  evidence_links=["https://example.com/cricket"],
                  bridge={"benefit": "AI ভিডিও বানানো শেখায়, দর্শকের কাজে লাগে"})
check("niche-বাইরে কিন্তু bridge + evidence + score = accept",
      g["decision"] == "accept" and g["bridge"])
g = tc.topic_gate("ফ্রি AI টুল", research={"score": 40,
                                          "breakdown": {"niche_fit": 20}},
                  evidence_links=["https://example.com/x"])
check("কম score = reject", g["decision"] == "reject")
g = tc.topic_gate("ফ্রি AI টুল", research={"score": 60,
                                          "breakdown": {"niche_fit": 20}},
                  evidence_links=["https://example.com/x"])
check("মাঝারি score = queue", g["decision"] == "queue")
g = tc.topic_gate({"title": "Gemini ফ্রি টুল", "score": 14,
                   "url": "https://example.com/g"})
check("শুধু score_topic + link থাকলে gate সিদ্ধান্ত দেয়",
      g["decision"] == "accept" and g["score_scale"] == "score_topic")
g = tc.topic_gate("অজানা বিষয়")
check("score-ই না থাকলে queue (ভুয়া accept নয়)", g["decision"] == "queue")

# ---------- rotation helper ----------
check("rotation_order: অজানা বাদ, duplicate বাদ, বাদ-পড়া শেষে",
      tc.rotation_order(["groq", "purono-provider", "groq"],
                        ["gemini", "groq", "openrouter"]) ==
      ["groq", "gemini", "openrouter"])
check("rotation_order: order না থাকলে known ক্রম",
      tc.rotation_order(None, ["gemini", "groq"]) == ["gemini", "groq"])

check("Gemini: সব text part জোড়া, thought বাদ",
      tc.extract_gemini_text({"candidates": [{"content": {"parts": [
          {"text": "চিন্তা", "thought": True}, {"text": "{\"a\":"},
          {"text": "1}"}]}}]}) == '{"a":1}')
try:
    tc.extract_gemini_text({"promptFeedback": {"blockReason": "SAFETY"}})
    check("Gemini block হলে ProviderError কারণসহ", False)
except tc.ProviderError as e:
    check("Gemini block হলে ProviderError কারণসহ", "SAFETY" in str(e))

try:
    tc.extract_chat_text({"error": {"message": "rate limited", "code": 429},
                          "choices": []}, "openrouter")
    check("OpenRouter 200+error body ধরতে পারে", False)
except tc.ProviderError as e:
    check("OpenRouter 200+error body ধরতে পারে",
          e.status == 429 and "rate limited" in str(e))
try:
    tc.extract_chat_text({"choices": [{"message": {"content": None},
                                       "finish_reason": "length"}]}, "groq")
    check("content=None হলে ProviderError (None ফেরত নয়)", False)
except tc.ProviderError:
    check("content=None হলে ProviderError (None ফেরত নয়)", True)

seen = {}
def fake_http(url, payload, headers, timeout):
    seen.update(url=url, payload=payload, headers=headers)
    return {"choices": [{"message": {"content": "ঠিক আছে"}}]}
out = tc.call_provider_fixed(
    "openrouter", "prompt",
    env={"OPENROUTER_API_KEY": '  "quote-সহ-key"  '}, http_json=fake_http)
check("quote/space-সহ key ছাড়িয়ে পাঠায় (server.py-র bug ঠিক)",
      out == "ঠিক আছে" and
      seen["headers"]["Authorization"] == "Bearer quote-সহ-key")
check("OpenRouter-এ HTTP-Referer/X-Title + max_tokens যায়",
      "HTTP-Referer" in seen["headers"] and seen["payload"]["max_tokens"] > 0)

def fake_gemini(url, payload, headers, timeout):
    seen.update(url=url, payload=payload, headers=headers)
    return {"candidates": [{"content": {"parts": [{"text": "উত্তর"}]}}]}
out = tc.call_provider_fixed("gemini", "prompt",
                             env={"GEMINI_API_KEY": "k",
                                  "GEMINI_MODEL": ' "gemini-3.5-flash-lite" '},
                             http_json=fake_gemini)
check("Gemini model নাম quote/space ছাড়ানো, URL ঠিক",
      out == "উত্তর" and "models/gemini-3.5-flash-lite:generateContent"
      in seen["url"])
try:
    tc.call_provider_fixed("groq", "p", env={}, http_json=fake_http)
    check("key না থাকলে ProviderError", False)
except tc.ProviderError:
    check("key না থাকলে ProviderError", True)
try:
    tc.call_provider_fixed("ajana", "p", env={}, http_json=fake_http)
    check("অজানা provider-এ ProviderError", False)
except tc.ProviderError:
    check("অজানা provider-এ ProviderError", True)

print(f"\n{sum(1 for _, ok in results if ok)}/{len(results)} pass")
sys.exit(0 if all(ok for _, ok in results) else 1)
