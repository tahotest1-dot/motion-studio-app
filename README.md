# মোশন কারিগর (placeholder নাম) — আলাদা Motion Studio অ্যাপ, Phase 1

তাহসান Ahmmed-এর নিজের অ্যাপ। Master Agent থেকে সম্পূর্ণ আলাদা (আলাদা নাম/link/install হবে)।
ওদের Magic Motion Studio-এর মতো feature/flow, নিজের design, সম্পূর্ণ ফ্রি route।
Login/license আপাতত নেই (তাহসানের সিদ্ধান্ত)।

## চালানো (local)
```
python3 server.py            # http://127.0.0.1:8765
PORT=9000 python3 server.py  # অন্য port
python3 tests/test_app.py    # 22টা test
python3 tests/test_phase234.py  # 24টা test (renderসহ, সময় লাগে)
```
কোনো package install লাগে না — Python stdlib only।

## যা আছে (test করা)
- নতুন ভিডিও: বিষয়, ধরন (মোশন/2.5D কার্টুন), type, size (16:9/9:16/1:1/4:5), emotion, ৭২টা style — **হাতে বাছাই নেই, AI বিষয়/type/emotion দেখে নিজে বাছে**
- এক চাপে তৈরি: copy-paste নেই, AI অ্যাপের ভিতরে
- AI rotation: Gemini → Groq → OpenRouter → Z.AI → Cloudflare (env key থাকলেই চালু;
  key না থাকলে সৎভাবে "key নেই" দেখায়)। একটার limit শেষ হলে পরেরটা ধরে।
  সব ব্যর্থ হলে template fallback draft + queue-তে ai-retry — কাজ থামে না।
- Editor: লেখা/রঙ/style/scene/সময়/voice/music/logo বাটনে বদল, scene যোগ/বাদ/ক্রম,
  Undo/Redo, animated preview, stage-gate (Final OK ছাড়া publish নয়)
- Trigger/time: যত খুশি যোগ/বাদ, প্রতিটায় type/style/emotion/সংখ্যা, দৈনিক ৪–৫ ভিডিও queue,
  Asia/Dhaka সময়ে scheduler নিজে চালায়, "এখনই চালাও"-ও আছে
- Drag-drop: style card, AI card, পুরো section টেনে সাজানো; agent-এর জন্য
  `POST /api/agent/arrange` (provider_order/style_order/section_order)
- Export: Remotion scene JSON (remotion-template-এর একই কাঠামো, Phase 0 proof-এর ভিত্তি)
- PWA manifest (install-এর ভিত্তি), সহজ বাংলা UI, ফোন-বান্ধব

