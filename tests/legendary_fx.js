// Injected only into the standalone browser copy by run_legendary_fx.py.
(() => {
  window.io = () => ({ on() {}, emit() {} });
  Math.random = () => 0.25;
  const intervals = new Map(), frames = new Map(), delays = new Map();
  let next = 0;
  function schedule(queue, fn, ms) {
    queue.set(++next, { fn, ms });
    return next;
  }
  window.setInterval = (fn, ms) => schedule(intervals, fn, ms);
  window.clearInterval = id => intervals.delete(id);
  window.setTimeout = (fn, ms) => schedule(delays, fn, ms);
  window.clearTimeout = id => delays.delete(id);
  window.requestAnimationFrame = fn => schedule(frames, fn);
  window.cancelAnimationFrame = id => frames.delete(id);
  const watched = new Map();
  window.IntersectionObserver = class {
    constructor(callback) { this.callback = callback; }
    observe(span) { watched.set(span, this.callback); }
    unobserve(span) { watched.delete(span); }
  };
  function visible(span, show) {
    watched.get(span)([{ target: span, isIntersecting: show, intersectionRect: { width: 90, height: 15 } }]);
  }

  function check(ok, message) {
    if (!ok) throw new Error(message);
  }
  function counts(i, f, d) {
    check(intervals.size === i && frames.size === f && delays.size === d,
      `Expected ${i}/${f}/${d} intervals/frames/delays, got ${intervals.size}/${frames.size}/${delays.size}`);
  }
  function fire(queue, ms) {
    const [id, job] = [...queue].find(([, job]) => job.ms === ms);
    queue.delete(id);
    job.fn();
  }

  async function test() {
    // Discard the unrelated initial pet alignment timeout.
    delays.clear();
    function hidePage(hidden) {
      Object.defineProperty(document, "hidden", { value: hidden, configurable: true });
      document.dispatchEvent(new Event("visibilitychange"));
    }
    hidePage(false);
    const cases = [
      ["fx_thunderfury", ".bolt-inner", 1, 0, 2],
      ["fx_dragonwrath", ".arcane-container", 0, 1, 0],
      ["fx_twin_blades_azzinoth", ".slash-container", 0, 0, 1],
    ];
    for (const [index, [id, overlay, i, f, d]] of cases.entries()) {
      const name = orangeItems[index];
      const source = `[[fx:${id}]]${name}[[/fx]]`;
      const slot = index === 1 ? enemyWeapon : friendlyWeapon;
      setFriendlyItemLabel(slot, source);
      const span = slot.querySelector(".fx");
      check(slot.dataset.tipItem === name && slot.classList.contains("log-item-orange"), "Legendary metadata");
      const listeners = new Set();
      const add = span.addEventListener.bind(span), remove = span.removeEventListener.bind(span);
      span.addEventListener = (type, fn) => { if (type === "click") listeners.add(fn); add(type, fn); };
      span.removeEventListener = (type, fn) => { if (type === "click") listeners.delete(fn); remove(type, fn); };
      for (let cycle = 0; cycle < 10; cycle++) {
        initLegendaryFx(slot);
        visible(span, true);
        const original = span.querySelector(overlay);
        for (let j = 0; j < 100; j++) {
          if (cycle === 0) setFriendlyItemLabel(slot, source);
          initLegendaryFx(slot);
          visible(span, true);
        }
        check(slot.contains(span) && original && span.querySelector(overlay) === original &&
          span.querySelectorAll(overlay).length === 1 && listeners.size === 1, "Duplicate mount or listener");
        counts(i, f, d);
        if (i) {
          const path = span.querySelector(".inner-path");
          check(path.getAttribute("d").includes("M"), "Missing bolt");
          fire(delays, 140);
          counts(1, 0, 2);
        } else if (f) {
          fire(frames);
          check(span.querySelectorAll(".arcane-orb").length === 4, "Missing orbs");
          counts(0, 1, 0);
        } else {
          fire(delays, 300);
          check(span.querySelectorAll(".slashing").length === 2, "Missing second slash");
        }

        span.click();
        const stale = [...intervals.values(), ...frames.values(), ...delays.values()];
        visible(span, false);
        counts(0, 0, 0);
        check(!listeners.size, "Suspended listener");
        visible(span, true);
        visible(span, true);
        const resumed = span.outerHTML;
        stale.forEach(job => job.fn());
        check(span.outerHTML === resumed, "Stale callback after resume");
        counts(i, f, 0);
        hidePage(true);
        counts(0, 0, 0);
        hidePage(false);
        counts(i, f, 0);
        span.click();
        counts(i, f, d);
        const cancelled = [...intervals.values(), ...frames.values(), ...delays.values()];
        disposeLegendaryFx(slot);
        disposeLegendaryFx(slot);
        const disposed = span.outerHTML;
        cancelled.forEach(job => job.fn());
        span.click();
        check(disposed === span.outerHTML && !listeners.size && !watched.size && !span.querySelector(overlay),
          "Incomplete disposal");
        counts(0, 0, 0);
        initLegendaryFx(span);
      }
      visible(span, true);
      setFriendlyItemLabel(slot, name);
      check(slot.textContent === name && !slot.querySelector(".fx"), "Same text, different FX");
      counts(0, 0, 0);
      setFriendlyItemLabel(slot, source);
      visible(slot.firstChild, true);
      setFriendlyItemLabel(slot, null);
      check(slot.textContent === "--" && !slot.dataset.tipItem && !slot.classList.contains("log-item-orange"),
        "Empty slot metadata");
      counts(0, 0, 0);
      appendLine(source, "logLineTurn");
      const logged = logDiv.querySelector(".fx");
      visible(logged, true);
      counts(i, f, d);
      logDiv.replaceChildren();
      await Promise.resolve();
      check(!watched.size, "Removed log entry still observed");
      counts(0, 0, 0);
    }
    for (const [name, color] of [["Plate Armor", "green"], ["Leather Armor", "blue"], ["Glock 19", "purple"]]) {
      setFriendlyItemLabel(friendlyArmor, name);
      check(friendlyArmor.textContent === name && friendlyArmor.className === "log-item-" + color, name);
    }
    setItemLabel(friendlyWeapon, "<img>[[fx:fx_thunderfury]]<b>&[[/fx]]");
    check(!friendlyWeapon.querySelector("img,b") && friendlyWeapon.textContent === "<img><b>&", "Escaping");
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const result = document.createElement("pre");
    try {
      await test();
      result.textContent = "PASS — legendary animation lifecycle";
    } catch (error) {
      result.textContent = "FAIL — " + error.stack;
    }
    document.body.replaceChildren(result);
  });
})();
