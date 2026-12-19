# সব Instruction-এর পূর্ণ বাংলা তালিকা — Motion Studio v10

এই তালিকা তাহসানকে পরে পুরোটা শোনানোর জন্য। Instruction গুলো app-এর backend-এ থাকে
(AI-দের জন্য, Muse-এর জন্য নয়)। Settings → নিয়ম → 'AI-দের instruction যোগ/বদল করো'
থেকে যেকোনো ধাপের নিয়ম বদলানো, নতুন instruction যোগ করা, আর reset করে আগের নিয়ম
ফিরিয়ে দেওয়া যায়। Assistant-কে 'instruction দেখাও' বা 'instruction যোগ করো: …' বললেও হবে।
বদলানো/যোগ করা নিয়ম store-এ থাকে এবং পরের ভিডিও থেকে AI prompt-এ যায়।

## ধাপ 1: Trending Research — প্রফেশনাল YouTuber-এর মতো

**লক্ষ্য:** মানুষ এখন যা খুঁজছে/দেখছে, সেখানে সহজ বাংলায় ফাঁক আছে — এমন বিষয় বাছা, প্রমাণসহ।

**কোথায় রাখা ও কোথায় প্রয়োগ হয়:** Backend: instructions.py + instructions/trending_research.md। প্রয়োগ: fetch_trending/pick_auto_topic-এ research score+verdict, দুর্বল (<৫০) বিষয় auto-pick-এ বাদ; AI draft prompt-এ; project-এর research ফিল্ডে প্রমাণ।

**Input:** Google Trends BD; Google News BD; YouTube/Facebook trending সংকেত (যুক্ত থাকলে); আগের project/used topic তালিকা; নিজের channel analytics (থাকলে)
**Output:** বিষয় + angle; research score /100 + ভাঙন; source + প্রমাণ; keyword/tag পরিকল্পনা; competitor ফাঁক নোট; বাতিলের কারণ (বাদ গেলে)

### নিয়মগুলো
1. আগে চাহিদা, পরে বিষয়: search/trending সংকেত ছাড়া নিজের মাথা থেকে বিষয় বাছা যাবে না।
2. প্রতিটা প্রার্থী বিষয়ে ৬ মাপকাঠি: trend গতি, search চাহিদা, competitor ফাঁক, comment চাহিদা, save/share মূল্য, beginner-fit+ফ্রি টুল যাচাই।
3. Outlier দেখো: ছোট channel-এর ভিডিও অস্বাভাবিক বেশি view পেলে সেটা চাহিদার শক্ত প্রমাণ; বড় channel-এর view প্রমাণ নয়।
4. Competitor check বাধ্যতামূলক: একই বিষয়ে সেরা ৩টা ভিডিওর title/thumbnail/দৈর্ঘ্য/বয়স দেখো; ওদের চেয়ে সহজ/দ্রুত/পরিষ্কার angle না থাকলে বিষয় বাদ।
5. অন্যের script/thumbnail/visual কপি নিষেধ — কাঠামো শেখা যায়, হুবহু নেওয়া যায় না।
6. Keyword গবেষণা: ১টা primary (মানুষ যা লিখে খোঁজে), ৩-৫টা secondary, ৫+ long-tail; বাংলা+পরিচিত English মিশ্রণ (AI, Free, Shorts)।
7. Tag জাদু নয়: tag শুধু বানান-ভিন্নতা/সমার্থক ধরতে; আসল কাজ title+thumbnail+retention-এর।
8. ফ্রি দাবি যাচাই: limit/watermark/commercial শর্ত না জানলে বিষয় queue-তে যাবে না; 'unlimited free' প্রমাণ ছাড়া নিষেধ, limit bypass শেখানো নিষেধ।
9. আগের বিষয় repeat নিষেধ; একই বিষয় হলে নতুন angle+নতুন প্রমাণ লাগবে।
10. Score ৭০+ হলে এখনই বানাও, ৫০-৬৯ হলে queue, ৫০-এর নিচে বাদ — দুর্বল বিষয় জোর করে বানানো যাবে না।
11. প্রমাণ লিখে রাখো: source, তারিখ, score; view/comment সংখ্যা না জানলে 'unknown' — বানিয়ে লেখা যাবে না।
12. সপ্তাহে একবার নিজের analytics দিয়ে মাপকাঠির ওজন ঠিক করো: কোন ধরনের বিষয় সত্যি চলেছে।

