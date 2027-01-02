// The pet panels while a turn plays, with the real page and the clock of page_clock.js. After every picture, the rows have
// to say what the revealed words say, no less and no more. ?only=<test> runs one test, ?name=Imp the turns with that in
// their name and ?part=1/3 every third turn.

// No pixel is looked at here. Every effect runs, but the slow part of its picture is left out unless ?draw is given.
if (!new URLSearchParams(location.search).has("draw")) {
  for (const draw of ["drawArrays", "drawElements"]) WebGLRenderingContext.prototype[draw] = () => {};
  const { drawImage } = CanvasRenderingContext2D.prototype;
  CanvasRenderingContext2D.prototype.drawImage = function (from, ...rest) {
    if (!(from instanceof HTMLCanvasElement) || from.getContext("2d")) drawImage.call(this, from, ...rest);
  };
}

const PANELS = {
  you: { clip: "friendlyPetClip", list: "friendlyPets", count: "friendlyPetCount" },
  enemy: { clip: "enemyPetClip", list: "enemyPets", count: "enemyPetCount" },
};
const box = (side, part) => document.getElementById(PANELS[side][part]), rowsOf = side => [...box(side, "list").children];
const RESOURCES = { mp: "mana", rage: "rage", energy: "energy" };

// ---- what a panel should show for these pets, and what it does show ----
function wanted(pets) {
  const counts = {}, total = {};
  for (const { name } of pets) total[name] = (total[name] || 0) + 1;
  return pets.map(({ id, name, hp, hp_max, share = hp / hp_max, primary_resource: power, statuses = [], entity_type }) => {
    counts[name] = (counts[name] || 0) + 1;
    const badges = statuses.filter(({ label }) => label.toLowerCase() !== name.toLowerCase()).sort((a, b) => b.priority - a.priority).map(({ label }) => label);
    return JSON.stringify({
      id, name, number: total[name] > 1 ? String(counts[name]) : "",
      type: [...new Set(badges)].join(", ") || entity_type[0].toUpperCase() + entity_type.slice(1), status: badges.length > 0,
      bars: [["health", `${hp} / ${hp_max}`, share], power?.max > 0 && [RESOURCES[power.id], `${power.value} / ${power.max}`, power.value / power.max]]
        .filter(Boolean).map(([kind, text, share]) => [kind, text, Math.round(share * 1000)]),
    });
  });
}
function shown(side) {
  return rowsOf(side).map(row => {
    const part = name => row.querySelector(name)?.textContent || "", kinds = ["health", ...Object.values(RESOURCES)];
    return JSON.stringify({
      id: row.dataset.petId, name: part("strong"), number: part(".pet-number"), type: part(".pet-type"), status: Boolean(row.querySelector(".pet-status")),
      bars: [...row.querySelectorAll(".pet-hpbar")].map(bar => {
        const fill = bar.querySelector(".bar-fill");
        return [kinds.filter(kind => fill.classList.contains(kind)).join(), bar.querySelector(".bar-text").textContent, Math.round(parseFloat(fill.style.width) * 10)];
      }),
    });
  });
}
function panelAgrees(side, pets, label) {
  const want = wanted(pets), have = shown(side);
  check(want.join() === have.join(), `${label}: the pets of ${side} are\n${have.join("\n") || "none"}\ninstead of\n${want.join("\n") || "none"}`);
  check(box(side, "count").textContent === (pets.length ? `${pets.length} active` : ""), `${label}: ${side} counts ${box(side, "count").textContent}`);
  check(box(side, "clip").classList.contains("has-pets") === pets.length > 0, `${label}: the pet box of ${side} is ${pets.length ? "closed" : "open"}`);
}
const panelsAgree = (snapshot, label) => SIDES.forEach(side => panelAgrees(side, snapshot[side + "_pets"], label));

