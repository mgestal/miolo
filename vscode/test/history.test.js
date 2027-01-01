const test = require("node:test"), assert = require("node:assert");
const H = require("../history");
const talk = (text, when, extra) => [{role: "user", text, when, ...extra}, {role: "assistant", text: "ok"}];

test("historial: orden, título y límites", () => {
  assert.deepEqual(H.add([], []), []);
  let list = H.add(H.add([], talk("vieja", 1)), talk("nueva\ncon más líneas", 3));
  list = H.add(list, talk("media", 2));
  assert.deepEqual(list.map(H.title), ["nueva", "media", "vieja"]);
  assert.equal(H.when([{role: "user", text: "sin fecha"}]), 0);
  assert.equal(H.title(talk("x".repeat(200), 1)).length, 70);

  let many = [];
  for (let i = 1; i <= H.MAX + 5; i++) many = H.add(many, talk("n" + i, i));
  assert.equal(many.length, H.MAX);
  assert.equal(H.title(many[0]), "n" + (H.MAX + 5));
});

test("historial: si ocupa demasiado se van las más antiguas, nunca la última", () => {
  const big = {content: "x".repeat(H.CHARS * 0.6)};
  const list = H.add(H.add([], talk("a", 1, big)), talk("b", 2, big));
  assert.deepEqual(list.map(H.title), ["b"]);
  assert.equal(H.add([], talk("enorme", 1, {content: "x".repeat(H.CHARS + 1)})).length, 1);
});
