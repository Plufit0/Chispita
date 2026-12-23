"""Lo que faltaba de la revisión crítica (docs/CHISPITA_RETOQUES.md): la ventana."""
import json
import os
import site
import subprocess
import sys
import time

import pytest
from conftest import RAIZ, git
from test_nunca_mentir_ventana import CREAR, LEER, commits, con_git, rama, salida     # noqa: F401
from test_pantallas import FIN, _pegar, abrir, boton, con, en_proyecto, leer     # noqa: F401

from chispita_core import deshacer, ops, utils
from chispita_core.i18n import translator


@pytest.fixture
def otra_escribiendo():
    """Otra Chispita que no termina."""
    p = subprocess.Popen([sys.executable, '-c', f'import sys; sys.path.insert(0, {RAIZ!r})\nfrom chispita_core import utils\n'
                          'with utils.de_a_uno() as si:\n    print(si, flush=True)\n    sys.stdin.read()'],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    assert p.stdout.readline().strip() == b'True'
    yield
    p.communicate(b'')


# Deshacer

def test_deshacer_no_mira_a_mitad_de_camino(en_proyecto, tmp_path, monkeypatch):     # noqa: F811
    """La otra lleva hecha solo la papelera: se daba por avisado todo lo suyo, también lo que todavía le faltaba hacer."""
    app, p, dicho = en_proyecto, tmp_path / 'p', []
    monkeypatch.chdir(p)
    monkeypatch.setattr(utils, 'ESPERA_TURNO', 0.3)
    with utils.de_a_uno() as me_toca:
        assert me_toca
        otra = deshacer.Respaldo('.')
        otra.ajeno('papelera', 'basura.tmp')
        app.undo_ui()
        assert translator.get('undo_ocupado') in salida(app)
        otra.antes_de_escribir('a.txt', b'pisado')
        (p / 'a.txt').write_bytes(b'pisado')
        otra.cerrar()
    app.tema.preguntar = lambda *a, **k: dicho.append(a[2]) or True
    app.undo_ui()
    assert 'a.txt' in dicho[0] and (p / 'a.txt').read_text() == 'uno\n'


def test_deshacer_desde_otra_version(con_git):     # noqa: F811
    """Decía "Todo está como antes" sin cambiar nada, y al volver a la principal seguía hecho y ya sin copia."""
    app, p = con_git
    _pegar(app, f'---CREAR:a.txt---\nmalo\n{FIN}\n{CREAR}')
    git('checkout', '-qb', 'vieja', 'HEAD~1', cwd=p)
    dicho = []
    app.tema.avisar = lambda *a, **k: dicho.append(a[2])
    app.tema.preguntar = lambda *a, **k: True
    app.undo_ui()
    assert dicho == [translator.get('undo_otra_version').format(r='main')] and (p / 'a.txt').read_text() == 'uno\n'
    git('checkout', '-q', 'main', cwd=p)
    app.undo_ui()
    assert (p / 'a.txt').read_text() == 'uno\n' and not (p / 'n.txt').exists() and app._estado_actual[0] == 'status_done'


def test_deshacer_lo_de_antes_de_la_papelera_lo_aclara(en_proyecto, tmp_path, monkeypatch):     # noqa: F811
    app, p, dicho = en_proyecto, tmp_path / 'p', []
    monkeypatch.setattr(ops, 'send2trash', os.remove, raising=False)
    monkeypatch.setattr(ops, '_HAY_SEND2TRASH', True)
    monkeypatch.chdir(p)
    import chispita
    chispita.procesar_supertexto(CREAR, auto_commit=False)
    chispita.procesar_supertexto(f'---TRASH:a.txt---\n{FIN}', auto_commit=False)
    con(app.root, app.undo_ui, lambda d: (dicho.append(leer(d)), boton(d, translator.get('btn_accept')).invoke()))
    assert translator.get('undo_solo_ajeno') in dicho[0] and (p / 'n.txt').exists()
    con(app.root, app.undo_ui, lambda d: (dicho.append(leer(d)), boton(d, translator.get('undo_boton')).invoke()))
    assert translator.get('undo_no_es_lo_ultimo').format(l='a.txt') in dicho[1] and not (p / 'n.txt').exists()


# Dos a la vez

def test_cambiar_de_version_espera_a_la_otra_chispita(con_git, otra_escribiendo, monkeypatch):     # noqa: F811
    import gui
    app, p = con_git
    monkeypatch.setattr(utils, 'ESPERA_TURNO', 0.3)
    subprocess.run(['git', 'checkout', '-qb', 'martes'], cwd=p, check=True)
    (p / 'hoy.txt').write_text('x')
    app.return_to_main_branch_ui()
    assert rama(p) == 'martes' and commits(p) == 1 and translator.get('undo_ocupado') in salida(app)
    assert app._estado_actual[0] == 'status_problem_solo' and gui.ChispitaGUI._de_a_uno(lambda: 1) == (False, None)


def test_dos_ventanas_no_se_pisan_lo_anotado(abrir, tmp_path):      # noqa: F811
    """Las dos leyeron el historial al abrirse: la segunda en anotar borraba lo de la primera."""
    una, otra = abrir(), abrir()
    for app, nombre in ((una, 'p'), (otra, 'q')):
        (tmp_path / nombre).mkdir()
        app.project_path.set(str(tmp_path / nombre))
        _pegar(app, CREAR)
    anotado = json.loads((tmp_path / 'chispita_history.json').read_text(encoding='utf-8'))
    assert {str(tmp_path / 'p'), str(tmp_path / 'q')} <= set(anotado)
    preguntas = []
    una.tema.preguntar = lambda *a, **k: preguntas.append(a) and False
    una.project_path.set(str(tmp_path / 'q'))
    _pegar(una, CREAR)
    assert preguntas, 'lo que se hizo en la otra ventana también está hecho'


# La configuración de antes

def test_la_configuracion_vieja_pasa_a_su_lugar(abrir, tmp_path, monkeypatch):      # noqa: F811
    """Antes quedaba en la carpeta desde donde se abría el programa."""
    import gui
    vieja, nueva = tmp_path / 'vieja', tmp_path / 'nueva'
    for d in (vieja, nueva):
        d.mkdir()
    (vieja / 'gui_config.json').write_text(json.dumps({'language': 'en', 'last_project': '', 'recent_projects': [str(vieja)]}))
    (vieja / 'chispita_history.json').write_text(json.dumps({'x': ['1']}))
    monkeypatch.setattr(gui, 'DATOS', str(nueva))
    monkeypatch.setattr(gui, 'DE_ANTES', str(vieja))
    app = abrir(None)
    assert app.language == 'en' and app.recent_projects == [str(vieja)] and app.history_data == {'x': ['1']}
    monkeypatch.setattr(gui, 'DE_ANTES', str(tmp_path))       # la próxima vez se abre desde otro lado
    app = abrir(None)
    assert app.language == 'en' and app.recent_projects == [str(vieja)] and app.history_data == {'x': ['1']}


@pytest.mark.parametrize('de_quien', [{'language': 'en', 'last_project': '/x'}, {'theme': 'dark'}])
def test_lo_de_otra_carpeta_no_pisa_la_configuracion(abrir, tmp_path, monkeypatch, de_quien):     # noqa: F811
    """Aunque sea más nuevo: puede ser de otro programa, o de hace mucho."""
    import gui
    otra, nueva = tmp_path / 'otra', tmp_path / 'nueva'
    for d, config, cuando in ((otra, de_quien, 2000), (nueva, {'language': 'es', 'recent_projects': ['/mio']}, 1000)):
        d.mkdir()
        (d / 'gui_config.json').write_text(json.dumps(config))
        os.utime(d / 'gui_config.json', (cuando, cuando))
    monkeypatch.setattr(gui, 'DATOS', str(nueva))
    monkeypatch.setattr(gui, 'DE_ANTES', str(otra))
    app = abrir(None)
    assert app.language == 'es' and app.recent_projects == ['/mio']


def test_un_archivo_igual_de_otro_programa_no_se_toma(tmp_path, monkeypatch):
    import gui
    (tmp_path / 'otra').mkdir()
    (tmp_path / 'otra' / 'gui_config.json').write_text('{"theme": "dark"}')
    monkeypatch.setattr(gui, 'DATOS', str(tmp_path / 'nueva'))
    monkeypatch.setattr(gui, 'DE_ANTES', str(tmp_path / 'otra'))
    assert gui.leer_datos('gui_config.json') == {} and not (tmp_path / 'nueva').exists()


# Instalar lo que falta

def test_lo_instalado_para_el_usuario_se_ve_enseguida(tmp_path, monkeypatch):
    import gui
    de_uno = tmp_path / 'paquetes'

    def pip(paquetes, extra=()):
        if not extra:
            return 1, 'ERROR: [Errno 13] Permission denied'
        de_uno.mkdir()          # la primera vez, la carpeta no estaba cuando arrancó Python
        (de_uno / 'paquete_de_prueba_chispita.py').write_text('x = 1')
        return 0, 'Successfully installed'
    monkeypatch.setattr(gui, '_pip_run', pip)
    monkeypatch.setattr(site, 'getusersitepackages', lambda: str(de_uno))
    monkeypatch.setattr(sys, 'path', list(sys.path))
    assert gui.instalar_paquetes(['x']) == (True, 'Successfully installed')
    import paquete_de_prueba_chispita
    assert paquete_de_prueba_chispita.x == 1


def test_si_se_instalo_y_no_se_ve_dice_que_hay_que_reabrir(abrir, monkeypatch):     # noqa: F811
    import gui
    app, dicho = abrir(), []
    while translator.get('req_all_ok').strip() not in salida(app):
        pass                            # primero el chequeo del arranque, que da bien
    monkeypatch.setattr(gui, 'detectar_faltantes', lambda base: ['click'])
    monkeypatch.setattr(gui, 'instalar_paquetes', lambda p: (True, 'Successfully installed'))

    def terminar(d):
        if translator.get('req_install_partial') not in leer(d):
            return False
        dicho.append(leer(d))
    con(app.root, lambda: app._dialogo_requerimientos(['click']), lambda d: boton(d, translator.get('req_install')).invoke(), terminar)
    assert translator.get('req_reabrir') in dicho[0]


# Versiones

@pytest.mark.parametrize('texto', ['HEAD', 'head', ' Head '])
def test_un_nombre_que_git_se_guarda(texto):
    import gui
    assert gui.nombre_de_rama(texto) == ''


# El título y la guía

def test_el_titulo_dice_en_que_proyecto_estas(abrir, tmp_path):     # noqa: F811
    app = abrir()
    solo = app.root.title()
    for nombre in ('Mi juego', 'Otro'):
        ruta = tmp_path / ('carpeta-larga-' * 5) / nombre
        ruta.mkdir(parents=True)
        app.project_path.set(str(ruta))
        assert app.root.title() == f'{nombre} - {solo}'
    app.toggle_language()
    assert app.root.title().startswith('Otro - ')
    app.project_path.set('')
    assert app.root.title() == translator.get('window_title')


@pytest.mark.parametrize('idioma,guia', [('es', 'guia.txt'), ('en', 'guia_en.txt')])
def test_el_menu_copia_la_guia_en_el_idioma(abrir, idioma, guia):       # noqa: F811
    app = abrir((('language', idioma),))
    app.show_menu()
    m = app.menu_abierto
    next(o for o in m.opciones if o.texto == translator.get('menu_copy_guide')).orden()
    m.cerrar()
    with open(os.path.join(RAIZ, guia), encoding='utf-8') as f:
        assert app.root.clipboard_get().strip() == f.read().strip()


# Cancelar

def test_cancelar_no_queda_ofrecido_para_lo_que_sigue(en_proyecto, monkeypatch, tmp_path):      # noqa: F811
    """El reloj de una lectura corta terminaba durante el cambio siguiente, y lo ofrecía cancelar."""
    import gui
    app = en_proyecto
    _pegar(app, LEER)
    (tmp_path / 'motor').mkdir()
    (tmp_path / 'motor' / 'chispita.py').write_text('import time\ntime.sleep(1.5)')
    monkeypatch.setattr(gui, 'BASE', str(tmp_path / 'motor'))
    app._poner_comandos(CREAR)
    app.execute_commands_direct()
    limite = time.monotonic() + 20
    while app.is_running and time.monotonic() < limite:
        app.root.update()
        assert not app.btn_cancelar.winfo_ismapped()
        app.cancelar()
        assert not app._cancelado, 'algo que cambia archivos no se corta'
    assert not app.is_running


@pytest.mark.parametrize('clave', ['output_to', 'Output-To', 'OUTPUT_TO', '**output to**'])
def test_una_lectura_que_escribe_un_archivo_no_se_cancela(en_proyecto, clave):      # noqa: F811
    app = en_proyecto
    app._poner_comandos(f'---EXPORT_SIZES:.---\n{clave}: pesos.csv\n{FIN}')
    app.execute_commands_direct()
    assert not app._lectura
    while app.is_running:
        app.root.update()


# "Ya lo hiciste"

def test_lo_deshecho_por_consola_no_pregunta(en_proyecto, tmp_path):        # noqa: F811
    from chispita_core import acciones
    app = en_proyecto
    _pegar(app, CREAR)
    assert acciones.deshacer(str(tmp_path / 'p'))[0]
    app.tema.preguntar = lambda *a, **k: pytest.fail('preguntó si repetir algo que se había deshecho')
    _pegar(app, CREAR)
    assert (tmp_path / 'p' / 'n.txt').exists()


def test_la_misma_respuesta_en_dos_proyectos(en_proyecto, tmp_path):        # noqa: F811
    from chispita_core import acciones
    app, preguntas = en_proyecto, []
    (tmp_path / 'q').mkdir()
    _pegar(app, CREAR)
    app.project_path.set(str(tmp_path / 'q'))
    _pegar(app, CREAR)
    assert acciones.deshacer(str(tmp_path / 'p'))[0]
    app.tema.preguntar = lambda *a, **k: preguntas.append(a[0]) and False
    _pegar(app, CREAR)
    assert preguntas == ['repetir'], 'en q sigue hecho'
    app.project_path.set(str(tmp_path / 'p'))
    _pegar(app, CREAR)
    assert preguntas == ['repetir'] and (tmp_path / 'p' / 'n.txt').exists()


def test_lo_de_la_otra_no_se_anota_como_propio(en_proyecto, tmp_path, monkeypatch):     # noqa: F811
    """Otra Chispita aplicó algo justo al terminar la de la ventana: deshacer eso no deshace lo propio."""
    from chispita_core import acciones
    app, p, terminar = en_proyecto, str(tmp_path / 'p'), en_proyecto._termino

    def tarde(*a):
        assert acciones.aplicar(CREAR.replace('n.txt', 'otra.txt'), p)[0]
        terminar(*a)
    monkeypatch.setattr(app, '_termino', tarde)
    _pegar(app, CREAR)
    monkeypatch.setattr(app, '_termino', terminar)
    assert acciones.deshacer(p)[0] and os.path.exists(os.path.join(p, 'n.txt'))
    preguntas = []
    app.tema.preguntar = lambda *a, **k: preguntas.append(a[0]) and False
    _pegar(app, CREAR)
    assert preguntas == ['repetir'] and app.current_exports == []
