import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'

import {GODS} from '../../scaffold/interface/genesis/arena/roster.mjs'
import {
  REALM_CONFIGS,
  FEATURED_REALM_IDS,
  CEILING_TYPES,
  PILLAR_STYLES,
  FLOOR_TEXTURE_IDS,
  getRealmConfig,
} from '../src/world/realms/realm-config.js'
import {RealmCameraController, DEFAULT_CAMERA_BOUNDS} from '../src/world/realms/realm-camera.js'
import {createProceduralFloorPBR, disposeFloorPBRCache} from '../src/world/realms/procedural-pbr.js'
import {
  createRealmArchitecture,
  resolveSafePropPositions,
  getJobSlabFootprints,
  propHitsAnySlab,
  isPillarOccludingSightline,
} from '../src/world/realms/realm-architecture.js'
import {
  DEFAULT_ASCII_RAMP,
  FULL_REALM_GLYPHS,
  DEFAULT_REALM_ASCII_UNIFORMS,
  LIVE_REALM_PRESS_FRAGMENT,
  pickRealmEdgeStroke,
  createAsciiAtlasTexture,
} from '../src/world/realms/ascii-shader.js'

const threePath = join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3', 'node_modules/three/build/three.module.js')
const THREE = await import(pathToFileURL(threePath).href)

