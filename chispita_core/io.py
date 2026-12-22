import errno
import math
import os
import re
import subprocess
import shutil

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
    return str(e)


MAX_BYTES_EDITAR = 100 * 1024 * 1024


def leer_crudo(ruta):
    """El texto tal cual está en el disco, con sus saltos de línea."""
    return leer_con_codificacion(ruta)[0]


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
    r"|\b" + _CODIGO + r"\b.*\b(?:sin cambios|unchanged|remains? the same|(?:queda|sigue)n? igual)\b")


def _renglon_resumido(nuevo, viejo):
    """La IA a veces manda '# ... el resto queda igual ...' en vez del código: guardarlo así borraría lo demás."""
    for renglon in nuevo.split('\n'):
        if len(renglon) > 300:
            continue
        renglon = renglon.strip()
        if not 8 < len(renglon) < 100:
            continue
        comentario = _COMENTARIO.match(renglon)
        dicho = renglon[comentario.end():] if comentario else renglon
        puntos = _PUNTOS.match(dicho) or (comentario and _PUNTOS.search(dicho))
        if not comentario and not puntos:
            continue
        if (_DICE_RESTO if puntos else _DICE_TODO).search(dicho.lower()) and renglon not in viejo:
            return renglon
    return None


def calcular_creacion(contenido, ruta, anterior=None):
    """
    El texto que hay que guardar. Si el archivo ya estaba ('anterior') se respetan sus saltos de línea, su marca del
    principio y el renglón vacío del final; se frena si lo que llegó no es el archivo entero.
    """
    if anterior is None:
        if ruta.lower().endswith(('.bat', '.cmd')):         # con saltos de Linux, Windows los ejecuta mal
            contenido = contenido.replace('\r\n', '\n').replace('\n', '\r\n')
        return contenido
    if anterior.strip('\ufeff\r\n\t ') and not contenido.strip():
        raise NoSePuede(_t('io_vino_vacio'))
    resumido = _renglon_resumido(contenido, anterior)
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
    a = nuevo.split('\n')
    if not viejo.split('\n')[0].strip() and not a[0].strip():
        a.pop(0)
    if len(a) > 1 and not a[-1].strip() and not viejo.split('\n')[-1].strip():
        a.pop()
    pares = [(_sangria(d), _sangria(r)) for d, r in zip(de, reales) if d.strip()]
    con_algo = [l for l in a if l.strip()]
    pasar = _pasar_sangria(pares, [_sangria(l) for l in con_algo])
    if pasar is None or (len(pares) == 1 and pares[0][0] != pares[0][1] and len(con_algo) > 1):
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
    resumido = _renglon_resumido(nuevo, crudo)
    if resumido and resumido not in viejo:
        raise NoSePuede(_t('io_vino_resumido', renglon=resumido))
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
    """Intenta leer un archivo manejando errores de encoding."""
    try:
        with open(ruta, 'r', encoding='utf-8') as f:
            return f.read()
    except UnicodeDecodeError:
        return "[OMITIDO: Archivo binario o codificación no soportada]"
    except Exception as e:
        return f"[ERROR LEER: {e}]"

def export_file(ruta_archivo):
    from chispita_core.i18n import translator
    from chispita_core.herramientas import leer, separar_rango
    ruta_limpia = limpiar_ruta(ruta_archivo)
    if not os.path.exists(ruta_limpia):
        # "ops.py:10-40" pide solo esas líneas (los números salen de EXPORT_MAP/SEARCH)
        archivo, desde, _ = separar_rango(ruta_limpia)
        if desde and os.path.isfile(archivo):
            return leer([ruta_limpia])
        return f"{translator.get('io_err_export_no_exist')} '{ruta_limpia}'"
    
    contenido = leer_archivo_seguro(ruta_limpia)
    return f"--- FILE: {ruta_limpia} ---\n{contenido}"

def generar_arbol(ruta_base, solo_carpetas=False):
    """Genera una representación en texto del árbol de directorios estilo 'tree'."""
    ruta_limpia = limpiar_ruta(ruta_base)
    if not os.path.exists(ruta_limpia):
        return f"[ERROR] Árbol: '{ruta_limpia}' no existe."
        
    IGNORAR_CARPETAS = {'.git', '.godot', '__pycache__', 'venv', 'node_modules', 'exports'}
    
    lineas = [f"Directorio: {os.path.abspath(ruta_limpia)}"]
    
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
    resultado = []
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
    return "\n\n".join(resultado)


