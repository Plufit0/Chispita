"""Chispita nunca dice que salió bien si no hizo exactamente lo pedido, ni hace más de lo pedido (docs/NUNCA_MENTIR.md)."""
import json
import os
import re
import subprocess
import sys
import threading
import time

import pytest
from conftest import RAIZ, git

import chispita
from chispita_core import acciones, deshacer, io, ops, utils
from chispita_core.i18n import translator
from chispita_core.parser import parsear_supertexto

FIN, OLD, NEW = '<<<' + 'END>>>', '<<<' + 'OLD>>>', '<<<' + 'NEW>>>'
APP = ('import os\n\n\ndef cargar(ruta):\n    with open(ruta) as f:\n        return f.read()\n\n\ndef guardar(ruta, texto):\n'
       '    with open(ruta, "w") as f:\n        f.write(texto)\n\n\ndef listar(ruta):\n    return os.listdir(ruta)\n')


def bloque(comando, cuerpo=''):
    return f'---{comando}---\n{cuerpo}{chr(10) if cuerpo else ""}{FIN}\n'


def crear(ruta, texto):
    return bloque(f'CREAR:{ruta}', texto)


def cambio(ruta, viejo, nuevo):
    return bloque(f'REPLACE_BLOCK:{ruta}', f'{OLD}\n{viejo}\n{NEW}\n{nuevo}')


@pytest.fixture
def p(tmp_path, monkeypatch):
    p = tmp_path / 'p'
    for ruta, texto in {'app.py': APP, 'viejo.py': 'x\n', 'src/uno.py': 'uno\n', 'src/viejo.py': 'v\n', 'logs/a.tmp': 't',
                        'logs/b.tmp': 't', 'logs/importante.txt': 'i', 'd/1.txt': '1', 'd/2.txt': '2',
                        'conf.py': 'port = 8080\nhost = "a"\n'}.items():
        (p / ruta).parent.mkdir(parents=True, exist_ok=True)
        (p / ruta).write_bytes(texto.encode())
    monkeypatch.chdir(p)
    return p


@pytest.fixture
def papelera(tmp_path, monkeypatch):
    cual = tmp_path / 'papelera'
    cual.mkdir()
    monkeypatch.setattr(ops, 'send2trash', lambda r: os.rename(r, cual / os.path.basename(r)), raising=False)
    monkeypatch.setattr(ops, '_HAY_SEND2TRASH', True)
    return cual


def como_esta(p):
    return {os.path.relpath(os.path.join(r, n), p).replace('\\', '/'): open(os.path.join(r, n), 'rb').read()
            for r, ds, fs in os.walk(p) for n in fs if '.git' not in r.split(os.sep)}


def aplicar(texto, **kw):
    return chispita.procesar_supertexto(texto, **{'auto_commit': False, **kw})


def no_toca_nada(p, texto, capsys=None):
    """Frena todo, no dice que salió bien y deja algo para contestarle a la IA."""
    antes = como_esta(p)
    res = aplicar(texto)
    assert como_esta(p) == antes
    assert not res['bien'] and res['informe'], res
    if capsys:
        assert translator.get('cli_done').strip() not in capsys.readouterr().out
    return res


# 1. Un archivo mandado por la mitad

@pytest.mark.parametrize('omision', [
    '# ...', '# [...]', '# Aquí va el código existente', '# ... otras funciones ...', '# … resto igual …', '...', '# (...)',
    '# el resto del código sigue igual', '# existing code here', '# ... rest of the file unchanged', '// ... código anterior ...',
    '# TODO: el resto de las funciones acá', '# (las demás funciones no cambian)', '/* ... */', '<!-- ... -->',
    '# [código existente]', '# Mantener el resto del código', '# -- sin cambios --',
    '# código existente', '# (el resto del archivo no cambia)'])
def test_un_archivo_por_la_mitad_no_borra_el_resto(p, capsys, omision):
    no_toca_nada(p, crear('app.py', f'import os\n\n\ndef cargar(ruta):\n    return open(ruta).read()\n\n\n{omision}\n'), capsys)


@pytest.mark.parametrize('texto', [
    APP.replace('def cargar(ruta):', 'def cargar(ruta):\n    # cargando...'),
    '# cargando...\n' + APP, APP + '\n\ndef otra():\n    ...\n',
    APP.replace('import os\n', 'import os\n\n# Otras funciones\n'), 'print("una versión corta y completa")\n'])
