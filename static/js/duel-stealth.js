// Stealth: thin smoke lies over a Rogue's or Druid's whole box for as long as nobody can see them.
//
//   smokeVeil.wear({ card, now })   the champion is stealthed: smoke bursts up from the foot of the box, closes round it
//                                   and thins out to a veil that drifts slowly. now skips the burst
//   smokeVeil.bare(card, now)       seen again: the veil tears and blows off. now takes it away at once
//
// All text stays readable through it: it is thinner over the bars and the status word, and never thick. It lies round
// the box, not on its front, so the card turns in it and its back is in smoke as well.
(() => {
  const { fxStage: stage } = window;
  if (!stage) return;
  const { FLAT, HEAD, CLEAR, FOG, clamp, seg, ease, out, inn, mix } = stage.tools;
  const RISE = 1.5, LIFT = 1.3; // seconds until it lies still, and until it is gone

  const VEIL = HEAD + CLEAR + FOG + `
uniform vec2 uS; uniform float uAge, uGrow, uBurst, uGone, uBack;
void main(){
  vec2 p = P; float L = uS.x, H = uS.y, in1 = min(min(p.x, L - p.x), min(p.y, H - p.y));
  // two layers that drift past each other, slowly. Leaving, the smoke is drawn up and to the side.
  vec2 pull = vec2(uGone*uGone*46.0, uGone*uGone*34.0 + uBurst*26.0);
  float far = fog(p*.74 + vec2(-uAge*4.2 + 71.0, 19.0) - pull*.6, uAge*.75, uAge*1.6), near = fog(p + vec2(uAge*6.0, 0.0) - pull, uAge, uAge*3.4), over = fog(p + vec2(uAge*6.0 - 10.0, -15.0) - pull, uAge, uAge*3.4);
  // it lies a little over the frame, with a ragged rim
  float rim = ramp(-21.0, 5.0, in1 + (near - .5)*26.0), edge = ramp(46.0, -4.0, in1), low = ramp(.25, 1.05, p.y/H);
  float dens = ramp(.20, .74, near)*.74 + ramp(.20, .78, far)*.46;
  dens = dens*(.84 + .40*edge + .24*low) + uBurst*(.30 + .55*near);
  // coming: from the foot of the box, up and out. Going: it tears where it is thinnest.
  vec2 c0 = (p - vec2(L*.5, H*1.02))/vec2(L*.72, H*1.12); float front = uGrow*1.55 - .12 + (near - .5)*.55;
  dens *= ramp(front, front - .38, length(c0))*ramp(uGone*1.35 - .42, uGone*1.35 + .04, near*.75 + far*.25)*rim;
  // lit from above, on the left. Cold grey, darker where it is thick from below.
  float shade = sat(.50 + (near - over)*1.10 + (near - .5)*.42 - .10*low);
  // Its body is a dark grey, still lighter than the box; what shows it is the light along its upper edges.
  vec3 c = mix(vec3(.100,.103,.122), vec3(.345,.355,.390), ramp(.12, .92, shade));
  c += vec3(.66,.68,.74)*pow(ramp(.60, 1.02, shade), 1.8)*.24 + vec3(.80,.83,.92)*pow(sat(1.0 - abs(near - .56)*5.2), 5.0)*.07;
  // thinner over the text, thicker toward the frame
  float al = min(dens*.80, .86)*mix(.72, 1.0, max(ramp(30.0, 2.0, in1), uBurst*.7))*mix(mix(.46, .80, uBack), 1.0, open(p, 14.0));
  // and the box itself lies in shadow
  vec4 dark = vec4(vec3(.010,.011,.018), 1.0)*.12*ramp(-2.0, 10.0, in1)*uGrow*(1.0 - uGone)*open(p, 10.0);
  // On the box the smoke hides less than it shows, so that the words behind it keep their color.
  gl_FragColor = lay(dark, vec4(c*al, al*mix(1.0, .60, ramp(0.0, 14.0, in1))));
}`;

  const boxes = new Map(); // by card
  function wear({ card, now }) {
    let one = boxes.get(card);
    if (!one) boxes.set(card, (one = { card, seed: Math.random() }));
    stage.keep("stealth " + card.id, card, late => start(one, late), now, true);
  }
  function start(one, late) {
    const { card } = one, bars = [...card.querySelectorAll(".bar-container")];
    let up = false, end = null, clock = 40 * one.seed;
    const numbers = on => { if (on !== up) { up = on; bars.forEach(on ? stage.lift : stage.drop); } };
    const act = stage.add({
      cards: [card], on: card, secs: Infinity, z: 0.5, margin: 34, both: true,
      over() { numbers(false); if (one.act === this) one.act = null; },
      paint(s, t, dt) {
        const c = s.shell(card), u = s.unit(bars[0]), w = c.w / u, h = c.h / u, over = s.turned(card), back = ease(over), clear = s.clear(card, c, u, true);
        numbers(!over && s.seen(bars[0]));
        // On the back the list is all text, so it is evenly thin there.
        if (over) for (const k of [0, 4, 8]) [12, 12, w - 12, h - 12].forEach((v, i) => { clear[k + i] = mix(clear[k + i], v, back); });
        const age = late ? 9 : t;
        if (end !== null) end += dt;
        // The first puff moves fast, then it only drifts.
        clock += dt * (1 + 5 * Math.exp(-age * 2.6) + (end === null ? 0 : 2.5));
        const gone = end === null ? 0 : seg(end, 0, LIFT);
        if (gone >= 1) return this.stop();
        s.draw(s.program("st-veil", FLAT, VEIL), {
          uS: [w, h], uClear: clear, uAge: clock, uSeed: one.seed, uZoom: clamp(235 / w, 0.62, 1), uGrow: out(seg(age, 0, 1)), uBurst: (1 - ease(seg(age, 0.25, RISE))) * 0.85, uGone: ease(gone), uBack: back,
        }, s.plate(c, u, -24, -24, w + 24, h + 24), 4);
        this.calm = age > RISE && end === null && over % 1 === 0;
      },
    });
    if (!act) return null;
    one.act = act;
    one.end = () => { end ??= 0; one.act = null; act.calm = false; };
    return act;
  }
  function bare(card, now) {
    const one = boxes.get(card);
    if (!one) return;
    boxes.delete(card);
    const act = stage.free("stealth " + card.id);
    if (now) act?.stop(); else if (act) one.end();
  }

  stage.warm(["st-veil", FLAT, VEIL]);
  window.smokeVeil = { wear, bare, worn: card => boxes.has(card) };
})();
