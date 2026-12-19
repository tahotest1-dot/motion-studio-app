# Motion Studio — Audit Report (বাংলা)

**তারিখ:** ২০২৬-১২-১৯ (Asia/Dhaka) · **পরিধি:** শুধু audit — কোনো code বদলানো হয়নি। GitHub Actions / social publish নিয়ে কাজ করা হয়নি, শুধু তথ্য হিসেবে অবস্থা লেখা আছে।

**যাচাইয়ের ভিত্তি:**
- Local codebase: `~/workspace/goals/facebook-youtube-ai/files/motion-studio-app/` — server.py (1930 লাইন), builtin_render.py (845), motion_design.py (287), voice_direction.py (538), instructions.py (368) + instructions/ (8 stage ফাইল), studio_data.py (120), audio_engine.py (123), static/ (index.html 271, app.js 529), requirements.txt (শুধু Pillow + imageio-ffmpeg)।
- Zip: `motion-studio-app-v14.zip` (parent folder-এ, 39 files, 712 KB) — v14 local তৈরি, live নয়।
- Live app: https://tahsan-motion-studio.onrender.com — audit-এর সময় `/api/status` যাচাই করা হয়েছে (2026-12-19 06:53 Dhaka): styles 72, projects 0, triggers 0, queue 0, Gemini/Groq/OpenRouter key চালু, Z.AI/Cloudflare key নেই, clone state `no_sample`, instructions 8 stage। Live-এ v14-এর rule/template নেই — অর্থাৎ live এখনো v12।
- Tests নিজে চালিয়ে যাচাই (audit-এর সময়): test_app 22/22, assistant 16/16, duration_sync 22/22, phase234 24/24, v10 সব pass, v14_design 24/24, v8 20/20, v9 30/30, voice_topics_rules 18/18 — **সব pass**।

---

## Status Table (সারাংশ)

| # | Focus | অবস্থা | এক লাইনে প্রমাণ |
|---|-------|--------|------------------|
| 1 | Remotion + Chromium দিয়ে ১০০% নির্ভুল বাংলা typography | ❌ নেই (আংশিক ভিত্তি আছে) | প্রধান render Pillow; Remotion শুধু fallback, live server-এ Node/Chromium নেই; বাংলা font আছে কিন্তু shaping যাচাইয়ের gate নেই |
| 2 | Multimodal input (topic, link, audio, video) | ⚠️ আংশিক | Topic আছে; link/audio/video থেকে video বানানো নেই (audio শুধু voice sample-এর জন্য) |
| 3 | 150+ look system | ⚠️ আংশিক | 10 template (render-এ আসল) + 72 style নাম/রঙ (render-এ পুরোপুরি ব্যবহৃত নয়); 150+ নেই |
| 4 | Custom look learner (reference থেকে style শেখা) | ❌ নেই | হাতে রঙ দিয়ে custom style save আছে, কিন্তু reference ছবি/video থেকে শেখা নেই; save করা style render-এও যায় না |
| 5 | Word-level caption sync | ⚠️ আংশিক | Karaoke highlight আছে কিন্তু সময়-ভাগ অনুমানভিত্তিক; আসল word timing (voice থেকে মাপা) নেই |
| 6 | Quality gate: contrast, black frame, loudness | ⚠️ আংশিক | Script/design gate শক্ত; loudness normalize আছে; contrast/black-frame যাচাই নেই |
| 7a | 10 template | ✅ আছে (local v14) | motion_design.py TEMPLATES=10, choose_templates(); live-এ এখনো যায়নি |
| 7b | 45 icon | ✅ আছে (local v14) | ICON_NAMES=45, code-আঁকা vector, keyword auto-detect; live-এ যায়নি |
| 7c | Anti-misinformation নিয়ম | ✅ আছে (local v14) | sanitize_claims() code দিয়ে মিথ্যা দাবি বদলায় + warning বাধ্যতামূলক; live-এ যায়নি |
| 7d | Smooth animation base | ✅ আছে (local v14) | 24fps, easing, kinetic typography, transition; live v12-তে পুরনো renderer |
| 7e | Gemini voice route | ⚠️ আছে, সীমাসহ | Code-এ Gemini প্রথম, Translate শেষ fallback; live-এ key চালু; কিন্তু free quota শেষ হলে robotic voice আসে (06:39-এ ঘটেছে) |
| 7f | Script/design instruction | ✅ আছে | 8 stage, 81 rules, AI prompt + দ্বিতীয় AI critique + code repair |
| 7g | Schedule/trigger | ⚠️ আছে, প্রমাণ অসম্পূর্ণ | Code+assistant আছে; live-এ trigger 0, নিজে চলার live প্রমাণ নেই, server ঘুমালে চলবে না |
| 7h | Assistant | ✅ আছে | বাংলা chat/voice command, 16/16 test; phone mic-এর live প্রমাণ বাকি |
| 7i | Voice sample/clone hook | ⚠️ hook আছে, clone নেই | Sample upload/split/direction আছে; clone engine যুক্ত নয়, live-এ sample-ও নেই |
| 7j | Publish queue | ⚠️ queue আছে, publish নেই | Batch approve + serial queue আছে; YouTube/Facebook যুক্ত নয়, তাই publish হয় না (সৎভাবে অপেক্ষা করে) |
| 8 | GitHub workflow / deploy | ⏸ আটকে আছে (তথ্য মাত্র) | v14 zip তৈরি; deploy GitHub login code-এর জন্য আটকে |

