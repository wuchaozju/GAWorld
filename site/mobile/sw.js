/* Both services cache application files only; resident data always comes from the API. */
const workspace = new URL(self.location.href).searchParams.get("app") === "world";
const scopePath = new URL(self.registration.scope).pathname;
const cachePrefix = "gaworld-mobile:" + scopePath + ":";
const cacheName = cachePrefix + (workspace ? "world-v3" : "twin-v8");
const common = ["mobile.css", "icons.svg", "city.webp", "icon-192.png", "icon-512.png"];
const entry = workspace ? "world.html" : "index.html";
const bundle = workspace ? ["world.js", "world.webmanifest", "compute.html", "compute.js", "compute-worker.js"] : ["styles.css", "core.js", "personal.js", "app.js", "manifest.webmanifest"];
const assetURL = file => new URL(file, self.registration.scope).href;
const files = [entry, ...common, ...bundle].map(assetURL);
const directories = [assetURL("./"), assetURL("index.html")];

self.addEventListener("install", event => {
  event.waitUntil((async () => {
    const cache = await caches.open(cacheName);
    // A login redirect is not an application shell.
    await cache.addAll(files.map(url => new Request(url, {redirect: "error", cache: "reload"})));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    for (const name of names) {
      const legacy = scopePath === "/site/mobile/" && /^gaworld-twin-v\d+$/.test(name);
      if (legacy || (name.startsWith(cachePrefix) && name !== cacheName)) {
        await caches.delete(name);
      }
    }
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", event => {
  if (event.request.method !== "GET") return;
  const requestURL = new URL(event.request.url);
  requestURL.hash = "";
  const url = requestURL.href;
  const key = directories.includes(url) ? assetURL(entry) : url;
  if (!files.includes(key)) return;
  event.respondWith((async () => {
    // On the dashboard a live response enforces the current sign-in state.
    // Only a network failure can fall back to its empty, data-free shell.
    if (workspace) {
      try { return await fetch(event.request); }
      catch { /* No network. */ }
    }
    const cache = await caches.open(cacheName);
    return await cache.match(key) || fetch(event.request);
  })());
});
