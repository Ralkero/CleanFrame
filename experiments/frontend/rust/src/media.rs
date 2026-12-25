//! Reading video: what is in a file, when each frame is shown, and frames by number.
//!
//! Frames stay in the video's own YUV samples until the graphics card converts them, so a 4K frame is 12 MB and is
//! copied once, straight out of the decoder.

use ffmpeg::ffi;
use ffmpeg::format::Pixel;
use ffmpeg::util::frame::video::Video;
use ffmpeg_next as ffmpeg;
use std::path::{Path, PathBuf};
use std::sync::Arc;

pub type Res<T> = Result<T, String>;

#[derive(Clone, Debug)]
pub struct Info {
    pub path: PathBuf,
    pub w: usize,
    pub h: usize,
    pub sar: (i32, i32),
    /// Counterclockwise, in degrees.
    pub rotation: i32,
    pub fps: f64,
    pub codec: String,
    pub pix: String,
    pub color: Color,
    pub audio: bool,
    pub stream: usize,
    /// Presentation time of every frame, in ticks. This is what makes variable frame rates exact.
    pub pts: Vec<i64>,
    pub tick: f64,
    pub last: i64,
    /// Frames that can be decoded without any other.
    pub keys: Vec<usize>,
    pub bytes: u64,
}

/// How samples become RGB. The same rules as `cleanframe.media.color`.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Color {
    pub kr: f32,
    pub kb: f32,
    pub full: bool,
    pub bits: u32,
    pub sx: usize,
    pub sy: usize,
}

impl Color {
    /// Black, range of luma, middle of chroma, range of chroma.
    pub fn scales(&self) -> [f32; 4] {
        let unit = (1u32 << (self.bits - 8)) as f32;
        if self.full {
            let peak = ((1u32 << self.bits) - 1) as f32;
            [0.0, peak, 128.0 * unit, peak]
        } else {
            [16.0 * unit, 219.0 * unit, 128.0 * unit, 224.0 * unit]
        }
    }

    pub fn rgb(&self, y: f32, u: f32, v: f32) -> [f32; 3] {
        let [y0, ys, c0, cs] = self.scales();
        let (l, cb, cr) = ((y - y0) / ys, (u - c0) / cs, (v - c0) / cs);
        let r = l + 2.0 * (1.0 - self.kr) * cr;
        let b = l + 2.0 * (1.0 - self.kb) * cb;
        let g = (l - self.kr * r - self.kb * b) / (1.0 - self.kr - self.kb);
        [r.clamp(0.0, 1.0), g.clamp(0.0, 1.0), b.clamp(0.0, 1.0)]
    }

    pub fn wide(&self) -> bool {
        self.bits > 8
    }
}

impl Info {
    pub fn len(&self) -> usize {
        self.pts.len()
    }

    /// Seconds from the first frame. `len()` gives the end of the video.
    pub fn time(&self, i: usize) -> f64 {
        let ticks = if i >= self.pts.len() { self.pts[self.pts.len() - 1] + self.last } else { self.pts[i] };
        (ticks - self.pts[0]) as f64 * self.tick
    }

    pub fn duration(&self) -> f64 {
        self.time(self.len())
    }

    /// The frame on screen at this time.
    pub fn at_time(&self, s: f64) -> usize {
        let ticks = s / self.tick + self.pts[0] as f64 + 1e-6;
        self.pts.partition_point(|&p| p as f64 <= ticks).saturating_sub(1)
    }

    pub fn lookup(&self, pts: i64) -> Option<usize> {
        self.pts.binary_search(&pts).ok()
    }

    pub fn variable(&self) -> bool {
        let gaps = || self.pts.windows(2).map(|w| w[1] - w[0]);
        let (low, high) = (gaps().min().unwrap_or(0), gaps().max().unwrap_or(0));
        high - low > 2.max(self.last / 20)
    }

    /// Size on screen, after rotation and pixel shape.
    pub fn display(&self) -> (f32, f32) {
        let w = self.w as f32 * self.sar.0 as f32 / self.sar.1 as f32;
        if self.rotation % 180 != 0 { (self.h as f32, w) } else { (w, self.h as f32) }
    }

    pub fn name(&self) -> String {
        self.path.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default()
    }
}

/// One decoded frame. The samples belong to FFmpeg and are shared, not copied.
pub struct Frame {
    pub index: usize,
    pub video: Video,
    pub color: Color,
}

impl Frame {
    pub fn plane(&self, p: usize) -> (&[u8], usize) {
        (self.video.data(p), self.video.stride(p))
    }

    /// Width and height of a plane, in samples.
    pub fn plane_size(&self, p: usize) -> (usize, usize) {
        let (w, h) = (self.video.width() as usize, self.video.height() as usize);
        if p == 0 { (w, h) } else { (w.div_ceil(self.color.sx), h.div_ceil(self.color.sy)) }
    }

