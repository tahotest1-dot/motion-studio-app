# Voice — স্পষ্ট, জোরে, সঠিক উচ্চারণ

**লক্ষ্য:** শুনলেই বোঝা যায়, জোরে স্পষ্ট, emotionসহ — নির্দিষ্ট voice-ই চলবে; quota শেষ হলে থামবে/queue-তে অপেক্ষা, robotic voice দিয়ে finished video নয়।

## Input
- director script+generation sheet
- clone sample/reference (থাকলে)
- clone engine hook (যুক্ত থাকলে)

## Output
- voice audio (scene syncসহ)
- কোন scene-এ কোন route চলল তার রেকর্ড

## কঠোর নিয়ম (একটা ভাঙলেই fail)
1. নির্দিষ্ট voice gate (v15): clone engine যুক্ত থাকলে clone, না হলে নির্দিষ্ট Gemini TTS (directionসহ, পুরো script এক request-এ যতটা পারো)। Quota/route ব্যর্থ হলে থামো ও queue-তে অপেক্ষা করো — নীরবে Google robotic voice বা guide tone দিয়ে finished video বানানো নিষেধ। Google free শুধু তাহসান নিজে Settings-এ বাছলে, guide tone শুধু test-এর জন্য।
2. Clone সততা: sample থাকলেই clone চালু নয় — engine যুক্ত+test না হলে status-এ পরিষ্কার 'এখন Gemini voice, তোমার গলা নয়'।
3. Clone চললে hook+CTA আগে (সবচেয়ে গুরুত্বপূর্ণ), full profile থাকলে সব scene।
4. একটা বড় ২-৩ মিনিটের sample: বিরতি/দৈর্ঘ্য দেখে emotion/style segment auto-split — অংশ কম পেলে কম slot-ই সৎভাবে দেখাবে, জোর করে ৮ ভাগ নয়; noise gate, loudness সমান।
5. Sample-এর পেছনের শব্দ output-এ আসা যাবে না; নীরবতা ছাঁটা+fade বাধ্যতামূলক।
6. আওয়াজ জোরে ও সমান (loud-normalize), clip নয়, ভেজা/দুর্বল নয়।
7. Music voice-এর নিচে (ducking); voice ঢাকা পড়লে music কমাও।
8. খারাপ chunk শুধু সেটুকু আবার বানাও, পুরো voice নয়।
9. Word-by-word timing দাবি করা যাবে না যতক্ষণ প্রমাণ নেই; scene/chunk timing-ই সৎ হিসাব, lip-sync approximate।

## ধাপ
1. Generation sheet ধরে পুরো script এক request-এ voice বানাও (লম্বা হলে সবচেয়ে কম group)
2. Quota/route ব্যর্থ হলে থামো, queue-তে অপেক্ষা ও সৎ status দাও
3. Loudness সমান করো
4. Music duck করে mix করো
5. শুনে যাচাই: অস্পষ্ট chunk আবার বানাও

## Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে
- [ ] সব scene-এর voice আছে?
- [ ] আওয়াজ জোরে+সমান?
- [ ] route রেকর্ড সৎ?
- [ ] clone দাবি প্রমাণসহ?

**ব্যর্থ হলে:** Voice না হলে video থামবে/queue-তে অপেক্ষা করবে সৎ কারণসহ — robotic/guide voice দিয়ে finished video নয়, ভুয়া 'clone হয়েছে' বলা যাবে না।