// ---- the turn, told by its cues alone ----
let batch = null; // The rows of the turn that plays, in the order of the snapshot's log.
function listen() {
  const { play } = playback;
  playback.play = (lines, done) => { batch = lines.map(({ line }) => line); play(lines, done); };
}
// Works out from the snapshot before a turn and the cues of its log what is on the page at every word. `look` compares.
function follow(before, after, label) {
  const first = Math.max(0, before.log_length + 1 - after.log_start), state = {}, rows = batch, counts = { cues: 0, looks: 0 };
  const elements = { you: new Map(), enemy: new Map() };
  for (const side of SIDES) {
    state[side] = { pets: before[side + "_pets"], res: before[side] };
    for (const row of rowsOf(side)) elements[side].set(row.dataset.petId, row);
  }
  // The changes of a row that has been told up to `end`. A link takes its time: the log waits until the health lands.
  const todo = after.log.slice(first).map((_, i) => [
    ...(after.log_pets?.[first + i] || []), ...(after.log_resources?.[first + i] || []),
  ].sort((a, b) => a.end - b.end || (a.op ? 0 : 1) - (b.op ? 0 : 1)));
  let link = null, late = false;
  function tell(cue) {
    const { side, op, id } = cue, mine = state[side];
    if (!op) {
      const { link: moved } = cue.event || {};
      if (moved) link = { side, ...moved, owner: mine.res.hp };
      if (moved) mine.pets = mine.pets.map(pet => (pet.id === moved.id ? { ...pet, hp: moved.hp[1] } : pet));
      mine.res = cue.res;
      return;
    }
    counts.cues++;
    const old = mine.pets.find(pet => pet.id === id);
    check(op === "create" || old, `${label}: ${op} without a pet`);
    if (op === "update") return void (mine.pets = mine.pets.map(pet => (pet === old ? { ...pet, ...cue.changes } : pet)));
    elements[side].delete(id);
    mine.pets = mine.pets.filter(pet => pet !== old).concat(op === "create" ? cue.pet : []).sort((a, b) => (a.id < b.id ? -1 : 1));
  }
  function look() {
    if (batch !== rows) return; // Another turn plays.
    counts.looks++;
    if (!logSync?.pendingChampions) {
      if (!late) SIDES.forEach(side => { state[side] = { pets: after[side + "_pets"], res: after[side] }; });
      late = true;
    }
    const last = rows.findLastIndex(row => row.isConnected), where = () => `${label}, at "${rows[last]?.textContent}"`;
    if (!late) for (let i = 0; i <= last; i++) {
      const whole = i < last || rows[i].matches(".log-reminder, .logLineTurnHeader"), end = whole ? Infinity : Array.from(rows[i].textContent).length;
      while (todo[i]?.length && todo[i][0].end <= end) tell(todo[i].shift());
      if (link && !link.end) Object.assign(link, { row: i, end });
      if (link && (i > link.row || i === link.row && end > link.end)) link.over = true;
    }
    if (!window.spiritLink?.playing) link = null;
    for (const side of SIDES) {
      const { res } = state[side], text = bars(side).hpText.textContent;
      const { pets } = state[side];
      let hp = [res.hp]; // Below zero until the turn is over.
      if (link?.side === side) {
        // First the giver's bar falls, then the taker's rises. Both numbers run along, and only towards their end.
        const one = shown(side).map(JSON.parse).find(({ id }) => id === link.id), [from, to] = link.hp, now = parseInt(one?.bars[0][1], 10), owner = parseInt(text, 10);
        const width = value => Math.round(value / link.hp_max * 1000), left = to < from ? one.bars[0][2] === width(to) : parseFloat(bars(side).hpBar.style.width) < link.owner / res.hp_max * 100 - 0.01;
        const landed = to < from ? parseFloat(bars(side).hpBar.style.width) > link.owner / res.hp_max * 100 + 0.01 : one.bars[0][2] === width(to);
        check(!landed || left, `${where()}: health arrives before it has left`);
        check(!link.over && !late || landed, `${where()}: the number is there before the health`);
        for (const [who, value, [a, b]] of [["pet", now, link.pet || [from, to]], ["owner", owner, link.mine || [link.owner, res.hp]]]) {
          check(value >= Math.min(a, b) && value <= Math.max(a, b), `${where()}: the ${who} has ${value}, not ${a} to ${b}`);
        }
        Object.assign(link, { pet: [now, to], mine: [owner, res.hp] });
        hp = [owner];
        check(one.bars[0][2] === width(from) || one.bars[0][2] === width(to), `${where()}: the bar of the pet is ${one.bars[0][2]}`);
        panelAgrees(side, pets.map(pet => (pet.id === link.id ? { ...pet, hp: now, share: one.bars[0][2] / 1000 } : pet)), where());
      } else
      panelAgrees(side, pets, where());
      check(hp.some(value => text.startsWith(`${value} / ${res.hp_max}`)), `${where()}: ${side} has ${text}, not ${hp}`);
      for (const row of rowsOf(side)) {
        const id = row.dataset.petId, known = elements[side].get(id);
        check(!known || known === row, `${where()}: ${id} got another row`);
        elements[side].set(id, row);
      }
    }
  }
  return { look, state, counts, left: () => todo.flat().length };
}

