//! The right side: areas, how they are removed, what that changes, and the work of the AI.

use crate::app::{Dialog, MaskView, Studio, UserPreset, clock, size, spoken};
use crate::jobs::Outcome;
use crate::mask::Settings;
use crate::theme::{self, Number, fact, icon, icon_button, medium, note, regular, section, t, text_button};
use crate::timeline::percent;
use egui::{Align2, Color32, Rect, Sense, Stroke, StrokeKind, Ui, pos2, vec2};

/// Name, what to call it, what it does.
const METHODS: [(&str, &str, &str); 4] = [
    ("propainter", "High quality", "AI that follows motion and restores the real background if it can."),
    ("sttn", "Steady", "AI that compares nearby frames. Stable, but softer."),
    ("lama", "Balanced", "AI fill, one frame at a time. Sharp, but moving video may shimmer."),
    ("opencv", "Fast", "Quick basic fill without AI. Fine for small marks on plain backgrounds."),
];

pub fn method(id: &str) -> &'static str {
    METHODS.iter().find(|m| m.0 == id).map_or("Unknown", |m| m.1)
}

enum Do {
    Select(usize),
    Rename(usize),
    Enable(usize),
    Eye(usize),
    Lock(usize),
    Run(&'static str),
    Up(usize),
    Down(usize),
}

impl Studio {
    pub fn inspector(&mut self, ui: &mut Ui) {
        let k = t();
        let s = theme::sizes(ui);
        ui.spacing_mut().item_spacing.y = 0.0;
        // Tabs.
        let (bar, _) = ui.allocate_exact_size(vec2(ui.available_width(), s.control + 10.0), Sense::hover());
        let half = bar.width() / 2.0;
        let queue = self.jobs.queue.len() + usize::from(self.jobs.current.is_some());
        let names = ["Areas".to_string(), if queue > 0 { format!("Processing ({queue})") } else { "Processing".into() }];
        for (n, name) in names.iter().enumerate() {
            let r = Rect::from_min_size(pos2(bar.left() + n as f32 * half, bar.top()), vec2(half, bar.height()));
            let hit = ui.interact(r, ui.scope_id().with(("tab", n)), Sense::click());
            let on = self.tab == n;
            ui.painter().text(r.center(), Align2::CENTER_CENTER, name, if on { medium(k.body) } else { regular(k.body) }, if on || hit.hovered() { k.text } else { k.text2 });
            if on {
                ui.painter().hline(r.x_range().shrink(half * 0.28), r.bottom() - 1.0, Stroke::new(2.0, k.accent));
            }
            theme::focus_ring(ui, &hit);
            theme::spot(ui.ctx(), ["tab areas", "tab processing"][n], r);
            hit.widget_info(|| egui::WidgetInfo::selected(egui::Role::Button, true, on, name));
            if hit.clicked() {
                self.tab = n;
            }
        }
        ui.painter().hline(bar.x_range(), bar.bottom(), Stroke::new(1.0, k.line));
        // What starts the work stays in reach, whatever is scrolled.
        if self.open.is_some() {
            egui::Panel::bottom("actions").resizable(false).show_separator_line(false).frame(egui::Frame::new().fill(k.panel).inner_margin(egui::Margin::symmetric(s.pad as i8, 8)))
                .show(ui, |ui| self.actions(ui));
        }
        let wide = ui.available_width();
        egui::ScrollArea::vertical().id_salt(("inspector", self.tab)).auto_shrink(false).show(ui, |ui| {
            ui.set_max_width(wide); // Content never makes the panel wider.
            if self.tab == 1 {
                self.processing(ui);
            } else if self.open.is_some() {
                self.areas(ui);
                self.removal(ui);
                self.masks(ui);
                self.results(ui);
            } else {
                ui.add_space(24.0);
                ui.vertical_centered(|ui| note(ui, "Open a video to begin."));
            }
        });
    }

