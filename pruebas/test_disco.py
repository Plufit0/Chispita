"""Lo que escribe, mueve o borra: que nunca haga más de lo que se pidió, y que lo que informa sea verdad."""
import os
import subprocess
import zipfile

import pytest

import chispita
from chispita_core import acciones, io as motor_io, ops, repos
from chispita_core.parser import parsear_supertexto
from test_motor import FIN, REEMPLAZO


def _estados(texto, **kw):
    return [r['status'] for r in chispita.procesar_supertexto(texto, auto_commit=False, **kw)['results']]


@pytest.fixture
def carpeta(tmp_path, monkeypatch):
    c = tmp_path / 'p'
    (c / 'sub').mkdir(parents=True)
    (c / 'a.txt').write_text('uno\n')
    (c / 'sub' / 'b.txt').write_text('dos\n')
    monkeypatch.chdir(c)
    return c


@pytest.fixture
def papelera(monkeypatch):
    """La papelera, de mentira: anota qué le mandan."""
    tirados = []
    monkeypatch.setattr(ops, '_HAY_SEND2TRASH', True)
    monkeypatch.setattr(ops, 'send2trash', tirados.append, raising=False)
    return tirados


# Borrar

@pytest.mark.parametrize('ruta', ['', '.', './', 'res://', '..', 'sub/..', '/', '~'])
def test_eliminar_nunca_borra_el_proyecto_entero(carpeta, ruta, monkeypatch):
    """ELIMINAR sin ruta borraba toda la carpeta del proyecto. El borrado va anulado antes de probar: si alguna vez se
    pierde la protección, la prueba tiene que fallar, no borrar el disco de quien la corre."""
    borrados = []
    for modulo, nombre in ((motor_io.shutil, 'rmtree'), (motor_io.os, 'remove'), (motor_io.os, 'rmdir')):
        monkeypatch.setattr(modulo, nombre, lambda r, *a, **k: borrados.append(r))
    ruta = ':' + os.path.expanduser(ruta) if ruta else ''
    assert _estados(f'---ELIMINAR{ruta}---\n{FIN}\n') == ['error']
    assert borrados == []


def test_eliminar_carpeta_con_archivos_de_solo_lectura(carpeta):
    """Los de adentro de .git lo son, y en Windows no se dejan borrar."""
    os.chmod(carpeta / 'sub' / 'b.txt', 0o444)
    assert _estados(f'---ELIMINAR:./sub---\n{FIN}\n') == ['ok']
    assert not (carpeta / 'sub').exists()


@pytest.mark.parametrize('cuerpo', ['older_than: 6 meses', 'min_size: 1,5GB', 'max_size: mucho', 'newer_than: ayer',
                                    'older_then: 6m', 'depth: poco', 'max_affected: mil', 'only:'])
def test_un_filtro_mal_escrito_no_manda_todo_a_la_papelera(carpeta, papelera, cuerpo):
    """Un filtro que no se entendía se ignoraba: iba todo a la papelera."""
    res = chispita.procesar_supertexto(f'---TRASH:{carpeta / "sub"}---\n{cuerpo}\n{FIN}\n', auto_commit=False)['results']
    assert [r['status'] for r in res] == ['error'] and papelera == []
    assert 'no se hizo nada' in res[0]['error'] and cuerpo.split(':')[0] in res[0]['error']


def test_papelera_con_filtro_bien_escrito(carpeta, papelera):
    assert _estados(f'---TRASH:{carpeta}---\nonly: b.*\nmax_size: 1KB\n{FIN}\n') == ['ok']
    assert [os.path.basename(t) for t in papelera] == ['b.txt']


def test_papelera_no_acepta_la_carpeta_en_la_que_se_trabaja(carpeta, papelera):
    assert _estados(f'---TRASH:.---\n{FIN}\n') == ['error'] and papelera == []


# Simulacro

@pytest.mark.parametrize('valor', ['true', 'True', 'sí', 'verdadero', 'on', 'true # probar primero'])
def test_simulacro_escrito_de_cualquier_forma(carpeta, papelera, valor):
    """Un valor raro en dry_run se tomaba como 'no' y ejecutaba en serio."""
    _estados(f'---BATCH_MOVE---\ndry_run: {valor}\na.txt -> x.txt\n{FIN}\n---ELIMINAR:./sub---\ndry_run: {valor}\n{FIN}\n'
             f'---TRASH:a.txt---\ndry_run: {valor}\n{FIN}\n')
    assert (carpeta / 'a.txt').exists() and (carpeta / 'sub').exists() and papelera == []


