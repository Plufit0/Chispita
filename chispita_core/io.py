import os
import re
import subprocess
import shutil

from chispita_core.utils import borrar_carpeta, correr, es_intocable

# Configuración de extensiones válidas para exportar
EXTENSIONES_VALIDAS = [
    '.py', '.js', '.ts', '.gd', '.c', '.cpp', '.h', '.hpp', '.java', '.rs', '.go',
    '.json', '.xml', '.yaml', '.yml', '.toml', '.cfg', '.ini', '.env',
    '.html', '.css', '.md', '.txt', '.rst',
    '.tscn', '.tres', '.godot', '.import',
    '.csv', '.sql', '.graphql', '.shader',
    '.bat', '.sh', '.cmd'
]
ARCHIVOS_ESPECIALES = ['project.godot', 'Makefile', 'Dockerfile', '.gitignore', 'requirements.txt']

def limpiar_ruta(ruta):
    """Normaliza rutas de Godot (res://) a rutas de sistema."""
    if not ruta: return "."
    return ruta.replace("res://", "").replace("\\", "/")

def crear_archivo(ruta, contenido):
    from chispita_core.i18n import translator
    try:
        ruta_limpia = limpiar_ruta(ruta)
        # Se convierte antes de abrir: si el texto no se puede guardar, lo que había sigue ahí.
        datos = contenido.encode('utf-8')
        directorio = os.path.dirname(ruta_limpia)
        if directorio:
            os.makedirs(directorio, exist_ok=True)
        
        with open(ruta_limpia, 'wb') as f:
            f.write(datos)
        return True
    except Exception as e:
        print(f"{translator.get('io_err_create')} {ruta}: {e}")
        return False

def eliminar_archivo(ruta):
    from chispita_core.i18n import translator
    try:
        ruta_limpia = limpiar_ruta(ruta)
        if not os.path.exists(ruta_limpia):
            print(f"{translator.get('io_warn_del_no_exist')} {ruta_limpia}")
            return False
        if es_intocable(ruta_limpia):
            print(f"{translator.get('io_err_del')} {ruta}: {translator.get('ops_d_intocable')}")
            return False
        
        if os.path.isfile(ruta_limpia) or os.path.islink(ruta_limpia):
            os.remove(ruta_limpia)
        elif os.path.isdir(ruta_limpia):
            borrar_carpeta(ruta_limpia)
            
        return True
    except Exception as e:
        print(f"{translator.get('io_err_del')} {ruta}: {e}")
        return False

def leer_crudo(ruta):
    """El texto tal cual está en el disco, con sus saltos de línea."""
    with open(ruta, 'r', encoding='utf-8', newline='') as f:
        return f.read()


def reemplazar_texto(crudo, viejo, nuevo):
    """
    Cambia la primera aparición de 'viejo' y nada más: el resto del archivo queda
    igual byte por byte. '\\n' y '\\r\\n' valen lo mismo al buscar, y lo nuevo se
    escribe con el salto que usa el archivo. Devuelve None si no está.
    """
    viejo, nuevo = viejo.replace('\r\n', '\n'), nuevo.replace('\r\n', '\n')
    m = re.search(re.escape(viejo).replace('\\\n', '\r?\n'), crudo)
    if not m:
        return None
    if '\r\n' in m.group() or ('\n' not in m.group() and '\r\n' in crudo):
        nuevo = nuevo.replace('\n', '\r\n')
    return crudo[:m.start()] + nuevo + crudo[m.end():]


def _mas_parecida(buscada, lineas, minimo=0.75):
    """Lo mismo que difflib.get_close_matches(buscada, lineas, n=1), pero cada parecida que encuentra sube la vara de
    las que siguen: en un archivo largo se comparan a fondo muchas menos."""
    from difflib import SequenceMatcher
    s, mejor = SequenceMatcher(), None
    s.set_seq2(buscada)
    for linea in lineas:
        s.set_seq1(linea)
        if s.real_quick_ratio() >= minimo and s.quick_ratio() >= minimo:
            parecido = s.ratio()
            if parecido >= minimo and (mejor is None or (parecido, linea) > mejor):
                mejor, minimo = (parecido, linea), parecido
    return mejor and mejor[1]


