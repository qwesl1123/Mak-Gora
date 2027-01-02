// Real template and assets with controlled Socket.IO delivery, including delayed callbacks.
const handlers = {}, sent = [];
window.io = () => ({
  on(event, fn) { (handlers[event] ??= []).push(fn); },
  emit(event, data, ack) { sent.push({ event, data, ack }); },
});
function receive(event, ...args) { handlers[event].forEach(fn => fn(...args)); }
function start(key, phase = "combat") {
  receive("duel_role", "P1", key);
  receive("duel_prep_options", fixture.options);
  receive("duel_snapshot", { ...fixture.snapshots[key], phase });
}
function mode(value) {
  document.querySelector('#mgPrefs input[value="' + value + '"]').click();
}
function tile(cmd) { return document.querySelector('[data-cmd="' + cmd + '"]'); }
function check(ok, label) { if (!ok) throw Error(label); }
function reply(request, status, extra = {}) { request.ack({ ...request.data, status, ...extra }); }

function testClassPresentation() {
  receive("duel_role", "P1", "prep");
  receive("duel_prep_options", fixture.options);
  receive("duel_snapshot", fixture.prep);
  check(friendlyLabel.textContent === "Adventurer(you)" && enemyLabel.textContent === "Adventurer" &&
    !enemyLabel.querySelector(".champion-name-class"), "unselected and hidden classes");
  friendlyLabel.click();
  const choice = document.querySelector('[data-pick="demon_hunter"]');
  check(choice.textContent === "Demon Hunter", "multiword option");
  const color = getComputedStyle(choice).color;
  choice.click();
  cmdInput.value = "/class Demon Hunter";
  sendBtn.click();
  check(sent.length === 2 && sent.every(r => r.data.class_id === "demon_hunter"), "class submission by ID");
  sent.length = 0;

  // Reuse an existing ability grid under a multiword heading for this fixture.
  const heading = document.querySelector('.doc-subtitle[data-class-id="mage"]');
  heading.dataset.classId = "demon_hunter";
  heading.textContent = "Demon Hunter";
  const snap = extra => receive("duel_snapshot", { ...fixture.snapshots.mage, ...extra });
  receive("duel_role", "P1", "mage");
  receive("duel_prep_options", fixture.options);
  snap({ you_class_id: "demon_hunter", you_class: "Demon Hunter (YOU)" });
  const label = friendlyLabel.querySelector(".champion-name-class.demon_hunter");
  check(label.textContent === "Demon Hunter" && getComputedStyle(label).color === color &&
    getComputedStyle(tile("fireball"), "::before").backgroundColor === color, "multiword class styling");
  if (matchMedia("(max-width: 600px)").matches) label.click();
  else label.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
  check(cmpTipName.textContent === "Demon Hunter" && cmpTipDesc.textContent === "Fixture description." &&
    getComputedStyle(cmpTipName).color === color, "multiword tooltip");
  championTips.hide();
  appendLine("Demon Hunter(you) Demonic Circle: Teleport Divine Storm Wrath Avenging Wrath");
  const line = logDiv.lastElementChild;
  check(line.querySelector(".log-class-demon_hunter").textContent === "Demon Hunter" &&
    line.querySelector(".log-ability-warlock").dataset.tipAbility === "Demonic Circle: Teleport" &&
    line.querySelector(".log-ability-paladin").dataset.tipAbility === "Divine Storm" &&
    line.querySelectorAll(".log-ability-druid").length === 1 &&
    line.querySelectorAll(".log-ability-paladin").length === 2, "log names and exact ability tooltips");
  heading.dataset.classId = "mage";
  heading.textContent = "Mage";
  snap({ you_class_id: "unknown", you_class: "Mage (YOU)" });
  check(!friendlyLabel.querySelector(".champion-name-class") && !tile("fireball"), "unknown ID stays neutral");
  snap({ you_class_id: undefined });
  check(friendlyLabel.querySelector(".mage") && tile("fireball"), "legacy snapshot");
  receive("disconnect");
}

function testPrep() {
  const picker = document.getElementById("mgPicker");
  const option = id => picker.querySelector('[data-pick="' + id + '"]');
  const snap = extra => receive("duel_snapshot", { ...fixture.prep, ...extra });
  function checkAnchor(trigger) {
    const rect = trigger.getBoundingClientRect();
    // Layout offsets exclude the transient slide animation.
    const gap = picker.classList.contains("opens-up")
      ? rect.top - picker.offsetTop - picker.offsetHeight : picker.offsetTop - rect.bottom;
    check(gap >= 0 && gap <= 6 && picker.offsetLeft >= 0 &&
      picker.offsetLeft + picker.offsetWidth <= innerWidth, "anchored to " + trigger.id);
  }
  receive("duel_role", "P1", "prep");
  receive("duel_prep_options", fixture.options);
  snap();
  snap({ you_resource: { id: "energy", label: "Energy" }, enemy_resource: { id: "rage", label: "Rage" } });
  check(friendlyPrimaryLabel.textContent === "Energy" && enemyPrimaryLabel.textContent === "Rage", "resource labels before combat");
  snap();
  check([friendlyPrimaryLabel, enemyPrimaryLabel].every(label => label.textContent === "Mana"), "new duel resets resource labels");
  enemyLabel.click();
  enemyWeapon.click();
  check(!picker.open && !sent.length, "opponent cannot edit");
  friendlyLabel.scrollIntoView({ block: "center" });
  const before = friendlyLabel.getBoundingClientRect();
  friendlyLabel.click();
  check(picker.open && !picker.matches(":modal") && Object.keys(fixture.options.classes).every(option), "class dropdown");
  check(!picker.querySelector("svg") && friendlyLabel.getBoundingClientRect().top === before.top, "text-only overlay");
  checkAnchor(friendlyLabel);
  friendlyLabel.click();
  check(!picker.open, "tap same trigger to close");
  friendlyLabel.click();
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  check(!picker.open, "escape closes dropdown");
  friendlyLabel.click();
  option("mage").click();
  check(!picker.open && sent.length === 1 && sent[0].data.class_id === "mage" &&
    !friendlyLabel.textContent.includes("Mage"), "wait for server class");
  const mage = { you_class_id: "mage", you_class: "Mage (YOU)" };
  friendlyWeapon.click();
  check(picker.open && option("glock_19"), "weapons before class confirmation");
  snap(mage);
  check(picker.open && !option("glock_19") && option("wand_of_fire"), "delayed class confirmation refreshes weapons");
  window.dispatchEvent(new Event("resize"));
  checkAnchor(friendlyWeapon.parentElement);
  friendlyLabel.click();
  check(picker.open && !option("wand_of_fire") && option("mage").getAttribute("aria-pressed") === "true", "switch dropdowns");
  picker.querySelector(".panel-header button").click();
  for (const [slot, trigger] of Object.entries({ weapon: friendlyWeapon, armor: friendlyArmor, trinket: friendlyTrinket })) {
    trigger.click();
    check(picker.open, "open " + slot);
    for (const [id, item] of Object.entries(fixture.options.items)) {
      const eligible = item.slot === slot && (!item.classes || item.classes.includes("mage"));
      check(Boolean(option(id)) === eligible, "eligibility " + id);
      if (eligible) check(option(id).textContent === item.name && option(id).style.color, "colored name only " + id);
    }
    check(!picker.querySelector(".mg-choices button:not([data-pick])"), "only item choices in " + slot);
    document.body.click();
    check(!picker.open, "outside click closes " + slot);
  }
  friendlyWeapon.click();
  option("wand_of_fire").click();
  check(sent[1].data.items.weapon === "wand_of_fire", "equip");
  friendlyWeapon.click();
  snap({ ...mage, you_items: { weapon: "Wand of Fire" } });
  check(picker.open && option("wand_of_fire").getAttribute("aria-pressed") === "true", "delayed equip confirmation");
  option("thunderfury").click();
  check(sent.length === 3 && sent[2].data.items.weapon === "thunderfury" &&
    sent.every(request => request.event === "duel_prep_submit"), "replace without lock");
  snap({ ...mage, you_items: { weapon: fixture.options.items.thunderfury.name } });
  friendlyArmor.click();
  snap({ ...mage, you_locked_in: true });
  friendlyLabel.click();
  friendlyTrinket.click();
  check(!picker.open && lockBtn.disabled && sent.length === 3, "locked");
  receive("disconnect");
  snap();
  friendlyLabel.click();
  check(!picker.open, "stale prep");
  sent.length = 0;
}

const desktopTiles = matchMedia("(min-width: 960px)");

function checkTiles(snapshot) {
  const bar = document.getElementById("mgActionbar");
  const desktop = desktopTiles.matches;
  const resource = snapshot.you_resource.id;
  const runic = resource === "runic_power";
  // The bar has room for "Runic" alone.
  check(friendlyPrimaryLabel.textContent === (runic ? "Runic" : snapshot.you_resource.label) &&
    friendlyPrimaryBar.classList.contains(runic ? "runic" : resource === "mp" ? "mana" : resource), "resource " + resource);
  const color = { mp: "rgb(85, 170, 255)", rage: "rgb(204, 34, 34)", energy: "rgb(255, 244, 104)", runic_power: "rgb(0, 209, 255)" };
  check(bar.scrollWidth === bar.clientWidth, "horizontal bar overflow");
  const strip = getComputedStyle(bar.firstElementChild, "::before");
  check(strip.height === "2px" && strip.backgroundColor === getComputedStyle(friendlyLabel.querySelector(".champion-name-class")).color,
    "class strip");
  for (const button of bar.children) {
    const [name, cost] = button.children;
    const cmd = button.dataset.cmd;
    const expected = snapshot.ability_buttons[cmd].cost?.[resource] ?? 0;
    check(button.offsetWidth === (desktop ? 100 : 92) && button.offsetHeight === (desktop ? 52 : 48) &&
      button.scrollWidth === button.clientWidth,
      cmd + " tile size");
    check(cost.textContent === String(expected) && getComputedStyle(cost).color === color[resource] &&
      getComputedStyle(cost).fontSize === (desktop ? "10px" : "9px"), cmd + " cost");
    check(getComputedStyle(name).overflowWrap === "normal" && name.offsetHeight <= (desktop ? 29 : 27), cmd + " word wrapping");
    const range = document.createRange();
    range.selectNodeContents(name);
    const corner = cost.getBoundingClientRect();
    for (const line of range.getClientRects()) {
      check(line.bottom <= corner.top + 1 || line.right <= corner.left, cmd + " cost collision");
    }
  }
}

