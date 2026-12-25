import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {join} from 'node:path'

import {GODS} from '../../scaffold/interface/genesis/arena/roster.mjs'
import {
  STRATA,
  ZONES,
  ZONE_ORDER,
  ZONE_BY_ID,
  CONNECTIONS,
  getZoneForGod,
  getConnectionsForZone,
  seatPositionForGod,
  validateWorldTreeConfig,
} from '../src/world/zones.js'
import {
  THEMES,
  THEME_IDS,
  DEFAULT_THEME,
  THEME_STORAGE_KEY,
  normalizeTheme,
  nextTheme,
  readSavedTheme,
  saveTheme,
  applyPlaceLighting,
} from '../src/world/themes.js'
import {getScenePanelSpec, computeAspectCrop, createCharacterDiorama} from '../src/world/diorama.js'
import {createThemeMaterials, buildZoneDioramaPlatform} from '../src/world/landmarks.js'
import {buildConnectors} from '../src/world/connectors.js'
import {createRealmBackdrop, REALM_BACKDROP_RADIUS, REALM_ROOMS, createGodRoomForRealm, validateGodRealmRoom} from '../src/world/realms/index.js'
import {GOD_PROFILES, createGodInteractionController} from '../src/world/god-interaction.js'
import {createGeometryTracker, buildPerimeterShell} from '../src/world/shells.js'
import {createRoomAcoustics} from '../src/world/acoustics.js'

const threePath = join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3', 'node_modules/three/build/three.module.js')
const THREE = await import(pathToFileURL(threePath).href)

test('zones: 13 zones across 5 vertical strata + central spine with exact 1:1 24-god coverage', () => {
  const check = validateWorldTreeConfig(GODS)
  assert.equal(check.ok, true, check.errors.join('; '))
  assert.equal(ZONES.length, 13)
  assert.equal(ZONE_ORDER.length, 13)
  const elevations = new Set(ZONES.map(z => z.stratum))
  assert.deepEqual([...elevations].sort((a, b) => a - b), [-1, 0, 1, 2, 3, 4])
  assert.equal(STRATA.some(s => s.id === 'spine'), true)
  assert.equal(ZONE_BY_ID.file_system.tier, 'spine')
  assert.deepEqual(ZONE_BY_ID.file_system.spans, [-1, 4])

  // Non-overlapping god seat positions on every platform
  for (const g1 of GODS) {
    assert.ok(getZoneForGod(g1), `missing zone for ${g1}`)
    const p1 = seatPositionForGod(g1)
    assert.ok(p1.every(Number.isFinite))
    for (const g2 of GODS) {
      if (g1 >= g2) continue
      const p2 = seatPositionForGod(g2)
      const dist = Math.hypot(p1[0] - p2[0], p1[1] - p2[1], p1[2] - p2[2])
      assert.ok(dist >= 1.2, `seats too close: ${g1} and ${g2} (${dist.toFixed(2)})`)
    }
  }
})

test('connectors config: required storytelling paths exist with valid endpoints', () => {
  const hasPair = (a, b) => CONNECTIONS.some(c => (c.from === a && c.to === b) || (c.from === b && c.to === a))
  const required = [
    ['terminal', 'kernel'],
    ['kernel', 'telemetry'],
    ['telemetry', 'hive_ai'],
    ['file_system', 'notes'],
    ['file_system', 'creative'],
    ['file_system', 'backup'],
    ['security', 'kernel'],
    ['security', 'comms'],
  ]
  for (const [a, b] of required) {
    assert.ok(hasPair(a, b), `missing required storytelling connection ${a} <-> ${b}`)
  }
  assert.ok(getConnectionsForZone('file_system').length >= 4)
})

