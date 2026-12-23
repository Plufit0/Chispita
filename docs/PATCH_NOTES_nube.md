# Novedades de Chispita 2.2

**Ya no dice que salió bien si no hizo lo que pediste**
- Si la IA manda un archivo por la mitad ("# ...", "aquí va el código existente"), frena. Antes borraba el resto y decía "completado".
- Si la IA pide "borrá solo los .tmp" con el comando equivocado, frena. Antes borraba la carpeta entera.
- Si un comando viene mal escrito, lo entiende cuando es claro; si no, frena todo. Antes se lo salteaba y hacía los demás.
- Si a un comando le falta el cierre, el que sigue ya no termina escrito adentro de tu archivo.
- El tilde verde aparece solo cuando el programa terminó y confirmó que los archivos quedaron como se pidió. Si se corta a la mitad, es un error y te ofrece deshacer.
- Si había que mover algo y no se pudo, no borra la carpeta de donde salía, ni cambia el código que contaba con eso.
- Si la IA quiso cuidar archivos ("menos los .pdf") y lo escribió mal, frena. Antes se los llevaba a la papelera.
- Un ensayo mal escrito frena. Antes se hacía de verdad.
- Si la IA nombra un archivo para decir que no lo va a borrar, no lo borra.
- Cambiar "80" ya no rompe un "8080", y cambiar un renglón por varios respeta la sangría.
- Dos Chispita a la vez se esperan: antes una pisaba el cambio de la otra.

**Copiar resultado**
- Anda también con los ensayos, y nunca copia lo de antes ni lo de otro proyecto.
- "Guardar resultado" dice en qué carpeta lo dejó.

**Versiones y deshacer**
- Te cuenta cada vez que guarda una versión sola. No guarda claves ni archivos enormes, y dice cuáles dejó afuera.
- Si le ponés nombre a una versión, el nombre queda siempre. Podés usar espacios y acentos.
- Al volver a la rama principal te dice dónde quedó lo del día.
- "Ir a esta versión" primero te pide el nombre: si te arrepentís, no tocó nada.
- Deshacer guarda una copia de lo que agregaste después, también si el archivo cambió de lugar.
- Si algo no entró en la versión guardada, te lo dice.
- "Deshacer lo último" después de mandar algo a la papelera te avisa. Antes deshacía otra cosa. Si seguís, te aclara que lo que va a deshacer no es lo último.
- Si un archivo estaba abierto y "Deshacer" no pudo, al reintentar queda todo como antes, sin carpetas de más.
- Si cambiaste de versión, no deshace acá lo que se hizo en la otra: te dice a cuál volver.
- Si falla bajar un repo, no borra nada de lo que haya en esa carpeta.
- Si deshacés algo, podés volver a pegarlo sin que pregunte.

**Para usarla**
- El nombre del proyecto se ve siempre, aunque la ruta sea larga, y también en el título de la ventana.
- En inglés, la guía completa para la IA también está en inglés.
- Una lectura larga se puede cancelar.
- Recuerda tus proyectos la abras desde donde la abras, y arranca aunque no pueda escribir en su carpeta.
- Si no puede instalar algo que falta, te dice por qué.

**Nada a medias, y se puede volver atrás**
- Si un cambio de la respuesta no se puede hacer, no se hace ninguno. Antes quedaban algunos sí y otros no.
- Menú > Deshacer lo último, con o sin git. Te muestra qué va a pasar antes de hacerlo, y si después tocaste algo a mano te guarda una copia.
- Lo que escribe la IA no puede salir de la carpeta que elegiste ni meterse en la carpeta interna de git.
- Los archivos viejos de Windows conservan su formato: antes daban error o cambiaban enteros.

**Entiende mejor a los chatbots**
- Se banca marcas de código en el medio, comillas raras, texto corrido, rayas largas y cierres mal escritos.
- Si la IA puso "el resto queda igual" en lugar del código, frena: antes se borraba ese resto.
- Si el texto a cambiar aparece varias veces, avisa. Antes cambiaba el primero, fuera o no.
- Cuando algo falla, "Copiar resultado" deja lista la explicación para pegársela a la IA.
- Si la respuesta no trae comandos, "Copiar resultado" le recuerda a la IA cómo contestar.
- Mirar dos veces lo mismo, o reintentar algo que falló, ya no pregunta por "comando repetido".
- Hay guía corta en inglés: se copia sola si la ventana está en inglés.

**Se ve distinta**
- Ventana clara, con el diseño de Arte e Iconografía y tu llama. Arriba se ve qué va de la IA a tu proyecto, y en el medio cómo salió.
- La salida marca cada paso con un tilde, un aviso o una cruz.
- El botón de copiar ya no parpadea ni cambia de tamaño: se le marca el borde cuando hay algo para copiar.
- Para ordenar la PC ahora elegís la carpeta en vez de escribir la ruta.

**Bajar repo**
- Botón nuevo: pegás el link, elegís dónde guardarlo y listo. Queda elegido como proyecto.
- Sirve con GitHub, GitLab, Bitbucket, Codeberg y otros. Si no tenés git, baja el zip.
- Nunca pisa una carpeta que ya tenga cosas.

**Claude la maneja solo**
- Menú > Conectar con Claude Code. Copiás un comando, lo pegás una vez y no hacés más de intermediario.

**Gasta menos**
- Tenías razón a medias: la versión anterior no ahorraba, esta sí, para explorar. Los números están en el informe.
- La IA ahora puede pedir un vistazo, un mapa del código o una búsqueda, sin que le mandes todo el proyecto.
- Hay una guía corta para pegar en los chats: ocupa seis veces menos que la guía de antes. La completa también se achicó, a la mitad.

**No rompe nada de más**
- Si la IA mandaba "eliminar" sin decir qué, se borraba el proyecto entero. Ahora se niega.
- Un filtro mal escrito mandaba todo a la papelera. Ahora frena y avisa.
- El simulacro no toca nada, lo escriba como lo escriba la IA, y dice lo mismo que va a pasar de verdad.
- Reemplazar un texto cambia solo ese texto, sin tocar el resto del archivo.
- Si la respuesta de la IA vino cortada, te avisa y no hace nada.
- Antes de ir a otra versión, guarda tu proyecto. Antes guardaba la carpeta equivocada.

**Más liviana**
- Ya no junta memoria cuando la usás todo el día. Ctrl+Z en el cuadro de comandos sigue, pero se olvida de los textos muy viejos.
- La ventana no se congela con el historial de git, al volver a la rama principal ni al elegir una carpeta de un proyecto grande.
- Buscar, el primer vistazo y encontrar repetidos tardan menos.

**Ojo**
- La lista de archivos ahora saltea lo que tu proyecto ignora en git.
- Se prueba sola en Windows con cada cambio, incluidos el mouse, el teclado y la pantalla al 150%.
