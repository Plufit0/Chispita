"""Lo que faltaba de la revisión crítica (docs/CHISPITA_RETOQUES.md): el motor y la consola."""
import errno
import os
import random
import subprocess
import sys
import zipfile

import pytest
from conftest import RAIZ, git
from test_nunca_mentir import APP, FIN, bloque, como_esta, crear, p, papelera  # noqa: F401

import chispita
from chispita_core import acciones, deshacer, ops, repos, utils
from chispita_core.i18n import translator


def aplicar(texto):
    return chispita.procesar_supertexto(texto, auto_commit=False)


# Deshacer

@pytest.mark.parametrize('texto', [
    bloque('ELIMINAR:d') + crear('d/nuevo.txt', 'n'),
    bloque('ELIMINAR:d') + crear('d/1.txt', 'otro'),
    bloque('ELIMINAR:viejo.py') + bloque('BATCH_MOVE', 'src/uno.py -> viejo.py'),
    bloque('ELIMINAR:d') + bloque('BATCH_MOVE', 'src -> d')])
def test_lo_que_hizo_chispita_no_es_un_cambio_de_la_persona(p, texto):  # noqa: F811
    antes = como_esta(p)
    assert aplicar(texto)['bien']
    assert deshacer.resumen(deshacer.ultimo('.'))['cambiados'] == []
    res = deshacer.deshacer('.')
    assert not res['fallas'] and not res['guardado'] and como_esta(p) == antes


def test_lo_que_agrego_la_persona_si_se_dice_y_se_guarda(p):    # noqa: F811
    aplicar(bloque('ELIMINAR:d') + crear('d/nuevo.txt', 'n'))
    (p / 'd' / 'mio.txt').write_text('mío')
    assert deshacer.resumen(deshacer.ultimo('.'))['cambiados'] == ['d']
    res = deshacer.deshacer('.')
    assert any('mio.txt' in fs for _, _, fs in os.walk(res['guardado'])) or (p / 'd' / 'mio.txt').exists()


def test_reintentar_deshacer_con_archivos_trabados(p, monkeypatch):     # noqa: F811
    """Borrar y volver a crear en la misma respuesta, con cualquiera de los archivos trabado en los primeros intentos."""
    trabados, llevar, copiar = set(), deshacer.llevar, deshacer.shutil.copyfile

    def mirar(*rutas):
        for t in trabados:
            for r in map(os.path.abspath, rutas):
                if t == r or t.startswith(r + os.sep):
                    raise PermissionError(13, 'trabado', r)
    monkeypatch.setattr(deshacer, 'llevar', lambda a, b, *o, **k: (mirar(a, b), llevar(a, b, *o, **k))[1])
    monkeypatch.setattr(deshacer.shutil, 'copyfile', lambda a, b, **k: (mirar(b), copiar(a, b, **k))[1])
    antes, azar, fallas = como_esta(p), random.Random(7), 0
    for _ in range(60):
        assert aplicar(bloque('ELIMINAR:app.py') + crear('app.py', 'x = 1') + crear('src/uno.py', 'dos') + bloque('ELIMINAR:d')
                       + crear('d/1.txt', 'otro'))['bien']
        for intento in range(4):
            trabados.clear()
            if intento < 3:
                trabados.update(str(p / r) for r in azar.sample(['app.py', 'src/uno.py', 'd/1.txt', 'd/2.txt'], 2))
            res = deshacer.deshacer('.')
            if not res['fallas']:
                break
            fallas += 1
        trabados.clear()
        assert not res['fallas'] and not res['perdidos'] and como_esta(p) == antes and deshacer.ultimo('.') is None
    assert fallas > 60, 'no se llegó a probar el reintento'


def test_reintentar_deshacer_no_deja_carpetas_vacias(p, monkeypatch):   # noqa: F811
    """La carpeta nueva no se pudo sacar en el primer intento porque adentro quedaba algo trabado."""
    antes, llevar = como_esta(p), deshacer.llevar
    assert aplicar(bloque('BATCH_MOVE', 'app.py -> x/\nviejo.py -> x/'))['bien']

    def trabado(de, a):
        if os.path.basename(de) == 'viejo.py':
            raise PermissionError(13, 'trabado', de)
        return llevar(de, a)
    monkeypatch.setattr(deshacer, 'llevar', trabado)
    assert deshacer.deshacer('.')['fallas'] and (p / 'app.py').exists()
    monkeypatch.setattr(deshacer, 'llevar', llevar)
    assert not deshacer.deshacer('.')['fallas'] and como_esta(p) == antes and not (p / 'x').exists()


