// Ice Block: ice closes over the Mage's box and holds until the spell ends. What hits it only leaves a crack.
//
//   iceBlock.wear({ card, now })   the box is in ice. It grows in from the frame, and now skips that
//   iceBlock.hit(card)             something struck it: a crack that stays, and a few chips
//   iceBlock.mend(card)            the spell healed the Mage: one ring of light runs out from the HP bar
//   iceBlock.bare(card, now)       it breaks up and falls down. now takes it away at once
//
// The ice keeps clear of both bars and of the status word, so all numbers, the shield and the Mage's own heal
// effect stay in plain view. Everything is measured in units from the corner of the box.
(() => {
  const { fxStage: stage } = window;
  if (!stage) return;
  const { FLAT, HEAD, CLEAR, clamp, seg, ease, out, inn, mix } = stage.tools;
  const GROW = 0.95; // seconds to close

  const ICE = HEAD + CLEAR + `
uniform vec2 uS, uHeart; uniform float uGrow, uRing, uFlash, uSeed;
float id(float a){ return floor(a*63.0 + .5); }
float rnd(float n){ return fract(sin(n*12.9898 + 4.1)*43758.5453); }
// The ice at a point of the box, shard is 1 for a piece that flies.
vec4 ice(vec2 p, float shard){
  vec2 q = min(p, uS - p); float d = min(q.x, q.y);
  float n = tex(p*.0052 + .21).r, m = tex(p*.021).g;
  vec4 A = tex(p*.0036 + .13), B = tex(p*.0118 + .47);
  float a = id(A.a), b = id(B.a), ha = rnd(a), hb = rnd(b + 7.0);
  // The middle is clear, cut by a few long flat faces that catch the light in turn.
  float face = 0.0, cuts = 0.0;
  for (int i = 0; i < 7; i++) {
    float k = float(i)*3.7 + uSeed, t = 6.2832*rnd(k), e = dot(p - uS*vec2(rnd(k + 1.0), rnd(k + 2.0)), vec2(cos(t), sin(t)));
    face += (rnd(k + 3.0) - .5 + .26*sin(uT*.43 + k))*ramp(-.7, .7, e);
    cuts += exp(-abs(e)*1.15)*(.25 + .75*rnd(k + 5.0))*ramp(.35, .62, tex(p*.0031 + k*.17).r);
  }
  // Small broken faces in the thick ice along the frame.
  float room = min(1.0, uS.x/330.0), reach = (6.0 + 17.0*ha*ha + 9.0*hb + 12.0*(n - .5))*room, thick = max(ramp(reach, reach*.25, d), shard*.35);
  vec3 N = normalize(vec3(cos(a*2.4), sin(a*2.4), 1.7) + vec3(cos(b*1.9), sin(b*1.9), 0.0)*.95*thick);
  vec3 L = normalize(vec3(-.42 + .22*sin(uT*.37), -.62 + .10*sin(uT*.29), .66));
  float broad = sat(.42 + face*.55), lit = mix(broad, sat(dot(N, L)), max(thick, shard)), seamA = 1.0 - ramp(.015, .13, A.b), seamB = 1.0 - ramp(.02, .17, B.b), gleam = pow(lit, 14.0);
  float clear = mix(mix(.20, 1.0, open(p, 26.0)), 1.0, shard);
  vec3 c = mix(vec3(.015,.10,.25), vec3(.30,.70,.97), lit*lit*1.15) + vec3(.90,.98,1.0)*gleam*.75;
  c = mix(c, vec3(.80,.95,1.0), max(max(seamA*.45, seamB*.70)*thick, cuts*.75*(1.0 - thick)));
  c += (m - .5)*.12*thick;
  float al = mix(.075 + .15*lit*lit + cuts*.22, .60 + .30*lit, thick);
  // rime: feathers of frost that grow in from the frame
  float w = tex(p*.0065 + 1.7*n).r, vein = pow(1.0 - abs(tex(p*.0125 + vec2(w*.35, n*.30)).g - .5)*2.0, 6.0), rime = vein*ramp(46.0, 2.0, d + 14.0*(n - .5))*(.55 + .6*m);
  c = mix(c, vec3(.88,.97,1.0), rime*.75); al = max(al, rime*.55);
  // a slow glint that runs over the faces, one after the other
  float run = dot(p, vec2(.90,.43)) + (broad - .5)*60.0, at = mod(uT*85.0, uS.x + uS.y*.5 + 420.0) - 60.0, glint = bell((run - at)/17.0)*(.25 + .9*lit);
  c += vec3(.75,.93,1.0)*glint*.55; al += glint*.22*(1.0 - thick);
  // the ring of a heal
  float ring = bell((length(p - uHeart) - uRing*(uS.x*.95))/15.0)*(1.0 - uRing)*step(.001, uRing);
  c += vec3(.55,.98,1.0)*ring*(.35 + .8*ha); al += ring*.42;
  c += vec3(.8,.95,1.0)*uFlash; al = min(.97, al + uFlash*.35);
  return vec4(c, 1.0)*al*mix(clear, 1.0, 0.0);
}`;
  const PANE = ICE + `
void main(){
  vec2 p = P, q = min(p, uS - p); float d = min(q.x, q.y);
  vec4 B = tex(p*.0118 + .47); float hb = rnd(id(B.a) + 7.0);
  if (-d > 1.2 + 4.2*hb) discard;                                    // it stands a little over the frame
  // It closes from the frame inwards, over the middle last.
  float n = tex(p*.009 + .6).r, far = max(d, 0.0) + (n - .5)*30.0 + 10.0*hb, front = uGrow*(min(uS.x, uS.y)*.5 + 44.0) - 14.0;
  float there = ramp(front, front - 9.0, far), lead = bell((far - front + 6.0)/6.0)*step(uGrow, .999);
  vec4 c = ice(p, 0.0)*there;
  float edge = ramp(1.2 + 4.2*hb, .2 + 4.2*hb, -d);
  c += light(vec3(.62,.90,1.0)*lead*.75*mix(.35, 1.0, open(p, 10.0)));
  gl_FragColor = c*edge;
}`;
  // A lump of broken ice. P: the place in the ice, for its grain. E: which way the face looks, its sharp edges, and how much is left.
  const LUMP_V = `
attribute vec4 a; attribute vec4 b; uniform vec2 uSize; uniform mat3 uTilt; varying highp vec2 P; varying vec4 E;
void main(){ P = a.zw; E = b; vec3 q = uTilt*vec3(a.xy, 1.0); gl_Position = vec4(q.x/uSize.x*2.0 - q.z, q.z - q.y/uSize.y*2.0, 0.0, q.z); }`;
  const LUMP = HEAD + `
varying vec4 E;
void main(){
  float n = tex(P*.0052 + .3).r, g = tex(P*.041).g, f = tex(P*.118 + .17).g, air = tex(P*.013 + .6).r;
  // broken ice is never flat: it is dented like a shell and rough as sugar
  vec3 N = vec3(E.xy, sqrt(max(0.0, 1.0 - dot(E.xy, E.xy))));
  N = normalize(N + vec3(tex(P*.0095).r - .5, tex(P*.0095 + .37).r - .5, 0.0)*1.05 + vec3(g - .5, f - .5, 0.0)*.50);
  float lit = .5 + .5*dot(N, vec3(-.42,-.70,.577)), day = ramp(.18, .95, lit);
  // clear and dark where it is deep, milky where air is caught in it
  float own = floor(E.w*.5)/8.0, left = (E.w - 2.0*floor(E.w*.5) - .05)/.9;
  float milk = ramp(.80 - .62*own, 1.06 - .62*own, n*.72 + air*.28 + (g - .5)*.16 + .10);
  vec3 c = mix(vec3(.035,.17,.31), vec3(.34,.65,.83), day);
  c = mix(c, mix(vec3(.30,.47,.60), vec3(.90,.965,1.0), day), .30 + .50*milk);
  c += vec3(.02,.20,.27)*pow(1.0 - N.z, 1.6)*(1.0 - milk*.6);                       // light that comes through the thin sides
  float crack = pow(1.0 - abs(tex(P*.0165 + n*.12).g - .5)*2.0, 11.0);               // white flaws inside
  c = mix(c, vec3(.92,.98,1.0), crack*.42);
  float edge = pow(abs(E.z), 7.0)*ramp(.30, .62, f*.6 + g*.4);                        // chipped edges
  c = mix(c, vec3(.95,.99,1.0), edge*.80*(.45 + .55*day));
  c += vec3(1.0)*pow(max(dot(N, normalize(vec3(-.30,-.52,.80))), 0.0), 38.0)*(.20 + .75*(1.0 - milk))*ramp(.35, .6, f);
  gl_FragColor = vec4(c, 1.0)*left;
}`;
  // Crystals that stand on the frame. P.x: along, plus 2 for each crystal, P.y: across, with an edge down the middle.
  const CRYSTAL = HEAD + `
uniform float uFlash;
void main(){
  float k = floor(P.x*.5), s = P.x - 2.0*k, v = P.y, h = fract(sin(k*78.233 + 1.3)*43758.5453), n = tex(vec2(s*.30 + h, v*.12 + h*3.1)).g;
  float side = step(0.0, v), lit = mix(.92 - .25*h, .34 + .22*h, side);
  vec3 c = mix(vec3(.03,.17,.36), vec3(.50,.84,1.0), lit*(.75 + .5*n));
  c += vec3(.92,.99,1.0)*(exp(-abs(v)*9.0)*.65 + exp(-(1.0 - abs(v))*11.0)*.42 + pow(s, 3.0)*.35);
  c += vec3(.8,.95,1.0)*bell((s - fract(uT*.12 + h)*3.0)*4.5)*.55;
  c += uFlash*.6;
  gl_FragColor = vec4(c, 1.0)*mix(.94, .72, s);
}`;
  // A crack: a bright line with its shadow beside it. P.x: the way from the blow, P.y: across.
  const CRACK = HEAD + `
uniform float uRun, uHot;
void main(){
  if (P.x > uRun) discard;
  float v = P.y*3.0, tip = exp(-(uRun - P.x)/9.0)*uHot, n = tex(vec2(P.x*.021, .4)).g;
  float line = exp(-v*v*4.6)*(.74 + .6*n), dark = exp(-(v - .95)*(v - .95)*2.8)*.48, spill = exp(-abs(v)*1.35)*(.16 + .8*uHot);
  gl_FragColor = lay(vec4(0.0, .02, .06, 1.0)*dark, light(vec3(.92,.99,1.0)*line + vec3(.45,.82,1.0)*(spill + tip*1.4)));
}`;

  const SNOW = [0.55, 0.64, 0.70], boxes = new Map(); // by card
  const dice = seed => () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };

  // The crystals on the frame of a box of w by h units: where, which way, how long and wide, and when they grow.
  function grove(w, h, seed) {
    const r = dice(seed), list = [];
    const put = (x, y, a, long, wide, late, drop = 0) => list.push({ x, y, a, long, wide, late, drop });
    for (const [x, y, a] of [[0, 0, -135], [w, 0, -45], [0, h, 135], [w, h, 45]]) {
      const n = 4 + Math.round(r() * 2);
      for (let i = 0; i < n; i++) {
        const t = n > 1 ? i / (n - 1) - 0.5 : 0, turn = ((a + t * 118 + (r() - 0.5) * 16) * Math.PI) / 180, near = 1 - Math.abs(t) * 1.1;
        put(x + (x ? -3 : 3) - Math.sin(turn) * t * 9, y + (y ? -3 : 3) + Math.cos(turn) * t * 9, turn, (9 + 15 * near) * (0.75 + 0.5 * r()), 3 + 3.4 * near, 0.1 + 0.25 * r());
      }
    }
    for (let x = 22 + 16 * r(); x < w - 20; x += 24 + 40 * r()) put(x, 1.5, ((-90 + (r() - 0.5) * 70) * Math.PI) / 180, 5 + 6 * r(), 2.2 + 1.8 * r(), 0.3 + 0.5 * r());
    for (const x of [0, w]) for (let y = 20 + 20 * r(); y < h - 16; y += 26 + 34 * r()) put(x + (x ? -2 : 2), y, (((x ? 0 : 180) + (r() - 0.5) * 80) * Math.PI) / 180, 5 + 6 * r(), 2.2 + 2 * r(), 0.25 + 0.5 * r());
    // icicles
    for (let x = 14 + 8 * r(); x < w - 12; x += 7 + 17 * r()) put(x, h - 1.5, Math.PI / 2, 5 + 15 * r() * r(), 1.5 + 1.5 * r(), 0.45 + 0.45 * r(), 1);
    return list;
  }
  function crystals(list, c, u, t) {
    const data = [];
    list.forEach((one, k) => {
      const g = out(seg(t, one.late * GROW, one.late * GROW + 0.42));
      if (g <= 0.02) return;
      const dx = Math.cos(one.a), dy = Math.sin(one.a), long = one.long * g, wide = one.wide * (0.5 + 0.5 * g), neck = one.drop ? 0.28 : 0.68, slim = one.drop ? 0.62 : 0.88;
      const at = (along, across, w) => [c.x + (one.x + dx * long * along - dy * wide * across * w) * u, c.y + (one.y + dy * long * along + dx * wide * across * w) * u, along * 0.999 + 2 * k, across];
      for (const side of [-1, 1]) {
        const base = at(0, side, 1), shoulder = at(neck, side, slim), tip = at(1, 0, 0), middle = at(0, 0, 0);
        tip[3] = side * 0.5; middle[3] = side * 0.001;
        data.push(...base, ...shoulder, ...tip, ...base, ...tip, ...middle);
      }
    });
    return new Float32Array(data);
  }
  // A blow at (x, y): lines that run out from it, with branches, and a few that join them.
  function blow(r, x, y, size, w, h) {
    const parts = [], rays = [];
    const walk = (px, py, a, long, s, thin, deep) => {
      const points = [[px, py, s]];
      let left = long;
      while (left > 0) {
        const step = Math.min(left, 6 + 11 * r());
        a += (r() - 0.5) * 0.85;
        const nx = px + Math.cos(a) * step, ny = py + Math.sin(a) * step;
        parts.push([px, py, s, nx, ny, s + step, thin * (0.35 + 0.65 * (left / long))]);
        px = nx; py = ny; s += step; left -= step;
        points.push([px, py, s]);
        if (px < 1 || py < 1 || px > w - 1 || py > h - 1) break;
        if (deep && r() < 0.42) walk(px, py, a + (r() < 0.5 ? -1 : 1) * (0.5 + 0.6 * r()), left * (0.35 + 0.4 * r()), s, thin * 0.7, 0);
      }
      return points;
    };
    const n = 5 + Math.round(r() * 2), first = r() * 6.28;
    for (let i = 0; i < n; i++) rays.push(walk(x, y, first + ((i + (r() - 0.5) * 0.55) * 6.283) / n, size * (0.45 + 0.75 * r()), 0, 1, 1));
    for (const k of [1, 2]) rays.forEach((ray, i) => {
      const a = ray[k], b = rays[(i + 1) % n][k];
      if (a && b && r() < 0.72 - 0.2 * k) parts.push([a[0], a[1], a[2], b[0], b[1], Math.max(a[2], b[2]) + 6, 0.6]);
    });
    return { x, y, parts, size, run: 0, hot: 1 };
  }
  // ---- the break --------------------------------------------------------------------------------
  // The ice as lumps of very different sizes: small ones round the places where it was struck, slabs in between.
  // Each is a body with a front, a back and slanting, broken sides. (ox, oy) is where it gives way first.
  function rubble(r, w, h, trees, blows, ox, oy) {
    const sites = [], put = (x, y) => { if (x > -4 && y > -4 && x < w + 4 && y < h + 4) sites.push([x, y]); };
    const near = (x, y, n, wide) => { for (let i = 0; i < n; i++) { const a = r() * 6.283, d = wide * Math.pow(r(), 0.75); put(x + Math.cos(a) * d, y + Math.sin(a) * d); } };
    const slabs = clamp(Math.round((w * h) / 12500), 5, 9);
    for (let i = 0; i < slabs; i++) {
      let best = null, far = -1;
      for (let k = 0; k < 4; k++) { const x = w * r(), y = h * r(), d = Math.min(400, ...sites.map(q => Math.hypot(q[0] - x, q[1] - y))); if (d > far) { far = d; best = [x, y]; } }
      put(...best);
    }
    near(ox, oy, 21, Math.min(w, h) * 0.19);
    for (const b of blows.slice(-4)) if (Math.hypot(b.x - ox, b.y - oy) > 30) near(b.x, b.y, 7, Math.min(w, h) * 0.1);
    near(w * r(), h * r(), 6, Math.min(w, h) * 0.12);
    for (let i = 0; i < 6; i++) put(...(r() < 0.5 ? [w * r(), r() < 0.5 ? 3 : h - 3] : [r() < 0.5 ? 3 : w - 3, h * r()]));
    const list = [], corners = [];
    for (const [x, y] of sites) {
      // what lies nearer to this place than to any other
      let shape = [[-4, -4], [w + 4, -4], [w + 4, h + 4], [-4, h + 4]];
      for (const [qx, qy] of sites) {
        if (qx === x && qy === y) continue;
        const nx = qx - x, ny = qy - y, m = (qx * qx + qy * qy - x * x - y * y) / 2, cutted = [];
        for (let i = 0; i < shape.length; i++) {
          const a = shape[i], b = shape[(i + 1) % shape.length], da = a[0] * nx + a[1] * ny - m, db = b[0] * nx + b[1] * ny - m;
          if (da <= 0) cutted.push(a);
          if ((da < 0 && db > 0) || (da > 0 && db < 0)) { const p = da / (da - db); cutted.push([mix(a[0], b[0], p), mix(a[1], b[1], p)]); }
        }
        shape = cutted;
        if (shape.length < 3) break;
      }
      if (shape.length < 3) continue;
      // no straight cuts: the long sides are notched
      const rough = [];
      shape.forEach((a, i) => {
        const b = shape[(i + 1) % shape.length], l = Math.hypot(b[0] - a[0], b[1] - a[1]), n = Math.min(3, Math.floor(l / 17));
        if (l < 1.5) return;
        rough.push(a);
        for (let k = 1; k <= n; k++) { const p = (k + (r() - 0.5) * 0.5) / (n + 1), off = (r() - 0.42) * Math.min(6, l * 0.13); rough.push([mix(a[0], b[0], p) - ((b[1] - a[1]) / l) * off, mix(a[1], b[1], p) + ((b[0] - a[0]) / l) * off]); }
      });
      if (rough.length < 3) continue;
      corners.push(rough[Math.floor(r() * rough.length)]);
      const one = lump(r, rough);
      if (one) list.push(one);
    }
    for (const one of list) {
      const dx = one.x - ox, dy = one.y - oy, d = Math.hypot(dx, dy) || 1, small = clamp(1 - one.r / 34), push = (26 + 210 * small * small) * (0.4 + 0.9 * r()) / (1 + d / 120);
      one.lag = 0.13 + 0.24 * (d / Math.hypot(w, h)) + 0.13 * r() * (1 - small * 0.5);
      one.v = [(dx / d) * push + (r() - 0.5) * 26, (dy / d) * push * 0.6 - 110 * small * r(), 30 + 120 * r() * (0.4 + small)];
      const lean = 0.7 + 1.5 * r() + 7 * small * small * r();
      one.w = [-lean * (0.5 + 0.7 * r()), (r() - 0.5) * lean * 1.4, (r() - 0.5) * lean * 1.1];
    }
    // The crystals break off the frame and the icicles drop.
    for (const t of trees) {
      const dx = Math.cos(t.a), dy = Math.sin(t.a), neck = t.drop ? 0.28 : 0.68, slim = t.drop ? 0.62 : 0.88, at = (along, across) => [t.x + dx * t.long * along - dy * t.wide * across, t.y + dy * t.long * along + dx * t.wide * across];
      const one = lump(r, [at(0, -1), at(neck, -slim), at(1, 0), at(neck, slim), at(0, 1)], t.wide * 0.8);
      if (!one) continue;
      one.lag = 0.05 + 0.3 * r();
      one.v = [dx * 34 * r() + (r() - 0.5) * 20, t.drop ? 10 : dy * 40 * r() - 20 * r(), 20 + 50 * r()];
      one.w = t.drop ? [0, 0, (r() - 0.5) * 2.4] : [(r() - 0.5) * 9, (r() - 0.5) * 9, (r() - 0.5) * 9];
      list.push(one);
    }
    // Crumbs out of the seams.
    for (let i = 0; i < 74; i++) {
      const [x, y] = corners[Math.floor(r() * corners.length)] || [w / 2, h / 2];
      list.push(crumb(r, x, y, 1.3 + 3.4 * r() * r(), 0.1 + 0.32 * r(), 0.6 + 0.8 * r()));
    }
    return list.filter(Boolean);
  }
  const still = () => [1, 0, 0, 0, 1, 0, 0, 0, 1];
  function crumb(r, x, y, size, lag, wild) {
    const a = r() * 6.28, shape = Array.from({ length: 4 }, (_, i) => [x + size * (0.7 + 0.6 * r()) * Math.cos(a + i * 1.57 + r() * 0.6), y + size * (0.7 + 0.6 * r()) * Math.sin(a + i * 1.57 + r() * 0.6)]);
    const one = lump(r, shape, size * 0.8), way = r() * 6.28, v = 150 * wild * r();
    return one && Object.assign(one, { lag, v: [Math.cos(way) * v, Math.sin(way) * v * 0.6 - 70 * wild, 20 + 130 * r()], w: [(r() - 0.5) * 20, (r() - 0.5) * 20, (r() - 0.5) * 20] });
  }
  // A body from its outline: a ring in front, the outline itself, a ring behind, and a middle for the front and the back.
  function lump(r, shape, thick = 0) {
    let x = 0, y = 0, area = 0;
    const n = shape.length;
    shape.forEach((p, i) => { const q = shape[(i + 1) % n]; x += p[0] / n; y += p[1] / n; area += p[0] * q[1] - q[0] * p[1]; });
    if (Math.abs(area) < (thick ? 0.2 : 3)) return null;
    if (area < 0) shape = [...shape].reverse();
    const size = Math.sqrt(Math.abs(area) / 2), T = thick || clamp(size * 0.30 * (0.75 + 0.6 * r()), 2.4, 13), dots = [], faces = [];
    const ring = (f, z, wild, e) => { for (const p of shape) { const k = clamp(f + (r() - 0.5) * wild, 0.2, 1); dots.push([(p[0] - x) * k, (p[1] - y) * k, z * (0.75 + 0.5 * r()), e]); } };
    ring(0.80, T, 0.26, 1); ring(1, T * 0.22 * (r() - 0.5), 0, -1); ring(0.70, -T, 0.34, 1);
    dots.push([(r() - 0.5) * size * 0.3, (r() - 0.5) * size * 0.3, T * (1 + 0.3 * r()), 0], [(r() - 0.5) * size * 0.3, (r() - 0.5) * size * 0.3, -T * (1.05 + 0.4 * r()), 0]);
    const face = (a, b, c) => {
      const [p, q, s] = [dots[a], dots[b], dots[c]], u = [q[0] - p[0], q[1] - p[1], q[2] - p[2]], v = [s[0] - p[0], s[1] - p[1], s[2] - p[2]];
      const m = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]], l = Math.hypot(...m) || 1;
      faces.push([a, b, c, m[0] / l, m[1] / l, m[2] / l]);
    };
    for (let i = 0; i < n; i++) {
      const j = (i + 1) % n;
      face(3 * n, i, j); face(i, n + i, j); face(j, n + i, n + j); face(n + i, 2 * n + i, n + j); face(n + j, 2 * n + i, 2 * n + j); face(3 * n + 1, 2 * n + j, 2 * n + i);
    }
    return { x, y, z: 0, home: [x, y], r: size, dots, faces, m: still(), depth: r(), seed: 40 * r(), milk: Math.floor(r() * 9), shape, hits: 0, rest: null };
  }
  // A slab that comes down hard breaks again: the halves lie as the slab lay.
  function halves(r, one) {
    const a = r() * 3.14, nx = Math.cos(a), ny = Math.sin(a), m = one.home[0] * nx + one.home[1] * ny + (r() - 0.5) * one.r * 0.5, parts = [[], []], { shape } = one;
    shape.forEach((p, i) => {
      const q = shape[(i + 1) % shape.length], dp = p[0] * nx + p[1] * ny - m, dq = q[0] * nx + q[1] * ny - m;
      parts[dp > 0 ? 0 : 1].push(p);
      if (dp * dq < 0) { const k = dp / (dp - dq), cut = [mix(p[0], q[0], k) + (r() - 0.5) * 2, mix(p[1], q[1], k) + (r() - 0.5) * 2]; parts[0].push(cut); parts[1].push([...cut]); }
    });
    return parts.filter(part => part.length > 2).map((part, i) => {
      const half = lump(r, part);
      if (!half) return null;
      const dx = half.x - one.home[0], dy = half.y - one.home[1], g = one.m, side = i ? -1 : 1, across = g[0] * nx + g[1] * ny;
      return Object.assign(half, { x: one.x + g[0] * dx + g[1] * dy, y: one.y + g[3] * dx + g[4] * dy, z: one.z + g[6] * dx + g[7] * dy, m: g, milk: one.milk, seed: one.seed, lag: 0, broke: (one.broke || 0) + 1, v: [side * across * (40 + 60 * r()) + one.v[0] * 0.5, -(10 + 55 * r()), one.v[2] * 0.3], w: one.w.map(v => v * 0.6 + (r() - 0.5) * 5) });
    }).filter(Boolean);
  }
  // Turns a body a little further.
  function roll(m, [wx, wy, wz], dt) {
    const a = Math.hypot(wx, wy, wz) * dt;
    if (a < 1e-5) return m;
    const x = (wx * dt) / a, y = (wy * dt) / a, z = (wz * dt) / a, c = Math.cos(a), s = Math.sin(a), q = 1 - c;
    const k = [c + x * x * q, x * y * q - z * s, x * z * q + y * s, x * y * q + z * s, c + y * y * q, y * z * q - x * s, x * z * q - y * s, y * z * q + x * s, c + z * z * q], o = [];
    for (let i = 0; i < 9; i += 3) for (let j = 0; j < 3; j++) o.push(k[i] * m[j] + k[i + 1] * m[j + 3] + k[i + 2] * m[j + 6]);
    return o;
  }
  const PULL = 780, STAY = 0.13, MELT = 0.4, EYE = 620;
  // Lets the lumps fall until they lie under the box. land(lump, x, y, speed) hears of each that comes down.
  function fall(list, t, dt, w, h, land) {
    for (const one of list) {
      if (one.rest !== null) one.rest += dt;
      if (t < one.lag || (one.rest !== null && !one.slip)) continue;
      one.v[1] += PULL * dt;
      if (one.slip) one.v[1] = Math.min(one.v[1] * Math.exp(-dt * 9), 90);
      one.x += one.v[0] * dt; one.y += one.v[1] * dt; one.z = Math.min(75, one.z + one.v[2] * dt);
      if (one.x < -6 || one.x > w + 6) one.v[0] *= Math.exp(-dt * 14);
      one.m = roll(one.m, one.w, dt);
      const floor = h + 4 + 16 * one.depth - one.r * 0.36;
      if (one.y < floor || one.v[1] < 0 || one.slip) continue;
      if (one.hits === 0 && (one.r > 10 ? one.broke > 2 : one.depth < 0.8)) { one.slip = true; one.rest = 0; land(one, one.v[1]); continue; }
      one.y = floor;
      const speed = one.v[1];
      if (one.hits++ === 0) land(one, speed);
      if (one.hits > 1 || speed < 90) { one.rest = 0; continue; }
      one.v = [one.v[0] * 0.55 + (Math.random() - 0.5) * 50, -speed * (0.16 + 0.14 * Math.random()), one.v[2] * 0.3];
      one.w = one.w.map(v => v * 0.55 + (Math.random() - 0.5) * 3.2);
    }
  }
  let store = new Float32Array(8 * 3 * 2400);
  // All lumps as triangles, the far ones first. Only the faces that look this way.
  function bodies(list, c, u, w, h, shown) {
    let k = 0;
    const cx = w / 2, cy = h / 2;
    list.sort((a, b) => a.z - b.z);
    for (const one of list) {
      const gone = one.rest === null ? 0 : one.slip ? seg(one.rest, 0, 0.2) : seg(one.rest, STAY * (0.4 + one.depth), STAY * (0.4 + one.depth) + MELT);
      if (gone >= 1) continue;
      const { m, dots } = one, left = shown * (1 - ease(gone)), size = 1 - 0.35 * gone;
      for (const p of dots) {
        const X = (m[0] * p[0] + m[1] * p[1] + m[2] * p[2]) * size, Y = (m[3] * p[0] + m[4] * p[1] + m[5] * p[2]) * size, Z = one.z + (m[6] * p[0] + m[7] * p[1] + m[8] * p[2]) * size, near = EYE / Math.max(120, EYE - Z);
        p.sx = c.x + (cx + (one.x + X - cx) * near) * u; p.sy = c.y + (cy + (one.y + Y - cy) * near) * u;
      }
      for (const [a, b, d, nx, ny, nz] of one.faces) {
        const p = dots[a], q = dots[b], s = dots[d];
        if ((q.sx - p.sx) * (s.sy - p.sy) - (q.sy - p.sy) * (s.sx - p.sx) <= 0) continue;
        if (k + 24 > store.length) { const more = new Float32Array(store.length * 2); more.set(store); store = more; }
        const X = m[0] * nx + m[1] * ny + m[2] * nz, Y = m[3] * nx + m[4] * ny + m[5] * nz;
        for (const o of [p, q, s]) {
          store[k++] = o.sx; store[k++] = o.sy;
          store[k++] = one.home[0] + o[0] + o[2] * 1.3 + one.seed; store[k++] = one.home[1] + o[1] - o[2] * 0.9;
          store[k++] = X; store[k++] = Y; store[k++] = o[3]; store[k++] = left * 0.9 + 0.05 + 2 * one.milk;
        }
      }
    }
    return store.subarray(0, k);
  }

  function wear({ card, now }) {
    let one = boxes.get(card);
    if (!one) boxes.set(card, (one = { card, seed: 1 + Math.floor(Math.random() * 1e6), blows: [], ring: 9 }));
    stage.keep("ice " + card.id, card, late => start(one, late), now);
  }
  function start(one, late) {
    const { card } = one, r = dice(one.seed), lifted = [...card.querySelectorAll(".bar-container")];
    let bits = null, trees = null, size = "", broken = null, shake = 9, flash = 9, shaken = false;
    const act = stage.add({
      cards: [card], on: card, secs: Infinity, z: 3, margin: 70,
      over() { lifted.forEach(stage.drop); if (shaken) stage.tilt(card, null); if (one.act === this) one.act = null; },
      paint(s, t, dt) {
        if (!s.seen(card.querySelector(".card-front"))) return this.stop();
        const c = s.shell(card), u = s.unit(lifted[0]), w = c.w / u, h = c.h / u, clear = s.clear(card, c, u), age = late ? 9 : t;
        bits ||= stage.swarm(u);
        if (size !== (size = w.toFixed(0) + "x" + h.toFixed(0))) trees = grove(w, h, one.seed);
        shake += dt; flash += dt; one.ring += dt;
        const at = (x, y) => [c.x + x * u, c.y + y * u], heart = [(clear[0] + clear[2]) / 2, (clear[1] + clear[3]) / 2];
        const look = { uSeed: one.seed % 97, uS: [w, h], uHeart: heart, uRing: clamp(one.ring / 0.9) % 1, uClear: clear, uGrow: ease(seg(age, 0, GROW)) };
        // A blow shakes the box for a moment. The ice takes the rest.
        const k = shake > 0.3 ? 0 : Math.exp(-shake * 13) * (broken === null ? 2.4 : 5);
        if (k > 0.05) stage.tilt(card, { x: k * Math.sin(shake * 95), y: k * 0.7 * Math.cos(shake * 78), rz: k * 0.09 * Math.sin(shake * 70) });
        else if (shaken) stage.tilt(card, null);
        shaken = k > 0.05;
        if (!late && t > GROW * 0.8 && !one.closed) {
          one.closed = true; flash = 0;
          for (let i = 0; i < 26; i++) { const e = r() * 2 * (w + h), p = e < w ? [e, 0] : e < w + h ? [w, e - w] : e < 2 * w + h ? [e - w - h, h] : [0, e - 2 * w - h]; bits.toss(1, at(...p), { speed: 46, color: [0.75, 0.95, 1], life: 0.7, lift: 12, fall: 20 }); }
        }
        if (broken === null) {
          const hot = 0.55 * Math.exp(-flash * 9);
          s.draw(s.program("ice-pane", FLAT, PANE), { ...look, uFlash: hot * 0.6 }, s.plate(c, u, -8, -8, w + 8, h + 8), 4);
          const grown = crystals(trees, c, u, age);
          if (grown.length) s.draw(s.program("ice-crystal", FLAT, CRYSTAL), { uFlash: hot }, grown, grown.length / 4, "triangles");
          for (const b of one.blows) {
            b.run += dt; b.hot = Math.exp(-b.run * 6);
            const mesh = s.web(b.parts, c, u, clear);
            if (mesh.length) s.draw(s.program("ice-crack", FLAT, CRACK), { uRun: out(seg(b.run, 0, 0.16)) * b.size * 2.2, uHot: b.hot }, mesh, mesh.length / 4, "triangles");
          }
          // Rime that comes loose now and then.
          if (age > 2 && Math.random() < dt * 1.6) bits.toss(1, at(Math.random() * w, 2), { speed: 6, color: [0.75, 0.92, 1], life: 1.8, fall: 16, size: 0.8 });
        } else {
          broken += dt;
          // It goes white, stands for a moment in its cracks, and comes down.
          const white = ease(seg(broken, 0, 0.12)), thin = 1 - ease(seg(broken, 0.07, 0.17));
          if (thin > 0) s.draw(s.program("ice-pane", FLAT, PANE), { ...look, uGrow: 1, uRing: 0, uFlash: 0.55 * white }, s.plate(c, u, -8, -8, w + 8, h + 8), 4);
          fall(one.pieces, broken, dt, w, h, (piece, speed) => {
            const p = at(piece.x, piece.y + piece.r * 0.4), hard = clamp(speed / 520) * clamp(piece.r / 26, 0.15, 1.4);
            if (piece.r < 5) return;
            if (piece.r > 10 && (piece.broke || 0) < 3) { const parts = halves(Math.random, piece); if (parts.length > 1) { one.late.push(...parts); piece.gone = true; } }
            for (let i = 0; i < Math.round(1 + 4 * hard); i++) {
              const bit = crumb(Math.random, piece.x + (Math.random() - 0.5) * piece.r, piece.y - 2, 1.2 + 2.6 * Math.random() ** 2, 0, 0.45);
              if (bit) one.late.push(Object.assign(bit, { depth: piece.depth, z: piece.z }));
            }
            bits.toss(Math.round(1 + 2.4 * hard), p, { speed: 34 + 30 * hard, color: SNOW, kind: 3, life: 0.75, lift: 9, fall: 10, spread: piece.r, size: 0.7 + 0.9 * hard });
          });
          if (one.late.length) one.pieces = [...one.pieces.filter(piece => !piece.gone), ...one.late.splice(0)];
          const mesh = bodies(one.pieces, c, u, w, h, ease(seg(broken, 0.03, 0.12)));
          if (mesh.length) s.draw(s.program("ice-lump", LUMP_V, LUMP, ["a", "b"]), {}, mesh, mesh.length / 8, "triangles");
          if (!mesh.length && broken > 0.5 && !bits.busy) return this.stop();
        }
        bits.fly(dt);
        this.calm = broken === null && age > 1.6 && shake > 0.5 && one.ring > 1 && !bits.busy;
      },
    });
    if (!act) return null;
    if (late) one.closed = true;
    lifted.forEach(stage.lift);
    one.act = act;
    one.strike = () => {
      if (!bits || broken !== null) return;
      const s = stage.tools, c = s.shell(card), u = s.unit(lifted[0]), w = c.w / u, h = c.h / u, clear = s.clear(card, c, u);
      // Somewhere in the open, away from the last ones.
      let best = null, far = -1;
      for (let i = 0; i < 14; i++) {
        const x = w * (0.12 + 0.76 * r()), y = h * (0.1 + 0.8 * r()), d = Math.min(120, ...one.blows.map(b => Math.hypot(b.x - x, b.y - y))) * s.away(clear, x, y);
        if (d > far) { far = d; best = [x, y]; }
      }
      const b = blow(r, ...best, Math.min(w, h) * (0.34 + 0.14 * r()), w, h), p = [c.x + b.x * u, c.y + b.y * u];
      one.blows.push(b);
      if (one.blows.length > 8) one.blows.shift();
      shake = 0;
      bits.toss(16, p, { speed: 190, color: [0.72, 0.93, 1], kind: 2, life: 0.5, lift: 40, spread: 8, size: 1.15 });
      bits.toss(9, p, { speed: 90, color: [0.85, 0.97, 1], life: 0.35, spread: 6 });
      bits.toss(3, p, { speed: 26, color: [0.5, 0.66, 0.78], kind: 3, life: 0.6, spread: 10 });
    };
    one.shatter = () => {
      if (broken !== null) return;
      broken = shake = 0; one.act = null; act.calm = false;
      const s = stage.tools, c = s.shell(card), u = s.unit(lifted[0]), w = c.w / u, h = c.h / u;
      const last = one.blows.at(-1), from = last ? [last.x, last.y] : [w * (0.3 + 0.4 * r()), h * (0.45 + 0.2 * r())];
      one.pieces = rubble(r, w, h, trees || [], one.blows, ...from);
      one.late = [];
      // Snow out of the cracks.
      for (let i = 0; i < 9; i++) { const near = i < 4, x = near ? from[0] + (r() - 0.5) * 50 : w * r(), y = near ? from[1] + (r() - 0.5) * 40 : h * r(); bits?.toss(2, [c.x + x * u, c.y + y * u], { speed: near ? 90 : 40, color: SNOW, kind: 3, life: 0.8, lift: 4, fall: 40, spread: 26, size: near ? 2 : 1.4 }); }
      bits?.toss(46, [c.x + from[0] * u, c.y + from[1] * u], { speed: 210, color: [0.5, 0.56, 0.6], life: 0.8, lift: 40, spread: 60, fall: 420, size: 0.55 });
    };
    return act;
  }
  function bare(card, now) {
    const one = boxes.get(card);
    if (!one) return;
    boxes.delete(card);
    const act = stage.free("ice " + card.id);
    if (now) act?.stop(); else if (act) one.shatter();
  }

  stage.warm(["ice-pane", FLAT, PANE], ["ice-crystal", FLAT, CRYSTAL], ["ice-crack", FLAT, CRACK], ["ice-lump", LUMP_V, LUMP, ["a", "b"]]);
  window.iceBlock = {
    wear, bare,
    hit(card) { const one = boxes.get(card); if (one?.act) one.strike(); return Boolean(one); },
    mend(card) { const one = boxes.get(card); if (one) one.ring = 0; },
    worn: card => boxes.has(card),
  };
})();
