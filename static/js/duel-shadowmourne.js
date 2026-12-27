// Shadowmourne Dusk. Share one noise field across visible equipment and log names.
const mountShadowmourneFx = (() => {
  "use strict";
  const { sin, cos, abs, min, max, pow, floor, PI } = Math,
    tau = 2 * PI;
  const SLASH_SCALE = 2;
  const clamp = (x) => min(1, max(0, x));
  function smooth(a, b, x) {
    let v = clamp((x - a) / (b - a));
    return v * v * (3 - 2 * v);
  }
  function rng(s) {
    return () => {
      s ^= s << 13;
      s ^= s >>> 17;
      s ^= s << 5;
      return (s >>> 0) / 4294967296;
    };
  }
  const mix = (a, b, k) => a + (b - a) * k;
  const K = 512,
    MASK = K - 1;
  const rand = rng(403702);
  let coarse, fine;
  function ensureNoise() {
    if (coarse) return;
    coarse = new Float32Array(K * K);
    fine = new Float32Array(K * K);
    // Tileable signed turbulence. Build it once and reuse it across every instance.
    for (let n = 4; n <= 256; n *= 2) {
      const map = Float32Array.from({ length: n * n }, () => 2 * rand() - 1),
        step = K / n;
      for (let y = 0; y < K; y++) {
        let iy = floor(y / step),
          dy = smooth(0, 1, y / step - iy),
          a = iy * n,
          b = ((iy + 1) % n) * n;
        for (let x = 0; x < K; x++) {
          let ix = floor(x / step),
            u = (ix + 1) % n,
            dx = smooth(0, 1, x / step - ix);
          let z = mix(mix(map[a + ix], map[a + u], dx), mix(map[b + ix], map[b + u], dx), dy);
          if (n <= 32) coarse[y * K + x] += z * pow(4 / n, 1.12) * 0.86;
          if (n >= 8) fine[y * K + x] += z * pow(8 / n, 0.86) * 0.75;
        }
      }
    }
  }
  function noise(m, x, y) {
    const a = floor(x),
      b = floor(y),
      u = x - a,
      v = y - b,
      i = a & MASK,
      j = (a + 1) & MASK,
      k = (b & MASK) << 9,
      l = ((b + 1) & MASK) << 9;
    return mix(mix(m[k + i], m[k + j], u), mix(m[l + i], m[l + j], u), v);
  }
  const C = (x, y) => noise(coarse, x, y),
    N = (x, y) => noise(fine, x, y);
  function surface(span, part) {
    const c = document.createElement("canvas");
    c.className = part;
    c.setAttribute("aria-hidden", "true");
    span.append(c);
    return c;
  }
  // One idle raster per visible pixel size. The two equipment labels and
  // the log can have different aspect ratios even at the same font size.
  const smokeBySize = new Map();
  function acquireSmoke(width, height, compact, start) {
    const key = [width, height, compact].join(":");
    let smoke = smokeBySize.get(key);
    if (!smoke) {
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      const context = canvas.getContext("2d");
      smoke = { key, context, image: context.createImageData(width, height), start, stamp: -Infinity, users: 0 };
      smokeBySize.set(key, smoke);
    }
    smoke.users++;
    return smoke;
  }
  function releaseSmoke(smoke) {
    if (smoke && --smoke.users === 0) {
      smokeBySize.delete(smoke.key);
      smoke.context.canvas.width = 0;
    }
  }

  return function mount(span) {
    ensureNoise();
    const veil = surface(span, "sm-veil"),
      ink = surface(span, "sm-edge");
    const ctx = veil.getContext("2d"),
      g = ink.getContext("2d");
    let blade, smoke,
      compact = false,
      last = 0,
      start = performance.now(),
      lastSlash = -1e4,
      direction = 1;
    let cuts = [],
      seed = 0,
      stamp = -1e4;
    const dust = Array.from({ length: 135 }, (_, i) => ({
      n: i,
      t: rand(),
      speed: 0.045 + rand() * 0.12,
      x: rand() * 2 - 1,
      s: 0.25 + rand() ** 3 * 1.6,
      h: rand(),
      turn: rand() * tau,
    }));
    function size() {
      const box = span.getBoundingClientRect();
      if (!(box.width > 0 && box.height > 0)) return;
      compact = parseFloat(getComputedStyle(span).fontSize) < 24;
      const width = box.width * (compact ? 1.44 : 1.68),
        height = box.height * (compact ? 2.24 : 4.08);
      let dpr = min(3, devicePixelRatio || 1);
      for (const c of [ink, veil]) {
        c.style.width = width + "px";
        c.style.height = height + "px";
        let scale = c === ink ? dpr : min(dpr, 416 / width, 167 / height, compact ? 1.5 : 3);
        c.width = Math.ceil(width * scale);
        c.height = Math.ceil(height * scale);
      }
      const previous = smoke;
      smoke = acquireSmoke(veil.width, veil.height, compact, start);
      releaseSmoke(previous);
      ctx.globalCompositeOperation = "copy";
      stamp = -1e4;
      g.setTransform(ink.width / 800, 0, 0, ink.height / 320, ink.width / 2, ink.height / 2);
      if (blade) sizeBlade();
    }
    // Only the active blade extends past the card and scrolling log bounds.
    // Keep the idle smoke and motes on their original, smaller surfaces.
    function sizeBlade() {
      blade.style.width = parseFloat(ink.style.width) * SLASH_SCALE + "px";
      blade.style.height = parseFloat(ink.style.height) * SLASH_SCALE + "px";
      blade.width = ink.width * SLASH_SCALE;
      blade.height = ink.height * SLASH_SCALE;
      blade.getContext("2d").setTransform(blade.width / 800, 0, 0, blade.height / 320, blade.width / 2, blade.height / 2);
    }
    function releaseBlade() {
      if (!blade) return;
      blade.remove();
      blade.width = 0;
      blade = null;
    }
    function fog(destination, t, hit, wind) {
      const { data, width: W, height: H } = smoke.image;
      const dx = 800 / W,
        dy = 320 / H;
      let p = 0;
      const phase = t * 0.68,
        breath = 0.97 + 0.065 * sin(phase),
        s = compact ? 1.09 : 1;
      const move = t * 16,
        fall = t * 8;
      for (let j = 0; j < H; j++) {
        const y = (j + 0.5) * dy - 160;
        const v = smooth(157, 104, abs(y));
        for (let i = 0; i < W; i++, p += 4) {
          const x = ((i + 0.5) * dx - 400) / s;
          const h = smooth(396 / s, 270 / s, abs(x)) * v;
          if (h <= 0) {
            data[p + 3] = 0;
            continue;
          }
          const u = x - 0.17 * y,
            slope = y - 0.133 * x;
          const ad = u * 0.69 - move,
            bd = slope * 1.15 - fall;
          const a = C(ad + 51, bd + t * 15),
            b = C(ad + 273, bd + 107);
          const c = ad + 36 * a,
            d = bd + 32 * b;
          const ax = N(c - t * 5, d + 234),
            ay = N(c + 190, d + t * 6);
          const sw = wind * 0.24 - hit * 0.09;
          const m = x * (1 + sw) + 35 * a + 16 * ay;
          const n = slope * (1 + sw) - 6 * sin(0.011 * x + phase) + 24 * b + 18 * ax;
          const q = m * 0.82 - t * 26,
            r = n * 1.32 + t * 11;
          const f = N(q, r),
            u2 = N(q + f * 24 + 256, r + f * 48),
            z = N(q + u2 * 30, r + u2 * 40);
          const leaf = abs(f + 0.5 * u2 + 0.22 * z),
            edge = 1 / (1 + leaf * leaf * 115);
          const l = m / 358,
            k = n / (83 * breath);
          const dist = l * l + k * k;
          const fog = h * smooth(1.52, 0.04, dist + 0.37 * ay);
          const halo = h * smooth(1.25, 0, (x / 378) ** 2 + (slope / 112) ** 2);
          const bulk = h * smooth(1.15, 0.42, (x / 322) ** 2 + (slope / 61) ** 2);
          const curl = clamp(0.44 + 0.7 * u2 + 0.48 * z - 0.37 * ax);
          const body = clamp(0.38 + 0.54 * a + 0.47 * f + 0.41 * ay);
          const density = (0.22 + 0.78 * curl) * (0.38 + 0.55 * body + 0.61 * edge);
          let lum = (0.32 * halo + fog * density) * (0.65 + 0.4 * smooth(0, 59, abs(slope)) + 0.2 * hit);
          lum *= 1 - 0.83 * bulk;
          const dark = clamp(fog * 0.87 + bulk + halo * 0.25);
          const base = clamp(dark + lum * 0.88);
          const tint = smooth(-170, 170, x + 80 * ax);
          // Long fingers of soot rising out of the haze. Keep the heart of the cloud unlit.
          const soot = N(0.94 * q + 61 * ax + 17 * z + 10 * t, 0.8 * r + 33 * ay + 90 + 16 * t);
          const shroud = smooth(-0.145, 0.39, soot + 0.38 * ax - 0.19 * ay);
          const bevel = clamp(1 - abs(soot + 0.38 * ax - 0.19 * ay + 0.1) * 7);
          lum = lum * (1.13 - 0.985 * shroud) + fog * 0.16 * bevel * (1 - bulk);
          const moon = clamp(lum * 1.65);
          data[p] = (3 * dark + lum * (87 + 30 * tint + 28 * moon)) / max(0.001, base);
          data[p + 1] = (3 * dark + lum * (109 - 26 * tint + 32 * moon)) / max(0.001, base);
          data[p + 2] = (6 * dark + lum * (134 + 14 * tint + 32 * moon)) / max(0.001, base);
          data[p + 3] = 255 * base * (compact ? 0.92 : 1);
        }
      }
      destination.putImageData(smoke.image, 0, 0);
    }
    function motes(t, hit, pull) {
      for (const ash of dust) {
        if (compact && ash.n > 54) break;
        const age = (ash.t + t * ash.speed) % 1,
          q = ash.turn + age * 3,
          ang = q * 0.8 + age * 4;
        const x = ash.x * (325 - 120 * age + hit * 25 - pull * 26) + sin(q * 2) * 15 + 24 * (age - 0.5);
        const y = x * 0.14 - (age - 0.32) * (80 + 90 * ash.h) + 23 * cos(q) + 24 * sin(ash.turn * 7);
        const a =
          sin(age * PI) *
          smooth(155, 85, abs(y)) *
          smooth(365, 283, abs(x)) *
          smooth(17, 43, abs(y) + max(0, abs(x) - 205));
        if (a < 0.02) continue;
        const sz = ash.s * min(1, 1.4 * a) * (compact ? 1.8 : 1);
        const lit = 0.5 + 0.5 * sin(q * 5 + ash.turn);
        g.save();
        g.translate(x, y);
        g.rotate(ang);
        g.scale(sz, sz);
        g.fillStyle = ash.n % 3 ? "#04040a" : x < 0 ? "#aec2d9" : "#9782b9";
        g.globalAlpha = a * (ash.n % 3 ? 0.94 : 0.12 + lit * 0.6);
        g.beginPath();
        g.moveTo(-1, 1);
        g.lineTo(0.1, -2.6);
        g.lineTo(1, -0.6);
        g.lineTo(0.1, 2.5);
        g.fill();
        if (ash.n % 3) {
          g.strokeStyle = x < 0 ? "#8297b5" : "#a186b7";
          g.lineWidth = 0.52;
          g.globalAlpha = a * 0.53 * lit;
          g.beginPath();
          g.moveTo(-1, 1);
          g.lineTo(0.1, -2.6);
          g.stroke();
        }
        g.restore();
      }
    }
    function draw(now) {
      if (!smoke) return;
      const t = (now - start) / 1e3;
      const phase = (now - smoke.start) / 1e3;
      let wind = 0,
        impact = 0;
      for (const k of cuts) {
        const age = (t - k.time) / 1.2;
        wind = max(wind, smooth(0.02, 0.33, age) * smooth(0.42, 0.33, age));
        impact = max(impact, smooth(0.33, 0.38, age) * smooth(0.93, 0.38, age));
      }
      if (cuts.length) {
        // A blade distorts only this label. putImageData copies the scratch
        // pixels, leaving the cached idle canvas and all other labels intact.
        if (phase - stamp >= 0.026) {
          stamp = phase;
          fog(ctx, phase, impact, wind);
        }
      } else {
        if (phase - smoke.stamp >= 0.032) {
          smoke.stamp = phase;
          fog(smoke.context, phase, 0, 0);
        }
        if (stamp !== smoke.stamp) {
          stamp = smoke.stamp;
          ctx.drawImage(smoke.context.canvas, 0, 0);
        }
      }
      g.clearRect(-400, -160, 800, 320);
      motes(t, impact, wind);
      if (!blade) return;
      cuts = cuts.filter((k) => t - k.time < 1.2);
      if (!cuts.length) return releaseBlade();
      const box = span.getBoundingClientRect();
      blade.style.left = box.left + box.width / 2 + "px";
      blade.style.top = box.top + box.height / 2 + "px";
      const brush = blade.getContext("2d");
      brush.clearRect(-400, -160, 800, 320);
      for (const k of cuts) cut(brush, k, (t - k.time) / 1.2);
    }
    function slash() {
      if (!blade) {
        blade = surface(document.body, "sm-slash");
        sizeBlade();
      }
      const now = performance.now();
      direction = now - lastSlash < 800 ? -direction : 1;
      lastSlash = now;
      cuts.push(makeCut(direction, (now - start) / 1000, ++seed));
      if (cuts.length > 4) cuts.shift();
    }

    // Slash. The original 1.2 s curve spends 396 ms winding up and 60 ms cutting.
    function makeCut(dir, time, salt) {
      const R = rng(1029109 + salt * 7741);
      const reach = compact ? 337 : 294 + 32 * R(),
        rise = compact ? 81 : 89 + 22 * R(),
        bend = 27 * (R() - 0.5);
      // Two kinds of debris, with weight, spin and a single bevel that catches the light.
      const bits = [];
      function burst(count, at, side) {
        for (let i = 0; i < count; i++) {
          const start = at + R() * 0.018,
            life = (side === 0 ? 0.32 : 0.24) + 0.28 * R();
          const u = side === -1 ? 0.055 + 0.033 * R() : side === 1 ? 0.88 + 0.035 * R() : 0.13 + 0.76 * R();
          const len = 1.65 + R() ** 2 * 8.4,
            velocity = (R() - 0.5) * 2;
          const vx = side === 0 ? 32 + R() * 77 : side * (18 + 96 * R());
          const vy = velocity * (42 + 54 * R()) + vx * 0.21 - 21;
          bits.push({
            start,
            life,
            u,
            len,
            vx,
            vy,
            spin: 11 * R() - 5,
            rot: Math.atan2(vy, vx),
            shade: R(),
            wide: 0.19 + 0.45 * R(),
          });
        }
      }
      burst(5, 0.22, -1);
      burst(8, 0.38, 1);
      burst(compact ? 8 : 29, 0.366, 0);
      const chips = Array.from({ length: 73 }, () => R() ** 4 * 1.8 - 0.25);
      return { dir, time, reach, rise, bend, bits, chips };
    }
    function cut(g, k, f) {
      if (f < 0 || f >= 1) return;
      const { reach, rise, bend } = k;
      const X = (u) => reach * (2 * u - 1),
        Y = (u) => rise * (2 * u - 1) + 4 * u * (1 - u) * bend;
      const progress = f < 0.33 ? 0.22 * (f / 0.33) ** 3 : min(1, 0.22 + (0.78 * (f - 0.33)) / 0.05);
      const fade = smooth(0, 0.03, f) * smooth(1, 0.45, f);
      const peak = smooth(0.326, 0.38, f) * smooth(0.6, 0.38, f);
      const width =
        f < 0.33
          ? 1 + (1.5 * f) / 0.33
          : f < 0.38
            ? 2.5 + (5.5 * (f - 0.33)) / 0.05
            : f < 0.5
              ? 8 - (5 * (f - 0.38)) / 0.12
              : 3 - (2 * (f - 0.5)) / 0.5;
      const w = width * (compact ? 1.36 : 1);
      g.save();
      g.scale(k.dir, 1);
      const steps = max(2, Math.ceil(72 * progress));
      // Tapered strips along the blade. Leave just a hairline of reflected light.
      function strip(low, high, color, alpha, rough = 0, from = 0, to = progress) {
        if (alpha <= 0 || to <= from) return;
        g.globalAlpha = clamp(alpha * fade);
        g.fillStyle = color;
        g.beginPath();
        for (let j = 0; j <= steps; j++) {
          const u = mix(from, to, j / steps),
            h = Math.sin((PI * j) / steps) ** 0.69;
          g.lineTo(X(u), Y(u) + (high + rough * k.chips[j]) * h);
        }
        for (let j = steps; j >= 0; j--) {
          const u = mix(from, to, j / steps),
            h = Math.sin((PI * j) / steps) ** 0.69;
          g.lineTo(X(u), Y(u) + (low - rough * k.chips[j]) * h);
        }
        g.closePath();
        g.fill();
      }
      function steel(a, b, c) {
        const gradient = g.createLinearGradient(-reach, -rise, reach, rise);
        gradient.addColorStop(0, a);
        gradient.addColorStop(0.55, b);
        gradient.addColorStop(1, c);
        return gradient;
      }
      const rim = steel("#7298bf", "#b7bdd3", "#776284");
      const edge = steel("#aecfe0", "#fcfbff", "#b898cc");
      const deep = steel("#142032", "#373148", "#24162e");
      const sharp = compact ? 3.4 : 1.5;
      // A dark wake followed by the split and its upper bevel.
      strip(-4 * w, 4 * w, "#000007", 0.31, 1.6 * w);
      strip(-2.7 * w, 2.9 * w, "#020208", 0.68, 1.2 * w);
      strip(-1.7 * w, 1.8 * w, deep, 0.96, w * 0.5);
      strip(-1.34 * w, 1.4 * w, "#010106", 1, w * 0.22);
      strip(-1.24 * w - sharp - peak * 2, -0.85 * w, rim, 0.8 + peak * 0.2);
      strip(-1.1 * w - sharp * 1.03, -0.98 * w, edge, 0.84 + peak * 0.16);
      strip(w * 0.87, 1.1 * w + sharp * 0.62, rim, 0.58);
      strip(-2.3 * w - sharp * 0.66, -2.3 * w, rim, 0.72 * peak, 0, 0.065, progress * 0.63);
      strip(2.4 * w, 2.4 * w + sharp * 0.68, edge, 0.59 * peak, 0, progress * 0.52, progress * 0.98);
      // A sharp, fleeting reflection, confined to the moving tip.
      if (f < 0.48) {
        const head = max(progress, 0.006),
          a = smooth(0.48, 0.365, f);
        g.save();
        g.translate(X(head), Y(head));
        g.rotate(Math.atan2(2 * rise + 4 * bend * (1 - 2 * head), 2 * reach));
        g.scale(1 + peak, 0.42 + peak * 0.38);
        const grad = g.createRadialGradient(0, 0, 0, 0, 0, 15);
        grad.addColorStop(0, "#e2e9f6");
        grad.addColorStop(0.17, "#adcaea88");
        grad.addColorStop(1, "#7a91cc00");
        g.fillStyle = grad;
        g.globalAlpha = fade * a;
        g.fillRect(-15, -15, 30, 30);
        g.fillStyle = "#e8ebf1";
        g.beginPath();
        g.moveTo(-20, 0);
        g.lineTo(-1, -1.6);
        g.lineTo(10, 0);
        g.lineTo(-1, 1.6);
        g.fill();
        g.restore();
      }
      for (const b of k.bits) {
        const life = (f - b.start) / b.life;
        if (life <= 0 || life > 1) continue;
        const travel = 1 - (1 - life) ** 1.7;
        const x = X(b.u) + b.vx * travel,
          y = Y(b.u) + b.vy * travel + 36 * life * life;
        const a = smooth(398, 344, abs(x)) * smooth(156, 115, abs(y)) * smooth(1, 0.36, life);
        const length = b.len * (1 - 0.52 * life) * (compact ? 1.78 : 1),
          size = length * b.wide;
        g.save();
        g.translate(x, y);
        g.rotate(b.rot + b.spin * life);
        g.globalAlpha = a;
        g.fillStyle = b.shade < 0.73 ? "#030309" : "#464456";
        g.beginPath();
        g.moveTo(-length, 0);
        g.lineTo(0.36 * length, -size);
        g.lineTo(length, 0.04 * size);
        g.lineTo(0, 0.78 * size);
        g.fill();
        g.globalAlpha = a * (0.36 + 0.64 * (1 - life)) * abs(cos(b.spin * life));
        g.fillStyle = b.shade < 0.73 ? "#87899f" : "#e3e5f6";
        g.beginPath();
        g.moveTo(-length, 0);
        g.lineTo(0.36 * length, -size);
        g.lineTo(length, 0.04 * size);
        g.lineTo(0.2 * length, -0.29 * size);
        g.fill();
        g.restore();
      }
      g.restore();
    }

    function key(e) {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        if (!e.repeat) slash();
      }
    }

    return {
      resize: size,
      click: slash,
      start(run) {
        size();
        legendarySizes.observe(span);
        span.addEventListener("keydown", key);
        function animate(now) {
          if (!run.current()) return;
          if (now - last >= (cuts.length ? 12 : 29)) {
            draw(now);
            last = now;
          }
          run.frame = requestAnimationFrame(animate);
        }
        run.frame = requestAnimationFrame(animate);
      },
      stop() {
        legendarySizes.unobserve(span);
        span.removeEventListener("keydown", key);
        // Release both backing stores for retained, offscreen history rows.
        cuts = [];
        releaseBlade();
        ink.width = veil.width = 0;
        releaseSmoke(smoke);
        smoke = null;
      },
      destroy() {
        ink.remove();
        veil.remove();
      },
    };
  };
})();
