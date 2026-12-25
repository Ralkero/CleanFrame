//! Drives the window from a script: for screenshots, tests and measurements. Input goes through the same events that a
//! mouse and a keyboard make, so what works here works by hand.
//!
//! A script is a JSON list. Every step has one of: open, wait, run, click, drag, wheel, key, down, up, type, shot,
//! size, scale, set, expect, kill, measure, note. Positions are `[name, x, y]` (a spot and shares of its size),
//! `[x, y]` (points in the window) or `{"video": [x, y]}`.

use crate::app::{Compare, MaskView, Repeat, State, Studio, Tool, parse};
use egui::{Event, Modifiers, MouseWheelUnit, PointerButton, Pos2, pos2, vec2};
use serde_json::{Value, json};
use std::collections::VecDeque;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

pub struct Auto {
    steps: VecDeque<Value>,
    folder: PathBuf,
    /// Events still to be sent, one group for each picture.
    pub events: Arc<Mutex<VecDeque<(Vec<Event>, Modifiers)>>>,
    wait: Option<(String, Instant, f64)>,
    settle: usize,
    shooting: Option<Arc<AtomicBool>>,
    pub report: Vec<Value>,
    pub bad: usize,
    pub bench: Option<crate::bench::Bench>,
    at: Pos2,
    /// While measuring, pictures are only drawn when the window itself asks for them.
    pub quiet: Option<Duration>,
    /// How far the start is: pictures drawn, and whether one of them had video in it.
    begun: (usize, bool, bool),
}

impl Auto {
    pub fn new(path: &std::path::Path, folder: PathBuf) -> Result<Self, String> {
        let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
        let steps: Vec<Value> = serde_json::from_str(&text).map_err(|e| e.to_string())?;
        _ = std::fs::create_dir_all(&folder);
        Ok(Self { steps: steps.into(), folder, events: Default::default(), wait: None, settle: 0, shooting: None, report: vec![],
                  bad: 0, bench: None, at: pos2(5.0, 5.0), quiet: None, begun: (0, false, false) })
    }

    pub fn save(&self) {
        _ = std::fs::write(self.folder.join("report.json"), serde_json::to_string_pretty(&self.report).unwrap_or_default());
    }
}

fn spot(s: &Studio, name: &str) -> Option<egui::Rect> {
    s.ctx.data(|d| d.get_temp(egui::Id::unique(("spot", name.to_lowercase()))))
}

fn position(s: &Studio, v: &Value) -> Option<Pos2> {
    let n = |v: &Value| v.as_f64().unwrap_or(0.0) as f32;
    if let Some(p) = v["video"].as_array() {
        return s.open.as_ref()?.view.place((n(&p[0]), n(&p[1])));
    }
    if let Some(name) = v.as_str() {
        return spot(s, name).map(|r| r.center());
    }
    let a = v.as_array()?;
    match a[0].as_str() {
        Some(name) => spot(s, name).map(|r| r.min + vec2(r.width() * n(&a[1]), r.height() * n(&a[2]))),
        None => Some(pos2(n(&a[0]), n(&a[1]))),
    }
}

fn modifiers(v: &Value) -> Modifiers {
    let t = v.as_str().unwrap_or("");
    Modifiers { alt: t.contains("Alt"), ctrl: t.contains("Ctrl"), command: t.contains("Ctrl"), shift: t.contains("Shift"), ..Default::default() }
}

fn key(name: &str, pressed: bool, m: Modifiers) -> Option<Event> {
    let (_, key) = parse(name)?;
    Some(Event::Key { key, physical_key: None, pressed, repeat: false, modifiers: m })
}

/// One picture further. Returns true at the end of the script.
pub fn step(s: &mut Studio) -> bool {
    let Some(mut a) = s.auto.take() else { return false };
    if a.begun.0 == 1 {
        println!("WINDOW {:.4}", crate::bench::epoch());
    }
    if a.begun.1 && !a.begun.2 {
        println!("PICTURE {:.4}", crate::bench::epoch());
        a.begun.2 = true;
    }
    a.begun.0 += 1;
    a.begun.1 = s.open.as_ref().is_some_and(|o| o.shown.is_some());
    let over = go(s, &mut a);
    match a.quiet {
        Some(t) => s.ctx.request_repaint_after(t),
        None => s.ctx.request_repaint(),
    }
    s.auto = Some(a);
    over
}

