// Stripped-down zero-WebGL CPU-only World Tree + First-Person 2.5D / 2D Step-Grid / Top-Down app.
// No Three.js, no GLBs, no MediaPipe; runs directly in any laptop browser with zero GPU.

import {createFallback2DStage} from './stage2d.js'
import {createRoom, BLOCKS, walk, look} from './room.js'
import {templeSite} from './plans.js'
import {nextTheme, normalizeTheme, readSavedTheme, saveTheme} from './themes.js'
import {GODS, PANTHEON_ROSTER} from '../../../scaffold/interface/genesis/arena/roster.mjs'
import {VIEW_LABELS, normalizeViewMode, effectiveViewYaw, fp2dStepSpec, fp2dBaseY, pickFp2DBlock} from './fp25d-renderer.js'

import {TRACK_A_STYLES} from '../../../scaffold/interface/genesis/genie/pantheon-world.mjs'
const SAVE_KEY = 'hexgenie-world-lite-v1'
const MINI_THREE = {
  Color: class { constructor(v) { this.value = v } },
  PerspectiveCamera: class { constructor(fov, aspect, near, far) { Object.assign(this, {fov, aspect, near, far}) } updateProjectionMatrix() {} },
}
const $ = id => document.getElementById(id)
const colourOf = god => `hsl(${Math.round(GODS.indexOf(god) * 137.5 % 360)}, 62%, 62%)`
const nameOf = god => PANTHEON_ROSTER[god]?.name || god

function loadSavedRoom() {
  try {
    const raw = localStorage.getItem(SAVE_KEY)
    return raw ? JSON.parse(raw) : null
  } catch { return null }
}

function readCoordinatorMeta() {
  try {
    if (location.protocol !== 'http:' || !['127.0.0.1', 'localhost', '::1', '[::1]'].includes(location.hostname)) return null
    const el = document.querySelector('meta[name="hg-coordinator"]')
    if (!el) return null
    const parsed = JSON.parse(el.getAttribute('content') || '')
    return parsed?.baseUrl && parsed?.token ? parsed : null
  } catch { return null }
}

