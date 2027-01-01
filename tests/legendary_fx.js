// Injected only into the standalone browser copy by run_legendary_fx.py.
(() => {
  const handlers = {};
  const requests = [];
  const snapshotRequests = [];
  window.io = () => ({
    on(name, fn) { (handlers[name] ??= []).push(fn); },
    emit(name, data) {
      if (name === "duel_log_sync_request") requests.push(data);
      if (name === "duel_snapshot_request") snapshotRequests.push(data);
    },
  });
  function receive(name, ...args) {
    handlers[name].forEach(fn => fn(...args));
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
    // Codex art observes its cards independently of the legendary spans.
    observe(span) { if (span.matches(".fx")) watched.set(span, this.callback); }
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
  function fire(queue, ms, now) {
    const [id, job] = [...queue].find(([, job]) => job.ms === ms);
    queue.delete(id);
    job.fn(now);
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

    receive("duel_role", "P1", "retention");
    const initial = range("retention", 900, 901, 900);
    receive("duel_snapshot", initial);
    const last = logDiv.lastElementChild;
    receive("duel_snapshot", initial);
    check(lastLogLength === 901 && logDiv.lastElementChild === last, "Replayed snapshot");
    receive("duel_snapshot", range("retention", 901, 902, 900));
    check(last.nextElementSibling === logDiv.lastElementChild && logDiv.lastElementChild.textContent === "#902",
      "Snapshot cursor depended on DOM size");
    receive("duel_role", "P1", "next");
    check(lastLogLength === 0 && last.isConnected && chatBox.childElementCount === 200, "Role reset cleared history");
    for (let i = 0; i < 500; i++) appendLine(String(i));
    check(!watched.size && [...logDiv.children].every((row, i) => row.textContent === String(i)),
      "Suspended FX leaked or combat burst reordered");
  }

  function range(match_id, log_start, log_length, log_retained_start = 1) {
    const log = Array.from({ length: log_length - log_start + 1 }, (_, i) => "#" + (log_start + i));
    return { match_id, turn: 0, log_start, log_length, log_retained_start, log };
  }

  function testLogSync() {
    const snapshot = data => receive("duel_snapshot", data);
    const reply = (after, data) => receive("duel_log_sync_response", { after, ...data });
    const tail = n => [...logDiv.children].slice(-n).map(row => row.textContent);
    const checkRange = (first, last) => check(
      tail(last - first + 1).every((line, i) => line === "#" + (first + i)), "Gap or overlap");
    receive("duel_role", "P1", "a");
    snapshot({ ...range("a", 1, 0), phase: "prep" });
    snapshot({ ...range("a", 1, 25), phase: "combat" });
    snapshot(range("a", 1, 25));
    check(!requests.length && lastLogLength === 25, "Requested contiguous history");
    snapshot(range("a", 41, 70));
    snapshot(range("a", 41, 70));
    check(requests.length === 1 && requests[0].match_id === "a" && requests[0].after === 25 &&
      lastLogLength === 25 && tail(1)[0] === "#25", "Advanced over missing entries");
    snapshot(range("a", 81, 110));
    const commits = new MutationObserver(() => {});
    commits.observe(logDiv, { childList: true });
    reply(25, range("a", 26, 70));
    const recoveredRows = commits.takeRecords().filter(record => record.addedNodes.length);
    commits.disconnect();
    check(recoveredRows.length === 1 && recoveredRows[0].addedNodes.length === 45,
      "Recovery appended the missing rows separately");
    checkRange(1, 70);
    check(requests.length === 2 && requests[1].after === 70, "Lost high-water mark");
    reply(25, range("a", 26, 70));
    reply(70, range("a", 71, 70));
    snapshot(range("a", 1, 25));
    check(lastLogLength === 70 && requests.length === 2, "Duplicate or empty reply retried immediately");
    reply(70, range("a", 71, 110));
    reply(70, range("a", 71, 110));
    snapshot(range("a", 82, 111));
    checkRange(1, 111);

    snapshot(range("a", 171, 200, 120));
    snapshot(range("a", 171, 200, 120));
    check(lastLogLength === 119 && requests.at(-1).after === 119, "Skipped retained entries");
    reply(119, range("a", 120, 200, 120));
    checkRange(120, 200);
    check(tail(83)[0] === "#111" && tail(82)[0].includes("112–119") &&
      tail(82)[0].includes("8 omitted"), "Missing, incorrect or repeated expiration notice");

    snapshot(range("a", 221, 250));
    receive("duel_role", "P2", "b");
    const old = logDiv.lastElementChild;
    reply(200, range("a", 201, 250));
    snapshot(range("a", 221, 250));
    check(!lastLogLength && logDiv.lastElementChild === old, "Stale match rendered");
    const final = { ...range("b", 21, 50), phase: "ended" };
    const end = { match_id: "b", log_length: 50 };
    snapshot(final);
    receive("duel_system", "Duel ended.", end);
    check(logDiv.lastElementChild === old, "Premature end message");
    const suffix = range("b", 1, 50);
    suffix.log.splice(-3, 3, "Victory Rush Imp <b>& [[fx:fx_thunderfury]]" + orangeItems[0] + "[[/fx]]",
      "Post-Combat Summary|T:2|FD:17", "Warrior wins the duel.");
    const prefix = suffix.log[47] + " 🌙 Critical! ";
    suffix.log[47] = prefix + "7 Physical damage and 3 Shadow damage.";
    const start = Array.from(prefix).length;
    suffix.log_damage = { 47: [[start, start + 10, "physical"], [start + 22, start + 30, "shadow"]] };
    suffix.log[46] = "Warrior(you)'s [[fx:fx_shadowmourne]]Shadowmourne[[/fx]] unleashes Chaos Bane!";
    reply(0, suffix);
    const banner = logDiv.lastElementChild;
    snapshot(final);
    reply(0, suffix);
    receive("duel_system", "Duel ended.", end);
    check(lastLogLength === 50 && banner === logDiv.lastElementChild && banner.textContent.includes("DUEL ENDED!") &&
      tail(2)[0].includes("wins the duel") && logDiv.children[497].querySelector(".log-summary"),
      "Final summary or banner out of order");
    const recovered = logDiv.children[495].querySelector(".fx_shadowmourne");
    check(watched.has(recovered), "Lost recovered Shadowmourne");
    visible(recovered, true);
    check(recovered.querySelectorAll("canvas").length === 2, "Recovered Dusk layers");
    fire(frames, undefined, performance.now() + 460);
    check(!document.querySelector(".sm-slash"), "Recovered FX replayed a slash");
    visible(recovered, false);
    const hit = logDiv.children[496];
    check(hit.querySelector("[data-tip-pet]") && hit.querySelector(".fx") && !hit.querySelector("b") &&
      hit.textContent.includes("<b>&"), "Recovery bypassed log formatting");
    const damage = hit.querySelectorAll(".log-damage");
    check(damage.length === 2 && damage[0].textContent === "7 Physical" &&
      damage[1].textContent === "3 Shadow" && hit.textContent.includes("Critical! 7 Physical damage and 3 Shadow damage.") &&
      getComputedStyle(damage[0]).color === "rgb(255, 255, 0)" &&
      getComputedStyle(damage[1]).color === "rgb(128, 128, 255)", "Mixed damage recovery");
    hit.querySelector("[data-tip-ability]").dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
    check(tipDesc.textContent.includes("Heals for Attack (1.3x) and d8 power"), "Stale Victory Rush tooltip");

    receive("duel_role", "P1", "c");
    const count = requests.length;
    receive("duel_system", "Duel ended.", { match_id: "c", log_length: 40 });
    for (let i = 0; i < 3; i++) {
      reply(0, range("c", 1, 0));
      fire(delays, LOG_SYNC_TIMEOUT_MS);
    }
    snapshot(range("c", 11, 40));
    check(requests.length === count + 3 && !lastLogLength && tail(1)[0].includes("incomplete") &&
      ![...delays.values()].some(job => job.ms === LOG_SYNC_TIMEOUT_MS), "Retry limit failed");
    reply(0, range("c", 1, 40));
    check(lastLogLength === 40 && tail(1)[0].includes("DUEL ENDED!"), "Late final recovery failed");
    receive("duel_role", "P2", "d");
    snapshot(range("d", 11, 40));
    receive("disconnect");
    receive("connect");
    reply(0, range("d", 1, 40));
    check(!lastLogLength && ![...delays.values()].some(job => job.ms === LOG_SYNC_TIMEOUT_MS),
      "Disconnect leaked recovery state");
  }

  function testSnapshotRecovery() {
    const notice = turn => receive("duel_turn_committed", { match_id: "lost", turn });
    const snapshot = turn => receive("duel_snapshot", { ...range("lost", 1, 0), phase: "combat", turn });
    receive("duel_role", "P1", "lost");
    snapshot(2);
    notice(2);
    receive("duel_turn_committed", { match_id: "other", turn: 3 });
    check(!snapshotRequests.length, "Current or unrelated turn triggered recovery");
    notice(3);
    for (let i = 0; i < 3; i++) {
      notice(3);
      fire(delays, LOG_SYNC_TIMEOUT_MS);
    }
    notice(3);
    check(snapshotRequests.length === 3 && snapshotRequests.every(r => r.match_id === "lost" && r.turn === 2),
      "Snapshot retry limit failed");
    snapshot(3);
    notice(4);
    const stale = [...delays.values()].find(job => job.ms === LOG_SYNC_TIMEOUT_MS);
    snapshot(4);
    snapshot(3);
    stale.fn();
    check(currentTurn === 4 && snapshotRequests.length === 4, "Old timer or snapshot rolled back recovery");
    notice(5);
    receive("disconnect");
    check(![...delays.values()].some(job => job.ms === LOG_SYNC_TIMEOUT_MS), "Disconnect leaked turn retry");
  }

  function testLiveRecovery(hidePage) {
    const snapshot = (turn, start, log) => receive("duel_snapshot", {
      ...range("live", start, start + log.length - 1), phase: "combat", turn, log,
    });
    receive("duel_role", "P1", "live");
    snapshot(4, 1, ["Turn 4", "Previous cast."]);
    check(logDiv.lastChild.textContent === "Previous cast." && !logDiv.querySelector(".log-playing"),
      "Historical turn replayed");
    const procs = [
      "Has Ambush!", "Has Rip!", "Has Starfire!", "Has Final Verdict Empowered!",
      "has Arcane Surge!", "has Raptor Strike!", "has Flame Dance!", "has Lava Surge!",
      "can use Astral Shift!", "Can Use Execute!", "Has Shadowy Insight!",
      "Mind Blast is empowered!", "Shadow Word: Death Damage will be Doubled!",
    ];
    snapshot(5, 3, ["Turn 5", ...procs, "Fireball hits Imp."]);
    for (const [index, proc] of procs.entries()) {
      fire(delays, index ? 750 : 330);
      const row = logDiv.lastChild;
      check(row.matches(".log-reminder") && row.textContent === proc && !row.childElementCount &&
        getComputedStyle(row).getPropertyValue("--proc").trim(), "Unstyled or split reminder " + proc);
    }
    const after = lastLogLength;
    snapshot(6, after + 2, ["Missing prefix."]);
    check(requests.at(-1).after === after && logDiv.lastChild.textContent === "Fireball hits Imp." &&
      !logDiv.querySelector(".log-playing"), "Gap failed to finish the previous turn");
    receive("duel_log_sync_response", { ...range("live", after + 1, after + 2), after,
      log: ["Turn 6", "Missing prefix."] });
    check(!logDiv.querySelector(".log-playing") && logDiv.lastChild.textContent === "Missing prefix.",
      "Recovery replayed");
    snapshot(7, lastLogLength + 1, ["Turn 7", "Hidden turn."]);
    hidePage(true);
    hidePage(false);
    check(logDiv.lastChild.textContent === "Hidden turn." && !logDiv.querySelector(".log-playing"),
      "Hidden turn resumed stale playback");
    snapshot(8, lastLogLength + 1, ["Turn 8", "Final old row."]);
    const stale = [...delays.values()].find(job => job.ms === 330);
    receive("duel_role", "P2", "other");
    const assigned = logDiv.lastChild;
    stale.fn();
    check(assigned === logDiv.lastChild && assigned.previousSibling.textContent === "Final old row." &&
      !lastLogLength && !logDiv.querySelector(".log-playing"), "Stale playback after reassignment");

    receive("duel_role", "P1", "live");
    snapshot(0, 1, []);
    logDiv.scrollTop = logDiv.scrollHeight;
    const weapon = "[[fx:fx_thunderfury]]" + orangeItems[0] + "[[/fx]]";
    snapshot(1, 1, ["Turn 1", "Mage(you) uses " + weapon + " against Imp. <img>",
      "Unfinished turn.", "Last line."]);
    fire(delays, 330);
    fire(delays, 95);
    fire(delays, 95);
    const cast = logDiv.lastChild, fx = cast.querySelector(".fx");
    check(watched.has(fx) && cast.textContent.endsWith(orangeItems[0]) &&
      logDiv.scrollHeight - logDiv.scrollTop - logDiv.clientHeight <= 1, "Live FX grouping or following");
    logDiv.scrollTop = 50;
    fire(delays, 95);
    fire(delays, 95);
    check(cast.querySelector("[data-tip-pet]") && logDiv.scrollTop === 50, "Live pet tooltip or scroll");
    const commits = new MutationObserver(() => {});
    commits.observe(logDiv, { childList: true });
    receive("disconnect");
    const added = commits.takeRecords().filter(record => record.addedNodes[0]?.matches(".logLineTurn"));
    commits.disconnect();
    check(added.length === 1 && added[0].addedNodes.length === 2 &&
      cast.nextElementSibling.textContent === "Unfinished turn." && added[0].addedNodes[1].textContent === "Last line.",
      "Interrupted rows were not committed together");
    check(cast.querySelector(".fx") === fx && !cast.querySelector("img") &&
      cast.textContent.endsWith("Imp. <img>") && !logDiv.querySelector(".log-playing"),
      "Interrupted cast replaced FX, lost escaping or kept playing");
  }

  // Dusk draws one horizontal reflection per blade.
  function watchCuts(edge) {
    const blade = document.querySelector(".sm-slash");
    check(blade.width === edge.width * 2 && blade.height === edge.height * 2 &&
      Math.abs(blade.getBoundingClientRect().width - edge.getBoundingClientRect().width * 2) < 0.1 &&
      Math.abs(blade.getBoundingClientRect().height - edge.getBoundingClientRect().height * 2) < 0.1,
      "Expected a double-size Dusk slash");
    const context = blade.getContext("2d");
    const scale = context.scale.bind(context);
    const directions = [];
    context.scale = (x, y) => {
      if (y === 1 && Math.abs(x) === 1) directions.push(x);
      scale(x, y);
    };
    return directions;
  }

  function testDusk(span) {
    const veil = span.querySelector("canvas.sm-veil"), edge = span.querySelector("canvas.sm-edge");
    check(veil && edge && span.querySelectorAll("canvas").length === 2, "Missing Dusk layers");
    const width = veil.width;
    span.style.fontSize = "24px";
    legendaryFx.get(span).effect.resize();
    check(veil.width !== width && edge === span.querySelector(".sm-edge"), "Resize replaced Dusk");
    span.style.fontSize = "";
    legendaryFx.get(span).effect.resize();

    let clock = performance.now() + 100;
    Object.defineProperty(performance, "now", { value: () => clock, configurable: true });
    let directions = [];
    function draw(ms, expected) {
      clock += ms;
      directions.length = 0;
      fire(frames, undefined, clock);
      check(directions.join() === expected, "Unexpected Dusk cuts " + directions);
      counts(0, 1, 0);
    }
    draw(40, "");
    const idle = veil.toDataURL();
    span.click();
    directions = watchCuts(edge);
    draw(270, "1");
    const blade = document.querySelector(".sm-slash");
    const windup = blade.toDataURL();
    draw(186, "1");
    check(veil.toDataURL() !== idle && blade.toDataURL() !== windup, "Frozen Dusk canvas");
    span.click();
    draw(460, "1,-1");
    draw(1201, "");
    check(!blade.isConnected && !blade.width, "Expired slash retained its surface");
    span.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    directions = watchCuts(edge);
    draw(100, "1");
    for (let n = 0; n < 6; n++) span.click();
    draw(300, "-1,1,-1,1");
    delete performance.now;
  }

  function testSharedDusk() {
    const spans = Array.from({ length: 9 }, () => {
      appendLine("[[fx:fx_shadowmourne]]Shadowmourne[[/fx]]", "logLineTurn");
      const span = logDiv.lastElementChild.querySelector(".fx");
      visible(span, true);
      return span;
    });
    const paints = [];
    const prototype = CanvasRenderingContext2D.prototype;
    const put = prototype.putImageData;
    prototype.putImageData = function (...args) {
      paints.push(this.canvas);
      return put.apply(this, args);
    };
    try {
      const draw = now => {
        paints.length = 0;
        for (const span of spans) fire(frames, undefined, now);
      };
      const now = performance.now();
      draw(now + 40);
      const shared = paints[0];
      check(paints.length === 1 && !shared.isConnected, "Idle smoke rendered per name");
      const pixels = span => span.querySelector(".sm-veil").toDataURL();
      check(new Set(spans.map(pixels)).size === 1, "Idle smoke differs");
      const [first, second] = spans;
      first.click();
      draw(performance.now() + 460);
      check(paints.length === 2 && paints.includes(shared) && paints.includes(first.querySelector(".sm-veil")) &&
        pixels(first) !== pixels(second), "Slash leaked to idle smoke");
      draw(performance.now() + 1300);
      draw(performance.now() + 1400);
      check(paints.length === 1 && pixels(first) === pixels(second), "Slash did not rejoin idle smoke");
      visible(first, false);
      check(shared.width > 0, "One hidden name freed another name's smoke");
      disposeLegendaryFx(logDiv);
      check(!shared.width, "Shared smoke survived its last user");
      counts(0, 0, 0);
    } finally {
      prototype.putImageData = put;
      logDiv.replaceChildren();
    }
  }

  function testSharedDragonwrath() {
    const staff = `[[fx:fx_dragonwrath]]${orangeItems[1]}[[/fx]]`;
    for (let i = 0; i < 3; i++) appendLine(staff, "logLineTurn");
    const spans = [...logDiv.querySelectorAll(".fx_dragonwrath")];
    spans.forEach(span => visible(span, true));
    counts(0, 1, 0);
    fire(frames);
    fire(frames);
    counts(0, 1, 0);
    check(spans.length === 3 && spans.every(span => span.querySelectorAll(".arcane-orb").length === 4),
      "Lost Dragonwrath orbs while sharing frames");
    const layers = [...logDiv.querySelectorAll("canvas.arcane-trail")];
    if (devicePixelRatio === 1 && "filter" in (window.CanvasRenderingContext2D?.prototype || {})) {
      check(layers.length === 12 && layers.every(c => c.width && c.height), "Missing shared trails");
    }
    visible(spans[0], false);
    fire(frames);
    check(layers.every(c => !c.width && !c.isConnected), "Retained unused Dragonwrath layers");
    check(spans[1].querySelector(".trail-segment").getAttribute("d")?.includes("L"),
      "Did not resume vector trails");
    disposeLegendaryFx(logDiv);
    logDiv.replaceChildren();
    counts(0, 0, 0);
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
      ["fx_shadowmourne", "canvas.sm-veil", 0, 1, 0],
    ];
    for (const [index, [id, overlay, i, f, d]] of cases.entries()) {
      const name = orangeItems[index];
      const source = `[[fx:${id}]]${name}[[/fx]]`;
      const slot = index === 1 ? enemyWeapon : friendlyWeapon;
      setFriendlyItemLabel(slot, source);
      const span = slot.querySelector(".fx");
      check(slot.dataset.tipItem === name && slot.classList.contains("log-item-orange"), "Legendary metadata");
      check(getComputedStyle(span).cursor === "help", name + " must keep the equipped item help cursor");
      const listeners = new Set();
      const add = span.addEventListener.bind(span), remove = span.removeEventListener.bind(span);
      span.addEventListener = (type, fn) => { if (type === "click") listeners.add(fn); add(type, fn); };
      span.removeEventListener = (type, fn) => { if (type === "click") listeners.delete(fn); remove(type, fn); };
      // Also when the name wraps, the bolts reach past every line of it.
      if (i) {
        const reach = span.querySelector(".fx-thunderfury-overlay").getBoundingClientRect();
        const lines = [...span.firstElementChild.getClientRects()];
        check(lines.length > 1 && lines.every(line => reach.left < line.left && reach.right > line.right &&
          reach.top < line.top && reach.bottom > line.bottom), "Bolts miss part of a wrapped name");
      }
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
        } else if (id === "fx_shadowmourne") {
          testDusk(span);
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
        check(!listeners.size && !document.querySelector(".sm-slash") && [...span.querySelectorAll("canvas")].every(canvas => !canvas.width),
          "Suspended listener or canvas storage");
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
        check(disposed === span.outerHTML && !listeners.size && !watched.size && !span.querySelector(overlay) && !span.querySelector("canvas"),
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
      const style = getComputedStyle(logged);
      check(style.cursor === getComputedStyle(logDiv).cursor && style.userSelect !== "none",
        name + " must keep the combat log text cursor");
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
    testSharedDragonwrath();
    testSharedDusk();
    testHistory();
    testLogSync();
    testSnapshotRecovery();
    testLiveRecovery(hidePage);
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const result = document.createElement("pre");
    try {
      await test();
      result.textContent = "PASS — legendary animation lifecycle, bounded browser history and combat log recovery";
    } catch (error) {
      result.textContent = "FAIL — " + error.stack;
    }
    document.body.replaceChildren(result);
  });
})();
