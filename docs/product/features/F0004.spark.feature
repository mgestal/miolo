# language: es
# Alcance del producto: [Funciones](../../../AGENTS.md#funciones)
@F0004
Característica: Spark
  Como persona usuaria
  Quiero usar los modelos de un equipo propio
  Para no depender de los cupos de la nube

  Regla: Spark debe usarse con la cuenta común sólo si la persona no tiene la suya y el administrador lo permite

    @SC0009
    Escenario: Usar la cuenta común
      Dado una persona sin clave propia
      Y que el administrador deja usar la cuenta común
      Cuando elige un modelo de Spark
      Entonces la pregunta va con la cuenta común

    @SC0010
    Escenario: Sin acceso
      Dado una persona sin clave propia
      Y que la cuenta común está desactivada
      Cuando abre el apartado Spark de Modelos
      Entonces ve que falta su clave y un botón para configurarla

    @SC0011
    Escenario: Usar la cuenta propia
      Dado una persona que ha guardado su clave
      Cuando abre el apartado Spark
      Entonces ve sólo los modelos que permite su cuenta

  Regla: Spark Auto debe enviar una pregunta médica a un modelo de medicina si hay uno

    @SC0012
    Escenario: Pregunta médica y su seguimiento
      Dado que Spark tiene un modelo general y uno de medicina
      Cuando pregunto por una fisura en un dedo del pie
      Y después pregunto «¿y cuánto tarda en curar?»
      Entonces el modelo de medicina responde a las dos

  Regla: El escritorio debe conectarse directamente sólo si tiene dirección y clave propias y llega a Spark

    @SC0013
    Escenario: Conexión directa
      Dado un Miolo de escritorio con dirección y clave de Spark
      Cuando pregunta a un modelo de Spark
      Entonces la pregunta no pasa por el servidor Miolo

    @SC0014
    Escenario: A través del servidor
      Dado un Miolo de escritorio conectado a un servidor Miolo
      Y que ese equipo no llega a Spark
      Cuando pregunta a un modelo de Spark
      Entonces el servidor hace de puente

  Regla: Los ajustes de Auto y Consensus deben cambiarse sólo por el administrador

    @SC0015
    Escenario: Guardar los ajustes aparte de la conexión
      Dado que el administrador ha marcado quién redacta el consenso
      Cuando guarda otro nombre en la conexión de Spark
      Entonces el modelo que redacta no cambia

  Regla: «Actualizar lista» debe consultar a Spark al momento y decir por qué falla

    @SC0060
    Escenario: Clave rechazada y corregida
      Dado que Spark rechaza la clave guardada
      Cuando pulso «Actualizar lista»
      Entonces el aviso dice que se ha rechazado la clave
      Y al corregirla y volver a pulsar salen los modelos sin esperar
