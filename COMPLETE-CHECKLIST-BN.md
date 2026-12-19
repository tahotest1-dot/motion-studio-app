# Motion Studio — Complete Checklist (v17, 2026-12-19)

তাহসানের order: কোনো বাকি না রেখে direct শুরু থেকে শেষ পর্যন্ত complete application।
এই তালিকায় প্রতিটা feature, অবস্থা, প্রমাণ, বাকি থাকলে কেন — সব আছে।
প্রমাণের ধরন: **test** = local test-এ যাচাই, **live** = live app-এ যাচাই, **বাকি-live** = code তৈরি, live deploy-এর পর প্রমাণ হবে।

## মূল পথ: topic → script → voice → video

| Feature | অবস্থা | প্রমাণ |
|---|---|---|
| Topic থেকে এক tap-এ video project, copy-paste নয় | তৈরি | test (test_app) + live (আগের version) |
| AI rotation Gemini → Groq → OpenRouter, একটা ব্যর্থ হলে পরেরটা | তৈরি, bug fixসহ (key ছাড়ানো, উত্তর parse, error কারণ) | test (v17_truth_check, v17_server); live আসল call বাকি-live |
| দ্বিতীয় AI critique/debate, গৃহীত না হলে সৎ record | তৈরি | test (v17_server) |
| Script সত্য যাচাই: claim বের করা, source link খুলে মেলানো, দ্বিতীয় AI যাচাই, সর্বোচ্চ 2 rewrite, তারপর unverified claim বাদ | তৈরি | test 55/55 (v17_truth_check) + integration test; live আসল link যাচাই বাকি-live |
| মিথ্যা দাবি (১০০% ফ্রি, watermark নাই, unlimited) code দিয়ে আটকানো | তৈরি | test (v14, v17_server) |
| Topic quality gate: evidence link ছাড়া accept নয়, niche-বাইরে bridge ছাড়া reject | তৈরি | test (v17_truth_check, v17_server) |
| Trending topic নিজে আনা (Google Trends/News RSS), linkসহ | তৈরি | test + live (আগের version); link রাখা নতুন, বাকি-live |
| Whole-script Gemini voice এক request-এ, quota শেষে থামা, robotic fallback নয় | তৈরি | test (v16) + live gate থামা যাচাই (2026-12-19); পুরো video-তে voice_requests=1 বাকি-live |
| Voice direction প্রতি script type অনুযায়ী, editor profile pitch/rate প্রয়োগ | তৈরি | test (v9, v17_foundation) |
| 10 template, 45 icon, icon mismatch gate (ভুল icon render হয় না) | তৈরি | test 59/59 (v17_design_gate) |
| 72 style-এর প্রতিটার আলাদা look (72 signature গুনে প্রমাণ), custom style render-এ পৌঁছায় | তৈরি | test (v17_design_gate); font নাম render-এ বসে না — record-এ সৎভাবে font_applied=False |
| Font floor + লেখা বড় হলে scene split, Bangla যুক্তাক্ষর | তৈরি | test (v15, v16_fontfloor) |
| Karaoke subtitle আসল voice দৈর্ঘ্য অনুযায়ী | তৈরি (শব্দ-ওজন ভিত্তিক, forced alignment নয় — সৎ সীমা) | test (v15) |
| Logo text/image MP4-তে, color picker render-এ | তৈরি | test (v17_integration, pixel প্রমাণ) |
| Long video 4–20 min: chapter ধরে আলাদা script, group voice, chunk render+join | তৈরি | test (v17_server, আসল ffmpeg chunk); live long render বাকি-live, AI chapter call সর্বোচ্চ 8 (quota রক্ষা) |
| Render quality gate: black frame, contrast, loudness, fps, resolution, duration | তৈরি, কখনো crash নয় | test (v15, v17_foundation) |
| Thumbnail image তৈরি + download, packaging (title বিকল্প বাছা, description, tags), prompt pack আসল | তৈরি | test (v17_integration, v17_server) |

## Queue, schedule, storage

