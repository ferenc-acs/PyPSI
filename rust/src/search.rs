//! Protocol memory association, confirmation refutation, depth-limited planning,
//! and epistemic competence / operator recall porting `UStrukturen.Pas` and `UPSIMain.Pas`.

use std::collections::HashSet;
use std::f64::consts::PI;
use rand::Rng;

use crate::graph::{AxonType, NeuronCategory, NeuronId, PsiGraph};

#[derive(Debug, Clone)]
pub struct AssociationResult {
    pub pairs: Vec<(NeuronId, NeuronId)>, // (start_prot, goal_prot)
    pub triggered_fear: bool,
    pub elapsed_age: i64,
    pub refutations: u32,
}

#[derive(Debug, Clone)]
pub struct PlanResult {
    pub steps: Vec<NeuronId>, // Protocol start neurons for each planned step
    pub triggered_fear: bool,
    pub dead_ends: u32,
    pub elapsed_age: i64,
}

/// `ExpectPain` (`UStrukturen.Pas` L1774-1781): checks if `sit` is linked to `BedIn[Schaden]` via `ToAvers`/`ToNeed`.
pub fn expect_pain(graph: &mut PsiGraph, sit: NeuronId) -> bool {
    let schaden_id = graph.bed_in[4]; // Schaden = index 4
    if graph.connected(schaden_id, sit, AxonType::ToAvers).is_some() {
        graph.junction(sit, schaden_id, AxonType::ToNeed).is_some()
    } else {
        false
    }
}

/// `ChainIncludes` (`UStrukturen.Pas` L2293-2317).
pub fn chain_includes(
    graph: &PsiGraph,
    c1a: NeuronId,
    c1o: NeuronId,
    c2a: NeuronId,
    c2o: NeuronId,
) -> bool {
    let mut n1 = Some(c1a);
    let mut n2 = Some(c2a);
    let mut guard = 0usize;

    while let (Some(u1), Some(u2)) = (n1, n2) {
        if guard > 1024 {
            return false;
        }
        guard += 1;
        let s1 = graph.first_target(u1, AxonType::Sub);
        let s2 = graph.first_target(u2, AxonType::Sub);
        if s1 != s2 {
            return false;
        }
        if u1 == c1o && u2 != c2o {
            return false;
        }
        n1 = if u1 != c1o {
            graph.first_target(u1, AxonType::Por)
        } else {
            None
        };
        n2 = if u2 != c2o {
            graph.first_target(u2, AxonType::Por)
        } else {
            None
        };
        if n1.is_none() && n2.is_some() {
            return false;
        }
        if n2.is_none() {
            return true;
        }
    }
    false
}

