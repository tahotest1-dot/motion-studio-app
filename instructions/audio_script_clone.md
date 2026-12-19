# Audio Script — clone voiceover-এর জন্য নিখুঁত লেখা

**লক্ষ্য:** Script এমনভাবে সাজানো যাতে clone গলা পেশাদার voiceover/podcast/documentary শিল্পীর মতো শোনায়।

## Input
- clean script
- voice style (auto/voiceover/podcast/documentary/storyteller/news/tutorial/cartoon)
- emotion reference segment (sample থাকলে)

## Output
- director script (প্রতি scene directionসহ)
- generation sheet (chunk+route)
- উচ্চারণ-ঠিক করা লেখা

## কঠোর নিয়ম (একটা ভাঙলেই fail)
1. Clean script আর audio script আলাদা: subtitle-এ মূল লেখা, voice-এ উচ্চারণ-বান্ধব লেখা।
2. প্রতি scene-এ direction বাধ্যতামূলক: emotion, delivery style, গতি, pitch, energy, বিরতি, শ্বাস, intonation, জোরের শব্দ।
3. উচ্চারণ: ইংরেজি/টুলের নাম বাংলা respelling (Claude→ক্লড, AI→এআই), সংখ্যা কথায় (৫→পাঁচ, ১০০%→একশো শতাংশ)।
4. তাহসান voiceover শিল্পী নয় — sample থেকে শুধু গলার রং; উচ্চারণ/emotion direction শেখায়, তার ভুল কপি করা যাবে না।
5. Emotion বৈচিত্র্য: hook=উৎসাহী, step=বন্ধুসুলভ, বিস্ময়=অবাক, warning=সিরিয়াস, CTA=হাসিখুশি; একঘেয়ে হলে auto-repair।
6. Chunk: ১-২ বাক্য করে ভাগ; লম্বা একটানা লেখা clone-এ পাঠানো যাবে না (মান পড়ে যায়)।
7. কোন route চলল (clone/Gemini, বা তাহসান বাছলে Google) generation sheet-এ সৎভাবে লেখা থাকবে; quota ব্যর্থ হলে কোন route-এ আটকাল তাও লেখা থাকবে।
8. বিরতি চিহ্ন: কমা=ছোট বিরতি, দাঁড়ি=বড় বিরতি; জোরের শব্দ আলাদা চিহ্নিত।
9. শ্বাসের জায়গা রাখো: ১২ শব্দের বেশি একটানা বাক্য নয়।

## ধাপ
1. Script scene অনুযায়ী ভাগ করো
2. প্রতি scene-এ emotion+style বসাও
3. উচ্চারণ respelling+সংখ্যা কথায় করো
4. Chunk ভাগ করে generation sheet বানাও

## Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে
- [ ] প্রতি scene-এ direction আছে?
- [ ] উচ্চারণ ঠিক করা?
- [ ] emotion একঘেয়ে নয়?
- [ ] chunk ১-২ বাক্য?

**ব্যর্থ হলে:** Direction ছাড়া scene voice stage-এ যাবে না; আগে direction বসাও।
