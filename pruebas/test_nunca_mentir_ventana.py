"""Lo que muestra la ventana es lo que de verdad pasó (docs/NUNCA_MENTIR.md)."""
import json
import os
import subprocess
import time

import pytest

pytest.importorskip('tkinter')
from conftest import git  # noqa: E402
from test_pantallas import FIN, MAL, _pegar, abrir, boton, con, en_proyecto, leer, adentro, tecla  # noqa: E402,F401

from chispita_core import deshacer, io  # noqa: E402
from chispita_core.i18n import translator  # noqa: E402

CREAR = f'---CREAR:n.txt---\nx\n{FIN}'
LEER = f'---EXPORT_FILE:a.txt---\n{FIN}'


def salida(app):
    app.root.update()
    return app.output_text.get('1.0', 'end')


def apagado(b):
    return b.instate(['disabled'])


# 5. "Copiar resultado"

def test_un_ensayo_se_puede_copiar(en_proyecto, tmp_path):      # noqa: F811
    app = en_proyecto
    _pegar(app, f'---CONFIG---\ndry_run: true\n{FIN}\n{CREAR}')
    assert app._estado_actual[0] == 'status_export' and not apagado(app.btn_copy)
    app.copy_result()
    assert 'n.txt' in app.root.clipboard_get() and not (tmp_path / 'p' / 'n.txt').exists()


def test_no_copia_lo_viejo_despues_de_cambiar_algo(en_proyecto):        # noqa: F811
    app = en_proyecto
    _pegar(app, LEER)
    assert not apagado(app.btn_copy)
    _pegar(app, CREAR)
    app.root.clipboard_clear()
    app.root.clipboard_append('mío')
    app.copy_result()
    assert app._estado_actual[0] == 'status_done' and apagado(app.btn_copy) and app.root.clipboard_get() == 'mío'


def test_no_copia_lo_de_otro_proyecto(en_proyecto, tmp_path):       # noqa: F811
    app = en_proyecto
    _pegar(app, LEER)
    app.project_path.set(str(tmp_path / 'p') + '/')
    assert not apagado(app.btn_copy), 'es el mismo proyecto'
    (tmp_path / 'q').mkdir()
    app.project_path.set(str(tmp_path / 'q'))
    assert apagado(app.btn_copy) and apagado(app.btn_save_export) and not app.current_exports


def test_no_copia_lo_viejo_despues_de_deshacer(en_proyecto, tmp_path):      # noqa: F811
    app = en_proyecto
    _pegar(app, CREAR)
    _pegar(app, LEER)
    con(app.root, app.undo_ui, lambda d: boton(d, translator.get('undo_boton')).invoke())
    assert not (tmp_path / 'p' / 'n.txt').exists() and apagado(app.btn_copy)


# 6. El tilde verde

@pytest.mark.parametrize('motor', [
    'import paquete_que_no_esta', 'import os\nprint("[OK] CREADO (1): n.txt", flush=True)\nos.kill(os.getpid(), 9)',
    'import sys\nsys.exit(1)', 'raise SystemExit(2)'])
def test_si_el_motor_no_termino_no_hay_tilde(en_proyecto, monkeypatch, tmp_path, motor):        # noqa: F811
    import gui
    (tmp_path / 'motor').mkdir()
    (tmp_path / 'motor' / 'chispita.py').write_text(motor)
    monkeypatch.setattr(gui, 'BASE', str(tmp_path / 'motor'))
    app = en_proyecto
    _pegar(app, CREAR)
    assert app._estado_actual[0] == 'status_problem_solo' and translator.get('log_se_corto') in salida(app)
    assert not app.history_data, 'no se anota como hecho'


