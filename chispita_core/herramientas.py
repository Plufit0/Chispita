"""
chispita_core/herramientas.py  (v2.2)
=====================================
Funciones pensadas para gastar POCOS TOKENS cuando una IA explora un proyecto.
Son la base común de tres puertas de entrada:
  - supertexto:  EXPORT_MAP, EXPORT_SEARCH, EXPORT_OVERVIEW, EXPORT_TREE,
                 EXPORT_FILE con rangos (archivo:10-40)
  - consola:     python chis.py arbol|mapa|buscar|leer|resumen|...
  - MCP:         chispita_mcp.py (Claude Code, Claude Desktop, etc.)

Principios (los números están en docs/INFORME_TOKENS.md):
  - La raíz se escribe UNA vez y el resto son rutas relativas.
  - Nada de dibujos (├──), ni números de línea que nadie pidió, ni rutas
    absolutas repetidas.
  - Lo repetitivo se resume (carpetas con muchos archivos, .import y .uid de
    Godot, nodos hermanos iguales de una escena).
  - Se respeta .gitignore: lo que el proyecto ignora, la IA no lo ve.
  - Todo tiene tope y, si se corta, lo dice.
"""

import ast
import fnmatch
import os
import re
from collections import Counter, OrderedDict

from chispita_core.i18n import translator
from chispita_core.ops import human_size
from chispita_core.utils import a_la_vez, correr, separar_patrones


def _t(clave, **kw):
    txt = translator.get(clave)
    return txt.format(**kw) if kw else txt


# Carpetas que nunca aportan a una IA.
IGNORAR_CARPETAS = {'.git', '.godot', '__pycache__', 'node_modules', '.venv', 'venv',
                    '.mypy_cache', '.pytest_cache', '.ruff_cache', '.idea', '.vs',
                    'dist-info', '.import', '.gradle', '.cache'}

EXT_CODIGO = {'.py', '.gd', '.js', '.jsx', '.ts', '.tsx', '.mjs', '.cjs', '.cs', '.java',
              '.kt', '.c', '.h', '.cpp', '.hpp', '.cc', '.go', '.rs', '.rb', '.php', '.lua',
              '.swift', '.gdshader', '.shader', '.glsl', '.sh', '.bat', '.ps1'}
EXT_ESQUEMA = EXT_CODIGO | {'.md', '.tscn', '.sql'}

MAX_BYTES_TEXTO = 2 * 1024 * 1024   # no se leen archivos de texto más grandes que esto
MAX_LARGO_LINEA = 160


# ==========================================================================
#  LISTADO DE ARCHIVOS
# ==========================================================================
def _leer_gitignore(raiz):
    """Versión simple de .gitignore (solo el de la raíz) para carpetas sin git."""
    reglas = []
    ruta = os.path.join(raiz, '.gitignore')
    if not os.path.isfile(ruta):
        return reglas
    try:
        with open(ruta, encoding='utf-8', errors='replace') as f:
            for linea in f:
                p = linea.strip()
                if not p or p.startswith('#'):
                    continue
                negada = p.startswith('!')
                if negada:
                    p = p[1:]
                solo_dir = p.endswith('/')
                p = p.rstrip('/')
                anclada = '/' in p
                reglas.append((p.lstrip('/'), negada, solo_dir, anclada))
    except OSError:
        pass
    return reglas


def _ignorado(rel, es_dir, reglas):
    ignorar = False
    nombre = rel.rsplit('/', 1)[-1]
    for patron, negada, solo_dir, anclada in reglas:
        if solo_dir and not es_dir:
            continue
        objetivo = rel if anclada else nombre
        if fnmatch.fnmatch(objetivo, patron):
            ignorar = not negada
    return ignorar


def listar_archivos(raiz):
    """
    Rutas relativas (con '/') de los archivos útiles bajo 'raiz', ordenadas.
    Si la carpeta está dentro de un repo git, se usa 'git ls-files' (respeta
    todos los .gitignore). Si no, se recorre con las reglas de _leer_gitignore.
    """
    raiz = os.path.abspath(raiz)
    try:
        out = correr(
            ['git', '-c', 'core.quotepath=off', 'ls-files', '--cached', '--others',
             '--exclude-standard', '-z'],
            cwd=raiz, capture_output=True)
        if out.returncode == 0:         # si no es un repo, git falla
            rels = [p for p in out.stdout.decode('utf-8', errors='replace').split('\0') if p]
            return sorted(r for r in set(rels)
                          if os.path.isfile(os.path.join(raiz, r))
                          and not (set(r.split('/')[:-1]) & IGNORAR_CARPETAS))
    except OSError:
        pass
    reglas = _leer_gitignore(raiz)
    res = []
    for r, ds, fs in os.walk(raiz):
        rel_dir = os.path.relpath(r, raiz).replace('\\', '/')
        rel_dir = '' if rel_dir == '.' else rel_dir + '/'
        ds[:] = sorted(d for d in ds if d not in IGNORAR_CARPETAS
                       and not _ignorado(rel_dir + d, True, reglas))
        for f in fs:
            rel = rel_dir + f
            if not _ignorado(rel, False, reglas):
                res.append(rel)
    return sorted(res)


