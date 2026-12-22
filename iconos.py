"""iconos.py — íconos y marcas de Mudanza y Chispita (Iconografía, 2026-12-22).

Autónomo: solo la biblioteca estándar, sin archivos de imagen y sin nada del programa que lo usa, así que se copia
tal cual a la otra herramienta. Los colores los pone quien llama (salvo los de fábrica de las marcas). La tabla
concepto por concepto y las reglas de la familia están en ICONOGRAFIA.md, en la documentación de Mudanza.

    python iconos.py --svg CARPETA            íconos y marcas en SVG
    python iconos.py --ico MARCA SALIDA.ico   ícono de programa: 16, 20, 24, 32, 40, 48, 64 y 256
    python iconos.py --medir                  cuánto tarda y si el trazo es parejo en cada escala (sale con 1 si no)

La geometría va en un cuadro de 24. Cada ícono es una lista de formas (tono, tipo, medidas...), en el orden en que se
pintan. Tonos: 1 la cosa, 2 lo que se hace con ella (acento), 3 relleno suave (el acento, casi transparente), 0 borra.
    trazo:    ("l", puntos[, radio]) abierto  ("p", puntos[, radio]) cerrado  ("r", x, y, ancho, alto[, radio])
              ("c", cx, cy, r) círculo        ("a", cx, cy, r, desde, hasta) arco, en grados desde la derecha, horario
    refuerzo: ("L", ...) ("A", ...) lo mismo con el trazo doble: solo lo que va sin contorno (signos, barras)
    relleno:  ("P", puntos[, radio])  ("R", x, y, ancho, alto[, radio])  ("C", cx, cy, r)
    marcas:   ("T", ancho, puntos[, radio]) trazo de ancho propio
"""

import math
import struct
import sys
import zlib
from functools import lru_cache

CUADRO = 24        # lado del cuadro de los íconos
TRAZO = 1.5        # el trazo de la familia, en unidades del cuadro
GRUESO = 2.4       # el doble: solo lo que va sin contorno (los signos de resultado y de ayuda, las barras)
SUAVE = 0.22       # cuánto tapa el relleno suave
REFUERZO = 1.25    # ancho real de una línea de 1 px en diagonal o en curva, que si no se ve más lavada que una recta
# Trazo simple y doble en píxeles, por escala de pantalla. En una ventana conviven íconos de 16, 18 y 20 y los tres
# tienen que llevar el mismo. Las escalas comparten tamaños (32 px es el 18 al 175 % y el 16 al 200 %), y por eso del
# 175 al 275 % van todas iguales.
BASES = (16, 18, 20)
GROSORES = {1: (1, 2), 1.25: (1, 2), 1.5: (2, 3), 1.75: (2, 4), 2: (2, 4), 2.25: (2, 4), 2.5: (2, 4), 2.75: (2, 4),
            3: (3, 6), 3.25: (3, 6), 3.5: (3, 6), 3.75: (3, 6), 4: (4, 8)}
_POR_LADO = {round(base * escala): g for escala, g in GROSORES.items() for base in BASES}
TAMANOS_ICO = (16, 20, 24, 32, 40, 48, 64, 256)


def _rueda(dientes=8, afuera=9.4, adentro=7.4, corte=(0.27, 0.17)):
    puntos, paso = [], 2 * math.pi / dientes
    for i in range(dientes):
        for r, corrido in ((adentro, -corte[0]), (afuera, -corte[1]), (afuera, corte[1]), (adentro, corte[0])):
            a = (i + corrido) * paso
            puntos.append((12 + r * math.cos(a), 12 + r * math.sin(a)))
    return puntos


def _ojo(ancho=9.75, alto=6.0):
    """Los dos párpados: dos arcos iguales que se encuentran en las puntas."""
    r = (ancho * ancho + alto * alto) / (2 * alto)
    abre = math.degrees(math.asin(ancho / r))
    arco = [math.radians(-90 - abre + 2 * abre * i / 14) for i in range(15)]
    arriba = [(12 + r * math.cos(a), 12 - alto + r + r * math.sin(a)) for a in arco]
    return arriba + [(24 - x, 24 - y) for x, y in arriba[1:-1]]


_CARPETA = [(3, 4.5), (9, 4.5), (11.5, 7.5), (21, 7.5), (21, 19.5), (3, 19.5)]
_HOJA = [(4.5, 3), (13.5, 3), (19.5, 9), (19.5, 21), (4.5, 21)]
_HOJA_CORRIDA = [(7.5, 3), (15.75, 3), (21, 8.25), (21, 21), (7.5, 21)]
_LIBRO = [(12, 6.75), (9, 4.5), (3, 4.5), (3, 18), (9, 18), (12, 20.25), (15, 18), (21, 18), (21, 4.5), (15, 4.5)]
_CARPETA_DE_ADELANTE = [(2.25, 8.25), (7, 8.25), (9, 10.5), (17.25, 10.5), (17.25, 20.25), (2.25, 20.25)]
_BOLSILLO = [(2.25, 9.75), (8.25, 9.75), (10.5, 12.75), (21.75, 12.75), (21.75, 21), (2.25, 21)]
_HOJITA = lambda x: [(x, 6), (x + 4.5, 6), (x + 7.5, 9), (x + 7.5, 18), (x, 18)]
_MAPA = [(3, 6.75), (9, 3.75), (15, 6.75), (21, 3.75), (21, 17.25), (15, 20.25), (9, 17.25), (3, 20.25)]
_LAPIZ = [(17, 3), (21, 7), (9.5, 18.5), (3, 21), (5.5, 14.5)]
_ENCHUFE = [(5.25, 7.5), (18.75, 7.5), (18.75, 11.5), (15, 16.5), (9, 16.5), (5.25, 11.5)]
_PESA = [(6, 9), (18, 9), (21, 21), (3, 21)]


def _pregunta(cuello):
    """El círculo de ayuda con su signo, que va en trazo doble. `cuello`: hasta dónde baja, sin tocar el punto."""
    a = math.radians(40)
    return [(3, "C", 12, 12, 9), (1, "c", 12, 12, 9), (2, "A", 12, 9.4, 2.8, 185, 400), (2, "L", [(12, 17), (12, 17)]),
            (2, "L", [(12 + 2.8 * math.cos(a), 9.4 + 2.8 * math.sin(a)), (12, 12.4), (12, cuello)])]


