#!/usr/bin/env python3
"""Stand-in for mkp224o."""

import sys
from pathlib import Path

args = sys.argv[1:]
if "fail" in args[-1]:
    sys.exit("boom")
prefix = args[-1]
out = Path(args[args.index("-d") + 1])
address = prefix + "a" * (56 - len(prefix)) + ".onion"
folder = out / address
folder.mkdir()
(folder / "hostname").write_text(address + "\n")
(folder / "hs_ed25519_public_key").write_bytes(b"public")
(folder / "hs_ed25519_secret_key").write_bytes(b"secret")
