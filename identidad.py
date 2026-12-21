"""identidad.py: identidad visual compartida entre dos herramientas hermanas (Mudanza y Chispita).

Este archivo es la familia: colores, tipografía, íconos y armado de ventana. Es autónomo (solo tkinter y la
biblioteca estándar, sin Pillow) y no sabe nada del programa que lo usa, así que se copia tal cual de una
herramienta a la otra; lo único que cambia entre las dos es el acento (ACENTOS) y la marca. La especificación,
con los contrastes medidos, está en docs/IDENTIDAD.md.

Los íconos se dibujan acá mismo, en una grilla de 24 con trazo de 2 y puntas redondeadas, como PNG con
transparencia armado a mano: así no hay archivos sueltos ni dependencias y salen nítidos en cualquier escala.

    python identidad.py                 mide los contrastes (sale con 1 si alguno no llega)
    python identidad.py --svg CARPETA   exporta los íconos en SVG
"""

from __future__ import annotations

import base64
import math
import struct
import sys
import zlib

# --- Colores --------------------------------------------------------------------------------------------------
FONDO = "#16181D"            # cuerpo de la ventana, y adentro de los campos
PANEL = "#20232B"            # cabecera y tarjetas
TEXTO = "#E8EAF0"
TEXTO_2 = "#9AA0AE"          # etiquetas, ayudas, barra de estado
BOTON = "#2A2E38"            # botones secundarios
BOTON_ENCIMA = "#363B48"
BOTON_APRETADO = "#242831"
BORDE = "#454B58"            # contorno de botones secundarios y tarjetas
BORDE_CAMPO = "#737B8E"      # contorno de los campos: 3:1 contra la tarjeta, porque es lo que los delata
TEXTO_APAGADO = "#808696"    # control que todavía no se puede usar
BIEN = "#4CD38A"
PROBLEMA = "#FF7A7A"
ACENTOS = {"mudanza": "#4FA3FF", "chispita": "#FFB547"}

RADIO = 8                    # esquinas de botones, campos, tarjetas y baldosas de íconos
GRILLA = 24                  # cuadro de los íconos
TRAZO = 2                    # grosor del trazo de los íconos, en unidades de la grilla
FUENTES = ("Segoe UI", "Inter", "Noto Sans", "DejaVu Sans")
FUENTES_MONO = ("Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Courier New")


def rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def mezclar(color: str, base: str, parte: float) -> str:
    """`parte` de `color` puesta sobre `base` (0 a 1)."""
    return "#" + "".join(f"{round(a * parte + b * (1 - parte)):02X}" for a, b in zip(rgb(color), rgb(base)))


def relleno_elegido(acento: str) -> str:
    """Relleno de la baldosa de un ícono seleccionado."""
    return mezclar(acento, PANEL, 0.22)


