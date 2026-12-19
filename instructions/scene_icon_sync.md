# Scene/Icon Sync — মুখে যা, স্ক্রিনে তাই

**লক্ষ্য:** Voiceover-এ বলা প্রতিটা বিষয় auto-detect করে সেই অনুযায়ী icon/image/movement, ঠিক সময়ে।

## Input
- scene list+voice_line
- voice timing (scene/chunk)
- style (AI বাছে)

## Output
- sync করা scene: start/end, subtitle, icon, image keyword, layout, movement, visual cue

## কঠোর নিয়ম (একটা ভাঙলেই fail)
1. প্রতি scene-এর icon voice_line-এর বিষয় থেকে auto-detect হবে, এলোমেলো নয়।
2. এক scene-এ একাধিক বিষয় বললে visual cue ভাগ হবে: যে বিষয় যখন বলা, তার icon তখনই (scene-এর ভিতরে সময় ভাগ)।
3. Subtitle = voice_line হুবহু; মুখে যা স্ক্রিনে তাই — অমিল হলে scene বাতিল।
4. পরপর একই icon/layout/movement নয়; বৈচিত্র্য বাধ্যতামূলক।
5. Title সর্বোচ্চ ৮ শব্দ, sub ১২; বড় লেখা, মোবাইলে পড়া যায়।
6. Image নিজের generated/free-license; placeholder দিয়ে publish নয়; chart-এর সংখ্যা যাচাই ছাড়া নয়।
7. Movement অর্থবহ: zoom=জোর, pan=তালিকা, pop=নতুন বিষয়; এলোমেলো নাড়াচাড়া নয়।
8. Scene সময় voice-এর সাথে মিলবে: start/end-এ ফাঁক নয়, মোট সময় target-এর মধ্যে।
9. Style AI নিজে বাছে (৭২টা থেকে), তাহসানকে বাছতে হবে না।
10. Design v14: ১০টা template (dark-neon/clean-light/gradient-bold/news-red/documentary-warm/cartoon-bright/minimal-white/purple-tech/teal-fresh/sunset-promo) থেকে scene type অনুযায়ী app নিজে বাছে (warning=news-red, cta=sunset/cartoon, documentary=warm, news=red, tutorial=purple/clean); পরপর একই template নয়।
11. Icon v14: ৪৫টা vector icon-এর library থেকে voice_line-এর keyword অনুযায়ী auto-detect (টাকা=money, ভয়েস=mic, সতর্ক=warning, ডাউনলোড=download...); পরপর একই icon/layout নয়, layout-এ chart/phone/text বৈচিত্র্য।

## ধাপ
1. Voice_line থেকে বিষয় detect করো
2. Icon/image/layout/movement বসাও
3. Visual cue সময় ভাগ করো
4. Subtitle মিলিয়ে দেখো

## Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে
- [ ] প্রতি scene-এ icon বিষয়-মিল?
- [ ] subtitle=voice_line?
- [ ] পরপর একই visual নয়?
- [ ] start/end ফাঁকহীন?
- [ ] পরপর একই template নয়?
- [ ] warning-এ সৎ limit আছে?

**ব্যর্থ হলে:** Sync ভাঙলে auto-repair (icon/layout বদল); তবু না মিললে scene আবার সাজাও।
