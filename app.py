import os
import re
from ipaddress import IPv4Address, IPv6Address

from flask import Flask, render_template
from flask_socketio import SocketIO


def _valid_origin(origin: str) -> bool:
    # Validate syntax only. Engine.IO compares the original strings exactly.
    match = re.fullmatch(
        r"https?://(\[[0-9a-fA-F:.]+\]|[a-zA-Z0-9.-]+)(?::([1-9][0-9]{0,4}))?",
        origin,
    )
    if not match:
        return False
    host, port = match.groups()
    if port and int(port) > 65535:
        return False
    try:
        if host.startswith("["):
            IPv6Address(host[1:-1])
            return True
        if host.rsplit(".", 1)[-1].isdigit():
            IPv4Address(host)
            return True
    except ValueError:
        return False
    return len(host) <= 253 and all(
        re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
        for label in host.split(".")
    )


def _deployment_settings():
    secret = os.environ.get("MAKGORA_SECRET_KEY", "")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", secret) or len(set(secret.lower())) < 8:
        raise ValueError(
            "MAKGORA_SECRET_KEY requires 64 hex characters with at least 8 distinct "
            "digits. Generate a fresh key with secrets.token_hex(32)."
        )

    origins = [s.strip() for s in os.environ.get("MAKGORA_ALLOWED_ORIGINS", "").split(",")]
    if not all(_valid_origin(origin) for origin in origins):
        raise ValueError("MAKGORA_ALLOWED_ORIGINS requires exact comma-separated HTTP(S) origins")

    host = os.environ.get("MAKGORA_BIND_HOST", "127.0.0.1")
    if not host or any(c.isspace() for c in host):
        raise ValueError("MAKGORA_BIND_HOST must be a nonempty host address")
    port = os.environ.get("MAKGORA_BIND_PORT", "8000")
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        raise ValueError("MAKGORA_BIND_PORT must be an integer from 1 to 65535")
    if os.environ.get("WEB_CONCURRENCY", "1") != "1":
        raise ValueError("WEB_CONCURRENCY must be 1 (single worker only)")
    return secret, origins, host, int(port)


secret_key, allowed_origins, bind_host, bind_port = _deployment_settings()

from games.duel import init_duel
from games.duel.availability import RESOURCE_LIMITS

app = Flask(__name__)
app.config["SECRET_KEY"] = secret_key

socketio = SocketIO(
    app,
    cors_allowed_origins=allowed_origins,
    async_mode="eventlet",
    max_http_buffer_size=RESOURCE_LIMITS.socket_max_buffer_bytes,
)

init_duel(app, socketio)


@app.route("/")
def home():
    return render_template("makgora-home.html")


@app.route("/whats-new")
def whats_new():
    return render_template("whats-new.html")


if __name__ == "__main__":
    socketio.run(app, host=bind_host, port=bind_port, debug=False, use_reloader=False)