def _filtrar(archivos, solo=None, excluir=None):
    def coincide(rel, patrones):
        nombre = rel.rsplit('/', 1)[-1]
        return any(fnmatch.fnmatch(nombre, p) or fnmatch.fnmatch(rel, p)
                   or rel.startswith(p.rstrip('/') + '/') for p in patrones)
    if solo:
        archivos = [a for a in archivos if coincide(a, solo)]
    if excluir:
        archivos = [a for a in archivos if not coincide(a, excluir)]
    return archivos


def lista_patrones(texto):
    """'*.py, tests' -> ['*.py', 'tests'] (o None)."""
    if not texto:
        return None
    if isinstance(texto, (list, tuple)):
        return [p for p in texto if p] or None
    return separar_patrones(str(texto)) or None


def es_texto(ruta):
    try:
        if os.path.getsize(ruta) > MAX_BYTES_TEXTO:
            return False
        with open(ruta, 'rb') as f:
            datos = f.read(8192)
            return b'\0' not in datos or datos[:2] in _UTF16
    except OSError:
        return False


_UTF16 = (b'\xff\xfe', b'\xfe\xff')


def _descifrar(datos):
    """Los archivos viejos de Windows no están en UTF-8: con la letra cambiada, buscar "señal" no la encontraba."""
    for codificacion in ('utf-16',) if datos[:2] in _UTF16 else ('utf-8', 'cp1252'):
        try:
            return datos.decode(codificacion).replace('\r\n', '\n').replace('\r', '\n')
        except UnicodeDecodeError:
            pass
    return datos.decode('utf-8', errors='replace').replace('\r\n', '\n').replace('\r', '\n')


def _leer(ruta):
    with open(ruta, 'rb') as f:
        return _descifrar(f.read())


def _leer_texto(ruta):
    """es_texto y _leer abriendo el archivo una sola vez: None si no es de texto o no se puede leer."""
    try:
        with open(ruta, 'rb') as f:
            if os.fstat(f.fileno()).st_size > MAX_BYTES_TEXTO:
                return None
            datos = f.read(8192)
            if b'\0' in datos and datos[:2] not in _UTF16:
                return None
            datos += f.read()
    except OSError:
        return None
    return _descifrar(datos)


def _muy_grande(ruta):
    """Un archivo de texto que no se mira por lo que pesa."""
    try:
        with open(ruta, 'rb') as f:
            return os.path.getsize(ruta) > MAX_BYTES_TEXTO and b'\0' not in f.read(8192)
    except OSError:
        return False


def _q(nombre):
    return f'"{nombre}"' if ' ' in nombre else nombre


def _cabecera(raiz, extra=''):
    ruta = os.path.abspath(raiz).replace('\\', '/')
    return f"{ruta}{('  ' + extra) if extra else ''}"


def _existe(ruta):
    if not os.path.exists(ruta):
        raise FileNotFoundError(_t('h_no_existe', ruta=ruta))


# ==========================================================================
#  ARBOL COMPACTO
# ==========================================================================
def _resumir_nombres(nombres, max_nombres):
    """Una línea con los archivos de una carpeta; si son muchos, los resume."""
    if not max_nombres:
        return ' '.join(_q(n) for n in nombres)
    # Los .import y .uid de Godot son ruido puro: se cuentan aparte.
    imports = [n for n in nombres if n.endswith(('.import', '.uid'))]
    base = [n for n in nombres if not n.endswith(('.import', '.uid'))]
    if len(base) <= max_nombres:
        texto = ' '.join(_q(n) for n in base)
    else:
        exts = Counter(os.path.splitext(n)[1].lower() or _t('ops_sin_ext') for n in base)
        visibles = [n for n in base if os.path.splitext(n)[1].lower() in EXT_ESQUEMA][:max_nombres]
        if not visibles:
            visibles = base[:3]
        resto = len(base) - len(visibles)
        det = ', '.join(f"{e}×{c}" for e, c in exts.most_common(4))
        texto = ' '.join(_q(n) for n in visibles) + ' ' + _t('h_y_mas', n=resto, det=det)
    if imports:
        texto = (texto + ' ' if texto else '') + f"(+{len(imports)} .import/.uid)"
    return texto