test('themes: Arcane and Steampunk presets complete, normalized, and storage-safe', () => {
  assert.deepEqual(THEME_IDS, ['arcane', 'steampunk'])
  assert.equal(DEFAULT_THEME, 'arcane')
  assert.equal(normalizeTheme('steampunk'), 'steampunk')
  assert.equal(normalizeTheme('unknown'), 'arcane')
  assert.equal(nextTheme('arcane'), 'steampunk')
  assert.equal(nextTheme('steampunk'), 'arcane')

  for (const id of THEME_IDS) {
    const t = THEMES[id]
    assert.equal(t.sky.length, 4)
    assert.ok(Object.keys(t.materials).length >= 16)
    assert.ok(Object.keys(t.conduits).length >= 6)
  }

  const mem = new Map()
  const store = {getItem: k => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v)}
  assert.equal(readSavedTheme(store), 'arcane')
  assert.equal(saveTheme(store, 'steampunk'), true)
  assert.equal(mem.get(THEME_STORAGE_KEY), 'steampunk')
  assert.equal(readSavedTheme(store), 'steampunk')
  assert.equal(readSavedTheme({getItem() { throw new Error('denied') }}), 'arcane')
  assert.equal(saveTheme({setItem() { throw new Error('quota') }}, 'steampunk'), false)
})

test('diorama: UV crop math valid for all 24 gods and CharacterDiorama disposes idempotently', () => {
  for (const god of GODS) {
    for (const idx of [1, 4, 10]) {
      const spec = getScenePanelSpec(god, idx)
      assert.ok(spec, `missing spec for ${god}`)
      const [x, y, w, h] = spec.uv
      assert.ok(x >= 0 && y >= 0 && w > 100 && h > 50, `bad uv for ${god} #${idx}: ${spec.uv}`)
      assert.ok(x + w <= 1280 && y + h <= 720, `uv out of bounds for ${god} #${idx}: ${spec.uv}`)
    }
  }

  const dio = createCharacterDiorama(THREE, {godId: 'poseidon', sceneIndex: 4, includeLight: true})
  assert.ok(dio.group.isGroup)
  assert.ok(dio.foreground.isGroup)
  assert.ok(dio.light?.isPointLight)
  assert.equal(dio.getInfo().godId, 'poseidon')
  assert.equal(dio.getInfo().sceneIndex, 4)

  const changed = dio.setScene(8)
  assert.equal(changed.index, 8)
  dio.setGod('hephaestus', 3)
  assert.equal(dio.getInfo().godId, 'hephaestus')
  assert.equal(dio.getInfo().sceneIndex, 3)
  dio.setAccent('#ff6e2b')
  assert.equal(dio.getInfo().accent, '#ff6e2b')

  // Flipped UVs on backplate ensure left-to-right viewing from +Z; BackSide culls from behind (I1).
  assert.ok(dio.backplate.geometry.attributes.uv.count > 0)
  assert.equal(dio.backplate.material.side, THREE.BackSide)

  // Aspect-preserving centre-crop (I2): wider and taller sources match targetAspect exactly.
  const wide = computeAspectCrop([10, 20, 600, 100], 3.5)
  assert.ok(Math.abs(wide[2] / wide[3] - 3.5) < 1e-6)
  assert.ok(wide[0] >= 10 && wide[0] + wide[2] <= 610 && wide[1] === 20 && wide[3] === 100)
  const tall = computeAspectCrop([0, 0, 100, 200], 2.0)
  assert.ok(Math.abs(tall[2] / tall[3] - 2.0) < 1e-6)
  assert.ok(tall[0] === 0 && tall[2] === 100 && tall[1] >= 0 && tall[1] + tall[3] <= 200)

  dio.setTitle('Updated Realm', 'Updated Subtitle')
  assert.equal(dio.getInfo().displayTitle, 'Updated Realm')

  dio.dispose()
  dio.dispose() // idempotent
})

test('landmarks: all 13 zones build, swap themes, animate with live telemetry, freeze, and dispose cleanly', () => {
  const mats = createThemeMaterials(THREE, 'arcane')
  const built = ZONES.map(zone => buildZoneDioramaPlatform(THREE, zone, mats, {lean: false}))
  assert.equal(built.length, 13)

  const sampleTelemetry = {gpu: {load_pct: 82, vram_used_gb: 11.4, vram_total_gb: 16.0, temp_c: 71}}
  for (const ctrl of built) {
    assert.ok(ctrl.group.isGroup)
    assert.equal(ctrl.hitMesh.userData.zone, ctrl.id)
    ctrl.setHovered(true)
    ctrl.setActive(true)
    ctrl.update(0.016, 1.0, {frozen: false, telemetry: sampleTelemetry})
    ctrl.trigger(ZONE_BY_ID[ctrl.id].hook.action)
    ctrl.update(0.05, 1.1, {frozen: true, telemetry: sampleTelemetry})
    ctrl.setTheme('steampunk')
    ctrl.update(0.016, 1.2, {frozen: false, telemetry: sampleTelemetry})
    ctrl.setTheme('arcane')
    ctrl.dispose()
    ctrl.dispose()
  }
  mats.applyTheme('steampunk')
  assert.equal(mats.theme, 'steampunk')
  mats.dispose()
})

