// Qué archivos del proyecto puede ver el modelo y cómo se le enseñan. Sin nada de VS Code: se prueba con node.
"use strict";
const {SECRET, applyBlocks} = require("./edits");

const ALWAYS = new Set([".git", "node_modules", "__pycache__", ".venv"]);  // no se miran aunque falten en .gitignore
const MAX_FILES = 20000, MAX_LIST = 200, MAX_HITS = 80;

/** Reglas de un .gitignore: [{re, no, dir}]. Gana la última que coincide. */
function rulesOf(text) {
  const out = [];
  for (let p of text.split(/\r?\n/)) {
    p = p.replace(/((?:^|[^\\])(?:\\\\)*)[ \t]+$/, "$1");
    if (!p || p[0] === "#") continue;
    const no = p[0] === "!";
    if (no) p = p.slice(1);
    const dir = p.endsWith("/");
    if (dir) p = p.slice(0, -1);
    const anchored = p.includes("/");
    p = p.replace(/^\//, "");
    if (!p) continue;
    let re = anchored ? "" : "(?:.*/)?";
    for (let i = 0; i < p.length; i++) {
      const c = p[i], cls = c === "[" && p.slice(i).match(/^\[([!^]?)(\]?[^\]]*)\]/);
      if (p.startsWith("**/", i) && (!i || p[i - 1] === "/")) { re += "(?:.*/)?"; i += 2; }
      else if (p.slice(i) === "**" && p[i - 1] === "/") { re += ".+"; i++; }
      else if (c === "*") { while (p[i + 1] === "*") i++; re += "[^/]*"; }
      else if (c === "?") re += "[^/]";
      else if (cls) { re += `[${cls[1] ? "^/" : ""}${cls[2].replace(/[\\[\]]/g, "\\$&")}]`; i += cls[0].length - 1; }
      else re += (c === "\\" && i + 1 < p.length ? p[++i] : c).replace(/[\\^$.*+?()[\]{}|/]/g, "\\$&");
    }
    try { out.push({re: new RegExp(`^${re}$`), no, dir}); } catch { /* regla mal escrita: git tampoco la aplica */ }
  }
  return out;
}

/** ¿Lo excluyen? `levels`: [{base, rules}] desde la carpeta de más arriba; `path`, relativa a la primera. */
function ignored(levels, path, isDir) {
  let out = false;
  for (const {base, rules} of levels)
    for (const r of rules) if ((isDir || !r.dir) && r.re.test(path.slice(base.length))) out = !r.no;
  return out;
}

/** Recorre la carpeta. `fs.list(ruta)` da [[nombre, "file"|"dir"|otro]] y `fs.read(ruta)` el texto. Los enlaces simbólicos
 *  no se siguen, porque pueden salir de la carpeta. `above`: reglas de las carpetas superiores del mismo repositorio. */
async function walk(fs, {above = [], prefix = ""} = {}) {
  const files = [], dirs = [""];
  let full = false;
  const visit = async (dir, levels) => {
    const items = (await fs.list(dir)).sort((a, b) => a[0] < b[0] ? -1 : 1);
    if (items.some(([n, t]) => n === ".gitignore" && t === "file")) levels = [...levels, {base: prefix + dir, rules: rulesOf(await fs.read(dir + ".gitignore"))}];
    for (const [name, type] of items) {
      if (files.length >= MAX_FILES) { full = true; return; }
      if (ALWAYS.has(name) || type !== "file" && type !== "dir" || ignored(levels, prefix + dir + name, type === "dir")) continue;
      if (type === "file") files.push(dir + name);
      else { dirs.push(dir + name); await visit(dir + name + "/", levels).catch(() => {}); }  // sin permiso de lectura
    }
  };
  await visit("", above);
  return {files, dirs, full};
}

/** Ruta que da el modelo -> ruta relativa a la carpeta abierta. Lanza un error si sale de ella. */
function relative(path, root = "") {
  let p = String(path ?? "").trim().replace(/\\/g, "/");
  root = root.replace(/\\/g, "/").replace(/\/$/, "");
  if (root && (p === root || p.startsWith(root + "/"))) p = p.slice(root.length + 1);
  if (/^(\/|[a-z]:)/i.test(p)) throw new Error("Sólo se pueden usar archivos de la carpeta abierta, con su ruta relativa.");
  const out = [];
  for (const x of p.split("/")) {
    if (x === "..") { if (!out.length) throw new Error("Esa ruta está fuera de la carpeta abierta."); out.pop(); }
    else if (x && x !== ".") out.push(x);
  }
  return out.join("/");
}