### কাজের ধাপ
1. Trending/news থেকে প্রার্থী তোলো
2. নিচের keyword দিয়ে ছাঁকো (AI/Free/টুল/ভিডিও)
3. প্রতিটার score হিসাব করো
4. সেরা ৩টার competitor ফাঁক দেখো
5. ৫টা angle বানিয়ে সবচেয়ে সহজ+নতুনটা বাছো
6. keyword/tag পরিকল্পনা লিখে script stage-এ পাঠাও

### Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে
- source প্রমাণ আছে?
- score >= 50?
- competitor ফাঁক স্পষ্ট?
- ফ্রি limit যাচাই হয়েছে?
- আগের বিষয়ের repeat নয়?

**ব্যর্থ হলে:** Gate-এর একটা না হলে বিষয় বাদ/queue; পরের প্রার্থী নাও — কাজ থামবে না, দুর্বল বিষয়ও যাবে না।

## ধাপ 2: Viral Script — ধরে রাখা যায় এমন লেখা

**লক্ষ্য:** প্রথম ৩ সেকেন্ডে থামানো, শেষ পর্যন্ত ধরে রাখা, save/share/comment পাওয়া — সৎ promise-এ।

**কোথায় রাখা ও কোথায় প্রয়োগ হয়:** Backend: instructions.py + instructions/viral_script.md। প্রয়োগ: AI draft prompt + দ্বিতীয় AI-এর critique prompt-এ; repair_scenes hook/CTA/warning/rehook ঠিক করে; quality gate-এ script অংশের নম্বর।

**Input:** বাছাই করা বিষয়+angle; keyword পরিকল্পনা; ভিডিওর ধরন ও দৈর্ঘ্য; emotion পরিকল্পনা
**Output:** clean script (scene অনুযায়ী); hook-এর ৩টা বিকল্প, সেরাটা বাছা; prompt pack লাইন; CTA+loop লাইন

### নিয়মগুলো
1. Hook ০-৩ সেকেন্ড: ফলাফল/সমস্যা+সংখ্যা/Free শব্দ; সালাম, 'আজকে আমরা', logo/intro নিষেধ।
2. Hook-এর promise ভিডিওতেই পূরণ হবে — clickbait করে ভিতরে ফাঁকা রাখা নিষেধ (retention মরে, channel মরে)।
3. গঠন: Hook → Promise+সৎ ফ্রি limit → নম্বরসহ step (শূন্য থেকে শেষ) → Warning → Prompt pack → CTA+Loop।
4. প্রতি step-এ সঠিক click: টুল কোথায়, কোন বাটন, বাংলা ভয়েস কোথা থেকে, export কীভাবে — beginner যেন আটকে না যায়।
5. এক scene-এ এক idea; voice_line ৫-১২ শব্দের ছোট বাক্য; সহজ spoken বাংলা, পরিচিত English keyword শুধু।
6. মাঝপথে rehook: 'আসল ট্রিক পরের ধাপে' ধরনের kicker; লম্বা ভিডিওতে প্রতি অধ্যায়ে ছোট rehook।
7. Open loop: শুরুতেই শেষের লাভের ইঙ্গিত, মাঝে উত্তর আটকে রাখো, শেষে পূরণ করো।
8. রোবোটিক/বইয়ের ভাষা নিষেধ: বন্ধুকে বোঝানোর মতো, ছোট বাক্য, স্বাভাবিক বিরতি।
9. Prompt pack giveaway: comment keyword দিয়ে ready prompt/instruction দেওয়ার কথা — comment+follow/subscribe-এর আসল কারণ।
10. CTA একটাই স্পষ্ট: YouTube subscribe / Facebook follow + save/share; শেষ লাইন hook-এ loop করে।
11. সংখ্যা/দাবি যাচাই ছাড়া নয়; limit/watermark সত্যি করে বলো।
12. নিজে score করো /100; ৯০-এর নিচে হলে দুর্বল scene rewrite করে তবেই পাঠাও।

