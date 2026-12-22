# Identidad compartida

Chispita y su herramienta hermana, Mudanza, se ven como programas de la misma familia. La familia son dos archivos sin dependencias que se copian iguales a las dos: `identidad.py` (colores, letra, estilos y piezas de ventana) e `iconos.py` (íconos y marcas). Solo cambian el acento y la marca.

![La marca y los íconos de Chispita](capturas/iconos.png)

## La idea

Las dos llevan algo de un lado a otro y lo muestran igual.

- **El traslado, arriba:** "De la IA" a la izquierda, "A tu proyecto" a la derecha y en el medio un círculo que dice para qué lado va la cosa y cómo salió.
- **El hilo, abajo:** una línea fina con un nodo por cada cosa hecha, que se va marcando.

## Reglas

1. Se lee antes de ser lindo: 4,5:1 de contraste como mínimo en texto y 3:1 en íconos y contornos.
2. El acento tiene pocos usos: la marca, el botón principal, el foco, lo elegido y lo que está en marcha. Lo demás es neutro.
3. Verde, marrón anaranjado y rojo son solo para resultados.
4. Un solo botón principal por ventana.
5. Un ícono, un significado. Para otra cosa se dibuja otro.
6. Un botón que es solo un ícono siempre explica qué hace al pasar el mouse.
7. Nada parpadea ni cambia de tamaño. "Copiar resultado" se marca con el borde quieto.
8. Nada de brillos, chispas sueltas ni degradés.

## La marca

Una llama con dos renglones adentro: la chispa que empieza el fuego de una idea, y lo que escribió la IA. Está en la cabecera, en la ventana de idioma, en la ayuda y en la barra de tareas.

Para un acceso directo: `python iconos.py --ico chispita chispita.ico`.

## Colores

| Uso | Color |
|---|---|
| Fondo de la ventana | `#F3F4F6` |
| Tarjetas y campos | `#FFFFFF` |
| Texto pegado, adentro de una tarjeta | `#F7F8FA` |
| Contorno de tarjetas y el hilo | `#DFE2E7` |
| Contorno de campos y botones | `#CDD2D9` |
| Texto / secundario / apagado | `#1B1E23` / `#59616D` / `#6B727D` |
| Salida, órdenes y código | `#333942` |
| Terminó bien / aviso / problema | `#1A7F4B` / `#B45309` / `#C62F2B` |
| **Chispita:** marca / botón principal / líneas, íconos y foco / fondo de lo elegido | `#D56F00` / `#FFA62B` / `#9A5200` / `#FFEFDA` |
| Mudanza: marca / botón principal, líneas y foco / fondo de lo elegido | `#3A6BDD` / `#2159C9` / `#E7EEFB` |

## Contraste medido

| Par | Contraste | Mínimo |
|---|---:|---:|
| Texto sobre ventana / tarjeta | 15,19 / 16,71 | 4,5 |
| Texto secundario sobre ventana / tarjeta | 5,69 / 6,26 | 4,5 |
| Salida / texto pegado | 11,64 / 10,95 | 4,5 |
| Texto sobre el botón principal de Chispita | 8,77 | 4,5 |
| Bien, aviso y problema, en el peor caso | 4,56 | 4,5 |
| Foco contra la tarjeta | 5,86 | 3 |
| Base de los campos | 3,63 | 3 |
| Marca sobre ventana / barra de tareas clara / oscura | 3,13 / 3,04 / 4,74 | 3 |

`python identidad.py` los vuelve a medir todos y falla si alguno no llega. También lo controlan las pruebas.

## Letra

Segoe UI; si no está, Inter, Noto Sans o DejaVu Sans. Comandos y salida en Cascadia Mono, Consolas o DejaVu Sans Mono. Titulares en 20, nombre del programa en 16, cuerpo en 14, aclaraciones y salida en 13. Son píxeles al 100%: todo se agranda con la escala de la pantalla.

## Íconos

Cuadro de 24, trazo de 2 y puntas redondeadas. Tienen hasta tres tonos: la cosa, lo que se hace con ella (en el acento) y un relleno suave. `python iconos.py --svg CARPETA` los exporta y `python iconos.py --medir` comprueba que el trazo salga parejo en cada escala.

## Ver todas las pantallas

`python tools/capturas.py CARPETA` abre Chispita con datos inventados y guarda una captura de cada una. GitHub hace lo mismo en Windows, al 100% y al 150%, con cada cambio que se propone.
