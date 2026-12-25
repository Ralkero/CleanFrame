//! The picture: zoom, painting, comparing and the magnifier.

use crate::app::{Compare, MaskView, State, Studio, Tool, keys, resize};
use crate::gpu::{Pane, Uniforms};
use crate::mask::Rect as Area;
use crate::media::Info;
use crate::theme::{self, icon, icon_button, medium, regular, t};
use egui::{Align2, Color32, CursorIcon, Event, PointerButton, Pos2, Rect, Sense, Shape, Stroke, StrokeKind, Ui, pos2, vec2};
use std::sync::Arc;

#[derive(Default)]
pub struct View {
    /// Screen pixels per video pixel, or nothing to fit the window.
    pub zoom: Option<f32>,
    /// What is in the middle, in upright video pixels.
    center: Option<(f32, f32)>,
    /// The way of painting that is going on, and where it was last.
    pub(crate) act: Option<Act>,
    last: Option<(f32, f32)>,
    outline: Vec<(f32, f32)>,
    pub now: f32,
    map: Option<Map>,
}

impl View {
    /// Where a video pixel is in the window.
    pub fn place(&self, v: (f32, f32)) -> Option<Pos2> {
        self.map.map(|m| m.screen(v))
    }

    /// The room for the picture, in the window.
    pub fn pane(&self) -> Rect {
        self.map.map_or(Rect::ZERO, |m| m.pane)
    }

    pub fn look_at(&mut self, center: (f32, f32), zoom: f32) {
        (self.center, self.zoom) = (Some(center), Some(zoom));
    }
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub(crate) enum Act {
    Paint { erase: bool, protect: bool },
    Box { erase: bool },
    Lasso { erase: bool },
    Pan,
    Size,
    Split,
}

/// Between the screen and the video.
#[derive(Clone, Copy)]
struct Map {
    pane: Rect,
    ppp: f32,
    zoom: f32,
    center: (f32, f32),
    shown: (f32, f32),
    size: (f32, f32),
    sar: f32,
    turn: (f32, f32),
}

impl Map {
    fn new(info: &Info, pane: Rect, ppp: f32, zoom: f32, center: (f32, f32)) -> Self {
        let turn = (-(info.rotation as f32)).to_radians().sin_cos();
        Self { pane, ppp, zoom, center, shown: info.display(), size: (info.w as f32, info.h as f32),
               sar: info.sar.0 as f32 / info.sar.1 as f32, turn }
    }

    /// Upright picture coordinates of a point on screen.
    fn upright(&self, p: Pos2) -> (f32, f32) {
        let d = (p - self.pane.center()) * self.ppp / self.zoom;
        (d.x + self.center.0, d.y + self.center.1)
    }

    fn video(&self, p: Pos2) -> (f32, f32) {
        let (ux, uy) = self.upright(p);
        let (x, y) = (ux - self.shown.0 / 2.0, uy - self.shown.1 / 2.0);
        let (sin, cos) = self.turn;
        ((x * cos + y * sin) / self.sar + self.size.0 / 2.0, -x * sin + y * cos + self.size.1 / 2.0)
    }

    fn from_video(&self, (vx, vy): (f32, f32)) -> (f32, f32) {
        let (sin, cos) = self.turn;
        let (a, b) = ((vx - self.size.0 / 2.0) * self.sar, vy - self.size.1 / 2.0);
        (a * cos - b * sin + self.shown.0 / 2.0, a * sin + b * cos + self.shown.1 / 2.0)
    }

    fn screen(&self, v: (f32, f32)) -> Pos2 {
        let (x, y) = self.from_video(v);
        self.pane.center() + vec2(x - self.center.0, y - self.center.1) * self.zoom / self.ppp
    }

    fn uniforms(&self) -> Uniforms {
        let (sin, cos) = self.turn;
        let (w, h) = (self.pane.width() * self.ppp, self.pane.height() * self.ppp);
        let o = self.video(self.pane.min);
        let z = self.zoom;
        Uniforms {
            m: [cos / z / self.sar, sin / z / self.sar, -sin / z, cos / z],
            t: [o.0, o.1, z, 0.0],
            size: [self.size.0, self.size.1, w, h],
            yuv: [0.0; 4],
            k: [0.0; 4],
            view: [0.0; 4],
            show: [0.0; 4],
            more: [0.0; 4],
        }
    }

