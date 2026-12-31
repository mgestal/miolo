# language: es
# Alcance del producto: [Funciones](../../../AGENTS.md#funciones)
@F0010
Característica: Claves y proveedores
  Como administrador
  Quiero decidir qué servicios se usan
  Para controlar adónde van las preguntas

  Regla: Una clave debe aceptarse en el servidor sólo por HTTPS, por Tailscale o desde la red local

    @SC0029
    Escenario: Conexión no segura
      Dado un administrador que entra por HTTP desde internet
      Cuando escribe una clave
      Entonces Miolo la rechaza y explica el motivo

  Regla: Un proveedor desinstalado debe desaparecer sin perder su clave

    @SC0030
    Escenario: Desinstalar y volver a instalar
      Dado un proveedor con clave
      Cuando el administrador lo desinstala
      Entonces sus modelos desaparecen para todas las personas
      Y al instalarlo otra vez funciona sin escribir la clave
