// The Death Knight's diseases, at the moment in which they infect somebody: Frost Fever, Blood Plague or Virulent Plague
// breaks out in the middle of the HP bar, pumps like a heart, twice, and is gone. Nothing stays on the bar.
//
//   plagueMarks.infect({ card, bar, id })
//
// The three have the shapes that they have in Apocalypse (duel-apocalypse.js, which knows nothing of this file).
// Numbers lie on top. The bar itself and its number keep still, so that a beat isn't taken for damage.
// They lie on the front of the card and turn with it. A second one that comes while the first is there stands beside it.
(() => {
  const { fxStage: stage } = window;
  if (!stage) return;
  const { FLAT, HEAD, seg, ease, mix, clamp } = stage.tools;
  const PLAGUES = {
    frost_fever: { kind: 0, seed: 4.01, color: [0.62, 0.9, 1] },
    blood_plague: { kind: 1, seed: 6.32, color: [0.78, 0.03, 0.06] },
    virulent_plague: { kind: 2, seed: 8.63, color: [0.62, 0.86, 0.12] },
  };
  const SIZE = 19, REST = 0.86, PUMP = 0.36;                       // half its size in units (the bar is 18 high), and how far it pumps
  const FIRST = 0.34, PERIOD = 0.92, SECOND = 0.25, BEATS = 2;     // seconds until the first beat, from beat to beat, and to its second half
  const FADE = FIRST + PERIOD * (BEATS - 1) + 0.72, SECS = FADE + 0.55, ROOM = 34;

  const SORE = HEAD + `
uniform float uKind, uSwell, uBurst, uSeed, uHot, uBeat; uniform vec2 uR;
void main(){
  vec2 r = uR*max(uSwell, .001)*(1.0 + .55*uBurst), p = P;
  vec3 c = vec3(0.0); float a = 0.0, glow = 0.0; vec3 tint;
  vec3 L = normalize(vec3(-.42, -.62, .66));
  if (uKind < .5) {
    // Frost Fever: ice that grew through the skin of the bar, all points and flat faces
    tint = vec3(.55,.88,1.0);
    float ang = atan(p.y/r.y, p.x/r.x), n = ang*1.4324 + uSeed, tooth = abs(fract(n) - .5)*2.0, len = .72 + .42*tex(vec2(floor(n)*.31, uSeed)).g;
    float d = length(p/r)/(len*(1.0 - .46*tooth) + .16);
    vec4 cell = tex(p*.0165 + vec2(uSeed*.37, .11)), more = tex(p*.034 + uSeed);
    float id = floor(cell.a*63.0 + .5), turn = id*2.4 + uSeed;
    vec3 face = normalize(vec3(cos(turn)*.75, sin(turn)*.75, .8));
    float lit = sat(dot(face, L)), seam = 1.0 - ramp(.02, .20, cell.b);
    a = ramp(1.0, .93, d);
    c = mix(vec3(.02,.13,.30), vec3(.34,.74,.98), lit) + vec3(.9,.98,1.0)*pow(lit, 9.0)*.9;
    c = mix(c, vec3(.88,.98,1.0), seam*.75);
    c += vec3(.75,.95,1.0)*ramp(.74, 1.0, d)*.65 + (more.g - .5)*.10;
    glow = exp(-max(0.0, d - 1.0)*2.6);
  } else if (uKind < 1.5) {
    // Blood Plague: one dark swelling, tight and wet, with veins that beat
    tint = vec3(1.0,.10,.08);
    vec2 q = p/r; float n = tex(p*.0085 + uSeed*.3).r, d = length(q) + (n - .5)*.30;
    float z = sqrt(max(0.0, 1.0 - d*d)), beat = uBeat;
    vec3 N = normalize(vec3(q*(.9 + .5*d), z + .12)); float lit = sat(dot(N, L));
    float v = tex(p*.0125 + vec2(uSeed, n*.24)).r, vein = pow(1.0 - abs(v - .5)*2.0, 9.0);
    a = ramp(1.0, .91, d);
    c = mix(vec3(.050,.0,.010), vec3(.60,.020,.036), lit*1.15);
    c *= mix(1.0, .30, ramp(.70, .96, d));
    c += vec3(1.0,.12,.06)*vein*(.42 + .75*beat*uSwell)*z;
    c += vec3(1.0,.20,.12)*bell((d - .955)*17.0)*1.05;                                  // light through the thin edge
    c += vec3(1.0,.86,.82)*(pow(lit, 34.0)*1.05 + pow(lit, 8.0)*.14);
    glow = exp(-max(0.0, d - 1.0)*3.0)*.8;
  } else {
    // Virulent Plague: a heap of blisters, sickly and full
    tint = vec3(.56,.92,.10);
    float best = 0.0, sum = 0.0; vec3 N = vec3(0.0,0.0,1.0);
    for (int i = 0; i < 6; i++) {
      float k = float(i), h = fract(sin(k*12.9898 + uSeed*4.1)*43758.5453), g = fract(h*57.31), s = .36 + .28*fract(h*91.7);
      vec2 m = vec2((k - 2.5)*.30 + (h - .5)*.22, (g - .5)*1.05), q = (p/r - m)/(s*(1.0 + .10*uBeat*sin(k*2.1 + 1.0)));
      q.y *= r.y/max(r.x, 1.0)*1.05; float d = dot(q, q);
      sum += exp(-d*2.6);
      if (d < 1.0) { float z = sqrt(1.0 - d) ; if (z*s > best) { best = z*s; N = normalize(vec3(q, z + .1)); } }
    }
    float inside = ramp(.0, .10, best), lit = sat(dot(N, L)), n = tex(p*.018 + uSeed).g;
    a = max(inside, ramp(.55, .80, sum));
    c = mix(vec3(.05,.075,.0), vec3(.50,.62,.07), lit*1.05 + (n - .5)*.3);
    c = mix(c, vec3(.86,.93,.42), ramp(.80, 1.0, N.z)*.42*inside);                  // the head
    c += vec3(.55,.95,.10)*pow(1.0 - sat(N.z), 2.5)*.40*inside + vec3(1.0,1.0,.86)*pow(lit, 30.0)*.95;
    c = mix(vec3(.09,.12,.01), c, inside);
    glow = sat(sum)*.75;
  }
  float hold = 1.0;
  if (uBurst > 0.0) {
    float rot = tex(p*.020 + uSeed).g*.6 + tex(p*.045 + uSeed).r*.4;
    hold = ramp(-.02, .10, rot - uBurst*1.12 + .06);
    c += mix(tint, vec3(1.0), .45)*bell((hold - .5)*2.6)*1.5;
  }
  c += mix(tint, vec3(1.0), .35)*uHot;
  vec4 halo = light(tint*glow*(.30*uSwell + .55*uHot + .30*uBeat)*(1.0 - uBurst));
  vec4 under = lay(vec4(0.0, 0.0, 0.0, .92*pow(glow, .8)*sat(uSwell)*(1.0 - uBurst)), halo);     // its shadow on the bar, and its light
  gl_FragColor = lay(under*(1.0 - ramp(.75, 1.0, length(P/(uR*2.3)))), vec4(c, 1.0)*a*hold);
}`;

  const knock = t => (t < 0 ? 0 : t < 0.08 ? ease(t / 0.08) : Math.exp(-(t - 0.08) * 7));
  const heart = t => { let sum = 0; for (let i = 0; i < BEATS; i++) sum += knock(t - FIRST - i * PERIOD) + 0.6 * knock(t - FIRST - i * PERIOD - SECOND); return Math.min(1.05, sum); };
  const running = new Map(); // by card: the marks that are there right now

  function infect({ card, bar, id }) {
    const mark = { ...PLAGUES[id], id, t: 0, x: null, beats: 0 }, have = running.get(card);
    if (have) { have.delete(id); have.set(id, mark); return true; }
    const marks = new Map([[id, mark]]), bars = [...card.querySelectorAll(".bar-container")];
    let bits = null, mine = false;
    bars.forEach(stage.lift);
    running.set(card, marks);
    const act = stage.add({
      cards: [card], on: card, secs: Infinity, z: 0.9, both: true, margin: 40,
      over() { bars.forEach(stage.drop); if (mine) stage.tilt(card, null); running.delete(card); },
      paint(s, t, dt) {
        for (const one of marks.values()) if ((one.t += dt) >= SECS) marks.delete(one.id);
        // The box stands still, but this lets what is drawn on it, and the numbers, turn with it. A box that something
        // else moves already does that.
        const over = s.turned(card);
        if (mine || !s.posed()) { mine = true; stage.tilt(card, { turn: over }); }
        const b = s.box(bar), u = s.unit(bar), list = [...marks.values()];
        bits ||= stage.swarm(u);
        if (!list.length && !bits.busy) return this.stop();
        if (over < 0.5) {
          const at = (x, y) => [b.x + x * u, b.y + y * u];
          s.front(() => list.forEach((one, i) => {
            const to = b.w / u / 2 + (i - (list.length - 1) / 2) * ROOM;
            one.x = one.x === null ? to : mix(one.x, to, 1 - Math.exp(-dt * 12));
            const beat = heart(one.t), q = seg(one.t, 0, 0.42), grown = 1 - Math.exp(-5.5 * q) * Math.cos(q * 8.5), gone = seg(one.t, FADE, SECS);
            const R = SIZE * clamp(b.w / u / 230, 0.87, 1), X = R * 2.4, Y = X;
            s.draw(s.program("pl-sore", FLAT, SORE), {
              uKind: one.kind, uSwell: (REST + PUMP * beat) * clamp(q >= 1 ? 1 : grown, 0, 1.2) * (1 - 0.45 * ease(gone)), uBurst: 0.92 * gone, uHot: 0.75 * Math.exp(-one.t * 8), uSeed: one.seed, uBeat: beat, uR: [R, R],
            }, new Float32Array([[-X, -Y], [-X, Y], [X, -Y], [X, Y]].flatMap(([x, y]) => [...at(one.x + x, 9 + y), x, y])), 4);
            // A few drops, splinters or puffs with each beat, and when it falls apart.
            const due = one.t >= FADE + 0.05 ? BEATS + 1 : Math.floor((one.t - FIRST) / PERIOD) + 1;
            if (due > one.beats) { one.beats = due; if (!over) spill(bits, one, at(one.x, 9), due > BEATS ? 9 : 6); }
          }));
        }
        bits.fly(dt);
      },
    });
    if (!act) { bars.forEach(stage.drop); running.delete(card); }
    return Boolean(act);
  }
  function spill(bits, { kind, color }, at, n) {
    bits.toss(n, at, { speed: kind === 0 ? 150 : 125, color, kind: kind === 0 ? 2 : 1, life: 0.5, lift: 40, spread: 9 });
    if (kind === 2) bits.toss(3, at, { speed: 34, color: [0.36, 0.52, 0.07], kind: 3, life: 0.8, spread: 10, lift: 12 });
  }

  stage.warm(["pl-sore", FLAT, SORE]);
  window.plagueMarks = { infect };
})();
