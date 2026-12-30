// The class effects over the champion boxes, with the real page and the clock of page_clock.js.

// ---- Apocalypse: the Runic Power arrives with its streams, and never brings old numbers along ----------------
// What a bar may show in this turn, in this order.
const cues = (turn, side) => Object.keys(turn.log_resources).sort((a, b) => a - b).flatMap(index => turn.log_resources[index])
  .filter(cue => cue.side === side);
function course(before, after, side, read) {
  return [before[side], ...cues(after, side).map(cue => cue.res), after[side]].map(read).filter((value, i, all) => value !== all[i - 1]);
}
function watchCourse(before, after, label) {
  const lines = SIDES.flatMap(side => {
    const { id } = after[side + "_resource"], b = bars(side);
    return [["HP", res => res.hp, b.hpText], [id, res => res[id], b.primaryText]].map(([what, read, text]) => (
      { side, what, text, list: course(before, after, side, read), at: 0, seen: [] }));
  });
  const look = () => lines.forEach(line => {
    const now = Number(number(line.text)), at = line.list.indexOf(now, line.at);
    check(at >= 0, `${label}: ${line.what} of ${line.side} goes back to ${now} after ${line.list[line.at]}`);
    if (at !== line.at) line.seen.push({ value: now, when: clock.now });
    line.at = at;
  });
  return { look, line: (side, what) => lines.find(line => line.side === side && line.what === what) };
}
function testApocalypse() {
  const other_duel = fixture.roar["no pet"];
  for (const [name, seats] of Object.entries(fixture.apocalypse)) for (const [seat, [before, after, next]] of seats.entries()) {
    const knight = SIDES[seat], hits = cues(after, other(knight)).filter(cue => cue.event);
    const start = (fps, label) => {
      begin(before);
      agrees(before, label + " before");
      const watched = watchCourse(before, after, label);
      receive("duel_snapshot", after);
      return watched;
    };
    for (const fps of [3, 4, 5, 10, 30, 60]) {
      const label = `${name}, seat ${seat + 1}, ${fps} FPS`, { look, line } = start(fps, label);
      until(settled, label + " does not end", fps, look);
      agrees(after, label);
      pass(4000, fps);
      agrees(after, label + " later");
      if (name === "an ordinary duel") check(bars(knight).hpText.textContent === "105 / 110", `${label}: the Death Knight has ${bars(knight).hpText.textContent}`);
      clean(label);
      if (!drawn || fps < 10) continue;
      // Every stream brings its own part, a moment after its hit. A hit that a shield takes completely has no stream.
      const gains = line(knight, "runic_power").seen, blows = line(other(knight), "HP").seen;
      check(gains.length === line(knight, "runic_power").list.length - 1, `${label}: only ${gains.map(gain => gain.value)} Runic Power is shown`);
      if (fps < 30) continue;
      for (const hit of hits) {
        const { runic_power: power } = cues(after, knight).find(cue => cue.end === hit.end && !cue.event).res;
        const late = gains.find(({ value }) => value === power).when - blows.find(({ value }) => value === hit.res.hp).when;
        check(late > 300 && late < 460, `${label}: the Runic Power is ${late} ms behind its hit`);
      }
    }
    // The turn is cut short: at its first burst, at its last, and once the log is over but a stream is still on its way.
    const enough = n => () => Number(number(bars(other(knight)).hpText)) <= hits.at(n).res.hp;
    const moments = { "the first burst": enough(1), "the last burst": enough(-1), "the end of the log": () => !playing() };
    const cuts = {
      "the next turn": label => {
        const { look } = watchCourse(after, next, label);
        receive("duel_snapshot", next);
        look();
        return [next, look];
      },
      "a hidden tab": label => {
        hide(true);
        agrees(after, label + ", hidden");
        pass(500, 4);
        hide(false);
        return [after];
      },
      "another duel": label => { begin(other_duel[seat][0]); agrees(other_duel[seat][0], label + ", at once"); return [other_duel[seat][0]]; },
      "a closed duel": label => { receive("disconnect"); agrees(after, label + ", at once"); return [after]; },
    };
    for (const fps of [3, 60]) for (const [moment, reached] of Object.entries(moments)) for (const [cut, act] of Object.entries(cuts)) {
      const label = `${name}, seat ${seat + 1}, ${fps} FPS, ${cut} at ${moment}`, { look } = start(fps, label);
      until(reached, label + " does not come", fps, look);
      const [final, check_next] = act(label);
      if (logSync) until(settled, label + " does not end", fps, check_next);
      pass(4000, fps);
      agrees(final, label);
      clean(label);
    }
  }
}

