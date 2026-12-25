//! What to remove: painted areas, their settings, undo, and the masks that are made from the paint.
//!
//! `refine` repeats `cleanframe.masks.refine` (which uses OpenCV) so that the picture on screen is what the AI
//! receives. `tests/masks.rs` compares the two pixel by pixel.

use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use std::sync::Arc;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub struct Rect {
    pub x: usize,
    pub y: usize,
    pub w: usize,
    pub h: usize,
}

impl Rect {
    pub fn empty(&self) -> bool {
        self.w == 0 || self.h == 0
    }

    pub fn from_corners(x0: f32, y0: f32, x1: f32, y1: f32, w: usize, h: usize) -> Self {
        let (a, b) = ((x0.floor().max(0.0) as usize).min(w), (y0.floor().max(0.0) as usize).min(h));
        let (c, d) = ((x1.ceil().max(0.0) as usize).min(w), (y1.ceil().max(0.0) as usize).min(h));
        Self { x: a, y: b, w: c.saturating_sub(a), h: d.saturating_sub(b) }
    }

    pub fn grow(&self, by: usize, w: usize, h: usize) -> Self {
        if self.empty() {
            return *self;
        }
        let (x, y) = (self.x.saturating_sub(by), self.y.saturating_sub(by));
        Self { x, y, w: (self.x + self.w + by).min(w) - x, h: (self.y + self.h + by).min(h) - y }
    }

