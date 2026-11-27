# Documented Historical Quirks & Cleanups (`Psi 4.9.1.200` → `PyPSI 0.2`)

During the line-by-line port of Prof. Dr. Dietrich Dörner and Jürgen Gerdes's Borland Delphi simulation (**Psi 4.9.1.200**, dated October 17, 2003, Institute for Theoretical Psychology, University of Bamberg), we preserved **1:1 functional fidelity** to the cognitive architecture while cleaning up **six specific implementation quirks** found in the 2003 source code.

Each cleanup is documented below with its exact Delphi file/line location, the original Pascal code/comment, and the psychological and algorithmic reasoning for the fix.

---

## 1. Inverted Clamping in Automatism Effort (`S_Aufwand`)

- **Delphi Source**: `PsiCode/UStrukturen.Pas`, lines 2469–2504 (`S_Aufwand` vs. `S_PlanAufwand`)
- **Original 2003 Code**:
  ```pascal
  function S_Aufwand(VerProStart, VerProEnd: ToSyn; direction: TAxon): real;
  ...
    S_Aufwand := max(2, 0.5 + Neuronenzahl/8);
  end;

  function S_PlanAufwand(Synapse: ToSyn): real;
  ...
    S_PlanAufwand := min(2, 0.5 + Neuronenzahl/8);
  end;
  ```
- **Issue**: As noted in the header comment at line 2323 (*"Berechnung der Werte, die in die Kompetenz- und Bestimmtheits-Berechnung eingehen. 'S' steht für standardisiert, weil die Werte zwischen -1 und +1 [bzw. 0.5 und 2.0] liegen sollen"*), standardized effort was designed to start at `0.5` for a 1-step chain and cap at `2.0` for long chains (`>= 12` nodes). Using `max(2, ...)` in `S_Aufwand` forced every short automatism (`1..11` nodes) up to the maximum effort `2.0`, penalizing concise behavioral routines when computing expected competence gain `S_Nutzen * S_Gewissheit / S_Aufwand` in `UPSIMain.Pas` (lines 1673–1675).
- **Cleanup (`pypsi/engine/motivation.py` → `s_chain_metrics`)**:
  Standardized to `min(2.0, max(0.5, 0.5 + n_nodes / 8.0))`, matching `S_PlanAufwand` so short, direct sensorimotor chains yield higher net competence efficiency than long detours.

---

## 2. Hardcoded Debug Literal in Consummatory Satisfaction (`Consum`)

- **Delphi Source**: `PsiCode/UAction.pas`, lines 80–93 (`Consum`)
- **Original 2003 Code**:
  ```pascal
  r := store[mot]; s := abs(ExtentMotivEffect);
  if r > s then
    ExtentOfSatisfaction := 1{s}
  else
    ExtentOfSatisfaction := 1{r}; // Wenn das Ausmaß des Effektes des Operators
                             // größer ist als der Bedarf, ist das Ausmaß der
                             // Bedürfnisbefriedigung = dem Bedarf, sonst aber
                             // = dem Ausmaß des Effektes
  ...
  Consumption(Kompetenz, -3 * ExtentofSatisfaction); // Kompetenz +
  Consumption(Bestimmtheit, -1 * ExtentofSatisfaction); // Bestimmtheit +
  ```
- **Issue**: Two issues coincided here during 2003 debugging:
  1. `1{s}` and `1{r}` had temporary `1` literals left in front of commented-out `{s}` and `{r}`, causing even tiny satisfactions (e.g., nibbling `Sumpfgras` with `-0.1`) to award the maximum `1.0` satisfaction impulse (`-3.0 * Inkrement` to competence).
  2. `r := store[mot]` is the *fill level* rather than the *deficit* (`1 - store[mot]`), whereas Dörner's adjacent comment explicitly states that satisfaction cannot exceed the current *deficit* (`Bedarf`).
- **Cleanup (`pypsi/engine/session.py` → `_consum_effect`)**:
  Implemented `deficit = 1.0 - store[mot]` and `extent_of_sat = min(deficit, abs(extent_effect))`, fulfilling Dörner's exact specification so epistemic/heuristic competence and certainty gains scale proportionally with genuine need reduction.

---

## 3. Single-Level Subgoal Horizon in `ConSumFin`

- **Delphi Source**: `PsiCode/UPSIMain.Pas`, lines 54–93 (`ConSumFin`)
- **Original 2003 Code & Comment**:
  ```pascal
  moti := SeekMotiveforGoal(Obj); // mDDNeu 18.3./19.3.
  if moti = nilmotiv then // wenn Obj Zwischenziel
  begin
    ...
  end
  else ...
  // Man sollte diese Prozedur rekursiv aufbauen; jetzt hat sie nur
  // eine Ebene. ADD 1.3.02.
  ```
- **Issue**: In `InselIII`, several causal chains involve two or more object transformations before reaching the consummatory end-state (e.g., `BergsprengungNuc1 -> Hämmern -> BergsprengungNuc2 -> Nehmen -> BergsprengungNuc3a`, or `Säen` crop stages). A 1-step `if` prevented `ConSumFin` from following learned multi-step object chains to completion.
- **Cleanup (`pypsi/engine/session.py` → `_consum_fin`)**:
  Replaced the single-level branch with a bounded iterative subgoal loop (`depth < 5` with a `visited` schema set to prevent cycles), implementing Prof. Dörner's March 1, 2002 note (`ADD 1.3.02`).

