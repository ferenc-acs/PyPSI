//! Arena-based neural and synaptic graph porting `UStrukturen.Pas` (Psi 4.9.1.200).
//!
//! Replaces Borland Delphi raw pointers (`ToNeuron`, `ToSyn`) with safe `NeuronId` (`u32`)
//! handles, preserving bidirectional `Conter` axons, 4D spatiotemporal coordinates (`TSpat`),
//! stochastic root-quadratic `Decay` and `Junction`, backward reinforcement (`ReInforceRetro`),
//! short-term protocol registers (`KZG[0..7]`), and EEG cortical firing traces (`LiftInc`).

use std::collections::{HashMap, HashSet, VecDeque};
use rand::Rng;
use rand_pcg::Pcg64Mcg;

pub type NeuronId = u32;
pub type Spat = [i32; 4]; // [spatx, spaty, spatz, spatt]

pub const SPAT_X: usize = 0;
pub const SPAT_Y: usize = 1;
pub const SPAT_Z: usize = 2;
pub const SPAT_T: usize = 3;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
#[repr(u8)]
pub enum AxonType {
    Por = 0,
    Ret = 1,
    Sub = 2,
    Sur = 3,
    ToSatis = 4,
    ToGoal = 5,
    ToNeed = 6,
    ToAvers = 7,
    Lan = 8,
    Pic = 9,
}

impl AxonType {
    pub const ALL: [AxonType; 10] = [
        AxonType::Por,
        AxonType::Ret,
        AxonType::Sub,
        AxonType::Sur,
        AxonType::ToSatis,
        AxonType::ToGoal,
        AxonType::ToNeed,
        AxonType::ToAvers,
        AxonType::Lan,
        AxonType::Pic,
    ];

    pub fn from_u8(v: u8) -> Option<Self> {
        match v {
            0 => Some(Self::Por),
            1 => Some(Self::Ret),
            2 => Some(Self::Sub),
            3 => Some(Self::Sur),
            4 => Some(Self::ToSatis),
            5 => Some(Self::ToGoal),
            6 => Some(Self::ToNeed),
            7 => Some(Self::ToAvers),
            8 => Some(Self::Lan),
            9 => Some(Self::Pic),
            _ => None,
        }
    }

    pub fn from_str(s: &str) -> Option<Self> {
        match s.to_ascii_lowercase().as_str() {
            "por" => Some(Self::Por),
            "ret" => Some(Self::Ret),
            "sub" => Some(Self::Sub),
            "sur" => Some(Self::Sur),
            "tosatis" | "satis" => Some(Self::ToSatis),
            "togoal" | "goal" => Some(Self::ToGoal),
            "toneed" | "need" => Some(Self::ToNeed),
            "toavers" | "avers" => Some(Self::ToAvers),
            "lan" => Some(Self::Lan),
            "pic" => Some(Self::Pic),
            _ => None,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Por => "por",
            Self::Ret => "ret",
            Self::Sub => "sub",
            Self::Sur => "sur",
            Self::ToSatis => "toSatis",
            Self::ToGoal => "toGoal",
            Self::ToNeed => "toNeed",
            Self::ToAvers => "toAvers",
            Self::Lan => "Lan",
            Self::Pic => "Pic",
        }
    }

