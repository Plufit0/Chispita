"""
chis.py: Chispita por consola, sin ventana y sin preguntas.
===========================================================
Pensado para que lo maneje una IA (Claude Code u otra) de forma directa:
respuestas cortas, rutas relativas y código de salida 0 (bien) o 1 (mal).

    python chis.py resumen [CARPETA]            primer vistazo
    python chis.py arbol [CARPETA]              estructura
    python chis.py mapa [RUTA]                  funciones, clases y escenas, con su línea
    python chis.py buscar PATRON [RUTA]         búsqueda agrupada por archivo
    python chis.py leer ops.py:56-81 README.md  uno o varios archivos, con rangos
    python chis.py pesos|duplicados|inventario CARPETA
    python chis.py bajar URL [CARPETA]          baja un repo
    python chis.py aplicar supertexto.txt       ejecuta un supertexto ('-' = entrada estándar)
    python chis.py deshacer [--carpeta C]       deja los archivos como antes de lo último que se aplicó

Los comandos y opciones aceptan también --help. Idioma: CHISPITA_LANG=es|en.
"""

import os
import sys

import click

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from chispita_core import acciones, herramientas  # noqa: E402
from chispita_core.io import texto_pegado  # noqa: E402

for _canal in (sys.stdout, sys.stderr):
    if hasattr(_canal, 'reconfigure'):
        _canal.reconfigure(encoding='utf-8', errors='replace')

SOLO = click.option('--solo', help='Solo estos patrones, separados por coma: *.py,src')
EXCLUIR = click.option('--excluir', help='Saltear estos patrones, separados por coma')
TOP = click.option('--top', default=40, show_default=True, help='Máximo de resultados')


def _emitir(texto, ok=True):
    click.echo(texto)
    if not ok or texto.startswith('[ERROR]'):
        sys.exit(1)


def _seguro(funcion, *a, **kw):
    try:
        _emitir(funcion(*a, **kw))
    except (OSError, ValueError) as e:
        _emitir(str(e) if str(e).startswith('[') else f"[ERROR] {e}", ok=False)


@click.group()
def chis():
    """Chispita por consola: respuestas cortas, pensadas para que las lea una IA."""


@chis.command()
@click.argument('carpeta', default='.')
def resumen(carpeta):
    """Primer vistazo: qué es, qué tiene, qué pesa y de qué trata."""
    _seguro(herramientas.resumen, carpeta)


@chis.command()
@click.argument('carpeta', default='.')
@click.option('--profundidad', type=int, help='Niveles de carpetas a mostrar')
@click.option('--carpetas', is_flag=True, help='Solo carpetas, con su cantidad de archivos')
@click.option('--todo', is_flag=True, help='Sin resumir carpetas grandes')
@SOLO
@EXCLUIR
def arbol(carpeta, profundidad, carpetas, todo, solo, excluir):
    """Estructura: una línea por carpeta."""
    _seguro(herramientas.arbol, carpeta, depth=profundidad, solo=solo, excluir=excluir,
            solo_carpetas=carpetas, max_lineas=0 if todo else 300, max_nombres=0 if todo else 25)


@chis.command()
@click.argument('ruta', default='.')
@click.option('--todo', is_flag=True, help='Sin topes')
@SOLO
@EXCLUIR
def mapa(ruta, todo, solo, excluir):
    """Funciones, clases, nodos y títulos con su número de línea, sin el contenido."""
    topes = {'max_por_archivo': 0, 'max_lineas': 0} if todo else {}
    _seguro(herramientas.mapa, ruta, solo=solo, excluir=excluir, **topes)