// ---- what the canvas shows ------------------------------------------------------------------------------------
const stageOf = () => document.querySelector(".fx-stage");
// How much of a champion's health bar the canvas covers, from 0 to 1. Only right after a frame.
function covered(side) {
  const stage = stageOf();
  if (!stage) return 0;
  const s = stage.getBoundingClientRect(), b = bars(side).hpContainer.getBoundingClientRect(), k = stage.width / s.width;
  const copy = Object.assign(document.createElement("canvas"), { width: 50, height: 1 }), pen = copy.getContext("2d");
  pen.drawImage(stage, (b.left - s.left + 2) * k, (b.top - s.top + b.height * 0.3) * k, (b.width - 4) * k, b.height * 0.4 * k, 0, 0, 50, 1);
  const { data } = pen.getImageData(0, 0, 50, 1);
  return data.filter((v, i) => i % 4 === 3 && v > 90).length / 50;
}
// Turns a card with its own button. The browser turns it in real time, and the page goes on drawing meanwhile.
async function turn(side, face) {
  const inner = cardOf(side).querySelector(".card-inner");
  cardOf(side).querySelector(`[data-flip-to="${face}"]`).click();
  for (let i = 0; i < 300 && inner.classList.contains("is-animating"); i++) { frame(120); await wait(8); }
  check(inner.classList.contains("flipped") === (face === "back") && !inner.classList.contains("is-animating"), "a card does not turn");
}

// ---- Mindgames: the bar is inside out for as long as the champion is Mindgamed, whichever side of the card is up -----
async function testMindgames() {
  if (!drawn) return;
  for (const [name, seats] of Object.entries(fixture.mindgames)) for (const [seat, [before, after, next]] of seats.entries()) {
    const target = other(SIDES[seat]), label = `Mindgames, ${name}, seat ${seat + 1}`, bar = bars(target).hpContainer;
    const cast = () => until(() => status(target) === "Mindgamed", label + ": no status");
    const over = async why => {
      until(settled, `${label}, ${why}: does not end`);
      pass(1500);
      agrees(after, `${label}, ${why}`);
      check(!mindgames.turned(bar) && !covered(target), `${label}, ${why}: comes back`);
      clean(`${label}, ${why}`);
    };
    // Cast on the front, it folds over from one end. Turned over and back, it is simply there.
    begin(before);
    receive("duel_snapshot", after);
    cast();
    frame();
    check(covered(target) < 0.1, `${label}: the bar is turned before the strands have reached it`);
    pass(1300);
    check(covered(target) > 0.95, `${label}: the bar is not inside out`);
    await over("on the front");

    // Cast on the back.
    begin(before);
    await turn(target, "back");
    receive("duel_snapshot", after);
    cast();
    pass(300);
    check(!covered(target), `${label}: drawn on the back`);
    await turn(target, "front");
    let first = 0;
    for (let i = 0; i < 12 && !first; i++) { frame(); first = covered(target); }
    check(playing() && status(target) === "Mindgamed", `${label}: the turn is over too soon for this check`);
    check(first > 0.95, `${label}: turned to the front, the bar is ${first ? "folding again" : "not inside out"}`);
    const [copy] = [...document.querySelectorAll(".fx-numbers .bar-text")].filter(el => el.textContent === bars(target).hpText.textContent);
    check(/scale\(1(\.0+)?, ?1(\.0+)?\)/.test(copy?.style.transform), `${label}: the number turns again`);
    // Over and back once more in the same turn, and then it folds back by itself.
    await turn(target, "back");
    await turn(target, "front");
    pass(100);
    check(!playing() || covered(target) > 0.95, `${label}: gone after another turn of the card`);
    until(() => !playing(), label + " does not end");
    let folding = false;
    for (let i = 0; i < 60; i++) { frame(); const now = covered(target); folding ||= now > 0.05 && now < 0.9; }
    check(folding, `${label}: it does not fold back`);
    await over("cast on the back");

    // It ends while nobody has seen it: with the turn, with the next turn, in a hidden tab, with the duel.
    for (const [why, end] of Object.entries({
      "the turn is over": () => until(settled, label + " does not end"),
      "the next turn is there": () => { receive("duel_snapshot", next); until(settled, label + " does not end"); },
      "the tab was hidden": () => { hide(true); pass(300); hide(false); },
      "the duel is closed": () => receive("disconnect"),
      "another duel begins": () => begin(before),
    })) {
      begin(before);
      await turn(target, "back");
      receive("duel_snapshot", after);
      cast();
      pass(200);
      end();
      await turn(target, "front");
      pass(700);
      check(!mindgames.turned(bar) && !covered(target), `${label}: comes back though ${why}`);
      clean(`${label}, ${why}`);
    }
    // The same with the tab hidden on the front.
    begin(before);
    receive("duel_snapshot", after);
    cast();
    pass(900);
    hide(true);
    pass(300);
    hide(false);
    await over("in a hidden tab");
  }
}

