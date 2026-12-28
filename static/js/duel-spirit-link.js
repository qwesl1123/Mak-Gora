// The link between a totem and its owner: living water carries the health from one HP bar to the
// other, until both show the same number.
//
//   spiritLink.play({ giver, taker, card, pets, leave, land })
//
// giver and taker are { bar, from, to, max }: a .bar-container and its HP before and after. card is
// the champion's card and pets the pet box. leave() has to lower the giver's bar and land() to raise
// the taker's. Both are called once at the right moment, also when the link can't be drawn. The
// answer is how long the combat log holds back the number, in seconds, so that it appears when the
// health lands. 0 means that nothing plays.
//
// One WebGL canvas lies over the page while a link plays, only as large as the two boxes: a cord
// along a curve, light in the frames of both boxes, drops and sparks. Nothing runs and nothing is
// held in between. The link always moves, also with reduced motion.
//
// The look is WATER, TINT and the drops in paint(), and "linkdraw" at the end, which draws the
// health off the giver's bar. The rest is timing and geometry, and works for any other look.
(() => {
  const { barFx } = window;
  const MARGIN = 30, STEPS = 56;
  // When things happen, in seconds.
  const AT = { join: 0.34, leave: 0.27, land: 0.54, dry: 0.9, even: 1.04, loose: 1.34, end: 1.86 };

  const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
  const seg = (t, a, b) => clamp((t - a) / (b - a));
  const ease = x => ((x = clamp(x)), x * x * (3 - 2 * x));
  const out = x => 1 - Math.pow(1 - clamp(x), 3);
  const inn = x => Math.pow(clamp(x), 2.2);
  const mix = (a, b, p) => a + (b - a) * p;

  // ---- the shaders -------------------------------------------------------------------
  // P is the place on a ribbon: along it and across it, in units of one pixel at desktop size.
  const RIBBON = `
attribute vec4 a; uniform vec2 uSize; varying highp vec2 P;
void main(){ P = a.zw; gl_Position = vec4(a.x/uSize.x*2.0 - 1.0, 1.0 - a.y/uSize.y*2.0, 0.0, 1.0); }`;
  const SHARED = `
precision highp float;
varying highp vec2 P;
uniform sampler2D uN;
uniform float uL;      // length
uniform float uT;      // seconds
uniform float uReach;  // how far each end has grown, 0 to 1 when they meet in the middle
uniform vec2  uLoad;   // the health on its way: where it ends and where it starts
uniform float uSize1;  // how much health it is, 0 to 1
uniform float uStill;  // 1 when both sides are even
uniform float uGone;   // 0 whole, 1 gone
uniform float uFlash;  // a beat of light
float sat(float x){ return clamp(x, 0.0, 1.0); }
float ramp(float a, float b, float x){ float t = sat((x - a)/(b - a)); return t*t*(3.0 - 2.0*t); }
float bell(float x){ return exp(-x*x); }
vec4 tex(vec2 p){ return texture2D(uN, p); }
// the colors of Clear Water, the Shaman's own heal
vec3 sea(float x){
  vec3 c = mix(vec3(.012,.12,.22), vec3(.03,.34,.52), ramp(0.0,.30,x));
  c = mix(c, vec3(.10,.68,.80), ramp(.26,.54,x)); c = mix(c, vec3(.50,.92,.90), ramp(.52,.76,x));
  return mix(c, vec3(.90,1.0,.98), ramp(.74,.96,x));
}
// how much of the cord there is at s: it grows from both ends, thinner to the tip
float grown(float s){
  float far = uReach*uL*.5 + 1.0, a = far - s, b = s - (uL - far);
  return sqrt(sat(max(a, b)/26.0));
}
float load(float s){ return ramp(uLoad.x - 34.0, uLoad.x + 8.0, s)*(1.0 - ramp(uLoad.y - 26.0, uLoad.y + 2.0, s)); }
vec4 lay(vec4 under, vec4 top){ return top + under*(1.0 - top.a); }   // both with their alpha multiplied in
vec4 light(vec3 c){ return vec4(c, max(c.r, max(c.g, c.b))); }
`;
  // Living water: two streams wound round each other, with the health as a red vein inside.
  const WATER = SHARED + `
float swell, there, red;
vec4 stream(float s, float v, float phase, float side){
  float wave = s*.052 - uT*4.2 + phase, open = mix(1.0, .42, uStill);
  float slow = tex(vec2(s*.0042 - uT*.42, phase*.31)).r;
  float mouth = exp(-s/4.0) + exp(-(uL - s)/4.0);
  float w = (3.1 + 4.6*swell*uSize1 + 2.4*(slow - .5))*there*(1.0 + mouth*.45);
  float c = sin(wave)*(3.6 + 3.4*swell*uSize1)*open*there*(1.0 - exp(-s/10.0))*(1.0 - exp(-(uL - s)/10.0)) + (tex(vec2(s*.011 - uT*.9, .37 + phase)).g - .5)*3.4*there;
  float d = (v - c)/max(w, .05), a = ramp(1.0, 1.0 - 1.1/max(w, .3), abs(d));
  if (a <= 0.0) return vec4(0.0);
  float z = sqrt(max(0.0, 1.0 - d*d));
  vec2 q = vec2(s*.0065 - uT*1.05, d*.075 + phase*.21 + tex(vec2(s*.006 - uT*.5, d*.05)).r*.12);
  float flow = tex(q).g*.6 + tex(q*vec2(2.3, 1.9) + .4).g*.4, lace = pow(max(.001, 1.0 - abs(flow - .5)*2.0), 7.0);
  vec3 n = normalize(vec3((flow - .5)*1.1, d + (flow - .5)*.7, z + .12));
  float lit = dot(n, normalize(vec3(-.35, -.62, .70)));
  vec3 col = sea(.10 + lit*.44 + (flow - .5)*.80 + uFlash*.3);
  // the health: a red light in the middle of the stream, seen through the water
  float bend = tex(vec2(s*.008 - uT*.7, phase)).r*.10;
  float ink = tex(vec2(s*.0046 - uT*.95, d*.060 + phase*.4 + bend)).g*.55 + tex(vec2(s*.0105 - uT*1.5, d*.125 + phase + bend*2.0)).r*.45;
  float vein = ramp(.34, .60, ink + (1.0 - abs(d))*.42 - .13)*ramp(1.0, .66, abs(d))*red;
  col = mix(col, mix(vec3(.24,.008,.03), vec3(.95,.10,.06), ramp(.38, .78, ink)*(.35 + .65*sat(lit + .25))), vein*.94);
  col += vec3(.80,1.0,.97)*lace*(.46 - vein*.34);
  col += vec3(.75,.98,1.0)*d*d*d*d*.42;                              // the skin of the water
  col += vec3(1.0)*pow(max(.001, dot(n, normalize(vec3(-.25,-.55,.92)))), 46.0)*1.15;
  col *= mix(.62, 1.0, ramp(-.7, .5, side*cos(wave)));                          // the one behind is darker
  return vec4(col, 1.0)*a;
}
void main(){
  float s = P.x, v = P.y; swell = load(s); there = grown(s); red = swell*ramp(.62, .124, s/uL);
  if (there <= 0.0) discard;
  // it lets go in the middle first and leaves as spray
  float rot = tex(vec2(s*.012 + .2, v*.022 - uT*.12)).g*.62 + tex(vec2(s*.03, v*.05)).r*.38, mid = abs(s/uL - .5)*2.0;
  float hold = uGone > 0.0 ? ramp(-.06, .10, rot + mid*.55 - uGone*1.62 + .02) : 1.0;
  float front = cos(s*.052 - uT*4.2);
  vec4 a = stream(s, v, 0.0, 1.0), b = stream(s, v, 3.14159, 1.0);
  vec4 c = front > 0.0 ? lay(b, a) : lay(a, b);
  c *= hold;
  if (uGone > 0.0) c.rgb += c.a*vec3(.5,.9,1.0)*bell((hold - .5)*3.4)*.7;
  float body = (4.0 + 7.0*swell*uSize1)*there;
  float spill = exp(-max(0.0, abs(v) - body*.4)/(6.0 + 8.0*swell*uSize1 + 9.0*uFlash))*there*(1.0 - ramp(0.0, .7, uGone));
  vec3 g = mix(vec3(.03,.36,.62), vec3(.62,.10,.10), red*.55)*spill*(.46 + .8*uFlash)*ramp(30.0, 18.0, abs(v));
  gl_FragColor = lay(light(g), c);
}`;
  // Light that runs in the frame of a box, away from the place where the cord leaves it.
  const FRAME = `
precision highp float;
varying highp vec2 P;
uniform sampler2D uN;
uniform float uL, uT, uHead, uGlow, uFar; uniform vec3 uTint;
float ramp(float a, float b, float x){ float t = clamp((x - a)/(b - a), 0.0, 1.0); return t*t*(3.0 - 2.0*t); }
void main(){
  float far = min(P.x, uL - P.x), n = texture2D(uN, vec2(far*.010 - uT*.8, .31)).g, m = texture2D(uN, vec2(far*.031 - uT*1.5, .77)).g;
  float here = ramp(uHead + 2.0, uHead - 22.0, far), lead = exp(-(far - uHead + 8.0)*(far - uHead + 8.0)/81.0);
  float line = exp(-P.y*P.y/.81), halo = exp(-abs(P.y)/3.0)*.30*ramp(12.0, 7.0, abs(P.y));
  float k = (here*(.42 + .5*n*m) + lead*.8)*uGlow*mix(1.0, uFar, ramp(0.0, min(uL*.5, 190.0), far));
  vec3 c = uTint*(line + halo)*k + vec3(.9,1.0,1.0)*line*k*k*.42;
  c = 1.0 - exp(-c*1.4);
  gl_FragColor = vec4(c, max(c.r, max(c.g, c.b)));
}`;
  // Drops and sparks.
  const BITS_V = `
attribute vec4 a; attribute vec4 b; uniform vec2 uSize; varying vec4 C; varying float K;
void main(){ C = vec4(b.rgb, 1.0)*abs(b.a); K = a.w; gl_Position = vec4(a.x/uSize.x*2.0 - 1.0, 1.0 - a.y/uSize.y*2.0, 0.0, 1.0); gl_PointSize = a.z; }`;
  const BITS = `
precision mediump float; varying vec4 C; varying float K;
void main(){
  vec2 p = gl_PointCoord*2.0 - 1.0; float d = length(p);
  if (K < .5) { float g = exp(-d*d*5.0)*max(0.0, 1.0 - d); vec3 c = C.rgb*g + vec3(C.a)*exp(-d*d*42.0)*.8; gl_FragColor = vec4(c, max(c.r, max(c.g, c.b))); }
  else { float in1 = clamp((1.0 - d)*4.0, 0.0, 1.0), z = sqrt(max(0.0, 1.0 - d*d)), h = pow(max(.001, dot(vec3(p, z), normalize(vec3(-.4,-.55,.74)))), 20.0); gl_FragColor = vec4(C.rgb*(.55 + .5*z) + vec3(C.a)*(h + d*d*d*d*.35), C.a)*in1; }
}`;

  // ---- drawing -----------------------------------------------------------------------
  const canvas = document.createElement("canvas");
  canvas.className = "spirit-link";
  canvas.setAttribute("aria-hidden", "true");
  let gl = null, tools = null, lost = false;
  function build() {
    gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false });
    if (!gl) return null;
    const program = (vertex, fragment, attributes) => {
      const p = gl.createProgram();
      for (const [type, code] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
        const s = gl.createShader(type);
        gl.shaderSource(s, code);
        gl.compileShader(s);
        gl.attachShader(p, s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(s));
      }
      attributes.forEach((name, i) => gl.bindAttribLocation(p, i, name));
      gl.linkProgram(p);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error(gl.getProgramInfoLog(p));
      const at = {};
      for (let i = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) - 1; i >= 0; i--) {
        const { name } = gl.getActiveUniform(p, i);
        at[name] = gl.getUniformLocation(p, name);
      }
      return { p, at, attributes };
    };
    const t = {
      water: program(RIBBON, WATER, ["a"]), frame: program(RIBBON, FRAME, ["a"]), bits: program(BITS_V, BITS, ["a", "b"]),
      buffer: gl.createBuffer(), noise: gl.createTexture(),
    };
    // The same clouds that the bar effects use, as a picture: soft, grainy and cells.
    const { soft, noise, seam } = barFx.kit, pixels = new Uint8Array(256 * 256 * 4);
    for (let y = 0, i = 0; y < 256; y++) for (let x = 0; x < 256; x++) {
      pixels[i++] = soft(x, y) * 255; pixels[i++] = noise(x, y) * 255; pixels[i++] = seam(x, y) * 255; pixels[i++] = 255;
    }
    gl.bindTexture(gl.TEXTURE_2D, t.noise);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 256, 256, 0, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    return t;
  }
  function ready() {
    if (tools || lost) return tools;
    try { tools = build(); } catch (error) { console.warn("Link effect unavailable", error); }
    if (!tools) lost = true;
    return tools;
  }
  canvas.addEventListener("webglcontextlost", event => { event.preventDefault(); lost = true; tools = null; stop(); });
  canvas.addEventListener("webglcontextrestored", () => { lost = false; });

  function draw(tool, values, data, count, mode) {
    const { p, at, attributes } = tool;
    gl.useProgram(p);
    gl.bindBuffer(gl.ARRAY_BUFFER, tools.buffer);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STREAM_DRAW);
    for (let i = 0; i < 2; i++) {
      if (i < attributes.length) {
        gl.enableVertexAttribArray(i);
        gl.vertexAttribPointer(i, 4, gl.FLOAT, false, attributes.length * 16, i * 16);
      } else gl.disableVertexAttribArray(i);
    }
    gl.uniform2f(at.uSize, run.w, run.h);
    for (const name in values) {
      const v = values[name];
      if (!at[name]) continue;
      if (typeof v === "number") gl.uniform1f(at[name], v);
      else gl["uniform" + v.length + "fv"](at[name], v);
    }
    gl.drawArrays(mode, 0, count);
  }
  // A ribbon of `half` units to each side along the points.
  function ribbon(points, half, u) {
    const n = points.length, data = new Float32Array(n * 8);
    let s = 0;
    for (let i = 0; i < n; i++) {
      const [x, y] = points[i], [ax, ay] = points[Math.max(0, i - 1)], [bx, by] = points[Math.min(n - 1, i + 1)];
      const l = Math.hypot(bx - ax, by - ay) || 1, nx = -(by - ay) / l, ny = (bx - ax) / l;
      if (i) s += Math.hypot(x - ax, y - ay);
      data.set([x + nx * half * u, y + ny * half * u, s / u, half, x - nx * half * u, y - ny * half * u, s / u, -half], i * 8);
    }
    return { data, count: n * 2, length: s / u };
  }
  // The frame of a box as a closed line that starts at the point next to (x, y).
  function outline({ x, y, w, h }, px, py, r = 9) {
    const corners = [[x + w - r, y + r, -90], [x + w - r, y + h - r, 0], [x + r, y + h - r, 90], [x + r, y + r, 180]], line = [];
    for (const [cx, cy, a] of corners) for (let i = 0; i <= 4; i++) {
      const t = ((a + i * 22.5) * Math.PI) / 180;
      line.push([cx + r * Math.cos(t), cy + r * Math.sin(t)]);
    }
    const all = [];
    line.forEach(([ax, ay], i) => {
      const [bx, by] = line[(i + 1) % line.length], k = Math.max(1, Math.round(Math.hypot(bx - ax, by - ay) / 14));
      for (let j = 0; j < k; j++) all.push([mix(ax, bx, j / k), mix(ay, by, j / k)]);
    });
    let best = 0, near = 1e9;
    all.forEach(([ax, ay], i) => {
      const d = Math.hypot(ax - px, ay - py);
      if (d < near) { near = d; best = i; }
    });
    return [...all.slice(best), ...all.slice(0, best + 1)];
  }

  // The frames and the level lines take the color of the water.
  const TINT = [0.12, 0.66, 0.92];

  // ---- one link in flight --------------------------------------------------------------
  let run = null, frame = 0, last = 0;
  const visible = el => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && !el.closest(".flipped, .is-animating") && r.bottom > 0 && r.top < innerHeight;
  };

  function play(spec) {
    stop();
    const { giver, taker, card, pets } = spec;
    const can = !document.hidden && giver.from > giver.to && [giver.bar, taker.bar, card, pets].every(visible) && ready();
    if (!can) { spec.leave(); spec.land(); return 0; }
    const scroll = [window.scrollX, window.scrollY], rects = [giver.bar, taker.bar, card, pets].map(el => el.getBoundingClientRect());
    const wide = document.documentElement.clientWidth;
    const x0 = Math.max(0, Math.min(...rects.map(r => r.left)) - MARGIN), y0 = Math.min(...rects.map(r => r.top)) - MARGIN;
    const x1 = Math.min(wide, Math.max(...rects.map(r => r.right)) + MARGIN), y1 = Math.max(...rects.map(r => r.bottom)) + MARGIN;
    const local = r => ({ x: r.left - x0, y: r.top - y0, w: r.width, h: r.height });
    const [g, k, cardBox, petBox] = rects.map(local);
    const u = wide <= 600 ? 0.84 : 1.25, dpr = Math.min(2, window.devicePixelRatio || 1);
    run = { spec, t: 0, w: x1 - x0, h: y1 - y0, u, dpr, seed: Math.random() * 1000, g, k, cardBox, petBox, bits: [], done: {}, after: [],
      amount: clamp((giver.from - giver.to) / 34, 0.12, 1), upright: Math.abs(g.y - k.y) > Math.abs(g.x + g.w / 2 - k.x - k.w / 2) };
    Object.assign(canvas.style, { left: x0 + scroll[0] + "px", top: y0 + scroll[1] + "px", width: run.w + "px", height: run.h + "px" });
    canvas.width = Math.round(run.w * dpr); canvas.height = Math.round(run.h * dpr);
    if (!canvas.isConnected) document.body.append(canvas);
    giver.bar.classList.add("link-bar"); taker.bar.classList.add("link-bar");
    last = performance.now();
    frame = requestAnimationFrame(tick);
    show();
    return run ? AT.land : 0;
  }
  function once(name, act) { if (!run.done[name]) { run.done[name] = true; act?.(); } }
  function tick(now) {
    if (!run) return;
    run.t += clamp(now - last, 0, 50) / 1000;
    last = now;
    if (run.t >= AT.end) return stop();
    frame = requestAnimationFrame(tick);
    show();
  }
  // A drawing error may not hold up the log or the bars.
  function show() {
    try { paint(); } catch (error) { console.warn("Link effect unavailable", error); stop(); }
  }
  // Ends the link where it is. The bars get their real values, whatever is still missing.
  function stop() {
    if (!run) return;
    cancelAnimationFrame(frame);
    const { spec } = run;
    once("leave", spec.leave); once("land", spec.land);
    count(1, 1);
    for (const side of [spec.giver, spec.taker]) side.bar.classList.remove("link-bar", "link-even");
    const waiting = run.after;
    run = null;
    canvas.remove();
    canvas.width = canvas.height = 1; // Give the memory back.
    waiting.forEach(act => act());
  }
  // Both numbers run while the health does, and stop on the same one.
  function count(given, taken) {
    for (const [{ bar, from, to }, k] of [[run.spec.giver, given], [run.spec.taker, taken]]) {
      const text = bar.querySelector(".bar-text"), now = String(Math.round(mix(from, to, k)));
      const next = text.textContent.replace(/^\d+/, now);
      if (next !== text.textContent) text.textContent = next;
    }
  }

  function paint() {
    const { t, u, g, k, spec, amount, dpr } = run, { giver, taker } = spec;
    const given = ease(seg(t, AT.leave, AT.dry)), taken = out(seg(t, AT.land, AT.even - 0.05));
    if (t >= AT.leave) once("leave", spec.leave);
    if (t >= AT.land) once("land", spec.land);
    if (t >= AT.even) once("even", () => { giver.bar.classList.add("link-even"); taker.bar.classList.add("link-even"); });
    count(given, taken);

    // The cord goes from the end of one health to the end of the other, so it straightens up
    // as the two levels meet.
    const end = (box, side, p) => box.x + 1 + (box.w - 2) * clamp(mix(side.from, side.to, p) / side.max, 0.015, 0.985);
    const ax = end(g, giver, given), bx = end(k, taker, taken), up = g.y > k.y ? -1 : 1;
    const A = [ax, up < 0 ? g.y + 2 : g.y + g.h - 2], B = [bx, up < 0 ? k.y + k.h - 2 : k.y + 2];
    const span = Math.hypot(B[0] - A[0], B[1] - A[1]), grown = seg(t, 0.02, AT.join), calm = ease(seg(t, AT.dry, AT.even));
    const lean = span * (run.upright ? 0.4 : 0.42), C = [A[0], A[1] + up * lean], D = [B[0], B[1] - up * lean];
    const wave = (1 - 0.85 * calm) * Math.min(1, span / 200), path = [];
    const nx = -(B[1] - A[1]) / span, ny = (B[0] - A[0]) / span;
    for (let i = 0; i <= STEPS; i++) {
      const p = i / STEPS, q = 1 - p, a = q * q * q, b = 3 * q * q * p, c = 3 * q * p * p, d = p * p * p, env = Math.sin(Math.PI * p);
      const off = wave * env * (9 * Math.sin(p * 7.5 - t * 9 + run.seed) + 4.5 * Math.sin(p * 13 - t * 13 + run.seed * 2)) * u;
      path.push([a * A[0] + b * C[0] + c * D[0] + d * B[0] + nx * off, a * A[1] + b * C[1] + c * D[1] + d * B[1] + ny * off]);
    }
    const flash = Math.max(Math.exp(-Math.pow((t - AT.join) / 0.06, 2)) * 0.55, t > AT.even ? Math.exp(-(t - AT.even) * 9) : Math.exp(-Math.pow((t - AT.even) / 0.03, 2)));
    // The health travels between these two shares of the cord.
    const tail = inn(seg(t, AT.dry - 0.06, AT.even)) * 1.16 - 0.08, head = seg(t, AT.leave - 0.02, AT.land + 0.02) * 1.12;

    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);

    // The frames: each lights up from the cord outwards, and both flash when they are even.
    const giverIsPet = spec.pets.contains(giver.bar);
    for (const [box, point, start] of [[giverIsPet ? run.petBox : run.cardBox, A, 0], [giverIsPet ? run.cardBox : run.petBox, B, AT.land - 0.1]]) {
      const glow = seg(t, start, start + 0.12) * (1 - ease(seg(t, AT.even + 0.12, AT.loose + 0.3))) * (0.75 + 0.9 * (t > AT.even ? Math.exp(-(t - AT.even) * 7) : 0));
      if (glow <= 0.01) continue;
      const { data, count: n, length } = ribbon(outline(box, point[0], point[1]), 9, u);
      draw(tools.frame, { uL: length, uT: t, uHead: out(seg(t, start, start + 0.62)) * (length / 2 + 30), uGlow: glow, uFar: t > AT.even ? 0.5 : 0.12, uTint: TINT }, data, n, gl.TRIANGLE_STRIP);
    }
    const water = ribbon(path, 30, u);
    draw(tools.water, {
      uL: water.length, uT: t, uLoad: [tail * water.length, head * water.length], uSize1: amount, uStill: calm, uFlash: flash,
      uReach: out(grown) + 0.6 * ease(seg(t, AT.join - 0.04, AT.join + 0.1)), uGone: seg(t, AT.loose, AT.end - 0.06),
    }, water.data, water.count, gl.TRIANGLE_STRIP);

    // Drops and sparks: where the two ends meet, where the health lands and when the cord goes.
    const add = (n, [x, y], speed, color, kind, life = 0.5, lift = 0, spread = 0) => {
      for (let i = 0; i < n; i++) {
        const a = Math.random() * Math.PI * 2, v = speed * (0.35 + 0.65 * Math.random()) * u;
        run.bits.push({
          x: x + (Math.random() - 0.5) * spread, y: y + (Math.random() - 0.5) * spread,
          vx: Math.cos(a) * v, vy: Math.sin(a) * v - lift * u,
          born: t, life: life * (0.6 + 0.6 * Math.random()), size: (1.4 + 2.6 * Math.random()) * u, color, kind,
        });
      }
    };
    const mid = path[STEPS / 2];
    if (t >= AT.join) once("b1", () => add(18, mid, 150, [0.62, 0.95, 1], 1, 0.42, 30));
    if (t >= AT.land) once("b2", () => add(Math.round(6 + 14 * amount), B, 120, [0.6, 0.95, 1], 1, 0.4, 50));
    if (t >= AT.even) once("b3", () => { add(8, A, 70, [0.8, 0.98, 1], 0, 0.4, 20); add(8, B, 70, [0.8, 0.98, 1], 0, 0.4, 20); });
    if (t >= AT.loose && t < AT.loose + 0.26 && Math.random() < 0.8) {
      const p = clamp(0.5 + (Math.random() - 0.5) * 2 * seg(t, AT.loose - 0.05, AT.loose + 0.26));
      add(3, path[Math.round(STEPS * p)], 34, [0.42, 0.85, 1], 0, 0.5, 34, 10);
    }
    const list = [];
    for (const b of run.bits) {
      const age = t - b.born, q = age / b.life;
      if (q >= 1) continue;
      const fall = b.kind ? 380 : -20, x = b.x + b.vx * age * (1 - q * 0.3), y = b.y + b.vy * age + fall * age * age * 0.5 * u;
      list.push(x, y, b.size * (b.kind ? 1.5 : 5.2) * (1 - q * 0.5) * dpr, b.kind, ...b.color, (1 - q) * (b.kind ? 0.95 : 0.9));
    }
    if (list.length) draw(tools.bits, {}, new Float32Array(list), list.length / 8, gl.POINTS);
    // The level: one short line of light on each bar, at the same moment.
    const level = t > AT.even - 0.02 ? Math.exp(-Math.max(0, t - AT.even) * 4.2) * seg(t, AT.even - 0.02, AT.even + 0.03) : 0;
    if (level > 0.02) for (const [box, x] of [[g, ax], [k, bx]]) {
      const grow = 5 * u * out(seg(t, AT.even - 0.02, AT.even + 0.16)), line = ribbon([[x, box.y - grow], [x, box.y + box.h / 2], [x, box.y + box.h + grow]], 12, u);
      draw(tools.frame, { uL: 1000, uT: t, uHead: 400, uGlow: level * 2.2, uFar: 1, uTint: TINT }, line.data, line.count, gl.TRIANGLE_STRIP);
    }
  }
  document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
  window.addEventListener("pagehide", stop);
  window.addEventListener("resize", () => { if (run && Math.abs(run.spec.giver.bar.clientWidth + 2 - run.g.w) > 1.5) stop(); });

  // The giver's bar while its health leaves: the end of it turns to water and is drawn off.
  if (barFx) {
    const { field, place, ramp, veil, shine, rgba, soft, noise, ridge } = barFx.kit;
    let SEA;
    barFx.add("linkdraw", {
      secs: AT.dry - AT.leave + 0.24,
      edge: (t, e) => mix(e.x0, e.x1, ease(seg(t, 0, AT.dry - AT.leave))),
      draw(c, t, e) {
        SEA ||= ramp([[0, "#03304e"], [0.28, "#0a6a93"], [0.52, "#1cb2cf"], [0.74, "#7cece6"], [0.9, "#dafff8"], [1, "#ffffff"]]);
        const { u, S } = place(e), X = this.edge(t, e) / u, on = seg(t, 0, 0.1) * (1 - ease(seg(t, this.secs - 0.26, this.secs))), reach = 26 + 10 * e.pow;
        field(c, e, [Math.max(0, X - reach) * u, 0, Math.min(e.w, X * u + 1), e.h], (x, y) => {
          const d = X - x; if (d < 0) return 0;
          const flow = noise(x * 1.7 - t * 70 + S, y * 4.4 + 6 * soft(x * 2, S)) * 0.62 + noise(x * 4 - t * 120, y * 9 + S) * 0.38, near = Math.exp(-d / (reach * 0.34));
          return veil(shine(SEA(0.34 + 0.5 * near + (flow - 0.5) * 0.7), rgba(230, 255, 250), ridge(flow, 6) * 0.7 * near), on * clamp(near * 1.5 - (1 - flow) * 0.5));
        }, { bloom: 0.25 * on, px: 9000, key: 170 });
      },
    });
    if (window.barEffects) barEffects.damage.link = ["linkdraw", "linkdraw"];
  }
  // Build the shaders before the first link, when the page has a moment.
  (window.requestIdleCallback || (f => setTimeout(f, 600)))(() => ready());
  window.spiritLink = {
    play, stop,
    // Runs act once no link is playing any more.
    after(act) { if (run) run.after.push(act); else act(); },
    get playing() { return Boolean(run); },
  };
})();
