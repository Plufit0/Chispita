import re
from bisect import bisect_left

from .utils import unescape_special_sequences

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
_INVISIBLES = '\u200b\u200c\u200d\u2060\ufeff'
_ADORNO = r'[ \t\xa0>*_`' + _INVISIBLES + ']*'
_NOMBRES = '|'.join(sorted(COMANDOS_CONOCIDOS | set(OTROS_NOMBRES), key=len, reverse=True))
_RAYAS = r'(?:-{2,}|-*[—–―]+-*)'

# La forma exacta, y la que se le perdona a un chatbot (solo con el nombre de un comando de verdad).
_EXACTO = re.compile(r'^---(\w+)(?::([^\r\n]+?))?---[ \t]*\r?$', re.MULTILINE)
_PARECIDO = re.compile(
    '^(' + _ADORNO + ')' + _RAYAS + r'[ \t]*(' + _NOMBRES + r')[ \t]*(?::([^\r\n]*?))?[ \t]*(' + _RAYAS + ')?'
    + _ADORNO + r'\r?$', re.MULTILINE | re.IGNORECASE)


def _etiqueta(nombres):
    return re.compile('^' + _ADORNO + r'<{2,4}[ \t]*(?:' + nombres + r')[ \t]*>{2,4}' + _ADORNO + r'\r?$',
                      re.MULTILINE | re.IGNORECASE)


_OLD_PARECIDO, _NEW_PARECIDO = _etiqueta('OLD'), _etiqueta('NEW')
# También pegado al final del último renglón
_FIN_PARECIDO = re.compile(_etiqueta('END|FIN').pattern + r'|(?<!\\)' + re.escape(TAG_END) + r'[ \t]*\r?$',
                           re.MULTILINE | re.IGNORECASE)