    fn actions(&mut self, ui: &mut Ui) {
        let k = t();
        ui.painter().hline(ui.max_rect().expand(20.0).x_range(), ui.max_rect().top() - 8.0, Stroke::new(1.0, k.line));
        let ready = self.jobs.hardware.is_some();
        ui.spacing_mut().item_spacing.x = 6.0;
        ui.horizontal(|ui| {
            let half = (ui.available_width() - 6.0) / 2.0;
            ui.data_mut(|d| d.insert_temp(egui::Id::unique("button width"), half));
            ui.add_enabled_ui(ready, |ui| {
                let seconds = self.prefs.preview_seconds;
                let r = theme::primary(ui, icon::PLAY, "Preview", &format!("Clean {seconds} seconds from here and play them\nWhatever is finished is used again. Right-click for the length."), "P");
                if r.clicked() {
                    self.run("preview");
                }
                r.context_menu(|ui| {
                    ui.data_mut(|d| d.insert_temp(egui::Id::unique("button width"), 0f32));
                    ui.set_min_width(170.0);
                    for v in [1.0, 2.0, 3.0, 5.0, 10.0] {
                        if theme::menu_item(ui, if v == seconds { icon::CHECK } else { " " }, &format!("{v} seconds"), "").clicked() {
                            self.prefs.preview_seconds = v;
                            ui.close();
                        }
                    }
                    ui.separator();
                    if theme::menu_item(ui, "", "Only the selected area", "Shift+P").clicked() {
                        self.run("preview area");
                        ui.close();
                    }
                });
                if text_button(ui, icon::FILM, "Clean all", "Clean the whole video\nExporting does this too. Finished frames are used again.", "Ctrl+Enter").clicked() {
                    self.run("clean all");
                }
            });
            ui.data_mut(|d| d.insert_temp(egui::Id::unique("button width"), 0f32));
        });
        if !ready {
            let words = self.jobs.trouble.clone().unwrap_or_else(|| "The AI engine is starting. You can paint meanwhile.".into());
            ui.add_space(6.0);
            ui.label(egui::RichText::new(words.lines().next().unwrap_or("")).size(k.small).color(if self.jobs.trouble.is_some() { k.error } else { k.text2 }));
        }
    }

