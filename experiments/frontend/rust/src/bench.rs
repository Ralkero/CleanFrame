//! Measurements inside the window. The other frontends measure the same things at the same points, see tools/bench.py.
//!
//! "Drawn" means: the picture with the change was handed to the graphics card. Waiting for the screen's refresh is
//! switched off (`--no-vsync`), as it would hide the differences.
use crate::app::Studio;
use crate::auto::Auto;
use egui::{Event, Modifiers, MouseWheelUnit, PointerButton, Pos2, vec2};
use serde_json::{Value, json};
use std::time::{Duration, Instant};

pub struct Bench {
    what: String,
    /// Frames to jump to, so that every frontend jumps to the same ones.
    list: Vec<usize>,
    count: usize,
    seconds: f64,
    n: usize,
    ms: Vec<f64>,
    since: Option<Instant>,
    /// 0: nothing under way, 1: input was sent, 2: the picture with it is being drawn.
    stage: u8,
    begun: Option<Instant>,
    drawn: Option<usize>,
    at: Vec<f64>,
    frames: Vec<usize>,
    wanted: Option<egui::Vec2>,
}

pub fn epoch() -> f64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0.0, |d| d.as_secs_f64())
}

fn spot(s: &Studio, name: &str) -> Option<egui::Rect> {
    s.ctx.data(|d| d.get_temp(egui::Id::unique(("spot", name.to_string()))))
}

impl Bench {
    pub fn new(v: &Value) -> Self {
        let list = v["frames"].as_array().map(|a| a.iter().filter_map(|x| x.as_u64().map(|x| x as usize)).collect()).unwrap_or_default();
        Self { what: v["measure"].as_str().unwrap_or("").into(), list, count: v["count"].as_u64().unwrap_or(100) as usize,
               seconds: v["seconds"].as_f64().unwrap_or(5.0), n: 0, ms: vec![], since: None, stage: 0, begun: None, drawn: None,
               at: vec![], frames: vec![], wanted: None }
    }

    fn over(&self) -> Option<Value> {
        Some(json!({"measure": self.what, "ms": self.ms}))
    }

    /// Called before every picture. What was set before the previous picture has been drawn by now.
    pub fn step(&mut self, s: &mut Studio, a: &mut Auto) -> Option<Value> {
        let now = Instant::now();
        let shown = s.open.as_ref().and_then(|o| o.shown.as_ref()).map(|f| f.index);
        let before = std::mem::replace(&mut self.drawn, shown);
        match self.what.as_str() {
            "seek" => {
                if let Some(t) = self.since {
                    if before != Some(self.list[self.n]) {
                        return None;
                    }
                    self.ms.push(now.duration_since(t).as_secs_f64() * 1000.0);
                    self.n += 1;
                }
                if self.n == self.list.len() {
                    return self.over();
                }
                self.since = Some(Instant::now());
                s.seek(self.list[self.n]);
                None
            }
            // A new place 60 times in a second, as when dragging the playhead. How many of them get drawn?
            "scrub" => {
                let begun = *self.begun.get_or_insert(now);
                if shown.is_some() && shown != before {
                    self.frames.extend(shown);
                }
                let n = (now.duration_since(begun).as_secs_f64() * 60.0) as usize;
                if n >= self.list.len() {
                    return Some(json!({"measure": self.what, "asked": self.list.len(), "drawn": self.frames.len(), "seconds": now.duration_since(begun).as_secs_f64()}));
                }
                if self.n == 0 || n >= self.n {
                    s.seek(self.list[n]);
                    self.n = n + 1;
                }
                None
            }
            // From asking for a preview until the first repaired picture of it is drawn.
            "job" => {
                a.quiet = Some(Duration::from_millis(2));
                if self.stage == 0 {
                    let begun = *self.begun.get_or_insert(now);
                    if now.duration_since(begun).as_secs_f64() < 1.2 {
                        return None; // A finished preview starts to play by itself.
                    }
                    self.begun = None;
                    s.play(false);
                    s.prefs.preview_seconds = 1.0;
                    s.seek(self.list[self.n]);
                    self.since = Some(now);
                    self.stage = 1;
                    return None;
                }
                let t = self.since?;
                if self.stage == 1 {
                    if now.duration_since(t).as_secs_f64() > 0.7 {
                        if shown != Some(self.list[self.n]) || s.open.as_ref().and_then(|o| o.shown.as_ref()).is_some_and(|f| f.cleaned) {
                            println!("WRONG: not at an unfinished frame {} {shown:?}", self.list[self.n]);
                        }
                        self.since = Some(Instant::now());
                        self.stage = 2;
                        s.run("preview");
                    }
                    return None;
                }
                let cleaned = s.open.as_ref().and_then(|o| o.shown.as_ref()).is_some_and(|f| f.cleaned && f.pending.is_empty());
                if self.stage == 2 && cleaned {
                    self.stage = 3; // Drawn after this step, so its time is taken at the next one.
                    s.ctx.request_repaint();
                    return None;
                }
                if self.stage == 3 {
                    self.ms.push(now.duration_since(t).as_secs_f64() * 1000.0);
                    self.n += 1;
                    self.stage = 0;
                    if self.n == self.list.len() {
                        a.quiet = None;
                        return self.over();
                    }
                }
                None
            }
            "play" => {
                a.quiet = Some(Duration::from_millis(200));
                let Some(begun) = self.begun else {
                    println!("PHASE play");
                    self.begun = Some(now);
                    s.repeat = crate::app::Repeat::Off;
                    s.play(true);
                    return None;
                };
                if shown != before {
                    self.at.push(now.duration_since(begun).as_secs_f64());
                    self.frames.extend(shown);
                }
                if now.duration_since(begun).as_secs_f64() < self.seconds {
                    return None;
                }
                println!("PHASE end");
                a.quiet = None;
                let dropped = s.player.stats.dropped;
                let cleaned = s.open.as_ref().and_then(|o| o.shown.as_ref()).is_some_and(|f| f.cleaned && f.pending.is_empty());
                s.play(false);
                Some(json!({"measure": self.what, "at": self.at, "frames": self.frames, "dropped": dropped, "cleaned": cleaned}))
            }
            "idle" => {
                a.quiet = Some(Duration::from_millis(500));
                let begun = *self.begun.get_or_insert_with(|| { println!("PHASE idle"); now });
                if now.duration_since(begun).as_secs_f64() < self.seconds {
                    return None;
                }
                println!("PHASE end");
                a.quiet = None;
                Some(json!({"measure": self.what}))
            }
            "thumbnails" => {
                let begun = *self.begun.get_or_insert(now);
                let o = s.open.as_ref()?;
                if o.thumbs.len() != self.n {
                    self.n = o.thumbs.len();
                    self.since = Some(now);
                }
                let last = self.since.unwrap_or(begun);
                (now.duration_since(last).as_secs_f64() > 0.6).then(|| {
                    json!({"measure": self.what, "count": self.n, "ms": [last.duration_since(begun).as_secs_f64() * 1000.0]})
                })
            }
            "resize" => {
                let size = s.ctx.input(|i| i.viewport().inner_rect.map(|r| r.size())).unwrap_or(s.ctx.content_rect().size());
                if let Some(t) = self.since {
                    if self.stage == 1 {
                        if self.wanted.is_some_and(|w| (w - size).length() < 2.0) {
                            self.stage = 2;
                        } else if now.duration_since(t).as_secs_f64() > 1.0 {
                            self.stage = 2; // The system did not allow this size.
                            self.wanted = None;
                        }
                        return None;
                    }
                    if self.wanted.is_some() {
                        self.ms.push(now.duration_since(t).as_secs_f64() * 1000.0);
                    }
                    self.n += 1;
                }
                if self.n == self.count {
                    return self.over();
                }
                let k = self.n as f32;
                let want = vec2(1100.0 + (k * 97.0) % 700.0, 700.0 + (k * 61.0) % 300.0);
                self.wanted = Some(want);
                self.since = Some(Instant::now());
                self.stage = 1;
                s.ctx.send_viewport_cmd(egui::ViewportCommand::InnerSize(want));
                None
            }
            _ => self.input(s, a, now),
        }
    }