// Every turn of the fixture, in both seats and from both sides.
function* turns(pick = () => true) {
  const query = new URLSearchParams(location.search), [part, of] = (query.get("part") || "1/1").split("/").map(Number);
  let n = 0;
  for (const [name, orders] of Object.entries(fixture)) for (const [order, seats] of orders.entries()) for (const [seat, list] of seats.entries()) {
    if (pick(name) && name.includes(query.get("name") || "") && n++ % of === part - 1) yield { name, list, label: `${name}, ${order ? "seats swapped, " : ""}seen by ${seat ? "the second" : "the first"}` };
  }
}
function start([before, after], label) {
  begin(before);
  panelsAgree(before, label + ", before");
  receive("duel_snapshot", after);
  const story = follow(before, after, label);
  story.look();
  return story;
}
function ends(after, label, fps) {
  until(settled, label + " does not end", fps);
  for (const later of ["", ", later"]) {
    panelsAgree(after, label + later);
    agrees(after, label + later);
    pass(3000, 10);
  }
  for (const side of SIDES) check(!box(side, "clip").getAttribute("style")?.match(/translate|scale|rotate/), `${label}: the pet box of ${side} stays moved`);
}

async function testTimeline() {
  for (const { name, list, label } of turns()) for (const fps of [3, 5, 30, 60]) {
    await wait(0);
    begin(list[0][0]);
    // One turn follows the other, as in a duel.
    for (const [i, [before, after]] of list.entries()) {
      const what = `${label}, turn ${after.turn}, ${fps} FPS`;
      if (i) receive("duel_snapshot", before);
      panelsAgree(before, what + ", before");
      receive("duel_snapshot", after);
      const { look, left, counts } = follow(before, after, what);
      look();
      until(() => { look(); return !playing(); }, what + " does not end", fps);
      check(!left(), what + ": not every cue was told");
      check(counts.looks > 3, what + " is over at once");
      ends(after, what, fps);
    }
    receive("disconnect");
    pass(500, fps);
    clean(`${label}, ${fps} FPS`);
  }
}

