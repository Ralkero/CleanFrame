//! The timeline: pictures, ruler, markers, what is finished, and one track for every area.
//!
//! Positions are seconds, not frame numbers, so variable frame rates are drawn as they are.

use crate::app::{Dialog, Open, Repeat, State, Studio, clock, keys};
use crate::media::Info;
use crate::theme::{self, icon, icon_button, medium, regular, t};
use egui::{Align2, Color32, CornerRadius, CursorIcon, PointerButton, Pos2, Rect, Sense, Shape, Stroke, StrokeKind, Ui, pos2, vec2};

pub const MARKER_COLORS: [(Color32, &str); 5] = [
    (Color32::from_rgb(0x57, 0x9D, 0xFF), "Blue"), (Color32::from_rgb(0x45, 0xD6, 0xB0), "Green"),
    (Color32::from_rgb(0xFF, 0xC8, 0x4A), "Yellow"), (Color32::from_rgb(0xFF, 0x7A, 0x6B), "Red"),
    (Color32::from_rgb(0xC0, 0x9B, 0xFF), "Violet"),
];
const HEAD: f32 = 178.0;
const RULER: f32 = 24.0;
const STATUS: f32 = 9.0;
const OVERVIEW: f32 = 14.0;
/// How near something has to be to snap, in points.
const NEAR: f32 = 7.0;

#[derive(Clone, Copy, Debug, PartialEq)]
enum Drag {
    Scrub,
    Pan,
    Edge { area: usize, end: bool },
    Move { area: usize, grab: usize, from: (usize, usize) },
    Marker(usize),
    Loop { end: bool },
    Overview,
}

pub struct TimeView {
    /// Seconds at the left edge.
    pub left: f64,
    /// Points for one second. 0 means as much as fits.
    pub pps: f64,
    before: Option<(f64, f64)>,
    drag: Option<(Drag, bool)>,
    snapped: Option<usize>,
    width: f32,
    scroll: f32,
    pub hover: Option<usize>,
    pub open: bool,
}

impl Default for TimeView {
    fn default() -> Self {
        Self { left: 0.0, pps: 0.0, before: None, drag: None, snapped: None, width: 1000.0, scroll: 0.0, hover: None, open: true }
    }
}

impl TimeView {
    fn smallest(&self, info: &Info) -> f64 {
        self.width as f64 / info.duration().max(0.001)
    }

    fn settle(&mut self, info: &Info) {
        // At most a frame fills most of the width.
        let most = (self.width as f64 * 0.4 * info.len() as f64 / info.duration().max(0.001)).max(self.smallest(info));
        self.pps = self.pps.clamp(self.smallest(info), most);
        let room = (info.duration() - self.width as f64 / self.pps).max(0.0);
        self.left = self.left.clamp(0.0, room);
    }

    /// Whether the whole video is in view.
    pub fn whole(&self, info: &Info) -> bool {
        self.pps <= self.smallest(info) * 1.001
    }

    /// A new width. What showed the whole video goes on doing so.
    fn fill(&mut self, info: &Info, width: f32) {
        if self.width != width && self.whole(info) {
            self.pps = 0.0;
        }
        self.width = width;
    }

    /// Everything, or back to the view from before.
    pub fn fit(&mut self, info: &Info) {
        if !self.whole(info) {
            self.before = Some((self.left, self.pps));
            (self.left, self.pps) = (0.0, 0.0);
        } else if let Some((l, p)) = self.before.take() {
            (self.left, self.pps) = (l, p);
        }
        self.settle(info);
    }

    /// `at` is where on screen to hold still, from the left edge. Without it, the playhead.
    pub fn zoom(&mut self, info: &Info, by: f64, at: Option<f32>, playhead: usize) {
        self.settle(info);
        let x = at.map(f64::from).unwrap_or_else(|| {
            let x = (info.time(playhead) - self.left) * self.pps;
            if x >= 0.0 && x <= self.width as f64 { x } else { self.width as f64 / 2.0 }
        });
        let still = if at.is_none() && (x - self.width as f64 / 2.0).abs() < 0.5 { info.time(playhead) } else { self.left + x / self.pps };
        self.pps *= by;
        self.settle(info);
        self.left = still - x / self.pps;
        self.settle(info);
    }

    pub fn show(&mut self, info: &Info, (start, stop): (usize, usize)) {
        self.before = Some((self.left, self.pps));
        let (a, b) = (info.time(start), info.time(stop));
        self.pps = self.width as f64 / ((b - a) * 1.1).max(0.001);
        self.left = a - (b - a) * 0.05;
        self.settle(info);
    }

    /// Keeps the playhead in view by turning pages.
    fn follow(&mut self, info: &Info, playhead: usize) {
        let x = (info.time(playhead) - self.left) * self.pps;
        let w = self.width as f64;
        if x < 0.0 || x > w * 0.96 {
            self.left = info.time(playhead) - w * 0.06 / self.pps;
            self.settle(info);
        }
    }
}

/// The frame boundary nearest to a time. The end of the video is one too.
fn boundary(info: &Info, time: f64) -> usize {
    let i = info.at_time(time.max(0.0));
    if time - info.time(i) > info.time(i + 1) - time { i + 1 } else { i }
}

struct Scale<'a> {
    info: &'a Info,
    x0: f32,
    left: f64,
    pps: f64,
}

impl Scale<'_> {
    fn x(&self, time: f64) -> f32 {
        self.x0 + ((time - self.left) * self.pps) as f32
    }

    fn at(&self, frame: usize) -> f32 {
        self.x(self.info.time(frame))
    }

    fn time(&self, x: f32) -> f64 {
        self.left + (x - self.x0) as f64 / self.pps
    }

    fn frame(&self, x: f32) -> usize {
        self.info.at_time(self.time(x).clamp(0.0, self.info.duration()))
    }

    /// Points that a typical frame takes.
    fn cell(&self) -> f32 {
        (self.info.duration() / self.info.len() as f64 * self.pps) as f32
    }
}

pub fn state_words(s: State) -> (&'static str, &'static str, Color32) {
    match s {
        State::Done => ("Finished", icon::DONE, t().done),
        State::Part => ("Partly finished", icon::CONTRAST, t().warn),
        State::Missing => ("Not cleaned yet", icon::NONE, t().text2),
        State::Idle => ("Nothing to remove", icon::CHECK, t().text3),
    }
}

