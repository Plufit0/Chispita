🇺🇸 [English](#english) · 🇦🇷 [Español](#español)

---

# English

<img src="docs/capturas/marca.png" width="96" alt="Chispita">

Chispita is a desktop tool that carries what an AI writes (ChatGPT, Claude, Gemini, any chat, free ones included) into the real files on your PC. You copy the AI's answer, click one button, and the files change. It also works the other way: it copies your project's current state so you can paste it into the chat.

## Getting started (no terminal needed)

1. Install Python 3 from [python.org](https://www.python.org/downloads/).
2. On this page: **Code > Download ZIP**. Right-click the file and choose **Extract All**: running it from inside the ZIP does not work.
3. Double-click `gui.py`. The first time, if something is missing, Chispita offers to install it.
4. Choose your project's folder.
5. **Menu > Copy short AI guide**, and paste it into the chat. Once per chat.
6. Ask for what you want, copy the whole answer and click **Paste and run**.

## If something goes wrong

- **It is all or nothing.** If one change in the answer cannot be made, none is made and no file is left halfway.
- **It tells you why in plain words**, and **Copy result** leaves the explanation ready to paste to the AI, so it can correct itself.
- **Menu > Undo the last change** puts the files back as they were, with or without git. What was sent to the Recycle Bin is recovered from there.
- **The copies for Undo** are in `.chispita/deshacer` inside your user folder (`C:\Users\you\.chispita\deshacer`). It keeps the last 20 runs of each project and up to 1 GB per project, whichever comes first; the last run is always kept, even if it weighs more. They usually take up little: only what each run changed or deleted. If you had edited something that Undo replaces, your version goes to a `guardado-…` folder in there, which does not count towards those limits and is never deleted on its own. You can delete the rest whenever you want: you only lose the chance to undo. Look inside the `guardado-…` ones first, because what is there is yours.
- **It never says it went well if it did not do exactly what was asked.** A misspelled command, a file sent halfway or an option that command does not use stop everything, with nothing touched.
- **`CREAR`, `REPLACE_BLOCK` and `ELIMINAR` never leave the folder you chose**, and never write inside `.git`. The PC tidying commands do work on other folders.

![When something fails, it says why and changes nothing](docs/capturas/problema_en.png)

**It saves versions on its own.** If you have [git](https://git-scm.com/), after each change Chispita saves a version of the project in that same folder and says so in the output; if the folder had no git, it starts it. Nothing is uploaded anywhere. New files that usually hold keys (`.env`, `.pem`, `credentials.json`…) or weigh more than 50 MB are left out, and it says which. With an unfinished branch merge it does not save, so as not to close it for you. They are in **Menu > Version history**.

It also puts up with what chats do to the text: code fences in the middle, curly quotes, shifted indentation, long dashes, explanations between commands. When there is a doubt, it stops and asks instead of guessing.

## How it works

```
AI generates supertext → Chispita executes commands → project files updated
      ↑                                                         |
      └─────────── Chispita exports project data ──────────────┘
```

## Screenshot

![Chispita](docs/capturas/ventana_en.png)

## Commands

| Command | Action |
|---|---|
| `CREAR` | Creates a file, or replaces it whole |
| `ELIMINAR` | Deletes a file or folder of the project |
| `REPLACE_BLOCK` | Changes one part of a file; the rest stays the same, byte by byte |
| `EXPORT_FILE/FOLDER/ALL` | Extracts project data for the AI |
| `EXPORT_OVERVIEW` | First look: types, sizes, git, README (~400 tokens) |
| `EXPORT_MAP` | Functions, classes and Godot scene nodes with line numbers, no bodies |
| `EXPORT_SEARCH` | Regex search, grouped by file |
| `EXPORT_FILE:a.py:10-40` | Only those lines |
| `EXPORT_TREE` | File list, one line per folder (honors `.gitignore`) |
| `EXPORT_TREE_FOLDERS` | Folder structure only (no files) |
| `DOWNLOAD_REPO` | Downloads a repo from GitHub, GitLab, Bitbucket, Codeberg… |
| `GIT_COMMIT` | Manual git commit |

### PC tidying commands (v2.0)

| Command | Action |
|---|---|
| `EXPORT_INVENTORY` | File metadata (size, dates, ext) — no content |
| `EXPORT_SIZES` | Total size aggregated per folder (`du -sh`) |
| `EXPORT_DUPLICATES` | Finds duplicate files by hash or name+size |
| `BATCH_MOVE` | Moves many files in one block |
| `BATCH_RENAME` | Mass rename with regex template |
| `TRASH` | Sends files to the Recycle Bin (reversible) |
| `CONFIG` | Global flags for the whole run (`dry_run`, `format`…) |

These accept **modifiers** (`key: value` lines): `exclude`, `only`, `depth`, `min_size`, `older_than`, `sort`, `top`, `format` (text/csv/json/compact), `base` (write paths relative to a folder), `dry_run`, `max_affected`, `confirm`, and more. Destructive ops default to a `max_affected: 100` safety cap and are logged to `~/.chispita/chispita.log`. A misspelled modifier stops the command, anything but a clear "no" in `dry_run` simulates, and the project folder itself can never be deleted.

> **Menu shortcuts:** AI guides, undo, connecting to Claude Code, project overview, code map, search, PC tidying, and Git history with time-travel, without typing any commands.

## Let Claude drive it directly

Chispita is also an MCP server, so Claude Code can use it with no copy and paste. In the app: **Menu > Connect to Claude Code**, paste the copied command once in a terminal, restart Claude Code. By hand:

```
claude mcp add chispita --scope user -- python "C:/path/to/Chispita/chispita_mcp.py"
```

Any other AI that can run commands can use the console version: `python chis.py --help`.

Does it save tokens? For exploring a project, yes (2 to 13 times fewer, and far more on Godot scenes); for reading and editing code, barely. Measurements in [docs/INFORME_TOKENS.md](docs/INFORME_TOKENS.md) (Spanish).

## For developers

Dependencies by hand: `pip install -r requirements.txt`. Tests: `pip install pytest`, then `python -m pytest pruebas`. They also run on Windows for every proposed change. `python tools/medir_rendimiento.py` measures speed and memory on a large made-up project.

---

# Español

<img src="docs/capturas/marca.png" width="96" alt="Chispita">

Chispita lleva a los archivos de tu PC lo que escribe una IA (ChatGPT, Claude, Gemini o cualquier chat, también los gratis). Copiás la respuesta, tocás un botón y los archivos quedan cambiados. También va para el otro lado: copia cómo está tu proyecto para que se lo pegues a la IA.

## Empezar (sin terminal)

1. Instalá Python 3 desde [python.org](https://www.python.org/downloads/).
2. En esta página: **Code > Download ZIP**. Clic derecho en el archivo y **Extraer todo**: desde adentro del ZIP no anda.
3. Doble clic en `gui.py`. La primera vez, si falta algo, Chispita ofrece instalarlo.
4. Elegí la carpeta de tu proyecto.
5. **Menú > Copiar guía corta para la IA**, y pegala en el chat. Una vez por chat.
6. Pedí lo que quieras, copiá la respuesta entera y tocá **Pegar y ejecutar**.

## Si algo sale mal

- **Es todo o nada.** Si un cambio de la respuesta no se puede hacer, no se hace ninguno y ningún archivo queda a medias.
- **Te dice por qué, en palabras simples**, y **Copiar resultado** deja la explicación lista para pegársela a la IA y que se corrija.
- **Menú > Deshacer lo último** deja los archivos como estaban, tengas git o no. Lo que se mandó a la papelera se recupera desde ahí.
- **Las copias de "Deshacer"** están en `.chispita/deshacer`, adentro de tu carpeta de usuario (`C:\Users\vos\.chispita\deshacer`). Guarda las últimas 20 ejecuciones de cada proyecto y hasta 1 GB por proyecto, lo que se cumpla primero; la última se guarda siempre, aunque pese más. En general ocupan poco: solo lo que cada ejecución cambió o borró. Si habías editado algo que "Deshacer" reemplaza, tu versión queda ahí en una carpeta `guardado-…`, que no cuenta para esos topes y nunca se borra sola. Lo demás lo podés borrar cuando quieras: solo perdés la posibilidad de deshacer. Las `guardado-…` miralas antes, porque lo que hay ahí es tuyo.
- **Nunca dice que salió bien si no hizo exactamente lo pedido.** Un comando mal escrito, un archivo mandado por la mitad o una opción que ese comando no usa frenan todo, sin tocar nada.
- **`CREAR`, `REPLACE_BLOCK` y `ELIMINAR` nunca salen de la carpeta que elegiste** ni escriben adentro de `.git`. Los comandos de ordenar la PC sí trabajan en otras carpetas.

![Cuando algo falla, dice por qué y no cambia nada](docs/capturas/problema.png)

<img src="docs/capturas/deshacer.png" width="460" alt="Deshacer lo último">

**Guarda versiones sola.** Si tenés [git](https://git-scm.com/), después de cada cambio Chispita guarda una versión del proyecto en esa misma carpeta y lo dice en la salida; si la carpeta no tenía git, lo empieza. No sube nada a ningún lado. Los archivos nuevos que suelen tener claves (`.env`, `.pem`, `credentials.json`…) o que pesan más de 50 MB quedan afuera, y dice cuáles. Con una unión de ramas a medio resolver no guarda, para no cerrártela. Están en **Menú > Historial de versiones**.

También aguanta lo que los chats le hacen al texto: marcas de código en el medio, comillas tipográficas, sangrías corridas, rayas largas, explicaciones entre comandos. Si hay una duda, frena y avisa en vez de adivinar.

## Cómo funciona

```
La IA genera supertexto → Chispita ejecuta comandos → archivos del proyecto actualizados
      ↑                                                         |
      └─────────── Chispita exporta datos del proyecto ────────┘
```

## Cómo se ve

![Chispita](docs/capturas/ventana.png)

![Bajar un repo](docs/capturas/bajar_repo.png)

## Comandos

| Comando | Acción |
|---|---|
| `CREAR` | Crea un archivo, o lo reemplaza entero |
| `ELIMINAR` | Borra un archivo o una carpeta del proyecto |
| `REPLACE_BLOCK` | Cambia una parte de un archivo; el resto queda igual, byte por byte |
| `EXPORT_FILE/FOLDER/ALL` | Extrae datos del proyecto para la IA |
| `EXPORT_OVERVIEW` | Primer vistazo: tipos, pesos, git, README (~400 tokens) |
| `EXPORT_MAP` | Funciones, clases y nodos de escenas de Godot con su línea, sin el contenido |
| `EXPORT_SEARCH` | Busca una expresión, agrupada por archivo |
| `EXPORT_FILE:a.py:10-40` | Solo esas líneas |
| `EXPORT_TREE` | Lista de archivos, una línea por carpeta (respeta `.gitignore`) |
| `EXPORT_TREE_FOLDERS` | Solo la estructura de carpetas |
| `DOWNLOAD_REPO` | Baja un repo de GitHub, GitLab, Bitbucket, Codeberg… |
| `GIT_COMMIT` | Commit manual de git |

### Comandos de ordenamiento de PC (v2.0)

| Comando | Acción |
|---|---|
| `EXPORT_INVENTORY` | Metadata de archivos (tamaño, fechas, extensión) — sin contenido |
| `EXPORT_SIZES` | Peso total agregado por carpeta (`du -sh`) |
| `EXPORT_DUPLICATES` | Encuentra duplicados por hash o nombre+tamaño |
| `BATCH_MOVE` | Mueve muchos archivos en un solo bloque |
| `BATCH_RENAME` | Renombrado masivo con plantilla regex |
| `TRASH` | Envía archivos a la Papelera de Reciclaje (reversible) |
| `CONFIG` | Flags globales para toda la corrida (`dry_run`, `format`…) |

Aceptan **modificadores** (líneas `clave: valor`): `exclude`, `only`, `depth`, `min_size`, `older_than`, `sort`, `top`, `format` (text/csv/json/compact), `base` (rutas relativas a una carpeta), `dry_run`, `max_affected`, `confirm`, y más. Los destructivos tienen un tope de seguridad `max_affected: 100` por defecto y se registran en `~/.chispita/chispita.log`. Un modificador mal escrito frena el comando, en `dry_run` todo lo que no sea un "no" claro simula, y la carpeta del proyecto no se puede borrar.

> **Menú de accesos rápidos:** guías para la IA, deshacer, conexión con Claude Code, primer vistazo, mapa del código, búsqueda, ordenar la PC e historial de Git con viaje en el tiempo, sin escribir comandos.

## Que Claude la maneje directo

Chispita también es un servidor MCP: Claude Code la usa sin que copies y pegues nada. En la ventana: **Menú > Conectar con Claude Code**, pegás una vez el comando en una terminal y reiniciás Claude Code. Detalles, Claude Desktop y permisos en [docs/CONECTAR_CLAUDE.md](docs/CONECTAR_CLAUDE.md).

Cualquier otra IA que pueda ejecutar comandos puede usar la consola: `python chis.py --help`.

¿Ahorra tokens? Para explorar un proyecto, sí (entre 2 y 13 veces menos, y mucho más con escenas de Godot); para leer y editar código, casi nada. Las mediciones están en [docs/INFORME_TOKENS.md](docs/INFORME_TOKENS.md).

## Para programadores

Dependencias a mano: `pip install -r requirements.txt`. Pruebas: `pip install pytest` y después `python -m pytest pruebas`. También corren en Windows con cada cambio que se propone. `python tools/medir_rendimiento.py` mide velocidad y memoria con un proyecto grande inventado.
