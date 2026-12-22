"""
tools/pantalla_windows.py ANCHO ALTO ESCALA
===========================================
Solo para las máquinas de prueba de GitHub: pone la pantalla en ese tamaño y en
esa escala (100, 125, 150…), y cuenta cómo quedó. No hace falta en una PC normal.
"""
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes

ESCALAS = (100, 125, 150, 175, 200)
u32 = ctypes.WinDLL('user32')


class DEVMODE(ctypes.Structure):
    _fields_ = [('nombre', wintypes.WCHAR * 32), ('v1', wintypes.WORD), ('v2', wintypes.WORD), ('tamano', wintypes.WORD),
                ('extra', wintypes.WORD), ('campos', wintypes.DWORD), ('varios', ctypes.c_byte * 16),
                ('color', ctypes.c_short), ('duplex', ctypes.c_short), ('resol_y', ctypes.c_short),
                ('tt', ctypes.c_short), ('juntar', ctypes.c_short), ('forma', wintypes.WCHAR * 32),
                ('logpixels', wintypes.WORD), ('bits', wintypes.DWORD), ('ancho', wintypes.DWORD), ('alto', wintypes.DWORD),
                ('banderas', wintypes.DWORD), ('frecuencia', wintypes.DWORD), ('resto', wintypes.DWORD * 8)]


def modos():
    n, vistos = 0, set()
    while True:
        m = DEVMODE(tamano=ctypes.sizeof(DEVMODE))
        if not u32.EnumDisplaySettingsW(None, n, ctypes.byref(m)):
            return sorted(vistos)
        vistos.add((m.ancho, m.alto))
        n += 1


def main():
    ancho, alto, escala = map(int, sys.argv[1:4])
    disponibles = modos()
    print('tamaños que ofrece esta máquina:', disponibles)
    entran = [(a, h) for a, h in disponibles if a >= ancho and h >= alto]
    elegido = min(entran, key=lambda t: t[0] * t[1]) if entran else max(disponibles, key=lambda t: t[0] * t[1])
    m = DEVMODE(tamano=ctypes.sizeof(DEVMODE), campos=0x80000 | 0x100000)
    m.ancho, m.alto = elegido
    print('tamaño', elegido, 'resultado', u32.ChangeDisplaySettingsW(ctypes.byref(m), 1))
    time.sleep(2)
    # Lo mismo que elegir la escala en Configuración: pasos desde la recomendada
    print('escala', escala, 'resultado', u32.SystemParametersInfoW(0x9F, ESCALAS.index(escala), None, 1))
    time.sleep(3)
    subprocess.run([sys.executable, '-c', 'import ctypes, tkinter; ctypes.windll.shcore.SetProcessDpiAwareness(1); '
                    'r = tkinter.Tk(); print("un programa nuevo ve:", r.winfo_screenwidth(), r.winfo_screenheight(), '
                    'round(r.winfo_fpixels("1i") / 0.96), "%")'], check=True)


if __name__ == '__main__':
    main()
