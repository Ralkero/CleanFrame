//! The two Python programs behind the window, and the memory shared with one of them.
//!
//! * The *worker* (`cleanframe.worker`, unchanged) runs the AI.
//! * The *service* (`service/cleanframe_service.py`) looks up finished results and hands over their pixels.

use crate::blend::Region;
use crossbeam_channel::{Receiver, Sender, bounded, unbounded};
use serde_json::{Value, json};
use std::collections::HashMap;
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex};

pub const PROTOCOL: u64 = 1;

/// Anything that ends the wait of the window's event loop.
pub type Wake = Arc<dyn Fn() + Send + Sync>;

type Waiting = Arc<Mutex<HashMap<u64, Sender<Value>>>>;

/// A Python program that answers requests line by line. Every message of a request goes to its own channel.
/// If the program has died, the next request starts it again.
pub struct Link {
    command: Mutex<Command>,
    log: std::path::PathBuf,
    wake: Wake,
    input: Mutex<Option<ChildStdin>>,
    child: Mutex<Child>,
    reader: Mutex<Option<std::thread::JoinHandle<()>>>,
    waiting: Waiting,
    ids: AtomicU64,
    closed: AtomicBool,
    /// How often it had to be started again. Whatever it knew is gone then.
    pub again: AtomicU64,
}

fn failed(message: &str, hint: &str) -> Value {
    json!({"event": "failed", "message": message, "hint": hint})
}

type Started = (Child, Option<ChildStdin>, std::thread::JoinHandle<()>);

fn launch(command: &mut Command, log: &std::path::Path, waiting: &Waiting, wake: &Wake) -> Result<Started, String> {
    // The old text stays readable after a crash.
    _ = std::fs::rename(log, log.with_extension("before.log"));
    let errors = std::fs::File::create(log).map(Stdio::from).unwrap_or(Stdio::null());
    let mut child = command
        .env("PYTHONUTF8", "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(errors)
        .spawn()
        .map_err(|e| format!("{:?} could not be started: {e}", command.get_program()))?;
    let output = child.stdout.take().ok_or("no output")?;
    let (map, wake) = (waiting.clone(), wake.clone());
    let reader = std::thread::spawn(move || {
        for line in BufReader::new(output).lines() {
            let Some(message) = line.ok().and_then(|l| serde_json::from_str::<Value>(&l).ok()) else { continue };
            let id = message["id"].as_u64().unwrap_or(0);
            let over = matches!(message["event"].as_str(), Some("done" | "failed" | "cancelled"));
            let mut map = map.lock().unwrap();
            let to = if over { map.remove(&id) } else { map.get(&id).cloned() };
            drop(map);
            if let Some(to) = to {
                _ = to.send(message);
                wake();
            }
        }
        for (_, to) in map.lock().unwrap().drain() {
            _ = to.send(failed("The processing engine stopped unexpectedly.",
                               "Finished work was kept, so trying again continues where it stopped."));
        }
        wake();
    });
    let input = child.stdin.take();
    Ok((child, input, reader))
}

impl Link {
    pub fn start(mut command: Command, log: &std::path::Path, wake: Wake) -> Result<Arc<Self>, String> {
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x0800_0000); // No console window.
        }
        let waiting = Waiting::default();
        let (child, input, reader) = launch(&mut command, log, &waiting, &wake)?;
        Ok(Arc::new(Self {
            command: Mutex::new(command),
            log: log.into(),
            wake,
            input: Mutex::new(input),
            child: Mutex::new(child),
            reader: Mutex::new(Some(reader)),
            waiting,
            ids: AtomicU64::new(1),
            closed: AtomicBool::new(false),
            again: AtomicU64::new(0),
        }))
    }

    /// Starts the program again if it is gone.
    fn revive(&self) {
        if self.closed.load(Ordering::Relaxed) || self.alive() {
            return;
        }
        // The old reader answers everything that was still open. Only then may there be new requests.
        if let Some(old) = self.reader.lock().unwrap().take() {
            _ = old.join();
        }
        if let Ok((child, input, reader)) = launch(&mut self.command.lock().unwrap(), &self.log, &self.waiting, &self.wake) {
            *self.child.lock().unwrap() = child;
            *self.input.lock().unwrap() = input;
            *self.reader.lock().unwrap() = Some(reader);
            self.again.fetch_add(1, Ordering::Relaxed);
        }
    }

    /// For tests: what a crash looks like from outside.
    pub fn kill(&self) {
        _ = self.child.lock().unwrap().kill();
    }

    fn write(&self, message: &Value) -> bool {
        let mut input = self.input.lock().unwrap();
        input.as_mut().is_some_and(|i| writeln!(i, "{message}").and_then(|()| i.flush()).is_ok())
    }

    pub fn ask(&self, op: &str, mut message: Value) -> Receiver<Value> {
        let id = self.ids.fetch_add(1, Ordering::Relaxed);
        let (to, from) = unbounded();
        message["id"] = id.into();
        message["op"] = op.into();
        self.revive();
        self.waiting.lock().unwrap().insert(id, to.clone());
        if !self.write(&message) {
            self.waiting.lock().unwrap().remove(&id);
            _ = to.send(failed("The processing engine is not running.", "Restart CleanFrame Studio."));
        }
        from
    }

    /// `cancel`, `pause` or `resume`.
    pub fn control(&self, op: &str) {
        self.write(&json!({ "op": op }));
    }

    pub fn alive(&self) -> bool {
        matches!(self.child.lock().unwrap().try_wait(), Ok(None))
    }

    pub fn pid(&self) -> u32 {
        self.child.lock().unwrap().id()
    }

    /// It ends by itself when its input closes. If it does not, end it.
    pub fn close(&self, patience: std::time::Duration) {
        self.closed.store(true, Ordering::Relaxed);
        self.input.lock().unwrap().take();
        let mut child = self.child.lock().unwrap();
        let end = std::time::Instant::now() + patience;
        while std::time::Instant::now() < end {
            if !matches!(child.try_wait(), Ok(None)) {
                return;
            }
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        _ = child.kill();
        _ = child.wait();
    }
}

