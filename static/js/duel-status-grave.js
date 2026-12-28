// Open grave, the Undead transition. The ground under the word cracks open in the caster's
// color. The letters claw their way up through it one by one, burning with cold soulfire,
// and settle as bone. On the way out they sink back in and the souls drift off.
(() => {
  const clamp = x => Math.max(0, Math.min(1, x));
  const smooth = x => { x = clamp(x); return x * x * (3 - 2 * x); };
  const rand = n => { const v = Math.sin(n * 91.7 + 47.3) * 43758.5453; return v - Math.floor(v); };
  const mix = (a, b, p) => "#" + [1, 3, 5].map(i => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - p) +
    parseInt(b.slice(i, i + 2), 16) * p).toString(16).padStart(2, "0")).join("");
  const SOUL = "#7fdcff";

  // Lengths are in units, 19 to the font size.
  function prepare(c, { word, col, base, spacing, foot, sy }) {
    const widths = [...word].map(letter => c.measureText(letter).width);
    const half = widths.reduce((sum, width) => sum + width + spacing, 0) / 2;
    const ground = foot + 1.6, DEEP = 21;
    let edge = -half;
    const letters = [...word].map((letter, i) => {
      const x = edge + widths[i] / 2;
      edge += widths[i] + spacing;
      // They do not rise in line: the middle breaks through first, and each has its own pull.
      return { letter, x, width: widths[i], late: .7 * Math.abs(x) / half + .3 * rand(i), lean: rand(i + 20) - .5 };
    });
    // Lighter than the crack, so the word reads against the soulfire.
    const fresh = mix(col, "#ffffff", .22);
    const crack = Array.from({ length: 29 }, (_, i) => [(i / 14 - 1) * (half + 7), (rand(i + 40) - .5) * 2.6]);
    const souls = Array.from({ length: 26 }, (_, i) => ({
      x: (rand(i + 80) * 2 - 1) * half, born: rand(i + 120), size: 2 + 2.2 * rand(i + 160), sway: rand(i + 200) * 6.28,
    }));

    // open: how far the crack has run from the middle to both ends.
    function grave(open, alpha) {
      if (alpha <= .004 || open <= 0) return;
      const reach = open * (half + 7);
      c.save();
      c.globalCompositeOperation = "lighter";
      // Light from below spills over the edge.
      c.save();
      c.translate(0, ground);
      c.scale(reach, 9);
      const spill = c.createRadialGradient(0, 0, 0, 0, 0, 1);
      spill.addColorStop(0, col + "b0");
      spill.addColorStop(1, col + "00");
      c.globalAlpha = alpha;
      c.fillStyle = spill;
      c.fillRect(-1, -1, 2, 1.5);
      c.restore();
      for (const [color, thick, strength] of [[col, 2.6, .7], [mix(col, "#ff9a6a", .45), .9, 1]]) {
        const fade = c.createLinearGradient(-reach, 0, reach, 0);
        fade.addColorStop(0, color + "00");
        fade.addColorStop(.25, color);
        fade.addColorStop(.75, color);
        fade.addColorStop(1, color + "00");
        c.globalAlpha = alpha * strength;
        c.strokeStyle = fade;
        c.lineWidth = thick;
        c.beginPath();
        for (const [x, y] of crack) if (Math.abs(x) <= reach + 3) c.lineTo(x, ground + y);
        c.stroke();
      }
      c.restore();
    }

    // Tongues of soulfire. They leave the letters and thin out as they climb.
    function soulfire(t, alpha, climb) {
      if (alpha <= .004) return;
      c.save();
      c.globalCompositeOperation = "lighter";
      for (const { x, born, size, sway } of souls) {
        const life = (t * 1.5 + born) % 1, thin = 1 - life;
        const show = alpha * Math.min(1, life * 6) * thin;
        if (show <= .01) continue;
        c.save();
        c.translate(x + Math.sin(sway + life * 5) * 2.2, foot - 3 - life * climb);
        c.scale(size * (.35 + .5 * thin), size * (1.5 + life));
        const flame = c.createRadialGradient(0, .3, 0, 0, 0, 1);
        flame.addColorStop(0, "#e8fbff");
        flame.addColorStop(.35, SOUL);
        flame.addColorStop(1, SOUL + "00");
        c.globalAlpha = show * .75;
        c.fillStyle = flame;
        c.beginPath();
        c.moveTo(0, -1.4);
        c.quadraticCurveTo(1, 0, .8, .5);
        c.arc(0, .5, .8, 0, Math.PI);
        c.quadraticCurveTo(-1, 0, 0, -1.4);
        c.fill();
        c.restore();
      }
      c.restore();
    }

    // up(letter): 0 is buried, 1 is standing. cold: from the grave's color to bone.
    function bones(up, cold, glow, t) {
      c.save();
      c.beginPath();
      // Nothing shows below the crack, except letters that already stand clear of it.
      c.rect(-half - 30, ground - 60, 2 * half + 60, 60);
      c.clip();
      for (const { letter, x, width, late, lean } of letters) {
        const risen = up(late);
        if (risen <= 0) continue;
        const strain = 1 - risen;
        c.save();
        c.translate(x + Math.sin(t * 46 + x) * .7 * strain * Math.min(1, risen * 5), DEEP * strain);
        c.rotate(lean * 1.1 * strain);
        const own = cold(late);
        c.fillStyle = mix(fresh, base, own);
        c.shadowColor = SOUL;
        c.shadowBlur = glow * 6 * sy;
        c.fillText(letter, -width / 2, foot);
        c.restore();
      }
      c.restore();
    }

    return (t, act) => {
      if (act === "enter") {
        const fire = smooth((t - .2) / .3) * (1 - smooth((t - .85) / .45));
        grave(smooth(t / .3), 1 - smooth((t - .85) / .4));
        soulfire(t, fire, 21);
        // Each letter overshoots a little, as if it lets go of the ground.
        const up = late => {
          const p = clamp((t - .14 - .3 * late) / .42);
          return p <= 0 ? 0 : 1 + 2.1 * (p - 1) ** 3 + 1.1 * (p - 1) ** 2;
        };
        bones(up, late => smooth((t - .62 - .22 * late) / .42), fire, t);
        return;
      }
      grave(smooth(t / .2), 1 - smooth((t - .6) / .26));
      const up = late => 1 - smooth((t - .06 - .2 * late) / .42) ** 1.4;
      bones(up, late => 1 - smooth((t - .15 * late) / .3), smooth(t / .15) * (1 - smooth((t - .5) / .3)), t);
      soulfire(t, smooth((t - .1) / .2) * (1 - smooth((t - .5) / .42)), 27);
    };
  }

  statusEffects.grave = {
    units: 19, enter: 1.44, leave: .94, uncover: .94, prepare,
    // The entrance ends as the plain word. The exit clears itself.
    fade: (t, act) => act === "enter" ? [t < 1.31 ? 0 : 1, 1 - smooth((t - 1.31) / .13)]
      : [smooth((t - (act === "uncover" ? .5 : .66)) / .24), 1],
  };
})();
