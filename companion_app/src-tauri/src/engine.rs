//! The app behind the window: the saved settings, the session, and the one sync that may run.

use std::path::PathBuf;
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use companion_core::api::{ApiError, Client, Config, TokenStore};
use companion_core::message::Folder;
use companion_core::state::{self, Selected, State};
use companion_core::thunderbird::{self, Account};
use companion_core::update::{self, Method};
use companion_core::{applog::LogEntry, sync};
use serde::{Deserialize, Serialize};

use crate::keychain::Keychain;
use crate::schedule::Schedule;

const BUSY: &str = "Wait for the sync to finish, then try again.";
const DAY: Duration = Duration::from_secs(24 * 60 * 60);
const VERSION: &str = env!("CARGO_PKG_VERSION");

/// A newer version, and how this copy can get it.
#[derive(Clone, Serialize)]
pub struct Offer {
    pub version: String,
    pub method: Method,
}

#[derive(Deserialize)]
pub struct Chosen {
    pub path: PathBuf,
    pub kind: Folder,
}

#[derive(Serialize)]
pub struct Status {
    screen: &'static str, // signin, setup or home
    server: String,
    mailbox: String,
    interval: u32,
    paused: bool,
    syncing: bool,
    next_in: Option<u64>, // seconds
    last_sync: Option<companion_core::state::LastSync>,
    problem: String,
    remembered: bool, // false: no keychain, so sign-in is lost when the app closes
    folders: Vec<(PathBuf, Folder)>,
    version: &'static str,
    update: Option<Offer>,
}

impl Status {
    pub fn is_idle_setup(&self) -> bool {
        self.screen != "home"
    }
}

struct Inner {
    state: State,
    client: Option<Arc<Client>>,
    schedule: Schedule,
    problem: String,
    remembered: bool,
    update: Option<Offer>,
    checked: Option<SystemTime>, // when a newer version was last asked about
    notes: Vec<LogEntry>,        // logged while a sync worked on its own copy of the state
}

pub struct Engine {
    dir: PathBuf,
    home: PathBuf,
    appdata: Option<PathBuf>,
    key: bool, // built with a public key, so an update can be verified
    inner: Mutex<Inner>,
}

fn client(server: &str) -> Result<Client, ApiError> {
    Client::new(server, Box::new(Keychain::new(server)))
}

impl Engine {
    pub fn new(dir: PathBuf, home: PathBuf, appdata: Option<PathBuf>, key: bool) -> Self {
        let state = state::load(&dir);
        let signed_in = !state.server.is_empty() && Keychain::new(&state.server).load().is_some();
        let client = signed_in.then(|| client(&state.server).ok()).flatten().map(Arc::new);
        let inner = Inner { state, client, schedule: Schedule::default(), problem: String::new(), remembered: true,
                            update: None, checked: None, notes: Vec::new() };
        Self { dir, home, appdata, key, inner: Mutex::new(inner) }
    }

    fn inner(&self) -> MutexGuard<'_, Inner> {
        self.inner.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    fn client(&self) -> Result<Arc<Client>, String> {
        self.inner().client.clone().ok_or_else(|| ApiError::SignedOut.to_string())
    }

    fn save(&self, inner: &Inner) -> Result<(), String> {
        state::save(&self.dir, &inner.state).map_err(|_| "The settings could not be saved.".to_string())
    }

    /// A refused session means the person must sign in again; what they chose is kept.
    fn failed(&self, error: ApiError) -> String {
        if matches!(error, ApiError::SignedOut) {
            self.inner().client = None;
        }
        error.to_string()
    }

