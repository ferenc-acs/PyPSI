"""Tests for the PSI cognitive/motivational engine, FaceModel, and the 6 documented cleanups."""

from __future__ import annotations

from pypsi._core_rs import PsiCoreGraph
from pypsi.engine import FaceModel, MotivationEngine, PsiSession
from pypsi.reality import BitmapLibrary, PsiAssets


def test_cleanup1_s_aufwand_monotonic_in_length() -> None:
    g = PsiCoreGraph(seed=1)
    mot = MotivationEngine()
    std = g.get_standard_ids()
    s1 = std["kzg"][1]
    act = std["loco_actors"][0]

    # Short 2-node chain vs 10-node chain
    g.new_prot(0)
    p_start = g.protocoll(0, s1, "P")
    p_short_end = g.protocoll(0, act, "P")
    _, _, aufwand_short = mot.s_chain_metrics(g, p_start, p_short_end, "por")

    p_long_end = p_short_end
    for _ in range(8):
        p_long_end = g.protocoll(0, act, "P")
    _, _, aufwand_long = mot.s_chain_metrics(g, p_start, p_long_end, "por")

    assert 0.5 <= aufwand_short < 1.0, "Short chain effort must not clamp up to 2.0"
    assert aufwand_long > aufwand_short


def test_cleanup2_consum_satisfaction_proportional_to_deficit_and_effect() -> None:
    assets = PsiAssets()
    bitmaps = BitmapLibrary(assets.bitmaps_dir)
    s_small = PsiSession(assets, bitmaps, seed=4)
    s_large = PsiSession(assets, bitmaps, seed=4)

    # Set identical hunger store = 0.2 (deficit = 0.8) and incompetence store = 0.3
    for s in (s_small, s_large):
        s.motivation.store[1] = 0.2
        s.motivation.activity[1] = (0.8) ** 0.5
        s.motivation.store[6] = 0.3
        s.motivation.activity[6] = (0.7) ** 0.5

    obj_id = s_small.graph.protocoll(2, s_small.graph.get_standard_ids()["kzg"][2], "S")
    obj_id2 = s_large.graph.protocoll(2, s_large.graph.get_standard_ids()["kzg"][2], "S")

    s_small._consum_effect("Hunger", -0.1, "Sumpfgrasg", obj_id, obj_id)
    s_large._consum_effect("Hunger", -0.6, "Acker0a", obj_id2, obj_id2)

    assert s_large.motivation.store[6] > s_small.motivation.store[6], (
        "Larger need satisfaction (-0.6 vs -0.1) must yield larger competence gain"
    )


def test_cleanup5_face_tonic_joy_reflects_competence_not_incompetence() -> None:
    assets = PsiAssets()
    face_competent = FaceModel(assets.face_geometry)
    face_helpless = FaceModel(assets.face_geometry)

    snap_comp = face_competent.update(
        schmerz=0.0,
        unbestimmtheit=0.1,
        inkompetenz=0.0,  # high competence!
        affiliation=0.1,
        aktivierung=0.3,
        furcht=0.0,
        hilflosigkeit=0.0,
        satisfaction=0.4,
    )
    snap_help = face_helpless.update(
        schmerz=0.0,
        unbestimmtheit=0.8,
        inkompetenz=1.0,  # complete incompetence!
        affiliation=0.1,
        aktivierung=0.3,
        furcht=0.0,
        hilflosigkeit=0.8,
        satisfaction=0.0,
    )

    assert snap_comp["emotions"]["Freude"] > snap_help["emotions"]["Freude"]
    assert snap_comp["muscles"]["Lip Corner Puller"] > snap_help["muscles"]["Lip Corner Puller"]
    assert snap_help["muscles"]["Lower Lip Depressor"] > snap_comp["muscles"]["Lower Lip Depressor"]


