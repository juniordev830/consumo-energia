"""Verifica validação, orçamento e comparação na CLI real."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = sys.argv[1:]
sys.argv[1:] = []


class ComparacaoEntradaTest(unittest.TestCase):
    def test_serie_dias_concilia_estimativas_sem_identificadores(self):
        with tempfile.TemporaryDirectory() as directory:
            scenario = Path(directory, "cenario.json")
            source = json.dumps({"tarifaPorKwh": 0.55, "aparelhos": [
                {"nome": "Carga ficticia A", "watts": 10, "horasPorDia": 1, "dias": 2},
                {"nome": "Carga ficticia B", "watts": 10, "horasPorDia": 1, "dias": 3},
            ]})
            scenario.write_text(source)
            def run(*args):
                return subprocess.run([*CLI, *args], capture_output=True, text=True, timeout=20)
            result = run("--days-series", scenario, "1", "4")
            self.assertEqual(result.returncode, 0, result.stderr)
            rows = json.loads(result.stdout)
            self.assertEqual([r["dias"] for r in rows], [1, 2, 3, 4])
            for row in rows:
                single = run("--simulate-all-days", scenario, str(row["dias"]), "--somente-totais")
                self.assertEqual(single.returncode, 0, single.stderr)
                self.assertEqual(set(row), {"dias", "totalKwh", "custoTotal"})
                self.assertEqual({k: v for k, v in row.items() if k != "dias"},
                                 json.loads(single.stdout)["novo"])
            self.assertEqual(rows[0]["custoTotal"], 0.02)
            self.assertEqual(rows[1]["custoTotal"], 0.02)
            self.assertEqual(scenario.read_text(), source)

    def test_serie_dias_limites_e_validacao_integral(self):
        with tempfile.TemporaryDirectory() as directory:
            scenario = Path(directory, "cenario.json")
            source = '{"tarifaPorKwh":0,"aparelhos":[{"nome":"Ficticio","watts":100,"horasPorDia":0,"dias":31}]}'
            scenario.write_text(source)
            def run(*args):
                return subprocess.run([*CLI, "--days-series", scenario, *args],
                                      capture_output=True, text=True, timeout=20)
            valid = run("31", "31")
            self.assertEqual(valid.returncode, 0, valid.stderr)
            self.assertEqual(json.loads(valid.stdout), [{"dias":31,"totalKwh":0,"custoTotal":0}])
            for args in [("0","1"), ("1","32"), ("2","1"), ("1.0","2"), ("+1","2"), ("1","2","--somente-totais")]:
                with self.subTest(args=args):
                    invalid = run(*args)
                    self.assertEqual((invalid.returncode, invalid.stdout), (2, ""))
            self.assertEqual(scenario.read_text(), source)
            scenario.write_text(source.replace('"dias":31', '"dias":32'))
            invalid = run("1", "2")
            self.assertEqual((invalid.returncode, invalid.stdout), (2, ""))
            self.assertIn("dias invalidos", invalid.stderr)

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

    def test_erros_nao_repetem_nomes_ou_chaves_privadas(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory, "entrada.json")
            valid = '{"tarifaPorKwh":1,"aparelhos":[{"nome":"PRIVATE_FIXTURE","watts":100,"horasPorDia":1,"dias":1}]}'
            duplicate_device = valid.replace(']}', ',{"nome":"PRIVATE_FIXTURE","watts":10,"horasPorDia":1,"dias":1}]}')
            duplicate_key = valid.replace('"tarifaPorKwh":1', '"PRIVATE_FIXTURE":1,"PRIVATE_FIXTURE":2,"tarifaPorKwh":1')
            malformed = valid.replace('"tarifaPorKwh":1', '"PRIVATE_FIXTURE": invalid,"tarifaPorKwh":1')
            for payload in (duplicate_device, duplicate_key, malformed):
                file.write_text(payload)
                for mode in ([str(file)], ["--validate", str(file)], ["--compare", str(file), str(file)]):
                    with self.subTest(payload=payload, mode=mode[0]):
                        result = subprocess.run([*CLI, *mode], capture_output=True, text=True, timeout=20)
                        self.assertEqual((result.returncode, result.stdout), (2, ""))
                        self.assertNotIn("PRIVATE_FIXTURE", result.stderr)
                        self.assertEqual(file.read_text(), payload)

    def test_nomes_e_filtros_rejeitam_controles_sem_divulgar_entrada(self):
        with tempfile.TemporaryDirectory() as directory:
            scenario = Path(directory, "cenario.json")
            name = "Carga fictícia 👩‍🔧"

            def payload(value):
                return json.dumps({"tarifaPorKwh": 1, "aparelhos": [
                    {"nome": value, "watts": 100, "horasPorDia": 1, "dias": 1}
                ]}, ensure_ascii=True)

            valid = payload(name)
            scenario.write_text(valid)
            result = subprocess.run([*CLI, scenario], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["aparelhos"][0]["nome"], name)

            # Controls are checked before trimming; ZWJ in valid names remains allowed.
            for control in ("\x1b", "\x7f", "\x85", "\t", "\u061c", "\u200f",
                            "\u2028", "\u202e", "\u2066", "\u2069"):
                source = payload(control + "PRIVATE_FIXTURE")
                scenario.write_text(source)
                for args in ([scenario], ["--validate", scenario],
                             [scenario, "--somente-totais"]):
                    with self.subTest(control=repr(control), mode=args[0]):
                        result = subprocess.run([*CLI, *args], capture_output=True,
                                                text=True, timeout=20)
                        self.assertEqual((result.returncode, result.stdout), (2, ""))
                        self.assertIn("nome", result.stderr.lower())
                        self.assertNotIn("PRIVATE_FIXTURE", result.stderr)
                        self.assertEqual(scenario.read_text(), source)

                scenario.write_text(valid)
                for args in (["--simulate", scenario, control + name, "2"],
                             ["--budget-usage", scenario, control + name, "1"]):
                    with self.subTest(control=repr(control), mode=args[0]):
                        result = subprocess.run([*CLI, *args], capture_output=True,
                                                text=True, timeout=20)
                        self.assertEqual((result.returncode, result.stdout), (2, ""))
                        self.assertIn("Nome do aparelho invalido", result.stderr)
                        self.assertNotIn(name, result.stderr)
                        self.assertEqual(scenario.read_text(), valid)

    def test_nomes_sem_conteudo_grafico_sao_recusados(self):
        with tempfile.TemporaryDirectory() as directory:
            scenario = Path(directory, "cenario.json")

            def source(name):
                return json.dumps({"tarifaPorKwh": 1, "aparelhos": [
                    {"nome": name, "watts": 100, "horasPorDia": 1, "dias": 1}
                ]})

            for name in ("\u200b", "\u2060\u00ad", "\u0301\ufe0f", " \u200d "):
                payload = source(name)
                scenario.write_text(payload)
                for args in ([scenario], ["--validate", scenario],
                             ["--compare", scenario, scenario],
                             [scenario, "--somente-totais"]):
                    with self.subTest(name=repr(name), mode=args[0]):
                        result = subprocess.run([*CLI, *args], capture_output=True,
                                                text=True, timeout=20)
                        self.assertEqual((result.returncode, result.stdout), (2, ""))
                        self.assertIn("nome", result.stderr.lower())
                        self.assertEqual(scenario.read_text(), payload)

            for name in ("A\u0301", "Carga fictícia 👩‍🔧", "مسار", "123", "!"):
                payload = source(name)
                scenario.write_text(payload)
                result = subprocess.run([*CLI, scenario], capture_output=True,
                                        text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["aparelhos"][0]["nome"], name)
                self.assertEqual(scenario.read_text(), payload)

            payload = source("Carga ficticia")
            scenario.write_text(payload)
            for name in ("\u200b", "\u0301"):
                for args in (["--simulate", scenario, name, "2"],
                             ["--budget-usage", scenario, name, "1"]):
                    result = subprocess.run([*CLI, *args], capture_output=True,
                                            text=True, timeout=20)
                    self.assertEqual((result.returncode, result.stdout), (2, ""))
                    self.assertIn("Nome do aparelho invalido", result.stderr)
                    self.assertEqual(scenario.read_text(), payload)

    def test_rejeita_links_sem_ler_o_destino(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            original = root / "original"
            original.mkdir()
            scenario = original / "cenario.json"
            source = '{"tarifaPorKwh":1,"aparelhos":[{"nome":"PRIVATE_FIXTURE","watts":100,"horasPorDia":1,"dias":1}]}'
            scenario.write_text(source)
            file_link = root / "link.json"
            directory_link = root / "link-dir"
            broken_link = root / "broken.json"
            try:
                file_link.symlink_to(scenario)
                directory_link.symlink_to(original, target_is_directory=True)
                broken_link.symlink_to(root / "missing.json")
            except (NotImplementedError, OSError) as error:
                self.skipTest(f"Links indisponiveis nesta plataforma: {type(error).__name__}")

            for link in (file_link, directory_link / scenario.name, broken_link):
                for args in ([link], ["--validate", link],
                             ["--compare", link, scenario], ["--compare", scenario, link]):
                    with self.subTest(link=link.name, args=args[0]):
                        result = subprocess.run([*CLI, *map(str, args)],
                                                capture_output=True, text=True, timeout=20)
                        self.assertEqual((result.returncode, result.stdout), (2, ""))
                        self.assertIn("link", result.stderr.lower())
                        self.assertNotIn("PRIVATE_FIXTURE", result.stderr)
                        self.assertNotIn(str(root), result.stderr)
                        self.assertEqual(scenario.read_text(), source)

            ordinary = subprocess.run([*CLI, "--validate", scenario],
                                      capture_output=True, text=True, timeout=20)
            self.assertEqual((ordinary.returncode, ordinary.stdout, ordinary.stderr), (0, "", ""))

    def test_parent_navigation_checks_original_components(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scenario = root / "cenario.json"
            source = '{"tarifaPorKwh":1,"aparelhos":[{"nome":"PRIVATE_FIXTURE","watts":100,"horasPorDia":1,"dias":1}]}'
            scenario.write_text(source)
            (root / "ordinary-file").write_text("fixture")
            (root / "ordinary-directory").mkdir()
            (root / "other").mkdir()
            invalid_parts = ["missing-directory", "ordinary-file"]
            try:
                (root / "linked-directory").symlink_to(root / "other", target_is_directory=True)
                invalid_parts.append("linked-directory")
            except (OSError, NotImplementedError):
                pass  # Existing link-focused test reports skipped platform coverage.
            for part in invalid_parts:
                path = root / part / ".." / scenario.name
                for args in ([path], ["--validate", path], ["--compare", scenario, path]):
                    with self.subTest(part=part, mode=args[0]):
                        result = subprocess.run([*CLI, *args], capture_output=True,
                                                text=True, timeout=20)
                        self.assertEqual((result.returncode, result.stdout), (2, ""))
                        self.assertNotIn("PRIVATE_FIXTURE", result.stderr)
                        self.assertNotIn(str(root), result.stderr)
                        self.assertEqual(scenario.read_text(), source)

            valid = root / "ordinary-directory" / ".." / scenario.name
            result = subprocess.run([*CLI, "--validate", valid], capture_output=True,
                                    text=True, timeout=20)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    @unittest.skipUnless(sys.platform.startswith("linux"), "Verificacao de tipos no Linux")
    def test_rejeita_objetos_especiais_sem_abrir(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scenario = root / "cenario.json"
            source = '{"tarifaPorKwh":1,"aparelhos":[{"nome":"Ficticio","watts":100,"horasPorDia":1,"dias":1}]}'
            scenario.write_text(source)
            fifo = root / "private-fifo.json"
            os.mkfifo(fifo)
            special = fifo
            for args in ([special], ["--validate", special],
                         ["--compare", special, scenario], ["--compare", scenario, special]):
                with self.subTest(special=special.name, mode=args[0]):
                    result = subprocess.run([*CLI, *map(str, args)],
                                            capture_output=True, text=True, timeout=2)
                    self.assertEqual((result.returncode, result.stdout), (2, ""))
                    self.assertIn("arquivo JSON regular", result.stderr)
                    self.assertNotIn(str(root), result.stderr)
                    self.assertNotIn(special.name, result.stderr)
                    self.assertEqual(scenario.read_text(), source)

    def test_utf8_invalido_nao_expoe_bytes_ou_posicao(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "cenario.json")
            payload = b'{"tarifaPorKwh":1,"aparelhos":[{"nome":"PRIVATE_FIXTURE\xff","watts":100,"horasPorDia":1,"dias":1}]}'
            path.write_bytes(payload)
            for args in ([path], ["--validate", path], ["--compare", path, path]):
                with self.subTest(args=args[0]):
                    result = subprocess.run([*CLI, *map(str, args)],
                                            capture_output=True, text=True, timeout=20)
                    self.assertEqual((result.returncode, result.stdout), (2, ""))
                    self.assertIn("UTF-8", result.stderr)
                    self.assertNotIn("[FF]", result.stderr)
                    self.assertNotIn("PRIVATE_FIXTURE", result.stderr)
                    self.assertNotIn("index", result.stderr)
                    self.assertEqual(path.read_bytes(), payload)

    def test_limites_numericos_antes_do_arredondamento_decimal(self):
        with tempfile.TemporaryDirectory() as directory:
            scenario = Path(directory, "cenario.json")
            base = '{"tarifaPorKwh":T,"aparelhos":[{"nome":"Carga ficticia","watts":W,"horasPorDia":H,"dias":1}]}'
            cases = [
                ("1000.000000000000000000000000000001", "100", "1", 2),
                ("1.000000000000000000000000000000001e3", "100", "1", 2),
                ("1", "1000000.000000000000000000000000001", "1", 2),
                ("1", "100", "24.000000000000000000000000000001", 2),
                ("1", "100", "2.400000000000000000000000000001e1", 2),
                ("-1e-100", "100", "1", 2),
                ("1", "100", "-1e-100", 2),
                ("1e3", "1e6", "24.000", 0),
                ("0", "100", "0", 0),
                ("999.999999999999999999999999999999", "100", "23.999999999999999999999999999999", 0),
            ]
            for tariff, watts, hours, code in cases:
                with self.subTest(tariff=tariff, watts=watts, hours=hours):
                    source = base.replace("T", tariff).replace("W", watts).replace("H", hours)
                    scenario.write_text(source)
                    result = subprocess.run([*CLI, "--validate", scenario],
                                            capture_output=True, text=True, timeout=20)
                    self.assertEqual((result.returncode, result.stdout), (code, ""))
                    if code:
                        self.assertNotIn("Carga ficticia", result.stderr)
                    self.assertEqual(scenario.read_text(), source)

    def test_centavos_arredondados_uma_vez_e_minutos_exatos(self):
        # All values are synthetic. A half-cent must not shift when an exact
        # number of minutes is first represented as a repeating decimal hour.
        from decimal import Decimal
        with tempfile.TemporaryDirectory() as directory:
            scenario = Path(directory, "cenário.json")

            def run(source, *args):
                scenario.write_text(source, encoding="utf-8")
                result = subprocess.run([*CLI, *args], capture_output=True,
                                        text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(scenario.read_text(encoding="utf-8"), source)
                return json.loads(result.stdout, parse_float=Decimal)

            base = '{"tarifaPorKwh":1,"aparelhos":[{"nome":"Carga ficticia","watts":@W@,"horasPorDia":@H@,"dias":@D@}]}'
            def payload(watts, hours, days):
                return base.replace("@W@", watts).replace("@H@", hours).replace("@D@", days)

            for watts, expected in (("0.4999999999999999999999999999", "0"),
                                    ("0.5", "0.01"),
                                    ("0.5000000000000000000000000001", "0.01")):
                source = payload(watts, "10", "1")
                with self.subTest(watts=watts):
                    result = run(source, scenario)
                    self.assertEqual(result["custoTotal"], Decimal(expected))
                    self.assertEqual(result["aparelhos"][0]["custo"], Decimal(expected))
            for watts, days, minutes, expected_kwh, expected_cost in (
                ("20", "15", "0:01", "0.005", "0.01"),
                ("50", "18", "0:01", "0.015", "0.02"),
                ("50", "30", "0:01", "0.025", "0.03"),
                ("100", "1", "1:30", "0.15", "0.15"),
            ):
                source = payload(watts, "2", days)
                with self.subTest(watts=watts, days=days, minutes=minutes):
                    report = run(source, "--simulate", scenario, "Carga ficticia", minutes)["comparacao"]
                    self.assertEqual(report["novo"]["totalKwh"], Decimal(expected_kwh))
                    self.assertEqual(report["novo"]["custoTotal"], Decimal(expected_cost))
                    totals = run(source, "--simulate", scenario, "Carga ficticia", minutes, "--somente-totais")
                    self.assertEqual(totals["novo"], {"totalKwh": Decimal(expected_kwh), "custoTotal": Decimal(expected_cost)})

            source = payload("20", "1", "15").replace("]}", ',{"nome":"Outra carga ficticia","watts":10,"horasPorDia":1,"dias":1}]}')
            result = run(source, "--budget-usage", scenario, "Carga ficticia", "0.01")
            self.assertTrue(result["viavel"])
            self.assertEqual(result["minutosDiariosMaximos"], 0)
            self.assertEqual(result["custoComAjuste"], Decimal("0.01"))

            # A decimal hour strictly below one minute must not allow an
            # increase to a whole minute due to multiplication rounding.
            source = payload("20", "0.0166666666666666666666666666", "15")
            result = run(source, "--budget-usage", scenario, "Carga ficticia", "1")
            self.assertEqual(result["minutosDiariosMaximos"], 0)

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


    def test_comparacao_somente_totais_omite_detalhes(self):
        with tempfile.TemporaryDirectory() as directory:
            before, after = (Path(directory, name) for name in ("antes.json", "depois.json"))
            base = '{"tarifaPorKwh":2,"aparelhos":[{"nome":"Carga ficticia","watts":100,"horasPorDia":1,"dias":1}]}'
            before.write_text(base)
            after.write_text(base.replace('"watts":100', '"watts":50'))
            command = [*CLI, "--compare", before, after]
            def run(*flags):
                return subprocess.run([*command, *flags], capture_output=True, text=True, timeout=20)

            totals = run("--somente-totais")
            self.assertEqual(totals.returncode, 0, totals.stderr)
            self.assertEqual(json.loads(totals.stdout), {
                "anterior": {"totalKwh": 0.1, "custoTotal": 0.2},
                "novo": {"totalKwh": 0.05, "custoTotal": 0.1},
                "diferencaTotalKwh": -0.05, "diferencaTotalCusto": -0.1,
            })
            self.assertNotIn("Carga ficticia", totals.stdout)
            self.assertNotIn("tarifaPorKwh", totals.stdout)
            invalid = run("--somente-totais", "--somente-alterados")
            self.assertEqual((invalid.returncode, invalid.stdout), (2, ""))
            self.assertEqual(before.read_text(), base)


if __name__ == "__main__":
    unittest.main()
