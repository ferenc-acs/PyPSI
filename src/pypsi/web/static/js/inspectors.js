// Deep PSI Inspectors: Sagittal Brain EEG (`UFEEG`), Quad & Mental Image NetMon (`UFNetMon`), and `UFValChange`

import { MOTIVE_PALETTE } from "./charts.js";

export class InspectorsController {
  constructor({
    canvasEEG,
    canvasNetQuad,
    canvasNetMental,
    netNodeHeader,
    netAxonList,
    netSearchResults,
    valChangeContainer,
    onSetParam,
  }) {
    this.canvasEEG = canvasEEG;
    this.ctxEEG = canvasEEG.getContext("2d");
    this.canvasNetQuad = canvasNetQuad;
    this.ctxQuad = canvasNetQuad.getContext("2d");
    this.canvasNetMental = canvasNetMental;
    this.ctxMental = canvasNetMental.getContext("2d");

    this.netNodeHeader = netNodeHeader;
    this.netAxonList = netAxonList;
    this.netSearchResults = netSearchResults;
    this.valChangeContainer = valChangeContainer;
    this.onSetParam = onSetParam;

    this.eegBg = new Image();
    this.eegBg.src = "/assets/eeg_bg.png";

    this.currentNeuron = null;
    this.quadHitboxes = [];
    this.valChangeBuilt = false;

    this.canvasNetQuad.addEventListener("click", (ev) => {
      const rect = this.canvasNetQuad.getBoundingClientRect();
      const x = ((ev.clientX - rect.left) / rect.width) * this.canvasNetQuad.width;
      const y = ((ev.clientY - rect.top) / rect.height) * this.canvasNetQuad.height;
      for (const hb of this.quadHitboxes) {
        if (Math.hypot(x - hb.x, y - hb.y) <= 9) {
          this.loadNeuron(hb.target);
          break;
        }
      }
    });
  }

