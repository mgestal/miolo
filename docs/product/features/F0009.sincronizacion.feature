# language: es
# Alcance del producto: [Funciones](../../../AGENTS.md#funciones)
@F0009
Característica: Sincronización
  Como persona con Miolo de escritorio
  Quiero llevar mis sesiones al servidor y traer las de allí
  Para seguir una conversación en otro equipo

  Regla: Una sesión que ha cambiado en los dos lados debe conservar las dos versiones

    @SC0027
    Escenario: Cambio en los dos lados
      Dado una sesión cambiada en el equipo y en el servidor
      Cuando sincronizo
      Entonces conservo la mía
      Y la del servidor se guarda como copia

  Regla: Lo borrado en un lado debe borrarse en el otro si se sincroniza antes de 60 días

    @SC0028
    Escenario: Borrar una sesión
      Dado una sesión que está en los dos lados
      Cuando la borro en el equipo y sincronizo
      Entonces desaparece también del servidor
