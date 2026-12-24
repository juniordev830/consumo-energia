"""Measure synthetic local CLI startup, parse and report, not utility bills."""
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

cli = sys.argv[1:]
with TemporaryDirectory() as tmp:
    path = Path(tmp) / "ficticio.json"
    for size in (10, 100, 500):
        data = json.dumps({"tarifaPorKwh": 1, "aparelhos": [
            {"nome": f"Carga ficticia {i}", "watts": 100, "horasPorDia": 5, "dias": 30}
            for i in range(size)]}).encode()
        path.write_bytes(data)
        times = []
        for sample in range(6):
            start = perf_counter()
            result = subprocess.check_output([*cli, str(path)], timeout=15)
            elapsed = (perf_counter() - start) * 1000
            report = json.loads(result)
            assert report["totalKwh"] == report["custoTotal"] == size * 15
            assert path.read_bytes() == data
            if sample:
                times.append(elapsed)
        print(f"{size} aparelhos: {len(data)} bytes, mediana {median(times):.2f} ms (5 execuções CLI)")