    /// Counter-relation (`Conter` in `UStrukturen.Pas` L993-1006).
    pub fn conter(self) -> Self {
        match self {
            Self::Por => Self::Ret,
            Self::Ret => Self::Por,
            Self::Sub => Self::Sur,
            Self::Sur => Self::Sub,
            Self::ToSatis => Self::ToGoal,
            Self::ToGoal => Self::ToSatis,
            Self::ToNeed => Self::ToAvers,
            Self::ToAvers => Self::ToNeed,
            Self::Lan => Self::Pic,
            Self::Pic => Self::Lan,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
#[repr(u8)]
pub enum NeuronCategory {
    Sensory = 0,
    Motor = 1,
    Need = 2,
    Protocol = 3,
    Control = 4,
    ShortTerm = 5,
}

impl NeuronCategory {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Sensory => "Sensory",
            Self::Motor => "Motor",
            Self::Need => "Need",
            Self::Protocol => "Protocol",
            Self::Control => "Control",
            Self::ShortTerm => "ShortTerm",
        }
    }
}

#[derive(Debug, Clone)]
pub struct Synapse {
    pub target: NeuronId,
    pub weight: f64,
    pub timup: i64,
    pub spat: Spat,
}

#[derive(Debug, Clone)]
pub struct Neuron {
    pub id: NeuronId,
    pub name: String,
    pub label: String,
    pub category: NeuronCategory,
    pub activity: f64,
    pub deleted: bool,
    pub axons: [VecDeque<Synapse>; 10],
}

impl Neuron {
    pub fn new(id: NeuronId, name: String, category: NeuronCategory) -> Self {
        Self {
            id,
            name,
            label: String::new(),
            category,
            activity: -1.0, // -1 indicates default unit activation in UStrukturen.Pas L1446
            deleted: false,
            axons: std::array::from_fn(|_| VecDeque::new()),
        }
    }
}

#[derive(Debug, Clone, Copy)]
pub struct EegEvent {
    pub category: NeuronCategory,
    pub nr: i32,
    pub created_age: i64,
    pub activity: f64,
}

#[derive(Debug, Clone, Copy, Default)]
pub struct KzgState {
    pub neuron_id: NeuronId,
    pub current: Option<NeuronId>,
    pub prev: Option<NeuronId>,
}

pub struct PsiGraph {
    pub neurons: Vec<Neuron>,
    pub by_name: HashMap<String, NeuronId>,
    pub rng: Pcg64Mcg,
    pub age: i64,
    pub realtime: f64,
    pub last_pro_time: i64,
    pub vergessensrate: f64,
    pub protokoll_faktor: f64,
    pub g_verstaerkung: f64,
    pub max_weight: f64,
    pub resolution_level: f64,

    // Naming counters (`NextName` in UStrukturen.Pas L857-879)
    pub last_name: HashMap<char, [u8; 3]>,

    // Standard architectural neuron groups
    pub aras_id: NeuronId,
    pub kzg: [KzgState; 8],
    pub prefront: [NeuronId; 10],
    pub sensor2: [NeuronId; 4], // [Ver2, Hor2, Dia2, Adi2]
    pub bed_in: [NeuronId; 8],  // index 1..=7 corresponds to Hunger..=Affili
    pub aggressio_id: NeuronId,
    pub regressio_id: NeuronId,
    pub loco_actors: Vec<NeuronId>,
    pub mani_actors: Vec<NeuronId>,
    pub approach_actors: Vec<NeuronId>,
    pub all_actors: HashSet<NeuronId>,

    // Cortical EEG firing ring buffer
    pub eeg_enabled: bool,
    pub eeg_events: VecDeque<EegEvent>,
    pub max_eeg_events: usize,
}

impl PsiGraph {
    pub fn new(seed: u64) -> Self {
        let mut g = Self {
            neurons: Vec::with_capacity(4096),
            by_name: HashMap::with_capacity(4096),
            rng: Pcg64Mcg::new(seed as u128),
            age: 0,
            realtime: 0.0,
            last_pro_time: 0,
            vergessensrate: 0.0,
            protokoll_faktor: 1000.0,
            g_verstaerkung: 0.001,
            max_weight: 1.0,
            resolution_level: 0.7,
            last_name: HashMap::new(),
            aras_id: 0,
            kzg: [KzgState::default(); 8],
            prefront: [0; 10],
            sensor2: [0; 4],
            bed_in: [0; 8],
            aggressio_id: 0,
            regressio_id: 0,
            loco_actors: Vec::new(),
            mani_actors: Vec::new(),
            approach_actors: Vec::new(),
            all_actors: HashSet::new(),
            eeg_enabled: true,
            eeg_events: VecDeque::with_capacity(1024),
            max_eeg_events: 1200,
        };
        g.init_standard_neurons();
        g
    }

