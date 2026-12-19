# Quality Gates — ১০০-তে ১০০, না হলে ঠিক করে তবেই

**লক্ষ্য:** কোনো stage দুর্বল থাকলে ভিডিও এগোবে না; auto-repair, তবু না হলে সৎভাবে আটকাবে।

## Input
- সব stage-এর output

## Output
- score /100 + stage ভাঙন
- কোন check ব্যর্থ তার তালিকা

## কঠোর নিয়ম (একটা ভাঙলেই fail)
1. Score code দিয়ে হিসাব হবে, AI-এর নিজের দাবি দিয়ে নয়।
2. ওজন: research ১০, script ২৫, audio script ১৫, voice ১৫, scene sync ২০, packaging ১৫ = ১০০।
3. ৯০+ হলে pass; ৮৫-৮৯ হলে auto-repair করে আবার score; ৮৫-এর নিচে queue-তে যাবে না, আগে ঠিক করো।
4. কঠিন gate (একটা ভাঙলেই আটকাবে): hook প্রথমে, CTA শেষে, warning আছে, subtitle=voice, Final OK ছাড়া publish নয়, বানানো দাবি নয়।
5. Repair মানে দুর্বল অংশ ঠিক করা, পুরো ফেলে দেওয়া নয়; repair-এর পর আবার পুরো gate।
6. Score-এর ভাঙন project-এ লেখা থাকবে — কোন stage কত পেল, কেন কাটল। যে stage-এর প্রমাণ নেই (research/packaging/voice score দেওয়া হয়নি) সেটা unknown — default নম্বর বসিয়ে score বাড়ানো যাবে না, unknown থাকলে pass নয়। Audio script আর voice আলাদা প্রমাণে গুনতে হবে, এক score দুবার নয়।
7. Template fallback draft হলেও gate চলবে; fallback বলে ছাড় নেই, তবে সৎভাবে 'fallback' লেখা থাকবে।
8. সপ্তাহে একবার ব্যর্থ check গুলো দেখে instruction বদলাও — একই ভুল বারবার হলে নিয়মই ঠিক করো।

## ধাপ
1. প্রতি stage score করো
2. কঠিন gate যাচাই করো
3. দুর্বল অংশ repair করে re-score

## Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে
- [ ] score >= 90 (repair-এর পর)?
- [ ] কঠিন gate সব ঠিক?
- [ ] ভাঙন লেখা আছে?

**ব্যর্থ হলে:** Gate না পার হলে ভিডিও queue-তে অপেক্ষা+কারণ লেখা; জোর করে publish নয়।
