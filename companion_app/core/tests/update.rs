mod common;

use common::{Memory, Server};
use companion_core::api::Client;
use companion_core::update::{available, local_url, method, Method};
use serde_json::{json, Value};

#[test]
fn only_a_newer_version_is_offered() {
    assert!(available("0.1.0", "0.2.0"));
    assert!(available("0.9.0", "0.10.0"));
    for offered in ["0.2.0", "0.1.9", "0.2.0-beta", "latest", ""] {
        assert!(!available("0.2.0", offered), "{offered}");
    }
}

#[test]
fn a_package_that_cannot_replace_itself_is_downloaded() {
    assert_eq!(method("windows", false, true, true), Method::Install);
    assert_eq!(method("linux", true, true, true), Method::Install);
    assert_eq!(method("linux", false, true, true), Method::Download, "a .deb");
    assert_eq!(method("windows", false, false, true), Method::Download, "built without a key");
    assert_eq!(method("linux", true, true, false), Method::Download, "an unsigned release");
}

#[test]
fn an_update_is_fetched_from_the_server_signed_in_to() {
    let file = "/api/companion/v1/files/App%200.2.0.AppImage";
    assert_eq!(local_url("https://mail.example.com", &format!("http://web:8000{file}")).unwrap(),
               format!("https://mail.example.com{file}"));
    assert_eq!(local_url("https://x.com/mail", &format!("http://web{file}")).unwrap(), format!("https://x.com/mail{file}"));
    assert_eq!(local_url("https://x.com", "https://evil.example.com/installer.exe"), None);
}

fn client(url: &str) -> Client {
    Client::new(url, Box::new(Memory::default())).unwrap()
}

#[test]
fn the_version_is_read_from_the_server_without_signing_in() {
    let server = Server::start(|_| (200, json!({"version": "0.2.0", "files": [],
        "platforms": {"linux-x86_64": {"url": "u", "signature": "s"}}})));
    let release = client(&server.url).version().unwrap().unwrap();
    assert_eq!(release.version, "0.2.0");
    assert!(release.signed("linux") && !release.signed("windows"));
    assert_eq!(server.paths(), ["GET /version"]);
    assert_eq!(server.requests.lock().unwrap()[0].auth, "");
}

#[test]
fn no_release_is_no_version() {
    let server = Server::start(|_| (204, Value::Null));
    assert!(client(&server.url).version().unwrap().is_none());
}
