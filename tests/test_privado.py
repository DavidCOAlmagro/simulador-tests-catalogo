"""Pruebas del cifrado de bancos privados."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from catalogo import build_catalog
from scripts import cifrar_privado

BANCO = """@titulo: Banco secreto
T: Tema 1
P: ¿Cuánto es 2+2?
a) 3
b) 4
R: b
E: Porque 2+2 es 4.
   a) Incorrecta. Es 4.
Fuente: prueba
Verificación: comprobada
"""


class CifradoTests(unittest.TestCase):
    def catalogo(self, folder):
        bank = Path(folder) / "3.º" / "Secreta" / "secreto.txt"
        bank.parent.mkdir(parents=True)
        bank.write_text(BANCO, encoding="utf-8")
        return build_catalog(Path(folder), [bank])

    def test_ida_y_vuelta(self):
        with tempfile.TemporaryDirectory() as tmp:
            catalog = self.catalogo(tmp)
        blob = cifrar_privado.encrypt_catalog(catalog, "clave123", iterations=1000)
        self.assertNotIn("secreto", json.dumps(blob))
        self.assertNotIn("2+2", json.dumps(blob))
        self.assertEqual(cifrar_privado.decrypt_catalog(blob, "clave123"), catalog)

    def test_contrasena_incorrecta(self):
        with tempfile.TemporaryDirectory() as tmp:
            catalog = self.catalogo(tmp)
        blob = cifrar_privado.encrypt_catalog(catalog, "clave123", iterations=1000)
        with self.assertRaises(ValueError):
            cifrar_privado.decrypt_catalog(blob, "otra-clave")


if __name__ == "__main__":
    unittest.main()
