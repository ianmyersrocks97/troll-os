// Horror Haunt Basement HUD (RecHudOverlay.cs chrome + gameplay actions + Shop +
// ID Card modal + Run End Recap + collapsible F8 Visual Playtest Lab).
// Enforces >= 4.5:1 contrast on safety controls, <= 1 Hz REC dot blink, opaque ALL-STOP,
// KidMode safety clamps, and zero em-dashes in UI copy.

import {createHauntBadgeViewer, HAIR_COLORS, SKIN_TONES, HAIR_STYLES} from './haunt-badge-view.js'
import {BASEMENT_NODES} from './roguelite-director.js'
import {BASEMENT_BOUNDS, VISUAL_FEATURE_IDS} from './haunt-data.js'

const MAP_EDGES = Object.freeze([
  ['hall', 'hall-fork'],
  ['hall-fork', 'tribute-door'],
  ['hall-fork', 'spine'],
  ['spine', 'corner-a'],
  ['spine', 'corner-b'],
  ['spine', 'mouth'],
  ['tribute-door', 'mouth'],
])

function el(tag, className, text) {
  const n = document.createElement(tag)
  if (className) n.className = className
  if (text !== undefined) n.textContent = text
  return n
}

export function createBasementHud({
  host = document.body,
  imports,
  director,
  basement,
  is2D = false,
  onReplayIntro,
  onExit,
  onToast,
  onOverlayToggle,
} = {}) {
  const root = el('div', 'hh-hud')
  root.hidden = true

  // ---- 2D fallback backdrop map (replaces World Tree behind HUD in 2D mode)
  let mapCanvas = null
  let mapCtx = null
  if (is2D) {
    mapCanvas = el('canvas', 'hh-2d-map')
    mapCanvas.hidden = true
    mapCanvas.setAttribute('aria-label', 'Horror Haunt Basement 2D Floor Map')
    host.append(mapCanvas)
    mapCtx = mapCanvas.getContext('2d')
  }

  // ---- Persistent floating ALL-STOP button above EVERY modal and cinematic (z-index 35)
  const floatStopBtn = el('button', 'hh-btn hh-btn-stop hh-floating-stop', 'ALL-STOP (F9)')
  floatStopBtn.type = 'button'
  floatStopBtn.hidden = true
  host.append(floatStopBtn)

  let lastBagSig = ''
  let lastCtxSig = ''
  let lastOverlayOpen = false
  let active = false

  function notifyOverlay() {
    const anyOpen = !lab.hidden || !cardModal.hidden || !shopPanel.hidden || !recapModal.hidden
    if (anyOpen !== lastOverlayOpen) {
      lastOverlayOpen = anyOpen
      onOverlayToggle?.(anyOpen)
    }
  }

  // ---- Top REC Chrome (RecHudOverlay.cs)
  const recBar = el('div', 'hh-rec-bar')
  const recLeft = el('div', 'hh-rec-left')
  const recDot = el('span', 'hh-rec-dot')
  const recWord = el('span', 'hh-rec-word', 'REC')
  const timecode = el('span', 'hh-rec-time', '00:00:00:00')
  const modeTag = el('span', 'hh-rec-mode', 'NIGHT')
  const battTag = el('span', 'hh-rec-batt', 'BAT 100%')
  recLeft.append(recDot, recWord, timecode, modeTag, battTag)

  const recRight = el('div', 'hh-rec-right')
  const labToggleBtn = el('button', 'hh-btn', 'Playtest Lab (F8)')
  labToggleBtn.type = 'button'
  const cardBtn = el('button', 'hh-btn', 'ID Card (I)')
  cardBtn.type = 'button'
  const exitBtn = el('button', 'hh-btn', 'Exit to Home')
  exitBtn.type = 'button'
  recRight.append(labToggleBtn, cardBtn, exitBtn)
  recBar.append(recLeft, recRight)

  // ---- Top safety banner mounted directly on host so it shows above intro cinematic too
  const stopBanner = el('div', 'hh-stop-banner')
  stopBanner.hidden = true
  stopBanner.setAttribute('role', 'alert')
  stopBanner.append(el('strong', '', 'ALL-STOP ACTIVE'), el('span', '', 'All motion, timers, shaders, and debris are frozen.'))
  host.append(stopBanner)

  // ---- Encounter & Vitals panel
  const stats = el('div', 'hh-stats')
  const hauntLine = el('div', 'hh-haunt-title')
  const phaseLine = el('div', 'hh-phase-line')
  const objLine = el('div', 'hh-obj-line')
  const vitalsLine = el('div', 'hh-vitals')
  const mazeLine = el('div', 'hh-allies')
  const attackersLine = el('div', 'hh-allies')
  attackersLine.hidden = true
  const alliesLine = el('div', 'hh-allies')
  alliesLine.hidden = true
  const fxLine = el('div', 'hh-fx-row')
  const noteBox = el('div', 'hh-notes')
  stats.append(hauntLine, phaseLine, objLine, vitalsLine, mazeLine, attackersLine, alliesLine, fxLine, noteBox)

  // ---- Top-down Procedural Maze Minimap Overlay (toggle with M, F8 Lab, or window.hauntDebug.toggleMinimap)
  const minimapCanvas = el('canvas', 'hh-minimap')
  minimapCanvas.width = 240
  minimapCanvas.height = 240
  minimapCanvas.hidden = true
  minimapCanvas.setAttribute('aria-label', 'Procedural Maze Minimap')
  host.append(minimapCanvas)
  const minimapCtx = minimapCanvas.getContext('2d')

  // ---- Bottom Action Hotbar (with snapshot-driven contextual objective actions)
  const bottom = el('div', 'hh-bottom')
  const ctxRow = el('div', 'hh-ctx-row')
  const bagRow = el('div', 'hh-bag-row')
  const actRow = el('div', 'hh-act-row')
  const mkAct = (label, handler, cls = 'hh-btn') => {
    const b = el('button', cls, label)
    b.type = 'button'
    b.onclick = handler
    return b
  }
  const startR1Btn = mkAct('Start Round 1', () => {
    const r = director.quickStartRound()
    if (!r.ok) onToast?.(r.error?.message || 'Could not start round')
    refresh()
  }, 'hh-btn hh-btn-primary')
  const strikeBtn = mkAct('Strike (LMB)', () => { director.strike(); basement.triggerDebris(activeHitReaction()); refresh() })
  const sidestepBtn = mkAct('Sidestep (Space)', () => { basement.sidestep('left'); director.sidestep('left'); refresh() })
  const useBtn = mkAct('Interact (E)', () => { director.interactObjective(); refresh() })
  const shoutBtn = mkAct('Belief Shout (Q)', () => { const r = director.bagSay(); if (!r.ok) onToast?.(r.error?.message || 'Shout not ready'); refresh() })
  const jobBtn = mkAct('Job Power (R)', () => { const r = director.bagJob(); if (!r.ok) onToast?.(r.error?.message || 'Power not ready'); refresh() })
  const shopBtn = mkAct('Breather Shop', () => toggleShop(), 'hh-btn')
  actRow.append(startR1Btn, useBtn, strikeBtn, sidestepBtn, shoutBtn, jobBtn, shopBtn)
  bottom.append(ctxRow, bagRow, actRow)

  // ---- Breather Shop Panel
  const shopPanel = el('div', 'hh-modal-card hh-shop-panel')
  shopPanel.hidden = true
  const shopHead = el('div', 'hh-modal-head')
  const shopTitle = el('h3', '', 'Breather Shop')
  const shopClose = mkAct('Close', () => { shopPanel.hidden = true; notifyOverlay() })
  shopHead.append(shopTitle, shopClose)
  const shopCoins = el('p', 'hh-cine-meta')
  const shopList = el('div', 'hh-shop-list')
  const skipBreatherBtn = mkAct('Skip Breather', () => { director.skipBreather(); shopPanel.hidden = true; notifyOverlay(); refresh() }, 'hh-btn hh-btn-primary')
  shopPanel.append(shopHead, shopCoins, shopList, skipBreatherBtn)

  // ---- ID Card Modal (exact 3D Hanging ID Card)
  const cardModal = el('div', 'hh-card-modal')
  cardModal.hidden = true
  const cardSheet = el('div', 'hh-card-sheet')
  const cardHead = el('div', 'hh-modal-head')
  cardHead.append(el('h3', '', 'Official Horror Haunt ID Card'), mkAct('Close (I)', () => closeCardModal()))
  const cardHost = el('div', 'hh-card-host')
  cardSheet.append(cardHead, cardHost)
  cardModal.append(cardSheet)
  let cardViewer = null

  function toggleCardModal() {
    if (!cardModal.hidden) { closeCardModal(); return }
    cardModal.hidden = false
    if (!cardViewer) {
      cardViewer = createHauntBadgeViewer({
        container: cardHost,
        imports,
        card: director.card,
        showControls: true,
        onCardChange: next => { director.setCard(next); syncLabFields(); refresh() },
      })
    } else {
      cardViewer.setCard(director.card)
      cardViewer.resize()
    }
    cardViewer.setPaused?.(Boolean(director.getState().allStopped))
    notifyOverlay()
  }
  function closeCardModal() {
    cardModal.hidden = true
    cardViewer?.dispose()
    cardViewer = null
    notifyOverlay()
  }

  // ---- Run End Recap Modal
  const recapModal = el('div', 'hh-modal-card hh-recap-panel')
  recapModal.hidden = true
  const recapTitle = el('h3', '')
  const recapBody = el('div', '')
  const recapActs = el('div', 'hh-act-row')
  recapActs.append(
    mkAct('Next Floor', () => { recapModal.hidden = true; notifyOverlay(); director.nextFloor(); refresh() }, 'hh-btn hh-btn-primary'),
    mkAct('Reset Same Haunt', () => { recapModal.hidden = true; notifyOverlay(); director.resetRun(); refresh() }),
    mkAct('Exit to Home', () => { recapModal.hidden = true; notifyOverlay(); onExit?.() }),
  )
  recapModal.append(recapTitle, recapBody, recapActs)

  // ---- Collapsible Visual Playtest Lab (F8)
  const lab = el('aside', 'hh-lab')
  lab.hidden = true
  const labHead = el('div', 'hh-modal-head')
  labHead.append(el('h3', '', 'Visual Playtest Lab (F8)'), mkAct('Hide', () => { lab.hidden = true; notifyOverlay() }))

  const presets = imports?.stylePresets?.presets || []
  const presetSel = el('select', 'hh-select')
  presetSel.setAttribute('aria-label', 'HauntStyle preset')
  function rebuildPresetOptions() {
    const kid = Boolean(director.getState().kidMode)
    const cur = basement.bodycam?.getPresetId?.() || 'default'
    presetSel.replaceChildren()
    const defOpt = document.createElement('option')
    defOpt.value = 'default'
    defOpt.textContent = 'Default (Bodycam Dark)'
    defOpt.selected = cur === 'default'
    presetSel.append(defOpt)
    for (const p of presets) {
      const opt = document.createElement('option')
      opt.value = p.presetId
      opt.textContent = `${p.label || p.presetId}${p.kidSafe ? ' [Kid]' : ' [Adult]'}`
      opt.disabled = kid && !p.kidSafe
      opt.selected = cur === p.presetId
      presetSel.append(opt)
    }
  }
  presetSel.onchange = () => {
    const ok = basement.bodycam?.setPreset(presetSel.value)
    if (!ok) {
      onToast?.('That preset is disabled in KidMode.')
      rebuildPresetOptions()
    } else {
      basement.syncState(director.getState())
    }
    presetSel.blur()
  }

  const kidCheck = document.createElement('input')
  kidCheck.type = 'checkbox'
  kidCheck.onchange = () => {
    director.nightKid(kidCheck.checked)
    basement.bodycam?.setKidMode(kidCheck.checked)
    rebuildPresetOptions()
    basement.syncState(director.getState())
    refresh()
  }

  const grainCheck = document.createElement('input')
  grainCheck.type = 'checkbox'
  grainCheck.checked = true
  grainCheck.onchange = () => {
    basement.bodycam?.setGrainEnabled(grainCheck.checked)
  }

  const hauntSel = el('select', 'hh-select')
  hauntSel.setAttribute('aria-label', 'Select Horror Haunt')
  const autoOpt = document.createElement('option')
  autoOpt.value = 'auto'; autoOpt.textContent = 'Auto (pickHaunt)'
  hauntSel.append(autoOpt)
  for (const id of imports?.hauntIds || []) {
    const opt = document.createElement('option')
    opt.value = id
    opt.textContent = imports?.bagData?.haunts?.[id]?.name || id
    hauntSel.append(opt)
  }
  hauntSel.onchange = () => {
    director.startRun({hauntType: hauntSel.value})
    basement.resetPlayerPose()
    basement.syncState(director.getState())
    refresh()
    hauntSel.blur()
  }

  const nameInput = document.createElement('input')
  nameInput.type = 'text'
  nameInput.className = 'hh-input'
  nameInput.maxLength = 24
  nameInput.onchange = () => { director.setCard({name: nameInput.value.trim() || 'Hunter'}); cardViewer?.setCard(director.card); refresh() }

  const beliefSel = el('select', 'hh-select')
  beliefSel.setAttribute('aria-label', 'Belief identity')
  for (const b of imports?.rosterMeta?.beliefs || []) {
    const opt = document.createElement('option')
    opt.value = b.id; opt.textContent = `${b.id}: ${b.name}`
    beliefSel.append(opt)
  }
  beliefSel.onchange = () => { director.setCard({beliefId: beliefSel.value}); cardViewer?.setCard(director.card); refresh() }

  const profSel = el('select', 'hh-select')
  profSel.setAttribute('aria-label', 'Profession identity')
  for (const p of imports?.rosterMeta?.professions || []) {
    const opt = document.createElement('option')
    opt.value = p.id; opt.textContent = `${p.id}: ${p.name}`
    profSel.append(opt)
  }
  profSel.onchange = () => { director.setCard({professionId: profSel.value}); cardViewer?.setCard(director.card); refresh() }

  const clipSel = el('select', 'hh-select')
  clipSel.setAttribute('aria-label', 'ID card carabiner clip')
  for (const c of imports?.badgeClips || []) {
    const opt = document.createElement('option')
    opt.value = String(c.n); opt.textContent = `${c.n}. ${c.name}`
    clipSel.append(opt)
  }
  clipSel.onchange = () => { director.setCard({clipN: Number(clipSel.value)}); cardViewer?.setCard(director.card) }

  const headInput = document.createElement('input')
  headInput.type = 'number'
  headInput.className = 'hh-input'
  headInput.min = '1'
  headInput.max = '67'
  headInput.setAttribute('aria-label', 'Card head index')
  headInput.onchange = () => {
    const idx = Math.max(0, Math.min(66, (Number(headInput.value) || 1) - 1))
    director.setCard({headIndex: idx}); cardViewer?.setCard(director.card); refresh()
  }

  const hairColSel = el('select', 'hh-select')
  hairColSel.setAttribute('aria-label', 'Hair color')
  HAIR_COLORS.forEach((hc, i) => {
    const opt = document.createElement('option')
    opt.value = String(i); opt.textContent = hc.name
    hairColSel.append(opt)
  })
  hairColSel.onchange = () => { director.setCard({hairColorIndex: Number(hairColSel.value)}); cardViewer?.setCard(director.card) }

  const skinSel = el('select', 'hh-select')
  skinSel.setAttribute('aria-label', 'Skin tone')
  SKIN_TONES.forEach((st, i) => {
    const opt = document.createElement('option')
    opt.value = String(i); opt.textContent = st.name
    skinSel.append(opt)
  })
  skinSel.onchange = () => { director.setCard({skinIndex: Number(skinSel.value)}); cardViewer?.setCard(director.card) }

  const hairStyleSel = el('select', 'hh-select')
  hairStyleSel.setAttribute('aria-label', 'Hair style')
  HAIR_STYLES.forEach((hs, i) => {
    const opt = document.createElement('option')
    opt.value = String(i); opt.textContent = hs
    hairStyleSel.append(opt)
  })
  hairStyleSel.onchange = () => { director.setCard({faceStyle: Number(hairStyleSel.value)}); cardViewer?.setCard(director.card) }

  function mkLabel(text, ctrl) {
    const l = el('label', 'hh-field')
    l.append(el('span', '', text), ctrl)
    return l
  }

  const fxBtns = el('div', 'hh-lab-btns')
  fxBtns.append(
    mkAct('Chroma', () => basement.bodycam?.pulseChroma(0.65)),
    mkAct('Frost', () => basement.bodycam?.pulseFrost(0.85)),
    mkAct('Sputter', () => basement.bodycam?.pulseSputter(0.35)),
    mkAct('Dropout', () => basement.bodycam?.pulseDropout(0.75)),
    mkAct('Debris', () => basement.triggerDebris(activeHitReaction())),
  )

  const utilBtns = el('div', 'hh-lab-btns')
  utilBtns.append(
    mkAct('Quick R1', () => { director.quickStartRound(); refresh() }, 'hh-btn hh-btn-primary'),
    mkAct('Reset Run', () => { director.resetRun(); basement.resetPlayerPose(); refresh() }),
    mkAct('Replay Intro', () => { lab.hidden = true; onReplayIntro?.() }),
  )

  // Placed strictly after kidCheck/grainCheck so KidMode remains .hh-lab's first checkbox
  const FEATURE_LABELS = {
    greebling: '1. Hardware Greebling',
    displacement: '2. Displacement Maps',
    anisotropic: '3. Anisotropic Metal',
    instancedDebris: '4. Instanced Debris',
    atmosphericScattering: '5. Atmospheric Scatter',
    hdriSkybox: '6. Storm HDRI Skybox',
    subsurfaceScattering: '7. Subsurface Scatter',
    volumetricShafts: '8. Volumetric Shafts',
    hdrBloom: '9. HDR Bloom',
    voronoiFracture: '10. Voronoi Fracture',
    motionBlur: '11. Motion Blur',
    acesToneMapping: '12. ACES Tone Mapping',
    planarReflections: '13. Planar Reflections',
    volumetricFog: '14. Volumetric Fog',
    gpuParticles: '15. GPU Particles',
    cinematicCamera: '16. Cinematic Camera',
  }
  const featureChecks = new Map()
  const featureRows = []
  for (const id of VISUAL_FEATURE_IDS) {
    const cb = document.createElement('input')
    cb.type = 'checkbox'
    cb.checked = Boolean(basement.getVisualFeatures?.()?.[id] ?? true)
    cb.onchange = () => {
      basement.setVisualFeature?.(id, cb.checked)
      updatePerfReadout()
    }
    featureChecks.set(id, cb)
    featureRows.push(mkLabel(FEATURE_LABELS[id] || id, cb))
  }
  const visualBtns = el('div', 'hh-lab-btns')
  visualBtns.append(
    mkAct('All On', () => { basement.setAllVisualFeatures?.(true); syncFeatureChecks(); updatePerfReadout() }, 'hh-btn hh-btn-primary'),
    mkAct('All Off', () => { basement.setAllVisualFeatures?.(false); syncFeatureChecks(); updatePerfReadout() }),
    mkAct('Shatter', () => { basement.fractureAll?.(); updatePerfReadout() }),
    mkAct('Restore', () => { basement.resetFractures?.(); updatePerfReadout() }),
  )
  const mazeBtns = el('div', 'hh-lab-btns')
  mazeBtns.append(
    mkAct('Unseal Rnd', () => { basement.startMazeRound?.(); refresh(); drawMinimap() }, 'hh-btn hh-btn-primary'),
    mkAct('Advance Rnd', () => { basement.advanceRound?.(); setMinimapOpen(true); refresh() }),
    mkAct('Minimap (M)', () => setMinimapOpen(minimapCanvas.hidden)),
  )
  function syncFeatureChecks() {
    const feats = basement.getVisualFeatures?.() || {}
    for (const [id, cb] of featureChecks) cb.checked = Boolean(feats[id])
  }
  const perfReadout = el('div', 'hh-note', 'Calls: - | Tris: - | FPS: -')
  function updatePerfReadout() {
    if (lab.hidden || !basement.getVisualMetrics) return
    const m = basement.getVisualMetrics()
    perfReadout.textContent = `Calls: ${m.calls} | Tris: ${Math.round(m.triangles)} | FPS: ${Math.round(m.fps || 0)}`
  }

  lab.append(
    labHead,
    mkLabel('HauntStyle Preset (18 + Default)', presetSel),
    mkLabel('KidMode Safety Floor', kidCheck),
    mkLabel('Grain & Distortion', grainCheck),
    mkLabel('Haunt Encounter (34)', hauntSel),
    el('div', 'hh-lab-sep', 'ID Card Identity'),
    mkLabel('Agent Name', nameInput),
    mkLabel('Belief (26)', beliefSel),
    mkLabel('Profession (105)', profSel),
    mkLabel('Head (1 to 67)', headInput),
    mkLabel('Hair Color', hairColSel),
    mkLabel('Skin Tone', skinSel),
    mkLabel('Hair Style', hairStyleSel),
    mkLabel('Carabiner Clip (30)', clipSel),
    el('div', 'hh-lab-sep', 'Test FX & Controls'),
    fxBtns,
    utilBtns,
    el('div', 'hh-lab-sep', 'Visual Fidelity (16/16)'),
    perfReadout,
    visualBtns,
    el('div', 'hh-lab-sep', 'Procedural Maze Controls'),
    mazeBtns,
    ...featureRows,
  )

  function activeHitReaction() {
    return basement.bodycam?.getActivePreset()?.hitReaction || 'sparkle_poof'
  }

  function syncLabFields() {
    const c = director.card
    nameInput.value = c.name || 'Hunter'
    beliefSel.value = c.beliefId || 'belief-1'
    profSel.value = c.professionId || 'profession-1'
    headInput.value = String((c.headIndex ?? 0) + 1)
    hairColSel.value = String(c.hairColorIndex ?? 1)
    skinSel.value = String(c.skinIndex ?? 3)
    hairStyleSel.value = String(c.faceStyle ?? 0)
    clipSel.value = String(c.clipN || 14)
    kidCheck.checked = Boolean(director.getState().kidMode)
    grainCheck.checked = Boolean(basement.bodycam?.settings?.grainAndDistortionEnabled ?? true)
    syncFeatureChecks()
    rebuildPresetOptions()
    updatePerfReadout()
  }

  function toggleShop() {
    shopPanel.hidden = !shopPanel.hidden
    if (!shopPanel.hidden) refreshShop()
    notifyOverlay()
  }

  function refreshShop() {
    const st = director.getState()
    const canBuy = st.phase === 'BREATHER_1' || st.phase === 'BREATHER_2' || Boolean(st.bag?.shop?.open)
    shopTitle.textContent = canBuy ? 'Breather Shop (Open)' : 'Breather Shop (Opens After Round)'
    shopCoins.textContent = `Coins: ${st.coins}  |  Rank: ${st.rank}  |  XP: ${st.xp}`
    shopList.replaceChildren()
    const catalog = st.shop?.catalog || imports?.shopCatalog || []
    for (const item of catalog.slice(0, 12)) {
      const row = el('div', 'hh-shop-item')
      row.append(
        el('div', '', `${item.name} (${item.cost}c)`),
        el('small', '', item.effect || ''),
      )
      const buyBtn = mkAct('Buy', () => {
        const r = director.shopBuy(item.id)
        if (!r.ok) onToast?.(r.error?.message || 'Cannot buy right now')
        refresh()
        refreshShop()
      })
      buyBtn.disabled = !canBuy
      row.append(buyBtn)
      shopList.append(row)
    }
    skipBreatherBtn.hidden = !(st.phase === 'BREATHER_1' || st.phase === 'BREATHER_2')
  }

  function handleStopToggle() {
    const st = director.getState()
    if (st.allStopped) director.resume()
    else director.allStop()
    refresh()
  }

  labToggleBtn.onclick = () => { lab.hidden = !lab.hidden; if (!lab.hidden) syncLabFields(); notifyOverlay() }
  cardBtn.onclick = toggleCardModal
  exitBtn.onclick = () => onExit?.()
  floatStopBtn.onclick = handleStopToggle

  root.append(recBar, stats, bottom, shopPanel, recapModal, lab, cardModal)
  host.append(root)

  // Timecode & 1 Hz REC dot clock (never faster than 1 Hz!)
  let elapsedSec = 0
  function tickClock(dt, frozen) {
    if (!frozen) elapsedSec += dt
    const h = Math.floor(elapsedSec / 3600) % 24
    const m = Math.floor(elapsedSec / 60) % 60
    const s = Math.floor(elapsedSec) % 60
    const f = Math.floor((elapsedSec % 1) * 30)
    const pad = n => String(n).padStart(2, '0')
    timecode.textContent = `${pad(h)}:${pad(m)}:${pad(s)}:${pad(f)}`
    // Strictly 1 Hz blink ceiling (0.5 s on / 0.5 s off)
    recDot.style.opacity = Math.floor(elapsedSec) % 2 === 0 ? '1' : '0.25'
    updatePerfReadout()
    if (!minimapCanvas.hidden) drawMinimap()
  }

  function setMinimapOpen(on) {
    minimapCanvas.hidden = !on
    if (on) drawMinimap()
    return !minimapCanvas.hidden
  }

  function drawMinimap() {
    if (!minimapCtx || !basement.getMazeState) return
    const ms = basement.getMazeState()
    const lay = ms?.layout
    if (!lay) return
    const w = minimapCanvas.width, h = minimapCanvas.height
    const g = minimapCtx
    g.fillStyle = 'rgba(10, 14, 22, 0.94)'
    g.fillRect(0, 0, w, h)
    g.strokeStyle = '#64748b'
    g.lineWidth = 2
    g.strokeRect(1, 1, w - 2, h - 2)

    const radius = Math.max(3, (lay.escalation?.outerRadius || 2) + 1)
    const span = radius * 2 + 1
    const cellPx = Math.floor((w - 28) / span)
    const cx = w * 0.5, cy = h * 0.5 + 8
    const toPx = (gx, gz) => [cx + gx * cellPx, cy + gz * cellPx]

    // Draw outer carved cells
    const cells = Object.values(lay.cells || {})
    for (const c of cells) {
      const [px, py] = toPx(c.gx, c.gz)
      const hs = cellPx * 0.5
      g.fillStyle = c.isObjective ? '#14532d' : c.isAmbushAlcove ? '#5b1e28' : '#1e293b'
      g.fillRect(px - hs, py - hs, cellPx, cellPx)
      g.strokeStyle = '#94a3b8'
      g.lineWidth = 1.5
      const drawWall = (dir, x0, y0, x1, y1) => {
        if (c.openDirs.includes(dir)) return
        g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1); g.stroke()
      }
      drawWall('N', px - hs, py - hs, px + hs, py - hs)
      drawWall('S', px - hs, py + hs, px + hs, py + hs)
      drawWall('W', px - hs, py - hs, px - hs, py + hs)
      drawWall('E', px + hs, py - hs, px + hs, py + hs)
      if (c.isObjective) {
        g.fillStyle = ms.completedObjectives?.includes(c.key) ? '#94a3b8' : '#55ff99'
        g.beginPath(); g.arc(px, py, Math.max(3, cellPx * 0.22), 0, Math.PI * 2); g.fill()
      }
    }

    // Persistent 3x3 Main Basement Center hub
    const hubS = cellPx * 3
    g.fillStyle = '#283142'
    g.fillRect(cx - hubS * 0.5, cy - hubS * 0.5, hubS, hubS)
    g.strokeStyle = '#fde68a'
    g.lineWidth = 2
    g.strokeRect(cx - hubS * 0.5, cy - hubS * 0.5, hubS, hubS)

    // 4 Cardinal Bulkhead Door indicators
    const doorCoords = {
      N: [cx, cy - hubS * 0.5],
      S: [cx, cy + hubS * 0.5],
      E: [cx + hubS * 0.5, cy],
      W: [cx - hubS * 0.5, cy],
    }
    for (const [dir, [dx, dy]] of Object.entries(doorCoords)) {
      const open = ms.activeDoors.includes(dir) && ms.hubState !== 'INTERMISSION'
      g.fillStyle = ms.hubState === 'EXTRACTION_RETURN' && ms.activeDoors.includes(dir)
        ? '#5eead4' : open ? '#55ff99' : '#ef4444'
      g.fillRect(dx - 4, dy - 4, 8, 8)
    }

    // Player marker
    const cs = lay.cellSize || 5.4
    const ppx = cx + ((basement.player?.x || 0) / cs) * cellPx
    const ppy = cy + ((basement.player?.z || 0) / cs) * cellPx
    g.fillStyle = '#68ff9e'
    g.beginPath(); g.arc(ppx, ppy, 3.5, 0, Math.PI * 2); g.fill()

    // Header label
    g.fillStyle = '#f8fafc'
    g.font = 'bold 10px monospace'
    g.textAlign = 'left'
    g.fillText(`R${ms.roundIndex} | ${ms.hubState} | ${cells.length}c`, 8, 13)
    g.fillStyle = '#fde68a'
    g.font = '9px monospace'
    g.fillText((ms.mutations?.stack || []).slice(-2).join(' + '), 8, h - 6)
  }

  function draw2dMap(st) {
    if (!mapCanvas || !mapCtx || mapCanvas.hidden) return
    const w = mapCanvas.width = Math.max(320, globalThis.innerWidth || 1280)
    const h = mapCanvas.height = Math.max(240, globalThis.innerHeight || 720)
    const g = mapCtx
    g.fillStyle = st.kidMode ? '#1e2530' : '#0f131a'
    g.fillRect(0, 0, w, h)
    const pad = 110
    const sx = (w - pad * 2) / 16
    const sz = (h - pad * 2) / 14
    const scale = Math.min(sx, sz)
    const ox = w * 0.5
    const oz = h * 0.5
    const toX = x => ox + x * scale
    const toY = z => oz + z * scale

    // Basement concrete floor & wall border
    g.fillStyle = st.kidMode ? '#2f3846' : '#1b2029'
    g.fillRect(toX(-8), toY(-7), 16 * scale, 14 * scale)
    g.strokeStyle = '#64748b'
    g.lineWidth = 3
    g.strokeRect(toX(-8), toY(-7), 16 * scale, 14 * scale)

    // Exit stairwell
    g.fillStyle = '#15442b'
    g.fillRect(toX(BASEMENT_BOUNDS.exitPos.x - 1), toY(BASEMENT_BOUNDS.exitPos.z - 0.8), 2 * scale, 1.6 * scale)
    g.fillStyle = '#a6ffd2'
    g.font = 'bold 12px monospace'
    g.textAlign = 'center'
    g.fillText('EXIT [E]', toX(BASEMENT_BOUNDS.exitPos.x), toY(BASEMENT_BOUNDS.exitPos.z + 0.15))

    // Node edges
    const byId = new Map(BASEMENT_NODES.map(n => [n.id, n]))
    g.strokeStyle = 'rgba(148,163,184,0.45)'
    g.lineWidth = 2
    for (const [a, b] of MAP_EDGES) {
      const na = byId.get(a), nb = byId.get(b)
      if (!na || !nb) continue
      g.beginPath(); g.moveTo(toX(na.x), toY(na.z)); g.lineTo(toX(nb.x), toY(nb.z)); g.stroke()
    }

    // Boxes / cabinets indicator
    const unopened = new Set((st.boxes || []).filter(b => b.state === 'UNOPENED').map(b => b.nodeId))
    for (const node of BASEMENT_NODES) {
      const nx = toX(node.x), ny = toY(node.z)
      g.beginPath()
      g.arc(nx, ny, 14, 0, Math.PI * 2)
      g.fillStyle = node.id === st.nodeId ? '#14532d' : node.id === st.monsterNode ? '#7f1d1d' : '#1e293b'
      g.fill()
      g.lineWidth = unopened.has(node.id) ? 3 : 1.5
      g.strokeStyle = unopened.has(node.id) ? '#fbbf24' : '#94a3b8'
      g.stroke()
      g.fillStyle = '#f8fafc'
      g.font = '600 11px monospace'
      g.fillText(node.id, nx, ny + 28)
    }

    // Player & Monster markers
    const px = basement?.player?.x ?? -4.8
    const pz = basement?.player?.z ?? -3.2
    const pyaw = basement?.player?.yaw ?? 0
    g.save()
    g.translate(toX(px), toY(pz))
    g.rotate(-pyaw)
    g.fillStyle = '#68ff9e'
    g.beginPath(); g.moveTo(0, -10); g.lineTo(7, 8); g.lineTo(-7, 8); g.closePath(); g.fill()
    g.restore()

    const mInfo = basement?.getMonsterInfo?.()
    if (mInfo?.visible && mInfo?.pos) {
      g.fillStyle = '#ef4444'
      g.beginPath(); g.arc(toX(mInfo.pos.x), toY(mInfo.pos.z), 9, 0, Math.PI * 2); g.fill()
      g.fillStyle = '#fee2e2'
      g.font = 'bold 10px monospace'
      g.fillText(st.hauntType || 'FOE', toX(mInfo.pos.x), toY(mInfo.pos.z) - 13)
    }
    // Draw live non-boss attackers as orange diamonds
    for (const [idx, e] of (st.enemies || []).entries()) {
      const en = byId.get(e.nodeId)
      if (!en) continue
      const ang = idx * 2.1
      const ex = toX(en.x + Math.cos(ang) * 0.85)
      const ey = toY(en.z + Math.sin(ang) * 0.85)
      g.fillStyle = '#f97316'
      g.beginPath(); g.moveTo(ex, ey - 6); g.lineTo(ex + 6, ey); g.lineTo(ex, ey + 6); g.lineTo(ex - 6, ey); g.closePath(); g.fill()
    }
  }

  function refresh() {
    const st = director.getState()
    modeTag.textContent = st.kidMode ? 'KID' : 'NIGHT'
    modeTag.dataset.kid = st.kidMode ? '1' : '0'
    const stopLabel = st.allStopped ? 'RESUME (F9)' : 'ALL-STOP (F9)'
    floatStopBtn.textContent = stopLabel
    floatStopBtn.classList.toggle('hh-btn-resume', st.allStopped)
    stopBanner.hidden = !st.allStopped
    cardViewer?.setPaused?.(Boolean(st.allStopped))

    hauntLine.textContent = `Haunt: ${st.hauntName} (Run #${st.runNumber})`
    phaseLine.textContent = `Phase: ${st.phase}  |  Node: ${st.nodeId}  |  Monster: ${st.monsterPresent ? st.monsterNode : 'Absent'}`
    const trollParts = st.hauntType === 'troll' ? (st.snapshot?.haunt?.troll?.riddle?.parts || st.snapshot?.haunt?.riddle?.parts || []) : []
    const openRiddle = Array.isArray(trollParts) ? trollParts.find(pt => pt.status === 'OPEN' && pt.prompt) : null
    objLine.textContent = openRiddle ? `Riddle P${openRiddle.part}: ${openRiddle.prompt}` : st.hauntWin
    vitalsLine.textContent = `HP ${st.hp}/${st.maxHp}  |  Sanity ${st.sanity}/${st.maxSanity}  |  Coins ${st.coins}  |  Rank ${st.rank} (${st.xp} XP)`
    const ms = basement.getMazeState?.()
    if (ms) {
      const mStack = (ms.mutations?.stack || []).join('+')
      mazeLine.textContent = `Maze R${ms.roundIndex} [${ms.hubState}] | Doors:${ms.activeDoors.join(',')} | ${mStack}`
    }

    if ((st.enemies || []).length > 0) {
      attackersLine.hidden = false
      const summary = st.enemies.map(e => `${e.id}@${e.nodeId}`).join(', ')
      attackersLine.textContent = `Attackers (${st.enemies.length}): ${summary}`
    } else {
      attackersLine.hidden = true
    }

    if (st.virtualAllies.length > 0) {
      alliesLine.hidden = false
      alliesLine.textContent = `Solo Backup Seats Active: +${st.virtualAllies.length} virtual ally seats (required for ${st.hauntType} engine)`
    } else {
      alliesLine.hidden = true
    }

    fxLine.replaceChildren()
    for (const fx of (st.effects || []).slice(0, 5)) {
      fxLine.append(el('span', fx.good ? 'hh-fx-good' : 'hh-fx-bad', fx.label))
    }

    noteBox.replaceChildren()
    if (st.hauntType === 'lamp') {
      const traps = st.snapshot?.you?.notebook?.traps || []
      if (traps.length > 0) {
        const bySlot = new Map()
        for (const t of traps) {
          const s = Number(t?.slot) + 1
          if (!bySlot.has(s)) bySlot.set(s, [])
          bySlot.get(s).push(t.word)
        }
        const summary = [...bySlot.entries()].sort((a, b) => a[0] - b[0]).map(([s, ws]) => `S${s}(${ws.join(', ')})`).join(' ')
        noteBox.append(el('div', 'hh-note', `Avoid traps: ${summary}`))
      }
    } else if (st.hauntType === 'crimson-jack') {
      const clues = st.snapshot?.you?.clues || []
      if (clues.length > 0) {
        const text = clues.map(c => `${c.category}: not ${c.value || c.not || c.eliminated || JSON.stringify(c)}`).join(' | ')
        noteBox.append(el('div', 'hh-note', `Clues: ${text}`))
      }
    }
    for (const n of (st.notes || []).slice(-2)) {
      noteBox.append(el('div', 'hh-note', n.text))
    }

    // Diffed contextual objective actions (include serialized cmd so changing attemptId/nodeId refreshes onclick!)
    const ctx = st.contextualActions || []
    const ctxSig = ctx.map(a => `${a.id}:${a.label}:${a.primary ? 1 : 0}:${JSON.stringify(a.cmd || {})}`).join('|')
    if (ctxSig !== lastCtxSig) {
      lastCtxSig = ctxSig
      ctxRow.replaceChildren()
      for (const action of ctx) {
        const b = el('button', action.primary ? 'hh-btn hh-btn-primary' : 'hh-btn', action.label)
        b.type = 'button'
        b.onclick = () => {
          const r = director.performAction(action)
          if (r && r.ok === false) onToast?.(r.error?.message || `Action ${action.label} unavailable`)
          else if (/strike|hit/i.test(action.cmd?.type || '')) basement.triggerDebris(activeHitReaction())
          refresh()
        }
        ctxRow.append(b)
      }
    }

    // Diffed bag slots (fixes M3 click landing on detached node)
    const items = st.bag?.items || []
    const heldId = st.bag?.heldId || ''
    const bagSig = `${heldId}|` + items.map(it => `${it.instanceId}:${it.name}:${it.uses}`).join('|')
    if (bagSig !== lastBagSig) {
      lastBagSig = bagSig
      bagRow.replaceChildren()
      for (let i = 0; i < Math.max(2, items.length); i++) {
        const it = items[i]
        if (!it) {
          bagRow.append(el('span', 'hh-slot hh-slot-empty', `[${i + 1}] Empty`))
          continue
        }
        const b = el('button', 'hh-slot' + (heldId === it.instanceId ? ' held' : ''), `[${i + 1}] ${it.name}${it.uses >= 0 ? ` (${it.uses})` : ''}`)
        b.type = 'button'
        b.onclick = () => {
          if (director.getState().bag?.heldId === it.instanceId) director.bagUse(it.instanceId)
          else director.bagHold(it.instanceId)
          refresh()
        }
        bagRow.append(b)
      }
    }

    startR1Btn.hidden = st.phase !== 'PREP' && st.phase !== 'LOBBY'
    shopBtn.hidden = !(st.phase === 'BREATHER_1' || st.phase === 'BREATHER_2' || st.bag?.shop?.open)

    if (st.phase === 'COMPLETE' || st.phase === 'FAILED') {
      recapModal.hidden = false
      recapTitle.textContent = st.phase === 'COMPLETE' ? 'Haunt Cleared!' : 'Run Failed'
      recapBody.replaceChildren(
        el('p', 'hh-cine-lead', `${st.hauntName} ended in ${st.phase}.`),
        el('p', 'hh-cine-meta', `Coins: ${st.coins}  |  Rank: ${st.rank}  |  XP: ${st.xp}  |  Cleared: ${st.hauntsCleared}`),
      )
    } else {
      recapModal.hidden = true
    }
    notifyOverlay()
    if (mapCanvas && !mapCanvas.hidden) draw2dMap(st)
  }

  return {
    root,
    get isLabOpen() { return !lab.hidden },
    get isCardOpen() { return !cardModal.hidden },
    get isShopOpen() { return !shopPanel.hidden },
    get isRecapOpen() { return !recapModal.hidden },
    get isOverlayOpen() { return !lab.hidden || !cardModal.hidden || !shopPanel.hidden || !recapModal.hidden },
    showFloatingStop(on) {
      floatStopBtn.hidden = !on
      if (!on) stopBanner.hidden = true
    },
    show() {
      active = true
      root.hidden = false
      floatStopBtn.hidden = false
      if (mapCanvas) mapCanvas.hidden = false
      lastBagSig = ''
      lastCtxSig = ''
      syncLabFields()
      refresh()
    },
    hide() {
      active = false
      root.hidden = true
      lab.hidden = true
      shopPanel.hidden = true
      recapModal.hidden = true
      minimapCanvas.hidden = true
      if (mapCanvas) mapCanvas.hidden = true
      closeCardModal()
      notifyOverlay()
    },
    toggleLab() { lab.hidden = !lab.hidden; if (!lab.hidden) syncLabFields(); notifyOverlay() },
    toggleCard: toggleCardModal,
    toggleMinimap: on => setMinimapOpen(on === undefined ? minimapCanvas.hidden : Boolean(on)),
    drawMinimap,
    closeOverlays() {
      let closed = false
      if (!cardModal.hidden) { closeCardModal(); closed = true }
      else if (!lab.hidden) { lab.hidden = true; closed = true }
      else if (!shopPanel.hidden) { shopPanel.hidden = true; closed = true }
      if (closed) notifyOverlay()
      return closed
    },
    tickClock,
    refresh,
    update2dMap() { if (active && mapCanvas && !mapCanvas.hidden) draw2dMap(director.getState()) },
    dispose() {
      closeCardModal()
      stopBanner.remove()
      floatStopBtn.remove()
      minimapCanvas.remove()
      mapCanvas?.remove()
      root.remove()
    },
  }
}
