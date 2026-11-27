//! Saccadic spiral contour scanning and hypothesis-based perception (`HyPercept`),
//! porting `UPercept.Pas` (Dietrich Dörner & Jürgen Gerdes, Oct 2003).

use std::collections::BTreeSet;
use std::f64::consts::PI;

use crate::graph::{AxonType, NeuronCategory, NeuronId, PsiGraph, Spat, SPAT_X, SPAT_Y};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LineSensor {
    Ver2 = 0, // sensor2[0]
    Hor2 = 1, // sensor2[1]
    Dia2 = 2, // sensor2[2]
    Adi2 = 3, // sensor2[3]
}

impl LineSensor {
    pub fn step(self) -> (i32, i32) {
        match self {
            Self::Hor2 => (1, 0),
            Self::Ver2 => (0, 1),
            Self::Dia2 => (1, -1),
            Self::Adi2 => (1, 1),
        }
    }

    pub fn from_neuron_name(name: &str) -> Option<Self> {
        match name.as_bytes().first().copied()? {
            b'H' => Some(Self::Hor2),
            b'V' => Some(Self::Ver2),
            b'D' => Some(Self::Dia2),
            b'A' => Some(Self::Adi2),
            _ => None,
        }
    }
}

#[derive(Debug, Clone, Copy)]
pub struct ContourLine {
    pub p_li_or_o: (i32, i32),
    pub p_re_or_u: (i32, i32),
    pub kind: LineSensor,
    pub length: f64,
}

pub struct BinaryGrid<'a> {
    pub width: i32,
    pub height: i32,
    pub data: &'a [u8],
}

impl<'a> BinaryGrid<'a> {
    #[inline]
    pub fn is_black(&self, x: i32, y: i32) -> bool {
        if x < 0 || y < 0 || x >= self.width || y >= self.height {
            return false;
        }
        self.data[(y * self.width + x) as usize] != 0
    }
}

#[derive(Debug, Clone)]
pub struct DetectedObjectInfo {
    pub schema_id: NeuronId,
    pub x: i32,
    pub y: i32,
    pub gravity_x: i32,
    pub gravity_y: i32,
    pub is_new: bool,
}

#[derive(Debug, Clone)]
pub struct PerceptResult {
    pub schema_id: Option<NeuronId>,
    pub loc_sit: (i32, i32),
    pub duration_age: i64,
    pub is_new_situation: bool,
    pub objects: Vec<DetectedObjectInfo>,
    /// Sampled saccade & recognition points `(x, y, kind)` where `kind`: 0=spiral scan, 1=new line, 2=recognized line
    pub saccades: Vec<(i32, i32, u8)>,
}

fn dist(a: (i32, i32), b: (i32, i32)) -> f64 {
    let dx = (b.0 - a.0) as f64;
    let dy = (b.1 - a.1) as f64;
    (dx * dx + dy * dy).sqrt()
}

fn winkel(p1: (i32, i32), p2: (i32, i32)) -> f64 {
    let dx = (p2.0 - p1.0) as f64;
    let dy = (p1.1 - p2.1) as f64; // screen y-down -> mathematical y-up angle
    let mut a = dy.atan2(dx);
    if a < 0.0 {
        a += 2.0 * PI;
    }
    a
}

fn winkeldifferenz(a: f64, b: f64) -> f64 {
    let mut d = (a - b).abs() % (2.0 * PI);
    if d > PI {
        d = 2.0 * PI - d;
    }
    d
}

/// `Sensor` (`UPercept.Pas` L297-331).
fn classify_sensor(p1: (i32, i32), p2: (i32, i32)) -> (LineSensor, (i32, i32), (i32, i32)) {
    let (pi, pj) = if p1.0 == p2.0 {
        if p1.1 < p2.1 {
            (p1, p2)
        } else {
            (p2, p1)
        }
    } else if p1.0 > p2.0 {
        (p2, p1)
    } else {
        (p1, p2)
    };

    let kind = if pi.0 < pj.0 {
        if pi.1 == pj.1 {
            LineSensor::Hor2
        } else if pi.1 > pj.1 {
            LineSensor::Dia2
        } else {
            LineSensor::Adi2
        }
    } else {
        LineSensor::Ver2
    };
    (kind, pi, pj)
}

