"""Cifra un archivo grande para servirlo desde el catálogo privado.

Formato binario: AIMAFILE1 + salt(16) + iteraciones(4) + iv(12) + AES-256-GCM.
La web lo descarga y lo descifra en el navegador con la misma contraseña de
los bancos privados.
"""
import argparse
import getpass
import hashlib
import os
import struct
from pathlib import Path

MAGIC = b"AIMAFILE1"
AAD = b"aima.pdf"
ITERATIONS = 600_000


def derive_key(password, salt, iterations):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, dklen=32)


def encrypt_file(data, password, iterations=ITERATIONS):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt, iv = os.urandom(16), os.urandom(12)
    ciphertext = AESGCM(derive_key(password, salt, iterations)).encrypt(iv, data, AAD)
    return MAGIC + salt + struct.pack(">I", iterations) + iv + ciphertext


def decrypt_file(blob, password):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 32:
        raise ValueError("El archivo cifrado no tiene el formato esperado.")
    start = len(MAGIC)
    salt = blob[start:start + 16]
    iterations = struct.unpack(">I", blob[start + 16:start + 20])[0]
    iv = blob[start + 20:start + 32]
    ciphertext = blob[start + 32:]
    key = derive_key(password, salt, iterations)
    try:
        return AESGCM(key).decrypt(iv, ciphertext, AAD)
    except InvalidTag as error:
        raise ValueError("Contraseña incorrecta.") from error


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("archivo", type=Path)
    parser.add_argument("salida", type=Path)
    args = parser.parse_args()
    password = os.environ.get("PRIVADO_PASSWORD")
    if not password:
        password = getpass.getpass("Contraseña: ")
        if password != getpass.getpass("Repite la contraseña: "):
            parser.exit(1, "Las contraseñas no coinciden.\n")
    if len(password) < 6:
        parser.exit(1, "Usa al menos 6 caracteres.\n")
    data = args.archivo.read_bytes()
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_bytes(encrypt_file(data, password))
    print(f"{args.archivo} cifrado en {args.salida} ({args.salida.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