    fn init_standard_neurons(&mut self) {
        // Initialize naming seeds (`InitPsi` in UStrukturen.Pas L2826-2829)
        self.last_name.insert('T', *b"daa");
        self.last_name.insert('U', *b"gaa");
        self.last_name.insert('V', *b"maa");

        // ARaS
        self.aras_id = self.create_neuron("ARaS", NeuronCategory::Control);
        self.neurons[self.aras_id as usize].activity = 0.0;

        // 4 Hubel-Wiesel line sensors: Ver2, Hor2, Dia2, Adi2 (`UFPsi.pas` L207-213)
        let sen_names = ["Ver2", "Hor2", "Dia2", "Adi2"];
        for (idx, sname) in sen_names.iter().enumerate() {
            let nid = self.create_neuron(sname, NeuronCategory::Sensory);
            self.neurons[nid as usize].label = (*sname).to_string();
            self.sensor2[idx] = nid;
        }

        // Locomotion actors: O, NO, N, NW, W, SW, S, SO (`UStrukturen.Pas` L83, L2750-2765)
        // Note: Delphi prepends each to LocoActor, so final list order is lSO..lO; we preserve all 8.
        let dirs = ["O", "NO", "N", "NW", "W", "SW", "S", "SO"];
        for d in dirs.iter().rev() {
            let name = format!("l{d}");
            let nid = self.create_neuron(&name, NeuronCategory::Motor);
            self.neurons[nid as usize].label = name;
            self.loco_actors.push(nid);
            self.all_actors.insert(nid);
        }

        // Approach / Retreat actors (`AAgg`, `AReg`)
        self.aggressio_id = self.create_neuron("AAgg", NeuronCategory::Motor);
        self.neurons[self.aggressio_id as usize].label = "Aggression".to_string();
        self.regressio_id = self.create_neuron("AReg", NeuronCategory::Motor);
        self.neurons[self.regressio_id as usize].label = "Regression".to_string();
        self.approach_actors.push(self.regressio_id);
        self.approach_actors.push(self.aggressio_id);
        self.all_actors.insert(self.aggressio_id);
        self.all_actors.insert(self.regressio_id);

        // Need indicator neurons (`BedIn[hunger..affili]`, indices 1..=7)
        let motives = [
            "nilMotiv0",
            "Hunger1",
            "Durst2",
            "Nukleo3",
            "Schaden4",
            "Bestimmtheit5",
            "Kompetenz6",
            "Affiliation7",
        ];
        for (idx, mname) in motives.iter().enumerate() {
            let nid = self.create_neuron(mname, NeuronCategory::Need);
            self.neurons[nid as usize].activity = 0.0;
            self.neurons[nid as usize].label = (*mname).to_string();
            self.bed_in[idx] = nid;
        }

        // Short-term memory heads (`ShortTerm0..7`)
        for i in 0..8 {
            let name = format!("ShortTerm{i}");
            let nid = self.create_neuron(&name, NeuronCategory::ShortTerm);
            self.kzg[i] = KzgState {
                neuron_id: nid,
                current: None,
                prev: None,
            };
        }

        // Prefrontal control neurons (`Control0..9`)
        for i in 0..10 {
            let name = format!("Control{i}");
            self.prefront[i] = self.create_neuron(&name, NeuronCategory::Control);
        }
    }

    pub fn register_mani_actors(&mut self, names: &[String]) -> Vec<NeuronId> {
        self.mani_actors.clear();
        let mut out = Vec::with_capacity(names.len());
        // Delphi prepends in OnManipulationen; we keep exact order and register in all_actors
        for name in names.iter().rev() {
            let nid = if let Some(&existing) = self.by_name.get(name) {
                existing
            } else {
                let id = self.create_neuron(name, NeuronCategory::Motor);
                self.neurons[id as usize].label = name.clone();
                id
            };
            self.mani_actors.push(nid);
            self.all_actors.insert(nid);
            out.push(nid);
        }
        out
    }

    pub fn create_neuron(&mut self, name: &str, category: NeuronCategory) -> NeuronId {
        let id = self.neurons.len() as NeuronId;
        let neuron = Neuron::new(id, name.to_string(), category);
        self.neurons.push(neuron);
        if !name.is_empty() {
            self.by_name.insert(name.to_string(), id);
        }
        id
    }

