# games/duel/routes.py
import hashlib
from functools import lru_cache
from pathlib import Path

from flask import Blueprint, abort, current_app, render_template, request, url_for
from werkzeug.security import safe_join

from .content.abilities import ABILITIES
from .content.classes import CLASSES

duel_bp = Blueprint("duel", __name__)


def _static_path(filename):
    root = Path(current_app.static_folder).resolve()
    joined = safe_join(str(root), filename)
    if joined is None or ".." in filename.split("/"):
        raise ValueError("Invalid static path")
    path = Path(joined).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Static path outside static folder")
    return path


@duel_bp.before_app_request
def protect_static_root():
    # Flask's lexical traversal checks alone allow links outside the tree.
    if request.endpoint == "static":
        try:
            _static_path(request.view_args["filename"])
        except (OSError, RuntimeError, ValueError):
            abort(404)


@lru_cache(maxsize=128)
def _asset_version(path, signature):
    # Metadata invalidates the cache. Only file bytes determine the URL.
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()[:16]


@duel_bp.app_template_global()
def versioned_static(filename):
    try:
        path = _static_path(filename)
        stat = path.stat()
        signature = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        version = _asset_version(path, signature)
    except FileNotFoundError:
        # Keep the page usable and let the static request report the 404.
        version = None
    return url_for("static", filename=filename, v=version)


@duel_bp.route("/duel")
def duel_page():
    # Use the full records only for server-rendered stats. Keep registry order
    # in the browser even when Flask sorts JSON object keys.
    class_info = [
        (key, {
            "name": data["name"],
            "description": data["description"],
            "abilities": [a["name"] for a in ABILITIES.values() if key in a.get("classes", ())],
        })
        for key, data in CLASSES.items()
    ]

    def doc_order(key):
        return CLASSES[key].get("doc_order", float("inf"))

    docs = sorted(CLASSES, key=doc_order)
    help_ids = sorted(docs, key=lambda key: CLASSES[key].get("help_order", doc_order(key)))
    return render_template(
        "duel.html", classes=CLASSES, class_info=class_info, doc_ids=docs, help_ids=help_ids,
    ), {"Cache-Control": "no-cache"}