/// One stretch of the status strip. Height and pattern say the same as the colour.
fn stretch(p: &egui::Painter, r: Rect, s: State) {
    let k = t();
    match s {
        State::Done => _ = p.rect_filled(r, 1, k.done),
        State::Part => {
            p.rect_filled(r, 0, k.warn.gamma_multiply(0.18));
            theme::hatch(p, r, 5.0, Stroke::new(1.6, k.warn), 0.0);
        }
        State::Missing => _ = p.rect_stroke(r.shrink(0.5), 0, Stroke::new(1.0, k.text3), StrokeKind::Inside),
        State::Idle => _ = p.hline(r.x_range(), r.center().y, Stroke::new(1.0, k.line)),
    }
}

fn busy(p: &egui::Painter, r: Rect, time: f64) {
    p.rect_filled(r, 0, t().busy.gamma_multiply(0.25));
    theme::hatch(p, r, 9.0, Stroke::new(3.0, t().busy), (time * 14.0 % 9.0) as f32);
}

impl Studio {
    pub fn timeline(&mut self, ui: &mut Ui) {
        self.transport(ui);
        let all = ui.available_rect_before_wrap();
        ui.allocate_rect(all, Sense::hover()); // The panel keeps the height it was given.
        ui.painter().rect_filled(all, 0, t().back);
        if self.open.is_none() {
            ui.painter().text(all.center(), Align2::CENTER_CENTER, "Open a video to see its timeline", regular(t().body), t().text3);
            return;
        }
        self.tracks(ui, all);
    }

