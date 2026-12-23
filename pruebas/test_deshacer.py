"""Que siempre se pueda volver atrás, que nada salga de la carpeta elegida y que cada archivo conserve su formato."""
import json
import os
import subprocess
import sys

import pytest
from conftest import RAIZ, git

import chispita
from chispita_core import acciones, deshacer, io as motor_io, simulacro
from chispita_core.i18n import translator
from chispita_core.utils import motivo_prohibido
from test_respuestas import APP, FIN, aplicar, cambio, como_esta, crear, proyecto  # noqa: F401


def eliminar(ruta):
    return f'---ELIMINAR:{ruta}---\n{FIN}\n'


# Volver atrás

def test_deshacer_devuelve_todo_como_estaba(proyecto):  # noqa: F811
    (proyecto / 'sub').mkdir()
    (proyecto / 'sub' / 'x.bin').write_bytes(bytes(range(256)))
    antes = como_esta(proyecto)
    aplicar(crear('nueva/carpeta/n.py') + cambio('"Hola "', '"Chau "') + cambio('def sumar', 'def suma') + crear('rep.py')
            + eliminar('sub') + '---BATCH_MOVE---\nrep.py -> otra/r.py\n' + FIN)
    assert (proyecto / 'otra' / 'r.py').exists() and not (proyecto / 'sub').exists()
    que = deshacer.resumen(deshacer.ultimo('.'))
    assert {'app.py', 'rep.py', 'sub'} <= set(que['vuelven']) and 'nueva/carpeta/n.py' in que['se_van']
    res = deshacer.deshacer('.')
    assert not res['fallas'] and como_esta(proyecto) == antes
    assert sorted(os.listdir(proyecto)) == ['app.py', 'rep.py', 'sub'], 'ni carpetas vacías'
    assert deshacer.deshacer('.') is None


def test_deshacer_de_a_una_ejecucion(proyecto):  # noqa: F811
    for n in range(3):
        aplicar(crear('n.txt', str(n)))
    for n in (1, 0):
        deshacer.deshacer('.')
        assert (proyecto / 'n.txt').read_text() == str(n)
    deshacer.deshacer('.')
    assert not (proyecto / 'n.txt').exists()


def test_lo_que_la_persona_cambio_despues_no_se_pierde(proyecto):  # noqa: F811
    aplicar(cambio('"Hola "', '"Chau "') + crear())
    (proyecto / 'app.py').write_text('lo que escribí yo', encoding='utf-8')
    (proyecto / 'n.py').write_text('esto también', encoding='utf-8')
    assert set(deshacer.resumen(deshacer.ultimo('.'))['cambiados']) == {'app.py', 'n.py'}
    res = deshacer.deshacer('.')
    assert (proyecto / 'app.py').read_text() == APP and not (proyecto / 'n.py').exists()
    assert {t for t in como_esta(res['guardado']).values()} == {'lo que escribí yo'.encode(), 'esto también'.encode()}


def test_si_falla_al_escribir_vuelve_todo_atras(proyecto, monkeypatch):  # noqa: F811
    """En la prueba andaba, y justo después otro programa tomó el archivo (o se llenó el disco)."""
    antes, escribir, veces = como_esta(proyecto), motor_io._escribir, []

    def falla_la_tercera(ruta, datos):
        veces.append(ruta)
        if len(veces) == 3:
            with open(ruta, 'wb') as f:
                f.write(datos[:2])          # a medio escribir
            raise PermissionError(13, 'Permission denied')
        escribir(ruta, datos)
    monkeypatch.setattr(motor_io, '_escribir', falla_la_tercera)
    res = aplicar(crear() + cambio('"Hola "', '"Chau "') + eliminar('rep.py') + crear('app.py', 'x') + crear('z.py'))
    assert como_esta(proyecto) == antes
    assert [r['status'] for r in res['results']] == ['not_applied'] * 3 + ['error', 'not_applied']
    assert translator.get('io_en_uso') in res['informe']
    assert deshacer.ultimo('.') is None, 'no hay nada para deshacer'