def test_si_se_corta_a_la_mitad_ofrece_deshacer(en_proyecto, monkeypatch, tmp_path):        # noqa: F811
    """Alcanzó a cambiar un archivo y se cortó: es un error, y ahí nomás se puede volver atrás."""
    import gui
    (tmp_path / 'motor').mkdir()
    (tmp_path / 'motor' / 'chispita.py').write_text(f'''import os, sys
sys.path.insert(0, {os.path.dirname(os.path.dirname(os.path.abspath(__file__)))!r})
from chispita_core.deshacer import Respaldo
from chispita_core.io import crear_archivo
crear_archivo('n.txt', 'x', Respaldo('.'))
os._exit(9)
''')
    monkeypatch.setattr(gui, 'BASE', str(tmp_path / 'motor'))
    app, visto = en_proyecto, []

    def deshacer_ahi(d):
        assert (tmp_path / 'p' / 'n.txt').exists()
        visto.append(app._estado_actual[0])
        boton(d, translator.get('undo_boton')).invoke()

    def ejecutar():
        _pegar(app, CREAR)
        limite = time.monotonic() + 10
        while not visto and time.monotonic() < limite:
            app.root.update()
    con(app.root, ejecutar, deshacer_ahi)
    assert visto == ['status_problem_solo'] and not (tmp_path / 'p' / 'n.txt').exists()


def test_un_resultado_que_quedo_de_antes_no_se_ofrece(en_proyecto):     # noqa: F811
    app = en_proyecto
    with open(app.temp_exports, 'w', encoding='utf-8') as f:
        json.dump([{'tipo': 'EXPORT_FILE', 'contenido': 'viejo'}], f)
    _pegar(app, CREAR)
    assert app._estado_actual[0] == 'status_done' and not app.current_exports


# 10, 19: versiones

@pytest.fixture
def con_git(en_proyecto, tmp_path):     # noqa: F811
    p = tmp_path / 'p'
    git('init', '-q', cwd=p)
    git('add', '.', cwd=p)
    git('commit', '-qm', 'base', cwd=p)
    return en_proyecto, p


def rama(p):
    return subprocess.run(['git', 'branch', '--show-current'], cwd=p, capture_output=True, text=True).stdout.strip()


def commits(p):
    return int(subprocess.run(['git', 'rev-list', '--count', '--all'], cwd=p, capture_output=True, text=True).stdout)


def test_volver_a_la_principal_dice_donde_quedo(con_git):
    app, p = con_git
    git('checkout', '-qb', 'martes', cwd=p)
    (p / 'hoy.txt').write_text('x')
    app.return_to_main_branch_ui()
    assert rama(p) == 'main' and translator.get('git_lo_de_antes_quedo').format(r='martes') in salida(app)
    assert 'Auto-commit' not in salida(app)


def test_ir_a_una_version_primero_pide_el_nombre(con_git):
    app, p = con_git
    (p / 'hoy.txt').write_text('x')

    def elegir(d):
        tecla(next(adentro(d, 'Text')), 'Home')
        d.after(10, boton(d, translator.get('git_btn_travel')).invoke)

    def nombrar(texto):
        def paso(d):
            next(adentro(d, 'TEntry')).insert(0, texto)
            tecla(d, 'Return')
        return paso
    con(app.root, lambda: app._dialogo_historial(str(p)), elegir, lambda d: tecla(d, 'Escape'))
    assert commits(p) == 1 and rama(p) == 'main', 'se arrepintió: no se tocó nada'
    con(app.root, lambda: app._dialogo_historial(str(p)), elegir, nombrar('Versión del martes'))
    assert rama(p) == 'Version-del-martes' and commits(p) == 2 and not (p / 'hoy.txt').exists()
    dicho = []
    con(app.root, lambda: app._dialogo_historial(str(p)), elegir, nombrar('main'),
        lambda d: 'main' in leer(d) and dicho.append(leer(d)))         # el aviso puede tardar en aparecer
    assert dicho and rama(p) == 'Version-del-martes'


def test_si_no_pudo_guardar_no_viaja(con_git, monkeypatch):
    app, p = con_git
    (p / 'hoy.txt').write_text('x')
    monkeypatch.setattr(io, 'run_git_commit', lambda *a, **k: {'estado': 'error', 'detalle': 'falló', 'dicho': []})
    app.return_to_main_branch_ui()
    git('checkout', '-qb', 'otra', cwd=p)
    app.return_to_main_branch_ui()
    assert rama(p) == 'otra' and app._estado_actual[0] == 'status_problem_solo' and (p / 'hoy.txt').exists()