/// `Confirmation` (`UPSIMain.Pas` L155-342) with Historical Cleanup #6 applied:
/// In the `'S'` (sensory sequence) branch, `n_check_next_prot` is already the sensory protocol
/// element, so we inspect `n_check_next_prot.Sub` directly rather than dereferencing an extra `direction`.
pub fn confirmation(
    graph: &mut PsiGraph,
    ap: NeuronId,
    op: NeuronId,
    direction: AxonType,
    loc_sit: (i32, i32),
) -> bool {
    let mut refutation = 0.0f64;
    let mut disproved = false;
    let mut ni_opt = Some(ap);
    let mut guard = 0usize;

    while !disproved && ni_opt.is_some() && ni_opt != Some(op) {
        if guard > 512 {
            break;
        }
        guard += 1;
        let ni = ni_opt.unwrap();

        let Some(ni_next_prot) = graph.first_target(ni, direction) else {
            break;
        };
        if graph.junction(ni, ni_next_prot, direction).is_none() {
            break;
        }
        graph.lift_inc(1.0, Some(ni_next_prot));

        let Some(next_sub) = graph.first_target(ni_next_prot, AxonType::Sub) else {
            break;
        };
        let is_sensory = graph.neurons[next_sub as usize].category == NeuronCategory::Sensory;

        let (assoc_art, n_aktion, n_result, erinnert) = if !is_sensory {
            let n_act = next_sub;
            let n_res = graph
                .first_target(ni_next_prot, direction)
                .and_then(|p2| graph.first_target(p2, AxonType::Sub));
            if let (Some(p2), Some(res_id)) = (graph.first_target(ni_next_prot, direction), n_res) {
                let ok1 = graph.junction(ni_next_prot, n_act, AxonType::Sub).is_some();
                let ok2 = graph.junction(p2, res_id, AxonType::Sub).is_some();
                graph.lift_inc(1.0, Some(n_act));
                graph.lift_inc(1.0, Some(res_id));
                ('A', Some(n_act), Some(res_id), ok1 && ok2)
            } else {
                ('A', Some(n_act), None, false)
            }
        } else {
            let ok = graph
                .junction(ni_next_prot, next_sub, AxonType::Sub)
                .is_some();
            graph.lift_inc(1.0, Some(next_sub));
            ('S', None, Some(next_sub), ok)
        };

        if erinnert {
            if let (Some(start_sub), Some(expected_res)) =
                (graph.first_target(ni, AxonType::Sub), n_result)
            {
                let mut supra: Vec<(NeuronId, f64)> = graph.neurons[start_sub as usize].axons
                    [AxonType::Sur as usize]
                    .iter()
                    .filter(|s| s.weight > 0.0)
                    .map(|s| (s.target, s.weight))
                    .collect();
                supra.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));

                for (n_check_start, _) in supra {
                    if disproved {
                        break;
                    }
                    if graph.rng.gen::<f64>() < graph.resolution_level {
                        let Some(n_check_next) = graph.first_target(n_check_start, direction)
                        else {
                            continue;
                        };
                        let Some(check_next_sub) =
                            graph.first_target(n_check_next, AxonType::Sub)
                        else {
                            continue;
                        };
                        let b = if graph.neurons[check_next_sub as usize].category
                            == NeuronCategory::Sensory
                        {
                            'S'
                        } else {
                            'A'
                        };
                        graph.lift_inc(1.0, None);

                        if assoc_art == b
                            && graph
                                .junction(n_check_start, n_check_next, direction)
                                .is_some()
                        {
                            graph.lift_inc(1.0, Some(n_check_next));
                            match assoc_art {
                                'A' => {
                                    let c_act = check_next_sub;
                                    if let Some(p2) = graph.first_target(n_check_next, direction) {
                                        if let Some(c_res) =
                                            graph.first_target(p2, AxonType::Sub)
                                        {
                                            let rem = graph
                                                .junction(n_check_next, c_act, AxonType::Sub)
                                                .is_some()
                                                && graph.junction(p2, c_res, AxonType::Sub).is_some();
                                            graph.lift_inc(1.0, Some(c_res));
                                            graph.lift_inc(1.0, Some(c_act));
                                            if rem && Some(c_act) == n_aktion {
                                                let h = if c_act == graph.aggressio_id {
                                                    if let Some(cs_sub) = graph
                                                        .first_target(n_check_start, AxonType::Sub)
                                                    {
                                                        graph
                                                            .look_for_in(expected_res, cs_sub, loc_sit)
                                                            .0
                                                            >= 0
                                                    } else {
                                                        false
                                                    }
                                                } else {
                                                    c_res == expected_res
                                                };
                                                if !h {
                                                    let rw = if c_act == graph.regressio_id {
                                                        0.33
                                                    } else {
                                                        1.0
                                                    };
                                                    refutation += graph.rng.gen::<f64>() * rw;
                                                    disproved = refutation > 2.0;
                                                }
                                            }
                                        }
                                    }
                                }
                                'S' => {
                                    // Cleanup #6: check `n_check_next.Sub` directly
                                    let c_res = check_next_sub;
                                    let rem = graph
                                        .junction(n_check_next, c_res, AxonType::Sub)
                                        .is_some();
                                    graph.lift_inc(1.0, Some(c_res));
                                    if rem && c_res != expected_res {
                                        refutation += graph.rng.gen::<f64>() * 0.5;
                                        disproved = refutation > 2.0;
                                    }
                                }
                                _ => {}
                            }
                        }
                    }
                }
            }
        }

        // Advance `ni` along protocol chain
        ni_opt = if assoc_art == 'A' {
            graph
                .first_target(ni, direction)
                .and_then(|m| graph.first_target(m, direction))
        } else {
            graph.first_target(ni, direction)
        };
        if let Some(next_ni) = ni_opt {
            graph.lift_inc(1.0, Some(next_ni));
        }
    }

    !disproved
}

