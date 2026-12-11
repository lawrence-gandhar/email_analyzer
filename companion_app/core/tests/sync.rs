mod common;

use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::Path;
use std::sync::{Arc, Mutex};
use std::time::{Duration, SystemTime};

use common::{tokens, Memory, Request, Server};
use companion_core::api::{ApiError, Client};
use companion_core::applog::{record, LogEntry};
use companion_core::message::Folder;
use companion_core::state::{load, Selected, State};
use companion_core::sync::{run, Summary};
use serde_json::{json, Value};
use time::format_description::well_known::Rfc2822;
use time::OffsetDateTime;

/// What the pretend server does, changeable while it runs.
#[derive(Default)]
struct Control {
    accepting: bool,
    version: String,
    fail_after: Option<usize>, // batches accepted before the server breaks
    refuses: String,           // a subject the server will not take
    batches: Vec<Vec<Value>>,
}

struct Rig {
    dir: tempfile::TempDir,
    control: Arc<Mutex<Control>>,
    server: Server,
    client: Client,
    state: State,
}

fn rig() -> Rig {
    let control = Arc::new(Mutex::new(Control { accepting: true, version: "1".into(), ..Control::default() }));
    let seen = control.clone();
    let server = Server::start(move |request: &Request| {
        let mut control = seen.lock().unwrap();
        if request.path.ends_with("/refresh") {
            return (200, tokens(1));
        }
        if request.path.ends_with("/config") {
            return (200, json!({"rules": [], "rules_version": control.version, "accepting": control.accepting,
                                "history_days": 365, "batch_limit": 10}));
        }
        if request.path.ends_with("/messages") {
            let messages = request.body["messages"].as_array().unwrap().clone();
            if control.fail_after.is_some_and(|limit| control.batches.len() >= limit) {
                return (500, json!({"message": "Broken."}));
            }
            if messages.iter().any(|m| m["subject"] == control.refuses.as_str()) {
                return (400, json!({"message": "Invalid."}));
            }
            let count = messages.len();
            control.batches.push(messages);
            return (200, json!({"accepted": count, "matched": 1, "duplicates": 0}));
        }
        (204, Value::Null)
    });
    let store = Memory::default();
    *store.token.lock().unwrap() = Some("saved".into());
    let client = Client::new(&server.url, Box::new(store)).unwrap();
    let state = State { server: server.url.clone(), mailbox_id: "m1".into(), ..State::default() };
    Rig { dir: tempfile::tempdir().unwrap(), control, server, client, state }
}

fn mail(subject: &str, age_days: i64) -> String {
    let date = (OffsetDateTime::now_utc() - time::Duration::days(age_days)).format(&Rfc2822).unwrap();
    format!("From - x\nMessage-ID: <{subject}@x>\nSubject: {subject}\nDate: {date}\n\nbody\n\n")
}

impl Rig {
    fn folder(&mut self, name: &str, kind: Folder, subjects: &[&str]) {
        let path = self.dir.path().join(name);
        self.state.folders.push(Selected::new(path, kind));
        fs::write(self.dir.path().join(name), "").unwrap();
        self.add(name, subjects);
    }

    fn add(&self, name: &str, subjects: &[&str]) {
        let mut file = OpenOptions::new().append(true).open(self.dir.path().join(name)).unwrap();
        for subject in subjects {
            file.write_all(mail(subject, 1).as_bytes()).unwrap();
        }
    }

    fn run(&mut self) -> Result<Summary, ApiError> {
        let data = self.dir.path().join("data");
        run(&self.client, &mut self.state, &data, SystemTime::now() + Duration::from_secs(120))
    }

    fn data(&self) -> std::path::PathBuf {
        self.dir.path().join("data")
    }

    fn sent(&self) -> Vec<Vec<String>> {
        let control = self.control.lock().unwrap();
        control.batches.iter().map(|b| b.iter().map(|m| m["subject"].as_str().unwrap().to_string()).collect()).collect()
    }

    fn all_sent(&self) -> Vec<String> {
        self.sent().concat()
    }
}

fn numbered(prefix: &str, count: usize) -> Vec<String> {
    (0..count).map(|n| format!("{prefix}{n}")).collect()
}

fn refs(all: &[String]) -> Vec<&str> {
    all.iter().map(String::as_str).collect()
}

#[test]
fn sends_inbox_before_sent_in_tens() {
    let mut rig = rig();
    rig.folder("Sent", Folder::Sent, &["s1", "s2"]);
    rig.folder("Inbox", Folder::Inbox, &refs(&numbered("i", 12)));
    let summary = rig.run().unwrap();
    assert_eq!(rig.sent().iter().map(Vec::len).collect::<Vec<_>>(), [10, 2, 2]);
    assert_eq!(rig.all_sent()[11..], ["i11", "s1", "s2"]);
    assert_eq!((summary.sent, summary.failed), (14, 0));
    assert_eq!(rig.control.lock().unwrap().batches[2][0]["folder"], "sent");
}

