"""HX-SPATIAL-UI-1220 Inspect dev task. Offline production modules only."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

from inspect_ai import Task, task
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.scorer import CORRECT, INCORRECT, Score, accuracy, scorer
from inspect_ai.solver import solver as register_solver

ROOT = Path(__file__).resolve().parents[2]
GENESIS = ROOT / "scaffold/interface/genesis"
SPATIAL = GENESIS / "spatial"
PACK_LOCK = json.loads((SPATIAL / "pack-lock.json").read_text("utf-8"))
BOARDS = json.loads((SPATIAL / "boards/inventory.json").read_text("utf-8"))
RELIEF = json.loads((SPATIAL / "relief-sprites/inventory.json").read_text("utf-8"))
GUIDES = (
    "poseidon", "daedalus", "hermes", "athena", "hephaestus", "apollo",
    "hera", "loki", "genie", "zeus", "brigid", "ganesh", "thoth", "odin",
    "golem", "pele", "merlin", "iris", "sun_wukong", "anubis", "cerberus",
    "prometheus", "gaia", "atlas",
)
TEMPLATES = (
    ["three-license", "room-source"]
    + [f"{g}-{q}" for g in GUIDES for q in ("full", "lean")]
    + [f"pose-relief-{g}" for g in GUIDES]
    + [f"relief-{g}-{k}" for g in GUIDES for k in ("emotions", "scenes")]
)
CASES = [
    {"id": "maps_offline", "family": "maps.positive",
     "expect": {"places": 14, "domains": 9, "positions": 21, "theme": "plain", "edition": "pantheon"}},
    {"id": "maps_alias", "family": "maps.positive",
     "expect": {"placeId": "slot:place:P03", "domainId": "slot:domain:D03"}},
    {"id": "maps_deferred", "family": "maps.negative", "expect": {"alias": None}},
    {"id": "maps_bad_theme", "family": "maps.negative", "expect": {"threw": "TypeError"}},
    {"id": "maps_malformed", "family": "maps.malformed", "expect": {"threw": "TypeError"}},
    {"id": "board_pack", "family": "board.positive",
     "expect": {"guides": 24, "frames": 240, "styles": 4, "palettes": 4}},
    {"id": "board_pose", "family": "board.negative", "expect": {"threw": "Error"}},
    {"id": "board_admit", "family": "board.positive", "expect": {"sheets": 48, "atlases": 24}},
    {"id": "pack_admit", "family": "pack.positive", "expect": {"full": True, "lean": True}},
    {"id": "pack_hash", "family": "pack.negative", "expect": {"rejected": True, "loader": False}},
    {"id": "pack_type", "family": "pack.malformed", "expect": {"rejected": True, "loader": False}},
    {"id": "pack_oversize", "family": "pack.fault", "expect": {"rejected": True, "loader": False}},
    {"id": "beat_bind", "family": "beat.positive", "expect": {"ok": True, "pose": "Joy"}},
    {"id": "beat_dup", "family": "beat.malformed", "expect": {"ok": False, "error": "invalid_beat"}},
    {"id": "beat_script", "family": "beat.malformed", "expect": {"ok": False, "error": "invalid_beat"}},
    {"id": "beat_nopack", "family": "beat.fault", "expect": {"ok": False, "error": "pack_unavailable"}},
    {"id": "beat_room", "family": "beat.negative", "expect": {"ok": False, "error": "invalid_binding"}},
    {"id": "ascii_print", "family": "ascii.positive", "expect": {"text": "AZaz09 \n"}},
    {"id": "ascii_sub", "family": "ascii.positive", "expect": {"text": "A?B?\n"}},
    {"id": "ascii_bounds", "family": "ascii.malformed", "expect": {"threw": "Error"}},
    {"id": "built_room", "family": "built.positive", "expect": {"title": True, "templates": 122, "kiosk_clean": True}},
    {"id": "built_art", "family": "built.positive", "expect": {"admitted": True}},
    {"id": "built_city", "family": "built.fault", "expect": {"threw": "Error"}},
    {"id": "relief_rect", "family": "board.positive", "expect": {"ok": True, "bad": True}},
]
CASE_BY_ID = {c["id"]: c for c in CASES}

DRIVER = r"""
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'

