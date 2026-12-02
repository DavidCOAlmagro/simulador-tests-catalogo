"""Pruebas unitarias y de integración del bot de aportación de bancos."""
from __future__ import annotations

import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from urllib.request import Request

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import importar_aiken, procesar_issue
import test_app
import validar


def make_issue_body(
    *,
    curso: str = "3.º",
    asignatura: str = "Ingeniería del Software II",
    banco: str = "iso2_2026_test",
    titulo: str = "ISO II - Banco de prueba",
    preguntas: str = "",
    confirmado: bool | None = True,
) -> str:
    parts = [
        f"### Curso\n\n{curso}",
        f"### Asignatura\n\n{asignatura}",
        f"### Nombre del archivo\n\n{banco}",
        f"### Título del banco\n\n{titulo or '_No response_'}",
        f"### Preguntas\n\n{preguntas}",
    ]
    if confirmado is not None:
        mark = "X" if confirmado else " "
        parts.append(
            f"### Confirmación\n\n- [{mark}] No incluye datos personales y tengo permiso para compartir este material."
        )
    return "\n\n".join(parts) + "\n"


class _FakeResponse:
    def __init__(self, data: bytes, url: str):
        self._buf = io.BytesIO(data)
        self.url = url

    def read(self, amt: int = -1) -> bytes:
        return self._buf.read(amt)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class _FakeOpener:
    def __init__(self, data: bytes, final_url: str):
        self.data = data
        self.final_url = final_url
        self.requested: list[tuple[str, int]] = []

    def open(self, url: str, timeout: int = 0):
        self.requested.append((url, timeout))
        return _FakeResponse(self.data, self.final_url)


