//! The state of the window, every command, and what happens between two pictures.

use crate::gpu::{Gpu, Marks};
use crate::jobs::{Job, Jobs, News, Outcome, What};
use crate::mask::{Document, Effect, Rect, Settings, effect, refine};
use crate::media::{Info, probe};
use crate::player::{Player, Range, Shown};
use crate::project::{Copy, Extra, Header, Marker, extra, read};
use crate::service::{Link, Look, Wake, once};
use crate::theme;
use crate::thumbs::Thumbs;
use crate::timeline::TimeView;
use crate::viewport::View;
use crossbeam_channel::Receiver;
use egui::{Context, Key, Modifiers};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::Arc;
use std::time::{Duration, Instant};

#[derive(Clone, Copy, PartialEq, Debug, Serialize, Deserialize)]
pub enum Tool {
    Hand,
    Brush,
    Erase,
    Rectangle,
    Lasso,
    Protect,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Compare {
    Cleaned,
    Original,
    SplitV,
    SplitH,
    Side,
    Difference,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum MaskView {
    Layers,
    Effective,
    Blend,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Repeat {
    Off,
    All,
    Range,
    Preview,
    Previews,
    Area,
}

impl Repeat {
    pub const ALL: [(Repeat, &str, &str); 6] = [
        (Repeat::Off, "No repeat", "Play to the end and stop"),
        (Repeat::All, "Whole video", "Play everything again and again"),
        (Repeat::Range, "In to out", "Repeat between the in and out points (Shift+I, Shift+O)"),
        (Repeat::Preview, "This preview", "Repeat the preview at the playhead"),
        (Repeat::Previews, "All previews", "Play every preview, one after another"),
        (Repeat::Area, "Selected area", "Repeat the frames of the selected area"),
    ];
}

/// How much of one frame is finished.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum State {
    /// Nothing to remove here.
    Idle,
    Missing,
    Part,
    Done,
}

#[derive(Clone, Serialize, Deserialize)]
pub struct UserPreset {
    pub name: String,
    pub settings: Settings,
}

/// Kept between starts, apart from CleanFrame's own settings.
#[derive(Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct Prefs {
    pub compact: bool,
    pub brush: f32,
    pub overlay: f32,
    pub recent: Vec<PathBuf>,
    pub presets: Vec<UserPreset>,
    pub inspector: bool,
    pub timeline: bool,
    pub rail: bool,
    pub snap: bool,
    pub follow: bool,
    pub preview_seconds: f64,
    pub workspace: String,
    pub window: Option<[f32; 4]>,
    pub meter: bool,
    /// Play a preview when it is finished.
    pub autoplay: bool,
    /// Width of the inspector, height of the timeline.
    pub sizes: (f32, f32),
}

impl Default for Prefs {
    fn default() -> Self {
        Self {
            compact: false, brush: 30.0, overlay: 0.55, recent: vec![], presets: vec![], inspector: true, timeline: true,
            rail: true, snap: true, follow: true, preview_seconds: 2.0, workspace: "Standard".into(), window: None,
            meter: false, autoplay: true, sizes: (332.0, 292.0),
        }
    }
}

pub struct Setup {
    pub python: PathBuf,
    pub service: PathBuf,
    pub data: PathBuf,
    pub ai: bool,
}

/// Everything that belongs to the open video.
pub struct Open {
    pub info: Arc<Info>,
    pub header: Header,
    pub file: Option<PathBuf>,
    pub unsaved: bool,
    pub doc: Document,
    pub marks: Arc<Marks>,
    /// Where the marks on the graphics card are out of date, and where any were drawn.
    pub stale: Rect,
    pub marked: Rect,
    pub shown: Option<Shown>,
    pub playhead: usize,
    pub extra: Extra,
    pub marker: Option<usize>,
    pub look: Option<Arc<Look>>,
    asking: Option<Receiver<Result<Look, String>>>,
    check_at: Option<Instant>,
    pub coverage: Vec<(usize, usize, State)>,
    pub failed: Vec<(String, usize, usize)>,
    effect: Option<((u64, i32, i32), Effect)>,
    pub thumbs: Thumbs,
    pub view: View,
    pub time: TimeView,
    pub cuts: Vec<usize>,
    /// Shown while it loads or when a video cannot be recognised by the service.
    pub looked: bool,
}

type Opened = Result<(Arc<Info>, Header, Option<(Document, Extra, PathBuf)>, Vec<usize>), String>;

pub enum Dialog {
    Palette { text: String, pick: usize },
    Keys,
    Problem { title: String, text: String },
    Jump { text: String },
    Marker { n: usize },
    Rename { n: usize, text: String },
    Preset { text: String },
    Discard { then: PathBuf },
    Quit,
}

pub struct Toast {
    pub text: String,
    pub bad: bool,
    pub at: Instant,
}

pub struct Studio {
    pub ctx: Context,
    pub gpu: Arc<Gpu>,
    pub setup: Setup,
    pub wake: Wake,
    pub player: Player,
    pub jobs: Jobs,
    pub service: Option<Arc<Link>>,
    greeting: Option<Receiver<Value>>,
    again: u64,
    pub prefs: Prefs,
    pub open: Option<Open>,
    opening: Option<(PathBuf, Receiver<Opened>)>,
    picking: Option<(Pick, Receiver<Option<PathBuf>>)>,
    pub tool: Tool,
    pub compare: Compare,
    /// While the key or button is held.
    pub hold_original: bool,
    pub split: f32,
    pub mask_view: MaskView,
    pub overlay: bool,
    /// Also over a finished result, because it was asked for there.
    pub insist: bool,
    /// Play this range as soon as its results are known.
    pub play_after: Option<(usize, usize)>,
    pub show: [bool; 4],
    pub show_protect: bool,
    pub grid: bool,
    pub gain: f32,
    pub magnifier: bool,
    pub magnify: f32,
    pub magnifier_fixed: Option<egui::Vec2>,
    pub magnified_at: Option<Instant>,
    pub repeat: Repeat,
    pub speed: f64,
    pub dialog: Option<Dialog>,
    pub toasts: Vec<Toast>,
    pub tab: usize,
    /// Counts layout changes, so that panels take their default sizes again.
    pub layout: usize,
    /// The layout that was shown last, and for how many pictures.
    pub laid: (usize, usize),
    pub full: bool,
    pub quitting: bool,
    pub works: u64,
    pub meter: Meter,
    pub auto: Option<crate::auto::Auto>,
    pub started: Instant,
    pub pixel: Option<(usize, usize, [u8; 3])>,
    pub copied: Option<Settings>,
}

enum Pick {
    Open,
    Save,
    Export,
}

/// Measured times of the last pictures.
#[derive(Default)]
pub struct Meter {
    pub frames: std::collections::VecDeque<f32>,
    pub work: std::collections::VecDeque<f32>,
    pub mask_ms: f32,
    last: Option<Instant>,
    pub memory: (u64, u64, u64),
    pub memory_at: Option<Instant>,
    asked: Option<std::sync::mpsc::Receiver<[u64; 3]>>,
}

/// Every command, for menus, tooltips, shortcuts and the search. Name, words, keys, group.
pub const COMMANDS: &[(&str, &str, &str, &str)] = &[
    ("open", "Open video or project", "Ctrl+O", "File"),
    ("save", "Save project", "Ctrl+S", "File"),
    ("save as", "Save project as", "Ctrl+Shift+S", "File"),
    ("export", "Export cleaned video", "Ctrl+E", "File"),
    ("undo", "Undo", "Ctrl+Z", "Edit"),
    ("redo", "Redo", "Ctrl+Shift+Z", "Edit"),
    ("clear", "Clear this area's paint", "Delete", "Edit"),
    ("play", "Play or pause", "Space", "Playback"),
    ("previous frame", "One frame back", "Left", "Playback"),
    ("next frame", "One frame forward", "Right", "Playback"),
    ("back 1", "One second back", "Shift+Left", "Playback"),
    ("forward 1", "One second forward", "Shift+Right", "Playback"),
    ("back 5", "Five seconds back", "PageUp", "Playback"),
    ("forward 5", "Five seconds forward", "PageDown", "Playback"),
    ("first", "First frame", "Home", "Playback"),
    ("last", "Last frame", "End", "Playback"),
    ("jump", "Go to time or frame", "Ctrl+G", "Playback"),
    ("previous scene", "Previous scene", "Ctrl+Shift+Left", "Playback"),
    ("next scene", "Next scene", "Ctrl+Shift+Right", "Playback"),
    ("previous marker", "Previous marker", "Alt+Left", "Playback"),
    ("next marker", "Next marker", "Alt+Right", "Playback"),
    ("next missing", "Next unfinished frame", "N", "Playback"),
    ("previous preview", "Previous preview", "Ctrl+Left", "Playback"),
    ("next preview", "Next preview", "Ctrl+Right", "Playback"),
    ("slower", "Slower", "Ctrl+Down", "Playback"),
    ("faster", "Faster", "Ctrl+Up", "Playback"),
    ("loop in", "Loop starts here", "Shift+I", "Playback"),
    ("loop out", "Loop ends here", "Shift+O", "Playback"),
    ("loop clear", "Remove the loop range", "Shift+X", "Playback"),
    ("marker", "Add marker here, or edit it", "K", "Markers"),
    ("hand", "Move the picture", "H", "Tools"),
    ("brush", "Brush", "B", "Tools"),
    ("erase", "Eraser", "E", "Tools"),
    ("rectangle", "Rectangle", "R", "Tools"),
    ("lasso", "Lasso", "G", "Tools"),
    ("protect", "Protection brush (concept)", "S", "Tools"),
    ("smaller", "Smaller brush", "[", "Tools"),
    ("larger", "Larger brush", "]", "Tools"),
    ("area add", "Add area", "Ctrl+Shift+N", "Areas"),
    ("area duplicate", "Duplicate area", "Ctrl+D", "Areas"),
    ("area delete", "Delete area", "Shift+Delete", "Areas"),
    ("area split", "Split area at the playhead", "Ctrl+K", "Areas"),
    ("area rename", "Rename area", "F2", "Areas"),
    ("area start", "Removal starts here", "I", "Areas"),
    ("area stop", "Removal ends here", "O", "Areas"),
    ("area lock", "Lock or unlock area", "L", "Areas"),
    ("area visible", "Show or hide area", "V", "Areas"),
    ("area previous", "Select the area above", "Alt+Up", "Areas"),
    ("area next", "Select the area below", "Alt+Down", "Areas"),
    ("preview", "Preview a clip here", "P", "Cleaning"),
    ("preview area", "Preview only this area", "Shift+P", "Cleaning"),
    ("clean area", "Clean this area completely", "", "Cleaning"),
    ("clean all", "Clean everything", "Ctrl+Enter", "Cleaning"),
    ("pause job", "Pause or continue cleaning", "", "Cleaning"),
    ("cancel job", "Stop cleaning", "", "Cleaning"),
    ("compare", "Cleaned or original", "C", "View"),
    ("split", "Split view", "Shift+C", "View"),
    ("side", "Side by side", "", "View"),
    ("difference", "Difference", "Shift+D", "View"),
    ("overlay", "Show or hide the masks", "M", "View"),
    ("mask view", "Next mask view", "Shift+M", "View"),
    ("magnifier", "Magnifier", "Z", "View"),
    ("grid", "Pixel grid", "", "View"),
    ("fit", "Fit the picture", "F", "View"),
    ("actual", "Actual size", "1", "View"),
    ("double", "Zoom 200 %", "2", "View"),
    ("timeline fit", "Show the whole timeline, or go back", "Shift+F", "Timeline"),
    ("timeline in", "Zoom the timeline in", "Plus", "Timeline"),
    ("timeline out", "Zoom the timeline out", "Minus", "Timeline"),
    ("timeline range", "Zoom to the loop range", "", "Timeline"),
    ("timeline area", "Zoom to the selected area", "Shift+A", "Timeline"),
    ("snap", "Snapping", "", "Timeline"),
    ("follow", "Follow the playhead", "", "Timeline"),
    ("inspector", "Show or hide the inspector", "F6", "Window"),
    ("timeline", "Show or hide the timeline", "F7", "Window"),
    ("rail", "Show or hide the tools", "F8", "Window"),
    ("full", "Full screen", "F11", "Window"),
    ("layout reset", "Reset the layout", "", "Window"),
    ("workspace Standard", "Workspace: Standard", "Ctrl+1", "Window"),
    ("workspace Precision", "Workspace: Precision", "Ctrl+2", "Window"),
    ("workspace Timeline", "Workspace: Timeline", "Ctrl+3", "Window"),
    ("workspace Review", "Workspace: Review", "Ctrl+4", "Window"),
    ("workspace Minimal", "Workspace: Minimal", "Ctrl+5", "Window"),
    ("density", "Compact controls", "", "Window"),
    ("meter", "Performance numbers", "F12", "Window"),
    ("autoplay", "Play previews when they are finished", "", "Playback"),
    ("search", "Find a command", "Ctrl+Shift+P", "Help"),
    ("keys", "Keyboard shortcuts", "F1", "Help"),
];

pub fn keys(id: &str) -> &'static str {
    COMMANDS.iter().find(|c| c.0 == id).map_or("", |c| c.2)
}