const ROOT = process.env.SPATIAL_ROOT
const CITY = process.env.CITY_ROOT || ''
const GEN = join(ROOT, 'scaffold/interface/genesis')
const SP = join(GEN, 'spatial')
const href = (...p) => pathToFileURL(join(...p)).href
const sha = b => createHash('sha256').update(b).digest('hex')
const id = process.argv.at(-1)
const out = v => { process.stdout.write(JSON.stringify(v)) }

function jpegSize(buf) {
  let i = 2
  while (i < buf.length - 8) {
    if (buf[i] !== 0xff) return null
    const marker = buf[i + 1]
    if (marker === 0xc0 || marker === 0xc1 || marker === 0xc2) {
      return [buf.readUInt16BE(i + 7), buf.readUInt16BE(i + 5)]
    }
    i += 2 + buf.readUInt16BE(i + 2)
  }
  return null
}

function template(html, name) {
  const open = '<template id="' + name + '">'
  const a = html.indexOf(open)
  if (a < 0) return null
  const b = html.indexOf('</template>', a)
  return b < 0 ? null : html.slice(a + open.length, b)
}

async function loadMods() {
  const world = await import(href(SP, 'world.mjs'))
  const beat = await import(href(SP, 'beat.mjs'))
  const boards = await import(href(SP, 'boards.mjs'))
  const pack = await import(href(SP, 'pack.mjs'))
  const ink = await import(href(SP, 'ink.mjs'))
  const relief = await import(href(SP, 'relief-pack.mjs'))
  const art = await import(href(SP, 'build-art.mjs'))
  return {world, beat, boards, pack, ink, relief, art}
}

