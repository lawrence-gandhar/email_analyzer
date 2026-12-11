mod common;

use common::{tokens, Memory, Server};
use companion_core::api::{ApiError, Client};
use serde_json::json;

fn client(url: &str, store: &Memory) -> Client {
    Client::new(url, Box::new(store.clone())).unwrap()
}

fn kept(store: &Memory) -> Option<String> {
    store.token.lock().unwrap().clone()
}

#[test]
fn refuses_plain_http_except_this_computer() {
    for url in ["http://mail.example.com", "http://192.168.1.5:8000", "ftp://x", "mail.example.com", "http://localhost.evil.com"] {
        assert!(matches!(Client::new(url, Box::new(Memory::default())), Err(ApiError::Insecure)), "{url}");
    }
    for url in ["https://mail.example.com", "http://localhost:8000", "http://127.0.0.1:8000/", "http://[::1]:8000"] {
        assert!(Client::new(url, Box::new(Memory::default())).is_ok(), "{url}");
    }
}

#[test]
fn login_stores_the_refresh_token_and_not_the_password() {
    let server = Server::start(|_| (200, tokens(1)));
    let store = Memory::default();
    assert!(client(&server.url, &store).login("ann", "s3cret", "laptop").unwrap());
    assert_eq!(kept(&store).as_deref(), Some("refresh1"));
    let sent = server.requests.lock().unwrap()[0].body.clone();
    assert_eq!((sent["username"].as_str(), sent["device_name"].as_str()), (Some("ann"), Some("laptop")));
    assert_eq!(sent["app_version"], env!("CARGO_PKG_VERSION"));
}

#[test]
fn a_wrong_password_is_refused_with_the_servers_words() {
    let server = Server::start(|_| (401, json!({"code": "x", "message": "Incorrect username or password."})));
    let error = client(&server.url, &Memory::default()).login("ann", "no", "laptop").unwrap_err();
    assert!(matches!(error, ApiError::Refused { status: 401, ref message } if message == "Incorrect username or password."));
}

#[test]
fn renews_once_on_401_and_saves_the_new_token() {
    let server = Server::start(|request| match (request.path.ends_with("/refresh"), request.auth.as_str()) {
        (true, _) => (200, tokens(if request.body["refresh_token"] == "old" { 1 } else { 2 })),
        (false, "Bearer access2") => (200, json!([{"id": "m", "name": "Mine", "address": "a@x.com"}])),
        _ => (401, json!({"message": "Sign in again."})),
    });
    let store = Memory::default();
    *store.token.lock().unwrap() = Some("old".into());
    let found = client(&server.url, &store).mailboxes().unwrap();
    assert_eq!(found[0].name, "Mine");
    assert_eq!(server.paths(), ["POST /refresh", "GET /mailboxes", "POST /refresh", "GET /mailboxes"]);
    assert_eq!(kept(&store).as_deref(), Some("refresh2"));
}

#[test]
fn a_refused_renewal_is_signed_out_and_forgets_the_token() {
    let server = Server::start(|_| (401, json!({"message": "Sign in again."})));
    let store = Memory::default();
    *store.token.lock().unwrap() = Some("used".into());
    assert!(matches!(client(&server.url, &store).mailboxes(), Err(ApiError::SignedOut)));
    assert_eq!(kept(&store), None);
}

#[test]
fn a_network_or_server_failure_keeps_the_token() {
    let store = Memory::default();
    *store.token.lock().unwrap() = Some("good".into());
    assert!(matches!(client("http://127.0.0.1:1", &store).mailboxes(), Err(ApiError::Network)));
    let server = Server::start(|_| (500, json!({"message": "Broken."})));
    assert!(matches!(client(&server.url, &store).mailboxes(), Err(ApiError::Refused { status: 500, .. })));
    assert_eq!(kept(&store).as_deref(), Some("good"));
}

#[test]
fn a_failing_keychain_is_reported_and_the_session_stays_in_memory() {
    let server = Server::start(|request| match request.path.ends_with("/login") {
        true => (200, tokens(1)),
        false => (200, json!([])),
    });
    let client = client(&server.url, &Memory { broken: true, ..Memory::default() });
    assert!(!client.login("ann", "s3cret", "laptop").unwrap());
    assert!(client.mailboxes().unwrap().is_empty());
}

#[test]
fn logout_tells_the_server_and_forgets_the_token() {
    let server = Server::start(|request| match request.path.ends_with("/login") {
        true => (200, tokens(1)),
        false => (204, json!(null)),
    });
    let store = Memory::default();
    let client = client(&server.url, &store);
    client.login("ann", "s3cret", "laptop").unwrap();
    client.logout();
    assert_eq!(server.paths(), ["POST /login", "POST /logout"]);
    assert_eq!(kept(&store), None);
}

#[test]
fn the_config_carries_the_ignore_list_and_an_older_server_without_one_still_works() {
    let server = Server::start(|request| {
        let mut config = json!({"rules": [], "rules_version": "1", "accepting": true, "history_days": 365, "batch_limit": 10});
        if request.path.contains("/new/") {
            config["ignored"] = json!([{"kind": "domain", "value": "shop.com"}]);
        }
        match request.path.ends_with("/login") {
            true => (200, tokens(1)),
            false => (200, config),
        }
    });
    let client = client(&server.url, &Memory::default());
    client.login("ann", "s3cret", "laptop").unwrap();
    let ignored = client.config("new").unwrap().ignored;
    assert_eq!((ignored[0].kind.as_str(), ignored[0].value.as_str()), ("domain", "shop.com"));
    assert!(client.config("old").unwrap().ignored.is_empty());
}
