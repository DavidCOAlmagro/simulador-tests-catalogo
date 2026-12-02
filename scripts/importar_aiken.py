#!/usr/bin/env python3
"""Convierte bancos en formato Aiken al formato del simulador sin dependencias externas."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path
import re
import sys
import unicodedata

ID_RE = re.compile(r"[A-Z0-9]+(?:\s*-\s*L\d+)?\s*-\s*Q\d+", re.I)
BRACKET_ID_RE = re.compile(r"^\[([^\]\n]+)\]\s*")
NOISE_RE = re.compile(r"^pregunta\s*:\s*", re.I)
AIKEN_OPTION_RE = re.compile(r"^([a-h])[.):]\s*(.*)$", re.I)
AIKEN_NUM_OPTION_RE = re.compile(r"^([1-8])[.):]\s+(.+)$")
AIKEN_ANSWER_RE = re.compile(r"^(?:ANSWER|RESPUESTA)\s*:\s*(.*)$", re.I)
INLINE_ANSWER_RE = re.compile(
    r"\s+((?:ANSWER|RESPUESTA)\s*:\s*[a-h1-8](?:\s*,\s*[a-h1-8])*)\s*$",
    re.I,
)
LEADING_ANSWER_ID_RE = re.compile(
    rf"^((?:ANSWER|RESPUESTA)\s*:\s*[a-h1-8](?:\s*,\s*[a-h1-8])*)\s+({ID_RE.pattern}\b.*)$",
    re.I,
)
LEADING_ANSWER_GAP_RE = re.compile(
    r"^((?:ANSWER|RESPUESTA)\s*:\s*[a-h1-8](?:\s*,\s*[a-h1-8])*)(?:\t| {2,})(\S.*)$",
    re.I,
)
MARKDOWN_HEADING_RE = re.compile(r"^#{1,6}\s+\S")
MARKDOWN_RULE_RE = re.compile(r"^[-*_]{3,}$")
INLINE_OPTION_MARKER_RE = re.compile(r"(^|\s)([a-h])([.):])(?=\s)", re.I)
DEFAULT_EXPLANATION = "Respuesta importada en formato Aiken, sin revisar.\nVerificación: sin revisar"


@dataclass
class AikenQuestion:
    prompt: str
    options: dict[str, str] = field(default_factory=dict)
    answer: str = ""
    topic: str = "General"
    id: str = ""
    line: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Diagnostic:
    severity: str
    code: str
    line: int
    message: str

    def __str__(self) -> str:
        return f"línea {self.line}: {self.message}"


@dataclass
class ParseResult:
    questions: list[AikenQuestion] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)

    @property
    def errors(self) -> list[Diagnostic]:
        return [item for item in self.diagnostics if item.severity == "error"]


def _strip_fences(text: str) -> str:
    """Devuelve solo las líneas fuera de bloques ``` para detectar el formato sin falsos positivos."""
    kept: list[str] = []
    fence: int | None = None
    for raw in text.removeprefix("\ufeff").splitlines():
        stripped = raw.strip()
        if fence is not None:
            if re.fullmatch(r"`{%d,}" % fence, stripped):
                fence = None
            continue
        marker = re.fullmatch(r"(`{3,})[^`]*", stripped)
        if marker:
            fence = len(marker.group(1))
            continue
        kept.append(raw)
    return "\n".join(kept)


def looks_like_aiken(text: str) -> bool:
    """Indica si el texto parece un banco en formato Aiken."""
    unfenced = _strip_fences(text)
    if re.search(r"^\s*P\s*:", unfenced, re.M) and re.search(r"^\s*R\s*:", unfenced, re.M):
        return False
    if re.search(r"^\s*(?:ANSWER|RESPUESTA)\s*:", unfenced, re.M | re.I):
        return True
    if re.search(
        r"(?:^|\s)(?:ANSWER|RESPUESTA)\s*:\s*[a-h1-8](?:\s*,\s*[a-h1-8])*\s*$",
        unfenced,
        re.M | re.I,
    ):
        return True
    return False


