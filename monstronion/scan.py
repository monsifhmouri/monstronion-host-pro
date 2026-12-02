"""Privacy scan: find things that could reveal who runs the site."""

import os
import re
from pathlib import Path

SECRET_NAMES = re.compile(
    r"(\.env.*|\.git|\.ssh|\.htpasswd|id_(rsa|ed25519|ecdsa)|.*\.(pem|key|sql|sqlite|db|bak|kdbx))",
    re.I,
)
EXTERNAL = re.compile(
    r"""(?:<(?:script|img|iframe|video|audio|source)\b[^>]*?\ssrc\s*=\s*["']?
        |<link\b[^>]*?\shref\s*=\s*["']?
        |url\(\s*["']?
        |@import\s+["'])
        ((?:https?:)?//[^"'\s)>]+)""",
    re.I | re.X,
)
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[A-Za-z]{2,}\b")
IPV4 = re.compile(r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])")
TEXT_TYPES = {".html", ".htm", ".css", ".js", ".json", ".txt", ".md", ".xml", ".svg"}
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}
MAX_TEXT = 2 * 1024 * 1024


def scan_folder(folder):
    """Return a list of (severity, relative_path, message)."""
    root = Path(folder).resolve()
    findings = []
    if not (root / "index.html").is_file() and not (root / "index.htm").is_file():
        findings.append(("MEDIUM", ".", "No index.html: the home page will show 404."))
    for current, dirs, files in os.walk(root):
        for entry in dirs + files:
            rel = str(Path(current, entry).relative_to(root))
            if SECRET_NAMES.fullmatch(entry):
                findings.append(("HIGH", rel, "Sensitive file or folder inside the site."))
        dirs[:] = [d for d in dirs if d != "node_modules" and (not d.startswith(".") or d == ".well-known")]
        for filename in files:
            path = Path(current, filename)
            rel = str(path.relative_to(root))
            suffix = path.suffix.lower()
            if path.is_symlink() and root not in path.resolve().parents:
                findings.append(("MEDIUM", rel, "Link pointing outside the site (will not be served)."))
                continue
            if not path.is_file():
                continue
            try:
                if suffix in IMAGE_TYPES:
                    with open(path, "rb") as fh:
                        head = fh.read(262144)
                    if b"Exif\x00\x00" in head or b"eXIf" in head:
                        findings.append(("HIGH", rel, "Image has EXIF data (may include GPS or device)."))
                elif suffix in TEXT_TYPES and path.stat().st_size <= MAX_TEXT:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                    for url in sorted(set(EXTERNAL.findall(text))):
                        findings.append(("MEDIUM", rel, f"Loads an external resource: {url[:80]}"))
                    if EMAIL.search(text):
                        findings.append(("LOW", rel, "Contains an e-mail address."))
                    public_ips = [
                        ip for ip in IPV4.findall(text)
                        if not ip.startswith(("127.", "0.", "10.", "192.168."))
                    ]
                    if public_ips and suffix != ".svg":
                        findings.append(("LOW", rel, f"Contains an IP-like value: {public_ips[0]}"))
            except OSError:
                findings.append(("LOW", rel, "Could not be read."))
    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    return sorted(findings, key=lambda f: (order[f[0]], f[1]))
