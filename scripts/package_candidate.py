"""Build an internal, reproducible source-only candidate."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "README.md", "docs/CANDIDATO.md", "docs/ENGENHARIA_REVERSA.md",
    "docs/GUIA_DE_VALIDACAO.md", "docs/specs/001-uso-no-orcamento.md",
    "docs/specs/artefatos-locais-dotnet.md", "docs/specs/simulacao-de-tarifa.md",
    "docs/specs/simulacao-horas-minutos.md", "docs/specs/origem-invalida-na-comparacao.md",
    "examples/cenario.json", "examples/cenario-economico.json",
    "src/ConsumoEnergia/ConsumoEnergia.csproj", "src/ConsumoEnergia/Program.cs",
    "src/ConsumoEnergia/LimiteUso.cs", "src/ConsumoEnergia/ComparadorCenarios.cs",
    "src/ConsumoEnergia/SimuladorHoras.cs", "src/ConsumoEnergia/AnaliseOrcamento.cs",
)


def build(destination):
    entries = {}
    for name in FILES:
        source = ROOT / name
        if not source.is_file() or source.resolve() != source:
            raise ValueError("arquivo permitido ausente ou nao regular")
        entries[name] = source.read_bytes()
    entries["MANIFEST.json"] = (json.dumps({
        "version": "0.1.1", "status": "internal-source-candidate",
        "sha256": {name: sha256(data).hexdigest() for name, data in entries.items()},
    }, sort_keys=True, indent=2) + "\n").encode()
    with ZipFile(destination, "x") as archive:
        for name, data in sorted(entries.items()):
            info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    return sha256(destination.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    print(build(parser.parse_args().output))
