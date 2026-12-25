//! What surrounds the work: command bar, tools, status bar, messages and dialogs.

use crate::app::{COMMANDS, Dialog, State, Studio, Tool, keys, size};
use crate::theme::{self, icon, icon_button, keycap, medium, menu_item, note, regular, semibold, t, text_button};
use crate::timeline::MARKER_COLORS;
use egui::{Align, Align2, Key, Layout, Modifiers, Rect, Sense, Stroke, StrokeKind, Ui, pos2, vec2};

pub const TOOLS: [(Tool, &str, &str, &str); 6] = [
    (Tool::Hand, icon::HAND, "hand", "Drag to move the picture. The middle button does that with every tool."),
    (Tool::Brush, icon::BRUSH, "brush", "Paint what should disappear.  Ctrl: erase   Shift + click: straight line   [ ]: size   Alt + right drag: size"),
    (Tool::Erase, icon::ERASER, "erase", "Take paint away.  Ctrl: paint   Shift + click: straight line   [ ]: size"),
    (Tool::Rectangle, icon::RECT, "rectangle", "Drag a rectangle.  Ctrl: erase"),
    (Tool::Lasso, icon::LASSO, "lasso", "Draw around something.  Ctrl: erase"),
    (Tool::Protect, icon::SHIELD, "protect", "Concept: mark what must stay untouched. The AI engine does not know this yet, so nothing is protected in the result."),
];

fn words(id: &str) -> &'static str {
    COMMANDS.iter().find(|c| c.0 == id).map_or("", |c| c.1)
}

/// Draws into a panel without letting what is drawn change its size.
fn inside(ui: &mut Ui, draw: impl FnOnce(&mut Ui)) {
    let room = ui.available_rect_before_wrap();
    ui.allocate_rect(room, Sense::hover());
    draw(&mut ui.new_child(egui::UiBuilder::new().max_rect(room).layout(Layout::top_down(Align::Min))));
}

impl Studio {
    pub fn frame(&mut self, ui: &mut Ui) {
        let k = t();
        let s = theme::sizes(ui);
        let plain = |c| egui::Frame::new().fill(c);
        // Sizes only count once a layout has been there for a moment.
        let settled = self.laid.0 == self.layout && self.laid.1 > 3;
        self.laid = if self.laid.0 == self.layout { (self.layout, self.laid.1 + 1) } else { (self.layout, 0) };
        if ui.ctx().cumulative_pass_nr() < 4 {
            self.layout += 1; // The first pictures have the wrong size, and panels would remember what fitted there.
        }
        if !self.full {
            egui::Panel::top("commands").resizable(false).show_separator_line(false).frame(plain(k.panel).inner_margin(egui::Margin::symmetric(8, 6)))
                .show(ui, |ui| self.commands(ui));
            egui::Panel::bottom("status").resizable(false).show_separator_line(false).frame(plain(k.panel).inner_margin(egui::Margin::symmetric(8, 3)))
                .show(ui, |ui| self.status(ui));
        }
        if self.prefs.timeline {
            let most = (ui.available_height() - 160.0).max(120.0);
            let high = self.prefs.sizes.1.min(most);
            let now = egui::Panel::bottom(("timeline", self.layout)).resizable(true).default_size(high).size_range(120.0..=most)
                .show_separator_line(false).frame(plain(k.back)).show(ui, |ui| {
                    ui.painter().hline(ui.max_rect().x_range(), ui.max_rect().top(), Stroke::new(1.0, k.line));
                    inside(ui, |ui| self.timeline(ui));
                }).response.rect.height();
            if settled {
                self.prefs.sizes.1 = now;
            }
        }
        if self.prefs.rail && !self.full {
            egui::Panel::left("tools").resizable(false).exact_size(s.rail).show_separator_line(false).frame(plain(k.panel)).show(ui, |ui| self.tools(ui));
        }
        if self.prefs.inspector {
            let wide = self.prefs.sizes.0;
            let now = egui::Panel::right(("inspector", self.layout)).resizable(true).default_size(wide).size_range(272.0..=460.0)
                .show_separator_line(false).frame(plain(k.panel)).show(ui, |ui| {
                    ui.painter().vline(ui.max_rect().left(), ui.max_rect().y_range(), Stroke::new(1.0, k.line));
                    inside(ui, |ui| self.inspector(ui));
                }).response.rect.width();
            if settled {
                self.prefs.sizes.0 = now;
            }
        }
        egui::CentralPanel::default().frame(plain(k.viewport)).show(ui, |ui| {
            ui.spacing_mut().item_spacing.y = 0.0;
            self.viewport(ui);
        });
        self.toasts(ui);
        self.dialogs(ui);
        let dropped = ui.input(|i| i.raw.dropped_files.first().map(|f| f.path().to_path_buf()));
        if let Some(path) = dropped {
            self.ask_open(path);
        }
        if ui.input(|i| i.viewport().close_requested()) && !self.quitting && self.open.as_ref().is_some_and(|o| o.unsaved && o.doc.areas.iter().any(|a| !a.is_empty())) && self.auto.is_none() {
            ui.ctx().send_viewport_cmd(egui::ViewportCommand::CancelClose);
            self.dialog = Some(Dialog::Quit);
        }
    }