fn go(s: &mut Studio, a: &mut Auto) -> bool {
    if !a.events.lock().unwrap().is_empty() {
        a.settle = 2;
        return false;
    }
    if let Some(done) = &a.shooting {
        if !done.load(Ordering::Relaxed) {
            return false;
        }
        a.shooting = None;
    }
    if a.settle > 0 {
        a.settle -= 1;
        return false;
    }
    if let Some(mut b) = a.bench.take() {
        match b.step(s, a) {
            Some(result) => {
                println!("{result}");
                a.report.push(result);
                a.save();
            }
            None => a.bench = Some(b),
        }
        return false;
    }
    if let Some((what, since, max)) = &a.wait {
        let ready = match what.as_str() {
            "shown" => s.open.as_ref().is_some_and(|o| o.shown.as_ref().is_some_and(|f| f.index == o.playhead)) && s.opening().is_none(),
            "looked" => s.open.as_ref().is_some_and(|o| o.looked && !o.checking()),
            "thumbs" => s.open.as_ref().is_some_and(|o| o.thumbs.idle() && o.thumbs.len() > 0),
            "engine" => s.jobs.hardware.is_some() || s.jobs.trouble.is_some(),
            "jobs" => s.jobs.current.is_none() && s.jobs.queue.is_empty(),
            "working" => s.jobs.current.as_ref().is_none_or(|r| r.fraction > 0.02),
            "finishing" => s.jobs.current.as_ref().is_none_or(|r| r.fraction > 0.5),
            _ => since.elapsed().as_secs_f64() * 1000.0 >= what.parse().unwrap_or(0.0),
        };
        if ready {
            a.report.push(json!({"waited": what, "seconds": (since.elapsed().as_secs_f64() * 1000.0).round() / 1000.0}));
        } else if since.elapsed().as_secs_f64() > *max {
            println!("GAVE UP waiting for {what}");
            a.report.push(json!({"gave up": what}));
            a.bad += 1;
        } else {
            return false;
        }
        a.wait = None;
        a.settle = 2;
        return false;
    }
    let Some(v) = a.steps.pop_front() else {
        a.save();
        println!("script finished, {} problems", a.bad);
        return true;
    };
    let m = modifiers(&v["mods"]);
    let send = |list: Vec<(Vec<Event>, Modifiers)>| a.events.lock().unwrap().extend(list);
    let button = match v["button"].as_str() { Some("right") => PointerButton::Secondary, Some("middle") => PointerButton::Middle, _ => PointerButton::Primary };
    let press = |pos: Pos2, pressed: bool| Event::PointerButton { pos, button, pressed, modifiers: m };
    let mut lost = None;
    if let Some(path) = v["open"].as_str() {
        s.load(path.into());
        a.wait = Some(("shown".into(), Instant::now(), 60.0));
    } else if !v["wait"].is_null() {
        let what = v["wait"].as_str().map(Into::into).unwrap_or_else(|| v["wait"].to_string());
        a.wait = Some((what, Instant::now(), v["max"].as_f64().unwrap_or(60.0)));
    } else if let Some(id) = v["run"].as_str() {
        s.run(id);
    } else if !v["move"].is_null() {
        match position(s, &v["move"]) {
            Some(p) => {
                a.at = p;
                send(vec![(vec![Event::PointerMoved(p)], m), (vec![], m)]);
            }
            None => lost = Some(&v["move"]),
        }
    } else if !v["click"].is_null() {
        match position(s, &v["click"]) {
            Some(p) => {
                a.at = p;
                let once = vec![(vec![press(p, true)], m), (vec![press(p, false)], m)];
                let mut all = vec![(vec![Event::PointerMoved(p)], m)];
                all.extend(once.clone());
                if v["double"] == true {
                    all.extend(once);
                }
                send(all);
            }
            None => lost = Some(&v["click"]),
        }
    } else if let Some(path) = v["drag"].as_array() {
        let points: Vec<Option<Pos2>> = path.iter().map(|p| position(s, p)).collect();
        match points.iter().position(|p| p.is_none()) {
            Some(n) => lost = Some(&path[n]),
            None => {
                let points: Vec<Pos2> = points.into_iter().flatten().collect();
                let n = v["steps"].as_u64().unwrap_or(12);
                let mut all = vec![(vec![Event::PointerMoved(points[0])], m), (vec![press(points[0], true)], m)];
                for w in points.windows(2) {
                    for k in 1..=n {
                        all.push((vec![Event::PointerMoved(w[0].lerp(w[1], k as f32 / n as f32))], m));
                    }
                }
                let last = points[points.len() - 1];
                a.at = last;
                if v["hold"] != true {
                    all.push((vec![press(last, false)], m));
                }
                send(all);
            }
        }
    } else if v["release"] == true {
        let at = a.at;
        send(vec![(vec![press(at, false)], m)]);
    } else if let Some(turns) = v["wheel"].as_f64() {
        let p = position(s, &v["at"]).unwrap_or(a.at);
        a.at = p;
        let one = Event::MouseWheel { unit: MouseWheelUnit::Line, delta: vec2(0.0, turns.signum() as f32), modifiers: m, phase: egui::TouchPhase::Move, source: egui::MouseWheelSource::Wheel };
        let mut all = vec![(vec![Event::PointerMoved(p)], m)];
        all.extend((0..turns.abs() as usize).map(|_| (vec![one.clone()], m)));
        send(all);
    } else if let Some(k) = v["key"].as_str() {
        let m = parse(k).map_or(Modifiers::NONE, |(m, _)| Modifiers { ctrl: m.command, ..m });
        if let (Some(d), Some(u)) = (key(k, true, m), key(k, false, m)) {
            send(vec![(vec![d], m), (vec![u], Modifiers::NONE)]);
        }
    } else if let Some(k) = v["down"].as_str() {
        send(key(k, true, m).map(|e| (vec![e], m)).into_iter().collect());
    } else if let Some(k) = v["up"].as_str() {
        send(key(k, false, m).map(|e| (vec![e], m)).into_iter().collect());
    } else if let Some(t) = v["type"].as_str() {
        send(vec![(vec![Event::Text(t.into())], m)]);
    } else if let Some(name) = v["shot"].as_str() {
        let file = a.folder.join(name);
        let done = Arc::new(AtomicBool::new(false));
        let flag = done.clone();
        s.ctx.request_screenshot(move |image| {
            let write = || -> Result<(), Box<dyn std::error::Error>> {
                let mut e = png::Encoder::new(std::io::BufWriter::new(std::fs::File::create(&file)?), image.width() as u32, image.height() as u32);
                e.set_color(png::ColorType::Rgb);
                let rgb: Vec<u8> = image.pixels().iter().flat_map(|p| [p.r(), p.g(), p.b()]).collect();
                e.write_header()?.write_image_data(&rgb)?;
                Ok(())
            };
            if let Err(e) = write() {
                println!("{}: {e}", file.display());
            }
            flag.store(true, Ordering::Relaxed);
        });
        a.shooting = Some(done);
    } else if let Some(v) = v["size"].as_array() {
        let k = s.ctx.pixels_per_point();
        let size = vec2(v[0].as_f64().unwrap_or(1280.0) as f32, v[1].as_f64().unwrap_or(720.0) as f32) / k;
        s.ctx.send_viewport_cmd(egui::ViewportCommand::InnerSize(size));
        a.settle = 8;
    } else if let Some(k) = v["scale"].as_f64() {
        s.ctx.set_pixels_per_point(k as f32);
        a.settle = 4;
    } else if v["set"].is_object() {
        set(s, &v["set"]);
        a.settle = 1;
    } else if v["expect"].is_object() {
        for (name, want) in v["expect"].as_object().into_iter().flatten() {
            let got = get(s, name);
            let fine = match want {
                Value::Array(r) if r.len() == 2 && got.is_number() => {
                    r[0].as_f64().unwrap_or(f64::MIN) <= got.as_f64().unwrap_or(0.0) && got.as_f64().unwrap_or(0.0) <= r[1].as_f64().unwrap_or(f64::MAX)
                }
                _ => *want == got || want.as_f64().is_some() && want.as_f64() == got.as_f64(),
            };
            println!("{} {name}: {got}{}", if fine { "ok   " } else { "WRONG" }, if fine { String::new() } else { format!(", expected {want}") });
            a.report.push(json!({"check": name, "got": got, "ok": fine}));
            a.bad += usize::from(!fine);
        }
    } else if let Some(what) = v["kill"].as_str() {
        match what {
            "service" => s.service.iter().for_each(|l| l.kill()),
            _ => s.jobs.link.iter().for_each(|l| l.kill()),
        }
    } else if v["measure"].is_string() {
        a.bench = Some(crate::bench::Bench::new(&v));
    } else if !v["note"].is_null() {
        println!("- {}", v["note"].as_str().unwrap_or(""));
    } else {
        println!("unknown step {v}");
        a.bad += 1;
    }
    if let Some(p) = lost {
        println!("WRONG nothing is called {p}");
        a.report.push(json!({"lost": p}));
        a.bad += 1;
    }
    a.settle = a.settle.max(1);
    false
}

