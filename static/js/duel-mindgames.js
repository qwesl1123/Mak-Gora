// Mindgames: the enemy's HP bar is turned inside out, and so is all that comes out of them.
//
//   mindgames.wear({ bar, card, from, fromCard, now })  turns the bar inside out: its health gets a violet
//                                        lining. from is the Priest's bar, now skips the movement
//   mindgames.bare(bar, now)             turns it back
//   mindgames.flip({ bar, card, to, toCard, amount, max, school })   their hit leaves the bar as a wound, turns
//                                        over halfway and arrives as healing. Answers with { land() }
//   mindgames.twist({ bar, card, amount, hp, max })   their heal swells up past the end of the health, turns
//                                        over like a page and comes down on it. Answers with { land() }
//
// The combat log says when: flip and twist begin at "24 Physical damage" and "20 healing", land() comes with the
// number that counts. Each is null when nothing can be drawn, and then the page's usual effects play.
(() => {
  const { fxStage: stage, barFx } = window;
  if (!stage || !barFx) return;
  const { FLAT, HEAD, clamp, seg, ease, out, inn, mix } = stage.tools;
  const VIOLET = [0.52, 0.27, 1], MINT = [0.3, 1, 0.65];
  // What a hit looks like before it turns, by damage school.
  const HARM = { physical: [1, 0.16, 0.1], fire: [1, 0.42, 0.06], frost: [0.45, 0.85, 1], nature: [0.72, 0.95, 0.16], shadow: [0.56, 0.34, 1], holy: [1, 0.82, 0.36], arcane: [1, 0.42, 0.95], none: [0.9, 0.9, 0.9] };
  const ROLL = 9; // the radius of the fold, in units

  // ---- the lining, and the fold that turns it out ------------------------------------------
  const LINING = HEAD + `
uniform float uW, uX, uFold, uR, uDim; uniform vec2 uShield; uniform vec3 uV, uM;
// slow rings in dark silk, violet with a few threads of mint
vec3 silk(vec2 p, float lit){
  vec2 q = vec2(p.x*.0058 + uT*.050, p.y*.0125);
  float a = texture2D(uN, q, 2.6).r, b = texture2D(uN, q*vec2(.8, 1.1) + vec2(a*.42, .31 - uT*.035), 2.2).r;   // smooth, without the grain
  float iso = a*.62 + b*.95, ring = abs(fract(iso*4.6 - uT*.38) - .5)*2.0, far = abs(fract(iso*2.3 - uT*.19 + .37) - .5)*2.0;
  float fold = ramp(.18, .86, b);
  vec3 c = mix(vec3(.060,.014,.150), vec3(.33,.13,.74), fold*fold);
  c += uV*pow(ring, 3.0)*.42 + vec3(.80,.66,1.0)*pow(ring, 9.0)*.40;
  c = mix(c, uM, pow(far, 11.0)*.72);
  return c*lit;
}
void main(){
  vec2 p = P; float y = (p.y - 9.0)/9.0;
  float fold = uFold + (p.y - 9.0)*.34 + (tex(vec2(p.y*.012, uT*.35)).r - .5)*5.0;
  float n = (p.x - fold)/uR, z = sqrt(max(0.0, 1.0 - n*n)), inBar = step(0.0, p.x)*step(p.x, uW)*step(0.0, p.y)*step(p.y, 18.0);
  float there = ramp(-uR*1.2, uR*.4, uFold)*ramp(uW + uR*1.2, uW - uR*.4, uFold);      // no fold beyond the ends of the bar
  vec4 c = vec4(0.0);
  // flat: lined to the right of the fold
  if (inBar > .5 && p.x > fold) {
    float health = ramp(uX + .5, uX - .5, p.x);
    vec3 s = silk(p, mix(.20, 1.0, health));
    s *= .62 + .62*sat(.75 - y*.55) ;
    s += uV*.55*exp(-p.y*.9)*health;                                            // light along the top, like on every bar
    s += mix(uM, vec3(1.0), .5)*exp(-abs(p.x - uX)*.95)*1.05*step(1.0, uX) + uM*.30*exp(-max(0.0, uX - p.x)/7.0)*health;
    float shield = step(uShield.x, p.x)*step(p.x, uShield.y);
    s = mix(s, vec3(.80,.86,1.0)*(.5 + .4*sat(.6 - y*.6)) + s*.4, shield*.62);
    s *= mix(1.0, ramp(0.0, 14.0, p.x - fold - uR*.7)*.55 + .45, there);         // the fold throws a shadow on both sides
    c = vec4(s, 1.0);
  } else if (inBar > .5) c = vec4(0.0, 0.0, 0.0, .62*exp(-max(0.0, fold - uR - p.x)/6.5)*there);
  // the fold itself: a roll that is thicker than the bar
  float tall = 1.0 + .46*z*there, up = abs(y)/tall;
  if (abs(n) < 1.0 && up < 1.0 && there > .01) {
    float turned = asin(clamp(n, -1.0, 1.0))*uR, yy = y/tall;
    vec3 s = silk(vec2(fold + turned*1.5 + 40.0, 9.0 + yy*9.0), 1.25);
    float side = dot(normalize(vec3(n, yy*.35, z + .05)), normalize(vec3(-.55, -.45, .72)));
    s = s*(.25 + 1.05*sat(side)) + vec3(.86,.78,1.0)*pow(sat(side), 14.0)*.95 + uV*.35*pow(1.0 - z, 3.0);
    s += uM*.75*exp(-abs(n - .62)*9.0)*(.5 + .8*tex(vec2(p.y*.03, uT*.6)).g);     // the seam
    float a = ramp(1.0, .90, abs(n))*ramp(1.0, .93, up)*there;
    c = lay(c, vec4(s, 1.0)*a);
  }
  float spill = exp(-abs(n)*.85)*exp(-max(0.0, abs(y) - 1.0)*2.4)*there*.55;
  c = lay(light(uV*spill*.8), c);
  gl_FragColor = c*uDim;
}`;
  // Two strands wound round each other, from the Priest to the fold.
  const STRANDS = HEAD + `
uniform float uL, uHead, uTail, uGlow; uniform vec3 uV, uM;
vec4 strand(float s, float v, float phase, vec3 tint){
  float w = s*.085 - uT*13.0 + phase, ends = (1.0 - exp(-s/12.0))*(1.0 - exp(-max(0.0, uL - s)/16.0));
  float c = sin(w)*6.4*ends + (tex(vec2(s*.013 - uT*.8, phase)).r - .5)*7.0*ends, d = abs(v - c), front = .58 + .42*cos(w);
  float flow = tex(vec2(s*.022 - uT*2.1, phase*.3)).g;
  vec3 k = tint*(exp(-d*d/1.6)*1.5 + exp(-d/3.4)*.42*(.4 + flow)) + vec3(1.0)*exp(-d*d/.42)*(.35 + .75*flow);
  return light(k*front);
}
void main(){
  float s = P.x, on = ramp(uHead, uHead - 16.0, s)*ramp(uTail - 2.0, uTail + 20.0, s);
  if (on <= 0.0) discard;
  vec4 a = strand(s, P.y, 0.0, uV), b = strand(s, P.y, 3.14159, uM);
  float tip = exp(-(uHead - s)*(uHead - s)/90.0)*exp(-P.y*P.y/26.0);
  gl_FragColor = (a + b*(1.0 - a.a*.5) + light(mix(uV, vec3(1.0), .6)*tip*1.2))*on*uGlow;
}`;
  // The hit: a band that leaves as a wound, turns over once and arrives as healing.
  const BAND = HEAD + `
uniform float uL, uHead, uTail, uTurn, uSize1, uFlash; uniform vec3 uHarm, uM;
void main(){
  float s = P.x, v = P.y, on = ramp(uHead + 1.0, uHead - 26.0, s)*ramp(uTail - 4.0, uTail + 34.0, s);
  if (on <= 0.0) discard;
  float f = sat((s - uTurn*uL)/(uL*.20 + 16.0) + .5), a = 3.14159*f*f*(3.0 - 2.0*f), face = cos(a), wide = max(abs(face), .10);
  float slow = tex(vec2(s*.0065 - uT*.55, .2)).r, w0 = (5.2 + 6.4*uSize1)*sqrt(on)*(.86 + .5*slow);
  vec4 c;
  float edgeOn = 1.0 - smoothstep(.0, .55, abs(face));
  if (face > 0.0) {
    // harm: torn, with barbs that trail behind on both sides
    float side = step(0.0, v), at = s*.031 - uT*2.5 + side*.47 + abs(v)*.030, tooth = fract(at), tall = .35 + .75*tex(vec2(floor(at)*.37, .2 + side*.5)).g;
    float n = tex(vec2(s*.010 - uT*1.3, .3*side)).r, w = w0*wide*(.48 + 1.15*tall*pow(tooth, 2.4) + .22*(n - .5)), d = abs(v)/max(w, .3);
    float body = ramp(1.0, .70, d), cut = tex(vec2(s*.013 - uT*1.9, v*.040/wide + .2)).r, vein = tex(vec2(s*.030 - uT*3.2, v*.06/wide)).g;
    vec3 k = mix(uHarm*.16, uHarm, sat(1.18 - d*.95 + (cut - .5)*1.5));
    k += mix(uHarm, vec3(1.0), .74)*exp(-d*d*10.0)*(.35 + 1.1*vein);
    k *= .5 + .5*wide + edgeOn*.7;
    c = vec4(k, 1.0)*body;
    c = lay(light(uHarm*exp(-max(0.0, abs(v) - w0*wide*.5)/4.6)*.42), c);
  } else {
    // healing: whole and smooth, folds of silk that run along it
    float w = w0*wide*(.98 + .16*sin(s*.045 - uT*5.0)), q = v/max(w, .3), d = abs(q);
    float n = tex(vec2(s*.0046 - uT*.52, q*.060 + .5)).r, body = ramp(1.0, .88, d), fold = sin((q*1.25 + n*4.2 + s*.010 - uT*.7)*3.14159);
    vec3 k = mix(vec3(.01,.22,.17), uM*.88, sat(.50 + .50*fold - d*d*.22));
    k += mix(uM, vec3(1.0,1.0,.86), .78)*pow(sat(fold), 9.0)*.62;
    k += uM*pow(d, 7.0)*.55 + vec3(1.0,.97,.78)*exp(-d*d*8.0)*.26;
    k *= .5 + .5*wide + edgeOn*.8;
    c = vec4(k, 1.0)*body*.97;
    c = lay(light(uM*exp(-max(0.0, abs(v) - w*.75)/5.4)*.40), c);
  }
  c.rgb += c.a*vec3(1.0)*edgeOn*.55 + c.a*uFlash*.5;
  gl_FragColor = c*ramp(0.0, .35, on);
}`;
  // Where it turns: two arms, violet and mint, as in the word MINDGAMED.
  const WHIRL = HEAD + `
uniform float uOn, uSpin; uniform vec3 uV, uM;
void main(){
  float r = length(P)/30.0; if (r >= 1.0) discard;
  float a = atan(P.y, P.x) + log(r + .06)*3.1 + uSpin, fade = ramp(1.0, .45, r)*ramp(.04, .24, r);
  float one = pow(sat(.5 + .5*cos(a*1.0)), 9.0), two = pow(sat(.5 + .5*cos(a*1.0 + 3.14159)), 9.0);
  gl_FragColor = light((uV*one*1.15 + uM*two*.75)*fade*uOn);
}`;
  // The heal as a page: x runs from its hinge to its outer edge, y from top to bottom. uFace is 1 while it
  // lies open to the right as healing and -1 when it lies on the health with its other side up.
  const PAGE = HEAD + `
uniform float uLong, uFace, uGone, uHeat, uLift; uniform vec3 uM, uV;
void main(){
  float x = P.x, y = P.y, s = x*uLong, far = 1.0 - x;
  float n = tex(vec2(s*.014 - uT*.42, y*.10 + uT*.10)).g, m = tex(vec2(s*.006 + uT*.2, y*.05)).r;
  vec3 k; float a;
  if (uFace > 0.0) {
    float rise = tex(vec2(s*.030, y*.16 + uT*.55)).g, line = pow(1.0 - abs(n - .5)*2.0, 7.0);
    k = mix(vec3(.02,.36,.20), uM, sat(.42 + (n - .5)*1.1 + (m - .5)*.6 - y*.20));
    k += mix(uM, vec3(1.0), .7)*line*.6 + vec3(1.0,1.0,.85)*pow(rise, 8.0)*2.2;
    a = .94;
  } else {
    // the other side: raw red over black, with cracks that glow
    float torn = tex(vec2(s*.0105 + uT*.03, y*.075)).r, crack = pow(1.0 - abs(fract(torn*3.1 + m*.7) - .5)*2.0, 7.0);
    k = mix(vec3(.075,.0,.022), vec3(.74,.045,.095), sat((n - .30)*1.7));
    k += vec3(1.0,.42,.30)*crack*.95;
    a = 1.0;
  }
  k *= .42 + .75*abs(uFace) ;
  k += mix(uFace > 0.0 ? uM : vec3(1.0,.22,.20), vec3(1.0), .55)*exp(-far*uLong/1.7)*1.25*(1.0 - step(.001, uGone)) + vec3(.9,.85,1.0)*uLift*.16;   // its outer edge shines
  k += mix(vec3(1.0,.62,.55), vec3(.92,.82,1.0), step(0.0, uFace))*uHeat;
  float hold = 1.0;
  if (uGone > 0.0) {
    float rot = tex(vec2(s*.018 + .3, y*.10)).g*.62 + tex(vec2(s*.045, y*.22)).r*.38;
    hold = ramp(-.05, .07, rot + (1.0 - x)*.28 - uGone*1.36);
    k += vec3(1.0,.36,.24)*bell((hold - .45)*3.2)*1.5*step(.001, hold);
  }
  gl_FragColor = vec4(k, 1.0)*a*hold;
}`;

  const inside = share => clamp(share, 0.015, 0.985);
  const share = bar => clamp((parseFloat(bar.querySelector(".bar-fill:not(.absorb)").style.width) || 0) / 100);
  // ---- the bar inside out ------------------------------------------------------------------
  // By bar, for as long as the champion is Mindgamed and until the bar has turned back. A card that shows its back, a
  // hidden tab or a scrolled page only ends the drawing, and stage.keep() brings it back as it was, without the strands.
  const worn = new Map();
  const CAST = { reach: 0.3, fold: 0.26, done: 0.98, loose: 1.02, end: 1.4 }, BACK = 0.62;
  function wear({ bar, card, from, fromCard, now }) {
    let w = worn.get(bar);
    if (!w) worn.set(bar, (w = { bar, card, act: null, back: null, busy: 0 }));
    w.back = null;
    stage.keep("mind " + card.id, card, late => (w.act?.alive ? w.act : start(w, late ? {} : { from, fromCard }, late)), now);
  }
  function start(w, { from, fromCard }, now) {
    const { bar, card } = w;
    if (from && !stage.tools.seen(from)) from = null; // the bar turns also when the Priest's card shows its back
    Object.assign(w, { level: share(bar), dim: 1 });
    const act = stage.add({
      cards: from ? [card, fromCard] : [card], secs: Infinity, z: 0,
      over() { w.act = null; if (w.back !== null) worn.delete(bar); stage.drop(bar); bar.classList.remove("mind-turned"); },
      paint(s, t, dt) {
        if (!s.seen(bar)) return void (w.back !== null && this.stop());
        const b = s.box(bar), u = s.unit(bar), W = b.w / u, cast = now ? 9 : t;
        w.level += (share(bar) - w.level) * (1 - Math.exp(-dt * 15));
        // Another effect on this bar shows through the lining.
        const other = bar.classList.contains("bar-fx") && !w.busy;
        w.dim += ((other ? 0.45 : 1) - w.dim) * (1 - Math.exp(-dt * 12));
        let fold, passed, glow;
        if (w.back === null) {
          passed = ease(seg(cast, CAST.fold, CAST.done));
          fold = mix(W + ROLL * 1.6, -ROLL * 1.6, passed);
          glow = seg(cast, CAST.fold, CAST.fold + 0.2) * mix(1, 0.34, ease(seg(cast, 0.95, 1.6)));
        } else {
          if (!w.busy || w.back > 0) w.back += dt;
          passed = 1 - ease(seg(w.back, 0, BACK));
          fold = mix(W + ROLL * 1.6, -ROLL * 1.6, passed);
          glow = 0.34 * passed + 0.5 * Math.sin(Math.PI * seg(w.back, 0, BACK));
          if (w.back > BACK + 0.05) return this.stop();
        }
        w.fold = fold;
        const point = [b.x + clamp(fold, 0, W) * u, b.y + b.h / 2];
        s.rim(card, point, u, { head: passed, glow: glow * 0.95, far: 0.55, tint: VIOLET });
        const lay = bar.querySelector(".absorb"), left = (parseFloat(lay?.style.left) || 0) / 100, size = (parseFloat(lay?.style.width) || 0) / 100;
        s.draw(s.program("mg-lining", FLAT, LINING), {
          uW: W, uX: w.level * W, uFold: fold, uR: ROLL, uDim: w.dim, uShield: size > 0 ? [left * W, (left + size) * W] : [-9, -9], uV: VIOLET, uM: MINT,
        }, s.plate(b, u, -16, -12, W + 16, 30), 4);
        // The number turns with it, and comes out the right way round.
        const at = seg((1 - passed) * W, W * 0.24, W * 0.76), dir = passed > 0 && passed < 1 ? Math.cos(2 * Math.PI * at) : 1;
        s.face(bar, Math.abs(dir) < 0.08 ? 0.08 : dir);
        // The strands that pull it.
        if (!from || cast > CAST.end || !s.seen(from)) return;
        const o = s.box(from), pull = clamp(fold / W, 0.02, 0.98);
        const path = s.route(o, o.x + o.w * inside(share(from)), b, b.x + b.w * pull, u, p => 7 * Math.sin(p * 9 - t * 15) * u);
        const { data, count, length } = s.ribbon(path, 22, s.thick(o, b, u));
        s.draw(s.program("mg-strands", FLAT, STRANDS), {
          uL: length, uHead: out(seg(t, 0, CAST.reach)) * (length + 18), uTail: inn(seg(t, CAST.done - 0.12, CAST.end)) * (length + 40) - 20, uGlow: 1, uV: VIOLET, uM: MINT,
        }, data, count);
      },
    });
    if (!act) return null;
    w.act = act; stage.lift(bar); bar.classList.add("mind-turned");
    return act;
  }
  function bare(bar, now) {
    const w = worn.get(bar);
    if (!w) return;
    stage.free("mind " + w.card.id);
    w.back ??= 0;
    if (!w.act) worn.delete(bar); else if (now) w.act.stop();
  }

  // ---- their hit heals ---------------------------------------------------------------------
  function flip({ bar, card, to, toCard, amount, max, school }) {
    let landed = null, bits = null, goal = share(to);
    const w = worn.get(bar);
    if (w) w.busy++;
    const size = clamp((amount / max) * 3.1, 0.12, 1), harm = HARM[school] || HARM.none, done = {};
    const once = (name, does) => { if (!done[name]) { done[name] = true; does(); } };
    const act = stage.add({
      cards: [card, toCard], secs: 6, z: 2,
      over() { if (w) w.busy--; },
      paint(s, t, dt) {
        if (!s.seen(bar) || !s.seen(to)) return act.stop();
        const a = s.box(bar), b = s.box(to), u = s.unit(bar); bits ||= stage.swarm(u);
        const l = landed === null ? 0 : (landed += dt);
        if (l > 0.95) return act.stop();
        goal += (share(to) - goal) * (1 - Math.exp(-dt * 11)); // The band follows the end of the health as it grows.
        const ax = a.x + a.w * inside(share(bar)), bx = b.x + b.w * inside(goal);
        const path = s.route(a, ax, b, bx, u, p => (4 * Math.sin(p * 8 - t * 9) + 2.2 * Math.sin(p * 15 - t * 14)) * u), n = path.length - 1;
        const { data, count, length } = s.ribbon(path, 23, s.thick(a, b, u)), mid = path[Math.round(n * 0.5)];
        // It waits in front of the bar until the log gets to the number.
        const head = landed === null ? mix(0, 0.93, ease(seg(t, 0.02, 0.6))) : mix(0.93, 1.25, seg(l, 0, 0.09)), tail = landed === null ? -0.1 : inn(seg(l, 0.03, 0.56)) * 1.3 - 0.1;
        const turned = seg(t, 0.2, 0.42) * (1 - ease(seg(l, 0.28, 0.62)));
        if (turned > 0.01) s.draw(s.program("mg-whirl", FLAT, WHIRL), { uOn: turned * 0.95, uSpin: -t * 7.5, uV: VIOLET, uM: MINT }, s.disc(mid, 30, s.thick(a, b, u)), 4);
        s.draw(s.program("mg-band", FLAT, BAND), {
          uL: length, uHead: head * length, uTail: tail * length, uTurn: 0.5, uSize1: size, uFlash: landed === null ? 0 : Math.exp(-l * 11), uHarm: harm, uM: MINT,
        }, data, count);
        // Torn off at one end, sparks where it turns, light where it lands.
        once("tear", () => bits.toss(Math.round(8 + 12 * size), path[1], { speed: 150, color: harm, kind: 2, life: 0.45, lift: 30 }));
        if (t > 0.3) once("turn", () => { bits.toss(10, mid, { speed: 90, color: [0.8, 0.7, 1], life: 0.4 }); bits.toss(9, mid, { speed: 110, color: [0.7, 1, 0.85], life: 0.45 }); });
        if (landed !== null) once("land", () => { bits.toss(Math.round(8 + 16 * size), path[n], { speed: 95, color: [0.55, 1, 0.78], life: 0.6, lift: 46, fall: -40 }); });
        bits.fly(dt);
      },
    });
    if (!act && w) w.busy--;
    return act && { land() { landed ??= 0.0001; }, stop: act.stop };
  }

  // ---- their heal hurts --------------------------------------------------------------------
  function twist({ bar, card, amount, hp, max }) {
    let landed = null, bits = null;
    const w = worn.get(bar), done = {}, once = (name, does) => { if (!done[name]) { done[name] = true; does(); } };
    if (w) w.busy++;
    stage.lift(bar);
    const act = stage.add({
      cards: [card], secs: 6, z: 1,
      over() { if (w) w.busy--; stage.drop(bar); },
      paint(s, t, dt) {
        if (!s.seen(bar)) return act.stop();
        const b = s.box(bar), u = s.unit(bar), W = b.w / u; bits ||= stage.swarm(u);
        const l = landed === null ? 0 : (landed += dt);
        if (l > 0.95) return act.stop();
        const long = Math.max(5, (amount / max) * W), hinge = clamp(hp / max) * W;
        // It swells to its full length, stands up, and falls to the other side with the number.
        const grown = out(seg(t, 0, 0.34)), fall = landed === null ? 0.80 * ease(seg(t, 0.34, 0.72)) : mix(0.80, 1, inn(seg(l, 0, 0.07))), angle = Math.PI * fall;
        const face = Math.cos(angle), high = Math.sin(angle), reach = long * grown * face, columns = 14, rows = [];
        for (let i = 0; i <= columns; i++) {
          // Nearer to the eye it looks larger. The page bends a little while it moves.
          const p = i / columns, bend = Math.sin(Math.PI * p) * high * 0.16, z = high * p * long * grown, near = 1 + Math.min(z, 46) * 0.0185, x = hinge + reach * p * (1 + z * 0.0035) + bend * long * (face > 0 ? 1 : -1) * 0.25;
          const half = 9 * near, y = 9 - Math.min(z, 46) * 0.05;
          for (const side of [-1, 1]) rows.push(b.x + x * u, b.y + (y + side * half) * u, p, side);
        }
        const heat = landed === null ? 0 : 1.15 * Math.exp(-l * 13), gone = seg(l, 0.10, 0.74);
        if (high > 0.05) { // its shadow on the bar
          const wide = Math.abs(reach) * 0.9 + 3, x0 = Math.min(hinge, hinge + reach * 0.9);
          s.draw(s.program("mg-shade", FLAT, SHADE), { uA: 0.5 * high, uW: wide }, s.plate(b, u, x0 - 4, 0, x0 + wide + 4, 18).map((v, i) => (i % 4 === 2 ? v - x0 : v)), 4);
        }
        s.draw(s.program("mg-page", FLAT, PAGE), { uLong: long, uFace: face, uGone: gone, uHeat: heat, uLift: high, uM: MINT, uV: VIOLET }, new Float32Array(rows), rows.length / 4);
        const tip = [b.x + (hinge + reach) * u, b.y + b.h / 2];
        if (t < 0.34 && Math.random() < 0.7) bits.toss(1, [b.x + (hinge + reach * Math.random()) * u, b.y + b.h * Math.random()], { speed: 14, color: [0.6, 1, 0.78], life: 0.6, lift: 26, fall: -40 });
        if (t > 0.52) once("over", () => bits.toss(12, tip, { speed: 80, color: [0.72, 0.5, 1], life: 0.4 }));
        if (landed !== null && l > 0.05) once("slam", () => {
          for (let i = 0; i < 5; i++) bits.toss(Math.round(4 + long * 0.08), [b.x + (hinge - long * (i + 0.5) / 5) * u, b.y + b.h / 2], { speed: 170, color: i % 2 ? [0.62, 0.34, 1] : [1, 0.2, 0.18], kind: 2, life: 0.5, lift: 70, spread: 12 });
          bits.toss(8, tip, { speed: 60, color: [0.6, 0.08, 0.16], kind: 3, life: 0.7, spread: 16, size: 1.3 });
        });
        bits.fly(dt);
      },
    });
    if (!act) { if (w) w.busy--; stage.drop(bar); return null; }
    return { land() { landed ??= 0.0001; }, stop: act.stop };
  }
  const SHADE = HEAD + `
uniform float uA, uW;
void main(){ gl_FragColor = vec4(0.0, 0.0, 0.0, uA*ramp(-4.0, 5.0, P.x)*ramp(uW + 4.0, uW - 5.0, P.x)); }`;

  // ---- on the bars themselves ----------------------------------------------------------------
  const { field, place, ramp: colors, shine, rgba, soft, noise, ridge, veil, settle } = barFx.kit;
  let LEAF;
  // The healing where it lands: smooth lines that run along the bar, bright at the front.
  barFx.add("mindmend", {
    secs: 1.05, room: [0, 0.34],
    edge: (t, e) => (t < 0.52 ? e.x0 : e.x1),
    draw(c, t, e) {
      LEAF ||= colors([[0, "#04301f"], [0.28, "#0c7a4a"], [0.52, "#2fdc8c"], [0.74, "#a4ffd2"], [0.9, "#f1ffe9"], [1, "#ffffff"]]);
      const { u, x0, x1, span, S } = place(e), front = mix(x0 - 2, x1 + 5, out(seg(t, 0, 0.36)));
      field(c, e, [Math.max(0, x0 - 14) * u, 0, Math.min(e.w, (x1 + 1) * u), e.h], (x, y) => {
        const d = front - x + (soft(y * 6 + S, t * 40) - 0.5) * 6;
        if (d < 0 || x > x1 + 0.6) return 0;
        const flow = noise(x * 1.1 - t * 64 + 8 * soft(x * 1.4, y * 2 + S), y * 5.2 + S), line = ridge(flow, 7);
        if (x < x0 - 0.6) return e.still ? 0 : veil(rgba(150, 255, 205), line * 0.8 * Math.exp((x - x0) / 7) * (1 - ease(seg(t, 0.3, 0.7))));
        const at = (x - x0) / span, col = shine(LEAF(0.34 + 0.34 * (flow - 0.5) + 0.44 * Math.exp(-d / 7) + (1 - y / 18) * 0.14), rgba(240, 255, 236), line * 0.55);
        return settle(e, col, x, y, ease(seg(t, 0.44 + 0.16 * at, 0.8 + 0.18 * at)));
      }, { bloom: 0.55 * (1 - ease(seg(t, 0.4, 0.8))), px: 16000, key: 150 });
    },
  });
  // The page on the canvas covers the health that is lost, so the bar only gives way under it.
  barFx.add("twistdraw", { secs: 0.7, edge: (t, e) => (t < 0.06 ? e.x0 : e.x1), draw() {}, move(t, e) {
    const s = t - 0.05, k = s < 0 ? 0 : Math.exp(-8 * s) * (0.5 + 0.5 * e.pow);
    return { x: -5.2 * k * Math.cos(s * 52) * Math.min(1, s * 40), y: 1.6 * k * Math.sin(s * 41), number: 1 + 0.3 * k * Math.min(1, s * 26) };
  } });
  if (window.barEffects) { barEffects.special.healing.mindgames = ["mindmend"]; barEffects.damage.twist = ["twistdraw", "twistdraw"]; }

  stage.warm(["frame", FLAT, stage.tools.FRAME], ["mg-lining", FLAT, LINING], ["mg-strands", FLAT, STRANDS], ["mg-band", FLAT, BAND], ["mg-whirl", FLAT, WHIRL], ["mg-page", FLAT, PAGE], ["mg-shade", FLAT, SHADE]);
  window.mindgames = { wear, bare, flip, twist, turned: bar => worn.has(bar) };
})();
