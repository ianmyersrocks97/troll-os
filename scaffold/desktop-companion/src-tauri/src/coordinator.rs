//! Loopback-only Troll OS Coordinator bridge for the Trolly desktop companion.
//!
//! Discovers `ready.json` locally (never storing tokens in code or config),
//! polls Coordinator health + live desk activity over strictly loopback HTTP/1.1,
//! opens Ask Trollie safely, and provides one-click emergency STOP (`/api/stop`).

use crate::AppState;
use serde::{Deserialize, Serialize};
use std::fs;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::sync::Arc;
use std::time::Duration;
use tauri::{AppHandle, Emitter};

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CoordinatorStatus {
    pub connected: bool,
    pub stopped: bool,
    pub active_jobs: u32,
    pub base_url: Option<String>,
    pub launch_url: Option<String>,
    pub summary: String,
}

impl Default for CoordinatorStatus {
    fn default() -> Self {
        Self {
            connected: false,
            stopped: false,
            active_jobs: 0,
            base_url: None,
            launch_url: None,
            summary: "Troll OS: Offline".to_string(),
        }
    }
}

#[derive(Debug, Clone)]
struct ReadyRecord {
    host: String,
    port: u16,
    token: String,
    base_url: String,
    launch_url: String,
}

fn candidate_ready_files() -> Vec<PathBuf> {
    let mut out = Vec::new();
    for env_key in ["TROLL_OS_READY_FILE", "HIVE_COORDINATOR_READY_FILE"] {
        if let Ok(env_path) = std::env::var(env_key) {
            let trimmed = env_path.trim();
            if !trimmed.is_empty() {
                out.push(PathBuf::from(trimmed));
            }
        }
    }
    if let Ok(local_app) = std::env::var("LOCALAPPDATA") {
        let base = PathBuf::from(local_app);
        out.push(base.join("HexGenieOS").join("ready.json"));
        out.push(base.join("TrollOS").join("ready.json"));
    }
    if let Ok(xdg_runtime) = std::env::var("XDG_RUNTIME_DIR") {
        let base = PathBuf::from(xdg_runtime);
        out.push(base.join("hexgenieos").join("ready.json"));
        out.push(base.join("trollos").join("ready.json"));
    }
    if let Ok(home) = std::env::var("HOME") {
        let base = PathBuf::from(home).join(".local").join("share");
        out.push(base.join("HexGenieOS").join("ready.json"));
        out.push(base.join("TrollOS").join("ready.json"));
    }
    out
}

/// Strictly validate that a URL points to loopback only and contains no control/shell chars.
pub fn validate_loopback_http(url: &str) -> Option<(String, u16)> {
    let trimmed = url.trim();
    if trimmed.chars().any(|c| c.is_control() || matches!(c, '"' | '\'' | '&' | '|' | ';' | '`')) {
        return None;
    }
    let rest = trimmed.strip_prefix("http://")?;
    let authority = rest.split('/').next()?;
    let (host, port_str) = match authority.rsplit_once(':') {
        Some((h, p)) => (h, p),
        None => (authority, "80"),
    };
    if host != "127.0.0.1" && host != "localhost" {
        return None;
    }
    let port: u16 = port_str.parse().ok()?;
    Some((host.to_string(), port))
}

fn discover_ready() -> Option<ReadyRecord> {
    let mut best: Option<(bool, std::time::SystemTime, ReadyRecord)> = None;
    for path in candidate_ready_files() {
        let Ok(raw) = fs::read_to_string(&path) else {
            continue;
        };
        let Ok(val) = serde_json::from_str::<serde_json::Value>(&raw) else {
            continue;
        };
        let base_url = val.get("baseUrl").and_then(|v| v.as_str()).unwrap_or("");
        let token = val.get("token").and_then(|v| v.as_str()).unwrap_or("");
        if token.is_empty() {
            continue;
        }
        let Some((host, port)) = validate_loopback_http(base_url) else {
            continue;
        };
        let launch_raw = val
            .get("launchUrl")
            .and_then(|v| v.as_str())
            .unwrap_or(base_url);
        let launch_url = if validate_loopback_http(launch_raw).is_some() {
            launch_raw.to_string()
        } else {
            base_url.to_string()
        };
        let mtime = fs::metadata(&path)
            .and_then(|m| m.modified())
            .unwrap_or(std::time::UNIX_EPOCH);
        let addr: SocketAddr = format!("127.0.0.1:{port}").parse().ok()?;
        let live = TcpStream::connect_timeout(&addr, Duration::from_millis(120)).is_ok();
        let rec = ReadyRecord {
            host,
            port,
            token: token.to_string(),
            base_url: base_url.trim_end_matches('/').to_string(),
            launch_url,
        };
        let replace = match &best {
            None => true,
            Some((b_live, b_time, _)) => (live, mtime) > (*b_live, *b_time),
        };
        if replace {
            best = Some((live, mtime, rec));
        }
    }
    best.map(|(_, _, rec)| rec)
}

