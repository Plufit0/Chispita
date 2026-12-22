🇺🇸 [English](#english) · 🇦🇷 [Español](#español)

---

# English

<img src="docs/capturas/marca.png" width="96" alt="Chispita">

Chispita is a desktop tool that acts as a bridge between AI assistants (like ChatGPT, Claude, etc.) and your actual project files. You paste the AI's output ("supertext") into Chispita — it executes the file commands, and can extract your project's current state to feed back to the AI, enabling a continuous working loop.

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
| `CREAR` | Creates a file |
| `ELIMINAR` | Deletes a file |
| `REPLACE_BLOCK` | Replaces a code block |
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

> **Menu shortcuts:** AI guides, connecting to Claude Code, project overview, code map, search, PC tidying, and Git history with time-travel, without typing any commands.

## Let Claude drive it directly

Chispita is also an MCP server, so Claude Code can use it with no copy and paste. In the app: **Menu > Connect to Claude Code**, paste the copied command once in a terminal, restart Claude Code. By hand:

```
claude mcp add chispita --scope user -- python "C:/path/to/Chispita/chispita_mcp.py"
```

Any other AI that can run commands can use the console version: `python chis.py --help`.

Does it save tokens? For exploring a project, yes (2 to 13 times fewer, and far more on Godot scenes); for reading and editing code, barely. Measurements in [docs/INFORME_TOKENS.md](docs/INFORME_TOKENS.md) (Spanish).

## Installation

1. Install Python 3 from [python.org](https://python.org)
2. Open a terminal in the project folder and run:
```
pip install -r requirements.txt
```
3. Double-click `gui.py` to launch the app.

Tests: `pip install pytest`, then `python -m pytest pruebas`. They also run on Windows for every proposed change. `python tools/medir_rendimiento.py` measures speed and memory on a large made-up project.

---

# Español

<img src="docs/capturas/marca.png" width="96" alt="Chispita">

Chispita es una herramienta de escritorio que hace de puente entre asistentes de IA (como ChatGPT, Claude, etc.) y los archivos reales de tu proyecto. Pegás el output de la IA ("supertexto"), Chispita ejecuta los comandos, y puede extraer el estado actual del proyecto para devolvérselo a la IA — habilitando un loop de trabajo continuo.

## Cómo funciona

```
La IA genera supertexto → Chispita ejecuta comandos → archivos del proyecto actualizados
      ↑                                                         |
      └─────────── Chispita exporta datos del proyecto ────────┘
```

## Screenshot

![Chispita](docs/capturas/ventana.png)

![Bajar un repo](docs/capturas/bajar_repo.png)

## Comandos

| Comando | Acción |
|---|---|
| `CREAR` | Crea un archivo |
| `ELIMINAR` | Elimina un archivo |
| `REPLACE_BLOCK` | Reemplaza un bloque de código |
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

> **Menú de accesos rápidos:** guías para la IA, conexión con Claude Code, primer vistazo, mapa del código, búsqueda, ordenar la PC e historial de Git con viaje en el tiempo, sin escribir comandos.

## Que Claude la maneje directo

Chispita también es un servidor MCP: Claude Code la usa sin que copies y pegues nada. En la ventana: **Menú > Conectar con Claude Code**, pegás una vez el comando en una terminal y reiniciás Claude Code. Detalles, Claude Desktop y permisos en [docs/CONECTAR_CLAUDE.md](docs/CONECTAR_CLAUDE.md).

Cualquier otra IA que pueda ejecutar comandos puede usar la consola: `python chis.py --help`.

¿Ahorra tokens? Para explorar un proyecto, sí (entre 2 y 13 veces menos, y mucho más con escenas de Godot); para leer y editar código, casi nada. Las mediciones están en [docs/INFORME_TOKENS.md](docs/INFORME_TOKENS.md).

## Instalación

1. Instalá Python 3 desde [python.org](https://python.org)
2. Abrí una terminal en la carpeta del proyecto y ejecutá:
```
pip install -r requirements.txt
```
3. Hacé doble click en `gui.py` para abrir la aplicación.

Pruebas: `pip install pytest` y después `python -m pytest pruebas`. También corren en Windows con cada cambio que se propone. `python tools/medir_rendimiento.py` mide velocidad y memoria con un proyecto grande inventado.
