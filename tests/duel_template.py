"""Render the production duel blueprint for the standalone browser fixtures."""
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from flask import Flask

from harness import _load_module
from path_discovery import detect_duel_html_path, duel_static_directory


duel_bp = _load_module("games.duel.routes", Path(__file__).resolve().parents[1] / "routes.py").duel_bp


def render_duel():
    app = Flask(__name__, template_folder=str(detect_duel_html_path().parent))
    app.register_blueprint(duel_bp)
    app.testing = True
    html = app.test_client().get("/duel").get_data(as_text=True)
    # Both offline fixtures strip external links and scripts.
    static = duel_static_directory()
    css = "\n".join((static / "css" / name).read_text(encoding="utf-8")
                    for name in ("duel-shadowmourne.css", "duel-playback.css", "duel-bar-fx.css", "duel-bar-looks.css",
                                 "duel-spirit-link.css", "duel-special.css"))
    js = "\n".join((static / "js" / name).read_text(encoding="utf-8") for name in (
        "duel-status.js", "duel-status-water.js", "duel-status-mind.js", "duel-status-grave.js",
        "duel-bar-fx.js", "duel-bar-fx-hits.js",
        "duel-bar-fx-crits.js", "duel-bar-fx-heals.js", "duel-bar-fx-crit-heals.js",
        "duel-bar-fx-resources.js", "duel-bar-looks.js", "duel-bar-effects.js", "duel-spirit-link.js",
        "duel-fx-stage.js", "duel-mindgames.js", "duel-apocalypse.js", "duel-plagues.js", "duel-ice-block.js",
        "duel-pet-summons.js", "duel-summon-shadowfiend.js", "duel-summon-ghoul.js", "duel-summon-gargoyle.js", "duel-summon-imp.js",
        "duel-summon-hunter-pets.js", "duel-summon-totem.js",
        "duel-cyclone.js", "duel-wildfire.js", "duel-poison.js", "duel-stealth.js", "duel-dragon-roar.js",
        "duel-turtle-shell.js", "duel-divine-shield.js", "duel-druid-forms.js",
        "duel-pyroblast.js", "duel-lava-lash.js",
        "duel-shadowmourne.js", "duel-dragonwrath.js", "duel-playback.js"))
    return html.replace("</head>", f'<style>{css}</style><script type="text/javascript">{js}</script></head>')


def write_page(data, *scripts):
    """Write the real page with `data` as `fixture` and the test scripts before its own code. Returns its URL."""
    static = duel_static_directory()
    html = re.sub(r'<link\b[^>]*>|<script src=[^>]*></script>', "", render_duel())
    code = "\n".join(Path(__file__).with_name(name).read_text(encoding="utf-8") for name in scripts)
    html = html.replace("<script>", f"<script>const fixture = {json.dumps(data)};\n{code}</script><script>", 1)
    for name in ("duel-mobile", "duel-input"):
        css = (static / "css" / f"{name}.css").read_text(encoding="utf-8")
        js = (static / "js" / f"{name}.js").read_text(encoding="utf-8")
        html = html.replace("</head>", f"<style>{css}</style></head>").replace("</body>", f"<script>{js}</script></body>")
    with NamedTemporaryFile("w", encoding="utf-8", suffix=".html", delete=False) as page:
        page.write(html)
    return Path(page.name).as_uri()
