"""Cifra bancos privados con una contraseña para poder publicarlos sin que se lean.

Uso (en tu portátil, con los .txt en claro fuera de este repositorio):
    python scripts/cifrar_privado.py <carpeta_preguntas> "<curso>/<asignatura>" privado.enc.json

La web (Actualizar preguntas → Bancos privados) pide la contraseña y descifra
en el navegador. Formato: PBKDF2-SHA256 + AES-256-GCM.
"""
import argparse
import base64
import getpass
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from catalogo import build_catalog

ITERATIONS = 600_000


def b64(data):
    return base64.b64encode(data).decode("ascii")


def derive_key(password, salt, iterations):
    import hashlib
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, dklen=32)


def encrypt_catalog(catalog, password, iterations=ITERATIONS):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = os.urandom(16)
    iv = os.urandom(12)
    plain = json.dumps(catalog, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    data = AESGCM(derive_key(password, salt, iterations)).encrypt(iv, plain, None)
    return {"version": 1, "kdf": "PBKDF2-SHA256", "iterations": iterations,
            "salt": b64(salt), "iv": b64(iv), "data": b64(data)}


def decrypt_catalog(blob, password):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = derive_key(password, base64.b64decode(blob["salt"]), blob["iterations"])
    try:
        plain = AESGCM(key).decrypt(base64.b64decode(blob["iv"]), base64.b64decode(blob["data"]), None)
    except InvalidTag as error:
        raise ValueError("Contraseña incorrecta.") from error
    return json.loads(plain.decode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("preguntas", type=Path, help="carpeta con curso/asignatura/banco.txt")
    parser.add_argument("subcarpeta", help="p. ej. 3.º/Sistemas Inteligentes")
    parser.add_argument("salida", type=Path)
    args = parser.parse_args()
    folder = (args.preguntas / args.subcarpeta).resolve()
    if not folder.is_dir():
        parser.exit(1, f"No existe la carpeta {folder}\n")
    password = os.environ.get("PRIVADO_PASSWORD")
    if not password:
        password = getpass.getpass("Contraseña: ")
        if password != getpass.getpass("Repite la contraseña: "):
            parser.exit(1, "Las contraseñas no coinciden.\n")
    if len(password) < 6:
        parser.exit(1, "Usa al menos 6 caracteres.\n")
    try:
        catalog = build_catalog(args.preguntas, sorted(folder.rglob("*.txt")))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text(json.dumps(encrypt_catalog(catalog, password)), encoding="utf-8")
    print(f"{len(catalog['banks'])} bancos cifrados en {args.salida}")


if __name__ == "__main__":
    main()