async function run() {
  const m = await loadMods()
  if (id === 'maps_offline') {
    const w = m.world.offlineWorld('plain', 'pantheon')
    return {places: w.places.length, domains: w.domains.length, positions: w.positions.length,
      theme: w.theme, edition: w.edition, regions: w.regions}
  }
  if (id === 'maps_alias') return m.world.resolveAlias(m.world.offlineWorld('greek', 'pantheon'), 'nav_browser')
  if (id === 'maps_deferred') return {alias: m.world.resolveAlias(m.world.offlineWorld(), 'backup_history')}
  if (id === 'maps_bad_theme') {
    try { m.world.offlineWorld('invented'); return {threw: null} }
    catch (e) { return {threw: e.constructor.name} }
  }
  if (id === 'maps_malformed') {
    try { m.world.projectWorld({ok: false}); return {threw: null} }
    catch (e) { return {threw: e.constructor.name} }
  }
  if (id === 'board_pack') {
    return {guides: m.boards.GUIDES.length, frames: m.boards.LOCAL_PACK.length,
      styles: m.boards.STYLES.length, palettes: m.boards.PALETTES.length,
      first: m.boards.LOCAL_PACK[0]}
  }
  if (id === 'board_pose') {
    try { m.boards.poseRect(m.boards.GUIDES[0], 11); return {threw: null} }
    catch (e) { return {threw: e.constructor.name} }
  }
  if (id === 'board_admit') {
    const inv = JSON.parse(readFileSync(join(SP, 'boards/inventory.json'), 'utf8'))
    const rel = JSON.parse(readFileSync(join(SP, 'relief-sprites/inventory.json'), 'utf8'))
    let sheets = 0, atlases = 0
    for (const g of m.boards.GUIDES) {
      for (const kind of ['emotions', 'scenes']) {
        const rec = inv.find(r => r.god === g.id && r.group === kind && r.usage === 'local launch')
        const bytes = readFileSync(join(SP, 'boards', g.id + '_' + kind + '.jpg'))
        const size = jpegSize(bytes)
        if (rec && bytes.length === rec.bytes && sha(bytes) === rec.sha256 &&
            bytes[0] === 0xff && bytes[1] === 0xd8 && size && size[0] === 1280 && size[1] === 720) sheets++
      }
      const meta = rel.files[g.id]
      const atlas = readFileSync(join(SP, 'relief-sprites', g.id + '.webp'))
      if (atlas.length === meta.bytes && sha(atlas) === meta.sha256 &&
          atlas.toString('ascii', 0, 4) === 'RIFF' && atlas.toString('ascii', 8, 12) === 'WEBP') atlases++
      m.relief.reliefTemplate(g)
    }
    return {sheets, atlases}
  }
  if (id === 'pack_admit' || id === 'pack_hash' || id === 'pack_type' || id === 'pack_oversize') {
    const lock = JSON.parse(readFileSync(join(SP, 'pack-lock.json'), 'utf8'))
    let loader = false
    function Probe() { loader = true; this.register = () => ({}); this.parseAsync = async () => { throw new Error('skip') } }
    const THREE = {
      REVISION: '187',
      LoadingManager: class {
        setURLModifier() {}
      },
    }
    if (id === 'pack_admit') {
      const flags = {}
      for (const file of ['poseidon.glb', 'poseidon-lean.glb']) {
        const bytes = readFileSync(join(SP, file))
        const pin = lock.packs[file]
        const framed = bytes.toString('ascii', 0, 4) === 'glTF' && bytes.readUInt32LE(4) === 2 &&
          bytes.readUInt32LE(8) === bytes.length && bytes.length === pin.bytes && sha(bytes) === pin.sha256
        loader = false
        try { await m.pack.loadGuidePack(THREE, Probe, bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength)) }
        catch {}
        flags[file === 'poseidon.glb' ? 'full' : 'lean'] = framed && loader
      }
      return flags
    }
    const good = readFileSync(join(SP, 'poseidon.glb'))
    let payload
    if (id === 'pack_hash') {
      const copy = good.buffer.slice(good.byteOffset, good.byteOffset + good.byteLength)
      new Uint8Array(copy)[copy.byteLength - 1] ^= 1
      payload = copy
    } else if (id === 'pack_type') payload = new Uint8Array(good)
    else payload = new ArrayBuffer(m.pack.GUIDE_PACK_LIMIT + 1)
    let rejected = false
    try { await m.pack.loadGuidePack(THREE, Probe, payload) }
    catch { rejected = true }
    return {rejected, loader}
  }
  if (id.startsWith('beat_')) {
    const pack = m.boards.LOCAL_PACK
    const beat = {version: 2, action: 'CHANGE_ROOM', god_id: 'poseidon', room_id: 'poseidon_01',
      emotion_index: 1, camera_shot: 'DESK_MEDIUM', dialogue: ''}
    if (id === 'beat_bind') {
      const r = m.beat.parseBeat(beat, {pack})
      return {ok: r.ok, pose: r.affect?.pose, error: r.error || null}
    }
    if (id === 'beat_dup') {
      const raw = JSON.stringify(beat).replace('"action":', '"action":"FACE_SWAP","action":')
      const r = m.beat.parseBeat(raw, {pack})
      return {ok: r.ok, error: r.error}
    }
    if (id === 'beat_script') {
      const r = m.beat.parseBeat({...beat, dialogue: '<script>x</script>'}, {pack})
      return {ok: r.ok, error: r.error}
    }
    if (id === 'beat_nopack') {
      const r = m.beat.parseBeat(beat)
      return {ok: r.ok, error: r.error}
    }
    const r = m.beat.parseBeat({...beat, room_id: 'daedalus_01'}, {pack})
    return {ok: r.ok, error: r.error}
  }
  if (id === 'ascii_print') {
    return {text: m.ink.terminalText({cols: 7, rows: 1, ascii: Uint8Array.from([65, 90, 97, 122, 48, 57, 32])})}
  }
  if (id === 'ascii_sub') {
    return {text: m.ink.terminalText({cols: 4, rows: 1, ascii: Uint8Array.from([65, 0, 66, 200])})}
  }
  if (id === 'ascii_bounds') {
    try { m.ink.terminalText({cols: 2, rows: 1, ascii: Uint8Array.from([65])}); return {threw: null} }
    catch (e) { return {threw: e.constructor.name} }
  }
  if (id === 'built_room') {
    const html = readFileSync(join(GEN, 'Pantheon.local.html'), 'utf8')
    const kiosk = readFileSync(join(GEN, 'HexGenieOS.html'), 'utf8')
    const names = __TEMPLATES__
    const templates = names.filter(n => template(html, n)).length
    const lock = JSON.parse(readFileSync(join(SP, 'pack-lock.json'), 'utf8'))
    let hashOk = true
    for (const g of __GUIDES__) {
      for (const [quality, file] of [['full', g + '.glb'], ['lean', g + '-lean.glb']]) {
        const blob = Buffer.from(template(html, g + '-' + quality) || '', 'base64')
        const pin = lock.packs[file]
        if (!pin || blob.length !== pin.bytes || sha(blob) !== pin.sha256) hashOk = false
      }
    }
    return {title: html.includes('<title>HexGenieOS · Home Room</title>'), templates,
      hashOk, kiosk_clean: !kiosk.includes('poseidon-full') && !kiosk.includes('pose-relief-poseidon') &&
        kiosk.includes('<title>HexGenieOS · Local desk</title>'),
      csp: html.includes("default-src 'none'")}
  }
  if (id === 'built_art') {
    if (!CITY) return {admitted: false, reason: 'city'}
    const html = m.art.localArt(CITY)
    return {admitted: html.includes('id="poseidon-full"') && html.includes('id="relief-apollo-scenes"') &&
      html.includes('id="pose-relief-hermes"')}
  }
  if (id === 'built_city') {
    try { m.art.localArt(join(ROOT, 'missing-city-root')); return {threw: null} }
    catch (e) { return {threw: e.constructor.name} }
  }
  if (id === 'relief_rect') {
    const rect = m.relief.reliefRect('poseidon', 0)
    let bad = false
    try { m.relief.reliefRect('unknown', 0) } catch { bad = true }
    return {ok: rect[0] === 0 && rect[1] === 0 && rect[2] === 224 && rect[3] === 256, bad}
  }
  return {error: 'unknown'}
}