    fn tracks(&mut self, ui: &mut Ui, all: Rect) {
        let k = t();
        let s = theme::sizes(ui);
        let playing = self.player.playing();
        let time_now = ui.input(|i| i.time);
        let Some(o) = &mut self.open else { return };
        let info = o.info.clone();
        let len = info.len();
        let lane = Rect::from_min_max(pos2(all.left() + HEAD, all.top()), all.max);
        o.time.fill(&info, lane.width().max(50.0));
        o.time.settle(&info);
        if playing && self.prefs.follow && o.time.drag.is_none() {
            o.time.follow(&info, o.playhead);
        }

        // -- input, before drawing, so that what is drawn is what was done
        let r = ui.interact(lane, ui.scope_id().with("timeline"), Sense::click_and_drag());
        r.widget_info(|| egui::WidgetInfo::labeled(egui::Role::Canvas, true, "Timeline"));
        theme::spot(ui.ctx(), "timeline", lane);
        let pointer = ui.input(|i| i.pointer.latest_pos()).filter(|p| lane.contains(*p) && r.contains_pointer());
        let ruler = Rect::from_min_size(lane.min, vec2(lane.width(), RULER));
        let over = Rect::from_min_max(pos2(lane.left(), all.bottom() - OVERVIEW), lane.max);
        // The film takes what the tracks leave, within limits.
        let wanted = o.doc.areas.len() as f32 * s.track;
        let space = over.top() - ruler.bottom() - STATUS - 4.0;
        let film_high = (space - wanted.min(space * 0.55)).clamp(26.0, if space > 300.0 { 104.0 } else { 74.0 }).min(space);
        let film = Rect::from_min_size(ruler.left_bottom(), vec2(lane.width(), film_high));
        let status = Rect::from_min_size(film.left_bottom() + vec2(0.0, 2.0), vec2(lane.width(), STATUS));
        let list = Rect::from_min_max(pos2(all.left(), status.bottom() + 3.0), pos2(lane.right(), over.top() - 1.0));
        for (name, r) in [("ruler", ruler), ("film", film), ("overview", over)] {
            theme::spot(ui.ctx(), name, r);
        }
        let deepest = (wanted - list.height()).max(0.0);

        if let Some(at) = pointer {
            let mut wheel = vec![];
            ui.input(|i| {
                for e in &i.events {
                    if let egui::Event::MouseWheel { delta, unit, modifiers, .. } = e {
                        let points = if *unit == egui::MouseWheelUnit::Point { 1.0 / 50.0 } else { 1.0 };
                        wheel.push((if delta.y != 0.0 { delta.y } else { delta.x } * points, delta.x * points, *modifiers));
                    }
                }
            });
            for (y, x, m) in wheel {
                if m.command {
                    o.time.zoom(&info, 1.25f64.powf(y as f64), Some(at.x - lane.left()), o.playhead);
                } else if list.contains(at) && deepest > 0.0 && !m.shift && x == 0.0 {
                    o.time.scroll -= y * s.track;
                } else {
                    o.time.left -= y as f64 * o.time.width as f64 * 0.12 / o.time.pps;
                    o.time.settle(&info);
                }
            }
        }
        o.time.scroll = o.time.scroll.clamp(0.0, deepest);
        let scale = Scale { info: &info, x0: lane.left(), left: o.time.left, pps: o.time.pps };
        let scroll = o.time.scroll;
        let row_of = move |y: f32| ((y - list.top() + scroll) / s.track).floor().max(0.0) as usize;
        let row_rect = move |n: usize| {
            Rect::from_min_size(pos2(list.left(), list.top() + n as f32 * s.track - scroll), vec2(list.width(), s.track))
        };

        // What the pointer is on.
        let grab = |at: Pos2| -> (Drag, CursorIcon) {
            if over.contains(at) {
                return (Drag::Overview, CursorIcon::Grab);
            }
            if ruler.contains(at) {
                let near = |f: usize| (scale.at(f) - at.x).abs() < 6.0;
                if let Some(n) = o.extra.markers.iter().position(|m| near(m.frame) && at.y < ruler.top() + 13.0) {
                    return (Drag::Marker(n), CursorIcon::PointingHand);
                }
                if let Some((a, b)) = o.extra.range && at.y > ruler.top() + 13.0 {
                    if near(b) {
                        return (Drag::Loop { end: true }, CursorIcon::ResizeHorizontal);
                    }
                    if near(a) {
                        return (Drag::Loop { end: false }, CursorIcon::ResizeHorizontal);
                    }
                }
            }
            if list.contains(at) && row_of(at.y) < o.doc.areas.len() {
                let n = row_of(at.y);
                let a = &o.doc.areas[n];
                let (x0, x1) = (scale.at(a.start), scale.at(a.stop));
                let reach = ((x1 - x0) / 4.0).clamp(2.0, 6.0);
                if (at.x - x1).abs() <= reach.max(4.0) && at.x > (x0 + x1) / 2.0 {
                    return (Drag::Edge { area: n, end: true }, CursorIcon::ResizeHorizontal);
                }
                if (at.x - x0).abs() <= reach.max(4.0) {
                    return (Drag::Edge { area: n, end: false }, CursorIcon::ResizeHorizontal);
                }
                if at.x > x0 && at.x < x1 {
                    // An area over the whole video has nowhere to go, so dragging it moves the playhead instead.
                    if a.start == 0 && a.stop == len {
                        return (Drag::Scrub, CursorIcon::Default);
                    }
                    return (Drag::Move { area: n, grab: scale.frame(at.x), from: (a.start, a.stop) }, CursorIcon::Grab);
                }
            }
            (Drag::Scrub, CursorIcon::Default)
        };
        let (down, middle, up, held) = ui.input(|i| {
            (i.pointer.button_pressed(PointerButton::Primary), i.pointer.button_pressed(PointerButton::Middle),
             i.pointer.button_released(PointerButton::Primary) || i.pointer.button_released(PointerButton::Middle),
             i.pointer.button_down(PointerButton::Primary) || i.pointer.button_down(PointerButton::Middle))
        });
        let mut select = None;
        let mut blocked = false;
        if let Some(at) = pointer {
            if down {
                let what = grab(at).0;
                if list.contains(at) && row_of(at.y) < o.doc.areas.len() {
                    select = Some(row_of(at.y));
                }
                if let Drag::Edge { area, .. } | Drag::Move { area, .. } = what && o.doc.areas[area].locked {
                    blocked = true;
                } else {
                    o.time.drag = Some((what, false));
                    if let Drag::Marker(n) = what {
                        o.marker = Some(n);
                    }
                }
            } else if middle {
                o.time.drag = Some((Drag::Pan, false));
            } else if o.time.drag.is_none() {
                ui.set_cursor_icon(grab(at).1);
            }
        }
        let moved = ui.input(|i| i.pointer.delta());
        let latest = ui.input(|i| i.pointer.latest_pos());
        let fine = ui.input(|i| i.modifiers.alt);
        o.time.snapped = None;
        let mut seek = None;
        let mut edited = false;
        let mut checkpoint = false;
        if let (Some((what, moving)), Some(at), true) = (o.time.drag, latest, held) {
            let moving = moving || moved != egui::Vec2::ZERO;
            // Things worth meeting: playhead, markers, loop, scenes and the other areas.
            let snap = |frame: usize, own: Option<usize>, scrub: bool| -> (usize, Option<usize>) {
                if !self.prefs.snap || fine {
                    return (frame, None);
                }
                let mut points: Vec<usize> = o.extra.markers.iter().map(|m| m.frame).chain(o.extra.range.iter().flat_map(|r| [r.0, r.1])).collect();
                points.extend(&o.cuts);
                if !scrub {
                    points.extend([0, len, o.playhead]);
                }
                for (n, a) in o.doc.areas.iter().enumerate() {
                    if Some(n) != own && (a.start, a.stop) != (0, len) {
                        points.extend([a.start, a.stop]);
                    }
                }
                let x = scale.at(frame);
                match points.into_iter().min_by(|a, b| (scale.at(*a) - x).abs().total_cmp(&(scale.at(*b) - x).abs())) {
                    Some(p) if (scale.at(p) - x).abs() <= NEAR => (p, Some(p)),
                    _ => (frame, None),
                }
            };
            match what {
                Drag::Scrub => {
                    let (f, s) = snap(scale.frame(at.x), None, true);
                    // Snapping while scrubbing would make single frames hard to reach, so only where frames are tiny.
                    let (f, s) = if scale.cell() < 4.0 && !playing { (f, s) } else { (scale.frame(at.x), None) };
                    (seek, o.time.snapped) = (Some(f.min(len - 1)), s);
                }
                Drag::Pan => {
                    o.time.left -= moved.x as f64 / o.time.pps;
                    ui.set_cursor_icon(CursorIcon::Grabbing);
                }
                Drag::Overview => {
                    let share = ((at.x - over.left()) / over.width()).clamp(0.0, 1.0) as f64;
                    o.time.left = share * info.duration() - o.time.width as f64 / o.time.pps / 2.0;
                }
                Drag::Marker(n) if moving => {
                    let (f, s) = snap(scale.frame(at.x), None, true);
                    if let Some(m) = o.extra.markers.get_mut(n) && m.frame != f.min(len - 1) {
                        m.frame = f.min(len - 1);
                        o.unsaved = true;
                    }
                    o.time.snapped = s;
                }
                Drag::Loop { end } => {
                    let (f, s) = snap(boundary(&info, scale.time(at.x)), None, false);
                    if let Some(r) = &mut o.extra.range {
                        if end { r.1 = f.clamp(r.0 + 1, len) } else { r.0 = f.min(r.1 - 1) }
                    }
                    o.time.snapped = s;
                }
                Drag::Edge { area, end } if moving => {
                    let (f, s) = snap(boundary(&info, scale.time(at.x)), Some(area), false);
                    let a = &o.doc.areas[area];
                    let to = if end { (a.start, f.clamp(a.start + 1, len)) } else { (f.min(a.stop - 1), a.stop) };
                    if to != (a.start, a.stop) {
                        checkpoint = !matches!(o.time.drag, Some((_, true)));
                        edited = true;
                        o.time.snapped = s;
                        if checkpoint {
                            o.doc.checkpoint("Change range");
                        }
                        (o.doc.areas[area].start, o.doc.areas[area].stop) = to;
                    }
                    ui.set_cursor_icon(CursorIcon::ResizeHorizontal);
                }
                Drag::Move { area, grab, from } if moving => {
                    let long = from.1 - from.0;
                    let by = scale.frame(at.x) as i64 - grab as i64;
                    let start = (from.0 as i64 + by).clamp(0, (len - long) as i64) as usize;
                    let (a, sa) = snap(start, Some(area), false);
                    let (b, sb) = snap(start + long, Some(area), false);
                    let (start, s) = match (sa, sb) {
                        (Some(_), _) if a + long <= len => (a, sa),
                        (_, Some(_)) if b >= long => (b - long, sb),
                        _ => (start, None),
                    };
                    let to = (start, start + long);
                    if to != (o.doc.areas[area].start, o.doc.areas[area].stop) {
                        checkpoint = !matches!(o.time.drag, Some((_, true)));
                        edited = true;
                        o.time.snapped = s;
                        if checkpoint {
                            o.doc.checkpoint("Move range");
                        }
                        (o.doc.areas[area].start, o.doc.areas[area].stop) = to;
                    }
                    ui.set_cursor_icon(CursorIcon::Grabbing);
                }
                _ => {}
            }
            if edited || (moving && !matches!(what, Drag::Edge { .. } | Drag::Move { .. })) {
                o.time.drag = Some((what, true));
            }
            o.time.settle(&info);
        }
        _ = checkpoint;
        let mut released = None;
        if up && let Some(d) = o.time.drag.take() {
            released = Some(d);
        }
        if r.double_clicked() && pointer.is_some_and(|p| ruler.contains(p) || film.contains(p)) {
            o.time.fit(&info);
        }
        let marker_edit = r.double_clicked() && matches!(released, Some((Drag::Marker(_), _)));

        // -- drawing
        let p = ui.painter().with_clip_rect(all);
        let lp = ui.painter().with_clip_rect(lane);
        let scale = Scale { info: &info, x0: lane.left(), left: o.time.left, pps: o.time.pps };
        let (first, last) = (scale.frame(lane.left()), scale.frame(lane.right()));
        p.rect_filled(Rect::from_min_max(all.min, pos2(lane.left(), all.bottom())), 0, k.panel);
        p.rect_filled(ruler, 0, k.panel);
        draw_ruler(&lp, ruler, &scale, (first, last));

        // Previews, and what repeats.
        for v in &o.header.previews {
            let (a, b) = (scale.at(v.0), scale.at(v.1).max(scale.at(v.0) + 2.0));
            lp.rect_filled(Rect::from_min_max(pos2(a, ruler.bottom() - 3.0), pos2(b, ruler.bottom())), 0, k.busy.gamma_multiply(0.8));
        }
        if let Some((a, b)) = o.extra.range {
            let (a, b) = (scale.at(a), scale.at(b));
            let on = self.repeat == Repeat::Range;
            let color = if on { k.accent } else { k.text3 };
            let band = Rect::from_min_max(pos2(a, ruler.top() + 13.0), pos2(b, ruler.bottom()));
            lp.rect_filled(band, 0, color.gamma_multiply(0.22));
            for (x, way) in [(a, 1.0), (b, -1.0)] {
                lp.vline(x, band.y_range(), Stroke::new(2.0, color));
                for y in [band.top() + 1.0, band.bottom() - 1.0] {
                    lp.line_segment([pos2(x, y), pos2(x + 5.0 * way, y)], Stroke::new(2.0, color));
                }
            }
        }

        // The film.
        lp.rect_filled(film, 0, k.viewport);
        let high = film.height();
        let wide = high * o.thumbs.aspect;
        let cell = scale.cell();
        let per = (wide / cell).floor().max(1.0) as usize; // Frames under one picture, rounded down to 1, 2, 3, 4, 6, 8, 12…
        let mut step = 1;
        while step * 2 <= per {
            step *= 2;
        }
        if step * 3 / 2 <= per && step > 1 {
            step = step * 3 / 2;
        }
        let tolerance = if step > 1 { step / 2 } else { 0 };
        let mut n = first / step * step;
        while n <= last && n < len {
            let (x0, x1) = (scale.at(n), scale.at((n + step).min(len)));
            let cellr = Rect::from_min_max(pos2(x0, film.top()), pos2(x1, film.bottom()));
            let (id, faint) = match o.thumbs.get(n, tolerance) {
                Some(id) => (Some(id), false),
                None => (o.thumbs.stand_in(n, step * 6).map(|s| s.1), true),
            };
            if let Some(id) = id {
                let w = cellr.width().min(wide);
                let share = w / wide;
                let uv = Rect::from_min_max(pos2(0.5 - share / 2.0, 0.0), pos2(0.5 + share / 2.0, 1.0));
                let tint = if faint { Color32::from_gray(90) } else { Color32::WHITE };
                lp.image(id, Rect::from_min_size(cellr.min, vec2(w, high)), uv, tint);
            }
            lp.vline(x0, film.y_range(), Stroke::new(1.0, Color32::from_black_alpha(if cell >= 8.0 { 160 } else { 90 })));
            n += step;
        }
        for &c in &o.cuts {
            if first <= c && c <= last {
                let x = scale.at(c);
                lp.vline(x, film.y_range(), Stroke::new(1.0, k.text2.gamma_multiply(0.8)));
                lp.add(Shape::convex_polygon(vec![pos2(x - 4.0, film.top()), pos2(x + 4.0, film.top()), pos2(x, film.top() + 5.0)], k.text2, Stroke::NONE));
            }
        }

        // Finished or not, over all areas.
        for c in &o.coverage {
            if c.1 > first && c.0 <= last {
                stretch(&lp, Rect::from_min_max(pos2(scale.at(c.0), status.top()), pos2(scale.at(c.1).max(scale.at(c.0) + 1.0), status.bottom())), c.2);
            }
        }
        let running: Vec<(String, (usize, usize))> =
            self.jobs.current.iter().flat_map(|r| r.busy.iter().map(|(a, s)| (a.clone(), *s))).collect();
        let span = |r: (usize, usize), y: egui::Rangef| Rect::from_x_y_ranges(scale.at(r.0)..=scale.at(r.1).max(scale.at(r.0) + 2.0), y);
        for (_, b) in &running {
            busy(&lp, span(*b, status.y_range()), time_now);
        }

        // Areas.
        let tp = ui.painter().with_clip_rect(list);
        let tl = ui.painter().with_clip_rect(Rect::from_min_max(pos2(lane.left(), list.top()), list.max));
        for (n, a) in o.doc.areas.iter().enumerate() {
            let row = row_rect(n);
            if row.bottom() < list.top() || row.top() > list.bottom() {
                continue;
            }
            let mine = n == o.doc.current;
            if mine {
                tp.rect_filled(row, 0, k.accent_dim.gamma_multiply(0.35));
            }
            tp.hline(row.x_range(), row.bottom(), Stroke::new(1.0, k.line));
            let bar = Rect::from_min_max(pos2(scale.at(a.start), row.top() + 3.0), pos2(scale.at(a.stop).max(scale.at(a.start) + 3.0), row.bottom() - 3.0));
            theme::spot(ui.ctx(), &format!("bar {}", n + 1), bar);
            let line = if mine { k.accent } else { k.control_line };
            let fill = if a.enabled { k.raised } else { k.panel };
            tl.rect(bar, 3, fill, Stroke::new(1.0, line), StrokeKind::Inside);
            if !a.enabled {
                theme::hatch(&tl, bar.shrink(1.0), 7.0, Stroke::new(1.0, k.line), 0.0);
            }
            let strip = egui::Rangef::new(bar.bottom() - 6.0, bar.bottom() - 2.0);
            if a.enabled && !a.is_empty() {
                let left = scale.at(a.start) + 2.0;
                let right = scale.at(a.stop) - 2.0;
                let clip = tl.with_clip_rect(Rect::from_x_y_ranges(left..=right.max(left + 1.0), strip).intersect(tl.clip_rect()));
                clip.rect_stroke(Rect::from_x_y_ranges(left..=right, strip), 0, Stroke::new(1.0, k.text3), StrokeKind::Inside);
                if let Some(st) = o.look.as_ref().and_then(|l| l.areas.get(&a.id)) {
                    for r in &st.ready {
                        clip.rect_filled(span(*r, strip), 0, k.done);
                    }
                    for r in &st.damaged {
                        clip.rect_filled(span(*r, strip), 0, k.error);
                    }
                }
                for f in o.failed.iter().filter(|f| f.0 == a.id) {
                    let r = span((f.1, f.2), strip);
                    clip.rect_filled(r, 0, k.error.gamma_multiply(0.35));
                    theme::hatch(&clip, r, 4.0, Stroke::new(1.5, k.error), 0.0);
                }
                for (id, b) in &running {
                    if *id == a.id {
                        busy(&clip, span(*b, strip), time_now);
                    }
                }
            }
            // The name stays readable while the bar is wider than the view.
            let text = Rect::from_min_max(pos2(bar.left().max(lane.left()) + 7.0, bar.top()), pos2(bar.right() - 4.0, bar.bottom() - 5.0));
            if text.width() > 24.0 {
                let (_, need) = o.done(n);
                let words = format!("{}  ·  {}", a.name, clock(info.time(a.stop) - info.time(a.start), false));
                let words = if a.is_empty() { format!("{}  ·  nothing painted", a.name) } else if need > 0 { words } else { a.name.clone() };
                theme::cut_text(&tl, text.left_center(), &words, regular(k.small), if a.enabled { k.text } else { k.text3 }, text.width());
            }
            if a.locked && bar.width() > 60.0 {
                tl.text(pos2(bar.right().min(lane.right()) - 10.0, bar.center().y - 2.0), Align2::CENTER_CENTER, icon::LOCK, theme::icons(11.0), k.text2);
            }
        }

        // Overview: always the whole video.
        p.rect_filled(over, 0, k.panel);
        let ox = |frame: usize| over.left() + (info.time(frame) / info.duration()) as f32 * over.width();
        for c in &o.coverage {
            let y = over.center().y;
            let r = Rect::from_min_max(pos2(ox(c.0), y - 2.0), pos2(ox(c.1).max(ox(c.0) + 1.0), y + 2.0));
            let color = match c.2 { State::Done => k.done, State::Part => k.warn, State::Missing => k.control_line, State::Idle => k.line };
            p.rect_filled(r, 0, color);
        }
        let shown = Rect::from_min_max(
            pos2(over.left() + (o.time.left / info.duration()) as f32 * over.width(), over.top() + 1.0),
            pos2(over.left() + (((o.time.left + o.time.width as f64 / o.time.pps) / info.duration()) as f32 * over.width()).min(over.width()), over.bottom() - 1.0));
        p.rect(shown, 3, k.text.gamma_multiply(0.07), Stroke::new(1.0, k.text3), StrokeKind::Inside);
        p.vline(ox(o.playhead), over.y_range(), Stroke::new(1.0, k.accent));

        // Markers.
        for (n, m) in o.extra.markers.iter().enumerate() {
            let x = scale.at(m.frame);
            if x < lane.left() - 60.0 || x > lane.right() + 10.0 {
                continue;
            }
            let color = MARKER_COLORS[m.color % MARKER_COLORS.len()].0;
            lp.vline(x, ruler.top()..=over.top(), Stroke::new(1.0, color.gamma_multiply(0.55)));
            let y = ruler.top() + 1.0;
            lp.add(Shape::convex_polygon(vec![pos2(x - 5.0, y), pos2(x + 5.0, y), pos2(x + 5.0, y + 7.0), pos2(x, y + 11.0), pos2(x - 5.0, y + 7.0)],
                                         color, Stroke::new(if o.marker == Some(n) { 1.5 } else { 0.0 }, k.text)));
        }

        // The playhead.
        let x = scale.at(o.playhead);
        if lane.x_range().expand(8.0).contains(x) {
            if cell >= 6.0 {
                let r = Rect::from_min_max(pos2(x, film.top()), pos2(scale.at(o.playhead + 1), over.top() - 1.0));
                lp.rect_filled(r, 0, k.accent.gamma_multiply(0.12));
            }
            lp.vline(x, ruler.top() + 12.0..=over.top() - 1.0, Stroke::new(1.5, k.accent));
            let y = ruler.bottom();
            lp.add(Shape::convex_polygon(vec![pos2(x - 6.0, y - 11.0), pos2(x + 6.0, y - 11.0), pos2(x + 6.0, y - 5.0), pos2(x, y), pos2(x - 6.0, y - 5.0)],
                                         k.accent, Stroke::NONE));
        }
        if let Some(f) = o.time.snapped {
            lp.vline(scale.at(f), ruler.bottom()..=over.top(), Stroke::new(1.0, k.warn));
        }
        p.vline(lane.left(), all.y_range(), Stroke::new(1.0, k.line));
        // What the rows are.
        for (y, words) in [(film.center().y, "Video"), (status.center().y, "Finished")] {
            p.text(pos2(all.left() + s.pad, y), Align2::LEFT_CENTER, words, regular(k.small), k.text3);
        }
        let (have, need) = o.coverage.iter().filter(|c| c.2 != State::Idle).fold((0, 0), |v, c| {
            (v.0 + if c.2 == State::Done { c.1 - c.0 } else { 0 }, v.1 + c.1 - c.0)
        });
        if need > 0 {
            p.text(pos2(lane.left() - 8.0, status.center().y), Align2::RIGHT_CENTER, percent(have, need), medium(k.small), k.text2);
        }

        // -- hovering: look without moving the playhead
        let hover = pointer.filter(|p| o.time.drag.is_none() && (film.contains(*p) || ruler.contains(*p) || status.contains(*p)));
        o.time.hover = hover.map(|p| scale.frame(p.x));
        if let (Some(at), Some(f)) = (hover, o.time.hover) {
            lp.vline(scale.at(f), film.y_range(), Stroke::new(1.0, k.text.gamma_multiply(0.7)));
            hover_card(ui, o, f, at.x, ruler.top(), lane);
        } else {
            o.thumbs.request(None);
        }

        // The left column, with its own controls.
        let mut act = None;
        let mut rename = None;
        for n in 0..o.doc.areas.len() {
            let row = row_rect(n);
            let head = Rect::from_min_max(row.min, pos2(lane.left(), row.bottom()));
            if head.bottom() <= list.top() + 4.0 || head.top() >= list.bottom() - 4.0 {
                continue;
            }
            let a = &o.doc.areas[n];
            let mut ui = ui.new_child(egui::UiBuilder::new().id_salt(("track", &a.id)).max_rect(head));
            ui.set_clip_rect(Rect::from_min_max(list.min, pos2(lane.left(), list.bottom())));
            let back = ui.interact(head, ui.scope_id().with("row"), Sense::click());
            back.widget_info(|| egui::WidgetInfo::selected(egui::Role::Button, true, n == o.doc.current, &a.name));
            if back.clicked() {
                select = Some(n);
            }
            if back.double_clicked() {
                rename = Some(n);
            }
            let (have, need) = o.done(n);
            theme::cut_text(ui.painter(), pos2(head.left() + s.pad, head.center().y), &a.name, if n == o.doc.current { medium(k.body) } else { regular(k.body) },
                            if a.enabled { k.text } else { k.text3 }, HEAD - s.pad - 82.0);
            if !a.is_empty() && a.enabled {
                ui.painter().text(pos2(head.right() - 48.0, head.center().y), Align2::RIGHT_CENTER, percent(have, need), regular(k.small),
                                  if have == need { k.done } else { k.text2 });
            }
            let mut x = head.right() - 24.0;
            for (what, glyph, label, on) in [
                ("lock", if a.locked { icon::LOCK } else { icon::UNLOCK }, if a.locked { "Unlock area" } else { "Lock area" }, a.locked),
                ("eye", if a.visible { icon::EYE } else { icon::EYE_OFF }, if a.visible { "Hide this area\nIts removal stays on, but neither paint nor result are shown." } else { "Show this area" }, !a.visible),
            ] {
                let spot = Rect::from_center_size(pos2(x + 11.0, head.center().y), vec2(21.0, 20.0));
                let r = ui.put(spot, |ui: &mut Ui| theme::sized_icon(ui, glyph, label, "", on, spot.size(), 13.0));
                if r.clicked() {
                    act = Some((n, what));
                }
                x -= 21.0;
            }
        }

        // -- consequences
        let context = r.clone();
        let at_menu = ui.input(|i| i.pointer.interact_pos()).map(|p| scale.frame(p.x));
        if let Some(n) = select && n != o.doc.current {
            o.doc.current = n;
            self.restain();
        }
        if blocked {
            self.may_edit();
        }
        if edited && let Some(o) = &mut self.open {
            o.cover();
            o.unsaved = true;
        }
        if let Some((d, true)) = released {
            match d {
                Drag::Edge { .. } | Drag::Move { .. } => self.changed(),
                Drag::Loop { .. } => self.replay(),
                Drag::Marker(_) => {
                    if let Some(o) = &mut self.open {
                        let kept = o.marker.and_then(|n| o.extra.markers.get(n)).map(|m| m.frame);
                        o.extra.markers.sort_by_key(|m| m.frame);
                        o.marker = o.extra.markers.iter().position(|m| Some(m.frame) == kept);
                    }
                }
                _ => {}
            }
        }
        if let Some((Drag::Marker(n), false)) = released {
            if marker_edit {
                self.dialog = Some(Dialog::Marker { n });
            } else if let Some(f) = self.open.as_ref().and_then(|o| o.extra.markers.get(n)).map(|m| m.frame) {
                self.seek(f);
            }
        }
        if let Some(f) = seek {
            if self.player.playing() && let Some(o) = &mut self.open {
                if o.playhead != f {
                    o.playhead = f;
                    self.play(true);
                }
            } else {
                self.seek(f);
            }
        }
        match act {
            Some((n, what)) => {
                if let Some(o) = &mut self.open {
                    let a = &mut o.doc.areas[n];
                    o.unsaved = true;
                    if what == "lock" {
                        a.locked ^= true;
                    } else {
                        a.visible ^= true;
                        self.restain();
                        self.changed();
                    }
                }
            }
            None => {}
        }
        if let (Some(n), Some(o)) = (rename, &self.open) {
            self.dialog = Some(Dialog::Rename { n, text: o.doc.areas[n].name.clone() });
        }
        if self.jobs.current.as_ref().is_some_and(|r| !r.busy.is_empty()) {
            ui.ctx().request_repaint_after(std::time::Duration::from_millis(60));
        }
        self.time_menu(&context, at_menu);
    }

