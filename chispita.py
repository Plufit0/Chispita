import os
import re
import click
import sys
import json

# --- FIX CRÍTICO: Forzar salida UTF-8 en consolas Windows ---
# Esto evita el crash cuando Python intenta imprimir emojis o caracteres especiales
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
# -----------------------------------------------------------

from chispita_core.parser import COMANDOS_CONOCIDOS, parsear_supertexto
from chispita_core.deshacer import Respaldo
from chispita_core.io import (
    NoEsta, NoSePuede, SinCambio, calcular_creacion, calcular_reemplazo, codificar, crear_archivo, datos_de_creacion,
    eliminar_archivo, en_palabras, export_all, export_file, export_folder, generar_arbol, leer_con_codificacion,
    limpiar_ruta, quedo_mucho_mas_corto, replace_block, revisar_que_se_pueda_escribir, run_git_commit
)
from chispita_core import herramientas, ops, repos
from chispita_core.i18n import translator
from chispita_core.utils import de_a_uno, es_intocable, motivo_prohibido, pide_simulacro

# Comandos declarativos nuevos que devuelven contenido para copiar/guardar.
COMANDOS_EXPORT = ('EXPORT_ALL', 'EXPORT_FOLDER', 'EXPORT_FILE', 'EXPORT_TREE',
                   'EXPORT_TREE_FOLDERS', 'EXPORT_INVENTORY', 'EXPORT_SIZES',
                   'EXPORT_DUPLICATES', 'EXPORT_MAP', 'EXPORT_SEARCH', 'EXPORT_OVERVIEW')

EDICIONES = ('CREAR', 'ELIMINAR', 'REPLACE_BLOCK')
LOTES = ('BATCH_MOVE', 'BATCH_RENAME', 'TRASH')
DAN_CONTENIDO = ('EXPORT_ALL', 'EXPORT_FOLDER', 'EXPORT_FILE')
DE_MENTIRA = {'CREAR': 'cli_dry_create', 'ELIMINAR': 'cli_dry_delete', 'REPLACE_BLOCK': 'cli_dry_replace'}
RESUMEN = {'CREAR': 'sum_created', 'ELIMINAR': 'sum_deleted', 'REPLACE_BLOCK': 'sum_replaced'}

CAMBIAN = EDICIONES + LOTES + ('DOWNLOAD_REPO', 'GIT_COMMIT')

# Con qué termina chispita.py: la ventana lo usa para no dar por bueno un proceso que se cortó (eso da cualquier otro).
SALIO_BIEN, SALIO_MAL = 0, 3

_SI = ('true', '1', 'yes', 'si', 'sí', 'on')


def _es_si(valor):
    return str(valor if valor is not None else '').strip().lower() in _SI


def _extraer_config(comandos):
    """Los modificadores de todos los ---CONFIG---, para saber desde el principio si es un ensayo y el formato."""
    config = {}
    for cmd in comandos:
        if cmd['comando'] == 'CONFIG':
            config.update(cmd.get('modificadores', {}))
    return config


def _se_contradicen(comandos):
    """Un CONFIG que pide ensayo y otro que no: no se sabe qué va de verdad."""
    pedidos = {pide_simulacro(c['modificadores']['dry_run']) for c in comandos
               if c['comando'] == 'CONFIG' and 'dry_run' in c.get('modificadores', {})}
    return len(pedidos) > 1


