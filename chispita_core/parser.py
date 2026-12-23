import re
from bisect import bisect_left

from .utils import INVISIBLES as _INVISIBLES, limpiar_nombre, unescape_special_sequences

# ==========================================================================
#  MODIFICADORES CONOCIDOS (v2.0)
#  Se usan como whitelist para distinguir una línea "key: value" (modificador)
#  de una línea de datos (por ejemplo una ruta de Windows "C:/Users/...").
#  Esto es CRÍTICO: sin la whitelist, "C:/Users" se leería como el
#  modificador key="C", value="/Users..." y corrompería los BATCH_*.
# ==========================================================================
MODIFICADORES_CONOCIDOS = {
    # Filtrado
    'exclude', 'only', 'depth', 'include_hidden', 'follow_junctions',
    # Tamaño
    'min_size', 'max_size',
    # Fecha
    'older_than', 'newer_than', 'by',
    # Salida
    'format', 'sort', 'top', 'group_by', 'output_to',
    # Contenido / hashing
    'hash_algo', 'hash_sample',
    # Seguridad
    'dry_run', 'max_affected', 'confirm',
    # Renombrado y búsqueda
    'pattern', 'template',
    # Bajo consumo de tokens (v2.2)
    'base', 'context', 'max_per_file', 'ignore_case',
    # Bajar repositorios (v2.2)
    'dest', 'branch', 'method',
}

# Comandos cuyo cuerpo es CONTENIDO LITERAL de archivo: no se parsean
# modificadores dentro de ellos (romperían el contenido).
COMANDOS_CON_CONTENIDO = {'CREAR', 'REPLACE_BLOCK'}

# Un comando de estos que quedó sin <<<END>>> se informa: la respuesta de la IA vino cortada.
COMANDOS_CONOCIDOS = COMANDOS_CON_CONTENIDO | {
    'ELIMINAR', 'CONFIG', 'BATCH_MOVE', 'BATCH_RENAME', 'TRASH', 'DOWNLOAD_REPO', 'GIT_COMMIT',
    'EXPORT_ALL', 'EXPORT_FOLDER', 'EXPORT_FILE', 'EXPORT_TREE', 'EXPORT_TREE_FOLDERS',
    'EXPORT_INVENTORY', 'EXPORT_SIZES', 'EXPORT_DUPLICATES', 'EXPORT_MAP', 'EXPORT_SEARCH',
    'EXPORT_OVERVIEW',
}

# Los que suelen inventar los chatbots en lugar del nombre de verdad.
OTROS_NOMBRES = {'CREATE': 'CREAR', 'DELETE': 'ELIMINAR', 'REPLACE': 'REPLACE_BLOCK', 'REEMPLAZAR': 'REPLACE_BLOCK'}

# Estos dicen todo en su primer renglón: que falte el cierre no deja dudas. En los demás sí (a un TRASH cortado le
# puede faltar justo el filtro), así que sin cierre no se ejecutan.
SIN_CIERRE_ALCANZA = {c for c in COMANDOS_CONOCIDOS if c.startswith('EXPORT_')} | {'GIT_COMMIT', 'ELIMINAR'}

TAG_END, TAG_OLD, TAG_NEW = "<<<" + "END>>>", "<<<" + "OLD>>>", "<<<" + "NEW>>>"

# Lo que un chat le agrega alrededor a un renglón: sangría, negrita, cita, espacios raros o invisibles.
_ADORNO = r'[ \t\xa0>*_`' + _INVISIBLES + ']*'
# ...y al principio, además, un título (###) o la marca de una lista (1. o -). Una sola forma de leer cada letra: sin eso
# un renglón larguísimo no termina más.
_ANTES = r'(?:[ \t\xa0>*_`' + _INVISIBLES + r']|(?:#{1,6}|\d{1,3}[.)]|[-+•·])[ \t])*'
_NOMBRES = '|'.join(n.replace('_', '[ _-]') for n in sorted(COMANDOS_CONOCIDOS | set(OTROS_NOMBRES), key=len, reverse=True))
_LARGAS = '‐‑‒–—―−'
_RAYAS = '(?:-{2,}|-*[' + _LARGAS + ']+-*)'

# La forma exacta, y la que se le perdona a un chatbot (solo con el nombre de un comando de verdad).
_EXACTO = re.compile(r'^---(\w+)(?::([^\r\n]+?))?---[ \t]*\r?$', re.MULTILINE)
_PARECIDO = re.compile(
    '^(' + _ANTES + ')' + _RAYAS + r'[ \t]*(' + _NOMBRES + r')[ \t]*(?:[:：]([^\r\n]*?))?[ \t]*(?:(' + _RAYAS + ')[*_`]*[ \t]*[:：]?)?'
    + _ADORNO + r'\r?$', re.MULTILINE | re.IGNORECASE)
# ---CREAR a.py---: sin los dos puntos
_SIN_DOS_PUNTOS = re.compile(
    '^(' + _ANTES + ')' + _RAYAS + r'[ \t]*(' + _NOMBRES + r')[ \t]+(\S*[./\\]\S*?)[ \t]*(' + _RAYAS + ')' + _ADORNO + r'\r?$', re.MULTILINE)