    fn time_menu(&mut self, r: &egui::Response, at: Option<usize>) {
        let id = r.id.with("menu at");
        if r.secondary_clicked() && let Some(at) = at {
            r.ctx.data_mut(|d| d.insert_temp(id, at));
        }
        let mut go = None;
        r.context_menu(|ui| {
            ui.set_min_width(210.0);
            let at: usize = ui.data(|d| d.get_temp(id)).unwrap_or(0);
            for (words, command, moves) in [
                ("Go here", "", true), ("Add marker here", "marker", true), ("Loop starts here", "loop in", true),
                ("Loop ends here", "loop out", true), ("Preview a clip here", "preview", true), ("-", "", false),
                ("Area starts here", "area start", true), ("Area ends here", "area stop", true),
                ("Split area here", "area split", true), ("Duplicate area", "area duplicate", false), ("-", "", false),
                ("Zoom to loop range", "timeline range", false), ("Zoom to selected area", "timeline area", false),
                ("Show everything, or go back", "timeline fit", false),
            ] {
                if words == "-" {
                    ui.separator();
                } else if theme::menu_item(ui, "", words, keys(command)).clicked() {
                    go = Some((moves.then_some(at), command));
                    ui.close();
                }
            }
        });
        if let Some((to, command)) = go {
            if let Some(to) = to {
                self.seek(to);
            }
            if !command.is_empty() {
                self.run(command);
            }
        }
    }

