import os
import shutil
import stat
import subprocess
import sys
import threading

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


def pide_simulacro(valor):
    """
    'dry_run: valor'. Solo un "no" claro ejecuta en serio: ante un valor que no se
    entiende ("verdadero", "true # probar") se simula, que es lo que no rompe nada.
    """
    return valor is not None and str(valor).strip().lower() not in ('false', 'falso', '0', 'no', 'off')


def es_intocable(ruta):
    """
    Carpetas que ningún comando puede borrar: la del proyecto (donde se está
    parado), cualquiera que la contenga, la personal y la raíz de un disco.
    """
    ruta = os.path.normcase(os.path.realpath(ruta))
    if os.path.dirname(ruta) == ruta or ruta == os.path.normcase(os.path.realpath(os.path.expanduser('~'))):
        return True
    aca = os.path.normcase(os.path.realpath(os.getcwd()))
    return aca == ruta or aca.startswith(ruta + os.sep)


def borrar_carpeta(ruta):
    """rmtree que también puede con archivos de solo lectura (los de .git, en Windows)."""
    def destrabar(funcion, trabado, _error):
        if funcion not in (os.unlink, os.rmdir):
            raise
        os.chmod(trabado, stat.S_IWRITE)
        funcion(trabado)
    shutil.rmtree(ruta, **{'onexc' if sys.version_info >= (3, 12) else 'onerror': destrabar})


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
    text = text.replace("\\---", "---")
    
    return text