def split_prompt(text: str) -> tuple[str, str]:
    text = NOISE_RE.sub("", text.strip())
    match = BRACKET_ID_RE.match(text)
    if not match:
        match = re.match(rf"^({ID_RE.pattern})\s*[-–—:]?\s*", text, re.I)
    if match:
        return match.group(1).strip(), NOISE_RE.sub("", text[match.end():]).strip()
    return "", text


def normalize_topic(topic: str) -> str:
    match = re.fullmatch(r"L(\d+)", topic, re.I)
    return f"L{int(match.group(1)):02}" if match else topic


def extract_topic(identifier: str) -> str:
    if not identifier:
        return "General"
    match = re.search(r"(?:^|-\s*)(L\d+)(?:\b|$)", identifier, re.I)
    if match:
        return normalize_topic(match.group(1))
    return "General"


def normalize_stem(text: str) -> str:
    _, prompt = split_prompt(unicodedata.normalize("NFKC", text))
    return "".join(char for char in prompt.casefold() if char.isalnum())


def deduplicate(questions: list[AikenQuestion]) -> tuple[list[AikenQuestion], int]:
    """Elimina duplicados exactos manteniendo variantes con opciones o respuestas distintas."""
    unique: list[AikenQuestion] = []
    seen = set()
    for question in questions:
        key = (
            normalize_stem(question.prompt),
            tuple(
                sorted(
                    (letter, " ".join(unicodedata.normalize("NFKC", value).split()).casefold())
                    for letter, value in question.options.items()
                )
            ),
            question.answer,
        )
        if key not in seen:
            unique.append(question)
            seen.add(key)
    return unique, len(questions) - len(unique)


def split_inline_aiken(
    raw: str,
    next_letter: str = "a",
    next_line: str = "",
    has_options: bool = False,
) -> list[str]:
    """Separa opciones y respuestas Aiken escritas en una misma línea evitando falsos positivos."""
    line = raw.strip()
    if not line:
        return [raw]
    lead = LEADING_ANSWER_ID_RE.match(line) or LEADING_ANSWER_GAP_RE.match(line)
    if lead:
        return [lead.group(1).strip(), *split_inline_aiken(lead.group(2), "a", next_line, False)]

    answer_match = INLINE_ANSWER_RE.search(line)
    trailing_answer = answer_match.group(1).strip() if answer_match and answer_match.start() > 0 else ""
    body = line[:answer_match.start()].rstrip() if trailing_answer else line

    candidates = [
        (match.start() + len(match.group(1)), match.group(2).lower(), match.group(2).isupper(), match.group(3))
        for match in INLINE_OPTION_MARKER_RE.finditer(body)
    ]
    best = None
    start_letters = ("a",) if next_letter == "a" else ("a", next_letter)
    for start_ch in start_letters:
        for sep in (".", ")", ":"):
            for is_upper in (True, False):
                filtered = [c for c in candidates if c[2] == is_upper and c[3] == sep]
                starts = [
                    i
                    for i, c in enumerate(filtered)
                    if c[1] == start_ch and (start_ch == "a" or c[0] == 0)
                ]
                for si in reversed(starts):
                    seq = [filtered[si]]
                    expected = ord(start_ch) + 1
                    for c in filtered[si + 1:]:
                        if ord(c[1]) == expected:
                            seq.append(c)
                            expected += 1
                    if len(seq) >= 2:
                        if best is None or len(seq) > len(best):
                            best = seq
                        break

    if best:
        if best[0][0] > 0:
            wide_gap = bool(re.search(r"(?:\t| {2,})$", body[:best[0][0]]))
            if not trailing_answer and not wide_gap:
                best = None
        elif not trailing_answer:
            next_opt = AIKEN_OPTION_RE.fullmatch(next_line)
            if next_opt and next_opt.group(1).lower() == best[1][1]:
                best = None

    if trailing_answer and not best and not has_options and not AIKEN_OPTION_RE.fullmatch(body):
        trailing_answer = ""
    if not best and not trailing_answer:
        return [raw]

    parts: list[str] = []
    if best:
        prefix = body[:best[0][0]].strip()
        if prefix:
            parts.append(prefix)
        for idx, (pos, _, _, _) in enumerate(best):
            end = best[idx + 1][0] if idx + 1 < len(best) else len(body)
            parts.append(body[pos:end].strip())
    elif body:
        parts.append(body)
    if trailing_answer:
        parts.append(trailing_answer)
    return parts


