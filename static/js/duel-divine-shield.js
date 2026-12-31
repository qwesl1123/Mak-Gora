// Divine Shield: a thick bubble of golden light stands round the Paladin's box, and nothing gets through it.
//
//   divineShield.wear({ card, now })   the shield is up. It swells out of the middle of the box, and now skips that
//   divineShield.cleanse(card)         the cast took spells off the Paladin: they are blown off the box and burn up
//   divineShield.hit(card)             something struck it: a dent in its edge, and one wave that runs over it
//   divineShield.bare(card, now)       it is over: the bubble tears open and is gone. now takes it away at once
//
// All its weight is in the edge. Over the text it is hardly more than a breath of light. The bubble stands round the box,
// not on its front, so the card turns inside it. Everything is measured in units from the corner of the box.
(() => {
  const { fxStage: stage } = window;
  if (!stage) return;
  const { HEAD, CLEAR, FLAT, clamp, seg, ease, out, mix } = stage.tools;
  const SWELL = 0.36, STILL = 0.95, TEAR = 0.12, GONE = 0.42; // seconds until it is out, until it lies still, until it tears, and to be gone after that

  const BUBBLE = HEAD + CLEAR + `
uniform vec2 uS; uniform float uExt, uGrow, uHot, uSeed, uBack, uAge, uFlash; uniform vec4 uWave[3], uDent; uniform vec4 uHole;
void main(){
  vec2 p = P, mid = uS*.5, h = mid + uExt, q = (p - mid)/uGrow;
  float R = uExt*2.3 + 5.0, wob = tex(q*.0024 + vec2(uSeed, uAge*.013)).r - .5;
  // how far inside its skin: never quite even, and pushed in where a blow lands
  vec2 a = abs(q) - h + R; float d = -(length(max(a, 0.0)) + min(max(a.x, a.y), 0.0) - R)*uGrow + wob*uExt*.30;
  vec2 to = p - uDent.xy; d -= uDent.z*exp(-dot(to, to)/(uDent.w*uDent.w));
  // a skin that bulges towards the player
  float deep = min(h.x, h.y)*uGrow*.60, rho = clamp(1.0 - d/deep, 0.0, 1.0);
  vec2 g = q/h; g = sign(g)*g*g*(.25 + abs(g)); g /= max(length(g), .001);
  vec2 slope = g*pow(rho, 2.6)*.97;
  // light that wanders in it, drawn out along the skin
  vec2 r = q*(.72 + .28*rho); r += (vec2(tex(r*.0034 + vec2(uAge*.010, uSeed)).r, tex(r*.0034 + vec2(uSeed + .4, -uAge*.012)).r) - .5)*92.0;
  float f1 = tex(r*vec2(.0036, .0058) + vec2(uAge*.012, uSeed)).r, f2 = tex(r*vec2(.0081, .0118) - vec2(uAge*.017, uSeed + .3)).r;
  float veil = ramp(.30, .86, f1*.72 + f2*.28), vein = pow(sat(1.0 - abs(f1 - .5)*4.6), 5.0)*ramp(.36, .62, f2);
  slope += (vec2(f1, f2) - .5)*.17;
  float ring = 0.0;
  for (int i = 0; i < 3; i++) {                                                 // the waves that blows send over it
    vec4 v = uWave[i]; vec2 e = p - v.xy; float l = max(1.0, length(e)), x = (l - v.z)/21.0, k = v.w*exp(-x*x);
    slope -= e/l*x*k*2.1; ring += k*ramp(-1.6, .5, x);
  }
  float n2 = min(dot(slope, slope), .965); vec3 N = vec3(slope*sqrt(n2/max(dot(slope, slope), .0001)), sqrt(1.0 - n2));
  float side = 1.0 - N.z, thick = pow(side, 1.15), uneven = .42 + 1.05*ramp(.28, .74, tex(vec2(atan(q.y, q.x)*.1592*2.0 + uAge*.020, d*.004 + uSeed)).r);
  float lamp = sat(dot(N, normalize(vec3(-.50,-.68,.42)))), low = sat(dot(N, normalize(vec3(.56,.66,.40)))), spark = pow(sat(dot(N, normalize(vec3(-.36,-.50,.79)))), 42.0);
  // gold glass: amber where it is deep, pale where the light falls on it, white where it shines
  vec3 c = vec3(.80,.40,.075)*thick*(.45 + .85*uneven) + vec3(1.0,.74,.32)*lamp*lamp*thick*1.35 + vec3(1.0,.62,.20)*low*low*low*thick*.75;
  c += vec3(1.0,.93,.74)*spark*(.10 + 1.1*thick)*(.5 + uneven);
  c += vec3(1.0,.88,.60)*exp(-abs(d - 1.4)/1.25)*(.30 + .75*uneven*(.35 + lamp));     // its outer edge
  float free = open(p, 20.0);
  vec3 inner = vec3(1.0,.72,.30)*(.030 + .105*veil*(.35 + .65*rho)) + vec3(1.0,.86,.55)*vein*(.10 + .30*rho);
  c += inner*mix(.22, 1.0, free)*mix(1.0, .45, uBack);
  c += vec3(1.0,.84,.50)*ring*(.40 + .45*thick)*mix(.40, 1.0, free);
  c += vec3(1.0,.88,.62)*exp(-dot(to, to)/(uDent.w*uDent.w*.42))*uFlash*mix(.45, 1.0, free);   // the blow itself
  // a soft window of light high on the left, as on any glass
  vec2 win = (q - h*vec2(-.52,-.70))/(h*vec2(.40,.115)); win.y += win.x*win.x*.55;
  c += vec3(1.0,.95,.80)*exp(-dot(win, win)*1.6)*.12*mix(.5, 1.0, free);
  c += vec3(1.0,.80,.42)*uHot*(.20 + .75*rho*rho + .5*veil);
  float body = sat(thick*1.15*(.55 + .5*uneven)), al = sat(max(body*.80, max(c.r, c.g)*.52));
  vec4 o = vec4(c, al)*ramp(-.6, .9, d);
  // a warm glow outside of it, and the tear
  o += light(vec3(1.0,.60,.20)*exp(min(d, 0.0)/6.5)*step(d, .9)*(.15 + .25*uneven + .8*uHot))*ramp(-26.0, -8.0, d)*(1.0 - ramp(-.6, .9, d));
  if (uHole.z > 0.0) {
    float s = length((p - uHole.xy)*vec2(1.0, 1.06)) - uHole.z + (tex(p*.0022 + uSeed + .4).r - .5)*52.0 + sin(atan(p.y - uHole.y, p.x - uHole.x)*9.0 + uSeed*40.0)*3.0;
    float lip = exp(-abs(s - 3.0)/3.4)*ramp(-.6, .9, d);
    o = o*ramp(-.8, .8, s)*(1.0 + 1.1*exp(-max(s, 0.0)/22.0)) + light(vec3(1.0,.86,.56)*lip*(.5 + .9*thick + .2*uneven))*uHole.w;
  }
  gl_FragColor = o;
}`;

  const GOLD = [1, 0.74, 0.3], PALE = [1, 0.92, 0.7], SOOT = [0.13, 0.09, 0.15], boxes = new Map(); // by card

  // A phone's right box stands at the edge of the page. Pushed over it, it would make the page wider for a moment.
  const tight = card => document.documentElement.clientWidth - card.getBoundingClientRect().right < 14;

  function wear({ card, now }) {
    let one = boxes.get(card);
    if (!one) boxes.set(card, (one = { card, seed: Math.random(), last: null }));
    stage.keep("divine " + card.id, card, late => start(one, late), now, true);
  }
  function start(one, late) {
    const { card } = one, bars = [...card.querySelectorAll(".bar-container")], waves = [];
    let bits = null, up = false, clock = 60 * one.seed, dent = null, over1 = null, moving = false, hot = 0, w = 1, h = 1, ext = 12;
    const numbers = on => { if (on !== up) { up = on; bars.forEach(on ? stage.lift : stage.drop); } };
    const place = () => { const s = stage.tools, c = s.shell(card), u = s.unit(bars[0]); return (x, y) => [c.x + x * u, c.y + y * u]; };
    // A point on the skin, for an angle from the middle.
    const skin = a => { const x = Math.cos(a), y = Math.sin(a), k = Math.min((w / 2 + ext * 0.8) / Math.max(1e-3, Math.abs(x)), (h / 2 + ext * 0.8) / Math.max(1e-3, Math.abs(y))); return [w / 2 + x * k, h / 2 + y * k]; };
    const act = stage.add({
      cards: [card], on: card, secs: Infinity, z: 2.6, margin: 58, both: true,
      over() { numbers(false); if (moving) stage.tilt(card, null); if (one.act === this) one.act = null; },
      paint(s, t, dt) {
        const c = s.shell(card), u = s.unit(bars[0]), turn = s.turned(card), back = ease(turn), clear = s.clear(card, c, u), age = late ? 9 : t, point = (x, y) => [c.x + x * u, c.y + y * u];
        w = c.w / u; h = c.h / u; ext = clamp(clear[0] * 0.8, 6, 13);
        numbers(!turn && s.seen(bars[0]));
        bits ||= stage.swarm(u);
        // On the back all of the middle is text.
        if (turn) for (const k of [0, 4, 8]) [16, 16, w - 16, h - 16].forEach((v, i) => { clear[k + i] = mix(clear[k + i], v, back); });
        clock += dt * (1 + 7 * Math.exp(-age * 3));
        // It swells fast, a little too far, and comes to rest.
        const grow = age < SWELL ? 0.10 + 0.93 * out(age / SWELL) : 1 + 0.03 * Math.exp(-(age - SWELL) * 6) * Math.cos((age - SWELL) * 17);
        if (!late && age >= SWELL * 0.72 && !one.out) {
          one.out = true;
          for (let i = 0; i < 34; i++) { const a = Math.random() * 6.283; bits.toss(1, point(...skin(a)), { speed: 170, color: i % 3 ? GOLD : PALE, life: 0.6, fall: -30, size: 1.5, aim: a, wide: 1.1 }); }
        }
        hot = Math.max(hot * Math.exp(-dt * 7), age < STILL ? 0.95 * (1 - seg(age, 0.1, 0.7)) : 0);
        for (const v of waves) v.t += dt;
        while (waves.length && waves[0].t > 1) waves.shift();
        // Where a blow lands the skin gives way and springs back, and the box moves a little with it.
        if (dent) dent.t += dt;
        const k = !dent || dent.t > 1 ? 0 : dent.t < 0.045 ? dent.t / 0.045 : Math.exp(-(dent.t - 0.045) * 7) * Math.cos((dent.t - 0.045) * 24);
        if (Math.abs(k) > 0.03) { const x = dent.way[0] * k * 9; moving = true; stage.tilt(card, { x: tight(card) ? Math.min(0, x) : x, y: dent.way[1] * k * 9, rz: k * 0.9 * dent.way[0], turn }); } else if (moving && (!dent || dent.t > 0.6)) { moving = false; stage.tilt(card, null); }
        const hole = [0, 0, 0, 0];
        if (over1 !== null) {
          over1 += dt;
          hot = Math.max(hot, 0.35 * seg(over1, 0, TEAR) * (1 - seg(over1, TEAR, TEAR + 0.2)));
          const q = seg(over1, TEAR, TEAR + GONE), far = Math.hypot(Math.max(one.last[0], w - one.last[0]), Math.max(one.last[1], h - one.last[1])) + ext + 46;
          if (q >= 1) { if (!bits.busy) return this.stop(); bits.fly(dt); return; }
          if (q > 0) {
            hole.splice(0, 4, one.last[0], one.last[1], 4 + far * (1 - Math.pow(1 - q, 1.7)), 1 - 0.7 * q);
            // Beads run ahead of the torn edge.
            for (let i = 0; i < 9; i++) {
              const a = Math.random() * 6.283, x = hole[0] + Math.cos(a) * hole[2], y = hole[1] + Math.sin(a) * hole[2];
              if (x > -ext && y > -ext && x < w + ext && y < h + ext) bits.toss(1, point(x, y), { speed: 130, color: Math.random() < 0.4 ? PALE : GOLD, kind: Math.random() < 0.55 ? 1 : 0, life: 0.62, lift: 14, fall: 210, size: 1.25, aim: a, wide: 0.9 });
            }
          }
        }
        const packed = new Float32Array(12);
        waves.forEach((v, i) => packed.set([v.x, v.y, v.t * 560 * (0.7 + 0.3 * Math.exp(-v.t * 3)), v.k * Math.exp(-v.t * 2.6) * (1 - seg(v.t, 0.7, 1))], i * 4)); packed.size = 4;
        s.draw(s.program("divine-bubble", FLAT, BUBBLE), {
          uS: [w, h], uClear: clear, uExt: ext, uGrow: grow, uHot: hot, uSeed: one.seed, uAge: clock, uBack: back, uWave: packed, uDent: dent ? [dent.x, dent.y, k * dent.deep, dent.wide] : [0, 0, 0, 1], uHole: hole, uFlash: dent ? 1.5 * Math.exp(-dent.t * 9) : 0,
        }, s.plate(c, u, -ext - 28, -ext - 28, w + ext + 28, h + ext + 28), 4);
        bits.fly(dt);
        this.calm = over1 === null && age > 1.6 && !waves.length && !moving && !bits.busy;
      },
    });
    if (!act) return null;
    if (late) one.out = true;
    one.act = act;
    one.strike = () => {
      if (over1 !== null || !bits) return;
      // Somewhere on the edge, away from the last blow and from the corner with the button.
      let a = 0, far = -1;
      for (let i = 0; i < 12; i++) { const b = Math.random() * 6.283, [x, y] = skin(b), d = Math.min(150, one.last ? Math.hypot(x - one.last[0], y - one.last[1]) : 150) * (x > w * 0.7 && y < h * 0.3 ? 0.2 : 1); if (d > far) { far = d; a = b; } }
      const [x, y] = skin(a), point = place(), way = [-Math.cos(a), -Math.sin(a)], small = clamp(w / 330, 0.6, 1);
      one.last = [x, y];
      dent = { x, y, t: 0, deep: 25 * small, wide: 74 * small, way };
      waves.push({ x, y, t: 0, k: 1 }); if (waves.length > 3) waves.shift();
      hot = 0.42; act.calm = false;
      bits.toss(20, point(x, y), { speed: 420, color: PALE, kind: 2, life: 0.45, lift: 20, size: 1.5, spread: 20, aim: a, wide: 2.6 });
      bits.toss(26, point(x, y), { speed: 210, color: GOLD, life: 0.5, size: 2, spread: 16, aim: a, wide: 2.6, fall: 40 });
    };
    one.burn = () => {
      if (over1 !== null || !bits) return;
      const point = place();
      waves.push({ x: w / 2, y: h / 2, t: 0, k: 0.8 }); if (waves.length > 3) waves.shift();
      hot = Math.max(hot, 0.3); act.calm = false;
      for (let i = 0; i < 26; i++) {
        const a = (i / 26) * 6.283 + Math.random() * 0.3, x = w / 2 + Math.cos(a) * w * (0.2 + 0.26 * Math.random()), y = h / 2 + Math.sin(a) * h * (0.2 + 0.26 * Math.random());
        bits.toss(2, point(x, y), { speed: 270, color: SOOT, kind: 3, life: 0.75, lift: 8, fall: -40, size: 2, spread: 14, aim: a, wide: 0.5 });
        bits.toss(1, point(x, y), { speed: 300, color: [1, 0.45, 0.12], life: 0.6, lift: 8, fall: -40, size: 1.5, spread: 14, aim: a, wide: 0.5 });
      }
    };
    one.tear = () => { if (over1 === null) { over1 = 0; one.last ||= skin(4.3); one.act = null; act.calm = false; } };
    return act;
  }
  function bare(card, now) {
    const one = boxes.get(card);
    if (!one) return;
    boxes.delete(card);
    const act = stage.free("divine " + card.id);
    if (now) act?.stop(); else if (act) one.tear();
  }

  stage.warm(["divine-bubble", FLAT, BUBBLE]);
  window.divineShield = {
    wear, bare,
    hit(card) { const one = boxes.get(card); if (one?.act) one.strike(); return Boolean(one); },
    cleanse(card) { const one = boxes.get(card); if (one?.act) one.burn(); return Boolean(one); },
    worn: card => boxes.has(card),
  };
})();
