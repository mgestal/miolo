# language: es
# Alcance del producto: [Funciones](../../../AGENTS.md#funciones)
@F0003
Característica: Consenso
  Como persona usuaria
  Quiero preguntar a varios modelos a la vez
  Para saber en qué coinciden y en qué no

  Regla: Un modelo debe redactar la respuesta común sólo si han respondido dos o más

    @SC0006
    Escenario: Respuesta común
      Dado tres modelos disponibles
      Cuando pregunto con Miolo Consensus
      Entonces recibo una respuesta común que señala las discrepancias
      Y puedo desplegar la respuesta de cada modelo

    @SC0007
    Escenario: Un solo modelo de Spark
      Dado que Spark sólo tiene un modelo visible
      Cuando pregunto con Spark Consensus
      Entonces responde ese modelo
      Y Miolo indica que no hay consenso

  Regla: Spark Consensus debe usar sólo modelos de Spark

    @SC0008
    Escenario: Elegir quién participa
      Dado que el administrador ha marcado dos modelos y cuál redacta
      Cuando pregunto con Spark Consensus
      Entonces responden esos dos modelos
      Y redacta el que ha marcado
