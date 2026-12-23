"""
chispita_core/deshacer.py
=========================
Antes de tocar un archivo se guarda cómo estaba. Sirve para dos cosas:
- si algo falla en el medio de una respuesta, se vuelve atrás y no queda nada a medias;
- "Deshacer lo último", con o sin git instalado.

Las copias van a ~/.chispita/deshacer/<proyecto>/<fecha>/ y no se mezclan con el
proyecto. Cada paso se anota ANTES de hacerlo: si se corta la luz, igual se puede
volver. Lo que se manda a la papelera se recupera desde la papelera, y un repositorio
bajado se borra a mano: eso también se anota, para no deshacer lo anterior sin avisar.
"""

import errno
import hashlib
import json
import os
import shutil
import uuid
from datetime import datetime

from chispita_core.utils import borrar_carpeta

MAX_RESPALDOS = 20              # por proyecto
MAX_PESO = 1024 ** 3            # entre todos los de un proyecto; el último se guarda siempre
PASOS = 'pasos.jsonl'
DESHECHOS = 'deshechos.txt'
AJENOS = ('papelera', 'bajado')


def _base(carpeta):
    clave = os.path.normcase(os.path.realpath(carpeta))
    return os.path.join(os.path.expanduser('~'), '.chispita', 'deshacer',
                        hashlib.md5(clave.encode('utf-8', 'surrogatepass')).hexdigest()[:16])


def _huella(ruta):
    """Para saber si un archivo cambió después. None si no está."""
    if os.path.isdir(ruta) and not os.path.islink(ruta):
        return 'carpeta'
    try:
        h = hashlib.md5()
        with open(ruta, 'rb') as f:
            for parte in iter(lambda: f.read(1 << 20), b''):
                h.update(parte)
        return h.hexdigest()
    except OSError:
        return None


def _rama(carpeta):
    """La versión de git en la que está la carpeta, o None. Se lee del archivo: llamar a git tarda más que todo lo demás."""
    carpeta = os.path.realpath(carpeta)
    while not os.path.lexists(os.path.join(carpeta, '.git')):
        carpeta, antes = os.path.dirname(carpeta), carpeta
        if carpeta == antes:
            return None
    git = os.path.join(carpeta, '.git')
    try:
        if os.path.isfile(git):             # un árbol de trabajo aparte
            with open(git, encoding='utf-8') as f:
                git = os.path.join(carpeta, f.read().partition('gitdir:')[2].strip())
        with open(os.path.join(git, 'HEAD'), encoding='utf-8') as f:
            rama = f.read().partition('ref: refs/heads/')[2].strip()
    except (OSError, ValueError):
        return None
    return rama if rama and not rama.startswith('.') else None


def _peso(ruta):
    if not os.path.isdir(ruta) or os.path.islink(ruta):
        return os.lstat(ruta).st_size
    return sum(os.lstat(os.path.join(r, f)).st_size for r, _, fs in os.walk(ruta) for f in fs)


def llevar(origen, destino):
    """Mueve un archivo o carpeta. O va entero o queda donde estaba."""
    try:
        os.rename(origen, destino)
        return
    except OSError as e:
        if e.errno != errno.EXDEV:      # en otro disco no se puede renombrar: se copia y se borra
            raise
    # Con otro nombre hasta que esté entera: si se corta a la mitad, una copia incompleta no pasa por buena
    parcial = f'{destino}.{uuid.uuid4().hex[:8]}.parcial'
    try:
        if os.path.isdir(origen) and not os.path.islink(origen):
            shutil.copytree(origen, parcial, symlinks=True)
        else:
            shutil.copy2(origen, parcial, follow_symlinks=False)
        os.rename(parcial, destino)
    except BaseException:
        if os.path.lexists(parcial):
            (borrar_carpeta if os.path.isdir(parcial) and not os.path.islink(parcial) else os.remove)(parcial)
        raise
    if os.path.isdir(origen) and not os.path.islink(origen):
        try:
            borrar_carpeta(origen)
        except OSError:                 # algo de adentro está en uso: se completa lo que se llegó a borrar
            shutil.copytree(destino, origen, symlinks=True, dirs_exist_ok=True)
            borrar_carpeta(destino)
            raise
    else:
        try:
            os.remove(origen)
        except OSError:
            os.remove(destino)
            raise


