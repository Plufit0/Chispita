"""
chispita_mcp.py: Chispita como servidor MCP (Claude Code, Claude Desktop, etc.)
==============================================================================
Conectar en Claude Code (Windows, una sola vez):

    claude mcp add chispita --scope user -- python "C:/ruta/a/Chispita/chispita_mcp.py"

Habla MCP por entrada/salida estándar (JSON-RPC 2.0, un mensaje por línea) sin
instalar nada aparte de lo que ya usa Chispita. Los clientes de la revisión
2026-07-28 prueban primero 'server/discover', reciben "método desconocido" y
siguen con el saludo 'initialize', que es el que se implementa acá.

La definición de estas herramientas ocupa lugar en el contexto de cada sesión:
por eso son pocas y sus descripciones, cortas.
"""

import json
import os
import sys

# El canal real se guarda aparte y 'print' va a stderr: una sola línea suelta en
# la salida estándar rompería el protocolo. En binario, para que Windows no
# cambie los saltos de línea.
_ENTRADA, _SALIDA = sys.stdin.buffer, sys.stdout.buffer
sys.stdout = sys.stderr
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from chispita_core import acciones, herramientas  # noqa: E402
from chispita_core.i18n import translator  # noqa: E402

VERSION = '2.2'
PROTOCOLOS = ('2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25')

T = translator.get


def _texto(clave=None):
    return {'type': 'string', **({'description': T(clave)} if clave else {})}


def _entero(clave=None):
    return {'type': 'integer', **({'description': T(clave)} if clave else {})}


def _si_no(clave=None):
    return {'type': 'boolean', **({'description': T(clave)} if clave else {})}


def _def(nombre, props, obligatorios=(), escribe=False, red=False):
    anot = {'readOnlyHint': not escribe}
    if escribe:
        anot['destructiveHint'] = nombre == 'aplicar'
    if red:
        anot['openWorldHint'] = True
    esquema = {'type': 'object', 'properties': props}
    if obligatorios:
        esquema['required'] = list(obligatorios)
    return {'name': nombre, 'description': T('mcp_' + nombre), 'inputSchema': esquema,
            'annotations': anot}


def definiciones():
    filtros = {'solo': _texto('mcp_p_solo'), 'excluir': _texto()}
    return [
        _def('resumen', {'ruta': _texto()}),
        _def('arbol', {'ruta': _texto(), 'profundidad': _entero(), 'solo_carpetas': _si_no(),
                       **filtros}),
        _def('mapa', {'ruta': _texto(), **filtros}),
        _def('buscar', {'patron': _texto('mcp_p_patron'), 'ruta': _texto(),
                        'contexto': _entero(), 'ignorar_mayusculas': _si_no(), **filtros},
             ['patron']),
        _def('leer', {'archivos': {'type': 'array', 'items': {'type': 'string'}},
                      'numeros': _si_no()}, ['archivos']),
        _def('pc', {'que': {'type': 'string', 'enum': ['pesos', 'duplicados', 'inventario']},
                    'ruta': _texto(), 'top': _entero(), 'profundidad': _entero(),
                    'min_tam': _texto('mcp_p_min'), 'mas_viejo_que': _texto('mcp_p_viejo'),
                    **filtros}, ['que', 'ruta']),
        _def('bajar_repo', {'url': _texto(), 'destino': _texto(), 'rama': _texto(),
                            'historial': _si_no()}, ['url', 'destino'], escribe=True, red=True),
        _def('aplicar', {'supertexto': _texto(), 'carpeta': _texto(), 'simular': _si_no(),
                         'commit': _si_no()}, ['supertexto', 'carpeta'], escribe=True),
    ]