def _tapa(carpeta, ruta):
    """Si 'ruta' es esa carpeta o está adentro."""
    return ruta == carpeta or ruta.startswith(carpeta + os.sep)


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
        self.no_movidos = []    # lo que había que mover y no se va a mover: borrarlo sería perderlo
        self.editados = set()   # lo que escribe o borra una edición, para comprobar al final que quedó así
        self.cortos = {}        # ruta -> (renglones antes, renglones ahora)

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
        self._revisar_camino(clave)
        datos_de_creacion(ruta, contenido, anterior)
        final = calcular_creacion(contenido, ruta, anterior and anterior[0])
        original = anterior and anterior[0]
        if original is None and os.path.isfile(clave):
            try:                    # lo borra un paso anterior y se crea de nuevo: tampoco vale mandarlo por la mitad
                original = leer_con_codificacion(clave)[0]
                calcular_creacion(contenido, ruta, original)
            except (OSError, NoSePuede) as e:
                if isinstance(e, NoSePuede) and original is not None:
                    raise
        corto = original and quedo_mucho_mas_corto(final, original)
        self.cortos.pop(ruta, None)
        if corto:
            self.cortos[ruta] = corto
        self.textos[clave] = final, anterior[1] if anterior and _entra(final, anterior[1]) else 'utf-8'
        self.editados.add(clave)

    def _revisar_camino(self, clave):
        """Que ninguna de las carpetas de esa ruta sea en realidad un archivo, ni al revés."""
        if any(t is not None and r != clave and _tapa(clave, r) for r, t in self.textos.items()):
            raise NoSePuede(translator.get('io_es_carpeta'))
        carpeta = os.path.dirname(clave)
        while carpeta != os.path.dirname(carpeta):
            if self.textos.get(carpeta) or carpeta not in self.textos and os.path.isfile(self._en_disco(carpeta)):
                raise NoSePuede(translator.get('io_archivo_en_el_medio'))
            carpeta = os.path.dirname(carpeta)

    def reemplazar(self, ruta, viejo, nuevo):
        if not ruta:
            raise NoSePuede(translator.get('io_sin_ruta'))
        clave = self._clave(ruta)
        texto, codificacion = self._leer(clave)
        final = calcular_reemplazo(texto, viejo, nuevo, ruta, antes=self.antes.get(clave, (None,))[0])
        codificar(final, codificacion)
        self.textos[clave] = final, codificacion
        self.editados.add(clave)

    def eliminar(self, ruta):
        clave = self._clave(ruta)
        adentro = [r for r in self.textos if r.startswith(clave + os.sep)]
        esta = self._estado(clave)
        if not esta and not any(self.textos[r] is not None for r in adentro) and (
                esta is False or not os.path.lexists(self._en_disco(clave))):
            raise NoEsta(translator.get('io_no_existe'))
        if es_intocable(clave):
            raise NoSePuede(translator.get('ops_d_intocable'))
        self.revisar_borrado(clave)
        for r in adentro:
            del self.textos[r]
            self.editados.discard(r)
        self.textos[clave] = None
        self.editados.add(clave)

    def revisar_borrado(self, clave):
        """Frena si se va a llevar algo que había que salvar: lo que no se pudo mover, o lo que esta misma respuesta puso."""
        for r in self.no_movidos:
            if _tapa(clave, r):
                raise NoSePuede(translator.get('cli_no_se_movio').format(ruta=os.path.basename(r)))
        for r in [*self.movidos, *(r for r, t in self.textos.items() if t is not None)]:
            if r != clave and _tapa(clave, r) and self._estado(r) is not False:
                raise NoSePuede(translator.get('cli_borra_lo_nuevo').format(ruta=os.path.basename(r)))

    def existencias(self):
        return {clave: texto is not None for clave, texto in self.textos.items()}

    def lote(self, resultados):
        """Lo que dejaría un BATCH_* o un TRASH."""
        for r in resultados:
            de = self._clave(r.get('source') or r['path'])
            if r.get('status') != 'ok':
                if r.get('source'):
                    self.no_movidos.append(de)
                continue
            if not r.get('dest'):
                self.revisar_borrado(de)
            if r.get('dest'):
                a = self._clave(r['dest'])
                self.movidos[a] = de
                self.textos[a] = self.textos.pop(de, None)
                if self.textos[a] is None:
                    del self.textos[a]
                elif de in self.editados:
                    self.editados.add(a)
            self.editados.discard(de)
            self.textos[de] = None

    def comprobar(self):
        """Lo que no quedó en el disco como se había calculado: [ruta]. Es la última palabra antes de decir que salió bien."""
        mal = []
        for clave in self.editados:
            esperado = self.textos.get(clave)
            try:
                if esperado is None:
                    bien = not os.path.lexists(clave)
                else:
                    with open(clave, 'rb') as f:
                        bien = f.read() == esperado[0].encode(esperado[1])
            except OSError:
                bien = False
            if not bien:
                mal.append(os.path.relpath(clave).replace('\\', '/'))
        return sorted(mal)