# ---CREAR:a.py--- (nuevo): con algo escrito después
_CON_COLA = re.compile(
    '^(' + _ANTES + ')' + _RAYAS + r'[ \t]*(' + _NOMBRES + r')[ \t]*[:：]([^\r\n]*?\S)[ \t]*(' + _RAYAS + r')[*_`]*[ \t:：]+(\S[^\r\n]*?)[ \t]*\r?$',
    re.MULTILINE | re.IGNORECASE)
_ACLARACION = re.compile(r'\([^()]*\)[*_`]*$|#|//|<!--|←|<-')
_AGREGADO = re.compile(r'\.\w{1,8}[ \t]+(?:\(.*\)|#.*|//.*|←.*|<-.*)$')       # "a.py (nuevo)" no es el nombre de un archivo


def _etiqueta(nombres):
    return re.compile('^' + _ADORNO + r'<{2,4}[ \t]*(?:' + nombres + r')[ \t]*>{2,4}' + _ADORNO + r'\r?$',
                      re.MULTILINE | re.IGNORECASE)


_OLD_PARECIDO, _NEW_PARECIDO = _etiqueta('OLD'), _etiqueta('NEW')
# También pegado al final del último renglón
_FIN_PARECIDO = re.compile(_etiqueta('END|FIN').pattern + r'|(?<!\\)' + re.escape(TAG_END) + r'[ \t]*\r?$',
                           re.MULTILINE | re.IGNORECASE)
_SIGUE_NEW = re.compile(r'[^\n]*\n(?:[ \t]*(?:```\w*)?[ \t]*\r?\n)*(?=' + re.escape(TAG_NEW) + ')')
_CERCA = re.compile(r'^[ \t]*(?:```+|~~~+)[\w+#.-]*[ \t]*$')
_CON_CLAVES = ('.yml', '.yaml', '.env', '.ini', '.cfg', '.toml', '.md', '.txt', '.rst')     # "dry_run: true" puede ser lo que dice
_CON_CERCAS = ('.md', '.markdown', '.mdx', '.mdc', '.rst', '.txt', '.adoc', '.asciidoc', '.org', '.textile')     # acá las ``` pueden ser parte del texto


def _limpiar_saltos_finales(raw):
    """Elimina un único salto de línea final (\\r\\n o \\n)."""
    if raw.endswith('\r\n'):
        return raw[:-2]
    if raw.endswith('\n'):
        return raw[:-1]
    return raw


def separar_modificadores(cuerpo):
    """
    Separa el cuerpo de un comando declarativo en:
      - modificadores: dict {clave: valor} (solo claves en la whitelist)
      - lineas: lista de líneas que NO son modificadores (ej. rutas en BATCH_MOVE)
    Ignora líneas vacías al armar 'lineas'. 'Dry-Run' vale igual que 'dry_run'. Uno
    repetido con otro valor queda en 'lineas': no se sabe cuál vale.
    """
    modificadores = {}
    lineas = []
    for linea in cuerpo.splitlines():
        stripped = linea.strip()
        if not stripped or _CERCA.match(stripped):
            continue
        m = re.match(r'^([a-zA-Z_][a-zA-Z0-9_-]*)\s*:\s*(.*)$', stripped)
        clave = m.group(1).lower().replace('-', '_') if m else None
        valor = m.group(2).strip() if m else None
        if clave in ('only', 'exclude') and modificadores.get(clave) and valor:
            modificadores[clave] += ', ' + valor        # los dos valen
        elif clave in MODIFICADORES_CONOCIDOS and modificadores.get(clave, valor) == valor:
            modificadores[clave] = valor
        else:
            lineas.append(stripped)
    return modificadores, lineas


def _nombre_de(texto):
    """El nombre de verdad del comando escrito como 'Replace Block', 'create'..."""
    nombre = re.sub('[ -]', '_', texto.upper())
    return OTROS_NOMBRES.get(nombre, nombre)


class _Orden:
    """Un encabezado del supertexto: qué pide, dónde está y si vino escrito tal cual."""
    __slots__ = ('nombre', 'ruta', 'inicio', 'cuerpo', 'sangria', 'exacto', 'cerrado', 'marca', 'pelado', 'error')

    def __init__(self, m, exacto, cola=None):
        self.exacto, self.inicio, self.cuerpo = exacto, m.start(), m.end() + 1
        nombre, ruta = m.group(1 if exacto else 2), m.group(2 if exacto else 3)
        self.ruta = (limpiar_nombre(ruta) if ruta else '') or None
        conocido = _nombre_de(nombre) if self.ruta or not exacto and nombre.upper() not in OTROS_NOMBRES else nombre.upper()
        self.nombre = conocido if conocido in COMANDOS_CONOCIDOS else nombre
        antes = '' if exacto else m.group(1)
        self.sangria = re.match(r'[ \t\xa0]*', antes).group()
        self.pelado = not antes.strip()
        # La marca de lista o de título: "1", "#", "-" o nada
        self.marca = re.sub(r'\d+', '1', re.sub(r'[ \t\xa0>*_`' + _INVISIBLES + ']', '', antes))
        if self.marca and '#' not in self.marca:
            self.sangria = ' ' * len(antes.rstrip('*_`'))       # en una lista, lo de abajo viene corrido hasta acá
        self.cerrado = exacto or bool(m.group(4))       # sin las rayas del final, la ruta pudo venir cortada
        self.error = None
        if cola and not (self.nombre in COMANDOS_CON_CONTENIDO or self.nombre.startswith('EXPORT_')) or (
                cola and not _ACLARACION.match(cola)):
            self.error = 'cli_mal_escrito'              # "---ELIMINAR:src--- solo los viejos" pide otra cosa
        elif self.ruta and self.nombre in COMANDOS_CON_CONTENIDO | {'ELIMINAR', 'TRASH'} and (
                _AGREGADO.search(self.ruta) or re.search(r'---\s|\s---|---(?:' + _NOMBRES + r')\b', self.ruta)
                or not self.cerrado and re.search(r'\s|--', self.ruta)):
            self.error = 'cli_mal_escrito'


