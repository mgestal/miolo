<p align="center"><img src="icons/icon-192.png" width="96" height="96" alt=""></p>

# Miolo

[![Versión](https://img.shields.io/github/v/tag/mgestal/miolo?sort=semver&label=versi%C3%B3n)](https://github.com/mgestal/miolo/tags)
[![Licencia](https://img.shields.io/github/license/mgestal/miolo?label=licencia)](LICENSE)

**Estado:** en producción. Mira [adónde vamos](ROADMAP.md) y [qué hay de nuevo](CHANGELOG.md).

**Miolo** («cerebro» en gallego; también **M**odelos **I**nteligentes **O**perando en **L**ocal y **O**nline) es una interfaz web ligera (Python, **solo biblioteca estándar**, sin dependencias de `pip`) para chatear con:

- un **modelo local** servido por [llama.cpp](https://github.com/ggml-org/llama.cpp) (pensado para una **Raspberry Pi 5**, probado con Qwen3.5-4B Q4_K_M), que se arranca bajo demanda y se para solo tras un tiempo sin uso;
- **modelos gratuitos en la nube** de varios proveedores: OpenRouter, Google Gemini, Groq, NVIDIA NIM, Cloudflare Workers AI, Kilo y Merge Gateway, y también un equipo propio con Open WebUI, Ollama u otro servidor compatible con OpenAI (**Spark**). Cada proveedor es opcional y se activa poniendo su clave de API (Kilo no necesita clave: está siempre activo). El administrador puede dejar cada proveedor fuera de Miolo automático («Sólo a mano») o desinstalarlo, desde 🤖 Modelos → Miolo automático.

Se puede usar de dos formas, con el mismo código:

- **Servidor** (Raspberry Pi u otro Linux): varios usuarios entran desde el navegador. Es la instalación que se describe más abajo.
- **Aplicación de escritorio para Windows** 10/11: un instalador (`Miolo-…-windows-x64-setup.exe`) o una versión portátil, en [Releases](https://github.com/mgestal/miolo/releases). Una sola persona, sin contraseña, con su propia ventana; lleva dentro llama.cpp (gráfica Vulkan o sólo procesador) y descarga los modelos desde la propia aplicación. Ver [Versión de escritorio](#versión-de-escritorio-windows-y-mac).
- **Aplicación de escritorio para Mac con chip Apple** (M1 o posterior, macOS 14+): `Miolo-…-macos-arm64.dmg` en Releases. Igual que la de Windows, con llama.cpp (Metal) y además modelos en formato **MLX**.

> *English summary:* Miolo ("brain" in Galician) is a lightweight multi-user web UI (Python stdlib only) for a local llama.cpp model on a Raspberry Pi 5 (or as a single-user Windows or Apple Silicon Mac desktop app, with MLX support on Mac) plus free cloud models (OpenRouter, Gemini, Groq, NVIDIA NIM, Cloudflare Workers AI, Kilo, Merge Gateway), with voice dictation (Whisper), read-aloud and FLUX image generation. The UI is in Spanish. The installation steps below are meant to be followed literally by a person or by an AI agent.

## Documentos del proyecto

Siguen la estructura de [AIDDbook](https://github.com/AIDDlabs/AIDDbook). También se abren desde Miolo: menú de usuario → *Acerca de Miolo*.

- [Manual](manual/index.html): cómo hacer cada tarea, con capturas. En Miolo se lee en `/manual/`.
- [ROADMAP](ROADMAP.md): qué queremos conseguir.
- [STATUS](STATUS.md): quién hace qué ahora. Si tu nombre está en PREGUNTAS, el trabajo te espera.
- [FINDINGS](FINDINGS.md): qué está mal, qué es un riesgo y qué se puede mejorar.
- [CHANGELOG](CHANGELOG.md): qué cambia en cada versión.
- [AGENTS](AGENTS.md): el [producto](AGENTS.md#producto), la [tecnología](AGENTS.md#programación) y [cómo hacemos un cambio](AGENTS.md#proceso).
- [Features](docs/product/features/): las reglas de cada función, con sus casos.

## Funciones

- Varios usuarios con login (contraseñas PBKDF2, límite de intentos, roles admin/usuario, «conectarse como…» y registro de accesos del último mes).
- ✨ **Miolo automático**: modelos «virtuales» que eligen en cada pregunta el modelo gratuito más adecuado según la pregunta (código, razonamiento, imágenes, longitud), la capacidad de cada modelo, los cupos que quedan y la velocidad medida, con seis perfiles: Auto (equilibrio), Fast (latencia), Think (razonamiento), Code (programación), Research (busca y contrasta fuentes) y Consensus (tres modelos a la vez y un cuarto redacta la respuesta común). Si el elegido falla, prueba el siguiente.
- 🏠 **Miolo MyNetwork**: la web del servidor, y también los demás Miolo de escritorio conectados a él, usan el modelo local de los equipos con Miolo de escritorio (Windows o Mac) que lo comparten, además del modelo del propio servidor; nunca la nube. El equipo se conecta al servidor (no hace falta abrir puertos), arranca su modelo al llegar una pregunta y da prioridad a su dueño. Cada dueño elige si lo comparte sólo para sí o para todos; los equipos de otras personas vienen sin marcar y las notas 🔒 sólo van a equipos de su dueño.
- 🧠 **Memoria personal** por usuario: notas cortas (nombre, familia, preferencias…) que se activan por sesión; con cada pregunta se envían las fijas y las relacionadas con ella (por palabras y temas, hasta ~800 tokens). Las marcadas 🔒 sólo van a modelos locales. Miolo propone notas cuando cuentas algo de ti, siempre con confirmación.
- Cada usuario elige su modelo; si varios eligen el local, todos comparten una sola instancia de llama-server.
- Con Cloudflare: 🎤 dictado por voz (Whisper), 🖼️ generación de imágenes (FLUX.1 schnell) y 🔊 lectura en voz alta de las respuestas (voz del navegador, gratis, o Deepgram Aura en español).
- Buscador de modelos en todos los proveedores a la vez (por nombre, «razona», «imágenes» o «local»): pulsar un resultado lo activa.
- Chat con streaming, razonamiento visible (🧠), imágenes en los modelos de visión (👁), también en los locales con su proyector de visión (`mmproj`), PDF, Word (.docx) y LibreOffice (.odt) a texto, carpetas con documentos e instrucciones, plantillas, búsqueda y modo oscuro.
- Página **Detalles de los modelos** (`/modelos`): un catálogo de todos los modelos por proveedor (contexto, parámetros, razonamiento, visión y límites), que se actualiza solo.
- Límites de cada proveedor visibles en la web, una cola cuando se alcanza el límite por minuto y un modelo de reserva si el elegido está saturado.
- Estadísticas de uso por usuario y modelo (por periodo, por día y «Hoy»), y métricas del equipo en el que se ejecuta (sistema, procesador, gráfica, RAM, uso de CPU y, según el equipo, temperatura o uso de la gráfica).
- ⬇ Descarga de modelos locales desde la web: catálogo de GGUF de Hugging Face (0,8B a 35B) con una estimación de si cada uno irá fluido en ese equipo; la descarga se comprueba con SHA-256.
- 🧩 **VS Code y otros programas**: un [plugin propio](vscode/README.md) que busca y lee en el proyecto, propone cambios en varios archivos y ejecuta órdenes, siempre con tu permiso, y una API compatible con OpenAI (`/api/v1`) para extensiones como Cline. Cada persona crea sus claves y las borra cuando quiere.
- Manual de usuario incluido (`/manual/`).
- Avisos opcionales de inicio de sesión por Telegram.
- 📦 **Exportar / importar la configuración** (memoria, carpetas, sesiones con sus imágenes, plantillas y, según quién exporte, las claves) en un fichero cifrado con contraseña; al importar se combina con lo que ya hay.
- Respuestas con formato: tablas, listas, enlaces, código y fórmulas matemáticas en LaTeX (`$…$`, `$$…$$`), dibujadas con KaTeX.
- Copiar la respuesta entera, «Reintentar» cuando un modelo falla y copia de seguridad diaria de los datos (local y con rclone).
- 🌐 Búsqueda en internet para cualquier modelo (Tavily, 1.000 búsquedas gratis al mes): la respuesta cita las fuentes.
- 🔗 Lectura de enlaces (se activa o desactiva por sesión con el botón 🔗): las direcciones que se pegan en la pregunta se descargan (HTML, PDF o texto) y el modelo responde sobre su contenido; en páginas largas se le pasan los artículos o apartados que se nombran y los fragmentos más relevantes. Solo páginas públicas: nunca direcciones de la red local.
- Instalable como aplicación (PWA) en móvil y ordenador, con «Compartir → Miolo» desde otras apps y aviso cuando termina una respuesta.

## Arquitectura

```
Navegador ──► Apache (/miolo/) ──► app.py (127.0.0.1:8090, servicio systemd de usuario llm-webui)
                                   ├─► llama-server (127.0.0.1:8081, servicio llama-qwen, bajo demanda)
                                   ├─► APIs de los proveedores en la nube (las claves solo están en el servidor)
                                   └─◄ equipos de escritorio que comparten su modelo (Miolo MyNetwork):
                                       ellos se conectan y piden las preguntas (/api/share/*)
```

| Fichero | Qué es |
|---|---|
| `app.py` | Servidor HTTP: login, API, proxy de streaming, control de llama-server y estadísticas |
| `engine.py` | Arranque y parada de llama-server: servicio systemd (servidor) o proceso propio (escritorio), con detección de gráficas |
| `hostinfo.py` | Datos del equipo (Linux/Raspberry, Windows, macOS): sistema, procesador, gráficas, memoria, uso de CPU, temperatura |
| `catalog.py` | Catálogo de modelos descargables (tamaño y SHA-256 de cada GGUF), estimación de si caben y descargas |
| `keystore.py` | Lectura y escritura de las claves de API (ficheros 600 en el servidor; cifradas con DPAPI en Windows) |
| `pdftext.py` | Texto de los PDF (`pdftotext` si está, si no `pypdf`) y de los documentos de Word (.docx) y LibreOffice (.odt), con la biblioteca estándar |
| `sync.py` | Escritorio: conexión con un servidor Miolo para centralizar el uso (cola sin conexión, huellas de las claves) y sincronizar sesiones, carpetas, plantillas, memoria y claves |
| `home.py` | Miolo MyNetwork: en el servidor, el registro de equipos que comparten su modelo y sus colas de preguntas; en el escritorio, el bucle que las recoge, arranca el modelo si hace falta y devuelve la respuesta (y lo de no dormir y sólo enchufado) |
| `transfer.py` | Exportar/importar la configuración en un fichero cifrado con contraseña (scrypt + SHAKE-256 + HMAC-SHA256) |
| `providers.py` | Proveedores en la nube: una clase por proveedor, registrados en `init()` |
| `router.py` | Miolo automático: perfiles, análisis de la pregunta y puntuación de los modelos (capacidad, velocidad aprendida, cupos) |
| `links.py` | Lectura de enlaces: descarga segura (solo IP públicas, también tras redirecciones), texto de HTML/PDF y recorte por relevancia |
| `memory.py` | Memoria personal: notas de cada usuario (`data/memory/<usuario>.json`), selección por relevancia y sugerencias |
| `extapi.py` | API para programas externos: claves personales y traducción de las respuestas al formato de OpenAI |
| `vscode/` | Plugin de VS Code (JavaScript, sin compilar). Tiene su propio [README](vscode/README.md) |
| `index.html` | La aplicación web completa (HTML, CSS y JS en un solo fichero) |
| `modelos.html` | Página «Detalles de los modelos» |
| `manual/` | Manual de usuario con capturas |
| `icons/` | Icono de la aplicación (SVG, PNG, favicon) y manifiesto web |
| `vendor/` | Librerías de terceros servidas por la propia web, sin CDN: [KaTeX](https://katex.org) 0.19.1 (licencia MIT, en `vendor/katex-0.19.1/LICENSE.txt`) para las fórmulas |
| `deploy/raspberry/` | Plantillas de los servicios systemd, la configuración de Apache y la copia de seguridad del servidor |
| `desktop/` | Versión de escritorio: `launcher.py` (ventana y arranque), `requirements.txt` y `windows/` (PyInstaller, instalador Inno Setup, icono) |
| `.github/workflows/windows.yml` | Compila, prueba y publica la versión de Windows en GitHub |
| `.github/workflows/macos.yml` | Compila, prueba y publica la versión de Mac (DMG) en GitHub |
| `mlxserve.py` | Mac: servidor de modelos MLX (mlx-lm) con clave, sin CORS y con el modelo fijo |
| `models_mlx.json` | Mac: catálogo de modelos MLX (revisión fijada, tamaño y SHA-256 de cada archivo) |
| `data/` | Se crea al arrancar y guarda usuarios, sesiones y uso. **No se versiona.** |

## Requisitos

- Linux con **systemd** (probado en Raspberry Pi OS Bookworm de 64 bits, Raspberry Pi 5 con 8 GB).
  Funciona en cualquier PC Linux ARM64 o x86-64.
- **Python ≥ 3.10** (probado con 3.13), sin paquetes adicionales.
- Unos 3,5 GB de RAM libre para el modelo local de 4B con 16k de contexto.
  Si solo vas a usar modelos en la nube, no hace falta llama.cpp.
- Opcional: `poppler-utils` (`pdftotext`) para adjuntar PDF; Apache para publicar la web.

> **Aviso para Raspberry Pi:** guarda los modelos en la microSD o en un SSD fiable. Algunos discos USB baratos corrompen datos en silencio, y un `.gguf` corrupto produce respuestas sin sentido.

## Instalación

Los comandos suponen que el usuario que ejecutará el servicio es el usuario actual (`$USER`), que la web se instala en `/var/www/llm` y que llama.cpp y los modelos se ponen en `~/llm`. Si cambias alguna ruta, cámbiala también en los ficheros de `deploy/raspberry/`.

### 1. Paquetes del sistema

```bash
sudo apt update
sudo apt install -y git python3 build-essential cmake libcurl4-openssl-dev poppler-utils
```

### 2. llama.cpp y el modelo local (puedes saltarlo si solo usarás la nube)

```bash
mkdir -p ~/llm/models && cd ~/llm
git clone https://github.com/ggml-org/llama.cpp
cmake -S llama.cpp -B llama.cpp/build -DCMAKE_BUILD_TYPE=Release
cmake --build llama.cpp/build --config Release -j4 --target llama-server
```

Descarga el modelo (unos 2,7 GB):

```bash
curl -L -o ~/llm/models/Qwen3.5-4B-Q4_K_M.gguf \
  https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf
```

Puedes copiar más ficheros `.gguf` en `~/llm/models`: aparecen en la web y el administrador elige cuál usar.

### 3. Código de la web

```bash
sudo mkdir -p /var/www/llm
sudo chown "$USER":"$USER" /var/www/llm
git clone https://github.com/mgestal/miolo /var/www/llm
```

El servicio escribe en `/var/www/llm/data`, que se crea con permisos 700. Por eso la carpeta debe pertenecer al usuario que ejecuta el servicio.

### 4. Servicios systemd de usuario

```bash
mkdir -p ~/.config/systemd/user ~/.config/llm-web
cp /var/www/llm/deploy/raspberry/llama-qwen.service /var/www/llm/deploy/raspberry/llm-webui.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now llm-webui.service
```

Para que los servicios sigan funcionando sin una sesión abierta:

```bash
sudo loginctl enable-linger "$USER"
```

`llama-qwen.service` no se habilita: la web lo arranca cuando alguien usa el modelo local y lo para tras el tiempo de inactividad configurado.

Comprueba que responde:

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8090/
```

Debe imprimir `200` o `302`.

### 5. Primer acceso

En el primer arranque se crea el usuario **`admin`** con la contraseña **`admin`**, y la web obliga a cambiarla al entrar. Para crear otros usuarios iniciales, antes del primer arranque pon `Environment=INITIAL_USERS=ana:admin,luis:user` en `llm-webui.service`; la contraseña inicial de cada uno es su nombre. Después, los usuarios se gestionan desde la web (menú de usuario → Usuarios).

Para probar sin Apache, abre un túnel desde tu ordenador:

```bash
ssh -L 8090:127.0.0.1:8090 usuario@raspberry
```

Después abre <http://localhost:8090/>.

### 6. Publicar con Apache (opcional)

```bash
sudo apt install -y apache2
sudo a2enmod proxy proxy_http headers
sudo cp /var/www/llm/deploy/raspberry/apache-miolo.conf /etc/apache2/conf-available/miolo.conf
sudo a2enconf miolo
sudo systemctl reload apache2
```

Antes de recargar, edita en `miolo.conf` las redes que pueden acceder (bloque `RequireAny`). La web queda en `http(s)://TU-SERVIDOR/miolo/`. Para servirla en otra ruta, cambia `/miolo` en las tres líneas que la nombran (la cookie de sesión toma la ruta de `X-Forwarded-Prefix`). Si la publicas en Internet, usa HTTPS: con `X-Forwarded-Proto=https` la cookie de sesión lleva la marca `Secure`.

### 7. Proveedores gratuitos en la nube (opcionales)

Cada clave va en un fichero dentro de `~/.config/llm-web/`, legible solo por tu usuario. **Nunca se devuelve al navegador ni se guarda en el repositorio.** Lo más cómodo es escribirlas desde la web: menú de usuario → ⚙ Configuración → 🔑 **Claves de servicios…** (sólo el administrador). Por seguridad, la web sólo las acepta por `https://`, por Tailscale o desde la red local. También se pueden crear a mano, sin que la clave quede en el historial de la shell:

```bash
read -rs -p "Clave: " K && printf '%s' "$K" > ~/.config/llm-web/NOMBRE.key && chmod 600 ~/.config/llm-web/NOMBRE.key; unset K
```

Sustituye `NOMBRE` por el del proveedor. Cloudflare necesita además el ID de cuenta:

```bash
read -r -p "Account ID: " A && printf '%s' "$A" > ~/.config/llm-web/cloudflare.account && chmod 600 ~/.config/llm-web/cloudflare.account; unset A
```


| Proveedor | Fichero | Dónde se consigue la clave | Notas |
|---|---|---|---|
| OpenRouter | `openrouter.key` | <https://openrouter.ai/settings/keys> | Solo se usan modelos `:free`. Pon a la clave un límite de gasto de 0. El cupo diario gratuito es pequeño, y mayor si la cuenta tiene algo de crédito comprado. |
| Google Gemini | `gemini.key` | <https://aistudio.google.com/app/apikey> | Crea la clave en un proyecto **sin facturación** para no pagar nunca. Los límites por modelo se ven en <https://aistudio.google.com/rate-limit> y pueden apuntarse en la web. |
| Groq | `groq.key` | <https://console.groq.com/keys> | Plan gratuito con límites de peticiones y tokens por modelo, que la web lee de las cabeceras. |
| NVIDIA NIM | `nvidia.key` | <https://build.nvidia.com/settings/api-keys> | Gratis para prototipos, unas 40 peticiones por minuto en toda la cuenta. |
| Cloudflare Workers AI | `cloudflare.key` **y** `cloudflare.account` | Token: <https://dash.cloudflare.com/profile/api-tokens> → *Create Token* → plantilla **Workers AI**. ID de cuenta (32 caracteres hexadecimales): panel de Cloudflare → menú de la cuenta → *Copy account ID* | Plan Free sin tarjeta: 10.000 «neuronas» al día para todo (chat, dictado, voz e imágenes), que se renuevan a las 00:00 UTC; al agotarse falla y nunca cobra. Activa también 🎤, 🖼️ y la voz Aura. Los modelos marcados `require_workers_paid` se ocultan. |
| Kilo AI Gateway | — (sin clave) | No hace falta | Acceso anónimo a los modelos marcados como gratuitos (sobre todo Nemotron de NVIDIA): 200 consultas por hora por IP. En Miolo automático hace de reserva. Sin clave no se puede usar ningún modelo de pago. |
| Merge Gateway | `merge.key` | <https://docs.merge.dev/merge-gateway/get-started> | Plan Free sin tarjeta: 15 consultas al día para toda la cuenta con los modelos «starter» (Gemini 2.5 Flash-Lite, GPT-5 Nano, Amazon Nova Micro), que se renuevan a las 00:00 UTC. Es la última reserva de Miolo automático. Si la clave ve más de 12 modelos (cuenta de pago), no se usa ninguno para no gastar. |
| Spark (un equipo propio con [Open WebUI](https://openwebui.com), Ollama u otro servidor compatible con OpenAI) | `spark.key` **y** `spark.url` | En ese Open WebUI, con las claves de API activadas: Ajustes → Cuenta → claves API. Mejor con un usuario normal que con el administrador | `spark.url` es la dirección con el puerto, p. ej. `http://192.168.1.50:3000`. Se configura en ⚙ Configuración → **Spark…** (nombre, tipo y dirección); los modelos visibles, el consenso y la detección de preguntas médicas, en 🤖 Modelos → Spark → *Ajustes de Auto y Consensus* (todo en `data/spark.json`). Esa clave es la cuenta común; cada persona puede poner la suya, que se guarda en `spark-users/<usuario>.key` (quien administre el servidor podría leerla). En Open WebUI, las cuentas normales necesitan permiso para usar claves de API y acceso a los modelos. Añade **Spark Auto**, que elige entre los modelos (las preguntas médicas, a uno de medicina; se detectan por palabras y, si se elige en la configuración, con ayuda de un modelo ligero), y **Spark Consensus**, en el que responden varios y uno redacta. Empieza en `manual`. Quien administre ese equipo puede ver las preguntas; con `http://`, úsalo sólo por Tailscale o en la red local. |

Cada proveedor tiene además un estado, que el administrador cambia en 🤖 Modelos → ✨ Miolo automático → *Proveedores que usa Miolo automático* y se guarda en `data/providers.json`: `auto` (por defecto, salvo Spark, que empieza en `manual`), `manual` (Miolo automático no lo usa) u `off` (desinstalado: no aparece en ninguna parte; su clave se conserva).

**Búsqueda en internet (opcional, recomendada):** crea una cuenta gratuita en <https://app.tavily.com> (1.000 búsquedas al mes, sin tarjeta; al agotarse deja de buscar hasta el día 1, nunca cobra) y guarda la clave como `tavily.key` con el comando de arriba. Sin clave, Miolo usa el acceso sin clave de Tavily, cuyo cupo diario es muy pequeño. Solo se envía al buscador la pregunta de quien activa 🌐.

Tras añadir o cambiar una clave, reinicia el servicio:

```bash
systemctl --user restart llm-webui.service
```

En la web, cada usuario elige el proveedor y el modelo en **🤖 Modelos**. Un proveedor sin clave aparece como «falta la clave». Spark no está en «Nube gratis»: tiene su propio apartado, con Spark Auto, Spark Consensus y sus modelos.

> Ninguna integración activa planes de pago. Revisa los términos de cada proveedor: los modelos gratuitos pueden usar tus conversaciones para entrenamiento.

### 8. Avisos por Telegram (opcional)

Crea un bot con [@BotFather](https://t.me/BotFather) y configúralo desde la web: menú de usuario → ⚙ Configuración → 🔔 **Avisos por Telegram…** (sólo el administrador). Ahí se pega el token, se busca el chat (escribe antes algo al bot), se envía una prueba o se quitan los avisos. El token se guarda en `~/.config/llm-web/telegram.token` y el chat en `telegram_chat.json`, los dos con permisos 600; la web nunca vuelve a mostrar el token. Otra ruta se puede indicar con `TELEGRAM_TOKEN_FILE` y `TELEGRAM_CHAT_FILE`. Los usuarios cuyo nombre empieza por `zz` no generan avisos; están pensados para pruebas.

### 9. Copia de seguridad diaria (recomendada)

`deploy/raspberry/backup.sh` comprime la carpeta `data/` (usuarios, sesiones, carpetas, plantillas, ficheros subidos y registro de uso), conserva las copias de los últimos 15 días en `~/llm/backups` y, si tienes [rclone](https://rclone.org) configurado, las sube también a un remoto (Google Drive, por ejemplo) y comprueba que han llegado enteras. Si están los ficheros de Telegram, avisa del resultado. Las claves de los proveedores no se copian.

```bash
crontab -e
# añade (ajusta el destino de rclone; vacío = sólo copia local):
30 1 * * * RCLONE_DEST=GoogleDrive:Raspberry/Miolo /var/www/llm/deploy/raspberry/backup.sh >> $HOME/llm/backups/backup.log 2>&1
```

Variables: `MIOLO_DATA`, `BACKUP_DIR`, `RETENTION_DAYS`, `RCLONE_DEST`, `TELEGRAM_TOKEN_FILE` y `TELEGRAM_CHAT_FILE` (los valores por defecto están al principio del script). Para restaurar: detén `llm-webui`, descomprime `miolo_data_FECHA.tar.gz` dentro de `/var/www/llm` (recrea `data/`) y vuelve a arrancarlo.

## Versión de escritorio (Windows y Mac)

Para usar Miolo en un solo PC con Windows 10 u 11 (64 bits) no hace falta nada de lo anterior: descarga de [Releases](https://github.com/mgestal/miolo/releases) el instalador `Miolo-…-windows-x64-setup.exe` (se instala para tu usuario, sin permisos de administrador) o la versión portátil `…-portable.zip`. Como no está firmado, Windows puede mostrar «Windows protegió su PC»: «Más información» → «Ejecutar de todas formas».

- **Sin cuentas locales.** El servidor sólo escucha en `127.0.0.1`, comprueba la cabecera `Host` y exige un token aleatorio que el lanzador genera en cada arranque y sólo conoce su ventana (pywebview, con WebView2).
- **Servidor de uso (opcional):** en Menú → ⚙ Configuración → ☁ Servidor y cuenta se escribe la dirección de un servidor Miolo (no va en el código) y se entra con una cuenta de ese servidor. El PC sube su registro de uso (`/api/sync/usage`) y baja el de los otros equipos que usan las mismas claves, identificadas sólo por una huella HMAC-SHA256, para que los cupos y las estadísticas cuadren. Las preguntas siguen saliendo del PC con sus claves. El servidor guarda el último inicio de sesión de cada usuario; del token de cada equipo sólo guarda su SHA-256 (`data/devices.json`). Exige `https://` salvo en la red local o Tailscale.
- **Compartir el modelo (Miolo MyNetwork, opcional):** una vez conectado, al final de 🤖 Modelos → Modelo local, «Compartir mi modelo local con el servidor» (opciones en `data/share.json`). El equipo se anuncia con `POST /api/share/hello` (modelo, contexto, visión, estado), espera preguntas con `POST /api/share/next` (espera larga de 25 s) y devuelve la respuesta por trozos con `POST /api/share/chunk/<id>`; si el modelo está parado lo arranca. Se autentica con el mismo token de equipo. En el servidor, cada usuario elige qué modelos de casa usa (`data/mynetwork.json`). El uso se apunta en el servidor como uso local.
- **Usar Spark desde el escritorio:** con dirección y clave propias en ese equipo, va directo. Sin ellas, o si no llega a Spark, el servidor hace de puente con la cuenta de esa persona o la común. `POST /api/share/spark/models` da la lista y `POST /api/share/spark/chat/completions` pasa la pregunta a Spark y devuelve el SSE tal cual; `POST /api/share/spark/loaded` dice qué modelos están cargados. El modelo (también con Spark Auto) lo elige el escritorio, que es quien apunta el uso.
- **Usar MyNetwork desde el escritorio:** con el equipo conectado, el modo MyNetwork aparece en 🤖 Modelos. El escritorio prepara la pregunta (documentos, imágenes, enlaces, búsqueda y sus notas de memoria) y la manda con `POST /api/share/ask`; el servidor la responde como en la web con el usuario del equipo, sin usar al propio equipo, y la respuesta (SSE) llega tal cual al navegador. La lista y la elección van por `POST /api/share/home` y `/api/share/mine`. El uso lo apunta sólo el servidor.
- **Sincronizar datos (bajo demanda):** «Sincronizar ahora» abre un menú con casillas (sesiones, carpetas, plantillas, memoria y, para administradores, claves). El PC compara las versiones (`GET /api/sync/data`), baja y sube por partes lo que haya cambiado (`/api/sync/data/get` y `/put`) y aplica las mismas reglas en los dos lados: gana la versión más reciente, lo borrado se recuerda 60 días para que no vuelva, y una sesión cambiada en los dos sitios se conserva dos veces («copia del servidor»). Las claves (`/api/sync/keys`, sólo administradores) sólo se añaden donde falten.
- **Modelo local:** incluye llama.cpp en dos versiones (Vulkan y sólo procesador). Al arrancar se usa la de Vulkan si `llama-server --list-devices` encuentra alguna gráfica; se puede forzar en 🤖 Modelos. Los modelos se descargan desde la web (⬇ Descargar…).
- **Claves:** se escriben en Menú → ⚙ Configuración → 🔑 Claves de servicios y se guardan cifradas con DPAPI (sólo las puede leer ese usuario de Windows en ese PC). Nunca se devuelven a la página.
- **Avisos:** «Avisar al terminar» usa el propio Windows (botón de la barra de tareas que parpadea y notificación del sistema), porque WebView2 no deja a la página pedir permiso de notificaciones.
- **Versión nueva:** cada 6 horas como mucho se consulta GitHub Releases; si hay una más nueva aparece en el menú con un enlace a la descarga (no se actualiza sola). Las beta sólo avisan de versiones nuevas a quien ya usa una beta.
- **Datos:** `%LOCALAPPDATA%\Miolo` (`data`, `keys`, `models`, `miolo.log`). El desinstalador los conserva.

### Mac (chip Apple)

Descarga `Miolo-…-macos-arm64.dmg` de [Releases](https://github.com/mgestal/miolo/releases), ábrelo y arrastra Miolo a Aplicaciones. No está firmado por Apple (la cuenta de desarrollador es de pago), así que la primera vez hay que abrirlo con clic derecho → Abrir → Abrir (o Ajustes del Sistema → Privacidad y seguridad → «Abrir igualmente»). Todo lo anterior vale igual, con estas diferencias:

- **Dos motores locales:** llama.cpp con Metal (modelos `.gguf`, el mismo catálogo que en Windows) y **MLX** (formato de Apple, suele ir más rápido). En ⬇ Descargar… aparecen las dos listas; los modelos MLX se guardan en carpetas (`models/<autor>/<repositorio>`) y se eligen en 🤖 Modelos como cualquier otro. Cada archivo se comprueba con su SHA-256 y la revisión del repositorio de Hugging Face está fijada en `models_mlx.json`.
- **Servidor MLX:** `mlxserve.py` arranca mlx-lm (el mismo ejecutable con `--mlx-server`) con una clave aleatoria en cada arranque (variable de entorno, no en la línea de órdenes), sin cabeceras CORS, sin cargar otro modelo que el elegido y con `/health`, `/props` y `/metrics` compatibles con llama-server. Si Miolo se cierra de golpe, se cierra solo.
- **Claves:** ficheros con permisos 600 en `~/Library/Application Support/Miolo/keys`, como en el servidor.
- **Avisos:** el icono del Dock da un salto y macOS muestra una notificación.
- **Datos:** `~/Library/Application Support/Miolo`.

### Compilarla

La de Windows la compila [GitHub Actions](.github/workflows/windows.yml) en un equipo Windows: instala `desktop/requirements.txt`, descarga llama.cpp (versión fijada y comprobada con SHA-256), empaqueta con PyInstaller (`desktop/windows/miolo.spec`), ejecuta un autotest (`Miolo.exe --selftest`: servidor, token, PDF, claves cifradas, descarga del modelo más pequeño, llama.cpp y una respuesta) y crea el instalador con Inno Setup (`desktop/windows/miolo.iss`). Al subir una etiqueta `v*` publica el instalador y el zip en Releases (como pre-release si la etiqueta lleva «-», p. ej. `v2.0.0-beta.1`).

La de Mac la compila [macos.yml](.github/workflows/macos.yml) en un Mac de GitHub con chip Apple: instala `desktop/requirements-mac.txt` (con mlx y mlx-lm en versiones fijas), descarga llama.cpp para macOS (comprobado con SHA-256), empaqueta `Miolo.app` con PyInstaller (`desktop/mac/miolo.spec`), la firma «ad hoc», ejecuta el autotest (también con el modelo MLX más pequeño) y crea el `.dmg`. Las dos compilaciones suben sus archivos a la misma release.

Para probarla sin compilar en cualquier sistema (con pywebview instalado y llama.cpp en `desktop/llama/cpu/`):

```bash
pip install -r desktop/requirements.txt
MIOLO_LLAMA_DIR=/ruta/a/llama.cpp/build/bin python3 desktop/launcher.py
```

## Configuración por variables de entorno

Se definen con líneas `Environment=` en `llm-webui.service`:

| Variable | Por defecto | Uso |
|---|---|---|
| `WEBUI_HOST` / `WEBUI_PORT` | `127.0.0.1` / `8090` | Dirección de escucha de la web |
| `LLM_URL` | `http://127.0.0.1:8081` | llama-server |
| `LLM_SERVICE` | `llama-qwen.service` | Servicio systemd de usuario que arranca o para la web |
| `MODELS_DIR` | `~/llm/models` | Carpeta de los modelos. Las descargas van a `<autor>/<repositorio>/` (como en Hugging Face, para que otras aplicaciones puedan importarlos); también se leen los `.gguf` sueltos o en otras subcarpetas |
| `LLM_ENV_FILE` | `~/.config/llm-web/llama.env` | Donde la web escribe modelo, contexto e hilos para llama-server |
| `DATA_DIR` | `<carpeta de app.py>/data` | Datos de la aplicación |
| `IDLE_MINUTES` | `30` | Minutos sin uso antes de parar el modelo local (también se cambia en la web) |
| `INITIAL_USERS` | `admin:admin` | Usuarios creados en el primer arranque (`nombre:rol,…`) |
| `OPENROUTER_KEY_FILE`, `GEMINI_KEY_FILE`, `GROQ_KEY_FILE`, `NVIDIA_KEY_FILE`, `MERGE_KEY_FILE`, `CLOUDFLARE_KEY_FILE`, `CLOUDFLARE_ACCOUNT_FILE`, `SPARK_KEY_FILE`, `SPARK_URL_FILE`, `TAVILY_KEY_FILE` | `~/.config/llm-web/<proveedor>.key` (y `cloudflare.account` y `spark.url`) | Ubicación de cada clave |
| `TELEGRAM_TOKEN_FILE`, `TELEGRAM_CHAT_FILE` | (sin definir) | Activan los avisos por Telegram |
| `MIOLO_KEY_DIR` | `~/.config/llm-web` | Carpeta de las claves |
| `MIOLO_ENGINE` | `systemd` (`process` en escritorio) | Cómo se arranca llama-server: servicio systemd o proceso propio |
| `MIOLO_LLAMA_DIR` | (sin definir) | Con `MIOLO_ENGINE=process`: carpeta con `llama-server` (o subcarpetas `vulkan/` y `cpu/`) |
| `MIOLO_DESKTOP`, `MIOLO_DESKTOP_TOKEN` | (sin definir) | Los pone el lanzador de escritorio: un solo usuario y el token de la ventana |

## Actualizar

```bash
cd /var/www/llm && git pull
```

```bash
systemctl --user restart llm-webui.service
```

`data/` no está versionada, así que la actualización conserva usuarios, sesiones y estadísticas.

## Pruebas

```bash
python3 -m unittest discover -s tests -v
```

Sólo usan la biblioteca estándar (también las ejecuta `pytest`, si está instalado) y no tocan nada real: carpeta de claves vacía y temporal, sin conexión a los proveedores. Cubren la memoria personal (notas que se envían, 🔒 locales, límite de tokens, sugerencias repetidas), los estados de cada proveedor, la elección de Miolo automático (cupo, enfriamiento tras un error) el inicio de sesión (contraseña, cookie y bloqueo tras 8 fallos) lo que llega al modelo local (las notas de memoria, delante de la última pregunta) y Miolo MyNetwork (un servidor y varios escritorios: permisos, notas 🔒, cola, arranque del modelo al llegar una pregunta y preguntas desde otro escritorio), con un Miolo aparte en un puerto libre y un llama.cpp falso. Las compilaciones de Windows y Mac las ejecutan antes de empaquetar: si alguna falla, no se publica la versión.

Las del plugin de VS Code van aparte y necesitan Node.js:

```bash
cd vscode && node --test test/
```

## API para programas

Compatible con la de OpenAI, en `https://TU-SERVIDOR/miolo/api/v1`. La clave se crea en Menú → ⚙ Configuración → Claves para programas y va en `Authorization: Bearer miolo_…`.

| Ruta | Qué hace |
|---|---|
| `GET /models` | Modelos que puede usar esa persona. `where` dice dónde están: `local`, `own` (equipos propios) o `cloud` |
| `POST /chat/completions` | Pregunta, con o sin `stream`. Admite `messages` (también con imágenes), `max_tokens`, `temperature`, `top_p`, `stop`, `tools`, `tool_choice`, `parallel_tool_calls` y `reasoning_effort`. Lo demás se ignora |

- El modelo es uno de `/models`: `auto:code`, `local`, `sp:…`, `or:…`. Sin `model`, el que la persona tenga elegido en la web.
- No se usan la memoria, las carpetas, los enlaces ni la búsqueda en internet (salvo el perfil `auto:research`, que siempre busca).
- Con la cabecera `X-Miolo-Events: 1` se reciben también los avisos de Miolo (`llm_notice`, `llm_auto`…).
- El uso cuenta en las estadísticas y los cupos, como en la web.

## Añadir otro proveedor

En `providers.py`, crea una subclase de `Provider` con `id`, `prefix`, `name`, `key_file` y `base`. Si la API es compatible con OpenAI, normalmente basta con redefinir `fetch_models()` (lista y filtro de modelos) y, si hace falta, `build_body()`. Después regístrala en `init()`. Las clases `Groq` y `Nvidia` son buenos ejemplos.

## Ajustar Miolo automático

`router.py` puntúa cada modelo con una capacidad estimada (tabla `QUALITY`, expresiones regulares sobre el nombre; si nada coincide, se deduce del tamaño), una velocidad inicial por proveedor (`PROV_SPEED`) que se corrige con la medida real (espera hasta el primer token y tokens/s, guardados en `data/usage.jsonl` como `ttft` y `dur`) y el cupo que queda. Si existe `~/.config/llm-web/artificialanalysis.key` (clave gratuita de [Artificial Analysis](https://artificialanalysis.ai/), variable `AA_KEY_FILE`), los modelos que tienen allí *Intelligence Index* ≥ 10 toman la nota de ese índice (`6,3 + 0,053·índice`); el catálogo se descarga como mucho una vez al día (`data/aa_models.json`) y la página de detalles cita la fuente, como exige su licencia. Los botones 👍/👎 de cada respuesta ajustan esa nota con los votos de todos los usuarios (`data/feedback.json`): `2·(👍−👎)/(👍+👎+4)`, como mucho ±2. Para un modelo nuevo que destaque, basta con añadirlo a `QUALITY` (o a `CODE_STRONG` si es de programación). Los modelos que fallan quedan apartados un tiempo (`data/auto_cooldown.json`).

## Solución de problemas

- `journalctl --user -u llm-webui -f` y `journalctl --user -u llama-qwen -f` muestran los registros.
- **El modelo local responde basura:** comprueba la integridad del `.gguf` (por ejemplo, vuelve a descargarlo o compara el SHA256 con Hugging Face). En esta compilación de llama.cpp no uses `-lm none`.
- **«falta la clave»:** el fichero `.key` no existe o está vacío, o no se reinició el servicio.
- **Error 429 en modelos gratuitos:** el cupo compartido está saturado. Espera o elige otro modelo.
- Las peticiones a los proveedores llevan el User-Agent `llm-raspberry-pi/1.0`, porque algunos bloquean el de Python por defecto.

## Licencia

[MIT](LICENSE). Incluye KaTeX (MIT, © Khan Academy y colaboradores) en `vendor/`.
