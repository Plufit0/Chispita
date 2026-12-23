"""
chispita_core/repos.py  (v2.2)
==============================
Baja un repositorio a la PC desde GitHub, GitLab, Bitbucket, Codeberg o
cualquier otro servidor git.

  - Con git instalado: 'git clone' (liviano por defecto: sin historial viejo).
  - Sin git: descarga el .zip del servidor y lo descomprime.

Nunca escribe sobre una carpeta que ya tenga cosas.
"""

import errno
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import uuid
from contextlib import contextmanager
from urllib.parse import quote, unquote, urlparse

from chispita_core.deshacer import llevar
from chispita_core.i18n import translator
from chispita_core.utils import borrar_carpeta, correr

# urllib.request y zipfile se importan recién al bajar un zip: tardan más que todo el resto de Chispita, y este módulo se
# carga al abrir la ventana y en cada ejecución.

MAX_ZIP = 2 * 1024 ** 3            # descarga máxima
MAX_DESCOMPRIMIDO = 8 * 1024 ** 3  # contra zips tramposos
ESPERA_GIT = 1800                  # segundos

_CONOCIDOS = ('github.com', 'gitlab.com', 'bitbucket.org', 'codeberg.org')


def _t(clave, **kw):
    txt = translator.get(clave)
    return txt.format(**kw) if kw else txt


class ErrorRepo(Exception):
    """Error con mensaje ya traducido, para mostrar tal cual."""


class SinZip(ErrorRepo):
    """Probar con el zip no va a cambiar nada."""


class RepoInaccesible(SinZip):
    """No existe o es privado."""


def hay_git():
    return shutil.which('git') is not None


# ==========================================================================
#  INTERPRETAR LO QUE PEGÓ LA PERSONA
# ==========================================================================
def interpretar(texto):
    """
    Acepta casi cualquier cosa que alguien copie de un navegador:
        https://github.com/dueño/repo            (con o sin .git, /tree/rama, /blob/...)
        github.com/dueño/repo   ·   dueño/repo   ·   git@host:dueño/repo.git
        https://servidor/lo/que/sea.git          ·   https://.../archivo.zip
    Devuelve {'nombre', 'clonar', 'host', 'camino', 'resto', 'zip'}.
    'resto' es lo que viene después de /tree/: rama y, a veces, una subcarpeta.
    """
    t = (texto or '').strip().strip('"\'<>').rstrip('/')
    # Un texto que empieza con '-' o usa 'ext::' podría colarle opciones a git.
    if not t or t.startswith('-') or '::' in t or re.search(r'[\s\x00-\x1f]', t) \
            or re.match(r'^[A-Za-z]:[\\/]', t):
        raise ErrorRepo(_t('repo_url_mala', url=texto or ''))

    m = re.match(r'^(?:ssh://)?([\w.-]+@[\w.-]+)[:/](.+)$', t)
    if m and '://' not in m.group(2):
        camino = re.sub(r'\.git$', '', m.group(2))
        host = m.group(1).split('@', 1)[1].lower()
        return {'nombre': _nombre(camino), 'clonar': t, 'host': host, 'camino': camino,
                'resto': None, 'zip': None}

    if '://' not in t:
        if re.fullmatch(r'[\w.-]+/[\w.-]+', t) and '.' not in t.split('/')[0]:
            t = 'https://github.com/' + t
        else:
            t = 'https://' + t
    u = urlparse(t)
    if u.scheme == 'file':
        camino = unquote(u.path).rstrip('/')
        es_zip = camino.lower().endswith('.zip')
        return {'nombre': _nombre(re.sub(r'\.(git|zip)$', '', camino)), 'clonar': None if es_zip else t,
                'host': '', 'camino': camino, 'resto': None, 'zip': t if es_zip else None}
    if u.scheme not in ('https', 'http') or not u.hostname:
        raise ErrorRepo(_t('repo_url_mala', url=texto))
    host = u.hostname.lower()
    host = host[4:] if host.startswith('www.') else host
    puerto = f":{u.port}" if u.port else ''
    esquema = 'https' if host in _CONOCIDOS else u.scheme
    camino = unquote(u.path).strip('/')
    if camino.lower().endswith('.zip'):
        return {'nombre': _nombre(camino[:-4]), 'clonar': None, 'host': host, 'camino': camino,
                'resto': None, 'zip': t}

    resto = None
    for marca in ('/-/tree/', '/-/blob/', '/src/branch/', '/tree/', '/blob/', '/src/'):
        if marca in camino:
            camino, resto = camino.split(marca, 1)
            break
    if host in ('github.com', 'bitbucket.org', 'codeberg.org'):
        camino = '/'.join(camino.split('/')[:2])     # descarta /issues, /pulls, etc.
    else:
        camino = camino.split('/-/')[0]
    camino = re.sub(r'\.git$', '', camino)
    if not camino or (host in _CONOCIDOS and camino.count('/') < 1):
        raise ErrorRepo(_t('repo_url_mala', url=texto))
    return {'nombre': _nombre(camino), 'clonar': f"{esquema}://{host}{puerto}/{camino}.git",
            'host': host + puerto, 'camino': camino, 'resto': resto, 'zip': None}


