//! Decoding for the screen on a thread of its own, and the clock that says which frame is due.
//!
//! The thread keeps a few frames ready on the graphics card. The window takes the one that is due when it draws, so the
//! rhythm follows the screen and not the decoder. Jumps always serve the newest request and drop older ones.

use crate::blend::blend;
use crate::gpu::{Gpu, Slot};
use crate::media::{Frame, Info, Reader};
use crate::service::{Link, Look, Ticket, Wake};
use crossbeam_channel::{Receiver, Sender, unbounded};
use std::collections::VecDeque;
use std::sync::{Arc, Condvar, Mutex};
use std::time::{Duration, Instant};

const AHEAD: usize = 5; // Frames ready before they are due.
const SLOTS: usize = 9; // Those, the one on screen, and some in flight.
const KEPT: usize = 384 << 20; // Bytes of decoded frames kept for stepping back.

/// A frame ready to draw.
#[derive(Clone)]
pub struct Shown {
    pub index: usize,
    pub slot: Arc<Slot>,
    pub frame: Arc<Frame>,
    pub cleaned: bool,
    pub pending: Vec<String>,
    /// When it is due, in seconds of playing.
    due: f64,
    /// Which request it answers.
    pub ask: u64,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Range {
    pub start: usize,
    pub stop: usize,
}

enum Ask {
    Open(Arc<Info>),
    Seek(usize),
    /// Ranges one after another, from a frame in one of them, and all of it again if wanted.
    Play { from: usize, speed: f64, list: Vec<Range>, again: bool },
}

#[derive(Default)]
struct State {
    open: Option<Arc<Info>>,
    ask: Option<Ask>,
    number: u64,
    ready: VecDeque<Shown>,
    ended: bool,
    quit: bool,
    look: Option<(Arc<Link>, Arc<Look>)>,
    clock: Option<Instant>,
    speed: f64,
}

#[derive(Default, Clone, Copy, Debug)]
pub struct Stats {
    pub shown: u64,
    /// Due, but never on screen, because this computer was too slow.
    pub dropped: u64,
    /// Times when nothing was ready.
    pub stalls: u64,
}

pub struct Player {
    shared: Arc<(Mutex<State>, Condvar)>,
    found: Receiver<Result<Shown, String>>,
    thread: Option<std::thread::JoinHandle<()>>,
    pub stats: Stats,
    playing: bool,
}

impl Player {
    pub fn new(gpu: Arc<Gpu>, wake: Wake) -> Self {
        let shared: Arc<(Mutex<State>, Condvar)> = Default::default();
        let (to, found) = unbounded();
        let work = Work { shared: shared.clone(), gpu, to, wake, slots: vec![], kept: VecDeque::new(), kept_bytes: 0 };
        let thread = std::thread::Builder::new().name("player".into()).spawn(move || work.run()).ok();
        Self { shared, found, thread, stats: Stats::default(), playing: false }
    }

    fn ask(&mut self, ask: Ask) -> u64 {
        let mut s = self.shared.0.lock().unwrap();
        s.ready.clear();
        s.clock = None;
        s.ended = false;
        s.number += 1;
        self.playing = matches!(ask, Ask::Play { .. });
        match ask {
            Ask::Open(info) => {
                s.open = Some(info); // Never lost to a jump that follows.
                s.ask = Some(Ask::Seek(0));
            }
            other => {
                if let Ask::Play { speed, .. } = other {
                    s.speed = speed;
                }
                s.ask = Some(other);
            }
        }
        self.shared.1.notify_all();
        s.number
    }

    pub fn open(&mut self, info: Arc<Info>) -> u64 {
        self.ask(Ask::Open(info))
    }

    pub fn seek(&mut self, i: usize) -> u64 {
        self.ask(Ask::Seek(i))
    }

    pub fn play(&mut self, from: usize, speed: f64, list: Vec<Range>, again: bool) -> u64 {
        self.stats = Stats::default();
        self.ask(Ask::Play { from, speed, list, again })
    }

    pub fn playing(&self) -> bool {
        self.playing
    }

    /// Results to blend in from the next frame on.
    pub fn set_look(&self, look: Option<(Arc<Link>, Arc<Look>)>) {
        self.shared.0.lock().unwrap().look = look;
    }

