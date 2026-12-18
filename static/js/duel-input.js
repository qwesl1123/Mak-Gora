/* Loaded after the duel renderers. Adds a Preferences toggle (typed commands vs ability buttons).
   Buttons call the production submitDuelAction(); abilities, costs and tooltips come from the Champion's Codex DOM. */
(() => {
  const STORE = "mkg-input-mode";
  const RES = { mana: "mp", rage: "rage", energy: "energy" };
  const header = document.querySelector(".header");
  const controls = document.querySelector(".controls");
  if (!header || !controls) return;

  let mode = "text", classKey = "", cooldowns = {}, resId = "mp", resValue = 0;
  let action = null, tiles = [], hotkeys = [];
  try { if (localStorage.getItem(STORE) === "buttons") mode = "buttons"; } catch {}

  const make = (tag, props, text) => {
    const node = Object.assign(document.createElement(tag), props);
    if (text !== undefined) node.textContent = text;
    return node;
  };

  // ── Preferences ─────────────────────────────────────────────
  const prefBtn = make("button", { type: "button", className: "mg-prefs-btn", id: "mgPrefsBtn" });
  prefBtn.setAttribute("aria-expanded", "false");
  prefBtn.setAttribute("aria-controls", "mgPrefs");
  prefBtn.setAttribute("aria-label", "Preferences");
  prefBtn.innerHTML = '<span aria-hidden="true">⚙</span><span class="mg-prefs-label"> Preferences</span>';

  const panel = make("div", { className: "mg-prefs", id: "mgPrefs", hidden: true });
  panel.innerHTML = `
    <h2>Combat Input</h2>
    <label class="mg-opt"><input type="radio" name="mgInput" value="text">
      <span><b>Type commands</b><small>Enter an ability name, then press Execute.</small></span></label>
    <label class="mg-opt"><input type="radio" name="mgInput" value="buttons">
      <span><b>Cast with buttons</b><small>Tap an ability to select it, then press Execute to confirm. Keys 1&ndash;9 select.</small></span></label>
    <p class="mg-note">Choosing a class and equipment still uses <span class="kbd">/class</span> and <span class="kbd">/item</span> during preparation.</p>`;
  header.append(prefBtn, panel);

  function togglePanel(open) {
    panel.hidden = !open;
    prefBtn.setAttribute("aria-expanded", String(open));
    if (open) panel.querySelector("input:checked")?.focus();
  }
  prefBtn.addEventListener("click", event => { event.stopPropagation(); togglePanel(panel.hidden); });
  panel.addEventListener("click", event => event.stopPropagation());
  document.addEventListener("click", () => togglePanel(false));
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !panel.hidden) { togglePanel(false); prefBtn.focus(); }
  });
  panel.addEventListener("change", event => setMode(event.target.value, true));

  // ── Ability catalog (read live from the Codex) ──────────────
  function parseCost(text) {
    const match = /(\d+)\s*([a-z]+)?/i.exec(text || "");
    return match ? { n: +match[1], unit: RES[(match[2] || "").toLowerCase()] || "" } : { n: 0, unit: "" };
  }

  function catalog(key) {
    const groups = [];
    document.querySelectorAll(".documentation h4.doc-subtitle").forEach(sub => {
      const label = sub.textContent.trim().toLowerCase();
      if (label !== "general" && label !== key) return;
      const grid = sub.nextElementSibling;
      if (!grid) return;
      const lanes = grid.matches(".druid-lanes") ? [...grid.querySelectorAll(".druid-lane")] : [grid];
      lanes.forEach(lane => {
        const entries = new Map();
        lane.querySelectorAll(".doc-item").forEach(item => {
          const stats = [...item.querySelectorAll(".stat")];
          const commands = stats.find(s => /^Commands?:/i.test(s.textContent.trim()))?.querySelectorAll(".kbd");
          if (!commands) return;
          const costText = stats.find(s => /^Cost:/i.test(s.textContent.trim()))?.textContent.replace(/^Cost:\s*/i, "").trim() || "";
          const form = item.matches(".druid-form-master");
          // Penance shares one card. Hunter calls also have individual cards.
          commands.forEach(key => {
            const cmd = key.textContent.trim();
            if (!cmd || cmd.startsWith("/")) return;
            const name = commands.length === 1 ? item.querySelector("h4").textContent.trim()
              : (abilityNames[cmd] || cmd.replaceAll("_", " "));
            entries.set(cmd, { name, cmd, costText: form ? "Shift form" : costText, cost: parseCost(costText) });
          });
        });
        const items = [...entries.values()];
        if (items.length) groups.push({ label: lane.matches(".druid-lane") ? items[0].name : "", items });
      });
    });
    return groups;
  }

  // ── Action bar ──────────────────────────────────────────────
  const bar = make("div", { className: "mg-actionbar", id: "mgActionbar" });
  const status = make("div", { className: "mg-status" });
  status.setAttribute("aria-live", "polite");
  bar.setAttribute("role", "group");
  bar.setAttribute("aria-label", "Abilities");
  controls.prepend(bar, status);
  const canHover = matchMedia("(hover: hover)");

  function build() {
    bar.replaceChildren();
    tiles = [];
    hotkeys = [];
    if (!classKey) return;
    bar.style.setProperty("--cls", `var(--${classKey}-color, var(--gold-dark))`);
    catalog(classKey).forEach(group => {
      if (group.label) bar.append(make("div", { className: "mg-group" }, group.label));
      group.items.forEach(a => {
        const tile = make("button", { type: "button", className: "mg-tile" });
        tile.dataset.cmd = a.cmd;
        tile.append(
          make("span", { className: "mg-name" }, a.name),
          make("span", { className: "mg-cost" }, a.costText || "Free"),
          make("span", { className: "mg-cd" }),
        );
        if (hotkeys.length < 9) {
          hotkeys.push(tile);
          tile.prepend(make("kbd", { className: "mg-key" }, String(hotkeys.length)));
        }
        tile.addEventListener("click", () => select(a.cmd));
        tile.addEventListener("mouseenter", event => canHover.matches && showAbilityTip(a.name, "log-ability-" + classKey, event));
        tile.addEventListener("mouseleave", () => canHover.matches && hideItemTip());
        tile.a = a;
        tiles.push(tile);
        bar.append(tile);
      });
    });
  }

  const buttons = () => Boolean(action && mode === "buttons" && tiles.length);
  const busy = () => action?.state === "pending" || action?.state === "accepted";
  const nameOf = cmd => (cmd === "pass_turn" ? "Pass Turn" : tiles.find(t => t.dataset.cmd === cmd)?.a.name || cmd);

  function select(cmd) {
    if (!buttons() || busy() || cooldowns[cmd] > 0) return;
    action = { ...action, state: "selected", cmd };
    refresh();
  }

  function execute() {
    if (buttons() && action.state === "selected") submitDuelAction(action.cmd);
  }

  // Both modes use the same callback. Object identity also distinguishes
  // retries of the same command in the same match and turn.
  function begin(cmd) {
    if (!action || busy()) return false;
    const pending = { ...action, state: "pending", cmd: normalizeCommandInput(cmd) };
    action = pending;
    refresh();
    return reply => {
      if (action !== pending || reply?.match_id !== pending.matchId || reply.turn !== pending.turn) return;
      if (reply.status === "closed") {
        resetLogSync();
        return;
      }
      if (reply.status === "accepted" || reply.status === "duplicate") {
        action = { ...pending, state: "accepted", cmd: reply.ability_id };
      } else {
        action = { ...pending, state: "unselected", cmd: null };
      }
      refresh();
    };
  }

  function reset() {
    if (action) cmdInput.value = "";
    action = null;
    refresh();
  }

  function snapshot(data) {
    if (data.phase !== "combat") return reset();
    if (!action || action.matchId !== data.match_id || action.turn !== data.turn) {
      action = { matchId: data.match_id, turn: data.turn, state: "unselected", cmd: null };
      bar.scrollTop = 0;
    }
    // A snapshot sent before acceptance cannot undo a later acknowledgement.
    if (data.your_action) {
      action = { ...action, state: "accepted", cmd: data.your_action };
    }
    cooldowns = data.friendly_cooldowns || {};
    resId = data.you_resource?.id || "mp";
    resValue = primaryResourceFrom(data.you, data.you_resource || { id: resId }).value || 0;
    const key = classKeyFromLabel(data.you_class);
    if (key !== classKey) { classKey = key; build(); }
    refresh();
  }

  function refresh() {
    const live = buttons(), disabled = busy(), pick = action?.cmd;
    const done = action?.state === "accepted";
    document.body.dataset.mgInput = mode;
    document.body.dataset.mgBar = live ? "on" : "off";
    sendBtn.disabled = disabled || (live && !pick);
    passBtn.disabled = disabled;
    cmdInput.readOnly = disabled;
    passBtn.classList.toggle("mg-selected", live && pick === "pass_turn");
    if (live) passBtn.setAttribute("aria-pressed", String(pick === "pass_turn"));
    else passBtn.removeAttribute("aria-pressed");
    status.textContent = !live ? ""
      : done ? nameOf(pick) + " accepted. Waiting for next turn."
      : disabled ? "Submitting " + nameOf(pick) + "..."
      : pick ? nameOf(pick) + " selected. Press Execute."
      : "Choose an ability, then press Execute.";
    bar.classList.toggle("is-locked", disabled);
    tiles.forEach(tile => {
      const { cmd, cost } = tile.a;
      const turns = Number(cooldowns[cmd]) || 0;
      tile.classList.toggle("is-cooling", turns > 0);
      tile.disabled = turns > 0 || disabled;
      tile.classList.toggle("is-short", cost.n > 0 && cost.unit === resId && resValue < cost.n);
      tile.classList.toggle("is-selected", !done && pick === cmd);
      tile.classList.toggle("is-locked-in", done && pick === cmd);
      tile.setAttribute("aria-pressed", String(pick === cmd));
      tile.querySelector(".mg-cd").textContent = turns > 0 ? turns : "";
    });
  }

  function setMode(next, save) {
    mode = next;
    panel.querySelectorAll("input").forEach(input => { input.checked = input.value === mode; });
    if (save) { try { localStorage.setItem(STORE, mode); } catch {} }
    refresh();
    if (save) {
      togglePanel(false);
      if (mode === "text") cmdInput.focus();
    }
  }

  let abilityNames = {};
  socket.on("duel_prep_options", data => {
    abilityNames = Object.fromEntries(Object.entries(data.abilities || {}).map(([id, ability]) => [id, ability.name]));
  });
  duelInput = { buttons, select, execute, begin, reset, snapshot };

  document.addEventListener("keydown", event => {
    if (!buttons() || event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.target.closest?.("input, textarea, select")) return;
    const tile = /^[1-9]$/.test(event.key) && hotkeys[+event.key - 1];
    if (tile) { event.preventDefault(); tile.click(); }
  });

  setMode(mode, false);
})();
