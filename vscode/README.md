# Miolo para VS Code

Chat y edición de código con los modelos de tu [Miolo](https://github.com/mgestal/miolo): los de tus equipos, Spark y los gratuitos en la nube. Las claves de los proveedores se quedan en Miolo.

- **Chat** en la barra lateral, con el código que adjuntes. Cada bloque de la respuesta se puede copiar, insertar o aplicar.
- **Botón derecho → Miolo:** explicar, buscar errores, escribir pruebas o preguntar sobre lo seleccionado.
- **Editar con instrucciones** (`Ctrl+Alt+M`, `Cmd+Alt+M` en Mac): dices qué cambiar y ves las diferencias. Nada cambia hasta que pulsas **Aceptar**.

Cómo se conecta y se usa: [manual de Miolo, «VS Code y otros programas»](https://github.com/mgestal/miolo/blob/main/manual/index.html). Necesita Miolo 2.0.16 o posterior.

## Instalar

Todavía no está en el Marketplace:

1. Descarga [`miolo-vscode.vsix`](miolo-vscode.vsix).
2. En VS Code, abre Extensiones, pulsa `⋯` y elige **Instalar desde VSIX…**.

## Qué se envía

Sólo el código que adjuntas o seleccionas, tu pregunta y el nombre del archivo. «Editar con instrucciones» añade las líneas de alrededor. Debajo de la caja de texto pone si el modelo elegido está en tus equipos o sale a internet. Con archivos que suelen tener contraseñas (`.env`, `*.key`…) pregunta antes.

La dirección y la clave se guardan en el almacén de secretos de VS Code. La conversación, en el espacio de trabajo.

## Desarrollo

Es JavaScript sin dependencias ni compilación. `F5` en VS Code, con esta carpeta abierta, lanza una ventana de prueba.

| Fichero | Qué es |
|---|---|
| `extension.js` | Órdenes, chat y propuestas de cambio |
| `api.js` | Conexión con Miolo (`/api/v1`) |
| `edits.js` | De la respuesta del modelo al texto nuevo del archivo |
| `media/` | Panel del chat e iconos |

```bash
node --test test/
```

Si cambias el plugin, sube `version` en `package.json` y vuelve a crear el paquete, que va en el repositorio (hace falta Node.js):

```bash
npm run package
```