def export_folder(ruta_carpeta):
    ruta_limpia = limpiar_ruta(ruta_carpeta)
    if not os.path.exists(ruta_limpia):
        return f"{_t('io_err_export_no_exist')} '{ruta_limpia}'"
    return _contenidos(ruta_limpia, IGNORAR_AL_EXPORTAR) or f"{_t('io_warn_empty_folder')} {ruta_limpia}"


def export_all(ruta_base="."):
    ruta_limpia = limpiar_ruta(ruta_base)
    if not os.path.exists(ruta_limpia):
        return f"{_t('io_err_export_no_exist')} '{ruta_limpia}'"
    return _contenidos(ruta_limpia, IGNORAR_AL_EXPORTAR | {'exports'}) or _t('io_warn_proj_empty')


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


def run_git_commit(mensaje, silencioso=False, cwd=None):
    """Ejecuta git add . y git commit -m 'mensaje' en 'cwd' (si no, en la carpeta actual)."""
    from chispita_core.i18n import translator
    if not mensaje: mensaje = "Auto-commit Chispita"
    
    if not shutil.which("git"):
        if not silencioso: print(translator.get('io_git_no_git'))
        return
        
    if not silencioso: print(translator.get('io_git_verify'))
    try:
        if not _repo_de(cwd):
            if es_raiz_personal(cwd or '.'):        # un "git add" de toda la carpeta personal o de un disco no termina más
                print(translator.get('io_git_carpeta_grande'))
                return
            if not silencioso: print(translator.get('io_git_init'))
            correr(["git", "init"], cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            
        correr(["git", "add", "."], cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except Exception as e:
        print(f"{translator.get('io_git_auto_fallo' if silencioso else 'io_git_fail_init')} {_error_de_git(e)}")
        return

    if not silencioso: print(f"{translator.get('io_git_commit_exec')} '{mensaje}'")
    try:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        # Con git recién instalado falta decirle quién sos, y no guardaba nada
        quien = []
        for dato, valor in (('name', 'Chispita'), ('email', 'chispita@localhost')):
            puesto = correr(['git', 'config', f'user.{dato}'], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if puesto.returncode or not puesto.stdout.strip():
                quien += ['-c', f'user.{dato}={valor}']
        
        correr(["git", *quien, "commit", "-m", mensaje], cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        if not silencioso: print(translator.get('io_git_commit_ok'))
    except Exception as e:
        err = _error_de_git(e)
        if "nothing to commit" in err or "nada para hacer commit" in err.lower() or "nothing added to commit" in err:
            if not silencioso: print(translator.get('io_git_nothing'))
        else:
            print(f"{translator.get('io_git_auto_fallo' if silencioso else 'io_git_fail_commit')} {err}")


def _error_de_git(e):
    """git dice algunas cosas por la salida de errores y otras ("no hay nada para guardar") por la común."""
    if isinstance(e, subprocess.CalledProcessError):
        return ((e.stderr or b'') + (e.stdout or b'')).decode('utf-8', errors='replace').strip()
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
    """Comprueba si el directorio de trabajo está limpio."""
    try:
        res = correr(["git", "status", "--porcelain"], cwd=cwd, stdout=subprocess.PIPE, text=True, encoding='utf-8')
        return len(res.stdout.strip()) == 0
    except:
        return True

def get_current_branch(cwd):
    try:
        res = correr(["git", "branch", "--show-current"], cwd=cwd, stdout=subprocess.PIPE, text=True, encoding='utf-8')
        return res.stdout.strip()
    except:
        return ""

def checkout_commit_as_branch(cwd, commit_hash, branch_name):
    """Crea una nueva rama desde un commit y cambia a ella."""
    try:
        correr(["git", "checkout", "-b", branch_name, commit_hash], cwd=cwd, check=True, stderr=subprocess.PIPE)
        return True, ""
    except subprocess.CalledProcessError as e:
        return False, e.stderr.decode('utf-8', errors='replace') if e.stderr else "Error desconocido"

def checkout_main_branch(cwd):
    """Vuelve a la rama main o master."""
    try:
        for branch in ["main", "master"]:
            res = correr(["git", "rev-parse", "--verify", branch], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if res.returncode == 0:
                correr(["git", "checkout", branch], cwd=cwd, check=True, stderr=subprocess.PIPE)
                return True, ""
        return False, "No se encontró rama main ni master."
    except subprocess.CalledProcessError as e:
        return False, e.stderr.decode('utf-8', errors='replace') if e.stderr else "Error al cambiar de rama."