// Notes every call of these functions, with the moment and what they were given. The answer takes the notes away again.
function note(owner, ...names) {
  const real = Object.fromEntries(names.map(name => [name, owner[name]])), calls = [];
  for (const name of names) owner[name] = (...args) => { calls.push({ name, args, when: clock.now }); return real[name](...args); };
  return [calls, () => Object.assign(owner, real)];
}

// ---- Mindgames: the damage comes from the champion who dealt it, and what a pet gets crosses no champion's bar ------
function testOrigin() {
  for (const [name, seats] of Object.entries(fixture.origin)) for (const [seat, [before, after]] of seats.entries()) {
    // The Priest sits in the first seat. Only what the other champion did to them goes from bar to bar.
    const priest = SIDES[seat], foe = other(priest), label = `Origin, ${name}, seat ${seat + 1}`, flips = window.mindgames && name !== "a healed pet" ? 1 : 0;
    const mended = cues(after, foe).filter(({ event }) => event?.kind === "healing");
    check(mended.length === (name === "Vial of Shadows" ? 1 : 0) && mended.every(({ event }) => event.self_hit), label + ": the server's cues");
    for (const back of drawn ? [false, true] : [false]) {
      if (back) for (const side of SIDES) cardOf(side).querySelector(".card-inner").classList.add("flipped");
      begin(before);
      const [calls, done] = note(window.mindgames || {}, "flip", "twist"), [bar, over] = note(barFx, "play");
      receive("duel_snapshot", after);
      const { look } = watchCourse(before, after, label);
      until(settled, label + " does not end", 30, look);
      done();
      over();
      check(calls.length === flips, `${label}: ${calls.map(call => call.name).join(", ") || "nothing"} plays`);
      for (const { name: what, args: [run] } of calls) {
        check(what === "flip" && run.bar === bars(foe).hpContainer && run.to === bars(priest).hpContainer, `${label}: it goes the wrong way`);
        check(run.amount > 0 && run.card === cardOf(foe) && run.toCard === cardOf(priest), `${label}: ${run.amount} is on its way`);
      }
      const own = bar.filter(({ args: [el, id] }) => el === bars(foe).hpContainer && id === "mindmend");
      check(own.length === mended.length, `${label}: the health of the one who hit themselves glows ${own.length} times`);
      pass(2500, 30);
      agrees(after, label);
      if (back) for (const side of SIDES) cardOf(side).querySelector(".card-inner").classList.remove("flipped");
      receive("disconnect");
      pass(500, 30);
      clean(label);
    }
  }
}