def arbol(ruta='.', depth=None, max_lineas=300, max_nombres=25, solo=None, excluir=None,
          solo_carpetas=False):
    """
    Estructura del proyecto: una línea por carpeta con sus archivos.
        src/click: __init__.py core.py types.py
    'depth' corta la profundidad (lo de más abajo se cuenta).
    """
    _existe(ruta)
    raiz = os.path.abspath(ruta)
    max_lineas = max_lineas or float('inf')
    archivos = _filtrar(listar_archivos(raiz), lista_patrones(solo), lista_patrones(excluir))
    if not archivos:
        return _cabecera(raiz, _t('h_vacio'))
    por_carpeta = OrderedDict()
    for a in archivos:
        carpeta, _, nombre = a.rpartition('/')
        por_carpeta.setdefault(carpeta, []).append(nombre)
    if depth is not None:
        depth = int(depth)
        cortadas = OrderedDict()
        for c, ns in por_carpeta.items():
            partes = c.split('/') if c else []
            if len(partes) > depth:
                clave = '/'.join(partes[:depth])
                cortadas.setdefault(clave, 0)
                cortadas[clave] += len(ns)
        por_carpeta = OrderedDict((c, ns) for c, ns in por_carpeta.items()
                                  if (len(c.split('/')) if c else 0) <= depth)
        for c, n in cortadas.items():
            por_carpeta.setdefault(c, [])
            por_carpeta[c] = por_carpeta[c] + [('__resto__', n)]
    lineas = [_cabecera(raiz, _t('h_n_archivos', n=len(archivos)))]
    for i, (carpeta, nombres) in enumerate(por_carpeta.items()):
        if len(lineas) > max_lineas:
            faltan = list(por_carpeta.items())[i:]
            lineas.append(_t('h_corte_arbol', c=len(faltan),
                             n=sum(len(ns) for _, ns in faltan)))
            break
        reales = [n for n in nombres if not isinstance(n, tuple)]
        resto = sum(n[1] for n in nombres if isinstance(n, tuple))
        if solo_carpetas:
            lineas.append(f"{carpeta + '/' if carpeta else './'} {len(reales) + resto}")
            continue
        texto = _resumir_nombres(reales, max_nombres) if reales else ''
        if resto:
            texto = (texto + ' ' if texto else '') + _t('h_mas_abajo', n=resto)
        lineas.append(f"{carpeta + '/' if carpeta else './'}: {texto}")
    return "\n".join(lineas)


# ==========================================================================
#  MAPA DEL CODIGO (esqueleto: qué hay y en qué línea, sin el cuerpo)
# ==========================================================================
def _args_py(nodo):
    a = nodo.args
    nombres = [x.arg for x in a.posonlyargs + a.args]
    if a.vararg:
        nombres.append('*' + a.vararg.arg)
    elif a.kwonlyargs:
        nombres.append('*')
    nombres += [x.arg for x in a.kwonlyargs]
    if a.kwarg:
        nombres.append('**' + a.kwarg.arg)
    if nombres and nombres[0] in ('self', 'cls'):
        nombres = nombres[1:]
    return ', '.join(nombres)


def _mapa_python(texto):
    try:
        arbol_py = ast.parse(texto)
    except (SyntaxError, ValueError):
        return None
    items = []

    def visitar(cuerpo, nivel):
        for n in cuerpo:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                items.append((n.lineno, nivel, f"{n.name}({_args_py(n)})"))
            elif isinstance(n, ast.ClassDef):
                bases = ', '.join(ast.unparse(b) for b in n.bases)
                items.append((n.lineno, nivel, f"class {n.name}{f'({bases})' if bases else ''}"))
                visitar(n.body, nivel + 1)
            elif nivel == 0 and isinstance(n, (ast.If, ast.Try)):
                visitar(getattr(n, 'body', []), nivel)
    visitar(arbol_py.body, 0)
    return items


_KW = {'if', 'for', 'while', 'switch', 'catch', 'return', 'else', 'elif', 'match', 'with',
       'using', 'lock', 'foreach', 'do', 'try', 'new', 'throw', 'await', 'sizeof', 'typeof'}