    /// A circle of video pixels, as it looks on screen.
    fn ring(&self, at: (f32, f32), radius: f32) -> Vec<Pos2> {
        (0..64).map(|k| {
            let (s, c) = (k as f32 / 64.0 * std::f32::consts::TAU).sin_cos();
            self.screen((at.0 + radius * c, at.1 + radius * s))
        }).collect()
    }
}

fn dashes(p: &egui::Painter, points: &[Pos2], stroke: Stroke) {
    let mut closed = points.to_vec();
    closed.extend(points.first());
    p.extend(Shape::dashed_line(&closed, stroke, 4.0, 3.0));
}

impl Studio {
    pub fn viewport(&mut self, ui: &mut Ui) {
        self.viewbar(ui);
        let mut pane = ui.available_rect_before_wrap();
        // Whole screen pixels, so that the picture is not blurred by half of one.
        let ppp = ui.ctx().pixels_per_point();
        pane.min = (pane.min.to_vec2() * ppp).round().to_pos2() / ppp;
        pane.max = (pane.max.to_vec2() * ppp).floor().to_pos2() / ppp;
        ui.painter().rect_filled(pane, 0, t().viewport);
        if self.open.is_none() {
            return self.welcome(ui, pane);
        }
        theme::spot(ui.ctx(), "viewport", pane);
        let side = self.compare == Compare::Side;
        let half = vec2(((pane.width() - 2.0) / 2.0 * ppp).floor() / ppp, pane.height());
        let panes = if side {
            vec![Rect::from_min_size(pane.min, half), Rect::from_min_size(pos2(pane.max.x - half.x, pane.min.y), half)]
        } else {
            vec![pane]
        };
        let r = ui.interact(pane, ui.scope_id().with("picture"), Sense::click_and_drag());
        r.widget_info(|| egui::WidgetInfo::labeled(egui::Role::Image, true, "Video"));
        let latest = ui.input(|i| i.pointer.latest_pos());
        let inside = latest.filter(|p| r.contains_pointer() && pane.contains(*p));
        let playing = self.player.playing();
        let modifiers = ui.input(|i| i.modifiers);
        let Some(o) = &mut self.open else { return };
        let info = o.info.clone();
        let (dw, dh) = info.display();
        let fit = (panes[0].width() * ppp / dw).min(panes[0].height() * ppp / dh) * 0.985;
        // The map of the pane the pointer is in.
        let under = latest.and_then(|p| panes.iter().position(|r| r.contains(p))).unwrap_or(0);
        let settle = |o: &mut crate::app::Open| {
            if let Some(z) = o.view.zoom {
                o.view.zoom = Some(z.clamp(fit.min(1.0) * 0.5, 40.0));
            }
            let z = o.view.zoom.unwrap_or(fit);
            let mut c = o.view.center.unwrap_or((dw / 2.0, dh / 2.0));
            // The picture cannot be lost: its edge stays within the middle of the pane.
            let room = |size: f32, all: f32, v: f32| if size * z <= all { size / 2.0 } else { v.clamp(0.0, size) };
            c = (room(dw, panes[0].width() * ppp, c.0), room(dh, panes[0].height() * ppp, c.1));
            if o.view.zoom.is_none() {
                c = (dw / 2.0, dh / 2.0);
            }
            o.view.center = Some(c);
            o.view.now = z;
            (z, c)
        };
        let (z, c) = settle(o);
        let mut map = Map::new(&info, panes[under.min(panes.len() - 1)], ppp, z, c);

        // -- wheel
        if let Some(at) = inside {
            let turns: Vec<_> = ui.input(|i| i.events.iter().filter_map(|e| match e {
                Event::MouseWheel { delta, unit, modifiers, .. } => {
                    let d = if delta.y != 0.0 { delta.y } else { delta.x };
                    Some((if *unit == egui::MouseWheelUnit::Point { d / 50.0 } else { d }, *modifiers))
                }
                _ => None,
            }).collect());
            for (d, m) in turns {
                if m.shift || m.alt {
                    self.prefs.brush = resize(self.prefs.brush, d.signum() as i32);
                    continue;
                }
                let still = map.upright(at);
                let to = (map.zoom * 1.2f32.powf(d)).clamp(fit.min(1.0) * 0.5, 40.0);
                // Passing the size that fits stops there.
                let to = if (map.zoom < fit) != (to < fit) && (map.zoom - fit).abs() > 1e-4 { fit } else { to };
                o.view.zoom = if (to - fit).abs() < 1e-4 { None } else { Some(to) };
                let d = (at - map.pane.center()) * ppp / to;
                o.view.center = Some((still.0 - d.x, still.1 - d.y));
                let (z, c) = settle(o);
                map = Map::new(&info, map.pane, ppp, z, c);
            }
        }

        // -- buttons
        let split_at = match self.compare {
            Compare::SplitV => Some(pane.left() + self.split * pane.width()),
            Compare::SplitH => Some(pane.top() + self.split * pane.height()),
            _ => None,
        };
        let across = self.compare == Compare::SplitV;
        let on_split = move |p: Pos2| split_at.is_some_and(|s| ((if across { p.x } else { p.y }) - s).abs() < 6.0);
        let events: Vec<Event> = ui.input(|i| i.events.iter().filter(|e| matches!(e, Event::PointerMoved(_) | Event::PointerButton { .. })).cloned().collect());
        let mut start: Option<(Act, Pos2)> = None;
        let mut finished = None;
        let mut dirty = Area::default();
        for e in events {
            match e {
                Event::PointerButton { pos, button, pressed: true, modifiers } if inside.is_some() && pane.contains(pos) && o.view.act.is_none() => {
                    let erase = modifiers.command;
                    let act = match button {
                        PointerButton::Middle => Act::Pan,
                        PointerButton::Secondary if modifiers.alt => Act::Size,
                        PointerButton::Primary if on_split(pos) => Act::Split,
                        PointerButton::Primary => match self.tool {
                            Tool::Hand => Act::Pan,
                            Tool::Brush => Act::Paint { erase, protect: false },
                            Tool::Erase => Act::Paint { erase: !erase, protect: false },
                            Tool::Protect => Act::Paint { erase, protect: true },
                            Tool::Rectangle => Act::Box { erase },
                            Tool::Lasso => Act::Lasso { erase },
                        },
                        _ => continue,
                    };
                    let changes = matches!(act, Act::Paint { protect: false, .. } | Act::Box { .. } | Act::Lasso { .. });
                    if changes && (playing || o.doc.area().locked) {
                        start = Some((act, pos));
                        continue;
                    }
                    let at = map.video(pos);
                    o.view.act = Some(act);
                    if let Act::Paint { erase, protect } = act {
                        if !protect {
                            o.doc.checkpoint(if erase { "Erase" } else { "Paint" });
                        }
                        let from = if modifiers.shift { o.view.last.unwrap_or(at) } else { at };
                        dirty = dirty.union(&o.doc.stroke(from, at, self.prefs.brush, erase, protect));
                    }
                    if matches!(act, Act::Box { .. } | Act::Lasso { .. }) {
                        o.view.outline = vec![at];
                    }
                    o.view.last = Some(at);
                }
                Event::PointerMoved(pos) => {
                    let Some(act) = o.view.act else { continue };
                    let at = map.video(pos);
                    let last = o.view.last.unwrap_or(at);
                    match act {
                        Act::Paint { erase, protect } => {
                            dirty = dirty.union(&o.doc.stroke(last, at, self.prefs.brush, erase, protect));
                            o.view.last = Some(at);
                        }
                        Act::Pan => {
                            let (a, b) = (map.from_video(last), map.from_video(at));
                            o.view.center = o.view.center.map(|c| (c.0 + a.0 - b.0, c.1 + a.1 - b.1));
                            if o.view.zoom.is_none() {
                                o.view.zoom = Some(map.zoom);
                            }
                            let (z, c) = settle(o);
                            map = Map::new(&info, map.pane, ppp, z, c);
                            o.view.last = Some(map.video(pos));
                        }
                        Act::Size => {
                            let by = (map.screen(at) - map.screen(last)).x * ppp / map.zoom;
                            self.prefs.brush = (self.prefs.brush + by).clamp(1.0, 600.0);
                            o.view.last = Some(at);
                        }
                        Act::Split => {
                            let v = if self.compare == Compare::SplitV { (pos.x - pane.left()) / pane.width() } else { (pos.y - pane.top()) / pane.height() };
                            self.split = v.clamp(0.02, 0.98);
                        }
                        Act::Lasso { .. } => {
                            if (at.0 - last.0).hypot(at.1 - last.1) * map.zoom > 1.5 {
                                o.view.outline.push(at);
                                o.view.last = Some(at);
                            }
                        }
                        Act::Box { .. } => {
                            o.view.outline.truncate(1);
                            o.view.outline.push(at);
                        }
                    }
                }
                Event::PointerButton { pressed: false, .. } => finished = o.view.act.take().or(finished),
                _ => {}
            }
        }
        let mut changed = false;
        if !dirty.empty() {
            o.stale = o.stale.union(&dirty);
        }
        if let Some(act) = finished {
            let shape = std::mem::take(&mut o.view.outline);
            match act {
                Act::Box { erase } if shape.len() == 2 => {
                    // Straight on screen, also for a rotated video. On whole pixels.
                    let (a, b) = (shape[0], shape[1]);
                    let r = |v: f32| v.round();
                    let corners = [(r(a.0), r(a.1)), (r(b.0), r(a.1)), (r(b.0), r(b.1)), (r(a.0), r(b.1))];
                    o.doc.checkpoint(if erase { "Erase rectangle" } else { "Rectangle" });
                    let d = o.doc.polygon(&corners, erase, false);
                    if d.empty() { o.doc.uncheck() } else { changed = true }
                    o.stale = o.stale.union(&d);
                }
                Act::Lasso { erase } if shape.len() > 2 => {
                    o.doc.checkpoint(if erase { "Erase outline" } else { "Lasso" });
                    let d = o.doc.polygon(&shape, erase, false);
                    o.stale = o.stale.union(&d);
                    changed = true;
                }
                Act::Paint { protect: false, .. } => changed = true,
                _ => {}
            }
            if changed {
                let w = o.doc.w;
                o.doc.area_mut().tighten(w);
            }
        }
        if changed {
            self.changed();
        }
        if let Some((_, at)) = start {
            if playing {
                self.play(false);
            } else {
                self.may_edit();
            }
            _ = at;
        }
        if let Some(o) = &mut self.open {
            o.view.map = Some(map);
        }
        self.stain();

        // -- drawing
        let Some(o) = &self.open else { return };
        let Some(shown) = &o.shown else {
            ui.painter().text(pane.center(), Align2::CENTER_CENTER, "Reading the video…", regular(t().body), t().text2);
            return;
        };
        let inactive = !o.doc.area().active(o.playhead);
        let look = if self.overlaid() && !playing { self.prefs.overlay * if inactive { 0.35 } else { 1.0 } } else { 0.0 };
        let fill = |u: &mut Uniforms, mode: f32, split: f32| {
            let c = shown.frame.color;
            let peak = if c.wide() { 65535.0 } else { 255.0 };
            u.yuv = c.scales().map(|v| v / peak);
            let (cw, ch) = shown.frame.plane_size(1);
            u.k = [c.kr, c.kb, cw as f32, ch as f32];
            u.view = [mode, split, look, self.gain];
            u.show = self.show.map(|v| v as u8 as f32);
            let kind = match self.mask_view { MaskView::Layers => 0.0, MaskView::Effective => 1.0, MaskView::Blend if look > 0.0 => 2.0, _ => 0.0 };
            u.more = [(self.show_protect && o.doc.protect_used) as u8 as f32, kind, self.grid as u8 as f32, 0.0];
        };
        let original = self.hold_original;
        for (n, rect) in panes.iter().enumerate() {
            let m = Map { pane: *rect, ..map };
            let mut u = m.uniforms();
            let (mode, split) = match self.compare {
                _ if original => (0.0, 0.0),
                Compare::Original => (0.0, 0.0),
                Compare::Cleaned => (1.0, 0.0),
                Compare::SplitV => (2.0, self.split * rect.width() * ppp),
                Compare::SplitH => (3.0, self.split * rect.height() * ppp),
                Compare::Side => (n as f32, 0.0),
                Compare::Difference => (4.0, 0.0),
            };
            fill(&mut u, mode, split);
            ui.painter().add(egui_wgpu::Callback::new_paint_callback(*rect, Pane {
                gpu: self.gpu.clone(), slot: shown.slot.clone(), marks: o.marks.clone(), uniforms: u, number: n,
            }));
        }
        let p = ui.painter().with_clip_rect(pane);
        let k = t();
        let tag = |at: Pos2, align: Align2, words: &str| {
            let g = p.layout_no_wrap(words.into(), medium(k.small), k.text);
            let r = align.anchor_size(at, g.size() + vec2(14.0, 7.0));
            p.rect_filled(r, 4, k.back.gamma_multiply(0.82));
            p.galley(r.min + vec2(7.0, 3.5), g, k.text);
        };
        if original {
            tag(pane.left_top() + vec2(10.0, 10.0), Align2::LEFT_TOP, "Original");
        } else if let Some(s) = split_at {
            let v = self.compare == Compare::SplitV;
            let line = Stroke::new(1.5, Color32::WHITE);
            if v { p.vline(s, pane.y_range(), line) } else { p.hline(pane.x_range(), s, line) };
            let knob = if v { pos2(s, pane.center().y) } else { pos2(pane.center().x, s) };
            p.circle(knob, 9.0, Color32::WHITE, Stroke::new(1.0, k.back));
            p.text(knob, Align2::CENTER_CENTER, if v { icon::WIDTH } else { "\u{e1ca}" }, theme::icons(12.0), k.back);
            let gap = 10.0;
            if v {
                tag(pos2(s - gap, pane.top() + gap), Align2::RIGHT_TOP, "Original");
                tag(pos2(s + gap, pane.top() + gap), Align2::LEFT_TOP, "Cleaned");
            } else {
                tag(pos2(pane.left() + gap, s - gap), Align2::LEFT_BOTTOM, "Original");
                tag(pos2(pane.left() + gap, s + gap), Align2::LEFT_TOP, "Cleaned");
            }
        } else if side {
            tag(panes[0].left_top() + vec2(10.0, 10.0), Align2::LEFT_TOP, "Original");
            tag(panes[1].left_top() + vec2(10.0, 10.0), Align2::LEFT_TOP, "Cleaned");
        } else if self.compare != Compare::Cleaned {
            tag(pane.left_top() + vec2(10.0, 10.0), Align2::LEFT_TOP, if self.compare == Compare::Original { "Original" } else { "Difference" });
        }
        // Say when the picture is not what it seems to be.
        let state = o.state(shown.index);
        if self.compare != Compare::Original && !original && !playing && o.looked && matches!(state, State::Missing | State::Part) {
            tag(pane.left_bottom() + vec2(10.0, -10.0), Align2::LEFT_BOTTOM,
                if state == State::Part { "Some areas are not cleaned here yet" } else { "Not cleaned here yet, so this is the original" });
        } else if inactive && self.overlay && !o.doc.area().is_empty() && !playing {
            tag(pane.left_bottom() + vec2(10.0, -10.0), Align2::LEFT_BOTTOM, "The selected area is not active at this frame");
        }

        // -- the pointer
        let act = o.view.act;
        let mut pixel = None;
        if let Some(at) = latest.filter(|_| inside.is_some() || act.is_some()) {
            let v = map.video(at);
            let within = v.0 >= 0.0 && v.1 >= 0.0 && v.0 < info.w as f32 && v.1 < info.h as f32;
            if within {
                pixel = Some((v.0 as usize, v.1 as usize, shown.frame.rgb(v.0 as usize, v.1 as usize)));
            }
            let paints = matches!(self.tool, Tool::Brush | Tool::Erase | Tool::Protect);
            if matches!(act, Some(Act::Split)) || act.is_none() && on_split(at) {
                ui.set_cursor_icon(if self.compare == Compare::SplitV { CursorIcon::ResizeHorizontal } else { CursorIcon::ResizeVertical });
            } else if matches!(act, Some(Act::Pan)) {
                ui.set_cursor_icon(CursorIcon::Grabbing);
            } else if self.tool == Tool::Hand {
                ui.set_cursor_icon(CursorIcon::Grab);
            } else if paints && within {
                ui.set_cursor_icon(CursorIcon::None);
                let radius = self.prefs.brush / 2.0;
                let erase = (self.tool == Tool::Erase) != modifiers.command;
                let ring = map.ring(v, radius);
                let color = if self.tool == Tool::Protect && !erase { k.protect } else { Color32::WHITE };
                let s = o.doc.settings(o.doc.current);
                if self.tool != Tool::Protect && !erase && s.expand != 0 && self.show[1] {
                    let grown = radius + s.expand as f32;
                    if grown > 0.3 {
                        dashes(&p, &map.ring(v, grown), Stroke::new(1.0, k.expand));
                    }
                }
                p.add(Shape::closed_line(ring.clone(), Stroke::new(3.0, Color32::from_black_alpha(150))));
                p.add(Shape::closed_line(ring, Stroke::new(1.4, color)));
                let c = map.screen(v);
                if erase {
                    p.line_segment([c - vec2(4.0, 0.0), c + vec2(4.0, 0.0)], Stroke::new(1.5, Color32::WHITE));
                } else if self.prefs.brush * map.zoom / ppp < 14.0 {
                    // Too small to aim with the ring alone.
                    for d in [vec2(1.0, 0.0), vec2(-1.0, 0.0), vec2(0.0, 1.0), vec2(0.0, -1.0)] {
                        let from = c + d * (self.prefs.brush * map.zoom / ppp / 2.0 + 4.0);
                        p.line_segment([from, from + d * 7.0], Stroke::new(3.0, Color32::from_black_alpha(150)));
                        p.line_segment([from, from + d * 7.0], Stroke::new(1.2, Color32::WHITE));
                    }
                }
                if act == Some(Act::Size) || modifiers.alt || modifiers.shift {
                    tag(c + vec2(0.0, self.prefs.brush * map.zoom / ppp / 2.0 + 10.0), Align2::CENTER_TOP, &format!("{:.0} px", self.prefs.brush));
                }
            } else if within {
                ui.set_cursor_icon(CursorIcon::Crosshair);
            }
            if let Some(Act::Box { erase } | Act::Lasso { erase }) = act {
                let shape = &o.view.outline;
                let line: Vec<Pos2> = if matches!(act, Some(Act::Box { .. })) && shape.len() == 2 {
                    let (a, b) = (shape[0], shape[1]);
                    vec![a, (b.0, a.1), b, (a.0, b.1)].into_iter().map(|v| map.screen((v.0.round(), v.1.round()))).collect()
                } else {
                    shape.iter().map(|v| map.screen(*v)).collect()
                };
                let color = if erase { Color32::WHITE } else { k.paint };
                p.add(Shape::closed_line(line.clone(), Stroke::new(3.0, Color32::from_black_alpha(130))));
                p.add(Shape::closed_line(line, Stroke::new(1.4, color)));
                if let (Act::Box { .. }, 2) = (act.unwrap_or(Act::Pan), shape.len()) {
                    let (w, h) = ((shape[1].0.round() - shape[0].0.round()).abs(), (shape[1].1.round() - shape[0].1.round()).abs());
                    tag(at + vec2(14.0, 14.0), Align2::LEFT_TOP, &format!("{w:.0} × {h:.0} px"));
                }
            }
            if self.magnifier && within {
                self.magnify(ui, &map, at, v, pane, |u| {
                    // Both versions next to each other where there are two.
                    let mode = if original || self.compare == Compare::Original || !shown.cleaned { (!original && self.compare != Compare::Original) as u8 as f32 } else { 2.0 };
                    fill(u, mode, u.size[2] / 2.0);
                }, shown.cleaned && !original && self.compare != Compare::Original, (o.marks.clone(), shown.slot.clone()));
            }
        }
        if act.is_some() && r.dragged() {
            ui.ctx().request_repaint();
        }
        self.pixel = pixel;
        if !modifiers.alt && finished != Some(Act::Size) {
            self.picture_menu(&r);
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn magnify(&self, ui: &Ui, map: &Map, at: Pos2, v: (f32, f32), pane: Rect, fill: impl Fn(&mut Uniforms), two: bool,
               (marks, slot): (Arc<crate::gpu::Marks>, Arc<crate::gpu::Slot>)) {
        let k = t();
        let side = 232.0f32.min(pane.height() * 0.6);
        let size = vec2(side, side);
        let corner = match self.magnifier_fixed {
            Some(_) => {
                // Moves out of the way when the pointer comes near.
                let right = pos2(pane.right() - side - 12.0, pane.top() + 12.0);
                if Rect::from_min_size(right, size).expand(30.0).contains(at) { pane.min + vec2(12.0, 12.0) } else { right }
            }
            None => {
                let x = if at.x + 28.0 + side < pane.right() { at.x + 28.0 } else { at.x - 28.0 - side };
                let y = if at.y + 28.0 + side < pane.bottom() { at.y + 28.0 } else { at.y - 28.0 - side };
                pos2(x.max(pane.left()), y.max(pane.top()))
            }
        };
        let corner = (corner.to_vec2() * map.ppp).round().to_pos2() / map.ppp;
        let rect = Rect::from_min_size(corner, (size * map.ppp).round() / map.ppp);
        let p = ui.ctx().layer_painter(egui::LayerId::new(egui::Order::Foreground, egui::Id::unique("magnifier"))).with_clip_rect(rect.expand(2.0));
        let m = Map { pane: rect, zoom: self.magnify, center: map.from_video(v), ..*map };
        let mut u = m.uniforms();
        u.t[3] = 1.0;
        fill(&mut u);
        p.add(egui_wgpu::Callback::new_paint_callback(rect, Pane { gpu: self.gpu.clone(), slot, marks, uniforms: u, number: 2 }));
        p.rect_stroke(rect, 0, Stroke::new(1.5, k.text2), StrokeKind::Outside);
        // The pixel under the pointer, exactly.
        let c = [(v.0.floor(), v.1.floor()), (v.0.floor() + 1.0, v.1.floor()), (v.0.floor() + 1.0, v.1.floor() + 1.0), (v.0.floor(), v.1.floor() + 1.0)]
            .map(|v| m.screen(v)).to_vec();
        p.add(Shape::closed_line(c.clone(), Stroke::new(3.0, Color32::from_black_alpha(160))));
        p.add(Shape::closed_line(c, Stroke::new(1.2, Color32::WHITE)));
        if matches!(self.tool, Tool::Brush | Tool::Erase | Tool::Protect) {
            dashes(&p, &m.ring(v, self.prefs.brush / 2.0), Stroke::new(1.0, Color32::WHITE));
        }
        let bar = Rect::from_min_max(pos2(rect.left(), rect.bottom() - 18.0), rect.max);
        p.rect_filled(bar, 0, k.back.gamma_multiply(0.85));
        p.text(bar.left_center() + vec2(7.0, 0.0), Align2::LEFT_CENTER, format!("{:.0} %", self.magnify * 100.0), medium(k.small), k.text);
        if two {
            p.vline(rect.center().x, rect.y_range(), Stroke::new(1.0, Color32::WHITE));
            p.text(bar.center() - vec2(6.0, 0.0), Align2::RIGHT_CENTER, "Original", regular(k.small), k.text2);
            p.text(bar.center() + vec2(6.0, 0.0), Align2::LEFT_CENTER, "Cleaned", regular(k.small), k.text2);
        } else {
            p.text(bar.right_center() - vec2(7.0, 0.0), Align2::RIGHT_CENTER, format!("{}, {}", v.0 as i32, v.1 as i32), regular(k.small), k.text2);
        }
    }

    fn picture_menu(&mut self, r: &egui::Response) {
        let mut go = None;
        r.context_menu(|ui| {
            ui.set_min_width(200.0);
            for (words, id) in [
                ("Preview a clip here", "preview"), ("Undo", "undo"), ("Redo", "redo"), ("-", ""), ("Fit the picture", "fit"),
                ("Actual size", "actual"), ("Magnifier", "magnifier"), ("-", ""), ("Cleaned or original", "compare"),
                ("Split view", "split"), ("Show or hide the masks", "overlay"),
            ] {
                if words == "-" {
                    ui.separator();
                } else if theme::menu_item(ui, "", words, keys(id)).clicked() {
                    go = Some(id);
                    ui.close();
                }
            }
        });
        if let Some(id) = go {
            self.run(id);
        }
    }

    /// Above the picture: what the tool can do, how to compare, what is marked, how large.
    fn viewbar(&mut self, ui: &mut Ui) {
        let k = t();
        let s = theme::sizes(ui);
        let (bar, _) = ui.allocate_exact_size(vec2(ui.available_width(), s.control + 10.0), Sense::hover());
        ui.painter().rect_filled(bar, 0, k.panel);
        ui.painter().hline(bar.x_range(), bar.bottom(), Stroke::new(1.0, k.line));
        let inner = bar.shrink2(vec2(8.0, 5.0));
        let mut run = None;
        let on = self.open.is_some();
        let mut right = ui.new_child(egui::UiBuilder::new().id_salt("view right").max_rect(inner).layout(egui::Layout::right_to_left(egui::Align::Center)));
        right.spacing_mut().item_spacing.x = 3.0;
        right.add_enabled_ui(on, |ui| {
            let now = self.open.as_ref().map_or(1.0, |o| o.view.now);
            let fits = self.open.as_ref().is_some_and(|o| o.view.zoom.is_none());
            let r = theme::text_button(ui, "", &if fits { "Fit".to_string() } else { format!("{:.0} %", now * 100.0) }, "Zoom\nThe mouse wheel zooms at the pointer.", "");
            egui::Popup::menu(&r).show(|ui| {
                ui.set_min_width(150.0);
                if theme::menu_item(ui, "", "Fit", "F").clicked() {
                    run = Some("fit");
                    ui.close();
                }
                for v in [0.5, 1.0, 2.0, 4.0, 8.0] {
                    if theme::menu_item(ui, "", &format!("{:.0} %", v * 100.0), if v == 1.0 { "1" } else if v == 2.0 { "2" } else { "" }).clicked() {
                        if let Some(o) = &mut self.open {
                            o.view.zoom = Some(v);
                        }
                        ui.close();
                    }
                }
            });
            let r = icon_button(ui, icon::ZOOM, "Magnifier\nHold Z for a quick look. Right-click for its size.", "Z", self.magnifier);
            if r.clicked() {
                run = Some("magnifier");
            }
            r.context_menu(|ui| {
                ui.set_min_width(180.0);
                for v in [2.0, 4.0, 8.0, 16.0] {
                    if theme::menu_item(ui, if v == self.magnify { icon::CHECK } else { " " }, &format!("{:.0} %", v * 100.0), "").clicked() {
                        self.magnify = v;
                        ui.close();
                    }
                }
                ui.separator();
                if theme::menu_item(ui, if self.magnifier_fixed.is_some() { icon::CHECK } else { " " }, "Keep it in the corner", "").clicked() {
                    self.magnifier_fixed = if self.magnifier_fixed.is_some() { None } else { Some(egui::Vec2::ZERO) };
                    ui.close();
                }
            });
            ui.add_space(4.0);
            if icon_button(ui, icon::LAYERS, "Masks over the picture\nThey make way for a finished result.", "M", self.overlaid()).clicked() {
                run = Some("overlay");
            }
            ui.add_space(4.0);
            let hold = icon_button(ui, icon::EYE, "Hold to see the original", "Q", self.hold_original);
            if hold.is_pointer_button_down_on() {
                self.hold_original = true;
            }
            // Right to left, so the last comes first.
            ui.with_layout(egui::Layout::left_to_right(egui::Align::Center), |ui| {
                let used = 6.0 * (s.control + 4.0);
                ui.add_space((ui.available_width() - used).max(0.0));
                theme::segmented(ui, &mut self.compare, &[
                    (Compare::Cleaned, icon::DONE, "Cleaned", "C"), (Compare::Original, icon::FILM, "Original", "C"),
                    (Compare::SplitV, icon::SPLIT_V, "Split, side to side\nDrag the line in the picture.", "Shift+C"),
                    (Compare::SplitH, icon::SPLIT_H, "Split, top to bottom", ""),
                    (Compare::Side, "\u{e3b6}", "Side by side", ""), (Compare::Difference, icon::DIFF, "Difference\nWhat has changed, made brighter.", "Shift+D"),
                ]);
            });
        });
        // The tool's own options.
        let mut left = ui.new_child(egui::UiBuilder::new().id_salt("view left").max_rect(inner).layout(egui::Layout::left_to_right(egui::Align::Center)));
        if matches!(self.tool, Tool::Brush | Tool::Erase | Tool::Protect) {
            let mut size = self.prefs.brush as f64;
            left.label(egui::RichText::new("Size").color(k.text2));
            let wide = (inner.width() - 430.0).clamp(60.0, 130.0);
            theme::slider(&mut left, &mut size, 1.0..=600.0, 1.0, true, wide, "Brush size")
                .on_hover_text("Brush size in video pixels\n[ and ], Shift + wheel, or Alt + right drag in the picture");
            let r = left.add_sized([52.0, s.control], egui::DragValue::new(&mut size).range(1.0..=600.0).suffix(" px").max_decimals(0).speed(0.3));
            r.widget_info(|| egui::WidgetInfo { label: Some("Brush size".into()), ..egui::WidgetInfo::drag_value(true, size) });
            self.prefs.brush = size.round() as f32;
            theme::spot(left.ctx(), "brush number", r.rect);
        } else {
            let words = match self.tool {
                Tool::Hand => "Drag to move the picture",
                Tool::Rectangle => "Drag a rectangle. Ctrl erases.",
                _ => "Draw around something. Ctrl erases.",
            };
            left.label(egui::RichText::new(words).color(k.text2));
        }
        if let Some(id) = run {
            self.run(id);
        }
    }

    fn welcome(&mut self, ui: &mut Ui, pane: Rect) {
        let k = t();
        let recent: Vec<_> = self.prefs.recent.iter().filter(|p| p.is_file()).take(6).cloned().collect();
        let high = 190.0 + recent.len() as f32 * 28.0;
        let area = Rect::from_center_size(pane.center(), vec2(420.0f32.min(pane.width() - 20.0), high.min(pane.height())));
        let mut ui = ui.new_child(egui::UiBuilder::new().max_rect(area).layout(egui::Layout::top_down(egui::Align::Center)));
        if let Some(name) = self.opening() {
            ui.add_space(60.0);
            ui.spinner();
            ui.add_space(8.0);
            ui.label(egui::RichText::new(format!("Opening {name}")).color(k.text2));
            return;
        }
        let waiting = !ui.input(|i| i.raw.hovered_files.is_empty());
        let (r, _) = ui.allocate_exact_size(vec2(44.0, 44.0), Sense::hover());
        theme::paint_icon(&ui, r.center(), icon::FILM, 34.0, if waiting { k.accent } else { k.text3 });
        ui.add_space(6.0);
        ui.label(egui::RichText::new(if waiting { "Drop it here" } else { "Drop a video or project here" }).font(theme::semibold(16.0)));
        ui.add_space(2.0);
        ui.label(egui::RichText::new("The original file is never changed. Nothing leaves this computer.").color(k.text2));
        ui.add_space(12.0);
        if theme::primary(&mut ui, icon::OPEN, "Open video or project", "", keys("open")).clicked() {
            self.run("open");
        }
        if !recent.is_empty() {
            ui.add_space(16.0);
            ui.label(egui::RichText::new("Recent").size(k.small).color(k.text3));
            for path in recent {
                let name = path.file_name().unwrap_or_default().to_string_lossy().into_owned();
                let project = path.extension().is_some_and(|e| e == "cleanframe");
                if theme::menu_item(&mut ui, if project { icon::LAYERS } else { icon::FILM }, &name, "").on_hover_text(path.to_string_lossy()).clicked() {
                    self.load(path);
                }
            }
        }
    }
}
