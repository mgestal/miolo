# Miolo — Hallazgos

> Qué está mal o puede mejorar en Miolo. Borra cada hallazgo cuando su corrección pase la verificación, o cuando se decida no corregirlo.

## Riesgo

> [!WARNING]
> Ahora funciona, pero puede fallar.

### Spark no se ha probado con todos los servidores que admite

- **Encontrado por:** revisión de un agente.
- **Efecto:** LM Studio, vLLM y un Ollama independiente pueden fallar. Sólo se han probado un Open WebUI real y servidores simulados.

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