/// `GetLine` (`UPercept.Pas` L336-385).
fn get_line(grid: &BinaryGrid<'_>, kind: LineSensor, loc: (i32, i32)) -> ContourLine {
    let (mut dx, mut dy) = kind.step();
    let mut pp = [(0i32, 0i32); 2];

    for slot in &mut pp {
        let mut xi = loc.0;
        let mut yi = loc.1;
        loop {
            if !grid.is_black(xi, yi) {
                *slot = (xi - dx, yi - dy);
                break;
            }
            xi += dx;
            yi += dy;
        }
        dx = -dx;
        dy = -dy;
    }

    ContourLine {
        p_re_or_u: pp[0],
        p_li_or_o: pp[1],
        kind,
        length: dist(pp[0], pp[1]),
    }
}

/// `Contingencies` (`UPercept.Pas` L201-236).
fn contingencies(grid: &BinaryGrid<'_>, p: (i32, i32)) -> Vec<(i32, i32)> {
    let mut out: Vec<(i32, i32)> = Vec::with_capacity(8);
    for xi in (p.0 - 1)..=(p.0 + 1) {
        for yi in (p.1 - 1)..=(p.1 + 1) {
            if xi == p.0 && yi == p.1 {
                continue;
            }
            if grid.is_black(xi, yi) {
                let contra = (2 * p.0 - xi, 2 * p.1 - yi);
                if !out.contains(&contra) {
                    out.push((xi, yi));
                }
            }
        }
    }
    out
}

/// `FindSideConts` (`UPercept.Pas` L61-95).
fn find_side_conts(grid: &BinaryGrid<'_>, kind: LineSensor, loc: (i32, i32)) -> Vec<(i32, i32)> {
    let (xi, yi) = loc;
    let mut out = Vec::with_capacity(4);
    match kind {
        LineSensor::Hor2 => {
            if grid.is_black(xi, yi - 1) {
                out.push((xi, yi - 1));
            }
            if grid.is_black(xi, yi + 1) {
                out.push((xi, yi + 1));
            }
        }
        LineSensor::Ver2 => {
            if grid.is_black(xi - 1, yi) {
                out.push((xi - 1, yi));
            }
            if grid.is_black(xi + 1, yi) {
                out.push((xi + 1, yi));
            }
        }
        LineSensor::Dia2 => {
            for i in (yi - 1)..=yi {
                if grid.is_black(xi - 1, i) {
                    out.push((xi - 1, i));
                }
            }
            for i in xi..=(xi + 1) {
                if grid.is_black(i, yi + 1) {
                    out.push((i, yi + 1));
                }
            }
        }
        LineSensor::Adi2 => {
            for i in yi..=(yi + 1) {
                if grid.is_black(xi - 1, i) {
                    out.push((xi - 1, i));
                }
            }
            for i in xi..=(xi + 1) {
                if grid.is_black(i, yi - 1) {
                    out.push((i, yi - 1));
                }
            }
        }
    }
    out
}