function testForms() {
  start("druid");
  checkTiles(fixture.snapshots.druid);
  const shifts = Object.keys(fixture.forms);
  const buttons = () => [...document.querySelectorAll(".mg-tile")];
  check(buttons().length === shifts.length && shifts.every(tile), "unshifted");
  // The first shift is a live turn, so its bars follow playback. Settle it here.
  receive("duel_snapshot", fixture.forms[shifts[0]]);
  playback.finish();
  for (const [from, initial] of Object.entries(fixture.forms)) {
    for (const [to, next] of Object.entries(fixture.forms)) {
      if (from === to) continue;
      receive("duel_snapshot", initial);
      const old = Object.keys(fixture.options.abilities).find(id => fixture.options.abilities[id].requires_form === initial.you_form);
      tile(old).click();
      receive("duel_snapshot", next);
      checkTiles(next);
      const expected = ["basic_attack", ...shifts.filter(id => id !== to),
        ...Object.keys(fixture.options.abilities).filter(id => fixture.options.abilities[id].requires_form === next.you_form)];
      check(!tile(old) && sendBtn.disabled && expected.every(tile) && buttons().length === expected.length, from + " to " + to);
      buttons().forEach((button, i) => {
        // The number keys reach the first nine buttons.
        if (i < 9) document.dispatchEvent(new KeyboardEvent("keydown", { key: String(i + 1) }));
        else button.click();
        check(button.classList.contains("is-selected") && !sent.length, "visible shortcut " + button.dataset.cmd);
      });
    }
  }
  receive("duel_snapshot", fixture.forms.bear);
  const regen = tile("frenzied_regeneration");
  check(regen.querySelector(".mg-cost").textContent === "50" &&
    getComputedStyle(regen.firstElementChild).fontSize === (desktopTiles.matches ? "9.25px" : "8.5px"), "capped Rage and long name");
  // What an active effect makes free costs 0, and only what the next cast uses up glows.
  const costs = ids => ids.map(id => tile(id).querySelector(".mg-cost").textContent).join();
  const glows = () => [...document.querySelectorAll(".mg-tile[data-proc]")].map(el => el.dataset.cmd).sort().join();
  for (const [name, ids, cost, glow] of [
    ["moonkin", ["wrath", "starsurge", "starfall"], "15,15,25", ""],
    ["stars", ["wrath", "starsurge", "starfall"], "15,0,25", "starsurge"],
    ["aligned", ["wrath", "starsurge", "starfall", "sunfire"], "0,0,0,0", ""],
    ["swift", ["wild_growth", "regrowth", "rejuvenation", "ironbark"], "0,0,0,15", "regrowth,rejuvenation,wild_growth"],
  ]) {
    receive("duel_snapshot", fixture.forms[name] || fixture.free[name]);
    check(costs(ids) === cost && glows() === glow, `${name}: costs ${costs(ids)} glows ${glows()}`);
    check(ids.every(id => !tile(id).disabled), name + " is affordable");
  }
  receive("duel_snapshot", { ...fixture.forms.cat, friendly_cooldowns: { shred: 2 } });
  check(tile("rip").dataset.proc === "class" &&
    getComputedStyle(tile("rip")).getPropertyValue("--proc-color").trim() === "#FF7C0A", "Druid proc color");
  check(tile("shred").disabled && tile("shred").querySelector(".mg-cd").textContent === "2" &&
    tile("claw").querySelector(".mg-cost").textContent === "10", "form cooldown and energy");
  tile("tree").click();
  sendBtn.click();
  check(sent.length === 1 && sent[0].data.ability_id === "tree", "execute shift");
  receive("disconnect");
  receive("duel_role", "P1", "druid");
  receive("duel_prep_options", fixture.options);
  receive("duel_snapshot", { ...fixture.forms.cat, your_action: "tree" });
  check(tile("tree").classList.contains("is-locked-in") && tile("claw").disabled, "restored form and acceptance");
  sent.length = 0;
}

// The tooltip of a button names the price on the button, also while it is open.
function testButtonTooltips() {
  const hover = (el, type = "mouseenter") => el.dispatchEvent(new MouseEvent(type, { clientX: 20, clientY: 20 }));
  const open = () => mkgTooltip.classList.contains("tip-visible");
  const cost = el => el.querySelector(".mg-cost").textContent;
  if (!matchMedia("(hover: hover)").matches) {
    start("druid");
    receive("duel_snapshot", fixture.forms.moonkin);
    hover(tile("starsurge"));
    check(!open(), "a touch opened the tooltip of a button");
    return;
  }
  const names = { mp: "Mana", energy: "Energy", rage: "Rage", runic_power: "Runic Power" };
  const snaps = [
    ...Object.keys(fixture.snapshots).map(key => [key, fixture.snapshots[key]]),
    ...Object.values({ ...fixture.forms, ...fixture.free }).map(snap => ["druid", snap]),
    ...Object.values(fixture.stolen).map(snap => ["death_knight", snap]),
  ];
  for (const [key, snap] of snaps) {
    start(key);
    receive("duel_snapshot", snap);
    for (const el of document.querySelectorAll(".mg-tile")) {
      hover(el);
      const parts = tipMeta.textContent.split("  |  ");
      check(open() && tipName.textContent === el.shown && parts[0] === `Cost: ${cost(el)} ${names[snap.you_resource.id]}` &&
        parts.filter(part => part.startsWith("Cost:")).length === 1, `tooltip of ${key} ${el.shown}: ${tipMeta.textContent}`);
      hover(el, "mouseleave");
      check(!open(), "tooltip stayed open");
    }
  }

  start("druid");
  receive("duel_snapshot", fixture.forms.moonkin);
  hover(tile("starsurge"));
  const meta = () => tipMeta.textContent;
  const usual = meta();
  check(usual.startsWith("Cost: 15 Mana  |  ") && usual.includes("Type: Arcane"), "price of Starsurge: " + usual);
  for (const [name, price] of [["stars", 0], ["moonkin", 15], ["aligned", 0], ["moonkin", 15]]) {
    receive("duel_snapshot", fixture.forms[name] || fixture.free[name]);
    check(open() && cost(tile("starsurge")) === String(price) && meta() === usual.replace("15", price), `open tooltip, ${name}: ${meta()}`);
  }
  // Another form has other buttons, and nothing of the old tooltip stays.
  receive("duel_snapshot", fixture.forms.tree);
  check(!open() && !tile("starsurge"), "tooltip of a button that is gone");
  hover(tile("regrowth"));
  check(meta().startsWith("Cost: 15 Mana"), "price of Regrowth: " + meta());
  receive("duel_snapshot", fixture.free.swift);
  check(meta().startsWith("Cost: 0 Mana"), "Regrowth with Nature's Swiftness: " + meta());
  hover(tile("regrowth"), "mouseleave");
  receive("duel_snapshot", fixture.forms.tree);
  check(!open(), "a snapshot opened a tooltip");
  // The log and the Codex keep the usual price.
  showAbilityTip("Regrowth", "log-ability-druid", { clientX: 20, clientY: 20 });
  check(meta().startsWith("Cost: 15 Mana"), "price in the log: " + meta());
  hideItemTip();
}

// Names with an apostrophe are escaped in the log. Hovering or tapping them still finds their card.
function testApostrophes() {
  start("druid");
  const names = ["Tiger's Fury", "Nature's Cure", "Nature's Swiftness"];
  const phone = matchMedia("(max-width: 600px)").matches;
  const leave = el => phone ? el.click() : el.dispatchEvent(new MouseEvent("mouseout", { bubbles: true }));
  for (const name of names) {
    appendLine(`Druid(you) shifts to cast ${name}. <img src=x onerror="document.title='FAIL - markup'"> & "${name}"`);
    const line = logDiv.lastElementChild;
    const labels = [...line.querySelectorAll(".log-ability-druid")];
    check(labels.length === 2 && labels.every(el => el.textContent === name && el.dataset.tipAbility === name), "labels of " + name);
    check(!line.querySelector("img") && line.textContent.includes(`<img src=x onerror="document.title='FAIL - markup'"> & "${name}"`),
      "the log line lost its escaping");
    line.scrollIntoView({ block: "nearest" });
    if (phone) labels[0].click();
    else labels[0].dispatchEvent(new MouseEvent("mouseover", { bubbles: true, clientX: 20, clientY: 20 }));
    check(mkgTooltip.classList.contains("tip-visible") && tipName.textContent === name && tipDesc.textContent &&
      tipMeta.textContent.startsWith("Cost:"), "log tooltip of " + name);
    leave(labels[0]);
    check(!mkgTooltip.classList.contains("tip-visible"), "closed tooltip of " + name);
  }
  // Typed names go out as they are, and the server reads them. Item names are read here.
  mode("text");
  sent.length = 0;
  cmdInput.value = "Tiger\u2019s Fury";
  sendBtn.click();
  check(sent.length === 1 && sent[0].data.ability_id === "Tiger\u2019s Fury", "typed name");
  reply(sent[0], "rejected");
  cmdInput.value = "/item weapon Crusader\u2019s Greatsword";
  sendBtn.click();
  check(sent.length === 2 && sent[1].data.items.weapon === "crusaders_greatsword", "typed item name");
  check(["Nature's Cure", "nature\u2019s  cure", "NATURE\u2018S CURE", "natures_cure"].every(text => normalizeCommandInput(text) === "natures_cure"),
    "apostrophes in a command");
  sent.length = 0;
  mode("buttons");
}

