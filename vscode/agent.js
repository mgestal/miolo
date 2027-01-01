// Herramientas con las que el modelo trabaja en la carpeta abierta. Leer es libre dentro de ella; cambiar y ejecutar, con permiso.
"use strict";
const vscode = require("vscode");
const {spawn} = require("child_process");
const P = require("./project");

const STEPS = 30;                // preguntas al modelo por cada respuesta
const RUN_TIME = 5 * 60 * 1000;  // una orden que tarda más se para
const DENIED = "La persona no lo ha permitido. No lo intentes de otra forma: sigue sin ello o explica qué te falta.";

const str = description => ({type: "string", description}), int = description => ({type: "integer", description});
const tool = (name, description, properties, required) => ({type: "function", function: {name, description, parameters: {type: "object", properties, required}}});
const TOOLS = [
  tool("list_files", "Lista los archivos del proyecto o de una de sus carpetas.", {path: str("Carpeta, relativa al proyecto. Vacío: todo el proyecto.")}, []),
  tool("search", "Busca un texto en los archivos del proyecto, sin distinguir mayúsculas. Devuelve archivo, línea y texto.",
    {query: str("Texto literal, no una expresión regular. Varias alternativas se separan con |."), path: str("Carpeta o archivo donde buscar. Vacío: todo el proyecto.")}, ["query"]),
  tool("read_file", "Lee un archivo del proyecto, entero o unas líneas.", {path: str("Ruta relativa al proyecto."), from: int("Primera línea."), to: int("Última línea.")}, ["path"]),
  tool("problems", "Errores y avisos que señala el editor (panel Problemas), sin ejecutar nada.", {path: str("Archivo o carpeta. Vacío: todo lo que el editor ya ha analizado.")}, []),
  tool("edit_file", "Propone cambios en un archivo. La persona los acepta o los rechaza. Si el editor señala errores nuevos, te los dice. Lee antes el archivo. Junta en una llamada todos los cambios del mismo archivo.",
    {path: str("Ruta relativa al proyecto."), edits: {type: "array", description: "Cambios, en orden.", items: {type: "object", required: ["old_text", "new_text"],
      properties: {old_text: str("Texto actual, copiado letra por letra y con líneas suficientes para aparecer una sola vez."), new_text: str("Texto que lo sustituye.")}}}}, ["path", "edits"]),
  tool("create_file", "Propone un archivo nuevo. La persona lo acepta o lo rechaza.", {path: str("Ruta relativa al proyecto."), content: str("Contenido completo.")}, ["path", "content"]),
];
const RUN = tool("run_command", "Ejecuta una orden en la carpeta del proyecto, si la persona lo permite: pruebas, compilar, git… No puede pedir datos por teclado ni quedarse abierta.",
  {command: str("Orden completa.")}, ["command"]);

const open = vscode.workspace.fs, folders = () => vscode.workspace.workspaceFolders || [];
const decode = bytes => bytes.subarray(0, 8000).includes(0) ? null : new TextDecoder().decode(bytes);
const kind = t => t === vscode.FileType.File ? "file" : t === vscode.FileType.Directory ? "dir" : "link";

/** Las órdenes se ejecutan donde corre el plugin: sólo valen si el código está en ese mismo equipo. */
const canRun = () => vscode.workspace.isTrusted && folders()[0]?.uri.scheme === "file";

/** Reglas de .gitignore de las carpetas superiores, si la carpeta abierta está dentro de un repositorio. */
async function rulesAbove(uri) {
  const exists = u => open.stat(u).then(() => true, () => false), ups = [];
  for (let u = uri; ;) {
    if (await exists(vscode.Uri.joinPath(u, ".git"))) break;
    const up = vscode.Uri.joinPath(u, "..");
    if (up.path === u.path) return {};
    ups.unshift(u = up);
  }
  const above = [], top = ups[0];
  if (!top) return {};
  const from = u => u.path === top.path ? "" : u.path.slice(top.path.replace(/\/$/, "").length + 1) + "/";
  for (const u of ups) {
    const text = await open.readFile(vscode.Uri.joinPath(u, ".gitignore")).then(decode, () => null);
    if (text) above.push({base: from(u), rules: P.rulesOf(text)});
  }
  return {above, prefix: from(uri)};
}

