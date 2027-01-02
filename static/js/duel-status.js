// Champion status transitions. A short canvas drawing covers the status text while it
// changes. A new status needs a line in `styles`. A new effect needs an entry in
// `statusEffects`, here or in a file of its own like duel-status-water.js.
(() => {
  // Status text to effect.
  const styles = new Map([
    ["STUNNED", "pulse"], ["CYCLONED", "pulse"], ["IMMUNE", "pulse"], ["GUARDED", "pulse"],
    ["KNOCKED BACK", "pulse"],
    ["FROZEN", "ice"], ["FEARED", "terror"], ["STEALTHED", "water"], ["MINDGAMED", "mind"],
    ["EMPOWERED", "embers"], ["BEAR FORM", "impact"], ["CAT FORM", "sever"],
    ["MOONKIN FORM", "sweep"], ["TREE FORM", "sweep"], ["UNDEAD", "grave"],
    ["BLINKED", "wraith"], ["TELEPORTED", "wraith"], ["DISENGAGED", "wraith"],
  ]);
  const clamp = x => Math.max(0, Math.min(1, x));
  const smooth = x => { x = clamp(x); return x * x * (3 - 2 * x); };
  const rand = x => { const a = Math.sin(192.31 * x + 1.284) * 8321.186; return a - Math.floor(a); };
  function mix(a, b, p) {
    return "#" + [1, 3, 5].map(i => {
      const first = parseInt(a.slice(i, i + 2), 16);
      const second = parseInt(b.slice(i, i + 2), 16);
      return Math.round((1 - p) * first + p * second).toString(16).padStart(2, "0");
    }).join("");
  }

  // What an effect is:
  //   units                  font size the drawing is written in, with 0,0 mid-word
  //   enter, leave, uncover  seconds. "uncover" is an exit that brings back the form underneath
  //   color                  a fixed color, if it does not take the caster's class color
  //   fade(t, act)           opacity of the real text, then of the canvas over it
  //   prepare(c, line)       measures the word once and returns draw(t, act)
  const crossfade = text => [text, 1 - text];
  const uncovered = t => smooth((t - .1) / .22);
  // The two reference renderers keep their own coordinate systems and demo clocks:
  // classic() leaves at 2.16 seconds, special() at 2.30.
  const simple = (mode, enter, color) => ({
    units: 19, enter, leave: .91, uncover: .32, color,
    fade: (t, act) => crossfade(act === "enter" ? 0 : act === "leave" ? smooth((t - .77) / .14) : uncovered(t)),
    prepare(c, { word, col, base, spacing, sy }) {
      const draw = classic(c, word, mode, col, base, spacing, sy);
      return (t, act) => act === "enter" ? draw(t, -1) : draw(t + 2.16, t);
    },
  });
  // The detailed drawings hold their texture, so the real text returns as they settle.
  const detailed = mode => ({
    units: 31, enter: 1.46, leave: 1.01, uncover: .32,
    fade: (t, act) => crossfade(act === "enter" ? smooth((t - 1.18) / .28) : act === "leave" ? smooth((t - .84) / .17) : uncovered(t)),
    prepare(c, { col, base, spacing, sy }) {
      const draw = special(c, mode, col, base, spacing, sy);
      return (t, act) => act === "enter" ? draw(t, -1) : draw(t + 2.30, t);
    },
  });
  window.statusEffects = {
    pulse: simple("pulse", 1.30), sweep: simple("sweep", 1.15), impact: simple("impact", .99),
    sever: simple("sever", .88), wraith: simple("wraith", .86), embers: simple("embers", 1.40, "#f48cba"),
    ice: detailed("ice"), terror: detailed("terror"),
  };

  const shown = new WeakMap();
  const active = new Map();
  function stop(element) {
    const run = active.get(element);
    if (!run) return;
    active.delete(element);
    cancelAnimationFrame(run.frame);
    run.canvas.remove();
    element.style.removeProperty("opacity");
  }

  function stopAll() {
    active.forEach((_, element) => stop(element));
  }
  document.addEventListener("visibilitychange", () => { if (document.hidden) stopAll(); });
  window.addEventListener("pagehide", stopAll);
  window.addEventListener("resize", stopAll);

  function visible(element) {
    if (document.hidden || !element.isConnected || element.closest(".flipped, .is-animating")) return false;
    const rect = element.getBoundingClientRect();
    return rect.width && rect.bottom > 0 && rect.top < innerHeight && rect.left < innerWidth && rect.right > 0;
  }

  // Measure the outgoing text before replacing it. The DOM always owns the
  // current value, even while a temporary, non-interactive canvas is visible.
  window.renderStatusTransition = (element, { status, effects, label, phase }, update) => {
    const previous = shown.get(element);
    const word = label.toUpperCase();
    const next = {
      word, mode: status?.blink_like ? "wraith" : styles.get(word),
      source: status?.source_class_id, effects: effects || [],
    };
    shown.set(element, next);
    const unchanged = previous?.word === word && previous.source === next.source;
    if (!unchanged || phase === "instant") stop(element);
    if (unchanged || (phase !== "cue" && phase !== "boundary") || !visible(element)) {
      update();
      return;
    }
    // Flare uncovers the existing Cat Form. Shifting out of Prowl applies a
    // new form in the same cue, even though its priority is lower than stealth.
    const restoring = status && previous?.effects.some(effect =>
      effect.id === status.id && effect.source_class_id === next.source && effect.display?.label === label);
    const exit = previous?.mode && (!next.mode || restoring);
    const effect = exit ? previous : next;
    if (!effect.mode || (!exit && phase !== "cue")) {
      update();
      return;
    }
    if (!exit) update();
    try {
      animate(element, effect, !exit ? "enter" : next.mode ? "uncover" : "leave");
    } catch (error) {
      // Canvas readback can be unavailable. Keep the cue and log advancing.
      stop(element);
      console.warn("Status transition unavailable", error);
    } finally {
      if (exit) update();
    }
  };

  function animate(element, { mode, source, word }, act) {
    const effect = statusEffects[mode];
    const css = getComputedStyle(element);
    const col = effect.color || css.getPropertyValue("--" + source + "-color").trim();
    if (!/^#[0-9a-f]{6}$/i.test(col)) return;
    const base = css.getPropertyValue(element.classList.contains("stealthed") ? "--rogue-color" : "--text-light").trim();
    const row = element.parentElement;
    const rect = element.getBoundingClientRect();
    const bounds = row.getBoundingClientRect();
    const card = row.closest(".card-front").getBoundingClientRect();
    const left = row.firstElementChild.getBoundingClientRect().right;
    const size = parseFloat(css.fontSize);
    const pad = Math.min(size * 2, rect.top - card.top);
    const width = card.right - left - 2;
    const height = rect.height + pad + Math.min(size * 2, card.bottom - rect.bottom - 2);
    if (width <= 0 || height <= 0) return;
    const canvas = document.createElement("canvas");
    const c = canvas.getContext("2d");
    if (!c) return;
    const dpr = Math.min(3, window.devicePixelRatio || 1);
    canvas.width = Math.ceil(width * dpr);
    canvas.height = Math.ceil(height * dpr);
    canvas.setAttribute("aria-hidden", "true");
    canvas.dataset.transition = mode;
    canvas.dataset.phase = act === "enter" ? "enter" : "exit";
    // Fade only the overshoot, keeping trails off the label and card edge.
    const fadeLeft = Math.min(size, rect.left - left);
    const fadeRight = Math.min(size, card.right - rect.right - 2);
    Object.assign(canvas.style, {
      position: "absolute", pointerEvents: "none",
      left: left - bounds.left + "px", top: rect.top - bounds.top - row.clientTop - pad + "px",
      width: width + "px", height: height + "px",
      maskImage: `linear-gradient(to right, transparent, black ${fadeLeft}px,
                  black calc(100% - ${fadeRight}px), transparent)`,
    });

    const scale = size / effect.units;
    const spacing = parseFloat(css.letterSpacing) / scale || 0;
    // Browsers round these at the real size, so measure there and not in units.
    c.font = css.fontWeight + " " + size + "px " + css.fontFamily;
    const { fontBoundingBoxAscent: ascent, fontBoundingBoxDescent: descent } = c.measureText(word);
    c.font = css.fontWeight + " " + effect.units + "px " + css.fontFamily;
    const range = document.createRange();
    range.selectNodeContents(element);
    const boxes = [...range.getClientRects()];
    const words = boxes.length > 1 ? word.split(" ") : [word];
    const lines = boxes.map((box, i) => {
      const text = words[i] || "";
      const natural = [...text].reduce((sum, l) => sum + c.measureText(l).width + spacing, 0);
      const line = {
        word: text, col, base, spacing,
        // From the middle of the word down to its baseline, in units.
        foot: (ascent - descent) / 2 / scale,
        // Canvas pixels to a unit, and the middle of the word in canvas pixels.
        sx: dpr * (natural ? box.width / natural : scale), sy: dpr * scale,
        x: dpr * (box.left - left + box.width / 2), y: dpr * (box.top - rect.top + pad + box.height / 2),
      };
      return { ...line, draw: effect.prepare(c, line) };
    });
    const run = { canvas, frame: 0 };
    const start = performance.now();
    function paint(now) {
      if (active.get(element) !== run) return;
      const t = Math.max(0, now - start) / 1000;
      if (t >= effect[act] || !visible(element)) return stop(element);
      c.clearRect(0, 0, canvas.width, canvas.height);
      for (const line of lines) {
        c.save();
        c.setTransform(line.sx, 0, 0, line.sy, line.x, line.y);
        line.draw(t, act);
        c.restore();
      }
      [element.style.opacity, canvas.style.opacity] = effect.fade(t, act);
      run.frame = requestAnimationFrame(paint);
    }
    active.set(element, run);
    row.append(canvas);
    paint(start);
  }

  // Sample actual glyphs so the ash originates on the strokes.
  function stencil(c, letters, sizes, width) {
    const sheet = document.createElement('canvas'), w = Math.ceil(width + 4), h = 24;
    sheet.width = 2 * w;
    sheet.height = h * 2;
    let g = sheet.getContext('2d', { willReadFrequently: true });
    g.scale(2, 2);
    g.textBaseline = 'middle';
    g.textAlign = 'center';
    g.font = c.font;
    let x = (w - width) / 2;
    letters.forEach((l, i) => { g.fillText(l, x + sizes[i] / 2, h / 2); x += sizes[i]; });
    let px = g.getImageData(0, 0, 2 * w, h * 2).data, points = [], grain = [];
    for (let j = 0; j < h * 2; j++)
      for (let i = 0; i < w * 2; i++) {
        let n = j * w * 2 + i, v = px[4 * n + 3] / 255;
        if (!v)
          continue;
        let x = (i - w) / 2, y = (j - h) / 2;
        let r = rand(n + 62), u = x * .26 + y * .3;
        let crack = .5 + .17 * Math.sin(u) + .11 * Math.cos(x * .9 - y * .45) + .06 * Math.sin(x * 2.4 + y) + .16 * (r - .5);
        points.push({ n: n * 4, x, y, v, r, heat: .47 - y * .036 + (crack - .5) * .86, crack });
        if (i % 2 === 0 && j % 2 === 0)
          grain.push({ x, y, r, v, n });
      }
    return { sheet, g, w, h, points, grain, frame: g.createImageData(w * 2, h * 2) };
  }
  const heatRamp = ['#2d170f', '#542013', '#89200a', '#ca2708', '#ff4708', '#ff7512', '#ffb52a', '#ffe29b', '#ffefc2'].map(v => [1, 3, 5].map(i => parseInt(v.slice(i, i + 2), 16)));
  // MakGora-Status-v2. Split the demo clock at the entry and exit cues.
  function classic(c, word, mode, col, base, spacing, glowScale) {
    c.textAlign = 'center';
    c.textBaseline = 'middle';
    let letters = [...word], sizes = letters.map(l => c.measureText(l).width + spacing), width = sizes.reduce((x, y) => x + y, 0);
    const mask = mode === 'embers' ? stencil(c, letters, sizes, width) : null;
    const ink = [1, 3, 5].map(i => parseInt(base.slice(i, i + 2), 16));
    const text = (color = base, alpha = 1, glow = 0, scale = 1, x = 0, y = 0) => {
      if (alpha <= 0)
        return;
      c.save();
      c.globalAlpha = clamp(alpha);
      c.shadowColor = col;
      c.shadowBlur = glow * glowScale;
      c.fillStyle = color;
      c.translate(x, y);
      c.scale(scale, scale);
      let u = -width / 2;
      letters.forEach((l, k) => { c.fillText(l, u + sizes[k] / 2, 0); u += sizes[k]; });
      c.restore();
    };
    function aura(power, rx, ry, x = 0, y = 0) {
      if (power <= 0)
        return;
      c.save();
      c.globalAlpha = clamp(power);
      c.translate(x, y);
      c.scale(rx, ry);
      let g = c.createRadialGradient(0, 0, 0, 0, 0, 1);
      g.addColorStop(0, col);
      g.addColorStop(1, col + '00');
      c.fillStyle = g;
      c.fillRect(-1, -1, 2, 2);
      c.restore();
    }
    return (a, b) => {
      if (mode === "pulse") {
        let power = smooth(a / .15) * (1 - smooth((a - .12) / .47)) + .69 * smooth((a - .45) / .33) * (1 - smooth((a - .78) / .52));
        let alpha = smooth(a / .16) * (1 - smooth(b / .64)), p = power + .66 * smooth(b / .14) * (1 - smooth((b - .14) / .55));
        aura(p * .34, width * .77, 31);
        text(base, alpha);
        text(col, p * alpha, 10);
        text('#fff9e7', power * power * .86, 5);
      }
      else if (mode === "sweep") {
        let out = b >= 0, z = smooth((out ? b : a) / .69), edge = (z - .5) * (width + 28);
        c.save();
        c.beginPath();
        c.rect(out ? edge : -width, -30, out ? width : width + edge, 60);
        c.clip();
        text();
        text(col, 1 - smooth((a - .45) / .7), 5);
        let g = c.createLinearGradient(edge - 44, 0, edge + 44, 0);
        g.addColorStop(0, col + '00');
        g.addColorStop(.4, col);
        g.addColorStop(.5, '#fff');
        g.addColorStop(.6, col);
        g.addColorStop(1, col + '00');
        text(g, Math.min(1, Math.sin(z * Math.PI) * 5), 7);
        c.restore();
        let f = Math.sin(z * Math.PI);
        aura(.8 * f, 12, 26, edge);
        aura(.89 * f, 2, 22, edge);
        aura(.75 * f, 30, 2, edge, 7);
      }
      else if (mode === "impact") {
        if (b < 0) {
          let p = 1 - smooth(a / .21), shock = clamp((a - .145) / .58), pop = Math.sin(shock * 3.14159);
          text(col, .75 * pop, 5, 1 + .19 * shock, 0, -7 * shock);
          text(col, .55 * pop, 4, 1 + .13 * shock, 0, 8 * shock);
          let scale = 1 + .18 * p - .07 * Math.sin(shock * 12) * Math.exp(-shock * 5);
          text(base, smooth(a / .13), 0, scale, 0, -22 * p);
          text(col, (1 - smooth((a - .26) / .73)) * smooth(a / .15), 8, scale, 0, -22 * p);
          text('#fff', 1 - smooth(Math.abs(a - .22) / .18), 6, scale);
        }
        else {
          let s = smooth((b - .1) / .5);
          for (let j = 0; j < 5; j++) {
            c.save();
            c.translate((j % 2 ? 1 : -1) * s * 14, (j - 2) * s * 9);
            c.beginPath();
            c.rect(-width, -13 + j * 5.2, width * 2, 5.3);
            c.clip();
            text(base, 1 - s);
            text(col, smooth(b / .11) * (1 - s), 4);
            c.restore();
          }
        }
      }
      else if (mode === "embers") {
        // Heat climbs through the irregular edges of the letters. The burnt pieces cool as they rise.
        const { sheet, g, w, h, points, grain, frame } = mask;
        let out = b >= 0, tau = out ? b : a, glow = out ? smooth(tau / .1) * (1 - smooth((tau - .2) / .55)) : smooth(tau / .22) * (1 - smooth((tau - .55) / .65));
        const pixels = frame.data;
        for (let p of points) {
          let age = out ? tau - (1 - p.heat) * .36 : tau - p.heat * .44;
          let opacity = out ? 1 - smooth((age - .12) / .15) : smooth(age / .066);
          let hot = out ? smooth((age + .11) / .1) : 1 - smooth((age - .38) / .52);
          let degree = .89 - .58 * p.crack + .16 * Math.sin(11 * tau + p.x * .42 + p.y * .23) + .17 * p.r;
          if (out)
            degree += .11 - .97 * smooth((age - .02) / .25);
          else
            degree += .19 - .53 * smooth((age - .03) / .36);
          const rgb = heatRamp[Math.round(clamp(degree) * 8)];
          for (let k = 0; k < 3; k++)
            pixels[p.n + k] = ink[k] + hot * (rgb[k] - ink[k]);
          pixels[p.n + 3] = opacity * p.v * 255;
        }
        g.putImageData(frame, 0, 0);
        for (let j = 0; j < 8; j++) {
          let r = rand(j + 33), q = clamp((tau - r * .3) / .65);
          if (q > 0 && q < 1) {
            let x = (j / 8 - .43) * width + 6 * Math.sin(q * 3 + j), y = 1 - q * 26;
            c.save();
            c.globalAlpha = .19 * Math.sin(q * Math.PI);
            c.translate(x, y);
            c.scale(1, .76);
            let grad = c.createRadialGradient(0, 0, 0, 0, 0, 8 + q * 10);
            grad.addColorStop(0, '#867868');
            grad.addColorStop(1, '#61544d00');
            c.fillStyle = grad;
            c.fillRect(-20, -20, 40, 40);
            c.restore();
          }
        }
        aura(glow * .13, .7 * width, 21);
        c.save();
        c.shadowColor = '#ff3900';
        c.shadowBlur = glow * 18 * glowScale;
        c.drawImage(sheet, -w / 2, -h / 2, w, h);
        c.restore();
        for (let j = 0; j < (out ? 68 : 38); j++) {
          let seed = j + 24, p = grain[Math.floor(rand(seed) * grain.length)];
          if (!p)
            continue;
          let r = rand(seed + 125), life = .25 + .27 * r, age = (tau - .08 - rand(seed + 39) * .33) / life;
          if (age < 0 || age > 1)
            continue;
          let x = p.x + (Math.sin(seed * 3 + age * 4) * 4 + (rand(seed + 52) - .3) * 17) * age, y = p.y - (10 + 23 * r) * age;
          let size = (.52 + rand(seed + 49) * 1.48) * (1 - .5 * age);
          c.save();
          c.globalAlpha = smooth(age / .1) * (1 - smooth((age - .46) / .54));
          c.translate(x, y);
          c.rotate(age * 6 + seed);
          c.fillStyle = j % 4 === 0 ? '#71655a' : age < .19 ? '#ffb533' : age < .51 ? '#ff570b' : age < .72 ? '#b12a0d' : '#572613';
          if (j % 4 && age < .65) {
            c.shadowColor = '#f83a00';
            c.shadowBlur = 5 * glowScale;
          }
          c.beginPath();
          c.moveTo(-size, -.3 * size);
          c.lineTo(size * .6, -size * .6);
          c.lineTo(size * .85, size * .22);
          c.lineTo(0, size * .65);
          c.fill();
          c.restore();
        }
      }
      else if (mode === "sever") {
        let out = b >= 0, u = out ? b : a, k = out ? smooth((u - .15) / .5) : 1 - smooth((u - .08) / .29);
        let reach = width / 2 + 10, cut = smooth(u / .32), alpha = 1 - k;
        for (let side of [-1, 1]) {
          c.save();
          c.translate(side * 13 * k, -side * 12 * k);
          c.beginPath();
          c.moveTo(-reach, 9);
          c.lineTo(reach, -9);
          c.lineTo(reach, -side * 40);
          c.lineTo(-reach, -side * 40);
          c.clip();
          text(base, alpha);
          text(col, alpha * (out ? smooth(u / .2) : 1 - smooth((u - .33) / .55)), 6);
          c.restore();
        }
        let bright = smooth(u / .09) * (1 - smooth((u - .23) / .28));
        if (bright > 0) {
          c.save();
          c.globalAlpha = bright;
          c.rotate(-Math.atan(9 / reach));
          c.scale(out ? -1 : 1, 1);
          let tip = -reach + 2 * reach * cut;
          c.beginPath();
          c.moveTo(-reach, 0);
          c.lineTo(tip - 8, -1.2);
          c.lineTo(tip, 0);
          c.lineTo(tip - 9, 1.1);
          c.closePath();
          c.fillStyle = '#fff4ce';
          c.shadowColor = col;
          c.shadowBlur = 10 * glowScale;
          c.fill();
          aura(.8, 15, 4, tip);
          c.restore();
        }
      }
      else if (mode === "wraith") {
        let out = b >= 0, u = out ? b : a, q = out ? smooth(u / .74) : 1 - smooth(u / .86);
        for (let j = 0; j < 7; j++) {
          let e = j / 6, f = clamp(q * (.52 + e * .6)), opacity = .35 * Math.sin(f * Math.PI);
          if (opacity <= 0)
            continue;
          c.save();
          c.translate(-f * width * .5, Math.sin(5 * f + j * .4) * 9 * f);
          c.scale(1 - f * .24, 1 + f * .7);
          text(col, opacity, 7);
          c.restore();
        }
        c.save();
        c.translate(-q * q * width * .28, 0);
        c.scale(1 - .12 * q, 1 + .6 * q);
        text(base, (1 - q) * (1 - q));
        text(col, (1 - q) * Math.min(1, q * 5), 8);
        c.restore();
      }
    };
  }
  // MakGora-Frozen-Feared. Keep the second demo's grain sequence, Voronoi
  // fractures and individual letter motion. Shade the caster's hue throughout.
  // Fracture geometry is seeded in local coordinates. The letter texture, on
  // the other hand, still belongs to this activation's font and class color.
  let iceCells;
  let fontRevision = 0;
  document.fonts?.addEventListener("loadingdone", () => fontRevision++);
  function special(c, mode, col, base, spacing, scale) {
    const ease = smooth;
    const rand = n => { const v = Math.sin(n * 371.71 + 54.153) * 87142.61; return v - Math.floor(v); };
    const font = c.font;
    function tint(c, x, y, rx, ry, col, p) {
      if (p <= 0)
        return;
      c.save();
      c.translate(x, y);
      c.scale(rx, ry);
      c.globalAlpha *= clamp(p);
      const g = c.createRadialGradient(0, 0, 0, 0, 0, 1);
      g.addColorStop(0, col);
      g.addColorStop(1, col + '00');
      c.fillStyle = g;
      c.fillRect(-1, -1, 2, 2);
      c.restore();
    }
    function shape(c, pts, color) {
      c.beginPath();
      for (let [x, y] of pts)
        c.lineTo(x, y);
      c.closePath();
      if (color) {
        c.fillStyle = color;
        c.fill();
      }
    }
    function style(c) { c.font = font; c.textAlign = 'center'; c.textBaseline = 'alphabetic'; c.lineJoin = 'round'; }
    function makeIce(col) {
      const sheet = document.createElement('canvas');
      sheet.width = 660;
      sheet.height = 300;
      const g = sheet.getContext('2d');
      g.scale(3, 3);
      g.translate(110, 50);
      style(g);
      const dark = mix('#000000', col, .42), white = mix(col, '#ffffff', .85), blue = mix('#000000', col, .74);
      let grad = g.createLinearGradient(0, -13, 0, 13);
      for (const [n, c] of [[0, '#ffffff'], [.23, white], [.44, col], [.53, blue], [.83, white], [1, col]])
        grad.addColorStop(n, c);
      g.fillStyle = grad;
      g.letterSpacing = spacing + 'px';
      g.fillText('FROZEN', 0, 10);
      g.globalCompositeOperation = 'source-atop';
      for (let j = 0; j < 135; j++) {
        let x = rand(j) * 137 - 68, y = rand(j + 48) * 24 - 12;
        g.globalAlpha = rand(j + 63) * .42;
        shape(g, [[x, y], [x + rand(j + 3) * 8, y - 10], [x + rand(j + 7) * 7, y + 6]], j % 2 ? dark : '#ffffff');
      }
      g.globalAlpha = 1;
      g.globalCompositeOperation = 'source-over';
      g.strokeStyle = white;
      g.lineWidth = .48;
      g.strokeText('FROZEN', 0, 10);
      const image = g.getImageData(0, 0, 660, 300), points = [];
      for (let x = -68; x <= 68; x++) {
        let bottom = -16, top = 16;
        for (let y = -14; y <= 13; y++)
          if (image.data[((y + 50) * 3 * 660 + (x + 110) * 3) * 4 + 3] > 150) {
            top = Math.min(top, y);
            bottom = y;
          }
        if (top <= bottom)
          points.push([x, top, bottom]);
      }
      for (let [x, top, bottom] of points) {
        const n = x + 433;
        if (rand(n) > .37)
          continue;
        let down = rand(n + 200) > .27, sz = (down ? 1 : -1) * (2 + Math.pow(rand(n + 90), 2) * (down ? 13 : 6)), y = down ? bottom : top;
        let w = 1 + Math.abs(sz) * .15;
        shape(g, [[x - w, y], [x + w, y - .4], [x + .3, y + sz]], blue);
        shape(g, [[x - w, y], [x, y - .2], [x + .3, y + sz]], white);
        shape(g, [[x - 1, y], [x + 1, y], [x + .5, y + sz * .7]], col);
      }
      return { sheet, cells: iceCells ??= fractureCells(), white, blue };
    }
    function fractureCells() {
      const cells = [], seeds = Array.from({ length: 53 }, (_, i) => [(i % 13 - 6) * 11 + rand(i) * 8 - 4, Math.floor(i / 13) * 11 - 14 + rand(i + 88) * 7]);
      for (let [i, [x, y]] of seeds.entries()) {
        let cell = [[-79, -25], [79, -25], [79, 32], [-79, 32]];
        for (let [u, v] of seeds) {
          if (x === u && y === v)
            continue;
          let d = ([a, b]) => (a - (x + u) * .5) * (u - x) + (b - (y + v) * .5) * (v - y), poly = [];
          for (let k = 0; k < cell.length; k++) {
            let a = cell[k], b = cell[(k + 1) % cell.length], da = d(a), db = d(b);
            if (da <= 0)
              poly.push(a);
            if ((da < 0) != (db < 0)) {
              let q = da / (da - db);
              poly.push([a[0] + (b[0] - a[0]) * q, a[1] + (b[1] - a[1]) * q]);
            }
          }
          cell = poly;
        }
        cells.push({ cell, x, y, vx: x * .43 + rand(i + 66) * 52 - 26, vy: rand(i + 312) * 63 - 84, spin: rand(i + 88) * 8 - 4 });
      }
      return cells;
    }
    function frozen(c, t, b, col) {
      const { sheet, cells, white, blue } = ice;
      const z = ease(t / .56), fracture = b > .095;
      const drawIce = () => c.drawImage(sheet, -110, -50, 220, 100);
      const f = 1 - ease((t - .64) / .81);
      tint(c, 0, 0, 98, 32, col, (.12 + .26 * f) * z * (1 - ease(b / .41)));
      if (!fracture) {
        c.save();
        c.globalAlpha = ease(t / .16);
        c.fillStyle = white;
        c.fillText('FROZEN', 0, 10);
        c.restore();
        c.save();
        let edge = -80 + z * 165;
        c.beginPath();
        c.rect(-110, -50, edge + 110, 100);
        c.clip();
        c.shadowColor = col;
        c.shadowBlur = (4 + f * 12) * scale;
        drawIce();
        c.restore();
        if (z < 1) {
          tint(c, edge, 0, 15, 31, '#ffffff', Math.sin(z * Math.PI) * .7);
        }
        c.save();
        c.globalAlpha = .55 * ease((t - .76) / .7) * (1 - ease(b / .08));
        c.fillStyle = base;
        c.fillText('FROZEN', 0, 10);
        c.restore();
        if (b > 0) {
          c.save();
          c.globalAlpha = ease(b / .08) * .9;
          c.strokeStyle = white;
          c.lineWidth = .55;
          for (let { cell } of cells) {
            shape(c, cell);
            c.stroke();
          }
          c.restore();
        }
      }
      else {
        const elapsed = b - .095, u = elapsed * 1.7;
        for (let { cell, x, y, vx, vy, spin } of cells) {
          c.save();
          c.globalAlpha = 1 - ease((elapsed - .23) / .5);
          c.translate(x + vx * u, y + vy * u + 92 * u * u);
          c.rotate(spin * u);
          c.translate(-x, -y);
          shape(c, cell);
          c.clip();
          drawIce();
          c.restore();
        }
      }
      for (let i = 0; i < 70; i++) {
        let x = rand(i + 40) * 136 - 68, q = fracture ? (b - .095) / .76 : (t - .49 * ((x + 68) / 136) - rand(i) * .16) / .75;
        if (q <= 0 || q >= 1)
          continue;
        let y = rand(i + 24) * 23 - 12, dx = (rand(i + 11) - .5) * 55, dy = rand(i + 7) * 78 - 60;
        c.save();
        c.globalAlpha = (fracture ? 1 : .73) * (1 - ease((q - .28) / .68));
        c.translate(x + dx * q, y + dy * q + q * q * (fracture ? 56 : 16));
        c.rotate(rand(i + 6) * 7 + q * 6);
        let size = (.55 + rand(i + 103) * 1.42) * (fracture ? 1.34 : .7);
        shape(c, [[-size, 0], [size, -size * .63], [size * .38, size * 1.9]], i % 3 === 0 ? white : col);
        c.restore();
      }
    }
    const letters = 'FEARED';
    let sizes, startX, measuredAt;
    const shade = mix('#000000', col, .48), pale = mix(col, '#ffffff', .68),
      deep = mix('#000000', col, .09), outline = mix('#000000', col, .11);
    function feared(c, t, b, col) {
      const p = ease(t / .33), out = b >= 0;
      const pull = ease((b - .035) / .73), swell = (1 - ease((t - .36) / .76)) * .84 + .16 + (out ? .85 : 0);
      const opacity = p * (1 - ease((b - .25) / .64));
      const tremble = swell * (1 + .4 * Math.sin(t * 19)), shiver = 1.65 * Math.sin(83 * t) * tremble;
      tint(c, 0, -3, 106, 39, shade, opacity * (.43 + swell * .32));
      // Curling, tapered trails cling to the letter strokes.
      for (let i = 0; i < 48; i++) {
        let x = rand(i + 73) * 124 - 62, up = i % 4 !== 0 ? 1 : -1, q = (t * .84 + rand(i + 10)) % 1;
        let y = -up * (6 + 3 * q), h = (11 + rand(i + 54) * 24) * (.73 + .34 * swell), dir = up * h;
        let w = 2 + rand(i + 9) * 9, wind = Math.sin(i * 3 + t * 5) * 9;
        c.save();
        c.translate(x + pull * x * .37, y - up * pull * 18);
        c.globalAlpha = opacity * (.3 + .47 * swell) * Math.sin(q * Math.PI);
        let g = c.createLinearGradient(0, 0, 0, -dir);
        g.addColorStop(0, i % 3 ? deep : shade);
        g.addColorStop(.48, i % 3 ? shade : col);
        g.addColorStop(1, col + '00');
        c.fillStyle = g;
        c.beginPath();
        c.moveTo(-w, 0);
        c.bezierCurveTo(wind * 2, -dir * .3, -wind, -dir * .53, wind * 1.5, -dir);
        c.bezierCurveTo(-wind * .56, -dir * .45, wind * 1.55 + w * .45, -dir * .32, w, 0);
        c.fill();
        c.restore();
      }
      if (measuredAt !== fontRevision) {
        sizes = Array.from(letters, k => c.measureText(k).width + spacing);
        startX = -sizes.reduce((a, b) => a + b, 0) / 2;
        measuredAt = fontRevision;
      }
      let x = startX;
      for (let i = 0; i < letters.length; i++) {
        const l = letters[i], w = sizes[i], dir = i < 3 ? -1 : 1, m = i + 18;
        let rise = ease((t - .025 * i) / .38), leave = ease((b - rand(m) * .16) / .57), dist = 1 - rise + leave;
        let dx = x + w / 2 + shiver + Math.sin(t * 53 + i * 1.7) * tremble * 1.28 + dist * (dir * (13 + rand(m) * 18));
        let dy = Math.sin(63 * t + i * 4) * tremble + (1 - rise) * 13 - leave * (18 + rand(m + 9) * 14);
        c.save();
        c.translate(dx, dy);
        c.rotate(.029 * tremble * Math.sin(64 * t + i) + dist * dir * .48);
        let alpha = rise * (1 - leave);
        c.scale(1 - .32 * dist, 1 + 1.21 * dist);
        for (let j = 6; j > 0; j--) {
          let v = j / 6;
          c.globalAlpha = alpha * (.066 + .14 * swell) * (1 - v * .66);
          c.fillStyle = j % 2 ? col : shade;
          c.fillText(l, v * (shiver * 3 + dir * (7 * dist + 2)), 10 - v * (9 * swell + 18 * dist));
        }
        c.globalAlpha = alpha;
        c.fillStyle = '#07030b';
        c.strokeStyle = outline;
        c.lineWidth = 2.1;
        c.strokeText(l, 0, 10);
        c.shadowColor = col;
        c.shadowBlur = (7 + 9 * swell) * scale;
        c.fillStyle = col;
        c.fillText(l, 0, 10);
        let grad = c.createLinearGradient(0, -12, 0, 11);
        grad.addColorStop(0, '#ffffff');
        grad.addColorStop(.48, pale);
        grad.addColorStop(.92, col);
        grad.addColorStop(1, shade);
        c.fillStyle = grad;
        c.shadowBlur = 0;
        c.fillText(l, 0, 10);
        c.globalAlpha = alpha * .72 * ease((t - .68) / .78) * (1 - ease(b / .1));
        c.fillStyle = base;
        c.fillText(l, 0, 10);
        c.restore();
        x += w;
      }
    }
    style(c);
    if (mode === 'ice')
      c.letterSpacing = spacing + 'px';
    const ice = mode === 'ice' ? makeIce(col) : null;
    return (a, b) => (ice ? frozen : feared)(c, a, b, col);
  }
})();