def test_simulacro_apagado_ejecuta(carpeta):
    assert _estados(f'---BATCH_MOVE---\ndry_run: false\na.txt -> x.txt\n{FIN}\n') == ['ok']
    assert (carpeta / 'x.txt').exists()


def test_el_simulacro_tiene_en_cuenta_los_pasos_anteriores(carpeta):
    """Crear un archivo y después cambiarlo daba error en el simulacro, aunque de verdad anda."""
    st = (f'---CREAR:./n.py---\nx = 1\n{FIN}\n' + REEMPLAZO.format(f='n.py', v='x = 1', n='x = 2')
          + REEMPLAZO.format(f='n.py', v='x = 2', n='x = 3') + f'---ELIMINAR:./n.py---\n{FIN}\n'
          + REEMPLAZO.format(f='n.py', v='x = 3', n='x = 4') + f'---ELIMINAR:./noexiste---\n{FIN}\n')
    assert _estados(st, dry_run=True) == ['dry_run'] * 4 + ['error'] * 2
    assert _estados(st) == ['not_applied'] * 4 + ['error'] * 2, 'de verdad fallan los mismos, y no se hace ninguno'
    bien = st.split('---REPLACE_BLOCK')
    bien = '---REPLACE_BLOCK'.join(bien[:3]) + f'---ELIMINAR:./noexiste---\n{FIN}\n'
    assert _estados(bien) == ['ok'] * 4 + ['error'], 'borrar lo que ya no está no frena lo demás'


def test_el_simulacro_ve_dos_archivos_que_van_al_mismo_lugar(carpeta):
    st = f'---BATCH_MOVE---\na.txt -> t/x.txt\nsub/b.txt -> t/x.txt\n{FIN}\n'
    assert _estados(st, dry_run=True) == _estados(st) == ['ok', 'skip']


def test_el_simulacro_no_escribe_exportaciones(carpeta):
    chispita.procesar_supertexto(f'---EXPORT_SIZES:.---\noutput_to: x.csv\n{FIN}\n', dry_run=True)
    assert not (carpeta / 'exports').exists()


def test_un_lote_simulado_no_se_informa_como_hecho(carpeta):
    """Con dry_run adentro del texto, la consola y Claude leían 'ok 1' sin que se moviera nada."""
    for st in (f'---BATCH_MOVE---\ndry_run: true\na.txt -> x.txt\n{FIN}\n',
               f'---CONFIG---\ndry_run: true\n{FIN}\n---BATCH_MOVE---\na.txt -> x.txt\n{FIN}\n'):
        ok, texto = acciones.aplicar(st, carpeta)
        assert ok and 'ok 0' in texto and 'simulados 1' in texto, texto


# Mover y renombrar

def test_mover_nunca_pisa(carpeta):
    assert _estados(f'---BATCH_MOVE---\na.txt -> sub/b.txt\n{FIN}\n') == ['skip']
    assert (carpeta / 'sub' / 'b.txt').read_text() == 'dos\n' and (carpeta / 'a.txt').exists()


def test_mover_avisa_si_un_renglon_no_se_entiende(carpeta):
    """Un renglón sin flecha se salteaba sin decir nada."""
    assert _estados(f'---BATCH_MOVE---\na.txt x.txt\n{FIN}\n') == ['error']


def test_cambiar_solo_mayusculas(carpeta):
    """En Windows 'A.txt' y 'a.txt' son el mismo archivo: decía que el destino ya existía."""
    assert _estados(f'---BATCH_RENAME:.---\npattern: a\\.txt\ntemplate: A.txt\ndepth: 0\n{FIN}\n') == ['ok']
    assert 'A.txt' in os.listdir(carpeta)


# Editar

def test_reemplazar_no_toca_ningun_otro_byte(carpeta):
    (carpeta / 'm.txt').write_bytes(b'\xef\xbb\xbfuno\r\ndos\ntres\r\ncuatro')
    assert _estados(REEMPLAZO.format(f='m.txt', v='tres', n='3\n3')) == ['ok']
    assert (carpeta / 'm.txt').read_bytes() == b'\xef\xbb\xbfuno\r\ndos\n3\r\n3\r\ncuatro'


def test_si_no_se_puede_escribir_no_se_pierde_lo_que_habia(carpeta):
    assert _estados(f'---CREAR:./a.txt---\nmal \ud800\n{FIN}\n') == ['error']
    assert (carpeta / 'a.txt').read_text() == 'uno\n'


