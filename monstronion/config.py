"""Paths, site registry and validation."""

import fcntl
import json
import os
import re
import socket
from contextlib import contextmanager
from pathlib import Path

NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
DURATION_RE = re.compile(r"(\d+)([smhd])")
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


DOCS_DIR = Path(__file__).resolve().parent.parent / "docs"


class AppError(Exception):
    """An error that is shown to the user without a traceback."""


def home():
    return Path(os.environ.get("MONSTRONION_HOME", "~/.monstronion")).expanduser().resolve()


def ensure_private_dir(path):
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def site_dir(name):
    return home() / "services" / name


def hs_dir(name):
    return site_dir(name) / "hidden_service"


def write_json(path, data):
    """Atomic write with owner-only permissions."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp, path)


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as exc:
        raise AppError(f"Corrupted file: {path} ({exc})") from exc


def load_sites():
    return read_json(home() / "sites.json", {})


@contextmanager
def _registry_lock():
    ensure_private_dir(home())
    with open(home() / "sites.lock", "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield


def validate_name(name):
    if not NAME_RE.fullmatch(name or ""):
        raise AppError("Invalid name: use 1-32 chars of a-z, 0-9 and '-' (not starting with '-').")
    return name


def get_site(name):
    sites = load_sites()
    if name not in sites:
        raise AppError(f"No site named '{name}'. Run: monstronion list")
    return sites[name]


def free_port(taken=()):
    for port in range(18080, 19080):
        if port in taken:
            continue
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
        return port
    raise AppError("No free local port between 18080 and 19079.")


def check_root_folder(path):
    """Refuse folders that would publish the system, a home folder or our keys."""
    root = Path(path).expanduser().resolve()
    if not root.is_dir():
        raise AppError(f"Folder not found: {root}")
    if root == DOCS_DIR:  # the bundled help page is always safe to publish
        return root
    user_home = Path.home().resolve()
    app_home = home()
    too_broad = root == user_home or root in user_home.parents or root in app_home.parents
    system = [Path(p) for p in ("/etc", "/proc", "/sys", "/dev", "/boot", "/root/.ssh")]
    private = root == app_home or app_home in root.parents
    in_system = any(root == p or p in root.parents for p in system)
    hidden_in_home = user_home in root.parents and root.relative_to(user_home).parts[0].startswith(".")
    if too_broad or private or in_system or hidden_in_home or root == Path("/home"):
        raise AppError(f"Refusing to publish '{root}': it may expose private files or keys.")
    return root


def add_site(name, folder=None, app_port=None, allow_external=False):
    validate_name(name)
    if (folder is None) == (app_port is None):
        raise AppError("Choose exactly one source: a folder or a local app port.")
    with _registry_lock():
        sites = load_sites()
        if name in sites:
            raise AppError(f"A site named '{name}' already exists.")
        if folder is not None:
            site = {
                "type": "static",
                "root": str(check_root_folder(folder)),
                "port": free_port({s["port"] for s in sites.values()}),
                "allow_external": bool(allow_external),
            }
        else:
            if not 1 <= app_port <= 65535:
                raise AppError("Port must be between 1 and 65535.")
            site = {"type": "app", "port": app_port}
        ensure_private_dir(home() / "services")
        ensure_private_dir(site_dir(name))
        sites[name] = site
        write_json(home() / "sites.json", sites)
    return site


def delete_site(name):
    with _registry_lock():
        sites = load_sites()
        sites.pop(name, None)
        write_json(home() / "sites.json", sites)


def onion_address(name):
    try:
        return (hs_dir(name) / "hostname").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None


def parse_duration(text):
    """'forever' -> None, '90m' -> 5400."""
    text = (text or "forever").strip().lower()
    if text in ("forever", "24/7"):
        return None
    match = DURATION_RE.fullmatch(text)
    if not match or int(match.group(1)) == 0:
        raise AppError("Invalid duration. Examples: 30m, 2h, 7d, forever")
    return int(match.group(1)) * UNITS[match.group(2)]


def human_time(seconds):
    seconds = int(seconds)
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"
