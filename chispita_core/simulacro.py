"""
chispita_core/simulacro.py
==========================
La carpeta como quedaría, sin tocarla. Hace los cambios en memoria y en orden: así se sabe si TODA la respuesta se puede
aplicar antes de tocar el primer archivo, y un ensayo dice lo mismo que va a pasar de verdad.
"""

import os

from chispita_core.i18n import translator
from chispita_core.io import (
    NoEsta, NoSePuede, calcular_creacion, calcular_reemplazo, codificar, datos_de_creacion, leer_con_codificacion, limpiar_ruta,
    quedo_mucho_mas_corto, revisar_que_se_pueda_escribir
)
from chispita_core.utils import es_intocable

BAJADO = object()       # algo que va a estar, y todavía no se sabe qué tiene


def tapa(carpeta, ruta):
    """Si 'ruta' es esa carpeta o está adentro."""
    return ruta == carpeta or ruta.startswith(carpeta + os.sep)


def _entra(texto, codificacion):
    try:
        texto.encode(codificacion)
        return True
    except UnicodeEncodeError:
        return False


class _Peso:
    """Lo que hace falta de un os.stat para un archivo que todavía no existe."""

    def __init__(self, bytes_):
        import time
        self.st_size = bytes_
        self.st_mtime = self.st_atime = self.st_ctime = time.time()