fn set(s: &mut Studio, v: &Value) {
    let f = |k: &str| v[k].as_f64();
    if let Some(n) = f("frame") {
        s.seek(n as usize);
    }
    if let Some(n) = f("brush") {
        s.prefs.brush = n as f32;
    }
    if let Some(n) = f("opacity") {
        s.prefs.overlay = n as f32;
    }
    if let Some(n) = f("magnify") {
        s.magnify = n as f32;
    }
    if let Some(n) = f("split") {
        s.split = n as f32;
    }
    if let Some(n) = f("speed") {
        s.speed = n;
    }
    if let Some(n) = f("seconds") {
        s.prefs.preview_seconds = n;
    }
    if let Some(n) = f("tab") {
        s.tab = n as usize;
    }
    if let Some(n) = f("gain") {
        s.gain = n as f32;
    }
    if let Some(p) = v["save"].as_str() {
        s.save_to(p.into());
    }
    if let Some(p) = v["export"].as_str() {
        s.export_to(p.into());
    }
    match v["tool"].as_str() {
        Some("hand") => s.tool = Tool::Hand,
        Some("brush") => s.tool = Tool::Brush,
        Some("erase") => s.tool = Tool::Erase,
        Some("rectangle") => s.tool = Tool::Rectangle,
        Some("lasso") => s.tool = Tool::Lasso,
        Some("protect") => s.tool = Tool::Protect,
        _ => {}
    }
    match v["compare"].as_str() {
        Some("cleaned") => s.compare = Compare::Cleaned,
        Some("original") => s.compare = Compare::Original,
        Some("split") => s.compare = Compare::SplitV,
        Some("split h") => s.compare = Compare::SplitH,
        Some("side") => s.compare = Compare::Side,
        Some("difference") => s.compare = Compare::Difference,
        _ => {}
    }
    match v["mask"].as_str() {
        Some("layers") => s.mask_view = MaskView::Layers,
        Some("effective") => s.mask_view = MaskView::Effective,
        Some("blend") => s.mask_view = MaskView::Blend,
        _ => {}
    }
    match v["repeat"].as_str() {
        Some("off") => s.repeat = Repeat::Off,
        Some("all") => s.repeat = Repeat::All,
        Some("range") => s.repeat = Repeat::Range,
        Some("preview") => s.repeat = Repeat::Preview,
        Some("previews") => s.repeat = Repeat::Previews,
        Some("area") => s.repeat = Repeat::Area,
        _ => {}
    }
    if let Some(b) = v["autoplay"].as_bool() {
        s.prefs.autoplay = b;
    }
    if let Some(b) = v["overlay"].as_bool() {
        (s.overlay, s.insist) = (b, b);
    }
    if let Some(b) = v["magnifier"].as_bool() {
        s.magnifier = b;
    }
    // Without a frame, a window may be larger than the desktop. For pictures only.
    if let Some(b) = v["bare"].as_bool() {
        s.ctx.send_viewport_cmd(egui::ViewportCommand::Decorations(!b));
    }
    if let Some(b) = v["fixed"].as_bool() {
        s.magnifier_fixed = b.then_some(egui::Vec2::ZERO);
    }
    if let Some(b) = v["compact"].as_bool() {
        s.prefs.compact = b;
        crate::theme::set_density(&s.ctx, b);
        s.ctx.data_mut(|d| d.insert_temp(egui::Id::unique("automatic"), true));
    }
    if v["view"].is_array() && let Some(o) = &mut s.open {
        let n = |k: usize| v["view"][k].as_f64().unwrap_or(1.0) as f32;
        o.view.look_at((n(1), n(2)), n(0));
    }
    if v["area"].is_object() && let Some(o) = &mut s.open {
        let a = &v["area"];
        if let Some(n) = a["n"].as_u64() {
            o.doc.current = (n as usize).min(o.doc.areas.len() - 1);
        }
        if let Some(t) = a["name"].as_str() {
            o.doc.area_mut().name = t.into();
        }
        if a["range"].is_array() {
            o.doc.set_range(a["range"][0].as_u64().unwrap_or(0) as usize, a["range"][1].as_u64().unwrap_or(1) as usize);
        }
        if a["enabled"].is_boolean() {
            o.doc.area_mut().enabled = a["enabled"] == true;
        }
        let mut own = o.doc.settings(o.doc.current).clone();
        let before = own.clone();
        if let Some(b) = a["backend"].as_str() {
            own.backend = b.into();
        }
        if let Some(n) = a["expand"].as_i64() {
            own.expand = n as i32;
        }
        if let Some(n) = a["feather"].as_i64() {
            own.feather = n as i32;
        }
        if own != before {
            if a["shared"] == true { o.doc.defaults = own } else { o.doc.area_mut().settings = Some(own) }
        }
        // Paint from a file: a grey PNG as large as the video.
        if let Some(p) = a["paint"].as_str() {
            match std::fs::File::open(p).map_err(|e| e.to_string()).and_then(|f| {
                let mut r = png::Decoder::new(std::io::BufReader::new(f)).read_info().map_err(|e| e.to_string())?;
                let mut b = vec![0; r.output_buffer_size().unwrap_or(0)];
                r.next_frame(&mut b).map_err(|e| e.to_string())?;
                Ok(b)
            }) {
                Ok(b) if b.len() == o.doc.w * o.doc.h => o.doc.put(b.into_iter().map(|v| if v > 127 { 255 } else { 0 }).collect()),
                Ok(b) => println!("WRONG {p} has {} pixels", b.len()),
                Err(e) => println!("WRONG {p}: {e}"),
            }
        }
        s.restain();
        s.changed();
    }
}