    fn areas(&mut self, ui: &mut Ui) {
        let k = t();
        let s = theme::sizes(ui);
        let mut act = None;
        let Some(o) = &self.open else { return };
        let row = s.row + 14.0;
        ui.add_space(4.0);
        let count = o.doc.areas.len();
        let high = (count as f32 * row).min(row * 5.5);
        egui::ScrollArea::vertical().id_salt("areas").max_height(high).show(ui, |ui| {
            for (n, a) in o.doc.areas.iter().enumerate() {
                let (rect, r) = ui.allocate_exact_size(vec2(ui.available_width(), row), Sense::click());
                let mine = n == o.doc.current;
                if mine {
                    ui.painter().rect_filled(rect, 0, k.accent_dim.gamma_multiply(0.55));
                    ui.painter().rect_filled(Rect::from_min_size(rect.min, vec2(2.5, row)), 0, k.accent);
                } else if r.hovered() {
                    ui.painter().rect_filled(rect, 0, k.hover.gamma_multiply(0.5));
                }
                theme::spot(ui.ctx(), &format!("area {}", n + 1), rect);
                let (have, need) = o.done(n);
                r.widget_info(|| egui::WidgetInfo::selected(egui::Role::Button, true, mine, format!("{}, {} finished", a.name, percent(have, need))));
                // A tick for whether it is removed, apart from whether it is shown.
                let tick = Rect::from_center_size(pos2(rect.left() + 20.0, rect.center().y), vec2(16.0, 16.0));
                let hit = ui.interact(tick.expand(4.0), ui.scope_id().with(("on", &a.id)), Sense::click());
                ui.painter().rect(tick, 3, if a.enabled { k.accent } else { k.back }, Stroke::new(1.0, if a.enabled { k.accent } else { k.text3 }), StrokeKind::Inside);
                if a.enabled {
                    theme::paint_icon(ui, tick.center(), icon::CHECK, 12.0, k.on_accent);
                }
                theme::focus_ring(ui, &hit);
                hit.widget_info(|| egui::WidgetInfo::selected(egui::Role::CheckBox, true, a.enabled, format!("Remove {}", a.name)));
                if hit.on_hover_text(if a.enabled { "Removed from the video. Click to leave it in." } else { "Left in the video. Click to remove it." }).clicked() {
                    act = Some(Do::Enable(n));
                }
                let (left, room) = (rect.left() + 38.0, rect.width() - 38.0 - 82.0);
                theme::cut_text(ui.painter(), pos2(left, rect.center().y - 8.0), &a.name, medium(k.body), if a.enabled { k.text } else { k.text3 }, room);
                let own = a.settings.is_some();
                let words = if a.is_empty() {
                    "Nothing painted yet".to_string()
                } else {
                    let range = if (a.start, a.stop) == (0, o.info.len()) { "Whole video".into() } else { format!("{} – {}", clock(o.info.time(a.start), false), clock(o.info.time(a.stop), false)) };
                    format!("{range}  ·  {}{}", percent(have, need), if own { "  ·  own settings" } else { "" })
                };
                theme::cut_text(ui.painter(), pos2(left, rect.center().y + 8.0), &words, regular(k.small), k.text2, room);
                let mut x = rect.right() - 16.0;
                for (what, glyph, label, on) in [
                    (Do::Rename(n), icon::MORE, "More", false),
                    (Do::Lock(n), if a.locked { icon::LOCK } else { icon::UNLOCK }, if a.locked { "Unlock\nPaint, range and settings are safe from changes now." } else { "Lock\nProtects paint, range and settings from changes." }, a.locked),
                    (Do::Eye(n), if a.visible { icon::EYE } else { icon::EYE_OFF }, if a.visible { "Hide\nIt is still removed in the exported video." } else { "Show" }, !a.visible),
                ] {
                    let spot = Rect::from_center_size(pos2(x, rect.center().y), vec2(23.0, 23.0));
                    let hit = theme::icon_at(ui, spot, ui.scope_id().with(("area", &a.id, glyph)), glyph, label, on, 13.5);
                    if matches!(what, Do::Rename(_)) {
                        egui::Popup::menu(&hit).show(|ui| {
                            ui.set_min_width(200.0);
                            for (words, glyph, id) in [
                                ("Rename", icon::PENCIL, Do::Rename(n)), ("Duplicate", icon::COPY, Do::Run("area duplicate")),
                                ("Split at the playhead", icon::SCISSORS, Do::Run("area split")), ("Move up", " ", Do::Up(n)), ("Move down", " ", Do::Down(n)),
                                ("Clean this area", icon::FILM, Do::Run("clean area")), ("Clear paint", icon::ERASER, Do::Run("clear")), ("Delete area", icon::TRASH, Do::Run("area delete")),
                            ] {
                                if theme::menu_item(ui, glyph, words, "").clicked() {
                                    act = Some(id);
                                    ui.close();
                                }
                            }
                        });
                        if hit.clicked() {
                            act = Some(Do::Select(n));
                        }
                    } else if hit.clicked() {
                        act = Some(what);
                    }
                    x -= 24.0;
                }
                if r.double_clicked() {
                    act = Some(Do::Rename(n));
                } else if r.clicked() {
                    act = Some(Do::Select(n));
                }
            }
        });
        egui::Frame::new().inner_margin(egui::Margin::symmetric(s.pad as i8, 6)).show(ui, |ui| {
            ui.horizontal(|ui| {
                if text_button(ui, icon::PLUS, "Add area", "Add an area\nEvery area has its own range and settings.", "Ctrl+Shift+N").clicked() {
                    act = Some(Do::Run("area add"));
                }
                if icon_button(ui, icon::COPY, "Duplicate area", "Ctrl+D", false).clicked() {
                    act = Some(Do::Run("area duplicate"));
                }
                if icon_button(ui, icon::TRASH, "Delete area\nUndo brings it back.", "Shift+Delete", false).clicked() {
                    act = Some(Do::Run("area delete"));
                }
            });
        });
        let Some(act) = act else { return };
        if let Do::Run(id) = act {
            return self.run(id);
        }
        let Some(o) = &mut self.open else { return };
        match act {
            Do::Select(n) => {
                if o.doc.current != n {
                    o.doc.current = n;
                    self.restain();
                }
            }
            Do::Rename(n) => self.dialog = Some(Dialog::Rename { n, text: o.doc.areas[n].name.clone() }),
            Do::Enable(n) => {
                if o.doc.areas[n].locked {
                    o.doc.current = n;
                    self.may_edit();
                } else {
                    self.edit("Turn area on or off", |d| d.areas[n].enabled ^= true);
                }
            }
            Do::Eye(n) => {
                o.doc.areas[n].visible ^= true;
                self.restain();
                self.changed();
            }
            Do::Lock(n) => {
                self.lock(n);
            }
            Do::Up(n) if n > 0 => self.edit("Move area", |d| {
                d.areas.swap(n, n - 1);
                d.current = n - 1;
            }),
            Do::Down(n) if n + 1 < o.doc.areas.len() => self.edit("Move area", |d| {
                d.areas.swap(n, n + 1);
                d.current = n + 1;
            }),
            _ => {}
        }
    }

