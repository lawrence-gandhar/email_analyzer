//! What the app remembers between runs. No password, token or mail is kept here.

use std::collections::BTreeSet;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};

use crate::applog::LogEntry;
use crate::mbox::Position;
use crate::message::Folder;

const FILE: &str = "state.json";

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Selected {
    pub path: PathBuf,
    pub kind: Folder,
    pub position: Position,
    pub seen: BTreeSet<u64>, // short hashes of Message-IDs already accepted
}

impl Selected {
    pub fn new(path: PathBuf, kind: Folder) -> Self {
        Self { path, kind, position: Position::default(), seen: BTreeSet::new() }
    }
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct LastSync {
    pub at: String,
    pub sent: u64,
    pub matched: u64,
    pub failed: u64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct State {
    pub server: String,
    pub mailbox_id: String,
    pub mailbox_name: String,
    pub folders: Vec<Selected>,
    pub interval_minutes: u32,
    pub rules_version: String,
    pub last_sync: Option<LastSync>,
    pub pending: Vec<LogEntry>,
}

impl Default for State {
    fn default() -> Self {
        Self { server: String::new(), mailbox_id: String::new(), mailbox_name: String::new(), folders: Vec::new(),
               interval_minutes: 15, rules_version: String::new(), last_sync: None, pending: Vec::new() }
    }
}

impl State {
    /// After a sign-in: a mailbox that is not this person's takes its folders and history with it.
    pub fn keep_only(&mut self, mailbox_ids: &[&str]) {
        if !mailbox_ids.contains(&self.mailbox_id.as_str()) {
            self.mailbox_id.clear();
            self.mailbox_name.clear();
            self.folders.clear();
            self.rules_version.clear();
            self.last_sync = None;
        }
    }
}

pub fn load(dir: &Path) -> State {
    let Ok(text) = fs::read_to_string(dir.join(FILE)) else { return State::default() };
    match serde_json::from_str::<State>(&text) {
        Ok(mut state) => {
            state.interval_minutes = state.interval_minutes.clamp(1, 1440);
            state
        }
        Err(_) => {
            let _ = fs::rename(dir.join(FILE), dir.join("state.broken.json"));
            State::default()
        }
    }
}

/// Written whole beside the old one, then swapped in, so a crash leaves one of the two.
pub fn save(dir: &Path, state: &State) -> io::Result<()> {
    fs::create_dir_all(dir)?;
    let temporary = dir.join("state.json.tmp");
    fs::write(&temporary, serde_json::to_vec(state)?)?;
    fs::rename(temporary, dir.join(FILE))
}
