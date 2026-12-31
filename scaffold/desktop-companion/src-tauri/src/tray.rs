//! System Tray Controls
//!
//! Provides Calm Mode, Sleep/Wake, Mischief toggle, Typing Rhythm toggle,
//! Color/Mood presets, Center-on-Screen rescue, and Quit.

use crate::{coordinator, AppState};
use serde::Serialize;
use std::sync::Arc;
use tauri::{
    menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem, Submenu},
    tray::TrayIconBuilder,
    AppHandle, Emitter, Manager,
};

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TrayCommand {
    pub kind: String,
    pub value: serde_json::Value,
}

pub fn setup_tray(app: &AppHandle, state: Arc<AppState>) -> tauri::Result<()> {
    let ask_trollie_item =
        MenuItem::with_id(app, "open_ask_trollie", "Open Ask Trollie (Troll OS)", true, None::<&str>)?;
    let stop_troll_item = MenuItem::with_id(
        app,
        "emergency_stop_troll_os",
        "EMERGENCY STOP (Troll OS)",
        true,
        None::<&str>,
    )?;
    let sep0 = PredefinedMenuItem::separator(app)?;
    let calm_item = CheckMenuItem::with_id(app, "calm_mode", "Calm Mode", true, false, None::<&str>)?;
    let sleep_item = CheckMenuItem::with_id(app, "sleep_toggle", "Sleep Puddle", true, false, None::<&str>)?;
    let mischief_item =
        CheckMenuItem::with_id(app, "mischief_mode", "Mischief Mode", true, false, None::<&str>)?;
    let typing_item = CheckMenuItem::with_id(
        app,
        "typing_rhythm",
        "Typing Rhythm Bounce",
        true,
        true,
        None::<&str>,
    )?;

    let mood_ocean = MenuItem::with_id(app, "mood_ocean", "Ocean Goo (ASCII)", true, None::<&str>)?;
    let mood_cre = MenuItem::with_id(app, "mood_cre_ink", "CRE Neo-Brutalism Ink", true, None::<&str>)?;
    let mood_aud = MenuItem::with_id(app, "mood_aud_crt", "AUD CRT Mercury", true, None::<&str>)?;
    let mood_sec = MenuItem::with_id(app, "mood_sec_bayer", "SEC Bayer Cipher", true, None::<&str>)?;
    let mood_bkp = MenuItem::with_id(app, "mood_bkp_origami", "BKP Origami Paper", true, None::<&str>)?;
    let mood_arc = MenuItem::with_id(app, "mood_arc_ps1", "ARC PS1 Glitch", true, None::<&str>)?;
    let mood_ops = MenuItem::with_id(app, "mood_ops_blocks", "OPS Toy Blocks", true, None::<&str>)?;
    let mood_fab = MenuItem::with_id(app, "mood_fab_clay", "FAB Stepped Clay", true, None::<&str>)?;
    let mood_vid = MenuItem::with_id(app, "mood_vid_pixel", "VID Depth Pixel", true, None::<&str>)?;
    let mood_dev = MenuItem::with_id(app, "mood_dev_ascii", "DEV ASCII Wireframe", true, None::<&str>)?;
    let mood_doc = MenuItem::with_id(app, "mood_doc_watercolor", "DOC Watercolor Wash", true, None::<&str>)?;
    let mood_fin = MenuItem::with_id(app, "mood_fin_hatch", "FIN Ink Crosshatch", true, None::<&str>)?;
    let mood_lor = MenuItem::with_id(app, "mood_lor_gouache", "LOR Gouache Dab", true, None::<&str>)?;
    let mood_fld = MenuItem::with_id(app, "mood_fld_knit", "FLD Knitted Yarn", true, None::<&str>)?;

    let mood_submenu = Submenu::with_items(
        app,
        "13 Pantheon Styles & Mood",
        true,
        &[
            &mood_ocean, &mood_cre, &mood_aud, &mood_sec, &mood_bkp, &mood_arc, &mood_ops,
            &mood_fab, &mood_vid, &mood_dev, &mood_doc, &mood_fin, &mood_lor, &mood_fld,
        ],
    )?;

    let center_item = MenuItem::with_id(app, "center_trolly", "Call Trolly to Center", true, None::<&str>)?;
    let sep1 = PredefinedMenuItem::separator(app)?;
    let sep2 = PredefinedMenuItem::separator(app)?;
    let quit_item = MenuItem::with_id(app, "quit", "Quit Trolly", true, None::<&str>)?;

    let menu = Menu::with_items(
        app,
        &[
            &ask_trollie_item,
            &stop_troll_item,
            &sep0,
            &calm_item,
            &sleep_item,
            &mischief_item,
            &typing_item,
            &sep1,
            &mood_submenu,
            &center_item,
            &sep2,
            &quit_item,
        ],
    )?;

    let calm_ref = calm_item.clone();
    let sleep_ref = sleep_item.clone();
    let mischief_ref = mischief_item.clone();
    let typing_ref = typing_item.clone();

    let mut builder = TrayIconBuilder::with_id("trolly-tray")
        .menu(&menu)
        .tooltip("Trolly — Desktop Goo Companion");

    if let Some(icon) = app.default_window_icon().cloned() {
        builder = builder.icon(icon);
    }

    builder
        .on_menu_event(move |app, event| {
            let id = event.id().as_ref();
            match id {
                "open_ask_trollie" => {
                    let _ = coordinator::open_ask_trollie();
                }
                "emergency_stop_troll_os" => {
                    let _ = coordinator::trigger_stop("Trolly tray emergency STOP");
                    let next = coordinator::poll_coordinator_status();
                    if let Ok(mut guard) = state.latest_coordinator.lock() {
                        *guard = next.clone();
                    }
                    let _ = app.emit("trolly://coordinator", &next);
                }
                "calm_mode" => {
                    if let Ok(mut cfg) = state.config.lock() {
                        cfg.calm_mode = !cfg.calm_mode;
                        if cfg.calm_mode {
                            cfg.mischief_enabled = false;
                            let _ = mischief_ref.set_checked(false);
                        }
                        let _ = calm_ref.set_checked(cfg.calm_mode);
                        let _ = app.emit("trolly://config", cfg.clone());
                    }
                }
                "sleep_toggle" => {
                    if let Ok(mut cfg) = state.config.lock() {
                        cfg.sleeping = !cfg.sleeping;
                        let _ = sleep_ref.set_checked(cfg.sleeping);
                        let _ = app.emit("trolly://config", cfg.clone());
                    }
                }
                "mischief_mode" => {
                    if let Ok(mut cfg) = state.config.lock() {
                        cfg.mischief_enabled = !cfg.mischief_enabled;
                        if cfg.mischief_enabled {
                            cfg.calm_mode = false;
                            let _ = calm_ref.set_checked(false);
                        }
                        let _ = mischief_ref.set_checked(cfg.mischief_enabled);
                        let _ = app.emit("trolly://config", cfg.clone());
                    }
                }
                "typing_rhythm" => {
                    if let Ok(mut cfg) = state.config.lock() {
                        cfg.keystroke_cadence_enabled = !cfg.keystroke_cadence_enabled;
                        let _ = typing_ref.set_checked(cfg.keystroke_cadence_enabled);
                        let _ = app.emit("trolly://config", cfg.clone());
                    }
                }
                id if id.starts_with("mood_") => {
                    let preset = id.trim_start_matches("mood_").to_string();
                    if let Ok(mut cfg) = state.config.lock() {
                        cfg.mood_preset = preset;
                        let _ = app.emit("trolly://config", cfg.clone());
                    }
                }
                "center_trolly" => {
                    if let Some(win) = app.get_webview_window("overlay") {
                        let _ = win.set_always_on_top(true);
                        let _ = win.show();
                    }
                    let _ = app.emit(
                        "trolly://tray-command",
                        TrayCommand {
                            kind: "center".to_string(),
                            value: serde_json::Value::Null,
                        },
                    );
                }
                "quit" => {
                    app.exit(0);
                }
                _ => {}
            }
        })
        .build(app)?;

    Ok(())
}
