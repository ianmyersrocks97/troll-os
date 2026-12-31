pub mod coordinator;
pub mod input_monitor;
pub mod tray;
pub mod window_poller;

use serde::{Deserialize, Serialize};
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc, Mutex,
};
use tauri::{Emitter, Manager, PhysicalPosition, PhysicalSize, WebviewWindow};

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ScreenMetrics {
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
    pub scale_factor: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct RuntimeConfig {
    pub calm_mode: bool,
    pub sleeping: bool,
    pub mischief_enabled: bool,
    pub keystroke_cadence_enabled: bool,
    pub mood_preset: String,
}

impl Default for RuntimeConfig {
    fn default() -> Self {
        Self {
            calm_mode: false,
            sleeping: false,
            mischief_enabled: false,
            keystroke_cadence_enabled: true,
            mood_preset: "ocean".to_string(),
        }
    }
}

pub struct AppState {
    pub config: Mutex<RuntimeConfig>,
    pub ignoring_cursor: AtomicBool,
    pub latest_ledges: Mutex<Vec<window_poller::WindowLedge>>,
    pub screen_metrics: Mutex<ScreenMetrics>,
    pub latest_coordinator: Mutex<coordinator::CoordinatorStatus>,
}

impl Default for AppState {
    fn default() -> Self {
        Self {
            config: Mutex::new(RuntimeConfig::default()),
            ignoring_cursor: AtomicBool::new(true),
            latest_ledges: Mutex::new(Vec::new()),
            screen_metrics: Mutex::new(ScreenMetrics {
                x: 0.0,
                y: 0.0,
                width: 1280.0,
                height: 720.0,
                scale_factor: 1.0,
            }),
            latest_coordinator: Mutex::new(coordinator::CoordinatorStatus::default()),
        }
    }
}

/// Toggle selective OS click-through. Empty pixels pass mouse events through;
/// Trolly's active hit area captures hover, click, and drag.
#[tauri::command]
fn set_click_through(
    window: WebviewWindow,
    state: tauri::State<'_, Arc<AppState>>,
    ignore: bool,
) -> Result<(), String> {
    let prev = state.ignoring_cursor.swap(ignore, Ordering::Relaxed);
    if prev != ignore {
        window
            .set_ignore_cursor_events(ignore)
            .map_err(|e| format!("failed to update cursor passthrough: {e}"))?;
    }
    Ok(())
}

#[tauri::command]
fn get_ledges(state: tauri::State<'_, Arc<AppState>>) -> Vec<window_poller::WindowLedge> {
    state
        .latest_ledges
        .lock()
        .map(|g| g.clone())
        .unwrap_or_default()
}

#[tauri::command]
fn get_runtime_config(state: tauri::State<'_, Arc<AppState>>) -> RuntimeConfig {
    state.config.lock().map(|g| g.clone()).unwrap_or_default()
}

#[tauri::command]
fn get_screen_metrics(state: tauri::State<'_, Arc<AppState>>) -> ScreenMetrics {
    state
        .screen_metrics
        .lock()
        .map(|g| g.clone())
        .unwrap_or(ScreenMetrics {
            x: 0.0,
            y: 0.0,
            width: 1280.0,
            height: 720.0,
            scale_factor: 1.0,
        })
}

#[tauri::command]
fn get_coordinator_status(
    state: tauri::State<'_, Arc<AppState>>,
) -> coordinator::CoordinatorStatus {
    state
        .latest_coordinator
        .lock()
        .map(|g| g.clone())
        .unwrap_or_default()
}

#[tauri::command]
fn open_ask_trollie() -> Result<String, String> {
    coordinator::open_ask_trollie()
}

#[tauri::command]
fn trigger_coordinator_stop(
    app: tauri::AppHandle,
    state: tauri::State<'_, Arc<AppState>>,
) -> Result<String, String> {
    let msg = coordinator::trigger_stop("Trolly overlay emergency STOP")?;
    let next = coordinator::poll_coordinator_status();
    if let Ok(mut guard) = state.latest_coordinator.lock() {
        *guard = next.clone();
    }
    let _ = app.emit("trolly://coordinator", &next);
    Ok(msg)
}

/// Harmless, bounded cursor nudge for Mischief Mode. Refuses to move the cursor
/// when Calm Mode is on, Mischief Mode is disabled, or Troll OS STOP is latched.
#[tauri::command]
fn nudge_cursor(state: tauri::State<'_, Arc<AppState>>, dx: i32, dy: i32) -> bool {
    let stopped = state
        .latest_coordinator
        .lock()
        .map(|c| c.stopped)
        .unwrap_or(false);
    if stopped {
        return false;
    }
    let allowed = state
        .config
        .lock()
        .map(|cfg| !cfg.calm_mode && cfg.mischief_enabled && !cfg.sleeping)
        .unwrap_or(false);
    if !allowed {
        return false;
    }
    let clamped_dx = dx.clamp(-24, 24);
    let clamped_dy = dy.clamp(-24, 24);
    input_monitor::nudge_os_cursor(clamped_dx, clamped_dy)
}

/// Fit the transparent overlay cleanly across the primary monitor's visible work area
/// so Trolly is always on screen, above apps, and never trapped behind the taskbar.
fn fit_overlay_to_screen(window: &WebviewWindow, state: &Arc<AppState>) {
    if let Ok(Some(monitor)) = window.primary_monitor() {
        let scale = monitor.scale_factor().max(0.5);
        let work = monitor.work_area();
        let phys_x = work.position.x;
        let phys_y = work.position.y;
        let phys_w = work.size.width.max(320);
        let phys_h = work.size.height.max(240);

        let _ = window.set_position(PhysicalPosition::new(phys_x, phys_y));
        let _ = window.set_size(PhysicalSize::new(phys_w, phys_h));
        let _ = window.set_always_on_top(true);
        let _ = window.set_visible_on_all_workspaces(true);
        let _ = window.show();

        let metrics = ScreenMetrics {
            x: phys_x as f64 / scale,
            y: phys_y as f64 / scale,
            width: phys_w as f64 / scale,
            height: phys_h as f64 / scale,
            scale_factor: scale,
        };
        if let Ok(mut guard) = state.screen_metrics.lock() {
            *guard = metrics.clone();
        }
        let _ = window.emit("trolly://screen", metrics);
    }
}

pub fn run() {
    let shared_state = Arc::new(AppState::default());

    tauri::Builder::default()
        .manage(shared_state.clone())
        .invoke_handler(tauri::generate_handler![
            set_click_through,
            get_ledges,
            get_runtime_config,
            get_screen_metrics,
            get_coordinator_status,
            open_ask_trollie,
            trigger_coordinator_stop,
            nudge_cursor,
        ])
        .setup(move |app| {
            let handle = app.handle().clone();
            let state = shared_state.clone();

            if let Some(window) = app.get_webview_window("overlay") {
                fit_overlay_to_screen(&window, &state);
                let _ = window.set_ignore_cursor_events(true);

                // Keep the overlay pinned to visible screen bounds & topmost without stealing focus.
                let overlay_for_watcher = window.clone();
                let state_for_watcher = state.clone();
                std::thread::spawn(move || loop {
                    std::thread::sleep(std::time::Duration::from_secs(3));
                    let _ = overlay_for_watcher.set_always_on_top(true);
                    if let Ok(Some(mon)) = overlay_for_watcher.primary_monitor() {
                        let scale = mon.scale_factor().max(0.5);
                        let work = mon.work_area();
                        let next_w = work.size.width as f64 / scale;
                        let next_h = work.size.height as f64 / scale;
                        let next_x = work.position.x as f64 / scale;
                        let next_y = work.position.y as f64 / scale;
                        let changed = state_for_watcher
                            .screen_metrics
                            .lock()
                            .map(|m| {
                                (m.width - next_w).abs() > 1.0
                                    || (m.height - next_h).abs() > 1.0
                                    || (m.x - next_x).abs() > 1.0
                                    || (m.y - next_y).abs() > 1.0
                                    || (m.scale_factor - scale).abs() > 0.01
                            })
                            .unwrap_or(false);
                        if changed {
                            fit_overlay_to_screen(&overlay_for_watcher, &state_for_watcher);
                        }
                    }
                });

                window_poller::spawn_window_poller(handle.clone(), window.clone(), state.clone());
                input_monitor::spawn_input_monitor(handle.clone(), state.clone());
                coordinator::spawn_coordinator_poller(handle.clone(), state.clone());
            }

            tray::setup_tray(&handle, state.clone())?;
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running Trolly");
}