# Un concepto, un ícono; un ícono, un significado. Antes de reusar uno para otra cosa, se dibuja otro.
ICONOS = {
    # --- Los comparten los dos programas
    "carpeta": [(3, "P", _CARPETA, 2.25), (1, "p", _CARPETA, 2.25)],                                 # elegir una carpeta
    "abrir_afuera": [(1, "l", [(10.5, 4.5), (4.5, 4.5), (4.5, 19.5), (19.5, 19.5), (19.5, 13.5)], 2.5),  # ver en el Explorador
                     (2, "l", [(11.25, 12.75), (19.5, 4.5)]), (2, "l", [(14.25, 4.5), (19.5, 4.5), (19.5, 9.75)])],
    "desplegar": [(1, "l", [(6, 9), (12, 15), (18, 9)])],                                            # abre una lista
    "trabajando": [(3, "A", 12, 12, 8.25, 0, 360), (2, "A", 12, 12, 8.25, -90, 30)],                 # en curso
    "tilde": [(2, "L", [(4.5, 12.5), (9.5, 17.5), (19.5, 7.5)])],                                    # salió bien; entra
    # --- Mudanza
    "mas": [(2, "l", [(12, 4.5), (12, 19.5)]), (2, "l", [(4.5, 12), (19.5, 12)])],                   # juego nuevo
    "lapiz": [(3, "P", _LAPIZ), (1, "p", _LAPIZ), (2, "l", [(14, 6), (18, 10)])],                    # modificar un juego
    "revisar": [(2, "l", [(3, 6.75), (5.25, 9), (9.75, 4.5)]), (1, "l", [(13.5, 7), (21, 7)]),       # revisar repos
                (2, "l", [(3, 16.75), (5.25, 19), (9.75, 14.5)]), (1, "l", [(13.5, 17), (21, 17)])],
    "cruz": [(2, "L", [(6, 6), (18, 18)]), (2, "L", [(18, 6), (6, 18)])],                            # demasiado grande: no entra
    "engranaje": [(3, "P", _rueda(), 1), (0, "C", 12, 12, 3), (1, "p", _rueda(), 1), (2, "c", 12, 12, 3)],  # cambiar un ajuste
    # --- Adentro de los círculos: el paso del medio y los nodos del hilo
    "ida": [(2, "L", [(4.5, 12), (19.5, 12)]), (2, "L", [(13.5, 6), (19.5, 12), (13.5, 18)])],       # lleva la cosa a su lugar
    "vuelta": [(2, "L", [(19.5, 12), (4.5, 12)]), (2, "L", [(10.5, 6), (4.5, 12), (10.5, 18)])],     # hay algo para llevar de vuelta
    "atencion": [(2, "R", 10.2, 3, 3.6, 11, 1), (2, "R", 10.2, 17, 3.6, 3.6, 1)],                    # salió, pero hay que mirarlo
    # --- Chispita: la ventana
    "ejecutar": [(2, "P", [(5.5, 2.5), (21.5, 12), (5.5, 21.5)], 2.5)],                              # pegar y ejecutar
    "copiar": [(1, "l", [(5.25, 15.75), (3, 15.75), (3, 3), (15.75, 3), (15.75, 5.25)], 2.25),       # copiar el resultado
               (3, "R", 8.25, 8.25, 12.75, 12.75, 2.25), (1, "r", 8.25, 8.25, 12.75, 12.75, 2.25)],
    "guardar": [(3, "P", _HOJA_CORRIDA, 2.25), (1, "l", [(7.5, 9), *_HOJA_CORRIDA, (7.5, 18.75)], 2.25),  # el resultado a un archivo
                (2, "l", [(2.25, 13.5), (15, 13.5)]), (2, "l", [(11.25, 9.75), (15, 13.5), (11.25, 17.25)])],
    "bajar": [(1, "l", [(3, 15), (3, 20.25), (21, 20.25), (21, 15)], 2.5),                           # bajar un repo
              (2, "l", [(12, 3), (12, 15)]), (2, "l", [(7.5, 10.5), (12, 15), (16.5, 10.5)])],
    "menu": [(1, "l", [(3.75, 6), (20.25, 6)]), (1, "l", [(3.75, 12), (20.25, 12)]), (1, "l", [(3.75, 18), (20.25, 18)])],
    "ayuda": _pregunta(13),                                                                          # ayuda
    "rama_cerrada": [(1, "l", [(9, 6), (15, 12), (9, 18)])],                                         # carpeta cerrada en un árbol
    "repetir": [(1, "l", [(3, 11.25), (3, 6), (20.25, 6)], 3.5), (2, "l", [(17, 2.75), (20.25, 6), (17, 9.25)]),
                (1, "l", [(21, 12.75), (21, 18), (3.75, 18)], 3.5), (2, "l", [(7, 14.75), (3.75, 18), (7, 21.25)])],
    # --- Chispita: el menú
    "guia_corta": [(3, "P", _HOJA, 2.25), (1, "p", _HOJA, 2.25), (2, "l", [(8.25, 12), (15.75, 12)]),
                   (2, "l", [(8.25, 16.5), (12.75, 16.5)])],
    "guia": [(3, "P", _LIBRO, 1.5), (1, "p", _LIBRO, 1.5), (1, "l", [(12, 6.75), (12, 20.25)])],
    "conectar": [(3, "P", _ENCHUFE, 2), (1, "p", _ENCHUFE, 2), (1, "l", [(9, 2.5), (9, 7.5)]),       # con Claude Code
                 (1, "l", [(15, 2.5), (15, 7.5)]), (2, "l", [(12, 16.5), (12, 21.75)])],
    "vistazo": [(3, "P", _ojo(), 1), (1, "p", _ojo(), 1), (2, "c", 12, 12, 2.8)],                    # primer vistazo
    "mapa": [(3, "P", [(9, 3.75), (15, 6.75), (15, 20.25), (9, 17.25)]), (1, "p", _MAPA, 0.75),      # mapa del código
             (1, "l", [(9, 3.75), (9, 17.25)]), (1, "l", [(15, 6.75), (15, 20.25)])],
    "buscar": [(3, "C", 10.5, 10.5, 7.5), (1, "c", 10.5, 10.5, 7.5), (2, "l", [(16, 16), (21, 21)])],  # buscar un texto
    "lista": [(1, "l", [(3, 4.5), (16.5, 4.5)]), (1, "l", [(4.5, 4.5), (4.5, 19.5), (8.25, 19.5)], 2.5),  # lista de archivos
              (1, "l", [(4.5, 12), (8.25, 12)]), (2, "l", [(12, 12), (21, 12)]), (2, "l", [(12, 19.5), (21, 19.5)])],
    "contenido_carpeta": [(1, "l", [(5.25, 9.75), (5.25, 2.25), (14.25, 2.25), (18.75, 6.75), (18.75, 12.75)], 2),
                          (2, "l", [(9, 6.75), (13.5, 6.75)]), (3, "P", _BOLSILLO, 2), (1, "p", _BOLSILLO, 2)],
    "contenido_todo": [(1, "l", [(6.75, 4.5), (21.75, 4.5), (21.75, 16.5)], 2.25), (3, "P", _CARPETA_DE_ADELANTE, 2),
                       (1, "p", _CARPETA_DE_ADELANTE, 2), (2, "l", [(6, 15.75), (13.5, 15.75)])],
    "peso": [(1, "c", 12, 6, 3), (0, "P", _PESA, 2.5), (3, "P", _PESA, 2.5), (1, "p", _PESA, 2.5)],  # cuánto pesa cada carpeta
    "mas_pesados": [(2, "L", [(4, 5), (20, 5)]), (1, "L", [(4, 12), (15, 12)]), (1, "L", [(4, 19), (10, 19)])],  # los archivos más pesados
    "repetidos": [(3, "P", _HOJITA(2.25), 1.25), (1, "p", _HOJITA(2.25), 1.25), (2, "l", [(4.5, 13.5), (7.5, 13.5)]),  # archivos repetidos
                  (3, "P", _HOJITA(14.25), 1.25), (1, "p", _HOJITA(14.25), 1.25), (2, "l", [(16.5, 13.5), (19.5, 13.5)])],
    "commit": [(1, "l", [(2.25, 12), (7.5, 12)]), (1, "l", [(16.5, 12), (21.75, 12)]),               # guardar versión
               (3, "C", 12, 12, 4.5), (2, "c", 12, 12, 4.5)],
    "historial": [(1, "a", 12, 12, 8.25, -160, 150), (2, "l", [(3, 3.75), (3, 8.25), (7.5, 8.25)]),  # versiones anteriores
                  (1, "l", [(12, 7.5), (12, 12), (15, 13.75)])],
    "rama_principal": [(2, "l", [(17.25, 11.25), (17.25, 17.25), (6, 17.25)], 4), (2, "l", [(9.75, 13.5), (6, 17.25), (9.75, 21)]),
                       (2, "l", [(6, 17.25), (4.5, 17.25)]), (1, "l", [(4.5, 2.25), (4.5, 21.75)]),  # volver a la rama principal
                       (3, "C", 17.25, 6.75, 4.5), (2, "c", 17.25, 6.75, 4.5)],
}