_REGLAS = {
    'gd': [(r'^\s*(?:static\s+)?func\s+(\w+)\s*\(([^)]*)', 'f'),
           (r'^class_name\s+(\w+)', 'class_name {0}'),
           (r'^\s*class\s+(\w+)', 'class {0}'),
           (r'^signal\s+(\w+.*)', 'signal {0}'),
           (r'^extends\s+(\S+)', 'extends {0}')],
    'js': [(r'^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(\w+)\s*\(([^)]*)', 'f'),
           (r'^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+(\w+)', 'class {0}'),
           (r'^\s*(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\(([^)]*)\)\s*(?::[^=]+)?=>', 'f'),
           (r'^\s*(?:export\s+)?(?:interface|type|enum)\s+(\w+)', 'type {0}'),
           (r'^\s+(?:(?:public|private|protected|static|async|get|set|readonly)\s+)*(\w+)\s*\(([^)]*)\)\s*(?::[^{]+)?\{', 'f')],
    'cs': [(r'^\s*(?:\[[^\]]*\]\s*)?(?:(?:public|private|protected|internal|static|sealed|abstract|partial)\s+)*(?:class|struct|interface|enum|record)\s+(\w+)', 'class {0}'),
           (r'^\s*(?:(?:public|private|protected|internal|static|virtual|override|async|abstract|sealed|final|synchronized|unsafe|extern)\s+)+[\w<>\[\],.?\s]+?\s+(\w+)\s*\(([^)]*)', 'f')],
    'c': [(r'^(?:typedef\s+)?(?:struct|class|enum|union)\s+(\w+)', 'struct {0}'),
          (r'^[A-Za-z_][\w\s\*&:<>,~]*?[\s\*&]((?:\w+::)*~?\w+)\s*\(([^;{]*)\)?\s*(?:const)?\s*\{?\s*$', 'f')],
    'go': [(r'^func\s+(?:\([^)]*\)\s*)?(\w+)\s*\(([^)]*)', 'f'),
           (r'^type\s+(\w+\s+\w+)', 'type {0}')],
    'rs': [(r'^\s*(?:pub(?:\([^)]*\))?\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?fn\s+(\w+)\s*(?:<[^>]*>)?\s*\(([^)]*)', 'f'),
           (r'^\s*(?:pub(?:\([^)]*\))?\s+)?(struct|enum|trait|mod)\s+(\w+)', '{0} {1}'),
           (r'^\s*impl(?:<[^>]*>)?\s+([^{]+?)\s*\{?\s*$', 'impl {0}')],
    'rb': [(r'^\s*def\s+([\w.?!=]+)\s*\(?([^)]*)', 'f'), (r'^\s*(class|module)\s+(\S+)', '{0} {1}')],
    'php': [(r'^\s*(?:(?:public|private|protected|static|abstract|final)\s+)*function\s+&?(\w+)\s*\(([^)]*)', 'f'),
            (r'^\s*(?:abstract\s+|final\s+)?(?:class|interface|trait)\s+(\w+)', 'class {0}')],
    'lua': [(r'^\s*(?:local\s+)?function\s+([\w.:]+)\s*\(([^)]*)', 'f')],
    'sh': [(r'^\s*(?:function\s+)?(\w+)\s*\(\)\s*\{?', 'f')],
    'ps1': [(r'^\s*function\s+([\w-]+)', 'f')],
    'glsl': [(r'^\s*(?:void|float|vec\d|int|bool|mat\d)\s+(\w+)\s*\(([^)]*)', 'f')],
    'md': [(r'^(#{1,3})\s+(.+?)\s*#*$', '{0} {1}')],
    'sql': [(r'(?i)^\s*create\s+(?:or\s+replace\s+)?(table|view|function|procedure|index|trigger)\s+(?:if\s+not\s+exists\s+)?([\w."\[\]]+)', '{0} {1}')],
}
_REGLAS_POR_EXT = {'.gd': 'gd', '.js': 'js', '.jsx': 'js', '.ts': 'js', '.tsx': 'js',
                   '.mjs': 'js', '.cjs': 'js', '.cs': 'cs', '.java': 'cs', '.kt': 'cs',
                   '.swift': 'cs', '.c': 'c', '.h': 'c', '.cpp': 'c', '.hpp': 'c', '.cc': 'c',
                   '.go': 'go', '.rs': 'rs', '.rb': 'rb', '.php': 'php', '.lua': 'lua',
                   '.sh': 'sh', '.ps1': 'ps1', '.gdshader': 'glsl', '.shader': 'glsl',
                   '.glsl': 'glsl', '.md': 'md', '.sql': 'sql'}
_COMPILADAS = {k: [(re.compile(p), f) for p, f in v] for k, v in _REGLAS.items()}


