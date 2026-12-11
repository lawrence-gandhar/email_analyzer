use std::fs;

use companion_core::applog::{record, LogEntry};
use companion_core::message::Folder;
use companion_core::state::{load, save, Selected, State};

#[test]
fn state_round_trips() {
    let dir = tempfile::tempdir().unwrap();
    let state = State { server: "http://localhost:8000".into(), mailbox_id: "m".into(), interval_minutes: 30,
                        folders: vec![Selected::new("/mail/Sent".into(), Folder::Sent)], ..State::default() };
    save(dir.path(), &state).unwrap();
    let back = load(dir.path());
    assert_eq!((back.server.as_str(), back.interval_minutes), ("http://localhost:8000", 30));
    assert_eq!(back.folders[0].kind, Folder::Sent);
}

#[test]
fn a_new_app_syncs_every_15_minutes() {
    assert_eq!(load(tempfile::tempdir().unwrap().path()).interval_minutes, 15);
}

#[test]
fn a_broken_state_file_starts_fresh_and_is_kept_aside() {
    let dir = tempfile::tempdir().unwrap();
    fs::write(dir.path().join("state.json"), "{half").unwrap();
    assert!(load(dir.path()).server.is_empty());
    assert_eq!(fs::read_to_string(dir.path().join("state.broken.json")).unwrap(), "{half");
}

#[test]
fn interval_is_clamped_to_1_and_1440() {
    let dir = tempfile::tempdir().unwrap();
    for (set, got) in [(0, 1), (5000, 1440), (60, 60)] {
        save(dir.path(), &State { interval_minutes: set, ..State::default() }).unwrap();
        assert_eq!(load(dir.path()).interval_minutes, got);
    }
}

fn entry(event: &str) -> LogEntry {
    LogEntry::new("info", event)
}

#[test]
fn log_rotates_and_keeps_three_files() {
    let dir = tempfile::tempdir().unwrap();
    let mut state = State::default();
    fs::write(dir.path().join("companion.log"), vec![b'x'; 1024 * 1024 + 1]).unwrap();
    record(dir.path(), &mut state, entry("one"));
    assert!(dir.path().join("companion.log.1").exists());
    assert!(fs::read_to_string(dir.path().join("companion.log")).unwrap().contains("\"one\""));
    for _ in 0..4 {
        fs::write(dir.path().join("companion.log"), vec![b'x'; 1024 * 1024 + 1]).unwrap();
        record(dir.path(), &mut state, entry("again"));
    }
    assert!(dir.path().join("companion.log.2").exists());
    assert!(!dir.path().join("companion.log.3").exists());
}

#[test]
fn only_the_newest_500_wait_to_be_sent() {
    let dir = tempfile::tempdir().unwrap();
    let mut state = State::default();
    for number in 0..502 {
        record(dir.path(), &mut state, entry("sync").with("number", number));
    }
    assert_eq!(state.pending.len(), 500);
    assert_eq!(state.pending[0].detail["number"], 2);
}

#[test]
fn detail_keeps_numbers_and_codes_only() {
    let kept = entry("sync").with("count", 3).with("ok", true).with("error", "network")
        .with("error", "Subject: the Acme contract").with("subject", "Acme").with("version", "0.1.0");
    let keys: Vec<&str> = kept.detail.keys().map(String::as_str).collect();
    assert_eq!(keys, ["count", "error", "ok", "version"]);
    assert_eq!(kept.detail["error"], "network");
}

#[test]
fn another_persons_choices_are_forgotten() {
    let chosen = State { mailbox_id: "mine".into(), mailbox_name: "Mine".into(), rules_version: "1".into(),
                         folders: vec![Selected::new("/mail/Inbox".into(), Folder::Inbox)], ..State::default() };
    let mut same = chosen.clone();
    same.keep_only(&["other", "mine"]);
    assert_eq!((same.mailbox_id.as_str(), same.folders.len()), ("mine", 1));
    let mut different = chosen;
    different.keep_only(&["theirs"]);
    assert!(different.mailbox_id.is_empty() && different.mailbox_name.is_empty() && different.folders.is_empty());
    assert!(different.rules_version.is_empty() && different.last_sync.is_none());
}
