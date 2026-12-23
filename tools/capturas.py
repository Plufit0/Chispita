"""
tools/capturas.py
=================
Abre Chispita, la lleva a cada una de sus pantallas y guarda una captura de cada
una. Sirve para compararlas con el diseño y para ver cómo quedan en Windows.

    pip install pillow
    python tools/capturas.py CARPETA [--escala 1.5] [--solo 04,08]

Los nombres y rutas que se ven son inventados: trabaja sobre un proyecto de
mentira en una carpeta temporal, no lee la configuración de nadie y no usa
internet. En Linux sin pantalla: xvfb-run -s "-screen 0 2560x2000x24" python ...
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import traceback

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from PIL import ImageGrab  # noqa: E402

import gui  # noqa: E402
import identidad as ident  # noqa: E402
from chispita_core import io as motor_io  # noqa: E402
from chispita_core.i18n import translator  # noqa: E402

FIN = '<<<' + 'END>>>'
PROYECTO = 'C:/Proyectos/Mi juego'
RECIENTES = {'es': [PROYECTO, 'C:/Proyectos/Tienda web', 'C:/Proyectos/Notas'],
             'en': ['C:/Projects/My game', 'C:/Projects/Web shop', 'C:/Projects/Notes']}
DE_MENTIRA = [r[0] for r in RECIENTES.values()]
MONEDA = ('---CREAR:./scripts/moneda.gd---\nextends Area2D\n\nsignal juntada(valor: int)\n'
          '@export var valor := 10\n\nfunc _on_body_entered(cuerpo):\n\tif cuerpo.is_in_group("jugador"):\n'
          f'\t\tjuntada.emit(valor)\n\t\tqueue_free()\n{FIN}\n')
CAMBIO = ('---REPLACE_BLOCK:./scripts/{f}.gd---\n<<<' + 'OLD>>>\n{v}\n<<<' + 'NEW>>>\n'
          + '{n}\n' + FIN + '\n')
VELOCIDAD = CAMBIO.format(f='jugador', v='const VELOCIDAD = 200.0', n='const VELOCIDAD := 240.0')
COIN = ('---CREAR:./scripts/coin.gd---\nextends Area2D\n\nsignal collected(value: int)\n'
        '@export var value := 10\n\nfunc _on_body_entered(body):\n\tif body.is_in_group("player"):\n'
        f'\t\tcollected.emit(value)\n\t\tqueue_free()\n{FIN}\n')
SPEED = CAMBIO.format(f='player', v='const SPEED = 200.0', n='const SPEED := 240.0')
VERSIONES = [('Chispita: 1 REPLACE_BLOCK', 'HEAD -> main', '2026-12-03', '66136ef'),
             ('Enemigos con patrulla', '', '2026-11-21', 'fea0a7b'),
             ('Menú de inicio', 'prueba_salto', '2026-11-15', '266aecd'),
             ('Chispita: 2 CREAR; 1 REPLACE_BLOCK', '', '2026-11-09', 'a6fbd1f'),
             ('Puntaje en pantalla', '', '2026-11-04', '426d9dd'),
             ('Primer prototipo del jugador', '', '2026-11-02', 'c6444eb')]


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


class Fotografo:
    def __init__(self, carpeta, escala, solo):
        self.carpeta, self.escala, self.solo = carpeta, escala, solo
        self.hechas, self.fallas = [], []
        self.real = os.path.join(tempfile.mkdtemp(prefix='chispita_capturas_'), 'Mi juego')
        self._proyecto()
        self._trucos()

    # Lo que hace falta para que se vea siempre igual
    def _proyecto(self):
        for d in ('arte/fondos', 'arte/personajes', 'escenas', 'scripts', 'sonidos'):
            os.makedirs(os.path.join(self.real, d))

    def _jugador(self):
        """El archivo que cambian los ejemplos, como estaba al principio."""
        for nombre, dato in (('jugador', 'VELOCIDAD'), ('player', 'SPEED')):
            if (nombre == 'player') == (translator.language == 'en'):
                with open(os.path.join(self.real, 'scripts', nombre + '.gd'), 'w', encoding='utf-8') as f:
                    f.write(f'extends CharacterBody2D\n\nconst {dato} = 200.0\n')

    def _trucos(self):
        """El proyecto se llama C:/Proyectos/Mi juego aunque viva en una carpeta temporal."""
        abrir, real = gui.abrir, self.real
        # Los respaldos de "Deshacer" tampoco van a la carpeta de nadie
        os.environ['HOME'] = os.environ['USERPROFILE'] = tempfile.mkdtemp(prefix='chispita_casa_')
        ultimo = gui.deshacer.ultimo
        gui.deshacer.ultimo = lambda carpeta: ultimo(real if carpeta in DE_MENTIRA else carpeta)

        def abrir_de_mentira(args, **kw):
            visto = kw.get('cwd')
            if visto in DE_MENTIRA:
                kw['cwd'] = real
                texto = open(args[-1], encoding='utf-8').read()
                with open(args[-1], 'w', encoding='utf-8') as f:
                    f.write(texto.replace(visto, '.'))
                res = abrir(args, **kw)
                comunicar = res.communicate

                def communicate():
                    salida, errores = comunicar()
                    return salida.replace(b'EXPORT_INVENTORY (.)', f'EXPORT_INVENTORY ({visto})'.encode()), errores
                res.communicate = communicate
                return res
            return abrir(args, **kw)
        gui.abrir = abrir_de_mentira
        # Un repositorio propio: que no use uno que haya más arriba
        if shutil.which('git'):
            subprocess.run(['git', 'init', '-q'], cwd=real, check=True)
        gui.os.path.isdir = lambda r, _de=os.path.isdir: r in DE_MENTIRA or _de(r)
        motor_io.is_git_clean = lambda cwd: True
        gui.detectar_faltantes = lambda base: []

    # La ventana
    def abrir(self, idioma='es', proyecto=PROYECTO, antes=None):
        vacia = tempfile.mkdtemp(prefix='chispita_config_')
        os.chdir(vacia)
        gui.DATOS = gui.DE_ANTES = vacia
        if idioma:
            with open('gui_config.json', 'w') as f:
                json.dump({'language': idioma, 'recent_projects': RECIENTES[idioma] if proyecto else []}, f)
        self.raiz = tk.Tk()
        if self.escala:
            self.raiz.tk.call('tk', 'scaling', self.escala * 96 / 72)
        self.raiz.configure(cursor='none' if os.name != 'nt' else '')
        if antes:
            antes(self.raiz)
        app = gui.ChispitaGUI(self.raiz)
        app.check_requirements = lambda: None
        self.raiz.update()
        self.raiz.focus_force()
        self.esperar(0.5)
        self.limpiar(app)
        return app

    def limpiar(self, app):
        app.output_text.config(state=tk.NORMAL)
        app.output_text.delete('1.0', tk.END)
        app.output_text.config(state=tk.DISABLED)
        app.commands_text.delete('1.0', tk.END)

    def cerrar(self):
        for turno in self.raiz.tk.splitlist(self.raiz.tk.call('after', 'info')):
            self.raiz.after_cancel(turno)
        self.raiz.destroy()

    def esperar(self, segundos=0.0, mientras=lambda: False):
        limite = time.monotonic() + max(segundos, 0)
        tope = time.monotonic() + 30
        while (time.monotonic() < limite or mientras()) and time.monotonic() < tope:
            self.raiz.update()
            time.sleep(0.01)

    def correr(self, app, texto):
        app.commands_text.delete('1.0', tk.END)
        app.commands_text.insert('1.0', texto.strip())
        app.history_data = {}
        app.save_history()
        self._jugador()
        app.execute_commands_direct()
        self.esperar(mientras=lambda: app.is_running)
        app.commands_text.yview_moveto(0)

    # La foto
    def foto(self, nombre, *controles, ventana=None):
        """Lo que se ve en la pantalla, recortado a la ventana (o al rectángulo que cubre varias)."""
        self.esperar(0.35)
        controles = controles or (ventana or self.raiz,)
        for v in controles:
            v.lift()
        self.esperar(0.1)
        cajas = [(v.winfo_rootx(), v.winfo_rooty(), v.winfo_rootx() + v.winfo_width(), v.winfo_rooty() + v.winfo_height())
                 for v in controles]
        caja = [f(c[i] for c in cajas) for i, f in enumerate((min, min, max, max))]
        imagen = ImageGrab.grab((max(0, caja[0]), max(0, caja[1]), caja[2], caja[3]), all_screens=False)
        imagen.convert('RGB').save(os.path.join(self.carpeta, nombre + '.png'), optimize=True)
        self.hechas.append(nombre)
        print('  ', nombre, imagen.size, flush=True)

    def dialogo(self, nombre, orden, *pasos, despues=None):
        """Abre un diálogo (que espera a que lo cierren), hace los pasos y le saca la foto."""
        def seguir(faltan):
            abiertos = [v for v in ventanas(self.raiz) if v.winfo_viewable()]
            if not abiertos:
                self.raiz.after(50, seguir, faltan)
                return
            d = abiertos[-1]
            try:
                if faltan:
                    if faltan[0](d) is False:
                        self.raiz.after(50, seguir, faltan)
                    else:
                        self.raiz.after(120, seguir, faltan[1:])
                    return
                self.foto(nombre, ventana=d)
            except Exception:
                self.fallas.append(nombre)
                traceback.print_exc()
            for v in reversed(list(ventanas(self.raiz))):
                v.destroy()
            if despues:
                despues()
        self.raiz.after(150, seguir, list(pasos))
        orden()
        self.esperar(0.1)

    def pedido(self, nombre):
        return not self.solo or any(nombre.startswith(s) for s in self.solo)


def escribir(texto):
    def paso(d):
        campo = next(adentro(d, 'TEntry'))
        campo.delete(0, tk.END)
        campo.insert(0, texto)
        campo.focus_force()
    return paso


def tocar(clave):
    def paso(d):
        texto = translator.get(clave).strip()
        next(b for b in adentro(d, 'TButton') if str(b.cget('text')).strip() == texto).invoke()
    return paso


# ==========================================================================
#  LAS PANTALLAS (los números son los de la guía de diseño)
# ==========================================================================
def principal(f):
    app = f.abrir(proyecto='')
    f.foto('02_vacia')
    f.cerrar()

    app = f.abrir()
    app.commands_text.insert('1.0', MONEDA + VELOCIDAD)
    correr, seguir = app._run_process, threading.Event()
    app._run_process = lambda *a: (seguir.wait(20), app.msg_queue.put(('FINISH', (a[1], a[2], 0))))
    app.execute_commands_direct()
    f.foto('03_ejecutando')
    seguir.set()
    f.esperar(mientras=lambda: app.is_running)
    app._run_process = correr

    f.limpiar(app)
    f.correr(app, MONEDA + VELOCIDAD)
    f.foto('04_termino_bien')
    f.dialogo('42_deshacer', app.undo_ui)
    app.show_menu()
    m = app.menu_abierto
    m._marcar([o.texto for o in m.opciones].index(translator.get('menu_search')))
    f.foto('08_menu', f.raiz, m.ventana)
    m.cerrar()
    c = app.combo_project
    c.event_generate('<Button-1>', x=c.winfo_width() - 10, y=c.winfo_height() // 2)
    f.foto('09_recientes', f.raiz, app.lista_abierta.ventana)
    app.lista_abierta.cerrar()

    f.limpiar(app)
    f.correr(app, MONEDA + CAMBIO.format(f='jugador', v='const VELOCIDAD := 220.0', n='x')
             + CAMBIO.format(f='tienda', v='a', n='b'))
    f.foto('05_con_problemas')
    f.limpiar(app)
    app.commands_text.insert('1.0', '```gdscript\nextends Area2D\n```')
    app.start_execution_thread()
    f.foto('43_sin_comandos_de_chispita')
    f.limpiar(app)
    f.correr(app, f'---EXPORT_TREE:.---\n{FIN}')
    f.foto('06_export_listo')
    app.copy_result()
    f.foto('07_export_copiado')
    f.cerrar()


def exportar(f):
    app = f.abrir()
    app._elegir_carpeta_pc = lambda titulo: PROYECTO
    for nombre, orden in (('12_pedir_ruta', app.export_inventory_ui),
                          ('30_vistazo', lambda: app._mandar('EXPORT_OVERVIEW')),
                          ('31_mapa', lambda: app._mandar('EXPORT_MAP'))):
        f.limpiar(app)
        app.history_data = {}
        orden()
        f.esperar(mientras=lambda: app.is_running)
        f.foto(nombre)
    f.dialogo('32_buscar', app.search_ui, escribir('velocidad'))
    f.limpiar(app)
    app._pedir_texto = lambda *a: 'velocidad'
    app.search_ui()
    f.esperar(mientras=lambda: app.is_running)
    f.foto('33_buscar_resultado')
    f.cerrar()

    app = f.abrir()
    de_verdad, gui.sys.executable, gui.BASE = (gui.sys.executable, gui.BASE), 'C:/Python313/python.exe', 'C:/Chispita'
    app.copy_claude_command()
    gui.sys.executable, gui.BASE = de_verdad
    app.output_text.config(state=tk.NORMAL)
    f.foto('29_conectar_claude')
    f.cerrar()


def dialogos(f):
    def primer_arranque(raiz):
        f.raiz = raiz

        def mirar():
            d = next(ventanas(raiz), None)
            if d is None or not d.winfo_viewable():
                raiz.after(100, mirar)
                return
            f.foto('01_idioma', ventana=d)
            next(b for b in adentro(d, 'TButton') if b.cget('text') == 'Español').invoke()
        raiz.after(400, mirar)
    app = f.abrir(idioma=None, antes=primer_arranque)

    def elegir_arte(d):
        arbol = next(adentro(d, 'Treeview'))
        raiz, = arbol.get_children('')
        arte = next(n for n in arbol.get_children(raiz) if arbol.item(n, 'text').strip() == 'arte')
        arbol.selection_set(arte)
        arbol.focus(arte)
        arbol.event_generate('<<TreeviewOpen>>')      # lo de adentro se lee recién al abrirla
        arbol.item(arte, open=True)
    f.dialogo('10_elegir_carpeta', lambda: app._dialogo_carpeta(f.real), elegir_arte)

    historia = motor_io.get_git_history
    motor_io.get_git_history = lambda cwd: [dict(zip(('msg', 'refs', 'date', 'hash'), v)) for v in VERSIONES]

    def tercera(d):
        t = next(adentro(d, 'Text'))
        t.focus_force()
        for tecla in ('Down', 'Down', 'Down'):
            t.event_generate(f'<{tecla}>')
    f.dialogo('11_historial_git', lambda: app._dialogo_historial(PROYECTO), tercera)
    motor_io.get_git_history = lambda cwd: []
    f.dialogo('37_historial_vacio', lambda: app._dialogo_historial(PROYECTO))
    motor_io.get_git_history = historia

    f.dialogo('13_mensaje_commit', app.git_commit_ui, escribir('Enemigos con patrulla'))
    f.dialogo('14_nombre_rama', lambda: app._pedir_texto(app.t('git_prompt_branch_title'), app.t('git_prompt_branch_msg')),
              escribir('prueba_salto'))
    f.dialogo('15_ayuda', app.show_help)
    app.project_path.set(PROYECTO)
    app.commands_text.insert('1.0', MONEDA)
    app.history_data = {os.path.normpath(PROYECTO): [app.get_hash(app.commands_text.get('1.0', tk.END).strip())]}
    app.save_history()
    f.dialogo('16_comando_repetido', app.start_execution_thread)
    app.project_path.set('')
    f.dialogo('17_error_sin_proyecto', app.start_execution_thread)
    f.dialogo('18_aviso_ruta', app.open_project_folder)
    f.dialogo('34_rama_invalida', lambda: app._avisar('git_err_branch_name', 'problema', 'alert_error_title'))
    app.project_path.set(PROYECTO)
    app.commands_text.delete('1.0', tk.END)
    f.dialogo('35_sin_comandos', app.start_execution_thread)
    f.dialogo('36_falta_guia', lambda: app.copy_guide('no_existe.txt'))
    f.cerrar()


def requerimientos(f):
    app = f.abrir()
    for nombre, faltan, quedan, espera in (('20_requerimientos', ['send2trash'], None, 0),
                                           ('21_requerimientos_instalando', ['send2trash'], [], 9),
                                           ('22_requerimientos_mal', ['send2trash'], ['send2trash'], 0),
                                           ('23_requerimientos_ok', ['send2trash'], [], 0),
                                           ('41_requerimientos_varios', ['send2trash', 'mcp'], [], 9)):
        seguir = threading.Event()
        gui.instalar_paquetes = lambda p, s=seguir, e=espera: (s.wait(e), (True, ''))[1]
        gui.detectar_faltantes = lambda base, q=quedan: list(q or [])

        def terminado(d, n=nombre):
            textos = [str(e.cget('text')) for e in adentro(d, 'TLabel')]
            return translator.get('req_installing') not in textos or None
        pasos = [] if quedan is None else [tocar('req_install')] if espera else [
            tocar('req_install'), lambda d: terminado(d) or False]
        f.dialogo(nombre, lambda: app._dialogo_requerimientos(faltan), *pasos)
        seguir.set()
    f.cerrar()


def bajar(f):
    app = f.abrir()
    app._url_del_portapapeles = lambda: 'https://github.com/autor/tetris-js'
    app._carpeta_repos_inicial = lambda: 'C:/Proyectos'
    f.dialogo('24_bajar_repo', app.download_repo_ui)

    seguir = threading.Event()

    def bajando(url, destino, historial=False, avance=None):
        avance(13002342)
        seguir.wait(9)
        return {'ok': True, 'ruta': 'C:/Proyectos/tetris-js',
                'contenido': translator.get('repo_listo').format(ruta='C:/Proyectos/tetris-js',
                                                                 detalle=translator.get('repo_via_git_corto'))}
    gui.repos.bajar = bajando

    def foto_y_seguir(d):
        f.foto('25_bajar_repo_bajando', ventana=d)
        seguir.set()
    f.raiz.after(150, lambda: None)

    def pasos():
        d = next((v for v in ventanas(f.raiz) if v.winfo_viewable()), None)
        if d is None:
            f.raiz.after(50, pasos)
            return
        tocar('repo_dialog_go')(d)
        f.raiz.after(500, foto_y_seguir, d)
    f.raiz.after(150, pasos)
    app.download_repo_ui()
    f.esperar(mientras=lambda: app.is_running)
    f.foto('28_repo_bajado')

    app._url_del_portapapeles = lambda: 'https://github.com/autor/ya-no-existe'
    gui.repos.bajar = lambda *a, **k: {'ok': False, 'ruta': None, 'contenido': translator.get('repo_no_existe').format(
        url='https://github.com/autor/ya-no-existe')}
    f.dialogo('26_bajar_repo_mal', app.download_repo_ui, tocar('repo_dialog_go'),
              lambda d: None if not app.is_running else False)
    app._url_del_portapapeles = lambda: ''
    f.dialogo('27_bajar_repo_falta', app.download_repo_ui, tocar('repo_dialog_go'))
    f.cerrar()


def ingles_y_minima(f):
    app = f.abrir('en')
    f.correr(app, COIN + SPEED)
    f.foto('19_ingles')
    app.show_menu()
    f.foto('39_menu_ingles', f.raiz, app.menu_abierto.ventana)
    app.menu_abierto.cerrar()
    app._url_del_portapapeles = lambda: 'https://github.com/autor/tetris-js'
    app._carpeta_repos_inicial = lambda: 'C:/Projects'
    f.dialogo('38_bajar_repo_ingles', app.download_repo_ui)
    f.limpiar(app)
    f.correr(app, COIN + CAMBIO.format(f='player', v='const SPEED := 220.0', n='x') + CAMBIO.format(f='shop', v='a', n='b'))
    f.foto('44_con_problemas_ingles')
    f.cerrar()
    app = f.abrir()
    px = app.tema.px
    f.raiz.geometry(f'{px(820)}x{px(600)}')
    f.correr(app, MONEDA + VELOCIDAD)
    f.foto('40_ventana_minima')
    f.cerrar()


GRUPOS = ((principal, ('02', '03', '04', '05', '06', '07', '08', '09', '42', '43')), (exportar, ('12', '29', '30', '31', '32', '33')),
          (dialogos, ('01', '10', '11', '13', '14', '15', '16', '17', '18', '34', '35', '36', '37')),
          (requerimientos, ('20', '21', '22', '23', '41')), (bajar, ('24', '25', '26', '27', '28')),
          (ingles_y_minima, ('19', '38', '39', '40', '44')))


def main():
    ap = argparse.ArgumentParser(description='Guarda una captura de cada pantalla de Chispita.')
    ap.add_argument('carpeta')
    ap.add_argument('--escala', type=float, default=0, help='1, 1.25, 1.5, 2; si no se indica, la de la pantalla')
    ap.add_argument('--solo', default='', help='números separados por coma (corre el grupo entero de cada uno)')
    a = ap.parse_args()
    carpeta = os.path.abspath(a.carpeta)
    os.makedirs(carpeta, exist_ok=True)
    solo = [s.strip() for s in a.solo.split(',') if s.strip()]
    ident.preparar_windows('Chispita.Capturas')
    f = Fotografo(carpeta, a.escala, solo)
    for grupo, numeros in GRUPOS:
        if solo and not set(solo) & set(numeros):
            continue
        print(grupo.__name__, flush=True)
        try:
            grupo(f)
        except Exception:
            f.fallas.append(grupo.__name__)
            traceback.print_exc()
            try:
                f.raiz.destroy()
            except (tk.TclError, AttributeError):
                pass
    print(f'{len(f.hechas)} capturas; fallas: {f.fallas or "ninguna"}')
    return 1 if f.fallas else 0


if __name__ == '__main__':
    sys.exit(main())
