import errno
import math
import os
import re
import subprocess
import shutil
import unicodedata

from chispita_core.parser import sin_cercas
from chispita_core.utils import borrar_carpeta, correr, es_intocable, es_raiz_personal

# Configuración de extensiones válidas para exportar
EXTENSIONES_VALIDAS = [
    '.py', '.js', '.ts', '.gd', '.c', '.cpp', '.h', '.hpp', '.java', '.rs', '.go',
    '.json', '.xml', '.yaml', '.yml', '.toml', '.cfg', '.ini', '.env',
    '.html', '.css', '.md', '.txt', '.rst',
    '.tscn', '.tres', '.godot', '.import',
    '.csv', '.sql', '.graphql', '.shader',
    '.bat', '.sh', '.cmd'
]
ARCHIVOS_ESPECIALES = ['project.godot', 'Makefile', 'Dockerfile', '.gitignore', 'requirements.txt']

def limpiar_ruta(ruta):
    """Normaliza rutas de Godot (res://) a rutas de sistema."""
    if not ruta: return "."
    return ruta.replace("res://", "").replace("\\", "/")

class NoSePuede(Exception):
    """Un cambio que no se puede hacer. El texto es para la persona (y para la IA)."""


class NoEsta(NoSePuede):
    """El archivo que había que cambiar o borrar no existe."""


class SinCambio(NoSePuede):
    """Lo nuevo es igual a lo viejo: no hay nada que hacer, y la IA seguramente se equivocó."""


def _t(clave, **kw):
    from chispita_core.i18n import translator
    texto = translator.get(clave)
    return texto.format(**kw) if kw else texto


def en_palabras(e):
    """Un error del sistema, dicho para alguien que no programa."""
    if isinstance(e, NoSePuede):
        return str(e)
    if isinstance(e, PermissionError):
        return _t('io_en_uso')
    if isinstance(e, OSError) and e.errno == errno.ENOSPC:
        return _t('io_sin_lugar')
    if isinstance(e, (FileExistsError, NotADirectoryError)):
        return _t('io_archivo_en_el_medio')
    if isinstance(e, OSError) and e.errno == errno.ENAMETOOLONG:
        return _t('io_nombre_largo')
    return str(e)


MAX_BYTES_EDITAR = 100 * 1024 * 1024


def leer_crudo(ruta):
    """El texto tal cual está en el disco, con sus saltos de línea."""
    return leer_con_codificacion(ruta)[0]