class ImportarAikenTests(unittest.TestCase):
    def test_looks_like_aiken_detection(self):
        self.assertTrue(importar_aiken.looks_like_aiken("¿Capital?\nA. Madrid\nB. Roma\nANSWER: A\n"))
        self.assertTrue(importar_aiken.looks_like_aiken("¿Capital?\nA) Madrid\nB) Roma\nRESPUESTA: A\n"))
        self.assertTrue(importar_aiken.looks_like_aiken("Q?   A. Uno   B. Dos   ANSWER: B"))
        self.assertFalse(importar_aiken.looks_like_aiken("P: ¿Capital?\na) Madrid\nb) Roma\nR: a\n"))
        self.assertFalse(
            importar_aiken.looks_like_aiken(
                "P: Ejemplo\na) Uno\nb) Dos\nR: a\nE: En Aiken sería ANSWER: A.\nVerificación: sin revisar\n"
            )
        )
        self.assertFalse(importar_aiken.looks_like_aiken("texto suelto sin formato"))

    def test_standard_aiken_multiline_ids_and_spanish_answer(self):
        sample = """BC02-L3-Q01 – Pregunta : Primera línea
segunda línea
A) Sí
  continuación
B. No
RESPUESTA : a
[B05-L21-Q02] Siguiente pregunta
A: Gato
B: Perro
Answer:   B
"""
        result = importar_aiken.parse_aiken(sample)
        self.assertEqual(result.errors, [])
        first, second = result.questions
        self.assertEqual((first.id, first.topic, first.answer), ("BC02-L3-Q01", "L03", "a"))
        self.assertEqual(first.prompt, "Primera línea\nsegunda línea")
        self.assertEqual(first.options, {"a": "Sí\n  continuación", "b": "No"})
        self.assertEqual((second.id, second.topic, second.answer), ("B05-L21-Q02", "L21", "b"))

        converted = importar_aiken.convert_aiken(sample, title="Prueba Aiken")
        self.assertIn("@titulo: Prueba Aiken", converted)
        self.assertIn("E: Respuesta importada en formato Aiken, sin revisar.\nVerificación: sin revisar", converted)
        settings, questions, warnings = test_app.parse_text(converted, source="prueba.txt")
        self.assertEqual(warnings, [])
        self.assertEqual(settings["titulo"], "Prueba Aiken")
        self.assertEqual(len(questions), 2)
        self.assertEqual(questions[0].topic, "L03")
        self.assertEqual(questions[1].topic, "L21")

    def test_inline_options_headings_and_orphan_section_titles(self):
        sample = "\n".join(
            [
                "# Banco ISO II",
                "---",
                "A04-L11-Q01: ¿Idea incremental?   A. Partes pequeñas. B. Todo junto.   C. Un riesgo.   D. Solo al final. ANSWER: A",
                "",
                "2º Term questions",
                "",
                "A04-L12-Q01: ¿Qué autor?   A) Juran.   B) Deming.   C) Crosby.   D) Taguchi.   Answer: C",
                "3º Unit",
                "A04-L41-Q09: ¿Qué es un mutante?",
                "A. Cambio pequeño.     B. Sin fallos.     C. Extra.     D. Falla siempre.",
                "Answer: A  A04-L51-Q01: ¿Dos por línea?",
                "A. Uno   B. Dos",
                "C. Tres   D. Cuatro   ANSWER: D",
            ]
        )
        result = importar_aiken.parse_aiken(sample)
        self.assertEqual(result.errors, [])
        self.assertEqual(len(result.questions), 4)
        self.assertEqual(
            [(q.id, q.topic, q.answer) for q in result.questions],
            [
                ("A04-L11-Q01", "L11", "a"),
                ("A04-L12-Q01", "L12", "c"),
                ("A04-L41-Q09", "L41", "a"),
                ("A04-L51-Q01", "L51", "d"),
            ],
        )
        self.assertEqual(result.questions[3].options, {"a": "Uno", "b": "Dos", "c": "Tres", "d": "Cuatro"})

    def test_numbered_options_and_steps_rollback(self):
        sample = "\n".join(
            [
                "A02-L11-Q01: Opciones numeradas con respuesta en letra:",
                "1. Primera opción.",
                "2. Segunda opción.",
                "3. Tercera opción.",
                "ANSWER: C",
                "A02-L11-Q02: Opciones numeradas con respuesta numérica:",
                "1) Alfa.",
                "2) Beta.",
                "RESPUESTA: 2",
                "A02-L11-Q03: Enunciado con pasos numerados:",
                "1. Paso uno.",
                "2. Paso dos.",
                "A. Opción real A.",
                "B. Opción real B.",
                "ANSWER: A",
            ]
        )
        result = importar_aiken.parse_aiken(sample)
        self.assertEqual(result.errors, [])
        self.assertEqual(len(result.questions), 3)
        self.assertEqual(result.questions[0].answer, "c")
        self.assertEqual(result.questions[1].answer, "b")
        self.assertIn("1. Paso uno.\n2. Paso dos.", result.questions[2].prompt)
        self.assertEqual(result.questions[2].options, {"a": "Opción real A.", "b": "Opción real B."})

    def test_multi_answer_letters_and_numbers(self):
        sample = """¿Cuáles son protocolos de transporte?
A. TCP
B. UDP
C. IP
D. ARP
ANSWER: A, B

¿Cuáles son lenguajes compilados?
1. C
2. Python
3. Rust
RESPUESTA: 1, 3
"""
        converted = importar_aiken.convert_aiken(sample)
        _, questions, warnings = test_app.parse_text(converted, source="multi.txt")
        self.assertEqual(warnings, [])
        self.assertEqual(questions[0].correct, frozenset({0, 1}))
        self.assertEqual(questions[1].correct, frozenset({0, 2}))

    def test_inline_avoids_false_positives(self):
        sample = "\n".join(
            [
                "A04-L11-Q01: Which is true regarding a) cohesion and b) coupling?",
                "A. Plan A is better than Plan B. That is why.",
                "B. Real second option.",
                "ANSWER: B",
                "A04-L41-Q13: For F.I.R.S.T. and (B or C), what does it mean in ANSWER: A",
                "A. Option one.",
                "B. Option two.",
                "ANSWER: A",
            ]
        )
        result = importar_aiken.parse_aiken(sample)
        self.assertEqual(result.errors, [])
        self.assertEqual(len(result.questions), 2)
        self.assertEqual(result.questions[0].prompt, "Which is true regarding a) cohesion and b) coupling?")
        self.assertEqual(result.questions[0].options["a"], "Plan A is better than Plan B. That is why.")
        self.assertEqual(
            result.questions[1].prompt,
            "For F.I.R.S.T. and (B or C), what does it mean in ANSWER: A",
        )

    def test_aiken_errors(self):
        with self.assertRaises(ValueError):
            importar_aiken.convert_aiken("Pregunta sin respuesta\nA. Uno\nB. Dos\n")
        with self.assertRaises(ValueError):
            importar_aiken.convert_aiken("Respuesta inválida\nA. Uno\nB. Dos\nANSWER: D\n")
        with self.assertRaises(ValueError):
            importar_aiken.convert_aiken("Una sola opción\nA. Uno\nANSWER: A\n")