pub fn parse(keys: &str) -> Option<(Modifiers, Key)> {
    let mut m = Modifiers::NONE;
    let mut parts: Vec<&str> = keys.split('+').collect();
    let last = parts.pop()?;
    for p in parts {
        match p {
            "Ctrl" => m |= Modifiers::COMMAND,
            "Shift" => m |= Modifiers::SHIFT,
            _ => m |= Modifiers::ALT,
        }
    }
    let key = match last {
        "Left" => Key::ArrowLeft,
        "Right" => Key::ArrowRight,
        "Up" => Key::ArrowUp,
        "Down" => Key::ArrowDown,
        "[" => Key::OpenBracket,
        "]" => Key::CloseBracket,
        "" => return None,
        name => Key::from_name(name)?,
    };
    Some((m, key))
}

pub fn clock(seconds: f64, long: bool) -> String {
    let ms = (seconds.max(0.0) * 1000.0).round() as u64;
    let (h, m, s) = (ms / 3_600_000, ms / 60_000 % 60, ms / 1000 % 60);
    let head = if h > 0 { format!("{h}:{m:02}:{s:02}") } else { format!("{m}:{s:02}") };
    if long { format!("{head}.{:03}", ms % 1000) } else { head }
}

pub fn spoken(seconds: f64) -> String {
    match seconds {
        s if s < 10.0 => format!("{s:.1} s"),
        s if s < 90.0 => format!("{s:.0} s"),
        s if s < 5400.0 => format!("{:.0} min {:02.0} s", (s / 60.0).floor(), s % 60.0),
        s => format!("{:.0} h {:02.0} min", (s / 3600.0).floor(), s / 60.0 % 60.0),
    }
}