def _renglones_con(texto, marca, al_principio=False):
    """Dónde empieza cada renglón que tiene (o que empieza con) 'marca'. Se usa en cada tecla que se escribe en la
    ventana: buscar así es varias veces más rápido que probar una expresión en cada renglón."""
    if al_principio:
        if texto.startswith(marca):
            yield 0
        marca = '\n' + marca
    i = texto.find(marca)
    while i >= 0:
        yield i + 1 if al_principio else texto.rfind('\n', 0, i) + 1
        i = i + 1 if al_principio else texto.find('\n', i)
        i = texto.find(marca, i) if i >= 0 else -1


def _encabezados(texto):
    """Todos los renglones que son un encabezado, en orden."""
    exactos = (_EXACTO.match(texto, i) for i in _renglones_con(texto, '---', al_principio=True))
    hallados = {m.start(): _Orden(m, True) for m in exactos if m}
    for inicio in {i for raya in ('--', *_LARGAS) for i in _renglones_con(texto, raya)}:
        if inicio in hallados:
            continue
        cola = _CON_COLA.match(texto, inicio)
        m = cola or _SIN_DOS_PUNTOS.match(texto, inicio) or _PARECIDO.match(texto, inicio)
        if not m:
            continue
        orden = _Orden(m, False, cola and cola.group(5))
        if orden.nombre not in COMANDOS_CONOCIDOS or orden.marca and not orden.ruta and not m.group(2).isupper():
            continue
        # "-- delete: algo" es un comentario de SQL, no un comando: sin las rayas del final se pide lo demás exacto
        if orden.cerrado or (orden.ruta and m.group()[len(m.group(1)):].startswith('---' + orden.nombre + ':')):
            hallados[m.start()] = orden
    return [hallados[i] for i in sorted(hallados)]


def _bloques(texto):
    """
    Genera (orden, cuerpo, con_cierre, error, fin) por cada comando; 'fin' es hasta dónde llega.
    Lo que está adentro de un comando, hasta su cierre, es contenido y no cuenta como comando.
    """
    todos = _encabezados(texto)
    cierres = list(_renglones_con(texto, TAG_END, al_principio=True))
    inicios = [o.inicio for o in todos]
    marcas = {o.marca for o in todos if not o.exacto}

    def proximos(cuenta):
        """Desde cada posición, cuál es el próximo comando conocido que 'cuenta'."""
        lista = [len(todos)] * (len(todos) + 1)
        for n in range(len(todos) - 1, -1, -1):
            lista[n] = n if todos[n].nombre in COMANDOS_CONOCIDOS and cuenta(todos[n]) else lista[n + 1]
        return lista
    # Uno a medio escribir solo corta a otro escrito igual: "# --- CONFIG ---" adentro de un archivo es un comentario.
    proximo = {None: proximos(lambda o: o.exacto),
               **{marca: proximos(lambda o, marca=marca: o.exacto or o.marca in ('', marca)) for marca in marcas}}
    i = 0
    while i < len(todos):
        orden, desde = todos[i], min(todos[i].cuerpo, len(texto))
        i += 1
        conocido = orden.nombre in COMANDOS_CONOCIDOS
        k = proximo[None if orden.exacto else orden.marca][i]
        siguiente = todos[k].inicio if k < len(todos) else len(texto)
        n = bisect_left(cierres, desde)
        cierre = cierres[n] if n < len(cierres) else None

        if cierre is not None and cierre > siguiente:
            # Hay otro comando antes del cierre. Si ese trae el suyo escapado, es contenido (un archivo que habla de
            # Chispita); si no, a este le falta el cierre.
            ultimo = inicios[bisect_left(inicios, cierre) - 1]
            if '\\' + TAG_END not in texto[ultimo:cierre]:
                cierre = None
        if cierre is None:
            m = _FIN_PARECIDO.search(texto, desde, siguiente if conocido else min(siguiente, inicios[i] if i < len(todos) else siguiente))
            if m:
                cierre, fin = m.start(), m.end()
            elif not conocido:
                continue                    # tres rayas y una palabra, sin cierre: es texto común
            else:
                yield (orden, texto[desde:siguiente], False,
                       orden.error or (None if orden.nombre in SIN_CIERRE_ALCANZA and orden.cerrado else 'cli_cortado'), desde)
                i = k
                continue
        else:
            fin = cierre + len(TAG_END)
        cuerpo = texto[desde:cierre]
        if orden.nombre == 'REPLACE_BLOCK' and not _NEW_PARECIDO.search(cuerpo):
            # A veces cierran también el OLD, y el NEW queda afuera
            m = _SIGUE_NEW.match(texto, fin)
            n = bisect_left(cierres, fin)
            if m and n < len(cierres) and cierres[n] <= siguiente:
                cuerpo += texto[m.end():cierres[n]]
                fin = cierres[n] + len(TAG_END)
        yield orden, cuerpo, True, orden.error, fin
        while i < len(todos) and todos[i].inicio < fin:
            i += 1


