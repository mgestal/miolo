// node --test test/
"use strict";
const test = require("node:test"), assert = require("node:assert"), fs = require("fs"), os = require("os"), path = require("path");
const {execFileSync} = require("child_process");
const P = require("../project"), api = require("../api");

const disk = root => ({
  list: async d => fs.readdirSync(path.join(root, d), {withFileTypes: true}).map(e => [e.name, e.isSymbolicLink() ? "link" : e.isDirectory() ? "dir" : "file"]),
  read: async p => fs.readFileSync(path.join(root, p), "utf8")});

function make(t, files) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "miolo-"));
  t.after(() => fs.rmSync(root, {recursive: true}));
  for (const [f, text] of Object.entries(files)) { fs.mkdirSync(path.dirname(path.join(root, f)), {recursive: true}); fs.writeFileSync(path.join(root, f), text); }
  return root;
}

test("SC0040: se ven los mismos archivos que ve git", async t => {
  const ig = ["# nota", "*.log", "!importa.log", "/solo-raiz.txt", "build/", "doc/*.html", "a/**/z.txt", "**/cache/x", "fin/**", "raro\\ ", "esp.txt   ", "[ab]?.c", "[!x]y.c", "\\#n", "\\!m", "foo*bar", "sub/dir", "ñ.txt", "punto.js", "((mal"].join("\n");
  const names = ["a.log", "importa.log", "d/a.log", "d/importa.log", "solo-raiz.txt", "d/solo-raiz.txt", "build/x.js", "d/build/y.js", "d2/build", "doc/a.html", "doc/b/a.html", "a/z.txt", "a/b/c/z.txt", "a/b/w.txt",
    "q/cache/x", "q/cache/y", "fin/x/y", "raro ", "esp.txt", "a1.c", "c1.c", "xy.c", "zy.c", "#n", "!m", "fooXbar", "foo/bar", "sub/dir/k", "o/sub/dir/k", "ñ.txt", "punto_js", "puntoxjs", "((mal", "n/uno.tmp", "n/dos.tmp", "n/p/uno.tmp"];
  const root = make(t, {".gitignore": ig, "n/.gitignore": "*.tmp\n!dos.tmp\n/p/\n", ...Object.fromEntries(names.map(n => [n, "x"]))});
  execFileSync("git", ["init", "-q"], {cwd: root});
  const git = execFileSync("git", ["-c", "core.excludesFile=", "ls-files", "-coz", "--exclude-standard"], {cwd: root, encoding: "utf8"}).split("\0").filter(Boolean).sort();
  assert.deepEqual((await P.walk(disk(root))).files.sort(), git);
});

test("SC0040: ni enlaces, ni node_modules, ni lo que excluye la carpeta de arriba", async t => {
  const root = make(t, {"sub/a.js": "", "sub/no.js": "", "sub/node_modules/m/i.js": "", "sub/out/x": "", "secreto": ""});
  fs.symlinkSync("../secreto", path.join(root, "sub/enlace"));
  fs.symlinkSync("..", path.join(root, "sub/arriba"));
  const above = [{base: "", rules: P.rulesOf("sub/no.js\nout/")}];
  assert.deepEqual((await P.walk(disk(path.join(root, "sub")), {above, prefix: "sub/"})).files, ["a.js"]);
});

test("SC0040: rutas que salen de la carpeta", () => {
  for (const bad of ["../x", "a/../../x", "/etc/passwd", "C:\\x", "/repo-otro/x"]) assert.throws(() => P.relative(bad, "/repo"), undefined, bad);
  for (const [a, b] of [["./a//b.js", "a/b.js"], ["a\\b.js", "a/b.js"], ["/repo/a.js", "a.js"], ["/repo", ""], ["a/../b", "b"], [undefined, ""], [".", ""]]) assert.equal(P.relative(a, "/repo"), b);
  assert.equal(P.relative("C:\\repo\\a.js", "C:\\repo"), "a.js");
});