চিহ্ন: ✅ আছে · ⚠️ আংশিক/update দরকার · ❌ নেই · ⏸ আটকে

---

## প্রতিটা focus-এর বিস্তারিত অবস্থা

### 1) Remotion + Chromium দিয়ে ১০০% নির্ভুল বাংলা typography — ❌ নেই, ভিত্তি আংশিক

**যা আছে:**
- প্রধান renderer `builtin_render.py` — Pillow + ffmpeg, 24fps, 540×960 (9:16), 960×540, 720×720, 720×900। বাংলা font bundle করা: `assets/NotoSansBengali-Bold.ttf`, `NotoSansBengali-Regular.ttf`, Latin-এর জন্য DejaVuSans-Bold। Bangla/Latin run আলাদা করে আঁকা হয় (`_runs`, `_draw_text`) যাতে "AI" ভাঙা না দেখায়।
- Local পরিবেশে Pillow-তে libraqm (complex text shaping) আছে — audit-এ যাচাই: raqm True, version 0.10.1। অর্থাৎ যুক্তাক্ষর shaping local-এ ঠিক হওয়ার ভিত্তি আছে।
- Remotion template আলাদা folder-এ আছে (`../remotion-template/`, Remotion 4.0.290, React 18, src/Root.tsx, Video.tsx, scenes/SceneView.tsx), font stack `'Hind Siliguri','Noto Sans Bengali',sans-serif`। Server-এ `remotion_export()` scene JSON বানায় এবং `_remotion_render()` `npx remotion render` চালাতে পারে।

**যা নেই / সমস্যা:**
- Remotion প্রধান পথ নয়, শুধু builtin ব্যর্থ হলে fallback (`run_render_job`, server.py ~773)। Live Render server-এ Node/Chromium/remotion-template নেই — ঠিক এই কারণে v11-এর আগে live MP4 কখনো হতো না। requirements.txt-তে শুধু Pillow + imageio-ffmpeg; Chromium/Node-এর কোনো ব্যবস্থা নেই।
- Remotion template-এ বাংলা font file bundle করা নেই — system font-এর ওপর নির্ভর; Chromium headless-এ Hind Siliguri না থাকলে fallback font আসবে, typography বদলে যাবে। Font load নিশ্চিত করা (`@remotion/google-fonts` বা local font + delayRender) নেই।
- "১০০% নির্ভুল" যাচাইয়ের কোনো gate নেই: যুক্তাক্ষর/মাত্রা ভাঙল কিনা, লেখা box ছাড়িয়ে গেল কিনা — render-এর পর frame দেখে যাচাই করার code নেই। শুধু চোখে দেখা proof frame আছে।
- Render resolution 540×960 — 1080×1920 নয়। বড় পর্দায় লেখা নরম দেখাবে।

**সিদ্ধান্ত:** Remotion+Chromium পথ এখন ব্যবহারযোগ্য নয়; Pillow পথই আসল। Typography নির্ভুল করতে হলে হয় Pillow+raqm পথকে শক্ত করা (font bundle ঠিক আছে, shaping test + overflow gate যোগ), নয়তো Remotion-কে আলাদা render পরিবেশে (Node+Chromiumসহ) বসানো — যেটা free Render-এ ভারী।

