# language: es
# Alcance del producto: [Funciones](../../../AGENTS.md#funciones)
@F0006
Característica: Memoria personal
  Como persona usuaria
  Quiero guardar notas sobre mí
  Para no repetir mis datos en cada pregunta

  Regla: Las notas deben enviarse sólo si la memoria está activada en la sesión, y hasta 800 tokens

    @SC0019
    Escenario: Notas fijas y relacionadas
      Dado una sesión con la memoria activada
      Cuando pregunto algo
      Entonces el modelo recibe las notas fijas y las que tienen relación con la pregunta

  Regla: Una nota 🔒 debe enviarse sólo a un modelo local o a un equipo del dueño de la nota

    @SC0020
    Escenario: Nota privada y modelo en la nube
      Dado una nota 🔒 relacionada con la pregunta
      Cuando pregunto a un modelo en la nube o de Spark
      Entonces la nota no se envía
      Y Miolo indica cuántas notas no ha enviado

  Regla: Una nota propuesta por Miolo debe guardarse sólo si la persona la acepta

    @SC0021
    Escenario: Rechazar una propuesta
      Dado que Miolo propone una nota
      Cuando la rechazo
      Entonces no se guarda
      Y Miolo no la vuelve a proponer