/// `Association` (`UPSIMain.Pas` L345-568): forward (`Por`) or backward (`Ret`) protocol fan search.
pub fn association(
    graph: &mut PsiGraph,
    sit_objekt: NeuronId,
    situation: NeuronId,
    direction: AxonType,
    goal_list: &[NeuronId],
    depth: f64,
    loc_sit: (i32, i32),
) -> AssociationResult {
    let start_age = graph.age;
    let mut pairs: Vec<(NeuronId, NeuronId)> = Vec::new();
    let mut triggered_fear = false;
    let mut refutations = 0u32;

    graph.lift_inc(0.5, Some(graph.prefront[5]));
    if goal_list.is_empty() {
        return AssociationResult {
            pairs,
            triggered_fear,
            elapsed_age: graph.age - start_age,
            refutations,
        };
    }

    let goal_set: HashSet<NeuronId> = goal_list.iter().copied().collect();
    let mut sur_list: Vec<NeuronId> = graph.neurons[sit_objekt as usize].axons
        [AxonType::Sur as usize]
        .iter()
        .map(|s| s.target)
        .collect();
    if sit_objekt != situation {
        for syn in &graph.neurons[situation as usize].axons[AxonType::Sur as usize] {
            if !sur_list.contains(&syn.target) {
                sur_list.push(syn.target);
            }
        }
    }
    if sur_list.is_empty() {
        return AssociationResult {
            pairs,
            triggered_fear,
            elapsed_age: graph.age - start_age,
            refutations,
        };
    }

    let branch_depth = (depth / (sur_list.len() as f64)).max(1.0);
    let mut idx = 0usize;

    while idx < sur_list.len() {
        let cand = sur_list[idx];
        idx += 1;
        if graph.neurons[cand as usize].deleted
            || graph.neurons[cand as usize].category != NeuronCategory::Protocol
        {
            continue;
        }
        graph.lift_inc(1.0, Some(cand));

        // Check that stepping from `cand` actually progresses to a different sensory state
        let Some(mut np_probe) = graph.first_target(cand, direction) else {
            continue;
        };
        graph.lift_inc(1.0, Some(np_probe));
        let mut g_ok = true;
        let mut probe_guard = 0usize;
        while g_ok {
            if probe_guard > 128 {
                g_ok = false;
                break;
            }
            probe_guard += 1;
            let Some(sub_id) = graph.first_target(np_probe, AxonType::Sub) else {
                g_ok = false;
                break;
            };
            if graph.neurons[sub_id as usize].category == NeuronCategory::Sensory {
                break;
            }
            if let Some(next_p) = graph.first_target(np_probe, direction) {
                if graph.junction(np_probe, next_p, direction).is_some() {
                    np_probe = next_p;
                } else {
                    g_ok = false;
                }
            } else {
                g_ok = false;
            }
        }
        if !g_ok || graph.first_target(np_probe, AxonType::Sub) == Some(sit_objekt) {
            continue;
        }

        // Walk the protocol chain starting at `cand`
        let start = cand;
        let mut np = cand;
        let mut p = 1.0f64;
        let mut chain_guard = 0usize;

        loop {
            if chain_guard > 256 {
                break;
            }
            chain_guard += 1;

            let Some(npa) = graph.first_target(np, AxonType::Sub) else {
                break;
            };
            graph.lift_inc(1.0, Some(npa));

            let mut found_goal = false;
            if graph.junction(np, npa, AxonType::Sub).is_some() {
                let mut goal_as_part = false;
                if graph.neurons[npa as usize].category == NeuronCategory::Sensory {
                    for &goal_id in goal_list {
                        if graph.rng.gen::<f64>() < graph.resolution_level {
                            let pos = graph.look_for_in(goal_id, npa, loc_sit);
                            if pos.0 >= 0 {
                                goal_as_part = true;
                                break;
                            }
                        }
                    }
                }
                if goal_set.contains(&npa) || goal_as_part {
                    found_goal = true;
                    let mut unique = true;
                    if direction == AxonType::Por {
                        for &(s_prev, z_prev) in &pairs {
                            if chain_includes(graph, s_prev, z_prev, start, np) {
                                unique = false;
                                break;
                            }
                        }
                    }
                    if unique {
                        if confirmation(graph, start, np, direction, loc_sit) {
                            pairs.insert(0, (start, np));
                        } else {
                            refutations += 1;
                        }
                    }
                }
            }

            if found_goal {
                break;
            }

            p -= graph.rng.gen::<f64>() * (2.0 / branch_depth);
            if p <= 0.0 {
                break;
            }

            let Some(next_np) = graph.first_target(np, direction) else {
                break;
            };
            if graph.junction(np, next_np, direction).is_none() {
                break;
            }
            graph.lift_inc(1.0, None);
            let last_p = np;
            np = next_np;
            let Some(next_npa) = graph.first_target(np, AxonType::Sub) else {
                break;
            };
            let last_sub = graph.first_target(last_p, AxonType::Sub);
            let reg_mismatch = last_sub == Some(graph.regressio_id) && next_npa != situation;
            let pain = expect_pain(graph, next_npa);
            if reg_mismatch || pain {
                if pain {
                    triggered_fear = true;
                }
                break;
            }
        }
    }

    AssociationResult {
        pairs,
        triggered_fear,
        elapsed_age: graph.age - start_age,
        refutations,
    }
}