### 2) Multimodal input: topic, link, audio, video — ⚠️ শুধু topic আছে

**যা আছে:**
- **Topic:** পুরোপুরি আছে। UI-তে topic textarea, assistant voice/text-এ topic, trigger-এ topic খালি রাখলে auto trending topic (Google Trends BD + Google News BD RSS, score, dedupe — `fetch_trending`, `pick_auto_topic`)।
- **Audio input (সীমিত):** শুধু voice clone sample-এর জন্য — একটা বড় sample upload (`/api/clone-samples/master`, base64) ও slot অনুযায়ী sample; logo ছবি upload UI-তে আছে।

**যা নেই:**
- **Link input নেই:** YouTube/Facebook/ওয়েব link দিলে সেটা পড়ে script বানানোর কোনো code নেই (URL fetch শুধু RSS আর TTS-এর জন্য)।
- **Audio থেকে video নেই:** নিজের voiceover audio দিলে সেটা দিয়ে scene/caption সাজানোর পথ নেই।
- **Video input নেই:** reference video upload, সেটা থেকে clip/style নেওয়া — কিছুই নেই। UI-তে video file input-ই নেই।
- ছবি input দিয়ে scene বানানোও নেই (logo ছাড়া)।

### 3) 150+ look system — ⚠️ 10 আসল + 72 নামমাত্র; 150+ নেই

**যা আছে:**
- **10টা আসল render template** (motion_design.py `TEMPLATES`): dark-neon, clean-light, gradient-bold, news-red, documentary-warm, cartoon-bright, minimal-white, purple-tech, teal-fresh, sunset-promo। প্রতিটার নিজের gradient, accent, highlight, text/sub রঙ, subtitle box, karaoke রঙ, background pattern (orbs/grid/diagonal/dots/waves/rings/stripes/confetti/minimal/news)। `choose_templates()` scene type/video type/keyword দেখে বাছে, পরপর একই নয়।
- **72টা style** (studio_data.py `build_styles()`, 8 category × 9): নাম, category, bg/bg2/text/accent রঙ, font নাম, anim, transition, music suggestion। `choose_style()` topic দেখে category বেছে style ঠিক করে, project-এ style+রঙ save হয়।

**সমস্যা:**
- 72 style-এর বেশিরভাগই render-এ দেখা যায় না। Builtin renderer scene-এর **template** (10টার একটা) ব্যবহার করে; project-এর style রঙ/font/anim builtin render-এ যায় না (সেগুলো শুধু Remotion export-এ যায়, যেটা live-এ চলে না)। অর্থাৎ দর্শক আসলে 10টা look-ই দেখে, 72টা নয়।
- 72 style যন্ত্র দিয়ে বানানো রঙের ঘূর্ণন (hue হিসাব) — প্রতিটা হাতে সাজানো আলাদা design নয়; অনেকগুলো দেখতে কাছাকাছি হবে।
- Layout মাত্র কয়েকটা: text-icon, text-image, text, chart, phone — template × layout মিলিয়েও 150 আলাদা look হয় না।

**সিদ্ধান্ত:** সৎ হিসাব — আসল look 10টা। 150+ করতে হলে template সংখ্যা বাড়ানো + layout/font/pattern-এর সংমিশ্রণকে look হিসেবে গোনা + 72 style-কে render-এ সত্যি কাজে লাগানো লাগবে।

### 4) Custom look learner — ❌ নেই

**যা আছে:**
- হাতে custom style বানানো: `POST /api/styles/custom` — নাম + bg/bg2/text/accent রঙ + font + anim দিলে save হয়; favorite করার ব্যবস্থা আছে (`/api/styles/favorite`)।

**যা নেই:**
- Reference ছবি/video/link থেকে রঙ, font, layout, গতি শেখার কোনো code নেই (learner জাতীয় কিছু codebase-এ নেই — grep-এ পাওয়া যায়নি)।
- আরও বড় ফাঁক: save করা custom style **render-এ ব্যবহারই হয় না** — builtin renderer শুধু 10 template জানে, custom style-এর রঙ সেখানে পৌঁছায় না। `choose_style()`-ও custom style বাছে না।

### 5) Word-level caption sync — ⚠️ দেখতে আছে, আসল timing নেই

