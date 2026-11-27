// Main PyPSI Browser Application Coordinator (WebSocket, Web Audio, i18n, and Multi-Window Layout)

import { I18N } from "./i18n.js";
import { FaceCanvasRenderer } from "./face_canvas.js";
import { WorldViewsRenderer } from "./views_world.js";
import {
  EMOTION_PALETTE,
  MODULATOR_PALETTE,
  MOTIVE_PALETTE,
  renderBarGroup,
  renderStripChart,
} from "./charts.js";
import { InspectorsController } from "./inspectors.js";

let lang = "de";
let playing = false;
let latestState = null;
let ws = null;
let audioEnabled = true;
let audioPlaying = false;
const audioQueue = [];

// DOM References
const elStatusLine = document.getElementById("statusLine");
const selReality = document.getElementById("selectReality");
const selPersonality = document.getElementById("selectPersonality");
const inpSeed = document.getElementById("inputSeed");
const btnReset = document.getElementById("btnReset");
const btnPlay = document.getElementById("btnPlay");
const btnStep = document.getElementById("btnStep");
const btnFF = document.getElementById("btnFF");
const selSpeed = document.getElementById("selectSpeed");
const chkSaccades = document.getElementById("chkSaccades");
const chkFibers = document.getElementById("chkFibers");
const chkAudio = document.getElementById("chkAudio");
const workspace = document.getElementById("workspace");

const badgeActualMotive = document.getElementById("badgeActualMotive");
const valNukleo = document.getElementById("valNukleo");
const valExitus = document.getElementById("valExitus");
const valNeurons = document.getElementById("valNeurons");
const lblSitName = document.getElementById("lblSitName");
const lblObjName = document.getElementById("lblObjName");
const lblPhase = document.getElementById("lblPhase");
const lblLastAction = document.getElementById("lblLastAction");
const lblGoals = document.getElementById("lblGoals");
const statsStrip = document.getElementById("statsStrip");
const memoList = document.getElementById("memoList");

// Renderers
const faceRenderer = new FaceCanvasRenderer(document.getElementById("canvasFace"));

const worldRenderer = new WorldViewsRenderer({
  canvasSit: document.getElementById("canvasSituation"),
  canvasAct: document.getElementById("canvasAction"),
  canvasMap: document.getElementById("canvasUmgebung"),
  onMoveStation: (target) => sendCmd({ cmd: "manual_move", target }),
  onAggress: (x, y) => sendCmd({ cmd: "manual_aggress", x, y }),
});

const inspectors = new InspectorsController({
  canvasEEG: document.getElementById("canvasEEG"),
  canvasNetQuad: document.getElementById("canvasNetQuad"),
  canvasNetMental: document.getElementById("canvasNetMental"),
  netNodeHeader: document.getElementById("netNodeHeader"),
  netAxonList: document.getElementById("netAxonList"),
  netSearchResults: document.getElementById("netSearchResults"),
  valChangeContainer: document.getElementById("valChangeContainer"),
  onSetParam: (key, value) => sendCmd({ cmd: "set_param", key, value }),
});

function sendCmd(payload) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(payload));
  }
}

function playNextSound() {
  if (!audioEnabled || audioPlaying || audioQueue.length === 0) return;
  const name = audioQueue.shift();
  audioPlaying = true;
  const audio = new Audio(`/assets/waves/${encodeURIComponent(name)}.wav`);
  audio.volume = 0.7;
  const done = () => {
    audioPlaying = false;
    playNextSound();
  };
  audio.onended = done;
  audio.onerror = done;
  audio.play().catch(done);
}

function enqueueSounds(sounds) {
  if (!audioEnabled || !sounds || !sounds.length) return;
  for (const s of sounds.slice(0, 3)) {
    if (audioQueue.length < 4) audioQueue.push(s);
  }
  playNextSound();
}

function applyTranslations() {
  const dict = I18N[lang];
  document.documentElement.lang = lang;
  for (const el of document.querySelectorAll("[data-i18n]")) {
    const key = el.dataset.i18n;
    if (key === "btn_start") {
      el.textContent = playing ? dict.btn_stop : dict.btn_start;
    } else if (dict[key]) {
      el.textContent = dict[key];
    }
  }
  if (latestState) {
    inspectors.rebuildValChange(latestState, dict);
    renderState(latestState, false);
  }
}

function updatePlayButton() {
  const dict = I18N[lang];
  btnPlay.textContent = playing ? dict.btn_stop : dict.btn_start;
}