/// What a check can look at.
fn get(s: &mut Studio, name: &str) -> Value {
    let effect = s.effect();
    let Some(o) = &s.open else { return Value::Null };
    let a = o.doc.area();
    match name {
        "frame" => json!(o.playhead),
        "shown" => json!(o.shown.as_ref().map(|f| f.index)),
        "cleaned" => json!(o.shown.as_ref().map(|f| f.cleaned)),
        "areas" => json!(o.doc.areas.len()),
        "current" => json!(o.doc.current),
        "name" => json!(a.name),
        "start" => json!(a.start),
        "stop" => json!(a.stop),
        "locked" => json!(a.locked),
        "visible" => json!(a.visible),
        "enabled" => json!(a.enabled),
        "painted" => json!(effect.painted),
        "replaced" => json!(effect.replaced),
        "blended" => json!(effect.blended),
        "expand" => json!(o.doc.settings(o.doc.current).expand),
        "feather" => json!(o.doc.settings(o.doc.current).feather),
        "own" => json!(a.settings.is_some()),
        "finished" => json!(o.done(o.doc.current).0),
        "state" => json!(match s.state_at_playhead() { State::Idle => "idle", State::Missing => "missing", State::Part => "part", State::Done => "done" }),
        "markers" => json!(o.extra.markers.len()),
        "range" => json!(o.extra.range),
        "previews" => json!(o.header.previews.len()),
        "playing" => json!(s.player.playing()),
        "dropped" => json!(s.player.stats.dropped),
        "zoom" => json!((o.view.now * 1000.0).round() / 1000.0),
        "fits" => json!(o.view.zoom.is_none()),
        "timeline left" => json!(o.time.left),
        "timeline zoom" => json!(o.time.pps),
        "hover" => json!(o.time.hover),
        "brush" => json!(s.prefs.brush),
        "speed" => json!(s.speed),
        "undo" => json!(o.doc.undo_label(false)),
        "compare" => json!(format!("{:?}", s.compare).to_lowercase()),
        "overlaid" => json!(s.overlaid()),
        "room" => {
            let (pane, all) = (o.view.pane(), s.ctx.content_rect());
            json!((pane.area() / all.area() * 1000.0).round() / 10.0)
        }
        "timeline whole" => json!(o.time.whole(&o.info)),
        "window" => {
            let (r, k) = (s.ctx.content_rect(), s.ctx.pixels_per_point());
            json!(format!("{}x{}", (r.width() * k).round(), (r.height() * k).round()))
        }
        "workspace" => json!(s.prefs.workspace),
        "panels" => json!([s.prefs.inspector, s.prefs.timeline, s.prefs.rail]),
        "marker" => json!(o.extra.markers.last().map(|m| m.frame)),
        "marker name" => json!(o.extra.markers.last().map(|m| &m.name)),
        "unsaved" => json!(o.unsaved),
        "dialog" => json!(s.dialog.is_some()),
        "protected" => json!(o.doc.protect.iter().filter(|&&v| v > 0).count()),
        "failed" => json!(o.failed.len()),
        "crashed" => json!(s.jobs.past.iter().filter(|p| p.outcome == crate::jobs::Outcome::Failed).count()),
        "worked" => json!(s.jobs.past.iter().filter(|p| p.outcome == crate::jobs::Outcome::Done).count()),
        "scale" => json!(o.look.as_ref().and_then(|l| l.areas.get(&a.id)).and_then(|a| a.scale)),
        "thumbnails" => json!(o.thumbs.len()),
        "magnifier" => json!(s.magnifier),
        "original" => json!(s.hold_original),
        _ => json!(format!("? {name}")),
    }
}

/// Limits how long a script may run at all.
pub const LIMIT: Duration = Duration::from_secs(1200);