    fn removal(&mut self, ui: &mut Ui) {
        let Some(o) = &self.open else { return };
        let (area, locked, own) = (o.doc.area().name.clone(), o.doc.area().locked, o.doc.area().settings.is_some());
        let now = o.doc.settings(o.doc.current).clone();
        let usual = Settings::for_height(o.info.h);
        let many = o.doc.areas.len() > 1;
        let mut s = now.clone();
        let mut own_now = own;
        let (mut began, mut save) = (false, false);
        let title = if own { format!("only {area}") } else if many { "all areas".into() } else { String::new() };
        section(ui, "Removal", true, &title, |ui| {
            ui.add_enabled_ui(!locked, |ui| {
                ui.spacing_mut().item_spacing.y = 5.0;
                let r = theme::dropdown(ui, method(&s.backend), "Method");
                egui::Popup::menu(&r).show(|ui| {
                    ui.set_width(300.0);
                    for (id, name, about) in METHODS {
                        if theme::choice(ui, name, about, s.backend == id).clicked() {
                            s.backend = id.into();
                            ui.close();
                        }
                    }
                });
                note(ui, METHODS.iter().find(|m| m.0 == s.backend).map_or("", |m| m.2));
                ui.add_space(3.0);
                ui.horizontal_wrapped(|ui| {
                    ui.spacing_mut().item_spacing = vec2(4.0, 4.0);
                    let edges = |v: &Settings| (v.expand, v.feather, v.context.to_bits(), v.window);
                    let mut chip = |ui: &mut Ui, name: &str, about: &str, to: &Settings| {
                        let on = edges(&s) == edges(to);
                        let r = theme::chip(ui, name, on).on_hover_text(about);
                        if r.clicked() {
                            began = true;
                            s = Settings { backend: s.backend.clone(), ..to.clone() };
                        }
                        r
                    };
                    chip(ui, "Usual", &format!("Expansion {} px, feather {} px, made for this picture size.\nSafe for text with a soft halo.", usual.expand, usual.feather), &usual);
                    chip(ui, "Precision", "Expansion 1 px, feather 1 px.\nKeeps fine detail next to the paint, such as hair. The paint has to cover the text exactly.", &usual.precision());
                    let mut drop = None;
                    for (n, p) in self.prefs.presets.iter().enumerate() {
                        let r = chip(ui, &p.name, &format!("Expansion {}, feather {}, surroundings {:.2}\nRight-click to delete.", p.settings.expand, p.settings.feather, p.settings.context), &p.settings);
                        r.context_menu(|ui| {
                            if theme::menu_item(ui, icon::TRASH, "Delete this preset", "").clicked() {
                                drop = Some(n);
                                ui.close();
                            }
                        });
                    }
                    if theme::chip(ui, "Save…", false).on_hover_text("Keep these values as a preset").clicked() {
                        save = true;
                    }
                    if let Some(n) = drop {
                        self.prefs.presets.remove(n);
                    }
                });
                ui.add_space(3.0);
                let mut number = |ui: &mut Ui, n: Number, v: &mut f64| {
                    let (_, _, b) = n.show(ui, v);
                    began |= b;
                };
                let mut v = s.expand as f64;
                number(ui, Number { label: "Expansion", about: "How far around the paint is replaced too, in video pixels. Shown in orange.", range: -20.0..=80.0, step: 1.0, suffix: " px", default: usual.expand as f64, zero: "" }, &mut v);
                s.expand = v as i32;
                let mut v = s.feather as f64;
                number(ui, Number { label: "Feather", about: "How wide the soft edge around it is. Shown in yellow.", range: 0.0..=60.0, step: 1.0, suffix: " px", default: usual.feather as f64, zero: "" }, &mut v);
                s.feather = v as i32;
                let mut v = s.context;
                number(ui, Number { label: "Surroundings", about: "How much of the picture around the area the AI sees. More helps with large shapes and costs time.", range: 0.5..=2.0, step: 0.05, suffix: "×", default: 1.0, zero: "" }, &mut v);
                s.context = (v * 100.0).round() / 100.0;
                let mut v = s.window as f64;
                number(ui, Number { label: "Window", about: "How many frames the AI compares at once. 0 lets CleanFrame decide by free memory.", range: 0.0..=120.0, step: 4.0, suffix: "", default: 0.0, zero: "Auto" }, &mut v);
                s.window = v as i32;
                if many {
                    let r = theme::switch(ui, &mut own_now, "Only for this area", "Off: the area uses the settings that all areas share.");
                    began |= r.changed();
                }
            });
            if locked {
                note(ui, "Locked. Unlock the area to change its settings.");
            }
        });
        if save {
            self.copied = Some(s.clone());
            self.dialog = Some(Dialog::Preset { text: String::new() });
        }
        if s != now || own_now != own {
            // One undo step for a whole drag of a slider.
            let fresh = began || !ui.input(|i| i.pointer.any_down());
            let mut kept = vec![];
            if let Some(o) = &mut self.open {
                if fresh {
                    o.doc.checkpoint("Change settings");
                }
                if !own_now && !own {
                    kept = o.keep_finished();
                }
                if own_now {
                    o.doc.area_mut().settings = Some(s);
                } else {
                    o.doc.area_mut().settings = None;
                    if !own {
                        o.doc.defaults = s;
                    }
                }
            }
            if !kept.is_empty() {
                let verb = if kept.len() == 1 { "keeps its" } else { "keep their" };
                self.say(format!("{} {verb} settings, because finished results use them.", kept.join(" and ")), false);
            }
            self.restain();
            self.changed();
        }
    }

