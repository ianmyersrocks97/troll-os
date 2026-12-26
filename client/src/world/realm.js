// Level 1, a god's realm: the god at the anvil in the middle, the queue as standing slabs round it,
// each step of a job a small stone, custom 4-layer god room props, plus a panoramic CharacterDiorama wall strictly outside the columns (r >= 9.05).
import {THREE, detail, createPlace, setPlaceSky, label} from './stage.js'
import {GODS, loadGod, colourOf} from './gods.js'
import {THEMES, DEFAULT_THEME, normalizeTheme, applyPlaceLighting} from './themes.js'
import {createClothSystem} from './sandbox/cloth.js'
import {PRINT} from './sandbox/printed-body.js'
import {createPrintedAir} from './sandbox/printed-air.js'
import {createThemeMaterials} from './landmarks.js'
import {createRealmBackdrop, createGodRoomForRealm} from './realms/index.js'
import {getRealmConfig} from './realms/realm-config.js'
import {createRealmArchitecture, createRealmLightRig, COLUMN_COUNT} from './realms/realm-architecture.js'
import {RealmCameraController} from './realms/realm-camera.js'
import {disposeFloorPBRCache} from './realms/procedural-pbr.js'

const SLABS = 7, STONES = 24, REALM_ENV_INTENSITY = 0.10
export const FILL = {queued: '#7d6f9c', running: '#ffc27a', done: '#6ff0da', failed: '#ff5d7c', cancelled: '#4c4460'}
export function createRealm({lean, initialTheme = DEFAULT_THEME, onAsciiChange = null}) {
  const place = createPlace('realm', lean), {scene} = place, tint = {value: new THREE.Color('#fff')}
  place.envIntensity = REALM_ENV_INTENSITY
  let currentTheme = normalizeTheme(initialTheme)
  let asciiEnabled = true
  let diving = false
  const floorPBRCache = new Map()
  const lightRig = createRealmLightRig(THREE, {lean})
  scene.add(lightRig.group)
  const mats = createThemeMaterials(THREE, currentTheme)
  const realmGeos = [], realmMats = [], realmTextures = []
  const trackGeo = g => { realmGeos.push(g); return g }
  const trackMat = m => { realmMats.push(m); return m }
  const stone = detail(new THREE.MeshStandardMaterial({color: '#8d86a6', roughness: 0.85, metalness: 0.08}), {uniforms: {uTint: tint, uTime: place.time}, fragment: `
float r=length(vAt.xz),a=atan(vAt.z,vAt.x);vec2 tile=vec2(floor(r/1.1),0.);tile.y=floor(a*(tile.x+1.)*1.6);vec2 f=vec2(fract(r/1.1),fract(a*(tile.x+1.)*1.6));
float joint=smoothstep(.0,.05,min(min(f.x,1.-f.x),min(f.y,1.-f.y)));diffuseColor.rgb*=(.55+.6*h21(tile))*mix(.35,1.,joint)*(.7+.6*fbm(vAt.xz*3.+vAt.y));
float ring=smoothstep(.05,.0,abs(r-6.1))+smoothstep(.05,.0,abs(r-2.1));totalEmissiveRadiance+=uTint*ring*(.8+.3*sin(a*12.+uTime*2.))*step(-.2,vAt.y);`})
  const mesh = (g, m = stone) => { const x = new THREE.Mesh(g, m); x.castShadow = x.receiveShadow = !lean; scene.add(x); return x }
  const floorGeo = trackGeo(new THREE.CylinderGeometry(9.4, 7, 1.6, 48, 2))
  const floorMesh = mesh(floorGeo)
  floorMesh.position.y = -0.8
  floorMesh.castShadow = false
  floorMesh.receiveShadow = !lean
  const backdrop = createRealmBackdrop(THREE, {godId: 'golem', theme: currentTheme, lean})
  if (backdrop.diorama?.backplate?.material) backdrop.diorama.backplate.material.emissiveIntensity = 0.56
  if (backdrop.diorama?.light) backdrop.diorama.light.intensity = 2.4
  scene.add(backdrop.group)

  // Four long banners in the god's colour hang down the pillars behind him.
  const cloth = createClothSystem({THREE, scene, lean}), banners = [4, 5, 6, 7].map(i => { const a = i / COLUMN_COUNT * Math.PI * 2 + .26; return cloth.addBanner({x: Math.sin(a) * 7.35, y: 6.3, z: Math.cos(a) * 7.35, yaw: a + Math.PI, width: 1.15, height: 4.6}) })
  // Mist lies on the floor between the pillars, lit by the god's own lamps.
  const air = createPrintedAir({THREE, scene, time: place.time, sky: place.skyUniforms, lean, clouds: false, mist: {centre: [0, 0, 0], box: [21, 2.1, 21], count: 60000, size: .62, dense: .75, wind: [.16, .07], scale: .22, bare: .40}})
  const hsl = {}
  const shove = push => { air.stir(0, 0, push * .4); for (const b of banners) cloth.impulse({x: b.centre.x * .8, y: 2.6, z: b.centre.z * .8}, 3, push) }

  const bodyGeo = trackGeo(new THREE.BoxGeometry(1.5, 2.3, 0.22))
  const faceGeo = trackGeo(new THREE.PlaneGeometry(1.32, 1.65))
  const barGeo = trackGeo(new THREE.BoxGeometry(1.3, 0.12, 0.06))
  const stepGeo = trackGeo(new THREE.BoxGeometry(0.13, 0.13, 0.13))
  const slabs = Array.from({length: SLABS}, () => {
    const group = new THREE.Group(), tex = label('', {w: 512, h: 640, size: 46})
    realmTextures.push(tex)
    const faceMat = trackMat(new THREE.MeshBasicMaterial({map: tex, toneMapped: false}))
    const barMat = trackMat(new THREE.MeshBasicMaterial())
    const stepMat = trackMat(new THREE.MeshStandardMaterial({roughness: 0.4}))
    const body = new THREE.Mesh(bodyGeo, stone)
    const face = new THREE.Mesh(faceGeo, faceMat)
    body.position.y = 1.3; body.castShadow = !lean; face.position.set(0, 1.52, 0.12)
    const bar = new THREE.Mesh(barGeo, barMat); bar.position.set(0, 0.42, 0.13)
    const steps = new THREE.InstancedMesh(stepGeo, stepMat, STONES)
    steps.position.set(-0.62, 0.06, 0.5); steps.count = 0; steps.frustumCulled = false
    group.add(body, face, bar, steps); scene.add(group)
    return {group, tex, bar, steps, body, was: ''}
  })
  let actor = null, god = null, activeRoom = null, architecture = null, coming = 0, shown = [], disposed = false
  // The middle place is the god's: slabs stand to the left and right of him.
  const spread = i => (i % 2 ? 1 : -1) * (0.42 + Math.floor(i / 2) * 0.36)
  const cameraController = new RealmCameraController(THREE, null)
  // Maintain backwards-compatible eye proxy: reads and writes goal values consistently (M4)
  const eye = {
    get yaw() { return cameraController.azimuthGoal },
    set yaw(v) { if (Number.isFinite(v)) cameraController.azimuthGoal = v },
    get pitch() { return cameraController.getGoalState().pitch },
    set pitch(v) {
      if (!Number.isFinite(v)) return
      const b = cameraController.bounds
      const base = b.minPitchRad + (b.maxPitchRad - b.minPitchRad) * cameraController.zoomGoal
      cameraController.pitchOffsetGoal = Math.max(-0.35, Math.min(0.45, v - base))
    },
    get far() { return cameraController.getGoalState().unpaddedDistance },
    set far(v) {
      if (!Number.isFinite(v)) return
      const b = cameraController.bounds
      cameraController.zoomGoal = Math.max(0, Math.min(1, (v - b.minDistance) / (b.maxDistance - b.minDistance)))
    },
  }
  const o = new THREE.Object3D(), c = new THREE.Color(), ray = new THREE.Raycaster()

  function getActiveConfig() {
    return getRealmConfig(god ?? 'odin')
  }

  function buildAsciiSettings() {
    const cfg = getActiveConfig()
    return {
      // While dived onto a job slab, switch cleanly to engraved press mode so slab text is crisp & legible (B3)
      enabled: asciiEnabled && !diving,
      asciiEnabled,
      diving,
      shadowTint: cfg.asciiShadowTint,
      fogColor: cfg.fog.color,
      atmosFog: 0.34,
      depthNear: 6.5,
      depthFar: 16.5,
      blackThreshold: 0.045,
      contrast: 1.38,
      colorQuantize: 14.0,
      cellWidth: 6.0,
      cellHeight: 9.0,
    }
  }

  function applySunTint() {
    applyPlaceLighting(place, currentTheme)
    const cfg = getActiveConfig()
    // True Dark Falloff (Blueprint §1.1): keep global ambient/hemisphere very low (0.06-0.12)
    // and dial directional fill down to a moody key rim so localized practical lights drive the ASCII glyph ramp.
    const isSteampunk = currentTheme === 'steampunk'
    place.fill.color.set(cfg.ambientLight.color)
    place.fill.groundColor.set(cfg.asciiShadowTint)
    place.fill.intensity = cfg.ambientLight.intensity * (isSteampunk ? 1.15 : 1.0)
    place.sun.color.set(cfg.practicalLights[0]?.color ?? THEMES[currentTheme].sunColor)
    if (god) place.sun.color.lerp(tint.value, 0.32)
    place.sun.intensity = isSteampunk ? 0.52 : 0.44
    scene.environmentIntensity = REALM_ENV_INTENSITY
    if (scene.fog) {
      scene.fog.color.set(cfg.fog.color)
      scene.fog.density = cfg.fog.density
    }
    if (place.skyUniforms) {
      place.skyUniforms.zenith.value.set(cfg.asciiShadowTint)
      place.skyUniforms.high.value.set(cfg.fog.color)
      place.skyUniforms.low.value.set(cfg.ambientLight.color)
      place.skyUniforms.glow.value.set(cfg.practicalLights[0]?.color ?? cfg.ambientLight.color)
    }
  }

  function applyTheme(themeId) {
    if (disposed) return
    currentTheme = normalizeTheme(themeId)
    const cfg = THEMES[currentTheme]
    setPlaceSky(place, cfg.sky, cfg.fogDensity)
    applySunTint()
    stone.color.set(currentTheme === 'steampunk' ? '#c8beb2' : '#d6d2df')
    mats.applyTheme(currentTheme)
    activeRoom?.setTheme?.(currentTheme)
    backdrop.setTheme(currentTheme)
  }
  applyTheme(currentTheme)

  return {
    scene, place, eye, cameraController,
    get god() { return god },
    get jobs() { return shown },
    get theme() { return currentTheme },
    setTheme: applyTheme,
    getRealmConfig: getActiveConfig,
    getAsciiSettings: buildAsciiSettings,
    setAsciiMode(enabled) {
      asciiEnabled = Boolean(enabled)
      const s = buildAsciiSettings()
      onAsciiChange?.(s)
      return s
    },
    onWheel(deltaY, sensitivity = 0.0008) {
      return cameraController.onWheel(deltaY, sensitivity)
    },
    orbit(deltaYaw, deltaPitch) {
      cameraController.orbit(deltaYaw, deltaPitch)
    },
    setFocus(worldTarget, zoomLevel, azimuthOffset = 0) {
      cameraController.setFocus(worldTarget, zoomLevel, azimuthOffset)
    },
    getCameraState() {
      return cameraController.getState()
    },
    setBackdropScene(index) { return backdrop.setScene(index) },
    nextBackdropScene(delta = 1) {
      const info = backdrop.getInfo()
      const next = ((info.sceneIndex - 1 + delta) % info.total + info.total) % info.total + 1
      return backdrop.setScene(next)
    },
    getBackdropInfo() { return backdrop.getInfo() },
    getRoomInfo() {
      if (!activeRoom) return null
      const rCfg = getActiveConfig()
      return {
        id: activeRoom.id,
        zoneId: activeRoom.zoneId,
        roomName: activeRoom.roomName,
        entranceName: activeRoom.entranceName,
        culture: activeRoom.culture,
        ceilingType: rCfg.ceilingType,
        pillarStyle: rCfg.pillarStyle,
        asciiShadowTint: rCfg.asciiShadowTint,
        interaction: activeRoom.interaction.getSnapshot(),
      }
    },
    triggerRoomAction(kind = 'workstation') {
      if (!activeRoom) return false
      activeRoom.trigger?.(kind); shove(7)
      return true
    },
    async enter(id) {
      if (disposed || (id === god && actor && activeRoom)) return
      const mine = ++coming
      god = id; actor?.dispose(); actor = null
      if (activeRoom) {
        activeRoom.group.removeFromParent()
        activeRoom.dispose()
        activeRoom = null
      }
      if (architecture) {
        architecture.group.removeFromParent()
        architecture.dispose()
        architecture = null
      }
      activeRoom = createGodRoomForRealm(THREE, id, {mats, lean, theme: currentTheme})
      if (activeRoom) scene.add(activeRoom.group)
      architecture = createRealmArchitecture(THREE, id, {lean, godAccent: colourOf(id), floorPBRCache, lightRig})
      scene.add(architecture.group)
      diving = false
      // Bind procedural PBR maps to floor mesh
      stone.map = architecture.floorPBR.diffuse
      stone.normalMap = architecture.floorPBR.normal
      stone.roughnessMap = architecture.floorPBR.roughness
      stone.metalness = architecture.floorPBR.metalness
      stone.roughness = architecture.floorPBR.roughnessScalar
      stone.needsUpdate = true
      tint.value.set(colourOf(id))
      for (const b of banners) b.mesh.material.color.setHSL(tint.value.getHSL(hsl).h, .52, .2)   // dyed, not lit
      applySunTint()
      const lit = getActiveConfig()
      air.weather({colour: new THREE.Color(lit.fog.color).lerp(tint.value, .12), lit: new THREE.Color(lit.ambientLight.color).lerp(tint.value, .15)})
      air.lamps((lit.practicalLights ?? []).filter(l => l.position).map(l => ({x: l.position[0], y: l.position[1], z: l.position[2], power: .5, colour: l.color})))
      onAsciiChange?.(buildAsciiSettings())
      backdrop.setGod(id)
      cameraController.snapIntro(0.62, 0.48)
      const a = await loadGod(id, lean).catch(e => { console.warn(e); return null })
      if (mine !== coming || disposed) { a?.dispose(); return }
      if (a) { a.root.position.set(0, 0, 0); scene.add(a.root); shove(5) }
      actor = a
    },
    list(jobs) {
      shown = jobs.slice(0, SLABS)
      slabs.forEach((s, i) => {
        const j = shown[i]; s.group.visible = !!j
        if (!j) return
        const a = Math.PI - spread(i); s.group.position.set(Math.sin(a) * 5, 0, Math.cos(a) * 5); s.group.rotation.y = a + Math.PI
        const mark = [j.id, j.state, Math.round(j.progress * 100), j.steps.length].join()
        s.bar.scale.x = Math.max(0.02, j.state === 'done' ? 1 : j.progress); s.bar.position.x = -0.65 * (1 - s.bar.scale.x); s.bar.material.color.set(FILL[j.state]).multiplyScalar(1.3)
        if (mark === s.was) return
        s.was = mark
        const words = j.title.split(' '), lines = ['']; for (const w of words) { if ((lines.at(-1) + w).length > 15) lines.push(''); lines[lines.length - 1] += w + ' ' }
        s.tex.write(...lines.slice(0, 3), j.state + (j.state === 'running' ? ' ' + Math.round(j.progress * 100) + ' %' : ''), j.source === 'hive' ? 'HIVE' : 'workshop')
        s.steps.count = Math.min(STONES, j.steps.length)
        for (let k = 0; k < s.steps.count; k++) { o.position.set(k % 8 * 0.175, 0, Math.floor(k / 8) * 0.2); o.updateMatrix(); s.steps.setMatrixAt(k, o.matrix); s.steps.setColorAt(k, c.set(FILL[j.steps[k].state] ?? FILL.queued)) }
        s.steps.instanceMatrix.needsUpdate = true; if (s.steps.instanceColor) s.steps.instanceColor.needsUpdate = true
      })
    },
    pick(x, y, camera) { ray.setFromCamera({x, y}, camera); const h = ray.intersectObjects(slabs.filter(s => s.group.visible).map(s => s.body))[0]; return h ? shown[slabs.findIndex(s => s.body === h.object)] : null },
    tags: () => shown.map((j, i) => { const g = slabs[i].group.position; return {x: g.x, y: 2.75, z: g.z, text: j.title, small: j.state === 'running' ? `${Math.round(j.progress * 100)} %` : j.state, colour: FILL[j.state], bad: j.state === 'failed', far: 60} }),
    dive(job) {
      const i = shown.indexOf(job)
      if (i >= 0) {
        diving = true
        const g = slabs[i].group.position
        cameraController.setFocus(new THREE.Vector3(g.x * 0.45, 1.55, g.z * 0.45), 0.14, -spread(i) * 0.5)
        onAsciiChange?.(buildAsciiSettings())
      }
    },
    back() {
      const wasDiving = diving
      diving = false
      cameraController.resetZoom(0.48)
      if (wasDiving) onAsciiChange?.(buildAsciiSettings())
    },
    update(dt, camera, {frozen, working, telemetry = null, focused = false}) {
      if (disposed) return
      place.time.value += frozen ? 0 : dt
      cameraController.update(dt, camera)
      architecture?.updateOcclusion?.(camera?.position, cameraController.target)
      if (!frozen) actor?.pose(dt, working ? null : 'meditate', working ? 1 : 0)
      const g = telemetry?.gpu
      const telemetryLive = Boolean(g && (Number.isFinite(g.load_pct) || Number.isFinite(g.vram_used_gb) || Number.isFinite(g.temp_c)))
      activeRoom?.update?.(dt, place.time.value, {
        frozen,
        working,
        focused,
        telemetry,
        telemetryActive: Boolean(activeRoom?.zoneId === 'telemetry' && telemetryLive),
      })
      architecture?.update?.(place.time.value, frozen)
      cloth.update(dt, camera.position, {frozen, pxPerMetreAtOne: PRINT.uPrintPx.value * camera.projectionMatrix.elements[5]})
      backdrop.update(place.time.value, frozen)
    },
    dispose() {
      if (disposed) return
      disposed = true
      place.envTarget?.dispose?.()
      place.envTarget = null
      actor?.dispose()
      actor = null
      if (activeRoom) {
        activeRoom.group.removeFromParent()
        activeRoom.dispose()
        activeRoom = null
      }
      if (architecture) {
        architecture.group.removeFromParent()
        architecture.dispose()
        architecture = null
      }
      stone.map = null; stone.normalMap = null; stone.roughnessMap = null
      lightRig.dispose(); cloth.dispose(); air.dispose()
      disposeFloorPBRCache(floorPBRCache)
      backdrop.dispose()
      mats.dispose()
      stone.dispose()
      for (const s of slabs) s.steps.dispose()
      for (const g of realmGeos) g.dispose()
      for (const m of realmMats) m.dispose()
      for (const t of realmTextures) t.dispose()
    },
  }
}
