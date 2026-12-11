//! The server's API and the sign-in session. The password is passed on once and kept nowhere.

use std::sync::Mutex;
use std::time::Duration;

use reqwest::blocking::{Client as Http, Response};
use reqwest::{Method, Url};
use serde::de::DeserializeOwned;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::applog::LogEntry;
use crate::message::Message;

const BASE: &str = "/api/companion/v1";

/// Where the refresh token is kept between runs: the system keychain.
pub trait TokenStore: Send + Sync {
    fn load(&self) -> Option<String>;
    fn save(&self, token: &str) -> Result<(), String>;
    fn clear(&self);
}

#[derive(Debug)]
pub enum ApiError {
    Insecure,
    Network,
    SignedOut,
    Refused { status: u16, message: String },
}

impl ApiError {
    /// A short code for the log.
    pub fn code(&self) -> &'static str {
        match self {
            ApiError::Insecure => "insecure",
            ApiError::Network => "network",
            ApiError::SignedOut => "signed_out",
            ApiError::Refused { .. } => "refused",
        }
    }
}

impl std::fmt::Display for ApiError {
    fn fmt(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
        match self {
            ApiError::Insecure => f.write_str("The server address must start with https://."),
            ApiError::Network => f.write_str("The server could not be reached."),
            ApiError::SignedOut => f.write_str("Sign in again."),
            ApiError::Refused { message, .. } => f.write_str(message),
        }
    }
}

impl std::error::Error for ApiError {}

#[derive(Debug, Deserialize, Serialize)]
pub struct Mailbox {
    pub id: String,
    pub name: String,
    pub address: String,
}

#[derive(Debug, Deserialize, Serialize)]
pub struct Rule {
    pub field: String,
    pub r#match: String,
    pub value: String,
}

/// A sender the server drops: shown here, set in the web app.
#[derive(Debug, Deserialize, Serialize)]
pub struct Ignored {
    pub kind: String,
    pub value: String,
}

#[derive(Debug, Deserialize, Serialize)]
pub struct Config {
    pub rules: Vec<Rule>,
    #[serde(default)] // an older server sends none
    pub ignored: Vec<Ignored>,
    pub rules_version: String,
    pub accepting: bool,
    pub history_days: i64,
    pub batch_limit: usize,
}

/// The released version, as far as the app needs it.
#[derive(Debug, Deserialize)]
pub struct Release {
    pub version: String,
    #[serde(default)]
    platforms: std::collections::BTreeMap<String, Value>,
}

impl Release {
    /// True when the server has a signed update for this system.
    pub fn signed(&self, os: &str) -> bool {
        self.platforms.contains_key(&format!("{os}-x86_64"))
    }
}

#[derive(Debug, Default, Deserialize)]
pub struct Received {
    pub accepted: u64,
    pub matched: u64,
    pub duplicates: u64,
}

#[derive(Debug, Default, Serialize)]
pub struct SyncDone {
    pub sent: u64,
    pub matched: u64,
    pub failed: u64,
    pub duration_ms: u64,
}

#[derive(Deserialize)]
struct Tokens {
    access_token: String,
    refresh_token: String,
}

#[derive(Default)]
struct Session {
    access: Option<String>,
    refresh: Option<String>, // held here too, for a computer without a keychain
}

pub struct Client {
    base: String,
    http: Http,
    store: Box<dyn TokenStore>,
    session: Mutex<Session>, // one renewal at a time: using an old refresh token ends the session
}

fn secure(server: &str) -> bool {
    Url::parse(server).is_ok_and(|url| match url.scheme() {
        "https" => true,
        "http" => matches!(url.host_str(), Some("localhost" | "127.0.0.1" | "[::1]")),
        _ => false,
    })
}

fn network<T>(_: T) -> ApiError {
    ApiError::Network
}

fn refused(response: Response) -> ApiError {
    let status = response.status().as_u16();
    let message = response.json::<Value>().ok().and_then(|body| body["message"].as_str().map(str::to_string));
    ApiError::Refused { status, message: message.unwrap_or_else(|| format!("The server answered {status}.")) }
}

impl Client {
    pub fn new(server: &str, store: Box<dyn TokenStore>) -> Result<Self, ApiError> {
        if !secure(server) {
            return Err(ApiError::Insecure);
        }
        // No redirects: one could carry a token to an address that was not checked.
        let http = Http::builder()
            .redirect(reqwest::redirect::Policy::none())
            .connect_timeout(Duration::from_secs(15))
            .timeout(Duration::from_secs(120))
            .build()
            .map_err(network)?;
        Ok(Self { base: format!("{}{BASE}", server.trim_end_matches('/')), http, store, session: Mutex::default() })
    }

