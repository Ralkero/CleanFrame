//! The Rust code against the production code. Run `tests/reference.py` first; `tools/check.ps1` does both.

use cleanframe_studio::blend::{Region, blend};
use cleanframe_studio::mask::{Rect, refine};
use cleanframe_studio::media::{Reader, probe};
use std::path::PathBuf;

fn folder() -> PathBuf {
    std::env::var("REFERENCE").map(PathBuf::from).unwrap_or_else(|_| "../../../build/p14/reference".into())
}

struct Array {
    shape: Vec<usize>,
    data: Vec<f32>,
}

fn load(name: &str) -> Vec<Array> {
    let b = std::fs::read(folder().join(name)).expect("run tests/reference.py first");
    let word = |at: usize| u32::from_le_bytes(b[at..at + 4].try_into().unwrap()) as usize;
    let (mut at, mut out) = (0, vec![]);
    while at < b.len() {
        let (kind, n) = (b[at], word(at + 1));
        let shape: Vec<usize> = (0..n).map(|k| word(at + 5 + 4 * k)).collect();
        at += 5 + 4 * n;
        let count: usize = shape.iter().product();
        let size = match kind { b'b' => 1, b'h' => 2, _ => 4 };
        let raw = &b[at..at + count * size];
        let data = match kind {
            b'b' => raw.iter().map(|&v| v as f32).collect(),
            b'h' => raw.chunks_exact(2).map(|c| u16::from_le_bytes([c[0], c[1]]) as f32).collect(),
            _ => raw.chunks_exact(4).map(|c| f32::from_le_bytes(c.try_into().unwrap())).collect(),
        };
        at += count * size;
        out.push(Array { shape, data });
    }
    out
}

fn facts() -> serde_json::Value {
    serde_json::from_slice(&std::fs::read(folder().join("files.json")).unwrap()).unwrap()
}

#[test]
fn masks_equal_opencv() {
    let a = load("masks.bin");
    let (h, w) = (a[0].shape[0], a[0].shape[1]);
    let paint: Vec<u8> = a[0].data.iter().map(|&v| v as u8).collect();
    let (mut worst, mut wrong) = (0f32, vec![]);
    for (n, case) in facts()["cases"].as_array().unwrap().iter().enumerate() {
        let (e, f) = (case[0].as_i64().unwrap() as i32, case[1].as_i64().unwrap() as i32);
        let whole = refine(&paint, w, h, Rect { x: 0, y: 0, w, h }, e, f);
        let differ = |mine: &[u8], theirs: &[f32]| mine.iter().zip(theirs).filter(|(m, t)| **m as f32 != **t).count();
        let (core, hole) = (differ(&whole.core, &a[1 + 3 * n].data), differ(&whole.hole, &a[2 + 3 * n].data));
        if core + hole > 0 {
            wrong.push(format!("expand {e} feather {f}: {core} and {hole} pixels differ"));
        }
        for (m, t) in whole.alpha.iter().zip(&a[3 + 3 * n].data) {
            worst = worst.max((m - t).abs());
        }
        // A part worked out on its own, as while painting, has to be the same as that part of the whole.
        let at = Rect { x: 37, y: 91, w: 120, h: 77 };
        let part = refine(&paint, w, h, at, e, f);
        for y in 0..at.h {
            let from = (y + at.y) * w + at.x;
            assert_eq!(part.hole[y * at.w..(y + 1) * at.w], whole.hole[from..from + at.w], "expand {e} feather {f} row {y}");
            assert_eq!(part.alpha[y * at.w..(y + 1) * at.w], whole.alpha[from..from + at.w], "expand {e} feather {f} row {y}");
        }
    }
    assert!(wrong.is_empty(), "{}", wrong.join("\n"));
    println!("largest difference in the blending: {worst}");
    assert!(worst < 1e-3, "blending differs by {worst}");
}

#[test]
fn blending_equals_the_exporter() {
    for name in facts()["blends"].as_array().unwrap() {
        let name = name.as_str().unwrap();
        let a = load(&format!("{name}.bin"));
        let info = probe(&folder().join(format!("{name}.mkv"))).unwrap();
        let frame = Reader::new(&info, 2).unwrap().frame(4, |_| true).unwrap().unwrap();
        for p in 0..3 {
            let (w, h) = frame.plane_size(p);
            assert_eq!(a[p].shape, [h, w], "{name}");
            let same = (0..h).all(|y| (0..w).all(|x| frame.sample(p, x, y) as f32 == a[p].data[y * w + x]));
            assert!(same, "{name}: plane {p} is decoded differently");
        }
        let (h, w) = (a[6].shape[0], a[6].shape[1]);
        let region = Region { x: 20, y: 30, w, h, alpha: a[6].data.clone(), used: a[7].data.iter().map(|&v| v > 0.0).collect() };
        let pixels: Vec<u8> = a[8].data.iter().map(|&v| v as u8).collect();
        let (mut worst, mut differ, mut all) = (0i32, 0, 0);
        for patch in blend(&frame, &region, &pixels) {
            let full = a[3 + patch.plane].shape[1];
            for (k, v) in patch.data.chunks_exact(if frame.color.wide() { 2 } else { 1 }).enumerate() {
                let v = if v.len() == 2 { u16::from_le_bytes([v[0], v[1]]) } else { v[0] as u16 } as i32;
                let (x, y) = (patch.x + k % patch.w, patch.y + k / patch.w);
                let d = (v - a[3 + patch.plane].data[y * full + x] as i32).abs();
                worst = worst.max(d);
                differ += i32::from(d > 0);
                all += 1;
            }
        }
        println!("{name}: {differ} of {all} samples differ, by at most {worst}");
        assert!(worst <= 1 && differ * 200 <= all, "{name}: {differ} of {all} samples differ, by up to {worst}");
    }
}

#[test]
fn frames_and_times_are_exact() {
    for (name, want) in facts()["files"].as_object().unwrap() {
        let info = probe(&folder().join(name)).unwrap();
        let times: Vec<f64> = want["times"].as_array().unwrap().iter().map(|v| v.as_f64().unwrap()).collect();
        assert_eq!(info.len() + 1, times.len(), "{name}");
        for (i, t) in times.iter().enumerate() {
            assert!((info.time(i) - t).abs() < 1e-9, "{name}: frame {i}");
            if i < info.len() {
                assert_eq!(info.at_time(*t), i, "{name}");
                assert_eq!(info.at_time((t + times[i + 1]) / 2.0), i, "{name}");
            }
        }
        assert_eq!(info.rotation as i64, want["rotation"].as_i64().unwrap(), "{name}");
        assert_eq!(info.variable(), want["variable"].as_bool().unwrap(), "{name}");
        let (w, h) = info.display();
        assert_eq!([w.round() as i64, h as i64], [want["display"][0].as_i64().unwrap(), want["display"][1].as_i64().unwrap()]);
        let sum = |f: &cleanframe_studio::media::Frame| -> i64 {
            (0..info.h).map(|y| (0..info.w).map(|x| f.sample(0, x, y) as i64).sum::<i64>()).sum()
        };
        let mut reader = Reader::new(&info, 0).unwrap();
        let mut at = 17usize;
        for _ in 0..60 {
            at = (at * 31 + 11) % info.len();
            let f = reader.frame(at, |_| true).unwrap().unwrap();
            assert_eq!((f.index, sum(&f)), (at, want["sums"][at].as_i64().unwrap()), "{name}: frame {at}");
        }
    }
}
