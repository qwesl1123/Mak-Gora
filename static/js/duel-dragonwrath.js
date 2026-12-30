// One pass of the existing SVG filter for many visible Dragonwrath trails.
// Separate strokes while blurring so overlaps still have independent opacity
// and each trail stays at its original position in the stacking order.
(() => {
  "use strict";
  const width = 1024, pad = 36; // Three sequential blurs of 2, 4 and 6 px.
  const canFilter = "filter" in (window.CanvasRenderingContext2D?.prototype || {});
  let strokes, glow, unavailable = false;

  function surface(w, h) {
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    return canvas.getContext("2d");
  }

  function release(trails, last) {
    for (const trail of trails) {
      if (!trail.layer) continue;
      trail.layer.canvas.width = 0;
      trail.layer.canvas.remove();
      trail.layer = null;
      trail.trailSvg.style.display = "";
    }
    if (last && strokes) {
      strokes.canvas.width = glow.canvas.width = 0;
      strokes = glow = null;
    }
  }

  function place(trails) {
    let x = 0, y = 0, bottom = 0;
    for (const trail of trails) {
      let l = Infinity, t = Infinity, r = -Infinity, b = -Infinity;
      for (const point of trail.trailPoints) {
        l = Math.min(l, point.x);
        r = Math.max(r, point.x);
        t = Math.min(t, point.y);
        b = Math.max(b, point.y);
      }
      const tile = trail.tile ??= {};
      tile.left = Math.floor(l) - pad;
      tile.top = Math.floor(t) - pad;
      tile.w = Math.ceil(r) + pad - tile.left;
      tile.h = Math.ceil(b) + pad - tile.top;
      if (tile.w > width) return 0;
      if (x + tile.w > width) {
        x = 0;
        y = bottom;
      }
      tile.x = x;
      tile.y = y;
      x += tile.w;
      bottom = Math.max(bottom, y + tile.h);
      // Match the SVG filter's -100% to 200% object bounds on short trails.
      tile.x0 = Math.max(0, Math.floor(2 * l - r) - tile.left);
      tile.x1 = Math.min(tile.w, Math.ceil(2 * r - l) - tile.left);
      tile.y0 = Math.max(0, Math.floor(2 * t - b) - tile.top);
      tile.y1 = Math.min(tile.h, Math.ceil(2 * b - t) - tile.top);
    }
    return bottom;
  }

  function draw(trails) {
    const height = place(trails);
    if (!height || height > 2048) return false;
    if (!strokes || strokes.canvas.height < height) {
      const h = Math.ceil(height / 128) * 128;
      strokes = surface(width, h);
      glow = surface(width, h);
      if (!strokes || !glow) {
        strokes = glow = null;
        unavailable = true;
        return false;
      }
      strokes.strokeStyle = "rgba(150,220,255,0.8)";
      strokes.lineCap = "round";
      glow.filter = "url(#dragonwrathArcaneGlow)";
      if (glow.filter === "none") {
        unavailable = true;
        return false;
      }
    }
    if (strokes.isContextLost?.() || glow.isContextLost?.()) return false;
    strokes.clearRect(0, 0, width, height);
    for (const trail of trails) {
      const { x, y, left, top, w, h } = trail.tile;
      if (!trail.layer) {
        const layer = trail.layer = surface(0, 0);
        if (!layer) {
          unavailable = true;
          return false;
        }
        layer.canvas.className = "arcane-trail";
        trail.trailSvg.after(layer.canvas);
        trail.trailSvg.style.display = "none";
        trail.lineWidth = layer.canvas.closest(".fx_dragonwrath-log") ? 2.25 : 3;
      }
      if (trail.layer.isContextLost?.()) return false;
      const { canvas } = trail.layer;
      if (canvas.width < w) {
        canvas.width = Math.ceil(w / 64) * 64;
        canvas.style.width = canvas.width + "px";
      }
      if (canvas.height < h) {
        canvas.height = Math.ceil(h / 32) * 32;
        canvas.style.height = canvas.height + "px";
      }
      canvas.style.transform = `translate(${left}px, ${top}px)`;
      strokes.lineWidth = trail.lineWidth;
      strokes.beginPath();
      for (const point of trail.trailPoints) strokes.lineTo(point.x + x - left, point.y + y - top);
      strokes.stroke();
    }
    glow.clearRect(0, 0, width, height);
    glow.drawImage(strokes.canvas, 0, 0, width, height, 0, 0, width, height);
    for (const { layer, opacity, tile } of trails) {
      const { x, y, x0, y0, x1, y1 } = tile;
      layer.clearRect(0, 0, layer.canvas.width, layer.canvas.height);
      layer.globalAlpha = opacity;
      layer.drawImage(glow.canvas, x + x0, y + y0, x1 - x0, y1 - y0, x0, y0, x1 - x0, y1 - y0);
    }
    return true;
  }

  function paint(trails) {
    // Keep native vectors for zoom, high-DPI displays and small groups.
    if (trails.length > 8 && devicePixelRatio === 1 && canFilter && !unavailable) {
      try {
        if (draw(trails)) return true;
      } catch {
        // Stop retrying failed allocations every frame. Native SVG is always available.
        unavailable = true;
      }
    }
    release(trails, true);
    return false;
  }

  window.dragonwrathTrails = { paint, release };
})();
