// Turned mind, the Mindgamed transition. The word arrives back to front and mirrored, and
// twists the right way round like a ribbon while a spiral turns behind it. Its two ghosts
// are harm in violet and healing in green, which Mindgames swaps. On the way out the word
// twists back and is drawn into the spiral.
(() => {
  const clamp = x => Math.max(0, Math.min(1, x));
  const smooth = x => { x = clamp(x); return x * x * (3 - 2 * x); };
  const HARM = "#a366ff", MEND = "#4dffa6";

  // Lengths are in units, 19 to the font size.
  function prepare(c, { word, base, spacing, foot, sy }) {
    const widths = [...word].map(letter => c.measureText(letter).width);
    const half = widths.reduce((sum, width) => sum + width + spacing, 0) / 2;
    let edge = -half;
    const letters = [...word].map((letter, i) => {
      const x = edge + widths[i] / 2;
      edge += widths[i] + spacing;
      return { letter, x, width: widths[i], late: (x + half) / (2 * half) };
    });

    // turn: 1 is back to front, 0 is at rest. pull: how far the spiral has drawn the word in.
    function ribbon(color, alpha, turn, pull, dx, dy, glow) {
      if (alpha <= .004) return;
      c.fillStyle = color;
      c.shadowColor = color;
      c.shadowBlur = glow * sy;
      for (const { letter, x, width, late } of letters) {
        // The left end turns first, so the word twists instead of turning like a board.
        const angle = Math.PI * smooth(turn * 1.45 - (1 - late) * .45);
        const face = Math.cos(angle), depth = Math.sin(angle) * (x / half);
        const size = (1 + .28 * depth) * (1 - .75 * pull);
        c.save();
        c.globalAlpha = alpha * (1 - .45 * Math.max(0, -depth));
        c.translate(x * face * (1 - .8 * pull) + dx, depth * 9 * (1 - pull) + dy);
        c.rotate(pull * (1.6 + late));
        // Edge on, a letter would vanish. Keep a sliver of it.
        c.scale(size * (Math.abs(face) < .1 ? .1 : face), size);
        c.fillText(letter, -width / 2, foot);
        c.restore();
      }
      c.shadowBlur = 0;
    }

    // Two arms, one for each ghost, that fade out before they reach the ends of the word.
    function spiral(alpha, spin, reach) {
      if (alpha <= .004) return;
      c.save();
      c.scale(half * 1.15 * reach, 21 * reach);
      c.globalAlpha = alpha;
      c.lineWidth = .065;
      for (const [arm, color] of [HARM, MEND].entries()) {
        const fade = c.createRadialGradient(0, 0, 0, 0, 0, 1);
        fade.addColorStop(0, color + "00");
        fade.addColorStop(.5, color);
        fade.addColorStop(1, color + "00");
        c.strokeStyle = fade;
        c.beginPath();
        for (let i = 0; i <= 90; i++) {
          const r = i / 90, angle = arm * Math.PI + r * 11 - spin;
          c.lineTo(r * Math.cos(angle), r * Math.sin(angle));
        }
        c.stroke();
      }
      c.restore();
    }

    return (t, act) => {
      const enter = act === "enter";
      const turn = enter ? 1 - smooth((t - .08) / .8) : smooth(t / .55);
      const pull = enter ? 0 : smooth((t - .24) / .5);
      const seen = enter ? smooth(t / .16) : 1 - smooth((t - .42) / .32);
      const trance = enter ? smooth(t / .2) * (1 - smooth((t - .72) / .5)) : smooth(t / .16) * (1 - smooth((t - .5) / .34));
      spiral(.5 * trance, t * 7, enter ? 1 : 1 - .45 * pull);
      // The ghosts circle the word on opposite sides and close in as the mind settles.
      const sway = trance * 3.4, dx = Math.cos(t * 9) * sway, dy = Math.sin(t * 9) * sway * .55;
      c.globalCompositeOperation = "lighter";
      ribbon(HARM, .7 * seen * trance, turn, pull, dx, dy, 6);
      ribbon(MEND, .55 * seen * trance, turn, pull, -dx, -dy, 6);
      c.globalCompositeOperation = "source-over";
      ribbon(base, seen, turn, pull, 0, 0, 0);
      ribbon(HARM, .5 * seen * trance, turn, pull, 0, 0, 9);
    };
  }

  statusEffects.mind = {
    // Harm and healing have the same colors whoever casts it.
    units: 19, enter: 1.34, leave: .88, uncover: .88, color: HARM, prepare,
    // The entrance ends as the plain word, so the real text comes back under it at once.
    // On the way out the drawing clears itself.
    fade: (t, act) => act === "enter" ? [t < 1.22 ? 0 : 1, 1 - smooth((t - 1.22) / .12)]
      : [smooth((t - (act === "uncover" ? .46 : .6)) / .24), 1],
  };
})();