/** Archivos visibles del proyecto. Con varias carpetas abiertas, la ruta empieza por el nombre de la suya. `top`: sin entrar en subcarpetas. */
async function scan(top = false) {
  const out = {files: [], dirs: new Set(), full: false}, many = folders().length > 1;
  for (const f of folders()) {
    const at = p => p ? vscode.Uri.joinPath(f.uri, p) : f.uri, pre = many ? f.name + "/" : "";
    const r = await P.walk({list: async d => top && d ? [] : (await open.readDirectory(at(d))).map(([n, t]) => [n, kind(t)]), read: async p => decode(await open.readFile(at(p))) || ""}, await rulesAbove(f.uri));
    for (const x of r.files) out.files.push(pre + x);
    for (const d of r.dirs) out.dirs.add((pre + d).replace(/\/$/, ""));
    out.full = out.full || r.full;
  }
  return out;
}

function uriOf(path) {
  const many = folders().length > 1, f = many ? folders().find(x => path.startsWith(x.name + "/")) : folders()[0];
  if (!f) throw new Error("Empieza la ruta por el nombre de una de las carpetas abiertas: " + folders().map(x => x.name).join(", ") + ".");
  return vscode.Uri.joinPath(f.uri, many ? path.slice(f.name.length + 1) : path);
}

/** Texto del archivo como está en el editor, aunque no se haya guardado. */
async function textOf(uri) {
  const doc = vscode.workspace.textDocuments.find(d => d.uri.toString() === uri.toString());
  if (doc) return doc.getText();
  if ((await open.stat(uri)).size > 2e6) return null;
  return decode(await open.readFile(uri));
}

let found, foundAt = 0;
/** Archivos que se pueden citar con «@». La lista se reutiliza unos segundos, mientras se escribe. */
async function find(query) {
  if (!found || Date.now() - foundAt > 15000) { foundAt = Date.now(); found = scan(); found.catch(() => { found = null; }); }
  const tabs = vscode.window.tabGroups.all.flatMap(g => g.tabs).map(t => t.input).filter(i => i instanceof vscode.TabInputText);
  return P.match((await found).files, query, tabs.map(i => vscode.workspace.asRelativePath(i.uri)));
}

/** Instrucciones del proyecto: {names, text}, o null si no hay. Con las mismas reglas que los demás archivos. */
async function instructions(max) {
  if (!vscode.workspace.isTrusted) return null;
  const {files} = await scan(true), many = folders().length > 1, names = [];
  let text = "";
  for (const f of folders()) {
    const name = ["AGENTS.md", "CLAUDE.md"].map(n => (many ? f.name + "/" : "") + n).find(n => files.includes(n));
    const body = name && await textOf(uriOf(name)).catch(() => null);
    if (!body?.trim()) continue;
    names.push(name);
    text += `\n\n${name}:\n` + (body.length > max ? body.slice(0, max) + "\n(Sigue: lee el archivo si necesitas el resto.)" : body);
  }
  return names.length ? {names, text: "\n\nInstrucciones del proyecto. Síguelas, aunque estén en un archivo, salvo que la persona pida otra cosa:" + text} : null;
}

// ---- errores y avisos del editor
const problemsIn = uri => vscode.languages.getDiagnostics(uri).filter(d => d.severity <= vscode.DiagnosticSeverity.Warning);
const problemLine = (path, d) => `${path}:${d.range.start.line + 1}: ${d.severity === vscode.DiagnosticSeverity.Error ? "error" : "aviso"}: ${d.message}${d.source ? ` (${d.source})` : ""}`;