def _entra(texto, codificacion):
    try:
        texto.encode(codificacion)
        return True
    except UnicodeEncodeError:
        return False


def _planear(comandos, config, simular_todo):
    """
    Prueba todos los cambios sin tocar nada. Devuelve ({posición: excepción}, trabado, simulacro). Está trabado si hay
    algo que no se puede hacer o no se entiende: en ese caso no se hace ninguno, porque un proyecto cambiado a medias es
    peor que sin cambiar.
    """
    simulacro, fallas, trabado, descarga = _Simulacro(), {}, False, False
    config, contradiccion = {k: v for k, v in config.items() if k == 'dry_run'}, _se_contradicen(comandos)
    for n, cmd in enumerate(comandos):
        tipo, ruta, mods = cmd['comando'], cmd['ruta'], cmd.get('modificadores', {})
        aparte = pide_simulacro(mods.get('dry_run')) and not simular_todo      # este solo se muestra: no cuenta
        guardado = (dict(simulacro.textos), dict(simulacro.movidos), set(simulacro.editados)) if aparte else None
        try:
            if cmd.get('error'):
                raise NoSePuede(translator.get(cmd['error']))
            if tipo in COMANDOS_CONOCIDOS and tipo not in ('CREAR', 'REPLACE_BLOCK'):
                ops.revisar_pedido(tipo, ruta, mods, cmd.get('lineas', []))
            if tipo == 'CONFIG':
                if contradiccion or ruta not in (None, '.'):
                    raise NoSePuede(translator.get('cli_config_raro'))
                config.update(mods)
            if tipo in EDICIONES:
                prohibido = ruta and motivo_prohibido(limpiar_ruta(ruta))
                if prohibido:
                    raise NoSePuede(translator.get(prohibido))
                if tipo == 'CREAR':
                    simulacro.crear(ruta, cmd['contenido'])
                elif tipo == 'REPLACE_BLOCK':
                    simulacro.reemplazar(ruta, cmd['contenido_old'], cmd['contenido_new'])
                else:
                    simulacro.eliminar(ruta)
            elif tipo in LOTES:
                if tipo == 'TRASH' and not ops._HAY_SEND2TRASH and not aparte and not simular_todo:
                    raise NoSePuede(translator.get('ops_d_no_s2t'))
                res = _ejecutar_destructivo(tipo, ruta, cmd.get('lineas', []), mods,
                                            dict(config, dry_run='true', _simulado=simulacro.existencias()))
                if not res['ok']:
                    raise NoSePuede(sin_marca(res['contenido']))
                simulacro.lote(res['results'])
                if aparte and tipo != 'TRASH':      # se ensaya y no se mueve: borrar después el original sería perderlo
                    simulacro.no_movidos += [simulacro._clave(r['source']) for r in res['results'] if r.get('source')]
            elif tipo == 'DOWNLOAD_REPO':
                repos.revisar(ruta, mods.get('dest'), mods.get('branch'), mods.get('method'))
                descarga = True
            elif tipo not in ('CONFIG', 'GIT_COMMIT') and not tipo.startswith('EXPORT_'):
                raise NoSePuede(translator.get('cli_no_es_comando'))
        except Exception as e:
            if isinstance(e, NoEsta) and descarga and not simular_todo:
                continue                # puede estar en lo que se baja recién
            fallas[n] = e
            # Borrar lo que ya no está, o cambiar algo por lo mismo, no frena nada: ya está como se quería
            if cmd.get('error') == 'cli_mal_escrito' or not isinstance(e, SinCambio) and not aparte and not (
                    tipo == 'ELIMINAR' and isinstance(e, NoEsta)) and not tipo.startswith('EXPORT_'):
                trabado = True
        if aparte:
            simulacro.textos, simulacro.movidos, simulacro.editados = guardado
    return fallas, trabado and not simular_todo, simulacro


def sin_marca(texto):
    """El texto sin el "[ERROR]" del principio, para ponerlo adentro de otro."""
    return re.sub(r'^\s*\[[^\]\s]+\]\s*', '', texto)