fn loopback_http_json_raw(
    rec: &ReadyRecord,
    method: &str,
    path: &str,
    body: Option<&str>,
    include_auth: bool,
) -> Result<(u16, String, serde_json::Value), String> {
    let addr: SocketAddr = format!("127.0.0.1:{}", rec.port)
        .parse()
        .map_err(|e| format!("invalid loopback addr: {e}"))?;
    let mut stream = TcpStream::connect_timeout(&addr, Duration::from_millis(350))
        .map_err(|e| format!("connect failed: {e}"))?;
    let _ = stream.set_read_timeout(Some(Duration::from_millis(1500)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(1000)));

    let auth_header = if include_auth {
        format!("Authorization: Bearer {}\r\n", rec.token)
    } else {
        String::new()
    };
    let payload = body.unwrap_or("");
    let req = if body.is_some() {
        format!(
            "{method} {path} HTTP/1.1\r\nHost: {}:{}\r\n{auth_header}Content-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
            rec.host,
            rec.port,
            payload.len(),
            payload
        )
    } else {
        format!(
            "{method} {path} HTTP/1.1\r\nHost: {}:{}\r\n{auth_header}Accept: application/json\r\nConnection: close\r\n\r\n",
            rec.host, rec.port
        )
    };
    stream
        .write_all(req.as_bytes())
        .map_err(|e| format!("write failed: {e}"))?;

    let mut buf = Vec::new();
    let _ = stream.read_to_end(&mut buf);
    let text = String::from_utf8_lossy(&buf);
    let (head, resp_body) = text
        .split_once("\r\n\r\n")
        .ok_or_else(|| "malformed HTTP response".to_string())?;
    let status: u16 = head
        .lines()
        .next()
        .and_then(|l| l.split_whitespace().nth(1))
        .and_then(|s| s.parse().ok())
        .unwrap_or(0);
    let cache_control = head
        .lines()
        .skip(1)
        .find_map(|line| {
            let (k, v) = line.split_once(':')?;
            if k.trim().eq_ignore_ascii_case("cache-control") {
                Some(v.trim().to_ascii_lowercase())
            } else {
                None
            }
        })
        .unwrap_or_default();
    let parsed = serde_json::from_str::<serde_json::Value>(resp_body.trim())
        .unwrap_or_else(|_| serde_json::json!({ "raw": resp_body.trim() }));
    Ok((status, cache_control, parsed))
}

fn verify_coordinator_identity(rec: &ReadyRecord) -> Result<(), String> {
    let (status, cache_ctrl, parsed) =
        loopback_http_json_raw(rec, "GET", "/api/health", None, false)?;
    let detail = parsed.get("detail").and_then(|v| v.as_str()).unwrap_or("");
    if status == 401
        && detail == "Invalid or missing coordinator token"
        && cache_ctrl.contains("no-store")
    {
        Ok(())
    } else {
        Err(format!(
            "refused to send token: loopback service at {} did not verify as Troll OS Coordinator (HTTP {status})",
            rec.base_url
        ))
    }
}

fn loopback_http_json(
    rec: &ReadyRecord,
    method: &str,
    path: &str,
    body: Option<&str>,
) -> Result<(u16, serde_json::Value), String> {
    verify_coordinator_identity(rec)?;
    let (status, _, parsed) = loopback_http_json_raw(rec, method, path, body, true)?;
    Ok((status, parsed))
}

fn is_active_desk_state(state: Option<&str>) -> bool {
    matches!(
        state.map(|s| s.to_ascii_lowercase()).as_deref(),
        Some("running" | "active" | "queued")
    )
}

