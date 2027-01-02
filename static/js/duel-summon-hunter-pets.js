// The Hunter's three pets. They can be called every turn, so these are quick.
//   Frostsaber       pounces: a long leap in a blur of striped fur, all its weight comes down, and its claws tear the ground as it slides
//   Emerald Serpent  a band of green wind coils round the place and draws tight, and lightning strikes as the box comes to rest
//   Barrens Boar     charges: the box tears in low from the left with its dust behind it and rams to a stop
(() => {
  const { petSummons: pets, fxStage: stage } = window;
  if (!pets || !stage) return;
  const { FLAT, HEAD, CLEAR, seg, ease, out, inn, mix } = stage.tools, { at, plate, unif, ring, lumps, cloud, shade, body, BODY } = pets.kit;
  const pick = (a, b) => a + Math.random() * (b - a);

  // ---- Frostsaber ----------------------------------------------------------------------------
  // The cat, not the frost: a long leap that hangs for a moment and then drops with all its weight, claws that dig into the ground
  // and tear it open while the box slides to a stop, and a growl with one breath of cold air.
  const LEAP = 0.05, PAW = 0.44, PAW2 = 0.50, STOP = 0.80, GROWL = 0.90; // it jumps, one paw is down, the other, it stands, it growls
  const SLIDE = 62; // how far the claws drag
  // What is seen of the leap: pale fur with dark stripes, torn long by the speed. P.x runs along the path.
  const PELT = HEAD + BODY + `
uniform float uBack, uHead, uHalf, uSeed, uFade;
void main(){
  float y = P.y/uHalf, a = abs(y), q = (P.x - uBack)/max(1.0, uHead - uBack), body1 = ramp(0.0, .70, q)*ramp(1.02, .90, q);
  float hair = tex(vec2(P.x*.0026 + uSeed, P.y*.034)).g*.55 + tex(vec2(P.x*.0060 + .3, P.y*.11 + uSeed)).g*.45, thin = 1.0 - q;
  float in1 = ramp(.98 - .45*thin, .55 - .45*thin, a + .55*(hair - .5))*body1*ramp(.22 + .34*thin, .50 + .28*thin, hair + .16);
  // stripes reach in from back and belly and end in a point
  float side = step(0.0, y), wave = P.x*.037 - .55*a + side*.47 + 1.1*(tex(vec2(P.x*.0045, side*.4 + uSeed)).r - .5), f = abs(fract(wave) - .5)*2.0, thick = .66*ramp(.10, .80, a)*(.75 + .5*fract(floor(wave)*.618));
  float stripe = ramp(thick, thick - .22, f + .35*(hair - .5));
  vec3 c = mix(vec3(.30,.33,.38), vec3(.86,.89,.92), ramp(.28, .78, hair)*(.80 - .30*y)); c = mix(c, vec3(.075,.08,.10), stripe*.80);
  float hole = ramp(-1.0, 1.0, rim(body(spot()), uS, 7.0));
  gl_FragColor = vec4(c, 1.0)*sat(in1)*uFade*hole*.92;
}`;
  // The claws: four cuts to a paw, torn into the ground from where it came down to where it stops. uPaw: that place, how long the
  // cuts are so far, how wide the paw is. They are dark and deep, with a raised edge that the light catches.
  const CLAWS = HEAD + `
uniform vec4 uPaw[2]; uniform float uSeed, uSide, uFade;
float rnd(float n){ return fract(sin(n*12.9898 + 4.1)*43758.5453); }
vec4 paw(vec2 p, vec4 h, float s){
  vec4 c = vec4(0.0); if (h.z < 1.0) return c;
  for (int j = 0; j < 4; j++) {
    float f = float(j), a = rnd(f*3.7 + s), b = rnd(f*7.1 + s*3.0), long1 = h.z*(.74 + .34*(1.0 - abs(f - 1.4)*.42))*(.93 + .14*a);
    vec2 o = vec2(h.x + (f - 1.5)*7.0*uSide, h.y + (f - 1.5)*h.w*.27), v = p - o; v.x *= uSide; v = vec2(v.x*.917 - v.y*.40, v.x*.40 + v.y*.917);                    // v.x: back along the cut
    float q = v.x/long1, y = v.y - (f - 1.2)*7.0*q*q - 2.0*sin(q*2.4 + a*6.0)*q + .8*(tex(vec2(v.x*.018, a)).g - .5);
    float w = (3.0 + 1.5*b)*ramp(0.0, .10, q + .03)*pow(sat(1.0 - q), .62)*step(-.03, q); if (q > 1.05 || q < -.08) continue;
    float rough = tex(vec2(v.x*.060 + a, v.y*.045 + b)).g - .5, d = abs(y) - w - rough*1.1*sat(w);
    float cut = ramp(.5, -.6, d)*step(.15, w), lip = ramp(3.4, .2, d)*step(.15, w)*(1.0 - cut);
    c = lay(c, vec4(mix(vec3(.20,.165,.14), vec3(.86,.76,.64), sat(.38 + sign(y)*.42 + rough*.9)), 1.0)*lip*.80*ramp(1.0, .6, q));
    c = lay(c, vec4(mix(vec3(.012,.008,.007), vec3(.20,.14,.11), ramp(-.2, 1.0, y/max(w, .1))*.8), 1.0)*cut);
  }
  return c;
}
void main(){ gl_FragColor = lay(paw(P, uPaw[0], uSeed), paw(P, uPaw[1], uSeed + .37))*uFade; }`;
  // Where the box is in the air, p from 0 to 1: up quickly, a moment of rest, and down.
  const inAir = ({ w, h, side, narrow }, p) => {
    const x = side * ((narrow ? 0.62 : 0.80) * w * Math.pow(1 - p, 1.25) + SLIDE * 0.5 * (1 - p) + SLIDE * 0.5), top = narrow ? 84 : 112, peak = 0.48;
    return [x, p < peak ? mix(-h * 0.1, -top, out(p / peak)) : -top * (1 - Math.pow((p - peak) / (1 - peak), 2.1))];
  };
  pets.add("Frostsaber", {
    secs: 1.70, land: PAW, hold: 0.95, open: 0.16, margin: 130,
    shaders: [["ps-pelt", FLAT, PELT], ["ps-claws", FLAT, CLAWS]],
    pose(k) {
      const { t, side, fresh, h } = k, p = seg(t, LEAP, PAW), a = t - PAW, b = t - PAW2, g = t - GROWL;
      if (t < LEAP) return { show: 0 };
      if (!fresh) return { show: p < 0.6 ? 0 : 1, y: -h * (1 - p), shake: [0, a > 0 ? 5 * ring(a, 52, 11) : 0] };
      // Its weight comes down on the front paws and the back follows. The growl is a short hard tremble.
      const growl = g > 0 ? seg(g, 0, 0.05) * Math.exp(-g * 7) : 0;
      if (a < 0) { const [x, y] = inAir(k, p); return { show: ease(p * 6), x, y, rz: side * mix(13, -12, ease(p)), size: 0.94 + 0.10 * p, squash: -0.05 + 0.09 * Math.cos(p * 6.28) * (1 - p) }; }
      const slid = out(seg(t, PAW, STOP));
      return { show: 1, x: side * SLIDE * 0.5 * (1 - slid) + growl * 2.2 * Math.sin(g * 210), y: 7 * Math.exp(-a * 13) * Math.cos(a * 34) + growl * -2, rz: side * (-12 * Math.exp(-a * 15) + (b > 0 ? 3.4 * Math.sin(b * 20) * Math.exp(-b * 9) : 0)), size: 1.04 - 0.04 * seg(a, 0, 0.2) + 0.055 * growl, squash: 0.13 * Math.exp(-a * 17) * Math.cos(a * 22) };
    },
    paint(k) {
      const { s, t, dt, u, b: place, w, h, mem, side, fresh, pose } = k, a = t - PAW, b = t - PAW2, g = t - GROWL, ground = h + 7;
      mem.bits ||= stage.swarm(u);
      mem.stones ||= lumps(k, { dark: [0.085, 0.07, 0.06], lit: [0.62, 0.53, 0.45] });
      shade(k, [w / 2 + (fresh ? pose.x : 0), ground + 4], w * mix(0.3, 0.55, seg(t, 0.2, PAW)), 11, a < 0 ? 0.7 * Math.pow(seg(t, LEAP, PAW), 2) : 0.7 * (1 - ease(seg(a, 0.3, 0.9))));
      // The leap, along the path of the middle of the box.
      if (fresh && a < 0.16) {
        mem.path ||= Array.from({ length: 41 }, (_, i) => inAir(k, i / 40));
        const { data, count } = s.ribbon(mem.path.map(([x, y]) => at(k, w / 2 + x, h / 2 + y)), h * 0.62, u), steps = mem.path.length - 1, far = seg(t, LEAP, PAW) * steps;
        let run = 0; for (let i = 1; i <= steps; i++) run += Math.hypot(mem.path[i][0] - mem.path[i - 1][0], mem.path[i][1] - mem.path[i - 1][1]) * Math.max(0, Math.min(1, far - i + 1));
        s.draw(s.program("ps-pelt", FLAT, PELT), { uBack: run - w * mix(1.15, 0.5, seg(a, -0.06, 0.16)), uHead: run + w * 0.12, uHalf: h * 0.62, uSeed: k.seed, ...body(k), uFade: seg(t, LEAP, LEAP + 0.07) * (1 - seg(a, 0, 0.14)) }, data, count);
      }
      // Both paws stand still on the ground first and then drag with the box.
      const slid = SLIDE * out(seg(t, PAW, STOP)), paws = [[a, w * (side > 0 ? 0.12 : 0.88)], [b, w * (side > 0 ? 0.66 : 0.34)]], fade = 1 - ease(seg(t, 0.98, 1.5));
      if (a >= 0 && fade > 0.01) {
        const hit = new Float32Array(paws.flatMap(([when, x], i) => [x + side * (SLIDE * (i ? 0.72 : 0.5) - slid * (i ? 0.72 : 0.5)), ground + 21 + i * 2, when < 0 ? 0 : 20 * seg(when, 0, 0.04) + slid * 0.95, 36])); hit.size = 4;
        s.draw(s.program("ps-claws", FLAT, CLAWS), { uPaw: hit, uSeed: k.seed, uSide: side, uFade: fade }, s.plate(place, u, -50, ground - 18, w + 50 + SLIDE, ground + 52), 4);
        // Chips of stone fly off where the claws are.
        if (t < STOP - 0.08) for (mem.n = (mem.n || 0) + dt * 75 * (1 - seg(t, PAW, STOP)); mem.n > 1; mem.n--) { const i = Math.random() < 0.5 ? 0 : 1; if (paws[i][0] > 0) mem.stones.add(hit[i * 4] + pick(-6, 10), ground + pick(0, 10), -side * pick(20, 260), -pick(60, 250), pick(1, 4.2), { life: 0.7, fall: 950, spin: 15 }); }
      }
      for (const [when, x, key] of [[a, paws[0][1], "l"], [b, paws[1][1], "r"]]) if (when >= 0 && !mem[key]) {
        mem[key] = true;
        for (let i = 0; i < 12; i++) mem.stones.add(x + side * SLIDE * 0.4 + pick(-14, 14), ground, pick(-210, 210) - side * 60, -pick(80, 330), pick(1.5, 6), { life: 0.8, fall: 980 });
        mem.bits.toss(12, at(k, x + side * SLIDE * 0.4, ground + 2), { speed: 260, aim: -1.57, wide: 2.4, color: [0.74, 0.66, 0.58], kind: 2, life: 0.5, fall: 700, size: 0.8 });
      }
      if (a >= 0 && a < 0.8) cloud(k, { from: [w / 2 - side * (8 + 30 * out(seg(a, 0, 0.5))), ground + 8], reach: w * 0.40 + 54 * out(seg(a, 0, 0.5)), tall: 14 + 16 * out(seg(a, 0, 0.3)), lean: -side * 0.3, thin: ease(seg(a, 0.02, 0.8)), age: a, dark: [0.11, 0.095, 0.085], lit: [0.62, 0.55, 0.49], off: seg(a, 0.02, 0.12), dens: 0.75 });
      // One breath, out of the front of the box.
      if (g > 0 && g < 0.75) { const far = out(seg(g, 0, 0.6)); cloud(k, { from: k.narrow ? [(side > 0 ? 16 : w - 16) + side * 8 * far, h + 8 + 16 * far] : [(side > 0 ? 0 : w) - side * (4 + 34 * far), h * 0.86 - 5 * far], reach: 16 + 40 * far, tall: 16 + 20 * far, lean: -side * 0.35, thin: ease(seg(g, 0.03, 0.7)) * 0.95, age: g + 3, salt: 0.6, dark: [0.42, 0.50, 0.57], lit: [0.93, 0.97, 1], dens: 1, off: 1 }); }
      mem.stones.run(k, ground + 14);
      mem.bits.fly(dt);
    },
  });

  // ---- Emerald Serpent -------------------------------------------------------------------------
  const SNAP = 0.66, TURNS = 2.6; // the coil is tight and lightning strikes; how often it winds round
  // The wind: a long body of green air. P.x runs along it, P.y across. uBox: where the pet's box hides the far side of a coil.
  const WIND = HEAD + `
uniform float uSeed, uAge, uHead, uLong, uFar, uFade, uHalf; uniform vec4 uBox;
void main(){
  float s = (uHead - P.x)/uLong; if (s < 0.0 || s > 1.0) discard;
  float body = pow(ramp(0.0, .10, s), .7)*ramp(1.0, .35, s), y = P.y/(uHalf*(.12 + .88*body)), fine = P.x*.011 - uAge*1.9;
  float n = tex(vec2(fine*.13, y*.16 + uSeed)).r, m = tex(vec2(fine*.22, y*.42 + uSeed*1.7)).r, hair = tex(vec2(fine*.34, y*1.1 + uSeed)).r, round1 = sqrt(max(0.0, 1.0 - y*y));
  float strand = ramp(.34, .70, n*.55 + m*.45), al = ramp(1.0, .62, abs(y) + (m - .5)*.9)*(.62 + .38*strand)*ramp(0.0, .06, s)*ramp(1.0, .45, s);
  float lit = sat(.12 + .62*round1*(-y*.60 + .55) + (strand - .5)*.55 + (hair - .5)*.25);
  vec3 c = mix(vec3(.003,.055,.040), vec3(.09,.66,.34), lit) + vec3(.70,1.0,.66)*(pow(lit, 4.0)*.55 + pow(ramp(.50, .78, m), 3.0)*.35*round1);
  if (uFar > .5) { c *= .48; vec2 q = gl_FragCoord.xy; al *= 1.0 - step(uBox.x, q.x)*step(q.x, uBox.z)*step(uBox.y, q.y)*step(q.y, uBox.w); al *= .85; }
  gl_FragColor = vec4(c, 1.0)*sat(al)*uFade;
}`;
  const BOLT = HEAD + `
uniform float uSeed, uHot, uL, uWide;
void main(){
  float s = P.x/uL, w = mix(2.1, .8, s), core = exp(-P.y*P.y/(w*w)), cap = max(0.0, 13.0 - min(P.x, uL - P.x)), halo = exp(-length(vec2(P.y, cap))/3.6); // round ends
  gl_FragColor = light(1.0 - exp(-(vec3(.95,1.0,.92)*core*2.4 + vec3(.20,.95,.38)*halo*1.05)*uHot*(.65 + .7*tex(vec2(P.x*.03, uSeed)).g)*ramp(1.0, .9, s)*ramp(0.0, .08, s)*ramp(1.0, .55, abs(P.y)/uWide)));
}`;
  const jag = (x0, y0, x1, y1, rough, n) => { const line = []; for (let i = 0; i <= n; i++) { const q = i / n, m = Math.sin(Math.PI * Math.min(1, q * 1.6)) * rough; line.push([mix(x0, x1, q) + (i && i < n ? pick(-m, m) : 0), mix(y0, y1, q) + (i && i < n ? pick(-m, m) * 0.4 : 0)]); } return line; };
  pets.add("Emerald Serpent", {
    secs: 1.85, land: SNAP, hold: 1.0, open: 0.24,
    shaders: [["ps-wind", FLAT, WIND], ["ps-bolt", FLAT, BOLT]],
    pose({ t, fresh, narrow }) {
      const p = ease(seg(t, 0.28, SNAP)), a = t - SNAP, sway = (1 - p) * Math.sin(t * 13);
      if (a >= 0) return { show: 1, x: fresh ? 1.6 * ring(a, 95, 10) : 0, y: 2.8 * ring(a, 46, 10), size: 1 + 0.06 * Math.exp(-a * 15) * Math.cos(a * 30), shake: fresh ? [0, 0] : [1.6 * ring(a, 95, 10), 0] };
      return { show: ease(seg(t, 0.28, 0.46)), y: -(fresh ? (narrow ? 15 : 30) : 8) * (1 - p), x: fresh ? 7 * sway : 0, rz: 5 * sway, size: mix(0.72, 1, p) };
    },
    paint(k) {
      const { s, t, dt, u, b, w, h, mem } = k, a = t - SNAP, canvas = document.querySelector(".fx-stage");
      mem.bits ||= stage.swarm(u);
      // The coil: round the place from below to above, wide at first, then close to the frame. After the strike it unwinds upwards.
      const tight = ease(seg(t, 0.05, SNAP)), free = a < 0 ? 0 : ease(seg(a, 0.02, 0.6)), head = a < 0 ? out(seg(t, 0, SNAP)) * 0.96 : 0.96 + 0.42 * free, half = 14, spots = [];
      const n = 260, turn = k.seed * 6.28 + t * 2.2;
      for (let i = 0; i <= n; i++) {
        const q = (i / n) * 1.4, th = turn + q * TURNS * 6.283, loose = mix(1.22, 1, tight) + free * 0.25 + Math.max(0, q - 1) * 0.5, rx = (w / 2 + 13) * loose, ry = 15 + 4 * Math.sin(th * 0.5);
        spots.push([...at(k, w / 2 + Math.cos(th) * rx + 3 * Math.sin(q * 21 + t * 9), h * 1.10 - q * (h * 1.14) + Math.sin(th) * ry + 2.5 * Math.sin(q * 17 - t * 11)), Math.sin(th)]);
      }
      const ratio = canvas ? canvas.width / parseFloat(canvas.style.width) : 1, high = canvas?.height || 0, box = [b.x * ratio, high - (b.y + b.h) * ratio, (b.x + b.w) * ratio, high - b.y * ratio];
      const { data, length } = s.ribbon(spots, half, u), fade = ease(seg(t, 0, 0.1)) * (1 - ease(seg(a, 0.03, 0.42)));
      const values = { uSeed: k.seed, uAge: t, uHead: head / 1.4 * length, uLong: length * mix(0.40, 0.60, tight), uFade: fade, uHalf: half, uBox: t > 0.3 ? box : [0, 0, 0, 0] };
      if (fade > 0.01) for (const far of [1, 0]) for (let i = 0; i <= n;) { // the far half of each turn first
        if ((spots[i][2] < 0) !== Boolean(far)) { i++; continue; }
        let j = i; while (j < n && (spots[j + 1][2] < 0) === Boolean(far)) j++;
        j = Math.min(n, j + 1);
        if (j > i) s.draw(s.program("ps-wind", FLAT, WIND), { ...values, uFar: far }, data.slice(i * 8, (j + 1) * 8), (j - i + 1) * 2);
        i = j + 1;
      }
      // Leaves of wind light fly with it.
      if (a < 0) for (mem.n = (mem.n || 0) + dt * 60; mem.n > 1; mem.n--) { const [x, y] = spots[Math.floor(n * head / 1.4)]; mem.bits.toss(1, [x, y], { speed: 90, color: [0.42, 1, 0.55], life: 0.5, spread: 14, fall: -40, size: 0.6 }); }
      // Lightning: one stroke from above into the box that flickers three times, and short arcs on the frame after it.
      const beat = [0, 0.055, 0.12].findLastIndex(x => a >= x);
      if (beat >= 0 && a < 0.24) {
        if (mem.beat !== beat) { mem.beat = beat; const x = w * pick(0.38, 0.62), y = h * 0.08, top = k.narrow ? -46 : -78, main = jag(x + pick(-50, 50), top, x, y, 11, 9); mem.bolts = [main]; for (const i of [3, 5, 6]) { const [bx, by] = main[i]; mem.bolts.push(jag(bx, by, bx + pick(20, 62) * (Math.random() < 0.5 ? -1 : 1), by + pick(14, 40), 6, 5)); } mem.bolts.push(jag(x, y, pick(-8, w * 0.2), pick(0, h), 8, 7), jag(x, y, pick(w * 0.8, w + 8), pick(0, h), 8, 7)); if (!beat) { mem.bits.toss(26, at(k, x, y), { speed: 260, color: [0.6, 1, 0.66], life: 0.45, fall: 200, size: 0.8 }); } }
        const hot = Math.exp(-(a - [0, 0.055, 0.12][beat]) * 20) * [1, 0.8, 0.9][beat];
        for (const [i, line] of mem.bolts.entries()) { const r = s.ribbon(line.map(([x, y]) => at(k, x, y)), 15, u); s.draw(s.program("ps-bolt", FLAT, BOLT), { uWide: 15, uSeed: i * 0.13, uHot: hot * (i ? 0.75 : 1.5), uL: r.length }, r.data, r.count); }
      }
      if (a > 0.1 && a < 0.75) {
        if (!(mem.next > t)) { mem.next = t + pick(0.05, 0.1); const edge = Math.floor(pick(0, 4)), q = pick(0.1, 0.9), x = edge === 0 ? 0 : edge === 1 ? w : q * w, y = edge === 2 ? 0 : edge === 3 ? h : q * h, l = pick(16, 34) * (Math.random() < 0.5 ? -1 : 1); mem.arc = jag(x, y, edge < 2 ? x + pick(-4, 4) : x + l, edge < 2 ? Math.max(0, Math.min(h, y + l)) : y + pick(-4, 4), 4, 5); mem.born = t; }
        const r = s.ribbon(mem.arc.map(([x, y]) => at(k, x, y)), 11, u);
        s.draw(s.program("ps-bolt", FLAT, BOLT), { uWide: 11, uSeed: t, uHot: 0.8 * Math.exp(-(t - mem.born) * 16) * (1 - seg(a, 0.5, 0.75)), uL: r.length }, r.data, r.count);
      }
      mem.bits.fly(dt);
    },
  });

  // ---- Barrens Boar ------------------------------------------------------------------------------
  const RAM = 0.46, RUN = 0.10; // it hits, it comes into sight
  const DIRT = { dark: [0.155, 0.095, 0.050], lit: [0.74, 0.545, 0.335] };
  pets.add("Barrens Boar", {
    secs: 1.85, land: RAM, hold: 0.85, open: 0.2,
    pose({ t, w, fresh, narrow }) {
      const p = seg(t, RUN, RAM), a = t - RAM, far = fresh ? (narrow ? 0.8 : 1.15) * w + 30 : w;
      if (t < RUN) return { show: 0 };
      if (a < 0) return { show: 1, x: -far * (1 - Math.pow(p, 1.25)), y: -Math.abs(Math.sin(p * 15)) * 5 * (1 - p * 0.4), rz: 3.4 + 1.6 * Math.sin(p * 30) };
      // It stops dead, its back comes up, it is thrown back a little and drops.
      const kick = Math.sin(Math.PI * seg(a, 0, 0.17)), back = Math.exp(-a * 9);
      return { show: 1, x: fresh ? 9 * ring(a, 34, 11) : 0, y: -7 * kick + (a > 0.17 ? 3.4 * ring(a - 0.17, 55, 12) : 0), rz: 5.5 * kick, size: fresh ? 1 + 0.05 * back * Math.cos(a * 26) : 1, shake: fresh ? [0, 0] : [7 * ring(a, 34, 10), 0] };
    },
    paint(k) {
      const { s, t, dt, u, w, h, mem, fresh, narrow } = k, a = t - RAM, p = Math.pow(seg(t, RUN, RAM), 1.25), far = fresh ? (narrow ? 0.8 : 1.15) * w + 30 : w, tail = -far * (1 - p), ground = h + 9;
      mem.bits ||= stage.swarm(u);
      mem.stones ||= lumps(k, { dark: [0.10, 0.062, 0.036], lit: [0.72, 0.53, 0.34], shine: 0.05 });
      if (t > RUN * 0.5 && a < 0) for (mem.n = (mem.n || 0) + dt * 70; mem.n > 1; mem.n--) {
        mem.stones.add(tail + pick(0, w * 0.5), h + 2, -pick(60, 260), -pick(60, 240), pick(1.2, 4), { life: 0.7, fall: 900 });
        mem.bits.toss(2, at(k, tail + pick(0, w * 0.4), h + 4), { speed: 240, aim: -2.6, wide: 0.9, color: [0.6, 0.43, 0.25], kind: 2, life: 0.45, fall: 620, size: 0.75 });
      }
      if (a >= 0 && !mem.hit) {
        mem.hit = true;
        for (let i = 0; i < 34; i++) mem.stones.add(pick(0.35, 1.1) * w, h - pick(-6, 10), pick(-150, 290), -pick(120, 520), pick(0, 1) ** 2 * 8 + 1.8, { life: 0.95, fall: 980 });
        mem.bits.toss(40, at(k, w * 0.9, h), { speed: 420, aim: -1.35, wide: 2.0, spread: 90, color: [0.72, 0.52, 0.3], kind: 2, life: 0.55, fall: 700, size: 0.9 });
      }
      // What its run throws up hangs along the way, and the ram sends up a wall of it.
      const ran = seg(t, RUN * 0.4, RAM), old = ease(seg(t, RAM - 0.06, RAM + 0.75));
      if (old < 1 && ran > 0.02) cloud(k, { from: [(-far * 0.72 + tail + w * 0.45) / 2, ground], reach: 34 + (far * 0.72 + tail + w * 0.45) * 0.5, tall: 34 + 30 * ran, thin: old, dark: DIRT.dark, lit: DIRT.lit, lean: 0, off: seg(a, 0.10, 0.34), dens: ease(seg(t, RUN * 0.4, 0.26)) });
      if (a >= 0 && a < 1.3) cloud(k, { from: [w * 0.86, ground], reach: 54 + 78 * out(seg(a, 0, 0.6)), tall: 46 + 56 * out(seg(a, 0, 0.3)), thin: ease(seg(a, 0.02, 1.3)), lean: -0.15, age: a, salt: 0.41, off: seg(a, 0.14, 0.38), dark: DIRT.dark, lit: DIRT.lit });
      mem.stones.run(k, h + 12);
      mem.bits.fly(dt);
    },
  });
})();
