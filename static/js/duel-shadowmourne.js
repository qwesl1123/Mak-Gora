// Share the demo's alternating direction across equipped names and log entries.
const mountShadowmourneFx = (() => {
    function mountShadowmourneFx(span) {
        const container = document.createElement('div');
        container.className = 'shadowmourne-container';
        span.appendChild(container);

        const svgNS = "http://www.w3.org/2000/svg";
        const svg = document.createElementNS(svgNS, "svg");
        svg.setAttribute("class", "shadowmourne-svg");
        container.appendChild(svg);

        const STRAND_COUNT = 4;
        const strands = [];

        for (let i = 0; i < STRAND_COUNT; i++) {
            const path = document.createElementNS(svgNS, "path");
            path.setAttribute("class", "energy-line");

            // Alternate: even strands = frost blue, odd strands = shadow purple
            const isFrost = i % 2 === 0;
            const isPrimary = i < 2; // first two are thicker primary strands

            path.setAttribute("stroke-width", isPrimary ? 1.2 : 0.8);
            path.setAttribute("stroke", isFrost
                ? "url(#shadowmourneFrost)"
                : "url(#shadowmourneShadow)");
            path.setAttribute("opacity", isPrimary ? 0.6 : 0.4);
            svg.appendChild(path);

            const spark = document.createElementNS(svgNS, "circle");
            spark.setAttribute("class", "energy-spark");
            spark.setAttribute("r", isPrimary ? 1.6 : 1.0);
            spark.setAttribute("opacity", isPrimary ? 0.8 : 0.55);
            spark.setAttribute("fill", isFrost
                ? "rgba(180, 240, 255, 1)"
                : "rgba(210, 150, 255, 1)");
            svg.appendChild(spark);

            strands.push({
                path,
                spark,
                isFrost,
                phase: Math.random() * Math.PI * 2,
                offset: (i - (STRAND_COUNT - 1) / 2) * 6,
                amplitude: 3 + Math.random() * 4,
                frequency: 1.4 + Math.random() * 1.0,
                speed: 0.18 + Math.random() * 0.10,
                sparkOffset: Math.random(),
                // Full-length strands by default
                rangeStart: 0,
                rangeEnd: 1
            });
        }

        // ===== Extra localized BLUE accent strands =====
        // Two short blue strands — one near the left ("a"), one near the right ("r")
        const accents = [
            { center: 0.22, width: 0.28, offset: -8 },  // left accent (around "a")
            { center: 0.78, width: 0.28, offset:  8 },  // right accent (around "r")
        ];

        accents.forEach((a, idx) => {
            const path = document.createElementNS(svgNS, "path");
            path.setAttribute("class", "energy-line");
            path.setAttribute("stroke-width", 0.9);
            path.setAttribute("stroke", "url(#shadowmourneFrost)");
            path.setAttribute("opacity", 0.5);
            svg.appendChild(path);

            const spark = document.createElementNS(svgNS, "circle");
            spark.setAttribute("class", "energy-spark");
            spark.setAttribute("r", 1.2);
            spark.setAttribute("opacity", 0.7);
            spark.setAttribute("fill", "rgba(180, 240, 255, 1)");
            svg.appendChild(spark);

            strands.push({
                path,
                spark,
                isFrost: true,
                phase: Math.random() * Math.PI * 2,
                offset: a.offset,
                amplitude: 2.5 + Math.random() * 2.5,
                frequency: 1.6 + Math.random() * 0.8,
                speed: 0.20 + Math.random() * 0.10,
                sparkOffset: Math.random(),
                rangeStart: a.center - a.width / 2,
                rangeEnd: a.center + a.width / 2
            });
        });

        const fx = { container, svg, strands, width: 0, height: 0, slashes: new Set() };

        function resize() {
            const rect = container.getBoundingClientRect();
            fx.width = rect.width;
            fx.height = rect.height;
            svg.setAttribute("viewBox", `0 0 ${fx.width} ${fx.height}`);
            svg.setAttribute("width", fx.width);
            svg.setAttribute("height", fx.height);
        }

        return {
            overlay: container,
            resize,
            start(run) {
                resize();
                legendarySizes.observe(span);
                animateStrands(fx, run);
            },
            click: (_, run) => triggerSlash(fx, run),
            stop() {
                legendarySizes.unobserve(span);
                fx.slashes.clear();
                container.querySelectorAll(".slash-svg, .slash-spark").forEach(node => node.remove());
            },
        };
    }

    function animateStrands(fx, run) {
        const startTime = performance.now();

        // Diagonal direction unit vector (top-left -> bottom-right)
        // We'll compute on the fly so it adapts to box aspect ratio.

        function buildStrand(strand, time) {
            const W = fx.width;
            const H = fx.height;

            // Diagonal axis: from (-overscan, -overscan) -> (W+overscan, H+overscan)
            const overscan = 30;
            const x0 = -overscan;
            const y0 = -overscan;
            const x1 = W + overscan;
            const y1 = H + overscan;

            const dx = x1 - x0;
            const dy = y1 - y0;
            const len = Math.sqrt(dx * dx + dy * dy);
            // Unit vector along the diagonal
            const ux = dx / len;
            const uy = dy / len;
            // Perpendicular unit vector (for wobble + strand offset)
            const px = -uy;
            const py = ux;

            const phase = strand.phase + time * strand.speed * 2 * Math.PI;

            const rStart = strand.rangeStart ?? 0;
            const rEnd = strand.rangeEnd ?? 1;
            const rSpan = rEnd - rStart;

            const STEPS = 40;
            let d = "";
            for (let i = 0; i <= STEPS; i++) {
                const localT = i / STEPS;          // 0..1 within the strand's range
                const t = rStart + localT * rSpan; // global position along diagonal
                // Base point along diagonal
                const baseX = x0 + ux * len * t;
                const baseY = y0 + uy * len * t;

                // Wobble perpendicular to the diagonal
                const wob = Math.sin(t * Math.PI * 2 * strand.frequency - phase) * strand.amplitude
                          + Math.sin(t * Math.PI * 2 * (strand.frequency * 0.5) + phase * 0.7) * (strand.amplitude * 0.4);

                // Apply wobble + per-strand lateral offset
                const totalPerp = wob + strand.offset;
                const x = baseX + px * totalPerp;
                const y = baseY + py * totalPerp;

                d += (i === 0 ? "M " : " L ") + x.toFixed(2) + " " + y.toFixed(2);
            }

            // Spark position (loops within the strand's range)
            const sparkLocalT = ((time * strand.speed * 0.5) + strand.sparkOffset) % 1;
            const sparkT = rStart + sparkLocalT * rSpan;
            const baseSX = x0 + ux * len * sparkT;
            const baseSY = y0 + uy * len * sparkT;
            const sparkWob = Math.sin(sparkT * Math.PI * 2 * strand.frequency - phase) * strand.amplitude
                           + Math.sin(sparkT * Math.PI * 2 * (strand.frequency * 0.5) + phase * 0.7) * (strand.amplitude * 0.4);
            const totalSparkPerp = sparkWob + strand.offset;
            const sx = baseSX + px * totalSparkPerp;
            const sy = baseSY + py * totalSparkPerp;

            return { d, sx, sy };
        }

        function animate() {
            if (!run.current()) return;
            const time = (performance.now() - startTime) / 1000;

            fx.strands.forEach(strand => {
                const { d, sx, sy } = buildStrand(strand, time);
                strand.path.setAttribute("d", d);
                strand.spark.setAttribute("cx", sx);
                strand.spark.setAttribute("cy", sy);
            });

            // All overlapping cuts share the one frame owned by the visible run.
            fx.slashes.forEach(draw => draw());
            run.frame = requestAnimationFrame(animate);
        }

        animate();
    }

    let lastSlashTime = 0;
    let slashDirection = 1; // 1 = top-left→bottom-right, -1 = top-right→bottom-left

    function triggerSlash(fx, run) {
        const now = performance.now();
        // If clicking within 800ms, alternate direction
        if (now - lastSlashTime < 800) {
            slashDirection *= -1;
        } else {
            slashDirection = 1;
        }
        lastSlashTime = now;
        const dir = slashDirection;

        const container = fx.container;
        const w = fx.width;
        const h = fx.height;
        const svgNS = "http://www.w3.org/2000/svg";

        // Diagonal direction based on current dir
        const dx = dir > 0 ? w : -w;
        const dy = h; // always top to bottom
        const dlen = Math.sqrt(dx * dx + dy * dy);
        const ux = dx / dlen, uy = dy / dlen;
        const px = -uy, py = ux;

        // Random per-slash variation (same direction)
        const lengthFactor = 0.78 + Math.random() * 0.22;
        const startT = Math.random() * (1 - lengthFactor);
        const perpShift = (Math.random() - 0.5) * Math.min(w, h) * 0.55;

        const overshoot = 24;
        // Origin depends on direction
        const baseX0 = dir > 0 ? -overshoot : w + overshoot;
        const baseY0 = -overshoot;
        const totalDX = dir > 0 ? (w + overshoot * 2) : -(w + overshoot * 2);
        const totalDY = (h + overshoot * 2);

        const x0 = baseX0 + totalDX * startT + px * perpShift;
        const y0 = baseY0 + totalDY * startT + py * perpShift;
        const x1 = baseX0 + totalDX * (startT + lengthFactor) + px * perpShift;
        const y1 = baseY0 + totalDY * (startT + lengthFactor) + py * perpShift;

        // Slight random arch (curve)
        const arch = (Math.random() - 0.5) * 0.18;
        const slashLen = Math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2);
        const midX = (x0 + x1) / 2;
        const midY = (y0 + y1) / 2;
        const ctrlX = midX + px * arch * slashLen;
        const ctrlY = midY + py * arch * slashLen;

        // Build SVG — placed inside the CONTAINER so coords match
        const slashSvg = document.createElementNS(svgNS, "svg");
        slashSvg.setAttribute("class", "slash-svg");
        slashSvg.setAttribute("viewBox", `0 0 ${w} ${h}`);
        slashSvg.style.left = '0';
        slashSvg.style.top = '0';
        slashSvg.style.width = w + 'px';
        slashSvg.style.height = h + 'px';

        // Per-slash gradient (tapered blue->purple)
        const gradId = `smSlashGrad_${Date.now()}_${Math.floor(Math.random() * 1e6)}`;
        const defs = document.createElementNS(svgNS, "defs");
        const grad = document.createElementNS(svgNS, "linearGradient");
        grad.setAttribute("id", gradId);
        grad.setAttribute("gradientUnits", "userSpaceOnUse");
        grad.setAttribute("x1", x0);
        grad.setAttribute("y1", y0);
        grad.setAttribute("x2", x1);
        grad.setAttribute("y2", y1);

        const stops = [
            ['0%',   'rgba(75, 150, 215, 0)'],
            ['8%',   'rgba(75, 150, 215, 1)'],
            ['35%',  'rgba(120, 170, 230, 1)'],
            ['65%',  'rgba(180, 140, 230, 1)'],
            ['92%',  'rgba(200, 120, 225, 1)'],
            ['100%', 'rgba(200, 120, 225, 0)']
        ];
        stops.forEach(([offset, color]) => {
            const stop = document.createElementNS(svgNS, "stop");
            stop.setAttribute("offset", offset);
            stop.setAttribute("stop-color", color);
            grad.appendChild(stop);
        });
        defs.appendChild(grad);
        slashSvg.appendChild(defs);

        // Slash path
        const path = document.createElementNS(svgNS, "path");
        path.setAttribute("class", "slash-line");
        path.setAttribute("d", `M ${x0.toFixed(1)} ${y0.toFixed(1)} Q ${ctrlX.toFixed(1)} ${ctrlY.toFixed(1)} ${x1.toFixed(1)} ${y1.toFixed(1)}`);
        path.setAttribute("stroke", `url(#${gradId})`);

        const length = slashLen * 1.05;
        path.style.strokeDasharray = length;
        path.style.strokeDashoffset = length;
        path.setAttribute("stroke-width", "1");
        path.setAttribute("opacity", "0");
        slashSvg.appendChild(path);

        container.appendChild(slashSvg);

        // === JS-driven warp-speed animation ===
        const TOTAL_MS = 1200;
        const startTime = performance.now();
        let windupSparksFired = false;
        let impactSparksFired = false;

        function warpEase(t) {
            // t = 0..1 normalized time
            // Returns draw progress 0..1
            // Slow crawl 0..0.33 → draws 0..0.22
            // WARP snap 0.33..0.38 → draws 0.22..1.0
            // Done after 0.38
            if (t < 0.33) {
                // Slow phase: cubic ease-in, only reaches 0.22
                const st = t / 0.33;
                return 0.22 * (st * st * st);
            } else if (t < 0.38) {
                // WARP: linear blast from 0.22 to 1.0
                const st = (t - 0.33) / 0.05;
                return 0.22 + 0.78 * st;
            } else {
                return 1.0;
            }
        }

        function strokeWidth(t) {
            // Gradually builds during windup, spikes at warp, then decays
            if (t < 0.33) {
                return 1 + 1.5 * (t / 0.33);        // 1 → 2.5
            } else if (t < 0.38) {
                const st = (t - 0.33) / 0.05;
                return 2.5 + 5.5 * st;               // 2.5 → 8 (impact)
            } else if (t < 0.50) {
                const st = (t - 0.38) / 0.12;
                return 8 - 5 * st;                   // 8 → 3
            } else {
                const st = Math.min(1, (t - 0.50) / 0.50);
                return 3 - 2 * st;                   // 3 → 1
            }
        }

        function opacity(t) {
            if (t < 0.03) return t / 0.03;            // fade in
            if (t < 0.45) return 1;                   // full
            return Math.max(0, 1 - (t - 0.45) / 0.55); // slow fade out
        }

        function animate() {
            const elapsed = performance.now() - startTime;
            const t = Math.min(1, elapsed / TOTAL_MS);

            const progress = warpEase(t);
            const dashOffset = length * (1 - progress);

            path.style.strokeDashoffset = dashOffset;
            path.setAttribute("stroke-width", strokeWidth(t).toFixed(2));
            path.setAttribute("opacity", opacity(t).toFixed(3));

            // Blue windup sparks — fire once right before warp
            if (t >= 0.22 && !windupSparksFired) {
                windupSparksFired = true;
                const wt = warpEase(0.22);
                // Point along the bezier at wt
                const wp = bezierPoint(x0, y0, ctrlX, ctrlY, x1, y1, wt);
                spawnSparks(wp.x, wp.y, 'windup', 5, Math.PI * 0.8, [12, 22], true);
            }

            // Purple impact sparks — fire when warp completes
            if (t >= 0.38 && !impactSparksFired) {
                impactSparksFired = true;
                // Slightly before the endpoint for tighter alignment with visible slash
                const ip = bezierPoint(x0, y0, ctrlX, ctrlY, x1, y1, 0.90);
                spawnSparks(ip.x, ip.y, 'impact', 8, Math.PI * 0.5, [18, 34], true);
            }

            if (t >= 1) {
                fx.slashes.delete(animate);
                run.later(() => slashSvg.remove(), 50);
            }
        }

        // Quadratic bezier point at parameter t
        function bezierPoint(sx, sy, cx, cy, ex, ey, t) {
            const mt = 1 - t;
            return {
                x: mt * mt * sx + 2 * mt * t * cx + t * t * ex,
                y: mt * mt * sy + 2 * mt * t * cy + t * t * ey
            };
        }

        // Sparks — placed inside the container, same coord space as SVG
        function spawnSparks(atX, atY, className, count, spreadRange, distanceRange, reverseDir) {
            const baseAngle = Math.atan2(uy, ux) + (reverseDir ? Math.PI : 0);
            for (let i = 0; i < count; i++) {
                const spark = document.createElement('div');
                spark.className = `slash-spark ${className}`;
                spark.style.left = atX + 'px';
                spark.style.top = atY + 'px';

                const angle = baseAngle + (Math.random() - 0.5) * spreadRange;
                const distance = distanceRange[0] + Math.random() * (distanceRange[1] - distanceRange[0]);
                spark.style.setProperty('--dx', Math.cos(angle) * distance + 'px');
                spark.style.setProperty('--dy', Math.sin(angle) * distance + 'px');
                spark.style.animationDelay = (Math.random() * 50) + 'ms';

                container.appendChild(spark);
                run.later(() => spark.remove(), 750);
            }
        }

        fx.slashes.add(animate);
    }

    return mountShadowmourneFx;
})();