/// `AddLinePointsTo` (`UPercept.Pas` L100-198).
fn add_line_points_to(
    grid: &BinaryGrid<'_>,
    line: ContourLine,
    linienmuster: &mut BTreeSet<(i32, i32)>,
    anschluss: &mut BTreeSet<(i32, i32)>,
) {
    let (dx, dy) = line.kind.step();
    let (mut xi, mut yi) = line.p_li_or_o;
    let (xo, yo) = line.p_re_or_u;

    let mut end_contins = Vec::with_capacity(8);
    match line.kind {
        LineSensor::Hor2 => {
            for i in (yi - 1)..=(yi + 1) {
                if grid.is_black(xi - 1, i) {
                    end_contins.push((xi - 1, i));
                }
                if grid.is_black(xo + 1, i) {
                    end_contins.push((xo + 1, i));
                }
            }
        }
        LineSensor::Ver2 => {
            for i in (xi - 1)..=(xi + 1) {
                if grid.is_black(i, yi - 1) {
                    end_contins.push((i, yi - 1));
                }
                if grid.is_black(i, yo + 1) {
                    end_contins.push((i, yo + 1));
                }
            }
        }
        LineSensor::Dia2 => {
            if grid.is_black(xi - 1, yi + 1) {
                end_contins.push((xi - 1, yi + 1));
            }
            for i in xo..=(xo + 1) {
                if grid.is_black(i, yo - 1) {
                    end_contins.push((i, yo - 1));
                }
            }
            if grid.is_black(xo + 1, yo) {
                end_contins.push((xo + 1, yo));
            }
        }
        LineSensor::Adi2 => {
            if grid.is_black(xi - 1, yi - 1) {
                end_contins.push((xi - 1, yi - 1));
            }
            for i in yo..=(yo + 1) {
                if grid.is_black(xo + 1, i) {
                    end_contins.push((xo + 1, i));
                }
            }
            if grid.is_black(xo, yo + 1) {
                end_contins.push((xo, yo + 1));
            }
        }
    }

    for pt in end_contins {
        if !linienmuster.contains(&pt) {
            anschluss.insert(pt);
        }
    }

    loop {
        linienmuster.insert((xi, yi));
        anschluss.remove(&(xi, yi));
        for pt in find_side_conts(grid, line.kind, (xi, yi)) {
            if !linienmuster.contains(&pt) {
                anschluss.insert(pt);
            }
        }
        xi += dx;
        yi += dy;
        if xi > xo || (line.kind == LineSensor::Ver2 && yi > yo) {
            break;
        }
    }
}

/// `NextCont` (`UPercept.Pas` L239-294).
fn next_cont(last_line: ContourLine, anschluss: &BTreeSet<(i32, i32)>) -> (i32, i32) {
    let (cont_ang, anti_ang) = match last_line.kind {
        LineSensor::Hor2 => (0.0, PI),
        LineSensor::Ver2 => (0.5 * PI, 1.5 * PI),
        LineSensor::Dia2 => (0.25 * PI, 1.25 * PI),
        LineSensor::Adi2 => (0.75 * PI, 1.75 * PI),
    };
    let ends = [last_line.p_li_or_o, last_line.p_re_or_u];
    let mut best_pt = *anschluss.iter().next().unwrap_or(&(0, 0));
    let mut min_wi = 8.0;
    let mut min_di = 100_000.0;

    for &pp in anschluss.iter() {
        for &ep in &ends {
            let wi = winkel(ep, pp);
            let di = dist(ep, pp);
            if winkeldifferenz(wi, cont_ang) <= min_wi || winkeldifferenz(wi, anti_ang) <= min_wi {
                if di <= min_di {
                    best_pt = pp;
                    min_wi = wi;
                    min_di = di;
                }
            }
        }
    }
    best_pt
}

/// `TraceSchemaLines` (`UPercept.Pas` L404-478).
fn trace_schema_lines(
    graph: &mut PsiGraph,
    grid: &BinaryGrid<'_>,
    schema_kopf: NeuronId,
    dort: Spat,
    linienmuster: &mut BTreeSet<(i32, i32)>,
    anschluss: &mut BTreeSet<(i32, i32)>,
    depth: usize,
) {
    if depth > 64 {
        return;
    }
    let mut akt = Some(schema_kopf);
    let mut locus = dort;
    let mut guard = 0usize;

    while let Some(nid) = akt {
        if guard > 2048 {
            break;
        }
        guard += 1;

        let Some(sub_id) = graph.first_target(nid, AxonType::Sub) else {
            break;
        };

        if graph.sensor2.contains(&sub_id) {
            let sensor_name = graph.neurons[sub_id as usize].name.clone();
            if let (Some(kind), Some(por_syn)) = (
                LineSensor::from_neuron_name(&sensor_name),
                graph.first_synapse(nid, AxonType::Por).cloned(),
            ) {
                let (dx, dy) = kind.step();
                let p_li = (locus[SPAT_X], locus[SPAT_Y]);
                let p_re = (
                    locus[SPAT_X] + por_syn.spat[SPAT_X] + dx,
                    locus[SPAT_Y] + por_syn.spat[SPAT_Y] + dy,
                );
                let act_line = ContourLine {
                    p_li_or_o: p_li,
                    p_re_or_u: p_re,
                    kind,
                    length: dist(p_li, p_re),
                };
                add_line_points_to(grid, act_line, linienmuster, anschluss);
            }
            break;
        } else {
            trace_schema_lines(
                graph,
                grid,
                sub_id,
                locus,
                linienmuster,
                anschluss,
                depth + 1,
            );
            if let Some(por_syn) = graph.first_synapse(nid, AxonType::Por).cloned() {
                graph.lift_inc(0.01, Some(por_syn.target));
                locus = PsiGraph::spat_add(locus, por_syn.spat);
                akt = Some(por_syn.target);
            } else {
                akt = None;
            }
        }
    }
}

