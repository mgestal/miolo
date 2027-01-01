// Panel del chat. El texto del modelo se pone siempre con textContent: nunca se interpreta como HTML.
"use strict";
const vs = acquireVsCodeApi(), $ = id => document.getElementById(id);
const post = (type, data) => vs.postMessage({type, ...data});
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
let state = {messages: [], attached: []}, live = null, timer = 0;

function inline(box, text) {  // **negrita** y `código`
  for (const p of text.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/))
    if (/^`.+`$/.test(p)) box.append(el("code", "", p.slice(1, -1)));
    else if (/^\*\*.+\*\*$/.test(p)) box.append(el("b", "", p.slice(2, -2)));
    else if (p) box.append(p);
}

function prose(box, text) {
  let list = null;
  for (const block of text.split(/\n{2,}/)) {
    let par = null;
    for (const ln of block.split("\n")) {
      const h = ln.match(/^#{1,6} +(.*)/), li = ln.match(/^\s*(?:[-*]|(\d+)[.)]) +(.*)/);
      if (li) {
        const tag = li[1] ? "OL" : "UL";
        if (list?.tagName !== tag) { box.append(list = el(tag)); if (li[1]) list.start = li[1]; }
        inline(list.appendChild(el("li")), li[2]);
        par = null;
      } else if (h) { inline(box.appendChild(el("h4")), h[1]); par = list = null; }
      else if (ln.trim()) {
        if (!par) box.append(par = el("p")); else par.append(el("br"));
        inline(par, ln);
        list = null;
      }
    }
  }
}

function render(box, text, i) {
  box.textContent = "";
  const lines = text.split("\n");
  let buf = [], code = null;
  const flush = () => { prose(box, buf.join("\n")); buf = []; };
  const close = () => {
    const w = box.appendChild(el("div", "code")), bar = w.appendChild(el("div", "cbar")), src = code.lines.join("\n");
    bar.append(el("span", "", code.lang || "código"));
    const add = (t, title, fn) => { const b = bar.appendChild(el("button", "", t)); b.type = "button"; b.title = title; b.onclick = () => fn(b); };
    add("Copiar", "Copiar el código", b => navigator.clipboard.writeText(src).then(() => { b.textContent = "Copiado"; setTimeout(() => b.textContent = "Copiar", 1500); }));
    add("Insertar", "Insertar donde está el cursor", () => post("insert", {code: src}));
    add("Aplicar…", "Ver como cambio de lo seleccionado o de lo que adjuntaste, y aceptarlo o rechazarlo", () => post("apply", {code: src, i}));
    w.appendChild(el("pre")).append(el("code", "", src));
    code = null;
  };
  for (const ln of lines) {
    const f = ln.match(/^\s*(`{3,})\s*([\w+#.-]*)/);
    if (code && f && f[1].length >= code.n && !f[2]) close();
    else if (!code && f) { flush(); code = {n: f[1].length, lang: f[2], lines: []}; }
    else (code ? code.lines : buf).push(ln);
  }
  if (code) close(); else flush();
}

function review() {
  const box = el("div", "review"), b = (t, cls, ok) => { const x = box.appendChild(el("button", cls, t)); x.type = "button"; x.onclick = () => post("decide", {ok}); };
  box.append(el("div", "", state.review));
  b("Aceptar", "primary", true);
  b("Rechazar", "", false);
  return box;
}

const pic = src => { const i = el("img"); i.src = src; i.alt = "Imagen pegada"; return i; };

/** La imagen en JPEG, con `max` píxeles de lado como mucho. */
function shrink(img, max, quality) {
  const k = Math.min(1, max / Math.max(img.width, img.height)), c = el("canvas"), g = c.getContext("2d");
  c.width = Math.max(1, Math.round(img.width * k)); c.height = Math.max(1, Math.round(img.height * k));
  g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
  return c.toDataURL("image/jpeg", quality);
}

function limits(l) {
  const box = $("limits");
  box.hidden = !l?.text;
  box.textContent = l?.text || ""; box.title = l?.title || ""; box.className = l?.low ? "low" : "";
}

function draw() {
  const log = $("log");
  log.textContent = "";
  live = null;
  if (!state.connected) {
    const b = el("button", "primary", "Conectar…");
    b.onclick = () => post("connect");
    const box = log.appendChild(el("div", "hello"));
    box.append(el("p", "", "Conecta VS Code con tu Miolo. Necesitas su dirección y una clave, que se crea en Miolo: tu nombre (arriba a la derecha) → Configuración → Claves para programas."), b);
  } else if (!state.messages.length)
    log.appendChild(el("div", "hello")).append(el("p", "", "Pregunta lo que quieras o selecciona código y usa el menú Miolo del botón derecho. «Editar con instrucciones…» propone los cambios para que los revises." + (state.folder ? " Con «Proyecto» marcado, el modelo busca y lee lo que necesita en la carpeta abierta." : " Para que el modelo trabaje con tu proyecto, pulsa «Abrir carpeta…».")));
  state.messages.forEach((m, i) => {
    const box = log.appendChild(el("section", m.role));
    if (m.files?.length) box.append(el("div", "files", "📎 " + m.files.join(", ")));
    if (m.images?.length) { const p = box.appendChild(el("div", "pics")); for (const t of m.images) p.append(pic(t)); }
    const steps = m.role === "assistant" && box.appendChild(el("ul", "steps"));
    for (const t of m.steps || []) steps.append(el("li", "", t));
    const body = box.appendChild(el("div", "body"));
    if (m.role === "user") { body.textContent = m.text; body.hidden = !m.text; } else render(body, m.text, i);
    if (m.role === "assistant") box.append(el("div", "who", m.model + (m.requests > 1 ? ` · ${m.requests} peticiones` : "") + (m.guide ? ` · con ${m.guide}` : "")));
    if (m.undo && !state.busy) {
      const b = box.appendChild(el("button", "undo", `↶ Deshacer los cambios (${m.undo} ${m.undo === 1 ? "archivo" : "archivos"})`));
      b.type = "button"; b.title = "Dejar los archivos como estaban antes de esta respuesta"; b.onclick = () => post("undo", {i});
    }
    if (state.busy && i === state.messages.length - 1) { live = {body, steps, i, text: m.text, note: el("i", "", "Esperando…")}; body.after(live.note); if (state.review) live.note.replaceWith(review()); }
  });
  const chips = $("chips");
  chips.textContent = "";
  state.attached.forEach((t, i) => {
    const name = t.thumb ? "la imagen" : t, c = chips.appendChild(el("span", "chip", t.thumb ? null : t));
    if (t.thumb) c.append(pic(t.thumb));
    const x = c.appendChild(el("button", "", "✕"));
    x.type = "button"; x.title = "Quitar"; x.setAttribute("aria-label", "Quitar " + name);
    x.onclick = () => post("detach", {i});
  });
  $("go").textContent = state.busy ? "Parar" : "Enviar";
  $("addFile").hidden = !!state.project;  // el modelo puede leerlo solo, o se cita con @
  $("projBox").hidden = !state.folder;
  $("openFolder").hidden = !!state.folder;
  $("proj").checked = !!state.project;
  $("model").textContent = `${state.model} · ${state.where}`;
  limits(state.limits);
  log.scrollTop = log.scrollHeight;
}

// ---- citar archivos con «@»
let found = [], pick = 0, asked = 0;
/** Lo que se está escribiendo detrás de una «@», o null. */
function citing() {
  const q = $("q");
  return state.folder && q.selectionStart === q.selectionEnd ? q.value.slice(0, q.selectionStart).match(/(?:^|[\s(])@([^\s@]*)$/)?.[1] ?? null : null;
}
function suggest(files) {
  found = files; pick = 0;
  const box = $("found");
  box.textContent = "";
  box.hidden = !files.length;
  files.forEach((f, i) => {
    const li = box.appendChild(el("li", "", f.split("/").pop()));
    li.id = "found" + i; li.title = f; li.setAttribute("role", "option");
    if (f.includes("/")) li.append(el("span", "", f.slice(0, f.lastIndexOf("/"))));
    li.onmousedown = e => { e.preventDefault(); cite(i); };  // sin quitar el foco a la caja
  });
  mark();
}
function mark() {
  [...$("found").children].forEach((li, i) => { li.setAttribute("aria-selected", i === pick); if (i === pick) li.scrollIntoView({block: "nearest"}); });
  if (found.length) $("q").setAttribute("aria-activedescendant", "found" + pick); else $("q").removeAttribute("aria-activedescendant");
}
function cite(i) {
  const q = $("q"), word = citing(), path = found[i], at = q.selectionStart;
  hideFound();
  if (word == null) return;
  q.setRangeText(`@${path} `, at - word.length - 1, at, "end");
  post("mention", {path});
}
function hideFound() { asked++; suggest([]); }
function look() {
  const query = citing();
  if (query == null) hideFound(); else post("find", {query, n: ++asked});
}

window.addEventListener("message", ({data: m}) => {
  const log = $("log"), end = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
  if (m.type === "state") { state = m; draw(); }
  else if (m.type === "chunk" && live) {
    live.text += m.text;
    live.note.textContent = "";
    timer = timer || setTimeout(() => { timer = 0; if (live) { render(live.body, live.text, live.i); if (end) log.scrollTop = log.scrollHeight; } }, 60);
  } else if (m.type === "notice" && live) { live.note.textContent = m.text; if (end) log.scrollTop = log.scrollHeight; }
  else if (m.type === "step" && live) { live.steps.append(el("li", "", m.text)); live.note.textContent = "Pensando…"; if (end) log.scrollTop = log.scrollHeight; }
  else if (m.type === "error") { log.append(el("div", "error", m.text)); log.scrollTop = log.scrollHeight; }
  else if (m.type === "restore") { if (!$("q").value) $("q").value = m.text; }
  else if (m.type === "limits") { state.limits = m.limits; limits(m.limits); }
  else if (m.type === "found") { if (m.n === asked) suggest(m.files); }
  else if (m.type === "focus") $("q").focus();
});

$("form").onsubmit = e => {
  e.preventDefault();
  if (state.busy) return post("stop");
  const text = $("q").value;
  hideFound();
  if (text.trim() || state.attached.some(a => a.thumb)) { $("q").value = ""; post("send", {text}); }
};
$("q").oninput = look;
$("q").onclick = look;
$("q").onblur = hideFound;
$("q").onkeydown = e => {
  if (found.length && !e.isComposing) {
    const move = {ArrowDown: 1, ArrowUp: -1}[e.key];
    if (move) { e.preventDefault(); pick = (pick + move + found.length) % found.length; return mark(); }
    if (e.key === "Enter" && !e.shiftKey || e.key === "Tab") { e.preventDefault(); return cite(pick); }
    if (e.key === "Escape") { e.preventDefault(); return hideFound(); }
  }
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!state.busy) $("form").requestSubmit(); }
};
$("q").onpaste = async e => {
  const pics = [...e.clipboardData.files].filter(f => f.type.startsWith("image/"));
  if (!pics.length || e.clipboardData.getData("text/plain")) return;  // Word y Excel copian texto y, además, su imagen
  e.preventDefault();
  for (const f of pics) {
    const img = await createImageBitmap(f).catch(() => null);
    post("image", img ? {url: shrink(img, 1600, 0.85), thumb: shrink(img, 240, 0.7)} : {});
  }
};
$("addSel").onclick = () => post("attach", {file: false});
$("addFile").onclick = () => post("attach", {file: true});
$("proj").onchange = () => post("project", {on: $("proj").checked});
$("openFolder").onclick = () => post("folder");
$("model").onclick = () => post("model");
post("ready");
