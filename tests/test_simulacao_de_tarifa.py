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

        for tariff, expected in [("0", 0), ("0.10", 0.02), ("1000", 100), ("01000.000", 100), ("999.999999999999999999999999999999", 100)]:
            command = run("--simulate-tariff", scenario, tariff)
            assert command.returncode == 0, (tariff, command.stderr)
            assert json.loads(command.stdout)["novo"]["custoTotal"] == expected

        for tariff in ["-0.1", "1000.01", "01000.000000000000000000000000000001", "0,3", "1e2", "abc"]:
            command = run("--simulate-tariff", scenario, tariff)
            assert command.returncode == 2 and not command.stdout, tariff
            assert "tarifa" in command.stderr.lower(), command.stderr

        assert scenario.read_bytes() == original


if __name__ == "__main__":
    main(sys.argv[1:])