    /// Things done with the mouse: from the input until the picture that shows its effect is drawn.
    fn input(&mut self, s: &mut Studio, a: &mut Auto, now: Instant) -> Option<Value> {
        if self.stage == 1 {
            self.stage = 2;
            self.since = Some(now);
            return None;
        }
        if self.stage == 2 {
            if self.n > 0 {
                self.ms.push(now.duration_since(self.since?).as_secs_f64() * 1000.0);
            }
            self.n += 1;
        }
        let o = s.open.as_ref()?;
        let (w, h) = (o.doc.w as f32, o.doc.h as f32);
        let k = self.n as f32;
        let last = self.n > self.count;
        let brush = |k: f32| o.view.place((w * (0.2 + 0.6 * (k / self.count as f32)), h * (0.5 + 0.2 * (k * 0.35).sin())));
        let wheel = |at: Pos2, turns: f32, m: Modifiers| {
            (vec![Event::PointerMoved(at), Event::MouseWheel { unit: MouseWheelUnit::Line, delta: vec2(0.0, turns), modifiers: m,
                                                               phase: egui::TouchPhase::Move, source: egui::MouseWheelSource::Wheel }], m)
        };
        let ctrl = Modifiers { ctrl: true, command: true, ..Default::default() };
        // In for the first half, out for the second.
        let way = if self.n < self.count / 2 { 1.0 } else { -1.0 };
        let next = match self.what.as_str() {
            "brush" => {
                let p = brush(k)?;
                let press = |pressed| Event::PointerButton { pos: p, button: PointerButton::Primary, pressed, modifiers: Modifiers::NONE };
                let list = if self.n == 0 { vec![Event::PointerMoved(p), press(true)] } else if last { vec![press(false)] } else { vec![Event::PointerMoved(p)] };
                (list, Modifiers::NONE)
            }
            "zoom" => wheel(s.open.as_ref()?.view.pane().center(), way, Modifiers::NONE),
            "timeline zoom" => wheel(spot(s, "film")?.center(), way, ctrl),
            "timeline scroll" => wheel(spot(s, "film")?.center(), -way, Modifiers::NONE),
            "expansion" => {
                // The number that is not the present one: 2, 12, 2 …
                if !last {
                    let to = if self.n % 2 == 0 { 2 } else { 12 };
                    s.edit("expansion", |d| d.defaults.expand = to);
                    s.changed();
                    s.restain();
                }
                (vec![], Modifiers::NONE)
            }
            _ => return Some(json!({"measure": self.what, "unknown": true})),
        };
        if last {
            a.events.lock().unwrap().push_back(next);
            return self.over();
        }
        if self.what == "expansion" {
            self.stage = 2;
            self.since = Some(now);
        } else {
            a.events.lock().unwrap().push_back(next);
            self.stage = 1;
        }
        None
    }
}