function testButtonStates() {
  start("warrior");
  receive("duel_snapshot", fixture.execute);
  const execute = tile("execute");
  const pulse = getComputedStyle(execute);
  check(execute.dataset.proc === "execute" && pulse.animationName === "ready" &&
    pulse.animationDuration === (matchMedia("(prefers-reduced-motion: reduce)").matches ? "1.2s" : "1s") &&
    pulse.getPropertyValue("--outer-high").trim() === "rgba(255,62,42,.95)", "red Execute pulse");
  execute.click();
  check(execute.classList.contains("is-selected") && pulse.animationName === "ready", "selected Execute");
  receive("duel_snapshot", { ...fixture.execute, friendly_cooldowns: { execute: 5 } });
  const overlay = execute.querySelector(".mg-cd");
  check(!execute.dataset.proc && execute.disabled && execute.classList.contains("is-unavailable") &&
    pulse.animationName === "none" &&
    overlay.textContent === "5" && overlay.offsetWidth === execute.clientWidth &&
    overlay.offsetHeight === execute.clientHeight && getComputedStyle(overlay).fontSize === (desktopTiles.matches ? "20px" : "18px"),
    "cooldown overrides proc");
  // Dark Simulacrum turns into the ability it stole, in the color of its class.
  start("death_knight");
  const steal = tile("dark_simulacrum");
  const label = steal.firstElementChild;
  const strip = () => getComputedStyle(steal, "::before").backgroundColor;
  const red = strip();
  receive("duel_snapshot", fixture.stolen.fireball);
  checkTiles(fixture.stolen.fireball);
  check(label.textContent === "Fireball" && steal.dataset.proc === "class" && strip() === "rgb(63, 199, 235)" &&
    getComputedStyle(steal).animationName === "ready" && !steal.disabled && !steal.querySelector(".mg-cd").textContent &&
    steal.querySelector(".mg-cost").textContent === "0" && !steal.classList.contains("mg-long"), "stolen button");
  check(tile("death_coil") && strip() !== red && getComputedStyle(tile("death_coil"), "::before").backgroundColor === red,
    "only the stolen button changes color");
  playback.finish();
  const said = [...logDiv.querySelectorAll(".log-reminder")].at(-1);
  check(said.textContent.endsWith("stole Fireball!") && said.classList.contains("log-class-death_knight"), "stolen reminder");
  steal.click();
  check(document.querySelector(".mg-status").textContent === "Fireball selected. Press Execute.", "stolen name in the status");
  sendBtn.click();
  check(sent.at(-1).data.ability_id === "dark_simulacrum", "stolen cast");
  receive("duel_snapshot", { ...fixture.snapshots.death_knight, turn: 9, friendly_cooldowns: { dark_simulacrum: 25 } });
  check(label.textContent === "Dark Simulacrum" && strip() === red && steal.classList.contains("mg-long") &&
    steal.disabled && steal.querySelector(".mg-cd").textContent === "25" && !steal.dataset.proc, "own cooldown after the stolen cast");
  sent.length = 0;
  start("death_knight");
  receive("duel_snapshot", fixture.stolen.judgment);
  checkTiles(fixture.stolen.judgment);
  const held = tile("dark_simulacrum");
  check(held.firstElementChild.textContent === "Judgment" && !held.dataset.proc &&
    held.classList.contains("is-unavailable") && !held.disabled, "stolen while stunned");
  // Its tooltip describes the free copy, also for an ability without a card of its own.
  for (const [key, name, meta, text] of [
    ["fireball", "Fireball", "Cost: 0 Runic Power  |  Type: Fire  |  One use", "Fire damage"],
    ["shield", "Power Word: Shield", "Cost: 0 Runic Power  |  One use", "absorb"],
    ["penance", "Penance (Self)", "Cost: 0 Runic Power  |  One use", "Holy damage"],
    ["saber", "Call Frostsaber", "Cost: 0 Runic Power  |  One use", "Bite"],
    ["fury", "Fury of Azzinoth", "Cost: 0 Runic Power  |  One use", "4 strikes"],
  ]) {
    start("death_knight");
    // An accepted cast restored from a snapshot is named after what it casts.
    receive("duel_snapshot", { ...fixture.stolen[key], your_action: "dark_simulacrum" });
    check(document.querySelector(".mg-status").textContent === name + " accepted. Waiting for next turn.", "restored " + name);
    const button = tile("dark_simulacrum");
    check(button.stolen && button.shown === name, "stolen " + name);
    check(button.dataset.kind === (key === "saber" ? "summon" : undefined), "look of the stolen " + name);
    showAbilityTip(button.shown, "log-ability-" + button.shownClass, { clientX: 20, clientY: 20 }, button.stolen, "0 Runic Power");
    if (key === "fury") {
      const green = "rgb(30, 255, 0)";
      check(getComputedStyle(button, "::before").backgroundColor === green && getComputedStyle(tipName).color === green,
        "stolen Fury keeps its log color");
    }
    check(tipName.textContent === name && tipMeta.textContent === meta && tipDesc.textContent.includes(text) &&
      tipDesc.textContent.endsWith("Stolen: gives no procs and needs no form, proc, weapon or Demonic Circle."), "stolen tooltip " + name);
    hideItemTip();
  }
  // Every ability that can be stolen has one, so its button never shows nothing.
  const { never } = fixture.options.abilities.dark_simulacrum.steals_ability;
  const bare = Object.entries(fixture.options.abilities)
    .filter(([id, ability]) => !never.includes(id) && !ability.tags.includes("passive") && !abilityTipData[ability.name]?.desc);
  check(!bare.length, "stealable abilities without a tooltip: " + bare.map(([id]) => id));
  start("shaman");
  for (const name of ["mana_tide_totem", "capacitor_totem", "spirit_link_totem"].map(cmd => tile(cmd).shown)) {
    showAbilityTip(name, "log-ability-shaman", { clientX: 20, clientY: 20 });
    check(tipName.textContent === name && tipMeta.textContent.includes("Cooldown:") &&
      mkgTooltip.classList.contains("tip-visible"), "own tooltip " + name);
    hideItemTip();
  }
  start("death_knight");
  check(!tile("dark_simulacrum").stolen, "own button");
  showAbilityTip("Dark Simulacrum", "log-ability-death_knight", { clientX: 20, clientY: 20 });
  check(tipMeta.textContent.includes("Cooldown: 30") && !tipDesc.textContent.includes("Stolen:"), "own tooltip");
  hideItemTip();
  // Diseases and abilities that bring a pet have their tooltips in the log. So has the pet itself.
  appendLine("Mage(you) casts Summon Gargoyle. Frost Fever, Blood Plague and Virulent Plague. Gargoyle dies. Summon Imp. Call Barrens Boar. Imp dies.");
  const named = kind => [...logDiv.lastElementChild.querySelectorAll(`[data-tip-${kind}]`)].map(el => el.textContent).join();
  check(named("ability") === "Summon Gargoyle,Frost Fever,Blood Plague,Virulent Plague,Summon Imp,Call Barrens Boar" &&
    named("pet") === "Gargoyle,Imp", "disease and summon tooltips");
  showAbilityTip("Frost Fever", "log-ability-death_knight", { clientX: 20, clientY: 20 });
  check(tipDesc.textContent === "[Attack (0.1x) + d2] Frost damage per turn for 6 turns.", "disease tooltip");
  showAbilityTip("Virulent Plague", "log-ability-death_knight", { clientX: 20, clientY: 20 });
  check(tipDesc.textContent === "[Attack (0.1x) + d2] Shadow damage per turn for 4 turns, using your own Attack.", "pet disease tooltip");
  hideItemTip();
  start("warlock");
  receive("duel_snapshot", fixture.circle);
  check(getComputedStyle(tile("teleport").firstElementChild).fontSize === (desktopTiles.matches ? "9.25px" : "8.5px") &&
    !tile("teleport").classList.contains("is-unavailable"), "usable long name");
  start("mage");
  const pyro = tile("pyroblast");
  check(!document.querySelector(".mg-tile kbd"), "no shortcut badges");
  check([...pyro.children].every(el => getComputedStyle(el).fontFamily === getComputedStyle(logDiv).fontFamily),
    "ability text uses the combat log font");
  const cost = cmd => tile(cmd).querySelector(".mg-cost");
  const dim = () => pyro.classList.contains("is-unavailable") && !pyro.dataset.proc;
  check(dim() && !pyro.disabled && cost("basic_attack").textContent === "0", "missing proc and free ability");
  receive("duel_snapshot", fixture.streak);
  check(pyro.dataset.proc === "hot-streak" && !tile("fireball").dataset.proc, "only the proc glows");
  checkTiles(fixture.streak);
  check(getComputedStyle(pyro).getPropertyValue("--proc-color").trim() === "#ffd700", "Hot Streak gold");
  check(tile("fire_blast").disabled && tile("fire_blast").classList.contains("is-unavailable") &&
    tile("fire_blast").querySelector(".mg-cd").textContent === "2", "cooling");
  pyro.click();
  check(pyro.dataset.proc && pyro.classList.contains("is-selected") && !sent.length, "proc selection");
  receive("duel_snapshot", fixture.short);
  check(dim() && !pyro.disabled && !sendBtn.disabled, "short on mana without changing selection");
  receive("duel_snapshot", fixture.streak);
  sendBtn.click();
  check(!pyro.dataset.proc && sent.length === 1 && sent[0].data.ability_id === "pyroblast", "pending");
  reply(sent[0], "rejected");
  check(pyro.dataset.proc, "retry");
  receive("duel_snapshot", { ...fixture.snapshots.mage, turn: 1 });
  check(dim() && !tile("fire_blast").disabled && !tile("fire_blast").querySelector(".mg-cd").textContent,
    "proc expired and cooldown recovered");
  sent.length = 0;
}

function testLayout() {
  start("mage");
  receive("duel_snapshot", fixture.streak);
  const bar = document.getElementById("mgActionbar");
  const chat = chatBox.closest(".chat-section");
  const tracker = cooldownTracker.closest(".cooldown-section");
  const controls = sendBtn.closest(".controls");
  const compact = logDiv.getBoundingClientRect().left < controls.getBoundingClientRect().right;
  check(!tracker.offsetWidth && chat.offsetWidth === logDiv.offsetWidth, "full-width chat");
  check(controls.contains(bar) === compact && !bar.contains(sendBtn) && sendBtn.offsetWidth, "Execute placement");
  if (compact) {
    check(bar.getBoundingClientRect().bottom <= sendBtn.getBoundingClientRect().top, "single-column bar above Execute");
  } else {
    check(logDiv.nextElementSibling === bar && bar.offsetWidth === logDiv.offsetWidth &&
      bar.scrollHeight === bar.clientHeight && bar.getBoundingClientRect().bottom <= chat.getBoundingClientRect().top,
      "desktop bar between log and chat");
  }
  tile("pyroblast").click();
  mode("text");
  check(tracker.offsetWidth && cooldownTracker.querySelector(".cooldown-entry") &&
    !bar.offsetWidth && cmdInput.offsetWidth, "restore text mode with cooldowns");
  mode("buttons");
  check(!tracker.offsetWidth && bar.offsetWidth && tile("pyroblast").classList.contains("is-selected") &&
    document.querySelectorAll(".mg-actionbar").length === 1, "restore button layout and selection");
}

function testRepeatedPanels() {
  const entry = { name: "Ward", description: "Absorbs damage", stackable: true, stacks: 2, duration: 3 };
  const show = () => renderEffectPanel(friendlyEffectsPanel, { buffs_magical: [{ ...entry }] });
  const cooldown = (name, turns) => renderFriendlyCooldowns({ ward: turns }, { ward: { name } });
  show();
  cooldown("Ward", 2);
  const label = friendlyEffectsPanel.querySelector(".effect-name"), row = cooldownTracker.firstChild;
  show();
  cooldown("Ward", 2);
  check(label.isConnected && row === cooldownTracker.firstChild, "identical panels replaced their nodes");
  entry.description = "Absorbs more damage";
  show();
  check(friendlyEffectsPanel.querySelector(".effect-name").dataset.tipEffectDesc === entry.description,
    "unchanged name kept an old tooltip");
  entry.stacks = 3;
  entry.duration = 1;
  show();
  cooldown("New Ward", 2);
  check(friendlyEffectsPanel.querySelectorAll(".stack-pip").length === 3 &&
    friendlyEffectsPanel.querySelector(".effect-duration").textContent === "1 turn" &&
    cooldownTracker.textContent === "New Ward — 2 turns", "stale stacks, duration or cooldown name");
  cooldown("New Ward", 1);
  check(cooldownTracker.textContent === "New Ward — 1 turn", "stale cooldown count");
  renderEffectPanel(friendlyEffectsPanel, {});
  renderFriendlyCooldowns({});
}