    /// The newest answer to a jump, or while playing the frame that is due now. Also how long until the next one.
    pub fn poll(&mut self) -> (Option<Result<Shown, String>>, Option<Duration>, bool) {
        let mut newest = None;
        while let Ok(v) = self.found.try_recv() {
            newest = Some(v);
        }
        if !self.playing {
            return (newest, None, false);
        }
        let mut s = self.shared.0.lock().unwrap();
        let s = &mut *s;
        if s.clock.is_none() {
            // Begin once there is a reserve, so the start does not stutter.
            if s.ready.len() >= 3 || (s.ended && !s.ready.is_empty()) {
                s.clock = Some(Instant::now());
            } else {
                let over = s.ended && s.ready.is_empty();
                self.playing = !over;
                return (newest, (!over).then_some(Duration::from_millis(2)), over);
            }
        }
        let clock = s.clock.unwrap_or_else(Instant::now);
        let now = clock.elapsed().as_secs_f64() * s.speed;
        let mut due = None;
        while s.ready.front().is_some_and(|f| f.due <= now + 0.002) {
            if due.is_some() {
                self.stats.dropped += 1;
            }
            due = s.ready.pop_front();
        }
        if due.is_some() {
            self.stats.shown += 1;
            self.shared.1.notify_all();
        }
        let wait = s.ready.front().map(|f| Duration::from_secs_f64(((f.due - now) / s.speed).max(0.0)));
        if s.ready.is_empty() && s.ended {
            self.playing = false;
            return (due.map(Ok).or(newest), None, true);
        }
        (due.map(Ok).or(newest), Some(wait.unwrap_or(Duration::from_millis(2))), false)
    }

    /// Frames waiting on the graphics card.
    pub fn reserve(&self) -> usize {
        self.shared.0.lock().unwrap().ready.len()
    }

    pub fn close(&mut self) {
        self.shared.0.lock().unwrap().quit = true;
        self.shared.1.notify_all();
        if let Some(t) = self.thread.take() {
            _ = t.join();
        }
    }
}

struct Work {
    shared: Arc<(Mutex<State>, Condvar)>,
    gpu: Arc<Gpu>,
    to: Sender<Result<Shown, String>>,
    wake: Wake,
    slots: Vec<Arc<Slot>>,
    kept: VecDeque<Arc<Frame>>,
    kept_bytes: usize,
}

impl Work {
    fn run(mut self) {
        let mut open: Option<(Arc<Info>, Reader)> = None;
        loop {
            let (info, ask, number) = {
                let mut s = self.shared.0.lock().unwrap();
                while s.ask.is_none() && !s.quit {
                    s = self.shared.1.wait(s).unwrap();
                }
                if s.quit {
                    return;
                }
                (s.open.take(), s.ask.take(), s.number)
            };
            if let Some(info) = info {
                self.kept.clear();
                self.kept_bytes = 0;
                self.slots.clear();
                match Reader::new(&info, 0) {
                    Ok(r) => open = Some((info, r)),
                    Err(e) => self.send(Err(e)),
                }
            }
            let Some((info, reader)) = &mut open else { continue };
            let done = match ask {
                Some(Ask::Seek(i)) => self.seek(reader, i.min(info.len() - 1), number),
                Some(Ask::Play { from, speed, list, again }) => {
                    self.play(info, reader, (from, speed), (&list, again), number)
                }
                _ => Ok(()),
            };
            if let Err(e) = done {
                self.send(Err(e));
                self.shared.0.lock().unwrap().ended = true;
            }
        }
    }

    fn send(&self, v: Result<Shown, String>) {
        _ = self.to.send(v);
        (self.wake)();
    }

    fn newer(&self) -> bool {
        let s = self.shared.0.lock().unwrap();
        s.ask.is_some() || s.quit
    }

    fn keep(kept: &mut VecDeque<Arc<Frame>>, bytes: &mut usize, f: &Arc<Frame>) {
        if kept.iter().any(|k| k.index == f.index) {
            return;
        }
        *bytes += f.bytes();
        kept.push_back(f.clone());
        while *bytes > KEPT && kept.len() > 2 {
            if let Some(old) = kept.pop_front() {
                *bytes -= old.bytes();
            }
        }
    }

    fn seek(&mut self, reader: &mut Reader, i: usize, number: u64) -> Result<(), String> {
        let known = self.kept.iter().find(|k| k.index == i).cloned();
        let frame = match known {
            Some(f) => f,
            None => {
                let (shared, kept, bytes) = (self.shared.clone(), &mut self.kept, &mut self.kept_bytes);
                let mut last = None;
                let found = reader.frame(i, |f| {
                    Self::keep(kept, bytes, f);
                    last = Some(f.clone());
                    let s = shared.0.lock().unwrap();
                    !(s.ask.is_some() || s.quit)
                })?;
                match (found, last) {
                    (Some(f), _) => f,
                    // A newer jump came in. Show how far this one got: while dragging, something should move.
                    (None, Some(f)) => f,
                    _ => return Ok(()),
                }
            }
        };
        let ticket = self.ticket(frame.index);
        let shown = self.prepare(frame, ticket, 0.0, number)?;
        self.send(Ok(shown));
        Ok(())
    }