    /// Time, playback and the timeline's own tools.
    fn transport(&mut self, ui: &mut Ui) {
        let k = t();
        let s = theme::sizes(ui);
        let (bar, _) = ui.allocate_exact_size(vec2(ui.available_width(), s.control + 10.0), Sense::hover());
        ui.painter().rect_filled(bar, 0, k.panel);
        ui.painter().hline(bar.x_range(), bar.bottom(), Stroke::new(1.0, k.line));
        let y = bar.center().y;
        let mut run = vec![];
        let on = self.open.is_some();
        // Left: where we are. A click makes it a field to type in.
        let (now, frame, end, len, state) = match &self.open {
            Some(o) => (o.info.time(o.playhead), o.playhead + 1, o.info.duration(), o.info.len(), Some(o.state(o.playhead))),
            None => (0.0, 0, 0.0, 0, None),
        };
        let left = Rect::from_min_size(pos2(bar.left() + 6.0, bar.top() + 4.0), vec2(214.0, bar.height() - 8.0));
        let r = ui.interact(left, ui.scope_id().with("clock"), if on { Sense::click() } else { Sense::hover() });
        r.widget_info(|| egui::WidgetInfo::labeled(egui::Role::Button, on, format!("Time {}, frame {frame} of {len}", clock(now, true))));
        ui.painter().rect_filled(left, k.radius, if r.hovered() { k.hover } else { k.back });
        let p = ui.painter().clone();
        let w = theme::digits(&p, pos2(left.left() + 8.0, y), &clock(now, true), medium(k.title), k.text);
        theme::digits(&p, pos2(left.left() + 16.0 + w, y + 0.5), &format!("{frame} / {len}"), regular(k.small), k.text2);
        theme::focus_ring(ui, &r);
        if r.on_hover_text(format!("Click to go to a time or frame (Ctrl+G)\nThe video lasts {}", clock(end, true))).clicked() {
            run.push("jump");
        }
        if let Some(st) = state && bar.width() > 1020.0 {
            let (words, glyph, color) = state_words(st);
            p.text(pos2(left.right() + 16.0, y), Align2::CENTER_CENTER, glyph, theme::icons(13.0), color);
            p.text(pos2(left.right() + 27.0, y), Align2::LEFT_CENTER, words, regular(k.small), k.text2);
        }
        // Middle: playback.
        let buttons = [
            (icon::FIRST, "first"), (icon::REWIND, "back 5"), (icon::BACK, "previous frame"), ("", "play"),
            (icon::FORWARD, "next frame"), (icon::FAST, "forward 5"), (icon::LAST, "last"),
        ];
        let step = s.control + 4.0;
        let wide = step * 7.0 + 12.0;
        let right_room = 318.0;
        let middle = (bar.center().x - wide / 2.0).max(left.right() + 8.0).min(bar.right() - right_room - wide - 128.0).max(left.right() + 8.0);
        let mut row = ui.new_child(egui::UiBuilder::new().id_salt("transport").max_rect(Rect::from_min_max(pos2(middle, y - s.control / 2.0), pos2(bar.right() - right_room, y + s.control / 2.0)))
                                   .layout(egui::Layout::left_to_right(egui::Align::Center)));
        row.spacing_mut().item_spacing.x = 2.0;
        row.add_enabled_ui(on, |ui| {
            for (glyph, id) in buttons {
                let playing = self.player.playing();
                let words = crate::app::COMMANDS.iter().find(|c| c.0 == id).map_or("", |c| c.1);
                let r = if id == "play" {
                    let size = vec2(step + 10.0, s.control);
                    let (rect, r) = ui.allocate_exact_size(size, Sense::click());
                    let fill = if r.is_pointer_button_down_on() { k.accent.gamma_multiply(0.8) } else if on { k.accent } else { k.raised };
                    ui.painter().rect_filled(rect, k.radius, fill);
                    theme::paint_icon(ui, rect.center(), if playing { icon::PAUSE } else { icon::PLAY }, 15.0, k.on_accent);
                    theme::focus_ring(ui, &r);
                    theme::describe(r, if playing { "Pause" } else { "Play" }, keys(id), None, on)
                } else {
                    icon_button(ui, glyph, words, keys(id), false)
                };
                if r.clicked() {
                    run.push(id);
                }
            }
            ui.add_space(6.0);
            let r = icon_button(ui, icon::REPEAT, &format!("Repeat: {}", Repeat::ALL.iter().find(|r| r.0 == self.repeat).map_or("", |r| r.1)), "", self.repeat != Repeat::Off);
            egui::Popup::menu(&r).align(egui::RectAlign::TOP_START).show(|ui| {
                ui.set_min_width(190.0);
                for (mode, name, about) in Repeat::ALL {
                    if theme::menu_item(ui, if mode == self.repeat { icon::CHECK } else { " " }, name, "").on_hover_text(about).clicked() {
                        self.repeat = mode;
                        run.push("replay");
                        ui.close();
                    }
                }
            });
            let r = theme::text_button(ui, "", &format!("{}×", self.speed), "Playback speed", "Ctrl+Up / Down");
            egui::Popup::menu(&r).align(egui::RectAlign::TOP_START).show(|ui| {
                for v in [0.25, 0.5, 1.0, 1.5, 2.0, 4.0] {
                    if theme::menu_item(ui, if v == self.speed { icon::CHECK } else { " " }, &format!("{v}×"), "").clicked() {
                        self.speed = v;
                        run.push("replay");
                        ui.close();
                    }
                }
            });
        });
        // Right: the timeline's tools.
        let mut right = ui.new_child(egui::UiBuilder::new().id_salt("timetools").max_rect(Rect::from_min_max(pos2(bar.right() - right_room, y - s.control / 2.0), pos2(bar.right() - 6.0, y + s.control / 2.0)))
                                     .layout(egui::Layout::right_to_left(egui::Align::Center)));
        right.spacing_mut().item_spacing.x = 2.0;
        right.add_enabled_ui(on, |ui| {
            if icon_button(ui, icon::WIDTH, "Show the whole video, or go back\nAlso a double click on the ruler", keys("timeline fit"), false).clicked() {
                run.push("timeline fit");
            }
            if let Some(o) = &mut self.open {
                let low = o.time.smallest(&o.info);
                let high = (o.time.width as f64 * 0.4 * o.info.len() as f64 / o.info.duration().max(0.001)).max(low * 1.01);
                let mut v = (o.time.pps.max(low) / low).ln() / (high / low).ln();
                let r = theme::slider(ui, &mut v, 0.0..=1.0, 0.0, false, 96.0, "Timeline zoom");
                if r.on_hover_text("Timeline zoom (Ctrl + mouse wheel)").changed() {
                    let to = low * (high / low).powf(v);
                    let by = to / o.time.pps;
                    o.time.zoom(&o.info, by, None, o.playhead);
                }
            }
            ui.add_space(4.0);
            for (glyph, id, label, on) in [
                (icon::SCISSORS, "area split", "Split the area at the playhead", false),
                (icon::MARKER, "marker", "Add a marker here", false),
                (icon::FOLLOW, "follow", "Follow the playhead while playing", self.prefs.follow),
                (icon::MAGNET, "snap", "Snap to playhead, markers, scenes and areas\nHold Alt while dragging to place freely", self.prefs.snap),
            ] {
                if icon_button(ui, glyph, label, keys(id), on).clicked() {
                    run.push(id);
                }
            }
        });
        for id in run {
            if id == "replay" { self.replay() } else { self.run(id) }
        }
    }
}