class Respaldo:
    """Lo que hace falta para deshacer una ejecución. No crea nada en el disco hasta el primer cambio."""

    def __init__(self, carpeta):
        self.carpeta = os.path.abspath(carpeta)
        self.dir = None
        self.pasos = []
        self.peso = 0
        self.huellas = {}
        self._diario = None

    def _anotar(self, dato):
        self._diario.write(json.dumps(dato) + '\n')
        self._diario.flush()

    def _soltar(self):
        if self._diario:
            self._diario.close()

    def _paso(self, que, ruta, **mas):
        # Las carpetas que van a aparecer por este paso, para sacarlas al deshacer
        nuevas, madre = [], os.path.dirname(ruta)
        while madre and not os.path.exists(madre):
            nuevas.append(madre)
            madre = os.path.dirname(madre)
        paso = {'que': que, 'ruta': ruta, 'carpetas': nuevas, 'n': len(self.pasos), **mas}
        self._anotar(paso)
        self.pasos.append(paso)

    def _lugar(self):
        if self.dir is None:
            base = _base(self.carpeta)
            lugar = os.path.join(base, datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
            try:
                os.makedirs(lugar)
                self._diario = open(os.path.join(lugar, PASOS), 'a', encoding='utf-8')
            except OSError as e:            # sin copia no se toca nada: no se podría deshacer
                from chispita_core.io import NoSePuede, _t
                raise NoSePuede(_t('undo_sin_copia', ruta=base)) from e
            self.dir = lugar
            self._anotar({'carpeta': self.carpeta, 'fecha': datetime.now().strftime('%Y-%m-%d %H:%M')})
        return os.path.join(self.dir, str(len(self.pasos)))

    def antes_de_escribir(self, ruta, datos):
        """'datos' es lo que se va a escribir: sirve para saber después si alguien más lo cambió."""
        ruta, copia = os.path.abspath(ruta), self._lugar()
        if os.path.islink(ruta):        # lo que se escribe es el archivo al que lleva el enlace
            ruta = os.path.realpath(ruta)
        huella = hashlib.md5(datos).hexdigest()
        if os.path.exists(ruta):
            shutil.copyfile(ruta, copia)
            shutil.copymode(ruta, copia)
            self.peso += os.path.getsize(copia)
            self._paso('escrito', ruta, copia=os.path.basename(copia), huella=huella)
        else:
            self._paso('escrito', ruta, copia=None, huella=huella)
        self.huellas[ruta] = huella

    def borrar(self, ruta):
        """Borrar es llevarlo al respaldo."""
        ruta, copia = os.path.abspath(ruta), self._lugar()
        peso = _peso(ruta)
        self._paso('borrado', ruta, copia=os.path.basename(copia))
        try:
            llevar(ruta, copia)
        except BaseException:
            self.anular()
            raise
        self.peso += peso

    def anular(self):
        """Lo último que se anotó al final no se hizo."""
        self.pasos.pop()
        self._anotar({'anulado': True})

    def movido(self, de, a):
        """Se llama antes de mover, y listo() después; si al final no se movió, al deshacer se saltea."""
        self._lugar()
        if os.path.islink(de):      # si va a parar adonde el mismo enlace apunta, después por ese camino ya no se llega
            a = os.path.join(os.path.realpath(os.path.dirname(a)), os.path.basename(a))
        self._paso('movido', os.path.abspath(a), de=os.path.abspath(de))

    def listo(self):
        self.pasos[-1]['listo'] = True
        self._anotar({'listo': self.pasos[-1]['n']})

    def ajeno(self, cual, ruta):
        """Algo que se hizo y no se deshace desde acá: 'papelera' o 'bajado'."""
        self._lugar()
        self._paso(cual, os.path.abspath(ruta))

    def se_puede(self):
        """Si hay algo que "Deshacer lo último" pueda volver atrás."""
        return any(p['que'] not in AJENOS for p in self.pasos)

    def cerrar(self, commit=False):
        if self.dir is None:
            return
        self._anotar({'huellas': self.huellas, 'commit': commit, 'rama': _rama(self.carpeta)})
        self._anotar({'peso': self.peso})       # al final, para leer solo eso al hacer lugar
        self._soltar()
        _podar(os.path.dirname(self.dir))

    def volver_atras(self):
        """Algo falló a mitad de camino: todo como estaba. Devuelve lo que no se pudo."""
        if self.dir is None:
            return []
        self._soltar()
        fallas, perdidos = _revertir(self.dir, self.pasos, None)
        if not fallas and not any(p['que'] in AJENOS for p in self.pasos):
            _tirar(self.dir)
        return fallas + perdidos


def _tirar(carpeta):
    try:
        borrar_carpeta(carpeta)
    except OSError:
        pass


def _leer(carpeta):
    """{'carpeta', 'fecha', 'pasos', 'huellas', 'peso', 'commit'} de un respaldo, o None si no sirve."""
    datos, deshechos = {'dir': carpeta, 'pasos': [], 'huellas': {}, 'peso': 0, 'commit': False}, []
    try:
        with open(os.path.join(carpeta, PASOS), encoding='utf-8') as f:
            for renglon in f:
                try:
                    dato = json.loads(renglon)
                except ValueError:
                    continue        # quedó a medio escribir
                if 'que' in dato:
                    datos['pasos'].append({'n': len(datos['pasos']), **dato})
                elif 'anulado' in dato:
                    datos['pasos'].pop()
                elif 'listo' in dato:
                    datos['pasos'][dato['listo']]['listo'] = True
                elif 'deshecho' in dato:
                    deshechos.append(dato['deshecho'])
                elif 'avisado' in dato:
                    datos['avisado'] = True
                else:
                    datos.update(dato)
    except (OSError, LookupError):
        return None
    # Lo que ya volvió en un intento anterior no se toca de nuevo: ahora ahí está lo de antes
    datos['sobran'] = []
    for p in [p for n in deshechos for p in datos['pasos'] if p['n'] == n]:
        if p['que'] == 'escrito':
            datos['huellas'].pop(p['ruta'], None)
        datos['sobran'] = _sobran(datos['sobran'], p)
    datos['pasos'] = [p for p in datos['pasos'] if p['n'] not in deshechos]
    return datos if datos['pasos'] else None


def _sobran(antes, p):
    """Las carpetas que Chispita había creado y ya no van, después de deshacer ese paso."""
    volvio = p['ruta'] if p['que'] == 'borrado' else p.get('de')
    return [c for c in antes if not (volvio and _adentro(c, volvio))] + p['carpetas']


def _todos(base):
    try:
        return [os.path.join(base, n) for n in sorted(os.listdir(base), reverse=True) if n[:1].isdigit()]
    except OSError:
        return []


def _peso_anotado(carpeta):
    """Lo que ocupa un respaldo, según su último renglón. Uno que quedó sin terminar no lo dice: se mide."""
    try:
        with open(os.path.join(carpeta, PASOS), 'rb') as f:
            f.seek(max(0, os.path.getsize(f.name) - 60))
            return json.loads(f.read().splitlines()[-1])['peso']
    except (OSError, ValueError, LookupError, TypeError):
        return _peso(carpeta)


def _podar(base):
    peso = 0
    for i, carpeta in enumerate(_todos(base)):
        peso += _peso_anotado(carpeta)
        if i and (i >= MAX_RESPALDOS or peso > MAX_PESO):
            _tirar(carpeta)


def ultimo(carpeta):
    """
    Lo último que se puede deshacer en ese proyecto, o None. En 'despues', los pasos de lo que se hizo después y no se
    deshace desde acá, porque ya se avisó o porque es de otra versión: sin eso, lo anterior pasaría por lo último.
    """
    despues = []
    for r in _todos(_base(carpeta)):
        datos = _leer(r)
        if datos and (datos.get('avisado') or _de_otra_version(carpeta, datos)):
            despues += datos['pasos']
        elif datos:
            return dict(datos, despues=despues)
    return None


def en_otra_version(carpeta):
    """La versión en la que está lo último que hizo, si no es esta; o None."""
    return next((datos['rama'] for datos in map(_leer, _todos(_base(carpeta)))
                 if datos and not datos.get('avisado') and _de_otra_version(carpeta, datos)), None)


def _de_otra_version(carpeta, datos):
    """
    Si eso se hizo en otra versión de git y acá no está como quedó. Deshacerlo desde acá mezclaría las dos, y al volver a la
    otra seguiría hecho y ya sin copia.
    """
    if not datos.get('rama') or datos['rama'] == _rama(carpeta) or _esta_como_quedo(datos):
        return False
    from chispita_core.io import existe_rama
    return existe_rama(carpeta, datos['rama'])


def _esta_como_quedo(datos):
    if any(h and _huella(r) != h for r, h in _como_quedo(datos).items()):
        return False
    for p in datos['pasos']:
        saco = p['ruta'] if p['que'] == 'borrado' else p['de'] if p.get('listo') else None
        if saco and os.path.lexists(saco) and not _lo_puso_chispita(saco, datos):
            return False
        if p.get('listo') and not os.path.lexists(p['ruta']) and not any(
                _se_tocan(p['ruta'], r) for q in datos['pasos'] if q['n'] > p['n'] for r in (q['ruta'], q.get('de') or q['ruta'])):
            return False
    return True


def resumen(datos):
    """Qué va a pasar al deshacer: {'vuelven', 'se_van', 'cambiados'}, rutas relativas y sin repetir. En 'papelera' y
    'bajado' va lo que se hizo y no se deshace desde acá; en 'despues', eso mismo pero de ejecuciones posteriores."""
    raiz = datos.get('carpeta') or ''

    def corta(ruta):
        try:
            rel = os.path.relpath(ruta, raiz)
        except ValueError:              # otro disco
            rel = ruta
        return (ruta if rel.startswith('..') else rel).replace('\\', '/')
    antes = {}                          # lo que valía antes de todo es lo del primer paso de cada ruta
    for p in datos['pasos']:
        if p['que'] == 'movido':
            if os.path.lexists(p['ruta']):
                antes.setdefault(p['de'], True)
                antes.setdefault(p['ruta'], False)
        elif p['que'] not in AJENOS:
            antes.setdefault(p['ruta'], p['copia'] is not None)
    copias = {p['ruta']: os.path.join(datos['dir'], p['copia']) for p in datos['pasos'] if p['que'] == 'escrito' and p['copia'] is not None}
    # Si ya está como antes no hay nada que guardar aparte
    cambiados = [r for r, h in _como_quedo(datos).items() if h and _huella(r) not in (h, None)
                 and not (r in copias and _huella(r) == _huella(copias[r]))]
    cambiados += [r for r in dict.fromkeys(p['ruta'] for p in datos['pasos'] if p['que'] == 'borrado')
                  if os.path.lexists(r) and r not in cambiados and not _lo_puso_chispita(r, datos)]
    return {'vuelven': [corta(r) for r, estaba in antes.items() if estaba],
            'se_van': [corta(r) for r, estaba in antes.items() if not estaba and os.path.lexists(r)],
            'cambiados': [corta(r) for r in cambiados],
            'despues': [corta(p['ruta']) for p in datos.get('despues', ())],
            **{cual: [corta(p['ruta']) for p in datos['pasos'] if p['que'] == cual] for cual in AJENOS}}


def _lo_puso_chispita(ruta, datos):
    """Si lo que hay donde se había borrado algo es solo de Chispita: borrar una carpeta y crear un archivo adentro no es un
    cambio de la persona."""
    escritos, puestos = _como_quedo(datos), []
    for p in datos['pasos']:
        if p['que'] == 'borrado':
            puestos = [r for r in puestos if not _adentro(r, p['ruta'])]
        elif p['que'] == 'movido' and p.get('listo'):
            puestos = [p['ruta'] + r[len(p['de']):] if _adentro(r, p['de']) else r for r in puestos] + [p['ruta']]

    def suyo(r):
        return r in escritos or any(_adentro(r, x) for x in puestos)
    if suyo(ruta) or not os.path.isdir(ruta) or os.path.islink(ruta):
        return suyo(ruta)
    return all(suyo(os.path.join(c, n)) for c, _, fs in os.walk(ruta) for n in fs)


def _adentro(ruta, carpeta):
    ruta, carpeta = os.path.normcase(ruta), os.path.normcase(carpeta)
    return ruta == carpeta or ruta.startswith(carpeta + os.sep)


def _como_quedo(datos):
    """{ruta: huella} de lo que Chispita escribió, en el lugar donde terminó: pudo moverse después."""
    if not any('huella' in p for p in datos['pasos']):
        return datos['huellas']             # una copia de antes, que las guardaba de otra forma
    donde = {}
    for p in datos['pasos']:
        if p['que'] == 'escrito':
            donde[p['ruta']] = p.get('huella')
        elif p['que'] == 'borrado':
            donde = {r: h for r, h in donde.items() if not _adentro(r, p['ruta'])}
        elif p['que'] == 'movido' and p.get('listo'):
            donde = {p['ruta'] + r[len(p['de']):] if _adentro(r, p['de']) else r: h for r, h in donde.items()}
    return donde


def _se_tocan(a, b):
    a, b = os.path.normcase(a), os.path.normcase(b)
    return a == b or a.startswith(b + os.sep) or b.startswith(a + os.sep)


def _revertir(carpeta, pasos, huellas, sobran=()):
    """
    Deshace los pasos, del último al primero. Devuelve (fallas, perdidos): con una falla se puede repetir, y sigue por
    donde quedó; lo perdido (la copia o el archivo movido ya no están) no tiene vuelta. Sin 'huellas' (None) se está
    volviendo atrás en el momento: no hay cambios de la persona que cuidar. 'sobran': carpetas de Chispita que en un intento
    anterior no se pudieron sacar, porque adentro quedaba algo trabado.
    """
    def vaciar():
        for c in sobran:
            try:
                os.rmdir(c)
            except OSError:
                pass                                # queda algo adentro
    fallas, perdidos, huellas, trabadas = [], [], None if huellas is None else dict(huellas), []
    try:
        diario = open(os.path.join(carpeta, PASOS), 'a', encoding='utf-8')
        diario.write('\n')              # por si el último renglón quedó a medio escribir
    except OSError as e:
        return [(carpeta, e)], []
    with diario:
        for p in reversed(pasos):
            if p['que'] in AJENOS:
                continue
            rutas = [p['ruta']] + ([p['de']] if 'de' in p else [])
            if any(_se_tocan(r, t) for r in rutas for t in trabadas):
                trabadas += rutas           # va después de algo que no se pudo: se hace en el próximo intento, en orden
                continue
            try:
                perdido = _revertir_uno(carpeta, p, huellas, [q['ruta'] for q in pasos if q['que'] == 'movido' and q['n'] < p['n']])
            except OSError as e:
                fallas.append((p['ruta'], e))
                trabadas += rutas
                continue
            if perdido:
                perdidos.append((perdido, None))
            diario.write(json.dumps({'deshecho': p['n']}) + '\n')
            diario.flush()
            sobran = _sobran(sobran, p)
            vaciar()
    return fallas, perdidos


def _revertir_uno(carpeta, p, huellas, movidas=()):
    """Deshace un paso. Devuelve la ruta que ya no se puede devolver, o None."""
    ruta, n = p['ruta'], p['n']
    copia = os.path.join(carpeta, p['copia']) if p.get('copia') is not None else None
    if p['que'] == 'movido':
        if not os.path.lexists(ruta):
            return None if os.path.lexists(p['de']) else p['de']
        if os.path.lexists(p['de']) and not _mismo(ruta, p['de']):
            if not p.get('listo'):
                return None                     # no llegó a moverse
            _apartar(carpeta, p['de'], n)       # después apareció otro con ese nombre
        os.makedirs(os.path.dirname(p['de']), exist_ok=True)
        llevar(ruta, p['de'])
    elif p['que'] == 'borrado':
        if not os.path.lexists(copia):
            return None if os.path.lexists(ruta) else ruta
        if os.path.lexists(ruta):               # después apareció otro con ese nombre
            _apartar(carpeta, ruta, n)
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        llevar(copia, ruta)
    else:
        if copia is not None and not os.path.exists(copia):
            return ruta
        if copia is not None and not os.path.lexists(ruta) and any(
                (ruta == m or ruta.startswith(m + os.sep)) and not os.path.lexists(m) for m in movidas):
            # La carpeta que se había movido ya no está donde quedó: hacerla de nuevo con este solo archivo la haría pasar por entera
            destino = os.path.join(_guardados(carpeta), str(n))
            os.makedirs(destino, exist_ok=True)
            shutil.copy2(copia, os.path.join(destino, os.path.basename(ruta)))
            return ruta
        huella = None if huellas is None else p.get('huella') or huellas.pop(ruta, None)
        # Lo que la persona le hizo después no se pierde
        if huella and _huella(ruta) not in (huella, None, _huella(copia) if copia is not None else None):
            _apartar(carpeta, ruta, n, copiar=copia is not None)
        if copia is not None:
            os.makedirs(os.path.dirname(ruta), exist_ok=True)
            shutil.copyfile(copia, ruta)
            shutil.copymode(copia, ruta)
        elif os.path.lexists(ruta):
            os.remove(ruta)
    return None


def _mismo(a, b):
    """En Windows, 'Foto.jpg' y 'foto.jpg' son el mismo archivo."""
    try:
        return os.path.samefile(a, b) and os.path.normcase(a) == os.path.normcase(b)
    except OSError:
        return False


def _guardados(carpeta):
    return os.path.join(os.path.dirname(carpeta), 'guardado-' + os.path.basename(carpeta))


def _apartar(carpeta, ruta, n, copiar=False):
    destino, vez = os.path.join(_guardados(carpeta), str(n)), 1
    while os.path.lexists(os.path.join(destino, os.path.basename(ruta))):       # lo que se apartó en un intento anterior
        vez += 1
        destino = os.path.join(_guardados(carpeta), f'{n}-{vez}')
    os.makedirs(destino, exist_ok=True)
    destino = os.path.join(destino, os.path.basename(ruta))
    if copiar:
        shutil.copy2(ruta, destino)
    else:
        llevar(ruta, destino)


def deshacer(carpeta, cual=None):
    """
    Si 'cual' (el 'dir' que se le mostró a la persona) ya no es lo último, no toca nada y devuelve {'cambio': True}.
    Deshace la última ejecución en esa carpeta. Devuelve None si no hay nada, o
    {'resumen', 'fallas': [(ruta, error)], 'perdidos': [ruta], 'guardado': carpeta o None, 'commit', 'solo_ajeno', 'quedan',
    'dir'}.
    Con fallas (un archivo abierto, por ejemplo) se puede volver a intentar. 'solo_ajeno': no había nada que se deshaga
    desde acá (una papelera, un repositorio bajado); queda dicho, y la próxima vez se deshace lo anterior.
    """
    datos = ultimo(carpeta)
    if datos is None:
        return None
    if cual and datos['dir'] != cual:
        return {'cambio': True}
    que = resumen(datos)
    fallas, perdidos = _revertir(datos['dir'], datos['pasos'], datos['huellas'], datos['sobran'])
    guardado = _guardados(datos['dir'])
    solo_ajeno = es_solo_ajeno(datos)
    if not fallas:
        (ya_avisado if solo_ajeno else olvidar)(datos)
    return {'resumen': que, 'fallas': fallas, 'perdidos': [r for r, _ in perdidos], 'commit': datos['commit'],
            'solo_ajeno': solo_ajeno, 'dir': datos['dir'],
            'quedan': not fallas and ultimo(carpeta) is not None,
            'guardado': guardado if os.path.isdir(guardado) else None}


def es_solo_ajeno(datos):
    return all(p['que'] in AJENOS for p in datos['pasos'])


def ya_avisado(datos):
    """Ya se dijo que eso no se deshace desde acá: el próximo "Deshacer lo último" va al anterior, y lo aclara."""
    try:
        with open(os.path.join(datos['dir'], PASOS), 'a', encoding='utf-8') as f:
            f.write('\n' + json.dumps({'avisado': True}) + '\n')
    except OSError:
        pass


def se_deshizo(carpeta, nombre):
    """Si ese respaldo (el nombre de su carpeta) se deshizo del todo, desde donde sea."""
    try:
        with open(os.path.join(_base(carpeta), DESHECHOS), encoding='utf-8') as f:
            return nombre in f.read().split()
    except OSError:
        return False


def olvidar(datos):
    """Saca ese respaldo de la lista: el próximo "Deshacer lo último" va al anterior."""
    try:
        with open(os.path.join(os.path.dirname(datos['dir']), DESHECHOS), 'a', encoding='utf-8') as f:
            f.write(os.path.basename(datos['dir']) + '\n')
    except OSError:
        pass
    try:
        with open(os.path.join(datos['dir'], PASOS), 'a', encoding='utf-8') as f:
            f.write(''.join(json.dumps({'deshecho': p['n']}) + '\n' for p in datos['pasos']))
    except OSError:
        pass
    _tirar(datos['dir'])
