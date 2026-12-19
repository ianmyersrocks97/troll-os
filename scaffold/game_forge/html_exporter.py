"""Standalone offline HTML5 Canvas game exporter with strict CSP and PWA manifest."""
from __future__ import annotations

import html
import json
import os
from pathlib import Path
from typing import Any

from .project_schema import (
    GameForgeError,
    UnsafeGamePathError,
    confine_game_path,
    validate_game_project,
    write_text_atomic_confined,
)

STRICT_GAME_CSP = (
    "default-src 'none'; base-uri 'none'; form-action 'none';"
    " script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:;"
)


def _safe_json_for_script(obj: Any) -> str:
    payload = json.dumps(obj, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    return (
        payload.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _validate_html_filename(filename: str) -> str:
    if not isinstance(filename, str) or not filename.strip():
        raise UnsafeGamePathError("filename must be a non-empty string")
    if filename != filename.strip():
        raise UnsafeGamePathError(
            f"filename must not have leading or trailing whitespace: {filename!r}"
        )
    if "/" in filename or "\\" in filename or ":" in filename:
        raise UnsafeGamePathError(f"filename must not contain path separators: {filename!r}")
    if not filename.lower().endswith(".html"):
        raise GameForgeError(f"filename must end with .html: {filename!r}")
    stem = filename[:-5]
    if not stem or not stem.strip(" ."):
        raise UnsafeGamePathError(f"filename stem must not be empty: {filename!r}")
    if filename in (".", "..") or filename.endswith(".") or filename.endswith(" "):
        raise UnsafeGamePathError(f"unsafe filename: {filename!r}")
    return filename


def _build_pwa_manifest(project: dict[str, Any]) -> dict[str, Any]:
    palette = project["palette"]
    short = project["title"][:12].strip() or "Game"
    return {
        "name": project["title"],
        "short_name": short,
        "display": "standalone",
        "start_url": "./",
        "background_color": palette["bg"],
        "theme_color": palette["accent"],
        "icons": [],
    }


def _render_game_html(project: dict[str, Any]) -> str:
    escaped_title = html.escape(project["title"], quote=True)
    safe_payload = _safe_json_for_script(project)
    pal = project["palette"]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{STRICT_GAME_CSP}">
<title>{escaped_title}</title>
<style>
  :root {{
    --bg: {pal["bg"]};
    --surface: {pal["surface"]};
    --grid: {pal["grid"]};
    --text: {pal["text"]};
    --accent: {pal["accent"]};
    --goal: {pal["goal"]};
    --hazard: {pal["hazard"]};
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    min-height: 100vh;
    background: var(--bg);
    color: var(--text);
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 16px;
    gap: 12px;
  }}
  header, main, .controls {{
    width: 100%;
    max-width: 780px;
  }}
  header {{
    background: var(--surface);
    border: 1px solid var(--grid);
    border-radius: 12px;
    padding: 12px 16px;
  }}
  h1 {{
    margin: 0 0 6px 0;
    font-size: 1.3rem;
    font-weight: 650;
  }}
  .hud {{
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    font-size: 0.92rem;
  }}
  .badge {{
    padding: 2px 8px;
    border-radius: 999px;
    background: var(--bg);
    border: 1px solid var(--grid);
  }}
  main {{
    display: flex;
    justify-content: center;
  }}
  canvas {{
    width: 100%;
    height: auto;
    display: block;
    background: var(--surface);
    border: 2px solid var(--grid);
    border-radius: 12px;
    outline: none;
  }}
  canvas:focus-visible {{
    border-color: var(--accent);
  }}
  .controls {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
  }}
  .pad {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }}
  button {{
    font: inherit;
    color: var(--text);
    background: var(--surface);
    border: 1px solid var(--grid);
    border-radius: 8px;
    padding: 8px 14px;
    cursor: pointer;
    min-width: 56px;
  }}
  button:hover, button:focus-visible {{
    border-color: var(--accent);
    outline: none;
  }}
  .status {{
    min-height: 1.3em;
    font-size: 0.95rem;
    font-weight: 500;
  }}