@chis.command()
@click.argument('patron')
@click.argument('ruta', default='.')
@click.option('-i', 'sin_mayusculas', is_flag=True, help='No distinguir mayúsculas')
@click.option('-F', 'literal', is_flag=True, help='Texto literal, no expresión regular')
@click.option('-C', 'contexto', default=0, help='Líneas alrededor de cada coincidencia')
@click.option('--por-archivo', default=15, show_default=True)
@click.option('--total', default=150, show_default=True)
@SOLO
@EXCLUIR
def buscar(patron, ruta, sin_mayusculas, literal, contexto, por_archivo, total, solo, excluir):
    """Busca un patrón; la ruta de cada archivo aparece una sola vez."""
    _seguro(herramientas.buscar, patron, ruta, solo=solo, excluir=excluir, contexto=contexto,
            max_por_archivo=por_archivo, max_total=total, literal=literal,
            distinguir=not sin_mayusculas)


@chis.command()
@click.argument('archivos', nargs=-1, required=True)
@click.option('-n', 'numeros', is_flag=True, help='Con números de línea')
def leer(archivos, numeros):
    """Lee uno o varios archivos; con rango: archivo:10-40."""
    fallas = []
    _seguro(herramientas.leer, list(archivos), numeros=numeros, fallas=fallas)
    if fallas:                  # lo que sí se pudo leer se muestra igual, pero no salió todo bien
        sys.exit(1)


def _comando_pc(nombre, ayuda):
    @chis.command(nombre, help=ayuda)
    @click.argument('carpeta', default='.')
    @TOP
    @click.option('--profundidad', default=1, show_default=True)
    @click.option('--min', 'min_tam', help='Tamaño mínimo: 50MB')
    @click.option('--viejo', help='Más viejo que: 6m, 1y')
    @click.option('--orden', default='size desc', show_default=True)
    @SOLO
    @EXCLUIR
    def comando(carpeta, top, profundidad, min_tam, viejo, orden, solo, excluir):
        _seguro(acciones.pc, nombre, carpeta, top=top, profundidad=profundidad, solo=solo,
                excluir=excluir, min_tam=min_tam, mas_viejo_que=viejo, orden=orden)
    return comando


_comando_pc('pesos', 'Qué carpeta pesa cuánto.')
_comando_pc('duplicados', 'Archivos repetidos (por contenido; desde 1 MB si no se indica --min).')
_comando_pc('inventario', 'Archivos con tamaño y fecha, sin su contenido.')


@chis.command()
@click.argument('url')
@click.argument('carpeta', required=False)
@click.option('--rama')
@click.option('--metodo', type=click.Choice(['auto', 'git', 'zip']), default='auto')
@click.option('--historial', is_flag=True, help='Traer todo el historial de git')
def bajar(url, carpeta, rama, metodo, historial):
    """Baja un repo de GitHub, GitLab, Bitbucket, Codeberg u otro servidor git."""
    ok, texto = acciones.bajar_repo(url, carpeta, rama=rama, metodo=metodo, historial=historial)
    _emitir(texto, ok)


@chis.command()
@click.argument('archivo')
@click.option('--carpeta', default='.', help='Dónde ejecutarlo')
@click.option('--simular', is_flag=True, help='Muestra qué haría, sin tocar nada')
@click.option('--commit', is_flag=True, help='Guardar en git al terminar')
def aplicar(archivo, carpeta, simular, commit):
    """Ejecuta un supertexto desde un archivo o desde la entrada estándar (-)."""
    try:
        if archivo == '-':
            texto = texto_pegado(sys.stdin.buffer.read())
        else:
            with open(archivo, 'rb') as f:
                texto = texto_pegado(f.read())
        ok, salida = acciones.aplicar(texto, carpeta, simular=simular, commit=commit)
    except OSError as e:
        ok, salida = False, f"[ERROR] {e}"
    _emitir(acciones.recortar(salida), ok)


@chis.command()
@click.option('--carpeta', default='.', help='El proyecto')
def deshacer(carpeta):
    """Deja los archivos como antes de lo último que se aplicó en esa carpeta."""
    ok, salida = acciones.deshacer(carpeta)
    _emitir(salida, ok)


if __name__ == '__main__':
    # En Windows, click cambia '*.py' por la lista de archivos: rompía --solo, --excluir y los patrones de buscar
    chis(windows_expand_args=False)
