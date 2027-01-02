// Shadowfiend: a shadow crawls out from under the Priest's box, pools where the pet will be, draws together, and a rip opens along
// it from inside until the pet stands in it. What is left of it drips and smokes off the frame. In WoW it is a thing of black smoke that "crawls through the shadows".
(() => {
  const { petSummons: pets, fxStage: stage } = window;
  if (!pets || !stage) return;
  const { FLAT, HEAD, CLEAR, FOG, seg, ease, out, inn, mix } = stage.tools, { plate, unif, ring, at, SMOKE } = pets.kit;
  const LAND = 0.80, SECS = 2.25; // when it is torn open, and until the last of it is gone

  const INK = HEAD + CLEAR + FOG + SMOKE + `
uniform vec2 uS, uWay; uniform float uAge, uCrawl, uTail, uKnot, uPush, uHole, uWorn;
void main(){
  vec2 c = uS*.5, d0 = P - c, side = vec2(-uWay.y, uWay.x);
  // what flies apart is the same shadow, seen from farther and farther away
  vec2 p = c + d0/(1.0 + uPush), q = vec2(dot(p - c, uWay), dot(p - c, side));
  float L = dot(uS, abs(uWay))*.5, A = dot(uS, abs(side))*.5;                                    // half of the place, along and across
  // smoke, drawn out long in the way that it crawls
  vec2 s = vec2(q.x*mix(.34, .72, uCrawl) - uAge*52.0, q.y*1.25); vec2 f = puff(s, uAge*3.0, 0.0), m = puff(d0*1.55 + 83.0, uAge*4.0, uAge*14.0);
  float n = f.x, e1 = (n - .47), e2 = (m.x - .48);
  // fingers of it run ahead, the body follows
  float ahead = -L - 30.0 + uCrawl*(2.0*L + 68.0) + e1*mix(190.0, 70.0, uCrawl) - q.x;
  float wide = mix(A*.34, A + 15.0, ramp(-L - 26.0, -L*.1, q.x)*ramp(.05, .85, uCrawl)) - 9.0*uKnot + e1*46.0 + e2*40.0 - abs(q.y);
  float far = L + 15.0 - 9.0*uKnot + e1*34.0 + e2*44.0 - q.x, tail = q.x + L + 32.0 - uTail*42.0 + e1*60.0;
  float d = min(min(ahead, wide), min(far, tail));
  // a rip runs along it from the middle, its lips drawn apart, with strands across
  float x = d0.x/(uS.x*.5 + 12.0), bend = (tex(vec2(P.x*.0042 + uSeed, .2)).r - .5)*42.0 - d0.x*.13, jag = bend + (tex(vec2(P.x*.021 + uSeed, .6)).r - .5)*11.0 + (tex(vec2(P.x*.052, .8)).g - .5)*3.0, y = d0.y - jag*(1.0 - .6*uHole);
  float rag = mix(.5, tex(vec2(P.x*.021 + uSeed, .35 + sign(y)*.1)).r*.75 + tex(vec2(P.x*.060, .5 + sign(y)*.2)).g*.25, .40), along = 1.0 - ramp(uKnot*1.5 - .55, uKnot*1.5 - .05, abs(x));
  float gape = uKnot*uKnot*8.5*sqrt(max(0.0, 1.0 - x*x*.9))*along + uHole*(uS.y*.62 + 34.0), lips = abs(y) - gape*(.35 + 1.25*rag) + 1.0 + ((m.x - .5)*50.0 + (n - .5)*34.0)*uHole;
  float torn = step(.001, uKnot); d = mix(d, min(d, lips*mix(1.0, .8, uHole)), torn) - uWorn*(6.0 + 64.0*(1.0 - m.x));
  float body = ramp(-5.0, 6.0, d), soft = 1.0 + 9.0*uHole, hard = ramp(-soft, soft, lips);
  body = min(body, mix(1.0, hard, torn*(1.0 - uWorn*.8)));
  // black, with cold violet light along the tops of its billows
  float l = mix(f.y, m.y, .45); vec3 k = mix(vec3(.010,.006,.024), vec3(.105,.070,.215), ramp(.25, .95, l)) + vec3(.48,.38,.95)*pow(ramp(.56, 1.0, l), 2.2)*.42;
  k *= 1.0 - .45*uKnot;
  vec4 o = vec4(k, 1.0)*body*.985;
  // the light goes out around it, and its edge smoulders
  float halo = ramp(-34.0, 2.0, d)*(1.0 - body), rim = bell((d - .5)/4.2);
  o = lay(vec4(vec3(.008,.004,.020), 1.0)*halo*.55*(1.0 - uWorn), o);
  o += light(vec3(.42,.31,1.0)*rim*(.16 + .75*ramp(.42, .72, m.x))*(1.0 - .75*uWorn)*.85);
  // what shines out of the rip
  float deep = ramp(0.0, 5.0, -lips), glow = (.35*exp(-max(lips, 0.0)/2.2) + .75*exp(-abs(d0.y - bend*(1.0 - .6*uHole))/(4.0 + 9.0*uKnot)))*(.35 + 1.3*m.x)*torn*along*(1.0 - ramp(0.0, .30, uHole));
  float held = ramp(-2.0, 16.0, min(min(ahead, wide), min(far, tail))); glow *= held;
  vec3 hot = vec3(.50,.36,1.15)*(glow*(.35 + 1.15*uKnot)) + vec3(.95,.90,1.0)*(1.0 - hard)*torn*along*(1.0 - ramp(0.0, .16, uHole))*1.3*held;
  hot += vec3(.62,.50,1.2)*bell(lips/(1.3 + 3.0*uHole))*torn*(1.0 - uWorn)*(.35 + .65*along)*mix(1.0, .10, ramp(.2, .7, uHole))*ramp(-8.0, 8.0, d + 9.0);
  gl_FragColor = o + light(1.0 - exp(-hot*1.5));
}`;
  // What still hangs on the frame: it runs down from the lower edge and smokes off the upper one.
  const DREGS = HEAD + CLEAR + FOG + SMOKE + `
uniform vec2 uS; uniform float uAge, uLeft, uFlash;
void main(){
  vec2 p = P, o = max(max(-p, p - uS), 0.0), i = min(p, uS - p); float away = length(o), in1 = min(i.x, i.y), inside = step(0.0, in1);
  vec2 s = puff(p*1.35, uAge*5.0, uAge*44.0);
  float top = max(-p.y, 0.0), reach = mix(7.0, 30.0, step(.01, top))*(.35 + .65*uLeft), near = inside > .5 ? exp(-in1/4.5) : exp(-away/reach);
  float d = near*1.05 + (s.x - .5)*1.7 - (1.10 - .70*uLeft), smoke = ramp(0.0, .50, d)*ramp(0.0, .25, uLeft);
  vec3 c0 = mix(vec3(.014,.008,.032), vec3(.15,.105,.29), ramp(.3, 1.0, s.y)) + vec3(.42,.34,.85)*pow(ramp(.60, 1.0, s.y), 2.0)*.34;
  vec4 c = vec4(c0, 1.0)*smoke*.86;
  // drops: run down under the box and fall off
  float x = p.x/9.0, j = floor(x), h = fract(sin(j*127.1 + uSeed*311.0)*43758.5453), h2 = fract(h*57.31), below = p.y - uS.y + 2.0, here = step(.55, h2)*step(6.0, p.x)*step(p.x, uS.x - 6.0);
  float run = (7.0 + 24.0*h*h)*(1.0 - exp(-uAge*2.8)), wide = mix(2.3, .7, sat(below/max(run, 1.0))), cx = (x - j - .5)*9.0 + (h2 - .78)*9.0, fall = run + 130.0*pow(max(uAge - .35 - .5*h, 0.0), 2.0);
  float drop = max(ramp(wide + .5, wide - .5, abs(cx))*step(-3.0, below)*ramp(run, run - 2.0, below)*ramp(.05, .5, uLeft), ramp(1.9, 1.0, length(vec2(cx, (below - fall)*.62))))*here*ramp(0.0, .2, uLeft);
  c = lay(c, vec4(vec3(.022,.012,.050) + vec3(.50,.42,.95)*.42*bell((cx + .7)/.55), 1.0)*drop*.96);
  c += light(vec3(.46,.35,1.05)*exp(-abs(inside > .5 ? in1 : away)/1.7)*uLeft*uLeft*.55*(.5 + .9*s.x));
  c *= mix(0.0, 1.0, max(open(p, 6.0), 1.0 - inside));
  gl_FragColor = lay(c, light(vec3(.72,.62,1.0)*uFlash*(.22 + .55*exp(-away/16.0))*ramp(44.0, 0.0, away)));
}`;

  pets.add("Shadowfiend", {
    secs: SECS, land: LAND, hold: LAND + 0.35, open: 0.26,
    shaders: [["ps-ink", FLAT, INK], ["ps-dregs", FLAT, DREGS]],
    pose({ t, way, narrow }) {
      const a = t - LAND;
      if (a < 0) return { show: 0 };
      const blow = Math.exp(-a * 9), sway = ring(a, 62, 7.5);
      // thrown out of the dark toward the eye, and it settles hard
      return { show: 1, size: 1 + (narrow ? 0.07 : 0.17) * blow * Math.cos(a * 16), rz: 1.7 * ring(a, 41, 8), x: -way[0] * 3 * sway, y: 2.6 * ring(a, 71, 8) + way[1] * 2 * sway, shake: [0, 0] };
    },
    paint(k) {
      const { s, t, dt, u, mem, w, h } = k, a = t - LAND;
      mem.bits ||= stage.swarm(u);
      const crawl = ease(seg(t, -0.06, 0.52)), knot = a < 0 ? seg(t, 0.52, LAND) : 1, push = a < 0 ? 0 : 0.62 * out(seg(a, 0, 0.42)), hole = a < 0 ? 0 : out(seg(a, 0, 0.34)), worn = a < 0 ? 0 : ease(seg(a, 0.06, 0.55));
      if (a >= 0) s.draw(s.program("ps-dregs", FLAT, DREGS), { ...unif(k), uAge: a, uLeft: 1 - ease(seg(a, 0.30, SECS - LAND)), uFlash: Math.exp(-a * 17) * (a < 0.4 ? 1 : 0) }, plate(k, 46, 60, 46, 52), 4);
      if (worn < 1) s.draw(s.program("ps-ink", FLAT, INK), { ...unif(k), uCrawl: crawl, uTail: ease(seg(t, 0.42, LAND)), uKnot: knot, uPush: push, uHole: hole, uWorn: worn }, plate(k, 92, 70), 4);
      // Rags of it and a few sparks of its light fly off.
      if (a >= 0 && !mem.torn) {
        mem.torn = true;
        for (let i = 0; i < 26; i++) { const e = Math.random() * 6.283, x = w / 2 + Math.cos(e) * w * 0.46, y = h / 2 + Math.sin(e) * h * 0.46; mem.bits.toss(1, at(k, x, y), { speed: 250, aim: Math.atan2(Math.sin(e) * h, Math.cos(e) * w), wide: 0.5, color: [0.045, 0.022, 0.1], kind: 3, life: 0.85, lift: 14, size: 1.5 }); }
        mem.bits.toss(20, at(k, w / 2, h / 2), { speed: 330, color: [0.56, 0.42, 1], life: 0.6, spread: 50, fall: 40, size: 0.85 });
      }
      mem.bits.fly(dt);
    },
  });
})();
