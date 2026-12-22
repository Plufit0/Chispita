"""identidad.py — identidad visual de las herramientas hermanas Mudanza y Chispita (2026-12-21, dirección de Arte).

La idea: las dos llevan algo de un lado a otro y lo muestran igual. Arriba, el traslado: "De…" a la izquierda, "A…" a la
derecha y en el medio el paso, un círculo que dice para qué lado va la cosa y cómo salió. Abajo, el hilo: una línea fina
con un nodo por cada cosa hecha, que se va marcando. El color es poco y tiene rol: el acento de cada programa queda para
su marca, el botón principal, el foco y lo que está en marcha; todo lo demás es neutro.

Este archivo es la familia: colores con rol, letra, estilos y piezas de ventana. Los dibujos (íconos y marcas) están en
iconos.py, de Iconografía. Solo usan tkinter y la biblioteca estándar, y no saben nada del programa que los usa: los dos
se copian juntos y tal cual a la otra herramienta.

    tema = Tema(ventana, "mudanza")          antes de crear los controles; "chispita" para la otra
    python identidad.py                      mide los contrastes (sale con 1 si alguno no llega)
"""

from __future__ import annotations

import base64
import math
import re
import sys
import time
from typing import NamedTuple

import iconos

# --- Colores --------------------------------------------------------------------------------------------------
# Neutros, iguales en las dos.
VENTANA = "#F3F4F6"          # el fondo de todo
SUPERFICIE = "#FFFFFF"       # tarjetas y campos
HUNDIDO = "#F7F8FA"          # texto pegado (el supertexto), adentro de una tarjeta
CARRIL = "#E6E8EC"           # fondo del selector de tareas y botón que todavía no se puede usar
LINEA = "#DFE2E7"            # el hilo, el contorno de las tarjetas
BORDE = "#CDD2D9"            # contorno de campos y botones
BORDE_FIRME = "#7F8793"      # base de los campos y nodo en espera: 3:1, es lo que los delata
TEXTO = "#1B1E23"
TEXTO_2 = "#59616D"          # nombres de campos, aclaraciones
TEXTO_APAGADO = "#6B727D"    # control que todavía no se puede usar
DATO = "#333942"             # salida, órdenes y código
# Resultados, iguales en las dos.
BIEN = "#1A7F4B"
AVISO = "#B45309"
PROBLEMA = "#C62F2B"


class Acento(NamedTuple):
    """Lo único que cambia de color entre los dos programas."""
    marca: str       # el bloque de la marca: 3:1 contra la ventana y contra la barra de tareas clara y la oscura
    lleno: str       # botón principal y lo que está en marcha
    sobre: str       # lo que va encima de `lleno`
    encima: str      # `lleno` con el mouse encima
    apretado: str
    firme: str       # el acento en líneas, íconos y foco, sobre blanco
    suave: str       # fondo de lo elegido y del paso en reposo


ACENTOS = {
    "mudanza": Acento("#3A6BDD", "#2159C9", "#FFFFFF", "#2F69DC", "#1A48A6", "#2159C9", "#E7EEFB"),
    "chispita": Acento("#D56F00", "#FFA62B", "#2B1700", "#FFB44D", "#F59412", "#9A5200", "#FFEFDA"),
}

RADIO_TARJETA, RADIO = 12, 8                                 # tarjetas; botones y campos
FUENTES = ("Segoe UI", "Inter", "Noto Sans", "DejaVu Sans")
FUENTES_FIRMES = ("Segoe UI Semibold", "Inter SemiBold")     # si no hay, la común en negrita
FUENTES_MONO = ("Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Courier New")
LETRA = {"titular": 20, "nombre": 16, "cuerpo": 14, "chica": 13, "dato": 13}   # alto en px al 100 %
TOPE_JUSTO_KB, TOPE_KB = 200, 300                            # entra bien; entra justo. Más que eso, no entra


def rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def mezclar(color: str, base: str, parte: float) -> str:
    """`parte` de `color` puesta sobre `base` (0 a 1)."""
    return "#" + "".join(f"{round(a * parte + b * (1 - parte)):02X}" for a, b in zip(rgb(color), rgb(base)))


def contraste(a: str, b: str) -> float:
    """Contraste WCAG 2 entre dos colores (1 a 21)."""
    def luz(color):
        canales = [v / 255 for v in rgb(color)]
        r, g, b_ = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in canales]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_
    claro, oscuro = sorted((luz(a), luz(b)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


# --- Dibujos --------------------------------------------------------------------------------------------------
CUADROS = 12                 # "trabajando" gira en esta cantidad de posiciones


class Lienzo(iconos.Lienzo):
    """El lienzo de Iconografía más la sombra de las tarjetas."""

    def sombra(self, margen: float, radio: float, fuerza: float, difusa: float, baja: float = 0):
        """Sombra suave de un rectángulo redondeado, hacia afuera de su borde."""
        cx, cy = self.ancho / 2, self.alto / 2 + baja
        bx, by = self.ancho / 2 - margen, self.alto / 2 - margen
        velo = []
        for y in range(self.alto):
            for x in range(self.ancho):
                qx, qy = abs(x + 0.5 - cx) - (bx - radio), abs(y + 0.5 - cy) - (by - radio)
                d = math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - radio
                cuanto = fuerza * min(max(1 - d / difusa, 0), 1) ** 2
                if cuanto > 0:
                    velo.append((y * self.ancho + x, cuanto))
        self._pintar(velo, (20, 26, 38))


# --- Ventana --------------------------------------------------------------------------------------------------

def preparar_windows(identificador: str):
    """Antes de crear la ventana: texto nítido en pantallas con escala, e ícono propio en la barra de tareas."""
    if sys.platform != "win32":
        return
    import ctypes
    for llamada in (lambda: ctypes.windll.shcore.SetProcessDpiAwareness(1),
                    lambda: ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(identificador)):
        try:
            llamada()
        except (AttributeError, OSError):
            pass  # Windows viejo: se ve igual que antes


def _monitor(manija: int) -> tuple[int, int, int, int] | None:
    """Windows: la parte del monitor de esa ventana que no tapa la barra de tareas."""
    try:
        import ctypes
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]
        user32 = ctypes.WinDLL("user32")
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(Info)]
        info = Info(cbSize=ctypes.sizeof(Info))
        if not user32.GetMonitorInfoW(user32.MonitorFromWindow(manija, 2), ctypes.byref(info)):
            return None
        r = info.rcWork
        return r.left, r.top, r.right, r.bottom
    except (AttributeError, OSError, ValueError):
        return None


def ubicar(x: float, y: float) -> str:
    """Posición para `geometry`. Con un monitor a la izquierda del principal hay coordenadas negativas: van "+-300"."""
    return f"+{round(x)}+{round(y)}"