def test_un_archivo_entero_se_guarda(p, texto):
    res = aplicar(crear('app.py', texto))
    assert res['bien'], res['informe']
    assert (p / 'app.py').read_text(encoding='utf-8') == texto


def test_un_archivo_nuevo_puede_tener_puntos(p):
    assert aplicar(crear('nuevo.py', 'def f():\n    # ...\n    ...'))['bien']


def test_avisa_si_quedo_mucho_mas_corto(p, capsys):
    (p / 'app.py').write_text(APP * 5)
    res = aplicar(crear('app.py', 'print(1)'))
    assert res['bien'] and any('app.py' in a for a in res['avisos'])


# 2. Modificadores y renglones que el comando no usa

@pytest.mark.parametrize('texto', [
    bloque('ELIMINAR:logs', 'only: *.tmp'), bloque('ELIMINAR:src', 'viejo.py'), bloque('TRASH:d', 'top: 1'),
    bloque('ELIMINAR:logs', 'exclude: importante.txt'), bloque('ELIMINAR:logs', 'pattern: .*tmp'),
    bloque('TRASH:d', '1.txt\ntop: 1'), bloque('TRASH:d', 'sort: size desc'), bloque('TRASH:d', 'solo: *.tmp'),
    bloque('TRASH:d', 'cantidad: 1'), bloque('TRASH', 'd/1.txt\nonly: *.md'), bloque('BATCH_MOVE', 'only: *.txt\nd/1.txt -> e/'),
    bloque('BATCH_RENAME:d', 'pattern: (\\d)\\.txt\ntemplate: n{1}.txt\ntop: 1'),
    bloque('BATCH_RENAME:d', 'pattern: (\\d)\\.txt\ntemplate: n{1}.txt\n1.txt'),
    bloque('TRASH:logs', 'only: *.tmp\nexclude: a.tmp b.tmp'), '---ELIMINAR:logs---\nonly: *.tmp\n', '---ELIMINAR:src---\nviejo.py\n'])
def test_lo_que_el_comando_no_usa_frena(p, papelera, capsys, texto):
    no_toca_nada(p, texto, capsys)
    assert not os.listdir(papelera)


def test_un_eliminar_sin_cierre_sigue_andando(p):
    assert aplicar('Borro ese archivo:\n\n---ELIMINAR:viejo.py---\n\nListo, con eso queda.')['bien']
    assert not (p / 'viejo.py').exists() and (p / 'src/viejo.py').exists()


def test_los_filtros_de_trash_andan(p, papelera):
    assert aplicar(bloque('TRASH:logs', 'only: *.tmp'))['bien']
    assert sorted(os.listdir(papelera)) == ['a.tmp', 'b.tmp'] and (p / 'logs/importante.txt').exists()


# 3. Comandos mal escritos

@pytest.mark.parametrize('renglon', ['### ---CREAR:a.py---', '1. ---CREAR:a.py---', '---CREAR a.py---', '- ---CREAR:a.py---',
                                     '> ---CREAR:a.py---', '2) ---CREAR:a.py---', '---CREAR:a.py--- (nuevo)', '---CREAR:a.py---:', '### 1. `---CREAR:a.py---`'])
def test_lo_claro_se_entiende(p, renglon):
    res = aplicar(f'{renglon}\nx = 1\n{FIN}\n' + bloque('ELIMINAR:viejo.py'))
    assert res['bien'], res['informe']
    assert (p / 'a.py').read_text() == 'x = 1' and not (p / 'viejo.py').exists()
    assert set(como_esta(p)) - {'a.py'} == {'app.py', 'conf.py', 'src/uno.py', 'src/viejo.py', 'logs/a.tmp', 'logs/b.tmp',
                                            'logs/importante.txt', 'd/1.txt', 'd/2.txt'}


@pytest.mark.parametrize('malo', [
    f'---CREAAR:a.py---\nx\n{FIN}', f'---CREA---\na.py\nx\n{FIN}', f'---NUEVO_ARCHIVO:a.py---\nx\n{FIN}',
    f'--CREAR:a.py\nx\n{FIN}', f'CREAR:a.py---\nx\n{FIN}', f'---CREAR---\nx\n{FIN}', f'---CREAR:---\nx\n{FIN}',
    f'---MODIFICAR:app.py---\nx\n{FIN}', f'---REPLACE:app.py---\nx\n{FIN}'])
