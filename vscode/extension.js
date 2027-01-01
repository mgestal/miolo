// Plugin de Miolo para VS Code: chat en la barra lateral y cambios que se revisan como un diff antes de aplicarlos.
"use strict";
const vscode = require("vscode");
const crypto = require("crypto");
const api = require("./api");
const E = require("./edits");
const agent = require("./agent");
const H = require("./history");
const I = require("./images");
const L = require("./limits");
const P = require("./project");

const SCHEME = "miolo-propuesta";
const WHERE = {cloud: ["☁", "sale a internet"], own: ["🏠", "en tus equipos"], local: ["💻", "en el equipo de Miolo"]};
let ctx;
let panel = null;      // el chat abierto como pestaña del editor
let lastEditor = null; // el último editor de texto usado: con el chat en una pestaña, VS Code no da ninguno como activo

/** El editor de texto con el que se trabaja, o nada. */
function textEditor() {
  const ed = vscode.window.activeTextEditor || (panel?.active && lastEditor && !lastEditor.document.isClosed ? lastEditor : null);
  return ed && ed.document.uri.scheme !== SCHEME ? ed : null;
}

/** Columna para enseñar archivos sin tapar el chat, si está en una pestaña. */
function beside() {
  if (!panel?.visible) return undefined;
  const other = vscode.window.tabGroups.all.find(g => g.viewColumn !== panel.viewColumn);
  return other ? other.viewColumn : vscode.ViewColumn.Beside;
}

// ------------------------------------------------------------------ conexión y modelo
// La dirección se guarda junto a la clave, en el almacén de secretos: un proyecto no puede cambiar adónde se envía.
async function connection(ask = true) {
  const c = await ctx.secrets.get("conexion");
  if (c) return JSON.parse(c);
  return ask ? connect() : null;
}

async function connect() {
  const old = await connection(false);
  const check = v => { try { api.normalizeUrl(v); } catch (e) { return e.message; } };
  const url = await vscode.window.showInputBox({title: "Conectar con Miolo (1/2)", prompt: "Dirección de tu Miolo, como sale en Miolo: tu nombre (arriba a la derecha) → Configuración → Claves para programas",
    placeHolder: "https://mi-servidor/miolo/", value: old?.url, ignoreFocusOut: true, validateInput: v => v && check(v)});
  if (!url) return null;
  const key = await vscode.window.showInputBox({title: "Conectar con Miolo (2/2)", prompt: "Clave para programas creada en Miolo", placeHolder: "miolo_…", password: true, ignoreFocusOut: true});
  if (!key) return null;
  const conn = {url: api.normalizeUrl(url), key: key.trim()};
  try {
    const n = (await api.models(conn)).length;
    await ctx.secrets.store("conexion", JSON.stringify(conn));
    vscode.window.showInformationMessage(`Miolo: conexión correcta, ${n} modelos.`);
  } catch (e) {
    vscode.window.showErrorMessage("Miolo: " + e.message);
    return null;
  }
  chat.refresh();
  chat.updateLimits();
  return conn;
}

/** El modelo elegido en este proyecto o, si no se ha elegido, el último que se eligió. */
const model = () => ctx.workspaceState.get("modelo") || ctx.globalState.get("modelo") || {id: "auto:code", name: "Miolo Code", where: "cloud"};

async function pickModel() {
  const conn = await connection();
  if (!conn) return;
  const cur = model().id;
  const load = api.models(conn).then(ms => {
    const out = [];
    let owner;
    for (const m of ms) {
      if (m.owned_by !== owner) out.push({label: owner = m.owned_by, kind: vscode.QuickPickItemKind.Separator});
      const [icon, text] = WHERE[m.where] || WHERE.cloud;
      out.push({label: `${icon} ${m.name}`, description: m.id === cur ? "✓ elegido" : "", m,
        detail: text + (m.context_length ? ` · contexto de ${Math.round(m.context_length / 1000)}k` : "")});
    }
    return out;
  });
  load.catch(e => vscode.window.showErrorMessage("Miolo: " + e.message));
  const it = await vscode.window.showQuickPick(load, {title: "Modelo para este proyecto", matchOnDetail: true}).then(x => x, () => null);
  if (!it) return;
  const m = {id: it.m.id, name: it.m.name, where: it.m.where, context: it.m.context_length};
  await ctx.workspaceState.update("modelo", m);
  await ctx.globalState.update("modelo", m);
  chat.refresh();
  chat.updateLimits();
}

/** Caracteres de archivo que caben en la pregunta: la mitad del contexto del modelo. */
const budget = () => Math.min(120000, Math.round((model().context || 32000) * 1.5));

// ------------------------------------------------------------------ código del editor
const pathOf = doc => vscode.workspace.asRelativePath(doc.uri);

async function allowed(doc) {
  if (!E.SECRET.test(doc.uri.path)) return true;
  return await vscode.window.showWarningMessage(`«${pathOf(doc)}» parece tener claves o contraseñas. ¿Enviarlo a ${model().name}?`, {modal: true}, "Enviar") === "Enviar";
}

