"""
chispita_core/ops.py  (v2.0)
============================
Operaciones de ordenamiento de sistema de archivos e inventario.

Este módulo agrega a Chispita el dominio "ordenar la PC" sin perder su rol
original de manipular proyectos de código. Todas las operaciones destructivas
soportan dry_run, tope max_affected y quedan registradas en el log persistente
(~/.chispita/chispita.log).

Diseño:
- iter_files() centraliza el recorrido con TODOS los filtros (exclude, only,
  depth, tamaño, fecha, ocultos, junctions). El resto de las operaciones lo
  reutilizan para ser consistentes.
- Cada operación retorna un dict homogéneo:
    {'ok': bool, 'contenido': str, 'results': [ ... ], 'affected': int,
     'blocked': bool}
  'contenido' es lo que se muestra/copia; 'results' alimenta la salida JSON.
"""

import os
import re
import csv
import io
import time
import fnmatch
import hashlib
import shutil
from datetime import datetime
from chispita_core.i18n import translator
from chispita_core.utils import es_de_git, es_intocable, pide_simulacro


def _t(clave, **kw):
    """Traduce y formatea un texto de resultado (idioma según CHISPITA_LANG)."""
    txt = translator.get(clave)
    return txt.format(**kw) if kw else txt


# --- Papelera de reciclaje (opcional, con fallback) ---
try:
    from send2trash import send2trash
    _HAY_SEND2TRASH = True
except Exception:
    _HAY_SEND2TRASH = False

# Tope de seguridad por defecto para operaciones destructivas en masa.
MAX_AFFECTED_DEFAULT = 100

# Carpetas que nunca conviene recorrer al inventariar (ruido / bucles).
IGNORAR_SIEMPRE = {'.git', '.godot', '__pycache__'}


# ==========================================================================
#  PARSEO DE UNIDADES
# ==========================================================================
def parse_size(texto):
    """'50MB' -> bytes. Unidades: B, KB, MB, GB, TB. Devuelve None si no aplica."""
    if texto is None:
        return None
    texto = str(texto).strip().upper().replace(' ', '')
    m = re.match(r'^(\d+(?:\.\d+)?)(B|KB|MB|GB|TB)?$', texto)
    if not m:
        return None
    valor = float(m.group(1))
    unidad = m.group(2) or 'B'
    factor = {'B': 1, 'KB': 1024, 'MB': 1024**2, 'GB': 1024**3, 'TB': 1024**4}[unidad]
    return int(valor * factor)


def parse_age(texto):
    """'6m' -> segundos. Unidades: d(día), w(semana), m(mes=30d), y(año=365d)."""
    if texto is None:
        return None
    texto = str(texto).strip().lower().replace(' ', '')
    m = re.match(r'^(\d+(?:\.\d+)?)([dwmy])$', texto)
    if not m:
        return None
    valor = float(m.group(1))
    unidad = m.group(2)
    factor = {'d': 86400, 'w': 604800, 'm': 2592000, 'y': 31536000}[unidad]
    return valor * factor


def human_size(n):
    """1536 -> '1.5 KB'."""
    n = float(n)
    for unidad in ['B', 'KB', 'MB', 'GB', 'TB']:
        if n < 1024 or unidad == 'TB':
            return f"{n:.1f} {unidad}" if unidad != 'B' else f"{int(n)} B"
        n /= 1024


def corto(n):
    """Tamaño sin espacio, para salidas compactas: 1536 -> '1.5K'."""
    n = float(n)
    for unidad in ['B', 'K', 'M', 'G', 'T']:
        if n < 1024 or unidad == 'T':
            return f"{int(n)}B" if unidad == 'B' else f"{n:.1f}".rstrip('0').rstrip('.') + unidad
        n /= 1024


def _relativa(ruta, raiz):
    """Ruta relativa a 'raiz' con '/', para no repetir la raíz en cada línea."""
    ruta, raiz = ruta.replace('\\', '/'), raiz.replace('\\', '/').rstrip('/')
    if ruta == raiz:
        return './'
    return ruta[len(raiz) + 1:] if ruta.startswith(raiz + '/') else ruta


def _resolver(ruta, base):
    """Ruta absoluta; si es relativa y hay 'base:', se toma desde esa base."""
    return os.path.abspath(os.path.join(base, ruta) if base else ruta)


