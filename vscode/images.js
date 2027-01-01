// Imágenes pegadas en el chat: {url (entera, para el modelo), thumb (miniatura)}.
const MAX = 4;  // por pregunta
const ok = (url, max) => typeof url === "string" && url.length <= max && /^data:image\/jpeg;base64,[A-Za-z0-9+/=]+$/.test(url);

/** ¿Es una imagen de las que prepara el panel? */
const valid = x => ok(x?.url, 8e6) && ok(x?.thumb, 2e5);

/** Mensajes para guardar: se quedan las miniaturas, sin las imágenes enteras. */
const stored = messages => messages.map(m => m.images ? {...m, images: m.images.map(({thumb}) => ({thumb}))} : m);

/** Contenido de un mensaje para el modelo: el texto y sus imágenes, o una nota si ya no están. */
function content(text, images = []) {
  const full = images.filter(i => i.url), lost = images.length - full.length;
  if (lost) text = `${text}\n\n(Aquí había ${lost === 1 ? "una imagen que ya no está disponible" : `${lost} imágenes que ya no están disponibles`}. Si la necesitas, pide que la vuelvan a pegar.)`.trim();
  return full.length ? [...(text ? [{type: "text", text}] : []), ...full.map(i => ({type: "image_url", image_url: {url: i.url}}))] : text;
}

module.exports = {MAX, valid, stored, content};
