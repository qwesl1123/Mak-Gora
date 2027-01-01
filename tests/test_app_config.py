"""Run separately with the Flask stack installed: python tests/test_app_config.py."""
import hashlib
from html import unescape
import json
import os
from pathlib import Path
import re
import runpy
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from flask_socketio import SocketIO
from jinja2 import FileSystemLoader

from duel_template import duel_bp
from harness import ABILITIES, CLASSES
from path_discovery import detect_duel_html_path


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app.py" if (ROOT / "app.py").is_file() else ROOT.parent.parent / "app.py"
KEY = hashlib.sha256(b"test only").hexdigest()
ORIGIN = "https://arena.example"
# Images the pages show that are not in the repository yet.
MISSING_ART = {f"/static/art/{name}.webp" for name in ("duel", "mak-home-art", "home-pvp-card")}
PAGES = ("/", "/whats-new", "/duel")


def start(**overrides):
    env = {"MAKGORA_SECRET_KEY": KEY, "MAKGORA_ALLOWED_ORIGINS": ORIGIN, **overrides}
    # Exercise app.py and the real Engine.IO middleware without starting the
    # game's sweeper or binding a port. The regression harness stubs Flask.
    modules = {
        "games.duel": SimpleNamespace(init_duel=Mock()),
        "games.duel.availability": SimpleNamespace(
            RESOURCE_LIMITS=SimpleNamespace(socket_max_buffer_bytes=16384)
        ),
    }
    with (
        patch.dict(os.environ, {k: v for k, v in env.items() if v is not None}, clear=True),
        patch.dict(sys.modules, modules),
        patch.object(SocketIO, "run") as run,
    ):
        app = runpy.run_path(str(APP), run_name="__main__")
        run.assert_called_once()
        return app["app"], app["socketio"], run.call_args.kwargs


class DeploymentTests(unittest.TestCase):
    def test_defaults_and_private_listener(self):
        app, socketio, options = start()
        self.assertEqual(app.secret_key, KEY)
        self.assertEqual(socketio.server.eio.cors_allowed_origins, [ORIGIN])
        self.assertEqual((options["host"], options["port"]), ("127.0.0.1", 8000))
        self.assertFalse(options["debug"] or options["use_reloader"])
        for port in (1, 65535):
            _, _, options = start(MAKGORA_BIND_HOST="192.168.10.100",
                                  MAKGORA_BIND_PORT=str(port), WEB_CONCURRENCY="1")
            self.assertEqual((options["host"], options["port"]), ("192.168.10.100", port))

    def test_invalid_configuration(self):
        cases = {
            "MAKGORA_SECRET_KEY": (None, "", " ", "replace-with-generated-secret",
                                   KEY[:-1], "a" * 64, "0123" * 16, "z" + KEY[1:]),
            "MAKGORA_ALLOWED_ORIGINS": (
                None, "", " ", "*", ORIGIN + ",", ", " + ORIGIN, ORIGIN + ",*",
                "https://*.example", "ftp://example", "https://", "localhost:8000",
                ORIGIN + "/", ORIGIN + "/duel", ORIGIN + "?", ORIGIN + "#",
                ORIGIN + "?a=b", ORIGIN + "#frag", "https://user:pw@arena.example",
                "http://a..b", "http://bad host", "https://-host", "http://[::x]",
                "http://300.0.0.1", "http://host:", ORIGIN + ":bad", ORIGIN + ":0",
                ORIGIN + ":65536", "http://host\\evil", "https://foo\nbar",
            ),
            "MAKGORA_BIND_HOST": ("", " ", "bad host"),
            "MAKGORA_BIND_PORT": ("", "-1", "0", "1.5", "65536", "eight", "8_000"),
            "WEB_CONCURRENCY": ("", "0", "-1", "2", "1.0", "many"),
        }
        for name, values in cases.items():
            for index, value in enumerate(values):
                with self.subTest(name=name, index=index):
                    with self.assertRaisesRegex(ValueError, name) as error:
                        start(**{name: value})
                    self.assertNotIn(KEY, str(error.exception))
                    if name == "MAKGORA_SECRET_KEY" and value and len(value) > 1:
                        self.assertNotIn(value, str(error.exception))

    def test_engineio_handshake(self):
        allowed = (ORIGIN, "http://localhost:8000", "http://[::1]:8000", "http://192.168.1.2")
        app, socketio, _ = start(MAKGORA_ALLOWED_ORIGINS=", ".join(allowed))
        client = app.test_client()
        path = "/socket.io/?EIO=4&transport=polling"
        with patch.object(socketio.server.eio, "start_background_task"):
            for origin in allowed:
                response = client.get(path, headers={"Origin": origin})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.data.startswith(b'0{"sid":'))
                self.assertEqual(response.headers["Access-Control-Allow-Origin"], origin)
            for origin in ("http://arena.example", ORIGIN + ":444", ORIGIN + ".evil",
                           "https://sub.arena.example", "http://localhost", "null"):
                response = client.get(path, headers={"Origin": origin})
                self.assertEqual(response.status_code, 400)
                self.assertNotIn("Access-Control-Allow-Origin", response.headers)


