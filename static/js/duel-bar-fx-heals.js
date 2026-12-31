// Bar effects for normal heals: one per class, one for items and some for single spells.
// duel-bar-fx.js explains what an effect is and holds the tools they draw with.
(() => {
  const { add, kit } = window.barFx;
  const {
    back,
    blend,
    bloomed,
    cell,
    clamp,
    cool,
    core,
    dist,
    ease,
    field,
    gleam,
    gloss,
    glow,
    GREEN,
    hash,
    inside,
    melt,
    mix,
    noise,
    out,
    over,
    place,
    ramp,
    rgba,
    ridge,
    seam,
    seg,
    settle,
    shine,
    soft,
    spark,
    veil,
    WARM,
  } = kit;

  // Transfusion. Bright blood is pumped back in. One heartbeat fills the whole wound.
  add("transfusion", {
    secs: 1.15,
    room: [0.04, 0.36],
    keep: 0.58,
    beat: 0.15,
    edge(t, e) {
      return t < this.keep ? e.x0 : e.x1;
    },
    // One push: it reaches the end and stays there. A fill that sprang back and forth would read as a second heal.
    push(v) {
      return v <= 0 ? 0 : v >= Math.PI / 18 ? 1 : 1 - Math.exp(-8 * v) * Math.cos(v * 9);
    },
    move(t) {
      const v = t - this.beat,
        b = v < 0 ? 0 : Math.exp(-13 * v) * Math.sin((Math.min(1, v * 22) * Math.PI) / 2);
      return { x: 0, y: 0, size: 1 + 0.012 * b, number: 1 + 0.1 * b };
    },
    draw(c, t, e) {
      inside(c, e);
      const { u, w } = e,
        x0 = e.x0 / u,
        x1 = e.x1 / u,
        S = e.r(1) * 256,
        span = Math.max(1, x1 - x0),
        last = t < this.beat ? 9 : t - this.beat;
      const front = mix(x0, x1, this.push(t - this.beat)),
        slosh = Math.min(5, span * 0.16) * Math.exp(-6 * last),
        fresh = 1 - ease(seg(t, 0.6, 1.09)),
        wet = (this.wet ||= ramp([
          [0, "#5a020a"],
          [0.35, "#c80d1e"],
          [0.65, "#ff3c4a"],
          [0.85, "#ff8f8c"],
          [1, "#fff0ea"],
        ]));
      const run = t - this.beat + 0.14,
        pulse = x =>
          run < 0 || run > 0.5 ? 0 : Math.exp(-Math.pow((x - (x0 - 60 + run * 420)) / 11, 2)) * (1 - run * 1.7);
      field(
        c,
        e,
        [0, 0, Math.min(w, (x1 + 1) * u), e.h],
        (x, y) => {
          const p = pulse(x),
            up = soft(x * 3 - t * 40 + S, y * 4.4),
            gx = soft(x * 3 - t * 40 + S + 5, y * 4.4) - soft(x * 3 - t * 40 + S - 5, y * 4.4),
            gy = soft(x * 3 - t * 40 + S, y * 4.4 + 5) - soft(x * 3 - t * 40 + S, y * 4.4 - 5);
          if (x < x0 - 0.8)
            return p < 0.02
              ? 0
              : veil(
                  gloss(wet, 0.8 + up * 0.3, gx * 2, gy * 2 - (y - 9) * 0.12, 1),
                  p * 0.9 * clamp((x0 - x) / 3 + 0.6),
                ); // the beat travels down the whole bar first
          const lip =
              front +
              slosh * (Math.sin(y * 0.5 + t * 24) * 0.5 + (soft(y * 5, t * 30 + S) - 0.5)) -
              Math.pow((y - 9) / 9, 2) * (1.6 + slosh * 0.5) * fresh,
            d = Math.min(lip, x1) - x;
          if (d <= 0) return 0;
          const edge = d < 4 ? 1 - d / 4 : 0,
            bulge = edge * edge * 1.9,
            bubble = seam(x * 7 - t * 50, y * 7 + S),
            col = gloss(
              wet,
              0.52 + up * 0.55 + p * 0.7 + Math.exp(-last * 9) * 0.3,
              gx * 2.2 * fresh + bulge,
              gy * 2.2 * fresh - (y - 9) * 0.11 * fresh,
              1,
            ),
            foam = edge * clamp(1 - bubble * 3) * 0.5;
          return veil(
            settle(e, shine(col, rgba(255, 220, 212), foam), x, y, 0),
            fresh * melt(e, x, 1 - fresh) * Math.min(1, d * 1.6 + 1 - fresh),
          ); // cools straight to red: a last warm glow would look like one more tick
        },
        { bloom: 0.5 * fresh, px: 16000, key: 90, spread: 5 },
      );
      for (let i = 0; i < 14; i++) {
        const at = 0.3 + (0.66 * i) / 13,
          v = t - this.beat - at * 0.13 - 0.02 * e.r(i),
          life = 0.22 + 0.16 * e.r(i + 20);
        if (v < 0 || v > life) continue;
        const x = mix(x0, x1, at) + (30 + 40 * e.r(i + 40)) * v,
          y = 9 + (e.r(i + 60) - 0.5) * 60 * v + 60 * v * v;
        if (x > x1) continue;
        const z = (0.5 + 0.8 * e.r(i + 80)) * u;
        e.a(c, 1 - seg(v, life * 0.6, life));
        c.fillStyle = "#ff4a52";
        c.beginPath();
        c.arc(x * u, y * u, z, 0, 7);
        c.fill();
        c.fillStyle = "#fff0ea";
        c.beginPath();
        c.arc(x * u - z * 0.3, y * u - z * 0.3, z * 0.3, 0, 7);
        c.fill();
      }
    },
  });

  // Winterbloom. Frost flowers race across the glass and fill the gap. The ice thaws into health.
  add("winterbloom", {
    secs: 1.3,
    room: [0.06, 0.4],
    keep: 0.54,
    edge(t, e) {
      return t < this.keep ? e.x0 : e.x1;
    },
    ferns(e, x0, span) {
      // every branch knows when it grows: [ax, ay, bx, by, from, to, width]
      const list = [],
        n = clamp(Math.round(span / 19), 1, 12);
      const grow = (x, y, a, long, at, deep, wide) => {
        const steps = deep ? 4 : 7,
          bit = long / steps;
        for (let i = 0; i < steps; i++) {
          const nx = x + Math.cos(a) * bit,
            ny = y + Math.sin(a) * bit;
          list.push([x, y, nx, ny, at, at + 0.035, wide * (1 - (i / steps) * 0.7)]);
          x = nx;
          y = ny;
          at += 0.024;
          a += (deep ? 0.03 : 0.07) * (e.r((list.length % 97) + 300) - 0.5) * 2;
          if (deep < 2 && i < steps - 1 && (deep || i % 2 === 0))
            for (const s of [-1, 1])
              grow(
                x,
                y,
                a + s * 1.05,
                long * (deep ? 0.3 : 0.42) * (1 - (i / steps) * 0.75),
                at,
                deep + 1,
                wide * 0.62,
              );
        }
      };
      for (let i = 0; i < n; i++) {
        const p = i / n,
          up = i % 2;
        grow(
          x0 + span * p + 1,
          up ? 17 : 1,
          (up ? -1 : 1) * (0.42 + 0.25 * e.r(i + 400)),
          17 + 5 * e.r(i + 420),
          0.02 + 0.3 * p,
          0,
          0.95,
        );
      }
      return list;
    },
    draw(c, t, e) {
      inside(c, e);
      const { u, x0, x1, W, span, S } = place(e),
        ICE = (this.ice ||= ramp([
          [0, "#0a3a66"],
          [0.3, "#1f86bd"],
          [0.55, "#58c8ee"],
          [0.78, "#bdf0ff"],
          [1, "#ffffff"],
        ])),
        front = mix(x0 - 5, x1 + 8, ease(seg(t, 0.02, 0.5))),
        live = 1 - ease(seg(t, 0.72, 1.1));
      field(
        c,
        e,
        [Math.max(0, x0 - 8) * u, 0, Math.min(W, x1) * u, e.h],
        (x, y) => {
          const d = front + (noise(x * 5, y * 5 + S) - 0.5) * 14 - x;
          if (x < x0 - 0.8)
            return e.still ? 0 : veil(rgba(190, 240, 255), Math.exp((x - x0) / 3.4) * 0.6 * live * seg(t, 0, 0.1));
          if (d <= 0) return 0;
          const px = x * 4.4 + y * 1.6,
            py = y * 4.4 - x * 1.1 + S,
            plate = hash(cell(px, py) * 3.1),
            crack = clamp(1 - seam(px, py) * 7),
            cloud = soft(x * 3 + S, y * 3),
            at = (x - x0) / span,
            k = ease(seg(t, 0.6 + 0.2 * at + 0.1 * (cloud - 0.5), 0.94 + 0.28 * at));
          let col = shine(
            ICE(0.1 + plate * 0.16 + (cloud - 0.5) * 0.3 + (1 - y / 18) * 0.2),
            rgba(200, 240, 255),
            crack * 0.22 + Math.exp(-d / 2.2) * 0.8,
          );
          const drip = k > 0 && k < 1 ? ridge(noise(x * 6 + S, y * 1.2 - t * 60), 6) * 0.5 : 0;
          return veil(settle(e, shine(col, rgba(255, 255, 255), drip), x, y, k), Math.min(1, d * 0.8));
        },
        { bloom: 0.16 * live, px: 18000, key: 200, spread: 4 },
      );
      if (live > 0) {
        const lines = (e.memo.ferns ||= this.ferns(e, x0, span));
        bloomed(
          c,
          e,
          [Math.max(0, x0 - 2) * u, 0, Math.min(W, x1 + 1) * u, e.h],
          0.5,
          g => {
            g.scale(u, u);
            g.beginPath();
            g.rect(x0 - 1, 0, span + 1, 18);
            g.clip();
            g.strokeStyle = "#f4fdff";
            for (let w = 0; w < 3; w++) {
              g.lineWidth = [0.95, 0.6, 0.38][w];
              g.beginPath();
              for (const [ax, ay, bx, by, from, to, wide] of lines) {
                if ((wide > 0.75 ? 0 : wide > 0.45 ? 1 : 2) !== w || t < from) continue;
                const q = Math.min(1, (t - from) / (to - from));
                g.moveTo(ax, ay);
                g.lineTo(ax + (bx - ax) * q, ay + (by - ay) * q);
              }
              g.stroke();
            }
          },
          { spread: 2.4, a: live * e.fade },
        );
      }
      for (let i = 0; i < 8; i++) {
        const born = 0.16 + 0.6 * e.r(i + 20),
          q = seg(t, born, born + 0.3);
        if (q <= 0 || q >= 1) continue;
        const x = mix(e.x0, e.x1, e.r(i + 40));
        if (x > front * u) continue;
        spark(
          c,
          x,
          e.h * (0.15 + 0.7 * e.r(i + 60)),
          (0.6 + 0.8 * e.r(i + 80)) * u * Math.sin(q * Math.PI),
          1,
          e,
          "#ffffff",
        );
      }
    },
  });

  // Smokescreen. Smoke swallows the gap, something glints inside, and when it parts the wound is
  // gone.
  add("smokescreen", {
    secs: 1.3,
    room: [-0.14, 0.18],
    keep: 0.5,
    edge(t, e) {
      return t < this.keep ? e.x0 : e.x1;
    },
    draw(c, t, e) {
      inside(c, e);
      const { u, x0, x1, W, span, S } = place(e),
        reach = Math.min(W, x1 + 24),
        from = Math.max(0, x0 - 20),
        fill = out(seg(t, 0, 0.34)),
        part = seg(t, 0.5, 1.02),
        glint = Math.max(...[0.2, 0.31, 0.42].map(at => (t < at ? 0 : Math.exp(-13 * (t - at)))));
      const smoke = (x, y) => {
        const wx = x + soft(x * 1.5 - t * 30, y * 2 + S) * 11,
          wy = y + soft(y * 2 + S, x * 1.5 + t * 26) * 8;
        return (
          soft(wx * 2.7 - t * 40, wy * 3.4 + t * 24 + S) * 0.62 + noise(wx * 4.6 - t * 66, wy * 5.4 + t * 40) * 0.38
        );
      };
      const heart = mix(x0, (x0 + x1) / 2, fill),
        wide = mix(3, span / 2 + 9, fill);
      field(
        c,
        e,
        [from * u, 0, reach * u, e.h],
        (x, y) => {
          const at = (x - x0) / span,
            n = smoke(x, y),
            off = Math.max(0, Math.abs(x - heart) - wide) / 9,
            open = part > 0 ? part * 2.3 - at * 0.75 - 0.25 : -1,
            thick =
              clamp((1.12 - off * 1.35 + (n - 0.5) * 1.7 - Math.max(0, open + 0.5) * 1.25) * 1.9) * seg(t, 0, 0.05);
          let col = 0;
          if (part > 0 && x >= x0 - 0.8 && x < x1) {
            col = gleam(
              y,
              rgba(255, 214, 84),
              0.6 * melt(e, x, part) * clamp(1.2 - Math.abs(open - 0.3) * 1.6) * (1 - seg(t, 1, 1.2)),
            );
            if (e.still) col = settle(e, col, x, y, 0);
          }
          if (thick <= 0.004) return col;
          const lit2 = clamp(0.4 + (n - smoke(x - 2.4, y - 3)) * 0.75 + (n - 0.5) * 0.75 + (9 - y) * 0.016),
            edge = thick * (1 - thick) * 3,
            fog = shine(
              blend(blend(rgba(20, 20, 32), rgba(92, 96, 122), lit2 * 1.7), rgba(178, 182, 204), clamp(lit2 * 2 - 1)),
              rgba(255, 224, 96),
              edge * 0.4 * seg(t, 0.5, 0.62) + glint * 0.32 * n,
            );
          return over(col, fog, thick * (e.still && !col ? 0.7 : 1));
        },
        { bloom: 0.3, px: 18000, key: 190, spread: 4, feather: 0 },
      );
      for (let i = 0; i < 3; i++) {
        const v = t - [0.2, 0.31, 0.42][i];
        if (v < 0 || v > 0.2) continue;
        const k = 1 - v / 0.2,
          x = mix(x0, x1, [0.28, 0.74, 0.5][i]),
          y = [6, 12, 8][i],
          a = [-0.5, 0.4, -0.2][i];
        c.save();
        c.translate(x * u, y * u);
        c.rotate(a);
        c.scale(u, u);
        e.a(c, k);
        c.fillStyle = "#fffbe0";
        c.beginPath();
        const L = 13 * (1 - k * 0.4);
        c.moveTo(-L, 0);
        c.quadraticCurveTo(0, -0.9 * k, L, 0);
        c.quadraticCurveTo(0, 0.9 * k, -L, 0);
        c.fill();
        c.restore();
        glow(c, e, x * u, y * u, 9 * u, 7 * u, "#ffe867", k * 0.8);
      }
    },
  });

  // Soul Siphon. Stolen souls stream in from the enemy's side as fel light, and the bar drinks
  // them.
  add("siphon", {
    secs: 1.3,
    room: [0.1, 0.64],
    keep: 0.66,
    edge(t, e) {
      return t < this.keep ? e.x0 : e.x1;
    },
    draw(c, t, e) {
      inside(c, e);
      const { u, x0, x1, W, span, S } = place(e),
        thick = mix(0.42, 1, seg(e.pow, 0.4, 0.75)),
        far = Math.min(W, x1 + 26 + 52 * thick),
        front = mix(x0, x1 + 7, ease(seg(t, 0.14, 0.7))),
        pull = seg(t, 0, 0.16) * (1 - ease(seg(t, 0.56, 0.82))),
        FEL = (this.fel ||= ramp([
          [0, "#1a0b3a"],
          [0.2, "#2f1f6a"],
          [0.42, "#3f9a1c"],
          [0.64, "#9cf52e"],
          [0.84, "#e8ffa0"],
          [1, "#ffffff"],
        ])),
        GLEAM = (this.gleam ||= ramp([
          [0, "#2a1470", 0],
          [0.2, "#5a46c8", 0.7],
          [0.45, "#66d01e", 0.95],
          [0.72, "#c8ff5e", 1],
          [1, "#ffffff", 1],
        ]));
      const mid = (x, q) =>
        9 +
        Math.sin(x * 0.13 + t * 17 + q) * 3.8 * clamp((x - front) / 22) * thick +
        (soft(x * 2.2 + t * 110, S + q * 40) - 0.5) * 5 * thick;
      // Each thread's centre and width depend on the column and time, never the row.
      // The field samples at most two columns per CSS pixel.
      const threads = (e.memo.threads ||= new Float64Array(6 * Math.max(2, Math.ceil(far * u * 2))));
      field(
        c,
        e,
        [Math.max(0, x0 - 9) * u, 0, far * u, e.h],
        (x, y, index, column) => {
          const d = front - x + (soft(y * 5, t * 34 + S) - 0.5) * 5;
          let col = 0;
          if (x < x0 - 0.8)
            return e.still
              ? 0
              : veil(rgba(150, 240, 60), Math.exp((x - x0) / 4) * 0.55 * seg(t, 0.1, 0.25) * (1 - seg(t, 0.7, 1)));
          if (d > 0 && x < x1) {
            const wx = x + soft(y * 3 + S, x * 2.4) * 9,
              a = noise(wx * 2.3 + t * 58, y * 3.6 + S),
              b = noise(wx * 4.6 + t * 90, y * 6 + S + 60),
              vein = ridge(a, 6),
              at = (x - x0) / span;
            col = settle(
              e,
              shine(
                FEL(0.24 + a * 0.34 + (b - 0.5) * 0.34 + Math.exp(-d / 5) * 0.42 + (1 - y / 18) * 0.08),
                rgba(230, 255, 150),
                vein * 0.55,
              ),
              x,
              y,
              ease(seg(t, 0.64 + 0.2 * at, 0.98 + 0.24 * at)),
            );
          }
          if (x > front - 3 && pull > 0) {
            // the stream itself, twisted out of three threads
            const reach = clamp((far - x) / 16) * pull;
            let v = 0;
            for (let q = 0; q < 3; q++) {
              const i = column * 6 + q * 2;
              if (index === column) {
                threads[i] = mid(x, q * 2.1);
                threads[i + 1] = (1.1 + 1.5 * noise(x * 1.6 + t * 170, q * 60 + S)) * (0.35 + 0.65 * thick);
              }
              const g = (y - threads[i]) / threads[i + 1];
              v = Math.max(v, 1.2 * Math.exp(-g * g));
            }
            col = shine(col, GLEAM(v * reach * (0.55 + 0.7 * noise(x * 3 + t * 210, y * 5 + S))), 1);
          }
          return col;
        },
        { bloom: 0.5 * (1 - seg(t, 0.72, 1.05)), px: 20000, key: 130, spread: 5 },
      );
      for (let i = 0; i < Math.round(3 + 4 * thick); i++) {
        // the souls: a head, two hollow eyes and a tail
        const born = 0.0 + 0.07 * i,
          q = seg(t, born, born + 0.3);
        if (q <= 0 || q >= 1) continue;
        const goal = mix(x0, x1, ease(seg(born + 0.3, 0.14, 0.66))),
          x = mix(far + 4, goal, Math.pow(q, 1.25)),
          y = mid(x, i * 2.1),
          z = (2.3 + 0.9 * e.r(i + 20)) * (1 - 0.4 * q) * (0.55 + 0.45 * thick),
          a = Math.min(1, q * 6) * Math.min(1, (1 - q) * 6);
        c.save();
        c.translate(x * u, y * u);
        c.scale(u, u);
        const tail = c.createLinearGradient(0, 0, 15, 0);
        tail.addColorStop(0, "rgba(220,255,130,.9)");
        tail.addColorStop(1, "rgba(120,90,230,0)");
        e.a(c, a);
        c.fillStyle = tail;
        c.beginPath();
        c.moveTo(-z, 0);
        c.bezierCurveTo(-z, -z * 1.25, z, -z, 5, -z * 0.5 + Math.sin(t * 30 + i));
        c.quadraticCurveTo(10, Math.sin(t * 24 + i) * 2, 15, Math.sin(t * 20 + i) * 2.4);
        c.quadraticCurveTo(9, z * 0.6, 5, z * 0.6);
        c.bezierCurveTo(z, z, -z, z * 1.25, -z, 0);
        c.fill();
        c.fillStyle = "#14300a";
        for (const s of [-1, 1]) {
          c.beginPath();
          c.ellipse(-z * 0.3, s * z * 0.4, z * 0.24, z * 0.2, 0, 0, 7);
          c.fill();
        }
        c.restore();
      }
    },
  });

  // Overgrowth. A vine runs along the bar, leaves open behind it and melt into new health.
  add("overgrowth", {
    secs: 1.2,
    room: [0.06, 0.58],
    edge: (t, e) => mix(e.x0, e.x1, ease(seg(t, 0.1, 0.62))),
    draw(c, t, e) {
      inside(c, e);
      const { x0, x1, cw, h, u } = e,
        at = e.still ? x1 : this.edge(t, e),
        melt = ease(seg(t, 0.7, 1.12));
      cool(
        c,
        e,
        x0,
        at,
        [
          [0, "#5f9a34"],
          [0.5, "#2c6a1e"],
          [1, "#143c10"],
        ],
        1 - ease(seg(t, 0.6, 1.05)),
      );
      const line = x => h * 0.5 + Math.sin(((x - x0) / u) * 0.23 + 1) * 3.4 * u,
        tip = mix(x0 - 2 * u, x1, ease(seg(t, 0, 0.5)));
      c.beginPath();
      for (let x = x0 - 2 * u; x <= tip; x += 1.5) c.lineTo(x, line(x));
      e.a(c, 1 - melt);
      c.strokeStyle = "#16330c";
      c.lineWidth = 2.8 * u;
      c.stroke();
      c.strokeStyle = "#86c24a";
      c.lineWidth = 1.4 * u;
      c.stroke();
      const n = Math.max(2, Math.round(cw / (5 * u)));
      for (let i = 0; i < n; i++) {
        const p = (i + 0.4) / n,
          x = x0 + p * cw,
          open = back(seg(t, 0.06 + p * 0.44, 0.26 + p * 0.44));
        const gone = ease(seg(t, 0.66 + p * 0.22, 0.92 + p * 0.22));
        if (open <= 0 || gone >= 1) continue;
        const side = i % 2 ? 1 : -1,
          size = (8.4 + 2.6 * e.r(i)) * u * open;
        c.save();
        c.translate(x, line(x));
        c.rotate(side * (0.62 + 0.4 * e.r(i + 20)) + Math.sin(t * 9 + i) * 0.07);
        c.scale(size, size);
        e.a(c, 1 - gone);
        const leaf = c.createLinearGradient(0, -0.4, 0, 0.4);
        leaf.addColorStop(0, i % 3 ? "#c9f07a" : "#e8f7a0");
        leaf.addColorStop(0.5, "#6cbb3a");
        leaf.addColorStop(0.52, "#4a9a2c");
        leaf.addColorStop(1, "#2c6f1f");
        c.fillStyle = leaf;
        c.beginPath();
        c.moveTo(0, 0);
        c.bezierCurveTo(0.25, -0.5, 0.75, -0.4, 1, 0);
        c.bezierCurveTo(0.75, 0.4, 0.25, 0.5, 0, 0);
        c.fill();
        c.strokeStyle = "#17380d";
        c.lineWidth = 0.07;
        c.stroke();
        c.restore();
      }
    },
  });

  // Liquid Sunlight. Light pours down the bar like honey, throws ripples of brightness on the
  // glass, and sets.
  add("sunlight", {
    secs: 1.4,
    room: [-0.1, 0.38],
    keep: 0.62,
    edge(t, e) {
      return t < this.keep ? e.x0 : e.x1;
    },
    draw(c, t, e) {
      inside(c, e);
      const { u, w } = e,
        x0 = e.x0 / u,
        x1 = e.x1 / u,
        S = e.r(1) * 256,
        q = seg(t, 0.02, 0.56),
        front = mix(x0 - 7, x1, out(q)),
        rush = 1 - q,
        wave = 6.5 * rush + 1.2 * Math.exp(-3 * Math.max(0, t - 0.5)) * Math.cos((t - 0.5) * 22);
      const GOLD = (this.gold ||= ramp([
        [0, "#a65a08"],
        [0.28, "#e99a17"],
        [0.52, "#ffcb42"],
        [0.76, "#ffea94"],
        [1, "#fffdf0"],
      ]));
      field(
        c,
        e,
        [Math.max(0, x0 - 46) * u, 0, Math.min(w, (x1 + 5) * u), e.h],
        (x, y) => {
          const lip =
              front +
              (y - 9) * 0.62 * wave * 0.18 +
              Math.sin(y * 0.42 - t * 15) * wave * 0.34 +
              (soft(y * 5, t * 40 + S) - 0.5) * wave * 0.8,
            d = lip - x;
          const wx = x + soft(y * 4, x * 3 + t * 40) * 5,
            a = soft(wx * 4.2 - t * 60 + S, y * 5 + t * 26),
            b = soft(wx * 4.8 + t * 44, y * 4.6 - t * 34 + S),
            web = ridge(a, 5) * 0.62 + ridge(b, 5) * 0.62 + ridge(a, 2) * ridge(b, 2) * 0.8;
          if (x < x0 - 0.8) {
            if (e.still) return 0;
            const k = Math.exp((x - x0) / 15) * (1 - ease(seg(t, 0.5, 1.1)));
            return veil(rgba(255, 196, 70), k * (0.25 + web * 0.55));
          } // the old health lies under its light
          if (d < 0 || x > x1) return d > -3 && x < x1 + 3 ? veil(rgba(255, 190, 70), (1 + d / 3) * 0.3 * rush) : 0;
          const deep = 0.72 - (y / 18) * 0.42,
            skin = Math.exp(-d * 1.5) + 0.8 * Math.exp(-y * 1.3),
            k = seg(
              t,
              0.66 + (0.26 * (x - x0)) / Math.max(1, x1 - x0),
              1.06 + (0.28 * (x - x0)) / Math.max(1, x1 - x0),
            );
          return settle(
            e,
            shine(
              GOLD(deep * 0.55 + web * 0.46 + skin * 0.4),
              rgba(255, 250, 224),
              Math.pow(Math.min(1, web), 4) * 0.6,
            ),
            x,
            y,
            ease(k),
          );
        },
        { bloom: 0.55 * (1 - seg(t, 0.8, 1.25)), px: 16000, key: 150, spread: 5 },
      );
      for (let i = 0; i < 12; i++) {
        const born = 0.1 + 0.55 * e.r(i + 20),
          s = seg(t, born, born + 0.34);
        if (s <= 0 || s >= 1) continue;
        spark(
          c,
          mix(e.x0, e.x1, e.r(i + 40)),
          e.h * (0.15 + 0.7 * e.r(i + 60)),
          (0.6 + 0.9 * e.r(i + 80)) * u * Math.sin(s * Math.PI),
          front * u > mix(e.x0, e.x1, e.r(i + 40)) ? 1 : 0,
          e,
          "#ffffff",
        );
      }
    },
  });

  // Vigil. Candles light one after another along the wound, and their white glow becomes health.
  add("vigil", {
    secs: 1.3,
    room: [-0.02, 0.42],
    keep: 0.73,
    edge(t, e) {
      return t < this.keep ? e.x0 : e.x1;
    },
    draw(c, t, e) {
      inside(c, e);
      const { u, x0, x1, W, span, S } = place(e),
        n = clamp(Math.round(span / 10), 1, 24),
        gap = span / n,
        PEARL = (this.pearl ||= ramp([
          [0, "#4b4468"],
          [0.3, "#9a90bd"],
          [0.58, "#e6dcf0"],
          [0.8, "#fffaf0"],
          [1, "#ffffff"],
        ])),
        FLAME = (this.flame ||= ramp([
          [0, "#6a5cc8", 0],
          [0.2, "#a99cf0", 0.7],
          [0.42, "#ffd9a0", 1],
          [0.7, "#fff4d8", 1],
          [1, "#ffffff", 1],
        ]));
      const lit1 = i => 0.02 + 0.3 * (n > 1 ? i / (n - 1) : 0),
        join = ease(seg(t, 0.56, 0.8));
      field(
        c,
        e,
        [Math.max(0, x0 - 9) * u, 0, Math.min(W, x1 + 9) * u, e.h],
        (x, y) => {
          const p = (x - x0) / gap,
            near = clamp(Math.floor(p), 0, n - 1);
          let wash = 0,
            flame = 0,
            wax = 0;
          for (let i = Math.max(0, near - 1); i <= Math.min(n - 1, near + 1); i++) {
            const v = t - lit1(i);
            if (v < 0) continue;
            const cx = x0 + (i + 0.5) * gap,
              up = back(seg(v, 0, 0.16)),
              sway = (soft(i * 37 + S, t * 60) - 0.5) * 2.6,
              tall = (9.4 + 2.6 * noise(i * 53, t * 90 + S)) * up * (1 + 0.5 * join),
              base = 14.4,
              k = (base - y) / tall,
              dx = x - cx - sway * Math.max(0, k) * Math.max(0, k);
            wash = Math.max(
              wash,
              seg(v, 0.03, 0.3) * 1.05 -
                (Math.sqrt(dx * dx + (y - 8) * (y - 8) * 0.5) / (gap * 0.5 + 6)) * (1.02 - join * 0.8),
            );
            if (k > -0.12 && k < 1) {
              const wide = 2.3 * up * Math.sqrt(Math.max(0, k + 0.12)) * Math.pow(1 - k, 0.75) * 1.7;
              flame = Math.max(
                flame,
                (1 - Math.abs(dx) / Math.max(0.1, wide)) * 1.35 * (0.55 + 0.6 * (1 - Math.abs(k - 0.3))),
              );
            }
            if (y > base && Math.abs(x - cx) < 1.7)
              wax = Math.max(wax, 0.55 + 0.4 * (1 - Math.abs(x - cx + 0.6) / 1.7));
          }
          wash = clamp(wash);
          const out1 = x < x0 - 0.8 ? (x0 - x) / 8 : x > x1 ? (x - x1) / 7 : 0;
          if (out1 > 0) return veil(rgba(236, 226, 255), wash * (1 - out1) * 0.42 * (1 - seg(t, 0.7, 1)));
          const at = (x - x0) / span,
            k = ease(seg(t, 0.72 + 0.14 * at, 1.02 + 0.2 * at));
          let col = veil(
            PEARL(0.04 + wash * 0.4 + join * 0.16 + (soft(x * 4 + S, y * 4 + t * 26) - 0.5) * 0.3 + (1 - y / 18) * 0.1),
            Math.min(1, wash * 1.5 + join),
          );
          if (wax > 0) col = blend(col || rgba(60, 54, 70), rgba(255, 246, 226), wax * (1 - join));
          if (flame > 0) col = shine(col, FLAME(flame), 1 - 0.75 * join);
          return k > 0 ? settle(e, col | 0xff000000, x, y, k) : e.still ? settle(e, col, x, y, 0) : col;
        },
        { bloom: 0.22 * (1 - seg(t, 0.75, 1.1)), px: 20000, key: 175, spread: 4 },
      );
      for (let i = 0; i < 9; i++) {
        const born = 0.3 + 0.5 * e.r(i + 20),
          q = seg(t, born, born + 0.4);
        if (q <= 0 || q >= 1) continue;
        e.a(c, Math.sin(q * Math.PI));
        c.fillStyle = "#ffffff";
        c.beginPath();
        c.arc(
          mix(e.x0, e.x1, e.r(i + 40)) + Math.sin(q * 6 + i) * u,
          (13 - 13 * q) * u,
          (0.35 + 0.4 * e.r(i + 60)) * u,
          0,
          7,
        );
        c.fill();
      }
    },
  });

  // Rawhide. Two flaps of hide are pulled over the wound. A bone needle laces them shut, and every
  // stitch draws the seam tighter.
  add("rawhide", {
    keep: 0.83,
    edge(t, e) {
      return t < this.keep ? e.x0 : e.x1;
    },
    secs: 1.45,
    room: [-0.1, 0.22],
    draw(c, t, e) {
      inside(c, e);
      const { u, x0, x1, span, S } = place(e),
        HIDE = (this.hide ||= ramp([
          [0, "#1c0d05"],
          [0.25, "#4b2911"],
          [0.5, "#8f5a2b"],
          [0.72, "#c98f52"],
          [0.9, "#efc994"],
          [1, "#fff0d2"],
        ])),
        n = clamp(Math.round(span / 6.6), 1, 40),
        gap = span / n,
        shut = ease(seg(t, 0, 0.2)),
        sew = q => 0.16 + 0.6 * q,
        head = clamp((t - 0.16) / 0.6),
        X = x0 + span * head * 1.06;
      const tight = x => ease(seg(t, sew((x - x0) / span) + 0.03, sew((x - x0) / span) + 0.16)),
        line = x => 9 + 1.5 * Math.sin(x * 0.11 + S) + 0.5 * Math.sin(x * 0.41);
      field(
        c,
        e,
        [Math.max(0, x0 - 0.5) * u, 0, x1 * u, e.h],
        (x, y) => {
          if (x < x0 - 0.5) return 0;
          const k = tight(x),
            lip = mix(12, mix(2.1, 0.16, k), shut) + (soft(x * 7 + S, y > 9 ? 9 : 200) - 0.5) * 1.1 * (1 - k * 0.7),
            v = y - line(x),
            d = Math.abs(v) - lip,
            at = (x - x0) / span;
          if (d < 0) {
            const heals = ease(seg(t, 0.84 + 0.14 * at, 1.1 + 0.16 * at));
            return heals > 0 ? settle(e, rgba(26, 5, 4), x, y, heals) : veil(rgba(26, 5, 4), 0.85 * shut);
          }
          const g = (x - x0) / gap,
            i = Math.floor(g),
            f = (g - i - 0.5) * gap,
            // the hide gathers where a stitch pulls it
            pull = Math.exp((-f * f) / 2.4) * Math.exp(-Math.pow((d - 2.2) / 2.4, 2)) * k;
          const pore = core(x * 9 + S, y * 9),
            crease = seam(x * 3.2 + S, y * 3.2 + 60),
            wx = x + 5 * soft(x * 1.6, y * 2 + S),
            big = soft(wx * 2.6 + S, y * 2.6),
            bx = soft(wx * 2.6 + S + 2, y * 2.6) - big,
            by = soft(wx * 2.6 + S, y * 2.6 + 2) - big,
            side = v > 0 ? 1 : -1;
          let light =
            0.47 +
            (big - 0.5) * 0.3 -
            (bx + by) * 2 +
            (crease < 0.1 ? -0.13 : 0) +
            (pore < 0.16 ? -0.1 : 0) +
            (noise(x * 11, y * 11) - 0.5) * 0.12;
          light +=
            side * -0.24 * Math.exp(-d / 1.1) +
            0.16 * Math.exp(-Math.pow((d - 0.6) / 0.5, 2)) -
            pull * 0.1 +
            Math.sin(f * 2.1) * pull * 0.22 * side;
          const hole = dist(f, (d - 2.3) * 1.1);
          if (hole < 0.85 && t > sew(g / n) - 0.1) light *= 0.24;
          return settle(
            e,
            veil(HIDE(light), Math.min(1, shut * 1.6)),
            x,
            y,
            ease(seg(t, 0.86 + 0.14 * at, 1.18 + 0.2 * at)),
          );
        },
        { bloom: 0.1, px: 24000, key: 200 },
      );
      const gone = 1 - ease(seg(t, 0.98, 1.28));
      if (gone <= 0) return;
      // the sinew: crossed over the seam on top, and out of sight below
      const hole = (i, top) => {
        const x = x0 + (i + 0.5) * gap,
          k = tight(x);
        return [x, line(x) + (top ? -1 : 1) * (mix(2.1, 0.2, k) + 2.3)];
      };
      const strand = (a, b, part) => {
        const x = mix(a[0], b[0], part),
          y = mix(a[1], b[1], part),
          sag = 0.5;
        for (const [dx, dy, w, col, al] of [
          [0.35, 0.75, 1.35, "#140803", 0.6],
          [0, 0, 1.25, "#a8895c", 1],
          [-0.08, -0.24, 0.55, "#fff3d6", 0.95],
        ]) {
          e.a(c, gone * al);
          c.strokeStyle = col;
          c.lineWidth = w * u;
          c.beginPath();
          c.moveTo((a[0] + dx) * u, (a[1] + dy) * u);
          c.quadraticCurveTo(((a[0] + x) / 2 + dx + sag) * u, ((a[1] + y) / 2 + dy) * u, (x + dx) * u, (y + dy) * u);
          c.stroke();
        }
      };
      for (const up of [1, 0])
        for (let i = 0; i < n; i++) {
          const v = (t - sew((i + 0.5) / n)) / 0.07;
          if (v <= 0) continue;
          if (n === 1) strand(hole(0, up), hole(0, !up), Math.min(1, v));
          else if (i < n - 1) strand(hole(i, up), hole(i + 1, !up), Math.min(1, v));
        }
      if (head > 0 && head < 1) {
        const y = line(X) + 3.6 * Math.sin((X / gap) * Math.PI),
          a = Math.cos((X / gap) * Math.PI) * 0.7;
        c.save();
        c.translate(X * u, y * u);
        c.rotate(a);
        for (const [dy, w, col] of [
          [0.7, 1, "rgba(0,0,0,.5)"],
          [0, 1, "#cbb892"],
          [-0.22, 0.5, "#fffbea"],
        ]) {
          e.a(c, 1);
          c.fillStyle = col;
          c.beginPath();
          c.moveTo(-6 * u, (dy - 0.75 * w) * u);
          c.quadraticCurveTo(-2 * u, (dy - 1 * w) * u, 5.4 * u, dy * u);
          c.quadraticCurveTo(-2 * u, (dy + 1 * w) * u, -6 * u, (dy + 0.75 * w) * u);
          c.fill();
        }
        c.fillStyle = "#2a1608";
        c.beginPath();
        c.ellipse(-4.3 * u, 0, 0.8 * u, 0.28 * u, 0, 0, 7);
        c.fill();
        c.restore();
      }
    },
  });

  // Clearwater. A mountain stream rushes down the bar, foam first. When it runs off, the health is
  // there.
  add("clearwater", {
    secs: 1.25,
    room: [-0.1, 0.26],
    keep: 0.5,
    edge(t, e) {
      return t < this.keep ? e.x0 : e.x1;
    },
    draw(c, t, e) {
      inside(c, e);
      const { u, x0, x1, W, span, S } = place(e),
        SEA = (this.sea ||= ramp([
          [0, "#03304e"],
          [0.28, "#0a6a93"],
          [0.52, "#1cb2cf"],
          [0.74, "#7cece6"],
          [0.9, "#dafff8"],
          [1, "#ffffff"],
        ])),
        lead = mix(x0 - 2, x1 + 9, out(seg(t, 0, 0.46)));
      const streaks = (a, d) =>
          noise(a * 1.5 - t * 62 + S, d * 4.2 + 6 * soft(a * 2, S)) * 0.62 + noise(a * 3.6 - t * 110, d * 9 + S) * 0.38,
        puff = (x, y) => soft(x * 4.4 - t * 76, y * 4.4 + S) * 0.5 + noise(x * 8 - t * 110, y * 8 + t * 40) * 0.5;
      field(
        c,
        e,
        [Math.max(0, x0 - 14) * u, 0, Math.min(W, x1 + 1) * u, e.h],
        (x, y) => {
          const d = lead + 2.4 * Math.sin(y * 0.5 + t * 16) + (soft(y * 6, t * 60) - 0.5) * 6 - x,
            flow = streaks(x + 6 * soft(y * 4, x * 2), y + 5 * soft(x * 2.4 - t * 30, S)),
            lace = ridge(flow, 6);
          if (x < x0 - 0.8)
            return e.still
              ? 0
              : veil(
                  SEA(0.55 + lace * 0.4),
                  Math.exp((x - x0) / 6) * 0.7 * seg(t, 0, 0.08) * (1 - ease(seg(t, 0.5, 0.85))),
                );
          if (d <= 0) return 0;
          const at = (x - x0) / span,
            drain = seg(t, 0.52 + 0.16 * at, 0.92 + 0.24 * at),
            line =
              18 * drain * 1.3 -
              2 +
              (1.6 * Math.sin(x * 0.24 + t * 11) + (soft(x * 4, t * 50) - 0.5) * 5) * (1 - drain * 0.5),
            wet = drain > 0 ? clamp((y - line) / 1.2) : 1,
            surf = drain > 0 ? Math.exp(-Math.pow((y - line - 0.6) / 1.5, 2)) : 0;
          const p = puff(x, y),
            white = clamp(Math.exp(-d / 4) * 1.25 * (0.55 + p) + surf * 1.05);
          let col = shine(SEA(0.66 - (y / 18) * 0.34 + (flow - 0.5) * 0.55), rgba(225, 255, 248), lace * 0.6);
          if (white > 0.02)
            col = blend(
              col,
              blend(
                rgba(120, 196, 214),
                rgba(255, 255, 255),
                clamp(0.66 + (p - puff(x - 1, y - 1.5)) * 1.7 + (p - 0.5) * 0.5),
              ),
              white,
            );
          const sheer = e.still ? ease((x - x0) / (span * 0.8)) : 1;
          col = veil(col, sheer);
          return wet >= 1
            ? col
            : over(settle(e, blend(col | 0xff000000, WARM, 0.6), x, y, clamp(drain * 1.5 + 0.4)), col, wet);
        },
        { bloom: 0.3 * (1 - seg(t, 0.6, 1)), px: 18000, key: 180 },
      );
      for (let i = 0; i < 12; i++) {
        const born = 0.05 + 0.4 * e.r(i + 20),
          v = t - born,
          life = 0.24 + 0.2 * e.r(i + 40);
        if (v < 0 || v > life) continue;
        const x = mix(x0, x1 + 8, out(born / 0.46)) + (20 + 30 * e.r(i + 60)) * v,
          y = 8 - (30 + 34 * e.r(i + 80)) * v + 190 * v * v;
        if (x > x1) continue;
        const z = (0.4 + 0.7 * e.r(i + 100)) * u;
        e.a(c, 1 - v / life);
        c.fillStyle = "#d4fff8";
        c.beginPath();
        c.arc(x * u, y * u, z, 0, 7);
        c.fill();
      }
    },
  });

  // Corrupted ground, for the Death Knight's heals: black crust with blood glowing in its cracks.
  const ROT = ramp([
    [0, "#040103"],
    [0.24, "#150409"],
    [0.46, "#45060f"],
    [0.7, "#a30a1c"],
    [0.88, "#ec2230"],
    [1, "#ff8a78"],
  ]);
  // What rises off it: black smoke, lit red from below.
  const FUME = ramp([
    [0, "#0a0406", 0],
    [0.26, "#1c0a0f", 0.62],
    [0.55, "#3f0d16", 0.76],
    [0.82, "#840f1e", 0.8],
    [1, "#d8242f", 0.88],
  ]);
  // Rotten blood in the ground at (x, y): 0 is dead and black, 1 glows.
  function rotten(x, y, heat) {
    const w = soft(x * 0.6 + 31, y * 0.6 + 7) * 70,
      clot = soft(x + w, y + w * 0.7),
      vein = ridge(soft(x * 0.8 - w * 0.6 + 120, y * 0.8 + w), 9);
    return 0.1 + clot * clot * (0.42 + 0.22 * heat) + vein * (0.14 + 0.36 * heat) * (0.4 + 0.6 * clot);
  }
  // The ground in the healed piece at (x, y). It wells up from below while `up` goes from 0 to 1, and
  // its crust crumbles off the new health while `off` does, next to the old health first.
  function rot(e, { x0, x1, S }, x, y, t, up, off, heat) {
    if (x < x0 - 0.8 || x > x1) return 0;
    const far = clamp((x - x0) / Math.max(24, x1 - x0)),
      n = noise(x * 2.6 + S, y * 2.6 + t * 9),
      stand = up * 27 - (18 - y) - soft(x * 5 + S, t * 34) * 9;
    if (stand <= 0) return 0;
    const lip = stand < 2.6 && up < 1 ? 1 - stand / 2.6 : 0;
    // Rests of crust, with a glowing seam where they break off.
    const left = off > 0 ? (n + 0.12 - clamp(off * 1.75 - far * 0.55) * 1.22) * 6 : 1;
    if (left <= 0) return 0;
    const seamOff = off > 0 && left < 1.2 ? 1 - left / 1.2 : 0;
    const v = Math.max(rotten(x * 3.4 + S, y * 3.8 - t * 30, heat) + lip * 0.55, seamOff * 0.55);
    const q = veil(ROT(v), Math.min(1, left) * Math.min(1, stand * 1.5));
    return e.still ? veil(q, ease((x - x0) / Math.max(1, (x1 - x0) * 0.8))) : q;
  }
  // The critical heal corrupts its ground the same way.
  Object.assign(kit, { FUME, ROT, rot });

  // Corrupted Ground. The ground under the wound rots and boils up black, and under its crust there is
  // blood again. The bar and its number stay still.
  add("corruptedground", {
    secs: 1.25,
    room: [0, 0.32],
    keep: 0.42,
    edge(t, e) {
      return t < this.keep ? e.x0 : e.x1;
    },
    draw(c, t, e) {
      const at = place(e),
        { u, x0, x1, W, S } = at,
        up = ease(seg(t, -0.04, 0.32)),
        off = seg(t, 0.42, 1.08),
        heat = 0.25 + 0.75 * ease(seg(t, 0.2, 0.42)) * (1 - 0.5 * seg(t, 0.6, 1)),
        breath = seg(t, 0.02, 0.2) * (1 - ease(seg(t, 0.56, 1.18)));
      glow(c, e, ((x0 + x1) / 2) * u, 10 * u, ((x1 - x0) * 0.6 + 14) * u, 26 * u, "#b00a1c", 0.62 * breath);
      if (!e.still)
        field(
          c,
          e,
          [(x0 - 10) * u, -26 * u, (x1 + 10) * u, 0],
          (x, y) => {
            const high = -y / 26,
              sway = (soft(y * 3 + t * 46, S + 90) - 0.5) * 12 * high,
              n =
                soft((x + sway) * 4.6 + S, y * 2.6 + t * 74) * 0.62 + noise((x + sway) * 7, y * 5 + t * 104 + S) * 0.38,
              side = clamp((x - x0 + 10) / 10) * clamp((x1 + 10 - x) / 10);
            return FUME(((n - 0.2 - high * 0.34) * 1.62 + (1 - high) * 0.16) * side);
          },
          { a: breath, px: 9000 },
        );
      c.save();
      inside(c, e);
      // The rot throws veins into the old health, and they shrink back.
      const reach = 15 * ease(seg(t, 0.04, 0.3)) * (1 - ease(seg(t, 0.45, 0.7)));
      if (reach > 0.5 && !e.still && x0 > 2)
        field(
          c,
          e,
          [Math.max(0, x0 - 17) * u, 0, x0 * u, e.h],
          (x, y) => {
            const d = (x0 - x) / reach,
              v = ridge(soft(x * 3 + S, y * 5 + 60), 7) * 1.5 + (1 - d) * 0.7 - 0.62 - d * 0.5;
            return v <= 0 ? 0 : veil(ROT(0.08), clamp(v * 2.2) * 0.92 * Math.min(1, reach / 5));
          },
          { px: 5000 },
        );
      field(c, e, [0, 0, Math.min(W, x1 + 1) * u, e.h], (x, y) => rot(e, at, x, y, t, up, off, heat), {
        px: 16000,
        bloom: 0.32 * heat * (1 - off),
        key: 34,
        spread: 5,
      });
      c.restore();
    },
  });

  // Swift Mending. Green health flows into place behind a bright edge and cools to red.
  add("mending", {
    secs: 0.85,
    room: [-0.12, 0.3],
    edge: (t, e) => mix(e.x0, e.x1, out(seg(t, 0, 0.44))),
    draw(c, t, e) {
      inside(c, e);
      const { x0, x1, cw, h, u } = e,
        at = e.still ? x1 : this.edge(t, e);
      // Each stretch cools from the moment the edge reached it.
      cool(c, e, x0, at, GREEN, x => 1 - ease((t - 0.44 * (1 - Math.cbrt(1 - clamp((x - x0) / cw))) - 0.06) / 0.42));
      const lit = 1 - ease(seg(t, 0.34, 0.68));
      glow(c, e, at, h / 2, 17 * u, 17 * u, "#7dff7a", 0.75 * lit);
      e.a(c, lit);
      c.fillStyle = "#f3ffe6";
      c.fillRect(at - 1.7 * u, 0, 1.9 * u, h);
    },
  });

  // Dark Communion. Violet tendrils grow out of what is left, take hold, and bloom pale before
  // they turn to health.
  add("communion", {
    secs: 1.3,
    room: [0, 0.58],
    keep: 0.64,
    edge(t, e) {
      return t < this.keep ? e.x0 : e.x1;
    },
    draw(c, t, e) {
      inside(c, e);
      const { u, x0, x1, W, span, S } = place(e),
        front = mix(x0 - 2, x1 + 7, ease(seg(t, 0.06, 0.68))),
        tip = Math.min(x1 + 3, mix(x0, x1 + 12, out(seg(t, 0, 0.46)))),
        live = 1 - ease(seg(t, 0.7, 1.12)),
        DUSK = (this.dusk ||= ramp([
          [0, "#1c0838"],
          [0.26, "#54209a"],
          [0.5, "#a058e8"],
          [0.72, "#e6a8ff"],
          [0.88, "#ffe6fb"],
          [1, "#ffffff"],
        ]));
      const arm = (x, q) =>
        9 +
        (q - 1.5) * 4.3 +
        Math.sin(x * 0.16 + q * 1.9 - t * 7) * 2.4 +
        (soft(x * 2.4 - t * 20, q * 50 + S) - 0.5) * 5;
      field(
        c,
        e,
        [Math.max(0, x0 - 16) * u, 0, Math.min(W, x1 + 1) * u, e.h],
        (x, y) => {
          const d = front - x + (soft(y * 5 + S, t * 26) - 0.5) * 5;
          let col = 0;
          const flow = noise(x * 1.7 - t * 46 + 12 * soft(y * 3, x * 2 + S), y * 3.8 + S),
            vein = ridge(flow, 6);
          if (x < x0 - 0.8)
            return e.still
              ? 0
              : veil(rgba(214, 150, 255), (vein * 0.8 + 0.2) * Math.exp((x - x0) / 9) * seg(t, 0, 0.12) * live);
          if (d > 0) {
            const at = (x - x0) / span;
            col = settle(
              e,
              shine(
                DUSK(
                  0.24 + (flow - 0.5) * 0.42 + (1 - y / 18) * 0.12 + Math.exp(-d / 5) * 0.42 + 0.14 * seg(t, 0.5, 0.7),
                ),
                rgba(244, 196, 250),
                vein * 0.5,
              ),
              x,
              y,
              ease(seg(t, 0.64 + 0.2 * at, 0.96 + 0.24 * at)),
            );
          }
          if (d < 3 && x < tip) {
            let v = 0;
            for (let q = 0; q < 4; q++) {
              const end = tip - ((q * 5) % 9),
                w = 2.1 * Math.pow(clamp((end - x) / (end - front + 6)), 0.7),
                g = Math.abs(y - arm(x, q));
              if (w > 0.05) v = Math.max(v, 1 - g / w);
            }
            if (v > 0) {
              const arm1 = blend(rgba(70, 22, 130), rgba(236, 188, 255), Math.pow(clamp(v), 1.6));
              col = col ? blend(col, arm1, clamp(-d * 0.4 + 0.6)) : veil(arm1, Math.min(1, v * 2.4));
            }
          }
          return col;
        },
        { bloom: 0.42 * live, px: 18000, key: 150, spread: 5 },
      );
      for (let i = 0; i < 14; i++) {
        const born = 0.1 + 0.62 * e.r(i + 20),
          q = seg(t, born, born + 0.4);
        if (q <= 0 || q >= 1) continue;
        const x = mix(x0, x1, seg(born, 0.06, 0.62) * (0.4 + 0.6 * e.r(i + 40)));
        e.a(c, Math.sin(q * Math.PI));
        c.fillStyle = i % 3 ? "#eec2ff" : "#ffffff";
        c.beginPath();
        c.arc((x + Math.sin(q * 7 + i) * 1.6) * u, (15 - 15 * q) * u, (0.4 + 0.5 * e.r(i + 60)) * u, 0, 7);
        c.fill();
      }
    },
  });

  // Regeneration. Living cells bud off the wound, swell, press together and knit into flesh.
  // Blight, played backwards.
  add("regrowth", {
    secs: 1.4,
    room: [0.06, 0.54],
    edge: (t, e) => mix(e.x0, e.x1, seg(t, 0.58, 0.88)),
    draw(c, t, e) {
      inside(c, e);
      const { u, w } = e,
        x0 = e.x0 / u,
        x1 = e.x1 / u,
        S = Math.floor(e.r(1) * 8) * 32,
        span = Math.max(1, x1 - x0),
        live = 1 - ease(seg(t, 0.86, 1.3));
      const TISSUE = (this.tissue ||= ramp([
        [0, "#06280a"],
        [0.35, "#1f7d1c"],
        [0.62, "#6bd43a"],
        [0.84, "#d6ff8a"],
        [1, "#fbffe6"],
      ]));
      field(
        c,
        e,
        [Math.max(0, x0 - 10) * u, 0, Math.min(w, x1 * u), e.h],
        (x, y) => {
          const wx = x + (soft(x * 4 + t * 16, y * 4) - 0.5) * 2.2,
            wy = y + (soft(y * 4, x * 4 - t * 16) - 0.5) * 2.2,
            px = wx * 4.4,
            py = wy * 4.4 + S,
            d = core(px, py),
            s = seam(px, py),
            id = cell(px, py),
            at = (x - x0) / span;
          const born = 0.02 + 0.4 * at + 0.16 * hash(id * 7.1),
            g = seg(t, born, born + 0.34),
            size = back(g) * 1.02,
            grow = size - d; // how far this cell reaches past this point
          if (x < x0 - 0.8) {
            if (e.still) return 0;
            const vein = Math.exp(-s * 9) * Math.exp((x - x0) / 5) * live * seg(t, 0, 0.15);
            return veil(rgba(150, 255, 90), vein * 0.9);
          }
          if (g <= 0 || grow <= 0) {
            const damp = Math.exp(grow * 6) * g;
            return veil(rgba(60, 160, 40), damp * 0.5);
          }
          const wall = Math.max(Math.exp(-grow * 11), Math.exp(-s * 8) * seg(size, 0.6, 1)),
            nucleus = Math.exp(-Math.pow(d * 4.6, 2)),
            beat = 0.5 + 0.5 * Math.sin(t * 17 + id),
            body = 0.12 + 0.3 * noise(px * 1.6 + t * 30, py * 1.6) + clamp(1 - d) * 0.16 + (1 - y / 18) * 0.08;
          const knit = ease(seg(t, 0.6 + 0.3 * at + 0.1 * hash(id * 3.3), 0.94 + 0.34 * at)),
            light = clamp(1 - d * 1.4) * 0.16;
          let col = TISSUE(body + wall * 0.55 + nucleus * (0.3 + 0.3 * beat) + light);
          if (grow < 0.1) col = veil(col, grow * 10);
          return settle(
            e,
            wall > 0.4 && knit > 0 ? shine(col, rgba(255, 244, 190), wall * knit * 0.5) : col,
            x,
            y,
            clamp(knit * 1.25 - wall * 0.25 * (1 - knit)),
          );
        },
        { bloom: 0.4 * live, px: 16000, key: 160, spread: 4 },
      );
      for (let i = 0; i < 9; i++) {
        const born = 0.12 + 0.6 * e.r(i + 20),
          s = seg(t, born, born + 0.4);
        if (s <= 0 || s >= 1) continue;
        const z = (0.5 + 0.8 * e.r(i + 40)) * u;
        e.a(c, Math.sin(s * Math.PI) * 0.9);
        c.fillStyle = "#e9ffb0";
        c.beginPath();
        c.arc(mix(e.x0, e.x1, e.r(i + 60)) + Math.sin(s * 6 + i) * 2 * u, (17 - 17 * s) * u, z * 0.7, 0, 7);
        c.fill();
      }
    },
  });
})();