pub fn size(bytes: u64) -> String {
    let b = bytes as f64;
    match b {
        b if b >= 1073741824.0 => format!("{:.1} GB", b / 1073741824.0),
        b if b >= 1048576.0 => format!("{:.0} MB", b / 1048576.0),
        b => format!("{:.0} KB", b / 1024.0),
    }
}

impl Studio {
    pub fn new(cc: &eframe::CreationContext<'_>, setup: Setup, prefs: Prefs, started: Instant) -> Result<Self, String> {
        let ctx = cc.egui_ctx.clone();
        theme::install(&ctx);
        theme::set_density(&ctx, prefs.compact);
        let gpu = Gpu::new(cc.wgpu_render_state.as_ref().ok_or("This computer has no usable graphics driver.")?);
        let repaint = ctx.clone();
        let wake: Wake = Arc::new(move || repaint.request_repaint());
        let python = |args: &[&str]| {
            let mut c = Command::new(&setup.python);
            c.args(args);
            c
        };
        _ = std::fs::create_dir_all(&setup.data);
        let service = Link::start(python(&[&setup.service.to_string_lossy()]), &setup.data.join("service.log"), wake.clone());
        let jobs = if setup.ai {
            Jobs::start(python(&["-m", "cleanframe.worker"]), &setup.data.join("worker.log"), wake.clone())
        } else {
            Jobs::none()
        };
        let mut toasts = vec![];
        let service = service.map_err(|e| toasts.push(Toast { text: e, bad: true, at: Instant::now() })).ok();
        let greeting = service.as_ref().map(|s| s.ask("hello", json!({})));
        Ok(Self {
            player: Player::new(gpu.clone(), wake.clone()),
            ctx, gpu, setup, wake, jobs, service, greeting, again: 0, prefs, open: None, opening: None, picking: None, tool: Tool::Brush,
            compare: Compare::Cleaned, hold_original: false, split: 0.5, mask_view: MaskView::Layers, overlay: true, insist: false, play_after: None,
            show: [true; 4], show_protect: true, grid: true, gain: 4.0, magnifier: false, magnify: 4.0,
            magnifier_fixed: None, magnified_at: None, repeat: Repeat::All, speed: 1.0, dialog: None, toasts, tab: 0,
            layout: 0, laid: (0, 0), full: false, quitting: false, works: 0, meter: Meter::default(),
            auto: None, started, pixel: None, copied: None,
        })
    }

    pub fn say(&mut self, text: impl Into<String>, bad: bool) {
        let text = text.into();
        self.toasts.retain(|t| t.text != text);
        self.toasts.push(Toast { text, bad, at: Instant::now() });
        if self.toasts.len() > 4 {
            self.toasts.remove(0);
        }
    }

    // -- files
    pub fn load(&mut self, path: PathBuf) {
        let Some(service) = self.service.clone() else { return self.say("The results service is not running.", true) };
        let wake = self.wake.clone();
        let at = path.clone();
        let work = move || -> Opened {
            let ask = |op: &str, path: &Path| -> Result<Value, String> {
                let v = service.ask(op, json!({"path": path.to_string_lossy()})).recv().map_err(|e| e.to_string())?;
                if v["event"] == "done" {
                    Ok(v)
                } else {
                    Err(format!("{}\n\n{}", v["message"].as_str().unwrap_or(""), v["hint"].as_str().unwrap_or("")))
                }
            };
            let mut video = path.clone();
            let mut project = None;
            if path.extension().is_some_and(|e| e.eq_ignore_ascii_case("cleanframe")) {
                let (doc, header) = read(&ask("load", &path)?)?;
                video = header.source["path"].as_str().unwrap_or("").into();
                if !video.is_file() {
                    video = path.with_file_name(video.file_name().unwrap_or_default());
                }
                if !video.is_file() {
                    return Err(format!("The video of this project is not where it was:\n{}", header.source["path"]));
                }
                project = Some((doc, header, extra(&path), path.clone()));
            }
            // Both read the file; together they take as long as the slower one.
            let (info, about) = std::thread::scope(|s| {
                let mine = s.spawn(|| probe(&video));
                (ask("open", &video), mine.join())
            });
            let (about, info) = (info?, about.map_err(|_| "The video could not be read.")??);
            if about["frames"].as_u64() != Some(info.len() as u64) {
                return Err("The two video readers disagree about this file, so results could land on wrong frames.".into());
            }
            let source = about["source"].clone();
            let cuts = about["cuts"].as_array().map(|c| c.iter().filter_map(|v| v.as_u64()).map(|v| v as usize).collect());
            let (header, project) = match project {
                Some((doc, header, extra, file)) => {
                    let same = header.source["fingerprint"].is_null() || header.source["fingerprint"] == source["fingerprint"];
                    if !same || (doc.w, doc.h, doc.frames) != (info.w, info.h, info.len()) {
                        return Err("This is not the video that the project was made with. Its content is different.".into());
                    }
                    (Header { source, ..header }, Some((doc, extra, file)))
                }
                None => (Header::new(source), None),
            };
            Ok((Arc::new(info), header, project, cuts.unwrap_or_default()))
        };
        self.opening = Some((at, once(work, wake)));
    }

    pub fn opening(&self) -> Option<String> {
        self.opening.as_ref().map(|(p, _)| p.file_name().unwrap_or_default().to_string_lossy().into_owned())
    }

    fn opened(&mut self, path: PathBuf, got: Opened) {
        let (info, header, project, cuts) = match got {
            Ok(v) => v,
            Err(text) => return self.dialog = Some(Dialog::Problem { title: "This file could not be opened".into(), text }),
        };
        let (doc, extra, file) = match project {
            Some((d, e, f)) => (d, e, Some(f)),
            None => (Document::new(info.w, info.h, info.len()), Extra::default(), None),
        };
        self.prefs.recent.retain(|p| *p != path);
        self.prefs.recent.insert(0, path);
        self.prefs.recent.truncate(10);
        self.player.set_look(None);
        self.player.open(info.clone());
        let marks = Arc::new(self.gpu.marks(info.w, info.h));
        let all = Rect { x: 0, y: 0, w: info.w, h: info.h };
        self.open = Some(Open {
            thumbs: Thumbs::new(info.clone(), self.wake.clone()), marks, stale: all, marked: Rect::default(), shown: None,
            playhead: 0, marker: None, look: None, asking: None, check_at: Some(Instant::now()), coverage: vec![],
            failed: vec![], effect: None, view: View::default(), time: TimeView::default(), cuts, looked: false,
            info, header, file, unsaved: false, doc, extra,
        });
        self.pixel = None;
    }

    fn pick(&mut self, what: Pick) {
        if self.picking.is_some() {
            return;
        }
        let mut d = rfd::FileDialog::new();
        if let Some(o) = &self.open {
            if let Some(folder) = o.info.path.parent() {
                d = d.set_directory(folder);
            }
            let stem = o.info.path.file_stem().unwrap_or_default().to_string_lossy().into_owned();
            match what {
                Pick::Save => d = d.set_file_name(format!("{stem}.cleanframe")),
                Pick::Export => d = d.set_file_name(format!("{stem} (cleaned).mp4")),
                Pick::Open => {}
            }
        }
        let run = move |save: bool| if save { d.save_file() } else { d.pick_file() };
        let run: Box<dyn FnOnce() -> Option<PathBuf> + Send> = match what {
            Pick::Open => {
                let d = rfd::FileDialog::new().add_filter("Videos and projects", &["mp4", "mkv", "mov", "webm", "avi", "m4v", "ts", "cleanframe"]);
                Box::new(move || d.pick_file())
            }
            _ => Box::new(move || run(true)),
        };
        self.picking = Some((what, once(run, self.wake.clone())));
    }

