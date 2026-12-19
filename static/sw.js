"use strict";
/* Motion Studio service worker.
   Server-এর কাছে চাওয়া: এই file-টা মূল "/" scope-এ serve করা —
   হয় GET /sw.js, নয়তো /static/sw.js-এ "Service-Worker-Allowed: /" header।
   না হলে browser শুধু /static/ scope দেবে, app page control হবে না। */
const VERSION = "motion-studio-v2";
const SHELL = ["/", "/static/app.js", "/static/style.css", "/static/manifest.json",
               "/static/icon-192.png", "/static/icon-512.png"];
self.addEventListener("install", e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).catch(() => {}));
  /* নতুন version সঙ্গে সঙ্গে নয় — page-কে জানিয়ে user refresh করলে চালু হবে
     (SKIP_WAITING message এলে তখনই)। প্রথম install-এ এমনিতেই active হয়। */
});
self.addEventListener("message", e => {
  if (e.data && e.data.type === "SKIP_WAITING") self.skipWaiting();
});
self.addEventListener("activate", e => {
  e.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(k => k !== VERSION).map(k => caches.delete(k)));
    await self.clients.claim();
  })());
});
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return; // API কখনো cache নয় — সৎ অবস্থা
  const isShell = url.pathname === "/" || url.pathname === "/index.html" ||
    url.pathname.endsWith(".js") || url.pathname.endsWith(".css") ||
    url.pathname.endsWith(".json");
  if (isShell) {
    /* network-first: নতুন deploy সঙ্গে সঙ্গে আসবে, offline হলে cache */
    e.respondWith((async () => {
      try {
        const fresh = await fetch(e.request);
        if (fresh.ok) {
          const c = await caches.open(VERSION);
          c.put(e.request, fresh.clone());
        }
        return fresh;
      } catch (err) {
        const hit = await caches.match(e.request) || await caches.match("/");
        if (hit) return hit;
        throw err;
      }
    })());
    return;
  }
  /* icon/ছবি: cache-first, পেছনে update */
  e.respondWith((async () => {
    const hit = await caches.match(e.request);
    const net = fetch(e.request).then(async r => {
      if (r.ok) { const c = await caches.open(VERSION); c.put(e.request, r.clone()); }
      return r;
    }).catch(() => hit);
    return hit || net;
  })());
});
