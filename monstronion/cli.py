"""Command line interface and interactive menu."""

import argparse
import os
import shutil
import sys
from pathlib import Path

from . import (__version__, auth, backup, bridges, config, deps, diagnose, panel, runner,
               scan, service, templates, ui, vanity)
from .config import AppError
from .server import create_server


# ---------- actions ----------

def show_list():
    rows = panel.sites_overview()
    if not rows:
        ui.info("No sites yet. Add one with: monstronion add NAME --dir FOLDER")
        return
    for row in rows:
        if row["running"] and row["bootstrap"] >= 100:
            state = ui.green("ONLINE")
        elif row["running"]:
            state = ui.yellow(f"CONNECTING {row['bootstrap']}%")
        else:
            state = ui.red("OFFLINE")
        extra = []
        if row["uptime"] is not None:
            extra.append("up " + config.human_time(row["uptime"]))
        if row["remaining"] is not None:
            extra.append(config.human_time(row["remaining"]) + " left")
        if row["service"]:
            extra.append("24/7 service")
        print(f"\n  {ui.bold(row['name'])}  {state}  {ui.dim(' | '.join(extra))}")
        print(f"    source : {row['source']}")
        address = f"http://{row['onion']}" if row["onion"] else "(created on first start)"
        print(f"    onion  : {ui.purple(address)}")
        if row["message"] and not row["running"]:
            print(f"    note   : {ui.yellow(row['message'])}")
    print()


def add(name, folder=None, port=None, template=None, allow_external=False, prefix=None):
    config.validate_name(name)
    if prefix:
        prefix = vanity.validate(prefix)
        deps.ensure_mkp224o()
        vanity.warn_time(prefix)
    if template:
        if port is not None:
            raise AppError("--template cannot be used with --port.")
        if name in config.load_sites():
            raise AppError(f"A site named '{name}' already exists.")
        folder = templates.create(template, folder or f"./{name}")
        ui.ok(f"Template created in {folder}")
    site = config.add_site(name, folder, port, allow_external)
    ui.ok(f"Site '{name}' added.")
    if site["type"] == "static":
        report_scan(site["root"])
    else:
        ui.warn(f"Your app must listen on 127.0.0.1:{port} (not 0.0.0.0).")
    if prefix:
        try:
            address = vanity.generate(name, prefix)
        except (AppError, KeyboardInterrupt, OSError):
            shutil.rmtree(config.site_dir(name), ignore_errors=True)
            config.delete_site(name)
            raise
        ui.ok("Your custom address is ready:")
        print(f"\n    {ui.bold(ui.green('http://' + address))}\n")
        ui.warn("Back it up: monstronion backup " + name)
    ui.info(f"Start it with: monstronion start {name}")


def report_scan(folder):
    findings = scan.scan_folder(folder)
    if not findings:
        ui.ok("Privacy scan: no obvious problems found.")
        return 0
    colors = {"HIGH": ui.red, "MEDIUM": ui.yellow, "LOW": ui.dim}
    ui.warn(f"Privacy scan: {len(findings)} finding(s)")
    for severity, path, message in findings[:40]:
        print(f"    {colors[severity](severity.ljust(6))} {path}: {message}")
    if len(findings) > 40:
        print(f"    ... and {len(findings) - 40} more")
    return 1 if any(f[0] == "HIGH" for f in findings) else 0


def scan_site(name):
    site = config.get_site(name)
    if site["type"] != "static":
        raise AppError("The scan works on folder sites only.")
    return report_scan(config.check_root_folder(site["root"]))