def _mapa_regex(texto, clase):
    items = []
    en_bloque = False
    for n, linea in enumerate(texto.split('\n'), 1):
        if len(linea) > 400:
            continue
        if clase == 'md':
            if linea.lstrip().startswith('```'):
                en_bloque = not en_bloque
            if en_bloque:
                continue
        for rex, fmt in _COMPILADAS[clase]:
            m = rex.match(linea)
            if not m:
                continue
            if fmt == 'f':
                nombre = m.group(1)
                if nombre in _KW:
                    continue
                args = (m.group(2) if m.lastindex and m.lastindex >= 2 else '') or ''
                texto_item = f"{nombre}({' '.join(args.split())[:60]})"
            else:
                texto_item = fmt.format(*m.groups())
            if clase == 'md':
                nivel = len(m.group(1)) - 1
                texto_item = m.group(2)
            else:
                nivel = 1 if (len(linea) - len(linea.lstrip()) > 0) else 0
            items.append((n, nivel, texto_item.strip()))
            break
    return items


def _agrupar_repetidos(items, minimo=3):
    """Junta hermanos seguidos del mismo tipo: '77-448 Sprite2D ×58: g1 g58 g63 …'."""
    res, i = [], 0
    while i < len(items):
        n, nivel, nombre, tipo = items[i]
        j = i
        while (j < len(items) and items[j][1] == nivel and items[j][3] == tipo and tipo
               and not (j + 1 < len(items) and items[j + 1][1] > nivel)):
            j += 1
        if j - i >= minimo:
            nombres = ' '.join(x[2] for x in items[i:i + 3]) + (' …' if j - i > 3 else '')
            res.append((f"{n}-{items[j - 1][0]}", nivel,
                        f"{tipo.lstrip('=')} ×{j - i}: {nombres}"))
            i = j
        else:
            if tipo.startswith('='):
                txt = nombre + tipo
            else:
                txt = nombre if not tipo or tipo == nombre else f"{nombre}:{tipo}"
            res.append((n, nivel, txt))
            i += 1
    return res


def _mapa_tscn(texto):
    """Escena de Godot: árbol de nodos (nombre:tipo o nombre=escena) y sus scripts."""
    recursos, nodos, scripts = {}, [], []
    for n, linea in enumerate(texto.split('\n'), 1):
        if linea.startswith('[ext_resource'):
            ruta = re.search(r'path="([^"]+)"', linea)
            ident = re.search(r'\bid="?([^"\s\]]+)', linea)
            if ruta and ident:
                recursos[ident.group(1)] = ruta.group(1)
                if ruta.group(1).endswith(('.gd', '.cs')):
                    scripts.append(ruta.group(1).replace('res://', ''))
        elif linea.startswith('[node '):
            nombre = re.search(r'\bname="([^"]*)"', linea)
            tipo = re.search(r'\btype="([^"]*)"', linea)
            padre = re.search(r'\bparent="([^"]*)"', linea)
            inst = re.search(r'instance=ExtResource\(\s*"?([^")\s]+)', linea)
            if not nombre:
                continue
            nivel = 0 if padre is None else (1 if padre.group(1) == '.'
                                             else 2 + padre.group(1).count('/'))
            t = tipo.group(1) if tipo else ''
            if inst:
                escena = recursos.get(inst.group(1), '?').rsplit('/', 1)[-1]
                nodos.append((n, nivel, nombre.group(1), '=' + escena))
            else:
                nodos.append((n, nivel, nombre.group(1), t))
    cab = ('script ' + ', '.join(scripts)) if scripts else ''
    return cab, _agrupar_repetidos(nodos)


def _mapa_archivo(ruta_abs, texto):
    """Devuelve (cantidad de líneas, texto extra para la cabecera, definiciones)."""
    ext = os.path.splitext(ruta_abs)[1].lower()
    n_lineas = texto.count('\n') + (0 if texto.endswith('\n') or not texto else 1)
    cab, items = '', []
    if ext == '.py':
        items = _mapa_python(texto) or []
    elif ext == '.tscn':
        cab, items = _mapa_tscn(texto)
    elif ext in _REGLAS_POR_EXT:
        items = _mapa_regex(texto, _REGLAS_POR_EXT[ext])
        if ext == '.gd':   # class_name y extends van en la cabecera
            propio = [t[11:] for _, _, t in items if t.startswith('class_name ')]
            padre = [t[8:] for _, _, t in items if t.startswith('extends ')]
            cab = ' '.join(propio) + (' < ' + padre[0] if padre else '')
            items = [i for i in items if not i[2].startswith(('class_name ', 'extends '))]
    return n_lineas, cab.strip(), items


_DIRS_SECUNDARIOS = {'test', 'tests', 'docs', 'doc', 'example', 'examples', 'demo', 'demos',
                     'addons', 'vendor', 'third_party', 'thirdparty'}


