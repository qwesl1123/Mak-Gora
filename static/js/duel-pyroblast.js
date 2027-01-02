// Pyroblast: a small sun. It gathers over the Mage's box, is thrown, and hits the enemy's box so hard that the box goes
// back into the page. Afterwards the scorch eats outwards from where it hit, like fire through paper, and cools.
//
//   pyroblast.gather({ card, foe })   at the name of the spell: card is the Mage's box, foe the one that it will hit
//   pyroblast.hurl(card)              it leaves the Mage's box, a moment before the number
//   pyroblast.strike({ card, foe })   at the number: card is the box that it hits
//   pyroblast.loose(card)             nothing was hit: it goes out where it is
//
// Wildfire Bomb burns along the frame and leaves flames there. This one has one middle, and nothing burns afterwards. The bars and
// the status word stay clear but for the flash, the numbers lie on top. Nothing stays. A card that is turned over goes on showing
// it, fainter on its back. Everything is measured in units from the corner of the box.
(() => {
  const { fxStage: stage } = window;
  if (!stage) return;
  const { HEAD, CLEAR, FLAT, clamp, seg, ease, out, mix } = stage.tools;
  const FLIGHT = 0.3, SECS = 1.9, BACK = 0.55;

  const HOT = `
// from a deep red over orange and yellow to white
vec3 heat(float x){ return vec3(1.62*ramp(.0, .40, x), 1.26*ramp(.17, .90, x), 1.10*ramp(.60, 1.28, x)); }`;
  // The sun. P is measured in its radius. uBack points to where it came from: its flames trail that way.
  const SUN = HEAD + HOT + `
uniform vec2 uBack; uniform float uTail, uHot, uSeed, uAll;
void main(){
  float along = dot(P, uBack), t = uT + uSeed*9.0; vec2 side = P - uBack*along, e = side + uBack*(along > 0.0 ? along/(1.0 + uTail) : along); float l = length(e);
  // the flames: torn off at the rim, drawn out backwards
  vec2 run = uBack*t*(.62 + .9*uTail); float a = tex(P*.115 - run*.5 + uSeed).r, b = tex(P*.27 - run + (a - .5)*.16).g, c = tex(P*.062 - run*.3).r, n = a*.48 + b*.30 + c*.22;
  float room = (.16 + .74*sat(along*.75 + .38))*(1.0 + .45*uTail), k = sat(.96 - max(l - .86, 0.0)/room + (n - .5)*2.4 - .22*ramp(1.0, 2.2, l));
  vec3 fire = heat(k*.80*(.66 + .62*b)); vec4 o = vec4(fire, 1.0)*sat(k*2.0);
  // the ball: grains that boil up in its middle and sink at its rim, whiter towards the viewer
  vec2 ball = side + uBack*(along > 0.0 ? along/(1.0 + .22*uTail) : along); float r = length(ball);
  if (r < 1.08) {
    float z = sqrt(max(0.0, 1.0 - r*r)); vec2 m = ball/(.62 + .75*z) + uBack*t*.35; m += (vec2(tex(m*.13 + t*.05).r, tex(m*.13 + .4 - t*.04).r) - .5)*.5;
    float grain = ramp(.0, .50, tex(m*.155 + uSeed).b), fleck = tex(m*.30 - t*.06).r, hot = .33 + .46*z*z + .34*grain + .66*(fleck - .5);
    o = lay(o, vec4(heat(hot*uHot), 1.0)*ramp(1.06, .90, r + (n - .5)*.20));
  }
  o += light(vec3(1.0,.43,.10)*(exp(-max(l - .8, 0.0)*1.5)*.42 + exp(-max(l - .8, 0.0)*.62)*.13)*ramp(5.2, 2.6, length(P))*(1.0 - .8*o.a));
  gl_FragColor = o*ramp(5.1, 3.4, length(P))*uAll;
}`;
  // What it does to the box. uA: seconds since it hit. uFar: how far it is to the farthest corner.
  const HIT = HEAD + CLEAR + HOT + `
uniform vec2 uS, uAt; uniform float uA, uFar, uEat, uFade, uSeed, uAll;
void main(){
  vec2 q = P - uAt, c = abs(P - uS*.5) - uS*.5; float l = length(q), rim = max(c.x, c.y), in1 = ramp(1.5, -1.0, rim), clear = open(P, 10.0); vec2 dir = q/max(l, 1.0);
  float big = tex(P*.0060 + uSeed).r, mid = tex(P*.0165 - uSeed).r, fine = tex(P*.046 + uSeed).g;
  // the scorch: ash inside, and the line of fire where it still eats its way outwards, at some places faster than at others
  float slow = tex(P*.0031 + uSeed*2.0).r, edge = uEat*(.50 + .74*slow) + (big - .5)*30.0 + (mid - .5)*11.0 + (fine - .5)*3.0, d = edge - l, eaten = ramp(-1.0, 3.0, d)*in1, live = 1.0 - uFade;
  float ash = tex(P*.013 + uSeed*3.0).r*.45 + mid*.30 + fine*.25, keep = eaten*ramp(uFade*1.6 - .6, uFade*1.6, 1.02 - .5*slow - .28*big - .2*fine);
  vec3 coal = vec3(.020,.015,.013) + vec3(.15,.130,.118)*ramp(.30, .95, ash)*(.5 + .7*fine);
  vec4 o = vec4(coal, 1.0)*keep*.80*mix(.14, 1.0, clear);
  float creep = .35 + 1.25*ramp(.28, .72, tex(dir*.24 + vec2(uSeed, uA*.25)).r), line = exp(-d*d/(d > 0.0 ? 20.0 : 4.0)), ember = exp(-max(d, 0.0)/(9.0 + 34.0*live))*step(0.0, d), warm = live*ramp(.04, .22, uA);
  vec3 f = heat(.34 + .58*live)*line*creep*1.15 + vec3(1.0,.24,.035)*ember*(.20 + 1.5*ramp(.66, .92, fine)*ramp(.40, .62, mid))*creep + vec3(1.0,.36,.07)*exp(-max(-d, 0.0)/9.0)*step(d, 0.0)*creep*.45;
  o += light((1.0 - exp(-f*1.3))*warm*in1*mix(.10, 1.0, clear));
  // the blast: tongues of fire from the middle outwards, each of its own length, out at once and then eaten up
  float burst = 1.0 - pow(1.0 - sat(uA/.10), 3.0), ray = tex(dir*.20 + vec2(uSeed, uA*.16)).r*.50 + tex(dir*.47 - vec2(uSeed, uA*.22)).r*.50;
  vec2 m = q*.0098/(.45 + 3.1*uA) + uSeed; m += (vec2(tex(m*.8 + .2).r, tex(m*.8 + .6).r) - .5)*.16; float roil = tex(m).r*.62 + tex(m*2.4).g*.38;
  float tall = uFar*burst*(.42 + 1.30*ray*ray), eat = ramp(.07, .52, uA), k = sat(1.22*(1.0 - l/max(tall, 1.0)) + .42 + (roil - .5)*(1.1 + .9*eat) - 2.5*eat - .30*ramp(.5, 1.0, l/max(tall, 1.0)));
  vec3 fire = heat(k*.84*(.52 + .84*roil) + .55*exp(-uA*16.0)); float al = sat(k*2.6)*ramp(0.0, .02, uA)*ramp(.64, .46, uA);
  o = lay(o, vec4(fire, 1.0)*al*mix(mix(.16, 1.0, clear), 1.0, ramp(.24, .06, uA)));
  // the shock that runs ahead of it, torn by the same fire, and the white of the first instant
  float run = uFar*1.2*(1.0 - pow(1.0 - sat(uA/.30), 2.6))*(.86 + .30*ray), ring = (l - run)/(3.0 + 26.0*uA);
  o += light(vec3(1.0,.66,.32)*exp(-ring*ring)*ramp(.20, .05, uA)*ramp(.02, .05, uA)*(.15 + 1.0*ramp(.35, .75, roil)));
  float white = ramp(.19, .035, uA); o = lay(o, vec4(1.0, .95, .84, 1.0)*white*exp(-max(rim, 0.0)/15.0)*sat(1.22*exp(-pow(l/(uFar*mix(.36, .74, white)), 1.5))));
  o += light(vec3(1.0,.42,.09)*exp(-uA*5.5)*exp(-l/(uFar*.5))*.34*(1.0 - .7*o.a));
  gl_FragColor = o*ramp(64.0, 30.0, rim)*uAll;
}`;

  function spare(s, card, c, u, over) { const clear = s.clear(card, c, u, true); if (over > 0.5) clear.fill(-999); return clear; }
  // A phone's right box stands at the edge of the page. Pushed over it, it would make the page wider for a moment.
  const tight = card => document.documentElement.clientWidth - card.getBoundingClientRect().right < 14;
  const stormy = card => window.cyclone?.worn?.(card) || false;   // the storm moves that box
  // The numbers lie on top of the drawing only while the front is up. In between they turn with the card.
  function numbers(bars) { let up = false; return on => { if (on !== up) { up = on; bars.forEach(on ? stage.lift : stage.drop); } }; }
  const barsOf = card => [...card.querySelectorAll(".bar-container")];
  // Which way one box lies from another: [1, 0] to the right, [0, 1] below.
  function way(from, to) {
    const a = from.getBoundingClientRect(), b = to.getBoundingClientRect(), x = b.left + b.width / 2 - a.left - a.width / 2, y = b.top + b.height / 2 - a.top - a.height / 2;
    return Math.abs(x) > Math.abs(y) ? [Math.sign(x), 0] : [0, Math.sign(y) || 1];
  }
  const WHERE = [0.5, 0.43];   // where it gathers and where it hits, in parts of a box
  const suns = new Map(), hits = new Map();   // by card: the Mage's, the one that was hit

  // ---- the sun -----------------------------------------------------------------------------
  function gather({ card, foe }) {
    suns.get(card)?.act?.stop();
    const sun = { gone: null, cold: null }, mine = barsOf(card), theirs = barsOf(foe), top = numbers([...mine, ...theirs]), seed = Math.random(), to = way(card, foe), edge = tight(card);
    let bits = null, due = 0;
    suns.set(card, sun);
    const act = stage.add({
      cards: [card, foe], secs: 9, z: 7, margin: 60, both: true,
      over() { top(false); if (suns.get(card) === sun) { suns.delete(card); if (!sun.still) stage.tilt(card, null); } },
      paint(s, t, dt) {
        const a = s.shell(card), b = s.shell(foe), u = s.unit(mine[0]), over = s.turned(card), A = [a.x + a.w * WHERE[0], a.y + a.h * WHERE[1]], B = [b.x + b.w * WHERE[0], b.y + b.h * WHERE[1]];
        top(s.seen(mine[0]) && s.seen(theirs[0]) && !over && !s.turned(foe));
        bits ||= stage.swarm(u);
        // Without a word from the log it goes out by itself.
        if (sun.gone === null && sun.cold === null && t > 2.6) sun.cold = 0;
        if (sun.gone !== null) sun.gone += dt;
        if (sun.cold !== null && (sun.cold += dt) > 0.75) return this.stop();
        const f = sun.gone === null ? 0 : 0.9 * Math.pow(Math.min(1, sun.gone / FLIGHT), 1.7), full = clamp(Math.min(a.w, a.h) / u * 0.155, 24, 46), grown = 1.10 * out(seg(t, 0, 0.42)) - 0.10 * ease(seg(t, 0.3, 0.6));
        const cold = sun.cold === null ? 0 : seg(sun.cold, 0, 0.42), R = full * grown * (1 + 0.03 * Math.sin(t * 31)) * mix(1, 1.42, f) * (1 + 0.30 * Math.sin(Math.PI * Math.min(1, f * 1.1))) * (1 - ease(cold));
        // It sinks back a little before it is thrown, and flies in a flat arc.
        const pull = ease(seg(t, 0.12, 0.5)) * 7 * u, side = Math.sin(Math.PI * f) * 0.10 * Math.hypot(B[0] - A[0], B[1] - A[1]), at = [mix(A[0] - to[0] * pull, B[0], f) + to[1] * side, mix(A[1] - to[1] * pull, B[1], f) - to[0] * side];
        const fast = sun.gone === null ? 0 : seg(sun.gone, 0, 0.16), back = [mix(0, -to[0], fast), mix(-1, -to[1], fast)], len = Math.hypot(...back) || 1;
        if (len < 0.2) { back[0] = to[1] ? 1 : 0; back[1] = to[1] ? 0 : -1; } else { back[0] /= len; back[1] /= len; }
        // The Mage's box gives way to it, and springs back when it is gone.
        if (!stormy(card) && !sun.still) {
          const load = ease(seg(t, 0.05, 0.45)) * (sun.gone === null ? 1 - cold : 0), kick = sun.gone === null ? 0 : Math.exp(-sun.gone * 9) * Math.cos(sun.gone * 20) * seg(sun.gone, 0, 0.03), calm = s.pointed(card) ? 0.25 : 1, hum = load * 0.7;
          const x = -to[0] * (4 * load + 9 * kick) + hum * Math.sin(t * 91);
          stage.tilt(card, { x: calm * (edge ? Math.min(0, x) : x), y: calm * (-to[1] * (4 * load + 12 * kick) + hum * Math.sin(t * 77)), rx: calm * to[1] * (2.5 * load + 5 * kick), ry: -calm * to[0] * (2.5 * load + 5 * kick), size: 1 - 0.022 * load * calm, turn: over });
        }
        // Sparks are drawn into it, later they stream from it.
        if (sun.gone === null && sun.cold === null && t < 0.6) for (due += dt * 130; due > 1; due--) {
          const g = Math.random() * 6.283, d = full * u * (1.9 + 1.5 * Math.random()); bits.toss(1, [A[0] + Math.cos(g) * d, A[1] + Math.sin(g) * d], { speed: d / u * 3.6, aim: g + Math.PI, wide: 0.3, color: Math.random() < 0.5 ? [1, 0.62, 0.2] : [1, 0.42, 0.08], life: 0.32, lift: 0, fall: 0, size: 0.95 });
        }
        if (sun.gone !== null) for (due += dt * 190; due > 1; due--) bits.toss(1, [at[0] + (Math.random() - 0.5) * R * u * 1.5, at[1] + (Math.random() - 0.5) * R * u * 1.5], { speed: 150, aim: Math.atan2(-to[1], -to[0]), wide: 1.2, color: Math.random() < 0.5 ? [1, 0.68, 0.26] : [1, 0.4, 0.08], life: 0.4, lift: 0, fall: 60, size: 1 });
        if (sun.cold !== null && cold < 0.8) for (due += dt * 60; due > 1; due--) bits.toss(1, at, { speed: 50, color: [0.20, 0.17, 0.16], kind: 3, life: 0.7, lift: 34, size: 1.5, spread: R * 1.2 });
        bits.fly(dt);
        if (R > 1) {
          const ext = 5.2, mesh = new Float32Array([[-ext, -ext], [-ext, ext], [ext, -ext], [ext, ext]].flatMap(([x, y]) => [at[0] + x * R * u, at[1] + y * R * u, x, y]));
          s.draw(s.program("pb-sun", FLAT, SUN), { uBack: back, uTail: 1.15 * fast, uHot: mix(0.84, 1.06, seg(t, 0.1, 0.5)) * (1 - 0.55 * cold), uSeed: seed, uAll: (over > 0.5 && f < 0.3 ? BACK : 1) * Math.min(1, t * 14) }, mesh, 4);
        }
      },
    });
    if (!act) { top(false); suns.delete(card); return false; }
    sun.act = act;
    return true;
  }
  function hurl(card) { const sun = suns.get(card); if (sun?.act?.alive && sun.cold === null) sun.gone ??= 0; }
  function loose(card) { const sun = suns.get(card); if (sun?.act?.alive && sun.gone === null) sun.cold ??= 0; }

  // ---- the hit -----------------------------------------------------------------------------
  // Where the box is, t seconds later. shove: driven back at once, held there, thrown forward again and a little too far. growl:
  // how hard it shakes meanwhile.
  function shake(t) {
    const a = t - 0.10;
    return { shove: a < 0 ? out(seg(t, 0, 0.035)) : Math.exp(-a * 5.6) * Math.cos(a * 11.5) * (1 - ease(seg(t, 0.9, 1.3))), growl: seg(t, 0.03, 0.08) * Math.exp(-t * 3) * (1 - ease(seg(t, 0.9, 1.3))) };
  }
  function strike({ card, foe }) {
    const sun = suns.get(foe);
    if (sun) { sun.still = true; sun.act?.stop(); if (!stormy(foe)) stage.tilt(foe, null); }
    hits.get(card)?.act?.stop();
    const bars = barsOf(card), top = numbers(bars), [dx, dy] = way(foe, card), seed = Math.random(), edge = tight(card), hit = {};
    let bits = null, due = 0, thrown = false;
    hits.set(card, hit);
    const act = stage.add({
      cards: [card], on: card, secs: SECS, z: 6, margin: 66, both: true,
      over() { top(false); if (hits.get(card) === hit) { hits.delete(card); if (!stormy(card)) stage.tilt(card, null); } },
      paint(s, t, dt) {
        const c = s.shell(card), u = s.unit(bars[0]), w = c.w / u, h = c.h / u, over = s.turned(card), hinge = s.hinge(c, over), { shove, growl } = shake(t), calm = s.pointed(card) ? 0.25 : 1, slim = w < 235 ? 0.4 : 1;
        top(!over && s.seen(bars[0]));
        if (!stormy(card)) {
          const jx = growl * (7 * Math.sin(t * 103) + 4 * Math.sin(t * 61 + 1)), jy = growl * (6 * Math.sin(t * 89 + 2) + 3.5 * Math.sin(t * 53)), x = dx * 15 * shove + jx * slim;
          stage.tilt(card, { x: calm * (edge ? Math.min(0, x) - 2 * growl : x), y: calm * (dy * 34 * shove + jy), rx: calm * (-dy * 20 * shove + growl * 2 * Math.sin(t * 71)), ry: calm * (dx * 20 * shove), rz: calm * (1.5 * shove + growl * 1.2 * slim * Math.sin(t * 83)), size: 1 - 0.155 * shove * calm, turn: over });
        }
        const at = [w * WHERE[0], h * WHERE[1]], far = Math.hypot(Math.max(at[0], w - at[0]), Math.max(at[1], h - at[1])), mesh = s.sheet(c, u, -62, -62, w + 62, h + 62, hinge);
        s.draw(s.program("pb-hit", FLAT, HIT), { uS: [w, h], uAt: at, uA: t, uFar: far, uEat: far * (0.38 * out(seg(t, 0, 0.14)) + 0.95 * ease(seg(t, 0.06, 1.2)) ** 0.8), uFade: ease(seg(t, 0.75, SECS - 0.06)), uSeed: seed, uClear: spare(s, card, c, u, over), uAll: over > 0.5 ? BACK : 1 }, mesh, mesh.length / 4, "triangles");
        const p = hinge([c.x + at[0] * u, c.y + at[1] * u]);
        bits ||= stage.swarm(u);
        if (!thrown && t > 0.06) {
          thrown = true;
          // Out of the white come sparks and cinders, all at once and away from the middle.
          const far1 = 0.6 + 0.4 * slim, fling = (n, near, set) => { for (let i = 0; i < n; i++) { const g = Math.random() * 6.283, r = near * (0.5 + 0.6 * Math.random()); bits.toss(1, hinge([p[0] + Math.cos(g) * r * u * slim ** 0.5, p[1] + Math.sin(g) * r * u]), { aim: g, wide: 0.5, ...set, speed: set.speed * far1 }); } };
          fling(64, 60, { speed: 720, color: [1, 0.74, 0.34], life: 0.55, lift: 20, fall: 420, size: 1.2 });
          fling(34, 80, { speed: 560, color: [1, 0.38, 0.08], life: 0.8, lift: 60, fall: 560, size: 1.4 });
          fling(22, 105, { speed: 480, color: [0.55, 0.20, 0.06], kind: 2, life: 0.85, lift: 110, fall: 900, size: 1.6 });
        }
        // Ash that the last heat lifts off.
        if (t > 0.45 && t < 1.5 && (over <= 0.5)) for (due += dt * 26; due > 1; due--) bits.toss(1, hinge([c.x + c.w * (0.12 + 0.76 * Math.random()), c.y + c.h * (0.1 + 0.6 * Math.random())]), Math.random() < 0.5 ? { speed: 24, color: [0.34, 0.30, 0.28], kind: 2, life: 1.0, lift: 46, fall: -40, size: 1.0 } : { speed: 24, color: [1, 0.46, 0.1], life: 0.9, lift: 52, fall: -50, size: 0.7 });
        bits.fly(dt);
      },
    });
    if (!act) { top(false); hits.delete(card); return false; }
    hit.act = act;
    return true;
  }

  stage.warm(["pb-sun", FLAT, SUN], ["pb-hit", FLAT, HIT]);
  window.pyroblast = { gather, hurl, strike, loose };
})();
