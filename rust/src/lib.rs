//! PyO3 bindings exposing `PsiCoreGraph` (`graph`, `percept`, `search`) to Python (`pypsi._core_rs`).

pub mod graph;
pub mod percept;
pub mod search;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use rand::Rng;

use crate::graph::{AxonType, PsiGraph};
use crate::percept::{run_percept, BinaryGrid};
use crate::search::{
    association, dir_angle, epi_komp, expect_pain, liste_consum_aktionen, manip_uncertainty,
    planen, rem_gen_succ_op, rem_not_yet_applied_to, rem_spec_succ_op,
};

#[pyclass(name = "PsiCoreGraph")]
pub struct PyPsiCoreGraph {
    inner: PsiGraph,
}

#[pymethods]
impl PyPsiCoreGraph {
    #[new]
    #[pyo3(signature = (seed = 2))]
    pub fn new(seed: u64) -> Self {
        Self {
            inner: PsiGraph::new(seed),
        }
    }

    #[getter]
    pub fn age(&self) -> i64 {
        self.inner.age
    }

    #[setter]
    pub fn set_age(&mut self, val: i64) {
        self.inner.age = val.max(0);
    }

    pub fn set_memory_params(
        &mut self,
        vergessensrate: f64,
        protokoll_faktor: f64,
        g_verstaerkung: f64,
    ) {
        self.inner.vergessensrate = vergessensrate.max(0.0);
        self.inner.protokoll_faktor = protokoll_faktor.max(0.0);
        self.inner.g_verstaerkung = g_verstaerkung.max(0.0);
    }

    pub fn get_memory_params(&self) -> (f64, f64, f64) {
        (
            self.inner.vergessensrate,
            self.inner.protokoll_faktor,
            self.inner.g_verstaerkung,
        )
    }

    pub fn set_resolution_level(&mut self, res_lev: f64) {
        self.inner.resolution_level = res_lev.clamp(0.0, 1.0);
    }

    pub fn set_eeg_enabled(&mut self, enabled: bool) {
        self.inner.eeg_enabled = enabled;
    }

    pub fn rand_f64(&mut self) -> f64 {
        self.inner.rng.gen::<f64>()
    }

    pub fn rand_usize(&mut self, upper: usize) -> usize {
        if upper == 0 {
            0
        } else {
            self.inner.rng.gen_range(0..upper)
        }
    }

    pub fn register_mani_actors(&mut self, names: Vec<String>) -> Vec<u32> {
        self.inner.register_mani_actors(&names)
    }

