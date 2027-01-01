# language: es
# Alcance del producto: [Funciones](../../../AGENTS.md#funciones)
@F0011
Característica: Programas externos
  Como persona usuaria
  Quiero usar mis modelos de Miolo desde VS Code y otros programas
  Para programar sin dar las claves de los proveedores a cada programa

  Regla: Una clave de programa sólo debe servir para preguntar

    @SC0031
    Escenario: Crear una clave
      Dado una persona con sesión de acceso
      Cuando crea una clave para un programa
      Entonces Miolo la muestra una sola vez
      Y sólo guarda su huella

    @SC0032
    Escenario: Usar la clave fuera de su alcance
      Dado un programa con una clave válida
      Cuando pide las sesiones de la persona
      Entonces Miolo rechaza la petición

    @SC0033
    Escenario: Dejar de confiar en un programa
      Dado un programa con una clave
      Cuando la persona la borra, o el administrador restablece su contraseña
      Entonces el programa no puede preguntar más

  Regla: Un programa debe recibir respuestas como las de la API de OpenAI

    @SC0034
    Escenario: Usar herramientas
      Dado un programa que ofrece herramientas al modelo
      Cuando el modelo pide una
      Entonces el programa recibe la petición y puede devolver el resultado

    @SC0035
    Escenario: Falla el proveedor
      Dado un modelo cuyo proveedor rechaza la clave del servidor
      Cuando un programa pregunta
      Entonces recibe un error en español que no culpa a su clave

  Regla: El plugin de VS Code no debe cambiar un archivo sin permiso

    @SC0036
    Escenario: Revisar un cambio
      Dado un archivo abierto en VS Code
      Cuando la persona pide un cambio
      Entonces ve las diferencias y puede aceptarlas o rechazarlas

    @SC0037
    Escenario: El archivo cambia mientras tanto
      Dado un cambio propuesto
      Cuando el archivo se modifica antes de aceptarlo
      Entonces el plugin no aplica el cambio y avisa

    @SC0038
    Escenario: Archivo con claves
      Dado un archivo que suele guardar contraseñas, como «.env»
      Cuando la persona lo envía
      Entonces el plugin pide confirmación antes de enviarlo

  Regla: El plugin de VS Code sólo debe ver la carpeta abierta

    @SC0039
    Escenario: Preguntar por el proyecto
      Dado una carpeta abierta en VS Code y «Proyecto» marcado
      Cuando la persona pregunta dónde está algo
      Entonces el modelo busca y lee los archivos que necesita
      Y el chat enseña cuáles ha leído

    @SC0044
    Escenario: Ninguna carpeta abierta
      Dado VS Code sin ninguna carpeta abierta
      Cuando la persona abre el chat
      Entonces en lugar de «Proyecto» sale «Abrir carpeta…»

    @SC0040
    Escenario: Archivo fuera del alcance
      Dado un archivo que está fuera de la carpeta, excluido por «.gitignore» o detrás de un enlace simbólico
      Cuando el modelo pide leerlo o cambiarlo
      Entonces el plugin no se lo da

    @SC0041
    Escenario: Modelo en internet
      Dado un modelo que no está en los equipos de la persona
      Cuando pide por primera vez algo del proyecto
      Entonces el plugin pide permiso antes de enviarlo

    @SC0053
    Escenario: Instrucciones del proyecto
      Dado una carpeta de confianza con «AGENTS.md» o «CLAUDE.md» y «Proyecto» marcado
      Cuando la persona pregunta
      Entonces el modelo recibe esas instrucciones
      Y la respuesta dice qué archivo ha usado

    @SC0054
    Escenario: Instrucciones que no se pueden enviar
      Dado un archivo de instrucciones excluido por «.gitignore», o un modelo en internet sin permiso para ver el proyecto
      Cuando la persona pregunta
      Entonces el plugin no envía las instrucciones

    @SC0055
    Escenario: Citar un archivo
      Dado una carpeta abierta en VS Code
      Cuando la persona escribe «@» y elige un archivo
      Entonces el archivo queda adjunto a la pregunta
      Y la lista sólo enseña los archivos que el modelo puede ver

  Regla: El modelo no debe cambiar archivos ni ejecutar órdenes sin permiso

    @SC0042
    Escenario: Cambiar varios archivos
      Dado una petición que afecta a varios archivos
      Cuando el modelo propone los cambios
      Entonces la persona acepta o rechaza las diferencias de cada archivo
      Y el modelo sabe cuáles ha aceptado

    @SC0043
    Escenario: Ejecutar una orden
      Dado un proyecto de confianza
      Cuando el modelo quiere ejecutar una orden
      Entonces la persona la ve entera y decide si se ejecuta
      Y se ejecuta en el equipo donde está el código

    @SC0056
    Escenario: Deshacer los cambios de una respuesta
      Dado una respuesta con cambios aceptados en varios archivos
      Cuando la persona pulsa «Deshacer los cambios» y lo confirma
      Entonces esos archivos vuelven a como estaban y los que creó se borran
      Y el modelo lo sabe en la pregunta siguiente

    @SC0057
    Escenario: Deshacer un archivo que ha cambiado después
      Dado un archivo que se ha modificado después de aceptar el cambio
      Cuando la persona deshace los cambios de la respuesta
      Entonces ese archivo no se toca y el plugin lo dice

  Regla: El modelo debe conocer los errores que señala el editor

    @SC0058
    Escenario: Un cambio produce un error
      Dado un archivo de un lenguaje que VS Code sabe analizar
      Cuando la persona acepta un cambio que produce un error
      Entonces el modelo recibe el error nuevo sin pedirlo

    @SC0059
    Escenario: Corregir desde la bombilla
      Dado un error o un aviso señalado en el editor
      Cuando la persona elige «Corregir con Miolo» en la bombilla
      Entonces ve el cambio propuesto y puede aceptarlo o rechazarlo

  Regla: Las imágenes pegadas en VS Code sólo deben ir a modelos que las vean

    @SC0047
    Escenario: Pegar una imagen
      Dado una imagen en el portapapeles
      Cuando la persona la pega en la caja de texto
      Entonces ve una miniatura que puede quitar
      Y el modelo recibe la imagen con la pregunta

    @SC0048
    Escenario: Modelo que no ve imágenes
      Dado una imagen adjunta y un modelo que no admite imágenes
      Cuando la persona envía la pregunta
      Entonces el plugin avisa y no la envía

    @SC0049
    Escenario: Imagen de una conversación guardada
      Dado una conversación con una imagen
      Cuando se guarda
      Entonces queda la miniatura y no la imagen entera
      Y al retomarla el modelo sabe que ya no la tiene

  Regla: El chat de VS Code debe decir cuántas peticiones quedan, si se sabe

    @SC0050
    Escenario: Modelo con cupo
      Dado un modelo de la nube con un cupo conocido
      Cuando la persona lo elige o termina una respuesta
      Entonces ve cuántas peticiones quedan y si la cifra es aproximada
      Y el aviso cambia de color cuando quedan pocas

    @SC0051
    Escenario: Modelo automático
      Dado un modelo automático de la nube
      Cuando responde
      Entonces el cupo que se ve es el del modelo que ha respondido

    @SC0052
    Escenario: Modelo sin cupo
      Dado un modelo de Spark o de los equipos de la persona
      Cuando la persona lo elige
      Entonces ve que no tiene límite de peticiones

  Regla: El chat de VS Code debe poder usarse en la zona del editor

    @SC0061
    Escenario: Abrir el chat en el editor
      Dado una conversación en la barra lateral
      Cuando la persona pulsa «Abrir en el editor»
      Entonces la misma conversación sale en una pestaña
      Y lo que pregunta en un sitio se ve en los dos

    @SC0062
    Escenario: Cambio propuesto con el chat en el editor
      Dado el chat abierto en una pestaña
      Cuando el modelo propone un cambio
      Entonces las diferencias se abren al lado, sin tapar el chat

  Regla: El plugin de VS Code no debe perder conversaciones al empezar otra

    @SC0045
    Escenario: Volver a una conversación anterior
      Dado una conversación en el chat de una carpeta
      Cuando la persona empieza otra
      Entonces la anterior queda en el historial de esa carpeta
      Y puede retomarla o borrarla

    @SC0046
    Escenario: Historial lleno
      Dado 30 conversaciones en el historial de una carpeta
      Cuando se guarda otra
      Entonces se quita la más antigua
