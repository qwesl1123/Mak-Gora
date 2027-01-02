// An Imp comes in hopping: three quick skips from the Warlock's side, each a little lower, each with a spit of fire where it
// touches the ground, and it can't stand still at once. Short, because a Warlock calls three of them.
(() => {
  const { petSummons: pets, fxStage: stage } = window;
  if (!pets || !stage) return;
  const { FLAT, HEAD, CLEAR, seg, ease, out, mix } = stage.tools, { at, plate, unif, ring, shade, body, BODY } = pets.kit;
  const TOUCH = [0.03, 0.19, 0.33, 0.45], FAR = [1, 0.56, 0.21, 0], HIGH = [50, 32, 17], LAND = TOUCH[3], SECS = 1.25;

  const HOT = `
vec4 burn(float k){ // from a dark red tip over orange to a pale heart
  vec3 c = mix(vec3(.55,.05,.01), vec3(1.0,.36,.05), ramp(.10, .45, k)); c = mix(c, vec3(1.0,.80,.34), ramp(.45, .80, k)); c = mix(c, vec3(1.0,.97,.84), ramp(.80, 1.05, k));
  return vec4(c, .80 + .2*k)*ramp(.02, .22, k);
}`;
  // Fire that leaps up where it touched: uAt the place, how wide, how high. uOld 0 to 1.
  const SPIT = HEAD + CLEAR + HOT + `
uniform vec4 uAt; uniform float uSeed, uOld, uOff;
void main(){
  float x = (P.x - uAt.x)/uAt.z, y = (uAt.y - P.y)/uAt.w, rise = uOld*.55;
  float n = tex(vec2(P.x*.016 + uSeed, P.y*.0105 + rise)).r, m = tex(vec2(P.x*.041 + uSeed*2.0, P.y*.024 + rise*1.7)).r, g = tex(vec2(P.x*.10, P.y*.05 + rise*2.4)).g;
  float up = out1(uOld), dome = 1.0 - x*x*(1.1 + 1.4*max(y, 0.0)), k = dome*up - y*.95 + (n - .5)*1.9 + (m - .5)*1.1 + (g - .5)*.35;
  k *= ramp(-.16, .02, y); k -= 1.25*ramp(.28, 1.0, uOld);
  gl_FragColor = burn(k)*mix(1.0, open(P, 7.0), uOff);
}`.replace("void main()", "float out1(float t){ t = 1.0 - sat(t*3.2); return 1.0 - t*t*t; }\nvoid main()");
  // Little flames that still hang on the frame of the box, and go out.
  const HANG = HEAD + CLEAR + BODY + HOT + `
uniform float uSeed, uHeat, uAge, uOff;
void main(){
  vec2 q = body(P); float d = rim(q, uS, 7.0), lick = ramp(uS.y*.4, -6.0, q.y);                     // they stand up from the edge
  float n = tex(vec2(q.x*.021 + uSeed, q.y*.014 + uAge*.95)).r, m = tex(vec2(q.x*.055, q.y*.032 + uAge*1.8)).r;
  float reach = mix(7.0, 24.0, lick)*uHeat, k = 1.0 - abs(d - 1.0)/max(reach, .5) + (n - .5)*2.3 + (m - .5)*1.1 - (1.0 - uHeat)*.9; k *= d > 0.0 ? 1.0 : ramp(-5.0, -1.0, d);
  gl_FragColor = burn(k*.85)*mix(1.0, open(q, 5.0), uOff)*ramp(0.0, .12, uHeat);
}`;

  const pick = (a, b) => a + Math.random() * (b - a);
  const hop = ({ t, w, side, narrow, fresh }) => {
    let i = 0; while (i < 2 && t >= TOUCH[i + 1]) i++;
    const p = seg(t, TOUCH[i], TOUCH[i + 1]), wide = side * (fresh ? (narrow ? 0.78 : 1.0) : 0.72) * w;
    return { i, p, x: wide * mix(FAR[i], FAR[i + 1], p), y: -HIGH[i] * (fresh ? 1 : 0.22) * 4 * p * (1 - p) };
  };
  pets.add("Imp", {
    secs: SECS, land: LAND, hold: 0.70, open: 0.16,
    shaders: [["ps-spit", FLAT, SPIT], ["ps-hang", FLAT, HANG]],
    pose(k) {
      const { t, fresh, side } = k, a = t - LAND;
      if (t < TOUCH[0]) return { show: 0 };
      if (a < 0) {
        const { i, p, x, y } = hop(k), flat = Math.max(Math.exp(-p * 9), i < 2 ? Math.exp(-(1 - p) * 14) : 0);
        return { show: ease(seg(t, TOUCH[0], TOUCH[0] + 0.05)), x, y, rz: fresh ? side * [13, -11, 8][i] * Math.cos(p * Math.PI) : 0, size: mix(0.66, 1, seg(t, TOUCH[0], LAND)), squash: 0.15 * flat - 0.07 * Math.sin(p * Math.PI) };
      }
      // It is there, and fidgets.
      const jig = Math.exp(-a * 7.5);
      return { show: 1, x: (fresh ? 4.2 : 2) * jig * Math.sin(a * 47), y: -(fresh ? 6 : 2) * jig * Math.abs(Math.sin(a * 23.5)), rz: fresh ? 3.6 * jig * Math.sin(a * 47 + 0.8) : 0, squash: 0.13 * Math.exp(-a * 16) * Math.cos(a * 40), shake: fresh ? [0, 0] : [0, 2.5 * ring(a, 60, 13)] };
    },
    paint(k) {
      const { s, t, dt, u, b, w, h, mem, fresh, pose, side, narrow } = k, a = t - LAND, ground = fresh ? h + 6 : h - 1, big = fresh ? 1 : 0.55;
      mem.bits ||= stage.swarm(u);
      if (fresh) shade(k, [w / 2 + pose.x, ground + 2], w * 0.40, 8, 0.6 * (1 - ease(seg(a, 0.2, 0.6))) * seg(t, 0, 0.06) * (1 + pose.y / 90));
      const wide = side * (fresh ? (narrow ? 0.78 : 1.0) : 0.72) * w;
      for (let i = 0; i < 4; i++) {
        const old = t - TOUCH[i]; if (old < 0) continue;
        const x = w / 2 + wide * FAR[i], last = i === 3;
        if (!mem[i]) { mem[i] = true; mem.bits.toss(last ? 20 : 9, at(k, x, ground - 2), { speed: last ? 190 : 130, aim: -1.57, wide: 2.6, color: [1, 0.48, 0.12], life: 0.55, fall: 330, size: 0.75 * (fresh ? 1 : 0.8) }); }
        if (old < 0.46) { const W = (last ? w * 0.46 : w * 0.22) * (fresh ? 1 : 0.9), H = (last ? 27 : 30) * big; s.draw(s.program("ps-spit", FLAT, SPIT), { ...unif(k), uOff: seg(a, -0.02, 0.06), uAt: [x, ground + 2, W, H], uSeed: k.seed + i * 0.29, uOld: old / 0.46 }, s.plate(b, u, x - W * 1.15, ground - H * 1.9, x + W * 1.15, ground + 9), 4); }
      }
      const heat = a < 0 ? 0.34 * seg(t, 0.06, 0.3) : 0.52 * (1 - ease(seg(a, 0.02, 0.45)));
      if (fresh && heat > 0.01) s.draw(s.program("ps-hang", FLAT, HANG), { ...unif(k), ...body(k), uHeat: heat, uOff: seg(a, 0, 0.12) }, s.plate(b, u, Math.min(0, pose.x) - 30, pose.y - 36, w + Math.max(0, pose.x) + 30, h + 24), 4);
      // Sparks fly off it on the way.
      if (t < LAND + 0.1) for (mem.n = (mem.n || 0) + dt * 90; mem.n > 1; mem.n--) mem.bits.toss(1, at(k, w * pick(0.1, 0.9) + pose.x, h * pick(0.2, 0.95) + pose.y), { speed: 34, lift: 30, color: [1, 0.52, 0.16], life: 0.45, fall: -40, size: 0.6 });
      mem.bits.fly(dt);
    },
  });
})();