/// `CheckSchema` & `IstDa` (`UPercept.Pas` L482-585).
pub fn check_schema(
    graph: &mut PsiGraph,
    grid: &BinaryGrid<'_>,
    schema_kopf: NeuronId,
    dort: Spat,
    skip: Option<NeuronId>,
    skip_spat: Spat,
    saccades: Option<&mut Vec<(i32, i32, u8)>>,
    depth: usize,
) -> bool {
    if depth > 64 {
        return false;
    }
    let mut saccades_opt = saccades;
    let mut akt = schema_kopf;
    let mut locus = dort;
    let mut guard = 0usize;

    loop {
        if guard > 2048 {
            return false;
        }
        guard += 1;

        let ist_da = if graph.is_line_detector(akt) {
            let Some(hw_id) = graph.first_target(akt, AxonType::Sub) else {
                return false;
            };
            let Some(por_syn) = graph.first_synapse(akt, AxonType::Por).cloned() else {
                return false;
            };
            let hw_name = graph.neurons[hw_id as usize].name.clone();
            let Some(kind) = LineSensor::from_neuron_name(&hw_name) else {
                return false;
            };
            let (xi, yi) = kind.step();
            let pa = (locus[SPAT_X], locus[SPAT_Y]);
            let pe = (pa.0 + por_syn.spat[SPAT_X], pa.1 + por_syn.spat[SPAT_Y]);
            let mut pi = pa;
            let mut ok = true;

            loop {
                graph.lift_inc(0.01, Some(akt));
                if !grid.is_black(pi.0, pi.1) {
                    ok = false;
                    break;
                }
                pi.0 += xi;
                pi.1 += yi;
                if pi.0 > pe.0 + xi || (kind == LineSensor::Ver2 && pi.1 > pe.1 + yi) {
                    break;
                }
            }
            ok = ok
                && !grid.is_black(pa.0 - xi, pa.1 - yi)
                && !grid.is_black(pe.0 + 2 * xi, pe.1 + 2 * yi);

            if ok {
                if let Some(sac) = saccades_opt.as_deref_mut() {
                    if sac.len() < 2500 {
                        sac.push((pa.0, pa.1, 2));
                        sac.push((pe.0 + xi, pe.1 + yi, 2));
                    }
                }
            }
            ok
        } else {
            let sub_targets: Vec<NeuronId> = graph.neurons[akt as usize].axons
                [AxonType::Sub as usize]
                .iter()
                .map(|s| s.target)
                .collect();
            let mut sub_ok = false;
            for check_nid in sub_targets {
                graph.lift_inc(0.01, Some(check_nid));
                if skip == Some(check_nid)
                    && locus[SPAT_X] == skip_spat[SPAT_X]
                    && locus[SPAT_Y] == skip_spat[SPAT_Y]
                {
                    sub_ok = true;
                } else {
                    sub_ok = check_schema(
                        graph,
                        grid,
                        check_nid,
                        locus,
                        Some(akt),
                        dort,
                        saccades_opt.as_deref_mut(),
                        depth + 1,
                    );
                }
                if sub_ok {
                    break;
                }
            }
            sub_ok
        };

        if !ist_da {
            return false;
        }

        if !graph.is_line_detector(akt) {
            if let Some(por_syn) = graph.first_synapse(akt, AxonType::Por).cloned() {
                graph.lift_inc(0.1, Some(por_syn.target));
                locus = PsiGraph::spat_add(locus, por_syn.spat);
                akt = por_syn.target;
                continue;
            }
        }
        return true;
    }
}

