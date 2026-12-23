import tkinter as tk
from tkinter import ttk, filedialog
import json
import os
import re
import site
import subprocess
import sys
import tempfile
import threading
import queue
import unicodedata
import importlib.util
from datetime import datetime
import hashlib

import iconos
import identidad as ident
from chispita_core import acciones, deshacer, repos
from chispita_core.i18n import translator
from chispita_core.parser import ordenes
from chispita_core.utils import abrir, correr, de_a_uno

BASE = os.path.dirname(os.path.abspath(__file__))
DATOS = BASE        # dónde van las preferencias y el historial: junto al programa, se lo abra desde donde se lo abra
DE_ANTES = os.getcwd()
CONFIG, HISTORIAL = "gui_config.json", "chispita_history.json"
# Va acá porque iconos.py es el mismo archivo en las dos herramientas.
iconos.ICONOS.setdefault("deshacer", [(1, "l", [(4.5, 8.5), (19.5, 8.5), (19.5, 19.5), (8, 19.5)], 5),
                                      (2, "l", [(9, 4), (4.5, 8.5), (9, 13)])])
TERMINO = (0, 3)            # con qué termina chispita.py si llegó al final (3: hubo problemas). Otro número: se cortó
FIN = "<<<" + "END>>>"      # partida para que el parser no se confunda al leer este archivo

# ==========================================
#   CHEQUEO DE REQUERIMIENTOS
# ==========================================
# Si el nombre del paquete de pip difiere del nombre de importación, mapearlo acá.
IMPORT_OVERRIDES = {}


def _lugares(*nombre):
    """Junto al programa; si ahí no se puede escribir (instalado para todos, un pendrive trabado), en la carpeta personal."""
    return [os.path.join(c, *nombre) for c in (DATOS, os.path.join(os.path.expanduser('~'), '.chispita'))]


def leer_datos(nombre):
    """
    El más nuevo de los que haya, o {}. Las versiones anteriores los dejaban en la carpeta desde donde se abría el programa:
    si no hay ninguno y está ahí, se pasa a su lugar.
    """
    def fecha(ruta):
        try:
            return os.path.getmtime(ruta)
        except OSError:
            return -1
    lugares = _lugares(nombre)
    for ruta in [*sorted(lugares, key=fecha, reverse=True), os.path.join(DE_ANTES, nombre)]:
        try:
            with open(ruta, encoding='utf-8') as f:
                datos = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(datos, dict):
            if ruta not in lugares:
                if nombre == CONFIG and 'last_project' not in datos:
                    continue                        # es de otro programa
                guardar_datos(nombre, datos)
            return datos
    return {}


def guardar_datos(nombre, datos):
    """Devuelve si se pudo. Se escribe aparte y se cambia de una: un corte de luz no deja el archivo por la mitad."""
    for ruta in _lugares(nombre):
        try:
            os.makedirs(os.path.dirname(ruta), exist_ok=True)
            with open(ruta + '.nuevo', 'w', encoding='utf-8') as f:
                json.dump(datos, f, indent=4)
            os.replace(ruta + '.nuevo', ruta)
            return True
        except OSError:
            pass
    return False


def nombre_de_rama(texto):
    """'Versión del martes' -> 'Version-del-martes'. Vacío si no queda nada que sirva."""
    texto = unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode()
    texto = re.sub(r'[^A-Za-z0-9_]+', '-', texto).strip('-')
    return '' if texto.upper() == 'HEAD' else texto     # git se guarda ese


def motivo_de_pip(salida):
    """Por qué no se pudo instalar, en palabras simples cuando se reconoce, y lo que dijo pip."""
    lineas = [l.strip() for l in salida.splitlines() if l.strip()]
    ultima = next((l for l in reversed(lineas) if l.upper().startswith('ERROR')), lineas[-1] if lineas else '')
    ultima = re.sub(r'^ERROR:\s*', '', ultima)[:200]
    for patron, clave in ((r'No module named pip', 'req_sin_pip'),
                          (r'NameResolution|name resolution|getaddrinfo|NewConnectionError|ProxyError|Timeout|Connection\w*Error'
                           r'|Network is unreachable', 'req_sin_internet'),
                          (r'Permission ?(denied|Error)|Access is denied|WinError 5\b|Errno 13', 'req_sin_permiso')):
        if re.search(patron, salida, re.IGNORECASE):
            return f"{translator.get(clave)} ({ultima})" if ultima else translator.get(clave)
    return ultima


def _leer_requerimientos(base_dir):
    """Lee requirements.txt y devuelve los nombres de paquete (sin versión)."""
    path = os.path.join(base_dir, "requirements.txt")
    nombres = []
    if not os.path.exists(path):
        return nombres
    try:
        with open(path, "r", encoding="utf-8") as f:
            for linea in f:
                linea = linea.strip()
                if not linea or linea.startswith("#"):
                    continue
                nombre = re.split(r"[<>=!~; ]", linea, maxsplit=1)[0].strip()
                if nombre:
                    nombres.append(nombre)
    except Exception:
        pass
    return nombres


def _nombre_import(pip_name):
    return IMPORT_OVERRIDES.get(pip_name, pip_name.replace("-", "_"))


def detectar_faltantes(base_dir):
    """Devuelve la lista de paquetes de requirements.txt que NO están instalados."""
    faltantes = []
    for pip_name in _leer_requerimientos(base_dir):
        try:
            existe = importlib.util.find_spec(_nombre_import(pip_name)) is not None
        except Exception:
            existe = False
        if not existe:
            faltantes.append(pip_name)
    return faltantes