# Con poco lugar (18 anchos de trazo o menos: 16 y 18 al 100 y al 200 %, los tres al 150 %) se saca lo que no entra.
CHICOS = {
    "ayuda": _pregunta(12.5),
    "vistazo": [(3, "P", _ojo(), 1), (1, "p", _ojo(), 1), (2, "C", 12, 12, 2.8)],
    "contenido_carpeta": [f for f in ICONOS["contenido_carpeta"] if f[0] != 2],
}

# --- Marcas ---------------------------------------------------------------------------------------------------
# Las dos salen del mismo bloque: un rectángulo redondeado con la esquina de arriba a la derecha cortada a 45°. En Mudanza
# el corte es el parabrisas, abajo lleva ruedas y adentro va un juego (los controles de un mando). En Chispita el bloque
# se prende: conserva la base, el ancho y el corte, y de arriba le salen dos lenguas de fuego. Es la chispa que empieza el
# fuego de una idea; los renglones de adentro son lo que escribió la IA. Tono 1, el bloque; tono 2, lo que lleva adentro.
# A 16, 20 y 24 px tienen dibujo propio, simplificado.
def _ruedas(y, r, aire, *xs):
    """Cada rueda, separada del bloque por un aro de `aire`."""
    return [(0, "C", x, y, r + aire) for x in xs] + [(1, "C", x, y, r) for x in xs]


def _contornear(inicio, *tramos, pasos=18):
    """Puntos de un contorno hecho de rectas (x, y) y de curvas de Bézier (dos controles y la llegada)."""
    puntos = [inicio]
    for t in tramos:
        if len(t) == 2:
            puntos.append(t)
            continue
        a = puntos[-1]
        for i in range(1, pasos + 1):
            u, v = i / pasos, 1 - i / pasos
            puntos.append(tuple(v ** 3 * a[e] + 3 * v * v * u * t[e] + 3 * v * u * u * t[2 + e] + u ** 3 * t[4 + e] for e in (0, 1)))
    return puntos


_LLAMA = _contornear(
    (34, 0.5), (34.5, 6, 37, 9, 41, 12.5), (57, 28.5), (59.5, 31, 61, 33.5, 61, 38),              # la punta y el corte a 45°
    (61, 50), (61, 56, 57, 60, 51, 60), (13, 60), (7, 60, 3, 56, 3, 50),                         # la base del bloque
    (3, 39), (3, 29, 8.5, 25, 11, 16), (12, 23, 14.5, 27.5, 19.5, 30), (19, 16.5, 24.5, 7, 34, 0.5))   # la lengua chica y el valle
_CHICAS = {   # el bloque dibujado píxel por píxel para cada tamaño chico
    16: [(1, 1), (10, 1), (15, 6), (15, 12), (1, 12)],
    20: [(1, 1), (13, 1), (19, 7), (19, 15), (1, 15)],
    24: [(1, 1), (15.5, 1), (23, 8.5), (23, 18), (1, 18)],
}
# Por marca: (hasta qué lado se usa, (cuadro, formas)), de menor a mayor.
MARCAS = {
    "mudanza": [
        (19, (16, [(1, "P", _CHICAS[16], 1.2), (2, "R", 3, 5, 3, 1), (2, "R", 4, 4, 1, 3), (2, "R", 8, 6, 1, 1),
                   (2, "R", 10, 4, 1, 1)] + _ruedas(13, 2, 1, 5, 11))),
        (23, (20, [(1, "P", _CHICAS[20], 2), (2, "R", 3, 6, 6, 2), (2, "R", 5, 4, 2, 6), (2, "R", 11, 8, 2, 2),
                   (2, "R", 14, 5, 2, 2)] + _ruedas(15.5, 2.5, 1, 6.5, 13.5))),
        (27, (24, [(1, "P", _CHICAS[24], 3), (2, "R", 4, 8, 6, 2), (2, "R", 6, 6, 2, 6), (2, "R", 12, 9, 3, 3, 1.2),
                   (2, "R", 16, 6, 3, 3, 1.2)] + _ruedas(18.5, 3, 1, 7.5, 16.5))),
        (999, (64, [(1, "P", [(2, 4), (42.5, 4), (62, 23.5), (62, 49), (2, 49)], (10, 10, 10, 6, 6)),
                    (2, "R", 12, 20, 16, 6, 1.8), (2, "R", 17, 15, 6, 16, 1.8), (2, "C", 38, 27, 3.8),
                    (2, "C", 46, 19, 3.8)] + _ruedas(49, 7, 3.2, 20, 44))),
    ],
    "chispita": [
        (19, (16, [(1, "P", [(7.6, 0), (9, 0), (9, 2), (15, 8), (15, 15), (1, 15), (1, 7.4), (2, 5.2), (2, 4), (3, 4), (3.5, 5.8),
                             (4.3, 7), (5, 7), (5.2, 4.8), (6.5, 2.2)], (0, 0, 0, 1.2, 1.4, 1.4, 1, 0, 0, 0, 0, 0, 0, 1, 1)),
                   (2, "R", 4, 9, 5, 1), (2, "R", 4, 12, 8, 1)])),
        (23, (20, [(1, "P", [(9.8, 0), (11, 0), (11.3, 2.3), (19, 10), (19, 19), (1, 19), (1, 9.6), (2.6, 6.8), (3, 5), (4, 5),
                             (4.6, 7.2), (5.8, 9), (6.4, 9), (6.6, 6), (8, 2.8)], (0, 0, 1, 2, 2.2, 2.2, 2, 0, 0, 0, 1, 0, 0, 2, 2)),
                   (2, "R", 4, 11, 7, 2, 0.6), (2, "R", 4, 15, 11, 2, 0.6)])),
        (27, (24, [(1, "P", [(11.8, 0), (13, 0), (13.4, 2.4), (23, 12), (23, 23), (1, 23), (1, 11.6), (3.2, 8), (3.8, 6), (4.9, 6),
                             (5.6, 8.6), (7.1, 11), (7.8, 11), (8, 7), (9.6, 3.4)], (0, 0, 1.5, 2.6, 3, 3, 3, 1, 0, 0, 1.5, 0, 0, 3, 3)),
                   (2, "R", 5, 13, 8, 2, 0.8), (2, "R", 5, 17, 13, 2, 0.8)])),
        (999, (64, [(1, "P", _LLAMA), (2, "R", 13, 35, 20, 6, 3), (2, "R", 13, 46.5, 36, 6, 3)])),
    ],
}
# Los de la dirección de arte. Planos: el bloque da 3:1 contra la barra de tareas clara y contra la oscura.
COLORES_MARCA = {
    "mudanza": {1: "#3A6BDD", 2: "#FFFFFF"},
    "chispita": {1: "#D56F00", 2: "#FFFFFF"},
}