### কাজের ধাপ
1. Hook-এর ৩ বিকল্প লিখে সবচেয়ে শক্তটা বাছো
2. Promise+limit এক লাইনে
3. Step গুলো নম্বর দিয়ে শূন্য থেকে শেষ
4. Warning+prompt pack+CTA+loop
5. জোরে পড়ে দেখো — আটকালে সেই লাইন ছোট করো

### Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে
- hook ৩ সেকেন্ডে ফলাফল বলে?
- promise পূরণ হয়েছে?
- প্রতি step-এ click স্পষ্ট?
- rehook আছে?
- CTA+loop আছে?
- কোনো বানানো দাবি নেই?

**ব্যর্থ হলে:** একটা gate না হলে সেই scene rewrite; পুরো script ফেলে দেওয়া নয়, দুর্বল অংশ ঠিক করা।

## ধাপ 3: Audio Script — clone voiceover-এর জন্য নিখুঁত লেখা

**লক্ষ্য:** Script এমনভাবে সাজানো যাতে clone গলা পেশাদার voiceover/podcast/documentary শিল্পীর মতো শোনায়।

**কোথায় রাখা ও কোথায় প্রয়োগ হয়:** Backend: instructions.py + instructions/audio_script_clone.md। প্রয়োগ: AI prompt-এ + voice_direction.py-এর director script/generation sheet-এ প্রতি scene।

**Input:** clean script; voice style (auto/voiceover/podcast/documentary/storyteller/news/tutorial/cartoon); emotion reference segment (sample থাকলে)
**Output:** director script (প্রতি scene directionসহ); generation sheet (chunk+route); উচ্চারণ-ঠিক করা লেখা

### নিয়মগুলো
1. Clean script আর audio script আলাদা: subtitle-এ মূল লেখা, voice-এ উচ্চারণ-বান্ধব লেখা।
2. প্রতি scene-এ direction বাধ্যতামূলক: emotion, delivery style, গতি, pitch, energy, বিরতি, শ্বাস, intonation, জোরের শব্দ।
3. উচ্চারণ: ইংরেজি/টুলের নাম বাংলা respelling (Claude→ক্লড, AI→এআই), সংখ্যা কথায় (৫→পাঁচ, ১০০%→একশো শতাংশ)।
4. তাহসান voiceover শিল্পী নয় — sample থেকে শুধু গলার রং; উচ্চারণ/emotion direction শেখায়, তার ভুল কপি করা যাবে না।
5. Emotion বৈচিত্র্য: hook=উৎসাহী, step=বন্ধুসুলভ, বিস্ময়=অবাক, warning=সিরিয়াস, CTA=হাসিখুশি; একঘেয়ে হলে auto-repair।
6. Chunk: ১-২ বাক্য করে ভাগ; লম্বা একটানা লেখা clone-এ পাঠানো যাবে না (মান পড়ে যায়)।
7. কোন route চলল (clone/Gemini, বা তাহসান বাছলে Google) generation sheet-এ সৎভাবে লেখা থাকবে; quota ব্যর্থ হলে কোন route-এ আটকাল তাও লেখা থাকবে।
8. বিরতি চিহ্ন: কমা=ছোট বিরতি, দাঁড়ি=বড় বিরতি; জোরের শব্দ আলাদা চিহ্নিত।
9. শ্বাসের জায়গা রাখো: ১২ শব্দের বেশি একটানা বাক্য নয়।

### কাজের ধাপ
1. Script scene অনুযায়ী ভাগ করো
2. প্রতি scene-এ emotion+style বসাও
3. উচ্চারণ respelling+সংখ্যা কথায় করো
4. Chunk ভাগ করে generation sheet বানাও

### Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে
- প্রতি scene-এ direction আছে?
- উচ্চারণ ঠিক করা?
- emotion একঘেয়ে নয়?
- chunk ১-২ বাক্য?

**ব্যর্থ হলে:** Direction ছাড়া scene voice stage-এ যাবে না; আগে direction বসাও।

## ধাপ 4: Voice — স্পষ্ট, জোরে, সঠিক উচ্চারণ

**লক্ষ্য:** শুনলেই বোঝা যায়, জোরে স্পষ্ট, emotionসহ — নির্দিষ্ট voice-ই চলবে; quota শেষ হলে থামবে/queue-তে অপেক্ষা, robotic voice দিয়ে finished video নয়।

**কোথায় রাখা ও কোথায় প্রয়োগ হয়:** Backend: instructions.py + instructions/voice.md + VOICE-CHECKLIST.md। প্রয়োগ: build_project_audio-এর নির্দিষ্ট voice gate-এ (clone engine থাকলে clone, না হলে নির্দিষ্ট Gemini TTS; Google free শুধু তাহসান Settings-এ বাছলে, guide tone শুধু test-এর জন্য), clone status সৎ বার্তায়, Settings-এর clone sample অংশে।

**Input:** director script+generation sheet; clone sample/reference (থাকলে); clone engine hook (যুক্ত থাকলে)
**Output:** voice audio (scene syncসহ); কোন scene-এ কোন route চলল তার রেকর্ড

### নিয়মগুলো
1. নির্দিষ্ট voice gate (v15): clone engine যুক্ত থাকলে clone, না হলে নির্দিষ্ট Gemini TTS (directionসহ, পুরো script এক request-এ যতটা পারো)। Quota/route ব্যর্থ হলে থামো ও queue-তে অপেক্ষা করো — নীরবে Google robotic voice বা guide tone দিয়ে finished video বানানো নিষেধ। Google free শুধু তাহসান নিজে Settings-এ বাছলে, guide tone শুধু test-এর জন্য।
2. Clone সততা: sample থাকলেই clone চালু নয় — engine যুক্ত+test না হলে status-এ পরিষ্কার 'এখন Gemini voice, তোমার গলা নয়'।
3. Clone চললে hook+CTA আগে (সবচেয়ে গুরুত্বপূর্ণ), full profile থাকলে সব scene।
4. একটা বড় ২-৩ মিনিটের sample: বিরতি/দৈর্ঘ্য দেখে emotion/style segment auto-split — অংশ কম পেলে কম slot-ই সৎভাবে দেখাবে, জোর করে ৮ ভাগ নয়; noise gate, loudness সমান।
5. Sample-এর পেছনের শব্দ output-এ আসা যাবে না; নীরবতা ছাঁটা+fade বাধ্যতামূলক।
6. আওয়াজ জোরে ও সমান (loud-normalize), clip নয়, ভেজা/দুর্বল নয়।
7. Music voice-এর নিচে (ducking); voice ঢাকা পড়লে music কমাও।
8. খারাপ chunk শুধু সেটুকু আবার বানাও, পুরো voice নয়।
9. Word-by-word timing দাবি করা যাবে না যতক্ষণ প্রমাণ নেই; scene/chunk timing-ই সৎ হিসাব, lip-sync approximate।

### কাজের ধাপ
1. Generation sheet ধরে পুরো script এক request-এ voice বানাও (লম্বা হলে সবচেয়ে কম group)
2. Quota/route ব্যর্থ হলে থামো, queue-তে অপেক্ষা ও সৎ status দাও
3. Loudness সমান করো
4. Music duck করে mix করো
5. শুনে যাচাই: অস্পষ্ট chunk আবার বানাও

### Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে
- সব scene-এর voice আছে?
- আওয়াজ জোরে+সমান?
- route রেকর্ড সৎ?
- clone দাবি প্রমাণসহ?