test("lista, búsqueda y trozos", () => {
  assert.equal(P.listing(["a.js", "b/c.js"], "b"), "b/c.js");
  assert.equal(P.listing([...Array(300)].map((_, i) => `src/${i}.js`).concat("z")), "src/ (300 archivos)\nz");
  assert.deepEqual(P.grep("uno\nDef LOGIN():\n  token = 1\n", "login|token"), ["2: Def LOGIN():", "3: token = 1"]);
  assert.deepEqual(P.grep("a.b\naxb\n", "a.b"), ["1: a.b"]);
  assert.equal(P.excerpt("a\nb\nc\nd", 2, 3, 100).text, "Líneas 2-3 de 4:\nb\nc");
  assert.equal(P.excerpt("aaaa\nbbbb\ncccc", 1, undefined, 9).text, "Líneas 1-1 de 3 (no cabe más: sigue desde la 2):\naaaa");
  assert.equal(P.excerpt("a\nb", 99, 1, 100).text, "Líneas 2-2 de 2:\nb");
  assert.equal(P.excerpt("x".repeat(50), 1, 1, 10).text, "Líneas 1-1 de 1:\n" + "x".repeat(10));
});

test("SC0042: cambios de un trozo", () => {
  assert.equal(P.replaceOnce("a = 1\r\nb = 2\r\n", "b = 2", "b = '$&'\nc"), "a = 1\r\nb = '$&'\r\nc\r\n");
  assert.equal(P.replaceOnce("x  \ny\n", "x\ny", "z"), "z\n");  // sólo cambian los espacios finales
  assert.equal(P.replaceOnce("", "", "nuevo"), "nuevo\n");
  assert.throws(() => P.replaceOnce("a\na\n", "a", "b"), /2 veces/);
  assert.throws(() => P.replaceOnce("a\n", "z", "b"), /no está/);
  assert.throws(() => P.replaceOnce("a\n", "", "b"), /no está/);
});

test("si no caben, se retiran los resultados antiguos", () => {
  const m = ["a", "b", "c"].map(x => ({role: "tool", content: x.repeat(1000)}));
  P.trim(m, 2500);
  assert.match(m[0].content, /retirado/);
  assert.equal(m[1].content.length, 1000);
  P.trim(m, 10);
  assert.equal(m[1].content.length, 1000);  // los dos últimos se quedan
});

test("peticiones de herramientas a trozos", () => {
  const c = [];
  api.addCalls(c, [{index: 0, id: "1", function: {name: "search", arguments: ""}, extra_content: {google: {thought_signature: "f"}}}]);
  api.addCalls(c, [{index: 0, function: {arguments: '{"query":'}}]);
  api.addCalls(c, [{index: 1, id: "2", function: {name: "list_files", arguments: "{}"}}, {index: 0, function: {arguments: '"x"}'}}]);
  assert.deepEqual(c.map(x => [x.id, x.function.name, x.function.arguments]), [["1", "search", '{"query":"x"}'], ["2", "list_files", "{}"]]);
  assert.equal(c[0].extra_content.google.thought_signature, "f");
});

test("SC0055: archivos que se pueden citar, por orden", () => {
  const files = ["app.py", "docs/router.md", "router.py", "router/otro.js", "tests/test_router.py"];
  assert.deepEqual(P.match(files, "Router"), ["docs/router.md", "router.py", "tests/test_router.py", "router/otro.js"]);
  assert.deepEqual(P.match(files, "router", ["router.py", "../fuera.py"]).slice(0, 2), ["router.py", "docs/router.md"]);
  assert.deepEqual(P.match(files, "", [], 2), ["app.py", "docs/router.md"]);
  assert.deepEqual(P.match(files, "nada"), []);
});

test("SC0056 y SC0057: deshacer los cambios de un archivo", () => {
  const two = [{before: "a", after: "b"}, {before: "b", after: "c"}];
  assert.equal(P.unwind("c", two), "a");
  assert.equal(P.unwind("otro", two), undefined);
  assert.equal(P.unwind(undefined, two), undefined);  // se ha borrado
  assert.equal(P.unwind("c", [{before: "a", after: "b"}, {before: "b, tocado", after: "c"}]), undefined);
  assert.equal(P.unwind("b", [{before: null, after: "a"}, {before: "a", after: "b"}]), null);  // lo creó Miolo
});

test("SC0058: sólo los errores nuevos", () => {
  const d = (message, line) => ({source: "js", message, line});
  assert.deepEqual(P.fresh([d("x", 1)], [d("x", 5), d("x", 9), d("y", 2)]), [d("x", 9), d("y", 2)]);
  assert.deepEqual(P.fresh([d("x", 1)], []), []);
});