// ---- a turn that doesn't play to its end ----
// What the server sends to somebody who has seen the log up to `seen`, without the cues.
function history(turn, seen) {
  const { match_id, phase, log, log_start, log_length, log_retained_start, log_damage } = turn, skip = Math.max(0, seen + 1 - log_start);
  return { match_id, phase, after: seen, log: log.slice(skip), log_start: log_start + skip, log_length, log_retained_start,
    log_damage: Object.fromEntries(Object.entries(log_damage || {}).filter(([i]) => i >= skip).map(([i, ranges]) => [i - skip, ranges])) };
}
const BROKEN = ["Dragon Roar meets a new Boar", "an Imp comes and falls", "one of three Imps falls", "a Boar for a Frostsaber", "a Ghoul transforms", "the totem links and goes"];
async function testInterrupted() {
  const elsewhere = Object.values(fixture["Dragon Roar over three Imps"][0])[0];
  for (const { list, label } of turns(name => BROKEN.includes(name))) for (const fps of [3, 60]) {
    const [[before, after], following] = list, cues = Object.values(after.log_pets).flat().length;
    const seen = ({ counts }) => counts.cues, moments = {
      "before the first change": () => true, "at the first change": story => seen(story) > 0,
      "between two changes": story => seen(story) >= Math.ceil(cues / 2), "at the last change": story => seen(story) >= cues,
      "after the last word": () => !playing(),
    };
    if (/link/.test(label)) moments["during the transfer"] = () => spiritLink.playing;
    for (const [moment, reached] of Object.entries(moments)) {
      const run = async (cut, act) => {
        await wait(0);
        const what = `${label}, ${fps} FPS, ${cut} ${moment}`, story = start(list[0], what);
        until(() => { story.look(); return reached(story); }, what + ": never comes", fps);
        act(what, story);
      };
      // The same snapshot again, and one with newer final values: nothing moves before the log is over.
      await run("the same again", (what, { look }) => {
        const shownPets = SIDES.map(shown).join();
        const newer = structuredClone(after);
        for (const side of SIDES) for (const pet of newer[side + "_pets"]) pet.hp = Math.max(1, pet.hp - 1);
        receive("duel_snapshot", after);
        if (playing()) check(SIDES.map(shown).join() === shownPets, what + ": the pets jump");
        look();
        receive("duel_snapshot", newer);
        if (playing()) {
          check(SIDES.map(shown).join() === shownPets, what + ": the pets jump to newer values");
          until(() => !playing() || (look(), false), what + ": no end", fps);
        }
        ends(newer, what, fps);
      });
      await run("the next turn", what => {
        receive("duel_snapshot", following[1]);
        // The turn before is complete at once, and the new one begins with it.
        const story = follow(after, following[1], what);
        story.look();
        until(() => { story.look(); return !playing(); }, what + ": no end", fps);
        ends(following[1], what, fps);
      });
      await run("a hidden tab", what => {
        hide(true);
        panelsAgree(after, what);
        pass(300, fps);
        hide(false);
        ends(after, what, fps);
      });
      await run("a closed duel", what => {
        receive("disconnect");
        // The last values stay to be read, without the ids that another duel can use again.
        const nameless = pets => pets.map(pet => ({ ...pet, id: undefined })), still = { you_pets: nameless(after.you_pets), enemy_pets: nameless(after.enemy_pets) };
        panelsAgree(still, what);
        pass(4000, fps);
        panelsAgree(still, what + ", later");
        clean(what);
      });
      // Another duel uses the same ids for other pets.
      await run("another duel", what => {
        const stale = SIDES.flatMap(rowsOf), [there] = elsewhere;
        begin(there[0]);
        panelsAgree(there[0], what);
        check(!SIDES.flatMap(rowsOf).some(row => stale.includes(row)), what + ": keeps a row of the last duel");
        ends(there[0], what, fps);
        receive("duel_snapshot", there[1]);
        const story = follow(...there, what + ", then its turn");
        until(() => { story.look(); return !playing(); }, what + ": the new duel does not end", fps);
      });
      // A stale snapshot of this duel, and history that arrives now: neither touches the pets.
      await run("old news", (what, { look }) => {
        receive("duel_log_sync_response", history(before, 0));
        receive("duel_log_sync_response", history(after, 0));
        look();
        until(() => { look(); return !playing(); }, what + ": no end", fps);
        ends(after, what, fps);
      });
    }
  }
}

