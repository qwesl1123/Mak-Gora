// One already-sequenced live turn. The socket cursor never waits for presentation.
function createLogPlayback(mount, extend, applyCue, flush) {
  let active = null;
  // A page still using the previous template can load this script during deployment.
  flush ??= (entries, partial) => {
    if (partial) extend(partial.line, partial.parts);
    for (const { line } of entries) mount(line);
  };

  // The renderer has already escaped the text and stamped names, FX, hits and
  // tooltips. Move those nodes intact and split only their plain-text siblings.
  const words = /\s*(?:Roll d\d+ = \d+|Critical (?:hit|heal)!|Hit \d+:|(?:Gains |grants )?\d+(?:\/\d+|%)? (?:HP|absorb|mana|energy|rage|runic power|turns?|stacks?|healing)\b|\S+)[.,!?;:]?/gi;
  function unitsFor(line) {
    const units = [];
    let space = "";
    function add(content, hit = false) {
      const unit = document.createElement("span");
      unit.className = hit ? "log-hit" : "log-word";
      if (typeof content === "string" && /^Roll d\d+ = /.test(content)) unit.classList.add("log-roll");
      unit.append(content);
      units.push({ space, unit, hit });
      space = "";
    }
    for (const node of Array.from(line.childNodes)) {
      if (node.nodeType === Node.ELEMENT_NODE) {
        add(node, node.matches(".log-damage, .log-heal"));
        continue;
      }
      let text = node.data;
      const last = units.at(-1)?.unit;
      if (last) {
        const suffix = last.firstElementChild?.matches(".log-damage")
          ? /^ damage\b[.,!?;:]?/.exec(text)
          : /^(?:\(you\))?(?:['’]s)?[.,!?;:]?/.exec(text);
        if (suffix?.[0]) {
          last.append(suffix[0]);
          text = text.slice(suffix[0].length);
        }
      }
      for (const [part] of text.matchAll(words)) {
        const word = part.trimStart();
        space += part.slice(0, part.length - word.length);
        add(word);
      }
      space += text.match(/\s*$/)[0];
    }
    if (space && units.length) units.at(-1).unit.append(space);
    return units;
  }

  function* reveal(run) {
    for (const { line, cues = [] } of run.lines) {
      if (run.skip) {
        run.rest.push({ line });
        continue;
      }
      if (line.matches(".logLineSystem, .logLineOutcome") || line.querySelector(".log-summary")) {
        mount(line);
        continue;
      }
      line.classList.add("log-playing");
      if (line.matches(".log-reminder, .logLineTurnHeader")) {
        mount(line);
        cues.forEach(applyCue);
        yield line.matches(".log-reminder") ? 750 : 330;
        continue;
      }
      let end = 0, nextCue = 0, hold = 0;
      const units = unitsFor(line);
      line.replaceChildren();
      if (!units.length) mount(line);
      for (const [index, { space, unit, hit }] of units.entries()) {
        if (run.skip) {
          // Keep the mounted prefix and its live FX. Commit the suffix with
          // all untouched lines before settling the authoritative snapshot.
          run.partial = { line, parts: units.slice(index).flatMap(part => [part.space, part.unit]) };
          break;
        }
        if (index === 0) {
          line.append(space, unit);
          mount(line);
        } else {
          extend(line, [space, unit]);
        }
        // Use the same reveal step as the text, including grouped tips and hits.
        if (nextCue < cues.length) {
          end += Array.from(space + unit.textContent).length;
          // A cue may answer with a pause in ms, so that the next words wait for its effect.
          while (nextCue < cues.length && cues[nextCue].end <= end) hold = Math.max(hold, applyCue(cues[nextCue++]) || 0);
        }
        // As in v4, the line break replaces the last component's delay.
        const delay = hit ? 350 : unit.textContent.endsWith(".") ? 220 : 95;
        yield Math.max(index === units.length - 1 ? 470 : delay, hold);
        hold = 0;
      }
    }
    if (run.skip) flush(run.rest, run.partial);
    // Authoritative turn boundary, independent of the cosmetic cleanup delay.
    run.complete(run.skip);
  }

  function finish() {
    const run = active;
    if (!run) return;
    active = null;
    clearTimeout(run.timer);
    run.skip = true;
    run.rest = [];
    for (const { line } of run.lines) line.classList.remove("log-playing");
    run.steps.next(); // Commit the rest without scheduling or starting more effects.
  }

  function play(lines, complete) {
    const run = active = { lines, complete, skip: false };
    run.steps = reveal(run);
    function advance() {
      if (active !== run) return;
      const step = run.steps.next();
      // Allow the last glint/impact to settle even when no further row arrives.
      if (step.done) run.timer = setTimeout(() => { if (active === run) finish(); }, 850);
      else run.timer = setTimeout(advance, step.value);
    }
    advance();
  }

  document.addEventListener("visibilitychange", () => { if (document.hidden) finish(); });
  window.addEventListener("pagehide", finish);
  return { play, finish };
}