test('B1 telemetry honesty: null telemetry parks/hides gauge needles and surge never skews live readings', () => {
  const mats = createThemeMaterials(THREE, 'arcane')
  const ctrl = buildZoneDioramaPlatform(THREE, ZONE_BY_ID.telemetry, mats, {lean: false})
  const needles = [0, 1, 2].map(i => ctrl.group.getObjectByName(`gauge-needle-${i}`))
  assert.ok(needles.every(Boolean))

  ctrl.trigger('surge_telemetry')
  for (let s = 0; s < 10; s++) ctrl.update(0.1, s * 0.1, {frozen: false, telemetry: null})
  for (const n of needles) {
    assert.equal(n.visible, false)
    assert.equal(n.rotation.z, 1.9)
  }

  // Partial telemetry: only load_pct present; VRAM and temp stay hidden & parked.
  ctrl.update(0.1, 1.0, {frozen: false, telemetry: {gpu: {load_pct: 50, vram_used_gb: null, vram_total_gb: 16, temp_c: null}}})
  assert.equal(needles[0].visible, true)
  assert.equal(needles[1].visible, false)
  assert.equal(needles[2].visible, false)

  // Full telemetry: surge must not perturb needle away from exact target angle.
  const exact = {gpu: {load_pct: 75, vram_used_gb: 8, vram_total_gb: 16, temp_c: 60}}
  ctrl.trigger('surge_telemetry')
  for (let s = 0; s < 40; s++) ctrl.update(0.1, s * 0.1, {frozen: false, telemetry: exact})
  const expected = [(0.5 - 0.75) * 3.8, (0.5 - 0.5) * 3.8, (0.5 - 0.5) * 3.8]
  needles.forEach((n, i) => {
    assert.equal(n.visible, true)
    assert.ok(Math.abs(n.rotation.z - expected[i]) < 1e-3, `needle ${i} drifted: ${n.rotation.z} vs ${expected[i]}`)
  })

  ctrl.dispose()
  mats.dispose()
})

test('B2 theme parenting: theme-exclusive props only appear in their owning theme', () => {
  const effectiveVisible = node => {
    for (let cur = node; cur; cur = cur.parent) {
      if (!cur.visible) return false
    }
    return true
  }
  const mats = createThemeMaterials(THREE, 'arcane')
  const arcade = buildZoneDioramaPlatform(THREE, ZONE_BY_ID.arcade, mats)
  const sound = buildZoneDioramaPlatform(THREE, ZONE_BY_ID.sound, mats)
  const comms = buildZoneDioramaPlatform(THREE, ZONE_BY_ID.comms, mats)
  const telemetry = buildZoneDioramaPlatform(THREE, ZONE_BY_ID.telemetry, mats)

  assert.ok(arcade.group.getObjectByName('steampunk-only').children.length >= 2)
  assert.equal(effectiveVisible(arcade.group.getObjectByName('ferris-wheel')), false)
  assert.equal(effectiveVisible(arcade.group.getObjectByName('carousel')), false)
  assert.equal(effectiveVisible(comms.group.getObjectByName('moored-airship')), false)
  assert.equal(effectiveVisible(telemetry.group.getObjectByName('steam-puff-0')), false)
  assert.equal(effectiveVisible(sound.group.getObjectByName('harp-column')), true)

  arcade.setTheme('steampunk')
  sound.setTheme('steampunk')
  comms.setTheme('steampunk')
  telemetry.setTheme('steampunk')
  assert.equal(effectiveVisible(arcade.group.getObjectByName('ferris-wheel')), true)
  assert.equal(effectiveVisible(arcade.group.getObjectByName('carousel')), true)
  assert.equal(effectiveVisible(comms.group.getObjectByName('moored-airship')), true)
  assert.equal(effectiveVisible(telemetry.group.getObjectByName('steam-puff-0')), true)
  assert.equal(effectiveVisible(sound.group.getObjectByName('harp-column')), false)

  arcade.dispose(); sound.dispose(); comms.dispose(); telemetry.dispose(); mats.dispose()
})