def test_cleanup3_consum_fin_multistep_subgoal_chaining() -> None:
    """Cleanup #3: `_consum_fin` resolves >=2 intermediate subgoal steps (`ADD 1.3.02`),
    whereas the 2003 Delphi `ConsumFin` only handled a single intermediate step."""
    import copy
    from pypsi.reality.loader import ManipulationRule, SituationObject

    assets = PsiAssets()
    bitmaps = BitmapLibrary(assets.bitmaps_dir)
    session = PsiSession(assets, bitmaps, reality_name="InselIII", personality_name="Param", seed=5)

    act1, act2, act3 = session.world.manipulation_types[:3]
    op1 = session.graph.find_by_name(act1)
    op2 = session.graph.find_by_name(act2)
    op3 = session.graph.find_by_name(act3)
    assert op1 is not None and op2 is not None and op3 is not None

    # Isolate a 3-step object transformation chain on a copy of `base_data`:
    # Hasel (stage 0) --act1--> Baum1 (stage 1) --act2--> Acker0a (stage 2, goal) --act3--> Gras1 (Hunger -0.5)
    session.world.base_data = copy.copy(session.world.base_data)
    session.world.base_data.manipulations = [
        ManipulationRule(action=act1, obj_from="Hasel", obj_to="Baum1", sound="-"),
        ManipulationRule(action=act2, obj_from="Baum1", obj_to="Acker0a", sound="-"),
        ManipulationRule(
            action=act3,
            obj_from="Acker0a",
            obj_to="Gras1",
            sound="-",
            motive_effects=[("Hunger", -0.5)],
        ),
    ]
    sit = session.world.current_situation
    sit.objects = [SituationObject(x=55, y=80, name="Hasel")]

    # Set hunger deficit so consumption reduces activity[1]
    session.motivation.store[1] = 0.25
    session.motivation.activity[1] = (0.75) ** 0.5
    session.motivation.actual_motiv = 1

    # Experience the 3-step sequence once so protocol memory records:
    # Hasel -> act1 -> Baum1 -> act2 -> Acker0a -> act3 -> Gras1 (+toGoal on Acker0a)
    session._perceive_situation("Init")
    assert session.situation_schema is not None
    sit_items = session.graph.gen_sit_list(session.situation_schema, session.loc_sit)
    assert len(sit_items) >= 1
    first_sub, _, ox, oy = sit_items[0]

    session.aggress(first_sub, (ox, oy))
    stage0_schema = session.objekt_schema
    assert stage0_schema is not None
    assert session.singular_manipul(stage0_schema, (ox, oy), op1)
    assert session.objekt_schema is not None
    assert session.singular_manipul(session.objekt_schema, (ox, oy), op2)
    assert session.objekt_schema is not None
    assert session.singular_manipul(session.objekt_schema, (ox, oy), op3)
    session.regress()

    # Reset world object back to Stage 0 ("Hasel") and verify `_consum_fin` chains all 3 steps automatically!
    sit.objects[0].name = "Hasel"
    session.motivation.store[1] = 0.30
    session.motivation.activity[1] = (0.70) ** 0.5
    before_store = session.motivation.store[1]

    completed = session._consum_fin((ox, oy), stage0_schema, 1)
    assert completed is True, "Multi-step subgoal chain (depth=2 intermediate + 1 consumptive) must succeed"
    assert sit.objects[0].name == "Gras1"
    assert session.motivation.store[1] > before_store


def test_cleanup4_what_could_be_done_exploration_at_moderate_resolution() -> None:
    """Cleanup #4: `_what_could_be_done` explores operators linearly with `ResolutionLevel`
    after removing the duplicate outer `random < modulat[ResolutionLevel]` gate."""
    assets = PsiAssets()
    bitmaps = BitmapLibrary(assets.bitmaps_dir)
    session = PsiSession(assets, bitmaps, reality_name="InselIII", personality_name="Param", seed=7)

    session._perceive_situation("Init")
    assert session.situation_schema is not None
    session.motivation.modulat["ResolutionLevel"] = 0.5

    before_actions = session.stats.n_tri_err + session.stats.n_suc_loc + session.stats.n_usu_loc
    session._what_could_be_done(quick_move=False)
    after_actions = session.stats.n_tri_err + session.stats.n_suc_loc + session.stats.n_usu_loc
    assert after_actions > before_actions


def test_cleanup6_confirmation_sensory_sequence_check() -> None:
    g = PsiCoreGraph(seed=9)
    std = g.get_standard_ids()
    sen_a = g.protocoll(2, std["kzg"][2], "S")
    sen_b = g.protocoll(2, std["kzg"][2], "S")

    # Build pure sensory protocol transition P1(sen_a) -> P2(sen_b) without intermediate motor node
    g.new_prot(0)
    g.protocoll(0, sen_a, "P")
    g.protocoll(0, sen_b, "P")

    res = g.association(sen_a, sen_a, "por", [sen_b], 8.0, (0, 0))
    assert len(res["pairs"]) == 1
    assert res["refutations"] == 0


def test_full_insel_iii_simulation_learns_and_explores() -> None:
    assets = PsiAssets()
    bitmaps = BitmapLibrary(assets.bitmaps_dir)
    session = PsiSession(assets, bitmaps, reality_name="InselIII", personality_name="Param", seed=2)

    snap = session.fast_forward(80)
    assert snap["tick"] == 80
    assert snap["age"] > 0
    assert snap["cognitive"]["neuron_count"] > 40
    # Agent must have explored objects and/or moved across locations
    st = snap["stats"]
    assert (st["n_suc_man"] + st["n_suc_loc"]) > 0
    assert len(snap["history"]["motives"]) > 0
    assert len(snap["face"]["points"]) == 262