    pub fn save_to(&mut self, path: PathBuf) {
        let Some(o) = &mut self.open else { return };
        match Copy::of(&o.doc, &o.header, &o.extra).write(&path) {
            Ok(()) => {
                o.unsaved = false;
                o.file = Some(path);
                self.say("Project saved", false);
            }
            Err(text) => self.dialog = Some(Dialog::Problem { title: "Not saved".into(), text }),
        }
    }

    /// Opens another file, after asking about unsaved work.
    pub fn ask_open(&mut self, path: PathBuf) {
        if self.open.as_ref().is_some_and(|o| o.unsaved) {
            self.dialog = Some(Dialog::Discard { then: path });
        } else {
            self.load(path);
        }
    }

    pub fn export_to(&mut self, target: PathBuf) {
        let name = target.file_name().unwrap_or_default().to_string_lossy().into_owned();
        if self.open.as_ref().is_some_and(|o| same(&o.info.path, &target)) {
            return self.say("The original video is never overwritten. Choose another name.", true);
        }
        self.job(What::Export { target }, format!("Export {name}"), None);
    }

    // -- results
    /// Something that decides what gets removed has changed.
    pub fn changed(&mut self) {
        if let Some(o) = &mut self.open {
            o.unsaved = true;
            o.check_at = Some(Instant::now() + Duration::from_millis(250));
        }
    }

    fn look(&mut self) {
        let Some(service) = self.service.clone() else { return };
        self.works += 1;
        let file = self.setup.data.join(format!("look{}.cleanframe", self.works % 2));
        let wake = self.wake.clone();
        let Some(o) = &mut self.open else { return };
        o.check_at = None;
        let copy = Copy::of(&o.doc, &o.header, &o.extra);
        o.asking = Some(once(move || {
            copy.write(&file)?;
            let v = service.ask("look", json!({"project": file.to_string_lossy()})).recv().map_err(|e| e.to_string())?;
            if v["event"] != "done" {
                return Err(format!("{} {}", v["message"].as_str().unwrap_or(""), v["hint"].as_str().unwrap_or("")));
            }
            Look::read(&v)
        }, wake));
    }

    /// Adds a job with the project as it is now.
    fn job(&mut self, what: What, title: String, then: Option<(usize, usize)>) {
        let Some(o) = &self.open else { return };
        if o.doc.areas.iter().all(|a| a.is_empty() || !a.enabled) {
            return self.say("Paint over what should disappear first.", false);
        }
        if self.jobs.link.is_none() {
            return self.say("The AI engine is not running.", true);
        }
        self.works += 1;
        let project = self.setup.data.join(format!("job{}-{}.cleanframe", std::process::id(), self.works));
        match Copy::of(&o.doc, &o.header, &o.extra).write(&project) {
            Ok(()) => self.jobs.add(Job { what, title, project, then, tries: 0 }),
            Err(text) => self.dialog = Some(Dialog::Problem { title: "Cleaning could not start".into(), text }),
        }
    }

    /// Whether paint covers the picture. A finished result is shown without it, or nobody could judge it.
    pub fn overlaid(&self) -> bool {
        let Some(o) = &self.open else { return self.overlay };
        let covers = self.compare != Compare::Original && !self.hold_original && o.state(o.playhead) == State::Done && o.view.act.is_none();
        self.overlay && (self.insist || !covers)
    }

    pub fn preview(&mut self, only: bool) {
        let seconds = self.prefs.preview_seconds;
        let Some(o) = &mut self.open else { return };
        let range = match o.extra.range {
            Some(r) if self.repeat == Repeat::Range => r,
            _ => {
                // As in CleanFrame: around the playhead, at full length even near either end, and never where nothing is painted.
                let used = o.doc.areas.iter().enumerate().filter(|(n, a)| a.enabled && !a.is_empty() && (!only || *n == o.doc.current));
                let (low, high) = used.fold((usize::MAX, 0), |v, (_, a)| (v.0.min(a.start), v.1.max(a.stop)));
                if low >= high {
                    return self.say("Paint something first.", false);
                }
                let (first, last) = (o.info.time(low), o.info.time(high));
                let middle = o.info.time(o.playhead).max(first + seconds / 2.0).min((last - seconds / 2.0).max(first + seconds / 2.0));
                let a = o.info.at_time((middle - seconds / 2.0).max(0.0)).max(low);
                let b = (o.info.at_time(middle + seconds / 2.0) + 1).min(high);
                // Inside an earlier preview of this length, stay with it: the point is usually to see it with a change.
                let again = o.header.previews.iter().rev().find(|r| r.0 <= o.playhead && o.playhead < r.1 && (r.1 - r.0).abs_diff(b - a) <= 2);
                *again.unwrap_or(&(a, b))
            }
        };
        if !o.header.previews.contains(&range) {
            o.header.previews.push(range);
            o.header.previews.sort();
        }
        let areas = only.then(|| vec![o.doc.area().id.clone()]);
        let title = format!("Preview {} to {}", clock(o.info.time(range.0), false), clock(o.info.time(range.1), false));
        self.job(What::Reconstruct { ranges: vec![range], areas, force: false }, title, Some(range));
    }

    pub fn clean(&mut self, only: bool, force: bool) {
        let Some(o) = &self.open else { return };
        let a = o.doc.area();
        let (ranges, areas, title) = if only {
            (vec![(a.start, a.stop)], Some(vec![a.id.clone()]), format!("Clean “{}”", a.name))
        } else {
            (vec![(0, o.info.len())], None, "Clean everything".to_string())
        };
        self.job(What::Reconstruct { ranges, areas, force }, title, None);
    }

    pub fn effect(&mut self) -> Effect {
        let Some(o) = &mut self.open else { return Effect::default() };
        let s = o.doc.settings(o.doc.current);
        let key = (o.doc.area().stamp, s.expand, s.feather);
        if o.effect.is_none_or(|e| e.0 != key) {
            o.effect = Some((key, effect(o.doc.area(), s, o.doc.w, o.doc.h)));
        }
        o.effect.map(|e| e.1).unwrap_or_default()
    }

    // -- the masks on screen
    /// Everything has to be drawn again, for another area or other settings.
    pub fn restain(&mut self) {
        if let Some(o) = &mut self.open {
            let reach = o.doc.areas.iter().map(|a| a.settings.as_ref().unwrap_or(&o.doc.defaults).reach()).max().unwrap_or(0);
            let mut all = o.marked;
            for a in &o.doc.areas {
                all = all.union(&a.bounds.grow(reach, o.doc.w, o.doc.h));
            }
            if o.doc.protect_used {
                all = Rect { x: 0, y: 0, w: o.doc.w, h: o.doc.h };
            }
            o.stale = o.stale.union(&all);
        }
    }