def test_lo_que_no_es_claro_frena_todo(p, capsys, malo):
    no_toca_nada(p, bloque('ELIMINAR:viejo.py') + malo + '\n' + bloque('ELIMINAR:conf.py'), capsys)


SIN_CERRAR = f'---REPLACE_BLOCK:conf.py---\n{OLD}\nhost = "a"\n{NEW}\nhost = "b"\n'


@pytest.mark.parametrize('texto', [
    SIN_CERRAR + '\n### ---CREAR:con espacio.txt---\nx\n' + FIN, SIN_CERRAR + '<<<END>>\n\n### ' + bloque('ELIMINAR:viejo.py'),
    SIN_CERRAR + '---END---\n\n—ELIMINAR:logs—\n' + FIN, SIN_CERRAR + '<<< END >>>\n\n' + bloque('UPDATE:logs'),
    SIN_CERRAR + '\n--- BATCH_MOVE ---\nd/1.txt -> e/\n' + FIN, SIN_CERRAR + '\n---BORRAR:src/uno.py---\n' + FIN,
    '**---BATCH_MOVE---**\nd/1.txt -> e/\n\n' + bloque('BATCH_MOVE', 'd/2.txt -> e/')])
def test_un_comando_tragado_por_el_anterior_frena(p, capsys, texto):
    """Al de arriba le falta el cierre: el que sigue quedaba escrito adentro del archivo, y decía que salió bien."""
    no_toca_nada(p, texto, capsys)


@pytest.mark.parametrize('renglon', ['# --- DELETE: usuarios ---', '-- create: tabla', '# --- CONFIG ---', '--- título: algo ---',
                                     '---', '// ---- CREAR ----'])
def test_un_titulo_adentro_de_un_archivo_no_frena(p, renglon):
    assert aplicar(crear('a.py', f'x = 1\n{renglon}\ny = 2'))['bien']
    assert (p / 'a.py').read_text(encoding='utf-8') == f'x = 1\n{renglon}\ny = 2'


def test_un_archivo_que_explica_los_comandos_se_escribe_con_la_barra(p):
    assert aplicar(crear('a.md', f'Así:\n### \\---CREAR:x.py---\ncódigo\n\\{FIN}\nfin'))['bien']
    assert (p / 'a.md').read_text(encoding='utf-8') == f'Así:\n### ---CREAR:x.py---\ncódigo\n{FIN}\nfin'


def test_hablar_de_un_comando_no_frena(p):
    assert aplicar('Uso `---ELIMINAR:x---` para borrar, y ---CREAR:...--- para crear.\n\n' + crear('a.py', 'x'))['bien']


# 4. El guardado automático en git

def versiones(p):
    return subprocess.run(['git', 'log', '--format=%s'], cwd=p, capture_output=True, text=True, encoding='utf-8').stdout.split('\n')[:-1]


def guardados(p):
    return subprocess.run(['git', 'ls-tree', '-r', '--name-only', 'HEAD'], cwd=p, capture_output=True, text=True).stdout.split()


def test_cuenta_que_guardo_en_git(p, capsys):
    res = aplicar(crear('a.py', 'x'), auto_commit=True)
    salida = capsys.readouterr().out
    assert res['bien'] and len(versiones(p)) == 1
    assert translator.get('io_git_init') in salida and versiones(p)[0] in salida


def test_no_guarda_claves_ni_archivos_enormes(p, capsys, monkeypatch):
    monkeypatch.setattr(io, 'MAX_BYTES_GIT', 5000, raising=False)
    for nombre in ('.env', '.env.local', 'clave.pem', 'src/id_rsa', 'credentials.json', '.env.example'):
        (p / nombre).write_text('CLAVE=1')
    (p / 'video.mp4').write_bytes(b'0' * 6000)
    aplicar(crear('a.py', 'x'), auto_commit=True)
    assert not {'.env', '.env.local', 'clave.pem', 'src/id_rsa', 'credentials.json', 'video.mp4'} & set(guardados(p))
    assert {'a.py', 'app.py', '.env.example'} <= set(guardados(p))
    salida = capsys.readouterr().out
    assert '.env' in salida and 'video.mp4' in salida


