// 262-point, 14-muscle Bézier facial expression renderer porting Maja Dshemuchadse's `UFace.Pas`

const WRINKLE_LINES = new Set([
  "sa", "sb", "sc", "si", "sj", "cl", "cr", "dl", "dr", "el", "er", "gl", "gr",
]);

function dist(p1, p2) {
  return Math.hypot(p1[0] - p2[0], p1[1] - p2[1]);
}

export class FaceCanvasRenderer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d", { willReadFrequently: true });
    this.geometry = null;
    this.linesByName = new Map();
    this.showFibers = false;
  }

  setGeometry(geom) {
    this.geometry = geom;
    this.linesByName.clear();
    if (geom && geom.lines) {
      for (const ln of geom.lines) {
        this.linesByName.set(ln.name, ln);
      }
    }
  }

  _transformPoints(rawPoints, w, h) {
    const entries = Object.entries(rawPoints);
    if (!entries.length) return { pts: {}, vf: 1.0 };

    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const [, [x, y]] of entries) {
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
    }
    const ex = (maxX - minX) / 2 + minX;
    const ey = (maxY - minY) / 2 + minY;
    const mx = w / 2;
    const my = h / 2;
    const cw = 286;
    const ch = 358;
    const vf = w / h > cw / ch ? h / ch : w / cw;

    const pts = {};
    for (const [nm, [x, y]] of entries) {
      const cx = x + mx - ex;
      const cy = y + my - ey;
      pts[nm] = [
        Math.round((cx - mx) * vf + mx),
        Math.round((cy - my) * vf + my),
      ];
    }
    return { pts, vf };
  }

  _strokeBezier(ctx, ln, pts) {
    const a = pts[ln.a], b = pts[ln.b], za = pts[ln.za], zb = pts[ln.zb];
    if (!a || !b || !za || !zb) return;
    ctx.beginPath();
    ctx.moveTo(a[0], a[1]);
    ctx.bezierCurveTo(za[0], za[1], zb[0], zb[1], b[0], b[1]);
    ctx.stroke();
  }

  _buildClosedLoop(ctx, lineNames, pts) {
    const segs = lineNames.map((n) => this.linesByName.get(n)).filter(Boolean);
    if (!segs.length) return false;

    ctx.beginPath();
    const first = segs[0];
    let a0 = pts[first.a], za0 = pts[first.za], zb0 = pts[first.zb], b0 = pts[first.b];
    if (!a0 || !b0) return false;
    ctx.moveTo(a0[0], a0[1]);
    ctx.bezierCurveTo(za0[0], za0[1], zb0[0], zb0[1], b0[0], b0[1]);
    let curEnd = b0;

    const remaining = segs.slice(1);
    while (remaining.length) {
      let bestIdx = 0;
      let bestRev = false;
      let bestDist = Infinity;
      for (let i = 0; i < remaining.length; i++) {
        const s = remaining[i];
        const pa = pts[s.a], pb = pts[s.b];
        if (!pa || !pb) continue;
        const da = dist(curEnd, pa);
        const db = dist(curEnd, pb);
        if (da < bestDist) {
          bestDist = da;
          bestIdx = i;
          bestRev = false;
        }
        if (db < bestDist) {
          bestDist = db;
          bestIdx = i;
          bestRev = true;
        }
      }
      const seg = remaining.splice(bestIdx, 1)[0];
      const pa = pts[seg.a], pb = pts[seg.b], pza = pts[seg.za], pzb = pts[seg.zb];
      if (!pa || !pb) continue;
      if (!bestRev) {
        ctx.lineTo(pa[0], pa[1]);
        ctx.bezierCurveTo(pza[0], pza[1], pzb[0], pzb[1], pb[0], pb[1]);
        curEnd = pb;
      } else {
        ctx.lineTo(pb[0], pb[1]);
        ctx.bezierCurveTo(pzb[0], pzb[1], pza[0], pza[1], pa[0], pa[1]);
        curEnd = pa;
      }
    }
    ctx.closePath();
    return true;
  }

  _floodExteriorBackground(ctx, w, h, bgRgb) {
    // Replicates `bmHulp.Canvas.FloodFill(0, 0, fLinie, fsBorder)` in `UFace.Pas` L1034-1035
    const img = ctx.getImageData(0, 0, w, h);
    const d = img.data;
    const visited = new Uint8Array(w * h);
    const stack = [0, w - 1, (h - 1) * w, (h - 1) * w + (w - 1)];

    const isDarkBorder = (idx) => {
      const o = idx * 4;
      return d[o] < 80 && d[o + 1] < 80 && d[o + 2] < 80;
    };

    while (stack.length > 0) {
      const idx = stack.pop();
      if (idx < 0 || idx >= w * h || visited[idx]) continue;
      visited[idx] = 1;
      if (isDarkBorder(idx)) continue;

      const o = idx * 4;
      d[o] = bgRgb[0];
      d[o + 1] = bgRgb[1];
      d[o + 2] = bgRgb[2];
      d[o + 3] = 255;

      const x = idx % w;
      const y = (idx / w) | 0;
      if (x > 0 && !visited[idx - 1]) stack.push(idx - 1);
      if (x + 1 < w && !visited[idx + 1]) stack.push(idx + 1);
      if (y > 0 && !visited[idx - w]) stack.push(idx - w);
      if (y + 1 < h && !visited[idx + w]) stack.push(idx + w);
    }
    ctx.putImageData(img, 0, 0);
  }

  render(faceState) {
    if (!this.geometry || !faceState || !faceState.points) return;
    const ctx = this.ctx;
    const w = this.canvas.width;
    const h = this.canvas.height;
    const { pts, vf } = this._transformPoints(faceState.points, w, h);
    const muscles = faceState.muscles || {};

    const [sr, sg, sb] = faceState.skin_rgb || [250, 235, 235];
    const [lr, lg, lb] = faceState.lip_rgb || [250, 175, 175];

    // 1. Fill skin background (exterior will be flood-filled to classic panel slate after outline)
    ctx.fillStyle = `rgb(${sr},${sg},${sb})`;
    ctx.fillRect(0, 0, w, h);

    // 2. Eyebrows (`blo`+`blu`, `bro`+`bru`)
    for (const pair of [["blo", "blu"], ["bro", "bru"]]) {
      if (this._buildClosedLoop(ctx, pair, pts)) {
        ctx.fillStyle = "rgb(55, 50, 50)";
        ctx.fill();
      }
    }

    // 3. Eyes: Sclera, Iris (`fIris`), and arousal-scaled Pupil (`pl`, `pr`) clipped inside eyelids
    const cp = Math.max(4, Math.round(18.0 * vf));
    const cp2 = Math.max(2, Math.round(cp * (faceState.pupil_ratio || 0.32)));
    for (const [lidPair, pupilPt] of [
      [["alo", "alu"], "pl"],
      [["aro", "aru"], "pr"],
    ]) {
      const p = pts[pupilPt];
      if (!p) continue;
      ctx.save();
      if (this._buildClosedLoop(ctx, lidPair, pts)) {
        ctx.clip();
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, 0, w, h);
        // Iris
        ctx.fillStyle = "rgb(175, 185, 250)";
        ctx.beginPath();
        ctx.arc(p[0], p[1], cp, 0, Math.PI * 2);
        ctx.fill();
        // Pupil
        ctx.fillStyle = "rgb(35, 35, 38)";
        ctx.beginPath();
        ctx.arc(p[0], p[1], cp2, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }

    // 4. Lips (`mol`, `mor`, `mu` outer; `mz`, `mx` inner)
    if (this._buildClosedLoop(ctx, ["mol", "mor", "mu"], pts)) {
      ctx.fillStyle = `rgb(${lr},${lg},${lb})`;
      ctx.fill();
    }
    if (this._buildClosedLoop(ctx, ["mz", "mx"], pts)) {
      ctx.fillStyle = "rgb(145, 70, 75)";
      ctx.fill();
    }

    // 5. Primary anatomical contours (`UFace.Pas` L1018-1022)
    ctx.lineWidth = 1.45;
    ctx.lineCap = "round";
    ctx.strokeStyle = "#111111";
    for (const ln of this.geometry.lines) {
      if (!WRINKLE_LINES.has(ln.name)) {
        this._strokeBezier(ctx, ln, pts);
      }
    }

    // 6. Flood exterior background outside head contour (`#d4d0c8`)
    this._floodExteriorBackground(ctx, w, h, [212, 208, 200]);

    // Re-stroke primary contours cleanly for anti-aliasing
    ctx.lineWidth = 1.35;
    ctx.strokeStyle = "#111111";
    for (const ln of this.geometry.lines) {
      if (!WRINKLE_LINES.has(ln.name)) {
        this._strokeBezier(ctx, ln, pts);
      }
    }

    // 7. Dynamic expression wrinkles (`UFace.Pas` L450-577)
    const drawWrinkleGroup = (muscleName, lineNames) => {
      const mv = muscles[muscleName] || 0;
      const shade = 255 - Math.round(255 * mv);
      if (shade < 230) {
        ctx.strokeStyle = `rgba(30, 25, 25, ${Math.min(0.85, mv * 0.9)})`;
        ctx.lineWidth = 1.1;
        for (const nm of lineNames) {
          const ln = this.linesByName.get(nm);
          if (ln) this._strokeBezier(ctx, ln, pts);
        }
      }
    };

    drawWrinkleGroup("Brow Raiser", ["sa", "sb", "sc"]);
    drawWrinkleGroup("Brow Inner", ["si", "sj"]);
    drawWrinkleGroup("Cheek Puffer", ["dl", "dr"]);
    drawWrinkleGroup("Lip Corner Puller", ["el", "er"]);
    drawWrinkleGroup("Upper Lid Raiser", ["cl", "cr"]);

    // Grief fold (`PaintJammerfalte` in `UFace.Pas` L545-577)
    const depVal = muscles["Lip Corner Depressor"] || 0;
    if (255 - Math.round(255 * depVal) < 230) {
      ctx.strokeStyle = `rgba(30, 25, 25, ${Math.min(0.85, depVal * 0.9)})`;
      ctx.lineWidth = 1.1;
      const ml = pts["ml"], mr = pts["mr"];
      if (ml) {
        const sx = ml[0], sy = ml[1] - 5 * vf;
        ctx.beginPath();
        ctx.moveTo(sx, sy);
        ctx.bezierCurveTo(sx - 5 * vf, sy, sx - 7 * vf, sy + 20 * vf, sx - 6 * vf, sy + 23 * vf);
        ctx.stroke();
      }
      if (mr) {
        const sx = mr[0], sy = mr[1] - 5 * vf;
        ctx.beginPath();
        ctx.moveTo(sx, sy);
        ctx.bezierCurveTo(sx + 5 * vf, sy, sx + 7 * vf, sy + 20 * vf, sx + 6 * vf, sy + 23 * vf);
        ctx.stroke();
      }
    }

    // 8. Optional 14-muscle fiber vector overlay (`PaintFasern` in `UFace.Pas` L579-622)
    if (this.showFibers && this.geometry.fibers) {
      ctx.lineWidth = 1.0;
      ctx.strokeStyle = "rgba(220, 38, 38, 0.72)";
      ctx.fillStyle = "rgba(250, 204, 21, 0.85)";
      for (const f of this.geometry.fibers) {
        const pa = pts[f.a], pb = pts[f.b];
        if (!pa || !pb) continue;
        ctx.beginPath();
        ctx.moveTo(pa[0], pa[1]);
        ctx.lineTo(pb[0], pb[1]);
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(pa[0], pa[1], 2.2, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }
}
