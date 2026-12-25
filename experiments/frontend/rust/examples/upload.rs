//! How long a decoded frame takes to the graphics card and back out of the way.  cargo run --release --example upload VIDEO...
use cleanframe_studio::gpu::Gpu;
use cleanframe_studio::media::{Reader, probe};
use egui_wgpu::wgpu;
use std::time::Instant;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let instance = wgpu::Instance::default();
    let adapter = pollster::block_on(instance.request_adapter(&wgpu::RequestAdapterOptions { power_preference: wgpu::PowerPreference::HighPerformance, ..Default::default() }))?;
    let mut limits = wgpu::Limits::default();
    limits.max_texture_dimension_2d = 16384;
    let (device, queue) = pollster::block_on(adapter.request_device(&wgpu::DeviceDescriptor {
        required_features: adapter.features() & wgpu::Features::TEXTURE_FORMAT_16BIT_NORM, required_limits: limits, ..Default::default() }))?;
    println!("{} ({:?})", adapter.get_info().name, adapter.get_info().backend);
    let gpu = Gpu::with(device, queue, "test".into(), wgpu::TextureFormat::Rgba8Unorm);
    for path in std::env::args().skip(1) {
        let info = probe(path.as_ref())?;
        let mut reader = Reader::new(&info, 8)?;
        let mut frames = vec![];
        for i in 0..8 {
            frames.extend(reader.frame(i, |_| true)?);
        }
        let mut slot = gpu.slot(&frames[0])?;
        let (mut ask, mut all) = (vec![], vec![]);
        for n in 0..400 {
            let t = Instant::now();
            gpu.fill(&mut slot, &frames[n % frames.len()], &[])?;
            gpu.queue.submit([]);
            let asked = t.elapsed().as_secs_f64() * 1000.0;
            gpu.device.poll(wgpu::PollType::wait_indefinitely())?;
            if n >= 50 {
                ask.push(asked);
                all.push(t.elapsed().as_secs_f64() * 1000.0);
            }
        }
        for (name, v) in [("handed over", &mut ask), ("arrived", &mut all)] {
            v.sort_by(f64::total_cmp);
            println!("{}x{} {name}: median {:.2} p95 {:.2} worst {:.2} ms", info.w, info.h, v[v.len() / 2], v[v.len() * 95 / 100], v[v.len() - 1]);
        }
    }
    Ok(())
}
