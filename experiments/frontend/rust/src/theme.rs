//! The look: design tokens from `assets/tokens.json`, icons, and the small controls that everything is built from.

use egui::{Align2, Color32, CornerRadius, CursorIcon, FontFamily, FontId, Rect, Response, Sense, Stroke, StrokeKind, Ui,
           WidgetInfo, Role, pos2, vec2};
use std::sync::OnceLock;

macro_rules! icons { ($($name:ident = $code:literal),* $(,)?) => { $(pub const $name: &str = $code;)* } }
/// Lucide icons (ISC licence), from the icon font.
pub mod icon {
    icons! {
        SELECT = "\u{e1c3}", BRUSH = "\u{e1d3}", ERASER = "\u{e28f}", RECT = "\u{e167}", POLYGON = "\u{e52b}",
        LASSO = "\u{e1ce}", SHIELD = "\u{e158}", HAND = "\u{e1d7}", ZOOM = "\u{e1b6}", PLAY = "\u{e13c}",
        PAUSE = "\u{e12e}", FIRST = "\u{e15f}", LAST = "\u{e160}", BACK = "\u{e3e9}", FORWARD = "\u{e3ea}",
        REWIND = "\u{e147}", FAST = "\u{e0bd}", UNDO = "\u{e2a1}", REDO = "\u{e2a0}", OPEN = "\u{e247}",
        SAVE = "\u{e14d}", EXPORT = "\u{e0b2}", SETTINGS = "\u{e154}", EYE = "\u{e0ba}", EYE_OFF = "\u{e0bb}",
        LOCK = "\u{e10b}", UNLOCK = "\u{e10c}", PLUS = "\u{e13d}", COPY = "\u{e09e}", TRASH = "\u{e18e}",
        PENCIL = "\u{e1f9}", DOWN = "\u{e06d}", RIGHT = "\u{e06f}", FIT = "\u{e257}", FULL = "\u{e112}",
        MARKER = "\u{e060}", REPEAT = "\u{e146}", SOUND = "\u{e1ab}", MUTE = "\u{e1ac}", SPLIT_V = "\u{e098}",
        SPLIT_H = "\u{e439}", CONTRAST = "\u{e09d}", LAYOUT = "\u{e470}", PANEL_RIGHT = "\u{e431}",
        PANEL_BOTTOM = "\u{e42c}", CPU = "\u{e0a9}", SEARCH = "\u{e151}", SCISSORS = "\u{e14e}", MAGNET = "\u{e2b5}",
        DONE = "\u{e226}", NONE = "\u{e4b0}", ALERT = "\u{e077}", WARN = "\u{e193}", BUSY = "\u{e109}", X = "\u{e1b2}",
        CHECK = "\u{e06c}", CAMERA = "\u{e064}", CLOCK = "\u{e087}", FILM = "\u{e0d0}", MORE = "\u{e0b6}",
        SLIDERS = "\u{e29a}", LAYERS = "\u{e529}", DIFF = "\u{e30c}", INFO = "\u{e0f9}", GAUGE = "\u{e1bf}",
        DISK = "\u{e0ed}", FOLLOW = "\u{e1db}", WIDTH = "\u{e1c6}", KEYS = "\u{e284}", RESET = "\u{e148}",
    }
}

pub struct Tokens {
    pub back: Color32,
    pub panel: Color32,
    pub raised: Color32,
    pub hover: Color32,
    pub pressed: Color32,
    pub viewport: Color32,
    pub line: Color32,
    pub control_line: Color32,
    pub accent: Color32,
    pub accent_dim: Color32,
    pub on_accent: Color32,
    pub text: Color32,
    pub text2: Color32,
    pub text3: Color32,
    pub done: Color32,
    pub busy: Color32,
    pub warn: Color32,
    pub error: Color32,
    pub paint: Color32,
    pub expand: Color32,
    pub feather: Color32,
    pub protect: Color32,
    pub other: Color32,
    pub small: f32,
    pub body: f32,
    pub title: f32,
    pub radius: u8,
    density: [[f32; 6]; 2],
}

