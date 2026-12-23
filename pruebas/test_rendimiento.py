"""Avisan si Chispita vuelve a ponerse lenta. Casi todas cuentan trabajo (archivos abiertos, programas de git, renglones),
que da lo mismo en cualquier máquina; los topes de tiempo son de 10 a 50 veces lo medido, para que no fallen en una lenta.
Los números de verdad: python tools/medir_rendimiento.py"""
import builtins
import difflib
import os
import random
import subprocess
import sys
import threading
import time
from collections import Counter

import pytest
from conftest import RAIZ
from test_pantallas import abrir, adentro, boton, con    # noqa: F401 (abrir es una fixture)

from chispita_core import herramientas, io, ops
from chispita_core.i18n import translator
from chispita_core.utils import a_la_vez

FIN = '<<<' + 'END>>>'


def tarda(fn):
    desde = time.perf_counter()
    fn()
    return time.perf_counter() - desde


# Lecturas y programas de más

@pytest.fixture
def abiertos(monkeypatch):
    """Cuántas veces se abrió cada archivo."""
    cuenta, de_verdad = Counter(), builtins.open

    def contar(ruta, *args, **kw):
        cuenta[os.path.basename(str(ruta))] += 1
        return de_verdad(ruta, *args, **kw)
    monkeypatch.setattr(builtins, 'open', contar)
    return cuenta


def test_buscar_y_mapa_abren_cada_archivo_una_vez(proyecto, abiertos):
    for orden in (lambda: herramientas.buscar('girar', str(proyecto)), lambda: herramientas.mapa(str(proyecto))):
        abiertos.clear()
        assert 'main.py' in orden()
        assert abiertos['main.py'] == abiertos['jugador.gd'] == 1


def test_leer_texto_da_lo_mismo_que_antes(tmp_path):
    casos = {'crlf': b'a\r\nb\rc\n\r\r\n', 'acentos': 'ñandú'.encode() * 3000, 'latin': b'ma\xf1ana\xe9', 'vacio': b'',
             'binario': b'a\0b', 'cortado': b'x' * 8191 + 'ñ'.encode() + b'\r\n', 'cero_lejos': b'x' * 9000 + b'\0',
             'grande': b'a' * (herramientas.MAX_BYTES_TEXTO + 1)}
    for nombre, datos in casos.items():
        ruta = tmp_path / nombre
        ruta.write_bytes(datos)
        assert herramientas._leer_texto(ruta) == (herramientas._leer(ruta) if herramientas.es_texto(ruta) else None), nombre
    assert herramientas._leer_texto(tmp_path / 'no_esta') is None


def test_git_se_llama_lo_justo_y_todo_junto(proyecto, monkeypatch):
    """Cada programa en Windows cuesta decenas de milisegundos: en fila se suman."""
    llamadas, juntas, tope, traba = [], [0], [0], threading.Lock()

    def de_mentira(args, **kw):
        with traba:
            llamadas.append(args)
            juntas[0] += 1
            tope[0] = max(tope[0], juntas[0])
        time.sleep(0.2)
        with traba:
            juntas[0] -= 1
        return subprocess.CompletedProcess(args, 128, b'' if 'ls-files' in args else '', '')
    monkeypatch.setattr(herramientas, 'correr', de_mentira)
    herramientas.listar_archivos(str(proyecto))
    assert len(llamadas) == 1
    llamadas.clear()
    herramientas.resumen(str(proyecto))
    assert len(llamadas) <= 5 and tope[0] >= 4, 'git volvió a esperar en fila'


def test_a_la_vez_devuelve_en_orden_y_avisa_si_algo_falla():
    assert a_la_vez(lambda: time.sleep(0.05) or 1, lambda: 2) == [1, 2]
    with pytest.raises(KeyError):
        a_la_vez(lambda: 1, lambda: {}['x'])


def test_repetidos_no_lee_entero_lo_que_ya_se_sabe_distinto(tmp_path, monkeypatch):
    for i in range(8):
        (tmp_path / f'v{i}').write_bytes(b'%d' % max(0, i - 1) + b'x' * 200_000)
    (tmp_path / 'igual_al_principio').write_bytes(b'0' + b'x' * 199_999 + b'y')
    enteros, de_verdad = [], ops._hash_archivo
    monkeypatch.setattr(ops, '_hash_archivo', lambda a, *r, **k: enteros.append(os.path.basename(a)) or de_verdad(a, *r, **k))
    res = ops.export_duplicates(str(tmp_path), {'min_size': '1KB'})['results']
    assert [{os.path.basename(a) for a in g['files']} for g in res] == [{'v0', 'v1'}]
    assert sorted(enteros) == ['igual_al_principio', 'v0', 'v1']


