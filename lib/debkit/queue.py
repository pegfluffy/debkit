#!/usr/bin/python
"""`debkit add/status/remove`: a fila (queue) de arquivos do pacote.

    debkit add <arquivo> [tipo] [-E <caminho extra>]
    debkit status
    debkit remove <nome>
    debkit commit [-m "mensagem"]
    debkit log

Tipos e destinos (dentro do .deb):
    bin/python   -> data/data/com.termux/files/usr/bin/<nome>   (executável)
    bin/bash     -> data/data/com.termux/files/usr/bin/<nome>   (executável)
    control/bin  -> DEBIAN/<nome>                               (executável)
    share/file   -> data/data/com.termux/files/usr/share/<pacote>[/<extra>]/<nome>
    lib/file     -> data/data/com.termux/files/usr/lib[/<extra>]/<nome>
    lib/path     -> data/data/com.termux/files/usr/lib[/<extra>]/<pasta>/...

Sem tipo, tenta detectar pelo nome/shebang; se não der, pergunta
(com questionary, se estiver instalado) ou lista os tipos.

A fila fica em .dkp/queue/queue.toml. O `add` só registra (não copia),
igual ao staging do git; o `commit` copia os itens da fila para os
alvos deles dentro do projeto (data/.../usr/bin, DEBIAN/, ...),
registra a mensagem em .dkp/commits.toml e limpa a fila. O `build`
lê a fila se ela tiver itens; depois do commit, varre os alvos já
copiados.
"""
import shutil
import sys
import tomllib
from datetime import datetime
from pathlib import Path

try:
    from .config import get_config
except ImportError:  # rodando o arquivo solto, fora do pacote
    get_config = lambda name, root=None: False

TYPES = ("bin/python", "bin/bash", "control/bin",
         "share/file", "lib/file", "lib/path")
PREFIX = "data/data/com.termux/files/usr"
CONTROL_SCRIPTS = {"preinst", "postinst", "prerm", "postrm", "config"}
SHEBANGS = {"bin/python": "#!/usr/bin/python", "bin/bash": "#!/usr/bin/bash"}


def find_project(start="."):
    """Sobe as pastas procurando .dkp/, igual ao git com .git/."""
    here = Path(start).resolve()
    for folder in (here, *here.parents):
        if (folder / ".dkp").is_dir():
            return folder
    sys.exit("erro: nenhum projeto .dkp aqui ou nas pastas acima. "
             "Use 'debkit init' primeiro.")


def queue_file(root):
    return root / ".dkp" / "queue" / "queue.toml"


def load_queue(root):
    path = queue_file(root)
    if not path.is_file():
        return []
    with path.open("rb") as fh:
        return tomllib.load(fh).get("files", [])


def save_queue(root, files):
    path = queue_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for entry in files:
        lines.append("[[files]]")
        for key in ("source", "type", "dest", "mode"):
            value = str(entry[key]).replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'{key} = "{value}"')
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def package_name(root):
    control = root / "DEBIAN" / "control"
    if control.is_file():
        for line in control.read_text(encoding="utf-8").splitlines():
            if line.strip().lower().startswith("package:"):
                return line.partition(":")[2].strip().lower()
    return root.name.lower()


def dest_name(source, tipo):
    name = source.name
    if tipo == "bin/python" and name.endswith(".py"):
        name = name[:-3]
    if tipo == "bin/bash" and name.endswith(".sh"):
        name = name[:-3]
    return name


def destination(root, source, tipo, extra):
    extra = (extra or "").strip("/")
    name = dest_name(source, tipo)
    if tipo in ("bin/python", "bin/bash"):
        return f"{PREFIX}/bin/{extra + '/' if extra else ''}{name}", "755"
    if tipo == "control/bin":
        return f"DEBIAN/{name}", "755"
    if tipo == "share/file":
        base = f"{PREFIX}/share/{package_name(root)}"
        return f"{base}/{extra + '/' if extra else ''}{name}", "644"
    if tipo == "lib/file":
        return f"{PREFIX}/lib/{extra + '/' if extra else ''}{name}", "644"
    if tipo == "lib/path":
        return f"{PREFIX}/lib/{extra + '/' if extra else ''}{name}", "755"
    sys.exit(f"erro: tipo desconhecido: {tipo} (opções: {', '.join(TYPES)})")