def _llamar(nombre, a):
    """Devuelve (salió_bien, texto)."""
    ruta = a.get('ruta') or '.'
    filtros = {'solo': a.get('solo'), 'excluir': a.get('excluir')}
    if nombre == 'resumen':
        return True, herramientas.resumen(ruta)
    if nombre == 'arbol':
        return True, herramientas.arbol(ruta, depth=a.get('profundidad'),
                                        solo_carpetas=bool(a.get('solo_carpetas')), **filtros)
    if nombre == 'mapa':
        return True, herramientas.mapa(ruta, **filtros)
    if nombre == 'buscar':
        return True, herramientas.buscar(a['patron'], ruta, contexto=int(a.get('contexto') or 0),
                                         distinguir=not a.get('ignorar_mayusculas'), **filtros)
    if nombre == 'leer':
        archivos = a['archivos']
        fallas = []
        texto = herramientas.leer([archivos] if isinstance(archivos, str) else archivos,
                                  numeros=bool(a.get('numeros')), fallas=fallas)
        return not fallas, texto
    if nombre == 'pc':
        texto = acciones.pc(a['que'], ruta, top=a.get('top') or 40,
                            profundidad=a.get('profundidad') or 1, min_tam=a.get('min_tam'),
                            mas_viejo_que=a.get('mas_viejo_que'), **filtros)
        return not texto.startswith('[ERROR]'), texto
    if nombre == 'bajar_repo':
        return acciones.bajar_repo(a['url'], a['destino'], rama=a.get('rama'),
                                   historial=bool(a.get('historial')))
    if nombre == 'aplicar':
        return acciones.aplicar(a['supertexto'], a['carpeta'], simular=bool(a.get('simular')),
                                commit=str(a.get('commit') or '').strip().lower() in ('true', '1', 'si', 'sí', 'yes'))
    raise LookupError(nombre)


def _error(ident, codigo, mensaje):
    return {'jsonrpc': '2.0', 'id': ident, 'error': {'code': codigo, 'message': mensaje}}


def responder(msg):
    """Procesa un mensaje JSON-RPC y devuelve la respuesta (o None si no lleva)."""
    if not isinstance(msg, dict):
        return _error(None, -32600, 'Invalid Request')
    ident, metodo, params = msg.get('id'), msg.get('method'), msg.get('params') or {}
    if 'id' not in msg or metodo is None:
        return None      # notificación, o respuesta a algo que no pedimos
    if not isinstance(params, dict):
        return _error(ident, -32602, 'Invalid params')
    if metodo == 'initialize':
        pedido = params.get('protocolVersion')
        resultado = {
            'protocolVersion': pedido if pedido in PROTOCOLOS else PROTOCOLOS[-1],
            'capabilities': {'tools': {}},
            'serverInfo': {'name': 'chispita', 'version': VERSION},
            'instructions': T('mcp_instrucciones'),
        }
    elif metodo == 'ping':
        resultado = {}
    elif metodo == 'tools/list':
        resultado = {'tools': definiciones()}
    elif metodo == 'tools/call':
        nombre = params.get('name')
        try:
            ok, texto = _llamar(nombre, params.get('arguments') or {})
        except LookupError as e:
            if nombre not in {d['name'] for d in definiciones()}:
                return _error(ident, -32602, f'Unknown tool: {nombre}')
            ok, texto = False, f"[ERROR] {T('mcp_falta')} {e}"
        except Exception as e:      # el servidor nunca debe caerse por un pedido
            ok, texto = False, str(e) if str(e).startswith('[') else f"[ERROR] {type(e).__name__}: {e}"
        resultado = {'content': [{'type': 'text', 'text': acciones.recortar(texto)}],
                     'isError': not ok}
    else:
        return _error(ident, -32601, f'Method not found: {metodo}')
    return {'jsonrpc': '2.0', 'id': ident, 'result': resultado}


def main():
    for linea in iter(_ENTRADA.readline, b''):
        if not linea.strip():
            continue
        try:
            msg = json.loads(linea.decode('utf-8'))
        except (ValueError, RecursionError):
            resp = _error(None, -32700, 'Parse error')
        else:
            resp = responder(msg)
        if resp is not None:
            # Un nombre de archivo con letras rotas no tiene que voltear el servidor.
            _SALIDA.write(json.dumps(resp, ensure_ascii=False).encode('utf-8', 'backslashreplace') + b'\n')
            _SALIDA.flush()


if __name__ == '__main__':
    main()
