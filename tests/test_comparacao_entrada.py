"""Testa a correção do arquivo certo usando a CLI real."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = sys.argv[1:]
sys.argv[1:] = []


class ComparacaoEntradaTest(unittest.TestCase):
    def test_recupera_comparacao_apos_corrigir_o_arquivo_indicado(self):
        with tempfile.TemporaryDirectory() as directory:
            before = Path(directory, "antes.json")
            after = Path(directory, "depois.json")
            valid = '{"tarifaPorKwh":1,"aparelhos":[{"nome":"Carga A","watts":100,"horasPorDia":1,"dias":1}]}'
            improved = valid.replace('"watts":100', '"watts":50')

            def compare():
                return subprocess.run([*CLI, "--compare", before, after],
                                      capture_output=True, text=True, timeout=20)

            missing = '{"tarifaPorKwh":1}'
            invalid = valid.replace('"dias":1', '"dias":32')
            for left, right, expected, reason in [
                (missing, improved, "Cenario anterior:", "aparelhos"),
                (valid, missing, "Cenario novo:", "aparelhos"),
                (invalid, improved, "Cenario anterior:", "dias invalidos"),
                (valid, invalid, "Cenario novo:", "dias invalidos"),
            ]:
                with self.subTest(expected=expected):
                    before.write_text(left)
                    after.write_text(right)
                    result = compare()
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(expected, result.stderr)
                    self.assertIn(reason, result.stderr)
                    self.assertEqual(before.read_text(), left)
                    self.assertEqual(after.read_text(), right)

                    before.write_text(valid)
                    after.write_text(improved)
                    recovered = compare()
                    self.assertEqual(recovered.returncode, 0, recovered.stderr)
                    self.assertEqual(json.loads(recovered.stdout)["diferencaTotalKwh"], -0.05)
                    self.assertEqual(before.read_text(), valid)
                    self.assertEqual(after.read_text(), improved)


if __name__ == "__main__":
    unittest.main()
