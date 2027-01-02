/* Loaded after the duel renderers. Adds a Preferences toggle (typed commands vs ability buttons).
   The Codex supplies names and tooltips. Combat snapshots supply live button state. */
(() => {
  const STORE = "mkg-input-mode";
  const header = document.querySelector(".header");
  const controls = document.querySelector(".controls");
  if (!header || !controls) return;

  let mode = "text", classKey = "", cooldowns = {}, buttonStates = {}, resourceName = "Mana";
  let options = {}, catalogEntries = [];
  let action = null, tiles = [];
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
    <p class="mg-note">Select your champion name and equipment slots or use <span class="kbd">/class</span> and <span class="kbd">/item</span> during preparation.</p>`;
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
  function catalog(key) {
    const entries = new Map();
    document.querySelectorAll(".documentation h4.doc-subtitle").forEach(sub => {
      if (sub.dataset.classId && sub.dataset.classId !== key) return;
      const grid = sub.nextElementSibling;
      if (!grid) return;
      grid.querySelectorAll(".doc-item").forEach(item => {
        const stats = [...item.querySelectorAll(".stat")];
        const commands = stats.find(s => /^Commands?:/i.test(s.textContent.trim()))?.querySelectorAll(".kbd");
        if (!commands) return;
        const form = item.matches(".druid-form-master");
        // Penance shares one card. Hunter calls also have individual cards.
        commands.forEach(key => {
          const cmd = key.textContent.trim();
          if (!cmd || cmd.startsWith("/")) return;
          const name = commands.length === 1 ? item.querySelector("h4").textContent.trim()
            : (options.abilities?.[cmd]?.name || cmd.replaceAll("_", " "));
          entries.set(cmd, { name, cmd, form });
        });
      });
    });
    return [...entries.values()];
  }

  function visibleAbilities(formId) {
    if (classKey !== "druid") return catalogEntries;
    return catalogEntries.filter(({ cmd, form }) => {
      if (!formId) return form;
      const ability = options.abilities?.[cmd];
      if (!ability) return form;
      if (form) return !ability.self_effects?.some(effect => effect.id === formId);
      return !ability.requires_form || ability.requires_form === formId;
    }).sort((a, b) => Number(a.form) - Number(b.form));
  }

  // ── Action bar ──────────────────────────────────────────────
  const bar = make("div", { className: "mg-actionbar", id: "mgActionbar" });
  const status = make("div", { className: "mg-status" });
  status.setAttribute("aria-live", "polite");
  bar.setAttribute("role", "group");
  bar.setAttribute("aria-label", "Abilities");
  controls.prepend(status);
  // Match the two-column combat layout in duel-input.css.
  const twoColumns = matchMedia("(min-width: 960px)");
  function placeBar() {
    if (twoColumns.matches) logDiv.after(bar);
    else status.before(bar);
  }
  twoColumns.addEventListener("change", placeBar);
  placeBar();
  const canHover = matchMedia("(hover: hover)");

  // One live price for the corner of the button and for its tooltip.
  function costOf(tile) {
    const { cmd } = tile.a;
    return (buttonStates[cmd] || options.abilities?.[cmd])?.cost?.[bar.dataset.resource] ?? 0;
  }

  // The button under the mouse, so that its open tooltip follows every snapshot.
  let hovered = null;
  function showTip(tile, event) {
    hovered = { tile, event };
    showAbilityTip(tile.shown, "log-ability-" + tile.shownClass, event, tile.stolen, costOf(tile) + " " + resourceName);
  }
  function hideTip() {
    hovered = null;
    hideItemTip();
  }

  // The 77px name area fits 11 Courier characters. Leave the lower
  // right corner of a second line clear for the cost.
  function needsSmallName(name) {
    if (name.length <= 11) return false;
    const split = name.lastIndexOf(" ", 11);
    return split < 0 || name.length - split - 1 > 8;
  }

  function build(visible) {
    hideTip();
    bar.replaceChildren();
    tiles = [];
    if (!classKey) return;
    bar.classList.toggle("mg-druid", classKey === "druid");
    bar.style.setProperty("--cls", `var(--${classKey}-color, var(--gold-dark))`);
    visible.forEach(a => {
      const tile = make("button", { type: "button", className: "mg-tile" });
      tile.dataset.cmd = a.cmd;
      tile.append(
        make("span", { className: "mg-name" }),
        make("span", { className: "mg-cost" }),
        make("span", { className: "mg-cd" }),
      );
      tile.addEventListener("click", () => select(a.cmd));
      tile.addEventListener("mouseenter", event => canHover.matches && showTip(tile, event));
      tile.addEventListener("mouseleave", () => canHover.matches && hideTip());
      tile.a = a;
      dress(tile);
      tiles.push(tile);
      bar.append(tile);
    });
  }

  // Dark Simulacrum turns into the ability it stole, in the color of its class.
  function dress(tile, casts) {
    const name = casts?.name || tile.a.name;
    if (tile.shown === name) return;
    tile.shown = name;
    tile.stolen = Boolean(casts);
    tile.shownClass = casts?.class_id || logAbilities.find(([label]) => label === name)?.[1] || classKey;
    tile.classList.toggle("mg-azzinoth", tile.shownClass === "azzinoth");
    tile.firstElementChild.textContent = name;
    tile.classList.toggle("mg-long", needsSmallName(name));
    if (casts?.class_id) tile.style.setProperty("--cls", `var(--${casts.class_id}-color)`);
    else tile.style.removeProperty("--cls");
  }

  const buttons = () => Boolean(action && mode === "buttons" && tiles.length);
  const busy = () => action?.state === "pending" || action?.state === "accepted";
  const nameOf = cmd => (cmd === "pass_turn" ? "Pass Turn" : tiles.find(t => t.dataset.cmd === cmd)?.shown || cmd);

  function select(cmd) {
    if (!buttons() || busy() || cooldowns[cmd] > 0) return;
    if (cmd !== "pass_turn" && !tiles.some(tile => tile.a.cmd === cmd)) return;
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

  function reset(prepSnapshot = null) {
    if (action) cmdInput.value = "";
    action = null;
    updatePrep(prepSnapshot);
    refresh();
  }

  function snapshot(data) {
    if (data.phase !== "combat") {
      return reset(data.phase === "prep" && !data.you_locked_in ? data : null);
    }
    updatePrep(null);
    if (!action || action.matchId !== data.match_id || action.turn !== data.turn) {
      action = { matchId: data.match_id, turn: data.turn, state: "unselected", cmd: null };
      bar.scrollTop = 0;
    }
    // A snapshot sent before acceptance cannot undo a later acknowledgement.
    if (data.your_action) {
      action = { ...action, state: "accepted", cmd: data.your_action };
    }
    cooldowns = { ...data.friendly_cooldowns };
    buttonStates = data.ability_buttons || {};
    // A stolen ability has no cooldown. The button's own one shows again after it.
    for (const cmd in buttonStates) if (buttonStates[cmd].casts) delete cooldowns[cmd];
    const key = snapshotClassId(data, "you");
    const changed = key !== classKey;
    if (changed) {
      classKey = key;
      catalogEntries = catalog(key);
    }
    const visible = [...visibleAbilities(data.you_form)];
    // Weapon actives live on equipment cards, outside the class and form grids.
    for (const cmd of Object.keys(buttonStates)) {
      const ability = options.abilities?.[cmd];
      if (ability?.requires_weapon) visible.push({ cmd, name: ability.name });
    }
    if (changed || tiles.length !== visible.length || visible.some((a, i) => a.cmd !== tiles[i].a.cmd)) {
      build(visible);
      bar.scrollTop = 0;
    }
    const resource = data.you_resource;
    bar.style.setProperty("--cost-color", resource?.color || "var(--mana-blue)");
    bar.dataset.resource = resource?.id || "mp";
    resourceName = resource?.label || "Mana";
    // Discard only unsubmitted picks. The server owns in-flight and accepted actions.
    if (action.state === "selected" && action.cmd !== "pass_turn" &&
        (!visible.some(a => a.cmd === action.cmd) || cooldowns[action.cmd] > 0)) {
      action = { ...action, state: "unselected", cmd: null };
    }
    refresh();
  }

  function refresh() {
    const live = buttons(), disabled = busy(), pick = action?.cmd;
    const done = action?.state === "accepted";
    // First, because the status line below names what the button casts.
    tiles.forEach(tile => dress(tile, buttonStates[tile.a.cmd]?.casts));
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
      const { cmd } = tile.a;
      const state = buttonStates[cmd];
      const turns = Number(cooldowns[cmd]) || 0;
      const unavailable = turns > 0 || state?.usable === false;
      tile.classList.toggle("is-cooling", turns > 0);
      tile.disabled = turns > 0 || disabled;
      // Visual feedback only. Keep selection, confirmation and private rejection unchanged.
      tile.classList.toggle("is-unavailable", unavailable);
      if (live && !disabled && !unavailable && state?.proc) tile.dataset.proc = state.proc;
      else delete tile.dataset.proc;
      // duel-button-kinds.css draws form and summon buttons by this alone.
      if (state?.kind) tile.dataset.kind = state.kind;
      else delete tile.dataset.kind;
      tile.classList.toggle("is-selected", !done && pick === cmd);
      tile.classList.toggle("is-locked-in", done && pick === cmd);
      tile.setAttribute("aria-pressed", String(pick === cmd));
      tile.querySelector(".mg-cost").textContent = costOf(tile);
      tile.querySelector(".mg-cd").textContent = turns > 0 ? turns : "";
    });
    if (hovered && mkgTooltip.classList.contains("tip-visible")) showTip(hovered.tile, hovered.event);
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

  // Only the friendly front face exposes prep controls. A snapshot, never a click,
  // determines both the current choice and whether the next edit is allowed.
  const triggers = {
    class: friendlyLabel,
    weapon: friendlyWeapon.parentElement,
    armor: friendlyArmor.parentElement,
    trinket: friendlyTrinket.parentElement,
  };
  const picker = make("dialog", { className: "panel mg-picker", id: "mgPicker" });
  picker.setAttribute("aria-labelledby", "mgPickerTitle");
  const heading = make("div", { className: "panel-header" });
  const title = make("h2", { id: "mgPickerTitle" });
  const close = make("button", { type: "button", autofocus: true }, "Close");
  const choices = make("div", { className: "mg-choices" });
  heading.append(title, close);
  picker.append(heading, choices);
  document.body.append(picker);

  // Keep the dropdown outside the transformed card so it can overlap either column.
  function positionPicker() {
    if (!picker.open) return;
    const rect = triggers[picker.dataset.slot].getBoundingClientRect();
    const view = window.visualViewport;
    const left = (view?.offsetLeft || 0) + 8;
    const top = (view?.offsetTop || 0) + 8;
    const width = (view?.width || document.documentElement.clientWidth) - 16;
    const bottom = top + (view?.height || innerHeight) - 16;
    picker.style.visibility = rect.bottom <= top || rect.top >= bottom ? "hidden" : "";
    const panelWidth = Math.min(width, Math.max(rect.width, 320));
    picker.style.width = panelWidth + "px";
    picker.style.left = Math.max(left, Math.min(rect.left, left + width - panelWidth)) + "px";
    const below = bottom - rect.bottom - 4;
    const above = rect.top - top - 4;
    const desired = Math.min(360, picker.offsetHeight - choices.clientHeight + choices.scrollHeight);
    const up = below < desired && above > below;
    picker.classList.toggle("opens-up", up);
    picker.style.maxHeight = Math.min(360, up ? above : below) + "px";
    picker.style.top = (up ? rect.top - 4 - picker.offsetHeight : rect.bottom + 4) + "px";
  }

  const anchorObserver = new ResizeObserver(positionPicker);
  function closePicker() {
    if (!picker.open) return;
    anchorObserver.disconnect();
    triggers[picker.dataset.slot].setAttribute("aria-expanded", "false");
    picker.close();
  }
  close.addEventListener("click", closePicker);
  document.addEventListener("click", event => {
    if (picker.open && !picker.contains(event.target) &&
        !triggers[picker.dataset.slot].contains(event.target)) closePicker();
  }, true);
  document.addEventListener("keydown", event => {
    if (picker.open && event.key === "Escape") {
      closePicker();
      triggers[picker.dataset.slot].focus({ preventScroll: true });
    }
  });
  window.addEventListener("scroll", positionPicker, { passive: true });
  window.addEventListener("resize", positionPicker);
  window.visualViewport?.addEventListener("resize", positionPicker);
  window.visualViewport?.addEventListener("scroll", positionPicker);

  let prep = null;
  function updatePrep(data) {
    if (!prep && !data) return;
    prep = data;
    if (!prep) closePicker();
    else if (picker.open) {
      renderChoices(picker.dataset.slot);
      // The snapshot renderer updates the champion rows after this callback.
      requestAnimationFrame(positionPicker);
    }
    for (const trigger of Object.values(triggers)) {
      if (prep) {
        trigger.setAttribute("role", "button");
        trigger.setAttribute("aria-haspopup", "dialog");
        trigger.setAttribute("aria-expanded", String(picker.open && triggers[picker.dataset.slot] === trigger));
        trigger.tabIndex = 0;
      } else {
        trigger.removeAttribute("role");
        trigger.removeAttribute("aria-haspopup");
        trigger.removeAttribute("aria-expanded");
        trigger.removeAttribute("tabindex");
      }
    }
  }

  function openPicker(slot) {
    if (!prep) return;
    if (picker.open) {
      closePicker();
      if (picker.dataset.slot === slot) return;
    }
    picker.dataset.slot = slot;
    if (!renderChoices(slot)) return;
    hideItemTip();
    championTips.hide();
    triggers[slot].setAttribute("aria-expanded", "true");
    picker.show();
    positionPicker();
    anchorObserver.observe(document.getElementById("friendlyCard"));
    anchorObserver.observe(picker);
    anchorObserver.observe(triggers[slot]);
    choices.scrollTop = 0;
    choices.querySelector('[aria-pressed="true"]')?.scrollIntoView({ block: "nearest" });
  }

  function renderChoices(slot) {
    const classes = slot === "class";
    const currentClass = snapshotClassId(prep, "you");
    const currentItem = stripFxTags(prep.you_items?.[slot]);
    const entries = classes ? options.classes : options.items;
    if (!entries) return false;
    title.textContent = classes ? "Choose your class" : "Choose " + slot;
    choices.replaceChildren();
    choices.classList.toggle("mg-classes", classes);
    for (const [id, entry] of Object.entries(entries)) {
      if (!classes && (entry.slot !== slot || (options.classes[currentClass] &&
          entry.classes?.length && !entry.classes.includes(currentClass)))) continue;
      const selected = classes ? currentClass === id : currentItem === entry.name;
      const pick = make("button", { type: "button", className: "mg-pick" }, entry.name);
      pick.dataset.pick = id;
      pick.setAttribute("aria-pressed", String(selected));
      pick.style.color = classes ? `var(--${id}-color)` : itemTooltips[entry.name]?.nameColor || entry.color || "";
      pick.addEventListener("click", () => {
        if (!prep || !picker.open || !choices.contains(pick)) return;
        closePicker();
        if (!selected) submitDuelPrep(classes ? { class_id: id } : { items: { [slot]: id } });
      });
      choices.append(pick);
    }
    return true;
  }

  for (const [slot, trigger] of Object.entries(triggers)) {
    trigger.addEventListener("click", () => openPicker(slot));
    trigger.addEventListener("keydown", event => {
      if (prep && (event.key === "Enter" || event.key === " ")) {
        event.preventDefault();
        openPicker(slot);
      }
    });
  }

  socket.on("duel_prep_options", data => {
    options = data;
    classKey = "";
  });
  duelInput = { buttons, select, execute, begin, reset, snapshot };

  document.addEventListener("keydown", event => {
    if (!buttons() || event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.target.closest?.("input, textarea, select")) return;
    const tile = /^[1-9]$/.test(event.key) && tiles[+event.key - 1];
    if (tile) { event.preventDefault(); tile.click(); }
  });

  setMode(mode, false);
})();
