// The looks of the health and resource bars: blood in a glass vial, a moonwell, forge iron and
// charged amber.
//
// The page sets the width and the class of a .bar-fill as before. This file reads both and paints
// the contents on a canvas under the fill, which duel-bar-looks.css then makes see-through. So
// text, sizes, shield and timing stay with the page, and a browser that can't draw a look keeps
// the plain CSS bar. While duel-bar-fx.js plays an effect, the contents end at its moving edge.
//
// A look is a fragment shader, plus `match`: its colors for the effects in duel-bar-fx-*.js.
// barLooks.dress(root) gives the bars under root their look. The page calls it whenever it
// builds the pet rows anew, also when none are left, because that lets go of the old bars too.
(() => {
  // What every shader shares.
  const SHARED = `
precision highp float;
uniform vec2  uRes;    // canvas size in pixels
uniform float uLevel;  // how full the bar is, 0 to 1
uniform float uTime;   // seconds, runs faster while the bar is stirred
uniform float uFlow;   // how far the contents have been pushed along
uniform float uTilt;   // the contents leaning over as they swing, behind a straight end
uniform float uStir;   // 0 calm, 1 just hit
uniform float uTrail;  // where the fill was before the last loss
uniform float uGain;   // 1 just gained, fades to 0
uniform float uDead;   // 1 when the champion is dead
uniform float uSeed;   // so no two bars share a pattern

const vec3 LIGHT = vec3(-0.42, 0.62, 0.66);      // torch, up and to the left
const vec3 TORCH = vec3(1.0, 0.80, 0.56);

float sat(float x){ return clamp(x, 0.0, 1.0); }
float raise(float x, float n){ return pow(max(x, 0.0), n); }
float sq(float x){ return x*x; }
float bell(float x){ return exp(-x*x); }
float ramp(float a, float b, float x){ float t = sat((x - a)/(b - a)); return t*t*(3.0 - 2.0*t); }   // a may be larger than b
float hash(vec2 p){ p += uSeed; vec3 q = fract(p.xyx * 0.1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
vec2 hash2(vec2 p){ p += uSeed; vec3 q = fract(p.xyx * vec3(0.1031, 0.1030, 0.0973)); q += dot(q, q.yzx + 33.33); return fract((q.xx + q.yz) * q.zy); }
float noise(vec2 p){
  vec2 i = floor(p), f = fract(p);
  f = f*f*f*(f*(f*6.0 - 15.0) + 10.0);
  return mix(mix(hash(i), hash(i + vec2(1,0)), f.x), mix(hash(i + vec2(0,1)), hash(i + vec2(1,1)), f.x), f.y);
}
const mat2 TURN = mat2(1.6, 1.2, -1.2, 1.6);
float fbm(vec2 p){ float s = 0.0, a = 0.5; for (int i = 0; i < 4; i++) { s += a*noise(p); p = TURN*p + 7.3; a *= 0.5; } return s/0.9375; }
float fbm2(vec2 p){ return (noise(p)*0.62 + noise(TURN*p + 3.1)*0.38); }
// nearest and second nearest cell: x = distance to centre, y = distance to border, zw = cell id
vec4 cells(vec2 p, float t){
  vec2 n = floor(p), f = fract(p), mr = vec2(0.0), mg = vec2(0.0);
  float md = 8.0;
  for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) {
    vec2 g = vec2(float(i), float(j)), o = hash2(n + g);
    o = 0.5 + 0.42*sin(t + 6.2831*o);
    vec2 r = g + o - f; float d = dot(r, r);
    if (d < md) { md = d; mr = r; mg = g; }
  }
  float me = 8.0;
  for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) {
    vec2 g = mg + vec2(float(i), float(j)), o = hash2(n + g);
    o = 0.5 + 0.42*sin(t + 6.2831*o);
    vec2 r = g + o - f, dr = r - mr;
    if (dot(dr, dr) > 0.00001) me = min(me, dot(0.5*(mr + r), normalize(dr)));
  }
  return vec4(sqrt(md), me, n + mg);
}
// just the distance to the nearest centre, at half the cost
float near1(vec2 p, float t){
  vec2 n = floor(p), f = fract(p); float md = 8.0;
  for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) {
    vec2 g = vec2(float(i), float(j)), r = g + 0.5 + 0.42*sin(t + 6.2831*hash2(n + g)) - f;
    md = min(md, dot(r, r));
  }
  return sqrt(md);
}
// colour of a glowing hot thing, 0 cold to 1 white hot
vec3 heat(float t){ t = clamp(t, 0.0, 1.2); float r = t*sqrt(t); return vec3(1.95*r, 1.05*r*r, 0.62*r*r*r*r); }
float px(){ return 1.0/uRes.y; }
float aspect(){ return uRes.x/uRes.y; }
// How far p.x is past the end of the fill, negative inside it. The end is one straight, upright line,
// exactly at the level, whatever the contents do (only a completely empty or full bar is nudged past its frame).
float past(vec2 p){ return p.x - uLevel*aspect() - 2.0*px()*(step(0.9995, uLevel) - step(uLevel, 0.0005)); }
float outside(float d){ return clamp(0.5 + d/px(), 0.0, 1.0); }      // 0 in the fill, 1 past it, one pixel of blend
// joins the fill c and the empty part e: a thin lit face on one side of the line, a thin shadow on the other,
// so the end reads as one clean stroke from top to bottom on every material
vec3 ending(vec3 c, vec3 e, float d, vec3 face){
  c = mix(c, max(c*1.15, face*(0.86 + 0.30*gl_FragCoord.y/uRes.y)), 0.85*ramp(-0.072, -0.035, d));
  e *= 1.0 - 0.78*ramp(0.085, 0.0, d);
  return mix(c, e, outside(d));
}
// what flows leans and swings back behind that line when it is jolted
vec2 slosh(vec2 p){ return vec2(p.x - uTilt*(p.y - 0.5), p.y); }
// the carved recess the contents sit in
vec3 recess(vec2 p){
  float n = fbm(p*vec2(3.1, 5.0) + 11.0);
  vec3 c = mix(vec3(0.010, 0.008, 0.0065), vec3(0.034, 0.027, 0.020), n);
  c *= 1.0 - 0.75*ramp(0.45, 1.0, p.y);
  c += vec3(0.040, 0.029, 0.017)*ramp(0.13, 0.0, p.y)*(0.6 + 0.8*n);
  return c;
}
// broken pieces left lying for a moment: x = how solid, y = how much light this face catches
vec2 shards(vec2 p, float size, float amount){
  vec4 s = cells(p*size + 0.3*noise(p*size*1.7), 2.0);
  float h = hash(s.zw + 1.0), cut = 0.10 + 0.26*(1.0 - amount) + 0.12*h;
  return vec2(ramp(cut, cut + 0.05 + px()*size, s.y)*step(h, 0.55), 0.25 + 0.95*hash(s.zw + 4.0));
}
// 1 where something was a moment ago, fading toward where it used to end
float lately(float x, float soft){ float now = uLevel*aspect(), was = uTrail*aspect(); return sat((was - now)*4.0)*ramp(0.02, -soft, x - was); }
vec3 contents(vec2 p, vec3 bed);
void main(){
  vec2 p = gl_FragCoord.xy/uRes.y;
  vec3 bed = recess(p);
  vec3 c = contents(p, bed)*(1.0 - 0.45*uDead);
  c *= 1.0 - 0.45*ramp(0.10, 0.0, 1.0 - p.y);           // shade under the top lip
  c *= 1.0 - 0.30*ramp(0.16, 0.0, p.x) - 0.30*ramp(0.16, 0.0, aspect() - p.x);
  c = c*(2.51*c + 0.03)/(c*(2.43*c + 0.59) + 0.14);            // film response
  c = pow(clamp(c, 0.0, 1.0), vec3(1.0/2.2));
  gl_FragColor = vec4(c + (hash(gl_FragCoord.xy) - 0.5)/255.0, 1.0);
}
`;

  const LOOKS = {
    // Blood vial: thick blood in an old glass tube. It clings to the glass as it drains.
    health: {
      match: { red: ["#5e1413", "#7d0c0d", "#a81513"], shade: 0.66 },
      shader: `
vec3 contents(vec2 p, vec3 bed){
  float y = 2.0*p.y - 1.0, round_ = sqrt(max(0.0, 1.0 - y*y*0.97));
  float d = past(p);
  vec2 q = vec2(slosh(p).x - uFlow, y*(0.62 + 0.25*round_));
  float t = uTime*0.12;
  vec2 w = vec2(fbm2(q*0.8 + vec2(-t, t*0.7)), fbm2(q*0.9 + vec2(5.2 + t*0.6, -t)));
  float n = fbm2(q*vec2(0.75, 1.3) + (w - 0.5)*1.7 + vec2(-t*0.9, 0.0));
  float fine = fbm(q*vec2(1.6, 4.0) + (w - 0.5)*5.0 + vec2(-t*1.4, 3.0));
  float strand = ramp(0.22, 0.85, n*0.72 + fine*0.28);
  // a full tube bends torchlight from above into a warm band low in the blood
  float focus = bell((y + 0.52 + 0.30*(w.x - 0.5))/0.30);
  vec3 c = mix(vec3(0.040, 0.0006, 0.0018), vec3(0.215, 0.0030, 0.0052), strand*strand);
  c *= 0.55 + 0.65*round_;
  c += mix(vec3(0.110, 0.0014, 0.0024), vec3(0.660, 0.0150, 0.0105), strand)*focus*(0.65 + 0.7*w.y);
  c += vec3(0.62, 0.0230, 0.0120)*exp(min(d, 0.0)*4.2)*(0.20 + 0.80*focus);   // thin at the end, so light gets through
  // small bubbles riding along the top of the tube
  for (int i = 0; i < 2; i++) {
    float s = 1.9 + 1.3*float(i), x = q.x/s - uTime*(0.016 + 0.010*float(i)), id = floor(x);
    vec2 r = hash2(vec2(id, 3.0 + float(i)));
    float rad = mix(0.028, 0.080, r.x*r.x);
    vec2 b = vec2((fract(x) - 0.25 - 0.5*r.x)*s, p.y - 0.87 + rad + 0.012*sin(uTime*1.7 + 9.0*r.x))/rad;
    float on = step(0.40, r.y)*step(d, -0.14), k = length(b);
    c = mix(c, c*0.35 + vec3(0.30, 0.020, 0.012)*ramp(-0.2, 1.0, dot(b, vec2(0.5, -0.8))), on*ramp(1.15, 0.85, k));
    c += TORCH*0.40*on*ramp(0.42, 0.10, length(b - vec2(-0.32, 0.40)));
  }
  // empty glass, with the film the blood leaves behind
  vec3 e = bed + vec3(0.010, 0.0075, 0.0055)*raise(1.0 - round_, 1.5);
  float film = lately(p.x, 1.2);
  float runs = ramp(0.30, 0.70, noise(vec2(p.x*3.1, 2.0 + p.y*0.7)) + 0.25*(1.0 - round_) - 0.15*p.y);
  e = mix(e, vec3(0.130, 0.0022, 0.0030)*(0.5 + 0.9*bell((y + 0.6)/0.3)), film*(0.10 + 0.55*runs)*ramp(0.0, 0.25, d));
  e += vec3(0.060, 0.0018, 0.0012)*exp(-max(d, 0.0)*3.5)*(1.0 - uDead);
  c = ending(c, e, d, vec3(0.70, 0.045, 0.030));
  c *= 1.0 - 0.45*bell((d - 0.03)*26.0)*step(0.0, d);     // a thin dark line in the glass where the blood ends
  // one torch, reflected in glass that is no longer smooth
  float m = fbm2(vec2(p.x*1.3 + 2.0, 4.0)), a = p.x/aspect();
  float glow_ = bell((a - 0.30)/0.17) + 0.30*bell((a - 0.86)/0.07);
  float band = bell((y - 0.64 - 0.07*(m - 0.5))/(0.060 + 0.045*m));
  c += TORCH*glow_*(0.150*band*ramp(0.15, 0.75, m) + 0.010*bell((y - 0.55)/0.35));
  c += TORCH*0.012*raise(1.0 - round_, 1.2);
  return c;
}
`,
    },
    // Moonwell: clear, glowing water over dark stone. Spending leaves pools behind.
    mana: {
      match: { light: "190,232,255", hot: ["#cfeaff", "#7cc4f5", "#3f86c8"], dry: ["#0d3f70", "#08284c", "#041428"] },
      shader: `
float web(vec2 q, float t){                                         // light gathered by the ripples above
  vec2 w = 0.22*vec2(sin(q.y*2.3 + t*1.1), cos(q.x*2.1 - t*0.9));
  float a = near1(q + w, t), b = near1(TURN*q*0.62 - w + 4.0, t*1.23 + 2.0);
  return min(raise(min(a, b)*1.75, 5.0), 2.6);
}
vec3 contents(vec2 p, vec3 bed){
  float y = 2.0*p.y - 1.0;
  float d = past(p);
  float t = uTime*0.9;
  // rings running back from the end of the water when it is disturbed
  float ring = sin(d*9.0 + uTime*7.0)*exp(d*0.55)*uStir;
  vec2 g = vec2(noise(p*1.7 + vec2(-t*0.35, 1.0)) - 0.5, noise(p*1.7 + vec2(4.0, t*0.30)) - 0.5)*0.5 + vec2(ring*0.10, 0.0);
  vec2 q = slosh(p) - vec2(uFlow*0.7, 0.0) + g*0.35;
  float depth = sat(0.35 + 0.9*fbm2(q*vec2(0.5, 1.1) + vec2(-t*0.06, 2.0)) + 0.25*y);   // deep and shallow places
  float shore = 1.0 - exp(min(d, 0.0)*2.2);
  float L1 = web(q*1.45 + vec2(-t*0.10, 0.0), t*0.9);
  float L2 = web(q*2.60 + vec2(t*0.07, 3.0), t*1.1 + 5.0);
  float stone = 0.55 + 0.9*fbm(q*vec2(2.6, 4.0) + 11.0);
  vec3 c = mix(vec3(0.003, 0.034, 0.100), vec3(0.0008, 0.0050, 0.036), depth*shore)*stone;
  c += vec3(0.014, 0.200, 0.560)*L1*(1.05 - 0.75*depth);
  c += vec3(0.050, 0.330, 0.640)*L2*0.30*(1.0 - 0.7*depth);
  c += vec3(0.001, 0.012, 0.062)*(1.0 + 1.6*uGain);                 // the water itself glows
  // moonlight on the surface
  float gl = noise(p*vec2(5.0, 13.0) + g*9.0 + vec2(-t*0.9, t*0.4)), spot = noise(p*vec2(1.1, 1.9) + g*3.0 + vec2(t*0.25, 5.0));
  c += vec3(0.50, 0.74, 1.0)*ramp(0.70, 0.95, gl)*ramp(0.55, 0.90, spot)*(0.15 + 0.85*p.y)*0.26;
  // motes of light drifting up
  for (int i = 0; i < 2; i++) {
    vec2 s = vec2(q.x*(0.9 + 0.5*float(i)) - t*0.05, p.y*1.0 - uTime*(0.05 + 0.03*float(i)));
    vec2 id = floor(s*vec2(1.0, 1.0)), r = hash2(id + 31.0*float(i));
    vec2 f = fract(s) - 0.2 - 0.6*r;
    float k = length(f/vec2(0.9 + 0.5*float(i), 1.0));
    c += vec3(0.45, 0.80, 1.0)*(0.0006/(k*k + 0.0006))*0.42*(0.5 + 0.5*sin(uTime*1.3 + 40.0*r.x))*step(d, -0.1);
  }
  // bright line where the water ends, wet stone after it
  c += vec3(0.16, 0.55, 0.95)*bell((d + 0.055)*18.0)*0.75;
  float wet = exp(-max(d, 0.0)*1.7), left_ = lately(p.x, 1.4);
  float pool = fbm(p*vec2(1.9, 2.6) + 7.0) + 0.05*sin(p.x*9.0 + uTime*3.0) - 0.62 + 0.24*left_, film = ramp(0.0, 0.07, pool);
  vec3 e = bed*(1.0 - 0.35*max(wet, left_));
  e += vec3(0.006, 0.050, 0.130)*exp(-max(d, 0.0)*2.3)*(1.0 + web(p*1.6 + t*0.1, t)*2.0)*0.55;
  e += 0.60*left_*ramp(0.0, 0.25, d)*(film*(vec3(0.002, 0.026, 0.095) + vec3(0.010, 0.130, 0.380)*web(q*1.6, t)*0.5) + vec3(0.040, 0.220, 0.450)*bell((pool - 0.02)*32.0)*0.35);
  e *= 1.0 - 0.45*bell((d - 0.03)*20.0);
  return ending(c, e, d, vec3(0.14, 0.50, 0.95));
}
`,
    },
    // Forge iron: a hammered bar straight out of the fire. Gains throw sparks, spent iron cools.
    rage: {
      match: { light: "255,214,150", hot: ["#ffe2b0", "#ffb25a", "#e06a1c"], dry: ["#5a1e0a", "#381006", "#1c0703"] },
      shader: `
float beaten(vec2 q){                                              // shallow dents, one per hammer blow
  float a = near1(q*vec2(1.15, 1.7) + 0.35*noise(q*2.0), 1.0), b = near1(q*vec2(0.8, 1.2) + 6.0, 2.0);
  return a*a*0.55 + b*b*0.45;
}
vec3 contents(vec2 p, vec3 bed){
  vec2 q = p; float e1 = 0.05;
  float h = beaten(q), hx = (beaten(q + vec2(e1, 0.0)) - h)/e1, hy = (beaten(q + vec2(0.0, e1)) - h)/e1;
  float pit = fbm(q*vec2(6.0, 8.0) + 1.0), broad = fbm(q*vec2(0.8, 1.6) + 5.0);
  float d = past(p);
  float b = min(p.y, 1.0 - p.y), side = p.y > 0.5 ? 1.0 : -1.0;
  float over = max(ramp(0.055, 0.075 + px(), b + 0.014*(pit - 0.5)), ramp(-0.40, -0.10, d)*step(d, 0.0));             // it lies in the recess with a gap around it
  // hottest at the working end, dull red toward the tongs, with waves of heat running through
  float along = exp(min(d, 0.0)*2.2/max(1.6, uLevel*aspect()*0.55));
  float wave = fbm2(vec2(q.x*0.60 - uTime*0.26, q.y*0.6 + uTime*0.05)) - 0.5;
  float T = 0.40 + 0.25*along + 0.26*wave + 0.16*uGain + 0.10*uStir - 0.10*sq(abs(2.0*p.y - 1.0)) + 0.06*(0.5 - h);
  // scale: dark burnt skin that flakes away where the bar is hottest
  float draw = fbm2(vec2(q.x*1.1, q.y*17.0)) - 0.5;                                // lines drawn out along the bar by the hammer
  float flake = broad*0.62 + pit*0.38 + 0.05*draw - 0.285 - 0.50*T, skin = ramp(0.00, 0.085, flake);
  float glow_ = T*(1.0 - 0.66*skin)*(0.84 + 0.32*pit + 0.16*draw);
  vec3 c = heat(glow_)*vec3(1.0, 0.86, 0.62);
  vec3 n = normalize(vec3(-hx*0.26, -hy*0.26 + 0.85*side*ramp(0.20, 0.07, b), 1.0));
  float l = max(dot(n, normalize(LIGHT)), 0.0);
  c *= 0.42 + 0.85*l*l;
  c += vec3(0.060, 0.048, 0.041)*TORCH*(0.05 + 1.0*l*l*l)*(0.2 + 1.1*pit)*(0.10 + 0.90*skin);
  c += TORCH*raise(l, 34.0)*0.16;
  c += heat(0.80)*0.42*bell((d + 0.05)*13.0);                            // the end face
  // light on the stone around it, and the cooling length it leaves behind
  float left_ = lately(p.x, 1.8);
  vec3 e = bed + vec3(0.200, 0.020, 0.002)*exp(-max(d, 0.0)*2.6)*(0.6 + 0.8*pit);
  vec3 cold = vec3(0.034, 0.030, 0.028)*(0.3 + 1.1*pit)*(0.2 + 1.4*l*l) + heat(0.19*left_*(0.25 + 1.0*ramp(0.30, 0.70, broad*0.7 + pit*0.3 + 0.35*draw)))*vec3(1.0, 0.7, 0.5);
  e = mix(e, cold, sat(left_*2.0)*over*0.80);
  // sparks when it is struck or fed
  float power = max(uGain, uStir);
  for (int i = 0; i < 7; i++) {
    float fi = float(i); vec2 r = hash2(vec2(fi, 4.0)), r2 = hash2(vec2(fi, 9.0));
    float life = fract(uTime*(0.9 + r.x) + r.y);
    vec2 v = vec2(1.6 + 2.2*r2.x, 0.95*(r2.y - 0.25)), at = vec2(uLevel*aspect() - 0.05, 0.2 + 0.6*r.x) + v*life - vec2(0.0, 1.5*life*life);
    vec2 dir = normalize(v - vec2(0.0, 3.0*life)), o = p - at; float s = clamp(dot(o, dir), -0.22, 0.0);
    e += vec3(2.2, 0.85, 0.16)*sq(1.0 + s/0.22)*ramp(0.016 + px(), 0.0, length(o - dir*s))*(1.0 - life)*power;
  }
  c = mix(bed*0.35 + vec3(0.170, 0.014, 0.0012)*T, c, over);
  return ending(c, e, d, vec3(1.35, 0.72, 0.22));
}
`,
    },
    // Charged amber: fossil resin with static crawling through its flaws.
    energy: {
      match: { light: "255,236,170", hot: ["#fff0b8", "#f5c04a", "#c07a16"], dry: ["#58380a", "#372106", "#1d1103"] },
      shader: `
vec3 contents(vec2 p, vec3 bed){
  float y = 2.0*p.y - 1.0, t = uTime;
  float d = past(p);
  // the resin ran down the bark in layers, and each layer bends the light
  vec2 w = vec2(fbm2(p*vec2(0.55, 1.0) + 1.0), fbm2(p*vec2(0.55, 1.0) + 7.0)) - 0.5;
  float flow = fbm(vec2(p.x*0.42, p.y*2.1) + w*3.0 + 3.0), silt = fbm(vec2(p.x*0.9, p.y*6.0) + w*6.0 + 12.0);
  float layer = sq(sat(1.0 - abs(flow - 0.52)*7.0));
  float sun = ramp(0.28, 0.78, noise(vec2(p.x*0.40 - t*0.15, 3.0 + t*0.04)));   // light travelling through
  float low = bell((y + 0.38 + 0.7*w.y)/0.42);
  vec3 c = mix(vec3(0.020, 0.0042, 0.0003), vec3(0.120, 0.0420, 0.0024), ramp(0.30, 0.70, flow));
  c *= 0.45 + 1.0*silt;
  c += vec3(0.560, 0.2650, 0.0170)*low*(0.10 + 0.80*sun)*(0.25 + 1.0*ramp(0.30, 0.68, flow))*(0.6 + 0.6*silt);
  c += vec3(0.300, 0.1350, 0.0090)*layer*(0.20 + 0.70*sun);
  c += vec3(0.380, 0.1700, 0.0110)*exp(min(d, 0.0)*3.4)*(0.35 + 0.65*low);
  // sun spangles: round stress cracks that flare when the light finds them
  for (int i = 0; i < 2; i++) {
    float z = 0.80 + 0.75*float(i); vec4 sp = cells(p*vec2(z, z*1.25) + w*0.4 + 4.0*float(i), 2.0); vec2 r = hash2(sp.zw + 5.0);
    float R0 = 0.13 + 0.20*r.x, k = sp.x/R0, flare = raise(0.5 + 0.5*sin(6.28*r.y + t*0.55 + p.x*0.5), 6.0);
    float scales = 0.45 + 0.75*noise(vec2(k*5.0, r.y*50.0) + 2.0*noise(p*7.0));
    c += vec3(0.95, 0.52, 0.070)*ramp(1.0, 0.86, k)*step(0.50, r.y)*(0.015 + 0.42*flare)*scales*(0.25 + 0.75*k*k);
  }
  // trapped air
  vec2 u = p*vec2(3.0, 3.4) + 9.0, id = floor(u), rb = hash2(id), f = fract(u) - 0.25 - 0.5*rb;
  float br = 0.04 + 0.10*rb.x*rb.x, k = length(f)/br, on = step(0.70, hash(id + 2.0));
  c = mix(c, c*0.35 + vec3(0.42, 0.21, 0.02)*ramp(0.1, 1.0, dot(f, vec2(0.5, -0.8))/br), on*ramp(1.1, 0.85, k)*0.8);
  c += TORCH*0.30*on*ramp(0.45, 0.10, length(f/br - vec2(-0.32, 0.38)));
  // static, quick and thin, following the flaws
  vec2 sq = p + w*0.5; float v = abs(fbm2(TURN*sq*vec2(0.72, 0.95) + 20.0) - 0.5 + 0.07*(noise(sq*9.0 + t*1.5) - 0.5))*1.2;
  float run = fract(p.x*0.15 - t*0.32), head = ramp(0.55, 0.90, run)*ramp(1.0, 0.90, run);
  float power = 0.85*head + 1.0*uStir + 0.9*uGain*exp(min(d, 0.0)*0.4);
  c += vec3(1.2, 1.0, 0.55)*power*(0.95*ramp(0.013 + 0.8*px(), 0.0, v) + 0.0060/(v + 0.014));
  // polished skin
  float m = fbm2(vec2(p.x*0.9 + 5.0, 2.0)), a = p.x/aspect(), g = bell((a - 0.30)/0.18) + 0.25*bell((a - 0.84)/0.08);
  c += TORCH*g*0.075*bell((y - 0.64 - 0.25*(m - 0.5))/(0.08 + 0.06*m))*ramp(0.2, 0.7, m);
  c *= 0.50 + 0.50*ramp(1.0, 0.66, abs(y));
  c += vec3(0.75, 0.40, 0.06)*0.30*bell((d + 0.035)*20.0);
  float gone = lately(p.x, 1.6); vec2 s = shards(p, 2.8, gone);
  vec3 e = bed*(1.0 - 0.55*exp(-max(d, 0.0)*7.0)) + vec3(0.075, 0.034, 0.003)*exp(-max(d, 0.0)*2.4);
  e *= 1.0 - 0.4*s.x*gone;
  e += vec3(0.300, 0.1250, 0.0080)*s.x*s.y*s.y*gone;
  return ending(c, e, d, vec3(0.95, 0.55, 0.09));
}
`,
    },
    // Runeblade: a forged greatsword with cold light burning in its runes.
    runic: {
      match: { light: "176,240,255", hot: ["#d3f7ff", "#6fe0fb", "#1fa3c9"], dry: ["#0b4c60", "#073242", "#031a24"] },
      shader: `
float seg(vec2 p, vec2 a, vec2 b){ vec2 v = b - a, w = p - a; return length(w - v*sat(dot(w, v)/dot(v, v))); }
// distance to the inscription that runs down the fuller; the signs are made up, each one a stave with slanted cuts
float inscription(vec2 p){
  const float W = 0.42; float x = p.x/W, id = floor(x);
  vec2 q = vec2((fract(x) - 0.5)*W, p.y - 0.5); vec4 r = vec4(hash2(vec2(id, 6.0)), hash2(vec2(id, 11.0)));
  if (r.z > 0.5) q.y = -q.y;
  if (r.w > 0.5) q.x = -q.x;
  if (r.x > 0.92) return min(seg(abs(q), vec2(0.0, 0.135), vec2(0.095, 0.0)), length(q));              // now and then a lozenge with a point in it
  float s = 0.045*step(0.5, r.y), k = seg(q, vec2(-s, -0.145), vec2(-s, 0.145));
  k = min(k, seg(q, vec2(-s, 0.140), vec2(0.105 - s, 0.030 + 0.045*r.y)));
  k = min(k, r.x > 0.45 ? seg(q, vec2(0.105 - s, 0.030 + 0.045*r.y), vec2(-s, -0.055)) : seg(q, vec2(-0.075 - s, -0.020), vec2(0.075 - s, -0.115)));
  if (r.y > 0.55 && r.x < 0.70) k = min(k, seg(q, vec2(0.115, -0.145), vec2(0.115, -0.015)));
  return k;
}
vec3 contents(vec2 p, vec3 bed){
  float d = past(p), t = uTime;
  float b = min(p.y, 1.0 - p.y), side = p.y > 0.5 ? 1.0 : -1.0;
  // steel folded over and over: the layers show as fine lines that run along the blade
  vec2 g = vec2(p.x*0.26, p.y*2.6);
  float fold = noise(g + 5.0) + 0.45*noise(g*vec2(3.1, 1.3) + 9.0), line_ = abs(fract(fold*7.0 + p.y*5.0) - 0.5)*2.0, grit = noise(p*vec2(5.0, 60.0));
  float steel = 0.30 + 0.75*ramp(0.05, 0.75, line_) + 0.45*(grit - 0.5);
  // the section of the blade: ground edge, flat, fuller
  float edge_ = ramp(0.160, 0.145, b), wall = ramp(0.245, 0.262, b)*ramp(0.318, 0.298, b), full = ramp(0.272, 0.302, b);
  vec3 n = normalize(vec3(0.16*(line_ - 0.5), side*(1.10*edge_ + 0.16 - 1.30*wall), 1.0));
  float l = max(dot(n, normalize(LIGHT)), 0.0), shine = ramp(0.22, 0.80, noise(vec2(p.x*0.75, side + 2.0)));
  // cold light travelling from the hilt to the point; a gain sends one bright wave down the blade
  float far = p.x/max(uLevel*aspect(), 0.2);
  float pulse = ramp(0.25, 0.80, noise(vec2(p.x*0.42 - t*0.55, 3.0))), wave = uGain*bell((far - 1.25*(1.0 - uGain))*3.2);
  float power = 0.60 + 0.65*pulse + 1.5*wave + 0.40*uGain + 0.5*uStir;
  float breath = noise(vec2(p.x*1.5 - t*0.5, p.y*4.0 + t*0.15));
  vec3 c = vec3(0.046, 0.066, 0.082)*steel*(0.10 + 2.0*l*l*l);
  c += mix(TORCH, vec3(0.62, 0.86, 1.0), 0.55)*edge_*step(0.0, side)*raise(l, 6.0)*(0.03 + 0.42*shine)*(0.45 + 0.55*steel);   // torchlight along the ground edge
  c += vec3(0.26, 0.52, 0.62)*ramp(0.011 + px(), 0.0, abs(b - 0.152))*(0.15 + 0.60*shine)*(side > 0.0 ? 1.0 : 0.45);
  c += vec3(0.002, 0.170, 0.280)*power*exp(-max(0.29 - b, 0.0)*9.0)*(0.25 + 0.80*steel)*(side > 0.0 ? 0.8 : 1.1);           // the glow of the runes on the steel
  c *= 1.0 - 0.55*wall*step(0.0, side);
  // the fuller, filled with light
  float k = inscription(p), R = 0.026;
  vec3 pool = mix(vec3(0.0008, 0.044, 0.078), vec3(0.001, 0.235, 0.385), 0.20 + 0.80*breath)*power*(1.0 - 0.45*ramp(0.36, 0.29, b)*step(0.0, side));
  c = mix(c, pool*(0.70 + 0.35*steel), full);
  c += vec3(0.002, 0.290, 0.520)*full*power*0.026/(k + 0.034);
  c += vec3(0.34, 0.92, 1.15)*full*power*ramp(R + 0.5*px(), R*0.25, k)*mix(0.50, 0.95, ramp(40.0, 110.0, uRes.y));   // softer on a small bar, so the number stays on top
  float lies = ramp(0.030, 0.048 + px(), b);                                                        // it lies in the recess with a gap around it
  c = mix(bed*0.30 + vec3(0.001, 0.040, 0.072)*power, c, lies);
  c += vec3(0.01, 0.38, 0.65)*bell((d + 0.035)*20.0)*0.6;
  // spent steel goes dark and cold, and its runes die out last
  float left_ = lately(p.x, 1.8);
  vec3 e = bed + vec3(0.001, 0.036, 0.064)*exp(-max(d, 0.0)*2.4);
  vec3 cold = vec3(0.034, 0.042, 0.050)*steel*(0.25 + 1.4*l*l)*(1.0 - 0.4*full) + vec3(0.004, 0.320, 0.560)*full*left_*left_*(ramp(R*1.6, R*0.3, k) + 0.010/(k + 0.03));
  e = mix(e, cold, sat(left_*2.0)*lies*0.85);
  return ending(c, e, d, vec3(0.24, 0.82, 1.10));
}
`,
    },
  };
  const KINDS = Object.keys(LOOKS);
  const UNIFORMS = [
    "uRes", "uLevel", "uTime", "uFlow", "uTilt", "uStir", "uTrail", "uGain", "uDead", "uSeed",
  ];

  // One hidden WebGL canvas paints every bar in turn.
  const stage = document.createElement("canvas");
  const gl = stage.getContext("webgl", {
    alpha: false,
    antialias: false,
    depth: false,
    stencil: false,
    powerPreference: "low-power",
  });
  if (!gl) return;

  const bars = new Map();
  const waiting = new Set(); // bars whose effect still has to position the edge this frame
  const made = {}; // the finished program of each kind
  const linking = new Map();
  let lost = false,
    parallel = null;

  // ---- shaders -----------------------------------------------------------------------
  // All five start to compile at load, so a druid who shifts or a new pet has its look at once.
  // Browsers that can do that in the background say when they are done.
  function setUp() {
    parallel = gl.getExtension("KHR_parallel_shader_compile");
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    for (const kind of KINDS) {
      const program = gl.createProgram();
      for (const [type, source] of [
        [gl.VERTEX_SHADER, "attribute vec2 a; void main(){ gl_Position = vec4(a, 0.0, 1.0); }"],
        [gl.FRAGMENT_SHADER, SHARED + LOOKS[kind].shader],
      ]) {
        const shader = gl.createShader(type);
        gl.shaderSource(shader, source);
        gl.compileShader(shader);
        gl.attachShader(program, shader);
      }
      gl.bindAttribLocation(program, 0, "a");
      gl.linkProgram(program);
      linking.set(kind, program);
    }
  }
  function collect() {
    for (const [kind, program] of linking) {
      if (parallel && !gl.getProgramParameter(program, parallel.COMPLETION_STATUS_KHR)) continue;
      linking.delete(kind);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
        if (!gl.isContextLost()) console.warn("Bar look unavailable", kind);
        continue;
      }
      const at = Object.fromEntries(UNIFORMS.map(name => [name, gl.getUniformLocation(program, name)]));
      wear(kind, { program, at });
    }
  }
  // Effects and labels take the colors of the look, or keep today's while there is none.
  function wear(kind, look) {
    made[kind] = look;
    document.documentElement.classList.toggle("look-" + kind, Boolean(look));
    window.barFx?.wear(kind, look && LOOKS[kind].match);
    for (const bar of bars.values()) if (bar.kind === kind) bar.dirty = true;
  }
  stage.addEventListener("webglcontextlost", event => {
    event.preventDefault();
    lost = true;
    waiting.clear();
    linking.clear();
    for (const kind of KINDS) wear(kind, null);
    for (const bar of bars.values()) bar.box.classList.remove("is-live"); // back to the plain bars
  });
  stage.addEventListener("webglcontextrestored", () => {
    lost = false;
    setUp();
    for (const bar of bars.values()) {
      bar.kind = null; // whatever changed meanwhile must not slide in now
      read(bar);
    }
  });

  // ---- what the page shows -----------------------------------------------------------
  // The CSS "ease" of the page, which moves the shield. The contents have to meet it on time.
  function ease(x) {
    let t = x;
    for (let i = 0; i < 6; i++) {
      const u = 1 - t;
      t -= (0.75 * u * t + t * t * t - x) / (0.75 * u * u + 2.25 * t * t);
    }
    const u = 1 - t;
    return 0.3 * u * u * t + 3 * u * t * t + t * t * t;
  }
  const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));

  // Stays the same for a pet whose row the page builds anew, so its pattern doesn't jump.
  function seedFor(box) {
    const home = box.querySelector("[id]") || box.closest("[id]"),
      row = box.closest(".pet-row");
    let seed = row?.parentNode ? 7 * [...row.parentNode.children].indexOf(row) + 1 : 0;
    for (const c of home?.id || "") seed = (seed * 31 + c.charCodeAt(0)) % 89;
    return seed;
  }

  function read(bar) {
    const list = bar.fill.classList,
      kind = KINDS.find(name => list.contains(name)) || null,
      dead = list.contains("hp-dead"),
      target = dead ? 0 : clamp((parseFloat(bar.fill.style.width) || 0) / 100),
      change = target - bar.target;
    bar.dead = dead ? 1 : 0;
    bar.shielded = parseFloat(bar.shield?.style.width) > 0;
    if (kind !== bar.kind) {
      // A new resource starts at its value, like a new bar.
      bar.kind = kind;
      bar.level = bar.last = bar.from = bar.target = bar.trail = target;
      bar.since = 1;
      bar.stir = bar.gain = 0;
    } else if (Math.abs(change) > 0.0005) {
      bar.from = bar.level;
      bar.target = target;
      bar.since = bar.began = 0;
      if (change < 0) {
        bar.stir = Math.min(1, Math.max(bar.stir, 0.35 - change * 2.2));
        bar.trail = Math.max(bar.trail, bar.level);
        bar.hold = 0.28;
      } else {
        bar.gain = Math.min(1, Math.max(bar.gain, 0.4 + change * 2));
        bar.stir = Math.max(bar.stir, 0.15 + change * 0.6);
      }
    }
    bar.dirty = true;
    wake();
  }

  // Where an effect of duel-bar-fx.js holds the end of the fill, or null.
  const held = bar => bar.box.classList.contains("bar-fx-moving");
  function effectEdge(bar) {
    if (!held(bar)) return null;
    const text = bar.box.style.getPropertyValue("--bar-fx-edge"),
      edge = parseFloat(text);
    return Number.isFinite(edge) ? clamp(text.includes("%") ? edge / 100 : edge / bar.cssWidth) : null;
  }

  // ---- one bar -----------------------------------------------------------------------
  function add(box) {
    const fill = box.querySelector(".bar-fill:not(.absorb)");
    if (!fill || bars.has(box)) return;
    // The second canvas shows the same picture over the shield while that slides behind the health.
    const [canvas, over] = ["bar-look", "bar-look over"].map(name => {
      const c = document.createElement("canvas");
      c.className = name;
      c.setAttribute("aria-hidden", "true");
      return c;
    });
    box.prepend(canvas, over);
    const bar = {
      box, fill, canvas, over,
      pen: canvas.getContext("2d"),
      overPen: over.getContext("2d"),
      shield: box.querySelector(".absorb"),
      card: box.closest(".card-inner"),
      seed: seedFor(box),
      time: 20 + clock,
      level: 0, target: 0, from: 0, last: 0, since: 1, began: 0,
      trail: 0, hold: 0, flow: 0, tilt: 0, swing: 0, speed: 0, stir: 0, gain: 0, dead: 0,
      seen: true, w: 0, h: 0, cssWidth: 1, layered: false,
    };
    bars.set(box, bar);
    const attributes = { attributes: true, attributeFilter: ["style", "class"] };
    values.observe(fill, attributes);
    if (bar.shield) values.observe(bar.shield, attributes);
    edges.observe(box, attributes);
    if (bar.card) cards.observe(bar.card, { attributes: true, attributeFilter: ["class"] });
    sight.observe(box);
    sizes.observe(box);
    measure(bar);
    read(bar);
    paint(bar); // A newly summoned pet needs its picture straight away.
  }
  function drop(bar) {
    waiting.delete(bar);
    bars.delete(bar.box);
    sight.unobserve(bar.box);
    sizes.unobserve(bar.box);
    bar.canvas.width = bar.over.width = 0; // iPhones are slow to give canvas memory back.
  }
  function measure(bar, paintingThisTick = false) {
    const w = bar.box.clientWidth,
      h = bar.box.clientHeight;
    if (!w || !h) return;
    // Keep the CSS size even if the pixel cap leaves the canvas size unchanged. Reading
    // clientWidth after an effect writes its edge would force layout on every frame.
    const resized = bar.cssWidth !== w;
    bar.cssWidth = w;
    if (resized && held(bar)) slide(bar, 0);
    // At least 40 pixels high, so the bar is crisp on an ordinary screen too.
    const s =
      Math.min(Math.max(window.devicePixelRatio || 1, 40 / h), Math.sqrt(110000 / (w * h)), 1500 / w) * quality;
    const cw = Math.round(w * s),
      ch = Math.round(h * s);
    if (cw === bar.w && ch === bar.h) {
      if (resized && !paintingThisTick && bar.level !== bar.painted) paint(bar);
      return;
    }
    bar.w = bar.canvas.width = bar.over.width = cw;
    bar.h = bar.canvas.height = bar.over.height = ch;
    if (!paintingThisTick) paint(bar); // A new size empties a canvas.
  }

  // ---- movement ----------------------------------------------------------------------
  // The end of the fill runs on the clock and not on frames, so it keeps up with the shield.
  function slide(bar, now) {
    const edge = effectEdge(bar);
    if (edge !== null) {
      bar.level = bar.from = edge;
      bar.since = Math.abs(edge - bar.target) < 0.0005 ? 1 : 0; // An effect that stops early slides on from here.
      bar.began = 0;
    } else if (bar.since < 1) {
      if (!bar.began) bar.began = now;
      bar.since = Math.min(1, (now - bar.began) / 300);
      // An effect stops a full bar at the sliver of shield, already painted as health lies under it.
      if (bar.shielded && bar.target === 1 && bar.from > 1 - 7 / bar.cssWidth) bar.since = 1;
      bar.level = bar.from + (bar.target - bar.from) * ease(bar.since);
    }
  }
  function step(bar, now, dt) {
    slide(bar, now);
    // The contents are a weight on a spring: they lean, swing back and settle behind the straight end.
    const moved = ((bar.level - bar.last) * bar.w) / Math.max(1, bar.h),
      speed = moved / Math.max(dt, 0.001),
      jolt = clamp(speed - bar.speed, -6, 6);
    bar.last = bar.level;
    bar.speed = speed;
    bar.flow += moved * 0.8;
    bar.swing += -jolt * 0.55 - (bar.tilt * 95 + bar.swing * 4.2) * dt;
    bar.tilt = clamp(bar.tilt + bar.swing * dt, -0.55, 0.55);
    bar.stir *= Math.exp(-dt * 2);
    bar.gain *= Math.exp(-dt * 1.7);
    // What a loss leaves behind lies under the effect that shows the loss, and fades once that is over.
    if (bar.shielded || bar.trail < bar.level) bar.trail = bar.level;
    else if (bar.box.classList.contains("bar-fx")) bar.hold = Math.max(bar.hold, 0.12);
    else if ((bar.hold -= dt) <= 0) bar.trail += (bar.level - bar.trail) * (1 - Math.exp(-dt * 3.2));
    bar.time += dt * (1 + 1.5 * bar.stir + 0.6 * bar.gain);
  }

  // The final shield can already be zero while a broken shield is still shrinking.
  // Follow the width the effect actually shows, even on frames where only the shield moves.
  function overlay(bar, fresh) {
    if (!bar.shield || !bar.box.classList.contains("is-live")) return;
    const needed = held(bar) && parseFloat(bar.box.style.getPropertyValue("--bar-fx-shield-width")) > 0;
    if (needed && (fresh || !bar.layered)) bar.overPen.drawImage(bar.canvas, 0, 0);
    if (needed !== bar.layered) {
      bar.layered = needed;
      bar.over.classList.toggle("cover-shield", needed);
    }
  }
  function paint(bar) {
    const look = !lost && bar.w && bar.pen && bar.overPen && made[bar.kind];
    if (bar.box.classList.contains("is-live") !== Boolean(look)) bar.box.classList.toggle("is-live");
    bar.dirty = false;
    bar.painted = bar.level;
    if (!look) return;
    if (stage.width < bar.w) stage.width = bar.w;
    if (stage.height < bar.h) stage.height = bar.h;
    const { program, at } = look;
    gl.useProgram(program);
    gl.viewport(0, 0, bar.w, bar.h);
    gl.uniform2f(at.uRes, bar.w, bar.h);
    gl.uniform1f(at.uLevel, bar.level);
    gl.uniform1f(at.uTime, bar.time);
    gl.uniform1f(at.uFlow, bar.flow);
    gl.uniform1f(at.uTilt, bar.tilt);
    gl.uniform1f(at.uStir, bar.stir);
    gl.uniform1f(at.uTrail, bar.trail);
    gl.uniform1f(at.uGain, bar.gain);
    gl.uniform1f(at.uDead, bar.dead);
    gl.uniform1f(at.uSeed, bar.seed);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    bar.pen.drawImage(stage, 0, stage.height - bar.h, bar.w, bar.h, 0, 0, bar.w, bar.h);
    overlay(bar, true);
  }
  function present(bar, due) {
    if (due || bar.level !== bar.painted) paint(bar);
    else overlay(bar, false);
  }

  // ---- the clock ---------------------------------------------------------------------
  let clock = 0,
    last = 0,
    tickAt = -1,
    effectsAt = -1,
    frame = 0,
    quality = 1,
    slow = 0;
  // Bars out of sight rest: scrolled away, in a closed panel or on the back of a turned card.
  // A hidden page gets no frames at all.
  const shown = bar =>
    bar.seen && !(bar.card?.classList.contains("flipped") && !bar.card.classList.contains("is-animating"));
  function tick(now) {
    frame = 0;
    if (lost) return;
    tickAt = now;
    waiting.clear();
    if (linking.size) collect();
    const gap = now - last,
      due = gap >= 30, // About 30 frames a second is plenty for the contents ...
      dt = Math.min(0.05, gap / 1000);
    if (due) {
      last = now;
      clock += dt;
      // A device that can't keep up gets fewer pixels, not a slower duel.
      slow = gap > 60 && gap < 250 ? slow + 1 : Math.max(0, slow - 1);
      if (slow > 20 && quality > 0.5) {
        quality *= 0.75;
        slow = 0;
        for (const bar of bars.values()) measure(bar, shown(bar));
      }
    }
    let moving = linking.size > 0;
    const effectsNext = effectsAt !== now && window.barFx?.pending && window.barLooks?.afterEffects === afterEffects;
    for (const bar of bars.values()) {
      if (!bar.box.isConnected) {
        drop(bar);
        continue;
      }
      if (!shown(bar)) continue;
      if (due) step(bar, now, dt);
      else slide(bar, now); // ... but the end of the fill moves on every one.
      if (due) bar.dirty = true;
      if (effectsNext && held(bar)) waiting.add(bar);
      else present(bar, bar.dirty);
      moving ||= Boolean(made[bar.kind]);
    }
    if (moving) wake();
  }
  function wake() {
    if (!frame && !lost) frame = requestAnimationFrame(tick);
  }

  // The two animation callbacks share a timestamp but can run in either order. Keep the
  // spring step on its original clock and paint only once, with this frame's final edge.
  function afterEffects(now) {
    effectsAt = now;
    if (lost) return;
    if (tickAt !== now && frame) {
      edges.takeRecords(); // tick will read these edges itself, before the browser paints
      return;
    }
    for (const bar of waiting) {
      if (!bar.box.isConnected || !shown(bar)) continue;
      if (held(bar)) slide(bar, 0);
      present(bar, bar.dirty);
    }
    waiting.clear();
  }

  // ---- watching the page -------------------------------------------------------------
  const values = new MutationObserver(changes => {
    for (const box of new Set(changes.map(change => change.target.parentNode))) if (bars.has(box)) read(bars.get(box));
  });
  // The first picture of an effect and interruptions can also happen outside either tick.
  const edges = new MutationObserver(changes => {
    for (const box of new Set(changes.map(change => change.target))) {
      const bar = bars.get(box);
      if (!bar || !shown(bar)) continue;
      if (held(bar)) {
        slide(bar, 0);
        present(bar, false);
      } else if (waiting.delete(bar)) present(bar, bar.dirty);
    }
    wake();
  });
  const cards = new MutationObserver(wake);
  const sight = new IntersectionObserver(
    entries => {
      for (const { target, isIntersecting } of entries) {
        const bar = bars.get(target);
        if (bar) bar.seen = isIntersecting;
      }
      wake();
    },
    { rootMargin: "80px" },
  );
  const sizes = new ResizeObserver(entries => {
    for (const { target } of entries) if (bars.has(target)) measure(bars.get(target));
    wake();
  });

  function dress(root = document) {
    // Without a context no tick runs to drop the bars that the page has removed.
    for (const bar of bars.values()) if (!bar.box.isConnected) drop(bar);
    for (const box of root.querySelectorAll(".bar-container")) add(box);
  }
  setUp();
  // The tests lose and restore the context through gl.
  window.barLooks = { dress, afterEffects, kinds: KINDS, has: kind => Boolean(made[kind]), gl };
  dress();
})();
