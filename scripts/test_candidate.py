"""Verify two archives and execute a clean, offline .NET consumer."""
import hashlib
import json
import os
from unittest.mock import patch
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

import package_candidate
from package_candidate import FILES, build


class CandidateTest(unittest.TestCase):
    def test_refuse_linked_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "private-fixture"
            original.write_bytes(b"fictional private source")
            linked = root / "README.md"
            os.link(original, linked)
            output = root / "out.zip"
            with patch.object(package_candidate, "ROOT", root), patch.object(package_candidate, "FILES", ("README.md",)):
                with self.assertRaises(ValueError):
                    build(output)
            self.assertFalse(output.exists())
            self.assertEqual(original.read_bytes(), b"fictional private source")

    def test_refuse_changed_source(self):
        for operation in ("append", "replace", "grow"):
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = root / "README.md"
                source.write_bytes(b"x" * (2 * 1024 * 1024) if operation == "grow" else b"fictional source")
                initial = source.stat()
                output = root / "out.zip"
                actual_fstat = os.fstat
                changed = False

                def mutate(fd):
                    nonlocal changed
                    info = actual_fstat(fd)
                    if not changed and os.path.samestat(initial, info):
                        changed = True
                        if operation in ("append", "grow"):
                            with source.open("ab") as stream:
                                stream.write(b" changed")
                        else:
                            replacement = root / "replacement"
                            replacement.write_bytes(b"new fictional source")
                            replacement.replace(source)
                    return info

                with patch.object(package_candidate, "ROOT", root), patch.object(package_candidate, "FILES", ("README.md",)), patch.object(os, "fstat", side_effect=mutate):
                    with self.assertRaises(ValueError):
                        build(output)
                self.assertTrue(changed)
                self.assertFalse(output.exists())

    def test_source_size_boundary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "README.md"
            limit = 2 * 1024 * 1024
            with patch.object(package_candidate, "ROOT", root), patch.object(package_candidate, "FILES", ("README.md",)):
                for size in (limit - 1, limit, limit + 1):
                    with self.subTest(size=size):
                        source.write_bytes(b"x" * size)
                        output = root / f"{size}.zip"
                        if size > limit:
                            with self.assertRaises(ValueError):
                                build(output)
                            self.assertFalse(output.exists())
                        else:
                            build(output)
                            with ZipFile(output) as archive:
                                self.assertEqual(len(archive.read("README.md")), size)

    def test_interrupted_zip_does_not_publish_partial(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "out.zip"
            actual_write = ZipFile.writestr

            def fail_after_write(archive, *args, **kwargs):
                actual_write(archive, *args, **kwargs)
                raise OSError("synthetic interruption")

            with patch.object(ZipFile, "writestr", new=fail_after_write):
                with self.assertRaises(OSError):
                    build(output)
            self.assertFalse(output.exists())
            self.assertEqual(list(root.iterdir()), [])

    def test_already_read_source_changed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first, second = root / "first", root / "second"
            first.write_bytes(b"before")
            second.write_bytes(b"later")
            output = root / "out.zip"
            actual_read = package_candidate.read_source

            def mutate(path):
                data = actual_read(path)
                if path == second:
                    first.write_bytes(b"updated")
                return data

            with patch.object(package_candidate, "ROOT", root), patch.object(package_candidate, "FILES", ("first", "second")), patch.object(package_candidate, "read_source", side_effect=mutate):
                with self.assertRaises(ValueError):
                    build(output)
            self.assertFalse(output.exists())

    def test_mutation_during_zip_staging(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.write_bytes(b"before")
            output = root / "out.zip"
            actual_write = ZipFile.writestr

            def mutate(archive, *args, **kwargs):
                actual_write(archive, *args, **kwargs)
                source.write_bytes(b"updated")

            with patch.object(package_candidate, "ROOT", root), patch.object(package_candidate, "FILES", ("source",)), patch.object(ZipFile, "writestr", new=mutate):
                with self.assertRaises(ValueError):
                    build(output)
            self.assertFalse(output.exists())
            self.assertEqual(list(root.iterdir()), [source])

    def test_package_reproducibility(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            a, b = root / "a.zip", root / "b.zip"
            digest = build(a)
            self.assertEqual(build(b), digest)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            prior = a.read_bytes()
            with self.assertRaises(FileExistsError):
                build(a)
            self.assertEqual(a.read_bytes(), prior)
            self.assertEqual(set(root.iterdir()), {a, b})
            with ZipFile(a) as archive:
                self.assertIsNone(archive.testzip())
                manifest = json.loads(archive.read("MANIFEST.json"))
                self.assertEqual(archive.namelist(), sorted(set(FILES) | {"MANIFEST.json"}))
                self.assertEqual(set(manifest["sha256"]), set(FILES))
                for name, checksum in manifest["sha256"].items():
                    self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), checksum)
                archive.extractall(root / "clean")
            with patch.object(package_candidate, "ROOT", root / "clean"):
                self.assertEqual(build(root / "c.zip"), digest)
            self.assertEqual(a.read_bytes(), (root / "c.zip").read_bytes())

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
            period = json.loads(run("--simulate-all-days", fixture, "28", "--somente-totais"))
            self.assertEqual(period["novo"]["totalKwh"], 14)
            self.assertEqual(fixture.read_bytes(), before)
            # Execute the same CLI regressions on the extracted application.
            tests = Path(__file__).resolve().parents[1] / "tests"
            for script in ("test_comparacao_entrada.py", "test_simulacao_de_tarifa.py"):
                subprocess.run([sys.executable, str(tests / script), *cli],
                               cwd=clean, check=True, timeout=120)
            print(f"Candidato 2x: {a.stat().st_size} bytes SHA256 {digest}")


if __name__ == "__main__":
    if "--package-only" in sys.argv:
        sys.argv.remove("--package-only")
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(CandidateTest)
        package_tests = unittest.TestSuite(test for test in suite if test._testMethodName != "test_candidate")
        sys.exit(not unittest.TextTestRunner(verbosity=2).run(package_tests).wasSuccessful())
    unittest.main()
