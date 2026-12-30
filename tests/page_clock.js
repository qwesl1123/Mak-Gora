// A clock that the browser tests move by hand, and what they ask the real page. A turn plays at any frame rate and stops
// at any moment. Only the turning of a card and the browser's own observers run in real time.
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
// ?input=text or ?input=buttons plays any test with that way of giving commands.
const inputMode = value => document.querySelector(`#mgPrefs input[value="${value}"]`).click();
function takeTheClock() {
  const input = new URLSearchParams(location.search).get("input");
  if (input) inputMode(input);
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
// The bars show what the server says, health, shield and resource, in words and in width. The bar of a dead champion is full and gray.
function agrees(snapshot, label) {
  for (const side of SIDES) {
    const { hp, hp_max: max, absorb } = snapshot[side], health = hp > 0 ? hp / max * 100 : 100, { id } = snapshot[side + "_resource"], b = bars(side);
    const shield = absorb ? ` (+${absorb})` : "", power = snapshot[side][id], most = snapshot[side][id + "_max"];
    check(b.hpText.textContent === `${hp} / ${max}${shield}`, `${label}: ${side} has ${b.hpText.textContent}, not ${hp} / ${max}${shield}`);
    check(b.primaryText.textContent === `${power} / ${most}`, `${label}: ${side} has ${b.primaryText.textContent} ${id}, not ${power} / ${most}`);
    check(Math.abs(parseFloat(b.hpBar.style.width) - health) < 0.1, `${label}: health bar of ${side}`);
    check(Math.abs(parseFloat(b.absorbBar.style.width) - Math.min(absorb / max * 100, 100 - health)) < 0.1, `${label}: shield of ${side}`);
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