def _bool_mod(mods, clave, default=False):
    v = str(mods.get(clave, '')).strip().lower()
    if v in ('true', '1', 'yes', 'si', 'sí'):
        return True
    if v in ('false', '0', 'no', ''):
        return default if v == '' else False
    return default


def _lista_mod(mods, clave):
    """'*.tmp, node_modules' -> ['*.tmp', 'node_modules']."""
    v = mods.get(clave)
    if not v:
        return []
    return [p.strip() for p in v.split(',') if p.strip()]


# ==========================================================================
#  RECORRIDO CON FILTROS
# ==========================================================================
def _medida(mods, clave, convertir):
    """Un filtro que no se entiende frena todo: ignorarlo hacía entrar también lo que había que dejar afuera."""
    valor = mods.get(clave)
    medida = convertir(valor)
    if medida is None and valor is not None:
        raise ValueError(_t('ops_filtro_malo', que=clave, valor=valor))
    return medida


def _numero(mods, clave, defecto=None):
    valor = mods.get(clave)
    if valor in (None, ''):
        return defecto
    return _medida(mods, clave, lambda v: int(v) if re.fullmatch(r'\s*\d+\s*', str(v)) else None)


def revisar_pedido(mods, lineas=()):
    """
    Antes de mover o borrar: frena si hay un modificador que no existe o que vino
    vacío ('older_then: 6m', 'only:'). Pasarlo por alto haría más de lo pedido.
    """
    for clave in ('only', 'exclude', 'depth'):
        if clave in mods and not mods[clave].strip():
            raise ValueError(_t('ops_filtro_malo', que=clave, valor=''))
    for linea in lineas:
        m = re.match(r'([A-Za-z_][\w-]+)\s*:(\s|$)', linea)
        if m and '->' not in linea and not os.path.lexists(linea):
            raise ValueError(_t('ops_mod_desconocido', que=m.group(1)))


def _coincide_alguno(nombre, patrones):
    return any(fnmatch.fnmatch(nombre, p) or nombre == p for p in patrones)


def _timestamp(stat, campo):
    if campo == 'atime':
        return stat.st_atime
    if campo == 'ctime':
        return stat.st_ctime
    return stat.st_mtime


def iter_files(base, mods):
    """
    Genera (ruta_completa, os.stat_result) para cada archivo bajo 'base'
    que pasa todos los filtros indicados en 'mods'.
    """
    exclude = _lista_mod(mods, 'exclude')
    only = _lista_mod(mods, 'only')
    include_hidden = _bool_mod(mods, 'include_hidden', False)
    follow = _bool_mod(mods, 'follow_junctions', False)
    depth = _numero(mods, 'depth')
    min_size = _medida(mods, 'min_size', parse_size)
    max_size = _medida(mods, 'max_size', parse_size)
    campo_fecha = (mods.get('by') or 'mtime').strip().lower()
    older = _medida(mods, 'older_than', parse_age)
    newer = _medida(mods, 'newer_than', parse_age)
    ahora = time.time()

    base = os.path.abspath(base)
    base_depth = base.rstrip(os.sep).count(os.sep)

    for root, dirs, files in os.walk(base, topdown=True, followlinks=follow):
        # Profundidad
        nivel = root.rstrip(os.sep).count(os.sep) - base_depth
        if depth is not None and nivel >= depth:
            dirs[:] = []

        # Podar directorios
        podados = []
        for d in dirs:
            if d in IGNORAR_SIEMPRE:
                continue
            if not include_hidden and d.startswith('.'):
                continue
            if exclude and _coincide_alguno(d, exclude):
                continue
            if not follow and os.path.islink(os.path.join(root, d)):
                continue
            podados.append(d)
        dirs[:] = podados

        for nombre in files:
            if not include_hidden and nombre.startswith('.'):
                continue
            if exclude and _coincide_alguno(nombre, exclude):
                continue
            if only and not _coincide_alguno(nombre, only):
                continue
            ruta = os.path.join(root, nombre)
            try:
                st = os.stat(ruta)
            except (OSError, ValueError):
                continue
            if min_size is not None and st.st_size < min_size:
                continue
            if max_size is not None and st.st_size > max_size:
                continue
            edad = ahora - _timestamp(st, campo_fecha)
            if older is not None and edad < older:
                continue
            if newer is not None and edad > newer:
                continue
            yield ruta, st