pub fn t() -> &'static Tokens {
    static TOKENS: OnceLock<Tokens> = OnceLock::new();
    TOKENS.get_or_init(|| {
        let v: serde_json::Value = serde_json::from_str(include_str!("../../assets/tokens.json")).expect("tokens.json");
        let c = |n: &str| Color32::from_hex(v["color"][n].as_str().unwrap_or("#FF00FF")).unwrap_or(Color32::RED);
        let n = |a: &str, b: &str| v[a][b].as_f64().unwrap_or(12.0) as f32;
        let d = |k: &str| {
            ["control", "row", "gap", "pad", "track", "rail"].map(|n| v["density"][k][n].as_f64().unwrap_or(20.0) as f32)
        };
        Tokens {
            back: c("back"), panel: c("panel"), raised: c("raised"), hover: c("hover"), pressed: c("pressed"),
            viewport: c("viewport"), line: c("line"), control_line: c("control_line"), accent: c("accent"),
            accent_dim: c("accent_dim"), on_accent: c("on_accent"), text: c("text"), text2: c("text2"), text3: c("text3"),
            done: c("done"), busy: c("busy"), warn: c("warn"), error: c("error"), paint: c("paint"), expand: c("expand"),
            feather: c("feather"), protect: c("protect"), other: c("other"), small: n("type", "small"),
            body: n("type", "body"), title: n("type", "title"), radius: n("radius", "control") as u8,
            density: [d("comfortable"), d("compact")],
        }
    })
}

/// Sizes that depend on the chosen density.
#[derive(Clone, Copy)]
pub struct Sizes {
    pub control: f32,
    pub row: f32,
    pub gap: f32,
    pub pad: f32,
    pub track: f32,
    pub rail: f32,
}

pub fn sizes(ui: &Ui) -> Sizes {
    let [control, row, gap, pad, track, rail] =
        t().density[usize::from(ui.ctx().data(|d| d.get_temp::<bool>(egui::Id::unique("compact")).unwrap_or(false)))];
    Sizes { control, row, gap, pad, track, rail }
}

pub fn semibold(size: f32) -> FontId {
    FontId::new(size, FontFamily::Name("semibold".into()))
}

pub fn medium(size: f32) -> FontId {
    FontId::new(size, FontFamily::Name("medium".into()))
}

pub fn regular(size: f32) -> FontId {
    FontId::proportional(size)
}

pub fn icons(size: f32) -> FontId {
    FontId::new(size, FontFamily::Name("icons".into()))
}

pub fn install(ctx: &egui::Context) {
    let mut fonts = egui::FontDefinitions::empty();
    for (name, data) in [
        ("regular", &include_bytes!("../../assets/Inter-Regular.ttf")[..]),
        ("medium", include_bytes!("../../assets/Inter-Medium.ttf")),
        ("semibold", include_bytes!("../../assets/Inter-SemiBold.ttf")),
        ("icons", include_bytes!("../../assets/lucide.ttf")),
    ] {
        fonts.font_data.insert(name.into(), egui::FontData::from_static(data).into());
        fonts.families.insert(FontFamily::Name(name.into()), vec![name.into(), "regular".into()]);
    }
    fonts.families.insert(FontFamily::Proportional, vec!["regular".into()]);
    fonts.families.insert(FontFamily::Monospace, vec!["regular".into()]);
    ctx.set_fonts(fonts);
    set_density(ctx, false);
}

