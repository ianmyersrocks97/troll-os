//! OS Window Ledge Poller
//!
//! Polls visible top-level application window bounding boxes at ~12 Hz, converts them
//! into overlay-local logical CSS coordinates, and emits `trolly://ledges` whenever
//! ledges move, appear, or disappear so Trolly can perch on title bars and fall
//! naturally if a window is dragged or minimized.

use crate::{AppState, ScreenMetrics};
use serde::{Deserialize, Serialize};
use std::sync::Arc;
use std::time::Duration;
use tauri::{AppHandle, Emitter, WebviewWindow};

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct WindowLedge {
    pub id: u64,
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
    pub title: String,
}

/// Filter and normalize raw physical desktop window rectangles into overlay-relative
/// logical ledges strictly clamped to visible screen coordinates.
pub fn normalize_ledges(
    raw: &[(u64, i32, i32, i32, i32, String)],
    metrics: &ScreenMetrics,
) -> Vec<WindowLedge> {
    let scale = metrics.scale_factor.max(0.5);
    let mut ledges = Vec::new();

    for (id, left, top, right, bottom, title) in raw {
        let w_phys = (right - left) as f64;
        let h_phys = (bottom - top) as f64;
        if w_phys < 120.0 || h_phys < 48.0 {
            continue;
        }

        let x = (*left as f64 / scale) - metrics.x;
        let y = (*top as f64 / scale) - metrics.y;
        let width = w_phys / scale;
        let height = h_phys / scale;

        // Ignore ledges whose title bar is completely outside the visible screen.
        if y < 12.0 || y > metrics.height - 24.0 {
            continue;
        }
        let clipped_left = x.clamp(0.0, metrics.width);
        let clipped_right = (x + width).clamp(0.0, metrics.width);
        let clipped_width = clipped_right - clipped_left;
        if clipped_width < 64.0 {
            continue;
        }

        // Skip maximized full-screen background windows that cover the top edge.
        if clipped_width >= metrics.width - 8.0 && y <= 16.0 {
            continue;
        }

        ledges.push(WindowLedge {
            id: *id,
            x: (clipped_left * 10.0).round() / 10.0,
            y: (y * 10.0).round() / 10.0,
            width: (clipped_width * 10.0).round() / 10.0,
            height: (height * 10.0).round() / 10.0,
            title: title.clone(),
        });
    }

    // Keep ledges ordered top-to-bottom so collision resolution is deterministic.
    ledges.sort_by(|a, b| a.y.total_cmp(&b.y).then_with(|| a.id.cmp(&b.id)));
    ledges.truncate(24);
    ledges
}

pub fn spawn_window_poller(app: AppHandle, window: WebviewWindow, state: Arc<AppState>) {
    let self_hwnd = platform::extract_self_id(&window);

    std::thread::spawn(move || {
        let mut previous: Vec<WindowLedge> = Vec::new();
        loop {
            std::thread::sleep(Duration::from_millis(83)); // ~12 Hz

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

            let raw = platform::poll_visible_windows(self_hwnd);
            let next = normalize_ledges(&raw, &metrics);

            if next != previous {
                if let Ok(mut guard) = state.latest_ledges.lock() {
                    *guard = next.clone();
                }
                let _ = app.emit("trolly://ledges", &next);
                previous = next;
            }
        }
    });
}

#[cfg(windows)]
mod platform {
    use tauri::WebviewWindow;
    use windows::Win32::Foundation::{BOOL, HWND, LPARAM, RECT};
    use windows::Win32::Graphics::Dwm::{DwmGetWindowAttribute, DWMWA_CLOAKED, DWMWA_EXTENDED_FRAME_BOUNDS};
    use windows::Win32::UI::WindowsAndMessaging::{
        EnumWindows, GetWindowLongW, GetWindowRect, GetWindowTextLengthW, GetWindowTextW,
        IsIconic, IsWindowVisible, GWL_EXSTYLE, WS_EX_TOOLWINDOW,
    };

    struct EnumContext {
        self_hwnd: usize,
        results: Vec<(u64, i32, i32, i32, i32, String)>,
    }