_ABRE_O_CIERRA = re.compile(r'^[ \t>]*(?:```+|~~~+)[^`]*$')
_NO_LO_PIDE = re.compile(
    r"\bno (?:l[oae]s? |se |te )?(?:hago|hice|borr\w*|elimin\w*|toqu?\w*|ejecut\w*|inclu\w*|corras|uses|recomiendo)\b|\btodav[ií]a no\b|\bconfirm"
    r"|\bsi (?:quer[eé]s|quieres|prefer[ií]s|ya no)\b|\bpod(?:[eé]s|r[ií]as)\b|\bpuedes\b|\bopcional|\boptional|\bif you\b|\bnot yet\b"
    r"|\b(?:do not|don't|won't|did not|didn't|you (?:can|could|may))\b", re.IGNORECASE)


def _afuera_del_codigo(texto, bloques):
    """
    Los ELIMINAR sin cierre que están afuera del bloque de código, cuando otros comandos vinieron adentro: "eso no lo hago:
    ---ELIMINAR:viejo.py---" lo nombra y no lo pide, y no hay cómo saberlo.
    """
    adentro, pos, sueltos, hay, negados = False, 0, set(), False, set()
    for orden, _, cerrado, _, fin in bloques:
        previos = texto[pos:orden.inicio].split('\n')
        for linea in previos:
            if _ABRE_O_CIERRA.match(linea):
                adentro = not adentro
        ultimo = next((l for l in reversed(previos) if l.strip()), '')
        if orden.nombre == 'ELIMINAR' and not cerrado and not adentro and _NO_LO_PIDE.search(ultimo):
            negados.add(orden)
        pos = max(fin, orden.inicio)
        if adentro:
            hay = True
        elif orden.nombre == 'ELIMINAR' and not cerrado:
            sueltos.add(orden)
    return sueltos | negados if hay else negados


def _trae_algo(orden, cuerpo):
    """Si abajo de ese encabezado sin cierre hay algo para hacer, y no la explicación de lo que hace."""
    if orden.nombre in COMANDOS_CON_CONTENIDO:
        # Una mención viene en una lista, en negrita o entre comillas. Solo en su renglón y con texto abajo, es el comando
        return bool(_OLD_PARECIDO.search(cuerpo) if orden.nombre == 'REPLACE_BLOCK' else orden.pelado and cuerpo.strip())
    return bool(re.search('->|→', cuerpo) or orden.nombre not in SIN_CIERRE_ALCANZA and _datos_sueltos(cuerpo))


def _pedidos(texto):
    """Los bloques, sin las menciones: "1. ---CREAR:a.py---" en la explicación nombra al comando que está más abajo."""
    bloques = list(_bloques(texto))
    de_verdad = {(o.nombre, o.ruta) for o, _, cerrado, error, _ in bloques if not error and (cerrado or o.exacto)}
    vistos, salida = set(), []
    for b in bloques:
        orden, cuerpo, cerrado, _, _ = b
        clave = (orden.nombre, orden.ruta)
        if orden.exacto or cerrado or _trae_algo(orden, cuerpo) or not (clave in de_verdad or clave in vistos):
            salida.append(b)
        vistos.add(clave)
    sueltos = _afuera_del_codigo(texto, salida)
    return [(o, c, cerrado, error or ('cli_eliminar_suelto' if o in sueltos else None), fin) for o, c, cerrado, error, fin in salida]


def ordenes(texto):
    """[(renglón, comando)] de lo que se va a ejecutar: lo que numera la ventana."""
    salida, renglon, antes = [], 1, 0
    for orden, *_ in _pedidos(texto):
        renglon += texto.count('\n', antes, orden.inicio)
        antes = orden.inicio
        salida.append((renglon, orden.nombre))
    return salida


def _sin_sangria(cuerpo, sangria):
    """Si el comando entero vino corrido (adentro de una lista), se saca lo que sobra a la izquierda."""
    if not sangria:
        return cuerpo
    lineas = cuerpo.split('\n')
    if all(l.startswith(sangria) or not l.strip() for l in lineas):
        lineas = [l[len(sangria):] if l.startswith(sangria) else l.lstrip(' \t\xa0') for l in lineas]
    return '\n'.join(lineas)


def sin_cercas(texto, ruta):
    """Saca las ``` que envuelven el código cuando quedaron adentro del comando. En un .md pueden ser parte del texto."""
    if '```' not in texto and '~~~' not in texto:
        return texto
    lineas = texto.split('\n')
    con_algo = [i for i, l in enumerate(lineas) if l.strip()]
    cercas = [i for i in con_algo if _CERCA.match(lineas[i])]
    if not cercas or (ruta or '').lower().endswith(_CON_CERCAS) and not re.match(r'\s*```(md|markdown)\s*$', lineas[cercas[0]]):
        return texto
    if cercas[0] == con_algo[0]:
        hasta = cercas[-1] if len(cercas) > 1 else len(lineas)
        return '\n'.join(lineas[cercas[0] + 1:hasta])
    if len(cercas) == 1 and cercas[0] == con_algo[-1]:
        return '\n'.join(lineas[:cercas[0]])
    return texto