    fn masks(&mut self, ui: &mut Ui) {
        let k = t();
        let effect = self.effect();
        let Some(o) = &self.open else { return };
        let s = o.doc.settings(o.doc.current).clone();
        let whole = (o.doc.w * o.doc.h) as f64;
        let protected = o.doc.protect_used;
        let total = effect.replaced + effect.blended;
        section(ui, "What gets changed", true, &format!("{:.2} % of the picture", total as f64 / whole * 100.0), |ui| {
            ui.spacing_mut().item_spacing.y = 4.0;
            theme::segmented(ui, &mut self.mask_view, &[
                (MaskView::Layers, "Steps", "Paint, expansion and feather apart", "Shift+M"),
                (MaskView::Effective, "Result", "Everything that will change, by strength", "Shift+M"),
                (MaskView::Blend, "Blend mask", "The mask itself: white is replaced, black stays", "Shift+M"),
            ]);
            ui.add_space(2.0);
            let layers = self.mask_view == MaskView::Layers;
            let grown = effect.replaced as i64 - effect.painted as i64;
            let rows = [
                (0, k.paint, "Paint", format!("{} px", grouped(effect.painted)), "What you painted"),
                (1, k.expand, if s.expand < 0 { "Shrunk by" } else { "Expansion" }, format!("{}{} px", if grown > 0 { "+" } else { "" }, grouped_signed(grown)), "Replaced completely, like the paint"),
                (2, k.feather, "Feather", format!("+{} px", grouped(effect.blended)), "Blended from new to original"),
                (3, k.other, "Other areas", String::new(), "Paint of the areas that are not selected"),
            ];
            for (n, color, name, value, about) in rows {
                legend(ui, layers.then_some(&mut self.show[n]), color, name, &value, about);
            }
            if protected {
                legend(ui, Some(&mut self.show_protect), k.protect, "Protected", "concept", "Shown to try the idea. The AI engine does not know it yet, so it changes nothing.");
            }
            ui.add_space(2.0);
            let reach = s.expand.max(0) + s.feather;
            fact(ui, "Reaches beyond the paint", format!("{reach} px"), k.text).on_hover_text("Expansion and feather together. Everything within can change.");
            let mut v = self.prefs.overlay as f64 * 100.0;
            Number { label: "Opacity", about: "How strongly the masks cover the picture.", range: 10.0..=100.0, step: 5.0, suffix: " %", default: 55.0, zero: "" }.show(ui, &mut v);
            self.prefs.overlay = v as f32 / 100.0;
        });
    }