def _nombre(camino):
    nombre = re.sub(r'[^\w. -]', '_', camino.replace('\\', '/').rstrip('/').rsplit('/', 1)[-1])
    return nombre.strip('. ') or 'repo'


def urls_zip(info, rama=None):
    """Direcciones de descarga .zip del repo, de la más probable a la menos."""
    if info['zip']:
        return [info['zip']]
    c, h = info['camino'], info['host']
    ref = quote(rama, safe='/') if rama else 'HEAD'
    if h == 'github.com':
        return [f"https://codeload.github.com/{c}/zip/{'refs/heads/' + ref if rama else 'HEAD'}"]
    if h == 'bitbucket.org':
        return [f"https://bitbucket.org/{c}/get/{ref}.zip"]
    if h == 'gitlab.com':
        nombre = f"{info['nombre']}-{ref.replace('/', '-')}"
        return [f"https://gitlab.com/{c}/-/archive/{ref}/{nombre}.zip"]
    ramas = [ref] if rama else ['main', 'master', 'HEAD']
    return ([f"https://{h}/{c}/archive/{r}.zip" for r in ramas]          # Gitea, Forgejo, Codeberg
            + [f"https://{h}/{c}/-/archive/{r}/{info['nombre']}-{r}.zip" for r in ramas])  # GitLab propio


# ==========================================================================
#  GIT
# ==========================================================================
def _git(args, cwd=None, espera=ESPERA_GIT):
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0', LC_ALL='C')
    return correr(['git', *args], cwd=cwd, env=env, capture_output=True, text=True,
                  encoding='utf-8', errors='replace', timeout=espera)


def _rama_de_resto(url, resto):
    """
    De '/tree/claude/arreglo/src' hay que adivinar dónde termina la rama
    (pueden tener barras). Se pregunta al servidor y gana la más larga.
    """
    r = _git(['ls-remote', '--heads', '--tags', '--', url], espera=60)
    if r.returncode:
        raise ErrorRepo((r.stderr.strip().splitlines() or ['git ls-remote'])[-1][:300])
    ramas = [m.group(1) for m in (re.search(r'refs/(?:heads|tags)/(.+?)(?:\^\{\})?$', l) for l in r.stdout.splitlines()) if m]
    candidatas = [b for b in ramas if resto == b or resto.startswith(b + '/')]
    return max(candidatas, key=len, default=None)


@contextmanager
def _aparte(destino):
    """Una carpeta propia al lado de 'destino', donde bajar sin que se mezcle con nada de la persona. Se borra al salir."""
    tmp = os.path.join(os.path.dirname(destino), '.chispita_' + uuid.uuid4().hex[:8])
    try:
        os.mkdir(tmp)                   # mkdtemp la haría solo para este usuario, y en Windows lo de adentro lo hereda
    except OSError:                     # se puede escribir en 'destino' y no en la de arriba
        tmp = tempfile.mkdtemp(prefix='chispita_')
    try:
        yield tmp
    finally:
        try:
            borrar_carpeta(tmp)
        except OSError:
            pass


def _poner(origen, destino):
    """Lo bajado va a su lugar recién cuando está entero. No pisa ni borra nada: si mientras bajaba apareció algo ahí, frena."""
    ruta, hay = destino.replace('\\', '/'), os.path.isdir(destino)
    if os.path.lexists(destino) and (not hay or os.listdir(destino)):
        raise SinZip(_t('repo_ya_existe', ruta=ruta))
    if not hay:
        try:
            return _llevar(origen, destino)
        except OSError as e:
            if os.path.lexists(destino):
                raise SinZip(_t('repo_ya_existe', ruta=ruta)) from e
            raise
    puestos = 0
    try:                                # la carpeta vacía que ya estaba es de la persona: se llena, no se cambia por otra
        for nombre in os.listdir(origen):
            if os.path.lexists(os.path.join(destino, nombre)):
                raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), nombre)
            _llevar(os.path.join(origen, nombre), os.path.join(destino, nombre))
            puestos += 1
    except OSError as e:
        if puestos:                     # sacarlo se llevaría también lo que la persona haya puesto ahí mientras tanto
            raise SinZip(_t('repo_a_medias', ruta=ruta, e=e)) from e
        raise