**ব্যর্থ হলে:** Voice না হলে video থামবে/queue-তে অপেক্ষা করবে সৎ কারণসহ — robotic/guide voice দিয়ে finished video নয়, ভুয়া 'clone হয়েছে' বলা যাবে না।

## ধাপ 5: Scene/Icon Sync — মুখে যা, স্ক্রিনে তাই

**লক্ষ্য:** Voiceover-এ বলা প্রতিটা বিষয় auto-detect করে সেই অনুযায়ী icon/image/movement, ঠিক সময়ে।

**কোথায় রাখা ও কোথায় প্রয়োগ হয়:** Backend: instructions.py + instructions/scene_icon_sync.md। প্রয়োগ: sync_scenes-এ icon/visual cue auto-detect, subtitle=voice_line; quality gate-এ sync অংশের নম্বর।

**Input:** scene list+voice_line; voice timing (scene/chunk); style (AI বাছে)
**Output:** sync করা scene: start/end, subtitle, icon, image keyword, layout, movement, visual cue

### নিয়মগুলো
1. প্রতি scene-এর icon voice_line-এর বিষয় থেকে auto-detect হবে, এলোমেলো নয়।
2. এক scene-এ একাধিক বিষয় বললে visual cue ভাগ হবে: যে বিষয় যখন বলা, তার icon তখনই (scene-এর ভিতরে সময় ভাগ)।
3. Subtitle = voice_line হুবহু; মুখে যা স্ক্রিনে তাই — অমিল হলে scene বাতিল।
4. পরপর একই icon/layout/movement নয়; বৈচিত্র্য বাধ্যতামূলক।
5. Title সর্বোচ্চ ৮ শব্দ, sub ১২; বড় লেখা, মোবাইলে পড়া যায়।
6. Image নিজের generated/free-license; placeholder দিয়ে publish নয়; chart-এর সংখ্যা যাচাই ছাড়া নয়।
7. Movement অর্থবহ: zoom=জোর, pan=তালিকা, pop=নতুন বিষয়; এলোমেলো নাড়াচাড়া নয়।
8. Scene সময় voice-এর সাথে মিলবে: start/end-এ ফাঁক নয়, মোট সময় target-এর মধ্যে।
9. Style AI নিজে বাছে (৭২টা থেকে), তাহসানকে বাছতে হবে না।

### কাজের ধাপ
1. Voice_line থেকে বিষয় detect করো
2. Icon/image/layout/movement বসাও
3. Visual cue সময় ভাগ করো
4. Subtitle মিলিয়ে দেখো

### Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে
- প্রতি scene-এ icon বিষয়-মিল?
- subtitle=voice_line?
- পরপর একই visual নয়?
- start/end ফাঁকহীন?

**ব্যর্থ হলে:** Sync ভাঙলে auto-repair (icon/layout বদল); তবু না মিললে scene আবার সাজাও।

## ধাপ 6: Schedule Automation — ঘুমালেও চলবে, ভুল হবে না

**লক্ষ্য:** একবার time সেট, প্রতিদিন auto বিষয়→script→voice→video→queue; একবার batch OK, serial publish।

**কোথায় রাখা ও কোথায় প্রয়োগ হয়:** Backend: instructions.py + instructions/schedule_automation.md। প্রয়োগ: scheduler/run_trigger/approve_batch/publish_due_check-এ; assistant-এর সাধারণ উত্তরের prompt-এও।

**Input:** trigger time গুলো (যত খুশি); প্রতি time-এ কয়টা ভিডিও; publish time গুলো
**Output:** সময়মতো তৈরি project; publish queue (serial); সৎ status প্রতিটা ধাপে

