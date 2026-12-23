"""
chispita_core/acciones.py  (v2.2)
=================================
Acciones que usan por igual la consola (chis.py) y el servidor MCP
(chispita_mcp.py). Todas devuelven texto compacto listo para una IA.
"""

import io
import os
from contextlib import redirect_stdout

from chispita_core import herramientas, io as motor_io, ops, repos
from chispita_core.deshacer import AJENOS as d_ajenos
from chispita_core.i18n import translator
from chispita_core.utils import de_a_uno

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


def deshacer(carpeta='.'):
    """Vuelve atrás lo último que se aplicó en 'carpeta'. Devuelve (salió_bien, texto)."""
    from chispita_core import deshacer as d
    with de_a_uno() as me_toca:
        if not me_toca:
            return False, _t('undo_ocupado')
        res = d.deshacer(carpeta)
        otra = d.en_otra_version(carpeta) if res is None else None
    if res is None:
        return False, _t('undo_otra_version', r=otra) if otra else _t('undo_nada').split('\n')[0]
    return contar_deshacer(res)


def contar_deshacer(res):
    """(salió_bien, texto) de lo que devolvió deshacer(): solo es un éxito si volvió todo."""
    ajeno = any(res['resumen'][cual] for cual in d_ajenos)
    partes = [_t('undo_no_es_lo_ultimo', l=', '.join(res['resumen']['despues']))] if res['resumen']['despues'] else []
    partes += [_t('undo_falla', ruta=ruta, e=motor_io.en_palabras(e)) for ruta, e in res['fallas']]
    if res['perdidos']:
        partes.append(_t('undo_perdidos', l=', '.join(res['perdidos'])))
    if res['solo_ajeno']:
        partes.append(_t('undo_solo_ajeno'))
    elif not res['fallas']:
        partes.append(_t('undo_listo_menos' if res['perdidos'] else 'undo_listo_salvo' if ajeno else 'undo_listo'))
    if not res['fallas']:
        partes += [_t(f'undo_{cual}', l=', '.join(res['resumen'][cual])) for cual in ('vuelven', 'se_van')
                   if res['resumen'][cual] and not res['perdidos']]
    partes += [_t(f'undo_{cual}', l=', '.join(res['resumen'][cual])) for cual in d_ajenos if res['resumen'][cual]]
    if res['solo_ajeno'] and res['quedan']:
        partes.append(_t('undo_sigue_lo_anterior'))
    if res['guardado']:
        partes.append(f"{_t('undo_guardado')} {res['guardado']}")
    return not res['fallas'] and not res['perdidos'] and not ajeno, '\n'.join(partes)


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

    def simulado(r):    # en un lote, ops informa 'ok' por archivo y lo marca aparte
        return r.get('status') == 'dry_run' or (r.get('dry_run') and r.get('status') == 'ok')
    mal = sum(1 for r in filas if r.get('status') in ('error', 'skip'))
    sin_hacer = [r for r in filas if r.get('status') == 'not_applied']
    sim = sum(1 for r in filas if simulado(r))
    ok = len(filas) - mal - sim - len(sin_hacer)
    partes = []
    if filas:
        partes.append(_t('a_resumen', ok=ok, mal=mal, sim=sim))
    if res['trabado']:
        partes.append(f"{_t('cli_quedo_hecho')} {', '.join(res['quedo_hecho'])}" if res['quedo_hecho'] else _t('cli_nada_a_medias'))
    partes += res['avisos']
    for r in filas:
        if r.get('status') in ('error', 'skip'):
            destino = r.get('path') or r.get('source') or ''
            partes.append(f"{r['cmd']} {destino}: {r.get('error') or r.get('detail') or r['status']}")
    for r in [r for r in filas if simulado(r)][:100]:
        partes.append(f"{r['source']} -> {r['dest']}" if r.get('dest') else f"{r['cmd']} {r.get('path') or ''}")
    if sin_hacer:
        partes.append(_t('a_sin_hacer', l=', '.join(f"{r['cmd']} {r.get('path') or ''}".strip() for r in sin_hacer[:30])))
    partes += [e['contenido'] for e in res['exports']]
    return res['bien'], '\n'.join(p for p in partes if p) or _t('a_nada')

