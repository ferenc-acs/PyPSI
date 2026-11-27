"""Tests for loading all original Delphi realities, personalities, bitmaps, and world mechanics."""

from __future__ import annotations

import pytest

from pypsi.reality import BitmapLibrary, PsiAssets, RealityWorld


def test_loads_all_three_realities_and_personalities() -> None:
    assets = PsiAssets()
    realities = assets.list_realities()
    assert {"Insel", "InselIII", "Kanal"}.issubset(set(realities))

    for rname in ("Insel", "InselIII", "Kanal"):
        rdata = assets.load_reality(rname)
        assert len(rdata.situations) >= 3
        assert len(rdata.manipulations) > 0
        assert len(rdata.manipulation_types) > 0

    personalities = assets.list_personalities()
    assert "Param" in personalities
    p = assets.load_personality("Param")
    assert set(p.motive_params.keys()) == {
        "Hunger",
        "Durst",
        "Nukleo",
        "Schaden",
        "Bestimmtheit",
        "Kompetenz",
        "Affiliation",
    }

    assert len(assets.face_geometry.points) == 262
    assert len(assets.face_geometry.muscles) == 14
    assert assets.resolve_wave("Kiss") is not None


def test_world_locomotion_manipulation_and_timed_regeneration() -> None:
    assets = PsiAssets()
    bitmaps = BitmapLibrary(assets.bitmaps_dir)
    world = RealityWorld(assets, bitmaps, reality_name="InselIII", seed=5)

    assert world.current_situation_name == "Haselwald"
    assert not world.is_near

    # Find a Hasel or Lache object in InselIII to test manipulation + regeneration
    target_sit = None
    target_idx = None
    for sname, sit in world.situations.items():
        for idx, obj in enumerate(sit.objects):
            if obj.name.lower() == "hasel":
                target_sit = sname
                target_idx = idx
                break
        if target_sit:
            break

    assert target_sit is not None and target_idx is not None
    world.current_situation_name = target_sit
    hasel_obj = world.current_situation.objects[target_idx]
    sp = bitmaps.get_sprite(hasel_obj.name)

    agg = world.aggression(hasel_obj.x + sp.gravity[0], hasel_obj.y + sp.gravity[1])
    assert agg.success and world.is_near
    assert world.object_name.lower() == "hasel"

    mani = world.manipulate("Nehmen", current_age=1000)
    assert mani.success
    assert world.object_name.lower() == "hasel-"
    assert ("Hunger", -0.3) in mani.motive_deltas

    # Advance age past `Hasel- -> Hasel (199996 ms * 1.44)` regeneration threshold
    fired = world.tick_autonomous_transitions(current_age=400_000)
    assert any(new_nm.lower() == "hasel" for _, _, new_nm in fired)
