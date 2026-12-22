import json
import os
import subprocess
import sys

import pytest
from conftest import RAIZ

import chispita
from chispita_core import acciones
from chispita_core.parser import parsear_supertexto

FIN = '<<<' + 'END>>>'
REEMPLAZO = '---REPLACE_BLOCK:./{f}---\n<<<' + 'OLD>>>\n{v}\n<<<' + 'NEW>>>\n{n}\n' + FIN + '\n'


def test_simulacro_global_no_toca_nada(tmp_path, monkeypatch):
    """Antes, dry_run global igual creaba y reemplazaba archivos."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'a.txt').write_text('uno\n')
    st = (f'---CONFIG---\ndry_run: true\n{FIN}\n---CREAR:./nuevo.txt---\nx\n{FIN}\n'
          + REEMPLAZO.format(f='a.txt', v='uno', n='dos') + REEMPLAZO.format(f='a.txt', v='tres', n='x')
          + f'---ELIMINAR:./a.txt---\n{FIN}\n---GIT_COMMIT:no---\n{FIN}\n')
    res = chispita.procesar_supertexto(st)
    assert sorted(os.listdir(tmp_path)) == ['a.txt']
    assert (tmp_path / 'a.txt').read_text() == 'uno\n'
    assert [r['status'] for r in res['results']] == ['dry_run', 'dry_run', 'error', 'dry_run']


def test_reemplazo_conserva_saltos_de_windows(tmp_path):
    (tmp_path / 'a.py').write_bytes(b'a = 1\r\nb = 2\r\n')
    ok, _ = acciones.aplicar(REEMPLAZO.format(f='a.py', v='a = 1\nb = 2', n='a = 1\nb = 3'), tmp_path)
    assert ok and (tmp_path / 'a.py').read_bytes() == b'a = 1\r\nb = 3\r\n'


def test_reemplazo_fallido_muestra_lo_que_hay_de_verdad(tmp_path):
    (tmp_path / 'a.py').write_text('x = 0\n\ndef volar(n):\n    return n\n')
    ok, texto = acciones.aplicar(REEMPLAZO.format(f='a.py', v='def volar(n):\n    return m', n='z'), tmp_path)
    assert not ok
    assert 'renglones 3-' in texto and '    return n' in texto
    assert (tmp_path / 'a.py').read_text().startswith('x = 0')


def test_aplicar_no_hace_commit_y_vuelve_a_la_carpeta(tmp_path):
    antes = os.getcwd()
    ok, texto = acciones.aplicar(f'---CREAR:./s/n.txt---\nñandú\n{FIN}\n', tmp_path)
    assert ok and os.getcwd() == antes
    assert (tmp_path / 's' / 'n.txt').read_text(encoding='utf-8') == 'ñandú'
    assert not (tmp_path / '.git').exists()
    assert 'n.txt' not in texto      # lo que salió bien se informa solo con la cantidad


def test_simular_lote_lista_los_movimientos(tmp_path):
    (tmp_path / 'a.txt').write_text('x')
    ok, texto = acciones.aplicar(f'---BATCH_MOVE---\nbase: {tmp_path}\na.txt -> T/\n{FIN}\n', tmp_path, simular=True)
    assert ok and 'simulados 1' in texto and '/T/a.txt' in texto
    assert (tmp_path / 'a.txt').exists()


def test_comandos_nuevos_de_lectura(proyecto, monkeypatch):
    monkeypatch.chdir(proyecto)
    st = (f'---EXPORT_OVERVIEW:.---\n{FIN}\n---EXPORT_MAP:.---\nonly: *.py\n{FIN}\n'
          f'---EXPORT_SEARCH:.---\npattern: girar\n{FIN}\n---EXPORT_FILE:./src/main.py:9-10---\n{FIN}\n'
          f'---EXPORT_TREE:.---\n{FIN}\n---EXPORT_TREE:.---\nformat: classic\n{FIN}\n'
          f'---EXPORT_TREE_FOLDERS:.---\n{FIN}\n')
    res = chispita.procesar_supertexto(st)
    salidas = [e['contenido'] for e in res['exports']]
    assert len(salidas) == 7
    assert '.gd' not in salidas[1] and 'girar' in salidas[2]
    assert salidas[3].endswith('def main():\n    return Motor().girar(3)')
    assert '└──' in salidas[5] and '└──' not in salidas[4]
    assert 'src/ 4' in salidas[6]


def test_rutas_de_windows_no_se_confunden_con_modificadores():
    c = parsear_supertexto(f'---BATCH_MOVE---\nbase: C:/Users/x\nC:/a.txt -> D:/b/\n{FIN}\n')[0]
    assert c['modificadores'] == {'base': 'C:/Users/x'} and c['lineas'] == ['C:/a.txt -> D:/b/']


def _correr(*args, entrada=None, cwd=None):
    return subprocess.run([sys.executable, os.path.join(RAIZ, 'chis.py'), *args], capture_output=True,
                          input=entrada, cwd=cwd, env=dict(os.environ, CHISPITA_LANG='es'))


@pytest.mark.parametrize('args,codigo,texto', [
    (('resumen', '.'), 0, 'Un juego de prueba.'),
    (('arbol',), 0, 'src/:'),
    (('mapa', 'src/main.py'), 0, '9 main()'),
    (('buscar', 'girar', '--solo', '*.py'), 0, '2 coincidencias'),
    (('leer', 'src/main.py:9-9', '-n'), 0, '9\tdef main():'),
    (('pesos',), 0, 'src'),
    (('arbol', 'noexiste'), 1, 'no existe'),
    (('buscar', '('), 1, 'patrón inválido'),
])
def test_consola(proyecto, args, codigo, texto):
    r = _correr(*args, cwd=proyecto)
    assert r.returncode == codigo, r.stderr
    assert texto in r.stdout.decode('utf-8')


def test_consola_aplicar_por_entrada_estandar(tmp_path):
    r = _correr('aplicar', '-', '--carpeta', str(tmp_path),
                entrada=f'---CREAR:./ñ.txt---\nhola\n{FIN}\n'.encode('utf-8'))
    assert r.returncode == 0 and (tmp_path / 'ñ.txt').read_text() == 'hola'


def test_consola_recibe_los_patrones_tal_cual():
    """En Windows '--solo *.py' llegaba cambiado por la lista de archivos de la carpeta."""
    r = _correr('buscar', 'def bajar', '.', '--solo', '*.py', cwd=RAIZ)
    assert r.returncode == 0 and 'repos.py' in r.stdout.decode('utf-8'), r.stderr


def test_servidor_mcp(proyecto):
    pedidos = [
        {'id': 0, 'method': 'server/discover', 'params': {}},      # clientes nuevos prueban esto primero
        {'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18'}},
        {'method': 'notifications/initialized'},
        {'id': 2, 'method': 'tools/list'},
        {'id': 3, 'method': 'tools/call', 'params': {'name': 'mapa', 'arguments': {'ruta': str(proyecto)}}},
        {'id': 4, 'method': 'tools/call', 'params': {'name': 'buscar', 'arguments': {}}},
        {'id': 5, 'method': 'tools/call', 'params': {'name': 'inventada'}},
        {'id': 6, 'method': 'tools/call', 'params': {'name': 'aplicar', 'arguments': {
            'carpeta': str(proyecto), 'supertexto': f'---GIT_COMMIT:ñ---\n{FIN}\n', 'simular': True}}},
        {'id': 7, 'method': 'ping'},
        # Pedidos rotos: se contestan, y el servidor sigue en pie
        {'id': 8, 'method': 'tools/list', 'params': [1]},
        {'id': 9, 'method': 'tools/call', 'params': {'name': 'mapa', 'arguments': 'x'}},
        {'id': 10, 'method': 'tools/call', 'params': {'name': 'mapa', 'arguments': {'ruta': 'no-esta-\ud800'}}},
        {'id': 11, 'method': 'ping'},
    ]
    entrada = ''.join(json.dumps({'jsonrpc': '2.0', **p}) + '\n' for p in pedidos) + 'esto no es json\n'
    r = subprocess.run([sys.executable, os.path.join(RAIZ, 'chispita_mcp.py')], input=entrada.encode(),
                       capture_output=True, timeout=60)
    lineas = r.stdout.decode('utf-8').splitlines()
    resp = {m['id']: m for m in map(json.loads, lineas)}
    assert len(lineas) == 13 and b'\r' not in r.stdout
    assert resp[0]['error']['code'] == -32601
    assert resp[1]['result']['protocolVersion'] == '2025-06-18'
    herramientas = resp[2]['result']['tools']
    assert len(herramientas) == 8 and all(h['description'] and h['inputSchema'] for h in herramientas)
    assert '9 main()' in resp[3]['result']['content'][0]['text']
    assert resp[4]['result']['isError'] and 'patron' in resp[4]['result']['content'][0]['text']
    assert resp[5]['error']['code'] == -32602
    assert not resp[6]['result']['isError']
    assert resp[7]['result'] == {} and resp[None]['error']['code'] == -32700
    assert resp[8]['error']['code'] == -32602
    assert resp[9]['result']['isError'] and resp[10]['result']['isError'] and resp[11]['result'] == {}
