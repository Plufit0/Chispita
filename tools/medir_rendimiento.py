"""Mide cuánto tarda Chispita, con un proyecto grande inventado. No usa internet ni toca nada fuera de su carpeta.

    python tools/medir_rendimiento.py                              mide esta copia y muestra la tabla
    python tools/medir_rendimiento.py --codigo OTRA --json a.json  mide otra copia (por ejemplo, la versión anterior)
    python tools/medir_rendimiento.py --comparar a.json b.json     tabla de antes y después, en Markdown

Si el archivo de --json ya existe se queda con la menor de cada medida: midiendo dos veces cada copia, intercaladas, se va
casi todo el ruido de una máquina compartida. La tabla solo marca diferencias de más del 25 %.

Tarda menos de un minuto. El proyecto inventado tiene 3.000 archivos de código, 3.000 carpetas ajenas (node_modules) y
4.000 versiones de git. Con --datos CARPETA se arma ahí una sola vez y se vuelve a usar.
"""
import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIN = '<<<' + 'END>>>'
ARCHIVOS, AJENAS, VERSIONES, HUELLAS = 3000, 3000, 4000, 20000

# clave -> (qué es, unidad)
MEDIDAS = {
    'apertura': ('Abrir: hasta ver la ventana', 'ms'),
    'motor': ('Arrancar el motor (se paga en cada ejecución)', 'ms'),
    'pegar': ('Pausa al pegar un supertexto de 1 MB', 'ms'),
    'tecla': ('Pausa por cada tecla en ese supertexto', 'ms'),
    'salida': ('Pausa al mostrar 3.000 renglones de salida', 'ms'),
    'menu': ('Pausa al abrir el menú', 'ms'),
    'idioma': ('Pausa al cambiar de idioma', 'ms'),
    'carpeta': ('Pausa al abrir "Contenido de una carpeta"', 'ms'),
    'historial': ('Pausa al abrir el historial de git', 'ms'),
    'principal': ('Pausa al volver a la rama principal', 'ms'),
    'historia_leer': ('Leer el registro de lo ya ejecutado (20.000)', 'ms'),
    'historia_guardar': ('Guardarlo, en cada ejecución', 'ms'),
    'memoria': ('Memoria de más tras 150 ejecuciones', 'MB'),
    'resumen': ('Primer vistazo', 'ms'),
    'arbol': ('Lista de archivos', 'ms'),
    'arbol_clasico': ('Lista de archivos, formato clásico', 'ms'),
    'mapa': ('Mapa del código', 'ms'),
    'buscar': ('Buscar en todo el proyecto', 'ms'),
    'todo': ('Contenido de todo el proyecto', 'ms'),
    'inventario': ('Inventario', 'ms'),
    'pesos': ('Peso por carpeta', 'ms'),
    'duplicados': ('Repetidos (24 archivos de 8 MB, 4 iguales)', 'ms'),
    'crear': ('Crear 300 archivos y guardar en git', 'ms'),
    'parecido': ('Avisar qué hay donde un reemplazo no coincide', 'ms'),
    'buscar_lecturas': ('Buscar: archivos abiertos', 'veces'),
    'mapa_lecturas': ('Mapa: archivos abiertos', 'veces'),
    'resumen_git': ('Primer vistazo: programas de git', 'veces'),
    'arbol_git': ('Lista de archivos: programas de git', 'veces'),
}


# --- El proyecto inventado ----------------------------------------------------------------------------------------
def git(*args, cwd, **kw):
    return subprocess.run(['git', '-c', 'user.name=x', '-c', 'user.email=x@x', '-c', 'commit.gpgsign=false',
                           '-c', 'init.defaultBranch=main', *args], cwd=cwd, check=True, capture_output=True, **kw)


