# Catálogo de preguntas del simulador de tests

Más de 4600 preguntas tipo test para preparar asignaturas de Ingeniería
Informática en la Escuela Superior de Informática (UCLM). Las mantenemos entre varios estudiantes y se usan
desde el [simulador de tests](https://github.com/DavidCOAlmagro/simulador-tests-uni).

**[Practicar en el navegador](https://davidcoalmagro.github.io/simulador-tests-uni/)** · **[Aportar preguntas](AGENTS.md)**

| Curso | Asignatura | Preguntas |
|---|---|---:|
| 3.º | Ingeniería del Software II | 2070 |
| 3.º | Sistemas Distribuidos | 1015 |
| 3.º | Arquitectura de Computadores | 495 |
| 2.º | Sistemas Operativos | 449 |
| 2.º | Ingeniería del Software | 197 |
| 2.º | Lógica | 168 |
| 2.º | Programación Concurrente | 162 |
| 2.º | Redes II | 92 |

*Recuento del 22 de diciembre de 2026.*

De ellas, 3762 están marcadas como comprobadas con su fuente. En el resto, la
respuesta puede estar deducida con IA o sin revisar. Si ves un error, abre una
*issue* o una PR.

```mermaid
flowchart LR
  P["Propones preguntas<br/>por issue o PR"] --> V["Validación automática<br/>del formato"]
  V --> R["Revisión<br/>a mano"]
  R --> C["Se publican<br/>en el catálogo"]
  C --> S["Llegan a la web<br/>y al programa de Windows"]
```

## Formato y mantenimiento

Guarda cada banco UTF-8 en preguntas/<curso>/<asignatura>/<banco>.txt. Ejemplo:

    @titulo: Práctica de ejemplo
    @preguntas: 1
    T: Linux básico
    P: ¿Para qué sirve el comando ls en Linux?
    a) Para borrar archivos
    b) Para listar los archivos de una carpeta
    c) Para copiar archivos
    d) Para cambiar de carpeta
    R: b
    E: La correcta es la b). El nombre ls viene de «list», que en inglés significa «listar»: enseña los archivos y carpetas que hay en la carpeta en la que estás.
    a) Incorrecta. Para borrar archivos se usa otro comando, rm (de «remove», quitar). ls solo enseña, nunca borra.
    c) Incorrecta. Para copiar se usa cp (de «copy», copiar). ls no crea copias.
    d) Incorrecta. Para cambiar de carpeta se usa cd (de «change directory»). ls no te mueve.
    Fuente: Ejemplo de formato del catálogo.
    Verificación: comprobada

La explicación (`E:`) va primero con la correcta y por qué, y después una línea por cada opción incorrecta explicando por qué no es la buena, en español sencillo. Detalles en [AGENTS.md](AGENTS.md).

R: puede tener varias letras separadas por comas. Usa --- entre preguntas, tres acentos graves en una línea para bloques de código y ![descripción](img/diagrama.png) para imágenes locales PNG o GIF. Las directivas son @titulo, @tiempo, @preguntas, @penalizacion y @reparto.

- Validar desde la raíz con python validar.py preguntas. Para validar una aportación, añade --base con la carpeta de bancos de main.
- Generar el catálogo con python catalogo.py preguntas dist/catalogo.json.
- Al publicar el archivo con GitHub Pages, su URL HTTPS se puede introducir en «Actualizar preguntas» en web o escritorio. El workflow «Publicar catálogo» se inicia manualmente.
- La Action de PR ejecuta el validador de la rama base, con permiso de lectura y sin credenciales persistentes. Los bancos del cambio se leen como datos. Configura la protección de la rama para requerir esta comprobación y revisión de una persona.
- Para aportar un banco completo sin usar Git, abre una issue con la plantilla «Aportar un banco de preguntas» (.github/ISSUE_TEMPLATE/aportar-banco.yml): admite el formato del simulador o Aiken y abre una PR borrador validada para revisión. Solo funciona para las personas de [.github/aportadores.txt](.github/aportadores.txt); para añadir a alguien, abre una PR que ponga su usuario en esa lista.

El formato y su lector provienen del simulador iniciado por Rodrigo Muñoz Martín y ampliado por David Calzado Olmo. Se conserva la licencia MIT del código.

## Bancos privados (cifrados)

Un banco que no debe leerse en abierto se sube **cifrado** en `privado.enc.json` (PBKDF2 + AES-256-GCM) y no va en `preguntas/`. Para generarlo, en local y con los `.txt` en claro fuera de este repositorio:

    python scripts/cifrar_privado.py <carpeta_preguntas> "3.º/Sistemas Inteligentes" privado.enc.json

La web lo pide en «Actualizar preguntas» → «Bancos privados» y lo descifra en el navegador con la contraseña. Un archivo cifrado en un repositorio público se puede intentar descifrar por fuerza bruta: usa una contraseña que no sea trivial.

## Guía y libro de Sistemas Inteligentes

La guía interactiva (`guia-si.enc.json`), las páginas citadas del libro (`aima/*.enc`) y el PDF completo (`aima.pdf.enc`) se sirven junto al catálogo y se descifran en el navegador con la misma contraseña de los bancos privados. Para regenerar el PDF cifrado:

    python scripts/cifrar_recurso.py "Libro AIMA - Artificial Intelligence a Modern Approach (4.ª ed).pdf" aima.pdf.enc

El workflow `Publicar catálogo` copia esos archivos a `dist/` antes de desplegar. No se publican en claro.
