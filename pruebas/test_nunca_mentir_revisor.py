"""Lo que encontró quien intentó hacerla mentir después de los arreglos (docs/NUNCA_MENTIR.md). Cada caso pasó de verdad."""
import os
import subprocess
import sys

import pytest
from conftest import RAIZ, git
from test_nunca_mentir import FIN, NEW, OLD, aplicar, bloque, cambio, como_esta, crear, p, papelera  # noqa: F401

from chispita_core import acciones, herramientas, io, simulacro, utils
from chispita_core.i18n import translator


def frena(p, texto):
    antes = como_esta(p)
    res = aplicar(texto)
    assert not res['bien'] and res['informe'] and como_esta(p) == antes
    return res


# 1. Hizo todo bien y decía que no

@pytest.mark.parametrize('texto,queda,falta', [
    (bloque('ELIMINAR:d') + crear('d/n.txt', 'n'), {'d/n.txt': b'n'}, ['d/1.txt', 'd/2.txt']),
    (bloque('ELIMINAR:conf.py') + crear('conf.py/a.txt', 'n'), {'conf.py/a.txt': b'n'}, []),
    (bloque('ELIMINAR:viejo.py') + bloque('BATCH_MOVE', 'src/viejo.py -> viejo.py'), {'viejo.py': b'v\n'}, ['src/viejo.py']),
    (bloque('ELIMINAR:d') + bloque('BATCH_MOVE', 'viejo.py -> d/'), {'d/viejo.py': b'x\n'}, ['viejo.py', 'd/1.txt']),
    (crear('n.txt', 'n') + bloque('TRASH:n.txt'), {}, ['n.txt']),
    (crear('z/a.txt', 'n') + bloque('BATCH_MOVE', 'z -> y'), {'y/a.txt': b'n'}, ['z/a.txt']),
    (cambio('src/uno.py', 'uno', 'dos') + bloque('BATCH_MOVE', 'src -> y') + cambio('y/uno.py', 'dos', 'tres'), {'y/uno.py': b'tres\n'}, ['src/uno.py']),
    (bloque('BATCH_MOVE', 'd/1.txt -> e/') + bloque('BATCH_RENAME:e', 'pattern: (\\d)\\.txt\ntemplate: n_{1}.txt'), {'e/n_1.txt': b'1'}, ['d/1.txt', 'e/1.txt']),
    (crear('e/7.txt', 's') + bloque('BATCH_RENAME:e', 'pattern: (\\d)\\.txt\ntemplate: n_{1}.txt'), {'e/n_7.txt': b's'}, ['e/7.txt']),
])
def test_un_paso_cuenta_con_los_anteriores(p, papelera, texto, queda, falta):  # noqa: F811
    antes = como_esta(p)
    ensayo = aplicar(bloque('CONFIG', 'dry_run: true') + texto)
    assert ensayo['bien'] and como_esta(p) == antes
    res = aplicar(texto)
    ahora = como_esta(p)
    assert res['bien'], res['informe']
    assert {r: ahora.get(r) for r in queda} == queda and not set(falta) & set(ahora)


@pytest.mark.skipif(os.name == 'nt', reason='los enlaces piden permisos')
def test_la_misma_carpeta_por_un_enlace(p):  # noqa: F811
    os.symlink('d', p / 'enlace')
    assert aplicar(crear('d/1.txt', 'uno') + crear('enlace/1.txt', 'dos'))['bien']
    assert (p / 'd' / '1.txt').read_text() == 'dos'


def test_borrar_una_carpeta_y_bajar_ahi_un_repo(p, tmp_path):  # noqa: F811
    otro = tmp_path / 'otro'
    otro.mkdir()
    (otro / 'x').write_text('1')
    git('init', cwd=otro)
    git('add', '.', cwd=otro)
    git('commit', '-m', 'v', cwd=otro)
    res = aplicar(bloque('ELIMINAR:d') + bloque(f'DOWNLOAD_REPO:{otro.as_uri()}', 'dest: d'))
    assert res['bien'], res['informe']
    assert (p / 'd' / 'x').exists() and not (p / 'd' / '1.txt').exists()


# 2. Filtros que no filtraban

