// One canvas over both champions, for effects that need more room than a bar.
//
//   fxStage.add({ cards, secs, paint(s, t, dt), over() })   starts one and answers with a handle
//   handle.stop()                                            ends it at once
//   handle.calm = true                                       30 frames a second will do for now
//
// Some effects last for turns, as long as the champion is in some state:
//   fxStage.keep(key, card, start, now, both)   the state holds. start(now) adds the effect and answers with its handle.
//                                         A flipped card, a hidden tab or a scrolled page may end the drawing, and
//                                         start(true) is called when the card can be seen again
//   fxStage.free(key)                     the state is over. The effect draws its own end
// An effect with `both: true` goes on while the card is turned over: it is drawn round the box, not on its front.
// s.turned(card) says how far the card is turned, 0 for its front and 1 for its back.
//
// fxStage.tilt(card, { x, y, rx, ry, rz, size, turn }) moves the box of a champion by pixels, turns it by degrees and
// makes it larger or smaller (size: 1 is as it is), with all that is on it. An effect with `on: card` is drawn on the box as if it stood still, and moves along with it.
// turn is what s.turned() said, if the effect goes on while the card is turned over. s.front(draw) then draws on the
// front of the card, which turns away with it.
//
// paint draws with the tools in `s`: programs, ribbons along a curve, boxes and sparks. The canvas
// is there only while something plays, and covers no more than the two cards. Everything is
// measured in CSS pixels from its corner. s.unit(bar) is one pixel of the desktop bar, so an effect
// scales with the bars. When the page moves the cards, it calls fxStage.moved(), and the canvas goes along with the next picture.
//
// The canvas lies over the numbers of the bars. lift(bar) puts a copy of the number on top, which
// follows the real one, so that every number stays readable. drop() takes it away.
// It always moves, also with reduced motion.
(() => {
  const canvas = document.createElement("canvas"), layer = document.createElement("div");
  canvas.className = "fx-stage"; layer.className = "fx-numbers";
  canvas.setAttribute("aria-hidden", "true"); layer.setAttribute("aria-hidden", "true");
  let gl = null, lost = false, buffer = null, noise = null, frame = 0, last = 0, area = null, stale = false;
  const acts = new Set(), programs = new Map(), lifted = new Map(), clock = { t: 0 };

  const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
  const seg = (t, a, b) => clamp((t - a) / (b - a));
  const ease = x => ((x = clamp(x)), x * x * (3 - 2 * x));
  const out = x => 1 - Math.pow(1 - clamp(x), 3);
  const inn = x => Math.pow(clamp(x), 2.2);
  const mix = (a, b, p) => a + (b - a) * p;

  // P is a place in units: along and across a ribbon, or right and down from the corner of a bar.
  const FLAT = `
attribute vec4 a; uniform vec2 uSize; uniform mat3 uTilt; varying highp vec2 P;
void main(){ P = a.zw; vec3 q = uTilt*vec3(a.xy, 1.0); gl_Position = vec4(q.x/uSize.x*2.0 - q.z, q.z - q.y/uSize.y*2.0, 0.0, q.z); }`;
  // What every shader here can use.
  const HEAD = `
precision highp float;
varying highp vec2 P;
uniform sampler2D uN;
uniform float uT;
float sat(float x){ return clamp(x, 0.0, 1.0); }
float ramp(float a, float b, float x){ float t = sat((x - a)/(b - a)); return t*t*(3.0 - 2.0*t); }
float bell(float x){ return exp(-x*x); }
vec4 tex(vec2 p){ return texture2D(uN, p); }                          // clouds, grain, cells
vec4 lay(vec4 under, vec4 top){ return top + under*(1.0 - top.a); }   // both with their alpha multiplied in
vec4 light(vec3 c){ return vec4(c, max(c.r, max(c.g, c.b))); }
`;
  // For effects that cover a whole box: 0 on the bars and the status word, 1 a little way off. See clear().
  const CLEAR = `
uniform vec4 uClear[3];
float off(vec2 p, vec4 b){ return length(max(max(b.xy - p, p - b.zw), 0.0)); }
float open(vec2 p, float soft){ return ramp(0.0, soft, min(off(p, uClear[0]), min(off(p, uClear[1]), off(p, uClear[2])))); }
`;
  // Smoke: how dense it is at a point, 0 to 1 and mostly about a half. t moves its curls, rise is how far it has climbed.
  const FOG = `
uniform float uSeed, uZoom;                                              // uZoom: below 1 for larger billows on a larger box
float fog(vec2 p, float t, float rise){
  vec2 q = vec2(p.x, (p.y + rise)*.82)*uZoom;
  q += (vec2(tex(q*.0031 + vec2(uSeed, t*.011)).r, tex(q*.0031 + vec2(.47, uSeed - t*.009)).r) - .5)*21.0;
  q += (vec2(tex(q*.0105 + vec2(.13, uSeed + t*.016)).r, tex(q*.0105 + vec2(uSeed, .61 - t*.014)).r) - .5)*7.0;
  return tex(q*.0036 + uSeed).r*.47 + tex(q*.0085 + vec2(.3, t*.010)).r*.29 + tex(q*.0195 + vec2(-t*.014, .1)).r*.16 + tex(q*.046 + .7).g*.08;
}
`;
  // Light that runs in the frame of a box, away from its first point.
  const FRAME = HEAD + `
uniform float uL, uHead, uGlow, uFar; uniform vec3 uTint;
void main(){
  float far = min(P.x, uL - P.x), n = tex(vec2(far*.010 - uT*.8, .31)).g, m = tex(vec2(far*.031 - uT*1.5, .77)).g;
  float here = ramp(uHead + 2.0, uHead - 22.0, far), lead = exp(-(far - uHead + 8.0)*(far - uHead + 8.0)/81.0);
  float line = exp(-P.y*P.y/.81), halo = exp(-abs(P.y)/3.0)*.30*ramp(12.0, 7.0, abs(P.y));
  float k = (here*(.42 + .5*n*m) + lead*.8)*uGlow*mix(1.0, uFar, ramp(0.0, min(uL*.5, 190.0), far));
  vec3 c = uTint*(line + halo)*k + vec3(.95)*line*k*k*.42;
  gl_FragColor = light(1.0 - exp(-c*1.4));
}`;
  // Sparks. kind 0 is a soft light, 1 a wet bead, 2 a splinter that turns, 3 a puff.
  const BITS_V = `
attribute vec4 a; attribute vec4 b; uniform vec2 uSize; uniform mat3 uTilt; varying vec4 C; varying vec2 K;
void main(){ C = vec4(b.rgb, 1.0)*abs(b.a); K = vec2(floor(a.w), fract(a.w)*6.2832); vec3 q = uTilt*vec3(a.xy, 1.0); gl_Position = vec4(q.x/uSize.x*2.0 - q.z, q.z - q.y/uSize.y*2.0, 0.0, q.z); gl_PointSize = a.z; }`;
  const BITS = `
precision mediump float; varying vec4 C; varying vec2 K; uniform sampler2D uN;
void main(){
  vec2 p = gl_PointCoord*2.0 - 1.0; float d = length(p), q = K.x;
  if (q < .5) { float g = exp(-d*d*5.0)*max(0.0, 1.0 - d); vec3 c = C.rgb*g + vec3(C.a)*exp(-d*d*42.0)*.8; gl_FragColor = vec4(c, max(c.r, max(c.g, c.b))); }
  else if (q < 1.5) { float in1 = clamp((1.0 - d)*4.0, 0.0, 1.0), z = sqrt(max(0.0, 1.0 - d*d)), h = pow(max(.001, dot(vec3(p, z), normalize(vec3(-.4,-.55,.74)))), 20.0); gl_FragColor = vec4(C.rgb*(.55 + .5*z) + vec3(C.a)*(h + d*d*d*d*.35), C.a)*in1; }
  else if (q < 2.5) { float s = sin(K.y), c = cos(K.y); vec2 r = vec2(c*p.x + s*p.y, c*p.y - s*p.x); float e = 1.0 - abs(r.x)*1.05 - abs(r.y)*3.1; if (e <= 0.0) discard; float up = r.y > 0.0 ? .62 : 1.12; gl_FragColor = vec4(C.rgb*up + vec3(C.a)*pow(max(e, .001), 3.0)*.8, C.a)*clamp(e*5.0, 0.0, 1.0); }
  else { float n = texture2D(uN, p*.16 + K.yy).r, g = max(0.0, 1.0 - d*1.05)*(.35 + 1.1*n); g *= g; gl_FragColor = C*g*.8; }
}`;

  // ---- the canvas ------------------------------------------------------------------------
  let parallel = null;
  const linking = new Map();
  function link(vertex, fragment, attributes = ["a"]) {
    const p = gl.createProgram();
    for (const [type, code] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
      const s = gl.createShader(type);
      gl.shaderSource(s, code); gl.compileShader(s); gl.attachShader(p, s);
      gl.deleteShader(s); // The program keeps its attached shaders alive.
    }
    attributes.forEach((name, i) => gl.bindAttribLocation(p, i, name));
    gl.linkProgram(p);
    return p;
  }
  function program(key, vertex, fragment, attributes = ["a"]) {
    let made = programs.get(key);
    if (made) return made;
    // A live effect can claim a program still warming in the background.
    const p = linking.get(key) || link(vertex, fragment, attributes);
    linking.delete(key);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS) && !gl.isContextLost()) {
      const errors = gl.getAttachedShaders(p).map(s => gl.getShaderInfoLog(s)).filter(Boolean);
      throw new Error(key + ": " + [gl.getProgramInfoLog(p), ...errors].join(" "));
    }
    const at = {};
    for (let i = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) - 1; i >= 0; i--) {
      const { name } = gl.getActiveUniform(p, i);
      at[name.replace("[0]", "")] = gl.getUniformLocation(p, name);
    }
    programs.set(key, (made = { p, at, attributes }));
    return made;
  }
  function open() {
    if (gl && !lost) return true;
    if (lost) return false;
    try {
      gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false });
      if (!gl) { lost = true; return false; }
      parallel = gl.getExtension("KHR_parallel_shader_compile");
      buffer = gl.createBuffer(); noise = gl.createTexture();
      // The same clouds that the bar effects use, as a picture: soft, grainy and cells.
      const { soft, noise: grain, seam, cell } = barFx.kit, pixels = new Uint8Array(256 * 256 * 4);
      for (let y = 0, i = 0; y < 256; y++) for (let x = 0; x < 256; x++) {
        pixels[i++] = soft(x, y) * 255; pixels[i++] = grain(x, y) * 255; pixels[i++] = seam(x, y) * 255; pixels[i++] = cell(x, y) * 4;
      }
      gl.bindTexture(gl.TEXTURE_2D, noise);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 256, 256, 0, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    } catch (error) { console.warn("Class effects unavailable", error); lost = true; gl = null; }
    return Boolean(gl);
  }
  canvas.addEventListener("webglcontextlost", event => { event.preventDefault(); lost = true; gl = null; programs.clear(); linking.clear(); stop(); });
  canvas.addEventListener("webglcontextrestored", () => { lost = false; again(); });

  // Many things can move the boxes in one go. The next picture measures them once.
  const moved = () => { stale = true; };
  // What moves them without a word from the page: a box, a pet panel or the header that grows, or a scroll bar that comes.
  const sizes = window.ResizeObserver && new ResizeObserver(moved);
  function measure() {
    stale = false;
    const rects = [...new Set([...acts].flatMap(act => act.cards))].map(el => el.getBoundingClientRect()).filter(r => r.width);
    if (!rects.length) return;
    const MARGIN = Math.max(34, ...[...acts].map(act => act.margin || 0));
    for (const pose of tilts.values()) pose.level.clear();
    for (const have of lifted.values()) dress(have);
    const wide = document.documentElement.clientWidth, dpr = Math.min(2, window.devicePixelRatio || 1);
    const x0 = Math.max(0, Math.min(...rects.map(r => r.left)) - MARGIN), y0 = Math.min(...rects.map(r => r.top)) - MARGIN;
    const x1 = Math.min(wide, Math.max(...rects.map(r => r.right)) + MARGIN), y1 = Math.max(...rects.map(r => r.bottom)) + MARGIN;
    area = { x: x0 + window.scrollX, y: y0 + window.scrollY, w: x1 - x0, h: y1 - y0, dpr };
    // The numbers have the same room, so that one on a moving box never makes the page wider.
    for (const { style } of [canvas, layer]) Object.assign(style, { left: area.x + "px", top: area.y + "px", width: area.w + "px", height: area.h + "px" });
    // Only a new size costs a new canvas.
    for (const [side, size] of [["width", Math.round(area.w * dpr)], ["height", Math.round(area.h * dpr)]]) if (canvas[side] !== size) canvas[side] = size;
    if (canvas.isConnected) return;
    document.body.append(canvas, layer);
    for (const el of document.querySelectorAll("body, .main-grid, .champion-flipper, .pet-clip")) sizes?.observe(el);
  }

  // ---- numbers on top ----------------------------------------------------------------------
  // A copy looks like its number. The page can give that another size at any time, on a narrower window for instance, so
  // the copy asks again whenever the boxes are measured, but not in every picture.
  function dress({ text, number }) {
    const { font, letterSpacing, whiteSpace } = getComputedStyle(text);
    Object.assign(number.style, { font, letterSpacing, whiteSpace });
  }
  function lift(bar) {
    const have = lifted.get(bar);
    if (have) return void have.uses++;
    const text = bar.querySelector(".bar-text"), copy = document.createElement("div"), number = document.createElement("div");
    number.className = "bar-text"; copy.append(number); layer.append(copy);
    const made = { uses: 1, text, copy, number, turn: 1 };
    dress(made);
    lifted.set(bar, made);
    bar.classList.add("fx-lifted");
    if (area) follow(bar);
  }
  function drop(bar) {
    const have = lifted.get(bar);
    if (!have || --have.uses > 0) return;
    lifted.delete(bar); have.copy.remove(); bar.classList.remove("fx-lifted");
  }
  function follow(bar) {
    const have = lifted.get(bar), { text, copy, number, turn } = have, b = box(bar);
    if (number.textContent !== text.textContent) number.textContent = text.textContent;
    Object.assign(copy.style, { left: b.x + "px", top: b.y + "px", width: b.w + "px", height: b.h + "px" });
    const pose = tilts.size && tilts.get(bar.closest(".champion-flipper"));
    copy.style.visibility = (pose?.turn !== undefined ? pose.turn < 0.5 : seen(bar)) ? "" : "hidden";
    if (pose || copy.style.transform) {
      copy.style.transform = pose ? `perspective(${DEPTH}px) translate(${pose.x}px,${pose.y}px) rotate3d(${pose.axis},${pose.angle}deg)${pose.size !== 1 ? ` scale(${pose.size})` : ""}${pose.turn ? ` rotateY(${pose.turn * 180}deg)` : ""}` : "";
      if (pose) { const [cx, cy] = middle(pose); copy.style.transformOrigin = `${cx - b.x}px ${cy - b.y}px`; }
    }
    const size = /scale\(([\d.]+)/.exec(text.style.transform)?.[1] || 1;
    number.style.transform = `translate(-50%,-50%) scale(${(size * turn).toFixed(3)},${size})`;
  }

  // ---- a box that moves ----------------------------------------------------------------------
  // The page's own styles look at the cards from this far, in pixels.
  const DEPTH = 1200, LEVEL = [1, 0, 0, 0, 1, 0, 0, 0, 1], tilts = new Map();
  let held = null, fronting = false; // the pose of the box that is being drawn on, and whether it is drawn on its front
  const turns = window.CSS?.supports?.("rotate", "0 0 1 1deg");
  function tilt(card, pose) {
    const inner = card.querySelector(".card-inner");
    if (!pose || !turns) {
      if (tilts.delete(card)) inner.style.translate = inner.style.rotate = inner.style.scale = "";
      return;
    }
    const { x = 0, y = 0, rx = 0, ry = 0, rz = 0, size = 1, turn } = pose, angle = Math.hypot(rx, ry, rz) || 1e-6, n = [rx / angle, ry / angle, rz / angle];
    let have = tilts.get(card);
    if (!have) tilts.set(card, (have = { card, inner, level: new Map() }));
    const [a, b, c] = n, r = (angle * Math.PI) / 180, co = Math.cos(r), si = Math.sin(r), q = 1 - co;
    Object.assign(have, { x, y, size, angle, axis: n.map(v => v.toFixed(5)).join(",") });
    // The same turn as a matrix for the canvas, by columns: x and y to x, y and depth.
    have.m = [co + a * a * q, a * b * q + c * si, -(a * c * q - b * si) / DEPTH, a * b * q - c * si, co + b * b * q, -(b * c * q + a * si) / DEPTH];
    if (size !== 1) have.m = have.m.map(v => v * size);
    // And with the turn of the card itself.
    have.turn = turn;
    if (turn) {
      const t = turn * Math.PI, ct = Math.cos(t), st = Math.sin(t), [m0, m1, m2, m3, m4, m5] = have.m;
      have.over = [m0 * ct - (a * c * q + b * si) * size * st, m1 * ct - (b * c * q - a * si) * size * st, m2 * ct + (((co + c * c * q) * size) / DEPTH) * st, m3, m4, m5];
    }
    inner.style.translate = `${x}px ${y}px`;
    inner.style.rotate = `${n.map(v => v.toFixed(5)).join(" ")} ${angle}deg`;
    if (size !== 1 || inner.style.scale) inner.style.scale = size;
  }
  function front(draw) {
    if (held?.turn >= 0.5) return;
    fronting = true;
    try { draw(); } finally { fronting = false; }
  }
  const middle = pose => { const b = pose.level.get(pose.card) || box(pose.card); return [b.x + b.w / 2, b.y + b.h / 2]; };
  function tilted(pose) {
    if (!pose) return LEVEL;
    const [a, b, c, d, e, f] = (fronting && pose.turn && pose.over) || pose.m, [x, y] = middle(pose), z = 1 - c * x - f * y;
    // away from the middle, turned, moved, and back
    const X = pose.x - a * x - d * y, Y = pose.y - b * x - e * y;
    return [a + c * x, b + c * y, c, d + f * x, e + f * y, f, X + x * z, Y + y * z, z];
  }

  // ---- running -----------------------------------------------------------------------------
  // Is this side of the card up, or a whole card with its front up?
  const TURNED = ".card-inner.flipped, .card-inner.is-animating";
  const seen = el => el.isConnected && !el.closest(TURNED) && !el.querySelector(TURNED);
  const visible = (el, both) => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && (both || seen(el)) && r.bottom > 0 && r.top < innerHeight;
  };
  function add(act) {
    if (document.hidden || !act.cards.every(card => visible(card, act.both)) || !open()) return null;
    act.t = 0; act.alive = true; act.stop = () => end(act);
    acts.add(act);
    measure();
    if (!frame) { last = performance.now(); frame = requestAnimationFrame(tick); }
    show(0);
    return act.alive ? act : null;
  }
  function end(act) {
    if (!acts.delete(act)) return;
    act.alive = false;
    act.over?.();
    if (acts.size) return;
    cancelAnimationFrame(frame); frame = 0;
    for (const bar of [...lifted.keys()]) { lifted.get(bar).uses = 1; drop(bar); }
    canvas.remove(); layer.remove(); sizes?.disconnect();
    canvas.width = canvas.height = 1; // Give the memory back.
  }
  function stop() { for (const act of [...acts]) end(act); }
  function tick(now) {
    frame = requestAnimationFrame(tick);
    if (now - last < 31 && !stale && [...acts].every(act => act.calm)) return;
    const dt = clamp(now - last, 0, 50) / 1000;
    last = now; clock.t += dt;
    for (const act of acts) act.t += dt;
    for (const act of [...acts]) if (act.t >= act.secs) end(act);
    if (!acts.size) return;
    if (stale) measure();
    show(dt);
  }
  function show(dt) {
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    for (const act of [...acts].sort((a, b) => (a.z || 0) - (b.z || 0))) {
      // A drawing error may not hold up the log or the bars.
      try {
        held = act.on ? tilts.get(act.on) : null;
        act.paint(tools, act.t, dt);
      } catch (error) { console.warn("Class effect unavailable", error); end(act); }
    }
    held = null;
    for (const bar of lifted.keys()) follow(bar);
  }

  // ---- effects that last -------------------------------------------------------------------
  const kept = new Map();
  const begin = (one, now) => { if (!one.act?.alive) one.act = one.start(now) || null; };
  const again = () => { for (const one of kept.values()) if (visible(one.card, one.both)) begin(one, true); };
  // No drawing where nobody looks.
  const watch = window.IntersectionObserver && new IntersectionObserver(list => {
    for (const { target, isIntersecting } of list) for (const one of kept.values()) if (one.card === target) {
      if (isIntersecting) begin(one, true); else one.act?.stop();
    }
  });
  function keep(key, card, start, now, both = false) {
    let one = kept.get(key);
    if (one) begin(one, true);
    else { kept.set(key, (one = { card, start, both })); begin(one, now); watch?.observe(card); }
    return one.act;
  }
  function free(key) {
    const one = kept.get(key);
    if (!one || !kept.delete(key)) return null;
    if (![...kept.values()].some(other => other.card === one.card)) watch?.unobserve(one.card);
    return one.act?.alive ? one.act : null;
  }
  document.addEventListener("transitionend", event => { if (!event.target.matches?.(".card-inner")) return;
    for (const pose of tilts.values()) if (pose.inner === event.target) pose.level.clear();
    setTimeout(again, 60);
  });
  document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); else again(); });
  window.addEventListener("pagehide", stop);
  window.addEventListener("pageshow", again);
  window.addEventListener("resize", moved);
  document.fonts?.addEventListener?.("loadingdone", moved);

  // ---- drawing -----------------------------------------------------------------------------
  function draw({ p, at, attributes }, values, data, count, mode = "strip") {
    gl.useProgram(p);
    gl.bindTexture(gl.TEXTURE_2D, noise);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STREAM_DRAW);
    for (let i = 0; i < 2; i++) {
      if (i < attributes.length) {
        gl.enableVertexAttribArray(i);
        gl.vertexAttribPointer(i, 4, gl.FLOAT, false, attributes.length * 16, i * 16);
      } else gl.disableVertexAttribArray(i);
    }
    gl.uniform2f(at.uSize, area.w, area.h);
    if (at.uTilt) gl.uniformMatrix3fv(at.uTilt, false, tilted(held));
    if (at.uT) gl.uniform1f(at.uT, clock.t);
    for (const name in values) {
      const v = values[name];
      if (!at[name]) continue;
      if (typeof v === "number") gl.uniform1f(at[name], v);
      else gl["uniform" + (v.size || v.length) + "fv"](at[name], v);
    }
    gl.drawArrays({ strip: gl.TRIANGLE_STRIP, points: gl.POINTS, triangles: gl.TRIANGLES }[mode], 0, count);
  }
  // A box of an element inside its border, from the corner of the canvas. On a tilted card: where it is when the card is level.
  function box(el) {
    const pose = tilts.size && tilts.get(el.closest(".champion-flipper"));
    let level = pose && pose.level.get(el);
    if (level) return level;
    // While the card is turned, the browser's own answer would be for the turned bar.
    if (pose && el.closest(".card-front") && pose.inner.matches(".flipped, .is-animating")) { pose.level.set(el, (level = flat(el, pose.card))); return level; }
    if (pose) { pose.inner.style.translate = pose.inner.style.rotate = "none"; if (pose.size !== 1) pose.inner.style.scale = "none"; }
    const r = el.getBoundingClientRect(), b = el.clientLeft || 0;
    level = { x: r.left + window.scrollX - area.x + b, y: r.top + window.scrollY - area.y + b, w: r.width - 2 * b, h: r.height - 2 * b };
    if (pose) {
      pose.level.set(el, level);
      pose.inner.style.translate = `${pose.x}px ${pose.y}px`;
      pose.inner.style.rotate = `${pose.axis.replaceAll(",", " ")} ${pose.angle}deg`;
      if (pose.size !== 1) pose.inner.style.scale = pose.size;
    }
    return level;
  }
  // How far a card is turned over, from what the browser shows right now: 0 is its front, 1 its back.
  function turned(card) {
    const inner = card.querySelector(".card-inner"), flipped = inner.classList.contains("flipped");
    if (!flipped && !inner.classList.contains("is-animating") && !tilts.has(card)) return 0;
    const m = /matrix3d\(([-\d.e]+)/.exec(getComputedStyle(inner).transform);
    return m ? Math.acos(clamp(+m[1], -1, 1)) / Math.PI : flipped && !inner.classList.contains("is-animating") ? 1 : 0;
  }
  // Is the mouse at the little button in the corner of a card? An effect that moves the card holds it still then.
  let mouse = null;
  document.addEventListener("pointermove", e => { mouse = e.pointerType === "mouse" ? [e.clientX, e.clientY] : null; }, { passive: true });
  document.documentElement.addEventListener("pointerleave", () => { mouse = null; });
  function pointed(card) {
    if (!mouse) return false;
    const r = card.getBoundingClientRect(), x = mouse[0] - r.right, y = mouse[1] - r.top;
    return x > -70 && x < 24 && y > -34 && y < 64;
  }
  // The middle line of a turning card, seen from where the page looks: a function that puts a point of the box where it
  // is now. Points outside of the box keep their distance to it, so flames on its edge don't get flat.
  function hinge(c, turn) {
    const a = (turn < 0.5 ? turn : turn - 1) * Math.PI, co = Math.cos(a), si = Math.sin(a), cx = c.x + c.w / 2, cy = c.y + c.h / 2;
    return ([x, y]) => {
      if (!turn || turn === 1) return [x, y];
      const px = clamp(x, c.x, c.x + c.w), py = clamp(y, c.y, c.y + c.h), k = DEPTH / (DEPTH + (px - cx) * si);
      return [cx + (px - cx) * co * k + x - px, cy + (py - cy) * k + y - py];
    };
  }
  // A plate over a whole box in small fields, each corner put where `at` says. Triangles.
  function sheet(c, u, x0, y0, x1, y1, at) {
    const w = c.w / u, h = c.h / u, cut = (a, b, l) => [a, ...Array.from({ length: 9 }, (_, i) => (l * i) / 8), b].filter((v, i, all) => !i || v > all[i - 1]);
    const X = cut(x0, x1, w), Y = cut(y0, y1, h), data = [], v = (x, y) => [...at([c.x + x * u, c.y + y * u]), x, y];
    for (let j = 1; j < Y.length; j++) for (let i = 1; i < X.length; i++) {
      const a = v(X[i - 1], Y[j - 1]), b = v(X[i], Y[j - 1]), d = v(X[i - 1], Y[j]), e = v(X[i], Y[j]);
      data.push(...a, ...b, ...d, ...b, ...e, ...d);
    }
    return new Float32Array(data);
  }
  // The place of an element on the front of a card, whichever way the card is turned right now.
  function flat(el, card) {
    const c = box(card), inner = card.querySelector(".card-inner"), b = el.clientLeft || 0;
    let x = 0, y = 0;
    for (let e = el; e && e !== inner; e = e.offsetParent) { x += e.offsetLeft + (e === el ? 0 : e.clientLeft); y += e.offsetTop + (e === el ? 0 : e.clientTop); }
    return { x: c.x + x + b, y: c.y + y + b, w: el.offsetWidth - 2 * b, h: el.offsetHeight - 2 * b };
  }
  // The whole box of a champion with its border.
  const shell = card => box(card);
  // What an effect over a whole box keeps clear: both bars with their names and the status word, in units from its corner.
  // tight: only the status word itself, not the empty part of its row.
  function clear(card, c, u, tight = false) {
    const word = card.querySelector(".status-text"), row = tight ? word : word.parentElement, over = card.querySelector(TURNED), list = [...card.querySelectorAll(".resource-bar"), row].map(el => (over ? flat(el, card) : box(el)));
    const all = new Float32Array(list.flatMap((b, i) => [(b.x - c.x + (i === 2 ? (tight ? -4 : b.w * 0.4) : 0)) / u, (b.y - c.y) / u, (b.x - c.x + b.w) / u, (b.y - c.y + b.h) / u]));
    all.size = 4;
    return all;
  }
  // Where a line comes near a number, it gets thin and ends: 0 there, 1 a little way off.
  function away(clear, x, y) {
    let near = 99;
    for (let i = 0; i < 12; i += 4) near = Math.min(near, Math.hypot(Math.max(clear[i] - x, x - clear[i + 2], 0), Math.max(clear[i + 1] - y, y - clear[i + 3], 0)));
    return ease(near / 9);
  }
  // Short lines [x0, y0, way0, x1, y1, way1, thickness] in units from a box's corner, as triangles. P is the way and across.
  function web(parts, c, u, clear, half = 3) {
    const data = [];
    for (const [x0, y0, s0, x1, y1, s1, thin, tip = thin] of parts) {
      const l = Math.hypot(x1 - x0, y1 - y0) || 1, nx = -(y1 - y0) / l, ny = (x1 - x0) / l, wa = half * thin * away(clear, x0, y0), wb = half * tip * away(clear, x1, y1);
      if (wa + wb < 0.2) continue;
      const v = (x, y, w, s, e) => [c.x + (x + nx * w * e) * u, c.y + (y + ny * w * e) * u, s, e];
      const a = v(x0, y0, wa, s0, -1), b = v(x0, y0, wa, s0, 1), d = v(x1, y1, wb, s1, -1), e = v(x1, y1, wb, s1, 1);
      data.push(...a, ...b, ...d, ...b, ...e, ...d);
    }
    return new Float32Array(data);
  }
  // A rectangle over a bar, given in units from the bar's corner.
  function plate(b, u, x0, y0, x1, y1) {
    return new Float32Array([[x0, y0], [x0, y1], [x1, y0], [x1, y1]].flatMap(([x, y]) => [b.x + x * u, b.y + y * u, x, y]));
  }
  // A square round a point.
  function disc([x, y], r, u) {
    return new Float32Array([[-r, -r], [-r, r], [r, -r], [r, r]].flatMap(([a, b]) => [x + a * u, y + b * u, a, b]));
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
  // A curve that leaves A and arrives at B in the two directions given, with a wave on it.
  function curve(A, B, da, db, steps = 48, wave = null) {
    const C = [A[0] + da[0], A[1] + da[1]], D = [B[0] + db[0], B[1] + db[1]], span = Math.hypot(B[0] - A[0], B[1] - A[1]) || 1;
    const nx = -(B[1] - A[1]) / span, ny = (B[0] - A[0]) / span, path = [];
    for (let i = 0; i <= steps; i++) {
      const p = i / steps, q = 1 - p, a = q * q * q, b = 3 * q * q * p, c = 3 * q * p * p, d = p * p * p, off = wave ? wave(p) * Math.sin(Math.PI * p) : 0;
      path.push([a * A[0] + b * C[0] + c * D[0] + d * B[0] + nx * off, a * A[1] + b * C[1] + c * D[1] + d * B[1] + ny * off]);
    }
    return path;
  }
  // From x = ax on one bar to x = bx on another: straight across when they lie one above the other, in an arc
  // when they are side by side, over the bars or under them.
  function route(a, ax, b, bx, u, wave, under = false) {
    if (Math.abs(a.y - b.y) > 60) {
      const up = a.y > b.y ? -1 : 1, A = [ax, up < 0 ? a.y + 1 : a.y + a.h - 1], B = [bx, up < 0 ? b.y + b.h - 1 : b.y + 1], lean = Math.abs(B[1] - A[1]) * 0.42;
      return curve(A, B, [0, up * lean], [0, -up * lean], 52, wave);
    }
    const lean = Math.min(52 * u, 24 * u + Math.abs(bx - ax) * 0.26);
    if (!under) return curve([ax, a.y + 1], [bx, b.y + 1], [0, -lean], [0, -lean], 52, wave);
    const low = Math.max(a.y + a.h, b.y + b.h) + lean * 1.25;
    return curve([ax, a.y + a.h - 1], [bx, b.y + b.h - 1], [0, low - a.y - a.h], [0, low - b.y - b.h], 52, wave);
  }
  // A long way across the page asks for a thicker ribbon: the unit to draw it in.
  const thick = (a, b, u) => (Math.abs(a.y - b.y) > 60 ? u * 1.35 : u);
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
  function rim(card, point, u, { head, glow, far = 0.4, tint }) {
    if (glow <= 0.01 || !seen(card.querySelector(".card-front") || card)) return;
    const { data, count, length } = ribbon(outline(box(card), point[0], point[1]), 9, u);
    draw(program("frame", FLAT, FRAME), { uL: length, uHead: head * (length / 2 + 30), uGlow: glow, uFar: far, uTint: tint }, data, count);
  }
  // Sparks of one effect. toss() adds some, fly() moves and draws them.
  function swarm(u) {
    const list = [];
    let now = 0;
    return {
      toss(n, [x, y], { speed = 100, color, kind = 0, life = 0.5, lift: up = 0, spread = 0, size = 1, fall, aim = null, wide = Math.PI * 2 }) {
        for (let i = 0; i < n; i++) {
          const a = aim === null ? Math.random() * Math.PI * 2 : aim + (Math.random() - 0.5) * wide, v = speed * (0.3 + 0.7 * Math.random()) * u;
          list.push({ x: x + (Math.random() - 0.5) * spread * u, y: y + (Math.random() - 0.5) * spread * u, vx: Math.cos(a) * v, vy: Math.sin(a) * v - up * u,
            born: now, life: life * (0.6 + 0.6 * Math.random()), size: (1.4 + 2.6 * Math.random()) * u * size, color, kind, fall: fall ?? [-20, 380, 420, -26][kind], spin: Math.random(), turn: (Math.random() - 0.5) * 4 });
        }
      },
      fly(dt) {
        now += dt;
        const data = [];
        for (let i = list.length - 1; i >= 0; i--) {
          const b = list[i], age = now - b.born, q = age / b.life;
          if (q >= 1) { list.splice(i, 1); continue; }
          const x = b.x + b.vx * age * (1 - q * 0.3), y = b.y + b.vy * age * (1 - q * 0.2) + b.fall * age * age * 0.5 * u;
          const wide = [5.2, 1.5, 3.4, 9 + 8 * q][b.kind] * (b.kind === 3 ? 1 : 1 - q * 0.5), turn = (((b.spin + b.turn * age) % 1) + 1) % 1;
          data.push(x, y, b.size * wide * area.dpr, b.kind + turn * 0.99, ...b.color, (1 - q) * [0.9, 0.95, 0.95, 0.5][b.kind]);
        }
        if (data.length) draw(program("bits", BITS_V, BITS, ["a", "b"]), {}, new Float32Array(data), data.length / 8, "points");
      },
      get busy() { return list.length > 0; },
    };
  }
  // Single specks where the caller says: x, y, size in pixels, kind plus turn (0 to 0.99), and red, green, blue, light.
  function specks(data) {
    for (let i = 2; i < data.length; i += 8) data[i] *= area.dpr;
    if (data.length) draw(program("bits", BITS_V, BITS, ["a", "b"]), {}, new Float32Array(data), data.length / 8, "points");
  }
  const tools = { draw, program, FLAT, HEAD, FRAME, CLEAR, FOG, box, flat, shell, turned, front, pointed, posed: () => Boolean(held), hinge, sheet, away, web, clear, plate, disc, ribbon, curve, route, thick, outline, rim, specks, seen, clamp, seg, ease, out, inn, mix, unit: bar => bar.clientHeight / 18 };
  // The number of a lifted bar, turned about its middle: 1 is as it is, -1 back to front.
  tools.face = (bar, turn) => { const have = lifted.get(bar); if (have) have.turn = turn; };

  const cold = [["bits", BITS_V, BITS, ["a", "b"]]], idle = f => (window.requestIdleCallback ? requestIdleCallback(f) : setTimeout(f, 250));
  let warming = false;
  function heatUp() {
    const next = cold[0];
    if (!next || !open()) { warming = false; return; }
    try {
      // Checking compile/link status too early forces a round trip to the GPU.
      // Keep the job queued until the driver has finished, one program at a time.
      const [key, vertex, fragment, attrs] = next;
      if (parallel && !programs.has(key)) {
        if (!linking.has(key)) linking.set(key, link(vertex, fragment, attrs));
        if (!gl.getProgramParameter(linking.get(key), parallel.COMPLETION_STATUS_KHR)) {
          idle(heatUp);
          return;
        }
      }
      cold.shift();
      const { p, at, attributes } = program(...next), dot = new Float32Array(attributes.length * 12);
      if (!acts.size) {
        [[0, 0], [2, 0], [0, 2]].forEach(([x, y], i) => dot.set([x, y], i * attributes.length * 4));
        gl.useProgram(p);
        gl.uniform2f(at.uSize, 1, 1);
        if (at.uTilt) gl.uniformMatrix3fv(at.uTilt, false, LEVEL);
        gl.viewport(0, 0, 1, 1);
        gl.bindTexture(gl.TEXTURE_2D, noise); gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
        gl.bufferData(gl.ARRAY_BUFFER, dot, gl.STREAM_DRAW);
        for (let i = 0; i < 2; i++) if (i < attributes.length) { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 4, gl.FLOAT, false, attributes.length * 16, i * 16); } else gl.disableVertexAttribArray(i);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      }
    } catch (error) { console.warn("Class effects unavailable", error); lost = true; return; }
    idle(heatUp);
  }

  window.fxStage = {
    add, stop, lift, drop, swarm, tools, tilt, keep, free, moved,
    get playing() { return acts.size > 0; },
    // Something plays that will end by itself.
    get busy() { return [...acts].some(act => ![...kept.values()].some(one => one.act === act)); },
    get ready() { return !lost && open(); },
    // Builds shaders one by one when the page has a moment, and draws a dot with each, so that the first effect
    // doesn't stutter.
    warm(...list) { cold.push(...list); if (!warming) { warming = true; idle(heatUp); } },
  };
})();
