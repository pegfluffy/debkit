#!/usr/bin/python
"""`debkit config`: configurações estilo git, com categorias por ponto.

    debkit config queue.auto_commit true    # define (no projeto)
    debkit config queue.auto_commit         # mostra o valor
    debkit config --list                    # lista tudo
    debkit config --global queue.auto_commit true
    debkit config --unset queue.auto_commit

Local:  .dkp/cfg/config.toml   (vale só para este projeto)
Global: ~/.debkit/config.toml  (vale para todos; o local ganha)

Configurações conhecidas:
    queue.auto_commit  (true/false, padrão false)
        Depois de cada `debkit add`, já faz o commit daquele item
        para o alvo, sem esperar o `debkit commit`.
"""
import sys
import tomllib
from pathlib import Path

# nome -> (tipo, padrão, descrição)
KNOWN = {
    "queue.auto_commit": (
        bool, False,
        "commita automaticamente cada item logo depois do add"),
}
TRUE_WORDS = {"true", "True", "TRUE", "sim", "s", "yes", "1", "on"}
FALSE_WORDS = {"false", "False", "FALSE", "não", "nao", "n", "no", "0", "off"}


def find_project(start="."):
    here = Path(start).resolve()
    for folder in (here, *here.parents):
        if (folder / ".dkp").is_dir():
            return folder
    return None


def local_file(root):
    return root / ".dkp" / "cfg" / "config.toml"


def global_file():
    return Path.home() / ".debkit" / "config.toml"


def load_file(path):
    if path and path.is_file():
        with path.open("rb") as fh:
            return tomllib.load(fh)
    return {}


def flatten(data, prefix=""):
    out = {}
    for key, value in data.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            out.update(flatten(value, name + "."))
        else:
            out[name] = value
    return out


def save_file(path, flat):
    path.parent.mkdir(parents=True, exist_ok=True)
    categories = {}
    for name, value in sorted(flat.items()):
        category, _, key = name.rpartition(".")
        categories.setdefault(category, {})[key] = value
    lines = []
    for category, items in categories.items():
        lines.append(f"[{category}]")
        for key, value in items.items():
            if isinstance(value, bool):
                rendered = "true" if value else "false"
            elif isinstance(value, (int, float)):
                rendered = str(value)
            else:
                rendered = '"' + str(value).replace("\\", "\\\\") \
                    .replace('"', '\\"') + '"'
            lines.append(f"{key} = {rendered}")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def check_known(name):
    if name not in KNOWN:
        known = ", ".join(sorted(KNOWN))
        sys.exit(f"erro: configuração desconhecida: {name}\n"
                 f"conhecidas: {known}")


def parse_value(name, raw):
    tipo = KNOWN[name][0]
    if tipo is bool:
        if raw in TRUE_WORDS:
            return True
        if raw in FALSE_WORDS:
            return False
        sys.exit(f"erro: {name} espera true ou false, não '{raw}'.")
    return raw


def get_config(name, root=None):
    """Valor efetivo: local > global > padrão."""
    check_known(name)
    if root is None:
        root = find_project()
    if root is not None:
        local = flatten(load_file(local_file(root)))
        if name in local:
            return local[name]
    glob = flatten(load_file(global_file()))
    if name in glob:
        return glob[name]
    return KNOWN[name][1]


def config_command(name=None, value=None, list_all=False,
                   use_global=False, unset=False):
    root = find_project()
    if not use_global and root is None and not list_all:
        sys.exit("erro: nenhum projeto .dkp aqui. "
                 "Use --global ou rode dentro de um projeto.")
    target = global_file() if use_global else \
        (local_file(root) if root else None)

    if list_all:
        merged = {name: default for name, (_, default, _) in KNOWN.items()}
        merged.update(flatten(load_file(global_file())))
        if root is not None:
            merged.update(flatten(load_file(local_file(root))))
        for key in sorted(merged):
            value = merged[key]
            shown = str(value).lower() if isinstance(value, bool) else value
            print(f"{key}={shown}")
        return merged

    check_known(name)
    if unset:
        flat = flatten(load_file(target))
        flat.pop(name, None)
        save_file(target, flat)
        current = get_config(name, root)
        shown = str(current).lower() if isinstance(current, bool) else current
        print(f"{name} removido ({'global' if use_global else 'local'}); "
              f"valor agora: {shown}")
        return None
    if value is None:
        current = get_config(name, root)
        print(str(current).lower() if isinstance(current, bool) else current)
        return current
    parsed = parse_value(name, value)
    flat = flatten(load_file(target))
    flat[name] = parsed
    save_file(target, flat)
    scope = "global" if use_global else "local"
    print(f"{name} = {str(parsed).lower()} ({scope})")
    return parsed


def add_config_parser(subparsers):
    """Encaixa no argparse do bin/debkit: add_config_parser(subparsers)."""
    p = subparsers.add_parser(
        "config", help="configurações estilo git (categoria.nome)")
    p.add_argument("name", nargs="?",
                   help="nome da configuração, ex.: queue.auto_commit")
    p.add_argument("value", nargs="?",
                   help="valor (sem valor, mostra o atual)")
    p.add_argument("--list", action="store_true",
                   help="lista todas as configurações")
    p.add_argument("--global", dest="use_global", action="store_true",
                   help="vale para todos os projetos (~/.debkit/)")
    p.add_argument("--unset", action="store_true",
                   help="remove a configuração")
    p.set_defaults(func=lambda args: config_command(
        args.name, args.value, args.list, args.use_global, args.unset)
        if args.list or args.name else
        sys.exit("uso: debkit config <nome> [valor] | --list"))
