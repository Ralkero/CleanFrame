//! Video on the graphics card: samples go up as they come out of the decoder, a shader does the rest.

use crate::blend::Patch;
use crate::mask::Rect as Area;
use crate::media::Frame;
use bytemuck::{Pod, Zeroable};
use eframe::wgpu;
use egui_wgpu::{CallbackResources, CallbackTrait, ScreenDescriptor};
use std::sync::Arc;

#[repr(C)]
#[derive(Clone, Copy, Pod, Zeroable, Debug)]
pub struct Uniforms {
    pub m: [f32; 4],
    pub t: [f32; 4],
    pub size: [f32; 4],
    pub yuv: [f32; 4],
    pub k: [f32; 4],
    pub view: [f32; 4],
    pub show: [f32; 4],
    pub more: [f32; 4],
}

pub struct Gpu {
    pub device: wgpu::Device,
    pub queue: wgpu::Queue,
    pub name: String,
    wide: bool,
    pipeline: wgpu::RenderPipeline,
    uniforms: wgpu::BindGroupLayout,
    frames: wgpu::BindGroupLayout,
    masks: wgpu::BindGroupLayout,
    smooth: wgpu::Sampler,
}

/// The textures of one frame. A few of them take turns.
pub struct Slot {
    pub w: usize,
    pub h: usize,
    pub bits: u32,
    planes: [wgpu::Texture; 3],
    clean: Option<[wgpu::Texture; 3]>,
    /// Whether the cleaned picture is one of its own, so not every frame needs two.
    apart: bool,
    bind: wgpu::BindGroup,
    chroma: (usize, usize),
}

/// The marks of the current area: paint, core, alpha, and flags for other areas and protection.
pub struct Marks {
    texture: wgpu::Texture,
    bind: wgpu::BindGroup,
    pub w: usize,
    pub h: usize,
}

fn sampled(binding: u32) -> wgpu::BindGroupLayoutEntry {
    wgpu::BindGroupLayoutEntry {
        binding,
        visibility: wgpu::ShaderStages::FRAGMENT,
        ty: wgpu::BindingType::Texture {
            sample_type: wgpu::TextureSampleType::Float { filterable: true },
            view_dimension: wgpu::TextureViewDimension::D2,
            multisampled: false,
        },
        count: None,
    }
}

fn full(w: usize, h: usize) -> wgpu::Extent3d {
    wgpu::Extent3d { width: w as u32, height: h as u32, depth_or_array_layers: 1 }
}

impl Gpu {
    pub const FEATURES: wgpu::Features = wgpu::Features::TEXTURE_FORMAT_16BIT_NORM;

    pub fn new(state: &egui_wgpu::RenderState) -> Arc<Self> {
        let a = state.adapter.get_info();
        Self::with(state.device.clone(), state.queue.clone(), format!("{} ({:?})", a.name, a.backend), state.target_format)
    }