// ---- the first load, a gap in the log and a snapshot without cues ----
async function testRecovery() {
  for (const { list: [[before, after]], label } of turns(name => BROKEN.includes(name))) {
    await wait(0);
    let changes = 0;
    const effects = window.renderBarEffects;
    window.renderBarEffects = (bars, values, phase) => { if (phase === "cue") changes++; effects(bars, values, phase); };
    begin(after);
    check(!playing(), label + ": the first snapshot plays");
    panelsAgree(after, label + ", first load");
    // The page has seen none of the log. The snapshot has only its end, and the rest comes on its own.
    const late = { ...structuredClone(after), match_id: before.match_id }, cut = after.log_length - 2;
    begin(before);
    Object.assign(late, history(after, cut), { log_pets: { 0: after.log_pets[Object.keys(after.log_pets)[0]] } });
    receive("duel_snapshot", late);
    panelsAgree(after, label + ", with a gap");
    pass(500);
    receive("duel_log_sync_response", history(after, before.log_length));
    panelsAgree(after, label + ", recovered");
    check(!playing(), label + ": the history plays");
    pass(5000, 10);
    panelsAgree(after, label + ", long after");
    check(!changes, label + ": an old change plays");
    window.renderBarEffects = effects;
    // An older server sends no pet cues: the pets stay as they were until the log is over.
    const plain = { ...structuredClone(after), log_pets: undefined };
    begin(before);
    receive("duel_snapshot", plain);
    until(() => {
      if (!playing()) return true;
      const linked = /link/.test(label);
      if (!linked) panelsAgree(before, label + ", without cues");
      return false;
    }, label + ": no end without cues");
    ends(after, label + ", without cues");
    clean(label);
  }
}

// ---- a cue for a pet that isn't there ----
async function testUnknownPet() {
  for (const { list: [[before, after]], label } of turns(name => name === "one of three Imps falls")) {
    await wait(0);
    warnings.length = 0;
    const wrong = structuredClone(after), all = Object.values(wrong.log_pets).flat();
    for (const cue of all) cue.id = "somebody_else";
    begin(before);
    receive("duel_snapshot", wrong);
    until(() => { if (playing()) panelsAgree(before, label + ", unknown pet"); return !playing(); }, label + ": no end");
    ends(after, label + ", unknown pet");
    check(warnings.length === all.length && warnings.every(text => text.includes("somebody_else")), label + ": " + (warnings[0] || "no warning"));
    warnings.length = 0;
  }
}

// ---- every drawing is optional ----
async function testWithoutEffects() {
  const optional = ["barFx", "barLooks", "renderBarEffects", "spiritLink", "fxStage", "championStatus", "mindgames", "apocalypse", "plagueMarks", "iceBlock",
    "cyclone", "wildfire", "venom", "stealth", "dragonRoar", "petSummons", "shadowmourne"].filter(name => window[name]);
  const names = [...BROKEN, "Mindgames heals a Shadowfiend", "a Boar takes the hit", "Venom Flask over Imps", "diseases on a Boar"];
  for (const gone of [...optional.map(name => [name]), optional]) {
    const saved = Object.fromEntries(gone.map(name => [name, window[name]]));
    receive("disconnect");
    pass(3000, 10);
    for (const name of gone) window[name] = undefined;
    for (const { list: [[before, after]], label } of turns(name => names.includes(name))) {
      await wait(0);
      const what = `${label}, without ${gone}`;
      begin(before);
      receive("duel_snapshot", after);
      const story = follow(before, after, what);
      until(() => { story.look(); return !playing(); }, what + ": no end", 10);
      check(!story.left(), what + ": not every cue was told");
      panelsAgree(after, what);
      pass(1000, 10);
      panelsAgree(after, what + ", later");
    }
    Object.assign(window, saved);
  }
}