pub fn set_density(ctx: &egui::Context, compact: bool) {
    let k = t();
    ctx.data_mut(|d| d.insert_temp(egui::Id::unique("compact"), compact));
    let [control, _, gap, ..] = k.density[usize::from(compact)];
    ctx.set_theme(egui::Theme::Dark);
    ctx.all_styles_mut(|s| {
        use egui::TextStyle::*;
        s.text_styles = [(Small, regular(k.small)), (Body, regular(k.body)), (Button, regular(k.body)),
                         (Monospace, regular(k.body)), (Heading, semibold(k.title))].into();
        s.spacing.item_spacing = vec2(gap, gap);
        s.spacing.button_padding = vec2(9.0, 3.0);
        s.spacing.interact_size = vec2(30.0, control);
        s.spacing.icon_width = 15.0;
        s.spacing.slider_rail_height = 3.0;
        s.spacing.combo_width = 60.0;
        s.spacing.menu_margin = 5.into();
        s.spacing.scroll = egui::style::ScrollStyle::thin();
        s.interaction.tooltip_delay = 0.35;
        s.interaction.selectable_labels = false;
        s.animation_time = 0.08;
        let v = &mut s.visuals;
        v.override_text_color = None;
        v.panel_fill = k.panel;
        v.window_fill = k.raised;
        v.window_stroke = Stroke::new(1.0, k.control_line);
        v.window_corner_radius = CornerRadius::same(6);
        v.menu_corner_radius = CornerRadius::same(6);
        v.extreme_bg_color = k.back;
        v.faint_bg_color = k.raised;
        v.hyperlink_color = k.accent;
        v.warn_fg_color = k.warn;
        v.error_fg_color = k.error;
        v.selection.bg_fill = k.accent_dim;
        v.selection.stroke = Stroke::new(1.0, k.accent);
        v.slider_trailing_fill = true;
        v.handle_shape = egui::style::HandleShape::Circle;
        v.interact_cursor = None;
        v.disabled_alpha = 0.42;
        let r = CornerRadius::same(k.radius);
        let w = &mut v.widgets;
        for (state, fill, line, text) in [
            (&mut w.noninteractive, k.panel, k.line, k.text),
            (&mut w.inactive, k.raised, k.control_line, k.text),
            (&mut w.hovered, k.hover, k.text3, k.text),
            (&mut w.active, k.pressed, k.accent, k.text),
            (&mut w.open, k.hover, k.accent, k.text),
        ] {
            state.bg_fill = fill;
            state.weak_bg_fill = fill;
            state.bg_stroke = Stroke::new(1.0, line);
            state.fg_stroke = Stroke::new(1.0, text);
            state.corner_radius = r;
            state.expansion = 0.0;
        }
    });
}

pub fn paint_icon(ui: &Ui, center: egui::Pos2, name: &str, size: f32, color: Color32) {
    ui.painter().text(center, Align2::CENTER_CENTER, name, icons(size), color);
}

/// Everything that takes the keyboard shows it the same way.
pub fn focus_ring(ui: &Ui, r: &Response) {
    if r.has_focus() {
        ui.painter().rect_stroke(r.rect.expand(1.0), t().radius + 1, Stroke::new(1.5, t().accent), StrokeKind::Outside);
    }
}

pub fn describe(r: Response, label: &str, keys: &str, selected: Option<bool>, enabled: bool) -> Response {
    spot(&r.ctx, label.split('\n').next().unwrap_or(label), r.rect);
    r.widget_info(|| match selected {
        Some(on) => WidgetInfo::selected(Role::Button, enabled, on, label),
        None => WidgetInfo::labeled(Role::Button, enabled, label),
    });
    r.on_hover_ui(|ui| tip(ui, label, keys)).on_disabled_hover_ui(|ui| tip(ui, label, keys))
}

fn tip(ui: &mut Ui, label: &str, keys: &str) {
    ui.set_max_width(280.0);
    ui.horizontal(|ui| {
        let mut lines = label.split('\n');
        ui.vertical(|ui| {
            ui.label(egui::RichText::new(lines.next().unwrap_or("")).font(medium(t().body)));
            for l in lines {
                ui.label(egui::RichText::new(l).color(t().text2));
            }
        });
        if !keys.is_empty() {
            keycap(ui, keys);
        }
    });
}

pub fn keycap(ui: &mut Ui, keys: &str) {
    let g = ui.painter().layout_no_wrap(keys.into(), regular(t().small), t().text2);
    let (r, _) = ui.allocate_exact_size(g.size() + vec2(10.0, 4.0), Sense::hover());
    ui.painter().rect(r, 3, t().back, Stroke::new(1.0, t().line), StrokeKind::Inside);
    ui.painter().galley(r.min + vec2(5.0, 2.0), g, t().text2);
}

/// A flat button with only an icon. The label is its accessible name and its tooltip.
pub fn icon_button(ui: &mut Ui, name: &str, label: &str, keys: &str, on: bool) -> Response {
    let s = sizes(ui).control;
    sized_icon(ui, name, label, keys, on, vec2(s + 2.0, s), 15.0)
}

pub fn sized_icon(ui: &mut Ui, name: &str, label: &str, keys: &str, on: bool, size: egui::Vec2, glyph: f32) -> Response {
    let (_, r) = ui.allocate_exact_size(size, Sense::click());
    dress_icon(ui, r, name, label, keys, on, glyph)
}