def test_reintentar_deshacer_no_se_lleva_una_carpeta_que_estaba_vacia(p, monkeypatch):   # noqa: F811
    (p / 'c').mkdir()
    aplicar(bloque('ELIMINAR:c') + crear('c/1.txt', 'x') + crear('viejo.py', 'nuevo'))
    copiar = deshacer.shutil.copyfile
    monkeypatch.setattr(deshacer.shutil, 'copyfile', lambda a, b, **k: (_ for _ in ()).throw(PermissionError(13, 'trabado', b)))
    assert deshacer.deshacer('.')['fallas']
    monkeypatch.setattr(deshacer.shutil, 'copyfile', copiar)
    assert not deshacer.deshacer('.')['fallas'] and (p / 'c').is_dir() and (p / 'viejo.py').read_text() == 'x\n'


def test_reintentar_deshacer_guarda_las_dos_versiones_de_la_persona(p, monkeypatch):     # noqa: F811
    """Lo que apartó el primer intento lo pisaba el segundo."""
    llevar, trabado = deshacer.llevar, [True]
    aplicar(bloque('BATCH_MOVE', 'viejo.py -> d/'))

    def con_traba(de, a):
        if trabado[0] and os.path.dirname(de) == str(p / 'd'):
            raise PermissionError(13, 'trabado', de)
        return llevar(de, a)
    monkeypatch.setattr(deshacer, 'llevar', con_traba)
    (p / 'viejo.py').write_text('lunes')
    assert deshacer.deshacer('.')['fallas']
    (p / 'viejo.py').write_text('martes')
    trabado[0] = False
    res = deshacer.deshacer('.')
    guardadas = {open(os.path.join(c, f)).read() for c, _, fs in os.walk(res['guardado']) for f in fs}
    assert not res['fallas'] and (p / 'viejo.py').read_text() == 'x\n' and guardadas == {'lunes', 'martes'}


def test_en_otra_version_se_deshace_lo_que_es_de_ahi(p):    # noqa: F811
    con_git(p)
    for texto in (crear('uno.txt', '1'), crear('app.py', 'x = 1')):
        assert chispita.procesar_supertexto(texto)['bien']
    git('checkout', '-qb', 'vieja', 'HEAD~1', cwd=p)
    bien, dicho = acciones.deshacer('.')
    assert translator.get('undo_no_es_lo_ultimo').format(l='app.py') in dicho and not (p / 'uno.txt').exists()
    assert acciones.deshacer('.') == (False, translator.get('undo_otra_version').format(r='main'))
    git('add', '-A', cwd=p)
    git('commit', '-qm', 'x', cwd=p)
    git('checkout', '-q', 'main', cwd=p)
    assert (p / 'app.py').read_text() != APP and acciones.deshacer('.')[0] and (p / 'app.py').read_text() == APP


def con_git(p):
    git('init', '-q', cwd=p)
    git('add', '.', cwd=p)
    git('commit', '-qm', 'base', cwd=p)


def test_lo_ultimo_es_lo_ultimo_aunque_se_haya_tocado_en_otra_rama(p):    # noqa: F811
    con_git(p)
    for texto in (crear('uno.txt', '1'), crear('dos.txt', '2')):
        chispita.procesar_supertexto(texto)
    git('checkout', '-qb', 'nueva', cwd=p)
    (p / 'dos.txt').write_text('editado')
    bien, dicho = acciones.deshacer('.')
    assert bien and 'dos.txt' in dicho and (p / 'uno.txt').exists() and not (p / 'dos.txt').exists()


def test_eliminar_en_una_version_no_se_deshace_en_otra(p):  # noqa: F811
    con_git(p)
    (p / 'mio.py').write_text('m')
    git('add', '.', cwd=p)
    git('commit', '-qm', 'mio', cwd=p)
    chispita.procesar_supertexto(bloque('ELIMINAR:mio.py'))
    git('checkout', '-qb', 'antes', 'HEAD~2', cwd=p)
    assert acciones.deshacer('.') == (False, translator.get('undo_otra_version').format(r='main')) and not (p / 'mio.py').exists()
    git('checkout', '-q', 'main', cwd=p)
    assert acciones.deshacer('.')[0] and (p / 'mio.py').read_text() == 'm'