</style>
</head>
<body>
<header>
  <h1>{escaped_title}</h1>
  <div class="hud">
    <span class="badge" id="hud-level">Level</span>
    <span class="badge" id="hud-items">Items</span>
    <span class="badge" id="hud-ticks">Steps</span>
    <span class="badge" id="hud-par">Par</span>
  </div>
</header>
<main>
  <canvas id="game-canvas" width="768" height="480" tabindex="0" aria-label="Playable game board"></canvas>
</main>
<div class="status" id="hud-status" role="status" aria-live="polite"></div>
<div class="controls" aria-label="On-screen game controls">
  <div class="pad">
    <button type="button" id="btn-left" aria-label="Move Left">Left</button>
    <button type="button" id="btn-up" aria-label="Move Up or Jump">Up</button>
    <button type="button" id="btn-down" aria-label="Move Down">Down</button>
    <button type="button" id="btn-right" aria-label="Move Right">Right</button>
    <button type="button" id="btn-action" aria-label="Action or Jump">Action</button>
  </div>
  <div class="pad">
    <button type="button" id="btn-pause" aria-label="Pause or Resume">Pause</button>
    <button type="button" id="btn-reset" aria-label="Reset Level">Reset</button>
    <button type="button" id="btn-next" aria-label="Next Level">Next</button>
  </div>