@pytest.mark.parametrize('texto,queda', [('Versión del martes', 'Version-del-martes'), ('  niño 2  ', 'nino-2'), ('a/b..c', 'a-b-c'),
                                         ('¿?', ''), ('-x', 'x'), ('prueba_1', 'prueba_1')])
def test_nombre_de_version(texto, queda):
    import gui
    assert gui.nombre_de_rama(texto) == queda


# 13. Deshacer después de la papelera

def test_deshacer_despues_de_la_papelera_avisa(en_proyecto, tmp_path):      # noqa: F811
    app, p = en_proyecto, str(tmp_path / 'p')
    _pegar(app, CREAR)
    time.sleep(0.01)
    r = deshacer.Respaldo(p)
    r.ajeno('papelera', os.path.join(p, 'foto.jpg'))
    r.cerrar()
    dicho = []
    con(app.root, app.undo_ui, lambda d: dicho.append(leer(d)))
    assert 'foto.jpg' in dicho[0] and (tmp_path / 'p' / 'n.txt').exists()
    con(app.root, app.undo_ui, lambda d: boton(d, translator.get('undo_boton')).invoke())
    assert not (tmp_path / 'p' / 'n.txt').exists()


# 15, 18 y 20: dónde se guardan las cosas

def test_la_configuracion_no_depende_de_donde_se_abre(abrir, tmp_path, monkeypatch):        # noqa: F811
    app = abrir()
    for lugar in ('uno', 'dos'):
        (tmp_path / lugar).mkdir()
        monkeypatch.chdir(tmp_path / lugar)
        app.project_path.set(str(tmp_path / lugar))
        app.save_config()
        assert os.listdir(tmp_path / lugar) == []
    assert abrir(config=None).recent_projects[:2] == [str(tmp_path / 'dos'), str(tmp_path / 'uno')]


def test_sin_permiso_en_su_carpeta_arranca_igual(abrir, tmp_path, monkeypatch):     # noqa: F811
    import gui
    (tmp_path / 'trabada').write_text('es un archivo: adentro no se puede escribir')
    monkeypatch.setattr(gui, 'DATOS', str(tmp_path / 'trabada'))
    app = []
    con_idioma = {'antes': lambda raiz: raiz.after(300, lambda: next(
        b for v in [w for w in raiz.winfo_children() if w.winfo_class() == 'Toplevel'] for b in adentro(v, 'TButton')
        if b.cget('text') == 'Español').invoke())}
    app = abrir(None, **con_idioma)
    assert abrir(None).language == 'es', 'lo guardó en la carpeta personal'
    app.current_exports = [{'tipo': 'EXPORT_FILE', 'contenido': 'hola'}]
    app.save_exports()
    casa = os.path.join(os.path.expanduser('~'), '.chispita', 'exports')
    assert len(os.listdir(casa)) == 1 and os.path.normpath(casa) in salida(app)


def test_guardar_resultado_dice_donde(en_proyecto, tmp_path):       # noqa: F811
    app = en_proyecto
    _pegar(app, LEER)
    app.save_exports()
    assert len(os.listdir(tmp_path / 'exports')) == 1 and str(tmp_path / 'exports') in salida(app)


# 17. Por qué no se instaló

@pytest.mark.parametrize('dijo,clave', [
    ('ERROR: Could not install: [Errno 13] Permission denied: C:/x', 'req_sin_permiso'),
    ("WARNING: NewConnectionError(': [Errno 11001] getaddrinfo failed')\nERROR: No matching distribution found for click", 'req_sin_internet'),
    ('/usr/bin/python: No module named pip', 'req_sin_pip'), ('ERROR: disco raro', None)])
