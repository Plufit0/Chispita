"""
Respuestas de chatbot armadas al azar, con los errores que cometen de verdad. De cada una se sabe qué se quiso pedir, y se
compara lo que Chispita dijo con lo que pasó en la carpeta (docs/NUNCA_MENTIR.md):
- si dice que salió bien, la carpeta quedó exactamente como se pidió;
- si frena, no tocó nada;
- diga lo que diga, no cambió nada que la respuesta no nombre;
- una respuesta bien escrita, aunque venga con adornos, anda.
Para probar muchas más:  python pruebas/test_al_azar.py 20000
"""
import os
import random
import shutil
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import chispita  # noqa: E402
from chispita_core import deshacer, ops  # noqa: E402
from chispita_core.i18n import translator  # noqa: E402

FIN, OLD, NEW = '<<<' + 'END>>>', '<<<' + 'OLD>>>', '<<<' + 'NEW>>>'


def codigo(n):
    return ''.join(f'def f{i}(a):\n    total = a * {i}0\n    if total > 100:\n        return {i}\n    return total\n\n\n' for i in range(n))


BASE = {'app.py': 'import os\n\n\n' + codigo(6), 'src/uno.py': codigo(3), 'src/dos.py': 'VALOR = 80\nPUERTO = 8080\n', 'src/sub/tres.py': 'x = 1\n',
        'logs/a.tmp': 'a', 'logs/b.tmp': 'b', 'logs/importante.txt': 'no borrar\n', 'docs/leeme.md': '# Título\n\nTexto.\n\n- uno\n- dos\n',
        'fotos/1.jpg': 'uno', 'fotos/2.jpg': 'dos', 'web/index.html': '<html>\n  <body>\n    <p>Hola</p>\n  </body>\n</html>\n',
        'windows.txt': 'uno\r\ndos\r\ntres\r\n', 'viejo.py': 'nada = 0\n'}


class Imposible(Exception):
    """No hay forma de cumplir lo pedido tal como vino: tiene que decir que no salió bien."""


