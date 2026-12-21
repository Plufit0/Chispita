import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import queue
import importlib.util
from datetime import datetime
import hashlib

import identidad as ident
from chispita_core import repos
from chispita_core.i18n import translator
from chispita_core.utils import correr

BASE = os.path.dirname(os.path.abspath(__file__))
FIN = "<<<" + "END>>>"      # partida para que el parser no se confunda al leer este archivo

# ==========================================
#   CHEQUEO DE REQUERIMIENTOS
# ==========================================
# Si el nombre del paquete de pip difiere del nombre de importación, mapearlo acá.
IMPORT_OVERRIDES = {}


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
                nombre = re.split(r"[<>=!~; ]", linea, 1)[0].strip()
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
    combinada = salida + "\n--- Plan B (--user) ---\n" + salida2
    return code2 == 0, combinada

class ChispitaGUI:
    def __init__(self, root):
        self.root = root
        self.tema = ident.Tema(root, ident.ACENTOS["chispita"])
        self.translator = translator
        self.language = 'es' # Idioma por defecto

        self.config_file = "gui_config.json"
        self.history_file = "chispita_history.json"
        self.project_path = tk.StringVar()
        self.carpeta_repos = ""
        self.last_export = ""
        self.current_exports = []
        self.is_running = False
        self.history_data = {}
        self.recent_projects = []
        self.language_configured = False
        # Temporales propios de esta ventana: con dos abiertas a la vez, no se pisan.
        base_temp = os.path.join(tempfile.gettempdir(), f"chispita_{os.getpid()}_{id(self):x}")
        self.temp_comandos, self.temp_exports = base_temp + ".txt", base_temp + ".json"
        self.textos = []        # (control, clave): lo que cambia al cambiar de idioma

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
    #  Diálogos con el mismo aspecto que la ventana
    # ----------------------------------------------------------------
    def _nuevo_dialogo(self, titulo, ancho, alto=None):
        """Ventana hija oscura. Devuelve (ventana, marco con margen)."""
        px = self.tema.px
        dlg = tk.Toplevel(self.root, background=ident.FONDO)
        dlg.withdraw()
        dlg.title(titulo)
        dlg.minsize(px(ancho), px(alto or 1))
        if self.root.winfo_viewable():
            dlg.transient(self.root)
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        marco = ttk.Frame(dlg, padding=px(16))
        marco.pack(fill=tk.BOTH, expand=True)
        return dlg, marco

    def _abrir_dialogo(self, dlg, foco=None):
        """Lo centra sobre la ventana (o la pantalla), lo muestra y espera a que cierre."""
        dlg.update_idletasks()
        w, h = max(dlg.winfo_reqwidth(), dlg.minsize()[0]), max(dlg.winfo_reqheight(), dlg.minsize()[1])
        if self.root.winfo_viewable():
            x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
            y = self.root.winfo_rooty() + (self.root.winfo_height() - h) // 3
        else:
            x, y = (dlg.winfo_screenwidth() - w) // 2, (dlg.winfo_screenheight() - h) // 2
        dlg.geometry(f"+{max(0, x)}+{max(0, y)}")   # sin tamaño fijo: crece si aparece un mensaje largo
        dlg.deiconify()
        dlg.wait_visibility()
        dlg.grab_set()
        (foco or dlg).focus_set()
        self.root.wait_window(dlg)

    def _pie(self, marco, texto_ok, accion, cancelar):
        """Botones de abajo: el principal a la derecha y Cancelar al lado."""
        pie = ttk.Frame(marco)
        pie.pack(side=tk.BOTTOM, fill=tk.X, pady=(self.tema.px(16), 0))
        ok = ttk.Button(pie, text=texto_ok, style="Principal.TButton", command=accion)
        ok.pack(side=tk.RIGHT)
        no = ttk.Button(pie, text=self.t('btn_cancel'), command=cancelar)
        no.pack(side=tk.RIGHT, padx=self.tema.px(8))
        return ok, no

    def _pedir_texto(self, titulo, mensaje):
        """Pide una línea de texto. Devuelve None si se cancela o queda vacía."""
        dlg, marco = self._nuevo_dialogo(titulo, 420)
        valor, resultado = tk.StringVar(), {'v': None}

        def aceptar(_=None):
            resultado['v'] = valor.get().strip() or None
            dlg.destroy()

        ttk.Label(marco, text=mensaje, wraplength=self.tema.px(390)).pack(anchor=tk.W)
        campo = ttk.Entry(marco, textvariable=valor)
        campo.pack(fill=tk.X, pady=(self.tema.px(8), 0))
        campo.bind("<Return>", aceptar)
        self._pie(marco, self.t('btn_accept'), aceptar, dlg.destroy)
        self._abrir_dialogo(dlg, campo)
        return resultado['v']

    def _elegir_idioma_inicial(self):
        """Cartel de primer arranque: solo elegir idioma (English / Español)."""
        self.root.withdraw()
        px = self.tema.px
        dlg, marco = self._nuevo_dialogo(self.t('lang_chooser_title'), 380)
        dlg.resizable(False, False)
        resultado = {'lang': 'es'}

        ttk.Label(marco, image=self.tema.marca('consola', 56)).pack(pady=(px(8), px(10)))
        ttk.Label(marco, text="Chispita", font=(self.tema.fuente, 18, "bold")).pack()
        ttk.Label(marco, text=self.t('lang_chooser_title'), foreground=ident.TEXTO_2).pack(pady=(px(4), px(18)))
        fila = ttk.Frame(marco)
        fila.pack(pady=(0, px(8)))

        def elegir(idioma):
            resultado['lang'] = idioma
            dlg.destroy()

        for nombre, idioma in (("English", 'en'), ("Español", 'es')):
            ttk.Button(fila, text=nombre, width=12, command=lambda i=idioma: elegir(i)).pack(side=tk.LEFT, padx=px(6))
        self._abrir_dialogo(dlg)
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
        px = self.tema.px
        dlg, marco = self._nuevo_dialogo(self.t('req_dialog_title'), 440)
        ttk.Label(marco, text=self.t('req_missing_header'), wraplength=px(400),
                  font=(self.tema.fuente, 10, "bold")).pack(anchor=tk.W)
        lista = self.tema.tarjeta(marco)
        lista.pack(fill=tk.X, pady=px(10))
        for r in faltantes:
            ttk.Label(lista, text=r, background=ident.PANEL).pack(anchor=tk.W, pady=1)
        estado = ttk.Label(marco, text="", style="Estado.TLabel", wraplength=px(400), justify=tk.LEFT)
        estado.pack(anchor=tk.W)
        estado_pip = {}

        def worker():
            try:
                estado_pip['ok'], estado_pip['out'] = instalar_paquetes(faltantes)
            except Exception as e:
                estado_pip['out'] = str(e)
            estado_pip['done'] = True

        def poll():
            if not dlg.winfo_exists():
                return
            if not estado_pip.get('done'):
                dlg.after(300, poll)
                return
            importlib.invalidate_caches()
            aun_faltan = detectar_faltantes(BASE)
            if not aun_faltan:
                estado.config(text=self.t('req_install_ok'), foreground=ident.BIEN)
                self.log_output(self.t('req_install_ok'))
                dlg.after(1400, dlg.destroy)
            else:
                texto = f"{self.t('req_install_partial')} {', '.join(aun_faltan)}"
                estado.config(text=texto, foreground=ident.PROBLEMA)
                self.log_output(f"[ERROR] {texto}")
                btn_instalar.state(["!disabled"])
                btn_ignorar.state(["!disabled"])

        def instalar():
            btn_instalar.state(["disabled"])
            btn_ignorar.state(["disabled"])
            estado.config(text=self.t('req_installing'), foreground=ident.TEXTO_2)
            self.log_output(self.t('req_log_installing'))
            threading.Thread(target=worker, daemon=True).start()
            dlg.after(300, poll)

        btn_instalar, btn_ignorar = self._pie(marco, self.t('req_install'), instalar, dlg.destroy)
        btn_ignorar.config(text=self.t('req_ignore'))
        self._abrir_dialogo(dlg)

    def load_history(self):
        if os.path.exists(self.history_file):
            try:
                with open(self.history_file, 'r', encoding='utf-8') as f:
                    self.history_data = json.load(f)
            except Exception as e:
                print(f"[WARN] No se pudo cargar historial: {e}")

    def save_history(self):
        try:
            with open(self.history_file, 'w', encoding='utf-8') as f:
                json.dump(self.history_data, f, indent=4)
        except Exception as e:
            print(f"[WARN] No se pudo guardar historial: {e}")
            
    def get_hash(self, text):
        return hashlib.md5(text.encode('utf-8')).hexdigest()
    
    def setup_window(self):
        px = self.tema.px
        self.root.title(self.t('window_title'))
        ancho = min(px(980), self.root.winfo_screenwidth() - 40)
        alto = min(px(780), self.root.winfo_screenheight() - 90)
        self.root.geometry(f"{ancho}x{alto}")
        self.root.minsize(min(px(820), ancho), min(px(600), alto))
        self.root.iconphoto(True, self.tema.marca('consola', 64), self.tema.marca('consola', 32))
    
    def load_config(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r') as f:
                    config = json.load(f)
                    # Cargar idioma guardado
                    if 'language' in config:
                        self.language = config['language']
                        self.language_configured = True
                        
                    self.carpeta_repos = config.get('repos_folder', '')

                    if 'recent_projects' in config:
                        self.recent_projects = config['recent_projects']
                    elif 'last_project' in config and config['last_project']:
                        self.recent_projects = [config['last_project']]
                        
                    if self.recent_projects:
                        self.project_path.set(self.recent_projects[0])
            except: pass
    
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
        with open(self.config_file, 'w') as f:
            json.dump(config, f)
    
    def _con_texto(self, control, clave):
        """Registra un control cuyo texto cambia con el idioma."""
        control.config(text=self.t(clave))
        self.textos.append((control, clave))
        return control

    def _boton(self, padre, clave, comando, icono=None, estilo="TButton"):
        b = ttk.Button(padre, command=comando, style=estilo)
        if icono:
            color = ident.FONDO if estilo.startswith("Principal") else ident.TEXTO
            b.config(image=self.tema.icono(icono, color), compound=tk.LEFT)
            self._con_texto(b, clave).config(text=" " + self.t(clave))
        else:
            self._con_texto(b, clave)
        return b

    def _boton_icono(self, padre, icono, clave_pista, comando):
        """Botón de un ícono solo: siempre lleva una aclaración al pasar el mouse."""
        b = ttk.Button(padre, image=self.tema.icono(icono), style="Icono.EnTarjeta.TButton", command=comando)
        self.tema.pista(b, lambda: self.t(clave_pista))
        return b

    def _cuadro(self, padre, alto, **kw):
        """Cuadro de texto largo con su barra de desplazamiento."""
        marco = ttk.Frame(padre, style="EnTarjeta.TFrame")
        cuadro = tk.Text(marco, height=alto, wrap=tk.WORD, undo=True, **kw)
        self.tema.vestir_texto(cuadro)
        barra = ttk.Scrollbar(marco, orient=tk.VERTICAL, command=cuadro.yview)
        cuadro.configure(yscrollcommand=barra.set)
        barra.pack(side=tk.RIGHT, fill=tk.Y, padx=(self.tema.px(8), 0))
        cuadro.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        marco.pack(fill=tk.BOTH, expand=True, pady=(self.tema.px(8), 0))
        return cuadro

    def create_widgets(self):
        tema, px = self.tema, self.tema.px

        # Cabecera
        derecha = tema.cabecera('consola', "Chispita", "")
        self.lbl_bajada = [w for w in derecha.master.winfo_children()[1].winfo_children()][1]
        self._con_texto(self.lbl_bajada, 'app_tagline')
        self.btn_help = self._boton_icono(derecha, 'ayuda', 'help_button', self.show_help)
        self.btn_help.pack(side=tk.RIGHT)
        self.btn_lang = ttk.Button(derecha, style="EnTarjeta.TButton", command=self.toggle_language)
        self._con_texto(self.btn_lang, 'lang_switch')
        self.btn_lang.pack(side=tk.RIGHT, padx=px(8))

        # Barra de estado (se empaqueta antes que el cuerpo para que nunca la tape)
        barra = ttk.Frame(self.root, padding=(px(16), 0, px(16), px(10)))
        barra.pack(side=tk.BOTTOM, fill=tk.X)
        self.lbl_status = ttk.Label(barra, style="Estado.TLabel", compound=tk.LEFT)
        self.lbl_status.pack(side=tk.LEFT)
        self._estado('status_ready')

        cuerpo = ttk.Frame(self.root, padding=(px(16), px(16), px(16), px(8)))
        cuerpo.pack(fill=tk.BOTH, expand=True)

        # Proyecto
        tarjeta = tema.tarjeta(cuerpo)
        tarjeta.pack(fill=tk.X)
        self.lbl_project = self._con_texto(ttk.Label(tarjeta, style="Seccion.TLabel"), 'project_label')
        self.lbl_project.pack(side=tk.LEFT, padx=(0, px(12)))
        self.btn_repo = self._boton(tarjeta, 'repo_button', self.download_repo_ui, 'bajar', "EnTarjeta.TButton")
        self.btn_repo.pack(side=tk.RIGHT)
        self.btn_open_folder = self._boton_icono(tarjeta, 'abrir_afuera', 'open_folder_button', self.open_project_folder)
        self.btn_open_folder.pack(side=tk.RIGHT, padx=px(8))
        self.btn_browse = self._boton_icono(tarjeta, 'carpeta', 'browse_button', self.browse_folder)
        self.btn_browse.pack(side=tk.RIGHT)
        self.combo_project = ttk.Combobox(tarjeta, textvariable=self.project_path, values=self.recent_projects)
        self.combo_project.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, px(8)))
        self.combo_project.bind("<Return>", lambda e: self.save_config())
        self.combo_project.bind("<<ComboboxSelected>>", lambda e: self.save_config())

        # Salida y botones van anclados abajo: si la ventana se achica, ceden los cuadros de texto
        salida = tema.tarjeta(cuerpo)
        salida.pack(side=tk.BOTTOM, fill=tk.BOTH, expand=True)
        self.lbl_console = self._con_texto(ttk.Label(salida, style="Seccion.TLabel"), 'console_label')
        self.lbl_console.pack(anchor=tk.W)
        self.output_text = self._cuadro(salida, 8)
        self.output_text.configure(state=tk.DISABLED)
        self.output_text.tag_configure('hora', foreground=ident.TEXTO_2)
        self.output_text.tag_configure('bien', foreground=ident.BIEN)
        self.output_text.tag_configure('problema', foreground=ident.PROBLEMA)

        self.btns_frame = ttk.Frame(cuerpo)
        self.btns_frame.pack(side=tk.BOTTOM, fill=tk.X, pady=px(12))
        self.btn_run = self._boton(self.btns_frame, 'run_button', self.paste_and_execute, 'ejecutar', "Principal.TButton")
        self.btn_run.pack(side=tk.LEFT)
        self.btn_copy = self._boton(self.btns_frame, 'copy_button', self.copy_result, 'copiar')
        self.btn_copy.pack(side=tk.LEFT, padx=px(8))
        self.btn_save_export = self._boton(self.btns_frame, 'save_button', self.save_exports, 'guardar')
        self.btn_save_export.state(["disabled"])
        self.btn_save_export.pack(side=tk.LEFT)
        self.btn_menu = self._boton(self.btns_frame, 'menu_button', self.show_menu, 'menu')
        self.btn_menu.pack(side=tk.RIGHT)

        # Comandos
        comandos = tema.tarjeta(cuerpo)
        comandos.pack(fill=tk.BOTH, expand=True, pady=(px(12), 0))
        self.lbl_commands = self._con_texto(ttk.Label(comandos, style="Seccion.TLabel"), 'commands_label')
        self.lbl_commands.pack(anchor=tk.W)
        self.commands_text = self._cuadro(comandos, 10)

    def _estado(self, clave, icono=None, color=ident.TEXTO_2):
        """Barra de abajo: un ícono de color y una frase."""
        self._estado_actual = (clave, icono, color)
        self.lbl_status.config(text=("  " if icono else "") + self.t(clave),
                               image=self.tema.icono(icono, color, 16) if icono else '')

    def toggle_language(self):
        new_lang = 'en' if self.translator.language == 'es' else 'es'
        self.language = new_lang
        self.translator.set_language(new_lang)
        self.update_ui_text()
        self.save_config()

    def update_ui_text(self):
        self.root.title(self.t('window_title'))
        for control, clave in self.textos:
            con_icono = 'image' in control.keys() and str(control.cget('image'))
            control.config(text=(" " if con_icono else "") + self.t(clave))
        self._estado(*self._estado_actual)

    def browse_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.project_path.set(folder)
            self.save_config()
            self.log_output(f"{self.translator.get('log_project_set')} {folder}")

    def open_project_folder(self):
        folder = self.project_path.get().strip()
        if not folder or not os.path.exists(folder):
            messagebox.showwarning(
                self.translator.get('alert_notice_title'), 
                self.translator.get('alert_path_empty')
            )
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
                
            self.commands_text.delete("1.0", tk.END)
            self.commands_text.insert("1.0", content)
            self.start_execution_thread()
        except tk.TclError:
            self.log_output(self.translator.get('log_clipboard_empty'))
        except Exception as e:
            self.log_output(f"{self.translator.get('log_paste_error')} {e}")

    def execute_commands_direct(self):
        if self.is_running: return
        self.start_execution_thread()

    def start_execution_thread(self):
        project = self.project_path.get()
        if not project: 
            return messagebox.showerror(
                self.translator.get('alert_error_title'), 
                self.translator.get('alert_no_project')
            )
        
        commands = self.commands_text.get("1.0", tk.END).strip()
        if not commands: 
            return messagebox.showerror(
                self.translator.get('alert_error_title'), 
                self.translator.get('alert_no_commands')
            )
        
        if "---" not in commands or "<<<END>>>" not in commands:
            self.log_output(self.translator.get('log_invalid_supertext'))
            return
            
        clean_commands = commands.strip()
        cmd_hash = self.get_hash(clean_commands)
        proj_key = os.path.normpath(project)
        
        if proj_key not in self.history_data:
            self.history_data[proj_key] = []
            
        if cmd_hash in self.history_data[proj_key]:
            respuesta = messagebox.askyesno(
                self.translator.get('alert_dejavu_title'), 
                self.translator.get('alert_dejavu_msg')
            )
            if not respuesta:
                self.log_output(self.translator.get('log_dejavu_cancel'))
                return
        else:
            self.history_data[proj_key].append(cmd_hash)
            self.save_history()

        self._ocupado(True)
        self._hubo_problema = self._hay_resultado = False
        self._estado('status_running', 'reloj')
        
        temp_path = self.temp_comandos
        with open(temp_path, 'w', encoding='utf-8') as f: f.write(commands)
        
        chispita_path = os.path.join(BASE, "chispita.py")
        
        thread = threading.Thread(target=self._run_process, args=(chispita_path, temp_path, project, commands))
        thread.daemon = True
        thread.start()

    def _ocupado(self, si):
        self.is_running = si
        for boton in (self.btn_run, self.btn_menu, self.btn_lang, self.btn_repo):
            boton.state(["disabled" if si else "!disabled"])

    def _run_process(self, script_path, temp_path, cwd, original_commands):
        try:
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            env["CHISPITA_LANG"] = self.translator.language
            env["CHISPITA_EXPORTS"] = self.temp_exports
            
            res = correr(
                [sys.executable, script_path, temp_path],
                cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env=env
            )
            
            out_str = res.stdout.decode('utf-8', errors='replace') if res.stdout else ""
            err_str = res.stderr.decode('utf-8', errors='replace') if res.stderr else ""
            
            self.msg_queue.put(("LOG", out_str + err_str))
            
            if re.search(r'^---EXPORT_', original_commands, re.MULTILINE):
                self.msg_queue.put(("CHECK_EXPORT", None))
                
        except Exception as e:
            self.msg_queue.put(("LOG", f"[ERROR CRITICO THREAD] {e}"))
        finally:
            self.msg_queue.put(("FINISH", temp_path))

    def check_queue(self):
        try:
            while True:
                msg_type, data = self.msg_queue.get_nowait()
                
                if msg_type == "LOG":
                    if re.search(r'^\s*\[(ERROR|WARN|BLO|CRITICAL)', data, re.MULTILINE):
                        self._hubo_problema = True
                    self.log_output(data)
                elif msg_type == "CHECK_EXPORT":
                    self.check_and_copy_export()
                elif msg_type == "FINISH":
                    self._ocupado(False)
                    if self._hubo_problema:
                        self._estado('status_problem', 'alerta', ident.PROBLEMA)
                    elif self._hay_resultado:
                        self._estado('status_export', 'tilde', ident.BIEN)
                    else:
                        self._estado('status_done', 'tilde', ident.BIEN)
                    if os.path.exists(data):
                        try: os.remove(data)
                        except: pass
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self.check_queue)

    def check_and_copy_export(self):
        temp_path = self.temp_exports
        if os.path.exists(temp_path):
            try:
                with open(temp_path, 'r', encoding='utf-8') as f:
                    self.current_exports = json.load(f)
                os.remove(temp_path)
                
                if self.current_exports:
                    self._hay_resultado = True
                    self.log_output(self.translator.get('log_export_ready'))
                    self.btn_save_export.state(["!disabled"])
                    # Contorno de acento, quieto: marca dónde está lo que se esperaba.
                    self.btn_copy.config(style="Destacado.TButton")
            except Exception as e:
                self.log_output(f"{self.translator.get('log_export_read_temp_error')} {e}")

    def copy_result(self):
        self.btn_copy.config(style="TButton")
        if self.current_exports:
            combined_text = "\n\n".join([item['contenido'] for item in self.current_exports])
            self.root.clipboard_clear()
            self.root.clipboard_append(combined_text)
            self.log_output(self.translator.get('log_mass_copy'))
        elif self.last_export:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.last_export)
            self.log_output(self.translator.get('log_manual_copy'))

    def save_exports(self):
        if not self.current_exports:
            return
            
        exports_dir = os.path.join(BASE, "exports")
        os.makedirs(exports_dir, exist_ok=True)
        
        now = datetime.now()
        fecha_base = now.strftime("%m-%d")
        nombre_proyecto = os.path.basename(self.project_path.get())
        nombre_proyecto_sano = "".join(c for c in nombre_proyecto if c.isalnum() or c in (' ', '_')).rstrip()
        prefijo = f"{nombre_proyecto_sano}_" if nombre_proyecto_sano else ""

        for item in self.current_exports:
            tipo_comando = item['tipo']
            contenido = item['contenido']
            tipo_archivo = tipo_comando.replace('EXPORT_', '').lower()
            
            contador = 1
            while True:
                filename = f"{prefijo}{tipo_archivo}_{fecha_base}_{contador:02d}.txt"
                path = os.path.join(exports_dir, filename)
                if not os.path.exists(path): break
                contador += 1
            
            try:
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(contenido)
                self.log_output(self.t('log_export_saved', f=filename))
            except Exception as e:
                self.log_output(self.t('log_export_save_error', f=filename, e=e))
        
        self.btn_save_export.state(["disabled"])

    def show_menu(self):
        menu = self.tema.vestir_menu(tk.Menu(self.root, tearoff=0))
        grupos = [
            [('menu_copy_guide_short', lambda: self.copy_guide('guia_corta.txt')),
             ('menu_copy_guide', self.copy_guide),
             ('menu_connect_claude', self.copy_claude_command)],
            [('menu_overview', lambda: self._mandar("EXPORT_OVERVIEW")),
             ('menu_map', lambda: self._mandar("EXPORT_MAP")),
             ('menu_search', self.search_ui),
             ('menu_tree_full', self.export_tree),
             ('menu_export_folder', self.export_folder_ui),
             ('menu_export_all', self.export_all)],
            [('menu_ordenar_titulo', None),
             ('menu_sizes', self.export_sizes_ui),
             ('menu_inventory', self.export_inventory_ui),
             ('menu_duplicates', self.export_duplicates_ui)],
            [('menu_git_commit', self.git_commit_ui),
             ('menu_git_history', self.git_history_ui),
             ('menu_git_main', self.return_to_main_branch_ui)],
        ]
        for i, grupo in enumerate(grupos):
            if i:
                menu.add_separator()
            for clave, accion in grupo:
                menu.add_command(label=self.t(clave), command=accion or (lambda: None),
                                 state=tk.NORMAL if accion else tk.DISABLED)
        # Pegado al botón y hacia arriba, para que no se salga de la ventana.
        menu.update_idletasks()
        x = self.btn_menu.winfo_rootx() + self.btn_menu.winfo_width() - menu.winfo_reqwidth()
        y = self.btn_menu.winfo_rooty() - menu.winfo_reqheight() - self.tema.px(4)
        if y < 0:
            y = self.btn_menu.winfo_rooty() + self.btn_menu.winfo_height() + self.tema.px(4)
        try:
            menu.tk_popup(max(0, x), y)
        finally:
            menu.grab_release()

    def _mandar(self, comando, ruta=".", *modificadores):
        """Escribe un comando en el cuadro y lo ejecuta."""
        cuerpo = "".join(m + "\n" for m in modificadores)
        self.commands_text.delete("1.0", tk.END)
        self.commands_text.insert("1.0", f"---{comando}:{ruta}---\n{cuerpo}{FIN}")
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
        dlg, marco = self._nuevo_dialogo(self.t('repo_dialog_title'), 560)
        url, carpeta = tk.StringVar(value=self._url_del_portapapeles()), tk.StringVar(value=self._carpeta_repos_inicial())
        historial = tk.BooleanVar(value=False)
        trabajo = {'hecho': False, 'res': None, 'bytes': 0}

        ttk.Label(marco, text=self.t('repo_dialog_url')).pack(anchor=tk.W)
        campo_url = ttk.Entry(marco, textvariable=url)
        campo_url.pack(fill=tk.X, pady=(px(6), 0))
        ttk.Label(marco, text=self.t('repo_dialog_url_hint'), style="Estado.TLabel").pack(anchor=tk.W, pady=(px(4), px(14)))

        ttk.Label(marco, text=self.t('repo_dialog_folder')).pack(anchor=tk.W)
        fila = ttk.Frame(marco)
        fila.pack(fill=tk.X, pady=(px(6), 0))

        def examinar():
            elegida = filedialog.askdirectory(parent=dlg, initialdir=carpeta.get() or None)
            if elegida:
                carpeta.set(elegida)

        btn_carpeta = ttk.Button(fila, image=tema.icono('carpeta'), command=examinar, padding=px(7))
        tema.pista(btn_carpeta, self.t('browse_button'))
        btn_carpeta.pack(side=tk.RIGHT)
        campo_carpeta = ttk.Entry(fila, textvariable=carpeta)
        campo_carpeta.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, px(8)))

        estilo = ttk.Style(self.root)
        estilo.configure("Suelto.Interruptor.TCheckbutton", background=ident.FONDO)
        chk = ttk.Checkbutton(marco, variable=historial, text="  " + self.t('repo_dialog_history'),
                              style="Suelto.Interruptor.TCheckbutton", compound=tk.LEFT,
                              image=(tema.baldosa('capas'), 'selected', tema.baldosa('capas', elegido=True),
                                     'active', tema.baldosa('capas', encima=True)))
        chk.pack(anchor=tk.W, pady=(px(14), 0))
        estado = ttk.Label(marco, style="Estado.TLabel", compound=tk.LEFT, wraplength=px(520), justify=tk.LEFT)
        estado.pack(anchor=tk.W, pady=(px(14), 0))

        def worker(u, destino, completo):
            try:
                trabajo['res'] = repos.bajar(u, destino, historial=completo,
                                             avance=lambda n: trabajo.update(bytes=n))
            except Exception as e:
                trabajo['res'] = {'ok': False, 'contenido': f"[ERROR] {e}", 'ruta': None}
            trabajo['hecho'] = True

        def esperar():
            if not dlg.winfo_exists():
                return
            if not trabajo['hecho']:
                mb = trabajo['bytes'] / 1048576
                estado.config(text=" " + self.t('repo_downloading') + (f" {mb:.1f} MB" if mb else ""))
                dlg.after(250, esperar)
                return
            res = trabajo['res']
            self._ocupado(False)
            self.log_output(res['contenido'])
            if res['ok']:
                self.project_path.set(res['ruta'].replace('\\', '/'))
                self.save_config()
                self.log_output(f"{self.t('log_project_set')} {self.project_path.get()}")
                self._estado('repo_status_ok', 'tilde', ident.BIEN)
                dlg.destroy()
            else:
                trabajo.update(hecho=False, res=None, bytes=0)
                estado.config(text=" " + re.sub(r'^\[\w+\]\s*', '', res['contenido']),
                              image=tema.icono('alerta', ident.PROBLEMA, 16), foreground=ident.PROBLEMA)
                self._estado('status_problem', 'alerta', ident.PROBLEMA)
                for w in controles:
                    w.state(["!disabled"])

        def bajar(_=None):
            if self.is_running:
                return
            u, c = url.get().strip(), carpeta.get().strip()
            if not u or not c:
                estado.config(text=" " + self.t('repo_need_both'), foreground=ident.PROBLEMA,
                              image=tema.icono('alerta', ident.PROBLEMA, 16))
                return
            self.carpeta_repos = c
            self.save_config()
            self._ocupado(True)
            for w in controles:
                w.state(["disabled"])
            estado.config(image=tema.icono('reloj', ident.TEXTO_2, 16), foreground=ident.TEXTO_2)
            self._estado('repo_downloading', 'reloj')
            threading.Thread(target=worker, args=(u, c.rstrip('/\\') + '/', historial.get()), daemon=True).start()
            esperar()

        ok, no = self._pie(marco, self.t('repo_dialog_go'), bajar, dlg.destroy)
        controles = [ok, no, campo_url, campo_carpeta, btn_carpeta, chk]
        campo_url.bind("<Return>", bajar)
        # A mitad de una descarga no se cierra: quedaría una carpeta a medias.
        cerrar = lambda *_: None if self.is_running else dlg.destroy()
        dlg.protocol("WM_DELETE_WINDOW", cerrar)
        dlg.bind("<Escape>", cerrar)
        self._abrir_dialogo(dlg, campo_url)

    def return_to_main_branch_ui(self):
        project = self.project_path.get().strip()
        if not project or not os.path.isdir(project): return
        
        from chispita_core.io import get_current_branch, checkout_main_branch, is_git_clean, run_git_commit
        
        actual = get_current_branch(project)
        if actual in ["main", "master"]:
            self.log_output(self.translator.get('git_msg_main_already'))
            return
            
        if not is_git_clean(project):
            run_git_commit("Auto-commit al volver a main", silencioso=True)
            self.log_output(self.translator.get('git_err_dirty'))
            
        success, err = checkout_main_branch(project)
        if success:
            self.log_output(self.translator.get('git_msg_main_success'))
        else:
            self.log_output(f"[ERROR] {err}")

    def git_history_ui(self):
        project = self.project_path.get().strip()
        if not project or not os.path.isdir(project):
            messagebox.showwarning(self.translator.get('alert_notice_title'), self.translator.get('alert_path_empty'))
            return

        dialog = self._create_git_history_dialog(project)
        self.root.wait_window(dialog)

    def _create_git_history_dialog(self, project_path):
        from chispita_core.io import get_git_history, is_git_clean, checkout_commit_as_branch, run_git_commit

        class GitHistoryDialog(tk.Toplevel):
            def __init__(self, parent, path, gui_instance):
                super().__init__(parent, background=ident.FONDO)
                self.transient(parent)
                self.grab_set()
                self.gui = gui_instance
                self.path = path
                
                self.title(self.gui.translator.get('dialog_git_history_title'))
                self.geometry(f"{gui_instance.tema.px(800)}x{gui_instance.tema.px(450)}")

                tree_frame = ttk.Frame(self)
                tree_frame.pack(pady=10, padx=10, fill=tk.BOTH, expand=True)

                cols = ("hash", "refs", "msg", "date")
                self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse")
                
                self.tree.heading("hash", text=self.gui.translator.get('git_col_hash'))
                self.tree.heading("refs", text=self.gui.translator.get('git_col_refs'))
                self.tree.heading("msg", text=self.gui.translator.get('git_col_msg'))
                self.tree.heading("date", text=self.gui.translator.get('git_col_date'))
                
                self.tree.column("hash", width=80, stretch=False)
                self.tree.column("refs", width=150, stretch=False)
                self.tree.column("msg", width=450, stretch=True)
                self.tree.column("date", width=100, stretch=False)

                self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

                scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
                scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
                self.tree.configure(yscrollcommand=scrollbar.set)

                button_frame = ttk.Frame(self)
                button_frame.pack(pady=(0, 10), padx=10, fill=tk.X)

                self.btn_travel = ttk.Button(button_frame, text=self.gui.translator.get('git_btn_travel'),
                                             style="Principal.TButton", command=self.on_travel)
                self.btn_travel.pack(side=tk.RIGHT)

                close_button = ttk.Button(button_frame, text=self.gui.translator.get('btn_close'), command=self.destroy)
                close_button.pack(side=tk.RIGHT, padx=8)

                self.populate_tree()

            def populate_tree(self):
                history = get_git_history(self.path)
                for commit in history:
                    self.tree.insert("", tk.END, values=(commit["hash"], commit["refs"], commit["msg"], commit["date"]))

            def on_travel(self):
                selected = self.tree.focus()
                if not selected: return
                
                item = self.tree.item(selected)
                commit_hash = item["values"][0]
                
                if not is_git_clean(self.path):
                    run_git_commit("Auto-commit antes del viaje temporal", silencioso=True)
                    self.gui.log_output(self.gui.translator.get('git_err_dirty'))
                
                branch_name = self.gui._pedir_texto(
                    self.gui.translator.get('git_prompt_branch_title'),
                    self.gui.translator.get('git_prompt_branch_msg')
                )
                
                if not branch_name: return
                
                if not re.match(r'^[a-zA-Z0-9\-_]+$', branch_name):
                    messagebox.showerror("Error", self.gui.translator.get('git_err_branch_name'))
                    return
                    
                success, err = checkout_commit_as_branch(self.path, commit_hash, branch_name)
                if success:
                    self.gui.log_output(f"{self.gui.translator.get('git_msg_travel_success')} {branch_name}")
                    self.destroy()
                else:
                    self.gui.log_output(f"[ERROR] {err}")

        return GitHistoryDialog(self.root, project_path, self)

    def export_folder_ui(self):
        project = self.project_path.get().strip()
        if not project or not os.path.isdir(project):
            messagebox.showwarning(
                self.translator.get('alert_notice_title'), 
                self.translator.get('alert_path_empty')
            )
            return

        dialog = self._create_folder_selector_dialog(project)
        self.root.wait_window(dialog)
        
        folder = dialog.result
        if folder:
            self._mandar("EXPORT_FOLDER", folder)

    def _create_folder_selector_dialog(self, project_path):
        
        class FolderSelectorDialog(tk.Toplevel):
            def __init__(self, parent, path, translator):
                super().__init__(parent, background=ident.FONDO)
                self.transient(parent)
                self.grab_set()
                self.result = None
                self.translator = translator
                
                self.title(self.translator.get('dialog_export_folder_title'))
                self.geometry("450x550")

                tree_frame = ttk.Frame(self)
                tree_frame.pack(pady=10, padx=10, fill=tk.BOTH, expand=True)

                self.tree = ttk.Treeview(tree_frame, selectmode="browse", show="tree")
                self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

                scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
                scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
                self.tree.configure(yscrollcommand=scrollbar.set)

                button_frame = ttk.Frame(self)
                button_frame.pack(pady=(0, 10), padx=10, fill=tk.X)

                ok_button = ttk.Button(button_frame, text=self.translator.get('btn_accept'),
                                       style="Principal.TButton", command=self.on_ok)
                ok_button.pack(side=tk.RIGHT)

                cancel_button = ttk.Button(button_frame, text=self.translator.get('btn_cancel'), command=self.on_cancel)
                cancel_button.pack(side=tk.RIGHT, padx=8)

                self.path_map = {}
                self.populate_tree(path)
                
                self.tree.bind("<Double-1>", self.on_ok)

            def populate_tree(self, root_path):
                root_node = self.tree.insert("", tk.END, text=os.path.basename(root_path) or root_path, open=True)
                self.path_map[root_node] = root_path
                
                nodes = {root_path: root_node}

                for root, dirs, _ in os.walk(root_path, topdown=True):
                    parent_node_id = nodes.get(root)
                    if not parent_node_id: continue
                    
                    dirs.sort()
                    for d in dirs:
                        full_path = os.path.join(root, d)
                        child_node = self.tree.insert(parent_node_id, tk.END, text=d)
                        self.path_map[child_node] = full_path
                        nodes[full_path] = child_node

            def on_ok(self, event=None):
                selected_item = self.tree.focus()
                if selected_item:
                    full_path = self.path_map.get(selected_item)
                    project_root = self.path_map.get(self.tree.get_children("")[0])
                    
                    relative_path = os.path.relpath(full_path, project_root)
                    
                    if relative_path == ".":
                        self.result = "res://"
                    else:
                        self.result = "res://" + relative_path.replace("\\", "/")
                self.destroy()

            def on_cancel(self):
                self.result = None
                self.destroy()

        return FolderSelectorDialog(self.root, project_path, self.translator)

    def show_help(self):
        messagebox.showinfo(
            self.translator.get('help_dialog_title'),
            self.translator.get('help_dialog_msg')
        )

    def copy_guide(self, archivo="guia.txt"):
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
            messagebox.showwarning(
                self.translator.get('alert_notice_title'),
                self.translator.get('alert_guide_not_found')
            )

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
        self.output_text.insert(tk.END, datetime.now().strftime("%H:%M:%S  "), 'hora')
        for linea in text.split("\n"):
            etiqueta = ()
            if linea.startswith(("[OK]", "[AUTO]")):
                etiqueta = 'bien'
            elif re.match(r'\s*\[(ERROR|WARN|BLO|CRITICAL)', linea):
                etiqueta = 'problema'
            self.output_text.insert(tk.END, linea + "\n", etiqueta)
        self.output_text.see(tk.END)
        self.output_text.config(state=tk.DISABLED)


if __name__ == "__main__":
    ident.preparar_windows("Chispita.Ventana")
    root = tk.Tk()
    app = ChispitaGUI(root)
    root.mainloop()
