"""Pruebas del cifrado de archivos grandes del catálogo."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import cifrar_recurso


class RecursoTests(unittest.TestCase):
    def test_ida_y_vuelta(self):
        data = (b"%PDF-1.6\n" + bytes(range(256)) * 1000)
        blob = cifrar_recurso.encrypt_file(data, "clave123", iterations=1000)
        self.assertTrue(blob.startswith(b"AIMAFILE1"))
        self.assertNotIn(b"%PDF", blob)
        self.assertEqual(cifrar_recurso.decrypt_file(blob, "clave123"), data)

    def test_contrasena_incorrecta(self):
        blob = cifrar_recurso.encrypt_file(b"datos", "clave123", iterations=1000)
        with self.assertRaises(ValueError):
            cifrar_recurso.decrypt_file(blob, "otra-clave")

    def test_formato_invalido(self):
        with self.assertRaises(ValueError):
            cifrar_recurso.decrypt_file(b"no-es-un-archivo", "clave123")


if __name__ == "__main__":
    unittest.main()
