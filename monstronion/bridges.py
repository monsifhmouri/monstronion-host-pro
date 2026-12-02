"""Tor bridges, for networks that block Tor."""

import os
import re

from . import config, deps
from .config import AppError

LINE_RE = re.compile(
    r"(obfs4 )?(\d{1,3}(\.\d{1,3}){3}|\[[0-9a-fA-F:]+\]):\d{1,5}"
    r"( [0-9A-Fa-f]{40})?( [A-Za-z0-9-]+=[A-Za-z0-9+/=_.-]+)*"
)


def _file():
    return config.home() / "bridges.txt"


def load():
    try:
        return [line for line in _file().read_text().splitlines() if line.strip()]
    except FileNotFoundError:
        return []


def add(line):
    line = line.strip()
    if line.startswith("Bridge "):
        line = line[7:].strip()
    if not LINE_RE.fullmatch(line):
        raise AppError("Invalid bridge line. Supported types: obfs4 and plain bridges.")
    saved = load()
    if line not in saved:
        config.ensure_private_dir(config.home())
        _file().write_text("\n".join(saved + [line]) + "\n")
        os.chmod(_file(), 0o600)


def clear():
    if _file().exists():
        _file().unlink()


def torrc_lines():
    saved = load()
    if not saved:
        return []
    lines = ["UseBridges 1"]
    if any(b.startswith("obfs4 ") for b in saved):
        plugin = deps.find("lyrebird") or deps.find("obfs4proxy")
        if not plugin:
            raise AppError("obfs4 bridges need the 'obfs4proxy' (or 'lyrebird') package.")
        lines.append(f"ClientTransportPlugin obfs4 exec {plugin}")
    return lines + [f"Bridge {b}" for b in saved]
