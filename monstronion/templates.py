"""Starter websites (self-contained: no external requests)."""

from pathlib import Path

from .config import AppError

PAGE = """<!doctype html>
<html lang="{lang}" dir="{direction}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="stylesheet" href="/style.css">
</head>
<body>
<main>
{body}
</main>
</body>
</html>
"""

STYLE = """:root{--bg:#0d0a14;--card:#171122;--text:#ece8f5;--accent:#a970ff}
*{box-sizing:border-box;margin:0}
body{background:var(--bg);color:var(--text);font:17px/1.7 system-ui,sans-serif;padding:48px 16px}
main{max-width:720px;margin:auto}
h1{color:var(--accent);font-size:2.2rem;margin-bottom:12px}
section,article{background:var(--card);border:1px solid #2b2040;border-radius:12px;padding:22px;margin-top:18px}
h2{font-size:1.2rem;margin-bottom:6px}
"""

TEMPLATES = {
    "landing": ("en", "ltr", "My Onion Site",
                "<h1>Welcome</h1>\n<p>This site is online on the Tor network.</p>\n"
                "<section><h2>About</h2><p>Edit index.html to make it yours.</p></section>"),
    "portfolio": ("en", "ltr", "Portfolio",
                  "<h1>Your Name</h1>\n<p>Developer</p>\n"
                  "<section><h2>Project one</h2><p>Short description.</p></section>\n"
                  "<section><h2>Project two</h2><p>Short description.</p></section>"),
    "blog": ("en", "ltr", "Onion Blog",
             "<h1>Onion Blog</h1>\n<article><h2>First post</h2><p>Write something here.</p></article>"),
    "arabic": ("ar", "rtl", "موقعي",
               "<h1>أهلاً بك</h1>\n<p>هذا الموقع يعمل على شبكة تور.</p>\n"
               "<section><h2>من نحن</h2><p>عدّل ملف index.html كما تريد.</p></section>"),
}


def create(template, folder):
    if template not in TEMPLATES:
        raise AppError(f"Unknown template. Choose: {', '.join(TEMPLATES)}")
    target = Path(folder).expanduser()
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise AppError(f"Folder is not empty: {target}")
    target.mkdir(parents=True, exist_ok=True)
    lang, direction, title, body = TEMPLATES[template]

    def page(page_title, page_body):
        return PAGE.format(lang=lang, direction=direction, title=page_title, body=page_body)

    (target / "index.html").write_text(page(title, body), encoding="utf-8")
    (target / "style.css").write_text(STYLE, encoding="utf-8")
    (target / "404.html").write_text(page("404", "<h1>404</h1>"), encoding="utf-8")
    return target.resolve()
