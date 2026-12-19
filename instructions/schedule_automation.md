# Schedule Automation — ঘুমালেও চলবে, ভুল হবে না

**লক্ষ্য:** একবার time সেট, প্রতিদিন auto বিষয়→script→voice→video→queue; একবার batch OK, serial publish।

## Input
- trigger time গুলো (যত খুশি)
- প্রতি time-এ কয়টা ভিডিও
- publish time গুলো

## Output
- সময়মতো তৈরি project
- publish queue (serial)
- সৎ status প্রতিটা ধাপে

## কঠোর নিয়ম (একটা ভাঙলেই fail)
1. Trigger যত খুশি যোগ/বদল/মুছা যাবে; প্রতিটা time-এ আলাদা auto বিষয়, repeat নয়।
2. বিষয় খালি থাকলে trending research stage নিজে বাছবে — তাহসানকে idea দিতে হবে না।
3. Script AI limit শেষ হলে rotation-এ পরের AI; সব ব্যর্থ হলে template draft+retry queue। কিন্তু voice quota শেষ হলে নির্দিষ্ট voice বদলানো যাবে না — video queue-তে অপেক্ষা করবে, robotic voice দিয়ে শেষ করা যাবে না।
4. তৈরি ভিডিও queue-তে যাবে; তাহসানের Final OK ছাড়া publish নয়।
5. একবার batch approve = সব ভিডিও serial slot-এ; ঘুমিয়ে থাকলেও সময়মতো একটা করে এগোবে।
6. YouTube/Facebook যুক্ত না থাকলে item ready হয়ে অপেক্ষা করবে — ভুয়া publish কখনো নয়; যুক্ত হলেই একই queue থেকে যাবে, আবার approve লাগবে না।
7. একই time-এ দুটো publish নয়; serial মানে একটা করে।
8. ব্যর্থ হলে সঙ্গে সঙ্গে সৎভাবে জানাও; চুপ করে থাকা যাবে না।
9. Free server ঘুমালে/restart-এ data মুছতে পারে — গুরুত্বপূর্ণ output download/backup-এর কথা মনে করিয়ে দাও।

## ধাপ
1. Time অনুযায়ী trigger চালাও
2. Research→script→audio script→voice→scene→packaging
3. Quality gate পার হলে queue
4. Batch OK থাকলে serial publish slot

## Gate — সব প্রশ্নের উত্তর হ্যাঁ হতে হবে
- [ ] trigger সময় ঠিক (Asia/Dhaka)?
- [ ] বিষয় repeat নয়?
- [ ] Final OK ছাড়া publish আটকানো?
- [ ] ব্যর্থতায় সৎ status?

**ব্যর্থ হলে:** কোনো ধাপ ব্যর্থ হলে draft+retry queue+সৎ note; publish gate কখনো bypass নয়।
