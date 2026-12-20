#!/usr/bin/python
"""`debkit build`: monta o .deb a partir de um projeto .dkp.

Layout real do debkit (init + make):

    projeto/
    ├── .dkp/                 # projeto debkit (NÃO entra no .deb)
    │   ├── cfg/path.toml
    │   └── queue/
    ├── DEBIAN/
    │   └── control           # criado pelo `make`
    └── data/data/com.termux/files/usr/bin/meu-comando   # payload

Uso:  debkit build [pasta] [-o saida.deb]
"""
import argparse
import io
import sys
import tarfile
import time
import tomllib
from pathlib import Path

REQUIRED = ("Package", "Version", "Architecture", "Maintainer")
FIELD_ORDER = ("Package", "Version", "Architecture", "Maintainer",
               "Depends", "Description")
SKIP_TOP = {".dkp", "DEBIAN", "__pycache__"}


def parse_control(text):
    """Lê o control tolerando a indentação que o `make` gera.

    O make escreve as linhas depois de Package: indentadas (efeito do
    f-string com aspas triplas), o que num control de verdade viraria
    continuação do campo anterior. Aqui a gente remove essa indentação.
    """
    fields = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


def clean_control(fields):
    """Valida e devolve o texto do control já arrumado para o .deb."""
    missing = [f for f in REQUIRED if not fields.get(f)]
    if missing:
        sys.exit("erro: faltam campos no DEBIAN/control: " + ", ".join(missing)
                 + " (rodou o `debkit make`?)")
    if fields["Package"] != fields["Package"].lower():
        print(f"aviso: nome de pacote tem que ser minúsculo, "
              f"usando '{fields['Package'].lower()}'")
        fields["Package"] = fields["Package"].lower()
    if not fields.get("Description"):
        print("aviso: Description vazia, usando 'Sem descrição.'")
        fields["Description"] = "Sem descrição."
    if not fields.get("Depends"):
        fields.pop("Depends", None)
    lines = [f"{k}: {fields[k]}" for k in FIELD_ORDER if fields.get(k)]
    lines += [f"{k}: {v}" for k, v in fields.items()
              if k not in FIELD_ORDER and v]
    return "\n".join(lines) + "\n"


def make_tar_gz(entries):
    """entries: (Path ou None, nome no tar, bytes ou None[, mode])."""
    buf = io.BytesIO()
    # GNU_FORMAT: o formato padrão do Python é PAX, e o dpkg do
    # Termux rejeita os headers PAX (type 'x') que ele gera para
    # mtimes fracionários. O dpkg-deb usa GNU.
    with tarfile.open(fileobj=buf, mode="w:gz",
                      format=tarfile.GNU_FORMAT) as tar:
        for entry in entries:
            path, arcname, data = entry[:3]
            mode = entry[3] if len(entry) > 3 else None
            if data is not None:
                info = tarfile.TarInfo(arcname)
                info.size = len(data)
                info.mode = mode or 0o644
                info.mtime = int(time.time())
                tar.addfile(info, io.BytesIO(data))
                continue
            info = tar.gettarinfo(str(path), arcname)
            info.uid = info.gid = 0
            info.mtime = int(info.mtime)
            info.uname = info.gname = "root"
            info.mode = mode or (0o755 if (path.is_dir()
                                  or path.stat().st_mode & 0o111) else 0o644)
            if path.is_dir():
                tar.addfile(info)
            else:
                with path.open("rb") as fh:
                    tar.addfile(info, fh)
    return buf.getvalue()


def ar_member(name, data):
    header = (f"{name:<16}{int(time.time()):<12}{0:<6}{0:<6}"
              f"{0o100644:<8o}{len(data):<10}`\n").encode()
    return header + data + (b"\n" if len(data) % 2 else b"")