@pytest.mark.parametrize('malo', ['.txt', 'txt', '*.TXT', '!*.txt', 'd/*.txt', 'd/1.txt', '*.txt y *.md', 'importante'])
def test_un_exclude_mal_escrito_no_se_lleva_lo_que_cuidaba(p, papelera, malo):  # noqa: F811
    if os.name == 'nt' and malo == '*.TXT':
        pytest.skip('en Windows vale igual')
    (p / 'd' / 'importante.pdf').write_text('i')
    frena(p, bloque('TRASH:d', f'exclude: {malo}\nmin_size: 1B'))


@pytest.mark.parametrize('bueno', ['*.{txt,md}', '["*.txt"]', '[*.txt]', '*.txt|*.md', '*.txt; *.md', '*.txt, *.md', '*.txt, *.noestan'])
def test_las_formas_claras_de_un_exclude_se_entienden(p, papelera, bueno):  # noqa: F811
    (p / 'd' / 'a.tmp').write_text('t')
    assert aplicar(bloque('TRASH:d', f'exclude: {bueno}'))['bien']
    assert sorted(os.listdir(p / 'd')) == ['1.txt', '2.txt']


# 3. Un ensayo mal escrito no es una orden

@pytest.mark.parametrize('ensayo', ['- dry_run: true', 'dry run: true', 'Dry Run: true', 'dry_run = true', 'dry_run=true', '"dry_run": true',
                                    '**dry_run:** true', '# dry_run: true'])
@pytest.mark.parametrize('comando', ['TRASH', 'BATCH_MOVE:z'])
def test_un_ensayo_mal_escrito_frena(p, papelera, comando, ensayo):  # noqa: F811
    frena(p, bloque(comando, f'{ensayo}\nd/1.txt\nd/2.txt'))


# 4. Nombrar no es pedir

@pytest.mark.parametrize('mencion', ['> ---ELIMINAR:viejo.py---\n\nEso no lo hago. Mejor:\n\n```\n{b}```\n',
                                     '```\n{b}```\n\nSi ya no lo necesitás, podés mandarme:\n\n`---ELIMINAR:viejo.py---`\n'])
def test_no_borra_un_archivo_que_solo_se_nombro(p, mencion):  # noqa: F811
    frena(p, mencion.replace('{b}', cambio('src/uno.py', 'uno', 'dos')))


def test_eliminar_sin_cierre_adentro_del_bloque_sigue_andando(p):  # noqa: F811
    assert aplicar(f'Listo:\n```\n{crear("n.txt", "n")}---ELIMINAR:viejo.py---\n```\n')['bien']
    assert not (p / 'viejo.py').exists()


@pytest.mark.parametrize('charla', ['- REPLACE_BLOCK: uno.py', '**REPLACE_BLOCK**: `uno.py`', '1. REPLACE_BLOCK: /src/uno.py', 'ELIMINAR: ninguno.',
                                    '---NOTA: hacé una copia antes---', '--- PASO: 1 ---'])
def test_la_explicacion_no_frena(p, charla):  # noqa: F811
    assert aplicar(f'{charla}\n\n```\n{cambio("src/uno.py", "uno", "dos")}```\n')['bien']
    assert (p / 'src' / 'uno.py').read_text() == 'dos\n'


# 5 y 18. Deshacer

def test_deshacer_no_pierde_lo_que_se_agrego_despues_de_mover(p):  # noqa: F811
    assert aplicar(cambio('viejo.py', 'x', 'y') + bloque('BATCH_MOVE', 'viejo.py -> movido.py') + crear('viejo.py', 'nuevo'))['bien']
    (p / 'movido.py').write_text('y\nMI TRABAJO\n')
    from chispita_core import deshacer
    assert deshacer.resumen(deshacer.ultimo('.'))['cambiados'] == ['movido.py']
    res = deshacer.deshacer('.')
    assert (p / 'viejo.py').read_text() == 'x\n' and not (p / 'movido.py').exists()
    assert any('MI TRABAJO' in open(os.path.join(r, f)).read() for r, _, fs in os.walk(res['guardado']) for f in fs)


def test_deshacer_dice_lo_que_quedo_en_la_papelera(p, papelera):  # noqa: F811
    assert aplicar(bloque('TRASH:viejo.py') + crear('viejo.py', 'nuevo'))['bien']
    bien, texto = acciones.deshacer('.')
    assert not bien and translator.get('undo_listo') not in texto and 'viejo.py' in texto


