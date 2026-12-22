"""Pruebas de Chispita:  pip install pytest  y después  python -m pytest pruebas
No usan internet ni tocan nada fuera de carpetas temporales."""
import os
import subprocess
import sys
import time

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
os.environ['CHISPITA_LANG'] = 'es'


def git(*args, cwd):
    subprocess.run(['git', '-c', 'user.name=x', '-c', 'user.email=x@x', '-c', 'init.defaultBranch=main',
                    '-c', 'commit.gpgsign=false', *args], cwd=cwd, check=True, capture_output=True)


def ventana_nueva():
    """tk.Tk(), o saltear la prueba si no hay pantalla. En Windows, abrir y cerrar muchas en el mismo proceso a veces
    falla al leer los archivos de Tcl (es de Python, no de Chispita): se reintenta, y si no hay caso falla la prueba."""
    import tkinter as tk
    for quedan in range(9, -1, -1):
        try:
            return tk.Tk()
        except tk.TclError as e:
            if os.name != 'nt':
                pytest.skip(f'sin pantalla: {e}')
            if not quedan:
                raise
            time.sleep(0.2)


@pytest.fixture(autouse=True)
def _aislado(tmp_path_factory, monkeypatch):
    """El registro de operaciones (~/.chispita) va a una carpeta de mentira."""
    casa = str(tmp_path_factory.mktemp('casa'))
    monkeypatch.setenv('HOME', casa)
    monkeypatch.setenv('USERPROFILE', casa)


@pytest.fixture
def proyecto(tmp_path):
    p = tmp_path / 'juego'
    (p / 'src').mkdir(parents=True)
    (p / 'node_modules' / 'x').mkdir(parents=True)
    (p / 'node_modules' / 'x' / 'i.js').write_text('basura')
    (p / '.gitignore').write_text('*.log\nsalida/\n')
    (p / 'salida').mkdir()
    (p / 'salida' / 'a.txt').write_text('x')
    (p / 'ruido.log').write_text('x')
    (p / 'README.md').write_text('# Juego\nUn juego de prueba.\n\n## Uso\n')
    (p / 'src' / 'main.py').write_text(
        'import os\n\n\nclass Motor(object):\n    def girar(self, vueltas, *, rapido=False):\n'
        '        return vueltas\n\n\ndef main():\n    return Motor().girar(3)\n')
    (p / 'src' / 'jugador.gd').write_text(
        'class_name Jugador\nextends Node2D\n\nsignal murio\n\nfunc _ready() -> void:\n\tpass\n')
    (p / 'src' / 'icono.png').write_bytes(b'\x89PNG\0\0girar')
    (p / 'src' / 'icono.png.import').write_text('x')
    (p / 'nivel.tscn').write_text(
        '[gd_scene format=3]\n[ext_resource type="Script" path="res://src/jugador.gd" id="1_a"]\n'
        '[ext_resource type="PackedScene" path="res://moneda.tscn" id="2_b"]\n'
        '[node name="Nivel" type="Node2D"]\n[node name="Pasto" type="Node" parent="."]\n'
        + ''.join(f'[node name="g{i}" type="Sprite2D" parent="Pasto"]\nposition = Vector2({i}, 0)\n'
                  for i in range(9))
        + '[node name="Moneda" parent="." instance=ExtResource("2_b")]\n')
    return p


@pytest.fixture
def repo_origen(tmp_path):
    """Repo git local con una rama cuyo nombre lleva barra."""
    r = tmp_path / 'origen'
    r.mkdir()
    git('init', '-q', cwd=r)
    (r / 'a.txt').write_text('uno')
    git('add', '.', cwd=r)
    git('commit', '-qm', 'uno', cwd=r)
    git('checkout', '-qb', 'nube/arreglo', cwd=r)
    (r / 'a.txt').write_text('dos')
    git('commit', '-qam', 'dos', cwd=r)
    git('checkout', '-q', 'main', cwd=r)
    return r