def build(folder=".", output=None):
    root = Path(folder)
    if not (root / ".dkp").is_dir():
        sys.exit("erro: esta pasta não é um projeto .dkp. "
                 "Use 'debkit init' primeiro.")
    control_file = root / "DEBIAN" / "control"
    if not control_file.is_file():
        sys.exit("erro: DEBIAN/control não encontrado. "
                 "Use 'debkit make' primeiro.")

    fields = parse_control(control_file.read_text(encoding="utf-8"))
    control_text = clean_control(fields)

    if output is None:
        output = (f"{fields['Package']}_{fields['Version']}"
                  f"_{fields['Architecture']}.deb")
    output_path = Path(output).resolve()

    # control.tar.gz: control arrumado + outros arquivos de DEBIAN/
    control_entries = [(root / "DEBIAN", "./", None),
                       (None, "./control", control_text.encode())]
    for p in sorted((root / "DEBIAN").iterdir()):
        if p.name != "control" and p.is_file():
            control_entries.append((p, "./" + p.name, None))

    # Payload: se houver fila (.dkp/queue/queue.toml, do `debkit add`),
    # ela manda; senão, varre a pasta (data/...) como antes.
    queue_path = root / ".dkp" / "queue" / "queue.toml"
    queue = []
    if queue_path.is_file():
        with queue_path.open("rb") as fh:
            queue = tomllib.load(fh).get("files", [])

    data_entries = []
    if queue:
        seen_dirs = set()
        for entry in queue:
            source = Path(entry["source"])
            if not source.is_absolute():
                source = root / source
            if not source.exists():
                sys.exit(f"erro: arquivo da fila sumiu: {entry['source']} "
                         "(veja 'debkit status')")
            dest = entry["dest"].strip("/")
            mode = int(entry.get("mode", "644"), 8)
            if dest.startswith("DEBIAN/"):
                control_entries.append(
                    (source, "./" + dest.removeprefix("DEBIAN/"), None, mode))
                continue
            parts = dest.split("/")[:-1]
            for i in range(1, len(parts) + 1):
                folder = "./" + "/".join(parts[:i])
                if folder not in seen_dirs:
                    seen_dirs.add(folder)
                    data_entries.append((root, folder, None, 0o755))
            if source.is_dir():
                for p in sorted([source, *source.rglob("*")]):
                    rel = p.relative_to(source.parent)
                    arc = "./" + "/".join(parts + [rel.as_posix()])
                    data_entries.append(
                        (p, arc, None, 0o755 if p.is_dir() else None))
            else:
                data_entries.append((source, "./" + dest, None, mode))
    else:
        # Sem fila: só a árvore data/ é payload. Arquivos-fonte na raiz
        # do projeto (o jag, a pasta da lib...) não entram no .deb.
        data_root = root / "data"
        if data_root.is_dir():
            data_entries.append((data_root, "./data", None))
            for p in sorted(data_root.rglob("*")):
                rel = p.relative_to(root)
                if "__pycache__" in rel.parts or p.resolve() == output_path:
                    continue
                data_entries.append((p, "./" + rel.as_posix(), None))
    if not any(p.is_file() for p, _, *_ in data_entries):
        sys.exit("erro: nenhum arquivo de payload. Use 'debkit add' ou "
                 "coloque o comando em data/data/com.termux/files/usr/bin/")

    deb = b"!<arch>\n" + b"".join([
        ar_member("debian-binary", b"2.0\n"),
        ar_member("control.tar.gz", make_tar_gz(control_entries)),
        ar_member("data.tar.gz", make_tar_gz(data_entries)),
    ])
    Path(output).write_bytes(deb)
    print(f"criado: {output} ({len(deb)} bytes)")
    return output


def add_build_parser(subparsers):
    """Encaixa no argparse do bin/debkit: add_build_parser(subparsers)."""
    p = subparsers.add_parser("build", help="monta o .deb do projeto .dkp")
    p.add_argument("folder", nargs="?", default=".",
                   help="pasta do projeto (padrão: .)")
    p.add_argument("-o", "--output",
                   help="nome do .deb (padrão: pacote_versao_arquitetura.deb)")
    p.set_defaults(func=lambda args: build(args.folder, args.output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="debkit")
    add_build_parser(parser.add_subparsers(dest="command", required=True))
    args = parser.parse_args()
    args.func(args)