</div>
<script id="game-data" type="application/json">{safe_payload}</script>
<script>
(function () {{
  "use strict";
  var dataEl = document.getElementById("game-data");
  var project = JSON.parse(dataEl.textContent || "{{}}");
  var canvas = document.getElementById("game-canvas");
  var ctx = canvas.getContext("2d");

  var hudLevel = document.getElementById("hud-level");
  var hudItems = document.getElementById("hud-items");
  var hudTicks = document.getElementById("hud-ticks");
  var hudPar = document.getElementById("hud-par");
  var hudStatus = document.getElementById("hud-status");

  var FIXED_DT_MS = 120;
  var TILE = Math.max(12, Math.floor(Math.min(768 / project.grid_w, 512 / project.grid_h)));
  canvas.width = project.grid_w * TILE;
  canvas.height = project.grid_h * TILE;

  var pal = project.palette || {{}};
  var levelIndex = 0;
  var state = "playing";
  var paused = false;
  var ticks = 0;
  var accMs = 0;
  var lastTs = 0;
  var player = {{ x: 0, y: 0 }};
  var collectedSet = Object.create(null);
  var wallSet = Object.create(null);
  var hazardSet = Object.create(null);
  var level = project.levels[0];

  function keyOf(x, y) {{
    return x + "," + y;
  }}

  function setText(el, msg) {{
    if (el) {{
      el.textContent = msg;
    }}
  }}

  function loadLevel(idx) {{
    levelIndex = idx % project.levels.length;
    level = project.levels[levelIndex];
    wallSet = Object.create(null);
    hazardSet = Object.create(null);
    collectedSet = Object.create(null);
    for (var i = 0; i < level.walls.length; i += 1) {{
      wallSet[keyOf(level.walls[i][0], level.walls[i][1])] = true;
    }}
    for (var j = 0; j < level.hazards.length; j += 1) {{
      hazardSet[keyOf(level.hazards[j][0], level.hazards[j][1])] = true;
    }}
    player.x = level.spawn[0];
    player.y = level.spawn[1];
    ticks = 0;
    paused = false;
    state = "playing";
    updateHud("Explore calmly at your own pace.");
    draw();
  }}

  function updateHud(statusMsg) {{
    var totalItems = level.collectibles.length;
    var got = Object.keys(collectedSet).length;
    setText(hudLevel, "Level " + (levelIndex + 1) + "/" + project.levels.length + ": " + level.name);
    setText(hudItems, "Items: " + got + "/" + totalItems);
    setText(hudTicks, "Steps: " + ticks);
    setText(hudPar, "Par: " + level.par_ticks);
    if (typeof statusMsg === "string") {{
      setText(hudStatus, statusMsg);
    }}
  }}

  function isBlocked(x, y) {{
    if (x < 0 || y < 0 || x >= project.grid_w || y >= project.grid_h) {{
      return true;
    }}
    return Boolean(wallSet[keyOf(x, y)]);
  }}

  function checkCellOutcome() {{
    var k = keyOf(player.x, player.y);
    for (var i = 0; i < level.collectibles.length; i += 1) {{
      var c = level.collectibles[i];
      if (c[0] === player.x && c[1] === player.y) {{
        collectedSet[k] = true;
      }}
    }}
    if (hazardSet[k]) {{
      state = "hazard";
      updateHud("Bumped a hazard. Press Reset or R to try again.");
      return;
    }}
    if (player.x === level.goal[0] && player.y === level.goal[1]) {{
      if (levelIndex + 1 < project.levels.length) {{
        state = "won";
        updateHud("Level complete. Press Next to continue.");
      }} else {{
        state = "all_clear";
        updateHud("All levels complete. Press Reset to play again.");
      }}
      return;
    }}
    updateHud();
  }}

  function tryMove(dx, dy) {{
    if (paused || state !== "playing") {{
      return;
    }}
    var nx = player.x + dx;
    var ny = player.y + dy;
    if (isBlocked(nx, ny)) {{
      return;
    }}
    player.x = nx;
    player.y = ny;
    ticks += 1;
    checkCellOutcome();
    draw();
  }}

  function stepGravity() {{
    if (project.genre !== "platformer" || paused || state !== "playing") {{
      return;
    }}
    if (!isBlocked(player.x, player.y + 1)) {{
      player.y += 1;
      ticks += 1;
      checkCellOutcome();
      draw();
    }}
  }}

  function togglePause() {{
    if (state !== "playing") {{
      return;
    }}
    paused = !paused;
    updateHud(paused ? "Paused. Press Pause or P to resume." : "Resumed.");
    draw();
  }}

  function draw() {{
    ctx.fillStyle = pal.surface || "#e8e2d5";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    ctx.strokeStyle = pal.grid || "#d7cfc0";
    ctx.lineWidth = 1;
    for (var gx = 0; gx <= project.grid_w; gx += 1) {{
      ctx.beginPath();
      ctx.moveTo(gx * TILE, 0);
      ctx.lineTo(gx * TILE, canvas.height);
      ctx.stroke();
    }}
    for (var gy = 0; gy <= project.grid_h; gy += 1) {{
      ctx.beginPath();
      ctx.moveTo(0, gy * TILE);
      ctx.lineTo(canvas.width, gy * TILE);
      ctx.stroke();
    }}

    ctx.fillStyle = pal.wall || "#495057";
    for (var i = 0; i < level.walls.length; i += 1) {{
      var w = level.walls[i];
      ctx.fillRect(w[0] * TILE + 1, w[1] * TILE + 1, TILE - 2, TILE - 2);
    }}

    ctx.fillStyle = pal.hazard || "#b55239";
    for (var j = 0; j < level.hazards.length; j += 1) {{
      var hz = level.hazards[j];
      var hx = hz[0] * TILE;
      var hy = hz[1] * TILE;
      ctx.beginPath();
      ctx.moveTo(hx + TILE / 2, hy + 4);
      ctx.lineTo(hx + TILE - 4, hy + TILE - 4);
      ctx.lineTo(hx + 4, hy + TILE - 4);
      ctx.closePath();
      ctx.fill();
    }}

    ctx.fillStyle = pal.collectible || "#c59b27";
    for (var c = 0; c < level.collectibles.length; c += 1) {{
      var item = level.collectibles[c];
      if (collectedSet[keyOf(item[0], item[1])]) {{
        continue;
      }}
      var cx = item[0] * TILE + TILE / 2;
      var cy = item[1] * TILE + TILE / 2;
      var r = Math.max(4, TILE * 0.24);
      ctx.beginPath();
      ctx.moveTo(cx, cy - r);
      ctx.lineTo(cx + r, cy);
      ctx.lineTo(cx, cy + r);
      ctx.lineTo(cx - r, cy);
      ctx.closePath();
      ctx.fill();
    }}

    ctx.fillStyle = pal.goal || "#4a7c59";
    var gpx = level.goal[0] * TILE;
    var gpy = level.goal[1] * TILE;
    ctx.fillRect(gpx + 5, gpy + 5, TILE - 10, TILE - 10);

    ctx.fillStyle = pal.player || "#2d6a6a";
    var px = player.x * TILE + TILE / 2;
    var py = player.y * TILE + TILE / 2;
    ctx.beginPath();
    ctx.arc(px, py, Math.max(5, TILE * 0.34), 0, Math.PI * 2);
    ctx.fill();
  }}

  function handleAction() {{
    if (project.genre === "platformer") {{
      tryMove(0, -1);
      tryMove(0, -1);
    }} else {{
      tryMove(0, 0);
    }}
  }}

  function onKeyDown(ev) {{
    var k = ev.key;
    if (k === "ArrowLeft" || k === "a" || k === "A") {{
      ev.preventDefault();
      tryMove(-1, 0);
    }} else if (k === "ArrowRight" || k === "d" || k === "D") {{
      ev.preventDefault();
      tryMove(1, 0);
    }} else if (k === "ArrowUp" || k === "w" || k === "W") {{
      ev.preventDefault();
      tryMove(0, -1);
    }} else if (k === "ArrowDown" || k === "s" || k === "S") {{
      ev.preventDefault();
      tryMove(0, 1);
    }} else if (k === " ") {{
      ev.preventDefault();
      handleAction();
    }} else if (k === "p" || k === "P") {{
      togglePause();
    }} else if (k === "r" || k === "R") {{
      loadLevel(levelIndex);
    }}
  }}

  function bindClick(id, fn) {{
    var el = document.getElementById(id);
    if (el) {{
      el.addEventListener("click", fn);
    }}
  }}

  bindClick("btn-left", function () {{ tryMove(-1, 0); }});
  bindClick("btn-right", function () {{ tryMove(1, 0); }});
  bindClick("btn-up", function () {{ tryMove(0, -1); }});
  bindClick("btn-down", function () {{ tryMove(0, 1); }});
  bindClick("btn-action", handleAction);
  bindClick("btn-pause", togglePause);
  bindClick("btn-reset", function () {{ loadLevel(levelIndex); }});
  bindClick("btn-next", function () {{
    loadLevel((levelIndex + 1) % project.levels.length);
  }});

  window.addEventListener("keydown", onKeyDown);

  var tickCount = 0;
  function frame(ts) {{
    if (!lastTs) {{
      lastTs = ts;
    }}
    var dt = Math.min(240, Math.max(0, ts - lastTs));
    lastTs = ts;
    accMs += dt;
    while (accMs >= FIXED_DT_MS) {{
      accMs -= FIXED_DT_MS;
      tickCount += 1;
      if (tickCount % 3 === 0) {{
        stepGravity();
      }}
    }}
    window.requestAnimationFrame(frame);
  }}

  loadLevel(0);
  window.requestAnimationFrame(frame);
}}());
</script>
</body>
</html>
"""


def build_html_game(project: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Validate project and build standalone offline HTML5 game and PWA manifest dict."""
    validated = validate_game_project(project)
    return _render_game_html(validated), _build_pwa_manifest(validated)


