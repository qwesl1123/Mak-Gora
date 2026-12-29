// Apocalypse: the plagues swell on the enemy's health, burst one after the other, and what comes out of them runs
// into the Death Knight's Runic Power.
//
//   apocalypse.rise({ bar, card, power, powerCard, max, hits: [{ source, from, to }] })
//
// starts it when the spell is cast. bar is the enemy's HP bar, power the Death Knight's Runic Power bar. hits holds the
// HP before and after each hit of the cast: first the spell itself, then the plagues that are there. Each plague
// sits on exactly the piece of health that it will take. A plague that is missing is simply not there.
// The answer has
//   burst(i)      hit i lands now
//   pour(i, does) calls does when the Runic Power of hit i arrives in the bar
// It is null when nothing can be drawn, and then the page's usual effects play.
(() => {
  const { fxStage: stage, barFx } = window;
  if (!stage || !barFx) return;
  const { FLAT, HEAD, clamp, seg, ease, out, inn, mix } = stage.tools;
  const RUNE = [0.02, 0.8, 1];
  // kind: the shape of the sore. color: of what comes out of it.
  const PLAGUES = {
    frost_fever: { kind: 0, color: [0.6, 0.9, 1] },
    blood_plague: { kind: 1, color: [0.86, 0.04, 0.08] },
    virulent_plague: { kind: 2, color: [0.56, 0.86, 0.1] },
  };
  const SHADOW = [0.46, 0.3, 0.95], FLIGHT = 0.36; // seconds from the burst to the Runic Power bar

  // ---- the sores ---------------------------------------------------------------------------
  const SORE = HEAD + `
uniform float uKind, uSwell, uBurst, uSeed, uHot; uniform vec2 uR;
void main(){
  vec2 r = uR*max(uSwell, .001)*(1.0 + .05*sin(uT*8.0 + uSeed*7.0)*uSwell + .55*uBurst), p = P;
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
    float z = sqrt(max(0.0, 1.0 - d*d)), beat = .5 + .5*sin(uT*11.0 + uSeed);
    vec3 N = normalize(vec3(q*(.9 + .5*d), z + .12)); float lit = sat(dot(N, L));
    float v = tex(p*.0125 + vec2(uSeed, n*.24)).r, vein = pow(1.0 - abs(v - .5)*2.0, 9.0);
    a = ramp(1.0, .91, d);
    c = mix(vec3(.050,.0,.010), vec3(.44,.012,.028), lit*1.15);
    c *= mix(1.0, .30, ramp(.70, .96, d));
    c += vec3(1.0,.12,.06)*vein*(.42 + .75*beat*uSwell)*z;
    c += vec3(1.0,.20,.12)*bell((d - .965)*22.0)*.70;                                  // light through the thin edge
    c += vec3(1.0,.86,.82)*(pow(lit, 34.0)*1.05 + pow(lit, 8.0)*.14);
    glow = exp(-max(0.0, d - 1.0)*3.0)*.8;
  } else {
    // Virulent Plague: a heap of blisters, sickly and full
    tint = vec3(.56,.92,.10);
    float best = 0.0, sum = 0.0; vec3 N = vec3(0.0,0.0,1.0);
    for (int i = 0; i < 6; i++) {
      float k = float(i), h = fract(sin(k*12.9898 + uSeed*4.1)*43758.5453), g = fract(h*57.31), s = .36 + .28*fract(h*91.7);
      vec2 m = vec2((k - 2.5)*.30 + (h - .5)*.22, (g - .5)*1.05), q = (p/r - m)/(s*(1.0 + .09*sin(uT*7.0 + k*2.1)));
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
  vec4 halo = light(tint*glow*(.30*uSwell + .55*uHot)*(1.0 - uBurst));
  vec4 under = lay(vec4(0.0, 0.0, 0.0, .60*glow*glow*uSwell*(1.0 - uBurst)), halo);     // its shadow on the bar, and its light
  gl_FragColor = lay(under*(1.0 - ramp(.75, 1.0, length(P/(uR*2.3)))), vec4(c, 1.0)*a*hold);
}`;
  // Black veins that creep through the health while the sores swell.
  const VEINS = HEAD + `
uniform float uW, uFrom, uTo, uGrow, uOn;
void main(){
  if (P.x < 0.0 || P.x > uTo || P.y < 0.0 || P.y > 18.0) discard;
  float far = max(0.0, uFrom - P.x), reach = ramp(uGrow*uW, uGrow*uW*.45, far);
  float n = tex(vec2(P.x*.0075, P.y*.017 + .3)).r, m = tex(vec2(P.x*.016 + n*.22, P.y*.030)).r;
  float vein = pow(1.0 - abs(m - .5)*2.0, 10.0) + .6*pow(1.0 - abs(n - .5)*2.0, 14.0), a = sat(vein*1.25)*reach*uOn;
  vec3 c = mix(vec3(.030,.040,.004), vec3(.36,.46,.05), pow(sat(vein - .75)*2.2, 2.0)*(.5 + .5*sin(uT*8.0 - far*.12)));
  float sick = reach*uOn*.26;
  gl_FragColor = lay(vec4(vec3(.05,.065,.01)*sick, sick), vec4(c, 1.0)*a*.88);
}`;
  // What runs out: thick at first, in the color of its plague, and cold blue light by the time it arrives.
  const STREAM = HEAD + `
uniform float uL, uHead, uTail, uWide, uPhase; uniform vec3 uC, uRune;
void main(){
  float s = P.x, v = P.y, on = ramp(uHead + 1.0, uHead - 24.0, s)*ramp(uTail - 6.0, uTail + 30.0, s);
  if (on <= 0.0) discard;
  float ends = (1.0 - exp(-s/13.0))*(1.0 - exp(-max(0.0, uL - s)/22.0)), wave = s*.050 - uT*6.4 + uPhase;
  float c = sin(wave)*6.6*ends + (tex(vec2(s*.007 - uT*.6, uPhase)).r - .5)*8.0*ends;
  float slow = tex(vec2(s*.0082 - uT*1.05, uPhase*.7)).r, w = uWide*(.55 + .95*slow)*(.35 + .65*on), d = (v - c)/max(w, .3), body = ramp(1.0, .80, abs(d));
  float flow = tex(vec2(s*.0088 - uT*1.35, d*.080 + uPhase)).r*.6 + tex(vec2(s*.021 - uT*2.2, d*.12 + uPhase)).g*.4;
  float k = ramp(.36, .80, s/uL + (flow - .5)*.24), z = sqrt(max(0.0, 1.0 - d*d));
  float lit = sat(dot(normalize(vec3((flow - .5)*1.0, d + (flow - .5)*.8, z + .1)), normalize(vec3(-.3,-.62,.70))));
  vec3 foul = mix(uC*.10, uC, sat(lit*.95 + (flow - .5)*.8)) + mix(uC, vec3(1.0), .75)*pow(lit, 24.0)*.8;
  float spark = pow(.5 + .5*sin(s*.30 - uT*17.0 + uPhase*3.0), 12.0);
  vec3 cold = mix(vec3(.0,.10,.24), uRune, sat(.20 + z*.62 + (flow - .5)*.8)) + vec3(.80,.98,1.0)*(exp(-d*d*8.0)*.55 + spark*exp(-d*d*5.0)*.55);
  vec3 col = mix(foul, cold, k) + mix(uC, uRune, .5)*bell((k - .5)*3.4)*.55;
  col *= mix(.58, 1.0, ramp(-.8, .6, cos(wave)));
  float spill = exp(-max(0.0, abs(v - c) - w*.5)/5.4)*on;
  gl_FragColor = lay(light(mix(uC*.55, uRune, k)*spill*.40), vec4(col, 1.0)*body*ramp(0.0, .30, on));
}`;
  // The Runic Power bar: what has just come in glows in the color it came in, then the runes light up in a wave.
  const POWER = HEAD + `
uniform float uW, uX, uX0, uFresh, uWave, uRunes; uniform vec3 uC, uRune;
float stroke(vec2 p, vec2 a, vec2 b){ vec2 d = b - a; float t = sat(dot(p - a, d)/dot(d, d)); return length(p - a - d*t); }
void main(){
  vec2 p = P; bool inside = p.x > 0.0 && p.x < uX && p.y > 0.0 && p.y < 18.0; vec4 c = vec4(0.0);
  float n = tex(vec2(p.x*.013 - uT*1.1, p.y*.05)).g;
  if (inside) {
    float at = ramp(uX0 - 5.0, uX0 + 3.0, p.x), edge = exp(-(uX - p.x)/5.0);
    c = light(mix(uRune, mix(uC, vec3(1.0), .25), .6*at)*(at*(.45 + .75*n) + edge*1.2)*uFresh);
    // runes, one after the other
    float k = floor(p.x/11.0), h = fract(sin(k*78.233 + 3.7)*43758.5453), g = fract(h*41.7), hot = bell((k*11.0 + 5.5 - uWave)/17.0);
    vec2 q = vec2(mod(p.x, 11.0) - 5.5, p.y - 9.0);
    float d = stroke(q, vec2(0.0,-5.2), vec2(0.0,5.2)), side = h > .5 ? 1.0 : -1.0;
    d = min(d, stroke(q, vec2(0.0, -5.2 + 4.0*g), vec2(3.3*side, -1.6 + 4.0*g)));
    d = min(d, g > .4 ? stroke(q, vec2(0.0, 1.2), vec2(3.3*side, -1.6 + 4.0*g)) : stroke(q, vec2(0.0, .4), vec2(-3.3*side, 3.8)));
    c = lay(c, light((vec3(.86,.99,1.0)*exp(-d*d*2.2)*1.25 + uRune*exp(-d*.85)*.70)*hot*uRunes));
  }
  vec2 off = max(vec2(-p.x, -p.y), max(vec2(p.x - uW, p.y - 18.0), 0.0)); float out1 = length(off);
  float wave = bell((p.x - uWave)/34.0)*uRunes + uFresh*.55*bell((p.x - uX)/22.0);
  if (out1 > 0.0) c = lay(c, light(uRune*exp(-out1/3.6)*wave*.85));
  gl_FragColor = c;
}`;

  const share = bar => clamp((parseFloat(bar.querySelector(".bar-fill:not(.absorb)").style.width) || 0) / 100);

  function rise({ bar, card, power, powerCard, max, hits }) {
    let bits = null, goal = share(power), finale = null, sick = 0;
    // Drawn from back to front in the order in which they burst, so the next one lies on top.
    const list = hits.map((hit, i) => {
      const plague = PLAGUES[hit.source], seed = 1.7 + i * 2.31;
      return { ...hit, plague, seed, color: plague ? plague.color : SHADOW, at: null, landed: false, does: null, size: clamp(((hit.from - hit.to) / max) * 4.2, 0.18, 1) };
    });
    const sores = list.filter(hit => hit.plague), last = list.at(-1);
    let fresh = { t: 9, color: SHADOW, from: goal };
    stage.lift(bar); stage.lift(power);
    const land = hit => { if (!hit.landed) { hit.landed = true; hit.does?.(); } };
    const act = stage.add({
      cards: [card, powerCard], secs: 14, z: 1,
      over() { list.forEach(hit => { if (hit.at !== null) land(hit); }); stage.drop(bar); stage.drop(power); },
      paint(s, t, dt) {
        if (!s.seen(bar) || !s.seen(power)) return act.stop();
        const b = s.box(bar), o = s.box(power), u = s.unit(bar), W = b.w / u, V = o.w / u; bits ||= stage.swarm(u);
        const x = hp => clamp(hp / max) * W;
        goal += (share(power) - goal) * (1 - Math.exp(-dt * 9));
        fresh.t += dt;
        const waiting = sores.filter(hit => hit.at === null).length;

        // The sickness spreads through the bar, and leaves with the last burst.
        if (sores.length) {
          sick = mix(sick, waiting ? 1 : 0, 1 - Math.exp(-dt * (waiting ? 5 : 9)));
          s.draw(s.program("ap-veins", FLAT, VEINS), { uW: W, uFrom: x(sores.at(-1).to), uTo: share(bar) * W, uGrow: 0.12 + 0.95 * ease(seg(t, 0.05, 1.7)), uOn: sick }, s.plate(b, u, 0, 0, W, 18), 4);
          s.rim(card, [b.x + x(sores[0].to) * u, b.y], u, { head: out(seg(t, 0.1, 1.5)), glow: 0.5 * sick, far: 0.25, tint: [0.42, 0.6, 0.06] });
        }
        // The streams lie under the sores that they come from.
        list.forEach((hit, i) => {
          if (hit.at === null) return;
          const h = (hit.at += dt);
          if (h >= FLIGHT && !hit.landed) {
            fresh = { t: 0, color: hit.color, from: share(power) };
            land(hit);
            bits.toss(Math.round(5 + 9 * hit.size), [o.x + o.w * clamp(goal, 0.02, 0.98), o.y + o.h / 2], { speed: 90, color: [0.35, 0.9, 1], kind: 0, life: 0.45, lift: 30 });
            if (hit === last) finale = 0;
          }
          const stay = 0.36 + 0.34 * hit.size + (hit === last ? 0.1 : 0);
          if (h > FLIGHT + stay + 0.4) return;
          const from = b.x + (hit.plague ? (x(hit.from) + x(hit.to)) / 2 : x(hit.to)) * u;
          const path = s.route(b, clamp(from, b.x + 4 * u, b.x + b.w - 4 * u), o, o.x + o.w * clamp(goal, 0.02, 0.98), u, p => (5 * Math.sin(p * 7 - t * 7 + i * 1.9) + 2.4 * Math.sin(p * 14 - t * 12)) * u, true);
          const { data, count, length } = s.ribbon(path, 30, s.thick(b, o, u));
          s.draw(s.program("ap-stream", FLAT, STREAM), {
            uL: length, uHead: out(seg(h, 0, FLIGHT)) * (length + 26), uTail: inn(seg(h, stay, FLIGHT + stay + 0.36)) * (length + 46) - 34,
            uWide: 2.6 + 4.6 * hit.size, uPhase: i * 1.571 + 0.4, uC: hit.color, uRune: RUNE,
          }, data, count);
        });
        // The sores, the last to burst at the back.
        for (const hit of [...sores].reverse()) {
          const h = hit.at, i = sores.indexOf(hit), wide = Math.max((x(hit.from) - x(hit.to)) / 2 + 2.5, 8), x0 = clamp((x(hit.from) + x(hit.to)) / 2, 5, W - 5);
          if (h !== null && h > 0.34) continue;
          const q = seg(t, 0.06 + i * 0.13, 0.62 + i * 0.13), spring = q <= 0 ? 0 : 1 - Math.exp(-5.2 * q) * Math.cos(q * 9.5), tense = ease(seg(t, 0.7, 2.1));
          const swell = clamp(spring, 0, 1.3) * (0.86 + 0.26 * tense) + (h === null ? 0.035 * tense * Math.sin(t * 46 + i * 2) : 0);
          const R = [wide * 1.1, 11.8 + Math.min(4.5, wide * 0.24)], reach = [R[0] * 2.4, R[1] * 2.4];
          const centre = [b.x + x0 * u, b.y + 9 * u], plate = new Float32Array([[-1, -1], [-1, 1], [1, -1], [1, 1]].flatMap(([m, n]) => [centre[0] + m * reach[0] * u, centre[1] + n * reach[1] * u, m * reach[0], n * reach[1]]));
          s.draw(s.program("ap-sore", FLAT, SORE), {
            uKind: hit.plague.kind, uSwell: swell, uBurst: h === null ? 0 : seg(h, 0.02, 0.32), uHot: h === null ? 0 : 1.2 * Math.exp(-h * 16), uSeed: hit.seed, uR: R,
          }, plate, 4);
        }
        // The Runic Power.
        const glow = Math.exp(-fresh.t * 4.6);
        if (finale !== null) finale += dt;
        const f = finale ?? -1;
        if (glow > 0.02 || f >= 0) s.draw(s.program("ap-power", FLAT, POWER), {
          uW: V, uX: goal * V, uX0: fresh.from * V, uFresh: glow, uWave: mix(-30, goal * V + 40, seg(f, 0.12, 0.72)), uRunes: f < 0 ? 0 : seg(f, 0.08, 0.16) * (1 - seg(f, 0.68, 0.86)), uC: fresh.color, uRune: RUNE,
        }, s.plate(o, u, -14, -14, V + 14, 32), 4);
        if (f >= 0) s.rim(powerCard, [o.x + o.w * goal, o.y + o.h], u, { head: out(seg(f, 0, 0.62)), glow: 1.05 * (1 - ease(seg(f, 0.5, 1.15))), far: 0.4, tint: [0.02, 0.62, 0.9] });
        bits.fly(dt);
        if (f > 1.2 && !bits.busy) act.stop();
      },
    });
    if (!act) { stage.drop(bar); stage.drop(power); return null; }
    const spill = (hit, s) => {
      const b = s.box(bar), u = s.unit(bar), W = b.w / u, at = [b.x + (clamp((hit.from + hit.to) / 2 / max) * W) * u, b.y + b.h / 2], n = 0.6 + 0.9 * hit.size, spread = Math.max(8, ((hit.from - hit.to) / max) * W);
      if (!hit.plague) return;
      if (hit.plague.kind === 0) {
        bits.toss(Math.round(18 * n), at, { speed: 210, color: [0.62, 0.9, 1], kind: 2, life: 0.55, lift: 50, spread, size: 1.35 });
        bits.toss(Math.round(8 * n), at, { speed: 120, color: [0.8, 0.96, 1], life: 0.4, spread });
        bits.toss(4, at, { speed: 40, color: [0.45, 0.62, 0.75], kind: 3, life: 0.7, spread });
      } else if (hit.plague.kind === 1) {
        bits.toss(Math.round(22 * n), at, { speed: 190, color: [0.78, 0.03, 0.06], kind: 1, life: 0.62, lift: 70, spread, size: 1.25 });
        bits.toss(4, at, { speed: 46, color: [0.36, 0.02, 0.04], kind: 3, life: 0.7, spread, size: 1.2 });
      } else {
        bits.toss(Math.round(13 * n), at, { speed: 150, color: [0.62, 0.86, 0.12], kind: 1, life: 0.55, lift: 56, spread });
        bits.toss(9, at, { speed: 52, color: [0.36, 0.52, 0.07], kind: 3, life: 0.95, spread: spread + 8, size: 1.5, lift: 12 });
        bits.toss(8, at, { speed: 60, color: [0.7, 1, 0.2], life: 0.8, lift: 24, fall: -40, spread });
      }
    };
    return {
      burst(i) { const hit = list[i]; if (!act.alive || !hit || hit.at !== null) return; hit.at = 0; if (bits) spill(hit, stage.tools); },
      pour(i, does) { const hit = list[i]; if (!act.alive || !hit || hit.landed) return void does(); hit.does = does; },
      stop: act.stop,
    };
  }
  // The sores cover the health that goes, so the bar gives way under them, with a jolt.
  barFx.add("plagueburst", {
    secs: 0.6, edge: (t, e) => (t < 0.03 ? e.x0 : e.x1), draw() {},
    move(t, e) {
      const k = Math.exp(-9 * t) * (0.45 + 0.55 * e.pow);
      return { x: 4.2 * k * Math.sin(t * 60), y: -2.2 * k * Math.cos(t * 44), number: 1 + 0.26 * k * Math.min(1, t * 30) };
    },
  });
  if (window.barEffects) barEffects.damage.burst = ["plagueburst", "plagueburst"];
  stage.warm(["ap-sore", FLAT, SORE], ["ap-veins", FLAT, VEINS], ["ap-stream", FLAT, STREAM], ["ap-power", FLAT, POWER]);
  window.apocalypse = { rise };
})();
