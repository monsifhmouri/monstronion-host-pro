"""Terminal colors, banner and prompts."""

import os
import sys

from . import __version__

_COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ


def paint(text, code):
    return f"\033[{code}m{text}\033[0m" if _COLOR else str(text)


def green(t):
    return paint(t, "92")


def red(t):
    return paint(t, "91")


def yellow(t):
    return paint(t, "93")


def purple(t):
    return paint(t, "95")


def bold(t):
    return paint(t, "1")


def dim(t):
    return paint(t, "2")


def ok(msg):
    print(f"{green('[+]')} {msg}")


def info(msg):
    print(f"{purple('[*]')} {msg}")


def warn(msg):
    print(f"{yellow('[!]')} {msg}")


def error(msg):
    print(f"{red('[x]')} {msg}", file=sys.stderr)


BANNER = r"""
 __  __  ___  _  _ ___ _____ ___  ___  _  _ ___ ___  _  _
|  \/  |/ _ \| \| / __|_   _| _ \/ _ \| \| |_ _/ _ \| \| |
| |\/| | (_) | .` \__ \ | | |   / (_) | .` || | (_) | .` |
|_|  |_|\___/|_|\_|___/ |_| |_|_\\___/|_|\_|___\___/|_|\_|
                          H  O  S  T
"""


def banner():
    print(purple(BANNER))
    print(f"  {bold('Your site. Your onion. Your terminal.')}   v{__version__}")
    print(dim("  by Monsif Hmouri  |  t.me/monstr_m1nd\n"))


def ask(prompt, default=""):
    suffix = f" [{default}]" if default else ""
    answer = input(f"{purple('>')} {prompt}{suffix}: ").strip()
    return answer or default


def confirm(prompt, default=False):
    hint = "Y/n" if default else "y/N"
    answer = input(f"{yellow('?')} {prompt} ({hint}): ").strip().lower()
    return default if not answer else answer in ("y", "yes")