    fn commands(&mut self, ui: &mut Ui) {
        let k = t();
        let mut run = None;
        let on = self.open.is_some();
        let bar = ui.available_rect_before_wrap();
        ui.horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = 3.0;
            if text_button(ui, icon::OPEN, "Open", words("open"), keys("open")).clicked() {
                run = Some("open");
            }
            ui.add_enabled_ui(on, |ui| {
                if icon_button(ui, icon::SAVE, words("save"), keys("save"), false).clicked() {
                    run = Some("save");
                }
                ui.add_space(6.0);
                let label = |redo: bool| {
                    let what = self.open.as_ref().and_then(|o| o.doc.undo_label(redo));
                    (what.is_some(), format!("{}{}", if redo { "Redo" } else { "Undo" }, what.map(|w| format!(": {}", w.to_lowercase())).unwrap_or_default()))
                };
                for (redo, glyph, id) in [(false, icon::UNDO, "undo"), (true, icon::REDO, "redo")] {
                    let (can, words) = label(redo);
                    ui.add_enabled_ui(can, |ui| {
                        if icon_button(ui, glyph, &words, keys(id), false).clicked() {
                            run = Some(id);
                        }
                    });
                }
            });
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                ui.spacing_mut().item_spacing.x = 3.0;
                let ready = on && self.jobs.hardware.is_some();
                ui.add_enabled_ui(ready, |ui| {
                    if theme::primary(ui, icon::EXPORT, "Export", "Export the cleaned video\nIt gets a new file. The original is never changed.", keys("export")).clicked() {
                        run = Some("export");
                    }
                });
                ui.add_space(6.0);
                let r = icon_button(ui, icon::SETTINGS, "Settings", "", false);
                egui::Popup::menu(&r).show(|ui| {
                    ui.set_min_width(230.0);
                    for (id, on) in [("density", self.prefs.compact), ("meter", self.prefs.meter), ("autoplay", self.prefs.autoplay), ("follow", self.prefs.follow), ("snap", self.prefs.snap), ("grid", self.grid)] {
                        if menu_item(ui, if on { icon::CHECK } else { " " }, words(id), keys(id)).clicked() {
                            run = Some(id);
                            ui.close();
                        }
                    }
                    ui.separator();
                    if menu_item(ui, icon::KEYS, words("keys"), keys("keys")).clicked() {
                        run = Some("keys");
                        ui.close();
                    }
                });
                let r = icon_button(ui, icon::LAYOUT, &format!("Workspace: {}", self.prefs.workspace), "Ctrl+1 to 5", false);
                egui::Popup::menu(&r).show(|ui| {
                    ui.set_min_width(230.0);
                    for (id, about) in [
                        ("workspace Standard", "Everything, in balance"), ("workspace Precision", "A large picture for exact masks"),
                        ("workspace Timeline", "A tall timeline for ranges and tracks"), ("workspace Review", "Watch and compare results"),
                        ("workspace Minimal", "Only the picture. Ctrl+1 brings everything back."),
                    ] {
                        let name = &id[10..];
                        if menu_item(ui, if self.prefs.workspace == name { icon::CHECK } else { " " }, name, keys(id)).on_hover_text(about).clicked() {
                            run = Some(id);
                            ui.close();
                        }
                    }
                    ui.separator();
                    for (id, on) in [("inspector", self.prefs.inspector), ("timeline", self.prefs.timeline), ("rail", self.prefs.rail)] {
                        if menu_item(ui, if on { icon::CHECK } else { " " }, words(id), keys(id)).clicked() {
                            run = Some(id);
                            ui.close();
                        }
                    }
                    ui.separator();
                    if menu_item(ui, icon::RESET, words("layout reset"), "").clicked() {
                        run = Some("layout reset");
                        ui.close();
                    }
                });
                if icon_button(ui, icon::SEARCH, "Find a command", keys("search"), false).clicked() {
                    run = Some("search");
                }
                // The job stays visible, whichever tab is open.
                if let Some(r) = &self.jobs.current {
                    ui.add_space(8.0);
                    let (rect, hit) = ui.allocate_exact_size(vec2(150.0, theme::sizes(ui).control), Sense::click());
                    ui.painter().rect(rect, k.radius, k.back, Stroke::new(1.0, k.control_line), StrokeKind::Inside);
                    let done = Rect::from_min_size(pos2(rect.left(), rect.bottom() - 3.0), vec2(rect.width() * r.fraction as f32, 3.0));
                    ui.painter().rect_filled(done, 1, if r.paused_at.is_some() { k.warn } else { k.accent });
                    let words = match r.left() {
                        _ if r.paused_at.is_some() => "Paused".to_string(),
                        Some(v) => format!("{:.0} %, {} left", r.fraction * 100.0, crate::app::spoken(v)),
                        None => format!("Cleaning, {:.0} %", r.fraction * 100.0),
                    };
                    ui.painter().text(rect.center() - vec2(0.0, 1.0), Align2::CENTER_CENTER, words, regular(k.small + 0.5), k.text);
                    if hit.on_hover_text(format!("{}\n{}", r.job.title, r.stage)).clicked() {
                        self.tab = 1;
                        self.prefs.inspector = true;
                    }
                }
            });
        });
        if let Some(o) = &self.open {
            let name = o.file.as_ref().map(|f| f.file_name().unwrap_or_default().to_string_lossy().into_owned()).unwrap_or_else(|| o.info.name());
            let (dw, dh) = o.info.display();
            let about = format!("{:.0} × {dh:.0}   {} fps", dw, if o.info.variable() { "variable".into() } else { format!("{:.3}", o.info.fps).trim_end_matches('0').trim_end_matches('.').to_string() });
            let p = ui.painter().with_clip_rect(Rect::from_min_max(pos2(bar.left() + 215.0, bar.top()), pos2(bar.right() - if self.jobs.current.is_some() { 390.0 } else { 235.0 }, bar.bottom() + 10.0)));
            let g = p.layout_no_wrap(name, medium(k.body), k.text);
            let a = p.layout_no_wrap(about, regular(k.small), k.text2);
            let wide = g.size().x + a.size().x + 22.0;
            let clip = p.clip_rect();
            let x = (bar.center().x - wide / 2.0).max(clip.left()).min((clip.right() - wide).max(clip.left()));
            let y = bar.top() + theme::sizes(ui).control / 2.0;
            if o.unsaved {
                p.circle_filled(pos2(x + 3.0, y), 3.0, k.warn);
            }
            let (gw, gh, ah) = (g.size().x, g.size().y, a.size().y);
            p.galley(pos2(x + 11.0, y - gh / 2.0), g, k.text);
            p.galley(pos2(x + 22.0 + gw, y - ah / 2.0), a, k.text2);
        }
        if let Some(id) = run {
            self.run(id);
        }
    }

    fn tools(&mut self, ui: &mut Ui) {
        let k = t();
        let s = theme::sizes(ui);
        let r = ui.max_rect();
        ui.painter().vline(r.right() - 0.5, r.y_range(), Stroke::new(1.0, k.line));
        ui.painter().hline(r.x_range(), r.top(), Stroke::new(1.0, k.line));
        ui.add_space(6.0);
        ui.vertical_centered(|ui| {
            ui.spacing_mut().item_spacing.y = 2.0;
            for (tool, glyph, id, _) in TOOLS {
                if matches!(tool, Tool::Protect) {
                    ui.add_space(8.0);
                }
                let about = if tool == Tool::Protect { "Protection brush (concept)\nMarks what must stay. Not used by the AI engine yet." } else { words(id) };
                let side = s.rail - 8.0;
                let r = theme::sized_icon(ui, glyph, about, keys(id), self.tool == tool, vec2(side, side), 18.0);
                if tool == Tool::Protect {
                    ui.painter().circle_filled(r.rect.right_top() + vec2(-7.0, 7.0), 2.5, k.warn);
                }
                if r.clicked() {
                    self.tool = tool;
                }
            }
        });
    }

    fn status(&mut self, ui: &mut Ui) {
        let k = t();
        self.meter.measure([std::process::id(), self.service.as_ref().map_or(0, |l| l.pid()), self.jobs.link.as_ref().map_or(0, |l| l.pid())]);
        ui.horizontal(|ui| {
            ui.set_height(17.0);
            let words = if self.open.is_none() { "Open a video to begin" } else { TOOLS.iter().find(|t| t.0 == self.tool).map_or("", |t| t.3) };
            let clip = ui.available_width() - 520.0;
            let (r, _) = ui.allocate_exact_size(vec2(clip.max(60.0), 17.0), Sense::hover());
            ui.painter().with_clip_rect(r).text(r.left_center(), Align2::LEFT_CENTER, words, regular(k.small), k.text2);
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                ui.spacing_mut().item_spacing.x = 6.0;
                let small = |s: String| egui::RichText::new(s).size(k.small).color(k.text2);
                let (glyph, color, text, about) = match (&self.jobs.trouble, self.jobs.device()) {
                    (Some(why), _) => (icon::ALERT, k.error, "AI engine has a problem".to_string(), why.clone()),
                    (None, Some(d)) => (icon::CPU, k.done, d, format!("The AI engine is ready.\nIt took {:.1} seconds to start.", self.jobs.ready_after.unwrap_or(0.0))),
                    _ => (icon::BUSY, k.busy, "AI engine is starting".into(), "Loading takes about ten seconds. Everything but cleaning works already.".into()),
                };
                ui.label(small(text)).on_hover_text(&about);
                let (r, h) = ui.allocate_exact_size(vec2(14.0, 14.0), Sense::hover());
                theme::paint_icon(ui, r.center(), glyph, 13.0, color);
                h.on_hover_text(about);
                if let Some((x, y, c)) = self.pixel {
                    ui.separator();
                    ui.label(small(format!("{}, {}, {}", c[0], c[1], c[2])));
                    let (r, _) = ui.allocate_exact_size(vec2(11.0, 11.0), Sense::hover());
                    ui.painter().rect(r, 2, egui::Color32::from_rgb(c[0], c[1], c[2]), Stroke::new(1.0, k.control_line), StrokeKind::Inside);
                    ui.label(small(format!("{x}, {y}")));
                }
                if self.prefs.meter {
                    use crate::app::Meter;
                    ui.separator();
                    let m = &self.meter;
                    ui.label(small(format!("drawing {:.1} ms, marks {:.1} ms, dropped {}, {}", Meter::middle(&m.work, 0.5), m.mask_ms,
                                           self.player.stats.dropped, size(m.memory.0)))).on_hover_text("Measured: time to draw one picture, time for the last mask, video frames that came too late, memory of this window.");
                }
                if self.open.as_ref().is_some_and(|o| o.checking()) {
                    ui.separator();
                    ui.label(small("Matching results…".into()));
                }
            });
        });
    }

    fn toasts(&mut self, ui: &Ui) {
        let k = t();
        let area = self.open.as_ref().map_or(ui.ctx().content_rect(), |o| o.view.pane());
        let p = ui.ctx().layer_painter(egui::LayerId::new(egui::Order::Foreground, egui::Id::unique("messages")));
        let mut y = area.bottom() - 14.0;
        for toast in self.toasts.iter().rev() {
            let color = if toast.bad { k.error } else { k.text };
            let g = p.layout(toast.text.clone(), regular(k.body), k.text, 420.0);
            let r = Rect::from_center_size(pos2(area.center().x, y - g.size().y / 2.0 - 8.0), g.size() + vec2(46.0, 16.0));
            p.rect(r, 6, k.raised, Stroke::new(1.0, if toast.bad { k.error } else { k.control_line }), StrokeKind::Inside);
            p.text(pos2(r.left() + 18.0, r.center().y), Align2::CENTER_CENTER, if toast.bad { icon::ALERT } else { icon::INFO }, theme::icons(14.0), color);
            p.galley(pos2(r.left() + 32.0, r.top() + 8.0), g, k.text);
            y = r.top() - 6.0;
        }
    }

    fn dialogs(&mut self, ui: &mut Ui) {
        let Some(mut dialog) = self.dialog.take() else { return };
        let ctx = ui.ctx().clone();
        let k = t();
        let enter = ctx.input(|i| i.key_pressed(Key::Enter));
        let keep;
        let mut run: Option<&'static str> = None;
        let modal = |name: &str| {
            egui::Modal::new(egui::Id::unique(("dialog", name.to_string()))).backdrop_color(egui::Color32::from_black_alpha(120))
                .frame(egui::Frame::new().fill(k.panel).stroke(Stroke::new(1.0, k.control_line)).corner_radius(8).inner_margin(16))
        };
        let title = |ui: &mut Ui, text: &str| {
            ui.label(egui::RichText::new(text).font(semibold(k.title + 1.0)));
            ui.add_space(6.0);
        };
        // The field is ready to type in as soon as the dialog opens.
        let field = |ui: &mut Ui, text: &mut String, hint: &str| {
            let r = ui.add(egui::TextEdit::singleline(text).hint_text(hint).desired_width(f32::INFINITY).margin(egui::Margin::symmetric(8, 5)));
            if !ui.data(|d| d.get_temp::<bool>(r.id).unwrap_or(false)) {
                r.request_focus();
                ui.data_mut(|d| d.insert_temp(r.id, true));
            }
            r
        };
        let mut forget = false;
        match &mut dialog {
            Dialog::Palette { text, pick } => {
                let shown = modal("palette").area(egui::Modal::default_area(egui::Id::unique("palette area")).anchor(Align2::CENTER_TOP, vec2(0.0, 90.0))).show(&ctx, |ui| {
                    ui.set_width(460.0);
                    let (up, down) = ui.input_mut(|i| (i.consume_key(Modifiers::NONE, Key::ArrowUp), i.consume_key(Modifiers::NONE, Key::ArrowDown)));
                    if field(ui, text, "What do you want to do?").changed() {
                        *pick = 0;
                    }
                    let query: Vec<String> = text.to_lowercase().split_whitespace().map(Into::into).collect();
                    let hits: Vec<_> = COMMANDS.iter().filter(|c| c.0 != "search" && query.iter().all(|q| c.1.to_lowercase().contains(q) || c.3.to_lowercase().contains(q))).collect();
                    if down {
                        *pick += 1;
                    }
                    if up {
                        *pick = pick.saturating_sub(1);
                    }
                    *pick = (*pick).min(hits.len().saturating_sub(1));
                    ui.add_space(6.0);
                    egui::ScrollArea::vertical().max_height(330.0).auto_shrink([false, true]).show(ui, |ui| {
                        ui.spacing_mut().item_spacing.y = 0.0;
                        for (n, c) in hits.iter().enumerate() {
                            let (rect, r) = ui.allocate_exact_size(vec2(ui.available_width(), 26.0), Sense::click());
                            if n == *pick {
                                ui.painter().rect_filled(rect, 4, k.accent_dim);
                                if up || down {
                                    r.scroll_to_me(None);
                                }
                            } else if r.hovered() {
                                ui.painter().rect_filled(rect, 4, k.hover);
                            }
                            ui.painter().text(rect.left_center() + vec2(9.0, 0.0), Align2::LEFT_CENTER, c.1, regular(k.body), k.text);
                            ui.painter().text(rect.right_center() - vec2(9.0, 0.0), Align2::RIGHT_CENTER, if c.2.is_empty() { c.3 } else { c.2 }, regular(k.small), k.text3);
                            r.widget_info(|| egui::WidgetInfo::selected(egui::Role::Button, true, n == *pick, c.1));
                            if r.clicked() || (enter && n == *pick) {
                                run = Some(c.0);
                                ui.close();
                            }
                        }
                        if hits.is_empty() {
                            note(ui, "No command has that name.");
                        }
                    });
                });
                keep = !shown.should_close() && run.is_none();
            }
            Dialog::Keys => {
                let shown = modal("keys").show(&ctx, |ui| {
                    let wide = (ctx.content_rect().width() - 80.0).min(860.0);
                    ui.set_width(wide);
                    title(ui, "Keyboard shortcuts");
                    egui::ScrollArea::vertical().max_height(ctx.content_rect().height() - 190.0).show(ui, |ui| {
                        ui.columns(if wide > 700.0 { 3 } else { 2 }, |cols| {
                            let n = cols.len();
                            let groups = [&["File", "Edit", "Tools", "Help"][..], &["Playback", "Markers", "Timeline"], &["Areas", "Cleaning", "View", "Window"]];
                            for (g, group) in groups.iter().flat_map(|g| g.iter()).enumerate() {
                                let col = groups.iter().position(|x| x.contains(group)).unwrap_or(g) % n;
                                let ui = &mut cols[col];
                                ui.spacing_mut().item_spacing.y = 2.0;
                                ui.add_space(4.0);
                                ui.label(egui::RichText::new(*group).font(medium(k.body)).color(k.text2));
                                let extra: &[(&str, &str)] = match *group {
                                    "Tools" => &[("Erase or paint for a moment", "Ctrl"), ("Brush size", "Shift+Wheel"), ("Brush size", "Alt+Right drag"), ("Straight line", "Shift+Click")],
                                    "View" => &[("Hold for the original", "Q"), ("Zoom at the pointer", "Wheel"), ("Move the picture", "Middle drag")],
                                    "Timeline" => &[("Zoom at the pointer", "Ctrl+Wheel"), ("Scroll", "Shift+Wheel"), ("Scroll", "Middle drag"), ("Place without snapping", "Alt")],
                                    _ => &[],
                                };
                                for (words, key) in COMMANDS.iter().filter(|c| c.3 == *group && !c.2.is_empty()).map(|c| (c.1, c.2)).chain(extra.iter().copied()) {
                                    ui.horizontal(|ui| {
                                        ui.label(egui::RichText::new(words).size(k.small + 0.5));
                                        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                            ui.add_space(8.0);
                                            keycap(ui, key);
                                        });
                                    });
                                }
                                ui.add_space(6.0);
                            }
                        });
                    });
                });
                keep = !shown.should_close();
            }
            Dialog::Problem { title: head, text } => {
                let shown = modal("problem").show(&ctx, |ui| {
                    ui.set_width(420.0);
                    title(ui, head);
                    ui.add(egui::Label::new(egui::RichText::new(text.as_str()).color(k.text2)).selectable(true).wrap());
                    ui.add_space(12.0);
                    ui.with_layout(Layout::right_to_left(Align::Min), |ui| {
                        if theme::primary(ui, "", "Close", "", "").clicked() || enter {
                            ui.close();
                        }
                        if text_button(ui, icon::COPY, "Copy", "Copy this text", "").clicked() {
                            ui.copy_text(text.clone());
                        }
                    });
                });
                keep = !shown.should_close();
            }
            Dialog::Jump { text } => {
                let mut to = None;
                let mut at = None;
                let shown = modal("jump").show(&ctx, |ui| {
                    ui.set_width(300.0);
                    title(ui, "Go to");
                    field(ui, text, "1:23.4, 83.4s, +10s or 2000");
                    let o = self.open.as_ref();
                    at = o.and_then(|o| place(text, &o.info, o.playhead));
                    ui.add_space(4.0);
                    note(ui, match (at, o) {
                        (Some(f), Some(o)) => format!("Frame {} at {}", f + 1, crate::app::clock(o.info.time(f), true)),
                        _ if text.trim().is_empty() => "A time, or the number of a frame".into(),
                        _ => "This is not a time or a frame of the video".into(),
                    });
                    if enter && at.is_some() {
                        to = at;
                        ui.close();
                    }
                });
                if let Some(f) = to {
                    self.seek(f);
                }
                keep = !shown.should_close();
            }
            Dialog::Marker { n } => {
                let mut gone = false;
                let shown = modal("marker").show(&ctx, |ui| {
                    ui.set_width(320.0);
                    title(ui, "Marker");
                    let Some(m) = self.open.as_mut().and_then(|o| o.extra.markers.get_mut(*n)) else { return ui.close() };
                    field(ui, &mut m.name, "Name");
                    ui.add_space(4.0);
                    ui.add(egui::TextEdit::multiline(&mut m.note).hint_text("Note").desired_rows(3).desired_width(f32::INFINITY).margin(egui::Margin::symmetric(8, 5)));
                    ui.add_space(6.0);
                    ui.horizontal(|ui| {
                        for (c, (color, name)) in MARKER_COLORS.iter().enumerate() {
                            let (r, hit) = ui.allocate_exact_size(vec2(24.0, 24.0), Sense::click());
                            ui.painter().circle_filled(r.center(), 7.5, *color);
                            if m.color == c {
                                ui.painter().circle_stroke(r.center(), 10.5, Stroke::new(1.5, k.text));
                            }
                            theme::focus_ring(ui, &hit);
                            hit.widget_info(|| egui::WidgetInfo::selected(egui::Role::RadioButton, true, m.color == c, *name));
                            if hit.on_hover_text(*name).clicked() {
                                m.color = c;
                            }
                        }
                    });
                    ui.add_space(10.0);
                    ui.with_layout(Layout::right_to_left(Align::Min), |ui| {
                        if theme::primary(ui, "", "Done", "", "Enter").clicked() || (enter && !ui.input(|i| i.modifiers.shift) && m.note.is_empty()) {
                            ui.close();
                        }
                        if text_button(ui, icon::TRASH, "Delete", "Delete this marker", "").clicked() {
                            gone = true;
                            ui.close();
                        }
                    });
                });
                if gone && let Some(o) = &mut self.open {
                    o.extra.markers.remove(*n);
                    o.marker = None;
                }
                if let Some(o) = &mut self.open {
                    o.unsaved = true;
                }
                keep = !shown.should_close();
            }
            Dialog::Rename { n, text } => {
                let mut ok = false;
                let shown = modal("rename").show(&ctx, |ui| {
                    ui.set_width(300.0);
                    title(ui, "Rename area");
                    field(ui, text, "Name");
                    ui.add_space(10.0);
                    ui.with_layout(Layout::right_to_left(Align::Min), |ui| {
                        if theme::primary(ui, "", "Rename", "", "Enter").clicked() || enter {
                            ok = true;
                            ui.close();
                        }
                    });
                });
                if ok && !text.trim().is_empty() && let Some(a) = self.open.as_mut().and_then(|o| o.doc.areas.get_mut(*n)) {
                    a.name = text.trim().into();
                }
                keep = !shown.should_close();
            }
            Dialog::Preset { text } => {
                let mut ok = false;
                let shown = modal("preset").show(&ctx, |ui| {
                    ui.set_width(300.0);
                    title(ui, "Save as a preset");
                    field(ui, text, "Name");
                    note(ui, "Keeps expansion, feather, surroundings and window.");
                    ui.add_space(8.0);
                    ui.with_layout(Layout::right_to_left(Align::Min), |ui| {
                        ui.add_enabled_ui(!text.trim().is_empty(), |ui| {
                            if theme::primary(ui, "", "Save", "", "Enter").clicked() || (enter && ui.is_enabled()) {
                                ok = true;
                                ui.close();
                            }
                        });
                    });
                });
                if ok {
                    self.keep_preset(text.trim().into());
                }
                keep = !shown.should_close();
            }
            Dialog::Discard { .. } | Dialog::Quit => {
                let shown = modal("discard").show(&ctx, |ui| {
                    ui.set_width(340.0);
                    title(ui, "Save your work?");
                    ui.label(egui::RichText::new("Paint, settings and markers are not saved. Finished results are kept either way.").color(k.text2));
                    ui.add_space(12.0);
                    ui.with_layout(Layout::right_to_left(Align::Min), |ui| {
                        if theme::primary(ui, "", "Save", "", "Enter").clicked() || enter {
                            run = Some("save");
                            ui.close();
                        }
                        if text_button(ui, "", "Cancel", "", "Esc").clicked() {
                            ui.close();
                        }
                        if text_button(ui, "", "Don't save", "", "").clicked() {
                            forget = true;
                            ui.close();
                        }
                    });
                });
                keep = !shown.should_close();
            }
        }
        if forget {
            match &dialog {
                Dialog::Discard { then } => self.load(then.clone()),
                _ => {
                    self.quitting = true;
                    ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                }
            }
        }
        if keep && self.dialog.is_none() {
            self.dialog = Some(dialog);
        } else {
            ctx.memory_mut(|m| m.stop_text_input());
            ctx.data_mut(|d| d.remove_by_type::<bool>());
            theme::set_density(&ctx, self.prefs.compact);
            if self.auto.is_some() {
                ctx.data_mut(|d| d.insert_temp(egui::Id::unique("automatic"), true));
            }
        }
        if let Some(id) = run {
            self.run(id);
        }
    }

    /// A short line for the state at the playhead, for tests.
    pub fn state_at_playhead(&self) -> State {
        self.open.as_ref().map_or(State::Idle, |o| o.state(o.playhead))
    }
}