/// `ListeSActorProt` (`UStrukturen.Pas` L1872-1955).
pub fn liste_s_actor_prot(graph: &mut PsiGraph, obsit: NeuronId) -> Vec<NeuronId> {
    let mut lac: HashSet<NeuronId> = HashSet::new();
    let mut lprot: Vec<NeuronId> = Vec::new();
    let supra: Vec<NeuronId> = graph.neurons[obsit as usize].axons[AxonType::Sur as usize]
        .iter()
        .map(|s| s.target)
        .collect();

    for protac in supra {
        if graph.junction(obsit, protac, AxonType::Sur).is_none() {
            continue;
        }
        if graph.neurons[protac as usize].category != NeuronCategory::Protocol {
            continue;
        }
        let Some(mut ni) = graph.first_target(protac, AxonType::Por) else {
            continue;
        };
        if graph.junction(protac, ni, AxonType::Por).is_none() {
            continue;
        }
        graph.lift_inc(2.0, None);

        let mut lnac: Option<NeuronId> = None;
        let mut prev_p = protac;
        let mut guard = 0usize;

        while let Some(last_op) = graph.first_target(ni, AxonType::Sub) {
            if guard > 64 || !graph.all_actors.contains(&last_op) {
                break;
            }
            guard += 1;
            if graph.junction(prev_p, ni, AxonType::Por).is_none() {
                lnac = None;
                break;
            }
            if last_op == graph.aggressio_id {
                // Walk until matching AReg
                let mut cur_op = last_op;
                let mut ok = true;
                let mut agg_guard = 0usize;
                while cur_op != graph.regressio_id {
                    if agg_guard > 64 {
                        ok = false;
                        break;
                    }
                    agg_guard += 1;
                    let Some(nj) = graph.first_target(ni, AxonType::Por) else {
                        ok = false;
                        break;
                    };
                    graph.lift_inc(1.0, None);
                    if graph.junction(ni, nj, AxonType::Por).is_some() {
                        ni = nj;
                        let Some(op2) = graph.first_target(ni, AxonType::Sub) else {
                            ok = false;
                            break;
                        };
                        cur_op = op2;
                    } else {
                        ok = false;
                        break;
                    }
                }
                if ok {
                    lnac = graph.first_target(ni, AxonType::Sub);
                    if let Some(after_reg) = graph.first_target(ni, AxonType::Por) {
                        prev_p = ni;
                        ni = after_reg;
                        graph.lift_inc(1.0, None);
                    } else {
                        break;
                    }
                } else {
                    lnac = None;
                    break;
                }
            } else {
                lnac = Some(last_op);
                if let Some(next_ni) = graph.first_target(ni, AxonType::Por) {
                    prev_p = ni;
                    ni = next_ni;
                    graph.lift_inc(1.0, None);
                } else {
                    lnac = None;
                    break;
                }
            }
        }

        if let (Some(act_id), Some(out_sit)) = (lnac, graph.first_target(ni, AxonType::Sub)) {
            if out_sit != obsit && !lac.contains(&act_id) {
                lac.insert(act_id);
                lprot.insert(0, protac);
                graph.lift_inc(2.0, None);
            }
        }
    }
    lprot
}