def _ordenar(items, sort_spec, key_size, key_time, key_name):
    """items: lista de dicts. sort_spec: 'size desc' | 'mtime asc' | 'name'."""
    if not sort_spec:
        return items
    partes = sort_spec.strip().split()
    campo = partes[0].lower()
    desc = len(partes) > 1 and partes[1].lower() == 'desc'
    if campo == 'size':
        keyf = key_size
    elif campo in ('mtime', 'atime', 'ctime', 'date'):
        keyf = key_time
    else:
        keyf = key_name
        desc = len(partes) > 1 and partes[1].lower() == 'desc'
    return sorted(items, key=keyf, reverse=desc)


# ==========================================================================
#  LOG PERSISTENTE
# ==========================================================================
def _log_path():
    base = os.path.join(os.path.expanduser('~'), '.chispita')
    try:
        os.makedirs(base, exist_ok=True)
    except Exception:
        return None
    return os.path.join(base, 'chispita.log')


def registrar_log(accion, cantidad, detalle, estado='ok'):
    """Append-only. Solo para operaciones que modifican el sistema."""
    ruta = _log_path()
    if not ruta:
        return
    ts = datetime.now().strftime('%Y-%m-%dT%H:%M:%S')
    linea = f"{ts} | {accion} | {cantidad} files | {detalle} | {estado}\n"
    try:
        with open(ruta, 'a', encoding='utf-8') as f:
            f.write(linea)
    except Exception:
        pass


# ==========================================================================
#  EXPORT_INVENTORY
# ==========================================================================
def export_inventory(ruta_base, mods):
    ruta = os.path.abspath(ruta_base) if ruta_base else os.path.abspath('.')
    if not os.path.exists(ruta):
        return {'ok': False, 'contenido': _t('ops_err_no_exist', cmd='INVENTORY', ruta=ruta),
                'results': [], 'affected': 0, 'blocked': False}

    campo_fecha = (mods.get('by') or 'mtime').strip().lower()
    con_hash = _bool_mod(mods, 'hash_sample', False) or (mods.get('hash_algo') is not None)
    hash_algo = (mods.get('hash_algo') or 'md5').strip().lower()

    filas = []
    for archivo, st in iter_files(ruta, mods):
        ext = os.path.splitext(archivo)[1].lower()
        fila = {
            'path': archivo.replace('\\', '/'),
            'size': st.st_size,
            'size_h': human_size(st.st_size),
            'mtime': datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d'),
            'atime': datetime.fromtimestamp(st.st_atime).strftime('%Y-%m-%d'),
            'ext': ext,
        }
        if con_hash:
            fila['hash'] = _hash_archivo(archivo, hash_algo,
                                         sample=_bool_mod(mods, 'hash_sample', False))
        filas.append(fila)

    # group_by (agrega en vez de listar)
    group_by = (mods.get('group_by') or '').strip().lower()
    if group_by == 'extension':
        return _inventory_group_extension(filas, mods)

    filas = _ordenar(
        filas, mods.get('sort') or 'size desc',
        key_size=lambda f: f['size'],
        key_time=lambda f: f['mtime'],
        key_name=lambda f: f['path'].lower(),
    )
    filas = filas[:_numero(mods, 'top')]

    formato = (mods.get('format') or 'text').strip().lower()
    contenido = _render_inventory(filas, formato, campo_fecha, con_hash, ruta)
    contenido = _quizas_output_to(contenido, mods, ruta, prefijo='inventario')

    return {'ok': True, 'contenido': contenido, 'results': filas,
            'affected': len(filas), 'blocked': False}


