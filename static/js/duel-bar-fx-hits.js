// Bar effects for normal hits, one per damage school.
// duel-bar-fx.js explains what an effect is and holds the tools they draw with.
(() => {
  const { add, kit } = window.barFx;
  const {
    blend,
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
    mix,
    noise,
    out,
    poly,
    ramp,
    RED,
    blood,
    rgba,
    seg,
    shards,
    slab,
    soft,
    tone,
    veil,
  } = kit;

  const star = (c, x, y, long, thin, turn = 0) => {
    // four long points and a waist
    c.beginPath();
    for (let i = 0; i < 8; i++) {
      const a = turn + (i * Math.PI) / 4,
        r = i % 2 ? thin : i % 4 ? long * 0.62 : long;
      c.lineTo(x + Math.cos(a) * r, y + Math.sin(a) * r);
    }
    c.closePath();
    c.fill();
  };

  // Flinch. The bar recoils from the blow and a shock runs back through what is left.
  add("flinch", {
    secs: 0.72,
    edge(t, e) {
      if (t < 0.06) return mix(e.x0, e.x1, out(t / 0.06));
      const s = t - 0.06,
        dip = Math.min(8 * e.u, e.x1 * 0.4) * (0.5 + e.pow * 0.5);
      return e.x1 - dip * Math.exp(-7.5 * s) * Math.sin(23 * s);
    },
    draw(c, t, e) {
      inside(c, e);
      const left = this.edge(t, e),
        right = mix(e.x0, e.x1, inn(seg(t, 0.1, 0.5)));
      // Afterimage: bone white at contact, drying to dark blood as it retreats.
      if (right > left) {
        const dry = ease(seg(t, 0.04, 0.3));
        slab(c, e, left, right, [
          [0, tone("#fff3e2", blood("#a3231c"), dry)],
          [0.55, tone("#ffd9b8", blood("#6e0d0b"), dry)],
          [1, tone("#e0a987", blood("#3f0505"), dry)],
        ]);
        e.a(c, 0.9 * (1 - seg(t, 0.3, 0.5)));
        c.fillStyle = tone("#ffffff", "#ff9a80", dry);
        c.fillRect(right - 1.2 * e.u, 0, 1.2 * e.u, e.h);
      }
      const q = seg(t, 0.03, 0.5),
        x = left * (1 - out(q)),
        wide = 13 * e.u;
      if (q < 1 && left > 4) {
        c.save();
        c.beginPath();
        c.rect(0, 0, left, e.h);
        c.clip();
        for (const [shift, color, a] of [
          [wide * 0.75, "#3a0303", 0.55],
          [0, "#ffe6d2", 0.8],
        ]) {
          e.a(c, a * (1 - q) * (0.5 + e.pow * 0.5));
          c.fillStyle = color;
          poly(c, [
            [x + shift + 5 * e.u, 0],
            [x + shift + wide, 0],
            [x + shift + wide - 5 * e.u, e.h],
            [x + shift - 2 * e.u, e.h],
          ]);
          c.fill();
        }
        c.restore();
      }
    },
  });

  // Smolder. A ragged ember line eats the lost health back to its new edge.
  add("smolder", {
    warmFor: "mage",
    sampleAt: 0.32,
    secs: 1.05,
    draw(c, t, e) {
      inside(c, e);
      const { x0, x1, cw, h, u } = e,
        front = mix(x0 + 5 * u, x1 - 1 * u, ease(seg(t, 0.02, 0.74)));
      const rag = [];
      const bite = Math.min(1, cw / (12 * u)) * seg(t, 0, 0.12) * (1 - 0.6 * seg(t, 0.6, 0.74));
      for (let j = 0; j <= 16; j++) {
        const y = j / 16,
          wave =
            3.4 * Math.sin(y * 5.1 + e.r(1) * 6 + t * 3) +
            2.1 * Math.sin(y * 11.7 + e.r(2) * 6 - t * 7) +
            1.1 * Math.sin(y * 23 + t * 15);
        rag.push([clamp(front + wave * u * bite, x1, x0 + 1), h * y]);
      }
      const trace = () => {
        c.beginPath();
        rag.forEach(([x, y], j) => (j ? c.lineTo(x, y) : c.moveTo(x, y)));
      };
      c.save();
      trace();
      c.lineTo(x1, h);
      c.lineTo(x1, 0);
      c.closePath();
      c.clip();
      slab(c, e, x1, x0);
      const char = c.createLinearGradient(front - 20 * u, 0, front, 0);
      char.addColorStop(0, "rgba(25,5,2,0)");
      char.addColorStop(0.7, "rgba(25,5,2,.8)");
      char.addColorStop(1, "rgba(12,3,1,1)");
      e.a(c, seg(t, 0, 0.1));
      c.fillStyle = char;
      c.fillRect(x1, 0, cw, h);
      c.restore();
      const dying = 1 - seg(t, 0.72, 1);
      glow(c, e, front, h / 2, 17 * u, 15 * u, "#ff5a12", 0.6 * dying);
      for (const [width, color, a] of [
        [5.5, "#c42a05", 0.75],
        [3, "#ff8a1e", 0.95],
        [1.1, "#fff0b4", 1],
      ]) {
        e.a(c, a * dying);
        c.strokeStyle = color;
        c.lineWidth = width * u;
        trace();
        c.stroke();
      }
      // Crumbs light as the front passes them, then lift and go out.
      const n = Math.round(6 + 14 * e.pow);
      for (let i = 0; i < n; i++) {
        const p = e.r(i + 20),
          lit = 0.06 + (1 - p) * 0.56,
          s = (t - lit) / (0.22 + 0.2 * e.r(i + 60));
        if (s < 0 || s > 1) continue;
        const size = (1 + 1.1 * e.r(i + 80)) * u * (1 - s * 0.5);
        e.a(c, 1 - s * s);
        c.fillStyle = s < 0.3 ? "#ffd071" : s < 0.65 ? "#ff6a14" : "#8b2408";
        c.fillRect(x1 + p * cw + Math.sin(s * 5 + i) * 2 * u, h * (0.25 + 0.7 * e.r(i + 40)) - 9 * u * s, size, size);
      }
    },
  });

  // Frost Splinter. Splinter in ice blue: the lost health frosts over, then cracks and falls as
  // ice.
  add("frostsplinter", {
    secs: 1,
    draw(c, t, e) {
      inside(c, e);
      const { x0, x1, cw, h, u } = e,
        creep = ease(seg(t, 0, 0.19)),
        front = mix(x0, x1, creep),
        crack = 0.2;
      const ICE = [
        [0, "#eaffff"],
        [0.45, "#80f6ff"],
        [1, "#1f86b8"],
      ];
      if (t < crack) {
        slab(c, e, x1, x0);
        slab(c, e, front, x0, ICE, 0.8);
        // Frost ferns lead the way, growing out of the frozen part.
        c.beginPath();
        for (let i = 0; i < Math.max(4, Math.round(cw / (6 * u))); i++) {
          const bx = x0 - e.r(i) * cw,
            by = i % 2 ? h : 0,
            grow =
              seg(t, 0.02 + (0.12 * (x0 - bx)) / Math.max(cw, 1), 0.12 + (0.12 * (x0 - bx)) / Math.max(cw, 1)) *
              (6 + 8 * e.r(i + 20)) *
              u,
            a = (by ? -1 : 1) * (1.1 + 0.9 * e.r(i + 40));
          const ex = bx + Math.cos(a) * grow,
            ey = by + Math.sin(a) * grow;
          c.moveTo(bx, by);
          c.lineTo(ex, ey);
          for (const k of [0.4, 0.7])
            for (const s of [-0.9, 0.9]) {
              const px = mix(bx, ex, k),
                py = mix(by, ey, k),
                l = grow * 0.32;
              c.moveTo(px, py);
              c.lineTo(px + Math.cos(a + s) * l, py + Math.sin(a + s) * l);
            }
        }
        e.a(c, 0.95);
        c.strokeStyle = "#ffffff";
        c.lineWidth = 0.7 * u;
        c.stroke();
        glow(c, e, front, h / 2, 13 * u, 15 * u, "#b8fbff", 0.9 * (1 - seg(t, 0.15, 0.2)));
        e.a(c, 1);
        c.fillStyle = "#ffffff";
        c.fillRect(front - 0.6 * u, 0, 1.3 * u, h);
        return;
      }
      const list = (e.memo.list ||= shards(e, 8 * e.u, 2)),
        red = down(c, h, RED),
        ice = down(c, h, ICE),
        s0 = t - crack;
      for (const p of list) {
        const s = Math.max(0, s0 - 0.03 - ((p.x - x1) / Math.max(cw, 1)) * 0.1 - p.r * 0.08),
          a = 1 - seg(s, 0.26, 0.5);
        if (a <= 0) continue;
        c.save();
        c.translate((p.r - 0.25) * 34 * u * s, -20 * u * s + 165 * u * s * s);
        c.translate(p.x, p.y);
        c.rotate((p.s - 0.5) * 10 * s);
        c.translate(-p.x, -p.y);
        poly(c, p.tri);
        e.a(c, a);
        c.fillStyle = red;
        c.fill();
        e.a(c, a * (p.lit > 0.55 ? 0.92 : 0.55 + 0.3 * p.lit));
        c.fillStyle = ice;
        c.fill();
        e.a(c, a * 0.55 * Math.pow(Math.abs(Math.sin(p.s * 6 + s * 9)), 6));
        c.fillStyle = "#ffffff";
        c.fill();
        e.a(c, a);
        c.strokeStyle = tone("#ffffff", "#c9f8ff", seg(s0, 0, 0.15));
        c.lineWidth = mix(1.1, 0.6, seg(s0, 0, 0.15)) * u;
        c.stroke();
        c.restore();
      }
      for (let i = 0; i < 5; i++) {
        const q = seg(s0, 0.02 * i, 0.5 + 0.06 * i);
        if (q > 0 && q < 1)
          glow(
            c,
            e,
            x1 + ((i + 0.5) / 5) * Math.max(cw, 12 * u) + 6 * u * q,
            h * (0.55 + 0.5 * q),
            (10 + 9 * q) * u,
            8 * u,
            "#aef3ff",
            0.42 * Math.sin(q * Math.PI),
          );
      }
      for (let i = 0; i < 12; i++) {
        const q = seg(s0, 0.02, 0.4 + 0.35 * e.r(i + 50));
        if (q <= 0 || q >= 1) continue;
        e.a(c, 1 - q);
        c.fillStyle = "#ffffff";
        const s = (0.7 + 0.7 * e.r(i + 70)) * u;
        c.fillRect(x1 + e.r(i + 90) * (cw + 14 * u) + 12 * u * q, h * e.r(i + 110) + 9 * u * q * q, s, s);
      }
      e.a(c, 0.8 * (1 - seg(s0, 0, 0.09)));
      c.fillStyle = "#f4ffff";
      c.fillRect(x1, 0, cw, h);
      e.a(c, 1 - seg(s0, 0.1, 0.6));
      c.fillStyle = "#c8f9ff";
      c.fillRect(x1 - 0.8 * u, 0, 1.3 * u, h); // the wound stays frosted
    },
  });

  // Chain Spark. Green lightning jumps from block to block and knocks each one out of the bar.
  add("chainspark", {
    secs: 0.95,
    jag(e, ax, ay, bx, by, seed, rough, steps) {
      const pts = [],
        d = Math.hypot(bx - ax, by - ay) || 1,
        nx = -(by - ay) / d,
        ny = (bx - ax) / d;
      for (let k = 0; k <= steps; k++) {
        const p = clamp((k + (k % steps ? (e.r(seed + k + 50) - 0.5) * 0.8 : 0)) / steps),
          off = k === 0 || k === steps ? 0 : (e.r(seed + k) - 0.5) * rough;
        pts.push([mix(ax, bx, p) + nx * off, clamp(mix(ay, by, p) + ny * off, 0.8 * e.u, e.h - 0.8 * e.u)]);
      }
      return pts;
    },
    arc(c, e, pts, a, width) {
      layered(
        c,
        e,
        a,
        e.u,
        [
          [width * 4.2, "#1fbf2e", 0.42],
          [width * 2, "#6dff5a", 0.95],
          [width * 0.8, "#ffffff"],
        ],
        () => {
          c.beginPath();
          pts.forEach(([x, y]) => c.lineTo(x, y));
        },
      );
    },
    draw(c, t, e) {
      inside(c, e);
      const { x0, x1, cw, w, h, u } = e,
        n = clamp(Math.round(cw / (13 * u)), 2, 6),
        wide = cw / n,
        gap = 0.3 / n,
        first = 0.05,
        beat = Math.floor(t * 34);
      const when = i => first + i * gap,
        node = i => [x0 - (i + 0.5) * wide, h * (0.5 + (e.r(i + 3) - 0.5) * 0.5)];
      e.a(c, 0.5 * seg(t, 0, 0.04) * (1 - seg(t, 0.36, 0.6)));
      c.fillStyle = "#06180a";
      c.fillRect(x1, 0, w - x1, h);
      for (let i = 0; i < n; i++) {
        const s = t - when(i),
          b = x0 - i * wide,
          a = b - wide;
        if (s < 0) {
          slab(c, e, x1, b);
          break;
        }
        // Knocked loose: a jolt upwards, then it drops out of the bar, still red, with the charge on its edges.
        const life = 0.34,
          q = s / life;
        if (q >= 1) continue;
        const kick = (e.r(i + 20) - 0.5) * 2,
          cx = (a + b) / 2;
        c.save();
        c.translate(cx + (10 + 26 * e.r(i + 30)) * u * s, h / 2 - 34 * u * s + 330 * u * s * s);
        c.rotate(kick * 5 * s);
        c.translate(-cx, -h / 2);
        const char = seg(s, 0.05, 0.26);
        e.a(c, 1 - seg(q, 0.7, 1));
        c.beginPath();
        c.moveTo(a, 0);
        for (let j = 1; j < 5; j++) c.lineTo(a + (j % 2 ? 1.9 : -0.4) * u, (h * j) / 5);
        c.lineTo(a, h);
        c.lineTo(b, h);
        for (let j = 4; j > 0; j--) c.lineTo(b - (j % 2 ? 1.7 : -0.4) * u, (h * j) / 5);
        c.lineTo(b, 0);
        c.closePath();
        c.fillStyle = down(c, h, RED);
        c.fill();
        e.a(c, 0.72 * char);
        c.fillStyle = "#140302";
        c.fill();
        e.a(c, (1 - seg(s, 0, 0.09)) * 0.95);
        c.fillStyle = "#e6ffd6";
        c.fill();
        e.a(c, 1 - seg(q, 0.35, 0.9));
        c.strokeStyle = tone("#ffffff", "#54e83e", seg(s, 0, 0.1));
        c.lineWidth = 1 * u;
        c.stroke();
        if (s < 0.24)
          this.arc(
            c,
            e,
            this.jag(
              e,
              a + u,
              h * e.r(beat * 3 + i),
              b - u,
              h * e.r(beat * 5 + i + 7),
              400 + beat * 9 + i * 20,
              9 * u,
              4,
            ),
            0.8 * (1 - seg(s, 0.08, 0.24)),
            0.42,
          );
        c.restore();
      }
      for (let i = 0; i < n; i++) {
        // the jump itself: in from the right, then block to block
        const s = t - when(i),
          a = s < 0 ? 0 : s < 0.06 ? 1 : 1 - seg(s, 0.06, 0.15);
        if (a <= 0) continue;
        const [bx, by] = node(i),
          [ax, ay] = i ? node(i - 1) : [w + 6 * u, h * 0.3];
        this.arc(
          c,
          e,
          this.jag(
            e,
            ax,
            ay,
            bx,
            by,
            40 + i * 30 + Math.floor(s * 34) * 11,
            13 * u,
            clamp(Math.round(Math.abs(ax - bx) / (6 * u)), 3, 12),
          ),
          a,
          1.15,
        );
        glow(c, e, bx, by, 17 * u, 15 * u, "#6dff5a", a);
        glow(c, e, bx, by, 6 * u, 6 * u, "#ffffff", a);
        for (let k = 0; k < 5; k++) {
          const v = s,
            g = e.r(i * 9 + k + 60) * 6.283,
            sp = (40 + 70 * e.r(i * 9 + k + 90)) * u;
          e.a(c, 1 - seg(v, 0.04, 0.15));
          c.strokeStyle = k % 2 ? "#ffffff" : "#8dff6e";
          c.lineWidth = 0.8 * u;
          c.beginPath();
          c.moveTo(bx + Math.cos(g) * sp * v, by + Math.sin(g) * sp * v);
          c.lineTo(bx + Math.cos(g) * sp * (v + 0.035), by + Math.sin(g) * sp * (v + 0.035));
          c.stroke();
        }
      }
      const end = t - when(n) + 0.02; // it earths itself in what is left, and static crawls on for a moment
      if (end > 0) {
        this.arc(
          c,
          e,
          this.jag(e, x1 + 0.5 * u, -1, x1 + 0.5 * u, h + 1, 700 + beat * 7, 4 * u, 5),
          1 - seg(end, 0.1, 0.3),
          0.75,
        );
        for (let k = 0; k < 3; k++) {
          const p = x1 - (10 + 34 * e.r(beat + k * 5)) * u,
            y = e.r(beat + k) > 0.5 ? 1.2 * u : h - 1.2 * u;
          if (p > 4 && e.r(beat * 3 + k) > 0.35)
            this.arc(
              c,
              e,
              this.jag(e, p, y, Math.min(x1, p + 15 * u), y, 800 + beat * 5 + k * 17, 5 * u, 4),
              0.75 * (1 - seg(end, 0.12, 0.42)),
              0.4,
            );
        }
      }
    },
  });

  // Black Tide. Liquid void floods in with drowned stars in it, drinks the health and seeps away.
  add("blacktide", {
    secs: 1.25,
    draw(c, t, e) {
      inside(c, e);
      const { u } = e,
        x1 = e.x1 / u,
        x0 = e.x0 / u,
        far = Math.min(e.w / u, x0 + 34),
        front = mix(far + 8, x1, ease(seg(t, 0, 0.5))),
        ebb = ease(seg(t, 0.5, 1.14)),
        S = e.r(1) * 200;
      const DEEP = (this.deep ||= ramp([
          [0, "#020006"],
          [0.5, "#0a021d"],
          [0.78, "#25085a"],
          [0.93, "#4a18a0"],
          [1, "#7a3ee0"],
        ])),
        RIM = (this.rim ||= ramp([
          [0, "#ffffff"],
          [0.16, "#f0c4ff"],
          [0.42, "#a13dff"],
          [0.75, "#3d0a8c"],
          [1, "#12022e"],
        ]));
      const curl = (x, y) =>
        (soft(x * 1.6 + 8 * Math.sin(y * 0.36 + t * 9), y * 3.4 + S + t * 30) - 0.5) * 17 +
        (soft(x * 4 - t * 40, y * 5.4 + S) - 0.5) * 7;
      field(
        c,
        e,
        [e.x1 - 9 * u, 0, far * u, e.h],
        (x, y) => {
          const grip = Math.min(1, Math.max(0, (x - x1 + 9) / 14)),
            d = x - front - curl(x, y) * grip * (1 - 0.6 * seg(t, 0.42, 0.56)),
            safe = x < x0 && x >= x1 - 0.8 ? HEALTH(y / 18) : 0;
          if (x < x1 - 0.8) {
            const lick = clamp(1 - (x1 - x) / 9) * seg(t, 0.3, 0.5) * (1 - ebb);
            return veil(rgba(70, 10, 150), lick * (0.35 + 0.5 * noise(x * 6, y * 6 + t * 40)));
          }
          if (d < 0) {
            if (d < -5 || !safe) return safe ? safe : d > -2.4 ? veil(RIM(0.4 - d * 0.24), (1 + d / 2.4) * 0.8) : 0;
            return blend(safe, rgba(58, 4, 60), 1 + d / 5);
          }
          const fog = noise(x * 2.4 - t * 22, y * 3.4 + 6 * Math.sin(x * 0.2 + t * 5) + S),
            dry = soft(x * 2.5 + S, y * 3.4 - t * 18) * 0.72 + 0.28 * (1 - clamp((x - x1) / (far - x1))),
            left = dry - ebb * 1.12 + 0.02,
            shore = clamp((far - x) * 0.2 + soft(x * 3 + t * 30, y * 4) * 1.6 - 1.1);
          if (left < 0) return 0;
          let col = d < 4.6 ? blend(RIM(d / 4.6), DEEP(fog), seg(d, 1.4, 4.6)) : DEEP(fog);
          if (ebb > 0.01 && left < 0.13)
            col = blend(rgba(226, 170, 255), blend(rgba(120, 40, 235), col, seg(left, 0.05, 0.13)), seg(left, 0, 0.05));
          return veil(col, left * 18 * shore);
        },
        { bloom: 0.6, px: 32000 },
      );
      for (let i = 0; i < 26; i++) {
        // stars, drifting with the current
        const x = mix(x1 + 1, far, e.r(i + 10)) - t * (7 + 12 * e.r(i + 30)),
          y = 1.5 + 15 * e.r(i + 50),
          on =
            seg(x - front, 2, 7) *
            (1 - seg(t, 0.55 + 0.4 * e.r(i + 70), 0.72 + 0.4 * e.r(i + 70))) *
            (0.55 + 0.45 * Math.sin(t * 24 + i * 2));
        if (on <= 0 || x < x1) continue;
        const z = (0.35 + 0.75 * Math.pow(e.r(i + 90), 3)) * u;
        glow(c, e, x * u, y * u, z * 5, z * 5, "#b58aff", on * 0.8);
        e.a(c, on);
        c.fillStyle = "#ffffff";
        c.beginPath();
        c.arc(x * u, y * u, z * 0.7, 0, 7);
        c.fill();
      }
    },
  });

  // Smite. Swords of light stab down into the bar and burn the health away around their blades.
  add("smite", {
    secs: 0.95,
    draw(c, t, e) {
      inside(c, e);
      const { x0, x1, cw, h, u } = e,
        n = clamp(Math.round(cw / (19 * u)), 1, 4),
        wide = cw / n,
        gap = n > 1 ? 0.27 / n : 0;
      for (let i = 0; i < n; i++) {
        const s = t - 0.06 - i * gap,
          b = x0 - i * wide,
          a = b - wide,
          X = (a + b) / 2,
          r = Math.pow(seg(s, 0.03, 0.4), 1.4) * (wide * 0.6 + 3 * u);
        if (s < 0) {
          slab(c, e, x1, b);
          break;
        }
        // Burned from the blade outwards. What is left goes dark in front of the glare.
        const rag = (y, k) =>
          (Math.sin(y * 3.4 + k * 2 + i * 2 + s * 9) * 1.4 + Math.sin(y * 8 + k * 3 - s * 14) * 0.4) *
          u *
          Math.min(1, r / (4 * u));
        for (const side of [-1, 1]) {
          const wall = side < 0 ? a : b,
            edge = y => (side < 0 ? Math.max(a, X - r + rag(y / h, 0)) : Math.min(b, X + r + rag(y / h, 1))),
            trace = () => {
              for (let j = 0; j <= 10; j++) c.lineTo(edge((h * j) / 10), (h * j) / 10);
            };
          if (Math.abs(edge(h / 2) - wall) < 0.3) continue;
          c.beginPath();
          c.moveTo(wall, 0);
          trace();
          c.lineTo(wall, h);
          c.closePath();
          e.a(c, 1);
          c.fillStyle = down(c, h, RED);
          c.fill();
          e.a(c, 0.82 * seg(s, 0.04, 0.26));
          c.fillStyle = "#1c0503";
          c.fill();
          layered(
            c,
            e,
            seg(r, 0, 2 * u),
            u,
            [
              [3, "#c25c08", 0.7],
              [1.3, "#ffb52e"],
              [0.5, "#fff6d0"],
            ],
            () => {
              c.beginPath();
              trace();
            },
          );
        }
        e.a(c, 0.9 * (1 - seg(s, 0, 0.08)));
        c.fillStyle = "#fffdf0";
        c.fillRect(a, 0, wide, h);
      }
      for (let i = 0; i < n; i++) {
        // the swords, over everything
        const s = t - 0.06 - i * gap,
          fall = seg(s, -0.055, 0),
          off = ease(seg(s, 0.3, 0.5));
        if (fall <= 0 || off >= 1) continue;
        const X = x0 - (i + 0.5) * wide,
          drop0 = (1 - fall) * -24 * u + (s > 0 ? Math.sin(s * 70) * 1.2 * u * Math.exp(-14 * s) : 0) - off * 5 * u;
        glow(c, e, X, h / 2, 14 * u, 16 * u, "#ffe680", 0.9 * fall * (1 - off));
        if (s < 0.04) {
          e.a(c, 0.7);
          c.fillStyle = "#fff3b8";
          c.fillRect(X - 1 * u, -h, 2 * u, h * 1.4);
        }
        c.save();
        c.translate(X, drop0);
        c.rotate((e.r(i) - 0.5) * 0.24);
        e.a(c, 1 - off);
        const blade = (g, color) => {
          c.fillStyle = color;
          poly(c, [
            [-(1.6 + g) * u, 3 * u],
            [(1.6 + g) * u, 3 * u],
            [(1.35 + g) * u, 13.6 * u],
            [0, (18.4 + g * 1.4) * u],
            [-(1.35 + g) * u, 13.6 * u],
          ]);
          c.fill();
        };
        blade(1, "#b8700c");
        blade(0.25, "#ffdf6e");
        blade(-0.55, "#ffffff");
        c.fillStyle = "#7a4305";
        c.fillRect(-5.4 * u, 1.4 * u, 10.8 * u, 2.7 * u);
        c.fillRect(-1.5 * u, -3 * u, 3 * u, 6 * u);
        c.fillStyle = "#ffcf4a";
        c.fillRect(-4.8 * u, 2 * u, 9.6 * u, 1.5 * u);
        c.fillStyle = "#fff6cf";
        c.fillRect(-4.8 * u, 2 * u, 9.6 * u, 0.6 * u);
        c.fillStyle = "#d18f1c";
        c.fillRect(-0.9 * u, -3 * u, 1.8 * u, 5.4 * u);
        c.restore();
        const flare = seg(s, 0, 0.2);
        if (s >= 0 && flare < 1) {
          e.a(c, 1 - flare);
          c.fillStyle = "#ffffff";
          star(c, X, h - 1.5 * u, 17 * u * out(flare + 0.25), 1.5 * u);
        }
        for (let k = 0; k < 6 && s > 0; k++) {
          const g = -0.35 - 2.4 * e.r(i * 9 + k + 30),
            v = (50 + 90 * e.r(i * 9 + k + 60)) * u;
          e.a(c, 1 - seg(s, 0.14, 0.36));
          c.fillStyle = k % 2 ? "#fff2b0" : "#ffb52e";
          drop(
            c,
            X + Math.cos(g) * v * s,
            h - 1 * u + Math.sin(g) * v * s + 210 * u * s * s,
            Math.cos(g) * v,
            Math.sin(g) * v + 420 * u * s,
            0.8 * u,
          );
        }
      }
      const s = t - 0.4;
      if (s > 0) {
        e.a(c, 1 - seg(s, 0, 0.5));
        c.fillStyle = tone("#fff6cc", "#e08a18", seg(s, 0, 0.3));
        c.fillRect(x1 - 0.7 * u, 0, 1.4 * u, h);
      }
    },
  });

  // Unmaking. Each piece folds into a point of light and winks out, leaving a constellation
  // behind.
  add("unmaking", {
    secs: 0.95,
    draw(c, t, e) {
      inside(c, e);
      const { x0, x1, cw, h, u } = e,
        n = clamp(Math.round(cw / (11.5 * u)), 2, 7),
        wide = cw / n,
        gap = 0.3 / n,
        fold = 0.19;
      const at = i => [x0 - (i + 0.5) * wide, h * (0.5 + (i % 2 ? 0.24 : -0.22) + (e.r(i + 4) - 0.5) * 0.16)],
        when = i => 0.03 + i * gap;
      for (let i = 0; i < n; i++) {
        const s = t - when(i),
          b = x0 - i * wide,
          a = b - wide,
          [px, py] = at(i);
        if (s < 0) {
          slab(c, e, x1, b);
          break;
        }
        const q = seg(s, 0, fold),
          k = 1 - inn(q);
        if (q < 1) {
          const cx = mix((a + b) / 2, px, ease(q)),
            cy = mix(h / 2, py, ease(q));
          for (const [ghost, al] of [
            [0.1, 0.28],
            [0.05, 0.5],
            [0, 1],
          ]) {
            // it leaves two echoes as it turns
            const kk = Math.min(1, k + ghost * 1.6 * q),
              hx = (wide / 2) * kk,
              hy = (h / 2) * Math.pow(kk, 0.8);
            c.save();
            c.translate(cx, cy);
            c.rotate((ease(q) - ghost * 2 * q) * Math.PI * 0.75);
            e.a(c, al);
            c.fillStyle = ghost ? "#c04bff" : tone(RED[1][1], "#ff9dff", ease(q));
            c.fillRect(-hx, -hy, hx * 2, hy * 2);
            if (!ghost) {
              e.a(c, seg(q, 0, 0.2));
              c.strokeStyle = tone("#ff80ff", "#ffffff", q);
              c.lineWidth = 1.1 * u;
              c.strokeRect(-hx, -hy, hx * 2, hy * 2);
              e.a(c, 0.8 * q);
              c.beginPath();
              c.moveTo(-hx, -hy);
              c.lineTo(hx, hy);
              c.moveTo(hx, -hy);
              c.lineTo(-hx, hy);
              c.stroke();
            }
            c.restore();
          }
          e.a(c, 0.9 * q);
          c.strokeStyle = "#ff80ff";
          c.lineWidth = 0.8 * u;
          c.beginPath();
          c.arc(px, py, mix(13, 1.5, q) * u, 0, 7);
          c.stroke();
        }
        const f = s - fold;
        if (f < 0) continue;
        const pop = 1 - seg(f, 0, 0.16),
          rest = 1 - ease(seg(t, 0.62, 0.93));
        if (i > 0) {
          const [ox, oy] = at(i - 1),
            run = seg(f, 0, 0.07);
          layered(
            c,
            e,
            rest,
            u,
            [
              [1.8, "#8a2bd6", 0.5],
              [0.6, "#ffc4ff"],
            ],
            () => {
              c.beginPath();
              c.moveTo(ox, oy);
              c.lineTo(mix(ox, px, run), mix(oy, py, run));
            },
          );
        }
        glow(c, e, px, py, (6 + 11 * pop) * u, (6 + 9 * pop) * u, "#ff6bff", (0.35 + 0.65 * pop) * rest);
        e.a(c, rest);
        c.fillStyle = "#ffffff";
        star(c, px, py, (2.6 + 11 * pop) * u, (0.55 + 0.9 * pop) * u, (Math.PI / 2) * (i % 2));
      }
      const s = t - when(n);
      if (s > 0) {
        e.a(c, 1 - seg(s, 0.05, 0.4));
        c.fillStyle = tone("#ffffff", "#c04bff", seg(s, 0, 0.25));
        c.fillRect(x1 - 0.7 * u, 0, 1.4 * u, h);
      }
    },
  });
})();