    fn post(&self, path: &str, body: &Value) -> Result<Response, ApiError> {
        self.http.post(format!("{}{path}", self.base)).json(body).send().map_err(network)
    }

    /// Keeps the new tokens; false when the keychain would not take the refresh token.
    fn keep(&self, session: &mut Session, response: Response) -> Result<bool, ApiError> {
        let tokens: Tokens = response.json().map_err(network)?;
        let stored = self.store.save(&tokens.refresh_token).is_ok();
        session.access = Some(tokens.access_token);
        session.refresh = Some(tokens.refresh_token);
        Ok(stored)
    }

    pub fn login(&self, username: &str, password: &str, device_name: &str) -> Result<bool, ApiError> {
        let response = self.post("/login", &json!({
            "username": username, "password": password, "device_name": device_name,
            "platform": std::env::consts::OS, "app_version": env!("CARGO_PKG_VERSION")}))?;
        if !response.status().is_success() {
            return Err(refused(response));
        }
        self.keep(&mut self.session.lock().unwrap(), response)
    }

    /// A new access token, unless another call has renewed it since `stale` was used.
    fn access(&self, stale: Option<&str>) -> Result<String, ApiError> {
        let mut session = self.session.lock().unwrap();
        if let Some(access) = session.access.as_deref().filter(|access| Some(*access) != stale) {
            return Ok(access.to_string());
        }
        let refresh = session.refresh.clone().or_else(|| self.store.load()).ok_or(ApiError::SignedOut)?;
        let response = self.post("/refresh", &json!({"refresh_token": refresh}))?;
        match response.status().as_u16() {
            200 => self.keep(&mut session, response)?,
            401 => {
                *session = Session::default();
                self.store.clear();
                return Err(ApiError::SignedOut);
            }
            _ => return Err(refused(response)),
        };
        session.access.clone().ok_or(ApiError::SignedOut)
    }

    fn call(&self, method: Method, path: &str, body: Option<&Value>) -> Result<Response, ApiError> {
        let mut access = self.access(None)?;
        for attempt in 0..2 {
            let mut request = self.http.request(method.clone(), format!("{}{path}", self.base)).bearer_auth(&access);
            if let Some(body) = body {
                request = request.json(body);
            }
            let response = request.send().map_err(network)?;
            match response.status().as_u16() {
                200..=299 => return Ok(response),
                401 if attempt == 0 => access = self.access(Some(&access))?,
                401 => break,
                _ => return Err(refused(response)),
            }
        }
        Err(ApiError::SignedOut)
    }

    fn read<T: DeserializeOwned>(&self, method: Method, path: &str, body: Option<&Value>) -> Result<T, ApiError> {
        self.call(method, path, body)?.json().map_err(network)
    }

    /// Needs no sign-in, so a signed-out app can still say it is old.
    pub fn version(&self) -> Result<Option<Release>, ApiError> {
        let response = self.http.get(format!("{}/version", self.base)).send().map_err(network)?;
        match response.status().as_u16() {
            200 => response.json().map(Some).map_err(network),
            204 => Ok(None),
            _ => Err(refused(response)),
        }
    }

    /// An access token that works now, for the updater's own requests.
    pub fn fresh_access(&self) -> Result<String, ApiError> {
        self.mailboxes()?; // renews an expired one
        self.access(None)
    }

    /// Ends the session here whether or not the server can be told.
    pub fn logout(&self) {
        let _ = self.call(Method::POST, "/logout", None);
        *self.session.lock().unwrap() = Session::default();
        self.store.clear();
    }

    pub fn mailboxes(&self) -> Result<Vec<Mailbox>, ApiError> {
        self.read(Method::GET, "/mailboxes", None)
    }

    pub fn config(&self, mailbox: &str) -> Result<Config, ApiError> {
        self.read(Method::GET, &format!("/mailboxes/{mailbox}/config"), None)
    }

    pub fn send(&self, mailbox: &str, messages: &[Message]) -> Result<Received, ApiError> {
        self.read(Method::POST, &format!("/mailboxes/{mailbox}/messages"), Some(&json!({"messages": messages})))
    }

    pub fn finish(&self, mailbox: &str, done: &SyncDone) -> Result<(), ApiError> {
        self.call(Method::POST, &format!("/mailboxes/{mailbox}/sync/finish"), Some(&json!(done))).map(drop)
    }

    pub fn logs(&self, entries: &[LogEntry]) -> Result<(), ApiError> {
        self.call(Method::POST, "/logs", Some(&json!({"entries": entries}))).map(drop)
    }
}