    /// Generates sequential 3-letter identifiers (`aaa`, `aab`, ..., `zzz`, then rolls with numeric suffix if exhausted)
    /// matching `NextName` in `UStrukturen.Pas` L857-879.
    pub fn next_name(&mut self, name_typ: char, layer: usize) -> String {
        let key = if name_typ == 'S' {
            char::from_u32(('S' as u32) + (layer.saturating_sub(1) as u32)).unwrap_or('S')
        } else {
            name_typ
        };

        if let Some(arr) = self.last_name.get_mut(&key) {
            let mut ok = false;
            for j in (0..3).rev() {
                if arr[j] < b'z' {
                    arr[j] += 1;
                    for k in (j + 1)..3 {
                        arr[k] = b'a';
                    }
                    ok = true;
                    break;
                }
            }
            if ok {
                return String::from_utf8_lossy(arr).into_owned();
            } else {
                // Safe fallback beyond 17,576 neurons per layer (prevents Delphi name collisions on 1.5M-age runs)
                return format!("z{:04x}", self.neurons.len() & 0xffff);
            }
        } else {
            let init = *b"aaa";
            self.last_name.insert(key, init);
            "aaa".to_string()
        }
    }

    pub fn set_label(&mut self, nid: NeuronId, label: &str) {
        if let Some(n) = self.neurons.get_mut(nid as usize) {
            n.label = label.to_string();
        }
    }

    pub fn get_label(&self, nid: NeuronId) -> &str {
        self.neurons
            .get(nid as usize)
            .map(|n| {
                if n.label.is_empty() {
                    n.name.as_str()
                } else {
                    n.label.as_str()
                }
            })
            .unwrap_or("~~~")
    }

    /// `LiftInc` (`UStrukturen.Pas` L695-763): increments simulation clock and logs EEG neuron spike.
    pub fn lift_inc(&mut self, inc: f64, eeg_neuron: Option<NeuronId>) {
        self.realtime += inc;
        let t = self.realtime.trunc() as i64;
        self.realtime -= t as f64;
        self.age += t;

        if !self.eeg_enabled {
            return;
        }
        if let Some(nid) = eeg_neuron {
            let (cat, name) = match self.neurons.get(nid as usize) {
                Some(n) if !n.deleted => (n.category, n.name.clone()),
                _ => return,
            };
            let nr = self.compute_eeg_nr(cat, &name);
            if self.eeg_events.len() >= self.max_eeg_events {
                self.eeg_events.pop_front();
            }
            self.eeg_events.push_back(EegEvent {
                category: cat,
                nr,
                created_age: self.age,
                activity: 1.0,
            });
        }
    }

    fn compute_eeg_nr(&mut self, cat: NeuronCategory, name: &str) -> i32 {
        let bytes = name.as_bytes();
        match cat {
            NeuronCategory::Sensory | NeuronCategory::Protocol => {
                let mut ii: i32 = 0;
                for (idx, &b) in bytes.iter().enumerate().skip(1).take(3) {
                    let c = b.to_ascii_lowercase().saturating_sub(b'a') as i32;
                    let pow = 26_i32.pow((3_usize.saturating_sub(idx)) as u32);
                    ii = ii.saturating_add(c.saturating_mul(pow));
                }
                ii = ii.abs() % 9900;
                ii + self.rng.gen_range(0..10)
            }
            NeuronCategory::Motor => {
                let mut ii: i32 = 0;
                for &b in bytes.iter().take(3) {
                    ii = ii.wrapping_mul(26).wrapping_add((b.to_ascii_lowercase() % 26) as i32);
                }
                ii.abs() % 17
            }
            NeuronCategory::Need | NeuronCategory::Control | NeuronCategory::ShortTerm => {
                bytes
                    .last()
                    .and_then(|b| (*b as char).to_digit(10))
                    .unwrap_or(1) as i32
            }
        }
    }

    pub fn drain_eeg_events(&mut self) -> Vec<EegEvent> {
        self.eeg_events.drain(..).collect()
    }

    pub fn connected(&self, na: NeuronId, nb: NeuronId, axi: AxonType) -> Option<usize> {
        let n = self.neurons.get(na as usize)?;
        if n.deleted {
            return None;
        }
        n.axons[axi as usize].iter().position(|s| s.target == nb)
    }

