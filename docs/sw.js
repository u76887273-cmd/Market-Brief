const CACHE_NAME = "market-brief-v1";
self.addEventListener("install", (e) => {
  self.skipWaiting();
});
self.addEventListener("fetch", (e) => {
  if (e.request.url.includes("brief.json")) {
    e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
    return;
  }
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
