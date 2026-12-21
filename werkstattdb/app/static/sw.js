const CACHE = "werkstattdb-shell-v19";
const SHELL = ["./", "./index.html", "./styles.css", "./qr-print.js?v=123", "./app.js?v=123", "./management.js?v=048", "./workshop.js?v=070", "./inventory-plus.js?v=123", "./smart.js?v=120", "./sync.js?v=122", "./price-import.js?v=122", "./visual-review.js?v=045", "./batch-import.js?v=122", "./manifest.webmanifest", "./icon.svg", "./html5-qrcode.min.js"];
self.addEventListener("install", event => event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener("activate", event => event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key.startsWith('werkstattdb-shell-') && key !== CACHE).map(key => caches.delete(key)))).then(() => self.clients.claim())));
self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.pathname.includes("/api/")) return;
  if (url.origin !== self.location.origin) return;
  const allowed=new Set(SHELL.map(p=>new URL(p,self.registration.scope).href));
  if (!allowed.has(url.href)) return;
  event.respondWith(caches.match(event.request).then(cached => cached || fetch(event.request).then(response => {
    if (response.ok) { const copy = response.clone(); caches.open(CACHE).then(cache => cache.put(event.request, copy)); }
    return response;
  })));
});