function testStatusTransitions() {
  const frames = new Map();
  const request = window.requestAnimationFrame, cancel = window.cancelAnimationFrame;
  // Mindgames also turns the HP bar inside out. Only the status text's own frames count here.
  const { mindgames } = window;
  window.mindgames = null;
  const colors = new Set();
  const addStop = CanvasGradient.prototype.addColorStop;
  CanvasGradient.prototype.addColorStop = function(offset, color) {
    colors.add(color.toLowerCase());
    return addStop.call(this, offset, color);
  };
  window.requestAnimationFrame = fn => { frames.set(fn, fn); return fn; };
  window.cancelAnimationFrame = id => { if (!frames.delete(id)) cancel(id); };
  const row = friendlyStatus.parentElement;
  const canvas = () => row.querySelector("canvas");
  const show = (effects, phase = "cue") => renderChampionStatus({ side: "you", effects }, phase);
  function advance(ms) {
    const callbacks = [...frames.keys()];
    frames.clear();
    for (const fn of callbacks) fn(performance.now() + ms);
  }
  const effect = (label, source, priority = 80) => ({
    source_class_id: source, display: { label, priority },
  });
  try {
    friendlyStatus.scrollIntoView({ block: "center" });
    for (const [label, source, style] of [
      ["Stunned", "paladin", "pulse"], ["Stunned", "rogue", "pulse"], ["CYCLONED", "druid", "pulse"],
      ["Knocked Back", "shaman", "pulse"], ["Knocked Back", "druid", "pulse"],
      ["Guarded", "hunter", "pulse"], ["Immune", "mage", "pulse"], ["Frozen", "hunter", "ice"],
      ["Feared", "priest", "terror"], ["Stealthed", "druid", "water"], ["Mindgamed", "priest", "mind"], ["Empowered", "mage", "embers"],
      ["Blinked", "mage", "wraith"], ["Teleported", "warlock", "wraith"], ["Disengaged", "hunter", "wraith"],
      ["Bear Form", "druid", "impact"], ["Cat Form", "druid", "sever"],
      ["Moonkin Form", "druid", "sweep"], ["Tree Form", "druid", "sweep"],
      ["Undead", "death_knight", "grave"],
    ]) {
      const effects = [effect(label, source)];
      show(effects, "instant");
      const box = friendlyStatus.getBoundingClientRect();
      check(!canvas(), "historical animation " + label);
      show([], "instant");
      colors.clear();
      show(effects);
      const current = canvas();
      check(current?.dataset.transition === style && current.dataset.phase === "enter", "entry " + label);
      check(current.getAttribute("aria-hidden") === "true" && friendlyStatus.textContent === label &&
        getComputedStyle(current).pointerEvents === "none", "accessible text " + label);
      show(effects, "boundary");
      show(effects, "snapshot");
      check(canvas() === current && frames.size === 1, "duplicate replay " + label);
      if (style === "terror") {
        const pen = current.getContext("2d"), measure = pen.measureText;
        let reads = 0;
        pen.measureText = function (text) { reads++; return measure.call(this, text); };
        advance(95);
        check(!reads, "Feared remeasured unchanged letters");
        document.fonts.dispatchEvent(new Event("loadingdone"));
        advance(140);
        check(reads === label.length, "Feared kept stale font metrics");
        pen.measureText = measure;
      }
      advance(270);
      const actual = friendlyStatus.getBoundingClientRect();
      check(["x", "y", "width", "height"].every(key => actual[key] === box[key]), "layout drift " + label);
      function hasInk() {
        const c = canvas();
        return c.getContext("2d").getImageData(0, 0, c.width, c.height).data.some(v => v);
      }
      check(hasInk(), "empty entry " + label);
      const hue = getComputedStyle(row).getPropertyValue("--" + source + "-color").trim().toLowerCase();
      if (style === "pulse" || style === "ice") check(colors.has(hue), "caster hue " + source);
      if (style === "embers") check(!colors.has(hue), "Embers used class hue");
      advance(1600);
      check(!canvas() && !frames.size && !friendlyStatus.style.opacity, "entry cleanup " + label);
      colors.clear();
      show([], "boundary");
      advance(240);
      check(canvas()?.dataset.phase === "exit" && canvas().dataset.transition === style && hasInk() &&
        friendlyStatus.textContent === "--", "exit " + label);
      if (style === "pulse" || style === "ice") check(colors.has(hue), "lost exit hue " + source);
      advance(1200);
      check(!canvas() && !frames.size && !friendlyStatus.style.opacity, "exit cleanup " + label);
    }
    const form = effect("Cat Form", "druid", 75);
    const stealth = effect("Stealthed", "druid", 80);
    show([effect("Bear Form", "druid", 75)]);
    show([form]);
    check(canvas()?.dataset.transition === "sever" && frames.size === 1, "form switch");
    const stale = frames.keys().next().value;
    show([form, stealth]);
    stale(performance.now() + 2000);
    check(canvas()?.dataset.transition === "water" && frames.size === 1, "priority interruption");
    show([form]);
    check(friendlyStatus.textContent === "Cat Form" && canvas()?.dataset.phase === "exit", "form restoration");
    advance(450);
    check(canvas() && friendlyStatus.style.opacity > 0, "form shows through the exit");
    show([{ ...effect("Phase Shift", "mage"), blink_like: true }]);
    check(canvas()?.dataset.transition === "wraith", "future blink");
    show([], "instant");
    check(!canvas() && !frames.size, "reset cleanup");
  } finally {
    window.mindgames = mindgames;
    CanvasGradient.prototype.addColorStop = addStop;
    window.requestAnimationFrame = request;
    window.cancelAnimationFrame = cancel;
  }
}

function testStatusPlayback(timers) {
  const send = data => receive("duel_snapshot", data);
  function begin(name) {
    const [initial, turn] = fixture.statusTurns[name];
    receive("duel_role", "P1", name);
    send(initial);
    send(turn);
    send(turn); // No early reconciliation on duplicates.
    check(logDiv.lastElementChild.textContent === "Turn " + turn.turn, name + " turn header");
  }
  function step() {
    check(timers.size === 1, "expected a single pending reveal");
    const fn = timers.keys().next().value;
    timers.delete(fn);
    fn();
  }
  function through(suffix, before = () => {}) {
    while (!logDiv.lastElementChild.textContent.endsWith(suffix)) {
      before();
      step();
    }
  }
  const status = label => check(enemyStatus.textContent === label, "expected " + label +
    " at " + logDiv.lastElementChild.textContent + ", got " + enemyStatus.textContent);
  const duration = () => enemyEffectsPanel.querySelector(".effect-duration")?.textContent;
  const fx = () => enemyStatus.parentElement.querySelector("canvas");

  begin("cheap");
  enemyStatus.scrollIntoView({ block: "center" });
  through("Target stunned.", () => status("--"));
  status("Stunned");
  check(fx()?.dataset.transition === "pulse", "Cheap Shot entrance");
  check(duration() === "1 turn", "transient Cheap Shot panel");
  through("cannot act.", () => status("Stunned"));
  status("Stunned");
  step();
  status("--");
  check(fx()?.dataset.phase === "exit", "Cheap Shot expiry");
  check(!duration(), "Cheap Shot expired at boundary");

  begin("kidney");
  through("Target stunned.", () => status("--"));
  status("Stunned");
  const kidney = fx();
  check(duration() === "2 turns", "Kidney Shot application duration");
  through("cannot act.");
  step();
  status("Stunned");
  check(kidney && fx() === kidney, "Kidney Shot duration restarted entrance");
  check(duration() === "1 turn", "Kidney Shot remaining duration");
  send(fixture.statusTurns.kidney[2]);
  through("cannot act.", () => status("Stunned"));
  step();
  status("--");

  for (const [name, label] of [["fear", "Feared"], ["freeze", "Frozen"]]) {
    begin(name);
    const original = enemyEffectsPanel.querySelector(".effect-name");
    through("breaks on damage.", () => {
      status(label);
      check(original?.isConnected, "denial reapplied existing " + label);
    });
    status("--");
    check(fx()?.dataset.phase === "exit", name + " damage break");
  }
  begin("dispel");
  through("empowered by Avenging Wrath!", () => status("--"));
  status("Empowered");
  check(!logDiv.lastElementChild.textContent.includes("cooldown"), "waited for full buff line");
  through("removed by Mass Dispel!", () => status("Empowered"));
  status("--");
  check(fx()?.dataset.phase === "exit", "Mass Dispel exit");
  check(!logDiv.lastElementChild.textContent.includes("Dispels"), "waited for full removal line");

  for (const name of ["vanish", "prowl"]) {
    begin(name);
    through(name === "vanish" ? "vanishes into the shadows." : "slips into a prowling stealth.");
    status("Stealthed");
    check(fx()?.dataset.transition === "water", name + " stealth entrance");
    through("Flare reveals the target.", () => status("Stealthed"));
    status(name === "vanish" ? "--" : "Cat Form");
    check(fx()?.dataset.phase === "exit" && fx().dataset.transition === "water", name + " Flare");
  }
  for (const [form, style] of [["Bear", "impact"], ["Moonkin", "sweep"], ["Tree", "sweep"]]) {
    begin("prowl-" + form.toLowerCase());
    through("shifts into " + form + " Form.", () => status("Stealthed"));
    status(form + " Form");
    const entrance = fx();
    check(entrance?.dataset.phase === "enter" && entrance.dataset.transition === style,
      "Prowl skipped " + form + " entrance");
    step();
    check(fx() === entrance, form + " entrance restarted at turn boundary");
  }
  begin("mindgames");
  through("Assaults the enemy's mind.");
  status("Mindgamed");
  check(fx()?.dataset.transition === "mind" && fx().dataset.phase === "enter", "Mindgames entrance");
  check(enemyEffectsPanel.textContent.includes("Mindgames"), "Mindgames panel");
  through("Passes the turn.", () => status("Mindgamed"));
  status("Mindgamed");
  step();
  status("Cat Form");
  check(fx()?.dataset.transition === "mind" && fx().dataset.phase === "exit", "Mindgames expiry");

  for (const [name, words, under, last] of [
    ["thunderstorm", "Knocks the enemy away.", "Cat Form", "Druid uses their bare hands to cast Pass Turn. Passes the turn."],
    ["typhoon", "Blasts enemy away.", "--", "Miss because of Typhoon!"],
  ]) {
    begin(name);
    through(words, () => status(under));
    status("Knocked Back");
    const entrance = fx();
    check(entrance?.dataset.transition === "pulse" && entrance.dataset.phase === "enter", name + " entrance");
    check(enemyEffectsPanel.textContent.toLowerCase().includes(name), name + " panel");
    while (timers.size) step();
    status("Knocked Back");
    check(!fx() || fx() === entrance, name + " restarted at the turn boundary");
    send(fixture.statusTurns[name][2]);
    through(last, () => status("Knocked Back"));
    status("Knocked Back");
    step();
    status(under);
    check(fx()?.dataset.transition === "pulse" && fx().dataset.phase === "exit", name + " expiry");
  }

  begin("immune");
  while (timers.size) {
    check(enemyStatus.textContent !== "Stunned", "immune CC appeared");
    step();
  }
  begin("both");
  through("Enemy is stunned.", () => status("--"));
  status("Stunned");
  check(friendlyStatus.textContent === "--", "second stun appeared early");
  step();
  through("Enemy is stunned.");
  check(friendlyStatus.textContent === "Stunned", "second stun missing");
  if (friendlyStatus.getBoundingClientRect().bottom > 0 && enemyStatus.getBoundingClientRect().top < innerHeight) {
    check(fx() && friendlyStatus.parentElement.querySelector("canvas"), "independent stuns");
  }

  begin("kidney");
  through("Target");
  const stale = timers.keys().next().value;
  send(fixture.statusTurns.kidney[2]);
  status("Stunned");
  check(duration() === "1 turn", "interruption failed to settle previous turn");
  receive("disconnect");
  stale();
  status("--");
  receive("duel_role", "P1", "kidney");
  send(fixture.statusTurns.kidney[1]);
  check(!timers.size && !fx() && duration() === "1 turn", "reconnection replayed transient status");
  receive("duel_role", "P1", "mage");
  status("--");
}

// Compare every cached coordinate with the actual sample. Fractional movement can
// change the grid even when its width and height round to the same pixel counts.
function testSampleGrid() {
  const c = document.createElement("canvas").getContext("2d");
  const grid = { stride: 2 }, run = { u: 1, a() {} };
  function draw(left, px, fresh) {
    let samples = 0;
    barFx.kit.field(c, run, [left, 0, left + 12, 8], (x, y, index, column) => {
      check(index === samples++ && column === index % grid.W, "incorrect field index");
      check(grid.fresh === fresh, "incorrect geometry invalidation");
      if (grid.fresh) {
        grid.values[2 * index] = x;
        grid.values[2 * index + 1] = y;
      }
      check(grid.values[2 * index] === x && grid.values[2 * index + 1] === y, "stale sample");
      return 0;
    }, { grid, px });
    check(samples === grid.W * grid.H && samples > 0, "field skipped a sample");
  }
  draw(0, 10000, true);
  const first = grid.values;
  draw(0, 10000, false);
  draw(0.125, 10000, true);
  draw(0.125, 80, true);
  draw(0.125, 80, false);
  draw(0.125, 10000, true);
  check(grid.values === first, "discarded a reusable field buffer");
}