class Simulacro:
    def __init__(self):
        self.textos = {}    # ruta completa -> (texto, codificación) que tendría, o None si ya no estaría
        self.movidos = {}   # ruta completa -> dónde está hoy en el disco lo que un paso anterior deja ahí
        self.como = {}      # ruta completa -> cómo se escribe de verdad (en Windows se comparan en minúsculas)
        self.antes = {}     # lo que hay en el disco, para reconocer dos cambios que se pisan
        self.no_movidos = []    # lo que había que mover y no se va a mover: borrarlo sería perderlo
        self.editados = set()   # lo que escribe o borra un paso, para comprobar al final que quedó así
        self.cortos = {}        # ruta -> (renglones antes, renglones ahora)
        self.recodificados = {}     # ruta -> la letra que obligó a cambiarle el formato de texto
        self.madres = set()     # carpetas que seguro están, porque un paso anterior puso algo ahí: también si después quedó vacía
        self.sin_enlace = set()     # enlaces que un paso anterior borró o movió
        self._carpetas = {}

    # --- Qué hay ---

    def clave(self, ruta, seguir=False):
        """La ruta completa, sin enlaces en el camino: la misma carpeta se puede nombrar de dos maneras."""
        completa = os.path.abspath(limpiar_ruta(ruta))
        madre, nombre = os.path.split(completa)
        completa = os.path.join(self._de_verdad(madre), nombre)
        if seguir and os.path.islink(completa) and os.path.normcase(completa) not in self.sin_enlace:
            completa = os.path.realpath(completa)
        clave = os.path.normcase(completa)
        self.como.setdefault(clave, completa)
        return clave

    def _de_verdad(self, carpeta):
        """La carpeta sin enlaces en el camino. Los que un paso anterior borró o movió ya no llevan a ningún lado."""
        if carpeta not in self._carpetas:
            madre, nombre = os.path.split(carpeta)
            if not self.sin_enlace or madre == carpeta:
                self._carpetas[carpeta] = os.path.realpath(carpeta)
            else:
                completa = os.path.join(self._de_verdad(madre), nombre)
                self._carpetas[carpeta] = os.path.realpath(completa) if (
                    os.path.normcase(completa) not in self.sin_enlace and os.path.islink(completa)) else completa
        return self._carpetas[carpeta]

    def _si_era_enlace(self, clave):
        if clave not in self.sin_enlace and os.path.islink(self.como.get(clave, clave)):
            self.sin_enlace.add(clave)
            self._carpetas.clear()

    def foto(self):
        return (set(self.sin_enlace), dict(self.textos), dict(self.movidos), set(self.editados), set(self.madres), dict(self.cortos), dict(self.recodificados))

    def volver_a(self, foto):
        self.sin_enlace, self.textos, self.movidos, self.editados, self.madres, self.cortos, self.recodificados = foto
        self._carpetas.clear()

    def _estado(self, clave):
        """True/False si estaría o no por algún paso anterior; None si hay que mirar en el disco."""
        actual = clave
        while True:
            if actual in self.textos:
                return self.textos[actual] is not None and actual == clave
            if actual in self.movidos:
                return None if self.movidos[actual] is not BAJADO else actual == clave
            madre = os.path.dirname(actual)
            if madre == actual:
                return None
            actual = madre

    def _en_disco(self, clave):
        """Dónde está hoy lo que después de mover estaría en 'clave'."""
        actual = clave
        while actual not in self.movidos:
            madre = os.path.dirname(actual)
            if madre == actual:
                return self.como.get(clave, clave)
            actual = madre
        return clave if self.movidos[actual] is BAJADO else self.movidos[actual] + clave[len(actual):]

    def _puestos(self, clave):
        """Lo que dejaron ahí adentro los pasos anteriores."""
        if clave not in self.madres:
            return []
        return [r for r in [*(r for r, t in self.textos.items() if t is not None), *self.movidos] if r != clave and tapa(clave, r)]

    def _existe(self, clave):
        esta = self._estado(clave)
        return bool(os.path.lexists(self._en_disco(clave)) if esta is None else esta) or clave in self.madres

    def existe(self, ruta):
        return self._existe(self.clave(ruta))

    def es_carpeta(self, ruta):
        clave = self.clave(ruta)
        return clave in self.madres or self._estado(clave) is None and os.path.isdir(self._en_disco(clave))

    def es_enlace(self, ruta):
        clave = self.clave(ruta)
        return self._estado(clave) is None and os.path.islink(self._en_disco(clave))

    def stat(self, ruta):
        clave = self.clave(ruta)
        if self.textos.get(clave):
            return _Peso(len(self.textos[clave][0].encode(self.textos[clave][1], 'replace')))
        return os.stat(self._en_disco(clave))

    def recorrer(self, base, seguir=False):
        """Lo mismo que os.walk, sobre la carpeta como quedaría."""
        if not self.textos and not self.movidos:
            yield from os.walk(base, topdown=True, followlinks=seguir)
            return
        clave = self.clave(base)
        nombres = {}                # nombre -> si es una carpeta
        if self._estado(clave) is None:
            try:
                with os.scandir(self._en_disco(clave)) as entradas:
                    nombres = {e.name: e.is_dir() for e in entradas
                               if self._estado(os.path.normcase(os.path.join(clave, e.name))) is not False}
            except OSError:
                pass
        for r in self._puestos(clave):
            nombre, _, mas = self.como.get(r, r)[len(clave):].strip(os.sep).partition(os.sep)
            nombres[nombre] = bool(mas) or self.textos.get(r) is None and (self.movidos[r] is BAJADO or os.path.isdir(self.movidos[r]))
        for r in self.madres:
            if os.path.dirname(r) == clave and r != clave:
                nombres[os.path.basename(self.como.get(r, r))] = True
        dirs, files = sorted(n for n, c in nombres.items() if c), sorted(n for n, c in nombres.items() if not c)
        yield base, dirs, files
        for d in dirs:
            if seguir or not self.es_enlace(os.path.join(base, d)):
                yield from self.recorrer(os.path.join(base, d), seguir)

    # --- Qué cambia ---

    def _poner(self, clave):
        madre = os.path.dirname(clave)
        while madre not in self.madres and madre != os.path.dirname(madre):
            self.madres.add(madre)
            self.como.setdefault(madre, os.path.dirname(self.como.get(clave, clave)))
            clave, madre = madre, os.path.dirname(madre)

    def _vaciar(self, clave):
        """Ahí ya no queda nada."""
        for r in [r for r in [*self.textos, *self.movidos] if tapa(clave, r)]:
            self.textos.pop(r, None)
            self.movidos.pop(r, None)
        self.editados -= {r for r in self.editados if tapa(clave, r)}
        self.madres -= {r for r in self.madres if tapa(clave, r)}
        self._si_era_enlace(clave)
        self.textos[clave] = None
        self.editados.add(clave)

    def _leer(self, clave):
        if self.textos.get(clave):
            return self.textos[clave]
        real = self._en_disco(clave)
        if self._estado(clave) is not None or not os.path.exists(real):
            if clave in self.madres:
                raise NoSePuede(translator.get('io_es_carpeta'))
            raise NoEsta(translator.get('io_no_existe'))
        revisar_que_se_pueda_escribir(real)
        leido = self.antes[clave] = leer_con_codificacion(real)
        return leido

    def crear(self, ruta, contenido):
        if not ruta or ruta.endswith(('/', '\\')):
            raise NoSePuede(translator.get('io_sin_ruta'))
        clave = self.clave(ruta, seguir=True)
        anterior = None
        try:
            anterior = self._leer(clave)
        except NoEsta:
            pass
        except NoSePuede:
            if self.es_carpeta(ruta):
                raise
        if clave in self.madres:
            raise NoSePuede(translator.get('io_es_carpeta'))
        if self.en_el_medio(clave):
            raise NoSePuede(translator.get('io_archivo_en_el_medio'))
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
        self.recodificados.pop(ruta, None)
        if corto:
            self.cortos[ruta] = corto
        codificacion = anterior[1] if anterior else 'utf-8'
        if not _entra(final, codificacion):
            self.recodificados[ruta] = next(c for c in final if not _entra(c, codificacion))
            codificacion = 'utf-8'
        self.movidos.pop(clave, None)
        self.textos[clave] = final, codificacion
        self._poner(clave)
        self.editados.add(clave)

    def en_el_medio(self, ruta):
        """Si alguna de las carpetas de esa ruta es en realidad un archivo."""
        carpeta = os.path.dirname(self.clave(ruta))
        while carpeta not in self.madres and carpeta != os.path.dirname(carpeta):
            if self.textos.get(carpeta) or self._estado(carpeta) is None and os.path.isfile(self._en_disco(carpeta)):
                return True
            carpeta = os.path.dirname(carpeta)
        return False

    def reemplazar(self, ruta, viejo, nuevo):
        if not ruta:
            raise NoSePuede(translator.get('io_sin_ruta'))
        clave = self.clave(ruta, seguir=True)
        texto, codificacion = self._leer(clave)
        final = calcular_reemplazo(texto, viejo, nuevo, ruta, antes=self.antes.get(clave, (None,))[0])
        codificar(final, codificacion)
        self.movidos.pop(clave, None)
        self.textos[clave] = final, codificacion
        self._poner(clave)
        self.editados.add(clave)

    def eliminar(self, ruta):
        clave = self.clave(ruta)
        if not self._existe(clave):
            raise NoEsta(translator.get('io_no_existe'))
        if es_intocable(clave):
            raise NoSePuede(translator.get('ops_d_intocable'))
        self.revisar_borrado(clave)
        self._vaciar(clave)

    def revisar_borrado(self, clave):
        """Frena si se va a llevar algo que había que salvar: lo que no se pudo mover, o lo que esta misma respuesta puso."""
        for r in self.no_movidos:
            if tapa(clave, r):
                raise NoSePuede(translator.get('cli_no_se_movio').format(ruta=os.path.basename(r)))
        for r in self._puestos(clave):
            raise NoSePuede(translator.get('cli_borra_lo_nuevo').format(ruta=os.path.basename(r)))

    def tirar(self, ruta):
        clave = self.clave(ruta)
        self.revisar_borrado(clave)
        self._vaciar(clave)

    def mover(self, de, a):
        """Lleva todo lo que hay en 'de', también lo que pasos anteriores cambiaron adentro."""
        origen, destino, escrito = self.clave(de), self.clave(a), os.path.abspath(limpiar_ruta(a))
        self.como[destino] = os.path.join(os.path.dirname(self.como[destino]), os.path.basename(escrito))
        if origen == destino:                   # solo cambian las mayúsculas
            return
        real = self._en_disco(origen) if self._estado(origen) is None else None
        adentro = [r for r in {*self.textos, *self.movidos, *self.editados} if tapa(origen, r)]
        valores = [(r, self.textos.pop(r, BAJADO), self.movidos.pop(r, None), r in self.editados) for r in adentro]
        self.editados -= set(adentro)
        carpetas = {r for r in self.madres if tapa(origen, r)}
        self.madres -= carpetas
        self._si_era_enlace(origen)
        if real and os.path.lexists(real):
            self.textos.pop(destino, None)      # si no, sigue anotado que lo que hay hoy ahí en el disco ya no estará
            self.movidos[destino] = real
        for r, texto, movido, editado in valores:
            nueva = destino + r[len(origen):]
            self.como[nueva] = self.como[destino] + self.como.get(r, r)[len(origen):]
            if texto is not BAJADO:
                self.textos[nueva] = texto
                if texto is not None:
                    self.movidos.pop(nueva, None)
            if movido is not None and r != origen:
                self.movidos[nueva] = movido
            if editado:
                self.editados.add(nueva)
            if self.textos.get(nueva) is not None or nueva in self.movidos:
                self._poner(nueva)
        for r in carpetas:
            self.madres.add(destino + r[len(origen):])
            self.como[destino + r[len(origen):]] = self.como[destino] + self.como.get(r, r)[len(origen):]
        self._poner(destino)
        self.textos[origen] = None
        self.editados.add(origen)

    def bajar(self, ruta):
        """Ahí va a quedar un repositorio que todavía no se bajó."""
        clave = self.clave(ruta)
        self._vaciar(clave)
        del self.textos[clave]
        self.editados.discard(clave)
        self.movidos[clave] = BAJADO
        self._poner(clave)

    def comprobar(self):
        """Lo que no quedó en el disco como se había calculado: [ruta]. Es la última palabra antes de decir que salió bien."""
        mal = []
        for clave in self.editados:
            ruta = self.como.get(clave, clave)
            esperado = self.textos.get(clave)
            try:
                if esperado:
                    with open(ruta, 'rb') as f:
                        bien = f.read() == esperado[0].encode(esperado[1])
                else:
                    bien = os.path.lexists(ruta) == (clave in self.movidos or clave in self.madres)
            except OSError:
                bien = False
            if not bien:
                try:
                    ruta = os.path.relpath(ruta, os.path.realpath('.'))
                except ValueError:          # otro disco
                    pass
                mal.append(ruta.replace('\\', '/'))
        return sorted(mal)
