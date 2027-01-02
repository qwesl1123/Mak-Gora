// Raise Dead: the ground breaks open under the place of the pet, sick green light comes up through the cracks, and the box is
// dragged up out of its grave in two heaves, sheds its earth and drops. In WoW ghouls dig themselves out of the ground.
(() => {
  const { petSummons: pets, fxStage: stage } = window;
  if (!pets || !stage) return;
  const { FLAT, HEAD, CLEAR, FOG, seg, ease, out, inn, mix } = stage.tools, { plate, unif, ring, lumps, SMOKE } = pets.kit;
  const FIRST = 0.44, SECOND = 0.72, LAND = 1.0, SECS = 2.6; // the two heaves, the drop, the end

  // The earth: a heap seen from a little above, in front of the box. uRise how high it stands, uCrack how far the cracks have run.
  const EARTH = HEAD + CLEAR + `
uniform vec2 uS; uniform float uSeed, uAge, uRise, uCrack, uHeat, uGone, uLip;
float heap(float x){ float e = (x - uS.x*.5)/(uS.x*.5 + 26.0); float b = pow(max(0.0, 1.0 - e*e), .8); return b; }
float clod(vec2 q){ vec4 a = tex(q*.013 + uSeed), b = tex(q*.034 + uSeed*1.9); return a.r*.55 + ramp(0.0, .35, a.b)*.20 + ramp(0.0, .30, b.b)*.14 + b.g*.16; }
void main(){
  vec2 p = P; float H = uS.y, b = heap(p.x);
  float top = H + 4.0 - b*(uRise*(.72 + .55*tex(vec2(p.x*.017 + uSeed, .3)).r) + uLip) - (tex(vec2(p.x*.06, uSeed)).g - .5)*9.0*b, low = H + 7.0 + 19.0*sqrt(b)*(.75 + .5*tex(vec2(p.x*.021, uSeed + .5)).r);
  float d = min(p.y - top, low - p.y); d -= uGone*(6.0 + 26.0*tex(p*.03 + uSeed).r);
  float body = ramp(-.9, .9, d)*step(.01, b);
  // lying flat it is seen at a slant
  vec2 q = vec2(p.x, (p.y - H)*1.9 + uRise*.5);
  float h0 = clod(q), hx = clod(q + vec2(1.5, 0.0)), hy = clod(q + vec2(0.0, 1.9)), slope = (p.y - top)/max(low - top, 1.0);
  vec3 N = normalize(vec3((h0 - hx)*4.2 + (p.x - uS.x*.5)/uS.x*.9, (h0 - hy)*4.2 - .75 + slope*.9, .62)); float l = sat(dot(N, normalize(vec3(-.42,-.72,.55))));
  vec3 c = mix(vec3(.026,.021,.019), vec3(.36,.285,.215), l*(.55 + .75*h0)) + vec3(.9,.85,.75)*pow(l, 14.0)*.10;
  c *= mix(1.0, .42, ramp(.45, 1.0, slope));
  // cracks: crooked, few, wide in some places and shut in others, lit from far below
  vec2 v = q + (vec2(tex(q*.0125 + uSeed).r, tex(q*.0125 + uSeed + .37).r) - .5)*46.0 + (vec2(tex(q*.05).g, tex(q*.05 + .5).g) - .5)*5.0;
  float run = uCrack*1.35 - abs(p.x - uS.x*.5)/(uS.x*.5 + 20.0) + (tex(q*.021 + uSeed*1.3).r - .5)*.5, some = ramp(.40, .66, tex(q*.0072 + uSeed*2.3).r + .10*uCrack), open1 = ramp(0.0, .45, run)*some;
  float gap = tex(v*.0058 + uSeed*.7).b, crack = (1.0 - ramp(.02, .05 + .16*open1, gap))*ramp(0.0, .2, open1), spill = exp(-gap*7.0)*open1;
  c = mix(c, vec3(.004,.010,.004), crack*.95);
  vec3 sick = vec3(.36,.86,.20);
  c += (sick*.95*pow(crack, 2.6) + vec3(.70,1.0,.5)*pow(crack, 9.0)*.55 + sick*spill*.20)*uHeat;
  float keep = body*mix(1.0, mix(.0, 1.0, max(open(p, 3.0), step(H + 1.0, p.y))), ramp(1.0, 1.08, uAge/${LAND.toFixed(2)}));
  vec4 o = vec4(c, 1.0)*keep;
  gl_FragColor = o;
}`;
  // Light out of the grave: it stands in the dust like a low fire.
  const SHAFTS = HEAD + FOG + `
uniform vec2 uS; uniform float uAge, uHeat;
void main(){
  float y = uS.y + 2.0 - P.y, e = (P.x - uS.x*.5)/(uS.x*.5 + 4.0), x = P.x - e*y*.22;
  float n = fog(vec2(x*1.25, P.y*.42), uAge*6.0, uAge*60.0), ray = ramp(.34, .78, n);
  float k = (.18 + 1.15*ray)*exp(-max(y, 0.0)/(9.0 + 32.0*ray))*ramp(-12.0, 3.0, y)*ramp(1.10, .40, abs(e))*uHeat;
  gl_FragColor = light(1.0 - exp(-(vec3(.24,.66,.13)*k + vec3(.70,1.0,.45)*k*k*.35)));
}`;
  // Dust that is thrown up and out along the ground, and after it a low green mist.
  const DUST = HEAD + CLEAR + FOG + SMOKE + `
uniform vec2 uS; uniform float uAge, uOut, uThin, uMist, uTall;
void main(){
  vec2 p = P; float cx = uS.x*.5, reach = cx*(.62 + .62*uOut) + 10.0, e = (p.x - cx)/reach, y = uS.y + 12.0 - p.y;
  vec2 f = puff(vec2((p.x - cx)/(.62 + .5*uOut), p.y)*1.05, uAge*5.0, uAge*16.0), g = puff(p*2.3 + 40.0, uAge*6.0, uAge*22.0);
  float v = f.x*.72 + g.x*.28, dome = uTall*(.35 + .65*uOut)*sqrt(max(0.0, 1.0 - e*e)) , m = ramp(1.0, .72, abs(e))*ramp(dome*1.25 + 4.0, dome*.25, y + (v - .5)*40.0)*ramp(-24.0, 0.0, y + (v - .5)*26.0);
  float dens = ramp(.26 + .32*uThin, .56 + .30*uThin, v)*m*(1.0 - uThin), l = mix(f.y, g.y, .35);
  vec3 c = mix(vec3(.070,.060,.050), vec3(.42,.365,.295), ramp(.20, .95, l)) + vec3(.13,.36,.06)*uMist*exp(-max(y, 0.0)/20.0);
  vec4 o = vec4(c, 1.0)*dens*.90*mix(mix(1.0, .06, ramp(0.0, .22, uAge)), 1.0, open(p, 8.0));
  vec2 w = puff(vec2(p.x*.8 + uAge*9.0, p.y*2.1), uAge*4.0, 0.0);
  float low = ramp(.40, .72, w.x)*exp(-max(y - 8.0, 0.0)/9.0)*ramp(-20.0, 2.0, y)*ramp(1.25, .55, abs(p.x - cx)/(cx + 24.0))*uMist;
  gl_FragColor = lay(vec4(mix(vec3(.05,.14,.035), vec3(.30,.62,.19), w.y), 1.0)*low*.50*open(p, 7.0), o);
}`;

  pets.add("Ghoul", {
    secs: SECS, land: LAND, hold: LAND + 0.25, open: 0.26,
    shaders: [["ps-earth", FLAT, EARTH], ["ps-shafts", FLAT, SHAFTS], ["ps-dust", FLAT, DUST]],
    pose({ t, fresh }) {
      // It stays down until the first heave, gets stuck half way, slips back a little, comes out with the second, and drops.
      const one = out(seg(t, FIRST, FIRST + 0.13)), slip = ease(seg(t, FIRST + 0.13, SECOND)), two = out(seg(t, SECOND, SECOND + 0.14)), drop = inn(seg(t, LAND - 0.10, LAND)), a = t - LAND;
      const sunk = t < SECOND ? 1 - 0.50 * one + 0.10 * slip : 0.60 * (1 - two), above = (fresh ? 13 : 3) * two * (1 - drop), hard = Math.exp(-Math.max(a, 0) * 9);
      const strain = t > FIRST && t < LAND - 0.1 ? Math.sin(t * 88) * 0.9 : 0;
      const rumble = t < FIRST ? inn(seg(t, 0, FIRST)) * 1.6 : 0;
      return { show: t >= FIRST ? 1 : 0, sunk: Math.max(0, sunk), y: -above + (a >= 0 ? 3.4 * ring(a, 50, 10) : 0), x: strain,
        rz: fresh ? (t < SECOND ? -4.5 * one + 1.5 * slip : mix(-3, 3.2, two) * (1 - drop)) + (a >= 0 ? 0.9 * ring(a, 44, 9) : 0) : 0,
        size: a >= 0 && fresh ? 1 - 0.035 * hard * Math.cos(a * 24) : 1,
        shake: fresh ? [0, 0] : [Math.sin(t * 97) * rumble * 0.8, a >= 0 ? 4 * ring(a, 50, 10) : Math.sin(t * 83) * rumble] };
    },
    paint(k) {
      const { s, t, dt, u, w, h, mem } = k, a = t - LAND, pick = (n, m) => n + Math.random() * (m - n);
      mem.bits ||= stage.swarm(u);
      mem.clods ||= lumps(k, { dark: [0.03, 0.024, 0.02], lit: [0.44, 0.35, 0.265], under: [0.25, 0.8, 0.12], shine: 0.06 });
      const burst = (n, up, wide, size) => { for (let i = 0; i < n; i++) { const x = pick(0.04, 0.96) * w, e = (x / w - 0.5) * 2; mem.clods.add(x, h + pick(-4, 6), e * wide * pick(0.3, 1) + pick(-30, 30), -pick(0.35, 1) * up, pick(0.35, 1) ** 2 * size, { life: 0.95, fall: 900, glow: 1 }); } };
      if (t > 0.16 && !mem.a) { mem.a = 1; burst(6, 90, 30, 4); }
      if (t >= FIRST && !mem.b) { mem.b = 1; burst(20, 390, 140, 10); mem.dust = 0; }
      if (t >= SECOND && !mem.c) { mem.c = 1; burst(24, 460, 190, 11); }
      if (a >= 0 && !mem.d) { mem.d = 1; burst(10, 130, 210, 6); mem.slam = 0; }
      // Crumbs run off the box while it comes up and when it drops.
      if (t > FIRST && t < LAND + 0.2) for (mem.n = (mem.n || 0) + dt * 130; mem.n > 1; mem.n--) mem.bits.toss(1, pets.kit.at(k, Math.random() * w, Math.random() < 0.5 ? h : h * pick(0.2, 1)), { speed: 90, aim: -1.57, wide: 1.6, color: [0.25, 0.19, 0.14], kind: 2, life: 0.5, fall: 620, size: 0.8 });
      const grow = ease(seg(t, 0, 0.38)), heave = Math.exp(-Math.max(t - FIRST, 0) * 9) * (t >= FIRST ? 1 : 0) + Math.exp(-Math.max(t - SECOND, 0) * 8) * (t >= SECOND ? 1 : 0);
      const rise = (4 + 15 * inn(seg(t, 0.12, FIRST))) * grow * (1 - ease(seg(t, FIRST, LAND))) + 13 * heave * (1 - seg(t, LAND - 0.1, LAND)), lip = mix(0, 9, grow) * (1 - ease(seg(t, LAND, LAND + 0.9)));
      const heat = (0.35 + 0.9 * inn(seg(t, 0.1, FIRST)) + 0.9 * heave) * grow * (1 - ease(seg(t, SECOND + 0.05, LAND + 0.25)));
      const gone = ease(seg(t, LAND + 0.35, SECS - 0.25));
      if (heat > 0.01) s.draw(s.program("ps-shafts", FLAT, SHAFTS), { ...unif(k), uHeat: heat * (t < FIRST ? 0.55 : 0.85) }, plate(k, 30, 70, 30, 12), 4);
      for (const [from, last, mist, size, tall] of [[FIRST, 1.0, 0.5, 0.8, 62], [LAND, 1.4, 1, 1.1, 30]]) if (t >= from && t < from + last + 0.1) {
        const q = t - from;
        s.draw(s.program("ps-dust", FLAT, DUST), { ...unif(k), uSeed: k.seed + from, uAge: q, uOut: out(seg(q, 0, 0.8)) * size, uTall: tall, uThin: ease(seg(q, 0.05, last)), uMist: mist * seg(q, 0, 0.25) * (1 - ease(seg(q, 0.5, last))) }, plate(k, 74, 62, 74, 40), 4);
      }
      if (gone < 1) s.draw(s.program("ps-earth", FLAT, EARTH), { ...unif(k), uRise: rise, uLip: lip, uCrack: seg(t, 0, FIRST), uHeat: Math.min(1.5, heat * 1.15), uGone: gone }, plate(k, 34, 30, 34, 44), 4);
      mem.clods.run(k, h + 12);
      mem.bits.fly(dt);
    },
  });
})();
