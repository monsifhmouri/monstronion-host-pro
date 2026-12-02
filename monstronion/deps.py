"""Detect and install missing system requirements."""

import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import config, ui
from .config import AppError

# command -> (required, purpose)
REQUIREMENTS = {
    "tor": (True, "publishes the onion service"),
    "openssl": (False, "creates keys for private (client-auth) sites"),
}

MANAGERS = [
    ("pkg", [["pkg", "install", "-y"]]),  # Termux
    ("apt-get", [["apt-get", "update"], ["apt-get", "install", "-y"]]),
    ("dnf", [["dnf", "install", "-y"]]),
    ("yum", [["yum", "install", "-y"]]),
    ("pacman", [["pacman", "-S", "--noconfirm", "--needed"]]),
    ("zypper", [["zypper", "--non-interactive", "install"]]),
    ("apk", [["apk", "add"]]),
]


def find(command):
    custom = os.environ.get("MONSTRONION_" + command.upper())  # e.g. MONSTRONION_TOR
    if custom:
        return custom if os.access(custom, os.X_OK) else None
    found = shutil.which(command)
    if found:
        return found
    if command == "mkp224o":  # built by this tool when no package exists
        local = config.home() / "bin" / "mkp224o"
        if os.access(local, os.X_OK):
            return str(local)
    # /usr/sbin is often missing from a normal user's PATH
    return shutil.which(command, path="/usr/sbin:/usr/local/sbin:/sbin")


def missing():
    return [cmd for cmd in REQUIREMENTS if not find(cmd)]


def _is_termux():
    return "com.termux" in os.environ.get("PREFIX", "")


def detect_manager():
    for name, steps in MANAGERS:
        if name == "pkg" and not _is_termux():
            continue
        if shutil.which(name):
            return name, steps
    return None, None


def install_commands(packages):
    name, steps = detect_manager()
    if not name:
        raise AppError(f"Unknown package manager. Please install manually: {' '.join(packages)}")
    if name == "pkg":
        packages = ["openssl-tool" if p == "openssl" else p for p in packages]
    prefix = []
    if name != "pkg" and os.geteuid() != 0:
        if not shutil.which("sudo"):
            raise AppError("Root privileges are needed. Run as root or install sudo.")
        prefix = ["sudo"]
    commands = [prefix + step for step in steps]
    commands[-1] = commands[-1] + list(packages)
    return commands


def install(assume_yes=False):
    """Install whatever is missing. Returns True when all required tools exist."""
    absent = missing()
    if not absent:
        ui.ok("All requirements are installed.")
        return True
    for cmd in absent:
        required, purpose = REQUIREMENTS[cmd]
        ui.warn(f"Missing: {cmd} ({'required' if required else 'optional'}) - {purpose}")
    commands = install_commands(absent)
    print(ui.dim("\n".join("    $ " + " ".join(c) for c in commands)))
    if not assume_yes and not ui.confirm("Install now?", default=True):
        return not any(REQUIREMENTS[c][0] for c in absent)
    for command in commands:
        result = subprocess.run(command)
        # a failing 'apt-get update' (one broken mirror) should not block the install
        if result.returncode != 0 and command[-1] != "update":
            raise AppError(f"Command failed: {' '.join(command)}")
    still = [c for c in missing() if REQUIREMENTS[c][0]]
    if still:
        raise AppError(f"Still missing: {', '.join(still)}")
    ui.ok("Requirements installed.")
    return True


MKP_URL = "https://github.com/cathugger/mkp224o.git"
BUILD_PACKAGES = {
    "apt-get": ["git", "gcc", "libc6-dev", "libsodium-dev", "make", "autoconf"],
    "dnf": ["git", "gcc", "libsodium-devel", "make", "autoconf"],
    "yum": ["git", "gcc", "libsodium-devel", "make", "autoconf"],
    "pacman": ["git", "gcc", "libsodium", "make", "autoconf"],
    "zypper": ["git", "gcc", "libsodium-devel", "make", "autoconf"],
    "apk": ["git", "gcc", "musl-dev", "libsodium-dev", "make", "autoconf"],
    "pkg": ["git", "clang", "libsodium", "make", "autoconf"],
}


def _run(command, cwd=None):
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        detail = (result.stdout + result.stderr).strip()[-400:]
        raise AppError(f"Command failed: {' '.join(command)}\n{detail}")


def build_mkp224o():
    """Compile mkp224o from source into the tool's own folder."""
    target = config.ensure_private_dir(config.home() / "bin")
    work = Path(tempfile.mkdtemp(prefix="build-", dir=config.ensure_private_dir(config.home())))
    try:
        source = work / "src"
        _run(["git", "clone", "--depth", "1", MKP_URL, str(source)])
        _run(["./autogen.sh"], source)
        fast = platform.machine() in ("x86_64", "AMD64")
        try:
            _run(["./configure"] + (["--enable-amd64-51-30k"] if fast else []), source)
        except AppError:
            if not fast:
                raise
            _run(["./configure"], source)
        _run(["make", "-j", str(os.cpu_count() or 1)], source)
        shutil.copy2(source / "mkp224o", target / "mkp224o")
        os.chmod(target / "mkp224o", 0o755)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def ensure_mkp224o():
    """Make sure mkp224o exists: package first, then build from source."""
    if find("mkp224o"):
        return
    if not sys.stdin.isatty():
        raise AppError("mkp224o is missing. Run this command once in a normal terminal.")
    ui.warn("Missing: mkp224o - needed for --prefix.")
    name, _ = detect_manager()
    if not name:
        raise AppError("Unknown package manager. Build mkp224o from " + MKP_URL)
    if not ui.confirm("Install it now? (package, or build from source if not in your repositories)", default=True):
        raise AppError("mkp224o is required for --prefix.")
    commands = install_commands(["mkp224o"])
    for step in commands:
        if subprocess.run(step).returncode != 0 and step[-1] != "update":
            break
    if find("mkp224o"):
        ui.ok("mkp224o installed.")
        return
    ui.info("Not available as a package. Building from source (1-3 minutes)...")
    packages = BUILD_PACKAGES[name]
    if subprocess.run(install_commands(packages)[-1]).returncode != 0:
        raise AppError("Could not install the build tools: " + " ".join(packages))
    build_mkp224o()
    if not find("mkp224o"):
        raise AppError("Build finished but mkp224o was not found.")
    ui.ok(f"mkp224o built: {config.home() / 'bin' / 'mkp224o'}")


def require_tor():
    path = find("tor")
    if not path:
        raise AppError("Tor is not installed. Run: monstronion install")
    return path
