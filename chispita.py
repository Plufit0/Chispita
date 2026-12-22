import os
import click
import sys
import json

# --- FIX CRÍTICO: Forzar salida UTF-8 en consolas Windows ---
# Esto evita el crash cuando Python intenta imprimir emojis o caracteres especiales
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
# -----------------------------------------------------------

from chispita_core.parser import parsear_supertexto
from chispita_core.io import (
    crear_archivo, eliminar_archivo, replace_block, limpiar_ruta, leer_crudo, reemplazar_texto,
    export_file, export_folder, export_all, run_git_commit, generar_arbol
)
from chispita_core import herramientas, ops, repos
from chispita_core.i18n import translator
from chispita_core.utils import es_intocable, pide_simulacro

# Comandos declarativos nuevos que devuelven contenido para copiar/guardar.
COMANDOS_EXPORT = ('EXPORT_ALL', 'EXPORT_FOLDER', 'EXPORT_FILE', 'EXPORT_TREE',
                   'EXPORT_TREE_FOLDERS', 'EXPORT_INVENTORY', 'EXPORT_SIZES',
                   'EXPORT_DUPLICATES', 'EXPORT_MAP', 'EXPORT_SEARCH', 'EXPORT_OVERVIEW')

_SI = ('true', '1', 'yes', 'si', 'sí')


def _es_si(valor):
    return str(valor if valor is not None else '').strip().lower() in _SI


def _extraer_config(comandos):
    """Toma los modificadores del bloque ---CONFIG--- (si existe) como flags globales."""
    config = {}
    for cmd in comandos:
        if cmd['comando'] == 'CONFIG':
            config.update(cmd.get('modificadores', {}))
    return config


class _Simulacro:
    """
    No escribe nada: comprueba que cada paso se podría hacer, contando con los
    anteriores (crear un archivo y después cambiarlo tiene que dar bien).
    """
    def __init__(self):
        self.textos = {}    # ruta completa -> contenido que tendría, o None si ya no estaría

    def _clave(self, ruta):
        return os.path.normcase(os.path.abspath(limpiar_ruta(ruta)))

    def _leer(self, clave):
        """Contenido que tendría el archivo; None si no estaría o no es texto."""
        carpeta = clave
        while carpeta != os.path.dirname(carpeta):
            if carpeta in self.textos:
                return self.textos[carpeta] if carpeta == clave else None
            carpeta = os.path.dirname(carpeta)
        try:
            return leer_crudo(clave)
        except (OSError, UnicodeDecodeError):
            return None

    def crear(self, ruta, contenido):
        self.textos[self._clave(ruta)] = contenido
        print(f"{translator.get('cli_dry_create')} {ruta}")
        return 'dry_run'

    def reemplazar(self, ruta, viejo, nuevo):
        clave = self._clave(ruta)
        texto = self._leer(clave)
        texto = None if texto is None else reemplazar_texto(texto, viejo, nuevo)
        if texto is None:
            print(f"{translator.get('io_warn_old_not_found')} {ruta}.")
            return 'error'
        self.textos[clave] = texto
        print(f"{translator.get('cli_dry_replace')} {ruta}")
        return 'dry_run'

    def eliminar(self, ruta):
        clave = self._clave(ruta)
        adentro = [r for r in self.textos if r.startswith(clave + os.sep)]
        esta = self.textos[clave] is not None if clave in self.textos else (
            os.path.exists(clave) or any(self.textos[r] is not None for r in adentro))
        if not esta:
            print(f"{translator.get('io_warn_del_no_exist')} {ruta}")
            return 'error'
        if es_intocable(clave):
            print(f"{translator.get('io_err_del')} {ruta}: {translator.get('ops_d_intocable')}")
            return 'error'
        for r in adentro:
            del self.textos[r]
        self.textos[clave] = None
        print(f"{translator.get('cli_dry_delete')} {ruta}")
        return 'dry_run'


