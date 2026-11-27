"""PSI 7-Need Motivational System, Modulators, Action Tendencies, and 29 `KompBest` Stations.

Ports `UStrukturen.Pas` (L1710-1748, L2210-2216, L2326-2615) and `UPSIMain.Pas` (L139-152, L1341-1450)
from Dietrich Dörner & Jürgen Gerdes's `Psi 4.9.1.200` (Oct 2003).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..reality.loader import PersonalityParams

if TYPE_CHECKING:
    from pypsi._core_rs import PsiCoreGraph

# Exact enum order from `TMotiv` (`UStrukturen.Pas` L78)
MOTIVES: tuple[str, ...] = (
    "nilMotiv",      # 0
    "Hunger",        # 1
    "Durst",         # 2
    "Nukleo",        # 3
    "Schaden",       # 4
    "Bestimmtheit",  # 5
    "Kompetenz",     # 6
    "Affiliation",   # 7
)

MOTIVE_INDEX: dict[str, int] = {m.lower(): i for i, m in enumerate(MOTIVES)}
MOTIVE_INDEX["affili"] = 7

# Exact colors (`colmot` in `UStrukturen.Pas` L246-248, converted from Delphi TColor to hex)
MOTIVE_COLORS: dict[str, str] = {
    "nilMotiv": "#ffffff",
    "Hunger": "#00ff00",        # clLime
    "Durst": "#3b82f6",         # clBlue (lightened slightly for dark/light readability)
    "Nukleo": "#c0c0c0",        # clSilver
    "Schaden": "#eab308",       # clYellow
    "Bestimmtheit": "#06b6d4",  # clAqua
    "Kompetenz": "#d946ef",     # clFuchsia
    "Affiliation": "#ff8800",   # $000088FF (BGR -> RGB #FF8800)
}

TENDENCIES: tuple[str, ...] = (
    "Safeguard",
    "Aggression",
    "Flight",
    "SpecExplo",
    "DivExplo",
)

# 1-indexed station weights (`KompBestGewichtungenInitialisieren` in `UStrukturen.Pas` L2326-2388)
KOMP_GEWICHTUNG: dict[int, float] = {
    1: 0.06, 2: -0.07, 3: -0.05, 4: -0.06, 5: -0.08, 6: 0.07, 7: 0.08,
    8: -0.05, 9: -0.05, 10: -0.07, 11: 0.07, 12: 0.07, 13: 0.045, 14: -0.052,
    15: 0.07, 16: 0.0, 17: 0.04, 18: 0.01, 19: -0.012, 20: 0.07, 21: 0.0,
    22: 0.0, 23: -0.04, 24: 0.02, 25: -0.045, 26: 0.1, 27: -0.062,
    28: 0.014, 29: 0.03,
}

BEST_GEWICHTUNG: dict[int, float] = {
    1: 0.1, 2: -0.1, 3: -0.15, 4: -0.05, 5: 0.0, 6: 0.2, 7: 0.1,
    8: -0.15, 9: -0.05, 10: 0.0, 11: 0.2, 12: 0.1, 13: -0.08, 14: -0.03,
    15: 0.0, 16: 0.0, 17: 0.05, 18: -0.05, 19: -0.02, 20: 0.2, 21: 0.0,
    22: 0.0, 23: 0.0, 24: 0.0, 25: -0.01, 26: 0.15, 27: 0.01, 28: 0.0,
    29: -0.12,
}


@dataclass
class MotivationEngine:
    """Manages PSI's 7 need stores, indicators (`BedIn`), modulators, and motive selection."""

    max_nukleo: int = 104
    n_nukleo: int = 5
    actual_motiv: int = 0  # index into MOTIVES (0 = nilMotiv)
    last_time: int = 0
    age_mot_old: int = 0
    alt_arousal: float = 0.0

    # Indexed 1..7
    store: list[float] = field(default_factory=lambda: [0.0] + [1.0] * 7)
    activity: list[float] = field(default_factory=lambda: [0.0] * 8)
    alt_bed: list[float] = field(default_factory=lambda: [0.0] * 8)
    motiv_gewicht: list[float] = field(default_factory=lambda: [0.0] + [1.0] * 7)
    inkrement: list[float] = field(default_factory=lambda: [0.0] + [0.001] * 7)
    dekrement: list[float] = field(default_factory=lambda: [0.0] + [1.0] * 7)
    total_consum: list[float] = field(default_factory=lambda: [0.0] * 8)
    total_in: list[float] = field(default_factory=lambda: [0.0] * 8)
    epi_komp_cache: list[float] = field(default_factory=lambda: [0.0] * 8)

    # Modulators: Arousal, ResolutionLevel, SelectThreshold
    modulat: dict[str, float] = field(
        default_factory=lambda: {
            "Arousal": 0.0,
            "ResolutionLevel": 1.0,
            "SelectThreshold": 0.0,
        }
    )
    modulat_g: dict[str, float] = field(
        default_factory=lambda: {
            "Arousal": 0.75,
            "ResolutionLevel": 0.70,
            "SelectThreshold": 0.10,
        }
    )
    modulat_min: dict[str, float] = field(
        default_factory=lambda: {
            "Arousal": 0.0,
            "ResolutionLevel": 0.0,
            "SelectThreshold": 0.0,
        }
    )
    modulat_max: dict[str, float] = field(
        default_factory=lambda: {
            "Arousal": 1.0,
            "ResolutionLevel": 1.0,
            "SelectThreshold": 1.0,
        }
    )

    act_ten: dict[str, float] = field(
        default_factory=lambda: {t: 0.0 for t in TENDENCIES}
    )
    station_counts: dict[int, int] = field(default_factory=lambda: {i: 0 for i in range(1, 30)})

    def apply_personality(self, params: PersonalityParams, graph: PsiCoreGraph, reset_stores: bool = True) -> None:
        graph.set_memory_params(
            params.vergessensrate, params.protokoll_faktor, params.g_verstaerkung
        )
        for idx in range(1, 8):
            mname = MOTIVES[idx]
            gw, inc, dec = params.motive_params.get(mname, (1.0, 0.001, 1.0))
            self.motiv_gewicht[idx] = gw
            self.inkrement[idx] = inc
            self.dekrement[idx] = dec
            if reset_stores:
                self.store[idx] = 1.0 if gw > 0.0 else 0.0
                self.activity[idx] = 0.0

        if reset_stores:
            # `bedin[nukleo]^.activity := motivgewicht[nukleo]` (`UStrukturen.Pas` L2800)
            self.activity[3] = self.motiv_gewicht[3]

        for mod_key in ("Arousal", "ResolutionLevel", "SelectThreshold"):
            gw, mn, mx = params.modulator_params.get(mod_key, (0.7, 0.0, 1.0))
            self.modulat_g[mod_key] = gw
            self.modulat_min[mod_key] = mn
            self.modulat_max[mod_key] = mx

        self._sync_to_graph(graph)

    def _sync_to_graph(self, graph: PsiCoreGraph) -> None:
        std = graph.get_standard_ids()
        bed_ids = std["bed_in"]
        for idx in range(1, 8):
            graph.set_neuron_activity(bed_ids[idx], self.activity[idx])
        graph.set_neuron_activity(std["aras"], self.modulat["Arousal"])
        graph.set_resolution_level(self.modulat["ResolutionLevel"])

    def set_modulat(self, key: str, new_val: float) -> None:
        lo = self.modulat_min.get(key, 0.0)
        hi = self.modulat_max.get(key, 1.0)
        self.modulat[key] = max(lo, min(hi, new_val))

    def consumption(self, motiv_idx: int, extent_of_consum: float, graph: PsiCoreGraph | None = None) -> None:
        """`Consumption` (`UStrukturen.Pas` L1710-1748).

        Positive `extent_of_consum` = consumption / deficit increase (`store` decreases).
        Negative `extent_of_consum` = satisfaction / replenishment (`store` increases).
        """
        if motiv_idx <= 0 or motiv_idx > 7:
            return

        if extent_of_consum > 0.0:
            consum = (
                extent_of_consum
                if motiv_idx == 3
                else self.inkrement[motiv_idx] * extent_of_consum
            )
            self.total_consum[motiv_idx] += consum
        else:
            consum = (
                extent_of_consum
                if motiv_idx == 3
                else self.dekrement[motiv_idx] * extent_of_consum
            )
            self.total_in[motiv_idx] -= consum

        norm_consum = (consum / self.max_nukleo) if motiv_idx == 3 else consum
        self.store[motiv_idx] = max(0.0, min(1.0, self.store[motiv_idx] - norm_consum))

        if motiv_idx != 3:
            self.activity[motiv_idx] = math.sqrt(max(0.0, 1.0 - self.store[motiv_idx]))
        else:
            if norm_consum >= 0.0:
                self.activity[3] += (
                    self.motiv_gewicht[3] - self.activity[3]
                ) * self.inkrement[3]
            else:
                self.activity[3] -= self.activity[3] * self.dekrement[3]
            self.activity[3] = max(0.0, min(1.0, self.activity[3]))

        if graph is not None:
            bed_id = graph.get_standard_ids()["bed_in"][motiv_idx]
            graph.set_neuron_activity(bed_id, self.activity[motiv_idx])

    def need_and_competence(self, graph: PsiCoreGraph) -> None:
        """`NeedAndCompetence` (`UPSIMain.Pas` L139-152): ongoing unsatisfied needs erode competence."""
        age = graph.age
        dt = max(0, age - self.age_mot_old)
        r = 0.0
        for mi in range(1, 8):
            if mi != 3:  # exclude Nukleo
                r += self.activity[mi] * self.motiv_gewicht[mi] * dt
        self.store[6] = max(0.0, self.store[6] - (r / 500_000.0) * self.inkrement[6])
        self.activity[6] = math.sqrt(max(0.0, 1.0 - self.store[6]))
        self.age_mot_old = age

    def motive_strength(self, motiv_idx: int, graph: PsiCoreGraph) -> float:
        """`MotiveStrength` (`UStrukturen.Pas` L2210-2216): Expectancy x Value (`(Kompetenz + EpiKomp) * Bed * Weight`)."""
        if motiv_idx <= 0 or motiv_idx > 7:
            return 0.0
        ek = graph.epi_komp(motiv_idx)
        self.epi_komp_cache[motiv_idx] = ek
        s = min(1.0, (1.0 - self.activity[6]) + ek)
        return self.activity[motiv_idx] * self.motiv_gewicht[motiv_idx] * s

    def run_motivation_step(self, graph: PsiCoreGraph) -> tuple[int, bool]:
        """`Function Motivation: TMotiv` (`UPSIMain.Pas` L1341-1450).

        Returns `(selected_motiv_idx, motive_changed)`.
        """
        age = graph.age
        diff_time = max(0, age - self.last_time)
        self.last_time = age
        self.alt_arousal = self.modulat["Arousal"]

        max_dev = 0.0
        max_sw = 0.0
        best_motiv = 0
        ract = 0.0
        weighted_sum = 0.0

        for bi in range(1, 8):
            self.alt_bed[bi] = self.activity[bi]
            if bi in (1, 2, 7):  # Hunger, Durst, Affiliation metabolic drain
                self.consumption(bi, diff_time * 0.01, graph)
            elif bi == 3:  # Nukleo recovery toward motiv_gewicht
                if self.activity[3] < self.motiv_gewicht[3]:
                    self.activity[3] = min(
                        self.motiv_gewicht[3],
                        self.activity[3]
                        + (self.motiv_gewicht[3] - self.activity[3]) * diff_time * 0.001,
                    )
            elif bi == 4:  # Schaden slow natural healing
                self.consumption(4, diff_time * -0.000001, graph)

            s = self.activity[bi]
            sw = self.motive_strength(bi, graph)
            if bi == self.actual_motiv:
                ract = sw
            if s > max_dev:
                max_dev = s
            weighted_sum += s * self.motiv_gewicht[bi]
            if sw > max_sw:
                max_sw = sw
                best_motiv = bi

        # Logarithmic ARaS arousal (`UPSIMain.Pas` L1394)
        arousal = min(1.0, math.log(1.0 + self.modulat_g["Arousal"] * weighted_sum))
        self.set_modulat("Arousal", arousal)
        r = self.modulat["Arousal"]
        self.set_modulat("ResolutionLevel", 1.0 - (r * self.modulat_g["ResolutionLevel"]))
        self.set_modulat("SelectThreshold", r * self.modulat_g["SelectThreshold"])

        # 5 Action tendencies (`ActTen` in `UPSIMain.Pas` L1404-1413)
        unbest = self.activity[5]
        inkomp = self.activity[6]
        self.act_ten["Aggression"] = unbest * (1.0 - inkomp)
        self.act_ten["Flight"] = unbest * inkomp
        self.act_ten["Safeguard"] = unbest * inkomp
        self.act_ten["DivExplo"] = inkomp * (1.0 - inkomp)
        self.act_ten["SpecExplo"] = unbest * (1.0 - inkomp)

        # Motive selection with lateral inhibition (`SelectThreshold`)
        prev_motiv = self.actual_motiv
        motif = prev_motiv
        changed = False

        if r < self.modulat["SelectThreshold"]:
            motif = 0
        else:
            if motif == 0:
                motif = best_motiv
                changed = motif != prev_motiv
            elif best_motiv != motif:
                if (max_sw - self.modulat["SelectThreshold"]) > ract:
                    motif = best_motiv
                    changed = True
                    graph.lift_inc(3.0, None)

        self.actual_motiv = motif
        self._sync_to_graph(graph)

        if motif == 0:
            self.komp_best_consumption(17, 1.0, 1.0, graph)
        else:
            sb = self.s_beduerfnisse()
            self.komp_best_consumption(18, sb, 0.0, graph)

        return motif, changed

    def s_beduerfnisse(self) -> float:
        """`S_Beduerfnisse` (`UStrukturen.Pas` L2406-2418)."""
        bed = sum(self.activity[1:8])
        return min(2.0, max(0.5, bed / 5.0))

    def s_chain_metrics(
        self,
        graph: PsiCoreGraph,
        start_prot: int,
        end_prot: int,
        direction: str,
    ) -> tuple[float, float, float]:
        """Compute `(S_Nutzen, S_Gewissheit, S_Aufwand)` for an automatism chain.

        Applies Historical Cleanup #1 to `S_Aufwand` (`min(2.0, max(0.5, 0.5 + n / 8.0))`)
        matching `S_PlanAufwand` rather than the inverted `max(2, ...)` in `UStrukturen.Pas` L2485.
        """
        bed_ids = graph.get_standard_ids()["bed_in"]
        cur = start_prot
        n_nodes = 0
        syn_sum = 0.0
        syn_cnt = 0
        val_change = 3.0
        guard = 0

        while guard < 256:
            guard += 1
            n_nodes += 1
            sub_targets = graph.list_targets(cur, "sub")
            if sub_targets:
                sub_id, sub_w, _ = sub_targets[0]
                syn_sum += sub_w
                syn_cnt += 1
                for m_idx in range(1, 8):
                    w = graph.junction(bed_ids[m_idx], sub_id, "toGoal")
                    if w is not None:
                        val_change += w

            if cur == end_prot:
                break
            next_targets = graph.list_targets(cur, direction)
            if not next_targets:
                break
            nxt_id, nxt_w, _ = next_targets[0]
            syn_sum += nxt_w
            syn_cnt += 1
            cur = nxt_id

        nutzen = min(2.0, 0.7 + val_change / 10.0) if val_change >= 0 else max(-2.0, -0.7 + val_change / 10.0)
        gewissheit = min(2.0, max(0.5, (syn_sum / syn_cnt) if syn_cnt > 0 else 0.5))
        # Historical Cleanup #1: bounded `[0.5, 2.0]` instead of `max(2, ...)`
        aufwand = min(2.0, max(0.5, 0.5 + n_nodes / 8.0))
        return nutzen, gewissheit, aufwand

    def s_plan_metrics(self, graph: PsiCoreGraph, plan_steps: list[int]) -> tuple[float, float, float]:
        """Compute `(S_PlanNutzen, S_PlanGewissheit, S_PlanAufwand)` (`UStrukturen.Pas` L2448-2559)."""
        if not plan_steps:
            return 0.7, 0.5, 0.5
        bed_ids = graph.get_standard_ids()["bed_in"]
        act_bed = bed_ids[self.actual_motiv] if self.actual_motiv > 0 else bed_ids[1]
        val_change = 1.0
        syn_sum = 0.0
        syn_cnt = 0

        for step_nid in plan_steps:
            w = graph.junction(act_bed, step_nid, "toGoal")
            if w is not None:
                val_change += w
            for ax in ("por", "ret", "sub"):
                tgs = graph.list_targets(step_nid, ax)
                if tgs:
                    syn_sum += tgs[0][1]
                    syn_cnt += 1

        nutzen = min(2.0, 0.7 + val_change / 10.0)
        gewissheit = min(2.0, max(0.5, (syn_sum / syn_cnt) if syn_cnt > 0 else 0.5))
        aufwand = min(2.0, max(0.5, 0.5 + len(plan_steps) / 8.0))
        return nutzen, gewissheit, aufwand

    def komp_best_consumption(
        self,
        station: int,
        komp_staerke: float,
        best_staerke: float,
        graph: PsiCoreGraph | None = None,
    ) -> None:
        """`KompBestConsumption` (`UStrukturen.Pas` L2594-2611)."""
        if komp_staerke > 0.0:
            komp_staerke = min(1.3, max(0.6, komp_staerke))
        elif komp_staerke < 0.0:
            komp_staerke = min(-0.6, max(-1.3, komp_staerke))

        if best_staerke > 0.0:
            best_staerke = min(1.3, max(0.6, best_staerke))
        elif best_staerke < 0.0:
            best_staerke = min(-0.6, max(-1.3, best_staerke))

        kw = KOMP_GEWICHTUNG.get(station, 0.0)
        bw = BEST_GEWICHTUNG.get(station, 0.0)
        self.consumption(6, kw * komp_staerke, graph)
        self.consumption(5, -bw * best_staerke, graph)
        self.station_counts[station] = self.station_counts.get(station, 0) + 1

    def chart_motive_values(self) -> dict[str, float]:
        """Values plotted in `UFMotive.pas` L87-90 (`1 - activity` for Bestimmtheit & Kompetenz)."""
        out: dict[str, float] = {}
        for idx in range(1, 8):
            mname = MOTIVES[idx]
            if mname in ("Bestimmtheit", "Kompetenz"):
                out[mname] = round(1.0 - self.activity[idx], 4)
            else:
                out[mname] = round(self.activity[idx], 4)
        return out
