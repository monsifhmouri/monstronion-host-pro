"""Private onion sites: Tor v3 client authorization (x25519)."""

import base64
import os
import shutil
import subprocess

from . import config, deps
from .config import AppError


def _b32(raw):
    return base64.b32encode(raw).decode().rstrip("=")


def generate_keypair():
    openssl = deps.find("openssl")
    if not openssl:
        raise AppError("openssl is required. Run: monstronion install")

    def run(args, data=None):
        result = subprocess.run([openssl, *args], input=data, capture_output=True)
        if result.returncode != 0:
            raise AppError("openssl failed: " + result.stderr.decode(errors="replace"))
        return result.stdout

    private = run(["genpkey", "-algorithm", "x25519", "-outform", "DER"])
    public = run(["pkey", "-inform", "DER", "-pubout", "-outform", "DER"], private)
    # the raw 32-byte key is the tail of the DER structure
    return _b32(private[-32:]), _b32(public[-32:])


def clients_dir(name):
    return config.hs_dir(name) / "authorized_clients"


def list_clients(name):
    config.get_site(name)
    return sorted(p.stem for p in clients_dir(name).glob("*.auth"))


def add_client(name, client):
    config.get_site(name)
    config.validate_name(client)
    target = clients_dir(name) / f"{client}.auth"
    if target.exists():
        raise AppError(f"Client '{client}' already exists.")
    private, public = generate_keypair()
    config.ensure_private_dir(config.hs_dir(name))
    config.ensure_private_dir(clients_dir(name))
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(f"descriptor:x25519:{public}\n")
    return private  # shown once, never stored


def remove_client(name, client):
    config.get_site(name)
    config.validate_name(client)
    target = clients_dir(name) / f"{client}.auth"
    if not target.exists():
        raise AppError(f"No client named '{client}'.")
    target.unlink()
    if not list_clients(name):
        shutil.rmtree(clients_dir(name))