def procesar_supertexto(contenido, dry_run=False, auto_commit=True):
    """
    Ejecuta un supertexto en la carpeta actual e imprime el avance.
    Devuelve {'comandos', 'results', 'exports', 'formato'}.
    Es el motor común de la ventana, de la consola y del servidor MCP.
    """
    comandos = parsear_supertexto(contenido)
    if not comandos:
        print(translator.get('cli_no_cmds'))
        return {'comandos': 0, 'results': [], 'exports': [], 'formato': 'text'}

    config = _extraer_config(comandos)
    if dry_run:
        config['dry_run'] = 'true'
    dry_global = pide_simulacro(config.get('dry_run'))
    formato_global = (config.get('format') or 'text').strip().lower()
    if dry_global:
        print(translator.get('cli_dry_global'))

    print(f"{translator.get('cli_executing')} {len(comandos)} {translator.get('cli_ops')}")
    exports_a_guardar = []
    commit_manual_realizado = False
    simulacro = _Simulacro()
    hechos = {}            # comando -> rutas que cambiaron de verdad
    resultados_json = []   # contrato de salida estructurado

    for cmd in comandos:
        c_type = cmd['comando']
        ruta = cmd['ruta']
        mods = cmd.get('modificadores', {})
        lineas = cmd.get('lineas', [])
        simular = dry_global or pide_simulacro(mods.get('dry_run'))

        try:
            if cmd.get('error'):
                detalle = translator.get(cmd['error'])
                print(f"[ERROR] {c_type} {ruta or ''}: {detalle}")
                resultados_json.append({'cmd': c_type, 'path': ruta, 'status': 'error', 'error': detalle})

            elif c_type == 'CONFIG':
                continue

            elif c_type in ('CREAR', 'ELIMINAR', 'REPLACE_BLOCK'):
                if c_type == 'ELIMINAR':
                    ops.revisar_pedido(mods, lineas)
                    estado = simulacro.eliminar(ruta) if simular else eliminar_archivo(ruta)
                elif c_type == 'CREAR':
                    estado = (simulacro.crear if simular else crear_archivo)(ruta, cmd['contenido'])
                else:
                    estado = (simulacro.reemplazar if simular else replace_block)(
                        ruta, cmd['contenido_old'], cmd['contenido_new'])
                if estado is True:
                    hechos.setdefault(c_type, []).append(ruta or '')
                resultados_json.append({'cmd': c_type, 'path': ruta, 'status':
                                        {True: 'ok', False: 'error'}.get(estado, estado)})

            elif c_type in ('BATCH_MOVE', 'BATCH_RENAME', 'TRASH'):
                res = _ejecutar_destructivo(c_type, ruta, lineas, mods, config)
                print(res['contenido'])
                resultados_json.extend(res.get('results', []))
                if not res['ok']:
                    resultados_json.append({'cmd': c_type, 'path': ruta, 'status': 'error',
                                            'error': res['contenido']})

            elif c_type == 'DOWNLOAD_REPO':
                if simular:
                    print(f"{translator.get('cli_dry_repo')} {ruta}")
                    resultados_json.append({'cmd': c_type, 'path': ruta, 'status': 'dry_run'})
                else:
                    res = repos.bajar(ruta, mods.get('dest'), rama=mods.get('branch'),
                                      metodo=mods.get('method') or 'auto')
                    print(res['contenido'])
                    resultados_json.append({'cmd': c_type, 'path': res.get('ruta') or ruta,
                                            'status': 'ok' if res['ok'] else 'error'})

            elif c_type.startswith('EXPORT_'):
                print(f"{translator.get('cli_prep_export')} {c_type} ({ruta or '.'})")
                if simular:     # el resultado se muestra, pero no se escribe en exports/
                    mods = {k: v for k, v in mods.items() if k != 'output_to'}
                contenido_export = _ejecutar_export(c_type, ruta, mods, config)
                if contenido_export:
                    exports_a_guardar.append({'tipo': c_type, 'contenido': contenido_export})
                else:
                    print(f"{translator.get('cli_unknown_cmd')} {c_type}")

            elif c_type == 'GIT_COMMIT':
                if dry_global:
                    continue
                mensaje = ruta if ruta and ruta != "." else translator.get('cli_commit_default')
                run_git_commit(mensaje, silencioso=False)
                commit_manual_realizado = True

            else:
                print(f"{translator.get('cli_unknown_cmd')} {c_type}")
                resultados_json.append({'cmd': c_type, 'path': ruta, 'status': 'error',
                                        'error': 'unknown command'})

        except Exception as e_cmd:
            print(f"{translator.get('cli_fail_cmd')} {c_type} ({ruta}): {e_cmd}")
            resultados_json.append({'cmd': c_type, 'path': ruta, 'status': 'error', 'error': str(e_cmd)})

    etiquetas_resumen = {'CREAR': 'sum_created', 'ELIMINAR': 'sum_deleted', 'REPLACE_BLOCK': 'sum_replaced'}
    for tipo, archivos in hechos.items():
        print(f"[OK] {translator.get(etiquetas_resumen[tipo])} ({len(archivos)}): {'; '.join(archivos)}")

    # Auto-commit git (solo si hubo cambios reales)
    if auto_commit and hechos and not commit_manual_realizado:
        resumen = "; ".join(f"{len(rutas)} {tipo}" for tipo, rutas in hechos.items())
        try:
            run_git_commit(f"Chispita: {resumen}", silencioso=True)
        except Exception as e_git:
            print(f"{translator.get('cli_auto_commit_fail')} {e_git}")

    print(translator.get('cli_done'))
    return {'comandos': len(comandos), 'results': resultados_json,
            'exports': exports_a_guardar, 'formato': formato_global}


