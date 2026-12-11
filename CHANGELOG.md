# Novedades de Miolo

Cada versión tiene aquí su sección («## X.Y.Z»). Al subir la etiqueta `vX.Y.Z`, GitHub Actions copia la sección de esa versión al principio de la release; si falta, la release no se publica.

## 2.0.9 (11 de diciembre de 2026)

- **Adjuntos de texto sin límite de tamaño** (antes, 1 MB). Si el archivo no cabe en el contexto del modelo, conviene elegir uno de contexto amplio.

## 2.0.8 (10 de diciembre de 2026)

- **Miolo MyNetwork**: al desmarcar «Compartir mi modelo local», el equipo deja de ofrecerse siempre. Antes, a veces se volvía a anunciar al servidor justo después y seguía recibiendo preguntas.

## 2.0.7 (10 de diciembre de 2026)

- **Miolo MyNetwork**: un modo nuevo en ✨ Miolo automático que usa sólo los **modelos de casa**: el modelo local de los PC y Mac con Miolo de escritorio que lo comparten con el servidor, y el del propio servidor. Nunca usa la nube. Así, desde la web o el móvil se puede preguntar al modelo grande del ordenador de casa.
- En Miolo de escritorio, **☁ Servidor y cuenta → 🏠 Compartir el modelo de este equipo**: sólo para ti o también para las demás personas (esto último, con permiso del administrador), sólo cuando esté enchufado y sin dejar que el equipo se duerma. No hace falta abrir puertos: es el equipo el que se conecta al servidor.
- Si el modelo del equipo está parado, se arranca al llegar la pregunta; si está ocupado, la pregunta espera su turno, y el dueño del equipo siempre tiene prioridad.
- En **Escoger modelos** cada persona marca qué modelos de casa usa. El administrador ve los equipos en 🤖 Modelos → Servidor → Equipos de casa.
- Las notas de memoria 🔒 sólo llegan a un equipo de su propio dueño.

## 2.0.6 (10 de diciembre de 2026)

- **Imágenes con el modelo local**: los modelos locales con visión (Qwen 3.5 y 3.6, Gemma 4, MedGemma…) ya pueden ver las imágenes que adjuntas. Al descargarlos desde ⬇ Descargar… se baja también su proyector de visión (`mmproj`); a los que ya tenías se les añade con el botón **👁 Añadir visión**, que descarga sólo ese archivo. Antes Miolo rechazaba cualquier imagen con un modelo local.
- Miolo automático también puede recurrir al modelo local para preguntas con imágenes si este tiene visión.

## 2.0.5 (8 de diciembre de 2026)

- **Borrar una pregunta**: elimina de la sesión esa pregunta y su respuesta; el resto de la conversación se queda como está. Pide confirmación antes de borrar y no se puede deshacer.

## 2.0.4 (5 de diciembre de 2026)

- **Otra respuesta**: un botón nuevo en la última respuesta repite la pregunta con el modelo elegido en ese momento y sustituye la respuesta.
- **Editar una pregunta**: con el lápiz que aparece sobre cada pregunta se corrige y se vuelve a enviar; lo que venía después en la sesión se borra (avisa de cuántos mensajes son).
- **Memoria más rápida con el modelo local**: las notas de 🧠 memoria se añaden delante de la última pregunta y no al principio de la conversación. Así llama.cpp no tiene que volver a leer toda la conversación en cada pregunta: en la Raspberry, con una conversación de unos 3.300 tokens, la respuesta empieza a los 25 s en vez de a los 6 minutos.
- **Proveedores en la nube** (🤖 Modelos → Servidor): un desplegable para elegir el proveedor y otro para su uso (Automático, Sólo a mano o Desinstalado), en vez de la lista entera.
- Pruebas automáticas de la memoria, los proveedores, Miolo automático y el inicio de sesión; las compilaciones de Windows y Mac las pasan antes de publicar.

## 2.0.3 (5 de diciembre de 2026)

- **Nuevo proveedor: Merge** (Merge Gateway, plan gratuito sin tarjeta): 15 consultas al día con Gemini 2.5 Flash-Lite, GPT-5 Nano y Amazon Nova Micro. En Miolo automático es la última reserva.
- **Proveedores a tu elección**: en 🤖 Modelos → Servidor, el administrador decide para cada proveedor si Miolo automático puede usarlo, si sólo se usa eligiéndolo a mano o si se desinstala (desaparece de toda la app y se puede volver a instalar; la clave se conserva).
- La prueba automática de la versión de Mac espera más en el primer arranque (fallaba a veces en los equipos de compilación de GitHub).

## 2.0.2 (4 de diciembre de 2026)

- **Más modelos en Hugging Face**: el catálogo de 🤖 Modelos → Descargar… sigue igual y debajo tiene ahora un buscador para añadir modelos que no están en él, como Qwen 3.8 (sólo el administrador; también se abre con «Buscar en Hugging Face…» en la pestaña Servidor). Busca sólo entre autores de confianza (unsloth, bartowski, ggml-org, lmstudio-community y, en el Mac, mlx-community), muestra cada versión con su tamaño y si cabe en el equipo, y comprueba cada archivo al descargarlo. No ofrece versiones «sin censura» ni modelos que piden cuenta; en el Mac avisa si MLX no reconoce el tipo de modelo. Son modelos sin probar con Miolo.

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