**যা আছে:**
- Subtitle karaoke: চলতি শব্দ highlight + একটু বড় (`_scene_frame`, builtin_render.py ~733)। Subtitle = voice_line হুবহু, scene start/end sync (`sync_scenes`)। Visual cue: voice_line-এর বিষয় ধরে icon, scene সময় ভাগ করে `at/until` বসানো।

**সমস্যা:**
- Word timing voice থেকে মাপা নয় — অনুমান: `spoken = মোট শব্দ × (scene-এ কাটানো সময় ÷ scene duration)`। Voice কোথায় থামল, কোন শব্দ কখন বলল — জানা নেই। Voice scene-এ fit করতে গতি বদল/ছাঁটা হলে (`_fit_samples`) caption আরও সরে যায়।
- Word-level timestamp পাওয়ার কোনো ব্যবস্থা নেই: Gemini TTS থেকে timing আসে না, speech-to-text/forced alignment (যেমন Whisper) যুক্ত নয়।
- লম্বা voice_line-এ subtitle সর্বোচ্চ 3 line দেখায় — বাকি শব্দ কেটে যায় কিনা তার gate নেই।

### 6) Quality gate: contrast, black frame, loudness — ⚠️ script gate শক্ত, ছবি/শব্দের gate আংশিক

**যা আছে:**
- **Script/design gate (শক্ত):** `quality_report()` (instructions.py) weighted /100 — research 10, script 25, audio 15, voice 15, sync 20, packaging 15; hard gate: hook প্রথমে, CTA শেষে, warning আছে, subtitle=voice_line, voice_line খালি নয়। `repair_scenes()` নিজে ঠিক করে: মিথ্যা দাবি বদলানো, title ≤8 শব্দ, sub ≤12, warning+সৎ limit লাইন বাধ্যতামূলক, পরপর একই icon/template নয়।
- **Loudness:** Gemini voice RMS target −15 dBFS-এ normalize, peak clip নয় (`_pcm_to_loud_wav`); scene audio loudness সমান (`clean_segment`, −18dB RMS); music duck করে mix (`mix_duck`); `rms_db()` মাপার function আছে।

**যা নেই:**
- **Contrast gate নেই:** text বনাম background-এর contrast ratio মাপা হয় না। Template রঙ হাতে বাছা বলে সাধারণত ঠিক, কিন্তু custom/AI রঙ এলে যাচাই নেই।
- **Black frame gate নেই:** render-এর পর frame কালো/খালি কিনা, লেখা কেটে গেল কিনা — কোনো post-render যাচাই নেই। Render সফল মানেই file তৈরি, ভালো কিনা জানা নেই।
- **Loudness gate নেই:** normalize আছে কিন্তু শেষ MP4-এর loudness (LUFS/true peak) মেপে pass/fail করার ব্যবস্থা নেই; Google fallback voice-এ normalize-ও নেই (সরাসরি MP3 জোড়া)।
- Voice route ব্যর্থ হলে video তৈরি হয়ে যায় robotic voice দিয়ে — quality gate সেটা আটকায় না, শুধু note-এ লেখে। 2026-12-19 06:39-এ ঠিক এটাই ঘটেছে।

### 7) বর্তমান অবস্থা (এক এক করে)

**7a) 10 template — ✅ local v14-এ আছে, live-এ নেই।** উপরে (3) দেখুন। Proof: proof/test-video-v14-motion.mp4, v14-template-sheet.png, test_v14_design 24/24।

**7b) 45 icon — ✅ local v14-এ আছে, live-এ নেই।** `ICON_NAMES`=45 (bolt, gift, shield, star, phone, money, chart, clock, check, warning, play, mic, camera, globe, lock, rocket, heart, bell, search, download, upload, settings, user, message, video, music, book, idea, trophy, target, calendar, map, cloud, wifi, battery, thumbs, cart, sun, moon, fire, leaf, car, home, key, doc)। সব code-আঁকা vector (`_draw_icon`), emoji font-নির্ভর নয়। Bangla+English keyword দিয়ে voice_line থেকে auto-detect (`detect_icon`, `ICON_KEYWORDS`)। ছোট্ট অসঙ্গতি: comment-এ "৪৪টা" লেখা, আসলে 45টা।