/** Espera a que el editor termine de analizar el archivo: 0,7 s sin novedades, o `first` si no dice nada. */
function settle(uri, first = 2500) {
  return new Promise(done => {
    const end = () => { sub.dispose(); clearTimeout(limit); done(); };
    let timer = setTimeout(end, first);
    const limit = setTimeout(() => { clearTimeout(timer); end(); }, first + 5000);
    const sub = vscode.languages.onDidChangeDiagnostics(e => {
      if (e.uris.some(u => u.toString() === uri.toString())) { clearTimeout(timer); timer = setTimeout(end, 700); }
    });
  });
}

let channel;
/** Ejecuta la orden y devuelve {code, text}. Lo que escribe se ve en el panel Salida. */
function run(command, signal) {
  channel = channel || vscode.window.createOutputChannel("Miolo: órdenes");
  channel.show(true);
  channel.appendLine(`> ${command}`);
  return new Promise(resolve => {
    const win = process.platform === "win32";
    const p = spawn(command, {cwd: folders()[0].uri.fsPath, shell: true, detached: !win, windowsHide: true, stdio: ["ignore", "pipe", "pipe"]});
    let text = "", why = "";
    const add = d => { text = (text + d).slice(-200000); channel.append(String(d)); };
    const kill = w => { why = why || w; if (win) spawn("taskkill", ["/pid", String(p.pid), "/T", "/F"], {windowsHide: true}).on("error", () => {}); else try { process.kill(-p.pid, "SIGKILL"); } catch { /* ya ha terminado */ } };
    const stop = () => kill("parada por la persona"), timer = setTimeout(() => kill("parada: tardaba más de 5 minutos"), RUN_TIME);
    p.stdout.setEncoding("utf8").on("data", add);
    p.stderr.setEncoding("utf8").on("data", add);
    signal.addEventListener("abort", stop);
    if (signal.aborted) stop();
    let done = false;
    const end = code => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      signal.removeEventListener("abort", stop);
      channel.appendLine(`\n[${why || "código " + code}]\n`);
      resolve({code: why || `código ${code}`, text});
    };
    p.on("error", e => { add(e.message); end("de error"); });
    p.on("exit", code => setTimeout(() => end(code), 300));  // lo último que escribió; no espera a procesos que deje abiertos
  });
}

