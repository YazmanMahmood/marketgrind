/*
 * MarketGrind service worker.
 *
 * Deliberately small. It keeps one page, /offline.html, so an installed app
 * opened without a connection says so instead of showing the browser's
 * error. It never caches what a reader sees -- the feed, prices, estimates
 * -- because a stale figure presented as current is worse than none.
 *
 * It also shows Web Push notifications (app/alerts/webpush.py) and opens
 * the item when one is clicked, only ever on this site.
 */

const OFFLINE = "/offline.html";
const CACHE = "marketgrind-offline-v1";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add(OFFLINE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") return;
  event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE)));
});

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = {};
  }
  const title = typeof data.title === "string" ? data.title : "MarketGrind";
  event.waitUntil(
    self.registration.showNotification(title, {
      body: typeof data.body === "string" ? data.body : "",
      icon: "/icons/icon-192.png",
      badge: "/icons/icon-192.png",
      data: { url: typeof data.url === "string" ? data.url : "/overview" },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  // Only a path on this site: a payload cannot send the reader elsewhere.
  const raw = (event.notification.data && event.notification.data.url) || "/overview";
  const path = raw.startsWith("/") && !raw.startsWith("//") ? raw : "/overview";
  event.waitUntil(self.clients.openWindow(path));
});