test('B3 initial lighting: applyPlaceLighting matches identically across init and swap, and createTree calls it', () => {
  const treeSrc = readFileSync(join(import.meta.dirname, '../src/world/tree.js'), 'utf8')
  const initSlice = treeSrc.slice(treeSrc.indexOf('export function createTree'), treeSrc.indexOf('const mats = createThemeMaterials'))
  assert.ok(initSlice.includes('applyPlaceLighting(place, currentTheme)'), 'createTree must apply initial theme lighting before returning')

  const stageSrc = readFileSync(join(import.meta.dirname, '../src/world/stage.js'), 'utf8')
  assert.ok(stageSrc.includes('place.envTarget?.dispose?.()'), 'stage.light must dispose previous PMREM render target')

  const place = {
    sun: new THREE.DirectionalLight('#ffffff', 1),
    fill: new THREE.HemisphereLight('#ffffff', '#000000', 1),
  }
  applyPlaceLighting(place, 'steampunk')
  const snap = [
    place.sun.color.getHexString(),
    place.sun.intensity,
    place.fill.color.getHexString(),
    place.fill.groundColor.getHexString(),
    place.fill.intensity,
  ]
  applyPlaceLighting(place, 'arcane')
  assert.notEqual(place.sun.color.getHexString(), snap[0])
  applyPlaceLighting(place, 'steampunk')
  assert.deepEqual([
    place.sun.color.getHexString(),
    place.sun.intensity,
    place.fill.color.getHexString(),
    place.fill.groundColor.getHexString(),
    place.fill.intensity,
  ], snap)
})

test('connectors: spiral staircase, 15 conduits, honest activity-gated orbs, pulse, theme swap, and dispose', () => {
  const mats = createThemeMaterials(THREE, 'arcane')
  const conn = buildConnectors(THREE, {mats, initialTheme: 'arcane', lean: false})
  assert.equal(conn.count, CONNECTIONS.length)
  const orbs = conn.group.children.find(c => c.isInstancedMesh)
  assert.ok(orbs)

  // I3: idle/offline state renders zero orbs (no fabricated live traffic).
  conn.update(0.016, 1.5, {frozen: false, telemetryLive: false})
  assert.equal(orbs.count, 0)

  // Live telemetry activates telemetry conduits only.
  conn.update(0.016, 1.6, {frozen: false, telemetryLive: true})
  assert.equal(orbs.count, 4)

  // Active job zones activate touching conduits.
  conn.update(0.016, 1.7, {frozen: false, telemetryLive: false, activeZones: new Set(['backup'])})
  assert.ok(orbs.count >= 2)

  // Explicit pulses always render until completion.
  assert.equal(conn.pulse('terminal', 'kernel', '#ff7020'), true)
  assert.equal(conn.pulse('creative', 'browser', '#ffd878'), true) // fallback arc
  conn.update(0.016, 1.8, {frozen: false, telemetryLive: false})
  assert.equal(orbs.count, 2)
  conn.setTheme('steampunk')
  conn.update(0.016, 1.9, {frozen: true, telemetryLive: false})
  assert.equal(orbs.count, 2)
  conn.dispose()
  conn.dispose()
  mats.dispose()
})

test('realm backdrop: all scenery stays strictly outside column caps (r >= 8.95) and updates title', () => {
  const backdrop = createRealmBackdrop(THREE, {godId: 'poseidon', theme: 'arcane'})
  assert.ok(REALM_BACKDROP_RADIUS >= 9.0)
  backdrop.group.updateMatrixWorld(true)

  const v = new THREE.Vector3()
  backdrop.group.traverse(node => {
    if (!node.isMesh || !node.geometry?.attributes?.position) return
    const pos = node.geometry.attributes.position
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i).applyMatrix4(node.matrixWorld)
      const radial = Math.hypot(v.x, v.z)
      assert.ok(radial >= 8.95, `realm backdrop mesh ${node.name} intrudes inside r=${radial.toFixed(2)}`)
    }
  })

  backdrop.setGod('hephaestus', 3)
  assert.equal(backdrop.getInfo().godId, 'hephaestus')
  assert.equal(backdrop.getInfo().displayTitle, 'Terminal Realm')
  backdrop.setTheme('steampunk')
  backdrop.update(2.0, false)
  backdrop.update(2.5, true)
  backdrop.dispose()
  backdrop.dispose()
})