**7c) Anti-misinformation — ✅ local v14-এ আছে, live-এ নেই।** `sanitize_claims()`: "১০০% ফ্রি/100% free", "ওয়াটারমার্ক নাই/ছাড়া/no watermark", "unlimited/সীমা নেই", "শূন্য টাকায় সব", "সারাজীবন ফ্রি" — code নিজে বদলে সৎ লেখা বসায় (শুধু prompt-এ ভরসা নয়)। Warning scene + সৎ limit লাইন বাধ্যতামূলক (`repair_scenes`)। AI prompt-এও নিষেধ (`DESIGN_PROMPT_RULES`)। সীমা: নিয়ম শুধু জানা দাবিগুলো ধরে; নতুন ধরনের মিথ্যা দাবি বা বানানো ধাপ/বাটন code ধরতে পারে না — সেটা দ্বিতীয় AI critique-এর ওপর নির্ভর।

**7d) Smooth animation base — ✅ local v14-এ আছে, live-এ পুরনো।** 24fps; easing (out-cubic, in-out, out-back overshoot); kinetic typography (শব্দ একে একে pop/slide, শেষ শব্দ highlight + underline, ধীর zoom); icon badge pop/float/pulse/sway; background pattern নড়ে; transition slide/fade/zoom ঘুরিয়ে (0.38s); dot indicator নেই, page সংখ্যা নেই, সরু progress bar। সীমা: Pillow দিয়ে প্রতি frame আঁকা — Render free CPU-তে 60 সেকেন্ডের video render-এ কয়েক মিনিট লাগবে; 1080p/60fps নয় (540×960/24fps)।

**7e) Gemini voice route — ⚠️ code ঠিক, quota-ই সমস্যা।** ক্রম: clone hook (থাকলে) → Gemini TTS (`_gemini_tts`, model rotation: gemini-2.5-flash-preview-tts → gemini-3.1-flash-tts-preview → gemini-2.5-pro-preview-tts) → Google free TTS (Translate) → guide tone। Voice direction (tone/emotion/speed/pause/emphasis, script type অনুযায়ী) prompt-এ script-এর সাথে যায়; direction পড়তে নিষেধ করা আছে। Live-এ Gemini key চালু (status যাচাই) এবং 2026-12-19 ভোরে `x-voice-route: gemini-tts` প্রমাণ হয়েছিল। কিন্তু free quota শেষ হলে নীরবে Google robotic voice আসে — ব্যবহারকারীকে আগে জানানো হয় না, video তৈরি হয়ে যায়। এটাই এখন সবচেয়ে বড় বিশ্বাসের ফাঁক।