  renderEEG(eegDots) {
    const ctx = this.ctxEEG;
    const cw = this.canvasEEG.width;
    const ch = this.canvasEEG.height;
    ctx.fillStyle = "#000000";
    ctx.fillRect(0, 0, cw, ch);

    let sx = 1.0, sy = 1.0;
    if (this.eegBg.complete && this.eegBg.naturalWidth > 0) {
      sx = cw / this.eegBg.naturalWidth;
      sy = ch / this.eegBg.naturalHeight;
      ctx.drawImage(this.eegBg, 0, 0, cw, ch);
    }

    for (const d of eegDots || []) {
      ctx.fillStyle = d.color || "#ffffff";
      ctx.beginPath();
      ctx.arc(d.x * sx, d.y * sy, 2.3, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  async searchNeurons(query) {
    const res = await fetch(`/api/netmon/search?q=${encodeURIComponent(query)}&limit=30`);
    if (!res.ok) return;
    const items = await res.json();
    this.netSearchResults.innerHTML = items
      .map(
        (it) =>
          `<button class="net-chip" data-nid="${it.id}">${it.name}${
            it.label && it.label !== it.name ? ` (${it.label})` : ""
          }</button>`
      )
      .join("");
    for (const btn of this.netSearchResults.querySelectorAll(".net-chip")) {
      btn.addEventListener("click", () => this.loadNeuron(Number(btn.dataset.nid)));
    }
    if (items.length > 0 && !this.currentNeuron) {
      this.loadNeuron(items[0].id);
    }
  }

  async loadNeuron(nid) {
    if (nid == null) return;
    const res = await fetch(`/api/netmon/neuron/${nid}`);
    if (!res.ok) return;
    const info = await res.json();
    this.currentNeuron = info;
    this._renderNetMon(info);
  }

  _renderNetMon(info) {
    const lbl = info.label && info.label !== info.name ? ` · "${info.label}"` : "";
    this.netNodeHeader.textContent = `#${info.id} ${info.name}${lbl} [${info.category}]`;

    // 1. Quad diagram (`UFNetMon.pb1Paint`)
    const ctx = this.ctxQuad;
    const w = this.canvasNetQuad.width;
    const h = this.canvasNetQuad.height;
    ctx.fillStyle = "#101720";
    ctx.fillRect(0, 0, w, h);

    const mx = w / 2, my = h / 2;
    const pad = 22;
    this.quadHitboxes = [];

    const drawGroup = (list, color, posFn) => {
      if (!list || !list.length) return;
      const shown = list.slice(0, 8);
      for (let i = 0; i < shown.length; i++) {
        const [gx, gy] = posFn(i, shown.length);
        ctx.strokeStyle = "#475569";
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.moveTo(mx, my);
        ctx.lineTo(gx, gy);
        ctx.stroke();

        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(gx, gy, 5.5, 0, Math.PI * 2);
        ctx.fill();
        this.quadHitboxes.push({ x: gx, y: gy, target: shown[i].target });
      }
    };

    const spanX = (i, n) => (n === 1 ? mx : pad + ((w - 2 * pad) * i) / (n - 1));
    drawGroup(info.axons.sur, "#f8fafc", (i, n) => [spanX(i, n), pad]);
    drawGroup(info.axons.sub, "#38bdf8", (i, n) => [spanX(i, n), h - pad]);
    drawGroup(info.axons.ret, "#ef4444", (i, n) => [pad + i * 10, my]);
    drawGroup(info.axons.por, "#22c55e", (i, n) => [w - pad - i * 10, my]);

    // Center active neuron
    ctx.fillStyle = "#eab308";
    ctx.beginPath();
    ctx.arc(mx, my, 7, 0, Math.PI * 2);
    ctx.fill();

    // 2. Mental contour reconstruction (`UFNetMon.pb2Paint`)
    const mctx = this.ctxMental;
    const mw = this.canvasNetMental.width;
    const mh = this.canvasNetMental.height;
    mctx.fillStyle = "#f8fafc";
    mctx.fillRect(0, 0, mw, mh);

    const lines = info.mental_lines || [];
    if (lines.length > 0) {
      let x1 = Infinity, y1 = Infinity, x2 = -Infinity, y2 = -Infinity;
      for (const [ax, ay, bx, by] of lines) {
        x1 = Math.min(x1, ax, bx);
        y1 = Math.min(y1, ay, by);
        x2 = Math.max(x2, ax, bx);
        y2 = Math.max(y2, ay, by);
      }
      const b = Math.min(mw, mh) - 24;
      const dx = Math.max(1, x2 - x1);
      const dy = Math.max(1, y2 - y1);
      const scale = Math.min(b / dx, b / dy);
      const ox = (mw - dx * scale) / 2;
      const oy = (mh - dy * scale) / 2;

      mctx.strokeStyle = "#0f172a";
      mctx.lineWidth = 1.8;
      for (const [ax, ay, bx, by] of lines) {
        mctx.beginPath();
        mctx.moveTo(ox + (ax - x1) * scale, oy + (ay - y1) * scale);
        mctx.lineTo(ox + (bx - x1) * scale, oy + (by - y1) * scale);
        mctx.stroke();
      }
    } else {
      mctx.fillStyle = "#94a3b8";
      mctx.font = "11px sans-serif";
      mctx.fillText("– kein Konturschema –", 28, mh / 2);
    }

    // 3. Clickable Axon list
    let listHtml = "";
    for (const [axName, arr] of Object.entries(info.axons)) {
      for (const syn of arr.slice(0, 15)) {
        const tLbl =
          syn.target_label && syn.target_label !== syn.target_name
            ? ` (${syn.target_label})`
            : "";
        listHtml += `
          <div class="net-axon-item" data-nid="${syn.target}">
            <span><strong>${axName}</strong> → ${syn.target_name}${tLbl}</span>
            <span>w=${syn.weight.toFixed(2)} [${syn.spat[0]},${syn.spat[1]}]</span>
          </div>`;
      }
    }
    this.netAxonList.innerHTML = listHtml || "<div>Keine aktiven Synapsen</div>";
    for (const row of this.netAxonList.querySelectorAll(".net-axon-item")) {
      row.addEventListener("click", () => this.loadNeuron(Number(row.dataset.nid)));
    }
  }

  renderValChange(state, dict) {
    if (!state) return;
    if (!this.valChangeBuilt) {
      this._buildValChangeDOM(state, dict);
      this.valChangeBuilt = true;
    }
    // Sync displayed values without interrupting active slider drag
    for (const el of this.valChangeContainer.querySelectorAll("[data-vc-readout]")) {
      const k = el.dataset.vcReadout;
      if (k.startsWith("ek_")) {
        const m = k.slice(3);
        el.textContent = Number(state.motives.epi_komp[m] ?? 0).toFixed(3);
      }
    }
  }

  rebuildValChange(state, dict) {
    this.valChangeBuilt = false;
    this.renderValChange(state, dict);
  }

  _buildValChangeDOM(state, dict) {
    const mem = state.memory_params;
    const modG = state.modulator_g;
    const weights = state.motives.weights;

    const sliderRow = (label, key, val, min, max, step) => `
      <div class="vc-row">
        <span>${label}</span>
        <input type="range" min="${min}" max="${max}" step="${step}" value="${val}" data-vc-key="${key}" />
        <span class="bar-val" id="vc_val_${key}">${Number(val).toFixed(step < 0.01 ? 4 : 2)}</span>
      </div>`;

    let html = `<div class="vc-section-title">${dict.vc_memory}</div>`;
    html += sliderRow("Vergessensrate", "vergessensrate", mem.vergessensrate, 0, 0.002, 0.00005);
    html += sliderRow("Grundverstärk.", "g_verstaerkung", mem.g_verstaerkung, 0.0001, 0.05, 0.0005);

    html += `<div class="vc-section-title">${dict.vc_modgains}</div>`;
    html += sliderRow("Arousal G", "arousal_g", modG.Arousal, 0, 2.0, 0.05);
    html += sliderRow("ResLev G", "res_lev_g", modG.ResolutionLevel, 0, 1.5, 0.05);
    html += sliderRow("SelectThr G", "select_g", modG.SelectThreshold, 0, 1.0, 0.02);

    html += `<div class="vc-section-title">${dict.vc_weights}</div>`;
    for (const m of Object.keys(MOTIVE_PALETTE)) {
      const wVal = weights[m] ?? 1.0;
      const ek = Number(state.motives.epi_komp[m] ?? 0).toFixed(3);
      html += `
        <div class="vc-row">
          <span>${m} <small style="color:#94a3b8">(eK:<b data-vc-readout="ek_${m}">${ek}</b>)</small></span>
          <input type="range" min="0" max="2.5" step="0.05" value="${wVal}" data-vc-key="weight_${m}" />
          <span class="bar-val" id="vc_val_weight_${m}">${Number(wVal).toFixed(2)}</span>
        </div>`;
    }

    this.valChangeContainer.innerHTML = html;
    for (const inp of this.valChangeContainer.querySelectorAll("input[data-vc-key]")) {
      inp.addEventListener("input", () => {
        const key = inp.dataset.vcKey;
        const val = Number(inp.value);
        const span = document.getElementById(`vc_val_${key}`);
        if (span) span.textContent = val.toFixed(Number(inp.step) < 0.01 ? 4 : 2);
        if (this.onSetParam) this.onSetParam(key, val);
      });
    }
  }
}
