# ¿Chispita ahorra tokens?

**A medias. La versión 2.1 no ahorraba; la 2.2 sí, pero para explorar, no para todo.**

- **Para mirar un proyecto** gasta entre 2 y 13 veces menos que las herramientas que Claude usa por defecto, y casi 50 veces menos con una escena de Godot. Si Claude elige el mejor comando de consola, la ventaja baja, y al buscar es un empate.
- **Para leer y editar código** casi no hay diferencia. Ahí conviene que Claude use lo suyo.
- **La 2.1 a menudo gastaba más**: su forma normal de mostrar un proyecto (exportar todo) es lo más caro que hay.

## Los números

Tokens que entran a la conversación para resolver la misma tarea. Menos es mejor.

| Tarea | Claude solo, lo habitual | Claude solo, su mejor caso | Chispita 2.1 | Chispita 2.2 |
|---|---:|---:|---:|---:|
| Primer vistazo a un proyecto Python (179 archivos) | 3.238 | – | – | **449** |
| Primer vistazo a un juego de Godot (117 archivos) | 5.788 | – | – | **481** |
| Lista de archivos (proyecto Python) | 4.139 | 1.133 | 2.545 | **932** |
| Qué funciones, clases y nodos hay (juego de Godot) | 22.798 | 12.578 | 75.323 | **1.811** |
| Lo mismo, en el proyecto Python | 88.151 | 34.876 | 356.244 | **22.486** |
| Entender una escena de Godot de 1.722 líneas | 25.844 | – | – | **527** |
| Buscar un nombre en todo el proyecto Python | 1.594 | 851 | – | **835** |
| Encontrar archivos repetidos (4.104 archivos) | 2.209 | – | 2.153 | **1.276** |
| Mover 100 archivos (tokens que la IA **escribe**) | 4.659 | – | 5.218 | **2.780** |
| Leer 5 archivos enteros (proyecto Python) | 161.470 | – | 118.883 | 118.867 |
| Los 100 archivos más pesados | 2.991 | – | 5.418 | 3.029 |
| Cuánto pesa cada carpeta | **94** | – | 282 | 115 |
| Escribir una edición chica | 101 | – | 85 | 85 |

- "Lo habitual" son las herramientas que Claude Code usa por defecto. "Su mejor caso" es el comando de consola más económico que podría elegir.
- La lista de archivos y el mapa del proyecto Python tienen topes por defecto. Con el proyecto entero, la lista da 984; con tope, el mapa da 7.567.

## De dónde sale la diferencia

- Claude repite la ruta completa del archivo en cada línea. Chispita la escribe una vez.
- Claude numera cada línea que lee: entre un 18% y un 26% de lo que ocupa una lectura son esos números.
- En una escena de Godot casi todo son posiciones y repeticiones. Chispita muestra los nodos y agrupa los iguales ("Sprite2D ×142").
- Lo que entra a la conversación se queda: Claude lo vuelve a leer en cada respuesta siguiente. Por eso lo que se ahorra al principio rinde durante toda la sesión.

## Cuándo conviene cada uno

| Situación | Conviene |
|---|---|
| Arrancar con un proyecto que Claude no conoce | Chispita: `resumen` y después `mapa` |
| Proyectos y escenas de Godot | Chispita: `mapa` |
| Buscar repetidos, mover o renombrar muchos archivos | Chispita |
| Chats web, sin acceso a tus archivos | Chispita, con la guía corta |
| Leer un archivo para editarlo, y editarlo | Claude solo: igual exige leerlo con su propia herramienta |
| Preguntas sueltas ("¿cuánto pesa esta carpeta?") | Claude solo |

## Qué se agregó por este informe

| Hallazgo | Función nueva |
|---|---|
| Exportar todo es carísimo y casi nunca hace falta | `EXPORT_OVERVIEW`, `EXPORT_MAP`, `EXPORT_SEARCH`, y pedir solo unas líneas (`archivo:10-40`) |
| El árbol dibujado costaba el doble que un listado común | `EXPORT_TREE` sale compacto y saltea lo que el proyecto ignora |
| La guía que se pega en cada chat pesa 4.173 tokens | Guía corta de 689 (589 en inglés). La completa bajó a 2.020 |
| Al ordenar la PC, la IA escribe rutas larguísimas, y escribir cuesta 5 veces más que leer | Rutas relativas con `base:` |
| Si un reemplazo no coincidía, había que volver a mandar el archivo entero | Ahora muestra las líneas que hay de verdad en ese lugar |

## Cuánto cuesta tenerlo conectado

Las 8 herramientas del servidor ocupan hasta 1.123 tokens por sesión. Se recuperan con el primer `resumen`. Por consola no cuesta nada fijo.

## Qué tan confiable es esto

- **Los tokens son aproximados.** No había acceso al contador oficial, así que se usó el tokenizer viejo que publicó Anthropic. Los modelos actuales pueden dar números más altos; las proporciones entre columnas deberían mantenerse.
- **Es la misma tarea, no siempre la misma información.** El mapa omite los tipos de los parámetros en Python, y el resumen muestra solo el comienzo del README.
- **Se midió dos veces, en sesiones distintas y con los mismos proyectos**: todos los números de la tabla se repitieron (cambiaron tres, en menos de 40 tokens).
- **No se midió una sesión completa de trabajo**, solo cada tarea por separado. Tampoco los subagentes de Claude.
- El formato de las herramientas de Claude se copió de una sesión real (diciembre de 2026) y puede cambiar.

Proyectos usados: `pallets/click` y `godotengine/godot-demo-projects` (completo y su juego `2d/platformer`). Para repetirlo:

```bash
python tools/medir_tokens.py RUTA/click:echo_via_pager RUTA/platformer:jump --pc RUTA/godot-demo-projects --tokenizer tokenizer.json
```

Con credenciales de la API de Anthropic, `--modelo ID` en lugar de `--tokenizer` da la cuenta exacta.