def _inventory_group_extension(filas, mods):
    agg = {}
    for f in filas:
        e = f['ext'] or '(sin ext)'
        d = agg.setdefault(e, {'ext': e, 'count': 0, 'size': 0})
        d['count'] += 1
        d['size'] += f['size']
    items = list(agg.values())
    items = _ordenar(items, mods.get('sort') or 'size desc',
                     key_size=lambda x: x['size'],
                     key_time=lambda x: x['count'],
                     key_name=lambda x: x['ext'])
    formato = (mods.get('format') or 'text').strip().lower()
    if formato == 'csv':
        contenido = _csv_de([{'extension': i['ext'], 'files': i['count'],
                              'bytes': i['size'], 'size': human_size(i['size'])}
                             for i in items])
    elif formato == 'json':
        import json
        contenido = json.dumps(items, ensure_ascii=False, indent=2)
    elif formato == 'compact':
        contenido = "\n".join(f"{i['ext']} {i['count']} {corto(i['size'])}" for i in items)
    else:
        abbr = _t('ops_files_abbr')
        lineas = [_t('ops_inv_ext_title')]
        for i in items:
            lineas.append(f"{i['ext']:>12}  {i['count']:>6} {abbr}  {human_size(i['size']):>10}")
        contenido = "\n".join(lineas)
    return {'ok': True, 'contenido': contenido, 'results': items,
            'affected': len(items), 'blocked': False}


def _render_inventory(filas, formato, campo_fecha, con_hash, raiz):
    if formato == 'compact':
        fecha = 'atime' if campo_fecha == 'atime' else 'mtime'
        lineas = [f"{raiz.replace(chr(92), '/')}  " + _t('ops_inv_compact', n=len(filas))]
        for f in filas:
            extra = f" {f['hash']}" if con_hash and f.get('hash') else ""
            lineas.append(f"{corto(f['size'])} {f[fecha]} {_relativa(f['path'], raiz)}{extra}")
        return "\n".join(lineas)
    if formato == 'csv':
        return _csv_de(filas)
    if formato == 'json':
        import json
        return json.dumps(filas, ensure_ascii=False, indent=2)
    # texto
    lineas = [_t('ops_inv_title', n=len(filas))]
    for f in filas:
        extra = f"  {f['hash']}" if con_hash and f.get('hash') else ""
        lineas.append(f"{f['size_h']:>10}  {f['mtime']}  {f['path']}{extra}")
    return "\n".join(lineas)


def _csv_de(filas):
    if not filas:
        return ""
    buff = io.StringIO()
    writer = csv.DictWriter(buff, fieldnames=list(filas[0].keys()))
    writer.writeheader()
    for f in filas:
        writer.writerow(f)
    return buff.getvalue()


def _hash_archivo(ruta, algo='md5', sample=False):
    try:
        h = hashlib.new(algo)
    except Exception:
        h = hashlib.md5()
    try:
        with open(ruta, 'rb') as f:
            if sample:
                inicio = f.read(65536)
                h.update(inicio)
                try:
                    f.seek(-65536, os.SEEK_END)
                    h.update(f.read(65536))
                except Exception:
                    pass
            else:
                for bloque in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(bloque)
        return h.hexdigest()
    except Exception:
        return ""


def _con_igual_comienzo(archivos):
    """De varios archivos del mismo peso, los que comparten los primeros 64 KB con otro: el resto no puede ser repetido
    y no hace falta leerlo entero."""
    por_comienzo = {}
    for a in archivos:
        try:
            with open(a, 'rb') as f:
                por_comienzo.setdefault(hashlib.md5(f.read(65536)).digest(), []).append(a)
        except OSError:
            pass                # no se puede leer: tampoco se podría comparar
    posibles = {a for grupo in por_comienzo.values() if len(grupo) > 1 for a in grupo}
    return [a for a in archivos if a in posibles]


def _quizas_output_to(contenido, mods, ruta, prefijo='export'):
    """Si hay output_to, escribe a exports/<nombre> y devuelve un aviso corto."""
    destino = mods.get('output_to')
    if not destino:
        return contenido
    exports_dir = os.path.join(os.getcwd(), 'exports')
    try:
        ruta_salida = os.path.abspath(os.path.join(exports_dir, destino))
        if not ruta_salida.startswith(exports_dir + os.sep):
            raise ValueError(_t('ops_output_afuera'))
        os.makedirs(exports_dir, exist_ok=True)
        with open(ruta_salida, 'w', encoding='utf-8', newline='') as f:
            f.write(contenido)
        return _t('ops_output_ok', destino=destino, n=len(contenido))
    except Exception as e:
        return _t('ops_output_fail', destino=destino, e=e) + f"\n\n{contenido}"