def contraste(a: str, b: str) -> float:
    """Contraste WCAG 2 entre dos colores (1 a 21)."""
    def luz(color):
        canales = [v / 255 for v in rgb(color)]
        r, g, b_ = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in canales]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_
    claro, oscuro = sorted((luz(a), luz(b)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


# --- Íconos ---------------------------------------------------------------------------------------------------
# Cada ícono es una lista de trazos en la grilla de 24: ("l", puntos) línea abierta, ("p", puntos) cerrada,
# ("c", cx, cy, r) círculo, ("r", x, y, ancho, alto, radio) rectángulo redondeado. Una línea de un solo punto
# repetido es un punto. Un ícono, un significado: antes de reusar uno para otra cosa, se dibuja otro.

def _engranaje(dientes=8, afuera=9.6, adentro=7.2) -> list[tuple[float, float]]:
    puntos, paso = [], 2 * math.pi / dientes
    for i in range(dientes):
        base = i * paso
        for r, corrimiento in ((adentro, -0.30), (afuera, -0.18), (afuera, 0.18), (adentro, 0.30)):
            a = base + corrimiento * paso
            puntos.append((12 + r * math.cos(a), 12 + r * math.sin(a)))
    return puntos


ICONOS = {
    # la marca de Mudanza: una caja de mudanza
    "caja": [("r", 3.5, 9, 17, 11, 2), ("l", [(3.8, 9), (6.5, 4.5), (17.5, 4.5), (20.2, 9)]),
             ("l", [(12, 4.5), (12, 9)]), ("l", [(10, 13), (14, 13)])],
    # la marca de Chispita: ejecuta órdenes escritas
    "consola": [("l", [(5, 7), (10, 12), (5, 17)]), ("l", [(12.5, 17), (19, 17)])],
    "mas": [("l", [(12, 5), (12, 19)]), ("l", [(5, 12), (19, 12)])],                             # crear algo nuevo
    "carpeta": [("p", [(3, 5.5), (9, 5.5), (11.2, 8.2), (21, 8.2), (21, 18.8), (3, 18.8)])],     # elegir una carpeta
    "abrir_afuera": [("l", [(10.5, 5), (5, 5), (5, 19), (19, 19), (19, 13.5)]),                  # abrir en el Explorador
                     ("l", [(12, 12), (19.5, 4.5)]), ("l", [(14, 4.5), (19.5, 4.5), (19.5, 10)])],
    "apaisado": [("r", 2.5, 6, 19, 12, 2.5), ("l", [(18, 12), (18, 12)])],                       # pantalla acostada
    "engranaje": [("p", _engranaje()), ("c", 12, 12, 2.8)],                                      # cambiar un ajuste
    "tilde": [("l", [(4.5, 12.5), (9.8, 17.8), (19.5, 6.8)])],                                   # terminó bien
    "alerta": [("p", [(12, 4), (21, 19.5), (3, 19.5)]), ("l", [(12, 10), (12, 14)]),
               ("l", [(12, 16.8), (12, 16.8)])],                                                 # hubo un problema
    "reloj": [("c", 12, 12, 8.8), ("l", [(12, 7.2), (12, 12), (15.2, 14)])],                     # trabajando
    "ejecutar": [("p", [(7.5, 5), (18.5, 12), (7.5, 19)])],                                      # correr los comandos
    "copiar": [("r", 8.5, 8.5, 12, 12, 2.5), ("l", [(4.8, 15.5), (3.5, 14.2), (3.5, 5), (5, 3.5),
                                                    (14.2, 3.5), (15.5, 4.8)])],                 # al portapapeles
    "guardar": [("p", [(4, 4), (16, 4), (20, 8), (20, 20), (4, 20)]),
                ("l", [(8, 20), (8, 13.5), (16, 13.5), (16, 20)]), ("l", [(8.5, 4), (8.5, 8), (13.5, 8), (13.5, 4)])],
    "bajar": [("l", [(12, 3.5), (12, 15)]), ("l", [(7, 10.2), (12, 15.2), (17, 10.2)]),          # traer un repo
              ("l", [(4, 16), (4, 20.5), (20, 20.5), (20, 16)])],
    "desplegar": [("l", [(5.5, 9), (12, 15.5), (18.5, 9)])],                                     # abrir una lista
    "menu": [("l", [(4, 6.5), (20, 6.5)]), ("l", [(4, 12), (20, 12)]), ("l", [(4, 17.5), (20, 17.5)])],
    "ayuda": [("c", 12, 12, 8.8), ("l", [(9.4, 9.8), (9.9, 8.3), (11.2, 7.4), (12.8, 7.4), (14.1, 8.3), (14.6, 9.8),
                                         (13.9, 11.2), (12.5, 12), (12, 13.4)]), ("l", [(12, 16.6), (12, 16.6)])],
    "capas": [("p", [(12, 3.5), (21, 8.3), (12, 13.1), (3, 8.3)]),                               # todas las versiones
              ("l", [(3, 12.4), (12, 17.2), (21, 12.4)]), ("l", [(3, 16.4), (12, 21.2), (21, 16.4)])],
}


def _segmentos(nombre: str) -> list[tuple[float, float, float, float]]:
    """El ícono como segmentos rectos cortos (los arcos, en pasos de 10 grados)."""
    lineas = []
    for trazo in ICONOS[nombre]:
        tipo = trazo[0]
        if tipo in ("l", "p"):
            puntos = list(trazo[1]) + ([trazo[1][0]] if tipo == "p" else [])
        elif tipo == "c":
            _, cx, cy, r = trazo
            puntos = [(cx + r * math.cos(math.radians(g)), cy + r * math.sin(math.radians(g))) for g in range(0, 361, 10)]
        else:
            _, x, y, an, al, r = trazo
            puntos = []
            for cx, cy, desde in ((x + an - r, y + r, -90), (x + an - r, y + al - r, 0),
                                  (x + r, y + al - r, 90), (x + r, y + r, 180)):
                puntos += [(cx + r * math.cos(math.radians(g)), cy + r * math.sin(math.radians(g)))
                           for g in range(desde, desde + 91, 10)]
            puntos.append(puntos[0])
        lineas += [(*puntos[i], *puntos[i + 1]) for i in range(len(puntos) - 1)]
    return lineas


def svg(nombre: str, color: str = "currentColor") -> str:
    """El mismo ícono en SVG, para la documentación o para otra herramienta."""
    partes = []
    for trazo in ICONOS[nombre]:
        if trazo[0] in ("l", "p"):
            p = " ".join(f"{x:.2f},{y:.2f}" for x, y in trazo[1])
            partes.append(f'<{"polyline" if trazo[0] == "l" else "polygon"} points="{p}"/>')
        elif trazo[0] == "c":
            partes.append('<circle cx="%s" cy="%s" r="%s"/>' % trazo[1:])
        else:
            partes.append('<rect x="%s" y="%s" width="%s" height="%s" rx="%s"/>' % trazo[1:])
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {GRILLA} {GRILLA}" fill="none" stroke="{color}" '
            f'stroke-width="{TRAZO}" stroke-linecap="round" stroke-linejoin="round">' + "".join(partes) + "</svg>\n")


class Lienzo:
    """Mapa de bits RGBA chico, dibujado por distancia al borde (de ahí salen los bordes suaves)."""

    def __init__(self, ancho: int, alto: int):
        self.ancho, self.alto = ancho, alto
        self.px = [[0.0, 0.0, 0.0, 0.0] for _ in range(ancho * alto)]

    def _mezclar(self, i: int, color: tuple, cobertura: float):
        if cobertura <= 0:
            return
        r, g, b, a = self.px[i]
        total = cobertura + a * (1 - cobertura)
        self.px[i] = [(c * cobertura + v * a * (1 - cobertura)) / total for c, v in zip(color, (r, g, b))] + [total]

    def redondeado(self, color: str, margen: float, radio: float, contorno: float | None = None):
        """Rectángulo redondeado a `margen` px del borde; con `contorno`, solo una raya de ese grosor hacia adentro."""
        c = rgb(color)
        cx, cy = self.ancho / 2, self.alto / 2
        bx, by = cx - margen, cy - margen
        for y in range(self.alto):
            for x in range(self.ancho):
                qx, qy = abs(x + 0.5 - cx) - (bx - radio), abs(y + 0.5 - cy) - (by - radio)
                d = math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - radio
                cob = min(max(0.5 - d, 0), 1)
                if contorno is not None:
                    cob -= min(max(0.5 - (d + contorno), 0), 1)
                self._mezclar(y * self.ancho + x, c, cob)

    def icono(self, nombre: str, color: str, x0: float, y0: float, lado: float):
        """El ícono en un cuadro de `lado` px con la esquina en (x0, y0)."""
        k, medio = lado / GRILLA, TRAZO / 2 * lado / GRILLA
        cerca = [math.inf] * (self.ancho * self.alto)
        for ax, ay, bx, by in _segmentos(nombre):
            ax, ay, bx, by = x0 + ax * k, y0 + ay * k, x0 + bx * k, y0 + by * k
            dx, dy = bx - ax, by - ay
            largo2 = dx * dx + dy * dy
            borde = medio + 1
            for y in range(max(0, int(min(ay, by) - borde)), min(self.alto, int(max(ay, by) + borde) + 1)):
                for x in range(max(0, int(min(ax, bx) - borde)), min(self.ancho, int(max(ax, bx) + borde) + 1)):
                    px, py = x + 0.5, y + 0.5
                    t = 0.0 if largo2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / largo2))
                    d = math.hypot(px - ax - t * dx, py - ay - t * dy)
                    i = y * self.ancho + x
                    if d < cerca[i]:
                        cerca[i] = d
        c = rgb(color)
        for i, d in enumerate(cerca):
            if d - medio < 0.5:
                self._mezclar(i, c, min(max(0.5 - (d - medio), 0), 1))

    def png(self, estirar: tuple[int, int] = (0, 0)) -> bytes:
        """El dibujo como PNG. `estirar` repite esa cantidad de veces la columna y la fila del medio."""
        filas, (de_mas_x, de_mas_y), medio = [], estirar, self.ancho // 2 * 4
        for y in range(self.alto):
            fila = b"".join(bytes((round(r), round(g), round(b), round(a * 255)))
                            for r, g, b, a in self.px[y * self.ancho:(y + 1) * self.ancho])
            fila = b"\x00" + fila[:medio] + fila[medio:medio + 4] * de_mas_x + fila[medio:]
            filas += [fila] * (1 + (de_mas_y if y == self.alto // 2 else 0))
        ancho, alto = self.ancho + de_mas_x, self.alto + de_mas_y

        def bloque(tipo: bytes, datos: bytes) -> bytes:
            return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos))
        return (b"\x89PNG\r\n\x1a\n" + bloque(b"IHDR", struct.pack(">IIBBBBB", ancho, alto, 8, 6, 0, 0, 0))
                + bloque(b"IDAT", zlib.compress(b"".join(filas))) + bloque(b"IEND", b""))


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


