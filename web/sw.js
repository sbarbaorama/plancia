// Service worker: conserva l'interfaccia (tutti i file di web/) per aprire l'app anche se il server è spento
// o tarda a partire. I dati passano sempre dal server. Strategia: prima la rete, poi la copia conservata.
const CACHE = "plancia-v22";
const MINIMO = ["/", "/index.html", "/css/app.css", "/js/app.js", "/js/boot.js"];

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    let files = MINIMO;
    try {
      const r = await fetch("/api/static-files", { cache: "no-store" });
      if (r.ok) files = (await r.json()).files;
    } catch { /* si conserva almeno il minimo */ }
    await cache.addAll(files);
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  event.respondWith(
    fetch(event.request)
      .then((response) => {
        if (response.ok) { const copy = response.clone(); caches.open(CACHE).then((c) => c.put(event.request, copy)); }
        return response;
      })
      .catch(async () => {
        const hit = await caches.match(event.request, { ignoreSearch: true });
        if (hit) return hit;
        // solo le pagine ripiegano sull'interfaccia; uno script mancante non deve ricevere HTML al suo posto
        if (event.request.mode === "navigate") return (await caches.match("/index.html")) || (await caches.match("/"));
        return Response.error();
      }),
  );
});