pub fn poll_coordinator_status() -> CoordinatorStatus {
    let Some(rec) = discover_ready() else {
        return CoordinatorStatus::default();
    };
    let Ok((status, health)) = loopback_http_json(&rec, "GET", "/api/health", None) else {
        return CoordinatorStatus {
            connected: false,
            stopped: false,
            active_jobs: 0,
            base_url: Some(rec.base_url),
            launch_url: Some(rec.launch_url),
            summary: "Troll OS: Offline".to_string(),
        };
    };
    if status != 200 || !health.get("ok").and_then(|v| v.as_bool()).unwrap_or(false) {
        return CoordinatorStatus {
            connected: false,
            stopped: false,
            active_jobs: 0,
            base_url: Some(rec.base_url),
            launch_url: Some(rec.launch_url),
            summary: format!("Troll OS: HTTP {status}"),
        };
    }

    let mut stopped = false;
    if let Ok((200, snap)) = loopback_http_json(&rec, "GET", "/api/snapshot", None) {
        stopped = snap
            .get("stop_latched")
            .and_then(|v| v.as_bool())
            .or_else(|| {
                snap.get("control_state")
                    .and_then(|c| c.get("stop_latched"))
                    .and_then(|v| v.as_bool())
            })
            .unwrap_or(false);
    }

    let mut active_jobs: u32 = 0;
    if let Ok((200, live)) = loopback_http_json(&rec, "GET", "/api/comp/desks/live", None) {
        if let Some(desks) = live.get("desks").and_then(|d| d.as_object()) {
            active_jobs = desks
                .values()
                .filter(|v| is_active_desk_state(v.get("state").and_then(|s| s.as_str())))
                .count() as u32;
        }
    }

    let summary = if stopped {
        "Troll OS: STOPPED".to_string()
    } else if active_jobs > 0 {
        format!("Troll OS: Running ({active_jobs} desk job{})", if active_jobs == 1 { "" } else { "s" })
    } else {
        "Troll OS: Connected".to_string()
    };

    CoordinatorStatus {
        connected: true,
        stopped,
        active_jobs,
        base_url: Some(rec.base_url),
        launch_url: Some(rec.launch_url),
        summary,
    }
}

pub fn trigger_stop(reason: &str) -> Result<String, String> {
    let rec = discover_ready().ok_or_else(|| "Troll OS Coordinator not found".to_string())?;
    let body = serde_json::json!({ "reason": reason }).to_string();
    let (status, _) = loopback_http_json(&rec, "POST", "/api/stop", Some(&body))?;
    if (200..300).contains(&status) {
        Ok("Troll OS STOP latched".to_string())
    } else {
        Err(format!("STOP returned HTTP {status}"))
    }
}

pub fn open_ask_trollie() -> Result<String, String> {
    let url = discover_ready()
        .map(|r| r.launch_url)
        .unwrap_or_else(|| "http://127.0.0.1:8765/".to_string());
    if validate_loopback_http(&url).is_none() {
        return Err("Refused non-loopback Troll OS URL".to_string());
    }
    #[cfg(windows)]
    {
        std::process::Command::new("rundll32.exe")
            .args(["url.dll,FileProtocolHandler", &url])
            .spawn()
            .map_err(|e| format!("failed to open Troll OS UI: {e}"))?;
        Ok(url)
    }
    #[cfg(not(windows))]
    {
        let _ = url;
        Err("open_ask_trollie is implemented for Windows host overlay".to_string())
    }
}

pub fn spawn_coordinator_poller(app: AppHandle, state: Arc<AppState>) {
    std::thread::spawn(move || {
        let mut previous = CoordinatorStatus::default();
        loop {
            let next = poll_coordinator_status();
            if next != previous {
                if let Ok(mut guard) = state.latest_coordinator.lock() {
                    *guard = next.clone();
                }
                let _ = app.emit("trolly://coordinator", &next);
                previous = next;
            }
            std::thread::sleep(Duration::from_secs(4));
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validates_loopback_only() {
        assert_eq!(
            validate_loopback_http("http://127.0.0.1:8765/?boot=abc"),
            Some(("127.0.0.1".to_string(), 8765))
        );
        assert_eq!(
            validate_loopback_http("http://localhost:8765"),
            Some(("localhost".to_string(), 8765))
        );
        assert!(validate_loopback_http("https://example.com").is_none());
        assert!(validate_loopback_http("http://192.168.1.5:8765").is_none());
        assert!(validate_loopback_http("http://127.0.0.1:8765/&calc.exe").is_none());
    }

    #[test]
    fn desk_state_match_is_case_insensitive() {
        assert!(is_active_desk_state(Some("running")));
        assert!(is_active_desk_state(Some("RUNNING")));
        assert!(is_active_desk_state(Some("Active")));
        assert!(is_active_desk_state(Some("Queued")));
        assert!(!is_active_desk_state(Some("idle")));
        assert!(!is_active_desk_state(None));
    }
}