test('realmConfig: covers all 24 gods with exact Blueprint specs for the 6 featured realms', () => {
  assert.equal(Object.keys(REALM_CONFIGS).length, 24)
  for (const g of GODS) {
    const cfg = REALM_CONFIGS[g]
    assert.ok(cfg, `missing REALM_CONFIGS entry for ${g}`)
    assert.equal(cfg.id, g)
    assert.ok(CEILING_TYPES.includes(cfg.ceilingType), `invalid ceilingType on ${g}: ${cfg.ceilingType}`)
    assert.ok(PILLAR_STYLES.includes(cfg.pillarStyle), `invalid pillarStyle on ${g}: ${cfg.pillarStyle}`)
    assert.ok(FLOOR_TEXTURE_IDS.includes(cfg.floorTexturePolyHavenId), `invalid floor texture on ${g}`)
    assert.ok(cfg.ambientLight.intensity >= 0.05 && cfg.ambientLight.intensity <= 0.12, `true dark falloff violated on ${g}: ${cfg.ambientLight.intensity}`)
    assert.ok(cfg.fog.density > 0.01 && cfg.fog.density < 0.06, `bad fog density on ${g}`)
    assert.match(cfg.asciiShadowTint, /^#[0-9a-f]{6}$/i)
    assert.ok(cfg.practicalLights.length >= 2, `need localized practical lights on ${g}`)
    assert.ok(cfg.props.length >= 2, `need grounded props on ${g}`)
  }

  assert.deepEqual([...FEATURED_REALM_IDS], ['odin', 'cerberus', 'pele', 'athena', 'atlas', 'apollo'])
  assert.equal(REALM_CONFIGS.odin.ceilingType, 'timber_vault')
  assert.equal(REALM_CONFIGS.odin.pillarStyle, 'norse_timber_runestone')
  assert.equal(REALM_CONFIGS.odin.floorTexturePolyHavenId, 'stone_floor_02')
  assert.equal(REALM_CONFIGS.odin.asciiShadowTint, '#06070f')
  assert.equal(REALM_CONFIGS.odin.props.length, 5)
  assert.equal(REALM_CONFIGS.odin.practicalLights.length, 3)

  assert.equal(REALM_CONFIGS.cerberus.ceilingType, 'iron_arch')
  assert.equal(REALM_CONFIGS.cerberus.pillarStyle, 'iron_buttress')
  assert.equal(REALM_CONFIGS.cerberus.ambientLight.intensity, 0.06)

  assert.equal(REALM_CONFIGS.pele.ceilingType, 'basalt_cave')
  assert.equal(REALM_CONFIGS.pele.pillarStyle, 'basalt_spire')
  assert.equal(REALM_CONFIGS.pele.floorTexturePolyHavenId, 'volcanic_rock_01')

  assert.equal(REALM_CONFIGS.athena.ceilingType, 'marble_oculus')
  assert.equal(REALM_CONFIGS.athena.pillarStyle, 'doric_marble')
  assert.equal(REALM_CONFIGS.athena.floorTexturePolyHavenId, 'marble_01')

  assert.equal(REALM_CONFIGS.atlas.ceilingType, 'celestial_dome')
  assert.equal(REALM_CONFIGS.atlas.pillarStyle, 'riveted_girder')
  assert.equal(REALM_CONFIGS.atlas.floorTexturePolyHavenId, 'metal_plate')

  assert.equal(REALM_CONFIGS.apollo.ceilingType, 'acoustic_shell')
  assert.equal(REALM_CONFIGS.apollo.pillarStyle, 'fluted_gold_marble')
  assert.equal(REALM_CONFIGS.apollo.floorTexturePolyHavenId, 'dark_marble_01')
  assert.equal(getRealmConfig('unknown_god').id, 'odin')
})

test('B1 + I4 live ASCII shader: diagonal edge strokes map / and \\ accurately on live post.mjs', () => {
  const atlas = createAsciiAtlasTexture(THREE, FULL_REALM_GLYPHS, 16, 24)
  assert.equal(atlas.glyphCount, FULL_REALM_GLYPHS.length)
  assert.equal(atlas.texture.minFilter, THREE.NearestFilter)
  assert.equal(atlas.texture.magFilter, THREE.NearestFilter)
  assert.equal(atlas.texture.generateMipmaps, false)
  atlas.dispose()

  const rampLen = DEFAULT_ASCII_RAMP.length
  assert.equal(FULL_REALM_GLYPHS[rampLen + 0], '|')
  assert.equal(FULL_REALM_GLYPHS[rampLen + 1], '-')
  assert.equal(FULL_REALM_GLYPHS[rampLen + 2], '/')
  assert.equal(FULL_REALM_GLYPHS[rampLen + 3], '\\')

  // Verify live GLSL fragment in post.mjs uses the exact unmirrored diagonal ternary (B1)
  assert.ok(LIVE_REALM_PRESS_FRAGMENT.includes('uBlackThreshold'))
  assert.ok(LIVE_REALM_PRESS_FRAGMENT.includes('uShadowTint'))
  assert.ok(
    LIVE_REALM_PRESS_FRAGMENT.includes('gx*gy>0.?uGlyphCount+3.:uGlyphCount+2.'),
    'live post.mjs must map gx*gy > 0 to \\\\ (+3) and gx*gy < 0 to / (+2)',
  )

  // Verify pure selector across all 4 edge orientations (both lit sides)
  assert.equal(FULL_REALM_GLYPHS[pickRealmEdgeStroke(1, 0, rampLen)], '|')
  assert.equal(FULL_REALM_GLYPHS[pickRealmEdgeStroke(-1, 0, rampLen)], '|')
  assert.equal(FULL_REALM_GLYPHS[pickRealmEdgeStroke(0, 1, rampLen)], '-')
  assert.equal(FULL_REALM_GLYPHS[pickRealmEdgeStroke(0, -1, rampLen)], '-')
  // '/' edge in WebGL UV (y up): bright bottom-right (gx>0, gy<0) or bright top-left (gx<0, gy>0) -> gx*gy < 0
  assert.equal(FULL_REALM_GLYPHS[pickRealmEdgeStroke(1, -1, rampLen)], '/')
  assert.equal(FULL_REALM_GLYPHS[pickRealmEdgeStroke(-1, 1, rampLen)], '/')
  // '\\' edge in WebGL UV (y up): bright top-right (gx>0, gy>0) or bright bottom-left (gx<0, gy<0) -> gx*gy > 0
  assert.equal(FULL_REALM_GLYPHS[pickRealmEdgeStroke(1, 1, rampLen)], '\\')
  assert.equal(FULL_REALM_GLYPHS[pickRealmEdgeStroke(-1, -1, rampLen)], '\\')
  assert.equal(DEFAULT_REALM_ASCII_UNIFORMS.blackThreshold, 0.045)
})

test('RealmCameraController: damped zoom, NaN-safe setFocus (M3), resetZoom preserves orbit (M2), portrait aspectPad (M5)', () => {
  const cam = new THREE.PerspectiveCamera(50, 16 / 9, 0.1, 200)
  const ctrl = new RealmCameraController(THREE, cam)

  for (let i = 0; i < 20; i++) ctrl.onWheel(-120)
  assert.equal(ctrl.zoomGoal, 0)
  for (let i = 0; i < 60; i++) ctrl.update(0.05)
  const close = ctrl.getState()
  assert.ok(Math.abs(close.distance - DEFAULT_CAMERA_BOUNDS.minDistance) < 0.05)
  assert.ok(Math.abs(close.fov - DEFAULT_CAMERA_BOUNDS.minFov) < 0.1)
  assert.ok(Math.abs(close.pitch - DEFAULT_CAMERA_BOUNDS.minPitchRad) < 0.02)

  for (let i = 0; i < 25; i++) ctrl.onWheel(120)
  assert.equal(ctrl.zoomGoal, 1)
  for (let i = 0; i < 60; i++) ctrl.update(0.05)
  const wide = ctrl.getState()
  assert.ok(Math.abs(wide.distance - DEFAULT_CAMERA_BOUNDS.maxDistance) < 0.05)
  assert.ok(Math.abs(wide.fov - DEFAULT_CAMERA_BOUNDS.maxFov) < 0.1)
  assert.ok(wide.pitch > close.pitch)

  // M3: partial object {x: 0} must NOT poison targetGoal with NaN
  ctrl.setFocus({x: 0}, 0.25, 0.75)
  ctrl.update(0.1)
  assert.ok(ctrl.getState().target.every(Number.isFinite))
  assert.ok(Number.isFinite(cam.position.x) && Number.isFinite(cam.position.y) && Number.isFinite(cam.position.z))

  // M2: resetZoom preserves current orbit azimuth
  ctrl.orbit(0.4, 0)
  const azBefore = ctrl.azimuthGoal
  ctrl.resetZoom(0.48)
  assert.equal(ctrl.azimuthGoal, azBefore)
  assert.equal(ctrl.zoomGoal, 0.48)

  // M4: goal state reads unpadded goal values immediately before damping catches up
  const goalBefore = ctrl.getGoalState()
  ctrl.onWheel(-100)
  assert.ok(ctrl.getGoalState().unpaddedDistance < goalBefore.unpaddedDistance)

  // M5: portrait aspectPad reflected in getState(portraitCam).distance
  const portrait = new THREE.PerspectiveCamera(50, 0.45, 0.1, 200)
  assert.ok(ctrl.getState(portrait).distance > ctrl.getState(cam).distance * 1.8)
})

test('B2 pillar sightline occlusion: 360-degree azimuth & zoom sweep keeps view clear of blocking pillars', () => {
  const cam = new THREE.PerspectiveCamera(50, 16 / 9, 0.1, 200)
  const ctrl = new RealmCameraController(THREE, cam)
  const arch = createRealmArchitecture(THREE, 'odin', {lean: false})

  const zooms = [0.08, 0.48, 0.72, 0.95]
  let occludedAtMid = 0
  for (const z of zooms) {
    for (let deg = 0; deg < 360; deg += 5) {
      const az = deg * Math.PI / 180
      ctrl.setFocus([0, 1.8, 0], z, az)
      ctrl.update(1.0, cam)
      const mask = arch.updateOcclusion(cam.position, ctrl.target)
      if (z === 0.48 && mask !== 0) occludedAtMid++
      for (const p of arch.pillarPositions) {
        const isHidden = Boolean(mask & (1 << p.index))
        const blocks = isPillarOccludingSightline(p.x, p.z, cam.position.x, cam.position.z, ctrl.target.x, ctrl.target.z)
        assert.equal(isHidden, blocks, `pillar ${p.index} mismatch at zoom=${z} deg=${deg}`)
        if (!isHidden) {
          assert.equal(blocks, false, `visible pillar ${p.index} occludes sightline at zoom=${z} deg=${deg}`)
        }
      }
    }
  }
  assert.ok(occludedAtMid > 0, 'mid-zoom 360 sweep must hide pillars when orbiting behind them')
  arch.dispose()
})

test('I1 + I5 realm-architecture: all 24 gods use InstancedMesh pillars, <=1 shadow light, cached PBR, and zero slab collisions', () => {
  const cache = new Map()
  const pbr1 = createProceduralFloorPBR(THREE, 'stone_floor_02', {lean: false, cache})
  const pbr2 = createProceduralFloorPBR(THREE, 'stone_floor_02', {lean: false, cache})
  assert.strictEqual(pbr1, pbr2, 'floorPBRCache must reuse identical texture triplet')
  pbr1.dispose() // no-op while cache-owned
  assert.equal(cache.size, 1)

  assert.equal(getJobSlabFootprints().length, 7)

  for (const g of GODS) {
    const arch = createRealmArchitecture(THREE, g, {lean: false, godAccent: '#8cf4ff', floorPBRCache: cache})
    assert.equal(arch.id, g)

    // I5: InstancedMesh pillars (4-6 draw calls total, 12 instances each)
    assert.ok(arch.pillarInstancedMeshes.length >= 4 && arch.pillarInstancedMeshes.length <= 6)
    for (const inst of arch.pillarInstancedMeshes) {
      assert.equal(inst.isInstancedMesh, true)
      assert.equal(inst.count, 12)
    }

    // I5: Max 1 shadow-casting practical light per realm
    const shadowCasters = arch.practicalLights.filter(l => l.light.castShadow)
    assert.ok(shadowCasters.length <= 1, `${g} has ${shadowCasters.length} shadow casters (max 1)`)

    // Ceiling BackSide canopy check
    let hasBackSideCanopy = false
    arch.ceiling.traverse(node => {
      if (node.isMesh && node.material?.side === THREE.BackSide) hasBackSideCanopy = true
    })
    assert.equal(hasBackSideCanopy, true, `ceiling missing BackSide canopy on ${g}`)

    // Flicker pause when frozen
    const flickering = arch.practicalLights.find(l => l.flickerSpeed > 0 && l.flickerAmount > 0)
    if (flickering) {
      arch.update(0.35, false)
      const i1 = flickering.light.intensity
      arch.update(0.95, false)
      const i2 = flickering.light.intensity
      assert.notEqual(i1, i2, `flicker did not modulate intensity on ${g}`)
      arch.update(2.15, true)
      assert.equal(flickering.light.intensity, i2, `frozen=true must halt flicker on ${g}`)
    }

    // I1: Check EVERY ground prop against ALL 7 real job-slab bodies + 1.1m front step-stone zones
    const safeProps = resolveSafePropPositions(arch.config.props)
    for (const sp of safeProps) {
      const [rx, ry, rz] = sp.resolvedPosition
      if (ry > 0.1) continue
      const propR = Math.min(0.85, 0.48 * (sp.scale ?? 1.0))
      const hit = propHitsAnySlab(rx, rz, propR)
      assert.equal(hit, -1, `${g} prop ${sp.polyHavenId} at (${rx.toFixed(2)}, ${rz.toFixed(2)}) overlaps job slab #${hit}`)
    }

    arch.dispose()
    arch.dispose()
  }
  disposeFloorPBRCache(cache)
  assert.equal(cache.size, 0)
})

test('B3 + I2 + M1 + offline integrity: dive readability toggle, no PCFSoftShadowMap warning, single envIntensity, zero network URLs', () => {
  const realmSrc = readFileSync(join(import.meta.dirname, '../src/world/realm.js'), 'utf8')
  assert.ok(realmSrc.includes('enabled: asciiEnabled && !diving'), 'realm dive() must disable coarse ASCII so job slab text is readable')
  assert.ok(realmSrc.includes('REALM_ENV_INTENSITY'), 'realm must use one consistent environmentIntensity')
  assert.ok(realmSrc.includes('cameraController.resetZoom('), 'realm.back() must preserve user orbit azimuth')

  const stageSrc = readFileSync(join(import.meta.dirname, '../src/world/stage.js'), 'utf8')
  assert.equal(stageSrc.includes('PCFSoftShadowMap'), false, 'Three 0.187 removed PCFSoftShadowMap; must use PCFShadowMap')

  const files = [
    '../src/world/realms/ascii-shader.js',
    '../src/world/realms/realm-config.js',
    '../src/world/realms/realm-camera.js',
    '../src/world/realms/procedural-pbr.js',
    '../src/world/realms/realm-architecture.js',
  ]
  for (const rel of files) {
    const src = readFileSync(join(import.meta.dirname, rel), 'utf8')
    assert.equal(/https?:\/\//i.test(src), false, `external URL found in ${rel}`)
    assert.equal(/\bfetch\s*\(/i.test(src), false, `fetch() call found in ${rel}`)
  }
})