def _prioridad_mapa(rel):
    """Primero el código propio, después escenas, pruebas/ejemplos y al final textos."""
    ext = os.path.splitext(rel)[1].lower()
    if ext == '.md':
        return 3
    if set(p.lower() for p in rel.split('/')[:-1]) & _DIRS_SECUNDARIOS:
        return 2
    return 1 if ext == '.tscn' else 0


def _contar_por_carpeta(rels):
    c = Counter((r.split('/', 1)[0] + '/') if '/' in r else './' for r in rels)
    return ', '.join(f"{_q(k)} {v}" for k, v in c.most_common(8))


def mapa(ruta='.', solo=None, excluir=None, max_por_archivo=60, max_lineas=600):
    """
    Esqueleto del código: por archivo, funciones y clases con su número de
    línea y sus parámetros. Sirve para decidir QUÉ leer sin leer todo.
        chispita_core/ops.py 705
         56 parse_size(texto)
        125 iter_files(base, mods)
    """
    _existe(ruta)
    raiz = os.path.abspath(ruta)
    if os.path.isfile(raiz):
        archivos, raiz = [os.path.basename(raiz)], os.path.dirname(raiz)
    else:
        archivos = [a for a in _filtrar(listar_archivos(raiz), lista_patrones(solo),
                                        lista_patrones(excluir))
                    if os.path.splitext(a)[1].lower() in EXT_ESQUEMA]
        archivos.sort(key=lambda a: (_prioridad_mapa(a), a))
    max_por_archivo = max_por_archivo or 10 ** 9
    max_lineas = max_lineas or float('inf')
    lineas = [_cabecera(raiz, _t('h_mapa_titulo', n=len(archivos)))]
    vacios = []
    cortados = []
    for a in archivos:
        abs_ = os.path.join(raiz, a)
        if len(lineas) > max_lineas:
            if es_texto(abs_):
                cortados.append(a)
            continue
        texto = _leer_texto(abs_)
        if texto is None:
            continue
        try:
            n, cab, items = _mapa_archivo(abs_, texto)
        except RecursionError:
            continue
        if not items and not cab:
            vacios.append(f"{_q(a)} {n}")
            continue
        lineas.append(f"{_q(a)} {n}" + (f" · {cab}" if cab else ''))
        for ln, nivel, txt in items[:max_por_archivo]:
            lineas.append(f"{' ' * (nivel + 1)}{ln} {txt}")
        if len(items) > max_por_archivo:
            lineas.append(' ' + _t('h_mas', n=len(items) - max_por_archivo))
    if vacios:
        lineas.append(_t('h_sin_defs') + ' ' + '; '.join(vacios))
    if cortados:
        lineas.append(_t('h_corte_mapa', n=len(cortados), d=_contar_por_carpeta(cortados)))
    return "\n".join(lineas)


# ==========================================================================
#  BUSCAR (como grep, pero agrupado y con topes)
# ==========================================================================
def buscar(patron, ruta='.', solo=None, excluir=None, max_por_archivo=15, max_total=150,
           contexto=0, literal=False, distinguir=True):
    """
    Busca una expresión regular en los archivos de texto. La ruta de cada
    archivo se escribe una sola vez y las coincidencias van debajo.
        src/click/termui.py
        367:def echo_via_pager(
    """
    _existe(ruta)
    try:
        rex = re.compile(re.escape(patron) if literal else patron,
                         0 if distinguir else re.IGNORECASE)
    except re.error as e:
        raise ValueError(_t('h_patron_malo', e=e))
    raiz = os.path.abspath(ruta)
    if os.path.isfile(raiz):
        archivos, raiz = [os.path.basename(raiz)], os.path.dirname(raiz)
    else:
        archivos = _filtrar(listar_archivos(raiz), lista_patrones(solo), lista_patrones(excluir))
    max_por_archivo = max_por_archivo or 10 ** 9
    max_total = max_total or 10 ** 9
    cuerpo = []
    total = 0
    con_hits = 0
    mostradas = 0
    grandes = []
    for a in archivos:
        abs_ = os.path.join(raiz, a)
        texto = _leer_texto(abs_)
        if texto is None:
            if _muy_grande(abs_):
                grandes.append(a)
            continue
        lineas = texto.split('\n')
        hits = [i for i, l in enumerate(lineas) if rex.search(l)]
        if not hits:
            continue
        con_hits += 1
        total += len(hits)
        if mostradas >= max_total:
            continue
        cuerpo.append(_q(a))
        tope = hits[:max(0, min(max_por_archivo, max_total - mostradas))]
        ultimo = -1
        for h in tope:
            desde = max(0, h - contexto)
            hasta = min(len(lineas) - 1, h + contexto)
            for i in range(max(desde, ultimo + 1), hasta + 1):
                txt = lineas[i].strip()
                if len(txt) > MAX_LARGO_LINEA:
                    txt = txt[:MAX_LARGO_LINEA] + '…'
                sep = ':' if i == h or rex.search(lineas[i]) else '-'
                cuerpo.append(f"{i + 1}{sep}{txt}")
            ultimo = max(ultimo, hasta)
        mostradas += len(tope)
        if len(hits) > len(tope):
            cuerpo.append(_t('h_mas', n=len(hits) - len(tope)))
    cab = _t('h_busca_titulo', n=total, a=con_hits, p=patron)
    if grandes:
        cab += ' ' + _t('h_busca_grandes', l=', '.join(grandes[:8]) + (' …' if len(grandes) > 8 else ''))
    if not archivos:
        cab += ' ' + _t('h_busca_ninguno')
    if total == 0:
        return cab
    if mostradas < total and con_hits > 0:
        cab += ' ' + _t('h_busca_corte', m=mostradas)
    return cab + "\n" + "\n".join(cuerpo)