pub fn percent(have: usize, need: usize) -> String {
    // Never says 100 % while something is missing.
    let v = if have >= need { 100 } else { (have * 100 / need.max(1)).min(99) };
    format!("{v} %")
}

fn draw_ruler(p: &egui::Painter, r: Rect, s: &Scale, (first, last): (usize, usize)) {
    let k = t();
    p.hline(r.x_range(), r.bottom(), Stroke::new(1.0, k.line));
    let cell = s.cell();
    let low = Stroke::new(1.0, k.text3);
    let high = Stroke::new(1.0, k.control_line);
    if cell >= 7.0 {
        // Single frames, where they really are.
        let every = [1, 2, 5, 10, 20].into_iter().find(|&n| cell * n as f32 >= 76.0).unwrap_or(20);
        for f in first..=last.min(s.info.len() - 1) {
            let x = s.at(f);
            let main = f % every == 0;
            p.vline(x, r.bottom() - if main { 9.0 } else { 4.0 }..=r.bottom(), if main { low } else { high });
            if main {
                p.text(pos2(x + 4.0, r.top() + 7.0), Align2::LEFT_CENTER, format!("{} · {}", clock(s.info.time(f), true), f + 1), regular(9.5), k.text2);
            }
        }
        return;
    }
    const STEPS: [f64; 17] = [0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0, 15.0, 30.0, 60.0, 120.0, 300.0, 600.0, 900.0, 1800.0, 3600.0, 7200.0];
    let step = STEPS.into_iter().find(|v| v * s.pps >= 74.0).unwrap_or(14400.0);
    let parts = if [0.2, 2.0, 120.0, 7200.0].contains(&step) { 4 } else if step == 15.0 || step == 30.0 || step == 900.0 || step == 1800.0 { 3 } else { 5 };
    let mut n = (s.left / step).floor() as i64;
    loop {
        let time = n as f64 * step;
        let x = s.x(time);
        if x > r.right() || time > s.info.duration() {
            break;
        }
        p.vline(x, r.bottom() - 9.0..=r.bottom(), low);
        let words = if step < 1.0 { format!("{}.{}", clock(time + 1e-6, false), (time * 10.0).round() as i64 % 10) } else { clock(time, false) };
        p.text(pos2(x + 4.0, r.top() + 7.0), Align2::LEFT_CENTER, words, regular(10.0), k.text2);
        for m in 1..parts {
            let x = s.x(time + step * m as f64 / parts as f64);
            p.vline(x, r.bottom() - 4.0..=r.bottom(), high);
        }
        n += 1;
    }
}