def test_lo_que_no_esta_en_git_se_deshace_en_cualquier_version(p, tmp_path):   # noqa: F811
    con_git(p)
    (tmp_path / 'bajadas').mkdir()
    for n in 'ab':
        (tmp_path / 'bajadas' / n).write_text(n)
    b = str(tmp_path / 'bajadas').replace('\\', '/')
    aplicar(bloque('BATCH_MOVE', f'{b}/a -> {b}/x/\n{b}/b -> {b}/x/'))
    git('checkout', '-qb', 'otra', cwd=p)
    os.remove(tmp_path / 'bajadas' / 'x' / 'a')
    dicho = acciones.deshacer('.')[1]
    assert (tmp_path / 'bajadas' / 'b').exists() and translator.get('undo_perdidos').split('{')[0] in dicho


def test_deshacer_sin_git_en_el_camino(p, monkeypatch):     # noqa: F811
    """GitHub Desktop trae el suyo: la carpeta tiene git y Chispita no lo encuentra."""
    con_git(p)
    chispita.procesar_supertexto(crear('uno.txt', '1'))
    git('checkout', '-qb', 'vieja', 'HEAD~1', cwd=p)
    monkeypatch.setenv('PATH', '')
    assert acciones.deshacer('.')[0]


def test_una_descarga_a_medias_no_entra_en_la_version(p):   # noqa: F811
    con_git(p)
    (p / '.chispita_12ab' / 'x').mkdir(parents=True)
    (p / '.chispita_12ab' / 'x' / 'a.txt').write_text('a')
    con_git(p / '.chispita_12ab' / 'x')
    assert chispita.procesar_supertexto(crear('uno.txt', '1'))['bien']
    guardado = subprocess.run(['git', 'show', '--name-only', '--format=', 'HEAD'], cwd=p, capture_output=True, text=True).stdout.split()
    assert guardado == ['uno.txt']


def test_una_rama_nueva_en_el_mismo_lugar_no_molesta(p):    # noqa: F811
    con_git(p)
    chispita.procesar_supertexto(crear('uno.txt', '1') + bloque('BATCH_MOVE', 'd -> e'), auto_commit=False)
    git('checkout', '-qb', 'nueva', cwd=p)
    assert acciones.deshacer('.')[0] and not (p / 'uno.txt').exists() and (p / 'd' / '1.txt').exists()


def test_despues_de_la_papelera_dice_que_no_es_lo_ultimo(p, papelera):  # noqa: F811
    aplicar(crear('n.txt', 'x'))
    aplicar(bloque('TRASH:logs/a.tmp'))
    bien, texto = acciones.deshacer('.')
    assert not bien and (p / 'n.txt').exists(), 'el primero solo avisa'
    bien, texto = acciones.deshacer('.')
    assert translator.get('undo_no_es_lo_ultimo').format(l='logs/a.tmp') in texto and not (p / 'n.txt').exists()


def test_lo_que_se_hizo_despues_de_avisar_si_es_lo_ultimo(p, papelera):     # noqa: F811
    aplicar(bloque('TRASH:logs/a.tmp'))
    acciones.deshacer('.')
    aplicar(crear('n.txt', 'x'))
    assert deshacer.ultimo('.')['despues'] == []
    bien, texto = acciones.deshacer('.')
    assert bien and 'a.tmp' not in texto


def test_si_no_se_puede_anotar_la_papelera_no_se_manda_nada(p, papelera, monkeypatch):   # noqa: F811
    aplicar(crear('n.txt', 'x'))

    def ajeno(self, que, ruta):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(deshacer.Respaldo, 'ajeno', ajeno)
    res = aplicar(crear('m.txt', 'x') + bloque('TRASH:logs/a.tmp'))
    assert not res['bien'] and (p / 'logs' / 'a.tmp').exists() and os.listdir(papelera) == []


# Un árbol de carpetas copiado de Windows

@pytest.mark.parametrize('arbol', [
    'C:.\n|   app.py\n|\n+---src\n|   |   uno.py\n|   |\n|   \\---dentro\n|           dos.py\n|\n\\---tests\n        test_uno.py',
    '+---src\n|   \\---a\n\\---b', '\\---solo', '    \\---a\n\\---', '\\---ELIMINAR', '\\\\---a'])
