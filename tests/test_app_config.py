"""Run separately with the Flask stack installed: python tests/test_app_config.py."""
import hashlib
import os
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from flask_socketio import SocketIO


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app.py" if (ROOT / "app.py").is_file() else ROOT.parent.parent / "app.py"
KEY = hashlib.sha256(b"test only").hexdigest()
ORIGIN = "https://arena.example"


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


if __name__ == "__main__":
    unittest.main()
