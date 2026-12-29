// Keeps the app itself on the phone, so it opens fast and also without internet.
// API answers are never cached here: the app keeps the latest plan itself.
// The server writes the version here and on the files below, so nobody has to count it up.
const CACHE = "madplan-__VERSION__";
const SHELL = [
  "/", "/app/app.css", "/app/base.js", "/app/login.js", "/app/week.js", "/app/sent.js", "/app/cooking.js", "/app/dishes.js", "/app/offers.js", "/app/shop.js", "/app/settings.js", "/app/app.js", "/app/icons.js", "/app/groceries.js", "/app/products.js", "/app/menus.js", "/app/ticks.js", "/app/cart.js", "/app/household.js", "/app/back.js", "/app/push.js", "/app/spending.js", "/app/ai.js", "/app/places.js", "/app/recipes.js", "/app/guide.js", "/app/admin.js", "/app/fit.js", "/app/vault.js", "/manifest.webmanifest",
  "/app/icons/icon-192.png", "/app/icons/icon-512.png", "/app/icons/apple-touch-icon.png", "/app/icons/flags.webp", "/app/icons/goods.webp",
];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL.map((url) => new Request(url, { cache: "reload" })))).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  const isShell = url.pathname === "/" || url.pathname.startsWith("/app/") || url.pathname === "/manifest.webmanifest";
  if (!isShell) return;
  // The version in the address changes with the file, so a saved one is never old.
  if (url.searchParams.has("v")) {
    e.respondWith(caches.open(CACHE).then((c) => c.match(e.request)).then((saved) => saved || fetch(e.request)));
    return;
  }
  // Network first, so updates arrive at once; the cache is only for when there is no internet.
  e.respondWith(
    fetch(e.request)
      .then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(url.pathname === "/" ? "/" : e.request, copy));
        }
        return res;
      })
      .catch(() => caches.match(url.pathname === "/" ? "/" : e.request)),
  );
});

// Reminders (see src/madplan/push.py). The phone must show one for every message it gets.
self.addEventListener("push", (e) => {
  let body = "";
  try { body = String(e.data.json().body || ""); } catch { /* not ours */ }
  e.waitUntil(self.registration.showNotification("Madplan", {
    body: body || "Der er nyt i madplanen.", icon: "/app/icons/icon-192.png", tag: "madplan", lang: "da",
  }));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true })
    .then((open) => (open.length ? open[0].focus() : self.clients.openWindow("/"))));
});