function startLite() {
  const canvas = $('view')
  const qs = new URLSearchParams(location.search)
  const initialViewMode = normalizeViewMode(qs.get('mode'))
  const stage = createFallback2DStage({canvas, THREE: MINI_THREE, initialViewMode, onFrame: stepFrame})
  const room = createRoom(loadSavedRoom())
  const undoStack = []
  let theme = readSavedTheme(globalThis.localStorage)
  document.body.dataset.theme = theme
  let level = 'base', realmGod = 'genie', isNight = false, buildMode = false
  let yaw = room.player?.yaw ?? 0, pitch = 0
  const player = {x: room.player?.x ?? 31.5, y: room.player?.y ?? 4, z: room.player?.z ?? 42.5}
  const keys = new Set()
  let jobs = [
    {id: 'demo-1', god: 'golem', title: 'Forge Lantern Post', state: 'running', progress: 0.45},
    {id: 'demo-2', god: 'zeus', title: 'Balance Canopy Links', state: 'queued', progress: 0.1},
    {id: 'demo-3', god: 'genie', title: 'Ready for local task', state: 'done', progress: 1},
  ]
  const bots = [
    {id: 1, state: 'WORK', moving: false, job: jobs[0], x: 35.5, z: 38.5, yaw: 0.5},
    {id: 2, state: 'FETCH', moving: true, job: jobs[1], x: 27.5, z: 38.5, yaw: -0.6},
  ]
  const foes = []
  const meta = readCoordinatorMeta()
  if (!room.lists.temples.length) {
    for (const g of ['genie', 'zeus', 'golem']) {
      const s = templeSite(g)
      try { room.run({cmd: 'temple.open', god: g, x: s.x + 0.5, z: s.z + 0.5}) } catch {}
    }
  }
  if (!room.lists.things.length) {
    try { room.run({cmd: 'thing.put', id: 'start-lamp', item: 'lamp', seed: 1, detail: 'draft', x: 31.5, y: 4, z: 36.5, yaw: 0}) } catch {}
  }

  function say(msg) {
    const el = $('status')
    if (el) el.textContent = msg
  }

  function save() {
    try {
      room.player = {x: player.x, y: player.y, z: player.z, yaw}
      localStorage.setItem(SAVE_KEY, JSON.stringify(room.state()))
    } catch {}
  }

  function syncSnapshot() {
    stage.set2dSnapshot({
      level,
      realmGod,
      theme,
      isNight,
      room,
      player,
      yaw,
      pitch,
      bots,
      foes,
      jobs,
      gods: GODS.map(g => ({
        id: g,
        name: nameOf(g),
        colour: colourOf(g),
        working: jobs.some(j => j.god === g && j.state === 'running'),
        busy: jobs.some(j => j.god === g && (j.state === 'running' || j.state === 'queued')),
      })),
    })
  }

  function updateHud() {
    const vBtn = $('btn-view')
    if (vBtn) vBtn.textContent = `View: ${VIEW_LABELS[stage.viewMode]} [O]`
    const bBtn = $('btn-build')
    if (bBtn) bBtn.setAttribute('aria-pressed', String(buildMode))
    document.querySelectorAll('[data-level]').forEach(btn => {
      btn.setAttribute('aria-pressed', String(btn.dataset.level === level))
    })
    const nBtn = $('btn-night')
    if (nBtn) nBtn.textContent = isNight ? 'Moon [J]' : 'Sun [J]'
  }

  function setLevel(next, god = realmGod) {
    level = next
    if (god) realmGod = god
    syncSnapshot()
    stage.draw()
    updateHud()
    say(next === 'tree' ? 'World Tree (2D ASCII): click a god to inspect their realm.' :
      next === 'realm' ? `${nameOf(realmGod)} Realm: click a job card.` :
        `${VIEW_LABELS[stage.viewMode]} mode: WASD/Arrows move, O switches view, E inspects, Q casts.`)
  }

  function cycleView() {
    const next = stage.cycleViewMode()
    syncSnapshot()
    stage.draw()
    updateHud()
    say(`Switched to ${VIEW_LABELS[next]}.`)
  }

  function stepFrame(dt) {
    if (level !== 'base') return
    if (stage.viewMode === 'fp2d') return
    const k = code => (keys.has(code) ? 1 : 0)
    const turn = (k('ArrowLeft') - k('ArrowRight')) * dt * 2.1
    if (turn) yaw += turn
    const ahead = k('KeyW') + k('ArrowUp') - k('KeyS') - k('ArrowDown')
    const strafe = k('KeyD') - k('KeyA')
    if (ahead || strafe) {
      const fx = -Math.sin(yaw), fz = -Math.cos(yaw)
      const rx = -fz, rz = fx
      const len = Math.max(1, Math.hypot(ahead, strafe))
      const spd = 5.2
      const vel = {x: (fx * ahead + rx * strafe) / len * spd, y: 0, z: (fz * ahead + rz * strafe) / len * spd}
      walk(room, player, vel, dt)
    }
    syncSnapshot()
  }

  function doInteract() {
    if (level !== 'base') return
    syncSnapshot()
    const hit = stage.pickCenterEntity()
    if (!hit) return say('Nothing in front of you.')
    if (hit.kind === 'temple') return setLevel('realm', hit.god)
    say(`${hit.name} (${hit.dist.toFixed(1)}m): ${hit.state || hit.kind}.`)
  }

  function doAction(kind) {
    if (level !== 'base') return
    if (kind === 'build' && buildMode) {
      let bx, bz, by = fp2dBaseY(player)
      if (stage.viewMode === 'fp2d') {
        const hit = pickFp2DBlock(room, player, yaw, 2)
        if (hit) {
          if (hit.x < 1 || hit.x > 62 || hit.z < 1 || hit.z > 62) return say('Blocked by boundary wall.')
          bx = hit.x; by = hit.y; bz = hit.z
        } else {
          const spec = fp2dStepSpec(player, yaw)
          bx = Math.max(1, Math.min(62, spec.bx + spec.sfx * 2))
          bz = Math.max(1, Math.min(62, spec.bz + spec.sfz * 2))
          by = spec.baseY
          if (bx === spec.bx && bz === spec.bz) return say('No unobstructed build cell.')
        }
      } else {
        const aimYaw = effectiveViewYaw(yaw, stage.viewMode)
        const hit = look(room, {x: player.x, y: (Number.isFinite(player.y) ? player.y : 4) + 1.5, z: player.z}, {x: -Math.sin(aimYaw), y: 0, z: -Math.cos(aimYaw)}, 2.5)
        if (hit && hit.x >= 1 && hit.x <= 62 && hit.z >= 1 && hit.z <= 62) { bx = hit.x; by = hit.y; bz = hit.z }
        else {
          bx = Math.max(1, Math.min(62, Math.floor(player.x - Math.sin(aimYaw) * 2)))
          bz = Math.max(1, Math.min(62, Math.floor(player.z - Math.cos(aimYaw) * 2)))
        }
      }
      const cur = room.blocks[(by * 64 + bz) * 64 + bx]
      const res = room.run({cmd: 'block.set', x: bx, y: by, z: bz, block: cur ? null : BLOCKS[9].id})
      if (res.undo) undoStack.push(res.undo)
      stage.invalidate?.()
      save()
      stage.triggerAction('build')
      syncSnapshot()
      stage.draw()
      return say(cur ? `Cleared block (${bx},${by},${bz}).` : `Placed gold block (${bx},${by},${bz}).`)
    }
    stage.triggerAction(kind, {duration: kind === 'cast' ? 0.55 : 0.42})
    syncSnapshot()
    stage.draw()
    const hit = stage.pickCenterEntity()
    say(kind === 'cast' ? (hit ? `Cast spell toward ${hit.name}!` : 'Cast spell bolt!') :
      kind === 'guard' ? 'Guard raised.' :
        hit ? `Struck ${hit.name}!` : 'Punched air.')
  }

  function handleStep(dir, fineTurn = false) {
    if (level !== 'base') return
    if (stage.viewMode === 'fp2d') {
      const res = stage.stepGrid(dir, {fineTurn})
      player.x = res.x; player.z = res.z; yaw = res.yaw
      if (res.blocked) say('Blocked by wall.')
      save()
      syncSnapshot()
      stage.draw()
      return
    }
    if (dir === 'turnLeft') yaw += Math.PI / 6
    else if (dir === 'turnRight') yaw -= Math.PI / 6
    else {
      const fx = -Math.sin(yaw), fz = -Math.cos(yaw), rx = -fz, rz = fx
      const v = dir === 'forward' ? {x: fx * 5, y: 0, z: fz * 5} :
        dir === 'back' ? {x: -fx * 5, y: 0, z: -fz * 5} :
          dir === 'left' ? {x: -rx * 5, y: 0, z: -rz * 5} : {x: rx * 5, y: 0, z: rz * 5}
      walk(room, player, v, 0.25)
    }
    save()
    syncSnapshot()
    stage.draw()
  }

  function undo() {
    const cmd = undoStack.pop()
    if (!cmd) return say('Nothing to undo.')
    try { room.run(cmd); stage.invalidate?.(); save(); syncSnapshot(); stage.draw(); say('Undone.') } catch (e) { say(e.message) }
  }

  function applyLiveTasks(list) {
    jobs = list.slice(0, 10).map((t, i) => {
      const sum = t.summary || {}
      const done = t.run?.state === 'done' || sum.state === 'completed'
      const progress = done ? 1
        : (typeof sum.progress === 'number' && Number.isFinite(sum.progress)) ? Math.max(0, Math.min(1, sum.progress))
          : (t.run?.total > 0) ? Math.max(0, Math.min(1, Number(t.run.done || 0) / t.run.total))
            : null
      const state = done ? 'done' : (t.run?.state === 'running' || sum.state === 'active') ? 'running' : (sum.state === 'stopped' || sum.state === 'rejected') ? 'cancelled' : 'queued'
      return {id: t.id || `task-${i}`, god: GODS[i % GODS.length], title: t.goal || t.title || t.id, state, progress}
    })
    bots.forEach((b, i) => {
      const liveJob = jobs[i] || null
      b.job = liveJob
      b.state = liveJob ? (liveJob.state === 'running' ? 'WORK' : liveJob.state === 'done' ? 'IDLE' : 'FETCH') : 'IDLE'
      b.moving = Boolean(liveJob && liveJob.state === 'queued')
    })
  }

  // Optional loopback Coordinator job sync when served via /world-lite (dormant on file://).
  if (meta) {
    fetch(meta.baseUrl + '/api/tasks', {headers: {'X-HG-Token': meta.token}, cache: 'no-store'})
      .then(r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json() })
      .then(data => {
        if (!Array.isArray(data?.tasks)) throw new Error('Invalid tasks payload')
        applyLiveTasks(data.tasks)
        syncSnapshot()
        stage.draw()
        if (!data.tasks.length) say('Connected to PC Coordinator: no active tasks.')
      })
      .catch(() => {
        applyLiveTasks([])
        syncSnapshot()
        stage.draw()
        say('PC Coordinator disconnected: live tasks unavailable.')
      })
  }

  // Keyboard bindings
  addEventListener('keydown', e => {
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target?.tagName || '')) return
    const k = e.code
    if (k === 'KeyT') return setLevel('tree')
    if (k === 'KeyN') return setLevel('realm', realmGod)
    if (k === 'KeyH') return setLevel('base')
    if (k === 'KeyO') return cycleView()
    if (k === 'KeyV') { theme = nextTheme(theme); saveTheme(globalThis.localStorage, theme); document.body.dataset.theme = theme; syncSnapshot(); stage.draw(); return say(`Theme: ${theme}`) }
    if (k === 'KeyJ') { isNight = !isNight; updateHud(); syncSnapshot(); stage.draw(); return say(isNight ? 'Night sky' : 'Day sky') }
    if (k === 'KeyE') return doInteract()
    if (k === 'KeyQ') return doAction('cast')
    if (k === 'KeyC') return doAction('punch')
    if (k === 'KeyF') { if (!e.repeat) { stage.triggerAction('guard', {hold: true, duration: 0}); syncSnapshot(); stage.draw(); say('Guard raised.') } return }
    if (k === 'KeyB') { buildMode = !buildMode; updateHud(); return say(buildMode ? 'Build mode on (Click/Space toggles block).' : 'Build mode off.') }
    if (k === 'KeyU') return undo()
    if (k === 'Space' && buildMode && level === 'base') { e.preventDefault(); return doAction('build') }
    if (level === 'base' && stage.viewMode === 'fp2d') {
      const m = {KeyW: 'forward', ArrowUp: 'forward', KeyS: 'back', ArrowDown: 'back', KeyA: 'left', KeyD: 'right', ArrowLeft: 'turnLeft', ArrowRight: 'turnRight'}
      if (m[k]) { e.preventDefault(); handleStep(m[k], e.shiftKey); return }
    }
    if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Space'].includes(k)) e.preventDefault()
    keys.add(k)
  })
  addEventListener('keyup', e => {
    keys.delete(e.code)
    if (e.code === 'KeyF') { stage.clearAction?.('guard'); syncSnapshot(); stage.draw() }
  })
  addEventListener('blur', () => { keys.clear(); stage.clearAction?.('guard') })

  // Pointer drag / tap without pointer lock
  let drag = null
  canvas.addEventListener('pointerdown', e => { drag = {id: e.pointerId, x: e.clientX, y: e.clientY, far: 0}; canvas.setPointerCapture?.(e.pointerId) })
  canvas.addEventListener('pointermove', e => {
    if (!drag || drag.id !== e.pointerId) return
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y
    drag.x = e.clientX; drag.y = e.clientY; drag.far += Math.hypot(dx, dy)
    if (level === 'base') {
      yaw -= dx * 0.006
      pitch = Math.max(-0.45, Math.min(0.45, pitch - dy * 0.004))
      syncSnapshot()
    }
  })
  canvas.addEventListener('pointerup', e => {
    const d = drag; drag = null
    if (!d || d.far > 8) return
    if (level === 'tree') {
      const g = stage.pick2d(e.clientX, e.clientY)
      if (g) setLevel('realm', g)
    } else if (level === 'realm') {
      const j = stage.pick2dRealm(e.clientX, e.clientY)
      if (j) {
        const pct = (typeof j.progress === 'number' && Number.isFinite(j.progress)) ? `(${Math.round(j.progress * 100)}%)` : '(progress unknown)'
        say(`${j.title}: ${j.state} ${pct}`)
      }
    } else {
      const p = stage.pick2dBase(e.clientX, e.clientY)
      if (p?.kind === 'toggleView') cycleView()
      else doAction(buildMode ? 'build' : 'punch')
    }
  })

  // Wire HUD buttons
  document.querySelectorAll('[data-level]').forEach(btn => btn.addEventListener('click', () => setLevel(btn.dataset.level)))
  $('btn-view')?.addEventListener('click', cycleView)
  $('btn-theme')?.addEventListener('click', () => { theme = nextTheme(theme); saveTheme(globalThis.localStorage, theme); document.body.dataset.theme = theme; syncSnapshot(); stage.draw() })
  $('btn-night')?.addEventListener('click', () => { isNight = !isNight; updateHud(); syncSnapshot(); stage.draw() })
  $('btn-punch')?.addEventListener('click', () => doAction('punch'))
  $('btn-cast')?.addEventListener('click', () => doAction('cast'))
  $('btn-build')?.addEventListener('click', () => { buildMode = !buildMode; updateHud() })
  $('btn-undo')?.addEventListener('click', undo)
  document.querySelectorAll('[data-step]').forEach(btn => btn.addEventListener('click', () => handleStep(btn.dataset.step)))

  syncSnapshot()
  updateHud()
  const styles = document.createElement('select')
  styles.setAttribute('aria-label', 'World style (Track A)')
  styles.add(new Option('World style', 'default'))
  for (const style of TRACK_A_STYLES) styles.add(new Option(style.name, style.id))
  styles.onchange = () => { stage.post.setLook({id: styles.value}); stage.draw() }
  $('hud').append(styles)
  stage.start()
  say(`${VIEW_LABELS[stage.viewMode]} ready: zero WebGL, CPU-only Canvas2D.`)
  globalThis.liteDev = {stage, room, player, bots, get jobs() { return jobs }, get yaw() { return yaw }, get level() { return level }, setYaw(y) { yaw = Number(y) || 0; syncSnapshot(); stage.draw() }, setLevel, cycleView, doAction, handleStep}
  globalThis.ready = true
}

startLite()