function renderState(state, playAudio = true) {
  latestState = state;
  const dict = I18N[lang];

  elStatusLine.textContent = dict.status_fmt(
    state.reality,
    state.tick,
    state.age,
    state.situation.name
  );

  // Badges & headers
  const mKey = state.cognitive.actual_motive;
  badgeActualMotive.textContent = dict.motives[mKey] || mKey;
  badgeActualMotive.style.borderColor = state.cognitive.actual_motive_color;
  badgeActualMotive.style.color = state.cognitive.actual_motive_color;

  valNukleo.textContent = state.motives.n_nukleo;
  valExitus.textContent = state.motives.n_exitus;
  valNeurons.textContent = state.cognitive.neuron_count;

  lblSitName.textContent = state.situation.name;
  lblObjName.textContent = state.situation.object_name;
  lblPhase.textContent = dict.phases[state.cognitive.phase] || state.cognitive.phase;
  lblLastAction.textContent = state.cognitive.last_action;

  const goals = state.cognitive.goals || [];
  lblGoals.textContent = goals.length
    ? `${dict.cap_goals}: ${goals.join(", ")}`
    : dict.cap_no_goals;

  // Bars & Strip Charts
  renderBarGroup(
    document.getElementById("motiveBars"),
    state.motives.chart,
    MOTIVE_PALETTE,
    dict.motives
  );
  renderStripChart(
    document.getElementById("chartMotives"),
    state.history.motives,
    MOTIVE_PALETTE
  );

  renderBarGroup(
    document.getElementById("emotionBars"),
    state.face.emotions,
    EMOTION_PALETTE,
    dict.emotions
  );
  renderStripChart(
    document.getElementById("chartEmotions"),
    state.history.emotions,
    EMOTION_PALETTE
  );

  const modCombined = { ...state.modulators, ...state.tendencies };
  renderBarGroup(
    document.getElementById("modulatorBars"),
    modCombined,
    MODULATOR_PALETTE,
    dict.modulators
  );
  renderStripChart(
    document.getElementById("chartModulators"),
    state.history.modulators,
    MODULATOR_PALETTE
  );

  // Canvases
  worldRenderer.renderSituation(state.situation);
  worldRenderer.renderAction(state.situation);
  worldRenderer.renderMap(state.situation);
  faceRenderer.render(state.face);
  inspectors.renderEEG(state.eeg_dots);
  inspectors.renderValChange(state, dict);

  // Performance summary & Memo log
  const st = state.stats;
  statsStrip.innerHTML = `
    <span>Orte: <b>${st.n_loc}</b></span>
    <span>Loko+: <b>${st.n_suc_loc}</b></span>
    <span>Mani+: <b>${st.n_suc_man}</b></span>
    <span>Ziele+: <b>${st.n_goals_learned}</b></span>
    <span>Avers-: <b>${st.n_aversions_learned}</b></span>
    <span>Auto+: <b>${st.n_autos_succeeded}</b></span>
    <span>Pläne: <b>${st.n_plans_succeeded}/${st.n_plans_made}</b></span>
  `;

  memoList.innerHTML = (state.memo || [])
    .slice()
    .reverse()
    .map(
      (m) =>
        `<div class="memo-entry ${m.level}">[${String(m.tick).padStart(3, "0")}] ${
          lang === "en" ? m.en : m.de
        }</div>`
    )
    .join("");

  if (playAudio) {
    enqueueSounds(state.sounds);
  }
}

function populateSelect(sel, options, currentVal) {
  sel.innerHTML = options
    .map((opt) => `<option value="${opt}" ${opt === currentVal ? "selected" : ""}>${opt}</option>`)
    .join("");
}

