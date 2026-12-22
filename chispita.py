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
from chispita_core.deshacer import Respaldo
from chispita_core.io import (
    NoEsta, NoSePuede, calcular_creacion, calcular_reemplazo, codificar, crear_archivo, datos_de_creacion,
    eliminar_archivo, en_palabras, export_all, export_file, export_folder, generar_arbol, leer_con_codificacion,
    limpiar_ruta, replace_block, revisar_que_se_pueda_escribir, run_git_commit
)
from chispita_core import herramientas, ops, repos
from chispita_core.i18n import translator
from chispita_core.utils import es_intocable, motivo_prohibido, pide_simulacro

# Comandos declarativos nuevos que devuelven contenido para copiar/guardar.
COMANDOS_EXPORT = ('EXPORT_ALL', 'EXPORT_FOLDER', 'EXPORT_FILE', 'EXPORT_TREE',
                   'EXPORT_TREE_FOLDERS', 'EXPORT_INVENTORY', 'EXPORT_SIZES',
                   'EXPORT_DUPLICATES', 'EXPORT_MAP', 'EXPORT_SEARCH', 'EXPORT_OVERVIEW')

EDICIONES = ('CREAR', 'ELIMINAR', 'REPLACE_BLOCK')
LOTES = ('BATCH_MOVE', 'BATCH_RENAME', 'TRASH')
DAN_CONTENIDO = ('EXPORT_ALL', 'EXPORT_FOLDER', 'EXPORT_FILE')
DE_MENTIRA = {'CREAR': 'cli_dry_create', 'ELIMINAR': 'cli_dry_delete', 'REPLACE_BLOCK': 'cli_dry_replace'}
RESUMEN = {'CREAR': 'sum_created', 'ELIMINAR': 'sum_deleted', 'REPLACE_BLOCK': 'sum_replaced'}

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
    Hace los cambios de mentira, en memoria y en orden: así se sabe si TODA la
    respuesta se puede aplicar antes de tocar el primer archivo. Cuenta con los pasos
    anteriores (crear un archivo y después cambiarlo tiene que dar bien).
    """
    def __init__(self):
        self.textos = {}    # ruta completa -> (texto, codificación) que tendría, o None si ya no estaría
        self.antes = {}     # lo que hay en el disco, para reconocer dos cambios que se pisan
        self.movidos = {}   # destino -> origen, de lo que movería un BATCH_*

    def _clave(self, ruta):
        return os.path.normcase(os.path.abspath(limpiar_ruta(ruta)))

    def _estado(self, clave):
        """True/False si estaría o no por algún paso anterior; None si nadie la tocó."""
        if clave in self.textos:
            return self.textos[clave] is not None
        carpeta = os.path.dirname(clave)
        while carpeta != os.path.dirname(carpeta):
            if carpeta in self.textos and self.textos[carpeta] is None:
                return False
            carpeta = os.path.dirname(carpeta)
        return None

    def _en_disco(self, clave):
        """Dónde está hoy lo que después de mover estaría en 'clave'."""
        for destino, origen in reversed(self.movidos.items()):
            if clave == destino or clave.startswith(destino + os.sep):
                clave = origen + clave[len(destino):]
        return clave

    def _leer(self, clave):
        if self.textos.get(clave):
            return self.textos[clave]
        real = self._en_disco(clave)
        if self._estado(clave) is False or not os.path.exists(real):
            raise NoEsta(translator.get('io_no_existe'))
        revisar_que_se_pueda_escribir(real)
        leido = self.antes[clave] = leer_con_codificacion(real)
        return leido

    def crear(self, ruta, contenido):
        if not ruta or ruta.endswith(('/', '\\')):
            raise NoSePuede(translator.get('io_sin_ruta'))
        clave = self._clave(ruta)
        anterior = None
        try:
            anterior = self._leer(clave)
        except NoEsta:
            pass
        except NoSePuede:
            if os.path.isdir(clave):
                raise
        datos_de_creacion(ruta, contenido, anterior)
        codificacion = anterior[1] if anterior else 'utf-8'
        self.textos[clave] = calcular_creacion(contenido, ruta, anterior and anterior[0]), codificacion

    def reemplazar(self, ruta, viejo, nuevo):
        if not ruta:
            raise NoSePuede(translator.get('io_sin_ruta'))
        clave = self._clave(ruta)
        texto, codificacion = self._leer(clave)
        final = calcular_reemplazo(texto, viejo, nuevo, ruta, antes=self.antes.get(clave, (None,))[0])
        codificar(final, codificacion)
        self.textos[clave] = final, codificacion

    def eliminar(self, ruta):
        clave = self._clave(ruta)
        adentro = [r for r in self.textos if r.startswith(clave + os.sep)]
        esta = self._estado(clave)
        if not esta and not any(self.textos[r] is not None for r in adentro) and (
                esta is False or not os.path.lexists(self._en_disco(clave))):
            raise NoEsta(translator.get('io_no_existe'))
        if es_intocable(clave):
            raise NoSePuede(translator.get('ops_d_intocable'))
        for r in adentro:
            del self.textos[r]
        self.textos[clave] = None

    def existencias(self):
        return {clave: texto is not None for clave, texto in self.textos.items()}

    def lote(self, resultados):
        """Lo que dejaría un BATCH_* o un TRASH."""
        for r in resultados:
            if r.get('status') != 'ok':
                continue
            de = self._clave(r.get('source') or r['path'])
            if r.get('dest'):
                a = self._clave(r['dest'])
                self.movidos[a] = de
                self.textos[a] = self.textos.pop(de, None)
                if self.textos[a] is None:
                    del self.textos[a]
            self.textos[de] = None


def _planear(comandos, config, simular_todo):
    """
    Prueba todos los cambios sin tocar nada. Devuelve ({posición: excepción}, trabado). Está trabado si hay algo que
    no se puede hacer: en ese caso no se hace ninguno, porque un proyecto cambiado a medias es peor que sin cambiar.
    """
    simulacro, fallas, trabado, descarga = _Simulacro(), {}, False, False
    for n, cmd in enumerate(comandos):
        tipo, ruta, mods = cmd['comando'], cmd['ruta'], cmd.get('modificadores', {})
        aparte = pide_simulacro(mods.get('dry_run')) and not simular_todo      # este solo se muestra: no cuenta
        guardado = dict(simulacro.textos) if aparte else None
        try:
            if cmd.get('error'):
                raise NoSePuede(translator.get(cmd['error']))
            if tipo in EDICIONES:
                prohibido = ruta and motivo_prohibido(limpiar_ruta(ruta))
                if prohibido:
                    raise NoSePuede(translator.get(prohibido))
                if tipo == 'CREAR':
                    simulacro.crear(ruta, cmd['contenido'])
                elif tipo == 'REPLACE_BLOCK':
                    simulacro.reemplazar(ruta, cmd['contenido_old'], cmd['contenido_new'])
                else:
                    ops.revisar_pedido(mods, cmd.get('lineas', []))
                    simulacro.eliminar(ruta)
            elif tipo in LOTES:
                try:
                    simulacro.lote(_ejecutar_destructivo(tipo, ruta, cmd.get('lineas', []), mods,
                                                         dict(config, dry_run='true', _simulado=simulacro.existencias()))['results'])
                except Exception:
                    pass                # lo informa al ejecutarse; no depende de los demás
            elif tipo == 'DOWNLOAD_REPO':
                descarga = True
            elif tipo not in ('CONFIG', 'GIT_COMMIT') and not tipo.startswith('EXPORT_'):
                raise NoSePuede(translator.get('cli_no_es_comando'))
        except Exception as e:
            if isinstance(e, NoEsta) and descarga and not simular_todo:
                continue                # puede estar en lo que se baja recién
            fallas[n] = e
            # Borrar lo que ya no está no frena nada: el resultado es el que se quería
            if not aparte and not (tipo == 'ELIMINAR' and isinstance(e, NoEsta)) and not tipo.startswith('EXPORT_'):
                trabado = True
        if aparte:
            simulacro.textos = guardado
    return fallas, trabado and not simular_todo


def procesar_supertexto(contenido, dry_run=False, auto_commit=True):
    """
    Ejecuta un supertexto en la carpeta actual e imprime el avance.
    Devuelve {'comandos', 'results', 'exports', 'formato', 'informe'}.
    Es el motor común de la ventana, de la consola y del servidor MCP.

    Los cambios en archivos (CREAR, REPLACE_BLOCK, ELIMINAR) van todos o ninguno: primero se
    prueban en memoria y, si igual algo falla al escribir, se vuelve atrás.
    """
    comandos = parsear_supertexto(contenido)
    if not comandos:
        print(translator.get('cli_no_cmds'))
        return {'comandos': 0, 'results': [], 'exports': [], 'formato': 'text', 'trabado': False, 'informe': ''}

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
    hechos = {}            # comando -> rutas que cambiaron de verdad
    resultados_json = []   # contrato de salida estructurado
    fallas, trabado = _planear(comandos, config, dry_global)
    respaldo = Respaldo('.')
    config['_respaldo'] = respaldo
    vuelta_atras = None

    def anotar(cmd, estado, detalle=None):
        fila = {'cmd': cmd['comando'], 'path': cmd['ruta'], 'status': estado}
        if detalle:
            fila['error'] = detalle
        resultados_json.append(fila)

    def informar(cmd, e):
        detalle = en_palabras(e)
        aviso = 'WARN' if isinstance(e, NoEsta) and cmd['comando'] == 'ELIMINAR' else 'ERROR'
        print(f"[{aviso}] {cmd['comando']} {cmd['ruta'] or ''}: {detalle}")
        anotar(cmd, 'error', detalle)

    for n, cmd in enumerate(comandos):
        c_type = cmd['comando']
        ruta = cmd['ruta']
        mods = cmd.get('modificadores', {})
        lineas = cmd.get('lineas', [])
        simular = dry_global or pide_simulacro(mods.get('dry_run'))

        try:
            if n in fallas:
                informar(cmd, fallas[n])

            elif c_type == 'CONFIG':
                continue

            elif trabado and not simular and (c_type in EDICIONES + LOTES or c_type in ('DOWNLOAD_REPO', 'GIT_COMMIT')):
                anotar(cmd, 'not_applied')

            elif c_type in EDICIONES:
                if simular:
                    print(f"{translator.get(DE_MENTIRA[c_type])} {ruta}")
                    anotar(cmd, 'dry_run')
                    continue
                try:
                    if c_type == 'ELIMINAR':
                        eliminar_archivo(ruta, respaldo)
                    elif c_type == 'CREAR':
                        crear_archivo(ruta, cmd['contenido'], respaldo)
                    else:
                        replace_block(ruta, cmd['contenido_old'], cmd['contenido_new'], respaldo)
                except Exception as e:
                    # En la prueba andaba y al escribir no (un archivo que se abrió recién, el disco lleno)
                    trabado, vuelta_atras = True, respaldo.volver_atras()
                    hechos.clear()
                    for r in resultados_json:
                        if r['status'] == 'ok' and r['cmd'] in EDICIONES + ('BATCH_MOVE', 'BATCH_RENAME'):
                            r['status'] = 'not_applied'
                    informar(cmd, e)
                    continue
                hechos.setdefault(c_type, []).append(ruta or '')
                anotar(cmd, 'ok')

            elif c_type in LOTES:
                res = _ejecutar_destructivo(c_type, ruta, lineas, mods, config)
                print(res['contenido'])
                resultados_json.extend(res.get('results', []))
                if not res['ok']:
                    anotar(cmd, 'error', res['contenido'])

            elif c_type == 'DOWNLOAD_REPO':
                if simular:
                    print(f"{translator.get('cli_dry_repo')} {ruta}")
                    anotar(cmd, 'dry_run')
                else:
                    res = repos.bajar(ruta, mods.get('dest'), rama=mods.get('branch'),
                                      metodo=mods.get('method') or 'auto')
                    print(res['contenido'])
                    resultados_json.append({'cmd': c_type, 'path': res.get('ruta') or ruta,
                                            'status': 'ok' if res['ok'] else 'error',
                                            **({} if res['ok'] else {'error': res['contenido']})})

            elif c_type.startswith('EXPORT_'):
                print(f"{translator.get('cli_prep_export')} {c_type} ({ruta or '.'})")
                if c_type in DAN_CONTENIDO and any(motivo_prohibido(limpiar_ruta(r.strip()), windows=False) == 'io_afuera'
                                                   for r in (ruta or '').split(';') if r.strip()):
                    print(translator.get('io_ojo_afuera'))
                if simular:     # el resultado se muestra, pero no se escribe en exports/
                    mods = {k: v for k, v in mods.items() if k != 'output_to'}
                contenido_export = _ejecutar_export(c_type, ruta, mods, config)
                if contenido_export:
                    exports_a_guardar.append({'tipo': c_type, 'contenido': contenido_export})
                else:
                    detalle = translator.get('cli_no_es_comando') if c_type not in COMANDOS_EXPORT else translator.get('h_vacio')
                    print(f"[ERROR] {c_type}: {detalle}")
                    anotar(cmd, 'error', detalle)

            elif c_type == 'GIT_COMMIT':
                if dry_global:
                    continue
                mensaje = ruta if ruta and ruta != "." else translator.get('cli_commit_default')
                run_git_commit(mensaje, silencioso=False)
                commit_manual_realizado = True

        except Exception as e_cmd:
            print(f"{translator.get('cli_fail_cmd')} {c_type} ({ruta}): {en_palabras(e_cmd)}")
            anotar(cmd, 'error', en_palabras(e_cmd))

    for tipo, archivos in hechos.items():
        print(f"[OK] {translator.get(RESUMEN[tipo])} ({len(archivos)}): {'; '.join(archivos)}")

    if trabado:
        for donde, e in vuelta_atras or ():
            print(f"[ERROR] {translator.get('cli_no_volvio')} {donde}: {en_palabras(e)}")
        if not vuelta_atras:
            print(f"[ERROR] {translator.get('cli_nada_a_medias')}")

    # Auto-commit git (solo si hubo cambios reales)
    con_commit = auto_commit and hechos and not commit_manual_realizado
    if con_commit:
        resumen = "; ".join(f"{len(rutas)} {tipo}" for tipo, rutas in hechos.items())
        try:
            run_git_commit(f"Chispita: {resumen}", silencioso=True)
        except Exception as e_git:
            print(f"{translator.get('cli_auto_commit_fail')} {e_git}")
    if not trabado:
        try:
            respaldo.cerrar(commit=bool(con_commit or commit_manual_realizado))
        except OSError:
            pass                # lo que hace falta para deshacer ya está anotado, paso por paso

    print(translator.get('cli_done_mal' if trabado else 'cli_done'))
    if respaldo.pasos and not trabado and os.environ.get('CHISPITA_EXPORTS'):
        print(translator.get('log_se_puede_deshacer'))
    return {'comandos': len(comandos), 'results': resultados_json, 'exports': exports_a_guardar,
            'formato': formato_global, 'trabado': trabado, 'informe': _informe(resultados_json, trabado and not vuelta_atras)}


def _informe(filas, nada_cambio):
    """Lo que salió mal, listo para pegárselo a la IA. Vacío si salió todo bien."""
    malas = [r for r in filas if r.get('status') in ('error', 'skip')]
    if not malas:
        return ''
    partes = [translator.get('inf_titulo'), '']
    for r in malas[:30]:
        destino = r.get('path') or r.get('source') or ''
        partes.append(f"- {r['cmd']} {destino}: {r.get('error') or r.get('detail') or r['status']}")
    if len(malas) > 30:
        partes.append(translator.get('h_mas').format(n=len(malas) - 30))
    partes += ['', translator.get('inf_pedido_todo' if nada_cambio else 'inf_pedido_lo_que_falta')]
    return '\n'.join(partes)


@click.command()
@click.argument('archivo_supertexto')
def chispita_cli(archivo_supertexto):
    """Procesa un archivo SUPER TEXTO para manipular archivos de un proyecto."""
    try:
        with open(archivo_supertexto, 'r', encoding='utf-8-sig') as f:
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

        if res['informe'] and os.environ.get('CHISPITA_EXPORTS'):
            # Con la ventana, "Copiar resultado" deja listo lo que hay que contarle a la IA
            res['exports'].append({'tipo': 'EXPORT_PROBLEMAS', 'contenido': res['informe']})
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
