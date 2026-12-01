# Catálogo común del simulador

Las aportaciones se realizan por PR. [Instrucciones para compañeros y agentes](AGENTS.md).

Guarda cada banco UTF-8 en preguntas/<curso>/<asignatura>/<banco>.txt. Ejemplo:

    @titulo: Práctica de ejemplo
    @preguntas: 1
    T: Sumas
    P: ¿Qué número resulta de sumar dos y dos?
    a) Tres
    b) Cuatro
    R: b
    E: Dos más dos son cuatro.
    Fuente: Ejemplo de formato del catálogo.
    Verificación: comprobada

R: puede tener varias letras separadas por comas. Usa --- entre preguntas, tres acentos graves en una línea para bloques de código y ![descripción](img/diagrama.png) para imágenes locales PNG o GIF. Las directivas son @titulo, @tiempo, @preguntas, @penalizacion y @reparto.

- Validar desde la raíz con python validar.py preguntas. Para validar una aportación, añade --base con la carpeta de bancos de main.
- Generar el catálogo con python catalogo.py preguntas dist/catalogo.json.
- Al publicar el archivo con GitHub Pages, su URL HTTPS se puede introducir en «Actualizar preguntas» en web o escritorio. El workflow «Publicar catálogo» se inicia manualmente.
- La Action de PR ejecuta el validador de la rama base, con permiso de lectura y sin credenciales persistentes. Los bancos del cambio se leen como datos. Configura la protección de la rama para requerir esta comprobación y revisión de una persona.

El formato y su lector provienen del simulador iniciado por Rodrigo Muñoz Martín y ampliado por David Calzado Olmo. Se conserva la licencia MIT del código.