def validate_questions(questions: list[AikenQuestion]) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    for question in questions:
        answers = [tok for tok in question.answer.split(",") if tok]
        checks = [
            (not question.prompt.strip(), "empty_prompt", "Pregunta sin enunciado"),
            (len(question.options) < 2, "too_few_options", "Se necesitan al menos 2 opciones"),
            (any(not value.strip() for value in question.options.values()), "empty_option", "Hay una opción vacía"),
            (not question.answer, "missing_answer", "Falta la línea ANSWER: o RESPUESTA:"),
            (
                bool(question.answer)
                and (
                    len(set(answers)) != len(answers)
                    or any(letter not in question.options for letter in answers)
                ),
                "invalid_answer",
                f"Respuesta no válida: {question.answer}",
            ),
        ]
        for failed, code, message in checks:
            if failed:
                diagnostics.append(Diagnostic("error", code, question.line, message))
    return diagnostics


def parse_aiken(text: str) -> ParseResult:
    """Analiza un texto en formato Aiken y devuelve preguntas y diagnósticos."""
    result = ParseResult()
    current: AikenQuestion | None = None
    target = ""
    fence: int | None = None
    numeric_options = False

    def error(code: str, line: int, message: str) -> None:
        result.diagnostics.append(Diagnostic("error", code, line, message))

    def finish() -> None:
        nonlocal current, target, numeric_options
        if current is None:
            return
        current.prompt = current.prompt.strip()
        current.options = {key: value.strip() for key, value in current.options.items()}
        result.questions.append(current)
        current, target, numeric_options = None, "", False

    def open_fence(value: str) -> None:
        nonlocal fence
        marker = re.fullmatch(r"(`{3,})[^`]*", value.strip())
        if marker:
            fence = len(marker.group(1))

    def append(raw_line: str) -> None:
        assert current is not None
        if target == "prompt":
            previous = current.prompt
            current.prompt = previous + ("\n" if previous else "") + raw_line
        else:
            previous = current.options[target]
            current.options[target] = previous + ("\n" if previous else "") + raw_line

    raw_lines = text.removeprefix("\ufeff").splitlines()
    next_nonempty = [""] * len(raw_lines)
    upcoming = ""
    for index in range(len(raw_lines) - 1, -1, -1):
        next_nonempty[index] = upcoming
        stripped = raw_lines[index].strip()
        if stripped:
            upcoming = stripped

    for index, raw in enumerate(raw_lines):
        number = index + 1
        if not fence:
            if current and current.options:
                last_key = next(reversed(current.options))
                next_letter = chr(ord(last_key) + 1) if last_key < "h" else "a"
            else:
                next_letter = "a"
            segments = split_inline_aiken(
                raw,
                next_letter,
                next_nonempty[index],
                bool(current and current.options),
            )
        else:
            segments = [raw]

        for segment in segments:
            line = segment.strip()
            if fence:
                append(segment)
                if re.fullmatch(r"`{%d,}" % fence, line):
                    fence = None
                continue
            if current and target:
                open_fence(line)
                if fence:
                    append(segment)
                    continue

            option = AIKEN_OPTION_RE.fullmatch(line)
            num_option = None
            if not option and current is not None:
                candidate = AIKEN_NUM_OPTION_RE.fullmatch(line)
                if candidate and (
                    (not current.options and candidate.group(1) == "1")
                    or (numeric_options and int(candidate.group(1)) == len(current.options) + 1)
                ):
                    num_option = candidate
            answer = AIKEN_ANSWER_RE.fullmatch(line)

            if option or num_option or answer:
                if current is None:
                    error("orphan_field", number, f"Campo sin enunciado previo: {line}")
                    continue
                if option:
                    if numeric_options and option.group(1).lower() == "a":
                        for idx, val in enumerate(current.options.values(), 1):
                            current.prompt += ("\n" if current.prompt else "") + f"{idx}. {val}"
                        current.options.clear()
                        numeric_options = False
                    target = option.group(1).lower()
                    if target in current.options:
                        error("duplicate_option", number, f"Opción repetida: {target}")
                    current.options[target] = option.group(2)
                    open_fence(option.group(2))
                elif num_option:
                    numeric_options = True
                    target = chr(ord("a") + int(num_option.group(1)) - 1)
                    current.options[target] = num_option.group(2)
                    open_fence(num_option.group(2))
                else:
                    assert answer is not None
                    if current.answer:
                        error("duplicate_answer", number, "Respuesta repetida")
                    tokens: list[str] = []
                    for raw_tok in answer.group(1).split(","):
                        tok = raw_tok.strip().rstrip(".)").lower()
                        if tok in "12345678" and len(tok) == 1:
                            tok = chr(ord("a") + int(tok) - 1)
                        if tok:
                            tokens.append(tok)
                    current.answer = ",".join(tokens)
                    target = ""
                    finish()
                continue

            if current is None and (MARKDOWN_HEADING_RE.match(line) or MARKDOWN_RULE_RE.fullmatch(line)):
                continue

            has_id = bool(line and split_prompt(line)[0])
            if line and (current is None or has_id):
                if current is not None and not current.id and not current.options and not current.answer:
                    current = None
                else:
                    finish()
                identifier, prompt = split_prompt(line)
                current = AikenQuestion(
                    prompt=prompt,
                    topic=extract_topic(identifier),
                    id=identifier,
                    line=number,
                )
                target = "prompt"
                open_fence(prompt)
            elif current and target:
                append(segment)
            elif line:
                error("unexpected_text", number, f"Texto inesperado: {line}")

    if fence and current is not None:
        error("unclosed_fence", current.line, "Bloque ``` sin cerrar")
    finish()
    result.diagnostics.extend(validate_questions(result.questions))
    return result