/** Lista para el modelo: todos los archivos si caben; si no, un nivel con el número de archivos de cada carpeta. */
function listing(files, dir = "") {
  const base = dir ? dir + "/" : "", inside = files.filter(f => f.startsWith(base)).map(f => f.slice(base.length));
  if (!inside.length) return "No hay archivos ahí.";
  if (inside.length <= MAX_LIST) return inside.map(f => base + f).join("\n");
  const count = new Map();
  for (const f of inside) { const k = f.includes("/") ? f.slice(0, f.indexOf("/") + 1) : f; count.set(k, (count.get(k) || 0) + 1); }
  const rows = [...count].map(([k, n]) => base + k + (k.endsWith("/") ? ` (${n} archivos)` : ""));
  return rows.slice(0, 2 * MAX_LIST).join("\n") + (rows.length > 2 * MAX_LIST ? `\n… y ${rows.length - 2 * MAX_LIST} más` : "");
}

/** Líneas del texto que contienen alguna de las alternativas («a|b»), sin distinguir mayúsculas. */
function grep(text, query) {
  const want = query.toLowerCase().split("|").map(x => x.trim()).filter(Boolean), out = [];
  text.split(/\r?\n/).forEach((l, i) => {
    const low = l.toLowerCase(), w = want.find(x => low.includes(x));
    if (w) { const at = Math.max(0, low.indexOf(w) - 80); out.push(`${i + 1}: ${l.slice(at, at + 220).trim()}`); }
  });
  return out;
}

/** Líneas [from, to] del archivo que caben en `max` caracteres, con una cabecera que dice cuáles son. */
function excerpt(text, from, to, max) {
  const lines = text.split(/\r?\n/), a = Math.min(Math.max(1, Math.floor(from) || 1), lines.length);
  const end = Math.min(lines.length, Math.max(a, Math.floor(to) || lines.length));
  let b = a - 1, size = 0;
  while (b < end && (b < a || size + lines[b].length < max)) size += lines[b++].length + 1;
  const body = lines.slice(a - 1, b).join("\n").slice(0, max);
  return {a, b, text: `Líneas ${a}-${b} de ${lines.length}` + (b < end ? ` (no cabe más: sigue desde la ${b + 1})` : "") + ":\n" + body};
}

/** Cambia un trozo que tiene que aparecer una sola vez. */
function replaceOnce(source, old, text) {
  const crlf = source.includes("\r\n"), lf = s => String(s ?? "").replace(/\r\n/g, "\n"), src = lf(source);
  old = lf(old); text = lf(text);
  const n = old ? src.split(old).length - 1 : 0;
  if (n > 1) throw new Error(`El texto que quieres cambiar aparece ${n} veces: añade líneas de alrededor.`);
  if (n === 1) { const at = src.indexOf(old), out = src.slice(0, at) + text + src.slice(at + old.length); return crlf ? out.replace(/\n/g, "\r\n") : out; }
  const nl = s => s && !s.endsWith("\n") ? s + "\n" : s;
  try { return applyBlocks(source, [{search: nl(old), replace: nl(text)}]); }  // quizá sólo cambian los espacios finales
  catch { throw new Error("El texto que quieres cambiar no está en el archivo. Léelo otra vez y cópialo letra por letra."); }
}

/** Si los resultados de las herramientas no caben, vacía los más antiguos. Los dos últimos se quedan siempre. */
function trim(messages, max) {
  const tools = messages.filter(m => m.role === "tool");
  let size = tools.reduce((n, m) => n + m.content.length, 0);
  for (const m of tools.slice(0, -2)) {
    if (size <= max) break;
    const note = "(Resultado retirado para ahorrar espacio. Pídelo otra vez si lo necesitas.)";
    if (m.content.length > note.length) { size -= m.content.length - note.length; m.content = note; }
  }
}

/** Archivos para citar con «@»: primero los que empiezan así, luego los que lo contienen en el nombre o en la ruta.
 *  `first`: los abiertos en el editor, que van delante de los demás de su grupo. */
function match(files, query, first = [], max = 12) {
  const q = query.toLowerCase(), groups = [[], [], []], set = new Set(files);
  for (const f of new Set([...first.filter(x => set.has(x)), ...files])) {
    const path = f.toLowerCase(), name = path.slice(path.lastIndexOf("/") + 1);
    const g = name.startsWith(q) ? 0 : name.includes(q) ? 1 : path.includes(q) ? 2 : -1;
    if (g >= 0) groups[g].push(f);
  }
  return groups.flat().slice(0, max);
}

/** Problemas de `after` que no estaban en `before`. La línea no cuenta, porque el cambio la puede mover. */
function fresh(before, after) {
  const key = d => `${d.source}|${d.message}`, old = before.map(key);
  return after.filter(d => { const i = old.indexOf(key(d)); if (i >= 0) old.splice(i, 1); return i < 0; });
}

/** Deshace los cambios de un archivo, del último al primero. Devuelve su texto de antes, null si no existía,
 *  o undefined si alguien lo ha tocado y no se puede deshacer entero. */
function unwind(text, changes) {
  for (const c of [...changes].reverse()) {
    if (text !== c.after) return undefined;
    text = c.before;
  }
  return text;
}

module.exports = {match, fresh, unwind, rulesOf, ignored, walk, relative, listing, grep, excerpt, replaceOnce, trim, SECRET, MAX_HITS};