    pub fn connect_von_nach(
        &mut self,
        na: NeuronId,
        nb: NeuronId,
        axi: AxonType,
        staerke: f64,
        spati: Spat,
    ) {
        if self.connected(na, nb, axi).is_some() {
            return;
        }
        let w = staerke.clamp(0.0, self.max_weight);
        let timup = self.age;
        if let Some(n) = self.neurons.get_mut(na as usize) {
            n.axons[axi as usize].push_front(Synapse {
                target: nb,
                weight: w,
                timup,
                spat: spati,
            });
        }
    }

    /// Bidirectional `Connect` (`UStrukturen.Pas` L1124-1132).
    pub fn connect(
        &mut self,
        nii: NeuronId,
        njj: NeuronId,
        axi: AxonType,
        staerke: f64,
        mut spati: Spat,
    ) {
        spati[SPAT_Z] = 0;
        spati[SPAT_T] = self.age as i32;
        self.connect_von_nach(nii, njj, axi, staerke, spati);
        let conter_axi = axi.conter();
        let neg_spat = [-spati[0], -spati[1], -spati[2], -spati[3]];
        self.connect_von_nach(njj, nii, conter_axi, staerke, neg_spat);
    }

    pub fn disconnect(&mut self, na: NeuronId, nb: NeuronId, axi: AxonType) {
        if let Some(n) = self.neurons.get_mut(na as usize) {
            n.axons[axi as usize].retain(|s| s.target != nb);
        }
    }

    /// `DisposeNeuron` (`UStrukturen.Pas` L538-555): removes reverse references and marks deleted.
    pub fn dispose_neuron(&mut self, this: NeuronId) {
        let mut peers: Vec<(NeuronId, AxonType)> = Vec::new();
        if let Some(n) = self.neurons.get_mut(this as usize) {
            if n.deleted {
                return;
            }
            for axi in AxonType::ALL {
                let c_axi = axi.conter();
                for syn in n.axons[axi as usize].drain(..) {
                    peers.push((syn.target, c_axi));
                }
            }
            n.deleted = true;
        }
        for (that, c_axi) in peers {
            self.disconnect(that, this, c_axi);
        }
    }

    /// Root-quadratic `Decay` (`UStrukturen.Pas` L1030-1042).
    pub fn decay_synapse(&mut self, na: NeuronId, syn_idx: usize, axi: AxonType) -> f64 {
        let age = self.age;
        let v_rate = self.vergessensrate;
        let rnd: f64 = self.rng.gen();
        if let Some(syn) = self
            .neurons
            .get_mut(na as usize)
            .and_then(|n| n.axons[axi as usize].get_mut(syn_idx))
        {
            let ii = (age - syn.timup).max(0) as f64;
            let mut r = (syn.weight * syn.weight).min(1.0);
            r -= rnd * ii * v_rate;
            if r < 0.0 {
                r = 0.0;
            }
            syn.weight = r.sqrt();
            syn.timup = age;
            syn.weight
        } else {
            0.0
        }
    }

    /// Stochastic `Junction` check + quadratic strengthening (`UStrukturen.Pas` L1049-1082).
    pub fn junction(&mut self, in_id: NeuronId, out_id: NeuronId, axi: AxonType) -> Option<f64> {
        let idx = self.connected(in_id, out_id, axi)?;
        let decayed_w = self.decay_synapse(in_id, idx, axi);
        let rnd: f64 = self.rng.gen();
        if rnd < decayed_w {
            let gv = self.g_verstaerkung;
            let max_w = self.max_weight;
            let syn = &mut self.neurons[in_id as usize].axons[axi as usize][idx];
            syn.weight = (syn.weight.sqrt() + gv).powi(2).min(max_w);
            Some(syn.weight)
        } else {
            None
        }
    }

    /// Bidirectional `ReInforce` (`UStrukturen.Pas` L1137-1153).
    pub fn reinforce(
        &mut self,
        n1: NeuronId,
        n2: NeuronId,
        axi: AxonType,
        reinforcement: f64,
    ) {
        let max_w = self.max_weight;
        if let Some(idx) = self.connected(n1, n2, axi) {
            self.decay_synapse(n1, idx, axi);
            let syn = &mut self.neurons[n1 as usize].axons[axi as usize][idx];
            syn.weight = (syn.weight.sqrt() + reinforcement).powi(2).min(max_w);
        }
        let c_axi = axi.conter();
        if let Some(idx) = self.connected(n2, n1, c_axi) {
            self.decay_synapse(n2, idx, c_axi);
            let syn = &mut self.neurons[n2 as usize].axons[c_axi as usize][idx];
            syn.weight = (syn.weight.sqrt() + reinforcement).powi(2).min(max_w);
        }
    }

