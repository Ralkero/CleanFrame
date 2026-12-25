//! Can Slint carry CleanFrame's video pipeline? `cleanframe-slint-trial VIDEO [--measure] [--shot FILE]`
//!
//! Decoder, player and shader are those of the Rust prototype. The video is drawn into a texture on Slint's own
//! graphics device and shown as an image. This is a trial of the framework, not a third prototype.

use cleanframe_studio::gpu::{Gpu, Marks, Uniforms};
use cleanframe_studio::media::{Info, Reader, probe};
use cleanframe_studio::player::{Player, Shown};
use slint::{ComponentHandle, ModelRc, VecModel};
use std::cell::RefCell;
use std::rc::Rc;
use std::sync::Arc;
use std::time::Instant;

slint::include_modules!();

struct Video {
    gpu: Arc<Gpu>,
    marks: Marks,
    player: Player,
    shown: Option<Shown>,
    targets: Vec<wgpu::Texture>,
    turn: usize,
}

#[derive(Default)]
struct Measure {
    started: Option<Instant>,
    step: usize,
    since: Option<Instant>,
    target: usize,
    drawn: Option<usize>,
    seeks: Vec<f64>,
    zooms: Vec<f64>,
    frames: Vec<f64>,
}

fn say(name: &str, v: &[f64]) {
    let mut v = v.to_vec();
    v.sort_by(f64::total_cmp);
    if !v.is_empty() {
        println!("{name}: median {:.1}  p95 {:.1}  worst {:.1} ms  n={}", v[v.len() / 2], v[(v.len() * 95 / 100).min(v.len() - 1)], v[v.len() - 1], v.len());
    }
}

