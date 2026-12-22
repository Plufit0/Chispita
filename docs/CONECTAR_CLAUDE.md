# Que Claude use Chispita solo, sin copiar y pegar

## Claude Code en Windows

1. Abrí Chispita y elegí **Menú > Conectar con Claude Code**. Eso copia el comando con las rutas de tu PC.
2. Pegalo en una terminal (PowerShell o CMD) y dale Enter. Es una sola vez.
3. Reiniciá Claude Code.

El comando es así, por si preferís escribirlo:

```bash
claude mcp add chispita --scope user -- python "C:/ruta/a/Chispita/chispita_mcp.py"
```

Para comprobar que quedó:

```bash
claude mcp list
```

Para sacarlo:

```bash
claude mcp remove chispita --scope user
```

Si movés la carpeta de Chispita, sacalo y volvé a conectarlo.

## Claude Desktop (el chat)

En Configuración > Desarrollador > Editar configuración, agregá esto y reiniciá la aplicación:

```json
{
  "mcpServers": {
    "chispita": {
      "command": "python",
      "args": ["C:/ruta/a/Chispita/chispita_mcp.py"]
    }
  }
}
```

## Que no pida permiso para mirar

Las seis herramientas de lectura no modifican nada. Para aprobarlas de una, agregá esto en `.claude/settings.json`, dentro de tu carpeta de usuario:

```json
{
  "permissions": {
    "allow": [
      "mcp__chispita__resumen", "mcp__chispita__arbol", "mcp__chispita__mapa",
      "mcp__chispita__buscar", "mcp__chispita__leer", "mcp__chispita__pc"
    ]
  }
}
```

`bajar_repo` y `aplicar` quedan afuera a propósito: escriben en el disco.

## Qué puede hacer

| Herramienta | Para qué |
|---|---|
| `resumen` | Primer vistazo a una carpeta |
| `arbol` | Lista de archivos |
| `mapa` | Funciones, clases y escenas de Godot, con su línea |
| `buscar` | Buscar en todo el proyecto |
| `leer` | Varios archivos, o solo unas líneas |
| `pc` | Pesos, repetidos e inventario de una carpeta |
| `bajar_repo` | Bajar un repositorio |
| `aplicar` | Ejecutar un supertexto: mover, renombrar, mandar a la papelera |

`aplicar` puede simular antes de tocar nada, y no hace commit salvo que se lo pidan. Es todo o nada, y lo último se deshace desde la ventana (**Menú > Deshacer lo último**) o por consola:

```bash
python chis.py deshacer --carpeta C:/ruta/al/proyecto
```

## Por consola, sin conectar nada

Sirve para cualquier IA que pueda ejecutar comandos:

```bash
python chis.py resumen C:/ruta/al/proyecto
```

```bash
python chis.py --help
```

Para que Claude lo prefiera al explorar, pegá esto en el `CLAUDE.md` del proyecto:

```
Para explorar gastando pocos tokens: python "C:/ruta/a/Chispita/chis.py" resumen|arbol|mapa|buscar|leer (cada uno con --help). Orden: resumen, mapa, buscar, y leer solo las líneas necesarias. Para editar, tus propias herramientas.
```