def texto_pegado(datos):
    """Un supertexto que vino en un archivo o por la entrada. PowerShell los guarda en UTF-16; los saltos quedan en \\n."""
    codificacion = 'utf-16' if datos[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8-sig'
    return datos.decode(codificacion).replace('\r\n', '\n')


def leer_con_codificacion(ruta):
    """(texto, codificación). Los archivos viejos de Windows no están en UTF-8 y hay que devolverlos como estaban."""
    if os.path.getsize(ruta) > MAX_BYTES_EDITAR:
        raise NoSePuede(_t('io_muy_grande', mb=MAX_BYTES_EDITAR // 1024 ** 2))
    with open(ruta, 'rb') as f:
        datos = f.read()
    if datos[:2] in (b'\xff\xfe', b'\xfe\xff'):
        pruebas = ('utf-16-le' if datos[:1] == b'\xff' else 'utf-16-be',)      # la marca del principio queda en el texto
    else:
        pruebas = ('utf-8',) if b'\0' in datos else ('utf-8', 'cp1252')
    for codificacion in pruebas:
        try:
            return datos.decode(codificacion), codificacion
        except UnicodeDecodeError:
            pass
    raise NoSePuede(_t('io_no_es_texto'))


def codificar(texto, codificacion):
    try:
        return texto.encode(codificacion)
    except UnicodeEncodeError as e:
        raise NoSePuede(_t('io_letra_imposible', letra=ascii(e.object[e.start]) if codificacion == 'utf-8'
                           else e.object[e.start]))


# Un comentario que dice "el resto queda igual" en lugar del resto. Con puntos suspensivos alcanza con que nombre al
# resto; sin ellos tiene que decirlo entero ("# el resto de la división" es un comentario común).
_COMENTARIO = re.compile(r"(?:#+|//+|/\*+|<!--|--|;+|\{/\*|\*|')[ \t]*")
_PUNTOS = re.compile(r"[\[(]?[ \t]*(?:\.\.\.|…)|(?:\.\.\.|…)[ \t]*[\])]?[ \t]*(?:\*/\}?|-->)?$")
_CODIGO = r"(?:código|codigo|code|archivo|file|funciones|functions|métodos|metodos|methods|clase|class|imports?|script|html|css|estilos|styles)"
_DICE_RESTO = re.compile(
    r"\b(?:resto|rest of|igual|sin cambios|unchanged|remains?|same as before)\b"
    r"|\b(?:existing|previous|other|remaining|your) " + _CODIGO + r"\b|\b" + _CODIGO + r" (?:existentes?|anterior(?:es)?|original(?:es)?)\b")
_DICE_TODO = re.compile(
    r"\b(?:resto|rest)\b.*\b" + _CODIGO + r"\b.*\b(?:igual(?:es)?|sin cambios|unchanged|same|aqu[ií]|ac[aá]|here)\b"
    r"|\b(?:resto|rest)\b.*\b(?:queda|sigue|es|va|todo) igual\b|\brest (?:is |remains |stays )?(?:unchanged|the same)\b"
    r"|\b" + _CODIGO + r"\b.*\b(?:sin cambios|unchanged|remains? the same|(?:queda|sigue)n? igual)\b"
    r"|\b(?:resto|rest|dem[aá]s|otr[oa]s)\b.*\bno (?:cambian?|se (?:tocan?|cambian?|modifican?)|changes?)\b|\brest\b.*\b(?:doesn't|does not) change\b")


# Estos otros pueden ser un comentario de verdad ("# cargando..."): hay que comparar además con lo que tenía el archivo.
_SOLO_PUNTOS = re.compile(r"[\[({<]*[ \t]*(?:\.{3,}|…)[ \t]*[\])}>]*[ \t]*(?:\*/\}?|-->)?$")
_PUNTOS_ANTES = re.compile(r"[\[({<]*[ \t]*(?:\.{3,}|…)")
_PUNTOS_DESPUES = re.compile(r"(?:\.{3,}|…)[ \t]*[\])}>]*[ \t]*(?:\*/\}?|-->)?$")
_COSAS = (r"(?:código|codigo|code|archivo|file|contenido|content|lógica|logica|logic|imports?|script|html|css"
          r"|(?:funci[oó]n|secci[oó]n|configuraci[oó]n)(?:es)?|functions?|sections?|config|m[eé]todos?|methods?|clases?|class(?:es)?"
          r"|estilos?|styles?|variables?|rutas?|routes?|elementos?|elements?|parte|part|líneas?|lineas?|lines?|cosas|stuff|things)")
_NOMBRA_LO_VIEJO = re.compile(
    r"\b" + _COSAS + r"\b.{0,30}\b(?:existentes?|anterior(?:es)?|original(?:es)?|previos?|previas?|de antes|de siempre|que ya (?:ten[ií]as?|estaba[ns]?|hab[ií]a|existe[n]?)"
    r"|actual(?:es)?|existing|above|before|as is|as before|igual(?:es)?|omitid[oa]s?|omitted|same|unchanged|sin cambios|sin modificar)\b"
    r"|\b(?:otr[oa]s|dem[aá]s|rest(?:o|ante|antes)?|existing|previous|original|other|remaining|mism[oa]s?|same|your|tus?|omitted|omitid[oa]s?|current)\b.{0,20}\b" + _COSAS + r"\b"
    r"|\b(?:aqu[ií]|ac[aá]|here)\b.{0,12}\b(?:va[n]?|goes?|sigue[n]?|contin[uú]a|est[aá]|el|la|los|las|tu|your)\b.{0,20}\b" + _COSAS + r"\b"
    r"|\b(?:se )?(?:omite|mantiene|mantener|conserva|conservar|keep|unchanged|omitted|sin cambios|(?:queda|sigue)n? igual|el resto igual|todo lo dem[aá]s|everything else)\b")
# "Aquí va el código existente": eso no describe nada, está en el lugar de algo
_EN_SU_LUGAR = re.compile(
    r"\b(?:aqu[ií]|ac[aá]|here|va[n]?|goes?|insert\w*|pegar?|pon[eé]r?|mant[eé]n\w*|mantiene|conserv\w+|keep|dej[aá]r?|leave|sigue[n]?)\b.*\b" + _COSAS
    + r"\b.{0,30}\b(?:existentes?|anterior(?:es)?|original(?:es)?|actual(?:es)?|existing|previous|que ya \w+|de antes|igual(?:es)?)\W*$"
    r"|\b(?:existing|previous|original|your|tu|tus|same|mism[oa]s?|resto|rest)\b.{0,20}\b" + _COSAS + r"\b.*\b(?:here|aqu[ií]|ac[aá]|goes?|va[n]?|above|below)\b"
    r"|^\W*(?:(?:el |the |tu |your )?(?:código|codigo|code|contenido|content|funciones|functions|m[eé]todos|methods|clases|classes|imports)"
    r" (?:existentes?|anterior(?:es)?|original(?:es)?|de antes)|(?:existing|previous|original|other) (?:code|content|functions|methods|classes|imports))\W*$"
    r"|^\W*(?:sin cambios|no changes?|unchanged|omitted|omitid[oa]s?|(?:queda |sigue )?igual(?: que (?:antes|arriba))?|(?:the )?same(?: as (?:before|above))?"
    r"|todo lo dem[aá]s(?: \w+)?|everything else(?: \w+)*|(?:el )?resto(?: igual)?|(?:the )?rest|lo mismo(?: de antes| que antes)?)\W*$")
# No nombra nada, pero avisa que falta: vale si además se perdió código
_POR_BREVEDAD = re.compile(
    r"\bpor brevedad\b|\bfor brevity\b|\bomitid[oa]s?\b|\bomitted\b|\btruncad[oa]\b|\btruncated\b|\brecortad[oa]\b|\bsnip(?:ped)?\b"
    r"|\bigual(?:es)? que antes\b|\bsame as before\b|\b(?:el|al|the) rest(?:o)?\b|\blo dem[aá]s\b|\beverything else\b|\bpr[oó]xim[oa] (?:mensaje|parte|respuesta)\b"
    r"|\bnext (?:message|part)\b|\b(?:parte|part) \d|\bsin (?:cambios|tocar|modificar)\b|\bunchanged\b|\bcomo est(?:[aá]|aban?)\b")
_AL_FINAL_DEL_RENGLON = re.compile(r"(?<=[\s;{(])(?:#|//|/\*)[ \t]*(?=\S)")
_CUERPO_VACIO = re.compile(r"[{(\[][ \t]*(?:/\*|//)?[ \t]*(?:\.\.\.|…)[^\w]*[})\]][;,]?$")
_DEFINE = re.compile(r'\b(?:def|class|function|func|fn|sub|interface|struct|enum|signal|const)[ \t]+([A-Za-z_]\w*)')


_CIERRA_ALGO = re.compile(r'(?:#|//|--|/\*|<!--)[ \t!]*(?:end|fin|vim|endregion|sourceMappingURL|eof|/)\b', re.IGNORECASE)
_TEXTO_CON_PUNTOS = re.compile(r'''(?:"""|\'\'\')[ \t]*(?:\.\.\.|…).*(?:"""|\'\'\')$''')


class _Perdida:
    """Qué falta de lo que había. Se calcula una sola vez, y solo si aparece un renglón dudoso."""

    def __init__(self, nuevo, viejo):
        from collections import Counter
        antes, ahora = (Counter(l for l in map(str.strip, t.split('\n')) if l) for t in (viejo, nuevo))
        self.estaban, self.nuevo, self.viejo = antes, nuevo, viejo
        self.tenia, self.tiene, self.falta = sum(antes.values()), sum(ahora.values()), sum((antes - ahora).values())

    def mucho(self):
        return self.falta > self.tenia * 0.4 and self.tiene < self.tenia * 0.6

    def hay_menos(self, cuantos=1):
        """Si quedaron menos renglones de código, sin contar los comentarios."""
        antes, ahora = (sum(1 for l in map(str.strip, t.split('\n')) if l and not _COMENTARIO.match(l)) for t in (self.viejo, self.nuevo))
        return antes - ahora >= cuantos

    def alguna_definicion(self):
        return any(not re.search(r'\b' + n + r'\b', self.nuevo) for n in set(_DEFINE.findall(self.viejo)))


def _que_tan_omision(renglon, antes, ruta):
    """0: no lo parece. 1: comentario común que termina en puntos. 2: nombra "otras funciones". 2.5: dice que ahí va lo de
    antes, sin puntos. 3: está en lugar de algo. 2.4: "por brevedad", "el resto"."""
    comentario = _COMENTARIO.match(renglon)
    de_python = ruta.lower().endswith(('.py', '.pyi'))
    texto_comun = ruta.lower().endswith(('.md', '.txt', '.rst', '.markdown'))
    parte = renglon[comentario.end():] if comentario else None
    if not comentario:                      # un comentario después del código: "pass  # ... igual que antes"
        for m in _AL_FINAL_DEL_RENGLON.finditer(renglon):
            parte = renglon[m.end():]
    if parte is not None:
        bajo, empieza, termina = parte.lower(), _PUNTOS_ANTES.match(parte), _PUNTOS_DESPUES.search(parte)
        nombra = _NOMBRA_LO_VIEJO.search(bajo)
        if _SOLO_PUNTOS.match(parte) or empieza and (termina or nombra):
            return 3
        if termina and nombra or _EN_SU_LUGAR.search(bajo):       # sin puntos puede ser un comentario común: "# Mantener la configuración actual"
            return 2.5
        if not nombra and _POR_BREVEDAD.search(bajo):
            return 2.4
        return 2 if nombra else 1 if empieza or termina else 0
    if _SOLO_PUNTOS.match(renglon):
        # En Python "..." es un cuerpo vacío si está abajo de un "def ...:"
        return 1 if texto_comun else 0 if de_python and antes.endswith(':') else 3
    if _CUERPO_VACIO.search(renglon):
        return 0 if texto_comun or de_python else 3
    return 3 if _PUNTOS_ANTES.match(renglon) and _PUNTOS_DESPUES.search(renglon) and _NOMBRA_LO_VIEJO.search(renglon.lower()) else 0


def _renglon_resumido(nuevo, viejo, ruta='', archivo=None):
    """
    La IA a veces manda '# ... el resto queda igual ...' en vez del código: guardarlo así borraría lo demás. Lo que solo
    puede ser una omisión se frena siempre; lo dudoso ("# cargando..."), si además falta algo de lo que había.
    'archivo' es el texto entero cuando 'viejo' es solo el tramo que se cambia.
    """
    archivo = viejo if archivo is None else archivo
    perdida, anterior = None, ''
    for renglon in nuevo.split('\n'):
        renglon = renglon.strip()
        antes, anterior = anterior, renglon or anterior
        if not 2 < len(renglon) < 200:
            continue
        if _TEXTO_CON_PUNTOS.match(renglon) and (_DICE_RESTO.search(renglon.lower()) or _NOMBRA_LO_VIEJO.search(renglon.lower())) and (
                renglon not in archivo):
            return renglon
        comentario = _COMENTARIO.match(renglon)
        con_puntos = '...' in renglon or '…' in renglon
        if not comentario and not con_puntos and '#' not in renglon and '//' not in renglon and '/*' not in renglon:
            continue
        dicho = renglon[comentario.end():] if comentario else renglon
        puntos = con_puntos and (_PUNTOS.match(dicho) or (comentario and _PUNTOS.search(dicho)))
        if 8 < len(renglon) and (comentario or puntos) and (_DICE_RESTO if puntos else _DICE_TODO).search(dicho.lower()):
            if renglon not in archivo:
                return renglon
            continue
        cuanto = _que_tan_omision(renglon, antes, ruta)
        if not cuanto:
            continue
        perdida = perdida or _Perdida(nuevo, viejo)
        if renglon in perdida.estaban or renglon in archivo or not perdida.falta:
            continue
        if cuanto == 3 or perdida.mucho() or cuanto >= 2 and perdida.alguna_definicion() or cuanto == 2.5 and perdida.hay_menos() or (
                cuanto == 2.4 and perdida.hay_menos(5)):
            return renglon
    # Termina en un comentario que no estaba, y falta código: "# idem original", "# continúa abajo", dicho como sea
    ultimo = next((r.strip() for r in reversed(nuevo.split('\n')) if r.strip()), '')
    if len(ultimo) < 200 and _COMENTARIO.match(ultimo) and ultimo not in archivo and not _CIERRA_ALGO.match(ultimo) and not ruta.lower().endswith(
            ('.md', '.markdown', '.mdx', '.txt', '.rst')) and (perdida or _Perdida(nuevo, viejo)).hay_menos(5):
        return ultimo
    return None


def _omision_en_uno_nuevo(contenido, ruta):
    """En un archivo que no estaba, solo "# ... resto del código igual ...": ahí no hay nada con qué comparar."""
    if ruta.lower().endswith(('.md', '.txt', '.rst', '.markdown')):
        return None
    for renglon in map(str.strip, contenido.split('\n')):
        comentario = 8 < len(renglon) < 200 and ('...' in renglon or '…' in renglon) and _COMENTARIO.match(renglon)
        dicho = comentario and renglon[comentario.end():].lower()
        if dicho and (_DICE_TODO.search(dicho) or _PUNTOS_ANTES.match(dicho) and (_DICE_RESTO.search(dicho) or _NOMBRA_LO_VIEJO.search(dicho))):
            return renglon
    return None


def quedo_mucho_mas_corto(nuevo, viejo):
    """(antes, ahora) si el archivo perdió más de la mitad de sus renglones: puede estar bien, pero conviene decirlo."""
    p = _Perdida(nuevo, viejo)
    return (p.tenia, p.tiene) if p.tenia >= 20 and p.mucho() else None


def calcular_creacion(contenido, ruta, anterior=None):
    """
    El texto que hay que guardar. Si el archivo ya estaba ('anterior') se respetan sus saltos de línea, su marca del
    principio y el renglón vacío del final; se frena si lo que llegó no es el archivo entero.
    """
    if anterior is None:
        resumido = _omision_en_uno_nuevo(contenido, ruta)
        if resumido:
            raise NoSePuede(_t('io_vino_resumido_nuevo', renglon=resumido))
        contenido = contenido.replace('\r\n', '\n')
        if ruta.lower().endswith(('.bat', '.cmd')):         # con saltos de Linux, Windows los ejecuta mal
            contenido = contenido.replace('\n', '\r\n')
        return contenido
    if anterior.strip('\ufeff\r\n\t ') and not contenido.strip():
        raise NoSePuede(_t('io_vino_vacio'))
    resumido = _renglon_resumido(contenido, anterior, ruta)
    if resumido:
        raise NoSePuede(_t('io_vino_resumido', renglon=resumido))
    nuevo = contenido.replace('\r\n', '\n')
    if nuevo and anterior.endswith('\n') and not nuevo.endswith('\n'):
        nuevo += '\n'
    if anterior.count('\r\n') * 2 > anterior.count('\n'):
        nuevo = nuevo.replace('\n', '\r\n')
    if anterior.startswith('\ufeff') and not nuevo.startswith('\ufeff'):
        nuevo = '\ufeff' + nuevo
    return nuevo


def revisar_que_se_pueda_escribir(ruta):
    if os.path.isdir(ruta):
        raise NoSePuede(_t('io_es_carpeta'))
    if os.path.exists(ruta):
        with open(ruta, 'r+b'):         # si está en uso o es de solo lectura, mejor saberlo antes de tocar nada
            pass


def _escribir(ruta, datos):
    with open(ruta, 'wb') as f:
        f.write(datos)


def datos_de_creacion(ruta, contenido, anterior=None):
    """Los bytes para CREAR. 'anterior' es (texto, codificación) de lo que había, si había y era texto."""
    texto, codificacion = anterior or (None, 'utf-8')
    nuevo = calcular_creacion(contenido, ruta, texto)
    try:
        return nuevo.encode(codificacion)
    except UnicodeEncodeError:          # se reescribe entero: si no entra en la codificación vieja, pasa a la de hoy
        return codificar(nuevo, 'utf-8')


# Las tres frenan con una excepción si no se puede, y ahí el archivo queda como estaba. 'respaldo' guarda lo anterior.

def crear_archivo(ruta, contenido, respaldo=None):
    ruta = limpiar_ruta(ruta)
    revisar_que_se_pueda_escribir(ruta)
    anterior = None
    if os.path.exists(ruta):
        try:
            anterior = leer_con_codificacion(ruta)
        except NoSePuede:               # no era texto: se reemplaza entero
            pass
    # Se convierte antes de abrir: si el texto no se puede guardar, lo que había sigue ahí.
    datos = datos_de_creacion(ruta, contenido, anterior)
    if respaldo is not None:
        respaldo.antes_de_escribir(ruta, datos)
    if os.path.dirname(ruta):
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
    _escribir(ruta, datos)


def eliminar_archivo(ruta, respaldo=None):
    ruta = limpiar_ruta(ruta)
    if not os.path.lexists(ruta):
        raise NoEsta(_t('io_no_existe'))
    if es_intocable(ruta):
        raise NoSePuede(_t('ops_d_intocable'))
    if respaldo is not None:
        respaldo.borrar(ruta)
    elif os.path.isfile(ruta) or os.path.islink(ruta):
        os.remove(ruta)
    else:
        borrar_carpeta(ruta)


def replace_block(ruta, contenido_old, contenido_new, respaldo=None):
    ruta = limpiar_ruta(ruta)
    if not os.path.exists(ruta):
        raise NoEsta(_t('io_no_existe'))
    revisar_que_se_pueda_escribir(ruta)
    original, codificacion = leer_con_codificacion(ruta)
    datos = codificar(calcular_reemplazo(original, contenido_old, contenido_new, ruta), codificacion)
    if respaldo is not None:
        respaldo.antes_de_escribir(ruta, datos)
    _escribir(ruta, datos)


# --- REPLACE_BLOCK ---

_COMILLAS = str.maketrans({'“': '"', '”': '"', '„': '"', '‘': "'", '’': "'", '\xa0': ' '})


def _sangria(linea):
    return linea[:len(linea) - len(linea.lstrip(' \t\xa0'))].replace('\xa0', ' ')


def _pasar_sangria(pares, nuevas):
    """
    'pares' son (sangría que mandó la IA, sangría de verdad) de cada renglón que coincide. Devuelve la función que pasa
    la de los renglones nuevos, o None si no hay una sola forma de hacerlo: con la sangría no se adivina.
    """
    pares = set(pares)
    if all(a == b for a, b in pares):
        return lambda s: s
    # Todo el bloque corrido por igual
    for corrida in (lambda a, b: b.endswith(a) and b[:len(b) - len(a)], lambda a, b: a.endswith(b) and a[:len(a) - len(b)]):
        margenes = {corrida(a, b) for a, b in pares}
        if len(margenes) == 1 and False not in margenes:
            margen = margenes.pop()
            a, b = next(iter(pares))
            if len(b) > len(a):
                return lambda s: margen + s
            if all(s.startswith(margen) for s in nuevas):
                return lambda s: s[len(margen):]
    # Espacios por tabulaciones, o de a 2 en lugar de a 4
    con_algo = [(a, b) for a, b in pares if a or b]
    if any(not a or not b or len(set(a)) > 1 or len(set(b)) > 1 for a, b in con_algo):
        return None
    if len({(a[0], b[0]) for a, b in con_algo}) > 1:
        return None
    de, por = min(con_algo, key=lambda p: len(p[0]))
    if any(len(a) * len(por) != len(b) * len(de) for a, b in con_algo):
        return None
    paso = math.gcd(len(de), len(por))
    paso_de, paso_por = len(de) // paso, len(por) // paso
    if any(set(s) - {de[0]} or len(s) % paso_de for s in nuevas):
        return None
    return lambda s: por[0] * (len(s) // paso_de * paso_por)


def _de_un_renglon_a_varios(par, nuevas):
    """
    Un solo renglón sin su sangría no alcanza para saber si la de los demás está bien o le falta lo mismo. Si todos los
    nuevos vienen a la par del viejo, van a la par en el archivo; si no, None.
    """
    mandada, real = par
    return (lambda s: real) if {_sangria(l) for l in nuevas} == {mandada} else None


def _corta(crudo, m):
    """Si lo hallado empieza o termina en el medio de un número o una palabra: "port = 80" adentro de "port = 8080"."""
    a, b, hallado = crudo[max(0, m.start() - 2):m.start()], crudo[m.end():m.end() + 2], m.group()
    letra = lambda c: c.isalnum() or c == '_'
    return bool(
        a and (letra(a[-1]) and letra(hallado[0]) or len(a) == 2 and a[-1] in '.-' and letra(a[0]) and letra(hallado[0])
               and (a[-1] == '-' or a[0].isdigit() and hallado[0].isdigit()))
        or b and (letra(b[0]) and letra(hallado[-1]) or len(b) == 2 and b[0] in '.-' and letra(b[1]) and letra(hallado[-1])
                  and (b[0] == '-' or b[1].isdigit() and hallado[-1].isdigit())))


def _es_comentario(antes, ruta):
    """Si lo que hay antes en el renglón lo hace un comentario. "## Título", "#menu" y "#define" no lo son."""
    ruta, antes = ruta.lower(), antes.strip(' \t\ufeff')
    if ruta.endswith(('.md', '.markdown', '.mdx', '.txt', '.rst')) or antes.startswith('#') and ruta.endswith(
            ('.css', '.scss', '.less', '.c', '.h', '.cpp', '.hpp', '.cc', '.cs', '.html')):
        return False
    return bool(re.fullmatch(r'#+|//+|--|;+|<!--|/\*+', antes))


def _casi_igual(crudo, viejo, nuevo):
    """
    El reemplazo cuando lo único distinto es cómo quedó el texto al pasar por un chat: comillas tipográficas, espacios
    raros o al final, o todo el bloque corrido. Devuelve el texto final, None si no está, o frena si hay dudas.
    """
    lineas = crudo.split('\n')
    limpias = [l.translate(_COMILLAS).strip() for l in lineas]
    de = viejo.split('\n')
    while de and not de[0].strip():
        de.pop(0)
    while de and not de[-1].strip():
        de.pop()
    if not de:
        return None
    buscadas = [l.translate(_COMILLAS).strip() for l in de]
    donde = [i for i, l in enumerate(limpias) if l == buscadas[0] and limpias[i:i + len(de)] == buscadas]
    if not donde:
        return None
    if len(donde) > 1:
        raise NoSePuede(_t('io_varias_veces', n=len(donde), lineas=', '.join(str(i + 1) for i in donde[:6])))
    i = donde[0]
    reales = lineas[i:i + len(de)]
    if not nuevo:                   # se borran renglones enteros
        return '\n'.join(lineas[:i] + lineas[i + len(de):])
    a = nuevo.split('\n')
    if not viejo.split('\n')[0].strip() and not a[0].strip():
        a.pop(0)
    if len(a) > 1 and not a[-1].strip() and not viejo.split('\n')[-1].strip():
        a.pop()
    pares = [(_sangria(d), _sangria(r)) for d, r in zip(de, reales) if d.strip()]
    con_algo = [l for l in a if l.strip()]
    pasar = _pasar_sangria(pares, [_sangria(l) for l in con_algo])
    if len(pares) == 1 and pares[0][0] != pares[0][1] and len(con_algo) > 1:
        pasar = _de_un_renglon_a_varios(pares[0], con_algo)
    if pasar is None:
        raise NoSePuede(_t('io_sangria_distinta', desde=i + 1, hasta=i + len(de), real='\n'.join(reales).replace('\r', '')))
    if not any(c in '“”„‘’' for c in '\n'.join(reales)):       # el archivo usa comillas comunes: lo nuevo también
        if any(c in '“”„‘’' for c in viejo):
            a = [l.translate(_COMILLAS) for l in a]
    a = [pasar(_sangria(l)) + l.lstrip(' \t\xa0') if l.strip() else l for l in a]
    salto = '\r\n' if reales[0].endswith('\r') else '\n'
    cola = '\r' if reales[-1].endswith('\r') else ''
    return '\n'.join(lineas[:i] + [salto.join(a) + cola] + lineas[i + len(de):])


def reemplazar_texto(crudo, viejo, nuevo, ruta=''):
    """
    Cambia 'viejo' por 'nuevo' y nada más: el resto del archivo queda igual byte por
    byte. '\\n' y '\\r\\n' valen lo mismo al buscar, y lo nuevo se escribe con el salto
    que usa el archivo. Devuelve None si no está; si está en varios lugares, frena.
    """
    viejo, nuevo = viejo.replace('\r\n', '\n'), nuevo.replace('\r\n', '\n')
    if not viejo.strip():
        if crudo.strip('\ufeff\r\n\t '):
            raise NoSePuede(_t('io_viejo_vacio'))
        return crudo + nuevo
    if '```' not in viejo:
        nuevo = sin_cercas(nuevo, ruta)
    halladas = list(re.finditer(re.escape(viejo).replace('\\\n', '\r?\n'), crudo))
    if len(halladas) > 1:
        # "x = 1" también está adentro de "max = 10": si uno solo ocupa renglones enteros, es ese
        enteras = [m for m in halladas if not crudo[crudo.rfind('\n', 0, m.start()) + 1:m.start()].strip()
                   and (m.end() == len(crudo) or crudo[m.end()] in '\r\n' or crudo[m.end() - 1] == '\n')]
        if len(enteras) != 1:
            raise NoSePuede(_t('io_varias_veces', n=len(halladas), lineas=', '.join(
                str(crudo.count('\n', 0, m.start()) + 1) for m in halladas[:6])))
        halladas = enteras
    if halladas:
        m = halladas[0]
        renglon = crudo.rfind('\n', 0, m.start()) + 1
        if _corta(crudo, m):
            fin = crudo.find('\n', m.end())
            raise NoSePuede(_t('io_corta_palabra', n=crudo.count('\n', 0, m.start()) + 1,
                               real=crudo[renglon:fin if fin >= 0 else len(crudo)].strip()[:200]))
        if _es_comentario(crudo[renglon:m.start()], ruta) and re.search(r'[=({]', viejo) and not _COMENTARIO.match(viejo.strip()):
            # "puerto = 80" está solo adentro de "# puerto = 80": cambiar un comentario no hace lo que se pidió
            fin = crudo.find('\n', m.end())
            raise NoSePuede(_t('io_en_comentario', n=crudo.count('\n', 0, m.start()) + 1,
                               real=crudo[renglon:fin if fin >= 0 else len(crudo)].strip()[:200]))
        margen, nuevas = crudo[renglon:m.start()].lstrip('\ufeff'), [l for l in nuevo.split('\n') if l.strip()]
        if margen and not margen.strip() and '\n' not in viejo.strip('\n') and len(nuevas) > 1:
            # El renglón viejo vino sin toda su sangría: los nuevos, a partir del segundo, quedarían corridos
            pasar = _de_un_renglon_a_varios((_sangria(viejo), margen + _sangria(viejo)), nuevas)
            if pasar is None:
                n = crudo.count('\n', 0, m.start()) + 1
                raise NoSePuede(_t('io_sangria_distinta', desde=n, hasta=n, real=margen + m.group().strip('\r\n')))
            primero, *resto = nuevo.split('\n')
            nuevo = '\n'.join([primero] + [margen + l if l.strip() else l for l in resto])
        if not nuevo and not crudo[renglon:m.start()].strip(' \t\ufeff') and crudo[m.end() - 1] != '\n':
            # Se borran renglones enteros: si no, quedaría uno vacío en su lugar
            salto = re.compile(r'[ \t]*\r?\n').match(crudo, m.end())
            if salto:
                return crudo[:renglon] + ('\ufeff' if crudo[renglon:m.start()].startswith('\ufeff') else '') + crudo[salto.end():]
        if '\r\n' in m.group() or ('\n' not in m.group() and '\r\n' in crudo):
            nuevo = nuevo.replace('\n', '\r\n')
        return crudo[:m.start()] + nuevo + crudo[m.end():]
    sin_marcas = sin_cercas(viejo, ruta)
    if sin_marcas != viejo:
        return reemplazar_texto(crudo, sin_marcas, sin_cercas(nuevo, ruta), ruta)
    return _casi_igual(crudo, viejo, nuevo)


def calcular_reemplazo(crudo, viejo, nuevo, ruta='', antes=None):
    """
    Lo mismo que reemplazar_texto, pero cuando no se puede explica por qué. 'antes' es el
    archivo sin los cambios anteriores de esta misma respuesta.
    """
    resumido = _renglon_resumido(nuevo, viejo, ruta, archivo=crudo)
    if resumido:
        raise NoSePuede(_t('io_vino_resumido', renglon=resumido))
    if nuevo.replace('\r\n', '\n') == viejo.replace('\r\n', '\n') and viejo.strip():
        raise SinCambio(_t('io_igual'))
    final = reemplazar_texto(crudo, viejo, nuevo, ruta)
    if final is not None:
        return final
    if antes is not None and antes != crudo:
        try:
            estaba = reemplazar_texto(antes, viejo, nuevo, ruta) is not None
        except NoSePuede:
            estaba = False
        if estaba:
            raise NoSePuede(_t('io_se_pisan'))
    texto = _t('io_no_coincide')
    if len(nuevo.strip()) > 10 and nuevo.replace('\r\n', '\n') in crudo.replace('\r\n', '\n'):
        texto += ' ' + _t('io_ya_estaba')
    parecido = fragmento_parecido(crudo, viejo.replace('\r\n', '\n'))
    raise NoSePuede(texto + '\n' + (f"{_t('io_diag_similar')} {parecido}" if parecido else _t('io_diag_nada')))


def _mas_parecida(buscada, lineas, minimo=0.75):
    """Lo mismo que difflib.get_close_matches(buscada, lineas, n=1), pero cada parecida que encuentra sube la vara de
    las que siguen: en un archivo largo se comparan a fondo muchas menos."""
    from difflib import SequenceMatcher
    s, mejor = SequenceMatcher(), None
    s.set_seq2(buscada)
    for linea in lineas:
        s.set_seq1(linea)
        if s.real_quick_ratio() >= minimo and s.quick_ratio() >= minimo:
            parecido = s.ratio()
            if parecido >= minimo and (mejor is None or (parecido, linea) > mejor):
                mejor, minimo = (parecido, linea), parecido
    return mejor and mejor[1]


def fragmento_parecido(contenido, buscado, max_lineas=20):
    """
    Cuando el bloque OLD no coincide, muestra lo que el archivo tiene DE VERDAD
    en ese lugar. Así la IA corrige el bloque sin volver a pedir todo el archivo.
    """
    reales = contenido.replace('\r\n', '\n').rstrip('\n').split('\n')
    limpias = [l.strip() for l in reales]
    pedidas = [l.strip() for l in buscado.split('\n') if l.strip()]
    if not pedidas:
        return ''
    puntaje, distintas = {}, set(limpias)
    for i, p in enumerate(pedidas[:40]):
        exactas = [j for j, l in enumerate(limpias) if l == p] if len(p) > 3 else []
        if not exactas and i < 5 and len(limpias) < 20000:
            cerca = _mas_parecida(p, distintas)
            exactas = [limpias.index(cerca)] if cerca is not None else []
        for j in exactas:
            puntaje[max(0, j - i)] = puntaje.get(max(0, j - i), 0) + 1
    if not puntaje:
        return ''
    inicio = max(puntaje, key=lambda k: (puntaje[k], -k))
    largo = min(buscado.count('\n') + 1 + 2, max_lineas)
    fin = min(len(reales), inicio + largo)
    return (f"{inicio + 1}-{fin}" if fin > inicio + 1 else str(fin)) + ":\n" + '\n'.join(reales[inicio:fin])


def leer_archivo_seguro(ruta):
    """El texto del archivo, o entre corchetes por qué no se pudo leer."""
    try:
        return leer_con_codificacion(ruta)[0].lstrip('\ufeff').replace('\r\n', '\n')
    except NoSePuede:
        return _t('io_export_binario')
    except Exception as e:
        return _t('io_export_ilegible', e=en_palabras(e))


def export_file(ruta_archivo):
    """El contenido de un archivo, o de unos renglones. Frena si no está o no es de texto: no es un resultado."""
    from chispita_core.herramientas import leer, separar_rango
    ruta_limpia = limpiar_ruta(ruta_archivo)
    if not os.path.exists(ruta_limpia):
        # "ops.py:10-40" pide solo esas líneas (los números salen de EXPORT_MAP/SEARCH)
        archivo, desde, _ = separar_rango(ruta_limpia)
        if desde is not None and os.path.isfile(archivo):
            fallas = []
            texto = leer([ruta_limpia], fallas=fallas)
            if fallas:
                raise NoSePuede(fallas[0])
            return texto
        raise NoEsta(_t('io_no_existe'))
    if os.path.isdir(ruta_limpia):
        raise NoSePuede(_t('io_es_carpeta'))
    return f"--- FILE: {ruta_limpia} ---\n" + leer_con_codificacion(ruta_limpia)[0].lstrip('\ufeff').replace('\r\n', '\n')


def generar_arbol(ruta_base, solo_carpetas=False):
    """Genera una representación en texto del árbol de directorios estilo 'tree'."""
    ruta_limpia = limpiar_ruta(ruta_base)
    if not os.path.exists(ruta_limpia):
        raise NoEsta(_t('io_no_existe'))
        
    IGNORAR_CARPETAS = {'.git', '.godot', '__pycache__', 'venv', 'node_modules', 'exports'}
    
    lineas = [f"{_t('io_directorio')} {os.path.abspath(ruta_limpia)}"]
    
    def construir_rama(ruta_actual, prefijo=""):
        try:
            entradas = os.listdir(ruta_actual)
        except PermissionError:
            return
            
        directorios = []
        archivos = []
        
        for e in entradas:
            ruta_e = os.path.join(ruta_actual, e)
            if os.path.isdir(ruta_e):
                if e not in IGNORAR_CARPETAS:
                    directorios.append(e)
            else:
                if not solo_carpetas:
                    archivos.append(e)
                    
        directorios.sort()
        archivos.sort()
        elementos = directorios + archivos
        total_elementos = len(elementos)
        
        for i, nombre in enumerate(elementos):
            es_ultimo = (i == total_elementos - 1)
            conector = "└── " if es_ultimo else "├── "
            nuevo_prefijo = prefijo + ("    " if es_ultimo else "│   ")
            
            es_directorio = nombre in directorios
            if es_directorio:
                lineas.append(f"{prefijo}{conector}[DIR] {nombre}")
                construir_rama(os.path.join(ruta_actual, nombre), nuevo_prefijo)
            else:
                lineas.append(f"{prefijo}{conector}{nombre}")
                
    construir_rama(ruta_limpia)
    return "\n".join(lineas)

IGNORAR_AL_EXPORTAR = {'.godot', '.git', '__pycache__', 'venv', '.venv', 'node_modules'}
MAX_BYTES_EXPORTAR = 2 * 1024 * 1024        # más que eso no entra en ningún chat


def _contenidos(ruta, ignorar):
    resultado, afuera = [], []
    for root, dirs, files in os.walk(ruta):
        dirs[:] = [d for d in dirs if d not in ignorar]
        for archivo in files:
            if archivo in ARCHIVOS_ESPECIALES or any(archivo.endswith(ext) for ext in EXTENSIONES_VALIDAS):
                ruta_completa = os.path.join(root, archivo)
                ruta_norm = ruta_completa.replace('\\', '/')
                try:
                    peso = os.path.getsize(ruta_completa)
                except OSError:
                    peso = 0
                if peso > MAX_BYTES_EXPORTAR:
                    contenido = _t('io_export_grande', mb=f'{peso / 1024 ** 2:.0f}')
                else:
                    contenido = leer_archivo_seguro(ruta_completa)
                resultado.append(f"--- FILE: {ruta_norm} ---\n{contenido}")
                if archivo.endswith('.env'):
                    print(f"{_t('io_ojo_env')} {ruta_norm}")
            else:
                afuera.append(os.path.relpath(os.path.join(root, archivo), ruta).replace('\\', '/'))
    if afuera and resultado:
        resultado.append(_t('io_export_afuera', n=len(afuera), l=', '.join(afuera[:12]) + (' …' if len(afuera) > 12 else '')))
    return "\n\n".join(resultado)


def export_folder(ruta_carpeta):
    return _carpeta_entera(ruta_carpeta, IGNORAR_AL_EXPORTAR)


def export_all(ruta_base="."):
    return _carpeta_entera(ruta_base, IGNORAR_AL_EXPORTAR | {'exports'})


def _carpeta_entera(ruta, ignorar):
    ruta = limpiar_ruta(ruta)
    if not os.path.exists(ruta):
        raise NoEsta(_t('io_no_existe'))
    if not os.path.isdir(ruta):
        raise NoSePuede(_t('io_no_es_carpeta'))
    contenido = _contenidos(ruta, ignorar)
    if not contenido:
        raise NoSePuede(_t('io_carpeta_vacia'))
    return contenido


def _repo_de(cwd):
    """La carpeta del repositorio en el que está 'cwd', o None. Una subcarpeta de un repo no necesita otro adentro."""
    cwd = os.path.abspath(cwd or '.')
    if os.path.exists(os.path.join(cwd, '.git')):
        return cwd
    res = correr(['git', 'rev-parse', '--show-toplevel'], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    raiz = res.stdout.decode('utf-8', errors='replace').strip()
    if res.returncode or not raiz or es_raiz_personal(raiz):
        return None
    ignorada = correr(['git', 'check-ignore', '-q', '.'], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return None if ignorada.returncode == 0 else raiz


def _git(cwd, *args, **kw):
    return correr(['git', *args], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)


# Lo que no se guarda solo en una versión: una vez adentro de git, borrarlo no lo saca, y si el proyecto se publica se ve
_SECRETO = re.compile(
    r'^(?:\.env(?!\.(?:example|sample|template|dist|ejemplo)$)(?:[. _-].*)?|\.envrc|.+\.(?:env~?|pem|key|p8|p12|pfx|jks|keystore|kdbx|ppk)|id_(?:rsa|dsa|ecdsa|ed25519)'
    r'|(?:credentials?|credencial(?:es)?|claves?|contrase[nñ]as?|passwords?|tokens?|creds|auth|secretos?|api[-_]?keys?|cookies)(?:\.(?:json|txt|csv|ya?ml|ini|toml|xlsx?|docx?))?|.*firebase-adminsdk.*\.json|client_secret.*\.json|service[-_]?account.*\.json|secrets?\.(?:json|ya?ml|toml|ini|txt)'
    r'|\.netrc|\.pypirc|\.git-credentials|\.htpasswd)$', re.IGNORECASE)
MAX_BYTES_GIT = 50 * 1024 * 1024
_NO_EN_UN_REPO_NUEVO = ('node_modules/', 'venv/', '.venv/', '__pycache__/', '.godot/')


def _a_medias(cwd):
    """Si hay una unión de ramas (o algo parecido) sin terminar. Guardar ahí la daría por resuelta, con las marcas adentro."""
    if _git(cwd, 'ls-files', '-u').stdout.strip():
        return True
    carpeta = _git(cwd, 'rev-parse', '--git-dir').stdout.decode('utf-8', 'replace').strip()
    return any(os.path.exists(os.path.join(cwd or '.', carpeta, n))
               for n in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply'))


def _con_clave(ruta):
    with open(ruta, 'rb') as f:
        return re.search(rb'_(?:authToken|auth|password)\s*=\s*[^\s$]', f.read(100000)) is not None


def _sin_entrar(cwd, tocados, dichos):
    """De lo que se acaba de cambiar, lo que no quedó en ninguna versión: git lo ignora, o es de otro repositorio de adentro."""
    en_git = {os.path.normcase(r) for r in _git(cwd, 'ls-files', '-z').stdout.decode('utf-8', 'surrogateescape').split('\0') if r}
    raiz, afuera = os.path.realpath(cwd or '.'), []
    for ruta in dict.fromkeys(tocados):
        completa = os.path.join(os.path.realpath(os.path.dirname(os.path.abspath(ruta))), os.path.basename(os.path.abspath(ruta)))
        try:
            rel = os.path.relpath(completa, raiz).replace('\\', '/')
        except ValueError:              # otro disco
            rel = '..'
        if rel in dichos or not os.path.lexists(completa):
            continue
        clave = os.path.normcase(rel)
        if rel.startswith('..') or clave not in en_git and not (
                os.path.isdir(completa) and any(r.startswith(clave + os.path.normcase('/')) for r in en_git)):
            afuera.append(ruta if rel.startswith('..') else rel)
    return afuera


def _no_guardar(cwd):
    """Los archivos nuevos que no van a la versión: con claves, o enormes. Los que ya estaban en git siguen como estaban."""
    res = _git(cwd, 'ls-files', '-o', '--exclude-standard', '-z')
    afuera = []
    for ruta in filter(None, res.stdout.decode('utf-8', 'surrogateescape').split('\0')):
        try:
            nombre = unicodedata.normalize('NFC', os.path.basename(ruta))       # en Mac la ñ viene partida en dos
            if _SECRETO.match(nombre) or '.ssh' in ruta.split('/')[:-1] or nombre == '.npmrc' and _con_clave(os.path.join(cwd or '.', ruta)) or os.path.getsize(os.path.join(cwd or '.', ruta)) > MAX_BYTES_GIT:
                afuera.append(ruta)
        except OSError:
            pass
    return afuera


def run_git_commit(mensaje, silencioso=False, cwd=None, tocados=()):
    """
    Guarda una versión de 'cwd' (si no, de la carpeta actual). Devuelve {'estado', 'detalle', 'dicho'}: 'ok' (y en
    'version', cuál), 'nada' (ya estaba guardado) o 'error'. Lo que hizo y lo que dejó afuera se cuenta siempre; 'silencioso' es para el guardado
    automático, donde un problema con git no es un error de lo que se pidió. 'tocados' es lo que se acaba de cambiar: si
    algo de eso no entró en la versión, se dice.
    """
    if not mensaje:
        mensaje = _t('cli_commit_default')
    dicho = []

    def decir(texto):
        print(texto)
        dicho.append(texto)

    def mal(detalle, clave='io_git_fail_commit'):
        decir(f"{_t('io_git_auto_fallo' if silencioso else clave)} {detalle}")
        return {'estado': 'error', 'detalle': detalle, 'dicho': dicho}

    if not shutil.which("git"):
        if not silencioso:
            decir(_t('io_git_no_git'))
        return {'estado': 'error', 'detalle': re.sub(r'^\[\w+\] ', '', _t('io_git_no_git')), 'dicho': dicho}

    try:
        nuevo = not _repo_de(cwd)
        if nuevo:
            if es_raiz_personal(cwd or '.'):        # un "git add" de toda la carpeta personal o de un disco no termina más
                decir(_t('io_git_carpeta_grande'))
                return {'estado': 'error', 'detalle': re.sub(r'^\[\w+\] ', '', _t('io_git_carpeta_grande')), 'dicho': dicho}
            decir(_t('io_git_init'))
            _git(cwd, 'init', check=True)
            excluir = os.path.join(cwd or '.', '.git', 'info', 'exclude')
            os.makedirs(os.path.dirname(excluir), exist_ok=True)
            with open(excluir, 'a', encoding='utf-8') as f:
                f.write('\n' + '\n'.join(_NO_EN_UN_REPO_NUEVO) + '\n')
        elif _a_medias(cwd):
            return mal(_t('io_git_a_medias'))

        afuera = _no_guardar(cwd)
        if afuera:
            decir(_t('io_git_afuera', l=', '.join(r.encode('utf-8', 'surrogateescape').decode('utf-8', 'replace') for r in afuera[:8])
                     + (' …' if len(afuera) > 8 else '')))
        excluidos = [':(exclude,literal)' + r for r in afuera] + [':(exclude,glob)**/.chispita_*/**']    # un repo a medio bajar
        if sum(map(len, excluidos)) > 20000:        # no entran en un renglón de comandos de Windows
            return mal(_t('io_git_afuera', l=f'{len(afuera)}').strip())
        _git(cwd, 'add', '--', '.', *excluidos, check=True)
    except Exception as e:
        return mal(_error_de_git(e), 'io_git_fail_init')

    def faltan():
        sueltos = _sin_entrar(cwd, tocados, set(afuera)) if tocados else []
        if sueltos:
            decir(_t('io_git_sin_entrar', l=', '.join(sueltos[:8]) + (' …' if len(sueltos) > 8 else '')))

    try:
        env = dict(os.environ, PYTHONIOENCODING='utf-8')
        # Con git recién instalado falta decirle quién sos, y no guardaba nada
        quien = []
        for dato, valor in (('name', 'Chispita'), ('email', 'chispita@localhost')):
            puesto = _git(cwd, 'config', f'user.{dato}')
            if puesto.returncode or not puesto.stdout.strip():
                quien += ['-c', f'user.{dato}={valor}']
        # Sin cambios: el guardado automático se adelantó. Si la persona le puso un nombre, no se pierde.
        mas = []
        if _git(cwd, 'diff', '--cached', '--quiet').returncode == 0:
            ultimo = _git(cwd, 'log', '-1', '--format=%B')
            if silencioso or mensaje == _t('cli_commit_default') and ultimo.returncode == 0 or (
                    ultimo.stdout.decode('utf-8', 'replace').strip() == mensaje.strip()):
                if not silencioso:
                    decir(_t('io_git_nothing'))
                faltan()
                return {'estado': 'nada', 'detalle': '', 'dicho': dicho}
            mas = ['--allow-empty']
        hecho = _git(cwd, *quien, 'commit', *mas, '-m', mensaje, check=True, env=env).stdout.decode('utf-8', 'replace')
        version = re.search(r'^\[.* ([0-9a-f]{7,64})\] ', hecho, re.M)
        decir(f"{_t('io_git_commit_ok')} {mensaje.splitlines()[0]}")
        faltan()
        return {'estado': 'ok', 'detalle': mensaje, 'dicho': dicho, 'version': version and version.group(1)}
    except Exception as e:
        return mal(_error_de_git(e))


def _error_de_git(e):
    """git dice algunas cosas por la salida de errores y otras ("no hay nada para guardar") por la común."""
    if isinstance(e, subprocess.CalledProcessError):
        return ((e.stderr or b'') + (e.stdout or b'')).decode('utf-8', errors='replace').strip() or _t('io_git_sin_motivo')
    return str(e)


def get_git_history(cwd):
    """Devuelve una lista de diccionarios con el historial de git."""
    if not shutil.which("git") or not _repo_de(cwd):
        return []
    try:
        # %h: hash corto, %D: referencias (ramas/tags), %s: mensaje, %ad: fecha
        res = correr(
            ["git", "log", "--all", "--date=short", "--format=%h|%D|%s|%ad"],
            cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8'
        )
        history = []
        for line in res.stdout.strip().split('\n'):
            if not line: continue
            parts = line.split('|', 3)
            if len(parts) == 4:
                history.append({
                    "hash": parts[0].strip(),
                    "refs": parts[1].strip(),
                    "msg": parts[2].strip(),
                    "date": parts[3].strip()
                })
        return history
    except Exception:
        return []

def is_git_clean(cwd):
    """Si no hay nada sin guardar. Si git no puede contestar, no se puede asegurar que esté limpio."""
    res = _git(cwd, 'status', '--porcelain')
    return res.returncode == 0 and not res.stdout.strip()


def get_current_branch(cwd):
    return _git(cwd, 'branch', '--show-current').stdout.decode('utf-8', 'replace').strip()


def existe_rama(cwd, rama):
    return _git(cwd, 'show-ref', '--verify', '--quiet', f'refs/heads/{rama}').returncode == 0


def version_que_lo_tiene(cwd, version, rutas):
    """La rama que tiene ese guardado, si la actual no lo tiene y alguna de 'rutas' cambió en él; o None."""
    if not shutil.which('git') or _git(cwd, 'merge-base', '--is-ancestor', version, 'HEAD').returncode != 1:
        return None
    ramas = _git(cwd, 'for-each-ref', '--format=%(refname:short)', '--contains', version, 'refs/heads').stdout.decode('utf-8', 'replace').split()
    raiz = _git(cwd, 'rev-parse', '--show-toplevel').stdout.decode('utf-8', 'surrogateescape').strip()
    cambios = _git(cwd, 'diff-tree', '--root', '--no-commit-id', '--name-only', '-r', '-m', '-z', version).stdout

    def igual(ruta):
        return os.path.normcase(os.path.join(os.path.realpath(os.path.dirname(ruta)), os.path.basename(ruta)))
    suyas = {igual(r) for r in rutas}
    for nombre in cambios.decode('utf-8', 'surrogateescape').split('\0') if ramas and raiz else ():
        ruta = igual(os.path.join(raiz, nombre)) if nombre else ''
        while len(ruta) > len(raiz):
            if ruta in suyas:           # él, o la carpeta donde estaba
                return next((r for r in ('main', 'master') if r in ramas), ramas[0])
            ruta = os.path.dirname(ruta)
    return None


def checkout_commit_as_branch(cwd, commit_hash, branch_name):
    """Crea una nueva rama desde un commit y cambia a ella."""
    res = _git(cwd, 'checkout', '-b', branch_name, commit_hash)
    return res.returncode == 0, res.stderr.decode('utf-8', errors='replace').strip()


def checkout_main_branch(cwd):
    """Vuelve a la rama main o master."""
    for branch in ("main", "master"):
        if existe_rama(cwd, branch):
            res = _git(cwd, 'checkout', branch, '--')
            return res.returncode == 0, res.stderr.decode('utf-8', errors='replace').strip()
    return False, _t('git_sin_principal')


def volver_a_la_principal(cwd):
    """
    Guarda lo que haya y vuelve a main o master. Devuelve {'estado', 'detalle', 'rama', 'guardado'}: 'ya' (ya se estaba ahí),
    'ok' ('rama' es dónde quedó lo que se venía haciendo) o 'error', y ahí no se movió.
    """
    guardado = False
    if not shutil.which('git'):
        return {'estado': 'error', 'detalle': re.sub(r'^\[\w+\] ', '', _t('io_git_no_git')), 'rama': '', 'guardado': guardado}
    if not _repo_de(cwd):
        return {'estado': 'error', 'detalle': _t('git_history_empty'), 'rama': '', 'guardado': guardado}
    rama = get_current_branch(cwd)
    if rama in ('main', 'master'):
        return {'estado': 'ya', 'detalle': '', 'rama': rama, 'guardado': guardado}
    if not any(existe_rama(cwd, r) for r in ('main', 'master')):
        return {'estado': 'error', 'detalle': _t('git_sin_principal'), 'rama': rama, 'guardado': guardado}
    if not is_git_clean(cwd):
        res = run_git_commit(_t('git_antes_de_volver'), silencioso=True, cwd=cwd)
        if res['estado'] == 'error':
            return {'estado': 'error', 'detalle': _t('git_no_guarde'), 'rama': rama, 'guardado': guardado}
        guardado = True
    if not rama:
        # Parado en una versión suelta: al irse, lo guardado ahí no figuraría en ningún lado
        from datetime import datetime
        rama = datetime.now().strftime('guardado-%Y%m%d-%H%M%S')
        if _git(cwd, 'branch', rama).returncode:
            return {'estado': 'error', 'detalle': _t('git_no_guarde'), 'rama': '', 'guardado': guardado}
    bien, detalle = checkout_main_branch(cwd)
    return {'estado': 'ok' if bien else 'error', 'detalle': detalle, 'rama': rama, 'guardado': guardado}
