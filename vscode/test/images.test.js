const test = require("node:test"), assert = require("node:assert");
const I = require("../images");
const url = "data:image/jpeg;base64,AAAA", img = {url, thumb: url + "BBBB"};

test("imágenes: lo que recibe el modelo", () => {
  assert.equal(I.content("hola"), "hola");
  assert.deepEqual(I.content("¿qué es?", [img]), [{type: "text", text: "¿qué es?"}, {type: "image_url", image_url: {url}}]);
  assert.deepEqual(I.content("", [img]), [{type: "image_url", image_url: {url}}]);
  const old = I.content("¿qué es?", [{thumb: url}]);
  assert.match(old, /^¿qué es\?\n\n\(Aquí había una imagen/);
});

test("imágenes: al guardar queda sólo la miniatura y el original no cambia", () => {
  const m = [{role: "user", text: "a", images: [img]}, {role: "assistant", text: "b"}];
  assert.deepEqual(I.stored(m)[0].images, [{thumb: img.thumb}]);
  assert.equal(m[0].images[0].url, url);
  assert.equal(I.stored(m)[1], m[1]);
});

test("imágenes: sólo JPEG en base64 y de tamaño razonable", () => {
  assert.ok(I.valid(img));
  for (const bad of [null, {}, {url}, {url: "https://x/y.jpg", thumb: url}, {url: "data:image/svg+xml;base64,AAAA", thumb: url}, {url, thumb: url + "A".repeat(3e5)}]) assert.ok(!I.valid(bad));
});
