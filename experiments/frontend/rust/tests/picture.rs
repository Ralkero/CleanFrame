//! What the graphics card really draws, read back from it.  Needs the test footage and a graphics card.
use cleanframe_studio::blend::Patch;
use cleanframe_studio::gpu::{Gpu, Uniforms};
use cleanframe_studio::media::{Frame, Reader, probe};
use egui_wgpu::wgpu;

const W: u32 = 960;
const H: u32 = 540;

fn draw(gpu: &Gpu, slot: &cleanframe_studio::gpu::Slot, f: &Frame, cleaned: bool) -> Vec<u8> {
    let target = gpu.device.create_texture(&wgpu::TextureDescriptor {
        label: None, size: wgpu::Extent3d { width: W, height: H, depth_or_array_layers: 1 }, mip_level_count: 1, sample_count: 1,
        dimension: wgpu::TextureDimension::D2, format: wgpu::TextureFormat::Rgba8Unorm,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_SRC, view_formats: &[],
    });
    let (w, h) = f.plane_size(0);
    let (cw, ch) = f.plane_size(1);
    let u = Uniforms {
        m: [2.0, 0.0, 0.0, 2.0], t: [0.0, 0.0, 0.5, 0.0], size: [w as f32, h as f32, W as f32, H as f32], yuv: f.color.scales().map(|v| v / 255.0),
        k: [f.color.kr, f.color.kb, cw as f32, ch as f32], view: [cleaned as u8 as f32, 0.0, 0.0, 1.0], show: [0.0; 4], more: [0.0; 4],
    };
    gpu.draw(&target.create_view(&Default::default()), slot, &gpu.marks(w, h), &u);
    let buffer = gpu.device.create_buffer(&wgpu::BufferDescriptor {
        label: None, size: (W * H * 4) as u64, usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ, mapped_at_creation: false });
    let mut e = gpu.device.create_command_encoder(&Default::default());
    e.copy_texture_to_buffer(target.as_image_copy(), wgpu::TexelCopyBufferInfo { buffer: &buffer,
        layout: wgpu::TexelCopyBufferLayout { offset: 0, bytes_per_row: Some(W * 4), rows_per_image: None } },
        wgpu::Extent3d { width: W, height: H, depth_or_array_layers: 1 });
    gpu.queue.submit([e.finish()]);
    buffer.slice(..).map_async(wgpu::MapMode::Read, |r| r.unwrap());
    gpu.device.poll(wgpu::PollType::wait_indefinitely()).unwrap();
    buffer.slice(..).get_mapped_range().unwrap().to_vec()
}

#[test]
fn a_reused_slot_shows_nothing_old() {
    let adapter = pollster::block_on(wgpu::Instance::default().request_adapter(&Default::default())).expect("a graphics card");
    let (device, queue) = pollster::block_on(adapter.request_device(&wgpu::DeviceDescriptor {
        required_features: adapter.features() & wgpu::Features::TEXTURE_FORMAT_16BIT_NORM, ..Default::default() })).unwrap();
    let gpu = Gpu::with(device, queue, "test".into(), wgpu::TextureFormat::Rgba8Unorm);
    let info = probe("../../../build/p14/media/1080p24.mp4".as_ref()).expect("tools/footage.py makes the videos");
    let mut reader = Reader::new(&info, 4).unwrap();
    let day = reader.frame(200, |_| true).unwrap().unwrap();
    let night = reader.frame(300, |_| true).unwrap().unwrap();
    let patch = || Patch { plane: 0, x: 600, y: 300, w: 200, h: 100, data: vec![235; 200 * 100] };
    let mut slot = gpu.slot(&day).unwrap();
    gpu.fill(&mut slot, &day, &[patch()]).unwrap();
    let (original, cleaned) = (draw(&gpu, &slot, &day, false), draw(&gpu, &slot, &day, true));
    let inside = ((170 * W + 350) * 4) as usize;
    assert!(original != cleaned && cleaned[inside] != original[inside], "the repaired part is shown");
    assert_eq!(original[..W as usize * 4], cleaned[..W as usize * 4], "and only that");
    // The same slot, for a frame of which nothing has been cleaned.
    gpu.fill(&mut slot, &night, &[]).unwrap();
    let plain = draw(&gpu, &slot, &night, false);
    assert!(plain != original);
    assert!(plain == draw(&gpu, &slot, &night, true), "nothing of the earlier frame is left");
    // And back again.
    gpu.fill(&mut slot, &day, &[patch()]).unwrap();
    assert!(cleaned == draw(&gpu, &slot, &day, true));
}
