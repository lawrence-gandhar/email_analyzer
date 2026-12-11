//! A pretend server: answers each request from a closure and records what it was asked.
#![allow(dead_code)]

use std::io::{BufRead, BufReader, Read, Write};
use std::net::TcpListener;
use std::sync::{Arc, Mutex};

use companion_core::api::TokenStore;
use serde_json::{json, Value};

#[derive(Clone, Debug)]
pub struct Request {
    pub path: String, // "POST /api/companion/v1/login"
    pub auth: String,
    pub body: Value,
}

pub struct Server {
    pub url: String,
    pub requests: Arc<Mutex<Vec<Request>>>,
}

impl Server {
    pub fn start(handler: impl Fn(&Request) -> (u16, Value) + Send + 'static) -> Self {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        let requests = Arc::new(Mutex::new(Vec::new()));
        let seen = requests.clone();
        std::thread::spawn(move || {
            for stream in listener.incoming() {
                let mut stream = stream.unwrap();
                let mut reader = BufReader::new(stream.try_clone().unwrap());
                let (mut first, mut auth, mut length) = (String::new(), String::new(), 0);
                reader.read_line(&mut first).unwrap();
                loop {
                    let mut line = String::new();
                    reader.read_line(&mut line).unwrap();
                    if line.trim().is_empty() {
                        break;
                    }
                    let (name, value) = line.split_once(':').unwrap();
                    match name.to_lowercase().as_str() {
                        "authorization" => auth = value.trim().to_string(),
                        "content-length" => length = value.trim().parse().unwrap(),
                        _ => {}
                    }
                }
                let mut body = vec![0; length];
                reader.read_exact(&mut body).unwrap();
                let request = Request {
                    path: first.split(' ').take(2).collect::<Vec<_>>().join(" "),
                    auth,
                    body: serde_json::from_slice(&body).unwrap_or(Value::Null),
                };
                let (status, reply) = handler(&request);
                seen.lock().unwrap().push(request);
                let reply = if status == 204 { String::new() } else { reply.to_string() };
                write!(stream, "HTTP/1.1 {status} X\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{reply}", reply.len()).unwrap();
            }
        });
        Self { url, requests }
    }

    pub fn paths(&self) -> Vec<String> {
        self.requests.lock().unwrap().iter().map(|r| r.path.replace("/api/companion/v1", "")).collect()
    }
}

pub fn tokens(number: u32) -> Value {
    json!({"access_token": format!("access{number}"), "expires_in": 900, "refresh_token": format!("refresh{number}")})
}

#[derive(Clone, Default)]
pub struct Memory {
    pub token: Arc<Mutex<Option<String>>>,
    pub broken: bool,
}

impl TokenStore for Memory {
    fn load(&self) -> Option<String> {
        self.token.lock().unwrap().clone()
    }

    fn save(&self, token: &str) -> Result<(), String> {
        if self.broken {
            return Err("no keychain".into());
        }
        *self.token.lock().unwrap() = Some(token.to_string());
        Ok(())
    }

    fn clear(&self) {
        *self.token.lock().unwrap() = None;
    }
}
