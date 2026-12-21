import pytest
from conftest import git

from chispita_core import acciones, herramientas as H, ops


def test_listado_respeta_gitignore_con_y_sin_git(proyecto):
    esperado = ['.gitignore', 'README.md', 'nivel.tscn', 'src/icono.png', 'src/icono.png.import',
                'src/jugador.gd', 'src/main.py']
    assert H.listar_archivos(proyecto) == esperado
    git('init', '-q', cwd=proyecto)
    assert H.listar_archivos(proyecto) == esperado


def test_arbol_una_linea_por_carpeta_y_ruta_una_sola_vez(proyecto):
    lineas = H.arbol(proyecto).split('\n')
    assert len(lineas) == 3
    assert lineas[2] == 'src/: icono.png jugador.gd main.py (+1 .import/.uid)'
    assert sum(str(proyecto) in l for l in lineas) <= 1


def test_arbol_resume_carpetas_grandes_y_profundidad(tmp_path):
    (tmp_path / 'fotos' / 'viejas').mkdir(parents=True)
    for i in range(60):
        (tmp_path / 'fotos' / f'f{i:02}.jpg').write_text('x')
    (tmp_path / 'fotos' / 'viejas' / 'v.jpg').write_text('x')
    assert '.jpg×60' in H.arbol(tmp_path)
    assert 'más adentro' in H.arbol(tmp_path, depth=1)
    assert H.arbol(tmp_path, max_nombres=0, max_lineas=0).count('.jpg') == 61


def test_mapa_python_godot_y_escena(proyecto):
    m = H.mapa(proyecto)
    assert ' 4 class Motor(object)\n  5 girar(vueltas, *, rapido)\n 9 main()' in m
    assert 'src/jugador.gd 7 · Jugador < Node2D' in m and ' 4 signal murio' in m
    assert 'nivel.tscn' in m and 'script src/jugador.gd' in m
    assert 'Sprite2D ×9: g0 g1 g2 …' in m          # hermanos repetidos, agrupados
    assert 'Moneda=moneda.tscn' in m
    assert m.index('src/main.py') < m.index('README.md')   # primero el código


def test_mapa_no_se_cae_con_python_invalido(tmp_path):
    (tmp_path / 'roto.py').write_text('def x(:\n')
    assert 'roto.py' in H.mapa(tmp_path)


@pytest.mark.parametrize('nombre,texto,esperado', [
    ('a.js', 'export async function correr(a, b) {\n  if (a) {\n  }\n}\n', '1 correr(a, b)'),
    ('a.ts', 'export class Nave {\n  volar(x: number): void {\n  }\n}\n', '2 volar(x: number)'),
    ('a.cs', 'public class Nave {\n    private static int Volar(int x) {\n', '2 Volar(int x)'),
    ('a.go', 'func (n *Nave) Volar(x int) error {\n', '1 Volar(x int)'),
    ('a.rs', 'pub fn volar(x: i32) -> i32 {\n', '1 volar(x: i32)'),
    ('a.c', 'static int volar(int x)\n{\n    return usar(x);\n}\n', '1 volar(int x)'),
])
def test_mapa_otros_lenguajes(tmp_path, nombre, texto, esperado):
    (tmp_path / nombre).write_text(texto)
    m = H.mapa(tmp_path)
    assert esperado in m
    assert ' if(' not in m and 'usar(' not in m


def test_buscar_agrupa_y_avisa_topes(proyecto):
    r = H.buscar('girar', proyecto)
    assert r.split('\n')[0].startswith('2 coincidencias en 1 archivos')   # el .png binario no cuenta
    assert r.count('src/main.py') == 1
    assert '(se muestran 1)' in H.buscar('girar', proyecto, max_por_archivo=1)
    assert H.buscar('GIRAR', proyecto).startswith('0 ')
    assert H.buscar('GIRAR', proyecto, distinguir=False).startswith('2 ')
    assert H.buscar('girar', proyecto, solo='*.gd').startswith('0 ')
    with pytest.raises(ValueError):
        H.buscar('(', proyecto)


@pytest.mark.parametrize('espec,esperado', [
    ('ops.py:10-40', ('ops.py', 10, 40)), ('ops.py:7', ('ops.py', 7, 7)),
    ('C:/x/ops.py:40-10', ('C:/x/ops.py', 10, 40)), ('C:/x/ops.py', ('C:/x/ops.py', None, None)),
])
def test_rangos(espec, esperado):
    assert H.separar_rango(espec) == esperado


def test_leer_varios_con_rango(proyecto):
    r = H.leer(['src/main.py:9-10', 'README.md', 'nada.py'], base=str(proyecto))
    assert '=== src/main.py 9-10/10\ndef main():\n    return Motor().girar(3)' in r
    assert '# Juego' in r and 'no existe: nada.py' in r
    assert '9\tdef main():' in H.leer('src/main.py:9', base=str(proyecto), numeros=True)


def test_resumen_es_corto_y_dice_lo_importante(proyecto):
    r = H.resumen(proyecto)
    assert 'Un juego de prueba.' in r and '.gd 1' in r
    assert len(r) < 1500


def test_formatos_compactos_de_pc(tmp_path):
    for n in ('a', 'b'):
        (tmp_path / n).mkdir()
        (tmp_path / n / 'igual.bin').write_bytes(b'z' * 3000)
    raiz = str(tmp_path).replace('\\', '/')
    dup = acciones.pc('duplicados', str(tmp_path), min_tam='1KB')
    assert '2.9K: a/igual.bin = b/igual.bin' in dup or '2.9K: b/igual.bin = a/igual.bin' in dup
    for que in ('pesos', 'inventario'):
        r = acciones.pc(que, str(tmp_path))
        assert r.count(raiz) == 1 and '2.9K' in r
    with pytest.raises(ValueError):
        acciones.pc('otra', str(tmp_path))


def test_mover_con_base_y_carpeta_destino(tmp_path):
    (tmp_path / 'a.exe').write_text('x')
    (tmp_path / 'b.jpg').write_text('x')
    r = ops.batch_move(None, ['a.exe -> Instaladores/', 'b.jpg -> Fotos/c.jpg'],
                       {'base': str(tmp_path)}, {})
    assert r['affected'] == 2
    assert (tmp_path / 'Instaladores' / 'a.exe').exists() and (tmp_path / 'Fotos' / 'c.jpg').exists()