def detect_type(source):
    if source.is_dir():
        return "lib/path"
    if source.name in CONTROL_SCRIPTS:
        return "control/bin"
    try:
        first = source.read_text(encoding="utf-8", errors="ignore")[:200]
    except OSError:
        first = ""
    if first.startswith("#!") and "python" in first.splitlines()[0]:
        return "bin/python"
    if first.startswith("#!") and ("bash" in first or "/sh" in first):
        return "bin/bash"
    return None


def ask_type(source):
    try:
        import questionary
    except ImportError:
        sys.exit(f"erro: não consegui detectar o tipo de {source.name}. "
                 f"Informe um: {', '.join(TYPES)}")
    tipo = questionary.select(
        f"Qual é o tipo de {source.name}?", choices=list(TYPES)).ask()
    if not tipo:
        sys.exit(1)
    return tipo


def check_shebang(source, tipo):
    expected = SHEBANGS.get(tipo)
    if not expected or not source.is_file():
        return
    first = source.read_text(encoding="utf-8", errors="ignore").splitlines()
    if not first or not first[0].startswith("#!"):
        print(f"aviso: {source.name} não tem shebang; "
              f"para {tipo} o esperado é {expected}")
    elif first[0].strip() != expected:
        print(f"aviso: shebang de {source.name} é '{first[0].strip()}', "
              f"diferente do esperado para {tipo} ({expected})")


def add(file, tipo=None, extra=None):
    root = find_project()
    source = Path(file)
    if not source.is_absolute():
        source = (Path.cwd() / source).resolve()
    if not source.exists():
        sys.exit(f"erro: {file} não existe.")
    if tipo and tipo not in TYPES:
        sys.exit(f"erro: tipo desconhecido: {tipo} "
                 f"(opções: {', '.join(TYPES)})")
    tipo = tipo or detect_type(source) or ask_type(source)
    if tipo == "lib/path" and not source.is_dir():
        sys.exit("erro: lib/path espera uma pasta.")
    if tipo != "lib/path" and source.is_dir():
        sys.exit(f"erro: {tipo} espera um arquivo; "
                 "para pasta inteira use lib/path.")
    if tipo == "control/bin" and source.name not in CONTROL_SCRIPTS:
        print(f"aviso: '{source.name}' não é um script de controle "
              f"conhecido ({', '.join(sorted(CONTROL_SCRIPTS))})")
    check_shebang(source, tipo)

    dest, mode = destination(root, source, tipo, extra)
    try:
        source_rel = source.relative_to(root).as_posix()
    except ValueError:
        source_rel = str(source)

    files = load_queue(root)
    replaced = any(e["dest"] == dest for e in files)
    files = [e for e in files if e["dest"] != dest]
    files.append({"source": source_rel, "type": tipo,
                  "dest": dest, "mode": mode})
    save_queue(root, files)
    verb = "atualizado na fila" if replaced else "adicionado à fila"
    print(f"{verb}: {source_rel} ({tipo}) -> {dest}")
    if get_config("queue.auto_commit", root):
        commit(f"auto-commit: add {source_rel} ({tipo})", only_dest=dest)
    return files[-1]


def status():
    root = find_project()
    files = load_queue(root)
    if not files:
        print("fila vazia. Use 'debkit add <arquivo> [tipo]'.")
        return files
    print(f"{len(files)} arquivo(s) na fila:")
    for e in files:
        missing = "" if (root / e["source"]).exists() \
            or Path(e["source"]).exists() else "  [sumiu!]"
        print(f"  {e['source']} ({e['type']}) -> {e['dest']}{missing}")
    return files


def remove(name):
    root = find_project()
    files = load_queue(root)
    kept = [e for e in files
            if Path(e["source"]).name != name
            and Path(e["dest"]).name != name
            and e["source"] != name]
    if len(kept) == len(files):
        sys.exit(f"erro: '{name}' não está na fila. Veja 'debkit status'.")
    save_queue(root, kept)
    print(f"removido da fila: {name}")
    return kept


def commits_file(root):
    return root / ".dkp" / "commits.toml"