    fn results(&mut self, ui: &mut Ui) {
        let k = t();
        let Some(o) = &self.open else { return };
        let (have, need) = o.done(o.doc.current);
        let a = o.doc.area();
        let state = o.look.as_ref().and_then(|l| l.areas.get(&a.id)).cloned().unwrap_or_default();
        let checking = o.checking();
        let empty = a.is_empty();
        let device = self.jobs.device();
        let mut run = None;
        section(ui, "Finished results", true, &if empty { String::new() } else { format!("{have} of {need} frames") }, |ui| {
            ui.spacing_mut().item_spacing.y = 4.0;
            if empty {
                return note(ui, "Paint something to see results here.");
            }
            let (bar, _) = ui.allocate_exact_size(vec2(ui.available_width(), 6.0), Sense::hover());
            ui.painter().rect(bar, 2, k.back, Stroke::new(1.0, k.control_line), StrokeKind::Inside);
            ui.painter().rect_filled(Rect::from_min_size(bar.min, vec2(bar.width() * have as f32 / need.max(1) as f32, 6.0)), 2, k.done);
            fact(ui, "Processed on", device.unwrap_or("unknown yet".into()), k.text);
            // What was asked for and what the AI really did are different things.
            let real = match state.scale {
                Some(v) => (format!("{:.0} %", v * 100.0), if v < 0.999 { k.warn } else { k.text }),
                None => ("known after the first preview".into(), k.text3),
            };
            fact(ui, "Working resolution", real.0, real.1).on_hover_text("Size at which the AI worked on this area. Large areas are made smaller to fit into graphics memory, which costs detail. Less surroundings or a smaller area raises it.");
            if let Some(w) = state.window {
                fact(ui, "Frames compared at once", w.to_string(), k.text);
            }
            fact(ui, "Space on disk", if state.bytes > 0 { size(state.bytes) } else { "none".into() }, k.text);
            if checking {
                note(ui, "Looking up finished results…");
            } else if !state.changed.is_empty() {
                ui.label(egui::RichText::new(format!("Earlier results do not fit any more: {}", state.changed)).size(k.small).color(k.warn));
            }
            for b in &state.blocked {
                ui.label(egui::RichText::new(b).size(k.small).color(k.warn));
            }
            if !state.damaged.is_empty() {
                ui.label(egui::RichText::new("Some results on disk are damaged. Cleaning again repairs them.").size(k.small).color(k.error));
            }
            ui.add_space(2.0);
            ui.horizontal(|ui| {
                if text_button(ui, "", "Clean this area", "Clean every frame of this area", "").clicked() {
                    run = Some(false);
                }
                if have > 0 && text_button(ui, icon::RESET, "Again", "Make its results again, even though they are finished", "").clicked() {
                    run = Some(true);
                }
            });
        });
        if let Some(force) = run {
            self.clean(true, force);
        }
    }

