#!/usr/bin/env python3
"""Procesa una issue de aportación de banco, valida con validar.py y genera el archivo listo para PR."""
from __future__ import annotations

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import catalogo
from scripts import importar_aiken
import test_app
import validar

ALLOWED_COURSES = ("1.º", "2.º", "3.º", "4.º", "Optativas")
MAX_ATTACHMENT_BYTES = 2 * 1024 * 1024
FETCH_TIMEOUT_SECONDS = 20
MAX_SUBJECT_LEN = 80
MAX_BANK_SLUG_LEN = 64

SUBJECT_RE = re.compile(r"^[\w .,\-()&'+ºª]+$")
VERIFICACION_RE = re.compile(
    r"^Verificación:[ \t]*(comprobada|deducida por IA|sin revisar)[ \t]*$",
    re.MULTILINE | re.IGNORECASE,
)
FENCED_RE = re.compile(
    r"\A`{3,}(?:txt|text|md|markdown)?[^\S\n]*\n(.*)\n`{3,}[^\S\n]*\Z",
    re.S | re.I,
)
FORM_RE = re.compile(
    r"\A\s*### Curso[ \t]*\n(.*?)\n"
    r"### Asignatura[ \t]*\n(.*?)\n"
    r"### Nombre del archivo[ \t]*\n(.*?)\n"
    r"(?:### T[ií]tulo del banco[ \t]*\n(.*?)\n)?"
    r"### Preguntas[ \t]*\n(.*)\Z",
    re.S | re.I,
)
CONFIRM_SECTION_RE = re.compile(r"\n### Confirmaci[oó]n[ \t]*\n(.*)\Z", re.S | re.I)
MARKDOWN_LINK_RE = re.compile(r"\A\[[^\]\n]+\]\((https?://[^\s)]+)\)\Z", re.I)
BARE_URL_RE = re.compile(r"\Ahttps?://\S+\Z", re.I)