def _llevar(origen, destino):
    """En Windows, el antivirus puede estar mirando lo recién bajado: se insiste un rato."""
    for quedan in range(9, -1, -1):
        try:
            return llevar(origen, destino)
        except PermissionError:
            if not quedan:
                raise
            time.sleep(0.2)


def _clonar(info, destino, rama, historial):
    if not rama and info['resto']:
        rama = _rama_de_resto(info['clonar'], info['resto'])
        if not rama:                # bajar la principal y decir que salió bien no es lo que se pidió
            raise ErrorRepo(_t('repo_rama_no_esta', r=info['resto']))
    args = ['clone', '--quiet']
    if not historial:
        args += ['--depth', '1']
    if rama:
        args += ['--branch', rama]
    r = _git(args + ['--', info['clonar'], destino])
    if r.returncode != 0:
        if re.search(r'could not read Username|not found|Authentication failed|does not exist'
                     r'|Permission denied', r.stderr) and 'Remote branch' not in r.stderr:
            raise RepoInaccesible(_t('repo_no_existe', url=info['clonar']))
        lineas = [l for l in r.stderr.strip().splitlines() if l.strip()]
        raise ErrorRepo((lineas[-1] if lineas else 'git clone')[:300])
    return rama


# ==========================================================================
#  ZIP
# ==========================================================================
def _descargar(url, archivo, avance=None):
    import urllib.request
    if urlparse(url).scheme not in ('https', 'http', 'file'):
        raise ErrorRepo(_t('repo_url_mala', url=url))
    ped = urllib.request.Request(url, headers={'User-Agent': 'Chispita'})
    with urllib.request.urlopen(ped, timeout=60) as resp, open(archivo, 'wb') as f:
        bajado = 0
        while True:
            bloque = resp.read(256 * 1024)
            if not bloque:
                break
            bajado += len(bloque)
            if bajado > MAX_ZIP:
                raise ErrorRepo(_t('repo_muy_grande'))
            f.write(bloque)
            if avance:
                avance(bajado)


def descomprimir(archivo_zip, destino):
    """Extrae un zip sin dejar que nada caiga fuera de 'destino'."""
    import zipfile
    raiz = os.path.realpath(destino)
    with zipfile.ZipFile(archivo_zip) as z:
        miembros = z.infolist()
        if sum(m.file_size for m in miembros) > MAX_DESCOMPRIMIDO:
            raise ErrorRepo(_t('repo_muy_grande'))
        for m in miembros:
            nombre = m.filename.replace('\\', '/')
            final = os.path.realpath(os.path.join(raiz, nombre))
            if nombre.startswith('/') or re.match(r'^[A-Za-z]:', nombre) or \
                    (final != raiz and not final.startswith(raiz + os.sep)):
                raise ErrorRepo(_t('repo_zip_malo', nombre=m.filename))
        for m in miembros:
            if stat.S_ISLNK(m.external_attr >> 16):
                continue    # los enlaces simbólicos no hacen falta y son un riesgo
            if '.git' in m.filename.replace('\\', '/').lower().split('/'):
                continue    # una configuración de git ajena puede hacer que git ejecute cosas
            z.extract(m, raiz)


def _bajar_zip(info, destino, rama, avance):
    import urllib.error
    import zipfile
    if rama:
        opciones = [rama]
    elif info['resto']:     # sin git no se puede preguntar: primero todo, después el primer tramo
        opciones = list(dict.fromkeys([info['resto'], info['resto'].split('/')[0]]))
    else:
        opciones = [None]
    padre = os.path.dirname(destino)
    os.makedirs(padre, exist_ok=True)
    ultimo = None
    with _aparte(destino) as tmp:
        archivo = os.path.join(tmp, 'repo.zip')
        rama_usada = None
        for op in opciones:
            for url in urls_zip(info, op):
                try:
                    _descargar(url, archivo, avance)
                    if zipfile.is_zipfile(archivo):
                        rama_usada, ultimo = op, None
                        break
                    ultimo = _t('repo_no_es_zip')
                except (urllib.error.URLError, OSError) as e:
                    ultimo = str(getattr(e, 'reason', e) or e)
                    if isinstance(e, urllib.error.HTTPError):
                        ultimo = f"HTTP {e.code}"
            else:
                continue
            break
        if ultimo is not None:
            raise ErrorRepo(ultimo)
        salida = os.path.join(tmp, 'x')
        os.makedirs(salida)
        descomprimir(archivo, salida)
        # Los zips de los servidores traen todo dentro de una carpeta 'repo-rama/'.
        adentro = os.listdir(salida)
        origen = salida
        if len(adentro) == 1 and os.path.isdir(os.path.join(salida, adentro[0])):
            origen = os.path.join(salida, adentro[0])
        _poner(origen, destino)
    return rama_usada


