"""14-Muscle Facial Expression Model (`UFace.Pas`) and Sagittal Brain EEG Mapper (`UFEEG.pas`)."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any

from ..reality.loader import FaceGeometry

EMOTION_NAMES: tuple[str, ...] = (
    "Schmerz",
    "Aktivierung",
    "Überraschung",
    "Ärger",
    "Freude",
    "Furcht",
    "Traurigkeit",
    "Hilflosigkeit",
)

MUSCLE_NAMES: tuple[str, ...] = (
    "Brow Lower",
    "Chin Raiser",
    "Cheek Puffer",
    "Jaw Drop",
    "Lid Tightener",
    "Lip Corner Depressor",
    "Lip Corner Puller",
    "Lower Lip Depressor",
    "Lip Presser",
    "Lip Stretcher",
    "Nose Wrinkler",
    "Brow Raiser",
    "Brow Inner",
    "Upper Lid Raiser",
)


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, v))


class FaceModel:
    """Ports Maja Dshemuchadse's 262-point, 14-muscle `TFace` (`UFace.Pas` + `Face.Dat`).

    Applies Historical Cleanup #5:
    `BedIn[Kompetenz].Activity` represents **incompetence** deficit (`0` = high competence, `1` = helpless).
    In `UFace.Pas` L1259/L1262, `cfKompetenz` rightly fuels `Ärger` and `Traurigkeit`, whereas L1250
    inadvertently set `NewValues[cfFreude] := NewValues[cfKompetenz]`. Here tonic baseline joy uses
    actual competence `(1.0 - inkompetenz)` while keeping phasic `satisfaction / 2.0`.
    """

    def __init__(self, geometry: FaceGeometry) -> None:
        self.geometry = geometry
        self.base_points: dict[str, tuple[int, int]] = {
            nm: (ox, oy) for nm, ox, oy in geometry.points
        }
        self.point_order: list[str] = [nm for nm, _, _ in geometry.points]
        self.old_values: dict[str, float] = {
            "Schmerz": 0.0,
            "Bestimmtheit": 0.0,
            "Kompetenz": 0.0,
            "Affiliation": 0.0,
            "Aktivierung": 0.0,
            "Freude": 0.0,
            "Furcht": 0.0,
            "Aerger": 0.0,
            "Traurigkeit": 0.0,
        }
        self.old_dif: dict[str, float] = {
            "Schmerz": 0.0,
            "Ueberraschung": 0.0,
            "Freude": 0.0,
            "Furcht": 0.0,
            "Aerger": 0.0,
            "Traurigkeit": 0.0,
            "Hilflosigkeit": 0.0,
        }
        self.emotions: dict[str, float] = {e: 0.0 for e in EMOTION_NAMES}
        self.muscles: dict[str, float] = {m: 0.0 for m in MUSCLE_NAMES}
        self.computed_points: dict[str, tuple[float, float]] = {
            nm: (float(ox), float(oy)) for nm, ox, oy in geometry.points
        }

    def _dif_verzoegerung(self, key: str, current: float) -> float:
        if not (current > 0.0) and self.old_dif.get(key, 0.0) > 0.0:
            return 0.8 * self.old_dif[key]
        return current

    def update(
        self,
        schmerz: float,
        unbestimmtheit: float,
        inkompetenz: float,
        affiliation: float,
        aktivierung: float,
        furcht: float,
        hilflosigkeit: float,
        satisfaction: float,
    ) -> dict[str, Any]:
        new_v: dict[str, float] = {
            "Schmerz": _clamp01(schmerz),
            "Bestimmtheit": _clamp01(unbestimmtheit),
            "Kompetenz": _clamp01(inkompetenz),
            "Affiliation": _clamp01(affiliation),
            "Aktivierung": _clamp01(aktivierung),
            # Historical Cleanup #5: tonic joy reflects actual competence `(1 - inkompetenz)`
            "Freude": _clamp01(1.0 - inkompetenz),
            "Furcht": _clamp01(furcht),
        }
        new_v["Aerger"] = _clamp01(
            ((new_v["Bestimmtheit"] + new_v["Kompetenz"]) / 2.0)
            * ((0.5 + new_v["Aktivierung"]) ** 2)
        )
        new_v["Traurigkeit"] = _clamp01(
            ((new_v["Bestimmtheit"] + new_v["Kompetenz"]) / 2.0)
            / ((0.5 + new_v["Aktivierung"]) ** 2)
        )

        dif_v: dict[str, float] = {}
        dif_v["Schmerz"] = self._dif_verzoegerung(
            "Schmerz", _clamp01(new_v["Schmerz"] - self.old_values["Schmerz"])
        )
        dif_v["Ueberraschung"] = self._dif_verzoegerung(
            "Ueberraschung",
            _clamp01(5.0 * (new_v["Bestimmtheit"] - self.old_values["Bestimmtheit"])),
        )
        dif_v["Freude"] = self._dif_verzoegerung("Freude", _clamp01(satisfaction / 2.0))
        dif_v["Furcht"] = self._dif_verzoegerung(
            "Furcht", _clamp01(new_v["Furcht"] - self.old_values["Furcht"])
        )

        raw_dif = (new_v["Kompetenz"] - self.old_values["Kompetenz"]) + (
            new_v["Bestimmtheit"] - self.old_values["Bestimmtheit"]
        )
        if raw_dif <= 0.0:
            raw_dif = 1e-8

        akt = new_v["Aktivierung"]
        if akt > 0.5:
            da = raw_dif ** (1.5 - math.sqrt(akt))
            dt = raw_dif ** (0.5 + math.sqrt(akt))
        elif akt < 0.5:
            da = raw_dif ** (1.5 - (akt * akt))
            dt = raw_dif ** (0.5 + (akt * akt))
        else:
            da = raw_dif
            dt = raw_dif

        dif_v["Aerger"] = self._dif_verzoegerung("Aerger", _clamp01(da if raw_dif > 1e-7 else 0.0))
        dif_v["Traurigkeit"] = self._dif_verzoegerung(
            "Traurigkeit", _clamp01(dt if raw_dif > 1e-7 else 0.0)
        )
        dif_v["Hilflosigkeit"] = self._dif_verzoegerung("Hilflosigkeit", _clamp01(hilflosigkeit))

        self.emotions["Schmerz"] = _clamp01(dif_v["Schmerz"] + new_v["Schmerz"] / 4.0)
        self.emotions["Aktivierung"] = _clamp01(new_v["Aktivierung"])
        self.emotions["Überraschung"] = _clamp01(dif_v["Ueberraschung"])
        self.emotions["Ärger"] = _clamp01(dif_v["Aerger"] + new_v["Aerger"] / 4.0)
        self.emotions["Freude"] = _clamp01(dif_v["Freude"] + new_v["Freude"] / 6.0)
        self.emotions["Furcht"] = _clamp01(dif_v["Furcht"] + new_v["Furcht"] / 4.0)
        self.emotions["Traurigkeit"] = _clamp01(dif_v["Traurigkeit"] + new_v["Traurigkeit"] / 4.0)
        self.emotions["Hilflosigkeit"] = _clamp01(dif_v["Hilflosigkeit"])

        self.old_values = new_v
        self.old_dif = dif_v

        self._calc_muscles_and_points()
        return self.snapshot()

    def _calc_muscles_and_points(self) -> None:
        e_schmerz = self.emotions["Schmerz"]
        e_akt = self.emotions["Aktivierung"]
        e_ueb = self.emotions["Überraschung"]
        e_aer = self.emotions["Ärger"]
        e_fre = self.emotions["Freude"]
        e_fur = self.emotions["Furcht"]
        e_tra = self.emotions["Traurigkeit"]
        e_hil = self.emotions["Hilflosigkeit"]

        # Exact 14-muscle linear combinations (`TFace.Calc` in `UFace.Pas` L1064-1123)
        raw_m = {
            "Brow Lower": e_aer * 2.0 - e_ueb / 2.0 - e_fre / 4.0 - e_schmerz / 2.0 + e_fur,
            "Chin Raiser": 0.0,
            "Cheek Puffer": e_aer / 2.0 + e_schmerz + e_hil - e_fre - e_tra + e_fur / 2.0,
            "Jaw Drop": e_aer * 2.0 - e_ueb * 2.0 - e_tra - e_hil * 2.0 + e_schmerz + e_fur / 2.0,
            "Lid Tightener": e_fur / 6.0 - e_ueb + e_aer - e_fre + e_schmerz,
            "Lip Corner Depressor": e_tra * 2.0 - e_fre * 2.0 - e_schmerz - e_ueb,
            "Lip Corner Puller": e_fre * 2.0 - e_hil * 2.0 - e_tra * 2.0 - e_schmerz - e_aer * 2.0,
            "Lower Lip Depressor": e_hil * 2.0 + e_schmerz - e_aer,
            "Lip Presser": e_aer - e_ueb + e_fur - e_fre,
            "Lip Stretcher": e_schmerz - e_ueb - e_fre / 2.0,
            "Nose Wrinkler": e_hil - e_fre / 2.0 - e_tra / 4.0,
            "Brow Raiser": e_ueb * 2.0 + e_tra - e_fre / 2.0 + e_hil + e_schmerz + e_akt / 2.0 - e_aer,
            "Brow Inner": e_aer * 2.0 + e_tra + e_fur / 6.0 - e_fre * 4.0 - e_ueb + e_hil + e_schmerz / 2.0,
            "Upper Lid Raiser": e_ueb * 2.0 - e_aer * 2.0 - e_tra + e_akt + e_fre + e_schmerz,
        }
        for mname, val in raw_m.items():
            self.muscles[mname] = _clamp01(val)

        # Propagate max muscle activation to constituent fibers (`UFace.Pas` L1143-1157)
        fiber_vals: dict[str, float] = {fnm: 0.0 for fnm, _, _ in self.geometry.fibers}
        for mname, fib_list in self.geometry.muscles:
            mv = self.muscles.get(mname, 0.0)
            for fnm in fib_list:
                if mv > fiber_vals.get(fnm, 0.0):
                    fiber_vals[fnm] = mv

        # Displace control points (`UFace.Pas` L1159-1184)
        acc_dx: dict[str, float] = {}
        acc_dy: dict[str, float] = {}
        acc_n: dict[str, int] = {}

        for fnm, pa, pb in self.geometry.fibers:
            fv = fiber_vals.get(fnm, 0.0)
            ax, ay = self.base_points[pa]
            bx, by = self.base_points[pb]
            dx = round(fv * (bx - ax))
            dy = round(fv * (by - ay))
            acc_n[pa] = acc_n.get(pa, 0) + 1
            acc_dx[pa] = acc_dx.get(pa, 0.0) + dx
            acc_dy[pa] = acc_dy.get(pa, 0.0) + dy

        for nm, (ox, oy) in self.base_points.items():
            cnt = acc_n.get(nm, 0)
            if cnt > 0:
                self.computed_points[nm] = (
                    ox + round(acc_dx[nm] / cnt),
                    oy + round(acc_dy[nm] / cnt),
                )
            else:
                self.computed_points[nm] = (float(ox), float(oy))

    def static_geometry_payload(self) -> dict[str, Any]:
        """Static Bézier line and muscle-fiber topology sent once at session init."""
        return {
            "point_names": self.point_order,
            "base_points": {nm: [ox, oy] for nm, (ox, oy) in self.base_points.items()},
            "lines": [
                {"name": nm, "a": a, "b": b, "za": za, "zb": zb}
                for nm, a, b, za, zb in self.geometry.lines
            ],
            "fibers": [
                {"name": nm, "a": a, "b": b} for nm, a, b in self.geometry.fibers
            ],
            "muscles": [
                {"name": nm, "fibers": fibs} for nm, fibs in self.geometry.muscles
            ],
        }

    def snapshot(self) -> dict[str, Any]:
        """Compact per-tick dynamic deformation, pupil, blush, muscle, and emotion state."""
        akt = self.emotions["Aktivierung"]
        pupil_arousal = (akt + self.emotions["Furcht"]) / 2.0
        lip_gb = min(200, max(0, 255 - round(255.0 * akt)))
        skin_gb = min(240, max(120, 255 - round(100.0 * akt)))
        return {
            "emotions": {k: round(v, 4) for k, v in self.emotions.items()},
            "muscles": {k: round(v, 4) for k, v in self.muscles.items()},
            "points": {
                nm: [round(xy[0], 1), round(xy[1], 1)]
                for nm, xy in self.computed_points.items()
            },
            "pupil_ratio": round(0.25 + 0.20 * pupil_arousal, 4),
            "lip_rgb": [250, lip_gb, lip_gb],
            "skin_rgb": [250, skin_gb, skin_gb],
        }


@dataclass
class EEGMapper:
    """Maps cortical neuron firing events onto `EEGBitMap.bmp` sagittal brain coordinates (`UFEEG.pas` L140-216)."""

    rng: random.Random = field(default_factory=lambda: random.Random(2))

    def map_spikes(
        self,
        raw_events: list[tuple[str, int, int, float]],
        motive_activities: list[float],
        current_age: int,
    ) -> list[dict[str, Any]]:
        dots: list[dict[str, Any]] = []

        # Hypothalamus active motive clusters (`UFEEG.pas` L95-110, L168-186)
        hypo_colors = {
            1: "#00ff00",
            2: "#00ffff",
            3: "#ffff00",
            4: "#bbff33",
            5: "#00ffff",
            6: "#ffff00",
            7: "#ff3333",
        }
        for m_idx in range(1, 8):
            if m_idx < len(motive_activities) and motive_activities[m_idx] > 0.5:
                col = hypo_colors.get(m_idx, "#ff00ff")
                for _ in range(4):
                    dots.append(
                        {
                            "x": 200 + m_idx * 8 + self.rng.randint(0, 3),
                            "y": 340 + self.rng.randint(0, 3),
                            "color": col,
                            "region": "Hypothalamus",
                        }
                    )

        # Sample up to 180 most recent spikes so visual EEG stays responsive
        recent = raw_events[-180:]
        for cat, nr, created_age, _ in recent:
            age_step = max(0, round((current_age - created_age) / 100.0))
            decay_col = (
                "#ffffff"
                if age_step <= 1
                else "#ff8800"
                if age_step == 2
                else "#884400"
                if age_step == 3
                else "#ffcc66"
            )
            if cat == "Sensory":
                y2 = (nr // 200) / 50.0
                denom = max(1.0, 200.0 - y2 * 5.0)
                x2 = (y2 * 2.0 + (nr % max(1, int(round(denom))))) / denom
                x = 380 + round(180.0 * x2) + self.rng.randint(0, 9)
                r = max(0.0, 2.4 - y2 * 1.4 - (x2 * x2))
                y = round(170.0 * math.sqrt(r)) + 120 + self.rng.randint(0, 9)
                dots.append({"x": x, "y": y, "color": decay_col, "region": "Occipital"})
            elif cat == "Motor":
                x = 300 - nr + self.rng.randint(0, 9)
                y = 80 + nr * 2 + self.rng.randint(0, 9)
                dots.append({"x": x, "y": y, "color": "#ffff00", "region": "Motor"})
            elif cat == "Need":
                x = 200 + nr * 6 + self.rng.randint(0, 3)
                y = 310 + self.rng.randint(0, 6)
                dots.append({"x": x, "y": y, "color": "#ff00ff", "region": "Hypothalamus"})
            elif cat == "Protocol":
                x1 = 170 - (nr // 66)
                y1 = nr % 66
                x = x1 + 30 - round(y1 / 3.0) + self.rng.randint(0, 6)
                y = y1 + x1 - 30 + self.rng.randint(0, 6)
                dots.append({"x": x, "y": y, "color": "#00ff00", "region": "Cortex"})
            elif cat == "Control":
                x = 60 - nr * 3 + self.rng.randint(0, 9)
                y = 100 + nr * 4 + self.rng.randint(0, 18)
                dots.append({"x": x, "y": y, "color": decay_col, "region": "Prefrontal"})
            elif cat == "ShortTerm":
                x = 220 + nr + self.rng.randint(0, 9)
                y = 400 + self.rng.randint(0, 6)
                dots.append({"x": x, "y": y, "color": "#00ffff", "region": "ShortTerm"})

        return dots
