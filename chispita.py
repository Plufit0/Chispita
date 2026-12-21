import os
import click
import sys
import io
import json

# --- FIX CRÍTICO: Forzar salida UTF-8 en consolas Windows ---
# Esto evita el crash cuando Python intenta imprimir emojis o caracteres especiales
if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        # Fallback para versiones antiguas de Python
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
# -----------------------------------------------------------

from datetime import datetime
from chispita_core.parser import parsear_supertexto
from chispita_core.io import (
    crear_archivo, eliminar_archivo, replace_block, limpiar_ruta, leer_con_saltos,
    export_file, export_folder, export_all, run_git_commit, generar_arbol
)
from chispita_core import herramientas, ops, repos
from chispita_core.i18n import translator

# Comandos que modifican el disco (para auto-commit git y para el log).
COMANDOS_MODIFICADORES = ['CREAR', 'ELIMINAR', 'REPLACE_BLOCK']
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


def _simular_edicion(c_type, ruta, cmd):
    """En simulacro no se escribe: solo se informa (y se verifica el bloque OLD)."""
    if c_type == 'CREAR':
        print(f"{translator.get('cli_dry_create')} {ruta}")
        return 'dry_run'
    destino = limpiar_ruta(ruta)
    try:
        encontrado = cmd['contenido_old'] in leer_con_saltos(destino)[0]
    except (OSError, UnicodeDecodeError):
        encontrado = False
    if encontrado:
        print(f"{translator.get('cli_dry_replace')} {ruta}")
        return 'dry_run'
    print(f"{translator.get('io_warn_old_not_found')} {ruta}.")
    return 'error'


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
    dry_global = _es_si(config.get('dry_run'))
    formato_global = (config.get('format') or 'text').strip().lower()
    if dry_global:
        print(translator.get('cli_dry_global'))

    print(f"{translator.get('cli_executing')} {len(comandos)} {translator.get('cli_ops')}")
    exports_a_guardar = []
    commit_manual_realizado = False
    contador_comandos = {}
    resumen_exitos = {}
    resultados_json = []   # contrato de salida estructurado

    for cmd in comandos:
        c_type = cmd['comando']
        ruta = cmd['ruta']
        mods = cmd.get('modificadores', {})
        lineas = cmd.get('lineas', [])
        contador_comandos[c_type] = contador_comandos.get(c_type, 0) + 1

        try:
            tipo_resumen = None

            if c_type == 'CONFIG':
                continue

            elif c_type in ('CREAR', 'REPLACE_BLOCK') and dry_global:
                estado = _simular_edicion(c_type, ruta, cmd)
                resultados_json.append({'cmd': c_type, 'path': ruta, 'status': estado})

            elif c_type == 'CREAR':
                ok = crear_archivo(ruta, cmd['contenido'])
                tipo_resumen = 'CREADO' if ok else None
                resultados_json.append({'cmd': 'CREAR', 'path': ruta,
                                        'status': 'ok' if ok else 'error'})

            elif c_type == 'ELIMINAR':
                if dry_global or _es_si(mods.get('dry_run')):
                    print(f"{translator.get('cli_dry_delete')} {ruta}")
                    resultados_json.append({'cmd': 'ELIMINAR', 'path': ruta, 'status': 'dry_run'})
                else:
                    ok = eliminar_archivo(ruta)
                    tipo_resumen = 'ELIMINADO' if ok else None
                    resultados_json.append({'cmd': 'ELIMINAR', 'path': ruta,
                                            'status': 'ok' if ok else 'error'})

            elif c_type == 'REPLACE_BLOCK':
                ok = replace_block(ruta, cmd['contenido_old'], cmd['contenido_new'])
                tipo_resumen = 'REEMPLAZADO' if ok else None
                resultados_json.append({'cmd': 'REPLACE_BLOCK', 'path': ruta,
                                        'status': 'ok' if ok else 'error'})

            elif c_type in ('BATCH_MOVE', 'BATCH_RENAME', 'TRASH'):
                res = _ejecutar_destructivo(c_type, ruta, lineas, mods, config)
                print(res['contenido'])
                resultados_json.extend(res.get('results', []))
                if not res['ok']:
                    resultados_json.append({'cmd': c_type, 'path': ruta, 'status': 'error',
                                            'error': res['contenido']})

            elif c_type == 'DOWNLOAD_REPO':
                if dry_global or _es_si(mods.get('dry_run')):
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

            if tipo_resumen:
                resumen_exitos.setdefault(tipo_resumen, []).append(ruta)

        except Exception as e_cmd:
            print(f"{translator.get('cli_fail_cmd')} {c_type} ({ruta}): {e_cmd}")
            resultados_json.append({'cmd': c_type, 'path': ruta, 'status': 'error', 'error': str(e_cmd)})

    etiquetas_resumen = {'CREADO': translator.get('sum_created'),
                         'ELIMINADO': translator.get('sum_deleted'),
                         'REEMPLAZADO': translator.get('sum_replaced')}
    for tipo, archivos in resumen_exitos.items():
        print(f"[OK] {etiquetas_resumen[tipo]} ({len(archivos)}): "
              f"{'; '.join(a for a in archivos if a)}")

    # Auto-commit git (solo si hubo cambios reales y no es dry run)
    comandos_ejecutados = [c for c in COMANDOS_MODIFICADORES if c in contador_comandos]
    if auto_commit and not dry_global and not commit_manual_realizado and comandos_ejecutados:
        resumen = "; ".join([f"{v} {k}" for k, v in contador_comandos.items()
                             if k in COMANDOS_MODIFICADORES])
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
    if c_type == 'BATCH_MOVE':
        return ops.batch_move(ruta, lineas, mods, config)
    if c_type == 'BATCH_RENAME':
        return ops.batch_rename(ruta, mods, config)
    if c_type == 'TRASH':
        return ops.trash(ruta, lineas, mods, config)
    return {'ok': False, 'contenido': f"{translator.get('cli_unknown_cmd')} {c_type}", 'results': []}


if __name__ == "__main__":
    chispita_cli()
