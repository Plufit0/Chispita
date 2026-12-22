# Guía para llevar la identidad nueva a Chispita (2026-12-22)

Chispita pasa de la ventana oscura con ámbar a una clara, con diálogos y menú propios. Cambia cómo se ve; no sale ni cambia ninguna función. Los grupos y el orden del menú, las teclas y los textos son los mismos, salvo lo que se lista abajo. Solo usa Tkinter y la biblioteca estándar.

Los nombres entre comillas invertidas que empiezan con un número son las capturas de `capturas/`, al 200 %. Las rutas y los nombres que se ven en ellas son inventados.

## Qué hay en esta carpeta

`aplicar/` tiene los archivos listos, en la misma ubicación que en Chispita: `gui.py`, `identidad.py`, `iconos.py`, `chispita_core/i18n.py` y dos pruebas. Parten de la rama `claude/charming-hypatia-g4qqwd` en el commit 17cc340, no de `main`. `marca/` tiene la marca en `.ico` (16 a 256), SVG y PNG. `iconos/` tiene los 32 íconos que usa Chispita en SVG, para documentación o para la página del repo; el programa no los necesita, porque los dibuja `iconos.py`. `arreglos/boton_copiar.patch` arregla solo el botón "Copiar resultado" sobre esa misma rama: sirve si se quiere publicar ese arreglo antes que la ventana nueva. Con `aplicar/` no hace falta, porque ya lo incluye.

Todo se probó en Linux; al final está lo que falta mirar en Windows. No hay datos personales ni rutas reales en ningún archivo.

## La idea, en tres reglas

1. Arriba, el traslado: "De…" a la izquierda, "A…" a la derecha y en el medio un círculo, el paso, que dice para qué lado va la cosa y cómo salió.
2. Abajo, el hilo: una línea fina con un nodo por cada cosa hecha. El mismo nodo sirve para la salida, el historial, los requerimientos y la ayuda.
3. El naranja tiene pocos usos: la marca, el botón principal, el foco, lo elegido y lo que está en marcha. Lo demás es neutro. Verde, marrón anaranjado y rojo son solo para resultados.

La marca es una llama con dos renglones adentro: la chispa que empieza el fuego de una idea, y lo que escribió la IA. Comparte el ancho, la base y la esquina cortada con la de la otra herramienta. Está dibujada en `iconos.py` y se pide con `tema.marca("chispita", lado)`. Aparece en la cabecera, en la ventana de idioma, en la ayuda y en la barra de tareas. No lleva brillos, chispas sueltas ni degradé.

## Orden de aplicación

1. Copiar tal cual, de `aplicar/`, `identidad.py` (reemplaza al anterior) e `iconos.py` (nuevo), los dos al lado de `gui.py`. No se editan: son los mismos archivos en las dos herramientas hermanas. `python identidad.py` mide los contrastes y tiene que terminar sin errores.
2. Textos: sumar las claves nuevas a `chispita_core/i18n.py` y sacar las cuatro que ya no se usan (están al final).
3. Reemplazar `gui.py`. Si la versión pública cambió desde entonces, pasar las funciones de a una, en este orden: `__init__` y `setup_window`, `create_widgets` con `_estado` y `log_output`, `_avisar` y `_pedir_texto`, `show_menu` y `_recientes`, y después cada diálogo. El `identidad.py` nuevo no anda con el `gui.py` anterior: los dos van en el mismo cambio.
4. Pruebas: reemplazar `pruebas/test_identidad_e_idiomas.py` y sumar `pruebas/test_pantallas.py`. Con las que ya estaban son 404 y tardan unos 15 segundos; sin pantalla, las de ventana se saltean.
5. Documentos: `docs/IDENTIDAD.md`, la línea "Ventana oscura con ámbar" de las novedades y las capturas de `docs/capturas/` describen la versión anterior. Sirven de reemplazo `04_termino_bien`, `19_ingles` y `24_bajar_repo`. Para el README, `marca/chispita_256.png`.

## Ventana principal

Armado (`02_vacia`, `40_ventana_minima`). Lo hace `create_widgets`. La cabecera sale de `tema.cabecera("chispita", …)`, con la marca, el nombre y la frase de siempre; a la derecha van el cambio de idioma (`Suelto.TButton`) y la ayuda (`Icono.Suelto.TButton`, con `tema.pista`). Debajo está `tema.traslado`: a la izquierda, los comandos dentro de `tema.hundido`; a la derecha, el proyecto. Proyecto estaba arriba de los comandos y ahora queda al costado. Elegir carpeta y Abrir la carpeta eran botones de ícono solo y ahora llevan su texto, junto a Bajar repo, con el estilo `Renglon.TButton`. Los cuatro botones del medio conservan su orden: Pegar y ejecutar (`Principal.TButton`), Copiar resultado, Guardar resultado y Menú. La salida va en `tema.resultado`. La barra de estado de abajo desaparece: esa frase pasa al renglón de "Salida", a la derecha. El tamaño mínimo sigue en 820 × 600.

