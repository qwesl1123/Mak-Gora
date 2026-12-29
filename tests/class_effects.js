// The class effects over the champion boxes, with the real page and a clock that this file moves. A turn plays at any
// frame rate and stops at any moment. Only the turning of a card and the browser's own observers run in real time.
const handlers = {};
window.io = () => ({ on(event, fn) { (handlers[event] ??= []).push(fn); }, emit() {} });
function receive(event, ...args) { handlers[event].forEach(fn => fn(...args)); }
function check(ok, label) { if (!ok) throw Error(label); }

// Rough pictures are enough here, and many times faster without a graphics card.
Object.defineProperty(window, "devicePixelRatio", { value: 0.25 });
const warnings = [], warn = console.warn;
console.warn = (...args) => { warnings.push(args.map(String).join(" ")); warn.apply(console, args); };
const browser = { setTimeout: window.setTimeout.bind(window), frame: window.requestAnimationFrame.bind(window) };
const wait = ms => new Promise(done => browser.setTimeout(done, ms));
const clock = { now: 0, id: 0, timers: new Map(), frames: new Map() };
function takeTheClock() {
  clock.now = performance.now();
  performance.now = () => clock.now;
  window.setTimeout = (fn, ms = 0, ...args) => (clock.timers.set(++clock.id, { at: clock.now + ms, fn, args }), clock.id);
  window.clearTimeout = id => clock.timers.delete(id);
  window.requestAnimationFrame = fn => (clock.frames.set(++clock.id, fn), clock.id);
  window.cancelAnimationFrame = id => clock.frames.delete(id);
}
// One picture: first the timers that are due, then the page's drawing.
function frame(fps = 60) {
  const next = clock.now + 1000 / fps;
  for (;;) {
    const [id, timer] = [...clock.timers].filter(([, { at }]) => at <= next).sort((a, b) => a[1].at - b[1].at || a[0] - b[0])[0] || [];
    if (!timer) break;
    clock.timers.delete(id);
    clock.now = Math.max(clock.now, timer.at);
    timer.fn(...timer.args);
  }
  clock.now = next;
  const list = [...clock.frames.values()];
  clock.frames.clear();
  list.forEach(fn => fn(next));
}
function pass(ms, fps) { for (const end = clock.now + ms; clock.now < end;) frame(fps); }
function until(ready, label, fps, each) {
  for (const end = clock.now + 60000; !ready();) {
    check(clock.now < end, label);
    frame(fps);
    each?.();
  }
}
// The browser lays the page out and calls its observers.
const layout = () => new Promise(done => browser.frame(() => browser.frame(() => browser.setTimeout(done))));

const SIDES = ["you", "enemy"], drawn = window.fxStage?.ready;
const bars = side => championBars[side], other = side => (side === "you" ? "enemy" : "you");
const number = text => text.textContent.split(" / ")[0];
const playing = () => Boolean(logSync.pendingChampions);
const settled = () => !playing() && !fxStage.busy && !document.querySelector(".log-playing");
const status = side => cardOf(side).querySelector(".status-text").textContent;
function begin(snapshot) {
  receive("duel_role", "P1", snapshot.match_id);
  receive("duel_snapshot", snapshot);
}
// The bars show what the server says, health, shield and resource, in words and in width.
function agrees(snapshot, label) {
  for (const side of SIDES) {
    const { hp, hp_max: max, absorb } = snapshot[side], { id } = snapshot[side + "_resource"], b = bars(side);
    const shield = absorb ? ` (+${absorb})` : "", power = snapshot[side][id], most = snapshot[side][id + "_max"];
    check(b.hpText.textContent === `${hp} / ${max}${shield}`, `${label}: ${side} has ${b.hpText.textContent}, not ${hp} / ${max}${shield}`);
    check(b.primaryText.textContent === `${power} / ${most}`, `${label}: ${side} has ${b.primaryText.textContent} ${id}, not ${power} / ${most}`);
    check(Math.abs(parseFloat(b.hpBar.style.width) - hp / max * 100) < 0.1, `${label}: health bar of ${side}`);
    check(Math.abs(parseFloat(b.absorbBar.style.width) - Math.min(absorb / max * 100, 100 - hp / max * 100)) < 0.1, `${label}: shield of ${side}`);
    check(Math.abs(parseFloat(b.primaryBar.style.width) - (most && power / most * 100)) < 0.1, `${label}: ${id} bar of ${side}`);
  }
}
function clean(label) {
  check(!document.querySelector(".fx-stage, .fx-numbers, .fx-lifted, .mind-turned"), label + ": left something behind");
  for (const el of document.querySelectorAll(".card-inner, .pet-clip")) {
    check(!el.style.translate && !el.style.rotate && !el.style.scale, label + ": a box stays moved");
  }
}
function hide(hidden) {
  Object.defineProperty(document, "hidden", { value: hidden, configurable: true });
  document.dispatchEvent(new Event("visibilitychange"));
}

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

