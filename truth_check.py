#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v17 truth check: script-এর claim যাচাই, topic quality gate, AI rotation helper।

কেন আলাদা module: server.py-র draft তৈরি (generate/parse_ai_scenes), মিথ্যা-দাবি
sanitizer (motion_design.sanitize_claims) আর topic scoring (server.score_topic +
instructions.research_score) যেমন আছে তেমনই থাকবে। এই module তার ওপরে বসে:

1) scene/script থেকে যাচাইযোগ্য claim (সংখ্যা, দাম, free/limit, তারিখ, feature
   দাবি) বের করে, source link খুলে (urllib, মোট budget + per-link timeout,
   redirect/content-type/size সীমা) content-এর সাথে মূল শব্দ/সংখ্যা মেলায়।
   Link না খুললে বা না মিললে claim unverified — ভুয়া pass নয়।
2) Second-AI hook: caller callable দিলে (prompt -> text) claim বনাম source
   content মেলানো হয়। Callable না থাকলে/fail করলে শুধু link/content মিলের
   ওপর সৎ সিদ্ধান্ত, record-এ তা লেখা থাকে।
3) Rewrite loop: caller-এর rewrite callable দিয়ে সর্বোচ্চ 2 বার; তারপরও
   unverified claim থাকলে সেই বাক্য বাদ দিয়ে script এগিয়ে যায় (আটকায় না)।
   প্রতিটা ধাপের record return হয়, project-এ রাখা যায় (সব JSON-যোগ্য)।
4) Topic gate: বর্তমান score/research_score-এর ওপর accept/queue/reject
   সিদ্ধান্ত (duplicate scoring নয়)। Niche-বাইরের topic শুধু cross-niche
   bridge হলে; evidence link না থাকলে effective score কমে।
5) AI rotation helper: server.call_provider-এর পথে পাওয়া bug ঠিক করা
   drop-in বিকল্প (server.py বদলানো হয়নি; integration আলাদা ধাপ)।

Data shape (server.py থেকে):
- scenes: [{"id","type","kicker","title","sub","seconds","layout","icon",
  "template","emotion","voice_line"}]; script: পুরো voiceover string।
- trending item: {"title","source","score"(score_topic, ছোট সংখ্যা),
  "research_score"(/100),"verdict"} — লক্ষ্য করুন, এতে কোনো link নেই।
- research: instructions.research_score() -> {"score"(/100),"verdict",
  "breakdown":{"niche_fit"(0-25),...},"evidence":{...}}।