/// `HyPercept` (`UPercept.Pas` L588-623).
pub fn hypercept(
    graph: &mut PsiGraph,
    grid: &BinaryGrid<'_>,
    sensor: NeuronId,
    dort: Spat,
    gesperrt: Option<NeuronId>,
    mut saccades: Option<&mut Vec<(i32, i32, u8)>>,
) -> Option<(NeuronId, Spat)> {
    let (head, hier) = graph.kopf(sensor);
    let main_loc = PsiGraph::spat_add(dort, hier);
    let sur_targets: Vec<NeuronId> = graph.neurons[head as usize].axons[AxonType::Sur as usize]
        .iter()
        .map(|s| s.target)
        .collect();

    graph.lift_inc(0.1, Some(sensor));

    for sur_target in sur_targets {
        if graph.neurons[sur_target as usize].deleted {
            continue;
        }
        graph.lift_inc(0.1, Some(sur_target));
        let (akt_head, head_hier) = graph.kopf(sur_target);
        if graph.neurons[akt_head as usize].category == NeuronCategory::Protocol {
            continue;
        }
        if Some(akt_head) == gesperrt {
            continue;
        }
        if graph.count_parts(akt_head) > 1 {
            let locus = PsiGraph::spat_add(main_loc, head_hier);
            graph.lift_inc(0.1, Some(akt_head));
            if check_schema(
                graph,
                grid,
                akt_head,
                locus,
                Some(sensor),
                dort,
                saccades.as_deref_mut(),
                0,
            ) {
                return Some((akt_head, locus));
            }
        }
    }
    None
}

