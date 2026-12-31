// Bar effects for critical heals: one per class, one for items, Lay on Hands and Healthstone.
// duel-bar-fx.js explains what an effect is and holds the tools they draw with.
(() => {
  const { add, kit } = window.barFx;
  const {
    artwork,
    back,
    behind,
    blade,
    blend,
    bloomed,
    both,
    cell,
    clamp,
    cool,
    core,
    dist,
    ease,
    field,
    FUME,
    gleam,
    gloss,
    glow,
    hash,
    inn,
    inside,
    melt,
    kick,
    layered,
    lit,
    LOW,
    mix,
    noise,
    out,
    over,
    place,
    poly,
    ramp,
    rgba,
    ridge,
    rim,
    ROT,
    rot,
    seam,
    seg,
    settle,
    shine,
    soft,
    spark,
    TAU,
    tone,
    TOP,
    veil,
    WARM,
  } = kit;

  const FIRE = ramp([
    [0, "#3a0600", 0],
    [0.14, "#a01e04", 0.7],
    [0.34, "#f05a0a", 1],
    [0.56, "#ffa422", 1],
    [0.78, "#ffe070", 1],
    [1, "#fffdf0", 1],
  ]);
  const wave = (c, e, x, y, r, tall, a, thick, paint, S) => {
    // a front of light: ragged, soft behind, sharp in front. x, y, r in units
    if (a <= 0.01) return;
    const u = e.u,
      l = Math.max(-37, x - r - 8),
      rr = Math.min(e.w / u + 37, x + r + 8),
      t0 = Math.max(TOP, y - r * tall - 8),
      b = Math.min(LOW, y + r * tall + 8);
    field(
      c,
      e,
      [l * u, t0 * u, rr * u, b * u],
      (px, py) => {
        const dx = px - x,
          dy = (py - y) / tall,
          d = dist(dx, dy),
          off = (d - r) / thick;
        if (off > 1.2 || off < -6) return 0;
        const n = noise(Math.atan2(dy, dx) * 40.74 * 2 + S, d * 1.6 - e.now * 60);
        return paint((off > 0 ? 1 - off / 1.2 : Math.exp(off * 0.75)) * (0.35 + 0.85 * n) * a);
      },
      { bloom: 0.5, px: 13000, feather: 3 },
    );
  };
  const FEL = ramp([
    [0, "#160a34"],
    [0.2, "#2c1c66"],
    [0.42, "#3a8f1a"],
    [0.64, "#94ee2a"],
    [0.84, "#e8ffa0"],
    [1, "#ffffff"],
  ]);
  const FELFIRE = ramp([
    [0, "#1c0c48", 0],
    [0.14, "#3a2294", 0.65],
    [0.34, "#3f9c18", 1],
    [0.58, "#9bf22c", 1],
    [0.8, "#e6ff9c", 1],
    [1, "#ffffff", 1],
  ]);
  const swell = s => (s < 0 ? 0 : (s / 0.06) * Math.exp(1 - s / 0.06));
  const last = (def, t) => 1 - seg(t, def.secs - 0.24, def.secs - 0.02);
  const LEAF = ramp([
    [0, "#0e2408", 0],
    [0.18, "#2f6a18", 0.7],
    [0.4, "#8fcf4a", 1],
    [0.64, "#e2ff9c", 1],
    [0.84, "#fbffe6", 1],
    [1, "#ffffff", 1],
  ]);
  // A small picture painted one row at a time.
  function* bake(w, h, shade) {
    const cv = document.createElement("canvas");
    cv.width = w;
    cv.height = h;
    const g = cv.getContext("2d"),
      image = g.createImageData(w, h),
      data = new Int32Array(image.data.buffer);
    for (let y = 0, i = 0; y < h; y++) {
      for (let x = 0; x < w; x++) data[i++] = shade(x, y);
      yield;
    }
    g.putImageData(image, 0, 0);
    return cv;
  }
  // A strip of picture laid along a line of points.
  const ribbon = (c, e, strip, pts, wide) => {
    const u = e.u,
      n = pts.length - 1,
      sw = strip.width / n;
    for (let i = 0; i < n; i++) {
      const [ax, ay] = pts[i],
        [bx, by] = pts[i + 1],
        L = dist(bx - ax, by - ay),
        more = Math.min(sw * 1.25, strip.width - i * sw);
      c.save();
      c.translate(ax * u, ay * u);
      c.rotate(Math.atan2(by - ay, bx - ax));
      c.drawImage(strip, i * sw, 0, more, strip.height, 0, (-wide / 2) * u, (L * u * more) / sw, wide * u);
      c.restore();
    }
  };
  const bezier = (a, b, c1, d, n = 22) =>
    Array.from({ length: n + 1 }, (_, i) => {
      const t = i / n,
        s = 1 - t;
      return [0, 1].map(k => s * s * s * a[k] + 3 * s * s * t * b[k] + 3 * s * t * t * c1[k] + t * t * t * d[k]);
    });
  // A stone with real faces: each pixel finds the nearest plane of a cut gem that turns in space.
  const cutGem = (tall, wide) => {
    const list = [];
    for (let i = 0; i < 6; i++) {
      const a = (i * TAU) / 6;
      list.push([Math.cos(a), 0, Math.sin(a), wide]);
    }
    for (let i = 0; i < 6; i++) {
      const a = ((i + 0.5) * TAU) / 6;
      for (const s of [-1, 1]) {
        const n = Math.hypot(1, 0.72);
        list.push([Math.cos(a) / n, (s * 0.72) / n, Math.sin(a) / n, (wide * 0.98 + 0.72 * tall * 0.52) / n]);
      }
    }
    for (let i = 0; i < 6; i++) {
      const a = (i * TAU) / 6;
      for (const s of [-1, 1]) {
        const n = Math.hypot(1, 1.5);
        list.push([Math.cos(a) / n, (s * 1.5) / n, Math.sin(a) / n, (wide * 0.3 + 1.5 * tall * 0.9) / n]);
      }
    }
    list.push([0, 1, 0, tall], [0, -1, 0, tall]);
    return list;
  };
  const turnGem = (gem, spin, lean) => {
    const cy = Math.cos(spin),
      sy = Math.sin(spin),
      cx = Math.cos(lean),
      sx = Math.sin(lean);
    return gem.map(([x, y, z, d]) => {
      const x1 = x * cy + z * sy,
        z1 = -x * sy + z * cy,
        y1 = y * cx - z1 * sx,
        z2 = y * sx + z1 * cx;
      // Every pixel on this face sees the same normal and light.
      return {
        x: x1, y: y1, z: z2, d,
        light: x1 * -0.42 + y1 * -0.62 + z2 * 0.62,
        flash: Math.pow(clamp(x1 * -0.3 + y1 * -0.5 + z2 * 0.81), 24),
      };
    });
  };
  const gemAt = (gem, x, y, hit) => {
    let front = 1e9,
      second = Infinity,
      back1 = -1e9,
      face = null,
      far = null;
    for (const p of gem) {
      const r = p.d - p.x * x - p.y * y;
      if (p.z > 0.001) {
        const z = r / p.z;
        if (z < front) {
          second = front;
          front = z;
          face = p;
        } else if (z < second) second = z;
      } else if (p.z < -0.001) {
        const z = r / p.z;
        if (z > back1) {
          back1 = z;
          far = p;
        }
      } else if (r < 0) return false;
      if (front <= back1) return false; // Remaining faces can only narrow the interval.
    }
    hit.face = face;
    hit.far = far;
    hit.deep = front - back1;
    hit.near = second - front; // distance to the next face, for the bright edge
    return true;
  };

  // Heart of War. An iron-strapped heart as tall as the frame beats once, so hard that it bursts
  // its straps.
  add("warheart", {
    secs: 1.55,
    room: [0.08, 0.38],
    beat: 0.32,
    edge(t, e) {
      return t < 0.63 ? e.x0 : e.x1;
    },
    // One beat: the heart, the bar, the number and the health all go up once and settle, with no bounce that
    // could read as a second heal.
    pump(t) {
      const v = t - this.beat + 0.05;
      return v > 0 ? Math.exp(-9 * v) * Math.min(1, v * 22) : 0;
    },
    push(v) {
      return v <= 0 ? 0 : v >= Math.PI / 18 ? 1 : 1 - Math.exp(-8 * v) * Math.cos(v * 9);
    },
    move(t) {
      const v = t - this.beat;
      if (v < 0) return {};
      const k = Math.exp(-6.5 * v) * Math.min(1, v * 26);
      return { y: -4 * k * Math.cos(Math.min(Math.PI / 2, v * 9)), size: 1 + 0.075 * k, number: 1 + 0.42 * k };
    },
    draw(c, t, e) {
      const { u, x0, x1, W, span, mid, S } = place(e),
        X = clamp(mid, 20, W - 20),
        Y = 8,
        k = this.pump(t),
        snap = t - this.beat,
        show = out(seg(t, 0, 0.2)),
        gone = ease(seg(snap, 0.38, 1.03)),
        size = 21.5 * show * (1 + 0.15 * k + 0.1 * ease(seg(snap, -0.02, 0.08)) + 0.16 * gone);
      const FLESH = (this.flesh ||= ramp([
          [0, "#1a0103"],
          [0.3, "#6d060c"],
          [0.6, "#c4141b"],
          [0.82, "#ff5a4c"],
          [1, "#ffd9c8"],
        ])),
        STEEL = (this.steel ||= ramp([
          [0, "#0f1115"],
          [0.35, "#474d57"],
          [0.65, "#9aa2ae"],
          [0.88, "#e6ebf2"],
          [1, "#ffffff"],
        ])),
        WET = (this.wet ||= ramp([
          [0, "#5a020a"],
          [0.35, "#c80d1e"],
          [0.65, "#ff3c4a"],
          [0.85, "#ff9f8c"],
          [1, "#fff2ea"],
        ]));
      glow(c, e, X * u, Y * u, 62 * u, 44 * u, "#ff5a26", (0.16 + 0.6 * k) * show * (1 - gone));
      c.save();
      inside(c, e);
      const front = mix(x0, x1, this.push(snap)),
        slosh = snap < 0 ? 0 : Math.min(5, span * 0.16) * Math.exp(-6 * snap),
        fresh = 1 - ease(seg(snap, 0.32, 0.93)),
        run = snap + 0.03;
      field(
        c,
        e,
        [0, 0, Math.min(W, x1 + 1) * u, e.h],
        (x, y) => {
          const p =
            run > 0 && run < 0.5 ? Math.exp(-Math.pow((Math.abs(x - X) - run * 420) / 12, 2)) * (1 - run * 1.7) : 0;
          const n = soft(x * 3 - t * 44 + S, y * 4.4),
            gx = soft(x * 3 - t * 44 + S + 5, y * 4.4) - soft(x * 3 - t * 44 + S - 5, y * 4.4),
            gy = soft(x * 3 - t * 44 + S, y * 4.4 + 5) - soft(x * 3 - t * 44 + S, y * 4.4 - 5);
          if (x < x0 - 0.8)
            return p < 0.02 ? 0 : veil(gloss(WET, 0.85 + n * 0.3, gx * 2, gy * 2 - (y - 9) * 0.12, 1), p * 0.9);
          const lip = Math.min(
              x1,
              front +
                slosh * (Math.sin(y * 0.5 + t * 24) * 0.5 + soft(y * 5, t * 30 + S) - 0.5) -
                Math.pow((y - 9) / 9, 2) * (1.4 + slosh * 0.5) * fresh,
            ),
            d = lip - x;
          if (d <= 0) return 0;
          const edge = d < 4 ? 1 - d / 4 : 0,
            hot = Math.exp(-Math.abs(x - X) / 26) * (0.3 + k) * fresh;
          return veil(
            settle(
              e,
              shine(
                gloss(
                  WET,
                  0.5 + n * 0.55 + p * 0.7 + k * 0.22,
                  gx * 2.2 * fresh + edge * edge * 1.9,
                  gy * 2.2 * fresh - (y - 9) * 0.11 * fresh,
                  1,
                ),
                rgba(255, 150, 60),
                hot * 0.7,
              ),
              x,
              y,
              0,
            ),
            fresh * melt(e, x, 1 - fresh) * Math.min(1, d * 1.6 + 1 - fresh),
          ); // cools straight to red, with no last glow
        },
        { bloom: 0.5 * fresh, px: 18000, key: 90, spread: 5 },
      );
      c.restore();
      if (gone < 1)
        field(
          c,
          e,
          [Math.max(-37, X - 36) * u, TOP * u, Math.min(W + 37, X + 36) * u, 46 * u],
          (x, y) => {
            const px = (x - X) / size,
              py = -(y - Y) / size + 0.12,
              a = px * px + py * py * 1.02 - 1,
              f = a * a * a - px * px * py * py * py; // the heart: below zero inside
            let col = 0,
              inA = 0;
            for (const [vx, vw, vt, lean] of [
              [-0.2, 0.2, 1.72, -0.16],
              [0.24, 0.16, 1.6, 0.24],
            ]) {
              // two arteries, cut short at the top
              const vv = (py - 0.55) / (vt - 0.55);
              if (vv < 0 || vv > 1) continue;
              const cxv = vx + lean * vv * vv,
                g = (px - cxv) / (vw * (1 + 0.22 * vv + 0.3 * k * Math.sin(vv * 3))),
                ag = Math.abs(g);
              if (ag < 1) {
                const lip = vv > 0.9 ? 0.35 : 0;
                col = gloss(FLESH, 0.3 + 0.5 * (1 - ag) - lip, g * 1.8, 0, 1);
                inA = 1;
                if (vv > 0.93 && ag < 0.68) col = rgba(40, 2, 6);
              }
            }
            if (f < 0.02) {
              const gx = 6 * px * a * a - 2 * px * py * py * py,
                gy = -(6.12 * py * a * a - 3 * px * px * py * py),
                g = Math.sqrt(gx * gx + gy * gy) + 0.001,
                depth = clamp(-f * 1.5),
                rimN = Math.pow(1 - Math.min(1, Math.sqrt(depth) * 1.12), 1.4),
                fib = noise(px * 26 + py * 34 + 9 * soft(px * 30, py * 30 + S), (px - py) * 15 + S),
                fx = noise(px * 26 + py * 34 + 9 * soft(px * 30, py * 30 + S) + 6, (px - py) * 15 + S) - fib;
              const vein = ridge(soft(px * 24 + 8 * soft(py * 40, S), py * 24 + S), 16),
                heat = clamp(0.35 + k * 1.3 + (snap > 0 ? Math.exp(-2 * snap) * 0.8 : 0));
              let body = gloss(
                FLESH,
                0.34 + fib * 0.42 + k * 0.24,
                (gx / g) * rimN * 2.1 + fx * 1.5,
                (gy / g) * rimN * 2.1,
                1,
              );
              body = shine(body, FIRE(0.4 + heat * 0.45), vein * heat);
              const strap = Math.min(Math.abs(px * 0.8 + py * 0.6 - 0.06), Math.abs(px * 0.8 - py * 0.6 + 0.1)),
                broke = snap > 0 ? snap * 9 : 0,
                w = 0.125; // two iron straps, riveted
              if (strap < w + 0.035 && broke < 1) {
                const v = strap / w,
                  along = Math.abs(px * 0.8 + py * 0.6 - 0.06) < w + 0.035 ? px * 0.6 - py * 0.8 : px * 0.6 + py * 0.8,
                  rivet = Math.abs(((along * 3.4 + 40) % 1) - 0.5) * 1.6;
                let iron =
                  v > 1
                    ? rgba(14, 4, 5)
                    : STEEL(
                        clamp(
                          0.36 +
                            (0.5 - v) * 0.5 +
                            (noise(px * 90, py * 90) - 0.5) * 0.32 +
                            py * 0.18 -
                            (Math.abs(v - 0.8) < 0.12 ? 0.2 : 0),
                        ),
                      );
                if (v < 0.52 && rivet < 0.2) iron = STEEL(rivet < 0.12 ? 0.95 : 0.12);
                body = blend(body, shine(iron, rgba(255, 120, 40), heat * 0.4), 1 - broke);
              }
              const cut = clamp((0.02 - f) * 26);
              col = inA ? blend(col, body, cut) : veil(body, cut);
            }
            if (!col) return 0;
            const ash = gone > 0 ? clamp((noise(x * 4 + S, y * 4 + t * 30) + 0.05 - gone * 1.15) * 7) : 1;
            return ash < 1 ? veil(shine(col, FIRE(0.7), clamp(1 - ash) * 1.2), ash) : col;
          },
          { bloom: 0.3 + 0.5 * k, px: 30000, key: 120, spread: 6 },
        );
      if (snap > 0 && snap < 0.9)
        for (let i = 0; i < 15; i++) {
          // the straps in pieces
          const a = e.r(i + 20) * TAU,
            sp = 46 + 90 * e.r(i + 40),
            x = X + Math.cos(a) * (13 + sp * snap),
            y = Y + Math.sin(a) * (11 + sp * 0.8 * snap) + 120 * snap * snap,
            z = 1.6 + 2.6 * e.r(i + 60);
          c.save();
          c.translate(x * u, y * u);
          c.rotate(a + snap * 14 * (e.r(i + 80) - 0.5));
          c.scale(u, u);
          e.a(c, 1 - seg(snap, 0.4, 0.9));
          c.fillStyle = "#20242b";
          c.fillRect(-z - 0.4, -1.5, z * 2 + 0.8, 3);
          c.fillStyle = tone("#8f98a5", "#ffb070", Math.exp(-3 * snap));
          c.fillRect(-z, -1.1, z * 2, 2.2);
          c.fillStyle = "#e9eef5";
          c.fillRect(-z, -1.1, z * 2, 0.5);
          c.restore();
        }
      const f = seg(snap, 0, 0.4);
      if (snap > 0 && f < 1) wave(c, e, X, Y, mix(18, 80, out(f)), 0.66, (1 - f) * 1.02, 2.6, FIRE, S);
      if (snap > 0) {
        glow(c, e, X * u, Y * u, 70 * u, 40 * u, "#ffb060", 0.8 * (1 - seg(snap, 0, 0.26)));
        for (let i = 0; i < 24; i++) {
          const born = 0.03 + 0.56 * e.r(i + 120),
            v = seg(snap, born, born + 0.6);
          if (v <= 0 || v >= 1) continue;
          e.a(c, (1 - v) * 0.95);
          c.fillStyle = v < 0.4 ? "#ffe2a0" : "#ff7a2a";
          c.beginPath();
          c.arc(
            (X + (e.r(i + 140) - 0.5) * 44 + Math.sin(v * 7 + i) * 3) * u,
            (Y - 4 - 38 * v * e.r(i + 160)) * u,
            (0.4 + 0.7 * e.r(i + 180)) * u,
            0,
            7,
          );
          c.fill();
        }
        rim(c, e, "#ff9a5a", 1 - ease(seg(snap, 0, 0.9)), 2 * u);
        rim(c, e, "#ffe2c0", 1 - seg(snap, 0, 0.45), 1.7 * u, 12 * u * out(seg(snap, 0, 0.45)) + 0.01);
      }
    },
  });

  // Frozen Refuge. Ice closes over the whole bar and nothing can reach it. When it shatters, the
  // wound is healed.
  add("refuge", {
    secs: 1.5,
    room: [0.2, 0.54],
    burst: 0.4,
    edge(t, e) {
      return t < 0.53 ? e.x0 : e.x1;
    },
    push(v) {
      return v <= 0 ? 0 : v >= Math.PI / 18 ? 1 : 1 - Math.exp(-8 * v) * Math.cos(v * 9);
    },
    // one tick: the ice shuts without a knock and a moment late, so a heal just before this one is seen to
    // land; the shattering heals
    move(t) {
      return kick(t, this.burst, 0.07, 0.4, 3.6);
    },
    warmFor: "mage",
    artKey: (W, u) => Math.max(2, Math.round(2 * u * 10) / 10),
    *buildArt(k) {
      // eight crystals, painted once at this size and then only moved
      const w = 26,
        h = 44,
        cv = document.createElement("canvas");
      cv.width = w * 8 * k;
      cv.height = h * k;
      const g = cv.getContext("2d"),
        image = g.createImageData(cv.width, cv.height),
        data = new Int32Array(image.data.buffer),
        ICE = ramp([
          [0, "#08355e"],
          [0.28, "#1b7bb4"],
          [0.52, "#54c4ec"],
          [0.76, "#b6eeff"],
          [1, "#ffffff"],
        ]);
      for (let j = 0, i = 0; j < cv.height; j++) {
        for (let p = 0; p < cv.width; p++, i++) {
          const id = (p / (w * k)) | 0,
            x = (p + 0.5) / k - id * w - w / 2,
            y = h - (j + 0.5) / k,
            r = n => hash(id * 13 + n),
            half = 5.4 + 4.4 * r(1),
            tall = 26 + 15 * r(2),
            tip = 7 + 6 * r(3),
            ridge1 = (r(4) - 0.5) * half * 0.8,
            hw = half * (0.82 + 0.18 * Math.min(1, y / 14)),
            limit = y > tall - tip ? 1 - (y - tall + tip) / tip : 1,
            peak = ridge1 * (1 - limit),
            l = -hw * limit + peak,
            rr = hw * limit + peak;
          if (y > tall || x < l || x > rr) continue;
          const a = mix(l, rr, 0.27 + 0.1 * r(5)),
            b = mix(l, rr, 0.68 + 0.1 * r(6)),
            face = x < a ? 0 : x < b ? 1 : 2,
            shoulder = y > tall - tip,
            cloud = noise(x * 4 + id * 31, y * 2.2 + id * 17),
            streak = ridge(noise(x * 7 + id * 50, y * 1.1), 5),
            flaw = clamp(1 - seam(x * 3 + id * 40, y * 2.4 + 20) * 8);
          let v =
            [0.72, 0.5, 0.24][face] +
            (shoulder ? [0.2, 0.16, 0.1][face] : 0) +
            (cloud - 0.5) * 0.34 +
            streak * 0.14 -
            (1 - y / tall) * 0.12;
          let col = shine(ICE(v), rgba(255, 255, 255), flaw * 0.3);
          const edge = Math.min(Math.abs(x - a), Math.abs(x - b), Math.abs(y - tall + tip) * 0.7),
            side = Math.min(x - l, rr - x);
          col = shine(col, rgba(255, 255, 255), clamp(1 - edge * 2.2) * 0.6 + clamp(1 - side * 1.6) * 0.75);
          data[i] = veil(col, Math.min(1, side * 2.4) * clamp(y / 9) * (0.8 + 0.2 * cloud));
        }
        yield;
      }
      g.putImageData(image, 0, 0);
      return { cv, w, h, k };
    },
    draw(c, t, e) {
      const { u, x0, x1, W, span, mid, S } = place(e),
        art = artwork(this, W, u),
        k = art.k,
        s = t - this.burst,
        n = clamp(Math.round(W / 11), 8, 26),
        chill = ease(seg(t, 0.06, 0.22)),
        hum = 0.5 + 0.5 * Math.sin(t * 11);
      const crystals = (e.memo.crystals ||= Array.from({ length: n * 2 }, (_, i) => {
        const up = i % 2 ? 1 : -1,
          p = ((i >> 1) + 0.5 + (e.r(i + 20) - 0.5) * 0.7) / n,
          x = mix(-5, W + 5, p),
          out1 = (p - 0.5) * 2;
        return {
          x,
          up,
          id: Math.floor(e.r(i + 40) * 8),
          lean: out1 * 0.5 + (e.r(i + 60) - 0.5) * 0.5,
          size: (0.5 + 0.38 * e.r(i + 80)) * (up < 0 ? 1 : 0.8),
          at: 0.06 + 0.1 * Math.abs(p - clamp(mid / W)) + 0.03 * e.r(i + 100),
          k: i,
        };
      }));
      const warm = s < 0 ? seg(t, 0.2, this.burst) : 1;
      if (chill > 0 && s < 0.3)
        glow(c, e, mid * u, 9 * u, (span / 2 + 60) * u, 40 * u, "#7fdcff", 0.4 * chill * (1 - seg(s, 0, 0.3)));
      for (const near of [0, 1]) {
        c.save();
        if (!near) behind(c, e);
        for (const q of crystals) {
          if ((q.k % 3 === 0 ? 1 : 0) !== near) continue;
          const grown = back(seg(t, q.at, q.at + 0.11));
          if (grown <= 0) continue;
          let x = q.x,
            y = q.up < 0 ? 1.5 : 16.5,
            a = 1,
            turn = q.lean * -q.up,
            z = q.size * (near ? 0.52 : 1) * grown;
          if (s > 0) {
            const away = 30 + 70 * e.r(q.k + 120);
            x += Math.sin(q.lean) * away * 1.5 * s + (e.r(q.k + 140) - 0.5) * 50 * s;
            y += q.up * away * s * 0.9 + 150 * s * s;
            turn += (e.r(q.k + 160) - 0.5) * 7 * s;
            a = 1 - seg(s, 0.12, 0.6);
            z *= 1 - 0.3 * seg(s, 0, 0.6);
          }
          if (a <= 0) continue;
          c.save();
          c.translate(x * u, y * u);
          c.rotate(turn);
          c.scale(u * z, u * z * (q.up < 0 ? 1 : -1));
          e.a(c, a);
          c.drawImage(art.cv, q.id * art.w * k, 0, art.w * k, art.h * k, -art.w / 2, -art.h + 4, art.w, art.h);
          if (warm > 0 && s < 0.1) {
            c.globalCompositeOperation = "lighter";
            e.a(c, a * (0.12 + 0.22 * hum) * warm * Math.exp(-Math.abs(q.x - mid) / (span * 0.5 + 14)));
            c.drawImage(art.cv, q.id * art.w * k, 0, art.w * k, art.h * k, -art.w / 2, -art.h + 4, art.w, art.h);
          }
          c.restore();
        }
        c.restore();
      }
      c.save();
      inside(c, e);
      const heal = this.push(s + 0.02),
        reach = heal * (span / 2 + 9),
        thaw = s > 0 ? ease(seg(s, 0, 0.75)) : 0,
        ICE = (this.pane ||= ramp([
          [0, "#062a4c"],
          [0.35, "#16699c"],
          [0.6, "#4fc0ea"],
          [0.82, "#bff1ff"],
          [1, "#ffffff"],
        ]));
      field(
        c,
        e,
        [0, 0, e.w, e.h],
        (x, y) => {
          const px = x * 3.4 + y * 1.4,
            py = y * 3.8 - x * 0.8 + S,
            plate = hash(cell(px, py) * 3.1),
            crack = clamp(1 - seam(px, py) * 8),
            cloud = noise(x * 2.6 + S, y * 3),
            come = clamp((chill * 1.6 - (Math.abs(x - mid) / W) * 0.9 + (cloud - 0.5) * 0.5) * 3);
          let col = 0;
          const bend = (plate - 0.5) * 7,
            d = reach - Math.abs(x + bend - mid) + (soft(y * 4, t * 20) - 0.5) * 4;
          const healed = x >= x0 - 0.8 && x < x1 && d > 0;
          if (healed) {
            const k1 = ease(seg(s, 0.1 + (0.3 * Math.abs(x - mid)) / span, 0.55 + (0.4 * Math.abs(x - mid)) / span)),
              glowW = noise(x * 2.6 - t * 30, y * 3.4 + t * 22 + S);
            col = settle(
              e,
              shine(ICE(0.5 + glowW * 0.4 + Math.exp(-d / 5) * 0.3), rgba(214, 170, 255), ridge(glowW, 5) * 0.4),
              x,
              y,
              k1,
            );
          }
          const ice = come * (1 - thaw) * (0.5 + 0.3 * plate + 0.2 * crack) * (e.still ? 0.6 : 1);
          if (ice <= 0.01) return col;
          const sheen = Math.exp(-Math.pow(((((x + y * 0.8 - t * 260) % 150) + 150) % 150) / 7 - 4, 2)),
            glass = shine(
              ICE(0.26 + plate * 0.28 + (cloud - 0.5) * 0.5 + crack * 0.26 + (1 - y / 18) * 0.1),
              rgba(255, 255, 255),
              sheen * 0.5,
            );
          return over(col, glass, Math.min(1, ice) * (healed ? 1 - 0.28 * ease((x - x0) / 10) : 1));
        },
        { bloom: 0.3 * (1 - thaw), px: 20000, key: 180, spread: 5, whole: true },
      );
      c.restore();
      if (t < this.burst)
        for (let i = 0; i < 26; i++) {
          const q = (t * (0.8 + 0.7 * e.r(i + 200)) + e.r(i + 220)) % 1,
            a = e.r(i + 240) * TAU + t * 1.6;
          e.a(c, chill * Math.sin(q * Math.PI) * 0.9);
          c.fillStyle = "#ffffff";
          c.beginPath();
          c.arc(
            (mid + Math.cos(a) * (span / 2 + 24) * (1.1 - 0.3 * q)) * u,
            (9 + Math.sin(a) * 27 - 6 * q) * u,
            (0.35 + 0.5 * e.r(i + 260)) * u,
            0,
            7,
          );
          c.fill();
        }
      else {
        glow(c, e, mid * u, 9 * u, (span / 2 + 60) * u, 40 * u, "#e2faff", 1 - seg(s, 0, 0.24));
        for (let i = 0; i < 46; i++) {
          const life = 0.5 + 0.6 * e.r(i + 300),
            q = s / life;
          if (q >= 1) continue;
          const a = e.r(i + 320) * TAU,
            sp = 24 + 60 * e.r(i + 340);
          const x = mix(0, W, e.r(i + 360)) + Math.cos(a) * sp * out(q) * 0.7,
            y = 9 + Math.sin(a) * sp * out(q) * 0.62 + 12 * q * q;
          if (i % 4 === 0) spark(c, x * u, y * u, (0.6 + e.r(i + 380)) * u * (1 - q), 1, e, "#ffffff");
          else {
            e.a(c, 1 - q);
            c.fillStyle = i % 3 ? "#d6f6ff" : "#8fdcff";
            c.beginPath();
            c.arc(x * u, y * u, (0.4 + 0.7 * e.r(i + 380)) * u, 0, 7);
            c.fill();
          }
        }
        rim(c, e, "#a5e8ff", 1 - ease(seg(s, 0, 0.9)), 2 * u);
        rim(c, e, "#ffffff", 1 - seg(s, 0, 0.45), 1.7 * u, 12 * u * out(seg(s, 0, 0.45)) + 0.01);
      }
    },
  });

  // Vanishing Act. A hooded figure throws a cloak over the bar and winks. When it drops into
  // smoke, the wound is gone.
  add("vanishingact", {
    secs: 2.05,
    room: [-0.04, 0.28],
    away: 0.78,
    edge(t, e) {
      return t < 0.5 ? e.x0 : e.x1;
    },
    move(t) {
      return both(kick(t, this.away + 0.16, 0.06, 0.4, 3.2));
    },
    draw(c, t, e) {
      const { u, x0, x1, W, span, mid, S } = place(e),
        X = clamp(mid, 10, W - 10),
        full = clamp(span / 2 + 15, 34, 90),
        up = back(seg(t, 0.02, 0.24)),
        spread = out(seg(t, 0.16, 0.4)),
        go = inn(seg(t, this.away - 0.04, this.away + 0.2)),
        half = mix(15, full, spread) * (1 - 0.86 * go),
        open = mix(0.34, 1.36, spread) * (1 - 0.72 * go),
        NY = -12 + 34 * (1 - up) + 26 * go,
        reach = (44 + 3 * Math.sin(t * 9)) * mix(0.6, 1, up) * (1 - 0.35 * go),
        s = t - this.away - 0.16;
      const VELVET = (this.velvet ||= ramp([
          [0, "#020107"],
          [0.35, "#100e22"],
          [0.62, "#272549"],
          [0.82, "#55528c"],
          [1, "#b2b0ea"],
        ])),
        GILT = (this.gilt ||= ramp([
          [0, "#3a2502"],
          [0.35, "#a8790e"],
          [0.62, "#f2cf3a"],
          [0.85, "#fff7a8"],
          [1, "#ffffff"],
        ]));
      if (t > 0.5 && !e.still) {
        c.save();
        inside(c, e);
        field(
          c,
          e,
          [(x0 - 0.8) * u, 0, x1 * u, e.h],
          (x, y) => {
            const v = clamp(1 - Math.abs(Math.abs(x - X) - half) / 24) * (1 - seg(s, 0, 0.4)),
              late = 1 - ease(seg(s, 0.05, 0.7));
            return gleam(
              y,
              GILT(0.42 + 0.4 * noise(x * 3 - t * 60, y * 4 + S)),
              (v * 0.7 + late * 0.5) * melt(e, x, 1 - late),
            );
          },
          { bloom: 0.35 * (1 - seg(s, 0.1, 0.6)), px: 12000, key: 150 },
        );
        c.restore();
      }
      const smoky = (cx, cy, r, v, a) =>
        field(
          c,
          e,
          [Math.max(-37, cx - r * 1.7) * u, TOP * u, Math.min(W + 37, cx + r * 1.7) * u, 46 * u],
          (x, y) => {
            const d = dist(x - cx, (y - cy + 14 * v) * 1.2) / r,
              wx = x + soft(x * 1.6, y * 1.8 + t * 20 + S) * 13,
              n = soft(wx * 2.4, y * 2.6 + t * 34 + S) * 0.6 + noise(wx * 4.8, y * 5 + t * 60) * 0.4,
              k = 1.05 - d * 1.15 + (n - 0.5) * 1.7 - v * 1.35;
            if (k <= 0) return 0;
            const light = clamp(0.45 + (n - soft((wx - 3) * 2.4, (y - 3) * 2.6 + t * 34 + S)) * 1.1 - (y - 6) * 0.012);
            return veil(
              shine(
                blend(rgba(16, 14, 30), rgba(132, 132, 176), light),
                rgba(255, 224, 70),
                clamp(1 - k * 2.4) * 0.55 * (1 - v),
              ),
              Math.min(1, k * 1.6) * 0.88,
            );
          },
          { bloom: 0.25, px: 20000, key: 170, feather: 6, a },
        );
      if (t < 0.5) smoky(X, 14, 12 + 30 * out(seg(t, 0, 0.4)), t * 1.6, 1 - seg(t, 0.3, 0.5));
      const fold = (q, r) =>
        (Math.sin(q * 13 + 0.9 * Math.sin(r * 0.09 - t * 5) - t * 3) * 0.55 +
          Math.sin(q * 27 + r * 0.05 + t * 4 + 2) * 0.3 +
          (soft(q * 70 + S, r * 1.7 - t * 20) - 0.5) * 0.55) *
        clamp(r / 26);
      if (go < 1 && up > 0.02)
        field(
          c,
          e,
          [Math.max(-37, X - full - 6) * u, TOP * u, Math.min(W + 37, X + full + 6) * u, 42 * u],
          (x, y) => {
            const dx = x - X,
              dy = y - NY;
            let col = 0;
            const sy = dy + 11,
              r = dist(dx, sy),
              ang = Math.atan2(dx, sy),
              q = ang / open,
              hemR = 1 / Math.sqrt(Math.pow(Math.sin(ang) / half, 2) + Math.pow(Math.cos(ang) / (reach + 11), 2));
            if (Math.abs(q) < 1.06 && r < hemR + 5) {
              // every fold runs back to the shoulders
              const sway = 1 + 0.05 * Math.sin(ang * 5 - t * 11),
                z = fold(q, r),
                hem = hemR * sway + 2.6 * z - 1,
                side = (1.04 - Math.abs(q)) * open * r + 0.4,
                inEdge = Math.min(hem - r, side);
              if (inEdge > 0) {
                const z2 = fold((ang + 0.9 / Math.max(8, r)) / open, r),
                  z3 = fold(q, r + 1.4),
                  light = clamp(0.3 + (z - z2) * 1.5 + (z - z3) * 0.7 + z * 0.26 - r * 0.003 - Math.abs(q) * 0.06);
                col = shine(VELVET(0.05 + light * 0.8), rgba(120, 116, 220), Math.pow(light, 4) * 0.5);
                if (hem - r < 2.3) col = GILT(clamp(0.16 + light * 1.05 + (hem - r > 1.7 ? -0.3 : 0)));
                else if (side < 1.1) col = shine(col, rgba(146, 142, 240), 0.55 * (1 - side / 1.1));
                col = veil(col, Math.min(1, inEdge * 2));
              }
            }
            const hv = -(dy + 7) / 16,
              lean = dx - 1.6 * Math.max(0, hv),
              hoodR =
                Math.abs(lean) / (10.2 + Math.max(0, dy + 7) * 0.34) +
                // a pointed cowl, open at the throat
                (hv > 0 ? Math.pow(hv, 1.7) : Math.pow(Math.max(0, dy + 7) / 11.5, 4));
            if (hoodR < 1.04) {
              const fv = -(dy + 5) / 11.4,
                hole = Math.abs(dx) / 6.7 + (fv > 0 ? Math.pow(fv, 1.8) : Math.pow((-fv * 11.4) / 7.6, 2.4)),
                turn1 = lean / 10.2,
                wrap = Math.sin(hoodR * 17 + turn1 * 2.6 + soft(x * 2, y * 2 + S) * 3),
                light = clamp(
                  0.34 -
                    turn1 * 0.26 +
                    Math.max(0, hv) * 0.3 +
                    wrap * 0.13 +
                    (noise(x * 5 + S, y * 5) - 0.5) * 0.16 -
                    clamp(-hv) * 0.2,
                ),
                cowl = shine(
                  VELVET(0.08 + light * 0.8),
                  rgba(150, 146, 240),
                  clamp((hoodR - 0.87) * 7) * 0.55 * clamp(0.75 - turn1 * 0.5),
                );
              const inner = blend(rgba(2, 1, 6), cowl, clamp((hole - 0.98) * 6)),
                hemmed = Math.abs(hole - 1.1) < 0.085 ? GILT(clamp(0.22 + light * 0.95 - clamp(-fv) * 0.25)) : inner;
              col = col ? blend(col, hemmed, clamp((1.04 - hoodR) * 12)) : veil(hemmed, clamp((1.04 - hoodR) * 12));
            }
            const cr = dist(dx, (dy - 3.4) * 1.1);
            // the clasp
            if (cr < 3) col = cr < 1.5 ? rgba(200, 30, 40) : GILT(clamp(0.45 - dx * 0.14 - (dy - 3.4) * 0.16));
            return col;
          },
          { bloom: 0.2, px: 40000, key: 175, spread: 4, a: seg(t, 0.02, 0.12) * (1 - seg(go, 0.75, 1)) },
        );
      const look = seg(t, 0.3, 0.38) * (1 - seg(t, this.away - 0.04, this.away + 0.04));
      if (look > 0)
        bloomed(
          c,
          e,
          [(X - 14) * u, (NY - 18) * u, (X + 14) * u, (NY + 4) * u],
          1.5,
          g => {
            for (const s2 of [-1, 1]) {
              const wink = s2 > 0 ? 1 - Math.sin(seg(t, 0.5, 0.66) * Math.PI) : 1;
              g.save();
              g.translate((X + s2 * 2.9) * u, (NY - 6.6) * u);
              g.rotate(s2 * 0.22);
              g.scale(u, u * Math.max(0.1, look * wink));
              g.fillStyle = "#ffe93a";
              g.beginPath();
              g.moveTo(-2.3, 0.2);
              g.quadraticCurveTo(0, -1.8, 2.3, -0.4);
              g.quadraticCurveTo(0, 1.5, -2.3, 0.2);
              g.fill();
              g.fillStyle = "#ffffff";
              g.beginPath();
              g.ellipse(0, -0.1, 0.75, 0.75, 0, 0, 7);
              g.fill();
              g.restore();
            }
          },
          { spread: 3, a: e.fade },
        );
      if (t > this.away) {
        const v = t - this.away;
        if (v < 0.85) smoky(X, 6, 16 + 46 * out(seg(v, 0, 0.5)), v * 0.82, seg(v, 0, 0.08));
      }
      if (s > 0) {
        for (let i = 0; i < 26; i++) {
          const life = 0.4 + 0.6 * e.r(i + 20),
            q = s / life;
          if (q >= 1) continue;
          const a = -Math.PI * e.r(i + 40),
            sp = 30 + 50 * e.r(i + 60);
          spark(
            c,
            (mix(x0, x1, e.r(i + 80)) + Math.cos(a) * sp * 0.4 * out(q)) * u,
            (6 + Math.sin(a) * sp * out(q) + 18 * q * q) * u,
            (0.5 + 0.9 * e.r(i + 100)) * u * (1 - q),
            1,
            e,
            i % 3 ? "#ffe94a" : "#ffffff",
          );
        }
        glow(c, e, X * u, 9 * u, (span / 2 + 34) * u, 28 * u, "#ffe04a", 0.6 * (1 - seg(s, 0, 0.3)));
        rim(c, e, "#ffe23c", 1 - ease(seg(s, 0, 0.85)), 2 * u);
        rim(c, e, "#fff9c0", 1 - seg(s, 0, 0.45), 1.7 * u, 12 * u * out(seg(s, 0, 0.45)) + 0.01);
      }
    },
  });

  // Soul Harvest. A ring of captive souls circles the bar, wailing, and is dragged into it all at
  // once.
  add("soulharvest", {
    secs: 1.6,
    room: [0.24, 0.54],
    last: 0.4,
    edge(t, e) {
      return t < 0.62 ? e.x0 : e.x1;
    },
    count: 5,
    // one tick: all of them go in together
    dive(i) {
      return 0.2 + 0.006 * i;
    },
    push(v) {
      return v <= 0 ? 0 : v >= Math.PI / 18 ? 1 : 1 - Math.exp(-8 * v) * Math.cos(v * 9);
    },
    move(t) {
      return kick(t, this.last, 0.07, 0.4, 3.6);
    },
    soul(g, z, mouth, t, face) {
      // drawn twice: as a plain shape for the fire to burn, then as a skull with a face
      const wag = (f, a) => Math.sin(t * f + z) * a,
        drop = 0.5 + 2.7 * mouth;
      if (face) {
        const skin = g.createLinearGradient(-6, -4, 17, 3);
        skin.addColorStop(0, "rgba(244,255,214,.98)");
        skin.addColorStop(0.3, "rgba(176,247,92,.9)");
        skin.addColorStop(0.55, "rgba(84,170,60,.5)");
        skin.addColorStop(1, "rgba(90,70,210,0)");
        g.fillStyle = skin;
      } else g.fillStyle = "#ffffff";
      g.beginPath();
      g.moveTo(-5.1, 1.5);
      g.bezierCurveTo(-7.2, -3.6, -4.2, -8, 0.6, -7.7);
      g.bezierCurveTo(4.4, -7.5, 6, -5.2, 6.6, -3.4);
      g.bezierCurveTo(11, -5 + wag(20, 1.2), 15, -2 + wag(17, 1.8), 23, -4 + wag(14, 3));
      g.bezierCurveTo(17, -0.4 + wag(16, 1.4), 14, -0.2, 11.5, 0.4);
      g.bezierCurveTo(15, 1 + wag(19, 1.2), 17, 2.4 + wag(18, 1.6), 21, 3.4 + wag(13, 2.6));
      g.bezierCurveTo(14, 4.4, 9, 3.4, 5.4, 2.4);
      g.lineTo(3.4, 3.2);
      g.lineTo(2.5, 3);
      g.lineTo(-3.3, 3.3);
      g.closePath();
      g.fill();
      g.beginPath();
      g.moveTo(-3.5, 3.5 + drop);
      g.lineTo(2.3, 3 + drop * 0.9);
      g.lineTo(4.2, 1.7 + drop * 0.5);
      g.bezierCurveTo(4.6, 5 + drop, 1.6, 6.3 + drop, -0.8, 6.2 + drop);
      g.bezierCurveTo(-2.6, 6.2 + drop, -3.4, 5 + drop, -3.5, 3.5 + drop);
      g.fill();
      if (!face) return;
      g.fillStyle = "#081a03";
      g.beginPath();
      g.moveTo(-5, -1.6);
      g.quadraticCurveTo(-4.4, -4, -2.3, -3);
      g.quadraticCurveTo(-1.5, -1.2, -2.2, 0.1);
      g.quadraticCurveTo(-4.2, 0.9, -5, -1.6);
      g.fill();
      g.beginPath();
      g.moveTo(0.1, -2.9);
      g.quadraticCurveTo(2.9, -4.5, 3.9, -2);
      g.quadraticCurveTo(3.7, 0.6, 1.4, 0.4);
      g.quadraticCurveTo(-0.4, -0.4, 0.1, -2.9);
      g.fill();
      g.beginPath();
      g.moveTo(-1.5, -0.4);
      g.lineTo(-0.4, 1.6);
      g.lineTo(-2.3, 1.7);
      g.fill();
      g.strokeStyle = "rgba(14,44,6,.75)";
      g.lineWidth = 0.42;
      g.beginPath();
      for (let i = 0; i < 4; i++) {
        g.moveTo(-2.4 + i * 1.35, 2.1);
        g.lineTo(-2.4 + i * 1.35, 3.3);
        g.moveTo(-2.2 + i * 1.25, 3.3 + drop);
        g.lineTo(-2.2 + i * 1.25, 4.5 + drop);
      }
      g.stroke();
      g.fillStyle = "#f4ffc0";
      g.beginPath();
      g.arc(-3.4, -1.3, 0.52, 0, 7);
      g.arc(1.9, -1.6, 0.58, 0, 7);
      g.fill();
    },
    draw(c, t, e) {
      const { u, x0, x1, W, span, mid, S } = place(e),
        X = clamp(mid, 16, W - 16),
        show = out(seg(t, 0, 0.13)),
        fade = 1,
        RX = clamp(span / 2 + 13, 34, 84),
        RY = 21,
        s = t - this.last;
      const eaten = i => seg(t, this.dive(i), this.dive(i) + 0.2),
        got = this.push(s + 0.02),
        front = mix(x0, x1 + 7, got);
      const K = 1.5,
        MW = Math.ceil((RX + 40) * 2 * K),
        MH = Math.ceil(94 * K),
        ox = X - MW / K / 2,
        oy = 9 - 47,
        m = (e.memo.mask ||= (() => {
          const cv = document.createElement("canvas");
          cv.width = MW;
          cv.height = MH;
          return cv.getContext("2d", { willReadFrequently: true });
        })());
      if (t < 0.45) {
        const all = [];
        for (let i = 0; i < this.count; i++) {
          const q = eaten(i);
          if (q >= 1) continue;
          const a = (TAU * i) / this.count - 1.2 + t * 4.6 + 1.1 * q,
            rx = RX * mix(1.12, 1, show),
            x = X + Math.cos(a) * rx,
            y = 9 + Math.sin(a) * RY * (1 + 0.08 * Math.sin(t * 5 + i * 2)),
            near = Math.sin(a) > 0,
            gx = mix(x0, x1, (i + 0.5) / this.count),
            k = inn(q),
            dir = q > 0 ? Math.atan2(9 - y, gx - x) : Math.atan2(Math.cos(a) * RY, -Math.sin(a) * rx);
          all.push({
            x: mix(x, gx, k),
            y: mix(y, 9, k),
            turn: dir + Math.PI,
            z: (near ? 1.42 : 1.12) * (1 - 0.55 * k) * show,
            a: near || q > 0 ? 1 : 0.7,
            far: !near && q <= 0,
            mouth: q > 0 ? 1 : 0.5 + 0.5 * Math.sin(t * 13 + i * 2),
            k: i * 1.7,
          });
        }
        const draw = (g, K2, dx, dy, face) => {
          for (const o of all) {
            g.save();
            if (o.far) {
              g.beginPath();
              g.rect((-60 - dx) * K2, (-60 - dy) * K2, (W + 120) * K2, 59.4 * K2);
              g.rect((-60 - dx) * K2, (18.6 - dy) * K2, (W + 120) * K2, 60 * K2);
              g.clip();
            }
            g.translate((o.x - dx) * K2, (o.y - dy) * K2);
            g.rotate(o.turn);
            if (Math.cos(o.turn) < 0) g.scale(1, -1);
            g.scale(o.z * K2, o.z * K2);
            g.globalAlpha = o.a;
            this.soul(g, o.k, o.mouth, t, face);
            g.restore();
          }
        }; // the far side passes behind the frame
        m.setTransform(1, 0, 0, 1, 0, 0);
        m.globalAlpha = 1;
        m.clearRect(0, 0, MW, MH);
        draw(m, K, ox, oy, false);
        const data = m.getImageData(0, 0, MW, MH).data,
          hit = (x, y) => {
            const i = ((x - ox) * K) | 0,
              j = ((y - oy) * K) | 0;
            return i < 0 || j < 0 || i >= MW || j >= MH ? 0 : data[(j * MW + i) * 4 + 3] / 255;
          };
        field(
          c,
          e,
          [Math.max(-37, X - RX - 30) * u, TOP * u, Math.min(W + 37, X + RX + 30) * u, LOW * u],
          (x, y) => {
            let v = 0;
            const side = (noise(x * 3 + S, y * 2 + t * 80) - 0.5) * 6;
            for (let k = 0; k < 6; k++) {
              const h = hit(x + side * k * 0.3, y + k * 2.1);
              if (h * (1 - k * 0.16) > v) v = h * (1 - k * 0.16);
              if (v > 0.9) break;
            }
            if (v < 0.04) return 0;
            const n = noise(x * 2.8 + S, y * 2.8 + t * 105) * 0.6 + noise(x * 6.2, y * 6.2 + t * 190) * 0.4;
            const heat = v * (0.3 + n * 0.7) - 0.06;
            return heat > 0.03 ? FELFIRE(heat) : 0;
          },
          { bloom: 0.6, px: 42000, key: 120, spread: 5, a: fade, feather: 3 },
        );
        bloomed(
          c,
          e,
          [Math.max(-37, X - RX - 30) * u, TOP * u, Math.min(W + 37, X + RX + 30) * u, LOW * u],
          0.35,
          g => draw(g, u, 0, 0, true),
          { spread: 4, a: 0.9 * fade * e.fade },
        );
      }
      c.save();
      inside(c, e);
      const live = 1 - ease(seg(s, 0.34, 0.98));
      if (got > 0) {
        // The same five impacts feed every sample of this frame.
        const rings = (e.memo.rings ||= new Float64Array(this.count * 3));
        let end = 0;
        for (let i = 0; i < this.count; i++) {
          const v = t - this.dive(i) - 0.18;
          if (v <= 0 || v >= 0.3) continue;
          rings[end++] = mix(x0, x1, (i + 0.5) / this.count);
          rings[end++] = v * 90;
          rings[end++] = 1 - v / 0.3;
        }
        field(
          c,
          e,
          [Math.max(0, x0 - 10) * u, 0, Math.min(W, x1) * u, e.h],
          (x, y) => {
            if (x < x0 - 0.8) return e.still ? 0 : veil(rgba(150, 240, 60), Math.exp((x - x0) / 5) * 0.6 * live);
            const d = front - x + (soft(y * 5, t * 34 + S) - 0.5) * 6;
            if (d <= 0) return 0;
            const wx = x + soft(y * 3 + S, x * 2.4) * 9,
              a = noise(wx * 2.2 - t * 44, y * 3.4 + t * 40 + S),
              b = noise(wx * 4.8 + t * 30, y * 5.6 + t * 90 + S),
              boil = core(wx * 7, y * 7 + t * 150 + S),
              at = (x - x0) / span;
            let splash = 0;
            for (let i = 0; i < end; i += 3) {
              const r = Math.abs(dist(x - rings[i], (y - 9) * 1.4) - rings[i + 1]) / 4;
              splash = Math.max(splash, Math.exp(-r * r) * rings[i + 2]);
            }
            return settle(
              e,
              shine(
                FEL(
                  0.26 + a * 0.36 + (b - 0.5) * 0.34 + Math.exp(-d / 5) * 0.45 + (boil < 0.16 ? 0.2 : 0) + splash * 0.6,
                ),
                rgba(236, 255, 170),
                ridge(a, 6) * 0.45,
              ),
              x,
              y,
              ease(seg(s, 0.24 + 0.24 * at, 0.7 + 0.34 * at)),
            );
          },
          { bloom: 0.55 * live, px: 18000, key: 130, spread: 5 },
        );
      }
      c.restore();
      if (s > 0) {
        glow(c, e, X * u, 9 * u, 80 * u, 38 * u, "#b4ff5a", 0.75 * (1 - seg(s, 0, 0.3)));
        for (let i = 0; i < 26; i++) {
          const born = this.last + 0.5 * e.r(i + 20),
            v = seg(t, born, born + 0.6);
          if (v <= 0 || v >= 1) continue;
          e.a(c, 1 - v);
          c.fillStyle = i % 3 ? "#b8ff5e" : "#a99cff";
          c.beginPath();
          c.arc(
            (mix(x0, x1, e.r(i + 40)) + Math.sin(v * 7 + i) * 3) * u,
            (4 - 40 * v * (0.3 + 0.7 * e.r(i + 60))) * u,
            (0.4 + 0.7 * e.r(i + 80)) * (1 - 0.5 * v) * u,
            0,
            7,
          );
          c.fill();
        }
        rim(c, e, "#9cf23a", 1 - ease(seg(s, 0, 0.9)), 2 * u);
        rim(c, e, "#e6ffb4", 1 - seg(s, 0, 0.45), 1.7 * u, 12 * u * out(seg(s, 0, 0.45)) + 0.01);
      }
    },
  });

  // Worldroot. A whole tree grows out of the bar in a second, then gives itself back as light.
  add("worldroot", {
    secs: 1.8,
    room: [0.2, 0.84],
    edge: (t, e) => mix(e.x0, e.x1, ease(seg(t, 0.22, 0.86))),
    move(t) {
      const k = swell(t - 0.88);
      return { size: 1 + 0.07 * k, number: 1 + 0.3 * k };
    },
    grow(e) {
      // built once per play, in units of u
      const wood = [],
        leaves = [];
      let n = 0;
      const limb = (x, y, angle, long, depth, sign, most) => {
        const lean = angle + (e.r(n++) - 0.5) * 0.3,
          bend = sign < 0 ? clamp(lean, 0.16 - Math.PI, -0.16) : lean,
          nx = x + Math.cos(bend) * long,
          ny = y + Math.sin(bend) * long;
        wood.push({ x, y, nx, ny, mx: (x + nx) / 2 + (e.r(n++) - 0.5) * long * 0.3, my: (y + ny) / 2, depth, sign });
        if (sign < 0 && depth >= 2)
          for (let i = 0; i < (depth > 3 ? 3 : 2); i++)
            leaves.push({
              x: nx + (e.r(n++) - 0.5) * 7,
              y: ny + (e.r(n++) - 0.5) * 6,
              turn: e.r(n++) * 6.3,
              size: 1.9 + 1.7 * e.r(n++),
              late: e.r(n++),
              hue: Math.floor(e.r(n++) * 4),
            });
        if (depth >= most) return;
        const kids =
          sign < 0 && depth === 0
            ? [-1, -0.32, 0.32, 1]
            : e.r(n++) > 0.62 && depth < 3
              ? [-0.62, 0.04, 0.6]
              : [-0.5, 0.46];
        for (const k of kids)
          limb(nx, ny, bend + k * (0.85 + 0.5 * e.r(n++)), long * (0.74 + 0.16 * e.r(n++)), depth + 1, sign, most);
      };
      limb(0, 0, -Math.PI / 2, 9, 0, -1, 4);
      for (const a of [0.32, 0.95, 1.6, 2.2, 2.85]) limb((1.6 - a) * 3, 0, a, 9, 1, 1, 3);
      return { wood, leaves };
    },
    draw(c, t, e) {
      const { x0, x1, cw, w, h, u } = e,
        X = clamp((x0 + x1) / 2, 18 * u, w - 18 * u),
        { wood, leaves } = e.memo.tree || (e.memo.tree = this.grow(e)),
        k = swell(t - 0.88),
        leave = ease(seg(t, 1.12, 1.6)),
        at = e.still ? x1 : this.edge(t, e);
      const LEAF = [
        [0, "#eaffb8"],
        [0.5, "#6fc22f"],
        [1, "#24621a"],
      ];
      c.save();
      inside(c, e);
      cool(c, e, x0, at, LEAF, 1 - ease(seg(t, 1.0, 1.65)));
      const front = 1 - seg(t, 0.8, 1);
      glow(c, e, at, h / 2, 14 * u, 16 * u, "#e9ffb0", front * seg(t, 0.2, 0.3));
      c.restore();
      glow(c, e, X, -14 * u, 52 * u, 24 * u, "#ffe98a", (0.5 * seg(t, 0.4, 0.9) + 0.4 * k) * (1 - leave));
      for (const sign of [1, -1])
        for (let depth = 0; depth <= 4; depth++) {
          // roots and branches, one stroke per generation
          const born = sign < 0 ? 0.02 + depth * 0.11 : 0.02 + (depth - 1) * 0.1,
            q = ease(seg(t, born, born + 0.17)),
            fade = 1 - ease(seg(t, 1.36 - depth * 0.05, 1.62 - depth * 0.05));
          if (q <= 0 || fade <= 0) continue;
          const wide = sign < 0 ? [5, 3.3, 2.1, 1.3, 0.8][depth] : [0, 3, 1.9, 1.1, 0.7][depth],
            grownup = mix(0.45, 1, seg(t, born, born + 0.5)),
            gold = seg(t, 1.0 + depth * 0.06, 1.3 + depth * 0.06);
          layered(
            c,
            e,
            fade,
            u * grownup,
            [
              [wide + 1.3, tone("#1c0f05", "#a8741c", gold)],
              [wide, tone("#6b4421", "#ffd868", gold)],
              [wide * 0.34, tone("#b98a4c", "#fffbe0", gold)],
            ],
            () => {
              c.beginPath();
              for (const b of wood) {
                if (b.depth !== depth || b.sign !== sign) continue;
                const oy = sign < 0 ? 0 : h;
                c.moveTo(X + b.x * u, oy + b.y * u);
                c.quadraticCurveTo(
                  X + mix(b.x, b.mx, q) * u,
                  oy + mix(b.y, b.my, q) * u,
                  X + mix(b.x, b.nx, q) * u,
                  oy + mix(b.y, b.ny, q) * u,
                );
              }
            },
          );
        }
      const sap = seg(t, 0.3, 0.9);
      if (sap > 0 && sap < 1)
        for (let i = 0; i < 3; i++) {
          const p = (sap * 1.6 + i / 3) % 1;
          glow(c, e, X, mix(-30, 6, p) * u, 5 * u, 7 * u, "#fff6b0", Math.sin(p * Math.PI) * 0.9);
        } // light is drawn down the trunk into the bar
      const hues = ["#3f9a2a", "#78c93a", "#b4e85a", "#ffd95e"],
        loose = ["#eaffb0", "#fff2a8", "#d8ff9a", "#fffbe0"];
      for (let hue = 0; hue < 4; hue++)
        for (const away of [0, 1]) {
          e.a(c, away ? 1 - ease(seg(t, 1.3, 1.78)) : 1);
          c.fillStyle = away ? loose[hue] : hues[hue];
          c.beginPath();
          for (const l of leaves) {
            // leaves open, then lift off as light
            if (l.hue !== hue) continue;
            const off = t - 1.1 - l.late * 0.3;
            if (off > 0 !== !!away) continue;
            const open = back(seg(t, 0.4 + l.late * 0.28, 0.62 + l.late * 0.28));
            if (open <= 0.02) continue;
            const drift = Math.max(0, off),
              lx =
                X + (l.x + drift * (10 + 26 * l.late) + Math.sin(drift * 11 + l.turn) * 2 * Math.min(1, drift * 5)) * u,
              ly = (l.y - drift * (18 + 22 * l.late)) * u,
              s = l.size * open * u * (1 - 0.55 * seg(off, 0, 0.45)),
              r = l.turn + Math.sin(t * 6 + l.turn) * 0.2 + drift * 5,
              cx = Math.cos(r) * s,
              sx = Math.sin(r) * s;
            c.moveTo(lx - cx, ly - sx);
            c.quadraticCurveTo(lx + sx * 0.8, ly - cx * 0.8, lx + cx, ly + sx);
            c.quadraticCurveTo(lx - sx * 0.8, ly + cx * 0.8, lx - cx, ly - sx);
          }
          c.fill();
        }
      const turf = ease(seg(t, 0.3, 0.8)) * (1 - ease(seg(t, 1.2, 1.6))); // grass along the top of the frame
      if (turf > 0)
        for (const shade of [0, 1]) {
          c.beginPath();
          for (let i = shade; i < 46; i += 2) {
            const gx = X + (e.r(i + 300) - 0.5) * 104 * u;
            if (gx < 1 || gx > w - 2) continue;
            const reach = 1 - Math.abs(gx - X) / (56 * u),
              tall = (2 + 4.5 * e.r(i + 350)) * u * clamp(turf * 2 - 1 + reach);
            if (tall <= 0) continue;
            c.moveTo(gx - 0.8 * u, -0.6);
            c.quadraticCurveTo(gx, -tall * 0.6, gx + (e.r(i + 400) - 0.5) * 4 * u, -tall);
            c.lineTo(gx + 0.8 * u, -0.6);
          }
          e.a(c, 1);
          c.fillStyle = shade ? "#8fd348" : "#3f8f2c";
          c.fill();
        }
      rim(
        c,
        e,
        "#d9ff9a",
        Math.max(0.5 * seg(t, 0.3, 0.8) * (1 - seg(t, 1, 1.5)), k),
        (1.4 + k) * u,
        5 * u * out(seg(t, 0.88, 1.3)) * seg(t, 0.88, 0.9),
      );
      e.a(c, 0.55 * k * (t > 0.86 ? 1 : 0));
      c.fillStyle = "#fbffe4";
      if (!e.still) c.fillRect(x0, 0, cw, h);
    },
  });

  // Guardian Wings. Two great wings unfold behind the bar and beat once. The downstroke lifts it
  // and drives the health in.
  add("wings", {
    secs: 2.1,
    room: [0.34, 0.64],
    beat: 0.5,
    edge(t, e) {
      return mix(e.x0, e.x1, out(seg(t, this.beat, this.beat + 0.24)));
    },
    // -1 is the bottom of the stroke, 1 the top. The bar hangs from the wings, so it rises as they come down.
    raise(t) {
      const b = this.beat;
      if (t < b - 0.06) return mix(0.45, 1, ease(seg(t, 0.1, b - 0.1)));
      if (t < b + 0.17) return mix(1, -1, ease(seg(t, b - 0.06, b + 0.17)));
      return mix(-1, 0.68, ease(seg(t, b + 0.22, b + 0.62))) - 0.2 * ease(seg(t, b + 0.7, b + 1.3));
    },
    move(t, e) {
      const b = this.beat,
        k = swell(t - b - 0.06),
        dip = Math.sin(seg(t, b - 0.26, b) * Math.PI) * 1.8,
        lift = ease(seg(t, b - 0.02, b + 0.17)) * (1 - ease(seg(t, b + 0.22, b + 0.75)));
      return { y: (dip - 8.5 * lift) * e.u, size: 1 + 0.05 * k, number: 1 + 0.34 * k };
    },
    pen(c) {
      // three paints in feather space, reused for every feather
      const lay = stops => {
        const g = c.createLinearGradient(0, -0.5, 0, 0.5);
        stops.forEach(([p, k]) => g.addColorStop(p, k));
        return g;
      };
      return [
        lay([
          [0, "#ffffff"],
          [0.5, "#fff3cf"],
          [0.78, "#f3cd78"],
          [1, "#b97a26"],
        ]),
        lay([
          [0, "#fffdf2"],
          [0.45, "#ffe9a8"],
          [0.78, "#e6b04a"],
          [1, "#9c621a"],
        ]),
        lay([
          [0, "#fff8dc"],
          [0.5, "#ffd873"],
          [1, "#a8691a"],
        ]),
      ];
    },
    feather(c, long, wide, bend) {
      // from the quill at 0,0 along x, bent by the air
      c.beginPath();
      c.moveTo(0, 0);
      c.bezierCurveTo(long * 0.22, -wide * 0.62, long * 0.78, -wide * 0.55 + bend * 0.55, long, bend);
      c.bezierCurveTo(long * 0.84, wide * 0.5 + bend * 0.75, long * 0.34, wide * 0.62 + bend * 0.1, 0, wide * 0.12);
      c.closePath();
    },
    layout(e) {
      // where every feather sits on the arm: bone 0 upper arm, 1 forearm, 2 hand
      const all = [],
        put = (layer, bone, at, turn, long, wide) => all.push({ layer, bone, at, turn, long, wide, k: all.length });
      for (let i = 0; i < 10; i++) {
        const p = i / 9;
        put(
          0,
          2,
          mix(0, 1, p),
          mix(1.12, -0.06, Math.pow(p, 0.9)),
          mix(24, 36, Math.sin(p * 2.1)) - (p > 0.9 ? 4 : 0),
          6,
        );
      }
      for (let i = 0; i < 9; i++) {
        const p = i / 8;
        put(0, 1, mix(0.02, 0.97, p), mix(1.75, 1.16, p), mix(17, 25, p), 6.2);
      }
      for (let i = 0; i < 4; i++) {
        const p = i / 3;
        put(0, 0, mix(0.35, 0.95, p), mix(2.3, 1.95, p), mix(11, 16, p), 5.6);
      }
      for (let i = 0; i < 7; i++) {
        const p = i / 6;
        put(1, 2, mix(0, 0.92, p), mix(1.05, 0.08, p), mix(15, 18, p), 5);
      }
      for (let i = 0; i < 9; i++) {
        const p = i / 8;
        put(1, 1, mix(0, 0.98, p), mix(1.6, 1.12, p), mix(10.5, 15, p), 5.2);
      }
      for (let i = 0; i < 4; i++) {
        const p = i / 3;
        put(1, 0, mix(0.3, 0.95, p), mix(1.95, 1.7, p), mix(6.5, 8.5, p), 4.4);
      }
      for (let i = 0; i < 5; i++) {
        const p = i / 4;
        put(2, 2, mix(0, 0.85, p), mix(1, 0.2, p), 7.5, 3.8);
      }
      for (let i = 0; i < 8; i++) {
        const p = i / 7;
        put(2, 1, mix(0, 0.98, p), 1.42, 6.4, 4);
      }
      for (let i = 0; i < 4; i++) {
        const p = i / 3;
        put(2, 0, mix(0.25, 0.95, p), 1.7, 5.4, 3.8);
      }
      return all.reverse(); // leading feathers first, so the lit edge of each one shows
    },
    draw(c, t, e) {
      const { x0, x1, cw, w, h, u } = e,
        b = this.beat,
        s = t - b,
        X = w / 2,
        k = u * 0.92 * Math.min(1, (w / (u * 150)) * 0.5 + 0.5),
        feathers = e.memo.f || (e.memo.f = this.layout(e)),
        paint = this.pen(c);
      const open = ease(seg(t, 0.02, 0.3)),
        r = this.raise(t),
        rush = (this.raise(t + 0.02) - this.raise(t - 0.02)) / 0.04,
        show = seg(t, 0, 0.12),
        part = b + 0.64;
      // Bones: the shoulder leads, the wrist and the hand follow late, which is what makes it a beat.
      const late = this.raise(Math.max(0, t - 0.045)),
        later = this.raise(Math.max(0, t - 0.085)),
        fold = 1 - open;
      const a0 = mix(0.6, -1.12, (r + 1) / 2) - 0.2 * fold,
        a1 = mix(0.2, -0.56, (late + 1) / 2) - 0.75 * fold,
        a2 = mix(0.6, -0.34, (later + 1) / 2) - 0.85 * fold,
        turns = [a0, a1, a2],
        bones = [15, 25, 9];
      const joints = [[3, mix(5, -7, (r + 1) / 2)]];
      bones.forEach((l, i) => {
        const [px, py] = joints[i];
        joints.push([px + Math.cos(turns[i]) * l * mix(0.7, 1, open), py + Math.sin(turns[i]) * l * mix(0.7, 1, open)]);
      });
      const flash = swell(s - 0.06),
        halo = (0.55 * open + 0.4 * flash) * (1 - ease(seg(t, part, part + 0.5)));
      glow(c, e, X, h / 2 - 8 * u, 72 * u, 44 * u, "#ffd773", halo * 0.8);
      c.save();
      behind(c, e); // the wings belong to the bar: they rise from behind it and sweep past it
      for (const side of [-1, 1]) {
        c.save();
        c.translate(X, h / 2);
        c.scale(side * k, k);
        for (const layer of [0, 1, 2])
          for (const f of feathers) {
            if (f.layer !== layer) continue;
            const [ax, ay] = joints[f.bone],
              [bx, by] = joints[f.bone + 1],
              px = mix(ax, bx, f.at),
              py = mix(ay, by, f.at),
              reach = f.bone === 2 ? 1 : f.bone ? 0.35 + 0.4 * f.at : 0.15 * f.at;
            const spread = mix(0.42, 1, open),
              angle = turns[f.bone] + f.turn * spread + (f.bone === 2 ? 0 : 0.1 * r),
              grown = ease(seg(t, 0.01 + 0.07 * reach, 0.22 + 0.1 * reach));
            const off = Math.max(0, t - part - (layer ? 0.12 : 0.5 * (1 - reach) + 0.16 * e.r(f.k)));
            if (grown <= 0 || off > (layer ? 0.4 : 0.8)) continue;
            c.save();
            // The long feathers let go one by one, wing tips first, and rock their way down past the bar.
            // The short ones over the bone just turn back into light.
            const rock = layer ? 0 : Math.sin(off * 8 + f.k * 1.9) * Math.min(1, off * 5),
              side2 = e.r(f.k + 50) - 0.35;
            c.translate(
              px + off * 38 * side2 + rock * 6,
              py - (layer ? 7 : 4) * out(off * 3) + (layer ? 0 : (26 + 22 * e.r(f.k + 90)) * off * off * 1.9),
            );
            c.rotate(angle + rock * 0.6 + (layer ? 0 : off * (e.r(f.k + 130) - 0.1) * 1.9));
            // tips lag behind the stroke
            const flex = clamp(-rush * 0.032, -0.5, 0.5) * f.long * 0.5 * (0.4 + 0.6 * reach);
            e.a(c, show * (1 - ease(layer ? seg(off, 0, 0.4) : seg(off, 0.42, 0.8))));
            this.feather(c, f.long * grown, f.wide, flex * (layer ? 0.35 : 1));
            const long = f.long * grown;
            c.save();
            c.scale(1, f.wide * 1.15);
            c.fillStyle = paint[layer];
            c.fill();
            c.restore(); // the path is set, only the paint is scaled
            if (!layer) {
              e.a(c, 0.5 * show * (1 - ease(seg(off, 0.1, 0.5))));
              c.strokeStyle = "#b67a22";
              c.lineWidth = 0.55;
              c.beginPath();
              c.moveTo(long * 0.1, 0.2);
              c.quadraticCurveTo(long * 0.6, flex * 0.2, long * 0.93, flex * 0.92);
              c.stroke();
            }
            c.restore();
          }
        const gone = 1 - ease(seg(t, part + 0.06, part + 0.42)); // the leading edge, brightest on the downstroke
        for (const [width, color] of [
          [5.2, "#8a5210"],
          [3.8, "#ffd46a"],
          [1.7, "#ffffff"],
        ]) {
          e.a(c, seg(t, 0.07, 0.2) * gone);
          c.strokeStyle = color;
          c.lineWidth = width * mix(0.5, 1, open);
          c.beginPath();
          c.moveTo(...joints[0]);
          c.quadraticCurveTo(joints[1][0], joints[1][1], ...joints[2].map((v, i) => mix(joints[1][i], v, 0.55)));
          c.quadraticCurveTo(joints[2][0], joints[2][1], ...joints[3]);
          c.stroke();
        }
        c.restore();
      }
      c.restore();
      // The gust: arcs of air pushed down and out by the stroke.
      for (const side of [-1, 1])
        for (let i = 0; i < 4; i++) {
          const q = seg(s, 0.03 + 0.035 * i, 0.4 + 0.04 * i);
          if (q <= 0 || q >= 1) continue;
          const gx = X + side * (18 + 13 * i + 24 * out(q)) * k,
            gy = h + (3 + 22 * out(q) - 2.5 * i) * u;
          e.a(c, Math.sin(q * Math.PI) * 0.75);
          c.strokeStyle = i % 2 ? "#ffe9a8" : "#ffffff";
          c.lineWidth = (1.5 - q) * u;
          c.beginPath();
          c.moveTo(gx - side * 11 * k, gy - 6 * u);
          c.quadraticCurveTo(gx, gy + 1 * u, gx + side * 14 * k, gy - 4 * u);
          c.stroke();
        }
      c.save();
      inside(c, e);
      const at = e.still ? x1 : this.edge(t, e);
      cool(
        c,
        e,
        x0,
        at,
        [
          [0, "#fffdf0"],
          [0.45, "#ffe08a"],
          [1, "#d08a24"],
        ],
        1 - ease(seg(t, b + 0.4, 1.9)),
      );
      if (!e.still && s < 0) {
        const wait = seg(t, 0.12, b);
        e.a(c, 0.3 * wait);
        c.fillStyle = "#ffe6a0";
        c.fillRect(x0, 0, cw, h);
      }
      if (s > 0) {
        e.a(c, 0.95 * (1 - seg(s, 0.08, 0.34)));
        c.fillStyle = "#ffffff";
        if (!e.still) c.fillRect(x0, 0, at - x0, h);
        glow(c, e, at, h / 2, 22 * u, 22 * u, "#fff3c0", 1 - seg(s, 0.2, 0.5));
      }
      c.restore();
      rim(c, e, "#fff0b8", Math.max(0.5 * open * (1 - seg(t, b + 0.7, 1.7)), flash), (1.4 + 0.9 * flash) * u);
      if (s > 0.04) rim(c, e, "#ffe28a", 1 - seg(s, 0.04, 0.5), 2 * u, 12 * u * out(seg(s, 0.04, 0.5)) + 0.01);
      for (let i = 0; i < 22; i++) {
        const born = b + 0.05 + 0.5 * e.r(i + 200),
          q = seg(t, born, born + 0.5 + 0.4 * e.r(i + 230));
        if (q <= 0 || q >= 1) continue;
        const x = X + (e.r(i + 260) - 0.5) * Math.min(w, 150 * u);
        e.a(c, Math.sin(q * Math.PI));
        c.fillStyle = i % 3 ? "#ffe08a" : "#ffffff";
        const z = (0.9 + e.r(i + 290)) * u * (1 - q * 0.5);
        c.save();
        c.translate(x + Math.sin(q * 6 + i) * 3 * u, -2 * u - 30 * u * q * (0.5 + e.r(i + 320)));
        c.rotate(0.785);
        c.fillRect(-z, -z, z * 2, z * 2);
        c.restore();
      }
    },
  });

  // Rose Window. A cathedral window lights up behind the bar, pane by pane, and its colors fall on
  // the wound.
  add("rosewindow", {
    secs: 2.1,
    room: [0.04, 0.4],
    lit: 0.5,
    edge(t, e) {
      return t < 0.9 ? e.x0 : e.x1;
    },
    move(t) {
      return kick(t, this.lit, 0.05, 0.34);
    },
    warmFor: "priest",
    radius: 45,
    artKey(W, u) {
      return Math.ceil(this.radius * 2.08 * u * 2);
    },
    *buildArt(D) {
      const R = this.radius;
      const PANES = (this.panes ||= [
        ["#0a1a6e", "#2f62ff", "#c4dcff"],
        ["#6e0612", "#f0263a", "#ffc0a8"],
        ["#7a4a04", "#ffb21e", "#fff6c8"],
        ["#04462e", "#18c07a", "#d2ffdc"],
        ["#3c0a6a", "#a040ff", "#f0d0ff"],
      ].map(([a, b, d]) =>
        ramp([
          [0, a],
          [0.5, b],
          [1, d],
        ]),
      ));
      const pane = (rho, ang, x, y) => {
        // which pane a point is in, and how far it is from the stone round it
        const at = (n, off) => {
          const k = (ang / TAU) * n + off,
            i = Math.floor(k);
          return [(k - i - 0.5) * 2, ((i % n) + n) % n];
        };
        let d = -1,
          tint = 0;
        const petal = (from, to, n, off, wide, tints) => {
          const m = (from + to) / 2,
            h = (to - from) / 2,
            v = (rho - m) / h;
          if (Math.abs(v) >= 1) return;
          const [a, i] = at(n, off),
            w = wide * Math.sqrt(1 - v * v) * (0.72 + ((0.28 * (v + 1)) / 2) * 1.3),
            q = ((w - Math.abs(a)) * rho * R * Math.PI) / n;
          if (q > d) {
            d = q;
            tint = tints[i % tints.length];
          }
        };
        petal(0.17, 0.56, 12, 0, 1, [0, 1]);
        petal(0.5, 0.885, 12, 0.5, 0.94, [3, 0, 4]);
        const bead = (n, off, r0, size, tint2) => {
          const [a, i] = at(n, off),
            dx = ((a * Math.PI) / n) * r0 * R,
            dy = (rho - r0) * R,
            q = size - Math.sqrt(dx * dx + dy * dy);
          if (q > d) {
            d = q;
            tint = tint2;
          }
        };
        bead(12, 0, 0.77, 3.6, 2);
        bead(24, 0, 0.945, 2, 1);
        bead(24, 0.5, 0.945, 1.3, 2);
        if (rho < 0.16) {
          const f = 5.6 + 1.2 * Math.cos(ang * 6) - rho * R;
          if (f > d) {
            d = f;
            tint = 2;
          }
        }
        return [d, tint];
      };
      const glass = (tint, x, y, k) => {
        const id = cell(x * 5.4 + 60, y * 5.4 + 60),
          wob = noise(x * 5 + 60, y * 5);
        return PANES[tint](0.18 + 0.3 * hash(id * 3.7) + 0.3 * wob + k);
      };
      // painted once per size, unlit and lit; after that only the light changes
      function* plate(light) {
        const cv = document.createElement("canvas");
        cv.width = cv.height = D;
        const g = cv.getContext("2d"),
          image = g.createImageData(D, D),
          data = new Int32Array(image.data.buffer);
        for (let j = 0, i = 0; j < D; j++) {
          for (let k = 0; k < D; k++, i++) {
            const x = ((k + 0.5) / D) * R * 2.08 - R * 1.04,
              y = ((j + 0.5) / D) * R * 2.08 - R * 1.04,
              r = dist(x, y),
              rho = r / R;
            if (rho > 1.02) continue;
            const [d, tint] = pane(rho, Math.atan2(y, x), x, y);
            let col;
            if (d < -1.15 && rho < 0.9) {
              const lead = seam(x * 6.6 + 90, y * 6.6 + 90),
                q = glass(rho < 0.5 ? 4 : 0, x + 40, y, light * 0.16 - 0.16);
              col = blend(
                rgba(8, 7, 12),
                lit(q, 0.3 + 0.6 * light),
                clamp(lead * 9 - 0.2) * clamp((-1.15 - d) * 1.6),
              );
            } else if (d > 0.55) {
              const lead = seam(x * 5.4 + 60, y * 5.4 + 60),
                edge = clamp((d - 0.55) * 1.1);
              col = blend(
                rgba(12, 9, 12),
                lit(
                  glass(tint, x, y, light * 0.13 + Math.exp(-rho * 3) * 0.16 * light - 0.1),
                  0.35 + 0.75 * light,
                ),
                Math.min(edge, clamp(lead * 9 - 0.25)),
              );
            } else {
              const groove =
                  rho >= 0.9 ? Math.abs((((rho - 0.9) * R) % 4.4) - 2.2) / 2.2 : clamp(Math.abs(d + 0.3) / 0.9),
                face = clamp(
                  0.3 +
                    ((-x * 0.5 - y * 0.8) / Math.max(4, r)) * 0.25 +
                    (1 - groove) * 0.55 +
                    noise(x * 9 + 90, y * 9 + 90) * 0.18,
                ),
                stone = blend(rgba(22, 15, 11), rgba(214, 164, 84), face * face * 1.15);
              col = rho > 0.985 ? lit(stone, 0.5) : shine(stone, rgba(255, 200, 110), light * 0.16 * face);
            }
            data[i] = veil(col, clamp((1.02 - rho) * R * 1.5));
          }
          yield;
        }
        g.putImageData(image, 0, 0);
        return { cv, data };
      }
      const sheet2 = size => {
          const cv = document.createElement("canvas");
          cv.width = cv.height = size;
          return { cv, g: cv.getContext("2d") };
        },
        mask = sheet2(48);
      mask.image = mask.g.createImageData(48, 48);
      mask.data = new Int32Array(mask.image.data.buffer);
      // The two exposures use the same polar coordinates and opening mask.
      mask.radius = new Float64Array(48 * 48);
      mask.angle = new Float64Array(48 * 48);
      mask.opening = new Float64Array(48 * 48);
      for (let i = 0; i < mask.data.length; i++) {
        const x = (i % 48 + 0.5) / 24 - 1, y = (Math.floor(i / 48) + 0.5) / 24 - 1;
        mask.radius[i] = dist(x, y) * 1.04;
        mask.angle[i] = Math.atan2(y, x);
      }
      return { dark: yield* plate(0.1), bright: yield* plate(1), mask, cut: sheet2(D) };
    },
    draw(c, t, e) {
      const { u, x0, x1, W, span, mid, S } = place(e),
        X = clamp(mid, 12, W - 12),
        Y = 9,
        art = artwork(this, W, u),
        D = art.bright.cv.width,
        R = this.radius,
        turn = -0.12 + t * 0.1,
        open = ease(seg(t, 0, 0.5)),
        gone = ease(seg(t, 1.35, 2)),
        power = 0.55 + 0.6 * Math.exp(-Math.pow((t - this.lit) / 0.22, 2)) + 0.12 * Math.sin(t * 5);
      const through = (picture, alpha) => {
        // the picture, seen only where alpha(rho, angle) lets it through
        const { mask, cut } = art;
        for (let i = 0; i < mask.data.length; i++) {
          const value = alpha(mask.radius[i], mask.angle[i], i);
          if (picture === art.dark) mask.opening[i] = value;
          mask.data[i] = (clamp(value) * 255) << 24;
        }
        mask.g.putImageData(mask.image, 0, 0);
        const g = cut.g;
        g.globalCompositeOperation = "copy";
        g.drawImage(mask.cv, 0, 0, D, D);
        g.globalCompositeOperation = "source-in";
        g.drawImage(picture.cv, 0, 0);
        return cut.cv;
      };
      c.save();
      behind(c, e);
      if (gone < 1) {
        const rays = clamp(open * 6 - 4.8) * (1 - gone);
        if (rays > 0.01)
          field(
            c,
            e,
            [Math.max(-37, X - 74) * u, TOP * u, Math.min(W + 37, X + 74) * u, LOW * u],
            (x, y) => {
              const dx = x - X,
                dy = y - Y,
                rho = dist(dx, dy) / R;
              if (rho < 0.98) return 0;
              const ang = Math.atan2(dy, dx) * 40.74,
                shaft = noise(ang * 2 + t * 9, 40 + S);
              return veil(
                rgba(255, 226, 158),
                Math.exp(-(rho - 1) * 6) * (shaft * shaft * 0.85 + 0.2 * noise(ang * 6 - t * 16, 90)) * power * rays,
              );
            },
            { px: 14000, feather: 8 },
          );
        bloomed(
          c,
          e,
          [(X - R * 1.1) * u, TOP * u, (X + R * 1.1) * u, LOW * u],
          0.42 * power * (1 - gone),
          g => {
            g.translate(X * u, Y * u);
            g.rotate(-turn);
            const z = R * 1.04 * u,
              show = (rho, a) =>
                clamp((open * 1.25 - rho) * 7) *
                clamp((1 - gone * 1.5 - (1 - rho) * 0.1 + 0.2 * noise(a * 40.74 * 2, S)) * 3),
              wake = (rho, a) => {
                const at = 0.1 + 0.2 * ((a / TAU + 1) % 1) + rho * 0.16;
                return seg(t, at, at + 0.2);
              };
            g.drawImage(through(art.dark, show), -z, -z, z * 2, z * 2);
            g.globalAlpha = Math.min(1, power + 0.2);
            g.drawImage(
              through(
                art.bright,
                (rho, a, i) => art.mask.opening[i] * wake(rho, a) * (0.8 + 0.4 * noise(a * 40.74 * 3 + t * 40, rho * 60)),
              ),
              -z,
              -z,
              z * 2,
              z * 2,
            );
            if (power > 0.72) {
              g.globalCompositeOperation = "lighter";
              g.globalAlpha = (power - 0.72) * 1.1;
              g.drawImage(art.cut.cv, -z, -z, z * 2, z * 2);
            }
          },
          { spread: 6, a: e.fade },
        );
      }
      c.restore();
      c.save();
      inside(c, e);
      const s = t - this.lit,
        throwIn = out(seg(t, 0.2, 0.62)),
        squeeze = mix(0.8, 0.52, seg(t, 0.2, 1.2)),
        cs = Math.cos(turn),
        sn = Math.sin(turn),
        flash = 0.4 * Math.exp(-Math.pow(s / 0.14, 2)),
        half = R * 1.04,
        seen = art.bright.data; // the same window, cast across the bar and stretched
      field(
        c,
        e,
        [Math.max(0, x0 - 30) * u, 0, Math.min(e.w, x1 * u), e.h],
        (x, y) => {
          const dx = (x - X) * squeeze,
            dy = (y - Y) * 1.9 - 13 + t * 8,
            px = ((((dx * cs - dy * sn) / half + 1) * D) / 2) | 0,
            py = ((((dx * sn + dy * cs) / half + 1) * D) / 2) | 0,
            found = px >= 0 && py >= 0 && px < D && py < D ? seen[py * D + px] : 0;
          const light = found >>> 24 > 200 ? found : rgba(214, 150, 60);
          if (x < x0 - 0.8)
            return e.still ? 0 : veil(light, throwIn * 0.5 * Math.exp((x - x0) / 14) * (1 - ease(seg(t, 0.9, 1.4))));
          const show = clamp((throwIn * (span * 0.5 + 6) - Math.abs(x - mid)) / 6);
          if (show <= 0) return 0;
          const at = Math.abs(x - mid) / span;
          return veil(
            settle(
              e,
              shine(light, rgba(255, 236, 190), flash),
              x,
              y,
              ease(seg(t, 0.95 + 0.3 * at, 1.4 + 0.5 * at)),
            ),
            show,
          );
        },
        { bloom: 0.3 * (1 - seg(t, 0.9, 1.5)), px: 16000, key: 170 },
      );
      c.restore();
      for (let i = 0; i < 34; i++) {
        const q = (t * (0.35 + 0.4 * e.r(i)) + e.r(i + 40)) % 1,
          a = e.r(i + 80) * TAU,
          d = 10 + 44 * e.r(i + 120),
          on = open * (1 - gone) * Math.sin(q * Math.PI);
        e.a(c, on * 0.75);
        c.fillStyle = i % 3 ? "#ffe9b4" : "#ffffff";
        c.beginPath();
        c.arc(
          (X + Math.cos(a) * d + 6 * q) * u,
          (Y + Math.sin(a) * d * 0.8 - 9 * q) * u,
          (0.3 + 0.5 * e.r(i + 160)) * u,
          0,
          7,
        );
        c.fill();
      } // dust in the light
      if (s > 0) {
        rim(c, e, "#ffe2a0", 1 - ease(seg(s, 0, 1)), 1.9 * u);
        rim(c, e, "#fff4d4", 1 - seg(s, 0, 0.5), 1.5 * u, 11 * u * out(seg(s, 0, 0.5)) + 0.01);
      }
    },
  });

  // Full Draw. A longbow as tall as the screen allows draws itself around the bar, and holds its
  // breath. The arrow is the heal: it flies down the bar, and the health rides in behind it.
  add("fulldraw", {
    keep: 1.26,
    edge(t, e) {
      return t < this.keep ? e.x0 : e.x1;
    },
    secs: 2,
    room: [0.76, 1.06],
    loose: 0.92,
    move(t, e) {
      const hold = seg(t, 0.5, 0.86) * (t < this.loose),
        s = t - this.loose,
        spring = s > 0 ? Math.exp(-7 * s) * Math.cos(s * 34) : 0;
      return both(
        { x: (Math.sin(t * 130) * 0.35 * hold - 2.4 * hold - 5 * spring) * e.u * 0.5 },
        kick(t, this.loose + 0.1, 0.055, 0.4, 1.6),
      );
    },
    warmFor: "hunter",
    *buildArt() {
      const YEW = (this.yew ||= ramp([
          [0, "#1a0c04"],
          [0.25, "#4a2410"],
          [0.5, "#95552a"],
          [0.72, "#d89a58"],
          [0.9, "#ffe0aa"],
          [1, "#fff8e4"],
        ])),
        HORN = (this.horn ||= ramp([
          [0, "#15110d"],
          [0.45, "#5a4c3c"],
          [0.75, "#b7a88c"],
          [1, "#fffbe9"],
        ]));
      return yield* bake(420, 40, (px, py) => {
        // yew with a horn belly, bound with sinew, tipped with horn
        const a = px / 420,
          v = (py - 19.5) / 20,
          half = (0.92 - 0.5 * a) * (a > 0.93 ? 1 - ((a - 0.93) / 0.07) * 0.5 : 1),
          w = Math.abs(v) / half;
        if (w > 1) return 0;
        const round = Math.sqrt(1 - w * w),
          grain = noise(a * 60, v * 34 + 9),
          n = v / half,
          bind =
            Math.abs(a - 0.1) < 0.075 ||
            Math.abs(a - 0.42) < 0.014 ||
            Math.abs(a - 0.455) < 0.008 ||
            Math.abs(a - 0.7) < 0.014 ||
            Math.abs(a - 0.9) < 0.02;
        let col = bind
          ? blend(
              rgba(70, 44, 24),
              rgba(236, 214, 170),
              clamp(0.2 + round * 0.5 + Math.sin(px * 1.9 + v * 3) * 0.2 - n * 0.3),
            )
          : a > 0.93
            ? HORN(0.2 + round * 0.5 - n * 0.35 + (grain - 0.5) * 0.2)
            : n > 0.3
              ? HORN(0.14 + round * 0.42 + (grain - 0.5) * 0.22)
              : YEW(0.2 + round * 0.36 - n * 0.34 + (grain - 0.5) * 0.42);
        if (!bind && Math.abs(n - 0.3) < 0.07) col = lit(col, 0.55);
        return veil(col, clamp((1 - w) * 7));
      });
    },
    draw(c, t, e) {
      const { u, x0, x1, W, span, S } = place(e),
        s = t - this.loose,
        grip = clamp(x0 + 4, Math.min(30, W / 2), Math.max(W / 2, W - 24)),
        rise = back(seg(t, 0, 0.24)),
        gone = ease(seg(t, 1.32, 1.85));
      const pull =
          s < 0
            ? ease(seg(t, 0.2, 0.74)) * (1 + 0.012 * Math.sin(t * 95) * seg(t, 0.7, 0.8))
            : -0.16 * Math.exp(-7 * s) * Math.cos(s * 70),
        rest = grip - 10,
        nock = s < 0 ? rest - 21 * pull : rest + 7 * Math.exp(-8 * s) * Math.sin(s * 75),
        tail = s < 0 ? nock : mix(nock, x1 - 33, Math.min(1, s / 0.12)),
        head = tail + 35,
        stuck = s - 0.12;
      const limb = artwork(this, W, u);
      const show = (1 - gone) * seg(t, 0, 0.1),
        bend = Math.max(-0.2, pull),
        tips = [];
      if (show > 0) {
        glow(c, e, grip * u, 9 * u, 46 * u, 52 * u, "#7fb53e", 0.3 * show * (0.4 + Math.max(0, pull)));
        bloomed(
          c,
          e,
          [(grip - 34) * u, TOP * u, (grip + 15) * u, LOW * u],
          0,
          c => {
            for (const q of [-1, 1]) {
              const P = bezier(
                [grip, 9 + q * 2],
                [grip + 7 + 3 * bend, 9 + q * 17 * rise],
                [grip - 9 - 13 * bend, 9 + q * (30 - 3 * bend) * rise],
                [grip - 1 - 13 * bend, 9 + q * (43 - 7 * bend) * rise],
              );
              tips.push(P[P.length - 1]);
              ribbon(c, e, limb, P, 6.6);
            }
            const ring = s > 0 ? 6.4 * Math.exp(-6 * s) * Math.sin(s * 90) : 0,
              [a, b] = tips,
              G = c.createLinearGradient((grip - 2.6) * u, 0, (grip + 3) * u, 0); // the grip, wrapped in hide
            G.addColorStop(0, "#c08a52");
            G.addColorStop(0.4, "#8a4f26");
            G.addColorStop(1, "#2a1308");
            c.fillStyle = G;
            c.beginPath();
            c.moveTo((grip - 2.2) * u, 1.6 * u);
            c.quadraticCurveTo((grip - 3.2) * u, 9 * u, (grip - 2.2) * u, 16.4 * u);
            c.lineTo((grip + 2.8) * u, 16.4 * u);
            c.quadraticCurveTo((grip + 3.2) * u, 9 * u, (grip + 2.8) * u, 1.6 * u);
            c.fill();
            c.strokeStyle = "rgba(24,10,4,.75)";
            c.lineWidth = 0.4 * u;
            for (let i = 0; i < 8; i++) {
              c.beginPath();
              c.moveTo((grip - 2.8) * u, (2.6 + i * 1.75) * u);
              c.lineTo((grip + 3) * u, (1.8 + i * 1.75) * u);
              c.stroke();
            }
            // The string goes first, or it ends as a stray line at the old health.
            c.globalAlpha = 1 - ease(seg(t, 1.2, 1.38));
            for (const [w, col] of [
              [1.15, "rgba(20,12,4,.7)"],
              [0.62, "#f6ecd0"],
            ]) {
              c.strokeStyle = col;
              c.lineWidth = w * u;
              c.beginPath();
              c.moveTo(a[0] * u, a[1] * u);
              if (s < 0) {
                c.lineTo(nock * u, 9 * u);
                c.lineTo(b[0] * u, b[1] * u);
              } else c.quadraticCurveTo((nock + ring) * u, 9 * u, b[0] * u, b[1] * u);
              c.stroke();
            }
            // The light covers this part of the bow and thins out over the health.
            if (t >= this.keep) c.clearRect((x0 - 0.5) * u, 0, (span + 0.5) * u, 18 * u);
          },
          { a: show * e.fade },
        );
      }
      // light pours in behind the arrow, streaming like wind
      if (s > 0) {
        c.save();
        inside(c, e);
        const front = stuck > 0 ? x1 + 15 : head - 3,
          cool = seg(t, 1.3, 1.7),
          rush = Math.exp(-3.2 * s);
        field(
          c,
          e,
          [(x0 - 0.5) * u, 0, x1 * u, e.h],
          (x, y) => {
            const d = front - x - Math.pow((y - 9) / 9, 2) * 9 + (noise(y * 7 + S, t * 60) - 0.5) * 7;
            if (d <= 0) return 0;
            const str = noise(x * 1.1 - t * (60 + 300 * rush) + S, y * 8),
              fine = noise(x * 2.6 - t * (90 + 420 * rush), y * 15 + S),
              spine = Math.exp(-Math.pow((y - 9) / 2.6, 2));
            return settle(
              e,
              veil(
                LEAF(
                  0.4 +
                    (str - 0.5) * 0.34 +
                    (fine - 0.5) * 0.22 +
                    spine * 0.34 * rush +
                    Math.exp(-d / 6) * 0.5 * (1 - seg(stuck, 0, 0.3)),
                ) | 0xff000000,
                Math.min(1, d * 0.6),
              ),
              x,
              y,
              ease(clamp(cool * 1.5 - (0.5 * (x - x0)) / span)),
            );
          },
          { bloom: 0.55 * (1 - cool), px: 16000, key: 150, spread: 5 },
        );
        c.restore();
      }
      // the arrow
      const seen = s < 0 ? seg(t, 0.1, 0.26) : 1 - ease(seg(t, 1.42, 1.68)),
        charge = s < 0 ? Math.pow(pull, 2) : stuck > 0 ? 1 - 0.75 * seg(stuck, 0.02, 0.3) : 1,
        y = 9,
        hum = stuck > 0 ? 2.6 * Math.exp(-7 * stuck) * Math.sin(stuck * 95) : 0;
      if (seen > 0) {
        if (s < 0)
          for (let i = 0; i < 26; i++) {
            const q = (t * 1.6 + e.r(i + 20)) % 1,
              a = e.r(i + 60) * TAU,
              r = (1 - q) * (13 + 15 * e.r(i + 100));
            e.a(c, charge * Math.sin(q * Math.PI) * 0.95);
            c.fillStyle = "#eaffb4";
            c.beginPath();
            c.arc((head - 5 + Math.cos(a) * r) * u, (y + Math.sin(a) * r * 0.8) * u, (0.35 + 0.5 * q) * u, 0, 7);
            c.fill();
          }
        c.save();
        if (hum) {
          c.translate((head - 6) * u, y * u);
          c.rotate(hum * 0.045);
          c.translate((6 - head) * u, -y * u);
        }
        bloomed(
          c,
          e,
          [(tail - 9) * u, (y - 9) * u, (head + 9) * u, (y + 9) * u],
          (0.35 + 0.75 * charge) * (1 - 0.85 * seg(stuck, 0, 0.2)),
          g => {
            const line = (to, yy, w, col) => {
              g.strokeStyle = col;
              g.lineWidth = w * u;
              g.beginPath();
              g.moveTo((tail + 0.5) * u, yy * u);
              g.lineTo(to * u, yy * u);
              g.stroke();
            };
            if (stuck > 0) {
              g.globalAlpha = 0.5;
              line(head - 5, y + 1.3, 2.4, "#16280a");
              g.beginPath();
              g.fillStyle = "#16280a";
              g.moveTo((tail + 1.5) * u, (y + 1.2) * u);
              g.lineTo((tail - 2.4) * u, (y + 6) * u);
              g.quadraticCurveTo((tail + 6) * u, (y + 5.6) * u, (tail + 12) * u, (y + 1.4) * u);
              g.fill();
              g.globalAlpha = 1;
            }
            line(head - 5, y + 0.35, 1.9, "#1d0f05");
            line(head - 5, y, 1.5, "#8a5a2c");
            line(head - 5, y - 0.35, 0.55, "#f0cf96");
            for (const q of [-1, 1]) {
              // feathers
              g.fillStyle = q < 0 ? "#dfe9c4" : "#9db86a";
              g.beginPath();
              g.moveTo((tail + 1.5) * u, y * u);
              g.lineTo((tail - 1.8) * u, (y + q * 4.4) * u);
              g.quadraticCurveTo((tail + 5) * u, (y + q * 4.3) * u, (tail + 11.5) * u, (y + q * 0.3) * u);
              g.fill();
              g.strokeStyle = "rgba(40,60,16,.75)";
              g.lineWidth = 0.3 * u;
              for (let i = 0; i < 6; i++) {
                g.beginPath();
                g.moveTo((tail + 2.4 + i * 1.5) * u, (y + q * 0.4) * u);
                g.lineTo((tail - 0.2 + i * 1.45) * u, (y + q * (4 - i * 0.5)) * u);
                g.stroke();
              }
            }
            for (const [q, col] of [
              [-1, "#fdffe8"],
              [1, "#a9c98a"],
            ]) {
              g.fillStyle = col;
              g.beginPath();
              g.moveTo((head + 3) * u, y * u);
              g.quadraticCurveTo((head - 3) * u, (y + q * 1.6) * u, (head - 8) * u, (y + q * 4.2) * u);
              g.lineTo((head - 5.6) * u, y * u);
              g.fill();
            }
            if (charge > 0.05 && stuck < 0.25) {
              g.globalAlpha = charge * (1 - seg(stuck, 0, 0.25));
              g.strokeStyle = "#d8ff86";
              g.lineWidth = (0.5 + 1.1 * charge) * u;
              g.beginPath();
              g.moveTo((tail + 10) * u, y * u);
              g.lineTo((head + 2) * u, y * u);
              g.stroke();
            }
          },
          { spread: 6, a: seen * e.fade },
        );
        c.restore();
        if (s >= 0 && stuck < 0.1) {
          const g = c.createLinearGradient((tail - 46) * u, 0, head * u, 0);
          g.addColorStop(0, "rgba(190,240,90,0)");
          g.addColorStop(1, "rgba(245,255,210,.95)");
          e.a(c, 0.75 * (1 - seg(stuck, 0, 0.1)));
          c.fillStyle = g;
          c.beginPath();
          c.moveTo((tail - 46) * u, y * u);
          c.quadraticCurveTo(tail * u, (y - 7) * u, head * u, y * u);
          c.quadraticCurveTo(tail * u, (y + 7) * u, (tail - 46) * u, y * u);
          c.fill();
        }
      }
      const hit = stuck;
      if (hit > 0) {
        glow(c, e, x1 * u, 9 * u, 44 * u, 38 * u, "#c9f56a", 0.95 * (1 - ease(seg(hit, 0, 0.4))));
        glow(c, e, x1 * u, 9 * u, 16 * u, 20 * u, "#ffffff", 1 - seg(hit, 0, 0.16));
        rim(c, e, "#e6ffb0", 1 - ease(seg(hit, 0, 0.7)), 1.7 * u);
        rim(c, e, "#a6e05a", 0.8 * (1 - seg(hit, 0, 0.45)), 1.4 * u, 13 * u * out(seg(hit, 0, 0.45)) + 0.01);
      }
      for (let i = 0; i < 44; i++) {
        // sparks off the hit, and the bow going up in motes
        const late = i < 16,
          born = late ? 1.3 + 0.35 * e.r(i + 220) : this.loose + 0.11,
          v = t - born,
          life = late ? 0.5 : 0.35 + 0.4 * e.r(i + 240);
        if (v < 0 || v > life) continue;
        const q = i % 2 ? 1 : -1,
          a = -Math.PI * (0.12 + 0.76 * e.r(i + 260)) * (e.r(i + 270) > 0.6 ? -1 : 1),
          w = 34 + 90 * e.r(i + 280),
          x = late
            ? grip + 6 * (e.r(i + 300) - 0.5) + 8 * Math.sin(v * 7 + i)
            : x1 + Math.cos(a) * w * v * (1 - (0.5 * v) / life),
          yy = late ? 9 + q * 40 * e.r(i + 320) - 16 * v : 9 + Math.sin(a) * w * v + 60 * v * v;
        e.a(c, Math.pow(1 - v / life, 0.8) * last(this, t));
        c.fillStyle = i % 3 ? "#d6ff86" : "#ffffff";
        c.beginPath();
        c.arc(x * u, yy * u, (0.45 + 0.6 * e.r(i + 340)) * u, 0, 7);
        c.fill();
      }
    },
  });

  // High Tide. A great wave stands up out of the bar, curls over, and breaks. The water drains and
  // leaves health behind.
  add("hightide", {
    secs: 2.05,
    room: [0.08, 0.78],
    crash: 0.82,
    edge(t, e) {
      return t < 0.98 ? e.x0 : e.x1;
    },
    move(t, e) {
      const m = kick(t, this.crash, 0.05, 0.4),
        k = seg(t, 0.1, 0.6) * (1 - seg(t, 0.82, 1.1));
      return {
        x: (m.x || 0) + Math.sin(t * 57) * 0.8 * k * e.u,
        y: m.y || 0,
        size: m.size || 1,
        number: m.number || 1,
      };
    },
    draw(c, t, e) {
      const { u, x0, x1, W, span, S } = place(e),
        F = mix(x0 - 6, Math.max(x1 - 4, x0 + 16), ease(seg(t, 0.04, this.crash))),
        up = ease(seg(t, 0.02, 0.42)) * (1 - inn(seg(t, 0.74, 1.0))),
        curl = ease(seg(t, 0.3, 0.74)),
        s = t - this.crash,
        tall = Math.max(0, 46 * up - 9 * inn(seg(t, 0.66, 0.9))),
        Rc = 4.5 + 7 * curl,
        cx = F + 1 + 3 * curl,
        cy = 20 - tall + Rc + 6.2;
      const SEA = (this.sea ||= ramp([
        [0, "#03243c"],
        [0.28, "#075a7c"],
        [0.52, "#14a3b8"],
        [0.74, "#6fe8dc"],
        [0.9, "#d4fff4"],
        [1, "#ffffff"],
      ]));
      const puff = (x, y) =>
        soft(x * 4.4 - t * 46, y * 4.4 + t * 34 + S) * 0.5 + noise(x * 8 - t * 70, y * 8 + t * 60) * 0.5;
      const foam = (x, y, p = puff(x, y)) =>
        blend(
          rgba(104, 184, 204),
          rgba(255, 255, 255),
          clamp(0.66 + (p - puff(x - 1, y - 1.5)) * 1.7 + (p - 0.5) * 0.5),
        );
      const crownAt = x =>
        20 -
        tall * Math.exp(-Math.pow(Math.max(0, F - x - 2) / (34 + 14 * curl), 1.5)) -
        (1.1 * Math.sin(x * 0.24 + t * 8) + 0.7 * Math.sin(x * 0.51 - t * 11)) * up;
      const crowns = (e.memo.crowns ||= new Float32Array(2400)).fill(-999),
        crownOf = x => {
          const i = ((x + 40) * 3) | 0;
          return crowns[i] > -999 ? crowns[i] : (crowns[i] = crownAt(x));
        };
      const streaks = (along, deep) =>
        noise(along * 1.5 - t * 34 + S, deep * 4.2 + 6 * soft(along * 2, S)) * 0.62 +
        noise(along * 3.6 - t * 60, deep * 9 + S) * 0.38; // lines that follow the surface
      c.save();
      inside(c, e);
      const lead = t < this.crash ? F + 2 : mix(F + 2, x1 + 8, out(seg(s, 0, 0.16)));
      field(
        c,
        e,
        [Math.max(0, x0 - 16) * u, 0, Math.min(e.w, x1 * u), e.h],
        (x, y) => {
          const d = lead + 2.2 * Math.sin(y * 0.5 + t * 14) + (soft(y * 6, t * 50) - 0.5) * 5 - x,
            flow = streaks(x + 6 * soft(y * 4, x * 2), y + 5 * soft(x * 2.4 - t * 20, S)),
            lace = Math.pow(ridge(flow, 3), 2);
          if (x < x0 - 0.8)
            return e.still
              ? 0
              : veil(SEA(0.55 + lace * 0.4), Math.exp((x - x0) / 7) * 0.7 * (1 - ease(seg(t, 0.8, 1.2))));
          if (d <= 0) return 0;
          const at = (x - x0) / span,
            drain = seg(t, 1.0 + 0.24 * at, 1.5 + 0.4 * at),
            line =
              18 * drain * 1.3 -
              2 +
              (1.6 * Math.sin(x * 0.2 + t * 9) + (soft(x * 4, t * 40) - 0.5) * 5) * (1 - drain * 0.5),
            wet = drain > 0 ? clamp((y - line) / 1.2) : 1,
            surf = drain > 0 ? Math.exp(-Math.pow((y - line - 0.6) / 1.5, 2)) : 0;
          const col = blend(
            shine(SEA(0.6 - (y / 18) * 0.36 + (flow - 0.5) * 0.55), rgba(225, 255, 248), lace * 0.55),
            foam(x, y),
            clamp(Math.exp(-d / 3.5) * 1.1 + surf * 1.1),
          );
          const sheer = e.still ? ease((x - x0) / (span * 0.8)) : 1;
          return wet >= 1
            ? veil(col, sheer)
            : // the water line sinks and the health under it is already red
              over(settle(e, blend(col, WARM, 0.6), x, y, clamp(drain * 1.5 + 0.4)), veil(col, sheer), wet);
        },
        { bloom: 0.3 * (1 - seg(t, 1, 1.6)), px: 16000, key: 180 },
      );
      c.restore();
      if (up > 0.02 || (s > -0.04 && s < 0.6)) {
        const l = Math.max(-37, Math.floor((Math.min(F, x1) - 80) / 32) * 32),
          // in steps, so the canvas behind it is used again
          r = Math.min(W + 37, Math.ceil((Math.max(F, x1) + 42) / 32) * 32);
        const reach = -Math.PI * 0.5 + curl * 2.1,
          tx = cx + Math.cos(reach) * (Rc + 3),
          ty = cy + Math.sin(reach) * (Rc + 3),
          q = seg(s, -0.04, 0.55),
          R1 = 10 + 27 * out(q),
          fallen = 13 - 17 * out(q) + 30 * q * q;
        field(
          c,
          e,
          [l * u, TOP * u, r * u, (s > -0.04 ? 30 : 18) * u],
          (x, y) => {
            const inBar = y > 0 && y < 18,
              dx = x - cx,
              dy = y - cy,
              crown = crownOf(x);
            if (y < crown - 1 && (s < -0.04 || y < fallen - R1 * 1.7) && dx * dx + dy * dy > (Rc + 12) * (Rc + 12))
              return 0;
            const r2 = dist(dx, dy),
              ang = Math.atan2(dy, dx);
            let col = 0,
              skin = 9,
              froth = 0;
            if (tall > 0.5 && y < 18 && !(inBar && x < F - 1)) {
              const thick = (6.5 - 2.4 * clamp((ang + 1.57) / 2.4)) * clamp((reach - ang) / 0.9) * up;
              if (r2 < Rc && dy < Rc) {
                // down the barrel
                const shade = clamp(1.15 - r2 / Rc),
                  ribs = streaks(ang * 9 + r2 * 0.4, r2 * 0.7);
                col = veil(
                  shine(
                    blend(rgba(20, 128, 148), rgba(3, 44, 66), shade * 1.1),
                    rgba(150, 245, 232),
                    Math.pow(ridge(ribs, 4), 2) * (0.75 - shade * 0.6),
                  ),
                  0.95 * up,
                );
                const rimT = Math.max(clamp((r2 / Rc - 0.3 + (ribs - 0.5) * 0.5) / 0.62), clamp(1.25 - curl * 1.5));
                col = blend(col, SEA(0.34 + ribs * 0.34 + (dy < 0 ? 0.12 : 0)), rimT * rimT);
              } else if (ang > -Math.PI * 0.5 - 0.02 && ang < reach && r2 < Rc + thick && dx > -0.5) {
                skin = Math.min(Rc + thick - r2, (r2 - Rc) * 2.4 + 0.8);
                const f = streaks(ang * 13, r2 - Rc),
                  k = (r2 - Rc) / Math.max(0.5, thick);
                col = shine(SEA(0.42 + k * 0.3 + (f - 0.5) * 0.5), rgba(235, 255, 250), Math.pow(ridge(f, 3), 2) * 0.6);
                froth = clamp(1.35 - (reach - ang) * 1.4);
              } else if (
                y > crown &&
                x < cx + Rc * 0.1 + (dy > 0 ? Rc * 0.5 * (1 - Math.min(1, dy / (Rc * 1.6))) + 3 : 0)
              ) {
                skin = y - crown;
                const f = streaks(x + 10 * soft(x * 2, y * 2), skin * 0.9),
                  high = clamp((18 - y) / 46);
                col = shine(
                  SEA(0.2 + high * 0.5 + Math.exp(-skin / 5) * 0.22 + (f - 0.5) * 0.5),
                  rgba(225, 255, 250),
                  Math.pow(ridge(f, 3), 2) * (0.25 + 0.6 * high),
                );
              }
              if (col && skin < 3.4 && !(r2 < Rc)) froth = Math.max(froth, 1.15 - skin / 3.4);
              froth = Math.max(
                froth,
                up * (0.95 - dist(x - tx, (y - ty) * 0.8) / (3 + 4.5 * curl)),
                up * (1 - dist((x - F - 5) * 0.5, y - 16) / 7),
              );
              if (froth > 0) {
                const p = puff(x, y),
                  k = froth + (p - 0.6) * 1.7;
                if (k > 0)
                  col = col ? blend(col, foam(x, y, p), Math.min(1, k * 2)) : veil(foam(x, y, p), Math.min(1, k * 2.2));
              }
            }
            if (s > -0.04) {
              const near = 1.15 - dist((x - x1) * 0.8, (y - fallen) * 1.15) / R1;
              if (near < -0.6) return col;
              const p = puff(x, y),
                k = near * 1.6 + (p - 0.5) * 2.1 - q * 1.05;
              if (k > 0 && !(inBar && x < x1)) {
                const f = foam(x, y, p),
                  a2 = Math.min(1, k * 1.5) * (1 - q * q);
                col = col ? blend(col, f, a2) : veil(f, a2);
              }
            }
            return col;
          },
          { bloom: 0.25, px: 30000, key: 200, feather: 3 },
        );
      }
      for (let i = 0; i < 46; i++) {
        const crash = i > 14,
          born = crash ? this.crash + 0.06 * e.r(i) : 0.3 + 0.4 * e.r(i),
          life = 0.4 + 0.45 * e.r(i + 50),
          v = t - born;
        if (v < 0 || v > life) continue;
        const bx = crash ? x1 : mix(x0, x1, ease(seg(born, 0.04, this.crash))) + 2,
          a = -Math.PI * (crash ? 0.1 + 0.8 * e.r(i + 100) : 0.55 + 0.35 * e.r(i + 100)),
          sp = crash ? 60 + 130 * e.r(i + 150) : 30 + 40 * e.r(i + 150),
          x = bx + Math.cos(a) * sp * v,
          y = (crash ? 6 : -22) + Math.sin(a) * sp * v + 170 * v * v,
          z = (0.45 + 1.1 * Math.pow(e.r(i + 200), 2)) * u;
        e.a(c, 1 - seg(v, life * 0.6, life));
        c.fillStyle = i % 3 ? "#c9fff6" : "#5fd3d8";
        c.beginPath();
        c.arc(x * u, y * u, z, 0, 7);
        c.fill();
        c.fillStyle = "#ffffff";
        c.beginPath();
        c.arc(x * u - z * 0.3, y * u - z * 0.3, z * 0.4, 0, 7);
        c.fill();
      }
      if (s > 0) {
        glow(c, e, x1 * u, 9 * u, 46 * u, 30 * u, "#c4fff2", 0.8 * (1 - seg(s, 0, 0.28)));
        rim(c, e, "#7fe6e0", 1 - ease(seg(s, 0, 1)), 1.9 * u);
        rim(c, e, "#dcfff8", 1 - seg(s, 0, 0.5), 1.6 * u, 12 * u * out(seg(s, 0, 0.5)) + 0.01);
      }
    },
  });

  // Death and Decay. The ground around the bar turns black and starts to turn, and all it takes flows
  // into the wound at once.
  add("deathanddecay", {
    secs: 1.95,
    room: [0.16, 0.48],
    beat: 0.42,
    edge(t, e) {
      return t < 0.55 ? e.x0 : e.x1;
    },
    move(t, e) {
      const v = t - this.beat;
      if (v < 0) return {};
      const k = Math.exp(-6 * v) * Math.min(1, v * 26);
      return { y: -3.4 * k * e.u, size: 1 + 0.03 * k, number: 1 + 0.42 * k };
    },
    draw(c, t, e) {
      const at = place(e),
        { u, x0, x1, W, S, mid } = at,
        s = t - this.beat,
        flare = s < 0 ? 0 : Math.exp(-4.2 * s) * Math.min(1, s * 30),
        // The champion card cuts off what leaves it, on a phone sooner.
        A = W / 2 + (e.h < 17 ? 5 : 11),
        B = 31,
        Y = 10,
        X = W / 2,
        grow = out(seg(t, 0, 0.3)),
        fades = ease(seg(t, 1.05, 1.85)),
        turn = 70 * t + 60 * ease(seg(t, 0.1, 0.5)),
        gather = ease(seg(t, 0.12, 0.42)),
        heat = 0.3 + 0.35 * gather + 0.9 * flare;
      c.save();
      behind(c, e);
      field(
        c,
        e,
        [(X - A - 4) * u, -37 * u, (X + A + 4) * u, 47 * u],
        (x, y) => {
          const dx = (x - X) / A,
            dy = (y - Y) / B,
            r = Math.sqrt(dx * dx + dy * dy),
            n = noise(x * 2.2 + S, y * 4 + 40);
          let col = 0;
          const d = grow * (0.94 + 0.08 * n) - r;
          if (d > 0) {
            // A whirl: smoke in arms that run into the middle.
            const a = (Math.atan2(dy, dx) / TAU) * 256,
              arm = soft(a * 2 + (1 - r) * 210 + turn, r * 74 + S),
              thin = ridge(soft(a * 3 + (1 - r) * 260 + turn * 1.5, r * 40 + 90), 8),
              left = fades > 0 ? (n + 0.1 + (1 - r) * 0.25 - fades * 1.4) * 5 : 1;
            if (left > 0) {
              // Its border is marked, as every ground of this kind.
              const border = Math.exp(-Math.pow((d - 0.03) / 0.03, 2)),
                v =
                  0.03 +
                  arm * arm * (0.3 + 0.26 * heat) +
                  thin * arm * (0.12 + 0.44 * heat) +
                  border * (0.42 + 0.2 * n + 0.2 * flare) +
                  (fades > 0 && left < 1.2 ? (1 - left / 1.2) * 0.4 : 0);
              col = veil(ROT(v), Math.min(1, left) * Math.min(1, d * 34) * 0.96);
            }
          }
          // Smoke stands up from its border, behind the bar and before it.
          const wide = 1 - dx * dx;
          if (wide > 0) {
            const half = B * Math.sqrt(wide) * grow * 0.96,
              sway = (soft(y * 2.4 + t * 40, S + 60) - 0.5) * 9;
            let fume = 0;
            for (const [foot, tall] of [
              [Y - half, 26],
              [Y + half, 21],
            ]) {
              const h = (foot + 2 - y) / tall;
              if (h > 0 && h < 1) fume = Math.max(fume, (1 - h) * Math.min(1, h * 7));
            }
            if (fume > 0) {
              const f =
                soft((x + sway) * 3.6 + S, y * 1.9 + t * 78) * 0.6 + noise((x + sway) * 6, y * 3.8 + t * 104) * 0.4;
              col = kit.over(
                col,
                FUME((f - 0.3) * 1.35 * (0.4 + fume) + 0.1 * flare),
                fume ** 0.6 * (1 - fades) * Math.min(1, wide * 5) * grow,
              );
            }
          }
          return col;
        },
        { px: 24000, feather: 3, bloom: 0.2 + 0.4 * flare, key: 40, spread: 7 },
      );
      c.restore();
      // What the ground takes is drawn into the wound.
      for (let i = 0; i < 34; i++) {
        const born = 0.04 + 0.2 * e.r(i),
          q = seg(t, born, born + 0.2);
        if (q <= 0 || q >= 1) continue;
        const spot = p => {
            const a = e.r(i + 40) * TAU - p * 1.5,
              k = 1 - p * p;
            return [mix(mid, X + Math.cos(a) * A * 0.96, k), mix(9, Y + Math.sin(a) * B * 0.95, k)];
          },
          [ax, ay] = spot(Math.max(0, q - 0.16)),
          [bx, by] = spot(q),
          wide = (0.7 + 0.8 * e.r(i + 80)) * u;
        e.a(c, Math.min(1, q * 5) * 0.95);
        c.fillStyle = "#0a0305";
        blade(c, [ax * u, ay * u], [bx * u, by * u], wide * 1.5);
        c.fillStyle = i % 4 ? "#c4122a" : "#ff6a58";
        blade(c, [ax * u, ay * u], [bx * u, by * u], wide * 0.8);
      }
      c.save();
      inside(c, e);
      // Before that the bar itself goes dark.
      e.a(c, 0.62 * gather * (1 - ease(seg(s, 0, 0.14))));
      c.fillStyle = "#080204";
      c.fillRect(0, 0, e.w, e.h);
      const up = ease(seg(t, 0.24, 0.52)),
        off = seg(t, 0.56, 1.3);
      field(c, e, [0, 0, Math.min(W, x1 + 1) * u, e.h], (x, y) => rot(e, at, x, y, t, up, off, clamp(heat)), {
        px: 16000,
        bloom: (0.3 + 0.5 * flare) * (1 - off),
        key: 34,
        spread: 5,
      });
      e.a(c, 0.5 * (1 - seg(s, 0, 0.16)) * (s > 0));
      c.fillStyle = "#c8102a";
      c.fillRect(0, 0, e.w, e.h);
      c.restore();
      glow(c, e, mid * u, 9 * u, 60 * u, 34 * u, "#d0142a", 0.7 * flare);
      if (s > 0) rim(c, e, "#d81c30", 1 - ease(seg(s, 0, 0.8)), 1.5 * u);
    },
  });

  // Grand Elixir. A flask uncorks above the bar, tips, and pours it full of glowing red elixir.
  add("elixir", {
    secs: 2.1,
    room: [0.34, 0.98],
    pour: 0.34,
    full: 0.98,
    edge(t, e) {
      return t < 1.15 ? e.x0 : e.x1;
    },
    move(t) {
      return kick(t, this.full, 0.06, 0.36);
    },
    draw(c, t, e) {
      const { u, x0, x1, W, span, S } = place(e),
        spill = clamp(x0 + 5 + span * 0.1, 6, W - 8),
        ELIXIR = (this.elixir ||= ramp([
          [0, "#4a0018"],
          [0.28, "#b80634"],
          [0.5, "#ff2c56"],
          [0.7, "#ff8a6a"],
          [0.86, "#ffdf9a"],
          [1, "#fffdf2"],
        ]));
      const enter = back(seg(t, 0, 0.2)),
        leave = ease(seg(t, 1.12, 1.45)),
        tip = ease(seg(t, 0.2, 0.42)) * (1 - ease(seg(t, 0.98, 1.16))),
        A = 1.08 + tip * 0.86 + 0.06 * Math.sin(t * 14) * (1 - tip),
        size = 1.12 * enter * (1 + 0.1 * leave),
        cs = Math.cos(A),
        sn = Math.sin(A),
        mouth = [22 * sn * 1.12, -22 * cs * 1.12]; // where the neck ends once tipped
      const FX = Math.max(-18, spill - mouth[0]) - 5 * (1 - ease(seg(t, 0.1, 0.42))),
        FY = -18.5 - 1.5 * Math.sin(t * 7) * (1 - tip) - 5 * leave,
        left = 1 - seg(t, this.pour, 0.96),
        level = mix(12.5, -3, left) + 1.4 * Math.sin(t * 17) * (0.4 + tip) * Math.min(1, left * 3);
      const flow = seg(t, this.pour, this.pour + 0.1) * (1 - seg(t, 0.9, 1.0)),
        fall = mix(FY + mouth[1] * 1, 18, Math.min(1, inn(seg(t, this.pour, this.pour + 0.13)) * 1.1)),
        my = FY + mouth[1];
      if (t > this.pour + 0.08) {
        // the bar fills: a pool that spreads, bubbles and settles
        c.save();
        inside(c, e);
        const q = seg(t, this.pour + 0.08, this.full),
          front = mix(spill, x1 + 3, Math.pow(q, 0.8)),
          lefts = mix(spill, x0 - 3, seg(q, 0, 0.2)),
          stir = 1 - ease(seg(t, 1, 1.7));
        field(
          c,
          e,
          [Math.max(0, x0 - 12) * u, 0, Math.min(e.w, x1 * u), e.h],
          (x, y) => {
            const line =
                18 -
                19.5 *
                  Math.pow(clamp(q * 1.35), 0.7) *
                  clamp((front - x) / (4 + 22 * (1 - q))) *
                  clamp((x - lefts) / 3 + (q > 0.2 ? 1 : 0)) +
                Math.sin(x * 0.35 - t * 19) * 1.2 * stir * (1 - q * 0.7),
              d = y - line;
            if (x < x0 - 0.8) return veil(rgba(255, 90, 110), 0.5 * Math.exp((x - x0) / 5) * stir * q);
            if (d < 0 || x > front - 1) return 0;
            const a = soft(x * 3 - t * 40 + S, y * 4 + t * 20),
              sw = soft(x * 2.6 - t * 50 + a * 26, y * 4 + S),
              cx2 = x * 7,
              cy2 = y * 7 + t * 230,
              b = core(cx2, cy2 + S),
              z = 0.12 + 0.16 * hash(cell(cx2, cy2 + S) * 9.1),
              bub = b < z ? 0.25 + Math.pow(b / z, 5) * 0.75 + (b < z * 0.4 ? 0.2 : 0) : 0,
              gold = Math.pow(ridge(sw, 4), 2);
            return settle(
              e,
              shine(
                shine(
                  ELIXIR(0.3 + sw * 0.3 + (1 - y / 18) * 0.1 + Math.exp(-d / 1.4) * 0.5),
                  rgba(255, 210, 120),
                  gold * 0.6,
                ),
                rgba(255, 240, 220),
                bub * 0.6 * stir,
              ),
              x,
              y,
              ease(seg(t, 1.2 + (0.3 * (x - x0)) / span, 1.55 + (0.4 * (x - x0)) / span)),
            );
          },
          { bloom: 0.55 * stir, px: 16000, key: 110 },
        );
        c.restore();
      }
      if (flow > 0)
        field(
          c,
          e,
          [(spill - 9) * u, (my - 2) * u, (spill + 9) * u, 18 * u],
          (x, y) => {
            const k = (y - my) / Math.max(1, 18 - my),
              cx2 = spill + Math.sin(y * 0.3 - t * 26) * 0.5 * k,
              wide = (2.9 - 1.3 * k + (soft(x * 2, y * 4 - t * 190 + S) - 0.5) * 1.6) * flow,
              q = (x - cx2) / wide;
            if (y > fall || y < my - 1 || Math.abs(q) > 1) return 0;
            const streak = noise(x * 8 + S, y * 2.4 - t * 230);
            return shine(
              veil(ELIXIR(0.34 + streak * 0.34 + (1 - q * q) * 0.14), clamp((1 - Math.abs(q)) * 5)),
              rgba(255, 244, 236),
              Math.exp(-Math.pow((q + 0.4) * 5, 2)) * 0.75,
            );
          },
          { bloom: 0.7, px: 9000, key: 90 },
        );
      const alive = 1 - leave;
      if (enter > 0.02 && alive > 0.01)
        field(
          c,
          e,
          [Math.max(-37, FX - 32) * u, TOP * u, Math.min(W + 37, FX + 32) * u, 4 * u],
          (x, y) => {
            // the flask: glass is only its edges and what shows through it
            const wx = (x - FX) / size,
              wy = (y - FY) / size,
              X = wx * cs + wy * sn,
              Yl = -wx * sn + wy * cs,
              bulb = dist(X, Yl - 1) - 12,
              nx = Math.abs(X) - 3.7 - 0.5 * clamp((-19 - Yl) / 3),
              ny = Math.abs(Yl + 13) - 9.5,
              neck = Math.min(Math.max(nx, ny), 0) + dist(Math.max(nx, 0), Math.max(ny, 0)),
              h = clamp(0.5 + (0.5 * (neck - bulb)) / 4),
              d = mix(neck, bulb, h) - 4 * h * (1 - h),
              lipD = Math.max(Math.abs(X) - 5.4, Math.abs(Yl + 21.6) - 1.3);
            let col = 0;
            const all = Math.min(d, lipD);
            if (all > 1) return 0;
            if (d < -0.9 && left > 0.01) {
              const deep = wy - level + (soft(x * 3 + t * 40, S) - 0.5) * 1.2 * (d < -2 ? 1 : 0),
                inNeck = tip > 0.5 && Yl < -8 ? Math.abs(X) * 0.9 - 3.4 + (wy > mouth[1] / size ? 0 : 0) : 9;
              if (deep > 0 || (flow > 0 && inNeck < 0 && -wx * sn + wy * cs < -8 && wy > -2 + X * 0)) {
                const sw = soft(X * 3.6 + 22 * soft(X * 2 + t * 20, Yl * 2 + S), Yl * 3.6 - t * 40 + S),
                  b = core(x * 8, y * 8 + t * 150 + S),
                  z = 0.16 + 0.14 * hash(cell(x * 8, y * 8 + t * 150 + S) * 5.3),
                  bub = b < z ? 0.3 + Math.pow(b / z, 4) * 0.7 : 0;
                col = shine(
                  shine(
                    ELIXIR(0.26 + sw * 0.4 + Math.exp(-Math.abs(deep) / 1.2) * 0.3 + clamp(1 + bulb / 14) * 0.1),
                    rgba(255, 216, 120),
                    Math.pow(ridge(sw, 4), 2) * 0.8,
                  ),
                  rgba(255, 236, 226),
                  bub * 0.55,
                );
              }
            }
            const nX = clamp(X / 12, -1, 1),
              nY = clamp((Yl - 1) / 12, -1, 1),
              wxN = nX * cs - nY * sn,
              wyN = nX * sn + nY * cs;
            let shineG = Math.exp(-Math.pow((d + 0.55) * 1.35, 2)) * 0.85 + clamp(1 + d / 5) * 0.16;
            if (lipD < 0) shineG = Math.max(shineG, 0.4 + 0.4 * clamp(-lipD * 1.4));
            shineG +=
              Math.exp(-(Math.pow((wxN + 0.5) * 5.2, 2) + Math.pow((wyN + 0.48) * 3.2, 2))) * (d < 0 ? 0.95 : 0) +
              Math.exp(-(Math.pow((wxN - 0.55) * 8, 2) + Math.pow((wyN - 0.5) * 4, 2))) * (d < 0 ? 0.4 : 0);
            if (!col && d < 0) col = rgba(150, 190, 210, 34);
            return veil(
              shine(col, blend(rgba(255, 196, 176), rgba(240, 250, 255), 0.7), clamp(shineG)),
              clamp(1 - all),
            );
          },
          { bloom: 0.5, px: 22000, a: alive, key: 130, feather: 1.5 },
        );
      const cork = seg(t, 0.14, 0.62);
      if (enter > 0.2 && cork < 1) {
        const v = Math.max(0, t - 0.14),
          x = FX + 24.5 * size * sn + 70 * v,
          y = FY - 24.5 * size * cs - (v ? 70 * v - 230 * v * v : 0);
        c.save();
        c.translate(x * u, y * u);
        c.rotate(A + v * 16);
        e.a(c, 1 - seg(cork, 0.7, 1));
        c.fillStyle = "#8a5a2c";
        c.fillRect(-2.5 * u, -2 * u, 5 * u, 4.4 * u);
        c.fillStyle = "#d9a868";
        c.fillRect(-2.5 * u, -2 * u, 5 * u, 1.3 * u);
        c.fillStyle = "#5c3816";
        c.fillRect(1.3 * u, -2 * u, 1.2 * u, 4.4 * u);
        c.restore();
      }
      for (let i = 0; i < 26; i++) {
        const pop = i < 8,
          born = pop ? 0.14 : this.pour + 0.14 + 0.5 * e.r(i),
          life = 0.3 + 0.35 * e.r(i + 30),
          v = t - born;
        if (v < 0 || v > life) continue;
        const a = -Math.PI * (0.2 + 0.6 * e.r(i + 60)),
          sp = 26 + 56 * e.r(i + 90),
          x = (pop ? FX + 24 * size * sn : spill) + Math.cos(a) * sp * v,
          y = (pop ? FY - 24 * size * cs : 10) + Math.sin(a) * sp * v * 1.3 + 130 * v * v,
          z = (0.45 + 0.9 * e.r(i + 120)) * u;
        e.a(c, 1 - seg(v, life * 0.55, life));
        c.fillStyle = pop ? "#ffe6b0" : "#ff4468";
        c.beginPath();
        c.arc(x * u, y * u, z, 0, 7);
        c.fill();
        c.fillStyle = "#fff4ea";
        c.beginPath();
        c.arc(x * u - z * 0.3, y * u - z * 0.3, z * 0.36, 0, 7);
        c.fill();
      }
      for (let i = 0; i < 16; i++) {
        const born = 1.08 + 0.3 * e.r(i + 200),
          q = seg(t, born, born + 0.5);
        if (q <= 0 || q >= 1) continue;
        spark(
          c,
          (FX + (e.r(i + 220) - 0.5) * 26) * u,
          (FY + (e.r(i + 240) - 0.5) * 24 - 8 * q) * u,
          (0.5 + 0.8 * e.r(i + 260)) * u * Math.sin(q * Math.PI),
          1,
          e,
          i % 2 ? "#ffe9b8" : "#ffffff",
        );
      }
      const s = t - this.full;
      if (s > 0) {
        glow(c, e, ((x0 + x1) / 2) * u, 9 * u, (span / 2 + 26) * u, 26 * u, "#ff9a8a", 0.8 * (1 - seg(s, 0, 0.3)));
        rim(c, e, "#ff8f92", 1 - ease(seg(s, 0, 0.9)), 1.9 * u);
        rim(c, e, "#ffe2d2", 1 - seg(s, 0, 0.5), 1.6 * u, 12 * u * out(seg(s, 0, 0.5)) + 0.01);
      }
    },
  });

  // Titanforged. Rune plates bolt onto the frame, a titan's hammer comes down on them, and molten
  // gold floods the whole bar.
  add("titan", {
    secs: 2.75,
    room: [0.8, 1.1],
    clamped: 0.2,
    strike: 1.02,
    marks: [
      [
        [0, -3],
        [2, 0],
        [2, 0],
        [0, 3],
        [0, 3],
        [-2, 0],
        [-2, 0],
        [0, -3],
      ],
      [
        [-2, -3],
        [2, 0],
        [2, 0],
        [-2, 3],
        [-2, 0],
        [0, 0],
      ],
      [
        [-2, -3],
        [-2, 0.4],
        [2, -3],
        [2, 0.4],
        [-2, 0.4],
        [2, 0.4],
        [-2, 3],
        [2, 3],
      ],
      [
        [-2, -2.6],
        [2, -2.6],
        [-2, 2.6],
        [2, 2.6],
        [0, -2.6],
        [0, 2.6],
      ],
      [
        [-2, -3],
        [2, -3],
        [-2, -0.8],
        [2, -0.8],
        [2, -0.8],
        [0, 3],
        [0, 3],
        [-2, -0.8],
      ],
      [
        [-2, -3],
        [1, -3],
        [-1, 0],
        [2, 0],
        [-2, 3],
        [1, 3],
      ],
    ],
    edge(t, e) {
      return t < 1.7 ? e.x0 : e.x1;
    },
    move(t, e) {
      const jolt = (at, x, y, d) => {
        const v = t - at;
        return v > 0
          ? { x: Math.exp(-d * v) * Math.sin(v * 80) * x * e.u, y: Math.exp(-d * v) * Math.sin(v * 70) * y * e.u }
          : {};
      };
      return both(
        jolt(this.clamped, 1.4, 2.4, 15),
        jolt(0.36, 0.8, 1.4, 18),
        jolt(this.strike, 2.6, 8.5, 8),
        kick(t, this.strike + 0.02, 0.1, 0.62, 0),
      );
    },
    warmFor: "paladin",
    artKey: (W, u) => W.toFixed(1) + "|" + u.toFixed(2),
    *buildArt(key, W, u) {
      // plates and hammer are painted once, pixel by pixel, for this size of bar
      const k = clamp(2.4 * u, 1.6, 3.4),
        STEEL = ramp([
          [0, "#0c0d11"],
          [0.28, "#2b2f37"],
          [0.52, "#5b626e"],
          [0.74, "#9da5b1"],
          [0.9, "#e2e7ee"],
          [1, "#ffffff"],
        ]),
        GOLD = ramp([
          [0, "#2b1702"],
          [0.3, "#7d4e0a"],
          [0.55, "#d1941f"],
          [0.76, "#ffd766"],
          [0.92, "#fff6c4"],
          [1, "#ffffff"],
        ]);
      const paint = (w, h, shade) =>
        bake(Math.ceil(w * k), Math.ceil(h * k), (x, y) => shade((x + 0.5) / k, (y + 0.5) / k));
      const half = W / 2,
        crown = Math.min(26, W * 0.2),
        metal = (d, nx, ny, x, y) => {
          // d is how deep inside the outline, n which way its edge faces
          if (d < 0) return 0;
          const light = -nx * 0.35 - ny * 0.94,
            grain = noise(x * 1.1, y * 15 + 40) * 0.5 + noise(x * 4, y * 4) * 0.5;
          if (d < 0.5) return veil(rgba(16, 9, 2), Math.min(1, d * 3));
          if (d < 2.7) return GOLD(clamp(0.5 + light * 0.4 * (d < 1.3 ? 1 : -0.8) + (grain - 0.5) * 0.16));
          if (d < 3.3) return rgba(12, 11, 13);
          return shine(
            STEEL(
              clamp(0.4 + (d < 4.6 ? light * 0.28 : 0) + (grain - 0.5) * 0.32 + Math.sin(x * 0.05 + y * 0.2) * 0.05),
            ),
            rgba(150, 170, 210),
            0.08,
          );
        };
      const outline = x => {
        const c1 = Math.abs(x - half);
        return c1 < crown - 5
          ? 16
          : c1 < crown
            ? 16 - (c1 - crown + 5)
            : x < 3
              ? 6 + ((x + 8) * 5) / 11
              : x > W - 3
                ? 6 + ((W + 8 - x) * 5) / 11
                : 11;
      }; // height of the plate at x
      const plate = flip =>
        paint(W + 16, 17, (px, py) => {
          const x = px - 8,
            y = flip ? py : 17 - py,
            h = outline(x),
            ends = Math.min(x + 8, W + 8 - x),
            up = h - y,
            low1 = y - 1.2,
            slope = outline(x + 0.5) - outline(x - 0.5),
            d = Math.min(up / Math.sqrt(1 + slope * slope), low1, ends),
            facing =
              d === ends ? [x < half ? -1 : 1, 0] : d === low1 ? [0, flip ? -1 : 1] : [-slope / 1.4, flip ? 1 : -1];
          return metal(d, facing[0], facing[1], x, y);
        });
      const HW = 50,
        HH = 40,
        head = yield* paint(HW, HH, (x, y) => {
          // the head of the hammer, with a stub of its haft that fades away
          const dx = Math.abs(x - HW / 2),
            yy = y - 20,
            chamfer = Math.max(0, dx - 19) * 0.9,
            d = Math.min(24.5 - dx, yy + 10 - chamfer, 10 - yy - chamfer),
            side = d === 24.5 - dx,
            up = d === yy + 10 - chamfer;
          if (d < 0) {
            const hd = 3.4 - dx;
            if (yy > -9 || hd < 0) return 0;
            return veil(
              hd < 0.5 ? rgba(16, 9, 2) : GOLD(clamp(0.62 - (x - HW / 2) * 0.09 + Math.sin(y * 2.2 + x * 0.8) * 0.16)),
              clamp((y - 0.5) / 9),
            );
          }
          const band = Math.abs(dx - 14.5) < 2.1,
            face = metal(d, side ? (x < HW / 2 ? -1 : 1) : 0, side ? 0 : up ? -1 : 1, x + 60, y);
          return band && d > 2.7
            ? GOLD(
                clamp(
                  0.52 +
                    (1.2 - Math.abs(dx - 14.5)) * 0.2 +
                    (yy < -5 ? 0.16 : yy > 5 ? -0.2 : 0) +
                    (noise(x * 6, y * 6) - 0.5) * 0.16,
                ),
              )
            : face;
        });
      return { k, up: yield* plate(false), down: yield* plate(true), head, HW, HH, half, crown };
    },
    draw(c, t, e) {
      const { u, x0, x1, W, span, mid, S } = place(e),
        w = e.w,
        h = e.h,
        art = artwork(this, W, u),
        s = t - this.strike,
        half = W / 2,
        leave = seg(t, 1.86, 2.45),
        a = seg(t, 0, 0.07) * (1 - ease(seg(t, 1.86, 2.16))),
        away = 24 * (1 - inn(seg(t, 0, this.clamped))),
        blaze = s > 0 ? 1 - ease(seg(t, 1.7, 2.3)) : 0,
        wash = s > 0 ? out(seg(s, 0, 0.42)) * (half + 26) : -20,
        pulse = s > 0 ? Math.exp(-5 * s) : 0;
      const FORGE = (this.gold ||= ramp([
        [0, "#6a1f02"],
        [0.24, "#d25a08"],
        [0.46, "#ffab1f"],
        [0.68, "#ffe06e"],
        [0.86, "#fff8d0"],
        [1, "#ffffff"],
      ]));
      if (s > 0 && blaze > 0) {
        // a sun comes up behind the whole frame
        c.save();
        behind(c, e);
        const grown = out(seg(s, 0, 0.16)),
          grid = (e.memo.rays ||= { stride: 4 });
        glow(c, e, half * u, 9 * u, (half + 44) * u, 46 * u, "#ff9c1e", 0.5 * blaze);
        field(
          c,
          e,
          [-37 * u, TOP * u, (W + 37) * u, LOW * u],
          (x, y, index) => {
            // rays fan out from the bar and each one ends where it likes
            const i = index * 4, values = grid.values, dy = y - 9;
            if (grid.fresh) {
              const bone = half - 9,
                ox = Math.max(0, Math.abs(x - half) - bone),
                r = dist(ox, dy),
                lean = 34 / (34 + r),
                sideways = x > half ? 1 : -1,
                bend = 1.5708 - Math.abs(Math.atan2(dy, ox + 0.001));
              values[i] = r;
              values[i + 1] = sideways * (Math.min(Math.abs(x - half), bone) * lean + bend * 15);
              values[i + 2] = 60 + (26 * dy) / (r + 0.001);
              values[i + 3] = 0.5 * Math.exp(-Math.max(0, r - 9) / 6);
            }
            const r = values[i], q = values[i + 1], row = values[i + 2];
            const ray = noise(q * 2.1 + t * 9, row + S),
              fine = noise(q * 6.5 - t * 16, row + 90 + S),
              reach = grown * (17 + 21 * ray + 8 * fine) + 9,
              tip =
                clamp((reach - r) / 15) *
                clamp((46 - Math.abs(dy)) / 9) *
                clamp((half + 36.5 - Math.abs(x - half)) / 9);
            if (tip <= 0) return 0;
            const v =
              tip *
              tip *
              (3 - 2 * tip) *
              (0.22 + 0.62 * ray * ray + 0.3 * fine * ray + values[i + 3]) *
              (1 + 0.7 * pulse) *
              blaze;
            return veil(FORGE(0.4 + v * 0.55), Math.min(1, v * 1.2));
          },
          { px: 24000, bloom: 0.35, grid },
        );
        c.restore();
      }
      c.save();
      inside(c, e); // the flood: molten gold from under the hammer to both ends
      if (s > 0)
        field(
          c,
          e,
          [Math.max(0, x0 - 26) * u, 0, Math.min(W, x1) * u, h],
          (x, y) => {
            const d = wash - Math.abs(x - half) + (noise(x * 3, y * 4 + S) - 0.5) * 9;
            if (x < x0 - 0.8)
              return e.still || d < 0 ? 0 : veil(rgba(255, 190, 70), Math.exp((x - x0) / 12) * 0.62 * blaze);
            if (d <= 0) return 0;
            const way = x > half ? -1 : 1,
              wx = x + soft(y * 3, x * 2 + t * 20) * 8,
              n =
                noise(wx * 2.2 + way * s * 74, y * 3.4 + S) * 0.62 +
                noise(wx * 5.4 + way * s * 110, y * 6 - t * 30) * 0.38,
              thread = ridge(n, 7),
              at = Math.abs(x - half) / half;
            return settle(
              e,
              shine(
                FORGE(0.3 + n * 0.44 + Math.exp(-d / 6) * 0.5 + (1 - y / 18) * 0.12 + pulse * 0.5),
                rgba(255, 252, 226),
                thread * 0.6,
              ),
              x,
              y,
              ease(seg(t, 1.72 + 0.3 * at, 2.2 + 0.36 * at)),
            );
          },
          { bloom: 0.6 * blaze, px: 20000, key: 150, spread: 6 },
        );
      c.restore();
      const lit1 = x => (s > 0 ? clamp((wash - Math.abs(x - half)) / 12) * blaze : 0);
      if (a > 0)
        for (const side of [0, 1]) {
          const shove = away + (s > 0 && !side ? 0 : 0);
          c.save();
          c.translate(0, side ? h + shove * u : -shove * u);
          c.scale(u, u);
          e.a(c, a);
          const cv = side ? art.down : art.up;
          c.drawImage(cv, 0, 0, cv.width, cv.height, -8, side ? 0 : -17, W + 16, 17);
          if (s > 0) {
            c.globalCompositeOperation = "lighter";
            e.a(c, a * (0.75 * pulse + 0.16 * blaze));
            c.drawImage(cv, 0, 0, cv.width, cv.height, -8, side ? 0 : -17, W + 16, 17);
            c.globalCompositeOperation = "source-over";
          }
          c.scale(1 / u, 1 / u);
          c.scale(1, side ? -1 : 1);
          const count = Math.max(5, Math.round((W - 40) / 15) | 1); // runes, dark until the gold passes under them
          for (const glowing of [0, 1])
            for (let i = 0; i < count; i++) {
              const x = 20 + ((W - 40) * i) / (count - 1),
                on = lit1(x);
              if (glowing && on <= 0) continue;
              const mark = this.marks[(i * 5 + side * 3 + (i >> 2)) % this.marks.length],
                cy = Math.abs(x - half) < art.crown - 6 ? -7.8 : -5.9,
                z = 0.78;
              if (glowing) glow(c, e, x * u, cy * u, 10 * u, 9 * u, "#ffcf5c", a * on);
              for (const [wide, color, dy] of glowing
                ? [
                    [1.9, "#ff9d1e", 0],
                    [1, "#fffbe0", 0],
                  ]
                : [
                    [1.2, "#8d96a3", 0.45],
                    [1.3, "#07080a", 0],
                  ]) {
                e.a(c, a * (glowing ? on : 1));
                c.strokeStyle = color;
                c.lineWidth = wide * u;
                c.beginPath();
                for (let m = 0; m < mark.length; m += 2) {
                  c.moveTo((x + mark[m][0] * z) * u, (cy + dy * (side ? -1 : 1) + mark[m][1] * z) * u);
                  c.lineTo((x + mark[m + 1][0] * z) * u, (cy + dy * (side ? -1 : 1) + mark[m + 1][1] * z) * u);
                }
                c.stroke();
              }
            }
          const turned = -Math.PI * 1.67 * (1 - Math.pow(1 - seg(t, 0.24, 0.46), 2)); // four bolts are driven home
          for (const x of [2, W - 2]) {
            const r = 3.7 * u;
            c.save();
            c.translate(x * u, -5.4 * u);
            e.a(c, a);
            c.fillStyle = "#140d04";
            c.beginPath();
            c.arc(0, 0, r + u, 0, 7);
            c.fill();
            c.rotate(turned);
            const bolt = (rr, color) => {
              c.fillStyle = color;
              c.beginPath();
              for (let i = 0; i < 6; i++) c.lineTo(Math.cos((i * Math.PI) / 3) * rr, Math.sin((i * Math.PI) / 3) * rr);
              c.fill();
            };
            const shineB = c.createLinearGradient(-r, -r, r, r);
            shineB.addColorStop(0, "#fff3b8");
            shineB.addColorStop(0.5, "#d79a24");
            shineB.addColorStop(1, "#6b430a");
            bolt(r, "#7d520f");
            bolt(r * 0.84, shineB);
            c.fillStyle = "#3a2305";
            c.fillRect(-r * 0.55, -0.55 * u, r * 1.1, 1.1 * u);
            c.restore();
          }
          c.restore();
        }
      const show = seg(t, 0.4, 0.52) * (1 - ease(seg(t, 1.5, 1.86))),
        drop1 =
          t < 0.74
            ? mix(-34, -15, ease(seg(t, 0.42, 0.64)))
            : t < 0.88
              ? mix(-15, -30, ease(seg(t, 0.74, 0.88)))
              : t < this.strike
                ? mix(-30, 0, Math.pow(seg(t, 0.88, this.strike), 2.4))
                : -5 * Math.exp(-7 * s) * Math.abs(Math.sin(s * 15)),
        hy = -26 + drop1; // hover, draw back, strike
      if (show > 0) {
        const X = half * u,
          hot = s > 0 ? Math.exp(-2.2 * s) : 0.12 * seg(t, 0.74, this.strike);
        if (t > 0.88 && s < 0)
          for (let i = 1; i < 5; i++) {
            e.a(c, 0.13 * show);
            c.drawImage(art.head, X - (art.HW / 2) * u, (hy - art.HH / 2 - i * 4.5) * u, art.HW * u, art.HH * u);
          }
        glow(c, e, X, hy * u, 46 * u, 28 * u, "#ffb640", (0.25 + 0.7 * hot) * show);
        e.a(c, show);
        c.drawImage(art.head, X - (art.HW / 2) * u, (hy - art.HH / 2) * u, art.HW * u, art.HH * u);
        c.save();
        c.globalCompositeOperation = "lighter";
        e.a(c, show * hot * 0.9);
        c.drawImage(art.head, X - (art.HW / 2) * u, (hy - art.HH / 2) * u, art.HW * u, art.HH * u);
        c.restore();
        bloomed(
          c,
          e,
          [X - 16 * u, (hy - 11) * u, X + 16 * u, (hy + 11) * u],
          1.2,
          g => {
            g.translate(X, hy * u);
            g.scale(u, u);
            const on = clamp(0.35 + hot + seg(t, 0.5, 0.74) * 0.4);
            g.globalAlpha = on;
            for (const [wide, color] of [
              [2, "#ff9414"],
              [1, "#fff6cc"],
            ]) {
              g.strokeStyle = color;
              g.lineWidth = wide;
              g.beginPath();
              for (const [ax, ay, bx, by] of [
                [0, -6.4, 6.4, 0],
                [6.4, 0, 0, 6.4],
                [0, 6.4, -6.4, 0],
                [-6.4, 0, 0, -6.4],
                [0, -2.6, 0, 2.6],
                [-9.6, -3, -9.6, 3],
                [9.6, -3, 9.6, 3],
              ]) {
                g.moveTo(ax, ay);
                g.lineTo(bx, by);
              }
              g.stroke();
            }
          },
          { spread: 3, a: show * e.fade },
        );
      }
      if (t >= this.clamped) {
        const v = t - this.clamped;
        for (let i = 0; i < 26; i++) {
          const life = 0.18 + 0.26 * e.r(i),
            q = v / life;
          if (q >= 1) continue;
          const left = i % 2,
            y0 = i % 4 < 2 ? 0 : h,
            x = (left ? 0 : w) + (left ? 1 : -1) * e.r(i + 30) * 30 * u,
            vx = (left ? -1 : 1) * (30 + 90 * e.r(i + 60)) * u,
            vy = (y0 ? 1 : -1) * (15 + 60 * e.r(i + 90)) * u;
          e.a(c, 1 - q);
          c.strokeStyle = i % 3 ? "#ffd27a" : "#ffffff";
          c.lineWidth = u;
          c.beginPath();
          c.moveTo(x + vx * v, y0 + vy * v);
          c.lineTo(x + vx * (v - 0.03), y0 + vy * (v - 0.03));
          c.stroke();
        }
        rim(c, e, "#fff3cc", 1 - seg(v, 0, 0.16), 2 * u);
      }
      if (s > 0) {
        if (s < 0.95)
          bloomed(
            c,
            e,
            [-37 * u, TOP * u, (W + 37) * u, LOW * u],
            0.9,
            g => {
              g.lineCap = "round";
              for (let i = 0; i < 54; i++) {
                const life = 0.35 + 0.55 * e.r(i + 400),
                  v = s - 0.015 * e.r(i + 420);
                if (v <= 0 || v > life) continue;
                const lean = (e.r(i + 440) - 0.5) * 2,
                  ang = lean > 0 ? -0.12 - 1.1 * e.r(i + 460) : Math.PI + 0.12 + 1.1 * e.r(i + 460),
                  sp = 70 + 190 * Math.pow(e.r(i + 480), 1.6),
                  at = T => [
                    half + lean * 24 + Math.cos(ang) * sp * T * (1 - 0.35 * T),
                    -15 + Math.sin(ang) * sp * 0.8 * T + 210 * T * T,
                  ],
                  [ax, ay] = at(v),
                  [bx, by] = at(Math.max(0, v - 0.035));
                g.globalAlpha = 1 - seg(v, life * 0.5, life);
                g.strokeStyle = v < life * 0.4 ? "#fffbe2" : i % 3 ? "#ffc044" : "#ff7a18";
                g.lineWidth = (0.7 + 1.1 * e.r(i + 500)) * (1 - (0.5 * v) / life) * u;
                g.beginPath();
                g.moveTo(bx * u, by * u);
                g.lineTo(ax * u, ay * u);
                g.stroke();
              }
            },
            { spread: 4, a: e.fade },
          );
        glow(c, e, half * u, -8 * u, (half * 0.8 + 30) * u, 42 * u, "#ffe08a", 1 - seg(s, 0, 0.3));
        glow(c, e, half * u, -10 * u, 44 * u, 26 * u, "#ffffff", 1 - seg(s, 0, 0.15));
        rim(c, e, "#ffd460", blaze, 2.2 * u);
        for (const lag of [0, 0.16]) {
          const q = seg(s, lag, lag + 0.5);
          if (q > 0 && q < 1) rim(c, e, "#ffeeb4", 1 - q, 2 * u, (15 + 18 * out(q)) * u);
        }
        for (let i = 0; i < 40; i++) {
          const born = this.strike + 0.1 + 1.1 * e.r(i + 600),
            q = seg(t, born, born + 0.7);
          if (q <= 0 || q >= 1) continue;
          const x = e.r(i + 620) * W;
          e.a(c, Math.sin(q * Math.PI));
          c.fillStyle = i % 3 ? "#ffdc7e" : "#ffffff";
          c.beginPath();
          c.arc(
            (x + Math.sin(q * 6 + i) * 3) * u,
            (-6 - 30 * q * (0.4 + 0.6 * e.r(i + 640)) + (i % 4 ? 0 : 30)) * u,
            (0.4 + 0.8 * e.r(i + 660)) * u,
            0,
            7,
          );
          c.fill();
        }
      }
      if (leave > 0)
        for (let i = 0; i < Math.round(W / 4); i++) {
          const v = t - 1.84 - 0.2 * e.r(i + 200),
            life = 0.32 + 0.28 * e.r(i + 220),
            q = v / life;
          if (q <= 0 || q >= 1) continue;
          const under = i % 2,
            x = (e.r(i + 240) * W + (e.r(i + 260) - 0.5) * 34 * q) * u,
            y = ((under ? 20 + 11 * e.r(i + 280) : -2 - 13 * e.r(i + 280)) - (under ? 14 : 26) * out(q)) * u,
            r = (0.6 + 1.1 * e.r(i + 300)) * u * (1 - q * 0.7);
          if (i % 3) {
            glow(c, e, x, y, r * 4, r * 4, "#ffb640", 0.7 * (1 - q));
            e.a(c, 1 - q);
            c.fillStyle = "#fff0b8";
            c.beginPath();
            c.arc(x, y, r, 0, 7);
            c.fill();
          } else spark(c, x, y, r * 1.5, 1 - q, e, "#ffffff");
        } // the plates come apart as motes of light
    },
  });

  // Healthstone. A cut green stone turns above the bar, burning inside. It cracks, bursts, and its
  // light pours in.
  add("healthstone", {
    secs: 2.1,
    room: [0.64, 0.98],
    crack: 0.78,
    edge(t, e) {
      return t < 1.18 ? e.x0 : e.x1;
    },
    move(t, e) {
      return both(
        t > 0.5 && t < this.crack ? { x: Math.sin(t * 130) * 0.8 * e.u * seg(t, 0.5, this.crack) } : {},
        kick(t, this.crack, 0.075, 0.44, 4),
      );
    },
    gem: cutGem(18, 11.4),
    draw(c, t, e) {
      const { u, x0, x1, W, span, mid, S } = place(e),
        X = clamp(mid, 12, W - 12),
        rise = back(seg(t, 0, 0.26)),
        Y = mix(9, -18, rise) + Math.sin(t * 5) * 0.8,
        size = Math.max(0.02, rise),
        s = t - this.crack,
        split = seg(t, 0.46, this.crack);
      const GEM = (this.stone ||= ramp([
        [0, "#021a06"],
        [0.25, "#0a5a16"],
        [0.5, "#1fb52c"],
        [0.72, "#7dff4a"],
        [0.9, "#e6ffb8"],
        [1, "#ffffff"],
      ]));
      if (s < 0) {
        glow(c, e, X * u, Y * u, 44 * u, 36 * u, "#6cff3a", (0.3 + 0.5 * split) * rise);
        const gem = turnGem(this.gem, t * 3.1 + 0.3, 0.32 + 0.1 * Math.sin(t * 4)),
          hit = {},
          shake = split * 0.5 * Math.sin(t * 170);
        for (let i = 0; i < 9; i++) {
          const a = (i * TAU) / 9 + t * 1.4,
            L = (20 + 26 * split * (0.6 + 0.4 * Math.sin(t * 40 + i * 4))) * u;
          c.save();
          c.translate(X * u, Y * u);
          c.rotate(a);
          e.a(c, (0.1 + 0.5 * split) * rise);
          const g = c.createLinearGradient(8 * u, 0, L, 0);
          g.addColorStop(0, "#d8ff9a");
          g.addColorStop(1, "rgba(120,255,60,0)");
          c.fillStyle = g;
          c.beginPath();
          c.moveTo(6 * u, -0.6 * u);
          c.lineTo(L, -2.6 * u);
          c.lineTo(L, 2.6 * u);
          c.lineTo(6 * u, 0.6 * u);
          c.fill();
          c.restore();
        }
        field(
          c,
          e,
          [(X - 18) * u, TOP * u, (X + 18) * u, (Y + 20) * u],
          (x, y) => {
            const px = (x - X - shake) / size,
              py = (y - Y) / size;
            if (!gemAt(gem, px, py, hit)) return 0;
            const { face, far, deep, near } = hit,
              wob = noise(px * 6 + far.x * 40 + t * 22, py * 6 + far.y * 40 + S),
              soul = ridge(noise(px * 4.4 + 9 * soft(py * 6 + t * 30, S) - face.x * 14, py * 4.4 - t * 44 + S), 5),
              inner = Math.exp(-(px * px + py * py * 0.5) / 40);
            let col = GEM(
              clamp(
                0.1 +
                  face.light * 0.34 +
                  (far.x * 0.2 - far.y * 0.16) +
                  wob * 0.24 +
                  inner * (0.22 + 0.4 * split) +
                  clamp(deep / 26) * 0.08,
              ),
            );
            col = shine(col, rgba(214, 255, 130), soul * (0.34 + 0.5 * split) * inner);
            col = shine(col, rgba(255, 255, 255), face.flash * 0.85 + clamp(1 - near * 1.5) * 0.55);
            const crack =
              split > 0
                ? clamp(1 - seam(px * 4.6 + 20, py * 4.6 + S) * (15 - 9 * split)) *
                  clamp(split * 1.7 - dist(px, py) / 22 + 0.1)
                : 0;
            return shine(col, rgba(255, 255, 226), crack * 1.2);
          },
          { bloom: 0.5 + 0.5 * split, px: 16000, key: 130, spread: 5 },
        );
      } else {
        for (let i = 0; i < 30; i++) {
          // the stone in splinters, still catching light as they turn
          const life = 0.5 + 0.5 * e.r(i + 20);
          if (s > life) continue;
          const a = e.r(i + 40) * TAU,
            sp = 40 + 110 * e.r(i + 60),
            x = X + Math.cos(a) * (4 + sp * s),
            y = Y + Math.sin(a) * (6 + sp * 0.8 * s) + 150 * s * s,
            z = 1.3 + 3.4 * Math.pow(e.r(i + 80), 2),
            turn = s * 15 * (e.r(i + 100) - 0.5) + a,
            face = Math.cos(s * 17 + i);
          c.save();
          c.translate(x * u, y * u);
          c.rotate(turn);
          c.scale(u * z, u * z);
          e.a(c, 1 - seg(s, life * 0.6, life));
          c.fillStyle = tone("#0f7a1e", "#dcffa0", face * 0.5 + 0.5);
          poly(c, [
            [-1, 0.1],
            [-0.2, -0.7],
            [1.1, -0.1],
            [0.1, 0.6],
          ]);
          c.fill();
          c.fillStyle = tone("#5ce63a", "#ffffff", clamp(-face));
          poly(c, [
            [-1, 0.1],
            [-0.2, -0.7],
            [0.15, -0.05],
          ]);
          c.fill();
          c.restore();
        }
      }
      const pour = seg(s, 0.02, 0.2) * (1 - seg(s, 0.3, 0.52)); // its light falls into the bar as something liquid
      if (pour > 0)
        field(
          c,
          e,
          [(X - 24) * u, (Y - 8) * u, (X + 24) * u, 19 * u],
          (x, y) => {
            const k = (y - Y + 8) / (27 - Y),
              w = mix(5, 17, k * k) * pour,
              q = (x - X + (soft(y * 2 - t * 100, S) - 0.5) * 7 * k) / w;
            if (Math.abs(q) > 1 || k > s / 0.13) return 0;
            return FELFIRE((1 - q * q) * (0.5 + 0.7 * noise(x * 4 + S, y * 1.6 - t * 210)) + 0.05);
          },
          { bloom: 0.7, px: 12000, key: 110 },
        );
      if (s > 0.06) {
        c.save();
        inside(c, e);
        const reach = out(seg(s, 0.07, 0.5)) * (span / 2 + 9),
          // cell() returns a byte, so every facet has one of these exact values.
          facets = (this.facets ||= Float64Array.from({ length: 256 }, (_, id) => hash(id * 2.3))),
          live = 1 - ease(seg(t, 1.35, 1.85));
        field(
          c,
          e,
          [Math.max(0, x0 - 10) * u, 0, Math.min(W, x1) * u, e.h],
          (x, y) => {
            const d = reach - Math.abs(x - mid) + (noise(x * 3, y * 4 + S) - 0.5) * 7,
              at = Math.abs(x - mid) / span;
            if (x < x0 - 0.8)
              return e.still || d < 0 ? 0 : veil(rgba(130, 255, 80), Math.exp((x - x0) / 5) * 0.6 * live);
            if (d <= 0) return 0;
            const wx = x + soft(y * 3, x * 2.4 + t * 24) * 7,
              a = noise(wx * 2.4 + (x > mid ? -1 : 1) * t * 50, y * 3.6 + S),
              facet = facets[cell(wx * 4.6, y * 4.6 + S)],
              lace = clamp(1 - seam(wx * 4.6, y * 4.6 + S) * 6);
            return settle(
              e,
              shine(
                GEM(0.22 + a * 0.3 + facet * 0.2 + Math.exp(-d / 5) * 0.45 + (1 - y / 18) * 0.1),
                rgba(200, 255, 140),
                lace * 0.4,
              ),
              x,
              y,
              ease(seg(t, 1.2 + 0.34 * at, 1.6 + 0.5 * at)),
            );
          },
          { bloom: 0.5 * live, px: 18000, key: 140, spread: 5 },
        );
        c.restore();
      }
      if (s > 0) {
        glow(c, e, X * u, Y * u, 60 * u, 40 * u, "#c8ff7a", 1 - seg(s, 0, 0.28));
        glow(c, e, X * u, Y * u, 26 * u, 24 * u, "#ffffff", 1 - seg(s, 0, 0.14));
        const f = seg(s, 0, 0.4);
        wave(c, e, X, Y, mix(8, 56, out(f)), 0.7, (1 - f) * 0.9, 3, FELFIRE, S);
        rim(c, e, "#8cf24a", 1 - ease(seg(s, 0.1, 1)), 2 * u);
        rim(c, e, "#e6ffc4", 1 - seg(s, 0.1, 0.55), 1.7 * u, 12 * u * out(seg(s, 0.1, 0.55)) + 0.01);
      }
    },
  });
})();
