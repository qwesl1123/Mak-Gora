// Injected only into the standalone browser copy by run_legendary_fx.py.
(() => {
  const handlers = {};
  window.io = () => ({
    on(name, fn) { (handlers[name] ??= []).push(fn); },
    emit() {},
  });
  function receive(name, data) {
    handlers[name].forEach(fn => fn(data));
  }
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

  function checkScrolling(box, append) {
    const atEnd = () => box.scrollHeight - box.clientHeight - box.scrollTop <= 1;
    check(atEnd(), "Did not follow new history");
    box.scrollTop = box.scrollHeight / 2;
    const row = box.children[Math.floor(box.childElementCount / 2)];
    const top = row.getBoundingClientRect().top;
    for (let i = 0; i < 30; i++) append();
    check(!atEnd() && Math.abs(row.getBoundingClientRect().top - top) <= 1, "Reading position drifted");
    box.scrollTop = 1;
    append();
    check(box.scrollTop === 0, "Expired position did not clamp to start");
    box.scrollTop = box.scrollHeight;
    append();
    check(atEnd(), "Did not resume following");
    box.scrollTop -= 5;
    append();
    check(atEnd(), "Near-bottom reader left behind");
  }

  function testHistory() {
    const bolt = `[[fx:fx_thunderfury]]${orangeItems[0]}[[/fx]]`;
    const staff = `[[fx:fx_dragonwrath]]${orangeItems[1]}[[/fx]]`;
    appendLine("Fireball " + bolt);
    const oldest = logDiv.firstElementChild;
    appendLine("Imp " + staff);
    const second = logDiv.lastElementChild;
    for (let i = 3; i <= 499; i++) appendLine(i === 302 ? "wrapped ".repeat(80) : "line " + i);
    check(logDiv.childElementCount === 499 && logDiv.firstElementChild === oldest, "Early eviction");
    appendLine(bolt);
    const kept = logDiv.lastElementChild.querySelector(".fx");
    check(logDiv.childElementCount === 500 && logDiv.firstElementChild === oldest, "Combat boundary");
    const expired = oldest.querySelector(".fx");
    for (const span of [expired, second.querySelector(".fx"), kept]) visible(span, true);
    counts(2, 1, 4);
    oldest.remove = () => {
      check(!watched.has(expired) && !legendaryFx.has(expired), "FX still registered at removal");
      counts(1, 1, 2);
      Element.prototype.remove.call(oldest);
    };
    const hover = el => el.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
    const tipOpen = () => mkgTooltip.classList.contains("tip-visible");
    hover(oldest.querySelector("[data-tip-ability]"));
    check(tipOpen(), "Missing ability tooltip");
    receive("duel_system", "system");
    check(!tipOpen() && !oldest.isConnected && logDiv.firstElementChild === second &&
      logDiv.childElementCount === 500, "First eviction or tooltip cleanup");
    hover(second.querySelector("[data-tip-pet]"));
    check(tipOpen(), "Missing pet tooltip");
    appendChatMessage("Mage", "1", true);
    check(tipOpen(), "Chat dismissed a combat tooltip");
    receive("duel_prep_options", { classes: { Mage: {} } });
    check(!tipOpen() && !watched.has(second.querySelector(".fx")), "Pet tooltip or frame leaked");
    counts(1, 0, 2);

    for (let i = 2; i <= 200; i++) appendChatMessage("Mage", String(i), true);
    const chatFirst = chatBox.firstElementChild;
    check(chatBox.childElementCount === 200 && chatFirst.lastChild.textContent === " 1", "Chat boundary");
    for (let i = 503; i <= 800; i++) {
      appendLine("line " + i);
      check(logDiv.childElementCount === 500, "Unbounded combat burst");
    }
    check(chatBox.firstElementChild === chatFirst && logDiv.firstElementChild.textContent === "line 301" &&
      logDiv.lastElementChild.textContent === "line 800", "Combat order or independent chat");
    check(kept.isConnected && watched.size === 1 && watched.has(kept), "Lost retained FX");
    counts(1, 0, 2);
    kept.click();
    counts(1, 0, 3); // Both flashes have a pending class reset.
    visible(kept, false);
    counts(0, 0, 0);

    const retained = logDiv.firstElementChild;
    appendChatMessage("Rogue", "<b>&", false);
    check(chatBox.childElementCount === 200 && chatBox.firstElementChild.lastChild.textContent === " 2" &&
      chatBox.firstElementChild.matches(".friendly") && chatBox.lastElementChild.matches(".enemy") &&
      !chatBox.querySelector("b") && chatBox.lastElementChild.lastChild.textContent === " <b>&", "Chat order or escaping");
    checkScrolling(chatBox, () => appendChatMessage("Mage", "more", true));
    check(logDiv.firstElementChild === retained, "Chat trimmed combat");
    checkScrolling(logDiv, () => appendLine("more"));

    receive("duel_snapshot", { log_length: 901, log: ["a", "b"] });
    const last = logDiv.lastElementChild;
    receive("duel_snapshot", { log_length: 901, log: ["a", "b"] });
    check(lastLogLength === 901 && logDiv.lastElementChild === last, "Replayed snapshot");
    receive("duel_snapshot", { log_length: 902, log: ["b", "c"] });
    check(last.nextElementSibling === logDiv.lastElementChild && logDiv.lastElementChild.textContent === "c",
      "Snapshot cursor depended on DOM size");
    receive("duel_role", "P1");
    check(lastLogLength === 0 && last.isConnected && chatBox.childElementCount === 200, "Role reset cleared history");
    for (let i = 0; i < 500; i++) appendLine(String(i));
    check(!watched.size && [...logDiv.children].every((row, i) => row.textContent === String(i)),
      "Suspended FX leaked or combat burst reordered");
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
    setItemLabel(friendlyWeapon, null);
    testHistory();
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const result = document.createElement("pre");
    try {
      await test();
      result.textContent = "PASS — legendary animation lifecycle and bounded browser history";
    } catch (error) {
      result.textContent = "FAIL — " + error.stack;
    }
    document.body.replaceChildren(result);
  });
})();
