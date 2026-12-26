"""Verify two archives and execute a clean, offline .NET consumer."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from package_candidate import FILES, build


class CandidateTest(unittest.TestCase):
    def test_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            a, b = root / "a.zip", root / "b.zip"
            digest = build(a)
            self.assertEqual(build(b), digest)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            with self.assertRaises(FileExistsError):
                build(a)
            clean = root / "clean"
            with ZipFile(a) as archive:
                self.assertIsNone(archive.testzip())
                manifest = json.loads(archive.read("MANIFEST.json"))
                self.assertEqual(set(archive.namelist()), set(FILES) | {"MANIFEST.json"})
                self.assertEqual(set(manifest["sha256"]), set(FILES))
                for name, checksum in manifest["sha256"].items():
                    self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), checksum)
                archive.extractall(clean)
            config = clean / "NuGet.Config"
            config.write_text("<configuration><packageSources><clear /></packageSources></configuration>")
            project = "src/ConsumoEnergia/ConsumoEnergia.csproj"
            subprocess.run(["dotnet", "restore", project, "--configfile", str(config)], cwd=clean, check=True)
            subprocess.run(["dotnet", "build", project, "-c", "Release", "--no-restore"], cwd=clean, check=True)
            cli = ["dotnet", "src/ConsumoEnergia/bin/Release/net8.0/ConsumoEnergia.dll"]
            fixture = clean / "ficticio.json"
            fixture.write_text(json.dumps({"tarifaPorKwh": 1, "aparelhos": [
                {"nome": "Carga ficticia", "watts": 100, "horasPorDia": 5, "dias": 30}]}))
            before = fixture.read_bytes()

            def run(*args):
                return subprocess.check_output([*cli, *map(str, args)], cwd=clean, timeout=15)

            self.assertIn(b"OK", run("--self-test"))
            self.assertEqual(run("--validate", fixture), b"")
            report = json.loads(run(fixture))
            self.assertEqual((report["totalKwh"], report["custoTotal"]), (15, 15))
            self.assertEqual(json.loads(run(fixture, "--somente-totais")),
                             {"totalKwh": 15, "custoTotal": 15})
            result = json.loads(run("--budget", fixture, "20", "--somente-totais"))
            self.assertEqual(result["saldoPrevisto"], 5)
            self.assertNotIn("maioresCustos", result)
            result = json.loads(run("--simulate-tariff", fixture, "2"))
            self.assertEqual(result["diferencaTotalCusto"], 15)
            self.assertEqual(fixture.read_bytes(), before)
            # Execute the same CLI regressions on the extracted application.
            tests = Path(__file__).resolve().parents[1] / "tests"
            for script in ("test_comparacao_entrada.py", "test_simulacao_de_tarifa.py"):
                subprocess.run([sys.executable, str(tests / script), *cli],
                               cwd=clean, check=True, timeout=120)
            print(f"Candidato 2x: {a.stat().st_size} bytes SHA256 {digest}")


if __name__ == "__main__":
    unittest.main()