    fn processing(&mut self, ui: &mut Ui) {
        let k = t();
        let s = theme::sizes(ui);
        let mut run = None;
        let mut again = None;
        let mut drop = None;
        egui::Frame::new().inner_margin(egui::Margin::same(s.pad as i8)).show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.spacing_mut().item_spacing.y = 5.0;
            match &self.jobs.current {
                None => {
                    ui.label(egui::RichText::new("Nothing is being cleaned").font(medium(k.title)));
                    note(ui, "Previews, cleaning and exports appear here, one after another.");
                }
                Some(r) => {
                    ui.label(egui::RichText::new(&r.job.title).font(medium(k.title)));
                    let paused = r.paused_at.is_some();
                    let stage = if r.cancelling { "Stopping…" } else if paused { "Paused" } else { &r.stage };
                    ui.label(egui::RichText::new(stage).color(if paused { k.warn } else { k.text2 }));
                    let (bar, _) = ui.allocate_exact_size(vec2(ui.available_width(), 8.0), Sense::hover());
                    ui.painter().rect(bar, 3, k.back, Stroke::new(1.0, k.control_line), StrokeKind::Inside);
                    ui.painter().rect_filled(Rect::from_min_size(bar.min, vec2((bar.width() * r.fraction as f32).max(3.0), 8.0)), 3, if paused { k.warn } else { k.accent });
                    fact(ui, "Progress", format!("{:.0} %", r.fraction * 100.0), k.text);
                    fact(ui, "Time worked", spoken(r.worked()), k.text);
                    fact(ui, "Time left", match r.left() {
                        _ if paused => "paused".into(),
                        Some(v) => format!("about {}", spoken(v)),
                        None => "measuring…".into(),
                    }, k.text).on_hover_text("From the measured speed of the last half minute and of the whole job. Pauses do not count.");
                    if r.finished > 0 {
                        fact(ui, "Frames finished", format!("{}  ({:.1} per second)", r.finished, r.finished as f64 / r.worked().max(0.1)), k.text);
                    }
                    for n in r.notes.iter().rev().take(3) {
                        note(ui, n);
                    }
                    ui.add_space(4.0);
                    ui.horizontal(|ui| {
                        if text_button(ui, if paused { icon::PLAY } else { icon::PAUSE }, if paused { "Continue" } else { "Pause" }, "", "").clicked() {
                            run = Some("pause job");
                        }
                        if text_button(ui, icon::X, "Stop", "Stop this job\nEverything finished so far is kept.", "").clicked() {
                            run = Some("cancel job");
                        }
                    });
                }
            }
        });
        if !self.jobs.queue.is_empty() {
            section(ui, "Next", true, &format!("{}", self.jobs.queue.len()), |ui| {
                for (n, j) in self.jobs.queue.iter().enumerate() {
                    ui.horizontal(|ui| {
                        if icon_button(ui, icon::X, "Remove from the queue", "", false).clicked() {
                            drop = Some(n);
                        }
                        ui.label(&j.title);
                    });
                }
            });
        }
        section(ui, "This computer", true, "measured", |ui| {
            let h = self.jobs.hardware.as_ref();
            fact(ui, "Graphics card", self.jobs.device().unwrap_or("starting…".into()), k.text);
            if let Some(h) = h {
                if let Some(v) = h["vram_gb"].as_f64() {
                    fact(ui, "Graphics memory", format!("{v} GB"), k.text);
                }
                if let Some(v) = h["compute"].as_str() {
                    fact(ui, "Computing with", v, k.text);
                }
            }
            let (own, service, worker) = self.meter.memory;
            fact(ui, "Memory: AI engine", size(worker), k.text);
            fact(ui, "Memory: window and results", size(own + service), k.text);
        });
        if !self.jobs.past.is_empty() {
            section(ui, "Earlier", true, "since the start", |ui| {
                for (n, p) in self.jobs.past.iter().enumerate().rev().take(12) {
                    let (glyph, color) = match p.outcome {
                        Outcome::Done => (icon::DONE, k.done),
                        Outcome::Cancelled => (icon::NONE, k.text2),
                        Outcome::Failed => (icon::ALERT, k.error),
                    };
                    ui.horizontal(|ui| {
                        let (r, _) = ui.allocate_exact_size(vec2(16.0, 16.0), Sense::hover());
                        theme::paint_icon(ui, r.center(), glyph, 14.0, color);
                        ui.label(&p.job.title);
                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            note(ui, spoken(p.seconds));
                            if p.outcome != Outcome::Done && icon_button(ui, icon::RESET, "Try again\nContinues where it stopped.", "", false).clicked() {
                                again = Some(n);
                            }
                        });
                    });
                    if !p.detail.is_empty() {
                        ui.indent(("past", n), |ui| note(ui, &p.detail));
                    }
                }
            });
        }
        if let Some(id) = run {
            self.run(id);
        }
        if let Some(n) = again {
            self.jobs.retry(n);
        }
        if let Some(n) = drop {
            self.jobs.queue.remove(n);
        }
    }

    pub fn keep_preset(&mut self, name: String) {
        if let Some(settings) = self.copied.take() {
            self.prefs.presets.retain(|p| p.name != name);
            self.prefs.presets.push(UserPreset { name, settings });
        }
    }
}