# --- De la geometría a contornos en píxeles -------------------------------------------------------------------

def grosores(lado: int) -> tuple[int, int]:
    """Trazo simple y doble, en píxeles, de un ícono de `lado` px."""
    return _POR_LADO.get(lado) or (max(1, math.floor(lado * TRAZO / CUADRO + 0.5)), max(2, math.floor(lado * GRUESO / CUADRO + 0.5)))


def _aplanar(puntos, radio, cerrada, k=1.0):
    """Redondea las esquinas de una poligonal con arcos de `radio` (uno para todas, o uno por punto), multiplicado por `k`."""
    radios = [r * k for r in radio] if isinstance(radio, tuple) else [radio * k] * len(puntos)
    quedan = [i for i, p in enumerate(puntos) if i == 0 or math.dist(p, puntos[i - 1]) > 1e-6]
    puntos, radios = [puntos[i] for i in quedan], [radios[i] for i in quedan]
    if not any(radios) or len(puntos) < 3:
        return puntos
    n, salida = len(puntos), []
    for i, (x, y) in enumerate(puntos):
        if not radios[i] or not cerrada and i in (0, n - 1):
            salida.append((x, y))
            continue
        (xa, ya), (xb, yb) = puntos[i - 1], puntos[(i + 1) % n]
        la, lb = math.hypot(xa - x, ya - y), math.hypot(xb - x, yb - y)
        ua, ub = ((xa - x) / la, (ya - y) / la), ((xb - x) / lb, (yb - y) / lb)
        medio = math.acos(max(-1.0, min(1.0, ua[0] * ub[0] + ua[1] * ub[1]))) / 2
        if medio < 0.05 or medio > math.pi / 2 - 0.02:
            salida.append((x, y))
            continue
        largo = min(radios[i] / math.tan(medio), la / 2, lb / 2)
        r = largo * math.tan(medio)
        bx, by = ua[0] + ub[0], ua[1] + ub[1]
        b = math.hypot(bx, by)
        d = r / math.sin(medio)
        cx, cy = x + bx / b * d, y + by / b * d
        a0 = math.atan2(y + ua[1] * largo - cy, x + ua[0] * largo - cx)
        giro = math.atan2(y + ub[1] * largo - cy, x + ub[0] * largo - cx) - a0
        giro = (giro + math.pi) % (2 * math.pi) - math.pi
        pasos = max(2, int(abs(giro) * math.sqrt(max(r, 1)) * 1.6) + 1)
        salida += [(cx + r * math.cos(a0 + giro * j / pasos), cy + r * math.sin(a0 + giro * j / pasos))
                   for j in range(pasos + 1)]
    return salida


def _orientar(anillo, positivo=True):
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(anillo, anillo[1:] + anillo[:1]))
    return anillo if (area > 0) == positivo else anillo[::-1]


def _circulo(cx, cy, r):
    n = max(16, int(math.sqrt(r) * 12))
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def _contorno(puntos, ancho, cerrada):
    """Anillos de una línea de `ancho` px, con uniones y puntas redondas."""
    limpio = [puntos[0]]
    for p in puntos[1:]:
        if math.hypot(p[0] - limpio[-1][0], p[1] - limpio[-1][1]) > 1e-6:
            limpio.append(p)
    if cerrada and len(limpio) > 2 and math.hypot(limpio[0][0] - limpio[-1][0], limpio[0][1] - limpio[-1][1]) < 1e-6:
        limpio.pop()
    h, n = ancho / 2, len(limpio)
    if n == 1:
        x, y = limpio[0]
        # redondo, un punto de uno o dos píxeles sale gris
        return [[(x - h, y - h), (x + h, y - h), (x + h, y + h), (x - h, y + h)]] if ancho <= 2 else [_circulo(x, y, h)]
    dirs = []
    for i in range(n if cerrada else n - 1):
        (xa, ya), (xb, yb) = limpio[i], limpio[(i + 1) % n]
        largo = math.hypot(xb - xa, yb - ya)
        dirs.append(((xb - xa) / largo, (yb - ya) / largo))
    izq, der, discos = [], [], []
    for i, (x, y) in enumerate(limpio):
        if not cerrada and i in (0, n - 1):
            dx, dy = dirs[0] if i == 0 else dirs[-1]
            izq.append((x - dy * h, y + dx * h))
            der.append((x + dy * h, y - dx * h))
            discos.append(_circulo(x, y, h))
            continue
        (ax, ay), (bx, by) = dirs[i - 1], dirs[i % len(dirs)]
        base = 1 + ax * bx + ay * by
        if base > 1.8:   # casi derecho: la esquina de un arco
            for lista, s in ((izq, h), (der, -h)):
                lista.append((x - (ay + by) / base * s, y + (ax + bx) / base * s))
        else:
            for lista, s in ((izq, h), (der, -h)):
                lista += [(x - ay * s, y + ax * s), (x - by * s, y + bx * s)]
            discos.append(_circulo(x, y, h))
    if cerrada:
        a, b = _orientar(izq), _orientar(der)
        grande, chico = (a, b) if _area(a) > _area(b) else (b, a)
        return [grande, chico[::-1]] + discos
    return [_orientar(izq + der[::-1])] + discos


def _area(anillo):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(anillo, anillo[1:] + anillo[:1]))) / 2