    pub fn stain(&mut self) {
        let Some(o) = &mut self.open else { return };
        if o.stale.empty() {
            return;
        }
        let begun = Instant::now();
        let doc = &o.doc;
        let (w, h) = (doc.w, doc.h);
        let s = doc.settings(doc.current);
        let at = o.stale.grow(s.reach(), w, h);
        let mut rgba = vec![0u8; at.w * at.h * 4];
        let area = doc.area();
        // Only where this area has paint nearby is there anything to work out.
        let mine = area.bounds.grow(s.reach(), w, h);
        let x0 = mine.x.max(at.x);
        let y0 = mine.y.max(at.y);
        let (x1, y1) = ((mine.x + mine.w).min(at.x + at.w), (mine.y + mine.h).min(at.y + at.h));
        if area.visible && x0 < x1 && y0 < y1 {
            let part = refine(&area.paint, w, h, Rect { x: x0, y: y0, w: x1 - x0, h: y1 - y0 }, s.expand, s.feather);
            for y in y0..y1 {
                for x in x0..x1 {
                    let (i, k) = (((y - at.y) * at.w + x - at.x) * 4, (y - y0) * (x1 - x0) + x - x0);
                    rgba[i] = area.paint[y * w + x];
                    rgba[i + 1] = part.core[k] * 255;
                    rgba[i + 2] = (part.alpha[k] * 255.0).ceil() as u8;
                }
            }
        }
        for (n, a) in doc.areas.iter().enumerate() {
            let b = a.bounds;
            if n == doc.current || !a.visible || !a.enabled || b.empty() {
                continue;
            }
            for y in b.y.max(at.y)..(b.y + b.h).min(at.y + at.h) {
                for x in b.x.max(at.x)..(b.x + b.w).min(at.x + at.w) {
                    if a.paint[y * w + x] > 0 {
                        rgba[((y - at.y) * at.w + x - at.x) * 4 + 3] |= 1;
                    }
                }
            }
        }
        if doc.protect_used {
            for y in at.y..at.y + at.h {
                for x in at.x..at.x + at.w {
                    if doc.protect[y * w + x] > 0 {
                        rgba[((y - at.y) * at.w + x - at.x) * 4 + 3] |= 2;
                    }
                }
            }
        }
        self.gpu.mark(&o.marks, at, &rgba);
        o.marked = o.marked.union(&at);
        o.stale = Rect::default();
        self.meter.mask_ms = begun.elapsed().as_secs_f32() * 1000.0;
    }

    // -- playback
    pub fn seek(&mut self, i: usize) {
        let Some(o) = &mut self.open else { return };
        let i = i.min(o.info.len() - 1);
        if self.player.playing() || o.playhead != i || o.shown.is_none() {
            o.playhead = i;
            self.player.seek(i);
        }
    }

    fn list(&self) -> (Vec<Range>, bool) {
        let Some(o) = &self.open else { return (vec![], false) };
        let one = |r: (usize, usize)| vec![Range { start: r.0, stop: r.1 }];
        let whole = one((0, o.info.len()));
        match self.repeat {
            Repeat::Off => (whole, false),
            Repeat::All => (whole, true),
            Repeat::Range => (o.extra.range.map_or(whole, one), true),
            Repeat::Area => (one((o.doc.area().start, o.doc.area().stop)), true),
            Repeat::Preview => {
                let near = o.header.previews.iter().min_by_key(|r| {
                    if r.0 <= o.playhead && o.playhead < r.1 { 0 } else { r.0.abs_diff(o.playhead).min(r.1.abs_diff(o.playhead)) + 1 }
                });
                (near.map_or(whole, |r| one(*r)), true)
            }
            Repeat::Previews if o.header.previews.is_empty() => (whole, true),
            Repeat::Previews => (o.header.previews.iter().map(|r| Range { start: r.0, stop: r.1 }).collect(), true),
        }
    }

    pub fn play(&mut self, on: bool) {
        let (list, again) = self.list();
        let Some(o) = &mut self.open else { return };
        if on {
            let inside = list.iter().any(|r| r.start <= o.playhead && o.playhead < r.stop);
            let end = !again && o.playhead + 1 >= o.info.len();
            let from = if inside && !end { o.playhead } else { list.first().map_or(0, |r| r.start) };
            self.player.play(from, self.speed, list, again);
        } else {
            self.player.seek(o.playhead);
        }
    }

    /// Takes over a change of speed or of what repeats.
    pub fn replay(&mut self) {
        if self.player.playing() {
            self.play(true);
        }
    }

    fn step_time(&mut self, seconds: f64) {
        if let Some(o) = &self.open {
            let t = (o.info.time(o.playhead) + seconds).clamp(0.0, o.info.duration());
            let to = o.info.at_time(t);
            self.seek(to);
        }
    }

    fn step_to(&mut self, points: Vec<usize>, forward: bool, none: &str) {
        let Some(at) = self.open.as_ref().map(|o| o.playhead) else { return };
        let to = if forward { points.iter().filter(|&&p| p > at).min() } else { points.iter().filter(|&&p| p < at).max() };
        match to {
            Some(&p) => self.seek(p),
            None => self.say(none, false),
        }
    }

    /// Whether the selected area may change. Says why not.
    pub fn may_edit(&mut self) -> bool {
        match self.open.as_ref().map(|o| (o.doc.area().locked, o.doc.area().name.clone())) {
            Some((true, name)) => {
                self.say(format!("“{name}” is locked. Unlock it to change it."), false);
                false
            }
            Some(_) => true,
            None => false,
        }
    }

    /// A lock also fixes the settings, so that a change of the shared ones cannot reach a finished area.
    pub fn lock(&mut self, n: usize) {
        let Some(o) = &mut self.open else { return };
        let shared = o.doc.defaults.clone();
        let a = &mut o.doc.areas[n];
        a.locked ^= true;
        if a.locked {
            a.settings.get_or_insert(shared);
        }
        self.changed();
    }

    /// Changes the document with an undo step.
    pub fn edit(&mut self, label: &'static str, change: impl FnOnce(&mut Document)) {
        if let Some(o) = &mut self.open {
            o.doc.checkpoint(label);
            change(&mut o.doc);
        }
        self.restain();
        self.changed();
    }

    pub fn workspace(&mut self, name: &str) {
        let (inspector, timeline, rail, sizes) = match name {
            "Precision" => (true, true, true, (300.0, 176.0)),
            "Timeline" => (true, true, true, (300.0, 470.0)),
            "Review" => (false, true, false, (332.0, 200.0)),
            "Minimal" => (false, false, false, (332.0, 292.0)),
            _ => (true, true, true, (332.0, 292.0)),
        };
        (self.prefs.inspector, self.prefs.timeline, self.prefs.rail) = (inspector, timeline, rail);
        self.prefs.sizes = sizes;
        self.layout += 1;
        self.prefs.workspace = name.into();
        match name {
            "Precision" => self.mask_view = MaskView::Layers,
            _ => {}
        }
        self.overlay = name != "Review";
    }