/// Full `Percept` procedure (`UPercept.Pas` L694-1072).
pub fn run_percept(
    graph: &mut PsiGraph,
    grid: &BinaryGrid<'_>,
    rect: (i32, i32, i32, i32), // (left, top, right, bottom) inclusive
    zoom: bool,
    record_saccades: bool,
) -> PerceptResult {
    let anf_age = graph.age;
    let mut linienmuster: BTreeSet<(i32, i32)> = BTreeSet::new();
    let mut saccades: Vec<(i32, i32, u8)> = Vec::new();
    let mut detected_objects: Vec<DetectedObjectInfo> = Vec::new();

    graph.new_prot(1);
    let mut last1_spat: Spat = [0, 0, 0, 0];
    let mut last2_spat: Spat;
    let mut first_prot = true;
    let mut loc_sit = (0, 0);

    let (left, top, right, bottom) = rect;
    let start_pt = (
        ((right - left) as f64 / 2.0).round() as i32 + left,
        ((bottom - top) as f64 / 2.0).round() as i32 + top,
    );

    let mut acorner = start_pt;
    let mut ocorner = start_pt;
    let mut n = 1i32;
    let dist_step = 1i32;
    let mut lauffuer_x = false;
    let mut sign = 1i32;
    let mut n_tast = 0i32;
    let mut through = false;
    let mut akt_schema_kopf: Option<NeuronId> = None;

    while !through {
        lauffuer_x = !lauffuer_x;
        if lauffuer_x {
            ocorner.0 = acorner.0 + n * sign * dist_step;
        } else {
            ocorner.1 = acorner.1 + n * sign * dist_step;
            sign = -sign;
            n += 1;
        }

        let (xa, xo) = if ocorner.0 < acorner.0 {
            (ocorner.0, acorner.0)
        } else {
            (acorner.0, ocorner.0)
        };
        let (ya, yo) = if ocorner.1 < acorner.1 {
            (ocorner.1, acorner.1)
        } else {
            (acorner.1, ocorner.1)
        };

        acorner = ocorner;
        let tast = if lauffuer_x {
            ya >= top && ya <= bottom
        } else {
            xa >= left && xa <= right
        };

        if tast {
            n_tast = 0;
        } else {
            n_tast += 1;
            through = n_tast >= 4;
        }

        if tast {
            let x_clamped_a = xa.max(left);
            let x_clamped_o = xo.min(right);
            let y_clamped_a = ya.max(top);
            let y_clamped_o = yo.min(bottom);

            for xi in x_clamped_a..=x_clamped_o {
                for yi in y_clamped_a..=y_clamped_o {
                    if record_saccades && saccades.len() < 2500 && ((xi + yi) % 9 == 0) {
                        saccades.push((xi, yi, 0));
                    }
                    if grid.is_black(xi, yi) && !linienmuster.contains(&(xi, yi)) {
                        let t_points = contingencies(grid, (xi, yi));
                        graph.lift_inc(0.01, None);

                        if !t_points.is_empty() {
                            let mut anfang = true;
                            let mut anschluss: BTreeSet<(i32, i32)> = BTreeSet::new();
                            let mut akt_p = (xi, yi);
                            let mut max_line = ContourLine {
                                p_li_or_o: akt_p,
                                p_re_or_u: akt_p,
                                kind: LineSensor::Hor2,
                                length: 0.0,
                            };

                            graph.new_prot(2);
                            last2_spat = [0, 0, 0, 0];

                            while anfang || !anschluss.is_empty() {
                                if !anfang {
                                    akt_p = next_cont(max_line, &anschluss);
                                    anschluss.remove(&akt_p);
                                }

                                let cur_conts = contingencies(grid, akt_p);
                                if cur_conts.is_empty() {
                                    linienmuster.insert(akt_p);
                                    anfang = false;
                                    continue;
                                }

                                let mut max_len = -1.0;
                                for tp in cur_conts {
                                    let (kind, p_li, _) = classify_sensor(akt_p, tp);
                                    let cand = get_line(grid, kind, p_li);
                                    graph.lift_inc(0.01, None);
                                    if cand.length > max_len {
                                        max_len = cand.length;
                                        max_line = cand;
                                    }
                                }

                                let mut objekt_detected = false;
                                let mut spat: Spat =
                                    [max_line.p_li_or_o.0, max_line.p_li_or_o.1, 0, 0];
                                let mut sen_schem = graph.sensor2[max_line.kind as usize];

                                while let Some((obj_id, obj_spat)) = hypercept(
                                    graph,
                                    grid,
                                    sen_schem,
                                    spat,
                                    akt_schema_kopf,
                                    if record_saccades {
                                        Some(&mut saccades)
                                    } else {
                                        None
                                    },
                                ) {
                                    objekt_detected = true;
                                    sen_schem = obj_id;
                                    spat = obj_spat;
                                }

                                let (prot_objekt, loc_objekt) = if !objekt_detected {
                                    if record_saccades && saccades.len() < 2500 {
                                        saccades.push((max_line.p_li_or_o.0, max_line.p_li_or_o.1, 1));
                                        saccades.push((max_line.p_re_or_u.0, max_line.p_re_or_u.1, 1));
                                    }
                                    add_line_points_to(
                                        grid,
                                        max_line,
                                        &mut linienmuster,
                                        &mut anschluss,
                                    );

                                    let mut dx = max_line.p_re_or_u.0 - max_line.p_li_or_o.0;
                                    if dx > 0 {
                                        dx -= 1;
                                    }
                                    let mut dy = max_line.p_re_or_u.1 - max_line.p_li_or_o.1;
                                    if dy > 0 {
                                        dy -= 1;
                                    } else if dy < 0 {
                                        dy += 1;
                                    }
                                    let line_spat: Spat = [dx, dy, 0, 0];
                                    let sen_nid = graph.sensor2[max_line.kind as usize];
                                    let pf = graph.protokoll_faktor;
                                    graph.new_prot(3);
                                    graph.protocoll(3, sen_nid, 'S', pf, line_spat);
                                    let k3 = graph.protocoll(3, sen_nid, 'S', pf, line_spat);
                                    let (head3, _) = graph.kopf(k3);
                                    (head3, max_line.p_li_or_o)
                                } else {
                                    trace_schema_lines(
                                        graph,
                                        grid,
                                        sen_schem,
                                        spat,
                                        &mut linienmuster,
                                        &mut anschluss,
                                        0,
                                    );
                                    (sen_schem, (spat[SPAT_X], spat[SPAT_Y]))
                                };

                                let lin_spat: Spat = [
                                    loc_objekt.0 - last2_spat[SPAT_X],
                                    loc_objekt.1 - last2_spat[SPAT_Y],
                                    0,
                                    0,
                                ];
                                let pf = graph.protokoll_faktor;
                                let k2_cur = graph.protocoll(2, prot_objekt, 'S', pf, lin_spat);
                                last2_spat[SPAT_X] = loc_objekt.0;
                                last2_spat[SPAT_Y] = loc_objekt.1;

                                if anfang {
                                    akt_schema_kopf = Some(k2_cur);
                                    anfang = false;
                                }
                            } // contour component loop

                            if let Some(k2_last) = graph.kzg[2].current {
                                let (mut prot_objekt, k_spat) = graph.kopf(k2_last);
                                let full_spat = PsiGraph::spat_add(k_spat, last2_spat);
                                let loc_objekt = (full_spat[SPAT_X], full_spat[SPAT_Y]);

                                let is_new = if graph.count_parts(prot_objekt) == 1 {
                                    let unwrapped = graph
                                        .first_target(prot_objekt, AxonType::Sub)
                                        .unwrap_or(prot_objekt);
                                    graph.dispose_neuron(prot_objekt);
                                    prot_objekt = unwrapped;
                                    false
                                } else {
                                    true
                                };

                                let grav = graph.schema_gravity(prot_objekt);
                                detected_objects.push(DetectedObjectInfo {
                                    schema_id: prot_objekt,
                                    x: loc_objekt.0,
                                    y: loc_objekt.1,
                                    gravity_x: grav.0,
                                    gravity_y: grav.1,
                                    is_new,
                                });

                                let lin_spat1: Spat = [
                                    loc_objekt.0 - last1_spat[SPAT_X],
                                    loc_objekt.1 - last1_spat[SPAT_Y],
                                    0,
                                    0,
                                ];
                                let pf = graph.protokoll_faktor;
                                graph.protocoll(1, prot_objekt, 'S', pf, lin_spat1);
                                last1_spat[SPAT_X] = loc_objekt.0;
                                last1_spat[SPAT_Y] = loc_objekt.1;

                                if first_prot {
                                    first_prot = false;
                                    loc_sit = loc_objekt;
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    let mut is_new_situation = false;
    let final_schema = if let Some(k1_last) = graph.kzg[1].current {
        let (mut prot_sit, _) = graph.kopf(k1_last);
        if graph.count_parts(prot_sit) == 1 {
            let unwrapped = graph
                .first_target(prot_sit, AxonType::Sub)
                .unwrap_or(prot_sit);
            graph.dispose_neuron(prot_sit);
            prot_sit = unwrapped;
        } else if !zoom {
            is_new_situation = true;
        }
        Some(prot_sit)
    } else {
        None
    };

    let duration_age = (graph.age - anf_age).max(1);
    PerceptResult {
        schema_id: final_schema,
        loc_sit,
        duration_age,
        is_new_situation,
        objects: detected_objects,
        saccades,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn learns_and_recognizes_translated_shape() {
        let mut graph = PsiGraph::new(42);
        // Draw an L-shaped contour on a 50x50 canvas at (15, 15)
        let mut buf1 = vec![0u8; 50 * 50];
        for x in 15..=24 {
            buf1[24 * 50 + x] = 1;
        }
        for y in 15..=24 {
            buf1[y * 50 + 15] = 1;
        }
        let g1 = BinaryGrid {
            width: 50,
            height: 50,
            data: &buf1,
        };
        let r1 = run_percept(&mut graph, &g1, (0, 0, 49, 49), true, true);
        let s1 = r1.schema_id.expect("should learn new object schema");
        assert_eq!(r1.objects.len(), 1);
        assert!(r1.objects[0].is_new);

        // Translate the exact same L-shape to (25, 10) and re-scan
        let mut buf2 = vec![0u8; 50 * 50];
        for x in 25..=34 {
            buf2[19 * 50 + x] = 1;
        }
        for y in 10..=19 {
            buf2[y * 50 + 25] = 1;
        }
        let g2 = BinaryGrid {
            width: 50,
            height: 50,
            data: &buf2,
        };
        let r2 = run_percept(&mut graph, &g2, (0, 0, 49, 49), true, true);
        let s2 = r2.schema_id.expect("should recognize translated schema");
        assert_eq!(s1, s2, "HyPercept must recognize translated identical contour");
        assert!(!r2.objects[0].is_new);

        // Verify mental image reconstruction for NetMon (`pb2Paint`)
        let lines = graph.reconstruct_schema_lines(s1);
        assert_eq!(lines.len(), 2);
    }
}
