// Aspect of the Turtle: two halves of a thick shell slam shut over the Hunter's box and stay until the aspect ends.
//
//   turtleShell.wear({ card, now })   the shell is on. The halves swing shut and lock into each other, and now skips that
//   turtleShell.glance(card)          an attack missed: it scrapes along the shell, leaves a scar and is thrown off
//   turtleShell.thud(card)            a blow got through, weaker: the whole shell takes it
//   turtleShell.bare(card, now)       the halves swing open. now takes them away at once
//
// Closed, the rim round the frame stays solid. The plates over the middle thin out to clear horn, so that all text can
// be read, and turn solid again where something strikes them. The shell lies round the box, not on its front, so the
// card turns inside it. Everything is measured in units from the corner of the box.
(() => {
  const { fxStage: stage } = window;
  if (!stage) return;
  const { HEAD, CLEAR, FLAT, clamp, seg, ease, out, mix } = stage.tools;
  const SHUT = 0.40, CLEARS = 1.15, OPENS = 0.80; // seconds until it is shut, until the text shows again, and to open
  const WIDE = 112, EYE = 900;                    // how far the halves stand open, in degrees, and from how far they are seen

  // A plate of the shell. E.x: units from its edge, E.y: its number, plus .5 for the rim, E.zw: which way it slopes.
  const PLATE_V = `
attribute vec4 a; attribute vec4 b; uniform vec2 uSize; uniform mat3 uTilt; varying highp vec2 P; varying highp vec4 E;
void main(){ P = a.zw; E = b; vec3 q = uTilt*vec3(a.xy, 1.0); gl_Position = vec4(q.x/uSize.x*2.0 - q.z, q.z - q.y/uSize.y*2.0, 0.0, q.z); }`;
  const PLATE = HEAD + CLEAR + `
varying highp vec4 E;
uniform vec2 uS, uTurn; uniform float uKind, uThin, uSeam, uOn, uNotch, uBack; uniform vec4 uHit;
float rnd(float n){ return fract(sin(n*12.9898 + 4.1)*43758.5453); }
void main(){
  float k = floor(E.y + .01), rim = step(.25, fract(E.y + .01)), h = rnd(k), d = E.x, far = min(1.0, length(E.zw));
  vec2 p = P, q = min(p, uS - p);
  float n = tex(p*.0085 + h).r, g = tex(p*.043 + h).g, f = tex(p*.13 + .3).g;
  // growth rings: every step a little lower than the one before
  float ph = (d + (n - .5)*(rim > .5 ? 1.2 : 3.6) + (g - .5)*.35)/(rim > .5 ? 3.3 : 6.8), s = fract(ph), step1 = ramp(.0, .22, s), groove = 1.0 - ramp(.0, .13, s)*ramp(1.0, .93, s);
  float bevel = ramp(rim > .5 ? 4.2 : 6.5, .6, d);
  vec2 way = E.zw/max(.12, length(E.zw));
  vec3 N = normalize(vec3(E.zw*(rim > .5 ? .55 : .42) + way*(1.25*bevel + .62*(1.0 - step1)*ramp(.02, .2, far)) + (vec2(tex(p*.012 + h).r, tex(p*.012 + h + .37).r) - .5)*.8 + (vec2(g, tex(p*.043 + h + .37).g) - .5)*.16 + (vec2(f, tex(p*.13 + .71).g) - .5)*.10, 1.0));
  N = vec3(N.x*uTurn.x + N.z*uTurn.y, N.y, N.z*uTurn.x - N.x*uTurn.y);
  vec3 L = normalize(vec3(-.46 + .10*sin(uT*.31), -.62, .63));
  float day = sat(dot(N, L)), lit = .16 + 1.02*day*day + .18*day;
  // horn: dark olive at the edges, amber in the middle, with rays that run outwards
  float ray = ramp(.42, .66, tex(vec2(atan(E.w, E.z)*.16 + h*3.0, far*.03 + h)).r*.6 + tex(vec2(atan(E.w, E.z)*.32 + h*5.0, far*.02 + h)).g*.4), core = 1.0 - far;
  vec3 c = mix(vec3(.075,.092,.040), vec3(.41,.300,.115), sat(core*1.15 - .10 + .60*ray*ramp(.02, .30, core)*(1.0 - core*.6) + (n - .5)*.35));
  c = mix(c, vec3(.170,.195,.082), .55*rim + .22*h*(1.0 - rim));
  c *= .80 + .30*rnd(floor(ph) + k*7.0) + .10*g + .06*f;
  c = mix(c, vec3(.026,.028,.012), groove*.50);
  c = c*lit*1.75 + vec3(.95,.93,.70)*pow(sat(dot(N, normalize(L + vec3(0.0, 0.0, 1.0)))), 34.0)*(.30 + .5*f)*.75;
  c += vec3(.10,.16,.04)*pow(1.0 - sat(N.z), 2.0);                            // some light comes through where it is thin
  float gap = ramp(1.15, .25, d);
  c *= 1.0 - .88*gap;
  // the middle: clear horn, held by its ridges
  float inn = min(q.x, q.y), ridge = max(bevel*.62, groove*.16)*(1.0 - gap*.3), free = open(p, 15.0);
  float thin = min(.085 + .085*day + ridge*.48 + .18*ramp(44.0, 14.0, inn), .86)*mix(.16, 1.0, free)*mix(1.0, .34, uBack);
  float hit = uHit.w*ramp(uHit.z, uHit.z*.35, length((p - uHit.xy)*vec2(.72, 1.0)) + (n - .5)*26.0)*mix(.30, 1.0, free);
  float al = rim > .5 ? .985 : mix(.975, min(.97, thin + hit), uThin);
  if (uKind > 1.5) {                                                           // the hollow inside
    c = mix(vec3(.13,.115,.075), vec3(.42,.38,.27), sat(.35 + .8*core))*(.45 + .35*abs(uTurn.x) + .5*(g - .5))*(1.0 - .6*gap); al = 1.0;
  } else if (uKind > .5) {                                                     // the sides of a plate
    c = mix(vec3(.060,.055,.026), vec3(.21,.18,.085), sat(.5 + .5*E.z)*(.5 + .7*g)); al = mix(1.0, al, uThin*(1.0 - rim));
  } else {                                                                     // the light that runs through the seams when it locks
    float run = bell((abs(p.x - uS.x*.5) - uSeam*uS.x*.62)/30.0)*step(.001, uSeam)*(1.0 - uSeam);
    c += vec3(.62,.92,.34)*exp(-d/1.7)*run*1.7; al = min(1.0, al + exp(-d/2.4)*run*.7);
  }
  // the corner button keeps its place
  al *= 1.0 - step(0.0, q.x)*step(0.0, q.y)*ramp(-3.0, -1.0, p.x - uS.x + uNotch - p.y);
  gl_FragColor = vec4(c, 1.0)*al*uOn;
}`;
  // A scar: a dark groove with a pale lip. P.x: the way along it, P.y: across.
  const SCAR = HEAD + `
uniform float uRun, uHot, uOn;
void main(){
  if (P.x > uRun) discard;
  float n = tex(vec2(P.x*.033, .2)).g, v = P.y*2.3 + (n - .5)*.9, body = exp(-v*v*1.5), lip = exp(-(v + 1.05)*(v + 1.05)*2.6), hot = uHot*exp(-(uRun - P.x)/34.0);
  gl_FragColor = lay(vec4(.020,.018,.006, 1.0)*body*.86, vec4(.80,.74,.50, 1.0)*lip*(.36 + .4*n))*uOn + light(vec3(1.0,.72,.30)*body*hot*1.3 + vec3(1.0,.95,.80)*exp(-v*v*7.0)*hot);
}`;
  // The blow itself: a flat streak of steel light. P.x: the way along, P.y: across.
  const STREAK = HEAD + `
uniform float uHead, uLong;
void main(){
  float s = (uHead - P.x)/uLong; if (s < 0.0 || s > 1.0) discard;
  // a blade of light: sharp in front, widest behind its tip, drawn out to nothing
  float wide = 11.0*ramp(0.0, .30, s)*pow(1.0 - s, .85) + .35, v = P.y/wide, n = tex(vec2((P.x - uHead)*.004, P.y*.045)).g;
  float core = ramp(1.0, .15, abs(v + .25)), halo = exp(-abs(P.y)/6.5)*ramp(0.0, .06, s)*ramp(17.0, 9.0, abs(P.y));
  float fade = pow(1.0 - s, 1.5);
  vec4 blade = vec4(mix(vec3(1.0,.62,.24), vec3(1.0,.98,.93), ramp(.25, .85, core)), 1.0)*core*(.62 + .5*n);
  gl_FragColor = lay(light(vec3(1.0,.55,.20)*halo*.55), min(blade, vec4(1.0)))*fade;
}`;

  const HORN = [0.34, 0.30, 0.13], DUST = [0.36, 0.33, 0.24], SPARK = [1, 0.66, 0.24], boxes = new Map(); // by card
  const dice = seed => () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  // A point on the frame of a box, for a number from 0 to 1.
  const edge = (e, w, h) => ((e *= 2 * (w + h)), e < w ? [e, 0] : e < w + h ? [w, e - w] : e < 2 * w + h ? [e - w - h, h] : [0, e - 2 * w - h]);

  // The plates over a box of w by h units: a rim that reaches `inn` units over it and `off` units past it, and rows of
  // big plates in between. Those of the middle row stand between those of the others, so the halves have teeth.
  function plates(w, h, inn, off, seed) {
    const r = dice(seed), list = [];
    const add = (shape, rim, at) => {
      const n = shape.length;
      let x = 0, y = 0, area = 0;
      shape.forEach(([px, py], i) => { const [qx, qy] = shape[(i + 1) % n]; x += px / n; y += py / n; area += px * qy - qx * py; });
      if (area < 0) shape.reverse();
      if (at) [x, y] = at;
      // Each corner slopes away from the plate, between its two sides.
      const slopes = shape.map((p, i) => { const a = shape[(i + n - 1) % n], b = shape[(i + 1) % n], v = [b[1] - a[1], a[0] - b[0]], l = Math.hypot(...v) || 1; return [v[0] / l, v[1] / l]; });
      const deep = shape.reduce((sum, p, i) => { const q = shape[(i + 1) % n], l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1; return sum + Math.abs((q[0] - p[0]) * (p[1] - y) - (p[0] - x) * (q[1] - p[1])) / l; }, 0) / n;
      list.push({ x, y, shape, slopes, deep, rim, id: list.length + (rim ? 0.5 : 0), left: x < w / 2 + (rim ? 0 : 12) });
    };
    // The middle.
    const L = inn, R = w - inn, B = h - inn, rows = 3, high = (B - L) / rows, across = Math.max(3, Math.round((R - L) / (high * 1.22))) | 1, sites = [], cut = Math.min(20, inn * 1.4);
    // The outer rows have an even number of plates, so that the seam between the halves runs there, and the middle row an odd one.
    for (let j = 0; j < rows; j++) {
      const n = j === 1 ? across : across + 1, size = (R - L) / (j === 1 ? n : n - 0.25);
      for (let i = 0; i < n; i++) sites.push([w / 2 + (i - (n - 1) / 2) * size + (r() - 0.5) * size * 0.07, L + (j + 0.5) * high + (j - 1) * high * 0.04 + (r() - 0.5) * high * 0.06]);
    }
    for (const [x, y] of sites) {
      // what lies nearer to this place than to any other
      let shape = [[L + cut, L], [R - cut, L], [R, L + cut], [R, B - cut], [R - cut, B], [L + cut, B], [L, B - cut], [L, L + cut]];
      for (const [qx, qy] of sites) {
        if (qx === x && qy === y) continue;
        const nx = qx - x, ny = qy - y, m = (qx * qx + qy * qy - x * x - y * y) / 2, kept = [];
        shape.forEach((a, i) => {
          const b = shape[(i + 1) % shape.length], da = a[0] * nx + a[1] * ny - m, db = b[0] * nx + b[1] * ny - m;
          if (da <= 0) kept.push(a);
          if ((da < 0 && db > 0) || (da > 0 && db < 0)) { const p = da / (da - db); kept.push([mix(a[0], b[0], p), mix(a[1], b[1], p)]); }
        });
        shape = kept;
      }
      shape = shape.filter((a, i) => { const b = shape[(i + 1) % shape.length]; return Math.hypot(a[0] - b[0], a[1] - b[1]) > 2; }); // no two corners on one spot
      if (shape.length > 2) add(shape, false);
    }
    // The rim: one plate on every corner and a row along each side, with round outer edges.
    const c = inn + Math.min(17, inn * 1.5), mid = (inn - off) / 2 + 1, rr = off + 8, o = -off;
    for (let side = 0; side < 4; side++) {
      const long = side % 2 ? h : w, n = Math.max(2, 2 * Math.round((long - 2 * c) / (inn > 12 ? 128 : 100))), spot = [c], on = ([x, y]) => [[x, y], [w - y, x], [w - x, h - y], [y, h - x]][side];
      for (let i = 1; i < n; i++) spot.push(c + ((long - 2 * c) * (i + (i === n / 2 ? 0 : (r() - 0.5) * 0.16))) / n);
      spot.push(long - c);
      add([[c, inn], [inn + cut * 0.6, inn], [inn, inn + cut * 0.6], [inn, c], [o + 1.2, c], [o + 0.4, rr], [o + rr * 0.32, o + rr * 0.32], [rr, o + 0.4], [c, o + 1.2]].map(on), true, on([mid, mid]));
      for (let i = 0; i < n; i++) {
        const x0 = spot[i], x1 = spot[i + 1], l = (x1 - x0) * 0.26;
        add([[x0, inn], [x0, o + 1.2], [x0 + l, o - 1.2], [(x0 + x1) / 2, o - 2.8], [x1 - l, o - 1.2], [x1, o + 1.2], [x1, inn]].map(on), true);
      }
    }
    return list;
  }
  // One half as triangles, its hinge on its own side of the box. angle: how far it stands open, in degrees.
  function half(list, left, angle, c, u, w, h, off, thick) {
    const a = (angle * Math.PI) / 180, co = Math.cos(a), si = Math.sin(a), hx = left ? -off : w + off, cx = w / 2, cy = h / 2;
    const at = (x, y, z) => {
      const dx = x - hx, X = hx + dx * co + (left ? -1 : 1) * z * si, Z = Math.abs(dx) * si + z * co, k = EYE / (EYE - Z);
      return [c.x + (cx + (X - cx) * k) * u, c.y + (cy + (y - cy) * k) * u];
    };
    const top = [], side = [], inner = [];
    let faces = 0;
    for (const one of list) {
      if (one.left !== left) continue;
      const n = one.shape.length, z = one.rim ? thick * 1.35 : thick, up = at(one.x, one.y, z * 1.25), low = at(one.x, one.y, 0), ring = one.shape.map(([x, y]) => at(x, y, z)), base = one.shape.map(([x, y]) => at(x, y, 0));
      one.shape.forEach((p, i) => {
        const j = (i + 1) % n, q = one.shape[j], [px, py] = one.slopes[i], [qx, qy] = one.slopes[j], l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1, lit = ((q[0] - p[0]) * 0.62 - (q[1] - p[1]) * 0.5) / l;
        faces ||= (ring[j][0] - ring[i][0]) * (up[1] - ring[i][1]) - (ring[j][1] - ring[i][1]) * (up[0] - ring[i][0]);
        top.push(...ring[i], p[0], p[1], 0, one.id, px, py, ...ring[j], q[0], q[1], 0, one.id, qx, qy, ...up, one.x, one.y, one.deep, one.id, 0, 0);
        inner.push(...base[i], p[0], p[1], 0, one.id, px, py, ...base[j], q[0], q[1], 0, one.id, qx, qy, ...low, one.x, one.y, one.deep, one.id, 0, 0);
        const A = [...ring[i], ...p, 3, one.id, lit, 0], B = [...ring[j], ...q, 3, one.id, lit, 0], C = [...base[i], ...p, 3, one.id, lit - 0.5, 0], D = [...base[j], ...q, 3, one.id, lit - 0.5, 0];
        side.push(...A, ...B, ...C, ...B, ...D, ...C);
      });
    }
    return { top: new Float32Array(top), side: new Float32Array(side), inner: new Float32Array(inner), front: faces > 0, turn: [co, left ? -si : si] };
  }

  // A phone's right box stands at the edge of the page. Pushed over it, it would make the page wider for a moment.
  const tight = card => document.documentElement.clientWidth - card.getBoundingClientRect().right < 14;

  function wear({ card, now }) {
    let one = boxes.get(card);
    if (!one) boxes.set(card, (one = { card, seed: 1 + Math.floor(Math.random() * 1e6), scars: [] }));
    stage.keep("turtle " + card.id, card, late => start(one, late), now, true);
  }
  function start(one, late) {
    const { card } = one, bars = [...card.querySelectorAll(".bar-container")], r = dice(one.seed + 77);
    let bits = null, list = null, size = "", meshes = null, posed = "", up = false, slam = 9, push = 9, side = 1, hard = 0, seam = 9, opens = null, moving = false, hit = [0, 0, 1, 0], streak = null, inn = 14, off = 9, w = 1, h = 1;
    const numbers = on => { if (on !== up) { up = on; bars.forEach(on ? stage.lift : stage.drop); } };
    // Dust out of the frame.
    const puff = (n, point, speed) => { for (let i = 0; i < n; i++) bits.toss(1, point(...edge(r(), w, h)), { speed, color: DUST, kind: 3, life: 0.7, lift: 2, fall: 42, spread: 8, size: 1.6 }); };
    const place = () => { const s = stage.tools, c = s.shell(card), u = s.unit(bars[0]); return { clear: s.clear(card, c, u, true), point: (x, y) => [c.x + x * u, c.y + y * u] }; };
    const act = stage.add({
      cards: [card], on: card, secs: Infinity, z: 2.5, margin: 86, both: true,
      over() { numbers(false); if (moving) stage.tilt(card, null); if (one.act === this) one.act = null; },
      paint(s, t, dt) {
        const c = s.shell(card), u = s.unit(bars[0]), over = s.turned(card), back = ease(over), clear = s.clear(card, c, u, true), age = late ? 9 : t, point = (x, y) => [c.x + x * u, c.y + y * u];
        w = c.w / u; h = c.h / u;
        numbers(!over && s.seen(bars[0]));
        bits ||= stage.swarm(u);
        // The rim fits between the frame and the first bar.
        const room = clear[0];
        if (size !== (size = [w, h, room].map(v => v.toFixed(0)).join())) { inn = clamp(room - 2.5, 5, 14); off = clamp(inn * 0.75, 5.5, 9); list = plates(w, h, inn, off, one.seed); posed = ""; }
        // On the back all of the middle is text.
        if (over) for (const k of [0, 4, 8]) [inn + 4, inn + 4, w - inn - 4, h - inn - 4].forEach((v, i) => { clear[k + i] = mix(clear[k + i], v, back); });
        // How far open: it swings shut with all its weight, springs back a little and lies still.
        let angle = 0, on = 1, thin = 1;
        if (opens === null) {
          if (age < SHUT) { const q = age / SHUT; angle = WIDE * (1 - q * q * (1.25 - 0.25 * q)); on = seg(age, 0, 0.09); }
          else if (age < SHUT + 0.17) angle = 5.5 * Math.sin(((age - SHUT) / 0.17) * Math.PI);
          thin = ease(seg(age, SHUT + 0.3, CLEARS));
          if (!late && age >= SHUT && !one.shut) {
            one.shut = true; slam = seam = 0; hard = 1;
            for (let i = 0; i < 11; i++) bits.toss(2, point(w / 2, (h * (i + 0.5)) / 11), { speed: 95, color: DUST, kind: 3, life: 0.6, lift: 4, fall: 30, spread: 12, size: 1.5 });
            puff(16, point, 60);
            bits.toss(16, point(w / 2, h / 2), { speed: 150, color: HORN, kind: 2, life: 0.6, lift: 50, spread: h * 0.7, size: 1.1 });
          }
        } else {
          opens += dt;
          const q = seg(opens, 0.16, OPENS);
          thin = 1 - ease(seg(opens, 0, 0.13)); angle = WIDE * q * q * (3 - 2 * q); on = 1 - seg(opens, OPENS - 0.17, OPENS);
          if (q > 0 && !one.loose) { one.loose = true; slam = 0; hard = 0.35; for (let i = 0; i < 9; i++) bits.toss(1, point(w / 2, (h * (i + 0.5)) / 9), { speed: 34, color: DUST, kind: 3, life: 0.8, fall: 46, spread: 8, size: 1.3 }); }
        }
        slam += dt; push += dt; seam += dt;
        // The box takes the weight: down and flat for the slam, aside and tipped for a blow that slides off.
        const a = slam > 0.6 ? 0 : hard * Math.exp(-slam * 8), b = push > 0.7 || push < 0 ? 0 : Math.exp(-push * 7);
        if (a > 0.02 || b > 0.02) {
          moving = true;
          const x = b * side * 9 * Math.cos(push * 25) + a * 1.6 * Math.sin(slam * 90);
          stage.tilt(card, { x: tight(card) ? Math.min(0, x) : x, y: a * 7 * Math.cos(slam * 30) + b * 3.5 * Math.cos(push * 25), rz: b * side * 1.9 * Math.cos(push * 25 + 0.3) + a * 0.35 * Math.sin(slam * 70), size: 1 - 0.028 * a * Math.cos(slam * 26), turn: over });
        } else if (moving) { moving = false; stage.tilt(card, null); }
        // The halves.
        const now = [angle.toFixed(2), size, c.x.toFixed(1), c.y.toFixed(1), u].join();
        if (posed !== now) { posed = now; meshes = [true, false].map(left => half(list, left, angle, c, u, w, h, off, inn > 10 ? 7 : 5)); }
        hit[3] *= Math.exp(-dt * (hit[3] > 0.75 ? 1.6 : 3.6));
        const look = { uS: [w, h], uClear: clear, uThin: thin, uOn: on, uSeam: seg(seam, 0.02, 0.55) % 1, uNotch: 36 / u, uHit: hit, uBack: back }, program = s.program("turtle-plate", PLATE_V, PLATE, ["a", "b"]);
        const put = (m, mesh, kind) => s.draw(program, { ...look, uKind: kind, uTurn: m.turn }, mesh, mesh.length / 8, "triangles");
        for (const m of meshes) { if (!m.front) put(m, m.top, 0); put(m, m.side, 1); if (m.front) put(m, m.top, 0); else put(m, m.inner, 2); }
        // The scars: as many as blows that slid off.
        const whole = 1 - seg(angle, 0, 20);
        for (const scar of one.scars) {
          scar.run += dt;
          const mesh = s.web(scar.parts, c, u, clear, 4.2);
          if (whole > 0 && mesh.length) s.draw(s.program("turtle-scar", FLAT, SCAR), { uRun: seg(scar.run, 0, 0.13) * scar.long, uHot: scar.run < 0 ? 0 : Math.exp(-scar.run * 5), uOn: whole * (1 - 0.6 * back) }, mesh, mesh.length / 4, "triangles");
        }
        if (streak && (streak.t += dt) >= 0.36) streak = null;
        if (streak) {
          const line = s.ribbon(streak.path.map(([x, y]) => point(x, y)), 17, u), long = clamp(w * 0.62, 130, 210), head = (streak.t / 0.36) * (line.length + long), p = (head / line.length - 0.3) / 0.4;
          s.draw(s.program("turtle-streak", FLAT, STREAK), { uHead: head, uLong: long }, line.data, line.count);
          // Sparks for as long as it scrapes over the shell.
          if (p > 0 && p < 1) {
            const at = point(mix(streak.from[0], streak.to[0], p), mix(streak.from[1], streak.to[1], p));
            bits.toss(Math.ceil(dt * 520), at, { speed: 430, color: SPARK, kind: 2, life: 0.45, lift: 60, spread: 5, size: 1.25, aim: streak.aim, wide: 0.9 });
            bits.toss(Math.ceil(dt * 260), at, { speed: 210, color: SPARK, life: 0.4, spread: 6, size: 1.5, aim: streak.aim, wide: 1.6, fall: 160 });
            bits.toss(Math.ceil(dt * 90), at, { speed: 160, color: HORN, kind: 2, life: 0.55, lift: 40, spread: 5, size: 1.5, aim: streak.aim, wide: 2 });
          }
        }
        bits.fly(dt);
        if (opens !== null && opens > OPENS && !bits.busy) return this.stop();
        this.calm = opens === null && age > CLEARS + 0.1 && slam > 0.7 && push > 0.8 && hit[3] < 0.02 && !streak && !bits.busy;
      },
    });
    if (!act) return null;
    if (late) one.shut = true;
    one.act = act;
    one.slide = () => {
      if (!list || opens !== null) return;
      const { away } = stage.tools, { clear } = place(), way = one.scars.length % 2 ? -1 : 1;
      // Where there is room for it, away from the bars and the last scar.
      let best = null, far = -1e9;
      for (let i = 0; i < 16; i++) {
        const y = h * (0.16 + 0.68 * r()), lean = (r() - 0.35) * 0.16 * h, d = [0.3, 0.5, 0.7].reduce((sum, p) => sum + away(clear, w * p, y + lean * (p - 0.5)), 0) * 30 + Math.min(50, ...one.scars.map(m => Math.abs(m.y - y)));
        if (d > far) { far = d; best = [y, lean]; }
      }
      const [y, lean] = best, from = [w * (way > 0 ? 0.26 : 0.74), y - lean / 2], to = [w * (way > 0 ? 0.68 : 0.32), y + lean / 2], parts = [], long = Math.hypot(to[0] - from[0], lean);
      for (let k = 0; k < 3; k++) { // three grooves, the middle one the deepest
        const a = 0.02 + (k === 1 ? 0 : 0.04 + 0.2 * r()), b = k === 1 ? 1 : 1 - 0.28 * r(), wide = v => (0.35 + 0.65 * Math.sin(Math.PI * Math.min(1, v * 1.25 + 0.02))) * (k === 1 ? 1 : 0.6), at = p => [mix(from[0], to[0], p), mix(from[1], to[1], p) + (k - 1) * 6.5 - 7 * Math.sin(Math.PI * p), p * long];
        for (let i = 0; i < 9; i++) parts.push([...at(mix(a, b, i / 9)), ...at(mix(a, b, (i + 1) / 9)), wide(i / 9), wide((i + 1) / 9)]);
      }
      one.scars.push({ parts, long, y, run: -0.09 });
      if (one.scars.length > 3) one.scars.shift();
      // In from the side, along the shell, and thrown off.
      const start1 = [from[0] - way * w * 0.42, from[1] - h * 0.3], end1 = [to[0] + way * w * 0.46, to[1] - h * 0.42], path = [], leg = (n, f) => { for (let i = path.length ? 1 : 0; i <= n; i++) path.push(f(i / n)); };
      leg(14, p => [mix(start1[0], from[0], p), mix(start1[1], from[1], out(p) * 0.35 + p * 0.65)]);
      leg(14, p => [mix(from[0], to[0], p), mix(from[1], to[1], p) - 7 * Math.sin(Math.PI * p)]);
      leg(14, p => [mix(to[0], end1[0], p), mix(to[1], end1[1], p * p * 0.35 + p * 0.65)]);
      streak = { t: 0, path, from, to, aim: Math.atan2(end1[1] - to[1], end1[0] - to[0]) };
      hit = [w / 2, y, Math.max(w * 0.5, 90), 1]; push = -0.07; side = way; act.calm = false;
    };
    one.heavy = () => {
      if (!list || opens !== null) return;
      const { point } = place();
      hit = [w / 2, h / 2, Math.max(w, h) * 1.3, 0.95]; slam = 0; hard = 1.15; act.calm = false;
      puff(14, point, 50);
      for (let i = 0; i < 14; i++) bits.toss(1, point(...edge(r(), w, h)), { speed: 120, color: HORN, kind: 2, life: 0.5, lift: 40, spread: 6 });
    };
    one.open = () => { if (opens === null) { opens = 0; one.act = null; act.calm = false; } };
    return act;
  }
  function bare(card, now) {
    const one = boxes.get(card);
    if (!one) return;
    boxes.delete(card);
    const act = stage.free("turtle " + card.id);
    if (now) act?.stop(); else if (act) one.open();
  }

  stage.warm(["turtle-plate", PLATE_V, PLATE, ["a", "b"]], ["turtle-scar", FLAT, SCAR], ["turtle-streak", FLAT, STREAK]);
  window.turtleShell = {
    wear, bare,
    glance(card) { const one = boxes.get(card); if (one?.act) one.slide(); return Boolean(one); },
    thud(card) { const one = boxes.get(card); if (one?.act) one.heavy(); return Boolean(one); },
    worn: card => boxes.has(card),
  };
})();
