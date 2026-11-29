/* Service worker de Miolo: hace la web instalable, muestra una página sencilla sin conexión,
   recibe lo que se comparte desde otras aplicaciones («Compartir → Miolo») y abre la sesión
   al pulsar una notificación. No guarda en caché la aplicación ni los datos: siempre se usa
   la versión del servidor. */
const OFFLINE = `<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Miolo · sin conexión</title><style>body{font:16px system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;margin:0;background:#f6f7f9;color:#1d2330}
@media (prefers-color-scheme:dark){body{background:#121519;color:#e4e7eb}}div{text-align:center;padding:24px;max-width:340px}img{width:72px;height:72px}
button{margin-top:14px;font:inherit;padding:8px 18px;border-radius:9px;border:0;background:#2f6fde;color:#fff}</style>
<div><img src="icons/icon.svg" alt=""><h2>Sin conexión</h2><p>No se puede contactar con Miolo. Comprueba la conexión a internet y vuelve a intentarlo.</p>
<button onclick="location.reload()">Reintentar</button></div></html>`;

self.addEventListener("install", e => {
  self.skipWaiting();
  e.waitUntil(caches.open("miolo-offline").then(c => c.add("icons/icon.svg")).catch(() => {}));
});
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));

self.addEventListener("fetch", e => {
  const req = e.request, url = new URL(req.url);
  if (url.origin !== location.origin) return;
  const scope = new URL(self.registration.scope).pathname;
  // «Compartir con Miolo»: guardar lo recibido y abrir la aplicación, que lo pone en la caja de escribir
  if (req.method === "POST" && url.pathname === scope + "share") {
    e.respondWith((async () => {
      try {
        const form = await req.formData(), c = await caches.open("miolo-share"), files = [];
        let i = 0;
        for (const f of form.getAll("files")) {
          if (!(f instanceof File) || !f.size) continue;
          await c.put("file-" + i, new Response(f, {headers: {"Content-Type": f.type || "application/octet-stream"}}));
          files.push({i, name: f.name, type: f.type});
          i++;
        }
        await c.put("meta", new Response(JSON.stringify({title: form.get("title") || "", text: form.get("text") || "", url: form.get("url") || "", files}),
                                          {headers: {"Content-Type": "application/json"}}));
      } catch (err) { /* si falla, se abre la aplicación sin más */ }
      return Response.redirect(scope + "?share=1", 303);
    })());
    return;
  }
  // páginas: siempre del servidor; sin red, la página de «sin conexión»
  if (req.mode === "navigate") {
    e.respondWith(fetch(req).catch(() => new Response(OFFLINE, {headers: {"Content-Type": "text/html; charset=utf-8"}})));
    return;
  }
  if (url.pathname === scope + "icons/icon.svg") {
    e.respondWith(fetch(req).catch(() => caches.match(req)));
  }
});

// pulsar la notificación de «respuesta lista»: volver a Miolo y abrir esa sesión
self.addEventListener("notificationclick", e => {
  e.notification.close();
  const session = e.notification.data?.session;
  e.waitUntil((async () => {
    const all = await self.clients.matchAll({type: "window", includeUncontrolled: true});
    const c = all.find(x => new URL(x.url).pathname.startsWith(new URL(self.registration.scope).pathname));
    if (c) { await c.focus(); if (session) c.postMessage({open: session}); return; }
    await self.clients.openWindow(self.registration.scope);
  })());
});
