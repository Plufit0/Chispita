"""Lo que de verdad contestan los chatbots: se ejecuta bien o se explica qué falta, y nunca queda un cambio a medias."""
import os
import re

import pytest
from conftest import RAIZ

import chispita
from chispita_core.i18n import translator
from chispita_core.io import NoSePuede, calcular_creacion, reemplazar_texto
from chispita_core.parser import ordenes, parsear_supertexto

FIN, OLD, NEW = '<<<' + 'END>>>', '<<<' + 'OLD>>>', '<<<' + 'NEW>>>'
APP = 'def saludar(nombre):\n    print("Hola " + nombre)\n\n\ndef sumar(a, b):\n    return a + b\n'
REP = 'x = 1\ny = 0\nx = 1\n'
NBSP = '\u00a0'


def cambio(viejo, nuevo, f='app.py'):
    return f'---REPLACE_BLOCK:{f}---\n{OLD}\n{viejo}\n{NEW}\n{nuevo}\n{FIN}\n'


def crear(f='n.py', texto='x = 1'):
    return f'---CREAR:{f}---\n{texto}\n{FIN}\n'


@pytest.fixture
def proyecto(tmp_path, monkeypatch):
    p = tmp_path / 'p'
    p.mkdir()
    (p / 'app.py').write_bytes(APP.encode())
    (p / 'rep.py').write_bytes(REP.encode())
    monkeypatch.chdir(p)
    return p


def aplicar(texto):
    return chispita.procesar_supertexto(texto, auto_commit=False)


def como_esta(p):
    return {os.path.relpath(os.path.join(r, f), p): open(os.path.join(r, f), 'rb').read()
            for r, _, fs in os.walk(p) for f in fs}


CREAN = {
    'explicaciones y bloque de código': f'Claro, acá va:\n\n```\n{crear()}```\n\nAvisame cualquier cosa.',
    'otro bloque de código adentro': f'---CREAR:n.py---\n```python\nx = 1\n```\n{FIN}',
    'cierre corrido': f'1. Creo:\n   ---CREAR:n.py---\n   x = 1\n   {FIN}\n',
    'todo corrido': f'    ---CREAR:n.py---\n    x = 1\n    {FIN}\n',
    'ruta entre comillas': f'---CREAR:`n.py`---\nx = 1\n{FIN}',
    'minúsculas': f'---crear:n.py---\nx = 1\n{FIN}',
    'espacios': f'--- CREAR: ./n.py ---\nx = 1\n{FIN}',
    'negrita': f'**---CREAR:n.py---**\nx = 1\n**{FIN}**',
    'raya larga': f'—CREAR:n.py—\nx = 1\n{FIN}',
    'raya larga y corta': f'—-CREAR:n.py—-\nx = 1\n{FIN}',
    'nombre en inglés': f'---CREATE:n.py---\nx = 1\n{FIN}',
    'cierre incompleto': '---CREAR:n.py---\nx = 1\n<<END>>\n',
    'copiado del código de la página': '---CREAR:n.py---\nx = 1\n' + FIN.replace('<', '&lt;').replace('>', '&gt;'),
    'cierre pegado al último renglón': f'---CREAR:n.py---\nx = 1{FIN}\n',
    'rayas de markdown antes': f'---\n\nHola\n\n---\n{crear()}',
    'caracteres invisibles': f'\u200b---CREAR:n.py---\nx = 1\n\u200b{FIN}',
    'saltos de Windows': crear().replace('\n', '\r\n'),
}


@pytest.mark.parametrize('texto', CREAN.values(), ids=CREAN)
def test_formas_de_escribir_un_archivo(proyecto, texto):
    aplicar(texto)
    assert (proyecto / 'n.py').read_text() == 'x = 1'
    assert len(como_esta(proyecto)) == 3 and (proyecto / 'app.py').read_text() == APP


CAMBIAN = {
    'comillas tipográficas': cambio('def saludar(nombre):\n    print(“Hola ” + nombre)', 'def saludar(nombre):\n    print(“Chau ” + nombre)'),
    'espacios raros': cambio(f'def saludar(nombre):\n{NBSP * 4}print("Hola " + nombre)', f'def saludar(nombre):\n{NBSP * 4}print("Chau " + nombre)'),
    'corrido de más': cambio('    def saludar(nombre):\n        print("Hola " + nombre)', '    def saludar(nombre):\n        print("Chau " + nombre)'),
    'de a dos en vez de cuatro': cambio('def saludar(nombre):\n  print("Hola " + nombre)', 'def saludar(nombre):\n  print("Chau " + nombre)'),
    'espacios al final': cambio('def saludar(nombre):  \n    print("Hola " + nombre) ', 'def saludar(nombre):\n    print("Chau " + nombre)'),
    'barra invertida': cambio('"Hola "', '"Chau "', '.\\app.py'),
    'con bloque de código': cambio('```python\n    print("Hola " + nombre)\n```', '```python\n    print("Chau " + nombre)\n```'),
    'cierra también lo viejo': f'---REPLACE_BLOCK:app.py---\n{OLD}\n    print("Hola " + nombre)\n{FIN}\n{NEW}\n    print("Chau " + nombre)\n{FIN}\n',
}