    /// `ReInforceRetro` (`UStrukturen.Pas` L1536-1556): backward reinforcement cascade with `-0.03` decay.
    pub fn reinforce_retro(&mut self, last_prot: NeuronId, impuls: f64) {
        let mut connect_list: VecDeque<NeuronId> = VecDeque::new();
        let mut n_act = Some(last_prot);
        let mut r = impuls;
        let mut guard = 0usize;

        while let Some(curr) = n_act {
            if r <= 0.0 || guard > 512 {
                break;
            }
            guard += 1;

            let is_prot = self.neurons[curr as usize].category == NeuronCategory::Protocol;
            let sub_target = self.first_target(curr, AxonType::Sub);
            let (ni_opt, dir) = if let Some(sub_id) = sub_target {
                let lat_dir = if is_prot { AxonType::Ret } else { AxonType::Por };
                if let Some(lat_id) = self.first_target(curr, lat_dir) {
                    if !connect_list.contains(&lat_id) {
                        connect_list.push_front(lat_id);
                    }
                }
                (Some(sub_id), AxonType::Sub)
            } else if let Some(popped) = connect_list.pop_front() {
                let d = if self.neurons[popped as usize].category == NeuronCategory::Protocol {
                    AxonType::Ret
                } else {
                    AxonType::Por
                };
                (Some(popped), d)
            } else {
                (None, AxonType::Sub)
            };

            if let Some(ni) = ni_opt {
                let parent = if dir != AxonType::Sub {
                    self.first_target(ni, dir.conter()).unwrap_or(curr)
                } else {
                    curr
                };
                self.reinforce(parent, ni, dir, r);
                r -= 0.03;
                n_act = Some(ni);
            } else {
                n_act = None;
            }
        }
    }

    pub fn first_target(&self, nid: NeuronId, axi: AxonType) -> Option<NeuronId> {
        self.neurons
            .get(nid as usize)
            .and_then(|n| n.axons[axi as usize].front().map(|s| s.target))
    }

    pub fn first_synapse(&self, nid: NeuronId, axi: AxonType) -> Option<&Synapse> {
        self.neurons
            .get(nid as usize)
            .and_then(|n| n.axons[axi as usize].front())
    }

    /// `NewProt` (`UStrukturen.Pas` L1559-1564).
    pub fn new_prot(&mut self, kzg_nr: usize) {
        if let Some(k) = self.kzg.get_mut(kzg_nr) {
            k.current = None;
            k.prev = None;
            let knid = k.neuron_id;
            for axi in [AxonType::Por, AxonType::Ret, AxonType::Sub] {
                self.neurons[knid as usize].axons[axi as usize].clear();
            }
        }
    }