class _Ajuste:
    """Lleva la geometría a píxeles haciendo caer en píxeles enteros los bordes rectos, sin romper la simetría.

    Cada línea horizontal o vertical se corre a la posición más cercana donde sus dos bordes quedan en un límite de
    píxel; lo demás acompaña a la línea que tiene al lado, así una punta de flecha no se despega de su asta."""

    def __init__(self, formas, cuadro, lado, finos, ajustar=True, marca=False):
        self.k, self.lado, self.finos, self.ajustar, self.cuadro = lado / cuadro, lado, finos, ajustar, cuadro
        self.medio, self.marca = cuadro / 2, marca
        self.claves = ({}, {})   # por eje: ancho de trazo -> {coordenada: píxel}
        self.menor = {}          # por centro: el radio del círculo más chico
        for f in formas:
            if f[1] == "C":
                self.menor[f[2:4]] = min(f[4], self.menor.get(f[2:4], f[4]))
        if not ajustar:
            return
        juntas = ({}, {})
        for f in formas:
            ancho = self.ancho(f)
            for eje in (0, 1):
                juntas[eje].setdefault(ancho, set()).update(self._rectas(f, eje))
        self.centro = []
        for eje in (0, 1):
            c = lado / 2
            en_medio = [a for a, vs in juntas[eje].items() if self.medio in vs]
            if en_medio:   # una línea justo al medio: el centro se corre medio píxel si hace falta para que entre entera
                ancho = max(en_medio)
                c = math.floor(c) + (ancho % 2) / 2
            self.centro.append(c)
            for ancho, valores in juntas[eje].items():
                self.claves[eje][ancho] = {v: self._encajar(v, c, ancho) for v in valores}

    def ancho(self, f):
        """Ancho del trazo en píxeles; 0 para los rellenos."""
        tipo = f[1]
        return self.finos[0] if tipo in "lprca" else self.finos[1] if tipo in "LA" else 0

    def _encajar(self, v, c, ancho):
        d = (v - self.medio) * self.k
        fase = (ancho % 2) / 2
        lejos = abs(d)
        base = (fase - c) % 1            # lo que falta para que centro + distancia caiga en su lugar
        paso = math.floor(lejos - base + 0.5) + base if d >= 0 else math.floor(lejos - (c - fase) % 1 + 0.5) + (c - fase) % 1
        return c + (paso if d >= 0 else -paso)

    @staticmethod
    def _rectas(f, eje):
        tipo, d = f[1], f[2:]
        if tipo in "lpLP":
            pts = d[0]
            pares = list(zip(pts, pts[1:])) + ([(pts[-1], pts[0])] if tipo in "pP" else [])
            return {a[eje] for a, b in pares if abs(a[eje] - b[eje]) < 1e-6} | (
                # los extremos de una línea horizontal o vertical también terminan en un límite de píxel
                {p[eje] for a, b in pares if abs(a[1 - eje] - b[1 - eje]) < 1e-6 for p in (a, b)})
        return {d[eje], d[eje] + d[2 + eje]} if tipo in "rR" else set()

    def eje(self, v, eje, ancho):
        if not self.ajustar:
            return v * self.k
        claves = self.claves[eje].get(ancho) or next((c for c in self.claves[eje].values() if c), None)
        if not claves:
            return self.centro[eje] + (v - self.medio) * self.k
        if v in claves:
            return claves[v]
        antes = max((c for c in claves if c < v), default=None)
        despues = min((c for c in claves if c > v), default=None)
        if antes is None:
            return claves[despues] + (v - despues) * self.k
        if despues is None:
            return claves[antes] + (v - antes) * self.k
        return claves[antes] + (claves[despues] - claves[antes]) * (v - antes) / (despues - antes)

    def punto(self, p, ancho):
        return self.eje(p[0], 0, ancho), self.eje(p[1], 1, ancho)

    def puntos(self, pts, ancho, cerrada):
        """Los vértices en píxeles. Si la línea es toda oblicua, sus tramos a 45° quedan a 45° exactos y pasan por el
        centro de los píxeles: así una diagonal sale pareja y no en escalones grises."""
        listos = [self.punto(p, ancho) for p in pts]
        n = len(pts)
        tramos = [(i, (i + 1) % n) for i in range(n if cerrada else n - 1)]
        saltos = [(pts[b][0] - pts[a][0], pts[b][1] - pts[a][1]) for a, b in tramos]
        a45 = [abs(abs(dx) - abs(dy)) < 1e-6 < abs(dx) for dx, dy in saltos]
        if not self.ajustar or self.marca or not any(a45) or any(min(abs(dx), abs(dy)) < 1e-6 for dx, dy in saltos):
            return listos
        if cerrada or n < 3:   # cada tramo a 45° se corre hasta que pasa por el centro de los píxeles
            suma0, resta0 = self.centro[0] + self.centro[1], self.centro[0] - self.centro[1]
            for i, (x, y) in enumerate(pts):
                propios = {dx * dy > 0 for (a, b), (dx, dy), d in zip(tramos, saltos, a45) if d and i in (a, b)}
                suma, resta = x + y - 2 * self.medio, x - y
                suma = self._a_entero(suma, suma0) if False in propios else suma0 + suma * self.k
                resta = self._a_entero(resta, resta0) if True in propios else resta0 + resta * self.k
                if n == 2:   # las dos puntas de una raya suelta terminan en píxel entero
                    x = self._encajar(x, self.centro[0], ancho)
                    listos[i] = (x, x - resta if True in propios else suma - x)
                elif propios:
                    listos[i] = ((suma + resta) / 2, (suma - resta) / 2)
            return listos
        if not all(a45):
            return listos
        # Una punta de flecha sale del extremo de su asta; un tilde, de su vértice. Los brazos miden píxeles enteros.
        fijo = next((i for i, (x, y) in enumerate(pts)
                     if x in self.claves[0].get(ancho, ()) and y in self.claves[1].get(ancho, ())), None)
        if fijo is None:
            fijo, fase = n // 2, (ancho % 2) / 2
            x, y = pts[fijo]
            encajar = lambda v, fase: math.floor(v - fase + 0.5) + fase
            if x == self.medio:   # lo que está al medio se queda al medio, y la otra coordenada acompaña
                x = self.centro[0]
                y = encajar(self.centro[1] + (y - self.medio) * self.k, -x % 1)
            elif y == self.medio:
                y = self.centro[1]
                x = encajar(self.centro[0] + (x - self.medio) * self.k, -y % 1)
            else:
                x, y = encajar(x * self.k, fase), encajar(y * self.k, fase)
            listos[fijo] = (x, y)
        largo = lambda v: math.copysign(math.floor(abs(v) * self.k + 0.5), v)
        for i in range(fijo, n - 1):
            listos[i + 1] = (listos[i][0] + largo(saltos[i][0]), listos[i][1] + largo(saltos[i][1]))
        for i in range(fijo, 0, -1):
            listos[i - 1] = (listos[i][0] - largo(saltos[i - 1][0]), listos[i][1] - largo(saltos[i - 1][1]))
        return listos

    def _a_entero(self, d, base):
        """`base` más la distancia `d`, corrida al entero más cercano sin romper la simetría."""
        falta = -base % 1
        return base + math.copysign(max(0, math.floor(abs(d) * self.k - falta + 0.5) + falta), d) if d else base

    def circulo(self, cx, cy, r, ancho):
        """Centro y radio con los cuatro extremos en límites de píxel."""
        x, y, radio = self.eje(cx, 0, ancho), self.eje(cy, 1, ancho), r * self.k
        if not self.ajustar:
            return x, y, radio
        if self.marca:   # primero el diámetro y después el lugar: dos ruedas iguales salen iguales, estén donde estén
            chico = self.menor[(cx, cy)]
            mitad = max(1, math.floor(2 * chico * self.k + 0.5)) / 2
            x, y = (math.floor(v * self.k - mitad + 0.5) + mitad for v in (cx, cy))
            return x, y, mitad + (max(1, math.floor((r - chico) * self.k + 0.5)) if r > chico else 0)
        fase = (ancho % 2) / 2
        encajar = lambda v: math.floor(v - fase + 0.5) + fase
        if cx == self.medio or x in self.claves[0].get(ancho, {}).values():
            radio = max(1.0, encajar(x + radio) - x)
        else:
            radio = max(1.0, (encajar(x + radio) - encajar(x - radio)) / 2)
            x = encajar(x - radio) + radio
        return x, encajar(y - radio) + radio, radio

    def _barra(self, x, y, ancho, alto):
        """Una barra de una marca. El largo sobra un número par del grueso: así dos renglones iguales salen iguales y los
        dos brazos de una cruz comparten el centro."""
        fino = max(1, math.floor(min(ancho, alto) * self.k + 0.5))
        largo = fino + 2 * math.floor((max(ancho, alto) * self.k - fino) / 2 + 0.5)
        w, h = (largo, fino) if ancho >= alto else (fino, largo)
        x0, y0 = math.floor((x + ancho / 2) * self.k - w / 2 + 0.5), math.floor((y + alto / 2) * self.k - h / 2 + 0.5)
        return x0, y0, x0 + w, y0 + h

    def anillos(self, f):
        tipo, d, k = f[1], f[2:], self.k
        ancho = self.ancho(f)
        if tipo == "T":
            radio = d[2] if len(d) > 2 else 0
            return _contorno(_aplanar([self.punto(p, 0) for p in d[1]], radio, False, k), d[0] * k, False)
        if tipo in "lpLP":
            cerrada = tipo in "pP"
            pts = _aplanar(self.puntos(d[0], ancho, cerrada), d[1] if len(d) > 1 else 0, cerrada, k)
            if ancho == 1 and not (self._rectas(f, 0) or self._rectas(f, 1)):
                ancho = REFUERZO
            return [_orientar(pts)] if tipo == "P" else _contorno(pts, ancho, cerrada)
        if tipo in "rR":
            x0, y0 = self.punto(d[:2], ancho)
            x1, y1 = self.punto((d[0] + d[2], d[1] + d[3]), ancho)
            if self.marca and self.ajustar and k != 1:   # como en los círculos: primero la medida y después el lugar
                x0, y0, x1, y1 = self._barra(*d[:4])
            if self.ajustar and tipo == "R":   # nada macizo desaparece: como mínimo, un píxel
                x1, y1 = max(x1, x0 + 1), max(y1, y0 + 1)
            pts = _aplanar([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], d[4] if len(d) > 4 else 0, True, k)
            return [_orientar(pts)] if tipo == "R" else _contorno(pts, ancho, True)
        cx, cy, r = self.circulo(d[0], d[1], d[2], ancho)
        if tipo == "C":
            return [_circulo(cx, cy, r)]
        ancho = REFUERZO if ancho == 1 else ancho
        if tipo == "c":
            return [_circulo(cx, cy, r + ancho / 2), _circulo(cx, cy, r - ancho / 2)[::-1]]
        desde, hasta = d[3], d[4]
        n = max(6, int((hasta - desde) / 360 * max(16, math.sqrt(r) * 12)))
        arco = [(cx + r * math.cos(math.radians(desde + (hasta - desde) * i / n)),
                 cy + r * math.sin(math.radians(desde + (hasta - desde) * i / n))) for i in range(n + 1)]
        return _contorno(arco, ancho, False)