_SIGUE_NEW = re.compile(r'[^\n]*\n(?:[ \t]*(?:```\w*)?[ \t]*\r?\n)*(?=' + re.escape(TAG_NEW) + ')')
_CERCA = re.compile(r'^[ \t]*(?:```+|~~~+)[\w+#.-]*[ \t]*$')
_CON_CERCAS = ('.md', '.markdown', '.mdx', '.rst', '.txt')     # acá las ``` pueden ser parte del texto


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
    Ignora líneas vacías al armar 'lineas'. 'Dry-Run' vale igual que 'dry_run'.
    """
    modificadores = {}
    lineas = []
    for linea in cuerpo.splitlines():
        stripped = linea.strip()
        if not stripped or _CERCA.match(stripped):
            continue
        m = re.match(r'^([a-zA-Z_][a-zA-Z0-9_-]*)\s*:\s*(.*)$', stripped)
        clave = m.group(1).lower().replace('-', '_') if m else None
        if clave in MODIFICADORES_CONOCIDOS:
            modificadores[clave] = m.group(2).strip()
        else:
            lineas.append(stripped)
    return modificadores, lineas


def limpiar_nombre(ruta):
    """La ruta sin las comillas o la negrita que le haya puesto el chat alrededor."""
    ruta = ruta.strip().strip(_INVISIBLES)
    while len(ruta) > 1:
        for abre, cierra in ('``', '""', "''", '“”', '‘’', '«»', ('**', '**')):
            if ruta.startswith(abre) and ruta.endswith(cierra) and len(ruta) > len(abre) + len(cierra):
                ruta = ruta[len(abre):-len(cierra)].strip()
                break
        else:
            break
    return ruta


class _Orden:
    """Un encabezado del supertexto: qué pide, dónde está y si vino escrito tal cual."""
    __slots__ = ('nombre', 'ruta', 'inicio', 'cuerpo', 'sangria', 'exacto', 'cerrado')

    def __init__(self, m, exacto):
        self.exacto, self.inicio, self.cuerpo = exacto, m.start(), m.end() + 1
        nombre, ruta = m.group(1 if exacto else 2), m.group(2 if exacto else 3)
        self.ruta = (limpiar_nombre(ruta) if ruta else '') or None
        conocido = nombre.upper()
        if self.ruta:
            conocido = OTROS_NOMBRES.get(conocido, conocido)
        self.nombre = conocido if conocido in COMANDOS_CONOCIDOS else nombre
        self.sangria = '' if exacto else re.match(r'[ \t\xa0]*', m.group(1)).group()
        self.cerrado = exacto or bool(m.group(4))       # sin las rayas del final, la ruta pudo venir cortada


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
    for inicio in {i for raya in ('--', '—', '–', '―') for i in _renglones_con(texto, raya)}:
        m = inicio not in hallados and _PARECIDO.match(texto, inicio)
        if not m:
            continue
        orden = _Orden(m, False)
        # "-- delete: algo" es un comentario de SQL, no un comando: sin las rayas del final se pide lo demás exacto
        if orden.cerrado or (orden.ruta and m.group().startswith('---' + orden.nombre + ':')):
            if orden.nombre in COMANDOS_CONOCIDOS:
                hallados[m.start()] = orden
    return [hallados[i] for i in sorted(hallados)]


def _bloques(texto):
    """
    Genera (orden, cuerpo, con_cierre, error) por cada comando.
    Lo que está adentro de un comando, hasta su cierre, es contenido y no cuenta como comando.
    """
    todos = _encabezados(texto)
    cierres = list(_renglones_con(texto, TAG_END, al_principio=True))
    inicios = [o.inicio for o in todos]
    # Desde cada posición, cuál es el próximo comando conocido (cualquiera, y escrito tal cual)
    proximo, proximo_exacto = [len(todos)] * (len(todos) + 1), [len(todos)] * (len(todos) + 1)
    for n in range(len(todos) - 1, -1, -1):
        conocido = todos[n].nombre in COMANDOS_CONOCIDOS
        proximo[n] = n if conocido else proximo[n + 1]
        proximo_exacto[n] = n if conocido and todos[n].exacto else proximo_exacto[n + 1]
    i = 0
    while i < len(todos):
        orden, desde = todos[i], min(todos[i].cuerpo, len(texto))
        i += 1
        conocido = orden.nombre in COMANDOS_CONOCIDOS
        # El próximo comando que podría ser de verdad: uno a medio escribir solo cuenta si este también lo está.
        k = (proximo_exacto if orden.exacto else proximo)[i]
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
                       None if orden.nombre in SIN_CIERRE_ALCANZA and orden.cerrado else 'cli_cortado')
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
        yield orden, cuerpo, True, None
        while i < len(todos) and todos[i].inicio < fin:
            i += 1


def ordenes(texto):
    """[(renglón, comando)] de lo que se va a ejecutar: lo que numera la ventana."""
    salida, renglon, antes = [], 1, 0
    for orden, *_ in _bloques(texto):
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
                return halladas
        return []
    olds, news = marcas(TAG_OLD, _OLD_PARECIDO), marcas(TAG_NEW, _NEW_PARECIDO)
    orden = sorted([(a, b, 'O') for a, b in olds] + [(a, b, 'N') for a, b in news])
    if not orden or ''.join(x[2] for x in orden) != 'ON' * (len(orden) // 2):
        return None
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
    """
    if TAG_END not in contenido_texto and '&lt;&lt;' in contenido_texto:
        import html
        contenido_texto = html.unescape(contenido_texto)    # copiado del código de la página
    comandos = []
    for orden, crudo, con_cierre, error in _bloques(contenido_texto):
        comando, ruta = orden.nombre, orden.ruta
        if error:
            comandos.append({'comando': comando, 'ruta': ruta, 'error': error})
            continue
        crudo = re.sub(r'\A(?:[ \t]*\r?\n)+', '', crudo) if comando in COMANDOS_CON_CONTENIDO else crudo
        cuerpo = _limpiar_saltos_finales(_sin_sangria(crudo, orden.sangria))

        if comando == 'REPLACE_BLOCK':
            pares = _cambios(cuerpo)
            if not pares:
                comandos.append({'comando': comando, 'ruta': ruta, 'error': 'cli_mal_armado'})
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
                cuerpo = _modificadores_seguidos(cuerpo)
            modificadores, lineas = separar_modificadores(cuerpo)
            comandos.append({
                'comando': comando,
                'ruta': ruta,
                'contenido': None,
                'modificadores': modificadores,
                'lineas': lineas,
            })
    return comandos

