/**
 * StayValid service worker (ROADMAP Phase D step 3 — PWA).
 *
 * Hand-written on purpose: the caching rules are a privacy feature,
 * not just a performance one, and they must be readable at a glance.
 *
 * Rules:
 *  - The app shell (HTML, built JS/CSS, icons, manifest) is cached so
 *    the app installs and opens offline.
 *  - API requests are NEVER cached here. Student dates come from the
 *    app-level offline snapshot (src/lib/pwa.ts), which the student
 *    can erase by logging out — Cache Storage would outlive logout
 *    and is shared with nothing the UI controls.
 *  - Navigations are network-first and fall back to the cached shell
 *    offline; static assets are cache-first and filled at runtime.
 *  - Push is groundwork only: no push server exists yet. If a push
 *    ever arrives, show its title/body (or a generic reminder) and
 *    open the app when tapped. Nothing here sends or stores anything.
 */

const CACHE = "stayvalid-shell-v1";
const SHELL = [
  "/",
  "/index.html",
  "/manifest.webmanifest",
  "/icon-192.png",
  "/icon-512.png",
  "/icon-maskable-512.png",
  "/apple-touch-icon.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))),
      )
      .then(() => self.clients.claim()),
  );
});

function isApiRequest(url) {
  // The SPA calls the backend under /api (dev proxy / nginx) or on its
  // own origin in local dev — neither may ever be cached.
  return url.pathname.startsWith("/api/") || url.port === "8000";
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || isApiRequest(url)) return;

  if (request.mode === "navigate") {
    // Network-first: a student online always gets the freshest shell;
    // offline, the cached shell loads and the app shows its snapshot.
    event.respondWith(
      fetch(request)
        .then((response) => {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put("/index.html", copy));
          return response;
        })
        .catch(() => caches.match("/index.html")),
    );
    return;
  }

  // Static assets: cache-first, fill the cache on first fetch.
  event.respondWith(
    caches.match(request).then(
      (cached) =>
        cached ??
        fetch(request).then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        }),
    ),
  );
});

self.addEventListener("push", (event) => {
  // Groundwork only — no push subscription or server exists yet.
  let title = "StayValid reminder";
  let body = "One of your tracked dates needs attention.";
  try {
    const data = event.data ? event.data.json() : null;
    if (data && typeof data.title === "string") title = data.title;
    if (data && typeof data.body === "string") body = data.body;
  } catch {
    /* keep the generic wording */
  }
  event.waitUntil(self.registration.showNotification(title, { body, icon: "/icon-192.png" }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(
    self.clients.matchAll({ type: "window" }).then((clients) => {
      for (const client of clients) {
        if ("focus" in client) return client.focus();
      }
      return self.clients.openWindow("/");
    }),
  );
});
