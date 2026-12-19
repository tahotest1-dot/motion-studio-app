# মোশন কারিগর (placeholder নাম) — Motion Studio অ্যাপ

তাহসান Ahmmed-এর নিজের অ্যাপ। Master Agent থেকে সম্পূর্ণ আলাদা।
নিজের design, সম্পূর্ণ ফ্রি route। Login/license আপাতত নেই (তাহসানের সিদ্ধান্ত)।
Live: https://tahsan-motion-studio.onrender.com (Render free — ঘুমালে প্রথম
খুলতে সময় লাগে, redeploy-এ ephemeral disk-এর file মুছতে পারে)।

## চালানো (local)
```
pip install -r requirements.txt   # Pillow + imageio-ffmpeg + pg8000
python3 server.py                 # http://127.0.0.1:8765
PORT=9000 python3 server.py       # অন্য port
python3 tests/test_v17_foundation.py
```
**stdlib-only নয়:** render-এ Pillow, MP4 encode/probe-এ ffmpeg
(system ffmpeg থাকলে সেটা, না হলে imageio-ffmpeg-এর bundle), Postgres
storage-এ pg8000 (pure Python)। বাংলা font bundle করা
(`assets/NotoSansBengali-*.ttf`)।

## যা আছে
- নতুন ভিডিও: বিষয়, ধরন (মোশন/2.5D কার্টুন), type, size (16:9/9:16/1:1/4:5),
  emotion, ৭২টা style + ১০টা render template — AI বিষয়/type/emotion দেখে
  নিজে বাছে, হাতে বাছাই লাগে না; custom style-এর রং render template-এ যায়
  (contrast gate পেরিয়ে, বদলালে record-এ লেখা থাকে)।
- AI rotation (script): Gemini → Groq → OpenRouter → Z.AI → Cloudflare
  (env key থাকলেই চালু; না থাকলে সৎভাবে "key নেই")। সব ব্যর্থ হলে
  template fallback draft + ai-retry queue।
- **Voice gate (v15):** নির্দিষ্ট voice — clone engine যুক্ত থাকলে clone,
  না হলে Gemini TTS (পুরো script এক request-এ যতটা পারো, directionসহ)।
  Quota শেষ হলে video থামে/queue-তে অপেক্ষা করে — robotic Google voice
  বা guide tone দিয়ে finished video হয় না। Google free শুধু নিজে
  Settings-এ বাছলে, guide tone শুধু test-এ।
- Voice direction: প্রতি scene-এ emotion/style/গতি/pitch/বিরতি/জোর/
  উচ্চারণ respelling; editor voice profile-এর pitch/rate direction-এ
  সত্যিই প্রয়োগ হয়। User-এর দেওয়া script direction বসাতে গিয়ে
  overwrite হয় না (অমিল থাকলে record-এ লেখা থাকে)।
- Clone sample: এক বড় ২-৩ মিনিটের sample → বিরতি/দৈর্ঘ্য দেখে emotion
  reference split (অংশ কম হলে কম slot + সৎ warning, জোর করে ৮ ভাগ নয়)।
  নতুন master ব্যর্থ হলে পুরনো slot মেশে না। **Clone engine নিজে এই
  app-এ নেই** — `CLONE_TTS_URL` hook যুক্ত না হলে voice Gemini-ই,
  তাহসানের গলা নয়, status-এ সেটাই লেখা থাকে।
- Editor: লেখা/রঙ/style/scene/সময়/voice/music/logo বাটনে বদল, Undo/Redo,
  animated preview, stage-gate (Final OK ছাড়া publish নয়)।
- Trigger/schedule: যত খুশি time, auto trending topic, batch approve →
  serial publish queue। **YouTube/Facebook publish এই app-এ যুক্ত নয়** —
  queue item সৎভাবে `ready_waiting_connection` হয়ে অপেক্ষা করে।
- Quality gate: script/design weighted /100 (pass mark একটাই ৯০;
  প্রমাণ না থাকা stage unknown, default নম্বর নয়) + post-render gate
  (black frame, contrast, loudness, fps 24/30 বা render record-এর fps,
  resolution অনুপাত, duration মিল) — gate কখনো crash করে না, FAIL হলে
  কারণসহ।
- Storage: `DATABASE_URL` থাকলে external Postgres (Supabase, `motion_*`
  table) primary, না থাকলে/পৌঁছানো না গেলে SQLite + status-এ সৎ warning
  (কিছুক্ষণ পর Postgres আবার চেষ্টা হয়; দুই জায়গায় data থাকলে চুপচাপ
  switch নয়)। Load ব্যর্থ হলে save আটকে যায় যাতে খালি default দিয়ে
  আসল data না মোছে; save-এ version conflict check আছে।
- Music: নিজের synth track (scale অনুযায়ী সুর), auto-duck, fade/loop।
- PWA manifest + service worker; Android APK live URL খোলে।

## Env (code-এ কখনো নয়)
AI: `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `ZAI_API_KEY`,
`CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` (ঐচ্ছিক model env:
`GEMINI_MODEL` ইত্যাদি)।
Storage: `DATABASE_URL` (Postgres), ঐচ্ছিক `MOTION_DB_PATH`,
`MOTION_DB_SSL_CA`, `MOTION_DB_RETRY_SECONDS`, `MOTION_DB_HEALTH_SECONDS`।
Clone hook: `CLONE_TTS_URL`, ঐচ্ছিক `CLONE_TTS_TOKEN`, `CLONE_FULL=1`।
Test: `MOTION_ALLOW_GUIDE_VOICE=1` (শুধু test-এর guide tone)।

## সৎ সীমা
- Render 540×960 (9:16) / 24fps Pillow+ffmpeg — 1080×1920/60fps নয়;
  Remotion পথ live server-এ চলে না (Node/Chromium নেই)।
- Word-level caption timing অনুমানভিত্তিক (voice থেকে মাপা নয়)।
- Clone engine, social publish, link/audio/video input, reference থেকে
  style শেখা — এখনো নেই।
- Free quota-ই আসল সীমা: Gemini voice quota শেষ হলে অপেক্ষা করতে হয়;
  Render free ঘুমালে scheduler চলবে না।
- `INSTRUCTION-LIST-BN.md` পুরনো তালিকা; নিয়মের সত্য উৎস
  `instructions.py` + `instructions/*.md`।

## Test
```
python3 tests/test_v17_foundation.py   # storage/quality/instructions/voice ভিত্তি
python3 tests/test_v15_stability.py
python3 tests/test_v10_instructions.py
python3 tests/test_v9_voice_direction.py
python3 tests/test_v16_postgres_wholevoice.py
```