# ==========================================================================
#  EXPORT_SIZES  (peso agregado por carpeta)
# ==========================================================================
def export_sizes(ruta_base, mods):
    ruta = os.path.abspath(ruta_base) if ruta_base else os.path.abspath('.')
    if not os.path.exists(ruta):
        return {'ok': False, 'contenido': _t('ops_err_no_exist', cmd='SIZES', ruta=ruta),
                'results': [], 'affected': 0, 'blocked': False}

    depth = _numero(mods, 'depth', 1)
    base_depth = ruta.rstrip(os.sep).count(os.sep)

    # Peso total por cada archivo, atribuido a su carpeta de nivel <= depth.
    pesos = {}
    for archivo, st in iter_files(ruta, {k: v for k, v in mods.items() if k != 'depth'}):
        carpeta = os.path.dirname(archivo)
        # Recortar la carpeta al nivel de profundidad pedido
        partes = carpeta.rstrip(os.sep).split(os.sep)
        corte = base_depth + depth
        carpeta_agg = os.sep.join(partes[:corte + 1]) if len(partes) > corte else carpeta
        d = pesos.setdefault(carpeta_agg, {'folder': carpeta_agg.replace('\\', '/'),
                                           'bytes': 0, 'files': 0})
        d['bytes'] += st.st_size
        d['files'] += 1

    items = list(pesos.values())
    for i in items:
        i['size'] = human_size(i['bytes'])
    items = _ordenar(items, mods.get('sort') or 'size desc',
                     key_size=lambda x: x['bytes'],
                     key_time=lambda x: x['files'],
                     key_name=lambda x: x['folder'].lower())
    items = items[:_numero(mods, 'top')]

    formato = (mods.get('format') or 'text').strip().lower()
    if formato == 'csv':
        contenido = _csv_de([{'folder': i['folder'], 'bytes': i['bytes'],
                              'size': i['size'], 'files': i['files']} for i in items])
    elif formato == 'json':
        import json
        contenido = json.dumps(items, ensure_ascii=False, indent=2)
    elif formato == 'compact':
        contenido = "\n".join(
            [f"{ruta.replace(chr(92), '/')}  " + _t('ops_sizes_compact')]
            + [f"{corto(i['bytes'])} {i['files']} {_relativa(i['folder'], ruta)}" for i in items])
    else:
        abbr = _t('ops_files_abbr')
        lineas = [_t('ops_sizes_title', d=depth)]
        for i in items:
            lineas.append(f"{i['size']:>10}  {i['files']:>6} {abbr}  {i['folder']}")
        contenido = "\n".join(lineas)
    contenido = _quizas_output_to(contenido, mods, ruta, prefijo='sizes')
    return {'ok': True, 'contenido': contenido, 'results': items,
            'affected': len(items), 'blocked': False}