def armar(datos):
    """Proyecto con git, carpeta con archivos repetidos y registro de lo ejecutado."""
    listo = os.path.join(datos, 'listo')
    if os.path.exists(listo):
        return
    p = os.path.join(datos, 'proyecto')
    os.makedirs(p)
    cuerpo = ''.join(f'def paso_{i}(a, b):\n    """Hace el paso {i}."""\n    return a + b * {i}\n\n\n' for i in range(24))
    for i in range(ARCHIVOS):
        carpeta = os.path.join(p, f'parte{i % 30:02d}', f'sub{i % 300:03d}')
        os.makedirs(carpeta, exist_ok=True)
        with open(os.path.join(carpeta, f'modulo{i:04d}.py'), 'w', encoding='utf-8') as f:
            f.write(f'"""Módulo {i}."""\n' + cuerpo)
    for i in range(AJENAS):
        os.makedirs(os.path.join(p, 'node_modules', f'paquete{i // 10:03d}', f'interno{i % 10}'))
    with open(os.path.join(p, 'README.md'), 'w', encoding='utf-8') as f:
        f.write('# Proyecto\nInventado para medir.\n')
    with open(os.path.join(p, '.gitignore'), 'w') as f:
        f.write('node_modules/\nnuevo/\n')
    git('init', '-q', cwd=p)
    git('config', 'user.name', 'x', cwd=p)
    git('config', 'user.email', 'x@x', cwd=p)
    git('config', 'gc.auto', '0', cwd=p)
    pasos = ''.join(f'commit refs/heads/main\ncommitter x <x@x> {1600000000 + i * 3600} +0000\n'
                    f'data <<F\nCambio número {i} del proyecto\nF\n' for i in range(VERSIONES))
    git('fast-import', '--quiet', cwd=p, input=pasos.encode('utf-8'))
    git('add', '.', cwd=p)
    git('commit', '-qm', 'todo', cwd=p)

    r = os.path.join(datos, 'repetidos')
    os.makedirs(r)
    for i in range(24):
        with open(os.path.join(r, f'video{i:02d}.bin'), 'wb') as f:
            f.write((b'%08d' % max(0, i - 3)) * (1024 * 1024))
    with open(os.path.join(datos, 'chispita_history.json'), 'w', encoding='utf-8') as f:
        json.dump({f'C:/proyecto{i}': [f'{i * 1000 + n:032x}' for n in range(HUELLAS // 100)] for i in range(100)}, f, indent=4)
    with open(listo, 'w'):
        pass


# --- Lo que corre adentro de la copia que se mide ---------------------------------------------------------------------
def cronometrar(fn, veces=3):
    tiempos = []
    for _ in range(veces):
        t = time.perf_counter()
        fn()
        tiempos.append((time.perf_counter() - t) * 1000)
    return statistics.median(tiempos)


def hijo_motor(datos):
    """Cada etapa, en el mismo proceso: sin contar el arranque, que se mide aparte."""
    import contextlib
    import io
    import chispita
    from chispita_core import io as cio
    p = os.path.join(datos, 'proyecto')
    os.chdir(p)
    cuenta = {'open': 0, 'subprocess.Popen': 0}
    contar = [False]

    def oir(evento, args):
        if contar[0] and evento in cuenta and (evento != 'open' or str(args[0]).startswith(p)):
            cuenta[evento] += 1
    sys.addaudithook(oir)

    def exportar(tipo, ruta='.', **mods):
        with contextlib.redirect_stdout(io.StringIO()):
            return chispita._ejecutar_export(tipo, ruta, mods, {})
    r = {}
    for clave, fn in (
            ('resumen', lambda: exportar('EXPORT_OVERVIEW')),
            ('arbol', lambda: exportar('EXPORT_TREE')),
            ('arbol_clasico', lambda: exportar('EXPORT_TREE', format='classic')),
            ('mapa', lambda: exportar('EXPORT_MAP')),
            ('buscar', lambda: exportar('EXPORT_SEARCH', pattern='paso_2[0-9].a, b', ignore_case='true')),
            ('todo', lambda: exportar('EXPORT_ALL')),
            ('inventario', lambda: exportar('EXPORT_INVENTORY', format='compact', top='200')),
            ('pesos', lambda: exportar('EXPORT_SIZES', format='compact', depth='2')),
            ('duplicados', lambda: exportar('EXPORT_DUPLICATES', os.path.join(datos, 'repetidos'), format='compact'))):
        fn()                        # la primera calienta el disco y no cuenta
        r[clave] = cronometrar(fn)
        cuenta.update({k: 0 for k in cuenta})
        contar[0] = True
        fn()
        contar[0] = False
        r[clave + '_lecturas'], r[clave + '_git'] = cuenta['open'], cuenta['subprocess.Popen']

    vuelta = [0]

    def crear():
        vuelta[0] += 1
        texto = ''.join(f'---CREAR:./creado/{vuelta[0]}/a{i}.txt---\nhola {i}\n{FIN}\n' for i in range(300))
        with contextlib.redirect_stdout(io.StringIO()):
            chispita.procesar_supertexto(texto)
    r['crear'] = cronometrar(crear)
    largo = '\n'.join(f'    valor_{i} = calcular({i}, "{i * 7}")' for i in range(6000))
    distinto = '\n'.join(f'    valor_{i} = calcular({i}, "otro")' for i in range(3000, 3012))
    r['parecido'] = cronometrar(lambda: cio.fragmento_parecido(largo, distinto))
    return r


def hijo_apertura(_datos):
    import tkinter as tk
    import gui
    gui.DATOS = os.getcwd()
    gui.ident.preparar_windows('Chispita.Medir')
    raiz = tk.Tk()
    gui.ChispitaGUI(raiz)
    raiz.update()
    assert raiz.winfo_viewable()
    print('LISTO', flush=True)
    raiz.destroy()


def _memoria():
    """MB que ocupa este proceso."""
    if os.name != 'nt':
        with open('/proc/self/statm') as f:
            return int(f.read().split()[1]) * os.sysconf('SC_PAGE_SIZE') / 1048576
    import ctypes
    from ctypes import wintypes

    class Cuenta(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('fallos', wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ('pico', 'actual', 'a', 'b', 'c', 'd', 'privada', 'e')]
    c = Cuenta(cb=ctypes.sizeof(Cuenta))
    k = ctypes.WinDLL('kernel32')
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return c.privada / 1048576


def supertexto(archivos, renglones):
    return ''.join(f'---CREAR:./nuevo/m{i}.py---\n' + ''.join(f'    linea_{n} = calcular({n}, {i})\n' for n in range(renglones))
                   + FIN + '\n\n' for i in range(archivos))


class Pulso:
    """La pausa más larga: cuánto pasó, como mucho, sin que la ventana pudiera responder."""

    def __init__(self, raiz):
        self.raiz = raiz

    def _latir(self):
        ahora = time.perf_counter()
        self.peor, self.ultimo = max(self.peor, ahora - self.ultimo), ahora
        self.turno = self.raiz.after(5, self._latir)

    def medir(self, accion, listo=lambda: True, tope=30):
        """Hace `accion`, espera a que `listo()` y cierra los diálogos que haya abierto."""
        import tkinter as tk
        self.raiz.update()
        self.peor, self.ultimo = 0, time.perf_counter()
        self.turno = self.raiz.after(5, self._latir)
        desde = time.monotonic()

        def cerrar():
            abiertas = [v for v in self.raiz.winfo_children() if isinstance(v, tk.Toplevel) and v.winfo_viewable()]
            if abiertas and (listo() or time.monotonic() - desde > tope):
                for v in abiertas:
                    v.destroy()
                return
            self.vigia = self.raiz.after(150, cerrar)
        self.vigia = self.raiz.after(150, cerrar)
        accion()
        while not listo() and time.monotonic() - desde < tope:
            self.raiz.update()
            time.sleep(0.002)
        self.raiz.update()
        self._latir()
        self.raiz.after_cancel(self.turno)
        self.raiz.after_cancel(self.vigia)
        assert time.monotonic() - desde < tope, 'no terminó'
        return self.peor * 1000


def hijo_ventana(datos):
    import tkinter as tk
    import gui
    gui.DATOS = os.getcwd()
    gui.ident.preparar_windows('Chispita.Medir')
    gui.detectar_faltantes = lambda base: []
    raiz = tk.Tk()
    app = gui.ChispitaGUI(raiz)
    raiz.update()
    time.sleep(0.4)
    raiz.update()
    pulso, r, p = Pulso(raiz), {}, os.path.join(datos, 'proyecto')
    app.project_path.set(p)

    grande = supertexto(150, 190)
    app.start_execution_thread = lambda: None      # se mide el pegado; el motor se mide aparte
    raiz.clipboard_clear()
    raiz.clipboard_append(grande)
    r['pegar'] = pulso.medir(app.paste_and_execute)
    r['tecla'] = cronometrar(lambda: (app.commands_text.insert('3.0', 'x'), raiz.update()), 9)
    app.commands_text.delete('1.0', 'end')
    renglones = '\n'.join(f'[ERROR] no se pudo {i}' if i % 9 == 0 else f'  [OK] C:/a/{i}.txt -> C:/b/{i}.txt' for i in range(3000))
    r['salida'] = pulso.medir(lambda: app.log_output(renglones))

    def menu():
        app.show_menu()
        raiz.update()
        app.menu_abierto.cerrar()
    menu()
    r['menu'] = cronometrar(menu)
    r['idioma'] = cronometrar(lambda: (app.toggle_language(), raiz.update()), 4)

    r['carpeta'] = pulso.medir(app.export_folder_ui)
    r['historial'] = pulso.medir(app.git_history_ui)
    git('checkout', '-qb', 'prueba', cwd=p)
    with open(os.path.join(p, 'suelto.txt'), 'w') as f:
        f.write(str(time.time()))
    exito = [gui.translator.get('git_msg_main_success'), '[ERROR]']
    antes = len(app.output_text.get('1.0', 'end'))
    r['principal'] = pulso.medir(app.return_to_main_branch_ui,
                                 lambda: any(e in app.output_text.get('1.0', 'end')[antes - 1:] for e in exito))

    r['historia_leer'] = cronometrar(app.load_history, 5)
    r['historia_guardar'] = cronometrar(app.save_history, 5)

    texto, salida = supertexto(30, 190), '\n'.join(f'[OK] a{i}' for i in range(20))

    def ejecucion():
        raiz.clipboard_clear()
        raiz.clipboard_append(texto)
        app.paste_and_execute()
        app.log_output(salida)
        raiz.update()
    for _ in range(5):
        ejecucion()
    antes = _memoria()
    for _ in range(150):
        ejecucion()
    r['memoria'] = max(0.0, _memoria() - antes)
    raiz.destroy()
    return r


# --- Medir una copia --------------------------------------------------------------------------------------------------
def correr_hijo(cual, codigo, datos, cwd):
    guion = os.path.abspath(__file__)
    arranque = f"import sys; sys.path[:0] = [{codigo!r}]; sys.argv = [{guion!r}]; import runpy; " \
               f"runpy.run_path({guion!r})['hijo']({cual!r}, {datos!r})"
    env = dict(os.environ, CHISPITA_LANG='es', PYTHONIOENCODING='utf-8', HOME=cwd, USERPROFILE=cwd)
    return subprocess.Popen([sys.executable, '-c', arranque], cwd=cwd, env=env, stdout=subprocess.PIPE, text=True, encoding='utf-8')


def hijo(cual, datos):
    r = {'motor': hijo_motor, 'ventana': hijo_ventana, 'apertura': hijo_apertura}[cual](datos)
    if r:
        print('\nRESULTADO ' + json.dumps(r), flush=True)


def resultado(proceso):
    salida = proceso.communicate(timeout=300)[0]
    if proceso.returncode:
        raise SystemExit(f'La medición falló:\n{salida[-2000:]}')
    return json.loads(salida.rsplit('\nRESULTADO ', 1)[1])


def medir(codigo, datos):
    armar(datos)
    r, p = {}, os.path.join(datos, 'proyecto')
    inicio = git('rev-parse', 'main', cwd=p).stdout.decode().strip()
    with tempfile.TemporaryDirectory() as cwd:
        with open(os.path.join(cwd, 'gui_config.json'), 'w') as f:
            json.dump({'language': 'es', 'recent_projects': [cwd]}, f)
        tiempos = []
        for _ in range(6):
            t = time.perf_counter()
            hija = correr_hijo('apertura', codigo, datos, cwd)
            assert 'LISTO' in hija.stdout.readline()
            tiempos.append((time.perf_counter() - t) * 1000)
            hija.communicate()
        r['apertura'] = statistics.median(tiempos[1:])     # la primera calienta el disco
        nada = os.path.join(cwd, 'nada.txt')
        with open(nada, 'w') as f:
            f.write('---EXPORT_FILE:nada.txt---\n' + FIN)
        env = dict(os.environ, CHISPITA_EXPORTS=os.path.join(cwd, 'salida.json'), HOME=cwd, USERPROFILE=cwd)
        motor = lambda: subprocess.run([sys.executable, os.path.join(codigo, 'chispita.py'), nada], cwd=cwd, env=env,
                                       check=True, capture_output=True)
        motor()
        r['motor'] = cronometrar(motor, 7)
        with open(os.path.join(datos, 'chispita_history.json'), 'rb') as a, open(os.path.join(cwd, 'chispita_history.json'), 'wb') as b:
            b.write(a.read())
        for cual in ('ventana', 'motor'):       # de a una: juntas se molestarían
            r.update({**resultado(correr_hijo(cual, codigo, datos, cwd)), **({'motor': r['motor']} if cual == 'motor' else {})})
        # Deja el proyecto como estaba, para la próxima
        git('checkout', '-qf', 'main', cwd=p)
        git('reset', '-q', '--hard', inicio, cwd=p)
        subprocess.run(['git', 'branch', '-D', 'prueba'], cwd=p, capture_output=True)
    return {k: r[k] for k in MEDIDAS}


def tabla(antes, despues=None):
    escribir = lambda v: f'{v:,.0f}'.replace(',', '.') if v >= 10 else f'{v:.1f}'.replace('.', ',')
    if despues is None:
        return '\n'.join(f'{escribir(v):>8} {MEDIDAS[k][1]:<5}  {MEDIDAS[k][0]}' for k, v in antes.items())
    filas = ['| Qué | Antes | Después | |', '|---|---:|---:|---|']
    for k, (que, unidad) in MEDIDAS.items():
        a, d = antes[k], despues[k]
        cambio = '' if max(a, d) < 1 or abs(a - d) < 0.25 * max(a, d) else 'desapareció' if d < 0.5 else f'{a / max(d, 0.1):.1f} veces menos'.replace('.', ',') \
            if d < a else f'**{d / max(a, 0.1):.1f} veces más**'.replace('.', ',')
        filas.append(f'| {que} | {escribir(a)} {unidad} | {escribir(d)} {unidad} | {cambio} |')
    return '\n'.join(filas)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--codigo', default=RAIZ)
    a.add_argument('--datos')
    a.add_argument('--json')
    a.add_argument('--comparar', nargs=2, metavar=('ANTES', 'DESPUES'))
    o = a.parse_args()
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if o.comparar:
        leidos = []
        for ruta in o.comparar:
            with open(ruta, encoding='utf-8') as f:
                leidos.append(json.load(f))
        print(tabla(*leidos))
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        r = medir(os.path.abspath(o.codigo), os.path.realpath(o.datos or os.path.join(tmp, 'datos')))
    if o.json:
        if os.path.exists(o.json):
            with open(o.json, encoding='utf-8') as f:
                r = {k: min(v, r[k]) for k, v in json.load(f).items()}
        with open(o.json, 'w', encoding='utf-8') as f:
            json.dump(r, f)
    print(tabla(r))


if __name__ == '__main__':
    main()