/// `Planen` (`UPSIMain.Pas` L1035-1238): depth-limited backtracking search up to `max_depth`.
pub fn planen(
    graph: &mut PsiGraph,
    start_sit: NeuronId,
    max_depth: usize,
    goal_list: &[NeuronId],
    loc_sit: (i32, i32),
) -> PlanResult {
    let start_age = graph.age;
    let mut triggered_fear = false;
    let mut dead_ends = 0u32;

    if max_depth == 0 || goal_list.is_empty() {
        return PlanResult {
            steps: Vec::new(),
            triggered_fear,
            dead_ends,
            elapsed_age: 0,
        };
    }

    let capped_depth = max_depth.min(30);
    let goal_set: HashSet<NeuronId> = goal_list.iter().copied().collect();

    let mut start_nodes: Vec<NeuronId> = vec![0; capped_depth + 2];
    let mut l_actor: Vec<Vec<NeuronId>> = vec![Vec::new(); capped_depth + 2];
    let mut chosen_prot: Vec<NeuronId> = vec![0; capped_depth + 2];

    start_nodes[0] = start_sit;
    let mut i: isize = 0;
    let mut build_actors = true;
    let mut plan_erfolgreich = false;
    let mut iterations = 0usize;

    while iterations < 4000 {
        iterations += 1;
        let ui = i as usize;
        if build_actors {
            l_actor[ui] = liste_s_actor_prot(graph, start_nodes[ui]);
            graph.lift_inc(3.0, None);
        }

        if !l_actor[ui].is_empty() {
            let pp0 = l_actor[ui].remove(0);
            chosen_prot[ui] = pp0;
            graph.lift_inc(2.0, None);

            let mut pp = pp0;
            let mut nicht_mehr_weiter = false;
            let mut step_guard = 0usize;

            loop {
                if step_guard > 64 {
                    nicht_mehr_weiter = true;
                    break;
                }
                step_guard += 1;
                let Some(ni) = graph.first_target(pp, AxonType::Por) else {
                    nicht_mehr_weiter = true;
                    dead_ends += 1;
                    break;
                };
                if graph.junction(pp, ni, AxonType::Por).is_some() {
                    pp = ni;
                    graph.lift_inc(1.0, None);
                    if let Some(sub_id) = graph.first_target(pp, AxonType::Sub) {
                        if graph.neurons[sub_id as usize].category == NeuronCategory::Sensory {
                            break;
                        }
                    } else {
                        nicht_mehr_weiter = true;
                        break;
                    }
                } else {
                    nicht_mehr_weiter = true;
                    dead_ends += 1;
                    break;
                }
            }

            if !nicht_mehr_weiter {
                if let Some(new_branch) = graph.first_target(pp, AxonType::Sub) {
                    let circle = (0..=ui).any(|j| start_nodes[j] == new_branch);
                    if circle {
                        graph.lift_inc(1.0, None);
                        nicht_mehr_weiter = true;
                    } else {
                        start_nodes[ui + 1] = new_branch;
                        plan_erfolgreich = goal_set.contains(&new_branch);
                        if !plan_erfolgreich {
                            for &gid in goal_list {
                                if graph.look_for_in(gid, new_branch, loc_sit).0 >= 0 {
                                    plan_erfolgreich = true;
                                    break;
                                }
                            }
                        }
                        if expect_pain(graph, new_branch) {
                            nicht_mehr_weiter = true;
                            plan_erfolgreich = false;
                            triggered_fear = true;
                        }
                        graph.lift_inc(2.0, None);
                    }
                } else {
                    nicht_mehr_weiter = true;
                }
            }

            if plan_erfolgreich {
                let steps = (0..=ui).map(|idx| chosen_prot[idx]).collect();
                return PlanResult {
                    steps,
                    triggered_fear,
                    dead_ends,
                    elapsed_age: graph.age - start_age,
                };
            }

            if ui >= capped_depth.saturating_sub(1) || nicht_mehr_weiter {
                graph.lift_inc(1.0, None);
                build_actors = false;
            } else {
                i += 1;
                build_actors = true;
            }
        } else {
            build_actors = false;
            i -= 1;
            graph.lift_inc(1.0, None);
            if i < 0 {
                break;
            }
        }
    }

    PlanResult {
        steps: Vec::new(),
        triggered_fear,
        dead_ends,
        elapsed_age: graph.age - start_age,
    }
}

/// `ManipUncertainty` (`UStrukturen.Pas` L1568-1606).
pub fn manip_uncertainty(graph: &mut PsiGraph, neuron: NeuronId) -> f64 {
    let n_manipul = graph.mani_actors.len();
    if n_manipul == 0 {
        return 0.0;
    }
    let mut tried: HashSet<NeuronId> = HashSet::new();
    let super_list: Vec<NeuronId> = graph.neurons[neuron as usize].axons[AxonType::Sur as usize]
        .iter()
        .map(|s| s.target)
        .collect();

    for super_n in super_list {
        graph.lift_inc(1.0, Some(super_n));
        if graph.junction(neuron, super_n, AxonType::Sur).is_some() {
            if let Some(por_n) = graph.first_target(super_n, AxonType::Por) {
                graph.lift_inc(1.0, Some(por_n));
                if graph.junction(super_n, por_n, AxonType::Por).is_some() {
                    if let Some(sub_por) = graph.first_target(por_n, AxonType::Sub) {
                        graph.lift_inc(1.0, Some(sub_por));
                        if graph.junction(por_n, sub_por, AxonType::Sub).is_some()
                            && graph.mani_actors.contains(&sub_por)
                            && !tried.contains(&sub_por)
                        {
                            graph.lift_inc(3.0, Some(sub_por));
                            tried.insert(sub_por);
                        }
                    }
                }
            }
        }
    }

    if !tried.is_empty() {
        (1.0 - (tried.len() as f64) / (n_manipul as f64)).max(0.0)
    } else {
        1.0
    }
}