| Feature | অবস্থা | প্রমাণ |
|---|---|---|
| Render queue একটা করে serial, retry 3 বার, DLQ + alert কারণসহ | তৈরি | test (v16_queue, v17_queue_drive) |
| Idempotency: retry-তে duplicate generation/post নয়, partial file clean, atomic output | তৈরি | test 52/52 (v17_queue_drive) |
| Trigger/schedule: trigger → project → render queue পূর্ণ পথ | তৈরি | test (v17_server) |
| Missed job catch-up: ঘুম থেকে উঠলে বাদ পড়া slot serial-এ, duplicate নয়, /api/wake endpoint | তৈরি (app-side); বাইরের pinger বসানো বাকি | test (v17_queue_drive, v17_server) |
| Permanent database: Supabase Postgres primary, SQLite fallback + সৎ warning | code তৈরি, diagnosticসহ | test (v16_postgres fake wire, v17_foundation); **live প্রমাণ বাকি — এখনো sqlite fallback, আসল SQLSTATE deploy-এর পর দেখা যাবে** |
| Storage data-loss বন্ধ: load fail-এ overwrite নয়, conflict check | তৈরি | test (v17_foundation) |
| Finished video Drive sync: credential থাকলে resumable upload, না থাকলে waiting_credential সৎ state | app-side তৈরি | test fake transport (v17_queue_drive); আসল Drive credential বসানো বাকি |

## App / UI / assistant

| Feature | অবস্থা | প্রমাণ |
|---|---|---|
| পরিষ্কার Assistant home, tabs, voice/text command | তৈরি | test (assistant, v8) + live (আগের version) |
| UI polling, DLQ retry বোতাম, alert banner, সৎ error toast | তৈরি | static যাচাই + smoke; browser test বাকি-live |
| PWA: /sw.js scope /, manifest, update banner | তৈরি | smoke 200 + header যাচাই |
| Editor: script edit থাকে, stale render বাতিল, validation, packaging বাছা save | তৈরি | test (v17_server, v17_integration) |
| Instruction system 8 stage, 81 rule, editor, সব stage prompt-এ যায় | তৈরি | test (v10, v17_foundation) |
| Status সৎ: storage warning, drive waiting, unauthenticated সতর্কতা, আসল resolution | তৈরি | test + smoke |

## ইচ্ছাকৃত বাদ (তাহসানের সিদ্ধান্ত, honest status-এ আছে)

| বিষয় | অবস্থা |
|---|---|
| GitHub Actions | বাদ — code-এ নেই, দাবিও নেই |
| Social auto-publish (YouTube/Facebook upload) | বাদ এখন — approve gate আছে, token থাকলেও waiting_publisher, fake done নয় |
| Login/licence | deferred — status-এ unauthenticated সতর্কতা আছে |
| Clone voice engine install | বাদ এখন — তাহসানের verdict pending; sample পথ সৎ (split/validation/manifest যাচাই) |

## Test সারসংক্ষেপ

19টা test file, **586 PASS, 0 FAIL** (2026-12-19, repo-তে পূর্ণ run)। Coordinator v17 zip আলাদা জায়গায় extract করে import + সব test আবার চালিয়েছে: সব pass, শুধু test_v15-এর proof-video check-টা extract-এ fail (proof/ folder zip-এ থাকে না, repo-তে আছে — 23/23)।
নতুন v17 test: truth_check 55, design_gate 59, queue_drive 52, foundation 39, server 60, integration 31।

## Live-এ প্রমাণ বাকি (deploy-এর পর)

1. Database: /api/status-এ storage.backend = postgres, warning নেই।
2. Whole-script Gemini voice দিয়ে live app-এ পুরো video render + download, voice_requests=1, quality pass।
3. আসল provider call-এ rotation (Gemini text, OpenRouter) ও truth gate-এর আসল link যাচাই।
4. Long video live render, Drive আসল upload (credential বসালে), বাইরের wake pinger।
5. Phone-এ mic/APK — আগের মতোই তাহসানের হাতে যাচাই বাকি।

## তাহসানের সিদ্ধান্তের জায়গা (শুধু এগুলো)

1. Clone voice-এর verdict (Seed-VC v4 শুনে) — পছন্দ হলে engine বসবে।
2. Video design-এর verdict — live video দেখে।
3. Publish-এর Final OK — প্রতিটা video-তে।
