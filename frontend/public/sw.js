/* AEGIS Citizen PWA Service Worker — Production Offline App Shell Cache */
const CACHE_NAME = "aegis-shell-v2";
const APP_SHELL_URLS = ["/manifest.webmanifest", "/icons/aegis-icon.svg"];

function isDevOrApiPath(pathname) {
  return (
    pathname.startsWith("/api/") ||
    pathname.startsWith("/src/") ||
    pathname.startsWith("/@vite/") ||
    pathname.startsWith("/@react-refresh") ||
    pathname.startsWith("/@fs/") ||
    pathname.startsWith("/node_modules/")
  );
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL_URLS).catch(() => {}))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);

  // Never intercept mutating requests, live backend API calls, or Vite dev modules
  if (request.method !== "GET" || url.origin !== self.location.origin || isDevOrApiPath(url.pathname)) {
    return;
  }

  // Network-first for navigation (SPA routes), falling back to cached shell offline
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) {
            const clone = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put("/", clone));
          }
          return response;
        })
        .catch(() => caches.match("/") || caches.match("/citizen"))
    );
    return;
  }

  // Cache-first ONLY for fingerprinted production build assets and PWA icons/manifest
  const isImmutableAsset =
    url.pathname.startsWith("/assets/") ||
    url.pathname.startsWith("/icons/") ||
    url.pathname === "/manifest.webmanifest";

  if (!isImmutableAsset) {
    return;
  }

  event.respondWith(
    caches.match(request).then(
      (cached) =>
        cached ||
        fetch(request)
          .then((response) => {
            if (response.ok) {
              const clone = response.clone();
              caches.open(CACHE_NAME).then((cache) => cache.put(request, clone));
            }
            return response;
          })
          .catch(() => cached)
    )
  );
});
