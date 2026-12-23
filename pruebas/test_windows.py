"""Windows de verdad: arranque, y menú, listas y diálogos con el mouse y el teclado del sistema.
Mueven el mouse y toman el foco: por eso solo corren en GitHub (o con CI=true)."""
import json
import os
import subprocess
import sys
import time

import pytest

if os.name != 'nt' or not os.environ.get('CI'):
    pytest.skip('solo en Windows y en GitHub', allow_module_level=True)

import ctypes
from ctypes import wintypes

import identidad as ident
from chispita_core.i18n import translator
from conftest import RAIZ
from test_pantallas import abierto, abrir, ventanas    # noqa: F401 (abrir es una fixture)

ident.preparar_windows('Chispita.Pruebas')
u32 = ctypes.WinDLL('user32')
u32.GetForegroundWindow.restype = wintypes.HWND
TECLAS = {'Escape': 0x1B, 'Return': 0x0D, 'Tab': 0x09, 'Alt': 0x12, 'Abajo': 0x28}
FIN = '<<<' + 'END>>>'


def apretar(*teclas):
    for t in teclas:
        u32.keybd_event(TECLAS[t], 0, 0, 0)
        time.sleep(0.03)
    for t in reversed(teclas):
        u32.keybd_event(TECLAS[t], 0, 2, 0)


def clic(x, y):
    u32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    u32.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.03)
    u32.mouse_event(4, 0, 0, 0, 0)


def centro(control):
    return control.winfo_rootx() + control.winfo_width() // 2, control.winfo_rooty() + control.winfo_height() // 2


def esperar(raiz, condicion, segundos=5.0):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        raiz.update()
        if condicion():
            return True
        time.sleep(0.01)
    return False


def quieto(raiz, segundos=0.35):
    esperar(raiz, lambda: False, segundos)


def area_de_trabajo():
    r = wintypes.RECT()
    u32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right, r.bottom


def ventanas_de(pid):
    """(manija, título) de las ventanas visibles de ese proceso."""
    halladas = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def mirar(manija, _):
        dueno = wintypes.DWORD()
        u32.GetWindowThreadProcessId(manija, ctypes.byref(dueno))
        if dueno.value == pid and u32.IsWindowVisible(manija):
            texto = ctypes.create_unicode_buffer(200)
            u32.GetWindowTextW(manija, texto, 200)
            if texto.value:
                halladas.append((manija, texto.value))
        return True
    u32.EnumWindows(mirar, 0)
    return halladas


def foto(nombre):
    """La pantalla entera, si se pidió guardar capturas: ahí se ven el ícono y la barra de tareas."""
    carpeta = os.environ.get('CHISPITA_CAPTURAS')
    if carpeta:
        from PIL import ImageGrab
        os.makedirs(carpeta, exist_ok=True)
        ImageGrab.grab().save(os.path.join(carpeta, nombre + '.png'))


@pytest.fixture
def app(abrir):     # noqa: F811
    a = abrir()
    a.root.geometry('+60+40')
    a.root.lift()
    a.root.focus_force()
    quieto(a.root, 0.6)
    return a


@pytest.fixture
def otro_programa():
    """Una ventana de otro proceso, abajo a la derecha."""
    x0, y0, x1, y1 = area_de_trabajo()
    codigo = f"import tkinter as t; r = t.Tk(); r.title('Otro'); r.geometry('260x120+{x1 - 300}+{y1 - 190}'); r.mainloop()"
    p = subprocess.Popen([sys.executable, '-c', codigo])
    limite = time.monotonic() + 10
    while not ventanas_de(p.pid) and time.monotonic() < limite:
        time.sleep(0.05)
    yield x1 - 170, y1 - 110
    p.kill()


def abrir_menu(app):
    clic(*centro(app.btn_menu))
    assert esperar(app.root, lambda: getattr(app, 'menu_abierto', None) and abierto(app.menu_abierto)), 'no abrió'
    quieto(app.root)
    assert abierto(app.menu_abierto), 'se cerró solo'
    return app.menu_abierto


# El menú

def test_menu_con_clic_y_escape(app):
    antes = app.root.focus_get()
    m = abrir_menu(app)
    foto('menu_100' if app.tema.escala == 1 else 'menu_escala')
    apretar('Escape')
    assert esperar(app.root, lambda: not abierto(m))
    quieto(app.root)
    assert app.root.focus_get() is not None and app.root.focus_get() in (antes, app.btn_menu, app.root)


