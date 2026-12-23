"""Menú, recientes, diálogos y salida, con la ventana de verdad. Sin pantalla se saltean."""
import json
import os
import re
import subprocess
import threading
import time

import pytest
from conftest import RAIZ, git, ventana_nueva

from chispita_core.i18n import translator

tk = pytest.importorskip('tkinter')

OPCIONES = ['menu_copy_guide_short', 'menu_copy_guide', 'menu_connect_claude',
            'menu_overview', 'menu_map', 'menu_search', 'menu_tree_full', 'menu_tree_folders',
            'menu_export_folder', 'menu_export_all',
            'menu_sizes', 'menu_inventory', 'menu_duplicates',
            'menu_undo', 'menu_git_commit', 'menu_git_history', 'menu_git_main']


@pytest.fixture
def abrir(tmp_path, monkeypatch):
    """Abre la ventana con la configuración que se pida (None: primer arranque)."""
    import gui
    monkeypatch.setattr(gui, 'DATOS', str(tmp_path))
    monkeypatch.setattr(gui, 'DE_ANTES', str(tmp_path))
    monkeypatch.setattr(gui, 'detectar_faltantes', lambda base: [])
    raices = []

    def _abrir(config=(('language', 'es'),), antes=lambda raiz: None):
        if config is not None:
            (tmp_path / 'gui_config.json').write_text(json.dumps(dict(config)))
        raiz = ventana_nueva()
        raices.append(raiz)
        antes(raiz)
        app = gui.ChispitaGUI(raiz)
        raiz.update()
        return app
    yield _abrir
    for raiz in raices:
        try:
            raiz.destroy()
        except tk.TclError:
            pass
    translator.set_language('es')


def ventanas(control):
    for hijo in control.winfo_children():
        if isinstance(hijo, tk.Toplevel):
            yield hijo
        yield from ventanas(hijo)


def adentro(control, clase):
    for hijo in control.winfo_children():
        if hijo.winfo_class() == clase:
            yield hijo
        yield from adentro(hijo, clase)


def boton(dialogo, texto):
    return next(b for b in adentro(dialogo, 'TButton') if str(b.cget('text')).strip() == texto.strip())


def leer(dialogo):
    return ' | '.join(str(e.cget('text')) for e in adentro(dialogo, 'TLabel'))


def con(raiz, orden, *pasos):
    """Hace `orden`, que espera a que se cierre un diálogo, y mientras tanto los pasos sobre el diálogo de arriba.
    Un paso que devuelve False todavía no puede: se repite. Al final cierra lo que haya quedado abierto."""
    fallas, turno, limite = [], [], time.monotonic() + 10

    def cerrar_todo():
        for v in reversed(list(ventanas(raiz))):
            v.destroy()

    def seguir(faltan):
        abiertas = [v for v in ventanas(raiz) if v.winfo_viewable()]
        try:
            listo = bool(abiertas) and faltan[0](abiertas[-1]) is not False
            assert listo or time.monotonic() < limite, 'el diálogo no llegó a donde se esperaba'
        except Exception as e:
            fallas.append(e)
            listo = True
        if not listo:
            turno[:] = [raiz.after(50, seguir, faltan)]
        elif fallas or len(faltan) == 1:
            turno[:] = [raiz.after(100, cerrar_todo)]
        else:
            turno[:] = [raiz.after(100, seguir, faltan[1:])]
    turno[:] = [raiz.after(150, seguir, pasos)]
    resultado = orden()
    raiz.after_cancel(turno[0])
    if fallas:
        raise fallas[0]
    return resultado


def tecla(ventana, *teclas):
    for t in teclas:
        control = ventana.focus_get() or ventana
        control.focus_force()
        control.event_generate(f'<{t}>')
        if ventana.winfo_exists():
            ventana.update()


def menu(app):
    app.show_menu()
    app.root.update()
    return app.menu_abierto


def abierto(desplegable):
    return bool(desplegable.ventana.winfo_exists())


# El menú

