// Cyclone: a whirlwind takes the enemy's box off the page. It sways in the wind until the spell lets go.
//
//   cyclone.rise(card)             the wind comes up round the box
//   cyclone.wear({ card, now })    the champion is caught: the box is lifted and both bars go pale, because
//                                  nothing can hurt or heal them. now skips the movement
//   cyclone.hit(card)              something struck it: the wind takes the blow once round the box
//   cyclone.bare(card, now)        the wind flies apart and the box comes down. now does it at once
//
// The wind goes round the box: behind it, and in front of it, where it leaves the bars and the status word clear.
// It also goes on when the card is turned over. The card turns inside the wind, and in front of its back, which is
// there to be read, only a breath of it is left.
// While the mouse is at the button that turns the card, the box hangs still in the wind, so that the button can be hit.
(() => {
  const { fxStage: stage } = window;
  if (!stage) return;
  const { FLAT, HEAD, CLEAR, clamp, seg, ease, out, inn, mix } = stage.tools;
  const RISE = 0.7, LOOSE = 0.85;

  // One strip of a round wall of wind. a: place, way round (0 to 1), across. b: place on the box, depth, which strip.
  const WIND_V = `
attribute vec4 a; attribute vec4 b; uniform vec2 uSize; uniform mat3 uTilt; varying highp vec2 P; varying highp vec4 Q;
void main(){ P = a.zw; Q = b; vec3 q = uTilt*vec3(a.xy, 1.0); gl_Position = vec4(q.x/uSize.x*2.0 - q.z, q.z - q.y/uSize.y*2.0, 0.0, q.z); }`;
  const WIND = HEAD + CLEAR + `
varying highp vec4 Q;
uniform vec2 uS; uniform float uTurn, uOn, uGust, uBlow, uSlim, uBack;
void main(){
  float s = P.x, k = floor(Q.w), half1 = fract(Q.w)*100.0, v = P.y*half1, h = fract(sin(k*12.9898 + 2.0)*43758.5453), own = uTurn*(1.0 + .13*k) - s;
  vec2 p = Q.xy; float in1 = min(uS.x*.5*uSlim - abs(p.x - uS.x*.5), min(p.y, uS.y - p.y)), deep = Q.z;
  // long strokes that chase each other round, each with a sharp head and a tail that thins out
  float line = 0.0, soft = 0.0, head = 0.0;
  for (int i = 0; i < 7; i++) {
    float f = float(i) + k*7.0, a = fract(sin(f*37.71 + 1.7)*4375.85), b = fract(a*71.3), c = fract(a*913.7), q = fract(own*(b > .72 ? 2.0 : 1.0) + a), t = q/(.22 + .34*c);
    if (t >= 1.0) continue;
    float y = half1*(1.7*b - .85) + half1*.22*sin(6.28318*(q*1.6 + c) + uT*1.3), wide = (.55 + 1.15*c)*pow(1.0 - t, .8)*ramp(.0, .05, t), d = abs(v - y);
    line += exp(-d*d/(wide*wide + .02))*(1.0 - t*.55)*step(.03, wide); soft += exp(-d/(1.6 + 3.6*wide))*(1.0 - t)*ramp(.0, .05, t); head += exp(-d*d/2.2)*bell((t - .03)/.05);
  }
  float body = ramp(1.0, .55, abs(P.y)), veil = texture2D(uN, vec2(own*1.0 + h, P.y*.035 + k*.21), 3.0).r;
  float blow = step(.0, uBlow)*bell((fract(s - uBlow + .5) - .5)/.07)*(1.0 - ramp(.75, 1.0, uBlow));
  vec3 c = mix(vec3(.34,.78,.52), vec3(.94,1.0,.96), sat(line*.85 + deep*.12));
  float al = sat(line)*.88 + soft*.17 + head*.25 + ramp(.45, .8, veil)*body*.13 + blow*(ramp(1.0, .2, abs(P.y))*.40 + line*.5);
  al *= 1.0 + .5*uGust;
  c = mix(c, vec3(1.0,1.0,.88), sat(blow*.9));
  // Behind the box it can't be seen, in front of it the text comes first.
  if (deep < 0.0) al *= .55*ramp(.0, -1.6, in1);
  else al *= mix(1.0, mix(.08 + .09*uBack, .56, open(p, 13.0)), ramp(-5.0, 4.0, in1));
  gl_FragColor = vec4(c, 1.0)*sat(al)*uOn;
}`;
  // The bars while nothing can touch them: the color blown out, the level as it was.
  const PALE = HEAD + `
uniform float uW, uX, uOn, uTurn; uniform vec2 uShield;
void main(){
  vec2 p = P; if (p.x < 0.0 || p.x > uW || p.y < 0.0 || p.y > 18.0) discard;
  float at = ramp(uOn*(uW + 60.0) - 60.0, uOn*(uW + 60.0) - 90.0, p.x - 34.0*tex(vec2(p.x*.004, p.y*.03 + uT*.2)).r), y = (p.y - 9.0)/9.0;
  float n = tex(vec2(p.x*.0036 - uT*.62, p.y*.040)).r, m = tex(vec2(p.x*.0075 - uT*1.25, p.y*.075 + .3)).g, line = pow(1.0 - abs(m - .5)*2.0, 6.0);
  float full = ramp(uX + .5, uX - .5, p.x);
  vec3 c = mix(vec3(.13,.18,.155), vec3(.43,.53,.47), sat(n*1.25 - .12 - y*.18)) + vec3(.80,.96,.86)*line*.20;
  c += vec3(.8,.95,.86)*(exp(-p.y*.9)*.40 + exp(-(uX - p.x)/1.6)*.55);
  float shield = step(uShield.x, p.x)*step(p.x, uShield.y);
  vec4 o = mix(vec4(vec3(.05,.08,.065)*.45 + vec3(.5,.7,.58)*line*.10, .45), vec4(c, 1.0), full);
  o = mix(o, vec4(vec3(.74,.80,.80)*(.62 + .25*line), 1.0), shield*.85);
  gl_FragColor = o*at;
}`;
  // Its shadow on the page, now that it hangs in the air.
  const SHADOW = HEAD + `
uniform vec2 uR; uniform float uOn;
void main(){ float d = length(P/uR); gl_FragColor = vec4(0.0, 0.0, 0.0, uOn*ramp(1.0, .1, d)); }`;

  const boxes = new Map(); // by card
  const share = bar => clamp((parseFloat(bar.querySelector(".bar-fill:not(.absorb)").style.width) || 0) / 100);
  // The strips from top to bottom: height on the box, how far they stand out, half their width, slant.
  const STRIPS = [[-0.01, 1.075, 13, -4], [0.17, 1.05, 15, 5], [0.38, 1.03, 14, -3], [0.6, 1.025, 14, 4], [0.82, 1.03, 14, -4], [1.03, 0.80, 10, 3], [1.1, 0.46, 7, -2], [1.16, 0.24, 5, 1]];
  const STEPS = 60;
  // They grow in from below, wander a little, and rise off the box when it ends.
  function strips(c, u, w, h, grown, loose, inFront, t) {
    const data = [], far = 1 + 0.09 * out(loose);
    STRIPS.forEach(([at, reach, half, slant], k) => {
      const here = ease(seg(grown, 0.62 * (1 - clamp(at, 0, 1.16) / 1.16), 0.62 * (1 - clamp(at, 0, 1.16) / 1.16) + 0.38));
      if (here <= 0.01) return;
      const rx = ((w * reach) / 2 + (at < 1 ? 7 : 0)) * (0.55 + 0.45 * here) * far, ry = (7 + 6 * reach) * far, y0 = at * h + (at > 0 && at < 1 ? 11 * Math.sin(t * 0.55 + k * 2.1) : 0) - 40 * loose * (1.5 - at) + (1 - here) * 26, wide = half * here * (1 + 0.5 * loose);
      const row = [];
      for (let i = 0; i <= STEPS; i++) {
        const s = i / STEPS, a = s * Math.PI * 2, depth = Math.sin(a), x = w / 2 + rx * Math.cos(a), y = y0 + ry * depth + slant * Math.cos(a), hw = wide * (1 + 0.14 * depth);
        row.push([s, x, y, hw, depth]);
      }
      // Two strips of triangles, one in front and one behind, so that each can be drawn in its turn.
      for (let i = inFront ? 0 : STEPS / 2; i < (inFront ? STEPS / 2 : STEPS); i++) {
        const v = ([s, x, y, hw, depth], e) => [c.x + x * u, c.y + (y + hw * e) * u, s, e, x, y + hw * e, inFront ? Math.max(0.001, depth) : Math.min(-0.001, depth), k + Math.min(0.99, hw / 100)];
        const p = row[i], q = row[i + 1];
        data.push(...v(p, -1), ...v(p, 1), ...v(q, -1), ...v(p, 1), ...v(q, 1), ...v(q, -1));
      }
    });
    return new Float32Array(data);
  }

  function get(card) {
    let one = boxes.get(card);
    if (!one) boxes.set(card, (one = { card, caught: false, blow: 9 }));
    return one;
  }
  function rise(card) {
    const one = get(card);
    stage.keep("cyclone " + card.id, card, late => start(one, late), false, true);
  }
  function wear({ card, now }) {
    const one = get(card), first = !one.caught;
    one.caught = true;
    if (first && now) one.settled = true;
    stage.keep("cyclone " + card.id, card, late => start(one, late), now, true);
  }
  function start(one, late) {
    const { card } = one, bars = [...card.querySelectorAll(".bar-container")], [hpBar] = bars, wait = late || one.settled;
    let bits = null, turn = Math.random(), held = wait && one.caught ? 9 : 0, loose = null, gust = 0, pale = wait && one.caught ? 1 : 0, sway = Math.random() * 6, flow = 1;
    const leaves = Array.from({ length: 15 }, (_, i) => ({ a: Math.random(), y: -0.05 + 1.15 * Math.random(), v: 0.75 + 0.7 * Math.random(), far: 1 + 0.12 * Math.random(), size: 3.4 + 4.6 * Math.random(), spin: Math.random(), flip: 0.6 + Math.random(),
      color: [[0.45, 0.72, 0.22], [0.62, 0.7, 0.2], [0.3, 0.55, 0.24], [0.66, 0.5, 0.22]][i % 4] }));
    bars.forEach(stage.lift);
    const act = stage.add({
      cards: [card], on: card, secs: Infinity, z: 3, margin: 62, both: true,
      over() { bars.forEach(stage.drop); stage.tilt(card, null); if (one.act === this) one.act = null; },
      paint(s, t, dt) {
        const c = s.shell(card), u = s.unit(hpBar), w = c.w / u, h = c.h / u, over = s.turned(card), back1 = ease(over);
        // On the back all of the text stays clear.
        const clear = s.clear(card, c, u);
        if (over) [9, 9, w - 9, h - 9].forEach((v, i) => { for (const k of [0, 4, 8]) clear[k + i] = mix(clear[k + i], v, back1); });
        bits ||= stage.swarm(u);
        const grown = wait ? 1 : seg(t, 0, RISE + 0.25);
        gust *= Math.exp(-dt * 2.6); one.blow += dt;
        turn = (turn + dt * (0.62 + 0.75 * gust + 0.9 * Math.exp(-held * 1.5) * (held > 0 ? 1 : 0))) % 1000;
        if (one.caught && loose === null) held += dt;
        flow = mix(flow, s.pointed(card) ? 0 : 1, 1 - Math.exp(-dt * (s.pointed(card) ? 16 : 2.2)));
        sway += dt * flow;
        if (loose !== null) loose += dt;
        const gone = loose === null ? 0 : seg(loose, 0, LOOSE), on = loose === null ? 1 : 1 - ease(seg(gone, 0, 0.85));
        // The box: up with a swing, then a slow sway, and down with a small bounce.
        const up = ease(seg(held, 0, 0.75)), swing = held > 0 && held < 5 ? Math.exp(-held * 1.35) * seg(held, 0, 0.18) * flow : 0, w1 = sway, k = Math.min(1, 300 / w) * 0.5 + 0.5;
        let pose = {
          x: up * 3.2 * Math.sin(w1 * 1.23), y: -up * (8 + 2.6 * Math.sin(w1 * 1.9)) - 5 * swing * Math.sin(held * 6),
          rx: up * 2.2 * Math.sin(w1 * 0.9 + 1), ry: up * 5 * Math.sin(w1 * 1.23 + 1.4) + 13 * swing * Math.sin(held * 7.5), rz: k * (up * 1.15 * Math.sin(w1 * 1.55) + 2.4 * swing * Math.sin(held * 8.5) + 0.7 * gust * flow * Math.sin(t * 21)),
        };
        if (loose !== null) {
          const l = loose, fall = l < 0.24 ? 1 - Math.pow(l / 0.24, 2) : 0, hop = l >= 0.24 ? -3.4 * Math.sin(Math.PI * seg(l, 0.24, 0.46)) - 1.1 * Math.sin(Math.PI * seg(l, 0.46, 0.6)) : 0, rest = 1 - ease(seg(l, 0, 0.3));
          pose = { x: pose.x * rest, y: one.high * fall + hop, rx: pose.rx * rest, ry: pose.ry * rest, rz: pose.rz * rest };
          if (l > 0.24 && !one.landed) {
            one.landed = true;
            for (let i = 0; i < 9; i++) bits.toss(2, [c.x + (c.w * (i + 0.5)) / 9, c.y + c.h], { speed: 44, color: [0.42, 0.4, 0.32], kind: 3, life: 0.7, spread: 14, size: 1.2, aim: i < 4 ? Math.PI : 0, wide: 1.2 });
          }
        } else one.high = pose.y;
        stage.tilt(card, { ...pose, turn: over });
        const strip = s.program("cy-wind", WIND_V, WIND, ["a", "b"]), look = { uS: [w, h], uClear: clear, uTurn: turn, uOn: on, uGust: gust, uBlow: one.blow < 0.7 ? one.blow / 0.7 : -1, uSlim: Math.abs(Math.cos(over * Math.PI)), uBack: back1 };
        const lifted = (up * (loose === null ? 1 : 1 - seg(loose, 0, 0.24)));
        if (lifted > 0.02) s.draw(s.program("cy-shadow", FLAT, SHADOW), { uR: [w * 0.46, 11], uOn: 0.55 * lifted }, new Float32Array([[-1, -1], [-1, 1], [1, -1], [1, 1]].flatMap(([a, b]) => [c.x + (w / 2 + a * w * 0.46) * u, c.y + (h + 13 + b * 11) * u, a * w * 0.46, b * 11])), 4);
        const back = strips(c, u, w, h, grown, gone, false, t);
        if (back.length) s.draw(strip, look, back, back.length / 8, "triangles");
        // The bars.
        pale = loose === null ? (one.caught ? Math.min(1, pale + dt / 0.6) : pale) : Math.max(0, pale - dt / 0.45);
        if (pale > 0.01 && over < 0.5) s.front(() => { for (const bar of bars) {
          const b = s.box(bar), W = b.w / u, lay = bar.querySelector(".absorb"), left = (parseFloat(lay?.style.left) || 0) / 100, size = (parseFloat(lay?.style.width) || 0) / 100;
          s.draw(s.program("cy-pale", FLAT, PALE), { uW: W, uX: share(bar) * W, uOn: pale >= 1 ? 3 : pale * 1.6, uTurn: turn, uShield: size > 0 ? [left * W, (left + size) * W] : [-9, -9] }, s.plate(b, u, 0, 0, W, 18), 4);
        } });
        // Leaves that it brought along.
        const specks = [], front = strips(c, u, w, h, grown, gone, true, t);
        for (const leaf of leaves) {
          leaf.a = (leaf.a + dt * leaf.v * (0.62 + 0.9 * gust)) % 1; leaf.spin = (leaf.spin + dt * leaf.flip) % 1;
          const a = leaf.a * Math.PI * 2, deep = Math.sin(a), rx = ((w * 1.05) / 2 + 9) * leaf.far * (1 + 0.12 * out(gone)), x = w / 2 + rx * Math.cos(a), y = leaf.y * h + 11 * deep + 26 * gone * gone, inside = x > 0 && x < w && y > 0 && y < h;
          if (deep < 0 && inside) continue;
          const near = inside ? (0.62 - 0.3 * back1) * ease(Math.min(...[0, 4, 8].map(i => Math.hypot(Math.max(clear[i] - x, x - clear[i + 2], 0), Math.max(clear[i + 1] - y, y - clear[i + 3], 0)))) / 9) : 1;
          specks.push(c.x + x * u, c.y + y * u, leaf.size * (1 + 0.25 * deep) * 1.9 * u, 2 + leaf.spin * 0.99, ...leaf.color, near * on * grown * (deep < 0 ? 0.6 : 1));
        }
        if (front.length) s.draw(strip, look, front, front.length / 8, "triangles");
        s.specks(specks);
        // Dust at its foot.
        if (loose === null && Math.random() < dt * 9 * grown) bits.toss(1, [c.x + c.w * (0.36 + 0.28 * Math.random()), c.y + c.h + 15 * u], { speed: 30, color: [0.42, 0.48, 0.38], kind: 3, life: 0.8, lift: 8 });
        bits.fly(dt);
        if (loose !== null && loose > LOOSE && !bits.busy) return this.stop();
      },
    });
    if (!act) { bars.forEach(stage.drop); return null; }
    one.act = act;
    one.strike = () => {
      if (loose !== null) return;
      gust = 1; one.blow = 0;
      const c = stage.tools.shell(card);
      bits?.toss(14, [c.x + c.w, c.y + c.h * 0.45], { speed: 200, color: [0.8, 1, 0.85], life: 0.5, aim: Math.PI * 1.2, wide: 1.6 });
    };
    one.release = () => { if (loose === null) { loose = 0; one.act = null; one.landed = false; } };
    return act;
  }
  function bare(card, now) {
    const one = boxes.get(card);
    if (!one) return;
    boxes.delete(card);
    const act = stage.free("cyclone " + card.id);
    if (now) act?.stop(); else if (act) one.release();
  }

  stage.warm(["cy-wind", WIND_V, WIND, ["a", "b"]], ["cy-pale", FLAT, PALE], ["cy-shadow", FLAT, SHADOW]);
  window.cyclone = {
    rise, wear, bare,
    hit(card) { const one = boxes.get(card); if (one?.act) one.strike(); return Boolean(one); },
    worn: card => boxes.has(card),
  };
})();
