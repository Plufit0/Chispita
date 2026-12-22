import io
import os
import zipfile

import pytest

from chispita_core import repos
from chispita_core.repos import ErrorRepo, bajar, interpretar, urls_zip


@pytest.mark.parametrize('texto,clonar,resto', [
    ('https://github.com/ana/juego', 'https://github.com/ana/juego.git', None),
    ('https://github.com/ana/juego.git/', 'https://github.com/ana/juego.git', None),
    ('github.com/ana/juego', 'https://github.com/ana/juego.git', None),
    ('ana/juego', 'https://github.com/ana/juego.git', None),
    ('"https://www.github.com/ana/juego/issues/4"', 'https://github.com/ana/juego.git', None),
    ('https://github.com/ana/juego/tree/nube/x/src', 'https://github.com/ana/juego.git', 'nube/x/src'),
    ('https://gitlab.com/g/sub/juego/-/tree/main', 'https://gitlab.com/g/sub/juego.git', 'main'),
    ('https://codeberg.org/ana/juego/src/branch/main', 'https://codeberg.org/ana/juego.git', 'main'),
    ('https://git.ejemplo.org:3000/ana/juego', 'https://git.ejemplo.org:3000/ana/juego.git', None),
    ('git@github.com:ana/juego.git', 'git@github.com:ana/juego.git', None),
    ('https://clave@github.com/ana/juego', 'https://github.com/ana/juego.git', None),
])
def test_interpretar(texto, clonar, resto):
    i = interpretar(texto)
    assert (i['nombre'], i['clonar'], i['resto']) == ('juego', clonar, resto)


@pytest.mark.parametrize('texto', ['', 'hola', '--upload-pack=x', 'ext::sh -c id', 'https://github.com/ana',
                                   'C:/Users/x', 'ftp://x.com/a/b', 'https://github.com/a/b c'])
def test_direcciones_que_no_van(texto):
    with pytest.raises(ErrorRepo):
        interpretar(texto)
    assert not bajar(texto)['ok']


def test_direcciones_de_zip():
    z = lambda u, r=None: urls_zip(interpretar(u), r)[0]
    assert z('ana/juego') == 'https://codeload.github.com/ana/juego/zip/HEAD'
    assert z('ana/juego', 'nube/x') == 'https://codeload.github.com/ana/juego/zip/refs/heads/nube/x'
    assert z('https://gitlab.com/ana/juego', 'main') == 'https://gitlab.com/ana/juego/-/archive/main/juego-main.zip'
    assert z('https://x.com/a.zip') == 'https://x.com/a.zip'


def test_clonar_crea_subcarpeta_y_no_pisa(repo_origen, tmp_path):
    url, destino = repo_origen.as_uri(), str(tmp_path / 'bajados') + '/'
    r = bajar(url, destino)
    assert r['ok'] and r['metodo'] == 'git', r['contenido']
    final = tmp_path / 'bajados' / 'origen'
    assert (final / 'a.txt').read_text() == 'uno'
    (final / 'a.txt').write_text('mío')
    r = bajar(url, destino)
    assert not r['ok'] and (final / 'a.txt').read_text() == 'mío'


def test_rama_con_barra(repo_origen, tmp_path):
    url = repo_origen.as_uri()
    assert repos._rama_de_resto(url, 'nube/arreglo/src') == 'nube/arreglo'
    assert repos._rama_de_resto(url, 'otra/cosa') is None
    r = bajar(url, str(tmp_path / 'r'), rama='nube/arreglo')
    assert r['ok'] and (tmp_path / 'r' / 'a.txt').read_text() == 'dos'
    assert not bajar(url, str(tmp_path / 'r2'), rama='--upload-pack=x')['ok']


def _zip(ruta, archivos):
    with zipfile.ZipFile(ruta, 'w') as z:
        for nombre, texto in archivos.items():
            z.writestr(nombre, texto)
    return ruta.as_uri()


def test_zip_saca_la_carpeta_de_mas(tmp_path):
    url = _zip(tmp_path / 'juego.zip', {'juego-main/a.txt': 'hola', 'juego-main/src/b.txt': 'b'})
    r = bajar(url, str(tmp_path / 'bajados') + '/')
    assert r['ok'] and r['metodo'] == 'zip', r['contenido']
    assert (tmp_path / 'bajados' / 'juego' / 'src' / 'b.txt').read_text() == 'b'
    assert os.listdir(tmp_path / 'bajados') == ['juego']      # sin restos temporales


@pytest.mark.parametrize('nombre', ['../afuera.txt', '/afuera.txt', 'C:/afuera.txt', 'a/../../afuera.txt'])
def test_zip_tramposo(tmp_path, nombre):
    url = _zip(tmp_path / 'malo.zip', {'ok.txt': 'x', nombre: 'x'})
    r = bajar(url, str(tmp_path / 'd' / 'bajado'))
    assert not r['ok']
    assert os.listdir(tmp_path / 'd') == [] and not (tmp_path / 'afuera.txt').exists()


def test_sin_git_usa_zip(monkeypatch, tmp_path):
    """Sin git instalado: baja el zip del servidor; con /tree/rama prueba esa rama."""
    datos = io.BytesIO()
    with zipfile.ZipFile(datos, 'w') as z:
        z.writestr('juego-HEAD/a.txt', 'hola')
    pedidas = []

    def falso(url, archivo, avance=None):
        pedidas.append(url)
        with open(archivo, 'wb') as f:
            f.write(datos.getvalue() if url.endswith('/nube') else b'<html>')
    monkeypatch.setattr(repos, 'hay_git', lambda: False)
    monkeypatch.setattr(repos, '_descargar', falso)
    r = bajar('https://github.com/ana/juego/tree/nube/src', str(tmp_path / 'j'))
    assert r['ok'] and r['metodo'] == 'zip' and (tmp_path / 'j' / 'a.txt').exists()
    assert [p.rsplit('refs/heads/')[1] for p in pedidas] == ['nube/src', 'nube']
    assert not bajar('ana/juego', str(tmp_path / 'k'), metodo='git')['ok']