    pub fn run(&mut self, id: &str) {
        if let Some(name) = id.strip_prefix("workspace ") {
            return self.workspace(name);
        }
        match id {
            "open" => return self.pick(Pick::Open),
            "search" => return self.dialog = Some(Dialog::Palette { text: String::new(), pick: 0 }),
            "keys" => return self.dialog = Some(Dialog::Keys),
            "inspector" => return self.prefs.inspector ^= true,
            "timeline" => return self.prefs.timeline ^= true,
            "rail" => return self.prefs.rail ^= true,
            "meter" => return self.prefs.meter ^= true,
            "autoplay" => return self.prefs.autoplay ^= true,
            "layout reset" => return self.workspace("Standard"),
            "density" => {
                self.prefs.compact ^= true;
                return theme::set_density(&self.ctx, self.prefs.compact);
            }
            "full" => {
                self.full ^= true;
                return self.ctx.send_viewport_cmd(egui::ViewportCommand::Fullscreen(self.full));
            }
            "hand" => return self.tool = Tool::Hand,
            "brush" => return self.tool = Tool::Brush,
            "erase" => return self.tool = Tool::Erase,
            "rectangle" => return self.tool = Tool::Rectangle,
            "lasso" => return self.tool = Tool::Lasso,
            "protect" => return self.tool = Tool::Protect,
            "smaller" => return self.prefs.brush = resize(self.prefs.brush, -1),
            "larger" => return self.prefs.brush = resize(self.prefs.brush, 1),
            "overlay" => {
                let on = !self.overlaid();
                return (self.overlay, self.insist) = (on, on);
            }
            "grid" => return self.grid ^= true,
            "snap" => return self.prefs.snap ^= true,
            "follow" => return self.prefs.follow ^= true,
            "magnifier" => return self.magnifier ^= true,
            "mask view" => {
                self.overlay = true;
                return self.mask_view = match self.mask_view {
                    MaskView::Layers => MaskView::Effective,
                    MaskView::Effective => MaskView::Blend,
                    MaskView::Blend => MaskView::Layers,
                };
            }
            "pause job" => return self.jobs.pause(),
            "cancel job" => return self.jobs.cancel(),
            _ => {}
        }
        let Some(o) = &mut self.open else { return self.say("Open a video first.", false) };
        let (at, len) = (o.playhead, o.info.len());
        match id {
            "save" => match o.file.clone() {
                Some(p) => self.save_to(p),
                None => self.pick(Pick::Save),
            },
            "save as" => self.pick(Pick::Save),
            "export" => self.pick(Pick::Export),
            "undo" | "redo" => {
                let redo = id == "redo";
                if let Some(name) = o.doc.blocked(redo) {
                    return self.say(format!("This would change “{name}”, which is locked."), false);
                }
                if o.doc.step(redo) {
                    self.restain();
                    self.changed();
                }
            }
            "clear" => {
                if self.may_edit() && let Some(o) = &mut self.open {
                    o.doc.clear();
                    self.restain();
                    self.changed();
                }
            }
            "play" => {
                let on = !self.player.playing();
                self.play(on);
            }
            "previous frame" => self.seek(at.saturating_sub(1)),
            "next frame" => self.seek(at + 1),
            "back 1" => self.step_time(-1.0),
            "forward 1" => self.step_time(1.0),
            "back 5" => self.step_time(-5.0),
            "forward 5" => self.step_time(5.0),
            "first" => self.seek(0),
            "last" => self.seek(len - 1),
            "jump" => self.dialog = Some(Dialog::Jump { text: String::new() }),
            "previous scene" | "next scene" => {
                let points = [&o.cuts[..], &[0]].concat();
                let none = if o.cuts.is_empty() { "Scenes are found while cleaning. None are known yet." } else { "No more scenes this way." };
                self.step_to(points, id == "next scene", none);
            }
            "previous marker" | "next marker" => {
                let points = o.extra.markers.iter().map(|m| m.frame).collect();
                self.step_to(points, id == "next marker", "No more markers this way.");
            }
            "next missing" => {
                let points = o.coverage.iter().filter(|c| matches!(c.2, State::Missing | State::Part))
                    .map(|c| if c.0 <= at + 1 && at + 1 < c.1 { at + 1 } else { c.0 }).collect();
                self.step_to(points, true, "Everything after this is finished.");
            }
            "previous preview" | "next preview" => {
                let points = o.header.previews.iter().map(|r| r.0).collect();
                self.step_to(points, id == "next preview", "No more previews this way.");
            }
            "slower" | "faster" => {
                const SPEEDS: [f64; 6] = [0.25, 0.5, 1.0, 1.5, 2.0, 4.0];
                let k = SPEEDS.iter().position(|&s| s >= self.speed).unwrap_or(2);
                self.speed = SPEEDS[if id == "faster" { (k + 1).min(5) } else { k.saturating_sub(1) }];
                self.replay();
            }
            "loop in" => {
                let stop = o.extra.range.map_or(len, |r| r.1);
                o.extra.range = Some((at, if stop > at { stop } else { len }));
                o.unsaved = true;
                self.repeat = Repeat::Range;
                self.replay();
            }
            "loop out" => {
                let start = o.extra.range.map_or(0, |r| r.0);
                o.extra.range = Some((if start <= at { start } else { 0 }, at + 1));
                o.unsaved = true;
                self.repeat = Repeat::Range;
                self.replay();
            }
            "loop clear" => {
                o.extra.range = None;
                self.repeat = Repeat::All;
                self.replay();
            }
            "marker" => {
                // Once adds a marker, a second time at the same place opens it.
                let n = match o.extra.markers.iter().position(|m| m.frame == at) {
                    Some(n) => {
                        if !self.player.playing() {
                            self.dialog = Some(Dialog::Marker { n });
                        }
                        n
                    }
                    None => {
                        let name = format!("Marker {}", o.extra.markers.len() + 1);
                        o.extra.markers.push(Marker { frame: at, name, note: String::new(), color: 0 });
                        o.extra.markers.sort_by_key(|m| m.frame);
                        o.unsaved = true;
                        o.extra.markers.iter().position(|m| m.frame == at).unwrap_or(0)
                    }
                };
                o.marker = Some(n);
            }
            "area rename" => {
                let n = o.doc.current;
                self.dialog = Some(Dialog::Rename { n, text: o.doc.areas[n].name.clone() });
            }
            "area add" => {
                o.doc.add();
                self.restain();
                self.changed();
            }
            "area duplicate" => {
                o.doc.duplicate();
                self.restain();
                self.changed();
            }
            "area delete" => {
                if self.may_edit() && let Some(o) = &mut self.open {
                    o.doc.delete();
                    self.restain();
                    self.changed();
                }
            }
            "area split" => {
                if self.may_edit() && let Some(o) = &mut self.open {
                    if o.doc.split(at) {
                        self.restain();
                        self.changed();
                    } else {
                        self.say("The playhead is not inside this area's range.", false);
                    }
                }
            }
            "area start" | "area stop" => {
                if self.may_edit() {
                    self.edit("Change range", |d| {
                        let (a, b) = (d.area().start, d.area().stop);
                        if id == "area start" { d.set_range(at, if b > at { b } else { len }) } else { d.set_range(if a <= at { a } else { 0 }, at + 1) }
                    });
                }
            }
            "area lock" => {
                let n = o.doc.current;
                self.lock(n);
            }
            "area visible" => {
                o.doc.area_mut().visible ^= true;
                self.restain();
                self.changed();
            }
            "area previous" | "area next" => {
                let n = o.doc.areas.len();
                o.doc.current = if id == "area next" { (o.doc.current + 1) % n } else { (o.doc.current + n - 1) % n };
                self.restain();
            }
            "preview" => self.preview(false),
            "preview area" => self.preview(true),
            "clean area" => self.clean(true, false),
            "clean all" => self.clean(false, false),
            "compare" => self.compare = if self.compare == Compare::Cleaned { Compare::Original } else { Compare::Cleaned },
            "split" => self.compare = if self.compare == Compare::SplitV { Compare::Cleaned } else { Compare::SplitV },
            "side" => self.compare = if self.compare == Compare::Side { Compare::Cleaned } else { Compare::Side },
            "difference" => self.compare = if self.compare == Compare::Difference { Compare::Cleaned } else { Compare::Difference },
            "fit" => o.view.zoom = None,
            "actual" => o.view.zoom = Some(1.0),
            "double" => o.view.zoom = Some(2.0),
            "timeline fit" => o.time.fit(&o.info),
            "timeline in" => o.time.zoom(&o.info, 1.6, None, o.playhead),
            "timeline out" => o.time.zoom(&o.info, 1.0 / 1.6, None, o.playhead),
            "timeline range" => match o.extra.range {
                Some(r) => o.time.show(&o.info, r),
                None => self.say("Set a loop range first (Shift+I, Shift+O).", false),
            },
            "timeline area" => {
                let r = (o.doc.area().start, o.doc.area().stop);
                o.time.show(&o.info, r);
            }
            _ => debug_assert!(false, "unknown command {id}"),
        }
    }