fn legend(ui: &mut Ui, show: Option<&mut bool>, color: Color32, name: &str, value: &str, about: &str) {
    let k = t();
    let on = show.as_ref().is_none_or(|v| **v);
    let (rect, r) = ui.allocate_exact_size(vec2(ui.available_width(), 20.0), if show.is_some() { Sense::click() } else { Sense::hover() });
    if r.hovered() && show.is_some() {
        ui.painter().rect_filled(rect.expand2(vec2(4.0, 0.0)), 3, k.hover.gamma_multiply(0.6));
    }
    let y = rect.center().y;
    let swatch = Rect::from_center_size(pos2(rect.left() + 7.0, y), vec2(12.0, 12.0));
    if on {
        ui.painter().rect_filled(swatch, 3, color);
    } else {
        ui.painter().rect_stroke(swatch, 3, Stroke::new(1.5, color.gamma_multiply(0.6)), StrokeKind::Inside);
    }
    ui.painter().text(pos2(rect.left() + 21.0, y), Align2::LEFT_CENTER, name, regular(k.body), if on { k.text } else { k.text3 });
    let right = if show.is_some() { rect.right() - 20.0 } else { rect.right() };
    ui.painter().text(pos2(right, y), Align2::RIGHT_CENTER, value, regular(k.small + 0.5), k.text2);
    if show.is_some() {
        theme::paint_icon(ui, pos2(rect.right() - 7.0, y), if on { icon::EYE } else { icon::EYE_OFF }, 13.0, if on { k.text2 } else { k.text3 });
    }
    theme::focus_ring(ui, &r);
    theme::spot(ui.ctx(), &format!("mask {name}"), rect);
    r.widget_info(|| egui::WidgetInfo::selected(egui::Role::CheckBox, true, on, format!("{name} {value}")));
    let r = r.on_hover_text(about);
    if let Some(v) = show && r.clicked() {
        *v ^= true;
    }
}

pub fn grouped(n: usize) -> String {
    let s = n.to_string();
    let mut out = String::new();
    for (i, c) in s.chars().enumerate() {
        if i > 0 && (s.len() - i) % 3 == 0 {
            out.push(',');
        }
        out.push(c);
    }
    out
}

fn grouped_signed(n: i64) -> String {
    format!("{}{}", if n < 0 { "−" } else { "" }, grouped(n.unsigned_abs() as usize))
}
