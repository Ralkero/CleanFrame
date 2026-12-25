//! Project files: CleanFrame's own format, written here and read through the service, which knows every old version.
//!
//! What only this frontend has (markers, the loop range) is an extra entry, "studio". CleanFrame 0.3 ignores it when it
//! opens a project, and drops it when it saves one.

use crate::mask::{Area, Document, Rect, Settings};
use crate::service::{Shared, pairs};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::io::{Read, Write};
use std::path::Path;

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Marker {
    pub frame: usize,
    pub name: String,
    #[serde(default)]
    pub note: String,
    #[serde(default)]
    pub color: usize,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Extra {
    #[serde(default)]
    pub markers: Vec<Marker>,
    #[serde(default)]
    pub range: Option<(usize, usize)>,
}

/// Everything in a project file that is not about the masks.
#[derive(Clone, Debug)]
pub struct Header {
    pub id: String,
    pub source: Value,
    pub process: Value,
    pub export: Value,
    pub previews: Vec<(usize, usize)>,
}

impl Header {
    pub fn new(source: Value) -> Self {
        Self {
            id: crate::mask::new_id(),
            source,
            process: json!({"device": "auto", "vram_limit_gb": 0.0, "ram_limit_gb": 0.0}),
            export: json!({"encoder": "", "quality": "high", "keep_subtitles": true}),
            previews: vec![],
        }
    }
}

/// A copy of what a file needs, so that writing it does not hold up the window.
pub struct Copy {
    w: usize,
    h: usize,
    frames: usize,
    current: usize,
    defaults: Settings,
    areas: Vec<Area>,
    header: Header,
    extra: Extra,
}

impl Copy {
    pub fn of(doc: &Document, header: &Header, extra: &Extra) -> Self {
        Self {
            w: doc.w,
            h: doc.h,
            frames: doc.frames,
            current: doc.current,
            defaults: doc.defaults.clone(),
            areas: doc.areas.clone(),
            header: header.clone(),
            extra: extra.clone(),
        }
    }

    pub fn write(&self, path: &Path) -> Result<(), String> {
        let d = &self.defaults;
        let mut process = self.header.process.clone();
        process["backend"] = d.backend.clone().into();
        process["context"] = d.context.into();
        process["window"] = d.window.into();
        let layers: Vec<Value> = self.areas.iter().map(|a| {
            json!({"id": a.id, "kind": "static", "name": a.name, "start": a.start, "stop": a.stop, "enabled": a.enabled,
                   "visible": a.visible, "locked": a.locked, "settings": a.settings, "mask": format!("masks/{}.png", a.id)})
        }).collect();
        let data = json!({
            "format": 2, "id": self.header.id, "app_version": concat!("studio ", env!("CARGO_PKG_VERSION")),
            "source": self.header.source, "width": self.w, "height": self.h, "frames": self.frames,
            "refine": {"expand": d.expand, "feather": d.feather}, "process": process, "export": self.header.export,
            "current": self.current, "previews": self.header.previews, "layers": layers, "studio": self.extra});
        let partial = path.with_extension("part");
        let work = || -> Result<(), Box<dyn std::error::Error>> {
            let mut z = zip::ZipWriter::new(std::io::BufWriter::new(std::fs::File::create(&partial)?));
            let packed = zip::write::SimpleFileOptions::default().compression_method(zip::CompressionMethod::Deflated);
            let stored = zip::write::SimpleFileOptions::default().compression_method(zip::CompressionMethod::Stored);
            z.start_file("project.json", packed)?;
            z.write_all(serde_json::to_string_pretty(&data)?.as_bytes())?;
            for a in &self.areas {
                z.start_file(format!("masks/{}.png", a.id), stored)?;
                let mut image = Vec::new();
                let mut e = png::Encoder::new(&mut image, self.w as u32, self.h as u32);
                e.set_color(png::ColorType::Grayscale);
                e.set_depth(png::BitDepth::Eight);
                e.set_compression(png::Compression::Fast);
                e.write_header()?.write_image_data(&a.paint)?;
                z.write_all(&image)?;
            }
            z.finish()?.flush()?;
            std::fs::rename(&partial, path)?;
            Ok(())
        };
        work().map_err(|e| format!("The project could not be saved.\n\nDetails: {e}"))
    }
}

/// Markers and the loop range, which the service does not know.
pub fn extra(path: &Path) -> Extra {
    let read = || -> Option<Extra> {
        let mut z = zip::ZipArchive::new(std::fs::File::open(path).ok()?).ok()?;
        let mut text = String::new();
        z.by_name("project.json").ok()?.read_to_string(&mut text).ok()?;
        serde_json::from_value(serde_json::from_str::<Value>(&text).ok()?["studio"].take()).ok()
    };
    read().unwrap_or_default()
}

/// What the service read from a file.
pub fn read(reply: &Value) -> Result<(Document, Header), String> {
    let v = &reply["data"];
    let n = |v: &Value| v.as_u64().unwrap_or(0) as usize;
    let (w, h) = (n(&v["width"]), n(&v["height"]));
    let mut doc = Document::new(w, h, n(&v["frames"]));
    let list = v["layers"].as_array().ok_or("no areas")?;
    let shared = Shared::open(reply["masks"].as_str().unwrap_or(""), w * h * list.len())?;
    let flag = |v: &Value| v.as_bool().unwrap_or(true);
    let areas = list.iter().enumerate().map(|(i, a)| Area {
        id: a["id"].as_str().unwrap_or("").into(),
        name: a["name"].as_str().unwrap_or("").into(),
        start: n(&a["start"]),
        stop: n(&a["stop"]),
        enabled: flag(&a["enabled"]),
        visible: flag(&a["visible"]),
        locked: a["locked"].as_bool().unwrap_or(false),
        settings: serde_json::from_value(a["settings"].clone()).ok(),
        paint: shared.bytes()[i * w * h..(i + 1) * w * h].iter().map(|&v| if v > 127 { 255 } else { 0 }).collect(),
        bounds: Rect::default(),
        stamp: 0,
    }).collect();
    let defaults = serde_json::from_value(v["defaults"].clone()).map_err(|e| e.to_string())?;
    doc.replace(areas, n(&v["current"]), defaults);
    let header = Header {
        id: v["id"].as_str().unwrap_or("").into(),
        source: v["source"].clone(),
        process: v["process"].clone(),
        export: v["export"].clone(),
        previews: pairs(&v["previews"]),
    };
    Ok((doc, header))
}
