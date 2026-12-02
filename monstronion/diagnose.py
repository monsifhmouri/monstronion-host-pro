"""Turn common failures into plain advice."""

import socket

from . import config, deps, runner
from .config import AppError

LOG_HINTS = [
    (r"clock (is|skew)|clock jumped|in the future",
     "System clock looks wrong. Fix it: sudo timedatectl set-ntp true"),
    (r"network is unreachable|no route to host",
     "No network connection. Check the internet link and firewall."),
    (r"problem bootstrapping|connection timed out|connections have failed",
     "Tor cannot reach the network. If Tor is blocked, add a bridge: monstronion bridge add \"...\""),
    (r"permissions on directory|permission denied|is not owned by",
     "File permission problem. Run the tool with the same user that created the site."),
    (r"address already in use|could not bind",
     "A port is already in use by another program."),
    (r"reading config failed|failed to parse/validate config",
     "Tor rejected the configuration. Check bridge lines: monstronion bridge list"),
    (r"no space left on device", "The disk is full. Free some space."),
]


def log_hints(lines):
    import re

    text = "\n".join(lines)
    return [hint for pattern, hint in LOG_HINTS if re.search(pattern, text, re.I)]


def port_open(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            return True
    except OSError:
        return False


def check_site(name):
    """Return a list of (is_good, message)."""
    site = config.get_site(name)
    results = []
    running = runner.is_running(name)
    if not deps.find("tor"):
        results.append((False, "Tor is missing. Run: monstronion install"))
    if site["type"] == "static":
        try:
            root = config.check_root_folder(site["root"])
            results.append((True, f"Website folder found: {root}"))
            has_index = any((root / f).is_file() for f in ("index.html", "index.htm"))
            results.append((has_index, "index.html found" if has_index else "index.html is missing"))
        except AppError as exc:
            results.append((False, str(exc)))
        if running:
            up = port_open(site["port"])
            results.append((up, f"Local web server {'answers' if up else 'does not answer'} on port {site['port']}"))
        elif port_open(site["port"]):
            results.append((False, f"Port {site['port']} is used by another program."))
    else:
        up = port_open(site["port"])
        results.append((up, f"Your app {'answers' if up else 'does not answer'} on 127.0.0.1:{site['port']}"))
    state = runner.status(name)
    if running:
        ready = state["bootstrap"] >= 100
        results.append((ready, f"Tor connection: {state['bootstrap']}%"))
    else:
        results.append((True, "Site is currently offline."))
        if state["message"]:
            results.append((False, f"Last stop reason: {state['message']}"))
    results += [(False, hint) for hint in log_hints(runner.tail_log(name, 200))
                if not running or state["bootstrap"] < 100]
    return results