# ==========================================================================
#  EXPORT_DUPLICATES
# ==========================================================================
def export_duplicates(ruta_base, mods):
    ruta = os.path.abspath(ruta_base) if ruta_base else os.path.abspath('.')
    if not os.path.exists(ruta):
        return {'ok': False, 'contenido': _t('ops_err_no_exist', cmd='DUPLICATES', ruta=ruta),
                'results': [], 'affected': 0, 'blocked': False}

    modo = (mods.get('by') or 'hash').strip().lower()
    hash_algo = (mods.get('hash_algo') or 'md5').strip().lower()
    sample = _bool_mod(mods, 'hash_sample', False)
    if 'min_size' not in mods:
        mods = dict(mods, min_size='1MB')  # default sensato

    # Agrupar primero por (tamaño) para acelerar; luego por hash dentro del grupo.
    por_tam = {}
    for archivo, st in iter_files(ruta, mods):
        por_tam.setdefault(st.st_size, []).append(archivo)

    grupos = {}
    for tam, archivos in por_tam.items():
        if len(archivos) < 2:
            continue
        if modo == 'name':
            for a in archivos:
                clave = (os.path.basename(a).lower(), tam)
                grupos.setdefault(clave, []).append(a)
        else:  # hash
            for a in archivos if sample else _con_igual_comienzo(archivos):
                h = _hash_archivo(a, hash_algo, sample=sample)
                if not h:
                    continue
                grupos.setdefault((h, tam), []).append(a)

    duplicados = {k: v for k, v in grupos.items() if len(v) >= 2}
    results = []
    lineas = [_t('ops_dups_title', modo=modo)]
    total_recuperable = 0
    for (clave, tam), archivos in sorted(duplicados.items(), key=lambda kv: kv[0][1], reverse=True):
        recuperable = tam * (len(archivos) - 1)
        total_recuperable += recuperable
        lineas.append(_t('ops_dups_group_line', n=len(archivos),
                         size=human_size(tam), r=human_size(recuperable)))
        for a in archivos:
            lineas.append(f"   {a.replace(chr(92), '/')}")
        results.append({'key': str(clave), 'size': tam,
                        'copies': len(archivos),
                        'recoverable': recuperable,
                        'files': [a.replace('\\', '/') for a in archivos]})
    if not results:
        lineas.append(_t('ops_dups_none'))
    else:
        lineas.append(_t('ops_dups_recover', s=human_size(total_recuperable)))

    formato = (mods.get('format') or 'text').strip().lower()
    if formato == 'json':
        import json
        contenido = json.dumps(results, ensure_ascii=False, indent=2)
    elif formato == 'csv':
        filas = []
        for r in results:
            for a in r['files']:
                filas.append({'group': r['key'], 'copies': r['copies'],
                              'bytes': r['size'], 'file': a})
        contenido = _csv_de(filas) if filas else _t('ops_dups_none2')
    elif formato == 'compact':
        lin = [f"{ruta.replace(chr(92), '/')}  " + (_t('ops_dups_compact', g=len(results),
               s=corto(total_recuperable)) if results else _t('ops_dups_none2'))]
        for r in results:
            lin.append(f"{corto(r['size'])}: " + ' = '.join(_relativa(a, ruta) for a in r['files']))
        contenido = "\n".join(lin)
    else:
        contenido = "\n".join(lineas)
    contenido = _quizas_output_to(contenido, mods, ruta, prefijo='duplicados')
    return {'ok': True, 'contenido': contenido, 'results': results,
            'affected': len(results), 'blocked': False}


# ==========================================================================
#  UTILIDADES DE SEGURIDAD PARA DESTRUCTIVOS
# ==========================================================================
def _chequear_tope(cantidad, mods, config):
    """Devuelve (permitido, mensaje). Aplica max_affected + confirm."""
    tope = _numero(mods if 'max_affected' in mods else config, 'max_affected', MAX_AFFECTED_DEFAULT)
    confirm = _bool_mod(mods, 'confirm', False) or _bool_mod(config, 'confirm', False)
    if cantidad > tope and not confirm:
        return False, _t('ops_blocked', n=cantidad, t=tope)
    return True, ""


def _es_dry_run(mods, config):
    return pide_simulacro(mods.get('dry_run')) or pide_simulacro(config.get('dry_run'))