@pytest.mark.parametrize('texto', CAMBIAN.values(), ids=CAMBIAN)
def test_formas_de_cambiar_una_parte(proyecto, texto):
    aplicar(texto)
    assert (proyecto / 'app.py').read_text() == APP.replace('Hola', 'Chau')


# texto -> lo que tiene que decirle a la persona
FRENAN = {
    'falta un cierre en el medio': (f'---CREAR:n.py---\nx = 1\n\n{crear("m.py")}', 'cli_cortado'),
    'cierra solo el bloque de código': ('```\n---CREAR:n.py---\nx = 1\n```\n\nListo.', 'cli_cortado'),
    'cortado al final': (crear() + '---CREAR:app.py---\ndef sal', 'cli_cortado'),
    'sangría perdida': (cambio('def saludar(nombre):\nprint("Hola " + nombre)', 'def saludar(nombre):\nprint("Chau " + nombre)'), 'io_sangria_distinta'),
    'comando inventado': (crear() + f'---EDITAR:app.py---\nx\n{FIN}', 'cli_no_es_comando'),
    'dos cambios que se pisan': (cambio('    return a + b', '    return a - b') + cambio('def sumar(a, b):\n    return a + b', 'def sumar(a, b):\n    return a * b'), 'io_se_pisan'),
    'está dos veces': (cambio('x = 1', 'x = 2', 'rep.py'), 'io_varias_veces'),
    'el segundo no está': (cambio('def sumar(a, b):', 'def restar(a, b):') + cambio('no existe esto', 'x'), 'io_no_coincide'),
    'lo viejo vacío': (cambio('', '# nuevo'), 'io_viejo_vacio'),
    'falta lo nuevo': (f'---REPLACE_BLOCK:app.py---\n{OLD}\nx\n{FIN}\n', 'cli_mal_armado'),
    'el resto queda igual': (crear('app.py', 'def saludar(nombre):\n    print("Chau")\n\n# ... el resto del código queda igual ...'), 'io_vino_resumido'),
    'rest of the code': (crear('app.py', 'def saludar(nombre):\n    pass\n\n# rest of the code remains the same'), 'io_vino_resumido'),
    'el resto igual, en un cambio': (cambio(APP.strip(), 'def saludar(nombre):\n    pass\n\n# ... existing code ...'), 'io_vino_resumido'),
    'archivo vacío': (crear('app.py', ''), 'io_vino_vacio'),
    'sin nombre': (f'---CREAR---\nx\n{FIN}', 'io_sin_ruta'),
    'el archivo no existe': (cambio('a', 'b', 'nada.py'), 'io_no_existe'),
}


@pytest.mark.parametrize('texto,clave', FRENAN.values(), ids=FRENAN)
def test_lo_que_no_se_puede_se_explica_y_no_toca_nada(proyecto, texto, clave):
    antes = como_esta(proyecto)
    res = aplicar(crear('primero.py') + texto)
    assert como_esta(proyecto) == antes, 'el primer cambio se podía, pero van todos o ninguno'
    assert res['trabado'] and not [r for r in res['results'] if r['status'] == 'ok']
    # Se compara con el texto fijo más largo de la explicación
    fijo = max(re.split(r'\{\w+\}', translator.get(clave)), key=len).strip()
    assert fijo in res['informe']
    assert translator.get('inf_pedido_todo') in res['informe'], 'la IA tiene que mandar todo de nuevo'


def test_varios_cambios_en_un_solo_comando(proyecto):
    aplicar(f'---REPLACE_BLOCK:app.py---\n{OLD}\ndef saludar(nombre):\n{NEW}\ndef hola(nombre):\n'
            f'{OLD}\ndef sumar(a, b):\n{NEW}\ndef suma(a, b):\n{FIN}\n')
    assert (proyecto / 'app.py').read_text() == APP.replace('saludar', 'hola').replace('sumar', 'suma')


def test_si_uno_solo_ocupa_el_renglon_entero_es_ese(proyecto):
    (proyecto / 'app.py').write_text('max = 10\nx = 1\n')
    aplicar(cambio('x = 1', 'x = 2'))
    assert (proyecto / 'app.py').read_text() == 'max = 10\nx = 2\n'


def test_un_archivo_que_habla_de_chispita_no_se_parte(proyecto):
    adentro = f'Ejemplo:\n---CREAR:z.py---\nx\n\\{FIN}\nfin'
    aplicar(crear('g.md', adentro))
    assert (proyecto / 'g.md').read_text(encoding='utf-8') == adentro.replace('\\', '')
    assert not (proyecto / 'z.py').exists()


