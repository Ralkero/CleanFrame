//! Small pictures of the video for the timeline, made on a thread of their own and kept up to a fixed amount.

use crate::media::{Info, Reader};
use crate::service::Wake;
use crossbeam_channel::{Receiver, unbounded};
use egui::{ColorImage, TextureHandle, TextureOptions};
use std::collections::HashMap;
use std::sync::{Arc, Condvar, Mutex};

const TALL: usize = 108;
const MOST: usize = 480; // About 40 MB for a 16:9 video.

type Wanted = Arc<(Mutex<(Vec<usize>, bool)>, Condvar)>;

pub struct Thumbs {
    pub aspect: f32,
    keys: Vec<usize>,
    wanted: Wanted,
    found: Receiver<(usize, ColorImage)>,
    pictures: HashMap<usize, (TextureHandle, u64)>,
    lost: Vec<usize>,
    tick: u64,
    asked: Vec<usize>,
    pub made: usize,
}

impl Thumbs {
    pub fn new(info: Arc<Info>, wake: Wake) -> Self {
        let (dw, dh) = info.display();
        let aspect = (dw / dh).clamp(0.3, 4.0);
        let wide = ((TALL as f32 * aspect).round() as usize).max(16);
        let wanted: Wanted = Default::default();
        let (to, found) = unbounded();
        let (shared, keys) = (wanted.clone(), info.keys.clone());
        std::thread::spawn(move || {
            let Ok(mut reader) = Reader::new(&info, 4) else { return };
            loop {
                let next = {
                    let mut w = shared.0.lock().unwrap();
                    while w.0.is_empty() && !w.1 {
                        w = shared.1.wait(w).unwrap();
                    }
                    if w.1 {
                        return;
                    }
                    // What can be reached by reading on comes first, or the decoder would jump back and forth.
                    let k = (0..w.0.len()).filter(|&k| reader.ahead(w.0[k])).min_by_key(|&k| w.0[k]).unwrap_or(0);
                    w.0[k]
                };
                let shared2 = shared.clone();
                let got = reader.frame(next, |_| {
                    let w = shared2.0.lock().unwrap();
                    !w.1 && w.0.contains(&next)
                });
                let image = match &got {
                    Ok(None) => continue, // Not wanted any more.
                    Ok(Some(f)) => ColorImage::from_rgba_unmultiplied([wide, TALL], &f.small(&info, wide, TALL)),
                    Err(_) => ColorImage::filled([4, 4], egui::Color32::from_rgb(60, 30, 34)),
                };
                shared.0.lock().unwrap().0.retain(|&w| w != next);
                if to.send((next, image)).is_err() {
                    return;
                }
                wake();
            }
        });
        Self { aspect, keys, wanted, found, pictures: HashMap::new(), lost: vec![], tick: 0, asked: vec![], made: 0 }
    }

    pub fn collect(&mut self, ctx: &egui::Context) {
        while let Ok((i, image)) = self.found.try_recv() {
            self.made += 1;
            self.pictures.insert(i, (ctx.load_texture("thumbnail", image, TextureOptions::LINEAR), self.tick));
        }
        if self.pictures.len() > MOST {
            let mut ages: Vec<(u64, usize)> = self.pictures.iter().map(|(&i, p)| (p.1, i)).collect();
            ages.sort_unstable();
            for (_, i) in &ages[..ages.len() - MOST * 9 / 10] {
                self.pictures.remove(i);
            }
        }
        self.tick += 1;
        self.lost.clear();
    }

    /// The frame to show for `i`: a key frame if one is near enough, because those are found much faster.
    pub fn near(&self, i: usize, tolerance: usize) -> usize {
        let k = self.keys.partition_point(|&k| k <= i);
        [k.checked_sub(1), Some(k)].into_iter().flatten().filter_map(|k| self.keys.get(k).copied())
            .filter(|&k| k.abs_diff(i) <= tolerance).min_by_key(|&k| k.abs_diff(i)).unwrap_or(i)
    }

    /// The picture, or the wish for it.
    pub fn get(&mut self, i: usize, tolerance: usize) -> Option<egui::TextureId> {
        let i = self.near(i, tolerance);
        match self.pictures.get_mut(&i) {
            Some(p) => {
                p.1 = self.tick;
                Some(p.0.id())
            }
            None => {
                self.lost.push(i);
                None
            }
        }
    }

    /// Something to show until the right picture is there. Says which frame it is.
    pub fn stand_in(&self, i: usize, within: usize) -> Option<(usize, egui::TextureId)> {
        let best = self.pictures.keys().min_by_key(|k| k.abs_diff(i)).copied().filter(|k| k.abs_diff(i) <= within)?;
        Some((best, self.pictures[&best].0.id()))
    }

    /// Tells the thread what was missing while drawing. Whatever it still had to do is dropped.
    pub fn request(&mut self, first: Option<usize>) {
        let mut list: Vec<usize> = first.into_iter().collect();
        list.append(&mut self.lost);
        list.dedup();
        if list != self.asked {
            self.wanted.0.lock().unwrap().0 = list.clone();
            self.wanted.1.notify_all();
            self.asked = list;
        }
    }

    pub fn idle(&self) -> bool {
        self.asked.iter().all(|i| self.pictures.contains_key(i))
    }

    pub fn len(&self) -> usize {
        self.pictures.len()
    }
}

impl Drop for Thumbs {
    fn drop(&mut self) {
        self.wanted.0.lock().unwrap().1 = true;
        self.wanted.1.notify_all();
    }
}