def test_al_abrir_no_se_carga_lo_de_bajar_zips():
    r = subprocess.run([sys.executable, '-c', 'import sys; import chispita_core.repos, chispita_core.io; '
                        'print([m for m in ("urllib.request", "zipfile", "difflib", "ssl") if m in sys.modules])'],
                       cwd=RAIZ, capture_output=True, text=True)
    assert r.stdout.strip() == '[]', r.stdout + r.stderr


def test_la_linea_parecida_es_la_misma_que_elegia_difflib():
    azar = random.Random(1)
    letras = lambda n: ''.join(azar.choice('abc ') for _ in range(azar.randint(1, n)))     # noqa: E731
    for _ in range(400):
        lineas, buscada = {letras(9) for _ in range(30)}, letras(9)
        antes = difflib.get_close_matches(buscada, lineas, n=1, cutoff=0.75)
        assert io._mas_parecida(buscada, lineas) == (antes[0] if antes else None)


# La ventana

def pausa_mas_larga(raiz, orden):
    peor, ultimo, turno = [0.0], [time.perf_counter()], []

    def latir():
        ahora = time.perf_counter()
        peor[0], ultimo[0] = max(peor[0], ahora - ultimo[0]), ahora
        turno[:] = [raiz.after(5, latir)]
    latir()
    orden()
    raiz.after_cancel(turno[0])
    return max(peor[0], time.perf_counter() - ultimo[0])


def lento(segundos, valor):
    def hacer(*_, **__):
        time.sleep(segundos)
        return valor
    return hacer


def test_git_lento_no_congela_la_ventana(abrir, tmp_path, monkeypatch):     # noqa: F811
    app = abrir()
    app.project_path.set(str(tmp_path))
    hechos = []
    for cual, valor in (('get_current_branch', 'prueba'), ('_repo_de', 'x'), ('existe_rama', True)):
        monkeypatch.setattr(io, cual, lento(0, valor))
    monkeypatch.setattr(io, 'is_git_clean', lento(1.5, False))
    monkeypatch.setattr(io, 'run_git_commit',
                        lambda *a, **k: hechos.append((a, k['cwd'], app.is_running)) or {'estado': 'ok', 'detalle': ''})
    monkeypatch.setattr(io, 'checkout_main_branch', lento(0, (True, '')))
    antes = app._estado_actual
    assert pausa_mas_larga(app.root, app.return_to_main_branch_ui) < 1
    assert hechos == [((translator.get('git_antes_de_volver'),), str(tmp_path), True)]
    salida = app.output_text.get('1.0', 'end')
    assert 0 <= salida.find(translator.get('git_guarde_antes')) < salida.find(translator.get('git_msg_main_success'))
    assert not app.is_running and app._estado_actual == antes and app.btn_run.instate(['!disabled'])

    monkeypatch.setattr(io, 'get_git_history', lento(1.5, []))
    assert pausa_mas_larga(app.root, lambda: con(app.root, app.git_history_ui, lambda d: None)) < 1


def test_cerrar_con_git_a_medias_espera_a_que_termine(abrir, tmp_path, monkeypatch):     # noqa: F811
    app = abrir()
    app.project_path.set(str(tmp_path))
    hechos = []
    for cual, valor in (('get_current_branch', 'prueba'), ('_repo_de', 'x'), ('existe_rama', True)):
        monkeypatch.setattr(io, cual, lento(0, valor))
    monkeypatch.setattr(io, 'is_git_clean', lento(0.5, True))
    monkeypatch.setattr(io, 'checkout_main_branch', lambda cwd: hechos.append(cwd) or (True, ''))
    app.root.after(100, app.root.destroy)
    with pytest.raises(SystemExit):
        app.return_to_main_branch_ui()
    assert hechos == [str(tmp_path)]