/// The same at a given place, without moving what comes next.
pub fn icon_at(ui: &Ui, rect: Rect, id: egui::Id, name: &str, label: &str, on: bool, glyph: f32) -> Response {
    let r = ui.interact(rect, id, Sense::click());
    dress_icon(ui, r, name, label, "", on, glyph)
}

fn dress_icon(ui: &Ui, r: Response, name: &str, label: &str, keys: &str, on: bool, glyph: f32) -> Response {
    let k = t();
    let enabled = ui.is_enabled();
    let fill = if on { k.accent_dim } else if r.is_pointer_button_down_on() { k.pressed } else if r.hovered() { k.hover } else { Color32::TRANSPARENT };
    ui.painter().rect_filled(r.rect, k.radius, fill);
    let color = if on { k.accent } else if r.hovered() { k.text } else { k.text2 };
    paint_icon(ui, r.rect.center(), name, glyph, color);
    focus_ring(ui, &r);
    describe(r, label, keys, on.then_some(true), enabled)
}

/// Text that ends in an ellipsis where the room does.
pub fn cut_text(p: &egui::Painter, at: egui::Pos2, text: &str, font: FontId, color: Color32, width: f32) -> f32 {
    let mut job = egui::text::LayoutJob::simple_singleline(text.into(), font, color);
    job.wrap = egui::text::TextWrapping::truncate_at_width(width.max(0.0));
    let g = p.layout_job(job);
    let size = g.size();
    p.galley(pos2(at.x, at.y - size.y / 2.0), g, color);
    size.x
}

/// Shows a choice and opens a menu.
pub fn dropdown(ui: &mut Ui, text: &str, label: &str) -> Response {
    let k = t();
    let (rect, r) = ui.allocate_exact_size(vec2(ui.available_width(), sizes(ui).control + 2.0), Sense::click());
    let fill = if r.is_pointer_button_down_on() { k.pressed } else if r.hovered() { k.hover } else { k.raised };
    ui.painter().rect(rect, k.radius, fill, Stroke::new(1.0, k.control_line), StrokeKind::Inside);
    cut_text(ui.painter(), pos2(rect.left() + 10.0, rect.center().y), text, regular(k.body), k.text, rect.width() - 36.0);
    paint_icon(ui, pos2(rect.right() - 14.0, rect.center().y), icon::DOWN, 13.0, k.text2);
    focus_ring(ui, &r);
    spot(ui.ctx(), label, rect);
    r.widget_info(|| WidgetInfo::labeled(Role::ComboBox, true, format!("{label}: {text}")));
    r
}

pub fn text_button(ui: &mut Ui, name: &str, text: &str, tip: &str, keys: &str) -> Response {
    styled_button(ui, name, text, tip, keys, false)
}

pub fn primary(ui: &mut Ui, name: &str, text: &str, tip: &str, keys: &str) -> Response {
    styled_button(ui, name, text, tip, keys, true)
}

fn styled_button(ui: &mut Ui, name: &str, text: &str, about: &str, keys: &str, main: bool) -> Response {
    let k = t();
    let enabled = ui.is_enabled();
    let color = if main { k.on_accent } else { k.text };
    let g = ui.painter().layout_no_wrap(text.into(), medium(k.body), color);
    let extra = if name.is_empty() { 0.0 } else { 20.0 };
    let fill_width = ui.data(|d| d.get_temp::<f32>(egui::Id::unique("button width")).unwrap_or(0.0));
    let size = vec2((g.size().x + extra + 20.0).max(fill_width), sizes(ui).control);
    let (rect, r) = ui.allocate_exact_size(size, Sense::click());
    let (fill, line) = if main {
        (if r.is_pointer_button_down_on() { k.accent.gamma_multiply(0.8) } else if r.hovered() { k.accent.lerp_to_gamma(Color32::WHITE, 0.14) } else { k.accent }, Color32::TRANSPARENT)
    } else {
        (if r.is_pointer_button_down_on() { k.pressed } else if r.hovered() { k.hover } else { k.raised }, k.control_line)
    };
    ui.painter().rect(rect, k.radius, fill, Stroke::new(1.0, line), StrokeKind::Inside);
    let left = rect.center().x - (g.size().x + extra) / 2.0;
    if !name.is_empty() {
        paint_icon(ui, pos2(left + 7.0, rect.center().y), name, 14.0, if main { k.on_accent } else { k.text2 });
    }
    ui.painter().galley(pos2(left + extra, rect.center().y - g.size().y / 2.0), g, color);
    focus_ring(ui, &r);
    spot(ui.ctx(), text, r.rect);
    r.widget_info(|| WidgetInfo::labeled(Role::Button, enabled, text));
    let about = if about.is_empty() { text } else { about };
    r.on_hover_ui(|ui| tip(ui, about, keys)).on_disabled_hover_ui(|ui| tip(ui, about, keys))
}