def load_commits(root):
    path = commits_file(root)
    if not path.is_file():
        return []
    with path.open("rb") as fh:
        return tomllib.load(fh).get("commits", [])


def save_commits(root, commits):
    path = commits_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for entry in commits:
        lines.append("[[commits]]")
        for key in ("message", "date"):
            value = str(entry[key]).replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'{key} = "{value}"')
        files = ", ".join(
            '"' + str(f).replace("\\", "\\\\").replace('"', '\\"') + '"'
            for f in entry["files"])
        lines.append(f"files = [{files}]")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def commit(message=None, only_dest=None):
    """Copia os itens da fila para os alvos e limpa a fila."""
    root = find_project()
    queued = load_queue(root)
    files = [e for e in queued if e["dest"] == only_dest] \
        if only_dest else queued
    if not files:
        sys.exit("nada para commitar: a fila está vazia. "
                 "Use 'debkit add <arquivo>' primeiro.")
    if not message:
        try:
            import questionary
            message = questionary.text("Mensagem do commit:").ask()
        except ImportError:
            message = None
    if not message:
        sys.exit('erro: informe a mensagem com -m "mensagem".')

    # Confere tudo antes de copiar qualquer coisa.
    plan = []
    for entry in files:
        source = Path(entry["source"])
        if not source.is_absolute():
            source = root / source
        if not source.exists():
            sys.exit(f"erro: arquivo da fila sumiu: {entry['source']} "
                     "(veja 'debkit status')")
        plan.append((source, root / entry["dest"],
                     int(entry.get("mode", "644"), 8), entry))

    for source, target, mode, entry in plan:
        if source.is_dir():
            shutil.copytree(source, target, dirs_exist_ok=True)
            for p in [target, *target.rglob("*")]:
                if p.is_dir():
                    p.chmod(0o755)
                elif p.stat().st_mode & 0o111:
                    p.chmod(0o755)
                else:
                    p.chmod(0o644)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            target.chmod(mode)
        print(f"  {entry['source']} -> {entry['dest']}")

    commits = load_commits(root)
    commits.append({
        "message": message,
        "date": datetime.now().astimezone().isoformat(timespec="seconds"),
        "files": [e["dest"] for e in files],
    })
    save_commits(root, commits)
    save_queue(root, [e for e in queued if e not in files])
    rest = len(queued) - len(files)
    print(f'commit: "{message}" ({len(files)} arquivo(s)'
          + (f", {rest} ainda na fila)" if rest else ", fila limpa)"))
    return commits[-1]


def log():
    root = find_project()
    commits = load_commits(root)
    if not commits:
        print("nenhum commit ainda.")
        return commits
    for entry in reversed(commits):
        print(f"{entry['date']}  {entry['message']}")
        for f in entry["files"]:
            print(f"    {f}")
    return commits


def add_queue_parsers(subparsers):
    """Encaixa no argparse do bin/debkit: add_queue_parsers(subparsers)."""
    p_add = subparsers.add_parser(
        "add", help="adiciona um arquivo à fila do pacote")
    p_add.add_argument("file", help="arquivo (ou pasta, para lib/path)")
    p_add.add_argument("type", nargs="?", choices=TYPES,
                       help="tipo do arquivo (detectado se omitido)")
    p_add.add_argument("-E", "--extra",
                       help="caminho extra dentro do destino")
    p_add.set_defaults(func=lambda args: add(args.file, args.type,
                                             args.extra))

    p_status = subparsers.add_parser(
        "status", help="mostra os arquivos na fila")
    p_status.set_defaults(func=lambda args: status())

    p_remove = subparsers.add_parser(
        "remove", help="tira um arquivo da fila")
    p_remove.add_argument("name", help="nome do arquivo na fila")
    p_remove.set_defaults(func=lambda args: remove(args.name))

    p_commit = subparsers.add_parser(
        "commit", help="copia os itens da fila para os alvos")
    p_commit.add_argument("-m", "--message",
                          help="mensagem do commit")
    p_commit.set_defaults(func=lambda args: commit(args.message))

    p_log = subparsers.add_parser(
        "log", help="mostra os commits já feitos")
    p_log.set_defaults(func=lambda args: log())