    pub fn status(&self) -> Status {
        let inner = self.inner();
        let state = &inner.state;
        let screen = match () {
            _ if inner.client.is_none() => "signin",
            _ if state.mailbox_id.is_empty() || state.folders.is_empty() => "setup",
            _ => "home",
        };
        let seconds = |time: SystemTime| time.duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs());
        let now = SystemTime::now();
        Status {
            screen,
            server: state.server.clone(),
            mailbox: state.mailbox_name.clone(),
            interval: state.interval_minutes,
            paused: inner.schedule.paused,
            syncing: inner.schedule.running,
            next_in: inner.schedule.next(state.interval_minutes, now).map(|at| seconds(at).saturating_sub(seconds(now))),
            last_sync: state.last_sync.clone(),
            problem: inner.problem.clone(),
            remembered: inner.remembered,
            folders: state.folders.iter().map(|f| (f.path.clone(), f.kind)).collect(),
            version: VERSION,
            update: inner.update.clone(),
        }
    }

    pub fn sign_in(&self, server: &str, username: &str, password: &str) -> Result<(), String> {
        let server = server.trim().trim_end_matches('/');
        let client = client(server).map_err(|error| error.to_string())?;
        let device = gethostname::gethostname().to_string_lossy().into_owned();
        let remembered = client.login(username, password, &device).map_err(|error| error.to_string())?;
        let mailboxes = client.mailboxes().map_err(|error| error.to_string())?;
        let own: Vec<&str> = mailboxes.iter().map(|mailbox| mailbox.id.as_str()).collect();
        let mut inner = self.inner();
        if inner.state.server != server {
            // Another server: its mailboxes and rules are not these.
            inner.state = State { interval_minutes: inner.state.interval_minutes, ..State::default() };
            inner.state.server = server.to_string();
            (inner.update, inner.checked) = (None, None);
        }
        inner.state.keep_only(&own);
        inner.client = Some(Arc::new(client));
        inner.remembered = remembered;
        inner.problem.clear();
        inner.schedule.last = None;
        self.save(&inner)
    }

    pub fn mailboxes(&self) -> Result<Vec<companion_core::api::Mailbox>, String> {
        self.client()?.mailboxes().map_err(|error| self.failed(error))
    }

    /// The chosen mailbox's rules and the ignore list.
    pub fn rules(&self) -> Result<Config, String> {
        let mailbox = self.inner().state.mailbox_id.clone();
        self.client()?.config(&mailbox).map_err(|error| self.failed(error))
    }

    pub fn accounts(&self) -> Vec<Account> {
        thunderbird::accounts(&thunderbird::roots(&self.home, self.appdata.as_deref()))
    }

    /// The folders the person ticked. Only ones that were offered can be chosen.
    pub fn choose(&self, mailbox_id: String, mailbox_name: String, folders: Vec<Chosen>) -> Result<(), String> {
        let offered: Vec<PathBuf> = self.accounts().into_iter().flat_map(|a| a.folders).map(|f| f.path).collect();
        if folders.is_empty() {
            return Err("Tick at least one folder.".into());
        }
        if folders.iter().any(|f| !offered.contains(&f.path)) {
            return Err("That folder is no longer there. Choose again.".into());
        }
        let mut inner = self.inner();
        if inner.schedule.running {
            return Err(BUSY.into());
        }
        let state = &mut inner.state;
        let same_mailbox = state.mailbox_id == mailbox_id;
        let mut before = std::mem::take(&mut state.folders);
        for chosen in folders {
            let kept = same_mailbox
                .then(|| before.iter().position(|f| f.path == chosen.path && f.kind == chosen.kind))
                .flatten();
            state.folders.push(match kept {
                Some(at) => before.swap_remove(at),
                None => Selected::new(chosen.path, chosen.kind),
            });
        }
        state.mailbox_id = mailbox_id;
        state.mailbox_name = mailbox_name;
        inner.schedule.last = None; // sync now
        self.save(&inner)
    }

    pub fn set_interval(&self, minutes: u32) -> Result<(), String> {
        let mut inner = self.inner();
        inner.state.interval_minutes = minutes.clamp(1, 1440);
        self.save(&inner)
    }

    pub fn pause(&self, paused: bool) {
        self.inner().schedule.paused = paused;
    }

    pub fn due(&self) -> bool {
        let inner = self.inner();
        let ready = inner.client.is_some() && !inner.state.folders.is_empty() && !inner.schedule.running;
        let now = SystemTime::now();
        ready && inner.schedule.next(inner.state.interval_minutes, now).is_some_and(|at| at <= now)
    }

    /// Runs on a copy of the settings, so the window stays usable meanwhile.
    pub fn sync(&self) {
        let (client, mut working) = {
            let mut inner = self.inner();
            let Some(client) = inner.client.clone() else { return };
            if inner.state.folders.is_empty() || !inner.schedule.begin() {
                return;
            }
            (client, inner.state.clone())
        };
        let result = sync::run(&client, &mut working, &self.dir, SystemTime::now());
        let mut inner = self.inner();
        working.interval_minutes = inner.state.interval_minutes; // may have changed meanwhile
        working.pending.append(&mut inner.notes);
        inner.state = working;
        inner.schedule.finish(SystemTime::now());
        inner.problem = match result {
            Ok(summary) if summary.missing_folders.is_empty() => String::new(),
            Ok(summary) => format!("Could not read: {}. Check Settings.", summary.missing_folders.join(", ")),
            Err(error) => {
                if matches!(error, ApiError::SignedOut) {
                    inner.client = None;
                }
                error.to_string()
            }
        };
        let _ = self.save(&inner);
    }

    /// Adds to the log, also while a sync is running.
    pub fn note(&self, entry: LogEntry) {
        let mut scratch = State::default();
        companion_core::applog::record(&self.dir, &mut scratch, entry);
        let mut inner = self.inner();
        if inner.schedule.running {
            inner.notes.append(&mut scratch.pending);
        } else {
            inner.state.pending.append(&mut scratch.pending);
            let _ = self.save(&inner);
        }
    }

    /// At start, then once a day.
    pub fn update_due(&self) -> bool {
        let inner = self.inner();
        let old = inner.checked.map_or(true, |at| at.elapsed().map_or(true, |since| since >= DAY));
        !inner.state.server.is_empty() && old
    }

    pub fn check_updates(&self) -> Result<(), String> {
        let server = {
            let mut inner = self.inner();
            inner.checked = Some(SystemTime::now());
            inner.state.server.clone()
        };
        let release = client(&server).and_then(|client| client.version()).map_err(|error| {
            self.note(LogEntry::new("warning", "update_check_failed").with("error", error.code()));
            error.to_string()
        })?;
        let offer = release.filter(|release| update::available(VERSION, &release.version)).map(|release| {
            let os = std::env::consts::OS;
            let appimage = std::env::var_os("APPIMAGE").is_some();
            let method = update::method(os, appimage, self.key, release.signed(os));
            Offer { version: release.version, method }
        });
        let found = offer.as_ref().map_or(VERSION, |offer| offer.version.as_str()).to_string();
        self.inner().update = offer;
        self.note(LogEntry::new("info", "update_check").with("version", found));
        Ok(())
    }

    pub fn offer(&self) -> Option<Offer> {
        self.inner().update.clone()
    }

    /// Waits for a running sync, and lets no other start until `release`.
    pub fn hold(&self) {
        while !self.inner().schedule.begin() {
            std::thread::sleep(Duration::from_secs(1));
        }
    }

    pub fn release(&self) {
        let mut inner = self.inner();
        inner.schedule.release();
        let notes = std::mem::take(&mut inner.notes);
        inner.state.pending.extend(notes);
        let _ = self.save(&inner);
    }

    /// The server signed in to, and a token the updater can fetch the installer with.
    pub fn update_access(&self) -> Result<(String, String), String> {
        let server = self.inner().state.server.clone();
        let token = self.client()?.fresh_access().map_err(|error| self.failed(error))?;
        Ok((server, token))
    }

    pub fn download_url(&self) -> String {
        format!("{}/companion-download", self.inner().state.server)
    }

    /// The newest entries of the local log, newest first.
    pub fn activity(&self) -> Vec<LogEntry> {
        let text = std::fs::read_to_string(self.dir.join("companion.log")).unwrap_or_default();
        text.lines().rev().filter_map(|line| serde_json::from_str(line).ok()).take(100).collect()
    }

    pub fn rules_url(&self) -> String {
        let inner = self.inner();
        format!("{}/mailboxes/{}/filters", inner.state.server, inner.state.mailbox_id)
    }

    pub fn disconnect(&self) -> Result<(), String> {
        let client = {
            let mut inner = self.inner();
            if inner.schedule.running {
                return Err(BUSY.into());
            }
            let interval = inner.state.interval_minutes;
            inner.state = State { interval_minutes: interval, server: inner.state.server.clone(), ..State::default() };
            inner.problem.clear();
            self.save(&inner)?;
            inner.client.take()
        };
        if let Some(client) = client {
            client.logout();
        }
        Ok(())
    }
}