    /// `Protocoll` + `GenProtEl` (`UStrukturen.Pas` L1609-1638, L1750-1771).
    pub fn protocoll(
        &mut self,
        kzg_nr: usize,
        protocollandum: NeuronId,
        protokoll_art: char,
        staerke: f64,
        mut spati: Spat,
    ) -> NeuronId {
        let reinforcement = self.g_verstaerkung * staerke;
        let ante = self.kzg[kzg_nr].current;
        self.kzg[kzg_nr].prev = ante;
        let kzg_nid = self.kzg[kzg_nr].neuron_id;
        if ante.is_some() {
            self.lift_inc(1.0, Some(kzg_nid));
        }

        let suffix = self.next_name(protokoll_art, kzg_nr);
        let name = format!("{protokoll_art}{suffix}");
        let cat = if protokoll_art == 'S' {
            NeuronCategory::Sensory
        } else {
            NeuronCategory::Protocol
        };
        let neu_prot = self.create_neuron(&name, cat);

        if let Some(ante_id) = ante {
            spati[SPAT_T] = (self.age - self.last_pro_time) as i32;
            self.last_pro_time = self.age;
            self.connect(ante_id, neu_prot, AxonType::Por, reinforcement, spati);
        }
        self.connect(neu_prot, protocollandum, AxonType::Sub, reinforcement, spati);
        self.lift_inc(1.0, Some(neu_prot));

        self.kzg[kzg_nr].current = Some(neu_prot);
        // Mirror current/prev on ShortTerm neuron so NetMon starting at ShortTerm0 works identically to Delphi
        self.neurons[kzg_nid as usize].axons[AxonType::Sub as usize].clear();
        self.neurons[kzg_nid as usize].axons[AxonType::Sub as usize].push_front(Synapse {
            target: neu_prot,
            weight: 1.0,
            timup: self.age,
            spat: spati,
        });
        if let Some(ante_id) = ante {
            self.neurons[kzg_nid as usize].axons[AxonType::Ret as usize].clear();
            self.neurons[kzg_nid as usize].axons[AxonType::Ret as usize].push_front(Synapse {
                target: ante_id,
                weight: 1.0,
                timup: self.age,
                spat: [0, 0, 0, 0],
            });
        }
        neu_prot
    }

    pub fn spat_add(a: Spat, b: Spat) -> Spat {
        [a[0] + b[0], a[1] + b[1], a[2], a[3]]
    }

    /// `Kopf` (`UStrukturen.Pas` L1476-1493): walks `Ret` chain to the head neuron of a schema.
    pub fn kopf(&self, prot: NeuronId) -> (NeuronId, Spat) {
        let mut ni = prot;
        let mut locus = [0, 0, 0, 0];
        let mut guard = 0usize;
        while let Some(syn) = self.first_synapse(ni, AxonType::Ret) {
            if guard > 2048 {
                break;
            }
            guard += 1;
            locus = Self::spat_add(locus, syn.spat);
            ni = syn.target;
        }
        (ni, locus)
    }

    /// `CountParts` (`UPercept.Pas` L388-400).
    pub fn count_parts(&self, schema_kopf: NeuronId) -> usize {
        let mut cur = Some(schema_kopf);
        let mut count = 0usize;
        while let Some(nid) = cur {
            if count > 4096 {
                break;
            }
            count += 1;
            cur = self.first_target(nid, AxonType::Por);
        }
        count
    }

    /// `LineDetector` (`UStrukturen.Pas` L815-821).
    pub fn is_line_detector(&self, schema_neuron: NeuronId) -> bool {
        if let Some(sub_id) = self.first_target(schema_neuron, AxonType::Sub) {
            self.sensor2.contains(&sub_id)
        } else {
            false
        }
    }

    /// `SchemaGravity` (`UStrukturen.Pas` L1675-1701).
    pub fn schema_gravity(&self, schema_kopf: NeuronId) -> (i32, i32) {
        let mut cur = Some(schema_kopf);
        let mut px = 0i32;
        let mut py = 0i32;
        let mut sum_x = 0i32;
        let mut sum_y = 0i32;
        let mut n_sub = 1i32;

        while let Some(nid) = cur {
            if n_sub > 4096 {
                break;
            }
            if let Some(syn) = self.first_synapse(nid, AxonType::Por) {
                n_sub += 1;
                px += syn.spat[SPAT_X];
                py += syn.spat[SPAT_Y];
                sum_x += px;
                sum_y += py;
                cur = Some(syn.target);
            } else {
                cur = None;
            }
        }
        (
            ((sum_x as f64) / (n_sub as f64)).round() as i32,
            ((sum_y as f64) / (n_sub as f64)).round() as i32,
        )
    }