// Give the first-use artwork idle time by hand. The two Rose Window plates must already
// be painted when the heal starts. Its small moving mask is separate.
function testBarPreparation() {
  if (document.hidden) return;
  receive("duel_role", "P1", "priest");
  const box = friendlyHpContainer, queue = new Set();
  const { requestIdleCallback: request, cancelIdleCallback: cancel } = window;
  const proto = CanvasRenderingContext2D.prototype, { putImageData, drawImage } = proto;
  let plates = 0, copies = 0, scratch;
  const step = (ms = 10) => {
    check(queue.size === 1, "expected one idle callback for bar preparation");
    const [run] = queue;
    queue.delete(run);
    run({ timeRemaining: typeof ms === "function" ? ms : () => ms });
  };
  const drain = () => {
    for (let i = 0; queue.size && i < 500; i++) step();
    check(!queue.size, "bar preparation did not finish");
  };
  try {
    window.requestIdleCallback = fn => { queue.add(fn); return fn; };
    window.cancelIdleCallback = fn => queue.delete(fn);
    receive("duel_snapshot", { ...fixture.snapshots.priest, enemy_class_id: "" });
    box.scrollIntoView({ block: "center" });
    const { top, bottom } = box.getBoundingClientRect();
    if (bottom <= 0 || top >= innerHeight) return;
    const before = box.outerHTML;
    proto.putImageData = function (image, ...args) {
      if (image.width === image.height && image.width > 48) plates++;
      return putImageData.call(this, image, ...args);
    };
    proto.drawImage = function (...args) {
      if (!this.canvas.isConnected) {
        copies++;
        scratch = [this.canvas, args[0]];
      }
      return drawImage.apply(this, args);
    };
    step(0);
    step();
    check(!plates && queue.size, "built a whole window in one slice");
    drain();
    check(plates === 2 && !copies && box.outerHTML === before, "prepared the wrong artwork or changed the bar");
    barFx.prepare(box, "priest");
    check(!queue.size, "an unchanged champion queued its artwork again");
    barFx.prepare(box, "mage");
    barFx.play(box, barEffects.healing.priest[1], { from: 0.4, to: 0.72 });
    check(barFx.pending && plates === 2, "the first critical heal rebuilt its plates");
    const active = copies;
    step();
    check(copies === active && !queue.size, "sample competed with a live effect");
    barFx.stop(box);
    const resting = box.outerHTML;
    let budget = 1;
    step(() => budget-- > 0 ? 10 : 0);
    check(copies === active && queue.size, "sample started after its idle budget ran out");
    drain();
    check(copies > active && box.outerHTML === resting && !barFx.pending, "preparation missed the raster or changed the bar");
    check(scratch.every(canvas => canvas.width === 0), "sample kept its scratch canvases");
    barFx.prepare(box, "mage");
    check(!queue.size, "repeated the first fire raster");
    barFx.prepare(box, "paladin");
    step();
    barFx.stop();
    check(!queue.size && !barFx.pending, "duel reset left bar work behind");
  } finally {
    barFx.stop();
    Object.assign(window, { requestIdleCallback: request, cancelIdleCallback: cancel });
    Object.assign(proto, { putImageData, drawImage });
    receive("disconnect");
  }
}

// Steps the bar effects by hand, 20 frames a second, and compares the end of the health and the
// shield that the browser computes with the real values. No time passes for CSS transitions here,
// so one that starts by mistake keeps the old value and fails the check.
function testBarPainting() {
  receive("duel_role", "P1", "mage");
  receive("duel_snapshot", fixture.snapshots.mage);
  const box = friendlyHpContainer;
  box.scrollIntoView({ block: "center" });
  const { top, bottom } = box.getBoundingClientRect();
  if (document.hidden || bottom <= 0 || top >= innerHeight) return;
  barFx.stop();
  const real = { now: performance.now, request: window.requestAnimationFrame };
  let clock = performance.now(), queue = [];
  performance.now = () => clock;
  window.requestAnimationFrame = fn => queue.push(fn);
  const frame = () => {
    clock += 50;
    for (const fn of queue.splice(0)) fn(clock);
  };
  const percent = (bar, name) => parseFloat(getComputedStyle(bar)[name]) / box.clientWidth * 100;
  // The padding of a shield is the part behind the health.
  const painted = () => {
    const [left, width, behind] = ["left", "width", "paddingLeft"].map(name => percent(friendlyAbsorbBar, name));
    return { hp: percent(friendlyHpBar, "width"), left: left + behind, size: width - behind, behind };
  };
  // How much thicker the paint lies on the new health than on the old, next to where the old ended.
  // From 0 to 255, by the middle row, so single sparks don't count.
  const seam = share => {
    const canvas = box.querySelector(".bar-fx-canvas"), scale = canvas.width / parseFloat(canvas.style.width);
    const pad = -parseFloat(canvas.style.left), x = (pad + box.clientWidth * share) * scale, rows = [];
    const height = Math.floor((box.clientHeight - 2) * scale), wide = Math.ceil(2 * scale);
    const alphas = at => {
      const { data } = canvas.getContext("2d").getImageData(Math.round(at), Math.round((pad + 1) * scale), wide, height);
      return Array.from({ length: height }, (_, y) => {
        let sum = 0;
        for (let i = 0; i < wide; i++) sum += data[(y * wide + i) * 4 + 3];
        return sum / wide;
      });
    };
    const left = alphas(x - 4 * scale), right = alphas(x + 2 * scale);
    for (let y = 0; y < height; y++) rows.push(right[y] - left[y]);
    return rows.sort((a, b) => a - b)[height >> 1];
  };
  const show = (hp, absorb, event, phase = "cue") =>
    renderChampionResources({ side: "you", res: { hp, hp_max: 100, absorb, mp: 0, mp_max: 0 }, event }, phase);
  const playing = () => box.classList.contains("bar-fx");
  const rests = (hp, absorb, label) => {
    const at = painted();
    check(!playing() && Math.abs(at.hp - hp) < 0.5 && Math.abs(at.left - hp) < 0.5 && Math.abs(at.size - absorb) < 0.5,
      label + " rests at " + JSON.stringify(at));
  };
  try {
    const heals = [...Object.keys(fixture.snapshots), "item"].filter(by => barEffects.healing[by])
      .flatMap(by => [{ by }, { by, critical: true }]);
    for (const source of Object.keys(barEffects.special.healing)) heals.push({ by: "item", source });
    for (const heal of heals) {
      const event = { kind: "healing", ...heal }, name = barEffects.effectFor(event);
      show(40, 16, undefined, "instant");
      void box.offsetWidth;
      show(72, 16, event);
      check(playing(), name + " did not start");
      const layer = element => Number(getComputedStyle(element).zIndex) || 0;
      check(layer(friendlyAbsorbBar) < layer(friendlyHpBar) && layer(friendlyHpBar) < layer(friendlyHpText),
        name + " stacks the bar wrong");
      // The shield only ever moves right, in one glide, and leaves no hole behind the heal.
      let { left } = painted();
      check(Math.abs(left - 40) < 0.5, name + " moved the shield at once");
      const past = [];
      for (let i = 0; i < 100 && playing(); i++) {
        past.push({ seam: seam(0.4), hp: painted().hp, moves: box.style.transform + friendlyHpText.style.transform });
        frame();
        const at = painted();
        check(at.size > 15.5 && at.left > left - 0.1 && at.left - left < 12, name + " shield went from " + left + " to " + at.left);
        check(!box.classList.contains("bar-fx-moving") || at.left - at.behind < 0.1, name + " left a gap before the shield");
        left = at.left;
      }
      rests(72, 16, name);
      // Well before its end the bar's own health lies under the effect, with no paint that ends in
      // a line where the old health did, and the number has come to rest.
      const late = past[Math.floor(past.length * 0.85)];
      check(Math.abs(late.hp - 72) < 0.5 && Math.abs(late.seam) < 40, name + " leaves a line at the old health: " + JSON.stringify(late));
      check(!past.at(-1).moves, name + " still moves the bar in its last frame: " + past.at(-1).moves);
    }
    const { transitionProperty, transitionDuration } = getComputedStyle(friendlyHpText);
    check(/text-shadow|all/.test(transitionProperty) && parseFloat(transitionDuration) > 0, "the outline of the number switches at once");
    // On a full bar the health stops at the sliver of shield, until the page lays it on top again.
    show(80, 30, undefined, "instant");
    void box.offsetWidth;
    show(100, 30, { kind: "healing", by: "priest" });
    let over = 0;
    for (let i = 0; i < 100 && playing(); i++) {
      over = Number(box.style.getPropertyValue("--bar-fx-over"));
      const at = painted();
      check(at.size > 1 && (!box.classList.contains("bar-fx-moving") || at.hp <= at.left + 0.1), "health covers the full bar's shield");
      frame();
    }
    check(!playing() && painted().hp > 99.5 && painted().size > 1, "full bar rests at " + JSON.stringify(painted()));
    check(over > 0.99, "the shield of a full bar changes its color at the end: " + over);
    // HP paid while a heal still plays shows at once, with no dip under the new value.
    for (const by of Object.keys(barEffects.healing)) {
      show(40, 16, undefined, "instant");
      void box.offsetWidth;
      show(76, 16, { kind: "healing", by });
      for (let i = 0; i < 18; i++) frame();
      show(69, 16);
      for (let i = 0; i < 9; i++) {
        frame();
        check(painted().hp > 68.5, by + " heal dips after a cost");
      }
      if (!playing()) rests(69, 16, by + " heal after a cost");
      check(!playing(), by + " heal hides HP already spent");
    }
    // A hit that breaks the shield leaves it where it stood.
    for (const by of Object.keys(barEffects.damage)) {
      for (const critical of [false, true]) {
        show(60, 14, undefined, "instant");
        void box.offsetWidth;
        show(38, 0, { kind: "damage", by, critical });
        for (let i = 0; i < 100 && playing(); i++) {
          const at = painted();
          check(at.size < 0.5 || Math.abs(at.left - 60) < 0.5, by + " hit drags the broken shield to " + at.left);
          frame();
        }
        rests(38, 0, by + " hit");
      }
    }
  } finally {
    barFx.stop();
    performance.now = real.now;
    window.requestAnimationFrame = real.request;
    receive("disconnect");
  }
}