function editor() {
  const ed = textEditor();
  if (ed) return ed;
  vscode.window.showInformationMessage("Miolo: abre primero un archivo.");
}

const tooLong = () => void vscode.window.showWarningMessage(`Miolo: es demasiado largo para ${model().name}. Selecciona una parte.`);

/** Lo seleccionado o el archivo entero, para adjuntarlo a una pregunta. */
async function attachment(wholeFile = false) {
  const ed = editor();
  if (!ed || !await allowed(ed.document)) return;
  const doc = ed.document, sel = !wholeFile && !ed.selection.isEmpty, text = doc.getText(sel ? ed.selection : undefined);
  if (!text.trim()) return void vscode.window.showInformationMessage("Miolo: el archivo está vacío.");
  if (text.length > budget()) return tooLong();
  const a = ed.selection.start.line + 1, b = ed.selection.end.line + 1;
  return {path: pathOf(doc), lines: sel ? (a === b ? `línea ${a}` : `líneas ${a}-${b}`) : "", lang: doc.languageId, text, uri: doc.uri.toString()};
}

/** Un archivo citado con «@», entero. Nada si no se puede adjuntar. */
async function mentioned(path) {
  if (!(await agent.find(path)).includes(path)) return;
  const doc = await vscode.workspace.openTextDocument(agent.uriOf(path)), text = doc.getText();
  if (!await allowed(doc)) return;
  if (text.length > budget()) {
    if (!chat.project()) tooLong();  // con «Proyecto», el modelo lee las partes que necesita
    return;
  }
  return {path, lines: "", lang: doc.languageId, text, uri: doc.uri.toString()};
}

const attachmentText = a => `Archivo ${a.path}${a.lines ? ` (${a.lines})` : ""}:\n${E.fence(a.text, a.lang)}`;

// ------------------------------------------------------------------ propuestas: un diff que se acepta o se rechaza
const proposals = new Map();  // dirección del texto propuesto -> {doc, before (null: archivo nuevo), after, save, done}

/** Enseña las diferencias y espera a que se acepten (true) o se rechacen (false; también al cerrar la pestaña).
 *  Con «signal» (un cambio del chat) se puede parar, y al aceptar se guarda el archivo si no tenía nada sin guardar. */
async function propose(target, before, after, signal) {
  if (before === after) return void vscode.window.showInformationMessage("Miolo: el modelo no propone ningún cambio.");
  if (signal?.aborted) return false;
  const name = vscode.workspace.asRelativePath(target), base = {scheme: SCHEME, path: "/" + target.path.split("/").pop()};
  const uri = vscode.Uri.from({...base, query: crypto.randomUUID()}), key = uri.toString();
  const dirty = vscode.workspace.textDocuments.some(d => d.isDirty && d.uri.toString() === target.toString());
  const answer = new Promise(done => proposals.set(key, {doc: target, before, after, save: !!signal && !dirty, done}));
  const stop = () => resolve(uri, false);
  signal?.addEventListener("abort", stop);
  await vscode.commands.executeCommand("vscode.diff", before === null ? vscode.Uri.from({...base, query: "vacio"}) : target, uri,
    `${name}: ${before === null ? "archivo nuevo propuesto" : "cambio propuesto"} por Miolo`, {preview: false, viewColumn: beside()});
  if (!signal) vscode.window.showInformationMessage(`Miolo propone un cambio en ${name}.`, "Aceptar", "Rechazar").then(pick => pick && resolve(uri, pick === "Aceptar"));
  else if (proposals.has(key)) { chat.review = {uri, text: before === null ? `¿Crear ${name}?` : `¿Cambiar ${name}?`}; chat.refresh(); }
  const ok = await answer;
  signal?.removeEventListener("abort", stop);
  if (chat.review?.uri === uri) { chat.review = null; chat.refresh(); }
  return ok;
}

const diffTabs = key => vscode.window.tabGroups.all.flatMap(g => g.tabs).filter(t => t.input instanceof vscode.TabInputTextDiff && t.input.modified.toString() === key);

async function resolve(uri, accept) {
  uri = uri || vscode.window.activeTextEditor?.document.uri;
  const key = uri?.toString(), p = proposals.get(key);
  if (!p) return;
  if (accept && p.before === null) {
    const we = new vscode.WorkspaceEdit();
    we.createFile(p.doc, {overwrite: false, contents: Buffer.from(p.after)});
    if (!await vscode.workspace.applyEdit(we)) return void vscode.window.showErrorMessage("Miolo: no se pudo crear el archivo. Puede que ya exista.");
  } else if (accept) {
    const doc = await vscode.workspace.openTextDocument(p.doc);
    if (doc.getText() !== p.before) return void vscode.window.showWarningMessage("Miolo: el archivo ha cambiado desde que se hizo la propuesta, así que no se aplica. Vuelve a pedirla.");
    const we = new vscode.WorkspaceEdit();
    we.replace(p.doc, new vscode.Range(doc.positionAt(0), doc.positionAt(p.before.length)), p.after);
    if (!await vscode.workspace.applyEdit(we)) return void vscode.window.showErrorMessage("Miolo: no se pudo cambiar el archivo.");
    if (p.save && !await doc.save()) vscode.window.showWarningMessage(`Miolo: ${pathOf(doc)} está cambiado, pero no se pudo guardar.`);
  }
  proposals.delete(key);
  const tabs = diffTabs(key);
  if (accept) await vscode.window.showTextDocument(p.doc, {viewColumn: panel?.visible ? tabs[0]?.group.viewColumn : undefined});
  await vscode.window.tabGroups.close(tabs);
  p.done(accept);
}

