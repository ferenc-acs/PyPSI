"""Stateful Reality world simulation (`UPsiServer.pas` + `UPsiClient.pas` port)."""

from __future__ import annotations

import copy
import random
from dataclasses import dataclass, field

from .bitmaps import BitmapLibrary
from .loader import (
    LocomotionEdge,
    ManipulationRule,
    PsiAssets,
    RealityData,
    SituationDef,
    SituationObject,
)


@dataclass
class PendingTransition:
    trigger_age: int
    situation_name: str
    obj_index: int
    obj_from: str
    obj_to: str


@dataclass
class WorldActionEvent:
    success: bool
    situation_name: str
    object_name: str  # "-" if far (overview), else focused object bitmap name
    motive_deltas: list[tuple[str, float]] = field(default_factory=list)
    sounds: list[str] = field(default_factory=list)
    anim_frames: list[tuple[str, str]] = field(default_factory=list)
    distance: float = 0.0
    accident_occurred: bool = False


class RealityWorld:
    """In-process simulation of Psi's environment (`Insel`, `InselIII`, `Kanal`)."""

    def __init__(
        self,
        assets: PsiAssets,
        bitmaps: BitmapLibrary,
        reality_name: str = "InselIII",
        seed: int = 2,
    ) -> None:
        self.assets = assets
        self.bitmaps = bitmaps
        self.base_data: RealityData = assets.load_reality(reality_name)
        self.rng = random.Random(seed)

        # Deep-copy mutable situation objects so world resets don't mutate cached definitions
        self.situations: dict[str, SituationDef] = copy.deepcopy(self.base_data.situations)
        self.name = self.base_data.name

        # Start in 'Haselwald' if present (matching `TPsi.Create` in `UPsiServer.pas` L719), else first situation
        if "Haselwald" in self.situations:
            self.current_situation_name = "Haselwald"
        else:
            self.current_situation_name = self.base_data.situation_order[0]

        self.prev_situation_name: str = self.current_situation_name
        self.psi_x: int = -1
        self.psi_y: int = -1
        self.focused_obj_index: int | None = None
        self.orientation: str = "right"  # 'left' | 'right' for PsiNachLinks/PsiNachRechts
        self.pending_transitions: list[PendingTransition] = []

        # Schedule initial autonomous world animations (e.g., geysers, waterfalls, mirages in `Aktionen.Dat`)
        self._schedule_initial_auto_transitions(current_age=0)

    def _schedule_initial_auto_transitions(self, current_age: int) -> None:
        for sit_name, sit in self.situations.items():
            for idx, obj in enumerate(sit.objects):
                tr = self.base_data.auto_transitions.get(obj.name.lower())
                if tr is not None:
                    d_age = max(50, round(tr.dt_msec * 1.44))
                    self.pending_transitions.append(
                        PendingTransition(
                            trigger_age=current_age + d_age,
                            situation_name=sit_name,
                            obj_index=idx,
                            obj_from=obj.name,
                            obj_to=tr.obj_to,
                        )
                    )

    @property
    def current_situation(self) -> SituationDef:
        return self.situations[self.current_situation_name]

    @property
    def is_near(self) -> bool:
        return self.focused_obj_index is not None and (self.psi_x != -1 or self.psi_y != -1)

    @property
    def object_name(self) -> str:
        if self.is_near and self.focused_obj_index is not None:
            objs = self.current_situation.objects
            if 0 <= self.focused_obj_index < len(objs):
                return objs[self.focused_obj_index].name
        return "-"

    @property
    def manipulation_types(self) -> list[str]:
        return list(self.base_data.manipulation_types)

    def tick_autonomous_transitions(self, current_age: int) -> list[tuple[str, int, str]]:
        """Process timed object transitions (`Aktionen.Dat` + `TPsiClient.OnTimer3`)."""
        if not self.pending_transitions:
            return []
        fired: list[tuple[str, int, str]] = []
        remaining: list[PendingTransition] = []
        for tr in self.pending_transitions:
            if current_age >= tr.trigger_age:
                sit = self.situations.get(tr.situation_name)
                if sit and 0 <= tr.obj_index < len(sit.objects):
                    cur_obj = sit.objects[tr.obj_index]
                    if cur_obj.name.lower() == tr.obj_from.lower():
                        cur_obj.name = tr.obj_to
                        cur_obj.last_change_age = current_age
                        fired.append((tr.situation_name, tr.obj_index, tr.obj_to))
                        # Chain next transition if `obj_to` also has an `Aktionen.Dat` rule
                        next_tr = self.base_data.auto_transitions.get(tr.obj_to.lower())
                        if next_tr is not None:
                            d_age = max(50, round(next_tr.dt_msec * 1.44))
                            remaining.append(
                                PendingTransition(
                                    trigger_age=current_age + d_age,
                                    situation_name=tr.situation_name,
                                    obj_index=tr.obj_index,
                                    obj_from=tr.obj_to,
                                    obj_to=next_tr.obj_to,
                                )
                            )
            else:
                remaining.append(tr)
        self.pending_transitions = remaining
        return fired

    def find_nearest_object_index(self, x: int, y: int) -> int | None:
        """`TSituation.FindObjekt` (`UPsiServer.pas` L635-673)."""
        objs = self.current_situation.objects
        if not objs:
            return None
        best_idx = 0
        best_dist = float("inf")
        for idx, obj in enumerate(objs):
            sp = self.bitmaps.get_sprite(obj.name)
            cx = obj.x + sp.gravity[0]
            cy = obj.y + sp.gravity[1]
            d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            if d < best_dist:
                best_dist = d
                best_idx = idx
        return best_idx

    def find_part_in_rect(self, x: int, y: int, margin: int = 12) -> str:
        """Match perceived gravity `(x, y)` to the underlying object sprite name (`FindInPartList`)."""
        idx = self.find_nearest_object_index(x, y)
        if idx is None:
            return "Objekt"
        return self.current_situation.objects[idx].name

    def aggression(self, x: int, y: int) -> WorldActionEvent:
        """Approach object at `(x, y)` and zoom into its 50x50 view (`TPsi.Aggression`)."""
        if self.is_near:
            return WorldActionEvent(
                success=False,
                situation_name=self.current_situation_name,
                object_name=self.object_name,
            )
        idx = self.find_nearest_object_index(x, y)
        if idx is None:
            return WorldActionEvent(
                success=False,
                situation_name=self.current_situation_name,
                object_name="-",
            )
        self.psi_x = x
        self.psi_y = y
        self.focused_obj_index = idx
        return WorldActionEvent(
            success=True,
            situation_name=self.current_situation_name,
            object_name=self.object_name,
        )

    def regression(self) -> WorldActionEvent:
        """Step back from the focused object to the 160x160 Situation overview (`TPsi.Regression`)."""
        if not self.is_near:
            return WorldActionEvent(
                success=False,
                situation_name=self.current_situation_name,
                object_name="-",
            )
        self.psi_x = -1
        self.psi_y = -1
        self.focused_obj_index = None
        return WorldActionEvent(
            success=True,
            situation_name=self.current_situation_name,
            object_name="-",
        )

    def move_direction(self, direction: str) -> WorldActionEvent:
        """Move along compass direction `N, NO, O, SO, S, SW, W, NW` (`TReality.MoveToSituation`)."""
        d_clean = direction.lstrip("l").upper()
        if self.is_near:
            self.regression()

        sit = self.current_situation
        matched: LocomotionEdge | None = None
        for edge in sit.locomotions:
            if edge.direction.upper() == d_clean:
                matched = edge
                break

        if matched is None or matched.target not in self.situations:
            return WorldActionEvent(
                success=False,
                situation_name=self.current_situation_name,
                object_name="-",
            )

        old_sit = sit
        new_sit = self.situations[matched.target]
        if new_sit.map_x < old_sit.map_x:
            self.orientation = "left"
        else:
            self.orientation = "right"

        self.prev_situation_name = self.current_situation_name
        self.current_situation_name = new_sit.name

        motive_deltas: list[tuple[str, float]] = []
        if matched.distance > 0:
            motive_deltas.append(("Hunger", matched.distance * 0.0002))
            motive_deltas.append(("Durst", matched.distance * 0.0004))
        rough_damage = (1.0 - matched.smoothness) * matched.distance * 0.07
        if rough_damage > 0:
            motive_deltas.append(("Schaden", rough_damage))

        accident_occurred = False
        if matched.accident_prob > self.rng.random():
            motive_deltas.append(("Schaden", 0.07))
            accident_occurred = True

        return WorldActionEvent(
            success=True,
            situation_name=self.current_situation_name,
            object_name="-",
            motive_deltas=motive_deltas,
            sounds=["Moving"],
            distance=matched.distance,
            accident_occurred=accident_occurred,
        )

    def move_to_situation_name(self, target_name: str) -> WorldActionEvent:
        """Manual UI click-to-move to a connected station (`MoveToSituationByName`)."""
        if self.is_near:
            self.regression()
        for edge in self.current_situation.locomotions:
            if edge.target.lower() == target_name.lower():
                return self.move_direction(edge.direction)
        return WorldActionEvent(
            success=False,
            situation_name=self.current_situation_name,
            object_name="-",
        )

    def manipulate(self, action_name: str, current_age: int) -> WorldActionEvent:
        """Apply manipulation operator `action_name` to the currently focused object (`TReality.Manipuliere`)."""
        if not self.is_near or self.focused_obj_index is None:
            return WorldActionEvent(
                success=False,
                situation_name=self.current_situation_name,
                object_name="-",
            )

        sit = self.current_situation
        obj: SituationObject = sit.objects[self.focused_obj_index]
        beh = self.base_data.behaviours.get(action_name.lower())
        anim_frames = list(beh.frames) if beh else []
        sounds: list[str] = [snd for _, snd in anim_frames if snd != "-"]

        matched_rule: ManipulationRule | None = None
        for rule in self.base_data.manipulations:
            if (
                rule.action.lower() == action_name.lower()
                and rule.obj_from.lower() == obj.name.lower()
            ):
                matched_rule = rule
                break

        if matched_rule is None:
            return WorldActionEvent(
                success=False,
                situation_name=self.current_situation_name,
                object_name=obj.name,
                sounds=sounds,
                anim_frames=anim_frames,
            )

        if matched_rule.sound and matched_rule.sound != "-":
            sounds.append(matched_rule.sound)

        obj.name = matched_rule.obj_to
        obj.last_change_age = current_age

        # Schedule timed regeneration / follow-up transition if defined in `Aktionen.Dat`
        auto_tr = self.base_data.auto_transitions.get(matched_rule.obj_to.lower())
        if auto_tr is not None:
            d_age = max(50, round(auto_tr.dt_msec * 1.44))
            self.pending_transitions.append(
                PendingTransition(
                    trigger_age=current_age + d_age,
                    situation_name=self.current_situation_name,
                    obj_index=self.focused_obj_index,
                    obj_from=matched_rule.obj_to,
                    obj_to=auto_tr.obj_to,
                )
            )

        return WorldActionEvent(
            success=True,
            situation_name=self.current_situation_name,
            object_name=obj.name,
            motive_deltas=list(matched_rule.motive_effects),
            sounds=sounds,
            anim_frames=anim_frames,
        )

    def get_vorwissen(self, obj_bitmap_name: str) -> list[str]:
        """Return affordance operators from `Vorwissen.Dat` for an object bitmap name."""
        return list(self.assets.vorwissen.get(obj_bitmap_name.lower(), []))