    /// Without egui, for a window made with something else.
    pub fn with(device: wgpu::Device, queue: wgpu::Queue, name: String, target: wgpu::TextureFormat) -> Arc<Self> {
        let layout = |label, entries: &[wgpu::BindGroupLayoutEntry]| {
            device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor { label: Some(label), entries })
        };
        let uniforms = layout("view", &[wgpu::BindGroupLayoutEntry {
            binding: 0,
            visibility: wgpu::ShaderStages::VERTEX_FRAGMENT,
            ty: wgpu::BindingType::Buffer { ty: wgpu::BufferBindingType::Uniform, has_dynamic_offset: false, min_binding_size: None },
            count: None,
        }]);
        let mut entries: Vec<_> = (0..6).map(sampled).collect();
        entries.push(wgpu::BindGroupLayoutEntry {
            binding: 6,
            visibility: wgpu::ShaderStages::FRAGMENT,
            ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Filtering),
            count: None,
        });
        let frames = layout("frame", &entries);
        let masks = layout("masks", &[sampled(0)]);
        let shader = device.create_shader_module(wgpu::include_wgsl!("video.wgsl"));
        let pipeline_layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("video"),
            bind_group_layouts: &[Some(&uniforms), Some(&frames), Some(&masks)],
            ..Default::default()
        });
        let pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("video"),
            layout: Some(&pipeline_layout),
            vertex: wgpu::VertexState { module: &shader, entry_point: Some("vs"), buffers: &[], compilation_options: Default::default() },
            fragment: Some(wgpu::FragmentState {
                module: &shader,
                entry_point: Some("fs"),
                targets: &[Some(target.into())],
                compilation_options: Default::default(),
            }),
            primitive: Default::default(),
            depth_stencil: None,
            multisample: Default::default(),
            multiview_mask: None,
            cache: None,
        });
        let smooth = device.create_sampler(&wgpu::SamplerDescriptor {
            mag_filter: wgpu::FilterMode::Linear,
            min_filter: wgpu::FilterMode::Linear,
            ..Default::default()
        });
        Arc::new(Self {
            wide: device.features().contains(Self::FEATURES),
            queue,
            name,
            device,
            pipeline,
            uniforms,
            frames,
            masks,
            smooth,
        })
    }

    fn texture(&self, w: usize, h: usize, format: wgpu::TextureFormat) -> wgpu::Texture {
        self.device.create_texture(&wgpu::TextureDescriptor {
            label: None,
            size: full(w, h),
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format,
            usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST | wgpu::TextureUsages::COPY_SRC,
            view_formats: &[],
        })
    }

    fn planes(&self, f: &Frame) -> Result<[wgpu::Texture; 3], String> {
        let format = match (f.color.wide(), self.wide) {
            (false, _) => wgpu::TextureFormat::R8Unorm,
            (true, true) => wgpu::TextureFormat::R16Unorm,
            (true, false) => return Err("This graphics card cannot show video with more than 8 bits here.".into()),
        };
        Ok([0, 1, 2].map(|p| {
            let (w, h) = f.plane_size(p);
            self.texture(w, h, format)
        }))
    }

    fn bind(&self, planes: &[wgpu::Texture; 3], clean: &[wgpu::Texture; 3]) -> wgpu::BindGroup {
        let views: Vec<_> = planes.iter().chain(clean).map(|t| t.create_view(&Default::default())).collect();
        let mut entries: Vec<_> = views
            .iter()
            .enumerate()
            .map(|(i, v)| wgpu::BindGroupEntry { binding: i as u32, resource: wgpu::BindingResource::TextureView(v) })
            .collect();
        entries.push(wgpu::BindGroupEntry { binding: 6, resource: wgpu::BindingResource::Sampler(&self.smooth) });
        self.device.create_bind_group(&wgpu::BindGroupDescriptor { label: None, layout: &self.frames, entries: &entries })
    }

    pub fn slot(&self, f: &Frame) -> Result<Slot, String> {
        let planes = self.planes(f)?;
        let (w, h) = f.plane_size(0);
        Ok(Slot { w, h, bits: f.color.bits, bind: self.bind(&planes, &planes), planes, clean: None, apart: false, chroma: f.plane_size(1) })
    }

    fn write(&self, t: &wgpu::Texture, at: (usize, usize), size: (usize, usize), data: &[u8], stride: usize) {
        self.queue.write_texture(
            wgpu::TexelCopyTextureInfo {
                texture: t,
                mip_level: 0,
                origin: wgpu::Origin3d { x: at.0 as u32, y: at.1 as u32, z: 0 },
                aspect: wgpu::TextureAspect::All,
            },
            data,
            wgpu::TexelCopyBufferLayout { offset: 0, bytes_per_row: Some(stride as u32), rows_per_image: None },
            full(size.0, size.1),
        );
    }

    /// Puts a frame, and what has been cleaned on it, into a slot that nothing uses any more.
    pub fn fill(&self, slot: &mut Slot, f: &Frame, patches: &[Patch]) -> Result<(), String> {
        for p in 0..3 {
            let (data, stride) = f.plane(p);
            self.write(&slot.planes[p], (0, 0), f.plane_size(p), data, stride);
        }
        // The slot may still hold what was cleaned on an earlier frame. Without patches the frame itself is the result.
        if patches.is_empty() {
            if std::mem::take(&mut slot.apart) {
                slot.bind = self.bind(&slot.planes, &slot.planes);
            }
            return Ok(());
        }
        if slot.clean.is_none() {
            slot.clean = Some(self.planes(f)?);
        }
        if let Some(clean) = &slot.clean && !std::mem::replace(&mut slot.apart, true) {
            slot.bind = self.bind(&slot.planes, clean);
        }
        let clean = slot.clean.as_ref().ok_or("no textures")?;
        // The card copies the frame, which costs nothing here. Submitted first, or the patches would be copied over.
        let mut encoder = self.device.create_command_encoder(&Default::default());
        for p in 0..3 {
            let (w, h) = f.plane_size(p);
            encoder.copy_texture_to_texture(slot.planes[p].as_image_copy(), clean[p].as_image_copy(), full(w, h));
        }
        self.queue.submit([encoder.finish()]);
        for p in patches {
            let unit = if f.color.wide() { 2 } else { 1 };
            self.write(&clean[p.plane], (p.x, p.y), (p.w, p.h), &p.data, p.w * unit);
        }
        Ok(())
    }

    /// Draws into a texture instead of a window.
    pub fn draw(&self, to: &wgpu::TextureView, slot: &Slot, marks: &Marks, uniforms: &Uniforms) {
        let buffer = self.device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("view"),
            size: size_of::<Uniforms>() as u64,
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });
        self.queue.write_buffer(&buffer, 0, bytemuck::bytes_of(uniforms));
        let bind = self.device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: None,
            layout: &self.uniforms,
            entries: &[wgpu::BindGroupEntry { binding: 0, resource: buffer.as_entire_binding() }],
        });
        let mut encoder = self.device.create_command_encoder(&Default::default());
        {
            let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: to, depth_slice: None, resolve_target: None,
                    ops: wgpu::Operations { load: wgpu::LoadOp::Clear(wgpu::Color::BLACK), store: wgpu::StoreOp::Store },
                })],
                ..Default::default()
            });
            pass.set_pipeline(&self.pipeline);
            pass.set_bind_group(0, &bind, &[]);
            pass.set_bind_group(1, &slot.bind, &[]);
            pass.set_bind_group(2, &marks.bind, &[]);
            pass.draw(0..3, 0..1);
        }
        self.queue.submit([encoder.finish()]);
    }

    pub fn marks(&self, w: usize, h: usize) -> Marks {
        let texture = self.texture(w, h, wgpu::TextureFormat::Rgba8Unorm);
        let view = texture.create_view(&Default::default());
        let bind = self.device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: None,
            layout: &self.masks,
            entries: &[wgpu::BindGroupEntry { binding: 0, resource: wgpu::BindingResource::TextureView(&view) }],
        });
        Marks { texture, bind, w, h }
    }

    pub fn mark(&self, marks: &Marks, at: Area, rgba: &[u8]) {
        if !at.empty() {
            self.write(&marks.texture, (at.x, at.y), (at.w, at.h), rgba, at.w * 4);
        }
    }
}