fn hover_card(ui: &Ui, o: &mut Open, f: usize, x: f32, bottom: f32, lane: Rect) {
    let k = t();
    let exact = o.thumbs.near(f, 0);
    let picture = o.thumbs.get(f, 0).map(|id| (f, id)).or_else(|| o.thumbs.stand_in(f, usize::MAX));
    o.thumbs.request(Some(exact));
    let high = 108.0;
    let wide = high * o.thumbs.aspect;
    let names: Vec<(&str, bool)> = o.doc.areas.iter().filter(|a| a.active(f) && !a.is_empty())
        .map(|a| (a.name.as_str(), o.look.as_ref().is_some_and(|l| l.areas.get(&a.id).is_some_and(|s| s.has(f))))).collect();
    let marker = o.extra.markers.iter().find(|m| m.frame == f);
    let lines = names.len().min(4) + usize::from(marker.is_some());
    let size = vec2(wide.max(170.0) + 12.0, high + 44.0 + lines as f32 * 15.0);
    let at = pos2((x - size.x / 2.0).clamp(lane.left() + 4.0, (lane.right() - size.x - 4.0).max(lane.left())), bottom - size.y - 52.0);
    let card = Rect::from_min_size(at, size);
    let p = ui.ctx().layer_painter(egui::LayerId::new(egui::Order::Tooltip, egui::Id::unique("hover card")));
    p.rect(card, 6, k.raised, Stroke::new(1.0, k.control_line), StrokeKind::Inside);
    let frame = Rect::from_min_size(card.min + vec2((size.x - wide) / 2.0, 6.0), vec2(wide, high));
    p.rect_filled(frame, 2, k.viewport);
    if let Some((which, id)) = picture {
        p.image(id, frame, Rect::from_min_max(Pos2::ZERO, pos2(1.0, 1.0)), if which == f { Color32::WHITE } else { Color32::from_gray(110) });
    }
    let mut y = frame.bottom() + 12.0;
    let left = card.left() + 8.0;
    let w = theme::digits(&p, pos2(left, y), &clock(o.info.time(f), true), medium(k.body), k.text);
    p.text(pos2(left + w + 8.0, y), Align2::LEFT_CENTER, format!("Frame {}", f + 1), regular(k.small), k.text2);
    y += 16.0;
    let (words, glyph, color) = state_words(o.state(f));
    p.text(pos2(left + 6.0, y), Align2::CENTER_CENTER, glyph, theme::icons(12.0), color);
    p.text(pos2(left + 16.0, y), Align2::LEFT_CENTER, words, regular(k.small), k.text2);
    for (name, done) in names.into_iter().take(4) {
        y += 15.0;
        p.text(pos2(left + 16.0, y), Align2::LEFT_CENTER, format!("{name}: {}", if done { "finished" } else { "not cleaned yet" }), regular(k.small), k.text2);
    }
    if let Some(m) = marker {
        y += 15.0;
        p.rect_filled(Rect::from_center_size(pos2(left + 6.0, y), vec2(7.0, 7.0)), CornerRadius::same(1), MARKER_COLORS[m.color % 5].0);
        p.text(pos2(left + 16.0, y), Align2::LEFT_CENTER, &m.name, regular(k.small), k.text);
    }
}
