// Bar effects for critical hits, one per damage school, and for Execute.
// duel-bar-fx.js explains what an effect is and holds the tools they draw with.
(() => {
  const { add, kit } = window.barFx;
  const {
    back,
    behind,
    blade,
    blend,
    bloomed,
    both,
    clamp,
    down,
    drop,
    ease,
    field,
    glow,
    HEALTH,
    inn,
    inside,
    layered,
    LOW,
    mix,
    noise,
    out,
    poly,
    ramp,
    RED,
    blood,
    rgba,
    ridge,
    rim,
    seg,
    shards,
    shine,
    slab,
    TAU,
    tone,
    TOP,
    veil,
  } = kit;

  // One hard knock that rings out in about a fifth of a second.
  const knock = (t, at, x, y, number = 0.34) => {
    const s = t - at;
    if (s < 0 || s > 0.6) return null;
    const k = Math.exp(-13 * s);
    return {
      x: x * k * Math.cos(s * 74),
      y: y * k * Math.cos(s * 61),
      number: 1 + number * Math.exp(-8 * s) * Math.min(1, s * 40),
    };
  };
  const BLOOD = ["#ff4a3d", "#d81a18", "#9c0a0d"];
  // Ballistic droplets. dir is in radians, up is negative.
  function spray(c, e, t, { n, x, y, dir, spread, speed, at = 0, seed = 0, size = 1.5, life = 0.75, pull = 420 }) {
    for (let i = 0; i < n; i++) {
      const r = e.r(seed + i),
        r2 = e.r(seed + i + 50),
        s = t - at - 0.05 * e.r(seed + i + 150);
      if (s <= 0 || s > life) continue;
      const a = dir + (r - 0.5) * spread,
        v = speed * (0.45 + 0.75 * r2) * e.u;
      const vx = Math.cos(a) * v,
        vy = Math.sin(a) * v;
      e.a(c, 1 - seg(s, life * 0.6, life));
      c.fillStyle = blood(BLOOD[i % 3]);
      drop(
        c,
        x + vx * s,
        y + vy * s + 0.5 * pull * e.u * s * s,
        vx,
        vy + pull * e.u * s,
        size * (0.42 + 1.25 * Math.pow(e.r(seed + i + 250), 2.2)) * e.u,
      );
    }
  }
  const ring = (s, x, y, number = 0, dull = 13) =>
    s < 0
      ? {}
      : {
          x: x * Math.exp(-dull * s) * Math.cos(s * 74),
          y: y * Math.exp(-dull * s) * Math.cos(s * 61),
          number: 1 + number * Math.exp(-8 * s) * Math.min(1, s * 40),
        };
  const VOIDFIRE = ramp([
    [0, "#0a0020", 0],
    [0.16, "#2a0a6e", 0.7],
    [0.4, "#6a22d8", 1],
    [0.64, "#b45cff", 1],
    [0.84, "#ecc2ff", 1],
    [1, "#ffffff", 1],
  ]);

  // Arterial Spray. The wound opens in one long gush, then drips from the bottom of the frame.
  add("hemorrhage", {
    secs: 1.4,
    edge: (t, e) => (t < 0.04 ? e.x0 : e.x1),
    cut: 0.04,
    gush: 0.5, // one tick: the health leaves in one go and the blood keeps coming while the pressure falls
    move(t, e) {
      return knock(t, this.cut, 0, 3 * e.u, 0.34);
    },
    draw(c, t, e) {
      const { x0, x1, h, u } = e,
        s0 = t - this.cut,
        right = mix(x0, x1, out(seg(s0, 0, 0.3)));
      if (right > x1 + 0.5) {
        // what is left of the lost health rushes back to the wound
        c.save();
        inside(c, e);
        c.beginPath();
        c.moveTo(x1, 0);
        for (let y = 0; y <= h + 0.1; y += h / 8)
          c.lineTo(Math.max(x1, right + Math.sin((y * 0.5) / u + t * 26) * 2.4 * u), y);
        c.lineTo(x1, h);
        c.closePath();
        e.a(c, 1);
        c.fillStyle = down(c, h, [
          [0, blood("#ee2c2c")],
          [0.5, blood("#a90c10")],
          [1, blood("#560407")],
        ]);
        c.fill();
        c.restore();
      }
      // The jet itself: every point left the wound a little later than the one ahead of it, and with less behind it.
      const force = left => mix(1, 0.34, left / this.gush),
        jet = [],
        tail = Math.max(0, s0 - this.gush);
      if (s0 > 0)
        for (let k = 0; k <= 26; k++) {
          const age = tail + k * 0.017,
            left = s0 - age;
          if (left < 0) break; // left: when this bit of blood left the wound
          const aim = -0.95 + (e.r(380) - 0.5) * 0.3 + Math.sin(left * 21) * 0.05 + 0.16 * left,
            v = 205 * force(left) * u;
          jet.push([
            x1 + Math.cos(aim) * v * age,
            h * 0.5 + Math.sin(aim) * v * age + 280 * u * age * age,
            1.3 * force(left) * (1 - seg(age, 0.13, 0.46)) * Math.min(1, 0.6 + age * 5),
          ]);
        }
      const thin = 1 - seg(s0, this.gush, this.gush + 0.3);
      if (jet.length > 1 && thin > 0)
        for (const [width, color, al] of [
          [4.6, blood("#7d070b"), 0.95],
          [3, blood("#d2191a"), 1],
          [1, "#ff8f80", 0.9],
        ]) {
          c.strokeStyle = color;
          for (let k = 1; k < jet.length; k++) {
            const z = jet[k][2] * thin;
            if (z <= 0.02) continue;
            e.a(c, al * Math.min(1, z * 2.5));
            c.lineWidth = Math.max(0.3, width * u * z);
            c.beginPath();
            c.moveTo(jet[k - 1][0], jet[k - 1][1]);
            c.lineTo(jet[k][0], jet[k][1]);
            c.stroke();
          }
        }
      // The first burst throws the most; after that the drops come steadily, fewer and slower, with no second pulse.
      const drops = 16 + 22 * e.pow;
      spray(c, e, t, {
        n: Math.round(drops),
        x: x1,
        y: h * 0.5,
        dir: -0.9,
        spread: 1.05,
        speed: 225,
        at: this.cut,
        seed: 0,
        size: 1.9,
        life: 0.8,
        pull: 560,
      });
      for (let i = 1; i < 10; i++)
        spray(c, e, t, {
          n: Math.round(drops * mix(0.2, 0.1, i / 9)),
          x: x1,
          y: h * 0.5,
          dir: -0.9,
          spread: 1.05,
          speed: 225 * force(i * 0.05),
          at: this.cut + i * 0.05,
          seed: 100 + 11 * i,
          size: 1.9,
          life: 0.8,
          pull: 560,
        });
      glow(
        c,
        e,
        x1,
        h / 2,
        16 * u,
        15 * u,
        "#ff3a2a",
        0.85 * seg(t, this.cut, this.cut + 0.03) * (1 - ease(seg(s0, 0.03, 0.55))),
      );
      for (let i = 0; i < 6; i++) {
        // slow drips under the frame
        const s = t - 0.3 - 0.34 * e.r(i + 400),
          x = clamp(x1 + (e.r(i + 410) * 44 - 9) * u, 2, e.w - 2);
        if (s < 0) continue;
        const long = (7 + 13 * e.r(i + 420)) * u * out(seg(s, 0, 0.5)),
          a = 1 - ease(seg(t, 1.02, 1.38)),
          z = (1 + 0.6 * e.r(i + 430)) * u;
        e.a(c, a);
        c.fillStyle = blood("#a80d10");
        c.beginPath();
        c.moveTo(x - z, h + 0.5);
        c.quadraticCurveTo(x - z * 0.4, h + long * 0.5, x - z * 0.8, h + long);
        c.arc(x, h + long, z, Math.PI, 0, true);
        c.quadraticCurveTo(x + z * 0.4, h + long * 0.5, x + z, h + 0.5);
        c.fill();
        e.a(c, a * 0.7);
        c.fillStyle = "#ff8577";
        c.fillRect(x - z * 0.5, h + long - z * 0.3, z * 0.5, z * 0.7);
      }
      e.a(c, 0.5 * (1 - seg(t, 0.04, 0.14)) * seg(t, 0.02, 0.04));
      c.fillStyle = "#ffdccf";
      c.fillRect(0, 0, e.w, h);
      if (t >= 0.04) rim(c, e, "#ff5340", 1 - seg(t, 0.1, 0.6), 1.8 * u);
    },
  });

  // Funeral Pyre. A fireball slams into the bar and the lost health goes up in flames above the
  // frame.
  add("pyre", {
    secs: 1.25,
    edge: (t, e) => (t < 0.11 ? e.x0 : e.x1),
    move: (t, e) => knock(t, 0.11, -4 * e.u, 2 * e.u, 0.36),
    draw(c, t, e) {
      const { x0, x1, v0, h, u } = e,
        Y = h * 0.5,
        s = Math.max(0, t - 0.11);
      if (s > 0) {
        const burn = seg(s, 0, 0.3);
        slab(
          c,
          e,
          x1,
          x0,
          [
            [0, tone("#ff7a30", "#2a0b05", burn)],
            [0.55, tone("#e2300c", "#170503", burn)],
            [1, tone("#a01002", "#0a0201", burn)],
          ],
          1 - ease(seg(s, 0.45, 0.85)),
        );
        // One sheet of fire. Folded sine waves meet in points, which is what tongues of
        // flame look like, and each color is the same sheet burning lower.
        const reach = Math.max(v0 - x1, 24 * u),
          power = out(seg(s, 0, 0.12)) * (1 - ease(seg(s, 0.3, 0.92))) * (0.68 + 0.45 * e.pow);
        const fold = (x, k, speed, n) =>
          Math.pow(
            1 -
              Math.abs(
                Math.sin((x / u + 13 * Math.sin((x / u) * 0.047 + e.r(n + 9) * 6)) * k + t * speed + e.r(n) * 6),
              ),
            1.7,
          );
        for (const [level, color] of [
          [1, "#8e1503"],
          [0.8, "#d93a06"],
          [0.58, "#ff8414"],
          [0.36, "#ffcf55"],
          [0.17, "#fff6d0"],
        ]) {
          e.a(c, level === 1 ? 0.85 : 0.96);
          c.fillStyle = color;
          c.beginPath();
          c.moveTo(x1 - 2 * u, h);
          for (let x = x1 - 2 * u; x <= x1 + reach + 2 * u; x += 2) {
            const p = (x - x1) / reach,
              side = ease((p + 0.06) * 9) * ease((1.06 - p) * 7);
            const tongue =
              7 +
              (15 + 11 * Math.sin((x / u) * 0.13 + t * 2 + e.r(504) * 6)) * fold(x, 0.105, 3.6, 501) +
              13 * fold(x, 0.19, -5.2, 502) +
              5 * fold(x, 0.47, 9, 503);
            c.lineTo(
              x + Math.sin(t * 9 + x * 0.1) * 1.5 * u * level,
              h - Math.max(0, tongue * level - 3 * (1 - level)) * u * power * side,
            );
          }
          c.lineTo(x1 + reach + 2 * u, h);
          c.closePath();
          c.fill();
        }
        for (let i = 0; i < Math.round(8 + 12 * e.pow); i++) {
          const q = seg(s, 0.04 + 0.35 * e.r(i + 540), 0.45 + 0.55 * e.r(i + 540));
          if (q <= 0 || q >= 1) continue;
          const z = (1 + 1.2 * e.r(i + 560)) * u * (1 - q * 0.5);
          e.a(c, 1 - q * q);
          c.fillStyle = q < 0.35 ? "#ffdf8a" : q < 0.7 ? "#ff7a1c" : "#9c2c0a";
          c.fillRect(
            x1 + e.r(i + 550) * reach + Math.sin(q * 7 + i) * 5 * u,
            h * 0.6 - q * (26 + 18 * e.r(i + 570)) * u,
            z,
            z,
          );
        }
        glow(c, e, x1 + 4 * u, Y, 40 * u, 30 * u, "#ffb040", 1 - seg(s, 0, 0.24));
        glow(c, e, x1 + 4 * u, Y, 20 * u, 17 * u, "#fff6d8", 1 - seg(s, 0, 0.14));
        rim(c, e, "#ff8a2a", 1 - ease(seg(s, 0.1, 0.8)), 1.8 * u);
      } else {
        const p = inn(0.35 + (0.65 * t) / 0.11),
          from = Math.min(e.w + 22 * u, x1 + 95 * u),
          X = mix(from, x1, p),
          Z = mix(-12 * u, Y, p);
        const dx = (from - x1) * 0.42,
          dy = (-12 * u - Y) * 0.42;
        glow(c, e, X, Z, 17 * u, 15 * u, "#ff7a1c", 0.9);
        for (const [width, color] of [
          [6, "#d2380a"],
          [4, "#ff9c2c"],
          [2, "#fff2bf"],
        ]) {
          e.a(c, 0.95);
          c.fillStyle = color;
          c.beginPath();
          c.arc(X, Z, width * u, Math.PI * 0.55, Math.PI * 1.45);
          c.lineTo(X + (dx * width) / 6, Z + (dy * width) / 6);
          c.fill();
        }
      }
    },
  });

  // Deep Freeze. Ice erupts through the frame and locks the bar solid. One held breath, then it
  // all shatters.
  add("deepfreeze", {
    secs: 1.65,
    cold: 0.15,
    shatter: 0.78,
    // one tick: the ice comes and cracks without a knock, only the shattering lands
    move(t, e) {
      return ring(t - this.shatter, 3 * e.u, 5 * e.u, 0.46);
    },
    grow(e) {
      // spikes in units of u, along the top and the bottom edge of the frozen piece
      const list = [],
        from = e.x1 / e.u - 3,
        to = Math.max(e.x0, e.x1 + 26 * e.u) / e.u + 3,
        wide = to - from,
        n = clamp(Math.round(wide / 6.2), 5, 20);
      for (const side of [-1, 1])
        for (let i = 0; i < n; i++) {
          const k = list.length,
            p = (i + 0.5) / n,
            arch = Math.sin(p * Math.PI),
            tall = (6 + 27 * arch * Math.pow(e.r(k), 1.4) + 9 * arch + 3 * e.r(k + 40)) * (side < 0 ? 1 : 0.84);
          list.push({
            side,
            x: from + p * wide + (e.r(k + 80) - 0.5) * 4,
            lean: (p - 0.5) * 1.25 + (e.r(k + 120) - 0.5) * 0.5,
            tall: Math.min(tall, 34),
            wide: 4.4 + 2.6 * e.r(k + 160) + tall * 0.17,
            late: Math.abs(p - 0.1) * 0.1 + 0.03 * e.r(k + 200),
            k,
          });
        }
      return list.sort((a, b) => b.tall - a.tall);
    },
    spike(c, u, s, long, a, e, lit, cut = 0) {
      // cut keeps only the upper or the lower half once it breaks
      const L = long * u,
        W = (s.wide / 2) * u,
        facets = [
          [
            [
              [-W, 0],
              [-W * 0.86, L * 0.5],
              [-W * 0.3, L * 0.84],
              [0, L],
              [W * 0.12, L * 0.62],
              [W * 0.2, 0],
            ],
            lit ? "#ffffff" : "#d9fbff",
          ],
          [
            [
              [W * 0.2, 0],
              [W * 0.12, L * 0.62],
              [0, L],
              [W * 0.5, L * 0.72],
              [W, L * 0.36],
              [W, 0],
            ],
            lit ? "#d8fbff" : "#3fa6cf",
          ],
        ];
      if (cut) {
        // broken halves tumble fast, so two flat facets are enough and far cheaper
        const [pale, dark] =
          cut > 0
            ? [
                [
                  [-W * 0.86, L * 0.48],
                  [-W * 0.3, L * 0.84],
                  [0, L],
                  [W * 0.1, L * 0.52],
                ],
                [
                  [W * 0.1, L * 0.52],
                  [0, L],
                  [W * 0.5, L * 0.72],
                  [W * 0.8, L * 0.46],
                ],
              ]
            : [
                [
                  [-W, 0],
                  [-W * 0.86, L * 0.5],
                  [W * 0.1, L * 0.44],
                  [W * 0.2, 0],
                ],
                [
                  [W * 0.2, 0],
                  [W * 0.1, L * 0.44],
                  [W * 0.8, L * 0.5],
                  [W, 0],
                ],
              ];
        e.a(c, a);
        c.fillStyle = facets[0][1];
        poly(c, pale);
        c.fill();
        c.fillStyle = facets[1][1];
        poly(c, dark);
        c.fill();
        return;
      }
      e.a(c, a);
      c.fillStyle = "#0f3f5c";
      poly(c, [
        [-W - 0.8 * u, 0],
        [-W * 0.86 - 0.8 * u, L * 0.5],
        [0, L + 1.6 * u],
        [W + 0.8 * u, L * 0.36],
        [W + 0.8 * u, 0],
      ]);
      c.fill();
      for (const [pts, color] of facets) {
        c.fillStyle = color;
        poly(c, pts);
        c.fill();
      }
      e.a(c, a * 0.85);
      c.fillStyle = "#80f4ff";
      poly(c, [
        [-W * 0.5, 0],
        [-W * 0.42, L * 0.45],
        [W * 0.12, L * 0.62],
        [W * 0.2, 0],
      ]);
      c.fill();
      e.a(c, a);
      c.strokeStyle = "#ffffff";
      c.lineWidth = 0.6 * u;
      c.beginPath();
      c.moveTo(W * 0.2, 0);
      c.lineTo(W * 0.12, L * 0.62);
      c.lineTo(0, L);
      c.stroke();
    },
    draw(c, t, e) {
      const { x0, x1, cw, w, h, u } = e,
        spikes = e.memo.ice || (e.memo.ice = this.grow(e)),
        s = t - this.shatter,
        right = Math.max(x0, x1 + 26 * u),
        mid = (x1 + right) / 2;
      const cold = ease(seg(t, 0.0, 0.16)),
        gone = s > 0 ? 1 - ease(seg(s, 0.25, 0.8)) : 1;
      glow(
        c,
        e,
        mid,
        h / 2,
        (right - x1) * 0.6 + 34 * u,
        38 * u,
        "#5fd8ff",
        s < 0 ? 0.42 * cold : 0.75 * (1 - seg(s, 0, 0.5)),
      );
      c.save();
      behind(c, e); // everything that erupts comes from behind the frame
      for (const k of spikes) {
        const up = back(seg(t, this.cold - 0.02 + k.late, this.cold + 0.1 + k.late));
        if (up <= 0) continue;
        const px = k.x * u,
          py = k.side < 0 ? 1.5 * u : h - 1.5 * u,
          turn = k.side < 0 ? Math.PI + k.lean : -k.lean;
        const gleam = Math.abs(((t - 0.34) / 0.3) * (right - x1 + 40 * u) + x1 - 20 * u - px) < 6 * u;
        if (s <= 0) {
          c.save();
          c.translate(px, py);
          c.rotate(turn);
          this.spike(c, u, k, k.tall * up, 1, e, gleam);
          c.restore();
          continue;
        }
        const fade = 1 - ease(seg(s, 0.16, 0.46 + 0.2 * e.r(k.k + 240)));
        if (fade <= 0) continue;
        for (const half of [1, -1]) {
          // snapped in two, the tip flies furthest
          const a = turn + Math.PI / 2 + (e.r(k.k * 2 + half + 280) - 0.5) * 0.9,
            v = (half > 0 ? 150 : 70) * (0.6 + 0.8 * e.r(k.k + 320)) * u,
            d = s * Math.exp(-1.2 * s);
          c.save();
          c.translate(px + Math.cos(a) * v * d, py + Math.sin(a) * v * d + 150 * u * s * s);
          c.rotate(turn + (e.r(k.k * 3 + half + 360) - 0.5) * 11 * s);
          this.spike(c, u, k, k.tall, fade, e, s < 0.06, half);
          c.restore();
        }
      }
      c.restore();
      c.save();
      inside(c, e);
      if (s < 0) {
        // the health is still there, locked under the ice
        slab(c, e, x1, x0);
        slab(
          c,
          e,
          x1,
          x0,
          [
            [0, "#d8ffff"],
            [0.45, "#5cecff"],
            [1, "#0f7fc0"],
          ],
          0.8 * cold,
        );
        e.a(c, 0.24 * cold);
        c.fillStyle = "#8ff2ff";
        c.fillRect(0, 0, w, h);
        c.beginPath(); // the cracks creep on without a pause until it gives
        for (let i = 0; i < 9; i++) {
          const run = seg(t, 0.32 + 0.035 * i, 0.5 + 0.035 * i) * 4;
          if (run <= 0) continue;
          let x = x1 + ((i + e.r(i)) / 9) * Math.max(cw, 20 * u),
            y = i % 2 ? h : 0;
          c.moveTo(x, y);
          for (let j = 0; j < run; j++) {
            const k = Math.min(1, run - j);
            x += (e.r(i * 5 + j + 20) - 0.5) * 11 * u * k;
            y += (i % 2 ? -1 : 1) * h * 0.29 * k;
            c.lineTo(x, y);
          }
        }
        e.a(c, 1);
        c.strokeStyle = "#ffffff";
        c.lineWidth = 0.85 * u;
        c.stroke();
        const wipe = mix(x1 - 20 * u, right + 20 * u, seg(t, 0.34, 0.62));
        if (t > 0.34 && t < 0.62) {
          e.a(c, 0.7);
          c.fillStyle = "#ffffff";
          poly(c, [
            [wipe, 0],
            [wipe + 7 * u, 0],
            [wipe + 1 * u, h],
            [wipe - 6 * u, h],
          ]);
          c.fill();
        }
      }
      c.restore();
      if (s >= 0) {
        const red = down(c, h, RED),
          ice = down(c, h, [
            [0, "#f4ffff"],
            [0.5, "#8ff1ff"],
            [1, "#2c8fbc"],
          ]);
        for (const p of e.memo.bits || (e.memo.bits = shards(e, 9 * u, 2))) {
          const v = Math.max(0, s - 0.02 * p.r),
            a = 1 - seg(v, 0.34, 0.7);
          if (a <= 0) continue;
          const g = Math.atan2(p.y - h / 2, (p.x - mid) * 0.5) + (p.r - 0.5),
            sp = (50 + 110 * p.s) * u;
          c.save();
          c.translate(Math.cos(g) * sp * v, Math.sin(g) * sp * v - 25 * u * v + 260 * u * v * v);
          c.translate(p.x, p.y);
          c.rotate((p.s - 0.5) * 15 * v);
          c.scale(1.15, 1.15);
          c.translate(-p.x, -p.y);
          poly(c, p.tri);
          e.a(c, a);
          c.fillStyle = red;
          c.fill();
          e.a(c, a * (p.lit > 0.5 ? 0.88 : 0.45));
          c.fillStyle = ice;
          c.fill();
          e.a(c, a);
          c.strokeStyle = "#f2ffff";
          c.lineWidth = 0.7 * u;
          c.stroke();
          c.restore();
        }
        const q = seg(s, 0, 0.34);
        if (q < 1) {
          e.a(c, 1 - q);
          c.strokeStyle = "#e8feff";
          c.lineWidth = mix(3.4, 0.5, q) * u;
          c.beginPath();
          c.ellipse(mid, h / 2, mix(16, ((right - x1) / u) * 0.5 + 44, out(q)) * u, mix(8, 34, out(q)) * u, 0, 0, 7);
          c.stroke();
        }
        glow(c, e, mid, h / 2, 60 * u, 40 * u, "#d8fbff", 1 - seg(s, 0, 0.2));
        e.a(c, 0.9 * (1 - seg(s, 0, 0.08)));
        c.fillStyle = "#ffffff";
        c.fillRect(x1, 0, right - x1, h);
        for (let i = 0; i < 22; i++) {
          // snow is the last thing left
          const life = 0.5 + 0.35 * e.r(i + 400),
            f = s / life;
          if (f >= 1) continue;
          const g = e.r(i + 430) * 6.283,
            d = (10 + 34 * e.r(i + 460)) * u * out(Math.min(1, f * 1.8)),
            x = mid + Math.cos(g) * d * 1.7 + Math.sin(s * 7 + i) * 2 * u,
            y = h / 2 + Math.sin(g) * d * 0.75 + 16 * u * s * s,
            r = (1 + 1.4 * e.r(i + 490)) * u;
          e.a(c, (1 - f) * 0.95);
          c.strokeStyle = "#ffffff";
          c.lineWidth = 0.55 * u;
          c.beginPath();
          for (let k = 0; k < 3; k++) {
            const b = (k * Math.PI) / 3 + i + s * 2;
            c.moveTo(x - Math.cos(b) * r, y - Math.sin(b) * r);
            c.lineTo(x + Math.cos(b) * r, y + Math.sin(b) * r);
          }
          c.stroke();
        }
        for (let i = 0; i < 5; i++) {
          const f = seg(s, 0.05 * i, 0.6 + 0.05 * i);
          if (f > 0 && f < 1)
            glow(
              c,
              e,
              mix(x1, right, (i + 0.5) / 5) + (i - 2) * 9 * u * f,
              h + (4 + 12 * f) * u,
              (15 + 10 * f) * u,
              8 * u,
              "#bdf4ff",
              0.4 * Math.sin(f * Math.PI),
            );
        }
      }
      // Rime along the whole frame: it runs out from the wound, and melts last.
      const run = out(seg(t, 0.02, 0.24)),
        teeth = Math.round(w / (3.4 * u));
      c.beginPath();
      for (let i = 0; i < teeth; i++)
        for (const y of [-0.5, h + 0.5]) {
          const x = ((i + 0.5) / teeth) * w,
            far = Math.abs(x - mid) / w;
          if (far > run) continue;
          const tall = (1.2 + 2.6 * e.r(i + (y > 0 ? 600 : 540))) * u * Math.min(1, (run - far) * 6) * gone;
          c.moveTo(x - 1.5 * u, y);
          c.lineTo(x + (e.r(i + 660) - 0.5) * 2 * u, y + (y > 0 ? tall : -tall));
          c.lineTo(x + 1.5 * u, y);
        }
      e.a(c, gone);
      c.fillStyle = "#dcfbff";
      c.fill();
      rim(c, e, "#a9f4ff", (s < 0 ? cold : 1) * gone, 1.5 * u);
      if (s > 0) rim(c, e, "#e8feff", 1 - seg(s, 0, 0.4), 2 * u, 9 * u * out(seg(s, 0, 0.4)) + 0.01);
    },
  });

  // Stormsplitter. Three bolts of Nature's green land as one strike, so it can't be mistaken for
  // frost.
  add("stormsplitter", {
    secs: 1.35,
    edge: (t, e) => (t < 0.24 ? e.x0 : e.x1),
    move: (t, e) => ring(t - 0.24, 2 * e.u, 5 * e.u, 0.42, 16),
    // A jagged path between two points, the same one for the same seed.
    path(e, ax, ay, bx, by, seed, rough, steps = 9) {
      const pts = [],
        nx = -(by - ay),
        ny = bx - ax,
        d = Math.hypot(nx, ny) || 1;
      for (let k = 0; k <= steps; k++) {
        const p = k / steps,
          off = k === 0 || k === steps ? 0 : (e.r(seed + k) - 0.5) * rough * (0.6 + 0.8 * Math.sin(p * Math.PI));
        pts.push([mix(ax, bx, p) + (nx / d) * off, mix(ay, by, p) + (ny / d) * off]);
      }
      return pts;
    },
    arc(c, e, pts, a, width, colors = ["#1fbf2e", "#8dff8a", "#ffffff"]) {
      layered(
        c,
        e,
        a,
        e.u,
        [
          [width * 4, colors[0], 0.3],
          [width * 2, colors[1], 0.85],
          [width * 0.9, colors[2]],
        ],
        () => {
          c.beginPath();
          pts.forEach(([x, y], k) => (k ? c.lineTo(x, y) : c.moveTo(x, y)));
        },
      );
    },
    draw(c, t, e) {
      const { x0, x1, cw, w, h, u } = e,
        sky = -36 * u,
        X = x1 + Math.min(4 * u, cw / 2),
        top = X + (e.r(1) - 0.3) * 34 * u,
        s = t - 0.24;
      if (s < 0) {
        // charge
        const q = seg(t, 0, 0.22);
        e.a(c, 0.4 * ease(q));
        c.fillStyle = "#04140a";
        c.fillRect(0, 0, w, h);
        for (let i = 0; i < 16; i++) {
          const p = (t * 2.6 + e.r(i)) % 1;
          e.a(c, q * Math.sin(p * Math.PI));
          c.fillStyle = i % 3 ? "#8dff8a" : "#ffffff";
          c.fillRect(X + (e.r(i + 20) - 0.5) * 74 * u * (1 - p * 0.7), mix(h, -28 * u, p), 1.1 * u, 2.6 * u);
        }
        const lead = this.path(e, top, sky, X, h * 0.4, 900, 13 * u, 12),
          k = Math.floor(ease(seg(t, 0.06, 0.23)) * 12) + 1;
        this.arc(c, e, lead.slice(0, k + 1), 0.55, 0.55);
        if (lead[k]) glow(c, e, lead[k][0], lead[k][1], 6 * u, 6 * u, "#9cff9a", 0.8);
        glow(c, e, top, sky, 40 * u, 15 * u, "#3fe04a", 0.75 * q);
        rim(c, e, "#6dff5a", q * (0.5 + 0.5 * Math.sin(t * 110)), 1.4 * u);
        return;
      }
      // The lost health turns to plasma, then flickers out.
      const flick = Math.exp(-7 * s);
      const left = 1 - ease(seg(t, 0.5, 0.74));
      c.save();
      inside(c, e);
      slab(
        c,
        e,
        x1,
        x0,
        [
          [0, tone(blood("#ff5a4a"), "#f4fff0", flick)],
          [0.5, tone(blood("#a80c10"), "#ccffc0", flick)],
          [1, tone(blood("#4a0205"), "#6cf068", flick)],
        ],
        left * (0.45 + 0.55 * flick),
      );
      e.a(c, 0.8 * flick);
      c.fillStyle = "#e2ffd8";
      c.fillRect(0, 0, x1, h);
      const beat = Math.floor(t * 26);
      if (left > 0)
        for (let i = 0; i < 2 + Math.round(e.pow * 2); i++)
          this.arc(
            c,
            e,
            this.path(
              e,
              x1,
              h * e.r(beat * 7 + i),
              Math.max(x0, x1 + 9 * u),
              h * e.r(beat * 7 + i + 90),
              1000 + beat * 13 + i * 40,
              h * 1.1,
              clamp(Math.round(cw / (8 * u)), 3, 14),
            ),
            left * (0.5 + 0.5 * flick),
            0.55,
          );
      c.restore();
      for (let i = 0; i < 3; i++) {
        // three bolts land as one strike
        const a = 1 - seg(s, 0.05, 0.17);
        if (a <= 0) break;
        const seed = 1300 + i * 60,
          from = top + (i - 1) * 13 * u * (i ? 1 : 0),
          main = this.path(e, from, sky, X, h * 0.55, seed, [11, 15, 13][i] * u, 11);
        this.arc(c, e, main, a, [2.3, 1.5, 1][i]);
        for (let b = 0; b < 3 - i; b++) {
          const [bx, by] = main[3 + b * 2],
            way = e.r(seed + 40 + b) > 0.5 ? 1 : -1;
          this.arc(
            c,
            e,
            this.path(
              e,
              bx,
              by,
              bx + way * (14 + 12 * e.r(seed + b + 50)) * u,
              by + 15 * u,
              seed + 70 + b * 9,
              11 * u,
              5,
            ),
            a * 0.75,
            0.7,
          );
        }
        glow(c, e, X, h / 2, 46 * u, 32 * u, "#a4ff98", a * [0.95, 0.6, 0.5][i]);
        glow(c, e, X, h / 2, 17 * u, 15 * u, "#ffffff", a);
      }
      // Current runs out along the frame from where it landed.
      const run = out(seg(s, 0, 0.5)) * w,
        live = 1 - seg(s, 0.22, 0.6);
      if (live > 0)
        for (const way of [-1, 1])
          for (const y of [-1, h + 1]) {
            const a = clamp(X + way * run, 0, w),
              b = clamp(X + way * (run - 46 * u) * (run > 46 * u ? 1 : 0), 0, w);
            if (Math.abs(a - b) > 3)
              this.arc(c, e, this.path(e, b, y, a, y, 1600 + beat * 11 + way + (y > 0 ? 5 : 0), 7 * u, 8), live, 0.7);
          }
      rim(c, e, "#baffae", Math.max(flick, 0.7 * (1 - seg(s, 0.3, 1))), 1.8 * u);
      for (let i = 0; i < Math.round(9 + 9 * e.pow); i++) {
        // sparks shed by the frame
        const v = s - 0.05 - 0.4 * e.r(i + 40),
          life = 0.3 + 0.3 * e.r(i + 50);
        if (v <= 0 || v > life) continue;
        e.a(c, 1 - v / life);
        c.fillStyle = i % 2 ? "#d4ffc8" : "#7dff6a";
        const vx = (e.r(i + 60) - 0.5) * 90 * u;
        drop(
          c,
          clamp(X + (e.r(i + 70) - 0.4) * 90 * u, 0, w) + vx * v,
          h + 30 * u * v + 200 * u * v * v,
          vx,
          60 + 400 * v,
          0.9 * u,
        );
      }
      for (let i = 0; i < 5; i++) {
        const q = seg(s, 0.3 + 0.08 * i, 0.85 + 0.06 * i);
        if (q > 0 && q < 1)
          glow(
            c,
            e,
            X + (i - 2) * 5 * u + Math.sin(q * 5 + i) * 4 * u,
            h * 0.3 - q * 30 * u,
            (6 + 9 * q) * u,
            (5 + 7 * q) * u,
            "#7d8496",
            0.3 * Math.sin(q * Math.PI),
          );
      }
      e.a(c, 1 - seg(s, 0.25, 0.95));
      c.fillStyle = tone("#ffffff", "#4fe04a", seg(s, 0, 0.4));
      c.fillRect(x1 - 1.2 * u, 0, 1.7 * u, h);
    },
  });

  // Void Rift. A black hole tears open. Its disc bends the light, the health spirals in, then it
  // collapses and detonates.
  add("voidrift", {
    secs: 1.9,
    fall: 1.0,
    edge: (t, e) => (t < 0.16 ? e.x0 : e.x1),
    move(t, e) {
      const pull = seg(t, 0.16, 1);
      return both(
        { x: t < 1 ? Math.sin(t * 118) * 1.5 * pull * e.u : 0, y: t < 1 ? Math.cos(t * 97) * 0.9 * pull * e.u : 0 },
        ring(t - this.fall, 4.5 * e.u, 4.5 * e.u, 0.5),
      );
    },
    draw(c, t, e) {
      const { u, w } = e,
        x1 = e.x1 / u,
        x0 = e.x0 / u,
        W = w / u,
        X = clamp((x1 + x0) / 2, 16, W - 16),
        Y = 9,
        s = t - this.fall;
      const open = back(seg(t, 0.02, 0.3)) * (1 - inn(seg(t, 0.84, this.fall))),
        R = 10.2 * open,
        S = e.r(1) * 256,
        spin = t * 2.4 + 2.2 * t * t;
      if (s < 0) {
        const far = Math.max(X - x1, x0 - X) + 12,
          K = far * far * 1.15 * Math.pow(seg(t, 0.16, 0.9), 1.7),
          lean = -0.3,
          cs = Math.cos(lean),
          sn = Math.sin(lean),
          bright = 0.75 + 0.5 * seg(t, 0.5, 0.95);
        const l = Math.max(-37, X - 52),
          r = Math.min(W + 37, X + 52),
          grid = (e.memo.disc ||= { stride: 4 }),
          pull = seg(t, 0.2, 0.5);
        const band = (q, a) => {
          if (q < 1.4 || q > 4.7) return 0;
          const streak = 0.35 + 0.95 * noise(a * 40.74 + (spin * 150) / Math.pow(q, 1.2) + S, q * 34),
            body = Math.sin(clamp((q - 1.4) / 3.3) ** 0.55 * Math.PI);
          return streak * body * (1.1 - 0.5 * Math.cos(a)) * bright;
        };
        field(
          c,
          e,
          [l * u, TOP * u, r * u, LOW * u],
          (x, y, index) => {
            const dx = x - X,
              dy = y - Y,
              r2 = dx * dx + dy * dy,
              r = Math.sqrt(r2) + 0.001,
              i = index * 4, values = grid.values;
            // The disc spins and changes radius, but its centre and tilt stay fixed.
            const py = -dx * sn + dy * cs;
            if (grid.fresh) {
              const px = dx * cs + dy * sn;
              values[i] = Math.atan2(dy, dx);
              values[i + 1] = values[i] * 40.74 + Math.log(r) * 60;
              values[i + 2] = Math.atan2(py * 4, px);
              values[i + 3] = Math.sqrt(px * px + py * py * 17);
            }
            let col = 0;
            if (t > 0.16) {
              // the health, carried by a whirlpool with a drain: every point is traced back to where it started
              const from = Math.sqrt(r2 + K),
                a = values[i] + 1.15 * Math.log(from / r),
                sx = X + Math.cos(a) * from,
                sy = Y + Math.sin(a) * from;
              if (sx > x1 && sx < x0 && sy > 0 && sy < 18) {
                const near = clamp(1.5 - r / 17);
                col = blend(
                  HEALTH(sy / 18),
                  VOIDFIRE(0.5 + 0.4 * noise(a * 40.74, from * 5)),
                  near * 0.85 * pull,
                );
                col = veil(col, Math.min(1, Math.min(sy, 18 - sy) * 1.4 + 0.25));
              }
            }
            if (R < 0.3) return col;
            const rr = r / R, front = py > 0;
            if (rr < 1.02) col = rgba(1, 0, 4, 255); // nothing comes back from here
            else {
              const haze = Math.exp(-(rr - 1) * 0.62) * noise(values[i + 1] - spin * 90, r * 2 + S);
              if (haze > 0.1) col = shine(col, VOIDFIRE(haze * 0.62), 0.8);
            }
            if (rr > 1 && rr < 2.3) {
              const arc = band(1.45 + (rr - 1.06) * 3.1, values[i]) * Math.exp(-(rr - 1.06) * 1.5);
              col = shine(col, VOIDFIRE(arc * 1.05));
            } // the far side of the disc, bent over the top
            const edge = Math.exp(-Math.pow((rr - 1.07) * 13, 2));
            if (edge > 0.02) col = shine(col, rgba(255, 238, 255), edge * bright);
            if (front || rr > 1.02) {
              const v = band(values[i + 3] / R, values[i + 2]) * (front ? 1 : 0.75);
              if (v > 0.03) col = shine(col, VOIDFIRE(v));
            }
            return col;
          },
          { bloom: 0.75, spread: 5, px: 30000, feather: 7, grid },
        );
        if (t < 0.2) {
          const q = seg(t, 0, 0.2);
          bloomed(c, e, [(X - 30) * u, TOP * u, (X + 30) * u, LOW * u], 1, g => {
            g.globalAlpha = 1 - q;
            g.strokeStyle = "#f3dcff";
            g.lineWidth = 1.2 * u;
            g.beginPath();
            for (let i = 0; i < 9; i++)
              g.lineTo((X + (e.r(i + 9) - 0.5) * 9 * (i % 8 ? 1 : 0)) * u, mix(-16, 34, i / 8) * u);
            g.stroke();
          });
        }
        for (let i = 0; i < 26; i++) {
          const q = (t * (1.2 + e.r(i)) + e.r(i + 30)) % 1,
            a = e.r(i + 60) * TAU + 2.2 * q * q * 3,
            d = (46 * (1 - q) + 5) * u,
            on = open * Math.sin(q * Math.PI);
          e.a(c, on * 0.8);
          c.strokeStyle = i % 3 ? "#c08aff" : "#ffffff";
          c.lineWidth = 0.7 * u;
          c.beginPath();
          c.arc(X * u, Y * u, d, a, a + 0.1 + 0.25 * q);
          c.stroke();
        }
        return;
      }
      e.memo.disc = null;
      const f = seg(s, 0, 0.5),
        B = out(f) * 47;
      field(
        c,
        e,
        [Math.max(-37, X - 58) * u, TOP * u, Math.min(W + 37, X + 58) * u, LOW * u],
        (x, y) => {
          // the shell of the blast
          const dx = x - X,
            dy = (y - Y) * 1.35,
            r = Math.sqrt(dx * dx + dy * dy) + 0.01,
            a = Math.atan2(dy, dx) * 40.74,
            n = noise(a * 2, r * 2 - s * 90 + S),
            d = (r - B) / (3 + 9 * f);
          return VOIDFIRE(
            Math.exp(-d * d) * (0.45 + 0.9 * n) * (1 - f) * 1.15 +
              clamp(1 - r / (24 * (1 - f) + 0.1)) * (1 - f) * (1.2 - f) * (0.5 + n * 0.7),
          );
        },
        { bloom: 0.9, px: 26000, a: 1 - ease(seg(s, 0.22, 0.46)), feather: 8 },
      );
      const flash = 1 - seg(s, 0, 0.2);
      glow(c, e, X * u, Y * u, 70 * u * (0.5 + s * 3), 9 * u, "#e9c8ff", flash);
      glow(c, e, X * u, Y * u, 34 * u, 34 * u, "#ffffff", flash);
      c.save();
      inside(c, e); // a torn seam stays in the air and closes
      const heal = 1 - ease(seg(s, 0.2, 0.8));
      field(
        c,
        e,
        [(X - 30) * u, 0, (X + 30) * u, e.h],
        (x, y) => {
          const v = ridge(noise(x * 3.2 + S, y * 4 - t * 22), 9) * clamp(1 - Math.abs(x - X) / (30 * heal + 0.1));
          return VOIDFIRE(v * 1.3 * heal);
        },
        { bloom: 0.7, px: 9000 },
      );
      c.restore();
      for (let i = 0; i < 34; i++) {
        const life = 0.35 + 0.5 * e.r(i + 100),
          q = s / life;
        if (q >= 1) continue;
        const a = e.r(i + 130) * TAU,
          d = (8 + 58 * e.r(i + 160)) * out(q),
          len = 7 * (1 - q) * (0.4 + e.r(i + 190)),
          k = Math.sin(a) * 0.62;
        e.a(c, 1 - q);
        c.strokeStyle = i % 3 ? "#b878ff" : "#ffffff";
        c.lineWidth = (1.5 - q) * u;
        c.beginPath();
        c.moveTo((X + Math.cos(a) * d) * u, (Y + k * d) * u);
        c.lineTo((X + Math.cos(a) * (d + len)) * u, (Y + k * (d + len)) * u);
        c.stroke();
      }
      rim(c, e, "#c79aff", 1 - ease(seg(s, 0, 0.7)), 2.1 * u);
      rim(c, e, "#efdcff", 1 - seg(s, 0, 0.4), 1.8 * u, 11 * u * out(seg(s, 0, 0.4)) + 0.01);
    },
  });

  // Verdict. A great sword of light falls from above, runs the bar through, and burns outwards
  // from the blade.
  add("verdict", {
    secs: 1.65,
    land: 0.24,
    move(t, e) {
      const s = t - this.land;
      return both(ring(s, 1.4 * e.u, 0, 0.46), { y: s < 0 ? 0 : 7 * e.u * Math.exp(-9 * s) * Math.cos(s * 26) });
    },
    edge(t, e) {
      return t < this.land ? e.x0 : e.x1;
    },
    sword(c, e, u, a, hot) {
      // point at 0,0, hilt upwards, in units of u
      c.save();
      c.scale(u, u);
      e.a(c, a);
      const blade = g => {
        c.beginPath();
        c.moveTo(0, 1.6 * g);
        c.lineTo(-3 - g, -8);
        c.lineTo(-3.7 - g, -50);
        c.lineTo(3.7 + g, -50);
        c.lineTo(3 + g, -8);
        c.closePath();
      };
      c.fillStyle = "#a35d08";
      blade(1.1);
      c.fill();
      const steel = c.createLinearGradient(-4, 0, 4, 0);
      [
        [0, "#ffd45c"],
        [0.3, "#fffbe8"],
        [0.48, "#ffffff"],
        [0.52, "#ffe28a"],
        [0.75, "#fff6d2"],
        [1, "#e8a02a"],
      ].forEach(([p, k]) => steel.addColorStop(p, k));
      c.fillStyle = steel;
      blade(0);
      c.fill();
      c.fillStyle = tone("#d08a1c", "#ffffff", hot);
      c.fillRect(-0.8, -48, 1.6, 34);
      c.strokeStyle = tone("#8a4d06", "#fffbe6", hot);
      c.lineWidth = 0.7; // marks down the blade
      for (const [y, k] of [
        [-44, 0],
        [-37.5, 1],
        [-31, 2],
        [-24.5, 0],
      ]) {
        c.beginPath();
        if (k === 0) {
          c.moveTo(0, y - 2.2);
          c.lineTo(1.7, y);
          c.lineTo(0, y + 2.2);
          c.lineTo(-1.7, y);
          c.closePath();
        } else if (k === 1) {
          c.moveTo(-1.7, y - 1.6);
          c.lineTo(1.7, y - 1.6);
          c.moveTo(-1.7, y + 1.6);
          c.lineTo(1.7, y + 1.6);
        } else {
          c.arc(0, y, 1.7, 0, 7);
        }
        c.stroke();
      }
      const guard = g => {
        c.beginPath();
        c.moveTo(0, -48.6 + g);
        c.quadraticCurveTo(-8, -48.8 + g, -14.5 - g, -43.6 + g);
        c.quadraticCurveTo(-13 - g, -51, -4, -53.4 - g);
        c.lineTo(4, -53.4 - g);
        c.quadraticCurveTo(13 + g, -51, 14.5 + g, -43.6 + g);
        c.quadraticCurveTo(8, -48.8 + g, 0, -48.6 + g);
        c.closePath();
      };
      c.fillStyle = "#5a3204";
      guard(0.9);
      c.fill();
      c.fillRect(-2.6, -64, 5.2, 12);
      const gold = c.createLinearGradient(0, -54, 0, -43);
      gold.addColorStop(0, "#fff0b0");
      gold.addColorStop(0.45, "#eab23a");
      gold.addColorStop(1, "#8f5a0c");
      c.fillStyle = gold;
      guard(0);
      c.fill();
      c.fillStyle = "#7c2320";
      c.fillRect(-1.7, -63.4, 3.4, 10.4);
      c.fillStyle = "#e0b04a";
      for (const y of [-62, -59, -56]) c.fillRect(-1.7, y, 3.4, 0.9);
      c.fillStyle = "#5a3204";
      c.beginPath();
      c.arc(0, -66, 3.5, 0, 7);
      c.fill();
      c.fillStyle = "#f6cc5e";
      c.beginPath();
      c.arc(0, -66, 2.6, 0, 7);
      c.fill();
      c.fillStyle = "#5a3204";
      c.beginPath();
      c.arc(0, -50.6, 2.5, 0, 7);
      c.fill();
      c.fillStyle = tone("#ffe680", "#ffffff", hot);
      c.beginPath();
      c.arc(0, -50.6, 1.7, 0, 7);
      c.fill();
      c.restore();
    },
    draw(c, t, e) {
      const { x0, x1, cw, w, h, u } = e,
        X = clamp((x0 + x1) / 2, 16 * u, w - 16 * u),
        s = t - this.land,
        far = Math.max(x0 - X, X - x1, 8 * u) + 5 * u;
      const rise = ease(seg(t, 0, 0.16)),
        leave = ease(seg(t, 1.0, 1.36)),
        hot = s < 0 ? 1 : Math.max(Math.exp(-5 * s), 0.35 + 0.3 * Math.sin(s * 22) * (1 - leave));
      if (s < 0) {
        // light opens overhead and a shaft marks the spot
        const g = c.createLinearGradient(0, -38 * u, 0, h + 8 * u);
        g.addColorStop(0, "rgba(255,240,180,.85)");
        g.addColorStop(1, "rgba(255,230,128,.12)");
        e.a(c, rise * 0.9);
        c.fillStyle = g;
        poly(c, [
          [X - 9 * u, -39 * u],
          [X + 9 * u, -39 * u],
          [X + 14 * u, h],
          [X - 14 * u, h],
        ]);
        c.fill();
        glow(c, e, X, -36 * u, 46 * u * rise, 17 * u, "#fff0b0", rise);
        c.save();
        inside(c, e);
        e.a(c, 0.55 * rise);
        c.fillStyle = "#ffe9a0";
        c.fillRect(X - 14 * u, 0, 28 * u, h);
        c.restore();
      } else {
        c.save();
        inside(c, e); // the burn: from the blade to both ends
        const r = Math.pow(seg(s, 0.05, 0.62), 1.25) * far,
          rag = (y, k) =>
            (Math.sin(y * 3.4 + k * 2 + s * 8) * 2.6 + Math.sin(y * 7.5 - k * 3 - s * 13) * 0.8) *
            u *
            Math.min(1, r / (5 * u));
        for (const side of [-1, 1]) {
          const wall = side < 0 ? x1 : x0,
            edge = y => (side < 0 ? Math.max(wall, X - r + rag(y / h, 0)) : Math.min(wall, X + r + rag(y / h, 1)));
          if (side < 0 ? wall >= X : wall <= X) continue;
          if (Math.abs(edge(h / 2) - wall) < 0.4) continue;
          const trace = () => {
            for (let j = 0; j <= 10; j++) c.lineTo(edge((h * j) / 10), (h * j) / 10);
          };
          c.beginPath();
          c.moveTo(wall, 0);
          trace();
          c.lineTo(wall, h);
          c.closePath();
          e.a(c, 1);
          c.fillStyle = down(c, h, RED);
          c.fill();
          e.a(c, 0.86 * seg(s, 0.1, 0.5));
          c.fillStyle = "#180402";
          c.fill();
          e.a(c, 1 - seg(s, 0, 0.17));
          c.fillStyle = "#fff6d0";
          c.fill();
          layered(
            c,
            e,
            1,
            u,
            [
              [5.5, "#c25c08", 0.6],
              [2.2, "#ffb52e"],
              [0.7, "#fffbe0"],
            ],
            () => {
              c.beginPath();
              trace();
            },
          );
          glow(c, e, edge(h / 2), h / 2, 14 * u, 14 * u, "#ffb52e", 0.7);
        }
        for (let i = 0; i < 20; i++) {
          const born = 0.06 + 0.5 * e.r(i),
            v = s - born,
            life = 0.24 + 0.2 * e.r(i + 30);
          if (v < 0 || v > life) continue;
          const side = i % 2 ? 1 : -1,
            x = X + side * Math.pow(seg(born, 0.05, 0.62), 1.25) * far;
          if (x < x1 || x > x0) continue;
          e.a(c, 1 - v / life);
          c.fillStyle = i % 3 ? "#ffd05a" : "#ffffff";
          const z = (0.8 + e.r(i + 60)) * u;
          c.fillRect(x - side * 18 * u * v, h * e.r(i + 90) - 16 * u * v, z, z);
        }
        c.restore();
        // Impact: a cross of light, one arm along the bar and one down the blade.
        const f = seg(s, 0, 0.34);
        if (f < 1) {
          e.a(c, 1 - f);
          for (const [k, color] of [
            [1, "#ffd45c"],
            [0.45, "#ffffff"],
          ]) {
            c.fillStyle = color;
            const L = (34 + 74 * out(f)) * u,
              W = 5.5 * u * (1 - f) * k + 0.3 * u,
              V = 38 * u;
            poly(c, [
              [X - L, h / 2],
              [X, h / 2 - W],
              [X + L, h / 2],
              [X, h / 2 + W],
            ]);
            c.fill();
            poly(c, [
              [X, h / 2 - V],
              [X + W, h / 2],
              [X, h / 2 + V],
              [X - W, h / 2],
            ]);
            c.fill();
          }
          c.strokeStyle = "#fff0b8";
          c.lineWidth = mix(3, 0.4, f) * u;
          c.beginPath();
          c.ellipse(X, h + 3 * u, mix(6, 66, out(f)) * u, mix(2, 13, out(f)) * u, 0, 0, 7);
          c.stroke();
        }
        glow(c, e, X, h / 2, 54 * u, 40 * u, "#ffe680", 0.95 * (1 - seg(s, 0, 0.3)) + 0.32 * (1 - leave));
        for (let i = 0; i < 18; i++) {
          const v = s,
            life = 0.25 + 0.25 * e.r(i + 120),
            g = -Math.PI * e.r(i + 140),
            sp = (90 + 130 * e.r(i + 160)) * u;
          if (v > life) continue;
          e.a(c, 1 - v / life);
          c.strokeStyle = i % 2 ? "#fff6cf" : "#ffbf3a";
          c.lineWidth = 1.1 * u;
          const x = X + Math.cos(g) * sp * v,
            y = Math.sin(g) * sp * v + 190 * u * v * v;
          c.beginPath();
          c.moveTo(x, y);
          c.lineTo(x - Math.cos(g) * sp * 0.03, y - (Math.sin(g) * sp + 380 * u * v) * 0.03);
          c.stroke();
        }
      }
      const tip =
          s < 0
            ? mix(-34 * u, h + 28 * u, Math.pow(seg(t, 0.13, this.land), 3.2)) - 14 * u * (1 - rise)
            : h + 28 * u + 1.6 * u * Math.sin(s * 60) * Math.exp(-10 * s),
        sway = s < 0 ? 0 : 0.035 * Math.sin(s * 34) * Math.exp(-6 * s);
      if (s < 0 && t > 0.13) {
        e.a(c, 0.6);
        c.fillStyle = "#fff3c0";
        c.fillRect(X - 3 * u, -39 * u, 6 * u, Math.max(0, tip + 30 * u));
      }
      if (leave < 1) {
        c.save();
        if (leave > 0) {
          c.beginPath();
          c.rect(X - 60 * u, -60 * u + leave * (h + 90 * u), 120 * u, 200 * u);
          c.clip();
        }
        c.translate(X, tip);
        c.rotate(sway);
        this.sword(c, e, u * 1.16, rise * (1 - 0.4 * leave), hot);
        c.restore();
      }
      if (leave > 0 && leave < 1) glow(c, e, X, -60 * u + leave * (h + 90 * u), 20 * u, 8 * u, "#fff6cc", 1);
      for (let i = 0; i < 20; i++) {
        const y0 = mix(-40 * u, h + 18 * u, i / 20),
          v = t - 1.0 - ((0.3 * i) / 20) * 1.05,
          life = 0.3 + 0.2 * e.r(i + 200);
        if (v < 0 || v > life) continue;
        const q = v / life;
        e.a(c, 1 - q);
        c.fillStyle = i % 2 ? "#ffe680" : "#ffffff";
        const z = (2.2 - 1.5 * q) * u,
          x = X + (e.r(i + 220) - 0.5) * (8 + 34 * q) * u,
          y = y0 - 13 * u * q;
        poly(c, [
          [x, y - z * 1.7],
          [x + z * 0.6, y],
          [x, y + z * 1.7],
          [x - z * 0.6, y],
        ]);
        c.fill();
      }
      if (s > 0) {
        const cool = 1 - ease(seg(t, 1.2, 1.62));
        for (const y of [-0.5, h + 0.5]) {
          e.a(c, cool);
          c.fillStyle = tone("#fff6d0", "#c25c08", seg(s, 0.2, 1.2));
          poly(c, [
            [X - 7 * u, y],
            [X, y - 1.5 * u],
            [X + 7 * u, y],
            [X, y + 1.5 * u],
          ]);
          c.fill();
        }
        rim(c, e, "#ffe28a", 1 - ease(seg(s, 0.05, 0.8)), 2.1 * u);
        rim(c, e, "#fff0b8", 1 - seg(s, 0, 0.4), 1.8 * u, 11 * u * out(seg(s, 0, 0.4)) + 0.01);
      }
    },
  });

  // Orrery. Rings of arcane light close around the bar, pull the health out of it and crush it to
  // a star.
  add("orrery", {
    secs: 1.6,
    crush: 0.66,
    edge(t, e) {
      return t < 0.14 ? e.x0 : e.x1;
    },
    // one tick: the pull only trembles, the crush lands
    move(t, e) {
      const pull = seg(t, 0.2, this.crush),
        s = t - this.crush;
      return both({ x: s < 0 ? Math.sin(t * 120) * 1.1 * e.u * pull * pull : 0 }, ring(s, 4 * e.u, 3 * e.u, 0.48));
    },
    hoops: [
      [33, 0.5, 5.2, 0.3],
      [26, -0.75, -6.4, 1.7],
      [19, 1.5, 7.8, 0.9],
    ],
    draw(c, t, e) {
      const { x0, x1, cw, w, h, u } = e,
        X = clamp((x0 + x1) / 2, 24 * u, w - 24 * u),
        Y = h / 2,
        s = t - this.crush,
        wind = seg(t, 0.1, this.crush),
        close = inn(seg(t, 0.5, this.crush)),
        born = ease(seg(t, 0, 0.2));
      const spin = t + 1.9 * wind * wind;
      const half = front =>
        this.hoops.forEach(([R, tilt, speed, start], i) => {
          // each ring turns in space: the far half passes behind the bar
          if (s >= 0) return;
          const r = R * u * (1 - close * 0.93),
            flat = Math.cos(start + spin * speed),
            turn = tilt + spin * 0.7 * (i % 2 ? -1 : 1),
            show = born * (1 - 0.2 * i * 0),
            sweep = Math.PI * Math.min(1, seg(t, 0.03 * i, 0.03 * i + 0.17));
          c.save();
          c.translate(X, Y);
          c.rotate(turn);
          const a0 = front ? 0 : Math.PI;
          layered(
            c,
            e,
            show * (front ? 1 : 0.62),
            u,
            [
              [4.2, "#4a0f7a", 0.55],
              [2.3, "#c83dff"],
              [0.9, "#ffd6ff"],
            ],
            () => {
              c.beginPath();
              c.ellipse(0, 0, r, Math.max(0.4 * u, r * Math.abs(flat)), 0, a0, a0 + sweep);
            },
          );
          for (let k = 0; k < 8; k++) {
            const a = (k * Math.PI) / 4 + spin * 2.2 * (i % 2 ? -1 : 1),
              y = Math.sin(a);
            if (y > 0 !== front) continue;
            const px = Math.cos(a) * r,
              py = y * r * Math.abs(flat),
              z = (k ? 1.7 : 3.4) * u * (front ? 1.15 : 0.8);
            if (!k) glow(c, e, px, py, 11 * u, 11 * u, "#ff80ff", show);
            e.a(c, show);
            c.fillStyle = k ? "#ffc4ff" : "#ffffff";
            poly(c, [
              [px, py - z],
              [px + z * 0.7, py],
              [px, py + z],
              [px - z * 0.7, py],
            ]);
            c.fill();
          }
          c.restore();
        });
      glow(c, e, X, Y, 46 * u, 40 * u, "#a030ff", s < 0 ? born * (0.35 + 0.3 * wind) : 0.8 * (1 - seg(s, 0, 0.5)));
      c.save();
      behind(c, e);
      half(false);
      c.restore();
      if (t < 0.14) {
        c.save();
        inside(c, e);
        e.a(c, 0.5 * born);
        c.fillStyle = "#ff80ff";
        c.fillRect(x1, 0, cw, h);
        c.restore();
      }
      // The health comes out in blocks, spirals in and is crushed.
      const n = clamp(Math.round(cw / (9 * u)), 3, 11),
        wide = Math.max(cw, 9 * u) / n;
      if (t >= 0.14 && s < 0)
        for (let i = 0; i < n * 2; i++) {
          const col = Math.floor(i / 2),
            hx = x1 + (col + 0.5) * wide,
            hy = h * (i % 2 ? 0.75 : 0.25),
            q = seg(t, 0.14 + 0.08 * e.r(i), this.crush),
            k = inn(q) * 0.55 + ease(q) * 0.45,
            d0 = Math.hypot(hx - X, hy - Y),
            a0 = Math.atan2(hy - Y, hx - X);
          const lift = Math.sin(Math.min(1, q * 1.5) * Math.PI) * (13 + 10 * e.r(i + 20)) * u,
            a = a0 + k * (3.4 + 1.2 * e.r(i + 40)),
            d = d0 * (1 - k) + lift * (1 - k * 0.8),
            px = X + Math.cos(a) * d,
            py = Y + Math.sin(a) * d * 0.8 + (i % 2 ? 0.35 : -0.35) * lift,
            z = 1 - k * 0.7;
          c.save();
          c.translate(px, py);
          c.rotate(k * (e.r(i + 60) - 0.5) * 9);
          c.scale(z, z);
          e.a(c, 1);
          c.fillStyle = tone(blood(i % 2 ? "#a80a0c" : "#f0403a"), "#ffb0ff", inn(q));
          c.fillRect(-wide / 2, -h / 4, wide, h / 2);
          c.strokeStyle = tone("#ff80ff", "#ffffff", q);
          c.lineWidth = 1 * u;
          c.strokeRect(-wide / 2, -h / 4, wide, h / 2);
          c.restore();
        }
      half(true);
      if (s < 0) {
        const q = seg(t, 0.3, this.crush);
        glow(c, e, X, Y, (6 + 16 * q) * u, (6 + 13 * q) * u, "#ffe0ff", q);
        return;
      }
      // Detonation: long arms along the bar, broken rings thrown outwards.
      const f = seg(s, 0, 0.36),
        star = (long, thin, turn, color, a) => {
          e.a(c, a);
          c.fillStyle = color;
          c.save();
          c.translate(X, Y);
          c.rotate(turn);
          poly(c, [
            [-long, 0],
            [0, -thin],
            [long, 0],
            [0, thin],
          ]);
          c.fill();
          c.restore();
        };
      if (f < 1) {
        const L = 40 + 80 * out(f),
          W = 6.5 * (1 - f) + 0.3;
        for (const [color, k] of [
          ["#d44dff", 1],
          ["#ffffff", 0.45],
        ]) {
          star(L * u, W * k * u, 0, color, 1 - f);
          star(37 * u, W * k * u, Math.PI / 2, color, 1 - f);
          star(30 * u, W * k * 0.6 * u, Math.PI / 4, color, 1 - f);
          star(30 * u, W * k * 0.6 * u, -Math.PI / 4, color, 1 - f);
        }
      }
      glow(c, e, X, Y, 58 * u, 40 * u, "#ff80ff", 1 - seg(s, 0, 0.3));
      glow(c, e, X, Y, 22 * u, 20 * u, "#ffffff", 1 - seg(s, 0, 0.16));
      for (const [late, color, k] of [
        [0, "#ffd6ff", 1],
        [0.07, "#b03dff", 0.8],
      ]) {
        const q = seg(s, late, late + 0.42);
        if (q <= 0 || q >= 1) continue;
        e.a(c, (1 - q) * k);
        c.strokeStyle = color;
        c.lineWidth = mix(3, 0.4, q) * u;
        c.beginPath();
        c.ellipse(X, Y, mix(6, 80, out(q)) * u, mix(6, 37, out(q)) * u, 0, 0, 7);
        c.stroke();
      }
      for (let i = 0; i < 11; i++) {
        const life = 0.4 + 0.3 * e.r(i + 80),
          q = s / life;
        if (q >= 1) continue;
        const a = i * 0.571 + e.r(i + 100),
          d = (8 + 46 * e.r(i + 120)) * u * out(q),
          R = [33, 26, 19][i % 3] * u * 0.55;
        c.save();
        c.translate(X + Math.cos(a) * d * 1.5, Y + Math.sin(a) * d * 0.7);
        c.rotate(a + (e.r(i + 140) - 0.5) * 9 * s);
        layered(
          c,
          e,
          1 - q,
          u,
          [
            [3.4, "#6a1ab0", 0.6],
            [1.7, "#e060ff"],
            [0.6, "#ffffff"],
          ],
          () => {
            c.beginPath();
            c.arc(-R, 0, R, -0.42, 0.42);
          },
        );
        c.restore();
      }
      for (let i = 0; i < 24; i++) {
        const life = 0.35 + 0.5 * e.r(i + 200),
          q = s / life;
        if (q >= 1) continue;
        const a = e.r(i + 230) * 6.283,
          d = (12 + 58 * e.r(i + 260)) * u * out(q),
          x = X + Math.cos(a + q * 0.9) * d * 1.45,
          y = Y + Math.sin(a + q * 0.9) * d * 0.62,
          z = (2 - 1.4 * q) * u;
        e.a(c, 1 - q);
        c.fillStyle = i % 3 ? "#ff9dff" : "#ffffff";
        poly(c, [
          [x, y - z * 1.3],
          [x + z * 0.55, y],
          [x, y + z * 1.3],
          [x - z * 0.55, y],
        ]);
        c.fill();
      }
      c.save();
      inside(c, e);
      e.a(c, 0.8 * (1 - seg(s, 0, 0.3)));
      c.fillStyle = "#f3b8ff";
      c.fillRect(0, 0, w, h);
      e.a(c, 1 - seg(s, 0.2, 0.85));
      c.fillStyle = "#d44dff";
      c.fillRect(x1 - 0.8 * u, 0, 1.6 * u, h);
      c.restore();
      rim(c, e, "#ff9dff", 1 - ease(seg(s, 0.05, 0.8)), 2.1 * u);
      rim(c, e, "#ffd6ff", 1 - seg(s, 0, 0.4), 1.8 * u, 11 * u * out(seg(s, 0, 0.4)) + 0.01);
    },
  });

  // Headsman. A full swing takes the end off the bar and the severed piece falls out of the frame.
  add("execution", {
    secs: 1.05,
    edge: (t, e) => (t < 0.06 ? e.x0 : e.x1),
    move: (t, e) => knock(t, 0.06, 1.6 * e.u, 3.4 * e.u),
    draw(c, t, e) {
      const { x0, x1, cw, h, u } = e,
        s = Math.max(0, t - 0.06);
      if (t >= 0.06) {
        const fall = 1 - seg(s, 0.28, 0.54);
        c.save();
        c.translate(x1 + 5 * u * s, 80 * u * s * s);
        c.rotate(Math.min(0.34, (17 * u) / cw) * inn(seg(s, 0, 0.5)));
        c.translate(-x1, 0);
        slab(c, e, x1, x0, RED, fall);
        // Raw cut face on the piece, hot for a moment.
        const wound = c.createLinearGradient(x1, 0, x1 + 9 * u, 0);
        wound.addColorStop(0, "#fff0d8");
        wound.addColorStop(0.35, "#ff7a4a");
        wound.addColorStop(1, "rgba(180,10,5,0)");
        e.a(c, fall * (1 - seg(s, 0.1, 0.5)));
        c.fillStyle = wound;
        c.fillRect(x1, 0, Math.min(cw, 9 * u), h);
        e.a(c, fall * 0.8);
        c.strokeStyle = "#2a0202";
        c.lineWidth = u;
        c.strokeRect(x1, 0, cw, h);
        c.restore();
      }
      spray(c, e, t, {
        n: Math.round(7 + 9 * e.pow),
        x: x1,
        y: h * 0.55,
        dir: -0.5,
        spread: 1.9,
        speed: 120,
        at: 0.06,
        size: 1.4,
      });
      // The swing: a crescent well past the frame, tail chasing tip.
      const A = [x1 + 19 * u, -21 * u],
        B = [x1 - 12 * u, h + 18 * u],
        tip = out(seg(t, 0, 0.09)),
        tail = ease(seg(t, 0.08, 0.3));
      if (tail < 1) {
        const at = p => [mix(A[0], B[0], p) + Math.sin(p * Math.PI) * 5 * u, mix(A[1], B[1], p)];
        glow(c, e, ...at((tip + tail) / 2), 26 * u, 26 * u, "#ffb27a", 0.55 * (1 - tail));
        for (const [width, color, a] of [
          [6.4, "#c23a1a", 0.55],
          [4, "#ffd9a8", 0.9],
          [2.1, "#ffffff", 1],
        ]) {
          e.a(c, a);
          c.fillStyle = color;
          blade(c, at(tail), at(tip), width * u, 2 * u);
        }
      }
      e.a(c, 0.62 * (1 - seg(t, 0.06, 0.16)) * seg(t, 0.04, 0.06));
      c.fillStyle = "#ffe9d2";
      c.fillRect(0, 0, e.w, h);
      if (t >= 0.05) rim(c, e, "#ffe2b0", 1 - seg(t, 0.06, 0.42), 2 * u);
      e.a(c, 1 - seg(t, 0.1, 0.7));
      c.fillStyle = tone("#fff6e2", "#ff5a30", seg(t, 0.08, 0.35));
      if (t >= 0.06) c.fillRect(x1 - 1.4 * u, 0, 1.8 * u, h);
    },
  });
})();