def test_la_salida_a_archivo_no_sale_de_exports(carpeta):
    chispita.procesar_supertexto(f'---EXPORT_SIZES:.---\noutput_to: ../a.txt\n{FIN}\n')
    chispita.procesar_supertexto(f'---EXPORT_SIZES:.---\noutput_to: {carpeta / "a.txt"}\n{FIN}\n')
    assert (carpeta / 'a.txt').read_text() == 'uno\n'


# Comandos rotos: se avisa, no se tragan

def test_un_comando_cortado_o_mal_armado_se_informa(carpeta):
    """La IA a veces corta la respuesta por la mitad."""
    for st in (f'---CREAR:./n.txt---\nx\n{FIN}\n---CREAR:./cortado.txt---\nhola',
               f'---CREAR:./n.txt---\nx\n{FIN}\n---REPLACE_BLOCK:./n.txt---\nsin etiquetas\n{FIN}\n'):
        assert _estados(st) == ['not_applied', 'error']
        ok, texto = acciones.aplicar(st, carpeta)
        assert not ok and 'errores 1' in texto
    assert not (carpeta / 'cortado.txt').exists() and not (carpeta / 'n.txt').exists(), 'todo o nada'
    assert len(parsear_supertexto(f'---CREAR:./n.txt---\nx\n{FIN}\nListo, ---con esto--- alcanza.\n---\n')) == 1


# Guardar versiones

def _commits(carpeta):
    r = subprocess.run(['git', 'log', '--format=%s'], cwd=carpeta, capture_output=True, text=True)
    return r.stdout.split('\n')[:-1] if r.returncode == 0 else []


@pytest.fixture
def git_con_nombre(monkeypatch):
    for quien in ('AUTHOR', 'COMMITTER'):
        monkeypatch.setenv(f'GIT_{quien}_NAME', 'x')
        monkeypatch.setenv(f'GIT_{quien}_EMAIL', 'x@x')


def test_sin_cambios_no_hay_commit(carpeta, git_con_nombre):
    chispita.procesar_supertexto(f'---ELIMINAR:./a.txt---\ndry_run: true\n{FIN}\n---ELIMINAR:./noexiste---\n{FIN}\n')
    assert not (carpeta / '.git').exists()
    chispita.procesar_supertexto(f'---CREAR:./n.txt---\nx\n{FIN}\n')
    assert _commits(carpeta) == ['Chispita: 1 CREAR']


def test_guardar_antes_de_viajar_guarda_el_proyecto(carpeta, git_con_nombre, tmp_path, monkeypatch):
    """La ventana corre en su propia carpeta: el guardado automático iba a parar ahí y no al proyecto."""
    otra = tmp_path / 'programa'
    otra.mkdir()
    monkeypatch.chdir(otra)
    motor_io.run_git_commit('antes', silencioso=True, cwd=str(carpeta))
    assert _commits(carpeta) == ['antes'] and not (otra / '.git').exists()


# Bajar un repo

def test_un_zip_no_puede_traer_configuracion_de_git(tmp_path):
    """Una carpeta .git ajena puede hacer que git ejecute lo que diga."""
    malo = tmp_path / 'x.zip'
    with zipfile.ZipFile(malo, 'w') as z:
        z.writestr('juego/a.txt', 'hola')
        z.writestr('juego/.git/config', '[core]\n\tfsmonitor = algo\n')
        z.writestr('juego/sub/.GIT/config', 'x')
    r = repos.bajar(malo.as_uri(), str(tmp_path / 'd' / 'juego'))
    assert r['ok'] and sorted(os.listdir(tmp_path / 'd' / 'juego')) == ['a.txt']


@pytest.mark.parametrize('url', ['https://github.com:abc/ana/juego', 'https://[mal/ana/juego'])
def test_una_direccion_rota_da_un_mensaje(url, tmp_path):
    r = repos.bajar(url, str(tmp_path / 'x'))
    assert not r['ok'] and r['contenido'].startswith('[ERROR]')


def test_si_git_se_corta_no_queda_una_carpeta_a_medias(tmp_path, monkeypatch):
    destino = tmp_path / 'juego'

    def cortado(info, final, rama, historial):
        os.makedirs(os.path.join(final, '.git'))
        raise subprocess.TimeoutExpired('git', 1)
    monkeypatch.setattr(repos, 'hay_git', lambda: True)
    monkeypatch.setattr(repos, '_clonar', cortado)
    assert not repos.bajar('ana/juego', str(destino), metodo='git')['ok']
    assert not destino.exists()