class Respuesta:
    def __init__(self, azar):
        self.azar, self.esperado, self.nombrado = azar, dict(BASE), set()
        self.partes, self.posible, self.limpia, self.que, self.puestos = [], True, True, [], []

    # Lo que se pide: cambia 'esperado' y devuelve (comando, ruta, cuerpo)
    def crear(self):
        ruta = self.azar.choice(['nuevo.py', 'src/nuevo.py', 'a/b/c.txt', 'con espacio.txt', 'app.py', 'src/dos.py', 'docs/leeme.md'])
        texto = self.azar.choice(['x = 1', codigo(7), '# Notas\n\n---\n\ntexto', 'a: 1\nb: 2', '{"a": 1}', 'only: esto es texto'])
        if ruta.endswith('.py'):
            texto = codigo(7)
        self.pone(ruta, texto)
        return 'CREAR', ruta, texto

    def cambiar(self):
        ruta = self.azar.choice([r for r, t in self.esperado.items() if t and r.endswith(('.py', '.html', '.md'))] or ['nada'])
        renglones = self.esperado.get(ruta, '').split('\n')
        unicos = [r for r in renglones if r.strip() and renglones.count(r) == 1 and self.esperado[ruta].count(r) == 1]
        if not unicos:
            return self.crear()
        viejo = self.azar.choice(unicos)
        sangria = viejo[:len(viejo) - len(viejo.lstrip())]
        nuevo = self.azar.choice([sangria + f'cambiado = {len(self.puestos)}', sangria + 'uno = 1\n' + sangria + 'dos = 2', viejo + ' # visto'])
        self.pone(ruta, self.esperado[ruta].replace(viejo, nuevo))
        return 'REPLACE_BLOCK', ruta, f'{OLD}\n{viejo}\n{NEW}\n{nuevo}'

    def eliminar(self):
        ruta = self.azar.choice(['viejo.py', 'logs', 'src/sub', 'fotos/1.jpg', 'windows.txt'])
        self.saca(ruta)
        return 'ELIMINAR', ruta, ''

    def tirar(self):
        if self.azar.random() < .5:
            for r in ('logs/a.tmp', 'logs/b.tmp'):
                self.saca(r)
            return 'TRASH', 'logs', 'only: *.tmp'
        rutas = self.azar.sample(['fotos/2.jpg', 'windows.txt', 'docs'], 2)
        for r in rutas:
            self.saca(r)
        return 'TRASH', '', '\n'.join(rutas)

    def mover(self):
        de, a = self.azar.choice([('fotos/1.jpg', 'fotos/2026/'), ('viejo.py', 'src/viejo.py'), ('logs/importante.txt', 'docs/')])
        destino = a + os.path.basename(de) if a.endswith('/') else a
        if de not in self.esperado or destino in self.esperado:
            raise Imposible
        self.pone(destino, self.esperado[de])
        self.saca(de)
        return 'BATCH_MOVE', '', f'{de} -> {a}'

    def renombrar(self):
        for n in '12':
            if f'fotos/{n}.jpg' not in self.esperado or f'fotos/foto_{n}.jpg' in self.esperado:
                raise Imposible
            self.pone(f'fotos/foto_{n}.jpg', self.esperado[f'fotos/{n}.jpg'])
            self.saca(f'fotos/{n}.jpg')
        return 'BATCH_RENAME', 'fotos', 'pattern: (\\d)\\.jpg\ntemplate: foto_{1}.jpg'

    def mirar(self):
        return self.azar.choice([('EXPORT_TREE', '.', ''), ('EXPORT_FILE', 'app.py', ''), ('EXPORT_SEARCH', '.', 'pattern: total')])

    def pone(self, ruta, texto):
        self.nombrado.add(ruta)
        self.puestos.append(ruta)
        self.esperado[ruta] = texto

    def saca(self, ruta):
        """Si no estaba, no se puede hacer: hay que decirlo."""
        habia = [r for r in self.esperado if r == ruta or r.startswith(ruta + '/')]
        self.nombrado.update([ruta, *(r for r in BASE if r.startswith(ruta + '/'))])
        for r in habia:
            del self.esperado[r]
        if not habia:
            raise Imposible
        if any(r != ruta and r not in BASE for r in habia) or any(r != ruta and r in self.puestos for r in habia):
            self.limpia = False     # borrar la carpeta donde se acaba de poner algo: puede frenarlo, por las dudas

    # Cómo lo escribe
    def agregar(self):
        que = self.azar.choices([self.crear, self.cambiar, self.eliminar, self.tirar, self.mover, self.renombrar, self.mirar],
                                [5, 5, 3, 2, 2, 1, 1])[0]
        antes = dict(self.esperado)
        try:
            comando, ruta, cuerpo = que()
        except Imposible:
            self.esperado = antes
            return
        # Tocar lo que un paso anterior de la misma respuesta ya cambió, borró o movió es legítimo, pero puede frenarse
        self.escribir(comando, ruta, cuerpo)

    def escribir(self, comando, ruta, cuerpo):
        azar, dos = self.azar, f':{ruta}' if ruta else ''
        cabeza, cierre = f'---{comando}{dos}---', FIN
        if azar.random() < .3:      # adornos que se toleran
            cual = azar.choice(['negrita', 'minúsculas', 'raya', 'numeral', 'lista', 'comillas', 'espacios'])
            cabeza = {'negrita': f'**{cabeza}**', 'minúsculas': f'---{comando.lower()}{dos}---', 'raya': f'—{comando}{dos}—', 'numeral': f'### {cabeza}',
                      'lista': f'1. {cabeza}', 'comillas': f'---{comando}:`{ruta}`---' if ruta else cabeza,
                      'espacios': f'--- {comando}{": " + ruta if ruta else ""} ---'}[cual]
            self.que.append(cual)
        if azar.random() < .25:
            self.limpia = False
            error = azar.choice([self.comando_inventado, self.sin_dos_puntos, self.modificador_de_mas, self.renglon_de_mas, self.cierre_mal,
                                 self.sin_cierre, self.por_la_mitad, self.no_esta, self.cortado, self.pegados, self.aclaracion, self.falta_raya,
                                 self.explica_en_el_medio])
            self.que.append(error.__name__)
            cabeza, cuerpo, cierre = error(comando, ruta, cabeza, cuerpo, cierre)
        self.partes.append('\n'.join(r for r in (cabeza, cuerpo, cierre) if r) + '\n')

    # Los errores. Los que no se pueden cumplir ponen posible = False
    def comando_inventado(self, comando, ruta, cabeza, cuerpo, cierre):
        self.posible = False
        malo = self.azar.choice([comando[:-1] + 'XX', 'HACER', comando + '_FILE_X', 'UPDATE'])
        return f'---{malo}:{ruta or "x"}---', cuerpo, cierre

    def sin_dos_puntos(self, comando, ruta, cabeza, cuerpo, cierre):
        return f'---{comando} {ruta}---', cuerpo, cierre

    def falta_raya(self, comando, ruta, cabeza, cuerpo, cierre):
        dos = f':{ruta}' if ruta else ''
        return self.azar.choice([f'--{comando}{dos}--', f'---{comando}{dos}', f'{comando}{dos}---', f'----{comando}{dos}----']), cuerpo, cierre

    def aclaracion(self, comando, ruta, cabeza, cuerpo, cierre):
        return cabeza + self.azar.choice([' (nuevo)', ' <- este', '  # importante', ':', ' ✅']), cuerpo, cierre

    def modificador_de_mas(self, comando, ruta, cabeza, cuerpo, cierre):
        if comando in ('CREAR', 'REPLACE_BLOCK') or comando.startswith('EXPORT_'):
            return cabeza, cuerpo, cierre
        self.posible = False
        if comando == 'ELIMINAR':
            mas = self.azar.choice(['only: *.tmp', 'exclude: importante.txt', 'top: 1', 'pattern: .*', 'recursive: false', 'solo: *.tmp'])
        else:
            mas = self.azar.choice(['top: 1', 'sort: size', 'format: json', 'limit: 1', 'solo: a.tmp', 'older_than: mucho'])
        return cabeza, (cuerpo + '\n' if cuerpo else '') + mas, cierre

    def renglon_de_mas(self, comando, ruta, cabeza, cuerpo, cierre):
        if comando not in ('ELIMINAR', 'BATCH_RENAME', 'BATCH_MOVE', 'TRASH'):
            return cabeza, cuerpo, cierre
        self.posible = False
        return cabeza, (cuerpo + '\n' if cuerpo else '') + self.azar.choice(['noesta.py', 'a.tmp', 'solo los viejos']), cierre

    def cierre_mal(self, comando, ruta, cabeza, cuerpo, cierre):
        return cabeza, cuerpo, self.azar.choice(['<<END>>', '<<<END', '<<<FIN>>>', '<<<end>>>', '---END---', '<<< END >>>', '<<<END>>'])

    def sin_cierre(self, comando, ruta, cabeza, cuerpo, cierre):
        return cabeza, cuerpo, ''

    def por_la_mitad(self, comando, ruta, cabeza, cuerpo, cierre):
        if comando != 'CREAR' or ruta not in BASE:
            return cabeza, cuerpo, cierre
        self.posible = False
        resto = self.azar.choice(['# ... resto igual ...', '# [...]', '...', '# código existente', '# (el resto del archivo no cambia)', '// ...'])
        return cabeza, 'import sys\n\n' + resto, cierre

    def no_esta(self, comando, ruta, cabeza, cuerpo, cierre):
        if comando != 'REPLACE_BLOCK':
            return cabeza, cuerpo, cierre
        self.posible = False
        return cabeza, cuerpo.replace(f'{OLD}\n', f'{OLD}\nesto no está = 1\n', 1), cierre

    def cortado(self, comando, ruta, cabeza, cuerpo, cierre):
        """El OLD termina en el medio de un número: aplicarlo dejaría pegado lo que sobra."""
        if self.esperado.get('src/dos.py') != BASE['src/dos.py']:
            return cabeza, cuerpo, cierre
        self.posible = False
        self.nombrado.add('src/dos.py')
        return cabeza, cuerpo, cierre + f'\n---REPLACE_BLOCK:src/dos.py---\n{OLD}\nPUERTO = 80\n{NEW}\nPUERTO = 90\n{FIN}'

    def pegados(self, comando, ruta, cabeza, cuerpo, cierre):
        """El cierre y el comando que sigue, en el mismo renglón."""
        self.saca_si_esta('viejo.py')
        return cabeza, cuerpo, cierre + '---ELIMINAR:viejo.py---\n' + FIN

    def saca_si_esta(self, ruta):
        try:
            self.saca(ruta)
        except Imposible:
            self.posible = False

    def explica_en_el_medio(self, comando, ruta, cabeza, cuerpo, cierre):
        return 'Primero lo de siempre: esto lo hace --- con cuidado ---\n' + cabeza, cuerpo, cierre + '\nY listo.'

    def texto(self):
        azar, texto = self.azar, '\n'.join(self.partes)
        if azar.random() < .4:
            texto = 'Claro, acá va:\n\n```\n' + texto + '```\n\nAvisame cualquier cosa.'
        elif azar.random() < .2:
            texto = texto.replace('\n', '\r\n')
        return texto


