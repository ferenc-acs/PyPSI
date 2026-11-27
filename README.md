# PyPSI — Web-Based Python + Rust Port of Prof. Dr. Dietrich Dörner's PSI Simulation

An authentic, 1:1 functional port of the classic Borland Delphi simulation **Psi 4.9.1.200** (October 17, 2003) developed by **Prof. Dr. Dietrich Dörner, Jürgen Gerdes**, and colleagues at the Institute for Theoretical Psychology, University of Bamberg (*Bauplan für eine Seele*, 1999; *Die Mechanik des Seelenwagens*, 2002).

## Highlights

- **Authentic Delphi Worlds & Assets**: Directly loads the original `Insel`, `InselIII`, and `Kanal` labyrinth realities (`Situationen.Dat`, `Umgebung.Dat`, `Manipulation.Dat`, `Aktionen.Dat`, `Behaviour.Dat`, `Vorwissen.Dat`), `.bmp` object contours & gripper animations, `.wav` spoken utterances, and personality presets (`Param.Dat`, `origParam.Dat`, `depParam.Dat`, `ForgetIt`, etc.) from `../PsiCode/`.
- **Rust High-Performance Core (`psi_core_rs`)**:
  - Arena-allocated spatiotemporal neural graph with all 10 `TAxon` types (`por, ret, sub, sur, toSatis, toGoal, toNeed, toAvers, Lan, Pic`), root-quadratic synaptic decay, stochastic `Junction` conduction, and `ReInforceRetro` backpropagation.
  - Full outward-spiral saccadic contour perception (`UPercept.Pas` / `HyPercept`) using the 4 Hubel-Wiesel line sensors (`Hor2, Ver2, Dia2, ADi2`).
  - Fast forward/backward `Association`, `Confirmation` refutation checks, and depth-limited `Planen`.
- **Complete Cognitive, Motivational & Emotional Architecture**:
  - All **7 needs** (`Hunger, Durst, Nukleo, Schaden, Bestimmtheit, Kompetenz, Affiliation`), epistemic competence (`EpiKomp`), `ARaS` arousal, `ResolutionLevel` (`Auflösungsgrad`), `SelectThreshold` (`Selektionsschwelle`), 5 action tendencies, and all **29 `KompBest` cognitive feedback stations**.
  - Full **Rasmussen action-regulation cascade**: `LookAround` → `Automatismus` → `PlanenUndTun` → `WhatCouldBeDone` → `Ruhe`.
  - Maja Dshemuchadse's **262-point, 14-muscle Bézier facial expression model** (`UFace.Pas` + `Face.Dat`) driven by 8 emergent emotions, plus live sagittal brain **EEG** (`UFEEG.pas`) and **NetMon** with mental contour reconstruction (`UFNetMon.pas`).
- **Zero-Node Web Dashboard**: Python **FastAPI + WebSockets** serving a clean **Vanilla ES-Module + HTML5 Canvas + Web Audio** workspace with **Work / Demo** layouts and instant **German / English (`DE` / `EN`)** switching.

## Quick Start

```bash
# 1. Build the Rust extension into the virtualenv
.venv/bin/maturin develop --release

# 2. Run Rust + Python test suites
cargo test --manifest-path rust/Cargo.toml
.venv/bin/pytest -v

# 3. Start the web simulation server (http://127.0.0.1:8000)
.venv/bin/pypsi-web
```

## Documentation

- [Documented Historical Quirks & Cleanups](docs/DELPHI_QUIRKS_AND_CLEANUPS.md): Detailed psychological and algorithmic rationale for the 6 historical cleanups applied during the port from `Psi 4.9.1.200`.
- [Implementation Status](STATUS.md): Overview of ported Delphi units and verification coverage.
