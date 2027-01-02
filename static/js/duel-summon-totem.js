// Every Shaman totem arrives the same way, as the thing it is: a heavy carved post falls straight down from above with its stake
// first, strikes the ground and stands there for a moment behind the pet box that it brought. Then two knocks drive it home, until
// nothing of it is left above the box. Wood, bone, paint and dirt, no light.
(() => {
  const { petSummons: pets, fxStage: stage } = window;
  if (!pets || !stage) return;
  const { FLAT, HEAD, seg, ease, out, inn, mix } = stage.tools, { plate, unif, ring, lumps, cloud, shade } = pets.kit;
  const LAND = 0.36, KNOCK = 0.80, HOME = 1.06, SECS = 1.80; // it strikes, the first knock, the second
  const STANDS = 84, LOW = 44, HALF = 30; // how far it stands out over the box, how far after the first knock; half its width
  const GROUND = 13; // the ground lies so far under the box

  // The post with its two pairs of boards. uTop: the upper end of the post. uTip: the point of the stake. uHole: the box that it stands behind.
  const POST = HEAD + `
uniform vec4 uHole; uniform vec2 uS; uniform float uSeed, uMid, uTop, uTip, uGround, uHalf, uFade, uWet, uLean;
float bump(float d, float w, float soft){ return ramp(w, w - soft, abs(d)); }
float rim(vec2 p, vec4 b, float r){ vec2 q = abs(p - b.xy - b.zw*.5) - b.zw*.5 + r; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }
// What is carved into it: q across, -1 to 1, r down from the top, both in halves of its width.
float carved(vec2 p){
  float a = abs(p.x), r = p.y, h = 0.0;
  // a notched cap, a rope wound round three times
  h += .10*bump(r - .17, .17, .06) - .10*bump(fract(a*2.6 + .5) - .5, .13, .07)*bump(r - .17, .19, .05);
  for (int i = 0; i < 3; i++) { float d = r - .48 - .135*float(i); h += .15*sqrt(max(0.0, 1.0 - d*d/.0046))*(.72 + .28*sin(p.x*26.0 + d*34.0 + float(i)*2.0)); }
  // the mask: a heavy brow that slants to the middle, deep hollows under it, a long wedge of a nose, teeth
  float brow = r - (1.30 - .30*a); h += .26*bump(brow, .15, .08)*ramp(.98, .86, a);
  vec2 e = vec2(a - .48, r - 1.60 + .42*(a - .48)); h -= .46*ramp(.05, -.05, max(abs(e.x) - .29, abs(e.y) - .085 - .10*(.29 - e.x)*.9));
  float nose = .11 + .19*(r - 1.15); h += .34*bump(a, nose, .09)*ramp(1.08, 1.20, r)*ramp(2.12, 2.02, r);
  float cheek = r - (2.06 - .34*a); h += .17*bump(cheek, .10, .06)*ramp(.36, .44, a); // cheeks in one cut with the brow
  float mouth = bump(r - 2.42, .22, .05)*ramp(.80, .72, a), tooth = .17 - .20*abs(fract(p.x*3.3 + .5) - .5)*2.0;
  h -= .34*mouth; h += .36*mouth*max(ramp(-.02, .04, tooth - (r - 2.22)), ramp(-.02, .04, tooth - (2.62 - r)));
  // below it bands of wedges, all the way down to the iron of the stake
  float k = mod(r - 2.82, .92), z = abs(fract(p.x*1.5 + .5) - .5)*2.0;
  if (r > 2.76) h += .13*bump(k - .07, .07, .035) - .13*ramp(.03, -.03, abs(k - .50) - .30*z)*step(.14, k);
  return h;
}
float hgt(vec2 p){ return sqrt(max(0.0, 1.0 - p.x*p.x*.92))*.85 + carved(p); }
// A board behind the post, to both sides: its middle line climbs, its end is cut into three feathers.
vec4 board(vec2 p, float at, float long1, float wide, float up, float tone){
  float a = abs(p.x), d = p.y - (at - up*(a - .7)), q = a/long1, half1 = wide*(1.0 - .25*q), cut = long1 - .34*abs(fract(d/half1*1.5 + .5) - .5)*2.0 + .10*d/half1;
  float in1 = bump(d, half1, .05)*ramp(cut, cut - .05, a)*step(.5, a); if (in1 <= 0.0) return vec4(0.0);
  float vein = abs(fract(d/half1*1.5) - .5)*2.0, g = tex(vec2(a*.05 + tone, d*.55 + uSeed)).g, edge = (half1 - abs(d))/half1;
  vec3 c = mix(vec3(.13,.075,.045), vec3(.47,.31,.19), g*.8 + .25*(1.0 - d/half1)*.6);
  c = mix(c, c*vec3(1.25,.48,.34), ramp(.62, .66, q)*ramp(.90, .86, q)*.85); c = mix(c, vec3(.66,.60,.49)*(.6 + .6*g), ramp(.88, .92, q)*.85);
  c *= mix(.35, 1.0, ramp(.0, .22, vein))*mix(.45, 1.0, ramp(0.0, .25, edge))*mix(.35, 1.0, ramp(.8, 1.35, a));
  return vec4(c*(p.x < 0.0 ? 1.12 : .82), 1.0)*in1;
}
void main(){
  float hole = ramp(-.6, .6, rim(P, uHole, 7.0)); if (hole <= 0.0) discard;
  float under = P.y - uGround + 3.0*(tex(vec2(P.x*.02, uSeed)).g - .5); if (under > 0.0) discard;
  vec2 p = vec2((P.x - uMid - uLean*(P.y - uGround)*.01)/uHalf, (P.y - uTop)/uHalf); float a = abs(p.x), left = (uTip - P.y)/uHalf;
  vec4 c = lay(board(p, 2.62, 1.95, .21, .05, .3), board(p, 1.02, 2.55, .29, .30, .7));
  // the post: round, with a stake of iron at its foot
  float half1 = min(1.0, .06 + left*.62), px = .9/uHalf, in1 = ramp(px, -px, a - half1)*ramp(-px, px, p.y - .10*a*a)*step(0.0, left);
  if (in1 > 0.0) {
    float iron = ramp(1.62, 1.55, left), e = .035, h = hgt(p);
    vec3 N = normalize(vec3((h - hgt(p + vec2(e, 0.0)))/e, (h - hgt(p + vec2(0.0, e)))/e, 1.35)); if (iron > .5) N = normalize(vec3(p.x/max(half1, .05)*.9, .35, .8));
    float grain = tex(vec2(P.x*.055, (P.y - uTop)*.0065) + uSeed).g, rings = tex(vec2(P.x*.016, (P.y - uTop)*.0022) + .4).r, split = ramp(.07, .0, abs(tex(vec2(P.x*.011 + .3, (P.y - uTop)*.0016)).r - .5)*(1.0 + 2.0*grain));
    float l = dot(N, normalize(vec3(-.52,-.62,.59))), rel = carved(p);
    vec3 wood = mix(vec3(.17,.095,.055), vec3(.60,.40,.245), grain*.62 + rings*.45);
    // old paint: red on the brow and the wedges, blue on the cheeks, bone for teeth
    float wear = ramp(.30, .55, tex(P*.021 + uSeed).g + .12), brow = bump(p.y - (1.30 - .30*a), .16, .03)*ramp(.98, .9, a);
    wood = mix(wood, wood*vec3(1.35,.40,.28), wear*max(brow, step(2.9, p.y)*ramp(-.02, -.06, rel)));
    wood = mix(wood, wood*vec3(.40,.66,.95), wear*.8*bump(p.y - (2.06 - .34*a), .11, .03)*ramp(.36, .44, a));
    float tooth = bump(p.y - 2.42, .21, .02)*ramp(.79, .74, a)*ramp(-.06, .0, rel); wood = mix(wood, vec3(.78,.70,.55)*(.65 + .5*grain), tooth);
    wood = mix(wood, vec3(.60,.47,.31)*(.6 + .6*grain), bump(p.y - .615, .20, .03)*.8);
    vec3 k = mix(wood, vec3(.25,.24,.25)*(.7 + .6*grain), iron);
    k *= .22 + 1.05*sat(l)*(1.0 - .55*split*(1.0 - iron)); k += vec3(.55,.62,.70)*pow(sat(N.x*.9 - .15), 3.0)*.10; // a cool edge in the shade
    k *= mix(.42, 1.0, ramp(-.22, .0, rel))*mix(.55, 1.0, ramp(0.0, .22, half1 - a)); k += vec3(.8)*iron*pow(sat(l), 12.0)*.35;
    k *= mix(1.0, .45, ramp(1.3, .9, left)*(1.0 - iron)*.5);
    c = lay(c, vec4(k, 1.0)*in1);
  }
  // it stands in the shadow of the box's edge and of the ground
  c.rgb *= mix(.45, 1.0, ramp(0.0, 9.0, rim(P, uHole, 7.0)))*mix(.5, 1.0, ramp(0.0, -14.0, under));
  gl_FragColor = c*hole*uFade;
}`;

  pets.add(["Mana Tide Totem", "Capacitor Totem", "Spirit Link Totem"], {
    secs: SECS, land: LAND, hold: 1.0, open: 0.2, margin: 250,
    shaders: [["ps-post", FLAT, POST]],
    pose(k) {
      const { t, h, fresh, all } = k, a = t - LAND, b = t - KNOCK, c = t - HOME;
      // How far the post stands out over the box: it falls, stands, and is driven down in two blows.
      const fall = Math.pow(seg(t, 0.06, LAND), 1.9), high = all.h + 330;
      k.out = a < 0 ? STANDS + high * (1 - fall) : mix(mix(STANDS, LOW, out(seg(t, KNOCK, KNOCK + 0.06))), -8, out(seg(t, HOME, HOME + 0.07)));
      if (a >= 0) k.out += 3 * ring(a, 70, 13) + (b > 0 ? 2 * ring(b, 70, 14) : 0);
      if (t < 0.06) return { show: 0 };
      if (a < 0) return fresh ? { show: 1, y: -high * (1 - fall) - 15 } : { show: fall > 0.7 ? 1 : 0, y: -h * 1.3 * seg(1 - fall, 0, 0.3) };
      const up = -15 * (1 - out(seg(t, KNOCK, KNOCK + 0.06))), jolt = 4.5 * ring(a, 58, 11) + (b > 0 ? 4 * ring(b, 58, 11) : 0) + (c > 0 ? 3 * ring(c, 62, 12) : 0);
      if (!fresh) return { show: 1, y: 2.5 * ring(a, 58, 13), shake: [0, jolt] };
      return { show: 1, y: up + jolt, rz: 1.1 * ring(a, 31, 7) - (b > 0 ? 0.9 * ring(b, 33, 9) : 0) + (c > 0 ? 0.5 * ring(c, 33, 9) : 0), squash: 0.05 * Math.exp(-a * 20) };
    },
    paint(k) {
      const { s, t, w, mem, fresh, all, pose, seed } = k, a = t - LAND, b = t - KNOCK, c = t - HOME, foot = all.y + all.h, ground = foot + GROUND, mid = w / 2;
      mem.dirt ||= lumps(k, { dark: [0.085, 0.058, 0.04], lit: [0.60, 0.44, 0.30] });
      mem.chips ||= lumps(k, { dark: [0.16, 0.09, 0.05], lit: [0.66, 0.46, 0.28] });
      // The ground gets dark under what is coming.
      const near = seg(t, 0.02, LAND);
      shade(k, [mid, ground + 2], mix(20, w * 0.62, near), mix(4, 15, near), a < 0 ? 0.75 * near * near : 0.75 * (1 - ease(seg(t, HOME, SECS))));
      const lift = fresh ? pose.y : pose.shake[1], hole = [0, all.y + (a < 0 && !fresh ? 0 : lift), all.w, all.h], top = foot - all.h - k.out + (a < 0 ? 0 : fresh ? 0 : 0), tip = (a < 0 ? foot + 52 - (k.out - STANDS) : ground + 60);
      hole.size = 4;
      if (t > 0.06 && c < 0.12) {
        const post = s.program("ps-post", FLAT, POST), draw = (up, fade) => s.draw(post, { ...unif(k), uHole: new Float32Array(hole), uMid: mid, uTop: top - up, uTip: tip - up, uGround: ground, uHalf: HALF, uFade: fade, uLean: a < 0 ? 0 : 2.0 * ring(a, 31, 7) - (b > 0 ? 1.6 * ring(b, 33, 9) : 0) }, s.plate(k.b, k.u, mid - HALF * 2.8, top - up - 22, mid + HALF * 2.8, ground + 4), 4);
        if (a < 0) { const fast = seg(t, 0.06, 0.2); draw(44 * fast, 0.10); draw(28 * fast, 0.18); draw(13 * fast, 0.32); }
        draw(0, 1);
      }
      // Each blow throws up the ground round the stake, the first one most.
      const blows = [[a, "one", 40, 1, 0.1], [b, "two", 13, 0.62, 0.45], [c, "three", 15, 0.72, 0.8]];
      for (const [when, key, n, hard] of blows) if (when >= 0 && !mem[key]) {
        mem[key] = true;
        for (let i = 0; i < n; i++) { const side = Math.random() < 0.5 ? -1 : 1, near1 = Math.random(); mem.dirt.add(mid + side * pick(0.1, 0.36) * w, ground - 2, side * pick(30, 290) * hard, -pick(90, 400) * (0.4 + 0.6 * near1) * hard, pick(1.6, 8) * (0.6 + 0.4 * hard), { life: 0.95, fall: 1050 }); }
        if (key !== "one") for (let i = 0; i < 5; i++) mem.chips.add(mid + pick(-20, 20), all.y - 4, pick(-150, 150), -pick(60, 190), pick(1, 2.8), { life: 0.6, fall: 900, spin: 16 });
      }
      for (const [when, , , hard, salt] of blows) if (when >= 0 && when < 0.85) cloud(k, { from: [mid, ground + 4], reach: (w * 0.34 + 72 * out(seg(when, 0, 0.45))) * (0.55 + 0.45 * hard), tall: (16 + 20 * out(seg(when, 0, 0.3))) * hard, thin: ease(seg(when, 0.02, 0.85)), age: when, salt: salt, dark: [0.085, 0.06, 0.043], lit: [0.66, 0.52, 0.38], off: fresh ? seg(when, 0.02, 0.1) : 1, dens: 1 });
      mem.dirt.run(k, ground + 4); mem.chips.run(k, ground + 4);
    },
  });
  const pick = (x, y) => x + Math.random() * (y - x);
})();
