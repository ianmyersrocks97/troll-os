import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'

import {GODS} from '../../scaffold/interface/genesis/arena/roster.mjs'
import {createRoom, walk, FLOOR} from '../src/world/room.js'
import {cityBlocks, POND} from '../../scaffold/interface/genesis/arena/layout.mjs'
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
  createRealmLightRig,
  resolveSafePropPositions,
  getJobSlabFootprints,
  propHitsAnySlab,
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

  // The surface press maps the edge tangent directly to ASCII codes.
  // Tangent and gradient component products have opposite signs.
  assert.ok(LIVE_REALM_PRESS_FRAGMENT.includes('uBlackThreshold'))
  assert.ok(LIVE_REALM_PRESS_FRAGMENT.includes('uShadowTint'))
  assert.ok(
    /tangent\.x\s*\*\s*tangent\.y\s*<\s*0\.\s*\?\s*92\s*:\s*47/.test(LIVE_REALM_PRESS_FRAGMENT),
    'Positive slopes run along / (47) and negative slopes along backslash (92)',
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
  assert.equal(DEFAULT_REALM_ASCII_UNIFORMS.cellWidth, 6.0)
  assert.equal(DEFAULT_REALM_ASCII_UNIFORMS.cellHeight, 9.0)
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

test('B2 + B4 real raycast occlusion: zero visible ceiling or pillar geometry blocks the god across zoom, pitch, and 360 yaw', () => {
  const cam = new THREE.PerspectiveCamera(50, 16 / 9, 0.1, 200)
  const ctrl = new RealmCameraController(THREE, cam)
  const ray = new THREE.Raycaster()
  const godAxisPoints = [0.4, 1.0, 1.6, 2.2, 2.8].map(y => new THREE.Vector3(0, y, 0))
  const dir = new THREE.Vector3()
  const rig = createRealmLightRig(THREE, {lean: false})
  const cache = new Map()

  // Test all 6 ceiling/pillar archetypes (covering all 24 gods' ceiling types & pillar styles) with real mesh raycasts
  for (const g of FEATURED_REALM_IDS) {
    const arch = createRealmArchitecture(THREE, g, {lean: false, floorPBRCache: cache, lightRig: rig})
    arch.group.updateMatrixWorld(true)

    const frontCeilingMeshes = []
    arch.ceiling.traverse(node => {
      if (node.isMesh && node.material?.side !== THREE.BackSide) frontCeilingMeshes.push(node)
    })
    assert.ok(frontCeilingMeshes.length >= 2, `${g} must have front-facing ceiling ribs/cornice`)

    // Sweep zooms including intro/overview (0.48, 0.60, 0.72, 0.80, 0.92, 1.0) and pitch drags (+0.14, +0.35, +0.45)
    const views = [
      {zoom: 0.08, pitchOff: 0, yawDegs: [0, 45, 90, 180]},
      {zoom: 0.48, pitchOff: 0, yawDegs: [0, 15, 30, 45, 60, 90, 135, 180, 225, 270, 315]},
      {zoom: 0.48, pitchOff: 0.14, yawDegs: [0, 45, 180]},
      {zoom: 0.48, pitchOff: 0.35, yawDegs: [0, 90]},
      {zoom: 0.60, pitchOff: 0, yawDegs: [0, 15, 45]},
      {zoom: 0.72, pitchOff: 0, yawDegs: [0, 30, 120]},
      {zoom: 0.80, pitchOff: 0, yawDegs: [0, 45, 180]},
      {zoom: 0.92, pitchOff: 0, yawDegs: [0, 60, 210]},
      {zoom: 1.0, pitchOff: 0.25, yawDegs: [0, 90, 270]},
    ]

    for (const v of views) {
      for (const deg of v.yawDegs) {
        ctrl.setFocus([0, 1.8, 0], v.zoom, deg * Math.PI / 180)
        ctrl.pitchOffsetGoal = v.pitchOff
        ctrl.pitchOffset = v.pitchOff
        ctrl.update(1.0, cam)
        arch.updateOcclusion(cam.position, ctrl.target)
        arch.group.updateMatrixWorld(true)

        const targets = [...arch.pillarInstancedMeshes, ...(arch.ceiling.visible ? frontCeilingMeshes : [])]
        for (const pt of godAxisPoints) {
          dir.subVectors(pt, cam.position)
          const maxDist = dir.length() - 0.15
          dir.normalize()
          ray.set(cam.position, dir)
          ray.near = 0.05
          ray.far = maxDist
          const hits = ray.intersectObjects(targets, false)
          assert.equal(
            hits.length,
            0,
            `${g} blocked at zoom=${v.zoom} pitchOff=${v.pitchOff} yaw=${deg} y=${pt.y} by ${hits[0]?.object?.name || hits[0]?.object?.type} (d=${hits[0]?.distance?.toFixed(2)})`,
          )
        }
      }
    }

    // Confirm ceiling stays visible at default eye-level view (zoom 0.48, pitchOff 0)
    ctrl.setFocus([0, 1.8, 0], 0.48, 0)
    ctrl.update(1.0, cam)
    arch.updateOcclusion(cam.position, ctrl.target)
    assert.equal(arch.ceiling.visible, true, `${g} ceiling should stay visible at default mid view`)

    // Confirm ceiling hides cleanly when zoomed out to 0.80 or dragged downward +0.14 rad
    ctrl.setFocus([0, 1.8, 0], 0.80, 0)
    ctrl.update(1.0, cam)
    arch.updateOcclusion(cam.position, ctrl.target)
    assert.equal(arch.ceiling.visible, false, `${g} ceiling must hide when zoom 0.80 sightline crosses cornice`)

    arch.dispose()
  }

  // Also verify fixed-topology light rig keeps exact light/shadow counts invariant across all 24 gods (I5)
  assert.equal(rig.pointLights.length, 3)
  assert.equal(rig.spotLight.castShadow, true)
  for (const g of GODS) {
    const a = createRealmArchitecture(THREE, g, {lean: false, floorPBRCache: cache, lightRig: rig})
    assert.equal(rig.group.children.filter(c => c.isLight).length, 5)
    assert.equal(rig.group.children.filter(c => c.isLight && c.castShadow).length, 1)
    a.dispose()
  }
  rig.dispose()
  disposeFloorPBRCache(cache)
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

test('Unified 6x9 ASCII engine + merged Voxel/City/Meadow world: zero landmark overlap, seamless cross-border walk', () => {
  // 1. Shader keeps the titan bypass and leaves printed pixels alone (own.a < .05)
  assert.ok(LIVE_REALM_PRESS_FRAGMENT.includes('if(own.a<.05)'), 'live shader must preserve titan bypass at alpha < 0.05')
  assert.ok(LIVE_REALM_PRESS_FRAGMENT.includes('float asciiMix=clamp((own.a-.05)/.95,0.,1.);'), 'live shader must keep the alpha mix')

  // 2. Voxel base cutout [-22..42, 20..84] has zero overlap with City Plaza buildings, Pond, Standing Stones, Watchtower, or Windmill
  const cut = {x0: -22, x1: 42, z0: 20, z1: 84}
  const inCut = (x, z) => x >= cut.x0 && x <= cut.x1 && z >= cut.z0 && z <= cut.z1
  for (const cluster of cityBlocks(0)) {
    for (const b of cluster) {
      assert.equal(inCut(b.x, b.z), false, `City block at (${b.x.toFixed(1)}, ${b.z.toFixed(1)}) overlaps voxel base cutout`)
    }
  }
  assert.equal(inCut(POND.x - POND.r * 0.4, POND.z), false, 'Pond must remain clear of voxel base cutout')
  assert.equal(inCut(66, -26), false, 'Watchtower must remain clear of voxel base cutout')
  assert.equal(inCut(26, -42), false, 'Windmill must remain clear of voxel base cutout')
  assert.equal(inCut(40, -4), false, 'Standing stones must remain clear of voxel base cutout')

  // 3. Seamless walking outside the 64x64 voxel base into City Plaza (x < 0) and Meadow (x > 64)
  const room = createRoom()
  const p = {x: 1, y: FLOOR, z: 32}
  const v = {x: -10, y: 0, z: 0}
  const worldGround = () => FLOOR + 0.5
  const worldBounds = {minX: -90, maxX: 132, minZ: -130, maxZ: 90}
  for (let i = 0; i < 10; i++) walk(room, p, {x: -6, y: -1, z: 0}, 0.1, {worldGround, worldBounds})
  assert.ok(p.x < 0, `expected player to walk seamlessly west into City Plaza, got x=${p.x}`)
  assert.ok(Math.abs(p.y - (FLOOR + 0.5)) < 0.05, `expected player grounded on Arena terrain, got y=${p.y}`)

  // Without worldGround, default clamp to [0..64] still holds for backwards compatibility
  const p2 = {x: 1, y: FLOOR, z: 32}
  walk(room, p2, v, 0.5)
  assert.ok(p2.x >= 0.3 && p2.x <= 63.7, `default walk must still clamp inside [0..64], got x=${p2.x}`)
})
