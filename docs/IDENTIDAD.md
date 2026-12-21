# Identidad compartida

Chispita y su herramienta hermana, Mudanza, se ven como programas de la misma familia. El código de esa familia es `identidad.py`: un solo archivo, sin dependencias, que se copia igual a las dos. Solo cambian el acento y la marca.

![Íconos](capturas/iconos.png)

## Reglas

1. Se lee antes de ser lindo: 4,5:1 de contraste como mínimo en texto y 3:1 en íconos y contornos.
2. Un ícono, un significado. Para otra cosa se dibuja otro.
3. Un solo botón principal por ventana.
4. Un botón que es solo un ícono siempre explica qué hace al pasar el mouse.
5. Nada de estilo caramelo, chispitas, confeti ni brillos, aunque se llame Chispita. Tampoco parpadeos.

## Colores

| Uso | Color |
|---|---|
| Fondo de la ventana y de los campos | `#16181D` |
| Paneles y cabecera | `#20232B` |
| Texto | `#E8EAF0` |
| Texto secundario | `#9AA0AE` |
| Botón secundario y su contorno | `#2A2E38`, `#454B58` |
| Contorno de los campos | `#737B8E` |
| Control apagado | `#808696` |
| Terminó bien | `#4CD38A` |
| Problema | `#FF7A7A` |
| **Acento de Chispita** | **`#FFB547`** |
| Acento de Mudanza | `#4FA3FF` |

El acento va en la marca, la raya de la cabecera, el botón principal, el foco, lo elegido y el contorno del botón que tiene el resultado esperado. No se usa para avisos.

## Contraste medido

| Par | Contraste | Mínimo |
|---|---:|---:|
| Texto sobre fondo / panel | 14,76 / 13,06 | 4,5 |
| Texto secundario sobre fondo / panel | 6,78 / 5,99 | 4,5 |
| Texto sobre botón secundario | 11,29 | 4,5 |
| Texto oscuro sobre el botón ámbar | 10,11 | 4,5 |
| Verde / rojo en la salida | 8,22 / 6,22 | 4,5 |
| Ícono ámbar sobre fondo / panel | 10,11 / 8,94 | 3 |
| Ícono elegido sobre su relleno | 5,44 | 3 |
| Control apagado | 4,32 | 3 |
| Contorno de campo | 3,71 | 3 |

`python identidad.py` los vuelve a medir y falla si alguno no llega. También lo controlan las pruebas.

## Tipografía

Segoe UI; si no está, Inter, Noto Sans o DejaVu Sans. Nombre del programa en 15 negrita, cuerpo en 10, aclaraciones en 9. Comandos y salida en Cascadia Mono, Consolas o DejaVu Sans Mono, en 10.

## Íconos

- Cuadro de 24, trazo de 2, puntas y uniones redondeadas, sin relleno.
- **Elegido:** baldosa de esquinas de 8, rellena con 22% de acento, y contorno interior de 1 píxel.
- La marca del programa es la única baldosa llena de acento. La de Chispita es una consola (`>_`): ejecuta órdenes escritas.
- `python identidad.py --svg CARPETA` los exporta en SVG.

## Armado de la ventana

De arriba abajo: cabecera con marca, nombre, una frase y botones a la derecha; raya de acento; tarjetas de esquinas de 8, con margen de 16 y 12 entre ellas; salida en su tarjeta; barra de estado con ícono y frase. Todo se agranda según la escala de la pantalla.
