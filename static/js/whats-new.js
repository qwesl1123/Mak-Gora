// Draws the What's new page from whats-new-data.js. Every text goes in as text, never as markup.
(() => {
  "use strict";
  const root = document.getElementById("whatsNew"), updates = window.WHATS_NEW || [], labels = window.WHATS_NEW_LABELS;
  if (!root) return;

  const el = (tag, name, ...kids) => {
    const node = document.createElement(tag);
    if (name) node.className = name;
    node.append(...kids.flat().filter(kid => kid != null && kid !== "" && kid !== false));
    return node;
  };
  const slug = text => text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const inside = (...kids) => el("div", "wn-in", ...kids);

  // A broken stone edge along the top of a band, the same one on every visit.
  function breakEdge(band, seed) {
    const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const points = [];
    for (let x = 0; x < 100; x += 0.7 + rand() * 3.4) points.push(`${x.toFixed(2)}% ${(rand() ** 1.6 * 15).toFixed(1)}px`);
    band.style.clipPath = `polygon(${points.join(",")},100% ${(rand() * 9).toFixed(1)}px,100% 100%,0 100%)`;
  }

  const lines = list => el("ul", "wn-lines" + (list.length > 1 ? " many" : ""), list.map(line => el("li", "", line)));
  const facts = list => el("dl", "wn-facts", list.map(([name, value]) => el("div", "", el("dt", "", name), el("dd", "", value))));

  function ability({ name, cost, wait, text }) {
    const price = el("div", "wn-cost");
    if (cost === "Free") price.append(labels.free);
    else price.append(el("b", "", /^\d+$/.test(cost) ? `${cost} ${labels.resource}` : cost));
    price.append(", ", wait ? `${labels.cooldown} ${wait}` : labels.noCooldown);
    return el("div", "wn-ability", el("h4", "", name), price, el("p", "", text));
  }

  function changes(list) {
    const cell = (name, text, label) => {
      const td = el("td", name, text);
      if (label) td.dataset.label = label;
      return td;
    };
    return el("table", "wn-changes",
      el("thead", "", el("tr", "", labels.changes.map(text => el("th", "", text)))),
      el("tbody", "", list.map(({ name, who, what, was, now }) => {
        const title = cell("name", name);
        if (who) title.style.color = `var(--${who})`;
        return el("tr", "", title, cell("what", what), cell("was", was, labels.changes[2]), cell("now", now, labels.changes[3]));
      })));
  }

  function harvest({ base, rows, after }) {
    const top = Math.max(...rows.map(row => row[1]));
    const turns = el("ol", "wn-turns", rows.map(([turn, share, value], i) => {
      const soul = el("div", "wn-soul");
      soul.style.setProperty("--share", (share / top) * 100);
      soul.style.setProperty("--i", i);
      return el("li", "", el("div", "wn-pillar", soul), el("strong", "", `+${share}%`), el("span", "", turn), el("span", "", `${value} ${labels.attack}`));
    }));
    return el("div", "wn-harvest",
      el("div", "", turns, el("p", "wn-hint", base)),
      el("div", "wn-bane", el("h3", "", after[0]), el("p", "", after[1])));
  }

  // Two bars that even out, as they do at the end of a turn, then start over.
  function linked({ owner, totem, from, to, max }) {
    const bar = (name, kind, before) => {
      const fill = el("i"), value = el("b", "", "");
      return { fill, value, node: el("div", "", el("div", "wn-bar-name", el("span", "", name, el("small", "", `${labels.from} ${before} ${labels.hp}`)), value), el("div", `wn-bar ${kind}`, fill)) };
    };
    const a = bar(owner, "", from[0]), b = bar(totem, "totem", from[1]);
    const space = "http://www.w3.org/2000/svg", flow = document.createElementNS(space, "svg");
    flow.setAttribute("class", "wn-flow");
    flow.setAttribute("viewBox", "0 0 400 74");
    flow.setAttribute("preserveAspectRatio", "none");
    flow.setAttribute("aria-hidden", "true");
    // Water from the end of the totem's bar to the end of the Shaman's.
    const streams = Array.from({ length: 11 }, (_, i) => {
      const path = document.createElementNS(space, "path"), x = 372 - i * 9, y = 226 - i * 11, bend = ((i * 5) % 7) * 4;
      path.setAttribute("d", `M${x} 74 C${x + 8 - bend} ${28 + bend} ${y + 30 + bend} ${46 - bend} ${y} 0`);
      path.style.strokeWidth = 1 + ((i * 3) % 4) * 0.9;
      flow.append(path);
      return path;
    });
    const node = el("div", "wn-link", a.node, flow, b.node);
    const smooth = x => { x = Math.max(0, Math.min(1, x)); return x * x * (3 - 2 * x); };
    const show = share => {
      [a, b].forEach((it, i) => {
        const hp = from[i] + (to[i] - from[i]) * share;
        it.fill.style.transform = `scaleX(${hp / max[i]})`;
        it.value.textContent = `${Math.round(hp)} ${labels.hp}`;
      });
    };
    show(1);
    let frame = 0, start = 0;
    const play = now => {
      frame = requestAnimationFrame(play);
      start ||= now;
      const t = ((now - start) / 1000) % 6.4;
      show(smooth((t - 1.4) / 1.3) * (1 - smooth((t - 5.9) / 0.4)));
      streams.forEach((path, i) => {
        path.style.strokeDashoffset = 120 - (t - 1.05 - ((i * 4) % 11) * 0.05) * 260;
        path.style.opacity = smooth((t - 1.1) / 0.3) * (1 - smooth((t - 2.5) / 0.4)) * (0.45 + 0.55 * ((i * 37) % 10) / 10);
      });
    };
    new IntersectionObserver(([entry]) => {
      cancelAnimationFrame(frame);
      frame = 0;
      if (entry.isIntersecting) { start = 0; frame = requestAnimationFrame(play); }
    }).observe(node);
    return node;
  }

  // ── Legendary names wear the same effect as in the duel ───────────────────
  const legendary = {
    shadowmourne: { name: "fx_shadowmourne", mount: () => (typeof mountShadowmourneFx === "function" ? mountShadowmourneFx : null) },
  };
  function wear(span, kind) {
    const mount = legendary[kind]?.mount();
    if (!mount) return false;
    span.className = `fx ${legendary[kind].name}`;
    span.tabIndex = 0;
    span.setAttribute("role", "button");
    let run = null, effect = null, seen = false;
    // The effect files look for this name, as on the duel page.
    window.legendarySizes ||= new ResizeObserver(entries => entries.forEach(({ target }) => target.fxResize?.()));
    span.fxResize = () => run?.current() && effect.resize();
    span.addEventListener("click", event => run?.current() && effect.click(event, run));
    const sync = () => {
      const on = seen && !document.hidden;
      if (on && !run) {
        effect ||= mount(span);
        const mine = (run = { frame: null, current: () => run === mine });
        effect.start(mine);
      } else if (!on && run) {
        cancelAnimationFrame(run.frame);
        run = null;
        effect.stop();
      }
    };
    new IntersectionObserver(([entry]) => { seen = entry.isIntersecting; sync(); }).observe(span);
    document.addEventListener("visibilitychange", sync);
    return true;
  }

  // ── One part of an expansion, one band ────────────────────────────────────
  function part(data, id, seed) {
    const band = el("section", "wn-band");
    band.id = id;
    if (data.ground) band.style.background = data.ground;
    if (data.color) band.style.setProperty("--tint", data.color);
    const heading = el("h2", "", data.title);
    if (data.color) heading.style.color = data.color;
    const words = el("div", "", data.kicker && el("p", "wn-kicker", data.kicker), heading,
      [data.text ?? []].flat().map(text => el("p", "wn-text", text)));
    if (data.legendary) {
      const span = el("span", "", data.title);
      if (wear(span, data.legendary)) {
        band.classList.add("wn-legendary");
        heading.replaceChildren(span);
        words.append(el("p", "wn-hint", labels.swing));
      }
    }
    if (data.facts) words.append(facts(data.facts));
    const side = data.steps
      ? el("ol", "wn-steps", data.steps.map(([name, text]) => el("li", "", el("b", "", name), text)))
      : data.link ? linked(data.link) : null;
    const body = inside(el("div", "wn-lead" + (side ? " two" : ""), words, side));
    if (data.harvest) body.append(harvest(data.harvest));
    if (data.groups) body.append(el("div", "wn-groups", data.groups.map(group =>
      el("div", "wn-group", el("h3", "", group.name), group.abilities.map(ability)))));
    if (data.notes) body.append(el("div", "wn-notes", data.notes.map(([name, text]) => [el("h3", "", name), el("p", "", text)]).flat()));
    if (data.changes) body.append(changes(data.changes));
    if (data.lines) body.append(lines(data.lines));
    if (data.end) body.append(el("p", "wn-last", data.end));
    band.append(body);
    breakEdge(band, seed);
    return band;
  }

  function hero(data, first) {
    const canvas = el("canvas", "wn-ground");
    canvas.setAttribute("aria-hidden", "true");
    const name = el(first ? "div" : "h2", ""), number = el("p", "wn-number", data.number, data.date && el("span", "", data.date));
    const box = el("header", "wn-hero", canvas, first && el("h1", "", labels.title), name, number, data.intro && el("p", "wn-intro", data.intro));
    // Sizes are known only once it stands on the page.
    queueMicrotask(() => {
      window.expansionFx?.ground(canvas, data);
      if (window.expansionFx) window.expansionFx.title(name, { ...data, stack: true });
      else name.textContent = data.name;
    });
    return box;
  }

  const expansions = updates.filter(update => update.expansion), small = updates.filter(update => !update.expansion);
  expansions.forEach((data, i) => {
    const key = slug(data.name), parts = (data.parts || []).map((it, j) => [it, `${key}-${slug(it.title)}`, 4099 + i * 131 + j * 977]);
    const bands = parts.map(it => part(...it));
    const top = hero(data, !i);
    if (!i) {
      const jump = el("nav", "wn-jump", parts.map(([it, id]) => {
        const link = el("a", "", it.title);
        link.href = `#${id}`;
        return link;
      }));
      if (updates.length > 1) {
        const link = el("a", "", labels.earlier);
        link.href = expansions[1] ? `#${slug(expansions[1].name)}` : "#earlier-updates";
        jump.append(link);
      }
      top.append(jump);
      root.append(top, ...bands);
    } else {
      top.append(el("p", "wn-open", labels.showAll));
      const old = el("details", "wn-old", el("summary", "", top), ...bands);
      old.id = key;
      root.append(old);
    }
  });

  const ledger = el("section", "wn-band wn-ledger", inside(
    small.length ? el("h2", "", labels.earlier) : null,
    small.map(data => el("article", "wn-entry",
      el("p", "wn-number", data.number, data.date && el("span", "", data.date)),
      el("div", "", el("h3", "", data.name), lines(data.lines))))));
  ledger.id = "earlier-updates";
  ledger.style.background = "#0f0a08";
  const home = el("a", "", labels.home);
  home.href = "/";
  ledger.firstChild.append(el("p", "wn-end", home));
  breakEdge(ledger, 77713);
  root.append(ledger);

  // The browser looked for the address's #part before the page was drawn.
  if (location.hash.length > 1) document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView();
})();