# --- De los contornos a píxeles -------------------------------------------------------------------------------

def _cubrir(anillos, ancho, alto):
    """Cuánto cubre cada píxel (0 a 1) la unión de los contornos: [(índice, cobertura), ...]."""
    sub = 16 if alto <= 64 else 5
    filas = {}
    for anillo in anillos:
        xa, ya = anillo[-1]
        for xb, yb in anillo:
            if ya != yb:
                (x0, y0, x1, y1, giro) = (xa, ya, xb, yb, 1) if ya < yb else (xb, yb, xa, ya, -1)
                m = (x1 - x0) / (y1 - y0)
                desde, hasta = max(0, math.ceil(y0 * sub - 0.5)), min(alto * sub, math.ceil(y1 * sub - 0.5))
                x = x0 + ((desde + 0.5) / sub - y0) * m
                paso = m / sub
                for s in range(desde, hasta):
                    filas.setdefault(s, []).append((x, giro))
                    x += paso
            xa, ya = xb, yb
    salida, fila_actual, parcial, salto = [], None, None, None

    def cerrar():
        lleno = 0
        for i in range(ancho):
            lleno += salto[i]
            c = (lleno + parcial[i]) / sub
            if c > 0.004:
                salida.append((fila_actual * ancho + i, c if c < 1 else 1.0))
    for s in sorted(filas):
        if s // sub != fila_actual:
            if fila_actual is not None:
                cerrar()
            fila_actual, parcial, salto = s // sub, [0.0] * (ancho + 1), [0] * (ancho + 2)
        vueltas = 0
        for x, giro in sorted(filas[s]):
            if vueltas == 0:
                desde = x
            vueltas += giro
            if vueltas == 0:
                a, b = max(0.0, desde), min(float(ancho), x)
                if b > a:
                    ia, ib = int(a), int(b)
                    if ia == ib:
                        parcial[ia] += b - a
                    else:
                        parcial[ia] += ia + 1 - a
                        parcial[ib] += b - ib
                        salto[ia + 1] += 1
                        salto[ib] -= 1
    if fila_actual is not None:
        cerrar()
    return salida


