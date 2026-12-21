import os
import subprocess

# En Windows, evita que parpadee una consola negra por cada comando de git.
SIN_VENTANA = {'creationflags': 0x08000000} if os.name == 'nt' else {}


def correr(args, **kw):
    """
    subprocess.run sin ventana y SIN heredar la entrada estándar: cuando Chispita
    corre como servidor MCP, esa entrada es el canal de mensajes y un proceso hijo
    que la herede puede colgarlo.
    """
    kw.setdefault('stdin', subprocess.DEVNULL)
    return subprocess.run(args, **SIN_VENTANA, **kw)


def unescape_special_sequences(text):
    """Remueve el escape de secuencias especiales para que sean procesables."""
    if text is None:
        return None
    
    # Definimos las etiquetas partidas para evitar que el parser se confunda al leer este archivo
    TAG_OLD = "<<<" + "OLD>>>"
    TAG_NEW = "<<<" + "NEW>>>"
    TAG_END = "<<<" + "END>>>"
    
    # Reemplazamos la versión escapada (\<<<TAG>>>) por la real
    # Nota: Usamos replace simple, asumiendo que el input viene con una sola barra invertida de escape
    text = text.replace("\\" + TAG_OLD, TAG_OLD)
    text = text.replace("\\" + TAG_NEW, TAG_NEW)
    text = text.replace("\\" + TAG_END, TAG_END)
    text = text.replace("\\---", "---")
    
    return text