// ---- Dragon Roar: it reaches the pets that are there when it lands -------------------------------------------
async function testDragonRoar() {
  if (!drawn) return;
  for (const [name, seats] of Object.entries(fixture.roar)) for (const [seat, [before, after]] of seats.entries()) {
    const target = other(SIDES[seat]), label = `Dragon Roar, ${name}, seat ${seat + 1}`;
    const clip = target === "you" ? friendlyPetClip : enemyPetClip, inner = cardOf(target).querySelector(".card-inner");
    const wanted = after[target + "_pets"].length > 0;
    const roar = () => {
      let card = false, pets = false;
      receive("duel_snapshot", after);
      until(settled, label + " does not end", 25, () => { card ||= Boolean(inner.style.translate); pets ||= Boolean(clip.style.translate); });
      pass(2500, 25);
      agrees(after, label);
      clean(label);
      return { card, pets };
    };
    begin(before);
    const hit = roar();
    check(hit.card, `${label}: the champion is not hit`);
    check(hit.pets === wanted, `${label}: the pet panel ${wanted ? "stands still" : "moves without a pet"}`);
    // With the panel scrolled out of sight the champion still gets his wave.
    begin(before);
    renderPets(after);
    const home = scrollY, gap = clip.getBoundingClientRect(), top = cardOf(target).getBoundingClientRect().top;
    if (wanted && gap.bottom < top) {
      scrollTo(0, scrollY + gap.bottom + 4);
      if (clip.getBoundingClientRect().bottom < 0) check(roar().card, `${label}: the champion is not hit while the pets are out of sight`);
      scrollTo(0, home);
    }
  }
  // The panel empties while the wave runs over it.
  const [[before, after]] = fixture.roar["an old pet"];
  begin(before);
  receive("duel_snapshot", after);
  until(() => enemyPetClip.style.translate, "no wave over the pets");
  renderPets({});
  pass(300);
  check(!enemyPetClip.style.translate, "an empty pet panel goes on moving");
  until(settled, "the roar does not end");
  pass(2500);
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

document.addEventListener("DOMContentLoaded", async () => {
  try {
    await wait(300);
    check(!document.hidden, "keep this tab in front");
    const box = friendlyCard.getBoundingClientRect(), low = enemyCard.getBoundingClientRect();
    scrollTo(0, scrollY + (Math.min(box.top, low.top) + Math.max(box.bottom, low.bottom)) / 2 - innerHeight / 2);
    document.head.append(Object.assign(document.createElement("style"), { textContent: ".card-inner { transition-duration: .12s; }" }));
    takeTheClock();
    const only = new URLSearchParams(location.search).get("only");
    for (const [name, test] of Object.entries({ testApocalypse, testMindgames, testDragonRoar, testLastingEffects })) if (!only || only === name) await test();
    check(!warnings.length, "a drawing failed: " + warnings[0]);
    document.title = "PASS - class effects" + (drawn ? "" : " (without WebGL)");
  } catch (error) {
    document.title = "FAIL - " + error.message;
    throw error;
  }
});
