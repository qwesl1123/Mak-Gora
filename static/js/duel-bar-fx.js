// Effects for the HP and resource bars: a small engine and the drawing tools they share.
//
//   barFx.play(barContainer, "flinch", { from: .8, to: .65 })
//
// from and to are shares of the bar. The page renders the bar first, so its text, width and
// shield always hold the real values. A canvas over the fill then paints the change.
// Meanwhile duel-bar-fx.css shows the fill at the effect's moving edge. Its own width is
// never touched. The canvas sits under .bar-text, so the number stays readable.
//
// barFx.add(id, effect) adds one. An effect has
//   secs          how long it runs
//   draw(c, t, e) paints it at t seconds on the 2D context c
//   edge(t, e)    where the fill ends meanwhile. Without it the fill is at its new value at once
//   move(t, e)    optional shake of the bar (x, y, size) and kick of its number (number)
// and `e` describes the change it shows. See makeRun().
(() => {
  const effects = new Map();
  // How far past the frame an effect may paint: in bar heights, and as the first and last
  // row for effects that shade pixels.
  const REACH = 2.1,
    TOP = -37.5,
    LOW = 55.5;

  // ---- numbers and colors ----------------------------------------------------------
  const TAU = Math.PI * 2;
  const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
  const seg = (t, a, b) => clamp((t - a) / (b - a)); // 0 to 1 while t goes from a to b
  const ease = x => {
    x = clamp(x);
    return x * x * (3 - 2 * x);
  };
  const out = x => 1 - Math.pow(1 - clamp(x), 3);
  const inn = x => Math.pow(clamp(x), 3);
  const back = x => {
    x = clamp(x) - 1;
    return 1 + 2.4 * x * x * x + 1.4 * x * x;
  };
  const mix = (a, b, p) => a + (b - a) * p;
  const dist = (x, y) => Math.sqrt(x * x + y * y);
  const hash = n => {
    const v = Math.sin(n * 127.1 + 311.7) * 43758.5453;
    return v - Math.floor(v);
  };
  const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
  const tone = (a, b, p) => {
    const m = rgb(a),
      n = rgb(b);
    return `rgb(${m.map((v, i) => Math.round(mix(v, n[i], clamp(p)))).join()})`;
  };

  // The same paint as .bar-fill.health in duel.html, so a loose piece matches its bar. With a
  // look from duel-bar-looks.js, wear() puts that look's colors in here.
  const PLAIN = ["#ff5555", "#cc1111", "#990000"];
  const RED = [];
  const redden = colors => [0, 0.55, 1].forEach((at, i) => (RED[i] = [at, colors[i]]));
  redden(PLAIN);
  // The colors of the looks that bars wear now, by "health", "mana", "rage", "energy" or "runic".
  const worn = {};
  // A red that was mixed for the plain health bar, as deep as the health looks now.
  const blood = hex => {
    const { shade } = worn.health || {};
    return shade ? "#" + rgb(hex).map(v => Math.round(v * shade).toString(16).padStart(2, "0")).join("") : hex;
  };
  const GREEN = [
    [0, "#b6ff9c"],
    [0.5, "#35bd42"],
    [1, "#0d6420"],
  ];

  // ---- shapes ----------------------------------------------------------------------
  // Soft light is one cached sprite per color. No shadowBlur and no ctx.filter, because
  // iPhones pay heavily for the first and Safari lacks the second.
  const sprites = new Map();
  function sprite(color) {
    let s = sprites.get(color);
    if (!s) {
      s = document.createElement("canvas");
      s.width = s.height = 64;
      const g = s.getContext("2d");
      const fall = g.createRadialGradient(32, 32, 0, 32, 32, 32);
      const [r, gr, b] = rgb(color);
      for (const [at, a] of [
        [0, 1],
        [0.25, 0.62],
        [0.55, 0.2],
        [1, 0],
      ])
        fall.addColorStop(at, `rgba(${r},${gr},${b},${a})`);
      g.fillStyle = fall;
      g.fillRect(0, 0, 64, 64);
      sprites.set(color, s);
    }
    return s;
  }
  function glow(c, e, x, y, rx, ry, color, a) {
    if (a <= 0.004) return;
    e.a(c, a);
    c.drawImage(sprite(color), x - rx, y - ry, rx * 2, ry * 2);
  }
  function poly(c, points) {
    c.beginPath();
    points.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y)));
    c.closePath();
  }
  function down(c, h, stops) {
    const g = c.createLinearGradient(0, 0, 0, h);
    stops.forEach(([at, color]) => g.addColorStop(at, color));
    return g;
  }
  // A piece of the bar from a to b.
  function slab(c, e, a, b, stops = RED, alpha = 1) {
    if (b - a <= 0.05 || alpha <= 0.004) return;
    e.a(c, alpha);
    c.fillStyle = down(c, e.h, stops);
    // Tuck half a pixel under the real fill so no seam shows between them.
    c.fillRect(a - (a === e.x1 ? 0.5 : 0), 0, b - a + (a === e.x1 ? 0.5 : 0), e.h);
  }
  // New health cooling to red. A plain crossfade from green goes through mud, so the
  // middle of it is lifted with warm light. heat(x) is 1 when fresh and 0 when set.
  const WARM_STOPS = [
    [0, "#fff0c8"],
    [0.55, "#ffc27a"],
    [1, "#d9803a"],
  ];
  // Paint sets next to the old health first, or it ends there in a straight line that can be seen
  // to the last. How much is left at x, in units of u, once k of the rest has gone.
  const melt = (e, x, k) => 1 - Math.min(1, k * 2.5) * (1 - ease((x - e.x0 / e.u) / 10));
  function cool(c, e, a, b, stops, heat) {
    if (b - a <= 0.05) return;
    const each = typeof heat === "function" || e.still,
      level = each ? 1 : clamp(heat),
      near = level < 1 ? e.x0 + 10 * e.u : 0; // where melt() ends
    if (!each) heat = x => level * melt(e, x / e.u, 1 - level);
    if (e.still) {
      // Over a full bar it only tints: feathered in, light added to the red.
      const set = heat;
      heat = x => (typeof set === "function" ? set(x) : set) * ease(e.now / 0.22) * ease((x - e.x0) / (e.cw * 0.8));
      c.save();
      c.globalCompositeOperation = "lighter";
    }
    for (const [paint, lift] of [
      [down(c, e.h, stops), false],
      [down(c, e.h, WARM_STOPS), true],
    ]) {
      c.fillStyle = paint;
      // Whole-pixel columns, because overlapping soft edges would show as stripes.
      for (let x = a; x < b;) {
        const next = Math.min(b, each ? Math.floor(x) + 2 : x < near ? Math.floor(x) + 1 : b),
          v = clamp(heat((x + next) / 2));
        const alpha = lift ? (e.still ? 0 : 1.5 * v * (1 - v)) : v;
        if (alpha > 0.004) {
          e.a(c, alpha);
          c.fillRect(x, 0, next - x, e.h);
        }
        x = next;
      }
    }
    if (e.still) c.restore();
  }
  function inside(c, e) {
    c.beginPath();
    c.rect(0, 0, e.w, e.h);
    c.clip();
  }
  // Everything except the bar itself: draw inside this to pass behind the frame.
  function behind(c, e) {
    const far = e.h * 4;
    c.beginPath();
    c.rect(-far, -far, e.w + far * 2, e.h + far * 2);
    c.rect(-1, -1, e.w + 2, e.h + 2);
    c.clip("evenodd");
  }
  // Outline of the real frame, optionally grown outwards.
  function rim(c, e, color, a, width = 1.4, grow = 0) {
    if (a <= 0.004) return;
    const r = 3,
      x = -0.5 - grow,
      y = -0.5 - grow,
      w = e.w + 1 + grow * 2,
      h = e.h + 1 + grow * 2;
    e.a(c, a);
    c.lineWidth = width;
    c.strokeStyle = color;
    c.beginPath();
    if (grow) {
      // A ring that leaves the frame has cut corners, like a struck plate.
      const k = 3 + grow * 0.7;
      for (const [px, py] of [
        [x + k, y],
        [x + w - k, y],
        [x + w, y + k],
        [x + w, y + h - k],
        [x + w - k, y + h],
        [x + k, y + h],
        [x, y + h - k],
        [x, y + k],
      ])
        c.lineTo(px, py);
      c.closePath();
      c.stroke();
      return;
    }
    c.moveTo(x + r, y);
    c.arcTo(x + w, y, x + w, y + h, r);
    c.arcTo(x + w, y + h, x, y + h, r);
    c.arcTo(x, y + h, x, y, r);
    c.arcTo(x, y, x + w, y, r);
    c.closePath();
    c.stroke();
  }
  // A tapered stroke between two points: blade, claw or light streak.
  function blade(c, [ax, ay], [bx, by], width, bend = 0) {
    const nx = -(by - ay),
      ny = bx - ax,
      d = Math.hypot(nx, ny) || 1;
    const mx = (ax + bx) / 2,
      my = (ay + by) / 2,
      u = nx / d,
      v = ny / d;
    c.beginPath();
    c.moveTo(ax, ay);
    c.quadraticCurveTo(mx + u * (bend + width), my + v * (bend + width), bx, by);
    c.quadraticCurveTo(mx + u * (bend - width), my + v * (bend - width), ax, ay);
    c.fill();
  }
  // One stroke drawn several times, widest and darkest first.
  function layered(c, e, a, u, layers, trace) {
    for (const [width, color, k = 1] of layers) {
      e.a(c, a * k);
      c.strokeStyle = color;
      c.lineWidth = width * u;
      trace();
      c.stroke();
    }
  }
  // Droplet: a bead with a thin tail that lengthens with speed.
  function drop(c, x, y, vx, vy, size) {
    const speed = Math.hypot(vx, vy) || 1,
      long = size * Math.min(4.5, 1 + speed / 60);
    const ux = vx / speed,
      uy = vy / speed;
    c.beginPath();
    c.arc(x, y, size * 0.62, 0, 7);
    c.moveTo(x - uy * size * 0.6, y + ux * size * 0.6);
    c.lineTo(x - ux * long, y - uy * long);
    c.lineTo(x + uy * size * 0.6, y - ux * size * 0.6);
    c.fill();
  }
  // Break the lost piece into jittered triangles.
  function shards(e, size, rows) {
    const cols = clamp(Math.round(e.cw / size), 1, 14),
      points = [],
      list = [],
      base = Math.min(e.x0, e.x1);
    for (let j = 0; j <= rows; j++)
      for (let i = 0; i <= cols; i++) {
        const edgeX = i === 0 || i === cols,
          edgeY = j === 0 || j === rows;
        points.push([
          base + (e.cw * i) / cols + (edgeX ? 0 : ((e.r(i * 7 + j * 31) - 0.5) * 0.85 * e.cw) / cols),
          (e.h * j) / rows + (edgeY ? 0 : ((e.r(i * 13 + j * 17 + 5) - 0.5) * 0.7 * e.h) / rows),
        ]);
      }
    for (let j = 0; j < rows; j++)
      for (let i = 0; i < cols; i++) {
        const a = points[j * (cols + 1) + i],
          b = points[j * (cols + 1) + i + 1];
        const d = points[(j + 1) * (cols + 1) + i],
          f = points[(j + 1) * (cols + 1) + i + 1];
        for (const tri of e.r(i * 3 + j) > 0.5
          ? [
              [a, b, d],
              [b, f, d],
            ]
          : [
              [a, b, f],
              [a, f, d],
            ]) {
          const n = list.length;
          list.push({
            tri,
            x: (tri[0][0] + tri[1][0] + tri[2][0]) / 3,
            y: (tri[0][1] + tri[1][1] + tri[2][1]) / 3,
            r: e.r(n + 90),
            s: e.r(n + 190),
            lit: e.r(n + 290),
          });
        }
      }
    return list;
  }
  // A four-pointed glint.
  function spark(c, x, y, z, a, e, color) {
    e.a(c, a);
    c.fillStyle = color;
    c.beginPath();
    c.moveTo(x - z * 2.6, y);
    c.quadraticCurveTo(x, y, x, y - z * 2.6);
    c.quadraticCurveTo(x, y, x + z * 2.6, y);
    c.quadraticCurveTo(x, y, x, y + z * 2.6);
    c.quadraticCurveTo(x, y, x - z * 2.6, y);
    c.fill();
  }

  // ---- textures: fire, smoke, liquid, light ----------------------------------------
  // Seamless 256 x 256 tiles, woven once. grain is cloudy noise spread evenly over 0 to 1,
  // so a threshold eats it at a steady pace, and swell is the same clouds without the grit.
  // seams is 0 on the borders between cells and rises inside them, cores is the distance
  // from a cell's middle and idents numbers the cells.
  const TILE = 65536;
  const grain = new Float32Array(TILE),
    swell = new Float32Array(TILE);
  const seams = new Float32Array(TILE),
    cores = new Float32Array(TILE),
    idents = new Uint8Array(TILE);
  weave();
  function weave() {
    let seed = 20261221;
    const dice = () => (
      (seed = (Math.imul(seed ^ (seed >>> 15), 2246822519) + 1640531527) | 0),
      (seed >>> 8) / 16777216
    );
    for (let period = 8, weight = 1; period <= 128; period *= 2, weight *= 0.52) {
      const knots = Float32Array.from({ length: period * period }, dice),
        span = 256 / period;
      const smooth = period < 9 ? 1 : period < 17 ? 0.8 : period < 33 ? 0.5 : 0;
      for (let y = 0; y < 256; y++) {
        const v = y / span,
          j = v | 0,
          fy = v - j,
          sy = fy * fy * (3 - 2 * fy),
          a = j * period,
          b = ((j + 1) % period) * period;
        for (let x = 0; x < 256; x++) {
          const w = x / span,
            i = w | 0,
            fx = w - i,
            sx = fx * fx * (3 - 2 * fx),
            k = (i + 1) % period;
          const top = knots[a + i] + (knots[a + k] - knots[a + i]) * sx;
          const low = knots[b + i] + (knots[b + k] - knots[b + i]) * sx;
          const value = (top + (low - top) * sy) * weight;
          grain[(y << 8) | x] += value;
          if (smooth) swell[(y << 8) | x] += value * smooth;
        }
      }
    }
    for (const tile of [grain, swell]) spread(tile);

    // One jittered point per block of 32. Each pixel knows its nearest and second nearest.
    const px = new Float32Array(64),
      py = new Float32Array(64);
    const near = new Int32Array(9),
      nx = new Float32Array(9),
      ny = new Float32Array(9);
    for (let i = 0; i < 64; i++) {
      px[i] = ((i % 8) + 0.15 + 0.7 * dice()) * 32;
      py[i] = ((i >> 3) + 0.15 + 0.7 * dice()) * 32;
    }
    for (let by = 0; by < 8; by++)
      for (let bx = 0; bx < 8; bx++) {
        for (let k = 0; k < 9; k++) {
          const cx = bx + (k % 3) - 1,
            cy = by + ((k / 3) | 0) - 1;
          near[k] = ((cy & 7) << 3) | (cx & 7);
          nx[k] = px[near[k]] + (cx - (cx & 7)) * 32;
          ny[k] = py[near[k]] + (cy - (cy & 7)) * 32;
        }
        for (let y = by * 32; y < by * 32 + 32; y++)
          for (let x = bx * 32; x < bx * 32 + 32; x++) {
            let one = 1e9,
              two = 1e9,
              who = 0;
            for (let k = 0; k < 9; k++) {
              const dx = nx[k] - x,
                dy = ny[k] - y,
                d = dx * dx + dy * dy;
              if (d < one) {
                two = one;
                one = d;
                who = k;
              } else if (d < two) two = d;
            }
            one = Math.sqrt(one);
            two = Math.sqrt(two);
            const at = (y << 8) | x;
            seams[at] = Math.min(1, (two - one) / 30);
            cores[at] = Math.min(1, one / 30);
            idents[at] = near[who];
          }
      }
  }
  // Replace each value by its rank, so the tile is spread evenly over 0 to 1.
  function spread(tile) {
    const count = new Uint32Array(2049);
    let most = 0;
    for (const v of tile) if (v > most) most = v;
    for (const v of tile) count[((v / most) * 2047) | 0]++;
    for (let i = 0, sum = 0; i < 2049; i++) {
      const n = count[i];
      count[i] = sum;
      sum += n;
    }
    for (let i = 0; i < TILE; i++) {
      const v = (tile[i] / most) * 2047,
        k = v | 0;
      tile[i] = (count[k] + (count[k + 1] - count[k]) * (v - k)) / TILE;
    }
  }
  const sampler = tile => (x, y) => {
    // Cheaper than Math.floor, and called a million times a second.
    const X = x + TILE,
      Y = y + TILE,
      xi = X | 0,
      yi = Y | 0,
      fx = X - xi,
      fy = Y - yi;
    const a = (yi & 255) << 8,
      b = ((yi + 1) & 255) << 8,
      i = xi & 255,
      j = (xi + 1) & 255;
    const p = tile[a | i],
      q = tile[a | j],
      r = tile[b | i];
    return p + (q - p) * fx + (r - p + (p - q - r + tile[b | j]) * fx) * fy;
  };
  const noise = sampler(grain),
    soft = sampler(swell),
    seam = sampler(seams),
    core = sampler(cores);
  const cell = (x, y) => idents[((Math.floor(y) & 255) << 8) | (Math.floor(x) & 255)];
  // A bright thread wherever v crosses one half. The higher n, the thinner. Looked up, because powers are slow.
  const threads = [];
  const ridge = (v, n) =>
    (threads[n] ||= Float32Array.from({ length: 257 }, (_, i) => Math.pow(1 - Math.abs(i / 256 - 0.5) * 2, n)))[
      (v * 256) | 0
    ];

  // ---- pixels ----------------------------------------------------------------------
  // Colors in here are whole numbers, alpha first, ready for the pixel buffer.
  const rgba = (r, g, b, a = 255) => (a << 24) | (b << 16) | (g << 8) | r;
  function ramp(stops) {
    // [place, "#rrggbb", alpha] turned into 256 colors
    const table = new Int32Array(256);
    for (let i = 0, k = 0; i < 256; i++) {
      const p = i / 255;
      while (k < stops.length - 2 && p > stops[k + 1][0]) k++;
      const [a, from, fa = 1] = stops[k],
        [b, to, ta = 1] = stops[Math.min(k + 1, stops.length - 1)];
      const q = clamp((p - a) / (b - a || 1)),
        m = rgb(from),
        n = rgb(to);
      table[i] = rgba(
        mix(m[0], n[0], q) | 0,
        mix(m[1], n[1], q) | 0,
        mix(m[2], n[2], q) | 0,
        (mix(fa, ta, q) * 255) | 0,
      );
    }
    return v => table[v <= 0 ? 0 : v >= 1 ? 255 : (v * 255) | 0];
  }
  const veil = (p, k) => (k >= 1 ? p : k <= 0 ? 0 : (p & 0xffffff) | (((p >>> 24) * k) << 24)); // thinner
  function blend(p, q, k) {
    // from p to q
    if (k <= 0) return p;
    if (k >= 1) return q;
    const r = p & 255,
      g = (p >> 8) & 255,
      b = (p >> 16) & 255,
      a = p >>> 24;
    return rgba(
      r + ((q & 255) - r) * k,
      g + (((q >> 8) & 255) - g) * k,
      b + (((q >> 16) & 255) - b) * k,
      a + ((q >>> 24) - a) * k,
    );
  }
  function shine(p, q, k = 1) {
    // light of color q on top of p
    k *= (q >>> 24) / 255;
    if (k <= 0.003) return p;
    if (k > 1) k = 1;
    const a = p >>> 24;
    if (a < 6) return (q & 0xffffff) | ((k * 255) << 24);
    const w = a / 255,
      n = Math.max(w, k);
    const r = (p & 255) * w + (q & 255) * k,
      g = ((p >> 8) & 255) * w + ((q >> 8) & 255) * k,
      b = ((p >> 16) & 255) * w + ((q >> 16) & 255) * k;
    return rgba(Math.min(255, r / n), Math.min(255, g / n), Math.min(255, b / n), n * 255);
  }
  const lit = (p, k) =>
    rgba(
      Math.min(255, (p & 255) * k),
      Math.min(255, ((p >> 8) & 255) * k),
      Math.min(255, ((p >> 16) & 255) * k),
      p >>> 24,
    );
  // Wet blood: a height map lit from the upper left. f is its thickness, gx and gy its slope.
  function gloss(paint, f, gx, gy, a) {
    const n = 1 / Math.sqrt(gx * gx + gy * gy + 1),
      side = clamp((gx * 0.5 + gy * 0.74 + 0.45) * n);
    const edge = 1 - n,
      glint = Math.pow(side, 26);
    const color = shine(paint(0.1 + 0.7 * side * side + 0.08 * Math.min(1, f)), 0xff6a5aff | 0, edge * edge * 0.28);
    return veil(glint > 0.02 ? shine(color, 0xfff2faff | 0, glint * 1.5) : color, a);
  }
  // Color q lying on top of p.
  function over(p, q, k = 1) {
    const a = (clamp(k) * (q >>> 24)) / 255,
      b = ((p >>> 24) / 255) * (1 - a),
      n = a + b;
    if (n < 0.004) return 0;
    const lay = shift => (((q >> shift) & 255) * a + ((p >> shift) & 255) * b) / n;
    return rgba(lay(0), lay(8), lay(16), n * 255);
  }
  // Paint of a heal that turns into plain health at (x, y) as k goes to 1, like cool(). It thins
  // out over the bar's own fill, which has a sheen that paint would cut off in a line. So the
  // edge() of the heal has to be there by then.
  let health = ramp(RED);
  const HEALTH = v => health(v),
    WARM = rgba(255, 208, 146);
  let settling = false,
    melted = 0; // how far this row of a field has set next to the old health
  function settle(e, color, x, y, k) {
    if (k > 0) {
      settling = true;
      if (x - e.x0 / e.u < 2) melted = Math.max(melted, Math.min(1, k * 2.5));
      k = 1 - (1 - k) * melt(e, x, k);
    }
    if (k >= 1) return 0;
    const q = k > 0 ? veil(shine(color, WARM, 1.5 * k * (1 - k)), 1 - k) : color;
    return e.still ? veil(q, ease((x - e.x0 / e.u) / ((e.cw / e.u) * 0.8)) * ease(e.now / 0.2)) : q;
  }
  // Light on the health: as thin as it can be and still look like shine(HEALTH, color, k) there.
  function gleam(y, color, k) {
    const h = HEALTH(y / 18),
      q = shine(h, color, k);
    let a = 0;
    for (const shift of [0, 8, 16]) {
      const base = (h >> shift) & 255;
      a = Math.max(a, (((q >> shift) & 255) - base) / Math.max(1, 255 - base));
    }
    if (a < 0.004) return 0;
    const part = shift => {
      const base = (h >> shift) & 255;
      return Math.min(255, base + (((q >> shift) & 255) - base) / a);
    };
    return rgba(part(0), part(8), part(16), a * 255);
  }

  // Sheets are shared: each one is filled and stamped in the same breath.
  const sheets = new Map();
  let detail = 1;
  function sheet(W, H, buffer) {
    const key = W + "x" + H + (buffer ? "p" : "");
    let s = sheets.get(key);
    if (s) sheets.delete(key);
    else {
      const cv = document.createElement("canvas");
      cv.width = W;
      cv.height = H;
      s = { cv, g: cv.getContext("2d") };
      if (buffer) {
        s.image = s.g.createImageData(W, H);
        s.data = new Int32Array(s.image.data.buffer);
      }
      if (sheets.size > 23) {
        // iPhones are slow to give canvas memory back.
        const [oldest, gone] = sheets.entries().next().value;
        gone.cv.width = gone.cv.height = 0;
        sheets.delete(oldest);
      }
    }
    sheets.set(key, s);
    return s;
  }
  // The picture's own light, spilled round it. Only what glows counts: green or blue
  // brighter than key, so plain red health throws none.
  let sum = new Float32Array(0);
  // From column `from` on lies paint that settles, which stops glowing well before it is gone.
  function halo(c, e, data, W, H, l, t, w, h, a, size, key, from) {
    const sw = Math.ceil(W / size) + 2,
      sh = Math.ceil(H / size) + 2,
      n = sw * sh * 3;
    if (sum.length < n) sum = new Float32Array(n);
    sum.fill(0, 0, n);
    for (let y = 0; y < H; y += 2) {
      const row = (((y / size) | 0) + 1) * sw;
      for (let x = y & 2 ? 1 : 0; x < W; x += 2) {
        const v = data[y * W + x],
          g = (v >> 8) & 255,
          b = (v >> 16) & 255,
          top = (g > b ? g : b) - key;
        if (top <= 0 || !(v >>> 24)) continue;
        const thin = (v >>> 24) / 255,
          k = (top / 110) * (x < from ? thin : thin * thin * thin),
          i = (row + ((x / size) | 0) + 1) * 3;
        sum[i] += (v & 255) * k;
        sum[i + 1] += g * k;
        sum[i + 2] += b * k;
      }
    }
    const s = sheet(sw, sh, true),
      all = 4 / (size * size);
    const at = (x, y, k) => (x < 0 || y < 0 || x >= sw || y >= sh ? 0 : sum[(y * sw + x) * 3 + k]);
    // One soft pass, so no squares show.
    const softened = (x, y, k) =>
      Math.min(
        255,
        ((at(x, y, k) * 2 + at(x - 1, y, k) + at(x + 1, y, k) + at(x, y - 1, k) + at(x, y + 1, k)) / 6) * all,
      );
    for (let y = 0, i = 0; y < sh; y++)
      for (let x = 0; x < sw; x++) {
        const r = softened(x, y, 0),
          g = softened(x, y, 1),
          b = softened(x, y, 2);
        const top = Math.max(r, g, b);
        // Light has no black in it.
        s.data[i++] = top < 1 ? 0 : rgba((r / top) * 255, (g / top) * 255, (b / top) * 255, top);
      }
    s.g.putImageData(s.image, 0, 0);
    const ux = (w / W) * size,
      uy = (h / H) * size;
    c.save();
    c.globalCompositeOperation = "lighter";
    e.a(c, a);
    c.drawImage(s.cv, l - ux, t - uy, sw * ux, sh * uy);
    c.restore();
  }
  // shade(x, y, index, column) receives coordinates in units of u from the bar's
  // top left corner and zero-based indices into the field's row-major sample grid.
  function field(
    c,
    e,
    [l, t, r, b],
    shade,
    { a = 1, mode = "", bloom = 0, spread = 6, key = 110, px = 30000, feather = 0, whole = false, grid } = {},
  ) {
    const w = r - l,
      h = b - t;
    if (w < 0.5 || h < 0.5 || a <= 0.004) return;
    const s = Math.min(2, Math.sqrt((px * detail) / (w * h))),
      step = 1 / s / e.u;
    const W = Math.max(2, Math.ceil(w * s)),
      H = Math.max(2, Math.ceil(h * s)),
      { cv, g, image, data } = sheet(W, H, true);
    // Geometry belongs to one run, never to the shared drawing sheet. Keep full
    // JS precision and rebuild when the sample positions change, even by a fraction.
    if (grid) {
      grid.fresh = grid.step !== step || grid.W !== W || grid.H !== H || grid.l !== l || grid.t !== t;
      if (grid.fresh) {
        Object.assign(grid, { step, W, H, l, t });
        const length = W * H * grid.stride;
        if (!grid.values || grid.values.length < length) grid.values = new Float64Array(length);
      }
    }
    settling = false;
    // The columns that only light the old health: they start softly on the left, and go together
    // with what lies next to them. Not for a picture that covers the whole bar.
    const tint = whole || !e.rising || t !== 0 || h !== e.h ? 0 : clamp(Math.ceil((e.x0 - l) * s - 0.5), 0, W);
    for (let j = 0, i = 0; j < H; j++) {
      melted = 0;
      for (let k = 0, y = t / e.u + (j + 0.5) * step, x = l / e.u + 0.5 * step; k < W; k++, x += step, i++)
        data[i] = shade(x, y, i, k);
      if (melted || l > 0)
        for (let k = 0, n = i - W; k < tint; k++, n++)
          data[n] = veil(data[n], (1 - melted) * (l > 0 ? ease((k + 0.5) / (tint * 0.6)) : 1));
    }
    if (feather) {
      // No picture may end in a straight cut: its borders melt away over so many units.
      const n = Math.max(1, Math.min(feather / step, W / 2, H / 2));
      for (let j = 0, i = 0; j < H; j++) {
        const v = Math.min(1, (Math.min(j, H - 1 - j) + 0.5) / n);
        for (let k = 0; k < W; k++, i++) {
          if (!data[i]) continue;
          const q = Math.min(1, (Math.min(k, W - 1 - k) + 0.5) / n) * v;
          if (q < 1) data[i] = veil(data[i], q * q * (3 - 2 * q));
        }
      }
    }
    g.putImageData(image, 0, 0);
    if (mode) {
      c.save();
      c.globalCompositeOperation = mode;
    }
    e.a(c, a);
    c.drawImage(cv, l, t, W / s, H / s);
    if (mode) c.restore();
    if (bloom > 0.01) {
      const from = settling ? (e.x0 - l) * s - 1 : W;
      halo(c, e, data, W, H, l, t, W / s, H / s, a * bloom, Math.max(3, Math.round(spread * s)), key, from);
    }
  }
  // Ordinary drawing that throws its own light.
  function bloomed(c, e, [l, t, r, b], strength, paint, { spread = 5, a = 1 } = {}) {
    const s = 2,
      W = Math.ceil((r - l) * s),
      H = Math.ceil((b - t) * s);
    if (W < 2 || H < 2) return;
    const clear = ({ cv, g }) => {
      g.setTransform(1, 0, 0, 1, 0, 0);
      g.globalCompositeOperation = "source-over";
      g.globalAlpha = 1;
      g.clearRect(0, 0, cv.width, cv.height);
    };
    const picture = sheet(W, H),
      { cv, g } = picture;
    clear(picture);
    g.save();
    g.setTransform(s, 0, 0, s, -l * s, -t * s);
    g.lineCap = "round";
    g.lineJoin = "round";
    paint(g);
    g.restore();
    c.save();
    c.globalAlpha = a;
    c.drawImage(cv, l, t, W / s, H / s);
    c.globalCompositeOperation = "lighter";
    c.globalAlpha = a * strength;
    // Halve it again and again rather than in one jump, or thin lines turn into a row of blobs.
    let from = cv,
      fw = W,
      fh = H;
    for (let q = spread * s; q > 1.3; q /= 2) {
      const nw = Math.max(2, Math.ceil(fw / 2)),
        nh = Math.max(2, Math.ceil(fh / 2));
      if (nw === fw && nh === fh) break;
      const next = sheet(nw, nh);
      clear(next);
      next.g.drawImage(from, 0, 0, fw, fh, 0, 0, nw, nh);
      from = next.cv;
      fw = nw;
      fh = nh;
    }
    c.drawImage(from, 0, 0, fw, fh, l, t, W / s, H / s);
    c.restore();
  }

  // ---- movement --------------------------------------------------------------------
  // One beat of a heal: the bar lifts and its number swells at `at`, then both ring out.
  function kick(t, at, size = 0.06, number = 0.34, lift = 3.4) {
    const s = t - at;
    if (s < 0) return {};
    const k = Math.exp(-6.5 * s) * Math.min(1, s * 26);
    return { x: 0, y: -lift * k * Math.cos(s * 16), size: 1 + size * k, number: 1 + number * k };
  }
  const both = (...moves) =>
    moves.reduce(
      (m, k) => ({
        x: m.x + (k.x || 0),
        y: m.y + (k.y || 0),
        size: m.size * (k.size || 1),
        number: Math.max(m.number, k.number || 1),
      }),
      { x: 0, y: 0, size: 1, number: 1 },
    );
  // The same movement at `k` of its strength. One too small to see is over: a bar that ended its
  // effect on the last bit of it would twitch.
  function calm({ x = 0, y = 0, size = 1, number = 1 }, k = 1) {
    const near = (v, least) => (Math.abs(v * k) < least ? 0 : v * k);
    return {
      x: near(x, 0.05),
      y: near(y, 0.05),
      size: 1 + near(size - 1, 0.0008),
      number: 1 + near(number - 1, 0.004),
    };
  }

  // ---- one effect in flight ----------------------------------------------------------
  let serial = 0;
  // x0 is where the fill was and x1 where it is going, in CSS pixels. u is one pixel on the
  // 20px desktop bar, so everything scales down with the phone's bar.
  function makeRun(effect, { w, h, from, to, res, start }, seed = ++serial * 17.3) {
    const rising = to > from,
      at = v => clamp(v) * w,
      x1 = at(to);
    // A rise too small to see is played quietly on the last stretch.
    const still = rising && x1 - at(from) < 0.5,
      x0 = still ? Math.max(0, x1 - w * 0.16) : at(from);
    const u = h / 18;
    const e = {
      effect,
      w,
      h,
      u,
      x0,
      x1,
      rising,
      still,
      start,
      cut: -1,
      fade: 1,
      memo: {},
      res, // "mana", "rage", "energy" or "runic", nothing for HP
      cw: Math.abs(x0 - x1),
      mid: (x0 + x1) / 2,
      // Small changes stay small: 0.35 for 1 HP, 1 for a quarter of the bar.
      pow: still ? 0.45 : clamp(0.35 + Math.abs(from - to) * 2.6, 0.35, 1),
      r: n => hash(n + seed), // random numbers that stay the same for the whole effect
      a: (c, v) => {
        c.globalAlpha = clamp(v) * e.fade;
      },
    };
    // Impacts need some room even when the lost piece is one pixel wide.
    e.v0 = rising ? x0 : Math.min(w, Math.max(x0, x1 + 9 * u));
    return e;
  }
  // The same places in units of u, for effects that shade pixels. The bar is 18 high.
  function place({ u, x0, x1, w, r }) {
    const a = x0 / u,
      b = x1 / u;
    return { u, x0: a, x1: b, W: w / u, span: Math.max(1, b - a), mid: (a + b) / 2, S: r(1) * 256 };
  }

  // ---- one canvas per bar ------------------------------------------------------------
  const stages = new WeakMap(),
    live = new Set();
  let clock = 0,
    last = 0,
    frame = 0,
    load = 0;

  function visible(box) {
    if (document.hidden || !box.isConnected || box.closest(".flipped, .is-animating")) return false;
    const rect = box.getBoundingClientRect();
    return rect.width && rect.bottom > 0 && rect.top < innerHeight;
  }
  function stageFor(box) {
    let s = stages.get(box);
    if (!s) {
      const canvas = document.createElement("canvas");
      canvas.className = "bar-fx-canvas";
      canvas.setAttribute("aria-hidden", "true");
      box.append(canvas);
      s = {
        box,
        canvas,
        c: canvas.getContext("2d"),
        runs: [],
        glides: [],
        edge: 0,
        bar: box.querySelector(".bar-fill:not(.absorb)"),
        shield: box.querySelector(".absorb"),
        text: box.querySelector(".bar-text"),
      };
      stages.set(box, s);
    }
    return s;
  }
  function measure(s, w, h) {
    const dpr = Math.min(3, window.devicePixelRatio || 1);
    if (w === s.w && h === s.h && dpr === s.dpr) return;
    const pad = Math.ceil(h * REACH);
    Object.assign(s, { w, h, dpr, pad });
    s.canvas.width = Math.ceil((w + pad * 2) * dpr);
    s.canvas.height = Math.ceil((h + pad * 2) * dpr);
    Object.assign(s.canvas.style, {
      left: -pad + "px",
      top: -pad + "px",
      width: w + pad * 2 + "px",
      height: h + pad * 2 + "px",
    });
  }

  // ---- first use --------------------------------------------------------------------
  // An effect with static artwork yields after each row. Both paths use the same drawing
  // and cache. A live cue finishes any remaining rows immediately, even midway through a bake.
  function artwork(effect, W, u, timeLeft) {
    const key = effect.artKey?.(W, u),
      made = (effect.made ||= new Map());
    let item = made.get(key);
    if (!item) {
      if (made.size >= 4) made.delete(made.keys().next().value);
      item = { rows: effect.buildArt(key, W, u) };
      made.set(key, item);
    }
    if (item.rows) {
      try {
        do {
          const part = item.rows.next();
          if (part.done) {
            item.image = part.value;
            item.rows = null;
            break;
          }
        } while (!timeLeft || timeLeft());
      } catch (error) {
        made.delete(key);
        throw error;
      }
    }
    return item.image;
  }

  // Exercise the first raster of a vector effect once, on detached canvases. The fixed
  // seed leaves the next real effect's particles untouched. Never read pixels back.
  function sample(effect, w, h) {
    const canvas = document.createElement("canvas"),
      copy = document.createElement("canvas");
    try {
      const s = { canvas };
      measure(s, w, h);
      const { pad, dpr } = s, c = canvas.getContext("2d");
      c.setTransform(dpr, 0, 0, dpr, pad * dpr, pad * dpr);
      c.lineCap = c.lineJoin = "round";
      effect.draw(c, effect.sampleAt, makeRun(effect, { w, h, from: 0.9, to: 0.65, start: 0 }, 0));
      copy.width = canvas.width;
      copy.height = canvas.height;
      copy.getContext("2d").drawImage(canvas, 0, 0);
      effect.sampled = true;
    } finally {
      canvas.width = copy.width = 0;
    }
  }

  // Only the classes already visible to this player can request work. One short slice
  // across both champions, with a row limit even on clocks with coarse resolution.
  const preparing = new Map(), prepared = new Map();
  // Snapshots need no layout reads. Watch only the champion bars whose art is ready.
  const sizes = new ResizeObserver(entries => {
    for (const { target: box, contentRect } of entries) {
      const done = prepared.get(box);
      if (!done || (done.w === Math.round(contentRect.width) && done.h === Math.round(contentRect.height))) continue;
      prepared.delete(box);
      sizes.unobserve(box);
      prepare(box, done.classId);
    }
  });
  let idle = null;
  function schedule() {
    if (idle !== null || !preparing.size) return;
    idle = window.requestIdleCallback ? requestIdleCallback(prepareSlice) : setTimeout(prepareSlice, 32);
  }
  function prepareSlice(deadline) {
    idle = null;
    const until = performance.now() + 2;
    let rows = 32, deferred = 0;
    const timeLeft = () => rows-- > 0 && performance.now() < until && (!deadline || deadline.timeRemaining() > 1);
    for (const [box, { classId, pending }] of preparing) {
      const effect = pending[0];
      // A vector sample can't yield between rows. Wait for the last live effect to release.
      if (live.size && !effect.buildArt) {
        deferred++;
        continue;
      }
      if (!timeLeft()) break;
      if (!visible(box)) {
        preparing.delete(box);
        continue;
      }
      const w = box.clientWidth, h = box.clientHeight, u = h / 18;
      if (!w || !h) {
        preparing.delete(box);
        continue;
      }
      if (!timeLeft()) break; // Measuring a dirty layout may have used up this slice.
      try {
        if (effect.buildArt) {
          if (!artwork(effect, w / u, u, timeLeft)) break;
        } else if (!effect.sampled) sample(effect, w, h);
      } catch (error) {
        preparing.delete(box);
        console.warn("Bar effect preparation unavailable", error);
        continue;
      }
      pending.shift();
      if (!pending.length) {
        preparing.delete(box);
        prepared.set(box, { classId, w, h });
        sizes.observe(box);
      }
    }
    if (preparing.size > deferred) schedule();
  }
  function prepare(box, classId) {
    if ((preparing.get(box) || prepared.get(box))?.classId === classId) return;
    if (prepared.delete(box)) sizes.unobserve(box);
    const pending = classId ? [...effects.values()].filter(effect => effect.warmFor === classId && !effect.sampled) : [];
    if (pending.length) preparing.set(box, { classId, pending });
    else preparing.delete(box);
    schedule();
  }

  // ---- a change of the bar -----------------------------------------------------------
  // Where the page shows the end of the health and the size of the shield on it, in pixels. At
  // full HP it pins the shield to the right end, 5 pixels wide and over the health.
  const PINNED = 5,
    GLINT = 0.34; // seconds that a streak of light takes to cross a shield that a heal moved
  const shown = (w, hp, shield) => {
    const pinned = hp >= 1 && shield > 0 ? PINNED : 0;
    return { end: Math.min(hp * w, w - pinned), size: Math.max(shield * w, pinned), over: pinned ? 1 : 0 };
  };
  // The health a heal adds pushes the shield along. `room: [from, to]` of a heal is when it needs
  // that space: an ease over the time stays just ahead of what the heal paints. Below zero means
  // that the heal waits for the shield to get going.
  const roomOf = effect => effect.room || [0, 0.3];
  // A change with no effect of its own. At rest the page's own transition does this. While an
  // effect holds the bar it starts from what is painted, and a heal still playing makes way.
  const slide = { secs: 0.3, edge: (t, e) => mix(e.x0, e.x1, ease(seg(t, 0, 0.3))), draw() {} };

  // `from` and `to` are shares of the bar, from 0 to 1. `shield` has the same two for the shield.
  function change(box, effect, { from, to, shield = { from: 0, to: 0 } }) {
    if (!effect && !live.has(stages.get(box))) return;
    if (!visible(box)) return;
    // Read with the visibility check, before the first use appends its canvas.
    const w = box.clientWidth, h = box.clientHeight;
    const s = stageFor(box);
    measure(s, w, h);
    if (!s.w) return;
    const old = shown(s.w, from, shield.from),
      goal = (s.goal = shown(s.w, to, shield.to)),
      falls = to < from,
      heals = effect && to > from,
      broken = falls && shield.from > 0 && !(shield.to > 0);
    let start = clock;
    if (shield.from > 0 || shield.to > 0) {
      const [a, b] = heals ? roomOf(effect) : [0, broken ? 0.24 : 0.3];
      start += Math.max(0, -a);
      // `stays`: a shield that breaks shrinks where it stood and doesn't follow the health down.
      const [end, size, over] = ["end", "size", "over"].map(part => goal[part] - old[part]);
      s.glides.push({ start, a, b, end, size, over, heals, stays: broken });
    }
    if (to !== from) {
      const res = ["mana", "rage", "energy", "runic"].find(name => s.bar.classList.contains(name));
      const x0 = effect ? old.end : reached(s);
      const run = makeRun(effect || slide, { w: s.w, h: s.h, from: x0 / s.w, to: goal.end / s.w, res, start });
      run.hits = effect && falls;
      for (const e of s.runs) if (e.rising === falls && e.cut < 0) e.cut = clock - e.start;
      if (s.runs.length > 4) s.runs.shift();
      s.runs.push(run);
      s.lead = run; // The newest change moves the fill.
    }
    live.add(s);
    box.classList.add("bar-fx");
    draw(s);
    if (!frame) {
      last = performance.now();
      frame = requestAnimationFrame(tick);
    }
  }
  // The heals that still play, and how much of its room one has filled, from 0 to 1.
  const healsOn = s => s.runs.filter(e => e.rising && !e.still && e.cut < 0);
  const filled = e => ease(seg(clock - e.start, ...roomOf(e.effect)));
  // How far the health reads right now: to the end of the fill, or of a heal painted past it.
  function reached(s) {
    return Math.max(s.edge, ...healsOn(s).map(e => mix(e.x0, e.x1, filled(e))));
  }
  function draw(s) {
    try {
      paint(s);
    } catch (error) {
      // An effect is only decoration. The bar already shows its value.
      release(s);
      console.warn("Bar effect unavailable", error);
    }
  }
  function paint(s) {
    const { box, c, dpr, pad } = s;
    s.runs = s.runs.filter(e => {
      const t = clock - e.start;
      return t < e.effect.secs && (e.cut < 0 || t < e.cut + 0.13);
    });
    s.glides = s.glides.filter(g => clock - g.start < g.b + (g.heals ? GLINT : 0));
    if (!s.runs.includes(s.lead)) s.lead = null;
    if (!s.runs.length && !s.glides.length) return release(s);
    if (s.lead || s.glides.length) hold(s);
    else handBack(s);
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, s.canvas.width, s.canvas.height);
    c.setTransform(dpr, 0, 0, dpr, pad * dpr, pad * dpr);
    let move = both();
    for (const e of s.runs) {
      const t = (e.now = clock - e.start);
      if (t < 0) continue; // It waits for the shield.
      const stay = e.cut < 0 ? 1 : 1 - seg(t, e.cut, e.cut + 0.13);
      // Whatever an effect still shows at its end fades out, so nothing vanishes in one frame.
      e.fade = (e.still ? 0.6 : 1) * stay * (1 - seg(t, e.effect.secs - 0.15, e.effect.secs));
      if (e.fade > 0) {
        c.save();
        c.lineCap = "round";
        c.lineJoin = "round";
        e.effect.draw(c, t, e);
        c.restore();
      }
      if (e.effect.move && !e.still) move = both(move, calm(e.effect.move(t, e) || {}, stay));
    }
    const { x, y, size, number } = move;
    box.style.transform =
      x || y || size !== 1 ? `translate(${x.toFixed(2)}px,${y.toFixed(2)}px) scale(${size.toFixed(4)})` : "";
    s.text.style.transform = number === 1 ? "" : `translate(-50%,-50%) scale(${number.toFixed(3)})`;
  }

  // Draws the ends of the health and the shield where the effects have them. The inline styles
  // already hold the real values.
  function hold(s) {
    const { w, lead, goal, box } = s;
    let edge = goal.end;
    if (lead) {
      const t = clock - lead.start;
      if (t < 0) edge = lead.x0;
      else if (lead.effect.edge && !lead.still) edge = lead.effect.edge(t, lead);
    }
    // A heal that hasn't filled yet keeps the health back when a newer one starts.
    for (const e of healsOn(s)) if (e !== lead && filled(e) < 1) edge = Math.min(edge, e.x0);
    s.edge = clamp(edge, 0, w);
    const set = (name, px) => box.style.setProperty("--bar-fx-" + name, px.toFixed(2) + "px");
    // Every change moves the shield by its own share, so they add up to one smooth glide.
    let { end, size, over } = goal,
      glint = 0;
    for (const g of s.glides) {
      const t = clock - g.start,
        left = 1 - ease(seg(t, g.a, g.b));
      end -= g.end * (g.stays ? Math.ceil(left) : left);
      size -= g.size * left;
      over -= g.over * (g.heals ? 1 - ease(seg(t, g.b, g.b + GLINT)) : left);
      if (g.heals) glint = Math.max(glint, seg(t, g.b - 0.04, g.b + GLINT));
    }
    // Under a heal's paint the old health goes on for one more pixel. Its end mostly falls inside
    // a pixel of the screen, and what lies behind it would show there as a thin line.
    const under = lead && lead.rising && !lead.still && lead.effect !== slide && s.edge === lead.x0;
    set("edge", under ? clamp(end, s.edge, s.edge + 1) : s.edge);
    if (s.shield) {
      // The shield reaches left behind the health, so a heal that fills unevenly shows it and
      // not the empty bar. Not under a hit, there the lost health would read as more shield.
      const back = s.runs.some(e => e.hits && e.cut < 0) ? 0 : end;
      size = size < 0.5 ? 0 : Math.min(size, w - end);
      set("shield-left", end - back);
      set("shield-width", size && back + size);
      set("shield-back", size && back);
      set("shield-size", size);
      // The sliver of a full bar lies over red health at rest, so it turns that color on the way.
      box.style.setProperty("--bar-fx-over", clamp(over).toFixed(3));
      box.style.setProperty("--bar-fx-glint", glint.toFixed(3));
    }
    box.classList.add("bar-fx-moving");
  }
  // Gives both back to the page. They first take their real values, and the browser has to see
  // that before the class goes. Or the page's transition slides from the last drawn frame, and
  // after a long frame that would fill the heal a second time.
  function handBack(s) {
    const { box, bar, shield } = s;
    if (!box.classList.contains("bar-fx-moving")) return;
    box.style.setProperty("--bar-fx-edge", bar.style.width);
    if (shield) {
      box.style.setProperty("--bar-fx-shield-left", shield.style.left);
      box.style.setProperty("--bar-fx-shield-width", shield.style.width);
      box.style.setProperty("--bar-fx-shield-back", "0px");
    }
    void box.offsetWidth;
    box.classList.remove("bar-fx-moving");
  }
  function release(s) {
    live.delete(s);
    if (!live.size) schedule();
    handBack(s);
    s.runs.length = s.glides.length = 0;
    s.lead = null; // A stopped run may still own its sampling grid.
    s.canvas.width = s.canvas.height = s.w = 0; // A bar at rest holds no canvas memory.
    s.edge = 0;
    s.box.style.transform = s.text.style.transform = "";
    s.box.classList.remove("bar-fx");
  }
  function tick(now) {
    clock += Math.max(0, Math.min(50, now - last)) / 1000;
    last = now;
    const began = performance.now();
    for (const s of [...live]) if (!visible(s.box)) release(s);
    for (const s of [...live]) draw(s);
    // A device that can't keep up gets coarser pixels, not a slower duel.
    load += (performance.now() - began - load) * 0.12;
    if (load > 10 && detail > 0.3) {
      detail *= 0.8;
      load = 7;
    } else if (load < 4 && detail < 1) detail = Math.min(1, detail * 1.02);
    frame = live.size ? requestAnimationFrame(tick) : 0;
    window.barLooks?.afterEffects?.(now);
  }
  function stop(box) {
    if (!box) {
      preparing.clear();
      prepared.clear();
      sizes.disconnect();
      if (idle !== null) {
        if (window.requestIdleCallback) cancelIdleCallback(idle);
        else clearTimeout(idle);
        idle = null;
      }
    }
    for (const s of [...live]) if (!box || s.box === box) release(s);
    if (live.size) return;
    cancelAnimationFrame(frame);
    frame = 0;
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stop();
  });
  window.addEventListener("pagehide", () => stop());
  // Phones also resize the page when their toolbars hide. Only a new bar size ends an effect.
  window.addEventListener("resize", () => {
    for (const s of [...live]) if (s.box.clientWidth !== s.w || s.box.clientHeight !== s.h) release(s);
  });

  window.barFx = {
    prepare,
    get pending() { return Boolean(frame); },
    play(box, id, values) {
      change(box, effects.get(id), values);
    },
    slide(box, values) {
      change(box, null, values);
    },
    stop,
    has: id => effects.has(id),
    // duel-bar-looks.js says what a kind of bar looks like, or null for the plain one.
    wear(kind, colors) {
      worn[kind] = colors;
      if (kind !== "health") return;
      redden(colors ? colors.red : PLAIN);
      health = ramp(RED);
    },
    add: (id, effect) => effects.set(id, effect),
    kit: {
      artwork,
      TAU,
      clamp,
      seg,
      ease,
      out,
      inn,
      back,
      mix,
      dist,
      hash,
      tone,
      glow,
      poly,
      down,
      slab,
      cool,
      inside,
      behind,
      rim,
      blade,
      layered,
      drop,
      shards,
      spark,
      RED,
      GREEN,
      worn,
      blood,
      noise,
      soft,
      seam,
      core,
      cell,
      ridge,
      rgba,
      ramp,
      veil,
      blend,
      shine,
      lit,
      gloss,
      over,
      settle,
      gleam,
      melt,
      HEALTH,
      WARM,
      field,
      bloomed,
      kick,
      both,
      place,
      TOP,
      LOW,
    },
  };
})();
