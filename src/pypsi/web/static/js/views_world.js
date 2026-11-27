// Situation, Action (gripper animation), and Umgebung (island labyrinth map) renderers

export class WorldViewsRenderer {
  constructor({ canvasSit, canvasAct, canvasMap, onMoveStation, onAggress }) {
    this.canvasSit = canvasSit;
    this.ctxSit = canvasSit.getContext("2d");
    this.canvasAct = canvasAct;
    this.ctxAct = canvasAct.getContext("2d");
    this.canvasMap = canvasMap;
    this.ctxMap = canvasMap.getContext("2d");

    this.worldMap = null;
    this.showSaccades = true;
    this.spriteCache = new Map();
    this.stationHitboxes = [];
    this.animTimer = null;

    // Preload Psi robot vehicle sprites
    this._getSprite("PsiNachRechts");
    this._getSprite("PsiNachLinks");

    this.canvasSit.addEventListener("click", (ev) => {
      const rect = this.canvasSit.getBoundingClientRect();
      const x = Math.round(((ev.clientX - rect.left) / rect.width) * 160);
      const y = Math.round(((ev.clientY - rect.top) / rect.height) * 160);
      if (onAggress) onAggress(x, y);
    });

    this.canvasMap.addEventListener("click", (ev) => {
      const rect = this.canvasMap.getBoundingClientRect();
      const mx = ((ev.clientX - rect.left) / rect.width) * this.canvasMap.width;
      const my = ((ev.clientY - rect.top) / rect.height) * this.canvasMap.height;
      for (const hb of this.stationHitboxes) {
        if (Math.hypot(mx - hb.cx, my - hb.cy) <= 13) {
          if (onMoveStation) onMoveStation(hb.name);
          break;
        }
      }
    });
  }

  _getSprite(name) {
    if (!name || name === "-") return null;
    const key = name.toLowerCase();
    if (this.spriteCache.has(key)) return this.spriteCache.get(key);
    const img = new Image();
    img.src = `/assets/sprites/${encodeURIComponent(name)}.png`;
    this.spriteCache.set(key, img);
    return img;
  }

  setWorldMap(worldMap) {
    this.worldMap = worldMap;
  }

  renderSituation(sitState) {
    if (!sitState) return;
    const img = new Image();
    img.onload = () => {
      const ctx = this.ctxSit;
      ctx.clearRect(0, 0, 160, 160);
      ctx.drawImage(img, 0, 0, 160, 160);

      // Saccadic scan points (`Wahrnehmung anzeigen` in `UFSituation.pas`)
      if (this.showSaccades && sitState.saccades && sitState.saccades.length) {
        for (const [sx, sy, kind] of sitState.saccades) {
          ctx.fillStyle =
            kind === 2 ? "#ef4444" : kind === 1 ? "#ffffff" : "rgba(239, 68, 68, 0.55)";
          ctx.fillRect(sx, sy, kind === 0 ? 1 : 2, kind === 0 ? 1 : 2);
        }
      }

      // Aqua attention focus dot (`clAqua` in `Kurzanleitung.pdf` p. 7)
      if (sitState.focus) {
        const [fx, fy] = sitState.focus;
        ctx.save();
        ctx.beginPath();
        ctx.arc(fx, fy, 5, 0, Math.PI * 2);
        ctx.fillStyle = "#00ffff";
        ctx.fill();
        ctx.lineWidth = 1.5;
        ctx.strokeStyle = "#0f172a";
        ctx.stroke();
        ctx.restore();
      }
    };
    img.src = sitState.scene_img;
  }

  renderAction(sitState) {
    if (!sitState) return;
    if (this.animTimer) {
      clearInterval(this.animTimer);
      this.animTimer = null;
    }

    const baseImg = new Image();
    baseImg.onload = () => {
      const drawBase = () => {
        this.ctxAct.fillStyle = "#ffffff";
        this.ctxAct.fillRect(0, 0, 160, 160);
        if (sitState.is_near) {
          // Scale 50x50 zoomed object cleanly into 160x160 Action viewport
          this.ctxAct.imageSmoothingEnabled = false;
          this.ctxAct.drawImage(baseImg, 0, 0, 160, 160);
        } else {
          this.ctxAct.drawImage(baseImg, 0, 0, 160, 160);
        }
      };

      drawBase();

      // Play gripper arm animation frames (`Behaviour.Dat` in `TPsiClient.BuildbmActSitWithBehaviour`)
      const frames = (sitState.anim_frames || []).filter(([bmp]) => bmp && bmp !== "-");
      if (frames.length > 0) {
        let idx = 0;
        const paintFrame = () => {
          if (idx >= frames.length) {
            clearInterval(this.animTimer);
            this.animTimer = null;
            drawBase();
            return;
          }
          const [bmpName] = frames[idx++];
          drawBase();
          const sp = this._getSprite(bmpName);
          if (sp && sp.complete && sp.naturalWidth > 0) {
            this.ctxAct.imageSmoothingEnabled = false;
            this.ctxAct.drawImage(sp, 0, 0, 160, 160);
          } else if (sp) {
            sp.onload = () => {
              this.ctxAct.imageSmoothingEnabled = false;
              this.ctxAct.drawImage(sp, 0, 0, 160, 160);
            };
          }
        };
        paintFrame();
        this.animTimer = setInterval(paintFrame, 120);
      }
    };
    baseImg.src = sitState.action_img;
  }