/// Several choices side by side, of which one is on.
pub fn segmented<V: PartialEq + Copy>(ui: &mut Ui, value: &mut V, choices: &[(V, &str, &str, &str)]) -> bool {
    let k = t();
    let h = sizes(ui).control;
    let mut changed = false;
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = 0.0;
        let n = choices.len();
        for (i, (v, icon, label, keys)) in choices.iter().enumerate() {
            let words = icon.chars().all(|c| c.is_ascii() || c == '×');
            let w = if words { ui.painter().layout_no_wrap((*icon).into(), regular(k.body), k.text).size().x + 16.0 } else { h + 4.0 };
            let (rect, r) = ui.allocate_exact_size(vec2(w, h), Sense::click());
            let on = value == v;
            let corner = CornerRadius {
                nw: if i == 0 { k.radius } else { 0 },
                sw: if i == 0 { k.radius } else { 0 },
                ne: if i + 1 == n { k.radius } else { 0 },
                se: if i + 1 == n { k.radius } else { 0 },
            };
            let fill = if on { k.accent_dim } else if r.hovered() { k.hover } else { k.raised };
            ui.painter().rect(rect, corner, fill, Stroke::new(1.0, if on { k.accent } else { k.control_line }), StrokeKind::Inside);
            let color = if on { k.text } else { k.text2 };
            let font = if words { regular(k.body) } else { icons(15.0) };
            ui.painter().text(rect.center(), Align2::CENTER_CENTER, icon, font, color);
            focus_ring(ui, &r);
            let r = describe(r, label, keys, Some(on), true);
            if r.clicked() && !on {
                *value = *v;
                changed = true;
            }
        }
    });
    changed
}

/// A number with its name, a slider and a field. Double-click on the name restores the default.
pub struct Number<'a> {
    pub label: &'a str,
    pub about: &'a str,
    pub range: std::ops::RangeInclusive<f64>,
    pub step: f64,
    pub suffix: &'a str,
    pub default: f64,
    pub zero: &'a str,
}

impl Number<'_> {
    /// Returns (changed, finished): the second once, when a drag ends or a value was typed.
    pub fn show(self, ui: &mut Ui, value: &mut f64) -> (bool, bool, bool) {
        let k = t();
        let before = *value;
        let (mut began, mut ended) = (false, false);
        ui.horizontal(|ui| {
            let w = (ui.available_width() * 0.36).clamp(74.0, 110.0);
            let (rect, r) = ui.allocate_exact_size(vec2(w, sizes(ui).control), Sense::click());
            let changed = (*value - self.default).abs() > 1e-9;
            ui.painter().text(rect.left_center(), Align2::LEFT_CENTER, self.label, regular(k.body), if changed { k.text } else { k.text2 });
            let r = r.on_hover_ui(|ui| tip(ui, &format!("{}\n{}\nDouble-click for {}{}.", self.label, self.about, self.default, self.suffix), ""));
            if r.double_clicked() {
                began = true;
                ended = true;
                *value = self.default;
            }
            let field = 60.0;
            let gap = ui.spacing().item_spacing.x;
            let wide = (ui.available_width() - field - gap).max(30.0);
            let r = slider(ui, value, self.range.clone(), self.step, false, wide, self.label);
            began |= r.drag_started() || (r.clicked() && !r.dragged());
            ended |= r.drag_stopped() || (r.changed() && !r.dragged());
            let zero = self.zero;
            let mut drag = egui::DragValue::new(value).range(self.range.clone()).speed(self.step / 4.0).suffix(self.suffix)
                .max_decimals(if self.step < 1.0 { 2 } else { 0 }).update_while_editing(false);
            if !zero.is_empty() {
                drag = drag.custom_formatter(move |v, _| if v == 0.0 { zero.into() } else { format!("{v}") });
            }
            let r = ui.add_sized([field, sizes(ui).control], drag);
            r.widget_info(|| WidgetInfo { label: Some(self.label.into()), ..WidgetInfo::drag_value(true, *value) });
            began |= r.drag_started() || r.gained_focus();
            ended |= r.drag_stopped() || r.lost_focus();
        });
        *value = (*value / self.step).round() * self.step;
        ((*value - before).abs() > 1e-9, ended, began)
    }
}