# ==========================================================================
#  LEER (varios archivos y rangos en una sola llamada)
# ==========================================================================
_RANGO = re.compile(r'^(.*?):(\d+)(?:-(\d+))?$')


def separar_rango(espec):
    """'ops.py:10-40' -> ('ops.py', 10, 40). No confunde 'C:/x'."""
    m = _RANGO.match(espec.strip())
    if m and m.group(1) and not re.fullmatch(r'[A-Za-z]', m.group(1)):
        ini = int(m.group(2))
        fin = int(m.group(3)) if m.group(3) else ini
        return m.group(1), min(ini, fin), max(ini, fin)
    return espec.strip(), None, None


def leer(especificaciones, base='.', numeros=False, max_lineas=2000, fallas=None):
    """
    Contenido de uno o varios archivos, con rangos opcionales:
        leer(['core/ops.py:56-81', 'README.md'])
    Sin número de línea por defecto (es lo que más encarece una lectura).
    En 'fallas' (una lista) se anota lo que no se pudo leer.
    """
    fallas = [] if fallas is None else fallas
    if isinstance(especificaciones, str):
        especificaciones = [e for e in especificaciones.split(';') if e.strip()]
    partes = []
    for espec in especificaciones:
        ruta, ini, fin = separar_rango(espec)
        ruta_limpia = ruta.replace('res://', '').replace('\\', '/')
        abs_ = ruta_limpia if os.path.isabs(ruta_limpia) else os.path.join(base, ruta_limpia)
        if not os.path.isfile(abs_):
            partes.append(f"=== {ruta_limpia}\n{_t('h_no_existe', ruta=ruta_limpia)}")
            fallas.append(_t('h_no_existe', ruta=ruta_limpia))
            continue
        if not es_texto(abs_):
            partes.append(f"=== {ruta_limpia}\n{_t('h_binario')}")
            fallas.append(f"{ruta_limpia}: {_t('h_binario')}")
            continue
        lineas = _leer(abs_).split('\n')
        if lineas and lineas[-1] == '':
            lineas.pop()
        total = len(lineas)
        ini = ini or 1
        if ini > max(total, 1):
            partes.append(f"=== {ruta_limpia}\n{_t('h_sin_renglones', t=total, ruta=ruta_limpia)}")
            fallas.append(_t('h_sin_renglones', t=total, ruta=ruta_limpia))
            continue
        fin = min(fin or total, total)
        seleccion = lineas[ini - 1:fin]
        aviso = ''
        if len(seleccion) > max_lineas:
            seleccion = seleccion[:max_lineas]
            aviso = '\n' + _t('h_corte_leer', m=max_lineas, t=total)
        if numeros:
            seleccion = [f"{i}\t{l}" for i, l in enumerate(seleccion, ini)]
        rango = '' if (ini == 1 and fin == total) else f" {ini}-{fin}/{total}"
        partes.append(f"=== {ruta_limpia}{rango}\n" + "\n".join(seleccion) + aviso)
    return "\n\n".join(partes)


# ==========================================================================
#  RESUMEN (primer vistazo en una sola llamada)
# ==========================================================================
_MANIFIESTOS = ['README.md', 'README.rst', 'README.txt', 'README', 'CLAUDE.md', 'AGENTS.md',
                'project.godot', 'package.json', 'pyproject.toml', 'requirements.txt',
                'Cargo.toml', 'go.mod', 'pom.xml', 'build.gradle', 'composer.json',
                'Dockerfile', 'Makefile', 'docker-compose.yml', '.sln', 'CMakeLists.txt']