def procesar_supertexto(contenido, dry_run=False, auto_commit=True):
    """
    Ejecuta un supertexto en la carpeta actual e imprime el avance.
    Devuelve {'comandos', 'results', 'exports', 'formato', 'trabado', 'informe', 'ensayo', 'avisos',
    'quedo_hecho', 'bien'}.
    Es el motor común de la ventana, de la consola y del servidor MCP.

    Los cambios en archivos (CREAR, REPLACE_BLOCK, ELIMINAR) van todos o ninguno: primero se
    prueban en memoria y, si igual algo falla al escribir, se vuelve atrás. Lo que no se entiende frena todo.
    'bien' es la única señal de que se hizo todo lo pedido: quien informe un éxito la tiene que mirar.
    """
    comandos = parsear_supertexto(contenido)
    if not comandos:
        print(translator.get('cli_no_cmds'))
        return {'comandos': 0, 'results': [], 'exports': [], 'formato': 'text', 'trabado': False, 'informe': '',
                'ensayo': '', 'avisos': [], 'quedo_hecho': [], 'bien': False}

    config = _extraer_config(comandos)
    if dry_run:
        config['dry_run'] = 'true'
    simular_todo = pide_simulacro(config.get('dry_run'))
    if simular_todo or not any(c['comando'] in CAMBIAN and not c.get('error') for c in comandos):
        return _procesar(comandos, config, simular_todo, auto_commit)
    with de_a_uno() as me_toca:
        return _procesar(comandos, config, simular_todo, auto_commit, ocupado=not me_toca)