/// A heading that opens and closes what is below it. Remembered by egui.
pub fn section(ui: &mut Ui, title: &str, open: bool, note: &str, add: impl FnOnce(&mut Ui)) {
    let k = t();
    let s = sizes(ui);
    let id = ui.make_persistent_id(("section", title));
    let mut state = egui::collapsing_header::CollapsingState::load_with_default_open(ui.ctx(), id, open);
    let (rect, r) = ui.allocate_exact_size(vec2(ui.available_width(), s.row), Sense::click());
    if r.hovered() {
        ui.painter().rect_filled(rect, 0, k.hover.gamma_multiply(0.6));
    }
    ui.painter().hline(rect.x_range(), rect.top(), Stroke::new(1.0, k.line));
    let y = rect.center().y;
    paint_icon(ui, pos2(rect.left() + s.pad + 2.0, y), if state.is_open() { icon::DOWN } else { icon::RIGHT }, 12.0, k.text3);
    let title_at = ui.painter().text(pos2(rect.left() + s.pad + 14.0, y), Align2::LEFT_CENTER, title, semibold(k.body), k.text);
    if !note.is_empty() {
        let clip = Rect::from_min_max(pos2(title_at.right() + 8.0, rect.top()), rect.max);
        ui.painter().with_clip_rect(clip).text(pos2(rect.right() - s.pad, y), Align2::RIGHT_CENTER, note, regular(k.small), k.text3);
    }
    focus_ring(ui, &r);
    r.widget_info(|| WidgetInfo::selected(Role::DisclosureTriangle, true, state.is_open(), title));
    if r.clicked() {
        state.toggle(ui);
    }
    state.show_body_unindented(ui, |ui| {
        egui::Frame::new().inner_margin(egui::Margin { left: s.pad as i8, right: s.pad as i8, top: 2, bottom: s.pad as i8 }).show(ui, |ui| {
            ui.set_width(ui.available_width());
            add(ui);
        });
    });
}

pub fn note(ui: &mut Ui, text: impl Into<String>) {
    ui.label(egui::RichText::new(text).size(t().small).color(t().text2));
}

pub fn fact(ui: &mut Ui, name: &str, value: impl Into<String>, color: Color32) -> Response {
    let k = t();
    let (rect, r) = ui.allocate_exact_size(vec2(ui.available_width(), 17.0), Sense::hover());
    ui.painter().text(rect.left_center(), Align2::LEFT_CENTER, name, regular(k.small + 0.5), k.text2);
    let value = value.into();
    ui.painter().text(rect.right_center(), Align2::RIGHT_CENTER, &value, medium(k.small + 0.5), color);
    r.widget_info(|| WidgetInfo::labeled(Role::Label, true, format!("{name}: {value}")));
    r
}

/// Text whose digits all take the same room, so that running times do not jitter. Returns its width.
pub fn digits(painter: &egui::Painter, left: egui::Pos2, text: &str, font: FontId, color: Color32) -> f32 {
    let cell = painter.layout_no_wrap("0".into(), font.clone(), color).size().x;
    let mut x = left.x;
    for c in text.chars() {
        let g = painter.layout_no_wrap(c.into(), font.clone(), color);
        let w = if c.is_ascii_digit() { cell } else { g.size().x };
        painter.galley(pos2(x + (w - g.size().x) / 2.0, left.y - g.size().y / 2.0), g, color);
        x += w;
    }
    x - left.x
}