**7f) Script/design instruction — ✅ আছে।** 8 stage (trending_research, viral_script, audio_script_clone, voice, scene_icon_sync, schedule_automation, packaging, quality_gates), মোট 81 rules (instructions.py + instructions/*.md), Settings থেকে edit করা যায়, custom instruction যোগ করা যায়। AI prompt-এ instruction block + design rules যায়; দ্বিতীয় AI critique+rewrite করে, quality score বেশি হলেই নেওয়া হয় (`generate`)। Provider rotation: Gemini → Groq → OpenRouter (key চালু), Z.AI/Cloudflare key নেই; সব ব্যর্থ হলে template fallback + retry queue note। সীমা: research score-এ competitor তথ্য "unknown" — আসল competitor যাচাই হয় না; লম্বা video (4–20 মিনিট) chapter beat দিয়ে যন্ত্রে বাড়ানো, গভীর script নয়।

**7g) Schedule/trigger — ⚠️ code আছে, live প্রমাণ নেই।** একাধিক trigger (সময়, count, topic খালি হলে auto, kind/type/size/emotion/seconds), scheduler thread প্রতি 20 সেকেন্ডে Asia/Dhaka সময় মেলায় (`scheduler`, `run_trigger`)। কিন্তু: live-এ trigger 0টা সেট করা; Render free server ঘুমিয়ে গেলে scheduler চলবে না (জাগিয়ে রাখার ব্যবস্থা Motion Studio-র জন্য নেই); trigger চললে project তৈরি হয় কিন্তু render/publish পর্যন্ত নিজে যায় না — OK-এর জন্য অপেক্ষা করে। অর্থাৎ "ঘুমের মধ্যে video তৈরি" এখনো প্রমাণিত নয়।

**7h) Assistant — ✅ আছে।** বাংলা chat/voice command (`assistant_command`): ভিডিও বানাও, trigger সেট/চালু/বন্ধ, schedule/queue/project দেখা, render, voice/music/emotion/type/duration বদল, instruction দেখা/যোগ, আজকের idea, status। ভুল transcription ঠিক করার তালিকা আছে (`_FIX`)। Voice input Web Speech bn-BD, spoken reply speechSynthesis। Test 16/16। সীমা: rule-based — জটিল/নতুন ধরনের বাক্যে clarify করে; phone (APK/WebView) mic live প্রমাণ এখনো বাকি।

**7i) Voice sample/clone hook — ⚠️ hook আছে, clone চালু নয়।** যা আছে: এক বড় 2–3 মিনিটের sample upload, নীরবতা দেখে 8 emotion segment auto-split, পরিষ্কার করা (noise gate, loudness −18dB), direction system (voice_direction.py: emotion/style/speed/pitch/pause/emphasis/pronunciation, 8 voice style), clone hook চুক্তি (`_clone_tts`: CLONE_TTS_URL-এ text+direction+reference পাঠায়, hook/CTA scene-এ আগে)। যা নেই: clone engine নিজে — CLONE_TTS_URL সেট করা নেই, live-এ sample-ও নেই (`no_sample`, slots 0/8)। অর্থাৎ এখন voice Gemini/Google-ই, Tahsan-এর গলা নয়। Sample server restart-এ মুছে যেতে পারে (ephemeral storage) — code নিজেই সতর্ক করে।

**7j) Publish queue — ⚠️ queue আছে, publish হয় না।** Batch approve (একবার Final OK) → serial slot (সময় অনুযায়ী একটা করে) → সময় হলে check (`approve_batch`, `publish_due_check`)। কিন্তু YouTube (YT_REFRESH_TOKEN) / Facebook (FB_PAGE_TOKEN) কোনোটাই যুক্ত নয়, তাই item `ready_waiting_connection` হয়ে সৎভাবে অপেক্ষা করে — ভুয়া publish হয় না, এটা ভালো। Publisher code নিজেই নেই: token এলেও "ready_to_publish" পর্যন্তই যায়, আসল upload-এর code লেখা হয়নি। (n8n-এ YouTube আলাদাভাবে যুক্ত আছে, সেটা এই app-এর বাইরে।)

### 8) GitHub workflow অবস্থা (শুধু তথ্য, কাজ নয়)

- Repo: `tahotest1-dot/motion-studio-app` (GitHub), live service: Render `tahsan-motion-studio` (free, Python, build `pip install -r requirements.txt`, start `python3 server.py`)।
- Deploy পদ্ধতি এ পর্যন্ত: zip GitHub repo-তে upload → অস্থায়ী extract workflow দিয়ে flatten → Render manual deploy। v11 ও v12 এভাবেই live হয়েছে।
- **v14 কেন আটকে:** v13 deploy-এর সময় GitHub sign-in-এ email one-time code চেয়েছিল (masked Gmail-এ পাঠানো), code পাওয়া যায়নি বলে deploy থেমে আছে। এর মধ্যে v14 তৈরি হয়ে গেছে — তাই v13 আলাদা deploy না করে সরাসরি v14 zip deploy করলেই হবে। Zip তৈরি ও যাচাই করা: `motion-studio-app-v14.zip`, 39 files, 712 KB।
- ঝুঁকি: Render free-র 750 ঘণ্টা/মাস n8n + Master Agent + Motion Studio মিলে ভাগ; Motion Studio ঘুমালে প্রথম খুলতে ~1 মিনিট (একবার 7 মিনিটও লেগেছে); redeploy/restart-এ project/trigger/sample মুছে যায়।

---

## পরের ধাপের সাজানো ক্রম (কোনটা আগে, কেন, আনুমানিক আকার)

আকারের মাপ: ছোট = কয়েক ঘণ্টা · মাঝারি = ১–২ দিন · বড় = কয়েক দিন+ (একটানা কাজ ধরে)।

| ক্রম | কাজ | কেন আগে | আকার |
|------|-----|----------|------|
| 1 | **v14 live deploy** (GitHub code পেলেই) + live-এ app নিজে video বানিয়ে যাচাই | 10 template/45 icon/anti-misinformation/smooth motion — সব তৈরি, শুধু live-এ নেই; না গেলে বাকি সব কাজের ফল Tahsan দেখতেই পাবে না | ছোট (code পাওয়া সাপেক্ষে) |
| 2 | **Voice route সততা gate**: Gemini quota শেষ হলে robotic voice দিয়ে video না বানিয়ে থামা/জানানো, কোন route-এ voice এলো video-র আগেই দেখানো | 06:39-এর robotic voice-এর অভিযোগের মূল কারণ; বিশ্বাসের প্রশ্ন, code ছোট | ছোট |
| 3 | **Post-render quality gate**: black/খালি frame, লেখা কাটা, contrast ratio, শেষ MP4 loudness মেপে pass/fail | এখন render সফল মানেই ভালো ধরা হয়; এই gate ছাড়া "international মান" দাবি করা যায় না | মাঝারি |
| 4 | **বাংলা typography শক্ত করা (Pillow পথেই)**: যুক্তাক্ষর shaping test, লেখা overflow হলে auto-shrink/wrap gate, সম্ভব হলে 720×1280 render option | Remotion+Chromium free server-এ ভারী; Pillow+raqm+font bundle ইতিমধ্যে আছে, এটাই বাস্তব পথ | মাঝারি |
| 5 | **Look বাড়ানো**: template 10 → 30+, layout/font/pattern সংমিশ্রণ, 72 style-কে render-এ সত্যি কাজে লাগানো; custom style render-এ পৌঁছানো | 150+ look-এর দিকে আসল অগ্রগতি; custom style এখন save হয় কিন্তু দেখা যায় না — সেটা আগে ঠিক করা জরুরি | মাঝারি–বড় |
| 6 | **Word-level caption আসল timing**: voice তৈরি পর speech-to-text/forced alignment দিয়ে শব্দের সময় মাপা (free route যাচাই করে) | Karaoke এখন অনুমান; আসল sync হলে video অনেক বেশি professional লাগবে | বড় (free route অনিশ্চিত) |
| 7 | **Multimodal input**: link (ওয়েব/YouTube বিবরণ পড়ে script), নিজের audio দিয়ে video, ছবি দিয়ে scene; video input সবার শেষে | Topic-এর বাইরে input বাড়লে ব্যবহার অনেক বাড়বে, কিন্তু প্রতিটা আলাদা বড় কাজ | বড় (ধাপে ধাপে) |
| 8 | **Custom look learner**: reference ছবি থেকে রঙ/palette শেখা আগে, তারপর layout/font ধাঁচ | 5 নম্বর (custom style render) না হলে learner শিখলেও দেখানো যাবে না | বড় |
| 9 | **Clone engine যুক্ত করা** (sample live-এ তোলা + engine hook চালু + hook/CTA আগে যাচাই) | Tahsan-এর নিজের গলা মূল চাহিদা, কিন্তু free capacity সীমিত — Gemini voice স্থির হওয়ার পর | বড় (quota সাপেক্ষে) |
| 10 | **Schedule live প্রমাণ + storage স্থায়ী করা** (trigger সেট করে নিজে চলা দেখা, project/sample restart-এ না মোছা) | Automation-এর প্রতিশ্রুতি প্রমাণ ছাড়া বলা যাবে না | মাঝারি |

**বাদ রাখা হয়েছে (নির্দেশ অনুযায়ী):** GitHub Actions দিয়ে render/publish, social media auto-publish — এখন নয়। Publish queue-র আসল upload code-ও সেই সিদ্ধান্তের আওতায় পরে আসবে।

---

## এক নজরে সৎ সারাংশ

Motion Studio এখন একটা কাজ করা বাংলা motion video app: topic দিলে AI script+scene, Gemini voice (quota থাকলে), 10 template/45 icon দিয়ে জীবন্ত motion, MP4 download — local v14-এ সব যাচাই করা, tests সব pass। কিন্তু তিনটা বড় ফাঁক: **(১)** v14 live-এ যায়নি, live এখনো পুরনো v12; **(২)** voice quota শেষ হলে নীরবে robotic voice আসে; **(৩)** render-এর পর মান যাচাইয়ের gate নেই। 150+ look, multimodal input, look learner, আসল word-timing — এগুলো এখনো নেই, উপরের ক্রমে ধাপে ধাপে আসতে হবে।