    pub fn sample(&self, p: usize, x: usize, y: usize) -> u16 {
        let (d, stride) = self.plane(p);
        if self.color.wide() {
            let k = y * stride + 2 * x;
            u16::from_le_bytes([d[k], d[k + 1]])
        } else {
            d[y * stride + x] as u16
        }
    }

    pub fn bytes(&self) -> usize {
        (0..3).map(|p| self.plane_size(p).1 * self.video.stride(p)).sum()
    }

    /// The colour of one pixel, for the pixel inspector.
    pub fn rgb(&self, x: usize, y: usize) -> [u8; 3] {
        let (cx, cy) = (x / self.color.sx, y / self.color.sy);
        let c = self.color.rgb(self.sample(0, x, y) as f32, self.sample(1, cx, cy) as f32, self.sample(2, cx, cy) as f32);
        c.map(|v| (v * 255.0).round() as u8)
    }

    /// A small upright picture, averaged from a grid of samples. RGBA.
    pub fn small(&self, info: &Info, tw: usize, th: usize) -> Vec<u8> {
        let (dw, dh) = info.display();
        let angle = -(info.rotation as f32).to_radians();
        let (sin, cos) = angle.sin_cos();
        let taps = ((dw / tw as f32 / 2.0).ceil() as usize).clamp(1, 6);
        let sar = info.sar.0 as f32 / info.sar.1 as f32;
        let mut out = Vec::with_capacity(tw * th * 4);
        for ty in 0..th {
            for tx in 0..tw {
                let (mut y, mut u, mut v) = (0f32, 0f32, 0f32);
                for k in 0..taps * taps {
                    let fx = (tx as f32 + ((k % taps) as f32 + 0.5) / taps as f32) / tw as f32;
                    let fy = (ty as f32 + ((k / taps) as f32 + 0.5) / taps as f32) / th as f32;
                    let (px, py) = ((fx - 0.5) * dw, (fy - 0.5) * dh);
                    let sx = (px * cos + py * sin) / sar + info.w as f32 / 2.0;
                    let sy = -px * sin + py * cos + info.h as f32 / 2.0;
                    let (sx, sy) = ((sx.max(0.0) as usize).min(info.w - 1), (sy.max(0.0) as usize).min(info.h - 1));
                    y += self.sample(0, sx, sy) as f32;
                    u += self.sample(1, sx / self.color.sx, sy / self.color.sy) as f32;
                    v += self.sample(2, sx / self.color.sx, sy / self.color.sy) as f32;
                }
                let n = (taps * taps) as f32;
                let c = self.color.rgb(y / n, u / n, v / n);
                out.extend(c.map(|v| (v * 255.0).round() as u8));
                out.push(255);
            }
        }
        out
    }
}

/// The planar format that frames are kept in, equal to the video's own whenever possible.
fn planar(format: Pixel) -> (Pixel, u32, usize, usize) {
    use Pixel::*;
    match format {
        YUV420P | YUVJ420P => (format, 8, 2, 2),
        YUV422P | YUVJ422P => (format, 8, 2, 1),
        YUV444P | YUVJ444P => (format, 8, 1, 1),
        YUV420P10LE => (format, 10, 2, 2),
        YUV422P10LE => (format, 10, 2, 1),
        YUV444P10LE => (format, 10, 1, 1),
        YUV420P12LE => (format, 12, 2, 2),
        YUV422P12LE => (format, 12, 2, 1),
        YUV444P12LE => (format, 12, 1, 1),
        P010LE => (YUV420P10LE, 10, 2, 2),
        NV12 | NV21 => (YUV420P, 8, 2, 2),
        RGB24 | BGR24 | RGBA | BGRA | GBRP => (YUV444P, 8, 1, 1),
        GBRP10LE => (YUV444P10LE, 10, 1, 1),
        _ => (YUV420P, 8, 2, 2),
    }
}

fn matrix(code: i32, height: usize) -> (f32, f32) {
    match code {
        1 => (0.2126, 0.0722),
        4 => (0.30, 0.11),
        5 | 6 => (0.299, 0.114),
        7 => (0.212, 0.087),
        9 | 10 => (0.2627, 0.0593),
        _ if height >= 720 => (0.2126, 0.0722),
        _ => (0.299, 0.114),
    }
}

fn explain(what: &str) -> impl Fn(ffmpeg::Error) -> String + '_ {
    move |e| format!("{what}\n\nDetails: {e}")
}

fn open(path: &Path) -> Res<ffmpeg::format::context::Input> {
    ffmpeg::format::input(path).map_err(explain("This file could not be opened. It may be damaged or not a video."))
}