/// `RemSpecSuccOp` (`UStrukturen.Pas` L2018-2068): operators previously changing `sit`.
pub fn rem_spec_succ_op(
    graph: &mut PsiGraph,
    sit: NeuronId,
    res_lev_yes: bool,
) -> (Vec<NeuronId>, Vec<NeuronId>) {
    graph.lift_inc(1.0, Some(graph.prefront[1]));
    let mut ops: Vec<NeuronId> = Vec::new();
    let mut pain_list: Vec<NeuronId> = Vec::new();
    let sur_list: Vec<NeuronId> = graph.neurons[sit as usize].axons[AxonType::Sur as usize]
        .iter()
        .map(|s| s.target)
        .collect();

    for prot_n in sur_list {
        graph.lift_inc(1.0, None);
        let fan_ok = if res_lev_yes {
            graph.rng.gen::<f64>() < graph.resolution_level
        } else {
            true
        };
        if graph.junction(sit, prot_n, AxonType::Sur).is_some() && fan_ok {
            graph.lift_inc(1.0, None);
            if let Some(nei) = graph.first_target(prot_n, AxonType::Por) {
                if graph.junction(prot_n, nei, AxonType::Por).is_some() {
                    graph.lift_inc(1.0, None);
                    if let Some(nej) = graph.first_target(nei, AxonType::Sub) {
                        if graph.junction(nei, nej, AxonType::Sub).is_some() {
                            graph.lift_inc(3.0, None);
                            if let Some(nek) = graph.first_target(nei, AxonType::Por) {
                                if let Some(nel) = graph.first_target(nek, AxonType::Sub) {
                                    if graph.junction(nei, nek, AxonType::Por).is_some()
                                        && graph.junction(nek, nel, AxonType::Sub).is_some()
                                        && !ops.contains(&nej)
                                        && nel != sit
                                        && (graph.mani_actors.contains(&nej)
                                            || graph.loco_actors.contains(&nej))
                                    {
                                        ops.insert(0, nej);
                                        if expect_pain(graph, nel) && !pain_list.contains(&nel) {
                                            pain_list.push(nel);
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    (ops, pain_list)
}

/// `RemGenSuccOp` (`UStrukturen.Pas` L2071-2119).
pub fn rem_gen_succ_op(graph: &mut PsiGraph, mani: bool) -> (Vec<NeuronId>, Vec<NeuronId>) {
    let mut ops: Vec<NeuronId> = Vec::new();
    let mut pain_list: Vec<NeuronId> = Vec::new();
    let Some(mut nei) = graph.kzg[0].current else {
        return (ops, pain_list);
    };
    let mut guard = 0usize;

    while guard < 512 {
        guard += 1;
        let Some(nej) = graph.first_target(nei, AxonType::Ret) else {
            break;
        };
        graph.lift_inc(1.0, None);
        let fan_ok = graph.rng.gen::<f64>() < graph.resolution_level;
        if graph.junction(nei, nej, AxonType::Ret).is_none() || !fan_ok {
            break;
        }
        graph.lift_inc(1.0, None);
        if let Some(aktor) = graph.first_target(nej, AxonType::Sub) {
            let in_group = if mani {
                graph.mani_actors.contains(&aktor)
            } else {
                graph.loco_actors.contains(&aktor)
            };
            if in_group {
                graph.lift_inc(3.0, None);
                let ne_in = graph
                    .first_target(nej, AxonType::Ret)
                    .and_then(|p| graph.first_target(p, AxonType::Sub));
                let ne_out = graph
                    .first_target(nej, AxonType::Por)
                    .and_then(|p| graph.first_target(p, AxonType::Sub));
                if let (Some(inp), Some(outp)) = (ne_in, ne_out) {
                    if inp != outp {
                        graph.lift_inc(4.0, None);
                        if !ops.contains(&aktor) {
                            ops.insert(0, aktor);
                        }
                        if expect_pain(graph, outp) && !pain_list.contains(&aktor) {
                            pain_list.push(aktor);
                        }
                    }
                }
            }
        }
        nei = nej;
    }
    (ops, pain_list)
}

/// `RemNotYetAppliedTo` (`UStrukturen.Pas` L1829-1868).
pub fn rem_not_yet_applied_to(graph: &mut PsiGraph, mani: bool, sit: NeuronId) -> Vec<NeuronId> {
    let mut l_akt: Vec<NeuronId> = if mani {
        graph.mani_actors.clone()
    } else {
        graph.loco_actors.clone()
    };
    graph.lift_inc(1.0, Some(graph.prefront[3]));
    let sur_list: Vec<NeuronId> = graph.neurons[sit as usize].axons[AxonType::Sur as usize]
        .iter()
        .map(|s| s.target)
        .collect();

    for prot_n in sur_list {
        graph.lift_inc(1.0, None);
        let fan1 = graph.rng.gen::<f64>() < graph.resolution_level;
        if graph.junction(sit, prot_n, AxonType::Sur).is_some() && fan1 {
            graph.lift_inc(1.0, None);
            if let Some(nei) = graph.first_target(prot_n, AxonType::Por) {
                let fan2 = graph.rng.gen::<f64>() < graph.resolution_level;
                if graph.junction(prot_n, nei, AxonType::Por).is_some() && fan2 {
                    graph.lift_inc(1.0, None);
                    if let Some(nej) = graph.first_target(nei, AxonType::Sub) {
                        if graph.junction(nei, nej, AxonType::Sub).is_some() {
                            graph.lift_inc(3.0, None);
                            l_akt.retain(|&x| x != nej);
                        }
                    }
                }
            }
        }
    }
    l_akt
}

/// `ListeConsumAktionen` (`UStrukturen.Pas` L1957-2014).
pub fn liste_consum_aktionen(
    graph: &mut PsiGraph,
    sit_or_obj: NeuronId,
    motiv_idx: usize,
    res_lev_yes: bool,
) -> (Vec<NeuronId>, Vec<NeuronId>) {
    let mut l_akt: Vec<NeuronId> = Vec::new();
    let mut pain_list: Vec<NeuronId> = Vec::new();
    if motiv_idx == 0 || motiv_idx >= graph.bed_in.len() {
        return (l_akt, pain_list);
    }
    let bed_id = graph.bed_in[motiv_idx];
    if graph.neurons[sit_or_obj as usize].axons[AxonType::ToSatis as usize].is_empty() {
        return (l_akt, pain_list);
    }

    graph.lift_inc(1.0, Some(graph.prefront[2]));
    let sur_list: Vec<NeuronId> = graph.neurons[sit_or_obj as usize].axons[AxonType::Sur as usize]
        .iter()
        .map(|s| s.target)
        .collect();

    for nep in sur_list {
        graph.lift_inc(1.0, Some(nep));
        let fan_ok = if res_lev_yes {
            graph.rng.gen::<f64>() < graph.resolution_level
        } else {
            true
        };
        if graph.junction(sit_or_obj, nep, AxonType::Sur).is_some() && fan_ok {
            if graph.connected(sit_or_obj, bed_id, AxonType::ToSatis).is_some() {
                graph.lift_inc(1.0, Some(bed_id));
                if graph.junction(sit_or_obj, bed_id, AxonType::ToSatis).is_some() {
                    if let Some(nepa) = graph.first_target(nep, AxonType::Por) {
                        graph.lift_inc(1.0, Some(nepa));
                        if graph.junction(nep, nepa, AxonType::Por).is_some() {
                            if let Some(nea) = graph.first_target(nepa, AxonType::Sub) {
                                if graph.junction(nepa, nea, AxonType::Sub).is_some()
                                    && !l_akt.contains(&nea)
                                    && (graph.mani_actors.contains(&nea)
                                        || graph.loco_actors.contains(&nea))
                                {
                                    l_akt.insert(0, nea);
                                    graph.lift_inc(1.0, Some(nea));
                                    if expect_pain(graph, nea) {
                                        pain_list.push(nea);
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    (l_akt, pain_list)
}

/// `EpiKomp` (`UStrukturen.Pas` L2151-2207): epistemic competence `log10(1 + sum(ret weights))`.
pub fn epi_komp(graph: &mut PsiGraph, motiv_idx: usize) -> f64 {
    if motiv_idx == 0 || motiv_idx >= graph.bed_in.len() {
        return 0.0;
    }
    let bed_id = graph.bed_in[motiv_idx];
    let goals: Vec<NeuronId> = graph.neurons[bed_id as usize].axons[AxonType::ToGoal as usize]
        .iter()
        .map(|s| s.target)
        .collect();
    let mut s = 0.0f64;
    let mut already: HashSet<NeuronId> = HashSet::new();

    for np_ziel in goals {
        graph.lift_inc(1.0, None);
        if graph.junction(bed_id, np_ziel, AxonType::ToGoal).is_some() {
            // Inspect `Sur` protocol occurrences and direct `Ret` links leading to `np_ziel`
            if let Some(ret_syn) = graph.first_synapse(np_ziel, AxonType::Ret).cloned() {
                graph.lift_inc(1.0, None);
                let np_ret = ret_syn.target;
                let w = ret_syn.weight;
                let faktor = if graph.neurons[np_ret as usize].category == NeuronCategory::Protocol {
                    if let Some(n_akt) = graph.first_target(np_ret, AxonType::Sub) {
                        graph.lift_inc(1.0, None);
                        if graph.junction(np_ret, n_akt, AxonType::Sub).is_some()
                            && !already.contains(&n_akt)
                        {
                            already.insert(n_akt);
                            0.4
                        } else {
                            0.0
                        }
                    } else {
                        0.0
                    }
                } else {
                    0.2
                };
                s += w * faktor;
            }
            // Also count protocol episodes where an operator produced `np_ziel` (`Sur` -> `Ret`)
            let sur_prots: Vec<NeuronId> = graph.neurons[np_ziel as usize].axons
                [AxonType::Sur as usize]
                .iter()
                .take(16)
                .map(|syn| syn.target)
                .collect();
            for p_node in sur_prots {
                if graph.neurons[p_node as usize].category != NeuronCategory::Protocol {
                    continue;
                }
                if let Some(ret_syn) = graph.first_synapse(p_node, AxonType::Ret).cloned() {
                    let mot_p = ret_syn.target;
                    let w = ret_syn.weight;
                    if let Some(n_akt) = graph.first_target(mot_p, AxonType::Sub) {
                        if graph.all_actors.contains(&n_akt) && !already.contains(&n_akt) {
                            if graph.junction(mot_p, n_akt, AxonType::Sub).is_some() {
                                already.insert(n_akt);
                                s += w * 0.4;
                            }
                        }
                    }
                }
            }
        }
    }
    (1.0 + s).log10().min(graph.max_weight)
}

/// Direction angle helper (`WinkelWert` in `UStrukturen.Pas` L765-780).
pub fn dir_angle(loco_name: &str) -> f64 {
    let d = loco_name.strip_prefix('l').unwrap_or(loco_name);
    match d {
        "N" => 0.5 * PI,
        "NO" => 0.25 * PI,
        "O" => 0.0,
        "SO" => 1.75 * PI,
        "S" => 1.5 * PI,
        "SW" => 1.25 * PI,
        "W" => PI,
        "NW" => 0.75 * PI,
        _ => 0.0,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::graph::NeuronCategory;

    #[test]
    fn association_and_planning_find_protocol_path() {
        let mut g = PsiGraph::new(7);
        g.register_mani_actors(&["Schütteln".to_string(), "Nehmen".to_string()]);
        let sit_a = g.create_neuron("SitA", NeuronCategory::Sensory);
        let sit_b = g.create_neuron("SitB", NeuronCategory::Sensory);
        let act_n = *g.by_name.get("lN").unwrap();

        let pf = g.protokoll_faktor;
        g.new_prot(0);
        g.protocoll(0, sit_a, 'P', pf, [0, 0, 0, 0]);
        g.protocoll(0, act_n, 'P', pf, [0, 0, 0, 0]);
        g.protocoll(0, sit_b, 'P', pf, [0, 0, 0, 0]);

        // Forward association from SitA to goal [SitB]
        let assoc = association(&mut g, sit_a, sit_a, AxonType::Por, &[sit_b], 10.0, (0, 0));
        assert!(!assoc.pairs.is_empty(), "Forward association must recall SitA -> lN -> SitB");

        // Planning from SitA to goal [SitB]
        let plan = planen(&mut g, sit_a, 5, &[sit_b], (0, 0));
        assert_eq!(plan.steps.len(), 1, "Planner must construct 1-step locomotion plan");
    }
}