// ---- Dragon Roar: it shakes whom it hits, at their own number ------------------------------------------------
async function testDragonRoar() {
  if (!drawn) return;
  for (const [name, seats] of Object.entries(fixture.roar)) for (const [seat, turns] of seats.entries()) for (let i = 1; i < turns.length; i++) {
    const [before, after] = turns.slice(i - 1), target = other(SIDES[seat]), label = `Dragon Roar, ${name}, turn ${after.turn}, seat ${seat + 1}`;
    const clip = target === "you" ? friendlyPetClip : enemyPetClip, inner = cardOf(target).querySelector(".card-inner"), mine = cardOf(other(target)).querySelector(".card-inner");
    // The log says who is hit: the champion on the line of the cast, each pet on its own.
    const first = before.log_length + 1 - after.log_start, cast = after.log.findIndex((line, at) => at >= first && line.includes(" to cast Dragon Roar"));
    const bitten = Object.entries(after.log_pets || {}).flatMap(([at, all]) => all.filter(({ side, event }) => side === target && event?.source === "dragon_roar").map(cue => ({ ...cue, line: after.log[at] })));
    const hit = cast >= 0 && Boolean(after.log_damage?.[cast]);
    check(bitten.length === after.log.slice(Math.max(first, 0)).filter(line => /^Dragon Roar hits /.test(line)).length, label + ": a pet's hit without its cue");
    const last = () => [...document.querySelectorAll(".log-playing")].at(-1)?.textContent || "", said = line => last() === line.slice(0, last().length) && Array.from(last()).length;
    const roar = () => {
      const seen = { card: 0, pets: 0, mine: 0 }, moving = {}, [calls, done] = note(dragonRoar, "breathe", "roar", "maul", "loose");
      let bite = null, landed = false;
      receive("duel_snapshot", after);
      const look = () => {
        // A pet's box stands still until the number of the first one that is hit.
        landed ||= Boolean(bitten[0] && said(bitten[0].line) >= bitten[0].end);
        for (const [who, el] of [["card", inner], ["pets", clip], ["mine", mine]]) {
          if (el.style.translate && !moving[who]) seen[who]++;
          moving[who] = Boolean(el.style.translate);
        }
        if (!moving.pets) return;
        check(landed, `${label}: the pets are hit at "${last()}"`);
        check(clip.querySelector(".pet-row"), `${label}: an empty panel moves`);
        // The first moment: whoever is hit is there and has lost the health.
        bite ??= [...clip.querySelectorAll(".pet-row")].find(row => row.dataset.petId === bitten[0].id)?.querySelector(".bar-text").textContent || "nobody";
      };
      look();
      until(settled, label + " does not end", 25, look);
      done();
      pass(2500, 25);
      agrees(after, label);
      clean(label);
      const played = calls.map(call => call.name).join(" ");
      check(played === (cast < 0 ? "" : ["breathe", hit ? "roar" : "loose", bitten.length ? "maul" : ""].join(" ").trim()), `${label}: plays ${played || "nothing"}`);
      if (seen.pets) check(bite === `${bitten[0].changes.hp} / ${/\d+$/.exec(bite)}`, `${label}: the pet that is hit has ${bite}`);
      return seen;
    };
    begin(before);
    const seen = roar(), once = cast >= 0 ? 1 : 0;
    check(seen.card === (hit ? 1 : 0), `${label}: the champion ${hit ? "is not hit once" : "moves without a hit"}`);
    check(seen.pets === (bitten.length ? 1 : 0), `${label}: the pet box moves ${seen.pets} times`);
    check(seen.mine === once, `${label}: the Warrior roars ${seen.mine} times`);
    // One of the two boxes is out of sight. The other still gets its wave.
    if (name !== "an old pet") continue;
    const home = scrollY;
    for (const [what, away, still] of [["the pets", clip, "card"], ["the champion", cardOf(target), "pets"]]) {
      begin(before);
      const rect = away.getBoundingClientRect(), stays = (still === "card" ? cardOf(target) : clip).getBoundingClientRect();
      for (const by of [rect.bottom + 4, rect.top - innerHeight - 4]) {
        if (stays.bottom - by <= 20 || stays.top - by >= innerHeight - 20) continue;
        scrollTo(0, home + by);
        const now = away.getBoundingClientRect();
        if (now.bottom < 0 || now.top > innerHeight) { check(roar()[still] === 1, `${label}: ${still} gets no wave while ${what} are out of sight`); break; }
      }
      scrollTo(0, home);
    }
  }
  // The panel empties while the wave runs over it.
  const [[before, after]] = fixture.roar["an old pet"];
  begin(before);
  receive("duel_snapshot", after);
  until(() => enemyPetClip.style.translate, "no wave over the pets");
  settlePets({ you_pets: [], enemy_pets: [] }, "boundary");
  pass(100);
  check(!enemyPetClip.style.translate, "an empty pet panel goes on moving");
  playback.finish();
  pass(2500);
  agrees(after, "an emptied pet panel");
  clean("an emptied pet panel");
}

