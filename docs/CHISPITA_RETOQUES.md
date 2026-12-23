# Retoques

Lo mediano y chico que quedó de la revisión crítica. Manda la misma regla: `NUNCA_MENTIR.md`.

**Ya estaba resuelto en la rama anterior** (comprobado, sin cambios o con un detalle)
- `\---` en un árbol de Windows, el motivo cuando falla una instalación, arrancar sin permiso en su carpeta, pedir el nombre antes de "Ir a esta versión", espacios por guiones, "Guardar resultado" con la carpeta.

**Dos a la vez**
- Se esperan aunque a una le falle un lugar de la traba, y también al deshacer o cambiar de versión. Dos ventanas no se pisan lo anotado.
- Bajar un repo se hace aparte y recién entero va a su lugar. Antes, si fallaba, vaciaba la carpeta aunque lo de adentro fuera tuyo.

**Deshacer**
- Reintentar deja todo como antes, sin carpetas de más, y guarda cada versión tuya por separado.
- Si no es lo último (papelera, u otra versión de git), lo dice. Lo hecho en otra versión se deshace desde esa versión.
- Lo deshecho se puede volver a pegar sin que pregunte, también si se deshizo por consola.

**La ventana**
- La carpeta del proyecto va primero en el título.
- "Cancelar" solo aparece en lecturas que no escriben nada.
- La configuración que quedó en la carpeta desde donde se abría antes pasa a la del programa. Si ya hay una, no la toca.
- En inglés: la guía completa, las capturas y "(no ext)".

**El README** dice dónde quedan las copias, cuánto ocupan y qué conviene mirar antes de borrarlas.

**Cómo se comprueba**
- `pruebas/test_retoques.py` y `test_retoques_ventana.py`: cada cosa, una por una, incluidos los errores que encontró un revisor que no escribió los arreglos.
- 20.000 respuestas al azar sin fallas (`python pruebas/test_al_azar.py 20000`).

ESTADO: TERMINADA
