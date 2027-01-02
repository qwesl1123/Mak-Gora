// Lava Lash: one blow with a weapon full of lava. It opens the enemy's box and the lava shows, as much as the blow was worth.
//
//   lavaLash.strike({ card, heat })   heat: how many things empowered the blow, 0, 1 or 2
//
//   0   a thin gash, a little lava in it, closed after a second: this one can come every turn
//   1   the gash gapes, cracks run out from it and lava runs down
//   2   the box is slammed down and breaks: the cracks run to its frame, the lava leaps out and pours
//
// It is one blow each time, never two or three, because it is one hit. Rock and lava only, and nothing stays. The bars
// and the status word stay clear, the numbers lie on top. A card that is turned over goes on showing it, fainter on its
// back. Everything is measured in units from the corner of the box.
(() => {
  const { fxStage: stage } = window;
  if (!stage) return;
  const { HEAD, CLEAR, FLAT, clamp, seg, ease, out, mix } = stage.tools;
  const RUNS = 9, BACK = 0.5;

  const MELT = `
// dull red, orange, yellow, nearly white
vec3 melt(float x){ return vec3(1.42*ramp(-.02, .40, x), 1.06*ramp(.20, .98, x), .74*ramp(.74, 1.30, x)); }`;
  const LAVA = HEAD + CLEAR + MELT + `
uniform vec2 uS, uFrom, uWay; uniform vec4 uRuns[${RUNS}];   // a run of lava: where it leaves the gash, how far down it has come, how thick it is
uniform float uLong, uBow, uWide, uRun, uCool, uShut, uReach, uGape, uFlash, uStone, uSeed, uAll;
float join(float a, float b, float k){ float h = sat(.5 + .5*(b - a)/k); return mix(b, a, h) - k*h*(1.0 - h); }
void main(){
  vec2 q = P - uFrom, c = abs(P - uS*.5) - uS*.5; float s = dot(q, uWay), x = dot(q, vec2(-uWay.y, uWay.x)), g = s/uLong, rim = max(c.x, c.y);
  float big = tex(P*.0068 + uSeed).r, mid = tex(P*.019 - uSeed).r, fine = tex(P*.047 + uSeed).g, arc = max(sin(sat(g)*3.1416), .0001);
  // the gash: below 0 is inside
  float cut = ramp(uRun + .02, uRun - .07, g), v = x - uBow*arc - (tex(vec2(s*.0052 + uSeed, .17)).r - .5)*uWide*1.5;
  float w = uWide*pow(arc, .80)*cut*(1.0 - uShut)*(.62 + .76*tex(vec2(s*.0125 - uSeed, .63)).r), past = max(max(-s, s - uLong), 0.0), rough = sat(w/5.0);
  float d = length(vec2(v, past)) + ((mid - .5)*uWide*.70 + (fine - .5)*2.4)*rough - w + 1.3*(1.0 - rough) + 46.0*(1.0 - cut), D = d;
  // the cracks: the borders between plates of rock, open near the gash
  vec2 k = P + (vec2(tex(P*.0021 + uSeed).r, tex(P*.0021 + .5 - uSeed).r) - .5)*78.0 + (vec2(mid, tex(P*.019 + .37).r) - .5)*9.0; float cell = tex(k*.0021 + uSeed).b, near = 0.0;
  if (uReach > 1.0) {
    near = ramp(uReach, uReach*.12, abs(v) + (big - .5)*min(uReach, 90.0)*.7)*cut;
    D = min(D, 27.0*cell + (fine - .5)*1.1 + .5 - uGape*near*(1.0 - uShut)*(.35 + .9*big)*(.34 + exp(-abs(v)/64.0)) + (1.0 - ramp(0.0, .30, near))*16.0);
  }
  // what runs down: a thread with a heavy end
  float runs = 60.0, tip = 0.0;
  for (int i = 0; i < ${RUNS}; i++) {
    vec4 r = uRuns[i]; if (r.w < .3) continue;
    vec2 e = P - r.xy; e.x += (tex(vec2(P.y*.011 + r.x, r.x*.37)).r - .5)*9.0*sat(e.y/20.0);
    float t = sat(e.y/max(r.z, .1)), thick = r.w*(.50 + .28*(1.0 - t)*(1.0 - t) + .55*ramp(.62, .97, t));
    float one = length(vec2(e.x, e.y - clamp(e.y, 0.0, r.z))) - thick; if (one < runs) { runs = one; tip = t; }
  }
  D = join(D, runs, 5.0); D = max(D, rim + 1.0 + (fine - .5)*3.0);
  // the lava: thin plates swim on it, and the more it cools the more it is plate
  vec2 f = P*.0125 - uWay*uT*.085 - vec2(0.0, uT*.03) + (vec2(big, mid) - .5)*.22; vec4 F = tex(f); float G = tex(f*2.3 + .2).b;
  float deep = ramp(.5, -max(uWide*.55, 3.2), D), joint = max(1.0 - ramp(.0, .34, F.b), .55*(1.0 - ramp(.0, .30, G)));
  float hot = .30 + .46*deep + .52*joint - (F.r - .42)*.85 + uFlash*.55 - uCool*(.95 + .5*F.r) + .10*tip*ramp(.5, -2.0, runs);
  vec3 lava = mix(vec3(.050,.034,.028)*(.45 + 1.2*fine) + vec3(.10,.07,.05)*ramp(.5, .9, F.r), melt(hot), ramp(-.02, .26, hot));
  lava = mix(vec3(.46,.13,.03)*(1.0 - .85*uCool) + .02, lava, ramp(-.3, -2.3, D));                       // the wall of the gash
  float in1 = ramp(.55, -.55, D), warm = (1.0 - uCool)*(1.0 - uShut);
  // broken rock between the cracks: each plate lies a little differently
  vec4 o = vec4(0.0);
  if (uStone > .01) {
    float here = near*uStone*ramp(1.0, -3.0, rim), rise = (tex((k + vec2(-2.6, -3.0))*.0021 + uSeed).b - cell)*6.0, own = tex(k*.0021 + uSeed).a*3.9;
    vec3 rock = vec3(.082,.070,.064)*(.35 + 1.1*fine)*(.55 + .9*fract(own*3.7)) + vec3(.34,.27,.22)*max(-rise, 0.0)*(.4 + fine);
    o = vec4(rock*(1.0 - .6*max(rise, 0.0)), 1.0)*here*(.62 + .2*fract(own*7.1));
  }
  // the torn edge: a shadow, a lip of rock that the light from above catches, and the glow of the lava on it
  float lip = mix(2.2, 3.6 + uWide*.22, step(d, D + .01)), up = D/lip, there = ramp(1.0, .55, up)*step(0.0, D)*ramp(0.0, -3.0, rim), side = d <= D + .01 ? (v > 0.0 ? 1.0 : .34) : .62;
  o = lay(o, vec4(0.0, 0.0, 0.0, .62*exp(-max(D, 0.0)/(lip*.8))*ramp(3.0, -2.0, rim)*(1.0 - uShut*.7)));
  o = lay(o, vec4((vec3(.30,.235,.19)*side*(.35 + 1.1*fine) + vec3(1.0,.34,.05)*exp(-max(D, 0.0)/1.7)*warm*.75), 1.0)*there*.92*(1.0 - ramp(.6, 1.0, uShut)));
  o = lay(o, vec4(lava, 1.0)*in1);
  float main1 = ramp(7.0, .0, min(d, runs) - D), fall = mix(2.6, 4.0 + uWide*.40, main1);
  o += light(vec3(1.0,.34,.055)*(exp(-max(D, 0.0)/fall)*mix(.34, .52, main1) + exp(-max(d, 0.0)/(12.0 + uWide*1.1))*.17)*warm*(1.0 - in1)*ramp(16.0, -4.0, rim));
  // the blow itself: one bright stroke that runs past the box on both sides
  float far = sat((g + .13)/1.26), blade = pow(max(sin(far*3.1416), .0001), .8)*ramp(uRun + .05, uRun - .02, g), thin = (1.2 + uWide*.42)*blade + .01, over = x - uBow*sin(far*3.1416);
  o += light((vec3(1.0,.95,.76)*exp(-over*over/(thin*thin)) + vec3(1.0,.50,.12)*exp(-abs(over)/(thin*3.4))*.55)*blade*uFlash*1.25);
  gl_FragColor = o*mix(mix(.13, 1.0, open(P, 8.0)), 1.0, uFlash*uFlash*.6)*uAll;
}`;

  // A flying drop: round in front, drawn out behind, darker at its rim where it sets. P.x also holds how hot it is, in steps of 4.
  const DROP = HEAD + MELT + `
void main(){
  float i = floor((P.x + 2.0)*.25), hot = i/20.0; vec2 p = vec2(P.x - i*4.0 - .3, P.y); float lump = tex(vec2(P.x*.06, P.y*.06 + i*.13)).r - .5, r = length(vec2(p.x > 0.0 ? p.x/.7 : p.x/1.3, p.y/(p.x > 0.0 ? 1.0 : 1.0 + p.x*.55))) + lump*.42 + .12;
  if (r > 1.0) discard; float z = sqrt(1.0 - r*r), x = hot*(.22 + .92*z) + .40*lump;
  gl_FragColor = vec4(mix(vec3(.10,.045,.03), melt(x), ramp(.0, .22, x)), 1.0)*ramp(1.0, .78, r);
}`;

  // What each strength is worth. wide: half of the gash. reach: how far the cracks run, gape: how wide they open. runs: how
  // many streams run down, fall: how far. cool: from when to when the lava sets. shut: from when to when the rock closes.
  const HEATS = [
    { secs: 1.0, wide: 5.4, span: [0.16, 0.84], reach: 0, gape: 0, runs: 2, fall: 17, cool: [0.10, 0.66], shut: [0.52, 0.96], stone: 0, drops: 8, far: 250, big: 1.0 },
    { secs: 1.7, wide: 10.5, span: [0.04, 0.95], reach: 74, gape: 2.6, runs: 5, fall: 62, cool: [0.24, 1.12], shut: [1.05, 1.64], stone: 0.30, drops: 22, far: 360, big: 1.5 },
    { secs: 2.25, wide: 20, span: [-0.03, 1.03], reach: 460, gape: 4.6, runs: 9, fall: 118, cool: [0.30, 1.48], shut: [1.42, 2.18], stone: 0.78, drops: 68, far: 560, big: 2.0 },
  ];
  const decay = (t, fast, swing) => Math.exp(-t * fast) * Math.cos(t * swing);
  // Where the box is, t seconds after the blow. The way of the blow is down and to the right.
  const POSES = [
    (t, slim) => ({ x: 5 * slim * decay(t, 11, 30), y: 3 * decay(t, 11, 30), rz: 0.9 * decay(t, 10, 27) }),
    (t, slim) => { const k = decay(t, 7.5, 21), r = Math.exp(-t * 7); return { x: 9 * slim * k + 2 * r * Math.sin(t * 97), y: 9 * k + 2 * r * Math.sin(t * 83), rx: -5 * k, ry: 5 * k * slim, rz: 1.9 * k, size: 1 - 0.035 * k }; },
    (t, slim) => {
      // Down at once, held there for a moment, then back with a swing, and it shakes all the while.
      const a = t - 0.09, k = a < 0 ? out(seg(t, 0, 0.035)) : decay(a, 6, 14), r = seg(t, 0.03, 0.08) * Math.exp(-t * 3.2);
      return { x: 8 * slim * k + 5.2 * r * Math.sin(t * 101), y: 27 * k + 5 * r * Math.sin(t * 87 + 1), rx: -13 * k + 1.6 * r * Math.sin(t * 69), ry: 7 * k * slim, rz: 2.3 * k + 0.9 * r * Math.sin(t * 79), size: 1 - 0.105 * k };
    },
  ];

  // The bars and the status word. On its back the card is a list, and what shows there is faint instead.
  function spare(s, card, c, u, over) { const clear = s.clear(card, c, u, true); if (over > 0.5) clear.fill(-999); return clear; }
  // A phone's right box stands at the edge of the page. Pushed over it, it would make the page wider for a moment.
  const tight = card => document.documentElement.clientWidth - card.getBoundingClientRect().right < 14;

  const playing = new Map(); // by card: the newest one
  function strike({ card, heat = 0 }) {
    const look = HEATS[clamp(Math.round(heat), 0, 2)], pose = POSES[HEATS.indexOf(look)], bars = [...card.querySelectorAll(".bar-container")], seed = Math.random(), edge = tight(card), me = {};
    const drops = [];
    let bits = null, runs = null, due = 0, up = false;
    const numbers = on => { if (on !== up) { up = on; bars.forEach(on ? stage.lift : stage.drop); } };
    playing.get(card)?.act?.stop();
    playing.set(card, me);
    const act = stage.add({
      cards: [card], on: card, secs: look.secs, z: 5, margin: 48, both: true,
      over() { numbers(false); if (playing.get(card) === me) { playing.delete(card); stage.tilt(card, null); } },
      paint(s, t, dt) {
        const c = s.shell(card), u = s.unit(bars[0]), w = c.w / u, h = c.h / u, over = s.turned(card), hinge = s.hinge(c, over), small = clamp(w / 330, 0.62, 1), slim = w < 235 ? 0.35 : 1;
        numbers(!over && s.seen(bars[0]));
        // Once Cyclone has the champion, the storm moves the box.
        const calm = window.cyclone?.worn?.(card) ? 0 : s.pointed(card) ? 0.25 : 1, { x = 0, y = 0, rx = 0, ry = 0, rz = 0, size = 1 } = pose(t, slim);
        if (calm) stage.tilt(card, { x: calm * (edge ? Math.min(0, x) : x), y: calm * y, rx: calm * rx, ry: calm * ry, rz: calm * rz, size: 1 + (size - 1) * calm, turn: over });
        // From the upper left to the lower right, over the middle of the box.
        const [a, b] = look.span, A = [-0.01 * w, 0.17 * h], B = [1.01 * w, 0.70 * h], from = [mix(A[0], B[0], a), mix(A[1], B[1], a)], to = [mix(A[0], B[0], b), mix(A[1], B[1], b)];
        const long = Math.hypot(to[0] - from[0], to[1] - from[1]), way = [(to[0] - from[0]) / long, (to[1] - from[1]) / long], bow = -0.085 * long;
        const on = g => { const k = bow * Math.sin(Math.PI * g); return [from[0] + way[0] * long * g - way[1] * k, from[1] + way[1] * long * g + way[0] * k]; }, at = ([px, py]) => hinge([c.x + px * u, c.y + py * u]);
        const wide = look.wide * small * (out(seg(t, 0, 0.07)) + 0.42 * seg(t, 0, 0.05) * Math.exp(-t * 7));
        runs ||= Array.from({ length: look.runs }, (_, i) => ({ g: (i + 0.5) / look.runs * 0.78 + 0.11 + (Math.random() - 0.5) * 0.3 / look.runs, far: 0.45 + 0.55 * Math.random(), late: 0.07 + 0.16 * Math.random(), slow: 0.55 + 0.35 * Math.random(), thick: 0.75 + 0.5 * Math.random() }));
        const list = new Float32Array(RUNS * 4), shut = ease(seg(t, ...look.shut));
        runs.forEach((one, i) => {
          const [px, py] = on(one.g), down = out(seg(t, one.late, one.late + one.slow * (0.6 + look.fall / 140)));
          list.set([px, py + wide * 0.2, look.fall * small * one.far * down, down <= 0 ? 0 : (2.1 + look.wide * 0.17) * small * one.thick * (1 - ease(seg(t, look.shut[0] - 0.12, look.shut[1] - 0.05)))], i * 4);
        });
        const mesh = s.sheet(c, u, -44, -44, w + 44, h + 44, hinge);
        s.draw(s.program("ll-lava", FLAT, LAVA), {
          uS: [w, h], uFrom: from, uWay: way, uLong: long, uBow: bow, uWide: wide, uRun: 1.15 * seg(t, 0, 0.055) + 0.02, uSeed: seed, uRuns: Object.assign(list, { size: 4 }),
          uCool: ease(seg(t, ...look.cool)), uShut: shut, uReach: look.reach * out(seg(t, 0.02, 0.22)), uGape: look.gape * (0.75 + 0.25 * small), uStone: look.stone * seg(t, 0.02, 0.09) * (1 - ease(seg(t, look.shut[0] + 0.1, look.secs - 0.04))),
          uFlash: Math.exp(-t * (heat > 1 ? 9 : 15)), uClear: spare(s, card, c, u, over), uAll: over > 0.5 ? BACK : 1,
        }, mesh, mesh.length / 4, "triangles");
        // Lava that the blow throws out: heavy drops, and the light ones that glow as they fly.
        if (!bits) {
          bits = stage.swarm(u);
          for (let i = 0; i < look.drops; i++) {
            const p = at(on(0.08 + 0.84 * Math.random())), away = Math.atan2(way[1], way[0]);
            const a = -Math.PI / 2 + away * 0.6 + (Math.random() - 0.5) * 2.3, fast = look.far * small * (0.35 + 0.65 * Math.random()) * u;
            drops.push({ x: p[0], y: p[1], vx: Math.cos(a) * fast, vy: Math.sin(a) * fast - (60 + 50 * heat) * u, life: (0.42 + 0.2 * heat) * (0.7 + 0.6 * Math.random()), size: look.big * small * (0.35 + 1.15 * Math.random() ** 2.4) * u, born: t });
            if (i % 2) bits.toss(1, p, { speed: look.far * 1.25 * small, aim: -Math.PI / 2 + away, wide: 2.8, color: [1, 0.66, 0.24], life: 0.35 + 0.1 * heat, lift: 30, fall: 520, size: 0.85 });
          }
          if (heat > 1) for (let i = 0; i < 20; i++) bits.toss(1, at(on(Math.random())), { speed: 330 * small, aim: -Math.PI / 2, wide: 3.4, color: i % 2 ? [0.16, 0.13, 0.115] : [0.24, 0.17, 0.13], kind: 2, life: 0.95, lift: 90, fall: 820, size: 1.7 * small });
        }
        // While it is hot, it spits.
        if (heat && t < look.cool[1]) for (due += dt * 14 * heat * (1 - seg(t, 0.2, look.cool[1])); due > 1; due--) { const p = at(on(0.1 + 0.8 * Math.random())); drops.push({ x: p[0], y: p[1], vx: (Math.random() - 0.5) * 120 * u, vy: -(60 + 90 * Math.random()) * u, life: 0.45, size: 0.95 * small * u, born: t }); }
        // Each drop is a heavy bead with its glow, drawn out along its way, and it darkens as it falls.
        const dots = [], beads = [];
        for (let i = drops.length - 1; i >= 0; i--) {
          const one = drops[i], age = t - one.born, q = age / one.life;
          if (q >= 1) { drops.splice(i, 1); continue; }
          const px = one.x + one.vx * age, py = one.y + one.vy * age + 450 * u * age * age, vx = one.vx, vy = one.vy + 900 * u * age, fast = Math.hypot(vx, vy) || 1, hot = 1 - q ** 1.7, r = one.size * 2.2 * Math.min(1, (1 - q) * 5), long = r * (1.05 + Math.min(1.1, fast / u / 600)), cx = vx / fast, cy = vy / fast, heat1 = Math.round((0.14 + 0.72 * hot) * 20) * 4;
          dots.push(px, py, one.size * 15, 0, 1, 0.36, 0.06, 0.5 * hot);
          for (const [a, b] of [[-1, -1], [1, -1], [-1, 1], [1, -1], [1, 1], [-1, 1]]) beads.push(px + cx * a * long - cy * b * r, py + cy * a * long + cx * b * r, a + heat1, b);
        }
        if (dots.length) { s.specks(dots); s.draw(s.program("ll-drop", FLAT, DROP), {}, new Float32Array(beads), beads.length / 4, "triangles"); }
        bits.fly(dt);
      },
    });
    if (!act) { numbers(false); if (playing.get(card) === me) playing.delete(card); return false; }
    me.act = act;
    return true;
  }

  stage.warm(["ll-lava", FLAT, LAVA], ["ll-drop", FLAT, DROP]);
  window.lavaLash = { strike };
})();