test('god-interaction: all 24 gods profiled, priority order enforced, and frozen halts phase', () => {
  for (const g of GODS) {
    assert.ok(GOD_PROFILES[g], `missing GOD_PROFILES entry for ${g}`)
    assert.equal(GOD_PROFILES[g].zoneId, getZoneForGod(g).id)
  }
  const ix = createGodInteractionController('atlas')
  assert.equal(ix.step(0.1, {}).state, 'IDLE')
  assert.equal(ix.step(0.1, {telemetryActive: true}).state, 'TELEMETRY_ACTIVE')
  assert.equal(ix.step(0.1, {telemetryActive: true, focused: true}).state, 'USER_FOCUS')
  ix.triggerHandoff('hive_ai')
  const h = ix.step(0.1, {telemetryActive: true, focused: true})
  assert.equal(h.state, 'HANDOFF')
  assert.equal(h.handoffTarget, 'hive_ai')
  const phaseBefore = h.phase
  const pulseBefore = h.handoffPulse
  const f = ix.step(0.5, {frozen: true, focused: true})
  assert.equal(f.phase, phaseBefore)
  assert.equal(f.handoffPulse, pulseBefore)
})

test('shells: wallArc BackSide clones stay color-synchronized on theme swap', () => {
  const mats = createThemeMaterials(THREE, 'arcane')
  const group = new THREE.Group()
  const k = createGeometryTracker(THREE, group, mats, false)
  buildPerimeterShell(THREE, k, {style: 'curved_library', radius: 9.25, height: 4.0, parent: group})
  const sideWalls = []
  group.traverse(node => {
    if (node.isMesh && node.material?.side === THREE.BackSide) sideWalls.push(node.material)
  })
  assert.ok(sideWalls.length >= 4)
  mats.applyTheme('steampunk')
  k.setTheme('steampunk')
  const expectedStone = mats.stone.color.getHexString()
  const expectedIron = mats.iron.color.getHexString()
  const expectedWood = mats.wood.color.getHexString()
  const allowed = new Set([expectedStone, expectedIron, expectedWood])
  assert.ok(sideWalls.every(m => allowed.has(m.color.getHexString())), `unsynced BackSide wall colors: ${sideWalls.map(m => m.color.getHexString()).join(', ')}`)
  k.dispose()
  mats.dispose()
})