/// Reads "1:23.4", "83.4s", "+10s", "-5s", "+30" or "2000".
pub fn place(text: &str, info: &crate::media::Info, now: usize) -> Option<usize> {
    let s = text.trim().to_lowercase();
    if s.is_empty() {
        return None;
    }
    let (way, body) = match s.as_bytes()[0] {
        b'+' => (1.0, s[1..].trim()),
        b'-' => (-1.0, s[1..].trim()),
        _ => (0.0, &s[..]),
    };
    let time = if let Some(v) = body.strip_suffix('s') {
        Some(v.trim().parse::<f64>().ok()?)
    } else if body.contains(':') {
        let mut total = 0.0;
        for part in body.split(':') {
            total = total * 60.0 + part.trim().parse::<f64>().ok()?;
        }
        Some(total)
    } else if body.contains('.') {
        Some(body.parse::<f64>().ok()?)
    } else {
        None
    };
    let last = info.len() - 1;
    match time {
        Some(t) => {
            let t = if way == 0.0 { t } else { info.time(now) + way * t };
            (t >= -0.001 && t <= info.duration() + 0.001).then(|| info.at_time(t.max(0.0)).min(last))
        }
        None => {
            let n = body.parse::<i64>().ok()?;
            let f = if way == 0.0 { n - 1 } else { now as i64 + way as i64 * n };
            (0..=last as i64).contains(&f).then_some(f as usize)
        }
    }
}
