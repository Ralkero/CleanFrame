//! The AI worker from the window's side: one job at a time, a queue behind it, and honest numbers about both.

use crate::service::{Link, Wake, pairs};
use crossbeam_channel::Receiver;
use serde_json::{Value, json};
use std::collections::{HashMap, VecDeque};
use std::path::PathBuf;
use std::process::Command;
use std::sync::Arc;
use std::time::{Duration, Instant};

#[derive(Clone, Debug, PartialEq)]
pub enum What {
    Reconstruct { ranges: Vec<(usize, usize)>, areas: Option<Vec<String>>, force: bool },
    Export { target: PathBuf },
}

#[derive(Clone, Debug)]
pub struct Job {
    pub what: What,
    pub title: String,
    /// The project as it was when the job was added.
    pub project: PathBuf,
    /// Play this once it is there.
    pub then: Option<(usize, usize)>,
    pub tries: usize,
}

pub struct Running {
    pub job: Job,
    reply: Receiver<Value>,
    started: Instant,
    paused: Duration,
    pub paused_at: Option<Instant>,
    pub stage: String,
    pub fraction: f64,
    /// Time worked and fraction, for the speed of the last while.
    trail: VecDeque<(f64, f64)>,
    left: Option<f64>,
    pub busy: HashMap<String, (usize, usize)>,
    pub finished: usize,
    pub notes: Vec<String>,
    pub cancelling: bool,
}

impl Running {
    /// Seconds of work, without pauses.
    pub fn worked(&self) -> f64 {
        let now = self.paused_at.unwrap_or_else(Instant::now);
        (now.duration_since(self.started).saturating_sub(self.paused)).as_secs_f64()
    }

    pub fn left(&self) -> Option<f64> {
        self.left
    }

    fn progress(&mut self, stage: &str, fraction: f64) {
        self.stage = stage.into();
        self.fraction = fraction;
        let now = self.worked();
        self.trail.push_back((now, fraction));
        while self.trail.len() > 2 && now - self.trail[0].0 > 30.0 {
            self.trail.pop_front();
        }
        let (t0, f0) = self.trail[0];
        if now < 4.0 || fraction < 0.03 || now - t0 < 2.0 || fraction <= f0 {
            return;
        }
        // Loading a model makes the start slow and pauses make single steps slow. The mean of the last half minute and
        // of all of it is steadier than either, and changes are let in slowly.
        let (recent, whole) = ((fraction - f0) / (now - t0), fraction / now);
        let left = (1.0 - fraction) / (0.7 * recent + 0.3 * whole);
        self.left = Some(self.left.map_or(left, |l| l + 0.12 * (left - l)));
    }
}

pub struct Past {
    pub job: Job,
    pub seconds: f64,
    pub outcome: Outcome,
    pub detail: String,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Outcome {
    Done,
    Cancelled,
    Failed,
}

pub enum News {
    /// Results on disk have changed.
    Results,
    Over(usize),
    Ready,
}

pub struct Jobs {
    pub link: Option<Arc<Link>>,
    hello: Option<Receiver<Value>>,
    pub hardware: Option<Value>,
    pub trouble: Option<String>,
    pub current: Option<Running>,
    pub queue: VecDeque<Job>,
    pub past: Vec<Past>,
    began: Instant,
    pub ready_after: Option<f64>,
}

impl Jobs {
    pub fn start(command: Command, log: &std::path::Path, wake: Wake) -> Self {
        let began = Instant::now();
        let (link, trouble) = match Link::start(command, log, wake) {
            Ok(l) => (Some(l), None),
            Err(e) => (None, Some(e)),
        };
        let hello = link.as_ref().map(|l| l.ask("hello", json!({})));
        Self { link, hello, hardware: None, trouble, current: None, queue: VecDeque::new(), past: vec![], began, ready_after: None }
    }

    /// For trying the window without the AI.
    pub fn none() -> Self {
        Self { link: None, hello: None, hardware: None, trouble: Some("Started without the AI engine.".into()), current: None,
               queue: VecDeque::new(), past: vec![], began: Instant::now(), ready_after: None }
    }

    pub fn device(&self) -> Option<String> {
        let h = self.hardware.as_ref()?;
        let gpu = h["devices"].as_array().is_some_and(|d| d.iter().any(|v| v == "cuda"));
        Some(if gpu { h["gpu"].as_str().unwrap_or("Graphics card").to_string() } else { "Processor only (slow)".into() })
    }

    pub fn add(&mut self, job: Job) {
        self.queue.push_back(job);
        self.next();
    }