    /// `LookForIn` (`UStrukturen.Pas` L1640-1673): finds `n_part` inside `n_sit`, returning `(x, y)` or `(-1, -1)`.
    pub fn look_for_in(
        &mut self,
        n_part: NeuronId,
        n_sit: NeuronId,
        loc_sit: (i32, i32),
    ) -> (i32, i32) {
        self.lift_inc(1.0, Some(self.prefront[0]));
        let mut px = loc_sit.0;
        let mut py = loc_sit.1;
        let mut cur = Some(n_sit);
        let mut guard = 0usize;

        while let Some(ni) = cur {
            if guard > 2048 {
                break;
            }
            guard += 1;
            if let Some(nj) = self.first_target(ni, AxonType::Sub) {
                self.lift_inc(0.5, Some(ni));
                self.lift_inc(0.5, Some(nj));
                if self.junction(ni, nj, AxonType::Sub).is_some() && nj == n_part {
                    return (px, py);
                }
            }
            if let Some(por_syn) = self.first_synapse(ni, AxonType::Por).cloned() {
                self.lift_inc(0.5, Some(por_syn.target));
                px += por_syn.spat[SPAT_X];
                py += por_syn.spat[SPAT_Y];
                cur = Some(por_syn.target);
            } else {
                cur = None;
            }
        }
        (-1, -1)
    }

    /// `GenSitList` (`UStrukturen.Pas` L1401-1431): returns `(sub_schema_id, weight, x, y)` for objects in `sit_id`.
    pub fn gen_sit_list(&self, sit_id: NeuronId, loc_sit: (i32, i32)) -> Vec<(NeuronId, f64, i32, i32)> {
        let mut out = Vec::new();
        let mut ox = loc_sit.0;
        let mut oy = loc_sit.1;
        let mut cur = Some(sit_id);
        let mut guard = 0usize;

        while let Some(ni) = cur {
            if guard > 2048 {
                break;
            }
            guard += 1;
            if let Some(sub_syn) = self.first_synapse(ni, AxonType::Sub) {
                out.insert(0, (sub_syn.target, sub_syn.weight, ox, oy));
            }
            if let Some(por_syn) = self.first_synapse(ni, AxonType::Por) {
                ox += por_syn.spat[SPAT_X];
                oy += por_syn.spat[SPAT_Y];
                cur = Some(por_syn.target);
            } else {
                cur = None;
            }
        }
        out
    }

    /// Reconstructs visual contour line segments `(x1, y1, x2, y2)` for `UFNetMon.pb2Paint` (`UFNetMon.pas` L728-789).
    pub fn reconstruct_schema_lines(&self, root: NeuronId) -> Vec<(i32, i32, i32, i32)> {
        let mut raw_pts: Vec<(&str, i32, i32)> = Vec::new();
        let mut counter = 0usize;

        fn rec<'a>(
            g: &'a PsiGraph,
            nid: NeuronId,
            x: &mut i32,
            y: &mut i32,
            pts: &mut Vec<(&'a str, i32, i32)>,
            counter: &mut usize,
        ) {
            *counter += 1;
            if *counter > 2000 {
                return;
            }
            let Some(n) = g.neurons.get(nid as usize) else {
                return;
            };
            if n.deleted {
                return;
            }
            if let Some(sub_syn) = n.axons[AxonType::Sub as usize].front() {
                let sx = *x;
                let sy = *y;
                rec(g, sub_syn.target, x, y, pts, counter);
                *x = sx;
                *y = sy;
            } else {
                let nm = n.name.as_str();
                if matches!(nm, "Hor2" | "Ver2" | "Dia2" | "Adi2") {
                    pts.push((nm, *x, *y));
                }
            }
            if let Some(por_syn) = n.axons[AxonType::Por as usize].front() {
                *x += por_syn.spat[SPAT_X];
                *y += por_syn.spat[SPAT_Y];
                rec(g, por_syn.target, x, y, pts, counter);
            }
        }

        let (mut x, mut y) = (0, 0);
        rec(self, root, &mut x, &mut y, &mut raw_pts, &mut counter);

        let mut lines = Vec::with_capacity(raw_pts.len() / 2);
        let mut i = 0;
        while i + 1 < raw_pts.len() {
            let (kind, x1, y1) = raw_pts[i];
            let (_, x2_raw, y2_raw) = raw_pts[i + 1];
            let (dx, dy) = match kind {
                "Hor2" => (1, 0),
                "Ver2" => (0, 1),
                "Dia2" => (1, -1),
                "Adi2" => (1, 1),
                _ => (0, 0),
            };
            lines.push((x1, y1, x2_raw + dx, y2_raw + dy));
            i += 2;
        }
        lines
    }
}
