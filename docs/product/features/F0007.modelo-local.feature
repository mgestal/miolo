# language: es
# Alcance del producto: [Funciones](../../../AGENTS.md#funciones)
@F0007
Característica: Modelo local
  Como persona usuaria
  Quiero preguntar a un modelo de este equipo
  Para que el texto no salga de él

  Regla: El modelo local debe pararse tras un tiempo sin uso, que es de 30 minutos si no se cambia

    @SC0022
    Escenario: Parada automática
      Dado un modelo local en marcha
      Cuando pasa ese tiempo sin preguntas
      Entonces Miolo lo para y libera la memoria

  Regla: Un modelo descargado debe usarse sólo si su suma SHA-256 es correcta

    @SC0023
    Escenario: Descarga dañada
      Dado un modelo del catálogo de Miolo
      Cuando el fichero descargado no coincide con su suma
      Entonces Miolo no lo añade a la lista de modelos
