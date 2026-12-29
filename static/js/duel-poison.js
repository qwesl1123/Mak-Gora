// Venom Flask, the Rogue's poison: green smoke wells up over the enemy's box, and skulls rise in it.
//
//   venom.cloud(card)   the poison takes hold: thick smoke and a handful of skulls. CLOUD seconds
//   venom.pulse(card)   it does its damage: a smaller puff with two or three skulls. PULSE seconds
//
// Nothing of it is on the health bar, and nothing stays between two turns. It is thin over the bars and the status word.
// Neither depends on how much damage it does or for how long, so it fits any numbers.
(() => {
  const { fxStage: stage } = window;
  if (!stage) return;
  const { FLAT, HEAD, CLEAR, FOG, clamp, seg, ease, out, inn, mix } = stage.tools;
  const CLOUD = 3.1, PULSE = 1.9;

  const GREENS = `
const vec3 DARK = vec3(.040,.075,.010), GREEN = vec3(.40,.56,.07), PALE = vec3(.84,1.0,.42);`;
  // The smoke. It comes from below in a few plumes, curls as it climbs, and thins out into rags.
  const FUME = HEAD + CLEAR + FOG + GREENS + `
uniform vec2 uS; uniform float uAge, uTop, uThin, uMuch;
void main(){
  vec2 p = P; float L = uS.x, H = uS.y, t = uAge*3.0, up = 1.0 - p.y/H, climb = uAge*52.0;
  float n = fog(p, t, climb), over = fog(p + vec2(-9.0, -15.0), t, climb);
  // plumes that widen as they climb and lean this way and that
  float plume = 0.0;
  for (int i = 0; i < 4; i++) {
    float f = float(i), a = fract(sin(f*12.7 + uSeed*31.0)*437.5), x = L*(.12 + .25*f + .10*(a - .5)) + 12.0*sin(up*3.4 + f*2.1 + uAge*1.1), w = L*(.080 + .075*a) + 26.0*max(up, 0.0), tip = uTop*(.70 + .5*a) + .30*(n - .5);
    plume += bell((p.x - x)/w)*(.70 + .5*a)*ramp(tip + .10, tip - .26, up);
  }
  float sides = ramp(-10.0, 10.0, min(p.x, L - p.x)), foot = ramp(H + 9.0, H - 8.0, p.y), head = ramp(-15.0, 14.0, p.y);
  float body = sat(plume), dens = ramp(.12 + uThin*.55, .74 + uThin*.45, n*.80 + body*.34 - .12)*body*sides*foot*head*uMuch;
  // it is lit from above, on the left: a billow is bright where there is less smoke over it
  float shade = sat(.52 + (n - over)*1.15 + (n - .5)*.30);
  vec3 c = mix(DARK, GREEN, .22 + .78*ramp(.10, .80, shade)) + PALE*pow(shade, 3.0)*.20;
  gl_FragColor = vec4(c, 1.0)*dens*mix(.60, .84, n)*mix(.16, 1.0, open(p, 12.0));
}`;
  // A skull in the smoke. P: from its middle, 1 is about half as wide as it is. It is smoke itself: its edges fray, a
  // trail hangs under it, and in the end it comes apart.
  const SKULL = HEAD + CLEAR + GREENS + `
uniform vec2 uAt; uniform float uR, uLean, uShow, uGone, uSeed;
float both(float a, float b, float k){ float h = sat(.5 + .5*(b - a)/k); return mix(b, a, h) - k*h*(1.0 - h); }
float slab(vec2 p, vec2 half1, float r){ vec2 q = abs(p) - half1; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }
void main(){
  float s = sin(uLean), k = cos(uLean); vec2 at = uAt + P*uR, p = vec2(k*P.x + s*P.y, k*P.y - s*P.x);
  float n = tex(at*.019 + vec2(uSeed, uT*.16)).r, m = tex(at*.046 + vec2(uSeed*2.0, uT*.22)).r, fray = (n - .5)*(.13 + .55*uGone) + (m - .5)*(.07 + .25*uGone);
  vec2 q = p + vec2((n - .5)*.10 + .05*sin(p.y*3.0 + uT*2.0)*ramp(.3, 1.2, p.y), 0.0), e = vec2(abs(q.x), q.y);
  // brow and crown, cheekbones, jaw
  float d = (length((q - vec2(0.0, -.27))/vec2(.78, .70)) - 1.0)*.72;
  d = both(d, slab(e - vec2(0.0, .24), vec2(.42, .06), .15), .16);
  d = both(d, slab(e - vec2(0.0, .60), vec2(.25, .14), .10), .11);
  d += fray*.55;
  // eyes that slant, the nose, the gaps between the teeth
  vec2 y = e - vec2(.335, -.055); y = vec2(.955*y.x - .295*y.y, .295*y.x + .955*y.y);
  float eye = max((length(y/vec2(.225, .215)) - 1.0)*.21, -y.y - .135), nose = max(e.x*.86 - (e.y - .165)*.50, e.y - .385 + e.x*.75);
  float gap = min(min(abs(e.x) - .020, abs(e.x - .165) - .020), abs(e.x - .305) - .018), teeth = max(gap, slab(vec2(e.x, e.y - .625), vec2(.34, .115), .0));
  float hole = min(min(eye, nose), teeth) - .006;
  float solid = ramp(.045, -.045, d), dark = ramp(.035, -.035, hole)*solid;
  // light from above, and a round forehead
  float dome = sat(-d/.42), lit = sat(.52 - q.y*.40 - q.x*.20 + (dome - .4)*.30 + (n - .5)*.55), rim = ramp(.0, .30, -d);
  float under = ramp(.10, .0, eye)*(1.0 - dark);                                      // the sockets cast a shadow
  vec3 bone = mix(GREEN*.62, PALE, lit*.92)*mix(.50, 1.0, rim)*(1.0 - .38*under);
  vec3 c = mix(bone, vec3(.012,.026,.004), dark*.94);
  c += PALE*ramp(.055, .0, abs(eye - .012))*solid*(1.0 - dark)*.16;
  float left = ramp(uGone*1.25 - .30, uGone*1.25 + .02, n*.7 + m*.3 + .05);
  float al = solid*left*mix(.90, .96, dark);
  // the light round it and the trail of smoke that it drags along
  float halo = exp(-max(d, 0.0)*4.6)*(1.0 - solid)*.36, trail = bell(q.x/(.40 + .10*q.y))*ramp(.45, .95, p.y)*ramp(3.0, .9, p.y)*ramp(.36, .66, tex(vec2(at.x*.017 + uSeed, at.y*.0105 + uT*.30)).r)*(1.0 - solid);
  vec4 o = lay(vec4(mix(DARK, GREEN, .75), 1.0)*max(trail*.62, halo*(1.0 - uGone)), vec4(c, 1.0)*al);
  gl_FragColor = o*uShow*mix(.22, 1.0, open(at, 9.0));
}`;

  const playing = new Map(); // by card
  function play(card, first) {
    playing.get(card)?.stop();
    const bars = [...card.querySelectorAll(".bar-container")], secs = first ? CLOUD : PULSE, seed = Math.random();
    let bits = null, skulls = null, motes = 0;
    bars.forEach(stage.lift);
    // Where, when and how large. They start in places of their own, the largest a little later than the first.
    const cast = () => {
      const n = first ? 6 : 3, places = Array.from({ length: n }, (_, i) => (i + 0.5) / n), big = Math.floor(n / 2);
      for (let i = n - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [places[i], places[j]] = [places[j], places[i]]; }
      return places.map((x, i) => ({
        x: 0.12 + 0.76 * clamp(x + (Math.random() - 0.5) * 0.10), r: i === big ? 1.28 : 0.62 + 0.36 * Math.random(), born: (first ? 0.22 : 0.06) + (first ? 0.21 : 0.17) * i + 0.08 * Math.random(),
        life: (first ? 1.55 : 1.2) + 0.3 * Math.random(), sway: Math.random() * 6.28, wide: 4 + 5 * Math.random(), climb: 0.66 + 0.26 * Math.random(), seed: Math.random(),
      })).sort((a, b) => a.r - b.r);
    };
    const act = stage.add({
      cards: [card], on: card, secs, z: 1, margin: 40,
      over() { bars.forEach(stage.drop); if (playing.get(card) === this) playing.delete(card); },
      paint(s, t, dt) {
        if (!s.seen(card.querySelector(".card-front"))) return this.stop();
        const c = s.shell(card), u = s.unit(bars[0]), w = c.w / u, h = c.h / u, clear = s.clear(card, c, u, true);
        bits ||= stage.swarm(u); skulls ||= cast();
        const top = (first ? 1.18 : 0.98) * out(seg(t, 0, first ? 1.15 : 0.8)), thin = first ? ease(seg(t, 1.75, CLOUD)) : ease(seg(t, 0.85, PULSE));
        const smoke = { uS: [w, h], uClear: clear, uAge: t, uTop: top, uThin: thin, uSeed: seed, uZoom: clamp(235 / w, 0.62, 1), uMuch: (first ? 1 : 0.82) * seg(t, 0, 0.18) * (1 - ease(seg(t, secs - 0.35, secs))) };
        s.draw(s.program("po-fume", FLAT, FUME), smoke, s.plate(c, u, -10, -16, w + 10, h + 10), 4);
        const size = clamp(Math.min(w * 0.088, h * 0.115), 13, 25);
        for (const one of skulls) {
          const q = (t - one.born) / one.life;
          if (q <= 0 || q >= 1) continue;
          const r = size * one.r * (0.72 + 0.34 * out(q)), x = one.x * w + one.wide * Math.sin(one.sway + t * 2.3) * (0.4 + q), y = h * 0.94 - one.climb * h * (0.24 * q + 0.76 * (1 - (1 - q) ** 1.7));
          const at = [c.x + x * u, c.y + y * u], half = 1.5, plate = new Float32Array([[-half, -1.35], [-half, 3], [half, -1.35], [half, 3]].flatMap(([a, b]) => [at[0] + a * r * u, at[1] + b * r * u, a, b]));
          s.draw(s.program("po-skull", FLAT, SKULL), { uAt: [x, y], uR: r, uLean: 0.17 * Math.sin(one.sway * 1.7 + t * 1.9), uShow: ease(seg(q, 0, 0.16)), uGone: ease(seg(q, 0.56, 1)), uSeed: one.seed, uClear: clear }, plate, 4);
        }
        // Specks of light that go up with it.
        if (t < secs - 0.9) for (motes += dt * (first ? 15 : 11); motes > 1; motes--) bits.toss(1, [c.x + c.w * (0.08 + 0.84 * Math.random()), c.y + c.h * (0.6 + 0.38 * Math.random())], { speed: 14, color: [0.6, 0.82, 0.16], life: 0.95, lift: 54, fall: -20, size: 0.52 });
        bits.fly(dt);
      },
    });
    if (!act) { bars.forEach(stage.drop); return false; }
    playing.set(card, act);
    return true;
  }

  stage.warm(["po-fume", FLAT, FUME], ["po-skull", FLAT, SKULL]);
  window.venom = { cloud: card => play(card, true), pulse: card => play(card, false) };
})();