function discard(key) {
  const p = proposals.get(key);
  proposals.delete(key);
  p?.done(false);
}

// ------------------------------------------------------------------ editar con instrucciones
async function edit() {
  const ed = editor();
  if (!ed || !await connection() || !await allowed(ed.document)) return;
  const doc = ed.document, whole = ed.selection.isEmpty;
  let range;
  if (!whole) {  // líneas enteras, para que el modelo vea la sangría
    const {start, end} = ed.selection, last = end.character === 0 && end.line > start.line ? end.line - 1 : end.line;
    range = new vscode.Range(start.line, 0, last, doc.lineAt(last).text.length);
  }
  if (doc.getText(range).length > budget()) return tooLong();
  const m = model();
  const what = await vscode.window.showInputBox({title: whole ? `Editar ${pathOf(doc)}` : `Editar ${range.end.line - range.start.line + 1} líneas de ${pathOf(doc)}`,
    prompt: `¿Qué hay que cambiar? Responde ${m.name} (${(WHERE[m.where] || WHERE.cloud)[1]}).`, placeHolder: "p. ej. Añade control de errores", ignoreFocusOut: true});
  if (what?.trim()) await change(doc, range, what);
}

/** «Corregir con Miolo», en la bombilla. `problems`: [{line, message}]. */
async function fixProblems(uri, problems) {
  if (!await connection()) return;
  const doc = await vscode.workspace.openTextDocument(uri);
  if (!await allowed(doc)) return;
  let range;
  if (doc.getText().length > budget()) {  // no cabe entero: las líneas de alrededor
    const at = problems.map(p => p.line), last = Math.min(doc.lineCount - 1, Math.max(...at) + 40);
    range = new vscode.Range(Math.max(0, Math.min(...at) - 40), 0, last, doc.lineAt(last).text.length);
    if (doc.getText(range).length > budget()) return tooLong();
  }
  await change(doc, range, "corrige sólo estos problemas que señala el editor, con los mínimos cambios:\n" +
    problems.map(p => `- Línea ${p.line + 1}, «${doc.lineAt(Math.min(p.line, doc.lineCount - 1)).text.trim().slice(0, 200)}»: ${p.message}`).join("\n"));
}

const fixer = {
  provideCodeActions(doc, _range, {diagnostics}) {
    const ds = diagnostics.filter(d => d.severity <= vscode.DiagnosticSeverity.Warning), m = model();
    if (!ds.length || doc.uri.scheme === SCHEME) return [];
    const a = new vscode.CodeAction(`Corregir con Miolo (${(WHERE[m.where] || WHERE.cloud)[0]} ${m.name})`, vscode.CodeActionKind.QuickFix);
    a.diagnostics = ds;
    a.command = {command: "miolo.fixProblems", title: a.title, arguments: [doc.uri, ds.map(d => ({line: d.range.start.line, message: d.message}))]};
    return [a];
  },
};

/** Pide el cambio de esas líneas, o del archivo entero si no hay `range`, y lo propone. */
async function change(doc, range, what) {
  const before = doc.getText(), whole = !range;
  let question;
  if (whole) question = `Archivo ${pathOf(doc)}:\n${E.fence(before, doc.languageId)}\n\nCambio: ${what}`;
  else {
    const code = doc.getText(range), lines = before.split(/\r?\n/), c = E.around(lines, range.start.line, range.end.line, Math.min(12000, budget() - code.length));
    question = `Archivo ${pathOf(doc)}.\n` + (c.before.trim() ? `\nAntes del fragmento (sólo como contexto):\n${E.fence(c.before, doc.languageId)}\n` : "") +
      (c.after.trim() ? `\nDespués del fragmento (sólo como contexto):\n${E.fence(c.after, doc.languageId)}\n` : "") +
      `\nFragmento que debes cambiar:\n${E.fence(code, doc.languageId)}\n\nCambio: ${what}`;
  }
  try {
    const answer = await ask([{role: "system", content: whole ? E.EDIT_FILE : E.EDIT_SELECTION}, {role: "user", content: question}]);
    if (answer == null) return;
    const after = whole ? E.applyBlocks(before, E.blocksOf(answer))
      : splice(doc, before, range, E.codeOf(answer, doc.languageId === "markdown"));
    await propose(doc.uri, before, after);
  } catch (e) {
    vscode.window.showErrorMessage("Miolo: " + e.message);
  }
}

/** El texto del archivo con ese rango cambiado, con sus mismos finales de línea. */
function splice(doc, before, range, code) {
  code = code.replace(/\r?\n/g, doc.eol === vscode.EndOfLine.CRLF ? "\r\n" : "\n");
  return before.slice(0, doc.offsetAt(range.start)) + code + before.slice(doc.offsetAt(range.end));
}

