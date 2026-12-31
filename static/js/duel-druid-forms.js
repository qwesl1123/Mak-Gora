// The Druid's four forms: what goes over the Druid's own box in the moment of the change.
//
//   druidForms.shift({ card, form })   form: "bear", "cat", "moonkin" or "tree"
//
//   bear      a thick pelt bristles out of the frame, the box drops with its full weight, the fur lies down and is shed
//   cat       the box crouches, four claws rip across it, and it springs
//   moonkin   night falls, a sickle of moonlight grows, and its light falls through the box
//   tree      roots wind up the frame from the ground, leaves sprout from them, a gust takes the leaves
//
// Only the feel of each form: no animal, no face, no moon, no tree. Each is short, and nothing stays, because a form lasts for most
// of a duel and the status word already names it. The bars and the status word stay clear, the numbers lie on top. A
// card that is turned over goes on showing it, fainter on its back where the list of effects is (back). Everything is measured in units from the corner of the box.
(() => {
  const { fxStage: stage } = window;
  if (!stage) return;
  const { HEAD, CLEAR, FLAT, clamp, seg, ease, out, mix } = stage.tools;

  // A point of the box as x: the way along its frame from the middle of the top (0) down to the middle of the bottom, the
  // same on both sides, y: how far outside of the frame, z: which side. All ways lead to the middle of the box.
  const RIM = `
uniform vec2 uS; uniform float uAll;
vec3 rim(vec2 p){
  vec2 h = uS*.5, q = p - h, g = q/h, a = abs(g); float side = g.x < 0.0 ? -1.0 : 1.0, way;
  if (a.x > a.y) way = h.x + h.y*(1.0 + g.y/max(a.x, .001));
  else way = g.y < 0.0 ? h.x*a.x/max(a.y, .001) : h.x*2.0 + 2.0*h.y - h.x*a.x/max(a.y, .001);
  vec2 e = abs(q) - h + 9.0; float d = length(max(e, 0.0)) + min(max(e.x, e.y), 0.0) - 9.0;
  return vec3(way, d, side);
}
float rnd(vec2 p){ return fract(sin(dot(p, vec2(12.9898, 78.233)))*43758.5453); }`;

  // ---- bear ------------------------------------------------------------------------------
  // Rows of hair. Each row lies over the roots of the next one outwards, as on a hide.
  const FUR = HEAD + CLEAR + RIM + `
uniform float uGrow, uRise, uShed, uSeed, uDeep, uSway, uShake, uNotch;
void main(){
  vec3 e = rim(P); vec2 h = uS*.5; float r = e.y, way = e.x, round1 = 2.0*(h.x + h.y);
  if (r > 27.0 || r < -uDeep - 14.0) discard;
  float lump = tex(vec2(way*.0125 + uSeed, e.z*.21 + r*.004)).r, tuft = tex(vec2(way*.041 + uSeed*3.0, e.z*.37 + r*.006)).r, wild = tex(P*.011 + uSeed).r;
  float down = sin(clamp(way/round1, 0.0, 1.0)*3.1416);                                   // it hangs down the sides
  vec2 q = (P - h)/h, up = normalize(q + .0001); float lamp = .56 + .46*dot(up, vec2(-.42,-.80));
  vec4 o = vec4(0.0);
  for (int k = 0; k < 10; k++) {
    float f = float(k), root = mix(-uDeep, 0.0, (f + .5)/10.0) + (lump - .5)*17.0, full = (21.0 + 7.0*(tuft - .5) + 1.0*f*.3)*uGrow;
    float t = (r - root)/max(full, .5); if (t < 0.0 || t > 1.25 || o.a > .98) continue;
    // the hair bends as it goes, and comes together in tufts
    float lie = (1.0 - uRise)*(17.0 + 15.0*down)*(.25 + .75*down) + (wild - .5)*20.0 + uSway*sin(way*.043 - uT*9.0 + f*.5), x = way - lie*t*t - (tuft - .5)*17.0*t + uShake*sin(uT*88.0 + way*.2)*t;
    float w = 1.75 + .16*f, i = floor(x/w + f*.41), c = x/w + f*.41 - i - .5, n = rnd(vec2(i + f*37.0, e.z*3.0 + floor(uSeed*97.0))), m = fract(n*57.31);
    float own = (.62 + .52*n)*(1.0 - ramp(m - .22, m + .16, uShed*1.4)); t /= max(own, .02); if (t > 1.0) continue;
    float half1 = .62*(1.0 - pow(t, 1.8)), a = ramp(half1 + .16, half1 - .16, abs(c + (n - .5)*.24*t))*ramp(0.0, .22, t);
    // dark at the root, brown, and a few guard hairs with a golden tip
    vec3 hair = mix(vec3(.020,.012,.008), vec3(.150,.084,.044), ramp(.04, .62, t)); hair = mix(hair, mix(vec3(.265,.160,.088), vec3(.66,.50,.32), step(.80, m)), ramp(.45, 1.0, t)*(.45 + .5*n));
    float side = .72 + .62*sat(.5 - c*1.2), shine = exp(-(t - .52)*(t - .52)*26.0)*(.35 + .65*n)*sat(lamp - .35);
    hair = hair*side*(.42 + .95*lamp)*(.62 + .60*ramp(.30, .72, lump)) + vec3(.52,.42,.32)*shine*.34;
    o += vec4(hair, 1.0)*a*(1.0 - o.a);
  }
  float edge = ramp(-uDeep - 8.0, -uDeep + 12.0, r + (tuft - .5)*16.0);
  // the corner button stays in view, as under the Turtle's shell
  float notch = step(0.0, P.y)*step(P.x, uS.x)*ramp(-5.0, 1.0, P.x - uS.x + uNotch - P.y + (tuft - .5)*6.0);
  gl_FragColor = o*edge*(1.0 - notch)*mix(.10, 1.0, open(P, 11.0))*uAll;
}`;

  // ---- cat -------------------------------------------------------------------------------
  // Four grooves with torn lips. P: along a claw's way and across it, both in units; uLong: how long the way is.
  const CLAWS = HEAD + CLEAR + `
uniform vec2 uS, uFrom, uWay; uniform vec4 uAt, uLow, uHigh; uniform float uSeed, uWide, uAll, uCool, uShut;
void main(){
  vec2 q = P - uFrom; float s = dot(q, uWay), x = dot(q, vec2(-uWay.y, uWay.x)); vec4 o = vec4(0.0);
  float grain = tex(P*.021 + uSeed).r, fine = tex(vec2(s*.016, x*.11 + uSeed)).g, rough = tex(vec2(s*.017 + uSeed, x*.008)).r;
  for (int i = 0; i < 4; i++) {
    float f = float(i), a = i == 0 ? uAt.x : i == 1 ? uAt.y : i == 2 ? uAt.z : uAt.w, lo = i == 0 ? uLow.x : i == 1 ? uLow.y : i == 2 ? uLow.z : uLow.w, hi = i == 0 ? uHigh.x : i == 1 ? uHigh.y : i == 2 ? uHigh.z : uHigh.w;
    float full = hi - lo, g = (s - lo)/full, now = (a)*1.0;                                 // how far the claw has come, 0 to 1
    if (now <= 0.0 || g < -.05 || g > 1.05) continue;
    float line = (f - 1.5)*uWide*2.05 + sin(g*3.1416)*uWide*(1.15 + .12*f) + (rough - .5)*4.4;
    float shut = ramp(uShut*1.25, uShut*1.25 - .25, 1.0 - abs(g - .5)*2.0 + .02), body = pow(sat(sin(sat(g)*3.1416)), .55)*ramp(now + .004, now - .10, g);
    float w = uWide*(.62 + .07*mod(f, 2.0))*body*(1.0 - uShut)*mix(1.0, .75, abs(f - 1.5)/1.5), v = x - line, d = abs(v) + (grain - .5)*3.6;
    if (w < .15) continue;
    float in1 = ramp(w + .5, w - .5, d), k = v/max(w, .5), deep = sqrt(sat(1.0 - k*k));
    float hot = exp(-(now - g)*3.0)*(1.0 - uCool), wall = sat(-k*.85 + .22);                 // the light comes from above
    vec3 c = mix(vec3(.010,.007,.006), vec3(.36,.25,.155), wall*wall)*(.45 + 1.0*fine) + vec3(1.25,.50,.07)*pow(deep, 5.0)*(.07 + .85*hot)*(.35 + 1.1*fine) + vec3(1.0,.86,.55)*pow(deep, 16.0)*hot*hot*.95;
    // what the claw pushed up on both sides: bright towards the light, a shadow on the other
    float out1 = d - w, lip = ramp(4.6*(.4 + grain), .4, out1)*ramp(-.7, .5, out1)*sat(body*1.4), lit = v < 0.0 ? .26 : 1.0;
    vec4 ridge = vec4((vec3(.46,.37,.27)*lit*(.45 + fine) + vec3(.95,.48,.12)*hot*.45)*lip, lip*.90), shade = vec4(0.0, 0.0, 0.0, exp(-max(out1, 0.0)/3.4)*.50*sat(body*1.4));
    vec4 one = lay(lay(shade, ridge), vec4(c, 1.0)*in1);
    one += light(vec3(1.0,.55,.12)*exp(-max(out1, 0.0)/6.5)*hot*.42*(1.0 - in1));
    // the claw itself: a white edge that runs ahead
    float tip = exp(-(g - now)*(g - now)*full*full/420.0)*exp(-v*v/(w*w*.5 + 1.0))*step(now, .999)*step(g, now + .02);
    one += light(vec3(1.0,.93,.74)*tip*1.5);
    o = lay(o, one);
  }
  gl_FragColor = o*mix(.12, 1.0, open(P, 7.0))*uAll;
}`;

  // ---- moonkin -----------------------------------------------------------------------------
  const MOON = HEAD + CLEAR + RIM + `
uniform vec2 uMid; uniform float uR, uFall, uOpen, uShine, uGone, uNight, uSeed, uRing, uName;   // uName: the champion's name ends there
void main(){
  vec2 p = P, q = (p - uMid)/uR; float l = length(q), n1 = tex(p*.0052 + vec2(uSeed, uT*.010)).r, n2 = tex(p*.013 + vec2(uSeed*2.0, -uT*.014)).r, r = rim(p).y;
  // night comes down over the box
  float dusk = ramp(uFall*uS.y*1.35, uFall*uS.y*1.35 - 80.0, p.y + (n1 - .5)*70.0), in1 = ramp(8.0, -4.0, r);
  vec4 o = vec4(mix(vec3(.010,.016,.052), vec3(.060,.056,.170), ramp(.34, .72, n1*.7 + n2*.3)), 1.0)*dusk*in1*uNight*(.42 + .34*ramp(-44.0, 0.0, r))*mix(.45, 1.0, ramp(uName - 4.0, uName + 16.0, p.y));
  // a blade of light, bent like a sickle, that grows thicker. In the end it frays and drifts apart
  float bend = mix(.20, .74, uOpen), soft = .055 + .05*uOpen + .75*uGone, fray = (n2 - .5)*(.10 + 1.1*uGone) + (n1 - .5)*.7*uGone;
  float inner = length(q - normalize(vec2(-.90, -.44))*bend) - 1.0, outer = l - 1.0;
  float blade = ramp(soft, -soft, outer + fray)*ramp(-soft*.5, soft*1.6, inner + fray), glow = exp(-abs(outer)*3.2)*ramp(-.9, .5, inner) + exp(-l*1.1)*.30*uShine;
  // its light falls through the box in broad shafts
  vec2 fall = p - uMid + vec2(0.0, uR*1.9); float ang = atan(fall.x, fall.y), len = length(fall)/uR;
  float beam = tex(vec2(ang*.62 + uSeed, uT*.022)).r*.62 + tex(vec2(ang*1.55 - uSeed, -uT*.031)).r*.38, cone = ramp(1.30, .35, abs(ang + .05))*ramp(1.0, 2.6, len);
  float ray = ramp(.34, .72, beam)*cone*exp(-max(len - 2.0, 0.0)*.13)*uShine;
  vec3 c = vec3(.34,.45,1.0)*ray*.70 + vec3(.60,.70,1.0)*ray*ray*.38 + vec3(.24,.30,.80)*cone*uShine*.16;
  c += (vec3(.38,.49,1.0)*glow*(.42 + .25*uShine) + mix(vec3(.74,.82,1.0), vec3(1.0), ramp(.0, .35, inner))*blade*1.9)*ramp(0.0, .30, uFall)*(1.0 - ramp(.35, 1.0, uGone));
  // it lies on the frame, as on wet stone, and one slow wave of it runs outwards
  c += vec3(.55,.68,1.0)*(exp(-abs(r + 1.5)/2.6)*.42*(.30 + 1.0*n1) + exp(-abs(r)/9.0)*.14)*uShine*(.40 + .8*ramp(0.0, uS.y, p.y));
  float wave = (l - uRing)/.42; c += vec3(.60,.72,1.0)*exp(-wave*wave)*ramp(5.6, 1.2, uRing)*step(.01, uRing)*.34*ramp(20.0, -6.0, r);
  c = 1.0 - exp(-c*1.25);
  o = o*(1.0 - .85*max(c.b, c.r)) + light(c*ramp(24.0, 2.0, r));
  gl_FragColor = o*mix(.16, 1.0, open(p, 13.0))*uAll;
}`;

  // ---- tree --------------------------------------------------------------------------------
  // Roots that climb the frame from below, winding over and under each other: thick at the ground, thin at the top.
  const BARK = HEAD + CLEAR + RIM + `
uniform float uUp, uSeed, uDry, uGlow, uSmall;
void main(){
  vec3 e = rim(P); vec2 h = uS*.5, q = P - h; float round1 = 2.0*(h.x + h.y), up = 1.0 - e.x/round1;    // 0 at the ground, 1 at the middle of the top
  if (e.y > 30.0 || e.y < -36.0) discard;
  vec2 a = abs(q) - h + 14.0, out1 = a.x > 0.0 && a.y > 0.0 ? a : a.x > a.y ? vec2(1.0, 0.0) : vec2(0.0, 1.0); out1 = normalize(out1)*sign(q);
  float best = -99.0, next = -99.0, cover = 0.0, dark = 0.0; vec3 col = vec3(0.0);
  for (int i = 0; i < 5; i++) {
    float f = float(i), turn = e.x*(.030 + .0045*f) + f*2.4 + e.z*1.3 + uSeed*40.0, late = f*.045, front = uUp*(1.30 - late) - .02;
    float grown = ramp(front, front - .20, up)*(1.0 - .92*uDry); if (grown <= 0.0) continue;
    float R = mix(9.6 - f*1.15, 3.1 - f*.28, pow(up, .60))*(.80 + .45*tex(vec2(e.x*.011 + f*.3, uSeed)).r)*grown*uSmall, wide = mix(12.0, 5.5, up)*uSmall;
    float mid = -2.5 + wide*(.72*sin(turn) + .34*sin(turn*2.3 + f)), v = (e.y - mid)/max(R, .4); if (R < .5) continue;
    cover = max(cover, ramp(1.0 + .7/R, 1.0 - .7/R, abs(v))); dark = max(dark, ramp(2.3, .9, abs(v))*grown);
    if (abs(v) >= 1.0) continue;
    float z = sqrt(1.0 - v*v), high = z*R + 6.0*cos(turn + .6);
    if (high < best) { next = max(next, high); continue; }
    next = best; best = high;
    // round wood with furrows that run along it
    float furrow = tex(vec2(e.x*.0085 + f*.37, v*.16 + f*.21 + uSeed)).r*.62 + tex(vec2(e.x*.021 + f*.11, v*.34 + f*.53)).g*.38, deep = ramp(.40, .56, furrow);
    vec3 N = normalize(vec3(out1*v + (furrow - .5)*.5, z + .12)); float lit = sat(dot(N, normalize(vec3(-.46,-.66,.60))));
    col = mix(vec3(.026,.017,.011), vec3(.47,.330,.205), lit*(.25 + .85*deep)*(.55 + .55*lit)) + vec3(.80,.68,.46)*pow(lit, 10.0)*deep*.22;
    float moss = ramp(.50, .70, tex(P*.014 + uSeed + f*.1).r)*ramp(.40, .85, lit); col = mix(col, vec3(.175,.290,.060)*(.25 + 1.0*lit)*(.5 + furrow), moss*.75);
    float sap = exp(-(front - up)*(front - up)*60.0) + uGlow; col += vec3(.50,.95,.20)*(1.0 - deep)*sap*.55;
  }
  col *= .42 + .58*ramp(0.0, 5.0, best - next);                                             // the shadow of one on the other
  gl_FragColor = (vec4(col, 1.0)*cover + vec4(0.0, 0.0, 0.0, dark*.50)*(1.0 - cover))*mix(.12, 1.0, open(P, 9.0))*uAll*(1.0 - ramp(.7, 1.0, uDry));
}`;
  // Leaves, all at once. a: where, and the place on the leaf. b: its color, how it lies, how solid, how far it has opened.
  const LEAF_V = `
attribute vec4 a; attribute vec4 b; uniform vec2 uSize; uniform mat3 uTilt; varying highp vec2 P; varying vec4 K;
void main(){ P = a.zw; K = b; vec3 q = uTilt*vec3(a.xy, 1.0); gl_Position = vec4(q.x/uSize.x*2.0 - q.z, q.z - q.y/uSize.y*2.0, 0.0, q.z); }`;
  const LEAF = HEAD + `
varying vec4 K;
void main(){
  float s = P.x, x = P.y, w = .46*pow(sat(s), .62)*pow(sat(1.0 - s), .80)*2.05, saw = abs(fract(s*9.0 + .15*sign(x)) - .5)*.055, d = w - saw - abs(x);
  float a = ramp(0.0, .055, d); if (a <= 0.0) discard;
  float vein = abs(fract((s - abs(x)*.75)*7.0) - .5), rib = ramp(.045, .010, abs(x)), n = tex(vec2(s*.21 + K.x, x*.30 + K.y)).r;
  float fold = x*cos(K.y*6.2832) > 0.0 ? 1.0 : .52, lit = fold*(.62 + .55*n) + .10*vein - .22*ramp(.12, 0.0, d);
  vec3 dark = mix(vec3(.030,.085,.012), vec3(.120,.085,.012), K.x), pale = mix(vec3(.36,.60,.11), vec3(.86,.66,.16), K.x);
  vec3 c = mix(dark, pale, sat(lit)) + vec3(.80,.95,.45)*rib*.22 + vec3(.9,1.0,.65)*pow(sat(lit), 7.0)*.20;
  gl_FragColor = vec4(c, 1.0)*a*K.z;
}`;

  // ---- together ----------------------------------------------------------------------------
  // The bars and the status word. The word changes while this plays, so there is room for the longest one from the start.
  function spare(s, card, c, u, over) {
    const clear = s.clear(card, c, u, true);
    if (over > 0.5) return clear.fill(-999), clear;
    clear[8] = Math.min(clear[8], clear[10] - 138);
    return clear;
  }
  // The largest part of the box without a bar or the status word: from where to where, in units.
  function room(clear, h) {
    const rows = [0, 4, 8].map(i => [clear[i + 1], clear[i + 3]]).sort((a, b) => a[0] - b[0]);
    let best = [0, 0], from = 0;
    for (const [top, low] of [...rows, [h, h]]) { if (top - from > best[1] - best[0]) best = [from, top]; from = Math.max(from, low); }
    return best;
  }
  // A phone's right box stands at the edge of the page. Pushed over it, it would make the page wider for a moment.
  const tight = card => document.documentElement.clientWidth - card.getBoundingClientRect().right < 14;
  const spring = (t, from, fast, swing) => (t < from ? 0 : Math.exp(-(t - from) * fast) * Math.cos((t - from) * swing));

  const FORMS = {
    bear: {
      secs: 2.35, land: 0.42, margin: 46, back: 0.85,
      pose(t, slim) {
        const lift = ease(seg(t, 0, 0.3)) * (1 - seg(t, 0.36, this.land)), down = t < this.land ? 0 : spring(t, this.land, 7.5, 21), rumble = seg(t, this.land, this.land + 0.03) * Math.exp(-(t - this.land) * 5.2);
        return { x: rumble * 3.6 * Math.sin(t * 97), y: -13 * lift + 17 * down + rumble * 2.6 * Math.sin(t * 83 + 1), rx: 5 * lift - 6 * down, rz: rumble * 0.8 * Math.sin(t * 71), size: 1 + (0.045 * lift - 0.035 * down) * slim };
      },
      paint(k) {
        const { s, t, u, w, h, land } = k, small = clamp(w / 320, 0.72, 1), hit = Math.max(0, t - land), grow = 1.12 * out(seg(t, 0.02, 0.36)) - 0.12 * ease(seg(t, land, land + 0.25));
        k.draw("df-fur", FUR, {
          uGrow: grow * small, uDeep: mix(8, 52 * small, ease(seg(t, 0.04, 0.4))) - 32 * small * ease(seg(t, land + 0.06, land + 0.5)), uSeed: k.seed, uSway: 5.5 * Math.exp(-hit * 1.6) * seg(t, land, land + 0.05), uShake: 1.6 * Math.exp(-hit * 6),
          uRise: t < land ? ease(seg(t, 0.1, 0.34)) : 0.9 * Math.exp(-hit * 4.2), uShed: ease(seg(t, 1.35, 2.3)), uNotch: 36 / u,
        }, 30);
        if (k.once("land", land)) {
          // Dust from under it, and hair that the blow shakes loose.
          for (let i = 0; i < 26; i++) { const x = w * (0.02 + 0.96 * Math.random()), way = x < w / 2 ? Math.PI : 0; k.bits.toss(1, k.at(x, h + 5), { speed: 190, aim: way, wide: 0.9, color: [0.30, 0.24, 0.18], kind: 3, life: 0.85, lift: 24, fall: -8, size: 2.1, spread: 8 }); }
          for (let i = 0; i < 22; i++) k.bits.toss(1, k.edge(Math.random()), { speed: 170, color: i % 3 ? [0.30, 0.17, 0.08] : [0.72, 0.50, 0.27], kind: 2, life: 0.9, lift: 60, fall: 330, size: 1.15 });
        }
        if (t > 1.4 && t < 2.0) k.every(0.035, () => k.bits.toss(1, k.edge(Math.random()), { speed: 46, color: [0.42, 0.25, 0.12], kind: 2, life: 0.8, lift: 14, fall: 90, size: 0.95, spread: 12 }));
      },
    },
    cat: {
      secs: 1.5, land: 0.2, margin: 46, back: 0.5,
      pose(t, slim) {
        const low = ease(seg(t, 0, 0.13)) * (1 - seg(t, 0.17, 0.24)), leap = t < 0.17 ? 0 : seg(t, 0.17, 0.22) * spring(t, 0.21, 9, 19);
        return { x: -11 * leap * (slim < 1 ? 0.35 : 1), y: 7 * low - 15 * leap, rx: -5 * low + 7 * leap, ry: -7 * leap, rz: -2.4 * leap, size: 1 + (-0.04 * low + 0.04 * leap) * slim };
      },
      paint(k) {
        const { s, t, w, h, set } = k, wide = clamp(Math.min(w, h) * 0.064, 10, 16), from = [w * 0.93, h * -0.02], to = [w * 0.13, h * 1.0], long = Math.hypot(to[0] - from[0], to[1] - from[1]), way = [(to[0] - from[0]) / long, (to[1] - from[1]) / long];
        const low = [0.07, 0.0, 0.03, 0.12].map(v => v * long), high = [0.86, 0.97, 1.0, 0.90].map(v => v * long), at = [0, 0.022, 0.05, 0.085].map(late => clamp((t - 0.17 - late) / 0.13) ** 0.8);
        k.draw("df-claws", CLAWS, { uFrom: from, uWay: way, uAt: set(at), uLow: set(low), uHigh: set(high), uSeed: k.seed, uWide: wide, uCool: ease(seg(t, 0.35, 0.95)), uShut: ease(seg(t, 0.88, 1.45)) }, 16);
        // Shavings and sparks fly off where the claws are.
        if (t > 0.17 && t < 0.42) k.every(0.004, () => {
          const i = Math.floor(Math.random() * 4), g = at[i];
          if (g <= 0 || g >= 1) return;
          const d = mix(low[i], high[i], g), side = (i - 1.5) * wide * 2.05 + Math.sin(g * Math.PI) * wide * 1.2, x = from[0] + way[0] * d - way[1] * side, y = from[1] + way[1] * d + way[0] * side;
          k.bits.toss(1, k.at(x, y), Math.random() < 0.45 ? { speed: 330, aim: Math.atan2(way[1], way[0]), wide: 1.7, color: [0.44, 0.30, 0.17], kind: 2, life: 0.6, lift: 70, fall: 700, size: 1.35 } : { speed: 430, aim: Math.atan2(way[1], way[0]), wide: 1.3, color: Math.random() < 0.4 ? [1, 0.9, 0.6] : [1, 0.6, 0.16], life: 0.42, lift: 30, fall: 330, size: 0.95 });
        });
      },
    },
    moonkin: {
      secs: 2.6, land: 1.0, margin: 46, back: 0.55,
      pose(t, slim) {
        const up = ease(seg(t, 0.15, 1.0)) * (1 - ease(seg(t, 1.75, 2.4)));
        return { y: -8 * up + 1.6 * up * Math.sin(t * 3.4), rx: 1.6 * up * Math.sin(t * 2.3 + 1), rz: 0.55 * up * Math.sin(t * 2.7), size: 1 + 0.012 * up * slim };
      },
      paint(k) {
        const { t, w, h } = k, gone = ease(seg(t, 1.6, 2.4));
        // In the largest free part of the box: above the bars on a wide page, under them on a phone.
        const [top, low] = k.room, R = clamp((low - top) * 0.25, 22, 46), mid = [w * 0.5, mix(top, low, mix(0.74, 0.54, out(seg(t, 0.05, 0.9))))];
        const full = ease(seg(t, 0.42, 1.12)), shine = (0.12 * ease(seg(t, 0.2, 0.5)) + 0.88 * ease(seg(t, 0.7, 1.12))) * (1 - ease(seg(t, 1.65, 2.5)));
        k.draw("df-moon", MOON, { uMid: mid, uR: R, uFall: out(seg(t, 0, 0.5)), uOpen: full, uShine: shine, uGone: gone, uNight: 1 - ease(seg(t, 1.8, 2.55)), uSeed: k.seed, uName: k.name, uRing: t < 0.95 ? 0 : 1 + 3.8 * out(seg(t, 0.95, 1.6)) }, 28);
        // Motes that drift out of it with the light.
        if (t > 1.0 && t < 1.9) k.every(0.016, () => { const a = Math.random() * 6.283, d = R * Math.sqrt(Math.random()); k.bits.toss(1, k.at(mid[0] + Math.cos(a) * d, mid[1] + Math.sin(a) * d), { speed: 120, aim: a, wide: 0.8, color: Math.random() < 0.5 ? [0.92, 0.95, 1] : [0.52, 0.6, 1], life: 1.1, lift: -8, fall: 26, size: 0.7 }); });
      },
    },
    tree: {
      secs: 2.75, land: 0.62, margin: 46, back: 0.95,
      pose(t, slim) {
        const up = ease(seg(t, 0.05, 0.55)) * (1 - seg(t, 0.62, 0.72)), down = spring(t, 0.7, 6.5, 14), sway = seg(t, 0.8, 1.3) * (1 - ease(seg(t, 1.9, 2.6)));
        return { y: -7 * up + 7 * down, rz: 0.5 * sway * Math.sin(t * 3.6), x: 1.5 * sway * Math.sin(t * 3.6 + 0.6), size: 1 + (0.022 * up - 0.012 * down) * slim };
      },
      paint(k) {
        const { s, t, u, w, h, card } = k, dry = ease(seg(t, 2.0, 2.7)), small = clamp(w / 320, 0.74, 1);
        k.draw("df-bark", BARK, { uUp: out(seg(t, 0, 0.8)), uSeed: k.seed, uSmall: small, uDry: dry, uGlow: 0.35 * Math.exp(-Math.max(0, t - 0.7) * 3) * seg(t, 0.55, 0.7) }, 32);
        k.leaves ||= Array.from({ length: 64 }, (_, i) => {
          // Up both sides and close together along the top.
          const f = (i + 0.5) / 64, up = 0.10 + 0.90 * f ** 0.72, side = i % 2 ? 1 : -1, [x, y, nx, ny] = k.frame(1 - up, side), out1 = (Math.random() - 0.35) * 15;
          return { x: x + nx * out1, y: y + ny * out1, turn: Math.atan2(ny, nx) + (Math.random() - 0.5) * 2.1 + side * 0.35, size: (18 + 15 * Math.random()) * small, born: 0.14 + 0.62 * up + 0.14 * Math.random(), gone: 1.62 + 0.62 * Math.random(), hue: Math.random() < 0.22 ? 0.6 + 0.4 * Math.random() : 0.22 * Math.random(), lie: Math.random(), wave: Math.random() * 6.283 };
        }).sort((a, b) => a.born - b.born);
        const data = [], clear = k.clear;
        for (const one of k.leaves) {
          const age = t - one.born;
          if (age <= 0) continue;
          const grown = clamp(1.18 * out(age / 0.24) - 0.18 * ease(seg(age, 0.18, 0.42))), free = Math.max(0, t - one.gone), all = 1 - seg(free, 0.25, 0.62);
          if (all <= 0) continue;
          // Loose, it goes with the wind to the right and turns as it falls.
          const x = one.x + 150 * free * free + 34 * free * Math.sin(one.wave), y = one.y + 26 * free + 70 * free * free + 9 * Math.sin(free * 9 + one.wave) * seg(free, 0, 0.1), flip = Math.cos(free * 11 + one.wave * seg(free, 0, 0.05));
          const a = one.turn + 0.10 * Math.sin(t * 4.2 + one.wave) + 0.25 * Math.sin(t * 9 + one.wave) * seg(t, 1.35, 1.6) + free * 3 * (one.lie - 0.3), c = Math.cos(a), q = Math.sin(a), L = one.size * grown, thin = free > 0 ? mix(1, 0.35 + 0.65 * Math.abs(flip), seg(free, 0, 0.12)) : 1;
          const near = k.over > 0.5 ? 1 : s.away(clear, x + c * L * 0.5, y + q * L * 0.5), corner = ([l, v]) => [...k.turn(k.at(x + (c * l - q * v * thin) * L, y + (q * l + c * v * thin) * L)), l, v, one.hue, one.lie, all * mix(0.15, 1, near) * k.shown, grown];
          for (const p of [[0, -0.5], [1, -0.5], [0, 0.5], [1, -0.5], [1, 0.5], [0, 0.5]]) data.push(...corner(p));
        }
        if (data.length) s.draw(s.program("df-leaf", LEAF_V, LEAF, ["a", "b"]), {}, new Float32Array(data), data.length / 8, "triangles");
        if (k.once("root", 0.7)) for (let i = 0; i < 20; i++) k.bits.toss(1, k.at(w * Math.random(), h + 5), { speed: 90, color: i % 2 ? [0.22, 0.16, 0.10] : [0.30, 0.24, 0.16], kind: i % 2 ? 2 : 3, life: 0.7, lift: 60, fall: i % 2 ? 420 : 0, size: i % 2 ? 1.2 : 1.6, spread: 8 });
      },
    },
  };

  const playing = new Map(); // by card: the newest one, which moves the box
  function shift({ card, form }) {
    const look = FORMS[form];
    if (!look) return false;
    const bars = [...card.querySelectorAll(".bar-container")], seed = Math.random(), edge = tight(card), did = {}, k = { card, seed, land: look.land }, me = {};
    let up = false, due = 0, own = 1;
    const numbers = on => { if (on !== up) { up = on; bars.forEach(on ? stage.lift : stage.drop); } };
    playing.set(card, me);
    const act = stage.add({
      cards: [card], on: card, secs: look.secs, z: 4, margin: look.margin, both: true,
      over() { numbers(false); if (playing.get(card) === me) { playing.delete(card); stage.tilt(card, null); } },
      paint(s, t, dt) {
        const c = s.shell(card), u = s.unit(bars[0]), w = c.w / u, h = c.h / u, over = s.turned(card), hinge = s.hinge(c, over);
        // Once Cyclone has the Druid, the storm moves the box, and this goes along.
        if (window.cyclone?.worn(card)) own = Math.max(0, own - dt / 0.25);
        const calm = own * (s.pointed(card) ? 0.25 : 1);
        numbers(!over && s.seen(bars[0]));
        // Another form can follow before this one has gone. Then that one has the box, and this one only fades.
        if (own && playing.get(card) === me) {
          const { x = 0, y = 0, rx = 0, ry = 0, rz = 0, size = 1 } = look.pose(t, w < 235 ? 0.35 : 1);
          stage.tilt(card, { x: calm * (edge ? Math.min(0, x) : x), y: calm * y, rx: calm * rx, ry: calm * ry, rz: calm * rz, size: 1 + (size - 1) * calm, turn: over });
        }
        Object.assign(k, {
          s, t, u, w, h, over, turn: hinge, shown: over > 0.5 ? look.back : 1, clear: spare(s, card, c, u, over),
          bits: k.bits || stage.swarm(u), set: list => Object.assign(new Float32Array(list), { size: 4 }), at: (x, y) => [c.x + x * u, c.y + y * u],
          // A place on the frame: part 0 is the middle of the top, 1 the middle of the bottom. With the way out of the box.
          frame(part, side) {
            const far = part * (w + h);
            if (far < w / 2) return [w / 2 + side * far, 0, 0, -1];
            if (far < w / 2 + h) return [side > 0 ? w : 0, far - w / 2, side, 0];
            return [w / 2 + side * (w + h - far), h, 0, 1];
          },
          edge(part) { const [x, y] = k.frame(Math.abs(part * 2 - 1), part < 0.5 ? -1 : 1); return k.at(x, y); },
          draw(name, code, values, pad) {
            const mesh = s.sheet(c, u, -pad, -pad, w + pad, h + pad, hinge);
            s.draw(s.program(name, FLAT, code), { uS: [w, h], uClear: k.clear, uAll: k.shown, ...values }, mesh, mesh.length / 4, "triangles");
          },
          once(what, from) { if (did[what] || t < from) return false; return (did[what] = true); },
          every(secs, act) { for (due += dt; due > secs; due -= secs) act(); },
        });
        k.room ||= room(spare(s, card, c, u, 0), h);
        k.name ||= (s.flat(card.querySelector(".stat-title"), card).y - c.y) / u + card.querySelector(".stat-title").offsetHeight / u;
        look.paint(k);
        k.bits.fly(dt);
      },
    });
    if (!act) { numbers(false); if (playing.get(card) === me) playing.delete(card); }
    return Boolean(act);
  }

  stage.warm(["df-fur", FLAT, FUR], ["df-claws", FLAT, CLAWS], ["df-moon", FLAT, MOON], ["df-bark", FLAT, BARK], ["df-leaf", LEAF_V, LEAF, ["a", "b"]]);
  window.druidForms = { shift };
})();
