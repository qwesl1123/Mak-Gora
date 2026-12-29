// Wildfire Bomb: the frame of the enemy's box is the fuse. The bomb goes off on it and the edges go on burning.
//
//   wildfire.fuse(card)            a spark runs along the frame, both ways round
//   wildfire.blast(card)           the bomb goes off
//   wildfire.wear({ card, now })   the edges burn, for as long as Wildfire Burn is on the champion: high right after the
//                                  bomb, then low (LOW is how low)
//   wildfire.flare(card)           Wildfire Burn does its damage: the flames leap up once
//   wildfire.bare(card, now)       the fire dies down, the edges glow a while and cool. now ends it at once
//
// The flames stay at the edges, above and beside the box, and keep clear of the bars and the status word. They are not
// even: along the frame there is more to burn here and less there, and the fire creeps from place to place.
// The fire burns on while the card is turned over, and on its back too. BACK = false keeps it off the back: then it
// goes and comes in the moment in which the card stands edge-on.
(() => {
  const { fxStage: stage } = window;
  if (!stage) return;
  const { FLAT, HEAD, CLEAR, clamp, seg, ease, out, inn, mix } = stage.tools;
  const FUSE = 0.62, BLAST = 1.1, DIE = 0.7, COOL = 1.9, LOW = 0.46, BACK = true;

  const HOT = `
// from a dull red to white
vec3 heat(float x){ return vec3(1.55*ramp(.0, .42, x), 1.18*ramp(.20, .86, x), .95*ramp(.62, 1.25, x)) ; }`;
  // How much there is to burn at a place on the frame, 0 to about 1. l: the way round the frame in units, from the left
  // corner at the top. kindling() below is the same for the embers.
  const FUEL = `
uniform float uSeed;
float fuel(float l){
  float a = tex(vec2(l*.00335 + uSeed, uSeed*3.1 + uT*.0135)).r, b = tex(vec2(l*.0113 + uSeed*2.3, .37 + uT*.041)).r;
  return ramp(.335, .66, a*.72 + b*.28);
}`;
  // The burning edges. Flames climb, so the ones at the top stand free, the ones at the sides lick along the frame
  // and the ones at the bottom stay low.
  const FLAMES = HEAD + CLEAR + HOT + FUEL + `
uniform vec2 uS; uniform vec4 uKnob; uniform float uFire, uChar, uLeap, uFrom, uRoom, uBack;
float tongue(vec2 p, float seed){
  vec2 q = vec2(p.x*.0105 + seed, p.y*.0064 + uT*.60);
  float w = tex(q*vec2(.8, .9) + vec2(.0, uT*.21)).r, a = tex(q + vec2((w - .5)*.18, 0.0)).r, b = tex(vec2(p.x*.0235 + (w - .5)*.22 + seed, p.y*.0125 + uT*1.12)).g;
  return a*.72 + b*.28;
}
void main(){
  vec2 p = P; float L = uS.x, H = uS.y, big = min(1.0, H/230.0*.35 + .65);
  float lean = (tex(vec2(uT*.09, .4)).r - .5)*16.0, low1 = sat(1.0 - uFire*(1.0 + 1.1*uLeap)), blaze = uFire*(1.0 + 1.1*uLeap), n = tongue(p, .0), cols = tex(vec2(p.x*.0062 + .11, uT*.13)).r;
  float left = p.x, right = L - p.x, top = p.y, low = H - p.y;
  // The blast lights all of it. After that each place burns as long and as high as it has something to burn.
  float all1 = .55*ramp(.75, 1.2, uFire) + .28*uLeap, Ft = max(fuel(clamp(p.x, 0.0, L)), all1), Fs = max(fuel(left < right ? 2.0*(L + H) - clamp(p.y, 0.0, H) : L + clamp(p.y, 0.0, H)), all1), Fl = max(fuel(L + H + clamp(right, 0.0, L)), all1*.8);
  // height above the top edge, tapered at the corners
  float within = ramp(-7.0, 9.0, left)*ramp(-7.0, 9.0, right);
  float tall = min((17.0 + 30.0*cols)*big*blaze*(.30 + 1.75*Ft*Ft), uRoom*(.8 + .55*cols)), up = -top/max(tall, 1.0), f1 = (1.0 - max(up, 0.0))*within*ramp(6.5, -1.0, top)*step(-1.0, 1.0 - up);
  // along the sides: thin inside the frame, wider outside, always climbing
  float s = min(left, right), out1 = max(-s, 0.0), in1 = max(s, 0.0), along = ramp(H + 5.0, H - 14.0, p.y)*ramp(-46.0*big, -4.0, p.y);
  float m = tongue(vec2(s*1.4 + (left < right ? 0.0 : 90.0), p.y*.85), .37), wide = (5.0 + 9.0*tex(vec2(p.y*.0075 + uT*.42, left < right ? .2 : .7)).r)*uFire*(1.0 + .25*uLeap)*min(1.0, L/330.0*.5 + .5)*(.35 + 1.25*Fs);
  float f2 = (1.0 - out1/max(wide*1.6, .1) - in1/max(wide*.42, .1))*along;
  // the bottom edge
  float under = (7.0 + 9.0*tex(vec2(p.x*.0105 + .5, uT*.17)).r)*big*blaze*(.35 + 1.4*Fl), f3 = (1.0 - max(low, 0.0)/max(under, .1))*within*ramp(-6.0, .5, low)*step(-1.0, low + 7.0);
  float k1 = sat(f1*1.08 + (n - .5)*2.2 - .24 - .10*low1 - .62*(1.0 - Ft)*(1.0 - Ft))*step(.001, f1), k2 = sat(f2*.92 + (m - .5)*2.7 - .26 - .16*low1 - .85*(1.0 - Fs)*(1.0 - Fs))*step(.001, f2), k3 = sat(f3*.92 + (tongue(p*vec2(1.2, 1.5), .71) - .5)*2.2 - .24 - .12*low1 - .80*(1.0 - Fl)*(1.0 - Fl))*step(.001, f3);
  float knob = ramp(-1.0, 7.0, off(p, uKnob)), clear = open(p, 9.0), inside = step(0.0, min(s, min(top, low)));
  k3 *= mix(.35, 1.0, clear); k2 *= mix(mix(.25, 1.0, clear), 1.0, 1.0 - inside);
  k3 *= 1.0 - uBack*inside*(1.0 - clear); k2 *= mix(.25, 1.0, mix(knob, 1.0, 1.0 - inside));
  float k = max(k1, max(k2, k3))*ramp(.0, .25, uFire);
  // what the fire leaves: a black, eaten edge with glowing seams
  float d = min(s, min(top, low)), here = top <= d ? Ft : low <= d ? Fl : Fs, bite = (6.5 + 13.0*tex(p*.0085 + .3).r + 4.0*tex(p*.03).g)*(.55 + .62*here)*(1.0 - .35*uBack), black = ramp(bite, bite*.25, d)*inside, glowline = bell((d - bite*.82)/1.25)*inside;
  float seam = pow(1.0 - abs(tex(p*.016 + .6).g - .5)*2.0, 8.0), breath = .65 + .35*sin(uT*2.3 + p.x*.05 + p.y*.07);
  black *= mix(mix(.35, .0, uBack), 1.0, clear)*mix(.2, 1.0, knob); glowline *= mix(mix(.3, .0, uBack), 1.0, clear)*mix(.35, 1.0, knob)*(.25 + .95*here);
  vec4 c = vec4(vec3(.022,.012,.008), 1.0)*black*.80*uChar;
  c = lay(c, light(heat(.62)*(glowline*.85 + seam*black*.75)*breath*uFrom));
  // the flame itself, with the light that it throws on the box
  vec3 fire = heat(k*1.12*(.86 + .28*tex(p*vec2(.021, .012) + vec2(0.0, uT*.9)).g)); float a = sat(k*2.3);
  c = lay(c, vec4(fire*a, a*.96));
  float shine = (exp(-max(d, 0.0)/24.0)*inside*.30 + exp(-max(-d, 0.0)/9.0)*(1.0 - inside)*.34)*blaze*(.8 + .4*cols)*mix(.4, 1.0, clear)*(.35 + .95*here);
  c = lay(light(vec3(1.0,.34,.05)*shine), c);
  gl_FragColor = c;
}`;
  // The fuse: a spark with a glowing tail. P.x runs along the frame.
  const CORD = HEAD + HOT + `
uniform float uL, uHead, uGlow;
void main(){
  float far = min(P.x, uL - P.x), behind = uHead - far; if (far > uHead + 14.0) discard;
  float n = tex(vec2(P.x*.026, uT*.9)).g, tail = exp(-max(behind, 0.0)/52.0)*step(0.0, behind), core = exp(-P.y*P.y/1.7), tip = exp(-(behind*behind + P.y*P.y)/22.0);
  float star = exp(-abs(P.y)*.55 - behind*behind/9.0) + exp(-abs(behind)*.32 - P.y*P.y/2.2);
  vec3 c = heat(.50 + .55*tail)*core*tail*(.45 + 1.1*n) + vec3(1.0,.45,.10)*exp(-abs(P.y)/3.2)*tail*.30 + vec3(1.0,.93,.70)*(tip*1.7 + star*.75)*step(-13.0, behind);
  gl_FragColor = light(c*uGlow);
}`;
  // The explosion. uA is how old it is, 0 to 1.
  const BALL = HEAD + CLEAR + HOT + `
uniform vec2 uR, uAt; uniform float uA, uSeed;
void main(){
  vec2 q = P/uR; float r = length(q), a = atan(q.y, q.x);
  float n = tex(vec2(P.x*.0056 + uSeed, P.y*.0056 + uT*.16)).r, m = tex(vec2(P.x*.0145 - uSeed, P.y*.0145 + uT*.34)).g, puff = n*.66 + m*.34;
  float grow = 1.0 - pow(1.0 - sat(uA*2.3), 3.0), edge = grow*(.60 + .62*puff), body = ramp(edge, edge*.72, r);
  float hot = sat(1.18 - uA*2.15 + (puff - .5)*1.6 - r*.55), keep = ramp(-.10, .20, puff + .42 - uA*1.28);
  vec3 smoke = mix(vec3(.030,.022,.020), vec3(.20,.150,.125), sat(puff*1.5 - .35 - q.y*.35));
  vec3 c = mix(smoke, heat(hot*1.45), ramp(.04, .34, hot));
  float al = body*keep*mix(.74, 1.0, hot)*mix(mix(.22, 1.0, open(P + uAt, 9.0)), 1.0, ramp(.55, .25, uA));
  float ring = bell((r - 1.32*(1.0 - pow(1.0 - uA, 2.6)))/.035)*pow(1.0 - uA, 1.6)*.9;
  float flash = exp(-uA*20.0)*exp(-r*1.5)*ramp(1.5, .9, r);
  gl_FragColor = lay(vec4(c, 1.0)*al, light(vec3(1.0,.72,.38)*ring*ramp(.0,.12,uA)*.8 + vec3(1.0,.90,.68)*flash*1.5));
}`;

  const boxes = new Map(), bombs = new Map(), seeds = new WeakMap(); // by card
  // A point on the frame: 0 at the middle of the top, once round to 1.
  function around(c, p) {
    const all = 2 * (c.w + c.h);
    let d = (((p * all + c.w / 2) % all) + all) % all;
    if (d < c.w) return [c.x + d, c.y];
    if ((d -= c.w) < c.h) return [c.x + c.w, c.y + d];
    if ((d -= c.h) < c.w) return [c.x + c.w - d, c.y + c.h];
    return [c.x, c.y + c.h - (d - c.w)];
  }

  // How high the flames may stand before they reach a bar of the box above.
  function room(s, c, u) {
    let free = 90;
    for (const bar of document.querySelectorAll(".champion-flipper .bar-container")) {
      const b = s.box(bar), gap = c.y - (b.y + b.h);
      if (gap > 0 && b.x < c.x + c.w && b.x + b.w > c.x) free = Math.min(free, gap / u);
    }
    return free;
  }

  // The clouds that the shader takes the fuel from, for the embers. l is the way round the frame in units.
  const { soft } = window.barFx.kit, cloud = (x, y) => soft(((x * 256) % 256 + 256) % 256 | 0, ((y * 256) % 256 + 256) % 256 | 0);
  const kindling = (l, seed) => ease(seg(cloud(l * 0.00335 + seed, seed * 3.1) * 0.8 + 0.1, 0.36, 0.62));

  // Height of the flames, age seconds after they caught fire.
  const blaze = age => ease(seg(age, 0, 0.4)) * mix(1.25, LOW, ease(seg(age, 0.65, 1.7)));
  // One picture of the burning edges. over: how far the card is turned, 0 to 1.
  function burn(s, card, c, u, over, { fire, black, leap = 0, from = 1, seed }) {
    if (over > 0.5 && !BACK) return;
    const w = c.w / u, h = c.h / u, clear = s.clear(card, c, u), k = 36 / u;
    // On the back the whole list stays clear.
    if (over > 0.5) for (const i of [0, 4, 8]) clear.set([13, 13, w - 13, h - 13], i);
    const mesh = s.sheet(c, u, -26, -60, w + 26, h + 8, s.hinge(c, over));
    s.draw(s.program("wf-flames", FLAT, FLAMES), { uS: [w, h], uFire: fire, uChar: black, uLeap: leap, uFrom: from, uRoom: room(s, c, u), uClear: clear, uKnob: [w - k * 0.72, 0, w, k * 0.72], uBack: over > 0.5 ? 1 : 0, uSeed: seed }, mesh, mesh.length / 4, "triangles");
  }
  // The numbers lie on top of the drawing only while the front is up. In between they turn with the card.
  function numbers(bars) {
    let up = false;
    return { set(on) { if (on !== up) { up = on; bars.forEach(on ? stage.lift : stage.drop); } } };
  }

  // ---- the bomb ------------------------------------------------------------------------------
  function fuse(card, already = false) {
    bombs.get(card)?.act.stop();
    const bars = [...card.querySelectorAll(".bar-container")], bomb = { off: already ? 0 : null }, seed = Math.random(), top = numbers(bars), fuelSeed = (boxes.get(card)?.seed ?? (seeds.set(card, Math.random()), seeds.get(card)));
    let bits = null, thrown = false;
    const act = stage.add({
      cards: [card], on: card, secs: 8, z: 5, margin: 62, both: true,
      over() { top.set(false); if (bombs.get(card) === bomb) bombs.delete(card); if (bomb.off !== null && !bomb.still) stage.tilt(card, null); },
      paint(s, t, dt) {
        const c = s.shell(card), u = s.unit(bars[0]), w = c.w / u, h = c.h / u, over = s.turned(card), turn = s.hinge(c, over);
        top.set(!over && s.seen(bars[0]));
        bits ||= stage.swarm(u);
        if (bomb.off === null) {
          const run = 0.93 * ease(seg(t, 0, FUSE)) + 0.05 * seg(t, FUSE, FUSE + 1), { data, count, length } = s.ribbon(s.outline(c, c.x + c.w / 2, c.y, 6).map(turn), 13, u);
          s.draw(s.program("wf-cord", FLAT, CORD), { uL: length, uHead: run * length * 0.5, uGlow: seg(t, 0, 0.06) }, data, count);
          for (const p of [run / 2, -run / 2]) if (Math.random() < dt * 46) bits.toss(1, turn(around(c, p)), { speed: 95, color: [1, 0.62, 0.2], life: 0.38, lift: 20, fall: 240, size: 0.75 });
        } else {
          const a = (bomb.off += dt) / BLAST, k = Math.exp(-bomb.off * 9) * 7;
          if (bomb.off < 0.5) stage.tilt(card, { x: k * Math.sin(bomb.off * 88), y: k * 0.8 * Math.cos(bomb.off * 74), rz: k * 0.13 * Math.sin(bomb.off * 60) });
          else if (!bomb.still) { bomb.still = true; stage.tilt(card, null); }
          // The edges catch fire at once. When the log says that it burns, wear() goes on from here.
          const alone = !boxes.get(card)?.act?.alive, left = 1 - ease(seg(bomb.off, 2.6, 3.4));
          if (alone && left > 0) burn(s, card, c, u, over, { fire: blaze(bomb.off - 0.08) * left, black: seg(bomb.off, 0.1, 0.9) * left, from: 0.8 * left, seed: fuelSeed });
          const at = [w * 0.5, h * 0.52], R = [w * 0.60, h * 0.66], centre = [c.x + at[0] * u, c.y + at[1] * u];
          if (!thrown) {
            thrown = true;
            for (let i = 0; i < 5; i++) {
              const p = [centre[0] + (Math.random() - 0.5) * c.w * 0.4, centre[1] + (Math.random() - 0.5) * c.h * 0.4];
              bits.toss(9, p, { speed: 330, color: [1, 0.6, 0.18], life: 0.7, lift: 60, fall: 330, size: 1.1 });
              bits.toss(5, p, { speed: 300, color: [0.30, 0.13, 0.06], kind: 2, life: 0.75, lift: 90, size: 1.7 });
            }
          }
          if (a < 1) s.draw(s.program("wf-ball", FLAT, BALL), { uR: R, uAt: at, uA: a, uSeed: seed, uClear: s.clear(card, c, u) },
            new Float32Array([[-1, -1], [-1, 1], [1, -1], [1, 1]].flatMap(([x, y]) => [centre[0] + x * R[0] * 1.6 * u, centre[1] + y * R[1] * 1.6 * u, x * R[0] * 1.6, y * R[1] * 1.6])), 4);
          if (a > 1 && !bits.busy && (!alone || left <= 0)) return this.stop();
        }
        bits.fly(dt);
      },
    });
    if (!act) return;
    bomb.act = act;
    bombs.set(card, bomb);
  }
  function blast(card) {
    const bomb = bombs.get(card);
    if (bomb?.act?.alive) bomb.off = 0; else fuse(card, true);
  }

  // ---- the fire ------------------------------------------------------------------------------
  function wear({ card, now }) {
    let one = boxes.get(card);
    if (!one) boxes.set(card, (one = { card, leap: 0, seed: seeds.get(card) ?? Math.random() }));
    stage.keep("wildfire " + card.id, card, late => start(one, late), now, true);
  }
  function start(one, late) {
    const { card } = one, bars = [...card.querySelectorAll(".bar-container")];
    let bits = null, end = null, smoke = 0, drift = 0;
    const since = late ? 9 : bombs.get(card)?.off || 0, top = numbers(bars);
    const act = stage.add({
      cards: [card], on: card, secs: Infinity, z: 2, margin: 62, both: true,
      over() { top.set(false); if (one.act === this) one.act = null; },
      paint(s, t, dt) {
        const c = s.shell(card), u = s.unit(bars[0]), w = c.w / u, h = c.h / u, over = s.turned(card), turn = s.hinge(c, over);
        top.set(!over && s.seen(bars[0]));
        bits ||= stage.swarm(u);
        one.leap *= Math.exp(-dt * 2.9);
        if (end !== null) end += dt;
        const age = t + since, down = end === null ? 0 : seg(end, 0, DIE), cold = end === null ? 0 : seg(end, 0.25, COOL);
        const fire = blaze(age) * (1 - ease(down)), black = seg(age, 0.05, 0.9) * (1 - ease(seg(cold, 0.45, 1)));
        if (cold < 1) burn(s, card, c, u, over, { fire, black, leap: one.leap, from: (1 - cold) * (0.8 + 0.6 * one.leap), seed: one.seed });
        // Embers, and smoke once it is over.
        drift += dt * fire * (7 + 40 * one.leap) * Math.min(1.6, w / 300);
        const shown = over <= 0.5 || BACK;
        for (; drift > 1; drift--) {
          const p = Math.random() < 0.7 ? (Math.random() - 0.5) * (c.w / (c.w + c.h)) : Math.random(), l = ((p * 2 * (w + h) + w / 2) + 2 * (w + h)) % (2 * (w + h));
          if (shown && Math.random() < 0.15 + kindling(l, one.seed)) bits.toss(1, turn(around(c, p)), { speed: 26, color: Math.random() < 0.6 ? [1, 0.55, 0.14] : [1, 0.34, 0.07], life: 1.1, lift: 46, fall: -46, size: 0.72 });
        }
        if (shown && end !== null && end < 1.1) { smoke += dt * 13; for (; smoke > 1; smoke--) bits.toss(1, turn(around(c, (Math.random() - 0.5) * 0.7)), { speed: 12, color: [0.17, 0.15, 0.14], kind: 3, life: 1.2, lift: 26, size: 1.35 }); }
        bits.fly(dt);
        if (cold >= 1 && !bits.busy) return this.stop();
        this.calm = age > 1.8 && one.leap < 0.12 && over % 1 === 0;
      },
    });
    if (!act) return null;
    one.act = act;
    one.end = () => { end ??= 0; one.act = null; };
    return act;
  }
  function bare(card, now) {
    const one = boxes.get(card);
    if (now) bombs.get(card)?.act.stop();
    if (!one) return;
    boxes.delete(card);
    const act = stage.free("wildfire " + card.id);
    if (now) act?.stop(); else if (act) one.end();
  }

  stage.warm(["wf-flames", FLAT, FLAMES], ["wf-cord", FLAT, CORD], ["wf-ball", FLAT, BALL]);
  window.wildfire = {
    fuse, blast, wear, bare,
    flare(card) { const one = boxes.get(card); if (one) one.leap = 1; return Boolean(one); },
    worn: card => boxes.has(card),
  };
})();
