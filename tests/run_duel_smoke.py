"""Play two turns through the production /duel route and Socket.IO handlers."""
from hashlib import sha256
import logging
import os
from pathlib import Path
import re
import subprocess
from threading import Thread
from urllib.request import urlopen

from flask import Flask, render_template
from flask_socketio import SocketIO
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from duel_template import duel_bp
from harness import SOCKETS
from path_discovery import detect_duel_html_path, duel_static_directory


CLIENT = "https://cdn.socket.io/4.6.1/socket.io.min.js"
FURY = '.mg-tile[data-cmd="fury_of_azzinoth"]'


def check_syntax(app):
    scripts = sorted(duel_static_directory().rglob("*.js"))
    for script in scripts:
        subprocess.run(["node", "--check", str(script)], check=True)
    # Check the JavaScript that Jinja actually emits, including class metadata.
    with app.test_request_context():
        pages = {name: render_template(name) for name in ("makgora-home.html", "whats-new.html")}
    pages["duel.html"] = app.test_client().get("/duel").get_data(as_text=True)
    count = 0
    for name, html in pages.items():
        for code in re.findall(r"<script\b[^>]*>(.*?)</script>", html, re.S | re.I):
            if code.strip():
                print(f"Checking inline script in {name}", flush=True)
                subprocess.run(["node", "--check", "-"], input=code.encode("utf-8"), check=True)
                count += 1
    print(f"PASS syntax of {len(scripts)} shipped files and {count} inline scripts", flush=True)


def socket_client():
    # Serve the exact production client at its original URL, even for offline runs.
    cached = os.getenv("MAKGORA_TEST_SOCKET_CLIENT")
    if cached:
        script = Path(cached).read_bytes()
    else:
        with urlopen(CLIENT, timeout=30) as response:
            script = response.read()
    assert sha256(script).hexdigest() == "d89b054ae27d0aa4ff93a13657a87de9518f21c615d771917aa2b494389e1f58"
    return script


def play(browser, url, client):
    errors = []
    first, second = browser.new_page(), browser.new_page()
    for page in (first, second):
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("response", lambda response: errors.append(response.url)
                if response.request.resource_type in ("stylesheet", "script") and not response.ok else None)
        page.route(CLIENT, lambda route: route.fulfill(body=client, content_type="application/javascript"))
        page.route("https://fonts.googleapis.com/**", lambda route: route.fulfill(body="", content_type="text/css"))
        page.add_init_script("""
          localStorage.setItem("mkg-input-mode", "buttons");
          document.addEventListener("DOMContentLoaded", () => window.sawLoader = document.querySelector("#arenaLoading").open);
        """)
        page.goto(url)
        assert page.evaluate("window.sawLoader") and not errors, errors
        expect(page.locator("#arenaLoading")).to_be_hidden()
        expect(page.locator("#connText")).to_have_text("Connected")
        page.locator("#queueBtn").click()

    for page in (first, second):
        page.wait_for_function("logSync?.phase === 'prep'")
        for command, label, name in [("/class warrior", "#friendlyLabel", "Warrior")] + (
            [("/item weapon twin_blades_azzinoth", "#friendlyWeapon", "Twin Blades")] if page == first else []
        ):
            page.locator("#commandInput").fill(command)
            page.locator("#sendBtn").click()
            expect(page.locator(label)).to_contain_text(name)
        page.locator("#lockBtn").click()

    for page in (first, second):
        page.wait_for_function("logSync.phase === 'combat' && currentTurn === 0")
    match, = SOCKETS.state.duel_rooms.values()
    # Withhold just the first player's next snapshot. Observe real outbound
    # requests, including retries, without intercepting the action callback.
    first.evaluate("""() => {
      window.requests = [];
      socket.onAnyOutgoing(event => requests.push(event));
      const render = socket.listeners("duel_snapshot")[0];
      socket.off("duel_snapshot", render);
      socket.on("duel_snapshot", data => {
        if (!window.held && data.turn === 1) window.held = data;
        else {
          render(data);
          if (data.turn === 1 && currentTurn === 1) {
            window.sawPlayback = !!logSync.pendingChampions &&
              !document.querySelector("#log").innerText.includes("Pass Turn");
          }
        }
      });
    }""")
    first.locator('.mg-tile[data-cmd="basic_attack"]').click()
    assert not match.submitted
    first.locator("#sendBtn").click()
    expect(first.locator(".mg-status")).to_contain_text("accepted")
    second.locator("#passBtn").click()
    second.locator("#sendBtn").click()
    first.wait_for_function("window.held && currentTurn === 1", timeout=15000)
    assert first.evaluate("window.sawPlayback && requests.includes('duel_snapshot_request')")
    for page in (first, second):
        page.wait_for_function("currentTurn === 1 && !logSync.pendingChampions")
        expect(page.locator("#log")).to_contain_text("Pass Turn")
        expect(page.locator("#passBtn")).to_be_enabled()
    assert match.turn == 1 and not match.submitted
    assert first.evaluate("requests.filter(e => e === 'duel_action').length") == 1

    fury = first.locator(FURY)
    expect(second.locator(FURY)).to_have_count(0)
    expect(fury).to_be_enabled()
    green = "rgb(30, 255, 0)"
    stripe = "tile => getComputedStyle(tile, '::before').backgroundColor"
    assert fury.evaluate(stripe) == green
    fury.hover()
    expect(first.locator("#tipName")).to_have_css("color", green)
    fury.click()
    expect(fury).to_have_attribute("aria-pressed", "true")
    assert not match.submitted
    first.locator("#sendBtn").click()
    expect(first.locator(".mg-status")).to_contain_text("Fury of Azzinoth accepted")
    second.locator("#passBtn").click()
    second.locator("#sendBtn").click()
    for page in (first, second):
        page.wait_for_function("currentTurn === 2 && !logSync.pendingChampions")
        log = page.locator("#log").inner_text()
        assert log.count("Turn 1") == log.count("Turn 2") == 1, log
    assert match.turn == 2 and not match.submitted
    first.evaluate('socket.listeners("duel_snapshot")[0](held)')
    assert first.evaluate("currentTurn") == 2
    expect(fury).to_be_disabled()
    expect(fury.locator(".mg-cd")).not_to_be_empty()
    assert fury.evaluate(stripe) == green
    expect(first.locator("#log .log-ability-azzinoth").first).to_have_css("color", green)
    # A typed retry while cooling, or without the weapon, is rejected
    # privately and leaves both players free to make a legal choice.
    for page, reason in ((first, "is on cooldown"), (second, "must be equipped")):
        page.locator("#mgPrefsBtn").click()
        page.locator('input[name="mgInput"][value="text"]').check()
        page.locator("#commandInput").fill("Fury of Azzinoth")
        page.locator("#sendBtn").click()
        expect(page.locator("#log")).to_contain_text(reason)
        expect(page.locator("#passBtn")).to_be_enabled()
        assert not match.submitted and match.turn == 2
    assert not errors, errors


def main():
    app = Flask(__name__, template_folder=str(detect_duel_html_path().parent), static_folder=str(duel_static_directory()))
    app.testing = True
    app.register_blueprint(duel_bp)
    check_syntax(app)
    client = socket_client()
    socketio = SocketIO(app, async_mode="threading", async_handlers=False)
    SOCKETS.register_duel_socket_handlers(socketio)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            play(browser, f"http://127.0.0.1:{server.server_port}/duel", client)
            browser.close()
        print("PASS /duel loading, actions, recovery, playback and weapon buttons")
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == "__main__":
    main()