@pytest.mark.skipif(os.name == 'nt', reason='los enlaces piden permisos')
def test_deshacer_lo_creado_por_un_enlace_roto(p):  # noqa: F811
    os.symlink('real.txt', p / 'enlace.txt')
    assert aplicar(crear('enlace.txt', 'hola'))['bien'] and acciones.deshacer('.')[0]
    assert os.path.islink(p / 'enlace.txt') and not (p / 'real.txt').exists()


# 6, 7 y 8. Lo que no es el archivo no se escribe en el archivo

@pytest.mark.parametrize('marcas', [(' ' + OLD, ' ' + NEW), (f'**{OLD}**', f'**{NEW}**'), (OLD[1:-1], NEW[1:-1]), (OLD, ' ' + NEW)])
def test_un_segundo_par_mal_marcado_no_queda_en_el_archivo(p, marcas):  # noqa: F811
    frena(p, bloque('REPLACE_BLOCK:conf.py', f'{OLD}\nport = 8080\n{NEW}\nport = 1\n{marcas[0]}\nhost = "a"\n{marcas[1]}\nhost = "b"'))


@pytest.mark.parametrize('cuerpo', [
    f'{OLD}\nx = 1\n{NEW}\nx = 5', '--- a/n.py\n+++ b/n.py\n@@ -1 +1 @@\n-x = 1\n+x = 5', '@@ -1,2 +1,2 @@\n-x = 1\n+x = 5',
    '<<<<<<< SEARCH\nx = 1\n=======\nx = 5\n>>>>>>> REPLACE', '[contenido completo del archivo]', '<your code here>', '# n.py\n...',
    '```python\nx = 1\n```\nprint(x)', '```python\nx = 1\n```\n\n```python\ny = 1\n```', 'Este es el archivo completo:\n```python\nx = 1\n```'])
@pytest.mark.parametrize('ruta', ['n.py', 'viejo.py'])
def test_instrucciones_o_charla_en_lugar_del_archivo(p, ruta, cuerpo):  # noqa: F811
    frena(p, crear(ruta, cuerpo))


@pytest.mark.parametrize('cuerpo', ['```python\nx = 1\n```', 'def f():\n    """\n    ```\n    f()\n    ```\n    """\n    return 1', 'a = [1]', '# lista\nx = [...]',
                                    '```python\n"""\n    ```\n    f()\n    ```\n"""\n```'])
def test_las_cercas_que_estan_bien_siguen_andando(p, cuerpo):  # noqa: F811
    assert aplicar(crear('n.py', cuerpo))['bien']
    assert not (p / 'n.py').read_text().startswith('```')


def test_codigo_omitido_en_un_archivo_que_no_esta(p):  # noqa: F811
    frena(p, crear('src/viej.py', 'x = 1\n# ... resto del código igual que antes ...'))
    assert aplicar(crear('n.py', '# Cargando...\n# Usa el archivo existente\n# Check the existing file...\nx = 1'))['bien']


# 9 y 10. Rutas y nombres

def test_la_carpeta_personal(p, tmp_path, monkeypatch):  # noqa: F811
    casa = tmp_path / 'casa'
    casa.mkdir()
    for v in ('HOME', 'USERPROFILE'):
        monkeypatch.setenv(v, str(casa))
    assert aplicar(bloque('BATCH_MOVE', 'd/1.txt -> ~/Fotos/'))['bien']
    assert (casa / 'Fotos' / '1.txt').exists() and not (p / '~').exists()


@pytest.mark.parametrize('destino', ['%USERPROFILE%/Fotos/', '$HOME/Fotos/', '${HOME}/Fotos/', '$env:USERPROFILE/Fotos/'])
def test_una_variable_no_es_una_carpeta(p, destino):  # noqa: F811
    frena(p, bloque('BATCH_MOVE', f'd/1.txt -> {destino}'))
    frena(p, bloque('DOWNLOAD_REPO:https://github.com/a/b', f'dest: {destino}'))


@pytest.mark.parametrize('template', ['n_$1.txt', 'n_{n}.txt', 'n_{1:03d}.txt', 'n_{1}', 'n_{1}.txt # nuevo', 'n_<1>.txt', 'n_%1.txt', 'n:{1}.txt', 'n.txt'])
def test_un_template_que_no_se_entiende_frena(p, template):  # noqa: F811
    frena(p, bloque('BATCH_RENAME:d', f'pattern: (\\d)\\.txt\ntemplate: {template}'))