---

## 4. Duplicate `ResolutionLevel` Gate in Exploration (`WhatCouldBeDone`)

- **Delphi Source**: `PsiCode/UPSIMain.Pas`, lines 2290–2303 (`WhatCouldBeDone`)
- **Original 2003 Code & Comment**:
  ```pascal
  if random < modulat[ResolutionLevel] then  // das ist doppelt!!
  begin
    Inc(Checkfreq[7]);
    Li := RemGenSuccOp('Manipul', ListPainAct);
    n := NListEl(li);
    for i := 1 to round(n * modulat[resolutionLevel]) do ...
  ```
- **Issue**: As Prof. Dörner himself flagged with `// das ist doppelt!!`, `RemGenSuccOp` already filters its recall fan by `ResolutionLevel` (`AddToFan(true)`), and the loop count scales by `round(n * ResolutionLevel)`. Wrapping the block in an additional `if random < ResolutionLevel` suppressed operator generalization cubically (`ResolutionLevel^3`) under moderate arousal.
- **Cleanup (`pypsi/engine/session.py` → `_what_could_be_done`)**:
  Removed the redundant outer `random < ResolutionLevel` gate while retaining the `round(len(gen_ops) * res_lev)` sample count.

---

## 5. Competence Polarity in Tonic Baseline Joy (`TFace.Update`)

- **Delphi Source**: `PsiCode/UFPsi.pas` lines 622–629 & `PsiCode/UFace.Pas` lines 1241–1305
- **Original 2003 Code**:
  ```pascal
  // UFPsi.pas:
  FFace.FaceUpdate(
    BedIn[Schaden]^.Activity,
    BedIn[Bestimmtheit]^.Activity, // maja: Bestimmtheit und Kompetenz nicht
    BedIn[Kompetenz]^.Activity,    // umdrehen!
    ...);

  // UFace.Pas:
  NewValues[cfFreude] := NewValues[cfKompetenz];
  DifValues[cfFreude] := Satisfaction / 2;
  ...
  NewValues[cfAerger] := (NewValues[cfBestimmtheit] + NewValues[cfKompetenz]) / 2 * sqr(0.5 + NewValues[cfAktivierung]);
  ...
  Emovalue[eFreude] := DifValues[cfFreude] + NewValues[cfFreude] / 6;
  ```
- **Issue**: Internally, `BedIn[Kompetenz]^.Activity = sqrt(1 - store[Kompetenz])` represents the **competence deficit (incompetence)** (`0.0` when fully competent, `1.0` when completely incompetent). In `UFace.Pas`, `cfKompetenz` is rightly treated as *incompetence* when computing `Ärger` (high incompetence + high arousal) and `Traurigkeit` (high incompetence + low arousal). However, setting `NewValues[cfFreude] := NewValues[cfKompetenz]` caused baseline tonic joy (`+ NewValues[cfFreude] / 6`) to *increase* with incompetence rather than competence!
- **Cleanup (`pypsi/engine/face_eeg.py` → `FaceModel.update`)**:
  Kept `cfKompetenz = inkompetenz` for `Ärger` and `Traurigkeit`, and set tonic baseline `Freude` to `1.0 - inkompetenz` (`store`-backed actual competence) plus phasic `Satisfaction / 2.0`. Consequently, a competent, satisfied Psi exhibits a calm slight smile (`Lip Corner Puller`), while a helpless Psi exhibits `Lip Corner Depressor` / `Lower Lip Depressor` without spurious tonic joy.

---

## 6. Sensory-Branch Pointer Offset in `Confirmation`

- **Delphi Source**: `PsiCode/UPSIMain.Pas`, lines 252–270 (`Confirmation`)
- **Original 2003 Code**:
  ```pascal
  'A': begin // Aktionsschema wird geprüft!
         NcheckAktion := nchecknextprot^.axon[sub]^.thisneuron;
         NcheckResult := NcheckNextprot^.axon[direction]^.thisneuron^.axon[sub]^.thisneuron;
         ...
       end;
  'S': begin
         NCheckResult := NcheckNextProt^.Axon[direction]^.thisneuron^.axon[sub]^.thisneuron;
         erinnert := junction(nchecknextprot^.axon[direction]^.thisneuron, NCheckresult, sub, ll);
         LiftInc(1, NCheckAktion);
       end;
  ```
- **Issue**: In an action triplet (`'A'`: `Sit -> Motor -> Result`), `NCheckNextProt` is the intermediate motor protocol node, so the resulting sensory state is one step further (`NCheckNextProt.axon[direction].sub`). In a pure sensory transition (`'S'`: `Sit1 -> Sit2`, compare lines 205–208 of `UPSIMain.Pas`), `NCheckNextProt` is *already* the resulting sensory protocol node (`Sit2`), so dereferencing an extra `.Axon[direction]` skipped past `Sit2` (or risked a `nil` pointer dereference at the end of the protocol) and passed `NCheckAktion` (`nil`) to `LiftInc`.
- **Cleanup (`rust/src/search.rs` → `confirmation`)**:
  In the `'S'` branch, `Confirmation` inspects `n_check_next.Sub` directly and logs `lift_inc(1.0, Some(c_res))`.