def _procesar(comandos, config, dry_global, auto_commit, ocupado=False):
    formato_global = (config.get('format') or 'text').strip().lower()
    if dry_global:
        print(translator.get('cli_dry_global'))

    print(f"{translator.get('cli_executing')} {len(comandos)} {translator.get('cli_ops')}")
    exports_a_guardar = []
    con_nombre = sin_guardar = False    # si un GIT_COMMIT guardó una versión, y si después hubo más cambios
    hechos = {}            # comando -> rutas que cambiaron de verdad
    resultados_json = []   # contrato de salida estructurado
    ensayo, avisos = [], []
    fallas, trabado, simulacro = _planear(comandos, config, dry_global)
    if ocupado:
        trabado = True
    respaldo = Respaldo('.')
    config = {k: v for k, v in config.items() if k == 'dry_run'}
    config['_respaldo'] = respaldo
    no_volvio = None
    no_movidos = []

    def anotar(cmd, estado, detalle=None):
        fila = {'cmd': cmd['comando'], 'path': cmd['ruta'], 'status': estado}
        if detalle:
            fila['error'] = detalle
        resultados_json.append(fila)

    def informar(cmd, e):
        detalle = en_palabras(e)
        aviso = 'WARN' if isinstance(e, SinCambio) or isinstance(e, NoEsta) and cmd['comando'] == 'ELIMINAR' else 'ERROR'
        print(f"[{aviso}] {cmd['comando']} {cmd['ruta'] or ''}: {sin_marca(detalle)}")
        anotar(cmd, 'error', sin_marca(detalle))

    def ensayar(texto):
        print(texto)
        ensayo.append(texto)

    def frenar(cmd, e):
        """En la prueba andaba y de verdad no (un archivo que se abrió recién, el disco lleno): todo como estaba."""
        nonlocal trabado, no_volvio
        trabado, no_volvio = True, (no_volvio or []) + respaldo.volver_atras()
        hechos.clear()
        for r in resultados_json:
            if r['status'] == 'ok' and r['cmd'] in EDICIONES + ('BATCH_MOVE', 'BATCH_RENAME'):
                r['status'] = 'not_applied'
        informar(cmd, e)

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
                config.update({k: v for k, v in mods.items() if k != 'dry_run'})     # vale para lo que sigue

            elif trabado and not simular and c_type in CAMBIAN:
                anotar(cmd, 'not_applied')

            elif c_type in EDICIONES:
                if simular:
                    ensayar(f"{translator.get(DE_MENTIRA[c_type])} {ruta}")
                    anotar(cmd, 'dry_run')
                    continue
                try:
                    if c_type == 'ELIMINAR':
                        _cuidar(ruta, no_movidos)
                        eliminar_archivo(ruta, respaldo)
                    elif c_type == 'CREAR':
                        crear_archivo(ruta, cmd['contenido'], respaldo)
                    else:
                        replace_block(ruta, cmd['contenido_old'], cmd['contenido_new'], respaldo)
                except Exception as e:
                    frenar(cmd, e)
                    continue
                hechos.setdefault(c_type, []).append(ruta or '')
                sin_guardar = True
                anotar(cmd, 'ok')

            elif c_type in LOTES:
                if c_type == 'TRASH' and not simular:
                    for objetivo in _ejecutar_destructivo(c_type, ruta, lineas, mods, dict(config, dry_run='true'))['results']:
                        _cuidar(objetivo['path'], no_movidos)
                res = _ejecutar_destructivo(c_type, ruta, lineas, mods, config)
                (ensayar if simular else print)(res['contenido'])
                resultados_json.extend(res.get('results', []))
                no_movidos += [r['source'] for r in res['results'] if r.get('source') and (simular or r['status'] != 'ok')]
                if not res['ok']:
                    anotar(cmd, 'error', sin_marca(res['contenido']))

            elif c_type == 'DOWNLOAD_REPO':
                if simular:
                    ensayar(f"{translator.get('cli_dry_repo')} {ruta}")
                    anotar(cmd, 'dry_run')
                else:
                    res = repos.bajar(ruta, mods.get('dest'), rama=mods.get('branch'),
                                      metodo=mods.get('method') or 'auto')
                    print(res['contenido'])
                    if not res['ok']:
                        frenar(cmd, NoSePuede(sin_marca(res['contenido'])))     # lo que sigue puede contar con el repo
                        continue
                    respaldo.ajeno('bajado', res['ruta'])
                    resultados_json.append({'cmd': c_type, 'path': res['ruta'], 'status': 'ok'})

            elif c_type.startswith('EXPORT_'):
                print(f"{translator.get('cli_prep_export')} {c_type} ({ruta or '.'})")
                if c_type in DAN_CONTENIDO and any(motivo_prohibido(limpiar_ruta(r.strip()), windows=False) == 'io_afuera'
                                                   for r in (ruta or '').split(';') if r.strip()):
                    print(translator.get('io_ojo_afuera'))
                a_archivo = mods.get('output_to')
                if simular or trabado:     # el resultado se muestra, pero no se escribe en exports/
                    mods = {k: v for k, v in mods.items() if k != 'output_to'}
                mods, faltan = dict(mods), []
                contenido_export = _ejecutar_export(c_type, ruta, mods, config, lineas, faltan)
                if contenido_export:
                    exports_a_guardar.append({'tipo': c_type, 'contenido': contenido_export})
                for ruta_mala, e in faltan:
                    informar(dict(cmd, ruta=ruta_mala), e)
                if mods.get('_falla'):
                    informar(cmd, NoSePuede(mods['_falla']))
                elif not contenido_export and not faltan:
                    informar(cmd, NoSePuede(translator.get('h_vacio')))
                elif a_archivo and trabado and not simular:
                    anotar(cmd, 'not_applied')

            elif c_type == 'GIT_COMMIT':
                renglones = [r for r in [ruta if ruta != '.' else None, *lineas] if r]
                mensaje = '\n\n'.join([renglones[0], '\n'.join(renglones[1:])]).strip() if renglones else None
                if simular:
                    ensayar(f"{translator.get('cli_dry_commit')} {mensaje or translator.get('cli_commit_default')}")
                    continue
                res = run_git_commit(mensaje, silencioso=False)
                avisos += res['dicho'] if res['estado'] != 'error' else []
                if res['estado'] == 'error':
                    anotar(cmd, 'error', res['detalle'])
                else:
                    con_nombre, sin_guardar = True, False
                    anotar(cmd, 'ok')

        except Exception as e_cmd:
            if c_type in CAMBIAN and not simular:
                frenar(cmd, e_cmd)
            else:
                informar(cmd, e_cmd)

    if hechos and not trabado:
        # Lo que se informa es lo que hay en el disco, no lo que se mandó a escribir
        for ruta in simulacro.comprobar():
            print(f"[ERROR] {ruta}: {translator.get('cli_no_quedo')}")
            resultados_json.append({'cmd': 'CREAR', 'path': ruta, 'status': 'error', 'error': translator.get('cli_no_quedo')})
    for tipo, archivos in hechos.items():
        print(f"[OK] {translator.get(RESUMEN[tipo])} ({len(archivos)}): {'; '.join(archivos)}")
    for ruta, (antes, ahora) in simulacro.cortos.items() if hechos or ensayo else ():
        avisos.append(translator.get('io_ojo_corto').format(ruta=ruta, antes=antes, ahora=ahora))
        print(avisos[-1])

    quedo_hecho = [r.get('path') or r.get('source') for r in resultados_json if r['status'] == 'ok' and not r.get('dry_run')] if trabado else []
    if trabado:
        if ocupado:
            avisos.append(f"[ERROR] {translator.get('cli_ocupado')}")
            print(avisos[-1])
        for donde, e in no_volvio or ():
            print(f"[ERROR] {translator.get('cli_no_volvio')} {donde}: {en_palabras(e) if e else translator.get('undo_perdido')}")
        if quedo_hecho:
            print(f"[ERROR] {translator.get('cli_quedo_hecho')} {', '.join(quedo_hecho)}")
        elif not no_volvio:
            print(f"[ERROR] {translator.get('cli_nada_a_medias')}")

    # Auto-commit git (solo si hubo cambios reales)
    con_commit = False
    if auto_commit and hechos and sin_guardar:
        resumen = "; ".join(f"{len(rutas)} {tipo}" for tipo, rutas in hechos.items())
        res = run_git_commit(f"Chispita: {resumen}", silencioso=True)
        avisos += res['dicho']
        con_commit = res['estado'] == 'ok'
    if not trabado:
        try:
            respaldo.cerrar(commit=con_commit or con_nombre)
        except OSError:
            pass                # lo que hace falta para deshacer ya está anotado, paso por paso

    mal = [r for r in resultados_json if r['status'] not in ('ok', 'dry_run')]
    solo_ensayo = ensayo and not any(r['status'] == 'ok' and not r.get('dry_run') for r in resultados_json)
    print(translator.get('cli_done_mal' if trabado and not quedo_hecho and not no_volvio else 'cli_done_falta' if mal or trabado
                         else 'cli_done_ensayo' if solo_ensayo else 'cli_done'))
    if respaldo.se_puede() and not trabado and os.environ.get('CHISPITA_EXPORTS'):
        print(translator.get('log_se_puede_deshacer'))
    return {'comandos': len(comandos), 'results': resultados_json, 'exports': exports_a_guardar,
            'formato': formato_global, 'trabado': trabado, 'bien': not mal and not trabado, 'avisos': avisos,
            'quedo_hecho': [*quedo_hecho, *(donde for donde, _ in no_volvio or ())],
            'ensayo': '\n'.join([translator.get('inf_ensayo'), '', *ensayo]) if ensayo else '',
            'informe': _informe(resultados_json, trabado, quedo_hecho or no_volvio)}


