import * as THREE from 'three'
import {createSuite} from '../../../client/src/world/suite/index.js'
import {installSuiteControls} from '../../../client/src/world/suite/controls.js'
import {offlineHands} from '../../../client/src/world/suite/camera.js'
import { EffekseerBridge } from './abilities/EffekseerBridge.js'
import { ShaderVFXRegistry } from './abilities/ShaderVFXRegistry.js'
import { MotionController, createDummyHeroRig } from './abilities/MotionController.js'
import { SpriteFXLayer } from './abilities/SpriteFXLayer.js'
import { StageChoreographyRenderer } from './abilities/StageChoreographyRenderer.js'
import { StyleVFXAdapter } from './abilities/StyleVFXAdapter.js'
import { AbilityManager, resolveAssetUrl } from './abilities/AbilityManager.js'
import { GestureRouter } from './input/GestureRouter.js'
import { EscalationGovernor } from './perf/EscalationGovernor.js'
import { RhythmCastBuffer, SpellMasteryTracker, compileSpell } from './magic/spell_compiler.js'
import { castSpokenPhrase, mapMediaPipePose } from './magic/code_as_magic.js'
import { compileNaturalLanguagePower, toNativeGrimoireSpell } from './magic/prompt_compiler.js'
import { runSpellPressureTest } from './magic/pressure_test.js'

function createArenaScene() {
  const scene = new THREE.Scene()
  scene.background = new THREE.Color(0x090d1f)
  scene.fog = new THREE.FogExp2(0x090d1f, 0.022)

  const hemi = new THREE.HemisphereLight(0x93c5fd, 0x1e1b4b, 1.15)
  scene.add(hemi)

  const sun = new THREE.DirectionalLight(0xfff1d6, 2.4)
  sun.position.set(8, 14, 9)
  sun.castShadow = true
  sun.shadow.mapSize.set(1024, 1024)
  sun.shadow.camera.near = 1
  sun.shadow.camera.far = 45
  sun.shadow.camera.left = -12
  sun.shadow.camera.right = 12
  sun.shadow.camera.top = 12
  sun.shadow.camera.bottom = -12
  scene.add(sun)

  const rim = new THREE.PointLight(0x38bdf8, 4.5, 22)
  rim.position.set(-4, 4, -5)
  scene.add(rim)

  const floorGeo = new THREE.CircleGeometry(28, 64)
  floorGeo.rotateX(-Math.PI / 2)
  const floorMat = new THREE.MeshStandardMaterial({
    color: 0x111827,
    metalness: 0.25,
    roughness: 0.72,
  })
  const floor = new THREE.Mesh(floorGeo, floorMat)
  floor.name = 'Flagstone paving'
  floor.receiveShadow = true
  scene.add(floor)

  const grid = new THREE.GridHelper(36, 36, 0x38bdf8, 0x1e293b)
  grid.position.y = 0.01
  scene.add(grid)

  // Sliceable 6-slab training monolith to verify Three.js PBR lighting/materials AND forward slicing VFX
  const targetMesh = new THREE.Group()
  targetMesh.name = 'Floating monolith surface'
  targetMesh.position.set(0, 0, -7.5)
  const targetMat = new THREE.MeshStandardMaterial({
    color: 0x64748b,
    metalness: 0.55,
    roughness: 0.3,
    emissive: 0x000000,
    emissiveIntensity: 0.0,
  })
  const targetSlabs = []
  const slabCount = 6
  const slabHeight = 3.0 / slabCount
  for (let i = 0; i < slabCount; i += 1) {
    const slab = new THREE.Mesh(new THREE.BoxGeometry(1.4, slabHeight - 0.02, 1.4), targetMat)
    const baseY = slabHeight * 0.5 + i * slabHeight
    slab.position.set(0, baseY, 0)
    slab.castShadow = true
    slab.receiveShadow = true
    targetMesh.add(slab)
    targetSlabs.push({
      mesh: slab,
      baseY,
      dirX: (i % 2 === 0 ? 1 : -1) * (0.45 + i * 0.14),
      dirZ: -0.35 - (i % 3) * 0.25,
      tiltZ: (i % 2 === 0 ? -1 : 1) * (0.18 + i * 0.06),
      twistY: (i % 2 === 0 ? 1 : -1) * (0.28 + i * 0.1),
    })
  }
  scene.add(targetMesh)

  return { scene, targetMesh, targetMat, targetSlabs, lights: { hemi, sun, rim } }
}