// ---- effects that last: the canvas follows the boxes, and the numbers stay in the page's text -----------------
const watched = new Map(); // what each observer looks at
for (const [name, act] of Object.entries({ observe: (set, el) => set.add(el), unobserve: (set, el) => set.delete(el), disconnect: set => set.clear() })) {
  const real = ResizeObserver.prototype[name];
  ResizeObserver.prototype[name] = function (...args) {
    if (!watched.has(this)) watched.set(this, new Set());
    act(watched.get(this), args[0]);
    return real.apply(this, args);
  };
}
const place = () => {
  const stage = stageOf(), r = stage.getBoundingClientRect();
  return [r.left + scrollX, r.top + scrollY, r.width, r.height, stage.width, stage.height].map(Math.round).join(" ");
};
function fits(label) {
  frame();
  const now = place(), centre = el => { const r = el.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; };
  const reals = [...document.querySelectorAll(".fx-lifted > .bar-text")], copies = [...document.querySelectorAll(".fx-numbers .bar-text")];
  check(reals.length === copies.length, `${label}: ${copies.length} copies of ${reals.length} numbers`);
  for (const copy of copies) {
    const [x, y] = centre(copy), off = Math.min(...reals.filter(el => el.textContent === copy.textContent).map(el => { const [a, b] = centre(el); return Math.hypot(a - x, b - y); }));
    check(off < 3, `${label}: a number is ${off.toFixed(1)} pixels off`);
  }
  window.dispatchEvent(new Event("resize"));
  frame();
  check(place() === now, `${label}: the canvas is at ${now}, not at ${place()}`);
}
function readable(label) {
  for (const side of SIDES) for (const text of [bars(side).hpText, bars(side).primaryText]) {
    // innerText leaves out what is hidden from everybody, and with it from a screen reader.
    check(text.parentElement.innerText.trim() === text.textContent, `${label}: a screen reader finds no ${text.id}`);
    check(!text.closest("[aria-hidden]"), `${label}: ${text.id} is kept from screen readers`);
    const lifted = text.parentElement.classList.contains("fx-lifted");
    check(getComputedStyle(text).opacity === (lifted ? "0" : "1"), `${label}: ${text.id} shows ${lifted ? "twice" : "not at all"}`);
  }
  check([...document.querySelectorAll(".fx-numbers, .fx-stage")].every(el => el.getAttribute("aria-hidden") === "true"), label + ": a copy is read out too");
}
async function testLastingEffects() {
  if (!drawn) return;
  const pets = fixture.roar["an old pet"][0][0].enemy_pets, more = fixture.roar["a third Imp"][0][0].enemy_pets, bare = { you_pets: [], enemy_pets: [] };
  const all = Object.entries(fixture.lasting).flatMap(([name, seats]) => seats.map(([snapshot, after], seat) => [`${name}, seat ${seat + 1}`, snapshot, after]));
  // Two at once, one on each box.
  const [, ice] = all.find(([name]) => name === "Ice Block, seat 1"), [, fire] = all.find(([name]) => name === "Wildfire Burn, seat 2");
  all.push(["Ice Block and Wildfire Burn", { ...ice, enemy_effect_panel: fire.enemy_effect_panel, enemy_effects: fire.enemy_effects }]);
  for (const [label, snapshot, after] of all) {
    receive("duel_role", "P1", "empty");
    renderPets({});
    readable(label + ", before");
    begin({ ...snapshot, ...bare });
    await layout();
    pass(2600, 25);
    check(stageOf(), label + " is not there");
    fits(label);
    readable(label);
    // Pets come, more of them, and go.
    for (const [what, change] of [["a pet", { enemy_pets: pets }], ["pets on both sides", { you_pets: pets, enemy_pets: more }], ["no pets", {}]]) {
      receive("duel_snapshot", { ...snapshot, ...bare, ...change });
      fits(`${label}, ${what}`);
      await layout();
      fits(`${label}, ${what}, later`);
    }
    // Something else moves the boxes: a longer name, or a line over them.
    for (const [what, el] of [["a longer name", friendlyWeapon], ["a line above", document.querySelector(".subtitle")]]) {
      const old = el.innerHTML;
      el.innerHTML += "<br>one<br>two<br>three";
      await layout();
      fits(`${label}, ${what}`);
      el.innerHTML = old;
      await layout();
      fits(`${label}, ${what} is gone`);
    }
    // Standing still costs no new canvas.
    const stage = stageOf(), { set, get } = Object.getOwnPropertyDescriptor(HTMLCanvasElement.prototype, "width");
    let made = 0;
    Object.defineProperty(stage, "width", { configurable: true, get, set(v) { made++; set.call(this, v); } });
    pass(500);
    delete stage.width;
    check(!made, `${label}: ${made} new canvases while nothing moves`);
    // Its card turns over and back, and it scrolls out of sight and back.
    for (const side of SIDES) await turn(side, "back");
    pass(200, 30);
    readable(label + ", turned over");
    for (const side of SIDES) await turn(side, "front");
    pass(200, 30);
    fits(label + ", turned back");
    readable(label + ", turned back");
    const home = scrollY;
    scrollTo(0, 0);
    await layout();
    pass(100);
    scrollTo(0, home);
    await layout();
    pass(100);
    fits(label + ", scrolled");
    if (after) {
      // The same in a real turn.
      begin(snapshot);
      pass(1500, 25);
      receive("duel_snapshot", after);
      if (stageOf()) fits(label + ", in the next turn");
      until(() => !playing(), label + " does not end", 15);
      agrees(after, label);
      if (stageOf()) fits(label + ", after the next turn");
    }
    receive("disconnect");
    readable(label + ", over");
    clean(label);
    check(![...watched.values()].some(set => [...set].some(el => el.matches?.(".champion-flipper, .pet-clip"))), label + ": still watches the boxes");
  }
}

