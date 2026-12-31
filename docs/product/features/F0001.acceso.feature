# language: es
# Alcance del producto: [Funciones](../../../AGENTS.md#funciones)
@F0001
Característica: Acceso
  Como persona usuaria del servidor
  Quiero entrar en Miolo con mi contraseña
  Para que sólo yo vea mis sesiones

  Regla: El acceso debe bloquearse durante 15 minutos si hay 8 fallos desde una dirección o 10 con un usuario

    @SC0001
    Escenario: Rechazar una contraseña incorrecta
      Dado una persona registrada sin sesión de acceso
      Cuando escribe una contraseña incorrecta
      Entonces Miolo rechaza el acceso
      Y no crea ninguna sesión de acceso

    @SC0002
    Escenario: Bloquear tras muchos fallos
      Dado 8 fallos desde la misma dirección en los últimos 15 minutos
      Cuando se intenta entrar otra vez desde ella
      Entonces Miolo rechaza el intento sin mirar la contraseña

  Regla: Una persona nueva debe cambiar su contraseña antes de usar Miolo

    @SC0003
    Escenario: Primer acceso
      Dado una persona nueva con la contraseña que le han dado
      Cuando entra por primera vez
      Entonces Miolo sólo le deja elegir otra contraseña de 6 caracteres como mínimo