// -- shared memory

/// Memory made by the service, opened by name for reading.
pub struct Shared {
    at: *const u8,
    #[cfg(windows)]
    handle: windows_sys::Win32::Foundation::HANDLE,
    #[cfg(unix)]
    _map: memmap2::Mmap,
    size: usize,
}

// Only read, and only where the service has said that it finished writing.
unsafe impl Send for Shared {}
unsafe impl Sync for Shared {}

impl Shared {
    #[cfg(windows)]
    pub fn open(name: &str, size: usize) -> Result<Self, String> {
        use windows_sys::Win32::System::Memory::{FILE_MAP_READ, MapViewOfFile, OpenFileMappingW};
        let wide: Vec<u16> = name.encode_utf16().chain([0]).collect();
        unsafe {
            let handle = OpenFileMappingW(FILE_MAP_READ, 0, wide.as_ptr());
            if handle.is_null() {
                return Err(format!("shared memory {name}: {}", std::io::Error::last_os_error()));
            }
            let view = MapViewOfFile(handle, FILE_MAP_READ, 0, 0, size);
            if view.Value.is_null() {
                let e = std::io::Error::last_os_error();
                windows_sys::Win32::Foundation::CloseHandle(handle);
                return Err(format!("shared memory {name}: {e}"));
            }
            Ok(Self { at: view.Value.cast(), handle, size })
        }
    }

    #[cfg(unix)]
    pub fn open(name: &str, size: usize) -> Result<Self, String> {
        let file = std::fs::File::open(format!("/dev/shm/{}", name.trim_start_matches('/'))).map_err(|e| e.to_string())?;
        let map = unsafe { memmap2::Mmap::map(&file) }.map_err(|e| e.to_string())?;
        Ok(Self { at: map.as_ptr(), size: size.min(map.len()), _map: map })
    }

    pub fn bytes(&self) -> &[u8] {
        unsafe { std::slice::from_raw_parts(self.at, self.size) }
    }
}

#[cfg(windows)]
impl Drop for Shared {
    fn drop(&mut self) {
        use windows_sys::Win32::System::Memory::{MEMORY_MAPPED_VIEW_ADDRESS, UnmapViewOfFile};
        unsafe {
            UnmapViewOfFile(MEMORY_MAPPED_VIEW_ADDRESS { Value: self.at as *mut _ });
            windows_sys::Win32::Foundation::CloseHandle(self.handle);
        }
    }
}

// -- finished results

#[derive(Clone, Debug, Default)]
pub struct AreaState {
    pub ready: Vec<(usize, usize)>,
    pub damaged: Vec<(usize, usize)>,
    pub changed: String,
    pub blocked: Vec<String>,
    pub start: usize,
    pub stop: usize,
    pub enabled: bool,
    /// Measured facts about the finished results: size on disk, and how the AI really worked.
    pub bytes: u64,
    pub scale: Option<f64>,
    pub window: Option<u64>,
}

impl AreaState {
    pub fn done(&self) -> usize {
        self.ready.iter().map(|r| r.1 - r.0).sum()
    }

    pub fn has(&self, i: usize) -> bool {
        self.ready.iter().any(|r| r.0 <= i && i < r.1)
    }
}

/// One match of the project with the results on disk.
pub struct Look {
    pub number: u64,
    pub areas: HashMap<String, AreaState>,
    pub regions: Vec<(String, Region)>,
    pub cuts: Vec<usize>,
    pool: Option<Shared>,
    free: Mutex<Vec<usize>>,
    freed: Condvar,
}

pub fn pairs(v: &Value) -> Vec<(usize, usize)> {
    let n = |v: &Value| v.as_u64().unwrap_or(0) as usize;
    v.as_array().map(|a| a.iter().map(|p| (n(&p[0]), n(&p[1]))).collect()).unwrap_or_default()
}

