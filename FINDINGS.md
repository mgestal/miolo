# Miolo — Hallazgos

> Qué está mal o puede mejorar en Miolo. Borra cada hallazgo cuando su corrección pase la verificación, o cuando se decida no corregirlo.

## Riesgo

> [!WARNING]
> Ahora funciona, pero puede fallar.

### Spark no se ha probado con todos los servidores que admite

- **Encontrado por:** revisión de un agente.
- **Efecto:** LM Studio, vLLM y un Ollama independiente pueden fallar. Sólo se han probado un Open WebUI real y servidores simulados.

### Las herramientas de los programas externos sólo se han probado con un modelo real

- **Encontrado por:** pruebas de un agente: el plugin con `gemma4:31b` en Spark (bien) y Cline con un modelo simulado.
- **Efecto:** un modelo gratuito de la nube puede no admitir herramientas o usarlas mal. Con Cline, Gemini 3 puede fallar en el segundo paso, porque exige que el programa le devuelva una firma. El plugin la devuelve, pero no se ha probado con Gemini.

### Las órdenes del plugin de VS Code no se han probado en Windows, en Mac ni por SSH

- **Encontrado por:** revisión de un agente. Por SSH sólo se ha usado el chat.
- **Efecto:** ejecutar y parar órdenes usa código distinto en Windows. En una orden de Windows, las letras con tilde pueden salir mal.

### Los enlaces a un apartado del manual no llegan a su sitio

- **Encontrado por:** abrir `manual/#vscode`, `#faq` y `#escritorio` en Chromium.
- **Efecto:** la página se queda muy por encima del apartado. Puede deberse a las imágenes, que se cargan al bajar y no tienen su tamaño puesto.

### La interfaz no tiene pruebas automáticas

- **Encontrado por:** revisión de un agente.
- **Efecto:** un cambio en `index.html` puede romper una pantalla sin que falle ninguna prueba.

### La detección de preguntas médicas se equivoca a veces

- **Encontrado por:** medición con 44 preguntas nuevas: 28 aciertos con palabras y 38 con ayuda de un modelo ligero.
- **Efecto:** Spark Auto envía algunas preguntas médicas a un modelo general.

## Deuda

> [!NOTE]
> Funciona, pero cada cambio cuesta más.

- `app.py` e `index.html` tienen más de 4.000 líneas cada uno. **Encontrado por:** revisión de un agente.
- Las capturas 14, 15, 24 y 30 del manual muestran la ventana Modelos sin el apartado Spark. **Encontrado por:** revisión de un agente.
