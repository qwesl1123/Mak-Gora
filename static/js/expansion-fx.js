// The lettering of an expansion's name, and the rotten ground under it.
//
//   expansionFx.title(element, { name, picture, colors, stack })
//   expansionFx.ground(canvas, { colors })
//
// A picture replaces the lettering: nothing else on the page has to change.
// Both draw only while they are on the screen, at 30 frames a second, and both move on every
// device: the owner wants motion whatever the device's reduced motion setting says.
// Without WebGL the name stays plain text and the ground stays black.
window.expansionFx = (() => {
  "use strict";
  const N = 256;
  const STONE = ["#040103", "#150409", "#45060f", "#a30a1c", "#ec2230", "#ff8a78"];

  // ── One tileable noise picture: clouds, other clouds, veins, grain ──────────
  let noisePixels;
  function noise() {
    if (noisePixels) return noisePixels;
    let seed = 90210;
    const rand = () => {
      seed ^= seed << 13; seed ^= seed >>> 17; seed ^= seed << 5;
      return (seed >>> 0) / 4294967296;
    };
    const layer = (first, octaves, vein) => {
      const out = new Float32Array(N * N);
      let weight = 1;
      for (let o = 0, n = first; o < octaves; o++, n *= 2, weight *= 0.55) {
        const grid = Float32Array.from({ length: n * n }, rand), step = N / n;
        for (let y = 0; y < N; y++) {
          const gy = y / step, iy = gy | 0, fy = gy - iy, sy = fy * fy * (3 - 2 * fy), a = iy * n, b = ((iy + 1) % n) * n;
          for (let x = 0; x < N; x++) {
            const gx = x / step, ix = gx | 0, fx = gx - ix, sx = fx * fx * (3 - 2 * fx), r = (ix + 1) % n;
            const top = grid[a + ix] + (grid[a + r] - grid[a + ix]) * sx, low = grid[b + ix] + (grid[b + r] - grid[b + ix]) * sx;
            const v = top + (low - top) * sy;
            out[y * N + x] += weight * (vein ? 1 - Math.abs(2 * v - 1) : v);
          }
        }
      }
      let lo = Infinity, hi = -Infinity;
      for (const v of out) { if (v < lo) lo = v; if (v > hi) hi = v; }
      return out.map(v => (v - lo) / (hi - lo));
    };
    const parts = [layer(4, 5), layer(6, 5), layer(5, 4, true), layer(32, 3)];
    noisePixels = new Uint8Array(N * N * 4);
    parts.forEach((part, c) => part.forEach((v, i) => { noisePixels[i * 4 + c] = v * 255; }));
    return noisePixels;
  }

  const VERTEX = "attribute vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }";
  const COMMON = `
    precision highp float;
    uniform vec2 R;          // canvas in pixels
    uniform float T, U;      // seconds, and pixels per CSS pixel
    uniform sampler2D noiseMap;
    uniform vec3 C[6];
    vec4 tex(vec2 p) { return texture2D(noiseMap, p); }
    float seg(float a, float b, float x) { return clamp((x - a) / (b - a), 0., 1.); }
    // Black crust to glowing blood, with the stops of the bar effect Death and Decay.
    vec3 rot(float v) {
      vec3 c = mix(C[0], C[1], seg(0., .24, v));
      c = mix(c, C[2], seg(.24, .46, v));
      c = mix(c, C[3], seg(.46, .70, v));
      c = mix(c, C[4], seg(.70, .88, v));
      return mix(c, C[5], seg(.88, 1.05, v));
    }
    // Veins that glow in dead ground: 0 is black, 1 is hot.
    float rotten(vec2 p, float heat) {
      vec4 w = tex(p * .5 + vec2(.12, .03));
      vec2 q = p + (w.rg - .5) * .16;
      float clot = tex(q + vec2(0., T * .012)).r;
      float vein = pow(tex(q * 1.35 - vec2(T * .009, 0.)).b, 7.);
      return .08 + clot * clot * (.36 + .22 * heat) + vein * (.3 + .55 * heat) * (.25 + .75 * clot);
    }`;

  // ── The ground: a round of corrupted earth on a stone floor, seen from a low camera ──
  const GROUND = COMMON + `
    uniform float horizon;   // from the top, as a share of the height
    void main() {
      vec2 px = vec2(gl_FragCoord.x, R.y - gl_FragCoord.y);
      // Wide on a desktop, and close to the camera on a phone, where the ground runs off both sides.
      float H = horizon * R.y, unit = min(R.y * .92, R.x * 1.9);
      float x = (px.x - R.x * .5) / unit, y = (px.y - H) / unit;
      // The floor: distance grows toward the horizon.
      const float CAM = .34, FAR = 1.12;
      float reach = clamp(R.x / R.y, 1.15, 1.5) * .52;
      vec3 col = vec3(0.);
      float a = 0., heat = .42 + .2 * sin(T * .55) + .12 * sin(T * 1.31);
      if (y > .012) {
        float s = CAM / y;
        vec2 w = vec2(x * s, s - FAR) / reach;
        float r = length(w), mist = seg(.012, .16, y);
        float n = tex(w * .32 + .4).g;
        float d = .9 + .16 * n - r;
        // Flagstones in the dark, lit by what lies between them.
        vec2 tile = w * 2.6 + vec2(.0, .2);
        tile.x += .5 * mod(floor(tile.y), 2.);
        vec2 e = abs(fract(tile) - .5);
        float joint = smoothstep(.455, .5, max(e.x, e.y) + (n - .5) * .03);
        float grain = tex(w * .7).a * .5 + tex(w * .21 + .3).r * .5;
        float near = exp(-max(r - 1., 0.) * 2.6);
        vec3 stone = vec3(.055, .040, .036) * (.35 + .9 * grain) * (1. - .7 * joint);
        stone += rot(.62) * near * near * (.16 + .5 * joint * near) * (.6 + .8 * heat);
        col = stone; a = mist;
        if (d > 0.) {
          // A slow whirl: arms that run into the middle.
          float ang = atan(w.y, w.x) / 6.2831853;
          float arm = tex(vec2(ang * 2. + (1. - r) * .62 + T * .030, r * .34 + .1)).r;
          float thin = pow(tex(vec2(ang * 3. + (1. - r) * .8 + T * .046, r * .24 + .35)).b, 6.);
          float border = exp(-pow((d - .035) / .032, 2.));
          float v = .02 + arm * arm * (.34 + .34 * heat) + thin * arm * (.35 + .8 * heat)
                  + border * (.44 + .3 * n + .12 * heat) + .16 * heat * exp(-r * r * 5.);
          float crack = pow(tex(w * .55 + tex(w * .3).rg * .12).b, 9.);
          v = max(v, rotten(w * .42, heat) * .8) + crack * (.22 + .4 * heat) * (.3 + arm) * seg(1.25, .5, r);
          col = mix(col, rot(v), min(1., d * 26.) * .97);
        }
        col *= .25 + .75 * mist;
      }
      // Black smoke stands on the border, on the far side and on the near one.
      float k = x * x + 1., root = FAR * FAR - k * (FAR * FAR - reach * reach);
      if (root > 0.) {
        root = sqrt(root);
        float wide = clamp(root / reach * 1.6, 0., 1.);
        for (int i = 0; i < 2; i++) {
          float foot = CAM * k / (FAR + (i == 0 ? root : -root));
          float tall = i == 0 ? .44 : .36;
          float h = (foot + .02 - y) / tall;
          if (h > 0. && h < 1.) {
            float fume = (1. - h) * min(1., h * 9.);
            float sway = (tex(vec2(y * .5 + T * .05, .7)).r - .5) * .16 * h;
            vec2 q = vec2((x + sway) * 1.15 + float(i) * .37, y * .62 + T * (.085 + .02 * float(i)));
            float f = tex(q).r * .62 + tex(q * 2.3 + vec2(0., T * .06)).g * .38;
            float v = (f - .22) * 1.55 * (.4 + fume);
            float al = seg(.02, .42, v) * pow(fume, .5) * wide * .94;
            vec3 smoke = mix(C[0] * .8, mix(C[1], C[2], .75), seg(.25, .8, v));
            smoke += C[3] * .6 * seg(.32, .85, v) * (1. - h) * (.6 + heat);
            col = mix(col, smoke, al); a = max(a, al);
          }
        }
      }
      // Sparks torn off the ground.
      for (int i = 0; i < 3; i++) {
        float f = float(i), size = 34. - 7. * f;
        vec2 g = vec2(px.x / U / size + f * 7.3 + .35 * sin(T * .7 + px.y / U * .02 + f), px.y / U / size + T * (.9 + .35 * f));
        vec2 id = floor(g), u = fract(g) - .5;
        float h1 = fract(sin(dot(id, vec2(127.1, 311.7)) + f) * 43758.5453), h2 = fract(h1 * 91.7);
        if (h1 > .86) {
          vec2 o = (vec2(h2, fract(h1 * 57.3)) - .5) * .6;
          float spark = smoothstep(.075, .0, length((u - o) * vec2(1., .62)));
          float zone = exp(-pow(x / .55, 2.)) * seg(-.42, -.02, y) * (1. - seg(.1, .5, y));
          float twinkle = .4 + .6 * abs(sin(T * (2. + 3. * h2) + h1 * 40.));
          col += (C[4] + C[5] * .35) * spark * zone * twinkle; a = max(a, spark * zone);
        }
      }
      gl_FragColor = vec4(col * a, a);
    }`;

  // ── The lettering: bone and cold steel, eaten from below ────────────────────
  const TITLE = COMMON + `
    uniform sampler2D word;  // red: letters, green: a little blurred, blue: far blurred, alpha: row
    uniform vec2 box;        // the canvas in ems
    void main() {
      vec2 uv = vec2(gl_FragCoord.x, R.y - gl_FragCoord.y) / R, p = uv * box;
      vec4 m = texture2D(word, uv);
      vec2 e = vec2(.012) / box;
      vec2 g = vec2(texture2D(word, uv + vec2(e.x, 0.)).g - texture2D(word, uv - vec2(e.x, 0.)).g,
                    texture2D(word, uv + vec2(0., e.y)).g - texture2D(word, uv - vec2(0., e.y)).g);
      float row = m.a;       // 0 at the top of a letter, 1 at its foot
      float cloud = tex(p * .23 + .2).r, fine = tex(p * .8 + .6).g, grit = tex(p * 1.7).a;
      float heat = .5 + .28 * sin(T * .9 + p.x * .7) + .15 * sin(T * 2.1);

      // Metal: a cold light from above, the red ground below.
      vec3 n = normalize(vec3(-g * 5.5, .62));
      float key = max(0., dot(n, normalize(vec3(-.42, -.74, .52)))), low = max(0., dot(n, normalize(vec3(.15, .9, .3))));
      float edge = max(0., dot(reflect(normalize(vec3(.42, .74, -.6)), n), vec3(0., 0., 1.)));
      vec3 metal = mix(vec3(.93, .88, .80), vec3(.36, .33, .335), seg(.0, .85, row + (cloud - .5) * .35));
      metal *= .34 + 1.05 * key + (grit - .5) * .22;
      metal += vec3(1., .96, .9) * pow(edge, 14.) * .55;
      // A narrow light wanders over the steel.
      float sheen = exp(-pow((p.x - p.y * .45 - mod(T * 1.7, box.x + 9.) + 2.) / .34, 2.));
      metal += vec3(1., .93, .84) * sheen * .5 * (.4 + key);
      metal += C[4] * low * .55 * seg(.35, 1., row) * (.6 + heat);

      // The rot climbs from the foot. Where it ends, the steel still burns.
      float line = row * 1.15 + (cloud - .5) * .85 + (fine - .5) * .5 - .84 + .03 * sin(T * .8 + p.x * 2.);
      float dead = smoothstep(-.015, .035, line);
      float seam = exp(-pow(line / .035, 2.));
      vec3 crust = rot(rotten(p * .62, heat) * (1. + .5 * low) + .16 * key + .10);
      crust += (vec3(.20, .15, .14) * key + vec3(.55, .42, .38) * pow(edge, 10.) * .5) * (.5 + grit);
      vec3 col = mix(metal, crust, dead) + (C[4] * .9 + C[5] * .5) * seam * (.55 + .6 * heat);
      // Bites out of the dead edges.
      float bite = smoothstep(.0, .06, m.g - .52 - .30 * dead * seg(.52, .9, fine * .6 + grit * .4 + .12 * row));
      float ink = m.r * mix(1., bite, dead);
      col += C[4] * .55 * dead * (1. - bite) * (.5 + heat);

      // Behind the letters: darkness to read them on, then heat that licks upward.
      vec2 lick = vec2((tex(vec2(p.x * .5, p.y * .35 + T * .11)).r - .5) * .34, .16 * tex(vec2(p.x * .42 + .3, p.y * .3 + T * .16)).g);
      float glow = texture2D(word, uv + lick / box).b, near = m.b;
      float flame = glow * glow * (.55 + .75 * tex(vec2(p.x * .55, p.y * .5 + T * .22)).r) * seg(-.1, .9, row + .25);
      vec3 back = C[3] * flame * 1.5 * (.65 + .5 * heat) + C[4] * flame * flame * .9;
      float dark = min(1., near * 1.5) * .72;
      vec3 outc = mix(back, col, ink);
      float al = mix(clamp(dark + flame * .9, 0., 1.), 1., ink);
      // Nothing may show the canvas's own edge.
      vec2 rim = smoothstep(vec2(0.), vec2(.10), uv) * smoothstep(vec2(0.), vec2(.10), 1. - uv);
      al *= mix(rim.x * rim.y, 1., ink);
      gl_FragColor = vec4(outc * mix(rim.x * rim.y, 1., ink), al);
    }`;

  // ── WebGL, kept alive ───────────────────────────────────────────────────────
  const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255);
  function program(gl, source) {
    const made = gl.createProgram();
    for (const [type, text] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, source]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS) && !gl.isContextLost()) throw Error(gl.getShaderInfoLog(shader));
      gl.attachShader(made, shader);
    }
    gl.linkProgram(made);
    gl.useProgram(made);
    return made;
  }
  function texture(gl, unit, wrap, load) {
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    load();
    for (const side of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, side, wrap);
    for (const filter of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, filter, gl.LINEAR);
  }

  // Runs one shader on one canvas. `measure()` returns { width, height, scale } in CSS pixels and
  // pixels per CSS pixel, `dress(gl, at)` loads what the shader needs after every new size.
  function stage(canvas, source, colors, measure, dress) {
    let gl, at, size, seen = false, frame = 0, last = 0;
    const born = performance.now();
    function setUp() {
      gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: false, powerPreference: "low-power" });
      if (!gl) return false;
      const made = program(gl, source), names = {};
      at = name => (names[name] ??= gl.getUniformLocation(made, name));
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
      gl.vertexAttribPointer(gl.getAttribLocation(made, "p"), 2, gl.FLOAT, false, 0, 0);
      gl.enableVertexAttribArray(gl.getAttribLocation(made, "p"));
      texture(gl, 0, gl.REPEAT, () => gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, N, N, 0, gl.RGBA, gl.UNSIGNED_BYTE, noise()));
      gl.uniform1i(at("noiseMap"), 0);
      gl.uniform3fv(at("C"), new Float32Array((colors?.length === 6 ? colors : STONE).flatMap(rgb)));
      size = "";
      return true;
    }
    function resize() {
      if (!gl || gl.isContextLost()) return;
      const next = measure();
      if (!next || !(next.width > 0 && next.height > 0)) return;
      const key = [next.width, next.height, next.scale].join();
      if (key === size) return;
      size = key;
      canvas.width = Math.round(next.width * next.scale);
      canvas.height = Math.round(next.height * next.scale);
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.uniform2f(at("R"), canvas.width, canvas.height);
      gl.uniform1f(at("U"), next.scale);
      dress?.(gl, at, next);
      draw(performance.now());
    }
    function draw(now) {
      if (!size || gl.isContextLost()) return;
      gl.uniform1f(at("T"), 6 + ((now - born) / 1000) % 3600);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    }
    function loop(now) {
      frame = requestAnimationFrame(loop);
      if (now - last < 31) return;
      last = now;
      draw(now);
    }
    function sync() {
      const run = seen && !document.hidden && gl && !gl.isContextLost();
      if (run && !frame) frame = requestAnimationFrame(loop);
      if (!run && frame) { cancelAnimationFrame(frame); frame = 0; }
    }
    let works = false;
    try { works = setUp(); } catch (error) { console.warn(error); }
    if (!works) return null;
    canvas.addEventListener("webglcontextlost", event => { event.preventDefault(); sync(); });
    canvas.addEventListener("webglcontextrestored", () => { setUp(); resize(); sync(); });
    new IntersectionObserver(([entry]) => { seen = entry.isIntersecting; if (seen) resize(); sync(); }, { rootMargin: "80px" }).observe(canvas);
    document.addEventListener("visibilitychange", sync);
    addEventListener("pageshow", sync);
    return { resize };
  }

  // ── Words into a picture ────────────────────────────────────────────────────
  const SMALL = /^(and|of|the|in|to|a|&)$/i;
  // Big words stand in capitals with a taller first letter, small ones float between two lines.
  function compose(name, stack) {
    const c = document.createElement("canvas").getContext("2d");
    const font = size => `900 ${size}px Cinzel, "Times New Roman", serif`;
    const pieces = name.split(/\s+/).map(word => {
      const small = SMALL.test(word);
      const letters = [...word.toUpperCase()].map((text, i) => {
        const size = small ? 0.34 : i ? 1 : 1.24;
        c.font = font(100);
        return { text, size, wide: (c.measureText(text).width / 100) * size + (small ? 0.05 : 0.035) };
      });
      return { small, letters, wide: letters.reduce((sum, l) => sum + l.wide, 0) };
    });
    const CAP = 0.71, marks = [];
    let width = 0, height = 0;
    if (stack) {
      const widest = Math.max(...pieces.map(p => p.wide));
      width = widest;
      let y = 0;
      for (const p of pieces) {
        y += p.small ? 0.40 : 1.24 * CAP;
        marks.push({ ...p, x: (widest - p.wide) / 2, y: p.small ? y - 0.06 : y, row: p.small ? 0.34 * CAP : 1.0 * CAP });
        y += p.small ? 0.06 : 0.13;
      }
      height = y - 0.13;
    } else {
      let x = 0;
      pieces.forEach((p, i) => {
        if (i) x += p.small || pieces[i - 1].small ? 0.2 : 0.34;
        marks.push({ ...p, x, y: p.small ? 1.24 * CAP - 0.29 : 1.24 * CAP, row: p.small ? 0.34 * CAP : CAP });
        x += p.wide;
      });
      width = x;
      height = 1.24 * CAP;
    }
    return { marks, width, height, stack, font };
  }
  // Letters, two blurs of them, and how far down its own letter each point is.
  function paint(plan, em, pad) {
    const w = Math.ceil((plan.width + pad * 2) * em), h = Math.ceil((plan.height + pad * 2) * em);
    const canvas = document.createElement("canvas");
    canvas.width = w; canvas.height = h;
    const c = canvas.getContext("2d", { willReadFrequently: true });
    c.fillStyle = "#fff";
    c.textBaseline = "alphabetic";
    const rows = new Float32Array(h).fill(-1);
    for (const m of plan.marks) {
      let x = (m.x + pad) * em;
      const y = (m.y + pad) * em;
      for (const l of m.letters) {
        c.font = plan.font(l.size * em);
        c.fillText(l.text, x, y);
        x += l.wide * em;
      }
      if (!m.small || plan.stack) for (let j = Math.max(0, Math.floor(y - m.row * em * 1.24)); j < Math.min(h, y + 2); j++) rows[j] = Math.max(0, (j - y + m.row * em) / (m.row * em));
      if (m.small) {
        // Two lines like blades: over and under the word, or on both sides of it when it has a row to itself.
        const blade = (ax, bx, by, t) => {
          c.beginPath(); c.moveTo(ax, by); c.lineTo((ax + bx) / 2, by - t); c.lineTo(bx, by); c.lineTo((ax + bx) / 2, by + t); c.fill();
        };
        const left = (m.x + pad) * em, right = left + m.wide * em, t = Math.max(0.6, 0.014 * em);
        if (plan.stack) {
          const mid = y - 0.12 * em, reach = Math.min(0.9, plan.width * 0.3) * em;
          blade(left - 0.12 * em - reach, left - 0.12 * em, mid, t);
          blade(right + 0.08 * em, right + 0.08 * em + reach, mid, t);
        } else {
          blade(left - 0.05 * em, right, y - 0.38 * em, t);
          blade(left - 0.05 * em, right, y + 0.13 * em, t);
        }
      }
    }
    // Rows between two words carry on from the nearest one.
    let hold = 0;
    for (let j = 0; j < h; j++) { if (rows[j] < 0) rows[j] = j && rows[j - 1] > 0.5 ? 1 : hold; hold = rows[j]; }
    const ink = c.getImageData(0, 0, w, h).data, word = new Uint8Array(w * h * 4);
    const sharp = new Float32Array(w * h);
    for (let i = 0; i < sharp.length; i++) sharp[i] = ink[i * 4 + 3] / 255;
    const blur = (from, radius, times) => {
      let a = Float32Array.from(from), b = new Float32Array(a.length);
      const r = Math.max(1, Math.round(radius)), k = 1 / (2 * r + 1);
      const pass = (src, dst, count, length, step, jump) => {
        for (let line = 0; line < count; line++) {
          let base = line * jump, sum = 0;
          for (let i = 0; i <= r; i++) sum += i < length ? src[base + i * step] : 0;
          for (let i = 0; i < length; i++) {
            dst[base + i * step] = sum * k;
            sum += (i + r + 1 < length ? src[base + (i + r + 1) * step] : 0) - (i - r >= 0 ? src[base + (i - r) * step] : 0);
          }
        }
      };
      for (let t = 0; t < times; t++) { pass(a, b, h, w, 1, w); pass(b, a, w, h, w, 1); }
      return a;
    };
    const soft = blur(sharp, 0.018 * em, 2), wide = blur(sharp, 0.085 * em, 3);
    for (let i = 0; i < sharp.length; i++) {
      word[i * 4] = sharp[i] * 255;
      word[i * 4 + 1] = soft[i] * 255;
      word[i * 4 + 2] = Math.min(1, wide[i] * 1.5) * 255;
      word[i * 4 + 3] = rows[(i / w) | 0] * 255;
    }
    return { w, h, word };
  }

  function title(element, { name, picture, colors, stack = false }) {
    element.textContent = "";
    element.classList.add("xp-name");
    if (picture) {
      const image = new Image();
      image.src = picture;
      image.alt = name;
      element.append(image);
      return;
    }
    const text = document.createElement("span");
    text.textContent = name;
    element.append(text);
    const canvas = document.createElement("canvas");
    canvas.setAttribute("aria-hidden", "true");
    const PAD = 0.46;
    let plan;
    // The element gives the width. The letters take what fits, up to --xp-size, and the element
    // takes their height.
    function measure() {
      const room = element.clientWidth, style = getComputedStyle(element);
      if (!room || !plan) return null;
      const stacked = stack && room < 620;
      if (stacked !== plan.stack) plan = compose(name, stacked);
      const most = parseFloat(style.getPropertyValue("--xp-size")) || 96;
      const em = Math.min(most * (stacked ? 1.35 : 1), room / (plan.width + 0.06));
      const width = (plan.width + PAD * 2) * em, height = (plan.height + PAD * 2) * em;
      element.style.height = plan.height * em + "px";
      canvas.style.width = width + "px";
      canvas.style.height = height + "px";
      return { width, height, em, scale: Math.min(2, devicePixelRatio || 1, 1900 / width) };
    }
    const start = () => {
      plan = compose(name, stack && element.clientWidth < 620);
      element.append(canvas);
      const run = stage(canvas, TITLE, colors, measure, (gl, at, { em, scale }) => {
        const { w, h, word } = paint(plan, em * scale, PAD);
        texture(gl, 1, gl.CLAMP_TO_EDGE, () => gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, word));
        gl.uniform1i(at("word"), 1);
        gl.uniform2f(at("box"), plan.width + PAD * 2, plan.height + PAD * 2);
      });
      if (!run) { canvas.remove(); element.style.height = ""; return; }
      element.classList.add("drawn");
      run.resize();
      new ResizeObserver(run.resize).observe(element);
    };
    // The letters are drawn once, so their font has to be there first.
    const font = document.fonts?.load('900 40px Cinzel', name.toUpperCase());
    if (font) font.then(start, start); else start();
  }

  function ground(canvas, { colors } = {}) {
    const run = stage(canvas, GROUND, colors, () => {
      const width = canvas.clientWidth, height = canvas.clientHeight;
      // Smoke is soft: about 700,000 pixels are plenty.
      return { width, height, scale: Math.min(1.5, devicePixelRatio || 1, Math.sqrt(700000 / Math.max(1, width * height))) };
    }, (gl, at) => gl.uniform1f(at("horizon"), 0.36));
    if (run) new ResizeObserver(run.resize).observe(canvas);
  }

  return { title, ground };
})();