## AI key (env, code-এ কখনো নয়)
`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `ZAI_API_KEY`,
`CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID`। ঐচ্ছিক model env:
`GEMINI_MODEL`, `GROQ_MODEL`, `OPENROUTER_MODEL`, `ZAI_MODEL`, `CLOUDFLARE_MODEL`।
জানা অবস্থা: Gemini+Groq-এর key আছে (Master Agent-এ), বাকিগুলোর key এলে চালু হবে।

## Proof
- `tests/test_app.py` — 22 test, দুইবার চালিয়ে pass (key ছাড়া fallback পথসহ)
- `proof/export-sample.json` — অ্যাপ থেকে export করা আসল scene JSON
- `proof/preview-frame.png` — ওই JSON দিয়ে Remotion-এ render করা আসল frame (বাংলা যুক্তাক্ষর ঠিক)
- Phase 0 MP4: `../remotion-template/out/motion-studio-sample.mp4` (1080×1920, 13.5s)

- ৭২ style (৮ category×৯) gallery view-only, AI auto-select + style অনুযায়ী music
- Voice: ৬ profile, clone-এর ৫ emotion sample slot, emotion tone, scene sync;
  key/sample ছাড়া guide-voice fallback (আসল বাংলা TTS/clone key/sample এলে)
- Music: নিজের synth ৮ track (copyright-free), auto-duck, fade/loop
- Cartoon 2.5D: ৬ character SVG, মুখ/পলক/ভঙ্গি, ৮ background, parallax কাঠামো,
  দুই চরিত্রের সংলাপ, approximate lip-sync
- Render queue → local Remotion আসল MP4 + download; সব size export কাঠামো
- স্থায়ী storage: file store + backup/export/import, restart-এ টিকে থাকে
- PWA icon (192/512) + service worker; নাম placeholder-ই

## Proof (আরও)
- `tests/test_phase234.py` — 24 test, বারবার চালিয়ে pass (আসল MP4 renderসহ)
- `proof/cartoon-render.mp4` — queue থেকে তৈরি MP4 (1080×1920, 30fps, 5.1s)
- `proof/cartoon-frame.png` — ওই MP4-এর frame, character+মুখ+বাংলা লেখা দেখা যায়

## এখনো বাকি (সৎ তালিকা)
- Deploy হয়েছে: https://tahsan-motion-studio.onrender.com (2026-12-17 যাচাই, Gemini key চালু; Groq/OpenRouter key এই service-এ এখনো বসানো হয়নি)
- Android APK: `../Motion-Studio.apk` (com.tahsan.motionstudio, label "মোশন কারিগর", live URL খোলে, apksigner+aapt যাচাই pass)
- আসল AI key দিয়ে live script/TTS test (key env-এ বসলে); clone sample ৫টা বাকি
- সব size-এ MP4 render test, 60fps/quality option, thumbnail export বাকি
- Drive স্থায়ী storage, অ্যাপের final নাম, তাহসানের ফোনে দেখে OK বাকি

## v9 — Voice Direction System
- একটা বড় ২-৩ মিনিটের sample (Settings) → ৮টা emotion/style reference auto-split
  (`voice_direction.py`, পড়ার script app-এর ভিতরে, sample বিশ্লেষণ+warningসহ)
- প্রতি scene-এ direction: emotion, delivery style (voiceover/podcast/documentary/
  storyteller/news/tutorial/cartoon), গতি/pitch/বিরতি/জোর/উচ্চারণ respelling,
  clean+director script, generation sheet
- Clone hook env: `CLONE_TTS_URL`, ঐচ্ছিক `CLONE_TTS_TOKEN`, `CLONE_FULL=1` হলে সব scene।
  Engine যুক্ত না থাকলে status-এ সৎভাবে বলা হয় এবং directed Gemini/Google fallback চলে —
  sample থাকলেই clone চালু দাবি করা হয় না। বিস্তারিত: `VOICE-CHECKLIST.md`
- Test: `python3 tests/test_v9_voice_direction.py` — 30/30

## v10 — প্রতিটা stage-এর strict instruction (backend-এ, editable)
- ৮ ধাপ: trending research (প্রফেশনাল YouTuber-এর মতো: search/tag/competitor/outlier),
  viral script, audio script (clone direction), voice, scene/icon sync (auto-detect),
  schedule automation, packaging (title/thumbnail/tags), quality gates (weighted /100)।
- একমাত্র উৎস `instructions.py`; doc: `instructions/*.md`, পূর্ণ বাংলা তালিকা
  `INSTRUCTION-LIST-BN.md` (কোন নিয়ম কোথায় রাখা/প্রয়োগ হয়সহ)।
- Instruction app-এর AI-দের জন্য backend-এ থাকে; Settings → নিয়ম → editor থেকে
  যোগ/বদল/reset করা যায়, assistant-কে বলেও যোগ করা যায়। বদল store-এ থাকে,
  পরের ভিডিও থেকে AI prompt-এ যায়। Home পরিষ্কারই থাকে।
- AI debate: draft এক AI, critique+rewrite পরের AI (key থাকলে), ভালোটাই থাকে।
- API: `GET/POST /api/instructions`, `POST /api/instructions/<stage>`,
  `POST /api/instructions/custom`, `DELETE /api/instructions/custom/<id>`।
