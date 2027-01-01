// Cliente de la API de Miolo (compatible con OpenAI). Sin dependencias ni nada de VS Code: se prueba con node.
// Usa http/https y no fetch, porque fetch corta a los 5 minutos y un modelo local puede tardar más en empezar.
"use strict";
const http = require("http"), https = require("https"), net = require("net");

const PRIVATE = new net.BlockList();
for (const [ip, n] of [["127.0.0.0", 8], ["10.0.0.0", 8], ["172.16.0.0", 12], ["192.168.0.0", 16], ["100.64.0.0", 10], ["169.254.0.0", 16]])
  PRIVATE.addSubnet(ip, n);

/** Dirección de Miolo sin barra final ni «/api/v1». Lanza un error si no vale o si la clave viajaría sin cifrar por internet. */
function normalizeUrl(text) {
  let u;
  text = String(text || "").trim();
  try { u = new URL(text.includes("://") ? text : "https://" + text); } catch { throw new Error("La dirección no es válida."); }
  if (!/^https?:$/.test(u.protocol)) throw new Error("La dirección debe empezar por https://.");
  if (u.username || u.password) throw new Error("La dirección no debe llevar usuario ni contraseña.");
  const host = u.hostname.replace(/^\[|\]$/g, "");
  const near = net.isIPv4(host) ? PRIVATE.check(host) : host === "::1" || host === "localhost" || host.endsWith(".local") || !/[.:]/.test(host);
  if (u.protocol === "http:" && !near) throw new Error("Fuera de tu red local hace falta https://, para que nadie vea la clave.");
  return u.origin + u.pathname.replace(/\/+$/, "").replace(/\/api(\/v1)?$/, "");
}

function open(conn, path, body, signal) {
  return new Promise((resolve, reject) => {
    const u = new URL(conn.url + "/api/v1/" + path), data = body && Buffer.from(JSON.stringify(body));
    const req = (u.protocol === "https:" ? https : http).request(u, {
      method: data ? "POST" : "GET", signal,
      headers: {Authorization: "Bearer " + conn.key, "User-Agent": "miolo-vscode", "X-Miolo-Events": "1",
        ...(data && {"Content-Type": "application/json", "Content-Length": data.length})}}, resolve);
    req.on("error", e => reject(e.name === "AbortError" ? e : new Error(`No se pudo conectar con Miolo (${e.code || e.message}).`)));
    req.end(data || undefined);
  });
}

async function readAll(res) {
  let s = "";
  res.setEncoding("utf8");
  for await (const c of res) s += c;
  return s;
}

async function fail(res) {
  let msg;
  try { msg = JSON.parse(await readAll(res)).error?.message; } catch { /* no es JSON: no ha contestado Miolo */ }
  const e = new Error(msg || (res.statusCode === 404 ? "En esa dirección no hay un Miolo que admita programas (hace falta la 2.0.16 o posterior)."
    : `El servidor respondió ${res.statusCode}.`));
  e.code = res.statusCode;
  return e;
}

/** Modelos que puede usar esta persona: [{id, name, where: "cloud"|"own"|"local", owned_by, context_length}] */
async function models(conn, signal) {
  const res = await open(conn, "models", null, signal);
  if (res.statusCode !== 200) throw await fail(res);
  let d;
  try { d = JSON.parse(await readAll(res)); } catch { /* una página web */ }
  if (!Array.isArray(d?.data)) throw new Error("En esa dirección no responde Miolo.");
  return d.data;
}

/** Separa un SSE que llega a trozos en objetos JSON. */
class SSE {
  constructor() { this.buf = ""; }
  feed(text) {
    const lines = (this.buf + text).split("\n");
    this.buf = lines.pop();
    const out = [];
    for (const ln of lines)
      if (ln.startsWith("data:") && ln.slice(5).trim() !== "[DONE]") try { out.push(JSON.parse(ln.slice(5))); } catch { /* línea rota */ }
    return out;
  }
}

/** Pregunta y va llamando a on.text(trozo), on.thinking() y on.notice(texto). Devuelve {text, model, cut}. */
async function chat(conn, {model, messages, temperature}, on = {}, signal) {
  const res = await open(conn, "chat/completions", {model, messages, temperature, stream: true}, signal);
  if (res.statusCode !== 200) throw await fail(res);
  const sse = new SSE(), r = {text: "", model: null, cut: false};
  let ended = false;
  res.setEncoding("utf8");
  try {
    for await (const chunk of res)
      for (const j of sse.feed(chunk)) {
        if (j.error) throw Object.assign(new Error(j.error.message || "Error del modelo."), {code: j.error.code});
        if (j.llm_auto) r.model = `${j.llm_auto.name} (${j.llm_auto.provider})`;
        if (j.llm_notice) { const t = noticeText(j.llm_notice); if (t) on.notice?.(t); }
        const ch = j.choices?.[0];
        if (!ch) continue;
        if (ch.delta?.reasoning_content || ch.delta?.reasoning) on.thinking?.();
        if (ch.delta?.content) { r.text += ch.delta.content; on.text?.(ch.delta.content); }
        if (ch.finish_reason) { ended = true; r.cut = ch.finish_reason === "length"; }
      }
  } catch (e) {
    if (e.code === "ECONNRESET" && !signal?.aborted) throw new Error("Se cortó la conexión con Miolo.");
    throw e;
  }
  if (!ended) r.cut = true;
  return r;
}

function noticeText(n) {
  switch (n.type) {
    case "loading": return `Cargando ${n.name} en ${n.provider}…`;
    case "auto_try": return `Preguntando a ${n.name}…`;
    case "auto_retry": return `${n.from} no responde; probando otro…`;
    case "fallback": case "retry": return "El modelo está saturado; reintentando…";
    case "queue": return `En cola: ${n.seconds} s…`;
    case "consensus": return `Consenso: ${n.done} de ${n.models.length} respuestas…`;
    case "web": return "Buscando en internet…";
    default: return "";
  }
}

module.exports = {normalizeUrl, models, chat, SSE, noticeText};