def _git_resumen(raiz):
    try:
        def g(*args):
            r = correr(['git', *args], cwd=raiz, capture_output=True, text=True,
                               encoding='utf-8', errors='replace')
            return r.stdout.strip() if r.returncode == 0 else ''
        es_repo, rama, ult, estado = a_la_vez(
            lambda: g('rev-parse', '--git-dir'), lambda: g('branch', '--show-current'),
            lambda: g('log', '-1', '--format=%h %ad %s', '--date=short'), lambda: g('status', '--porcelain'))
        if not es_repo:
            return None
        cambios = len([l for l in estado.splitlines() if l.strip()])
        return f"git: {rama or 'HEAD'} · {ult[:90]} · " + (_t('h_git_limpio') if cambios == 0
                                                 else _t('h_git_cambios', n=cambios))
    except OSError:
        return None


def _datos_godot(ruta):
    datos = {}
    try:
        for linea in _leer(ruta).split('\n'):
            m = re.match(r'^(config/name|run/main_scene|config/features)\s*=\s*(.+)$', linea)
            if m:
                datos[m.group(1)] = m.group(2).strip().strip('"')
    except OSError:
        pass
    return datos


def resumen(ruta='.', lineas_readme=8):
    """Qué es el proyecto, qué tiene, qué pesa y de qué trata, en ~300 tokens."""
    _existe(ruta)
    raiz = os.path.abspath(ruta)
    archivos, git = a_la_vez(lambda: listar_archivos(raiz), lambda: _git_resumen(raiz))
    tam = {}
    for a in archivos:
        try:
            tam[a] = os.path.getsize(os.path.join(raiz, a))
        except OSError:
            tam[a] = 0
    total = sum(tam.values())
    por_ext = {}
    for a in archivos:
        e = os.path.splitext(a)[1].lower() or _t('ops_sin_ext')
        c = por_ext.setdefault(e, [0, 0])
        c[0] += 1
        c[1] += tam[a]
    por_dir = {}
    for a in archivos:
        d = a.split('/', 1)[0] + '/' if '/' in a else './'
        c = por_dir.setdefault(d, [0, 0])
        c[0] += 1
        c[1] += tam[a]
    lineas = [_cabecera(raiz, _t('h_n_archivos_peso', n=len(archivos), s=human_size(total)))]
    if git:
        lineas.append(git)
    top_ext = sorted(por_ext.items(), key=lambda kv: -kv[1][0])[:8]
    lineas.append(_t('h_tipos') + ' ' + ' · '.join(
        f"{e} {c[0]} ({human_size(c[1])})" for e, c in top_ext))
    top_dir = sorted(por_dir.items(), key=lambda kv: -kv[1][1])[:12]
    lineas.append(_t('h_carpetas') + ' ' + ' · '.join(
        f"{_q(d)} {c[0]} ({human_size(c[1])})" for d, c in top_dir))
    grandes = sorted(tam.items(), key=lambda kv: -kv[1])[:5]
    lineas.append(_t('h_pesados') + ' ' + '; '.join(
        f"{_q(a)} {human_size(s)}" for a, s in grandes))
    codigo = sorted((a for a in archivos if os.path.splitext(a)[1].lower() in EXT_CODIGO),
                    key=lambda a: -tam[a])[:6]
    if codigo:
        def nlin(a):
            try:
                return _leer(os.path.join(raiz, a)).count('\n') + 1
            except OSError:
                return 0
        lineas.append(_t('h_codigo') + ' ' + '; '.join(f"{_q(a)} {nlin(a)}" for a in codigo))
    manifiestos = [a for a in archivos if '/' not in a and
                   (a in _MANIFIESTOS or a.endswith('.sln'))]
    if manifiestos:
        lineas.append(_t('h_claves') + ' ' + ' '.join(_q(m) for m in manifiestos))
    if 'project.godot' in archivos:
        g = _datos_godot(os.path.join(raiz, 'project.godot'))
        lineas.append('Godot: ' + ' · '.join(f"{k.split('/')[-1]}={v}" for k, v in g.items()))
    readme = next((a for a in archivos if '/' not in a and a.lower().startswith('readme')), None)
    if readme:
        cuerpo = [l.strip() for l in _leer(os.path.join(raiz, readme)).split('\n')
                  if l.strip() and not l.strip().startswith(('<', '[![', '![', '---', '***', '===', '```'))]
        cuerpo = [l if len(l) <= MAX_LARGO_LINEA else l[:MAX_LARGO_LINEA] + '…'
                  for l in cuerpo[:lineas_readme]]
        lineas.append(f"{readme}:\n" + "\n".join(cuerpo))
    return "\n".join(lineas)
