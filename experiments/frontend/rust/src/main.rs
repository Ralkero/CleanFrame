#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
//! CleanFrame Studio: `cleanframe-studio [FILE] [--data FOLDER] [--python EXE] [--service FILE] [--no-ai]
//! [--script FILE --out FOLDER] [--size WxH] [--no-vsync]`

use cleanframe_studio::app::{Prefs, Setup, Studio};
use cleanframe_studio::{auto, gpu};
use eframe::{egui, egui_wgpu, wgpu};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Instant;

struct App {
    studio: Studio,
    events: Option<Arc<std::sync::Mutex<std::collections::VecDeque<(Vec<egui::Event>, egui::Modifiers)>>>>,
    over: Option<i32>,
    held: egui::Modifiers,
}

impl eframe::App for App {
    fn logic(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        self.studio.pump();
        if self.studio.auto.is_some() && self.over.is_none() {
            if auto::step(&mut self.studio) || self.studio.started.elapsed() > auto::LIMIT {
                self.over = Some(self.studio.auto.as_ref().map_or(0, |a| i32::from(a.bad > 0)));
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
        }
    }

    fn ui(&mut self, ui: &mut egui::Ui, _: &mut eframe::Frame) {
        let begun = Instant::now();
        self.studio.shortcuts();
        self.studio.frame(ui);
        self.studio.meter.worked(begun);
    }

    fn raw_input_hook(&mut self, _: &egui::Context, raw: &mut egui::RawInput) {
        if let Some((events, m)) = self.events.as_ref().and_then(|e| e.lock().unwrap().pop_front()) {
            if m != self.held {
                raw.events.push(egui::Event::ModifiersChanged(m));
                self.held = m;
            }
            raw.events.extend(events);
        }
        if self.events.is_some() {
            raw.focused = true;
        }
    }

    /// Only the window's place is remembered this way. The layout has its own settings.
    fn persist_egui_memory(&self) -> bool {
        false
    }

    fn on_exit(&mut self) {
        self.studio.close();
    }
}

fn find(start: &Path, name: &str) -> Option<PathBuf> {
    start.ancestors().map(|a| a.join(name)).find(|p| p.exists())
}

fn main() {
    let started = Instant::now();
    let mut file = None;
    let (mut data, mut python, mut service, mut script, mut out, mut size) = (None, None, None, None, None, None);
    let mut ai = true;
    let mut vsync = true;
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        match a.as_str() {
            "--data" => data = args.next().map(PathBuf::from),
            "--python" => python = args.next().map(PathBuf::from),
            "--service" => service = args.next().map(PathBuf::from),
            "--script" => script = args.next().map(PathBuf::from),
            "--out" => out = args.next().map(PathBuf::from),
            "--size" => size = args.next().and_then(|s| s.split_once('x').and_then(|(w, h)| Some([w.parse().ok()?, h.parse().ok()?]))),
            "--no-ai" => ai = false,
            "--no-vsync" => vsync = false,
            _ => file = Some(PathBuf::from(a)),
        }
    }
    let exe = std::env::current_exe().unwrap_or_default();
    // In the repository, everything needed is found from the program's own place.
    let python = python.or_else(|| find(&exe, if cfg!(windows) { ".venv/Scripts/python.exe" } else { ".venv/bin/python" })).unwrap_or("python".into());
    let service = service.or_else(|| find(&exe, "experiments/frontend/service/cleanframe_service.py")).unwrap_or("cleanframe_service.py".into());
    let data = data.unwrap_or_else(|| {
        let home = std::env::var_os("CLEANFRAME_HOME").map(PathBuf::from);
        home.or_else(|| std::env::home_dir().map(|h| h.join(".cleanframe"))).unwrap_or_default().join("studio")
    });
    let mut prefs: Prefs = std::fs::read_to_string(data.join("studio.json")).ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or_default();
    if script.is_some() {
        prefs = Prefs::default(); // The same start every time.
    }
    let size: [f32; 2] = size.unwrap_or([1440.0, 900.0]);
    let mut setup = egui_wgpu::WgpuSetupCreateNew::without_display_handle();
    setup.power_preference = wgpu::PowerPreference::HighPerformance;
    let usual = setup.device_descriptor.clone();
    setup.device_descriptor = Arc::new(move |adapter| {
        let mut d = usual(adapter);
        d.required_features |= adapter.features() & gpu::Gpu::FEATURES;
        d.memory_hints = wgpu::MemoryHints::MemoryUsage;
        d
    });
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default().with_title("CleanFrame Studio (prototype)").with_app_id("cleanframe-studio")
            .with_inner_size(size).with_min_inner_size([960.0, 600.0]),
        wgpu_options: egui_wgpu::WgpuConfiguration { wgpu_setup: egui_wgpu::WgpuSetup::CreateNew(setup),
            surface: egui_wgpu::SurfaceConfig { present_mode: if vsync { wgpu::PresentMode::AutoVsync } else { wgpu::PresentMode::AutoNoVsync }, ..egui_wgpu::SurfaceConfig::LOW_LATENCY },
            ..Default::default() },
        persist_window: script.is_none(),
        persistence_path: Some(data.join("window.ron")),
        ..Default::default()
    };
    let automatic = script.is_some();
    let done = eframe::run_native("cleanframe-studio", options, Box::new(move |cc| {
        let mut studio = Studio::new(cc, Setup { python, service, data, ai }, prefs, started)?;
        let mut events = None;
        if let Some(script) = script {
            let a = auto::Auto::new(&script, out.unwrap_or_else(|| "out".into()))?;
            events = Some(a.events.clone());
            studio.auto = Some(a);
            cc.egui_ctx.data_mut(|d| d.insert_temp(egui::Id::unique("automatic"), true));
        }
        if let Some(f) = file {
            studio.load(f);
        }
        Ok(Box::new(App { studio, events, over: None, held: Default::default() }))
    }));
    if let Err(e) = done {
        eprintln!("{e}");
        if !automatic {
            rfd::MessageDialog::new().set_title("CleanFrame Studio").set_description(format!("The window could not be opened.\n\n{e}")).show();
        }
        std::process::exit(2);
    }
}
