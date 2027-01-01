// Conversaciones anteriores de una carpeta: una lista de listas de mensajes, de la más reciente a la más antigua.
const MAX = 30, CHARS = 2e6;  // VS Code guarda el historial entero cada vez: más de 2 MB lo haría lento

/** Cuándo se hizo la última pregunta (0 si se guardó antes de que se apuntara). */
const when = messages => Math.max(0, ...messages.map(m => m.when || 0));

/** Primera línea de la primera pregunta. */
function title(messages) {
  const t = (messages.find(m => m.role === "user")?.text || "").split("\n")[0].trim();
  if (!t) return "(Imagen)";
  return t.length > 70 ? t.slice(0, 69).trimEnd() + "…" : t;
}

/** La lista con esa conversación añadida. Si no cabe todo, se quitan las más antiguas. */
function add(list, messages) {
  if (!messages.length) return list;
  let size = 0;
  return [messages, ...list].sort((a, b) => when(b) - when(a)).slice(0, MAX)
    .filter((x, i) => (size += JSON.stringify(x).length) <= CHARS || !i);
}

module.exports = {MAX, CHARS, when, title, add};