class Tema:
    """Viste una ventana de tkinter. Uso: tema = Tema(ventana, "mudanza") antes de crear los controles."""

    def __init__(self, ventana, programa):
        import tkinter as tk
        from tkinter import font, ttk
        self.tk, self.ttk, self.font = tk, ttk, font
        # la primera versión pasaba el color; se acepta el nombre o el acento
        self.ac = ACENTOS[programa] if isinstance(programa, str) else programa
        self.ventana, self.acento = ventana, self.ac.firme
        self.escala = max(1.0, round(ventana.winfo_fpixels("1i") / 96 * 4) / 4)
        self._imagenes = {}   # tkinter no guarda referencia: si se pierden, el control queda vacío
        disponibles = {f.lower() for f in font.families(ventana)}
        elegir = lambda lista, reserva: next((f for f in lista if f.lower() in disponibles), reserva)
        self.fuente = elegir(FUENTES, font.nametofont("TkDefaultFont").actual("family"))
        self.firme = elegir(FUENTES_FIRMES, "")
        self.mono = elegir(FUENTES_MONO, font.nametofont("TkFixedFont").actual("family"))
        for nombre in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont", "TkTooltipFont"):
            font.nametofont(nombre).configure(family=self.fuente, size=-self.px(LETRA["cuerpo"]), weight="normal")
        ventana.configure(background=VENTANA)
        ventana.option_add("*Toplevel.background", VENTANA)
        self._estilos()

    def px(self, n: float) -> int:
        """Medida en píxeles según la escala de la pantalla."""
        return round(n * self.escala)

    def pantalla(self, control) -> tuple[int, int, int, int]:
        """(x0, y0, x1, y1) de lo que se puede ocupar en el monitor donde está el control."""
        x, y = control.winfo_rootx(), control.winfo_rooty()
        if sys.platform == "win32":
            caja = _monitor(control.winfo_id())
            if caja and caja[0] <= x < caja[2] and caja[1] <= y < caja[3]:
                return caja
        x0, y0 = control.winfo_vrootx(), control.winfo_vrooty()
        return x0, y0, x0 + control.winfo_vrootwidth(), y0 + control.winfo_vrootheight()

    def letra(self, cual: str = "cuerpo", firme: bool = False):
        """La letra de un rol: titular, nombre, cuerpo, chica o dato (esta última, de ancho fijo)."""
        alto = -self.px(LETRA[cual])
        if cual == "dato":
            return (self.mono, alto)
        if not firme:
            return (self.fuente, alto)
        return (self.firme, alto) if self.firme else (self.fuente, alto, "bold")

    # Imágenes
    def _foto(self, clave, lienzo_fn, estirar=(0, 0)):
        if clave not in self._imagenes:
            datos = base64.b64encode(lienzo_fn().png(estirar))
            self._imagenes[clave] = self.tk.PhotoImage(master=self.ventana, data=datos, format="png")
        return self._imagenes[clave]

    def icono(self, nombre: str, color: str = TEXTO, lado: int = 18, acento: str | None = None):
        """Ícono suelto. Con el color del texto lleva su detalle en el acento; apagado, sobre un botón lleno o en un
        resultado va todo de un color."""
        acento = acento or (self.ac.firme if color in (TEXTO, TEXTO_2) else color)

        def dibujar():
            l = Lienzo(self.px(lado))
            l.icono(nombre, color, color2=acento, color3=self.ac.lleno if acento == self.ac.firme else acento)
            return l
        return self._foto(("icono", nombre, color, acento, lado), dibujar)

    def marca(self, programa: str, lado: int = 36, _=None):
        """La marca de un programa ("mudanza" o "chispita"), plana y sin baldosa atrás."""

        def dibujar():
            l = Lienzo(self.px(lado))
            l.marca(programa, colores={1: ACENTOS[programa].marca})
            return l
        return self._foto(("marca", programa, lado), dibujar)

    def nodo(self, cual: str, lado: int = 20, cuadro: int = 0):
        """El círculo que se repite en las dos: grande es el paso del medio, chico va en el hilo.
        espera (vacío), ida y vuelta (para qué lado va), marcha, bien, aviso, problema; o el nombre de un ícono, para una
        pregunta o una ayuda. `cuadro`: giro de "marcha"."""
        ac = self.ac
        relleno, contorno, icono, color = {
            "espera": (SUPERFICIE, BORDE_FIRME, None, None),
            "ida": (ac.suave, None, "ida", ac.firme),
            "vuelta": (ac.suave, None, "vuelta", ac.firme),
            "marcha": (ac.lleno, None, "trabajando", ac.sobre),
            "bien": (BIEN, None, "tilde", "#FFFFFF"),
            "aviso": (AVISO, None, "atencion", "#FFFFFF"),
            "version": (SUPERFICIE, BORDE_FIRME, None, None),
            "elegida": (ac.firme, None, None, None),
            "problema": (PROBLEMA, None, "cruz", "#FFFFFF")}.get(cual, (ac.suave, None, cual, ac.firme))

        def dibujar():
            s = self.px(lado)
            l = Lienzo(s, s)
            l.redondeado(relleno, 0, s / 2)
            if contorno:
                l.redondeado(contorno, 0, s / 2, self.px(1.5))
            if icono:
                adentro = round(s * (0.64 if lado < 30 else 0.5))
                adentro += (s - adentro) % 2          # el mismo aire de los dos lados
                l.icono(icono, color, (s - adentro) // 2, (s - adentro) // 2, adentro, giro=360 * cuadro / CUADROS)
            return l
        return self._foto(("nodo", cual, lado, cuadro), dibujar)

    def circulo(self):
        """El fondo de un número del hilo."""
        def dibujar():
            s = self.px(22)
            l = Lienzo(s, s)
            l.redondeado(self.ac.suave, 0, s / 2)
            return l
        return self._foto(("numero",), dibujar)

    def casilla(self, elegida: bool = False, encima: bool = False):
        """Dibujo de un interruptor de sí o no."""
        def dibujar():
            s = self.px(20)
            l = Lienzo(s, s)
            if elegida:
                l.redondeado(self.ac.lleno, 0, self.px(5))
                m = round(s * 0.18)
                l.icono("tilde", self.ac.sobre, m, m, s - 2 * m)
            else:
                l.redondeado(self.ac.suave if encima else SUPERFICIE, 0, self.px(5))
                l.redondeado(BORDE_FIRME, 0, self.px(5), max(1, self.px(1)))
            return l
        return self._foto(("casilla", elegida, encima), dibujar)

    def balanza(self, kb: float, ancho: int = 96):
        """Cuánto de lo que entra (300 KB) ocupa algo: llena es que no entra. Solo donde sirve para elegir entre varios
        (Revisar repos), siempre con los KB escritos al lado."""
        clave = ("balanza", round(kb), ancho)
        if clave not in self._imagenes:
            an, al = self.px(ancho), self.px(6)
            fondo = Lienzo(an, al)
            fondo.redondeado(CARRIL, 0, al / 2)
            color = BIEN if kb <= TOPE_JUSTO_KB else AVISO if kb <= TOPE_KB else PROBLEMA
            barra = Lienzo(max(al, round(an * min(kb / TOPE_KB, 1))), al)
            barra.redondeado(color, 0, al / 2)
            foto = self.tk.PhotoImage(master=self.ventana, width=an, height=al)
            for lienzo in (fondo, barra) if kb else (fondo,):
                pieza = self.tk.PhotoImage(master=self.ventana, data=base64.b64encode(lienzo.png()), format="png")
                self.ventana.tk.call(foto, "copy", pieza, "-to", 0, 0)
            self._imagenes[clave] = foto
        return self._imagenes[clave]

    def puntos(self):
        """Tres puntos: acá se cortó un texto."""
        def dibujar():
            d, paso = self.px(2), self.px(5)
            l = Lienzo(self.px(14), d)
            for i in range(3):
                x0 = self.px(1) + i * paso
                for x in range(d):
                    for y in range(d):
                        lejos = math.hypot(x + 0.5 - d / 2, y + 0.5 - d / 2) - d / 2
                        l._pintar([(y * l.ancho + x0 + x, min(max(0.5 - lejos, 0.0), 1.0))], rgb(TEXTO_2))
            return l
        return self._foto(("puntos",), dibujar)

    def _nueve(self, relleno: str | None, borde: str | None = None, grosor: float = 1, radio: float = RADIO,
               base: str | None = None, sombra: bool = False, centro: tuple[int, int] = (200, 24)):
        """Rectángulo redondeado estirable: las esquinas quedan fijas y el resto se repite. `base` oscurece el borde de
        abajo (así se reconoce un campo sin encerrarlo). Tk llena el medio pegando copias del centro de a una: con un
        centro de 2 px una tarjeta grande tarda segundos en aparecer, así que el centro sale ya estirado (`centro`)."""
        def dibujar():
            aire = self.px(6) if sombra else 0
            r = self.px(radio)
            s = 2 * (r + aire) + 4
            l = Lienzo(s, s)
            if sombra:
                l.sombra(aire, r, 0.10, self.px(6), self.px(1))
            if relleno:
                l.redondeado(relleno, aire, r)
            if borde:
                l.redondeado(borde, aire, r, max(1, self.px(grosor)))
            if base:
                firme = Lienzo(s, s)
                firme.redondeado(base, aire, r, max(1, self.px(1)))
                abajo = [(i, firme.px[i][3]) for i in range((s - r // 2 - 1) * s, s * s) if firme.px[i]]
                l._pintar(abajo, rgb(base))
            return l
        return self._foto(("nueve", relleno, borde, grosor, radio, base, sombra, centro), dibujar,
                          (self.px(centro[0]), self.px(centro[1])))

    # Estilos de los controles
    def _estilos(self):
        e = self.ttk.Style(self.ventana)
        e.theme_use("clam")
        px, ac = self.px, self.ac
        def elemento(nombre, base, *estados, radio=RADIO, aire=0):
            borde = px(radio) + aire + 1
            # width y height: el mínimo del control no es el tamaño de la imagen estirada
            e.element_create(nombre, "image", base, *estados, border=borde, padding=0, sticky="nsew",
                             width=2 * borde + 2, height=2 * borde + 2)

        def envolver(nombre, adentro=None):
            return [(nombre, {"sticky": "nsew", **({"children": adentro} if adentro else {})})]

        # Fondos y textos. Sobre la ventana, los nombres pelados; adentro de una tarjeta, los "EnTarjeta".
        e.configure(".", background=VENTANA, foreground=TEXTO, font="TkDefaultFont", focuscolor=ac.firme)
        e.configure("TLabel", background=VENTANA, foreground=TEXTO)
        e.configure("Nombre.TLabel", font=self.letra("nombre", True))
        e.configure("Estado.TLabel", foreground=TEXTO_2)
        e.configure("EnTarjeta.TLabel", background=SUPERFICIE, foreground=TEXTO)
        e.configure("Titular.EnTarjeta.TLabel", font=self.letra("titular", True))
        e.configure("Nexo.EnTarjeta.TLabel", font=self.letra("titular"), foreground=TEXTO_2)
        e.configure("Campo.EnTarjeta.TLabel", font=self.letra("chica"), foreground=TEXTO_2)
        e.configure("EnHundido.TLabel", background=HUNDIDO, foreground=TEXTO)
        e.configure("Chica.EnHundido.TLabel", font=self.letra("chica"), foreground=TEXTO_2)
        e.configure("Cuenta.EnHundido.TLabel", font=self.letra("titular", True))
        e.configure("Seccion.TLabel", background=SUPERFICIE, font=self.letra("cuerpo", True))
        e.configure("Titulo.TLabel", font=self.letra("nombre", True))
        e.configure("Bajada.TLabel", font=self.letra("chica"), foreground=TEXTO_2)
        e.configure("EnTarjeta.TFrame", background=SUPERFICIE)
        elemento("Hermanas.tarjeta", self._nueve(SUPERFICIE, LINEA, radio=RADIO_TARJETA, sombra=True, centro=(400, 200)),
                 radio=RADIO_TARJETA, aire=px(6))
        e.layout("Tarjeta.TFrame", envolver("Hermanas.tarjeta"))
        elemento("Hermanas.hundido", self._nueve(HUNDIDO, LINEA, centro=(400, 200)))
        e.layout("Hundido.TFrame", envolver("Hermanas.hundido"))
        e.configure("Hundido.TFrame", background=SUPERFICIE)

        # Botones: uno solo lleno por ventana; los demás, blancos con contorno fino; los de la cabecera, sin nada
        etiqueta = [("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]
        apagado = self._nueve(CARRIL)
        elemento("Hermanas.boton", self._nueve(SUPERFICIE, BORDE), ("disabled", self._nueve(None, BORDE)),
                 ("pressed", self._nueve(CARRIL, BORDE)), ("focus", self._nueve(SUPERFICIE, ac.firme, 2)),
                 ("active", self._nueve(HUNDIDO, BORDE_FIRME)))
        elemento("Hermanas.principal", self._nueve(ac.lleno), ("disabled", apagado),
                 ("pressed", self._nueve(ac.apretado)), ("focus", self._nueve(ac.lleno, TEXTO, 2)),
                 ("active", self._nueve(ac.encima)))
        elemento("Hermanas.suelto", self._nueve(None), ("pressed", self._nueve(LINEA)),
                 ("focus", self._nueve(None, ac.firme, 2)), ("active", self._nueve(CARRIL)))
        elemento("Hermanas.destacado", self._nueve(ac.suave, ac.firme, 2), ("disabled", self._nueve(None, BORDE)),
                 ("pressed", self._nueve(mezclar(ac.lleno, SUPERFICIE, 0.3), ac.firme, 2)))
        for estilo, el in (("TButton", "Hermanas.boton"), ("Destacado.TButton", "Hermanas.destacado"), ("Principal.TButton", "Hermanas.principal"),
                           ("Suelto.TButton", "Hermanas.suelto")):
            e.layout(estilo, envolver(el, etiqueta))
        e.configure("TButton", background=VENTANA, foreground=TEXTO, padding=(px(14), px(8)), anchor="center", width=0)
        e.map("TButton", background=[], foreground=[("disabled", TEXTO_APAGADO)])
        e.configure("Principal.TButton", foreground=ac.sobre, font=self.letra("cuerpo", True), padding=(px(20), px(10)))
        e.map("Principal.TButton", background=[], foreground=[("disabled", TEXTO_APAGADO)])
        e.configure("EnTarjeta.TButton", background=SUPERFICIE)
        e.configure("Suelto.TButton", padding=(px(10), px(7)))
        e.layout("Renglon.TButton", envolver("Hermanas.suelto", etiqueta))   # acción de adentro de una tarjeta
        e.configure("Renglon.TButton", background=SUPERFICIE, anchor="w", padding=(px(10), px(7)))
        e.configure("Icono.Suelto.TButton", padding=px(8))       # botón de un ícono solo: siempre con `pista`
        e.configure("Icono.EnTarjeta.TButton", padding=px(8))

        # Selector de tareas: un carril con la elegida levantada
        elemento("Hermanas.carril", self._nueve(CARRIL, radio=10), radio=10)
        e.layout("Carril.TFrame", envolver("Hermanas.carril"))
        elemento("Hermanas.tarea", self._nueve(None), ("selected", self._nueve(SUPERFICIE, BORDE)),
                 ("focus", self._nueve(None, ac.firme, 2)), ("active", self._nueve(mezclar(SUPERFICIE, CARRIL, 0.5))))
        e.layout("Tarea.TRadiobutton", envolver("Hermanas.tarea", [("Radiobutton.padding", {"sticky": "nsew",
                 "children": [("Radiobutton.label", {"sticky": "nsew"})]})]))
        e.configure("Tarea.TRadiobutton", background=CARRIL, foreground=TEXTO_2, padding=(px(16), px(7)),
                    font=self.letra("cuerpo", True))
        e.configure("Angosta.Tarea.TRadiobutton", padding=(px(11), px(7)))
        e.map("Tarea.TRadiobutton", background=[], foreground=[("selected", TEXTO), ("active", TEXTO)])

        # Campos: contorno fino y la base firme; con el foco, el acento
        elemento("Hermanas.campo", self._nueve(SUPERFICIE, BORDE, base=BORDE_FIRME),
                 ("disabled", self._nueve(HUNDIDO, LINEA)), ("invalid", self._nueve(SUPERFICIE, PROBLEMA, 2)),
                 ("focus", self._nueve(SUPERFICIE, ac.firme, 2)))
        flecha = self.icono("desplegar", TEXTO_2, 18)
        e.element_create("Hermanas.abajo", "image", flecha, sticky="w", width=px(18 + 10))
        for estilo, dentro in (("TEntry", "Entry"), ("TCombobox", "Combobox")):
            hijos = [(dentro + ".padding", {"sticky": "nsew", "children": [(dentro + ".textarea", {"sticky": "nsew"})]})]
            if estilo == "TCombobox":
                hijos.insert(0, ("Hermanas.abajo", {"side": "right", "sticky": "ns"}))
            e.layout(estilo, envolver("Hermanas.campo", hijos))
            e.configure(estilo, foreground=TEXTO, fieldbackground=SUPERFICIE, background=SUPERFICIE, insertcolor=TEXTO,
                        selectbackground=mezclar(ac.lleno, SUPERFICIE, 0.28), selectforeground=TEXTO,
                        padding=(px(12), px(8)))
            e.map(estilo, foreground=[("disabled", TEXTO_APAGADO)], fieldbackground=[], background=[],
                  selectbackground=[("!focus", SUPERFICIE)], selectforeground=[])
        for que, valor in (("background", SUPERFICIE), ("foreground", TEXTO), ("selectBackground", ac.suave),
                           ("selectForeground", TEXTO), ("borderWidth", 0), ("font", "TkDefaultFont")):
            self.ventana.option_add(f"*TCombobox*Listbox.{que}", valor)

        # Interruptor: la casilla y al lado el texto
        for estilo in ("Interruptor.TCheckbutton",):
            e.layout(estilo, [("Checkbutton.focus", {"sticky": "nsew", "children": [
                ("Checkbutton.padding", {"sticky": "nsew", "children": [("Checkbutton.label", {"sticky": "nsew"})]})]})])
            e.configure(estilo, background=SUPERFICIE, foreground=TEXTO, padding=(0, px(6), px(6), px(6)),
                        focuscolor=ac.firme, focusthickness=px(1))
            e.map(estilo, background=[], foreground=[("disabled", TEXTO_APAGADO)])

        # Barra de desplazamiento: solo una pastilla fina, sin flechas ni canal
        for lado, pegado in (("Vertical", "ns"), ("Horizontal", "ew")):
            e.element_create(f"Hermanas.{lado}", "image", self._nueve(BORDE, radio=3),
                             ("disabled", self._nueve(None, radio=3)), ("active", self._nueve(BORDE_FIRME, radio=3)),
                             border=px(3) + 1, sticky="nsew", width=px(6), height=px(30))
            e.layout(lado + ".TScrollbar", [(lado + ".Scrollbar.trough", {"sticky": "nsew", "children": [
                (f"Hermanas.{lado}", {"expand": "1", "sticky": "nsew"})]})])
        e.configure("TScrollbar", troughcolor=SUPERFICIE, background=SUPERFICIE, bordercolor=SUPERFICIE, borderwidth=0,
                    troughborderwidth=0, relief="flat")
        e.configure("Hundido.Vertical.TScrollbar", troughcolor=HUNDIDO, background=HUNDIDO, bordercolor=HUNDIDO)

        # Listas y árboles
        e.configure("Treeview", background=SUPERFICIE, fieldbackground=SUPERFICIE, foreground=TEXTO, borderwidth=0,
                    rowheight=px(32), relief="flat")
        e.layout("Treeview", [("Treeview.treearea", {"sticky": "nsew"})])
        # Puntas de la familia en vez de los triangulitos; "user2" es la que no tiene nada adentro y "user1", la abierta.
        # En Windows preguntar por "user1" nunca da que sí (Tk 8.6.15); por "!user1" anda en todos.
        e.element_create("Hermanas.punta", "image", self.icono("desplegar", TEXTO_2, 16),
                         ("user2", self._foto(("vacio", 16), lambda: Lienzo(px(16)))),
                         ("!user1", self.icono("rama_cerrada", TEXTO_2, 16)), sticky="w", width=px(22))
        e.layout("Item", [("Treeitem.padding", {"sticky": "nsew", "children": [
            ("Hermanas.punta", {"side": "left", "sticky": ""}), ("Treeitem.image", {"side": "left", "sticky": ""}),
            ("Treeitem.text", {"side": "left", "sticky": ""})]})])
        e.configure("Carpetas.Treeview", rowheight=px(30), indent=px(22))
        e.map("Treeview", background=[("selected", ac.suave)], foreground=[("selected", TEXTO)])
        e.configure("Treeview.Heading", background=SUPERFICIE, foreground=TEXTO_2, font=self.letra("chica"),
                    relief="flat", borderwidth=0, padding=(px(6), px(8)))
        e.map("Treeview.Heading", background=[("active", HUNDIDO)])

    # --- Piezas de ventana, iguales en las dos ---
    def cabecera(self, marca: str, nombre: str, bajada: str = ""):
        """Renglón de arriba, sin franja: marca y nombre a la izquierda. Devuelve el marco de la derecha."""
        tk, ttk, px = self.tk, self.ttk, self.px
        fila = tk.Frame(self.ventana, background=VENTANA)
        fila.pack(fill="x", padx=px(24), pady=(px(16), px(12)))
        self.fila_cabecera = fila
        ttk.Label(fila, image=self.marca(marca)).pack(side="left", padx=(0, px(12)))
        textos = tk.Frame(fila, background=VENTANA)
        textos.pack(side="left")
        ttk.Label(textos, text=nombre, style="Nombre.TLabel").pack(anchor="w")
        self.bajada = ttk.Label(textos, text=bajada, style="Bajada.TLabel")
        if bajada:
            self.bajada.pack(anchor="w")
        derecha = tk.Frame(fila, background=VENTANA)
        derecha.pack(side="right")
        return derecha

    def tareas(self, padre, opciones, variable, al_elegir):
        """Selector de tareas. `opciones`: [(clave, ícono, texto)]; `variable` guarda la clave elegida. Si la ventana se
        angosta y no entra, va sin íconos: el texto no se corta."""
        ttk, px = self.ttk, self.px
        carril = ttk.Frame(padre, style="Carril.TFrame", padding=px(3))
        solapas = []
        for clave, icono, texto in opciones:
            solapas.append((texto, ttk.Radiobutton(
                carril, text="  " + texto, value=clave, variable=variable, command=al_elegir,
                style="Tarea.TRadiobutton", compound="left",
                image=(self.icono(icono, TEXTO_2, acento=TEXTO_2), "selected", self.icono(icono)))))
            solapas[-1][1].pack(side="left")
        carril.update_idletasks()
        entero, angosto = carril.winfo_reqwidth(), [False]

        def acomodar(_=None):
            otros = sum(h.winfo_reqwidth() + px(16) for h in padre.winfo_children() if h is not carril)
            antes, angosto[0] = angosto[0], padre.winfo_width() < otros + entero + px(16)
            if antes != angosto[0]:
                for texto, solapa in solapas:
                    solapa.configure(text=texto if angosto[0] else "  " + texto, compound="text" if angosto[0] else "left",
                                     style="Angosta.Tarea.TRadiobutton" if angosto[0] else "Tarea.TRadiobutton")
        padre.bind("<Configure>", acomodar, add="+")
        return carril

    def tarjeta(self, padre, relleno: int = 20):
        """Superficie blanca con esquinas redondeadas; adentro van los estilos "EnTarjeta"."""
        return self.ttk.Frame(padre, style="Tarjeta.TFrame", padding=self.px(relleno + 6))

    def traslado(self, padre, de: tuple[str, str], para: tuple[str, str], reparto: tuple[int, int] = (1, 1),
                 alto: int = 0, suelto: bool = False):
        """`suelto`: sin tarjeta alrededor, para adentro de un diálogo, que ya es blanco."""
        return Traslado(self, padre, de, para, reparto, alto, suelto)

    def hundido(self, padre):
        """Recuadro para lo que no se escribe a mano (el supertexto, la lista de links, un nombre que sale solo)."""
        return self.ttk.Frame(padre, style="Hundido.TFrame", padding=(self.px(12), self.px(8)))

    def campo(self, padre, texto: str, variable, arriba: int = 0):
        """Nombre chico arriba y campo abajo. Devuelve (campo, fila): en la fila entra un botón a la derecha."""
        nombre = self.ttk.Label(padre, text=texto, style="Campo.EnTarjeta.TLabel")
        nombre.pack(anchor="w", pady=(self.px(arriba), self.px(6)))
        fila = self.tk.Frame(padre, background=SUPERFICIE)
        fila.pack(fill="x")
        entrada = self.ttk.Entry(fila, textvariable=variable, font="TkDefaultFont")
        entrada.pack(side="left", fill="x", expand=True)
        return entrada, fila

    def interruptor(self, padre, texto: str, variable, icono: str = ""):
        """Sí o no, con casilla."""
        fila = self.tk.Frame(padre, background=SUPERFICIE)
        c = self.ttk.Checkbutton(fila, text="  " + texto, variable=variable, compound="left",
                                 style="Interruptor.TCheckbutton",
                                 image=(self.casilla(), "selected", self.casilla(True), "active", self.casilla(encima=True)))
        c.pack(side="left")
        if icono:
            self.ttk.Label(fila, image=self.icono(icono, TEXTO_2, 20), style="EnTarjeta.TLabel").pack(side="left", padx=self.px(4))
        return fila

    def boton(self, padre, texto: str, icono: str, orden, estilo: str = "TButton"):
        """Botón con su ícono en el color que le toca a cada estado; sin ícono, `icono=""`."""
        if not icono:
            return self.ttk.Button(padre, text=texto, style=estilo, command=orden)
        color = self.ac.sobre if estilo == "Principal.TButton" else TEXTO
        return self.ttk.Button(padre, text=(" " + texto) if texto else "", compound="left", style=estilo, command=orden,
                               image=(self.icono(icono, color), "disabled", self.icono(icono, TEXTO_APAGADO)))

    def resultado(self, padre, titulo: str, **opciones):
        return Resultado(self, padre, titulo, **opciones)

    def planilla(self, padre, **opciones):
        return Planilla(self, padre, **opciones)

    def vestir_texto(self, cuadro, fondo: str | None = None):
        """Cuadro de texto largo (salida, comandos)."""
        fondo = fondo or SUPERFICIE
        elegido = mezclar(self.ac.lleno, fondo, 0.28)
        cuadro.configure(background=fondo, foreground=DATO, insertbackground=TEXTO, font=self.letra("dato"),
                         selectbackground=elegido, selectforeground=TEXTO, inactiveselectbackground=elegido,
                         relief="flat", borderwidth=0, highlightthickness=0, padx=0, pady=0)

    def vestir_menu(self, menu):
        """Menú del sistema con los colores de la familia: lo usa `menu` donde una ventana propia no se porta como menú."""
        menu.configure(background=SUPERFICIE, foreground=TEXTO, activebackground=self.ac.suave, activeforeground=TEXTO,
                       disabledforeground=TEXTO_2, relief="flat", borderwidth=1, activeborderwidth=0,
                       font=self.letra("cuerpo"))
        return menu

    def dialogo(self, titulo: str, ancho: int = 440, padre=None, **opciones):
        return Dialogo(self, titulo, ancho, padre, **opciones)

    def avisar(self, cual: str, titulo: str, texto: str, cerrar: str, padre=None):
        """Aviso con un solo botón. `cual`: el nodo ("aviso", "problema" o un ícono), o el nombre de un programa para
        que vaya su marca. Los renglones "1. …" van numerados."""
        self._cartel(cual, titulo, texto, ((cerrar, True),), padre)

    def preguntar(self, cual: str, titulo: str, texto: str, si: str, no: str, padre=None) -> bool:
        """Pregunta de sí o no, en el mismo orden que Windows. Escape y la cruz son "no"."""
        return self._cartel(cual, titulo, texto, ((si, True), (no, False)), padre)

    def _cartel(self, cual, titulo, texto, botones, padre) -> bool:
        px, tk, ttk = self.px, self.tk, self.ttk
        largo = 400 if re.search(r"^1\. ", texto, re.M) else 360
        d = self.dialogo(titulo, 420, padre)
        medio = (px(44) - self.font.Font(font="TkDefaultFont").metrics("linespace")) // 2
        respuesta = [False]

        def contestar(valor):
            respuesta[0] = valor
            d.cerrar()
        for rotulo, valor in reversed(botones):
            d.boton(rotulo, lambda v=valor: contestar(v), principal=valor)
        d.cuerpo.columnconfigure(1, weight=1)
        dibujo = self.marca(cual, 44) if cual in ACENTOS else self.nodo(cual, 44)
        ttk.Label(d.cuerpo, image=dibujo, style="EnTarjeta.TLabel").grid(row=0, column=0, sticky="n", padx=(0, px(16)))
        lado = tk.Frame(d.cuerpo, background=SUPERFICIE)
        lado.grid(row=0, column=1, sticky="nw")
        for i, parrafo in enumerate(texto.split("\n\n")):
            renglones = parrafo.split("\n")
            pasos = [re.match(r"(\d+)\. (.*)", r) for r in renglones]
            if all(pasos):
                Hilo(self, lado, [p.group(2) for p in pasos], ancho=largo - 36).marco.pack(anchor="w", pady=(px(14), px(2)))
            else:       # el primer renglón, a la altura del medio del dibujo
                ttk.Label(lado, text=parrafo, style="EnTarjeta.TLabel", wraplength=px(largo), justify="left"
                          ).pack(anchor="w", pady=(px(12) if i else medio, 0))
        if cual in ("aviso", "problema") or len(botones) > 1:
            self.ventana.bell()          # como los del sistema, que suenan
        d.abrir()
        return respuesta[0]

    def menu(self, control, grupos, **opciones):
        """Menú que cuelga de un control. `grupos`: [[Opcion]]; una Opcion sin orden es el título de su grupo."""
        if sys.platform != "darwin":
            return Desplegable(self, control, grupos, **opciones)
        menu = self.vestir_menu(self.tk.Menu(self.ventana, tearoff=0))
        for i, grupo in enumerate(grupos):
            if i:
                menu.add_separator()
            for o in grupo:
                dibujo = {"image": self.icono(o.icono), "compound": "left"} if o.icono else {}
                menu.add_command(label=o.texto, command=o.orden or (lambda: None), state="normal" if o.orden else "disabled", **dibujo)
        menu.tk_popup(control.winfo_rootx(), control.winfo_rooty() + control.winfo_height())
        return menu

    def pista(self, control, texto):
        """Aclaración que aparece al dejar el mouse quieto encima (texto, o función que lo devuelve)."""
        return Pista(self, control, texto)


class Hilo:
    """Unos pocos renglones unidos por el hilo, para un diálogo: los pasos de la ayuda, lo que falta instalar. Sin nodos,
    van numerados."""

    def __init__(self, tema: Tema, padre, renglones, nodo: str = "", ancho: int = 344):
        px, tk = tema.px, tema.tk
        self.tema, self.nodos = tema, [nodo] * len(renglones)
        self.marco = tk.Frame(padre, background=SUPERFICIE)
        self.lienzo = tk.Canvas(self.marco, width=px(24), height=1, background=SUPERFICIE, highlightthickness=0, borderwidth=0)
        self.lienzo.grid(row=0, column=0, rowspan=len(renglones), sticky="ns", padx=(0, px(10)))
        self.textos = []
        for i, renglon in enumerate(renglones):
            self.textos.append(tema.ttk.Label(self.marco, text=renglon, style="EnTarjeta.TLabel", wraplength=px(ancho), justify="left"))
            self.textos[-1].grid(row=i, column=1, sticky="w", pady=(px(10) if i else px(2), px(2)))
        self.marco.bind("<Configure>", self._dibujar)

    def mostrar(self, cual: str, i: int | None = None):
        """Cambia un nodo, o todos."""
        self.nodos = [cual if i in (None, n) else viejo for n, viejo in enumerate(self.nodos)]
        self._dibujar()

    def _dibujar(self, _=None):
        l, px = self.lienzo, self.tema.px
        l.delete("all")
        medio = self.tema.font.Font(font="TkDefaultFont").metrics("linespace") // 2
        alturas = [t.winfo_y() + medio for t in self.textos]
        l.create_line(px(12), alturas[0], px(12), alturas[-1], fill=LINEA, width=px(2))
        for n, (y, nodo) in enumerate(zip(alturas, self.nodos), 1):
            l.create_image(px(12), y, image=self.tema.nodo(nodo, 20) if nodo else self.tema.circulo())
            if not nodo:
                l.create_text(px(12), y, text=str(n), fill=self.tema.ac.firme, font=self.tema.letra("chica", True))


class Dialogo:
    """Ventana hija de la familia: arriba, en blanco, lo que se lee o se completa (`cuerpo`); abajo, los botones, el
    principal a la derecha. Escape y la cruz la cierran, Enter hace lo del botón principal.

        d = tema.dialogo("Título"); ... d.cuerpo ...; d.boton("Aceptar", aceptar, principal=True); d.abrir(campo)"""

    def __init__(self, tema: Tema, titulo: str, ancho: int = 440, padre=None, alto: int = 0, margen: int = 24):
        tk, px = tema.tk, tema.px
        self.tema, self.padre = tema, padre or tema.ventana
        self.resizable = bool(alto)
        self.tamano = (px(ancho), px(alto)) if alto else None
        v = self.ventana = tk.Toplevel(self.padre, background=SUPERFICIE)
        v.withdraw()
        v.title(titulo)
        v.minsize(px(min(ancho, 420)) if alto else px(ancho), px(min(alto, 320)) if alto else 1)
        # Hija de una ventana oculta no se vería nunca: el primer arranque pregunta el idioma con la principal escondida
        if self.padre.winfo_viewable():
            v.transient(self.padre)
        self.puede_cerrar = lambda: True
        self._principal = None
        self.pie = tk.Frame(v, background=VENTANA, padx=px(margen), pady=px(14))
        self.cuerpo = tk.Frame(v, background=SUPERFICIE, padx=px(margen), pady=px(margen))
        self.cuerpo.pack(fill="both", expand=True)
        v.protocol("WM_DELETE_WINDOW", self.cerrar)
        v.bind("<Escape>", self.cerrar)
        for tecla in ("<Return>", "<KP_Enter>"):
            v.bind(tecla, self._entrar)
        v.bind("<Left>", lambda e: self._pasar(e, -1))
        v.bind("<Right>", lambda e: self._pasar(e, 1))

    def boton(self, texto: str, orden, principal: bool = False):
        """De derecha a izquierda: el primero que se pide queda en la punta."""
        primero = not self.pie.winfo_children()
        if primero:
            self.pie.pack(side="bottom", fill="x", before=self.cuerpo)
            self.tema.tk.Frame(self.ventana, background=LINEA, height=max(1, self.tema.px(1))
                               ).pack(side="bottom", fill="x", before=self.cuerpo)
        b = self.tema.ttk.Button(self.pie, text=texto, command=orden, style="Principal.TButton" if principal else "TButton")
        b.pack(side="right", fill="y", padx=(0, 0 if primero else self.tema.px(10)))
        if principal:
            self._principal = b
        return b

    def _botones(self):
        return [b for b in reversed(self.pie.winfo_children()) if b.winfo_class() == "TButton"]

    def _pasar(self, evento, cuanto):
        """Con las flechas se va de un botón a otro, como en los avisos de Windows."""
        botones = self._botones()
        if evento.widget in botones:
            botones[(botones.index(evento.widget) + cuanto) % len(botones)].focus_set()

    def _entrar(self, evento):
        b = evento.widget if evento.widget in self._botones() else self._principal
        if b is not None and "disabled" not in b.state():
            b.invoke()
        return "break"

    def cerrar(self, _=None):
        if self.puede_cerrar():
            self.ventana.destroy()

    def abrir(self, foco=None):
        """La centra sobre su ventana (o en la pantalla), la muestra y espera a que se cierre."""
        v, p = self.ventana, self.padre
        v.update_idletasks()
        x0, y0, x1, y1 = self.tema.pantalla(p)
        w, h = self.tamano or (max(v.winfo_reqwidth(), v.minsize()[0]), max(v.winfo_reqheight(), v.minsize()[1]))
        barra = self.tema.px(40)                                    # el título de la ventana
        w, h = min(w, x1 - x0), min(h, y1 - y0 - barra)
        if p.winfo_viewable():
            x, y = p.winfo_rootx() + (p.winfo_width() - w) // 2, p.winfo_rooty() + (p.winfo_height() - h) // 3
        else:
            x, y = x0 + (x1 - x0 - w) // 2, y0 + (y1 - y0 - h) // 2
        x, y = max(x0, min(x, x1 - w)), max(y0, min(y, y1 - h - barra))
        # sin tamaño fijo cuando no se puede estirar: crece sola si aparece un mensaje largo
        v.geometry((f"{w}x{h}" if self.tamano else "") + ubicar(x, y))
        v.resizable(self.resizable, self.resizable)
        antes, con_foco = v.grab_current(), v.focus_get()
        v.deiconify()
        v.wait_visibility()
        v.grab_set()
        (foco or v).focus_set()
        v.wait_window(v)
        # De vuelta en la ventana de abajo, tal como estaba: si era otro diálogo, sigue siendo el único que responde
        try:
            if antes is not None and antes.winfo_exists():
                antes.grab_set()
            if con_foco is not None and con_foco.winfo_exists():
                con_foco.focus_set()
        except self.tema.tk.TclError:
            pass                                                    # el programa se cerró mientras tanto


class Opcion(NamedTuple):
    """Un renglón de un menú o de una lista que se despliega."""
    texto: str
    orden: object = None         # qué hace; sin orden es un título
    icono: str = ""
    detalle: str = ""            # segundo renglón, en gris


class Desplegable:
    """Lo que cuelga de un control y se cierra al elegir: el menú y la lista de recientes.

    Se porta como un menú del sistema: flechas, Inicio, Fin, Enter y espacio; Escape, un clic afuera o irse a otro
    programa lo cierran sin hacer nada. Si no entra en la pantalla se aprieta y, si tampoco, se desplaza."""

    def __init__(self, tema: Tema, control, grupos, ancho: int = 0, arriba: bool = True, derecha: bool = True,
                 elegida: int | None = None):
        tk, px = tema.tk, tema.px
        self.tema, self.control = tema, control
        self.opciones = [o for g in grupos for o in g]
        v = self.ventana = tk.Toplevel(control, background=BORDE)
        v.withdraw()
        v.overrideredirect(True)
        self.lienzo = tk.Canvas(v, background=SUPERFICIE, highlightthickness=0, borderwidth=0, takefocus=True)
        self.barra = tema.ttk.Scrollbar(v, command=self.lienzo.yview)
        x0, y0, x1, y1 = tema.pantalla(control)
        cx, cy, cw, ch = control.winfo_rootx(), control.winfo_rooty(), control.winfo_width(), control.winfo_height()
        hueco, uno = px(4), max(1, px(1))
        lugar_arriba, lugar_abajo = cy - hueco - y0, y1 - (cy + ch + hueco)
        # Lo más cómodo que entre arriba o abajo del control sin taparlo; si no hay caso, lo que entre en la pantalla
        for aire, lugar in ((7, 0), (6, 0), (5, 0), (4, 0), (5, 1), (3, 1)):
            medidas = self._medir(grupos, aire, ancho)
            if medidas[1] + 2 * uno <= (y1 - y0 if lugar else max(lugar_arriba, lugar_abajo)):
                break
        w, h = medidas
        alto = min(h, y1 - y0 - 2 * uno)
        total = alto + 2 * uno
        orden = ((cy - hueco - total, lugar_arriba), (cy + ch + hueco, lugar_abajo))
        y = next((y for y, lugar in (orden if arriba else orden[::-1]) if total <= lugar), cy)
        y = max(y0, min(y, y1 - total))         # la ventana puede asomar fuera de la pantalla
        corre = alto < h
        self.lienzo.configure(width=w, height=alto, scrollregion=(0, 0, w, h), yscrollincrement=1)
        self.lienzo.pack(side="left", padx=(uno, 0 if corre else uno), pady=uno)
        if corre:
            self.lienzo.configure(yscrollcommand=self.barra.set)
            self.barra.pack(side="right", fill="y", padx=(px(4), px(4)), pady=px(6))
            v.configure(background=SUPERFICIE)
        self.actual = None
        self._dibujar(w)
        v.update_idletasks()
        ancho_total = v.winfo_reqwidth()
        v.geometry(ubicar(max(x0, min(cx + cw - ancho_total if derecha else cx, x1 - ancho_total)), y))
        for evento, orden in (("<Motion>", self._sobre), ("<Leave>", self._afuera), ("<ButtonRelease-1>", self._soltar),
                              ("<MouseWheel>", lambda e: self._rueda(-e.delta / 120)),
                              ("<Button-4>", lambda e: self._rueda(-1)), ("<Button-5>", lambda e: self._rueda(1))):
            self.lienzo.bind(evento, orden)
        for tecla, orden in (("<Escape>", self.cerrar), ("<Up>", lambda e: self._mover(-1)),
                             ("<Down>", lambda e: self._mover(1)), ("<Home>", lambda e: self._mover(1, -1)),
                             ("<End>", lambda e: self._mover(-1, len(self.opciones))), ("<Return>", self._hacer),
                             ("<KP_Enter>", self._hacer), ("<space>", self._hacer), ("<Tab>", lambda e: "break"),
                             ("<Alt_L>", self.cerrar), ("<FocusOut>", self._perdio)):
            self.lienzo.bind(tecla, orden)
        v.bind("<ButtonPress>", self._apretar)
        self._antes = control.focus_get() or control
        if sys.platform == "win32":
            v.attributes("-topmost", True)
        esquinas_windows(v)
        v.deiconify()
        v.lift()
        v.wait_visibility()
        self.lienzo.focus_force()
        self.desde = time.monotonic()
        # Agarra también los clics de afuera; si otro programa lo impide, alcanza con los de esta ventana
        try:
            v.grab_set_global()
        except tk.TclError:
            v.grab_set()
        if elegida is not None:
            self._marcar(elegida)

    def _medir(self, grupos, aire, ancho):
        """Ubica cada renglón: self.lugares = [(y, alto)]. Devuelve el tamaño del menú."""
        px, letra = self.tema.px, self.tema.font.Font
        self.letra, chica = letra(font="TkDefaultFont"), letra(font=self.tema.letra("chica"))
        self.firme = letra(font=self.tema.letra("cuerpo", True))
        self.borde, self.margen = px(6), px(12)
        self.sangria = self.margen + (px(18 + 12) if any(o.icono for o in self.opciones) else 0)
        y, self.lugares, self.rayas, mas_ancho = self.borde, [], [], 0
        for g, grupo in enumerate(grupos):
            if g:
                self.rayas.append(y + px(aire) // 2 + px(1))
                y += px(aire) + px(3)
            for o in grupo:
                alto = (self.letra if o.orden else chica).metrics("linespace") + px(aire) * 2
                if o.detalle:
                    alto += chica.metrics("linespace")
                self.lugares.append((y, alto))
                y += alto
                mas_ancho = max(mas_ancho, (self.firme if o.detalle else self.letra).measure(o.texto), chica.measure(o.detalle))
        return max(ancho, mas_ancho + self.sangria + self.margen + 2 * self.borde), y + self.borde

    def _dibujar(self, w):
        tema, l, b = self.tema, self.lienzo, self.borde
        alto = max(a for (_, a), o in zip(self.lugares, self.opciones) if o.orden) if any(o.orden for o in self.opciones) else 1
        radio, an = tema.px(6), w - 2 * b

        def fondo():
            chico = Lienzo(2 * radio + 2)
            chico.redondeado(tema.ac.suave, 0, radio)
            return chico
        self.fondo = l.create_image(b, -9999, anchor="nw", image=tema._foto(
            ("desplegable", an, alto), fondo, (an - 2 * radio - 2, alto - 2 * radio - 2)))
        for y in self.rayas:
            l.create_line(b + self.margen, y, w - b - self.margen, y, fill=LINEA, width=max(1, tema.px(1)))
        sitio = an - self.sangria - self.margen
        for (y, a), o in zip(self.lugares, self.opciones):
            x = b + self.margen
            if not o.orden:
                l.create_text(x, y + a // 2, anchor="w", text=o.texto, fill=TEXTO_2, font=tema.letra("chica"))
                continue
            if o.icono:
                l.create_image(x, y + a // 2, anchor="w", image=tema.icono(o.icono, TEXTO, 18))
            x = b + self.sangria
            if o.detalle:
                medio = y + a // 2
                l.create_text(x, medio, anchor="sw", text=self._entra(o.texto, self.firme, sitio), fill=TEXTO, font=self.firme)
                l.create_text(x, medio, anchor="nw", fill=TEXTO_2, font=tema.letra("chica"),
                              text=self._entra(o.detalle, tema.font.Font(font=tema.letra("chica")), sitio))
            else:
                l.create_text(x, y + a // 2, anchor="w", text=o.texto, fill=TEXTO, font="TkDefaultFont")

    @staticmethod
    def _entra(texto, letra, sitio):
        """El final de una ruta larga: es la parte que la distingue."""
        if letra.measure(texto) <= sitio:
            return texto
        while texto and letra.measure("…" + texto) > sitio:
            texto = texto[1:]
        return "…" + texto

    # Elegir
    def _cual(self, evento):
        if not 0 <= evento.x < self.lienzo.winfo_width() or not 0 <= evento.y < self.lienzo.winfo_height():
            return None
        y = self.lienzo.canvasy(evento.y)
        return next((i for i, (y0, a) in enumerate(self.lugares) if y0 <= y < y0 + a and self.opciones[i].orden), None)

    def _marcar(self, i, a_la_vista=True):
        self.actual = i
        self.lienzo.coords(self.fondo, self.borde, self.lugares[i][0] if i is not None else -9999)
        if i is None or not a_la_vista:
            return
        (y, a), l = self.lugares[i], self.lienzo
        desde, alto = l.canvasy(0), l.winfo_height()
        if y - self.borde < desde:
            l.yview_scroll(round(y - self.borde - desde), "units")
        elif y + a + self.borde > desde + alto:
            l.yview_scroll(round(y + a + self.borde - desde - alto), "units")

    def _mover(self, cuanto, desde=None):
        n = len(self.opciones)
        i = desde if desde is not None else self.actual if self.actual is not None else (-1 if cuanto > 0 else n)
        for _ in range(n):
            i = (i + cuanto) % n
            if self.opciones[i].orden:
                self._marcar(i)
                break
        return "break"

    def _rueda(self, pasos):
        if self.lienzo.yview() != (0.0, 1.0):
            self.lienzo.yview_scroll(round(pasos * self.tema.px(48)), "units")

    def _sobre(self, evento):
        self._marcar(self._cual(evento), False)

    def _afuera(self, _):
        self._marcar(None)

    def _soltar(self, evento):
        i = self._cual(evento)
        # Con poco lugar el menú cae sobre su botón: el segundo clic de un doble clic no elige nada
        if i is not None and time.monotonic() - self.desde > .3:
            self._marcar(i, False)
            self._hacer()

    def _hacer(self, _=None):
        if self.actual is None:
            return "break"
        orden = self.opciones[self.actual].orden
        self.cerrar()
        self.control.after_idle(orden)      # con el menú ya cerrado, por si abre otra ventana
        return "break"

    # Cerrar
    def _apretar(self, evento):
        v = self.ventana
        x, y = evento.x_root - v.winfo_rootx(), evento.y_root - v.winfo_rooty()
        if not (0 <= x < v.winfo_width() and 0 <= y < v.winfo_height()):
            self.cerrar()

    def _perdio(self, _):
        """Se fue a otra ventana. El foco puede pasar por la barra de desplazamiento, que es de acá."""
        def mirar():
            if self.ventana.winfo_exists() and str(self.ventana.focus_displayof() or "").find(str(self.ventana)) != 0:
                self.cerrar(devolver=False)
        if self.ventana.winfo_exists():
            self.ventana.after(1, mirar)

    def cerrar(self, _=None, devolver=True):
        """Devuelve el teclado a donde estaba antes de destruir la ventana: si no, el sistema elige a quién dárselo."""
        if self.ventana.winfo_exists():
            self.ventana.grab_release()
            self.lienzo.unbind("<FocusOut>")
            if self._antes.winfo_exists():
                (self._antes.focus_force if devolver else self._antes.focus_set)()
            self.ventana.destroy()
        return "break"


def esquinas_windows(ventana):
    """Windows 11: le redondea las esquinas y le pone sombra a una ventana sin marco. En los demás queda recta."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        ventana.update_idletasks()
        user32, dwm = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")
        user32.GetParent.restype, user32.GetParent.argtypes = wintypes.HWND, [wintypes.HWND]
        dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        manija, chicas = user32.GetParent(ventana.winfo_id()) or ventana.winfo_id(), ctypes.c_int(3)
        dwm.DwmSetWindowAttribute(manija, 33, ctypes.byref(chicas), ctypes.sizeof(chicas))   # DWMWCP_ROUNDSMALL
    except (AttributeError, OSError):
        pass


class Pista:
    """Cartel chico al dejar el mouse quieto medio segundo encima de un control. `texto`: lo que dice, o una función que
    lo devuelve ("" para que no salga nada). Sin texto, `atar` la pone en tramos de un cuadro de texto."""

    def __init__(self, tema: Tema, control, texto=None):
        self.tema, self.control, self.texto = tema, control, texto
        self.ventana = self._turno = None
        self._tramo = texto is None
        if not self._tramo:
            control.bind("<Enter>", lambda e: self._esperar(e, texto), add="+")
            control.bind("<Leave>", self.ocultar, add="+")
        control.bind("<ButtonPress>", self.ocultar, add="+")
        control.bind("<Destroy>", self.ocultar, add="+")

    def atar(self, etiqueta: str, texto):
        self.control.tag_bind(etiqueta, "<Enter>", lambda e: self._esperar(e, texto))
        self.control.tag_bind(etiqueta, "<Leave>", self.ocultar)

    def _esperar(self, evento, texto):
        self.ocultar()
        self.texto, self._donde = texto, (evento.x_root, evento.y_root)
        self._turno = self.control.after(500, self._mostrar)

    def _mostrar(self):
        self._turno = None
        texto = self.texto() if callable(self.texto) else self.texto
        if not texto:
            return
        tema, px, c = self.tema, self.tema.px, self.control
        v = self.ventana = tema.tk.Toplevel(c, background=TEXTO)
        v.wm_overrideredirect(True)
        tema.tk.Label(v, text=texto, background=TEXTO, foreground="#FFFFFF", font=tema.letra("chica"),
                      padx=px(10), pady=px(6)).pack()
        v.update_idletasks()
        x, y = (self._donde[0], self._donde[1] + px(18)) if self._tramo else (
            c.winfo_rootx(), c.winfo_rooty() + c.winfo_height() + px(6))
        x0, _, x1, y1 = tema.pantalla(c)
        if y + v.winfo_reqheight() > y1:        # no entra abajo: va arriba
            y = (self._donde[1] if self._tramo else c.winfo_rooty()) - v.winfo_reqheight() - px(6)
        v.wm_geometry(ubicar(max(x0, min(x, x1 - v.winfo_reqwidth() - 8)), y))

    def ocultar(self, _=None):
        if self._turno:
            self.control.after_cancel(self._turno)
        if self.ventana:
            self.ventana.destroy()
        self.ventana = self._turno = None


class Giro:
    """Un nodo que cambia de estado y gira mientras dura "marcha". `poner(imagen)` lo dibuja donde corresponda."""

    def __init__(self, tema: Tema, control, poner, lado: int = 44):
        self.tema, self.control, self.poner, self.lado, self._turno = tema, control, poner, lado, None
        control.bind("<Destroy>", lambda _: self._parar(), add="+")

    def _parar(self):
        if self._turno:
            self.control.after_cancel(self._turno)
            self._turno = None

    def mostrar(self, cual: str):
        self._parar()
        self.poner(self.tema.nodo(cual, self.lado))
        if cual == "marcha":
            self._girar(0)

    def _girar(self, cuadro: int):
        self.poner(self.tema.nodo("marcha", self.lado, cuadro))
        self._turno = self.control.after(110, self._girar, (cuadro + 1) % CUADROS)


class Traslado:
    """La tarjeta de arriba: de dónde sale (`self.de`), a dónde va (`self.para`) y en el medio el paso."""

    LADO = 44

    def __init__(self, tema: Tema, padre, de, para, reparto, alto=0, suelto=False):
        tk, px = tema.tk, tema.px
        self.tema = tema
        self.marco = tk.Frame(padre, background=SUPERFICIE) if suelto else tema.tarjeta(padre, 20)
        self.marco.rowconfigure(1, weight=1, minsize=px(alto))   # el mismo alto en todas las tareas: los botones no saltan
        self.titulares = []
        for columna, (nexo, que), peso in ((0, de, reparto[0]), (2, para, reparto[1])):
            self.marco.columnconfigure(columna, weight=peso, uniform="lados")
            titulo = tk.Frame(self.marco, background=SUPERFICIE)
            titulo.grid(row=0, column=columna, sticky="w", pady=(0, px(14)))
            partes = (tema.ttk.Label(titulo, text=nexo, style="Nexo.EnTarjeta.TLabel"),
                      tema.ttk.Label(titulo, text=que, style="Titular.EnTarjeta.TLabel"))
            partes[0].pack(side="left", padx=(0, px(6)))
            partes[1].pack(side="left")
            self.titulares.append(partes)
        self.de, self.para = tk.Frame(self.marco, background=SUPERFICIE), tk.Frame(self.marco, background=SUPERFICIE)
        self.de.grid(row=1, column=0, sticky="nsew")
        self.para.grid(row=1, column=2, sticky="nsew")
        # El hilo cruza a la altura del primer campo de cada lado: el paso queda justo entre los dos.
        # Se mide con un título y un campo de verdad: cada letra y cada escala dan un alto distinto.
        titulo, campo = tema.ttk.Label(self.marco, text="A", style="Campo.EnTarjeta.TLabel"), tema.ttk.Entry(self.marco)
        medio = titulo.winfo_reqheight() + px(6) + campo.winfo_reqheight() // 2
        titulo.destroy(), campo.destroy()
        ancho, lado = px(84), px(self.LADO)
        self.paso = tk.Canvas(self.marco, width=ancho, height=medio + lado // 2 + 1, background=SUPERFICIE,
                              highlightthickness=0, borderwidth=0)
        self.paso.create_line(0, medio, ancho, medio, fill=LINEA, width=px(2))
        self.nodo = self.paso.create_image(ancho // 2, medio)
        self.paso.grid(row=1, column=1, sticky="n")
        self._giro = Giro(tema, self.paso, lambda imagen: self.paso.itemconfigure(self.nodo, image=imagen), self.LADO)
        self.mostrar("ida")

    def titular(self, de: tuple[str, str], para: tuple[str, str]):
        for (nexo, que), textos in zip(self.titulares, (de, para)):
            nexo.configure(text=textos[0])
            que.configure(text=textos[1])

    def mostrar(self, cual: str):
        """ida, vuelta, marcha (gira mientras dura; es lo único que se mueve), bien, aviso o problema."""
        self._giro.mostrar(cual)


class Resultado:
    """La tarjeta de abajo: título, en qué anda el trabajo y la planilla (`self.planilla`)."""

    def __init__(self, tema: Tema, padre, titulo: str, **opciones):
        self.tema = tema
        aire = tema.px(Planilla.BARRA)
        self.marco = tema.tarjeta(padre)
        borde = tema.px(26)
        self.marco.configure(padding=(borde, borde, borde - aire, borde - tema.px(6)))
        arriba = tema.tk.Frame(self.marco, background=SUPERFICIE)
        arriba.pack(fill="x", pady=(0, tema.px(10)), padx=(0, aire))
        self.titulo = tema.ttk.Label(arriba, text=titulo, style="Seccion.TLabel")
        self.titulo.pack(side="left")
        self.estado = tema.ttk.Label(arriba, style="EnTarjeta.TLabel")
        self.estado.pack(side="right")
        self.planilla = Planilla(tema, self.marco, **opciones)
        self.planilla.marco.pack(fill="both", expand=True)

    def mostrar(self, cual: str, texto: str):
        """listo, marcha, bien, aviso o problema. El texto es solo para lo que el paso no dice con su dibujo: qué falta,
        qué está haciendo, qué salió mal, qué se puede hacer ahora. "Terminó bien" a secas no se escribe: va ""."""
        color = {"bien": BIEN, "aviso": AVISO, "problema": PROBLEMA, "marcha": self.tema.ac.firme}.get(cual, TEXTO_2)
        self.estado.configure(text=texto, foreground=color)


class Planilla:
    """Lo que se fue haciendo: texto con el hilo a la izquierda y un nodo por cada renglón que lo tiene.

    El nodo lo decide la etiqueta "nodo:<cual>" del renglón (ver Tema.nodo), así el texto queda limpio para copiar.
    `numerar(texto)` devuelve qué renglones llevan número en vez de dibujo (el primero es el 1): las órdenes de un
    supertexto, los links de una lista. Con `firme`, además, van en negrita."""

    LADOS = {"paso": 20, "renglon": 20, "titulo": 14}    # nodo de cada clase de renglón; en los de texto común, 16
    BALANZAS = 96, 48   # ancho de la balanza de un renglón: el normal y con la ventana angosta
    NOTA = 196      # columna de dónde quedó anotado; crece si hace falta
    BARRA = 14      # columna de la barra de desplazamiento: siempre reservada, para que el texto no salte

    def __init__(self, tema: Tema, padre, alto: int = 8, hundido: bool = False, numerar=None,
                 firme: bool = True, quiebre: str = "word"):
        tk, px = tema.tk, tema.px
        fondo = HUNDIDO if hundido else SUPERFICIE
        self.tema, self.fondo, self.numerar = tema, fondo, numerar
        self.marco = tk.Frame(padre, background=fondo)
        self.hilo = tk.Canvas(self.marco, width=px(36), height=1, background=fondo, highlightthickness=0, borderwidth=0)
        self.texto = tk.Text(self.marco, height=alto, width=20, wrap=quiebre, undo=False)
        tema.vestir_texto(self.texto, fondo)
        self.texto.configure(padx=0, pady=px(2), spacing1=px(2), spacing3=px(2))
        self.barra = tema.ttk.Scrollbar(self.marco, command=self.texto.yview,
                                        style="Hundido.Vertical.TScrollbar" if fondo == HUNDIDO else "Vertical.TScrollbar")
        self.texto.configure(yscrollcommand=self._corrio)
        self.marco.columnconfigure(1, weight=1)
        self.marco.columnconfigure(2, minsize=px(self.BARRA))
        self.marco.rowconfigure(0, weight=1)
        self.hilo.grid(row=0, column=0, sticky="ns")
        self.texto.grid(row=0, column=1, sticky="nsew")
        self._turno, self._numeros, self._paso, self.pasos_n = None, {}, None, 0
        # por cada renglón de lista: [nombre, por dónde se cortó, KB]
        self._nombres, self._letras, self._nota, self._sitio, self._balanza = [], {}, px(self.NOTA), 0, self.BALANZAS[0]
        self._pista = Pista(tema, self.texto)
        t = self.texto
        t.tag_configure("orden", spacing1=px(4), spacing3=px(4),
                        **({"foreground": TEXTO, "font": (tema.mono, -px(LETRA["dato"]), "bold")} if firme else {}))
        t.tag_configure("paso", font=tema.letra("cuerpo", True), foreground=TEXTO, spacing1=px(10))
        t.tag_configure("aclaracion", font=tema.letra("chica"), foreground=TEXTO_2)
        t.tag_configure("renglon", font=tema.letra("cuerpo"), foreground=TEXTO, spacing1=px(8), spacing3=px(6))
        t.tag_configure("con_detalle", spacing3=0)
        t.tag_configure("oculto", elide=True)
        t.tag_configure("detalle", font=tema.letra("chica"), foreground=TEXTO_2, spacing1=0, spacing3=px(6))
        for tono, color in (("bien", BIEN), ("aviso", AVISO), ("problema", PROBLEMA), ("nota", TEXTO_2)):
            t.tag_configure(tono, foreground=color)
        t.bind("<<Modified>>", self._cambio, add="+")
        t.bind("<Configure>", self._medir, add="+")

    # Escribir
    def escribir(self, renglon: str, tono: str = "", nodo: str = ""):
        """Agrega un renglón al final o, si hay un paso en marcha, adentro de ese paso."""
        t, antes = self.texto, str(self.texto.cget("state"))
        t.configure(state="normal")
        donde = f"fin{self._paso}" if self._paso is not None else "end-1c"
        t.insert(donde, renglon + "\n", tuple(x for x in (tono, f"nodo:{nodo}" if nodo else "") if x))
        t.see(donde)
        t.configure(state=antes)

    def limpiar(self):
        antes = str(self.texto.cget("state"))
        self.texto.configure(state="normal")
        self.texto.delete("1.0", "end")
        self.texto.configure(state=antes)
        for n in range(len(self._nombres)):
            self.texto.tag_delete(f"nombre{n}")
        self._nombres, self._nota = [], self.tema.px(self.NOTA)
        self._paso, self.pasos_n = None, 0

    def pasos(self, lista):
        """Los pasos que se van a hacer, todavía en espera: [(título, qué deja)]. Así la planilla nunca está vacía."""
        self.limpiar()
        t, antes = self.texto, str(self.texto.cget("state"))
        t.configure(state="normal")
        for i, (titulo, deja) in enumerate(lista):
            t.insert("end-1c", titulo + "\n", ("paso", f"cabeza{i}", "nodo:espera"))
            t.insert("end-1c", deja + "\n", ("aclaracion", f"deja{i}"))
            t.mark_set(f"fin{i}", "end-1c")
            t.mark_gravity(f"fin{i}", "left")
        for i in range(len(lista) - 1):
            t.mark_gravity(f"fin{i}", "right")
        t.mark_gravity(f"fin{len(lista) - 1}", "right")
        t.configure(state=antes)
        self.pasos_n = len(lista)

    def paso(self, i: int, cual: str):
        """Cambia el nodo de un paso. En "marcha" pasa a recibir los renglones que siguen."""
        t, antes = self.texto, str(self.texto.cget("state"))
        t.configure(state="normal")
        desde, hasta = t.tag_ranges(f"cabeza{i}")[:2]
        for n in ("espera", "marcha", "bien", "aviso", "problema"):
            t.tag_remove(f"nodo:{n}", desde, hasta)
        t.tag_add(f"nodo:{cual}", desde, hasta)
        if cual == "marcha":
            rango = t.tag_ranges(f"deja{i}")
            if rango:
                t.delete(rango[0], rango[1])
            self._paso = i
        elif self._paso == i:
            self._paso = None
        t.configure(state=antes)
        self._pedir()

    def renglon(self, cual: str, nombre: str, kb: float | None = None, nota: str = "", detalle: str = ""):
        """Un renglón de lista (Revisar repos): nodo, nombre y, a la derecha, balanza, peso y dónde quedó anotado.
        `detalle`: una aclaración abajo del nombre, por ejemplo por qué no se pudo. Un nombre que no entra se corta en
        el medio solo a la vista: entero está en la pista y al copiar."""
        t, antes = self.texto, str(self.texto.cget("state"))
        t.configure(state="normal")
        base = ("renglon", "con_detalle") if detalle else ("renglon",)
        n = len(self._nombres)
        self._nombres.append([nombre, None, kb])
        t.insert("end-1c", nombre, (*base, f"nodo:{cual}", f"nombre{n}"))
        t.insert("end-1c", "\t", base)
        if kb is not None:
            t.image_create("end-1c", image=self.tema.balanza(kb, self._balanza))
            for etiqueta in base:
                t.tag_add(etiqueta, "end-2c")
        t.insert("end-1c", f"\t{kb:.0f} KB" if kb is not None else "\t", base)
        t.insert("end-1c", f"\t{nota}\n", (*base, "nota"))
        if detalle:
            t.insert("end-1c", detalle + "\n", ("detalle",))
        self._pista.atar(f"nombre{n}", lambda: nombre if len(self._nombres) > n and self._nombres[n][1] else "")
        ancha = self._letra("renglon").measure(nota) + self.tema.px(4)
        if not n or ancha > self._nota:       # el primer renglón también: antes de él no había columnas que acomodar
            self._nota = max(self._nota, ancha)
            self._columnas()
        else:
            self._cortar(n)
        t.see("end")
        t.configure(state=antes)

    # Lista para elegir (el historial)
    def elegible(self, al_elegir):
        """Convierte la planilla en una lista: se elige con un clic o con las flechas. `al_elegir(i)` avisa cuál."""
        t, px = self.texto, self.tema.px
        self.elegida, self._al_elegir, self.filas_n = None, al_elegir, 0
        t.tag_configure("titulo", font=self.tema.letra("cuerpo", True), foreground=TEXTO, spacing1=px(9), spacing3=0,
                        lmargin1=px(8))
        t.tag_configure("bajo", font=self.tema.letra("chica"), foreground=TEXTO_2, spacing1=px(1), spacing3=px(9), lmargin1=px(8))
        t.tag_configure("elegida", background=self.tema.ac.suave)
        t.configure(state="disabled", cursor="arrow", insertwidth=0, spacing1=0, spacing3=0, takefocus=True)
        t.bindtags((str(t), str(t.winfo_toplevel()), "all"))       # sin las teclas y la selección de un texto
        t.bind("<Button-1>", lambda e: (t.focus_set(), self.elegir((int(t.index(f"@{e.x},{e.y}").split(".")[0]) - 1) // 2)))
        t.bind("<MouseWheel>", lambda e: t.yview_scroll(round(-e.delta / 120 * px(48)), "pixels"))
        t.bind("<Button-4>", lambda e: t.yview_scroll(-px(48), "pixels"))
        t.bind("<Button-5>", lambda e: t.yview_scroll(px(48), "pixels"))
        for tecla, cuanto in (("<Up>", -1), ("<Down>", 1), ("<Prior>", -6), ("<Next>", 6), ("<Home>", -10 ** 9), ("<End>", 10 ** 9)):
            t.bind(tecla, lambda e, k=cuanto: self.elegir(0 if self.elegida is None else self.elegida + k))

    def filas(self, lista):
        """[(título, detalle)], de arriba para abajo."""
        t = self.texto
        t.configure(state="normal")
        for titulo, detalle in lista:
            t.insert("end-1c", titulo + "\n", ("titulo", "nodo:version"), detalle + "\n", ("bajo",))
        if lista:
            t.delete("end-2c", "end-1c")
        t.configure(state="disabled")
        self.filas_n = len(lista)

    def elegir(self, i: int):
        t = self.texto
        if not self.filas_n:
            return
        i = max(0, min(i, self.filas_n - 1))
        for n, sale, entra in ((self.elegida, "nodo:elegida", "nodo:version"), (i, "nodo:version", "nodo:elegida")):
            if n is not None:
                t.tag_remove(sale, f"{2 * n + 1}.0", f"{2 * n + 1}.end")
                t.tag_add(entra, f"{2 * n + 1}.0", f"{2 * n + 1}.end")
        t.tag_remove("elegida", "1.0", "end")
        t.tag_add("elegida", f"{2 * i + 1}.0", f"{2 * i + 3}.0")
        t.see(f"{2 * i + 2}.0")
        t.see(f"{2 * i + 1}.0")
        self.elegida = i
        self._pedir()
        self._al_elegir(i)

    def _letra(self, etiqueta: str):
        """La letra de una etiqueta, para medir."""
        if etiqueta not in self._letras:
            self._letras[etiqueta] = self.tema.font.Font(font=self.texto.tag_cget(etiqueta, "font") or self.texto.cget("font"))
        return self._letras[etiqueta]

    def _columnas(self):
        """Acomoda las columnas de `renglon` al ancho del cuadro y a la nota más larga, y corta los nombres que no entran."""
        ancho, px = self.texto.winfo_width(), self.tema.px
        if ancho <= px(60) or not self._nombres:
            return
        antes, self._balanza = self._balanza, self.BALANZAS[ancho < px(700)]
        nota = ancho - self._nota
        kb = nota - px(18)
        balanza = max(kb - px(78 + self._balanza), px(96))
        self._sitio = balanza - px(16)
        self.texto.tag_configure("renglon", tabs=(balanza, "left", kb, "right", nota, "left"))
        for n, (nombre, corte, peso) in enumerate(self._nombres):
            if antes != self._balanza and peso is not None:
                self.texto.image_configure(f"{self._donde(n)}+{len(nombre) + bool(corte) + 1}c",
                                           image=self.tema.balanza(peso, self._balanza))
            self._cortar(n)

    def _donde(self, n: int) -> str:
        return str(self.texto.tag_ranges(f"nombre{n}")[0])

    def _cortar(self, n: int):
        """Deja a la vista el principio y el final de un nombre largo. El medio queda en el texto, escondido, y los tres
        puntos son un dibujo: así, al copiar, sale entero. Un link se corta después del sitio o, si no hay lugar para
        ver bien el final, que es el nombre del repo, después de "https://"."""
        nombre, corte, _ = self._nombres[n]
        medir, sitio = self._letra("renglon").measure, self._sitio
        nuevo = None
        if sitio and medir(nombre) > sitio:
            libre, total = sitio - self.tema.px(14), len(nombre)
            sitio_web = re.match(r"\w+://[^/]+/", nombre)
            principios = [sitio_web.end(), nombre.index("//") + 2] if sitio_web else [min(total // 3, 12)]
            principio = next((k for k in principios if medir(nombre[:k]) <= libre * 0.45), principios[-1])
            libre -= medir(nombre[:principio])
            menos, mas = principio + 1, total      # desde dónde se ve el final
            while menos < mas:
                medio = (menos + mas) // 2
                menos, mas = (menos, medio) if medir(nombre[medio:]) <= libre else (medio + 1, mas)
            nuevo = (principio, menos)
        if nuevo == corte:
            return
        t, antes = self.texto, str(self.texto.cget("state"))
        t.configure(state="normal")
        desde = self._donde(n)
        if corte:
            t.delete(f"{desde}+{corte[0]}c")
            t.tag_remove("oculto", desde, f"{desde}+{len(nombre)}c")
        if nuevo:
            t.tag_add("oculto", f"{desde}+{nuevo[0]}c", f"{desde}+{nuevo[1]}c")
            t.image_create(f"{desde}+{nuevo[0]}c", image=self.tema.puntos(), align="baseline")
            for etiqueta in t.tag_names(desde):
                t.tag_add(etiqueta, f"{desde}+{nuevo[0]}c")
            t.tag_remove("oculto", f"{desde}+{nuevo[0]}c")
        self._nombres[n][1] = nuevo
        t.configure(state=antes)

    # Dibujar
    def _medir(self, _=None):
        ancho, px = self.texto.winfo_width(), self.tema.px
        if ancho > px(60):
            self.texto.tag_configure("paso", tabs=(ancho - px(2), "right"))
        self._columnas()
        self._pedir()

    def _corrio(self, desde, hasta):
        self.barra.set(desde, hasta)
        if float(desde) <= 0 and float(hasta) >= 1:
            self.barra.grid_remove()
        else:
            self.barra.grid(row=0, column=2, sticky="nse")
        self._pedir()

    def _cambio(self, _=None):
        t = self.texto
        if not t.edit_modified():
            return
        t.edit_modified(False)
        if self.numerar:
            self._leer()
        self._pedir()

    def _leer(self):
        """Etiqueta los renglones que llevan número; el texto no se toca."""
        t = self.texto
        for etiqueta in ("nodo:numero", "orden"):
            t.tag_remove(etiqueta, "1.0", "end")
        self._numeros = {}
        for cuenta, n in enumerate(self.numerar(t.get("1.0", "end-1c")), 1):
            self._numeros[n] = cuenta
            for etiqueta in ("nodo:numero", "orden"):
                t.tag_add(etiqueta, f"{n}.0", f"{n}.end")

    def _pedir(self):
        if self._turno is None:
            self._turno = self.texto.after_idle(self._dibujar)

    def _dibujar(self):
        self._turno = None
        t, h, px = self.texto, self.hilo, self.tema.px
        h.delete("all")
        nodos, n = [], int(t.index("@0,0").split(".")[0])
        ultimo = int(t.index("end-1c").split(".")[0])
        while n <= ultimo:
            caja = t.dlineinfo(f"{n}.0")
            if caja is None:
                if t.compare(f"{n}.0", ">", "@0,99999"):
                    break
            else:
                cual = next((e[5:] for e in t.tag_names(f"{n}.0") if e.startswith("nodo:")), "")
                if cual:
                    # al medio de la letra, sin contar el aire de arriba del renglón
                    propia = next((e for e in self.LADOS if e in t.tag_names(f"{n}.0")), None)
                    letra = self.tema.font.Font(font=t.tag_cget(propia, "font") if propia else t.cget("font"))
                    nodos.append((caja[1] + caja[4] - letra.metrics("ascent") * 0.36, cual,
                                  self._numeros.get(n), self.LADOS.get(propia, 16)))
            n += 1
        x = px(14)
        # el hilo: une todos los nodos; si hay más texto arriba o abajo de lo que se ve, sigue
        etiquetas = [e for e in t.tag_names() if e.startswith("nodo:")]
        if nodos or etiquetas:
            hay = lambda desde, hasta: any(t.tag_nextrange(e, desde, hasta) for e in etiquetas)
            arriba = 0 if hay("1.0", "@0,0 linestart") else (nodos[0][0] if nodos else None)
            abajo = t.winfo_height() if hay("@0,99999 lineend", "end") else (nodos[-1][0] if nodos else None)
            if arriba is not None and abajo is not None and abajo > arriba:
                h.create_line(x, arriba, x, abajo, fill=LINEA if self.fondo == SUPERFICIE else BORDE, width=px(2))
        for y, cual, numero, lado in nodos:
            if cual == "numero":
                h.create_image(x, y, image=self.tema.circulo())
                h.create_text(x, y, text=str(numero), fill=self.tema.ac.firme,
                              font=self.tema.letra("chica", True))
            else:
                h.create_image(x, y, image=self.tema.nodo(cual, lado))


# --- Medición -------------------------------------------------------------------------------------------------

def medir() -> list[tuple[str, float, float]]:
    """(par de colores, contraste, mínimo). Texto 4,5:1; íconos y contornos que delatan un control 3:1."""
    texto, dibujo = 4.5, 3.0
    pares = [
        ("texto sobre la ventana", TEXTO, VENTANA, texto),
        ("texto sobre tarjeta", TEXTO, SUPERFICIE, texto),
        ("texto secundario sobre la ventana", TEXTO_2, VENTANA, texto),
        ("texto secundario sobre tarjeta", TEXTO_2, SUPERFICIE, texto),
        ("tarea sin elegir sobre el carril", TEXTO_2, CARRIL, texto),
        ("salida y código sobre tarjeta", DATO, SUPERFICIE, texto),
        ("supertexto sobre su fondo", DATO, HUNDIDO, texto),
        ("texto de botón apagado", TEXTO_APAGADO, CARRIL, dibujo),
        ("base de los campos y nodo en espera", BORDE_FIRME, SUPERFICIE, dibujo),
        ("dibujo blanco sobre nodo bien", "#FFFFFF", BIEN, dibujo),
        ("dibujo blanco sobre nodo aviso", "#FFFFFF", AVISO, dibujo),
        ("dibujo blanco sobre nodo problema", "#FFFFFF", PROBLEMA, dibujo),
    ]
    for nombre, color in (("bien", BIEN), ("aviso", AVISO), ("problema", PROBLEMA)):
        pares += [(f"texto '{nombre}' sobre tarjeta", color, SUPERFICIE, texto),
                  (f"texto '{nombre}' sobre la ventana", color, VENTANA, texto)]
    for programa, ac in ACENTOS.items():
        pares += [
            (f"{programa}: marca sobre la ventana", ac.marca, VENTANA, dibujo),
            (f"{programa}: marca en la barra de tareas clara", ac.marca, "#EEF1F4", dibujo),
            (f"{programa}: marca en la barra de tareas oscura", ac.marca, "#202020", dibujo),
            (f"{programa}: dibujo blanco sobre la marca", "#FFFFFF", ac.marca, dibujo),
            (f"{programa}: texto sobre botón principal", ac.sobre, ac.lleno, texto),
            (f"{programa}: texto sobre botón principal, mouse encima", ac.sobre, ac.encima, texto),
            (f"{programa}: acento en marcha sobre la ventana", ac.firme, VENTANA, dibujo),
            (f"{programa}: foco contra la tarjeta", ac.firme, SUPERFICIE, dibujo),
            (f"{programa}: flecha y número sobre su círculo", ac.firme, ac.suave, texto),
            (f"{programa}: texto seleccionado", TEXTO, mezclar(ac.lleno, SUPERFICIE, 0.28), texto),
        ]
    return [(nombre, contraste(a, b), minimo) for nombre, a, b, minimo in pares]


if __name__ == "__main__":
    mal = 0
    for nombre, valor, minimo in medir():
        mal += valor < minimo
        print(f"{valor:5.2f}:1  (mínimo {minimo}:1)  {'ok ' if valor >= minimo else 'MAL'}  {nombre}")
    sys.exit(1 if mal else 0)