/** Pregunta con un aviso que se puede cancelar. Devuelve el texto, o null si se cancela. */
async function ask(messages) {
  const conn = await connection(), m = model();
  return vscode.window.withProgress({location: vscode.ProgressLocation.Notification, title: `Miolo (${m.name})`, cancellable: true}, async (progress, token) => {
    const ac = new AbortController();
    token.onCancellationRequested(() => ac.abort());
    let n = 0, t = 0;
    const say = message => progress.report({message});
    say("preguntando…");
    try {
      const r = await api.chat(conn, {model: m.id, messages, temperature: 0.2}, {notice: say, thinking: () => say("pensando…"),
        text: s => { n += s.length; if (Date.now() - t > 300) { t = Date.now(); say(`escribiendo… ${n} caracteres`); } }}, ac.signal);
      if (r.cut) throw new Error("La respuesta ha llegado cortada: no se propone ningún cambio. Selecciona menos código o usa otro modelo.");
      return r.text;
    } catch (e) {
      if (ac.signal.aborted) return null;
      throw e;
    } finally {
      chat.updateLimits();
    }
  });
}

// ------------------------------------------------------------------ chat
const changes = new WeakMap();  // respuesta -> [{uri, before (null: archivo nuevo), after}], para deshacer. Sólo en memoria

