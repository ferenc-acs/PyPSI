"""Tests for the Rust `PsiCoreGraph` neural network and `HyPercept` saccadic contour scanner."""

from __future__ import annotations

from pypsi._core_rs import PsiCoreGraph
from pypsi.reality import BitmapLibrary, PsiAssets


def test_neural_graph_bidirectional_axons_decay_and_retro_reinforce() -> None:
    g = PsiCoreGraph(seed=42)
    g.set_memory_params(0.001, 1000.0, 0.01)

    std = g.get_standard_ids()
    bed_hunger = std["bed_in"][1]
    kzg0 = std["kzg"][0]
    assert g.get_neuron_name(bed_hunger) == "Hunger1"
    assert g.get_neuron_name(kzg0) == "ShortTerm0"

    # Protocol chain Paaa -> Paab -> Paac
    g.new_prot(0)
    mani_ids = g.register_mani_actors(["Nehmen", "Schütteln"])
    p1 = g.protocoll(0, bed_hunger, "P")
    g.lift_inc(50.0, mani_ids[0])
    p2 = g.protocoll(0, mani_ids[0], "P")
    g.lift_inc(50.0, bed_hunger)
    p3 = g.protocoll(0, bed_hunger, "P")

    assert g.connected(p1, p2, "por")
    assert g.connected(p2, p1, "ret")
    assert g.connected(p2, p3, "por")
    assert g.kzg_current(0) == p3

    # Connect appetitive goal (`toGoal` <-> `toSatis` counter-axon symmetry)
    g.connect(bed_hunger, p1, "toGoal", 0.8)
    assert g.connected(bed_hunger, p1, "toGoal")
    assert g.connected(p1, bed_hunger, "toSatis")

    # Decay after advancing age + retro-reinforcement
    g.age += 200
    w = g.junction(bed_hunger, p1, "toGoal")
    assert w is None or 0.0 <= w <= 1.0
    g.reinforce_retro(p3, 0.9)

    eeg = g.drain_eeg_events()
    assert len(eeg) >= 2


def test_hypercept_recognizes_real_delphi_bitmaps_and_reconstructs_mental_image() -> None:
    assets = PsiAssets()
    bitmaps = BitmapLibrary(assets.bitmaps_dir)
    g = PsiCoreGraph(seed=11)

    for sprite_name in ("Hasel", "Lache", "Teddy"):
        contour, _ = bitmaps.get_zoomed_object_contour(sprite_name)
        res1 = g.percept(contour.tobytes(), 50, 50, (0, 0, 49, 49), True, True)
        sid1 = res1["schema_id"]
        assert sid1 is not None, f"{sprite_name} must produce a learned schema"
        assert any(o["is_new"] for o in res1["objects"])

        # Re-scanning the exact same `.bmp` must recognize the learned schema via HyPercept
        res2 = g.percept(contour.tobytes(), 50, 50, (0, 0, 49, 49), True, False)
        assert res2["schema_id"] == sid1, f"HyPercept must re-identify {sprite_name}"
        assert all(not o["is_new"] for o in res2["objects"])

        # Inspect neuron for UFNetMon mental contour reconstruction (`pb2Paint`)
        info = g.inspect_neuron(sid1)
        assert info is not None
        assert len(info["mental_lines"]) > 0


def test_hypercept_full_haselwald_scene_recognition() -> None:
    assets = PsiAssets()
    bitmaps = BitmapLibrary(assets.bitmaps_dir)
    reality = assets.load_reality("InselIII")
    haselwald = reality.situations["Haselwald"]

    _, contour, _ = bitmaps.render_situation_scene(haselwald)
    g = PsiCoreGraph(seed=3)

    r1 = g.percept(contour.tobytes(), 160, 160, (0, 0, 159, 159), False, True)
    assert r1["schema_id"] is not None
    assert r1["is_new_situation"] is True
    assert len(r1["objects"]) >= 2
    assert len(r1["saccades"]) > 0

    r2 = g.percept(contour.tobytes(), 160, 160, (0, 0, 159, 159), False, False)
    assert r2["schema_id"] == r1["schema_id"]
    assert r2["is_new_situation"] is False
