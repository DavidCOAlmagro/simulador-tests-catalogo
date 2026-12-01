# Aportar preguntas al catálogo

Crea una rama y añade bancos .txt a la carpeta del curso y la asignatura bajo preguntas/ (preguntas/<curso>/<asignatura>/). Sigue el formato del README. Usa UTF-8. Si vas a corregir una pregunta existente, edítala en su banco.

Antes de añadir una pregunta, busca el enunciado y sus opciones en toda la carpeta preguntas/. Comprueba las respuestas con los materiales originales cuando puedas y explica cómo se llega a la solución. Usa material que tengas permiso para compartir.

Termina cada explicación nueva o modificada con dos líneas:

    Fuente: referencia concreta al material, con el apartado o página si se conoce.
    Verificación: comprobada

Usa «comprobada» cuando hayas contrastado la respuesta con la fuente. Si el material permite deducir una respuesta pero la solución no está confirmada, usa «deducida por IA» y explica el razonamiento en E:. Cualquier persona puede aportar una pregunta aunque no pueda comprobarla: pon `Verificación: sin revisar` (entonces la `Fuente:` es opcional). Quien mantiene el catálogo la revisa antes de fusionarla y la cambia a «comprobada» cuando la contraste. Cuando falte evidencia suficiente, señala qué falta en la PR.

No incluyas datos personales, capturas de chats ni fotos personales. Reserva las imágenes para diagramas o material didáctico compartible. Cuando cites código, respeta su licencia.

Comprueba la aportación con python validar.py preguntas --base <carpeta de bancos de main>. Verifica también en el simulador las imágenes y el texto. Abre una PR con la asignatura, las fuentes, las preguntas añadidas y las respuestas pendientes de revisión. La aprobación y la fusión corresponden a quien mantenga el catálogo.