    fn ticket(&self, i: usize) -> Option<Ticket> {
        let look = self.shared.0.lock().unwrap().look.clone();
        look.filter(|(_, look)| !look.regions.is_empty()).map(|(link, look)| Ticket::ask(&link, &look, i))
    }

    fn prepare(&mut self, frame: Arc<Frame>, ticket: Option<Ticket>, due: f64, ask: u64) -> Result<Shown, String> {
        let mut patches = Vec::new();
        let pending = ticket
            .and_then(|t| t.take(|_, region, pixels| patches.extend(blend(&frame, region, pixels))))
            .unwrap_or_default();
        self.slots.retain(|s| s.fits(&frame));
        let k = loop {
            if let Some(k) = self.slots.iter_mut().position(|s| Arc::get_mut(s).is_some()) {
                break k;
            }
            if self.slots.len() < SLOTS {
                self.slots.push(Arc::new(self.gpu.slot(&frame)?));
                break self.slots.len() - 1;
            }
            if self.newer() {
                break 0;
            }
            std::thread::sleep(Duration::from_millis(1));
        };
        if Arc::get_mut(&mut self.slots[k]).is_none() {
            self.slots[k] = Arc::new(self.gpu.slot(&frame)?);
        }
        if let Some(slot) = Arc::get_mut(&mut self.slots[k]) {
            self.gpu.fill(slot, &frame, &patches)?;
        }
        Ok(Shown { index: frame.index, slot: self.slots[k].clone(), cleaned: !patches.is_empty(), frame, pending, due, ask })
    }

    fn play(&mut self, info: &Info, reader: &mut Reader, (from, speed): (usize, f64), (list, again): (&[Range], bool),
            number: u64) -> Result<(), String> {
        let (mut at, mut offset) = (from, -info.time(from));
        let mut part = list.iter().position(|r| r.start <= from && from < r.stop).unwrap_or(0);
        let mut stop = list.get(part).map_or(info.len(), |r| r.stop);
        let mut waiting: VecDeque<(Arc<Frame>, Option<Ticket>, f64)> = VecDeque::new();
        loop {
            // Ask for results a little ahead, so that the service works while the next frame is decoded.
            while waiting.len() < 2 && at < stop {
                let f = match self.kept.iter().find(|k| k.index == at && !reader.ahead(at)).cloned() {
                    Some(f) => f,
                    None => {
                        let shared = self.shared.clone();
                        let mut unless = |_: &Arc<Frame>| shared.0.lock().unwrap().ask.is_none();
                        match reader.frame(at, &mut unless)? {
                            Some(f) => f,
                            None => return Ok(()),
                        }
                    }
                };
                Self::keep(&mut self.kept, &mut self.kept_bytes, &f);
                let due = info.time(f.index) + offset;
                at = f.index + 1;
                let late = {
                    let s = self.shared.0.lock().unwrap();
                    s.clock.is_some_and(|c| c.elapsed().as_secs_f64() * speed > due + 0.04)
                };
                if late && at < stop {
                    let mut s = self.shared.0.lock().unwrap();
                    if s.ready.is_empty() {
                        // Decoding cannot keep up. Go on from here, rather than skip more and more.
                        if let Some(c) = &mut s.clock {
                            let behind = c.elapsed().as_secs_f64() * speed - due;
                            if behind > 0.5 {
                                *c += Duration::from_secs_f64(behind / speed);
                            }
                        }
                    }
                    drop(s);
                    if at % 3 != 0 {
                        continue; // Not worth preparing any more.
                    }
                }
                let ticket = self.ticket(f.index);
                waiting.push_back((f, ticket, due));
                if at >= stop && (again || part + 1 < list.len()) && !list.is_empty() {
                    part = (part + 1) % list.len();
                    offset += info.time(stop) - info.time(list[part].start);
                    (at, stop) = (list[part].start, list[part].stop);
                }
            }
            let Some((frame, ticket, due)) = waiting.pop_front() else {
                self.shared.0.lock().unwrap().ended = true;
                (self.wake)();
                return Ok(());
            };
            let shown = self.prepare(frame, ticket, due, number)?;
            let mut s = self.shared.0.lock().unwrap();
            while s.ready.len() >= AHEAD && s.ask.is_none() && !s.quit {
                s = self.shared.1.wait(s).unwrap();
            }
            if s.ask.is_some() || s.quit {
                return Ok(());
            }
            s.ready.push_back(shown);
            if s.clock.is_none() {
                drop(s);
                (self.wake)();
            }
        }
    }
}