def test_menu_elige_con_un_clic(app, monkeypatch):
    m = abrir_menu(app)
    i = [o.texto for o in m.opciones].index(translator.get('menu_copy_guide_short'))
    y, alto = m.lugares[i]
    clic(m.lienzo.winfo_rootx() + 60, m.lienzo.winfo_rooty() + y + alto // 2)
    assert esperar(app.root, lambda: not abierto(m))
    quieto(app.root)
    assert 'GUÍA CORTA' in app.root.clipboard_get()


def test_menu_se_cierra_con_clic_en_la_ventana(app):
    m = abrir_menu(app)
    clic(*centro(app.output_text))
    assert esperar(app.root, lambda: not abierto(m))


def test_menu_se_cierra_con_clic_en_otro_programa(app, otro_programa):
    app.root.lift()
    m = abrir_menu(app)
    clic(*otro_programa)
    assert esperar(app.root, lambda: not abierto(m)), 'el menú quedó flotando encima de otro programa'


def test_menu_se_cierra_con_alt_tab(app, otro_programa):
    clic(*centro(app.output_text))
    quieto(app.root)
    m = abrir_menu(app)
    apretar('Alt', 'Tab')
    assert esperar(app.root, lambda: not abierto(m))
    apretar('Escape')


def test_menu_entero_en_la_pantalla_con_la_ventana_al_borde(app):
    x0, y0, x1, y1 = area_de_trabajo()
    for x, y in ((x1 - 500, y1 - 700), (x0 - 200, y0)):
        app.root.geometry(f'+{x}+{y}')
        quieto(app.root)
        app.show_menu()
        app.root.update()
        v = app.menu_abierto.ventana
        assert x0 <= v.winfo_rootx() and v.winfo_rootx() + v.winfo_width() <= x1
        assert y0 <= v.winfo_rooty() and v.winfo_rooty() + v.winfo_height() <= y1
        app.menu_abierto.cerrar()


def test_la_ventana_abre_entera_sin_quedar_bajo_la_barra_de_tareas(abrir):     # noqa: F811
    raiz = abrir().root
    quieto(raiz)
    x0, y0, x1, y1 = area_de_trabajo()
    r = wintypes.RECT()
    u32.GetWindowRect(int(raiz.frame(), 16), ctypes.byref(r))
    print('ventana', (r.left, r.top, r.right, r.bottom), 'lugar', (x0, y0, x1, y1))
    borde = 12      # Windows cuenta un borde invisible alrededor
    assert x0 - borde <= r.left and y0 <= r.top and r.right <= x1 + borde and r.bottom <= y1 + borde


def test_carpeta_abierta_y_cerrada_se_dibujan_distinto(abrir):     # noqa: F811
    from tkinter import ttk

    from PIL import ImageGrab
    app = abrir()
    raiz = app.root
    app._puntas_del_arbol()
    arbol = ttk.Treeview(raiz, show='tree', style='Carpetas.Treeview')
    arbol.place(x=0, y=0, width=300, height=300)
    arbol.tkraise()
    filas = [arbol.insert('', 'end', open=n != 1) for n in range(3)]      # abierta, cerrada, abierta
    for fila in filas:
        arbol.insert(fila, 'end')
    quieto(raiz)

    def punta(fila):
        x, y, _, alto = arbol.bbox(fila)
        x, y = arbol.winfo_rootx() + x, arbol.winfo_rooty() + y
        return ImageGrab.grab((x, y, x + alto, y + alto)).tobytes()
    abierta, cerrada, otra = map(punta, filas)
    assert abierta == otra != cerrada


def test_menu_abre_rapido(app):
    tiempos = []
    for _ in range(5):
        desde = time.perf_counter()
        app.show_menu()
        app.root.update()
        tiempos.append(time.perf_counter() - desde)
        app.menu_abierto.cerrar()
        app.root.update()
    print('menú:', ' '.join(f'{t:.3f}' for t in tiempos))
    assert sorted(tiempos)[2] < 0.6


# Recientes

def test_recientes_con_el_mouse(app, tmp_path):
    carpetas = [str(tmp_path / n).replace('\\', '/') for n in ('uno', 'dos')]
    for c in carpetas:
        os.mkdir(c)
    app.recent_projects = list(carpetas)
    app.combo_project['values'] = carpetas
    c = app.combo_project
    clic(c.winfo_rootx() + c.winfo_width() - 14, centro(c)[1])
    assert esperar(app.root, lambda: getattr(app, 'lista_abierta', None) and abierto(app.lista_abierta))
    quieto(app.root)
    m = app.lista_abierta
    y, alto = m.lugares[1]
    clic(m.lienzo.winfo_rootx() + 40, m.lienzo.winfo_rooty() + y + alto // 2)
    assert esperar(app.root, lambda: not abierto(m))
    quieto(app.root)
    assert app.project_path.get() == carpetas[1]


# Diálogos

def adelante():
    """(manija, título) de la ventana que tiene el teclado en Windows."""
    manija = u32.GetForegroundWindow()
    texto = ctypes.create_unicode_buffer(200)
    u32.GetWindowTextW(manija, texto, 200)
    return manija, texto.value


def _con_dialogo(app, orden, pasos):
    """Abre un diálogo, le manda teclas de verdad y espera a que se cierre."""
    quieto(app.root)
    print('antes', adelante(), app.root.focus_get())
    visto = []

    def seguir(faltan):
        abiertos = [v for v in ventanas(app.root) if v.winfo_viewable()]
        if not faltan or not abiertos:
            if not faltan or visto:
                return
            app.root.after(50, seguir, faltan)
            return
        visto.append(abiertos[-1])
        print('con', faltan, adelante(), app.root.focus_get())
        apretar(faltan[0])
        app.root.after(250, seguir, faltan[1:])
    app.root.after(400, seguir, pasos)
    tope = app.root.after(8000, lambda: [v.destroy() for v in list(ventanas(app.root))])
    desde = time.monotonic()
    r = orden()
    app.root.after_cancel(tope)
    quieto(app.root)
    print('después', adelante(), app.root.focus_get())
    assert adelante()[0] == int(app.root.frame(), 16), 'al cerrarse, el teclado no volvió a Chispita'
    assert visto and time.monotonic() - desde < 7, 'no se cerró con el teclado'
    return r


def test_dialogos_con_el_teclado(app):
    _con_dialogo(app, app.show_help, ['Escape'])
    _con_dialogo(app, app.show_help, ['Return'])
    pregunta = lambda: app.tema.preguntar('aviso', 'x', 'x', 'Sí', 'No')     # noqa: E731
    por_defecto = _con_dialogo(app, pregunta, ['Return'])
    assert _con_dialogo(app, pregunta, ['Tab', 'Return']) is not por_defecto, 'Tab pasa al otro botón'
    assert not _con_dialogo(app, pregunta, ['Escape'])


# De punta a punta

def test_pegar_y_ejecutar_con_el_mouse(app, tmp_path):
    (tmp_path / 'p').mkdir()
    app.project_path.set(str(tmp_path / 'p'))
    app.root.clipboard_clear()
    app.root.clipboard_append(f'---CREAR:./ñandú.txt---\nhola\n{FIN}\n')
    clic(*centro(app.btn_run))
    assert esperar(app.root, lambda: (tmp_path / 'p' / 'ñandú.txt').exists() and not app.is_running, 20)
    assert (tmp_path / 'p' / 'ñandú.txt').read_bytes() == b'hola'
    quieto(app.root)
    assert app._estado_actual[0] == 'status_done'


@pytest.mark.parametrize('programa', ['python.exe', 'pythonw.exe'])
def test_arranca_como_lo_abre_la_persona(tmp_path, programa):
    """Primer arranque (pide idioma), elegir con Tab y Enter, cerrar, y el segundo arranque directo a la ventana."""
    ejecutable = os.path.join(os.path.dirname(sys.executable), programa)
    if not os.path.exists(ejecutable):      # en un entorno virtual están en Scripts
        ejecutable = os.path.join(sys.base_prefix, programa)

    guardado = os.path.join(RAIZ, 'gui_config.json')        # se guarda junto al programa, se lo abra desde donde se lo abra
    if os.path.exists(guardado):
        os.remove(guardado)

    def arrancar():
        desde = time.monotonic()
        p = subprocess.Popen([ejecutable, os.path.join(RAIZ, 'gui.py')], cwd=tmp_path, stderr=subprocess.PIPE)
        while not ventanas_de(p.pid):
            assert p.poll() is None, p.stderr.read().decode(errors='replace')
            assert time.monotonic() - desde < 30, 'no apareció ninguna ventana'
            time.sleep(0.02)
        print(programa, f'ventana a los {time.monotonic() - desde:.2f} s', ventanas_de(p.pid))
        return p

    def cerrar(p):
        for manija, _ in ventanas_de(p.pid):
            u32.PostMessageW(manija, 0x10, 0, 0)
        assert p.wait(10) == 0 and p.stderr.read().strip() == b''

    p = arrancar()
    try:
        time.sleep(1.5)
        foto(f'arranque_{programa[:-4]}_1_idioma')
        assert u32.GetForegroundWindow() in [m for m, _ in ventanas_de(p.pid)], 'la ventana de idioma no quedó adelante'
        apretar('Tab')
        apretar('Return')
        time.sleep(2.5)
        foto(f'arranque_{programa[:-4]}_2_ventana')
        with open(guardado, encoding='utf-8') as f:
            assert json.load(f)['language'] in ('es', 'en')
        assert not (tmp_path / 'gui_config.json').exists()
        cerrar(p)
        p = arrancar()
        time.sleep(1.5)
        foto(f'arranque_{programa[:-4]}_3_otra_vez')
        cerrar(p)
    finally:
        p.kill()
        if os.path.exists(guardado):
            os.remove(guardado)


def test_la_ventana_abierta_sin_consola_recibe_la_salida(tmp_path):
    """Con pythonw.exe (acceso directo sin consola negra) el motor corre con ese mismo programa."""
    ejecutable = os.path.join(sys.base_prefix, 'pythonw.exe')
    (tmp_path / 't.txt').write_text(f'---CREAR:./é.txt---\nx\n{FIN}\n', encoding='utf-8')
    r = subprocess.run([ejecutable, os.path.join(RAIZ, 'chispita.py'), str(tmp_path / 't.txt')], cwd=tmp_path,
                       capture_output=True, timeout=60)
    assert '[OK]' in r.stdout.decode('utf-8') and (tmp_path / 'é.txt').exists(), (r.stdout, r.stderr)
