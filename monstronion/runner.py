"""One supervisor process per site: web server + its own Tor process."""

import fcntl
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import bridges, config, deps
from .config import AppError
from .server import create_server

BOOTSTRAP_RE = re.compile(r"Bootstrapped (\d+)%")
MAX_TOR_RESTARTS = 5


def _quote(path):
    text = str(path)
    if "\n" in text or "\r" in text:
        raise AppError("Paths must not contain line breaks.")
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_torrc(name, site):
    base = config.ensure_private_dir(config.site_dir(name))
    config.ensure_private_dir(base / "tor_data")
    config.ensure_private_dir(config.hs_dir(name))
    torrc = base / "torrc"
    torrc.write_text(
        "\n".join(
            [
                "SocksPort 0",
                f"DataDirectory {_quote(base / 'tor_data')}",
                f"HiddenServiceDir {_quote(config.hs_dir(name))}",
                "HiddenServiceVersion 3",
                f"HiddenServicePort 80 127.0.0.1:{int(site['port'])}",
                "Log notice stdout",
                *bridges.torrc_lines(),
                "",
            ]
        ),
        encoding="utf-8",
    )
    return torrc


def _try_lock(name):
    base = config.ensure_private_dir(config.site_dir(name))
    handle = open(base / "run.lock", "a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def is_running(name):
    if not config.site_dir(name).exists():
        return False
    handle = _try_lock(name)
    if handle is None:
        return True
    handle.close()
    return False


def log_path(name):
    return config.site_dir(name) / "tor.log"


def tail_log(name, lines=20):
    try:
        with open(log_path(name), "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 16384))
            return fh.read().decode("utf-8", "replace").splitlines()[-lines:]
    except FileNotFoundError:
        return []


def status(name):
    running = is_running(name)
    state = config.read_json(config.site_dir(name) / "state.json", {})
    remaining = None
    if running and state.get("expires"):
        remaining = max(0, state["expires"] - time.time())
    return {
        "name": name,
        "running": running,
        "bootstrap": state.get("bootstrap", 0) if running else 0,
        "onion": config.onion_address(name),
        "uptime": time.time() - state["started"] if running and "started" in state else None,
        "remaining": remaining,
        "message": state.get("message", ""),
    }


def run_foreground(name, duration=None):
    """Blocks until stopped, expired, or Tor keeps failing."""
    site = config.get_site(name)
    tor_bin = deps.require_tor()
    lock = _try_lock(name)
    if lock is None:
        raise AppError(f"'{name}' is already running.")

    stop_event = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: stop_event.set())

    state_file = config.site_dir(name) / "state.json"
    now = time.time()
    state = {
        "pid": os.getpid(),
        "started": now,
        "expires": now + duration if duration else None,
        "bootstrap": 0,
        "message": "",
    }
    server = tor = log = None
    try:
        config.write_json(state_file, state)
        torrc = write_torrc(name, site)
        if site["type"] == "static":
            root = config.check_root_folder(site["root"])
            try:
                server = create_server(root, site["port"], site.get("allow_external", False))
            except OSError as exc:
                raise AppError(
                    f"Cannot open local port {site['port']} ({exc.strerror}). "
                    "Another program is using it."
                ) from exc
            threading.Thread(target=server.serve_forever, daemon=True).start()

        log = open(log_path(name), "wb")
        os.chmod(log_path(name), 0o600)

        def spawn():
            # Tor exits by itself if this supervisor dies unexpectedly
            return subprocess.Popen(
                [tor_bin, "-f", str(torrc), "__OwningControllerProcess", str(os.getpid())],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

        tor = spawn()
        restarts = 0
        last_spawn = time.time()
        while not stop_event.wait(1):
            if state["expires"] and time.time() >= state["expires"]:
                state["message"] = "Stopped: the requested duration ended."
                break
            if state["bootstrap"] < 100:
                found = BOOTSTRAP_RE.findall("\n".join(tail_log(name, 50)))
                if found and int(found[-1]) != state["bootstrap"]:
                    state["bootstrap"] = int(found[-1])
                    config.write_json(state_file, state)
            if tor.poll() is not None:
                if time.time() - last_spawn > 600:
                    restarts = 0
                restarts += 1
                if restarts > MAX_TOR_RESTARTS:
                    raise AppError("Tor keeps exiting. See: monstronion logs " + name)
                state["bootstrap"] = 0
                config.write_json(state_file, state)
                if stop_event.wait(min(2**restarts, 30)):
                    break
                log.seek(0)
                log.truncate()
                tor = spawn()
                last_spawn = time.time()
    except (AppError, OSError) as exc:
        state["message"] = str(exc)
        raise AppError(str(exc)) from exc
    finally:
        if tor and tor.poll() is None:
            tor.terminate()
            try:
                tor.wait(10)
            except subprocess.TimeoutExpired:
                tor.kill()
                tor.wait()
        if server:
            server.shutdown()
            server.server_close()
        if log:
            log.close()
        state.update(pid=None, bootstrap=0)
        config.write_json(state_file, state)
        lock.close()


def start_background(name, duration=None, wait=120, progress=None):
    """Start the supervisor detached from the terminal and wait for Tor."""
    config.get_site(name)
    deps.require_tor()
    if is_running(name):
        raise AppError(f"'{name}' is already running.")
    package_parent = str(Path(__file__).resolve().parent.parent)
    env = dict(os.environ, MONSTRONION_HOME=str(config.home()))
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [package_parent, env.get("PYTHONPATH")]))
    command = [sys.executable, "-m", "monstronion", "_run", name]
    if duration:
        command += ["--seconds", str(duration)]
    error_log = config.ensure_private_dir(config.site_dir(name)) / "runner.log"
    with open(error_log, "wb") as errors:
        process = subprocess.Popen(
            command,
            env=env,
            cwd=str(config.home()),
            stdin=subprocess.DEVNULL,
            stdout=errors,
            stderr=errors,
            start_new_session=True,
        )
    deadline = time.time() + wait
    while time.time() < deadline:
        if process.poll() is not None:
            detail = error_log.read_text(errors="replace").strip()
            raise AppError(f"'{name}' stopped during startup. {detail}")
        current = status(name)
        owner = config.read_json(config.site_dir(name) / "state.json", {}).get("pid")
        if owner != process.pid:  # state left over from an earlier run
            current["bootstrap"] = 0
        if progress:
            progress(current["bootstrap"])
        if current["running"] and current["bootstrap"] >= 100 and current["onion"]:
            return current
        time.sleep(1)
    return status(name)  # still connecting; it keeps trying in the background


def stop(name, wait=20):
    config.get_site(name)
    if not is_running(name):
        return False
    state = config.read_json(config.site_dir(name) / "state.json", {})
    pid = state.get("pid")
    if not pid:
        raise AppError("The site is starting. Try again in a moment.")
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        raise AppError("The site is starting. Try again in a moment.") from None
    deadline = time.time() + wait
    while time.time() < deadline:
        if not is_running(name):
            return True
        time.sleep(0.3)
    raise AppError(f"'{name}' did not stop (PID {pid}).")
