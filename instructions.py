#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Motion Studio v10 — প্রতিটা stage-এর কঠোর instruction (backend-এই থাকে, home-এ নয়)।
একটাই সত্যের উৎস: এই module থেকে AI prompt, assistant উত্তর, /api/instructions
আর instructions/*.md doc তৈরি হয় — যাতে নিয়ম আর প্রয়োগ আলাদা না হয়।
নীতি: দ্রুত সাফল্য মানে clickbait নয় — সৎ promise, শক্ত hook, retention, save/share।
কোনো সংখ্যা/দাবি প্রমাণ ছাড়া বানানো যাবে না; অজানা থাকলে "unknown" লিখতে হবে।
"""
import re

STAGE_ORDER = ["trending_research", "viral_script", "audio_script_clone", "voice",
               "scene_icon_sync", "schedule_automation", "packaging", "quality_gates"]

STAGES = {
"trending_research": {
 "title": "Trending Research — প্রফেশনাল YouTuber-এর মতো",
 "goal": "মানুষ এখন যা খুঁজছে/দেখছে, সেখানে সহজ বাংলায় ফাঁক আছে — এমন বিষয় বাছা, প্রমাণসহ।",
 "inputs": ["Google Trends BD", "Google News BD", "YouTube/Facebook trending সংকেত (যুক্ত থাকলে)",
            "আগের project/used topic তালিকা", "নিজের channel analytics (থাকলে)"],
 "outputs": ["বিষয় + angle", "research score /100 + ভাঙন", "source + প্রমাণ", "keyword/tag পরিকল্পনা",
             "competitor ফাঁক নোট", "বাতিলের কারণ (বাদ গেলে)"],
 "rules": [
  "আগে চাহিদা, পরে বিষয়: search/trending সংকেত ছাড়া নিজের মাথা থেকে বিষয় বাছা যাবে না।",
  "প্রতিটা প্রার্থী বিষয়ে ৬ মাপকাঠি: trend গতি, search চাহিদা, competitor ফাঁক, comment চাহিদা, save/share মূল্য, beginner-fit+ফ্রি টুল যাচাই।",
  "Outlier দেখো: ছোট channel-এর ভিডিও অস্বাভাবিক বেশি view পেলে সেটা চাহিদার শক্ত প্রমাণ; বড় channel-এর view প্রমাণ নয়।",
  "Competitor check বাধ্যতামূলক: একই বিষয়ে সেরা ৩টা ভিডিওর title/thumbnail/দৈর্ঘ্য/বয়স দেখো; ওদের চেয়ে সহজ/দ্রুত/পরিষ্কার angle না থাকলে বিষয় বাদ।",
  "অন্যের script/thumbnail/visual কপি নিষেধ — কাঠামো শেখা যায়, হুবহু নেওয়া যায় না।",
  "Keyword গবেষণা: ১টা primary (মানুষ যা লিখে খোঁজে), ৩-৫টা secondary, ৫+ long-tail; বাংলা+পরিচিত English মিশ্রণ (AI, Free, Shorts)।",
  "Tag জাদু নয়: tag শুধু বানান-ভিন্নতা/সমার্থক ধরতে; আসল কাজ title+thumbnail+retention-এর।",
  "ফ্রি দাবি যাচাই: limit/watermark/commercial শর্ত না জানলে বিষয় queue-তে যাবে না; 'unlimited free' প্রমাণ ছাড়া নিষেধ, limit bypass শেখানো নিষেধ।",
  "আগের বিষয় repeat নিষেধ; একই বিষয় হলে নতুন angle+নতুন প্রমাণ লাগবে।",
  "Score ৭০+ হলে এখনই বানাও, ৫০-৬৯ হলে queue, ৫০-এর নিচে বাদ — দুর্বল বিষয় জোর করে বানানো যাবে না।",
  "প্রমাণ লিখে রাখো: source, তারিখ, score; view/comment সংখ্যা না জানলে 'unknown' — বানিয়ে লেখা যাবে না।",
  "সপ্তাহে একবার নিজের analytics দিয়ে মাপকাঠির ওজন ঠিক করো: কোন ধরনের বিষয় সত্যি চলেছে।",
 ],
 "steps": ["Trending/news থেকে প্রার্থী তোলো", "নিচের keyword দিয়ে ছাঁকো (AI/Free/টুল/ভিডিও)",
           "প্রতিটার score হিসাব করো", "সেরা ৩টার competitor ফাঁক দেখো",
           "৫টা angle বানিয়ে সবচেয়ে সহজ+নতুনটা বাছো", "keyword/tag পরিকল্পনা লিখে script stage-এ পাঠাও"],
 "gate": ["source প্রমাণ আছে?", "score >= 50?", "competitor ফাঁক স্পষ্ট?", "ফ্রি limit যাচাই হয়েছে?",
          "আগের বিষয়ের repeat নয়?"],
 "fail": "Gate-এর একটা না হলে বিষয় বাদ/queue; পরের প্রার্থী নাও — কাজ থামবে না, দুর্বল বিষয়ও যাবে না।",
},
"viral_script": {
 "title": "Viral Script — ধরে রাখা যায় এমন লেখা",
 "goal": "প্রথম ৩ সেকেন্ডে থামানো, শেষ পর্যন্ত ধরে রাখা, save/share/comment পাওয়া — সৎ promise-এ।",
 "inputs": ["বাছাই করা বিষয়+angle", "keyword পরিকল্পনা", "ভিডিওর ধরন ও দৈর্ঘ্য", "emotion পরিকল্পনা"],
 "outputs": ["clean script (scene অনুযায়ী)", "hook-এর ৩টা বিকল্প, সেরাটা বাছা", "prompt pack লাইন", "CTA+loop লাইন"],
 "rules": [
  "Hook ০-৩ সেকেন্ড: ফলাফল/সমস্যা+সংখ্যা/Free শব্দ; সালাম, 'আজকে আমরা', logo/intro নিষেধ।",
  "Hook-এর promise ভিডিওতেই পূরণ হবে — clickbait করে ভিতরে ফাঁকা রাখা নিষেধ (retention মরে, channel মরে)।",
  "গঠন: Hook → Promise+সৎ ফ্রি limit → নম্বরসহ step (শূন্য থেকে শেষ) → Warning → Prompt pack → CTA+Loop।",
  "প্রতি step-এ সঠিক click: টুল কোথায়, কোন বাটন, বাংলা ভয়েস কোথা থেকে, export কীভাবে — beginner যেন আটকে না যায়।",
  "এক scene-এ এক idea; voice_line ৫-১২ শব্দের ছোট বাক্য; সহজ spoken বাংলা, পরিচিত English keyword শুধু।",
  "মাঝপথে rehook: 'আসল ট্রিক পরের ধাপে' ধরনের kicker; লম্বা ভিডিওতে প্রতি অধ্যায়ে ছোট rehook।",
  "Open loop: শুরুতেই শেষের লাভের ইঙ্গিত, মাঝে উত্তর আটকে রাখো, শেষে পূরণ করো।",
  "রোবোটিক/বইয়ের ভাষা নিষেধ: বন্ধুকে বোঝানোর মতো, ছোট বাক্য, স্বাভাবিক বিরতি।",
  "Prompt pack giveaway: comment keyword দিয়ে ready prompt/instruction দেওয়ার কথা — comment+follow/subscribe-এর আসল কারণ।",
  "CTA একটাই স্পষ্ট: YouTube subscribe / Facebook follow + save/share; শেষ লাইন hook-এ loop করে।",
  "সংখ্যা/দাবি যাচাই ছাড়া নয়; limit/watermark সত্যি করে বলো।",
  "মিথ্যা দাবি সম্পূর্ণ নিষেধ: '১০০% ফ্রি', 'ওয়াটারমার্ক নাই/ছাড়া', 'unlimited/সীমা নেই', 'শূন্য টাকায় সব', 'সারাজীবন ফ্রি' — প্রমাণ ছাড়া লেখা যাবে না; code নিজে বদলে সৎ লেখা বসায়। Warning scene-এ আসল ফ্রি limit বলা বাধ্যতামূলক, না থাকলে code যোগ করে। যে বাটন/ধাপ নিশ্চিত জানো না বানিয়ে লিখবে না।",
  "নিজে score করো /100; ৯০-এর নিচে হলে দুর্বল scene rewrite করে তবেই পাঠাও।",
 ],
 "steps": ["Hook-এর ৩ বিকল্প লিখে সবচেয়ে শক্তটা বাছো", "Promise+limit এক লাইনে",
           "Step গুলো নম্বর দিয়ে শূন্য থেকে শেষ", "Warning+prompt pack+CTA+loop",
           "জোরে পড়ে দেখো — আটকালে সেই লাইন ছোট করো"],
 "gate": ["hook ৩ সেকেন্ডে ফলাফল বলে?", "promise পূরণ হয়েছে?", "প্রতি step-এ click স্পষ্ট?",
          "rehook আছে?", "CTA+loop আছে?", "কোনো বানানো দাবি নেই?"],
 "fail": "একটা gate না হলে সেই scene rewrite; পুরো script ফেলে দেওয়া নয়, দুর্বল অংশ ঠিক করা।",
},
"audio_script_clone": {
 "title": "Audio Script — clone voiceover-এর জন্য নিখুঁত লেখা",
 "goal": "Script এমনভাবে সাজানো যাতে clone গলা পেশাদার voiceover/podcast/documentary শিল্পীর মতো শোনায়।",
 "inputs": ["clean script", "voice style (auto/voiceover/podcast/documentary/storyteller/news/tutorial/cartoon)",
            "emotion reference segment (sample থাকলে)"],
 "outputs": ["director script (প্রতি scene directionসহ)", "generation sheet (chunk+route)", "উচ্চারণ-ঠিক করা লেখা"],
 "rules": [
  "Clean script আর audio script আলাদা: subtitle-এ মূল লেখা, voice-এ উচ্চারণ-বান্ধব লেখা।",
  "প্রতি scene-এ direction বাধ্যতামূলক: emotion, delivery style, গতি, pitch, energy, বিরতি, শ্বাস, intonation, জোরের শব্দ।",
  "উচ্চারণ: ইংরেজি/টুলের নাম বাংলা respelling (Claude→ক্লড, AI→এআই), সংখ্যা কথায় (৫→পাঁচ, ১০০%→একশো শতাংশ)।",
  "তাহসান voiceover শিল্পী নয় — sample থেকে শুধু গলার রং; উচ্চারণ/emotion direction শেখায়, তার ভুল কপি করা যাবে না।",
  "Emotion বৈচিত্র্য: hook=উৎসাহী, step=বন্ধুসুলভ, বিস্ময়=অবাক, warning=সিরিয়াস, CTA=হাসিখুশি; একঘেয়ে হলে auto-repair।",
  "Chunk: ১-২ বাক্য করে ভাগ; লম্বা একটানা লেখা clone-এ পাঠানো যাবে না (মান পড়ে যায়)।",
  "কোন route চলল (clone/Gemini, বা তাহসান বাছলে Google) generation sheet-এ সৎভাবে লেখা থাকবে; quota ব্যর্থ হলে কোন route-এ আটকাল তাও লেখা থাকবে।",
  "বিরতি চিহ্ন: কমা=ছোট বিরতি, দাঁড়ি=বড় বিরতি; জোরের শব্দ আলাদা চিহ্নিত।",
  "শ্বাসের জায়গা রাখো: ১২ শব্দের বেশি একটানা বাক্য নয়।",
 ],
 "steps": ["Script scene অনুযায়ী ভাগ করো", "প্রতি scene-এ emotion+style বসাও",
           "উচ্চারণ respelling+সংখ্যা কথায় করো", "Chunk ভাগ করে generation sheet বানাও"],
 "gate": ["প্রতি scene-এ direction আছে?", "উচ্চারণ ঠিক করা?", "emotion একঘেয়ে নয়?", "chunk ১-২ বাক্য?"],
 "fail": "Direction ছাড়া scene voice stage-এ যাবে না; আগে direction বসাও।",
},
"voice": {
 "title": "Voice — স্পষ্ট, জোরে, সঠিক উচ্চারণ",
 "goal": "শুনলেই বোঝা যায়, জোরে স্পষ্ট, emotionসহ — নির্দিষ্ট voice-ই চলবে; quota শেষ হলে থামবে/queue-তে অপেক্ষা, robotic voice দিয়ে finished video নয়।",
 "inputs": ["director script+generation sheet", "clone sample/reference (থাকলে)", "clone engine hook (যুক্ত থাকলে)"],
 "outputs": ["voice audio (scene syncসহ)", "কোন scene-এ কোন route চলল তার রেকর্ড"],
 "rules": [
  "নির্দিষ্ট voice gate (v15): clone engine যুক্ত থাকলে clone, না হলে নির্দিষ্ট Gemini TTS (directionসহ, পুরো script এক request-এ যতটা পারো)। Quota/route ব্যর্থ হলে থামো ও queue-তে অপেক্ষা করো — নীরবে Google robotic voice বা guide tone দিয়ে finished video বানানো নিষেধ। Google free শুধু তাহসান নিজে Settings-এ বাছলে, guide tone শুধু test-এর জন্য।",
  "Clone সততা: sample থাকলেই clone চালু নয় — engine যুক্ত+test না হলে status-এ পরিষ্কার 'এখন Gemini voice, তোমার গলা নয়'।",
  "Clone চললে hook+CTA আগে (সবচেয়ে গুরুত্বপূর্ণ), full profile থাকলে সব scene।",
  "একটা বড় ২-৩ মিনিটের sample: বিরতি/দৈর্ঘ্য দেখে emotion/style segment auto-split — অংশ কম পেলে কম slot-ই সৎভাবে দেখাবে, জোর করে ৮ ভাগ নয়; noise gate, loudness সমান।",
  "Sample-এর পেছনের শব্দ output-এ আসা যাবে না; নীরবতা ছাঁটা+fade বাধ্যতামূলক।",
  "আওয়াজ জোরে ও সমান (loud-normalize), clip নয়, ভেজা/দুর্বল নয়।",
  "Music voice-এর নিচে (ducking); voice ঢাকা পড়লে music কমাও।",
  "খারাপ chunk শুধু সেটুকু আবার বানাও, পুরো voice নয়।",
  "Word-by-word timing দাবি করা যাবে না যতক্ষণ প্রমাণ নেই; scene/chunk timing-ই সৎ হিসাব, lip-sync approximate।",
 ],
 "steps": ["Generation sheet ধরে পুরো script এক request-এ voice বানাও (লম্বা হলে সবচেয়ে কম group)", "Quota/route ব্যর্থ হলে থামো, queue-তে অপেক্ষা ও সৎ status দাও",
           "Loudness সমান করো", "Music duck করে mix করো", "শুনে যাচাই: অস্পষ্ট chunk আবার বানাও"],
 "gate": ["সব scene-এর voice আছে?", "আওয়াজ জোরে+সমান?", "route রেকর্ড সৎ?", "clone দাবি প্রমাণসহ?"],
 "fail": "Voice না হলে video থামবে/queue-তে অপেক্ষা করবে সৎ কারণসহ — robotic/guide voice দিয়ে finished video নয়, ভুয়া 'clone হয়েছে' বলা যাবে না।",
},
"scene_icon_sync": {
 "title": "Scene/Icon Sync — মুখে যা, স্ক্রিনে তাই",
 "goal": "Voiceover-এ বলা প্রতিটা বিষয় auto-detect করে সেই অনুযায়ী icon/image/movement, ঠিক সময়ে।",
 "inputs": ["scene list+voice_line", "voice timing (scene/chunk)", "style (AI বাছে)"],
 "outputs": ["sync করা scene: start/end, subtitle, icon, image keyword, layout, movement, visual cue"],
 "rules": [
  "প্রতি scene-এর icon voice_line-এর বিষয় থেকে auto-detect হবে, এলোমেলো নয়।",
  "এক scene-এ একাধিক বিষয় বললে visual cue ভাগ হবে: যে বিষয় যখন বলা, তার icon তখনই (scene-এর ভিতরে সময় ভাগ)।",
  "Subtitle = voice_line হুবহু; মুখে যা স্ক্রিনে তাই — অমিল হলে scene বাতিল।",
  "পরপর একই icon/layout/movement নয়; বৈচিত্র্য বাধ্যতামূলক।",
  "Title সর্বোচ্চ ৮ শব্দ, sub ১২; বড় লেখা, মোবাইলে পড়া যায়।",
  "Image নিজের generated/free-license; placeholder দিয়ে publish নয়; chart-এর সংখ্যা যাচাই ছাড়া নয়।",
  "Movement অর্থবহ: zoom=জোর, pan=তালিকা, pop=নতুন বিষয়; এলোমেলো নাড়াচাড়া নয়।",
  "Scene সময় voice-এর সাথে মিলবে: start/end-এ ফাঁক নয়, মোট সময় target-এর মধ্যে।",
  "Style AI নিজে বাছে (৭২টা থেকে), তাহসানকে বাছতে হবে না।",
  "Design v14: ১০টা template (dark-neon/clean-light/gradient-bold/news-red/documentary-warm/cartoon-bright/minimal-white/purple-tech/teal-fresh/sunset-promo) থেকে scene type অনুযায়ী app নিজে বাছে (warning=news-red, cta=sunset/cartoon, documentary=warm, news=red, tutorial=purple/clean); পরপর একই template নয়।",
  "Icon v14: ৪৫টা vector icon-এর library থেকে voice_line-এর keyword অনুযায়ী auto-detect (টাকা=money, ভয়েস=mic, সতর্ক=warning, ডাউনলোড=download...); পরপর একই icon/layout নয়, layout-এ chart/phone/text বৈচিত্র্য।",
 ],
 "steps": ["Voice_line থেকে বিষয় detect করো", "Icon/image/layout/movement বসাও",
           "Visual cue সময় ভাগ করো", "Subtitle মিলিয়ে দেখো"],
 "gate": ["প্রতি scene-এ icon বিষয়-মিল?", "subtitle=voice_line?", "পরপর একই visual নয়?",
          "start/end ফাঁকহীন?", "পরপর একই template নয়?", "warning-এ সৎ limit আছে?"],
 "fail": "Sync ভাঙলে auto-repair (icon/layout বদল); তবু না মিললে scene আবার সাজাও।",
},
"schedule_automation": {
 "title": "Schedule Automation — ঘুমালেও চলবে, ভুল হবে না",
 "goal": "একবার time সেট, প্রতিদিন auto বিষয়→script→voice→video→queue; একবার batch OK, serial publish।",
 "inputs": ["trigger time গুলো (যত খুশি)", "প্রতি time-এ কয়টা ভিডিও", "publish time গুলো"],
 "outputs": ["সময়মতো তৈরি project", "publish queue (serial)", "সৎ status প্রতিটা ধাপে"],
 "rules": [
  "Trigger যত খুশি যোগ/বদল/মুছা যাবে; প্রতিটা time-এ আলাদা auto বিষয়, repeat নয়।",
  "বিষয় খালি থাকলে trending research stage নিজে বাছবে — তাহসানকে idea দিতে হবে না।",
  "Script AI limit শেষ হলে rotation-এ পরের AI; সব ব্যর্থ হলে template draft+retry queue। কিন্তু voice quota শেষ হলে নির্দিষ্ট voice বদলানো যাবে না — video queue-তে অপেক্ষা করবে, robotic voice দিয়ে শেষ করা যাবে না।",
  "তৈরি ভিডিও queue-তে যাবে; তাহসানের Final OK ছাড়া publish নয়।",
  "একবার batch approve = সব ভিডিও serial slot-এ; ঘুমিয়ে থাকলেও সময়মতো একটা করে এগোবে।",
  "YouTube/Facebook যুক্ত না থাকলে item ready হয়ে অপেক্ষা করবে — ভুয়া publish কখনো নয়; যুক্ত হলেই একই queue থেকে যাবে, আবার approve লাগবে না।",
  "একই time-এ দুটো publish নয়; serial মানে একটা করে।",
  "ব্যর্থ হলে সঙ্গে সঙ্গে সৎভাবে জানাও; চুপ করে থাকা যাবে না।",
  "Free server ঘুমালে/restart-এ data মুছতে পারে — গুরুত্বপূর্ণ output download/backup-এর কথা মনে করিয়ে দাও।",
 ],
 "steps": ["Time অনুযায়ী trigger চালাও", "Research→script→audio script→voice→scene→packaging",
           "Quality gate পার হলে queue", "Batch OK থাকলে serial publish slot"],
 "gate": ["trigger সময় ঠিক (Asia/Dhaka)?", "বিষয় repeat নয়?", "Final OK ছাড়া publish আটকানো?",
          "ব্যর্থতায় সৎ status?"],
 "fail": "কোনো ধাপ ব্যর্থ হলে draft+retry queue+সৎ note; publish gate কখনো bypass নয়।",
},
"packaging": {
 "title": "Packaging — Title/Thumbnail/Tags যা click আনে",
 "goal": "সঠিক মানুষের কাছে পৌঁছানো: খুঁজলে পাওয়া যায়, দেখলে click হয়, click করলে ঠকা লাগে না।",
 "inputs": ["বিষয়+keyword পরিকল্পনা", "script-এর promise", "platform (YouTube/Facebook)"],
 "outputs": ["title বিকল্প ৫টা, সেরাটা বাছা", "description", "tags+hashtags", "thumbnail লেখা+spec",
             "pinned comment", "chapter (লম্বা ভিডিওতে)"],
 "rules": [
  "Title: primary keyword সামনে, সহজ বাংলা+AI/Free, সংখ্যা/ফলাফল থাকলে ভালো, ৬০ অক্ষরের মধ্যে রাখার চেষ্টা।",
  "Title আর thumbnail একই কথা দুবার নয়: title বলে কী, thumbnail বলে কেন/কতটা — দুটো মিলে পুরো promise।",
  "Thumbnail লেখা ৩-৪ শব্দ, বড়, মোবাইলে পড়া যায়; মুখ/বস্তু বড়, পেছনে ভিড় নয়।",
  "Clickbait সীমা: title-এর promise ভিডিওতে না থাকলে title বাতিল। পুরনো ধরন ('মুখ না দেখিয়ে') নয়।",
  "Description: প্রথম ২ লাইনে keyword+লাভ, তারপর step/chapter, prompt pack পাওয়ার উপায়, সৎ limit নোট।",
  "Tags: primary+secondary+long-tail+বানান-ভিন্নতা, ১৫-২০টা; অপ্রাসঙ্গিক tag দিয়ে ভরানো যাবে না।",
  "Hashtags ৩-৫টা (#Shorts শুধু Short-এ); বেশি hashtag spam দেখায়।",
  "Pinned comment: prompt pack keyword+একটা প্রশ্ন — comment বাড়ানোর জন্য।",
  "Long ভিডিওতে chapter timestamp; Short-এ প্রথম লাইনেই hook keyword।",
  "Platform অনুযায়ী CTA: YouTube subscribe, Facebook follow; একই caption হুবহু দুই জায়গায় নয়।",
 ],
 "steps": ["Keyword দিয়ে ৫ title বানাও", "সেরা title+thumbnail জুটি বাছো",
           "Description+tags+hashtag সাজাও", "Pinned comment+chapter লেখো"],
 "gate": ["title-এ keyword+promise?", "thumbnail ৩-৪ শব্দ?", "tags প্রাসঙ্গিক?",
          "promise ভিডিওতে আছে?"],
 "fail": "Promise না মিললে title/thumbnail বদলাও; ভিডিও বদলানো নয়।",
},
"quality_gates": {
 "title": "Quality Gates — ১০০-তে ১০০, না হলে ঠিক করে তবেই",
 "goal": "কোনো stage দুর্বল থাকলে ভিডিও এগোবে না; auto-repair, তবু না হলে সৎভাবে আটকাবে।",
 "inputs": ["সব stage-এর output"], "outputs": ["score /100 + stage ভাঙন", "কোন check ব্যর্থ তার তালিকা"],
 "rules": [
  "Score code দিয়ে হিসাব হবে, AI-এর নিজের দাবি দিয়ে নয়।",
  "ওজন: research ১০, script ২৫, audio script ১৫, voice ১৫, scene sync ২০, packaging ১৫ = ১০০।",
  "৯০+ হলে pass; ৮৫-৮৯ হলে auto-repair করে আবার score; ৮৫-এর নিচে queue-তে যাবে না, আগে ঠিক করো।",
  "কঠিন gate (একটা ভাঙলেই আটকাবে): hook প্রথমে, CTA শেষে, warning আছে, subtitle=voice, Final OK ছাড়া publish নয়, বানানো দাবি নয়।",
  "Repair মানে দুর্বল অংশ ঠিক করা, পুরো ফেলে দেওয়া নয়; repair-এর পর আবার পুরো gate।",
  "Score-এর ভাঙন project-এ লেখা থাকবে — কোন stage কত পেল, কেন কাটল। যে stage-এর প্রমাণ নেই (research/packaging/voice score দেওয়া হয়নি) সেটা unknown — default নম্বর বসিয়ে score বাড়ানো যাবে না, unknown থাকলে pass নয়। Audio script আর voice আলাদা প্রমাণে গুনতে হবে, এক score দুবার নয়।",
  "Template fallback draft হলেও gate চলবে; fallback বলে ছাড় নেই, তবে সৎভাবে 'fallback' লেখা থাকবে।",
  "সপ্তাহে একবার ব্যর্থ check গুলো দেখে instruction বদলাও — একই ভুল বারবার হলে নিয়মই ঠিক করো।",
 ],
 "steps": ["প্রতি stage score করো", "কঠিন gate যাচাই করো", "দুর্বল অংশ repair করে re-score"],
 "gate": ["score >= 90 (repair-এর পর)?", "কঠিন gate সব ঠিক?", "ভাঙন লেখা আছে?"],
 "fail": "Gate না পার হলে ভিডিও queue-তে অপেক্ষা+কারণ লেখা; জোর করে publish নয়।",
},
}

def stage(stage_id):
    return {"id": stage_id, **STAGES[stage_id]}

def all_stages():
    return [stage(s) for s in STAGE_ORDER]

def summary():
    return [{"id": s, "title": STAGES[s]["title"], "goal": STAGES[s]["goal"],
             "rules": len(STAGES[s]["rules"]), "gate": STAGES[s]["gate"]} for s in STAGE_ORDER]

def prompt_block(stage_ids):
    """AI-কে দেওয়ার strict instruction লেখা — prompt-এ সরাসরি বসে।"""
    out = []
    for sid in stage_ids:
        st = STAGES[sid]
        out.append(f"[{st['title']}] লক্ষ্য: {st['goal']}")
        out += [f"- {r}" for r in st["rules"]]
        out.append("Gate (সব হ্যাঁ হতে হবে): " + " ".join(st["gate"]))
        out.append("ব্যর্থ হলে: " + st["fail"])
    return "\n".join(out)

def doc_markdown(stage_id):
    st = STAGES[stage_id]
    lines = [f"# {st['title']}", "", f"**লক্ষ্য:** {st['goal']}", "",
             "## Input", *[f"- {x}" for x in st["inputs"]], "",
             "## Output", *[f"- {x}" for x in st["outputs"]], "",
             "## কঠোর নিয়ম (একটা ভাঙলেই fail)"]
    lines += [f"{i+1}. {r}" for i, r in enumerate(st["rules"])]
    lines += ["", "## ধাপ", *[f"{i+1}. {x}" for i, x in enumerate(st["steps"])],
              "", "## Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে",
              *[f"- [ ] {g}" for g in st["gate"]], "", f"**ব্যর্থ হলে:** {st['fail']}", ""]
    return "\n".join(lines)

# ---------- Trending research scoring (প্রফেশনাল মাপকাঠি, সৎ প্রমাণ) ----------
_NICHE = {"ai": 5, "chatgpt": 5, "gemini": 5, "claude": 5, "ফ্রি": 4, "free": 4, "টুল": 4,
          "tool": 4, "ভিডিও": 3, "video": 3, "অ্যাপ": 3, "app": 3, "ফোন": 3, "phone": 3,
          "youtube": 3, "ইউটিউব": 3, "facebook": 2, "ফেসবুক": 2, "টেক": 3, "tech": 3,
          "google": 3, "গুগল": 3, "মোবাইল": 3, "ছবি": 2, "voice": 2, "ভয়েস": 2,
          "shorts": 3, "শর্ট": 3, "thumbnail": 3, "prompt": 3, "প্রম্পট": 3}
_OFF_NICHE = ("ক্রিকেট", "ফুটবল", "cricket", "football", "সিনেমা", "গান")
_HOW = ("কীভাবে", "কিভাবে", "উপায়", "how", "শিখুন", "বানানো", "বানাবো", "tutorial", "সহজ")

def keyword_plan(topic):
    t = str(topic).strip()
    low = t.lower()
    primary = t
    secondary = [w for w in ("AI", "Free", "ফ্রি AI টুল", "বাংলা টিউটোরিয়াল", "মোবাইলে")
                 if w.lower() not in low][:4]
    long_tail = [f"{t} সহজ বাংলায়", f"{t} মোবাইলে", f"{t} ফ্রিতে",
                 f"{t} beginner", f"{t} step by step"]
    return {"primary": primary, "secondary": secondary, "long_tail": long_tail,
            "note": "Tag জাদু নয় — title/thumbnail/retention-ই আসল; tag শুধু বানান-ভিন্নতা ধরতে।"}

def angles_for(topic):
    t = str(topic).strip()
    return [f"{t} — শূন্য থেকে শেষ পর্যন্ত (beginner A-to-Z)",
            f"{t} — ফ্রিতে, limitসহ সৎভাবে",
            f"{t} — মোবাইলেই, কম্পিউটার ছাড়া",
            f"{t} — সাধারণ ৩ ভুল ও সমাধান",
            f"{t} — ready prompt packসহ"]

def research_score(topic, source="manual", rank=0, evidence=None):
    """Weighted /100। প্রমাণ না থাকলে সেই অংশে কম নম্বর+'unknown' — বানানো সংখ্যা নয়।"""
    t = str(topic).lower()
    niche = min(25, sum(v for k, v in _NICHE.items() if k in t) * 2)
    trend = 20 if "trends" in str(source).lower() else 16 if "news" in str(source).lower() \
        else 8 if source == "manual" else 10
    trend = max(0, trend - min(10, int(rank or 0)))
    how = 15 if any(w in t for w in _HOW) else 8          # search চাহিদা (how-to)
    save = 15 if any(w in t for w in ("ফ্রি", "free", "prompt", "প্রম্পট", "টুল", "tool")) else 7
    beginner = 15 if any(w in t for w in ("সহজ", "মোবাইল", "ফোন", "beginner", "শূন্য")) else 10
    gap = 10  # competitor ফাঁক: যাচাই ছাড়া পুরো নম্বর নয়, অর্ধেক ধরা হয়
    if any(w in t for w in _OFF_NICHE):
        niche = max(0, niche - 15); trend = max(0, trend - 5)
    total = niche + trend + how + save + beginner + gap
    verdict = "এখনই বানাও" if total >= 70 else "queue-তে রাখো" if total >= 50 else "বাদ"
    return {"topic": topic, "source": source, "score": total, "verdict": verdict,
            "breakdown": {"niche_fit": niche, "trend_velocity": trend, "search_demand": how,
                          "save_share": save, "beginner_fit": beginner,
                          "competitor_gap_unverified": gap},
            "evidence": evidence or {"source": source, "competitor_views": "unknown",
                                     "comment_demand": "unknown",
                                     "note": "সংখ্যা যাচাই ছাড়া বানানো হয়নি; competitor check-এ সেরা ৩ ভিডিও দেখতে হবে।"},
            "competitor_checklist": ["সেরা ৩ ভিডিওর title/thumbnail/দৈর্ঘ্য/বয়স",
                                     "ছোট channel-এর outlier আছে কিনা",
                                     "ওদের চেয়ে সহজ angle কী", "comment-এ কী প্রশ্ন বারবার আসে"],
            "keyword_plan": keyword_plan(topic), "angles": angles_for(topic),
            "chosen_angle": angles_for(topic)[0]}

# ---------- Packaging ----------
def packaging_for(topic, scenes, seconds=30, vtype="tutorial"):
    t = str(topic).strip()
    short = seconds <= 60
    titles = [f"{t} — সহজ বাংলায় শূন্য থেকে শেষ",
              f"ফ্রিতে {t} | মোবাইলেই হবে",
              f"{t}: ৩টা ধাপেই শেষ (beginner)",
              f"কেউ বলে না: {t}-এর আসল উপায়",
              f"{t} — ready prompt packসহ"]
    titles = [re.sub(r"\s+", " ", x)[:70] for x in titles]
    thumb_words = [w for w in re.split(r"\s+", t) if w][:3]
    thumbnail = {"text": " ".join(thumb_words)[:28] or "ফ্রি AI",
                 "spec": "৩-৪ শব্দ, বড় হরফ, একটা বড় বস্তু/মুখ, পেছনে ভিড় নয়, মোবাইলে পড়া যায়; "
                         "title-এর কথা হুবহু আবার নয়।",
                 "size": "1280x720 (long) / 1080x1920 cover (Short)"}
    kp = keyword_plan(t)
    tags = []
    for x in [kp["primary"]] + kp["secondary"] + kp["long_tail"] + \
             ["AI বাংলা", "free AI tools", "বাংলা টিউটোরিয়াল", "AI video", "motion graphics"]:
        if x and x not in tags:
            tags.append(x)
    chapters = []
    if not short:
        for s in scenes[::max(1, len(scenes) // 8)][:8]:
            chapters.append({"at_seconds": int(s.get("start", 0)), "title": s.get("title", "")})
    desc = (f"{t} — সহজ বাংলায় শূন্য থেকে শেষ পর্যন্ত। ফ্রি উপায়, আসল limitসহ সৎভাবে বলা আছে।\n"
            f"Ready prompt pack পেতে comment-এ লিখুন: PROMPT\n"
            + ("\n".join(f"{c['at_seconds']//60}:{c['at_seconds']%60:02d} {c['title']}" for c in chapters) + "\n" if chapters else "")
            + "ভালো লাগলে subscribe/follow করুন, save করে রাখুন।")
    return {"titles": titles, "chosen_title": titles[0], "description": desc,
            "tags": tags[:20], "hashtags": (["#Shorts", "#AI", "#বাংলা"] if short
                                             else ["#AI", "#বাংলা", "#Tutorial"]),
            "thumbnail": thumbnail, "chapters": chapters,
            "pinned_comment": "Ready prompt pack চাইলে comment-এ লিখুন: PROMPT 👇 কোন ধাপে আটকালে সেটাও লিখুন।",
            "cta": {"youtube": "subscribe", "facebook": "follow"},
            "keyword_plan": kp}

# ---------- Quality gates (weighted, code দিয়ে) ----------
PASS_MARK = 90      # একটাই pass mark: ৯০+ pass
REPAIR_MARK = 85    # ৮৫-৮৯ auto-repair করে আবার score; নিচে queue নয়
STAGE_WEIGHTS = {"trending_research": 10, "viral_script": 25,
                 "audio_script_clone": 15, "voice": 15,
                 "scene_icon_sync": 20, "packaging": 15}

def _audio_script_points(scenes, audio_score):
    """Audio script-এর আলাদা প্রমাণ: audio_score দেওয়া থাকলে সেটা,
    না হলে scene-এর voice_direction (direction/chunk/emotion বৈচিত্র্য)
    থেকে হিসাব। কোনোটাই না থাকলে None (unknown) — voice score দিয়ে
    audio-র নম্বর বানানো হয় না (দ্বিগুণ গণনা বন্ধ)।"""
    if audio_score is not None:
        try:
            return round(15 * max(0, min(100, float(audio_score))) / 100)
        except (TypeError, ValueError):
            return None
    directed = [s for s in scenes if isinstance(s.get("voice_direction"), dict)]
    if not directed or len(directed) != len(scenes):
        return None
    frac = 0.0
    frac += 0.4 if all(s["voice_direction"].get("directed_text") for s in scenes) else 0
    frac += 0.3 if all(s["voice_direction"].get("chunks") and
                       all(len(c) <= 200 for c in s["voice_direction"]["chunks"])
                       for s in scenes) else 0
    emotions = {s["voice_direction"].get("emotion") for s in scenes}
    frac += 0.3 if len(emotions) >= min(3, len(scenes)) else 0.15
    return round(15 * frac)

def quality_report(scenes, research=None, packaging=None, voice_score=None,
                   audio_score=None):
    """Weighted /100, সৎ হিসাব:
    - pass_mark একটাই (90); 85-89 needs_repair, pass নয়।
    - research/packaging/voice/audio-র প্রমাণ না থাকলে সেই stage
      unknown (None) — default নম্বর বসে না, score কম থাকে, pass হয় না।
    - audio script আর voice আলাদা প্রমাণে গোনা হয়, এক score দুবার নয়।
      Caller-কে voice_score-এ আসল voice/audio মানের score দিতে হবে,
      direction score নয় (সেটা audio_score)।"""
    scenes = scenes or []
    checks = {
        "hook_first": bool(scenes) and scenes[0].get("type") == "hook",
        "cta_last": bool(scenes) and scenes[-1].get("type") == "cta",
        "warning_present": any(s.get("type") == "warning" for s in scenes),
        "title_words": bool(scenes) and all(len(str(s.get("title", "")).split()) <= 8 for s in scenes),
        "sub_words": bool(scenes) and all(len(str(s.get("sub", "")).split()) <= 12 for s in scenes),
        "icon_variety": all(scenes[i].get("icon") != scenes[i-1].get("icon")
                            for i in range(1, len(scenes))),
        "scene_count": 5 <= len(scenes) <= 220,
        "voice_lines": bool(scenes) and all(str(s.get("voice_line", "")).strip() for s in scenes),
        "subtitle_sync": bool(scenes) and all(s.get("subtitle", s.get("voice_line")) == s.get("voice_line")
                             for s in scenes),
        "visual_cues": bool(scenes) and all(s.get("visual_cues") for s in scenes),
        "rehook": any("ট্রিক" in str(s.get("kicker", "")) or "পরের" in str(s.get("kicker", ""))
                      for s in scenes) or len(scenes) > 10,
    }
    hard = ["hook_first", "cta_last", "warning_present", "subtitle_sync", "voice_lines"]
    hard_ok = all(checks[k] for k in hard)
    script_pts = round(25 * sum(checks[k] for k in
                       ("hook_first", "cta_last", "warning_present", "title_words",
                        "sub_words", "rehook", "scene_count")) / 7)
    sync_pts = round(20 * sum(checks[k] for k in
                     ("icon_variety", "subtitle_sync", "visual_cues", "voice_lines")) / 4)
    research_pts = None
    if isinstance(research, dict) and research.get("score") is not None:
        try:
            research_pts = round(10 * max(0, min(100, float(research["score"]))) / 100)
        except (TypeError, ValueError):
            research_pts = None
    pack_pts = None
    if isinstance(packaging, dict) and packaging:
        got = sum(bool(x) for x in (
            packaging.get("titles"), packaging.get("tags"),
            (packaging.get("thumbnail") or {}).get("text")
            if isinstance(packaging.get("thumbnail"), dict) else None,
            packaging.get("description"), packaging.get("pinned_comment")))
        pack_pts = round(15 * got / 5)
    voice_pts = None
    if voice_score is not None:
        try:
            voice_pts = round(15 * max(0, min(100, float(voice_score))) / 100)
        except (TypeError, ValueError):
            voice_pts = None
    audio_pts = _audio_script_points(scenes, audio_score)
    stage_scores = {"trending_research": research_pts, "viral_script": script_pts,
                    "audio_script_clone": audio_pts, "voice": voice_pts,
                    "scene_icon_sync": sync_pts, "packaging": pack_pts}
    unknown = [k for k, v in stage_scores.items() if v is None]
    score = sum(v for v in stage_scores.values() if v is not None)
    score_max_known = sum(STAGE_WEIGHTS[k] for k, v in stage_scores.items()
                          if v is not None)
    passed = bool(hard_ok and not unknown and score >= PASS_MARK)
    return {"score": score, "passed": passed,
            "target": 100, "pass_mark": PASS_MARK, "repair_mark": REPAIR_MARK,
            "needs_repair": bool(hard_ok and REPAIR_MARK <= score < PASS_MARK),
            "hard_gates_ok": hard_ok, "checks": checks,
            "stage_scores": stage_scores, "stage_weights": dict(STAGE_WEIGHTS),
            "unknown_stages": unknown, "score_max_known": score_max_known,
            "failed": [k for k, v in checks.items() if not v],
            "note": ("৯০+ pass; ৮৫-৮৯ auto-repair করে আবার score, pass নয়; "
                     "৮৫-এর নিচে queue নয়। প্রমাণ না থাকা stage unknown — "
                     "default নম্বর বসে না, unknown থাকলে pass হয় না।"
                     + (f" Unknown: {', '.join(unknown)}।" if unknown else ""))}
