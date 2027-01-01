// Lo que queda del cupo de peticiones, tal como se enseña debajo del modelo.
const n = x => x.toLocaleString("es");
const WINDOW = {day: "hoy", "24h": "en 24 h", hour: "en esta hora"};
const UNIT = {neurons: " neuronas", tokens: " tokens"};

/** {text, title, low} de la respuesta de /limits; text vacío si no se sabe nada. «other»: el modelo lo eligió un automático. */
function describe(d, other = false) {
  const none = {text: "", title: "", low: false};
  if (!d || d.auto) return none;
  if (d.unlimited) return {text: "sin límite de peticiones", title: "Está en tus equipos: no tiene cupo.", low: false};
  const unit = UNIT[d.unit] || "", known = d.limit > 0 && d.remaining != null, lines = [`${d.name} (${d.provider})`];
  let text = "";
  if (known) {
    text = d.remaining > 0 ? `quedan ${d.estimated ? "unas " : ""}${n(d.remaining)} de ${n(d.limit)}${unit} ${WINDOW[d.window] || ""}`.trim() : "cupo agotado";
    if (d.estimated) lines.push("Cifra aproximada: la cuenta Miolo, porque el proveedor no la da.");
    if (d.resets_at) lines.push("Se renueva el " + new Date(d.resets_at * 1000).toLocaleString("es", {day: "numeric", month: "long", hour: "numeric", minute: "2-digit"}) + ".");
    else if (d.window) lines.push("Se recupera poco a poco.");
  } else if (d.used_today != null) {
    text = `${n(d.used_today)} ${d.used_today === 1 ? "petición" : "peticiones"} hoy`;
    lines.push("No se conoce su cupo diario. El administrador puede escribirlo en la web de Miolo.");
  } else if (d.per_minute) text = `máximo ${n(d.per_minute)} por minuto`;
  if (!text) return none;
  if (d.per_minute) lines.push(`Máximo ${n(d.per_minute)} peticiones por minuto.`);
  lines.push("Lo comparten todas las personas que usan esa cuenta. Con «Proyecto», cada paso es una petición.");
  return {text: (other ? d.name + ": " : "") + text, title: lines.join("\n"), low: known && d.remaining <= d.limit * 0.15};
}

module.exports = {describe};
