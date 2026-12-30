/* Loaded after the duel renderers. Keep the production DOM, socket and click handlers. */
(() => {
  const phones = matchMedia("(max-width: 600px)");
  let teardown;

  function enable() {
    const controller = new AbortController();
    const { signal } = controller;
    const viewport = window.visualViewport;
    const championTip = document.getElementById("mkgChampionTip");
    // flipCard's one-shot listener must receive the 650ms transform end, even
    // when a shorter bar or touch-hover transition finishes during the flip.
    document.querySelectorAll(".card-face").forEach(face => {
      face.addEventListener("transitionend", event => event.stopPropagation(), { signal });
    });

    const panels = [
      [".main-grid > .panel > .panel-header", logDiv, "Combat Chronicle"],
      [".cooldown-title", cooldownTracker, "Cooldown Tracker"],
      [".chat-header", chatBox, "Chat"],
      [".controls", document.getElementById("commandHelp"), "Command help"],
    ];

    // Reflowing text or opening an adjacent panel can move the last line offscreen.
    // Follow it only for readers who were already at the end.
    for (const history of [logDiv, chatBox]) {
      const atEnd = () => history.scrollHeight - history.clientHeight - history.scrollTop < 2;
      let following = atEnd();
      history.addEventListener("scroll", () => { following = atEnd(); }, { signal });
      const observer = new ResizeObserver(() => {
        if (following) history.scrollTop = history.scrollHeight;
      });
      observer.observe(history);
      signal.addEventListener("abort", () => observer.disconnect());
    }

    const toggles = panels.map(([selector, panel, label]) => {
      const help = panel.id === "commandHelp";
      const button = document.createElement("button");
      button.type = "button";
      button.className = help ? "help-toggle" : "panel-toggle";
      button.setAttribute("aria-controls", panel.id);
      function update(expanded) {
        button.setAttribute("aria-expanded", String(expanded));
        button.setAttribute("aria-label", (expanded ? "Collapse " : "Expand ") + label);
        button.textContent = expanded ? "−" : help ? "?" : panel === cooldownTracker ? "⌄" : "⤢";
      }
      update(false);
      button.addEventListener("click", () => {
        const expanded = panel.classList.toggle("expanded");
        update(expanded);
        if (expanded) panel.scrollIntoView({ block: "nearest" });
        else document.querySelector(".container").scrollIntoView({ block: "nearest" });
      }, { signal });
      document.querySelector(selector).append(button);
      return button;
    });

    let target, tip, targetTop;
    function dismiss() {
      observer.disconnect();
      hideItemTip();
      championTips.hide();
      if (tip) {
        tip.classList.remove("tip-visible");
        tip.style.removeProperty("--tip-space");
        tip.style.removeProperty("--visible-width");
        tip.style.removeProperty("left");
        tip.style.removeProperty("top");
      }
      target = tip = null;
    }

    // Snapshots replace names and rows, but reuse equipment slot elements.
    const observer = new MutationObserver(changes => {
      if (!target.isConnected || target.closest(".card-inner.is-animating") ||
          changes.some(change => change.target === target)) dismiss();
      // A pet that comes or goes moves the rows below it.
      else if (target.closest(".pet-row") && Math.abs(target.getBoundingClientRect().top - targetTop) >= 1) position();
    });

    function position() {
      if (!target) return;
      const rect = target.getBoundingClientRect();
      targetTop = rect.top;
      const left = viewport?.offsetLeft || 0;
      const top = viewport?.offsetTop || 0;
      const width = viewport?.width || innerWidth;
      const height = viewport?.height || innerHeight;
      const crest = tip === championTip ? 20 : 0;
      const above = rect.top - top;
      const below = top + height - rect.bottom;
      const available = Math.max(above, below) - crest - 22;
      tip.style.setProperty("--visible-width", width + "px");
      tip.style.setProperty("--tip-space", Math.max(32, available) + "px");
      const x = rect.left + (rect.width - tip.offsetWidth) / 2;
      const y = below >= above ? rect.bottom + crest + 6 : rect.top - tip.offsetHeight - 6;
      tip.style.left = clamp(x, left + 10, left + width - tip.offsetWidth - 10) + "px";
      tip.style.top = clamp(y, top + crest + 6, top + height - tip.offsetHeight - 6) + "px";
    }

    function show(el, event) {
      const data = el.dataset;
      const name = el.textContent.trim();
      if (el.matches(".doc-icon-tip")) {
        tip = el.querySelector(".doc-icon-tooltip");
        tip.classList.add("tip-visible");
      } else if (el.matches(".champion-name-class")) {
        tip = championTip;
        championTips.show(friendlyLabel.contains(el) ? "you" : "enemy", event);
      } else {
        tip = mkgTooltip;
        if (data.tipItem) showItemTip(data.tipItem, event);
        else if (data.tipAbility) {
          const abilityClass = [...el.classList].find(c => c.startsWith("log-ability-"));
          showAbilityTip(data.tipAbility, abilityClass, event);
        } else if (data.tipPet) showPetTip(data.tipPet, event);
        else if (data.tipEffectName) showEffectTip(el, event);
        else if (el.matches(".pet-name-line strong")) showPetTip(name, event);
        else showItemTip(name, event);
      }
      if (!tip.classList.contains("tip-visible")) return;
      target = el;
      if (logDiv.contains(el)) activeLogTip = { target: el, dismiss };
      tip.querySelector(".tip-inner")?.scrollTo(0, 0);
      position();
      observer.observe(document.body, { childList: true, subtree: true });
      const card = el.closest(".card-inner");
      if (card) observer.observe(card, { attributeFilter: ["class"] });
    }

    // Use the native click after a tap. Compatibility hover events would otherwise
    // reopen or hide the same tooltip. Never synthesize a second legendary click.
    const hoverRoots = ".stat-title, .stat-row strong, #log, .effects-scroll";
    function ignoreHover(event) {
      if (event.target.closest?.(hoverRoots)) event.stopPropagation();
    }
    for (const type of ["mouseover", "mouseout", "mouseenter", "mouseleave", "mousemove"]) {
      document.addEventListener(type, ignoreHover, { capture: true, signal });
    }
    const targets = [
      ".champion-name-class", "[data-tip-item]", "[data-tip-ability]", "[data-tip-pet]",
      "[data-tip-effect-name]", ".pet-name-line strong", ".doc-icon-tip", ".doc-item-name",
      '#log [class^="log-item-"]', "#log .fx",
    ].join(",");
    // Delegate on body: WebKit can omit clicks on plain text with a document-only listener.
    document.body.addEventListener("click", event => {
      if (tip?.contains(event.target)) return;
      // Let the whole compact row act as a touch target for its existing label.
      const row = event.target.closest(".stat-title, .stat-row, .effect-row, .pet-row");
      const el = row ? row.querySelector(targets) : event.target.closest(targets);
      const previous = target;
      dismiss();
      if (row?.matches('[aria-haspopup="dialog"]')) return;
      if (el && el !== previous) show(el, event);
    }, { signal });
    document.addEventListener("scroll", event => {
      // Trimming can scroll the log while the tapped label stays in place.
      if (event.target === logDiv && activeLogTip &&
          Math.abs(target.getBoundingClientRect().top - targetTop) < 1) return;
      if (target && !tip.contains(event.target)) dismiss();
    }, { capture: true, signal });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape") dismiss();
    }, { signal });

    function resize() {
      position();
      const input = document.activeElement;
      if (!viewport || !input.matches("#commandInput, #chatInput")) return;
      const bottom = input.getBoundingClientRect().bottom;
      const overlap = bottom + 8 - viewport.height - viewport.offsetTop;
      if (overlap > 0) window.scrollBy(0, overlap);
    }
    window.addEventListener("resize", resize, { signal });
    viewport?.addEventListener("resize", resize, { signal });
    viewport?.addEventListener("scroll", position, { signal });
    dismiss();
    return () => {
      controller.abort();
      dismiss();
      toggles.forEach(button => button.remove());
      panels.forEach(([, panel]) => panel.classList.remove("expanded"));
    };
  }

  function sync() {
    teardown?.();
    teardown = phones.matches ? enable() : null;
  }
  phones.addEventListener("change", sync);
  sync();
})();
