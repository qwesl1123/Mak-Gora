// Bar effects for mana, rage, energy and runic power: one for spending, one for gaining. They play almost every turn, often
// right under a bigger effect on the HP bar, so they stay inside the frame and shake nothing.
// duel-bar-fx.js explains what an effect is and holds the tools they draw with.
(() => {
  const { add, kit } = window.barFx;
  const { ease, inside, mix, out, seg, slab, tone, worn } = kit;

  // Each bar's own light: hot is where it just moved, dry is what is left of it a moment later. Three colors
  // each, top to bottom. These are for the plain bars. A look brings its own.
  const POWER = {
    mana: { light: "206,232,255", hot: ["#d3e9ff", "#8cc2fa", "#5590dc"], dry: ["#2b5fae", "#123a7c", "#081f4a"] },
    rage: { light: "255,206,184", hot: ["#ffd2bd", "#f58f72", "#c25a44"], dry: ["#7c2018", "#4c100d", "#2a0606"] },
    energy: { light: "255,248,190", hot: ["#fff7b8", "#e2d260", "#a5962c"], dry: ["#6f6518", "#46400d", "#262205"] },
    runic: { light: "196,244,255", hot: ["#c9f5ff", "#7be0f7", "#3bacc9"], dry: ["#1c6478", "#0d404f", "#062530"] },
  };
  const power = e => worn[e.res] || POWER[e.res] || POWER.mana;
  const paint = (from, to, k) => [0, 0.55, 1].map((at, i) => [at, tone(from[i], to[i], k)]);
  // A soft slanted light with no edges, only seen between two points of the bar.
  function sheen(c, e, x, wide, a, from, to) {
    if (a <= 0.01 || to - from < 1) return;
    const lean = (6 * e.u) / e.h,
      reach = wide / (1 + lean * lean),
      light = power(e).light,
      y = e.h / 2;
    const g = c.createLinearGradient(x - reach, y - reach * lean, x + reach, y + reach * lean);
    for (const [at, k] of [
      [0, 0],
      [0.25, 0.16],
      [0.5, 1],
      [0.75, 0.16],
      [1, 0],
    ])
      g.addColorStop(at, `rgba(${light},${k})`);
    e.a(c, a);
    c.fillStyle = g;
    c.fillRect(from, 0, to - from, e.h);
  }

  // Ebb. The bar draws back in one smooth pull. What was spent glows for a moment and drains after
  // it.
  add("spend", {
    secs: 0.62,
    edge(t, e) {
      // down in one glide, a breath too far, and back to rest
      const give = Math.min(4.5 * e.u, e.x1 * 0.3, e.cw * 0.5),
        q = seg(t, 0.06, 0.54);
      return mix(e.x0, e.x1, out(seg(t, 0, 0.2))) - give * Math.pow(Math.sin(Math.PI * Math.pow(q, 0.7)), 2);
    },
    draw(c, t, e) {
      inside(c, e);
      const P = power(e),
        left = this.edge(t, e),
        right = mix(e.x0, e.x1, ease(seg(t, 0.1, 0.5))),
        dry = ease(seg(t, 0.02, 0.34));
      if (right > left) {
        slab(c, e, left, right, paint(P.hot, P.dry, dry));
        const lip = Math.min(1.2 * e.u, right - left);
        e.a(c, 0.7 * (1 - ease(seg(t, 0.2, 0.48))));
        c.fillStyle = tone(P.hot[0], P.hot[2], dry);
        c.fillRect(right - lip, 0, lip, e.h); // the last of it, draining
      }
      const q = seg(t, 0.04, 0.56),
        at = left * (1 - out(q));
      sheen(c, e, at, 17 * e.u, 0.62 * (0.45 + 0.55 * e.pow) * (1 - ease(q)) * seg(t, 0, 0.06), 0, left);
    },
  });

  // Flow. A soft light runs up the bar and carries the end with it. What came in is bright, then
  // settles.
  add("gain", {
    secs: 0.56,
    glide(t) {
      return ease(Math.pow(seg(t, 0, 0.3), 0.8));
    },
    edge(t, e) {
      return e.still ? e.x1 : mix(e.x0, e.x1, this.glide(t));
    },
    draw(c, t, e) {
      inside(c, e);
      const right = this.edge(t, e);
      if (e.still)
        return sheen(
          c,
          e,
          mix(e.x0, e.x1, out(seg(t, 0, 0.5))),
          17 * e.u,
          0.5 * (1 - ease(seg(t, 0.2, 0.52))) * seg(t, 0, 0.08),
          0,
          e.x1,
        ); // nothing came in: a passing light and no more
      if (right > e.x0 + 0.3) {
        // the new part is brightest where it arrives and has no edge where it began
        const g = c.createLinearGradient(e.x0, 0, right, 0),
          light = power(e).light;
        g.addColorStop(0, `rgba(${light},0)`);
        g.addColorStop(0.5, `rgba(${light},.3)`);
        g.addColorStop(1, `rgba(${light},.85)`);
        e.a(c, 0.8 * seg(t, 0, 0.08) * (1 - ease(seg(t, 0.17, 0.47))));
        c.fillStyle = g;
        c.fillRect(e.x0, 0, right - e.x0, e.h);
      }
      const at = mix(Math.max(0, e.x0 - 70 * e.u), e.x1, this.glide(t));
      sheen(
        c,
        e,
        at,
        17 * e.u,
        0.62 * (0.45 + 0.55 * e.pow) * (1 - ease(seg(t, 0.22, 0.48))) * seg(t, 0, 0.1),
        0,
        right,
      );
    },
  });
})();
