"""Render the production duel blueprint for the standalone browser fixtures."""
from pathlib import Path

from flask import Flask

from harness import _load_module
from path_discovery import detect_duel_html_path


duel_bp = _load_module("games.duel.routes", Path(__file__).resolve().parents[1] / "routes.py").duel_bp


def render_duel():
    app = Flask(__name__, template_folder=str(detect_duel_html_path().parent))
    app.register_blueprint(duel_bp)
    app.testing = True
    return app.test_client().get("/duel").get_data(as_text=True)