// ---- one change is one effect, and nothing else plays ----
async function testOnce() {
  // A hit on one Imp must not run the other Imps through the bar renderer.
  const pets = ["a", "b", "c"].map(id => ({
    id, name: "Imp", entity_type: "demon", hp: 5, hp_max: 5, primary_resource: { id: "mp", value: 3, max: 5 },
  }));
  renderPets({ you_pets: pets });
  const kept = rowsOf("you"), render = window.renderBarEffects, touched = [];
  window.renderBarEffects = (bars, values, phase) => {
    touched.push(bars.hpContainer.closest(".pet-row"));
    render(bars, values, phase);
  };
  try {
    const changes = { hp: 0 };
    renderPetCue({ side: "you", id: "b", op: "update", changes, event: { kind: "damage", by: "fire" } });
    panelAgrees("you", [pets[0], { ...pets[1], ...changes }, pets[2]], "fallen Imp");
    check(touched.length === 1 && touched[0] === kept[1], "a hit refreshed unrelated bars");
    renderPetCue({ side: "you", id: "b", op: "remove" });
    panelAgrees("you", [pets[0], pets[2]], "renumbered Imps");
    check(rowsOf("you")[1] === kept[2] && !kept[1].isConnected, "wrong Imp removed");
  } finally {
    window.renderBarEffects = render;
    renderPets({});
  }
  for (const { list, label } of turns()) for (const [before, after] of list.slice(0, 1)) {
    await wait(0);
    const effects = window.renderBarEffects, played = [], mine = new Set();
    window.renderBarEffects = (bars, values, phase) => {
      const row = bars.hpContainer?.closest(".pet-row");
      if (row && phase === "cue" && values.event) played.push(`${row.dataset.petId} ${values.event.kind} ${values.event.source}`);
      effects(bars, values, phase);
    };
    begin(before);
    receive("duel_snapshot", after);
    until(() => !playing(), label + ": no end", 10);
    window.renderBarEffects = effects;
    const told = Object.values(after.log_pets || {}).flat().filter(({ event }) => event).map(({ id, event }) => `${id} ${event.kind} ${event.source}`);
    for (const { event } of Object.values(after.log_resources || {}).flat()) if (event?.link) told.push(`${event.link.id} ${event.link.hp[1] < event.link.hp[0] ? "damage" : event.kind} ${event.link.hp[1] < event.link.hp[0] ? undefined : event.source}`);
    check(played.sort().join() === told.sort().join(), `${label}: plays ${played.join(", ") || "nothing"} instead of ${told.join(", ") || "nothing"}`);
    pass(3000, 10);
  }
}

// ---- how a pet arrives ----
async function testEntrances() {
  if (!drawn) return;
  const seen = new Set(), { arrive } = petSummons;
  let came = [];
  petSummons.arrive = one => { const hold = arrive(one); came.push({ name: one.name, hold }); return hold; };
  try {
    for (const { list, label } of turns()) {
      await wait(0);
      begin(list[0][0]);
      for (const [before, after] of list) {
        if (before !== list[0][0]) receive("duel_snapshot", before);
        check(!came.length, label + ": a pet arrives without a cue");
        receive("duel_snapshot", after);
        until(() => !playing(), label + ": no end", 30);
        const told = Object.values(after.log_pets || {}).flat().filter(({ op }) => op === "create").map(({ pet }) => pet.name);
        check(came.map(({ name }) => name).join() === told.join(), `${label}: ${came.map(({ name }) => name)} arrive instead of ${told}`);
        for (const { name, hold } of came) if (petSummons.has(name)) { seen.add(name); check(hold >= 600 && hold <= 1300, `${label}: ${name} holds the log for ${hold} ms`); }
        came = [];
        pass(3000, 30);
        check(!document.querySelector(".pet-summoning, .fx-stage") || fxStage.playing, label + ": an entrance does not end");
        for (const el of document.querySelectorAll(".pet-clip, .pet-clip *")) {
          check(!el.style.translate && !el.style.rotate && !el.style.scale && !el.style.opacity && !el.style.clipPath && !el.style.marginBottom, label + ": a pet stays moved");
        }
      }
    }
    const query = new URLSearchParams(location.search);
    if (!query.has("name") && !query.has("part")) check(seen.size === 10, `only ${[...seen].join(", ")} arrived`);
  } finally { petSummons.arrive = arrive; }
}