// ---- the browser takes the picture away, and gives it back ------------------------------------------------------
async function testLostPicture() {
  if (!drawn) return;
  const lose = async label => {
    const canvas = stageOf(), gone = canvas.getContext("webgl").getExtension("WEBGL_lose_context");
    const happens = event => new Promise(done => canvas.addEventListener(event, done, { once: true }));
    let told = happens("webglcontextlost");
    gone.loseContext();
    await told;
    await wait(20); // The browser only gives it back once the event is over.
    check(!stageOf() && !document.querySelector(".fx-lifted, .fx-numbers .bar-text"), label + ": an empty picture stays on the page");
    for (const el of [friendlyPetClip, enemyPetClip, ...document.querySelectorAll(".card-inner")]) check(!el.style.translate, label + ": a box stays where the wave threw it");
    return async () => { told = happens("webglcontextrestored"); gone.restoreContext(); await told; };
  };
  for (const [name, seats] of Object.entries(fixture.lasting)) for (const [seat, [snapshot]] of seats.entries()) {
    const label = `Lost, ${name}, seat ${seat + 1}`;
    begin(snapshot);
    toTheCards();
    pass(2600, 25);
    const back = await lose(label);
    pass(1500, 25);
    agrees(snapshot, label);
    check(!stageOf(), label + ": it draws without a picture");
    await back();
    pass(300, 25);
    check(stageOf(), label + ": the effect does not come back");
    agrees(snapshot, label + ", back again");
    receive("disconnect");
    pass(500, 25);
    clean(label);
  }
  // In the middle of a wave the log goes on, and the pets still change at their own numbers.
  for (const [seat, [before, after]] of fixture.roar["an old pet"].entries()) {
    const label = `Lost, a wave, seat ${seat + 1}`, clip = seat ? friendlyPetClip : enemyPetClip;
    begin(before);
    clip.scrollIntoView({ block: "center" });
    const { look } = watchCourse(before, after, label);
    receive("duel_snapshot", after);
    until(() => clip.style.translate, label + ": no wave", 25, look);
    const back = await lose(label);
    until(settled, label + ": no end", 25, look);
    agrees(after, label);
    await back();
    pass(2500, 25);
    agrees(after, label + ", back again");
    clean(label);
  }
}

