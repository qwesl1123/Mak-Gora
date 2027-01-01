# Mak'Gora ⚔️

### *Duel to the Death*

Mak'Gora is a **World of Warcraft–inspired** dueling mini-game — a fun, fast browser game where you queue up and challenge a friend (or a stranger) to a live 1v1 fight to the death. Pick a class, gear up, and outplay your opponent turn by turn using abilities, cooldowns, and combos ripped straight from the spirit of Azeroth.

> This is a fan project built for fun, inspired by WoW's classes and combat — not affiliated with or endorsed by Blizzard.

## 🚧 Active Development

Mak'Gora is under active, ongoing development. The 1v1 PvP duel is live today, and the in-game mode select already teases what's coming next:

- **Mak'Gora (PvP)** — ✅ live now
- **Dungeons** — single-player PvE — 🔒 coming soon
- **Raids** — epic encounters — 🔒 coming soon
- **More Modes** — 🔒 uncharted realms

Automated validation is in place. Reliability fixes and expansion safeguards come next, followed by the remaining classes and then larger PvE work. See the [Roadmap](ROADMAP.md) for progress.

Expect frequent balance passes, new abilities, and new modes as this keeps growing.

## ✨ Notable Features

- **10 playable classes** — Warrior, Mage, Rogue, Warlock, Druid, Paladin, Priest, Hunter, Shaman, and Death Knight, each with authentic resource systems (Rage, Mana, Energy, Runic Power) and their own playstyle
- **Druid shapeshifting** — swap between Bear, Cat, Moonkin, and Tree forms, each with its own resource and kit
- **Real-time PvP duels** — matchmaking and live combat resolved over WebSockets, so you and a friend can jump straight into a fight
- **Deep spell system** — dozens of named abilities per class (Pyroblast, Mortal Strike, Kidney Shot, Vampiric Touch, Chain Lightning, and more), with dice-roll + stat-scaling damage and real hit/crit/mitigation math
- **DoTs, crowd control & cooldowns** — Corruption, Agony, Fear, Stuns, Ice Block, Divine Shield, Power Word: Shield, and other classic defensive/offensive tools
- **Pets & totems with their own AI** — summon companions like the Imp, Shadowfiend, Frostsaber, or Mana Tide Totem that act on their own each turn
- **Gear & loot** — equip weapons, armor, and trinkets, including legendary items like Thunderfury and Twin Blades of Azzinoth with unique passive effects
- **Live "War Council" panel** — track active pets, totems, and stealth status for both duelists mid-fight
- **Deterministic combat rolls** — seeded per-match RNG keeps fights fair and reproducible

## 🚀 Running It Yourself

### Python environment

Use **CPython 3.12** for the supported local and CI environment. From the
checkout root, create a fresh virtual environment outside the source tree.

On Linux or macOS, run

```sh
python3.12 -m venv ../makgora-venv
. ../makgora-venv/bin/activate
```

On Windows PowerShell, run

```powershell
py -3.12 -m venv ..\makgora-venv
..\makgora-venv\Scripts\Activate.ps1
```

For a runtime installation, use the manifest from the same revision as the application.

```sh
python -m pip install -r requirements.txt
python -m pip check
```

For development and testing, install the development manifest in a fresh
environment. It includes the runtime manifest and Playwright. The frontend
check also needs Node on PATH and Playwright's Chromium browser.

```sh
python -m pip install -r requirements-dev.txt
python -m pip check
python -m playwright install chromium
```

