"""Complete PSI Behavioral & Cognitive Session porting `UFPsi.pas`, `UPSIMain.Pas`, and `UAction.pas`."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from pypsi._core_rs import PsiCoreGraph

from ..reality.bitmaps import BitmapLibrary, png_to_data_url
from ..reality.loader import MOTIVE_NAMES, PsiAssets, rgb_to_hex
from ..reality.world import RealityWorld
from .face_eeg import EEGMapper, FaceModel
from .motivation import MOTIVE_COLORS, MOTIVE_INDEX, MOTIVES, MotivationEngine


@dataclass
class PerformanceStats:
    n_suc_loc: int = 0
    n_usu_loc: int = 0
    n_loc: int = 1
    n_exitus: int = 0
    n_agg: int = 0
    n_suc_man: int = 0
    n_usu_man: int = 0
    n_tri_err: int = 0
    n_plans_made: int = 0
    n_plans_succeeded: int = 0
    n_autos_succeeded: int = 0
    n_goals_learned: int = 0
    n_aversions_learned: int = 0


class PsiSession:
    """Orchestrates one complete PSI agent + Reality world instance."""

    def __init__(
        self,
        assets: PsiAssets | None = None,
        bitmaps: BitmapLibrary | None = None,
        reality_name: str = "InselIII",
        personality_name: str = "Param",
        seed: int = 2,
    ) -> None:
        self.assets = assets or PsiAssets()
        self.bitmaps = bitmaps or BitmapLibrary(self.assets.bitmaps_dir)
        self.seed = seed
        self.reality_name = reality_name
        self.personality_name = personality_name

        self.graph = PsiCoreGraph(seed)
        self.world = RealityWorld(self.assets, self.bitmaps, reality_name=reality_name, seed=seed)
        self.graph.register_mani_actors(self.world.manipulation_types)

        self.motivation = MotivationEngine()
        self.personality = self.assets.load_personality(personality_name)
        self.motivation.apply_personality(self.personality, self.graph, reset_stores=True)

        self.face = FaceModel(self.assets.face_geometry)
        self.eeg = EEGMapper()

        # Working memory & orientation state (`UStrukturen.Pas` L193-252)
        self.cnr: int = 0
        self.lta: int = 0
        self.limit: int = 100_000
        self.need_ext_vers: int = 0
        self.prob_speak: float = 0.65
        self.record_saccades: bool = True
        self.eeg_enabled: bool = True

        self.situation_schema: int | None = None
        self.objekt_schema: int | None = None
        self.loc_sit: tuple[int, int] = (0, 0)
        self.loc_ob: tuple[int, int] = (0, 0)
        self.focus_point: tuple[int, int] | None = None
        self.new_oriented: bool = False
        self.main_goal: bool = False
        self.e_look_around: bool = False
        self.goal_list: list[int] = []

        # Transient emotional event accumulators per tick
        self.satisfaction: float = 0.0
        self.furcht: float = 0.0
        self.hilflosigkeit: float = 0.0

        self.visited_locations: dict[str, int] = {self.world.current_situation_name: 1}
        self.stats = PerformanceStats()

        # Visual/audio telemetry for the web dashboard
        self.memo_log: deque[dict[str, Any]] = deque(maxlen=250)
        self.history_motives: deque[dict[str, Any]] = deque(maxlen=60)
        self.history_emotions: deque[dict[str, Any]] = deque(maxlen=60)
        self.history_modulators: deque[dict[str, Any]] = deque(maxlen=60)
        self.last_saccades: list[tuple[int, int, int]] = []
        self.last_sounds: list[str] = []
        self.last_anim_frames: list[tuple[str, str]] = []
        self.last_action_desc: str = "Init"
        self.last_phase: str = "Orientierung"
        self.last_eeg_dots: list[dict[str, Any]] = []
        self.last_face_state: dict[str, Any] = self.face.snapshot()

        self.graph.new_prot(0)

    def _log(self, de: str, en: str, level: str = "info") -> None:
        self.memo_log.append(
            {
                "tick": self.cnr,
                "age": self.graph.age,
                "de": de,
                "en": en,
                "level": level,
            }
        )

    def _utter(self, code: str, prob_scale: float = 1.0) -> None:
        if self.prob_speak <= 0.0:
            return
        if self.graph.rand_f64() < (self.prob_speak * prob_scale):
            entry = self.assets.utterances.get(code)
            if entry:
                prefix, count = entry
                if count > 0:
                    idx = self.graph.rand_usize(count) + 1
                    wav_stem = f"{prefix}{idx}"
                    if self.assets.resolve_wave(wav_stem):
                        self.last_sounds.append(wav_stem)

    def _queue_sound(self, sound_name: str) -> None:
        if sound_name and sound_name != "-":
            if self.assets.resolve_wave(sound_name):
                self.last_sounds.append(sound_name.split(".", 1)[0])

    # -------------------------------------------------------------------------
    # Perception (`UPercept.Pas`)
    # -------------------------------------------------------------------------

    def _perceive_situation(self, comment: str) -> int | None:
        sit = self.world.current_situation
        _, contour, _ = self.bitmaps.render_situation_scene(sit)
        res = self.graph.percept(
            contour.tobytes(),
            160,
            160,
            (0, 0, 159, 159),
            False,
            self.record_saccades,
        )
        self.last_saccades = list(res["saccades"])
        self.loc_sit = tuple(res["loc_sit"])

        for o in res["objects"]:
            sid = o["schema_id"]
            if o["is_new"] or self.graph.get_neuron_label(sid).startswith("S"):
                px = o["x"] + o["gravity_x"]
                py = o["y"] + o["gravity_y"]
                part_name = self.world.find_part_in_rect(px, py)
                self.graph.set_neuron_label(sid, part_name)
                if o["is_new"]:
                    self._log(
                        f"Sensorisches Lernen: Neues Objekt '{part_name}' ({self.graph.get_neuron_name(sid)})",
                        f"Sensory learning: New object '{part_name}' ({self.graph.get_neuron_name(sid)})",
                    )

        sit_schema = res["schema_id"]
        if sit_schema is not None:
            self.graph.set_neuron_label(sit_schema, sit.name)
            if res["is_new_situation"]:
                self._log(
                    f"Neue Situation gelernt: {sit.name}",
                    f"Learned new situation schema: {sit.name}",
                )
        self.situation_schema = sit_schema
        return sit_schema

    def _perceive_zoomed_object(self, comment: str) -> int | None:
        obj_name = self.world.object_name
        if obj_name == "-":
            return None
        contour, _ = self.bitmaps.get_zoomed_object_contour(obj_name)
        res = self.graph.percept(
            contour.tobytes(),
            50,
            50,
            (0, 0, 49, 49),
            True,
            self.record_saccades,
        )
        self.last_saccades = list(res["saccades"])
        obj_schema = res["schema_id"]
        if obj_schema is not None:
            self.graph.set_neuron_label(obj_schema, obj_name)
        return obj_schema

    # -------------------------------------------------------------------------
    # Actions & Reinforcement Learning (`UAction.pas`)
    # -------------------------------------------------------------------------

    def _consum_effect(
        self,
        motive_name: str,
        extent_effect: float,
        obj_bitmap_name: str,
        actual_obj_schema: int | None,
        back_obj_schema: int | None,
    ) -> None:
        """`Consum` (`UAction.pas` L41-165) with Historical Cleanup #2 applied."""
        mot_idx = MOTIVE_INDEX.get(motive_name.lower(), 0)
        if mot_idx == 0:
            return
        bed_id = self.graph.get_standard_ids()["bed_in"][mot_idx]
        target_for_goal = back_obj_schema if back_obj_schema is not None else actual_obj_schema
        target_for_avers = actual_obj_schema if actual_obj_schema is not None else back_obj_schema

        if extent_effect < 0.0:
            # Appetitive need satisfaction (`ExtentMotivEffect < 0`)
            if target_for_goal is not None:
                if not self.graph.connected(bed_id, target_for_goal, "toGoal"):
                    self.graph.connect(bed_id, target_for_goal, "toGoal", 1.0, (0, 0, 0, 0))
                    self.stats.n_goals_learned += 1
                    lbl = self.graph.get_neuron_label(target_for_goal)
                    self._log(
                        f"Ziellernen (+Attraktor): '{lbl}' für {MOTIVES[mot_idx]}",
                        f"Goal learned (+Attractor): '{lbl}' for {MOTIVES[mot_idx]}",
                        "success",
                    )
                else:
                    _, _, gv = self.graph.get_memory_params()
                    self.graph.reinforce(bed_id, target_for_goal, "toGoal", gv)

            # Historical Cleanup #2: proportional satisfaction `min(deficit, abs(effect))`
            # instead of debug literal `1{s}` / `1{r}` left in `UAction.pas` L82/L84.
            deficit = max(0.0, 1.0 - self.motivation.store[mot_idx])
            eff_mag = abs(extent_effect)
            extent_of_sat = min(deficit, eff_mag) if mot_idx != 3 else min(1.0, eff_mag)

            self._utter("MotBp")
            if self.situation_schema is not None:
                self.graph.reinforce_retro(self.situation_schema, 1.0)
            if kzg0 := self.graph.kzg_current(0):
                self.graph.reinforce_retro(kzg0, 1.0)

            self.motivation.consumption(6, -3.0 * max(0.15, extent_of_sat), self.graph)
            self.motivation.consumption(5, -1.0 * max(0.15, extent_of_sat), self.graph)

            if mot_idx == 3:  # Nukleo counter (`UAction.pas` L95-115)
                low_nm = obj_bitmap_name.lower()
                if low_nm == "bergsprengungnuc3a":
                    ii = 5
                elif low_nm in ("due2-", "hoehle"):
                    ii = 2
                else:
                    ii = 1
                self.motivation.n_nukleo += ii
                self.motivation.consumption(3, -float(ii), self.graph)
                self.satisfaction = 1.0
                self._log(
                    f"Nukleotid gewonnen! (+{ii}, Gesamt={self.motivation.n_nukleo})",
                    f"Collected Nucleotide! (+{ii}, Total={self.motivation.n_nukleo})",
                    "success",
                )
            else:
                self.motivation.consumption(mot_idx, extent_effect, self.graph)
                self.satisfaction = max(self.satisfaction, max(0.4, extent_of_sat))
                self._log(
                    f"Bedürfnisbefriedigung: {MOTIVES[mot_idx]} ({extent_effect:+.2f})",
                    f"Need satisfied: {MOTIVES[mot_idx]} ({extent_effect:+.2f})",
                    "success",
                )

        elif extent_effect > 0.0:
            # Pain / aversive need increase (`ExtentMotivEffect > 0`)
            eff = extent_effect / 10.0 if mot_idx == 4 else extent_effect
            if target_for_avers is not None:
                if not self.graph.connected(bed_id, target_for_avers, "toAvers"):
                    self.graph.connect(bed_id, target_for_avers, "toAvers", 1.0, (0, 0, 0, 0))
                    self.stats.n_aversions_learned += 1
                    lbl = self.graph.get_neuron_label(target_for_avers)
                    self._log(
                        f"Aversionslernen (-Aversor): '{lbl}' erzeugt {MOTIVES[mot_idx]}",
                        f"Aversion learned (-Aversor): '{lbl}' causes {MOTIVES[mot_idx]}",
                        "warn",
                    )
                else:
                    _, _, gv = self.graph.get_memory_params()
                    self.graph.reinforce(bed_id, target_for_avers, "toAvers", gv)

            if kzg0 := self.graph.kzg_current(0):
                self.graph.reinforce_retro(kzg0, 0.5)

            self.motivation.consumption(mot_idx, eff, self.graph)
            room = max(0.0, 1.0 - self.motivation.store[mot_idx])
            harm_extent = min(room, eff)
            self.motivation.consumption(6, 1.5 * harm_extent, self.graph)
            self.motivation.consumption(5, 1.0 * harm_extent, self.graph)
            self._log(
                f"Schaden / Bedarfserhöhung: {MOTIVES[mot_idx]} (+{eff:.2f})",
                f"Damage / need increase: {MOTIVES[mot_idx]} (+{eff:.2f})",
                "warn",
            )

    def aggress(self, objekt_schema: int, locus: tuple[int, int]) -> None:
        """`Aggress` (`UAction.pas` L167-214)."""
        self.loc_ob = locus
        gx, gy = self.graph.schema_gravity(objekt_schema)
        per_loc = (locus[0] + gx, locus[1] + gy)
        self.focus_point = per_loc

        ev = self.world.aggression(per_loc[0], per_loc[1])
        self.stats.n_agg += 1

        perceived = self._perceive_zoomed_object(f"Aggression {per_loc[0]} {per_loc[1]}")
        self.graph.age += 120

        # Preserve identity across overview->zoom transition (`UAction.pas` L196-202)
        if objekt_schema is not None and perceived != objekt_schema:
            self.objekt_schema = objekt_schema
            if ev.object_name != "-":
                self.graph.set_neuron_label(objekt_schema, ev.object_name)
        else:
            self.objekt_schema = perceived

        agg_id = self.graph.get_standard_ids()["aggressio"]
        self.graph.lift_inc(50.0, agg_id)
        spat = (locus[0], locus[1], int(self.graph.age), int(self.graph.age))
        self.graph.protocoll(0, agg_id, "P", None, spat)
        if self.objekt_schema is not None:
            self.graph.protocoll(0, self.objekt_schema, "P", None, spat)
        self.last_action_desc = f"Aggression -> {self.world.object_name}"

    def regress(self) -> None:
        """`Regress` (`UAction.pas` L219-249)."""
        if self.objekt_schema is None and not self.world.is_near:
            return
        self.world.regression()
        self.objekt_schema = None
        self.focus_point = None
        self._perceive_situation("Regression")
        self.graph.age += 120

        reg_id = self.graph.get_standard_ids()["regressio"]
        self.graph.lift_inc(50.0, reg_id)
        spat = (self.loc_sit[0], self.loc_sit[1], 0, int(self.graph.age))
        self.graph.protocoll(0, reg_id, "P", None, spat)
        if self.situation_schema is not None:
            self.graph.protocoll(0, self.situation_schema, "P", None, spat)
        self.new_oriented = True
        self.last_action_desc = "Regression"

    def singular_locomot(self, loco_neuron_id: int) -> bool:
        """`SingularLocoMot` (`UAction.pas` L266-358)."""
        loco_name = self.graph.get_neuron_name(loco_neuron_id) or "lN"
        spat = (self.loc_sit[0], self.loc_sit[1], int(self.graph.age), int(self.graph.age))

        if self.objekt_schema is not None or self.world.is_near:
            self.regress()

        old_sit_name = self.world.current_situation_name
        old_sit_schema = self.situation_schema
        direction = loco_name[1:] if loco_name.startswith("l") else loco_name

        ev = self.world.move_direction(direction)
        for s in ev.sounds:
            self._queue_sound(s)

        self.graph.protocoll(0, loco_neuron_id, "P", None, spat)
        self.graph.lift_inc(50.0, loco_neuron_id)

        new_sit_schema = self._perceive_situation("Locomotion")
        self.graph.age += 120

        changed = self.world.current_situation_name != old_sit_name
        if changed:
            for mname, delta in ev.motive_deltas:
                self._consum_effect(mname, delta, self.world.current_situation_name, new_sit_schema, old_sit_schema)
            self.motivation.komp_best_consumption(23, 0.9, 0.0, self.graph)
            self.stats.n_suc_loc += 1
            cur_name = self.world.current_situation_name
            if cur_name not in self.visited_locations:
                self.visited_locations[cur_name] = 1
                self.stats.n_loc += 1
            else:
                self.visited_locations[cur_name] += 1
            self._log(
                f"Lokomotion {direction}: {old_sit_name} -> {cur_name}",
                f"Locomotion {direction}: {old_sit_name} -> {cur_name}",
            )
        else:
            self.motivation.komp_best_consumption(24, 0.9, 0.0, self.graph)
            self.stats.n_usu_loc += 1
            if self.prob_speak > 0.0:
                self._queue_sound("noway2")

        if new_sit_schema is not None:
            self.graph.protocoll(0, new_sit_schema, "P", None, spat)
        self.new_oriented = True
        self.last_action_desc = f"Lokomotion {direction} ({'OK' if changed else 'Blockiert'})"
        return changed

    def singular_manipul(
        self,
        objekt_schema: int,
        locus: tuple[int, int],
        mani_neuron_id: int,
    ) -> bool:
        """`SingularManipul` (`UAction.pas` L361-429)."""
        if self.objekt_schema is None or not self.world.is_near:
            self.aggress(objekt_schema, locus)

        mani_name = self.graph.get_neuron_name(mani_neuron_id) or "Nehmen"
        spat = (self.loc_sit[0], self.loc_sit[1], 0, int(self.graph.age))
        self.graph.lift_inc(50.0, mani_neuron_id)

        old_obj_bitmap = self.world.object_name
        ev = self.world.manipulate(mani_name, int(self.graph.age))
        self.last_anim_frames = list(ev.anim_frames)
        for s in ev.sounds:
            self._queue_sound(s)

        self.graph.protocoll(0, mani_neuron_id, "P", None, spat)
        # Metabolic cost of physical action (`UAction.pas` L392-393)
        self.motivation.consumption(1, 0.008, self.graph)
        self.motivation.consumption(2, 0.008, self.graph)

        back_obj = self.objekt_schema
        new_obj = self._perceive_zoomed_object("Manipulation")
        self.graph.age += 120
        self.objekt_schema = new_obj

        changed = ev.success and (new_obj != back_obj or ev.object_name != old_obj_bitmap)
        if changed:
            # If two distinct bitmap names happen to share contour or vice versa, ensure distinct schema label
            if new_obj == back_obj and ev.object_name.lower() != old_obj_bitmap.lower():
                # Create a dedicated sensory tag so state transition is distinguishable in protocol
                new_obj = self.graph.protocoll(2, back_obj, "S", None, (0, 0, 0, 0))
                self.graph.set_neuron_label(new_obj, ev.object_name)
                self.objekt_schema = new_obj

            self.motivation.komp_best_consumption(23, 1.0, 0.0, self.graph)
            self.stats.n_suc_man += 1
            self._log(
                f"Manipulation '{mani_name}' auf '{old_obj_bitmap}' -> '{ev.object_name}'",
                f"Manipulation '{mani_name}' on '{old_obj_bitmap}' -> '{ev.object_name}'",
            )
            for mname, delta in ev.motive_deltas:
                self._consum_effect(mname, delta, ev.object_name, self.objekt_schema, back_obj)
        else:
            self.motivation.komp_best_consumption(24, 1.0, 0.0, self.graph)
            self.stats.n_usu_man += 1
            self.objekt_schema = back_obj

        if self.objekt_schema is not None:
            self.graph.protocoll(0, self.objekt_schema, "P", None, spat)
        self.new_oriented = True
        self.last_action_desc = f"{mani_name}({old_obj_bitmap})"
        return changed

    # -------------------------------------------------------------------------
    # Cognitive Action Regulation (`UPSIMain.Pas`)
    # -------------------------------------------------------------------------

    def _seek_motive_for_goal(self, obj_schema: int | None) -> int:
        if obj_schema is None:
            return 0
        tgs = self.graph.list_targets(obj_schema, "toSatis")
        if not tgs:
            return 0
        bed_name = self.graph.get_neuron_name(tgs[0][0]) or ""
        return MOTIVE_INDEX.get(bed_name.rstrip("0123456789").lower(), 0)

    def _consum_fin(self, ort: tuple[int, int], obj_schema: int, motiv_idx: int) -> bool:
        """`ConSumFin` (`UPSIMain.Pas` L39-136) with Historical Cleanup #3 (multi-step subgoal chaining)."""
        goal_obj = obj_schema
        goal_motiv = self._seek_motive_for_goal(goal_obj)
        visited: set[int] = set()

        # Historical Cleanup #3: resolve multi-step intermediate subgoal chains (`ADD 1.3.02`)
        depth = 0
        while goal_motiv == 0 and depth < 5 and goal_obj not in visited:
            visited.add(goal_obj)
            depth += 1
            ops, _ = self.graph.rem_spec_succ_op(goal_obj, False)
            if not ops:
                return False
            advanced = False
            for op_id in ops:
                if self.singular_manipul(goal_obj, ort, op_id) and self.objekt_schema is not None:
                    goal_obj = self.objekt_schema
                    goal_motiv = self._seek_motive_for_goal(goal_obj)
                    advanced = True
                    break
            if not advanced:
                return False

        if goal_motiv == 0:
            goal_motiv = motiv_idx if motiv_idx > 0 else self.motivation.actual_motiv

        before = list(self.motivation.activity)
        consum_ops, _ = self.graph.liste_consum_aktionen(goal_obj, goal_motiv, False)
        if not consum_ops:
            self.new_oriented = True
            return False

        for op_id in consum_ops:
            if self.singular_manipul(goal_obj, ort, op_id):
                for mi in range(1, 8):
                    if self.motivation.activity[mi] < before[mi]:
                        return True
        return False

    def _goal_gen(self) -> list[int]:
        """`GoalGen` + `InterMedGoals` (`UPSIMain.Pas` L1453-1591)."""
        self.goal_list = []
        self.main_goal = False
        act_m = self.motivation.actual_motiv
        akt_strength = self.motivation.activity[act_m] if act_m > 0 else 0.0
        bed_ids = self.graph.get_standard_ids()["bed_in"]
        mani_set = set(self.graph.get_standard_ids()["mani_actors"])
        res_sel = self.motivation.modulat["SelectThreshold"]

        def add_intermed_goals(end_goal: int) -> None:
            for sur_p, _, _ in self.graph.list_targets(end_goal, "sur"):
                ret_m = self.graph.first_target(sur_p, "ret")
                if ret_m is None or self.graph.junction(sur_p, ret_m, "ret") is None:
                    continue
                act_s = self.graph.first_target(ret_m, "sub")
                if act_s is None or act_s not in mani_set:
                    continue
                ante_p = self.graph.first_target(ret_m, "ret")
                if ante_p is None or self.graph.junction(ret_m, ante_p, "ret") is None:
                    continue
                ante_sub = self.graph.first_target(ante_p, "sub")
                if ante_sub is not None and ante_sub not in self.goal_list:
                    self.goal_list.append(ante_sub)

        # Pass 1: ActualMotiv; Pass 2: Background motives
        passes = ([act_m] if act_m > 0 else []) + [m for m in range(1, 8) if m != act_m]
        for moti in passes:
            if self.motivation.activity[moti] <= 0.0:
                continue
            bed_id = bed_ids[moti]
            self.graph.lift_inc(1.0, bed_id)
            for goal_nid, weight, _ in self.graph.list_targets(bed_id, "toGoal"):
                if goal_nid in self.goal_list:
                    continue
                if self.graph.junction(bed_id, goal_nid, "toGoal") is None:
                    continue
                self.graph.lift_inc(1.0, goal_nid)
                if moti == act_m:
                    prob = 1.0
                    self.main_goal = True
                else:
                    r = self.motivation.activity[moti] * weight * self.motivation.motiv_gewicht[moti]
                    s = r - akt_strength * res_sel
                    prob = r - s
                if self.graph.rand_f64() < prob:
                    self.goal_list.append(goal_nid)
                    add_intermed_goals(goal_nid)

        sb = self.motivation.s_beduerfnisse()
        if not self.goal_list:
            self.motivation.komp_best_consumption(1, sb, sb, self.graph)
        else:
            self.motivation.komp_best_consumption(2, sb, sb, self.graph)
        return self.goal_list

    def _invert_loco(self, loco_nid: int) -> int:
        inv_map = {
            "lN": "lS", "lS": "lN", "lO": "lW", "lW": "lO",
            "lNO": "lSW", "lSW": "lNO", "lNW": "lSO", "lSO": "lNW",
        }
        nm = self.graph.get_neuron_name(loco_nid) or "lN"
        inv_nm = inv_map.get(nm, nm)
        return self.graph.find_by_name(inv_nm) or loco_nid

    def _activate_auto(
        self,
        direction: str,
        start_prot: int,
        goal_prot: int,
        motiv_idx: int,
    ) -> str:
        """`ActivateAuto` (`UPSIMain.Pas` L766-1032). Returns `'true' | 'partial' | 'false'`."""
        if self.situation_schema is None:
            return "false"

        std = self.graph.get_standard_ids()
        loco_set = set(std["loco_actors"])
        app_set = set(std["approach_actors"])
        agg_id = std["aggressio"]

        sp = start_prot
        gp = goal_prot
        sp_sub = self.graph.first_target(sp, "sub")

        if sp_sub is not None and sp_sub != self.situation_schema:
            if self.objekt_schema is None:
                locus = self.graph.look_for_in(sp_sub, self.situation_schema, self.loc_sit)
                if locus[0] >= 0:
                    self.aggress(sp_sub, locus)
                else:
                    return "false"
            elif self.objekt_schema != sp_sub:
                self.regress()
                locus = self.graph.look_for_in(sp_sub, self.situation_schema, self.loc_sit)
                if locus[0] >= 0:
                    self.aggress(sp_sub, locus)
                else:
                    return "false"

        goal_schema = self.graph.first_target(gp, "sub")
        if goal_schema is None:
            return "false"

        result_state = "false"
        guard = 0
        while guard < 32:
            guard += 1
            if sp == gp:
                if self.objekt_schema is not None:
                    if self._consum_fin(self.loc_ob, self.objekt_schema, motiv_idx):
                        return "true"
                return result_state

            mp = self.graph.first_target(sp, direction)
            if mp is None:
                break
            aktion = self.graph.first_target(mp, "sub")
            exp_p = self.graph.first_target(mp, direction)
            exp_eff = self.graph.first_target(exp_p, "sub") if exp_p is not None else None
            if aktion is None or exp_p is None or exp_eff is None:
                break

            if aktion in loco_set:
                exec_act = self._invert_loco(aktion) if direction == "ret" else aktion
                if self.singular_locomot(exec_act):
                    result_state = "partial"
                effect = self.situation_schema
            elif aktion in app_set:
                if aktion == agg_id:
                    if self.objekt_schema is not None:
                        self.regress()
                    if self.situation_schema is None:
                        break
                    pos = self.graph.look_for_in(exp_eff, self.situation_schema, self.loc_sit)
                    if pos[0] >= 0:
                        self.aggress(exp_eff, pos)
                        result_state = "partial"
                        effect = self.objekt_schema
                    else:
                        break
                else:
                    if self.objekt_schema is not None:
                        self.regress()
                        result_state = "partial"
                    effect = self.situation_schema
            else:
                if self.objekt_schema is None and sp_sub is not None and self.situation_schema is not None:
                    pos = self.graph.look_for_in(sp_sub, self.situation_schema, self.loc_sit)
                    if pos[0] >= 0:
                        self.aggress(sp_sub, pos)
                    else:
                        break
                if direction == "por" and self.objekt_schema is not None:
                    if self.singular_manipul(self.objekt_schema, self.loc_ob, aktion):
                        result_state = "partial"
                effect = self.objekt_schema

            # Reafference check (`Reafferenzsynthese` L964-980)
            if effect is None:
                break
            eff_lbl = self.graph.get_neuron_label(effect)
            exp_lbl = self.graph.get_neuron_label(exp_eff)
            if effect != exp_eff and eff_lbl != exp_lbl:
                break

            if effect == goal_schema or eff_lbl == self.graph.get_neuron_label(goal_schema):
                if self.objekt_schema is None and self.situation_schema is not None:
                    for gid in self.goal_list:
                        pos = self.graph.look_for_in(gid, self.situation_schema, self.loc_sit)
                        if pos[0] >= 0:
                            self.aggress(gid, pos)
                            break
                if self.objekt_schema is not None:
                    if self._consum_fin(self.loc_ob, self.objekt_schema, motiv_idx):
                        self.stats.n_autos_succeeded += 1
                        return "true"
                return "true"

            sp = exp_p
            sp_sub = self.graph.first_target(sp, "sub")

        return result_state

    def _look_around(self) -> str:
        """`LookAround` (`UPSIMain.Pas` L2436-2546)."""
        if self.situation_schema is None:
            return "false"
        self.last_phase = "LookAround"
        sit_items = self.graph.gen_sit_list(self.situation_schema, self.loc_sit)
        res_lev = self.motivation.modulat["ResolutionLevel"]

        # Shuffle copy via seeded graph RNG
        pool = list(sit_items)
        while pool:
            idx = self.graph.rand_usize(len(pool))
            obj_id, _, ox, oy = pool.pop(idx)
            if self.graph.rand_f64() < res_lev and obj_id in self.goal_list:
                mot = self._seek_motive_for_goal(obj_id)
                if self._consum_fin((ox, oy), obj_id, mot):
                    return "true"
            if self.graph.rand_f64() > res_lev:
                break

        # Second pass: forward associations from visible objects
        pool = list(sit_items)
        while pool:
            idx = self.graph.rand_usize(len(pool))
            obj_id, _, ox, oy = pool.pop(idx)
            if self.graph.rand_f64() < res_lev:
                assoc = self.graph.association(
                    obj_id,
                    self.situation_schema,
                    "por",
                    self.goal_list,
                    5.0 * res_lev,
                    self.loc_sit,
                )
                if assoc["triggered_fear"]:
                    self.furcht = self.motivation.activity[6] * self.motivation.activity[5] * 2.0
                for sp, gp in assoc["pairs"]:
                    out = self._activate_auto("por", sp, gp, self.motivation.actual_motiv)
                    if out != "false":
                        return out
            if self.graph.rand_f64() > res_lev:
                break
        return "false"

    def _automatismus(self, aspect: int) -> str:
        """`Automatismus` (`UPSIMain.Pas` L1623-1755)."""
        if self.situation_schema is None:
            return "false"
        self.last_phase = "Automatismus"
        if self.situation_schema in self.goal_list:
            mot = self._seek_motive_for_goal(aspect)
            if self._consum_fin(self.loc_ob, self.situation_schema, mot):
                return "true"

        res_lev = self.motivation.modulat["ResolutionLevel"]
        self._utter("AssB", 0.5)
        fwd = self.graph.association(
             self.situation_schema,
            self.situation_schema,
            "por",
            self.goal_list,
            10.0 * res_lev,
            self.loc_sit,
        )
        bwd = self.graph.association(
            self.situation_schema,
            self.situation_schema,
            "ret",
            self.goal_list,
            10.0 * res_lev,
            self.loc_sit,
        )
        if fwd["triggered_fear"] or bwd["triggered_fear"]:
            self.furcht = self.motivation.activity[6] * self.motivation.activity[5] * 2.0

        if fwd["pairs"]:
            self._utter("AssEp", 0.5)
            sp, gp = fwd["pairs"][0]
            nu, ge, au = self.motivation.s_chain_metrics(self.graph, sp, gp, "por")
            self.motivation.komp_best_consumption(3, nu * ge / au, nu * ge, self.graph)
            out = self._activate_auto("por", sp, gp, self.motivation.actual_motiv)
            if out == "true":
                self.motivation.komp_best_consumption(5, nu, 0.0, self.graph)
            else:
                self.motivation.komp_best_consumption(6, nu * ge / au, nu * ge, self.graph)
            return out

        if bwd["pairs"]:
            self._utter("AssEp", 0.5)
            sp, gp = bwd["pairs"][0]
            nu, ge, au = self.motivation.s_chain_metrics(self.graph, sp, gp, "ret")
            out = self._activate_auto("ret", sp, gp, self.motivation.actual_motiv)
            if out == "true":
                self.motivation.komp_best_consumption(5, nu, 0.0, self.graph)
            else:
                self.motivation.komp_best_consumption(6, nu * ge / au, nu * ge, self.graph)
            return out

        self._utter("AssEm", 0.4)
        sb = self.motivation.s_beduerfnisse()
        self.motivation.komp_best_consumption(7, sb, sb, self.graph)
        return "false"

    def _planen_und_tun(self) -> str:
        """`PlanenUndTun` + `ActiPlan` (`UPSIMain.Pas` L1243-1335, L1758-1889)."""
        if self.situation_schema is None:
            return "false"
        self.last_phase = "Planen"
        max_depth = round(20.0 * self.motivation.modulat["ResolutionLevel"])
        self._utter("PlaB", 0.5)

        start_sit = self.situation_schema
        plan_res = self.graph.planen(start_sit, max_depth, self.goal_list, self.loc_sit)
        if plan_res["triggered_fear"]:
            self.furcht = self.motivation.activity[6] * self.motivation.activity[5] * 2.0
        for _ in range(min(3, plan_res["dead_ends"])):
            self.motivation.komp_best_consumption(28, self.motivation.s_beduerfnisse(), 0.0, self.graph)

        steps: list[int] = list(plan_res["steps"])
        if not steps:
            self._utter("PlaEm", 0.4)
            sb = self.motivation.s_beduerfnisse()
            self.motivation.komp_best_consumption(12, sb, sb, self.graph)
            return "false"

        self.stats.n_plans_made += 1
        self._utter("PlaEp", 0.6)
        nu, ge, au = self.motivation.s_plan_metrics(self.graph, steps)
        self.motivation.komp_best_consumption(8, nu * ge / au, nu * ge, self.graph)
        self._log(
            f"Plan konstruiert ({len(steps)} Schritte)",
            f"Plan constructed ({len(steps)} steps)",
            "info",
        )

        std = self.graph.get_standard_ids()
        loco_set = set(std["loco_actors"])
        app_set = set(std["approach_actors"])
        agg_id = std["aggressio"]

        ok = True
        for step_prot in steps:
            aktor_prot = self.graph.first_target(step_prot, "por")
            if aktor_prot is None:
                ok = False
                break
            aktor = self.graph.first_target(aktor_prot, "sub")
            exp_prot = self.graph.first_target(aktor_prot, "por")
            exp_res = self.graph.first_target(exp_prot, "sub") if exp_prot is not None else None
            if aktor is None or exp_res is None:
                ok = False
                break

            if aktor in loco_set:
                self.singular_locomot(aktor)
            elif aktor in app_set:
                if aktor == agg_id and self.situation_schema is not None:
                    pos = self.graph.look_for_in(exp_res, self.situation_schema, self.loc_sit)
                    if pos[0] >= 0:
                        self.aggress(exp_res, pos)
                    else:
                        ok = False
                        break
                else:
                    self.regress()
            else:
                if self.objekt_schema is not None:
                    self.singular_manipul(self.objekt_schema, self.loc_ob, aktor)
                else:
                    ok = False
                    break

            cur_eff = self.objekt_schema if self.objekt_schema is not None else self.situation_schema
            if cur_eff is None:
                ok = False
                break
            if cur_eff != exp_res and self.graph.get_neuron_label(cur_eff) != self.graph.get_neuron_label(exp_res):
                ok = False
                break

        if ok:
            if self.objekt_schema is None and self.situation_schema is not None:
                for gid in self.goal_list:
                    pos = self.graph.look_for_in(gid, self.situation_schema, self.loc_sit)
                    if pos[0] >= 0:
                        self.aggress(gid, pos)
                        break
            if self.objekt_schema is not None:
                mot = self._seek_motive_for_goal(self.objekt_schema)
                self._consum_fin(self.loc_ob, self.objekt_schema, mot)
            self.stats.n_plans_succeeded += 1
            self.motivation.komp_best_consumption(10, self.motivation.s_beduerfnisse(), 0.0, self.graph)
            return "true"

        self.motivation.komp_best_consumption(11, nu * ge / au, nu * ge, self.graph)
        return "false"

    def _what_could_be_done(self, quick_move: bool = False) -> None:
        """`WhatCouldBeDone` (`UPSIMain.Pas` L1892-2433) with Historical Cleanup #4."""
        if self.situation_schema is None:
            return
        self.last_phase = "Exploration"
        self._utter("WacB", 0.4)

        res_lev = self.motivation.modulat["ResolutionLevel"]
        eliminated: set[int] = set()
        progress = False
        weiter = self.objekt_schema is not None

        if weiter or not quick_move:
            guard = 0
            while guard < 12 and not progress:
                guard += 1
                sit_sub: int | None = None
                ort = self.loc_ob

                if weiter and self.objekt_schema is not None:
                    sit_sub = self.objekt_schema
                else:
                    max_u = 0.0
                    sit_items = self.graph.gen_sit_list(self.situation_schema, self.loc_sit)
                    for sub_id, _, ox, oy in sit_items:
                        if sub_id in eliminated or self.graph.already_visited_in_current_sit(sub_id):
                            continue
                        u = self.graph.manip_uncertainty(sub_id)
                        if u >= max_u and u > (1.0 - res_lev):
                            spec_ops, _ = self.graph.rem_spec_succ_op(sub_id, True)
                            not_yet = self.graph.rem_not_yet_applied_to(True, sub_id)
                            s_prob = (0.05 * res_lev) if (spec_ops or not not_yet) else res_lev
                            if self.graph.rand_f64() < s_prob:
                                max_u = u
                                sit_sub = sub_id
                                ort = (ox, oy)
                            else:
                                eliminated.add(sub_id)
                        elif u == 0.0:
                            eliminated.add(sub_id)

                if sit_sub is None:
                    break

                # Check if `sit_sub` leads to a goal via forward association
                if self.goal_list and not self.e_look_around:
                    assoc = self.graph.association(
                        sit_sub,
                        self.situation_schema,
                        "por",
                        self.goal_list,
                        5.0 * res_lev,
                        self.loc_sit,
                    )
                    if assoc["pairs"]:
                        sp, gp = assoc["pairs"][0]
                        if self._activate_auto("por", sp, gp, self.motivation.actual_motiv) != "false":
                            progress = True
                            break
                    else:
                        self.hilflosigkeit = max(self.hilflosigkeit, self.motivation.activity[6])

                # Operator exploration (`Vorwissen` + `RemSpecSuccOp` + `RemNotYetAppliedTo`)
                obj_label = self.graph.get_neuron_label(sit_sub)
                vorwissen_names = self.world.get_vorwissen(obj_label)
                applicable_ids = [
                    nid
                    for nm in vorwissen_names
                    if (nid := self.graph.find_by_name(nm)) is not None
                ]

                neugierig = (
                    self.graph.manip_uncertainty(sit_sub) > 0.0
                    and self.motivation.activity[6] < 0.85
                )
                if neugierig:
                    if not weiter and self.objekt_schema is not None and self.objekt_schema != sit_sub:
                        self.regress()

                    l_succ, _ = self.graph.rem_spec_succ_op(sit_sub, True)
                    try_these: list[int] = []
                    try_all = True

                    if not l_succ:
                        gen_ops, _ = self.graph.rem_gen_succ_op(True)
                        try_these = [op for op in applicable_ids if op in gen_ops]
                        if not try_these:
                            if applicable_ids:
                                try_these = list(applicable_ids)
                            else:
                                ny = self.graph.rem_not_yet_applied_to(True, sit_sub)
                                k = max(1, round(len(ny) * 0.2 * max(0.2, res_lev))) if ny else 0
                                while ny and len(try_these) < k:
                                    pick = ny.pop(self.graph.rand_usize(len(ny)))
                                    if pick not in try_these:
                                        try_these.append(pick)
                    else:
                        if self.graph.rand_f64() < (self.motivation.activity[6] * 3.0 + 0.2):
                            if self.graph.rand_f64() > (self.motivation.activity[6] / 10.0):
                                try_these = list(l_succ)
                                # Historical Cleanup #4: single linear `ResolutionLevel` scaling
                                gen_ops, _ = self.graph.rem_gen_succ_op(True)
                                k = round(len(gen_ops) * res_lev)
                                while gen_ops and k > 0:
                                    k -= 1
                                    pick = gen_ops.pop(self.graph.rand_usize(len(gen_ops)))
                                    if pick not in try_these:
                                        try_these.append(pick)
                            else:
                                gen_ops, _ = self.graph.rem_gen_succ_op(True)
                                try_these = list(gen_ops)
                                ny = self.graph.rem_not_yet_applied_to(True, sit_sub)
                                k = round(len(ny) * 0.3 * res_lev)
                                while ny and k > 0:
                                    k -= 1
                                    pick = ny.pop(self.graph.rand_usize(len(ny)))
                                    if pick not in try_these:
                                        try_these.append(pick)
                                try_all = False

                    if try_these:
                        if self.objekt_schema is None:
                            self._utter("WacA", 0.4)
                            self.aggress(sit_sub, ort)

                        while try_these and not progress:
                            act_id = try_these.pop(self.graph.rand_usize(len(try_these)))
                            self.stats.n_tri_err += 1
                            if self.singular_manipul(sit_sub, self.loc_ob, act_id):
                                progress = True
                            if not try_all and self.graph.rand_f64() > res_lev:
                                break
                    else:
                        eliminated.add(sit_sub)
                    weiter = False
                else:
                    if self.objekt_schema is not None:
                        self.regress()
                    eliminated.add(sit_sub)
                    weiter = False

        # Locomotion trial-and-error if object exploration made no progress (`UPSIMain.Pas` L2387-2426)
        if not progress and self.situation_schema is not None:
            if self.objekt_schema is not None:
                self.regress()
            candidates = self.graph.rem_not_yet_applied_to(False, self.situation_schema)
            if not candidates:
                candidates = list(self.graph.get_standard_ids()["loco_actors"])

            old_dir_name = self.graph.remember_dir(self.situation_schema)
            old_ang = self.graph.dir_angle(old_dir_name)

            def ang_diff(nid: int) -> float:
                nm = self.graph.get_neuron_name(nid) or "lN"
                a = self.graph.dir_angle(nm)
                d = abs(a - old_ang) % (2.0 * math.pi)
                return (2.0 * math.pi - d) if d > math.pi else d

            candidates.sort(key=ang_diff)
            for loco_id in candidates:
                if self.singular_locomot(loco_id):
                    progress = True
                    break

            if not progress:
                self.hilflosigkeit = math.sqrt(max(0.0, self.motivation.activity[6]))

    # -------------------------------------------------------------------------
    # Main Simulation Step (`UFPsi.Simulation`)
    # -------------------------------------------------------------------------

    def step(self) -> dict[str, Any]:
        """Execute one full cognitive-behavioral cycle (`TFPsi.Simulation` in `UFPsi.pas` L232-526)."""
        self.cnr += 1
        self.last_sounds = []
        self.last_anim_frames = []
        self.last_saccades = []
        self.satisfaction = 0.0
        self.furcht = 0.0
        self.hilflosigkeit = 0.0

        age_now = self.graph.age
        age_diff = max(0, age_now - self.lta)
        self.lta = age_now

        # Process timed environment updates (`Aktionen.Dat`)
        fired = self.world.tick_autonomous_transitions(int(age_now))
        for sname, _, new_obj in fired:
            if sname == self.world.current_situation_name and not self.world.is_near:
                self.new_oriented = False

        # Exitus check & emergency resupply (`UFPsi.pas` L356-375)
        if (
            self.motivation.store[1] < 0.001
            or self.motivation.store[2] < 0.001
            or self.motivation.store[4] < 0.001
        ):
            self.need_ext_vers += age_diff

        if self.need_ext_vers > self.limit:
            causes = [
                MOTIVES[i]
                for i in (1, 2, 4)
                if self.motivation.store[i] < 0.001
            ]
            self.stats.n_exitus += 1
            for i in (1, 2, 4):
                self.motivation.store[i] = 1.0
                self.motivation.activity[i] = 0.0
            self.need_ext_vers = 0
            self._log(
                f"### Exitus ({', '.join(causes)}) – Notversorgung aktiviert",
                f"### Exitus ({', '.join(causes)}) – Emergency resupply triggered",
                "error",
            )

        # Initial or post-change situation perception (`Neuorientierung`)
        if not self.new_oriented or self.situation_schema is None:
            self.last_phase = "Perzeption"
            sit_s = self._perceive_situation("Neuorientierung")
            if sit_s is not None:
                self.graph.protocoll(
                    0, sit_s, "P", None, (self.loc_sit[0], self.loc_sit[1], 0, int(self.graph.age))
                )

        self.new_oriented = False
        self.motivation.need_and_competence(self.graph)
        act_motiv, changed = self.motivation.run_motivation_step(self.graph)

        if changed and act_motiv > 0:
            if act_motiv == 1:
                self._utter("MotH", 0.6)
            elif act_motiv == 2:
                self._utter("MotD", 0.6)
            elif act_motiv == 3:
                self._utter("MotN", 0.6)

        self._goal_gen()

        erfolg = "false"
        if self.goal_list and self.objekt_schema is None:
            erfolg = self._look_around()
            self.e_look_around = True
        else:
            self.e_look_around = False

        aspect = self.objekt_schema if self.objekt_schema is not None else self.situation_schema

        # Rasmussen Action-Regulation Ladder (`UFPsi.pas` L426-463)
        if erfolg == "false" and act_motiv != 0 and aspect is not None:
            quick_move = False
            if (
                self.main_goal
                and act_motiv not in (5, 6)
                and self.graph.rand_f64() < self.motivation.epi_komp_cache[act_motiv]
            ):
                quick_move = self.graph.rand_f64() < (self.motivation.activity[act_motiv] - 0.2)

            if quick_move and self.objekt_schema is not None:
                self.regress()

            if self.goal_list and not quick_move:
                auto_out = self._automatismus(aspect)
                if auto_out == "false":
                    plan_out = self._planen_und_tun()
                    if plan_out == "false":
                        self._what_could_be_done(quick_move=False)
            else:
                self._what_could_be_done(quick_move=quick_move)
        elif act_motiv == 0:
            self.last_phase = "Ruhe"
            self.last_action_desc = "Ruhe (Kein aktives Motiv)"
            self.graph.lift_inc(5.0, None)

        # Update Face, Emotions, EEG, and Time-Series Histories
        self.last_face_state = self.face.update(
            schmerz=self.motivation.activity[4],
            unbestimmtheit=self.motivation.activity[5],
            inkompetenz=self.motivation.activity[6],
            affiliation=self.motivation.activity[7],
            aktivierung=self.motivation.modulat["Arousal"],
            furcht=self.furcht,
            hilflosigkeit=self.hilflosigkeit,
            satisfaction=self.satisfaction,
        )

        raw_eeg = self.graph.drain_eeg_events()
        self.last_eeg_dots = (
            self.eeg.map_spikes(raw_eeg, self.motivation.activity, int(self.graph.age))
            if self.eeg_enabled
            else []
        )

        motive_chart = self.motivation.chart_motive_values()
        self.history_motives.append({"tick": self.cnr, **motive_chart})
        self.history_emotions.append({"tick": self.cnr, **self.last_face_state["emotions"]})
        self.history_modulators.append(
            {
                "tick": self.cnr,
                **{k: round(v, 4) for k, v in self.motivation.modulat.items()},
                **{k: round(v, 4) for k, v in self.motivation.act_ten.items()},
            }
        )

        return self.snapshot()

    def fast_forward(self, ticks: int) -> dict[str, Any]:
        """Run `ticks` cycles rapidly with saccade/EEG recording paused until the final tick."""
        saved_sac = self.record_saccades
        saved_eeg = self.eeg_enabled
        saved_speak = self.prob_speak
        n = max(1, min(5000, ticks))
        try:
            if n > 1:
                self.record_saccades = False
                self.eeg_enabled = False
                self.graph.set_eeg_enabled(False)
                self.prob_speak = 0.0
                for _ in range(n - 1):
                    self.step()
        finally:
            self.record_saccades = saved_sac
            self.eeg_enabled = saved_eeg
            self.graph.set_eeg_enabled(saved_eeg)
            self.prob_speak = saved_speak
        return self.step()

    def update_live_parameter(self, key: str, value: float) -> None:
        """Live `FValChange` parameter editing (`UFValChange.pas`)."""
        vrate, pf, gv = self.graph.get_memory_params()
        if key == "vergessensrate":
            self.graph.set_memory_params(max(0.0, value), pf, gv)
        elif key == "protokoll_faktor":
            self.graph.set_memory_params(vrate, max(1.0, value), gv)
        elif key == "g_verstaerkung":
            self.graph.set_memory_params(vrate, pf, max(0.0, value))
        elif key == "arousal_g":
            self.motivation.modulat_g["Arousal"] = max(0.0, min(5.0, value))
        elif key == "res_lev_g":
            self.motivation.modulat_g["ResolutionLevel"] = max(0.0, min(2.0, value))
        elif key == "select_g":
            self.motivation.modulat_g["SelectThreshold"] = max(0.0, min(2.0, value))
        elif key.startswith("weight_"):
            m_idx = MOTIVE_INDEX.get(key.removeprefix("weight_").lower(), 0)
            if m_idx > 0:
                self.motivation.motiv_gewicht[m_idx] = max(0.0, min(5.0, value))
        elif key.startswith("inc_"):
            m_idx = MOTIVE_INDEX.get(key.removeprefix("inc_").lower(), 0)
            if m_idx > 0:
                self.motivation.inkrement[m_idx] = max(0.0, min(5.0, value))
        elif key.startswith("dec_"):
            m_idx = MOTIVE_INDEX.get(key.removeprefix("dec_").lower(), 0)
            if m_idx > 0:
                self.motivation.dekrement[m_idx] = max(0.0, min(5.0, value))
        elif key.startswith("bed_"):
            m_idx = MOTIVE_INDEX.get(key.removeprefix("bed_").lower(), 0)
            if m_idx > 0:
                act = max(0.0, min(1.0, value))
                self.motivation.activity[m_idx] = act
                self.motivation.store[m_idx] = max(0.0, 1.0 - act * act)

    # -------------------------------------------------------------------------
    # Serialization for Web Frontend & CSV Export
    # -------------------------------------------------------------------------

    def world_map_payload(self) -> dict[str, Any]:
        """Static map topology (`Umgebung.Dat` + `Situationen.Dat` graph) for the active Reality."""
        md = self.world.base_data.map_data
        stations = []
        edges = []
        seen_edges: set[tuple[str, str]] = set()

        for sname in self.world.base_data.situation_order:
            s = self.world.situations[sname]
            stations.append({"name": s.name, "x": s.map_x, "y": s.map_y})
            for loc in s.locomotions:
                if loc.target in self.world.situations:
                    t = self.world.situations[loc.target]
                    pair = tuple(sorted((s.name, t.name)))
                    if pair not in seen_edges:
                        seen_edges.add(pair)
                        edges.append(
                            {
                                "from": s.name,
                                "to": t.name,
                                "x1": s.map_x,
                                "y1": s.map_y,
                                "x2": t.map_x,
                                "y2": t.map_y,
                                "direction": loc.direction,
                            }
                        )

        return {
            "reality": self.world.name,
            "width": md.width,
            "height": md.height,
            "bg_color": rgb_to_hex(md.bg_rgb),
            "polygons": [
                {
                    "name": p.name,
                    "color": rgb_to_hex(p.color_rgb),
                    "points": p.points,
                }
                for p in md.polygons
            ],
            "stations": stations,
            "edges": edges,
        }

    def snapshot(self) -> dict[str, Any]:
        """Full real-time state snapshot for WebSocket broadcast."""
        sit = self.world.current_situation
        _, sit_contour, sit_png = self.bitmaps.render_situation_scene(sit)
        if self.world.is_near and self.world.object_name != "-":
            _, action_png = self.bitmaps.get_zoomed_object_contour(self.world.object_name)
        else:
            # Private contour view of current situation (black contours on white)
            import io
            import numpy as np
            from PIL import Image

            bw = np.where(sit_contour[:, :, None] > 0, 0, 255).repeat(3, axis=2).astype(np.uint8)
            buf = io.BytesIO()
            Image.fromarray(bw, mode="RGB").save(buf, format="PNG")
            action_png = buf.getvalue()

        act_m = self.motivation.actual_motiv
        vrate, pf, gv = self.graph.get_memory_params()
        reachable = [loc.target for loc in sit.locomotions]

        return {
            "tick": self.cnr,
            "age": self.graph.age,
            "reality": self.world.name,
            "personality": self.personality.name,
            "situation": {
                "name": sit.name,
                "map_x": sit.map_x,
                "map_y": sit.map_y,
                "is_near": self.world.is_near,
                "object_name": self.world.object_name,
                "orientation": self.world.orientation,
                "focus": list(self.focus_point) if self.focus_point else None,
                "reachable": reachable,
                "scene_img": png_to_data_url(sit_png),
                "action_img": png_to_data_url(action_png),
                "saccades": self.last_saccades if self.record_saccades else [],
                "anim_frames": self.last_anim_frames,
            },
            "cognitive": {
                "phase": self.last_phase,
                "last_action": self.last_action_desc,
                "actual_motive": MOTIVES[act_m],
                "actual_motive_color": MOTIVE_COLORS[MOTIVES[act_m]],
                "goals": [self.graph.get_neuron_label(g) for g in self.goal_list[:8]],
                "neuron_count": self.graph.neuron_count(),
                "kzg0_id": self.graph.kzg_current(0),
            },
            "motives": {
                "chart": self.motivation.chart_motive_values(),
                "deficit": {
                    MOTIVES[i]: round(self.motivation.activity[i], 4) for i in range(1, 8)
                },
                "store": {
                    MOTIVES[i]: round(self.motivation.store[i], 4) for i in range(1, 8)
                },
                "epi_komp": {
                    MOTIVES[i]: round(self.motivation.epi_komp_cache[i], 4) for i in range(1, 8)
                },
                "weights": {
                    MOTIVES[i]: round(self.motivation.motiv_gewicht[i], 5) for i in range(1, 8)
                },
                "increments": {
                    MOTIVES[i]: round(self.motivation.inkrement[i], 6) for i in range(1, 8)
                },
                "decrements": {
                    MOTIVES[i]: round(self.motivation.dekrement[i], 5) for i in range(1, 8)
                },
                "n_nukleo": self.motivation.n_nukleo,
                "n_exitus": self.stats.n_exitus,
            },
            "modulators": {k: round(v, 4) for k, v in self.motivation.modulat.items()},
            "modulator_g": {k: round(v, 4) for k, v in self.motivation.modulat_g.items()},
            "tendencies": {k: round(v, 4) for k, v in self.motivation.act_ten.items()},
            "memory_params": {
                "vergessensrate": vrate,
                "protokoll_faktor": pf,
                "g_verstaerkung": gv,
            },
            "face": self.last_face_state,
            "eeg_dots": self.last_eeg_dots,
            "sounds": self.last_sounds,
            "stats": {
                "n_suc_loc": self.stats.n_suc_loc,
                "n_usu_loc": self.stats.n_usu_loc,
                "n_loc": self.stats.n_loc,
                "n_agg": self.stats.n_agg,
                "n_suc_man": self.stats.n_suc_man,
                "n_usu_man": self.stats.n_usu_man,
                "n_tri_err": self.stats.n_tri_err,
                "n_plans_made": self.stats.n_plans_made,
                "n_plans_succeeded": self.stats.n_plans_succeeded,
                "n_autos_succeeded": self.stats.n_autos_succeeded,
                "n_goals_learned": self.stats.n_goals_learned,
                "n_aversions_learned": self.stats.n_aversions_learned,
            },
            "memo": list(self.memo_log)[-60:],
            "history": {
                "motives": list(self.history_motives),
                "emotions": list(self.history_emotions),
                "modulators": list(self.history_modulators),
            },
        }

    def export_csv(self, kind: str) -> str:
        """Export CSV logs matching `UFMotive.pas`, `UFEmotionen.pas`, and `UFModulationen.pas`."""
        rows_src = (
            list(self.history_motives)
            if kind == "motive"
            else list(self.history_emotions)
            if kind == "emotionen"
            else list(self.history_modulators)
        )
        if not rows_src:
            return "tick\n"
        cols = list(rows_src[0].keys())
        lines = [",".join(cols)]
        for r in rows_src:
            lines.append(",".join(str(r.get(c, "")) for c in cols))
        return "\n".join(lines) + "\n"
