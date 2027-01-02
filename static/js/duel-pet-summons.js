// How a pet arrives. Each kind of pet has an entrance of its own instead of the slide of the pet box.
//
//   petSummons.arrive({ name, clip, row, card, fresh, swapped })
//       the pet is in the box already: row is its line there, clip the whole box, card its champion's box.
//       fresh: the box was closed before. swapped: it only closed for the pet that this one replaces.
//       Answers how long the log waits, in ms, or nothing when this pet has no entrance, and then all is as it was.
//   petSummons.add(names, entrance)   a new one, see below
//   petSummons.stop()                 every pet is simply there
//
// An entrance: { secs, land, hold, open, margin, pose(k), paint(k) }
//   secs   how long it is drawn          land   when the pet is there for good      hold   how long the log waits (land if left out)
//   open   how long its place in the box takes to open, where the box pushes the page (phone) or another pet is there already
//   margin how far past the boxes it may draw, in pixels (96)
//   pose   where the box is at a moment: { show, x, y, rz, size, squash, sunk, shake }. y, x in units. sunk: so much of it is still under
//          its own lower edge, 1 is all. shake: the whole pet box. Under `show` nothing of the pet is seen.
//          squash: so much wider and lower it is pressed
//   paint  draws on fxStage. k holds everything that both need: t, dt, s (the stage's tools), b (the place of the pet, as if it stood
//          still), u (a unit in pixels), w, h (that place in units), way ([x, y] from the champion to it), side (1: there is
//          room to the right of it, -1: to the left), all (the whole pet box, in units
//          from the same corner), pose (the last answer of pose), seed, clear, mem (its own notes)
//
// A pet that comes into an open box gets its entrance in its own row. Everything is measured in units from the corner of the
// place. The numbers of the pet can be read from `land` on: entrances keep off k.clear then. It always moves, also with reduced motion.
(() => {
  const { fxStage: stage } = window;
  if (!stage) return;
  const { FLAT, HEAD, CLEAR, FOG, clamp, seg, ease, out, mix } = stage.tools;
  const entrances = new Map(), running = new Map(); // by name, by box

  const there = row => row.isConnected && row.closest(".pet-clip")?.classList.contains("has-pets");
  function arrive({ name, clip, row, card, fresh, swapped }) {
    const entrance = entrances.get(name);
    if (!entrance || !row || !stage.ready) return;
    running.get(clip)?.stop();
    const inner = clip.querySelector(".pet-panel-inner"), parts = fresh ? [inner] : [...row.children], list = row.parentElement;
    const bar = card.querySelector(".bar-container"), low = getComputedStyle(clip).position !== "absolute";
    clip.classList.add("pet-summoning");
    parts.forEach(el => { el.style.opacity = 0; });
    // What makes room: the box where it stands in the page, or the row of this pet in a box that is open already.
    const roomy = fresh ? (low && !swapped ? clip : null) : row, high = roomy?.offsetHeight || 0, under = roomy ? parseFloat(getComputedStyle(roomy).marginBottom) || 0 : 0;
    const OPEN = entrance.open ?? 0.24, k = { seed: Math.random(), mem: {}, fresh };
    const settle = () => {
      for (const el of [...parts, inner]) for (const key of ["opacity", "translate", "rotate", "scale", "clipPath"]) el.style[key] = "";
      if (roomy) roomy.style.marginBottom = "";
      clip.classList.remove("pet-summoning");
    };
    const act = stage.add({
      cards: [clip, card], secs: entrance.secs, z: 5, margin: entrance.margin ?? 96, both: true,
      over() { settle(); if (running.get(clip) === this) running.delete(clip); },
      paint(s, t, dt) {
        if (!there(row)) return this.stop();
        const gap = roomy ? high * (1 - ease(seg(t, 0, OPEN))) : 0;
        if (roomy) { roomy.style.marginBottom = gap ? `${under - gap}px` : ""; if (t <= OPEN + 0.05) stage.moved(); }
        const u = s.unit(bar), c = s.box(clip), i = s.box(inner), b0 = inner.clientLeft;
        // The place of the pet as if nothing moved it: clip never moves, and a row lies in the box where it lies.
        let b = { x: c.x, y: c.y, w: c.w, h: inner.offsetHeight - (fresh ? gap : 0) };
        if (!fresh) { const r = s.box(row); b = { x: c.x, y: c.y + r.y - i.y + b0, w: c.w, h: r.h + b0 - gap }; }
        const a = card.getBoundingClientRect(), z = clip.getBoundingClientRect(), dy = z.top + z.height / 2 - a.top - a.height / 2;
        Object.assign(k, { s, t, dt, u, b, w: b.w / u, h: b.h / u, land: entrance.land, way: low ? [0, Math.sign(dy) || 1] : [-1, 0], narrow: low, side: low && z.left + z.width / 2 > document.documentElement.clientWidth / 2 ? -1 : 1, all: { x: 0, y: (c.y - b.y) / u, w: b.w / u, h: (inner.offsetHeight - gap) / u } });
        k.clear = clearOf(row, k, clip);
        const pose = entrance.pose(k), { show = 1, x: want = 0, y = 0, rz = 0, size = 1, squash = 0, sunk = 0, shake = [0, 0] } = pose;
        // Never past the right edge of a phone: the page would scroll sideways. (What goes past the left edge is no trouble.)
        const tilt = Math.abs(rz) * Math.PI / 180, x = fresh ? Math.min(want, (document.documentElement.clientWidth - 1 - z.left - z.width / 2 - size * (b.w * (1 + squash) * Math.cos(tilt) + b.h * (1 - squash) * Math.sin(tilt)) / 2) / u) : want;
        const hide = sunk * b.h, lift = y * u + hide;
        for (const el of parts) {
          el.style.opacity = show;
          el.style.translate = `${((x + (fresh ? shake[0] : 0)) * u).toFixed(2)}px ${(lift + (fresh ? shake[1] * u : 0)).toFixed(2)}px`;
          if (fresh) {
            el.style.rotate = rz ? rz.toFixed(3) + "deg" : ""; el.style.scale = size !== 1 || squash ? `${(size * (1 + squash)).toFixed(4)} ${(size * (1 - squash)).toFixed(4)}` : "";
            el.style.clipPath = hide > 0.5 ? `inset(-120px -120px ${(hide + y * u).toFixed(1)}px -120px)` : "";
          }
        }
        if (!fresh) inner.style.translate = shake[0] || shake[1] ? `${(shake[0] * u).toFixed(2)}px ${(shake[1] * u).toFixed(2)}px` : "";
        k.pose = { show, x: x + (fresh ? shake[0] : 0), y: y + (fresh ? shake[1] : 0), rz, size, squash, shake };
        entrance.paint(k);
      },
    });
    if (!act) { settle(); return; }
    running.set(clip, act);
    return Math.round(1000 * (entrance.hold ?? entrance.land));
  }
  // Name and bars of the pet, and the title of its box or the name of the pet below it, in units from the corner of its place.
  const placed = el => { let x = 0, y = 0; for (let e = el; e; e = e.offsetParent) { x += e.offsetLeft + (e === el ? 0 : e.clientLeft); y += e.offsetTop + (e === el ? 0 : e.clientTop); } return [x, y]; }; // as it is laid out, whatever moves it right now
  function clearOf(row, k, clip) {
    const list = [row.querySelector(".pet-name-line"), row.querySelector(".pet-bars"), k.fresh ? clip.querySelector(".pet-panel-header") : row.nextElementSibling?.querySelector(".pet-name-line")], all = new Float32Array(12).fill(-999), [x0, y0] = placed(k.fresh ? clip : row);
    list.forEach((el, i) => {
      if (!el) return;
      const [x, y] = placed(el).map((v, n) => v - [x0, y0][n]);
      all.set([x / k.u - 2, y / k.u - 1, (x + el.offsetWidth) / k.u + 2, (y + el.offsetHeight) / k.u + 1], i * 4);
    });
    all.size = 4;
    return all;
  }

  // Smoke and dust, lit from above and to the left. tint: dark and lit color. dens is how thick it is, 0 to 1.
  const SMOKE = `
vec2 puff(vec2 p, float t, float rise){ float a = fog(p, t, rise), b = fog(p + vec2(-7.0, -10.0), t, rise); return vec2(a, sat(.5 + (a - b)*1.35 + (a - .5)*.35)); }
`;

  // ---- what several entrances use ------------------------------------------------------------
  // A point in the place of the pet, in pixels of the canvas.
  const at = (k, x, y) => [k.b.x + x * k.u, k.b.y + y * k.u];
  // A plate over the place, and so much past it on each side.
  const plate = (k, l, t = l, r = l, d = t) => k.s.plate(k.b, k.u, -l, -t, k.w + r, k.h + d);
  const unif = k => ({ uS: [k.w, k.h], uSeed: k.seed, uAge: k.t, uClear: k.clear, uWay: k.way, uZoom: 1 });
  // For what is drawn on a box that moves: body(p) is the place on the box, from its corner.
  const BODY = `
uniform vec2 uS, uTo, uTurn, uGrow; uniform vec4 uPix;
vec2 spot(){ return vec2(gl_FragCoord.x*uPix.x - uPix.y, uPix.w - gl_FragCoord.y*uPix.x - uPix.z); } // this point in the place, for shaders whose P is something else
vec2 body(vec2 p){ vec2 q = p - uTo; q = vec2(q.x*uTurn.x + q.y*uTurn.y, q.y*uTurn.x - q.x*uTurn.y)/uGrow; return q + uS*.5; }
float rim(vec2 p, vec2 s, float r){ vec2 q = abs(p - s*.5) - s*.5 + r; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; } // under 0 inside
`;
  const body = (k, { x = 0, y = 0, rz = 0, size = 1, squash = 0 } = k.pose) => { const canvas = document.querySelector(".fx-stage"), ratio = canvas.width / parseFloat(canvas.style.width); return { uS: [k.w, k.h], uPix: [1 / (ratio * k.u), k.b.x / k.u, k.b.y / k.u, canvas.height / (ratio * k.u)], uTo: [k.w / 2 + x, k.h / 2 + y], uTurn: [Math.cos((rz * Math.PI) / 180), Math.sin((rz * Math.PI) / 180)], uGrow: [size * (1 + squash), size * (1 - squash)] }; };
  // A heavy knock: where it is, t seconds after it, 1 at the start.
  const ring = (t, fast = 60, fade = 8) => (t < 0 ? 0 : Math.exp(-t * fade) * Math.cos(t * fast));

  // Lumps: broken, sharp-edged pieces that tumble as real bodies. Twelve flat faces each, lit one by one.
  const LUMP_V = `
attribute vec4 a; attribute vec4 b; uniform vec2 uSize; varying highp vec2 P; varying highp vec4 B;
void main(){ P = a.zw; B = b; gl_Position = vec4(a.x/uSize.x*2.0 - 1.0, 1.0 - a.y/uSize.y*2.0, 0.0, 1.0); }`;
  const LUMP = HEAD + `
varying highp vec4 B; uniform vec3 uDark, uLit, uUnder; uniform float uShine;
float rnd(float n){ return fract(sin(n*12.9898 + 4.1)*43758.5453); }
void main(){
  float seed = floor(B.x), an = B.y, zf = 9.0, zb = -9.0; vec3 N = vec3(0.0,0.0,1.0); float id = 0.0;
  vec3 ax = normalize(vec3(rnd(seed) - .5, rnd(seed + 1.0) - .5, rnd(seed + 2.0) - .5)); float co = cos(an), si = sin(an);
  for (int i = 0; i < 12; i++) {
    float f = float(i), y = 1.0 - (f + .5)/6.0, r = sqrt(max(0.0, 1.0 - y*y)), g = f*2.39996 + rnd(seed + f*3.0)*1.1;
    vec3 n = normalize(vec3(cos(g)*r, y + (rnd(seed + f*5.0) - .5)*.5, sin(g)*r)); float o = .50 + .36*rnd(seed + f*7.0);
    n = n*co + cross(ax, n)*si + ax*dot(ax, n)*(1.0 - co);
    float z = (o - dot(P, n.xy))/(abs(n.z) < .02 ? .02 : n.z);
    if (n.z > 0.0) { if (z < zf) { zf = z; N = n; id = f; } } else zb = max(zb, z);
  }
  float in1 = zf - zb; if (in1 <= 0.0) discard;
  float g = tex(P*.11 + seed*.17).g, h = tex(P*.30 + seed*.31 + id*.2).g, l = sat(.20 + .80*dot(N, normalize(vec3(-.45,-.72,.55))));
  vec3 c = mix(uDark, uLit, l*(.62 + .62*g)*(.75 + .5*h)) + uUnder*pow(sat(N.y*.75 + .30), 2.0)*B.z;
  c += vec3(1.0)*uShine*pow(sat(dot(N, normalize(vec3(-.25,-.5,.83)))), 22.0);
  gl_FragColor = vec4(c, 1.0)*B.w*sat(in1*5.0);
}`;
  // A heap of them that flies and falls. throw1() adds one, run() moves and draws all. floor: the line they land on, in pixels.
  function lumps(k, { dark, lit, under = [0, 0, 0], shine = 0, floor = Infinity }) {
    const list = [];
    return {
      add(x, y, vx, vy, size, { life = 1, spin = 9, fall = 620, glow = 0, rest = 0.45 } = {}) { list.push({ x, y, vx, vy, size, life, spin: (Math.random() - 0.5) * 2 * spin, fall, glow, rest, turn: Math.random() * 6, seed: Math.floor(Math.random() * 900), age: 0, lain: 0 }); },
      run(k, line = floor) {
        const data = [], { dt, u } = k;
        for (let i = list.length - 1; i >= 0; i--) {
          const o = list[i];
          o.age += dt;
          if (o.lain) o.lain += dt; else {
            o.vy += o.fall * dt; o.x += o.vx * dt; o.y += o.vy * dt; o.turn += o.spin * dt;
            const ground = line + o.seed % 7;
            if (o.y > ground && o.vy > 0) { o.y = ground; if (o.vy < 90) o.lain = 0.001; o.vy *= -0.28; o.vx *= 0.5; o.spin *= 0.45; }
          }
          let left = o.lain ? 1 - seg(o.lain, o.rest * 0.3, o.rest) : 1 - seg(o.age, o.life * 0.8, o.life);
          if (k.t > k.land) left *= mix(1, k.s.away(k.clear, o.x, o.y), seg(k.t, k.land, k.land + 0.12)); // none over the words
          if (left <= 0) { list.splice(i, 1); continue; }
          const [x, y] = at(k, o.x, o.y), r = o.size * u, b = [o.seed, o.turn, o.glow * Math.exp(-o.age * 3), left];
          const v = (p, q) => [x + p * r, y + q * r, p, q, ...b];
          data.push(...v(-1, -1), ...v(1, -1), ...v(-1, 1), ...v(1, -1), ...v(1, 1), ...v(-1, 1));
        }
        if (data.length) k.s.draw(k.s.program("ps-lump", LUMP_V, LUMP, ["a", "b"]), { uDark: dark, uLit: lit, uUnder: under, uShine: shine }, new Float32Array(data), data.length / 8, "triangles");
      },
    };
  }

  // A low cloud of dust or snow along the ground. from: [x, y] of its middle, reach to each side, tall, thin 0 to 1, lean: how much
  // more of it goes to the right (-1 to 1). It keeps off the words of the pet once `off` is 1.
  const CLOUD = HEAD + CLEAR + FOG + SMOKE + `
uniform vec2 uS, uFrom; uniform vec3 uDark, uLit; uniform float uAge, uReach, uTall, uThin, uLean, uOff, uDens;
void main(){
  float x = P.x - uFrom.x, e = x/(uReach*(1.0 + uLean*sign(x))), y = uFrom.y - P.y, grow = uReach/110.0;
  vec2 f = puff(vec2(x/(.45 + .55*grow), P.y)*1.1, uAge*5.0, uAge*15.0), g = puff(P*2.4 + 40.0, uAge*6.0, uAge*22.0);
  float v = f.x*.70 + g.x*.30, dome = uTall*sqrt(max(0.0, 1.0 - e*e)), m = ramp(1.0, .66, abs(e))*ramp(dome*1.25 + 4.0, dome*.25, y + (v - .5)*40.0)*ramp(-26.0, -4.0, y + (v - .5)*26.0);
  float dens = ramp(.26 + .34*uThin, .56 + .32*uThin, v)*m*(1.0 - uThin)*uDens, l = mix(f.y, g.y, .35);
  gl_FragColor = vec4(mix(uDark, uLit, ramp(.18, .95, l)), 1.0)*dens*.92*mix(mix(1.0, .05, uOff), 1.0, open(P, 8.0));
}`;
  function cloud(k, { from, reach, tall, thin, lean = 0, off = 1, dens = 1, dark, lit, age = k.t, salt = 0 }) {
    const pad = reach * (1 + Math.abs(lean)) + 12, x0 = from[0] - pad, x1 = from[0] + pad;
    k.s.draw(k.s.program("ps-cloud", FLAT, CLOUD), { ...unif(k), uSeed: k.seed + salt, uAge: age, uFrom: from, uReach: reach, uTall: tall, uThin: thin, uLean: lean, uOff: off, uDens: dens, uDark: dark, uLit: lit }, k.s.plate(k.b, k.u, x0, from[1] - tall - 45, x1, from[1] + 30), 4);
  }

  // The shadow of something above, on the ground. at the middle [x, y], so wide and so high, dark 0 to 1.
  const SHADE = HEAD + `
uniform vec2 uMid, uR; uniform float uDark;
void main(){ float d = length((P - uMid)/uR); gl_FragColor = vec4(0.0, 0.0, 0.0, uDark*ramp(1.0, .12, d)); }`;
  const shade = (k, [x, y], rx, ry, dark) => dark > 0.01 && k.s.draw(k.s.program("ps-shade", FLAT, SHADE), { uMid: [x, y], uR: [rx, ry], uDark: dark }, k.s.plate(k.b, k.u, x - rx, y - ry, x + rx, y + ry), 4);

  const waiting = [["ps-shade", FLAT, SHADE], ["ps-cloud", FLAT, CLOUD], ["ps-lump", LUMP_V, LUMP, ["a", "b"]]];
  stage.warm(...waiting);
  window.petSummons = {
    arrive, kit: { at, plate, unif, ring, lumps, cloud, shade, body, BODY, SMOKE },
    add(names, entrance) { for (const name of [].concat(names)) entrances.set(name, entrance); if (entrance.shaders) stage.warm(...entrance.shaders); },
    has: name => entrances.has(name),
    stop() { for (const act of [...running.values()]) act.stop(); },
  };
})();
