# Nunca mentir

La regla que manda: Chispita no dice que salió bien si no hizo exactamente lo pedido, ni hace más de lo pedido. Ante la duda frena todo, no toca nada y deja un texto listo para que la IA se corrija.

**Cómo se cumple**
- Primero prueba todos los cambios en memoria. Si uno no se puede hacer o no se entiende, no hace ninguno.
- Todo lo que parece un comando y no se entiende frena. Lo mismo una opción o un renglón que ese comando no usa.
- Al terminar mira los archivos: si alguno no quedó como se había calculado, lo dice.
- Hay una sola señal de éxito (`bien`, en `procesar_supertexto`). La ventana, la consola y la conexión con Claude la usan; que no haya errores en pantalla no alcanza.
- Si el programa se corta, la ventana lo muestra como error y ofrece deshacer.

**Lo que se tolera, y sigue igual**
- Adornos de los chats, numeración, negrita, un `ELIMINAR` sin cierre, ensayos.
- Si de varios archivos para mover, renombrar o tirar falla uno, los otros van igual, pero dice que faltó algo.

**Cómo se comprueba**
- `pruebas/test_nunca_mentir.py` y `test_nunca_mentir_ventana.py`: cada error que hubo, uno por uno.
- `pruebas/test_al_azar.py`: respuestas inventadas con los errores típicos de los chatbots; compara lo que Chispita dijo con lo que pasó en la carpeta. Con `python pruebas/test_al_azar.py 20000` se prueban muchas más.

**Si se agrega un comando**
- Anotar en `USA` (`chispita_core/ops.py`) qué opciones acepta, y sumarlo a la prueba al azar.

ESTADO: TERMINADA
