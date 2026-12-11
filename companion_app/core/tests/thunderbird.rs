use std::fs;
use std::path::{Path, PathBuf};

use companion_core::message::Folder;
use companion_core::thunderbird::{accounts, roots};

fn write(path: &Path, content: &str) {
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, content).unwrap();
}

fn profile(root: &Path, prefs: &str) -> PathBuf {
    let profile = root.join("abc.default");
    write(&profile.join("prefs.js"), prefs);
    profile
}

const PREFS: &str = "user_pref(\"mail.server.server1.directory-rel\", \"[ProfD]Mail/mail.x.com\");\n\
user_pref(\"mail.server.server1.name\", \"me@x.com\");\n";

fn names(root: &Path) -> Vec<(String, Folder)> {
    accounts(&[root.to_path_buf()])[0].folders.iter().map(|f| (f.name.clone(), f.suggested)).collect()
}

#[test]
fn finds_accounts_from_prefs() {
    let (root, elsewhere) = (tempfile::tempdir().unwrap(), tempfile::tempdir().unwrap());
    let absolute = format!("user_pref(\"mail.server.server2.directory\", \"{}\");\n", elsewhere.path().display());
    let profile = profile(root.path(), &format!("{PREFS}{absolute}"));
    write(&profile.join("Mail/mail.x.com/Inbox"), "");
    write(&profile.join("Mail/mail.x.com/Inbox.msf"), "");
    write(&elsewhere.path().join("Filed"), "From - x\nSubject: a\n\nb\n");
    let found = accounts(&[root.path().to_path_buf()]);
    assert_eq!(found.len(), 2);
    assert_eq!(found[0].name, "me@x.com");
    assert_eq!(found[0].folders[0].path, profile.join("Mail/mail.x.com/Inbox"));
    assert_eq!(found[1].folders[0].name, "Filed");
}

#[test]
fn lists_subfolders_and_leaves_out_drafts_trash_junk() {
    let root = tempfile::tempdir().unwrap();
    let mail = profile(root.path(), PREFS).join("Mail/mail.x.com");
    for name in ["Inbox", "Inbox.sbd/Work", "Sent", "Drafts", "TRASH", "Junk", "Spam", "Templates",
                 "Unsent Messages", "Trash.sbd/Old"] {
        write(&mail.join(name), "From - x\nSubject: a\n\nb\n");
    }
    for index in ["Inbox.msf", "msgFilterRules.dat", "popstate.dat", "notes.txt"] {
        write(&mail.join(index), "not mail");
    }
    assert_eq!(names(root.path()), [("Inbox".to_string(), Folder::Inbox), ("Inbox/Work".to_string(), Folder::Inbox),
                                    ("Sent".to_string(), Folder::Sent)]);
}

#[test]
fn suggests_sent_for_sent_folders() {
    let root = tempfile::tempdir().unwrap();
    let mail = profile(root.path(), PREFS).join("Mail/mail.x.com");
    for name in ["Sent Items", "Sent.sbd/2026"] {
        write(&mail.join(name), "From - x\nSubject: a\n\nb\n");
    }
    assert!(names(root.path()).iter().all(|(_, suggested)| *suggested == Folder::Sent));
}

#[test]
fn finds_windows_and_snap_profiles() {
    let home = tempfile::tempdir().unwrap();
    let appdata = home.path().join("AppData/Roaming");
    let all = roots(home.path(), Some(&appdata));
    assert!(all.contains(&appdata.join("Thunderbird")));
    assert!(all.contains(&home.path().join(".thunderbird")));
    assert!(all.contains(&home.path().join("snap/thunderbird/common/.thunderbird")));
    assert!(all.contains(&home.path().join(".var/app/org.mozilla.Thunderbird/.thunderbird")));
    // Windows keeps profiles one level down, under Profiles.
    let profile = appdata.join("Thunderbird/Profiles/abc.default");
    write(&profile.join("prefs.js"), PREFS);
    write(&profile.join("Mail/mail.x.com/Inbox"), "");
    write(&profile.join("Mail/mail.x.com/Inbox.msf"), "");
    assert_eq!(accounts(&all).len(), 1);
}