pub fn probe(path: &Path) -> Res<Info> {
    let mut input = open(path)?;
    let (stream, tick, fps, sar, audio);
    {
        let audio_stream = input.streams().any(|s| s.parameters().medium() == ffmpeg::media::Type::Audio);
        let s = input
            .streams()
            .find(|s| {
                s.parameters().medium() == ffmpeg::media::Type::Video
                    && !s.disposition().contains(ffmpeg::format::stream::Disposition::ATTACHED_PIC)
            })
            .ok_or("This file has no video in it.")?;
        let a = unsafe { (*s.parameters().as_ptr()).sample_aspect_ratio };
        let b = unsafe { (*s.as_ptr()).sample_aspect_ratio };
        let r = if b.num > 0 && b.den > 0 { b } else { a };
        sar = if r.num > 0 && r.den > 0 { (r.num, r.den) } else { (1, 1) };
        stream = s.index();
        tick = f64::from(s.time_base());
        fps = f64::from(s.avg_frame_rate());
        audio = audio_stream;
    }
    let mut times: Vec<(i64, bool, i64)> = Vec::new();
    let mut complete = true;
    let mut packet = ffmpeg::Packet::empty();
    loop {
        match packet.read(&mut input) {
            Ok(()) => {}
            Err(ffmpeg::Error::Eof) => break,
            Err(_) => break, // A truncated file still has the frames read so far.
        }
        if packet.stream() != stream || packet.size() == 0 {
            continue;
        }
        let discard = packet.flags().bits() & ffi::AV_PKT_FLAG_DISCARD != 0;
        match packet.pts() {
            Some(pts) if !discard => times.push((pts, packet.is_key(), packet.duration())),
            Some(_) => {}
            None => complete = false,
        }
    }
    times.sort_by_key(|t| t.0);
    if !complete || times.is_empty() || times.windows(2).any(|w| w[0].0 == w[1].0) {
        return Err("This file does not say when its frames are shown. The prototype cannot open such files yet; the \
                    current CleanFrame can."
            .into());
    }
    let mut gaps: Vec<i64> = times.windows(2).map(|w| w[1].0 - w[0].0).collect();
    gaps.sort();
    let typical = gaps.get(gaps.len() / 2).copied().unwrap_or(1);
    let ending = times[times.len() - 1].2;
    let mut info = Info {
        path: path.to_path_buf(),
        w: 0,
        h: 0,
        sar,
        rotation: 0,
        fps,
        codec: String::new(),
        pix: String::new(),
        color: Color { kr: 0.2126, kb: 0.0722, full: false, bits: 8, sx: 2, sy: 2 },
        audio,
        stream,
        keys: times.iter().enumerate().filter(|(_, t)| t.1).map(|(i, _)| i).collect(),
        pts: times.iter().map(|t| t.0).collect(),
        tick,
        last: if ending > 0 { ending } else { typical }.max(1),
        bytes: std::fs::metadata(path).map(|m| m.len()).unwrap_or(0),
    };
    let mut reader = Reader::new(&info, 4)?;
    let first = reader.next()?.ok_or("This video contains no readable frames.")?;
    info.w = first.video.width() as usize;
    info.h = first.video.height() as usize;
    info.color = first.color;
    info.codec = reader.decoder.codec().map(|c| c.name().to_string()).unwrap_or_default();
    info.pix = format!("{:?}", reader.decoder.format()).to_lowercase();
    if let Some(m) = first.video.side_data(ffmpeg::util::frame::side_data::Type::DisplayMatrix) {
        let angle = unsafe { ffi::av_display_rotation_get(m.data().as_ptr().cast()) };
        if angle.is_finite() {
            info.rotation = (angle.round() as i32).rem_euclid(360);
        }
    }
    Ok(info)
}

/// Decodes frames in order, and jumps only when it has to.
pub struct Reader {
    input: ffmpeg::format::context::Input,
    decoder: ffmpeg::decoder::Video,
    stream: usize,
    pts: Arc<Vec<i64>>,
    keys: Vec<usize>,
    scaler: Option<ffmpeg::software::scaling::Context>,
    /// The frame that comes next, or none after opening and jumping.
    next: Option<usize>,
    ended: bool,
    /// Only decode frames that stand alone.
    pub keys_only: bool,
}

// FFmpeg's contexts may move between threads as long as one at a time uses them.
unsafe impl Send for Reader {}

impl Reader {
    pub fn new(info: &Info, threads: usize) -> Res<Self> {
        let input = open(&info.path)?;
        let stream = input.stream(info.stream).ok_or("The video track is gone.")?;
        let mut context = ffmpeg::codec::context::Context::from_parameters(stream.parameters())
            .map_err(explain("This video cannot be decoded."))?;
        context.set_threading(ffmpeg::threading::Config {
            kind: ffmpeg::threading::Type::Frame,
            count: threads,
        });
        let mut decoder = context.decoder();
        decoder.set_packet_time_base(stream.time_base());
        let decoder = decoder.video().map_err(explain("This video cannot be decoded."))?;
        Ok(Self {
            stream: info.stream,
            pts: Arc::new(info.pts.clone()),
            keys: info.keys.clone(),
            input,
            decoder,
            scaler: None,
            next: Some(0),
            ended: false,
            keys_only: false,
        })
    }