You can [run validation](#validating-changes) directly in the flat checkout.
The pins describe the tested environment. The live server's package versions
have not been verified.

### Application layout

Launch from the **deployed application root**. The source checkout is flat.
Keep `app.py` at the root, the HTML files under `templates/`, and the
duel package under `games/duel/`. In that package, put `abilities.py`, `balance.py`,
`classes.py`, `items.py` and `pets.py` under `content/`. Keep `__init__.py`,
`availability.py`, `routes.py`, `sockets.py` and `state.py` at package level.
The remaining game modules go under `engine/`.

Copy everything in the `static/` folder into `static/` beside `app.py`, then
copy the shared `arena-loading.html` first, then `duel.html`, `makgora-home.html` and `whats-new.html` into `templates/`
from the same revision. Open `/`, `/whats-new` and `/duel` and check in the
browser's network panel that each file under `/static/` loads with HTTP 200.

Keep the server's own `static/art/` folder when you copy. The pages show
`duel.webp`, `mak-home-art.webp` and `home-pvp-card.webp` from it, and these
images are not in this repository yet. Without them the pages still work, but
their artwork stays empty. The logo and the tab icon are in `static/branding/`,
so copying them never touches that folder.

### Static asset updates

For the initial upgrade, copy `routes.py` to `games/duel/routes.py` and
`duel.html` to `templates/duel.html` together with the assets above. Restart
Gunicorn once to load the Python and template changes. No Git checkout,
build step, extra dependency or proxy change is required.

For later CSS or JavaScript updates, copy the new file to a temporary name
in the same directory, then rename it over the live file. This avoids partial
reads and changes file identity even when size and modification time match.
No worker restart is needed. Navigate to `/duel` again and check that the
changed file has a new `?v=` value and loads with HTTP 200. Open tabs need
a reload. The query identifies content for caching and does not archive old files.

Flask asks browsers to revalidate `/duel` on navigation. Static responses keep
their ordinary validators, so an unchanged asset can return HTTP 304. Missing
files get an unversioned URL and return HTTP 404 until restored.

For local development in a POSIX shell, open `http://localhost:8000` after running

```sh
export MAKGORA_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export MAKGORA_ALLOWED_ORIGINS=http://localhost:8000
python app.py
```

For LAN testing, set the bind host to the backend's private interface and
allow the exact URL origin used by the browser, e.g. `http://192.168.10.100:8000`.

### Production deployment

1. **Replace the compromised signing key.** Never reuse the old committed key.
   Generate a fresh key privately with
   `python -c "import secrets; print(secrets.token_hex(32))"`.
   Store it only in the deployment environment. Keep it stable across restarts.
2. **Set the environment before startup.** `.env.example` is a template.
   The application does not load files or export variables automatically.
   For systemd, copy the template to a protected file outside Git such as
   `/etc/makgora.env` (root-owned, mode 0600), replace the example values,
   and set `EnvironmentFile=/etc/makgora.env` under `[Service]`.

| Variable | Required or default | Value |
| --- | --- | --- |
| `MAKGORA_SECRET_KEY` | Required | 64 hex characters from the generator above, at least 8 distinct hex digits ignoring case |
| `MAKGORA_ALLOWED_ORIGINS` | Required | Comma-separated exact browser origins, e.g. `https://makgora.example.com` |
| `MAKGORA_BIND_HOST` | `127.0.0.1` | Backend interface reachable by the proxy |
| `MAKGORA_BIND_PORT` | `8000` | Integer from 1 to 65535 |
| `WEB_CONCURRENCY` | Unset | Only `1` is supported if set |

Use the externally visible HTTPS origin in production. Include a non-default
port if the browser sends one. For multiple origins, an example is
`https://makgora.example.com,http://localhost:8000`. Empty entries, wildcards,
credentials, paths (including a trailing slash), queries and fragments fail
startup. Socket.IO compares the scheme, hostname and port exactly. Clients
can omit or forge Origin outside browsers. Keep authentication requirements
and reverse-proxy rate limits separate from browser origin protection.

3. **Configure Nginx Proxy Manager.** Create a Proxy Host for the public domain,
   enable HTTPS with a valid certificate, Force SSL and Websockets Support.
   Forward HTTP and WebSocket upgrades, including `/socket.io/`, to the backend
   over the private network. Preserve the browser's Origin. TLS ends at the
   proxy. Use loopback if it shares the backend's network namespace. For a
   separate VM, host or container use a reachable private bind address such
   as `192.168.10.100` (illustrative) and forward to that address on port 8000.
   A private bind alone permits other reachable clients. Firewall the backend
   port to allow only the trusted proxy and explicitly authorized clients.
4. **Run exactly one process and one Eventlet worker** with `python app.py`.
   For systemd use the application root as `WorkingDirectory` and the equivalent
   absolute paths in `ExecStart`. Reload systemd after unit edits and restart
   the service after any configuration change. Invalid settings stop startup.
   The worker check cannot detect separately launched copies or replicas.
   Queues, matches, SID mappings, limiters, locks and the sweeper are local to
   one process. Restarts discard active duels and queued players.
5. **Rotate** by generating a new secret, replacing the environment value and
   restarting the application. This invalidates data signed with the old key.

For Socket.IO HTTP 400 errors, compare the browser's exact Origin with the
allowlist, including scheme and port. For 502 or failed upgrades, check the
listener and firewall from the proxy, the upstream HTTP address, the public
certificate and WebSocket forwarding. Restart after fixing the environment.

### Resource limits

Each duel retains the latest 500 combat-log entries while snapshots continue
to expose the latest 30. Inbound Socket.IO messages are limited to 16 KiB.
Set `MAKGORA_MAX_RETAINED_LOG_ENTRIES` or
`MAKGORA_SOCKET_MAX_BUFFER_BYTES` before startup to override those defaults.
The retained-log value must be at least 30 and the socket buffer at least 4096
bytes; invalid explicit values stop startup with a configuration error.

Combat log numbering starts at 1 for each match. Snapshots identify the match,
first included entry, latest sequence and oldest retained entry with
`match_id`, `log_start`, `log_length` and `log_retained_start`. An empty range
starts one past the latest sequence. The browser starts at zero and requests
the missing suffix after its last processed entry when a turn exceeds the
snapshot window. Only a participant can recover their own view, including
during the ended-room grace period. Recovery does not extend the duel.

The browser reports expired entries before resuming at the oldest available
entry. If three four-second attempts fail, it reports the gap and leaves the
cursor in place. The final banner waits for the last entries. Visible history
keeps 500 combat rows and 200 chat messages across matches, independently of
the server limit and the current match cursor.

Matchmaking retains at most 100 queued Socket.IO SIDs and 50 duel rooms by
default. Queue entries expire after 15 minutes, both lazily when matchmaking is
accessed and proactively by the lifecycle sweeper. Expired clients receive a
SID-local notice and must queue again. `MAKGORA_MAX_QUEUED_SIDS`,
`MAKGORA_MAX_ACTIVE_ROOMS`, and `MAKGORA_QUEUE_TTL_SECONDS` override these
values. Room IDs use a process-lifetime monotonic sequence and are not reused
after cleanup.

Retained rooms use these default monotonic lifecycle deadlines:

| Phase | Idle expiration | Absolute expiration / grace |
| --- | --- | --- |
| Prep | 10 minutes | 30 minutes absolute |
| Combat | 15 minutes | 2 hours absolute |
| Ended | n/a | 2 minutes after the duel ends |

Queueing again after a finished duel leaves its room at once. The opponent
keeps the result and chat until the grace period ends. When both players have
left, the room closes immediately.

The one process-local sweeper runs every 30 seconds. Deadlines are inclusive:
a room or queue entry is eligible when `now >= deadline`. Accepted
state-changing prep submissions, a SID's first lock-in, the prep-to-combat
transition, and accepted first action submissions for a turn refresh idle
activity. Malformed, rejected, duplicate, unauthorized, or throttled events do
not; neither do queue requests, snapshots, system messages, or chat. Absolute
deadlines never refresh.

Override lifecycle values with
`MAKGORA_PREP_IDLE_TTL_SECONDS`,
`MAKGORA_PREP_ABSOLUTE_TTL_SECONDS`,
`MAKGORA_COMBAT_IDLE_TTL_SECONDS`,
`MAKGORA_COMBAT_ABSOLUTE_TTL_SECONDS`,
`MAKGORA_ENDED_GRACE_SECONDS`, and
`MAKGORA_LIFECYCLE_SWEEP_INTERVAL_SECONDS`. Every value must be finite and
positive. Prep/combat absolute TTLs must be at least their corresponding idle
TTLs; invalid explicit configuration stops startup.

Admission uses one Eventlet registry semaphore, and each match uses one
Eventlet semaphore for setup, gameplay operations, disconnect, and lifecycle
cleanup. The lock order is match semaphore then registry semaphore. The
sweeper never waits for a busy match; disconnect waits cooperatively for only
the affected match. All room removal uses one atomic state-detachment path,
with Socket.IO notices/closure and FIFO capacity-recovery setup performed after
locks are released. A detached room can promote at most one successfully
delivered waiting pair. If replacement setup fails, the replacement is detached
immediately, both SIDs receive direct retry notices, any partial Socket.IO room
is closed, and the same capacity slot is retried with the next FIFO pair. Failed
players are not automatically requeued, stale replacements are not reported as
successful, and individual transport failures do not stop later cleanup. This
uses no setup lease or deferred-cleanup state.

Expiration may occur up to one sweep interval late when a match is busy.
This is intentional and avoids cleanup leases or a deferred-operation state
machine.

High-frequency client events use per-SID token buckets:

| Event | Sustained rate | Burst |
| --- | --- | --- |
| `duel_queue` | 3 events / 10 seconds | 3 |
| `duel_prep_submit` | 12 events / 10 seconds | 12 |
| `duel_lock_in` | 4 events / 10 seconds | 4 |
| `duel_action` | 10 events / 10 seconds | 8 |
| `duel_chat` | 8 events / 10 seconds | 5 |
| `duel_log_sync_request` | 3 events / 10 seconds | 2 |
| `duel_snapshot_request` | 3 events / 10 seconds | 2 |

Snapshot and log recovery have separate buckets using the same `LOG_SYNC`
settings. A connected player who misses a turn update can request a private
snapshot without repeating their action.
Use `MAKGORA_<QUEUE|PREP|LOCK|ACTION|CHAT|LOG_SYNC>_RATE_EVENTS`,
`MAKGORA_<QUEUE|PREP|LOCK|ACTION|CHAT|LOG_SYNC>_RATE_WINDOW_SECONDS`, and
`MAKGORA_<QUEUE|PREP|LOCK|ACTION|CHAT|LOG_SYNC>_RATE_BURST` to override a category.
Throttle warnings are limited to one per SID every 2 seconds, configurable with
`MAKGORA_THROTTLE_WARNING_COOLDOWN_SECONDS`.

At most 1,000 limiter records are retained; `MAKGORA_MAX_LIMITER_SIDS`
overrides the cap. A new SID at capacity evicts the least-recently-seen record
with a deterministic SID tie-breaker, and disconnect removes its record
immediately. A client that rotates through many new SIDs can reset its
individual SID rate, but queue and room caps still bound retained matchmaking
state. The limits are per SID, not per IP, so two tabs on one computer remain
independent. Proxy-level and identity-based controls remain external.

Lifecycle state remains process-local. Multiple application workers are not
supported.

## Development Documentation

- [Roadmap](ROADMAP.md) — current development phase and class progress
- [Agent and Architecture Rules](AGENTS.md) — mandatory engine and contribution contracts
- [New Class Specification](CLASS_IMPLEMENTATION.md) — reusable, class-neutral design template and completion checklist (copy it per class; never fill in the template itself)

### Validating Changes

With the development environment active, run all three commands from the checkout
root, even if one fails.

```bash
python tests/run_all_tests.py
python tests/test_app_config.py
python tests/run_duel_smoke.py
```

The frontend check validates shipped JavaScript and plays two turns on a
temporary loopback server. It downloads the Socket.IO client used by the page
and verifies its SHA-256 digest. For offline runs set `MAKGORA_TEST_SOCKET_CLIENT`
to a local copy of [the same client](https://cdn.socket.io/4.6.1/socket.io.min.js).

The aggregate runner executes each standard suite once in its own subprocess,
continues after failures and exits successfully only if all five pass. The
individual runners remain available for targeted development.

```bash
python tests/run_regression.py
python tests/run_architecture_guardrails.py
python tests/run_source_kind_validation.py
python tests/run_effect_tags_validation.py
python tests/run_subschool_validation.py
```

The regression harness stubs Flask. The separate configuration tests use
real Flask and Engine.IO for startup, handshake and asset checks. They supply
isolated test settings and temporary assets. No deployment credentials,
listening server or database are needed.

### GitHub Actions

[Mak'Gora CI](https://github.com/qwesl1123/Mak-Gora/actions/workflows/ci.yml) runs on pull requests targeting
`main` and pushes to `main`. It also supports manual runs from the Actions tab
once the workflow is on the default branch. Inspect the logs there or in the
pull request's **Checks** tab.

Require all three status checks in the branch protection rule or ruleset for `main`.

| Check | Command |
| --- | --- |
| Engine and validation suites | `python tests/run_all_tests.py` |
| Application configuration | `python tests/test_app_config.py` |
| Frontend syntax and duel smoke | `python tests/run_duel_smoke.py` |

Each job installs the development manifest and runs `python -m pip check`.
A failure in one job leaves the others running and fails the workflow.

### Maintaining dependencies

Keep direct and transitive runtime versions pinned in `requirements.txt`.
This keeps Flask's template stack, the Socket.IO and Engine.IO transports,
and Eventlet's DNS and greenlet dependencies reproducible. Add any future
test-only pins to `requirements-dev.txt`. For a targeted update, resolve the
affected packages in a clean environment, review the version changes with
`python -m pip freeze`, then reinstall from the updated manifests in a fresh
environment. Run `python -m pip check` and all three validation commands before
merging. Avoid unrelated upgrades.

## Have Fun

Grab a friend, jump into the queue, and see who's the better duelist. May the RNG gods be kind.