def fragmento_parecido(contenido, buscado, max_lineas=20):
    """
    Cuando el bloque OLD no coincide, muestra lo que el archivo tiene DE VERDAD
    en ese lugar. Así la IA corrige el bloque sin volver a pedir todo el archivo.
    """
    reales = contenido.replace('\r\n', '\n').rstrip('\n').split('\n')
    limpias = [l.strip() for l in reales]
    pedidas = [l.strip() for l in buscado.split('\n') if l.strip()]
    if not pedidas:
        return ''
    puntaje, distintas = {}, set(limpias)
    for i, p in enumerate(pedidas[:40]):
        exactas = [j for j, l in enumerate(limpias) if l == p] if len(p) > 3 else []
        if not exactas and i < 5 and len(limpias) < 20000:
            cerca = _mas_parecida(p, distintas)
            exactas = [limpias.index(cerca)] if cerca is not None else []
        for j in exactas:
            puntaje[max(0, j - i)] = puntaje.get(max(0, j - i), 0) + 1
    if not puntaje:
        return ''
    inicio = max(puntaje, key=lambda k: (puntaje[k], -k))
    largo = min(buscado.count('\n') + 1 + 2, max_lineas)
    fin = min(len(reales), inicio + largo)
    return f"{inicio + 1}-{fin}:\n" + '\n'.join(reales[inicio:fin])


def replace_block(ruta, contenido_old, contenido_new):
    from chispita_core.i18n import translator
    try:
        ruta_limpia = limpiar_ruta(ruta)
        if not os.path.exists(ruta_limpia):
            print(f"{translator.get('io_err_replace_no_exist')} {ruta_limpia}")
            return False
        
        contenido_original = leer_crudo(ruta_limpia)
        contenido_modificado = reemplazar_texto(contenido_original, contenido_old, contenido_new)
        
        if contenido_modificado is None:
            print(f"{translator.get('io_warn_old_not_found')} {ruta_limpia}.")
            parecido = fragmento_parecido(contenido_original, contenido_old)
            if parecido:
                print(f"{translator.get('io_diag_similar')} {parecido}")
            else:
                print(translator.get('io_diag_nada'))
            return False
        
        datos = contenido_modificado.encode('utf-8')
        with open(ruta_limpia, 'wb') as f:
            f.write(datos)
        return True
    except Exception as e:
        print(f"{translator.get('io_err_replace')} {e}")
        return False

def leer_archivo_seguro(ruta):
    """Intenta leer un archivo manejando errores de encoding."""
    try:
        with open(ruta, 'r', encoding='utf-8') as f:
            return f.read()
    except UnicodeDecodeError:
        return "[OMITIDO: Archivo binario o codificación no soportada]"
    except Exception as e:
        return f"[ERROR LEER: {e}]"

def export_file(ruta_archivo):
    from chispita_core.i18n import translator
    from chispita_core.herramientas import leer, separar_rango
    ruta_limpia = limpiar_ruta(ruta_archivo)
    if not os.path.exists(ruta_limpia):
        # "ops.py:10-40" pide solo esas líneas (los números salen de EXPORT_MAP/SEARCH)
        archivo, desde, _ = separar_rango(ruta_limpia)
        if desde and os.path.isfile(archivo):
            return leer([ruta_limpia])
        return f"{translator.get('io_err_export_no_exist')} '{ruta_limpia}'"
    
    contenido = leer_archivo_seguro(ruta_limpia)
    return f"--- FILE: {ruta_limpia} ---\n{contenido}"