"""
import copy
import html as _html
import ipaddress
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

__all__ = [
    "extract_claims", "verify_claims", "fetch_source", "truth_gate",
    "topic_gate", "ProviderError", "call_provider_fixed", "rotation_order",
    "extract_gemini_text", "extract_chat_text",
]

# ---------------------------------------------------------------- claim বের করা
_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_SENT_SPLIT = re.compile(r"(?<=[।!?])\s+|\n+")
# সংখ্যা + একক থাকলেই শক্ত claim; শুধু "৩টা ধাপ" জাতীয় গঠনমূলক সংখ্যা নয়।
_NUM_UNIT = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*(%|শতাংশ|টাকা|ডলার|৳|\$|gb|mb|tb|ক্রেডিট|credit|"
    r"বার|দিন|মাস|বছর|ঘণ্টা|ভিউ|view|subscriber|সাবস্ক্রাইবার|follower|"
    r"fps|resolution|রেজোলিউশন|p\b|k\b|লাখ|কোটি|হাজার|million|billion)",
    re.I)
_ANY_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_PRICE = re.compile(r"(টাকা|৳|\$|ডলার|dollar|দাম|খরচ|price|cost|মাসে\s*\d|"
                    r"per\s*month|/month|subscription|সাবস্ক্রিপশন)", re.I)
_FREE_LIMIT = re.compile(
    r"(ফ্রি|free|বিনামূল্যে|limit|সীমা|unlimited|আনলিমিটেড|watermark|"
    r"ওয়াটারমার্ক|quota|কোটা|credit|ক্রেডিট|trial|ট্রায়াল)", re.I)
_DATE = re.compile(
    r"(\b20\d{2}\b|জানুয়ারি|ফেব্রুয়ারি|মার্চ|এপ্রিল|মে|জুন|জুলাই|আগস্ট|"
    r"সেপ্টেম্বর|অক্টোবর|নভেম্বর|ডিসেম্বর|january|february|march|april|may|"
    r"june|july|august|september|october|november|december|তারিখ|"
    r"আজই\s*(?:এসেছে|launch|release)|নতুন\s*আপডেট)", re.I)
_FEATURE = re.compile(
    r"(নতুন\s*ফিচার|feature|এখন\s*(?:থেকে\s*)?.{0,30}(?:পারবেন|পারবে|যাবে)|"
    r"যোগ\s*হয়েছে|আপডেট\s*এসেছে|launch|release|রিলিজ|লঞ্চ|support\s*করে|"
    r"সাপোর্ট|can\s+now|now\s+supports|available)", re.I)
_URL_IN_TEXT = re.compile(r"https?://[^\s)\"'<>]+", re.I)
# Bangla claim শব্দ -> English source-এ সম্ভাব্য রূপ (content মেলানোর জন্য)
_SYNONYMS = {
    "ফ্রি": ["free"], "বিনামূল্যে": ["free"], "সীমা": ["limit"],
    "ওয়াটারমার্ক": ["watermark"], "টাকা": ["taka", "bdt", "tk"],
    "ডলার": ["dollar", "$", "usd"], "ক্রেডিট": ["credit"],
    "আপডেট": ["update"], "ফিচার": ["feature"], "দিন": ["day"],
    "মাস": ["month"], "বছর": ["year"], "বার": ["times", "per"],
    "ভিউ": ["view"], "সাবস্ক্রাইবার": ["subscriber"],
}
_STOP = {"the", "and", "for", "with", "this", "that", "you", "your", "will",
         "now", "can", "are", "from", "এই", "আর", "করে", "হবে", "দিয়ে",
         "থেকে", "জন্য", "একটা", "সহজ", "বাংলায়", "দেখুন", "করুন"}


def _norm(text):
    """মেলানোর জন্য normalize: Bangla সংখ্যা->Latin, ছোট হাত, সংখ্যার কমা বাদ।"""
    t = str(text or "").translate(_BN_DIGITS).lower()
    t = re.sub(r"(\d),(?=\d)", r"\1", t)
    return t


def _numbers(text):
    out = []
    for m in _ANY_NUM.finditer(_norm(text)):
        n = m.group(0)
        if n.endswith(".0"):
            n = n[:-2]
        if n not in out:
            out.append(n)
    return out


def _key_tokens(sentence):
    """Claim-এর মূল শব্দ: Latin নাম/শব্দ + synonym-সহ Bangla keyword।"""
    toks = []
    for w in re.findall(r"[a-z][a-z0-9.+-]{2,}", _norm(sentence)):
        if w not in _STOP and w not in toks:
            toks.append(w)
    for bn, ens in _SYNONYMS.items():
        if bn in sentence:
            for e in ens:
                if e not in toks:
                    toks.append(e)
    return toks


def _sentences(text):
    return [s.strip() for s in _SENT_SPLIT.split(str(text or "")) if s.strip()]


def _classify(sentence):
    """(kind, needs_source) — শক্ত claim-এর source লাগবে, গঠনমূলক সংখ্যার নয়।"""
    s = sentence.translate(_BN_DIGITS)
    if _PRICE.search(s) and _ANY_NUM.search(s):
        return "price", True
    if _FREE_LIMIT.search(s):
        return "free_limit", True
    if _DATE.search(s):
        return "date", True
    if _NUM_UNIT.search(s):
        return "number", True
    if _FEATURE.search(s):
        return "feature", True
    if _ANY_NUM.search(s):
        return "number", False  # যেমন "৩টা ধাপ" — script-এর গঠন, তথ্য-দাবি নয়
    return None, False


def _source_list(sources):
    """sources: [url str | {"url"/"link"/"href", "title"?, "snippet"/"text"?}]"""
    out = []
    for s in sources or []:
        if isinstance(s, str) and s.strip():
            out.append({"url": s.strip(), "title": "", "snippet": ""})
        elif isinstance(s, dict):
            url = str(s.get("url") or s.get("link") or s.get("href") or "").strip()
            if url:
                out.append({"url": url, "title": str(s.get("title") or ""),
                            "snippet": str(s.get("snippet") or s.get("text") or "")})
    return out


def _pick_source(claim_text, numbers, tokens, sources):
    """কোন source এই claim-এর: snippet/title-এ সংখ্যা/মূল শব্দ মিললে সেটা;
    একটাই source থাকলে সেটা; অনেকগুলো থাকলে মিল ছাড়া অনুমান নয় (None)।"""
    if not sources:
        return None
    if len(sources) == 1:
        return sources[0]["url"]
    best, best_score = None, 0
    for src in sources:
        hay = _norm(src["title"] + " " + src["snippet"] + " " + src["url"])
        score = sum(3 for n in numbers if n in hay) + \
            sum(1 for t in tokens if t in hay)
        if score > best_score:
            best, best_score = src["url"], score
    return best if best_score > 0 else None


def extract_claims(scenes=None, script="", sources=None):
    """scene (voice_line/title/sub/kicker) + script থেকে claim list।

    প্রতিটা claim: {"id","text"(বাক্য),"scene_id","scene_index","field",
    "kind","needs_source","numbers","tokens","source_url"}।
    Scene-এ নিজের "source_url"/"url"/"link" থাকলে সেটাই আগে; বাক্যে URL
    থাকলে সেটা; না হলে sources থেকে মিলিয়ে বাছা হয়।
    একই বাক্য script ও scene দুই জায়গায় থাকলে একবারই (scene অগ্রাধিকার)।
    """
    srcs = _source_list(sources)
    claims, seen = [], set()

    def add(sentence, scene_id, scene_index, field, scene_url):
        kind, needs = _classify(sentence)
        if not kind:
            return
        key = _norm(sentence)
        if key in seen:
            return
        seen.add(key)
        numbers, tokens = _numbers(sentence), _key_tokens(sentence)
        in_text = _URL_IN_TEXT.search(sentence)
        url = scene_url or (in_text.group(0).rstrip("।.,") if in_text else None) \
            or _pick_source(sentence, numbers, tokens, srcs)
        claims.append({
            "id": f"c{len(claims) + 1}", "text": sentence,
            "scene_id": scene_id, "scene_index": scene_index, "field": field,
            "kind": kind, "needs_source": needs, "numbers": numbers,
            "tokens": tokens, "source_url": url,
        })

    for i, s in enumerate(scenes or []):
        if not isinstance(s, dict):
            continue
        scene_url = str(s.get("source_url") or s.get("url") or
                        s.get("link") or "").strip() or None
        for field in ("voice_line", "title", "sub", "kicker"):
            for sent in _sentences(s.get(field, "")):
                add(sent, s.get("id"), i, field, scene_url)
    for sent in _sentences(script):
        add(sent, None, None, "script", None)
    return claims


# ---------------------------------------------------------------- source খোলা
_ALLOWED_TYPES = ("text/html", "text/plain", "application/json",
                  "application/xml", "text/xml", "application/xhtml+xml",
                  "application/rss+xml", "application/atom+xml")


class _RedirectLimit(urllib.request.HTTPRedirectHandler):
    def __init__(self, max_redirects):
        self.max_redirects = max_redirects
        self.count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.count += 1
        if self.count > self.max_redirects:
            raise urllib.error.HTTPError(
                req.full_url, code, "redirect সীমা পার", headers, fp)
        _check_url(newurl)  # redirect হয়ে ভেতরের ঠিকানায় যাওয়া নয়
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _check_url(url):
    """শুধু http/https; localhost/private IP literal নিষেধ (AI-দেওয়া link
    দিয়ে server-এর ভেতরে ঢোকা ঠেকাতে)। ValueError তুললে link বাতিল।"""
    p = urllib.parse.urlparse(str(url or ""))
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("শুধু http/https link চলবে")
    host = p.hostname.lower()
    if host in ("localhost",) or host.endswith((".local", ".internal")):
        raise ValueError("ভেতরের ঠিকানা নিষেধ")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
        raise ValueError("private IP নিষেধ")


def _html_to_text(raw):
    t = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", _html.unescape(t)).strip()


def fetch_source(url, timeout=6.0, max_bytes=512_000, max_redirects=3,
                 opener=None):
    """একটা source link খোলো। Return dict (exception নয়):
    {"ok","url","final_url","status","content_type","text","error","reason"}
    reason: ok|bad_url|http_error|timeout|network|content_type|too_large|
            redirect_limit|empty
    """
    out = {"ok": False, "url": url, "final_url": url, "status": None,
           "content_type": "", "text": "", "error": "", "reason": ""}
    try:
        _check_url(url)
    except ValueError as e:
        out.update(reason="bad_url", error=str(e))
        return out
    req = urllib.request.Request(
        url, headers={"User-Agent": "MotionKarigor-TruthCheck/1.0",
                      "Accept": "text/html,text/plain,application/json"})
    open_fn = opener.open if opener is not None else \
        urllib.request.build_opener(_RedirectLimit(max_redirects)).open
    try:
        with open_fn(req, timeout=max(0.1, float(timeout))) as r:
            out["status"] = getattr(r, "status", None) or r.getcode()
            out["final_url"] = r.geturl()
            ctype = (r.headers.get("Content-Type", "") or "").split(";")[0] \
                .strip().lower()
            out["content_type"] = ctype
            if ctype and not any(ctype.startswith(a) for a in _ALLOWED_TYPES):
                out.update(reason="content_type",
                           error=f"content-type {ctype} পড়া যাবে না")
                return out
            body = r.read(max_bytes + 1)
            if len(body) > max_bytes:
                out.update(reason="too_large",
                           error=f"{max_bytes} byte-এর বেশি")
                return out
            charset = "utf-8"
            m = re.search(r"charset=([\w-]+)",
                          r.headers.get("Content-Type", "") or "")
            if m:
                charset = m.group(1)
            raw = body.decode(charset, "ignore")
    except urllib.error.HTTPError as e:
        out["status"] = e.code
        out["reason"] = "redirect_limit" if "redirect" in str(e) else "http_error"
        out["error"] = f"HTTP {e.code}"
        return out
    except (TimeoutError, urllib.error.URLError) as e:
        is_timeout = isinstance(e, TimeoutError) or \
            "timed out" in str(getattr(e, "reason", e)).lower()
        out.update(reason="timeout" if is_timeout else "network",
                   error=type(e).__name__)
        return out
    except Exception as e:  # DNS/SSL/অন্য — claim unverified, কাজ আটকাবে না
        out.update(reason="network", error=type(e).__name__)
        return out
    text = _html_to_text(raw) if "<" in raw[:2000] else raw.strip()
    if not text:
        out.update(reason="empty", error="খালি content")
        return out
    out.update(ok=True, text=text, reason="ok")
    return out


def _normalize_fetch(result, url):
    """Inject করা fetcher-এর ফল এক আকারে: dict | str | (status, ctype, text)।"""
    if isinstance(result, dict):
        base = {"ok": False, "url": url, "final_url": url, "status": None,
                "content_type": "", "text": "", "error": "", "reason": ""}
        base.update(result)
        if base.get("text") and "ok" not in result:
            base["ok"] = True
            base["reason"] = base.get("reason") or "ok"
        return base
    if isinstance(result, str):
        return {"ok": bool(result.strip()), "url": url, "final_url": url,
                "status": 200, "content_type": "text/plain", "text": result,
                "error": "", "reason": "ok" if result.strip() else "empty"}
    if isinstance(result, (tuple, list)) and len(result) == 3:
        status, ctype, text = result
        ok = 200 <= int(status) < 300 and bool(str(text).strip())
        return {"ok": ok, "url": url, "final_url": url, "status": status,
                "content_type": ctype, "text": str(text), "error": "",
                "reason": "ok" if ok else "http_error"}
    return {"ok": False, "url": url, "final_url": url, "status": None,
            "content_type": "", "text": "", "error": "fetcher-এর ফল বোঝা যায়নি",
            "reason": "network"}


# ---------------------------------------------------------------- claim যাচাই
def _content_match(claim, content):
    """সংখ্যা সব মিলতে হবে; মূল শব্দের অন্তত একটা (নাম/free/limit জাতীয়)
    মিলতে হবে, যদি claim-এ তেমন শব্দ থাকে। Return (matched, missing)।"""
    hay = _norm(content)
    matched, missing = [], []
    for n in claim["numbers"]:
        (matched if re.search(r"(?<![\d.])" + re.escape(n) + r"(?![\d])", hay)
         else missing).append(n)
    token_hit = [t for t in claim["tokens"] if t in hay]
    matched += token_hit
    if claim["tokens"] and not token_hit:
        missing += claim["tokens"][:3]
    return matched, missing


def _ai_verdict(ai_verify, claim, content):
    """Second-AI: prompt->text। Return {"used","verdict","reason"}।
    verdict: supported|unsupported|unclear|error|not_used।"""
    if ai_verify is None:
        return {"used": False, "verdict": "not_used", "reason": ""}
    prompt = (
        "তুমি কঠোর fact-checker। নিচের source content-এ claim-টা সরাসরি "
        "সমর্থিত কিনা বলো। Content-এ না থাকলে supported বলবে না। শুধু JSON "
        'দাও: {"verdict":"supported|unsupported|unclear","reason":"এক লাইন"}\n'
        f"Claim: {claim['text']}\nSource: {claim.get('source_url')}\n"
        f"Content:\n{content[:4000]}")
    try:
        raw = ai_verify(prompt)
    except Exception as e:
        return {"used": True, "verdict": "error",
                "reason": f"second-AI ব্যর্থ: {type(e).__name__}"}
    text = str(raw or "")
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            d = json.loads(m.group(0))
            v = str(d.get("verdict", "")).lower()
            if v in ("supported", "unsupported", "unclear"):
                return {"used": True, "verdict": v,
                        "reason": str(d.get("reason", ""))[:300]}
        except Exception:
            pass
    low = text.lower()
    for v in ("unsupported", "supported", "unclear"):
        if v in low:
            return {"used": True, "verdict": v, "reason": text.strip()[:300]}
    return {"used": True, "verdict": "unclear",
            "reason": "second-AI-র উত্তর বোঝা যায়নি"}


def verify_claims(claims, fetcher=None, ai_verify=None, total_budget_s=20.0,
                  per_link_timeout_s=6.0, max_bytes=512_000, max_redirects=3,
                  _now=time.monotonic):
    """প্রতিটা claim যাচাই করে record list দাও (JSON-যোগ্য)।

    fetcher(url, timeout) inject করা যায় (test-এ network ছাড়া); না দিলে
    fetch_source। একই URL একবারই খোলা হয় (cache)। মোট budget শেষ হলে
    বাকি claim unverified (reason=budget_exhausted) — ঝুলে থাকবে না।
    Record: claim-এর সব field + {"status": verified|unverified|not_required,
    "reason","detail","final_url","matched","missing","ai":{...}}।
    Second-AI unsupported বললে token মিললেও unverified; AI supported হলেও
    link/content মিল না থাকলে pass নয় (AI একা প্রমাণ নয়)।
    """
    deadline = _now() + max(0.0, float(total_budget_s))
    cache = {}
    records = []
    for claim in claims or []:
        rec = dict(claim)
        rec.update(final_url=None, matched=[], missing=[],
                   ai={"used": False, "verdict": "not_used", "reason": ""})
        if not claim.get("needs_source"):
            rec.update(status="not_required", reason="structural",
                       detail="গঠনমূলক সংখ্যা, তথ্য-দাবি নয়")
            records.append(rec)
            continue
        url = claim.get("source_url")
        if not url:
            rec.update(status="unverified", reason="no_source",
                       detail="claim-এর source link নেই")
            records.append(rec)
            continue
        if url not in cache:
            remaining = deadline - _now()
            if remaining <= 0:
                cache[url] = {"ok": False, "url": url, "final_url": url,
                              "status": None, "content_type": "", "text": "",
                              "error": "মোট সময়-বাজেট শেষ",
                              "reason": "budget_exhausted"}
            else:
                timeout = min(float(per_link_timeout_s), remaining)
                try:
                    if fetcher is not None:
                        cache[url] = _normalize_fetch(fetcher(url, timeout), url)
                    else:
                        cache[url] = fetch_source(
                            url, timeout=timeout, max_bytes=max_bytes,
                            max_redirects=max_redirects)
                except Exception as e:
                    is_timeout = isinstance(e, TimeoutError) or \
                        "timed out" in str(e).lower()
                    cache[url] = {"ok": False, "url": url, "final_url": url,
                                  "status": None, "content_type": "",
                                  "text": "", "error": type(e).__name__,
                                  "reason": "timeout" if is_timeout else "network"}
        got = cache[url]
        rec["final_url"] = got.get("final_url")
        if not got.get("ok"):
            rec.update(status="unverified", reason=got.get("reason") or "network",
                       detail=f"link খোলা যায়নি: {got.get('error') or got.get('reason')}")
            records.append(rec)
            continue
        matched, missing = _content_match(claim, got["text"])
        rec["matched"], rec["missing"] = matched, missing
        token_ok = not missing
        rec["ai"] = _ai_verdict(ai_verify, claim, got["text"])
        if not token_ok:
            rec.update(status="unverified", reason="content_mismatch",
                       detail=f"source-এ মেলেনি: {', '.join(missing)}")
        elif rec["ai"]["verdict"] == "unsupported":
            rec.update(status="unverified", reason="ai_unsupported",
                       detail=f"second-AI: {rec['ai']['reason']}")
        else:
            how = ("link/content মিল + second-AI supported"
                   if rec["ai"]["verdict"] == "supported"
                   else "link/content মিল (second-AI সিদ্ধান্ত দেয়নি/নেই)")
            rec.update(status="verified", reason="ok", detail=how)
        records.append(rec)
    return records


# ---------------------------------------------------------------- rewrite loop
def _drop_sentences(text, bad_texts):
    """bad বাক্যগুলো বাদ দাও; return (নতুন text, বাদ-যাওয়া বাক্য list)।"""
    bad = {_norm(t) for t in bad_texts}
    kept, dropped = [], []
    for sent in _sentences(text):
        (dropped if _norm(sent) in bad else kept).append(sent)
    return " ".join(kept).strip(), dropped


def _apply_drop(script, scenes, unverified):
    """Unverified claim-এর বাক্য script + scene field থেকে বাদ। Scene-এর
    voice_line খালি হয়ে গেলে পরিষ্কার title, না হলে নিরপেক্ষ লাইন — scene
    মোছা হয় না (hook/cta গঠন ভাঙবে না)।"""
    bad = [r["text"] for r in unverified]
    dropped = []
    script, d = _drop_sentences(script, bad)
    dropped += d
    for s in scenes:
        for field in ("voice_line", "title", "sub", "kicker"):
            if s.get(field):
                s[field], d = _drop_sentences(s[field], bad)
                dropped += [x for x in d if x not in dropped]
        if not str(s.get("voice_line", "")).strip():
            s["voice_line"] = str(s.get("title") or "").strip() or \
                "এই ধাপটা সহজভাবে দেখুন।"
        if not str(s.get("title", "")).strip():
            s["title"] = " ".join(str(s["voice_line"]).split()[:8])
    if not script.strip():
        script = " ".join(str(s.get("voice_line", "")) for s in scenes).strip()
    return script, scenes, dropped


def truth_gate(script, scenes, sources=None, fetcher=None, ai_verify=None,
               rewrite=None, max_rewrites=2, total_budget_s=20.0,
               per_link_timeout_s=6.0):
    """পুরো gate: যাচাই -> (সর্বোচ্চ max_rewrites বার rewrite) -> বাকি
    unverified বাক্য বাদ। Caller-এর scenes বদলানো হয় না (copy নিয়ে কাজ)।

    rewrite(script, scenes, unverified_records, attempt) -> (script, scenes)
    | {"script":..,"scenes":..} | script str। ব্যর্থ/খালি ফল হলে record
    রেখে drop-ধাপে যাওয়া হয়, আটকে থাকে না।

    Return {"ok","passed_without_drop","script","scenes","claims"(শেষ ধাপের
    record),"history":[{"attempt","action","claims",...}],"rewrites_used",
    "dropped":[বাক্য],"summary":{...}}। ok=True মানে শেষ script-এ unverified
    শক্ত claim নেই (বাদ দিয়ে হলেও) — pipeline এগোতে পারে।
    """
    script = str(script or "")
    scenes = copy.deepcopy(scenes or [])
    history, rewrites_used, dropped = [], 0, []
    records = []
    attempt = 0
    while True:
        claims = extract_claims(scenes, script, sources)
        records = verify_claims(
            claims, fetcher=fetcher, ai_verify=ai_verify,
            total_budget_s=total_budget_s,
            per_link_timeout_s=per_link_timeout_s)
        unverified = [r for r in records if r["status"] == "unverified"]
        history.append({"attempt": attempt,
                        "action": "verify" if attempt == 0 else "verify_after_rewrite",
                        "claims": records,
                        "unverified": len(unverified)})
        if not unverified:
            break
        if rewrite is None or rewrites_used >= max(0, int(max_rewrites)):
            break
        rewrites_used += 1
        attempt += 1
        try:
            out = rewrite(script, copy.deepcopy(scenes), unverified, attempt)
            if isinstance(out, dict):
                new_script, new_scenes = out.get("script"), out.get("scenes")
            elif isinstance(out, (tuple, list)) and len(out) == 2:
                new_script, new_scenes = out
            elif isinstance(out, str):
                new_script, new_scenes = out, None
            else:
                raise ValueError("rewrite-এর ফল বোঝা যায়নি")
            if new_scenes is not None:
                if not isinstance(new_scenes, list) or not new_scenes:
                    raise ValueError("rewrite খালি scenes দিয়েছে")
                scenes = copy.deepcopy(new_scenes)
            if new_script is not None and str(new_script).strip():
                script = str(new_script)
            elif new_scenes is None:
                raise ValueError("rewrite খালি script দিয়েছে")
            else:  # শুধু scenes বদলেছে: script scene থেকে আবার বানাও
                script = " ".join(str(s.get("voice_line", ""))
                                  for s in scenes).strip()
            history.append({"attempt": attempt, "action": "rewrite",
                            "unverified_before": [r["text"] for r in unverified]})
        except Exception as e:
            history.append({"attempt": attempt, "action": "rewrite_failed",
                            "error": f"{type(e).__name__}: {e}"[:300]})
            break
    unverified = [r for r in records if r["status"] == "unverified"]
    passed_without_drop = not unverified
    if unverified:
        script, scenes, dropped = _apply_drop(script, scenes, unverified)
        history.append({"attempt": attempt, "action": "drop_unverified",
                        "dropped": dropped,
                        "claims": [r["text"] for r in unverified]})
        # বাদ দেওয়ার পর সত্যিই আর unverified শক্ত claim নেই কিনা দেখো
        # (একই বাক্যের অন্য রূপ থাকলে সেটাও বাদ, সর্বোচ্চ 2 চক্র)।
        for _ in range(2):
            left = [r for r in verify_claims(
                extract_claims(scenes, script, sources), fetcher=fetcher,
                ai_verify=ai_verify, total_budget_s=total_budget_s,
                per_link_timeout_s=per_link_timeout_s)
                if r["status"] == "unverified"]
            if not left:
                break
            script, scenes, more = _apply_drop(script, scenes, left)
            dropped += [x for x in more if x not in dropped]
            history.append({"attempt": attempt, "action": "drop_unverified",
                            "dropped": more,
                            "claims": [r["text"] for r in left]})
    summary = {
        "total": len(records),
        "verified": sum(1 for r in records if r["status"] == "verified"),
        "unverified": len(unverified),
        "not_required": sum(1 for r in records if r["status"] == "not_required"),
        "dropped": len(dropped),
    }
    return {"ok": True, "passed_without_drop": passed_without_drop,
            "script": script, "scenes": scenes, "claims": records,
            "history": history, "rewrites_used": rewrites_used,
            "dropped": dropped, "summary": summary}


# ---------------------------------------------------------------- topic gate
def _evidence_links(topic, research, evidence_links):
    links = []
    def take(v):
        if isinstance(v, str) and v.strip().startswith(("http://", "https://")):
            if v.strip() not in links:
                links.append(v.strip())
        elif isinstance(v, (list, tuple)):
            for x in v:
                take(x)
        elif isinstance(v, dict):
            for k in ("url", "link", "href", "urls", "links"):
                take(v.get(k))
    take(evidence_links)
    if isinstance(topic, dict):
        for k in ("url", "link", "href", "urls", "links", "evidence_links"):
            take(topic.get(k))
        take(topic.get("evidence"))
    if isinstance(research, dict):
        take(research.get("evidence"))
        for k in ("url", "link", "urls", "links", "evidence_links"):
            take(research.get(k))
    return links


def topic_gate(topic, score=None, research=None, evidence_links=None,
               source=None, bridge=None):
    """বর্তমান scoring-এর ওপর gate (নতুন scoring নয়):
    - base: research["score"] (/100, instructions.research_score) থাকলে সেটা;
      না হলে trending item-এর research_score; তাও না হলে score_topic-এর ছোট
      score-এ gate threshold (pick_auto_topic-এর >=5 নিয়মের ওপর দাঁড়িয়ে)।
    - evidence link না থাকলে effective score -15 এবং accept নয় (সর্বোচ্চ queue)।
    - niche-বাইরে (breakdown.niche_fit<=5/25, বা score_topic<5): শুধু
      cross-niche bridge হলে এগোবে। bridge: True | {"benefit"/"audience_benefit":
      "দর্শকের লাভ..."} | topic dict-এ "bridge"/"cross_niche_bridge"।
    - সিদ্ধান্ত research verdict-এর threshold-এই: >=70 accept, >=50 queue,
      <50 reject (effective score দিয়ে)।

    Return {"decision","effective_score","base_score","score_scale",
    "penalties":[{"reason","points"}],"reasons","evidence_links",
    "niche": in|off|unknown,"bridge":bool,"topic":title}
    """
    item = topic if isinstance(topic, dict) else {}
    title = str(item.get("title") or item.get("topic") or topic or "")
    if research is None and isinstance(item.get("research"), dict):
        research = item["research"]
    links = _evidence_links(topic, research, evidence_links)
    if bridge is None:
        bridge = item.get("bridge", item.get("cross_niche_bridge"))
    bridge_ok = bridge is True or (
        isinstance(bridge, dict) and bool(str(
            bridge.get("benefit") or bridge.get("audience_benefit") or
            "").strip())) or (isinstance(bridge, str) and bool(bridge.strip()))

    niche_fit = None
    if isinstance(research, dict):
        niche_fit = (research.get("breakdown") or {}).get("niche_fit")
    small_score = score if score is not None else item.get("score")
    if niche_fit is not None:
        niche = "off" if float(niche_fit) <= 5 else "in"
    elif small_score is not None:
        niche = "off" if float(small_score) < 5 else "in"
    else:
        niche = "unknown"

    penalties, reasons = [], []
    base = None
    if isinstance(research, dict) and research.get("score") is not None:
        base, scale = float(research["score"]), "research_100"
    elif item.get("research_score") is not None:
        base, scale = float(item["research_score"]), "research_100"
    elif small_score is not None:
        base, scale = float(small_score), "score_topic"
    else:
        scale = "none"

    if scale == "research_100":
        effective = base
        if not links:
            effective -= 15
            penalties.append({"reason": "evidence link নেই", "points": -15})
        decision = "accept" if effective >= 70 else \
            "queue" if effective >= 50 else "reject"
        if decision == "accept" and not links:
            decision = "queue"
            reasons.append("evidence link ছাড়া accept নয়, queue")
    elif scale == "score_topic":
        effective = base
        if not links:
            effective -= 3
            penalties.append({"reason": "evidence link নেই", "points": -3})
        decision = "accept" if effective >= 12 else \
            "queue" if effective >= 5 else "reject"
        if decision == "accept" and not links:
            decision = "queue"
            reasons.append("evidence link ছাড়া accept নয়, queue")
    else:
        effective = None
        decision = "queue"
        reasons.append("কোনো score নেই — যাচাই ছাড়া accept নয়, queue")

    if niche == "off" and not bridge_ok:
        decision = "reject"
        reasons.append("niche-বাইরের topic, cross-niche bridge নেই")
    elif niche == "off" and bridge_ok:
        reasons.append("niche-বাইরে কিন্তু cross-niche bridge আছে")
        if decision == "accept" and not links:
            decision = "queue"
    if decision == "accept":
        reasons.append("score ও evidence যথেষ্ট")
    elif decision == "queue" and not reasons:
        reasons.append("মাঝারি score — queue-তে রেখে পরে যাচাই")
    elif decision == "reject" and niche != "off":
        reasons.append("score কম")
    return {"decision": decision,
            "effective_score": (round(effective, 1)
                                if effective is not None else None),
            "base_score": base, "score_scale": scale,
            "penalties": penalties, "reasons": reasons,
            "evidence_links": links, "niche": niche,
            "bridge": bool(bridge_ok), "topic": title,
            "source": source or item.get("source")}


# ------------------------------------------------- AI rotation ঠিক করা helper
# server.call_provider-এ পাওয়া bug (server.py বদলানো হয়নি):
# 1) Groq/OpenRouter/Z.AI/Cloudflare-এর key quote/space ছাড়ানো হয় না (Gemini-র
#    হয়) — env-এ "..." সহ key বসালে ওই provider চিরদিন 401।
# 2) Gemini: candidates[0].content.parts[0].text — block/খালি হলে KeyError,
#    একাধিক part থাকলে শুধু প্রথমটা (JSON কাটা পড়ে draft নষ্ট), thought part
#    এলে ভুল text। OpenAI-ধাঁচে: choices খালি (OpenRouter 200+error body) হলে
#    IndexError, content=None (reasoning model) হলে None ফিরে parse-এ TypeError
#    — সব ক্ষেত্রে আসল কারণ attempts-এ হারিয়ে যায় (শুধু exception-এর নাম)।
# 3) HTTP error-এর body পড়া হয় না — quota/model/key কোনটা, বোঝা যায় না।
# 4) provider_order-এ অজানা id থাকলে provider_status-এ StopIteration, পুরো
#    generate crash (rotation-এর বাইরে)। Duplicate-ও ছাড়ানো হয় না।
# 5) max output সীমা বসানো নেই — free reasoning model খালি content দিতে পারে।
class ProviderError(RuntimeError):
    """Provider ব্যর্থ, কারণসহ (key কখনো নয়)। rotation এটা ধরে পরেরটায় যাবে,
    attempts-এ str(e) রাখলেই আসল কারণ দেখা যাবে।"""
    def __init__(self, provider, message, status=None):
        super().__init__(f"{provider}: {message}")
        self.provider, self.status = provider, status


def _clean_env(env, name):
    return str(env.get(name, "") or "").strip().strip('"').strip("'").strip()


def extract_gemini_text(data):
    """Gemini generateContent উত্তর থেকে সব text part জোড়া দাও; block/খালি
    হলে কারণসহ ProviderError।"""
    cands = (data or {}).get("candidates") or []
    if not cands:
        fb = ((data or {}).get("promptFeedback") or {}).get("blockReason")
        raise ProviderError("gemini", f"খালি উত্তর (blockReason={fb})")
    cand = cands[0]
    parts = ((cand.get("content") or {}).get("parts")) or []
    text = "".join(str(p.get("text", "")) for p in parts
                   if isinstance(p, dict) and not p.get("thought"))
    if not text.strip():
        raise ProviderError(
            "gemini", f"text নেই (finishReason={cand.get('finishReason')})")
    return text


def extract_chat_text(data, provider="openrouter"):
    """OpenAI-ধাঁচের chat উত্তর (Groq/OpenRouter/Z.AI): 200+error body, খালি
    choices, content=None — সব কারণসহ ProviderError।"""
    data = data or {}
    if data.get("error"):
        err = data["error"]
        msg = err.get("message") if isinstance(err, dict) else str(err)
        code = err.get("code") if isinstance(err, dict) else None
        raise ProviderError(provider, f"error body: {msg}"[:300], code)
    choices = data.get("choices") or []
    if not choices:
        raise ProviderError(provider, "খালি choices")
    content = (choices[0].get("message") or {}).get("content")
    if isinstance(content, list):  # কিছু provider content part-এর list দেয়
        content = "".join(str(p.get("text", "")) for p in content
                          if isinstance(p, dict))
    if not str(content or "").strip():
        raise ProviderError(
            provider,
            f"খালি content (finish_reason={choices[0].get('finish_reason')})")
    return str(content)


def rotation_order(order, known_ids):
    """Settings-এর provider_order নিরাপদ করো: অজানা id বাদ (crash নয়),
    duplicate বাদ, বাদ-পড়া known provider শেষে যোগ (নতুন provider এলে
    পুরনো settings-এ আটকে থাকবে না)।"""
    known = list(known_ids or [])
    out = []
    for pid in order or []:
        if pid in known and pid not in out:
            out.append(pid)
    out += [pid for pid in known if pid not in out]
    return out


_PROVIDER_CFG = {
    "groq": ("https://api.groq.com/openai/v1/chat/completions",
             "GROQ_API_KEY", "GROQ_MODEL", "openai/gpt-oss-120b"),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions",
                   "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "openrouter/free"),
    "zai": ("https://api.z.ai/api/paas/v4/chat/completions",
            "ZAI_API_KEY", "ZAI_MODEL", "glm-4.7-flash"),
}


def _default_http_json(url, payload, headers, timeout):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "User-Agent": "MotionKarigor/1.0", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read(2000).decode("utf-8", "ignore")
        except Exception:
            pass
        raise ProviderError("http", f"HTTP {e.code} {body[:200]}".strip(),
                            e.code) from None


def call_provider_fixed(pid, prompt, env=None, http_json=None, timeout=45,
                        max_output_tokens=4096):
    """server.call_provider-এর ঠিক করা drop-in: সফল হলে text str, ব্যর্থ হলে
    ProviderError (কারণসহ)। http_json(url, payload, headers, timeout)->dict
    inject করা যায় (test)। Model default server.py-র মতোই (নাম যাচাই করা:
    gemini-3.5-flash-lite / openai/gpt-oss-120b / openrouter/free — সবই
    বর্তমানে বৈধ; সমস্যা নামে নয়, উপরের handling-এ)।"""
    env = os.environ if env is None else env
    http_json = http_json or _default_http_json
    try:
        if pid == "gemini":
            key = _clean_env(env, "GEMINI_API_KEY")
            if not key:
                raise ProviderError(pid, "key নেই")
            model = _clean_env(env, "GEMINI_MODEL") or "gemini-3.5-flash-lite"
            data = http_json(
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"{urllib.parse.quote(model, safe='')}:generateContent",
                {"contents": [{"parts": [{"text": prompt}]}],
                 "generationConfig": {"maxOutputTokens": max_output_tokens}},
                {"x-goog-api-key": key}, timeout)
            return extract_gemini_text(data)
        if pid in _PROVIDER_CFG:
            url, key_env, model_env, default_model = _PROVIDER_CFG[pid]
            key = _clean_env(env, key_env)
            if not key:
                raise ProviderError(pid, "key নেই")
            model = _clean_env(env, model_env) or default_model
            headers = {"Authorization": f"Bearer {key}"}
            if pid == "openrouter":  # কিছু upstream provider এটা চায়
                headers["HTTP-Referer"] = "https://tahsan-motion-studio.onrender.com"
                headers["X-Title"] = "Motion Karigor"
            data = http_json(url, {"model": model, "max_tokens": max_output_tokens,
                                   "messages": [{"role": "user",
                                                 "content": prompt}]},
                             headers, timeout)
            return extract_chat_text(data, pid)
        if pid == "cloudflare":
            acc = _clean_env(env, "CLOUDFLARE_ACCOUNT_ID")
            tok = _clean_env(env, "CLOUDFLARE_API_TOKEN")
            if not acc or not tok:
                raise ProviderError(pid, "account/token নেই")
            model = _clean_env(env, "CLOUDFLARE_MODEL") or \
                "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
            data = http_json(
                f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{model}",
                {"messages": [{"role": "user", "content": prompt}],
                 "max_tokens": max_output_tokens},
                {"Authorization": f"Bearer {tok}"}, timeout)
            resp = ((data or {}).get("result") or {}).get("response")
            if isinstance(resp, dict):
                resp = resp.get("text") or json.dumps(resp, ensure_ascii=False)
            if not str(resp or "").strip():
                raise ProviderError(pid, "খালি response")
            return str(resp)
    except ProviderError as e:
        if e.provider == "http":  # কোন provider-এর HTTP error, নাম বসাও
            raise ProviderError(pid, str(e).split(": ", 1)[-1], e.status) from None
        raise
    raise ProviderError(str(pid), "অজানা provider")