class GitHubRedirectHandler(HTTPRedirectHandler):
    """Solo permite redirecciones HTTPS dentro de github.com o *.githubusercontent.com."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_redirect_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def validate_redirect_url(url: str) -> None:
    target = urlsplit(url)
    host = (target.hostname or "").lower()
    allowed_host = host == "github.com" or (
        host.endswith(".githubusercontent.com") and len(host) > len(".githubusercontent.com")
    )
    if (
        target.scheme != "https"
        or target.username is not None
        or target.password is not None
        or target.port is not None
        or not allowed_host
    ):
        raise ValueError("El archivo adjunto redirige fuera de GitHub.")


def validate_attachment_url(url: str, repo: str = "") -> None:
    target = urlsplit(url)
    host = (target.hostname or "").lower()
    if (
        target.scheme != "https"
        or target.username is not None
        or target.password is not None
        or target.port is not None
        or host != "github.com"
    ):
        raise ValueError("Adjunta un archivo .txt o .md desde el formulario de GitHub.")
    path = unquote(target.path)
    if ".." in path.split("/"):
        raise ValueError("La URL del adjunto contiene una ruta no válida.")
    prefixes = ["/user-attachments/files/"]
    if repo:
        prefixes.append(f"/{repo}/files/")
    if not any(path.startswith(prefix) for prefix in prefixes) or not path.lower().endswith((".txt", ".md")):
        raise ValueError("Adjunta un archivo .txt o .md desde el formulario de GitHub.")


def extract_payload(payload: str, repo: str = "", opener=None) -> str:
    """Devuelve el texto de preguntas o descarga un adjunto .txt/.md alojado en GitHub."""
    cleaned = payload.strip()
    link = MARKDOWN_LINK_RE.fullmatch(cleaned)
    url = link.group(1) if link else (cleaned if BARE_URL_RE.fullmatch(cleaned) else "")
    if not url:
        return payload

    validate_attachment_url(url, repo=repo)
    http_opener = opener if opener is not None else build_opener(GitHubRedirectHandler())
    try:
        with http_opener.open(url, timeout=FETCH_TIMEOUT_SECONDS) as response:
            final_url = getattr(response, "url", "")
            if final_url:
                validate_redirect_url(final_url)
            data = response.read(MAX_ATTACHMENT_BYTES + 1)
    except ValueError:
        raise
    except HTTPError as error:
        raise ValueError(f"No se pudo descargar el archivo adjunto (HTTP {error.code}).") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError("No se pudo descargar el archivo adjunto desde GitHub.") from error

    if len(data) > MAX_ATTACHMENT_BYTES:
        raise ValueError("El archivo adjunto supera el límite de 2 MiB.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError("El archivo adjunto debe estar codificado en UTF-8.") from error


def _clean_field(value: str | None) -> str:
    text = (value or "").strip()
    return "" if text == "_No response_" else text


def parse_issue_body(body: str) -> dict[str, str]:
    """Extrae los campos del formulario .github/ISSUE_TEMPLATE/aportar-banco.yml."""
    normalized = (body or "").replace("\r\n", "\n").replace("\r", "\n")
    match = FORM_RE.fullmatch(normalized)
    if not match:
        raise ValueError(
            "Faltan campos del formulario. Usa la plantilla «Aportar un banco de preguntas» sin borrar los encabezados."
        )
    raw_curso, raw_asignatura, raw_banco, raw_titulo, raw_preguntas = match.groups()
    confirm_match = CONFIRM_SECTION_RE.search(raw_preguntas)
    if confirm_match:
        confirm_text = confirm_match.group(1)
        if not re.search(r"^\s*-\s*\[x\]", confirm_text, re.M | re.I):
            raise ValueError("Debes marcar la casilla de confirmación antes de enviar el banco.")
        raw_preguntas = raw_preguntas[:confirm_match.start()]

    fields = {
        "curso": _clean_field(raw_curso),
        "asignatura": _clean_field(raw_asignatura),
        "banco": _clean_field(raw_banco),
        "titulo": _clean_field(raw_titulo),
        "preguntas": _clean_field(raw_preguntas),
    }
    for key, label in (
        ("curso", "Curso"),
        ("asignatura", "Asignatura"),
        ("banco", "Nombre del archivo"),
        ("titulo", "Título del banco"),
    ):
        if "\n" in fields[key]:
            raise ValueError(f"El campo «{label}» debe ocupar una sola línea.")
    if not fields["preguntas"]:
        raise ValueError("El campo «Preguntas» está vacío.")
    return fields


def validate_course(course: str) -> str:
    cleaned = course.strip()
    if cleaned not in ALLOWED_COURSES:
        allowed = ", ".join(ALLOWED_COURSES)
        raise ValueError(f"Curso no válido: {course!r}. Valores admitidos: {allowed}.")
    return cleaned


def sanitize_subject(subject: str, course_dir: Path | None = None) -> str:
    if re.search(r"[\x00-\x1f]", subject):
        raise ValueError(f"Nombre de asignatura no válido: {subject!r}.")
    cleaned = " ".join(subject.strip().split())
    if not cleaned:
        raise ValueError("Indica el nombre de la asignatura.")
    if len(cleaned) > MAX_SUBJECT_LEN:
        raise ValueError(f"El nombre de la asignatura supera los {MAX_SUBJECT_LEN} caracteres.")
    if (
        "/" in cleaned
        or "\\" in cleaned
        or ".." in cleaned
        or cleaned.startswith(".")
        or cleaned.endswith((".", " "))
        or not SUBJECT_RE.fullmatch(cleaned)
        or not any(ch.isalnum() for ch in cleaned)
    ):
        raise ValueError(f"Nombre de asignatura no válido: {subject!r}.")

    if course_dir is not None and course_dir.is_dir():
        for existing in sorted(course_dir.iterdir()):
            if existing.is_dir() and existing.name.casefold() == cleaned.casefold():
                return existing.name
    return cleaned


def slugify_bank_name(raw_name: str) -> str:
    if re.search(r"[\x00-\x1f]", raw_name):
        raise ValueError(f"Nombre de archivo no válido: {raw_name!r} (no incluyas saltos de línea ni caracteres de control).")
    cleaned = raw_name.strip()
    if not cleaned:
        raise ValueError("Indica el nombre del archivo del banco.")
    if "/" in cleaned or "\\" in cleaned or ".." in cleaned:
        raise ValueError(f"Nombre de archivo no válido: {raw_name!r} (no incluyas carpetas ni rutas).")
    if cleaned.lower().endswith(".txt"):
        cleaned = cleaned[:-4]
    ascii_name = unicodedata.normalize("NFKD", cleaned).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_name.lower()).strip("_")
    slug = slug[:MAX_BANK_SLUG_LEN].strip("_")
    if not slug or catalogo.RESERVED.fullmatch(slug):
        raise ValueError(f"Nombre de archivo no válido: {raw_name!r} (ejemplo: iso2_2026_a02).")
    return slug


def resolve_bank_path(preguntas_dir: Path, course: str, subject: str, bank_name: str) -> tuple[str, str, str, Path]:
    valid_course = validate_course(course)
    valid_subject = sanitize_subject(subject, preguntas_dir / valid_course)
    slug = slugify_bank_name(bank_name)
    relative_str = f"{valid_course}/{valid_subject}/{slug}.txt"
    safe_rel = catalogo.safe_path(relative_str, {".txt"})
    if len(safe_rel.parts) != 3:
        raise ValueError(f"Ruta de banco no válida: {relative_str}")
    root_resolved = preguntas_dir.resolve()
    target_resolved = (root_resolved / safe_rel).resolve()
    if not target_resolved.is_relative_to(root_resolved):
        raise ValueError(f"Ruta fuera de la carpeta de preguntas: {relative_str}")
    return valid_course, valid_subject, slug, safe_rel


def strip_wrapping_fence(text: str) -> str:
    normalized = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    match = FENCED_RE.fullmatch(normalized.strip())
    return match.group(1) if match else normalized


def ensure_verification_tag(question: test_app.Question) -> test_app.Question:
    if VERIFICACION_RE.search(question.explanation):
        return question
    if question.explanation.strip():
        explanation = f"{question.explanation.rstrip()}\nVerificación: sin revisar"
    else:
        explanation = "Verificación: sin revisar"
    return replace(question, explanation=explanation)


def _format_field(prefix: str, value: str) -> str:
    if value.lstrip().startswith("```"):
        return f"{prefix}\n{value}"
    return f"{prefix} {value}" if value else prefix


def _format_directives(settings: dict) -> list[str]:
    lines: list[str] = []
    if settings.get("titulo"):
        lines.append(f"@titulo: {settings['titulo']}")
    if "tiempo" in settings:
        lines.append(f"@tiempo: {settings['tiempo']}")
    if "preguntas" in settings:
        lines.append(f"@preguntas: {settings['preguntas']}")
    if "penalizacion" in settings:
        value = settings["penalizacion"]
        rendered = int(value) if isinstance(value, float) and value.is_integer() else value
        lines.append(f"@penalizacion: {rendered}")
    if settings.get("reparto"):
        parts = "; ".join(f"{topic}={count}" for topic, count in settings["reparto"].items())
        lines.append(f"@reparto: {parts}")
    return lines


def format_questions(
    questions: list[test_app.Question],
    settings: dict | None = None,
    initial_topic: str = "",
) -> str:
    lines = _format_directives(settings or {})
    current_topic = initial_topic
    for question in questions:
        if question.topic != current_topic:
            current_topic = question.topic
            if lines:
                lines.append("")
            lines.append(f"T: {current_topic}" if current_topic else "T:")
            lines.append("")
        elif lines and lines[-1] != "":
            lines.append("")
        lines.append(_format_field("P:", question.text))
        for idx, option in enumerate(question.options):
            letter = chr(ord("a") + idx)
            lines.append(_format_field(f"{letter})", option))
        answers = ",".join(chr(ord("a") + idx) for idx in sorted(question.correct))
        lines.append(f"R: {answers}")
        if question.explanation:
            lines.append(_format_field("E:", question.explanation))
        lines.append("---")
    return "\n".join(lines).strip() + "\n"


def _read_existing_text(path: Path) -> str:
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _append_to_existing(existing_text: str, existing_questions: list[test_app.Question], new_questions: list[test_app.Question]) -> str:
    last_topic = existing_questions[-1].topic if existing_questions else ""
    base = existing_text.rstrip()
    non_empty_lines = [line.strip() for line in base.splitlines() if line.strip()]
    needs_separator = not non_empty_lines or not test_app.SEPARATOR_RE.match(non_empty_lines[-1])
    prefix = f"{base}\n---\n" if needs_separator else f"{base}\n"
    appended = format_questions(new_questions, settings=None, initial_topic=last_topic)
    return f"{prefix}\n{appended}"


def process_submission(
    *,
    curso: str,
    asignatura: str,
    banco: str,
    preguntas: str,
    titulo: str = "",
    preguntas_dir: Path = Path("preguntas"),
    base_dir: Path | None = None,
    repo: str = "",
    issue_number: int | None = None,
    opener=None,
) -> dict:
    """Procesa, deduplica y valida la aportación; escribe el archivo solo si validar.py pasa."""
    preguntas_dir = preguntas_dir.resolve()
    if not preguntas_dir.is_dir():
        raise ValueError(f"No existe la carpeta de preguntas: {preguntas_dir}")

    valid_course, valid_subject, slug, safe_rel = resolve_bank_path(
        preguntas_dir, curso, asignatura, banco
    )
    raw_text = extract_payload(preguntas, repo=repo, opener=opener)
    text = strip_wrapping_fence(raw_text)
    if not text.strip():
        raise ValueError("El archivo de preguntas está vacío.")

    if importar_aiken.looks_like_aiken(text):
        source_format = "aiken"
        converted = importar_aiken.convert_aiken(text, title=titulo, dedupe=True)
        settings, parsed_questions, warnings = test_app.parse_text(converted, source=f"{slug}.txt")
        if warnings or not parsed_questions:
            details = "\n".join(warnings[:20]) or "No se encontraron preguntas válidas."
            raise ValueError(f"Error tras convertir el banco Aiken:\n{details}")
    else:
        source_format = "canonical"
        settings, parsed_questions, warnings = test_app.parse_text(text, source=f"{slug}.txt")
        if warnings or not parsed_questions:
            details = "\n".join(warnings[:20]) or "No se encontraron preguntas válidas."
            raise ValueError(f"El archivo no cumple el formato del simulador:\n{details}")
        parsed_questions = [ensure_verification_tag(q) for q in parsed_questions]
        if titulo.strip():
            settings["titulo"] = titulo.strip()

    existing_inventory = validar.inventory(preguntas_dir)
    existing_fps = {validar.fingerprint(q) for _, q in existing_inventory}
    new_questions: list[test_app.Question] = []
    skipped_duplicates = 0
    for question in parsed_questions:
        fp = validar.fingerprint(question)
        if fp in existing_fps:
            skipped_duplicates += 1
            continue
        existing_fps.add(fp)
        new_questions.append(question)

    if not new_questions:
        raise ValueError(
            "Todas las preguntas enviadas ya existen en el catálogo; no hay preguntas nuevas que añadir."
        )

    target_path = preguntas_dir / safe_rel
    existed = target_path.is_file()
    if existed:
        existing_text = _read_existing_text(target_path)
        existing_bank = test_app.load_bank(target_path)
        if existing_bank.warnings:
            details = "\n".join(existing_bank.warnings[:20])
            raise ValueError(f"El banco existente {safe_rel.as_posix()} contiene errores previos:\n{details}")
        final_content = _append_to_existing(existing_text, existing_bank.questions, new_questions)
    else:
        final_content = format_questions(new_questions, settings=settings)

    validation_base = base_dir.resolve() if base_dir is not None else preguntas_dir
    with tempfile.TemporaryDirectory(prefix="validar-banco-") as stage:
        staged_preguntas = Path(stage) / "preguntas"
        shutil.copytree(preguntas_dir, staged_preguntas)
        staged_target = staged_preguntas / safe_rel
        staged_target.parent.mkdir(parents=True, exist_ok=True)
        staged_target.write_text(final_content, encoding="utf-8", newline="\n")
        validar.validate(staged_preguntas, base=validation_base)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(final_content, encoding="utf-8", newline="\n")

    repo_rel_path = f"{preguntas_dir.name}/{safe_rel.as_posix()}"
    action = "updated" if existed else "created"
    verb = "Actualizar" if existed else "Añadir"
    branch_id = str(issue_number) if issue_number is not None else "manual"
    branch = f"aportacion/{branch_id}-{slug}"
    pr_title = f"{verb} banco {slug} ({valid_subject})"

    body_lines = []
    if issue_number is not None:
        body_lines.append(f"Closes #{issue_number}")
        body_lines.append("")
    body_lines.extend(
        [
            f"Aportación generada automáticamente para revisión de @DavidCOAlmagro.",
            "",
            f"- **Curso:** {valid_course}",
            f"- **Asignatura:** {valid_subject}",
            f"- **Archivo:** `{repo_rel_path}` ({'actualizado' if existed else 'nuevo'})",
            f"- **Formato de entrada:** {source_format}",
            f"- **Preguntas nuevas añadidas:** {len(new_questions)}",
            f"- **Duplicadas omitidas:** {skipped_duplicates}",
            "",
            "Las preguntas sin etiqueta previa se han marcado como `Verificación: sin revisar` y pasan `validar.py --base`.",
        ]
    )

    return {
        "action": action,
        "path": repo_rel_path,
        "relative_path": safe_rel.as_posix(),
        "course": valid_course,
        "subject": valid_subject,
        "bank": slug,
        "format": source_format,
        "added": len(new_questions),
        "skipped_duplicates": skipped_duplicates,
        "issue_number": issue_number,
        "branch": branch,
        "pr_title": pr_title,
        "pr_body": "\n".join(body_lines) + "\n",
    }


def read_aportadores(path: Path) -> set[str]:
    """Lee la lista de usuarios de GitHub autorizados (uno por línea, # para comentarios)."""
    users = set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.split("#", 1)[0].strip().lstrip("@")
        if line:
            users.add(line.casefold())
    return users


def check_aportador(issue: dict, aportadores: Path) -> None:
    """Rechaza la issue si su autor no está en la lista de aportadores autorizados."""
    allowed = read_aportadores(aportadores)
    author = ((issue.get("user") or {}).get("login") or "").casefold()
    if not author or author not in allowed:
        raise ValueError(
            "Solo pueden aportar bancos por issue las personas de la lista de aportadores "
            f"({aportadores.as_posix()}). Pide a David que te añada o abre una PR a mano."
        )


def process_event_file(
    event_path: Path,
    *,
    preguntas_dir: Path = Path("preguntas"),
    base_dir: Path | None = None,
    opener=None,
    aportadores: Path | None = None,
) -> dict:
    event = json.loads(event_path.read_text(encoding="utf-8"))
    issue = event.get("issue") or {}
    if aportadores is not None:
        check_aportador(issue, aportadores)
    fields = parse_issue_body(issue.get("body") or "")
    repo = (event.get("repository") or {}).get("full_name") or ""
    issue_number = issue.get("number")
    return process_submission(
        curso=fields["curso"],
        asignatura=fields["asignatura"],
        banco=fields["banco"],
        titulo=fields["titulo"],
        preguntas=fields["preguntas"],
        preguntas_dir=preguntas_dir,
        base_dir=base_dir,
        repo=repo,
        issue_number=issue_number,
        opener=opener,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", type=Path, help="Ruta al JSON del evento de GitHub (por defecto GITHUB_EVENT_PATH)")
    parser.add_argument("--body-file", type=Path, help="Archivo Markdown con el cuerpo de la issue")
    parser.add_argument("--curso", help="Curso (1.º, 2.º, 3.º, 4.º, Optativas)")
    parser.add_argument("--asignatura", help="Nombre de la asignatura")
    parser.add_argument("--banco", help="Nombre del archivo sin .txt")
    parser.add_argument("--titulo", default="", help="Título opcional para @titulo")
    parser.add_argument("--preguntas", type=Path, help="Archivo de preguntas (o stdin si se omite en modo CLI)")
    parser.add_argument("--issue-number", type=int, help="Número de issue asociada")
    parser.add_argument("--repo", default="", help="Repositorio owner/name para adjuntos")
    parser.add_argument("--preguntas-dir", type=Path, default=Path("preguntas"), help="Carpeta raíz de preguntas")
    parser.add_argument("--base-dir", type=Path, help="Carpeta base de preguntas para validar --base")
    parser.add_argument("--summary-json", type=Path, help="Ruta donde escribir el resumen JSON")
    parser.add_argument("--aportadores", type=Path,
                        help="Lista de usuarios autorizados; si se indica, la issue debe ser de uno de ellos")
    args = parser.parse_args(argv)

    try:
        if args.curso or args.asignatura or args.banco:
            if not (args.curso and args.asignatura and args.banco):
                raise ValueError("En modo CLI indica --curso, --asignatura y --banco.")
            payload = (
                args.preguntas.read_text(encoding="utf-8-sig")
                if args.preguntas
                else sys.stdin.read()
            )
            summary = process_submission(
                curso=args.curso,
                asignatura=args.asignatura,
                banco=args.banco,
                titulo=args.titulo,
                preguntas=payload,
                preguntas_dir=args.preguntas_dir,
                base_dir=args.base_dir,
                repo=args.repo,
                issue_number=args.issue_number,
            )
        elif args.body_file:
            fields = parse_issue_body(args.body_file.read_text(encoding="utf-8-sig"))
            summary = process_submission(
                curso=fields["curso"],
                asignatura=fields["asignatura"],
                banco=fields["banco"],
                titulo=fields["titulo"],
                preguntas=fields["preguntas"],
                preguntas_dir=args.preguntas_dir,
                base_dir=args.base_dir,
                repo=args.repo,
                issue_number=args.issue_number,
            )
        else:
            event_path = args.event or (
                Path(os.environ["GITHUB_EVENT_PATH"]) if os.environ.get("GITHUB_EVENT_PATH") else None
            )
            if event_path is None:
                raise ValueError("Indica --event, --body-file o los parámetros --curso/--asignatura/--banco.")
            summary = process_event_file(
                event_path,
                preguntas_dir=args.preguntas_dir,
                base_dir=args.base_dir,
                aportadores=args.aportadores,
            )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(error, file=sys.stderr)
        return 1

    encoded = json.dumps(summary, ensure_ascii=False, indent=2)
    if args.summary_json:
        args.summary_json.parent.mkdir(parents=True, exist_ok=True)
        args.summary_json.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
