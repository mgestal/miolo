# Novedades de Miolo

Cada versión tiene aquí su sección («## X.Y.Z»). Al subir la etiqueta `vX.Y.Z`, GitHub Actions copia la sección de esa versión al principio de la release; si falta, la release no se publica.

## 2.0.17

- **Historial en el plugin de VS Code**: al empezar una conversación, la anterior ya no se pierde. El reloj de arriba del chat enseña las de esa carpeta, hasta 30, para retomarlas o borrarlas. Se guardan en VS Code, no en el servidor.
- **Pegar imágenes en el plugin de VS Code**: con Ctrl+V (Cmd+V en el Mac) en la caja de texto, hasta 4 por pregunta. Hace falta un modelo que vea imágenes: los automáticos buscan uno y, si el que has elegido no las ve, el plugin avisa.
- **Peticiones que quedan, en el plugin de VS Code**: debajo del modelo se ve lo que queda de su cupo, y cambia de color cuando queda poco. Al pasar el ratón salen el límite por minuto y cuándo se renueva. Con Miolo automático es el del modelo que respondió. Cada respuesta dice cuántas peticiones ha gastado, si es más de una.
- **Abrir en el editor, en el plugin de VS Code**: el chat se puede ver en una pestaña grande, con la misma conversación que en la barra lateral. Los cambios propuestos salen al lado.
- **Citar archivos con `@` en el plugin de VS Code**: escribe `@` y parte del nombre, y el archivo queda adjunto a la pregunta.
- **Errores del editor, en el plugin de VS Code**: la bombilla tiene «Corregir con Miolo». Con «Proyecto», el modelo ve los errores que señala el editor y se entera de los que produce cada cambio suyo.
- **Instrucciones del proyecto, en el plugin de VS Code**: con «Proyecto», el modelo sigue lo que diga el `AGENTS.md` o el `CLAUDE.md` de la carpeta.
- **Deshacer una respuesta, en el plugin de VS Code**: un botón deja como estaban todos los archivos que cambió.
- **Botones más pequeños en el plugin de VS Code**: «Enviar» cabe en la misma línea. Con «Proyecto» ya no sale «+ Archivo», porque el modelo puede leerlos.
- **API para programas**: `/api/v1/models` dice qué modelos ven imágenes (`vision`) y `/api/v1/limits?model=…` cuántas peticiones quedan.
- **Spark dice por qué no carga la lista**: si «Actualizar lista» falla, el aviso explica el motivo (clave rechazada, equipo apagado, tipo de servidor equivocado…) en vez de «Prueba más tarde». Además, el botón consulta siempre al momento, también justo después de un fallo.

## 2.0.16 (1 de enero de 2027)

- **Plugin de VS Code** (carpeta `vscode/`): chat en la barra lateral con los modelos de Miolo y «Editar con instrucciones», que enseña cada cambio para que lo aceptes o lo rechaces. Explica código, busca errores y escribe pruebas desde el botón derecho.
- **El plugin trabaja con el proyecto entero**: con «Proyecto» marcado, el modelo busca y lee en la carpeta abierta (sin lo que excluye `.gitignore`), propone cambios en varios archivos y ejecuta órdenes como las pruebas. Cada cambio y cada orden necesitan tu permiso. Hace falta un modelo que admita herramientas. Si no hay ninguna carpeta abierta, el chat ofrece «Abrir carpeta…».
- **Claves para programas** (tu nombre, arriba a la derecha → ⚙ Configuración): cada persona crea las suyas y las borra cuando quiere. Sólo sirven para preguntar: no dan acceso a sesiones, memoria ni ajustes.
- **API compatible con OpenAI** en `/api/v1`, con herramientas, para usar Miolo desde otras extensiones y programas. El manual explica cómo conectar Cline, que puede trabajar como agente.

## 2.0.15 (31 de diciembre de 2026)

- **Spark tiene su propio apartado en 🤖 Modelos**, junto a Local, Nube gratis, MyNetwork y Miolo automático. Ahí se elige Spark Auto, Spark Consensus o un modelo concreto, se ve cuáles están cargados y se abre su configuración. Ya no está en la lista de proveedores de «Nube gratis». «Ver modelos» enseña cuáles usaría para cada tipo de pregunta, también las de medicina.
- **Los ajustes de Spark Auto y Spark Consensus están en ese apartado** (qué modelos se ven, cuáles participan en el consenso, cuál redacta y cómo se detectan las preguntas médicas). La ventana «Spark…» queda sólo para la conexión y las claves.
- **Spark Auto reconoce mejor las preguntas médicas** y las envía al modelo de medicina, si lo hay: conoce muchas más lesiones, partes del cuerpo, síntomas, fármacos y especialidades, distingue «fisura en una falange» de «fisura en la pared» y recuerda el tema en las preguntas de seguimiento («¿y cuánto tarda en curar?»).
- **Clasificar con un modelo ligero** (opcional, en 🤖 Modelos → Spark → Ajustes de Auto y Consensus): cuando las palabras no lo dejan claro, un modelo pequeño de Spark decide si la pregunta es médica. Si no responde a tiempo, deciden las palabras.
- **Documentación del proyecto** en GitHub, con la estructura de AIDDbook: producto, tecnología, hoja de ruta, estado, hallazgos y las reglas de cada función. Se abre desde el menú de usuario → Acerca de Miolo.

## 2.0.14 (31 de diciembre de 2026)

- **Cada persona, con su cuenta de Spark.** En Menú → ⚙ Configuración → Spark… cada uno puede poner su clave: usa sus modelos y sus permisos. El administrador decide si quien no la tenga puede usar la cuenta común.
- **Windows y Mac se conectan directamente a Spark** si pones tu clave en ese equipo. Si no llega a Spark, o no tienes clave, sigue funcionando a través de tu servidor Miolo. La ventana 🤖 Modelos dice qué conexión se usa.
- **Spark Consensus**: varios modelos de Spark responden a la vez y uno redacta la respuesta común. Se puede marcar cuáles participan y cuál redacta.
- **Ventana para configurar Spark**: nombre, tipo de servidor (Open WebUI, Ollama u otro compatible con OpenAI, como LM Studio o vLLM), dirección, clave, qué modelos se ven y un botón «Probar conexión» que dice qué falla. Antes estaba en 🔑 Claves de servicios.
- Las claves de Spark ya no se copian al sincronizar las claves entre el servidor y un equipo.
- **Modelos de Spark: cargado o parado.** La lista de 🤖 Modelos dice si cada modelo de Spark está cargado en memoria (responde enseguida) o parado (se carga solo al preguntar).
- **Aviso mientras carga**: al preguntar a un modelo parado, también con Spark Auto, se ve «Cargando… en Spark» hasta que empieza a responder.

## 2.0.13 (30 de diciembre de 2026)

- **Registro de accesos** en 👥 Usuarios (sólo administradores): al pulsar la última conexión de un usuario se despliegan sus accesos del último mes, con fecha, navegador o equipo e IP. Se apuntan los inicios de sesión, las contraseñas incorrectas, las entradas (vuelve a usar Miolo tras 30 min o más sin actividad, con la sesión abierta) y cuándo un administrador usó «Conectarse como». Lo anterior a un mes se borra solo.
- **Proveedor Spark**: un equipo propio con Open WebUI se puede usar como un proveedor más en 🤖 Modelos → ☁ Nube gratis. El administrador escribe su dirección y su clave en 🔑 Claves de servicios, y sus modelos aparecen solos. Empieza en «Sólo a mano»: Miolo automático no lo usa si el administrador no lo cambia. Si está apagado, Miolo avisa enseguida. Las notas 🔒 no se le envían.
- **Spark Auto**, el primero de la lista de modelos de Spark: elige en cada pregunta entre sus modelos (los de medicina, para preguntas médicas; los muy pequeños, sólo de reserva) y, si uno falla, prueba el siguiente. Nunca usa otros proveedores.
- **Spark también en Miolo para Windows y Mac**: si el equipo está conectado a un servidor que tiene Spark, aparece solo en 🤖 Modelos. La pregunta pasa por el servidor, así que el equipo no necesita la clave ni estar en la misma red que Spark.

## 2.0.12 (16 de diciembre de 2026)

- **Modelos ordenados como en Hugging Face**: cada modelo descargado se guarda en la carpeta de modelos dentro de `<autor>/<repositorio>/` (por ejemplo `unsloth/Qwen3.5-4B-GGUF/`), con su proyector de visión al lado. Así otras aplicaciones que siguen esa estructura, como LM Studio o Bionic, pueden importarlos sin copiarlos ni crear enlaces. Los modelos MLX del Mac también (`mlx-community/<modelo>`).
- Al abrir Miolo, los modelos descargados con versiones anteriores se mueven solos a su sitio, y los enlaces hechos a mano en esa estructura se cambian por el archivo. El modelo elegido sigue elegido.
- En la lista de modelos locales sale sólo el nombre del archivo; la ruta completa se ve al pasar el ratón.

## 2.0.11 (15 de diciembre de 2026)

- **MyNetwork también en Miolo de escritorio**: un PC o un Mac conectado a tu servidor puede usar el modelo que comparte otro equipo de casa. Por ejemplo, el portátil con Windows usa el modelo grande del Mac. Elige **MyNetwork** en 🤖 Modelos (aparece cuando el equipo está conectado al servidor) y marca los modelos que quieres usar; el propio equipo no sale en la lista.
- La pregunta pasa por el servidor, pero los documentos de la carpeta, los enlaces, la búsqueda en internet y las notas de memoria los prepara el equipo desde el que preguntas. Las notas 🔒 sólo llegan a un equipo de su dueño, como en la web.
- El uso de estas preguntas se apunta en el servidor.
- **Adjuntar documentos de Word (.docx) y LibreOffice (.odt)**, en las preguntas y en los documentos de las carpetas, como ya se hacía con los PDF: Miolo saca su texto, con las tablas fila a fila. Los .doc antiguos no se pueden leer; Miolo pide guardarlos como .docx.
- **Menú del móvil**: ⚙ Configuración se despliega dentro del menú, como en el ordenador.

## 2.0.10 (11 de diciembre de 2026)

- **Aviso de preguntas remotas** (Miolo de escritorio que comparte su modelo): mientras el equipo responde una pregunta que llega del servidor, la barra superior muestra «🏠 Respondiendo a ana…» y cuántas más esperan. Sólo se ve quién pregunta, nunca lo que pregunta.
- **Muchos adjuntos**: con decenas de imágenes, la lista de adjuntos ya no tapa la caja de texto; se desplaza con su propia barra.
- **Ventana Usuarios más compacta**: «Conectarse como» pasa a ser un botón de cada usuario (sale del menú), el rol de administrador es una casilla y borrar, un icono de papelera. Ya no hace falta desplazarse a los lados, tampoco en el móvil, donde cada usuario se muestra como una ficha. El botón de cerrar pasa a la esquina superior derecha, y el modelo de quien usa Miolo automático aparece con su nombre («✨ Miolo MyNetwork») en vez de «auto:mynetwork».
- **MyNetwork: decide el dueño del equipo**. Ya no hace falta el permiso del administrador para compartir con todos: basta con que el dueño marque «También para las demás personas del servidor». Para proteger a quien pregunta, los equipos de otras personas aparecen sin marcar y cada uno decide si los usa; de entrada se usan el del servidor y los equipos propios.
- **Acerca de Miolo** (menú de usuario): logo, versión, si es la web del servidor o la aplicación de escritorio, y enlaces a GitHub, a las novedades y al manual.
- **Menú de usuario más corto**: Claves de servicios, Servidor y cuenta, Avisos por Telegram, Importar configuración y Exportar configuración se agrupan en **⚙ Configuración**, que se despliega dentro del menú.
- **Claves de servicios desde la web del servidor** (sólo el administrador): ya no hace falta crear los ficheros `.key` a mano en la Raspberry. Se guardan igual (archivo con permisos 600), nunca se vuelven a mostrar y sólo se aceptan por `https://`, por Tailscale o desde la red local.
- **Ventana Modelos reorganizada**:
  - Los modos son, por este orden, **Local, Nube gratis, MyNetwork y Miolo automático**. MyNetwork deja de ser un perfil de Miolo automático y pasa a ser un modo propio, con la lista «Modelos usados por Miolo MyNetwork».
  - En Miolo de escritorio, las opciones de **compartir el modelo de este equipo** salen de «☁ Servidor y cuenta» y pasan al final de la pestaña **Modelo local**, que ahí se ve siempre (se puede compartir aunque tú uses la nube). El modo MyNetwork sólo aparece en la web del servidor, que es desde donde se usa.
  - La pestaña «Servidor» se llama **Modelo local**. En la web sólo la ve el administrador y sólo con Local elegido. Empieza con Descargar…, Buscar en Hugging Face… y Eliminar del disco.
  - Los proveedores en la nube («Proveedores que usa Miolo automático») pasan al panel de Miolo automático.
  - «Este navegador» pasa a llamarse **Este dispositivo**.
  - Cancelar y Guardar suben a la esquina superior derecha, como en las demás ventanas. En el móvil, los cuatro modos se reparten en dos filas.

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