function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws`);

  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "init") {
      playing = Boolean(msg.playing);
      updatePlayButton();
      populateSelect(selReality, msg.realities || ["InselIII"], msg.state.reality);
      populateSelect(selPersonality, msg.personalities || ["Param"], msg.state.personality);
      worldRenderer.setWorldMap(msg.world_map);
      faceRenderer.setGeometry(msg.face_geometry);
      inspectors.rebuildValChange(msg.state, I18N[lang]);
      renderState(msg.state, false);
      inspectors.searchNeurons("");
    } else if (msg.type === "tick") {
      playing = Boolean(msg.playing);
      updatePlayButton();
      renderState(msg.state, true);
    } else if (msg.type === "status") {
      playing = Boolean(msg.playing);
      updatePlayButton();
    }
  };

  ws.onclose = () => {
    setTimeout(connectWebSocket, 1500);
  };
}

// Wire UI Controls
btnPlay.addEventListener("click", () => sendCmd({ cmd: "toggle_play" }));
btnStep.addEventListener("click", () => sendCmd({ cmd: "step" }));
btnFF.addEventListener("click", () => sendCmd({ cmd: "fast_forward", ticks: 50 }));

selSpeed.addEventListener("change", () => {
  sendCmd({ cmd: "set_speed", tps: Number(selSpeed.value) });
});

btnReset.addEventListener("click", async () => {
  const res = await fetch("/api/reset", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      reality: selReality.value || "InselIII",
      personality: selPersonality.value || "Param",
      seed: Number(inpSeed.value || 2),
    }),
  });
  if (res.ok) {
    const data = await res.json();
    worldRenderer.setWorldMap(data.world_map);
    inspectors.currentNeuron = null;
    inspectors.rebuildValChange(data.state, I18N[lang]);
    renderState(data.state, false);
    inspectors.searchNeurons("");
  }
});

chkSaccades.addEventListener("change", () => {
  worldRenderer.showSaccades = chkSaccades.checked;
  sendCmd({ cmd: "set_options", saccades: chkSaccades.checked });
  if (latestState) worldRenderer.renderSituation(latestState.situation);
});

chkFibers.addEventListener("change", () => {
  faceRenderer.showFibers = chkFibers.checked;
  if (latestState) faceRenderer.render(latestState.face);
});

chkAudio.addEventListener("change", () => {
  audioEnabled = chkAudio.checked;
  if (!audioEnabled) audioQueue.length = 0;
});

// Layout toggle (`Work` vs `Demo`)
for (const btn of document.querySelectorAll("#layoutToggle .seg-btn")) {
  btn.addEventListener("click", () => {
    for (const b of document.querySelectorAll("#layoutToggle .seg-btn")) {
      b.classList.remove("active");
    }
    btn.classList.add("active");
    const mode = btn.dataset.layout;
    workspace.classList.toggle("layout-work", mode === "work");
    workspace.classList.toggle("layout-demo", mode === "demo");
    if (latestState) worldRenderer.renderMap(latestState.situation);
  });
}

// Language toggle (`DE` vs `EN`)
for (const btn of document.querySelectorAll("#langToggle .seg-btn")) {
  btn.addEventListener("click", () => {
    for (const b of document.querySelectorAll("#langToggle .seg-btn")) {
      b.classList.remove("active");
    }
    btn.classList.add("active");
    lang = btn.dataset.lang;
    applyTranslations();
  });
}

// Inspector Tabs (`EEG` | `NetMon` | `ValChange`)
for (const tabBtn of document.querySelectorAll(".inspector-tabs .tab-btn")) {
  tabBtn.addEventListener("click", () => {
    for (const b of document.querySelectorAll(".inspector-tabs .tab-btn")) {
      b.classList.remove("active");
    }
    for (const p of document.querySelectorAll(".tab-pane")) {
      p.classList.remove("active");
    }
    tabBtn.classList.add("active");
    const pane = document.getElementById(`pane-${tabBtn.dataset.tab}`);
    if (pane) pane.classList.add("active");
    if (tabBtn.dataset.tab === "netmon") {
      if (latestState?.cognitive?.kzg0_id != null && !inspectors.currentNeuron) {
        inspectors.loadNeuron(latestState.cognitive.kzg0_id);
      } else {
        inspectors.searchNeurons(document.getElementById("netSearchInput").value);
      }
    }
  });
}

document.getElementById("btnNetSearch").addEventListener("click", () => {
  inspectors.searchNeurons(document.getElementById("netSearchInput").value);
});
document.getElementById("netSearchInput").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter") {
    inspectors.searchNeurons(ev.target.value);
  }
});
document.getElementById("btnNetKzg0").addEventListener("click", () => {
  if (latestState?.cognitive?.kzg0_id != null) {
    inspectors.loadNeuron(latestState.cognitive.kzg0_id);
  }
});

// Compass bar manual locomotion
for (const btn of document.querySelectorAll("#compassBar button")) {
  btn.addEventListener("click", () => {
    sendCmd({ cmd: "manual_move_dir", direction: btn.dataset.dir });
  });
}

connectWebSocket();