test('realm rooms: all 24 gods validate across both themes and lean modes with zero sub-floor clipping', () => {
  const effectiveVisible = node => {
    for (let cur = node; cur; cur = cur.parent) {
      if (!cur.visible) return false
    }
    return true
  }
  const missing = GODS.filter(g => !REALM_ROOMS[g])
  assert.deepEqual(missing, [])
  assert.equal(Object.keys(REALM_ROOMS).length, 24)

  const mats = createThemeMaterials(THREE, 'arcane')
  const sample = {gpu: {load_pct: 60, vram_used_gb: 8, vram_total_gb: 16, temp_c: 62}}
  const pt = new THREE.Vector3()

  for (const g of GODS) {
    for (const theme of ['arcane', 'steampunk']) {
      mats.applyTheme(theme)
      for (const lean of [false, true]) {
        const room = createGodRoomForRealm(THREE, g, {mats, lean, theme})
        assert.ok(room, `failed to build room for ${g}`)
        const pre = validateGodRealmRoom(THREE, room)
        assert.equal(pre.ok, true, `${g} ${theme} lean=${lean} pre: ${pre.errors.join('; ')}`)

        room.update(0.05, 1.0, {focused: false, working: false, telemetry: null})
        room.update(0.05, 1.1, {focused: true, working: true, telemetry: sample})
        room.trigger('workstation')
        room.trigger('entrance')
        room.update(0.05, 1.2, {frozen: true, telemetry: null})
        const nextTheme = theme === 'arcane' ? 'steampunk' : 'arcane'
        mats.applyTheme(nextTheme)
        room.setTheme(nextTheme)

        const post = validateGodRealmRoom(THREE, room)
        assert.equal(post.ok, true, `${g} ${theme} lean=${lean} post: ${post.errors.join('; ')}`)

        room.group.updateMatrixWorld(true)
        room.group.traverse(n => {
          if (n.name === 'arcane-only') assert.equal(effectiveVisible(n), nextTheme === 'arcane')
          if (n.name === 'steampunk-only') assert.equal(effectiveVisible(n), nextTheme === 'steampunk')
          if (!n.isMesh || !n.geometry?.attributes?.position) return
          const pos = n.geometry.attributes.position
          const checkOuterClear = n.material?.side !== THREE.BackSide
          for (let i = 0; i < pos.count; i++) {
            pt.fromBufferAttribute(pos, i).applyMatrix4(n.matrixWorld)
            assert.ok(pt.y >= -0.05, `${g} ${n.name || n.parent?.name} dips below floor: y=${pt.y.toFixed(3)}`)
            if (checkOuterClear && pt.y > 0.12 && Math.hypot(pt.x, pt.z) >= 6.25) {
              const ang = Math.abs(Math.atan2(pt.x, -pt.z))
              assert.ok(ang >= 0.974, `${g} ${theme} lean=${lean} outer mesh ${n.name || n.parent?.name} blocks rear/diorama at ang=${ang.toFixed(3)}`)
            }
            if (!lean && pt.y >= 0 && pt.y <= 6.4) {
              for (let c = 0; c < 12; c++) {
                const ca = c / 12 * 6.283 + 0.26
                const cx = Math.sin(ca) * 8.3
                const cz = Math.cos(ca) * 8.3
                const cd = Math.hypot(pt.x - cx, pt.z - cz)
                assert.ok(cd >= 0.52, `${g} ${theme} ${n.name || n.parent?.name} intersects column ${c} (d=${cd.toFixed(3)})`)
              }
            }
          }
        })
        room.dispose()
        room.dispose()
      }
    }
  }
  mats.dispose()
})

test('realm telemetry honesty: atlas needles & steam puffs and sun_wukong Ruyi staff honor null telemetry', () => {
  const effectiveVisible = node => {
    for (let cur = node; cur; cur = cur.parent) {
      if (!cur.visible) return false
    }
    return true
  }
  const mats = createThemeMaterials(THREE, 'arcane')
  const atlas = createGodRoomForRealm(THREE, 'atlas', {mats, lean: false, theme: 'arcane'})
  const needles = [0, 1, 2].map(i => atlas.group.getObjectByName(`atlas-needle-${i}`))
  assert.ok(needles.every(Boolean))
  assert.equal(effectiveVisible(atlas.group.getObjectByName('steam-puff-0')), false)
  atlas.group.updateMatrixWorld(true)
  const wPos = new THREE.Vector3()
  for (const n of needles) {
    n.getWorldPosition(wPos)
    assert.ok(Math.abs(wPos.x) > 0.65, `atlas needle ${n.name} hidden behind god at x=${wPos.x.toFixed(2)}`)
  }
  atlas.trigger('workstation')
  assert.equal(atlas.interaction.getSnapshot().state, 'TELEMETRY_ACTIVE')
  for (let i = 0; i < 8; i++) atlas.update(0.1, i * 0.1, {telemetry: null})
  for (const n of needles) {
    assert.equal(n.visible, false)
    assert.equal(n.rotation.z, 1.9)
  }
  for (let i = 0; i < 20; i++) atlas.update(0.1, i * 0.1, {telemetry: {gpu: {load_pct: 50, vram_used_gb: 4, vram_total_gb: 16, temp_c: 60}}})
  assert.equal(needles[0].visible, true)
  assert.equal(needles[1].visible, true)
  assert.equal(needles[2].visible, true)
  atlas.setTheme('steampunk')
  assert.equal(effectiveVisible(atlas.group.getObjectByName('steam-puff-0')), true)
  atlas.dispose()

  const wukong = createGodRoomForRealm(THREE, 'sun_wukong', {mats, lean: false, theme: 'arcane'})
  const shaft = wukong.group.getObjectByName('ruyi-staff-extensible')
  const stripA = wukong.group.getObjectByName('ruyi-glow-strip-a')
  const stripB = wukong.group.getObjectByName('ruyi-glow-strip-b')
  assert.ok(shaft && stripA && stripB)
  assert.equal(stripA.visible, false)
  assert.equal(stripB.visible, false)
  for (let i = 0; i < 10; i++) wukong.update(0.1, i * 0.1, {telemetry: null})
  assert.ok(Math.abs(shaft.scale.y - 1.05) < 1e-4)
  assert.equal(stripA.visible, false)
  for (let i = 0; i < 10; i++) wukong.update(0.1, i * 0.1, {telemetry: {gpu: {vram_used_gb: NaN, vram_total_gb: 0}}})
  assert.ok(Math.abs(shaft.scale.y - 1.05) < 1e-4)
  assert.equal(stripA.visible, false)
  for (let i = 0; i < 30; i++) wukong.update(0.1, i * 0.1, {telemetry: {gpu: {vram_used_gb: 12, vram_total_gb: 16}}})
  assert.ok(Math.abs(shaft.scale.y - 1.8875) < 1e-2, `unexpected staff length: ${shaft.scale.y}`)
  assert.equal(stripA.visible, true)
  assert.equal(stripB.visible, true)
  wukong.dispose()
  mats.dispose()
})