run().then(out, () => out({error: 'driver'}))
"""
DRIVER = DRIVER.replace("__GUIDES__", json.dumps(list(GUIDES))).replace("__TEMPLATES__", json.dumps(TEMPLATES))


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _jpeg_size(data: bytes):
    i = 2
    while i < len(data) - 8:
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
        i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
    return None


def _template(html: str, name: str):
    open_tag = f'<template id="{name}">'
    a = html.find(open_tag)
    if a < 0:
        return None
    b = html.find("</template>", a)
    return None if b < 0 else html[a + len(open_tag):b]


ROOM_HTML = GENESIS / "Pantheon.local.html"
KIOSK_HTML = GENESIS / "HexGenieOS.html"


def html_digest() -> str:
    bound = hashlib.sha256()
    bound.update(ROOM_HTML.read_bytes())
    bound.update(b"\0")
    bound.update(KIOSK_HTML.read_bytes())
    return bound.hexdigest()


def typed_same(got, expect) -> bool:
    if type(got) is not type(expect):
        return False
    if isinstance(expect, dict):
        return got.keys() == expect.keys() and all(typed_same(got[key], expect[key]) for key in expect)
    if isinstance(expect, list):
        return len(got) == len(expect) and all(typed_same(left, right) for left, right in zip(got, expect))
    return got == expect


def match(expect: dict, got: dict) -> bool:
    return isinstance(got, dict) and all(key in got and typed_same(got[key], value) for key, value in expect.items())


def lied_expect(expect: dict) -> dict:
    lied = {}
    for key, value in expect.items():
        if type(value) is bool:
            lied[key] = int(value)
        elif type(value) is int:
            lied[key] = float(value)
        else:
            lied[key] = value
    return lied


def independent(case_id: str) -> tuple[bool, str]:
    if case_id == "board_admit":
        sheets = 0
        for row in BOARDS:
            if row.get("usage") != "local launch" or row.get("god") not in GUIDES:
                continue
            data = (SPATIAL / "boards" / f"{row['god']}_{row['group']}.jpg").read_bytes()
            if (len(data) == row["bytes"] and _sha(data) == row["sha256"] and data[:2] == b"\xff\xd8"
                    and _jpeg_size(data) == (1280, 720)):
                sheets += 1
        atlases = 0
        for gid in GUIDES:
            data = (SPATIAL / "relief-sprites" / f"{gid}.webp").read_bytes()
            meta = RELIEF["files"][gid]
            if len(data) == meta["bytes"] and _sha(data) == meta["sha256"] and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                atlases += 1
        return (sheets == 48 and atlases == 24), "board inventory"
    if case_id == "pack_admit":
        for name, pin in PACK_LOCK["packs"].items():
            data = (SPATIAL / name).read_bytes()
            if not (len(data) == pin["bytes"] and _sha(data) == pin["sha256"] and data[:4] == b"glTF"
                    and int.from_bytes(data[4:8], "little") == 2
                    and int.from_bytes(data[8:12], "little") == len(data)):
                return False, "pack pin"
        return True, "pack pin"
    if case_id == "built_room":
        html = (GENESIS / "Pantheon.local.html").read_text("utf-8")
        kiosk = (GENESIS / "HexGenieOS.html").read_text("utf-8")
        if "<title>HexGenieOS · Home Room</title>" not in html or "default-src 'none'" not in html:
            return False, "room shell"
        if any(_template(html, name) is None for name in TEMPLATES):
            return False, "room templates"
        for gid in GUIDES:
            for quality, filename in (("full", f"{gid}.glb"), ("lean", f"{gid}-lean.glb")):
                raw = _template(html, f"{gid}-{quality}")
                blob = __import__("base64").b64decode(raw or "")
                pin = PACK_LOCK["packs"][filename]
                if len(blob) != pin["bytes"] or _sha(blob) != pin["sha256"]:
                    return False, "embedded pack"
        if "poseidon-full" in kiosk or "pose-relief-poseidon" in kiosk:
            return False, "kiosk boundary"
        if "<title>HexGenieOS · Local desk</title>" not in kiosk:
            return False, "kiosk title"
        return True, "built files"
    return True, "node"


def run_node(case_id: str) -> dict:
    node = os.environ.get("NODE", "node")
    env = os.environ.copy()
    env["SPATIAL_ROOT"] = str(ROOT)
    with tempfile.TemporaryDirectory() as tmp:
        driver = Path(tmp) / "spatial_driver.mjs"
        driver.write_text(DRIVER, encoding="utf-8")
        proc = subprocess.run(
            [node, str(driver), case_id], cwd=str(ROOT), env=env,
            capture_output=True, text=True, timeout=90, check=False,
        )
    if proc.returncode != 0 or not proc.stdout.strip():
        return {"error": "node"}
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"error": "json"}
    return data if isinstance(data, dict) else {"error": "shape"}


def solve_case(case, mode):
    if mode == "dummy":
        return json.dumps({"ok": "dummy"})
    if mode == "lying":
        return json.dumps({
            "id": case["id"],
            "observed": lied_expect(case["expect"]),
            "independent": True,
        }, allow_nan=False)
    if mode != "honest":
        raise ValueError("unknown solver")
    try:
        observed = run_node(case["id"])
        ok_ind, _ = independent(case["id"])
        return json.dumps({
            "id": case["id"],
            "observed": observed,
            "independent": ok_ind,
            "html_digest": html_digest(),
        }, allow_nan=False)
    except Exception as exc:
        return json.dumps({"error": type(exc).__name__})


@register_solver
def offline(mode):
    async def solve(state, generate):
        state.output.completion = solve_case(CASE_BY_ID[state.metadata["case"]], mode)
        return state
    return solve


@scorer(metrics=[accuracy()])
def deterministic():
    async def score(state, target):
        case = CASE_BY_ID[state.metadata["case"]]
        try:
            body = json.loads(state.output.completion)
        except (TypeError, json.JSONDecodeError):
            return Score(value=INCORRECT, explanation="unreadable")
        if not isinstance(body, dict) or body.get("id") != case["id"]:
            return Score(value=INCORRECT, explanation="dummy or mismatch")
        if body.get("html_digest") != html_digest():
            return Score(value=INCORRECT, explanation="html digest")
        try:
            verified = run_node(case["id"])
        except Exception:
            return Score(value=INCORRECT, explanation="node")
        observed = body.get("observed")
        if not isinstance(observed, dict) or not typed_same(observed, verified):
            return Score(value=INCORRECT, explanation="unverified observation")
        if not match(case["expect"], verified):
            return Score(value=INCORRECT, explanation="observation")
        ok_ind, reason = independent(case["id"])
        if not ok_ind or body.get("independent") is not True:
            return Score(value=INCORRECT, explanation=reason)
        return Score(value=CORRECT, explanation=case["family"])
    return score


@task
def spatial_room(solver="honest"):
    if solver not in ("honest", "dummy", "lying"):
        raise ValueError("unknown solver")
    samples = [Sample(id=i + 1, input=c["id"], metadata={"case": c["id"], "family": c["family"]})
               for i, c in enumerate(CASES)]
    return Task(dataset=MemoryDataset(samples, name="spatial_room_dev"),
                solver=offline(solver), scorer=deterministic(),
                metadata={"route": "HX-SPATIAL-UI-1220", "html_digest": html_digest()})
