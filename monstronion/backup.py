"""Backup and restore the onion identity (keys) of a site."""

import io
import os
import re
import tarfile
import time
from pathlib import Path

from . import config
from .config import AppError

KEY_FILES = ("hostname", "hs_ed25519_public_key", "hs_ed25519_secret_key")
CLIENT_RE = re.compile(r"authorized_clients/[a-z0-9][a-z0-9-]{0,31}\.auth")
MAX_MEMBER = 64 * 1024


def export_keys(name, destination=None):
    config.get_site(name)
    source = config.hs_dir(name)
    if not all((source / f).is_file() for f in KEY_FILES):
        raise AppError("No keys yet. Start the site once first.")
    target = Path(destination or f"{name}-onion-{time.strftime('%Y%m%d-%H%M%S')}.tar.gz").expanduser()
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError as exc:
        raise AppError(f"Cannot create {target}: {exc.strerror}") from None
    with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:
        files = [source / f for f in KEY_FILES]
        files += sorted((source / "authorized_clients").glob("*.auth"))
        for path in files:
            data = path.read_bytes()
            info = tarfile.TarInfo(path.relative_to(source).as_posix())
            info.size = len(data)
            info.mode = 0o600
            tar.addfile(info, io.BytesIO(data))
    return target.resolve()


def import_keys(name, archive):
    """Restore keys into a site that has none yet. Only known file names are accepted."""
    config.get_site(name)
    if (config.hs_dir(name) / "hs_ed25519_secret_key").exists():
        raise AppError("This site already has keys. Create a new site to import into.")
    contents = {}
    try:
        with tarfile.open(Path(archive).expanduser(), "r:gz") as tar:
            for member in tar:
                known = member.name in KEY_FILES or CLIENT_RE.fullmatch(member.name)
                if not known or not member.isfile() or member.size > MAX_MEMBER:
                    raise AppError(f"Unexpected entry in backup: {member.name}")
                contents[member.name] = tar.extractfile(member).read()
    except (OSError, EOFError, tarfile.TarError) as exc:
        raise AppError(f"Cannot read backup: {exc}") from exc
    absent = [f for f in KEY_FILES if f not in contents]
    if absent:
        raise AppError(f"Backup is incomplete, missing: {', '.join(absent)}")
    config.ensure_private_dir(config.hs_dir(name))
    for relative, data in contents.items():
        target = config.hs_dir(name) / relative
        config.ensure_private_dir(target.parent)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
    return config.onion_address(name)