    pub fn shortcuts(&mut self) {
        if self.dialog.is_some() || self.ctx.text_edit_focused() {
            return;
        }
        let mut hits = vec![];
        self.ctx.input_mut(|i| {
            // The ones with more modifiers first, or Ctrl+Shift+Z would count as Ctrl+Z.
            let mut all: Vec<_> = COMMANDS.iter().filter(|c| c.0 != "magnifier").filter_map(|c| Some((c.0, parse(c.2)?))).collect();
            all.sort_by_key(|(_, (m, _))| 3 - (u8::from(m.command) + u8::from(m.shift) + u8::from(m.alt)));
            for (id, (m, k)) in all {
                for _ in 0..i.count_and_consume_key(m, k) {
                    hits.push(id);
                }
            }
            if i.consume_key(Modifiers::COMMAND, Key::Y) {
                hits.push("redo");
            }
            if i.count_and_consume_key(Modifiers::NONE, Key::Equals) > 0 {
                hits.push("timeline in");
            }
        });
        // Holding Q shows the original. Z shows the magnifier while held, or switches it with a tap.
        let (q, z, up) = self.ctx.input(|i| (i.key_down(Key::Q), i.key_pressed(Key::Z) && i.modifiers.is_none(), i.key_released(Key::Z)));
        self.hold_original = q;
        if z && self.magnified_at.is_none() {
            self.magnified_at = Some(Instant::now());
            self.magnifier ^= true;
        }
        if up && let Some(at) = self.magnified_at.take() && at.elapsed() > Duration::from_millis(350) {
            self.magnifier ^= true;
        }
        if self.ctx.input_mut(|i| i.consume_key(Modifiers::NONE, Key::Escape)) && self.full {
            hits.push("full");
        }
        for id in hits {
            self.run(id);
        }
    }

    // -- between two pictures
    pub fn pump(&mut self) {
        if let Some((path, r)) = &self.opening && let Ok(got) = r.try_recv() {
            let path = path.clone();
            self.opening = None;
            self.opened(path, got);
        }
        if let Some((_, r)) = &self.picking && let Ok(got) = r.try_recv() {
            let what = self.picking.take().map(|p| p.0);
            match (what, got) {
                (Some(Pick::Open), Some(p)) => self.ask_open(p),
                (Some(Pick::Save), Some(p)) => self.save_to(p),
                (Some(Pick::Export), Some(p)) => self.export_to(p),
                _ => {}
            }
        }
        if let Some(v) = self.greeting.as_ref().and_then(|g| g.try_recv().ok()) {
            self.greeting = None;
            if v["event"] == "done" && v["protocol"] != crate::service::PROTOCOL {
                self.service = None;
                self.say(format!("Finished results cannot be shown: the results service speaks version {} and this window version {}.",
                                 v["protocol"], crate::service::PROTOCOL), true);
            }
        }
        // After a crash the service has to look everything up anew.
        let again = self.service.as_ref().map_or(0, |s| s.again.load(std::sync::atomic::Ordering::Relaxed));
        if std::mem::replace(&mut self.again, again) != again && let Some(o) = &mut self.open {
            o.check_at = Some(Instant::now());
        }
        for news in self.jobs.poll() {
            match news {
                News::Results => {
                    if let Some(o) = &mut self.open {
                        o.check_at = Some(Instant::now());
                    }
                }
                News::Ready => {}
                News::Over(n) => self.over(n),
            }
        }
        if let Some(r) = self.play_after && self.open.as_ref().is_some_and(|o| o.looked && !o.checking()) {
            self.play_after = None;
            if self.dialog.is_none() && self.open.as_ref().is_some_and(|o| o.view.act.is_none()) {
                self.seek(r.0);
                self.repeat = Repeat::Preview;
                self.play(true);
            }
        }
        let (got, wait, ended) = self.player.poll();
        if let Some(got) = got {
            match got {
                Ok(shown) => {
                    if let Some(o) = &mut self.open {
                        if self.player.playing() || ended {
                            o.playhead = shown.index;
                        }
                        o.shown = Some(shown);
                    }
                }
                Err(e) => self.say(e, true),
            }
        }
        if ended && let Some(o) = &self.open {
            self.player.seek(o.playhead);
        }
        if let Some(w) = wait {
            self.ctx.request_repaint_after(w);
        }
        let mut again = false;
        let mut problem = None;
        if let Some(o) = &mut self.open {
            if let Some(got) = o.asking.as_ref().and_then(|r| r.try_recv().ok()) {
                o.asking = None;
                match got {
                    Ok(look) => {
                        let look = Arc::new(look);
                        self.player.set_look(self.service.clone().map(|s| (s, look.clone())));
                        if !look.cuts.is_empty() {
                            o.cuts = look.cuts.clone();
                        }
                        o.look = Some(look);
                        o.looked = true;
                        o.cover();
                        again = !self.player.playing();
                    }
                    Err(e) => problem = Some(format!("Finished results could not be looked up. {e}")),
                }
            }
            if again {
                self.player.seek(o.playhead); // The same frame, with what has changed.
            }
            o.thumbs.collect(&self.ctx);
            match o.check_at {
                Some(at) if o.asking.is_none() && at <= Instant::now() => self.look(),
                Some(at) => self.ctx.request_repaint_after(at.saturating_duration_since(Instant::now()).max(Duration::from_millis(8))),
                None => {}
            }
        }
        if let Some(p) = problem {
            self.say(p, true);
        }
        if self.jobs.current.is_some() {
            self.ctx.request_repaint_after(Duration::from_millis(250));
        }
        self.toasts.retain(|t| t.at.elapsed() < Duration::from_secs(if t.bad { 9 } else { 4 }));
        if !self.toasts.is_empty() {
            self.ctx.request_repaint_after(Duration::from_millis(300));
        }
        self.meter.tick();
    }