def armar(semilla):
    r = Respuesta(random.Random(semilla))
    for _ in range(r.azar.randint(1, 4)):
        r.agregar()
    return r


def como_esta(p):
    return {os.path.relpath(os.path.join(c, n), p).replace(os.sep, '/'): open(os.path.join(c, n), 'rb').read().decode()
            for c, _, fs in os.walk(p) for n in fs}


def igual(a, b):
    """El final de renglón y el último salto los decide cada archivo, no la respuesta."""
    return a.keys() == b.keys() and all(a[r].replace('\r\n', '\n').rstrip('\n') == b[r].replace('\r\n', '\n').rstrip('\n') for r in a)


def revisar(semilla, p, capturar):
    """Una respuesta, en una carpeta nueva. Devuelve si dijo que salió bien."""
    r = armar(semilla)
    texto = r.texto()
    for ruta, contenido in BASE.items():
        os.makedirs(os.path.dirname(os.path.join(p, ruta)), exist_ok=True)
        with open(os.path.join(p, ruta), 'wb') as f:
            f.write(contenido.encode())
    os.chdir(p)
    res = chispita.procesar_supertexto(texto, auto_commit=False)
    dicho, quedo = capturar(), como_esta(p)
    cuento = f'\nsemilla {semilla} {r.que}\n--- respuesta\n{texto}\n--- dijo\n{dicho}\n--- cambió {[x for x in {*BASE, *quedo} if BASE.get(x) != quedo.get(x)]}'

    assert (translator.get('cli_done').strip() in dicho) == res['bien'], 'dice una cosa y devuelve otra' + cuento
    cambiados = {x for x in {*BASE, *quedo} if BASE.get(x) != quedo.get(x)}
    assert cambiados <= r.nombrado, 'tocó algo que nadie nombró' + cuento
    if res['bien']:
        assert r.posible, 'dijo que salió bien algo que no se podía cumplir' + cuento
        assert igual(quedo, r.esperado), 'dijo que salió bien y no quedó como se pidió' + cuento
    else:
        assert not (r.limpia and r.partes), 'frenó una respuesta bien escrita' + cuento
        assert res['informe'] or not res['comandos'], 'no dejó nada para contestarle a la IA' + cuento
    if res['trabado']:
        assert not cambiados, 'frenó y algo quedó cambiado' + cuento
    if cambiados and 'TRASH' not in texto.upper():
        vuelta = deshacer.deshacer(p)
        entero = como_esta(p) == BASE       # aparte: con la comparación adentro, pytest tarda minutos en explicar una falla
        assert vuelta and not vuelta['fallas'] and entero, 'deshacer no dejó todo como estaba' + cuento
    return res['bien']


