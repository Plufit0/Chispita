import glob
import os
import re
import string
import time

import pytest
from conftest import RAIZ

import iconos
import identidad as ident
from chispita_core.i18n import translator


@pytest.mark.parametrize('nombre,valor,minimo', ident.medir())
def test_contraste(nombre, valor, minimo):
    assert valor >= minimo, nombre


@pytest.mark.parametrize('nombre', iconos.ICONOS)
def test_iconos_dentro_del_cuadro(nombre):
    lado = 2 * iconos.CUADRO
    lienzo = iconos.Lienzo(lado)
    lienzo.icono(nombre, '#000000')
    pintados = [i for i, p in enumerate(lienzo.px) if p and p[3]]
    assert pintados, 'no dibuja nada'
    assert all(0 < i % lado < lado - 1 and 0 < i // lado < lado - 1 for i in pintados), 'toca el borde'


def test_ningun_icono_repetido():
    dibujos = [repr(d) for d in iconos.ICONOS.values()]
    assert len(set(dibujos)) == len(dibujos)


def _huecos(texto):
    return sorted(c for _, c, _, _ in string.Formatter().parse(texto) if c)


@pytest.mark.parametrize('clave', translator.data)
def test_cada_texto_en_los_dos_idiomas(clave):
    d = translator.data[clave]
    assert set(d) == {'es', 'en'} and d['es'].strip() and d['en'].strip()
    if clave not in ('log_invalid_supertext',):
        assert _huecos(d['es']) == _huecos(d['en'])


def test_no_falta_ningun_texto():
    faltan = set()
    for f in glob.glob(os.path.join(RAIZ, '*.py')) + glob.glob(os.path.join(RAIZ, 'chispita_core', '*.py')):
        codigo = open(f, encoding='utf-8').read()
        claves = re.findall(r"(?:\b_t|\bT|\.t|translator\.get)\(\s*'(\w+)'\s*[,)]", codigo)
        faltan |= {c for c in claves if c not in translator.data}
    assert not faltan


def _ejecutar(app, raiz, supertexto):
    app.commands_text.delete('1.0', 'end')
    app.commands_text.insert('1.0', supertexto + '\n<<<' + 'END>>>')
    app.execute_commands_direct()
    limite = time.time() + 30
    while app.is_running and time.time() < limite:
        raiz.update()
        time.sleep(0.02)
    return app._estado_actual[0]


def test_la_ventana_abre_ejecuta_y_cambia_de_idioma(tmp_path, monkeypatch):
    tk = pytest.importorskip('tkinter')
    try:
        raiz = tk.Tk()
    except tk.TclError:
        pytest.skip('sin pantalla')
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'gui_config.json').write_text('{"language": "es"}')
    import gui
    monkeypatch.setattr(gui, 'detectar_faltantes', lambda base: [])
    app = gui.ChispitaGUI(raiz)
    raiz.update()
    assert 'Pegar y ejecutar' in app.btn_run.cget('text')
    (tmp_path / 'p').mkdir()
    app.project_path.set(str(tmp_path / 'p'))
    assert _ejecutar(app, raiz, '---EXPORT_TREE:.---') == 'status_export'
    e = _ejecutar(app, raiz, '---TRASH:./noexiste---')
    assert e == 'status_problem', app.output_text.get('1.0', 'end')
    assert _ejecutar(app, raiz, '---TRASH:./noexiste---\ndry_run: true') == 'status_problem'
    app.toggle_language()
    raiz.update()
    assert 'Paste and run' in app.btn_run.cget('text')
    raiz.destroy()
    translator.set_language('es')
