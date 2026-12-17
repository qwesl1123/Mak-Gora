"""Run python tests/run_legendary_fx.py and open the printed local URL in a browser.

Build a standalone copy with the real template DOM and inline renderers, no
network, and controlled scheduling. No browser automation package is needed.
"""
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from path_discovery import detect_duel_html_path


if __name__ == "__main__":
    template = detect_duel_html_path().read_text(encoding="utf-8")
    fixture = Path(__file__).with_name("legendary_fx.js").read_text(encoding="utf-8")
    template = re.sub(r"<link\b[^>]*>|<script src=[^>]*></script>", "", template)
    template = template.replace("<script>", f"<script>{fixture}</script><script>", 1)
    with NamedTemporaryFile("w", encoding="utf-8", suffix=".html", delete=False) as page:
        page.write(template)
    print(Path(page.name).as_uri())