_DE_CODIGO = re.compile(r'\.(?:py|jsx?|tsx?|mjs|cjs|vue|svelte|gd|c|cc|cpp|h|hpp|cs|java|kt|rs|go|rb|php|lua|swift|dart|sh|bat|ps1|sql|html?|css|scss'
                        r'|less|json|ya?ml|toml|ini|cfg|xml|csv|tscn|tres|godot|shader)$', re.IGNORECASE)


def cercas_dudosas(texto, ruta):
    """
    Si las ``` no envuelven todo y nada más: hay código afuera, una frase antes o dos bloques seguidos. Sacarlas perdería
    algo; dejarlas, quedan escritas en el archivo.
    """
    if '```' not in texto and '~~~' not in texto or (ruta or '').lower().endswith(_CON_CERCAS):
        return False
    lineas = [l for l in texto.split('\n') if l.strip()]
    cercas = [i for i, l in enumerate(lineas) if _CERCA.match(l)]

    def margen(linea):
        return len(linea) - len(linea.lstrip())
    if len(cercas) < 2:
        return False
    if cercas[0] == 0:
        segunda = lineas[cercas[1]]
        return cercas[-1] != len(lineas) - 1 or len(cercas) > 2 and segunda.strip() in ('```', '~~~') and margen(segunda) <= margen(lineas[0])
    if cercas[-1] != len(lineas) - 1 or margen(lineas[-1]) > margen(lineas[0]):
        return False
    # Un README sin extensión puede terminar en un ejemplo. "Este es el archivo:" y el bloque, no
    return cercas[0] == 1 and not lineas[0].startswith('#') or bool(_DE_CODIGO.search(ruta or ''))


_DIFF = re.compile(
    r'\A\s*(?:```(?:diff|patch)\b[^\n]*\n\s*)?(?:\*\*\* Begin Patch|\*\*\* (?:Update|Add) File:|Index: [^\n]*\n=+\s*\n|diff --git |--- \S[^\n]*\n\+\+\+ \S'
    r'|@@[^\n]*\n(?=(?:[^\n]*\n)*?[+-])(?:[ +\\@-][^\n]*(?:\n|\Z)|\n)+\Z)')
_CERCA_DIFF = re.compile(r'\A\s*```(?:diff|patch)\b')
_BUSCAR_Y_CAMBIAR = re.compile(r'^<{5,}[ \t]*\S.*^={5,}[ \t]*\r?$.*^>{5,}[ \t]*\S', re.MULTILINE | re.DOTALL)
_EN_VEZ_DEL_ARCHIVO = re.compile(
    r'(?!\{\{|\{%)[\[<({]+[^\n]*\b(?:contenido|content|código|codigo|code|archivo|file)\b[^\n]*[\])>}]+', re.IGNORECASE)
_NO_CAMBIA = re.compile(
    r'(?:#+|//+|/\*+|<!--|--|;+)?[ \t]*[\[({]*[ \t]*(?:(?:archivo |file )?(?:sin cambios|no (?:hay )?cambi(?:a|os)|no changes?(?: needed)?|unchanged)'
    r'|(?:el |the )?(?:mismo contenido|contenido completo|same content|(?:full|complete|entire) (?:content|file)|archivo completo|c[oó]digo completo)\b[^\n=;]{0,40}'
    r'|igual que antes|same as before)[ \t]*[.\])}]*[ \t]*(?:\*/|-->)?', re.IGNORECASE)
_SOLO_PUNTOS = re.compile(r'\s*(?:(?:#|//|--)[^\n]*\n\s*)*(?:\.\.\.|…)\s*')       # solo comentarios y "..."


def no_es_el_archivo(contenido, ruta):
    """Si lo que trae un CREAR son instrucciones para cambiar el archivo, o "[contenido completo]", y no el archivo."""
    ruta = (ruta or '').lower()
    if ruta.endswith(('.diff', '.patch')):
        return False
    marcas = _OLD_PARECIDO.search(contenido) or _NEW_PARECIDO.search(contenido)
    if ruta.endswith(_CON_CERCAS):          # un texto puede explicar cómo son: solo si empieza así
        marcas = marcas and not contenido[:marcas.start()].strip()
        conflicto = False
    else:
        conflicto = _BUSCAR_Y_CAMBIAR.search(contenido) or _CERCA_DIFF.match(contenido)
    solo = contenido.strip()
    return bool(marcas or conflicto or _DIFF.match(contenido) or _NO_CAMBIA.fullmatch(solo) or
                _SOLO_PUNTOS.fullmatch(contenido) and not ruta.endswith('.pyi') or
                _EN_VEZ_DEL_ARCHIVO.fullmatch(solo) and not re.search(r'[/=;:"]', solo))


def _arreglar_espacios(texto):
    """Al copiar de una página, la sangría puede venir con espacios que se ven igual pero rompen el código."""
    if '\xa0' not in texto:
        return texto
    return re.sub(r'^[ \t\xa0]+', lambda m: m.group().replace('\xa0', ' '), texto, flags=re.MULTILINE)