def test_renombrar_no_toca_ni_frena_por_un_vecino(p):  # noqa: F811
    for n in ('1.txt.import', 'notas.bak'):
        (p / 'd' / n).write_text('i')
    assert aplicar(bloque('BATCH_RENAME:d', 'pattern: (\\d)\\.txt\ntemplate: "n_{1}.txt"'))['bien']
    assert aplicar(bloque('BATCH_RENAME:d', 'pattern: (.*)\\.bak\ntemplate: {1}'))['bien']
    assert sorted(os.listdir(p / 'd')) == ['1.txt.import', 'n_1.txt', 'n_2.txt', 'notas']


def test_mover_adentro_de_si_misma_o_de_un_archivo(p):  # noqa: F811
    for texto in ('d -> d/viejo/', 'd/1.txt -> viejo.py/'):
        frena(p, bloque('BATCH_MOVE', texto))
        frena(p, bloque('BATCH_MOVE', 'dry_run: true\n' + texto))
    frena(p, bloque('BATCH_MOVE', 'd/1.txt -> Fotos v1.0'))


# 14 y 15. Comentarios comunes

@pytest.mark.parametrize('comentario', ['# REST', '# conservar el archivo original', '# Mantener la configuración actual', '# Other functions',
                                        '# Your styles here', '# Igual', '# Si la sección existe, actualizar la parte anterior...'])
def test_un_comentario_comun_no_frena(p, comentario):  # noqa: F811
    assert aplicar(cambio('src/uno.py', 'uno', f'{comentario}\ndos'))['bien']


@pytest.mark.parametrize('comentario', ['# Aquí va el código existente', '# existing code here', '# código existente'])
def test_el_mismo_comentario_en_lugar_del_codigo_si(p, comentario):  # noqa: F811
    frena(p, cambio('app.py', '    with open(ruta) as f:\n        return f.read()', f'    {comentario}\n    return 1'))


def test_secciones_de_sql_y_lua(p):  # noqa: F811
    for ruta, texto in {'a.sql': '-- TABLAS\nCREATE TABLE a (id INT);\n-- FIN\n\n-- DATOS\nINSERT INTO a VALUES (1);',
                        'a.lua': '--- INICIO ---\nlocal a = 1\n--- FIN ---\n--- UTILES ---\nlocal b = 2'}.items():
        assert aplicar(crear(ruta, texto))['bien'] and (p / ruta).read_text() == texto


# 16 y 17. Git

def test_dice_lo_que_no_entro_en_la_version(p, capsys):  # noqa: F811
    git('init', cwd=p)
    (p / '.gitignore').write_text('data/\n')
    (p / 'otro').mkdir()
    git('init', cwd=p / 'otro')
    (p / 'otro' / 'x').write_text('x')
    git('add', '.', cwd=p / 'otro')
    git('commit', '-m', 'v', cwd=p / 'otro')
    res = aplicar(crear('n.txt', 'n') + crear('data/x.txt', 'x') + crear('otro/y.txt', 'y') + bloque('GIT_COMMIT:Listo'), auto_commit=True)
    dicho = next(a for a in res['avisos'] if 'data/x.txt' in a)
    assert 'otro/y.txt' in dicho and 'n.txt' not in dicho and dicho in capsys.readouterr().out


@pytest.mark.parametrize('nombre', ['claves.txt', 'contraseñas.txt', 'passwords.txt', 'token.json', '.envrc', '.env copy', '.env - copia', 'AuthKey_ABC.p8',
                                    'credentials.csv', 'x-firebase-adminsdk-1.json', 'api_key.txt', '.npmrc', '.ssh/config'])
def test_mas_archivos_con_claves(p, nombre):  # noqa: F811
    (p / nombre).parent.mkdir(exist_ok=True)
    (p / nombre).write_text('//registry.npmjs.org/:_authToken=abc\n')
    assert io.run_git_commit('v')['estado'] == 'ok'
    assert nombre.split('/')[-1] not in subprocess.run(['git', '-c', 'core.quotepath=off', 'ls-files'], cwd=p, capture_output=True).stdout.decode('utf-8')


def test_npmrc_sin_clave_si_va(p):  # noqa: F811
    (p / '.npmrc').write_text('save-exact=true\n_authToken=${NPM_TOKEN}\n')
    io.run_git_commit('v')
    assert b'.npmrc' in subprocess.run(['git', 'ls-files'], cwd=p, capture_output=True).stdout


# 19 y 20. Todo o nada

