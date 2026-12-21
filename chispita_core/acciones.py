"""
chispita_core/acciones.py  (v2.2)
=================================
Acciones que usan por igual la consola (chis.py) y el servidor MCP
(chispita_mcp.py). Todas devuelven texto compacto listo para una IA.
"""

import io
import os
from contextlib import redirect_stdout

from chispita_core import herramientas, ops, repos
from chispita_core.i18n import translator

MAX_CARACTERES = 60000   # ~17.000 tokens; Claude Code corta las respuestas MCP en 25.000


def _t(clave, **kw):
    txt = translator.get(clave)
    return txt.format(**kw) if kw else txt


def recortar(texto, maximo=MAX_CARACTERES):
    if len(texto) <= maximo:
        return texto
    corte = texto.rfind('\n', 0, maximo)
    return texto[:corte if corte > 0 else maximo] + '\n' + _t('h_corte_salida', m=maximo)


def pc(que, ruta='.', top=40, profundidad=1, solo=None, excluir=None, min_tam=None,
       mas_viejo_que=None, orden='size desc'):
    """Ordenar la PC: pesos por carpeta, duplicados o inventario, en formato compacto."""
    mods = {'format': 'compact', 'top': str(top or ''), 'sort': orden or 'size desc'}
    for clave, valor in (('only', solo), ('exclude', excluir), ('min_size', min_tam),
                         ('older_than', mas_viejo_que)):
        if valor:
            mods[clave] = ', '.join(valor) if isinstance(valor, (list, tuple)) else str(valor)
    if que == 'pesos':
        return ops.export_sizes(ruta, dict(mods, depth=str(profundidad or 1)))['contenido']
    if que == 'duplicados':
        return ops.export_duplicates(ruta, mods)['contenido']
    if que == 'inventario':
        return ops.export_inventory(ruta, mods)['contenido']
    raise ValueError(_t('a_que_malo'))


def bajar_repo(url, destino=None, rama=None, metodo='auto', historial=False):
    """Baja el repo y, si salió bien, agrega el primer vistazo (evita otra llamada)."""
    res = repos.bajar(url, destino, rama=rama, metodo=metodo, historial=historial)
    if not res['ok']:
        return False, res['contenido']
    return True, res['contenido'] + '\n' + herramientas.resumen(res['ruta'])


def aplicar(texto, carpeta='.', simular=False, commit=False):
    """
    Ejecuta un supertexto en 'carpeta'. Devuelve (salió_bien, texto).
    De lo que salió bien informa solo la cantidad; de los errores, el detalle.
    A diferencia de la ventana, NO hace commit salvo que se pida.
    """
    from chispita import procesar_supertexto
    anterior = os.getcwd()
    registro = io.StringIO()
    os.chdir(carpeta)
    try:
        with redirect_stdout(registro):
            res = procesar_supertexto(texto, dry_run=simular, auto_commit=commit)
    finally:
        os.chdir(anterior)
    if not res['comandos']:
        return False, _t('cli_no_cmds')
    filas = res['results']
    # En una simulación por lotes, ops informa 'ok' en cada archivo.
    es_sim = simular or any(r.get('status') == 'dry_run' for r in filas)
    ok = sum(1 for r in filas if r.get('status') == 'ok' and not simular)
    mal = sum(1 for r in filas if r.get('status') in ('error', 'skip'))
    sim = sum(1 for r in filas if r.get('status') == 'dry_run'
              or (simular and r.get('status') == 'ok'))
    partes = []
    if filas:
        partes.append(_t('a_resumen', ok=ok, mal=mal, sim=sim))
    if mal:
        for r in filas:
            if r.get('status') in ('error', 'skip'):
                destino = r.get('path') or r.get('source') or ''
                partes.append(f"{r['cmd']} {destino}: {r.get('detail') or r.get('error') or r['status']}")
        # El diagnóstico (p. ej. qué hay de verdad donde no coincidió un bloque).
        partes += _diagnosticos(registro.getvalue())
    if es_sim:
        for r in filas[:100]:
            if r.get('dest') and r.get('status') == 'ok':
                partes.append(f"{r['source']} -> {r['dest']}")
            elif r.get('status') in ('ok', 'dry_run'):
                partes.append(f"{r['cmd']} {r.get('path') or ''}")
    partes += [e['contenido'] for e in res['exports']]
    return mal == 0, '\n'.join(p for p in partes if p) or _t('a_nada')


def _diagnosticos(registro):
    """Rescata del registro los avisos de REPLACE_BLOCK con su fragmento real."""
    marca, corte = _t('io_diag_similar'), ('[', '---')
    salida, dentro = [], False
    for linea in registro.split('\n'):
        if linea.startswith(marca):
            dentro = True
            salida.append(linea)
        elif dentro and (linea.startswith(corte) or not linea.strip() and len(salida) > 40):
            dentro = False
        elif dentro:
            salida.append(linea)
    return ['\n'.join(salida).rstrip()] if salida else []
