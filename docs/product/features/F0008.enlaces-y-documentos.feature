# language: es
# Alcance del producto: [Funciones](../../../AGENTS.md#funciones)
@F0008
Característica: Enlaces y documentos
  Como persona usuaria
  Quiero preguntar sobre una página o un fichero
  Para no tener que copiar su texto

  Regla: Miolo debe descargar un enlace sólo si su dirección es pública, con un máximo de 3 enlaces por pregunta y 8 MB por enlace

    @SC0024
    Escenario: Dirección de la red local
      Dado una sesión con los enlaces activados
      Cuando pego la dirección de un equipo de la red local
      Entonces Miolo no la descarga

  Regla: Un documento debe reconocerse por su contenido y no por su nombre

    @SC0025
    Escenario: Formatos admitidos
      Dado un fichero PDF, Word (.docx) o LibreOffice (.odt)
      Cuando lo adjunto a la pregunta
      Entonces el modelo recibe su texto

    @SC0026
    Escenario: Word antiguo
      Dado un fichero .doc
      Cuando lo adjunto
      Entonces Miolo me pide que lo guarde como .docx