# ==========================================================================
#  BATCH_MOVE
# ==========================================================================
def batch_move(ruta_destino, lineas, mods, config):
    """
    Dos formas:
      A) ruta_destino = carpeta; 'lineas' = rutas origen (se mueven ahí dentro).
      B) ruta_destino = None; 'lineas' = 'origen -> destino'.
         Si el destino termina en '/', es una carpeta y se conserva el nombre.
    Con 'base: C:/Users/x/Downloads' las rutas pueden escribirse relativas a
    esa carpeta: con muchas líneas ahorra casi la mitad de los tokens.
    """
    base = mods.get('base')
    pares = []  # (origen, destino); sin destino = renglón que no se entiende
    if ruta_destino:
        destino_dir = _resolver(ruta_destino, base)
        for origen in lineas:
            o = _resolver(origen, base)
            pares.append((o, os.path.join(destino_dir, os.path.basename(o))))
    else:
        for l in lineas:
            if '->' not in l:
                pares.append((l, None))
                continue
            o, d = l.split('->', 1)
            o, d = _resolver(o.strip(), base), d.strip()
            # Destino terminado en '/': es una carpeta, se conserva el nombre.
            es_carpeta = d.endswith(('/', '\\'))
            d = _resolver(d, base)
            pares.append((o, os.path.join(d, os.path.basename(o)) if es_carpeta else d))

    permitido, msg = _chequear_tope(len(pares), mods, config)
    if not permitido:
        return {'ok': False, 'contenido': msg, 'results': [], 'affected': 0, 'blocked': True}

    dry = _es_dry_run(mods, config)
    dry_tag = _t('ops_dry_tag') if dry else ''
    results = []
    lineas_out = [_t('ops_move_title', dry=dry_tag, n=len(pares))]
    exitos = 0
    simulado = dict(config.get('_simulado') or {}) if dry else None
    for origen, dest in pares:
        if dest is None:
            estado, detalle, dest = 'error', _t('ops_d_sin_flecha'), '?'
        else:
            estado, detalle = _mover_uno(origen, dest, simulado, config.get('_respaldo'))
        if estado == 'ok':
            exitos += 1
        results.append({'cmd': 'BATCH_MOVE', 'source': origen.replace('\\', '/'),
                        'dest': dest.replace('\\', '/'), 'status': estado, 'detail': detalle,
                        **({'dry_run': True} if dry else {})})
        lineas_out.append(f"  [{estado.upper()}] {origen.replace(chr(92), '/')} -> "
                          f"{dest.replace(chr(92), '/')}" + (f"  ({detalle})" if detalle else ""))

    if not dry:
        registrar_log('BATCH_MOVE', exitos,
                      f"{len(pares)} requested -> {ruta_destino or 'explicit mapping'}",
                      'ok' if exitos == len(pares) else 'partial')
    return {'ok': True, 'contenido': "\n".join(lineas_out), 'results': results,
            'affected': exitos, 'blocked': False}


def _mover_uno(origen, dest, simulado, respaldo=None):
    """
    Nunca pisa. En el simulacro, 'simulado' anota {ruta: existe} para que dos
    archivos al mismo destino se informen igual que al mover de verdad.
    """
    def existe(ruta):
        return (simulado or {}).get(os.path.normcase(ruta), os.path.lexists(ruta))

    if not existe(origen):
        return 'error', _t('ops_d_src_missing')
    if es_de_git(dest):
        return 'error', _t('io_es_git')
    # En Windows 'Foto.jpg' y 'foto.jpg' son el mismo archivo: cambiar solo eso no pisa nada.
    solo_mayusculas = origen != dest and os.path.normcase(origen) == os.path.normcase(dest)
    if existe(dest) and not solo_mayusculas:
        return 'skip', _t('ops_d_dest_exists')
    if simulado is not None:
        simulado[os.path.normcase(origen)] = False
        simulado[os.path.normcase(dest)] = True
        return 'ok', _t('ops_d_sim')
    try:
        if respaldo is not None:
            respaldo.movido(origen, dest)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.move(origen, dest)
        return 'ok', ''
    except Exception as e:
        return 'error', str(e)


# ==========================================================================
#  BATCH_RENAME
# ==========================================================================
def batch_rename(ruta_base, mods, config):
    ruta = os.path.abspath(ruta_base) if ruta_base else os.path.abspath('.')
    patron = mods.get('pattern')
    template = mods.get('template')
    if not patron or not template:
        return {'ok': False, 'contenido': _t('ops_rename_need'),
                'results': [], 'affected': 0, 'blocked': False}
    try:
        rex = re.compile(patron)
    except re.error as e:
        return {'ok': False, 'contenido': _t('ops_rename_badpat', e=e),
                'results': [], 'affected': 0, 'blocked': False}

    candidatos = []
    for archivo, _st in iter_files(ruta, {k: v for k, v in mods.items()
                                          if k not in ('pattern', 'template')}):
        nombre = os.path.basename(archivo)
        m = rex.fullmatch(nombre) or rex.match(nombre)
        if not m:
            continue
        nuevo = template
        for i, g in enumerate(m.groups(), start=1):
            nuevo = nuevo.replace('{' + str(i) + '}', g or '')
        candidatos.append((archivo, os.path.join(os.path.dirname(archivo), nuevo)))

    permitido, msg = _chequear_tope(len(candidatos), mods, config)
    if not permitido:
        return {'ok': False, 'contenido': msg, 'results': [], 'affected': 0, 'blocked': True}

    dry = _es_dry_run(mods, config)
    dry_tag = _t('ops_dry_tag') if dry else ''
    results = []
    lineas_out = [_t('ops_rename_title', dry=dry_tag, n=len(candidatos))]
    exitos = 0
    simulado = dict(config.get('_simulado') or {}) if dry else None
    for origen, dest in candidatos:
        estado, detalle = _mover_uno(origen, dest, simulado, config.get('_respaldo'))
        if estado == 'ok':
            exitos += 1
        results.append({'cmd': 'BATCH_RENAME', 'source': origen.replace('\\', '/'),
                        'dest': dest.replace('\\', '/'), 'status': estado, 'detail': detalle,
                        **({'dry_run': True} if dry else {})})
        lineas_out.append(f"  [{estado.upper()}] {os.path.basename(origen)} -> "
                          f"{os.path.basename(dest)}" + (f"  ({detalle})" if detalle else ""))
    if not candidatos:
        lineas_out.append(_t('ops_rename_none'))
    if not dry and exitos:
        registrar_log('BATCH_RENAME', exitos, f"pattern={patron} in {ruta}",
                      'ok' if exitos == len(candidatos) else 'partial')
    return {'ok': True, 'contenido': "\n".join(lineas_out), 'results': results,
            'affected': exitos, 'blocked': False}


