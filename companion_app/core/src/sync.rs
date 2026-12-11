//! One sync: ask for the rules, send what is new in batches, say it is done, send the waiting log entries.
//! A folder's position moves only when the server has accepted what came before it.

use std::path::Path;
use std::time::{Instant, SystemTime};

use serde::Serialize;
use sha2::{Digest, Sha256};
use time::format_description::well_known::Rfc3339;
use time::OffsetDateTime;

use crate::api::{ApiError, Client, SyncDone};
use crate::applog::{record, LogEntry};
use crate::mbox::{self, Position};
use crate::message::{self, Folder, Message, BATCH_LIMIT};
use crate::state::{save, LastSync, State};

/// Mail held in memory before it is sent, in bytes of the file.
const MAX_HELD: usize = 8 * 1024 * 1024;
const LOGS_PER_UPLOAD: usize = 100;

#[derive(Debug, Default, Serialize)]
pub struct Summary {
    pub sent: u64,
    pub matched: u64,
    pub failed: u64,
    pub missing_folders: Vec<String>,
}

fn short(message_id: &str) -> u64 {
    let digest = Sha256::digest(message_id.as_bytes());
    u64::from_be_bytes(digest[..8].try_into().expect("a digest has 32 bytes"))
}

fn too_old(message: &Message, since: OffsetDateTime) -> bool {
    let date = message.date.as_deref().and_then(|date| OffsetDateTime::parse(date, &Rfc3339).ok());
    date.is_some_and(|date| date < since)
}

struct Run<'a> {
    client: &'a Client,
    state: &'a mut State,
    dir: &'a Path,
    summary: Summary,
}

impl Run<'_> {
    fn save(&self) {
        let _ = save(self.dir, self.state); // an unsaved position only means sending again, which the server ignores
    }

    fn accepted(&mut self, folder: usize, batch: &[Message], received: crate::api::Received) {
        self.summary.sent += received.accepted;
        self.summary.matched += received.matched;
        self.state.folders[folder].seen.extend(batch.iter().map(|m| short(&m.message_id)));
        self.save();
    }

    /// A message the server will never take is counted and passed over, so it cannot hold up the rest.
    fn send(&mut self, folder: usize, batch: &[Message]) -> Result<(), ApiError> {
        match self.client.send(&self.state.mailbox_id, batch) {
            Ok(received) => self.accepted(folder, batch, received),
            Err(ApiError::Refused { status: 400 | 413, .. }) if batch.len() > 1 => {
                for message in batch {
                    self.send(folder, std::slice::from_ref(message))?;
                }
            }
            Err(ApiError::Refused { status: status @ (400 | 413), .. }) => {
                self.summary.failed += 1;
                record(self.dir, self.state, LogEntry::new("error", "message_refused").with("status", status));
                self.accepted(folder, batch, Default::default());
            }
            Err(error) => return Err(error),
        }
        Ok(())
    }

    fn flush(&mut self, folder: usize, held: &mut Vec<Message>, position: &Position) -> Result<(), ApiError> {
        for batch in message::batches(std::mem::take(held)) {
            self.send(folder, &batch)?;
        }
        self.state.folders[folder].position = position.clone();
        self.save();
        Ok(())
    }

    fn folder(&mut self, index: usize, since: OffsetDateTime, now: SystemTime) -> Result<(), ApiError> {
        let selected = &self.state.folders[index];
        let (path, kind, mut position) = (selected.path.clone(), selected.kind, selected.position.clone());
        let name = path.file_name().unwrap_or_default().to_string_lossy().into_owned();
        let reader = match mbox::open(&path, &position, now) {
            Ok(reader) => reader,
            Err(_) => return {
                self.unread(name);
                Ok(())
            },
        };
        let (mut held, mut bytes) = (Vec::new(), 0);
        for item in reader {
            let Ok((raw, after)) = item else {
                self.unread(name);
                break;
            };
            position = after;
            let Some(message) = message::parse(&raw, kind) else {
                self.summary.failed += 1;
                continue;
            };
            let id = short(&message.message_id);
            if too_old(&message, since) || self.state.folders[index].seen.contains(&id) {
                continue;
            }
            bytes += raw.len();
            held.push(message);
            if held.len() >= BATCH_LIMIT || bytes >= MAX_HELD {
                self.flush(index, &mut held, &position)?;
                bytes = 0;
            }
        }
        self.flush(index, &mut held, &position)
    }

    fn unread(&mut self, name: String) {
        self.summary.missing_folders.push(name);
        record(self.dir, self.state, LogEntry::new("warning", "folder_unreadable"));
    }

    fn all(&mut self, now: SystemTime) -> Result<(), ApiError> {
        let started = Instant::now();
        let config = self.client.config(&self.state.mailbox_id)?;
        if !config.accepting {
            return Ok(()); // no rules: nothing is read and no position moves
        }
        if config.rules_version != self.state.rules_version {
            for folder in &mut self.state.folders {
                folder.position = Position::default();
                folder.seen.clear();
            }
            self.state.rules_version = config.rules_version;
            self.save();
        }
        let since = OffsetDateTime::from(now) - time::Duration::days(config.history_days);
        // Inbox first: the server keeps a reply's text only when it already has the email it answers.
        let mut order: Vec<usize> = (0..self.state.folders.len()).collect();
        order.sort_by_key(|&index| self.state.folders[index].kind == Folder::Sent);
        for index in order {
            self.folder(index, since, now)?;
        }
        self.client.finish(&self.state.mailbox_id, &SyncDone {
            sent: self.summary.sent, matched: self.summary.matched, failed: self.summary.failed,
            duration_ms: started.elapsed().as_millis() as u64 })
    }

    /// Entries stay until the server has them.
    fn upload_log(&mut self) {
        while !self.state.pending.is_empty() {
            let count = self.state.pending.len().min(LOGS_PER_UPLOAD);
            if self.client.logs(&self.state.pending[..count]).is_err() {
                break;
            }
            self.state.pending.drain(..count);
        }
    }
}

pub fn run(client: &Client, state: &mut State, dir: &Path, now: SystemTime) -> Result<Summary, ApiError> {
    let mut run = Run { client, state, dir, summary: Summary::default() };
    let result = run.all(now);
    let (sent, matched, failed) = (run.summary.sent, run.summary.matched, run.summary.failed);
    let entry = match &result {
        Ok(()) => LogEntry::new("info", "sync"),
        Err(error) => LogEntry::new("error", "sync_failed").with("error", error.code()),
    };
    record(run.dir, run.state, entry.with("sent", sent).with("matched", matched).with("failed", failed));
    if result.is_ok() {
        let at = OffsetDateTime::from(now).format(&Rfc3339).unwrap_or_default();
        run.state.last_sync = Some(LastSync { at, sent, matched, failed });
        run.upload_log();
    }
    run.save();
    result.map(|()| run.summary)
}
