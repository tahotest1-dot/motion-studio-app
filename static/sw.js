const CACHE="motion-studio-v1";
self.addEventListener("install",e=>{e.waitUntil(caches.open(CACHE).then(c=>c.addAll(["/","/static/app.js","/static/style.css","/manifest.json"])));self.skipWaiting();});
self.addEventListener("fetch",e=>{if(e.request.url.includes("/api/"))return;
  e.respondWith(fetch(e.request).catch(()=>caches.match(e.request)));});
