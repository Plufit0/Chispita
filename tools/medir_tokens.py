"""
tools/medir_tokens.py
=====================
Mide cuántos tokens cuesta cada forma de explorar un proyecto: las herramientas
propias de Claude Code (reproduciendo su formato de salida) frente a Chispita.
Los resultados comentados están en docs/INFORME_TOKENS.md.

    python tools/medir_tokens.py PROYECTO:PATRON [PROYECTO:PATRON ...]
        [--pc CARPETA] [--tokenizer tokenizer.json | --modelo ID] [--json salida.json]

PATRON es el nombre que se busca en ese proyecto (escenario "buscar").

Contador de tokens, del más al menos exacto:
  --modelo ID       API de Anthropic (count_tokens); requiere credenciales y el
                    paquete 'anthropic'. Es la única cuenta exacta.
  --tokenizer X     Tokenizer viejo de Claude, sin conexión: el archivo
                    anthropic/tokenizer.json que venía dentro del paquete
                    anthropic==0.34.2 (pip download --no-deps anthropic==0.34.2),
                    leído con 'tokenizers<1'. Aproximado.
  (nada)            1 token cada 3,5 caracteres. Muy aproximado.

Formatos reproducidos (verificados en una sesión real de Claude Code):
  Glob: una ruta absoluta por línea. Grep: "ruta_absoluta:línea:texto".
  Read: "número<TAB>texto". Bash: la salida cruda del comando.
"""

import argparse
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from chispita_core import acciones, herramientas as H, ops  # noqa: E402
from chispita_core.io import export_all, export_file, generar_arbol  # noqa: E402

PREFIJO = 'C:/Users/usuario/Documents/proyectos'   # largo típico en Windows
# Lo mismo que lista 'mapa', escrito como expresión regular para Grep.
DEFINICION = {'.py': re.compile(r'^\s*(async\s+def|def|class)\s'),
              '.gd': re.compile(r'^\s*(static\s+func|func|class|signal|class_name|extends)\s'),
              '.md': re.compile(r'^#{1,3}\s'), '.tscn': re.compile(r'^\[node ')}


def elegir_contador(ruta_tokenizer, modelo):
    if modelo:
        import anthropic
        cli = anthropic.Anthropic()

        def contar_api(texto):
            return cli.messages.count_tokens(
                model=modelo, messages=[{'role': 'user', 'content': texto or '.'}]).input_tokens
        return f'API count_tokens ({modelo})', contar_api
    if ruta_tokenizer:
        from tokenizers import Tokenizer
        tok = Tokenizer.from_file(ruta_tokenizer)
        return 'tokenizer viejo de Claude (aproximado)', lambda t: len(tok.encode(t).ids)
    return 'caracteres / 3,5 (muy aproximado)', lambda t: round(len(t) / 3.5)


def bash(cmd, cwd):
    return subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True,
                          errors='replace').stdout


def cc_read(ruta):
    with open(ruta, encoding='utf-8', errors='replace') as f:
        return '\n'.join(f'{i}\t{l}' for i, l in enumerate(f.read().split('\n'), 1))


def cc_grep(raiz, archivos, rex, prefijo='', agrupado=False):
    """'rex' puede ser una expresión o un dict por extensión."""
    out = []
    for a in archivos:
        r = rex.get(os.path.splitext(a)[1].lower()) if isinstance(rex, dict) else rex
        if r and H.es_texto(os.path.join(raiz, a)):
            with open(os.path.join(raiz, a), encoding='utf-8', errors='replace') as f:
                hits = [(i, l.rstrip()) for i, l in enumerate(f, 1) if r.search(l)]
            if agrupado and hits:       # como 'rg --heading -n'
                out += [a] + [f'{i}:{l}' for i, l in hits] + ['']
            else:
                out += [f'{prefijo}{a}:{i}:{l}' for i, l in hits]
    return '\n'.join(out)


