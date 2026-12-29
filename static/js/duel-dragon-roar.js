// Dragon Roar: the Warrior draws breath, and the roar goes over the enemy's box as a wave of glowing dragon scales.
//
//   dragonRoar.breathe({ card, foe })       "to cast Dragon Roar": scales light up on the Warrior's own box, the glow runs
//                                           together at the side that faces the enemy, and the box leans back
//   dragonRoar.roar({ card, foe })          the damage: the Warrior's box lunges, and the wave slams into the enemy's box: it
//                                           is knocked back in one blow, held there for a moment, thrown forward again and
//                                           shaken hard
//   dragonRoar.maul({ pets, card, foe })    the first of the enemy's pets that it hits: the same wave over their pet box,
//                                           whether it reached the champion or not
//   dragonRoar.loose(card)                  the roar misses the champion ("Immune!", "Miss"): only the Warrior's own box moves
//   dragonRoar.rend({ card, foe })          "applies bleed": the box is torn open in three places, bleeds for a moment and
//                                           closes. card is the one that bleeds
//
// Nothing is drawn between the two boxes. Each has its own picture, which begins at the side that faces the other one.
// Nothing stays: the later ticks of the bleed are the game's own hits. Bars and status word stay clear, numbers lie on top.
// All of it goes on while a card is turned over, fainter on its back, because the list there is to be read.
(() => {
  const { fxStage: stage } = window;
  if (!stage) return;
  const { FLAT, HEAD, CLEAR, clamp, seg, ease, out, mix } = stage.tools;
  const LONG = 1.55, RENT = 2.05;   // seconds: the wave with its rumble, and the torn places
  const FAINT = 0.42;               // how much of it shows on the back of a card
  const CROSS = 0.17, HELD = 0.13;  // the front needs so long to cross a box, and the box stays knocked back so long

  // Scales in rows round a point, larger the farther they are from it. Their tips point at it, so that a wave from there
  // gets under them. Gives the place in a scale (x across, y from its tip), how far it is to its own edge and to the edge
  // of the one that lies over it, and a number of its own. mid: how far its middle is from the point.
  const SCALES = `
uniform vec2 uFrom; uniform float uRows, uSeed;
struct Scale { vec2 at; float edge, under, id, mid, tilt; };
float half1(float h){ return .5*pow(sat(h/.97), .60); }
Scale scale(vec2 p){
  vec2 v = p - uFrom; float r = length(v);
  vec2 q = vec2(atan(v.x, v.y), log(max(r, 1.0)))*uRows; float i = floor(q.y), h = q.y - i;
  float shift = mod(i, 2.0)*.5, j = floor(q.x + shift), x = q.x + shift - j - .5, e = half1(h) - abs(x);
  Scale s;
  if (e > 0.0) { s.at = vec2(x, h); s.edge = e; s.under = 9.0; }
  else { s.under = -e; i -= 1.0; shift = .5 - shift; j = floor(q.x + shift); x = q.x + shift - j - .5; s.at = vec2(x, h + 1.0); s.edge = .5 - abs(x); }
  s.id = fract(sin(j*127.1 + i*311.7 + uSeed*17.0)*43758.5453); s.mid = exp((i + .75)/uRows);
  s.tilt = fract(s.id*57.3) - .5;
  return s;
}
vec3 ember(float x){ return vec3(1.65*ramp(.0, .45, x), 1.02*ramp(.12, .95, x), .62*ramp(.55, 1.35, x)); }
// One scale: dark bronze horn with a keel, lit by the glow from the side of its tip. k is how strong the glow is.
vec4 horn(Scale s, float k, vec2 p){
  float x = s.at.x*2.0, h = s.at.y, g = tex(p*.034 + s.id).g, keel = exp(-abs(x)*7.0);
  float round1 = sat(1.0 - x*x*.72), lit = sat(.30 + .62*exp(-h*1.15) + (-x*.26 + s.tilt*.30) + (g - .5)*.40)*round1;
  vec3 c = mix(vec3(.040,.016,.010), vec3(.52,.235,.070), lit*lit*1.15) + vec3(1.0,.62,.26)*(pow(lit, 7.0)*.85 + keel*.16*lit);
  c *= mix(1.0, .22 + .78*ramp(.0, .26, s.under), step(s.under, 8.0));                     // the shadow of the scale above
  float lip = exp(-s.edge*17.0)*ramp(1.15, .55, h), gap = exp(-s.under*8.5)*step(s.under, 8.0);
  c += ember(lip*(.35 + .85*k))*lip*k*1.25 + ember(gap*(.30 + 1.0*k))*gap*k*1.15;           // the fire under it shows at its edge
  return vec4(c*(.55 + .75*k), 1.0);
}`;
  // The wave on the enemy's box. The first front is the hardest, the ones behind it are the growl.
  const WAVE = HEAD + CLEAR + SCALES + `
uniform vec2 uS, uReach, uWay; uniform float uAge, uAll, uRun;
float hitAt(float r){ return uRun*pow(sat((r - uReach.x)/(uReach.y - uReach.x)), .88); }      // seconds until the front is there
float force(float a){                                                                        // a seconds after it came by
  float w = 1.45*exp(-a*5.4);
  for (int k = 1; k < 3; k++) { float f = float(k), b = a - .215*f; w += (.46 - .12*f)*exp(-abs(b)*(b < 0.0 ? 26.0 : 7.5)); }
  return w*step(0.0, a)*ramp(1.05, .55, a);
}
void main(){
  vec2 p = P, v = p - uFrom; float L = uS.x, H = uS.y, r = length(v), an = atan(v.x, v.y);
  // the front isn't round: it runs ahead here and lags there
  float rag = (tex(vec2(an*.36 + uSeed, .21)).r - .5)*.030;
  Scale s = scale(p);
  float a = uAge - hitAt(s.mid) + rag - .002 - s.id*.020, w = force(a);
  float line = uAge - hitAt(r) + rag;
  vec2 o = max(max(-p, p - uS), 0.0); float away = length(o), ahead = max(dot(o, uWay), 0.0) > 0.0 ? 1.0 : 0.0;
  // past the frame it goes on a little way on the far side, and not at all on the side that it comes from
  vec2 e = vec2(p.x < 0.0 ? -1.0 : p.x > L ? 1.0 : 0.0, p.y < 0.0 ? -1.0 : p.y > H ? 1.0 : 0.0); float far = dot(e, uWay);
  float keep = ramp(far > .1 ? 24.0 : far < -.1 ? 3.0 : 9.0, 0.0, away);
  float al = ramp(.10, .46, w)*mix(.93, .55, ramp(.0, 6.0, away));
  vec4 c = horn(s, w, p)*al;
  // the front itself: a hard bright edge, thin dark air before it, light behind it
  float front = exp(-line*line*52000.0) + .50*exp(-max(line, 0.0)*62.0)*ramp(-.004, .004, line), glow = exp(-max(line, 0.0)*8.5)*step(0.0, line);
  // the ripples of the sound itself, close behind one another
  float hum = (.6*exp(-pow((line - .215)/.017, 2.0)) + .35*exp(-pow((line - .43)/.022, 2.0)))*(.35 + .9*tex(vec2(an*5.0 + 3.0, r*.007 - uT)).g);
  float grain = tex(vec2(an*7.0, r*.012 - uT*1.4)).g;
  c = lay(vec4(0.0,0.0,0.0, .38*bell((line + .030)/.018)), c);
  c = lay(c, light(1.0 - exp(-ember(.55 + .45*front)*(front*2.1*(.60 + .8*grain) + glow*.26*(.4 + 1.2*grain) + hum*.42))));
  float clear = mix(mix(.20, .55, glow), 1.0, open(p, 9.0));
  gl_FragColor = c*keep*clear*uAll;
}`;
  // The breath: the same scales on the Warrior's own box, round the place where the roar will leave it.
  const BREATH = HEAD + CLEAR + SCALES + `
uniform vec2 uS, uReach; uniform float uIn, uOut, uBlow, uAll;
void main(){
  vec2 p = P; float L = uS.x, H = uS.y; Scale s = scale(p);
  float d = sat((s.mid - uReach.x)/(uReach.y - uReach.x)), n = tex(vec2(s.id, .3 + uT*.5)).r;
  // it comes on from the far side and draws together
  float come = ramp(0.0, .45, uIn*1.5 - (1.0 - d)*.60), band = bell((d - (1.05 - uIn*1.15))/.24), pool = uIn*uIn*exp(-d*3.0);
  float k = (band*(.30 + .25*uIn) + pool*(1.0 + .7*uIn) + .10)*come*(.65 + .7*n);
  k = k*(1.0 - ramp(.0, .5, uOut)) + uBlow*(1.35*exp(-pow((d - uOut*1.5)/.16, 2.0)) + .5*exp(-d*3.0));
  float inside = ramp(-1.0, 3.0, min(min(p.x, L - p.x), min(p.y, H - p.y))), al = ramp(.05, .55, k)*(1.0 - ramp(.45, 1.0, uOut));
  vec4 c = horn(s, k, p)*al*.86;
  float breath = exp(-length((p - uFrom)*vec2(.62, 1.0))/(.125*(L + H)))*(uIn*uIn*.45*(1.0 - ramp(.0, .4, uOut)) + 1.45*uBlow*uBlow);
  c = lay(c, light(1.0 - exp(-ember(.70 + .6*uBlow)*breath*(.6 + .7*tex(p*.012 + vec2(0.0, uT*.7)).r))));
  gl_FragColor = c*inside*mix(.16, 1.0, open(p, 10.0))*uAll;
}`;
  // The torn places: ragged, open for a moment, hot at first, and blood runs out of them.
  const TORN = HEAD + CLEAR + `
uniform vec2 uS; uniform vec4 uCut[3], uHow[3]; uniform float uAge, uShut, uAll, uSeed, uFlow;
void main(){
  vec2 p = P; vec4 c = vec4(0.0); float n = tex(p*.021 + uSeed).r, m = tex(p*.075 + uSeed*1.7).g;
  for (int i = 0; i < 3; i++) {
    vec4 k = uCut[i], how = uHow[i]; vec2 d = k.zw - k.xy; float l = length(d); d /= l; vec2 q = p - k.xy, nrm = vec2(-d.y, d.x);
    float s = dot(q, d)/l, t = uAge - how.z, run = ramp(0.0, .13, t)*1.08, belly = max(4.0*s*(1.0 - s), 0.0);
    float y = dot(q, nrm) - how.x*belly + (n - .5)*5.0*sat(belly*2.0);
    float gape = how.y*pow(belly, .85)*ramp(run, run - .16, s)*mix(1.18, 1.0, ramp(.10, .30, t))*(1.0 - uShut)*step(0.0, t), w = gape*(.80 + .42*m) - .30;
    float in1 = step(0.0, s)*step(s, 1.0)*step(.05, gape), e = w - abs(y), hole = ramp(-.55, .55, e)*in1;
    float hot = exp(-max(t - .05, 0.0)*4.2), deep = ramp(.0, max(w, .5)*.95, e), side = y > 0.0 ? 1.0 : -1.0;
    // skin that stands up along the edge, and its shadow
    float lip = bell((e + 1.5)/1.35)*in1*sat(gape*.7), shade = bell((e + 3.4)/3.2)*in1*sat(gape*.5);
    c = lay(c, vec4(.0,.0,.0, shade*.50));
    c = lay(c, vec4(mix(vec3(.42,.070,.045), vec3(.70,.23,.13), side*-.5 + .5)*(.7 + .6*m), 1.0)*lip*.85);
    vec3 flesh = mix(vec3(.80,.045,.035), vec3(.115,.004,.008), deep)*(.70 + .65*m) + vec3(1.0,.62,.55)*pow(sat(1.0 - abs(y + w*.45)/max(w*.42, .4)), 3.0)*ramp(.45, .72, n)*.50;
    c = lay(c, vec4(flesh, 1.0)*hole);
    float seam = (bell((e - .3)/1.2) + .35*exp(-abs(e)/4.0))*in1*sat(gape);
    c = lay(c, light(vec3(1.7,.72,.20)*seam*hot*1.1));
    // drops that run down from its lower half
    for (int j = 0; j < 2; j++) {
      float f = float(j), a = fract(sin(float(i)*37.7 + f*91.3 + uSeed*51.0)*4375.85), sp = .46 + .36*f + .13*(a - .5), age = t - .16 - .22*a - .10*f;
      vec2 from = k.xy + d*l*sp + nrm*how.x*4.0*sp*(1.0 - sp); float fall = uFlow*(10.0 + 34.0*a)*(1.0 - exp(-max(age, 0.0)*2.1)), yy = p.y - from.y;
      float wob = (tex(vec2(p.y*.012 + a, .4)).r - .5)*4.0, xx = abs(p.x - from.x - wob), wide = mix(1.5, .75, sat(yy/max(fall, 1.0)))*(.75 + .6*a);
      float trail = ramp(.6, -.6, xx - wide)*step(0.0, yy)*step(yy, fall), bead = ramp(.6, -.6, length(vec2(p.x - from.x - wob, (yy - fall)*.72)) - 2.1*(.7 + .5*a)), wet = max(trail, bead)*step(0.0, age)*step(.8, fall)*(1.0 - .85*uShut);
      vec3 blood = vec3(.56,.012,.018)*(.75 + .5*m) + vec3(1.0,.70,.65)*bell((p.x - from.x - wob + .7)/.55)*bead*.75;
      c = lay(c, vec4(blood, 1.0)*wet*.94);
    }
  }
  gl_FragColor = c*mix(.10, 1.0, open(p, 7.0))*uAll;
}`;

  const running = new Map(); // what plays on a card: { breath, wave, torn }
  const slot = card => { let one = running.get(card); if (!one) running.set(card, (one = {})); return one; };
  // Which way it is from one box to the other: up, down, left or right.
  function way(from, to) {
    const a = from.getBoundingClientRect(), b = to.getBoundingClientRect(), x = b.left + b.width / 2 - a.left - a.width / 2, y = b.top + b.height / 2 - a.top - a.height / 2;
    return Math.abs(y) >= Math.abs(x) ? [0, Math.sign(y) || 1] : [Math.sign(x), 0];
  }
  // On a phone the right box stands close to the edge of the page. Pushed over it, together with the number of a critical
  // hit that swells up, it would make the page wider for a moment. So there it turns away from the blow instead.
  const tight = card => document.documentElement.clientWidth - card.getBoundingClientRect().right < 14;
  // Nearest and farthest distance of a box from a point, all in units.
  function reach([x, y], w, h) {
    const far = Math.hypot(Math.max(x, w - x), Math.max(y, h - y)), near = Math.hypot(Math.max(-x, x - w, 0), Math.max(-y, y - h, 0));
    return [near, far];
  }
  // The numbers lie on top only while the front of the card is up.
  function numbers(bars) {
    let up = false;
    return on => { if (on !== up) { up = on; bars.forEach(on ? stage.lift : stage.drop); } };
  }
  // The bars and the status word. Where there is no word, there is nothing to keep clear, and neither on the back.
  function spare(s, card, c, u, over) {
    const clear = s.clear(card, c, u, true);
    if (over > 0.5) clear.fill(-999);
    if (/^\W*$/.test(card.querySelector(".status-text").textContent)) clear.fill(-999, 8);
    return clear;
  }
  const quad = (s, c, u, over, pad = 0) => s.sheet(c, u, -pad, -pad, c.w / u + pad, c.h / u + pad, s.hinge(c, over));

  // ---- the breath ----------------------------------------------------------------------------
  function breathe({ card, foe }) {
    const mine = slot(card), bars = [...card.querySelectorAll(".bar-container")], [dx, dy] = way(card, foe), seed = Math.random(), top = numbers(bars), edge = tight(card);
    mine.breath?.stop();
    const act = stage.add({
      cards: [card], on: card, secs: 6, z: 4, margin: 40, both: true, left: null,
      over() { top(false); stage.tilt(card, null); if (mine.breath === this) mine.breath = null; },
      paint(s, t, dt) {
        const c = s.shell(card), u = s.unit(bars[0]), w = c.w / u, h = c.h / u, over = s.turned(card);
        top(!over && s.seen(bars[0]));
        // Without a hit the breath goes out by itself.
        if (this.left === null && t > 1.7) this.left = 0;
        const inn = ease(seg(t, 0, 0.85)), gone = this.left === null ? 0 : (this.left += dt), o = seg(gone, 0, 0.55);
        if (this.left !== null && gone > 0.62) return this.stop();
        const hold = 0.7 * inn * Math.sin(t * 95), kick = this.hit ? Math.exp(-gone * 8) * seg(gone, 0, 0.04) : 0, back = this.left === null ? inn : inn * Math.exp(-gone * 40), sway = kick * Math.sin(gone * 70), slim = w < 235 ? 0.35 : 1; // on a phone there is no room beside the box
        stage.tilt(card, {
          x: (edge ? Math.min(3, -dx * 6 * back) : -dx * 6 * back) + dx * 14 * kick + hold + 2.4 * sway * dy, y: -dy * 8 * back + dy * 17 * kick + 2.4 * sway * dx,
          rx: dy * 5 * back - dy * 8 * kick, ry: -dx * 5 * back + dx * 8 * kick, rz: 0.4 * sway, size: 1 - 0.03 * back + 0.075 * slim * kick,
        });
        const from = [w * (0.5 + dx * 0.56), h * (0.5 + dy * 0.62)], shown = (over > 0.5 ? FAINT : 1);
        const mesh = quad(s, c, u, over), all = reach(from, w, h);
        s.draw(s.program("dr-breath", FLAT, BREATH), { uS: [w, h], uFrom: from, uRows: 13, uSeed: seed, uReach: all, uIn: inn, uOut: o, uBlow: this.left === null ? 0 : Math.exp(-gone * 5.5), uAll: shown, uClear: spare(s, card, c, u, over) }, mesh, mesh.length / 4, "triangles");
      },
    });
    mine.breath = act;
    return Boolean(act);
  }

  // ---- the roar ------------------------------------------------------------------------------
  // Where the box is, t seconds after the hit. shove: knocked back at once, held there, and thrown forward again, a little
  // too far, once. growl: how hard it shakes meanwhile.
  function shake(t) {
    const a = t - HELD, rest = 1 - ease(seg(t, 0.62, 0.95));
    return { shove: a < 0 ? out(seg(t, 0, 0.04)) : Math.exp(-a * 8) * Math.cos(a * 13) * rest, growl: seg(t, 0.03, 0.08) * Math.exp(-t * 2.9) * (1 - ease(seg(t, 0.85, 1.2))) };
  }
  function loose(card) {
    const breath = running.get(card)?.breath;
    if (breath?.alive && breath.left === null) { breath.left = 0; breath.hit = true; }
  }
  // The wave over one box, t seconds after it hit. Where it comes from lies off the box and to one side, so that it crosses
  // it at a slant. Gives that place.
  function cross(s, c, u, t, over, clear, [dx, dy], seed, small) {
    const w = c.w / u, h = c.h / u, side = dy ? [w * (0.5 - 0.72), h * (0.5 - dy * 1.22)] : [w * (0.5 - dx * 1.1), h * (0.5 - 0.8)];
    const middle = Math.hypot(w / 2 - side[0], h / 2 - side[1]), mesh = quad(s, c, u, over, 26);
    s.draw(s.program("dr-wave", FLAT, WAVE), { uS: [w, h], uFrom: side, uRows: middle / (small ? 15 : clamp(w / 15, 17, 25)), uSeed: seed, uReach: reach(side, w, h), uWay: [(w / 2 - side[0]) / middle, (h / 2 - side[1]) / middle], uAge: t, uRun: small ? CROSS * 0.7 : CROSS, uAll: over > 0.5 ? FAINT : 1, uClear: clear }, mesh, mesh.length / 4, "triangles");
    return side;
  }
  function roar({ card, foe }) {
    loose(foe);
    const mine = slot(card), from = way(foe, card), [dx, dy] = from, seed = Math.random(), bars = [...card.querySelectorAll(".bar-container")], top = numbers(bars);
    mine.wave?.stop();
    const edge = tight(card);
    let bits = null, thrown = 0;
    const act = stage.add({
      cards: [card], on: card, secs: LONG, z: 5, margin: 48, both: true,
      over() { top(false); stage.tilt(card, null); if (mine.wave === this) mine.wave = null; },
      paint(s, t, dt) {
        const c = s.shell(card), u = s.unit(bars[0]), over = s.turned(card), { shove, growl } = shake(t), calm = s.pointed(card) ? 0.25 : 1;
        top(!over && s.seen(bars[0]));
        bits ||= stage.swarm(u);
        const jx = growl * (6.2 * Math.sin(t * 103) + 3.6 * Math.sin(t * 61 + 1)), jy = growl * (4.8 * Math.sin(t * 89 + 2) + 2.8 * Math.sin(t * 53));
        stage.tilt(card, {
          x: calm * (edge ? -4 * shove - 3 * growl + jx * 0.3 : dx * 13 * shove + jx * (dx ? 0.6 : 1)), y: calm * (dy * 30 * shove + jy),
          rx: calm * (-dy * 17 * shove + growl * 1.8 * Math.sin(t * 71)), ry: calm * (dx ? dx * 19 : 4) * shove, rz: calm * (1.7 * shove + growl * (dx ? 0.6 : 1.1) * Math.sin(t * 83)), size: 1 - 0.1 * shove * calm,
        });
        const side = cross(s, c, u, t, over, spare(s, card, c, u, over), from, seed);
        // Embers that the front throws ahead of it, and splinters of horn that the blow knocks off.
        const run = seg(t, 0, CROSS);
        if (run < 1 && over <= 0.5) for (thrown += dt * 520; thrown > 1; thrown--) {
          const x = Math.random() * c.w, y = Math.random() * c.h, vx = c.x + x - (c.x + side[0] * u), vy = c.y + y - (c.y + side[1] * u), l = Math.hypot(vx, vy), [near, far] = reach(side, c.w / u, c.h / u), at = (near + (far - near) * run ** 1.1) * u;
          if (Math.abs(l - at) > 40 * u) continue;
          const horn = Math.random() < 0.3;
          bits.toss(1, [c.x + x, c.y + y], horn ? { speed: 420, aim: Math.atan2(vy, vx), wide: 1.3, color: [0.46, 0.22, 0.08], kind: 2, life: 0.75, lift: 60, fall: 760, size: 1.7 } : { speed: 520, aim: Math.atan2(vy, vx), wide: 0.9, color: Math.random() < 0.5 ? [1, 0.66, 0.24] : [1, 0.42, 0.1], life: 0.55, lift: 0, fall: 160, size: 1.05 });
        }
        bits.fly(dt);
      },
    });
    if (!act) { top(false); return false; }
    mine.wave = act;
    return true;
  }

  // The pet box isn't part of the card, so it has a picture of its own. It needs a pet in it for as long as it moves.
  const there = el => { const r = el.getBoundingClientRect(); return el.isConnected && r.width > 40 && r.height > 20 && r.bottom > 0 && r.top < innerHeight && Boolean(el.querySelector(".pet-row")); };
  function maul({ pets, card, foe }) {
    if (!pets || !there(pets)) return false;
    const mine = slot(pets), clip = pets.closest(".pet-clip") || pets, from = way(foe, card), [dx, dy] = from, seed = Math.random();
    const size = card.querySelector(".bar-container"), few = [...pets.querySelectorAll(".pet-hpbar")];
    mine.wave?.stop();
    few.forEach(stage.lift);
    const act = stage.add({
      cards: [pets], secs: LONG - 0.1, z: 5, margin: 48,
      over() { few.forEach(stage.drop); clip.style.translate = clip.style.scale = ""; if (mine.wave === this) mine.wave = null; },
      paint(s, t) {
        if (!there(pets)) return this.stop();
        const { shove, growl } = shake(t), c = s.box(pets), u = s.unit(size), b = pets.clientLeft;
        clip.style.translate = `${(dx * 7 * shove + growl * 4 * Math.sin(t * 97)).toFixed(2)}px ${(dy * 10 * shove + growl * 3.4 * Math.sin(t * 79 + 1)).toFixed(2)}px`;
        clip.style.scale = (1 - 0.06 * shove).toFixed(4);
        const all = { x: c.x - b, y: c.y - b, w: c.w + 2 * b, h: c.h + 2 * b }, clear = Object.assign(new Float32Array(12).fill(-999), { size: 4 });
        few.filter(bar => bar.isConnected).slice(0, 3).forEach((bar, i) => { const r = s.box(bar); clear.set([(r.x - all.x) / u, (r.y - all.y) / u, (r.x + r.w - all.x) / u, (r.y + r.h - all.y) / u], i * 4); });
        cross(s, all, u, t, 0, clear, from, seed, true);
      },
    });
    if (!act) { few.forEach(stage.drop); return false; }
    mine.wave = act;
    return true;
  }

  // ---- the bleed -----------------------------------------------------------------------------
  // From where to where, how far each is bent, how wide it gapes and when it opens. Across in parts of the box, down in
  // parts of the room beside the bars.
  const CUTS = [[0.285, 0.13, 0.42, 0.80, 6, 4.8, 0.06], [0.395, 0.0, 0.575, 0.93, 8, 6.6, 0], [0.53, 0.08, 0.665, 0.76, 6, 4.9, 0.1]];
  // The largest piece of the box above, between or under its bars and the status word, from top to bottom in units.
  function room(clear, h) {
    const rows = [0, 4, 8].map(i => [clear[i + 1], clear[i + 3]]).filter(([, low]) => low > 0).sort((a, b) => a[0] - b[0]);
    let best = [0, 0], from = 0;
    for (const [top, low] of [...rows, [h, h]]) { if (top - from > best[1] - best[0]) best = [from, top]; from = Math.max(from, low); }
    return [best[0] + (best[0] ? 5 : h * 0.11), best[1] - 5];
  }
  function rend({ card, foe }) {
    const mine = slot(card), bars = [...card.querySelectorAll(".bar-container")], [, dy] = way(foe, card), seed = Math.random(), top = numbers(bars), up = dy < 0;
    mine.torn?.stop();
    const act = stage.add({
      cards: [card], on: card, secs: RENT, z: 6, both: true,
      over() { top(false); if (mine.torn === this) mine.torn = null; },
      paint(s, t) {
        const c = s.shell(card), u = s.unit(bars[0]), w = c.w / u, h = c.h / u, over = s.turned(card);
        top(!over && s.seen(bars[0]));
        // The tear runs away from the roar: downwards, or upwards when it came from below.
        const clear = spare(s, card, c, u, 0), [z0, z1] = room(clear, h), y = part => z0 + (z1 - z0) * part, cuts = CUTS.map(([x0, y0, x1, y1]) => (up ? [x1 * w, y(y1), x0 * w, y(y0)] : [x0 * w, y(y0), x1 * w, y(y1)])), set = list => Object.assign(new Float32Array(list.flat()), { size: 4 });
        const mesh = quad(s, c, u, over), k = clamp((z1 - z0) / 190, 0.62, 1.15);
        s.draw(s.program("dr-torn", FLAT, TORN), { uS: [w, h], uCut: set(cuts), uHow: set(CUTS.map(([, , , , bend, wide, late], i) => [bend * (up ? 1 : -1), wide * k, late, i])), uAge: t, uShut: ease(seg(t, 1.35, RENT - 0.05)), uFlow: k, uAll: (over > 0.5 ? FAINT : 1) * (1 - ease(seg(t, RENT - 0.4, RENT))), uSeed: seed, uClear: over > 0.5 ? spare(s, card, c, u, over) : clear }, mesh, mesh.length / 4, "triangles");
      },
    });
    mine.torn = act;
    return Boolean(act);
  }

  stage.warm(["dr-wave", FLAT, WAVE], ["dr-breath", FLAT, BREATH], ["dr-torn", FLAT, TORN]);
  window.dragonRoar = { breathe, roar, maul, loose, rend };
})();