    fn wrap(&mut self, index: usize, video: Video) -> Res<Frame> {
        let (target, bits, sx, sy) = planar(video.format());
        let code = i32::try_from(unsafe { (*video.as_ptr()).colorspace } as i64).unwrap_or(2);
        let (kr, kb) = matrix(code, video.height() as usize);
        let full = unsafe { (*video.as_ptr()).color_range } == ffi::AVColorRange::AVCOL_RANGE_JPEG
            || matches!(video.format(), Pixel::YUVJ420P | Pixel::YUVJ422P | Pixel::YUVJ444P);
        let color = Color { kr, kb, full, bits, sx, sy };
        if target == video.format() {
            return Ok(Frame { index, video, color });
        }
        let (w, h) = (video.width(), video.height());
        let scaler = match &mut self.scaler {
            Some(s) => s,
            none => none.insert(
                ffmpeg::software::scaling::Context::get(video.format(), w, h, target, w, h,
                                                        ffmpeg::software::scaling::Flags::BILINEAR)
                    .map_err(explain("This kind of video cannot be shown."))?,
            ),
        };
        let mut out = Video::empty();
        scaler.run(&video, &mut out).map_err(explain("This frame could not be converted."))?;
        Ok(Frame { index, video: out, color })
    }

    /// The next frame in the order they are shown.
    pub fn next(&mut self) -> Res<Option<Frame>> {
        let mut video = Video::empty();
        loop {
            match self.decoder.receive_frame(&mut video) {
                Ok(()) => {
                    let Some(index) = video.pts().or(video.timestamp()).and_then(|p| self.pts.binary_search(&p).ok())
                    else {
                        continue;
                    };
                    self.next = Some(index + 1);
                    return self.wrap(index, video).map(Some);
                }
                Err(ffmpeg::Error::Eof) => return Ok(None),
                Err(_) if self.ended => return Ok(None),
                Err(_) => {}
            }
            let mut packet = ffmpeg::Packet::empty();
            match packet.read(&mut self.input) {
                Ok(()) if packet.stream() != self.stream || (self.keys_only && !packet.is_key()) => {}
                Ok(()) => _ = self.decoder.send_packet(&packet), // A damaged packet costs its frame, not the video.
                Err(_) => {
                    self.ended = true;
                    _ = self.decoder.send_eof();
                }
            }
        }
    }

    fn jump(&mut self, pts: i64) {
        unsafe {
            ffi::av_seek_frame(self.input.as_mut_ptr(), self.stream as i32, pts, ffi::AVSEEK_FLAG_BACKWARD as i32);
        }
        self.decoder.flush();
        self.ended = false;
        self.next = None;
    }

    /// Prepares to read `target`. Returns the first frame that was decoded, which is at or before it.
    fn start_at(&mut self, target: usize) -> Res<Option<Frame>> {
        // Some files land after the target when frames are reordered, so step further back until they do not.
        let key = self.keys.partition_point(|&k| k <= target).saturating_sub(1);
        for back in [0, 1, 4, usize::MAX] {
            let from = if back == usize::MAX { 0 } else { self.keys.get(key.saturating_sub(back)).copied().unwrap_or(0) };
            self.jump(self.pts[from.min(target)]);
            if let Some(f) = self.next()? {
                if f.index <= target || back == usize::MAX {
                    return Ok(Some(f));
                }
            }
        }
        Ok(None)
    }

    /// Whether frame `i` can be reached by reading on instead of jumping.
    pub fn ahead(&self, i: usize) -> bool {
        self.next.is_some_and(|n| {
            // Past the next key frame, jumping is cheaper unless it is very near.
            n <= i && (i <= n + 8 || !self.keys.iter().any(|&k| k > n && k <= i))
        })
    }

    /// Frame `i`, or the nearest one after it if that is damaged. Every frame on the way goes to `passed`, which can
    /// say no to give up.
    pub fn frame(&mut self, i: usize, mut passed: impl FnMut(&Arc<Frame>) -> bool) -> Res<Option<Arc<Frame>>> {
        let mut first = if self.ahead(i) { None } else { self.start_at(i)? };
        loop {
            let f = match first.take() {
                Some(f) => f,
                None => match self.next()? {
                    Some(f) => f,
                    None => return Err("This frame could not be decoded. The file may be damaged here.".into()),
                },
            };
            let f = Arc::new(f);
            let go = passed(&f);
            if f.index >= i {
                return Ok(Some(f));
            }
            if !go {
                return Ok(None);
            }
        }
    }
}