def medir_proyecto(raiz, patron, anotar):
    raiz = os.path.abspath(raiz)
    prefijo = f'{PREFIJO}/{os.path.basename(raiz)}'
    archivos = H.listar_archivos(raiz)
    esquema = [a for a in archivos if os.path.splitext(a)[1].lower() in ('.py', '.gd', '.tscn', '.md')]
    normal = lambda t: t.replace(raiz, prefijo)
    os.chdir(raiz)

    e = 'estructura (todos los archivos)'
    anotar(e, 'Claude: Glob', '\n'.join(f'{prefijo}/{a}' for a in archivos))
    anotar(e, 'Claude: Bash find', '\n'.join('./' + a for a in archivos))
    anotar(e, 'Claude: Bash ls -R', bash('ls -R', raiz))
    anotar(e, 'Chispita 2.1: EXPORT_TREE', normal(generar_arbol('.')))
    anotar(e, 'Chispita 2.2: arbol completo', normal(H.arbol('.', max_lineas=0, max_nombres=0)))
    anotar(e, 'Chispita 2.2: arbol (resumido)', normal(H.arbol('.')))

    e = 'esqueleto (todas las definiciones con su línea)'
    anotar(e, 'Claude: Grep de definiciones', cc_grep(raiz, esquema, DEFINICION, prefijo + '/'))
    anotar(e, 'Claude: Bash rg --heading (su mejor caso)', cc_grep(raiz, esquema, DEFINICION, agrupado=True))
    anotar(e, 'Claude: Read de esos archivos', '\n'.join(cc_read(a) for a in esquema), len(esquema))
    anotar(e, 'Chispita 2.1: EXPORT_ALL', export_all('.'))
    anotar(e, 'Chispita 2.2: mapa completo', normal(H.mapa('.', max_por_archivo=0, max_lineas=0)))
    anotar(e, 'Chispita 2.2: mapa (con topes)', normal(H.mapa('.')))

    e = f'buscar "{patron}"'
    anotar(e, 'Claude: Grep con líneas', cc_grep(raiz, archivos, re.compile(patron), prefijo + '/'))
    anotar(e, 'Claude: Bash rg --heading (su mejor caso)',
           cc_grep(raiz, archivos, re.compile(patron), agrupado=True))
    anotar(e, 'Chispita 2.2: buscar completo', normal(H.buscar(patron, '.', max_por_archivo=0, max_total=0)))

    e = 'leer 5 archivos enteros'
    cinco = sorted((a for a in archivos if a.endswith(('.py', '.gd'))),
                   key=lambda a: -os.path.getsize(a))[:5]
    anotar(e, 'Claude: Read x5', '\n'.join(cc_read(a) for a in cinco), len(cinco))
    anotar(e, 'Chispita 2.1: EXPORT_FILE', '\n\n'.join(export_file(a) for a in cinco))
    anotar(e, 'Chispita 2.2: leer', H.leer(cinco, max_lineas=10 ** 9))

    e = 'primer vistazo'
    claves = [a for a in ('README.md', 'project.godot', 'pyproject.toml', 'package.json',
                          'requirements.txt') if os.path.exists(a)]
    anotar(e, 'Claude: ls + Read README y manifiestos',
           bash('ls -la', raiz) + '\n'.join(cc_read(a) for a in claves), 1 + len(claves))
    anotar(e, 'Chispita 2.2: resumen', normal(H.resumen('.')))


def medir_pc(raiz, anotar):
    raiz = os.path.abspath(raiz)
    prefijo = 'C:/Users/usuario/Downloads'
    normal = lambda t: t.replace(raiz, prefijo)
    os.chdir(raiz)

    e = 'peso por carpeta'
    anotar(e, 'Claude: Bash du', bash('du -sh */ | sort -rh', raiz))
    anotar(e, 'Chispita 2.1: EXPORT_SIZES', normal(ops.export_sizes(raiz, {})['contenido']))
    anotar(e, 'Chispita 2.2: pesos', normal(acciones.pc('pesos', raiz)))

    e = 'duplicados de más de 100 KB'
    anotar(e, 'Claude: Bash md5sum | uniq',
           bash("find . -path ./.git -prune -o -type f -size +100k -print0 | xargs -0 md5sum "
                "| sort | uniq -w32 -D", raiz))
    dup = {'min_size': '100KB'}
    anotar(e, 'Chispita 2.1: EXPORT_DUPLICATES', normal(ops.export_duplicates(raiz, dup)['contenido']))
    anotar(e, 'Chispita 2.2: duplicados', normal(acciones.pc('duplicados', raiz, min_tam='100KB')))

    e = 'los 100 archivos más pesados'
    anotar(e, 'Claude: Bash find | sort | head',
           bash("find . -path ./.git -prune -o -type f -printf '%s %TY-%Tm-%Td %p\\n' "
                "| sort -rn | head -100", raiz))
    inv = {'top': '100', 'format': 'csv'}
    anotar(e, 'Chispita 2.1: EXPORT_INVENTORY csv', normal(ops.export_inventory(raiz, inv)['contenido']))
    anotar(e, 'Chispita 2.2: inventario', normal(acciones.pc('inventario', raiz, top=100)))

    # Acá los tokens los ESCRIBE el modelo, y cuestan 5 veces más que los que lee.
    e = 'ordenar 100 archivos (tokens que ESCRIBE la IA)'
    rels = [f['path'][len(raiz) + 1:] for f in ops.export_inventory(raiz, {'top': '100'})['results']]
    grupos = {}
    for r in rels:
        grupos.setdefault(os.path.splitext(r)[1].lstrip('.').upper() or 'OTROS', []).append(r)
    mv = '\n'.join(f'mv "{prefijo}/{r}" "{prefijo}/Ordenado/{g}/"' for g, rs in grupos.items() for r in rs)
    v21 = '---BATCH_MOVE---\n' + '\n'.join(
        f'{prefijo}/{r} -> {prefijo}/Ordenado/{g}/{os.path.basename(r)}'
        for g, rs in grupos.items() for r in rs) + '\n<<<END>>>'
    v22 = f'---BATCH_MOVE---\nbase: {prefijo}\n' + '\n'.join(
        f'{r} -> Ordenado/{g}/' for g, rs in grupos.items() for r in rs) + '\n<<<END>>>'
    anotar(e, 'Claude: Bash mv por archivo', mv)
    anotar(e, 'Chispita 2.1: BATCH_MOVE', v21)
    anotar(e, 'Chispita 2.2: BATCH_MOVE con base', v22)