function testResourcePlayback(timers) {
  const send = data => receive("duel_snapshot", data);
  const bars = {
    you: [friendlyHpText, friendlyHpBar, friendlyAbsorbBar, friendlyPrimaryText, friendlyPrimaryBar, friendlyPrimaryLabel],
    enemy: [enemyHpText, enemyHpBar, enemyAbsorbBar, enemyPrimaryText, enemyPrimaryBar, enemyPrimaryLabel],
  };
  const near = (style, percent) => Math.abs(parseFloat(style) - percent) < 0.01;
  function shows(side, res, resource, label, dead = false) {
    const [hp, hpBar, absorbBar, primary, primaryBar, name] = bars[side];
    const shield = res.absorb > 0 && !dead ? " (+" + res.absorb + ")" : "";
    const value = res[resource.id], max = res[resource.id + "_max"];
    check(hp.textContent === res.hp + " / " + res.hp_max + shield, label + " " + side + " HP " + hp.textContent);
    // Text and width come from one update.
    check(near(hpBar.style.width, dead ? 100 : Math.max(0, res.hp) / res.hp_max * 100), label + " HP width");
    check(hpBar.classList.contains("hp-dead") === dead, label + " defeat styling");
    check((parseFloat(absorbBar.style.width) > 0) === Boolean(shield), label + " shield width");
    check(primary.textContent === value + " / " + max && near(primaryBar.style.width, max ? value / max * 100 : 0) &&
      name.textContent === resource.label && primaryBar.classList.contains(
        { mp: "mana", rage: "rage", energy: "energy" }[resource.id]), label + " " + side + " resource");
    // An effect moves the fill itself.
    check(hpBar.parentElement.classList.contains("bar-fx-moving") ||
      (getComputedStyle(hpBar).transitionProperty === "width" &&
      getComputedStyle(hpBar).transitionDuration === "0.3s"), label + " transition");
  }
  const final = (data, label) => ["you", "enemy"].forEach(side =>
    shows(side, data[side], data[side + "_resource"], label, data[side].hp <= 0));
  function step() {
    check(timers.size === 1, "expected a single pending reveal");
    const fn = timers.keys().next().value;
    timers.delete(fn);
    fn();
  }
  function begin(name) {
    const [initial, turn] = fixture.resourceTurns[name];
    receive("duel_role", "P1", name);
    send(initial);
    final(initial, name + " initial");
    send(turn);
    send(turn); // Duplicates must not reveal the result.
    return { initial, turn };
  }

  for (const name of Object.keys(fixture.resourceTurns)) {
    const { initial, turn } = begin(name);
    function harvest(stacks, attack) {
      const effect = friendlyEffectsPanel.querySelector('[data-tip-effect-name="Soul Harvest"]');
      const row = effect?.closest(".effect-row.buff");
      check(row?.querySelector(".stacks-number").textContent === String(stacks) &&
        effect.dataset.tipEffectDesc.includes(stacks * 10 + "%") &&
        effect.dataset.tipEffectDesc.includes("Chaos Bane"), "Soul Harvest panel " + stacks);
      championTips.show("you", { clientX: 20, clientY: 150 });
      check(document.querySelector("#cmpTipStatGrid .tip-stat-val.increased").textContent === String(attack),
        "Soul Harvest champion Attack " + attack);
      championTips.hide();
    }
    if (name === "shadowmourne") harvest(5, 30);
    const current = Object.fromEntries(["you", "enemy"].map(side =>
      [side, { res: initial[side], resource: initial[side + "_resource"] }]));
    const first = turn.log.lastIndexOf("Turn " + turn.turn);
    let applied = 0, steps = 0;
    // Derive the expected state from the text already on screen at every step.
    while (true) {
      // Counted from the turn's header, because a full log drops its oldest rows.
      const index = first + logDiv.childElementCount - 1 -
        [...logDiv.children].findLastIndex(row => row.matches(".logLineTurnHeader"));
      const length = Array.from(logDiv.lastElementChild.textContent).length;
      if (name === "shadowmourne") {
        const damage = logDiv.lastElementChild.querySelector(".log-damage");
        if (damage) check(damage.nextSibling?.nodeType === Node.TEXT_NODE &&
          damage.nextSibling.textContent === " damage." &&
          getComputedStyle(damage.parentElement).color === getComputedStyle(logDiv.lastElementChild).color,
          "Chaos Bane must reveal the uncolored damage suffix and period with the hit");
      }
      const before = applied;
      for (const [row, cues] of Object.entries(turn.log_resources)) {
        for (const cue of cues) {
          if (cue.shown || +row > index || (+row === index && cue.end > length)) continue;
          cue.shown = true;
          current[cue.side] = cue;
          applied++;
        }
      }
      check(applied - before <= 2, name + " revealed several events together");
      for (const side of ["you", "enemy"]) shows(side, current[side].res, current[side].resource, name + " step " + steps);
      const settling = timers.values().next().value === 850;
      if (settling) break;
      step();
      steps++;
      // The last component's step also reaches the authoritative boundary.
      if (timers.values().next().value === 850) break;
    }
    const total = Object.values(turn.log_resources).flat();
    // Chaos Bane hits only the enemy champion, so it is the one turn with a single change.
    check(applied === total.length && total.length > (name === "shadowmourne" ? 0 : 1), name + " missed a cue " + applied + "/" + total.length);
    total.forEach(cue => delete cue.shown);
    final(turn, name + " boundary");
    if (name === "shadowmourne") {
      harvest(1, 22);
      const hit = logDiv.lastElementChild;
      const damage = hit.querySelector(".log-damage");
      check(hit.textContent.startsWith("Chaos Bane hits ") && /^\d+ Shadow$/.test(damage.textContent) &&
        getComputedStyle(damage).color === "rgb(128, 128, 255)" &&
        hit.textContent.endsWith("(3 absorbed by Ice Barrier)"), "Chaos Bane damage presentation");
    }
    step();
    final(turn, name + " settled");
    const observer = new MutationObserver(() => {});
    for (const part of Object.values(bars).flat()) observer.observe(part, { childList: true, attributeFilter: ["class"] });
    send(turn);
    const changed = observer.takeRecords();
    observer.disconnect();
    check(!changed.length, name + " repeated snapshot rewrote bar labels or classes");
    check(!timers.size, name + " left a timer");
  }

  // Three hits are three updates: shield, shield and HP, then HP.
  begin("multihit");
  const seen = new Set([enemyHpText.textContent]);
  while (timers.values().next().value !== 850) {
    step();
    seen.add(enemyHpText.textContent);
  }
  check(seen.size === 4, "multi-hit updates " + [...seen]);
  step();

  // Effects start with the event that a cue carries. A cost has none and a snapshot never.
  const { play } = barFx;
  let played = [];
  const names = new Map([[friendlyHpBar, "HP"], [enemyHpBar, "enemy HP"],
    [friendlyPrimaryBar, "power"], [enemyPrimaryBar, "enemy power"]]);
  barFx.play = (box, id, change) => {
    const bar = box.querySelector(".bar-fill");
    played.push(names.get(bar) + " " + id);
    // The page shows the new value first.
    check(near(bar.style.width, change.to * 100), "effect " + played.at(-1) + " ahead of its bar");
    play(box, id, change);
  };
  try {
    for (const [name, expected] of Object.entries({
      multihit: "power spend,enemy HP unmaking,enemy HP unmaking",
      drain: "enemy power spend,HP smolder,power spend,enemy HP blacktide,HP siphon",
      mirror: "power spend,enemy HP blacktide,enemy power spend,HP blacktide,HP siphon,enemy HP siphon",
      backlash: "enemy power spend,HP smolder,power spend,enemy HP blacktide,HP blacktide",
      rescue: "enemy power spend,HP smolder,power spend,HP vigil",
      lethal: "enemy power spend,HP smolder",
      form: "enemy power spend,HP smolder,power gain",
      victory: "enemy HP flinch,power gain,HP transfusion",
      pact: "power spend",
      shadowmourne: "enemy HP blacktide",
    })) {
      played = [];
      begin(name);
      while (timers.size) step();
      check(played.join() === expected, name + " played " + played);
    }
    // The heal's own flag picks the effect, also for a class with no critical heal today.
    for (const by of [...Object.keys(fixture.snapshots), "item"]) {
      const [normal, critical] = [false, true].map(critical =>
        barEffects.effectFor({ kind: "healing", by, source: "empowerment", critical }));
      check(barFx.has(normal) && barFx.has(critical) && normal !== critical, by + " heal effects");
    }
    check(barEffects.effectFor({ kind: "healing", by: "priest", source: "vampiric_touch" }) === "communion" &&
      barEffects.effectFor({ kind: "healing", by: "priest", source: "vampiric_touch", critical: true }) === "rosewindow",
      "special effect and its fallback");
    played = [];
    begin("multihit");
    while (!played.includes("enemy HP unmaking")) step();
    const { top, bottom } = enemyHpBar.getBoundingClientRect();
    check(document.hidden || bottom <= 0 || top >= innerHeight ||
      enemyHpBar.parentElement.querySelector(".bar-fx > .bar-fx-canvas"), "effect did not start");
    receive("disconnect");
    check(!document.querySelector(".bar-fx") && !enemyHpBar.parentElement.style.transform, "effect outlived its duel");
  } finally {
    barFx.play = play;
  }

  // A newer turn settles this one first and then starts from its result.
  const { turn } = begin("multihit");
  while (enemyHpText.textContent.includes("(+12)")) step();
  let stale = timers.keys().next().value;
  const next = fixture.resourceTurns.multihit[2];
  send(next);
  final(turn, "interrupted");
  stale();
  final(turn, "stale timer");
  while (timers.size) step();
  final(next, "newer turn");

  // Skipped playback, reconnects and fresh history are immediate and never replay.
  begin("multihit");
  step();
  window.dispatchEvent(new Event("pagehide"));
  final(turn, "skipped");
  check(!timers.size, "skipped playback left a timer");
  begin("multihit");
  step();
  stale = timers.keys().next().value;
  receive("disconnect");
  final(turn, "disconnect");
  receive("duel_role", "P1", "drain");
  send(fixture.resourceTurns.drain[1]);
  stale();
  final(fixture.resourceTurns.drain[1], "reconnected");
  check(!timers.size, "history replayed bars");
  receive("duel_role", "P1", "mage");
}

// The breath belongs to the name of the spell and the roar to the number, also after the name of a legendary
// weapon, which has marks around it that nobody sees.
function testClassEffectCues(timers) {
  const { breathe, roar, rend } = dragonRoar, [initial, turn] = fixture.roarTurn, at = {};
  for (const name of ["breathe", "roar", "rend"]) dragonRoar[name] = () => { at[name] = logDiv.lastElementChild.textContent; };
  try {
    receive("duel_role", "P1", "roar");
    receive("duel_snapshot", initial);
    receive("duel_snapshot", turn);
    while (timers.size) {
      const fn = timers.keys().next().value;
      timers.delete(fn);
      fn();
    }
    check(/uses Shadowmourne to cast Dragon Roar\.?$/.test(at.breathe), "the breath comes at: " + at.breathe);
    check(/Deals \d+ Physical( damage\.)?$/.test(at.roar), "the roar comes at: " + at.roar);
  } finally {
    Object.assign(dragonRoar, { breathe, roar, rend });
    receive("disconnect");
  }
}