/// Diagonal lines, for states that must not depend on colour.
pub fn hatch(painter: &egui::Painter, rect: Rect, gap: f32, stroke: Stroke, shift: f32) {
    let p = painter.with_clip_rect(rect.intersect(painter.clip_rect()));
    let seen = p.clip_rect();
    if seen.is_negative() {
        return;
    }
    let h = rect.height();
    let mut x = ((seen.left() - h - rect.left() - shift) / gap).floor() * gap + rect.left() + shift;
    while x < seen.right() {
        p.line_segment([pos2(x, rect.bottom()), pos2(x + h, rect.top())], stroke);
        x += gap;
    }
}

pub fn hand(r: Response) -> Response {
    r.on_hover_cursor(CursorIcon::PointingHand)
}

/// Remembers where something is, so that the automatic tests can point at it by name.
pub fn spot(ctx: &egui::Context, name: &str, rect: Rect) {
    ctx.data_mut(|d| {
        if d.get_temp::<bool>(egui::Id::unique("automatic")).unwrap_or(false) {
            d.insert_temp(egui::Id::unique(("spot", name.to_lowercase())), rect);
        }
    });
}

pub fn menu_item(ui: &mut Ui, glyph: &str, text: &str, keys: &str) -> Response {
    let k = t();
    let enabled = ui.is_enabled();
    let g = ui.painter().layout_no_wrap(text.into(), regular(k.body), k.text);
    let shortcut = ui.painter().layout_no_wrap(keys.into(), regular(k.small), k.text3);
    let left = if glyph.is_empty() { 9.0 } else { 27.0 };
    let need = left + g.size().x + 18.0 + if keys.is_empty() { 0.0 } else { shortcut.size().x + 14.0 };
    let (rect, r) = ui.allocate_exact_size(vec2(need.max(ui.available_width().min(420.0)), sizes(ui).control), Sense::click());
    if r.hovered() || r.has_focus() {
        ui.painter().rect_filled(rect, k.radius, k.hover);
    }
    if !glyph.trim().is_empty() {
        paint_icon(ui, pos2(rect.left() + 14.0, rect.center().y), glyph, 13.0, k.text2);
    }
    let y = rect.center().y;
    ui.painter().galley(pos2(rect.left() + left, y - g.size().y / 2.0), g, k.text);
    let at = pos2(rect.right() - 9.0 - shortcut.size().x, y - shortcut.size().y / 2.0);
    ui.painter().galley(at, shortcut, k.text3);
    spot(ui.ctx(), text, rect);
    r.widget_info(|| WidgetInfo::labeled(Role::Button, enabled, text));
    r
}

pub fn switch(ui: &mut Ui, on: &mut bool, label: &str, about: &str) -> Response {
    let k = t();
    let g = ui.painter().layout_no_wrap(label.into(), regular(k.body), if *on { k.text } else { k.text2 });
    let (rect, mut r) = ui.allocate_exact_size(vec2(g.size().x + 36.0, sizes(ui).control), Sense::click());
    if r.clicked() {
        *on ^= true;
        r.mark_changed();
    }
    let track = Rect::from_center_size(pos2(rect.left() + 13.0, rect.center().y), vec2(25.0, 14.0));
    ui.painter().rect(track, 7, if *on { k.accent } else { k.back }, Stroke::new(1.0, if *on { k.accent } else { k.text3 }), StrokeKind::Inside);
    let x = if *on { track.right() - 7.0 } else { track.left() + 7.0 };
    ui.painter().circle_filled(pos2(x, track.center().y), 4.5, if *on { k.on_accent } else { k.text2 });
    ui.painter().galley(pos2(rect.left() + 32.0, rect.center().y - g.size().y / 2.0), g, k.text);
    focus_ring(ui, &r);
    spot(ui.ctx(), label, rect);
    r.widget_info(|| WidgetInfo::selected(Role::CheckBox, true, *on, label));
    if about.is_empty() { r } else { r.on_hover_text(about) }
}

pub fn chip(ui: &mut Ui, text: &str, on: bool) -> Response {
    let k = t();
    let g = ui.painter().layout_no_wrap(text.into(), regular(k.small + 0.5), if on { k.text } else { k.text2 });
    let (rect, r) = ui.allocate_exact_size(vec2(g.size().x + 16.0, 21.0), Sense::click());
    let fill = if on { k.accent_dim } else if r.hovered() { k.hover } else { k.raised };
    ui.painter().rect(rect, 10, fill, Stroke::new(1.0, if on { k.accent } else { k.control_line }), StrokeKind::Inside);
    ui.painter().galley(rect.center() - g.size() / 2.0, g, k.text);
    focus_ring(ui, &r);
    spot(ui.ctx(), text, rect);
    r.widget_info(|| WidgetInfo::selected(Role::Button, true, on, text));
    r
}