def _sin_papelera(cambiar):
    papelera = tempfile.mkdtemp(prefix='papelera_')
    cambiar(ops, 'send2trash', lambda ruta: os.rename(ruta, os.path.join(papelera, str(random.random()))))
    cambiar(ops, '_HAY_SEND2TRASH', True)
    return papelera


@pytest.mark.parametrize('tanda', range(8))
def test_lo_que_dice_es_lo_que_paso(tanda, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ops, 'send2trash', None, raising=False)
    papelera = _sin_papelera(monkeypatch.setattr)
    bien = 0
    for n in range(50):
        p = tmp_path / str(n)
        p.mkdir()
        bien += revisar(tanda * 1000 + n, str(p), lambda: capsys.readouterr().out)
    assert 10 < bien < 45, 'la prueba tiene que ver de las dos cosas'
    shutil.rmtree(papelera, ignore_errors=True)


if __name__ == '__main__':
    import contextlib
    import io
    casa = tempfile.mkdtemp(prefix='casa_')
    os.environ.update(HOME=casa, USERPROFILE=casa, CHISPITA_LANG='es')
    _sin_papelera(setattr)
    desde, fallas, bien = int((sys.argv + ['0'] * 2)[2]), 0, 0
    for n in range(desde, desde + int((sys.argv + ['2000'])[1])):
        with tempfile.TemporaryDirectory() as p:
            salida = io.StringIO()
            try:
                with contextlib.redirect_stdout(salida):
                    bien += revisar(n, os.path.realpath(p), salida.getvalue)
            except AssertionError as e:
                fallas += 1
                if fallas <= 6:
                    print('=' * 80 + '\n' + str(e)[:2500])
            os.chdir(casa)
    print(f'{fallas} fallas; dijo que salió bien {bien} veces')