def export_html_game(
    project: dict[str, Any],
    output_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    filename: str = "index.html",
) -> dict[str, Any]:
    """Export validated standalone offline HTML5 game and PWA manifest under workspace_root."""
    safe_name = _validate_html_filename(filename)
    html_text, manifest_dict = build_html_game(project)

    out_dir = confine_game_path(output_dir, workspace_root, must_exist=False, allow_dir=True)
    html_dst = confine_game_path(out_dir / safe_name, workspace_root, must_exist=False, allow_dir=False)

    if safe_name.lower() == "index.html":
        manifest_name = "manifest.json"
    else:
        manifest_name = f"{Path(safe_name).stem}.manifest.json"
    manifest_dst = confine_game_path(
        out_dir / manifest_name,
        workspace_root,
        must_exist=False,
        allow_dir=False,
    )

    manifest_text = json.dumps(manifest_dict, indent=2, ensure_ascii=True, sort_keys=True) + "\n"
    html_info = write_text_atomic_confined(html_dst, html_text, workspace_root=workspace_root)
    manifest_info = write_text_atomic_confined(manifest_dst, manifest_text, workspace_root=workspace_root)

    return {
        "ok": True,
        "exporter": "html",
        "html_path": str(html_dst),
        "manifest_path": str(manifest_dst),
        "csp": STRICT_GAME_CSP,
        "files": [html_info, manifest_info],
        "paid_usd": 0.0,
    }