def test_un_corte_en_el_medio_igual_se_puede_deshacer(proyecto):  # noqa: F811
    """Se cerró la ventana o se cortó la luz: el respaldo quedó sin terminar."""
    antes = como_esta(proyecto)
    respaldo = deshacer.Respaldo('.')
    motor_io.crear_archivo('n/n.py', 'x', respaldo)
    motor_io.crear_archivo('app.py', 'x', respaldo)
    with open(os.path.join(respaldo.dir, deshacer.PASOS), 'a') as f:
        f.write('{"que": "escr')
    assert not deshacer.deshacer('.')['fallas'] and como_esta(proyecto) == antes


def test_cada_proyecto_tiene_lo_suyo_y_no_crece_para_siempre(proyecto, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(deshacer, 'MAX_RESPALDOS', 3)
    for n in range(6):
        aplicar(crear('n.txt', str(n)))
    base = deshacer._base('.')
    assert len(deshacer._todos(base)) == 3
    otro = tmp_path / 'otro'
    otro.mkdir()
    assert deshacer.ultimo(str(otro)) is None
    monkeypatch.setattr(deshacer, 'MAX_PESO', 1)
    aplicar(crear('n.txt', 'nuevo'))
    assert len(deshacer._todos(base)) == 1, 'el último queda siempre'


def test_deshacer_por_consola(proyecto):  # noqa: F811
    aplicar(crear())
    chis = [sys.executable, os.path.join(RAIZ, 'chis.py'), 'deshacer', '--carpeta', str(proyecto)]
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    r = subprocess.run(chis, capture_output=True, encoding='utf-8', env=env)
    assert r.returncode == 0 and 'n.py' in r.stdout and not (proyecto / 'n.py').exists()
    assert subprocess.run(chis, capture_output=True, env=env).returncode == 1


# Nada afuera de la carpeta

@pytest.mark.parametrize('ruta', ['../fuera.py', 'sub/../../fuera.py', '..\\fuera.py', 'res://../fuera.py'])
def test_nada_fuera_de_la_carpeta(proyecto, tmp_path, ruta):  # noqa: F811
    (tmp_path / 'fuera.py').write_text(APP)
    antes = como_esta(tmp_path)
    for pedido in (crear(ruta), cambio('"Hola "', 'x', ruta), eliminar(ruta), crear(str(tmp_path / 'fuera.py'))):
        res = aplicar(pedido)
        assert res['trabado'] and translator.get('io_afuera') in res['informe']
    assert como_esta(tmp_path) == antes


def test_la_ruta_completa_del_proyecto_vale(proyecto):  # noqa: F811
    aplicar(crear(str(proyecto / 'n.py')))
    assert (proyecto / 'n.py').exists()


@pytest.mark.skipif(os.name == 'nt', reason='en Windows hacer enlaces pide permisos')
def test_un_enlace_no_es_una_salida(proyecto, tmp_path):  # noqa: F811
    (tmp_path / 'afuera').mkdir()
    (tmp_path / 'afuera' / 'a.txt').write_text('x')
    os.symlink(tmp_path / 'afuera', proyecto / 'enlace')
    for pedido in (crear('enlace/n.py'), eliminar('enlace/a.txt'), cambio('x', 'y', 'enlace/a.txt')):
        assert aplicar(pedido)['trabado']
    assert os.listdir(tmp_path / 'afuera') == ['a.txt'] and (tmp_path / 'afuera' / 'a.txt').read_text() == 'x'


@pytest.mark.parametrize('ruta', ['.git/hooks/pre-commit', '.GIT/config', '.git./config', 'sub/.git/config', 'git~1/config'])
def test_no_se_escribe_adentro_de_git(proyecto, ruta):  # noqa: F811
    """Un archivo ahí adentro lo ejecuta git solo, en el próximo guardado."""
    res = aplicar(crear(ruta))
    assert res['trabado'] and translator.get('io_es_git') in res['informe']
    aplicar(f'---BATCH_MOVE---\napp.py -> {ruta}\n{FIN}')
    assert (proyecto / 'app.py').exists()
    assert not aplicar(crear('.gitignore'))['trabado']


@pytest.mark.parametrize('ruta,mal', [('a?.txt', True), ('nul', True), ('sub/con.txt', True), ('a:b.txt', True),
                                      ('conejo.txt', False), ('sub/ñandú y más.txt', False)])
def test_nombres_que_windows_no_acepta(proyecto, ruta, mal):  # noqa: F811
    if os.name == 'nt' and ruta == 'nul':
        return                      # Windows ya lo resuelve a \\.\nul: queda afuera de la carpeta
    assert (motivo_prohibido(ruta, windows=True) is not None) == mal


# El formato de cada archivo

@pytest.mark.parametrize('codificacion', ['cp1252', 'utf-8-sig', 'utf-16', 'utf-8'])
def test_cada_archivo_conserva_su_codificacion_y_sus_saltos(proyecto, codificacion):  # noqa: F811
    texto = 'año = 1\r\nniño = 2\r\n'
    for pedido, final in ((cambio('niño = 2', 'niño = 3\ncigüeña = 4', 'v.txt'), 'año = 1\r\nniño = 3\r\ncigüeña = 4\r\n'),
                          (crear('v.txt', 'ñandú = 1\nb = 2'), 'ñandú = 1\r\nb = 2\r\n')):
        (proyecto / 'v.txt').write_bytes(texto.encode(codificacion))
        assert not aplicar(pedido)['trabado']
        assert (proyecto / 'v.txt').read_bytes() == final.encode(codificacion)


def test_una_letra_que_no_entra_en_el_formato_viejo(proyecto):  # noqa: F811
    (proyecto / 'v.txt').write_bytes('año\r\n'.encode('cp1252'))
    res = aplicar(cambio('año', 'año 🎉', 'v.txt'))
    assert res['trabado'] and '🎉' in res['informe']
    assert (proyecto / 'v.txt').read_bytes() == 'año\r\n'.encode('cp1252')


def test_un_bat_nuevo_lleva_saltos_de_windows(proyecto):  # noqa: F811
    aplicar(crear('correr.bat', '@echo off\necho hola'))
    assert (proyecto / 'correr.bat').read_bytes() == b'@echo off\r\necho hola'


def test_lo_que_no_es_texto_o_es_enorme_no_se_cambia(proyecto, monkeypatch):  # noqa: F811
    (proyecto / 'foto.png').write_bytes(b'\x89PNG\0\0\xff')
    assert translator.get('io_no_es_texto') in aplicar(cambio('PNG', 'x', 'foto.png'))['informe']
    monkeypatch.setattr(motor_io, 'MAX_BYTES_EDITAR', 10)
    assert aplicar(cambio('"Hola "', '"Chau "'))['trabado']
    assert (proyecto / 'app.py').read_text() == APP


def test_archivo_abierto_por_otro_programa(proyecto, monkeypatch):  # noqa: F811
    if os.name == 'nt':
        import ctypes
        k = ctypes.windll.kernel32
        k.CreateFileW.restype = ctypes.c_void_p
        mango = k.CreateFileW(str(proyecto / 'app.py'), 0x80000000, 0, None, 3, 0, None)      # sin compartir, como Excel
    else:
        def ocupado(ruta):
            if ruta.endswith('app.py'):
                raise PermissionError(13, 'Permission denied')
        monkeypatch.setattr(simulacro, 'revisar_que_se_pueda_escribir', ocupado)
    try:
        res = aplicar(crear() + cambio('"Hola "', '"Chau "'))
    finally:
        if os.name == 'nt':
            k.CloseHandle(ctypes.c_void_p(mango))
    assert res['trabado'] and translator.get('io_en_uso') in res['informe'] and not (proyecto / 'n.py').exists()


def test_exportar_avisa_por_las_contraseñas_y_saltea_lo_enorme(proyecto, monkeypatch, capsys):  # noqa: F811
    (proyecto / '.env').write_text('CLAVE=1')
    (proyecto / '.git').mkdir()
    (proyecto / '.git' / 'x.txt').write_text('adentro de git')
    monkeypatch.setattr(motor_io, 'MAX_BYTES_EXPORTAR', 20)
    for pedido in ('EXPORT_ALL:.', 'EXPORT_FOLDER:.'):
        contenido = aplicar(f'---{pedido}---\n{FIN}')['exports'][0]['contenido']
        assert 'return a + b' not in contenido and 'app.py' in contenido and 'adentro de git' not in contenido
        assert translator.get('io_ojo_env') in capsys.readouterr().out


# Guardar versiones

@pytest.fixture
def git_pelado(monkeypatch):
    """Git recién instalado: no sabe quién sos."""
    monkeypatch.setenv('GIT_CONFIG_NOSYSTEM', '1')
    for v in ('GIT_AUTHOR_NAME', 'GIT_AUTHOR_EMAIL', 'GIT_COMMITTER_NAME', 'GIT_COMMITTER_EMAIL', 'EMAIL'):
        monkeypatch.delenv(v, raising=False)


def _versiones(carpeta):
    r = subprocess.run(['git', 'log', '--format=%s'], cwd=carpeta, capture_output=True, text=True, encoding='utf-8')
    return r.stdout.split('\n')[:-1]


def test_git_recien_instalado_guarda_igual(proyecto, git_pelado, capsys):  # noqa: F811
    """Fallaba siempre, y sin decir nada."""
    chispita.procesar_supertexto(crear())
    assert len(_versiones(proyecto)) == 1, capsys.readouterr().out


def test_no_hace_un_repositorio_adentro_de_otro(proyecto, git_pelado):  # noqa: F811
    git('init', '-q', cwd=proyecto)
    (proyecto / 'sub').mkdir()
    os.chdir(proyecto / 'sub')
    chispita.procesar_supertexto(crear())
    assert not (proyecto / 'sub' / '.git').exists() and len(_versiones(proyecto)) == 1


def test_no_guarda_versiones_de_la_carpeta_personal(proyecto, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setenv('HOME', str(proyecto))
    monkeypatch.setenv('USERPROFILE', str(proyecto))
    chispita.procesar_supertexto(crear())
    assert not (proyecto / '.git').exists() and translator.get('io_git_carpeta_grande') in capsys.readouterr().out


def test_nada_para_guardar_no_es_un_error(proyecto, git_pelado, capsys):  # noqa: F811
    for _ in range(2):
        motor_io.run_git_commit('v')
    salida = capsys.readouterr().out
    assert translator.get('io_git_nothing') in salida and '[ERROR]' not in salida


def test_la_ventana_recibe_lo_que_salio_mal(proyecto, tmp_path):  # noqa: F811
    pedido = tmp_path / 't.txt'
    pedido.write_text(cambio('no está', 'x'), encoding='utf-8')
    env = dict(os.environ, CHISPITA_EXPORTS=str(tmp_path / 's.json'), PYTHONIOENCODING='utf-8')
    subprocess.run([sys.executable, os.path.join(RAIZ, 'chispita.py'), str(pedido)], env=env, capture_output=True)
    exportado, = json.loads((tmp_path / 's.json').read_text(encoding='utf-8'))
    assert exportado['tipo'] == 'EXPORT_PROBLEMAS' and 'app.py' in exportado['contenido']


def test_aplicar_por_consola_dice_que_no_cambio_nada(proyecto):  # noqa: F811
    ok, texto = acciones.aplicar(crear() + cambio('no está', 'x'), '.')
    assert not ok and translator.get('cli_nada_a_medias') in texto