def medir_fijos(anotar):
    aqui = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    leer = lambda n: open(os.path.join(aqui, n), encoding='utf-8').read()
    e = 'costo fijo por conversación'
    anotar(e, 'Guía completa (guia.txt)', leer('guia.txt'))
    anotar(e, 'Guía corta (guia_corta.txt)', leer('guia_corta.txt'))
    codigo = ('import json,sys;sys.path.insert(0,%r);import chispita_mcp as m;'
              'print(json.dumps(m.definiciones(),ensure_ascii=False)+m.T("mcp_instrucciones"),'
              'file=sys.__stdout__)' % aqui)
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    anotar(e, 'Servidor MCP (definiciones)', subprocess.run(
        [sys.executable, '-c', codigo], capture_output=True, text=True, encoding='utf-8', env=env).stdout)

    e = 'escribir una edición'
    viejo = 'def saludar(nombre):\n    return f"Hola, {nombre}!"'
    nuevo = ('def saludar(nombre, formal=False):\n    saludo = "Buenos días" if formal else "Hola"\n'
             '    return f"{saludo}, {nombre}!"')
    anotar(e, 'Claude: Edit', json.dumps({'file_path': f'{PREFIJO}/demo/src/util.py',
                                          'old_string': viejo, 'new_string': nuevo}, ensure_ascii=False))
    anotar(e, 'Chispita: REPLACE_BLOCK',
           f'---REPLACE_BLOCK:./src/util.py---\n<<<OLD>>>\n{viejo}\n<<<NEW>>>\n{nuevo}\n<<<END>>>')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('proyectos', nargs='*', help='CARPETA:PATRON')
    ap.add_argument('--pc', help='carpeta para los escenarios de ordenar la PC')
    ap.add_argument('--tokenizer')
    ap.add_argument('--modelo')
    ap.add_argument('--json')
    a = ap.parse_args()
    nombre, contar = elegir_contador(a.tokenizer, a.modelo)
    print('Contador:', nombre)
    filas = []

    def correr(titulo, funcion, *args):
        print(f'\n=== {titulo}')
        ultimo = [None]

        def anotar(escenario, forma, texto, llamadas=1):
            n = contar(texto)
            filas.append({'grupo': titulo, 'escenario': escenario, 'forma': forma, 'tokens': n,
                          'caracteres': len(texto), 'llamadas': llamadas})
            if escenario != ultimo[0]:
                print(f'- {escenario}')
                ultimo[0] = escenario
            print(f'    {n:>9,}  {forma}' + (f'  ({llamadas} llamadas)' if llamadas > 1 else ''))
        funcion(*args, anotar)

    inicio = os.getcwd()
    salida = os.path.abspath(a.json) if a.json else None
    for p in a.proyectos:
        carpeta, _, patron = p.rpartition(':')
        carpeta = os.path.abspath(carpeta)
        correr(os.path.basename(carpeta), medir_proyecto, carpeta, patron)
        os.chdir(inicio)
    if a.pc:
        correr('ordenar PC', medir_pc, os.path.abspath(a.pc))
        os.chdir(inicio)
    correr('fijos', medir_fijos)
    if salida:
        with open(salida, 'w', encoding='utf-8') as f:
            json.dump({'contador': nombre, 'filas': filas}, f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
