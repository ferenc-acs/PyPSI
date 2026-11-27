// Live horizontal bar meters and scrolling time-series strip charts (`UFMotive`, `UFEmotionen`, `UFModulationen`)

export const MOTIVE_PALETTE = {
  Hunger: "#22c55e",
  Durst: "#38bdf8",
  Nukleo: "#cbd5e1",
  Schaden: "#eab308",
  Bestimmtheit: "#06b6d4",
  Kompetenz: "#d946ef",
  Affiliation: "#fb923c",
};

export const EMOTION_PALETTE = {
  Schmerz: "#eab308",
  Aktivierung: "#ec4899",
  Überraschung: "#3b82f6",
  Ärger: "#22c55e",
  Freude: "#ef4444",
  Furcht: "#06b6d4",
  Traurigkeit: "#94a3b8",
  Hilflosigkeit: "#cbd5e1",
};

export const MODULATOR_PALETTE = {
  Arousal: "#ef4444",
  ResolutionLevel: "#a855f7",
  SelectThreshold: "#14b8a6",
  Safeguard: "#3b82f6",
  Aggression: "#ec4899",
  Flight: "#eab308",
  SpecExplo: "#16a34a",
  DivExplo: "#84cc16",
};

export function renderBarGroup(container, valuesObj, palette, labelsMap) {
  let html = "";
  for (const [key, color] of Object.entries(palette)) {
    const raw = Number(valuesObj?.[key] ?? 0);
    const pct = Math.max(0, Math.min(100, raw * 100));
    const label = labelsMap?.[key] || key;
    html += `
      <div class="bar-row" title="${label}: ${raw.toFixed(3)}">
        <span class="bar-name">${label}</span>
        <div class="bar-track">
          <div class="bar-fill" style="width:${pct.toFixed(1)}%;background:${color}"></div>
        </div>
        <span class="bar-val">${raw.toFixed(2)}</span>
      </div>`;
  }
  container.innerHTML = html;
}

export function renderStripChart(canvas, historyRows, palette) {
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.fillStyle = "#0e141c";
  ctx.fillRect(0, 0, w, h);

  // Subtle horizontal grid lines (0.25, 0.5, 0.75)
  ctx.strokeStyle = "rgba(148, 163, 184, 0.14)";
  ctx.lineWidth = 1;
  for (const frac of [0.25, 0.5, 0.75]) {
    const gy = Math.round(h * frac) + 0.5;
    ctx.beginPath();
    ctx.moveTo(0, gy);
    ctx.lineTo(w, gy);
    ctx.stroke();
  }

  if (!historyRows || historyRows.length < 2) return;
  const maxPts = 55;
  const slice = historyRows.slice(-maxPts);
  const stepX = w / Math.max(1, maxPts - 1);

  for (const [key, color] of Object.entries(palette)) {
    ctx.beginPath();
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.4;
    let started = false;
    for (let i = 0; i < slice.length; i++) {
      const val = Math.max(0, Math.min(1, Number(slice[i][key] ?? 0)));
      const px = i * stepX;
      const py = h - 3 - val * (h - 6);
      if (!started) {
        ctx.moveTo(px, py);
        started = true;
      } else {
        ctx.lineTo(px, py);
      }
    }
    ctx.stroke();
  }
}
