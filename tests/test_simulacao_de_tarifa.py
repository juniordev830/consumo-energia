"""Regressão da CLI com um cenário inteiramente fictício."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main(cli):
    with tempfile.TemporaryDirectory() as directory:
        scenario = Path(directory, "ficticio.json")
        alternative = Path(directory, "alternativo.json")
        initial = {
            "tarifaPorKwh": 0.1,
            "aparelhos": [
                {"nome": name, "watts": 50, "horasPorDia": 1, "dias": 1}
                for name in ["Carga A", "Carga B"]
            ],
        }
        scenario.write_text(json.dumps(initial), encoding="utf-8")
        original = scenario.read_bytes()

        def run(*args):
            return subprocess.run([*cli, *args], capture_output=True, text=True, timeout=20)

        # The ordinary report also needs a privacy-preserving projection.
        direct = run(scenario)
        assert direct.returncode == 0, direct.stderr
        full_report = json.loads(direct.stdout)
        aggregate_direct = run(scenario, "--somente-totais")
        assert aggregate_direct.returncode == 0, aggregate_direct.stderr
        assert json.loads(aggregate_direct.stdout) == {
            key: full_report[key] for key in ("totalKwh", "custoTotal")
        }
        assert "Carga A" not in aggregate_direct.stdout
        assert "tarifaPorKwh" not in aggregate_direct.stdout
        for options in [
            (scenario, "--somente-totais", "--somente-totais"),
            (scenario, "--somente-alterados"),
            ("--validate", scenario, "--somente-totais"),
        ]:
            invalid = run(*options)
            assert invalid.returncode == 2 and not invalid.stdout, options
        damaged = Path(directory, "invalido.json")
        damaged.write_text(json.dumps({**initial, "aparelhos": [
            *initial["aparelhos"], {"nome": "Fixture privada", "watts": 0,
                                   "horasPorDia": 0, "dias": 1}
        ]}), encoding="utf-8")
        invalid = run(damaged, "--somente-totais")
        assert invalid.returncode == 2 and not invalid.stdout
        assert "Fixture privada" not in invalid.stderr
        assert scenario.read_bytes() == original

        estimate = run("--simulate-tariff", scenario, "0.3")
        assert estimate.returncode == 0, estimate.stderr
        result = json.loads(estimate.stdout)
        alternative.write_text(json.dumps({**initial, "tarifaPorKwh": 0.3}), encoding="utf-8")
        comparison = run("--compare", scenario, alternative)
        assert comparison.returncode == 0, comparison.stderr
        assert json.loads(comparison.stdout) == result
        assert result["anterior"]["totalKwh"] == result["novo"]["totalKwh"] == 0.1
        assert result["anterior"]["custoTotal"] == 0.02
        assert result["novo"]["custoTotal"] == 0.04
        assert result["diferencaTotalCusto"] == 0.02
        assert all(row["diferencaKwh"] == 0 for row in result["porAparelho"])

        # Aggregate simulation results must be shareable without naming
        # appliances, disclosing tariffs or the individual simulated hours.
        def totals(report):
            return {
                side: {key: report[side][key] for key in ("totalKwh", "custoTotal")}
                for side in ("anterior", "novo")
            } | {key: report[key] for key in ("diferencaTotalKwh", "diferencaTotalCusto")}

        aggregate = run("--simulate-tariff", scenario, "0.3", "--somente-totais")
        assert aggregate.returncode == 0, aggregate.stderr
        assert json.loads(aggregate.stdout) == totals(result)
        assert aggregate.stdout == run("--compare", scenario, alternative, "--somente-totais").stdout

        hours = run("--simulate", scenario, "Carga A", "0:30")
        assert hours.returncode == 0, hours.stderr
        aggregate_hours = run("--simulate", scenario, "Carga A", "0:30", "--somente-totais")
        assert aggregate_hours.returncode == 0, aggregate_hours.stderr
        assert json.loads(aggregate_hours.stdout) == totals(json.loads(hours.stdout)["comparacao"])
        assert "Carga A" not in aggregate_hours.stdout
        for options in [
            ("--simulate-tariff", scenario, "1001", "--somente-totais"),
            ("--simulate", scenario, "Carga A", "24:01", "--somente-totais"),
            ("--simulate", scenario, "Ausente", "1", "--somente-totais"),
            ("--simulate-tariff", scenario, "0.3", "--somente-totais", "--somente-alterados"),
        ]:
            invalid = run(*options)
            assert invalid.returncode == 2 and not invalid.stdout, options
        assert scenario.read_bytes() == original

        # Simular dias de uso mantém a tarifa, horas e demais aparelhos.
        simulated_days = run("--simulate-days", scenario, " carga a ", "31")
        assert simulated_days.returncode == 0, simulated_days.stderr
        result_days = json.loads(simulated_days.stdout)
        assert result_days["diasOriginais"] == 1 and result_days["diasSimulados"] == 31
        revised = {**initial, "aparelhos": [
            {**initial["aparelhos"][0], "dias": 31}, initial["aparelhos"][1]
        ]}
        alternative.write_text(json.dumps(revised), encoding="utf-8")
        assert result_days["comparacao"] == json.loads(run("--compare", scenario, alternative).stdout)
        assert result_days["comparacao"]["diferencaTotalKwh"] == 1.5
        assert json.loads(run("--simulate-days", scenario, "Carga A", "31", "--somente-totais").stdout) == totals(result_days["comparacao"])
        assert json.loads(run("--simulate-days", scenario, "Carga A", "1").stdout)["comparacao"]["diferencaTotalCusto"] == 0
        for invalid_days in ["0", "32", "-1", "1.5", "1e1", " 2", "999999999999"]:
            invalid = run("--simulate-days", scenario, "Carga A", invalid_days)
            assert invalid.returncode == 2 and not invalid.stdout, invalid_days
        invalid = run("--simulate-days", scenario, "Ausente", "1", "--somente-totais")
        assert invalid.returncode == 2 and not invalid.stdout
        invalid = run("--simulate-days", damaged, "Carga A", "1")
        assert invalid.returncode == 2 and not invalid.stdout
        assert scenario.read_bytes() == original

        # Compare a common hypothetical number of usage days for every appliance.
        period = run("--simulate-all-days", scenario, "31")
        assert period.returncode == 0, period.stderr
        period_report = json.loads(period.stdout)
        alternative.write_text(json.dumps({**initial, "aparelhos": [
            {**item, "dias": 31} for item in initial["aparelhos"]
        ]}), encoding="utf-8")
        assert period_report == json.loads(run("--compare", scenario, alternative).stdout)
        assert period_report["novo"]["totalKwh"] == 3.1
        private_period = run("--simulate-all-days", scenario, "31", "--somente-totais")
        assert private_period.returncode == 0, private_period.stderr
        assert json.loads(private_period.stdout) == totals(period_report)
        assert "Carga A" not in private_period.stdout
        unchanged = run("--simulate-all-days", scenario, "1", "--somente-alterados")
        assert unchanged.returncode == 0, unchanged.stderr
        assert json.loads(unchanged.stdout)["porAparelho"] == []
        for invalid_days in ["0", "32", "-1", "1.5", "1e1", " 2", "999999999999"]:
            invalid = run("--simulate-all-days", scenario, invalid_days)
            assert invalid.returncode == 2 and not invalid.stdout, invalid_days
        invalid = run("--simulate-all-days", damaged, "1", "--somente-totais")
        assert invalid.returncode == 2 and not invalid.stdout
        invalid = run("--simulate-all-days", scenario, "1", "--somente-totais", "--somente-alterados")
        assert invalid.returncode == 2 and not invalid.stdout
        assert scenario.read_bytes() == original

        for tariff, expected in [("0", 0), ("0.10", 0.02), ("1000", 100), ("01000.000", 100), ("999.999999999999999999999999999999", 100)]:
            command = run("--simulate-tariff", scenario, tariff)
            assert command.returncode == 0, (tariff, command.stderr)
            assert json.loads(command.stdout)["novo"]["custoTotal"] == expected

        for tariff in ["-0.1", "1000.01", "01000.000000000000000000000000000001", "0,3", "1e2", "abc"]:
            command = run("--simulate-tariff", scenario, tariff)
            assert command.returncode == 2 and not command.stdout, tariff
            assert "tarifa" in command.stderr.lower(), command.stderr

        assert scenario.read_bytes() == original

        mixed = Path(directory, "misto.json")
        mixed.write_text(json.dumps({
            **initial,
            "aparelhos": [
                initial["aparelhos"][0],
                {"nome": "Desligado", "watts": 50, "horasPorDia": 0, "dias": 1},
                {"nome": "Mesmo centavo", "watts": 1, "horasPorDia": 1, "dias": 1},
            ],
        }), encoding="utf-8")
        full = run("--simulate-tariff", mixed, "0.3")
        assert full.returncode == 0, full.stderr
        expected = json.loads(full.stdout)
        assert len(expected["porAparelho"]) == 3
        filtered = run("--simulate-tariff", mixed, "0.3", "--somente-alterados")
        assert filtered.returncode == 0, filtered.stderr
        filtered_report = json.loads(filtered.stdout)
        assert [row["nome"] for row in filtered_report["porAparelho"]] == ["Carga A"]
        assert filtered_report["porAparelho"][0]["diferencaCusto"] == 0.01
        assert filtered_report == {
            **expected,
            "porAparelho": [row for row in expected["porAparelho"] if row["nome"] == "Carga A"],
        }
        assert filtered_report["anterior"]["custoTotal"] == 0.01
        assert filtered_report["novo"]["custoTotal"] == 0.02

        same_tariff = run("--simulate-tariff", mixed, "0.1", "--somente-alterados")
        assert same_tariff.returncode == 0, same_tariff.stderr
        unchanged = json.loads(same_tariff.stdout)
        assert unchanged["porAparelho"] == [] and unchanged["diferencaTotalCusto"] == 0
        assert unchanged["anterior"] == unchanged["novo"]

        invalid = run("--simulate-tariff", mixed, "-1", "--somente-alterados")
        assert invalid.returncode == 2 and not invalid.stdout
        assert "tarifa" in invalid.stderr.lower(), invalid.stderr
        unknown_flag = run("--simulate-tariff", mixed, "0.3", "--outra-opcao")
        assert unknown_flag.returncode == 2 and not unknown_flag.stdout


if __name__ == "__main__":
    main(sys.argv[1:])
