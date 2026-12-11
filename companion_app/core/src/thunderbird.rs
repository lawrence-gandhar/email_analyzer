//! Where Thunderbird keeps mail. Only prefs.js and file names are read here.

use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::Read;
use std::path::{Path, PathBuf};

use serde::Serialize;

use crate::message::Folder;

#[derive(Clone, Debug, Serialize)]
pub struct Account {
    pub name: String,
    pub path: PathBuf,
    pub folders: Vec<MailFolder>,
}

#[derive(Clone, Debug, Serialize)]
pub struct MailFolder {
    pub name: String, // "Inbox/Work"
    pub path: PathBuf,
    pub suggested: Folder,
}

/// Never offered, nor anything under them.
const EXCLUDED: [&str; 6] = ["drafts", "trash", "junk", "spam", "templates", "unsent messages"];

/// Every place a profile can be, on Windows and Linux.
pub fn roots(home: &Path, appdata: Option<&Path>) -> Vec<PathBuf> {
    let mut all: Vec<PathBuf> = appdata.map(|dir| dir.join("Thunderbird")).into_iter().collect();
    all.extend([".thunderbird", "snap/thunderbird/common/.thunderbird",
                ".var/app/org.mozilla.Thunderbird/.thunderbird"].map(|path| home.join(path)));
    all
}

fn children(dir: &Path) -> Vec<PathBuf> {
    let mut all: Vec<PathBuf> = fs::read_dir(dir).into_iter().flatten().flatten().map(|entry| entry.path()).collect();
    all.sort();
    all
}

/// `user_pref("mail.server.<server>.<key>", "<value>");` as {server: {key: value}}.
fn servers(prefs: &str) -> BTreeMap<String, BTreeMap<String, String>> {
    let mut all: BTreeMap<String, BTreeMap<String, String>> = BTreeMap::new();
    for line in prefs.lines() {
        let Some(rest) = line.strip_prefix("user_pref(\"mail.server.") else { continue };
        let Some((name, value)) = rest.split_once("\", \"") else { continue };
        let (Some((server, key)), Some(value)) = (name.split_once('.'), value.strip_suffix("\");")) else { continue };
        let value = value.replace("\\\\", "\\").replace("\\\"", "\"");
        all.entry(server.to_string()).or_default().insert(key.to_string(), value);
    }
    all
}

/// A mail file has its index beside it, or starts as one.
fn is_mail(path: &Path) -> bool {
    let mut index = path.as_os_str().to_owned();
    index.push(".msf");
    let extension = path.extension().and_then(|e| e.to_str()).unwrap_or_default();
    if matches!(extension, "msf" | "dat") {
        return false;
    }
    let mut start = [0; 5];
    Path::new(&index).exists() || File::open(path).is_ok_and(|mut f| f.read_exact(&mut start).is_ok() && &start == b"From ")
}

fn collect(dir: &Path, prefix: &str, sent: bool, found: &mut Vec<MailFolder>) {
    for path in children(dir) {
        let Some(file) = path.file_name().and_then(|n| n.to_str()) else { continue };
        let name = if path.is_dir() { file.strip_suffix(".sbd") } else { Some(file) };
        let Some(name) = name else { continue };
        let lower = name.to_lowercase();
        if EXCLUDED.contains(&lower.as_str()) {
            continue;
        }
        let sent = sent || lower.starts_with("sent");
        if path.is_dir() {
            collect(&path, &format!("{prefix}{name}/"), sent, found);
        } else if is_mail(&path) {
            let suggested = if sent { Folder::Sent } else { Folder::Inbox };
            found.push(MailFolder { name: format!("{prefix}{name}"), path, suggested });
        }
    }
}

/// The accounts, with the folders that may be offered, of every profile under `roots`.
pub fn accounts(roots: &[PathBuf]) -> Vec<Account> {
    let mut all: Vec<Account> = Vec::new();
    let profiles = roots.iter().flat_map(|root| children(root).into_iter().chain(children(&root.join("Profiles"))));
    for profile in profiles {
        let Ok(prefs) = fs::read_to_string(profile.join("prefs.js")) else { continue };
        for server in servers(&prefs).into_values() {
            let relative = server.get("directory-rel").and_then(|d| d.strip_prefix("[ProfD]"));
            let Some(path) = relative.map(|d| profile.join(d)).filter(|p| p.is_dir())
                .or_else(|| server.get("directory").map(PathBuf::from).filter(|p| p.is_dir()))
            else { continue };
            let mut folders = Vec::new();
            collect(&path, "", false, &mut folders);
            folders.sort_by(|a, b| a.name.cmp(&b.name));
            if folders.is_empty() || all.iter().any(|account| account.path == path) {
                continue;
            }
            let name = server.get("name").cloned()
                .unwrap_or_else(|| path.file_name().unwrap_or_default().to_string_lossy().into_owned());
            all.push(Account { name, path, folders });
        }
    }
    all
}