    fn next(&mut self) {
        if self.current.is_some() {
            return;
        }
        let (Some(job), Some(link)) = (self.queue.pop_front(), &self.link) else { return };
        let project = job.project.to_string_lossy();
        let reply = match &job.what {
            What::Reconstruct { ranges, areas, force } => {
                let mut m = json!({"project": project, "ranges": ranges, "force": force});
                if let Some(a) = areas {
                    m["areas"] = json!(a);
                }
                link.ask("reconstruct", m)
            }
            What::Export { target } => link.ask("export", json!({"project": project, "target": target.to_string_lossy(), "clean": true})),
        };
        self.current = Some(Running {
            job, reply, started: Instant::now(), paused: Duration::ZERO, paused_at: None, stage: "Starting".into(),
            fraction: 0.0, trail: VecDeque::new(), left: None, busy: HashMap::new(), finished: 0, notes: vec![], cancelling: false,
        });
    }

    pub fn pause(&mut self) {
        let (Some(r), Some(link)) = (&mut self.current, &self.link) else { return };
        match r.paused_at.take() {
            Some(at) => {
                r.paused += at.elapsed();
                link.control("resume");
            }
            None => {
                r.paused_at = Some(Instant::now());
                link.control("pause");
            }
        }
    }

    pub fn cancel(&mut self) {
        if let (Some(r), Some(link)) = (&mut self.current, &self.link) {
            r.cancelling = true;
            link.control("cancel");
        }
    }

    pub fn retry(&mut self, n: usize) {
        if let Some(p) = self.past.get(n) {
            let mut job = p.job.clone();
            job.tries += 1;
            self.add(job);
        }
    }

    pub fn poll(&mut self) -> Vec<News> {
        let mut news = vec![];
        if let Some(v) = self.hello.as_ref().and_then(|h| h.try_recv().ok()) {
            if v["event"] == "done" {
                self.ready_after = Some(self.began.elapsed().as_secs_f64());
                self.trouble = v["hardware"]["problem"].as_str().filter(|p| !p.is_empty()).map(Into::into);
                self.hardware = Some(v["hardware"].clone());
            } else {
                self.trouble = Some(format!("{}\n\n{}", v["message"].as_str().unwrap_or(""), v["hint"].as_str().unwrap_or("")));
            }
            self.hello = None;
            news.push(News::Ready);
        }
        let Some(r) = &mut self.current else { return news };
        let mut over = None;
        while let Ok(v) = r.reply.try_recv() {
            match v["event"].as_str().unwrap_or("") {
                "progress" => r.progress(v["stage"].as_str().unwrap_or(""), v["fraction"].as_f64().unwrap_or(0.0)),
                "event" => {
                    if let Some(note) = v["note"].as_str() {
                        r.notes.push(note.into());
                    }
                    let area = v["area"].as_str().unwrap_or("").to_string();
                    let span = |v: &Value| pairs(&json!([v])).first().copied();
                    if v["busy"].is_array() && let Some(s) = span(&v["busy"]) {
                        r.busy.insert(area.clone(), s);
                    }
                    if v["finished"].is_array() && let Some(s) = span(&v["finished"]) {
                        r.busy.remove(&area);
                        r.finished += s.1 - s.0;
                        news.push(News::Results);
                    }
                }
                "done" => {
                    let s = &v["summary"];
                    let mut detail = vec![];
                    if let Some(n) = s["frames_rendered"].as_u64() {
                        detail.push(format!("{n} frames made"));
                    }
                    if let Some(n) = s["frames_reused"].as_u64().filter(|&n| n > 0) {
                        detail.push(format!("{n} reused"));
                    }
                    if let Some(d) = v["device"].as_str().filter(|d| !d.is_empty()) {
                        detail.push(if d == "cuda" { "on the graphics card".into() } else { format!("on the {d}") });
                    }
                    if let Some(x) = s["scale"].as_f64().filter(|&x| x > 0.0 && x < 1.0) {
                        detail.push(format!("at {:.0} % resolution, to fit in memory", x * 100.0));
                    }
                    over = Some((Outcome::Done, detail.join(", ")));
                }
                "cancelled" => over = Some((Outcome::Cancelled, "Finished parts are kept.".into())),
                "failed" => {
                    let text = |k: &str| v[k].as_str().unwrap_or("").to_string();
                    over = Some((Outcome::Failed, format!("{} {}", text("message"), text("hint")).trim().to_string()));
                }
                _ => {}
            }
        }
        if let Some((outcome, detail)) = over && let Some(r) = self.current.take() {
            self.past.push(Past { seconds: r.worked(), job: r.job, outcome, detail });
            news.push(News::Results);
            news.push(News::Over(self.past.len() - 1));
            self.next();
        }
        news
    }
}