Cuadro de comandos (`02_vacia`, `04_termino_bien`). Es un `Text` normal, con deshacer, vestido por `tema.planilla`. `_ordenes` dice qué renglones empiezan una orden y esos llevan número; los números viven en una columna aparte, así que no se copian ni se ejecutan. Vacío muestra una ayuda, que maneja `_vacio` y que se va al escribir o pegar.

Estados (`03_ejecutando`, `04_termino_bien`, `05_con_problemas`, `06_export_listo`, `07_export_copiado`). `_estado` recibe lo mismo que antes y lo reparte: el paso cambia de dibujo y el texto de la derecha aparece solo si agrega algo. "Listo" y "Terminó bien" ya no se escriben, porque lo dice el paso. Mientras ejecuta, el paso gira; el reloj es de `ident.Giro` y se detiene solo. Copiar resultado no cambia de tamaño ni parpadea: con un resultado nuevo pasa al estilo `Destacado.TButton` y al copiarlo vuelve al común. Conviene no tocar eso, porque fue un pedido expreso.

Salida (`04_termino_bien`, `05_con_problemas`). `log_output` escribe cada línea entera y le pone un nodo según su prefijo: tilde, aviso o cruz. Hay una excepción: "[OK] Proceso completado." se imprime aunque algo haya fallado, y en ese caso va sin tilde. El texto no cambia. Para saberlo usa `_hubo_problema`, que se pone en falso al empezar cada corrida.

Exportaciones y búsqueda (`12_pedir_ruta`, `30_vistazo`, `31_mapa`, `33_buscar_resultado`). `_mandar` sigue armando el comando y ejecutándolo; el paso muestra la flecha hacia la izquierda, porque lo que sale va para la IA. En `12_pedir_ruta` ya no se escribe la ruta, desde antes de este cambio: se elige con la ventana de carpetas del sistema, y la captura muestra lo que sigue después.

Conectar con Claude Code (`29_conectar_claude`) y repo bajado (`28_repo_bajado`). `copy_claude_command` y el final de `download_repo_ui` solo escriben en la salida, así que no necesitan nada propio.

Inglés (`19_ingles`, `39_menu_ingles`). `toggle_language` y `update_ui_text` vuelven a poner todos los textos, incluidos los titulares del traslado.

## Menú y recientes

Menú (`08_menu`, `39_menu_ingles`). `show_menu` arma cuatro grupos de `ident.Opcion(texto, orden, ícono)` y los pasa a `tema.menu`. Son las mismas 15 entradas en el mismo orden, ahora con ícono, y una `Opcion` sin orden como título del tercer grupo. Reemplaza a `tk.Menu` porque en Windows no se puede vestir. Se comporta como uno del sistema: flechas que dan la vuelta, Inicio, Fin, Enter, espacio y Escape; se cierra con un clic afuera, con otro clic en el botón o al pasar a otro programa, y devuelve el teclado a donde estaba. Abre hacia arriba del botón, o hacia abajo si no hay lugar; en una pantalla chica primero se aprieta y después se desplaza. En macOS queda el menú del sistema, con los mismos íconos.

Proyectos recientes (`09_recientes`). El campo sigue siendo un `Combobox` en el que se puede escribir. `_recientes` ataja el clic en la flecha y la tecla Abajo, y muestra con `tema.menu` el nombre de cada carpeta y su ruta en gris. Elegir una dispara `<<ComboboxSelected>>`, como antes. Un clic sobre el texto es para escribir y no abre nada.

## Diálogos

Todos salen de `tema.dialogo(titulo, ancho)`: arriba, en blanco, `d.cuerpo`; abajo, en gris claro, los botones que agrega `d.boton(texto, orden, principal=True)`, con el principal en naranja. `d.abrir(foco)` lo centra sobre la ventana y espera. Enter hace lo del botón principal; Escape y la cruz lo cierran, salvo que `d.puede_cerrar` diga que no. Ya no se usan `messagebox` ni ventanas `Toplevel` sueltas en `gui.py`, y hay una prueba que lo cuida.

Idioma (`01_idioma`). `_elegir_idioma_inicial`. Marca grande y dos botones iguales, porque ninguno es el recomendado. Corrige un error: la primera vez, la ventana de idioma se declaraba hija de la principal, que estaba oculta, y podía no aparecer nunca. `Dialogo` ya no lo hace si la ventana madre está oculta.

Avisos (`17_error_sin_proyecto`, `18_aviso_ruta`, `35_sin_comandos`, `36_falta_guia`, `34_rama_invalida`). `_avisar(clave, cual, titulo, padre)` llama a `tema.avisar`. El nodo de la izquierda dice qué tipo de aviso es: "!" para algo a tener en cuenta, cruz para algo que no se puede hacer.

