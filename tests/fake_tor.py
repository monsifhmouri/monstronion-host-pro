#!/usr/bin/env python3
"""Stand-in for the tor binary so tests run without network access."""

import sys
import time
from pathlib import Path

torrc = Path(sys.argv[sys.argv.index("-f") + 1]).read_text()
for line in torrc.splitlines():
    if line.startswith("HiddenServiceDir "):
        folder = Path(line.split(" ", 1)[1].strip('"'))
        (folder / "hostname").write_text("a" * 56 + ".onion\n")
        (folder / "hs_ed25519_public_key").write_bytes(b"public")
        secret = folder / "hs_ed25519_secret_key"
        if not secret.exists():
            secret.write_bytes(b"secret")
print("Bootstrapped 100% (done): Done", flush=True)
while True:
    time.sleep(1)