    fn over(&mut self, n: usize) {
        let p = &self.jobs.past[n];
        let (outcome, title, detail, then) = (p.outcome, p.job.title.clone(), p.detail.clone(), p.job.then);
        let hit = match &p.job.what {
            What::Reconstruct { ranges, areas, .. } => Some((ranges.clone(), areas.clone())),
            What::Export { .. } => None,
        };
        if let (Some(o), Some((ranges, areas))) = (&mut self.open, hit) {
            let ids: Vec<String> = areas.unwrap_or_else(|| o.doc.areas.iter().filter(|a| a.enabled).map(|a| a.id.clone()).collect());
            for id in ids {
                for r in &ranges {
                    o.failed.retain(|f| !(f.0 == id && f.1 < r.1 && r.0 < f.2));
                    if outcome == Outcome::Failed {
                        o.failed.push((id.clone(), r.0, r.1));
                    }
                }
            }
        }
        match outcome {
            Outcome::Done => {
                self.say(format!("{title}: finished"), false);
                if let Some(r) = then && let Some(o) = &mut self.open && !self.player.playing() {
                    // Show what was asked for. The frames come with their results, once those are matched.
                    o.check_at = Some(Instant::now());
                    self.insist = false;
                    if self.prefs.autoplay {
                        self.play_after = Some(r);
                    }
                    if !(r.0 <= o.playhead && o.playhead < r.1) {
                        self.seek(r.0);
                    }
                }
            }
            Outcome::Cancelled => self.say(format!("{title}: stopped. Finished parts are kept."), false),
            Outcome::Failed => {
                self.say(format!("{title} failed. {detail}"), true);
                self.tab = 1;
            }
        }
    }

    pub fn close(&mut self) {
        self.player.close();
        let mut ends = vec![];
        for l in [self.jobs.link.take(), self.service.take()].into_iter().flatten() {
            ends.push(std::thread::spawn(move || l.close(Duration::from_secs(6))));
        }
        for e in ends {
            _ = e.join();
        }
        if let Ok(text) = serde_json::to_string_pretty(&self.prefs) {
            _ = std::fs::write(self.setup.data.join("studio.json"), text);
        }
        // Copies of projects that were handed to the worker.
        for f in std::fs::read_dir(&self.setup.data).into_iter().flatten().flatten() {
            let name = f.file_name().to_string_lossy().into_owned();
            if name.starts_with(&format!("job{}-", std::process::id())) {
                _ = std::fs::remove_file(f.path());
            }
        }
    }
}

/// Memory of three programs with everything they started. Python on Windows is a small starter and the real program.
pub fn memory(ids: [u32; 3]) -> [u64; 3] {
    use sysinfo::{Pid, ProcessRefreshKind, ProcessesToUpdate, System};
    let Ok(mut s) = System::new() else { return [0; 3] };
    s.refresh_processes_specifics(ProcessesToUpdate::All, false, ProcessRefreshKind::nothing().with_memory().without_tasks());
    let mut sum = [0; 3];
    for p in s.processes().values() {
        let mut at = Some(p);
        for _ in 0..4 {
            let Some(q) = at else { break };
            if let Some(n) = ids.iter().position(|&i| i != 0 && Pid::from_u32(i) == q.pid()) {
                sum[n] += p.memory();
                break;
            }
            at = q.parent().and_then(|id| s.process(id));
        }
    }
    sum
}

fn same(a: &Path, b: &Path) -> bool {
    a == b || matches!((a.canonicalize(), b.canonicalize()), (Ok(a), Ok(b)) if a == b)
}

pub fn resize(size: f32, by: i32) -> f32 {
    // One pixel at a time where it matters, larger steps for large brushes.
    let step = if size < 12.0 { 1.0 } else if size < 40.0 { 2.0 } else { (size * 0.08).round() };
    let size = size + by as f32 * step;
    size.round().clamp(1.0, 600.0)
}

impl Open {
    /// Stretches of frames with the same amount finished, for the whole video.
    pub fn cover(&mut self) {
        let Some(look) = &self.look else { return };
        let len = self.info.len();
        let mut steps: Vec<(usize, i32, i32)> = vec![];
        for a in self.doc.areas.iter().filter(|a| a.enabled && !a.is_empty()) {
            steps.push((a.start, 1, 0));
            steps.push((a.stop, -1, 0));
            for &(from, to) in look.areas.get(&a.id).map(|s| &s.ready[..]).unwrap_or_default() {
                let (from, to) = (from.max(a.start), to.min(a.stop));
                if from < to {
                    steps.push((from, 0, 1));
                    steps.push((to, 0, -1));
                }
            }
        }
        steps.sort_unstable();
        let (mut at, mut need, mut have) = (0, 0, 0);
        let mut out: Vec<(usize, usize, State)> = vec![];
        for (to, n, h) in steps.into_iter().chain([(len, 0, 0)]) {
            if to > at {
                let state = match (need, have) {
                    (0, _) => State::Idle,
                    (n, h) if h >= n => State::Done,
                    (_, 0) => State::Missing,
                    _ => State::Part,
                };
                match out.last_mut() {
                    Some(l) if l.2 == state => l.1 = to,
                    _ => out.push((at, to, state)),
                }
                at = to;
            }
            (need, have) = (need + n, have + h);
        }
        self.coverage = out;
    }

    pub fn state(&self, i: usize) -> State {
        self.coverage.iter().find(|c| c.0 <= i && i < c.1).map_or(State::Idle, |c| c.2)
    }

    /// Finished and needed frames, for an area.
    pub fn done(&self, n: usize) -> (usize, usize) {
        let a = &self.doc.areas[n];
        let ready = self.look.as_ref().and_then(|l| l.areas.get(&a.id));
        let have = ready.map_or(0, |s| s.ready.iter().map(|r| r.1.min(a.stop).saturating_sub(r.0.max(a.start))).sum());
        (have, a.stop - a.start)
    }

    /// Before the shared settings change: other areas with finished results get the present ones for themselves.
    /// Adjusting the second watermark must not undo the first. Returns their names.
    pub fn keep_finished(&mut self) -> Vec<String> {
        let shared = self.doc.defaults.clone();
        let mut names = vec![];
        for n in 0..self.doc.areas.len() {
            if n != self.doc.current && self.doc.areas[n].settings.is_none() && self.done(n).0 > 0 {
                self.doc.areas[n].settings = Some(shared.clone());
                names.push(format!("“{}”", self.doc.areas[n].name));
            }
        }
        names
    }

    pub fn checking(&self) -> bool {
        self.asking.is_some() || self.check_at.is_some()
    }
}

impl Meter {
    /// Memory of the three programs, looked at every two seconds.
    pub fn measure(&mut self, ids: [u32; 3]) {
        if let Some(rx) = &self.asked && let Ok([a, b, c]) = rx.try_recv() {
            self.memory = (a, b, c);
            self.asked = None;
        }
        if self.asked.is_some() || self.memory_at.is_some_and(|t| t.elapsed() < Duration::from_secs(2)) {
            return;
        }
        self.memory_at = Some(Instant::now());
        let (tx, rx) = std::sync::mpsc::channel();
        self.asked = Some(rx);
        std::thread::spawn(move || tx.send(memory(ids)));
    }

    fn tick(&mut self) {
        if let Some(last) = self.last {
            self.frames.push_back(last.elapsed().as_secs_f32() * 1000.0);
            if self.frames.len() > 240 {
                self.frames.pop_front();
            }
        }
        self.last = Some(Instant::now());
    }

    pub fn worked(&mut self, since: Instant) {
        self.work.push_back(since.elapsed().as_secs_f32() * 1000.0);
        if self.work.len() > 240 {
            self.work.pop_front();
        }
    }

    pub fn middle(v: &std::collections::VecDeque<f32>, share: f32) -> f32 {
        let mut v: Vec<f32> = v.iter().copied().collect();
        v.sort_by(f32::total_cmp);
        v.get(((v.len() as f32 * share) as usize).min(v.len().saturating_sub(1))).copied().unwrap_or(0.0)
    }
}