### নিয়মগুলো
1. Trigger যত খুশি যোগ/বদল/মুছা যাবে; প্রতিটা time-এ আলাদা auto বিষয়, repeat নয়।
2. বিষয় খালি থাকলে trending research stage নিজে বাছবে — তাহসানকে idea দিতে হবে না।
3. Script AI limit শেষ হলে rotation-এ পরের AI; সব ব্যর্থ হলে template draft+retry queue। কিন্তু voice quota শেষ হলে নির্দিষ্ট voice বদলানো যাবে না — video queue-তে অপেক্ষা করবে, robotic voice দিয়ে শেষ করা যাবে না।
4. তৈরি ভিডিও queue-তে যাবে; তাহসানের Final OK ছাড়া publish নয়।
5. একবার batch approve = সব ভিডিও serial slot-এ; ঘুমিয়ে থাকলেও সময়মতো একটা করে এগোবে।
6. YouTube/Facebook যুক্ত না থাকলে item ready হয়ে অপেক্ষা করবে — ভুয়া publish কখনো নয়; যুক্ত হলেই একই queue থেকে যাবে, আবার approve লাগবে না।
7. একই time-এ দুটো publish নয়; serial মানে একটা করে।
8. ব্যর্থ হলে সঙ্গে সঙ্গে সৎভাবে জানাও; চুপ করে থাকা যাবে না।
9. Free server ঘুমালে/restart-এ data মুছতে পারে — গুরুত্বপূর্ণ output download/backup-এর কথা মনে করিয়ে দাও।

### কাজের ধাপ
1. Time অনুযায়ী trigger চালাও
2. Research→script→audio script→voice→scene→packaging
3. Quality gate পার হলে queue
4. Batch OK থাকলে serial publish slot

### Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে
- trigger সময় ঠিক (Asia/Dhaka)?
- বিষয় repeat নয়?
- Final OK ছাড়া publish আটকানো?
- ব্যর্থতায় সৎ status?

**ব্যর্থ হলে:** কোনো ধাপ ব্যর্থ হলে draft+retry queue+সৎ note; publish gate কখনো bypass নয়।

## ধাপ 7: Packaging — Title/Thumbnail/Tags যা click আনে

**লক্ষ্য:** সঠিক মানুষের কাছে পৌঁছানো: খুঁজলে পাওয়া যায়, দেখলে click হয়, click করলে ঠকা লাগে না।

**কোথায় রাখা ও কোথায় প্রয়োগ হয়:** Backend: instructions.py + instructions/packaging.md। প্রয়োগ: create_project-এ packaging ফিল্ড (title/description/tags/thumbnail/pinned comment/chapter); assistant-কে 'packaging দেখাও' বললে শোনায়।

**Input:** বিষয়+keyword পরিকল্পনা; script-এর promise; platform (YouTube/Facebook)
**Output:** title বিকল্প ৫টা, সেরাটা বাছা; description; tags+hashtags; thumbnail লেখা+spec; pinned comment; chapter (লম্বা ভিডিওতে)