def start(name, duration="forever", foreground=False):
    seconds = config.parse_duration(duration)
    config.get_site(name)
    if not deps.find("tor"):
        if not sys.stdin.isatty() or not deps.install():
            deps.require_tor()
    if service.is_installed(name):
        raise AppError(f"'{name}' is a 24/7 service. Disable it first: monstronion service disable {name}")
    site = config.get_site(name)
    if site["type"] == "app" and not diagnose.port_open(site["port"]):
        ui.warn(f"Nothing answers on 127.0.0.1:{site['port']}. Start your app, or visitors get errors.")
    if foreground:
        ui.info("Running in the foreground. Press Ctrl+C to stop.")
        runner.run_foreground(name, seconds)
        return

    def progress(percent):
        if sys.stdout.isatty():
            print(f"\r{ui.purple('[*]')} Connecting to Tor... {percent:3d}%", end="", flush=True)

    ui.info("Starting. The first connection can take a minute.")
    try:
        current = runner.start_background(name, seconds, progress=progress)
    finally:
        if sys.stdout.isatty():
            print()
    if current["bootstrap"] >= 100 and current["onion"]:
        ui.ok("Your site is online!")
        print(f"\n    {ui.bold(ui.green('http://' + current['onion']))}\n")
        ui.info("Open it in Tor Browser. A new address may need a few minutes to be reachable.")
    else:
        ui.warn(f"Still connecting. Check: monstronion list  /  monstronion doctor {name}")
        print_hints(name)
    if seconds:
        ui.info(f"It will stop automatically after {config.human_time(seconds)}.")


def print_hints(name):
    for hint in diagnose.log_hints(runner.tail_log(name, 200)):
        ui.warn(hint)


def stop(name):
    config.get_site(name)
    if service.is_installed(name):
        raise AppError(f"'{name}' is a 24/7 service. Use: monstronion service disable {name}")
    if runner.stop(name):
        ui.ok(f"'{name}' stopped.")
    else:
        ui.info(f"'{name}' is not running.")


def remove(name, assume_yes=False):
    config.get_site(name)
    ui.warn("This permanently deletes the onion address and keys (your website files are kept).")
    if not assume_yes and not ui.confirm(f"Delete '{name}'?"):
        return
    service.disable(name)
    runner.stop(name)
    shutil.rmtree(config.site_dir(name), ignore_errors=True)
    config.delete_site(name)
    ui.ok(f"'{name}' deleted.")


def uninstall(purge=False, assume_yes=False):
    """Hand over to uninstall.sh; it removes this program, so we must not keep running."""
    script = Path(__file__).resolve().parent.parent / "uninstall.sh"
    bash = shutil.which("bash")
    if not script.is_file() or not bash:
        raise AppError("uninstall.sh was not found next to the program.")
    arguments = [bash, str(script)] + (["--purge"] if purge else []) + (["-y"] if assume_yes else [])
    sys.stdout.flush()
    os.execv(bash, arguments)


def service_action(action, name):
    config.get_site(name)
    if action == "enable":
        linger_ok = service.enable(name)
        ui.ok(f"24/7 service enabled for '{name}'. It starts again after a reboot.")
        if not linger_ok:
            ui.warn("Run 'sudo loginctl enable-linger $USER' so it keeps running after logout.")
        ui.info("Get the address with: monstronion list")
    elif service.disable(name):
        ui.ok("Service disabled.")
    else:
        ui.info("No service installed for this site.")


def client_action(action, name, client=None):
    if action == "list":
        clients = auth.list_clients(name)
        print("\n".join(f"  - {c}" for c in clients) if clients else "  Public site (no clients).")
        return
    if not client:
        raise AppError("Give a client name.")
    if action == "add":
        key = auth.add_client(name, client)
        ui.ok(f"Client '{client}' added. The site is now private.")
        print(f"\n    Private key (shown only once): {ui.bold(key)}\n")
        ui.info("The visitor pastes it into Tor Browser when asked.")
    else:
        auth.remove_client(name, client)
        ui.ok(f"Client '{client}' removed.")
        if not auth.list_clients(name):
            ui.warn("No clients left: the site is now PUBLIC.")
    if runner.is_running(name):
        ui.warn(f"Restart the site to apply: monstronion stop {name} && monstronion start {name}")


def open_panel(port=8800):
    def announce(url):
        ui.ok("Control panel is running (this machine only). Open:")
        print(f"\n    {ui.bold(url)}\n")
        ui.info(f"On a VPS, run on your PC:  ssh -L {port}:127.0.0.1:{port} user@server")
        ui.info("Press Ctrl+C to close the panel. Your sites keep running.")

    panel.serve(port, announce)