    pub fn union(&self, o: &Self) -> Self {
        if self.empty() {
            return *o;
        }
        if o.empty() {
            return *self;
        }
        let (x, y) = (self.x.min(o.x), self.y.min(o.y));
        Self { x, y, w: (self.x + self.w).max(o.x + o.w) - x, h: (self.y + self.h).max(o.y + o.h) - y }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Settings {
    pub backend: String,
    pub expand: i32,
    pub feather: i32,
    pub context: f64,
    pub window: i32,
}

impl Settings {
    /// The same defaults as the current app: halos around text grow with the picture.
    pub fn for_height(h: usize) -> Self {
        let round = |v: f64| v.round_ties_even() as i32;
        Self {
            backend: "propainter".into(),
            expand: round(h as f64 / 270.0).max(2),
            feather: round(h as f64 / 360.0).max(1),
            context: 1.0,
            window: 0,
        }
    }

    pub fn precision(&self) -> Self {
        Self { expand: 1, feather: 1, context: 1.0, window: 0, ..self.clone() }
    }

    /// How far the masks can reach beyond the paint.
    pub fn reach(&self) -> usize {
        self.expand.unsigned_abs() as usize + self.feather.max(0) as usize + 3
    }
}

#[derive(Clone, Debug)]
pub struct Area {
    pub id: String,
    pub name: String,
    pub start: usize,
    pub stop: usize,
    pub enabled: bool,
    pub visible: bool,
    pub locked: bool,
    pub settings: Option<Settings>,
    /// One byte per video pixel, 0 or 255.
    pub paint: Vec<u8>,
    /// A rectangle that holds all paint. May be larger than needed after erasing.
    pub bounds: Rect,
    /// Changes whenever the paint does.
    pub stamp: u64,
}

impl Area {
    pub fn is_empty(&self) -> bool {
        self.bounds.empty()
    }

    pub fn active(&self, i: usize) -> bool {
        self.enabled && self.start <= i && i < self.stop
    }

    /// Makes `bounds` fit exactly.
    pub fn tighten(&mut self, w: usize) {
        let b = self.bounds;
        let row = |y: usize| &self.paint[y * w + b.x..y * w + b.x + b.w];
        let rows: Vec<usize> = (b.y..b.y + b.h).filter(|&y| row(y).iter().any(|&v| v > 0)).collect();
        let (Some(&top), Some(&low)) = (rows.first(), rows.last()) else {
            self.bounds = Rect::default();
            return;
        };
        let left = rows.iter().filter_map(|&y| row(y).iter().position(|&v| v > 0)).min().unwrap_or(0);
        let right = rows.iter().filter_map(|&y| row(y).iter().rposition(|&v| v > 0)).max().unwrap_or(0);
        self.bounds = Rect { x: b.x + left, y: top, w: right - left + 1, h: low - top + 1 };
    }

    pub fn count(&self, w: usize) -> usize {
        let b = self.bounds;
        (b.y..b.y + b.h).map(|y| self.paint[y * w + b.x..y * w + b.x + b.w].iter().filter(|&&v| v > 0).count()).sum()
    }
}

/// An area without its bitmap, and the painted stretches of every row.
#[derive(Clone)]
struct Saved {
    area: Area,
    runs: Arc<Vec<(u32, u32, u32)>>,
}

#[derive(Clone)]
struct Snapshot {
    label: &'static str,
    areas: Vec<Saved>,
    current: usize,
    defaults: Settings,
}

pub struct Document {
    pub w: usize,
    pub h: usize,
    pub frames: usize,
    pub areas: Vec<Area>,
    pub current: usize,
    pub defaults: Settings,
    /// Pixels that must stay as they are. Shown and painted only: the backend does not know them yet.
    pub protect: Vec<u8>,
    pub protect_used: bool,
    undo: Vec<Snapshot>,
    redo: Vec<Snapshot>,
    packed: Vec<(u64, Arc<Vec<(u32, u32, u32)>>)>,
    stamps: u64,
}

pub fn new_id() -> String {
    use std::hash::{BuildHasher, Hasher};
    let part = || std::collections::hash_map::RandomState::new().build_hasher().finish();
    format!("{:016x}{:016x}", part(), part())
}

impl Document {
    const LIMIT: usize = 100;

    pub fn new(w: usize, h: usize, frames: usize) -> Self {
        let mut doc = Self {
            w,
            h,
            frames,
            areas: vec![],
            current: 0,
            defaults: Settings::for_height(h),
            protect: vec![0; w * h],
            protect_used: false,
            undo: vec![],
            redo: vec![],
            packed: vec![],
            stamps: 0,
        };
        doc.push_area();
        doc
    }

    pub fn area(&self) -> &Area {
        &self.areas[self.current]
    }

    pub fn area_mut(&mut self) -> &mut Area {
        let n = self.current;
        &mut self.areas[n]
    }

    pub fn settings(&self, n: usize) -> &Settings {
        self.areas[n].settings.as_ref().unwrap_or(&self.defaults)
    }

    fn stamp(&mut self) -> u64 {
        self.stamps += 1;
        self.stamps
    }

    fn push_area(&mut self) {
        let name = (1..).map(|n| format!("Area {n}")).find(|n| self.areas.iter().all(|a| a.name != *n));
        let stamp = self.stamp();
        self.areas.push(Area {
            id: new_id()[..12].into(),
            name: name.unwrap_or_default(),
            start: 0,
            stop: self.frames,
            enabled: true,
            visible: true,
            locked: false,
            settings: None,
            paint: vec![0; self.w * self.h],
            bounds: Rect::default(),
            stamp,
        });
        self.current = self.areas.len() - 1;
    }

    pub fn replace(&mut self, areas: Vec<Area>, current: usize, defaults: Settings) {
        self.areas = areas;
        for n in 0..self.areas.len() {
            self.areas[n].stamp = self.stamp();
            self.areas[n].bounds = Rect { x: 0, y: 0, w: self.w, h: self.h };
            let w = self.w;
            self.areas[n].tighten(w);
        }
        if self.areas.is_empty() {
            self.push_area();
        }
        self.current = current.min(self.areas.len() - 1);
        self.defaults = defaults;
        self.undo.clear();
        self.redo.clear();
    }

    // -- changes. Every one can be undone.
    pub fn add(&mut self) {
        self.checkpoint("Add area");
        self.push_area();
    }

    pub fn duplicate(&mut self) {
        self.checkpoint("Duplicate area");
        let mut copy = self.area().clone();
        copy.id = new_id()[..12].into();
        copy.name = format!("{} copy", copy.name);
        copy.locked = false;
        self.areas.insert(self.current + 1, copy);
        self.current += 1;
    }

    pub fn delete(&mut self) {
        self.checkpoint("Delete area");
        self.areas.remove(self.current);
        if self.areas.is_empty() {
            self.push_area();
        }
        self.current = self.current.min(self.areas.len() - 1);
    }

    /// Two areas with the same paint, one before frame `at` and one from there on.
    pub fn split(&mut self, at: usize) -> bool {
        if !(self.area().start < at && at < self.area().stop) {
            return false;
        }
        self.checkpoint("Split range");
        let mut second = self.area().clone();
        second.id = new_id()[..12].into();
        second.name = format!("{} (2)", second.name);
        second.start = at;
        self.area_mut().stop = at;
        self.areas.insert(self.current + 1, second);
        true
    }

    pub fn set_range(&mut self, start: usize, stop: usize) {
        let start = start.min(self.frames - 1);
        let stop = stop.clamp(start + 1, self.frames);
        let a = self.area_mut();
        (a.start, a.stop) = (start, stop);
    }

    // -- painting. Coordinates are continuous: pixel 0 reaches from 0.0 to 1.0.
    fn target(&mut self, protect: bool) -> &mut Vec<u8> {
        if protect { &mut self.protect } else { &mut self.areas[self.current].paint }
    }

    fn painted(&mut self, r: Rect, protect: bool, erase: bool) -> Rect {
        if protect {
            self.protect_used |= !erase;
        } else {
            let stamp = self.stamp();
            let a = self.area_mut();
            a.stamp = stamp;
            if !erase {
                a.bounds = a.bounds.union(&r);
            }
        }
        r
    }

    /// A line with round ends. A pixel is painted if its middle is inside, and at least one always is.
    pub fn stroke(&mut self, a: (f32, f32), b: (f32, f32), diameter: f32, erase: bool, protect: bool) -> Rect {
        let r = diameter / 2.0;
        let (w, h) = (self.w, self.h);
        let area = Rect::from_corners(a.0.min(b.0) - r - 1.0, a.1.min(b.1) - r - 1.0, a.0.max(b.0) + r + 1.0,
                                      a.1.max(b.1) + r + 1.0, w, h);
        let value = if erase { 0 } else { 255 };
        let (dx, dy) = (b.0 - a.0, b.1 - a.1);
        let length = dx * dx + dy * dy;
        let reach = r.max(0.5) * r.max(0.5);
        let map = self.target(protect);
        for y in area.y..area.y + area.h {
            let row = &mut map[y * w + area.x..y * w + area.x + area.w];
            let py = y as f32 + 0.5 - a.1;
            for (k, v) in row.iter_mut().enumerate() {
                let px = (area.x + k) as f32 + 0.5 - a.0;
                let t = if length > 0.0 { ((px * dx + py * dy) / length).clamp(0.0, 1.0) } else { 0.0 };
                let (ex, ey) = (px - t * dx, py - t * dy);
                if ex * ex + ey * ey <= reach {
                    *v = value;
                }
            }
        }
        if diameter <= 1.5 {
            for p in [a, b] {
                if p.0 >= 0.0 && p.1 >= 0.0 && (p.0 as usize) < w && (p.1 as usize) < h {
                    map[p.1 as usize * w + p.0 as usize] = value;
                }
            }
        }
        self.painted(area, protect, erase)
    }

    /// The inside of a closed outline.
    pub fn polygon(&mut self, points: &[(f32, f32)], erase: bool, protect: bool) -> Rect {
        if points.len() < 3 {
            return Rect::default();
        }
        let low = |v: f32, p: f32| v.min(p);
        let high = |v: f32, p: f32| v.max(p);
        let (x0, x1) = points.iter().fold((f32::MAX, f32::MIN), |v, p| (low(v.0, p.0), high(v.1, p.0)));
        let (y0, y1) = points.iter().fold((f32::MAX, f32::MIN), |v, p| (low(v.0, p.1), high(v.1, p.1)));
        let (w, h) = (self.w, self.h);
        let area = Rect::from_corners(x0, y0, x1, y1, w, h);
        let value = if erase { 0 } else { 255 };
        let map = self.target(protect);
        let mut hits = Vec::new();
        for y in area.y..area.y + area.h {
            let line = y as f32 + 0.5;
            hits.clear();
            for k in 0..points.len() {
                let (a, b) = (points[k], points[(k + 1) % points.len()]);
                if (a.1 <= line) != (b.1 <= line) {
                    hits.push(a.0 + (line - a.1) / (b.1 - a.1) * (b.0 - a.0));
                }
            }
            hits.sort_by(f32::total_cmp);
            for pair in hits.chunks_exact(2) {
                let (from, to) = ((pair[0] - 0.5).ceil().max(0.0) as usize, (pair[1] - 0.5).ceil().max(0.0) as usize);
                let (from, to) = (from.min(w), to.min(w));
                map[y * w + from..y * w + to.max(from)].fill(value);
            }
        }
        self.painted(area, protect, erase)
    }

    /// Replaces the paint of the selected area.
    pub fn put(&mut self, paint: Vec<u8>) {
        self.checkpoint("Paint");
        let stamp = self.stamp();
        let (w, h) = (self.w, self.h);
        let a = self.area_mut();
        a.paint = paint;
        a.stamp = stamp;
        a.bounds = Rect { x: 0, y: 0, w, h };
        a.tighten(w);
    }

    pub fn clear(&mut self) {
        self.checkpoint("Clear paint");
        let stamp = self.stamp();
        let a = self.area_mut();
        a.paint.fill(0);
        a.bounds = Rect::default();
        a.stamp = stamp;
    }

    // -- undo
    fn snapshot(&mut self, label: &'static str) -> Snapshot {
        let mut packed = Vec::with_capacity(self.areas.len());
        let areas = self
            .areas
            .iter()
            .map(|a| {
                let runs = match self.packed.iter().find(|p| p.0 == a.stamp) {
                    Some(p) => p.1.clone(),
                    None => Arc::new(pack(a, self.w)),
                };
                packed.push((a.stamp, runs.clone()));
                let light = Area { paint: vec![], name: a.name.clone(), id: a.id.clone(), settings: a.settings.clone(), ..*a };
                Saved { area: light, runs }
            })
            .collect();
        self.packed = packed;
        Snapshot { label, areas, current: self.current, defaults: self.defaults.clone() }
    }

    /// Call before a change.
    pub fn checkpoint(&mut self, label: &'static str) {
        let s = self.snapshot(label);
        self.undo.push(s);
        if self.undo.len() > Self::LIMIT {
            self.undo.remove(0);
        }
        self.redo.clear();
    }

    /// Forget the last checkpoint, because nothing changed after all.
    pub fn uncheck(&mut self) {
        self.undo.pop();
    }

    pub fn undo_label(&self, redo: bool) -> Option<&'static str> {
        (if redo { &self.redo } else { &self.undo }).last().map(|s| s.label)
    }

    /// The locked area that this step would change, if any.
    pub fn blocked(&self, redo: bool) -> Option<String> {
        let then = (if redo { &self.redo } else { &self.undo }).last()?;
        self.areas
            .iter()
            .find(|a| {
                a.locked
                    && !then.areas.iter().any(|s| {
                        s.area.id == a.id && (s.area.stamp, s.area.start, s.area.stop) == (a.stamp, a.start, a.stop)
                    })
            })
            .map(|a| a.name.clone())
    }

    pub fn step(&mut self, redo: bool) -> bool {
        let Some(then) = (if redo { &mut self.redo } else { &mut self.undo }).pop() else { return false };
        let now = self.snapshot(then.label);
        (if redo { &mut self.undo } else { &mut self.redo }).push(now);
        let mut old = std::mem::take(&mut self.areas);
        for s in then.areas {
            let mut a = s.area;
            if let Some(k) = old.iter().position(|o| o.id == a.id) {
                let mut o = old.swap_remove(k);
                // Undo is for what gets removed. Names, visibility and locks stay as they are.
                (a.name, a.visible, a.locked) = (o.name, o.visible, o.locked);
                if o.locked {
                    a.settings = o.settings;
                }
                if o.stamp == a.stamp {
                    a.paint = std::mem::take(&mut o.paint);
                }
            }
            if a.paint.is_empty() {
                a.paint = vec![0; self.w * self.h];
                for &(y, from, to) in s.runs.iter() {
                    a.paint[y as usize * self.w + from as usize..y as usize * self.w + to as usize].fill(255);
                }
            }
            self.areas.push(a);
        }
        self.current = then.current.min(self.areas.len() - 1);
        self.defaults = then.defaults;
        true
    }
}

fn pack(a: &Area, w: usize) -> Vec<(u32, u32, u32)> {
    let mut out = Vec::new();
    let b = a.bounds;
    for y in b.y..b.y + b.h {
        let row = &a.paint[y * w + b.x..y * w + b.x + b.w];
        let mut x = 0;
        while let Some(from) = row[x..].iter().position(|&v| v > 0) {
            let from = x + from;
            let to = row[from..].iter().position(|&v| v == 0).map_or(row.len(), |n| from + n);
            out.push((y as u32, (b.x + from) as u32, (b.x + to) as u32));
            x = to;
        }
    }
    out
}

// -- from paint to the masks the AI and the blending use

/// Half the width of an elliptic kernel in each of its rows, as `cv2.getStructuringElement` makes it.
fn ellipse(r: usize) -> Vec<usize> {
    let f = r as f64;
    (0..=2 * r)
        .map(|i| {
            let dy = i as f64 - f;
            (f * ((f * f - dy * dy) / (f * f)).sqrt()).round_ties_even() as usize
        })
        .collect()
}

/// Every pixel within the kernel of a set one. Outside the picture counts as not set.
fn dilate(m: &[u8], w: usize, h: usize, r: usize) -> Vec<u8> {
    if r == 0 {
        return m.to_vec();
    }
    // Distance to the nearest set pixel of the same row, then the best row of the kernel.
    let mut near = vec![255u8; w * h];
    near.par_chunks_mut(w).zip(m.par_chunks(w)).for_each(|(near, row)| {
        let mut d = 255u8;
        for (n, &v) in near.iter_mut().zip(row) {
            d = if v > 0 { 0 } else { d.saturating_add(1) };
            *n = d;
        }
        d = 255;
        for (n, &v) in near.iter_mut().zip(row).rev() {
            d = if v > 0 { 0 } else { d.saturating_add(1) };
            *n = (*n).min(d);
        }
    });
    let kernel = ellipse(r);
    let mut out = vec![0u8; w * h];
    out.par_chunks_mut(w).enumerate().for_each(|(y, out)| {
        for (k, &half) in kernel.iter().enumerate() {
            let Some(from) = (y + k).checked_sub(r).filter(|&v| v < h) else { continue };
            for (o, &n) in out.iter_mut().zip(&near[from * w..(from + 1) * w]) {
                *o |= u8::from(n <= half as u8);
            }
        }
    });
    out
}

/// The opposite, for shrinking. The picture's border erodes too, as in the backend.
fn erode(m: &[u8], w: usize, h: usize, r: usize) -> Vec<u8> {
    let (pw, ph) = (w + 2 * r, h + 2 * r);
    let mut outside = vec![1u8; pw * ph];
    for y in 0..h {
        for x in 0..w {
            outside[(y + r) * pw + x + r] = u8::from(m[y * w + x] == 0);
        }
    }
    let grown = dilate(&outside, pw, ph, r);
    (0..w * h).map(|i| u8::from(grown[(i / w + r) * pw + i % w + r] == 0)).collect()
}

/// `cv2.distanceTransform(..., DIST_L2, 5)`, which is an approximation, as far as `limit` pixels.
fn distance(core: &[u8], w: usize, h: usize) -> Vec<u32> {
    const ONE: u32 = 65536;
    const DIAGONAL: u32 = 91750; // 1.4
    const KNIGHT: u32 = 143976; // 2.1969
    const FAR: u32 = u32::MAX / 4;
    let pw = w + 4;
    let mut d = vec![FAR; pw * (h + 4)];
    for y in 0..h {
        for x in 0..w {
            let i = (y + 2) * pw + x + 2;
            d[i] = if core[y * w + x] > 0 {
                0
            } else {
                (d[i - 1] + ONE)
                    .min(d[i - pw] + ONE)
                    .min(d[i - pw - 1].min(d[i - pw + 1]) + DIAGONAL)
                    .min(d[i - pw - 2].min(d[i - pw + 2]).min(d[i - 2 * pw - 1]).min(d[i - 2 * pw + 1]) + KNIGHT)
                    .min(FAR)
            };
        }
    }
    for y in (0..h).rev() {
        for x in (0..w).rev() {
            let i = (y + 2) * pw + x + 2;
            if d[i] > 0 {
                d[i] = d[i]
                    .min(d[i + 1] + ONE)
                    .min(d[i + pw] + ONE)
                    .min(d[i + pw - 1].min(d[i + pw + 1]) + DIAGONAL)
                    .min(d[i + pw - 2].min(d[i + pw + 2]).min(d[i + 2 * pw - 1]).min(d[i + 2 * pw + 1]) + KNIGHT);
            }
        }
    }
    (0..w * h).map(|i| d[(i / w + 2) * pw + i % w + 2]).collect()
}

/// The masks for one rectangle of the video.
pub struct Refined {
    pub at: Rect,
    /// The painted area after expanding or shrinking: replaced completely.
    pub core: Vec<u8>,
    /// Everything the AI invents.
    pub hole: Vec<u8>,
    /// How strongly the new picture is blended in.
    pub alpha: Vec<f32>,
}

/// `at` is what to work out. Pixels around it are looked at as far as they matter, so the result does not depend on
/// how the picture is divided.
pub fn refine(paint: &[u8], w: usize, h: usize, at: Rect, expand: i32, feather: i32) -> Refined {
    let reach = expand.unsigned_abs() as usize + feather.max(0) as usize + 3;
    let o = at.grow(reach, w, h);
    let mut part = Vec::with_capacity(o.w * o.h);
    for y in o.y..o.y + o.h {
        part.extend(paint[y * w + o.x..y * w + o.x + o.w].iter().map(|&v| u8::from(v > 127)));
    }
    let r = expand.unsigned_abs() as usize;
    let core = match expand {
        0 => part,
        1.. => dilate(&part, o.w, o.h, r),
        _ => erode(&part, o.w, o.h, r),
    };
    let f = feather.max(0) as usize;
    let hole = dilate(&core, o.w, o.h, f);
    let cut = |v: &[u8]| -> Vec<u8> {
        (0..at.h).flat_map(|y| v[(y + at.y - o.y) * o.w + at.x - o.x..][..at.w].iter().copied()).collect()
    };
    let alpha = if f == 0 {
        cut(&core).iter().map(|&v| v as f32).collect()
    } else {
        let d = distance(&core, o.w, o.h);
        let hole = cut(&hole);
        (0..at.w * at.h)
            .map(|i| {
                let k = (i / at.w + at.y - o.y) * o.w + i % at.w + at.x - o.x;
                if hole[i] == 0 { 0.0 } else { (1.0 - d[k] as f32 / 65536.0 / (f as f32 + 1.0)).clamp(0.0, 1.0) }
            })
            .collect()
    };
    Refined { at, core: cut(&core), hole: cut(&hole), alpha }
}

/// Numbers for the inspector.
#[derive(Clone, Copy, Default, Debug, PartialEq)]
pub struct Effect {
    pub painted: usize,
    pub replaced: usize,
    pub blended: usize,
}

pub fn effect(area: &Area, s: &Settings, w: usize, h: usize) -> Effect {
    if area.is_empty() {
        return Effect::default();
    }
    let r = refine(&area.paint, w, h, area.bounds.grow(s.reach(), w, h), s.expand, s.feather);
    let count = |v: &[u8]| v.iter().filter(|&&v| v > 0).count();
    let (core, hole) = (count(&r.core), count(&r.hole));
    Effect { painted: area.count(w), replaced: core, blended: hole - core }
}
