/* Loaded after the duel renderers. Adds a Preferences toggle (typed commands vs ability buttons).
   Buttons call the production submitDuelAction(); abilities, costs and tooltips come from the Champion's Codex DOM. */
(() => {
  const STORE = "mkg-input-mode";
  const RES = { mana: "mp", rage: "rage", energy: "energy" };
  const header = document.querySelector(".header");
  const controls = document.querySelector(".controls");
  if (!header || !controls) return;
  const lockEl = document.getElementById("lockBtn");
  const passEl = document.getElementById("passBtn");

  let mode = "text", classKey = "", phase = "", cooldowns = {}, resId = "mp", resValue = 0;
  let selected = null, selectedTurn = null, locked = null, tiles = [], hotkeys = [];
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
      <span><b>Cast with buttons</b><small>Tap an ability to select it, then press Lock In to confirm. Keys 1&ndash;9 select.</small></span></label>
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
        const items = [];
        lane.querySelectorAll(".doc-item").forEach(item => {
          const stats = [...item.querySelectorAll(".stat")];
          const cmd = stats.find(s => /^Command:/i.test(s.textContent.trim()))?.querySelector(".kbd")?.textContent.trim();
          if (!cmd || cmd.startsWith("/")) return;
          const costText = stats.find(s => /^Cost:/i.test(s.textContent.trim()))?.textContent.replace(/^Cost:\s*/i, "").trim() || "";
          const form = item.matches(".druid-form-master");
          items.push({ name: item.querySelector("h4").textContent.trim(), cmd, costText: form ? "Shift form" : costText, cost: parseCost(costText) });
        });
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
  controls.prepend(bar);
  const canHover = matchMedia("(hover: hover)");

  function build() {
    bar.replaceChildren(status);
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
        tile.addEventListener("click", () => choose(a, tile));
        tile.addEventListener("mouseenter", event => canHover.matches && showAbilityTip(a.name, "log-ability-" + classKey, event));
        tile.addEventListener("mouseleave", () => canHover.matches && hideItemTip());
        tile.a = a;
        tiles.push(tile);
        bar.append(tile);
      });
    });
    refresh();
  }

  const lockedNow = () => (locked && locked.turn === currentTurn ? locked : null);
  const selectedNow = () => (selected && selectedTurn === currentTurn ? selected : null);
  const nameOf = cmd => (cmd === "pass_turn" ? "Pass Turn" : tiles.find(t => t.dataset.cmd === cmd)?.a.name || cmd);

  // A tile only selects. Nothing is sent until Lock In, because the server accepts one action per turn.
  function choose(a, tile) {
    if (tile.classList.contains("is-cooling") || lockedNow()) return;
    selected = selectedNow() === a.cmd ? null : a.cmd;
    selectedTurn = currentTurn;
    refresh();
  }

  function refresh() {
    const pick = selectedNow(), done = lockedNow();
    bar.classList.toggle("is-locked", Boolean(done));
    tiles.forEach(tile => {
      const { cmd, cost } = tile.a;
      const turns = Number(cooldowns[cmd]) || 0;
      const isDone = Boolean(done && done.cmd === cmd);
      tile.classList.toggle("is-cooling", turns > 0);
      tile.setAttribute("aria-disabled", String(turns > 0 || Boolean(done)));
      tile.classList.toggle("is-short", cost.n > 0 && cost.unit === resId && resValue < cost.n);
      tile.classList.toggle("is-selected", pick === cmd);
      tile.classList.toggle("is-locked-in", isDone);
      tile.setAttribute("aria-pressed", String(pick === cmd || isDone));
      tile.querySelector(".mg-cd").textContent = turns > 0 ? turns : "";
    });
    syncVisibility();
  }

  // The bar replaces the text box only while a match is in combat. Preparation needs typed /class and /item.
  // In that state the existing Lock In button (otherwise prep-only) confirms the chosen ability.
  function syncVisibility() {
    const live = Boolean(mode === "buttons" && classKey && phase && phase !== "prep" && phase !== "ended" && tiles.length);
    document.body.dataset.mgInput = mode;
    document.body.dataset.mgBar = live ? "on" : "off";
    const pick = selectedNow(), done = lockedNow();
    if (live) {
      lockEl.disabled = !pick || Boolean(done);
      passEl.disabled = Boolean(done);
      status.textContent = done ? `Locked in: ${nameOf(done.cmd)}. Waiting for the next turn.`
        : pick ? `${nameOf(pick)} selected. Press Lock In to confirm.`
        : "Choose an ability, then press Lock In.";
    } else {
      passEl.disabled = false;
      if (phase) lockEl.disabled = phase !== "prep";
    }
    passEl.classList.toggle("mg-selected", live && pick === "pass_turn");
  }

  function setMode(next, save) {
    mode = next;
    panel.querySelectorAll("input").forEach(input => { input.checked = input.value === mode; });
    if (save) { try { localStorage.setItem(STORE, mode); } catch {} }
    syncVisibility();
    if (save && mode === "text") cmdInput.focus();
  }

  socket.on("duel_snapshot", data => {
    const key = data.you_class ? classKeyFromLabel(data.you_class) : classKey;
    phase = data.phase || "";
    cooldowns = data.friendly_cooldowns || {};
    resId = data.you_resource?.id || "mp";
    resValue = primaryResourceFrom(data.you, data.you_resource || { id: resId }).value || 0;
    if (key !== classKey) { classKey = key; build(); } else refresh();
  });

  document.addEventListener("click", event => {
    if (document.body.dataset.mgBar !== "on") return;
    const btn = event.target.closest?.("#lockBtn, #passBtn");
    if (!btn) return;
    event.stopImmediatePropagation();
    if (lockedNow()) return;
    if (btn === passEl) {
      selected = selectedNow() === "pass_turn" ? null : "pass_turn";
      selectedTurn = currentTurn;
    } else if (selectedNow() && Number.isInteger(currentTurn)) {
      locked = { cmd: selectedNow(), turn: currentTurn };
      submitDuelAction(locked.cmd);
      selected = null;
    }
    refresh();
  }, true);

  document.addEventListener("keydown", event => {
    if (document.body.dataset.mgBar !== "on" || event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.target.closest?.("input, textarea, select")) return;
    const tile = /^[1-9]$/.test(event.key) && hotkeys[+event.key - 1];
    if (tile) { event.preventDefault(); tile.click(); }
  });

  setMode(mode, false);
})();