class ProcesarIssueTests(unittest.TestCase):
    def _copy_preguntas(self, temp: Path) -> tuple[Path, Path]:
        preguntas_dir = temp / "preguntas"
        base_dir = temp / "base"
        shutil.copytree(ROOT / "preguntas", preguntas_dir)
        shutil.copytree(ROOT / "preguntas", base_dir)
        return preguntas_dir, base_dir

    def test_canonical_creation_and_validar_base_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            preguntas_dir, base_dir = self._copy_preguntas(Path(tmp))
            canonical = """@titulo: Banco de prueba canónico
T: Tema 1
P: ¿Cuál es la complejidad temporal de búsqueda binaria en un vector ordenado?
a) O(n)
b) O(log n)
c) O(n^2)
d) O(1)
R: b
---
P: ¿Qué estructura sigue el orden LIFO?
a) Cola
b) Pila
R: b
E: La correcta es la b). Una pila (stack) saca primero el último elemento en entrar.
a) Incorrecta. Una cola sigue el orden FIFO, primero en entrar primero en salir.
Fuente: Apuntes de Estructuras de Datos, tema 2.
Verificación: comprobada
---
"""
            summary = procesar_issue.process_submission(
                curso="3.º",
                asignatura="Ingeniería del Software II",
                banco="iso2_prueba_bot",
                preguntas=canonical,
                preguntas_dir=preguntas_dir,
                base_dir=base_dir,
                issue_number=42,
            )
            self.assertEqual(summary["action"], "created")
            self.assertEqual(summary["format"], "canonical")
            self.assertEqual(summary["added"], 2)
            self.assertEqual(summary["skipped_duplicates"], 0)
            self.assertEqual(summary["branch"], "aportacion/42-iso2_prueba_bot")
            self.assertEqual(summary["path"], "preguntas/3.º/Ingeniería del Software II/iso2_prueba_bot.txt")
            self.assertIn("Closes #42", summary["pr_body"])

            created = preguntas_dir / "3.º" / "Ingeniería del Software II" / "iso2_prueba_bot.txt"
            content = created.read_text(encoding="utf-8")
            self.assertIn("Verificación: sin revisar", content)
            self.assertIn("Verificación: comprobada", content)
            self.assertGreater(validar.validate(preguntas_dir, base=base_dir), 0)

    def test_aiken_creation_with_code_fence_and_validar_base_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            preguntas_dir, base_dir = self._copy_preguntas(Path(tmp))
            fenced_aiken = """```txt
# Tema 1
A02-L11-Q99: ¿Qué métrica mide el número de caminos linealmente independientes en un grafo de flujo?
A. Complejidad ciclomática de McCabe
B. Acoplamiento eferente
C. Cohesión funcional
D. Cobertura de ramas
ANSWER: A
```"""
            summary = procesar_issue.process_submission(
                curso="3.º",
                asignatura="ingeniería del software ii",
                banco="ISO2 prueba bot Aiken.txt",
                titulo="ISO II - Grupo A02",
                preguntas=fenced_aiken,
                preguntas_dir=preguntas_dir,
                base_dir=base_dir,
                issue_number=7,
            )
            self.assertEqual(summary["action"], "created")
            self.assertEqual(summary["format"], "aiken")
            self.assertEqual(summary["subject"], "Ingeniería del Software II")
            self.assertEqual(summary["bank"], "iso2_prueba_bot_aiken")
            self.assertEqual(summary["added"], 1)
            created = preguntas_dir / "3.º" / "Ingeniería del Software II" / "iso2_prueba_bot_aiken.txt"
            text = created.read_text(encoding="utf-8")
            self.assertIn("@titulo: ISO II - Grupo A02", text)
            self.assertIn("Verificación: sin revisar", text)
            self.assertGreater(validar.validate(preguntas_dir, base=base_dir), 0)

    def test_append_to_existing_bank_skips_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            preguntas_dir, base_dir = self._copy_preguntas(Path(tmp))
            existing_path = preguntas_dir / "3.º" / "Ingeniería del Software II" / "iso2_tema_1_1.txt"
            existing_bank = test_app.load_bank(existing_path)
            first_existing = existing_bank.questions[0]
            before_count = len(existing_bank.questions)

            # Una pregunta duplicada exacta (con espacios/mayúsculas alterados) + una pregunta nueva.
            incoming = "\n".join(
                [
                    f"P: {first_existing.text.upper()}",
                    *(f"{chr(ord('a') + i)}) {opt}" for i, opt in enumerate(first_existing.options)),
                    f"R: {','.join(chr(ord('a') + i) for i in sorted(first_existing.correct))}",
                    "---",
                    "T: Tema 1.1 - Ampliación",
                    "P: ¿Qué artefacto recoge los incrementos entregados al final de un sprint?",
                    "a) Incremento potencialmente desplegable",
                    "b) Diagrama de despliegue físico",
                    "c) Manual de instalación antiguo",
                    "d) Plan de contingencia financiera",
                    "R: a",
                    "---",
                ]
            )
            summary = procesar_issue.process_submission(
                curso="3.º",
                asignatura="Ingeniería del Software II",
                banco="iso2_tema_1_1",
                preguntas=incoming,
                preguntas_dir=preguntas_dir,
                base_dir=base_dir,
                issue_number=19,
            )
            self.assertEqual(summary["action"], "updated")
            self.assertEqual(summary["added"], 1)
            self.assertEqual(summary["skipped_duplicates"], 1)
            after_bank = test_app.load_bank(existing_path)
            self.assertEqual(len(after_bank.questions), before_count + 1)
            self.assertGreater(validar.validate(preguntas_dir, base=base_dir), 0)

    def test_rejects_when_all_questions_are_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            preguntas_dir, base_dir = self._copy_preguntas(Path(tmp))
            existing_path = preguntas_dir / "3.º" / "Ingeniería del Software II" / "iso2_tema_1_1.txt"
            q = test_app.load_bank(existing_path).questions[0]
            dup_text = "\n".join(
                [
                    f"P: {q.text}",
                    *(f"{chr(ord('a') + i)}) {opt}" for i, opt in enumerate(q.options)),
                    f"R: {','.join(chr(ord('a') + i) for i in sorted(q.correct))}",
                ]
            )
            with self.assertRaisesRegex(ValueError, "ya existen en el catálogo"):
                procesar_issue.process_submission(
                    curso="3.º",
                    asignatura="Ingeniería del Software II",
                    banco="nuevo_banco_duplicado",
                    preguntas=dup_text,
                    preguntas_dir=preguntas_dir,
                    base_dir=base_dir,
                )
            self.assertFalse(
                (preguntas_dir / "3.º" / "Ingeniería del Software II" / "nuevo_banco_duplicado.txt").exists()
            )

    def test_rejects_path_traversal_and_invalid_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            preguntas_dir = Path(tmp) / "preguntas"
            preguntas_dir.mkdir()
            valid_q = "P: ¿Prueba?\na) Sí\nb) No\nR: a\n"

            for bad_course in ("5.º", "../3.º", "3.º/hack", ""):
                with self.subTest(course=bad_course), self.assertRaises(ValueError):
                    procesar_issue.process_submission(
                        curso=bad_course,
                        asignatura="SSDD",
                        banco="test",
                        preguntas=valid_q,
                        preguntas_dir=preguntas_dir,
                    )

            for bad_subject in ("../evil", "A/B", "A\\B", ".oculto", "CON", "Malo:Nombre", "a\nb", "   "):
                with self.subTest(subject=bad_subject), self.assertRaises(ValueError):
                    procesar_issue.process_submission(
                        curso="3.º",
                        asignatura=bad_subject,
                        banco="test",
                        preguntas=valid_q,
                        preguntas_dir=preguntas_dir,
                    )

            for bad_bank in ("../evil", "sub/banco", "a\\b", "CON", "NUL", "!!!", "   "):
                with self.subTest(bank=bad_bank), self.assertRaises(ValueError):
                    procesar_issue.process_submission(
                        curso="3.º",
                        asignatura="SSDD",
                        banco=bad_bank,
                        preguntas=valid_q,
                        preguntas_dir=preguntas_dir,
                    )

            unchecked = make_issue_body(preguntas=valid_q, confirmado=False)
            with self.assertRaisesRegex(ValueError, "confirmación"):
                procesar_issue.parse_issue_body(unchecked)

    def test_attachment_url_allowlist_and_redirect_allowlist(self):
        aiken_bytes = b"Pregunta adjunta?\nA. Uno\nB. Dos\nANSWER: A\n"
        opener = _FakeOpener(
            aiken_bytes,
            "https://objects.githubusercontent.com/github-production-user-asset-6210df/banco.txt",
        )
        extracted = procesar_issue.extract_payload(
            "[banco.txt](https://github.com/user-attachments/files/123456/banco.txt)",
            repo="DavidCOAlmagro/simulador-tests-catalogo",
            opener=opener,
        )
        self.assertIn("Pregunta adjunta?", extracted)
        self.assertEqual(opener.requested[0][1], procesar_issue.FETCH_TIMEOUT_SECONDS)

        extracted_repo = procesar_issue.extract_payload(
            "https://github.com/DavidCOAlmagro/simulador-tests-catalogo/files/99/preguntas.md",
            repo="DavidCOAlmagro/simulador-tests-catalogo",
            opener=opener,
        )
        self.assertIn("Pregunta adjunta?", extracted_repo)

        bad_urls = [
            "https://evil.com/user-attachments/files/1/banco.txt",
            "http://github.com/user-attachments/files/1/banco.txt",
            "https://github.com/DavidCOAlmagro/simulador-tests-catalogo/raw/main/banco.txt",
            "https://github.com/user-attachments/files/1/banco.exe",
            "https://github.com/user-attachments/files/../../etc/passwd.txt",
            "https://github.com@evil.com/user-attachments/files/1/banco.txt",
            "[x](https://evil.com/user-attachments/files/1/banco.txt)",
        ]
        for bad_url in bad_urls:
            with self.subTest(url=bad_url), self.assertRaises(ValueError):
                procesar_issue.extract_payload(bad_url, repo="DavidCOAlmagro/simulador-tests-catalogo", opener=opener)

        oversize_opener = _FakeOpener(
            b"a" * (procesar_issue.MAX_ATTACHMENT_BYTES + 10),
            "https://objects.githubusercontent.com/file.txt",
        )
        with self.assertRaisesRegex(ValueError, "2 MiB"):
            procesar_issue.extract_payload(
                "https://github.com/user-attachments/files/1/grande.txt",
                opener=oversize_opener,
            )

        handler = procesar_issue.GitHubRedirectHandler()
        req = Request("https://github.com/user-attachments/files/1/banco.txt")
        for allowed in (
            "https://objects.githubusercontent.com/path/file.txt",
            "https://github.com/user-attachments/files/1/banco.txt",
        ):
            procesar_issue.validate_redirect_url(allowed)

        for blocked in (
            "http://objects.githubusercontent.com/file.txt",
            "https://evil.com/file.txt",
            "https://github.com.evil.com/file.txt",
            "https://githubusercontent.com/file.txt",
            "https://github.com@evil.com/file.txt",
            "https://github.com:8443/file.txt",
        ):
            with self.subTest(redirect=blocked), self.assertRaises(ValueError):
                handler.redirect_request(req, None, 302, "Found", {}, blocked)

    def test_malformed_input_and_failed_validation_leave_preguntas_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            preguntas_dir, base_dir = self._copy_preguntas(Path(tmp))
            # Pregunta mal formada (sin R:)
            with self.assertRaises(ValueError):
                procesar_issue.process_submission(
                    curso="3.º",
                    asignatura="Ingeniería del Software II",
                    banco="mal_formado",
                    preguntas="P: Falta respuesta\na) Uno\nb) Dos\n",
                    preguntas_dir=preguntas_dir,
                    base_dir=base_dir,
                )
            self.assertFalse((preguntas_dir / "3.º" / "Ingeniería del Software II" / "mal_formado.txt").exists())

            # Pregunta marcada como comprobada pero sin Fuente ni explicación de incorrectas -> validar.py debe rechazar
            incomplete_verified = """P: ¿Pregunta comprobada incompleta?
a) Uno
b) Dos
R: a
E: Es la a.
Verificación: comprobada
"""
            with self.assertRaisesRegex(ValueError, "falta Fuente"):
                procesar_issue.process_submission(
                    curso="3.º",
                    asignatura="Ingeniería del Software II",
                    banco="incompleto_comprobado",
                    preguntas=incomplete_verified,
                    preguntas_dir=preguntas_dir,
                    base_dir=base_dir,
                )
            self.assertFalse(
                (preguntas_dir / "3.º" / "Ingeniería del Software II" / "incompleto_comprobado.txt").exists()
            )

    def test_cli_event_json_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            preguntas_dir, base_dir = self._copy_preguntas(root)
            body = make_issue_body(
                curso="3.º",
                asignatura="Sistemas Distribuidos",
                banco="ssdd_extra_bot",
                titulo="SSDD - Preguntas extra",
                preguntas=(
                    "### Subtítulo dentro de preguntas\n"
                    "¿Qué propiedad garantiza que todos los nodos no fallidos acuerden el mismo valor?\n"
                    "A. Acuerdo\n"
                    "B. Latencia cero\n"
                    "C. Cifrado simétrico\n"
                    "ANSWER: A\n"
                ),
            )
            event_path = root / "event.json"
            summary_path = root / "summary.json"
            event_path.write_text(
                json.dumps(
                    {
                        "issue": {"number": 101, "body": body},
                        "repository": {"full_name": "DavidCOAlmagro/simulador-tests-catalogo"},
                    }
                ),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "procesar_issue.py"),
                    "--event",
                    str(event_path),
                    "--preguntas-dir",
                    str(preguntas_dir),
                    "--base-dir",
                    str(base_dir),
                    "--summary-json",
                    str(summary_path),
                ],
                text=True,
                capture_output=True,
                cwd=ROOT,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual(summary["branch"], "aportacion/101-ssdd_extra_bot")
            self.assertEqual(summary["added"], 1)
            self.assertEqual(summary["format"], "aiken")

            val_proc = subprocess.run(
                [sys.executable, str(ROOT / "validar.py"), str(preguntas_dir), "--base", str(base_dir)],
                text=True,
                capture_output=True,
                cwd=ROOT,
            )
            self.assertEqual(val_proc.returncode, 0, val_proc.stderr)