    pub fn get_standard_ids<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let d = PyDict::new(py);
        d.set_item("aras", self.inner.aras_id)?;
        d.set_item("aggressio", self.inner.aggressio_id)?;
        d.set_item("regressio", self.inner.regressio_id)?;
        d.set_item("bed_in", self.inner.bed_in.to_vec())?;
        d.set_item("loco_actors", self.inner.loco_actors.clone())?;
        d.set_item("mani_actors", self.inner.mani_actors.clone())?;
        d.set_item("approach_actors", self.inner.approach_actors.clone())?;
        d.set_item(
            "kzg",
            self.inner
                .kzg
                .iter()
                .map(|k| k.neuron_id)
                .collect::<Vec<u32>>(),
        )?;
        Ok(d)
    }

    pub fn find_by_name(&self, name: &str) -> Option<u32> {
        self.inner.by_name.get(name).copied()
    }

    pub fn neuron_count(&self) -> usize {
        self.inner.neurons.iter().filter(|n| !n.deleted).count()
    }

    pub fn get_neuron_name(&self, nid: u32) -> Option<String> {
        self.inner
            .neurons
            .get(nid as usize)
            .filter(|n| !n.deleted)
            .map(|n| n.name.clone())
    }

    pub fn get_neuron_label(&self, nid: u32) -> String {
        self.inner.get_label(nid).to_string()
    }

    pub fn set_neuron_label(&mut self, nid: u32, label: &str) {
        self.inner.set_label(nid, label);
    }

    pub fn get_neuron_activity(&self, nid: u32) -> f64 {
        self.inner
            .neurons
            .get(nid as usize)
            .map(|n| n.activity)
            .unwrap_or(0.0)
    }

    pub fn set_neuron_activity(&mut self, nid: u32, val: f64) {
        if let Some(n) = self.inner.neurons.get_mut(nid as usize) {
            n.activity = val;
        }
    }

    pub fn lift_inc(&mut self, inc: f64, eeg_neuron: Option<u32>) {
        self.inner.lift_inc(inc, eeg_neuron);
    }

    pub fn drain_eeg_events(&mut self) -> Vec<(String, i32, i64, f64)> {
        self.inner
            .drain_eeg_events()
            .into_iter()
            .map(|ev| (ev.category.as_str().to_string(), ev.nr, ev.created_age, ev.activity))
            .collect()
    }

    pub fn new_prot(&mut self, kzg_nr: usize) {
        self.inner.new_prot(kzg_nr);
    }

    pub fn kzg_current(&self, kzg_nr: usize) -> Option<u32> {
        self.inner.kzg.get(kzg_nr).and_then(|k| k.current)
    }

    #[pyo3(signature = (kzg_nr, protocollandum, protokoll_art = "P", staerke = None, spat = (0, 0, 0, 0)))]
    pub fn protocoll(
        &mut self,
        kzg_nr: usize,
        protocollandum: u32,
        protokoll_art: &str,
        staerke: Option<f64>,
        spat: (i32, i32, i32, i32),
    ) -> u32 {
        let art = protokoll_art.chars().next().unwrap_or('P');
        let st = staerke.unwrap_or(self.inner.protokoll_faktor);
        self.inner
            .protocoll(kzg_nr, protocollandum, art, st, [spat.0, spat.1, spat.2, spat.3])
    }

    #[pyo3(signature = (na, nb, axon, staerke = 1.0, spat = (0, 0, 0, 0)))]
    pub fn connect(
        &mut self,
        na: u32,
        nb: u32,
        axon: &str,
        staerke: f64,
        spat: (i32, i32, i32, i32),
    ) -> PyResult<()> {
        let axi = AxonType::from_str(axon)
            .ok_or_else(|| PyValueError::new_err(format!("Unknown axon: {axon}")))?;
        self.inner
            .connect(na, nb, axi, staerke, [spat.0, spat.1, spat.2, spat.3]);
        Ok(())
    }

    pub fn connected(&self, na: u32, nb: u32, axon: &str) -> PyResult<bool> {
        let axi = AxonType::from_str(axon)
            .ok_or_else(|| PyValueError::new_err(format!("Unknown axon: {axon}")))?;
        Ok(self.inner.connected(na, nb, axi).is_some())
    }

    pub fn junction(&mut self, in_id: u32, out_id: u32, axon: &str) -> PyResult<Option<f64>> {
        let axi = AxonType::from_str(axon)
            .ok_or_else(|| PyValueError::new_err(format!("Unknown axon: {axon}")))?;
        Ok(self.inner.junction(in_id, out_id, axi))
    }

    pub fn reinforce(&mut self, n1: u32, n2: u32, axon: &str, reinforcement: f64) -> PyResult<()> {
        let axi = AxonType::from_str(axon)
            .ok_or_else(|| PyValueError::new_err(format!("Unknown axon: {axon}")))?;
        self.inner.reinforce(n1, n2, axi, reinforcement);
        Ok(())
    }

    pub fn reinforce_retro(&mut self, last_prot: u32, impuls: f64) {
        self.inner.reinforce_retro(last_prot, impuls);
    }

    pub fn first_target(&self, nid: u32, axon: &str) -> PyResult<Option<u32>> {
        let axi = AxonType::from_str(axon)
            .ok_or_else(|| PyValueError::new_err(format!("Unknown axon: {axon}")))?;
        Ok(self.inner.first_target(nid, axi))
    }

    pub fn list_targets(&self, nid: u32, axon: &str) -> PyResult<Vec<(u32, f64, (i32, i32, i32, i32))>> {
        let axi = AxonType::from_str(axon)
            .ok_or_else(|| PyValueError::new_err(format!("Unknown axon: {axon}")))?;
        let Some(n) = self.inner.neurons.get(nid as usize) else {
            return Ok(Vec::new());
        };
        Ok(n.axons[axi as usize]
            .iter()
            .filter(|s| !self.inner.neurons[s.target as usize].deleted)
            .map(|s| (s.target, s.weight, (s.spat[0], s.spat[1], s.spat[2], s.spat[3])))
            .collect())
    }

    pub fn schema_gravity(&self, schema_kopf: u32) -> (i32, i32) {
        self.inner.schema_gravity(schema_kopf)
    }

    pub fn look_for_in(&mut self, n_part: u32, n_sit: u32, loc_sit: (i32, i32)) -> (i32, i32) {
        self.inner.look_for_in(n_part, n_sit, loc_sit)
    }

    pub fn gen_sit_list(&self, sit_id: u32, loc_sit: (i32, i32)) -> Vec<(u32, f64, i32, i32)> {
        self.inner.gen_sit_list(sit_id, loc_sit)
    }

    /// Runs spiral saccadic perception (`UPercept.Pas`).
    #[pyo3(signature = (pixels, width, height, rect, zoom = false, record_saccades = false))]
    pub fn percept<'py>(
        &mut self,
        py: Python<'py>,
        pixels: &[u8],
        width: i32,
        height: i32,
        rect: (i32, i32, i32, i32),
        zoom: bool,
        record_saccades: bool,
    ) -> PyResult<Bound<'py, PyDict>> {
        if (width * height) as usize != pixels.len() {
            return Err(PyValueError::new_err(format!(
                "Pixel buffer length {} != {} * {}",
                pixels.len(),
                width,
                height
            )));
        }
        let grid = BinaryGrid {
            width,
            height,
            data: pixels,
        };
        let res = run_percept(&mut self.inner, &grid, rect, zoom, record_saccades);

        let d = PyDict::new(py);
        d.set_item("schema_id", res.schema_id)?;
        d.set_item("loc_sit", res.loc_sit)?;
        d.set_item("duration_age", res.duration_age)?;
        d.set_item("is_new_situation", res.is_new_situation)?;
        d.set_item("saccades", res.saccades)?;

        let objs = PyList::empty(py);
        for o in res.objects {
            let od = PyDict::new(py);
            od.set_item("schema_id", o.schema_id)?;
            od.set_item("x", o.x)?;
            od.set_item("y", o.y)?;
            od.set_item("gravity_x", o.gravity_x)?;
            od.set_item("gravity_y", o.gravity_y)?;
            od.set_item("is_new", o.is_new)?;
            objs.append(od)?;
        }
        d.set_item("objects", objs)?;
        Ok(d)
    }

    pub fn association<'py>(
        &mut self,
        py: Python<'py>,
        sit_objekt: u32,
        situation: u32,
        direction: &str,
        goal_list: Vec<u32>,
        depth: f64,
        loc_sit: (i32, i32),
    ) -> PyResult<Bound<'py, PyDict>> {
        let dir = AxonType::from_str(direction)
            .ok_or_else(|| PyValueError::new_err(format!("Unknown direction: {direction}")))?;
        let res = association(
            &mut self.inner,
            sit_objekt,
            situation,
            dir,
            &goal_list,
            depth,
            loc_sit,
        );
        let d = PyDict::new(py);
        d.set_item("pairs", res.pairs)?;
        d.set_item("triggered_fear", res.triggered_fear)?;
        d.set_item("elapsed_age", res.elapsed_age)?;
        d.set_item("refutations", res.refutations)?;
        Ok(d)
    }

    pub fn planen<'py>(
        &mut self,
        py: Python<'py>,
        start_sit: u32,
        max_depth: usize,
        goal_list: Vec<u32>,
        loc_sit: (i32, i32),
    ) -> PyResult<Bound<'py, PyDict>> {
        let res = planen(&mut self.inner, start_sit, max_depth, &goal_list, loc_sit);
        let d = PyDict::new(py);
        d.set_item("steps", res.steps)?;
        d.set_item("triggered_fear", res.triggered_fear)?;
        d.set_item("dead_ends", res.dead_ends)?;
        d.set_item("elapsed_age", res.elapsed_age)?;
        Ok(d)
    }

    pub fn manip_uncertainty(&mut self, neuron: u32) -> f64 {
        manip_uncertainty(&mut self.inner, neuron)
    }

    pub fn expect_pain(&mut self, sit: u32) -> bool {
        expect_pain(&mut self.inner, sit)
    }

    pub fn rem_spec_succ_op(&mut self, sit: u32, res_lev_yes: bool) -> (Vec<u32>, Vec<u32>) {
        rem_spec_succ_op(&mut self.inner, sit, res_lev_yes)
    }

    pub fn rem_gen_succ_op(&mut self, mani: bool) -> (Vec<u32>, Vec<u32>) {
        rem_gen_succ_op(&mut self.inner, mani)
    }

    pub fn rem_not_yet_applied_to(&mut self, mani: bool, sit: u32) -> Vec<u32> {
        rem_not_yet_applied_to(&mut self.inner, mani, sit)
    }

    pub fn liste_consum_aktionen(
        &mut self,
        sit_or_obj: u32,
        motiv_idx: usize,
        res_lev_yes: bool,
    ) -> (Vec<u32>, Vec<u32>) {
        liste_consum_aktionen(&mut self.inner, sit_or_obj, motiv_idx, res_lev_yes)
    }

    pub fn epi_komp(&mut self, motiv_idx: usize) -> f64 {
        epi_komp(&mut self.inner, motiv_idx)
    }

    pub fn dir_angle(&self, loco_name: &str) -> f64 {
        dir_angle(loco_name)
    }

    /// Returns complete `UFNetMon` inspection payload for `nid`, including reconstructed mental contour lines.
    pub fn inspect_neuron<'py>(
        &self,
        py: Python<'py>,
        nid: u32,
    ) -> PyResult<Option<Bound<'py, PyDict>>> {
        let Some(n) = self.inner.neurons.get(nid as usize) else {
            return Ok(None);
        };
        if n.deleted {
            return Ok(None);
        }
        let d = PyDict::new(py);
        d.set_item("id", n.id)?;
        d.set_item("name", &n.name)?;
        d.set_item("label", self.inner.get_label(nid))?;
        d.set_item("category", n.category.as_str())?;
        d.set_item("activity", n.activity)?;

        let axons_dict = PyDict::new(py);
        for axi in AxonType::ALL {
            let lst = PyList::empty(py);
            for syn in &n.axons[axi as usize] {
                if self.inner.neurons[syn.target as usize].deleted {
                    continue;
                }
                let sd = PyDict::new(py);
                sd.set_item("target", syn.target)?;
                sd.set_item("target_name", &self.inner.neurons[syn.target as usize].name)?;
                sd.set_item("target_label", self.inner.get_label(syn.target))?;
                sd.set_item("weight", syn.weight)?;
                sd.set_item("spat", (syn.spat[0], syn.spat[1], syn.spat[2], syn.spat[3]))?;
                lst.append(sd)?;
            }
            axons_dict.set_item(axi.as_str(), lst)?;
        }
        d.set_item("axons", axons_dict)?;
        d.set_item("mental_lines", self.inner.reconstruct_schema_lines(nid))?;
        Ok(Some(d))
    }

    pub fn search_neurons(&self, query: &str, limit: usize) -> Vec<(u32, String, String, String)> {
        let q = query.trim().to_lowercase();
        self.inner
            .neurons
            .iter()
            .rev()
            .filter(|n| !n.deleted)
            .filter(|n| {
                q.is_empty()
                    || n.name.to_lowercase().contains(&q)
                    || n.label.to_lowercase().contains(&q)
            })
            .take(limit.max(1))
            .map(|n| {
                (
                    n.id,
                    n.name.clone(),
                    self.inner.get_label(n.id).to_string(),
                    n.category.as_str().to_string(),
                )
            })
            .collect()
    }

    /// Checks whether `target_schema` was already approached since the last locomotion (`LookFor` in `UStrukturen.Pas` L1784-1820).
    pub fn already_visited_in_current_sit(&mut self, target_schema: u32) -> bool {
        let Some(mut cur) = self.inner.kzg[0].current else {
            return false;
        };
        let target_label = self.inner.get_label(target_schema).to_string();
        let mut guard = 0usize;
        while guard < 128 {
            guard += 1;
            let Some(sub_id) = self.inner.first_target(cur, AxonType::Sub) else {
                break;
            };
            if self.inner.loco_actors.contains(&sub_id) {
                break;
            }
            if sub_id == target_schema
                || (!target_label.is_empty()
                    && target_label != "~~~"
                    && self.inner.get_label(sub_id) == target_label)
            {
                self.inner.lift_inc(0.5, Some(target_schema));
                return true;
            }
            let Some(prev_p) = self.inner.first_target(cur, AxonType::Ret) else {
                break;
            };
            self.inner.lift_inc(0.5, Some(prev_p));
            if self.inner.junction(cur, prev_p, AxonType::Ret).is_some() {
                cur = prev_p;
            } else {
                break;
            }
        }
        false
    }

    /// `RememberDir` (`UStrukturen.Pas` L2244-2270).
    pub fn remember_dir(&mut self, situation: u32) -> String {
        let dirs = ["O", "NO", "N", "NW", "W", "SW", "S", "SO"];
        let fallback = dirs[self.inner.rng.gen_range(0..dirs.len())];
        let Some(mut p) = self.inner.first_target(situation, AxonType::Sur) else {
            return format!("l{fallback}");
        };
        let mut guard = 0usize;
        while guard < 128 {
            guard += 1;
            let Some(last_p) = self.inner.first_target(p, AxonType::Ret) else {
                break;
            };
            if self.inner.junction(p, last_p, AxonType::Ret).is_none() {
                break;
            }
            if let Some(sub_id) = self.inner.first_target(last_p, AxonType::Sub) {
                if self.inner.loco_actors.contains(&sub_id) {
                    let prev_sit = self
                        .inner
                        .first_target(last_p, AxonType::Ret)
                        .and_then(|pp| self.inner.first_target(pp, AxonType::Sub));
                    if prev_sit != Some(situation) {
                        return self.inner.neurons[sub_id as usize].name.clone();
                    }
                }
            }
            p = last_p;
        }
        format!("l{fallback}")
    }
}

#[pymodule]
fn _core_rs(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", "0.2.0")?;
    m.add_class::<PyPsiCoreGraph>()?;
    Ok(())
}