def test_no_cierra_una_union_a_medias(p, capsys):
    git('init', '-q', cwd=p)
    git('add', '.', cwd=p)
    git('commit', '-qm', 'base', cwd=p)
    for rama, texto in (('otra', 'otra\n'), ('main', 'mia\n')):
        git('checkout', '-q', *(['-b'] if rama == 'otra' else []), rama, cwd=p)
        (p / 'viejo.py').write_text(texto)
        git('commit', '-qam', rama, cwd=p)
    with pytest.raises(subprocess.CalledProcessError):
        git('merge', 'otra', cwd=p)
    res = aplicar(crear('a.py', 'x'), auto_commit=True)
    assert (p / 'a.py').exists() and res['bien']
    assert (p / '.git' / 'MERGE_HEAD').exists() and versiones(p)[0] == 'main'
    assert translator.get('io_git_a_medias') in capsys.readouterr().out
    assert not aplicar(bloque('GIT_COMMIT:listo'))['bien']
    assert (p / '.git' / 'MERGE_HEAD').exists()


# 5 y 6, del lado del motor (la ventana está en test_nunca_mentir_ventana.py)

def correr(p, texto, tmp_path, *antes):
    (tmp_path / 's.txt').write_text(texto, encoding='utf-8')
    return subprocess.run([sys.executable, *antes, os.path.join(RAIZ, 'chispita.py'), str(tmp_path / 's.txt')], cwd=p, capture_output=True,
                          env=dict(os.environ, CHISPITA_EXPORTS=str(tmp_path / 'e.json'), CHISPITA_LANG='es'))


def test_el_codigo_de_salida_dice_como_termino(p, tmp_path):
    assert correr(p, crear('a.py', 'x'), tmp_path).returncode == 0
    assert correr(p, cambio('a.py', 'no está', 'y'), tmp_path).returncode == 3
    (tmp_path / 's.txt').unlink()
    assert subprocess.run([sys.executable, os.path.join(RAIZ, 'chispita.py'), 'noesta'], cwd=p, capture_output=True).returncode == 1


def test_un_ensayo_queda_para_copiar(p, tmp_path):
    antes = como_esta(p)
    assert correr(p, bloque('CONFIG', 'dry_run: true') + crear('a.py', 'x') + bloque('ELIMINAR:viejo.py'), tmp_path).returncode == 0
    assert como_esta(p) == antes
    texto = '\n'.join(e['contenido'] for e in json.loads((tmp_path / 'e.json').read_text(encoding='utf-8')))
    assert 'a.py' in texto and 'viejo.py' in texto and translator.get('inf_ensayo') in texto


def test_un_ensayo_no_dice_completado(p, capsys):
    aplicar(crear('a.py', 'x'), dry_run=True)
    salida = capsys.readouterr().out
    assert translator.get('cli_done').strip() not in salida and translator.get('cli_done_ensayo').strip() in salida


# 7 y 8. Reemplazos que rompían el código

@pytest.mark.parametrize('viejo,nuevo', [('port = 80', 'port = 90'), ('ort = 8080', 'x'), ('host = "a', 'host = "b"')])
def test_no_corta_una_palabra_ni_un_numero(p, viejo, nuevo):
    if viejo.endswith('"a'):        # corta después de una letra, pero lo que sigue es una comilla: es claro
        assert aplicar(cambio('conf.py', viejo, 'host = "b'))['bien'] and 'host = "b"\n' in (p / 'conf.py').read_text()
    else:
        no_toca_nada(p, cambio('conf.py', viejo, nuevo))


def test_un_renglon_por_varios_no_rompe_la_sangria(p):
    res = aplicar(cambio('app.py', 'return f.read()', 'texto = f.read()\nreturn texto'))
    if res['bien']:
        assert '        texto = f.read()\n        return texto\n' in (p / 'app.py').read_text()
        compile((p / 'app.py').read_text(), 'app.py', 'exec')
    else:
        assert (p / 'app.py').read_text() == APP


# 9. El nombre de la versión

def test_guardar_version_no_pierde_el_nombre(p, capsys):
    aplicar(crear('a.py', 'x'), auto_commit=True)
    assert aplicar(bloque('GIT_COMMIT:Mi versión buena'), auto_commit=True)['bien']
    assert versiones(p)[0] == 'Mi versión buena'
    aplicar(bloque('GIT_COMMIT:Mi versión buena'), auto_commit=True)
    assert len(versiones(p)) == 2


def test_lo_que_sigue_a_guardar_version_tambien_se_guarda(p):
    aplicar(crear('a.py', 'x') + bloque('GIT_COMMIT:Primera') + crear('b.py', 'y'), auto_commit=True)
    assert 'b.py' in guardados(p) and 'Primera' in versiones(p)