test('level 0 upgrades: shells, entrances, terminal ruyi-staff null-honesty, and connector theme meshes', () => {
  const mats = createThemeMaterials(THREE, 'arcane')
  for (const z of ZONES) {
    const ctrl = buildZoneDioramaPlatform(THREE, z, mats, {lean: false})
    assert.ok(ctrl.group.getObjectByName(`shell-${z.shellStyle}`), `missing shell on ${z.id}`)
    assert.ok(ctrl.group.getObjectByName(`entrance-${z.entranceId}`), `missing entrance on ${z.id}`)
    if (z.id === 'terminal') {
      const staff = ctrl.group.getObjectByName('ruyi-staff')
      const glowBand = ctrl.group.getObjectByName('ruyi-glow-band')
      assert.ok(staff && glowBand)
      assert.equal(glowBand.visible, false)
      for (let i = 0; i < 10; i++) ctrl.update(0.1, i * 0.1, {telemetry: null})
      assert.ok(Math.abs(staff.scale.y - 1.0) < 1e-3)
      assert.equal(glowBand.visible, false)
      ctrl.update(0.1, 1.1, {telemetry: {gpu: {vram_used_gb: null, vram_total_gb: 16}}})
      assert.equal(glowBand.visible, false)
      ctrl.update(0.1, 1.2, {telemetry: {gpu: {vram_used_gb: 8, vram_total_gb: 16}}})
      assert.equal(glowBand.visible, true)
    }
    ctrl.dispose()
  }
  const conn = buildConnectors(THREE, {mats, initialTheme: 'arcane', lean: false})
  assert.equal(conn.group.getObjectByName('conduit-vein-nodes').visible, true)
  assert.equal(conn.group.getObjectByName('conduit-pipe-collars').visible, false)
  conn.setTheme('steampunk')
  assert.equal(conn.group.getObjectByName('conduit-vein-nodes').visible, false)
  assert.equal(conn.group.getObjectByName('conduit-pipe-collars').visible, true)
  const orbs = conn.group.children.find(c => c.isInstancedMesh)
  conn.update(0.016, 1.0, {frozen: false, telemetryLive: false})
  assert.equal(orbs.count, 0)
  conn.dispose()
  mats.dispose()

  const realmSrc = readFileSync(join(import.meta.dirname, '../src/world/realm.js'), 'utf8')
  assert.ok(realmSrc.includes('applyPlaceLighting(place, currentTheme)'), 'realm must apply theme lighting')
  assert.ok(realmSrc.includes('activeRoom.group.removeFromParent()'), 'realm must detach activeRoom before dispose')
  const treeSrc = readFileSync(join(import.meta.dirname, '../src/world/tree.js'), 'utf8')
  assert.match(treeSrc, /if \(!frozen\) \{\s+const baseYaw/, 'tree must freeze god yaw turning')
})

test('acoustics: silent when disabled and disposes cleanly', () => {
  const ac = createRoomAcoustics()
  assert.equal(ac.on, false)
  assert.equal(ac.playCue('hive_ai'), false)
  ac.dispose()
  ac.dispose()
})