class Tema:
    """Viste una ventana de tkinter. Uso: tema = Tema(ventana, ACENTOS["mudanza"]) antes de crear los controles."""

    def __init__(self, ventana, acento: str):
        import tkinter as tk
        from tkinter import font, ttk
        self.tk, self.ttk = tk, ttk
        self.ventana, self.acento = ventana, acento
        self.escala = max(1.0, round(ventana.winfo_fpixels("1i") / 96 * 4) / 4)
        self._imagenes = {}   # tkinter no guarda referencia: si se pierden, el control queda vacío
        disponibles = {f.lower() for f in font.families(ventana)}
        elegir = lambda lista, reserva: next((f for f in lista if f.lower() in disponibles), reserva)
        self.fuente = elegir(FUENTES, font.nametofont("TkDefaultFont").actual("family"))
        self.mono = elegir(FUENTES_MONO, font.nametofont("TkFixedFont").actual("family"))
        for nombre in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont", "TkTooltipFont"):
            font.nametofont(nombre).configure(family=self.fuente, size=10)
        ventana.configure(background=FONDO)
        self._estilos()

    def px(self, n: float) -> int:
        """Medida en píxeles según la escala de la pantalla."""
        return round(n * self.escala)

    # Imágenes
    def _foto(self, clave, lienzo_fn, estirar=(0, 0)):
        if clave not in self._imagenes:
            datos = base64.b64encode(lienzo_fn().png(estirar))
            self._imagenes[clave] = self.tk.PhotoImage(master=self.ventana, data=datos, format="png")
        return self._imagenes[clave]

    def icono(self, nombre: str, color: str = TEXTO, lado: int = 18):
        """Ícono suelto, sin relleno."""
        def dibujar():
            l = Lienzo(self.px(lado), self.px(lado))
            l.icono(nombre, color, 0, 0, self.px(lado))
            return l
        return self._foto(("icono", nombre, color, lado), dibujar)

    def baldosa(self, nombre: str, lado: int = 34, elegido: bool = False, encima: bool = False):
        """Ícono de un interruptor: sin relleno, o relleno con contorno interior fino si está elegido."""
        def dibujar():
            s = self.px(lado)
            l = Lienzo(s, s)
            if elegido:
                l.redondeado(relleno_elegido(self.acento), 0, self.px(RADIO))
                l.redondeado(self.acento, self.px(2), self.px(RADIO) - self.px(2), max(1, self.px(1)))
            else:
                if encima:
                    l.redondeado(BOTON_ENCIMA, 0, self.px(RADIO))
                l.redondeado(BORDE_CAMPO, 0, self.px(RADIO), max(1, self.px(1)))
            lado_icono = self.px(lado - 12)
            m = (s - lado_icono) / 2
            l.icono(nombre, self.acento if elegido else TEXTO, m, m, lado_icono)
            return l
        return self._foto(("baldosa", nombre, lado, elegido, encima), dibujar)

    def marca(self, nombre: str, lado: int = 40, acento: str | None = None):
        """La marca de un programa: baldosa llena del acento con el ícono en oscuro. Solo para eso."""
        def dibujar():
            s = self.px(lado)
            l = Lienzo(s, s)
            l.redondeado(acento or self.acento, 0, s * RADIO / 40 if lado < 40 else self.px(RADIO))
            lado_icono = s * 0.66
            m = (s - lado_icono) / 2
            l.icono(nombre, FONDO, m, m, lado_icono)
            return l
        return self._foto(("marca", nombre, lado, acento or self.acento), dibujar)

    def _nueve(self, relleno: str, borde: str | None, grosor: float = 1, centro: tuple[int, int] = (200, 24)):
        """
        Rectángulo redondeado estirable: las esquinas quedan fijas y el resto se repite.
        Tk cubre el medio pegando copias del centro de la imagen una por una: con un centro de 2 px, una
        tarjeta grande son decenas de miles de copias y la ventana tarda segundos en abrir. Por eso el centro
        se entrega ya estirado a un tamaño parecido al del control (`centro`).
        """
        def dibujar():
            s = 2 * self.px(RADIO) + 4
            l = Lienzo(s, s)
            l.redondeado(relleno, 0, self.px(RADIO))
            if borde:
                l.redondeado(borde, 0, self.px(RADIO), max(1, self.px(grosor)))
            return l
        return self._foto(("nueve", relleno, borde, grosor, centro), dibujar, (self.px(centro[0]), self.px(centro[1])))

    # Estilos de los controles
    def _estilos(self):
        e = self.ttk.Style(self.ventana)
        e.theme_use("clam")
        ac = self.acento
        claro, hondo = mezclar("#FFFFFF", ac, 0.14), mezclar("#000000", ac, 0.12)
        borde_fijo = self.px(RADIO) + 1

        def elemento(nombre, base, *estados):
            # width y height: el mínimo del control no es el tamaño de la imagen estirada
            minimo = 2 * self.px(RADIO) + 4
            e.element_create(nombre, "image", base, *estados, border=borde_fijo, padding=0, sticky="nsew",
                             width=minimo, height=minimo)

        def envolver(nombre, adentro=None):
            return [(nombre, {"sticky": "nsew", **({"children": adentro} if adentro else {})})]

        # Fondos y textos
        e.configure(".", background=FONDO, foreground=TEXTO, font="TkDefaultFont", focuscolor=ac)
        e.configure("TLabel", background=FONDO, foreground=TEXTO)
        e.configure("Estado.TLabel", foreground=TEXTO_2, font=(self.fuente, 9))
        e.configure("EnTarjeta.TLabel", background=PANEL, foreground=TEXTO_2)
        e.configure("Seccion.TLabel", background=PANEL, foreground=TEXTO, font=(self.fuente, 10, "bold"))
        e.configure("Titulo.TLabel", background=PANEL, foreground=TEXTO, font=(self.fuente, 15, "bold"))
        e.configure("Bajada.TLabel", background=PANEL, foreground=TEXTO_2, font=(self.fuente, 9))
        e.configure("EnTarjeta.TFrame", background=PANEL)
        elemento("Hermanas.tarjeta", self._nueve(PANEL, BOTON, centro=(480, 200)))
        e.layout("Tarjeta.TFrame", envolver("Hermanas.tarjeta"))
        e.configure("Tarjeta.TFrame", background=FONDO)

        # Botones: el principal lleno del acento, los demás en gris
        etiqueta = [("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]
        elemento("Hermanas.boton", self._nueve(BOTON, BORDE), ("disabled", self._nueve(PANEL, BOTON)),
                 ("pressed", self._nueve(BOTON_APRETADO, BORDE)), ("focus", self._nueve(BOTON, ac, 2)),
                 ("active", self._nueve(BOTON_ENCIMA, BORDE)))
        elemento("Hermanas.principal", self._nueve(ac, None), ("disabled", self._nueve(PANEL, BOTON)),
                 ("pressed", self._nueve(hondo, None)), ("focus", self._nueve(ac, TEXTO, 2)),
                 ("active", self._nueve(claro, None)))
        for estilo, el in (("TButton", "Hermanas.boton"), ("Principal.TButton", "Hermanas.principal")):
            e.layout(estilo, envolver(el, etiqueta))
        # El fondo del botón asoma en las esquinas: sobre una tarjeta o la cabecera va "EnTarjeta.TButton".
        e.configure("TButton", background=FONDO, foreground=TEXTO, padding=(self.px(12), self.px(7)), anchor="center",
                    width=0)
        e.map("TButton", background=[], foreground=[("disabled", TEXTO_APAGADO)])
        e.configure("Principal.TButton", foreground=FONDO, font=(self.fuente, 10, "bold"),
                    padding=(self.px(16), self.px(8)))
        e.map("Principal.TButton", background=[], foreground=[("disabled", TEXTO_APAGADO)])
        e.configure("EnTarjeta.TButton", background=PANEL)
        e.configure("Icono.EnTarjeta.TButton", padding=self.px(7))   # botón de un ícono solo: siempre con `pista`

        # Botón destacado: contorno de acento para "acá está lo que esperabas" (sin parpadeos)
        elemento("Hermanas.destacado", self._nueve(BOTON, ac, 2), ("disabled", self._nueve(PANEL, BOTON)),
                 ("pressed", self._nueve(BOTON_APRETADO, ac, 2)), ("active", self._nueve(BOTON_ENCIMA, ac, 2)))
        e.layout("Destacado.TButton", envolver("Hermanas.destacado", etiqueta))

        # Listas y árboles
        e.layout("Treeview", [("Treeview.treearea", {"sticky": "nsew"})])
        e.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXTO, borderwidth=0,
                    rowheight=self.px(26))
        e.map("Treeview", background=[("selected", mezclar(ac, PANEL, 0.35))], foreground=[("selected", TEXTO)])
        e.configure("Treeview.Heading", background=BOTON, foreground=TEXTO_2, borderwidth=0, relief="flat",
                    padding=(self.px(6), self.px(5)))
        e.map("Treeview.Heading", background=[("active", BOTON_ENCIMA)])

        # Campos de texto
        def flecha():   # con aire a la derecha, para que no quede pegada al borde
            l = Lienzo(self.px(30), self.px(16))
            l.icono("desplegar", TEXTO, self.px(4), 0, self.px(16))
            return l
        e.element_create("Hermanas.flecha", "image", self._foto(("flecha",), flecha), sticky="")
        elemento("Hermanas.campo", self._nueve(FONDO, BORDE_CAMPO), ("disabled", self._nueve(PANEL, BORDE)),
                 ("focus", self._nueve(FONDO, ac, 2)))
        for estilo, dentro in (("TEntry", "Entry"), ("TCombobox", "Combobox")):
            hijos = [(dentro + ".padding", {"sticky": "nsew", "children": [(dentro + ".textarea", {"sticky": "nsew"})]})]
            if estilo == "TCombobox":
                hijos.insert(0, ("Hermanas.flecha", {"side": "right", "sticky": ""}))
            e.layout(estilo, envolver("Hermanas.campo", hijos))
            e.configure(estilo, foreground=TEXTO, fieldbackground=FONDO, background=PANEL, insertcolor=TEXTO,
                        selectbackground=mezclar(ac, PANEL, 0.35), selectforeground=TEXTO,
                        padding=(self.px(10), self.px(7)))
            e.map(estilo, foreground=[("disabled", TEXTO_APAGADO)], fieldbackground=[], background=[],
                  selectbackground=[("!focus", PANEL)])
        self.ventana.option_add("*TCombobox*Listbox.background", PANEL)
        self.ventana.option_add("*TCombobox*Listbox.foreground", TEXTO)
        self.ventana.option_add("*TCombobox*Listbox.selectBackground", mezclar(ac, PANEL, 0.35))
        self.ventana.option_add("*TCombobox*Listbox.selectForeground", TEXTO)

        # Interruptor: el dibujo de la baldosa (ver `baldosa`) y al lado el texto
        e.layout("Interruptor.TCheckbutton", [("Checkbutton.focus", {"sticky": "nsew", "children": [
            ("Checkbutton.padding", {"sticky": "nsew", "children": [("Checkbutton.label", {"sticky": "nsew"})]})]})])
        e.configure("Interruptor.TCheckbutton", background=PANEL, foreground=TEXTO, padding=(0, self.px(3)),
                    focuscolor=ac, focusthickness=self.px(1))
        e.map("Interruptor.TCheckbutton", background=[], foreground=[("disabled", TEXTO_APAGADO)])

        # Barra de desplazamiento, sin flechas
        for lado, pegado in (("Vertical", "ns"), ("Horizontal", "ew")):
            e.layout(lado + ".TScrollbar", [(lado + ".Scrollbar.trough", {"sticky": pegado, "children": [
                (lado + ".Scrollbar.thumb", {"expand": "1", "sticky": "nsew"})]})])
        e.configure("TScrollbar", background=BORDE_CAMPO, troughcolor=PANEL, bordercolor=PANEL, lightcolor=BORDE_CAMPO,
                    darkcolor=BORDE_CAMPO, gripcount=0, arrowsize=self.px(12), borderwidth=0)
        e.map("TScrollbar", background=[("disabled", PANEL), ("active", TEXTO_2)],
              lightcolor=[("disabled", PANEL), ("active", TEXTO_2)], darkcolor=[("disabled", PANEL), ("active", TEXTO_2)])

    def vestir_texto(self, cuadro):
        """Cuadro de texto largo (salida, comandos) dentro de una tarjeta."""
        cuadro.configure(background=PANEL, foreground=TEXTO, insertbackground=TEXTO, font=(self.mono, 10),
                         selectbackground=mezclar(self.acento, PANEL, 0.35), selectforeground=TEXTO,
                         inactiveselectbackground=mezclar(self.acento, PANEL, 0.35),
                         relief="flat", borderwidth=0, highlightthickness=0, padx=0, pady=0)

    def vestir_menu(self, menu):
        """Menú desplegable con los colores de la familia."""
        menu.configure(background=PANEL, foreground=TEXTO, activebackground=mezclar(self.acento, PANEL, 0.35),
                       activeforeground=TEXTO, disabledforeground=TEXTO_2, relief="flat", borderwidth=1,
                       activeborderwidth=0, font=(self.fuente, 10))
        return menu

    # Armado de ventana, igual en las dos herramientas: cabecera con marca, nombre y bajada, raya del acento, cuerpo
    # con tarjetas y barra de estado abajo.
    def cabecera(self, marca: str, nombre: str, bajada: str):
        """Franja de arriba. Devuelve el marco de la derecha, para los botones de la cabecera."""
        tk, ttk = self.tk, self.ttk
        franja = tk.Frame(self.ventana, background=PANEL)
        franja.pack(fill="x")
        ttk.Label(franja, image=self.marca(marca), background=PANEL).pack(side="left", padx=(self.px(16), self.px(12)),
                                                                           pady=self.px(12))
        textos = tk.Frame(franja, background=PANEL)
        textos.pack(side="left")
        ttk.Label(textos, text=nombre, style="Titulo.TLabel").pack(anchor="w")
        ttk.Label(textos, text=bajada, style="Bajada.TLabel").pack(anchor="w")
        derecha = tk.Frame(franja, background=PANEL)
        derecha.pack(side="right", padx=self.px(16))
        tk.Frame(self.ventana, background=self.acento, height=self.px(2)).pack(fill="x")
        return derecha

    def tarjeta(self, padre):
        """Marco redondeado para una sección; adentro se usan los estilos "EnTarjeta"."""
        return self.ttk.Frame(padre, style="Tarjeta.TFrame", padding=self.px(16))

    def pista(self, control, texto):
        """Aclaración que aparece al dejar el mouse quieto encima (texto, o función que lo devuelve)."""
        estado = {"ventana": None, "turno": None}

        def mostrar():
            v = estado["ventana"] = self.tk.Toplevel(control, background=BORDE)
            v.wm_overrideredirect(True)
            self.tk.Label(v, text=texto() if callable(texto) else texto, background=BOTON, foreground=TEXTO, font=(self.fuente, 9),
                          padx=self.px(8), pady=self.px(4)).pack(padx=1, pady=1)
            v.update_idletasks()
            x = min(control.winfo_rootx(), control.winfo_screenwidth() - v.winfo_reqwidth() - 8)
            v.wm_geometry(f"+{x}+{control.winfo_rooty() + control.winfo_height() + self.px(6)}")

        def ocultar(_=None):
            if estado["turno"]:
                control.after_cancel(estado["turno"])
                estado["turno"] = None
            if estado["ventana"]:
                estado["ventana"].destroy()
                estado["ventana"] = None

        def esperar(_):
            ocultar()
            estado["turno"] = control.after(500, mostrar)
        control.bind("<Enter>", esperar, add="+")
        control.bind("<Leave>", ocultar, add="+")
        control.bind("<ButtonPress>", ocultar, add="+")


# --- Medición -------------------------------------------------------------------------------------------------

def medir() -> list[tuple[str, float, float]]:
    """(par de colores, contraste, mínimo). Texto 4,5:1; íconos y contornos que delatan un control 3:1."""
    texto, dibujo = 4.5, 3.0
    pares = [
        ("texto sobre fondo", TEXTO, FONDO, texto),
        ("texto sobre tarjeta", TEXTO, PANEL, texto),
        ("texto secundario sobre fondo", TEXTO_2, FONDO, texto),
        ("texto secundario sobre tarjeta", TEXTO_2, PANEL, texto),
        ("texto sobre botón secundario", TEXTO, BOTON, texto),
        ("texto sobre botón secundario con el mouse encima", TEXTO, BOTON_ENCIMA, texto),
        ("texto de botón apagado", TEXTO_APAGADO, PANEL, dibujo),
        ("verde de 'terminó bien' en la salida", BIEN, PANEL, texto),
        ("rojo de problema en la salida", PROBLEMA, PANEL, texto),
        ("ícono de problema sobre fondo", PROBLEMA, FONDO, dibujo),
        ("contorno de campo contra la tarjeta", BORDE_CAMPO, PANEL, dibujo),
    ]
    for programa, ac in ACENTOS.items():
        pares += [
            (f"{programa}: ícono de acento sobre fondo", ac, FONDO, dibujo),
            (f"{programa}: ícono de acento sobre tarjeta", ac, PANEL, dibujo),
            (f"{programa}: texto oscuro sobre botón principal", FONDO, ac, texto),
            (f"{programa}: ícono elegido sobre su relleno", ac, relleno_elegido(ac), dibujo),
            (f"{programa}: texto seleccionado", TEXTO, mezclar(ac, PANEL, 0.35), texto),
        ]
    return [(nombre, contraste(a, b), minimo) for nombre, a, b, minimo in pares]


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--svg":
        from pathlib import Path
        carpeta = Path(sys.argv[2])
        carpeta.mkdir(parents=True, exist_ok=True)
        for nombre in ICONOS:
            (carpeta / f"{nombre}.svg").write_text(svg(nombre), encoding="utf-8")
        print(f"{len(ICONOS)} íconos en {carpeta}")
        sys.exit(0)
    mal = 0
    for nombre, valor, minimo in medir():
        mal += valor < minimo
        print(f"{valor:5.2f}:1  (mínimo {minimo}:1)  {'ok ' if valor >= minimo else 'MAL'}  {nombre}")
    sys.exit(1 if mal else 0)