def generar_arbol(ruta_base, solo_carpetas=False):
    """Genera una representación en texto del árbol de directorios estilo 'tree'."""
    ruta_limpia = limpiar_ruta(ruta_base)
    if not os.path.exists(ruta_limpia):
        return f"[ERROR] Árbol: '{ruta_limpia}' no existe."
        
    IGNORAR_CARPETAS = {'.git', '.godot', '__pycache__', 'venv', 'node_modules', 'exports'}
    
    lineas = [f"Directorio: {os.path.abspath(ruta_limpia)}"]
    
    def construir_rama(ruta_actual, prefijo=""):
        try:
            entradas = os.listdir(ruta_actual)
        except PermissionError:
            return
            
        directorios = []
        archivos = []
        
        for e in entradas:
            ruta_e = os.path.join(ruta_actual, e)
            if os.path.isdir(ruta_e):
                if e not in IGNORAR_CARPETAS:
                    directorios.append(e)
            else:
                if not solo_carpetas:
                    archivos.append(e)
                    
        directorios.sort()
        archivos.sort()
        elementos = directorios + archivos
        total_elementos = len(elementos)
        
        for i, nombre in enumerate(elementos):
            es_ultimo = (i == total_elementos - 1)
            conector = "└── " if es_ultimo else "├── "
            nuevo_prefijo = prefijo + ("    " if es_ultimo else "│   ")
            
            es_directorio = nombre in directorios
            if es_directorio:
                lineas.append(f"{prefijo}{conector}[DIR] {nombre}")
                construir_rama(os.path.join(ruta_actual, nombre), nuevo_prefijo)
            else:
                lineas.append(f"{prefijo}{conector}{nombre}")
                
    construir_rama(ruta_limpia)
    return "\n".join(lineas)

def export_folder(ruta_carpeta):
    from chispita_core.i18n import translator
    ruta_limpia = limpiar_ruta(ruta_carpeta)
    if not os.path.exists(ruta_limpia):
        return f"{translator.get('io_err_export_no_exist')} '{ruta_limpia}'"
    
    resultado = []
    for root, dirs, files in os.walk(ruta_limpia):
        if '.godot' in dirs: dirs.remove('.godot')
        if '__pycache__' in dirs: dirs.remove('__pycache__')
        
        for archivo in files:
            if archivo in ARCHIVOS_ESPECIALES or any(archivo.endswith(ext) for ext in EXTENSIONES_VALIDAS):
                ruta_completa = os.path.join(root, archivo)
                ruta_norm = ruta_completa.replace('\\', '/')
                contenido = leer_archivo_seguro(ruta_completa)
                resultado.append(f"--- FILE: {ruta_norm} ---\n{contenido}")
    
    return "\n\n".join(resultado) if resultado else f"{translator.get('io_warn_empty_folder')} {ruta_limpia}"

def export_all(ruta_base="."):
    from chispita_core.i18n import translator
    ruta_limpia = limpiar_ruta(ruta_base)
    if not os.path.exists(ruta_limpia):
        return f"{translator.get('io_err_export_no_exist')} '{ruta_limpia}'"
    
    resultado = []
    print(f"{translator.get('io_debug_export_all')} {ruta_limpia}")
    
    for root, dirs, files in os.walk(ruta_limpia):
        dirs[:] = [d for d in dirs if d not in ['.godot', '.git', '__pycache__', 'exports', 'venv', 'node_modules']]
        
        for archivo in files:
            if archivo in ARCHIVOS_ESPECIALES or any(archivo.endswith(ext) for ext in EXTENSIONES_VALIDAS):
                ruta_completa = os.path.join(root, archivo)
                ruta_norm = ruta_completa.replace('\\', '/')
                contenido = leer_archivo_seguro(ruta_completa)
                resultado.append(f"--- FILE: {ruta_norm} ---\n{contenido}")
    
    return "\n\n".join(resultado) if resultado else translator.get('io_warn_proj_empty')