def test_elegir_carpeta_lee_solo_lo_que_se_abre(abrir, tmp_path):     # noqa: F811
    for i in range(300):
        (tmp_path / 'p' / 'node_modules' / f'x{i:03d}' / 'adentro').mkdir(parents=True)
    (tmp_path / 'p' / 'arte').mkdir()
    app = abrir()
    vistos = []

    def elegir(d):
        arbol = next(adentro(d, 'Treeview'))
        contar = lambda n: 1 + sum(contar(h) for h in arbol.get_children(n))     # noqa: E731
        nombres = lambda n: [arbol.item(h, 'text').strip() for h in arbol.get_children(n)]     # noqa: E731
        raiz, = arbol.get_children('')
        vistos.append(contar(raiz))
        assert nombres(raiz) == ['arte', 'node_modules']
        arte, modulos = arbol.get_children(raiz)
        assert not arbol.get_children(arte), 'sin nada adentro, sin punta para abrir'
        for _ in range(2):          # abrirla de nuevo no repite nada
            arbol.focus(modulos)
            arbol.event_generate('<<TreeviewOpen>>')
            arbol.item(modulos, open=True)
        assert nombres(modulos) == [f'x{i:03d}' for i in range(300)]
        ultimo = arbol.get_children(modulos)[-1]
        arbol.focus(ultimo)
        arbol.event_generate('<<TreeviewOpen>>')
        assert nombres(ultimo) == ['adentro']
        arbol.focus(arbol.get_children(ultimo)[0])
        boton(d, translator.get('btn_accept')).invoke()
    assert con(app.root, lambda: app._dialogo_carpeta(str(tmp_path / 'p')), elegir) == 'res://node_modules/x299/adentro'
    assert vistos[0] <= 5


def test_deshacer_no_se_come_la_memoria(abrir, monkeypatch):     # noqa: F811
    app = abrir()
    monkeypatch.setattr(app, 'TOPE_DESHACER', 50_000)
    cuadro = app.commands_text
    for i in range(40):
        app._poner_comandos(f'texto {i} ' + 'x' * 5000)
        assert app._para_deshacer <= 50_000
    cuadro.edit_undo()          # saca lo nuevo
    cuadro.edit_undo()          # y vuelve lo anterior
    assert cuadro.get('1.0', '1.8') == 'texto 38', 'el último cambio siempre se puede deshacer'
    vueltas = 0
    while cuadro.edit('canundo'):
        cuadro.edit_undo()
        vueltas += 1
    assert vueltas < 15, 'Ctrl+Z guarda todo lo que pasó por el cuadro'


def test_lo_que_pasa_en_la_ventana_no_se_siente(abrir):     # noqa: F811
    app = abrir()
    grande = ''.join(f'---CREAR:./m{i}.py---\n' + f'    linea = calcular({i})\n' * 250 + FIN + '\n' for i in range(150))
    assert tarda(lambda: (app._poner_comandos(grande), app.root.update())) < 2
    assert tarda(lambda: (app.commands_text.insert('3.0', 'x'), app.root.update())) < 1
    assert tarda(lambda: (app.log_output('[OK] a\n' * 3000), app.root.update())) < 2
    app.history_data = {f'p{i}': [f'{n:032x}' for n in range(200)] for i in range(100)}
    assert tarda(app.save_history) < 1
    app.history_data = {}
    assert tarda(app.load_history) < 1 and len(app.history_data) == 100


# El motor

def test_arranca_rapido_y_aguanta_un_proyecto_grande(tmp_path):
    for i in range(1000):
        carpeta = tmp_path / f'c{i % 40}'
        carpeta.mkdir(exist_ok=True)
        (carpeta / f'm{i}.py').write_text(f'def f{i}(a):\n    return a\n' * 20)
    p = str(tmp_path)
    for orden in (herramientas.resumen, herramientas.arbol, herramientas.mapa, lambda r: herramientas.buscar('return', r),
                  lambda r: ops.export_sizes(r, {}), lambda r: ops.export_inventory(r, {})):
        assert tarda(lambda: orden(p)) < 8
    largo = '\n'.join(f'    valor_{i} = calcular({i}, "{i * 7}")' for i in range(6000))
    assert tarda(lambda: io.fragmento_parecido(largo, largo[90000:90300].replace('calcular', 'medir'))) < 8
    assert min(tarda(lambda: subprocess.run([sys.executable, os.path.join(RAIZ, 'chispita.py'), 'no_esta'], cwd=p,
                                            capture_output=True)) for _ in range(3)) < 4
