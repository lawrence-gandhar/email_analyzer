use std::fs;
use std::path::PathBuf;
use std::time::{Duration, SystemTime};

use companion_core::mbox::{open, Position};

fn message(subject: &str, status: &str, body: &str) -> String {
    format!("From - Thu Dec 10 09:30:00 2026\nX-Mozilla-Status: {status}\nSubject: {subject}\n\n{body}\n\n")
}

fn file(content: &str) -> (tempfile::TempDir, PathBuf) {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("Inbox");
    fs::write(&path, content).unwrap();
    (dir, path)
}

/// Long enough after the file was written that Thunderbird is not still writing it.
fn later() -> SystemTime {
    SystemTime::now() + Duration::from_secs(120)
}

fn read(path: &PathBuf, from: &Position, now: SystemTime) -> Vec<(String, Position)> {
    open(path, from, now)
        .unwrap()
        .map(|item| item.unwrap())
        .map(|(raw, position)| (String::from_utf8(raw).unwrap(), position))
        .collect()
}

#[test]
fn reads_messages_in_order() {
    let (_dir, path) = file(&[message("one", "0001", "a"), message("two", "0001", "b"), message("three", "0001", "c")].concat());
    let got = read(&path, &Position::default(), later());
    assert_eq!(got.len(), 3);
    assert!(got[0].0.starts_with("X-Mozilla-Status"), "the From line is not part of the message");
    assert!(got[0].0.contains("Subject: one"));
    assert!(got[2].0.contains("Subject: three"));
}

#[test]
fn resumes_after_a_position() {
    let (_dir, path) = file(&[message("one", "0001", "a"), message("two", "0001", "b"), message("three", "0001", "c")].concat());
    let second = read(&path, &Position::default(), later())[1].1.clone();
    let got = read(&path, &second, later());
    assert_eq!(got.len(), 1);
    assert!(got[0].0.contains("Subject: three"));
}

#[test]
fn skips_deleted() {
    let (_dir, path) = file(&[message("gone", "0009", "a"), message("kept", "0001", "b")].concat());
    let got = read(&path, &Position::default(), later());
    assert_eq!(got.len(), 1);
    assert!(got[0].0.contains("Subject: kept"));
}

#[test]
fn from_line_inside_a_body_is_not_a_boundary() {
    let (_dir, path) = file(&message("one", "0001", "Hello\nFrom here on we agree.\nBye"));
    let got = read(&path, &Position::default(), later());
    assert_eq!(got.len(), 1);
    assert!(got[0].0.contains("From here on we agree."));
}

#[test]
fn holds_back_the_last_message_while_the_file_is_fresh() {
    let (_dir, path) = file(&[message("one", "0001", "a"), message("two", "0001", "b")].concat());
    let fresh = read(&path, &Position::default(), SystemTime::now());
    assert_eq!(fresh.len(), 1);
    let rest = read(&path, &fresh[0].1, later());
    assert_eq!(rest.len(), 1);
    assert!(rest[0].0.contains("Subject: two"));
}

#[test]
fn holds_back_a_last_message_cut_off_in_a_line() {
    let (_dir, path) = file(&format!("{}From - x\nSubject: half\n\nunfinished", message("one", "0001", "a")));
    assert_eq!(read(&path, &Position::default(), later()).len(), 1);
}

#[test]
fn rereads_a_compacted_file() {
    let (_dir, path) = file(&[message("one", "0001", "a"), message("two", "0001", "b")].concat());
    let end = read(&path, &Position::default(), later())[1].1.clone();
    fs::write(&path, message("two", "0001", "b")).unwrap();
    assert_eq!(read(&path, &end, later()).len(), 1, "shorter than before");
    fs::write(&path, [message("other", "0001", "zzzz"), message("two", "0001", "b"), message("new", "0001", "c")].concat()).unwrap();
    assert_eq!(read(&path, &end, later()).len(), 3, "different bytes before the position");
}