function toTheCards() {
  const [a, b] = [friendlyCard, enemyCard].map(card => card.getBoundingClientRect());
  scrollTo(0, scrollY + (Math.min(a.top, b.top) + Math.max(a.bottom, b.bottom)) / 2 - innerHeight / 2);
}

// ---- the copy of a number has the type of the number, also after the page got another width --------------------------
// A page can't change its own window, so this test runs in a frame of the same page, and the page outside sets its width.
const inFrame = window !== window.parent;
async function testFonts() {
  if (!drawn) return;
  if (!inFrame) {
    const page = Object.assign(document.createElement("iframe"), { src: location.pathname + "?only=testFonts" });
    // Keep both cards visible during reflow. With a short frame the old scroll
    // offset can hide a card for one observation before the resize handler runs.
    // Scale only the outer frame so even the widest step fits on a phone.
    page.style.cssText = "position:fixed; left:0; top:0; width:900px; height:1400px; border:0; z-index:9999;" +
      "transform:scale(.25); transform-origin:0 0";
    const result = await new Promise(done => {
      window.addEventListener("message", ({ source, data }) => {
        if (source !== page.contentWindow) return;
        if (data.width) page.style.width = data.width + "px"; else done(data.result);
      });
      document.body.append(page);
    });
    page.remove();
    return check(result.startsWith("PASS"), result);
  }
  // The boxes stay in view, or their effects would rest and begin again.
  let aim = toTheCards;
  window.addEventListener("resize", () => aim());
  const resize = async width => {
    window.parent.postMessage({ width }, "*");
    for (let i = 0; i < 200 && innerWidth !== width; i++) await wait(10);
    check(innerWidth === width, "the frame does not change to " + width);
    await layout();
    pass(120, 30);
  };
  const type = ["fontSize", "fontWeight", "fontFamily", "lineHeight", "letterSpacing", "whiteSpace"], sizes = new Set();
  const same = label => {
    const reals = [...document.querySelectorAll(".fx-lifted > .bar-text")], copies = [...document.querySelectorAll(".fx-numbers .bar-text")];
    check(copies.length && copies.length === reals.length, `${label}: ${copies.length} copies of ${reals.length} numbers`);
    for (const copy of copies) {
      const at = copy.getBoundingClientRect(), far = el => { const r = el.getBoundingClientRect(); return Math.hypot(r.left - at.left, r.top - at.top); };
      const real = reals.filter(el => el.textContent === copy.textContent).sort((a, b) => far(a) - far(b))[0], a = getComputedStyle(real), b = getComputedStyle(copy), r = real.getBoundingClientRect();
      for (const key of type) check(a[key] === b[key], `${label}: ${key} of "${copy.textContent}" is ${b[key]}, not ${a[key]}`);
      check(Math.abs(r.width - at.width) < 1.5 && Math.abs(r.height - at.height) < 1.5 && far(real) < 3, `${label}: "${copy.textContent}" is ${at.width} by ${at.height}, not ${r.width} by ${r.height}`);
      check(!real.closest("[aria-hidden]") && copy.closest('[aria-hidden="true"]'), `${label}: the copy is read out`);
      sizes.add(a.fontSize);
    }
    return copies;
  };
  const steps = [[900, 390], [390, 900], [600, 601], [601, 600], [320, 1101], [1100, 320]], long = { hp: 4321, hp_max: 5000, absorb: 1234 };
  let n = 0;
  // Every view takes two of the steps, so each effect sees most of them and each step four of the eight views.
  for (const [name, seats] of Object.entries(fixture.lasting)) for (const [seat, [snapshot]] of seats.entries()) for (const [from, to] of [steps[n % 6], steps[(n++ + 3) % 6]]) {
    const label = `Font, ${name}, seat ${seat + 1}, ${from} to ${to}`;
    await resize(from);
    begin({ ...snapshot, you: { ...snapshot.you, ...long } });
    pass(2600, 25);
    check(stageOf(), label + ": no effect");
    const copies = same(label), reads = getComputedStyle;
    let count = 0;
    window.getComputedStyle = (el, ...more) => { count += el.matches(".bar-text"); return reads(el, ...more); };
    pass(400);
    window.getComputedStyle = reads;
    check(!count, `${label}: the type of the numbers is read ${count} times while nothing changes`);
    await resize(to);
    check(same(label + ", later").every((copy, i) => copy === copies[i]), label + ": the effect starts again");
    fits(label + ", later");
    // A turned card keeps its numbers, and they are right when it comes back.
    for (const side of SIDES) await turn(side, "back");
    await resize(from);
    for (const side of SIDES) await turn(side, "front");
    pass(200, 30);
    same(label + ", turned over and back");
    // The page's font arrives late, or another one does.
    const css = document.head.appendChild(Object.assign(document.createElement("style"), { textContent: ".bar-text { font-size: 17px !important; }" }));
    document.fonts.dispatchEvent(new Event("loadingdone"));
    pass(100, 30);
    css.remove();
    document.fonts.dispatchEvent(new Event("loadingdone"));
    pass(100, 30);
    same(label + ", another font");
    receive("disconnect");
    clean(label);
  }
  check(sizes.size > 1, "every width has the same type");
  // The numbers of pets too: in the middle of a wave.
  aim = () => enemyPetClip.scrollIntoView({ block: "center" });
  for (const [from, to] of [[900, 390], [390, 900]]) {
    const [[before, after]] = fixture.roar["an old pet"], label = `Font, a pet, ${from} to ${to}`;
    await resize(from);
    begin(before);
    aim();
    await layout();
    receive("duel_snapshot", after);
    until(() => enemyPetClip.style.translate, label + ": no wave");
    window.parent.postMessage({ width: to }, "*");
    for (let i = 0; i < 200 && innerWidth !== to; i++) await wait(10);
    await layout();
    pass(60);
    check(document.querySelector(".pet-hpbar.fx-lifted"), label + ": the wave is over");
    const pets = [...document.querySelectorAll(".pet-hpbar.fx-lifted > .bar-text")], copies = [...document.querySelectorAll(".fx-numbers .bar-text")];
    for (const real of pets) {
      const copy = copies.find(el => el.textContent === real.textContent);
      for (const key of type) check(getComputedStyle(copy)[key] === getComputedStyle(real)[key], `${label}: ${key} is ${getComputedStyle(copy)[key]}`);
    }
    until(settled, label + ": no end");
    pass(2500, 25);
    agrees(after, label);
    clean(label);
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  try {
    await wait(300);
    check(!document.hidden, "keep this tab in front");
    toTheCards();
    document.head.append(Object.assign(document.createElement("style"), { textContent: ".card-inner { transition-duration: .12s; }" }));
    takeTheClock();
    const only = new URLSearchParams(location.search).get("only");
    for (const [name, test] of Object.entries({ testApocalypse, testMindgames, testOrigin, testDragonRoar, testLastingEffects, testLostPicture, testFonts })) if (!only || only === name) await test();
    check(!warnings.length, "a drawing failed: " + warnings[0]);
    document.title = "PASS - class effects" + (drawn ? "" : " (without WebGL)");
    if (inFrame) window.parent.postMessage({ result: document.title }, "*");
  } catch (error) {
    document.title = "FAIL - " + error.message;
    if (inFrame) window.parent.postMessage({ result: document.title }, "*");
    throw error;
  }
});
