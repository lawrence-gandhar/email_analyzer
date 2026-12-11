//! Whether there is a newer app, and how this copy can get it.

use semver::Version;
use serde::Serialize;

const FILES: &str = "/api/companion/v1/files/";

/// False for anything that is not a later version, or that cannot be read as one.
pub fn available(current: &str, offered: &str) -> bool {
    matches!((Version::parse(current), Version::parse(offered)), (Ok(current), Ok(offered)) if offered > current)
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Method {
    /// The app replaces itself, after checking the signature.
    Install,
    /// The person downloads the new installer from the web app.
    Download,
}

/// `appimage`: running as one. `key`: built with a public key. `signed`: the server has a signed file for `os`.
pub fn method(os: &str, appimage: bool, key: bool, signed: bool) -> Method {
    if key && signed && (os == "windows" || appimage) {
        Method::Install
    } else {
        Method::Download
    }
}

/// The offered file, asked of the server the person signed in to. The server behind a proxy may not know its own
/// address, and nothing else is ever fetched from.
pub fn local_url(server: &str, offered: &str) -> Option<String> {
    let at = offered.find(FILES)?;
    Some(format!("{}{}", server.trim_end_matches('/'), &offered[at..]))
}
