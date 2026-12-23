// Fly & Camp service worker: offline app shell, fresh fares, cached photos, cheap-weekend alerts.
const V = "fc-v4";
const SHELL = ["./", "index.html", "credits.html", "config.js", "manifest.webmanifest", "icon-192.png", "icon-512.png"];
self.addEventListener("install", e => {
  e.waitUntil(caches.open(V).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== V).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  const put = r => { if (r && r.ok) { const c = r.clone(); caches.open(V).then(x => x.put(e.request, c)); } return r; };
  if (u.pathname.includes("/img/")) {
    e.respondWith(caches.match(e.request).then(m => m || fetch(e.request).then(put)));
  } else {
    // always ask the server (no stale copies), fall back to the saved copy when offline
    e.respondWith(fetch(e.request.url, {cache: "no-cache", credentials: "same-origin"}).then(put).catch(() => caches.match(e.request, {ignoreSearch: true})));
  }
});
self.addEventListener("push", e => {
  let d = {};
  try { d = e.data.json(); } catch (x) { d = {body: e.data ? e.data.text() : ""}; }
  e.waitUntil(self.registration.showNotification(d.title || "Fly & Camp", {
    body: d.body || "A cheap weekend just popped up.", icon: "icon-192.png", badge: "icon-192.png",
    tag: d.tag || "fly-and-camp", data: {url: d.url || "./"}
  }));
});
self.addEventListener("notificationclick", e => {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || "./", self.registration.scope).href;
  e.waitUntil(clients.matchAll({type: "window", includeUncontrolled: true}).then(ws => {
    for (const w of ws) if (w.url.startsWith(self.registration.scope)) { w.navigate(url); return w.focus(); }
    return clients.openWindow(url);
  }));
});
