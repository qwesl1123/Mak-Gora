// Still water, the Stealthed transition. The word is light on the floor of a pool.
// Rough water bends the light into a moving net, and as the water goes still the
// net settles into the letters. Leaving stealth stirs the water up again.
(() => {
  const clamp = x => Math.max(0, Math.min(1, x));
  const smooth = x => { x = clamp(x); return x * x * (3 - 2 * x); };
  const mix = (a, b, p) => a + (b - a) * p;
  const rand = n => { const v = Math.sin(n * 127.1 + 311.7) * 43758.5453; return v - Math.floor(v); };
  const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));

  // The shape of the surface, woven once: soft noise on a tile that repeats without a seam.
  const TILE = 128, clouds = new Float32Array(TILE * TILE);
  for (const [knots, weight] of [[8, .56], [16, .28], [32, .14], [64, .07]]) {
    const heights = Float32Array.from({ length: knots * knots }, (_, i) => rand(i + knots * 977));
    const knot = (i, j) => heights[(j % knots) * knots + i % knots];
    const span = TILE / knots, ease = Float32Array.from({ length: span }, (_, i) => smooth(i / span));
    for (let j = 0; j < knots; j++) for (let i = 0; i < knots; i++) {
      const nw = knot(i, j), ne = knot(i + 1, j), sw = knot(i, j + 1), se = knot(i + 1, j + 1);
      for (let v = 0; v < span; v++) for (let u = 0; u < span; u++) {
        clouds[(j * span + v) * TILE + i * span + u] += weight * mix(mix(nw, ne, ease[u]), mix(sw, se, ease[u]), ease[v]);
      }
    }
  }
  function cloud(x, y) {
    const i = Math.floor(x), j = Math.floor(y), u = x - i, v = y - j;
    const a = i & TILE - 1, b = i + 1 & TILE - 1, above = (j & TILE - 1) * TILE, below = (j + 1 & TILE - 1) * TILE;
    return mix(mix(clouds[above + a], clouds[above + b], u), mix(clouds[below + a], clouds[below + b], u), v);
  }

  function sheetOf(width, height) {
    const sheet = document.createElement("canvas");
    sheet.width = Math.max(1, Math.ceil(width));
    sheet.height = Math.max(1, Math.ceil(height));
    return sheet;
  }

  // Lengths are in units, 19 to the font size. The net reaches at most 10 past the word.
  const ROOM = 16;

  function prepare(c, { word, col, base, spacing, foot, sx, sy, x, y }) {
    const widths = [...word].map(letter => c.measureText(letter).width + spacing);
    const half = widths.reduce((sum, width) => sum + width, 0) / 2;

    // Draw the word on a sheet of its own that shares the canvas' pixel grid. Use the real
    // text's color, because browsers draw light and dark letters at different weights.
    const left = Math.floor(x - (half + ROOM) * sx), top = Math.floor(y - (foot + ROOM) * sy);
    const sheet = sheetOf(2 * (half + ROOM) * sx, 2 * (foot + ROOM) * sy), { width, height } = sheet;
    const g = sheet.getContext("2d", { willReadFrequently: true });
    g.setTransform(sx, 0, 0, sy, x - left, y - top);
    g.font = c.font;
    g.fillStyle = base;
    let edge = -half;
    [...word].forEach((letter, i) => { g.fillText(letter, edge, foot); edge += widths[i]; });
    g.setTransform(1, 0, 0, 1, 0, 0);

    // Each pixel of the word becomes a grain of light: where it rests and how strong it is.
    const seen = g.getImageData(0, 0, width, height).data, grains = [];
    for (let i = 0; i < width * height; i++) {
      const ink = seen[i * 4 + 3];
      if (ink > 5) grains.push({ x: (left + i % width + .5 - x) / sx, y: (top + Math.floor(i / width) + .5 - y) / sy, ink: ink / 255 });
    }

    const light = new Float32Array(width * height), frame = g.createImageData(width, height), pixels = frame.data;
    const west = -half - 4, north = foot - 17.2, columns = Math.ceil(2 * half + 10), rows = 26;
    const surface = new Float32Array((columns + 1) * (rows + 1));
    const rest = rgb(base), wet = rgb(col);
    const glow = [2, 4, 8].map(part => sheetOf(width / part, height / part));

    // depth: how far the light travels through the water. time: how far the waves have moved.
    // heat: how much of the class color shows once the light is back in the letters.
    function shine(depth, time, alpha, heat) {
      if (alpha <= 0) return;
      const loose = Math.min(1, depth / 14), color = rest.map((v, i) => mix(v, wet[i], Math.max(heat, loose)));
      for (let j = 0, i = 0; j <= rows; j++) for (let k = 0; k <= columns; k++, i++) {
        const u = west + k, v = north + j;
        surface[i] = cloud(u * .34 + time * 10, v * .62 + time * 5) + .55 * cloud(u * .62 - time * 15 + 40, v - time * 9 + 9);
      }

      // Send four rays through each pixel, so the net is drawn in lines and not in dots.
      light.fill(0);
      const nudge = loose * .25 / sx;
      for (const grain of grains) for (let ray = 0; ray < 4; ray++) {
        const u = grain.x + (ray & 1 ? nudge : -nudge), v = grain.y + (ray & 2 ? nudge : -nudge);
        // The slope of the water above bends the ray.
        const across = Math.max(0, Math.min(columns - .001, u - west)), down = Math.max(0, Math.min(rows - .001, v - north));
        const i = Math.floor(across), j = Math.floor(down), at = j * (columns + 1) + i, under = at + columns + 1;
        const nw = surface[at], ne = surface[at + 1], sw = surface[under], se = surface[under + 1];
        const px = (u - mix(ne - nw, se - sw, down - j) * depth * 3.1) * sx + x - left - .5;
        const py = (v - mix(sw - nw, se - ne, across - i) * depth * 1.6) * sy + y - top - .5;
        // Share it between the four pixels it lands on.
        const p = px - Math.floor(px), q = py - Math.floor(py), share = grain.ink * alpha / 4;
        const spot = Math.floor(py) * width + Math.floor(px);
        light[spot] += share * (1 - p) * (1 - q);
        light[spot + 1] += share * p * (1 - q);
        light[spot + width] += share * (1 - p) * q;
        light[spot + width + 1] += share * p * q;
      }

      // Where rays pile up the light burns out toward white.
      for (let i = 0; i < light.length; i++) {
        pixels[i * 4 + 3] = Math.min(1, light[i]) * 255;
        if (!light[i]) continue;
        const burn = clamp((light[i] - 1) * .36);
        pixels[i * 4] = mix(color[0], 255, burn);
        pixels[i * 4 + 1] = mix(color[1], 255, burn);
        pixels[i * 4 + 2] = mix(color[2], 255, burn);
      }
      g.putImageData(frame, 0, 0);
      c.setTransform(1, 0, 0, 1, 0, 0);
      c.drawImage(sheet, left, top);

      // A soft glow: the same picture halved three times and laid back on as light.
      const strength = .34 * Math.max(loose, heat * .7);
      if (strength < .01) return;
      glow.reduce((from, to) => {
        const h = to.getContext("2d");
        h.globalCompositeOperation = "copy";
        h.drawImage(from, 0, 0, to.width, to.height);
        return to;
      }, sheet);
      c.globalCompositeOperation = "lighter";
      c.globalAlpha = strength * .6;
      c.drawImage(glow[1], left, top, width, height);
      c.globalAlpha = strength;
      c.drawImage(glow[2], left, top, width, height);
    }

    return (t, act) => act === "enter"
      ? shine(84 * (1 - clamp(t / .76)) ** 2, t * .8, smooth(t / .1), 1 - smooth((t - .62) / .32))
      : shine(96 * clamp(t / .7) ** 1.7, 1 + t * .9, 1 - smooth((t - .27) / .32), smooth(t / .08));
  }

  statusEffects.water = {
    units: 19, enter: .98, leave: .84, uncover: .84, prepare,
    // The last frames of the entrance are the plain word, so the real text comes back under
    // them at once. On the way out the drawing clears itself, and the canvas never fades.
    fade: (t, act) => act === "enter" ? [t < .84 ? 0 : 1, 1 - smooth((t - .84) / .14)]
      : [smooth((t - (act === "uncover" ? .38 : .54)) / .22), 1],
  };
})();