@lru_cache(maxsize=1024)
def _capas(clase: str, nombre: str, lado: int, giro: float = 0):
    """El dibujo a `lado` px como capas ((tono, coberturas), ...), en orden. Guardado: se calcula una vez."""
    if clase == "icono":
        finos = grosores(lado)
        formas = ICONOS[nombre]
        if lado <= min(18 * finos[0], 72):   # más grande que en cualquier pantalla ya sobra lugar
            formas = CHICOS.get(nombre, formas)
        if giro and all(f[1] == "A" for f in formas):
            formas = [f if f[-1] - f[-2] >= 360 else (*f[:-2], f[-2] + giro, f[-1] + giro) for f in formas]
        ajuste = _Ajuste(formas, CUADRO, lado, finos)
    else:
        cuadro, formas = next((d for hasta, d in MARCAS[nombre] if lado <= hasta), MARCAS[nombre][-1][1])
        if cuadro < lado and cuadro <= 24:   # los dibujos chicos no se agrandan: van tal cual, centrados
            aire = (lado - cuadro) // 2
            return tuple((tono, tuple(((i // cuadro + aire) * lado + i % cuadro + aire, c) for i, c in puntos))
                         for tono, puntos in _capas(clase, nombre, cuadro))
        ajuste = _Ajuste(formas, cuadro, lado, (1, 2), ajustar=lado <= 96, marca=True)
    capas = []
    for f in formas:   # las formas seguidas del mismo tono se unen en una capa: sin costuras entre ellas
        if capas and capas[-1][0] == f[0]:
            capas[-1][1].extend(ajuste.anillos(f))
        else:
            capas.append((f[0], ajuste.anillos(f)))
    return tuple((tono, tuple(_cubrir(anillos, lado, lado))) for tono, anillos in capas)


def rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


class Lienzo:
    """Imagen RGBA chica. Lo que se dibuja se apoya sobre lo que ya había."""

    def __init__(self, ancho: int, alto: int | None = None):
        self.ancho, self.alto = ancho, ancho if alto is None else alto
        self.px = [None] * (self.ancho * self.alto)   # None = transparente; si no, (r, g, b, alfa de 0 a 1)

    def _pintar(self, coberturas, color):
        """`color` None borra."""
        px = self.px
        if color is None:
            for i, c in coberturas:
                if px[i]:
                    r, g, b, a = px[i]
                    px[i] = (r, g, b, a * (1 - c)) if c < 0.996 else None
            return
        r1, g1, b1 = color
        for i, c in coberturas:
            abajo = px[i]
            if c > 0.996 or abajo is None:
                px[i] = (r1, g1, b1, c)
            else:
                r, g, b, a = abajo
                resto = a * (1 - c)
                t = c + resto
                px[i] = ((r1 * c + r * resto) / t, (g1 * c + g * resto) / t, (b1 * c + b * resto) / t, t)

    def redondeado(self, color: str, margen: float = 0, radio: float = 0, contorno: float | None = None):
        """Rectángulo redondeado a `margen` px del borde; con `contorno`, solo una raya de ese ancho hacia adentro."""
        def caja(m, r):
            x, y = self.ancho - m, self.alto - m
            return _orientar(_aplanar([(m, m), (x, m), (x, y), (m, y)], max(0, r), True))
        anillos = [caja(margen, radio)]
        if contorno is not None:
            anillos.append(caja(margen + contorno, radio - contorno)[::-1])
        self._pintar(_cubrir(anillos, self.ancho, self.alto), rgb(color))

    def _capas(self, capas, colores, x0, y0, lado):
        x0, y0 = round(x0), round(y0)
        for tono, coberturas in capas:
            if tono == 3:
                coberturas = [(i, c * SUAVE) for i, c in coberturas]
            if (x0, y0) != (0, 0) or lado != self.ancho:
                corridas = []
                for i, c in coberturas:
                    x, y = i % lado + x0, i // lado + y0
                    if 0 <= x < self.ancho and 0 <= y < self.alto:
                        corridas.append((y * self.ancho + x, c))
                coberturas = corridas
            self._pintar(coberturas, None if tono == 0 else colores[tono])

    def icono(self, nombre: str, color: str, x0: float = 0, y0: float = 0, lado: int | None = None,
              color2: str | None = None, color3: str | None = None, giro: float = 0):
        """El ícono en un cuadro de `lado` px con la esquina en (x0, y0). `color2` es el acento; `color3`, de dónde sale
        el relleno suave (si no se pasa, del acento). `giro`, en grados y horario, es solo para "trabajando"."""
        lado = round(lado or self.ancho)
        colores = {1: rgb(color), 2: rgb(color2 or color), 3: rgb(color3 or color2 or color)}
        self._capas(_capas("icono", nombre, lado, giro % 360), colores, x0, y0, lado)

    def marca(self, nombre: str, x0: float = 0, y0: float = 0, lado: int | None = None, colores: dict | None = None):
        lado = round(lado or self.ancho)
        paleta = {**COLORES_MARCA[nombre], **(colores or {})}
        self._capas(_capas("marca", nombre, lado), {t: rgb(c) for t, c in paleta.items()}, x0, y0, lado)

    def bytes_rgba(self) -> bytes:
        salida = bytearray(self.ancho * self.alto * 4)
        for i, p in enumerate(self.px):
            if p:
                salida[i * 4:i * 4 + 4] = bytes((round(p[0]), round(p[1]), round(p[2]), round(p[3] * 255)))
        return bytes(salida)

    def png(self, estirar: tuple[int, int] = (0, 0)) -> bytes:
        """`estirar` repite esa cantidad de veces la columna y la fila del medio. Es para los marcos estirables: Tk
        rellena el centro pegando copias una por una, y con un centro de 2 px una tarjeta grande tarda segundos."""
        datos, paso, medio = self.bytes_rgba(), self.ancho * 4, self.ancho // 2 * 4
        filas = []
        for y in range(self.alto):
            fila = datos[y * paso:(y + 1) * paso]
            fila = b"\x00" + fila[:medio] + fila[medio:medio + 4] * estirar[0] + fila[medio:]
            filas += [fila] * (1 + (estirar[1] if y == self.alto // 2 else 0))
        filas, ancho, alto = b"".join(filas), self.ancho + estirar[0], self.alto + estirar[1]

        def bloque(tipo: bytes, cuerpo: bytes) -> bytes:
            return struct.pack(">I", len(cuerpo)) + tipo + cuerpo + struct.pack(">I", zlib.crc32(tipo + cuerpo))
        return (b"\x89PNG\r\n\x1a\n" + bloque(b"IHDR", struct.pack(">IIBBBBB", ancho, alto, 8, 6, 0, 0, 0))
                + bloque(b"IDAT", zlib.compress(filas, 6)) + bloque(b"IEND", b""))


def png_icono(nombre: str, lado: int, color: str, color2: str | None = None, color3: str | None = None,
              giro: float = 0) -> bytes:
    """PNG con transparencia de un ícono a `lado` píxeles de pantalla (ya multiplicados por la escala)."""
    l = Lienzo(lado)
    l.icono(nombre, color, color2=color2, color3=color3, giro=giro)
    return l.png()


def png_marca(nombre: str, lado: int, colores: dict | None = None) -> bytes:
    """PNG de la marca. Hasta cierto tamaño usa sola el dibujo simplificado."""
    l = Lienzo(lado)
    l.marca(nombre, colores=colores)
    return l.png()


def ico(nombre: str, tamanos=TAMANOS_ICO, colores: dict | None = None) -> bytes:
    """El .ico de una marca. Los tamaños chicos van sin comprimir y el de 256 en PNG, que es lo que lee todo Windows."""
    imagenes = []
    for lado in tamanos:
        l = Lienzo(lado)
        l.marca(nombre, colores=colores)
        if lado >= 256:
            imagenes.append((lado, l.png()))
            continue
        rgba, filas, mascara = l.bytes_rgba(), [], []
        for y in reversed(range(lado)):
            fila = rgba[y * lado * 4:(y + 1) * lado * 4]
            bgra = bytearray(fila)
            bgra[0::4], bgra[2::4] = fila[2::4], fila[0::4]
            filas.append(bytes(bgra))
            bits = 0
            for a in fila[3::4]:
                bits = bits << 1 | (a < 128)
            sobra = -lado % 32
            mascara.append((bits << sobra).to_bytes((lado + sobra) // 8, "big"))
        cabeza = struct.pack("<IiiHHIIiiII", 40, lado, lado * 2, 1, 32, 0, 0, 0, 0, 0, 0)
        imagenes.append((lado, cabeza + b"".join(filas) + b"".join(mascara)))
    salida, lugar = struct.pack("<HHH", 0, 1, len(imagenes)), 6 + 16 * len(imagenes)
    for lado, datos in imagenes:
        salida += struct.pack("<BBBBHHII", lado % 256, lado % 256, 0, 0, 1, 32, len(datos), lugar)
        lugar += len(datos)
    return salida + b"".join(datos for _, datos in imagenes)


# --- SVG ------------------------------------------------------------------------------------------------------

def _svg(formas, cuadro, colores) -> str:
    n = lambda v: f"{v:.2f}".rstrip("0").rstrip(".")
    ruta = lambda pts, cerrada: "M" + "L".join(f"{n(x)} {n(y)}" for x, y in pts) + ("Z" if cerrada else "")
    partes, mascaras = [], 0
    for tono, tipo, *d in formas:
        color = "#000" if tono == 0 else colores[tono]
        ancho = TRAZO if tipo in "lprca" else GRUESO if tipo in "LA" else d.pop(0) if tipo == "T" else 0
        pinta = (f'fill="none" stroke="{color}" stroke-width="{n(ancho)}" stroke-linecap="round" stroke-linejoin="round"'
                 if ancho else f'fill="{color}"') + (f' opacity="{SUAVE}"' if tono == 3 else "")
        if tipo in "lpLPT":
            cerrada = tipo in "pP"
            radio = d[1] if len(d) > 1 else 0
            forma = f'<path d="{ruta(_aplanar(d[0], radio, cerrada), cerrada)}" {pinta}/>'
        elif tipo in "rR":
            x, y, an, al, *radio = d
            forma = (f'<rect x="{n(x)}" y="{n(y)}" width="{n(an)}" height="{n(al)}"'
                     + (f' rx="{n(radio[0])}"' if radio else "") + f" {pinta}/>")
        elif tipo in "cC":
            forma = f'<circle cx="{n(d[0])}" cy="{n(d[1])}" r="{n(d[2])}" {pinta}/>'
        else:
            cx, cy, r, a, b = d
            b = min(b, a + 359.99)   # la vuelta entera: un arco que termina donde empieza no se dibuja
            (x0, y0), (x1, y1) = [(cx + r * math.cos(math.radians(g)), cy + r * math.sin(math.radians(g))) for g in (a, b)]
            forma = f'<path d="M{n(x0)} {n(y0)}A{n(r)} {n(r)} 0 {int(b - a > 180)} 1 {n(x1)} {n(y1)}" {pinta}/>'
        if tono:
            partes.append(forma)
        else:
            mascaras += 1
            partes = [f'<mask id="h{mascaras}" maskUnits="userSpaceOnUse" x="0" y="0" width="{cuadro}" height="{cuadro}">'
                      f'<rect width="{cuadro}" height="{cuadro}" fill="#fff"/>{forma}</mask>'
                      f'<g mask="url(#h{mascaras})">' + "".join(partes) + "</g>"]
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {cuadro} {cuadro}">' + "".join(partes) + "</svg>\n"


def svg_icono(nombre: str, color: str = "currentColor", color2: str | None = None,
              color3: str | None = None) -> str:
    return _svg(ICONOS[nombre], CUADRO, {1: color, 2: color2 or color, 3: color3 or color2 or color})


def svg_marca(nombre: str, colores: dict | None = None, lado: int = 256) -> str:
    """`lado` elige el dibujo: la marca tiene uno propio para 16, para 20 y para 24 px."""
    cuadro, formas = next(d for hasta, d in MARCAS[nombre] if lado <= hasta)
    return _svg(formas, cuadro, {**COLORES_MARCA[nombre], **(colores or {})})


def _medir() -> int:
    """Cuánto tarda la familia y si el trazo es el mismo a 16, 18 y 20 en cada escala. Devuelve 1 si algo no da."""
    import time
    mal = 0
    for lado in (18, 36):
        _capas.cache_clear()
        t = time.perf_counter()
        for nombre in ICONOS:
            png_icono(nombre, lado, "#1B1E23", "#2159C9")
        ms = (time.perf_counter() - t) * 1000
        mal += ms > 500
        print(f"{len(ICONOS)} íconos de {lado} px: {ms:.0f} ms")

    def alto(nombre, lado):   # la primera raya que cruza la columna del medio, contada en el dibujo ya hecho
        filas = sorted(i // lado for _, puntos in _capas("icono", nombre, lado)
                       for i, c in puntos if i % lado == lado // 2 and c > 0.5)
        return next((n for n, f in enumerate(filas) if f != filas[0] + n), len(filas))
    print("trazo simple y doble, en px, a " + ", ".join(map(str, BASES)))
    for escala, esperado in GROSORES.items():
        medidos = [(alto("menu", round(b * escala)), alto("mas_pesados", round(b * escala))) for b in BASES]
        bien = set(medidos) == {esperado}
        mal += not bien
        print(f"  {escala:4.0%}  simple {' '.join(str(m[0]) for m in medidos)}   doble {' '.join(str(m[1]) for m in medidos)}"
              f"   {'ok' if bien else 'MAL'}")
    return 1 if mal else 0


def main(args: list[str]) -> int:
    from pathlib import Path
    if len(args) == 2 and args[0] == "--svg":
        carpeta = Path(args[1])
        carpeta.mkdir(parents=True, exist_ok=True)
        for nombre in ICONOS:
            (carpeta / f"{nombre}.svg").write_text(svg_icono(nombre), encoding="utf-8")
        for nombre in MARCAS:
            (carpeta / f"marca_{nombre}.svg").write_text(svg_marca(nombre), encoding="utf-8")
            (carpeta / f"marca_{nombre}_16.svg").write_text(svg_marca(nombre, lado=16), encoding="utf-8")
        print(f"{len(ICONOS)} íconos y {len(MARCAS)} marcas en {carpeta}")
        return 0
    if len(args) == 3 and args[0] == "--ico" and args[1] in MARCAS:
        Path(args[2]).write_bytes(ico(args[1]))
        return 0
    if args == ["--medir"]:
        return _medir()
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