# 10. Volver a la rama principal

def test_volver_dice_donde_quedo_lo_del_dia(p):
    git('init', '-q', cwd=p)
    git('add', '.', cwd=p)
    git('commit', '-qm', 'base', cwd=p)
    git('checkout', '-qb', 'prueba', cwd=p)
    (p / 'hoy.py').write_text('x')
    res = io.volver_a_la_principal(str(p))
    assert res['estado'] == 'ok' and res['rama'] == 'prueba' and res['guardado'] and not (p / 'hoy.py').exists()
    assert io.volver_a_la_principal(str(p))['estado'] == 'ya'
    git('checkout', '-q', 'prueba', cwd=p)
    assert (p / 'hoy.py').exists()


# 11. Mover y borrar en la misma respuesta

@pytest.mark.parametrize('borrado', ['ELIMINAR:d', 'TRASH:d', 'TRASH'])
def test_si_no_se_movio_no_se_borra(p, papelera, capsys, borrado):
    (p / 'e').mkdir()
    (p / 'e' / '1.txt').write_text('otro')
    no_toca_nada(p, bloque('BATCH_MOVE', 'd/1.txt -> e/\nd/2.txt -> e/') + bloque(borrado, 'd' if borrado == 'TRASH' else ''), capsys)


def test_mover_todo_y_borrar_la_carpeta(p):
    assert aplicar(bloque('BATCH_MOVE', 'd/1.txt -> e/\nd/2.txt -> e/') + bloque('ELIMINAR:d'))['bien']
    assert (p / 'e/1.txt').exists() and not (p / 'd').exists()


def test_no_borra_lo_que_la_misma_respuesta_puso(p):
    no_toca_nada(p, bloque('BATCH_MOVE', 'viejo.py -> d/') + bloque('ELIMINAR:d'))


# 12 y 13. Deshacer

def test_reintentar_deshacer_no_saca_nada(p, monkeypatch):
    antes = como_esta(p)
    aplicar(bloque('ELIMINAR:viejo.py') + crear('viejo.py', 'nuevo') + cambio('conf.py', 'host = "a"', 'host = "b"'))
    de_verdad, veces = deshacer.shutil.copyfile, []

    def falla_una_vez(a, b, **kw):
        if str(b).endswith('conf.py') and not veces:
            veces.append(1)
            raise PermissionError(13, 'abierto', b)
        return de_verdad(a, b, **kw)
    monkeypatch.setattr(deshacer.shutil, 'copyfile', falla_una_vez)
    assert deshacer.deshacer('.')['fallas']
    res = deshacer.deshacer('.')
    assert not res['fallas'] and not res['perdidos'] and como_esta(p) == antes
    assert deshacer.ultimo('.') is None


def test_despues_de_la_papelera_deshacer_no_toca_lo_anterior(p, papelera):
    aplicar(crear('a.py', 'x'))
    time.sleep(0.01)
    aplicar(bloque('TRASH:viejo.py'))
    bien, texto = acciones.deshacer('.')
    assert not bien and 'viejo.py' in texto and (p / 'a.py').exists()
    bien, texto = acciones.deshacer('.')
    assert bien and not (p / 'a.py').exists()


def test_deshacer_cuenta_lo_que_ya_no_puede_devolver(p):
    aplicar(bloque('ELIMINAR:viejo.py'))
    datos = deshacer.ultimo('.')
    os.remove(os.path.join(datos['dir'], datos['pasos'][0]['copia']))
    bien, texto = acciones.deshacer('.')
    assert not bien and 'viejo.py' in texto and translator.get('undo_listo') not in texto


# 14. Lo que se escribe tal cual

@pytest.mark.parametrize('texto', ['\\---', 'a\n\\---\nb', 'print("\\---")', '\\--- título ---', '\\<<<'])
def test_la_barra_no_se_pierde(p, texto):
    aplicar(crear('t.txt', texto))
    assert (p / 't.txt').read_bytes() == texto.encode()


def test_un_encabezado_escapado_se_escribe_sin_la_barra(p):
    assert aplicar(crear('guia.md', '\\---CREAR:x.py---\nhola'))['bien']
    assert (p / 'guia.md').read_text() == '---CREAR:x.py---\nhola' and not (p / 'x.py').exists()