def help_page(port=8000, onion=False):
    if not (config.DOCS_DIR / "index.html").is_file():
        raise AppError(f"Help page not found in {config.DOCS_DIR}. Download the project again.")
    if onion:
        sites = config.load_sites()
        if "help" not in sites:
            config.add_site("help", str(config.DOCS_DIR))
        elif sites["help"].get("root") != str(config.DOCS_DIR):
            raise AppError("A different site is already named 'help'.")
        start("help")
        return
    try:
        server = create_server(config.DOCS_DIR, port)
    except (OSError, OverflowError):
        raise AppError(f"Cannot open port {port}. Try: monstronion docs --port 8001") from None
    ui.ok(f"Help page: {ui.bold(f'http://127.0.0.1:{port}/')}")
    ui.info(f"On a VPS, run on your PC:  ssh -L {port}:127.0.0.1:{port} user@server")
    ui.info("Press Ctrl+C to close it.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()


def bridge_action(action, line=None):
    if action == "add":
        if not line:
            raise AppError('Give the bridge line in quotes: monstronion bridge add "obfs4 ..."')
        bridges.add(line)
        ui.ok("Bridge saved. Restart your sites to use it.")
    elif action == "clear":
        bridges.clear()
        ui.ok("All bridges removed.")
    else:
        saved = bridges.load()
        print("\n".join(f"  {b}" for b in saved) if saved else "  No bridges (direct connection).")


def doctor(name=None):
    healthy = True
    print()
    for command, (required, purpose) in deps.REQUIREMENTS.items():
        path = deps.find(command)
        if path:
            ui.ok(f"{command}: {path}")
        else:
            ui.warn(f"{command}: missing - {purpose}")
            healthy = healthy and not required
    ui.ok(f"Python {sys.version.split()[0]}")
    if service.available():
        ui.ok("systemd: available (24/7 mode works)")
    else:
        ui.warn("systemd: not available (use 'start' instead of 'service')")
    ui.info(f"Data folder: {config.home()}")
    if name:
        print()
        ui.info(f"Checking site '{name}'")
        for good, message in diagnose.check_site(name):
            (ui.ok if good else ui.warn)(message)
            healthy = healthy and good
    ui.info("Troubleshooting guide: monstronion docs")
    return 0 if healthy else 1


# ---------- interactive menu ----------

MENU = [
    ("1", "Add a website"),
    ("2", "Start a site"),
    ("3", "Stop a site"),
    ("4", "My sites and onion addresses"),
    ("5", "24/7 mode (on / off)"),
    ("6", "Web control panel"),
    ("7", "Privacy scan"),
    ("8", "Private access (client keys)"),
    ("9", "Backup / restore onion keys"),
    ("10", "View logs"),
    ("11", "Check and install requirements"),
    ("12", "Delete a site"),
    ("13", "Help and troubleshooting page"),
    ("14", "Uninstall MONSTRONION HOST"),
    ("0", "Exit"),
]


def pick_site():
    names = sorted(config.load_sites())
    if not names:
        raise AppError("No sites yet. Choose option 1 first.")
    for index, name in enumerate(names, 1):
        print(f"    {index}) {name}")
    choice = ui.ask("Site number or name", "1")
    if choice.isdigit() and 1 <= int(choice) <= len(names):
        return names[int(choice) - 1]
    config.get_site(choice)
    return choice


def menu_add():
    name = ui.ask("Site name (a-z, 0-9, -)", "mysite")
    config.validate_name(name)
    prefix = ui.ask("Custom address start, 1-7 letters (Enter to skip)", "") or None
    print("    1) I have a website folder\n    2) Create one from a template\n    3) I have an app running on a local port")
    source = ui.ask("Source", "1")
    if source == "1":
        add(name, folder=ui.ask("Folder path"), prefix=prefix)
    elif source == "2":
        template = ui.ask(f"Template ({', '.join(templates.TEMPLATES)})", "landing")
        add(name, folder=ui.ask("New folder", f"./{name}"), template=template, prefix=prefix)
    elif source == "3":
        port = ui.ask("Local port", "3000")
        if not port.isdigit():
            raise AppError("The port must be a number.")
        add(name, port=int(port), prefix=prefix)
    else:
        raise AppError("Unknown choice.")


def menu_choice(choice):
    if choice == "1":
        menu_add()
    elif choice == "2":
        name = pick_site()
        start(name, ui.ask("Run for (30m, 2h, 7d, forever)", "forever"))
    elif choice == "3":
        stop(pick_site())
    elif choice == "4":
        show_list()
    elif choice == "5":
        name = pick_site()
        action = "disable" if service.is_installed(name) else "enable"
        if ui.confirm(f"{action.title()} 24/7 mode for '{name}'?", default=True):
            service_action(action, name)
    elif choice == "6":
        open_panel()
    elif choice == "7":
        scan_site(pick_site())
    elif choice == "8":
        name = pick_site()
        action = ui.ask("Action (list, add, remove)", "list")
        if action not in ("list", "add", "remove"):
            raise AppError("Unknown action.")
        client = None if action == "list" else ui.ask("Client name")
        client_action(action, name, client)
    elif choice == "9":
        name = pick_site()
        if ui.ask("Action (backup, restore)", "backup") == "restore":
            ui.ok(f"Restored: {backup.import_keys(name, ui.ask('Backup file path'))}")
        else:
            ui.ok(f"Saved to {backup.export_keys(name)}")
            ui.warn("Anyone with this file can take over your address. Keep it secret.")
    elif choice == "10":
        print("\n".join(runner.tail_log(pick_site(), 30)) or "  (empty)")
    elif choice == "11":
        deps.install()
    elif choice == "12":
        remove(pick_site())
    elif choice == "13":
        help_page()
    elif choice == "14":
        if ui.confirm("Remove the program?"):
            uninstall(purge=ui.confirm("Also delete ALL sites and onion keys? (cannot be undone)"))
    else:
        ui.warn("Unknown option.")


def interactive():
    ui.banner()
    try:
        if deps.missing():
            deps.install()
    except AppError as exc:
        ui.error(str(exc))
    while True:
        print()
        for key, label in MENU:
            print(f"  {ui.purple(key.rjust(2))}  {label}")
        try:
            choice = ui.ask("\n  Choose")
        except (KeyboardInterrupt, EOFError):
            print()
            return 0
        if choice == "0":
            return 0
        try:
            menu_choice(choice)
        except AppError as exc:
            ui.error(str(exc))
        except OSError as exc:
            ui.error(f"System error: {exc}")
        except (KeyboardInterrupt, EOFError):
            print()
            ui.info("Cancelled.")


# ---------- arguments ----------

def build_parser():
    parser = argparse.ArgumentParser(
        prog="monstronion",
        description="MONSTRONION HOST - publish a website as a Tor onion service.",
        epilog="Run without arguments to open the interactive menu.",
    )
    parser.add_argument("--version", action="version", version=f"MONSTRONION HOST {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    p = sub.add_parser("install", help="install missing requirements")
    p.add_argument("-y", "--yes", action="store_true", help="do not ask")

    p = sub.add_parser("add", help="register a website")
    p.add_argument("name")
    p.add_argument("--dir", help="website folder")
    p.add_argument("--port", type=int, help="local app port (Flask, Node, PHP...)")
    p.add_argument("--template", choices=list(templates.TEMPLATES), help="create a starter site")
    p.add_argument("--prefix", help="custom start of the onion address (1-7 letters, needs mkp224o)")
    p.add_argument("--allow-external", action="store_true",
                   help="allow external resources (weakens visitor privacy)")

    p = sub.add_parser("start", help="publish a site")
    p.add_argument("name")
    p.add_argument("--for", dest="duration", default="forever", help="30m, 2h, 7d or forever")
    p.add_argument("--foreground", action="store_true", help="stay attached to this terminal")

    for command, text in (("stop", "take a site offline"), ("logs", "show the Tor log"),
                          ("scan", "privacy scan of a site")):
        sub.add_parser(command, help=text).add_argument("name")

    sub.add_parser("list", help="show sites, status and addresses")

    p = sub.add_parser("service", help="24/7 mode with systemd")
    p.add_argument("action", choices=["enable", "disable"])
    p.add_argument("name")

    p = sub.add_parser("client", help="private access keys")
    p.add_argument("action", choices=["add", "remove", "list"])
    p.add_argument("name")
    p.add_argument("client", nargs="?")

    p = sub.add_parser("backup", help="save the onion keys")
    p.add_argument("name")
    p.add_argument("--output")

    p = sub.add_parser("restore", help="restore onion keys into a new site")
    p.add_argument("name")
    p.add_argument("file")

    p = sub.add_parser("panel", help="open the web control panel")
    p.add_argument("--port", type=int, default=8800)

    p = sub.add_parser("remove", help="delete a site and its keys")
    p.add_argument("name")
    p.add_argument("-y", "--yes", action="store_true")

    p = sub.add_parser("uninstall", help="remove the program (add --purge to delete all data)")
    p.add_argument("--purge", action="store_true", help="also delete all sites and onion keys")
    p.add_argument("-y", "--yes", action="store_true", help="do not ask")

    sub.add_parser("doctor", help="check this system or one site").add_argument("name", nargs="?")

    p = sub.add_parser("docs", help="open the help page (Arabic / English)")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--onion", action="store_true", help="publish it as an onion site")

    p = sub.add_parser("bridge", help="use Tor bridges where Tor is blocked")
    p.add_argument("action", choices=["add", "list", "clear"])
    p.add_argument("line", nargs="?")
    return parser


def dispatch(args):
    command = args.command
    if command == "install":
        return 0 if deps.install(args.yes) else 1
    if command == "add":
        add(args.name, args.dir, args.port, args.template, args.allow_external, args.prefix)
    elif command == "start":
        start(args.name, args.duration, args.foreground)
    elif command == "stop":
        stop(args.name)
    elif command == "list":
        show_list()
    elif command == "logs":
        config.get_site(args.name)
        print("\n".join(runner.tail_log(args.name, 50)) or "(empty)")
    elif command == "scan":
        return scan_site(args.name)
    elif command == "service":
        service_action(args.action, args.name)
    elif command == "client":
        client_action(args.action, args.name, args.client)
    elif command == "backup":
        ui.ok(f"Saved to {backup.export_keys(args.name, args.output)}")
        ui.warn("Anyone with this file can take over your address. Keep it secret.")
    elif command == "restore":
        ui.ok(f"Restored: {backup.import_keys(args.name, args.file)}")
    elif command == "panel":
        open_panel(args.port)
    elif command == "remove":
        remove(args.name, args.yes)
    elif command == "doctor":
        return doctor(args.name)
    elif command == "uninstall":
        uninstall(args.purge, args.yes)
    elif command == "docs":
        help_page(args.port, args.onion)
    elif command == "bridge":
        bridge_action(args.action, args.line)
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if sys.version_info < (3, 8):
        ui.error("Python 3.8 or newer is required.")
        return 1
    try:
        # internal entry point used by background mode and systemd
        if argv[:1] == ["_run"]:
            internal = argparse.ArgumentParser(prog="monstronion _run")
            internal.add_argument("name")
            internal.add_argument("--seconds", type=int)
            args = internal.parse_args(argv[1:])
            runner.run_foreground(args.name, args.seconds)
            return 0
        args = build_parser().parse_args(argv)
        if not args.command:
            if not sys.stdin.isatty():
                build_parser().print_help()
                return 0
            return interactive()
        return dispatch(args)
    except AppError as exc:
        ui.error(str(exc))
        return 1
    except OSError as exc:
        ui.error(f"System error: {exc}")
        return 1
    except (KeyboardInterrupt, EOFError):
        print()
        return 130