    pub fn extract_self_id(window: &WebviewWindow) -> usize {
        window.hwnd().map(|h| h.0 as usize).unwrap_or(0)
    }

    pub fn poll_visible_windows(self_hwnd: usize) -> Vec<(u64, i32, i32, i32, i32, String)> {
        let mut ctx = EnumContext {
            self_hwnd,
            results: Vec::with_capacity(32),
        };
        unsafe {
            let _ = EnumWindows(
                Some(enum_window_proc),
                LPARAM(&mut ctx as *mut EnumContext as isize),
            );
        }
        ctx.results
    }

    unsafe extern "system" fn enum_window_proc(hwnd: HWND, lparam: LPARAM) -> BOOL {
        let ctx = &mut *(lparam.0 as *mut EnumContext);

        if hwnd.0 as usize == ctx.self_hwnd {
            return BOOL(1);
        }
        if !IsWindowVisible(hwnd).as_bool() || IsIconic(hwnd).as_bool() {
            return BOOL(1);
        }

        let ex_style = GetWindowLongW(hwnd, GWL_EXSTYLE) as u32;
        if (ex_style & WS_EX_TOOLWINDOW.0) != 0 {
            return BOOL(1);
        }

        // Skip cloaked UWP / virtual desktop windows.
        let mut cloaked: u32 = 0;
        let _ = DwmGetWindowAttribute(
            hwnd,
            DWMWA_CLOAKED,
            &mut cloaked as *mut u32 as *mut core::ffi::c_void,
            std::mem::size_of::<u32>() as u32,
        );
        if cloaked != 0 {
            return BOOL(1);
        }

        let title_len = GetWindowTextLengthW(hwnd);
        if title_len <= 0 {
            return BOOL(1);
        }
        let mut buf = vec![0u16; (title_len as usize) + 1];
        let copied = GetWindowTextW(hwnd, &mut buf);
        if copied <= 0 {
            return BOOL(1);
        }
        let title = String::from_utf16_lossy(&buf[..copied as usize]);
        if title == "Program Manager" || title == "Trolly" {
            return BOOL(1);
        }

        let mut rect = RECT::default();
        let dwm_ok = DwmGetWindowAttribute(
            hwnd,
            DWMWA_EXTENDED_FRAME_BOUNDS,
            &mut rect as *mut RECT as *mut core::ffi::c_void,
            std::mem::size_of::<RECT>() as u32,
        )
        .is_ok();
        if !dwm_ok && GetWindowRect(hwnd, &mut rect).is_err() {
            return BOOL(1);
        }

        ctx.results.push((
            hwnd.0 as usize as u64,
            rect.left,
            rect.top,
            rect.right,
            rect.bottom,
            title,
        ));
        BOOL(1)
    }
}

#[cfg(not(windows))]
mod platform {
    use tauri::WebviewWindow;

    pub fn extract_self_id(_window: &WebviewWindow) -> usize {
        0
    }

    /// Cross-platform stub for macOS (CGWindowListCopyWindowInfo) and Linux (X11/Wayland).
    pub fn poll_visible_windows(_self_hwnd: usize) -> Vec<(u64, i32, i32, i32, i32, String)> {
        Vec::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalizes_and_filters_window_ledges() {
        let metrics = ScreenMetrics {
            x: 0.0,
            y: 0.0,
            width: 1920.0,
            height: 1040.0,
            scale_factor: 1.5,
        };
        let raw = vec![
            // Valid editor window (physical coords at 1.5x scale)
            (1, 300, 180, 1800, 1200, "Editor".into()),
            // Too small popup
            (2, 100, 100, 180, 130, "Tiny".into()),
            // Offscreen title bar
            (3, 100, -40, 900, 600, "Offscreen".into()),
            // Maximized covering top edge
            (4, 0, 0, 2880, 1560, "Maximized".into()),
        ];

        let ledges = normalize_ledges(&raw, &metrics);
        assert_eq!(ledges.len(), 1);
        assert_eq!(ledges[0].id, 1);
        assert!((ledges[0].x - 200.0).abs() < 0.2);
        assert!((ledges[0].y - 120.0).abs() < 0.2);
        assert!((ledges[0].width - 1000.0).abs() < 0.2);
    }
}