# ==========================================================================
#  ENTRADA PRINCIPAL
# ==========================================================================
def _destino(info, destino, libre=False):
    if destino and re.match(r'%\w+%|\$(?:\w|\{|env:)', destino):
        raise ErrorRepo(_t('ops_ruta_variable', ruta=destino))
    final = os.path.abspath(os.path.expanduser(destino or info['nombre']))
    if libre:                           # un paso anterior la va a borrar
        return os.path.join(final, info['nombre']) if destino.endswith(('/', '\\')) else final
    if destino and (destino.endswith(('/', '\\')) or
                    (os.path.isdir(final) and os.listdir(final))):
        final = os.path.join(final, info['nombre'])
    if os.path.exists(final) and (not os.path.isdir(final) or os.listdir(final)):
        raise ErrorRepo(_t('repo_ya_existe', ruta=final.replace('\\', '/')))
    return final


def revisar(url, destino=None, rama=None, metodo='auto', libre=False):
    """Lo que se puede saber antes de bajar nada: frena con una excepción si la dirección, la rama o la carpeta no sirven."""
    metodo = (metodo or 'auto').strip().lower()
    info = interpretar(url)
    if metodo not in ('auto', 'git', 'zip'):
        raise ErrorRepo(_t('repo_metodo_malo', m=metodo))
    if rama and (rama.startswith('-') or re.search(r'[\s~^:?*\[\\]|\.\.', rama)):
        raise ErrorRepo(_t('repo_rama_mala', r=rama))
    return info, metodo, _destino(info, destino, libre)


def bajar(url, destino=None, rama=None, metodo='auto', historial=False, avance=None):
    """
    Baja el repo y devuelve {'ok', 'contenido', 'ruta', 'metodo'}.
      destino: carpeta final. Si termina en '/' o ya existe con cosas adentro,
               se crea ahí una subcarpeta con el nombre del repo.
      metodo:  'auto' (git y, si no se puede, zip), 'git' o 'zip'.
    """
    madres = []
    try:
        info, metodo, final = revisar(url, destino, rama, metodo)
        usado, errores = None, []
        madres, madre = [], os.path.dirname(final)
        while not os.path.exists(madre):            # las que aparecen por esta bajada: si no se puede, no quedan
            madres.append(madre)
            madre = os.path.dirname(madre)
        if info['clonar'] and metodo != 'zip':
            if hay_git():
                try:
                    os.makedirs(os.path.dirname(final), exist_ok=True)
                    with _aparte(final) as tmp:
                        rama = _clonar(info, os.path.join(tmp, 'x'), rama, historial) or rama
                        _poner(os.path.join(tmp, 'x'), final)
                    usado = 'git'
                except SinZip:
                    raise
                except (ErrorRepo, subprocess.TimeoutExpired, OSError) as e:
                    errores.append(f"git: {e}")
            elif metodo == 'git':
                raise ErrorRepo(_t('repo_sin_git'))
        if not usado and metodo != 'git':
            import zipfile
            try:
                rama = _bajar_zip(info, final, rama, avance) or rama
                usado = 'zip'
            except (ErrorRepo, OSError, zipfile.BadZipFile) as e:
                errores.append(f"zip: {e}")
        if not usado:
            raise ErrorRepo(_t('repo_fallo', url=url) + ' ' + ' · '.join(errores)
                            + ' ' + _t('repo_pista'))
    except (ErrorRepo, OSError, ValueError) as e:
        for madre in madres:
            try:
                os.rmdir(madre)
            except OSError:
                break
        # ValueError: 'https://servidor:abc/...'
        txt = str(e)
        return {'ok': False, 'contenido': txt if txt.startswith('[') else f"[ERROR] {txt}",
                'ruta': None, 'metodo': None}
    detalle = _t('repo_via_git' if historial else 'repo_via_git_corto') if usado == 'git' \
        else _t('repo_via_zip')
    return {'ok': True, 'ruta': final, 'metodo': usado,
            'contenido': _t('repo_listo', ruta=final.replace('\\', '/'),
                            detalle=detalle + (f", {rama}" if rama else ''))}