class AportadoresTests(unittest.TestCase):
    def _event(self, root: Path, login: str | None) -> Path:
        body = make_issue_body(
            curso="3.º",
            asignatura="Sistemas Distribuidos",
            banco="ssdd_aportador",
            titulo="",
            preguntas="¿Qué es un nodo?\nA. Un proceso\nB. Un cable\nANSWER: A\n",
        )
        issue = {"number": 7, "body": body}
        if login is not None:
            issue["user"] = {"login": login}
        path = root / "event.json"
        path.write_text(json.dumps({"issue": issue, "repository": {"full_name": "x/y"}}), encoding="utf-8")
        return path

    def _lista(self, root: Path) -> Path:
        path = root / "aportadores.txt"
        path.write_text("# comentario\nMarcosLorCar\n@JavierVilla5  # compañero\n\n", encoding="utf-8")
        return path

    def test_lee_usuarios_ignorando_comentarios_y_arroba(self):
        with tempfile.TemporaryDirectory() as tmp:
            users = procesar_issue.read_aportadores(self._lista(Path(tmp)))
        self.assertEqual(users, {"marcoslorcar", "javiervilla5"})

    def test_autor_de_la_lista_pasa_sin_importar_mayusculas(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            procesar_issue.check_aportador({"user": {"login": "MARCOSLORCAR"}}, self._lista(root))

    def test_autor_desconocido_o_sin_usuario_se_rechaza(self):
        with tempfile.TemporaryDirectory() as tmp:
            lista = self._lista(Path(tmp))
            for issue in ({"user": {"login": "intruso"}}, {"user": {}}, {}):
                with self.assertRaises(ValueError):
                    procesar_issue.check_aportador(issue, lista)

    def test_cli_rechaza_autor_no_autorizado_sin_escribir_nada(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            preguntas_dir = root / "preguntas"
            shutil.copytree(ROOT / "preguntas", preguntas_dir)
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "procesar_issue.py"),
                 "--event", str(self._event(root, "intruso")),
                 "--aportadores", str(self._lista(root)),
                 "--preguntas-dir", str(preguntas_dir)],
                text=True, capture_output=True, cwd=ROOT,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("lista de aportadores", proc.stderr)
            self.assertFalse((preguntas_dir / "3.º" / "Sistemas Distribuidos" / "ssdd_aportador.txt").exists())

    def test_lista_real_incluye_a_los_aportadores_acordados(self):
        users = procesar_issue.read_aportadores(ROOT / ".github" / "aportadores.txt")
        self.assertTrue({"davidcoalmagro", "javiervilla5", "igrt08-uclm", "adamgouram",
                         "marcoslorcar", "rodrigomunozmartin"} <= users)


if __name__ == "__main__":
    unittest.main()