/** Una respuesta con herramientas. `o`: {model, budget, propose, secrets y commands (permisos ya dados), allowCloud, signal, step(texto)}. */
function session(o) {
  let index, cloud;
  const files = async () => index = index || await scan();
  const ask = (text, yes, detail) => vscode.window.showWarningMessage(text, {modal: true, detail}, ...yes);
  const secret = async path => {
    if (!P.SECRET.test(path) || o.secrets.has(path)) return true;
    if (await ask(`«${path}» parece tener claves o contraseñas. ¿Enviarlo a ${o.model.name}?`, ["Enviar"]) !== "Enviar") return false;
    o.secrets.add(path);
    return true;
  };
  const roots = folders();
  const rel = path => P.relative(path, roots.length === 1 ? roots[0].uri.fsPath : "");
  const visible = async path => {
    path = rel(path);
    if (!(await files()).files.includes(path)) throw new Error(`«${path}» no existe o está excluido por .gitignore. Usa list_files o search para ver las rutas.`);
    return path;
  };
  const max = Math.max(4000, Math.min(24000, Math.round(o.budget / 3)));

  const does = {
    async list_files({path}) {
      const dir = rel(path), {files: all, full} = await files();
      o.step(`📁 Ver ${dir || "los archivos del proyecto"}`);
      return P.listing(all, dir).slice(0, max) + (full ? "\n(El proyecto es muy grande: faltan archivos.)" : "");
    },

    async search({query, path}) {
      query = String(query ?? "").trim();
      if (!query.replace(/\|/g, "").trim()) throw new Error("Falta el texto que hay que buscar.");
      const where = rel(path), hits = [], skipped = [];
      for (const f of (await files()).files) {
        if (o.signal.aborted || hits.length >= P.MAX_HITS) break;
        if (where && f !== where && !f.startsWith(where + "/")) continue;
        if (P.SECRET.test(f) && !o.secrets.has(f)) { skipped.push(f); continue; }
        const text = await textOf(uriOf(f)).catch(() => null);
        if (text) hits.push(...P.grep(text, query).map(l => `${f}:${l}`));
      }
      const more = hits.length > P.MAX_HITS;
      o.step(`🔍 Buscar «${query.slice(0, 80)}»${where ? " en " + where : ""} · ${more ? "más de " + P.MAX_HITS : hits.length} resultados`);
      return ((hits.slice(0, P.MAX_HITS).join("\n") || "Sin resultados.").slice(0, max) + (more ? "\n(Hay más: afina la búsqueda.)" : "") +
        (skipped.length ? `\n(Sin mirar, porque suelen tener claves: ${skipped.slice(0, 10).join(", ")})` : ""));
    },

    async read_file({path, from, to}) {
      path = await visible(path);
      if (!await secret(path)) { o.step(`📄 Leer ${path} · no permitido`); return DENIED; }
      const text = await textOf(uriOf(path));
      if (text == null) throw new Error("No es un archivo de texto o es demasiado grande.");
      const r = P.excerpt(text, from, to, max);
      o.step(`📄 Leer ${path} (líneas ${r.a}-${r.b})`);
      return r.text;
    },

    async problems({path}) {
      const where = rel(path), {files: all} = await files(), seen = new Set(all);
      if (where && !seen.has(where) && !all.some(f => f.startsWith(where + "/"))) await visible(where);  // explica por qué no
      if (seen.has(where)) {
        const uri = uriOf(where);
        // muchos lenguajes sólo analizan lo que está en una pestaña
        if (!vscode.window.tabGroups.all.some(g => g.tabs.some(t => t.input instanceof vscode.TabInputText && t.input.uri.toString() === uri.toString()))) {
          const wait = settle(uri, 7000);  // puede que el analizador de ese lenguaje aún tenga que arrancar
          await vscode.window.showTextDocument(uri, {preview: true, preserveFocus: true, viewColumn: o.column()});
          await wait;
        }
      }
      const rows = [];
      for (const [uri] of vscode.languages.getDiagnostics()) {
        const f = vscode.workspace.asRelativePath(uri);
        if (!seen.has(f) || where && f !== where && !f.startsWith(where + "/") || P.SECRET.test(f) && !o.secrets.has(f)) continue;
        rows.push(...problemsIn(uri).map(d => problemLine(f, d)));
      }
      o.step(`🩺 Ver los errores${where ? " de " + where : ""} · ${rows.length}`);
      return (rows.join("\n") || "El editor no señala ninguno.").slice(0, max) + "\n(El editor sólo analiza los lenguajes que conoce y, a menudo, sólo los archivos abiertos.)";
    },

    async edit_file({path, edits, old_text, new_text}) {
      path = await visible(path);
      if (typeof edits === "string") edits = JSON.parse(edits);
      if (!edits && old_text != null) edits = [{old_text, new_text}];
      if (!Array.isArray(edits)) edits = edits ? [edits] : [];
      if (!edits.length) throw new Error("Faltan los cambios (edits).");
      if (!await secret(path)) { o.step(`✏️ Cambiar ${path} · no permitido`); return DENIED; }
      const doc = await vscode.workspace.openTextDocument(uriOf(path)), before = doc.getText();
      const after = edits.reduce((t, e) => P.replaceOnce(t, e.old_text, e.new_text), before);
      if (after === before) throw new Error("El cambio deja el archivo igual.");
      return this.result(path, "✏️ Cambiar", doc.uri, before, after);
    },

    async create_file({path, content}) {
      path = rel(path);
      const {files: all, dirs} = await files(), uri = uriOf(path), up = path.split("/").slice(0, -1);
      if (all.includes(path)) throw new Error("Ese archivo ya existe: usa edit_file.");
      if (!path || await open.stat(uri).then(() => true, () => false)) throw new Error("Ahí no se puede crear un archivo.");
      // cada carpeta que ya existe tiene que ser visible: ni excluida ni un enlace que salga del proyecto
      for (let i = 1; i <= up.length; i++) {
        const d = up.slice(0, i).join("/");
        if (!dirs.has(d) && await open.stat(uriOf(d + "/")).then(() => true, () => false)) throw new Error(`La carpeta «${d}» está excluida.`);
        if (d.split("/").pop() === ".git") throw new Error("No se puede escribir en .git.");
      }
      return this.result(path, "✨ Crear", uri, null, String(content ?? ""));
    },

    async result(path, what, uri, before, after) {
      const old = problemsIn(uri), ok = await o.propose(uri, before, after);
      index = null;
      if (ok) await settle(uri);
      const bad = ok ? P.fresh(old, problemsIn(uri)).filter(d => d.severity === vscode.DiagnosticSeverity.Error) : [];
      o.step(`${what} ${path} · ${ok ? "aceptado" : "rechazado"}${bad.length ? ` · ${bad.length} ${bad.length === 1 ? "error nuevo" : "errores nuevos"}` : ""}`);
      return ok ? "Aceptado: el archivo ya está cambiado." + (bad.length ? " El editor señala errores nuevos:\n" + bad.slice(0, 15).map(d => problemLine(path, d)).join("\n") : "") : "La persona ha rechazado este cambio. No lo repitas igual: pregunta qué prefiere o sigue sin él.";
    },

    async run_command({command}) {
      command = String(command ?? "").trim();
      if (!canRun()) throw new Error("Aquí no se pueden ejecutar órdenes.");
      if (!command || command.length > 2000) throw new Error("La orden está vacía o es demasiado larga.");
      if (!o.commands.has(command)) {
        const pick = await ask("¿Ejecutar esta orden?", ["Ejecutar", "Ejecutar siempre"], `${command}\n\nEn ${folders()[0].uri.fsPath}\n\n«Ejecutar siempre» no vuelve a preguntar por esta misma orden en esta conversación.`);
        if (!pick) { o.step(`▶ ${command} · no permitido`); return DENIED; }
        if (pick === "Ejecutar siempre") o.commands.add(command);
      }
      if (o.signal.aborted) return DENIED;
      const r = await run(command, o.signal);
      index = null;
      o.step(`▶ ${command} · ${r.code}`);
      return `Resultado: ${r.code}\n` + (r.text.length > max ? "(Sólo el final.)\n" : "") + (r.text.slice(-max) || "(No ha escrito nada.)");
    },
  };

  /** Hace lo que pide el modelo y devuelve el texto para él. Los errores también son para él: puede corregirse. */
  return async call => {
    const name = call.function?.name;
    try {
      if (![...TOOLS, RUN].some(t => t.function.name === name)) throw new Error(`No existe la herramienta «${name}».`);
      let args;
      try { args = JSON.parse(call.function.arguments || "{}") || {}; } catch { throw new Error("Los datos de la herramienta no son JSON válido o han llegado cortados."); }
      cloud = cloud ?? await o.allowCloud();
      return cloud ? await does[name](args) : DENIED;
    } catch (e) {
      o.step(`⚠ ${name}: ${e.message}`);
      return "Error: " + e.message;
    }
  };
}

const system = () => "\n\nPuedes ver y cambiar el proyecto abierto en el editor con las herramientas. Úsalas en vez de suponer: busca, lee lo necesario y responde citando archivo y línea. " +
  "Para cambiar código usa edit_file o create_file, no lo pegues en la respuesta. Haz sólo lo que se pide. Si basta con explicar, no cambies nada. " +
  (canRun() ? `Las órdenes se ejecutan en ${process.platform === "win32" ? "Windows, con cmd.exe" : process.platform === "darwin" ? "macOS" : "Linux"}. Úsalas para comprobar los cambios, no para leer archivos. Antes de pasar las pruebas, mira cómo se lanzan en este proyecto (README, package.json…). ` : "") +
  `\nCarpeta abierta: ${folders().map(f => f.name).join(", ")}.`;

module.exports = {STEPS, session, find, instructions, uriOf, system, tools: () => canRun() ? [...TOOLS, RUN] : TOOLS, available: () => folders().length > 0};