def _contenido(texto, ruta):
    return unescape_special_sequences(_arreglar_espacios(sin_cercas(texto, ruta)))


def _cambios(cuerpo):
    """Los pares (texto actual, texto nuevo) de un REPLACE_BLOCK, o None si está mal armado."""
    def marcas(exacta, parecida):
        for forma in (re.compile('^' + re.escape(exacta) + r'[ \t]*\r?$', re.MULTILINE), parecida):
            halladas = [(m.start(), m.end()) for m in forma.finditer(cuerpo)]
            if halladas:
                # Con una bien escrita y otra parecida, la segunda quedaría escrita adentro del archivo
                return halladas if len(halladas) == len(parecida.findall(cuerpo)) else None
        return []
    olds, news = marcas(TAG_OLD, _OLD_PARECIDO), marcas(TAG_NEW, _NEW_PARECIDO)
    if olds is None or news is None:
        return None
    orden = sorted([(a, b, 'O') for a, b in olds] + [(a, b, 'N') for a, b in news])
    if not orden or ''.join(x[2] for x in orden) != 'ON' * (len(orden) // 2):
        return None
    if any(l.strip() and not _CERCA.match(l) for l in cuerpo[:orden[0][0]].split('\n')):
        return None                 # algo antes del OLD ("dry_run: true"): pasarlo por alto haría otra cosa
    pares = []
    for n in range(0, len(orden), 2):
        viejo = cuerpo[orden[n][1] + 1:orden[n + 1][0]]
        nuevo = cuerpo[orden[n + 1][1] + 1:orden[n + 2][0] if n + 2 < len(orden) else len(cuerpo)]
        if n + 2 < len(orden):
            nuevo = _limpiar_saltos_finales(nuevo)
        pares.append((_limpiar_saltos_finales(viejo), nuevo))
    return pares


def _modificadores_seguidos(cuerpo):
    """De un comando sin cierre, solo los 'clave: valor' pegados al encabezado: lo que sigue es charla."""
    lineas = []
    for linea in cuerpo.split('\n'):
        mods, _ = separar_modificadores(linea)
        if not mods:
            break
        lineas.append(linea)
    return '\n'.join(lineas)


def _datos_sueltos(cuerpo):
    """De un ELIMINAR sin cierre, los renglones que no son charla: un archivo o un filtro. Con eso ya no se sabe qué borrar."""
    return '\n'.join(l for l in (re.sub(r'^\s*(?:[-*•]|\d+[.)])\s+', '', l).strip().strip('`') for l in cuerpo.split('\n'))
                     if separar_modificadores(l)[0] or '://' not in l and re.fullmatch(r'\S*[/\\*]\S*|[^\s.]\S*\.\w{1,8}|\.\w+', l))


# ==========================================================================
#  LO QUE PARECE UN COMANDO Y NO SE ENTENDIÓ
#  Saltearlo en silencio aplicaba el resto (borrados incluidos) y decía que
#  había salido bien. Acá se encuentra, para frenar.
# ==========================================================================
_MENCION = re.compile(r'(?<![\w-])(?:' + '|'.join(n.replace('_', '[ _-]') for n in sorted(COMANDOS_CONOCIDOS, key=len, reverse=True))
                      + r')(?![\w-]*\w)|' + _RAYAS + r'[ \t]*(?i:' + _NOMBRES + r')(?![^\W\d])')
_INVENTADO = re.compile(r'^[^\w\r\n]*(?:\d+[.)][^\w\r\n]*)?---[ \t]*([A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ_]{2,})[ \t]*:[^\r\n]*\S', re.MULTILINE)
# "---NOTA: ...---" y "--- PASO: 1 ---" son títulos de la explicación
_TITULOS = re.compile(r'(?:NOTAS?|NOTES?|PASOS?|STEPS?|IMPORTANTE|IMPORTANT|AVISO|WARNING|ATENCI[OÓ]N|OJO|RESUMEN|SUMMARY|SECCI[OÓ]N|SECTION|PARTE|PART'
                      r'|FASE|EJEMPLO|EXAMPLE|EXPLICACI[OÓ]N|TIPS?|INFO|OPCI[OÓ]N|OPTION|CAMBIOS?|CHANGES?|RESULTADO|OBSERVACI[OÓ]N|RECOMENDACI[OÓ]N)$')
_MARCA_SUELTA, _ETIQUETA_FIN = _etiqueta('END|FIN|OLD|NEW'), _etiqueta('END|FIN')
_SIN_RUTA = ('BATCH_MOVE', 'TRASH', 'GIT_COMMIT')
# Adentro del contenido: algo que quiso ser el cierre, y un renglón con pinta de comando, aunque ese comando no exista
_CIERRE_FALLADO = re.compile('^' + _ADORNO + r'(?:<+|' + _RAYAS + r'[ \t]*)(?:END|FIN)(?:>+|[ \t]*' + _RAYAS + ')?' + _ADORNO + r'\r?$', re.MULTILINE)
_COMO_COMANDO = re.compile('^' + _ANTES + _RAYAS + r'[ \t]*(?:(?:' + _NOMBRES + r')(?![^\W\d])|[A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ_]{2,}[ \t]*:[ \t]*[^\s:]*[./\\*])',
                           re.MULTILINE)


def _parece_ruta(texto):
    return bool(texto) and not re.search(r'\s', texto) and bool(re.search(r'[./\\*]', texto))


def _sospecha(renglon, m, conocidas, adentro):
    """El nombre del comando que ese renglón quiso ser, o None si es una explicación."""
    hallado = m.group()
    antes, resto = renglon[:m.start()], renglon[m.end():]
    rayas = re.match(_RAYAS + r'[ \t]*', hallado) or re.search(_RAYAS + r'[ \t]*$', antes)
    escrito = re.sub('^' + _RAYAS + r'[ \t]*', '', hallado)
    nombre = _nombre_de(escrito)
    if antes.endswith('\\') or antes.rstrip('-' + _LARGAS + ' \t').endswith('\\'):
        return None                         # con la barra adelante es texto
    puntos = re.match(r'[ \t]*[:：]', resto)
    cierra = re.search(_RAYAS + _ADORNO + '$', resto)
    ruta = limpiar_nombre(re.split(_RAYAS + r'(?=[^\w-]|$)', resto[puntos.end():] if puntos else resto)[0].strip().strip('*_`'))
    if (nombre, ruta or None) in conocidas and not adentro:
        return None
    letras = re.search(r'[^\W\d_]', antes)
    if adentro:
        # "# --- DELETE: usuarios ---" y "-- create: x" son títulos y comentarios comunes adentro de un archivo
        clara = rayas and not letras and nombre != 'CONFIG' and (
            puntos and _parece_ruta(ruta) and (escrito.isupper() or cierra)
            or puntos and ruta and escrito.isupper() and re.search('---$', rayas.group())
            or cierra and escrito.isupper() and nombre == re.sub('[ -]', '_', escrito) and (bool(ruta) or nombre in _SIN_RUTA)
            and not ('#' in antes and rayas.group()[-1:] in ' \t'))
    elif rayas and not letras:
        clara = (puntos or cierra or _parece_ruta(ruta)) if escrito.isupper() else _parece_ruta(ruta) and (cierra or puntos)
    elif rayas:
        clara = cierra and _parece_ruta(ruta)
    else:
        ruta = ruta.rstrip('.,;')           # "- REPLACE_BLOCK: main.py" también nombra al de src/main.py, que está más abajo
        clara = not letras and puntos and _parece_ruta(ruta) and not nombre.startswith('EXPORT_') and not any(
            n == nombre and r and ('/' + r.replace('\\', '/')).endswith('/' + ruta.replace('\\', '/').lstrip('./')) for n, r in conocidas)
    return nombre if clara else None


def _marcas_de_cierre(texto, desde, hasta):
    return (m for forma in (_ETIQUETA_FIN, _CIERRE_FALLADO) for m in forma.finditer(texto, desde, hasta))


def _sin_entender(texto, bloques):
    """[(posición, comando, renglón, error)] de lo que parece un comando y no se tomó como tal."""
    conocidas = {(o.nombre, o.ruta) for o, _, _, _, _ in bloques}
    halladas = []

    def mirar(desde, hasta, adentro=False):
        hechos, error = set(), 'cli_adentro' if adentro else 'cli_mal_escrito'
        for m in _MENCION.finditer(texto, desde, hasta):
            inicio = max(texto.rfind('\n', 0, m.start()) + 1, desde)
            if inicio in hechos:
                continue
            hechos.add(inicio)
            fin = texto.find('\n', m.start())
            renglon = texto[inicio:min(fin if fin >= 0 else hasta, hasta)].rstrip('\r')
            nombre = len(renglon) < 500 and _sospecha(renglon, _MENCION.search(renglon), conocidas, adentro)
            if nombre:
                halladas.append((inicio, nombre, renglon.strip(), error))
        if adentro:
            for m in _INVENTADO.finditer(texto, desde, hasta):
                partes = re.search(r'---[^:]+:(.+?)---[ \t]*$', m.group())
                # "---OTRO:x---", tal cual, es la forma de un comando; con espacios puede ser un título
                if partes and (m.group().startswith('---' + m.group(1) + ':') and not re.search(r'\s', partes.group(1))
                               or re.search(r'[/\\]\S|\.\w{1,8}[ \t]*$', partes.group(1))) and _nombre_de(m.group(1)) not in COMANDOS_CONOCIDOS:
                    halladas.append((m.start(), m.group(1), m.group().strip(), error))
            for m in _marcas_de_cierre(texto, desde, hasta):
                if _SIGUE_NEW.match(texto, m.start()):
                    continue            # cerraron también el OLD
                # Vino mal el cierre, y lo que seguía quedó adentro de este archivo
                if _COMO_COMANDO.search(texto, m.end(), hasta) or m.group().strip(' \t*_`>').startswith('<<') and texto[m.end():hasta].strip():
                    halladas.append((m.start(), '?', m.group().strip(), error))
                    break
            return
        for m in _INVENTADO.finditer(texto, desde, hasta):
            if _nombre_de(m.group(1)) not in COMANDOS_CONOCIDOS and not _TITULOS.match(m.group(1)):
                halladas.append((m.start(), m.group(1), m.group().strip(), error))
        for m in _MARCA_SUELTA.finditer(texto, desde, hasta):
            # Un cierre de más, pegado al anterior, no molesta. Con algo en el medio, eso era un comando
            previos = [l for l in texto[desde:m.start()].split('\n') if not _CERCA.match(l)]
            while previos and not previos[-1].strip():
                previos.pop()
            if previos or re.search('OLD|NEW', m.group(), re.IGNORECASE):
                primero = next((i for i in range(len(previos) - 1, -1, -1) if not previos[i].strip()), -1) + 1
                halladas.append((m.start(), '?', (previos[primero] if previos else m.group()).strip()[:80], error))
                break
    pos = 0
    for orden, cuerpo, cerrado, error, fin in bloques:
        if orden.inicio > pos:
            mirar(pos, orden.inicio)
        if cerrado and not error and orden.nombre in COMANDOS_CON_CONTENIDO and '\\' + TAG_END not in cuerpo:
            mirar(min(orden.cuerpo, fin), max(orden.cuerpo, fin - len(TAG_END)), adentro=True)
        pos = max(pos, len(texto) if error == 'cli_cortado' and orden is bloques[-1][0] else fin)
    if pos < len(texto):
        mirar(pos, len(texto))
    return sorted(set(halladas))[:5]


def parsear_supertexto(contenido_texto):
    """
    Parsea el supertexto y retorna una lista de comandos estructurados. Los que
    llegaron cortados o mal armados traen 'error' (clave de i18n) y no se ejecutan.

    - Los declarativos aceptan líneas "clave: valor" (modificadores); en CREAR y
      REPLACE_BLOCK el cuerpo es contenido literal.
    - ---CONFIG--- son flags para toda la corrida.
    - Lo que está escrito tal cual manda. Lo que un chatbot escribe parecido
      (rayas largas, negrita, corrido a la derecha, ``` adentro) se acepta solo
      si no deja dudas; si las deja, se avisa y no se hace.
    - Lo que parece un comando y no se entiende también viene, con su error: si se
      salteara en silencio, se aplicaría una parte y se diría que salió bien.
    """
    if TAG_END not in contenido_texto and '&lt;&lt;' in contenido_texto:
        import html
        contenido_texto = html.unescape(contenido_texto)    # copiado del código de la página
    comandos = []
    bloques = _pedidos(contenido_texto)
    raros = _sin_entender(contenido_texto, bloques)

    def poner_raros(hasta):
        while raros and raros[0][0] < hasta:
            _, nombre, renglon, error = raros.pop(0)
            comandos.append({'comando': nombre, 'ruta': renglon, 'error': error})
    for orden, crudo, con_cierre, error, fin in bloques:
        poner_raros(orden.inicio)
        comando, ruta = orden.nombre, orden.ruta
        if error:
            comandos.append({'comando': comando, 'ruta': ruta, 'error': error})
            continue
        crudo = re.sub(r'\A(?:[ \t]*\r?\n)+', '', crudo) if comando in COMANDOS_CON_CONTENIDO else crudo
        sangria = orden.sangria
        if orden.marca and not contenido_texto[contenido_texto.rfind('\n', 0, fin) + 1:].startswith(sangria):
            sangria = ''            # el cierre no está corrido: lo de adentro tampoco
        cuerpo = _limpiar_saltos_finales(_sin_sangria(crudo, sangria))

        if comando == 'REPLACE_BLOCK':
            pares = _cambios(cuerpo)
            if not pares:
                comandos.append({'comando': comando, 'ruta': ruta, 'error': 'cli_mal_armado'})
            elif any('```' not in viejo and cercas_dudosas(nuevo, ruta) for viejo, nuevo in pares):
                comandos.append({'comando': comando, 'ruta': ruta, 'error': 'cli_cercas'})
                pares = None
            for viejo, nuevo in pares or ():
                comandos.append({
                    'comando': comando,
                    'ruta': ruta,
                    'contenido_old': unescape_special_sequences(viejo),
                    'contenido_new': unescape_special_sequences(_arreglar_espacios(nuevo)),
                    'modificadores': {},
                    'lineas': [],
                })
        elif comando == 'CREAR':
            if re.match(r'\s*dry[_-]run[ \t]*:[^\n]*\n', cuerpo + '\n') and not (ruta or '').lower().endswith(_CON_CLAVES):
                comandos.append({'comando': comando, 'ruta': ruta, 'error': 'cli_crear_simulado'})
                continue
            malo = 'cli_cercas' if cercas_dudosas(cuerpo, ruta) else 'cli_no_es_el_archivo' if no_es_el_archivo(cuerpo, ruta) else None
            if malo:
                comandos.append({'comando': comando, 'ruta': ruta, 'error': malo})
                continue
            comandos.append({
                'comando': comando,
                'ruta': ruta,
                'contenido': _contenido(cuerpo, ruta),
                'modificadores': {},
                'lineas': [],
            })
        else:
            # Comandos declarativos: el cuerpo son modificadores y/o líneas de datos.
            if not con_cierre:
                cuerpo = _datos_sueltos(cuerpo) if comando == 'ELIMINAR' else _modificadores_seguidos(cuerpo)
            modificadores, lineas = separar_modificadores(cuerpo)
            comandos.append({
                'comando': comando,
                'ruta': ruta,
                'contenido': None,
                'modificadores': modificadores,
                'lineas': lineas,
            })
    poner_raros(len(contenido_texto) + 1)
    return comandos