### নিয়মগুলো
1. Title: primary keyword সামনে, সহজ বাংলা+AI/Free, সংখ্যা/ফলাফল থাকলে ভালো, ৬০ অক্ষরের মধ্যে রাখার চেষ্টা।
2. Title আর thumbnail একই কথা দুবার নয়: title বলে কী, thumbnail বলে কেন/কতটা — দুটো মিলে পুরো promise।
3. Thumbnail লেখা ৩-৪ শব্দ, বড়, মোবাইলে পড়া যায়; মুখ/বস্তু বড়, পেছনে ভিড় নয়।
4. Clickbait সীমা: title-এর promise ভিডিওতে না থাকলে title বাতিল। পুরনো ধরন ('মুখ না দেখিয়ে') নয়।
5. Description: প্রথম ২ লাইনে keyword+লাভ, তারপর step/chapter, prompt pack পাওয়ার উপায়, সৎ limit নোট।
6. Tags: primary+secondary+long-tail+বানান-ভিন্নতা, ১৫-২০টা; অপ্রাসঙ্গিক tag দিয়ে ভরানো যাবে না।
7. Hashtags ৩-৫টা (#Shorts শুধু Short-এ); বেশি hashtag spam দেখায়।
8. Pinned comment: prompt pack keyword+একটা প্রশ্ন — comment বাড়ানোর জন্য।
9. Long ভিডিওতে chapter timestamp; Short-এ প্রথম লাইনেই hook keyword।
10. Platform অনুযায়ী CTA: YouTube subscribe, Facebook follow; একই caption হুবহু দুই জায়গায় নয়।

### কাজের ধাপ
1. Keyword দিয়ে ৫ title বানাও
2. সেরা title+thumbnail জুটি বাছো
3. Description+tags+hashtag সাজাও
4. Pinned comment+chapter লেখো

### Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে
- title-এ keyword+promise?
- thumbnail ৩-৪ শব্দ?
- tags প্রাসঙ্গিক?
- promise ভিডিওতে আছে?

**ব্যর্থ হলে:** Promise না মিললে title/thumbnail বদলাও; ভিডিও বদলানো নয়।

## ধাপ 8: Quality Gates — ১০০-তে ১০০, না হলে ঠিক করে তবেই

**লক্ষ্য:** কোনো stage দুর্বল থাকলে ভিডিও এগোবে না; auto-repair, তবু না হলে সৎভাবে আটকাবে।

**কোথায় রাখা ও কোথায় প্রয়োগ হয়:** Backend: instructions.py + instructions/quality_gates.md। প্রয়োগ: quality_gate/quality_report code-এ weighted /100, কঠিন gate; project-এর quality ফিল্ডে stage ভাঙন।

**Input:** সব stage-এর output
**Output:** score /100 + stage ভাঙন; কোন check ব্যর্থ তার তালিকা

### নিয়মগুলো
1. Score code দিয়ে হিসাব হবে, AI-এর নিজের দাবি দিয়ে নয়।
2. ওজন: research ১০, script ২৫, audio script ১৫, voice ১৫, scene sync ২০, packaging ১৫ = ১০০।
3. ৯০+ হলে pass; ৮৫-৮৯ হলে auto-repair করে আবার score; ৮৫-এর নিচে queue-তে যাবে না, আগে ঠিক করো।
4. কঠিন gate (একটা ভাঙলেই আটকাবে): hook প্রথমে, CTA শেষে, warning আছে, subtitle=voice, Final OK ছাড়া publish নয়, বানানো দাবি নয়।
5. Repair মানে দুর্বল অংশ ঠিক করা, পুরো ফেলে দেওয়া নয়; repair-এর পর আবার পুরো gate।
6. Score-এর ভাঙন project-এ লেখা থাকবে — কোন stage কত পেল, কেন কাটল। যে stage-এর প্রমাণ নেই (research/packaging/voice score দেওয়া হয়নি) সেটা unknown — default নম্বর বসিয়ে score বাড়ানো যাবে না, unknown থাকলে pass নয়। Audio script আর voice আলাদা প্রমাণে গুনতে হবে, এক score দুবার নয় (direction score = audio script, voice score শুধু আসল voice তৈরি হওয়ার পর)।
7. Template fallback draft হলেও gate চলবে; fallback বলে ছাড় নেই, তবে সৎভাবে 'fallback' লেখা থাকবে।
8. সপ্তাহে একবার ব্যর্থ check গুলো দেখে instruction বদলাও — একই ভুল বারবার হলে নিয়মই ঠিক করো।

### কাজের ধাপ
1. প্রতি stage score করো
2. কঠিন gate যাচাই করো
3. দুর্বল অংশ repair করে re-score

### Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে
- score >= 90 (repair-এর পর)?
- কঠিন gate সব ঠিক?
- ভাঙন লেখা আছে?

**ব্যর্থ হলে:** Gate না পার হলে ভিডিও queue-তে অপেক্ষা+কারণ লেখা; জোর করে publish নয়।

---
মোট 8 ধাপ, 81টা নিয়ম।
এছাড়া আগের Strict Rules (HOOK, গঠন, rehook, শব্দসীমা, সততা, visual, auto idea,
publish gate, quality gate, voice direction, clone সততা) RULES তালিকায় আছে এবং
Settings-এর নিয়ম অংশে দেখা যায়; assistant-কে 'নিয়ম দেখাও' বললে শোনায়।