def _field_line(prefix: str, value: str) -> str:
    if value.lstrip().startswith("```"):
        return f"{prefix}\n{value}"
    return f"{prefix} {value}" if value else prefix


def format_canonical(questions: list[AikenQuestion], title: str = "") -> str:
    """Formatea preguntas Aiken al formato canónico del simulador."""
    lines: list[str] = []
    if title.strip():
        lines.append(f"@titulo: {title.strip()}")
    topic: str | None = None
    for question in questions:
        if question.topic != topic:
            topic = question.topic
            if lines:
                lines.append("")
            lines.append(f"T: {topic}")
            lines.append("")
        identifier = f"[{question.id}] " if question.id else ""
        lines.append(_field_line("P:", f"{identifier}{question.prompt}"))
        for letter, option in question.options.items():
            lines.append(_field_line(f"{letter})", option))
        lines.append(f"R: {question.answer}")
        lines.append(f"E: {DEFAULT_EXPLANATION}")
        lines.append("---")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def convert_aiken(text: str, title: str = "", dedupe: bool = True) -> str:
    """Convierte texto en formato Aiken a texto canónico del simulador."""
    parsed = parse_aiken(text)
    if parsed.errors:
        details = "\n".join(str(item) for item in parsed.errors[:20])
        raise ValueError(f"Errores al leer el banco Aiken:\n{details}")
    if not parsed.questions:
        raise ValueError("No se encontraron preguntas válidas en formato Aiken.")
    questions = parsed.questions
    if dedupe:
        questions, _ = deduplicate(questions)
    return format_canonical(questions, title=title)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Archivo en formato Aiken")
    parser.add_argument("-o", "--output", type=Path, help="Archivo de salida en formato del simulador")
    parser.add_argument("--titulo", default="", help="Valor de @titulo para el banco")
    parser.add_argument("--no-dedupe", action="store_true", help="No eliminar duplicados internos")
    args = parser.parse_args(argv)
    try:
        raw = args.input.read_text(encoding="utf-8-sig")
        converted = convert_aiken(raw, title=args.titulo, dedupe=not args.no_dedupe)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(converted, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(converted)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
