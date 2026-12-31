# language: es
# Alcance del producto: [Funciones](../../../AGENTS.md#funciones)
@F0002
Característica: Miolo automático
  Como persona usuaria
  Quiero que Miolo elija el modelo en cada pregunta
  Para recibir una buena respuesta sin conocer los modelos ni los cupos

  Regla: Miolo automático debe usar un proveedor sólo si está disponible y en estado automático

    @SC0004
    Escenario: No usar un proveedor manual
      Dado un proveedor con clave y en estado «Sólo a mano»
      Cuando pregunto con Miolo automático
      Entonces no responde ningún modelo de ese proveedor

  Regla: Un modelo que falla debe quedar apartado un tiempo

    @SC0005
    Escenario: Pasar al siguiente modelo
      Dado que el modelo elegido devuelve un error
      Cuando pregunto con Miolo automático
      Entonces responde el siguiente de la lista
      Y debajo de la respuesta veo qué modelo ha contestado y por qué