impl Slot {
    pub fn fits(&self, f: &Frame) -> bool {
        (self.w, self.h) == f.plane_size(0) && self.bits == f.color.bits && self.chroma == f.plane_size(1)
    }

    pub fn bytes(&self) -> usize {
        let unit = if self.bits > 8 { 2 } else { 1 };
        (self.w * self.h + 2 * self.chroma.0 * self.chroma.1) * unit * if self.clean.is_some() { 2 } else { 1 }
    }
}

/// One picture on screen. Side by side needs two, the magnifier another.
pub struct Pane {
    pub gpu: Arc<Gpu>,
    pub slot: Arc<Slot>,
    pub marks: Arc<Marks>,
    pub uniforms: Uniforms,
    /// Tells the panes of a frame apart.
    pub number: usize,
}

#[derive(Default)]
struct Buffers(Vec<Option<(wgpu::Buffer, wgpu::BindGroup)>>);

impl CallbackTrait for Pane {
    fn prepare(&self, device: &wgpu::Device, queue: &wgpu::Queue, _screen: &ScreenDescriptor,
               _encoder: &mut wgpu::CommandEncoder, resources: &mut CallbackResources) -> Vec<wgpu::CommandBuffer> {
        let all = resources.entry::<Buffers>().or_insert_with(Buffers::default);
        if all.0.len() <= self.number {
            all.0.resize_with(self.number + 1, || None);
        }
        let (buffer, _) = all.0[self.number].get_or_insert_with(|| {
            let buffer = device.create_buffer(&wgpu::BufferDescriptor {
                label: Some("view"),
                size: size_of::<Uniforms>() as u64,
                usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
                mapped_at_creation: false,
            });
            let bind = device.create_bind_group(&wgpu::BindGroupDescriptor {
                label: None,
                layout: &self.gpu.uniforms,
                entries: &[wgpu::BindGroupEntry { binding: 0, resource: buffer.as_entire_binding() }],
            });
            (buffer, bind)
        });
        queue.write_buffer(buffer, 0, bytemuck::bytes_of(&self.uniforms));
        Vec::new()
    }

    fn paint(&self, _info: egui::PaintCallbackInfo, pass: &mut wgpu::RenderPass<'static>, resources: &CallbackResources) {
        let Some((_, bind)) = resources.get::<Buffers>().and_then(|b| b.0.get(self.number)?.as_ref()) else { return };
        pass.set_pipeline(&self.gpu.pipeline);
        pass.set_bind_group(0, bind, &[]);
        pass.set_bind_group(1, &self.slot.bind, &[]);
        pass.set_bind_group(2, &self.marks.bind, &[]);
        pass.draw(0..3, 0..1);
    }
}