def test_el_menu_tiene_todo_y_en_el_mismo_orden(abrir):
    m = menu(abrir())
    assert [o.texto for o in m.opciones if o.orden] == [translator.get(c) for c in OPCIONES]
    assert len(m.rayas) == 3
    assert all(o.icono for o in m.opciones if o.orden)


def test_el_menu_con_teclado(abrir, monkeypatch):
    app = abrir()
    hechos = []
    monkeypatch.setattr(app, 'export_tree', lambda: hechos.append('lista'))
    m = menu(app)
    assert m.actual is None
    tecla(m.lienzo, 'Up')
    assert m.actual == len(m.opciones) - 1, 'para arriba da la vuelta'
    tecla(m.lienzo, 'Home')
    assert m.actual == 0
    vistos = []
    for _ in range(len(m.opciones) - 1):
        vistos.append(m.actual)
        tecla(m.lienzo, 'Down')
    assert all(m.opciones[i].orden for i in vistos), 'los títulos se saltean'
    m._marcar([o.texto for o in m.opciones].index(translator.get('menu_tree_full')))
    tecla(m.lienzo, 'Return')
    app.root.update()
    assert hechos == ['lista'] and not abierto(m)


def test_escape_y_el_clic_afuera_cierran_sin_hacer_nada(abrir, monkeypatch):
    app = abrir()
    monkeypatch.setattr(app, 'copy_guide', lambda *_: pytest.fail('no tenía que hacer nada'))
    app.btn_menu.focus_force()
    app.root.update()
    m = menu(app)
    tecla(m.lienzo, 'Down', 'Escape')
    assert not abierto(m)
    app.root.update()
    assert app.root.focus_get() is app.btn_menu, 'el teclado vuelve a donde estaba'
    m = menu(app)
    m.lienzo.event_generate('<ButtonPress-1>', x=20, y=20)
    assert abierto(m)
    m.lienzo.event_generate('<ButtonPress-1>', x=-30, y=20)
    assert not abierto(m)


@pytest.mark.parametrize('ancho,alto', [(1366, 768), (800, 500), (640, 300)])
def test_el_menu_entra_en_pantallas_chicas(abrir, monkeypatch, ancho, alto):
    app = abrir()
    monkeypatch.setattr(app.tema, 'pantalla', lambda control: (0, 0, ancho, alto))
    m = menu(app)
    v = m.ventana
    assert v.winfo_rooty() >= 0 and v.winfo_rooty() + v.winfo_height() <= alto
    assert v.winfo_rootx() >= 0 and v.winfo_rootx() + v.winfo_width() <= ancho
    tecla(m.lienzo, 'End')
    y, h = m.lugares[m.actual]
    assert m.lienzo.canvasy(0) <= y and y + h <= m.lienzo.canvasy(m.lienzo.winfo_height()), 'el último queda a la vista'