def test_un_arbol_de_windows_se_guarda_igual(p, arbol):     # noqa: F811
    assert aplicar(crear('arbol.txt', arbol))['bien']
    assert (p / 'arbol.txt').read_text(encoding='utf-8').rstrip('\n') == arbol


# Dos a la vez

def _otra(p, tmp_path):
    """Otra Chispita que quiere cambiar algo ahora mismo."""
    (tmp_path / 'otra.txt').write_text(crear('otra.txt', 'x'), encoding='utf-8')
    return subprocess.Popen([sys.executable, '-c', f'import runpy, sys; sys.path.insert(0, {RAIZ!r})\n'
                             'from chispita_core import utils; utils.ESPERA_TURNO = 0.3\n'
                             f'sys.argv = ["chispita.py", {str(tmp_path / "otra.txt")!r}]\n'
                             f'runpy.run_path({os.path.join(RAIZ, "chispita.py")!r}, run_name="__main__")'],
                            cwd=p, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


@pytest.mark.parametrize('falla', ['.chispita', 'temporal'])
def test_se_encuentran_aunque_a_una_le_falle_un_lugar(p, tmp_path, monkeypatch, falla):    # noqa: F811
    """Un antivirus con el archivo tomado un instante: cada una trababa en un lugar distinto y las dos escribían."""
    casa = os.path.join(os.path.expanduser('~'), '.chispita')
    abrir = open

    def con_falla(ruta, *a, **k):
        if str(ruta).endswith('chispita_en_uso.lock') and str(ruta).startswith(casa) == (falla == '.chispita'):
            raise PermissionError(13, 'tomado', ruta)
        return abrir(ruta, *a, **k)
    monkeypatch.setattr(utils, 'open', con_falla, raising=False)
    with utils.de_a_uno() as me_toca:
        assert me_toca
        dijo = _otra(p, tmp_path).communicate(timeout=30)[0].decode('utf-8', 'replace')
        assert not (p / 'otra.txt').exists() and 'Traceback' not in dijo, dijo
    dijo = _otra(p, tmp_path).communicate(timeout=30)[0].decode('utf-8', 'replace')
    assert (p / 'otra.txt').exists(), dijo


def test_dos_leyendo_al_mismo_archivo_no_mezclan(p, monkeypatch):   # noqa: F811
    """Dos lecturas con el mismo output_to: queda una de las dos entera, y nada a medias."""
    aplicar(bloque('EXPORT_INVENTORY:.', 'output_to: todo.csv\nformat: csv'))
    entero, cambiar = (p / 'exports' / 'todo.csv').read_bytes(), os.replace

    def replace(de, a):
        if str(de).endswith('.parcial'):
            monkeypatch.setattr(os, 'replace', cambiar)     # justo ahora termina la otra
            ops._quizas_output_to('de la otra', {'output_to': 'todo.csv'}, '.')
        return cambiar(de, a)
    monkeypatch.setattr(os, 'replace', replace)
    dicho = ops._quizas_output_to('mío', {'output_to': 'todo.csv'}, '.')
    assert (p / 'exports' / 'todo.csv').read_text(encoding='utf-8') == 'mío' != entero and 'todo.csv' in dicho
    assert os.listdir(p / 'exports') == ['todo.csv']


def test_una_carpeta_donde_no_se_puede_trabar_no_es_otra_chispita(p, monkeypatch):    # noqa: F811
    trabar = utils._trabar
    monkeypatch.setattr(utils, 'ESPERA_TURNO', 0)
    if os.name != 'nt':
        monkeypatch.setattr(utils.fcntl, 'flock', lambda *a: (_ for _ in ()).throw(OSError(errno.ENOLCK, 'sin trabas')))
        with open(p / 'app.py') as f:
            assert trabar(f) is None
    monkeypatch.setattr(utils, '_trabar', lambda archivo: None)
    assert aplicar(crear('n.txt', 'x'))['bien']


# Bajar un repo mientras pasa otra cosa

@pytest.mark.parametrize('metodo', ['git', 'zip'])
@pytest.mark.parametrize('estaba', [False, True])
def test_bajar_un_repo_no_borra_lo_que_aparecio_mientras(p, tmp_path, monkeypatch, metodo, estaba):   # noqa: F811
    def llega_algo():
        (p / 'lib').mkdir(exist_ok=True)
        (p / 'lib' / 'mio.txt').write_text('mío')
    if estaba:
        (p / 'lib').mkdir()
    if metodo == 'git':
        origen = tmp_path / 'origen'
        origen.mkdir()
        (origen / 'a.txt').write_text('a')
        for orden in (['init', '-q'], ['add', '.'], ['commit', '-qm', '1']):
            git(*orden, cwd=origen)
        correr = repos.correr

        def lento(args, **k):
            llega_algo()
            return correr(args, **k)
        monkeypatch.setattr(repos, 'correr', lento)
    else:
        origen = tmp_path / 'juego.zip'
        with zipfile.ZipFile(origen, 'w') as z:
            z.writestr('juego/a.txt', 'a')
        bajar = repos._descargar
        monkeypatch.setattr(repos, '_descargar', lambda *a: (llega_algo(), bajar(*a))[1])
    monkeypatch.setattr(repos, 'hay_git', lambda: True)
    res = repos.bajar(origen.as_uri(), 'lib', metodo=metodo)
    assert not res['ok'] and translator.get('repo_ya_existe').split('{')[0] in res['contenido']
    assert os.listdir(p / 'lib') == ['mio.txt'] and not [n for n in os.listdir(p) if n.startswith('.chispita')]


def test_si_falla_al_poner_lo_bajado_no_se_lleva_lo_de_la_persona(p, tmp_path, monkeypatch):     # noqa: F811
    """La carpeta vacía de destino está en otro disco, y copiar tarda."""
    with zipfile.ZipFile(tmp_path / 'juego.zip', 'w') as z:
        for n in 'abc':
            z.writestr(f'juego/{n}/1.txt', n)
    (p / 'lib').mkdir()
    llevar, puestas = repos.llevar, []

    def lento(de, a):
        if puestas:
            raise OSError(28, 'No space left on device')
        llevar(de, a)
        puestas.append(a)
        with open(os.path.join(a, 'mio.txt'), 'w') as f:
            f.write('mío')
    monkeypatch.setattr(repos, 'llevar', lento)
    res = repos.bajar((tmp_path / 'juego.zip').as_uri(), 'lib')
    assert not res['ok'] and translator.get('repo_a_medias').split('{')[0] in res['contenido']
    assert os.path.exists(os.path.join(puestas[0], 'mio.txt')) and translator.get('repo_ya_existe').split('. ')[1] not in res['contenido']


def test_bajar_un_repo_a_una_carpeta_vacia(p, repo_origen):     # noqa: F811
    (p / 'lib').mkdir()
    res = repos.bajar(repo_origen.as_uri(), 'lib', metodo='git')
    assert res['ok'] and sorted(os.listdir(p / 'lib')) == ['.git', 'a.txt'] and not [n for n in os.listdir(p) if n.startswith('.chispita')]


# Los textos

@pytest.mark.parametrize('mas', ['', 'group_by: extension\n'])
def test_output_to_escribe_siempre(p, mas):     # noqa: F811
    assert aplicar(bloque('EXPORT_INVENTORY:.', mas + 'output_to: x.csv\nformat: csv'))['bien']
    assert (p / 'exports' / 'x.csv').read_text(encoding='utf-8').count('\n') > 2

@pytest.fixture
def en_ingles():
    translator.set_language('en')
    yield
    translator.set_language('es')


def test_en_ingles_los_archivos_sin_extension_tambien(p, en_ingles, capsys):    # noqa: F811
    (p / 'LICENSE').write_text('x')
    for i in range(80):
        (p / 'd' / f'suelto{i}').write_text('x')
    res = aplicar(bloque('EXPORT_OVERVIEW:.') + bloque('EXPORT_TREE:.'))
    dicho = str(res) + capsys.readouterr().out
    assert 'sin ext' not in dicho and dicho.count(translator.get('ops_sin_ext')) >= 2


def test_el_readme_dice_donde_estan_las_copias_y_cuanto_ocupan():
    with open(os.path.join(RAIZ, 'README.md'), encoding='utf-8') as f:
        en, es = f.read().split('# Español')[-2:]
    for parte in (en, es):
        assert '.chispita\\deshacer' in parte and '1 GB' in parte and 'guardado-' in parte
        assert f' {deshacer.MAX_RESPALDOS} ' in parte and deshacer.MAX_PESO == 1024 ** 3
    assert 'problema_en.png' in en and 'problema.png' not in en
