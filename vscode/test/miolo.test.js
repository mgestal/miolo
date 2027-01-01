// node --test test/
"use strict";
const test = require("node:test"), assert = require("node:assert"), http = require("http");
const E = require("../edits"), api = require("../api");
const block = (a, b) => `<<<<<<< SEARCH\n${a}=======\n${b}>>>>>>> REPLACE\n`;
const apply = (src, text) => E.applyBlocks(src, E.blocksOf(text));

test("dirección: se limpia y exige https fuera de la red local", () => {
  assert.equal(api.normalizeUrl("https://casa.example/miolo/api/v1/"), "https://casa.example/miolo");
  assert.equal(api.normalizeUrl("casa.example/miolo"), "https://casa.example/miolo");
  for (const ok of ["http://192.168.1.5/miolo", "http://localhost:8090", "http://pi.local", "http://100.90.1.2"]) api.normalizeUrl(ok);
  for (const bad of ["http://casa.example", "http://8.8.8.8", "https://u:p@casa.example", "ftp://x", ""]) assert.throws(() => api.normalizeUrl(bad), bad);
});

test("SSE partido en trozos", () => {
  const s = new api.SSE();
  assert.deepEqual([...s.feed('data: {"a"'), ...s.feed(':1}\n\n: x\ndata: [DONE]\n'), ...s.feed('data: {"b":2}\n')], [{a: 1}, {b: 2}]);
});

test("código de la respuesta", () => {
  assert.equal(E.codeOf("Claro:\n```py\n  x = 1\n```\nListo"), "  x = 1");
  assert.equal(E.codeOf("<think>```a\nb\n```</think>\n```\r\ny\r\n```"), "y");
  assert.equal(E.codeOf("```md\n# A\n```js\n1\n```\nfin\n```", true), "# A\n```js\n1\n```\nfin");
  assert.throws(() => E.codeOf("```py\nx = 1"), /cortada/);
  assert.throws(() => E.codeOf("No puedo"), /bloque/);
  assert.equal(E.codeOf("````\na\n```\nb\n````"), "a\n```\nb");
});

test("cambios en el archivo", () => {
  assert.equal(apply("a\nb\nc\n", block("b\n", "B\nB2\n")), "a\nB\nB2\nc\n");
  assert.equal(apply("a\nb", block("b\n", "B\n")), "a\nB");                 // sin salto final
  assert.equal(apply("a\r\nb\r\nc\r\n", block("b\n", "B\n")), "a\r\nB\r\nc\r\n");
  assert.equal(apply("a  \nb\n", block("a\nb\n", "x\n")), "x\n");             // espacios al final
  assert.equal(apply("a\nb\nc\n", block("a\n", "") + block("c\n", "C\n")), "b\nC\n");
  assert.equal(apply("", block("", "nuevo\n")), "nuevo\n");
  assert.equal(apply("p = '$&'\n", block("p = '$&'\n", "p = '$1$&'\n")), "p = '$1$&'\n");
});

test("cambios que no se pueden aplicar con seguridad", () => {
  assert.throws(() => apply("a\na\n", block("a\n", "b\n")), /varias veces/);
  assert.throws(() => apply("a\n", block("z\n", "b\n")), /no están/);
  assert.throws(() => apply("a\n", block("", "b\n")), /qué líneas/);
  assert.throws(() => apply("ab\n", block("b\n", "c\n")), /no están/);        // media línea no vale
  assert.throws(() => E.blocksOf(block("a\n", "b\n") + "<<<<<<< SEARCH\nc\n"), /cortada/);
  assert.throws(() => E.blocksOf("nada"), /cambios/);
});

test("contexto y archivos con claves", () => {
  const c = E.around(["1", "2", "3", "4", "5"], 2, 2, 4);
  assert.deepEqual(c, {before: "2", after: "4"});
  assert.deepEqual(E.around(["a"], 0, 0, 100), {before: "", after: ""});
  for (const p of ["/x/.env", "/x/.env.local", "/a/server.key", "/h/.ssh/id_ed25519", "/a/secrets.yaml"]) assert.ok(E.SECRET.test(p), p);
  for (const p of ["/x/env.js", "/x/keyboard.ts", "/x/secret_santa.py"]) assert.ok(!E.SECRET.test(p), p);
  assert.ok(E.fence("```\n").startsWith("````"));
});

test("chat: texto, avisos, corte y errores", async t => {
  const srv = http.createServer((req, res) => {
    let b = "";
    req.on("data", c => b += c).on("end", () => {
      const q = JSON.parse(b).messages[0].content, d = o => res.write(`data: ${JSON.stringify(o)}\n\n`);
      if (q === "mal") { res.writeHead(401); return res.end(JSON.stringify({error: {message: "Clave no válida"}})); }
      assert.equal(req.headers.authorization, "Bearer k");
      d({llm_notice: {type: "loading", name: "X", provider: "Spark"}});
      d({llm_auto: {name: "X", provider: "Spark", key: "sp:x"}});
      d({choices: [{delta: {content: "ho"}}]});
      if (q === "roto") { d({error: {message: "se rompió"}}); return res.end(); }
      if (q === "medias") return res.end();
      d({choices: [{delta: {content: "la"}, finish_reason: "stop"}]});
      res.end("data: [DONE]\n\n");
    });
  });
  await new Promise(r => srv.listen(0, "127.0.0.1", r));
  t.after(() => srv.close());
  const conn = {url: `http://127.0.0.1:${srv.address().port}`, key: "k"}, ask = (q, on) => api.chat(conn, {model: "m", messages: [{role: "user", content: q}]}, on);
  const seen = [];
  assert.deepEqual(await ask("bien", {notice: t => seen.push(t), text: t => seen.push(t)}), {text: "hola", model: "X (Spark)", key: "sp:x", cut: false, calls: []});
  assert.deepEqual(seen, ["Cargando X en Spark…", "ho", "la"]);
  assert.equal((await ask("medias")).cut, true);
  await assert.rejects(ask("mal"), /Clave no válida/);
  await assert.rejects(ask("roto"), /se rompió/);
  srv.close();
  await assert.rejects(ask("bien"), /No se pudo conectar/);
});
