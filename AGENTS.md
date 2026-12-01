# Aportar preguntas al catálogo

Crea una rama y añade bancos .txt a la carpeta del curso y la asignatura bajo preguntas/ (preguntas/<curso>/<asignatura>/). Sigue el formato del README. Usa UTF-8. Si vas a corregir una pregunta existente, edítala en su banco.

Antes de añadir una pregunta, busca el enunciado y sus opciones en toda la carpeta preguntas/. Comprueba las respuestas con los materiales originales cuando puedas y explica cómo se llega a la solución. Usa material que tengas permiso para compartir.

Escribe cada explicación (`E:`) para que la entienda cualquiera, en español sencillo y sin dar nada por sabido:

1. Empieza por la opción correcta: di cuál es (`La correcta es la b)`) y por qué, como si se lo contaras a alguien que no sabe del tema.
2. Después, una línea por cada opción incorrecta, con su letra y la palabra «Incorrecta» (`a) Incorrecta. …`), explicando por qué no es la buena: qué dice en realidad, a qué otra cosa corresponde o en qué se equivoca. Si hay varias correctas, explica cada una.
3. Explica los términos técnicos la primera vez que salgan. Mejor una explicación larga y clara que una corta y críptica; debe entenderse sin los apuntes delante.
4. Usa las letras tal como están en las opciones: la app las reajusta sola cuando baraja el orden.
5. Una explicación como «Es la b» no vale. La comprobación automática lo exige en las preguntas nuevas o modificadas: cada opción incorrecta debe tener su línea que empiece por `x) Incorrecta.` (con la letra de esa opción). Las preguntas antiguas no se tocan. Si no puedes justificar la respuesta, marca la pregunta como `Verificación: sin revisar`: esas quedan exentas hasta que se revisen, y al pasarlas a «comprobada» se les pedirá la explicación completa.

Ejemplo:

    E: La correcta es la b). El nombre ls viene de «list», que en inglés significa «listar»: enseña los archivos y carpetas que hay en la carpeta en la que estás.
    a) Incorrecta. Para borrar archivos se usa otro comando, rm (de «remove», quitar). ls solo enseña, nunca borra.
    c) Incorrecta. Para copiar se usa cp (de «copy», copiar). ls no crea copias.
    d) Incorrecta. Para cambiar de carpeta se usa cd (de «change directory»). ls no te mueve.

Termina cada explicación nueva o modificada con dos líneas:

    Fuente: referencia concreta al material, con el apartado o página si se conoce.
    Verificación: comprobada

Usa «comprobada» cuando hayas contrastado la respuesta con la fuente. Si el material permite deducir una respuesta pero la solución no está confirmada, usa «deducida por IA» y explica el razonamiento en E:. Cualquier persona puede aportar una pregunta aunque no pueda comprobarla: pon `Verificación: sin revisar` (entonces la `Fuente:` es opcional). Quien mantiene el catálogo la revisa antes de fusionarla y la cambia a «comprobada» cuando la contraste. Cuando falte evidencia suficiente, señala qué falta en la PR.

No incluyas datos personales, capturas de chats ni fotos personales. Reserva las imágenes para diagramas o material didáctico compartible. Cuando cites código, respeta su licencia.

Comprueba la aportación con python validar.py preguntas --base <carpeta de bancos de main>. Verifica también en el simulador las imágenes y el texto. Abre una PR con la asignatura, las fuentes, las preguntas añadidas y las respuestas pendientes de revisión. La aprobación y la fusión corresponden a quien mantenga el catálogo.
