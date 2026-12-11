//! The app's log: a rotating file, and the entries waiting to be sent to the server. Counts and codes only.

use std::collections::BTreeMap;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::Path;

use serde::{Deserialize, Serialize};
use serde_json::Value;
use time::format_description::well_known::Rfc3339;
use time::OffsetDateTime;

use crate::state::State;

const FILE: &str = "companion.log";
const MAX_FILE: u64 = 1024 * 1024;
const MAX_PENDING: usize = 500;
const TEXT_KEYS: [&str; 3] = ["error", "version", "platform"];

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct LogEntry {
    pub level: String, // info, warning or error
    pub event: String,
    pub detail: BTreeMap<String, Value>,
    pub at: String,
}

impl LogEntry {
    pub fn new(level: &str, event: &str) -> Self {
        let at = OffsetDateTime::now_utc().format(&Rfc3339).unwrap_or_default();
        Self { level: level.into(), event: event.into(), detail: BTreeMap::new(), at }
    }

    /// Keeps a number, a yes or no, or a short code. Anything else could be words out of an email.
    pub fn with(mut self, key: &str, value: impl Into<Value>) -> Self {
        let value = value.into();
        let code = |text: &str| {
            (1..=100).contains(&text.len()) && text.chars().all(|c| c.is_ascii_alphanumeric() || "_.:-".contains(c))
        };
        let keep = match &value {
            Value::Number(_) | Value::Bool(_) => true,
            Value::String(text) => TEXT_KEYS.contains(&key) && code(text),
            _ => false,
        };
        if keep {
            self.detail.insert(key.into(), value);
        }
        self
    }
}

fn write(dir: &Path, entry: &LogEntry) -> std::io::Result<()> {
    fs::create_dir_all(dir)?;
    let file = dir.join(FILE);
    if fs::metadata(&file).is_ok_and(|found| found.len() > MAX_FILE) {
        let older = |number| dir.join(format!("{FILE}.{number}"));
        let _ = fs::rename(older(1), older(2));
        fs::rename(&file, older(1))?;
    }
    let line = serde_json::to_string(entry)?;
    writeln!(OpenOptions::new().create(true).append(true).open(file)?, "{line}")
}

/// A log that cannot be written never stops a sync.
pub fn record(dir: &Path, state: &mut State, entry: LogEntry) {
    let _ = write(dir, &entry);
    state.pending.push(entry);
    let extra = state.pending.len().saturating_sub(MAX_PENDING);
    state.pending.drain(..extra);
}