impl Look {
    pub fn read(v: &Value) -> Result<Self, String> {
        let n = |v: &Value| v.as_u64().unwrap_or(0) as usize;
        let empty = vec![];
        let list = v["pieces"].as_array().unwrap_or(&empty);
        let total: usize = list.iter().map(|p| n(&p["w"]) * n(&p["h"]) * 5).sum();
        let mut regions = Vec::new();
        if total > 0 {
            let shapes = Shared::open(v["shapes"].as_str().unwrap_or(""), total)?;
            for p in list {
                let (w, h, at) = (n(&p["w"]), n(&p["h"]), n(&p["at"]));
                let b = shapes.bytes();
                regions.push((p["area"].as_str().unwrap_or("").to_string(), Region {
                    x: n(&p["x"]),
                    y: n(&p["y"]),
                    w,
                    h,
                    alpha: b[at..at + 4 * w * h].chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect(),
                    used: b[at + 4 * w * h..at + 5 * w * h].iter().map(|&v| v > 0).collect(),
                }));
            }
        }
        let slots = n(&v["slots"]);
        let pool = match n(&v["slot"]) {
            0 => None,
            size => Some(Shared::open(v["pool"].as_str().unwrap_or(""), size * slots)?),
        };
        let mut areas = HashMap::new();
        for a in v["areas"].as_array().unwrap_or(&empty) {
            let id = a["id"].as_str().unwrap_or("").to_string();
            let made = &v["made"][&id];
            areas.insert(id, AreaState {
                ready: pairs(&a["ready"]),
                damaged: pairs(&a["damaged"]),
                changed: a["changed"].as_str().unwrap_or("").into(),
                blocked: a["blocked"].as_array().unwrap_or(&empty).iter().filter_map(|b| b.as_str()).map(Into::into).collect(),
                start: n(&a["start"]),
                stop: n(&a["stop"]),
                enabled: a["enabled"].as_bool().unwrap_or(true),
                bytes: made["bytes"].as_u64().unwrap_or(0),
                scale: made["scale"].as_f64(),
                window: made["window"].as_u64(),
            });
        }
        Ok(Self {
            number: v["look"].as_u64().unwrap_or(0),
            areas,
            regions,
            cuts: v["cuts"].as_array().unwrap_or(&empty).iter().map(n).collect(),
            pool,
            free: Mutex::new((0..slots).collect()),
            freed: Condvar::new(),
        })
    }

    /// Whether any visible area has a result for this frame.
    pub fn any(&self, i: usize) -> bool {
        self.regions.iter().any(|(id, _)| self.areas.get(id).is_some_and(|a| a.has(i)))
    }
}

/// A request for the finished pixels of one frame.
pub struct Ticket {
    look: Arc<Look>,
    slot: usize,
    reply: Receiver<Value>,
    answered: bool,
}

impl Ticket {
    /// Blocks until one of the few slots is free, so requests cannot pile up.
    pub fn ask(link: &Link, look: &Arc<Look>, frame: usize) -> Self {
        let mut free = look.free.lock().unwrap();
        while free.is_empty() {
            free = look.freed.wait(free).unwrap();
        }
        let slot = free.pop().unwrap_or(0);
        drop(free);
        Self { reply: link.ask("pixels", json!({"look": look.number, "frame": frame, "slot": slot})), look: look.clone(), slot, answered: false }
    }

    /// Calls `each` with the region and its pixels. Returns the ids of areas that have nothing here.
    pub fn take(mut self, mut each: impl FnMut(&str, &Region, &[u8])) -> Option<Vec<String>> {
        let v = self.reply.recv_timeout(std::time::Duration::from_secs(5)).ok()?;
        self.answered = true;
        if v["event"] != "done" {
            return None;
        }
        let memory = self.look.pool.as_ref()?.bytes();
        for p in v["pieces"].as_array()? {
            let n = |k: usize| p[k].as_u64().unwrap_or(0) as usize;
            let (id, region) = self.look.regions.get(n(0))?;
            each(id, region, &memory[n(1)..n(1) + 3 * n(2)]);
        }
        Some(v["pending"].as_array()?.iter().filter_map(|v| v.as_str()).map(Into::into).collect())
    }
}

impl Drop for Ticket {
    fn drop(&mut self) {
        // The service may still write into the slot of an unanswered request, so it is only given back with the reply.
        if !self.answered {
            _ = self.reply.recv_timeout(std::time::Duration::from_secs(5));
        }
        self.look.free.lock().unwrap().push(self.slot);
        self.look.freed.notify_one();
    }
}

pub fn once<T: Send + 'static>(work: impl FnOnce() -> T + Send + 'static, wake: Wake) -> Receiver<T> {
    let (to, from) = bounded(1);
    std::thread::spawn(move || {
        _ = to.send(work());
        wake();
    });
    from
}