def test_dice_por_que_no_se_instalo(abrir, monkeypatch, dijo, clave):       # noqa: F811
    import gui
    app = abrir()
    while translator.get('req_all_ok').strip() not in salida(app):
        pass                            # primero el chequeo del arranque, que da bien
    monkeypatch.setattr(gui, 'detectar_faltantes', lambda base: ['click'])
    monkeypatch.setattr(gui, 'instalar_paquetes', lambda p: (False, dijo))
    dicho = []

    def terminar(d):
        if translator.get('req_install_partial') not in leer(d):
            return False
        dicho.append(leer(d))
    con(app.root, lambda: app._dialogo_requerimientos(['click']), lambda d: boton(d, translator.get('req_install')).invoke(), terminar)
    assert (translator.get(clave) if clave else dijo.split('ERROR: ')[-1]) in dicho[0] and dicho[0].splitlines()[-1] in salida(app)


# 21. En inglés, todo en inglés

def test_en_ingles_no_queda_nada_en_español(en_proyecto, tmp_path, capsys):     # noqa: F811
    app = en_proyecto
    app.toggle_language()
    _pegar(app, CREAR)
    _pegar(app, MAL)
    _pegar(app, f'---CREAAR:x---\n{FIN}\n{LEER}')
    _pegar(app, LEER)
    app.save_exports()
    dicho = salida(app) + json.dumps(app.current_exports, ensure_ascii=False) + capsys.readouterr().out
    for resto in ('archivo', 'Guard', 'guard', 'versión', 'cambio', 'Proceso', 'comando', 'ERROR CRITICO', 'Directorio', ' no '):
        assert resto not in dicho, (resto, dicho)


# De uso

def test_el_nombre_del_proyecto_esta_a_la_vista(abrir, tmp_path):       # noqa: F811
    app = abrir()
    ruta = tmp_path / ('carpeta-larga-' * 5) / 'Mi juego'
    ruta.mkdir(parents=True)
    app.project_path.set(str(ruta))
    app.root.update()
    assert app.lbl_nombre.cget('text') == 'Mi juego'
    assert app.combo_project.xview()[1] == 1.0, 'del cuadro se ve el final de la ruta'


def test_una_lectura_larga_se_puede_cancelar(en_proyecto, monkeypatch, tmp_path):       # noqa: F811
    import gui
    (tmp_path / 'motor').mkdir()
    (tmp_path / 'motor' / 'chispita.py').write_text('import time\ntime.sleep(30)')
    monkeypatch.setattr(gui, 'BASE', str(tmp_path / 'motor'))
    app = en_proyecto
    app._poner_comandos(LEER)
    app.execute_commands_direct()
    limite = time.monotonic() + 10
    while not app.btn_cancelar.winfo_ismapped() and time.monotonic() < limite:
        app.root.update()
    app.btn_cancelar.invoke()
    while app.is_running and time.monotonic() < limite:
        app.root.update()
    assert not app.is_running and app._estado_actual[0] == 'status_ready' and translator.get('log_cancelada') in salida(app)
    app.root.update()
    assert not app.btn_cancelar.winfo_ismapped() and time.monotonic() < limite


def test_lo_que_cambia_archivos_no_se_cancela(en_proyecto, monkeypatch, tmp_path):      # noqa: F811
    import gui
    (tmp_path / 'motor').mkdir()
    (tmp_path / 'motor' / 'chispita.py').write_text('import time\ntime.sleep(1.2)')
    monkeypatch.setattr(gui, 'BASE', str(tmp_path / 'motor'))
    app = en_proyecto
    app._poner_comandos(CREAR)
    app.execute_commands_direct()
    while app.is_running:
        app.root.update()
        assert not app.btn_cancelar.winfo_ismapped()


def test_lo_deshecho_se_puede_volver_a_pegar(en_proyecto, tmp_path):        # noqa: F811
    app = en_proyecto
    _pegar(app, CREAR)
    con(app.root, app.undo_ui, lambda d: boton(d, translator.get('undo_boton')).invoke())
    app.tema.preguntar = lambda *a, **k: pytest.fail('preguntó si repetir algo que se había deshecho')
    _pegar(app, CREAR)
    assert (tmp_path / 'p' / 'n.txt').exists()