/// A thin line with a small knob. Arrow keys move it by one step.
pub fn slider(ui: &mut Ui, value: &mut f64, range: std::ops::RangeInclusive<f64>, step: f64, log: bool, width: f32, label: &str) -> Response {
    let k = t();
    let (low, high) = (*range.start(), *range.end());
    let share = |v: f64| if log { (v / low).ln() / (high / low).ln() } else { (v - low) / (high - low) };
    let (rect, mut r) = ui.allocate_exact_size(vec2(width, sizes(ui).control), Sense::click_and_drag());
    let track = Rect::from_center_size(rect.center(), vec2(width - 12.0, 3.0));
    let before = *value;
    if let Some(p) = r.interact_pointer_pos().filter(|_| r.dragged() || r.clicked() || r.is_pointer_button_down_on()) {
        let f = ((p.x - track.left()) / track.width()).clamp(0.0, 1.0) as f64;
        *value = if log { low * (high / low).powf(f) } else { low + f * (high - low) };
        if step > 0.0 {
            *value = (*value / step).round() * step;
        }
    }
    if r.has_focus() {
        let filter = egui::EventFilter { horizontal_arrows: true, ..Default::default() };
        ui.memory_mut(|m| m.set_focus_lock_filter(r.id, filter));
        let turn = ui.input_mut(|i| {
            i.count_and_consume_key(egui::Modifiers::NONE, egui::Key::ArrowRight) as f64 - i.count_and_consume_key(egui::Modifiers::NONE, egui::Key::ArrowLeft) as f64
        });
        *value += turn * if step > 0.0 { step } else { (high - low) / 50.0 };
    }
    *value = value.clamp(low, high);
    if (*value - before).abs() > 1e-12 {
        r.mark_changed();
    }
    // Filled from zero, so that a negative number reads as one.
    let x = |v: f64| track.left() + track.width() * share(v) as f32;
    let from = if low < 0.0 { x(0.0) } else { track.left() };
    let at = x(*value);
    ui.painter().rect_filled(track, 1, k.control_line);
    ui.painter().rect_filled(Rect::from_min_max(pos2(from.min(at), track.top()), pos2(from.max(at), track.bottom())), 1, k.accent);
    if low < 0.0 {
        ui.painter().vline(from, track.center().y - 4.0..=track.center().y + 4.0, Stroke::new(1.0, k.text3));
    }
    let hot = r.hovered() || r.dragged();
    ui.painter().circle(pos2(at, track.center().y), if hot { 6.0 } else { 5.0 }, k.text, Stroke::new(2.0, k.panel));
    if r.has_focus() {
        ui.painter().circle_stroke(pos2(at, track.center().y), 8.0, Stroke::new(1.5, k.accent));
    }
    spot(ui.ctx(), label, rect);
    r.widget_info(|| WidgetInfo::slider(true, *value, label));
    r
}

/// A menu entry with an explanation below its name.
pub fn choice(ui: &mut Ui, name: &str, about: &str, on: bool) -> Response {
    let k = t();
    let g = ui.painter().layout(about.into(), regular(k.small), k.text2, ui.available_width() - 36.0);
    let (rect, r) = ui.allocate_exact_size(vec2(ui.available_width(), g.size().y + 28.0), Sense::click());
    if r.hovered() || r.has_focus() {
        ui.painter().rect_filled(rect, k.radius, k.hover);
    }
    if on {
        paint_icon(ui, pos2(rect.left() + 14.0, rect.top() + 14.0), icon::CHECK, 13.0, k.accent);
    }
    ui.painter().text(pos2(rect.left() + 28.0, rect.top() + 14.0), Align2::LEFT_CENTER, name, medium(k.body), k.text);
    ui.painter().galley(pos2(rect.left() + 28.0, rect.top() + 23.0), g, k.text2);
    spot(ui.ctx(), name, rect);
    r.widget_info(|| WidgetInfo::selected(Role::Button, true, on, format!("{name}. {about}")));
    r
}