def test_las_marcas_de_codigo_de_un_md_se_quedan(proyecto):
    texto = '```\npip install x\n```'
    aplicar(crear('LEEME.md', texto))
    assert (proyecto / 'LEEME.md').read_text() == texto


def test_un_texto_comun_no_es_un_comando():
    for texto in ('```python\nprint("hola")\n```', '--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-x\n+y\n',
                  'Listo, ---con esto--- alcanza.\n---\n', '-- delete: borrar lo viejo\nDELETE FROM t;\n'):
        assert parsear_supertexto(texto) == []


def test_comentarios_que_no_son_un_resumen():
    """Hablar del resto de algo, o tener ya ese renglón, no es mandar el código por la mitad."""
    for renglon in ('# el resto de la división', 'resto = a % b', 'x = [...]', '# lee el resto del archivo',
                    '# Same as _mul(), with inversed b.', 'print("... el resto")', '# cargando...'):
        assert calcular_creacion(f'a = 1\n{renglon}', 'a.py', 'a = 0\n')
    assert calcular_creacion('a = 1\n# ... el resto igual', 'a.py', 'a = 0\n# ... el resto igual\n')


@pytest.mark.parametrize('renglon', [
    '# ... el resto del código queda igual ...', '// ... resto del código', '// ... existing code ...', '...rest of the code...',
    '# rest of the code remains the same', '<!-- resto del HTML igual -->', '/* ... demás estilos sin cambios ... */',
    '# (el resto queda igual)', '// El resto del archivo sigue igual', '{/* ... rest of the code */}', '# Resto del código aquí',
    '# [...] código anterior', '    # ... other methods ...', '// rest of your code here', '# … código existente …'])
def test_maneras_de_mandar_el_codigo_por_la_mitad(renglon):
    with pytest.raises(NoSePuede):
        calcular_creacion(f'a = 1\n{renglon}\nb = 2', 'a.py', 'a = 0\n')


def test_los_mismos_comandos_que_numera_la_ventana():
    st = f'hola\n{crear()}```\n{cambio("a", "b")}'
    assert ordenes(st) == [(2, 'CREAR'), (6, 'REPLACE_BLOCK')]


def test_un_texto_larguisimo_no_se_cuelga():
    import time
    t0 = time.perf_counter()
    parsear_supertexto(crear(texto='- --- *** ``` <<< >>>\n' * 50000))
    parsear_supertexto('---CREAR:a---\n' * 3000)
    parsear_supertexto('---hola---\n' * 20000)
    calcular_creacion('    linea = calcular(1)  # nada\n' * 50000, 'a.py', 'x\n')
    calcular_creacion(' ' * 200000 + '\n' + '#' * 200000, 'a.py', 'x\n')
    assert time.perf_counter() - t0 < 5


# Las guías

@pytest.mark.parametrize('guia', ['guia.txt', 'guia_en.txt', 'guia_corta.txt', 'guia_corta_en.txt'])
def test_los_ejemplos_de_las_guias_andan(guia):
    texto = open(os.path.join(RAIZ, guia), encoding='utf-8').read()
    pedidos = [p for p in parsear_supertexto(texto) if p['comando'] != 'COMANDO']
    assert {'CREAR', 'REPLACE_BLOCK', 'ELIMINAR'} <= {p['comando'] for p in pedidos}
    assert not [p for p in pedidos if p.get('error')]


def test_las_guias_nombran_todos_los_comandos():
    from chispita_core.parser import COMANDOS_CONOCIDOS, MODIFICADORES_CONOCIDOS
    es, en, corta, corta_en = (open(os.path.join(RAIZ, g), encoding='utf-8').read()
                               for g in ('guia.txt', 'guia_en.txt', 'guia_corta.txt', 'guia_corta_en.txt'))
    assert not [c for c in COMANDOS_CONOCIDOS if c not in es or c not in en]
    for comando in COMANDOS_CONOCIDOS:
        assert (comando in corta) == (comando in corta_en), comando
    assert not [m for m in MODIFICADORES_CONOCIDOS if (m in es) != (m in en)] and es.count('\n') + 2 == en.count('\n')


def test_la_guia_corta_es_corta():
    """Se pega en cada chat nuevo: que no vuelva a crecer sin querer."""
    for guia in ('guia_corta.txt', 'guia_corta_en.txt'):
        assert len(open(os.path.join(RAIZ, guia), encoding='utf-8').read()) < 2600


def test_reemplazo_no_toca_nada_mas():
    crudo = 'a\r\nb\nc\r\n\tz'
    assert reemplazar_texto(crudo, 'b', 'B') == 'a\r\nB\nc\r\n\tz'