Comando repetido (`16_comando_repetido`). `start_execution_thread` usa `tema.preguntar`, que devuelve verdadero o falso. Sí y No van en el orden de Windows, y Escape es No. Ahora salen en el idioma del programa, no en el del sistema.

Ayuda (`15_ayuda`). `show_help`. Es el mismo texto, con la marca del programa. Los renglones que empiezan con "1.", "2." y "3." se dibujan solos como pasos del hilo.

Pedir un dato (`13_mensaje_commit`, `14_nombre_rama`, `32_buscar`). `_pedir_texto(titulo, mensaje, padre)`, con `tema.campo`. Devuelve `None` si se cancela o queda vacío, igual que antes.

Elegir carpeta del proyecto (`10_elegir_carpeta`). `_dialogo_carpeta(proyecto)`, en lugar de una clase adentro de una función. Es un `Treeview` con el estilo `Carpetas.Treeview`, carpetas dibujadas y puntas propias. Sigue el doble clic, y devuelve `"res://…"` o `None`.

Historial de versiones (`11_historial_git`, `37_historial_vacio`). `_dialogo_historial(proyecto)`. La tabla de cuatro columnas pasa a ser el hilo: un nodo por versión, el mensaje en firme y, abajo, rama, fecha y código en gris. Usa `tema.planilla` con `.elegible()` y `.filas()`; se elige con clic o con flechas. "Viajar a este Commit" está apagado hasta elegir una versión; antes estaba prendido y no hacía nada. Si no hay versiones, lo dice. De paso corrige un error: la tabla convertía en número los códigos hechos solo de cifras y perdía los ceros de adelante.

Requerimientos (`20_requerimientos`, `21_requerimientos_instalando`, `22_requerimientos_mal`, `23_requerimientos_ok`, `41_requerimientos_varios`). `_dialogo_requerimientos`. El nodo grande es `ident.Giro` y la lista es `ident.Hilo`: cada paquete pasa de espera a tilde o cruz. El trabajo de fondo no cambió, y al terminar bien se cierra solo después de 1,4 segundos.

Bajar repo (`24_bajar_repo`, `25_bajar_repo_bajando`, `26_bajar_repo_mal`, `27_bajar_repo_falta`, `38_bajar_repo_ingles`). `download_repo_ui`. Es otro traslado, de un repo a tu PC, con `tema.traslado(…, suelto=True)`, dos `tema.campo` y `tema.interruptor` para las versiones anteriores. El paso gira mientras baja y muestra la cruz si falla, con el motivo en rojo y los campos prendidos para corregir. A mitad de una descarga no se cierra, igual que antes.

Elegir carpeta en la ventana principal, elegir dónde guardar un repo y las tres opciones de ordenar la PC siguen usando la ventana de carpetas de Windows.

## Textos nuevos

| Clave | Español | Inglés |
|---|---|---|
| `from_word` | De | From |
| `from_ai` | la IA | the AI |
| `to_word` | A | To |
| `to_project` | tu proyecto | your project |
| `commands_empty` | Copiá la respuesta de la IA y tocá "Pegar y ejecutar". | Copy the AI's answer and click "Paste and run". |
| `status_copied` | Resultado copiado: ya lo podés pegar | Result copied: ready to paste |
| `btn_yes` | Sí | Yes |
| `btn_no` | No | No |
| `git_history_empty` | Este proyecto todavía no tiene versiones guardadas. | This project has no saved versions yet. |
| `repo_from` | un repo | a repo |
| `repo_to` | tu PC | your PC |

Salen `git_col_hash`, `git_col_refs`, `git_col_msg` y `git_col_date`, porque el historial ya no tiene columnas. Ningún otro texto cambió.

## Qué probar en Windows

Todo se probó en Linux. En Windows falta ver:

1. Primer arranque: borrar o apartar `gui_config.json` y abrir. Tiene que aparecer la ventana de idioma, y después la principal.
2. Menú: abrirlo con clic y con espacio; cerrarlo con Escape, con un clic en la ventana, con un clic en otro programa y con Alt+Tab. Después de cerrarlo, el teclado tiene que seguir en Chispita.
3. Menú con dos pantallas y con la ventana pegada a un borde: tiene que quedar entero en la misma pantalla.
4. Esquinas del menú y de los recientes: redondeadas y con sombra en Windows 11, rectas en Windows 10.
5. Escala al 100, 125 y 150 %: textos sin cortar e íconos nítidos.
6. Recientes: clic en la flecha, flecha Abajo, y escribir una ruta a mano y dar Enter.
7. Diálogos: Enter, Escape y Tab, y que el sonido de los avisos no moleste.
8. Ícono de la ventana y de la barra de tareas: la ventana pasa la marca en cinco tamaños (64 a 16) y Windows elige. Para un acceso directo, `marca/chispita.ico`.
9. Arranque: acá la ventana se arma y se dibuja en 0,4 segundos; el menú abre en 0,12.