function testPlayback(input) {
  start("mage");
  mode(input);
  const row = () => logDiv.lastElementChild;
  const log = ["Turn 1", "Mage(you) Has HOT STREAK!"];
  const note = "(4 absorbed by Power Word: Shield, 2 absorbed by Ice Barrier)";
  const cast = "Mage(you) casts Arcane Barrage. Roll d6 = 3. Critical hit! 8 Arcane damage. 8 Arcane damage. " + note;
  const first = cast.indexOf("8 Arcane"), second = cast.lastIndexOf("8 Arcane");
  const snap = (turn, phase = "combat") => receive("duel_snapshot", {
    ...fixture.snapshots.mage, turn, phase, log, log_start: 1, log_length: log.length,
    log_damage: { 2: [[first, first + 8, "arcane"], [second, second + 8, "arcane", true]] },
  });
  const timers = new Map();
  const schedule = window.setTimeout, cancel = window.clearTimeout;
  window.setTimeout = (fn, ms) => {
    if (![95, 220, 330, 350, 470, 750, 850].includes(ms)) return schedule(fn, ms);
    timers.set(fn, ms);
    return fn;
  };
  window.clearTimeout = id => { if (!timers.delete(id)) cancel(id); };
  function tick(delay, expected) {
    const [fn, ms] = timers.entries().next().value || [];
    check(timers.size === 1 && ms === delay, "expected playback delay " + delay + ", got " + ms);
    timers.delete(fn);
    fn();
    if (expected) check(row().textContent.endsWith(expected), "expected " + expected + ", got " + row().textContent);
  }
  try {
    log.push(cast, "Critical heal! Restores 21 HP.");
    snap(1);
    const header = row();
    snap(1);
    check(row() === header && header.textContent === "Turn 1" && lastLogLength === 4, "duplicate restarted turn");
    check(getComputedStyle(header).animationDuration === "0.19s", "stream duration");
    passBtn.click();
    if (input === "buttons") sendBtn.click();
    check(sent.at(-1).event === "duel_action" && sent.at(-1).data.turn === 1, "playback blocked input");
    tick(330, log[1]);
    const proc = row();
    check(!proc.querySelector(".log-word") && getComputedStyle(proc, "::before").animationDuration === "0.75s" &&
      getComputedStyle(proc, "::after").animationDuration === "0.85s", "instant reminder and glint");
    tick(750, "Mage(you)");
    tick(95, "casts");
    tick(95, "Arcane Barrage.");
    tick(220, "Roll d6 = 3.");
    check(getComputedStyle(row().querySelector(".log-roll")).whiteSpace === "nowrap", "roll wrapped");
    tick(220, "Critical hit!");
    tick(95, "8 Arcane damage.");
    const hit = row().querySelector(".log-damage");
    check(getComputedStyle(hit).animationDuration === "0.48s" &&
      getComputedStyle(hit.querySelector(".n")).animationName === "pop", "ordinary impact");
    tick(350, "8 Arcane damage. 8 Arcane damage.");
    const crit = row().querySelector(".critical");
    const number = crit.querySelector(".n");
    check(getComputedStyle(crit).animationDuration === "0.7s" &&
      getComputedStyle(number).animationName === "slam" &&
      getComputedStyle(number, "::before").animationDuration === "0.4s", "per-component critical impact");
    tick(350, note);
    check(row().textContent === cast && row().querySelectorAll(".log-absorb [data-tip-ability]").length === 2 &&
      row().querySelector(".log-damage") === hit && logDiv.scrollWidth <= logDiv.clientWidth,
      "shield grouping, retained markup and width");
    tick(470, "Critical heal!");
    tick(95, "Restores");
    tick(95, "21 HP.");
    check(getComputedStyle(row().querySelector(".log-heal")).color === "rgb(77, 255, 77)", "healing emphasis");

    log.push("Turn 2", "Warlock drains 8 HP.", "Shaman(you) gains 10 mana from Mana Tide Totem.",
      "Priest casts Flash Heal.", "Restores 11 HP.");
    snap(2);
    tick(330, "Warlock");
    tick(95, "drains");
    tick(95, "8 HP.");
    const drain = row().querySelector(".log-hit .log-heal");
    check(drain.textContent === "8 HP" && getComputedStyle(drain).animationName === "impact" &&
      getComputedStyle(drain).color === "rgb(77, 255, 77)", "Drain Life healing unit");
    tick(470, "Shaman(you)");
    tick(95, "gains 10 mana");
    tick(95, "from");
    tick(95, "Mana Tide Totem.");
    check(row().textContent === log[6] && row().lastElementChild.textContent === "Mana Tide Totem.",
      "Mana Tide Totem grouping");
    tick(470, "Priest");
    const partial = row(), stale = timers.keys().next().value;
    log.push("Turn 3", "Final hit.", "Post-Combat Summary|T:3", "Mage(you) wins the duel.");
    snap(3, "ended");
    stale();
    receive("duel_system", "Duel ended.", { match_id: "mage", log_length: log.length });
    check(partial.textContent === log[7] && partial.nextSibling.textContent === log[8] &&
      row().textContent === "Turn 3" && !partial.matches(".log-playing"), "overlap did not finish previous turn");
    tick(330, "Final");
    tick(95, "hit.");
    tick(470, "DUEL ENDED!");
    const banner = row();
    snap(3, "ended");
    check(row() === banner && banner.previousSibling.textContent === log.at(-1) &&
      banner.previousSibling.previousSibling.querySelector(".log-summary"), "terminal order or duplicate");
    receive("disconnect");
    check(!timers.size && !logDiv.querySelector(".log-playing"), "disconnect left playback active");
    receive("duel_role", "P1", "mage");
    snap(3, "ended");
    check(!timers.size && row().textContent.includes("DUEL ENDED!"), "reconnected history replayed");
    testStatusPlayback(timers);
    testResourcePlayback(timers);
    testClassEffectCues(timers);
    testBarPainting();
    testRepeatedPanels();
    testStatusTransitions();
  } finally {
    window.setTimeout = schedule;
    window.clearTimeout = cancel;
  }
}

function testDamageColors() {
  const schools = {
    none: "#FFFFFF", physical: "#FFFF00", holy: "#FFE680", fire: "#FF8000",
    nature: "#4DFF4D", frost: "#80FFFF", shadow: "#8080FF", arcane: "#FF80FF",
  };
  for (const input of ["text", "buttons"]) {
    mode(input);
    for (const [school, hex] of Object.entries(schools)) {
      const label = school === "none" ? "" : " " + school[0].toUpperCase() + school.slice(1);
      const phrase = "10" + label;
      const line = "Fireball deals " + phrase + " damage. <img> 10 Fire damage.";
      appendLine(line, "logLineTurn", [[15, 15 + phrase.length, school]]);
      const row = logDiv.lastElementChild;
      const spans = row.querySelectorAll(".log-damage");
      check(spans.length === 1 && spans[0].textContent === phrase && row.textContent === line &&
        spans[0].nextSibling.nodeValue.startsWith(" damage.") &&
        !row.querySelector("img") && row.querySelector("[data-tip-ability]"), input + " " + school);
      const rgb = hex.slice(1).match(/../g).map(value => parseInt(value, 16)).join(", ");
      const damage = getComputedStyle(spans[0]);
      const number = spans[0].querySelector(".n");
      const digits = getComputedStyle(number);
      check(damage.color === "rgb(" + rgb + ")" && digits.color === damage.color, "damage color " + school);
      check(number.textContent === "10" && digits.fontFamily.startsWith("Cinzel") &&
        Math.abs(parseFloat(digits.fontSize) / parseFloat(damage.fontSize) - 1.05) < 0.001 &&
        digits.fontWeight === "700" && damage.fontWeight === "700" &&
        damage.textShadow !== "none" && digits.textShadow === damage.textShadow &&
        getComputedStyle(row).textShadow === "none", input + " damage emphasis " + school);
    }
    for (const note of ["(15 absorbed by Power Word: Shield)", "(4 absorbed by Ice Barrier, 2 absorbed by Dark Pact)", "6 absorbed by Ice Barrier."]) {
      const line = "Priest suffers 15 Shadow damage from the backlash of Shadow Word: Death. " + note;
      appendLine(line, "logLineTurn", [[15, 24, "shadow"]]);
      const row = logDiv.lastElementChild;
      const damage = row.querySelector(".log-damage");
      const shields = row.querySelectorAll(".log-absorb [data-tip-ability]");
      check(row.textContent === line && damage.textContent === "15 Shadow" &&
        getComputedStyle(damage).color === "rgb(128, 128, 255)" &&
        shields.length === note.split("absorbed by").length - 1 &&
        [...shields].every(shield => getComputedStyle(shield).color === getComputedStyle(row).color &&
          getComputedStyle(shield).textShadow === "none"),
        "absorption color and tooltips " + note);
    }
    appendLine("<img> 10 Fire damage", "logLineTurn", [[0, 5, "fire"], [6, 20, 'fire)"><img>']]);
    const row = logDiv.lastElementChild;
    check(!row.querySelector("img") && row.textContent === "<img> 10 Fire damage" &&
      row.querySelectorAll(".log-damage").length === 1, "damage escaping");
  }
}

function testInput() {
  mode("buttons");
  testClassPresentation();
  testPrep();
  testForms();
  testButtonTooltips();
  testApostrophes();
  testButtonStates();
  testLayout();
  start("mage", "prep");
  cmdInput.value = "/class mage";
  sendBtn.click();
  cmdInput.value = "/item weapon wand_of_fire";
  cmdInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
  lockBtn.click();
  check(sent.length === 3 && sent[0].data.class_id === "mage" &&
    sent[1].data.items.weapon === "wand_of_fire" && sent[2].event === "duel_lock_in", "prep");
  sent.length = 0;
  for (const key of Object.keys(fixture.snapshots)) {
    if (key === "druid") continue; // Covered for each form above.
    start(key);
    checkTiles(fixture.snapshots[key]);
    const expected = Object.entries(fixture.options.abilities).filter(([, a]) =>
      a.classes?.includes(key) && !a.tags.includes("passive"));
    check(expected.every(([cmd]) => tile(cmd)) && tile("basic_attack") &&
      document.querySelectorAll(".mg-tile").length === expected.length + 1, key + " catalog");
    check(sendBtn.disabled && lockBtn.disabled, key + " initial state");
    tile(expected[0][0]).click();
    check(!sendBtn.disabled && !sent.length, key + " selection");
  }
  start("mage");
  const snap = (turn, extra = {}) => receive("duel_snapshot", { ...fixture.snapshots.mage, turn, ...extra });
  snap(0, { friendly_cooldowns: { blink: 2 } });
  tile("blink").click();
  check(sendBtn.disabled, "cooldown");
  tile("fireball").click();
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "1" }));
  check(tile("basic_attack").classList.contains("is-selected") && !sent.length, "hotkey");
  passBtn.click();
  check(passBtn.classList.contains("mg-selected") && !sent.length, "Pass must wait");
  sendBtn.click();
  sendBtn.click();
  mode("text");
  passBtn.click();
  check(sent.length === 1 && sent[0].event === "duel_action" &&
    sent[0].data.ability_id === "pass_turn" && sendBtn.disabled, "pending");
  reply(sent[0], "accepted", { match_id: "other" });
  reply(sent[0], "rejected", { turn: 10 });
  check(passBtn.disabled, "wrong scope");
  receive("duel_system", "Action received. Pass Turn");
  reply(sent[0], "rejected");
  check(!sendBtn.disabled, "retry in text mode");
  cmdInput.value = "Fire Blast";
  cmdInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
  mode("buttons");
  reply(sent[0], "accepted");
  check(sent[1].data.ability_id === "Fire Blast" && passBtn.disabled, "late same-turn reply");
  reply(sent[1], "rate_limited");
  tile("fireball").click();
  sendBtn.click();
  reply(sent[2], "accepted");
  mode("text");
  passBtn.click();
  mode("buttons");
  snap(0);
  check(sent.length === 3 && passBtn.disabled && tile("fireball").disabled, "accepted");
  snap(1);
  snap(0, { your_action: "pass_turn" });
  passBtn.click();
  sendBtn.click();
  check(sent[3].data.turn === 1, "stale turn");
  snap(2);
  reply(sent[3], "accepted");
  check(!passBtn.disabled && sendBtn.disabled, "late turn reply");
  snap(2, { your_action: "fireball" });
  check(passBtn.disabled, "snapshot restored acceptance");
  snap(3, { phase: "ended" });
  snap(3);
  check(document.body.dataset.mgBar === "off", "ended");
  start("warrior");
  tile("execute").click();
  sendBtn.click();
  start("druid");
  reply(sent[4], "accepted");
  snap(4, { your_action: "fireball" });
  receive("duel_snapshot", fixture.forms.bear);
  check(!tile("maul").disabled && sendBtn.disabled, "consecutive duels");
  tile("maul").click();
  sendBtn.click();
  reply(sent[5], "rejected");
  tile("cat").click();
  sendBtn.click();
  reply(sent[6], "duplicate", { ability_id: "pass_turn" });
  check(passBtn.disabled && passBtn.classList.contains("mg-selected"), "duplicate");
  receive("duel_system", "Closed", { match_id: "druid", closed: true });
  receive("duel_snapshot", fixture.snapshots.druid);
  check(document.body.dataset.mgBar === "off", "room closed");
  start("mage");
  mode("text");
  passBtn.click();
  check(sent[7].data.ability_id === "pass_turn", "text Pass");
  reply(sent[7], "accepted");
  mode("buttons");
  check(passBtn.disabled && sendBtn.disabled, "text acceptance");
  receive("duel_system", "Duel ended.", { match_id: "mage", log_length: 0 });
  snap(0);
  check(document.body.dataset.mgBar === "off", "terminal notice without final snapshot");
  start("warrior");
  passBtn.click();
  sendBtn.click();
  receive("disconnect");
  reply(sent[8], "accepted");
  check(document.body.dataset.mgBar === "off" && localStorage.getItem("mkg-input-mode") === "buttons", "disconnect");
  start("druid");
}

