//! The refresh token, in the system keychain: one entry for each server.

use companion_core::api::TokenStore;
use keyring::Entry;

pub struct Keychain(String);

impl Keychain {
    pub fn new(server: &str) -> Self {
        Self(server.trim_end_matches('/').to_string())
    }

    fn entry(&self) -> Result<Entry, keyring::Error> {
        Entry::new("email-analyzer-companion", &self.0)
    }
}

impl TokenStore for Keychain {
    fn load(&self) -> Option<String> {
        self.entry().ok()?.get_password().ok()
    }

    fn save(&self, token: &str) -> Result<(), String> {
        self.entry().and_then(|entry| entry.set_password(token)).map_err(|error| error.to_string())
    }

    fn clear(&self) {
        let _ = self.entry().and_then(|entry| entry.delete_credential());
    }
}
