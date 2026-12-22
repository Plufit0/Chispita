"""
chispita_core/deshacer.py
=========================
Antes de tocar un archivo se guarda cómo estaba. Sirve para dos cosas:
- si algo falla en el medio de una respuesta, se vuelve atrás y no queda nada a medias;
- "Deshacer lo último", con o sin git instalado.

Las copias van a ~/.chispita/deshacer/<proyecto>/<fecha>/ y no se mezclan con el
proyecto. Cada paso se anota ANTES de hacerlo: si se corta la luz, igual se puede
volver. Lo que se manda a la papelera se recupera desde la papelera.
"""

import errno
import hashlib
import json
import os
import shutil
from datetime import datetime

from chispita_core.utils import borrar_carpeta

MAX_RESPALDOS = 20              # por proyecto
MAX_PESO = 1024 ** 3            # entre todos los de un proyecto; el último se guarda siempre
PASOS = 'pasos.jsonl'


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


def _peso(ruta):
    if not os.path.isdir(ruta) or os.path.islink(ruta):
        return os.lstat(ruta).st_size
    return sum(os.lstat(os.path.join(r, f)).st_size for r, _, fs in os.walk(ruta) for f in fs)


def _llevar(origen, destino):
    """Mueve un archivo o carpeta. O va entero o queda donde estaba."""
    try:
        os.rename(origen, destino)
        return
    except OSError as e:
        if e.errno != errno.EXDEV:      # en otro disco no se puede renombrar: se copia y se borra
            raise
    if os.path.isdir(origen) and not os.path.islink(origen):
        shutil.copytree(origen, destino, symlinks=True)
        try:
            borrar_carpeta(origen)
        except OSError:                 # algo de adentro está en uso: se completa lo que se llegó a borrar
            shutil.copytree(destino, origen, symlinks=True, dirs_exist_ok=True)
            borrar_carpeta(destino)
            raise
    else:
        shutil.copy2(origen, destino, follow_symlinks=False)
        os.remove(origen)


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
        paso = {'que': que, 'ruta': ruta, 'carpetas': nuevas, **mas}
        self._anotar(paso)
        self.pasos.append(paso)

    def _lugar(self):
        if self.dir is None:
            base = _base(self.carpeta)
            self.dir = os.path.join(base, datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
            os.makedirs(self.dir)
            self._diario = open(os.path.join(self.dir, PASOS), 'a', encoding='utf-8')
            self._anotar({'carpeta': self.carpeta, 'fecha': datetime.now().strftime('%Y-%m-%d %H:%M')})
        return os.path.join(self.dir, str(len(self.pasos)))

    def antes_de_escribir(self, ruta, datos):
        """'datos' es lo que se va a escribir: sirve para saber después si alguien más lo cambió."""
        ruta, copia = os.path.abspath(ruta), self._lugar()
        if os.path.exists(ruta):
            shutil.copyfile(ruta, copia)
            shutil.copymode(ruta, copia)
            self.peso += os.path.getsize(copia)
            self._paso('escrito', ruta, copia=os.path.basename(copia))
        else:
            self._paso('escrito', ruta, copia=None)
        self.huellas[ruta] = hashlib.md5(datos).hexdigest()

    def borrar(self, ruta):
        """Borrar es llevarlo al respaldo."""
        ruta, copia = os.path.abspath(ruta), self._lugar()
        peso = _peso(ruta)
        self._paso('borrado', ruta, copia=os.path.basename(copia))
        try:
            _llevar(ruta, copia)
        except BaseException:
            self.pasos.pop()
            self._anotar({'anulado': True})
            raise
        self.peso += peso

    def movido(self, de, a):
        """Se llama antes de mover; si al final no se movió, al deshacer se saltea."""
        self._lugar()
        self._paso('movido', os.path.abspath(a), de=os.path.abspath(de))

    def cerrar(self, commit=False):
        if self.dir is None:
            return
        self._anotar({'huellas': self.huellas, 'commit': commit})
        self._anotar({'peso': self.peso})       # al final, para leer solo eso al hacer lugar
        self._soltar()
        _podar(os.path.dirname(self.dir))

    def volver_atras(self):
        """Algo falló a mitad de camino: todo como estaba. Devuelve lo que no se pudo."""
        if self.dir is None:
            return []
        self._soltar()
        fallas = _revertir(self.dir, self.pasos, {})
        if not fallas:
            _tirar(self.dir)
        return fallas


def _tirar(carpeta):
    try:
        borrar_carpeta(carpeta)
    except OSError:
        pass


def _leer(carpeta):
    """{'carpeta', 'fecha', 'pasos', 'huellas', 'peso', 'commit'} de un respaldo, o None si no sirve."""
    datos = {'dir': carpeta, 'pasos': [], 'huellas': {}, 'peso': 0, 'commit': False}
    try:
        with open(os.path.join(carpeta, PASOS), encoding='utf-8') as f:
            for renglon in f:
                try:
                    dato = json.loads(renglon)
                except ValueError:
                    break           # el último quedó a medio escribir
                if 'que' in dato:
                    datos['pasos'].append(dato)
                elif 'anulado' in dato:
                    datos['pasos'].pop()
                else:
                    datos.update(dato)
    except OSError:
        return None
    return datos if datos['pasos'] else None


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
    """Lo último que se puede deshacer en ese proyecto, o None."""
    for r in _todos(_base(carpeta)):
        datos = _leer(r)
        if datos:
            return datos
    return None


def resumen(datos):
    """Qué va a pasar al deshacer: {'vuelven', 'se_van', 'cambiados'}, rutas relativas y sin repetir."""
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
        else:
            antes.setdefault(p['ruta'], p['copia'] is not None)
    cambiados = [r for r, h in datos['huellas'].items() if h and _huella(r) not in (h, None)]
    cambiados += [p['ruta'] for p in datos['pasos'] if p['que'] == 'borrado' and not datos['huellas'].get(p['ruta'])
                  and os.path.lexists(p['ruta'])]
    return {'vuelven': [corta(r) for r, estaba in antes.items() if estaba],
            'se_van': [corta(r) for r, estaba in antes.items() if not estaba and os.path.lexists(r)],
            'cambiados': [corta(r) for r in cambiados]}


def _revertir(carpeta, pasos, huellas):
    """Deshace los pasos, del último al primero. Se puede repetir: lo que ya volvió se saltea."""
    fallas, huellas = [], dict(huellas)
    for n, p in reversed(list(enumerate(pasos))):
        ruta = p['ruta']
        copia = os.path.join(carpeta, p['copia']) if p.get('copia') is not None else None
        try:
            if p['que'] == 'movido':
                if os.path.lexists(ruta) and not os.path.lexists(p['de']):
                    os.makedirs(os.path.dirname(p['de']), exist_ok=True)
                    _llevar(ruta, p['de'])
            elif p['que'] == 'borrado':
                if os.path.lexists(copia):
                    if os.path.lexists(ruta):       # después apareció otro con ese nombre
                        _apartar(carpeta, ruta, n)
                    os.makedirs(os.path.dirname(ruta), exist_ok=True)
                    _llevar(copia, ruta)
            else:
                huella = huellas.pop(ruta, None)
                if huella and _huella(ruta) not in (huella, None):      # lo que la persona le hizo después no se pierde
                    _apartar(carpeta, ruta, n, copiar=copia is not None)
                if copia is not None:
                    os.makedirs(os.path.dirname(ruta), exist_ok=True)
                    shutil.copyfile(copia, ruta)
                    shutil.copymode(copia, ruta)
                elif os.path.lexists(ruta):
                    os.remove(ruta)
        except OSError as e:
            fallas.append((ruta, e))
            continue
        for madre in p['carpetas']:
            try:
                os.rmdir(madre)
            except OSError:
                break                               # quedó algo adentro: no es de Chispita
    return fallas


def _guardados(carpeta):
    return os.path.join(os.path.dirname(carpeta), 'guardado-' + os.path.basename(carpeta))


def _apartar(carpeta, ruta, n, copiar=False):
    destino = os.path.join(_guardados(carpeta), str(n))
    os.makedirs(destino, exist_ok=True)
    destino = os.path.join(destino, os.path.basename(ruta))
    if copiar:
        shutil.copy2(ruta, destino)
    else:
        _llevar(ruta, destino)


def deshacer(carpeta):
    """
    Deshace la última ejecución en esa carpeta. Devuelve None si no hay nada, o
    {'resumen', 'fallas': [(ruta, error)], 'guardado': carpeta o None, 'commit'}.
    Con fallas (un archivo abierto, por ejemplo) se puede volver a intentar.
    """
    datos = ultimo(carpeta)
    if datos is None:
        return None
    que = resumen(datos)
    fallas = _revertir(datos['dir'], datos['pasos'], datos['huellas'])
    guardado = _guardados(datos['dir'])
    if not fallas:
        _tirar(datos['dir'])
    return {'resumen': que, 'fallas': fallas, 'commit': datos['commit'],
            'guardado': guardado if os.path.isdir(guardado) else None}
