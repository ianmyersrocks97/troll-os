//! Global Cursor & Privacy-Safe Keystroke Cadence Monitor
//!
//! 1. Polls global cursor position at ~60 Hz so the frontend can track cursor eyes,
//!    detect fast approaches/petting, AND toggle click-through off the instant the
//!    pointer enters Trolly's bounding area (even while OS click-through is enabled).
//! 2. Privacy-safe typing rhythm monitor: detects timing-only key press edges without
//!    ever recording, storing, or transmitting which key was pressed.

use crate::{AppState, ScreenMetrics};
use serde::{Deserialize, Serialize};
use std::sync::Arc;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Emitter};

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CursorSample {
    pub x: f64,
    pub y: f64,
    pub vx: f64,
    pub vy: f64,
    pub button_down: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct KeystrokePulse {
    pub intensity: f64,
}

pub fn spawn_input_monitor(app: AppHandle, state: Arc<AppState>) {
    std::thread::spawn(move || {
        let mut last_pos: Option<(f64, f64)> = None;
        let mut last_tick = Instant::now();
        let mut last_key_pulse = Instant::now() - Duration::from_secs(1);
        let mut key_tracker = platform::KeyCadenceTracker::new();

        loop {
            std::thread::sleep(Duration::from_millis(16)); // ~60 Hz
            let now = Instant::now();
            let dt = (now - last_tick).as_secs_f64().clamp(0.004, 0.1);
            last_tick = now;

            let metrics = state
                .screen_metrics
                .lock()
                .map(|m| m.clone())
                .unwrap_or(ScreenMetrics {
                    x: 0.0,
                    y: 0.0,
                    width: 1280.0,
                    height: 720.0,
                    scale_factor: 1.0,
                });

            if let Some((px, py, left_down)) = platform::poll_cursor() {
                let scale = metrics.scale_factor.max(0.5);
                let lx = (px as f64 / scale) - metrics.x;
                let ly = (py as f64 / scale) - metrics.y;
                let (vx, vy) = match last_pos {
                    Some((ox, oy)) => ((lx - ox) / dt, (ly - oy) / dt),
                    None => (0.0, 0.0),
                };
                last_pos = Some((lx, ly));

                let _ = app.emit(
                    "trolly://cursor",
                    CursorSample {
                        x: lx,
                        y: ly,
                        vx,
                        vy,
                        button_down: left_down,
                    },
                );
            }

            let cadence_enabled = state
                .config
                .lock()
                .map(|c| c.keystroke_cadence_enabled && !c.sleeping)
                .unwrap_or(false);

            if cadence_enabled {
                let pressed_count = key_tracker.poll_new_press_count();
                if pressed_count > 0 && now.duration_since(last_key_pulse) >= Duration::from_millis(45)
                {
                    last_key_pulse = now;
                    let intensity = (0.45 + (pressed_count as f64 - 1.0) * 0.25).min(1.0);
                    let _ = app.emit("trolly://keystroke-pulse", KeystrokePulse { intensity });
                }
            }
        }
    });
}

pub fn nudge_os_cursor(dx: i32, dy: i32) -> bool {
    platform::nudge_cursor(dx, dy)
}

#[cfg(windows)]
mod platform {
    use windows::Win32::Foundation::POINT;
    use windows::Win32::UI::Input::KeyboardAndMouse::{GetAsyncKeyState, VK_LBUTTON};
    use windows::Win32::UI::WindowsAndMessaging::{GetCursorPos, SetCursorPos};

    pub fn poll_cursor() -> Option<(i32, i32, bool)> {
        let mut pt = POINT::default();
        unsafe {
            if GetCursorPos(&mut pt).is_ok() {
                let down = (GetAsyncKeyState(VK_LBUTTON.0 as i32) as u16 & 0x8000) != 0;
                Some((pt.x, pt.y, down))
            } else {
                None
            }
        }
    }

    pub fn nudge_cursor(dx: i32, dy: i32) -> bool {
        let mut pt = POINT::default();
        unsafe {
            if GetCursorPos(&mut pt).is_ok() {
                SetCursorPos(pt.x + dx, pt.y + dy).is_ok()
            } else {
                false
            }
        }
    }

    /// Privacy-safe keystroke cadence tracker: only counts anonymous press transitions
    /// across standard typing key codes and immediately discards which code triggered.
    pub struct KeyCadenceTracker {
        prev_down: [bool; 256],
    }

    impl KeyCadenceTracker {
        pub fn new() -> Self {
            Self {
                prev_down: [false; 256],
            }
        }

        pub fn poll_new_press_count(&mut self) -> u32 {
            // Standard alphanumeric, space, enter, backspace, punctuation ranges (never stored or emitted).
            const RANGES: &[(usize, usize)] = &[
                (0x08, 0x09), // backspace, tab
                (0x0D, 0x0D), // enter
                (0x20, 0x20), // space
                (0x30, 0x39), // digits
                (0x41, 0x5A), // letters
                (0xBA, 0xC0), // punctuation
                (0xDB, 0xDF), // brackets
            ];
            let mut count = 0u32;
            unsafe {
                for &(start, end) in RANGES {
                    for vk in start..=end {
                        let down = (GetAsyncKeyState(vk as i32) as u16 & 0x8000) != 0;
                        if down && !self.prev_down[vk] {
                            count += 1;
                        }
                        self.prev_down[vk] = down;
                    }
                }
            }
            count
        }
    }
}

#[cfg(not(windows))]
mod platform {
    pub fn poll_cursor() -> Option<(i32, i32, bool)> {
        None
    }

    pub fn nudge_cursor(_dx: i32, _dy: i32) -> bool {
        false
    }

    pub struct KeyCadenceTracker;

    impl KeyCadenceTracker {
        pub fn new() -> Self {
            Self
        }

        pub fn poll_new_press_count(&mut self) -> u32 {
            0
        }
    }
}