def run_git_commit(mensaje, silencioso=False, cwd=None):
    """Ejecuta git add . y git commit -m 'mensaje' en 'cwd' (si no, en la carpeta actual)."""
    from chispita_core.i18n import translator
    if not mensaje: mensaje = "Auto-commit Chispita"
    
    if not shutil.which("git"):
        if not silencioso: print(translator.get('io_git_no_git'))
        return
        
    if not silencioso: print(translator.get('io_git_verify'))
    try:
        if not os.path.exists(os.path.join(cwd or ".", ".git")):
            if not silencioso: print(translator.get('io_git_init'))
            correr(["git", "init"], cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            
        correr(["git", "add", "."], cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except Exception as e:
        if not silencioso: print(f"{translator.get('io_git_fail_init')} {e}")
        return

    if not silencioso: print(f"{translator.get('io_git_commit_exec')} '{mensaje}'")
    try:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        
        correr(["git", "commit", "-m", mensaje], cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        if not silencioso: print(translator.get('io_git_commit_ok'))
    except subprocess.CalledProcessError as e:
        err = e.stderr.decode('utf-8', errors='replace') if e.stderr else ""
        if "nothing to commit" in err or "nada para hacer commit" in err.lower() or "nothing added to commit" in err:
            if not silencioso: print(translator.get('io_git_nothing'))
        else:
            if not silencioso: print(f"{translator.get('io_git_fail_commit')} {err}")
    except Exception as e:
        if not silencioso: print(f"{translator.get('io_git_exc_commit')} {e}")

def get_git_history(cwd):
    """Devuelve una lista de diccionarios con el historial de git."""
    if not shutil.which("git") or not os.path.exists(os.path.join(cwd, ".git")):
        return []
    try:
        # %h: hash corto, %D: referencias (ramas/tags), %s: mensaje, %ad: fecha
        res = correr(
            ["git", "log", "--all", "--date=short", "--format=%h|%D|%s|%ad"],
            cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8'
        )
        history = []
        for line in res.stdout.strip().split('\n'):
            if not line: continue
            parts = line.split('|', 3)
            if len(parts) == 4:
                history.append({
                    "hash": parts[0].strip(),
                    "refs": parts[1].strip(),
                    "msg": parts[2].strip(),
                    "date": parts[3].strip()
                })
        return history
    except Exception:
        return []

def is_git_clean(cwd):
    """Comprueba si el directorio de trabajo está limpio."""
    try:
        res = correr(["git", "status", "--porcelain"], cwd=cwd, stdout=subprocess.PIPE, text=True, encoding='utf-8')
        return len(res.stdout.strip()) == 0
    except:
        return True

def get_current_branch(cwd):
    try:
        res = correr(["git", "branch", "--show-current"], cwd=cwd, stdout=subprocess.PIPE, text=True, encoding='utf-8')
        return res.stdout.strip()
    except:
        return ""

def checkout_commit_as_branch(cwd, commit_hash, branch_name):
    """Crea una nueva rama desde un commit y cambia a ella."""
    try:
        correr(["git", "checkout", "-b", branch_name, commit_hash], cwd=cwd, check=True, stderr=subprocess.PIPE)
        return True, ""
    except subprocess.CalledProcessError as e:
        return False, e.stderr.decode('utf-8', errors='replace') if e.stderr else "Error desconocido"

def checkout_main_branch(cwd):
    """Vuelve a la rama main o master."""
    try:
        for branch in ["main", "master"]:
            res = correr(["git", "rev-parse", "--verify", branch], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if res.returncode == 0:
                correr(["git", "checkout", branch], cwd=cwd, check=True, stderr=subprocess.PIPE)
                return True, ""
        return False, "No se encontró rama main ni master."
    except subprocess.CalledProcessError as e:
        return False, e.stderr.decode('utf-8', errors='replace') if e.stderr else "Error al cambiar de rama."