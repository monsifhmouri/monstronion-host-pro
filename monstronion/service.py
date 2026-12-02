"""24/7 mode through systemd (survives logout and reboot)."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import config, deps, runner
from .config import AppError


def _is_root():
    return os.geteuid() == 0


def unit_name(name):
    return f"monstronion-{name}.service"


def unit_path(name):
    base = Path("/etc/systemd/system") if _is_root() else Path("~/.config/systemd/user").expanduser()
    return base / unit_name(name)


def _escape(value):
    value = str(value).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return f'"{value}"'


def unit_text(name):
    package_parent = Path(__file__).resolve().parent.parent
    command = " ".join(
        _escape(p).replace("$", "$$") for p in (sys.executable, "-m", "monstronion", "_run", name)
    )
    return f"""[Unit]
Description=MONSTRONION HOST - {name}
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
Environment={_escape('PYTHONPATH=' + str(package_parent))}
Environment={_escape('MONSTRONION_HOME=' + str(config.home()))}
ExecStart={command}
Restart=on-failure
RestartSec=15
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy={'multi-user.target' if _is_root() else 'default.target'}
"""


def _systemctl(*args, check=True):
    command = ["systemctl"] + ([] if _is_root() else ["--user"]) + list(args)
    result = subprocess.run(command, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise AppError(f"{' '.join(command)}: {result.stderr.strip()}")
    return result


def available():
    return bool(shutil.which("systemctl")) and Path("/run/systemd/system").is_dir()


def is_installed(name):
    return unit_path(name).exists()


def enable(name):
    config.get_site(name)
    deps.require_tor()
    if not available():
        raise AppError("systemd is not available here. Use: monstronion start " + name)
    if runner.is_running(name):
        if is_installed(name):
            _systemctl("stop", unit_name(name), check=False)
        runner.stop(name)
    path = unit_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(unit_text(name), encoding="utf-8")
    _systemctl("daemon-reload")
    _systemctl("enable", "--now", unit_name(name))
    linger_ok = True
    if not _is_root():
        # without lingering, user services stop at logout
        result = subprocess.run(["loginctl", "enable-linger"], capture_output=True)
        linger_ok = result.returncode == 0
    return linger_ok


def disable(name):
    if not is_installed(name):
        return False
    _systemctl("disable", "--now", unit_name(name), check=False)
    unit_path(name).unlink()
    _systemctl("daemon-reload", check=False)
    return True