// ---- the panel around the rows ----
async function testPanel() {
  for (const input of ["buttons", "text"]) {
    inputMode(input);
    await panelKeepsItsPlace(input);
  }
}
async function panelKeepsItsPlace(input) {
  const wide = document.documentElement, phone = matchMedia("(max-width: 600px)").matches;
  for (const { list: [[before, after]], label: turn } of turns(name => ["one of three Imps falls", "a Boar for a Frostsaber", "a Ghoul transforms", "Dragon Roar over three Imps"].includes(name))) {
    const label = `${turn}, ${input}`;
    await wait(0);
    begin(before);
    const side = SIDES.find(one => before[one + "_pets"].length), scroller = box(side, "list").closest(".pet-panel-scroll") || box(side, "list"), rows = rowsOf(side);
    // On a computer the panel is too low and the reader has scrolled. On a phone they have opened the tooltip of the last pet.
    if (!phone) scroller.style.maxHeight = "40px";
    scroller.scrollTop = 25;
    const kept = scroller.scrollTop, last = rows.at(-1), name = last.querySelector("strong").textContent;
    check(phone || kept > 0 || rows.length === 1, label + ": the panel does not scroll");
    if (phone) {
      // A log that follows its new lines would close the tooltip.
      for (let i = 0; i < 40; i++) receive("duel_system", "line " + i);
      logDiv.scrollTop = 0;
      await layout();
      last.querySelector("strong").click();
      check(document.querySelector(".tip-visible"), label + ": no tooltip");
    }
    receive("duel_snapshot", after);
    // Moving the page has always closed a tooltip, also when only the browser does it for a box that got lower.
    let scrolled = false;
    const moved = ({ target }) => { scrolled ||= target === document; };
    document.addEventListener("scroll", moved, true);
    const removed = () => !last.isConnected || last.querySelector("strong").textContent !== name;
    for (; playing();) {
      frame(10);
      await wait(0);
      check(wide.scrollWidth <= innerWidth, `${label}: the page is ${wide.scrollWidth} wide`);
      const tip = document.querySelector(".tip-visible");
      if (phone && removed()) check(!tip, label + ": the tooltip outlives its pet");
      else if (phone && !(scrolled && !tip)) {
        check(tip, label + ": the tooltip closes without a reason");
        // The page places it again on a resize. If that moves it, it wasn't at its pet any more. While a roar shakes the box it stays.
        const { top } = tip.getBoundingClientRect();
        if (!box(side, "clip").style.translate) window.dispatchEvent(new Event("resize"));
        check(Math.abs(tip.getBoundingClientRect().top - top) < 1, label + ": the tooltip leaves its pet");
      }
      // A row that goes above the reader takes its height along. Nothing else moves what they see.
      if (rows.every(row => row.isConnected)) check(scroller.scrollTop === kept, `${label}: the panel scrolls to ${scroller.scrollTop}`);
    }
    document.removeEventListener("scroll", moved, true);
    scroller.style.maxHeight = "";
    document.body.click();
    ends(after, label);
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  try {
    await wait(300);
    check(!document.hidden, "keep this tab in front");
    takeTheClock();
    listen();
    if (rowsOf("you").length + rowsOf("enemy").length) throw Error("the page begins with pets");
    const only = new URLSearchParams(location.search).get("only");
    for (const [name, test] of Object.entries({ testTimeline, testInterrupted, testRecovery, testUnknownPet, testWithoutEffects, testOnce, testEntrances, testPanel })) if (!only || only === name) await test();
    document.title = "PASS - pet playback" + (drawn ? "" : " (without WebGL)");
  } catch (error) {
    document.title = "FAIL - " + error.message;
    throw error;
  }
});