  renderMap(sitState) {
    if (!this.worldMap || !sitState) return;
    const ctx = this.ctxMap;
    const cw = this.canvasMap.width;
    const ch = this.canvasMap.height;
    const mw = this.worldMap.width || 833;
    const mh = this.worldMap.height || 833;

    const scale = Math.min((cw - 24) / mw, (ch - 24) / mh);
    const ox = (cw - mw * scale) / 2;
    const oy = (ch - mh * scale) / 2;
    const tx = (x) => ox + x * scale;
    const ty = (y) => oy + y * scale;

    ctx.fillStyle = this.worldMap.bg_color || "#0c3b75";
    ctx.fillRect(0, 0, cw, ch);

    // 1. Island / terrain polygons (`Umgebung.Dat`)
    for (const poly of this.worldMap.polygons || []) {
      if (!poly.points || poly.points.length < 3) continue;
      ctx.beginPath();
      ctx.moveTo(tx(poly.points[0][0]), ty(poly.points[0][1]));
      for (let i = 1; i < poly.points.length; i++) {
        ctx.lineTo(tx(poly.points[i][0]), ty(poly.points[i][1]));
      }
      ctx.closePath();
      ctx.fillStyle = poly.color;
      ctx.fill();
      ctx.lineWidth = 1;
      ctx.strokeStyle = "rgba(15, 23, 42, 0.55)";
      ctx.stroke();
    }

    // 2. Station path edges
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = "rgba(15, 23, 42, 0.78)";
    for (const e of this.worldMap.edges || []) {
      ctx.beginPath();
      ctx.moveTo(tx(e.x1), ty(e.y1));
      ctx.lineTo(tx(e.x2), ty(e.y2));
      ctx.stroke();
    }

    // 3. Stations (Red = normal, White = reachable neighbor, Aqua = current station)
    const reachableSet = new Set(sitState.reachable || []);
    this.stationHitboxes = [];
    ctx.font = "600 10.5px Inter, sans-serif";

    for (const st of this.worldMap.stations || []) {
      const cx = tx(st.x);
      const cy = ty(st.y);
      this.stationHitboxes.push({ name: st.name, cx, cy });

      const isCurrent = st.name === sitState.name;
      const isReach = reachableSet.has(st.name);

      ctx.beginPath();
      ctx.arc(cx, cy, isCurrent ? 6.5 : isReach ? 5.5 : 4.2, 0, Math.PI * 2);
      ctx.fillStyle = isCurrent ? "#00ffff" : isReach ? "#ffffff" : "#ef4444";
      ctx.fill();
      ctx.lineWidth = 1.3;
      ctx.strokeStyle = "#0f172a";
      ctx.stroke();

      if (isCurrent || isReach) {
        ctx.fillStyle = "rgba(15, 23, 42, 0.82)";
        const tw = ctx.measureText(st.name).width;
        ctx.fillRect(cx + 8, cy - 8, tw + 6, 14);
        ctx.fillStyle = isCurrent ? "#38bdf8" : "#f8fafc";
        ctx.fillText(st.name, cx + 11, cy + 2);
      }
    }

    // 4. Psi robot sprite (`PsiNachRechts` / `PsiNachLinks` in `DrawUmgebung` L867-876)
    const px = tx(sitState.map_x);
    const py = ty(sitState.map_y);
    const spriteName = sitState.orientation === "left" ? "PsiNachLinks" : "PsiNachRechts";
    const sp = this._getSprite(spriteName);
    if (sp && sp.complete && sp.naturalWidth > 0) {
      ctx.drawImage(sp, px - 18, py - 38, 36, 36);
    }
  }
}