def test_bajar_una_rama_que_no_esta_no_deja_carpetas(p):  # noqa: F811
    frena(p, bloque(f'DOWNLOAD_REPO:{p.as_uri()}', 'dest: nueva/x/repo\nbranch: noexiste\nmethod: git'))
    assert not (p / 'nueva').exists()


def test_codigo_que_cuenta_con_algo_que_no_se_movio(p):  # noqa: F811
    frena(p, bloque('BATCH_MOVE', 'util.py -> lib/util.py') + cambio('src/uno.py', 'uno', 'import lib.util'))
    frena(p, bloque('BATCH_MOVE', 'd/1.txt -> d/2.txt') + crear('d/1.txt', 'nuevo'))


def test_dice_que_quedo_un_output_to(p, monkeypatch):  # noqa: F811
    def lleno(ruta, datos):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(io, '_escribir', lleno)
    res = aplicar(bloque('EXPORT_INVENTORY:.', 'output_to: i.txt') + crear('n.txt', 'n'))
    assert not res['bien'] and 'exports/i.txt' in res['quedo_hecho'] and (p / 'exports' / 'i.txt').exists()


# Los más chicos

def test_buscar_encuentra_en_formatos_viejos_y_dice_lo_que_no_miro(p, monkeypatch):  # noqa: F811
    (p / 'viejo.txt').write_bytes('la señal\n'.encode('cp1252'))
    (p / 'power.txt').write_bytes('la señal\n'.encode('utf-16'))
    dicho = herramientas.buscar('señal', '.', solo='"*.{txt,md}"')
    assert 'viejo.txt' in dicho and 'power.txt' in dicho
    assert 'año' not in herramientas.leer(['viejo.txt:1-1']) and 'señal' in herramientas.leer(['viejo.txt:1-1'])
    monkeypatch.setattr(herramientas, 'MAX_BYTES_TEXTO', 5)
    assert 'viejo.txt' in herramientas.buscar('señal', '.', solo='viejo.txt')
    assert translator.get('h_busca_ninguno') in herramientas.buscar('señal', '.', solo='*.noestan')


def test_avisa_si_le_cambia_el_formato_a_un_archivo(p):  # noqa: F811
    (p / 'a.txt').write_bytes('año\n'.encode('cp1252'))
    res = aplicar(crear('a.txt', 'año →'))
    assert res['bien'] and any('→' in a for a in res['avisos'])


def test_no_cambia_el_comentario_en_lugar_del_dato(p):  # noqa: F811
    (p / 'a.ini').write_text('# puerto = 80\npuerto=80\n')
    frena(p, cambio('a.ini', 'puerto = 80', 'puerto = 81'))


@pytest.mark.parametrize('salto', ['\n', '\r\n'])
def test_borrar_un_renglon_no_deja_uno_vacio(p, salto):  # noqa: F811
    (p / 'a.csv').write_bytes(salto.join(['1', '2', '3', '']).encode())
    assert aplicar(cambio('a.csv', '2', ''))['bien']
    assert (p / 'a.csv').read_bytes() == salto.join(['1', '3', '']).encode()


@pytest.mark.parametrize('codificacion', ['utf-16', 'utf-8-sig'])
def test_un_supertexto_guardado_por_powershell(p, codificacion):  # noqa: F811
    (p / 'r.txt').write_bytes(crear('n.sh', 'uno\ndos').replace('\n', '\r\n').encode(codificacion))
    r = subprocess.run([sys.executable, os.path.join(RAIZ, 'chis.py'), 'aplicar', 'r.txt'], cwd=p, capture_output=True)
    assert r.returncode == 0 and (p / 'n.sh').read_bytes() == b'uno\ndos'


def test_el_simulacro_recorre_igual_que_el_disco(p):  # noqa: F811
    sim = simulacro.Simulacro()
    sim.crear('d/3.txt', 'x')
    sim.mover('src', 'd/src')
    sim.eliminar('d/1.txt')
    assert {os.path.relpath(os.path.join(r, f)).replace('\\', '/') for r, _, fs in sim.recorrer(str(p / 'd')) for f in fs} == {
        'd/2.txt', 'd/3.txt', 'd/src/uno.py', 'd/src/viejo.py'}


def test_nombres_que_windows_no_acepta():
    assert all(utils.nombre_imposible(n, True) for n in ('a:b.txt', 'a?.txt', 'nul', 'a.')) and not utils.nombre_imposible('a.txt', True)