async function boot() {
  const canvas = document.getElementById('viewport')
  const spriteCanvas = document.getElementById('sprite-hud')
  const statusLine = document.getElementById('status-line')
  const fpsPill = document.getElementById('fps-pill')
  const govPill = document.getElementById('gov-pill')
  const bridgeLine = document.getElementById('bridge-line')
  const gestureLine = document.getElementById('gesture-line')
  const hotbar = document.getElementById('hotbar')

  const gl = canvas.getContext('webgl2', { antialias: true, alpha: false, powerPreference: 'high-performance' })
  if (!gl) {
    statusLine.textContent = 'WebGL2 unavailable in this browser context.'
    throw new Error('WebGL2 context required for HexGenieOS Ability Runtime')
  }

  const renderer = new THREE.WebGLRenderer({ canvas, context: gl, antialias: true })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFSoftShadowMap
  renderer.outputColorSpace = THREE.SRGBColorSpace
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 1.05

  const camera = new THREE.PerspectiveCamera(52, window.innerWidth / Math.max(1, window.innerHeight), 0.1, 180)
  camera.position.set(0, 3.6, 8.2)
  camera.lookAt(0, 1.35, -1.5)

  const { scene, targetMesh, targetMat, targetSlabs } = createArenaScene()
  let controls
  const telemetryToggle = document.getElementById('telemetry-toggle')
  const setTelemetry = open=>telemetryToggle.setAttribute('aria-expanded', String(open))
  telemetryToggle.addEventListener('click',()=>{
    const next = telemetryToggle.getAttribute('aria-expanded') !== 'true'
    if (next) controls.run('close')
    setTelemetry(next)
  })
  canvas.addEventListener('pointerdown',()=>setTelemetry(false))
  const suite = createSuite({
    THREE, scene, camera, renderer, depthRange: 26, lean: matchMedia('(pointer:coarse)').matches,
    reduced: matchMedia('(prefers-reduced-motion: reduce)').matches,
    onChange: message => controls?.say(message),
    move(point) {
      // The observer stands on a raised platform. Preserve its eye height.
      camera.position.set(point.x, 3.6, point.z)
      camera.lookAt(0, 1.35, -1.5)
    }
  })
  const tracking = offlineHands(suite, msg => controls?.say(msg))
  controls = installSuiteControls({suite,canvas,anchor:'left',
    ...(document.getElementById('mp-hand') ? tracking : {}),
    onToggle:flags=>{ if(!flags.spells && !flags.build) tracking.stop() },
    onPanel:open=>{ if(open) setTelemetry(false) },
    step() {
      const origin = camera.position.clone().setY(0)
      const next = origin.clone().applyAxisAngle(new THREE.Vector3(0,1,0), Math.PI/4)
      return suite.flashStep(next,origin)
    }
  })
  canvas.addEventListener('pointermove', event => {
    if (!suite.wizard) return
    const r = canvas.getBoundingClientRect()
    suite.wizard.setAim((event.clientX-r.left)/r.width*2-1, 1-(event.clientY-r.top)/r.height*2)
  })
  document.addEventListener('visibilitychange',()=>{ if(document.hidden) tracking.stop() })
  window.addEventListener('pagehide', e => {
    tracking.stop()
    if(!e.persisted) { controls.dispose(); suite.dispose() }
  })
  const rig = createDummyHeroRig()
  scene.add(rig.root)

  const governor = new EscalationGovernor()
  const styleAdapter = new StyleVFXAdapter({ initialStyle: 'standard' })
  const effekseerBridge = new EffekseerBridge(renderer, scene, { styleAdapter })
  await effekseerBridge.init()

  const shaderRegistry = new ShaderVFXRegistry(renderer)
  await shaderRegistry.preloadShader(
    'vfx_forge_stage_choreography',
    resolveAssetUrl('/assets/shaders/vfx_forge_stage_choreography.glsl'),
  )
  const motionController = new MotionController(rig)
  const spriteLayer = new SpriteFXLayer(spriteCanvas)
  const choreographyRenderer = new StageChoreographyRenderer(scene, { vramParticleCap: 400, styleAdapter })

  const MAX_HISTORY = 100
  let hitFlash = 0
  let totalHits = 0
  let domainTintSec = 0
  let liveFizzleCount = 0
  const triggerHistory = []
  const voxelHistory = []
  const placedVoxels = []
  const baseBgColor = new THREE.Color(0x090d1f)
  const masteryTracker = new SpellMasteryTracker()
  const rhythmBuffer = new RhythmCastBuffer(masteryTracker)
  const phraseBuffer = new RhythmCastBuffer(masteryTracker)

  function pushBounded(arr, item) {
    arr.push(item)
    while (arr.length > MAX_HISTORY) arr.shift()
  }

  function spawnVoxelConstruct(colorHex, origin, direction) {
    const boxGeo = new THREE.BoxGeometry(0.9, 0.9, 0.9)
    const boxMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(colorHex || '#f97316'),
      emissive: new THREE.Color(colorHex || '#f97316'),
      emissiveIntensity: 0.45,
      roughness: 0.35,
      metalness: 0.25,
    })
    const mesh = new THREE.Mesh(boxGeo, boxMat)
    mesh.name = 'Enchanted glowing runes'
    const idx = placedVoxels.length
    mesh.position.set(
      origin.x + direction.x * 3.2 + ((idx % 5) - 2) * 1.05,
      0.45 + Math.floor(idx / 5) * 0.95,
      origin.z + direction.z * 3.2,
    )
    mesh.castShadow = true
    mesh.receiveShadow = true
    scene.add(mesh)
    placedVoxels.push({ mesh, ttl: 4.5 })
    while (placedVoxels.length > 16) {
      const old = placedVoxels.shift()
      scene.remove(old.mesh)
      old.mesh.geometry.dispose()
      old.mesh.material.dispose()
    }
  }

  const abilityManager = new AbilityManager({
    manifestUrl: '/assets/manifests/abilities.json',
    effekseerBridge,
    shaderRegistry,
    motionController,
    spriteLayer,
    choreographyRenderer,
    styleAdapter,
    governor,
    onHitTick(hit) {
      const hitPos = targetMesh.position.clone().setY(1.5)
      suite.impact(hitPos, 'spell')
      styleAdapter.recordImpact(hitPos, 1.0)
      hitFlash = 1.0
      totalHits += 1
      targetMat.emissive.setHex(hit.tier >= 4 ? 0xa855f7 : hit.tier === 3 ? 0x38bdf8 : hit.tier === 2 ? 0xff5722 : 0xf59e0b)
      targetMat.emissiveIntensity = 1.4
    },
    onVoxelOp(op) {
      pushBounded(voxelHistory, { abilityId: op.abilityId, action: op.voxelOp.action, tier: op.tier })
      if (op.voxelOp.action === 'PLACE_BLOCK') {
        spawnVoxelConstruct(op.color, op.origin, op.direction)
      }
      if (op.tier >= 5 || (op.utilities || []).includes('ILLUSION_DOMAIN')) {
        const tint = new THREE.Color(op.color || '#3b0764').lerp(baseBgColor, 0.72)
        scene.background = tint
        if (scene.fog) scene.fog.color.copy(tint)
        domainTintSec = 1.8
      }
    },
    onAbilityTrigger(record) {
      pushBounded(triggerHistory, { ...record, atMs: Date.now() })
      statusLine.textContent = `Tier ${record.tier}: ${record.name} [anim=${record.animation?.source || 'none'}, vfx=${record.vfxKind}, halfRes=${record.shaderHalfRes}]`
    },
  })

  const manifest = await abilityManager.loadManifest()
  let grimoire = { spells: [] }
  try {
    const grRes = await fetch(resolveAssetUrl('/assets/spells/starter_grimoire.json'))
    if (grRes.ok) {
      grimoire = await grRes.json()
    }
  } catch {
    grimoire = { spells: [] }
  }
  const grimoireById = new Map((grimoire.spells || []).map(s => [s.spell_id, s]))
  const gestureRouter = new GestureRouter({
    onTrigger(event) {
      gestureLine.textContent = `Last Input: ${event.source.toUpperCase()} -> ${event.gesture || event.key} (${event.abilityId})`
      const res = abilityManager.trigger(event.abilityId)
      if (!res.ok && res.reason === 'on_cooldown') {
        statusLine.textContent = `${event.abilityId} on cooldown (${res.remainingMs}ms remaining)`
      }
      return res
    },
  })
  gestureRouter.loadManifest(manifest)
  gestureRouter.attachKeyboard(window)

  // Build interactive hotbar UI
  const buttons = new Map()
  hotbar.innerHTML = ''
  for (const ab of abilityManager.listAbilities()) {
    const btn = document.createElement('button')
    btn.className = 'ability-btn'
    btn.dataset.abilityId = ab.id
    btn.dataset.tier = String(ab.tier)
    btn.innerHTML = `
      <div><span class="ability-key">${ab.hotkey}</span><strong>T${ab.tier}: ${ab.name}</strong></div>
      <div class="ability-meta">${ab.gesture} · ${(ab.cooldownMs / 1000).toFixed(1)}s CD</div>
      <div class="cooldown-bar"><div class="cooldown-fill"></div></div>
    `
    btn.addEventListener('click', () => {
      gestureRouter.dispatchHotkey(ab.hotkey)
    })
    hotbar.appendChild(btn)
    buttons.set(ab.id, btn)
  }

  let viewportW = window.innerWidth
  let viewportH = window.innerHeight
  function handleResize() {
    viewportW = Math.max(2, window.innerWidth)
    viewportH = Math.max(2, window.innerHeight)
    renderer.setSize(viewportW, viewportH, false)
    camera.aspect = viewportW / viewportH
    camera.updateProjectionMatrix()
    spriteLayer.resize(viewportW, viewportH)
  }
  window.addEventListener('resize', handleResize)
  handleResize()

  // Initial real pixel-comparison state-isolation proof (positive + negative control)
  const stateCheck = effekseerBridge.verifyStateIsolation(scene, camera)
  statusLine.textContent = `Ready (${manifest.abilities.length} abilities loaded, Three.js r${THREE.REVISION}, stateGuard=${stateCheck.ok ? 'PASS' : 'FAIL'})`

  let lastTime = performance.now()
  let hudAccum = 0
  let frameCount = 0

  function applyTargetSlicing(stageInfo, deltaSec = 0) {
    const slice = stageInfo?.sliceStrength || 0
    for (const s of targetSlabs) {
      s.mesh.position.set(s.dirX * slice * 1.9, s.baseY + slice * 0.45, s.dirZ * slice * 1.6)
      s.mesh.rotation.set(slice * 0.22, s.twistY * slice, s.tiltZ * slice)
    }
    if (slice > 0.05) {
      targetMat.emissive.set(stageInfo?.emissiveColor || stageInfo?.primaryColor || '#38bdf8')
      targetMat.emissiveIntensity = Math.max(targetMat.emissiveIntensity, slice * 1.6)
    } else if (deltaSec > 0 && hitFlash > 0) {
      hitFlash = Math.max(0, hitFlash - deltaSec * 3.5)
      targetMat.emissiveIntensity = hitFlash * 1.4
      targetMesh.rotation.y += deltaSec * hitFlash * 4.0
    } else {
      targetMat.emissiveIntensity = 0
    }
  }

  function animate(now) {
    requestAnimationFrame(animate)
    const wallTime = Math.min(0.1, Math.max(0.001, (now - lastTime) / 1000))
    const deltaSec = suite.frozen ? 0 : wallTime
    suite.update(wallTime)
    controls.tick()
    lastTime = now
    frameCount += 1

    const liveFizzle = rhythmBuffer.tick(now)
    if (liveFizzle?.status === 'FIZZLE_TOO_SLOW') {
      liveFizzleCount += 1
      gestureLine.textContent = `Rhythm Fizzle: stalled after ${liveFizzle.failedSequence.join('>')}`
    }

    if (deltaSec > 0) abilityManager.update(deltaSec, camera)

    // Decay training monolith hit flash, apply palette-driven slicing separation, & decay voxel/domain effects
    const stageInfo = choreographyRenderer.getActiveStageInfo()
    applyTargetSlicing(stageInfo, deltaSec)
    if (domainTintSec > 0) {
      domainTintSec = Math.max(0, domainTintSec - deltaSec)
      if (domainTintSec === 0) {
        scene.background = baseBgColor.clone()
        if (scene.fog) scene.fog.color.copy(baseBgColor)
      }
    }
    for (let i = placedVoxels.length - 1; i >= 0; i -= 1) {
      placedVoxels[i].ttl -= deltaSec
      if (placedVoxels[i].ttl <= 0) {
        const gone = placedVoxels.splice(i, 1)[0]
        scene.remove(gone.mesh)
        gone.mesh.geometry.dispose()
        gone.mesh.material.dispose()
      }
    }

    // Pass the scene through the optional suite before the existing external draw guard.
    suite.render()

    // Effekseer draw pass + mandatory renderer.resetState() guard
    effekseerBridge.draw(camera)

    // Ultimate GLSL shader overlay (supports halfRes render target path & data-driven stage weights)
    shaderRegistry.render(viewportW, viewportH, choreographyRenderer.getStageWeights())

    // 2D OpenFX sprite & radial cooldown HUD
    spriteLayer.render()

    hudAccum += deltaSec
    if (hudAccum >= 0.12) {
      hudAccum = 0
      const snap = governor.getSnapshot()
      fpsPill.textContent = `FPS: ${snap.fps.toFixed(0)} (${snap.avgFrameMs.toFixed(1)}ms)`
      govPill.textContent = `GOV: ${snap.level} (scale=${snap.shaderResolutionScale})`
      govPill.className = snap.level === 'NORMAL' ? 'pill pill-ok' : 'pill pill-warn'
      bridgeLine.textContent = `Effekseer: ${effekseerBridge.mode} | resetState(): ${effekseerBridge.resetStateCount} | hits: ${totalHits}`

      for (const ab of abilityManager.listAbilities()) {
        const btn = buttons.get(ab.id)
        if (!btn) continue
        const rem = abilityManager.getRemainingCooldownMs(ab.id)
        const pct = Math.min(100, (rem / ab.cooldownMs) * 100)
        btn.classList.toggle('cooldown', rem > 0)
        const fill = btn.querySelector('.cooldown-fill')
        if (fill) fill.style.width = `${pct.toFixed(1)}%`
      }
    }
  }
  requestAnimationFrame(animate)

  function formatPressureStatus(report) {
    const base = `Pressure Test ${report.status}: ${report.totalSpellsCompiled} spells, ${report.uniqueCompounds.length} compounds, tiers=${report.tiersExercised.join(',')}`
    if (report.status !== 'PASS') {
      const count = Array.isArray(report.violations) ? report.violations.length : 0
      return `${base} (${count} violation${count === 1 ? '' : 's'})`
    }
    return base
  }

  function executePressureTest(rounds = 1) {
    const report = runSpellPressureTest({
      abilityManager,
      mastery: masteryTracker,
      rounds,
      stepFrameFn(dt) {
        abilityManager.update(dt, camera)
        renderer.render(scene, camera)
        effekseerBridge.draw(camera)
        shaderRegistry.render(viewportW, viewportH, choreographyRenderer.getStageWeights())
      },
    })
    statusLine.textContent = formatPressureStatus(report)
    return report
  }

  const pressureBtn = document.getElementById('pressure-btn')
  if (pressureBtn) {
    pressureBtn.addEventListener('click', () => executePressureTest(1))
  }
  const spellInput = document.getElementById('spell-phrase')
  const castBtn = document.getElementById('cast-phrase-btn')
  if (castBtn && spellInput) {
    castBtn.addEventListener('click', () => {
      phraseBuffer.reset()
      const cast = castSpokenPhrase(phraseBuffer, spellInput.value || 'ignis ray realm', {
        grimoireSpells: grimoire.spells || [],
      })
      if (cast?.status === 'CAST_READY') {
        abilityManager.triggerCompiledSpell(cast.spell, { bypassCooldown: true })
        gestureLine.textContent = `Spell Compiled: ${cast.spell.signature || cast.spell.spell_id} (${cast.spell.composition.compound_state} T${cast.spell.composition.tier}, mastery=${cast.masteryLevel})`
      } else {
        statusLine.textContent = `Spell cast status: ${cast?.status || 'UNKNOWN'}`
      }
    })
  }

  const promptInput = document.getElementById('power-prompt')
  const forgePromptBtn = document.getElementById('forge-prompt-btn')
  function forgeFromPrompt(rawPrompt) {
    const compiled = compileNaturalLanguagePower(rawPrompt, { vramParticleCap: 400 })
    const result = abilityManager.triggerCompiledSpell(compiled, { bypassCooldown: true })
    gestureLine.textContent = `Forged: ${compiled.display_name} [${compiled.grammar_tokens.join(' > ')}] (${compiled.choreography.stages.length} stages)`
    statusLine.textContent = `Active Forge: ${compiled.choreography.stages.map(s => s.label).join(' → ')}`
    return {
      compiled,
      nativeSpell: toNativeGrimoireSpell(compiled),
      result,
    }
  }
  if (forgePromptBtn && promptInput) {
    forgePromptBtn.addEventListener('click', () => {
      if (promptInput.value.trim()) forgeFromPrompt(promptInput.value)
    })
  }

  const styleSelect = document.getElementById('style-cartridge')
  if (styleSelect) {
    styleSelect.innerHTML = ''
    for (const c of styleAdapter.listCartridges()) {
      const opt = document.createElement('option')
      opt.value = c.id
      opt.textContent = c.pantheonRoom > 0 && c.pantheonRoom <= 13 ? `${c.pantheonRoom}. ${c.name} (${c.roomCode})` : c.name
      styleSelect.appendChild(opt)
    }
    styleSelect.value = styleAdapter.activeStyleId
    styleSelect.addEventListener('change', () => {
      const active = styleAdapter.setStyle(styleSelect.value)
      statusLine.textContent = `Style Cartridge: ${active.name} (${active.roomCode}, ${active.fpsCap} FPS cap)`
    })
  }

  // Public runtime inspection & MediaPipe/MyR5 hook
  window.__HEXGENIE_ABILITIES__ = {
    threeRevision: THREE.REVISION,
    suite,
    manifest,
    grimoire,
    abilityManager,
    gestureRouter,
    governor,
    effekseerBridge,
    shaderRegistry,
    motionController,
    spriteLayer,
    choreographyRenderer,
    styleAdapter,
    masteryTracker,
    rhythmBuffer,
    setStyleCartridge: styleId => {
      const active = styleAdapter.setStyle(styleId)
      if (styleSelect) styleSelect.value = active.id
      return active
    },
    getStyleCartridge: () => styleAdapter.activeCartridge,
    listStyleCartridges: () => styleAdapter.listCartridges(),
    getStyleMatrix: () => styleAdapter.getMatrix(),
    triggerBlockImpact: (point, strength = 1.0) => {
      const v = point instanceof THREE.Vector3 ? point : new THREE.Vector3(point?.x ?? 0, point?.y ?? 1.5, point?.z ?? -4)
      styleAdapter.recordImpact(v, strength)
      return { point: v.toArray(), strength }
    },
    triggerAbility: (id, opts) => abilityManager.trigger(id, opts),
    triggerGesture: (gesture, meta) => gestureRouter.dispatchGesture(gesture, meta),
    ingestMediaPipeFrame: frame => {
      const set = frame?.handLandmarks ?? frame?.landmarks
      const points = set?.right ?? set?.left ?? (Array.isArray(set?.[0]) ? set[0] : set)
      if (points || frame?.trackingLost) suite.landmarks(points ?? null, frame.timestampMs ?? performance.now())
      return gestureRouter.ingestMediaPipeFrame(frame)
    },
    forgeFromPrompt,
    seekChoreography: progress => {
      const info = choreographyRenderer.seekNormalized(progress)
      for (const pass of shaderRegistry._activePasses) {
        pass.elapsed = Math.max(0, Math.min(0.999, progress)) * pass.duration
      }
      applyTargetSlicing(info, 0)
      if (info) {
        statusLine.textContent = `${info.displayName} | ${info.stageLabel} (${Math.round(info.progress * 100)}%)`
      }
      renderer.render(scene, camera)
      effekseerBridge.draw(camera)
      shaderRegistry.render(viewportW, viewportH, choreographyRenderer.getStageWeights())
      spriteLayer.render()
      return info
    },
    pushPoseSign: (poseName, timestampMs = performance.now(), confidence = 0.95) => {
      const token = mapMediaPipePose(poseName)
      if (!token) return { status: 'UNRECOGNIZED_POSE', poseName }
      return rhythmBuffer.pushToken({ token, source: 'MEDIAPIPE', timestampMs, confidence })
    },
    releaseRhythmCast: (timestampMs = performance.now()) => {
      const cast = rhythmBuffer.releaseCast(timestampMs)
      if (cast?.status === 'CAST_READY') {
        return { ...cast, result: abilityManager.triggerCompiledSpell(cast.spell, { bypassCooldown: true }) }
      }
      return cast
    },
    castGrimoireSpell: (spellId, opts = {}) => {
      const spell = grimoireById.get(spellId)
      if (!spell) return { ok: false, reason: 'unknown_grimoire_spell', spellId }
      return { spell, result: abilityManager.triggerCompiledSpell(spell, { bypassCooldown: true, ...opts }) }
    },
    compileAndCast: (tokens, opts = {}) => {
      const spell = compileSpell(tokens, opts.rhythmBonusMultiplier ?? 1.15, opts.totalCastTimeMs ?? 450)
      return { spell, result: abilityManager.triggerCompiledSpell(spell, { bypassCooldown: true, ...opts }) }
    },
    castSpokenPhrase: phrase => {
      phraseBuffer.reset()
      const cast = castSpokenPhrase(phraseBuffer, phrase, { grimoireSpells: grimoire.spells || [] })
      if (cast?.status === 'CAST_READY') {
        return { ...cast, result: abilityManager.triggerCompiledSpell(cast.spell, { bypassCooldown: true }) }
      }
      return cast
    },
    runPressureTest: (rounds = 1) => executePressureTest(rounds),
    verifyStateIsolation: () => effekseerBridge.verifyStateIsolation(scene, camera),
    getTelemetry: () => ({
      frameCount,
      totalHits,
      liveFizzleCount,
      triggerHistory,
      voxelHistory,
      activeVoxelConstructs: placedVoxels.length,
      manifestCount: abilityManager.manifestCount,
      dynamicCacheSize: abilityManager.dynamicCacheSize,
      cachedClipCount: motionController.cachedClipCount,
      hudCooldownEntries: spriteLayer.cooldownEntryCount,
      mastery: masteryTracker.snapshot(),
      governor: governor.getSnapshot(),
      effekseerMode: effekseerBridge.mode,
      resetStateCount: effekseerBridge.resetStateCount,
      activeStyleCartridge: styleAdapter.activeStyleId,
      trackedStyleMaterials: styleAdapter.trackedMaterialCount,
      loadedAtlases: spriteLayer.loadedAtlasCount,
      clipSources: Object.fromEntries(manifest.abilities.map(a => [a.id, motionController.getClipSource(a.id)])),
      glError: gl.getError(),
    }),
  }
}

boot().catch(err => {
  console.error('[HexGenieOS Ability Runtime]', err)
  const el = document.getElementById('status-line')
  if (el) el.textContent = `Boot failed: ${err.message}`
})