# 16. Dos a la vez

def test_dos_a_la_vez_no_pierden_un_cambio(p, tmp_path):
    (p / 'lista.txt').write_text('uno = 0\ndos = 0\ntres = 0\n')
    lento = ('import sys, time; sys.path.insert(0, sys.argv.pop(1)); import chispita; planear = chispita._planear\n'
             'def despacio(*a):\n    r = planear(*a)\n    time.sleep(0.6)\n    return r\n'
             'chispita._planear = despacio; chispita.chispita_cli()')
    procesos = []
    for cual in ('uno', 'dos', 'tres'):
        s = tmp_path / f'{cual}.txt'
        s.write_text(cambio('lista.txt', f'{cual} = 0', f'{cual} = 1'))
        procesos.append(subprocess.Popen([sys.executable, '-c', lento, RAIZ, str(s)], cwd=p, stdout=subprocess.PIPE, stderr=subprocess.STDOUT))
    salidas = [q.communicate()[0].decode(errors='replace') for q in procesos]
    assert [q.returncode for q in procesos] == [0, 0, 0], salidas
    assert (p / 'lista.txt').read_text() == 'uno = 1\ndos = 1\ntres = 1\n'


def test_si_no_le_toca_no_hace_nada_y_lo_dice(p, monkeypatch):
    monkeypatch.setattr(utils, 'ESPERA_TURNO', 0.2, raising=False)
    ocupado, soltar = threading.Event(), threading.Event()

    def otra():
        with utils.de_a_uno() as si:
            assert si
            ocupado.set()
            soltar.wait(10)
    hilo = threading.Thread(target=otra)
    hilo.start()
    ocupado.wait(5)
    antes = como_esta(p)
    res = aplicar(crear('a.py', 'x'))
    soltar.set()
    hilo.join()
    assert not res['bien'] and como_esta(p) == antes
    assert aplicar(crear('a.py', 'x'))['bien']


# La consola y la conexión con la IA dicen lo mismo que el motor

def test_aplicar_por_consola_no_miente(p, papelera):
    for texto in (bloque('ELIMINAR:logs', 'only: *.tmp'), f'---CREAAR:a.py---\nx\n{FIN}\n' + bloque('ELIMINAR:viejo.py'),
                  bloque('BATCH_MOVE', 'd/1.txt -> d/2.txt')):
        bien, dicho = acciones.aplicar(texto, str(p))
        assert not bien and dicho


def test_leer_algo_que_no_esta_no_es_un_exito(p):
    r = subprocess.run([sys.executable, os.path.join(RAIZ, 'chis.py'), 'leer', 'conf.py', 'noesta.py'], cwd=p, capture_output=True)
    assert r.returncode == 1 and b'8080' in r.stdout


@pytest.mark.parametrize('texto', [bloque('EXPORT_FILE:noesta.py'), bloque('EXPORT_FILE:conf.py; noesta.py'), bloque('EXPORT_FOLDER:noesta'),
                                   bloque('EXPORT_TREE:noesta'), bloque('EXPORT_SEARCH:.', 'pattern: (')])
def test_una_lectura_que_no_se_pudo_no_dice_completado(p, capsys, texto):
    res = aplicar(texto)
    assert not res['bien'] and res['informe']
    assert translator.get('cli_done').strip() not in capsys.readouterr().out


def test_cada_texto_usado_existe():
    fuentes = [os.path.join(RAIZ, f) for f in ('chispita.py', 'gui.py', 'chis.py', 'chispita_mcp.py')]
    fuentes += [os.path.join(RAIZ, 'chispita_core', f) for f in os.listdir(os.path.join(RAIZ, 'chispita_core')) if f.endswith('.py')]
    prefijos = r"'((?:cli|io|ops|undo|git|inf|repo|req|log|h|a|status|alert)_[a-z0-9_]+)'"
    usados = {c for f in fuentes if not f.endswith('i18n.py') for c in re.findall(prefijos, open(f, encoding='utf-8').read())}
    assert not {c for c in usados if c not in translator.data} - {'git_no', 'a_archivo'}
    for clave, textos in translator.data.items():
        assert set(re.findall(r'\{(\w+)\}', textos['es'])) == set(re.findall(r'\{(\w+)\}', textos['en'])), clave


def test_parsear_no_inventa_comandos():
    assert parsear_supertexto('Hola, ¿todo bien?\n---\nChau') == []