#[test]
fn no_rules_sends_nothing_and_keeps_positions() {
    let mut rig = rig();
    rig.folder("Inbox", Folder::Inbox, &["a"]);
    rig.control.lock().unwrap().accepting = false;
    rig.run().unwrap();
    assert!(rig.all_sent().is_empty());
    rig.control.lock().unwrap().accepting = true;
    rig.run().unwrap();
    assert_eq!(rig.all_sent(), ["a"]);
}

#[test]
fn a_second_run_sends_only_new_mail_even_after_a_restart() {
    let mut rig = rig();
    rig.folder("Inbox", Folder::Inbox, &["a"]);
    rig.run().unwrap();
    rig.state = load(&rig.data());
    rig.add("Inbox", &["b"]);
    rig.run().unwrap();
    assert_eq!(rig.sent(), [vec!["a"], vec!["b"]]);
}

#[test]
fn resumes_after_the_last_accepted_batch() {
    let mut rig = rig();
    rig.folder("Inbox", Folder::Inbox, &refs(&numbered("i", 25)));
    rig.control.lock().unwrap().fail_after = Some(1);
    assert!(matches!(rig.run(), Err(ApiError::Refused { status: 500, .. })));
    rig.state = load(&rig.data());
    rig.control.lock().unwrap().fail_after = None;
    rig.run().unwrap();
    assert_eq!(rig.all_sent(), numbered("i", 25));
}

#[test]
fn a_changed_rules_version_sends_the_year_again() {
    let mut rig = rig();
    rig.folder("Inbox", Folder::Inbox, &["a"]);
    rig.run().unwrap();
    rig.control.lock().unwrap().version = "2".into();
    rig.run().unwrap();
    assert_eq!(rig.sent(), [vec!["a"], vec!["a"]]);
}

#[test]
fn older_than_a_year_is_not_sent() {
    let mut rig = rig();
    rig.folder("Inbox", Folder::Inbox, &[]);
    fs::write(rig.dir.path().join("Inbox"), [mail("old", 400), mail("new", 300)].concat()).unwrap();
    rig.run().unwrap();
    assert_eq!(rig.all_sent(), ["new"]);
}

#[test]
fn a_compacted_folder_does_not_resend() {
    let mut rig = rig();
    rig.folder("Inbox", Folder::Inbox, &["gone", "stays"]);
    rig.run().unwrap();
    fs::write(rig.dir.path().join("Inbox"), mail("stays", 1)).unwrap();
    rig.add("Inbox", &["new"]);
    rig.run().unwrap();
    assert_eq!(rig.sent(), [vec!["gone", "stays"], vec!["new"]]);
}

#[test]
fn a_missing_folder_does_not_stop_the_others() {
    let mut rig = rig();
    rig.folder("Old", Folder::Inbox, &["x"]);
    rig.folder("Inbox", Folder::Inbox, &["a"]);
    fs::remove_file(rig.dir.path().join("Old")).unwrap();
    let summary = rig.run().unwrap();
    assert_eq!(rig.all_sent(), ["a"]);
    assert_eq!(summary.missing_folders, ["Old"]);
}

#[test]
fn a_refused_message_does_not_block_the_rest() {
    let mut rig = rig();
    rig.folder("Inbox", Folder::Inbox, &["a", "bad", "c"]);
    rig.control.lock().unwrap().refuses = "bad".into();
    let summary = rig.run().unwrap();
    assert_eq!(rig.all_sent(), ["a", "c"]);
    assert_eq!((summary.sent, summary.failed), (2, 1));
    assert_eq!(rig.run().unwrap().failed, 0);
}

#[test]
fn finish_and_waiting_logs_are_sent() {
    let mut rig = rig();
    rig.folder("Inbox", Folder::Inbox, &["a"]);
    for _ in 0..150 {
        record(&rig.data(), &mut rig.state, LogEntry::new("error", "sync_failed"));
    }
    rig.run().unwrap();
    let paths = rig.server.paths();
    assert!(paths.contains(&"POST /mailboxes/m1/sync/finish".to_string()));
    let logs: Vec<usize> = rig.server.requests.lock().unwrap().iter().filter(|r| r.path.ends_with("/logs"))
        .map(|r| r.body["entries"].as_array().unwrap().len()).collect();
    assert_eq!(logs, [100, 51]); // 150 waiting and this sync's own
    assert!(rig.state.pending.is_empty());
    assert_eq!(rig.state.last_sync.as_ref().unwrap().sent, 1);
}

#[test]
fn a_failure_is_logged_and_kept_for_later() {
    let mut rig = rig();
    rig.folder("Inbox", Folder::Inbox, &["a"]);
    rig.control.lock().unwrap().fail_after = Some(0);
    assert!(rig.run().is_err());
    let waiting = &load(&rig.data()).pending;
    assert_eq!((waiting.len(), waiting[0].detail["error"].as_str()), (1, Some("refused")));
    assert!(Path::new(&rig.data()).join("companion.log").exists());
}
