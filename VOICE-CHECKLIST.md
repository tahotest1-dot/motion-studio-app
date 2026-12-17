# Voice Checklist — Motion Studio v9

## ✅ করা হয়েছে (code + test)
- [x] একটা বড় ২-৩ মিনিটের sample upload (Settings, বড় বোতাম) — আলাদা ৫টা record লাগবে না
- [x] পড়ার script app-এর ভিতরে: ৮ অংশ (hook, বন্ধুসুলভ, অবাক/প্রশ্ন, সিরিয়াস,
      হাসিখুশি CTA, ডকুমেন্টারি, পডকাস্ট, গল্প/সংবাদ), প্রতিটার instructionসহ
- [x] অংশের মাঝের বিরতি দেখে auto-split → ৮টা emotion/style reference segment
- [x] প্রতি segment: ধারের নীরবতা ছাঁটা, noise gate, loudness সমান (-18dB RMS), fade
- [x] Sample বিশ্লেষণ: দৈর্ঘ্য, আওয়াজ, clipping, পেছনের শব্দ, নীরবতা + সহজ বাংলায় warning
- [x] একটা emotion আলাদা করে বদলানো, পুরো sample মোছা
- [x] WAV সরাসরি; MP3/M4A ffmpeg থাকলে convert, না থাকলে সৎ pending (ভুয়া split নয়)
- [x] প্রতি scene-এ voice direction: emotion, delivery style, গতি, pitch, energy,
      বিরতি (আগে/পরে), শ্বাস, intonation, জোরের শব্দ
- [x] Delivery style: Pro Voiceover, Podcast, Documentary, Storyteller, News Presenter,
      Tutorial, Cartoon, Auto (ভিডিওর ধরন অনুযায়ী)
- [x] উচ্চারণ direction: ইংরেজি/টুলের নাম বাংলা respelling (Claude→ক্লড, AI→এআই…),
      সংখ্যা কথায় (৫→পাঁচ, ১০০%→একশো শতাংশ, দশমিকসহ); subtitle-এ মূল লেখাই থাকে
- [x] Clean script + Director script + Generation sheet প্রতিটা project-এ
- [x] Generation chunk: ১-২ বাক্য করে ভাগ, chunk-প্রতি route লেখা থাকে
- [x] Emotion একঘেয়ে হলে auto-repair (hook/warning/CTA নিজের emotion পায়)
- [x] Clone hook: `CLONE_TTS_URL` (+ঐচ্ছিক `CLONE_TTS_TOKEN`) — reference audio,
      emotion, style, model setting (exaggeration/temperature/cfg) পাঠায়
- [x] Clone চললে hook+CTA আগে; clone voice profile বা `CLONE_FULL=1` হলে সব scene
- [x] Fallback ক্রম: clone → Gemini TTS (directionসহ) → Google free TTS → guide tone;
      কোন scene-এ কোন route চলল generation sheet-এ সৎভাবে লেখা
- [x] Assistant: “clone অবস্থা বলো”, “sample কিভাবে দেবো”, “documentary/podcast
      voice style করো”, “voice direction দেখাও”
- [x] Editor-এ voice style বাছাই + প্রতি scene-এর direction preview
- [x] Clean home অপরিবর্তিত — সব voice জিনিস Settings/Editor-এ

## ⏳ বাকি (সৎ তালিকা — এগুলো ছাড়া clone চালু বলা যাবে না)
- [ ] তাহসানের আসল ২-৩ মিনিটের sample এখনো দেওয়া হয়নি
- [ ] Clone engine (আসল model) এখনো যুক্ত নয় — hook তৈরি, engine যুক্ত ও live test বাকি।
      ততদিন voice হবে directed Gemini/Google, তাহসানের গলা নয়
- [ ] ফোনে sample upload + শুনে মান যাচাই বাকি
- [ ] Free server restart/redeploy-এ sample মুছতে পারে (আসল record ফোনে রাখতে হবে);
      স্থায়ী storage (Drive) বাকি
- [ ] লম্বা ভিডিওর (৪-২০ মিনিট) voice chunk-queue ধরে বানানো বাকি — এখন ৩ মিনিটের
      বেশি হলে guide fallback + সৎ note
- [ ] Word-by-word timing দাবি করা হয় না (scene/chunk timing আছে); lip-sync approximate
- [ ] Clone মান (কতটা তাহসানের মতো শোনায়) engine যুক্ত হওয়ার পর শুনে যাচাই করতে হবে;
      খারাপ অংশ শুধু সেটুকু আবার বানানোর ব্যবস্থা generation sheet দিয়ে হবে