def _pip_run(paquetes, extra=None):
    """Corre pip install. Devuelve (returncode, salida)."""
    cmd = [sys.executable, "-m", "pip", "install"]
    if extra:
        cmd += extra
    cmd += list(paquetes)
    proc = correr(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    salida = proc.stdout.decode("utf-8", errors="replace") if proc.stdout else ""
    return proc.returncode, salida


def instalar_paquetes(paquetes):
    """
    Instala paquetes con estrategia robusta:
      1) Forma normal (funciona en la mayoría, incluidos entornos virtuales).
      2) Si falla, Plan B: 'pip install --user' (para máquinas con líos de
         permisos). --user NO se usa primero porque rompe dentro de venvs.
    Devuelve (ok, salida_combinada).
    """
    code, salida = _pip_run(paquetes)
    if code == 0:
        return True, salida
    code2, salida2 = _pip_run(paquetes, extra=["--user"])
    if code2 == 0:
        _mirar_lo_del_usuario()
        return True, salida2
    return False, salida + "\n--- Plan B (--user) ---\n" + salida2


def _mirar_lo_del_usuario():
    """La primera vez que se instala con --user, Python todavía no mira en esa carpeta: parecía que no se había instalado."""
    try:
        site.addsitedir(site.getusersitepackages())
    except Exception:
        pass


def _apretar(evento):
    """Enter en un botón que no está al pie de la ventana: aprieta ese, no el principal."""
    evento.widget.invoke()
    return "break"


class ChispitaGUI:
    def __init__(self, root):
        self.root = root
        self.tema = ident.Tema(root, "chispita")
        self.translator = translator
        self.language = 'es' # Idioma por defecto

        self.project_path = tk.StringVar()
        self.carpeta_repos = ""
        self.current_exports = []
        self.is_running = False
        self.history_data = {}
        self.recent_projects = []
        self.language_configured = False
        # Temporales propios de esta ventana: con dos abiertas a la vez, no se pisan.
        base_temp = os.path.join(tempfile.gettempdir(), f"chispita_{os.getpid()}_{id(self):x}")
        self.temp_comandos, self.temp_exports = base_temp + ".txt", base_temp + ".json"
        self.textos = []        # (control, clave): lo que cambia al cambiar de idioma
        self._hubo_problema = self._hay_resultado = False
        self._para_recordar = None
        self._proceso = None
        self._lectura = 0               # la ejecución que se puede cancelar: solo lecturas. 0, ninguna
        self._vuelta = 0                # cuántas ejecuciones van
        self._cancelado = self._sin_guardar = False
        self._respaldo_antes = None     # lo último que se podía deshacer antes de ejecutar
        self._respaldo = None           # el nombre del de la última ejecución
        self._proyecto_del_resultado = ''
        self._para_deshacer = 0     # letras que guarda Ctrl+Z del cuadro de comandos
        # Antes que nada: la ventana de idioma es la primera que se ve y ya tiene que llevar la marca
        root.iconphoto(True, *(self.tema.marca('chispita', lado) for lado in (64, 48, 32, 24, 16)))

        self.load_config()
        # Primer arranque (sin idioma guardado): elegir idioma ANTES de todo,
        # así el cartel de requerimientos ya sale en el idioma correcto.
        if not self.language_configured:
            elegido = self._elegir_idioma_inicial()
            self.language = elegido
            self.translator.set_language(elegido)
            self.save_config()
        else:
            self.translator.set_language(self.language) # Aplicar idioma cargado

        self.setup_window()
        self.load_history()
        self.create_widgets()

        self.msg_queue = queue.Queue()
        self.check_queue()

        # Recién ahora (con idioma ya definido) se chequean los requerimientos.
        self.root.after(300, self.check_requirements)

    def t(self, clave, **kw):
        texto = self.translator.get(clave)
        return texto.format(**kw) if kw else texto

    # ----------------------------------------------------------------
    #  Diálogos (la ventana, el pie y los avisos son de identidad.py)
    # ----------------------------------------------------------------
    def _avisar(self, clave, cual='aviso', titulo='alert_notice_title', padre=None):
        self.tema.avisar(cual, self.t(titulo), self.t(clave), self.t('btn_accept'), padre)

    def _pedir_texto(self, titulo, mensaje, padre=None):
        """Pide una línea de texto. Devuelve None si se cancela o queda vacía."""
        d = self.tema.dialogo(titulo, 440, padre)
        valor, resultado = tk.StringVar(), {'v': None}

        def aceptar():
            resultado['v'] = valor.get().strip() or None
            d.cerrar()

        campo, _ = self.tema.campo(d.cuerpo, mensaje, valor)
        d.boton(self.t('btn_accept'), aceptar, principal=True)
        d.boton(self.t('btn_cancel'), d.cerrar)
        d.abrir(campo)
        return resultado['v']

    def _elegir_idioma_inicial(self):
        """Cartel de primer arranque: solo elegir idioma (English / Español)."""
        self.root.withdraw()
        px = self.tema.px
        d = self.tema.dialogo(self.t('lang_chooser_title'), 400)
        resultado = {'lang': 'es'}

        ttk.Label(d.cuerpo, image=self.tema.marca('chispita', 64), style="EnTarjeta.TLabel").pack(pady=(px(12), px(12)))
        ttk.Label(d.cuerpo, text="Chispita", style="Titular.EnTarjeta.TLabel").pack()
        ttk.Label(d.cuerpo, text=self.t('lang_chooser_title'), style="Campo.EnTarjeta.TLabel").pack(pady=(px(6), px(22)))
        fila = tk.Frame(d.cuerpo, background=ident.SUPERFICIE)
        fila.pack(fill=tk.X, pady=(0, px(4)))

        def elegir(idioma):
            resultado['lang'] = idioma
            d.cerrar()

        # Iguales: ninguno de los dos es el recomendado
        for columna, (nombre, idioma) in enumerate((("English", 'en'), ("Español", 'es'))):
            fila.columnconfigure(columna, weight=1, uniform="idiomas")
            b = ttk.Button(fila, text=nombre, style="EnTarjeta.TButton", command=lambda i=idioma: elegir(i))
            b.bind("<Return>", _apretar)
            b.grid(row=0, column=columna, sticky="ew", padx=(0, px(5)) if columna == 0 else (px(5), 0))
        d.abrir()
        self.root.deiconify()
        return resultado['lang']

    def check_requirements(self):
        """Chequea requirements.txt; si falta algo, ofrece instalarlo."""
        faltantes = detectar_faltantes(BASE)
        if faltantes:
            self._dialogo_requerimientos(faltantes)
        else:
            self.log_output(self.t('req_all_ok'))

    def _dialogo_requerimientos(self, faltantes):
        """Ventana con los requerimientos faltantes + botones Instalar / Ignorar."""
        tema, px = self.tema, self.tema.px
        d = tema.dialogo(self.t('req_dialog_title'), 460)
        d.cuerpo.columnconfigure(1, weight=1)
        dibujo = ttk.Label(d.cuerpo, style="EnTarjeta.TLabel")
        dibujo.grid(row=0, column=0, rowspan=3, sticky="n", padx=(0, px(16)))
        paso = ident.Giro(tema, dibujo, lambda imagen: dibujo.configure(image=imagen))
        paso.mostrar('aviso')
        ttk.Label(d.cuerpo, text=self.t('req_missing_header'), style="EnTarjeta.TLabel", wraplength=px(350),
                  justify=tk.LEFT).grid(row=0, column=1, sticky="w", pady=(px(12), px(8)))
        lista = ident.Hilo(tema, d.cuerpo, faltantes, 'espera')
        lista.marco.grid(row=1, column=1, sticky="w")
        estado = ttk.Label(d.cuerpo, text=" ", style="EnTarjeta.TLabel", wraplength=px(350), justify=tk.LEFT)
        estado.grid(row=2, column=1, sticky="w", pady=(px(14), 0))
        estado_pip = {}

        def worker():
            try:
                estado_pip['ok'], estado_pip['out'] = instalar_paquetes(faltantes)
            except Exception as e:
                estado_pip['out'] = str(e)
            estado_pip['done'] = True

        def poll():
            if not d.ventana.winfo_exists():
                return
            if not estado_pip.get('done'):
                self.root.after(300, poll)
                return
            importlib.invalidate_caches()
            aun_faltan = detectar_faltantes(BASE)
            for i, paquete in enumerate(faltantes):
                lista.mostrar('problema' if paquete in aun_faltan else 'bien', i)
            if not aun_faltan:
                paso.mostrar('bien')
                estado.config(text=re.sub(r'^\[\w+\]\s*', '', self.t('req_install_ok')), foreground=ident.BIEN)
                self.log_output(self.t('req_install_ok'))
                # Con el reloj de la ventana principal: si esta se cierra antes, tkinter le daba el suyo a otro diálogo
                self.root.after(1400, lambda: d.ventana.winfo_exists() and d.cerrar())
            else:
                paso.mostrar('problema')
                texto = f"{self.t('req_install_partial')} {', '.join(aun_faltan)}"
                motivo = self.t('req_reabrir') if estado_pip.get('ok') else motivo_de_pip(estado_pip.get('out') or '')
                if motivo:
                    texto += "\n" + self.t('req_por_que', m=motivo)
                estado.config(text=texto, foreground=ident.PROBLEMA)
                self.log_output(f"[ERROR] {texto}")
                btn_instalar.state(["!disabled"])
                btn_ignorar.state(["!disabled"])

        def instalar():
            btn_instalar.state(["disabled"])
            btn_ignorar.state(["disabled"])
            paso.mostrar('marcha')
            lista.mostrar('espera')
            estado.config(text=self.t('req_installing'), foreground=ident.TEXTO_2)
            self.log_output(self.t('req_log_installing'))
            estado_pip.clear()
            threading.Thread(target=worker, daemon=True).start()
            self.root.after(300, poll)

        btn_instalar = d.boton(self.t('req_install'), instalar, principal=True)
        btn_ignorar = d.boton(self.t('req_ignore'), d.cerrar)
        d.abrir()

    def load_history(self):
        """Se vuelve a leer antes de usarlo: puede haber otra ventana anotando en el mismo."""
        self.history_data = leer_datos(HISTORIAL) or self.history_data

    def save_history(self):
        guardar_datos(HISTORIAL, self.history_data)

    def get_hash(self, text):
        return hashlib.md5(text.encode('utf-8')).hexdigest()
    
    def setup_window(self):
        px = self.tema.px
        self._titulo()
        x0, y0, x1, y1 = self.tema.pantalla(self.root)
        barra = px(40)          # el título de la ventana
        ancho = min(px(980), x1 - x0 - px(20))
        alto = min(px(780), y1 - y0 - barra)
        lugar = ""
        # Con poco lugar (una notebook al 150 %), donde la pone Windows quedaba tapada por la barra de tareas
        if alto + barra > (y1 - y0) * 0.8:
            lugar = ident.ubicar(x0 + (x1 - x0 - ancho) // 2, y0 + (y1 - y0 - barra - alto) // 2)
        self.root.geometry(f"{ancho}x{alto}{lugar}")
        self.root.minsize(min(px(820), ancho), min(px(600), alto))
    
    def load_config(self):
        config = leer_datos(CONFIG)
        if config.get('language') in ('es', 'en'):
            self.language = config['language']
            self.language_configured = True
        self.carpeta_repos = config.get('repos_folder') or ''
        self.recent_projects = [r for r in config.get('recent_projects') or [config.get('last_project')] if r]
        if self.recent_projects:
            self.project_path.set(self.recent_projects[0])

    def save_config(self):
        current = self.project_path.get().strip()
        if current:
            if current in self.recent_projects:
                self.recent_projects.remove(current)
            self.recent_projects.insert(0, current)
            self.recent_projects = self.recent_projects[:5]
            
            if hasattr(self, 'combo_project'):
                self.combo_project['values'] = self.recent_projects
                
        config = {
            'last_project': current,
            'recent_projects': self.recent_projects,
            'language': self.language, # Guardar idioma actual
            'repos_folder': self.carpeta_repos
        }
        if not guardar_datos(CONFIG, config) and hasattr(self, 'output_text') and not self._sin_guardar:
            self._sin_guardar = True        # una vez alcanza
            self.log_output(self.t('log_sin_guardar_config'))
    
    def _con_texto(self, control, clave):
        """Registra un control cuyo texto cambia con el idioma."""
        control.config(text=self.t(clave))
        self.textos.append((control, clave))
        return control

    def _boton(self, padre, clave, comando, icono=None, estilo="TButton"):
        b = ttk.Button(padre, command=comando, style=estilo)
        if icono:
            color = self.tema.ac.sobre if estilo.startswith("Principal") else ident.TEXTO
            # Con su propio dibujo apagado: si no, tkinter lo muestra punteado.
            b.config(image=(self.tema.icono(icono, color), "disabled", self.tema.icono(icono, ident.TEXTO_APAGADO)),
                     compound=tk.LEFT)
            self._con_texto(b, clave).config(text=" " + self.t(clave))
        else:
            self._con_texto(b, clave)
        return b

    def _boton_icono(self, padre, icono, clave_pista, comando):
        """Botón de un ícono solo: siempre lleva una aclaración al pasar el mouse."""
        b = ttk.Button(padre, image=self.tema.icono(icono, ident.TEXTO_2, 20), style="Icono.Suelto.TButton", command=comando)
        self.tema.pista(b, lambda: self.t(clave_pista))
        return b

    @staticmethod
    def _ordenes(texto):
        """En qué renglones empieza cada orden del supertexto, con el mismo criterio que el parser: lo que está adentro
        de una orden (hasta su cierre) no cuenta."""
        return [renglon for renglon, _ in ordenes(texto)]

    def _vacio(self, _=None):
        """La ayuda del cuadro de comandos se ve solo mientras no hay nada escrito."""
        if self.commands_text.get("1.0", "2.0").strip() or self.commands_text.index("end-1c") != "1.0":
            self.lbl_vacio.place_forget()
        else:
            self.lbl_vacio.place(relx=0.5, rely=0.5, anchor=tk.CENTER)

    def create_widgets(self):
        tema, px = self.tema, self.tema.px

        # Cabecera
        derecha = tema.cabecera('chispita', "Chispita", self.t('app_tagline'))
        self.lbl_bajada = self._con_texto(tema.bajada, 'app_tagline')
        self.btn_help = self._boton_icono(derecha, 'ayuda', 'help_button', self.show_help)
        self.btn_help.pack(side=tk.RIGHT)
        self.btn_lang = ttk.Button(derecha, style="Suelto.TButton", command=self.toggle_language)
        self._con_texto(self.btn_lang, 'lang_switch')
        self.btn_lang.pack(side=tk.RIGHT, padx=px(4))

        cuerpo = ttk.Frame(self.root, padding=(px(18), 0, px(18), px(16)))
        cuerpo.pack(fill=tk.BOTH, expand=True)
        cuerpo.columnconfigure(0, weight=1)
        cuerpo.rowconfigure(0, weight=11, uniform="cuadros")
        cuerpo.rowconfigure(2, weight=10, uniform="cuadros")

        # De la IA a tu proyecto
        self.traslado = tema.traslado(cuerpo, ("", ""), ("", ""), reparto=(3, 2))
        self.traslado.marco.grid(row=0, column=0, sticky="nsew")
        for lado, claves in zip(self.traslado.titulares, (('from_word', 'from_ai'), ('to_word', 'to_project'))):
            for etiqueta, clave in zip(lado, claves):
                self._con_texto(etiqueta, clave)
        de, para = self.traslado.de, self.traslado.para

        self.lbl_commands = self._con_texto(ttk.Label(de, style="Campo.EnTarjeta.TLabel"), 'commands_label')
        self.lbl_commands.pack(anchor=tk.W, pady=(0, px(6)))
        caja = tema.hundido(de)
        caja.configure(padding=(px(4), px(8), px(4), px(8)))
        caja.pack(fill=tk.BOTH, expand=True)
        self.pl_comandos = tema.planilla(caja, alto=5, hundido=True, numerar=self._ordenes)
        self.pl_comandos.marco.pack(fill=tk.BOTH, expand=True)
        self.commands_text = self.pl_comandos.texto
        self.commands_text.configure(undo=True)
        self.lbl_vacio = self._con_texto(ttk.Label(caja, style="Chica.EnHundido.TLabel", justify=tk.CENTER,
                                                   wraplength=px(240)), 'commands_empty')
        self.lbl_vacio.bind("<Button-1>", lambda e: self.commands_text.focus_set())
        self.commands_text.bind("<<Modified>>", self._vacio, add="+")
        self._vacio()

        fila = ttk.Frame(para, style="EnTarjeta.TFrame")
        fila.pack(fill=tk.X, pady=(0, px(6)))
        self.lbl_project = self._con_texto(ttk.Label(fila, style="Campo.EnTarjeta.TLabel"), 'project_label')
        self.lbl_project.pack(side=tk.LEFT)
        # Con una ruta larga, en el cuadro no se llega a ver en qué proyecto se está
        self.lbl_nombre = ttk.Label(fila, style="EnTarjeta.TLabel", width=1)
        self.lbl_nombre.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(px(8), 0))
        self.combo_project = ttk.Combobox(para, textvariable=self.project_path, values=self.recent_projects, width=10)
        self.combo_project.pack(fill=tk.X)
        self.combo_project.bind("<Return>", lambda e: self.save_config())
        self.combo_project.bind("<Configure>", lambda e: self.combo_project.xview_moveto(1), add="+")
        self.combo_project.bind("<<ComboboxSelected>>", lambda e: self.save_config())
        self.combo_project.bind("<Button-1>", self._recientes)
        self.combo_project.bind("<Down>", self._recientes)
        self.btn_browse = self._boton(para, 'browse_button', self.browse_folder, 'carpeta', "Renglon.TButton")
        self.btn_browse.pack(fill=tk.X, pady=(px(12), 0))
        self.btn_open_folder = self._boton(para, 'open_folder_button', self.open_project_folder, 'abrir_afuera', "Renglon.TButton")
        self.btn_open_folder.pack(fill=tk.X)
        self.btn_repo = self._boton(para, 'repo_button', self.download_repo_ui, 'bajar', "Renglon.TButton")
        self.btn_repo.pack(fill=tk.X)
        # Con la ventana en su mínimo se achican los cuadros de texto, nunca estos botones
        para.update_idletasks()
        cuerpo.rowconfigure(0, minsize=self.traslado.marco.winfo_reqheight())

        # Botones, en el lugar de siempre: entre los comandos y la salida
        self.btns_frame = ttk.Frame(cuerpo, padding=(px(6), px(8)))
        self.btns_frame.grid(row=1, column=0, sticky="ew")
        self.btn_run = self._boton(self.btns_frame, 'run_button', self.paste_and_execute, 'ejecutar', "Principal.TButton")
        self.btn_run.pack(side=tk.LEFT)
        # Copiar tiene tres aspectos y un solo tamaño: apagado (no hay nada), destacado (hay algo nuevo), normal (ya copiado)
        self.btn_copy = self._boton(self.btns_frame, 'copy_button', self.copy_result, 'copiar')
        self.btn_copy.state(["disabled"])
        self.btn_copy.pack(side=tk.LEFT, padx=px(10), fill=tk.Y)
        self.btn_save_export = self._boton(self.btns_frame, 'save_button', self.save_exports, 'guardar')
        self.btn_save_export.state(["disabled"])
        self.btn_save_export.pack(side=tk.LEFT, fill=tk.Y)
        self.btn_menu = self._boton(self.btns_frame, 'menu_button', self.show_menu, 'menu')
        self.btn_menu.pack(side=tk.RIGHT, fill=tk.Y)
        self.btn_cancelar = self._boton(self.btns_frame, 'btn_cancel', self.cancelar)     # aparece si una lectura tarda

        # Salida, con el estado en su título
        self.resultado = tema.resultado(cuerpo, "", alto=5)
        self.resultado.marco.grid(row=2, column=0, sticky="nsew")
        self.lbl_console = self._con_texto(self.resultado.titulo, 'console_label')
        self.lbl_status = self.resultado.estado
        self.output_text = self.resultado.planilla.texto
        self.output_text.configure(state=tk.DISABLED)
        self._estado('status_ready')
        self.project_path.trace_add('write', self._cambio_el_proyecto)
        self._cambio_el_proyecto()

    @staticmethod
    def _nombre(ruta):
        return re.split(r'[\\/]', ruta.rstrip('\\/'))[-1] or ruta

    def _titulo(self):
        """Primero la carpeta: es lo que se llega a leer en la barra de tareas."""
        ruta = self.project_path.get().strip()
        self.root.title(f"{self._nombre(ruta)} - {self.t('window_title')}" if ruta else self.t('window_title'))

    def _cambio_el_proyecto(self, *_):
        """El nombre a la vista, y lo que se había leído del otro proyecto ya no se copia."""
        ruta = self.project_path.get().strip()
        self.lbl_nombre.config(text=self._nombre(ruta))
        self._titulo()
        self.root.after_idle(lambda: self.combo_project.winfo_exists() and self.combo_project.xview_moveto(1))
        if self.current_exports and not self.is_running and os.path.normpath(ruta) != self._proyecto_del_resultado:
            self._olvidar_resultado()
            self._estado('status_ready')

    def _estado(self, clave, icono=None, color=ident.TEXTO_2):
        """En qué anda: escrito en el título de la salida y dibujado en el paso, entre la IA y el proyecto."""
        self._estado_actual = (clave, icono, color)
        cual = {'reloj': 'marcha', 'tilde': 'bien', 'alerta': 'problema'}.get(icono, 'listo')
        # "Listo" y "Terminó bien" a secas ya los dice el dibujo: se escribe solo lo que agrega algo
        self.resultado.mostrar(cual, "" if clave in ('status_ready', 'status_done') else self.t(clave))
        # Un resultado que espera va de vuelta a la IA: el paso se da vuelta y se enciende igual que "Copiar resultado"
        self.traslado.mostrar('vuelta' if clave == 'status_export' else 'ida' if cual == 'listo' else cual)

    def toggle_language(self):
        new_lang = 'en' if self.translator.language == 'es' else 'es'
        self.language = new_lang
        self.translator.set_language(new_lang)
        self.update_ui_text()
        self.save_config()

    def update_ui_text(self):
        self._titulo()
        for control, clave in self.textos:
            con_icono = 'image' in control.keys() and str(control.cget('image'))
            control.config(text=(" " if con_icono else "") + self.t(clave))
        self._estado(*self._estado_actual)

    def _recientes(self, evento):
        """La lista de proyectos recientes: el nombre de cada carpeta y abajo su ruta."""
        combo = self.combo_project
        clic = evento.type == tk.EventType.ButtonPress
        if clic and combo.identify(evento.x, evento.y).endswith('textarea'):
            return None                 # un clic en el texto es para escribir
        combo.focus_set()

        def elegir(ruta):
            self.project_path.set(ruta)
            combo.icursor(tk.END)
            combo.event_generate("<<ComboboxSelected>>")

        rutas = list(self.recent_projects)
        opciones = [ident.Opcion(self._nombre(r), lambda r=r: elegir(r), detalle=r) for r in rutas]
        if opciones:
            actual = self.project_path.get().strip()
            self.lista_abierta = self.tema.menu(combo, [opciones], ancho=combo.winfo_width() - 2, arriba=False,
                                                derecha=False, elegida=rutas.index(actual) if actual in rutas else None)
        return "break"

    def browse_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.project_path.set(folder)
            self.save_config()
            self.log_output(f"{self.translator.get('log_project_set')} {folder}")

    def open_project_folder(self):
        folder = self.project_path.get().strip()
        if not folder or not os.path.exists(folder):
            self._avisar('alert_path_empty')
            return
            
        try:
            if sys.platform == "win32":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
            self.log_output(f"{self.translator.get('log_folder_open')} {folder}")
        except Exception as e:
            self.log_output(f"{self.translator.get('log_folder_open_error')} {e}")

    def paste_and_execute(self):
        if self.is_running: return
        try:
            content = self.root.clipboard_get()
            if not isinstance(content, str) or not content.strip():
                raise tk.TclError("Contenido no es texto")
                
            # Un emoji cortado al medio no se puede guardar ni ejecutar
            content = content.encode('utf-16', 'surrogatepass').decode('utf-16', 'replace')
            self._poner_comandos(content)
            self.start_execution_thread()
        except tk.TclError:
            self.log_output(self.translator.get('log_clipboard_empty'))
        except Exception as e:
            self.log_output(f"{self.translator.get('log_paste_error')} {e}")

    TOPE_DESHACER = 4_000_000

    def _poner_comandos(self, texto):
        """Cambia todo lo que hay en el cuadro. Ctrl+Z recuerda cada texto que pasó por ahí: después de un día de trabajo
        eran cientos de megas. Pasado el tope se olvida de los viejos; el último cambio siempre se puede deshacer."""
        cuadro = self.commands_text
        cambio = len(cuadro.get("1.0", tk.END)) + len(texto)
        self._para_deshacer += cambio
        if self._para_deshacer > self.TOPE_DESHACER:
            cuadro.edit_reset()
            self._para_deshacer = cambio
        cuadro.delete("1.0", tk.END)
        cuadro.insert("1.0", texto)

    def _sin_trabar(self, tarea):
        """Hace `tarea` (que no puede tocar la ventana) en otro hilo, la espera con la ventana viva y devuelve su
        resultado. Lo que termina enseguida ni se nota."""
        res = {}

        def trabajar():
            try:
                res['valor'] = tarea()
            except Exception as e:
                res['falla'] = e
        hilo = threading.Thread(target=trabajar)
        hilo.start()
        hilo.join(0.05)
        if hilo.is_alive():
            antes = self._estado_actual
            self._ocupado(True)
            self._estado('status_running', 'reloj')
            try:
                while hilo.is_alive():
                    self.root.update()
                    hilo.join(0.01)
                self._ocupado(False)
                self._estado(*antes)
            except tk.TclError:         # cerraron Chispita: git termina lo suyo y recién ahí se va
                hilo.join()
                raise SystemExit
        if 'falla' in res:
            raise res['falla']
        return res['valor']

    @staticmethod
    def _de_a_uno(tarea):
        """(si le tocó el turno, resultado). Cambiar de versión mientras otra Chispita escribe mezclaría las dos cosas."""
        with de_a_uno() as me_toca:
            return me_toca, tarea() if me_toca else None

    def execute_commands_direct(self):
        if self.is_running: return
        self.start_execution_thread()

    def start_execution_thread(self):
        project = self.project_path.get()
        if not project: 
            return self._avisar('alert_no_project', 'problema', 'alert_error_title')
        if not os.path.isdir(project):
            return self._avisar('alert_path_empty', 'problema', 'alert_error_title')
        
        commands = self.commands_text.get("1.0", tk.END).strip()
        if not commands: 
            return self._avisar('alert_no_commands', 'problema', 'alert_error_title')
        
        pedidos = [comando for _, comando in ordenes(commands)]
        if not pedidos:
            self._proyecto_del_resultado = os.path.normpath(project)
            self._sin_comandos()
            return
        # Copiar la guía y tocar "Pegar y ejecutar" es fácil, y los ejemplos que trae son comandos de verdad
        if re.match(r'CHISPITA - |GUÍA TÉCNICA PARA IA|CHISPITA v2', commands):
            self._olvidar_resultado()
            self.log_output(self.t('log_es_la_guia'))
            self._estado('status_problem_solo', 'alerta', ident.PROBLEMA)
            return

        clean_commands = commands.strip()
        cmd_hash = self.get_hash(clean_commands)
        proj_key = os.path.normpath(project)
        
        # Mirar dos veces lo mismo es normal: solo se pregunta por lo que cambia algo
        cambia = any(not p.startswith('EXPORT_') for p in pedidos)
        self.load_history()
        self._para_recordar = (proj_key, cmd_hash) if cambia else None
        if cambia and cmd_hash in self.history_data.get(proj_key, ()) and not self._se_deshizo(project, cmd_hash):
            respuesta = self.tema.preguntar('repetir', self.t('alert_dejavu_title'), self.t('alert_dejavu_msg'),
                                            self.t('btn_yes'), self.t('btn_no'))
            if not respuesta:
                self.log_output(self.translator.get('log_dejavu_cancel'))
                return

        temp_path = self.temp_comandos
        try:
            with open(temp_path, 'w', encoding='utf-8') as f:
                f.write(commands)
        except OSError as e:
            self.log_output(self.t('log_error_ventana', e=e))
            return self._estado('status_problem_solo', 'alerta', ident.PROBLEMA)

        self._ocupado(True)
        self._olvidar_resultado()       # lo de antes ya no es el resultado de esto
        self._proyecto_del_resultado = proj_key
        self._hubo_problema = self._hay_resultado = self._cancelado = False
        self._estado('status_running', 'reloj')
        self._respaldo_antes, self._respaldo = self._ultimo_respaldo(project) if cambia else None, None

        chispita_path = os.path.join(BASE, "chispita.py")
        self._vuelta += 1
        self._lectura = 0 if cambia or re.search(r'output[\W_]*to', commands, re.I) else self._vuelta
        if self._lectura:
            self.root.after(700, self._ofrecer_cancelar, self._lectura)

        thread = threading.Thread(target=self._run_process, args=(chispita_path, temp_path, project))
        thread.daemon = True
        thread.start()

    @staticmethod
    def _ultimo_respaldo(project):
        datos = deshacer.ultimo(project)
        return datos and datos['dir']

    def _ofrecer_cancelar(self, cual):
        if self.is_running and self._lectura == cual:     # si no, esa ya terminó y ahora corre otra cosa
            self.btn_cancelar.state(["!disabled"])
            self.btn_cancelar.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, self.tema.px(10)))

    def cancelar(self):
        """Corta una lectura larga. Solo lecturas: algo que cambia archivos no se corta a la mitad."""
        if not self._lectura:
            return
        self._cancelado = True
        self.btn_cancelar.state(["disabled"])
        proceso = self._proceso         # el otro hilo lo suelta cuando termina
        if proceso:
            proceso.kill()

    def _ocupado(self, si):
        self.is_running = si
        for boton in (self.btn_run, self.btn_menu, self.btn_lang, self.btn_repo):
            boton.state(["disabled" if si else "!disabled"])

    def _run_process(self, script_path, temp_path, cwd):
        codigo = None
        try:
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            env["CHISPITA_LANG"] = self.translator.language
            env["CHISPITA_EXPORTS"] = self.temp_exports
            if os.path.exists(self.temp_exports):       # el de una vez que se cortó no es el resultado de esta
                os.remove(self.temp_exports)

            self._proceso = abrir([sys.executable, script_path, temp_path], cwd=cwd, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=env)
            if self._cancelado:         # lo cancelaron antes de que llegara a arrancar
                self._proceso.kill()
            out, err = self._proceso.communicate()
            codigo = self._proceso.returncode
            if not (self._cancelado and codigo not in TERMINO):
                self.msg_queue.put(("LOG", (out + err).decode('utf-8', errors='replace')))
        except Exception as e:
            self.msg_queue.put(("LOG", self.t('log_error_ventana', e=e)))
        finally:
            self._proceso = None
            self.msg_queue.put(("FINISH", (temp_path, cwd, codigo)))

    def check_queue(self):
        try:
            while True:
                msg_type, data = self.msg_queue.get_nowait()
                
                if msg_type == "LOG":
                    if re.search(r'^\s*\[(ERROR|WARN|SKIP|BLO|CRITICAL)', data, re.MULTILINE):
                        self._hubo_problema = True
                    self.log_output(data)
                elif msg_type == "FINISH":
                    self._termino(*data)
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self.check_queue)

    def _termino(self, temp_path, project, codigo):
        """Solo es un éxito si el motor llegó al final y lo dijo: que no haya mostrado errores no alcanza."""
        self._ocupado(False)
        self._lectura = 0
        self.btn_cancelar.pack_forget()
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass
        if codigo not in TERMINO:
            if self._cancelado:
                self.log_output(self.t('log_cancelada'))
                return self._estado('status_ready')
            self._hubo_problema = True
            self.log_output(self.t('log_se_corto'))
            self._estado('status_problem_solo', 'alerta', ident.PROBLEMA)
            if self._ultimo_respaldo(project) != self._respaldo_antes:
                self.log_output(self.t('log_se_corto_deshacer'))
                self.root.after_idle(self.undo_ui)
            return
        self.check_and_copy_export()
        if codigo:
            self._hubo_problema = True
        if self._hubo_problema:
            self._estado('status_problem' if self._es_problema() else 'status_problem_solo', 'alerta', ident.PROBLEMA)
            return
        if not any(e['tipo'] == 'EXPORT_ENSAYO' for e in self.current_exports):     # lo que se ensayó no se hizo
            self._recordar()
        self._estado('status_export' if self._hay_resultado else 'status_done', 'tilde', ident.BIEN)

    def check_and_copy_export(self):
        temp_path = self.temp_exports
        if os.path.exists(temp_path):
            try:
                with open(temp_path, 'r', encoding='utf-8') as f:
                    self.current_exports = json.load(f)
                os.remove(temp_path)
                self._respaldo = next((e['contenido'] for e in self.current_exports if e['tipo'] == 'RESPALDO'), None)
                self.current_exports = [e for e in self.current_exports if e['tipo'] != 'RESPALDO']

                if self.current_exports:
                    self._hay_resultado = True
                    self.log_output(self.t('log_problema_listo' if self._es_problema() else 'log_export_ready'))
                    self._ofrecer_resultado()
            except Exception as e:
                self._hubo_problema = True
                self.log_output(f"{self.translator.get('log_export_read_temp_error')} {e}")

    def _ofrecer_resultado(self):
        self.btn_save_export.state(["!disabled"])
        # Contorno de acento, quieto: marca dónde está lo que se esperaba. No cambia de texto ni de tamaño.
        self.btn_copy.state(["!disabled"])
        self.btn_copy.config(style="Destacado.TButton")

    def _es_problema(self):
        """Si lo que hay para copiar es lo que salió mal, contado para la IA."""
        return any(e['tipo'] == 'EXPORT_PROBLEMAS' for e in self.current_exports)

    def _olvidar_resultado(self):
        """Lo de la vez pasada no se copia después de otra cosa: la IA contestaría sobre algo que ya cambió."""
        self.current_exports = []
        self.btn_copy.state(["disabled"])
        self.btn_copy.config(style="TButton")
        self.btn_save_export.state(["disabled"])

    def _sin_comandos(self):
        """Lo pegado no es para Chispita. Casi siempre es que al chat no se le dio la guía: queda lista para copiar."""
        with open(self._guia('guia_corta'), encoding='utf-8') as f:
            guia = f.read()
        # La guía termina pidiendo que conteste "Listo": acá se espera la respuesta de verdad
        guia = guia.rstrip().rsplit("\n", 1)[0]
        self.current_exports = [{'tipo': 'EXPORT_PROBLEMAS', 'contenido': self.t('inf_sin_comandos') + "\n\n" + guia}]
        self.log_output(self.t('log_sin_comandos'))
        self._ofrecer_resultado()
        self._estado('status_problem', 'alerta', ident.PROBLEMA)

    def _recordar(self):
        """Anota lo que se ejecutó bien, para avisar si se pega dos veces. Lo que falló se puede reintentar sin preguntas."""
        if self._para_recordar:
            self.load_history()
            proyecto, huella = self._para_recordar
            hechos = self.history_data.setdefault(proyecto, [])
            if huella not in hechos:
                hechos.append(huella)
            if self._respaldo:                  # para saber si después se deshizo
                de_que = self.history_data.setdefault('_respaldos', {})
                de_que[self._respaldo] = huella
                for viejo in list(de_que)[:-200]:
                    del de_que[viejo]
            self.save_history()
            self._para_recordar = None

    def _se_deshizo(self, project, huella):
        """Lo que se deshizo, acá o por consola, se puede volver a pegar sin que pregunte si repetirlo."""
        suyos = [r for r, h in self.history_data.get('_respaldos', {}).items() if h == huella]
        return bool(suyos) and deshacer.se_deshizo(project, max(suyos))

    def undo_ui(self):
        """Muestra qué va a pasar y, si la persona quiere, deja los archivos como antes de la última ejecución."""
        project = self.project_path.get().strip()
        if self.is_running:
            return
        if not project or not os.path.isdir(project):
            return self._avisar('alert_path_empty')

        def mirar():
            """(datos, resumen, si queda algo anterior, en qué otra versión está)"""
            datos = deshacer.ultimo(project)
            if datos is None:
                return None, None, False, deshacer.en_otra_version(project)
            que = deshacer.resumen(datos)
            if deshacer.es_solo_ajeno(datos):
                deshacer.ya_avisado(datos)
            return datos, que, deshacer.ultimo(project) is not None, None
        # Con otra Chispita a mitad de camino, lo que se mostraría todavía no es todo lo que hizo
        me_toca, visto = self._sin_trabar(lambda: self._de_a_uno(mirar))
        if not me_toca:
            self.log_output(self.t('undo_ocupado'))
            return self._estado('status_problem_solo', 'alerta', ident.PROBLEMA)
        datos, que, queda, otra = visto
        if otra:
            return self.tema.avisar('aviso', self.t('undo_title'), self.t('undo_otra_version', r=otra), self.t('btn_accept'))
        if datos is None:
            return self._avisar('undo_nada', titulo='undo_title')

        def lista(rutas):
            texto = ', '.join(rutas[:6])
            return self.t('undo_y_mas', l=texto, n=len(rutas) - 6) if len(rutas) > 6 else texto
        if deshacer.es_solo_ajeno(datos):
            partes = [self.t('undo_solo_ajeno')]
            partes += [self.t(f'undo_{cual}', l=lista(que[cual])) for cual in deshacer.AJENOS if que[cual]]
            if queda:
                partes.append(self.t('undo_sigue_lo_anterior'))
            return self.tema.avisar('aviso', self.t('undo_title'), '\n\n'.join(partes), self.t('btn_accept'))
        partes = [self.t('undo_pregunta', fecha=datos.get('fecha', ''))]
        if que['despues']:
            partes.append(self.t('undo_no_es_lo_ultimo', l=lista(que['despues'])))
        partes += [self.t(clave, l=lista(que[cual])) for clave, cual in (
            ('undo_vuelven', 'vuelven'), ('undo_se_van', 'se_van'), ('undo_cambiados', 'cambiados'),
            ('undo_papelera', 'papelera'), ('undo_bajado', 'bajado')) if que[cual]]
        if not self.tema.preguntar('deshacer', self.t('undo_title'), '\n\n'.join(partes), self.t('undo_boton'), self.t('btn_cancel')):
            return
        from chispita_core.io import run_git_commit

        def hacer():
            res = deshacer.deshacer(project, datos['dir'])
            if res and not res.get('cambio') and res['commit'] and not res['fallas']:
                return res, run_git_commit(self.t('undo_commit'), silencioso=True, cwd=project)['dicho']
            return res, []
        me_toca, hecho = self._sin_trabar(lambda: self._de_a_uno(hacer))
        if not me_toca:
            self.log_output(self.t('undo_ocupado'))
            return self._estado('status_problem_solo', 'alerta', ident.PROBLEMA)
        res, git = hecho
        if res is None:
            return self._avisar('undo_nada', titulo='undo_title')
        if res.get('cambio'):       # mientras miraba la pregunta se aplicó otra cosa: se pregunta por eso
            return self.undo_ui()
        self._olvidar_resultado()
        bien, texto = acciones.contar_deshacer(res)
        self.log_output('\n'.join([texto, *git]))
        self._estado(*(('status_done', 'tilde', ident.BIEN) if bien else ('status_problem_solo', 'alerta', ident.PROBLEMA)))

    def copy_result(self):
        self.btn_copy.config(style="TButton")
        if self.current_exports:
            combined_text = "\n\n".join([item['contenido'] for item in self.current_exports])
            self.root.clipboard_clear()
            self.root.clipboard_append(combined_text)
            self.log_output(self.translator.get('log_mass_copy'))
            if not self.is_running:
                self._estado('status_copied', 'tilde', ident.BIEN)

    def save_exports(self):
        if not self.current_exports:
            return
            
        now = datetime.now()
        fecha_base = now.strftime("%m-%d")
        nombre_proyecto = os.path.basename(self.project_path.get())
        nombre_proyecto_sano = "".join(c for c in nombre_proyecto if c.isalnum() or c in (' ', '_')).rstrip()
        prefijo = f"{nombre_proyecto_sano}_" if nombre_proyecto_sano else ""

        for exports_dir in _lugares("exports"):
            try:
                os.makedirs(exports_dir, exist_ok=True)
                guardados = [self._guardar_uno(exports_dir, prefijo, fecha_base, item) for item in self.current_exports]
                break
            except OSError as e:
                falla = e
        else:
            self.log_output(self.t('log_export_save_error', f=exports_dir, e=falla))
            return self._estado('status_problem_solo', 'alerta', ident.PROBLEMA)
        for nombre in guardados:
            self.log_output(self.t('log_export_saved', f=nombre))
        self.log_output(self.t('log_guardados_en', ruta=os.path.normpath(exports_dir)))
        self.btn_save_export.state(["disabled"])

    @staticmethod
    def _guardar_uno(carpeta, prefijo, fecha, item):
        tipo, contador = item['tipo'].replace('EXPORT_', '').lower(), 1
        while True:
            nombre = f"{prefijo}{tipo}_{fecha}_{contador:02d}.txt"
            try:
                with open(os.path.join(carpeta, nombre), 'x', encoding='utf-8', errors='replace') as f:
                    f.write(item['contenido'])
                return nombre
            except FileExistsError:
                contador += 1

    def show_menu(self):
        op = lambda clave, icono, accion: ident.Opcion(self.t(clave), accion, icono)
        # Pegado al botón y hacia arriba, para que no se salga de la ventana.
        self.menu_abierto = self.tema.menu(self.btn_menu, [
            [op('menu_copy_guide_short', 'guia_corta', lambda: self.copy_guide(self._guia('guia_corta'))),
             op('menu_copy_guide', 'guia', lambda: self.copy_guide(self._guia('guia'))),
             op('menu_connect_claude', 'conectar', self.copy_claude_command)],
            [op('menu_overview', 'vistazo', lambda: self._mandar("EXPORT_OVERVIEW")),
             op('menu_map', 'mapa', lambda: self._mandar("EXPORT_MAP")),
             op('menu_search', 'buscar', self.search_ui),
             op('menu_tree_full', 'lista', self.export_tree),
             op('menu_tree_folders', 'carpeta', lambda: self._mandar("EXPORT_TREE_FOLDERS")),
             op('menu_export_folder', 'contenido_carpeta', self.export_folder_ui),
             op('menu_export_all', 'contenido_todo', self.export_all)],
            [ident.Opcion(self.t('menu_ordenar_titulo')),
             op('menu_sizes', 'peso', self.export_sizes_ui),
             op('menu_inventory', 'mas_pesados', self.export_inventory_ui),
             op('menu_duplicates', 'repetidos', self.export_duplicates_ui)],
            [op('menu_undo', 'deshacer', self.undo_ui),
             op('menu_git_commit', 'commit', self.git_commit_ui),
             op('menu_git_history', 'historial', self.git_history_ui),
             op('menu_git_main', 'rama_principal', self.return_to_main_branch_ui)],
        ])

    def _mandar(self, comando, ruta=".", *modificadores):
        """Escribe un comando en el cuadro y lo ejecuta."""
        cuerpo = "".join(m + "\n" for m in modificadores)
        self._poner_comandos(f"---{comando}:{ruta}---\n{cuerpo}{FIN}")
        self.execute_commands_direct()

    def search_ui(self):
        patron = self._pedir_texto(self.t('dialog_search_title'), self.t('dialog_search_msg'))
        if patron:
            # Lo que escribe una persona es texto común, no una expresión regular.
            self._mandar("EXPORT_SEARCH", ".", f"pattern: {re.escape(patron)}", "ignore_case: true")

    def copy_claude_command(self):
        """Deja en el portapapeles el comando que conecta Chispita con Claude Code."""
        python = sys.executable
        if os.path.basename(python).lower() == 'pythonw.exe':
            python = os.path.join(os.path.dirname(python), 'python.exe')
        servidor = os.path.join(BASE, "chispita_mcp.py")
        comando = 'claude mcp add chispita --scope user -- "{}" "{}"'.format(
            python.replace('\\', '/'), servidor.replace('\\', '/'))
        self.root.clipboard_clear()
        self.root.clipboard_append(comando)
        self.log_output(self.t('log_claude_command') + "\n" + comando)

    # ----------------------------------------------------------------
    #  Bajar un repositorio
    # ----------------------------------------------------------------
    def _carpeta_repos_inicial(self):
        """La última usada; si no, donde está el proyecto actual; si no, la personal."""
        actual = self.project_path.get().strip()
        for c in (self.carpeta_repos, os.path.dirname(actual) if actual else '', os.path.expanduser('~')):
            if c and os.path.isdir(c):
                return c.replace('\\', '/')
        return ''

    def _url_del_portapapeles(self):
        try:
            texto = self.root.clipboard_get().strip()
        except tk.TclError:
            return ''
        return texto if re.match(r'^(https?://|git@)[^\s]+/[^\s]+$', texto) and len(texto) < 300 else ''

    def download_repo_ui(self):
        tema, px = self.tema, self.tema.px
        d = tema.dialogo(self.t('repo_dialog_title'), 780)
        url, carpeta = tk.StringVar(value=self._url_del_portapapeles()), tk.StringVar(value=self._carpeta_repos_inicial())
        historial = tk.BooleanVar(value=False)
        trabajo = {'hecho': False, 'res': None, 'bytes': 0}

        paso = tema.traslado(d.cuerpo, (self.t('from_word'), self.t('repo_from')), (self.t('to_word'), self.t('repo_to')), suelto=True)
        paso.marco.pack(fill=tk.X)
        campo_url, _ = tema.campo(paso.de, self.t('repo_dialog_url'), url)
        ttk.Label(paso.de, text=self.t('repo_dialog_url_hint'), style="Campo.EnTarjeta.TLabel", wraplength=px(310),
                  justify=tk.LEFT).pack(anchor=tk.W, pady=(px(8), 0))

        def examinar():
            elegida = filedialog.askdirectory(parent=d.ventana, initialdir=carpeta.get() or None)
            if elegida:
                carpeta.set(elegida)

        campo_carpeta, fila = tema.campo(paso.para, self.t('repo_dialog_folder'), carpeta)
        btn_carpeta = tema.boton(fila, "", 'carpeta', examinar, "Icono.EnTarjeta.TButton")
        tema.pista(btn_carpeta, self.t('browse_button'))
        btn_carpeta.bind("<Return>", _apretar)
        btn_carpeta.pack(side=tk.LEFT, fill=tk.Y, padx=(px(8), 0))

        caja_historial = tema.interruptor(d.cuerpo, self.t('repo_dialog_history'), historial)
        caja_historial.pack(anchor=tk.W, pady=(px(14), 0))
        chk = caja_historial.winfo_children()[0]
        estado = ttk.Label(d.cuerpo, text=" ", style="EnTarjeta.TLabel", wraplength=px(720), justify=tk.LEFT)
        estado.pack(anchor=tk.W, pady=(px(10), 0))

        def worker(u, destino, completo):
            try:
                trabajo['res'] = repos.bajar(u, destino, historial=completo,
                                             avance=lambda n: trabajo.update(bytes=n))
            except Exception as e:
                trabajo['res'] = {'ok': False, 'contenido': f"[ERROR] {e}", 'ruta': None}
            trabajo['hecho'] = True

        def esperar():
            if not d.ventana.winfo_exists():
                return
            if not trabajo['hecho']:
                mb = trabajo['bytes'] / 1048576
                estado.config(text=self.t('repo_downloading') + (f" {mb:.1f} MB" if mb else ""))
                d.ventana.after(250, esperar)
                return
            res = trabajo['res']
            self._ocupado(False)
            self.log_output(res['contenido'])
            if res['ok']:
                self.project_path.set(res['ruta'].replace('\\', '/'))
                self.save_config()
                self.log_output(f"{self.t('log_project_set')} {self.project_path.get()}")
                self._estado('repo_status_ok', 'tilde', ident.BIEN)
                d.cerrar()
            else:
                trabajo.update(hecho=False, res=None, bytes=0)
                paso.mostrar('problema')
                estado.config(text=re.sub(r'^\[\w+\]\s*', '', res['contenido']), foreground=ident.PROBLEMA)
                self._estado('status_problem_solo', 'alerta', ident.PROBLEMA)
                for w in controles:
                    w.state(["!disabled"])

        def bajar():
            if self.is_running:
                return
            u, c = url.get().strip(), carpeta.get().strip()
            if not u or not c:
                paso.mostrar('problema')
                estado.config(text=self.t('repo_need_both'), foreground=ident.PROBLEMA)
                (campo_carpeta if u else campo_url).focus_set()
                return
            self.carpeta_repos = c
            self.save_config()
            self._ocupado(True)
            for w in controles:
                w.state(["disabled"])
            paso.mostrar('marcha')
            estado.config(foreground=ident.TEXTO_2)
            self._estado('repo_downloading', 'reloj')
            threading.Thread(target=worker, args=(u, c.rstrip('/\\') + '/', historial.get()), daemon=True).start()
            esperar()

        ok = d.boton(self.t('repo_dialog_go'), bajar, principal=True)
        no = d.boton(self.t('btn_cancel'), d.cerrar)
        controles = [ok, no, campo_url, campo_carpeta, btn_carpeta, chk]
        # A mitad de una descarga no se cierra: quedaría una carpeta a medias.
        d.puede_cerrar = lambda: not self.is_running
        campo_url.icursor(tk.END)
        d.abrir(campo_url)

    def return_to_main_branch_ui(self):
        project = self.project_path.get().strip()
        if self.is_running or not project or not os.path.isdir(project): return
        
        from chispita_core.io import volver_a_la_principal

        me_toca, res = self._sin_trabar(lambda: self._de_a_uno(lambda: volver_a_la_principal(project)))
        if not me_toca:
            self.log_output(self.t('undo_ocupado'))
            return self._estado('status_problem_solo', 'alerta', ident.PROBLEMA)
        if res['estado'] == 'ya':
            return self.log_output(self.t('git_msg_main_already'))
        if res['guardado']:
            self.log_output(self.t('git_guarde_antes'))
        if res['estado'] == 'error':
            self.log_output(f"[ERROR] {res['detalle']}")
            return self._estado('status_problem_solo', 'alerta', ident.PROBLEMA)
        self._olvidar_resultado()
        self.log_output(self.t('git_msg_main_success'))
        self.log_output(self.t('git_lo_de_antes_quedo', r=res['rama']))

    def git_history_ui(self):
        if self.is_running:
            return
        project = self.project_path.get().strip()
        if not project or not os.path.isdir(project):
            self._avisar('alert_path_empty')
            return

        self._dialogo_historial(project)

    def _dialogo_historial(self, project_path):
        from chispita_core.io import checkout_commit_as_branch, existe_rama, get_git_history, is_git_clean, run_git_commit

        versiones = self._sin_trabar(lambda: get_git_history(project_path))
        d = self.tema.dialogo(self.t('dialog_git_history_title'), 800, alto=560, margen=20)
        d.puede_cerrar = lambda: not self.is_running        # a mitad de un viaje, no
        lista = self.tema.planilla(d.cuerpo, alto=8, quiebre="none")
        lista.marco.pack(fill=tk.BOTH, expand=True)

        def viajar():
            if lista.elegida is None or self.is_running:
                return
            version = versiones[lista.elegida]["hash"]

            def problema(texto):
                self.log_output(f"[ERROR] {texto}")
                self.tema.avisar('problema', self.t('alert_error_title'), texto, self.t('btn_accept'), d.ventana)

            # Primero el nombre: si se arrepiente, no se tocó nada
            escrito = self._pedir_texto(self.t('git_prompt_branch_title'), self.t('git_prompt_branch_msg'), d.ventana)
            if not escrito:
                return
            rama = nombre_de_rama(escrito)
            if not rama:
                self._avisar('git_err_branch_name', 'problema', 'alert_error_title', d.ventana)
                return

            def viaje():
                """(si guardó lo que había, qué salió mal o None)"""
                if existe_rama(project_path, rama):
                    return False, self.t('git_rama_ya_esta', r=rama)
                sucio = not is_git_clean(project_path)
                if sucio:
                    res = run_git_commit(self.t('git_antes_de_viajar'), silencioso=True, cwd=project_path)
                    if res['estado'] == 'error':
                        return False, f"{self.t('git_no_guarde')}\n{res['detalle']}"
                bien, detalle = checkout_commit_as_branch(project_path, version, rama)
                return sucio, None if bien else detalle or 'git checkout'
            me_toca, hecho = self._sin_trabar(lambda: self._de_a_uno(viaje))
            if not me_toca:
                return problema(re.sub(r'^\[\w+\] ', '', self.t('undo_ocupado')))
            guardo, falla = hecho
            if guardo:
                self.log_output(self.t('git_guarde_antes'))
            if falla:
                return problema(falla)
            self._olvidar_resultado()
            self.log_output(f"{self.t('git_msg_travel_success')} {rama}")
            d.cerrar()

        btn_viajar = d.boton(self.t('git_btn_travel'), viajar, principal=True)
        btn_viajar.state(["disabled"])      # hasta elegir a cuál
        d.boton(self.t('btn_close'), d.cerrar)
        lista.elegible(lambda i: btn_viajar.state(["!disabled"]))
        # Sin nada elegido, Fin marcaba la primera
        lista.texto.bind("<End>", lambda e: lista.elegir(len(versiones) - 1))
        lista.filas([(v["msg"], "   ".join(filter(None, (v["refs"], v["date"], v["hash"])))) for v in versiones])
        if not versiones:
            ttk.Label(d.cuerpo, text=self.t('git_history_empty'), style="Campo.EnTarjeta.TLabel").place(
                relx=0.5, rely=0.5, anchor=tk.CENTER)
        d.abrir(lista.texto)

    def export_folder_ui(self):
        project = self.project_path.get().strip()
        if not project or not os.path.isdir(project):
            self._avisar('alert_path_empty')
            return

        folder = self._dialogo_carpeta(project)
        if folder:
            self._mandar("EXPORT_FOLDER", folder)

    def _puntas_del_arbol(self):
        """En Windows (Tk 8.6.15) el estado "user1", carpeta abierta, nunca se cumple y todas se dibujaban cerradas.
        Preguntado al revés anda en todos. Va acá porque identidad.py es el mismo archivo en las dos herramientas."""
        px, tema, estilo = self.tema.px, self.tema, ttk.Style(self.root)
        if "Chispita.punta" in estilo.element_names():
            return
        self._sin_punta = tk.PhotoImage(master=self.root, width=px(16), height=px(16))
        estilo.element_create("Chispita.punta", "image", tema.icono("desplegar", ident.TEXTO_2, 16),
                              ("user2", self._sin_punta), ("!user1", tema.icono("rama_cerrada", ident.TEXTO_2, 16)),
                              sticky="w", width=px(22))
        estilo.layout("Carpetas.Treeview.Item", [("Treeitem.padding", {"sticky": "nsew", "children": [
            ("Chispita.punta", {"side": "left", "sticky": ""}), ("Treeitem.image", {"side": "left", "sticky": ""}),
            ("Treeitem.text", {"side": "left", "sticky": ""})]})])

    def _dialogo_carpeta(self, project_path):
        """El árbol de carpetas del proyecto. Devuelve la elegida como "res://…", o None."""
        px = self.tema.px
        d = self.tema.dialogo(self.t('dialog_export_folder_title'), 460, alto=560, margen=16)
        self._puntas_del_arbol()
        arbol = ttk.Treeview(d.cuerpo, selectmode="browse", show="tree", style="Carpetas.Treeview")
        barra = ttk.Scrollbar(d.cuerpo, orient="vertical", command=arbol.yview)
        barra.pack(side=tk.RIGHT, fill=tk.Y, padx=(px(8), 0))
        arbol.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        arbol.configure(yscrollcommand=barra.set)
        dibujo, resultado = self.tema.icono('carpeta'), {'v': None}

        raiz = arbol.insert("", tk.END, text="  " + (os.path.basename(project_path) or project_path), image=dibujo, open=True)
        rutas, sin_abrir = {raiz: project_path}, {}

        def carpetas_de(ruta):
            return sorted(next(os.walk(ruta), (ruta, [], []))[1])

        def completar(nodo):
            for nombre in carpetas_de(rutas[nodo]):
                completa = os.path.join(rutas[nodo], nombre)
                nuevo = arbol.insert(nodo, tk.END, text="  " + nombre, image=dibujo)
                rutas[nuevo] = completa
                # Se lee recién al abrirla: un proyecto con node_modules tiene decenas de miles. El renglón de relleno
                # es para que se vea la punta que dice que adentro hay más.
                if not os.path.islink(completa) and carpetas_de(completa):
                    sin_abrir[nuevo] = arbol.insert(nuevo, tk.END)

        def abrir_rama(_):
            relleno = sin_abrir.pop(arbol.focus(), None)
            if relleno:
                arbol.delete(relleno)
                completar(arbol.focus())
        completar(raiz)
        arbol.bind("<<TreeviewOpen>>", abrir_rama)

        def aceptar(_=None):
            elegida = arbol.focus()
            if elegida:
                relativa = os.path.relpath(rutas[elegida], project_path)
                resultado['v'] = "res://" if relativa == "." else "res://" + relativa.replace("\\", "/")
            d.cerrar()

        arbol.bind("<Double-1>", aceptar)
        d.boton(self.t('btn_accept'), aceptar, principal=True)
        d.boton(self.t('btn_cancel'), d.cerrar)
        d.abrir(arbol)
        return resultado['v']

    def show_help(self):
        self._avisar('help_dialog_msg', 'chispita', 'help_dialog_title')

    def _guia(self, cual):
        return os.path.join(BASE, cual + ('_en.txt' if self.translator.language == 'en' else '.txt'))

    def copy_guide(self, archivo):
        guide_path = os.path.join(BASE, archivo)
        if os.path.exists(guide_path):
            try:
                with open(guide_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                self.root.clipboard_clear()
                self.root.clipboard_append(content)
                self.log_output(self.translator.get('log_guide_copied'))
            except Exception as e:
                self.log_output(f"[ERROR] {e}")
        else:
            self._avisar('alert_guide_not_found')

    def export_all(self):
        self._mandar("EXPORT_ALL")

    def export_tree(self):
        self._mandar("EXPORT_TREE")

    def _elegir_carpeta_pc(self, titulo):
        """Carpeta para 'ordenar PC': se elige, no se escribe."""
        return filedialog.askdirectory(title=titulo, initialdir=os.path.expanduser('~'), mustexist=True)

    def export_inventory_ui(self):
        ruta = self._elegir_carpeta_pc(self.t('dialog_inventory_title'))
        if ruta:
            self._mandar("EXPORT_INVENTORY", ruta, "sort: size desc", "top: 200", "format: compact")

    def export_sizes_ui(self):
        ruta = self._elegir_carpeta_pc(self.t('dialog_sizes_title'))
        if ruta:
            self._mandar("EXPORT_SIZES", ruta, "depth: 2", "sort: size desc", "format: compact")

    def export_duplicates_ui(self):
        ruta = self._elegir_carpeta_pc(self.t('dialog_duplicates_title'))
        if ruta:
            self._mandar("EXPORT_DUPLICATES", ruta, "by: hash", "min_size: 1MB", "format: compact")

    def git_commit_ui(self):
        msg = self._pedir_texto(self.t('dialog_git_commit_title'), self.t('dialog_git_commit_msg'))
        if msg:
            self._mandar("GIT_COMMIT", msg)

    def log_output(self, text):
        text = text.strip()
        if not text:
            return
        self.output_text.config(state=tk.NORMAL)
        for i, linea in enumerate(text.split("\n")):
            # El nodo dice cómo salió; el color queda para lo que hay que mirar
            nodo = tono = ''
            if linea.startswith(("[OK]", "[AUTO]")):
                # El cierre dice "[OK] Proceso completado." aunque algo haya fallado: ahí el tilde mentiría
                if not (self._hubo_problema and linea.strip() == self.t('cli_done').strip()):
                    nodo = 'bien'
            elif re.match(r'\s*\[(WARN|SKIP)', linea):
                nodo = tono = 'aviso'
            elif re.match(r'\s*\[(ERROR|BLO|CRITICAL)', linea):
                nodo = tono = 'problema'
            marca = (f'nodo:{nodo}',) if nodo else ()
            if i == 0:
                self.output_text.insert(tk.END, datetime.now().strftime("%H:%M:%S  "), ('nota', *marca))
            self.output_text.insert(tk.END, linea + "\n", (*((tono,) if tono else ()), *marca))
        self.output_text.see(tk.END)
        self.output_text.config(state=tk.DISABLED)


if __name__ == "__main__":
    ident.preparar_windows("Chispita.Ventana")
    root = tk.Tk()
    app = ChispitaGUI(root)
    root.mainloop()