def test_recientes(abrir, tmp_path):
    app = abrir({'language': 'es', 'recent_projects': ['C:/Proyectos/Uno', 'C:/Proyectos/Dos']})
    c = app.combo_project
    c.event_generate('<Button-1>', x=30, y=c.winfo_height() // 2)
    assert not hasattr(app, 'lista_abierta'), 'un clic en el texto es para escribir'
    c.event_generate('<Button-1>', x=c.winfo_width() - 10, y=c.winfo_height() // 2)
    app.root.update()
    lista = app.lista_abierta
    assert [(o.texto, o.detalle) for o in lista.opciones] == [('Uno', 'C:/Proyectos/Uno'), ('Dos', 'C:/Proyectos/Dos')]
    tecla(lista.lienzo, 'End', 'Return')
    app.root.update()
    assert app.project_path.get() == 'C:/Proyectos/Dos'
    assert json.loads((tmp_path / 'gui_config.json').read_text())['last_project'] == 'C:/Proyectos/Dos'


# Primer arranque

def test_la_ventana_de_idioma_aparece_la_primera_vez(abrir, tmp_path):
    visto = []

    def elegir(raiz):
        def mirar():
            for v in ventanas(raiz):
                visto.append(bool(v.winfo_viewable()))
                boton(v, 'English').invoke()
        raiz.after(400, mirar)
        raiz.after(5000, lambda: [v.destroy() for v in ventanas(raiz)])     # si no aparece, que no se cuelgue
    app = abrir(None, elegir)
    assert visto == [True]
    assert app.root.winfo_viewable() and 'Paste and run' in app.btn_run.cget('text')


# La salida

@pytest.mark.parametrize('problema', [False, True])
def test_el_cierre_lleva_tilde_solo_si_salio_todo_bien(abrir, problema):
    app = abrir()
    app._hubo_problema = problema
    app.log_output('[OK] CREADO (1): ./a.txt\n' + translator.get('cli_done').strip())
    t = app.output_text
    renglones = {t.get(f'{n}.0', f'{n}.end'): t.tag_names(f'{n}.0') for n in range(1, int(t.index('end').split('.')[0]))}
    cierre = next(v for k, v in renglones.items() if translator.get('cli_done').strip() in k)
    creado = next(v for k, v in renglones.items() if 'CREADO' in k)
    assert 'nodo:bien' in creado
    assert ('nodo:bien' in cierre) is not problema


@pytest.mark.parametrize('comando', ['---TRASH:./noexiste---', '---BATCH_MOVE:./sub---\na.txt'])
def test_un_problema_de_verdad_deja_el_cierre_sin_tilde(abrir, tmp_path, comando):
    """Lo que no se movió porque ya había otro con ese nombre también es un problema: antes decía 'Terminó bien'."""
    from test_identidad_e_idiomas import _ejecutar
    app = abrir()
    (tmp_path / 'p' / 'sub').mkdir(parents=True)
    for archivo in ('a.txt', 'sub/a.txt'):
        (tmp_path / 'p' / archivo).write_text('x')
    app.project_path.set(str(tmp_path / 'p'))
    _ejecutar(app, app.root, comando)
    app.root.update()
    t = app.output_text
    assert not t.search(translator.get('cli_done').strip(), '1.0')
    donde = t.search(translator.get('cli_done_falta').strip(), '1.0')
    assert donde and 'nodo:problema' in t.tag_names(donde)


# Avisos, preguntas y datos

def test_la_pregunta_responde_como_la_de_antes(abrir):
    app = abrir()

    def preguntar():
        return app.tema.preguntar('repetir', 'T', '¿Seguro?', 'Sí', 'No')
    assert con(app.root, preguntar, lambda d: tecla(d, 'Return')) is True
    assert con(app.root, preguntar, lambda d: tecla(d, 'Escape')) is False
    assert con(app.root, preguntar, lambda d: boton(d, 'No').invoke()) is False
    assert con(app.root, preguntar, lambda d: boton(d, 'Sí').invoke()) is True


def test_comando_repetido(abrir, monkeypatch, tmp_path):
    app = abrir()
    corridas = []
    monkeypatch.setattr(app, '_run_process', lambda *_: corridas.append(1))
    app.project_path.set(str(tmp_path))
    app.commands_text.insert('1.0', '---CREAR:a.txt---\nx\n<<<' + 'END>>>')
    app.history_data = {os.path.normpath(str(tmp_path)): [app.get_hash(app.commands_text.get('1.0', 'end').strip())]}
    con(app.root, app.start_execution_thread, lambda d: boton(d, 'No').invoke())
    assert not app.is_running and translator.get('log_dejavu_cancel').strip() in app.output_text.get('1.0', 'end')
    con(app.root, app.start_execution_thread, lambda d: boton(d, 'Sí').invoke())
    assert app.is_running


def _pegar(app, texto):
    """Copiar la respuesta y tocar "Pegar y ejecutar"."""
    app.root.clipboard_clear()
    app.root.clipboard_append(texto)
    app.root.update()
    app.paste_and_execute()
    limite = time.monotonic() + 30
    while app.is_running and time.monotonic() < limite:
        app.root.update()
        time.sleep(0.02)


@pytest.fixture
def en_proyecto(abrir, tmp_path):
    app = abrir()
    (tmp_path / 'p').mkdir()
    (tmp_path / 'p' / 'a.txt').write_text('uno\n')
    app.project_path.set(str(tmp_path / 'p'))
    return app


FIN = '<<<' + 'END>>>'
MAL = '---CREAR:n.txt---\nx\n' + FIN + '\n---REPLACE_BLOCK:a.txt---\n<<<' + 'OLD>>>\ntres\n<<<' + 'NEW>>>\ndos\n' + FIN


def test_lo_que_salio_mal_queda_para_copiar(en_proyecto, tmp_path):
    app = en_proyecto
    _pegar(app, MAL)
    assert app._estado_actual[0] == 'status_problem' and not (tmp_path / 'p' / 'n.txt').exists()
    app.copy_result()
    para_la_ia = app.root.clipboard_get()
    assert 'a.txt' in para_la_ia and translator.get('inf_pedido_todo') in para_la_ia
    # Lo que falló se puede reintentar sin que pregunte por repetido, y al salir bien ya no se ofrece copiar
    (tmp_path / 'p' / 'a.txt').write_text('tres\n')
    _pegar(app, MAL)
    assert (tmp_path / 'p' / 'a.txt').read_text() == 'dos\n'
    assert app._estado_actual[0] == 'status_done' and app.btn_copy.instate(['disabled'])


def test_mirar_dos_veces_no_pregunta(en_proyecto):
    for _ in range(2):
        _pegar(en_proyecto, '---EXPORT_TREE:.---\n' + FIN)
        assert en_proyecto._estado_actual[0] == 'status_export'


@pytest.mark.parametrize('idioma,guia', [('es', 'guia_corta.txt'), ('en', 'guia_corta_en.txt')])
def test_una_respuesta_sin_comandos_da_la_guia(en_proyecto, idioma, guia):
    app = en_proyecto
    if idioma == 'en':
        app.toggle_language()
    _pegar(app, '```python\nprint("hola")\n```')
    app.copy_result()
    texto = app.root.clipboard_get()
    completa = open(os.path.join(RAIZ, guia), encoding='utf-8').read().rstrip().split('\n')
    assert completa[0] in texto and completa[-1] not in texto, 'pide la respuesta de nuevo, no "Listo"'


@pytest.mark.parametrize('guia', ['guia.txt', 'guia_en.txt', 'guia_corta.txt', 'guia_corta_en.txt'])
def test_pegar_la_guia_no_ejecuta_sus_ejemplos(en_proyecto, tmp_path, guia):
    _pegar(en_proyecto, open(os.path.join(RAIZ, guia), encoding='utf-8').read())
    assert os.listdir(tmp_path / 'p') == ['a.txt']
    assert translator.get('log_es_la_guia') in en_proyecto.output_text.get('1.0', 'end')


def test_deshacer_desde_el_menu(en_proyecto, tmp_path):
    app, a = en_proyecto, tmp_path / 'p' / 'a.txt'
    con(app.root, app.undo_ui, lambda d: tecla(d, 'Return'))       # todavía no hay nada
    _pegar(app, MAL.replace('tres', 'uno'))
    assert a.read_text() == 'dos\n' and translator.get('log_se_puede_deshacer') in app.output_text.get('1.0', 'end')
    dicho = []
    con(app.root, app.undo_ui, lambda d: dicho.append(leer(d)), lambda d: boton(d, 'Cancelar').invoke())
    assert a.read_text() == 'dos\n' and 'a.txt' in dicho[0] and 'n.txt' in dicho[0]
    con(app.root, app.undo_ui, lambda d: boton(d, 'Deshacer').invoke())
    assert a.read_text() == 'uno\n' and not (tmp_path / 'p' / 'n.txt').exists()


def test_la_carpeta_ya_no_esta(abrir, tmp_path):
    app = abrir()
    app.project_path.set(str(tmp_path / 'borrada'))
    app.commands_text.insert('1.0', MAL)
    dicho = []
    con(app.root, app.start_execution_thread, lambda d: dicho.append(leer(d)), lambda d: tecla(d, 'Return'))
    assert translator.get('alert_path_empty') in dicho[0] and not app.is_running


@pytest.mark.parametrize('orden,clave', [('start_execution_thread', 'alert_no_project'), ('open_project_folder', 'alert_path_empty'),
                                         ('git_history_ui', 'alert_path_empty'), ('show_help', None)])
def test_avisos(abrir, orden, clave):
    app = abrir()
    dicho = []
    con(app.root, getattr(app, orden), lambda d: dicho.append(leer(d)), lambda d: tecla(d, 'Return'))
    assert (translator.get(clave) if clave else 'Pegar y ejecutar') in dicho[0]


def test_pedir_texto(abrir):
    app = abrir()

    def pedir():
        return app._pedir_texto('Título', 'Mensaje:')

    def escribir(d):
        next(adentro(d, 'TEntry')).insert(0, '  hola ')
    assert con(app.root, pedir, escribir, lambda d: tecla(d, 'Return')) == 'hola'
    assert con(app.root, pedir, escribir, lambda d: tecla(d, 'Escape')) is None
    assert con(app.root, pedir, lambda d: tecla(d, 'Return')) is None


# Diálogos con contenido

def test_elegir_carpeta(abrir, proyecto):
    app = abrir()

    def elegir(d):
        arbol = next(adentro(d, 'Treeview'))
        raiz, = arbol.get_children('')
        src = next(n for n in arbol.get_children(raiz) if arbol.item(n, 'text').strip() == 'src')
        arbol.selection_set(src)
        arbol.focus(src)
        boton(d, translator.get('btn_accept')).invoke()
    assert con(app.root, lambda: app._dialogo_carpeta(str(proyecto)), elegir) == 'res://src'
    assert con(app.root, lambda: app._dialogo_carpeta(str(proyecto)), lambda d: tecla(d, 'Escape')) is None


@pytest.mark.parametrize('mas_nueva_arriba', [True, False])
def test_viajar_a_una_version(abrir, repo_origen, monkeypatch, mas_nueva_arriba):
    git('checkout', '-q', 'nube/arreglo', cwd=repo_origen)
    # La fecha decide el orden de la lista: con la elegida abajo y con la elegida arriba
    monkeypatch.setenv('GIT_COMMITTER_DATE', '2030-01-01T00:00:00' if mas_nueva_arriba else '2020-01-01T00:00:00')
    git('commit', '-q', '--amend', '--no-edit', cwd=repo_origen)
    app = abrir()
    monkeypatch.chdir(repo_origen)
    viaje = translator.get('git_btn_travel')
    estados = []

    def mirar(d):
        texto = next(adentro(d, 'Text')).get('1.0', 'end')
        assert re.search(r'^dos\n.*nube/arreglo.*\d{4}-\d\d-\d\d', texto, re.M), texto
        estados.append(boton(d, viaje).instate(['disabled']))
        renglones = [r for r in texto.split('\n') if r in ('uno', 'dos')]
        assert renglones == (['dos', 'uno'] if mas_nueva_arriba else ['uno', 'dos'])
        tecla(next(adentro(d, 'Text')), 'End' if mas_nueva_arriba else 'Home')
        estados.append(boton(d, viaje).instate(['disabled']))
        d.after(10, boton(d, viaje).invoke)

    def nombrar(d):
        next(adentro(d, 'TEntry')).insert(0, 'prueba_salto')
        tecla(d, 'Return')
    con(app.root, lambda: app._dialogo_historial(str(repo_origen)), mirar, nombrar)
    assert estados == [True, False], 'Viajar se prende al elegir una versión'
    rama = subprocess.run(['git', 'rev-parse', '--abbrev-ref', 'HEAD'], cwd=repo_origen, capture_output=True, text=True)
    assert rama.stdout.strip() == 'prueba_salto' and (repo_origen / 'a.txt').read_text() == 'uno'


def test_bajar_repo_que_falla_y_despues_anda(abrir, monkeypatch, tmp_path):
    import gui
    app = abrir()
    monkeypatch.setattr(app, '_url_del_portapapeles', lambda: 'https://github.com/autor/juego')
    monkeypatch.setattr(app, '_carpeta_repos_inicial', lambda: str(tmp_path))
    respuestas = [{'ok': False, 'contenido': '[ERROR] No se pudo.', 'ruta': None},
                  {'ok': True, 'contenido': '[OK] Listo.', 'ruta': str(tmp_path / 'juego')}]
    monkeypatch.setattr(gui.repos, 'bajar', lambda *a, **k: respuestas.pop(0))
    bajar = translator.get('repo_dialog_go')
    dicho = []

    def leer_y_repetir(d):
        if boton(d, bajar).instate(['disabled']):
            return False
        dicho.append(leer(d))
        boton(d, bajar).invoke()
    con(app.root, app.download_repo_ui, lambda d: boton(d, bajar).invoke(), leer_y_repetir,
        lambda d: False if app.is_running else None)
    assert 'No se pudo.' in dicho[0] and '[ERROR]' not in dicho[0]
    assert app.project_path.get().endswith('/juego') and not app.is_running


def test_a_mitad_de_una_descarga_no_se_cierra(abrir, monkeypatch, tmp_path):
    import gui
    app = abrir()
    seguir = threading.Event()
    monkeypatch.setattr(app, '_url_del_portapapeles', lambda: 'https://github.com/autor/juego')
    monkeypatch.setattr(app, '_carpeta_repos_inicial', lambda: str(tmp_path))
    monkeypatch.setattr(gui.repos, 'bajar', lambda *a, **k: (seguir.wait(8), {'ok': False, 'contenido': '[ERROR] No.', 'ruta': None})[1])
    abierto_todavia = []

    def cancelar(d):
        tecla(d, 'Escape')
        abierto_todavia.append(bool(d.winfo_exists()))
        seguir.set()
    con(app.root, app.download_repo_ui, lambda d: boton(d, translator.get('repo_dialog_go')).invoke(), cancelar,
        lambda d: False if app.is_running else None, lambda d: tecla(d, 'Escape'))
    assert abierto_todavia == [True]


@pytest.mark.parametrize('sale_bien', [True, False])
def test_requerimientos(abrir, monkeypatch, sale_bien):
    import gui
    app = abrir()
    while translator.get('req_all_ok').strip() not in app.output_text.get('1.0', 'end'):
        app.root.update()               # primero el chequeo del arranque, que da bien
    faltan = ['send2trash']
    monkeypatch.setattr(gui, 'detectar_faltantes', lambda base: list(faltan))
    monkeypatch.setattr(gui, 'instalar_paquetes', lambda p: (faltan.clear() if sale_bien else None, (sale_bien, ''))[1])
    dicho = []

    def instalar(d):
        b = boton(d, translator.get('req_install'))
        b.invoke()
        assert b.instate(['disabled'])

    def terminar(d):
        if translator.get('req_installing') in leer(d):
            return False
        dicho.append((leer(d), boton(d, translator.get('req_install')).instate(['disabled'])))
    con(app.root, lambda: app._dialogo_requerimientos(['send2trash']), instalar, terminar)
    texto, apagado = dicho[0]
    assert apagado is sale_bien
    assert (translator.get('req_install_ok').split('] ')[-1] if sale_bien else translator.get('req_install_partial')) in texto
    # Cerrada antes de que se cierre sola, no deja un temporizador suelto: a veces le cerraba el diálogo siguiente
    tcl = app.root.tk
    turnos = [str(tcl.splitlist(tcl.call('after', 'info', t))[0]) for t in tcl.splitlist(tcl.call('after', 'info'))]
    assert [t for t in turnos if t[0].isdigit() and not tcl.call('info', 'commands', t.split()[0])] == []


def test_no_quedan_ventanas_viejas_del_sistema():
    codigo = open(os.path.join(RAIZ, 'gui.py'), encoding='utf-8').read()
    assert not re.search(r'messagebox|simpledialog|tk\.Menu\(|tk\.Toplevel\(', codigo)