@click.command()
@click.argument('archivo_supertexto')
def chispita_cli(archivo_supertexto):
    """Procesa un archivo SUPER TEXTO para manipular archivos de un proyecto."""
    try:
        with open(archivo_supertexto, 'r', encoding='utf-8') as f:
            contenido = f.read()
        res = procesar_supertexto(contenido)

        # Contrato de salida JSON (opcional, global)
        if res['formato'] == 'json' and res['results']:
            exitosos = sum(1 for r in res['results'] if r.get('status') == 'ok')
            fallidos = sum(1 for r in res['results'] if r.get('status') == 'error')
            resumen_json = {
                'ok': fallidos == 0,
                'executed': len(res['results']),
                'succeeded': exitosos,
                'failed': fallidos,
                'results': res['results'],
            }
            print("\n<<<CHISPITA_JSON>>>")
            print(json.dumps(resumen_json, ensure_ascii=False, indent=2))
            print("<<<END_JSON>>>")

        if res['exports']:
            # La ventana indica dónde dejar los resultados; suelto, van junto al programa.
            temp_path = os.environ.get('CHISPITA_EXPORTS') or os.path.join(
                os.path.dirname(os.path.abspath(__file__)), "temp_exports.json")
            with open(temp_path, 'w', encoding='utf-8') as f:
                json.dump(res['exports'], f)

    except FileNotFoundError:
        print(f"{translator.get('cli_err_temp')} {archivo_supertexto}")
    except Exception as e:
        print(f"{translator.get('cli_err_unhandled')} {e}")
        import traceback
        traceback.print_exc()


def _entero(mods, clave, defecto):
    try:
        return int(str(mods.get(clave, defecto)).strip())
    except ValueError:
        return defecto


def _ejecutar_export(c_type, ruta, mods, config=None):
    """Devuelve el contenido de texto de un comando EXPORT_*."""
    base = limpiar_ruta(ruta) if ruta else "."
    if c_type == 'EXPORT_FOLDER':
        return export_folder(ruta)
    if c_type == 'EXPORT_ALL':
        return export_all(ruta if ruta else ".")
    if c_type == 'EXPORT_FILE':
        rutas = [r.strip() for r in (ruta or '').split(';') if r.strip()]
        return "\n\n".join(export_file(r) for r in rutas)
    if c_type in ('EXPORT_TREE', 'EXPORT_TREE_FOLDERS'):
        solo_carpetas = c_type == 'EXPORT_TREE_FOLDERS'
        if (mods.get('format') or '').strip().lower() == 'classic':
            return generar_arbol(base, solo_carpetas=solo_carpetas)
        return herramientas.arbol(base, depth=mods.get('depth') or None, solo=mods.get('only'),
                                  excluir=mods.get('exclude'), solo_carpetas=solo_carpetas)
    if c_type == 'EXPORT_MAP':
        return herramientas.mapa(base, solo=mods.get('only'), excluir=mods.get('exclude'),
                                 max_por_archivo=_entero(mods, 'max_per_file', 60))
    if c_type == 'EXPORT_SEARCH':
        if not mods.get('pattern'):
            return translator.get('h_falta_patron')
        return herramientas.buscar(mods['pattern'], base, solo=mods.get('only'),
                                   excluir=mods.get('exclude'),
                                   contexto=_entero(mods, 'context', 0),
                                   max_por_archivo=_entero(mods, 'max_per_file', 15),
                                   distinguir=not _es_si(mods.get('ignore_case')))
    if c_type == 'EXPORT_OVERVIEW':
        return herramientas.resumen(base)
    if c_type == 'EXPORT_INVENTORY':
        return ops.export_inventory(ruta, mods)['contenido']
    if c_type == 'EXPORT_SIZES':
        return ops.export_sizes(ruta, mods)['contenido']
    if c_type == 'EXPORT_DUPLICATES':
        return ops.export_duplicates(ruta, mods)['contenido']
    return None


def _ejecutar_destructivo(c_type, ruta, lineas, mods, config):
    ops.revisar_pedido(mods, lineas)
    if c_type == 'BATCH_MOVE':
        return ops.batch_move(ruta, lineas, mods, config)
    if c_type == 'BATCH_RENAME':
        return ops.batch_rename(ruta, mods, config)
    if c_type == 'TRASH':
        return ops.trash(ruta, lineas, mods, config)
    return {'ok': False, 'contenido': f"{translator.get('cli_unknown_cmd')} {c_type}", 'results': []}


if __name__ == "__main__":
    chispita_cli()