// Real frames, because the looks watch the page and paint on their own.
async function testBarLooks() {
  if (document.hidden) return;
  const wait = ms => new Promise(done => setTimeout(done, ms));
  const until = async (ready, label) => {
    for (let i = 0; i < 100 && !ready(); i++) await wait(50);
    check(ready(), label);
  };
  const champion = [friendlyHpBar, friendlyPrimaryBar, enemyHpBar, enemyPrimaryBar];
  const live = bar => bar.parentElement.classList.contains("is-live");
  const plain = bar => !live(bar) && getComputedStyle(bar).backgroundImage.includes("gradient") &&
    getComputedStyle(bar.parentElement.querySelector(".bar-look") || document.head).display === "none";
  receive("duel_role", "P1", "druid");
  receive("duel_snapshot", fixture.snapshots.druid);
  if (!window.barLooks) return check(champion.every(plain), "no WebGL keeps the plain bars");
  barLooks.dress();
  await until(() => barLooks.kinds.every(barLooks.has), "looks did not compile");
  await until(() => champion.every(live), "looks did not reach the bars");

  // The average color of the picture between two shares of the bar.
  const color = (bar, from, to) => {
    const canvas = bar.parentElement.querySelector(".bar-look"), x = Math.round(canvas.width * from);
    const { data } = canvas.getContext("2d").getImageData(x, 0, Math.round(canvas.width * to) - x, canvas.height);
    return [0, 1, 2].map(c => {
      let sum = 0;
      for (let i = c; i < data.length; i += 4) sum += data[i];
      return sum / data.length * 4;
    });
  };
  const picture = bar => bar.parentElement.querySelector(".bar-look").toDataURL();
  friendlyHpBar.scrollIntoView({ block: "center" });
  await new Promise(requestAnimationFrame);
  const box = friendlyHpContainer, cover = box.querySelector(".bar-look.over");
  // The extra picture is needed until a broken shield finishes shrinking.
  const hit = shield => barFx.play(box, "smolder", { from: 0.7, to: 0.4, shield: { from: shield, to: 0 } });
  hit(0);
  await new Promise(requestAnimationFrame);
  check(getComputedStyle(cover).display === "none", "painted a cover without a shield");
  barFx.stop(box);
  hit(0.2);
  await new Promise(requestAnimationFrame);
  check(getComputedStyle(cover).display === "block" && cover.toDataURL() === picture(friendlyHpBar),
    "missing health over a shrinking shield");
  await until(() => getComputedStyle(cover).display === "none", "kept the cover after the shield broke");
  barFx.stop(box);
  const show = (id, hp, power, phase = "instant") => renderChampionResources({
    side: "you", resource: { id, label: id },
    res: { hp, hp_max: 100, absorb: 0, [id]: power, [id + "_max"]: 100 },
  }, phase);
  for (const [id, matches] of Object.entries({
    mp: ([r, g, b]) => b > g && g > r,
    rage: ([r, g, b]) => r > g * 1.8 && g > b,
    energy: ([r, g, b]) => r > g && g > b * 1.8,
  })) {
    show(id, 100, 100);
    await wait(700);
    check(matches(color(friendlyPrimaryBar, 0.1, 0.9)), id + " has the wrong look: " + color(friendlyPrimaryBar, 0.1, 0.9));
    show(id, 60, 40);
    await wait(2600); // until what the loss left behind has faded
    for (const [bar, share] of [[friendlyHpBar, 0.6], [friendlyPrimaryBar, 0.4]]) {
      const [full, empty] = [color(bar, share - 0.12, share - 0.02), color(bar, share + 0.15, share + 0.25)]
        .map(rgb => Math.max(...rgb));
      check(full > empty * 2, id + " look ends at the wrong place: " + full + " to " + empty);
    }
  }
  // Also with reduced motion.
  const before = picture(friendlyHpBar);
  await wait(300);
  check(picture(friendlyHpBar) !== before, "the health look stands still");
  show("mp", 0, 40);
  await wait(2600);
  check(Math.max(...color(friendlyHpBar, 0.1, 0.9)) < 45 && live(friendlyHpBar), "defeat leaves health in the vial");

  // The page builds pet rows anew, and they get their look without a new scan of the page.
  const pet = { name: "Imp", hp: 5, hp_max: 10, primary_resource: { id: "energy", value: 5, max: 10 } };
  const clip = friendlyPets.closest(".pet-clip");
  renderPetList(friendlyPets, [pet]);
  clip.classList.add("has-pets"); // Phones hide an empty panel.
  const petBars = [...friendlyPets.querySelectorAll(".bar-fill")];
  await until(() => petBars.length === 2 && petBars.every(live), "pet bars miss their look");
  // A full group fits without scrolling, and a status leaves the height alone.
  const imp = { name: "Imp", entity_type: "demon", hp: 5, hp_max: 5, primary_resource: { id: "mp", value: 5, max: 10 } };
  renderPetList(friendlyPets, [imp, imp, imp]);
  const height = friendlyPets.scrollHeight;
  check(friendlyPets.clientHeight === height, "three Imps need scrolling");
  renderPetList(friendlyPets, [imp, { ...imp, statuses: [{ label: "Imp" }, { label: "Stunned" }] }, imp]);
  const second = friendlyPets.children[1].querySelector(".pet-name-line").textContent;
  check(second === "Imp2Stunned" && friendlyPets.scrollHeight === height, "pet number or status: " + second);
  // Totems show their type like any other pet, on the same single line.
  for (const name of ["Mana Tide Totem", "Capacitor Totem", "Spirit Link Totem"]) {
    renderPetList(friendlyPets, [{ ...imp, name, entity_type: "totem" }, imp]);
    const [totem, other] = friendlyPets.querySelectorAll(".pet-name-line");
    check(totem.querySelector(".pet-type")?.textContent === "Totem", name + " misses its type");
    check(totem.offsetHeight === other.offsetHeight, name + " and its type need two lines");
  }
  // A long name gives way to a status, and even a pile of statuses stays on one line.
  const serpent = { ...imp, name: "Emerald Serpent", entity_type: "beast" };
  renderPetList(friendlyPets, [serpent]);
  const single = friendlyPets.scrollHeight;
  for (const labels of [["Stunned"], ["Feared", "Stunned", "Freezing Trap", "Cyclone"]]) {
    renderPetList(friendlyPets, [{ ...serpent, statuses: labels.map(label => ({ label })) }]);
    const line = friendlyPets.querySelector(".pet-name-line"), status = line.querySelector(".pet-type");
    check(friendlyPets.scrollHeight === single, labels + " makes the pet box taller");
    check(line.scrollWidth <= line.clientWidth && line.querySelector("strong").offsetWidth > 20, labels + " pushes the name out");
    check(labels.length > 1 || status.scrollWidth <= status.clientWidth, labels + " is cut short");
  }
  renderPetList(friendlyPets, []);
  clip.classList.remove("has-pets");

  // Without WebGL today's bars come back, with their own colors in the effects and labels.
  const { RED } = barFx.kit, look = String(RED);
  const label = () => getComputedStyle(document.documentElement).getPropertyValue("--rage-red").trim();
  const orange = label(), lose = barLooks.gl.getExtension("WEBGL_lose_context");
  show("mp", 80, 70);
  lose.loseContext();
  await until(() => champion.every(plain), "a lost context hides the plain bars");
  check(String(RED).includes("#cc1111") && label() !== orange, "plain bars keep the colors of the looks");
  // Snapshots go on without a context. Each one gives back the canvases of the rows it replaces.
  clip.classList.add("has-pets");
  const canvases = [], freed = () => canvases.every(canvas => canvas.width === 0);
  for (let turn = 0; turn < 20; turn++) {
    renderPetList(friendlyPets, [pet]);
    check(freed(), "a lost context keeps replaced pet bars");
    const added = [...friendlyPets.querySelectorAll(".bar-look")];
    check(added.length === 4 && added.every(canvas => canvas.width > 0), "pet bars are not ready for their look");
    canvases.push(...added);
  }
  renderPetList(friendlyPets, []);
  check(freed(), "a lost context keeps the bars of the last pet");
  renderPetList(friendlyPets, [pet]);
  const kept = [...friendlyPets.querySelectorAll(".bar-fill")];
  check(kept.length === 2 && kept.every(plain), "a lost context hides the plain pet bars");
  await wait(100);
  check([...champion, ...kept].every(plain), "a look is live without a context");
  lose.restoreContext();
  await until(() => [...champion, ...kept].every(live), "looks did not come back");
  check(freed(), "a restored context revives replaced pet bars");
  renderPetList(friendlyPets, []);
  clip.classList.remove("has-pets");
  check(String(RED) === look && label() === orange, "restored looks miss their colors");
}

// A totem and its owner share HP. Both bars move at one cue, and the log waits for the health to land.
async function testSpiritLink() {
  const real = window.setTimeout;
  const until = async (ready, label) => {
    for (let i = 0; i < 600 && !ready(); i++) await new Promise(resolve => real(resolve, 15));
    check(ready(), label);
  };
  const totem = () => friendlyPets.querySelector(".bar-text")?.textContent;
  const line = () => logDiv.lastElementChild.textContent;
  const settled = () => !logSync.pendingChampions && !spiritLink.playing;
  function final(turn, label) {
    const [pet] = turn.you_pets;
    check(friendlyHpText.textContent === turn.you.hp + " / " + turn.you.hp_max, label + " HP " + friendlyHpText.textContent);
    check(totem() === (pet && pet.hp + " / " + pet.hp_max), label + " totem " + totem());
    check(!document.querySelector(".spirit-link, .link-bar, .link-even"), label + " left something behind");
  }
  const [[initial, gives], [wounded, last]] = fixture.linkTurns;
  function begin() {
    receive("duel_role", "P1", "link");
    receive("duel_snapshot", initial);
    final(initial, "link initial");
  }
  // The log runs ahead to the link, which plays at its own speed.
  window.setTimeout = (run, ms, ...args) => real(run, spiritLink.playing ? ms : ms / 20, ...args);
  try {
    begin();
    for (const [before, turn] of fixture.linkTurns) {
      receive("duel_snapshot", before);
      final(before, "before turn " + turn.turn);
      const { hp, hp_max } = Object.values(turn.log_resources).flat().find(cue => cue.event?.link).event.link;
      receive("duel_snapshot", turn);
      receive("duel_snapshot", turn); // Duplicates must not reveal the result.
      // Also the totem that this turn takes away is still there.
      check(totem() === hp[0] + " / " + hp_max, "the totem is ahead of the log");
      await until(() => line().includes("transfers"), "no transfer line");
      check(!spiritLink.playing || !/transfers \d/.test(line()), "the number is ahead of its health");
      await until(() => /transfers \d/.test(line()), "no number");
      // Green only for HP that the champion gains.
      check(Boolean(logDiv.lastElementChild.querySelector(".log-heal")) === hp[1] < hp[0], "color of the number");
      await until(settled, "the link does not end");
      final(turn, "link of turn " + turn.turn);
    }
    // A link that is skipped or overtaken by the next turn leaves the final numbers.
    for (const turn of [gives, last]) {
      begin();
      receive("duel_snapshot", gives);
      await until(() => line().includes("transfers"), "no second transfer line");
      if (turn === gives) window.dispatchEvent(new Event("pagehide"));
      else {
        receive("duel_snapshot", last);
        check(totem() === wounded.you_pets[0].hp + " / " + wounded.you_pets[0].hp_max, "the next turn begins with the totem at " + totem());
      }
      await until(settled, "the turn does not end");
      final(turn, "cut short at turn " + turn.turn);
    }
  } finally {
    window.setTimeout = real;
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  try {
    testInput();
    testDamageColors();
    testSampleGrid();
    testBarPreparation();
    testPlayback("text");
    testPlayback("buttons");
    await testBarLooks();
    await testSpiritLink();
    start("druid");
    document.title = "PASS - combat input";
  } catch (error) {
    document.title = "FAIL - " + error.message;
    throw error;
  }
});