class AssetTests(unittest.TestCase):
    def setUp(self):
        self.app, _, _ = start()
        self.app.register_blueprint(duel_bp)
        self.app.jinja_loader = FileSystemLoader(detect_duel_html_path().parent)
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "assets"
        self.app.static_folder = str(self.root)
        self.client = self.app.test_client()
        self.css = self.root / "css/duel-mobile.css"
        self.js = self.root / "js/duel-mobile.js"
        for path in (self.css, self.js):
            path.parent.mkdir(parents=True)
            path.write_bytes(b"/* A */")

    def urls(self):
        response = self.client.get("/duel")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.cache_control.no_cache)
        urls = re.findall(r'(/static/[^"]+\?v=[0-9a-f]+)"', response.get_data(as_text=True))
        self.assertEqual(len(urls), 2)
        return urls

    def test_class_presentation(self):
        html = self.client.get("/duel").get_data(as_text=True)
        self.assertIn("Accuracy minus the defender's Evasion", html)
        self.assertIn("between 15% and 95%", html)
        info = dict(json.loads(re.search(r"const classInfo = new Map\((.+)\);", html)[1]))
        self.assertEqual(list(info), list(CLASSES))
        self.assertCountEqual(re.findall(r'/class (\w+)</span>', html), list(CLASSES) * 2)
        self.assertCountEqual(re.findall(r'class="doc-subtitle" data-class-id="(\w+)"', html), CLASSES.keys())
        for key, data in CLASSES.items():
            self.assertEqual(info[key], {
                "name": data["name"], "description": data["description"],
                "abilities": [a["name"] for a in ABILITIES.values() if key in a.get("classes", ())],
            })
            self.assertIn(f'--{key}-color: {data["color"]};', html)
            card = html.split(f'class="doc-item" data-class-id="{key}">')[1].split("</div>")[0]
            card = unescape(card)
            self.assertIn(f'>{data["name"]}</h4>', card)
            self.assertIn(f'<p>{data["description"]}</p>', card)
            self.assertIn(f'HP: {data["resources"]["hp"]}', card)
            self.assertIn(f'Spirit: {data["base_stats"]["spirit"]}', card)
            self.assertIn(f'Accuracy: {data["base_stats"]["acc"]}%', card)
            self.assertIn(f'Evasion: {data["base_stats"]["eva"]}%', card)

    def test_live_replacements_and_revalidation(self):
        css, js = self.urls()
        self.assertEqual(css.split("?")[1], js.split("?")[1])
        with patch.object(Path, "open", side_effect=AssertionError("rehashed")):
            self.assertEqual(self.urls(), [css, js])
        for index, path in enumerate((self.css, self.js)):
            before = self.urls()
            replacement = path.with_suffix(".tmp")
            replacement.write_bytes(b"/* B */")
            stamp = path.stat().st_mtime_ns
            os.utime(replacement, ns=(stamp, stamp))
            replacement.replace(path)
            after = self.urls()
            self.assertNotEqual(after[index], before[index])
            self.assertEqual(after[1 - index], before[1 - index])
            with self.client.get(after[index]) as response:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data, path.read_bytes())
                self.assertFalse(response.cache_control.no_store)
                headers = {"If-None-Match": response.headers["ETag"]}
            with self.client.get(after[index], headers=headers) as cached:
                self.assertEqual(cached.status_code, 304)
            path.write_bytes(b"/* A */")
            os.utime(path, ns=(stamp, stamp + 2_000_000_000))
            self.assertEqual(self.urls(), [css, js])

    def test_pages_only_use_files_that_are_shipped(self):
        self.app.static_folder = str(APP.parent / "static")
        missing = set()
        for page in PAGES:
            urls = set(re.findall(r"""/static/[^"')\s]+""", self.client.get(page).get_data(as_text=True)))
            self.assertTrue(urls, page)
            for url in urls:
                with self.client.get(url) as response:
                    if response.status_code != 200:
                        missing.add(url)
        self.assertEqual(missing - MISSING_ART, set())

    def test_arena_loader_precedes_blocking_assets(self):
        home, duel = (self.client.get(path).get_data(as_text=True) for path in ("/", "/duel"))
        self.assertRegex(home, r'<a href="/duel" class="[^"]*mode-card-pvp')
        dialog = re.compile(r'<dialog id="arenaLoading".*?</dialog>', re.S)
        self.assertEqual(len(dialog.findall(home)), 1)
        self.assertEqual(dialog.findall(home), dialog.findall(duel))
        for html in (home, duel):
            self.assertLess(html.index("#arenaLoading::backdrop"), html.index('<dialog id="arenaLoading"'))
            self.assertLess(html.index('</dialog>'), html.index('screen.showModal()'))
        for resource in ('rel="stylesheet"', '<script src='):
            self.assertLess(duel.index('screen.showModal()'), duel.index(resource))

    def test_duel_carvings_are_shipped(self):
        self.app.static_folder = str(APP.parent / "static")
        html = self.client.get("/duel").get_data(as_text=True)
        stylesheet = re.search(r'/static/css/duel-art\.css\?v=[0-9a-f]{16}', html)
        self.assertIsNotNone(stylesheet)
        self.assertLess(html.index("duel-special.css"), stylesheet.start())
        with self.client.get(stylesheet.group()) as response:
            self.assertEqual(response.status_code, 200)
            pictures = re.findall(r'url\("\.\./(duel-art/[^"]+\.webp)"\)', response.get_data(as_text=True))
        self.assertTrue(pictures)
        # The form and summon buttons have pictures of their own.
        kinds = re.search(r'/static/css/duel-button-kinds\.css\?v=[0-9a-f]{16}', html)
        self.assertLess(html.index("duel-input.css"), kinds.start())
        with self.client.get(kinds.group()) as response:
            buttons = re.findall(r'url\("\.\./(button-art/[^"]+\.webp)"\)', response.get_data(as_text=True))
        self.assertEqual(len(set(buttons)), 3)
        pictures += buttons
        for picture in pictures:
            with self.client.get("/static/" + picture) as response:
                self.assertEqual(response.status_code, 200, picture)
                self.assertEqual(response.data[8:12], b"WEBP", picture)

    def test_every_page_has_the_tab_icon(self):
        for page in PAGES:
            html = self.client.get(page).get_data(as_text=True)
            for name in ("favicon.ico", "icon-192.png", "apple-touch-icon.png"):
                self.assertEqual(html.count(f"/static/branding/{name}"), 1, (page, name))

    def test_home_shows_the_logo_over_its_own_background(self):
        html = self.client.get("/").get_data(as_text=True)
        body = re.search(r"\n *body \{(.*?)\}", html, re.S)[1]
        self.assertIn('url("/static/art/mak-home-art.webp")', body)
        self.assertEqual(html.count("/static/art/"), 2)
        self.assertRegex(html, r'<h1 class="hero-logo">\s*<img src="/static/branding/')
        self.assertIn('href="/whats-new"', html)

    def test_expansion_logos_are_shipped(self):
        static = APP.parent / "static"
        data = (static / "js/whats-new-data.js").read_text(encoding="utf-8")
        logos = re.findall(r'picture: "/static/([^"]+)"', data)
        self.assertTrue(logos)
        for logo in logos:
            self.assertTrue((static / logo).is_file(), logo)

    def test_pages_fit_the_width_of_a_phone(self):
        # Without this tag a phone ignores the phone layout and shrinks the desktop page.
        for page in PAGES:
            html = self.client.get(page).get_data(as_text=True)
            self.assertRegex(html, r'<meta name="viewport" content="width=device-width, initial-scale=1\.0[",]')

    def test_pages_color_the_area_around_browser_toolbars(self):
        for page in PAGES:
            html = self.client.get(page).get_data(as_text=True)
            color = re.search(r'<meta name="theme-color" content="(#[0-9a-f]{6})"', html)
            self.assertIsNotNone(color, page)
            body = re.search(r"\n *body \{(.*?)\}", html, re.S)[1]
            self.assertIn(f"background-color: {color[1]};", body)

    def test_missing_and_unsafe_paths(self):
        self.css.unlink()
        missing = "/static/css/duel-mobile.css"
        self.assertIn(missing, self.client.get("/duel").get_data(as_text=True))
        self.assertEqual(self.client.get(missing).status_code, 404)
        outside = self.root.parent / "private"
        outside.write_bytes(b"private")
        with self.app.test_request_context():
            helper = self.app.jinja_env.globals["versioned_static"]
            for name in ("../private", str(outside), "css/../../private"):
                with self.assertRaises(ValueError):
                    helper(name)
            with patch.object(Path, "resolve", side_effect=[self.root, outside]):
                with self.assertRaises(ValueError):
                    helper("link")
        self.assertEqual(self.client.get("/static/../private").status_code, 404)


if __name__ == "__main__":
    unittest.main()
