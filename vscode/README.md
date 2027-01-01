# Miolo para VS Code

Chat y edición de código con los modelos de tu [Miolo](https://github.com/mgestal/miolo): los de tus equipos, Spark y los gratuitos en la nube. Las claves de los proveedores se quedan en Miolo.

- **Chat** en la barra lateral, con el código que adjuntes. Cada bloque de la respuesta se puede copiar, insertar o aplicar.
- **Abrir en el editor:** el botón de arriba a la derecha del chat lo abre en una pestaña grande. Es la misma conversación que en la barra lateral, y los cambios propuestos salen al lado.
- **Citar archivos:** escribe `@` y parte del nombre, y elige uno de la lista. Queda adjunto a la pregunta.
- **Imágenes:** pégalas en la caja de texto, hasta 4 por pregunta. El modelo tiene que verlas; los automáticos buscan uno que pueda. En las conversaciones guardadas queda sólo la miniatura.
- **Límites:** debajo del modelo sale lo que queda de su cupo, si Miolo lo sabe. Con «Proyecto», cada paso es una petición.
- **Historial:** **+** empieza otra conversación y el reloj enseña las anteriores de esa carpeta, para retomarlas o borrarlas. Se guardan en VS Code, no en Miolo: las 30 últimas, o menos si son muy largas.
- **Proyecto:** con esa casilla marcada, el modelo busca y lee en la carpeta abierta, propone cambios en varios archivos y ejecuta órdenes. El chat enseña cada paso. Aceptas o rechazas cada cambio y cada orden. Si no hay ninguna carpeta abierta, en su lugar sale **Abrir carpeta…**.
- **Botón derecho → Miolo:** explicar, buscar errores, escribir pruebas o preguntar sobre lo seleccionado.
- **Bombilla → Corregir con Miolo:** en un error o un aviso del editor, propone su corrección. Gasta una sola petición y vale cualquier modelo.
- **Editar con instrucciones** (`Ctrl+Alt+M`, `Cmd+Alt+M` en Mac): dices qué cambiar y ves las diferencias. Nada cambia hasta que pulsas **Aceptar**.

Cómo se conecta y se usa: [manual de Miolo, «VS Code y otros programas»](https://github.com/mgestal/miolo/blob/main/manual/index.html). Necesita Miolo 2.0.16 o posterior; los límites y el aviso de modelos que no ven imágenes, la 2.0.17.

## Instalar

Todavía no está en el Marketplace:

1. Descarga [`miolo-vscode.vsix`](miolo-vscode.vsix).
2. En VS Code, abre Extensiones, pulsa `⋯` y elige **Instalar desde VSIX…**.

Si trabajas por SSH, instálalo también en el equipo remoto: VS Code lo ofrece en Extensiones. Al actualizar, hazlo en los dos sitios. Así las órdenes se ejecutan donde está el código. La dirección de Miolo tiene que funcionar desde ese equipo.

## Trabajar con el proyecto

- **Modelo:** tiene que admitir *herramientas*. Si no las admite, desmarca «Proyecto». Los de consenso nunca las usan.
- **Qué ve:** los archivos de la carpeta abierta, sin los que excluye `.gitignore`, `node_modules`, `.git` ni los enlaces simbólicos.
- **Cambios:** se abre la comparación de cada archivo y decides con los botones del chat o con ✓ y ✗. Al aceptar, el archivo se guarda, salvo que ya tuviera cambios tuyos sin guardar.
- **Deshacer los cambios:** el botón de debajo de la respuesta deja sus archivos como estaban y borra los que creó. No toca los que han cambiado después, ni lo que hayan hecho las órdenes. Sólo está mientras no cierres VS Code ni cambies de conversación.
- **Instrucciones del proyecto:** si en la carpeta hay un `AGENTS.md` o, si no, un `CLAUDE.md`, el modelo lo recibe con cada pregunta, y la respuesta lo dice. No se usa si lo excluye `.gitignore` o si la carpeta no es de confianza.
- **Errores del editor:** el modelo puede ver los del panel Problemas, y se entera de los que produce cada cambio suyo.
- **Órdenes:** ves la orden entera antes de que se ejecute. «Ejecutar siempre» vale para esa misma orden en esa conversación. Lo que escribe sale en Salida → Miolo: órdenes. A los 5 minutos se para. No hay órdenes en carpetas que no sean de confianza.
- **Límite:** 30 pasos por respuesta. Escribe «sigue» para continuar.

> Una orden permitida puede hacer lo mismo que tú en una terminal, también fuera de la carpeta. Léela antes de aceptarla.

## Qué se envía

Sin «Proyecto», sólo el código y las imágenes que adjuntas o seleccionas, tu pregunta y el nombre del archivo. Con «Proyecto», además, las instrucciones del proyecto, la lista de archivos, los errores que señala el editor, lo que el modelo lea y lo que escriban las órdenes. Si el modelo está en internet, pide permiso la primera vez en cada proyecto. «Editar con instrucciones» añade las líneas de alrededor. Debajo de la caja de texto pone si el modelo elegido está en tus equipos o sale a internet. Con archivos que suelen tener contraseñas (`.env`, `*.key`…) pregunta antes.

La dirección y la clave se guardan en el almacén de secretos de VS Code. La conversación, en el espacio de trabajo.

## Desarrollo

Es JavaScript sin dependencias ni compilación. `F5` en VS Code, con esta carpeta abierta, lanza una ventana de prueba.

| Fichero | Qué es |
|---|---|
| `extension.js` | Órdenes, chat y propuestas de cambio |
| `api.js` | Conexión con Miolo (`/api/v1`) |
| `agent.js` | Herramientas del modelo: leer, cambiar y ejecutar, con sus permisos |
| `project.js` | Qué archivos puede ver (`.gitignore`) y cómo se le enseñan |
| `edits.js` | De la respuesta del modelo al texto nuevo del archivo |
| `media/` | Panel del chat e iconos |

```bash
node --test test/
```

Si cambias el plugin, sube `version` en `package.json` y vuelve a crear el paquete, que va en el repositorio (hace falta Node.js):

```bash
npm run package
```
