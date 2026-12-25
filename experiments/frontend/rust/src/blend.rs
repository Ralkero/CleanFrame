//! Putting reconstructed pixels back into a frame, for the screen.
//!
//! The same arithmetic as `YuvCodec.crop_rgb` and `YuvCodec.blend` in `cleanframe.media.color`, which the exporter
//! uses. `tests/blend.rs` compares the two sample by sample.

use crate::media::{Color, Frame};

/// Where one crop of one area is blended in, and how strongly.
pub struct Region {
    pub x: usize,
    pub y: usize,
    pub w: usize,
    pub h: usize,
    pub alpha: Vec<f32>,
    pub used: Vec<bool>,
}

/// New samples for a rectangle of one plane, in the frame's own bit depth.
pub struct Patch {
    pub plane: usize,
    pub x: usize,
    pub y: usize,
    pub w: usize,
    pub h: usize,
    pub data: Vec<u8>,
}

/// For each target sample: two source samples and the share of the second.
fn linear(from: usize, to: usize) -> Vec<(usize, usize, f32)> {
    let scale = from as f64 / to as f64;
    (0..to)
        .map(|d| {
            let f = (d as f64 + 0.5) * scale - 0.5;
            let s = f.floor();
            let share = (f - s) as f32;
            if s < 0.0 {
                (0, 0, 0.0)
            } else if s as usize >= from - 1 {
                (from - 1, from - 1, 0.0)
            } else {
                (s as usize, s as usize + 1, share)
            }
        })
        .collect()
}

/// For each target sample: the source samples it covers, with their shares.
fn area(from: usize, to: usize) -> Vec<Vec<(usize, f32)>> {
    let scale = from as f64 / to as f64;
    (0..to)
        .map(|d| {
            let (a, b) = (d as f64 * scale, ((d + 1) as f64 * scale).min(from as f64));
            (a as usize..(b.ceil() as usize).min(from))
                .map(|s| (s, ((b.min(s as f64 + 1.0) - a.max(s as f64)) / (b - a)) as f32))
                .filter(|p| p.1 > 1e-6)
                .collect()
        })
        .collect()
}

fn shrink(v: &[f32], w: usize, h: usize, cw: usize, ch: usize) -> Vec<f32> {
    if (w, h) == (cw, ch) {
        return v.to_vec();
    }
    let (xs, ys) = (area(w, cw), area(h, ch));
    let mut out = vec![0f32; cw * ch];
    for (cy, rows) in ys.iter().enumerate() {
        for (cx, columns) in xs.iter().enumerate() {
            let mut sum = 0f32;
            for &(y, a) in rows {
                for &(x, b) in columns {
                    sum += v[y * w + x] * a * b;
                }
            }
            out[cy * cw + cx] = sum;
        }
    }
    out
}

pub fn blend(frame: &Frame, region: &Region, pixels: &[u8]) -> Vec<Patch> {
    let color: Color = frame.color;
    let &Region { x, y, w, h, .. } = region;
    let [y0, ys, c0, cs] = color.scales();
    let (cw, ch) = (w.div_ceil(color.sx), h.div_ceil(color.sy));
    let (cx, cy) = (x / color.sx, y / color.sy);
    let plane = |p: usize, px: usize, py: usize, pw: usize, ph: usize| -> Vec<f32> {
        let mut out = Vec::with_capacity(pw * ph);
        for r in 0..ph {
            out.extend((0..pw).map(|c| frame.sample(p, px + c, py + r) as f32));
        }
        out
    };
    let (luma, u, v) = (plane(0, x, y, w, h), plane(1, cx, cy, cw, ch), plane(2, cx, cy, cw, ch));
    let (xs, rows) = (linear(cw, w), linear(ch, h));
    let kg = 1.0 - color.kr - color.kb;
    let (mut new_y, mut new_u, mut new_v) = (vec![0f32; w * h], vec![0f32; w * h], vec![0f32; w * h]);
    let mut k = 0;
    for r in 0..h {
        let (a, b, t) = rows[r];
        for c in 0..w {
            let i = r * w + c;
            let rgb = if region.used[i] {
                let p = [pixels[k], pixels[k + 1], pixels[k + 2]].map(|v| v as f32 / 255.0);
                k += 3;
                p
            } else {
                let (l, m, s) = xs[c];
                let up = |v: &[f32]| {
                    let top = v[a * cw + l] * (1.0 - s) + v[a * cw + m] * s;
                    let low = v[b * cw + l] * (1.0 - s) + v[b * cw + m] * s;
                    (top * (1.0 - t) + low * t - c0) / cs
                };
                let (cb, cr) = if (color.sx, color.sy) == (1, 1) {
                    ((u[i] - c0) / cs, (v[i] - c0) / cs)
                } else {
                    (up(&u), up(&v))
                };
                let l = (luma[i] - y0) / ys;
                let red = l + 2.0 * (1.0 - color.kr) * cr;
                let blue = l + 2.0 * (1.0 - color.kb) * cb;
                [red, (l - color.kr * red - color.kb * blue) / kg, blue].map(|v| v.clamp(0.0, 1.0))
            };
            let l = color.kr * rgb[0] + kg * rgb[1] + color.kb * rgb[2];
            new_y[i] = l * ys + y0;
            new_u[i] = (rgb[2] - l) / (2.0 * (1.0 - color.kb)) * cs + c0;
            new_v[i] = (rgb[0] - l) / (2.0 * (1.0 - color.kr)) * cs + c0;
        }
    }
    let small = shrink(&region.alpha, w, h, cw, ch);
    let peak = ((1u32 << color.bits) - 1) as f32;
    let mix = |p: usize, old: &[f32], new: &[f32], alpha: &[f32], x: usize, y: usize, w: usize, h: usize| {
        let mut data = Vec::with_capacity(w * h * if color.wide() { 2 } else { 1 });
        for ((&o, &n), &a) in old.iter().zip(new).zip(alpha) {
            let value = if a > 0.0 { (o * (1.0 - a) + n * a).round_ties_even().clamp(0.0, peak) } else { o } as u16;
            if color.wide() {
                data.extend(value.to_le_bytes());
            } else {
                data.push(value as u8);
            }
        }
        Patch { plane: p, x, y, w, h, data }
    };
    vec![
        mix(0, &luma, &new_y, &region.alpha, x, y, w, h),
        mix(1, &u, &shrink(&new_u, w, h, cw, ch), &small, cx, cy, cw, ch),
        mix(2, &v, &shrink(&new_v, w, h, cw, ch), &small, cx, cy, cw, ch),
    ]
}
