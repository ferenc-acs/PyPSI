"""Parsers for original Borland Delphi `PsiCode` data files (`Reality/`, `PsiDaten/`, `Waves/`).

Handles Windows-1252 German encoding, case-insensitive Linux path lookup, Delphi `TColor`
(`0x00BBGGRR` integers, `$BBGGRR` hex, and `cl*` named constants), and all world/personality files.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

DELPHI_NAMED_COLORS: dict[str, tuple[int, int, int]] = {
    "clblack": (0, 0, 0),
    "clmaroon": (128, 0, 0),
    "clgreen": (0, 128, 0),
    "clolive": (128, 128, 0),
    "clnavy": (0, 0, 128),
    "clpurple": (128, 0, 128),
    "clteal": (0, 128, 128),
    "clgray": (128, 128, 128),
    "clsilver": (192, 192, 192),
    "clred": (255, 0, 0),
    "cllime": (0, 255, 0),
    "clyellow": (255, 255, 0),
    "clblue": (0, 0, 255),
    "clfuchsia": (255, 0, 255),
    "claqua": (0, 255, 255),
    "clltgray": (192, 192, 192),
    "cldkgray": (128, 128, 128),
    "clwhite": (255, 255, 255),
}

MOTIVE_NAMES = (
    "nilMotiv",
    "Hunger",
    "Durst",
    "Nukleo",
    "Schaden",
    "Bestimmtheit",
    "Kompetenz",
    "Affiliation",
)


def parse_delphi_color(token: str) -> tuple[int, int, int]:
    """Convert Delphi `TColor` (`0x00BBGGRR` int, `$BBGGRR` hex, or `cl*`) to `(R, G, B)`."""
    s = token.strip()
    low = s.lower()
    if low in DELPHI_NAMED_COLORS:
        return DELPHI_NAMED_COLORS[low]
    try:
        val = int(s[1:], 16) if s.startswith("$") else int(s)
    except ValueError:
        return (200, 200, 200)
    if val < 0:
        return (212, 208, 200)
    r = val & 0xFF
    g = (val >> 8) & 0xFF
    b = (val >> 16) & 0xFF
    return (r, g, b)


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def read_cp1252_lines(path: Path) -> list[str]:
    raw = path.read_bytes()
    return raw.decode("cp1252", errors="replace").splitlines()


def find_case_insensitive(directory: Path, target_name: str) -> Path | None:
    """Resolve a filename inside `directory` case-insensitively (for Windows->Linux portability)."""
    direct = directory / target_name
    if direct.exists():
        return direct
    low = target_name.lower()
    if not directory.is_dir():
        return None
    for entry in directory.iterdir():
        if entry.name.lower() == low:
            return entry
    return None


def discover_psi_code_dir(override: str | Path | None = None) -> Path:
    """Locate the original `PsiCode/` directory containing `Reality/`, `PsiDaten/`, `Bitmaps/`, `Waves/`."""
    if override:
        p = Path(override).expanduser().resolve()
        if p.is_dir():
            return p
    env_dir = os.environ.get("PSI_ASSETS_DIR")
    if env_dir:
        p = Path(env_dir).expanduser().resolve()
        if p.is_dir():
            return p

    # Relative to PyPsiCode package (`.../psi-code/PyPsiCode/src/pypsi/reality/loader.py`)
    here = Path(__file__).resolve()
    candidates = [
        here.parents[4] / "PsiCode",
        Path.cwd() / "PsiCode",
        Path.cwd().parent / "PsiCode",
    ]
    for c in candidates:
        if (c / "Reality").is_dir() and (c / "Bitmaps").is_dir():
            return c
    raise FileNotFoundError("Could not locate original PsiCode/ asset directory.")


@dataclass
class LocomotionEdge:
    direction: str
    target: str
    distance: float = 100.0
    accident_prob: float = 0.0
    smoothness: float = 1.0


@dataclass
class SituationObject:
    x: int
    y: int
    name: str
    last_change_age: int = 0


@dataclass
class SituationDef:
    name: str
    map_x: int
    map_y: int
    ground_rgb: tuple[int, int, int]
    sky_rgb: tuple[int, int, int]
    horizon_points: list[tuple[int, int]]
    objects: list[SituationObject]
    locomotions: list[LocomotionEdge]


@dataclass
class ManipulationRule:
    action: str
    obj_from: str
    obj_to: str
    sound: str
    motive_effects: list[tuple[str, float]] = field(default_factory=list)


@dataclass
class AutoTransition:
    obj_from: str
    obj_to: str
    dt_msec: int


@dataclass
class BehaviourAnim:
    action: str
    frames: list[tuple[str, str]]  # [(bitmap_or_dash, sound_or_dash), ...]


@dataclass
class MapPolygon:
    name: str
    color_rgb: tuple[int, int, int]
    points: list[tuple[int, int]]


@dataclass
class MapData:
    width: int
    height: int
    bg_rgb: tuple[int, int, int]
    polygons: list[MapPolygon]


@dataclass
class RealityData:
    name: str
    situations: dict[str, SituationDef]
    situation_order: list[str]
    map_data: MapData
    manipulations: list[ManipulationRule]
    manipulation_types: list[str]
    auto_transitions: dict[str, AutoTransition]
    behaviours: dict[str, BehaviourAnim]


@dataclass
class PersonalityParams:
    name: str
    vergessensrate: float = 0.0
    protokoll_faktor: float = 1000.0
    g_verstaerkung: float = 0.001
    # Indexed 1..7 for Hunger..Affiliation: (gewicht, inkrement, dekrement)
    motive_params: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    # Arousal, ResolutionLevel, SelectThreshold: (weight_g, min_val, max_val)
    modulator_params: dict[str, tuple[float, float, float]] = field(default_factory=dict)


@dataclass
class FaceGeometry:
    points: list[tuple[str, int, int]]
    lines: list[tuple[str, str, str, str, str]]  # (name, a, b, za, zb)
    fibers: list[tuple[str, str, str]]  # (name, a, b)
    muscles: list[tuple[str, list[str]]]  # (name, [fiber_names])


def _split_paragraphs(lines: list[str]) -> list[list[str]]:
    paragraphs: list[list[str]] = []
    cur: list[str] = []
    for raw in lines:
        s = raw.strip()
        if not s:
            if cur:
                paragraphs.append(cur)
                cur = []
        else:
            cur.append(s)
    if cur:
        paragraphs.append(cur)
    return paragraphs


def parse_situationen(path: Path) -> tuple[dict[str, SituationDef], list[str]]:
    paragraphs = _split_paragraphs(read_cp1252_lines(path))
    situations: dict[str, SituationDef] = {}
    order: list[str] = []
    i = 0
    while i + 3 < len(paragraphs):
        p_head = paragraphs[i]
        p_hor = paragraphs[i + 1]
        p_obj = paragraphs[i + 2]
        p_loc = paragraphs[i + 3]
        i += 4

        name = p_head[0].strip()
        xy_parts = p_head[1].split()
        map_x, map_y = int(xy_parts[0]), int(xy_parts[1])

        ground_rgb = parse_delphi_color(p_hor[0])
        sky_rgb = parse_delphi_color(p_hor[1])
        horizon_pts: list[tuple[int, int]] = []
        for hline in p_hor[2:]:
            toks = hline.split()
            if len(toks) >= 2:
                horizon_pts.append((int(toks[0]), int(toks[1])))

        objs: list[SituationObject] = []
        for oline in p_obj:
            toks = oline.split()
            if len(toks) >= 3:
                objs.append(SituationObject(x=int(toks[0]), y=int(toks[1]), name=toks[2]))

        locs: list[LocomotionEdge] = []
        for lline in p_loc:
            toks = lline.split()
            if len(toks) >= 2:
                direction = toks[0].upper()
                # Support both PsiNeu (`SW Felstor 87 5 0.90`) and PsiAlt (`SW 43 Felstor 5 0.9`)
                if len(toks) >= 5:
                    try:
                        dist = float(toks[1].replace(",", "."))
                        target = toks[2]
                        acc_n = int(float(toks[3]))
                        smooth = float(toks[4].replace(",", "."))
                    except ValueError:
                        target = toks[1]
                        dist = float(toks[2].replace(",", "."))
                        acc_n = int(float(toks[3]))
                        smooth = float(toks[4].replace(",", "."))
                    acc_prob = (1.0 / acc_n) if acc_n > 0 else 0.0
                    locs.append(
                        LocomotionEdge(
                            direction=direction,
                            target=target,
                            distance=dist,
                            accident_prob=acc_prob,
                            smoothness=smooth,
                        )
                    )
                else:
                    locs.append(LocomotionEdge(direction=direction, target=toks[1]))

        sit = SituationDef(
            name=name,
            map_x=map_x,
            map_y=map_y,
            ground_rgb=ground_rgb,
            sky_rgb=sky_rgb,
            horizon_points=horizon_pts,
            objects=objs,
            locomotions=locs,
        )
        situations[name] = sit
        order.append(name)
    return situations, order


def parse_umgebung(path: Path) -> MapData:
    paragraphs = _split_paragraphs(read_cp1252_lines(path))
    if not paragraphs:
        return MapData(width=500, height=500, bg_rgb=(20, 80, 160), polygons=[])

    header = paragraphs[0]
    wh = header[0].split()
    width, height = int(wh[0]), int(wh[1])
    bg_rgb = parse_delphi_color(header[1]) if len(header) > 1 else (0, 128, 255)

    polygons: list[MapPolygon] = []
    for para in paragraphs[1:]:
        if para[0].strip() == "-":
            break
        if len(para) < 3:
            continue
        pname = para[0].strip()
        color_rgb = parse_delphi_color(para[1])
        pts: list[tuple[int, int]] = []
        for pline in para[2:]:
            toks = pline.split()
            for k in range(0, len(toks) - 1, 2):
                try:
                    pts.append((int(toks[k]), int(toks[k + 1])))
                except ValueError:
                    pass
        if pts:
            polygons.append(MapPolygon(name=pname, color_rgb=color_rgb, points=pts))

    return MapData(width=width, height=height, bg_rgb=bg_rgb, polygons=polygons)


def canonical_motive_name(raw: str) -> str:
    if not raw:
        return "nilMotiv"
    ch = raw[0]
    mapping = {
        "n": "nilMotiv",
        "H": "Hunger",
        "h": "Hunger",
        "D": "Durst",
        "d": "Durst",
        "N": "Nukleo",
        "S": "Schaden",
        "s": "Schaden",
        "B": "Bestimmtheit",
        "b": "Bestimmtheit",
        "K": "Kompetenz",
        "k": "Kompetenz",
        "A": "Affiliation",
        "a": "Affiliation",
    }
    if raw.lower().startswith("nil"):
        return "nilMotiv"
    return mapping.get(ch, "nilMotiv")


def parse_manipulations(path: Path) -> tuple[list[ManipulationRule], list[str]]:
    rules: list[ManipulationRule] = []
    types_seen: list[str] = []
    lines = sorted(
        (ln.strip() for ln in read_cp1252_lines(path) if ln.strip()),
        key=lambda s: s.lower(),
    )
    for ln in lines:
        toks = ln.split()
        if len(toks) < 3:
            continue
        action, obj_from, obj_to = toks[0], toks[1], toks[2]
        sound = toks[3] if len(toks) > 3 else "-"
        effects: list[tuple[str, float]] = []
        idx = 4
        while idx + 1 < len(toks):
            mname = canonical_motive_name(toks[idx])
            try:
                delta = float(toks[idx + 1].replace(",", "."))
                effects.append((mname, delta))
            except ValueError:
                pass
            idx += 2
        rules.append(
            ManipulationRule(
                action=action,
                obj_from=obj_from,
                obj_to=obj_to,
                sound=sound,
                motive_effects=effects,
            )
        )
        if not any(t.lower() == action.lower() for t in types_seen):
            types_seen.append(action)
    return rules, types_seen


def parse_aktionen(path: Path) -> dict[str, AutoTransition]:
    out: dict[str, AutoTransition] = {}
    for ln in read_cp1252_lines(path):
        toks = ln.split()
        if len(toks) >= 3:
            try:
                dt = int(float(toks[2]))
            except ValueError:
                continue
            out[toks[0].lower()] = AutoTransition(
                obj_from=toks[0], obj_to=toks[1], dt_msec=dt
            )
    return out


def parse_behaviours(path: Path) -> dict[str, BehaviourAnim]:
    out: dict[str, BehaviourAnim] = {}
    for ln in read_cp1252_lines(path):
        toks = ln.split()
        if not toks:
            continue
        act = toks[0]
        frames: list[tuple[str, str]] = []
        idx = 1
        while idx < len(toks):
            bmp = toks[idx]
            snd = toks[idx + 1] if (idx + 1) < len(toks) else "-"
            frames.append((bmp, snd))
            idx += 2
        out[act.lower()] = BehaviourAnim(action=act, frames=frames)
    return out


def parse_vorwissen(path: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for ln in read_cp1252_lines(path):
        s = ln.strip()
        if "=" not in s:
            continue
        obj, ops = s.split("=", 1)
        out[obj.strip().lower()] = [tok for tok in ops.split() if tok]
    return out


def parse_param_dat(path: Path, preset_name: str = "default") -> PersonalityParams:
    numeric_rows: list[list[float]] = []
    for raw in read_cp1252_lines(path):
        # Strip `{...}` and `//...` comments
        cleaned = re.sub(r"\{.*?\}", "", raw)
        cleaned = cleaned.split("//", 1)[0].strip()
        if not cleaned:
            continue
        nums: list[float] = []
        for tok in cleaned.split():
            try:
                nums.append(float(tok.replace(",", ".")))
            except ValueError:
                break
        if nums:
            numeric_rows.append(nums)

    params = PersonalityParams(name=preset_name)
    if len(numeric_rows) >= 3:
        params.vergessensrate = numeric_rows[0][0]
        params.protokoll_faktor = numeric_rows[1][0]
        params.g_verstaerkung = numeric_rows[2][0]

    motive_keys = MOTIVE_NAMES[1:]  # Hunger..Affiliation (7 rows)
    for i, mkey in enumerate(motive_keys):
        row_idx = 3 + i
        if row_idx < len(numeric_rows) and len(numeric_rows[row_idx]) >= 3:
            r = numeric_rows[row_idx]
            params.motive_params[mkey] = (r[0], r[1], r[2])
        else:
            params.motive_params[mkey] = (1.0, 0.001, 1.0)

    mod_keys = ("Arousal", "ResolutionLevel", "SelectThreshold")
    for i, mod_key in enumerate(mod_keys):
        row_idx = 10 + i
        if row_idx < len(numeric_rows) and len(numeric_rows[row_idx]) >= 3:
            r = numeric_rows[row_idx]
            params.modulator_params[mod_key] = (r[0], r[1], r[2])
        else:
            params.modulator_params[mod_key] = (0.7, 0.0, 1.0)

    return params


def parse_utter_dat(path: Path) -> dict[str, tuple[str, int]]:
    lines = [ln.strip() for ln in read_cp1252_lines(path) if ln.strip()]
    out: dict[str, tuple[str, int]] = {}
    for ln in lines[1:]:
        toks = ln.split()
        if len(toks) >= 2:
            try:
                out[toks[0]] = (toks[0], int(toks[1]))
            except ValueError:
                pass
    return out


def parse_face_dat(path: Path) -> FaceGeometry:
    lines = [ln.strip() for ln in read_cp1252_lines(path)]
    idx = 0

    def next_line() -> str:
        nonlocal idx
        while idx < len(lines) and lines[idx] == "":
            idx += 1
        val = lines[idx]
        idx += 1
        return val

    n_pts = int(next_line())
    points: list[tuple[str, int, int]] = []
    for _ in range(n_pts):
        nm = next_line()
        ox = int(next_line())
        oy = int(next_line())
        points.append((nm, ox, oy))

    n_lines = int(next_line())
    bezier_lines: list[tuple[str, str, str, str, str]] = []
    for _ in range(n_lines):
        nm = next_line()
        a = next_line()
        b = next_line()
        za = next_line()
        zb = next_line()
        bezier_lines.append((nm, a, b, za, zb))

    n_fibers = int(next_line())
    fibers: list[tuple[str, str, str]] = []
    for _ in range(n_fibers):
        nm = next_line()
        a = next_line()
        b = next_line()
        fibers.append((nm, a, b))

    n_muscles = int(next_line())
    muscles: list[tuple[str, list[str]]] = []
    for _ in range(n_muscles):
        nm = next_line()
        m_cnt = int(next_line())
        m_fibs = [next_line() for _ in range(m_cnt)]
        muscles.append((nm, m_fibs))

    return FaceGeometry(points=points, lines=bezier_lines, fibers=fibers, muscles=muscles)


class PsiAssets:
    """Central catalog of all `PsiCode/` realities, personalities, face geometry, and audio."""

    def __init__(self, psi_code_dir: str | Path | None = None) -> None:
        self.root = discover_psi_code_dir(psi_code_dir)
        self.reality_dir = self.root / "Reality"
        self.psidaten_dir = self.root / "PsiDaten"
        self.bitmaps_dir = self.root / "Bitmaps"
        self.waves_dir = self.root / "Waves"

        self.vorwissen = parse_vorwissen(
            find_case_insensitive(self.psidaten_dir, "Vorwissen.Dat")
            or (self.psidaten_dir / "Vorwissen.Dat")
        )
        self.utterances = parse_utter_dat(
            find_case_insensitive(self.psidaten_dir, "Utter.Dat")
            or (self.psidaten_dir / "Utter.Dat")
        )
        self.face_geometry = parse_face_dat(
            find_case_insensitive(self.psidaten_dir, "Face.Dat")
            or (self.psidaten_dir / "Face.Dat")
        )

        self.wave_files: dict[str, Path] = {}
        if self.waves_dir.is_dir():
            for wf in self.waves_dir.iterdir():
                if wf.is_file() and wf.suffix.lower() == ".wav":
                    self.wave_files[wf.stem.lower()] = wf

        self.personalities = self._discover_personalities()

    def _discover_personalities(self) -> dict[str, Path]:
        presets: dict[str, Path] = {}
        if not self.psidaten_dir.is_dir():
            return presets
        for p in sorted(self.psidaten_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() == ".dat":
                low = p.name.lower()
                if low in {"face.dat", "vorwissen.dat", "utter.dat", "take.dat", "give.dat"}:
                    continue
                rel = p.relative_to(self.psidaten_dir).with_suffix("")
                key = str(rel).replace("\\", "/")
                presets[key] = p
        return presets

    def list_realities(self) -> list[str]:
        if not self.reality_dir.is_dir():
            return []
        names: list[str] = []
        for entry in sorted(self.reality_dir.iterdir()):
            if entry.is_dir() and find_case_insensitive(entry, "Situationen.Dat"):
                names.append(entry.name)
        return names

    def list_personalities(self) -> list[str]:
        return list(self.personalities.keys())

    def load_personality(self, name: str = "Param") -> PersonalityParams:
        if name in self.personalities:
            return parse_param_dat(self.personalities[name], preset_name=name)
        for k, p in self.personalities.items():
            if k.lower() == name.lower():
                return parse_param_dat(p, preset_name=k)
        default_p = find_case_insensitive(self.psidaten_dir, "Param.Dat")
        if default_p:
            return parse_param_dat(default_p, preset_name="Param")
        return PersonalityParams(name="fallback")

    def load_reality(self, name: str = "InselIII") -> RealityData:
        rdir = find_case_insensitive(self.reality_dir, name)
        if rdir is None or not rdir.is_dir():
            raise FileNotFoundError(f"Reality '{name}' not found in {self.reality_dir}")

        sit_path = find_case_insensitive(rdir, "Situationen.Dat")
        umg_path = find_case_insensitive(rdir, "Umgebung.Dat")
        man_path = find_case_insensitive(rdir, "Manipulation.Dat")
        akt_path = find_case_insensitive(rdir, "Aktionen.Dat")
        beh_path = find_case_insensitive(rdir, "Behaviour.Dat")
        if not (sit_path and umg_path and man_path and akt_path and beh_path):
            raise FileNotFoundError(f"Incomplete Reality data files in {rdir}")

        situations, order = parse_situationen(sit_path)
        map_data = parse_umgebung(umg_path)
        manipulations, mani_types = parse_manipulations(man_path)
        auto_transitions = parse_aktionen(akt_path)
        behaviours = parse_behaviours(beh_path)

        return RealityData(
            name=rdir.name,
            situations=situations,
            situation_order=order,
            map_data=map_data,
            manipulations=manipulations,
            manipulation_types=mani_types,
            auto_transitions=auto_transitions,
            behaviours=behaviours,
        )

    def resolve_wave(self, name: str) -> Path | None:
        stem = name.split(".", 1)[0].strip().lower()
        return self.wave_files.get(stem)
