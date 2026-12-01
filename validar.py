"""Valida bancos y pide metadatos de procedencia en las aportaciones nuevas."""
import argparse
import collections
import re
from pathlib import Path

from catalogo import build_catalog
from test_app import load_bank


def normal(text):
    return " ".join(text.casefold().split())


def inventory(root):
    result = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"No se admiten enlaces simbólicos en los bancos: {path}")
        if path.is_dir():
            continue
        if path.suffix.lower() not in {".txt", ".png", ".gif"}:
            raise ValueError(f"Archivo no admitido en los bancos: {path}")
        if path.suffix.lower() == ".txt":
            for question in load_bank(path).questions:
                result.append((path.relative_to(root).as_posix(), question))
    return result


def fingerprint(question):
    return normal(question.text), tuple(sorted(map(normal, question.options)))


def revision(path, question):
    return path, question.key, question.correct, question.explanation, question.topic


def validate(root, base=None):
    if root.is_symlink():
        raise ValueError("La carpeta de preguntas no puede ser un enlace simbólico.")
    current = inventory(root)
    build_catalog(root)
    if base is None:
        bad = [path for path, _ in current if len(Path(path).parts) != 3]
        if bad:
            raise ValueError("\n".join(
                f"{path}: cada banco debe estar en preguntas/<curso>/<asignatura>/<banco>.txt"
                for path in bad[:20]))
        return len(current)
    previous = inventory(base)
    old_paths = {path for path, _ in previous}
    errors = [
        f"{path}: cada banco nuevo debe estar en preguntas/<curso>/<asignatura>/<banco>.txt"
        for path, _ in current
        if path not in old_paths and len(Path(path).parts) != 3
    ]
    unchanged = {revision(path, q) for path, q in previous}
    duplicates = collections.Counter(fingerprint(q) for _, q in current)
    old_duplicates = collections.Counter(fingerprint(q) for _, q in previous)
    for path, q in current:
        place = f"{path}:{q.line}"
        key = fingerprint(q)
        if duplicates[key] > max(1, old_duplicates[key]):
            errors.append(f"{place}: hay otra pregunta con el mismo enunciado y opciones")
        if revision(path, q) in unchanged:
            continue
        check = re.search(r"^Verificación:[ \t]*(comprobada|deducida por IA|sin revisar)[ \t]*$", q.explanation,
                          flags=re.MULTILINE | re.IGNORECASE)
        if not check:
            errors.append(f"{place}: indica Verificación: comprobada, deducida por IA o sin revisar")
        # Las preguntas «sin revisar» pueden venir sin fuente ni explicación completa: las revisa quien
        # mantiene el catálogo, y al marcarlas como comprobadas se les exige lo de abajo.
        elif check.group(1).lower() != "sin revisar":
            if not re.search(r"^Fuente:[ \t]*\S", q.explanation, flags=re.MULTILINE):
                errors.append(f"{place}: falta Fuente:")
            # La explicación debe decir por qué es mala cada opción incorrecta («a) Incorrecta. …»)
            for number in range(len(q.options)):
                letter = chr(ord("a") + number)
                if number not in q.correct and not re.search(
                        rf"^[ \t]*{letter}\)[ \t]*Incorrect[ao]\b", q.explanation, flags=re.MULTILINE | re.IGNORECASE):
                    errors.append(f"{place}: la explicación debe decir por qué es incorrecta la opción {letter}) "
                                  f"(una línea que empiece por «{letter}) Incorrecta.»)")
    if errors:
        raise ValueError("\n".join(errors))
    return len(current)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("questions", type=Path)
    parser.add_argument("--base", type=Path)
    args = parser.parse_args()
    try:
        count = validate(args.questions, args.base)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"{count} preguntas comprobadas")
