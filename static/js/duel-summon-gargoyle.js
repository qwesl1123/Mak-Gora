// The Gargoyle comes down from the sky as what it is, a thing of stone: a slab swoops in over the Death Knight, two heavy beats of
// wings that are only seen in the air and the dust they move, and each beat breaks some of the stone. It sits down hard and the rest
// falls off the pet box.
(() => {
  const { petSummons: pets, fxStage: stage } = window;
  if (!pets || !stage) return;
  const { FLAT, HEAD, seg, ease, out, inn, mix } = stage.tools, { at, unif, ring, lumps, cloud, shade, body, BODY } = pets.kit;
  const DIVE = 0.05, BEAT = 0.44, BEAT2 = 0.72, LAND = 0.98, SECS = 1.95;
  const pick = (a, b) => a + Math.random() * (b - a);

  // The stone round the box: grey, chiselled along its edge, in pieces of a hand's size. uBreak: how many of them have gone,
  // uCrack: how much is seen of the cracks, with the sick light of the Scourge in them.
  const SLAB = HEAD + BODY + `
uniform float uSeed, uBreak, uCrack, uFade;
vec2 rnd2(vec2 n){ return fract(sin(vec2(dot(n, vec2(127.1,311.7)), dot(n, vec2(269.5,183.3))) + uSeed*6.0)*43758.5453); }
float face(vec2 q){ return tex(q*.0062 + uSeed).r*1.5 + tex(q*.016 + .3).r*.50 + tex(q*.05).g*.13; }
void main(){
  vec2 q = body(P); float d = rim(q, uS + 0.0, 6.0) - 1.5 - 2.5*(tex(q*.012 + uSeed).r - .5); if (d > 1.0) discard;
  vec2 g = (q + (vec2(tex(q*.012 + uSeed).r, tex(q*.012 + .5).r) - .5)*15.0)/27.0, c0 = floor(g), id = c0; float f1 = 9.0, f2 = 9.0;
  for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) { vec2 o = c0 + vec2(float(i), float(j)), r = o + .04 + .92*rnd2(o) - g; float l = dot(r, r); if (l < f1) { f2 = f1; f1 = l; id = o; } else f2 = min(f2, l); }
  float gap = (sqrt(f2) - sqrt(f1))*27.0, who = rnd2(id + 7.0).x; if (who < uBreak) discard;
  float e = 1.3, hgt = face(q); vec2 n = vec2(hgt - face(q + vec2(e, 0.0)), hgt - face(q + vec2(0.0, e)))*2.6;
  float m = min(min(q.x, q.y), min(uS.x - q.x, uS.y - q.y)), cut = ramp(8.5, 7.0, m) - ramp(6.5, 5.0, m);              // a groove along the edge
  vec2 edge = vec2(ramp(6.0, -2.0, q.x) - ramp(6.0, -2.0, uS.x - q.x), ramp(6.0, -2.0, q.y) - ramp(6.0, -2.0, uS.y - q.y));
  vec3 N = normalize(vec3(n - edge*.9 + (rnd2(id) - .5)*.55*uCrack, 1.0)); float l = sat(dot(N, normalize(vec3(-.5,-.66,.56))));
  vec3 k = mix(vec3(.085,.09,.10), vec3(.60,.62,.62), l*(.72 + .30*tex(q*.045 + .2).g))*(.82 + .36*who); k *= 1.0 - .55*cut; k = mix(k, k*vec3(.72,.86,.66), ramp(.50, .74, tex(q*.011 + .6).r)*.6);
  float wide = (.5 + 2.2*tex(q*.02 + uSeed).g)*uCrack, line = ramp(wide + .8, wide - .3, gap)*step(.02, uCrack);
  k = mix(k, vec3(.012,.018,.012), line*.95) + vec3(.20,.34,.17)*(exp(-gap/2.6)*.10 + line*.16)*uCrack;
  gl_FragColor = vec4(k, 1.0)*ramp(1.0, -.6, d)*uFade;
}`;
  // A beat of wings: two wide fans of torn air, from high up outside down past the ground. uOld 0 to 1.
  const WING = HEAD + `
uniform vec2 uFrom; uniform float uSpan, uOld, uSeed, uForce;
void main(){
  vec2 v = P - uFrom; v.x = abs(v.x) - uSpan*.10; if (v.x < 0.0) discard;
  float r = length(v), an = atan(v.y, v.x), go = 1.0 - pow(1.0 - uOld, 2.2), lead = mix(-1.25, .95, go) - .25*ramp(.2, 1.0, r/uSpan)*(1.0 - go), trail = lead - an, fan = mix(.75, 1.25, ramp(0.0, .5, uOld));
  // four long bones with skin between them, so its rim hangs in bows; all of it torn and blurred by the speed
  float q = trail/fan*3.6, bone = abs(fract(q + .5) - .5)*2.0, reach = uSpan*(.70 + .30*pow(1.0 - bone, .8))*(1.0 - .10*q), e = r/reach;
  float air = tex(vec2(q*.16 + uSeed, r*.0045)).r*.6 + tex(vec2(q*.45 + uSeed, r*.011)).g*.4, skin = ramp(.30, .78, air + .18);
  float k = ramp(-.10, .12, q)*ramp(3.7, 2.2, q)*ramp(1.0, .86, e)*ramp(.04, .30, r/uSpan);
  k *= skin*.52 + ramp(.24, .0, bone)*.62*ramp(1.0, .5, e) + ramp(.80, .96, e)*.30;
  k *= ramp(0.0, .12, uOld)*ramp(1.0, .45, uOld)*uForce;
  gl_FragColor = vec4(mix(vec3(.30,.35,.32), vec3(.82,.88,.82), air + .2*ramp(.24, .0, bone)), 1.0)*sat(k)*.85;
}`;

  // Where it is in the air.
  const fly = ({ w, side, narrow }, t) => {
    const p = seg(t, DIVE, BEAT), a = t - LAND;
    if (t < BEAT) return { x: side * (narrow ? 0.85 : 1.25) * w * (1 - p * p), y: -(narrow ? 250 : 300) * (1 - Math.sin((p * Math.PI) / 2)) - 10, rz: side * mix(24, 4, p), size: mix(1.28, 1.04, p) };
    if (t < BEAT2) { const q = seg(t, BEAT, BEAT2); return { x: 0, y: -10 - 48 * Math.sin(Math.PI * Math.pow(q, 0.62)) - 18 * q, rz: side * (4 * (1 - q) - 4 * Math.sin(q * 5)), size: 1.04, squash: -0.05 * Math.sin(Math.PI * q) }; }
    if (a < 0) { const q = seg(t, BEAT2, LAND); return { x: 0, y: q < 0.45 ? -28 - 20 * Math.sin((q / 0.45) * Math.PI / 2) : -48 * (1 - Math.pow((q - 0.45) / 0.55, 2)), rz: side * 3.8 * (1 - q) * Math.cos(q * 6), size: 1.04 }; }
    return { x: 0, y: 6 * ring(a, 50, 10), rz: 1.4 * ring(a, 34, 8), size: 1 + 0.03 * Math.exp(-a * 14), squash: 0.07 * Math.exp(-a * 18) };
  };
  pets.add("Gargoyle", {
    secs: SECS, land: LAND, hold: 1.25, open: 0.24, margin: 200,
    shaders: [["ps-slab", FLAT, SLAB], ["ps-wing", FLAT, WING]],
    pose(k) {
      const { t, fresh } = k, a = t - LAND;
      k.fly = fly(k, t);
      if (fresh) return { show: t < BEAT - 0.02 ? 0 : 1, ...k.fly };
      return { show: a < -0.02 ? 0 : 1, y: a > 0 ? 2 * ring(a, 50, 12) : 0, shake: [0, a > 0 ? 6 * ring(a, 50, 10) : 0] };
    },
    paint(k) {
      const { s, t, dt, u, b, w, h, mem, fresh, all, narrow } = k, a = t - LAND, pose = fresh ? k.pose : k.fly, foot = all.y + all.h + 8, mid = w / 2;
      mem.rock ||= lumps(k, { dark: [0.07, 0.075, 0.08], lit: [0.60, 0.62, 0.62], under: [0.10, 0.24, 0.08] });
      // Its shadow is there before it is.
      const near = seg(t, 0, BEAT);
      shade(k, [mid + pose.x * 0.5, foot + 3], w * mix(0.95, 0.60, near), mix(20, 13, near), 0.72 * ease(near) * (1 - ease(seg(a, 0.25, 0.85))));
      // The beats: fans of air to both sides, dust that is driven away under them.
      for (const [from, force, salt] of [[BEAT - 0.06, 1, 0.1], [BEAT2 - 0.06, 0.85, 0.5]]) {
        const old = (t - from) / 0.34, when = t - from - 0.14, span = w * (narrow ? 0.80 : 0.92);
        if (old > 0 && old < 1) s.draw(s.program("ps-wing", FLAT, WING), { uFrom: [mid + pose.x, h * 0.40 + pose.y], uSpan: span, uOld: old, uSeed: k.seed + salt, uForce: force }, s.plate(b, u, mid + pose.x - span * 1.15, h * 0.4 + pose.y - span, mid + pose.x + span * 1.15, h * 0.4 + pose.y + span), 4);
        if (when > 0 && when < 0.75) for (const way of [-1, 1]) cloud(k, { from: [mid + way * (w * 0.20 + 74 * out(seg(when, 0, 0.6))), foot + 6], reach: 34 + 40 * out(seg(when, 0, 0.5)), tall: 12 + 20 * seg(when, 0, 0.5), lean: way * 0.35, thin: ease(seg(when, 0.02, 0.75)), age: when, salt: salt + way * 0.17, dark: [0.10, 0.105, 0.10], lit: [0.60, 0.63, 0.58], off: 1, dens: 0.85 * force });
      }
      if (a > 0 && a < 0.85) cloud(k, { from: [mid, foot + 6], reach: w * 0.38 + 70 * out(seg(a, 0, 0.45)), tall: 16 + 18 * out(seg(a, 0, 0.3)), thin: ease(seg(a, 0.02, 0.85)), age: a, salt: 0.8, dark: [0.10, 0.105, 0.10], lit: [0.66, 0.68, 0.64], off: fresh ? seg(a, 0.02, 0.1) : 1, dens: 1 });
      // The stone: whole in the dive, cracked by the first beat, shed by the second, gone when it sits.
      const gone = t < BEAT ? 0 : t < BEAT2 ? (fresh ? 0.26 : 0) * seg(t, BEAT, BEAT + 0.10) : a < 0 ? mix(fresh ? 0.26 : 0, fresh ? 0.58 : 0, seg(t, BEAT2, BEAT2 + 0.10)) : mix(fresh ? 0.58 : 0, 1.01, seg(a, 0, 0.11));
      if (t > DIVE && gone < 1) s.draw(s.program("ps-slab", FLAT, SLAB), { ...unif(k), ...body(k, pose), uBreak: gone, uCrack: Math.min(1, 0.62 * seg(t, BEAT - 0.02, BEAT + 0.05) + 0.38 * seg(t, BEAT2, BEAT2 + 0.05)), uFade: seg(t, DIVE, DIVE + 0.06) }, s.plate(b, u, pose.x - w * 0.25, pose.y - h * 0.5 - 40, pose.x + w * 1.25, pose.y + h * 1.5 + 40), 4);
      for (const [when, key, n, hard] of [[t - BEAT, "one", 9, 0.7], [t - BEAT2, "two", 13, 0.8], [a, "sits", 30, 1]]) if (when >= 0 && !mem[key]) {
        mem[key] = true;
        for (let i = 0; i < n; i++) { const x = pick(0, 1), y = pick(0, 1); mem.rock.add(pose.x + w * x, pose.y + h * y, (x - 0.5) * 420 * hard + pick(-70, 70), -pick(20, 260) * hard, pick(2.5, 9.5), { life: 1.0, fall: 1000, glow: 0.55, spin: 11 }); }
      }
      mem.rock.run(k, foot + 6);
    },
  });
})();