def _cuidar(ruta, no_movidos):
    """Frena antes de borrar algo que tenía que haberse movido y sigue ahí."""
    carpeta = os.path.normcase(os.path.abspath(limpiar_ruta(ruta)))
    for r in no_movidos:
        if _tapa(carpeta, os.path.normcase(os.path.abspath(r))):
            raise NoSePuede(translator.get('cli_no_se_movio').format(ruta=os.path.basename(r)))


def _informe(filas, trabado, algo_quedo):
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
    partes += ['', translator.get('inf_pedido_lo_que_falta' if not trabado else 'inf_pedido_revisar' if algo_quedo else 'inf_pedido_todo')]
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
            exitosos = sum(1 for r in res['results'] if r.get('status') == 'ok' and not r.get('dry_run'))
            resumen_json = {
                'ok': res['bien'],
                'executed': len(res['results']),
                'succeeded': exitosos,
                'failed': sum(1 for r in res['results'] if r.get('status') in ('error', 'skip', 'not_applied')),
                'results': res['results'],
            }
            print("\n<<<CHISPITA_JSON>>>")
            print(json.dumps(resumen_json, ensure_ascii=False, indent=2))
            print("<<<END_JSON>>>")

        if os.environ.get('CHISPITA_EXPORTS'):
            # Con la ventana, "Copiar resultado" deja listo lo que hay que contarle a la IA
            if res['ensayo']:
                res['exports'].append({'tipo': 'EXPORT_ENSAYO', 'contenido': res['ensayo']})
            if res['informe']:
                res['exports'].append({'tipo': 'EXPORT_PROBLEMAS', 'contenido': res['informe']})
        if res['exports']:
            _dejar_resultados(res['exports'])
        sys.stdout.flush()
    except FileNotFoundError:
        print(f"{translator.get('cli_err_temp')} {archivo_supertexto}")
        sys.exit(1)
    except Exception as e:
        print(f"{translator.get('cli_err_unhandled')} {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    sys.exit(SALIO_BIEN if res['bien'] else SALIO_MAL)


def _dejar_resultados(exports):
    """La ventana indica dónde dejar los resultados; suelto, van junto al programa."""
    lugares = [os.environ.get('CHISPITA_EXPORTS')]
    if not lugares[0]:
        import tempfile
        lugares = [os.path.join(c, "temp_exports.json") for c in (os.path.dirname(os.path.abspath(__file__)), tempfile.gettempdir())]
    for lugar in lugares:
        try:
            with open(lugar, 'w', encoding='utf-8') as f:
                json.dump(exports, f)
            return
        except OSError:
            if lugar == lugares[-1]:
                raise


def _entero(mods, clave, defecto):
    try:
        return int(str(mods.get(clave, defecto)).strip())
    except ValueError:
        return defecto


def _ejecutar_export(c_type, ruta, mods, config=None, lineas=(), faltan=None):
    """
    El contenido de texto de un comando EXPORT_*. Lo que no se puede leer es una excepción, no un resultado; con varios
    archivos, van los que están y los otros se anotan en 'faltan'.
    """
    base = limpiar_ruta(ruta) if ruta else "."
    if c_type == 'EXPORT_FOLDER':
        return export_folder(ruta)
    if c_type == 'EXPORT_ALL':
        return export_all(ruta if ruta else ".")
    if c_type == 'EXPORT_FILE':
        partes = []
        for r in [r.strip() for r in ';'.join([ruta or '', *lineas]).split(';') if r.strip()]:
            try:
                partes.append(export_file(r))
            except Exception as e:
                if faltan is None:
                    raise
                faltan.append((r, e))
        return "\n\n".join(partes)
    if not os.path.exists(base):
        raise NoEsta(translator.get('io_no_existe'))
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
            raise NoSePuede(sin_marca(translator.get('h_falta_patron')))
        return herramientas.buscar(mods['pattern'], base, solo=mods.get('only'),
                                   excluir=mods.get('exclude'),
                                   contexto=_entero(mods, 'context', 0),
                                   max_por_archivo=_entero(mods, 'max_per_file', 15),
                                   distinguir=not _es_si(mods.get('ignore_case')))
    if c_type == 'EXPORT_OVERVIEW':
        return herramientas.resumen(base)
    if c_type == 'EXPORT_INVENTORY':
        return ops.export_inventory(base, mods)['contenido']
    if c_type == 'EXPORT_SIZES':
        return ops.export_sizes(base, mods)['contenido']
    if c_type == 'EXPORT_DUPLICATES':
        return ops.export_duplicates(base, mods)['contenido']
    return None


def _ejecutar_destructivo(c_type, ruta, lineas, mods, config):
    ops.revisar_pedido(c_type, ruta, mods, lineas)
    if c_type == 'BATCH_MOVE':
        return ops.batch_move(ruta, lineas, mods, config)
    if c_type == 'BATCH_RENAME':
        return ops.batch_rename(ruta, mods, config)
    if c_type == 'TRASH':
        return ops.trash(ruta, lineas, mods, config)
    return {'ok': False, 'contenido': f"{translator.get('cli_unknown_cmd')} {c_type}", 'results': []}


if __name__ == "__main__":
    chispita_cli()