const chat = {
  messages: [],     // {role, content (lo que se envía), text (lo que se ve), files, images, model, target, steps (lo que ha hecho en el proyecto), requests (peticiones gastadas), guide (instrucciones del proyecto que ha recibido)}
  attached: [],
  abort: null,
  review: null,     // {uri, text}: cambio que espera una decisión; en el chat salen los botones
  limits: null,     // {id, text, title, low}: lo que queda del cupo de ese modelo
  webviews: new Set(),  // dónde se ve: la barra lateral, la pestaña del editor o las dos
  from: null,       // desde cuál se ha preguntado
  picked: null,     // {id, key}: el último modelo que eligió ese automático
  secrets: new Set(), commands: new Set(),  // permisos dados en esta conversación

  /** ¿Puede usar el proyecto? Un consenso no: cada modelo pediría cosas distintas. */
  project() { return agent.available() && ctx.workspaceState.get("proyecto") !== false && !/consensus/.test(model().id); },

  /** ¿Puede ver ya el proyecto, sin preguntar? */
  cloudAllowed(m) { return m.where === "own" || m.where === "local" || !!ctx.workspaceState.get("nube"); },

  /** Permiso para que el proyecto salga a internet: se pide una vez en cada proyecto. */
  async allowCloud(m) {
    if (this.cloudAllowed(m)) return true;
    const ok = await vscode.window.showWarningMessage(`${m.name} está en internet. ¿Dejar que lea los archivos de este proyecto?`,
      {modal: true, detail: "Lo que lea saldrá de tus equipos. Para evitarlo, elige un modelo 🏠 o 💻. No se vuelve a preguntar en este proyecto."}, "Permitir") === "Permitir";
    if (ok) await ctx.workspaceState.update("nube", true);
    return ok;
  },

  post(type, data) { for (const w of this.webviews) w.postMessage({type, ...data}); },

  /** Devuelve la pregunta a la caja desde la que se envió. */
  restore(text) { (this.webviews.has(this.from) ? this.from : [...this.webviews][0])?.postMessage({type: "restore", text}); },

  /** Enseña el chat donde esté: en su pestaña, si la tiene, o en la barra lateral. */
  async show() {
    if (panel) panel.reveal();
    else await vscode.commands.executeCommand("miolo.chat.focus");
  },

  /** Abre el chat como una pestaña del editor. Es la misma conversación que en la barra lateral. */
  openEditor() {
    if (panel) return panel.reveal();
    this.resolvePanel(vscode.window.createWebviewPanel("miolo.panel", "Miolo", vscode.ViewColumn.Active, {retainContextWhenHidden: true}));
  },

  resolvePanel(p) {
    panel = p;
    p.iconPath = vscode.Uri.joinPath(ctx.extensionUri, "media", "icon.png");
    p.onDidDispose(() => { if (panel === p) panel = null; });
    this.connectView(p);
  },

  async refresh() {
    const m = model(), [icon, where] = WHERE[m.where] || WHERE.cloud;
    this.post("state", {connected: !!await connection(false), model: `${icon} ${m.name}`, where, limits: this.limits?.id === m.id ? this.limits : null, busy: !!this.abort, folder: agent.available(), project: this.project(), review: this.review?.text,
      attached: this.attached.map(a => a.thumb ? {thumb: a.thumb} : a.path + (a.lines ? ` (${a.lines})` : "")),
      messages: this.messages.map(({role, text, files, images, model, steps, requests, guide}, i) => ({role, text, files, requests, guide, undo: new Set(changes.get(this.messages[i])?.map(c => c.uri)).size, images: images?.map(i => i.thumb), model, steps}))});
  },

  /** Pregunta a Miolo cuánto queda del cupo. Si falla no se avisa: es sólo un dato más. */
  async updateLimits() {
    const m = model(), key = this.picked?.id === m.id ? this.picked.key : null, conn = await connection(false);
    const d = conn && await api.limits(conn, key || m.id, AbortSignal.timeout(10000)).catch(() => null);
    if (model().id !== m.id) return;  // mientras tanto se ha elegido otro
    this.limits = {id: m.id, ...L.describe(d, !!key && key !== m.id)};
    this.post("limits", {limits: this.limits});
  },

  save() { ctx.workspaceState.update("chat", I.stored(this.messages.slice(-40))); },

  async attach(wholeFile) {
    const a = await attachment(wholeFile);
    if (a && !this.attached.some(x => x.uri === a.uri && x.text === a.text)) this.attached.push(a);
    this.refresh();
    return a;
  },

  async mention(path) {
    const a = await mentioned(path);
    if (a && !this.attached.some(x => x.uri === a.uri && x.text === a.text)) this.attached.push(a);
    this.refresh();
  },

  /** Apunta un cambio aceptado, con el texto que ha quedado: al guardar, el editor puede haberle dado formato. */
  async record(answer, uri, before) {
    const after = (await vscode.workspace.openTextDocument(uri)).getText();
    changes.set(answer, [...(changes.get(answer) || []), {uri: uri.toString(), before, after}]);
  },

  /** Deshace los cambios que se aceptaron en esa respuesta. Los archivos que se han tocado después se quedan como están. */
  async undo(i) {
    const answer = this.messages[i], list = changes.get(answer);
    if (!list || this.abort) return;
    const ready = [], lost = [];
    for (const key of new Set(list.map(c => c.uri))) {
      const uri = vscode.Uri.parse(key), doc = await vscode.workspace.openTextDocument(uri).then(d => d, () => null);
      const text = doc?.getText(), before = P.unwind(text, list.filter(c => c.uri === key));
      (before === undefined ? lost : ready).push({uri, key, doc, text, before, name: vscode.workspace.asRelativePath(uri)});
    }
    const names = l => l.map(x => x.name).join(", "), kept = lost.length ? `No se tocan, porque han cambiado después: ${names(lost)}.` : "";
    if (!ready.length) return void vscode.window.showWarningMessage("Miolo: no se puede deshacer. " + kept);
    const back = ready.filter(x => x.before !== null), gone = ready.filter(x => x.before === null);
    const detail = [back.length && `Vuelven a como estaban: ${names(back)}.`, gone.length && `Se borran, porque los creó Miolo: ${names(gone)}.`, kept, "Lo que hayan hecho las órdenes no se deshace."];
    if (await vscode.window.showWarningMessage("¿Deshacer los cambios de esta respuesta?", {modal: true, detail: detail.filter(Boolean).join("\n")}, "Deshacer") !== "Deshacer") return;
    if (this.abort || ready.some(x => x.doc.getText() !== x.text)) return void vscode.window.showWarningMessage("Miolo: algo ha cambiado mientras tanto, así que no se ha deshecho nada. Prueba otra vez.");
    const we = new vscode.WorkspaceEdit(), save = back.filter(x => !x.doc.isDirty);
    for (const x of back) we.replace(x.uri, new vscode.Range(x.doc.positionAt(0), x.doc.positionAt(x.text.length)), x.before);
    if (back.length && !await vscode.workspace.applyEdit(we)) return void vscode.window.showErrorMessage("Miolo: no se pudieron deshacer los cambios.");
    for (const x of gone) {  // sin papelera, porque no todos los equipos la tienen: es justo el texto que escribió el modelo
      if (x.doc.isDirty || !await vscode.workspace.fs.delete(x.uri).then(() => true, () => false)) { lost.push(x); vscode.window.showWarningMessage(`Miolo: no se pudo borrar ${x.name}.`); }
    }
    for (const x of save) if (!await x.doc.save()) vscode.window.showWarningMessage(`Miolo: ${x.name} ha vuelto a como estaba, pero no se pudo guardar.`);
    changes.set(answer, list.filter(c => lost.some(x => x.key === c.uri)));
    const undone = ready.filter(x => !lost.includes(x));
    if (undone.length) (answer.steps = answer.steps || []).push(`↶ La persona ha deshecho los cambios de ${names(undone)}`);
    this.save();
    this.refresh();
  },

  /** Pregunta y, si el modelo usa herramientas, las hace y le devuelve el resultado hasta que termina. Devuelve un aviso o nada. */
  async answer(conn, m, answer, tools, signal) {
    const messages = [{role: "system", content: E.SYSTEM + (tools ? agent.system() : "")}];
    let steps = "";
    for (const x of this.messages.slice(0, -1)) {  // lo que hizo antes va con la pregunta: en su respuesta, el modelo lo imitaría sin hacerlo
      const text = (x.role === "user" && steps ? `(En la respuesta anterior hiciste esto:\n${steps})\n\n` : "") + (x.content || (x.images ? "" : "(Sin texto.)"));
      messages.push({role: x.role, content: I.content(text, x.images)});
      if (x.role === "assistant") steps = (x.steps || []).join("\n");
    }
    const act = tools && agent.session({model: m, budget: budget(), secrets: this.secrets, commands: this.commands, signal, column: beside,
      allowCloud: () => this.allowCloud(m),
      propose: async (uri, before, after) => {
        const ok = await propose(uri, before, after, signal);
        if (ok) await this.record(answer, uri, before);
        return ok;
      },
      step: t => { answer.steps.push(t); this.post("step", {text: t}); }});
    let guide = !tools;
    const on = {notice: t => this.post("notice", {text: t}), thinking: () => this.post("notice", {text: "Pensando…"}),
      text: t => { answer.text += t; this.post("chunk", {text: t}); }};
    let id = m.id;
    for (let n = 0; ; n++) {
      let r;
      if (!guide && this.cloudAllowed(m)) {  // si aún falta el permiso, en cuanto se dé
        guide = true;
        const g = await agent.instructions(Math.min(16000, Math.round(budget() / 4))).catch(() => null);
        if (g) { messages[0].content += g.text; answer.guide = g.names.join(", "); }
      }
      const q = {messages, tools: tools ? agent.tools() : undefined};
      answer.requests = n + 1;
      try {
        r = await api.chat(conn, {...q, model: id}, on, signal);
      } catch (e) {
        if (signal.aborted) throw e;
        if (id === m.id) throw tools && !n && [400, 404, 422, 500, 501].includes(e.code) ? new Error(e.message + " Puede que este modelo no admita herramientas: elige otro o desmarca «Proyecto».") : e;
        id = m.id;  // el que había elegido el automático ya no responde: que elija otro
        r = await api.chat(conn, {...q, model: id}, on, signal);
      }
      if (r.key) this.picked = {id: m.id, key: r.key};
      if (r.model) answer.model = `${m.name}: ${r.model}`;
      if (!r.calls.length || !tools) return r.cut ? "La respuesta ha llegado cortada." : answer.text ? "" : "El modelo ha terminado sin escribir una respuesta.";
      if (n + 1 >= agent.STEPS) return `Me he parado tras ${agent.STEPS} pasos. Escribe «sigue» para continuar.`;
      if (r.key) id = r.key;  // un automático no cambia de modelo a mitad de la tarea
      messages.push({role: "assistant", content: r.text, tool_calls: r.calls});
      for (const c of r.calls) {
        const content = await act(c);
        if (signal.aborted) return "";
        messages.push({role: "tool", tool_call_id: c.id, content});
      }
      P.trim(messages, budget());
      if (answer.text && !answer.text.endsWith("\n\n")) on.text("\n\n");
    }
  },

  async send(text, project = this.project()) {
    text = text.trim();
    const images = this.attached.filter(a => a.thumb);
    if (!text && !images.length || this.abort) return;
    const ac = this.abort = new AbortController();
    const conn = await connection();
    if (!conn) { this.abort = null; this.restore(text); return this.refresh(); }
    const all = this.attached, files = all.filter(a => !a.thumb), m = model();
    if (images.length && (await api.models(conn, ac.signal).catch(() => [])).find(x => x.id === m.id)?.vision === false) {
      this.abort = null;
      this.restore(text);
      await this.refresh();
      return this.post("error", {text: `${m.name} no ve imágenes: elige otro modelo o quita la imagen.`});
    }
    const q = {role: "user", text, when: Date.now(), ...(images.length && {images}), files: files.map(a => a.path + (a.lines ? ` (${a.lines})` : "")),
      content: [...files.map(attachmentText), text].join("\n\n")};
    const last = files[files.length - 1];
    const answer = {role: "assistant", text: "", content: "", model: m.name, steps: [], target: last && {uri: last.uri, text: last.text}};
    this.attached = [];
    this.messages.push(q, answer);
    await this.refresh();
    let error;
    try {
      error = await this.answer(conn, m, answer, project, ac.signal);
    } catch (e) {
      if (!ac.signal.aborted) error = e.message;
    }
    if (this.messages[this.messages.length - 1] === answer) {  // si no, se ha empezado otra conversación
      answer.content = answer.text = answer.text.trimEnd();
      if (!answer.text && !answer.steps.length) {  // sin respuesta: la pregunta vuelve a la caja
        this.messages.splice(-2);
        this.attached = all;
        this.restore(text);
      }
      this.abort = null;
      this.save();
      await this.refresh();
      if (error) this.post("error", {text: error});
    }
    this.updateLimits();
    if (m.where === "cloud") setTimeout(() => this.updateLimits(), 7000);  // OpenRouter tarda unos segundos en contarla
  },

  stop() { this.abort?.abort(); },

  /** Guarda la conversación actual en el historial y abre otra: vacía o una de las anteriores. */
  async change(messages = []) {
    const old = this.messages, last = old[old.length - 1];
    this.stop();
    if (this.abort && last) last.content = last.text = last.text.trimEnd();  // respuesta a medias
    this.abort = null; this.messages = messages; this.attached = [];
    this.secrets.clear(); this.commands.clear();
    await ctx.workspaceState.update("historial", H.add(this.without(messages), I.stored(old.slice(-40))));
    this.save();
    this.refresh();
  },

  /** El historial sin esa conversación. Se compara la fecha: VS Code devuelve copias. */
  without(messages) { return (ctx.workspaceState.get("historial") || []).filter(x => H.when(x) !== H.when(messages) || !messages.length); },

  /** Lista de conversaciones anteriores, para abrirlas o borrarlas. */
  history() {
    const list = () => ctx.workspaceState.get("historial") || [];
    if (!list().length) return void vscode.window.showInformationMessage("Miolo: no hay conversaciones anteriores en esta carpeta.");
    const pick = vscode.window.createQuickPick(), trash = {iconPath: new vscode.ThemeIcon("trash"), tooltip: "Borrar"};
    const fill = () => {
      pick.items = list().map(messages => ({label: H.title(messages), messages, buttons: [trash],
        description: H.when(messages) ? new Date(H.when(messages)).toLocaleString("es", {day: "numeric", month: "short", hour: "numeric", minute: "2-digit"}) : ""}));
    };
    pick.title = "Conversaciones anteriores";
    pick.placeholder = "Elige una para seguir con ella";
    pick.onDidTriggerItemButton(async ({item}) => {
      await ctx.workspaceState.update("historial", this.without(item.messages));
      if (list().length) fill(); else pick.hide();
    });
    pick.onDidAccept(async () => {
      const it = pick.selectedItems[0];
      pick.hide();
      if (!it) return;
      await this.change(it.messages);
      await this.show();
    });
    pick.onDidHide(() => pick.dispose());
    fill();
    pick.show();
  },

  async insert(code) {
    let ed = editor();
    if (ed && !vscode.window.visibleTextEditors.includes(ed)) ed = await vscode.window.showTextDocument(ed.document, {viewColumn: beside(), selection: ed.selection});  // lo tapa el chat
    if (ed) ed.edit(b => b.insert(ed.selection.active, code)).then(() => vscode.window.showTextDocument(ed.document, ed.viewColumn));
  },

  /** Propone cambiar por ese código lo que esté seleccionado o, si no hay nada, lo que se adjuntó a la pregunta. */
  async apply(code, i) {
    const ed = textEditor(), t = this.messages[i]?.target;
    if (ed && !ed.selection.isEmpty)
      return propose(ed.document.uri, ed.document.getText(), splice(ed.document, ed.document.getText(), ed.selection, code));
    if (t) {
      const doc = await vscode.workspace.openTextDocument(vscode.Uri.parse(t.uri)), before = doc.getText(), at = before.indexOf(t.text);
      if (at >= 0 && before.indexOf(t.text, at + 1) < 0) {
        const end = t.text.match(/\r?\n$/)?.[0] || "";
        return propose(doc.uri, before, splice(doc, before, new vscode.Range(doc.positionAt(at), doc.positionAt(at + t.text.length)), code.replace(/\r?\n$/, "") + end));
      }
    }
    vscode.window.showInformationMessage("Miolo: selecciona en el editor el código que hay que cambiar y pulsa otra vez «Aplicar…».");
  },

  resolveWebviewView(v) { this.connectView(v); },

  /** Pone el chat en esa vista, de la barra lateral o de una pestaña. */
  connectView(v) {
    const media = vscode.Uri.joinPath(ctx.extensionUri, "media"), nonce = crypto.randomBytes(16).toString("hex"), w = v.webview;
    w.options = {enableScripts: true, localResourceRoots: [media]};
    w.onDidReceiveMessage(async m => {
      try {
        if (m.type === "ready") { await this.refresh(); this.updateLimits(); }
        else if (m.type === "send") { this.from = w; await this.send(String(m.text)); }
        else if (m.type === "stop") this.stop();
        else if (m.type === "attach") await this.attach(m.file);
        else if (m.type === "image") {
          if (!I.valid(m)) throw new Error("no se ha podido usar esa imagen.");
          if (this.attached.filter(a => a.thumb).length >= I.MAX) throw new Error(`caben ${I.MAX} imágenes por pregunta.`);
          this.attached.push({url: m.url, thumb: m.thumb});
          this.refresh();
        } else if (m.type === "find") {
          const files = agent.available() ? await agent.find(String(m.query)) : [];
          w.postMessage({type: "found", n: m.n, files});
        } else if (m.type === "mention") await this.mention(String(m.path));
        else if (m.type === "undo") await this.undo(m.i);
        else if (m.type === "detach") { this.attached.splice(m.i, 1); this.refresh(); }
        else if (m.type === "project") { await ctx.workspaceState.update("proyecto", !!m.on); this.refresh(); }
        else if (m.type === "folder") await vscode.commands.executeCommand("vscode.openFolder");
        else if (m.type === "decide") { if (this.review) await resolve(this.review.uri, !!m.ok); }
        else if (m.type === "model") await pickModel();
        else if (m.type === "connect") await connect();
        else if (m.type === "insert") this.insert(String(m.code));
        else if (m.type === "apply") await this.apply(String(m.code), m.i);
      } catch (e) { vscode.window.showErrorMessage("Miolo: " + e.message); }
    });
    this.webviews.add(w);
    v.onDidDispose(() => this.webviews.delete(w));
    const src = f => w.asWebviewUri(vscode.Uri.joinPath(media, f));
    w.html = `<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src ${w.cspSource}; script-src 'nonce-${nonce}'">
<meta name="viewport" content="width=device-width"><link rel="stylesheet" href="${src("chat.css")}"></head><body>
<main id="log" aria-live="polite"></main>
<form id="form"><ul id="found" role="listbox" aria-label="Archivos" hidden></ul><div id="chips"></div>
<textarea id="q" rows="3" placeholder="Pregunta, cita un archivo con @ o pega una imagen… (Mayús+Intro cambia de línea)" aria-label="Pregunta" aria-controls="found"></textarea>
<div class="bar"><button type="button" id="addSel" title="Adjuntar lo seleccionado o, si no hay nada, el archivo abierto">+ Selección</button><button type="button" id="addFile" title="Adjuntar el archivo abierto entero">+ Archivo</button><label id="projBox" title="Dejar que el modelo busque y lea en la carpeta abierta, y que proponga cambios y órdenes" hidden><input type="checkbox" id="proj">Proyecto</label><button type="button" id="openFolder" title="Para que el modelo trabaje con tu proyecto, abre su carpeta" hidden>Abrir carpeta…</button><button type="submit" id="go" class="primary">Enviar</button></div>
<button type="button" id="model" class="link" title="Cambiar de modelo"></button><div id="limits" hidden></div></form>
<script nonce="${nonce}" src="${src("chat.js")}"></script></body></html>`;
  },
};

