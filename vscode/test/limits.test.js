const test = require("node:test"), assert = require("node:assert");
const {describe} = require("../limits");
const d = {name: "Gemini Flash", provider: "Google", remaining: 180, limit: 250, unit: "requests", window: "day", resets_at: 1800000000, estimated: true, per_minute: 10};

test("límites: lo que se enseña", () => {
  const r = describe(d);
  assert.equal(r.text, "quedan unas 180 de 250 hoy");
  assert.equal(r.low, false);
  for (const t of [/aproximada/, /Se renueva el/, /10 peticiones por minuto/]) assert.match(r.title, t);
  assert.equal(describe({...d, estimated: false}, true).text, "Gemini Flash: quedan 180 de 250 hoy");
  assert.equal(describe({...d, window: "24h", resets_at: null, estimated: false}).text, "quedan 180 de 250 en 24 h");
  assert.match(describe({...d, unit: "neurons", remaining: 9000, limit: 10000}).text, /9000 de 10\.000 neuronas hoy/);
});

test("límites: pocas, agotado, sólo por minuto, sin límite y desconocido", () => {
  assert.equal(describe({...d, remaining: 20}).low, true);
  assert.deepEqual([describe({...d, remaining: 0}).text, describe({...d, remaining: 0}).low], ["cupo agotado", true]);
  assert.equal(describe({...d, remaining: null, limit: null}).text, "máximo 10 por minuto");
  assert.equal(describe({...d, remaining: null, limit: null, used_today: 3}).text, "3 peticiones hoy");
  assert.equal(describe({unlimited: true}).text, "sin límite de peticiones");
  for (const x of [null, {auto: true}, {...d, remaining: null, limit: null, per_minute: null}]) assert.equal(describe(x).text, "");
});