# ==========================================================================
#  TRASH  (borrado reversible a Papelera)
# ==========================================================================
def trash(ruta, lineas, mods, config):
    """
    Formas admitidas:
      - ruta = archivo/carpeta puntual.
      - ruta = carpeta + filtros (only/older_than/etc.) -> borra lo que coincide.
      - 'lineas' = varias rutas puntuales (relativas a 'base:' si se indica).
    """
    objetivos = []
    tiene_filtros = any(k in mods for k in ('only', 'exclude', 'min_size', 'max_size',
                                            'older_than', 'newer_than', 'depth'))
    if ruta:
        ruta_abs = _resolver(ruta, mods.get('base'))
        if os.path.isdir(ruta_abs) and tiene_filtros:
            objetivos = [a for a, _ in iter_files(ruta_abs, mods)]
        else:
            objetivos = [ruta_abs]
    objetivos += [_resolver(l, mods.get('base')) for l in lineas]

    permitido, msg = _chequear_tope(len(objetivos), mods, config)
    if not permitido:
        return {'ok': False, 'contenido': msg, 'results': [], 'affected': 0, 'blocked': True}

    dry = _es_dry_run(mods, config)
    dry_tag = _t('ops_dry_tag') if dry else ''
    results = []
    lineas_out = [_t('ops_trash_title', dry=dry_tag, n=len(objetivos))]
    if not _HAY_SEND2TRASH and not dry:
        lineas_out.append(_t('ops_no_s2t_warn'))
    exitos = 0
    for obj in objetivos:
        estado, detalle = _trash_uno(obj, dry)
        if estado == 'ok':
            exitos += 1
        results.append({'cmd': 'TRASH', 'path': obj.replace('\\', '/'),
                        'status': estado, 'detail': detalle, **({'dry_run': True} if dry else {})})
        lineas_out.append(f"  [{estado.upper()}] {obj.replace(chr(92), '/')}"
                          + (f"  ({detalle})" if detalle else ""))
    if not objetivos:
        lineas_out.append(_t('ops_no_targets'))
    if not dry and exitos:
        registrar_log('TRASH', exitos, f"{ruta or 'list'} "
                      + (f"filters={ {k: mods[k] for k in mods if k in ('only','older_than')} }"
                         if tiene_filtros else ''),
                      'ok' if exitos == len(objetivos) else 'partial')
    return {'ok': True, 'contenido': "\n".join(lineas_out), 'results': results,
            'affected': exitos, 'blocked': False}


def _trash_uno(obj, dry):
    if not os.path.lexists(obj):
        return 'error', _t('ops_d_missing')
    if es_intocable(obj):
        return 'error', _t('ops_d_intocable')
    if dry:
        return 'ok', _t('ops_d_sim')
    if not _HAY_SEND2TRASH:
        return 'error', _t('ops_d_no_s2t')
    try:
        send2trash(obj)
        return 'ok', ''
    except Exception as e:
        return 'error', str(e)
