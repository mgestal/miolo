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