/// The picture fitted into its pane, drawn into one of two textures in turn, as the other may still be on screen.
fn draw(v: &mut Video, info: &Info, (w, h): (u32, u32)) -> Option<slint::Image> {
    let shown = v.shown.as_ref()?;
    if v.targets.first().is_none_or(|t| (t.width(), t.height()) != (w, h)) {
        v.targets = (0..2).map(|_| v.gpu.device.create_texture(&wgpu::TextureDescriptor {
            label: Some("picture"), size: wgpu::Extent3d { width: w, height: h, depth_or_array_layers: 1 }, mip_level_count: 1, sample_count: 1,
            dimension: wgpu::TextureDimension::D2, format: wgpu::TextureFormat::Rgba8Unorm,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::TEXTURE_BINDING, view_formats: &[],
        })).collect();
    }
    v.turn ^= 1;
    let target = &v.targets[v.turn];
    let (vw, vh) = (info.w as f32, info.h as f32);
    let zoom = (w as f32 / vw).min(h as f32 / vh);
    let c = shown.frame.color;
    let peak = if c.wide() { 65535.0 } else { 255.0 };
    let (cw, ch) = shown.frame.plane_size(1);
    let u = Uniforms {
        m: [1.0 / zoom, 0.0, 0.0, 1.0 / zoom],
        t: [vw / 2.0 - w as f32 / 2.0 / zoom, vh / 2.0 - h as f32 / 2.0 / zoom, zoom, 0.0],
        size: [vw, vh, w as f32, h as f32],
        yuv: c.scales().map(|x| x / peak),
        k: [c.kr, c.kb, cw as f32, ch as f32],
        view: [0.0; 4], show: [0.0; 4], more: [0.0; 4],
    };
    v.gpu.draw(&target.create_view(&Default::default()), &shown.slot, &v.marks, &u);
    slint::Image::try_from(target.clone()).ok()
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let started = Instant::now();
    let args: Vec<String> = std::env::args().skip(1).collect();
    let path = args.iter().find(|a| !a.starts_with("--")).ok_or("Name a video.")?;
    let shot = args.iter().position(|a| a == "--shot").and_then(|i| args.get(i + 1)).cloned();
    let measuring = args.iter().any(|a| a == "--measure");
    slint::BackendSelector::new().require_wgpu_30(slint::wgpu_30::WGPUConfiguration::default()).select()?;
    let info = Arc::new(probe(path.as_ref())?);
    let app = Main::new()?;
    app.set_name(info.name().into());
    app.set_duration(info.duration() as f32);
    let area = |name: &str, a: f64, b: f64| Area { name: name.into(), start: (a * info.duration()) as f32, stop: (b * info.duration()) as f32 };
    app.set_areas(ModelRc::new(VecModel::from(vec![area("Release name", 0.0, 1.0), area("Studio credit", 0.15, 0.74)])));
    let mut reader = Reader::new(&info, 4)?;
    let mut thumbs = vec![];
    for n in 0..11 {
        let at = info.duration() * n as f64 / 11.0;
        if let Some(f) = reader.frame(info.at_time(at), |_| true)? {
            let pixels = slint::SharedPixelBuffer::<slint::Rgba8Pixel>::clone_from_slice(&f.small(&info, 192, 108), 192, 108);
            thumbs.push(Thumb { at: at as f32, picture: slint::Image::from_rgba8(pixels) });
        }
    }
    app.set_thumbs(ModelRc::new(VecModel::from(thumbs)));

    let video: Rc<RefCell<Option<Video>>> = Default::default();
    let m: Rc<RefCell<Measure>> = Default::default();
    let (v, i, weak) = (video.clone(), info.clone(), app.as_weak());
    app.window().set_rendering_notifier(move |state, api| {
        let Some(app) = weak.upgrade() else { return };
        match (state, api) {
            (slint::RenderingState::RenderingSetup, slint::GraphicsAPI::WGPU30 { device, queue, .. }) => {
                let gpu = Gpu::with(device.clone(), queue.clone(), "Slint".into(), wgpu::TextureFormat::Rgba8Unorm);
                let wake = app.as_weak();
                let mut player = Player::new(gpu.clone(), Arc::new(move || {
                    _ = wake.upgrade_in_event_loop(|a| a.window().request_redraw());
                }));
                player.open(i.clone());
                *v.borrow_mut() = Some(Video { marks: gpu.marks(i.w, i.h), gpu, player, shown: None, targets: vec![], turn: 0 });
            }
            (slint::RenderingState::BeforeRendering, _) => {
                let mut v = v.borrow_mut();
                let Some(v) = v.as_mut() else { return };
                let (new, wait, over) = v.player.poll();
                if let Some(Ok(s)) = new {
                    app.set_time(i.time(s.index) as f32);
                    app.set_clock(cleanframe_studio::app::clock(i.time(s.index), true).into());
                    v.shown = Some(s);
                }
                let k = app.window().scale_factor();
                let size = ((app.get_pane_width() * k).max(1.0) as u32, (app.get_pane_height() * k).max(1.0) as u32);
                if let Some(picture) = draw(v, &i, size) {
                    app.set_picture(picture);
                }
                app.set_playing(v.player.playing() && !over);
                if let Some(wait) = wait {
                    let weak = app.as_weak();
                    slint::Timer::single_shot(wait, move || if let Some(a) = weak.upgrade() { a.window().request_redraw() });
                }
            }
            _ => {}
        }
    })?;
    let (v, i) = (video.clone(), info.clone());
    app.on_seek(move |t| if let Some(v) = v.borrow_mut().as_mut() { v.player.seek(i.at_time(t.max(0.0) as f64)); });
    let (v, weak) = (video.clone(), app.as_weak());
    app.on_toggle(move || {
        if let Some(v) = v.borrow_mut().as_mut() {
            let at = v.shown.as_ref().map_or(0, |s| s.index);
            if v.player.playing() { v.player.seek(at); } else { v.player.play(at, 1.0, vec![], false); }
        }
        if let Some(a) = weak.upgrade() { a.window().request_redraw() }
    });

    let timer = slint::Timer::default();
    if measuring || shot.is_some() {
        let (v, i, weak) = (video.clone(), info.clone(), app.as_weak());
        timer.start(slint::TimerMode::Repeated, std::time::Duration::from_millis(1), move || {
            let Some(app) = weak.upgrade() else { return };
            let mut m = m.borrow_mut();
            let mut held = v.borrow_mut();
            let Some(v) = held.as_mut() else { return };
            let at = v.shown.as_ref().map(|s| s.index);
            if at.is_none() {
                return;
            }
            let now = Instant::now();
            let begun = *m.started.get_or_insert_with(|| {
                println!("first picture after {:.2} s", started.elapsed().as_secs_f64());
                now
            });
            if m.step < 30 {
                // Jumps, as in tools/bench.py.
                if m.since.is_some_and(|_| at != Some(m.target)) {
                    return;
                }
                if let Some(t) = m.since.take() {
                    m.seeks.push(t.elapsed().as_secs_f64() * 1000.0);
                    m.step += 1;
                }
                m.target = (m.step * 7919 + 100) % i.len();
                m.since = Some(now);
                v.player.seek(m.target);
            } else if m.step == 30 {
                v.player.play(0, 1.0, vec![], false);
                app.window().request_redraw();
                m.step = 31;
                m.since = Some(now);
            } else if m.step == 31 {
                if at != m.drawn {
                    m.drawn = at;
                    let t = begun.elapsed().as_secs_f64() * 1000.0;
                    m.frames.push(t);
                }
                if m.since.is_some_and(|t| t.elapsed().as_secs_f64() > 5.0) {
                    m.step = 32;
                    let gaps: Vec<f64> = m.frames.windows(2).skip(2).map(|w| w[1] - w[0]).collect();
                    say("jump", &m.seeks);
                    say("gap between frames while playing", &gaps);
                    println!("frames shown {}, too late {}", v.player.stats.shown, v.player.stats.dropped);
                    v.player.seek(m.target);
                }
            } else if m.step < 80 {
                let t = Instant::now();
                app.invoke_zoom(if m.step < 56 { 1.25 } else { 0.8 }, 600.0);
                app.window().request_redraw();
                m.zooms.push(t.elapsed().as_secs_f64() * 1000.0);
                m.step += 1;
            } else {
                drop(held);
                if let Some(path) = &shot && let Ok(p) = app.window().take_snapshot() {
                    let done = std::fs::File::create(path).ok().and_then(|f| {
                        let mut e = png::Encoder::new(std::io::BufWriter::new(f), p.width(), p.height());
                        e.set_color(png::ColorType::Rgba);
                        e.write_header().ok()?.write_image_data(p.as_bytes()).ok()
                    });
                    println!("picture {}", if done.is_some() { "saved" } else { "not saved" });
                }
                _ = slint::quit_event_loop();
            }
        });
    }
    app.run()?;
    if let Some(v) = video.borrow_mut().as_mut() {
        v.player.close();
    }
    Ok(())
}
