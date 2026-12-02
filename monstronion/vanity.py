"""Custom onion address prefix, generated with mkp224o."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import config, deps, ui
from .config import AppError

PREFIX_RE = re.compile(r"[a-z2-7]{1,7}")
ONION_RE = re.compile(r"[a-z2-7]{56}\.onion")
KEY_FILES = ("hostname", "hs_ed25519_public_key", "hs_ed25519_secret_key")
SLOW_FROM = 6


def validate(prefix):
    prefix = (prefix or "").strip().lower()
    if not PREFIX_RE.fullmatch(prefix):
        raise AppError(
            "Invalid prefix: use 1-7 characters from a-z and 2-7 only "
            "(onion addresses never contain 0, 1, 8 or 9)."
        )
    return prefix


def warn_time(prefix):
    """Longer prefixes take exponentially longer: 32 times more per extra letter."""
    if len(prefix) < SLOW_FROM:
        return
    ui.warn(f"A {len(prefix)}-letter prefix can take from hours to days on a normal CPU.")
    if sys.stdin.isatty() and not ui.confirm("Continue?"):
        raise AppError("Cancelled.")


def generate(name, prefix):
    """Create keys whose address starts with prefix. Returns the onion address."""
    prefix = validate(prefix)
    binary = deps.find("mkp224o")
    if not binary:
        raise AppError("mkp224o is required for --prefix.")
    target = config.hs_dir(name)
    if (target / "hs_ed25519_secret_key").exists():
        raise AppError("This site already has an address.")
    work = Path(tempfile.mkdtemp(prefix="vanity-", dir=config.ensure_private_dir(config.home())))
    try:
        errors = open(work / "mkp224o.err", "wb")
        command = [binary, "-n", "1", "-t", str(os.cpu_count() or 1), "-d", str(work), prefix]
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=errors)
        started = time.time()
        ui.info(f"Searching for an address starting with '{prefix}' (Ctrl+C to cancel)...")
        try:
            while process.poll() is None:
                if sys.stdout.isatty():
                    print(f"\r{ui.purple('[*]')} Elapsed: {config.human_time(time.time() - started)}   ",
                          end="", flush=True)
                time.sleep(1)
        except KeyboardInterrupt:
            raise AppError("Cancelled.") from None
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            errors.close()
            if sys.stdout.isatty():
                print()
        if process.returncode != 0:
            detail = (work / "mkp224o.err").read_text(errors="replace").strip()[-300:]
            raise AppError(f"mkp224o failed. {detail}")
        found = [d for d in work.iterdir() if d.is_dir() and d.name.endswith(".onion")]
        if len(found) != 1 or not all((found[0] / f).is_file() for f in KEY_FILES):
            raise AppError("mkp224o did not produce a usable address.")
        source = found[0]
        address = (source / "hostname").read_text(encoding="utf-8").strip()
        if not ONION_RE.fullmatch(address) or not address.startswith(prefix):
            raise AppError("Generated address did not match the requested prefix.")
        config.ensure_private_dir(target)
        for filename in KEY_FILES:
            fd = os.open(target / filename, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write((source / filename).read_bytes())
        return address
    finally:
        shutil.rmtree(work, ignore_errors=True)
