"""Build an internal, reproducible source-only candidate."""
import argparse
from hashlib import sha256
import json
import os
import stat
import tempfile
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
    "src/ConsumoEnergia/SimuladorHoras.cs", "src/ConsumoEnergia/SimuladorDias.cs", "src/ConsumoEnergia/AnaliseOrcamento.cs",
    "src/ConsumoEnergia/CalculoExato.cs",
)


MAX_SOURCE_BYTES = 2 * 1024 * 1024


def fingerprint(info, *, mixed=False):
    timestamp = info.st_ctime_ns
    if mixed:
        # On Windows, path stat may report creation time in ctime, while
        # fstat reports change time. Compare ctime only within the same API.
        timestamp = getattr(info, "st_birthtime_ns", None)
        if timestamp is None and os.name != "nt":
            timestamp = info.st_ctime_ns
    return (info.st_dev, info.st_ino, info.st_nlink, info.st_size,
            info.st_mtime_ns, timestamp)


def read_source(source):
    if source.resolve() != source:
        raise ValueError("arquivo permitido ausente ou nao regular")
    before = source.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise ValueError("arquivo permitido precisa ser regular e sem vinculos")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(source, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (not stat.S_ISREG(opened.st_mode) or
                fingerprint(before, mixed=True) != fingerprint(opened, mixed=True)):
            raise ValueError("arquivo permitido alterado durante a leitura")
        if opened.st_size > MAX_SOURCE_BYTES:
            raise ValueError("arquivo permitido excede 2 MiB")
        data = stream.read(MAX_SOURCE_BYTES + 1)
        if len(data) > MAX_SOURCE_BYTES:
            raise ValueError("arquivo permitido excede 2 MiB")
        after = os.fstat(stream.fileno())
        current = source.lstat()
        if (len(data) != opened.st_size or
                fingerprint(opened) != fingerprint(after) or
                fingerprint(before) != fingerprint(current) or
                fingerprint(after, mixed=True) != fingerprint(current, mixed=True) or
                not stat.S_ISREG(current.st_mode) or source.resolve() != source):
            raise ValueError("arquivo permitido alterado durante a leitura")
        return data


def source_identity(source):
    info = source.lstat()
    if (source.resolve() != source or not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1):
        raise ValueError("arquivo permitido precisa ser regular e sem vinculos")
    return fingerprint(info), info.st_mode


def verify_sources(identities):
    for source, expected in identities.items():
        if source_identity(source) != expected:
            raise ValueError("conjunto de fontes alterado durante a montagem")


def build(destination):
    destination = Path(destination)
    entries = {}
    identities = {ROOT / name: source_identity(ROOT / name) for name in FILES}
    for name in FILES:
        source = ROOT / name
        entries[name] = read_source(source)
        if source_identity(source) != identities[source]:
            raise ValueError("conjunto de fontes alterado durante a montagem")
    verify_sources(identities)
    entries["MANIFEST.json"] = (json.dumps({
        "version": "0.1.1", "status": "internal-source-candidate",
        "sha256": {name: sha256(data).hexdigest() for name, data in entries.items()},
    }, sort_keys=True, indent=2) + "\n").encode()
    # Staging is private and on the destination filesystem. A hard link
    # publishes only a complete validated archive and cannot replace a file.
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".candidate-",
                                     suffix=".zip", delete=False) as staged:
        path = Path(staged.name)
        try:
            with ZipFile(staged, "w") as archive:
                for name, data in sorted(entries.items()):
                    info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                    info.create_system = 3
                    info.external_attr = 0o100644 << 16
                    archive.writestr(info, data)
            staged.flush()
            os.fsync(staged.fileno())
            staged.close()
            with ZipFile(path) as archive:
                if archive.namelist() != sorted(entries) or archive.testzip() is not None:
                    raise ValueError("pacote temporario invalido")
            digest = sha256(path.read_bytes()).hexdigest()
            verify_sources(identities)
            os.link(path, destination)
            return digest
        finally:
            staged.close()
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    print(build(parser.parse_args().output))
