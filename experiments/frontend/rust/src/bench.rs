//! Measurements inside the window. The other frontends measure the same things in the same way, see tools/bench.
use crate::app::Studio;
use crate::auto::Auto;
use serde_json::{Value, json};

pub struct Bench { what: String }

impl Bench {
    pub fn new(v: &Value) -> Self {
        Self { what: v["measure"].as_str().unwrap_or("").into() }
    }

    pub fn step(&mut self, _s: &mut Studio, _a: &mut Auto) -> Option<Value> {
        Some(json!({"measure": self.what}))
    }
}