/** Órdenes del menú: adjuntan el código y hacen la pregunta. */
const quick = question => async () => {
  if (!await connection()) return;
  if (chat.abort) return void vscode.window.showInformationMessage("Miolo: espera a que termine la respuesta en curso.");
  const a = await attachment();
  if (!a) return;
  await chat.show();
  if (question) chat.attached = [a];
  else if (!chat.attached.some(x => x.uri === a.uri && x.text === a.text)) chat.attached.push(a);
  if (question) return chat.send(question, false);
  await chat.refresh();
  if (panel) panel.webview.postMessage({type: "focus"}); else chat.post("focus");
};

function activate(context) {
  ctx = context;
  chat.messages = ctx.workspaceState.get("chat") || [];
  const used = ed => { if (ed?.viewColumn && ed.document.uri.scheme !== SCHEME) lastEditor = ed; };
  used(vscode.window.activeTextEditor);
  const cmd = (id, fn) => vscode.commands.registerCommand("miolo." + id, fn);
  ctx.subscriptions.push(
    vscode.window.registerWebviewViewProvider("miolo.chat", chat, {webviewOptions: {retainContextWhenHidden: true}}),
    vscode.window.registerWebviewPanelSerializer("miolo.panel", {deserializeWebviewPanel: async p => chat.resolvePanel(p)}),  // al volver a abrir VS Code
    vscode.window.onDidChangeActiveTextEditor(used),
    vscode.workspace.registerTextDocumentContentProvider(SCHEME, {provideTextDocumentContent: uri => proposals.get(uri.toString())?.after ?? ""}),
    vscode.workspace.onDidChangeWorkspaceFolders(() => chat.refresh()),
    vscode.window.tabGroups.onDidChangeTabs(e => e.closed.forEach(t => { if (t.input instanceof vscode.TabInputTextDiff) discard(t.input.modified.toString()); })),
    cmd("connect", connect),
    cmd("disconnect", async () => { await ctx.secrets.delete("conexion"); chat.refresh(); }),
    cmd("model", pickModel),
    cmd("newChat", () => chat.change()),
    cmd("history", () => chat.history()),
    cmd("openEditor", () => chat.openEditor()),
    cmd("ask", quick()),
    cmd("explain", quick("Explica qué hace este código y lo que no sea evidente.")),
    cmd("fix", quick("Busca errores en este código. Explica cada uno en una línea y devuelve el código corregido completo en un solo bloque. Si no hay ninguno, dilo.")),
    cmd("tests", quick("Escribe pruebas para este código con la biblioteca de pruebas habitual de su lenguaje. Cubre los casos límite.")),
    cmd("edit", () => edit()),
    cmd("fixProblems", fixProblems),
    vscode.languages.registerCodeActionsProvider("*", fixer, {providedCodeActionKinds: [vscode.CodeActionKind.QuickFix]}),
    cmd("accept", uri => resolve(uri instanceof vscode.Uri && uri.scheme === SCHEME ? uri : null, true)),
    cmd("reject", uri => resolve(uri instanceof vscode.Uri && uri.scheme === SCHEME ? uri : null, false)));
  return {chat, proposals, setConnection: ctx.extensionMode === vscode.ExtensionMode.Test ? c => ctx.secrets.store("conexion", JSON.stringify(c)) : undefined};
}

module.exports = {activate, deactivate() { chat.stop(); }};
