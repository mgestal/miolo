# Miolo — Instrucciones para agentes

> Miolo debe permitir que varias personas chateen con modelos locales y modelos gratuitos en la nube, sin pagar y sin perder el control de sus datos. Tú eliges cómo, dentro de estos límites:

- Pide la aprobación de `@mgestal` antes de hacer commit, push, una etiqueta o una release, y antes de salir del [alcance](#funciones).
- No actives nunca un plan de pago ni un servicio que pueda cobrar.
- No escribas en el repositorio claves, tokens, direcciones privadas ni datos personales: es público.
- No uses en las pruebas los datos, las claves, los modelos ni el modelo local en marcha de una instalación real.
- No muevas ni borres una etiqueta ya publicada.
- Escribe los documentos en español, con frases cortas y una idea por línea, y cada dato en un solo sitio.
- Cada documento tiene menos de 100 instrucciones. Si este tiene más, mueve su sección más larga a `docs/` y deja un resumen y un enlace.

## Producto

### Usuarios

- **Persona usuaria:** quiere preguntar a un modelo sin elegir proveedor ni vigilar cupos, porque cada servicio gratuito tiene sus límites.
- **Administrador:** quiere dar acceso a su familia o a su grupo desde un equipo pequeño, porque no quiere pagar una cuenta por persona.
- **Persona con Miolo de escritorio:** quiere usar los modelos de su equipo sin instalar nada más, porque configurar un servidor es difícil.

### Funciones

- **[Acceso](docs/product/features/F0001.acceso.feature):** una persona ve sus sesiones y no las de otras.
- **[Miolo automático](docs/product/features/F0002.miolo-automatico.feature):** una persona recibe la respuesta de un modelo adecuado sin elegirlo.
- **[Consenso](docs/product/features/F0003.consenso.feature):** una persona recibe una respuesta común de varios modelos.
- **[Spark](docs/product/features/F0004.spark.feature):** una persona usa los modelos de un equipo propio, con su cuenta o con la común.
- **[Miolo MyNetwork](docs/product/features/F0005.mynetwork.feature):** una persona usa los modelos locales de los equipos de casa.
- **[Memoria personal](docs/product/features/F0006.memoria.feature):** una persona no tiene que repetir sus datos en cada pregunta.
- **[Modelo local](docs/product/features/F0007.modelo-local.feature):** una persona pregunta sin que el texto salga del equipo.
- **[Enlaces y documentos](docs/product/features/F0008.enlaces-y-documentos.feature):** una persona pregunta sobre una página o un fichero.
- **[Sincronización](docs/product/features/F0009.sincronizacion.feature):** una persona tiene sus sesiones en el servidor y en el escritorio.
- **[Claves y proveedores](docs/product/features/F0010.claves-y-proveedores.feature):** el administrador decide qué servicios se usan.
- **[Programas externos](docs/product/features/F0011.programas-externos.feature):** una persona usa sus modelos desde VS Code u otro programa.
- **Otras, sin Feature:** búsqueda en internet, dictado, lectura en voz alta, imágenes, plantillas, estadísticas y exportación. El [README](README.md#funciones) las describe.
- **Fuera de alcance:** modelos de pago, porque Miolo no debe gastar dinero, y abrir puertos en los equipos de casa, porque es un riesgo.
- **Previsto:** consulta el [ROADMAP](ROADMAP.md).

### Dominio

- **Proveedor:** servicio que ofrece modelos, con un prefijo propio, por ejemplo `or:` o `sp:`. Su estado es automático, manual o desinstalado.
- **Perfil:** modo que elige el modelo en cada pregunta, con el prefijo `auto:`. No es un modelo.
- **Cupo:** consultas gratuitas que quedan en un proveedor. Lo comparten todas las personas que usan la misma clave.
- **Spark:** proveedor que es un equipo propio con Open WebUI, Ollama u otro servidor compatible con OpenAI. No es un servicio de internet y no tiene cupo.
- **Cuenta común y cuenta propia:** la clave de Spark del administrador y la de cada persona. La propia tiene prioridad.
- **MyNetwork:** los modelos locales de los equipos con Miolo de escritorio que se comparten. No incluye Spark ni la nube.
- **Nota 🔒:** nota de memoria que sólo puede ir a un modelo local. Spark no cuenta como local.
- **Sesión:** una conversación. No la confundas con la sesión de acceso, que es la cookie.
- **Clave de programa:** la que crea una persona para que un programa pregunte en su nombre. No es la clave de un proveedor.
- **Servidor y escritorio:** los dos modos del mismo código. El servidor tiene varias personas; el escritorio, una sola y sin contraseña.

## Programación

### Tecnología

- **Servidor web:** Python, sólo con la biblioteca estándar, porque la Raspberry no debe instalar nada más.
- **Interfaz:** un único `index.html` con HTML, CSS y JavaScript, sin compilar, porque así se edita y se despliega copiando un fichero.
- **Modelo local:** llama.cpp, y también MLX en Mac, porque aprovechan el procesador y la gráfica de cada equipo.
- **Escritorio:** PyInstaller, con Inno Setup en Windows y un `.dmg` en Mac, porque la persona no debe instalar Python.
- **Plugin de VS Code:** JavaScript sin dependencias ni compilación, en `vscode/`, porque así se mantiene como la interfaz.
- **Comandos:** `python3 app.py` arranca el proyecto y `python3 -m unittest discover -s tests -v` lo verifica.

### Arquitectura

- **`app.py`:** servidor HTTP, API, usuarios, almacén y envío de las respuestas. Usa todos los demás módulos.
- **`providers.py`:** una clase por proveedor, con sus modelos, cupos y errores. La conexión de Spark depende de quién pregunta, así que cada hilo sabe su usuario.
- **`router.py`:** puntúa los modelos en cada pregunta. Aparta un tiempo los que fallan, porque reintentar enseguida gasta cupo.
- **`engine.py`:** arranca y para el modelo local, con systemd en el servidor y como proceso hijo en el escritorio.
- **`home.py`:** MyNetwork. El equipo llama siempre al servidor, y nunca al revés, porque así no abre puertos.
- **`sync.py`:** une el escritorio y el servidor. Envía una huella de cada clave y no la clave, porque sólo hace falta saber si es la misma.
- **`memory.py`:** pone las notas delante de la última pregunta, porque así llama.cpp conserva la caché de lo anterior.
- **`links.py`:** descarga páginas. Trata su texto como datos, porque una página puede contener instrucciones maliciosas.
- **`keystore.py`:** guarda las claves en ficheros con permiso 600 en el servidor, y cifradas en el escritorio.
- **`extapi.py`:** claves de programa y traducción a la API de OpenAI. No acepta la cookie, porque así otra web no puede preguntar en nombre de la persona.
- **`vscode/`:** el plugin hace lo que pide el modelo con sus herramientas, y no el servidor, porque el código está en el equipo de la persona. Cambiar y ejecutar piden permiso cada vez.
- **Datos:** ficheros JSON en `DATA_DIR`, porque son pocos usuarios y la copia de seguridad es una carpeta.
- **Los demás módulos:** el [README](README.md#arquitectura) tiene el esquema y la lista completa.

### Requisitos

- `B1` The system SHALL NOT devolver al navegador la clave de un proveedor. **Comprobación:** guarda una clave y búscala en todas las respuestas de la API.
- `B2` WHEN una petición modifica datos, the system SHALL exigir la sesión de acceso y la cabecera `X-LLM: 1`. **Comprobación:** repite la petición sin la cabecera.
- `B3` The system SHALL funcionar en el servidor sin instalar paquetes de `pip`. **Comprobación:** arranca `app.py` con un Python recién instalado.
- `B4` The system SHALL NOT enviar una nota 🔒 a la nube, a Spark ni a un equipo de otra persona. **Comprobación:** lee lo que recibe un proveedor falso.
- `B5` The user interface SHALL usar `uiAlert`, `uiConfirm` y `uiDialog`, y no los diálogos del navegador. **Comprobación:** busca `alert(`, `confirm(` y `prompt(` en `index.html`.
- `B6` The user interface SHALL funcionar en un móvil de 360 px de ancho. **Comprobación:** abre la pantalla cambiada con ese ancho.
- `B7` IF un proveedor falla, THEN the system SHALL explicar el motivo en español. **Comprobación:** pregunta con un proveedor falso que devuelve un error.

## Proceso

### Ciclo de vida

- **Acuerda** el cambio antes del código.
  - Si cambia el comportamiento, cambia primero su Feature en [`docs/product/features/`](docs/product/features/).
  - Escribe una Spec en `docs/programming/specs/` sólo si el cambio no cabe en la conversación, o si `@mgestal` debe aprobarlo antes del código.
  - No escribas código para una Spec en `draft`. Sólo una persona cambia su estado a `approved`.
- **Desarrolla** sobre `main`, con el código mínimo y sin tocar lo que no pide la tarea.
- **Verifica** cada punto de [Verificación](#verificación).
- **Entrega** con la aprobación de `@mgestal`, en commits que dicen qué cambia para la persona usuaria.
  - Archiva la Spec. La Feature sigue vigente.
  - Para publicar, pon la fecha a la sección de la versión en el [CHANGELOG](CHANGELOG.md), enseña las novedades a `@mgestal` y crea la etiqueta `vX.Y.Z` en `main`.
  - Comprueba después que las compilaciones de Windows y Mac terminan bien y que la release tiene sus ficheros.

### Verificación

- **Código:** `python3 -m unittest discover -s tests -v` pasa y, si cambia el plugin, también `node --test test/` en `vscode/`.
- **Interfaz:** no tiene pruebas automáticas. Ábrela en un navegador con un `DATA_DIR` y un `MIOLO_KEY_DIR` temporales.
- **Comportamiento:** cada Escenario que cambia está comprobado, y la evidencia nombra su ID.
- **Documentos:** coinciden con el código, también el [manual](manual/index.html) y sus capturas.
- **Calidad:** lee el cambio como si no lo hubieras escrito tú. Busca errores, riesgos y deuda, como código repetido o un nombre que no está en [Dominio](#dominio).
- **Hallazgos:** corrige lo que encuentres. Si no puedes ahora, escríbelo en [FINDINGS](FINDINGS.md).
- **Informe:** qué ha cambiado, la evidencia, qué no has comprobado y qué debe decidir `@mgestal`.

### Seguimiento

- **[ROADMAP](ROADMAP.md):** lo que queremos. Sólo `@mgestal` aprueba un cambio en los objetivos. Si «Ahora» se queda vacío, no inventes un objetivo: propónlo en PREGUNTAS de STATUS.
- **[STATUS](STATUS.md):** quién hace qué ahora. Léelo al empezar. Actualízalo al terminar un paso, si no puedes seguir o si una persona debe decidir.
- **Líneas de STATUS:** una por tarea, `` `@nombre`: tarea ``, y 10 como máximo en cada sección. Cambia sólo las tuyas.
- **[FINDINGS](FINDINGS.md):** lo que está roto, es un riesgo o es deuda. Léelo al empezar y revísalo antes de cada versión. Borra un hallazgo cuando su corrección pase la verificación.
- **[CHANGELOG](CHANGELOG.md):** lo que ha cambiado para las personas usuarias. Cuando se cumple un objetivo, pásalo aquí desde ROADMAP en el mismo commit.
