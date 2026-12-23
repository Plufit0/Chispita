import errno
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from functools import lru_cache

# En Windows, evita que parpadee una consola negra por cada comando de git.
SIN_VENTANA = {'creationflags': 0x08000000} if os.name == 'nt' else {}


def correr(args, **kw):
    """
    subprocess.run sin ventana y SIN heredar la entrada estándar: cuando Chispita
    corre como servidor MCP, esa entrada es el canal de mensajes y un proceso hijo
    que la herede puede colgarlo.
    """
    kw.setdefault('stdin', subprocess.DEVNULL)
    return subprocess.run(args, **SIN_VENTANA, **kw)


def abrir(args, **kw):
    """Lo mismo que correr(), pero sin esperar: para poder cancelarlo."""
    kw.setdefault('stdin', subprocess.DEVNULL)
    return subprocess.Popen(args, **SIN_VENTANA, **kw)


def a_la_vez(*tareas):
    """Hace todas juntas y devuelve sus resultados en orden. Para esperas (git, disco), que si no se suman."""
    resultados, fallas = [None] * len(tareas), []

    def hacer(i):
        try:
            resultados[i] = tareas[i]()
        except Exception as e:
            fallas.append(e)
    hilos = [threading.Thread(target=hacer, args=(i,)) for i in range(1, len(tareas))]
    for h in hilos:
        h.start()
    hacer(0)
    for h in hilos:
        h.join()
    if fallas:
        raise fallas[0]
    return resultados


ESPERA_TURNO = 20.0
# Cualquier otro error es que ahí no se puede trabar (algunas carpetas de red): no es que haya otra Chispita
OCUPADO = (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK, getattr(errno, 'EDEADLOCK', errno.EDEADLK))


@contextmanager
def de_a_uno():
    """
    Dos Chispita a la vez leían el mismo archivo, cada una guardaba lo suyo y se perdía el cambio de la otra. Entrega
    True cuando le toca, o False si en ESPERA_TURNO segundos la otra no terminó. Si un programa se corta, el sistema suelta
    la traba solo.
    Traba en los dos lugares, siempre en el mismo orden: si a una le falla uno (un antivirus que lo tiene tomado), igual se
    encuentra con la otra en el que queda.
    """
    archivos, trabados = [], []
    for carpeta in (os.path.join(os.path.expanduser('~'), '.chispita'), tempfile.gettempdir()):
        try:
            os.makedirs(carpeta, exist_ok=True)
            archivos.append(open(os.path.join(carpeta, 'chispita_en_uso.lock'), 'a+b'))
        except OSError:
            continue
    # Sin ningún lugar donde escribir tampoco hay dónde guardar las copias: lo frena el respaldo
    try:
        limite = time.monotonic() + ESPERA_TURNO
        for archivo in archivos:
            while (trabo := _trabar(archivo)) is False:
                if time.monotonic() >= limite:
                    yield False
                    return
                time.sleep(0.1)
            if trabo:
                trabados.append(archivo)
        yield True
    finally:
        for archivo in reversed(trabados):
            _destrabar(archivo)
        for archivo in archivos:
            archivo.close()


