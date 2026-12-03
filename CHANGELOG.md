# Novedades de Miolo

Cada versión tiene aquí su sección («## X.Y.Z»). Al subir la etiqueta `vX.Y.Z`, GitHub Actions copia la sección de esa versión al principio de la release; si falta, la release no se publica.

## 2.0.1 (3 de diciembre de 2026)

- **Relojes de CPU y RAM** en la cabecera, junto a Info: se ve de un vistazo cuánto procesador y memoria está usando el equipo. Se ponen naranjas desde el 75 % y rojos desde el 90 %; al pasar el ratón se ven los datos exactos y al pulsarlos se abre Info.
- Los **contadores de cupo** (búsquedas en internet, neuronas de Cloudflare y consultas al proveedor en la nube) pasan a la cabecera, junto a los relojes. El estado del modelo («Detenido», «Listo», «Elige el modelo en cada pregunta»…) se ve en letra pequeña bajo su nombre.
- **Móvil**: la cabecera ocupa una sola fila y el botón ⋯ abre una hoja con Arrancar/Detener, Info, Modelos, el menú de usuario y el tema. La barra de la sesión se pliega en «Ajustes de la sesión».
- La **caja de escritura** mide lo mismo que la columna de las respuestas, con los botones a los lados. El micrófono pasa a la derecha, junto a la imagen y Enviar.
- **🤖 Modelos** se ordena en tres pestañas: **Modelo**, **Servidor** (sólo el administrador: contexto, hilos, auto-parada y «Eliminar del disco»; se ven atenuados si el modelo no es el local) y **Este navegador** (voz, avisos y estadísticas).
- **Info** se abre como panel a la derecha y se cierra con ✕ o con Esc. La tarjeta del proceso del modelo sólo aparece con el modelo arrancado.
- En una **sesión vacía** aparecen tus plantillas de instrucciones como botones para empezar con una.
- **+ Sesión** pide el nombre de la sesión nueva; si se deja vacío, se pone solo con la primera pregunta.
- Manual actualizado con capturas nuevas.

## 2.0.0 (3 de diciembre de 2026)

Primera versión estable de escritorio.

- **Windows** (10 y 11, 64 bits): instalador y versión portátil, con llama.cpp para la tarjeta gráfica (Vulkan) o sólo para el procesador, pantalla de carga mientras arranca y aviso cuando hay una versión nueva.
- **Mac con chip Apple**: llama.cpp con Metal y modelos en el formato de Apple (MLX).
- **Servidor y cuenta**: el escritorio puede conectarse a un servidor Miolo (por ejemplo, la Raspberry) para que los cupos cuadren entre todos tus equipos y para sincronizar sesiones, carpetas, plantillas, memoria y claves con «Sincronizar ahora».
- **Editar plantillas**: un desplegable y un solo editor para cambiar el nombre y el texto de cada plantilla o borrarla.
- **Mi memoria**: filtro para buscar entre las notas y sin sugerencias repetidas.
- El contador de búsquedas en internet se muestra en miles y con porcentaje.
- Incluye todo lo de la versión web: Miolo automático, modelo local y modelos gratuitos en la nube, búsqueda en internet, lectura de enlaces, adjuntos y PDF, dictado, voz e imágenes, carpetas con instrucciones y documentos, y memoria personal.
