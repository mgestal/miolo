# language: es
# Alcance del producto: [Funciones](../../../AGENTS.md#funciones)
@F0005
Característica: Miolo MyNetwork
  Como persona usuaria
  Quiero usar los modelos de los equipos de casa
  Para preguntar sin enviar nada a la nube

  Regla: Un equipo debe recibir preguntas de otra persona sólo si su dueño lo comparte con todos y ella lo elige

    @SC0016
    Escenario: Equipo de otra persona
      Dado un equipo que su dueño comparte con todos
      Cuando otra persona abre MyNetwork por primera vez
      Entonces ve ese equipo sin marcar

  Regla: Un equipo debe tener como máximo 5 preguntas en cola

    @SC0017
    Escenario: Equipo ocupado
      Dado un equipo que está respondiendo
      Cuando llega otra pregunta
      Entonces espera su turno
      Y la persona ve cuántas tiene delante

  Regla: El modelo debe arrancar al llegar una pregunta si está parado

    @SC0018
    Escenario: Modelo parado
      Dado un equipo que comparte con su modelo parado
      Cuando llega una pregunta
      Entonces el equipo arranca el modelo y responde
