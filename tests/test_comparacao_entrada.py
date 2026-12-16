"""Verifica validação, orçamento e comparação na CLI real."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = sys.argv[1:]
sys.argv[1:] = []


class ComparacaoEntradaTest(unittest.TestCase):
    def test_validar_nao_emite_relatorio_nem_altera_cenario(self):
        with tempfile.TemporaryDirectory() as directory:
            scenario = Path(directory, "cenario.json")
            valid = '{"tarifaPorKwh":1,"aparelhos":[{"nome":"Ficticio","watts":100,"horasPorDia":1,"dias":1}]}'
            for source, expected, reason in [
                (valid, 0, ""),
                (valid.replace('"dias":1', '"dias":32'), 2, "dias invalidos"),
                (valid.replace('"watts":100', '"watts":100,"WATTS":50'), 2, "Campo JSON repetido"),
            ]:
                with self.subTest(expected=expected, reason=reason):
                    scenario.write_text(source)
                    result = subprocess.run([*CLI, "--validate", scenario],
                                            capture_output=True, text=True, timeout=20)
                    self.assertEqual((result.returncode, result.stdout), (expected, ""))
                    if reason:
                        self.assertIn(reason, result.stderr)
                    else:
                        self.assertEqual(result.stderr, "")
                    self.assertEqual(scenario.read_text(), source)

    def test_orcamento_somente_totais_omite_ranking(self):
        with tempfile.TemporaryDirectory() as directory:
            scenario = Path(directory, "cenario.json")
            source = '{"tarifaPorKwh":1,"aparelhos":[{"nome":"Carga ficticia","watts":100,"horasPorDia":1,"dias":1}]}'
            scenario.write_text(source)

            def budget(*args):
                return subprocess.run([*CLI, "--budget", scenario, "1.00", *args],
                                      capture_output=True, text=True, timeout=20)

            complete = budget()
            totals = budget("--somente-totais")
            self.assertEqual(complete.returncode, 0, complete.stderr)
            self.assertEqual(totals.returncode, 0, totals.stderr)
            expected = json.loads(complete.stdout)
            self.assertEqual(expected.pop("maioresCustos")[0]["nome"], "Carga ficticia")
            self.assertEqual(json.loads(totals.stdout), expected)
            self.assertNotIn("Carga ficticia", totals.stdout)
            invalid = budget("--somente-totais", "--somente-totais")
            self.assertEqual((invalid.returncode, invalid.stdout), (2, ""))
            self.assertEqual(scenario.read_text(), source)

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
            invalid_key = valid.replace('"dias":1', r'"dias\ud800":1')
            for left, right, expected, reason in [
                (invalid_key, improved, "Cenario anterior:", "Unicode"),
                (valid, invalid_key, "Cenario novo:", "Unicode"),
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
                    self.assertNotIn("Unhandled exception", result.stderr)
                    self.assertEqual(before.read_text(), left)
                    self.assertEqual(after.read_text(), right)

                    before.write_text(valid)
                    after.write_text(improved)
                    recovered = compare()
                    self.assertEqual(recovered.returncode, 0, recovered.stderr)
                    self.assertEqual(json.loads(recovered.stdout)["diferencaTotalKwh"], -0.05)
                    self.assertEqual(before.read_text(), valid)
                    self.assertEqual(after.read_text(), improved)

    def test_somente_alterados_preserva_totais_e_remove_linhas_sem_variacao(self):
        with tempfile.TemporaryDirectory() as directory:
            before, after = (Path(directory, name) for name in ("antes.json", "depois.json"))

            def write(path, tariff, loads):
                path.write_text(json.dumps({
                    "tarifaPorKwh": tariff,
                    "aparelhos": [{"nome": name, "watts": watts, "horasPorDia": hours, "dias": 1}
                                 for name, watts, hours in loads],
                }))

            write(before, 0, [("A sem mudança", 100, 1), ("B mudou kWh", 100, 1),
                              ("C removido", 100, 1), ("D parado", 100, 0)])
            write(after, 0, [("A sem mudança", 100, 1), ("B mudou kWh", 200, 1),
                             ("E adicionado", 50, 1), ("F parado", 100, 0)])

            def compare(*args):
                result = subprocess.run([*CLI, "--compare", before, after, *args],
                                        capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)
                return json.loads(result.stdout)

            full = compare()
            filtered = compare("--somente-alterados")
            full_rows = full.pop("porAparelho")
            filtered_rows = filtered.pop("porAparelho")
            self.assertEqual(filtered, full)
            self.assertEqual(len(full_rows), 6)
            self.assertEqual([row["nome"] for row in filtered_rows],
                             ["B mudou kWh", "C removido", "E adicionado"])
            self.assertTrue(all(row["diferencaCusto"] == 0 for row in filtered_rows))

            after.write_bytes(before.read_bytes())
            self.assertEqual(compare("--somente-alterados")["porAparelho"], [])

            write(before, 1, [("Só muda custo", 100, 1)])
            write(after, 2, [("Só muda custo", 100, 1)])
            row, = compare("--somente-alterados")["porAparelho"]
            self.assertEqual(row["diferencaKwh"], 0)
            self.assertEqual(row["diferencaCusto"], 0.1)


if __name__ == "__main__":
    unittest.main()
