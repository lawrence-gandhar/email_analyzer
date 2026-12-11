// No console window on Windows.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod engine;
mod keychain;
mod schedule;

use std::path::PathBuf;
use std::sync::Arc;
use std::time::Duration;

use companion_core::api::{Mailbox, Rule};
use companion_core::applog::LogEntry;
use companion_core::thunderbird::Account;
use companion_core::update::{local_url, Method};
use tauri::{AppHandle, Manager, State, Url, WindowEvent};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons};
use tauri_plugin_updater::UpdaterExt;

use engine::{Chosen, Engine, Status};

type App<'a> = State<'a, Arc<Engine>>;

// `async` keeps a command that waits for the network off the window's thread.
#[tauri::command]
fn status(app: App) -> Status {
    app.status()
}

#[tauri::command(async)]
fn sign_in(app: App, server: String, username: String, password: String) -> Result<(), String> {
    app.sign_in(&server, &username, &password)
}

#[tauri::command(async)]
fn mailboxes(app: App) -> Result<Vec<Mailbox>, String> {
    app.mailboxes()
}

#[tauri::command(async)]
fn rules(app: App) -> Result<Vec<Rule>, String> {
    app.rules()
}

#[tauri::command(async)]
fn accounts(app: App) -> Vec<Account> {
    app.accounts()
}

#[tauri::command(async)]
fn choose(app: App, mailbox_id: String, mailbox_name: String, folders: Vec<Chosen>) -> Result<(), String> {
    app.choose(mailbox_id, mailbox_name, folders)
}

#[tauri::command]
fn set_interval(app: App, minutes: u32) -> Result<(), String> {
    app.set_interval(minutes)
}

#[tauri::command]
fn pause(app: App, paused: bool) {
    app.pause(paused)
}

#[tauri::command(async)]
fn sync_now(app: App) {
    app.sync()
}

#[tauri::command(async)]
fn activity(app: App) -> Vec<LogEntry> {
    app.activity()
}

#[tauri::command(async)]
fn edit_rules(app: App) -> Result<(), String> {
    open::that(app.rules_url()).map_err(|_| "The browser could not be opened.".to_string())
}

#[tauri::command(async)]
fn disconnect(app: App) -> Result<(), String> {
    app.disconnect()
}

const NOT_UPDATED: &str = "The update could not be installed. Try again, or download it from the web app.";

#[tauri::command(async)]
fn check_updates(app: App) -> Result<(), String> {
    app.check_updates()
}

#[tauri::command]
async fn install_update(handle: AppHandle, app: App<'_>) -> Result<(), String> {
    let engine = app.inner().clone();
    let Some(offer) = engine.offer() else { return Ok(()) };
    if offer.method == Method::Download {
        return open::that(engine.download_url()).map_err(|_| "The browser could not be opened.".to_string());
    }
    let held = engine.clone();
    tauri::async_runtime::spawn_blocking(move || held.hold()).await.map_err(|_| NOT_UPDATED.to_string())?;
    match install(&handle, &engine).await {
        Ok(()) => handle.restart(),
        Err(problem) => {
            engine.note(LogEntry::new("error", "update_failed"));
            engine.release();
            Err(problem)
        }
    }
}

/// Fetches from the server signed in to; the updater refuses a file whose signature does not verify.
async fn install(handle: &AppHandle, engine: &Arc<Engine>) -> Result<(), String> {
    let failed = |_| NOT_UPDATED.to_string();
    let access = engine.clone();
    let (server, token) = tauri::async_runtime::spawn_blocking(move || access.update_access())
        .await
        .map_err(|_| NOT_UPDATED.to_string())??;
    let endpoint = Url::parse(&format!("{server}/api/companion/v1/version")).map_err(|_| NOT_UPDATED.to_string())?;
    let updater = handle
        .updater_builder()
        .endpoints(vec![endpoint])
        .map_err(failed)?
        .header("Authorization", format!("Bearer {token}"))
        .map_err(failed)?
        .build()
        .map_err(failed)?;
    let mut update = updater.check().await.map_err(failed)?.ok_or(NOT_UPDATED)?;
    update.download_url = local_url(&server, update.download_url.as_str())
        .and_then(|url| Url::parse(&url).ok())
        .ok_or(NOT_UPDATED)?;
    let installer = update.download(|_, _| {}, || {}).await.map_err(failed)?;
    // Logged first: on Windows the installer closes the app.
    engine.note(LogEntry::new("info", "update_installed").with("version", update.version.clone()));
    update.install(installer).map_err(failed)
}

fn main() {
    tauri::Builder::default()
        // First, so a second copy only brings the first one forward.
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .setup(|app| {
            let paths = app.path();
            let appdata = std::env::var_os("APPDATA").map(PathBuf::from);
            let key = app.config().plugins.0.get("updater")
                .and_then(|updater| updater["pubkey"].as_str())
                .is_some_and(|key| !key.is_empty());
            let engine = Arc::new(Engine::new(paths.app_data_dir()?, paths.home_dir()?, appdata, key));
            app.manage(engine.clone());
            std::thread::spawn(move || loop {
                if engine.update_due() {
                    let _ = engine.check_updates(); // logged; asked again tomorrow
                }
                if engine.due() {
                    engine.sync();
                }
                std::thread::sleep(Duration::from_secs(1));
            });
            Ok(())
        })
        .on_window_event(|window, event| {
            let WindowEvent::CloseRequested { api, .. } = event else { return };
            if window.state::<Arc<Engine>>().status().is_idle_setup() {
                return; // nothing is syncing yet, so there is nothing to warn about
            }
            api.prevent_close();
            let handle = window.app_handle().clone();
            window.dialog()
                .message("Syncing will stop until you open the app again.")
                .title("Quit Email Analyzer Companion?")
                .buttons(MessageDialogButtons::OkCancelCustom("Quit".into(), "Keep open".into()))
                .show(move |quit| {
                    if quit {
                        handle.exit(0);
                    }
                });
        })
        .invoke_handler(tauri::generate_handler![
            status, sign_in, mailboxes, rules, accounts, choose, set_interval, pause, sync_now, activity, edit_rules,
            disconnect, check_updates, install_update
        ])
        .run(tauri::generate_context!())
        .expect("the window could not be opened");
}