if os.name == 'nt':
    import msvcrt

    def _trabar(archivo):
        try:
            archivo.seek(0)
            msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError as e:
            return False if e.errno in OCUPADO else None

    def _destrabar(archivo):
        archivo.seek(0)
        msvcrt.locking(archivo.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _trabar(archivo):
        try:
            fcntl.flock(archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError as e:
            return False if e.errno in OCUPADO else None

    def _destrabar(archivo):
        fcntl.flock(archivo, fcntl.LOCK_UN)


def pide_simulacro(valor):
    """
    'dry_run: valor'. Solo un "no" claro ejecuta en serio: ante un valor que no se
    entiende ("verdadero", "true # probar") se simula, que es lo que no rompe nada.
    """
    return valor is not None and str(valor).strip().lower() not in ('false', 'falso', '0', 'no', 'off')


def es_raiz_personal(ruta):
    """La carpeta personal o la raíz de un disco."""
    ruta = os.path.normcase(os.path.realpath(ruta))
    return os.path.dirname(ruta) == ruta or ruta == os.path.normcase(os.path.realpath(os.path.expanduser('~')))


def es_intocable(ruta):
    """
    Carpetas que ningún comando puede borrar: la del proyecto (donde se está
    parado), cualquiera que la contenga, la personal y la raíz de un disco.
    """
    ruta = os.path.normcase(os.path.realpath(ruta))
    if es_raiz_personal(ruta):
        return True
    aca = os.path.normcase(os.path.realpath(os.getcwd()))
    return aca == ruta or aca.startswith(ruta + os.sep)


_RESERVADOS = {'con', 'prn', 'aux', 'nul', *(f'{p}{n}' for p in ('com', 'lpt') for n in range(1, 10))}


def es_de_git(ruta):
    """Adentro de .git hay archivos que git ejecuta solo: ningún comando escribe ahí. Windows también acepta
    '.git.', '.GIT ' y 'git~1' para el mismo lugar."""
    partes = (p.rstrip(' .').lower() for p in ruta.replace('\\', '/').split('/'))
    return any(p == '.git' or p.startswith('git~') for p in partes)


@lru_cache(maxsize=8)
def _de_verdad(carpeta):
    return os.path.normcase(os.path.realpath(carpeta))


def motivo_prohibido(ruta, windows=os.name == 'nt'):
    """
    Por qué un CREAR, REPLACE_BLOCK o ELIMINAR no puede tocar esa ruta (clave de i18n), o None si puede. Solo se
    trabaja adentro de la carpeta elegida, también cuando se llega por un enlace.
    """
    if re.match(r'~[\w.-]*(?:[/\\]|$)', ruta):        # "~/x" es la carpeta personal, no una que se llama "~"
        return 'io_afuera'
    primero = re.split(r'[/\\]', ruta)[0]
    if re.fullmatch(r'%\w+%|\$(?:[A-Z_]{3,}|\{\w+\}|env:\w+)', primero) and not os.path.lexists(primero):
        return 'io_ruta_variable'
    base = _de_verdad(os.getcwd())
    completa = os.path.abspath(ruta)
    lugares = [os.path.join(os.path.realpath(os.path.dirname(completa)), os.path.basename(completa))]
    if os.path.islink(completa) or os.path.isdir(completa):     # las uniones de Windows no figuran como enlace
        lugares.append(os.path.realpath(completa))
    for r in lugares:
        r = os.path.normcase(r)
        if r != base and not r.startswith(base.rstrip(os.sep) + os.sep):
            return 'ops_d_intocable' if es_intocable(ruta) else 'io_afuera'
        if es_de_git(r[len(base):]):
            return 'io_es_git'
    if windows and any(nombre_imposible(parte, True) for parte in os.path.relpath(ruta or '.').replace('\\', '/').split('/')):
        return 'io_nombre_malo'
    return None


def nombre_imposible(nombre, windows=os.name == 'nt'):
    """Si Windows no acepta ese nombre, o lo guardaría con otro."""
    return windows and bool(re.search(r'[<>:"|?*\x00-\x1f]', nombre) or nombre.split('.')[0].strip().lower() in _RESERVADOS
                            or nombre not in ('.', '..') and nombre != nombre.rstrip(' .'))


def borrar_carpeta(ruta):
    """rmtree que también puede con archivos de solo lectura (los de .git, en Windows)."""
    def destrabar(funcion, trabado, _error):
        if funcion not in (os.unlink, os.rmdir):
            raise
        os.chmod(trabado, stat.S_IWRITE)
        funcion(trabado)
    shutil.rmtree(ruta, **{'onexc' if sys.version_info >= (3, 12) else 'onerror': destrabar})


INVISIBLES = '\u200b\u200c\u200d\u2060\ufeff'


def limpiar_nombre(ruta):
    """La ruta sin las comillas o la negrita que le haya puesto el chat alrededor."""
    ruta = ruta.strip().strip(INVISIBLES)
    while len(ruta) > 1:
        for abre, cierra in ('``', '""', "''", '“”', '‘’', '«»', ('**', '**')):
            if ruta.startswith(abre) and ruta.endswith(cierra) and len(ruta) > len(abre) + len(cierra):
                ruta = ruta[len(abre):-len(cierra)].strip()
                break
        else:
            break
    return ruta


def separar_patrones(texto):
    """También los escribe una IA como ["*.jpg", "*.pdf"], *.{jpg,pdf} o *.jpg|*.pdf."""
    v = (texto or '').strip()
    if re.fullmatch(r'\[[^\[\]]*\]', v) and re.search(r'[*,"\'./]', v):
        v = v[1:-1]
    while True:
        m = re.search(r'([^,;|{}]*)\{([^{}]*)\}([^,;|{}]*)', v)
        if not m:
            break
        v = v[:m.start()] + ','.join(m.group(1) + x.strip() + m.group(3) for x in m.group(2).split(',')) + v[m.end():]
    return [p for p in (limpiar_nombre(p) for p in re.split('[,;|]', v)) if p]


def unescape_special_sequences(text):
    """Remueve el escape de secuencias especiales para que sean procesables."""
    if text is None:
        return None
    
    # Definimos las etiquetas partidas para evitar que el parser se confunda al leer este archivo
    TAG_OLD = "<<<" + "OLD>>>"
    TAG_NEW = "<<<" + "NEW>>>"
    TAG_END = "<<<" + "END>>>"
    
    # Reemplazamos la versión escapada (\<<<TAG>>>) por la real
    # Nota: Usamos replace simple, asumiendo que el input viene con una sola barra invertida de escape
    text = text.replace("\\" + TAG_OLD, TAG_OLD)
    text = text.replace("\\" + TAG_NEW, TAG_NEW)
    text = text.replace("\\" + TAG_END, TAG_END)
    # Solo si es un encabezado: "C:\\---" o "\\---" sueltos son texto y su barra se queda
    return re.sub(r'^((?:[ \t]*\d{1,3}[.)])?[ \t#*+>-]*)\\(?=---[A-Za-zÁÉÍÓÚÑñ_]+(?::[^\r\n]+)?---[ \t]*\r?$)', r'\1', text, flags=re.MULTILINE)
