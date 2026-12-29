// Level 1 Realm backdrop decorators & unified 24-god custom room registry.
// Strict clearance contract: god stands at origin, job slabs at r = 5, columns at r = 8.3,
// camera orbits at 9.5..17. Every object placed here stays strictly outside r >= 8.95 behind -Z.
import {getZoneForGod} from '../zones.js'
import {normalizeTheme} from '../themes.js'
import {createCharacterDiorama} from '../diorama.js'
import {CROWN_SPINE_ROOMS} from './packs/crown-spine.js'
import {CREATIVE_BROWSER_ROOMS} from './packs/creative-browser.js'
import {ARCHIVES_TELEMETRY_ROOMS} from './packs/archives-telemetry.js'
import {ARCADE_COMMS_ROOTS_ROOMS} from './packs/arcade-comms-roots.js'
export {validateGodRealmRoom, countGroupTriangles, MAX_TRIANGLES_PER_REALM} from './formula.js'
export {REALM_CONFIGS, FEATURED_REALM_IDS, CEILING_TYPES, PILLAR_STYLES, FLOOR_TEXTURE_IDS, getRealmConfig} from './realm-config.js'
export {RealmCameraController, DEFAULT_CAMERA_BOUNDS} from './realm-camera.js'
export {createRealmArchitecture, createRealmLightRig, resolveSafePropPositions, getJobSlabFootprints, propHitsAnySlab, isPillarOccludingSightline, isCeilingOccludingSightline} from './realm-architecture.js'
export {createProceduralFloorPBR, disposeFloorPBRCache, buildProceduralProp} from './procedural-pbr.js'
export {DEFAULT_ASCII_RAMP, EDGE_ASCII_STROKES, FULL_REALM_GLYPHS, DEFAULT_REALM_ASCII_UNIFORMS, LIVE_REALM_PRESS_FRAGMENT, pickRealmEdgeStroke, createAsciiAtlasTexture, STRUCTURAL_MATERIALS, matchMaterial, resolveMaterial} from './ascii-shader.js'

export const REALM_BACKDROP_RADIUS = 9.05

export const REALM_ROOMS = Object.freeze({
  ...CROWN_SPINE_ROOMS,
  ...CREATIVE_BROWSER_ROOMS,
  ...ARCHIVES_TELEMETRY_ROOMS,
  ...ARCADE_COMMS_ROOTS_ROOMS,
})

export function createGodRoomForRealm(THREE, godId, opts = {}) {
  const factory = REALM_ROOMS[godId]
  return factory ? factory(THREE, opts) : null
}

export function createRealmBackdrop(THREE, {godId = 'golem', theme = 'arcane', lean = false, sceneIndex = null} = {}) {
  const group = new THREE.Group()
  group.name = 'realm-backdrop'
  const zone = getZoneForGod(godId)
  const initialTheme = normalizeTheme(theme)
  const initialAccent = zone?.lighting?.[initialTheme] ?? '#8cf4ff'

  const diorama = createCharacterDiorama(THREE, {
    godId,
    sceneIndex: sceneIndex ?? zone?.defaultScene ?? 4,
    radius: REALM_BACKDROP_RADIUS,
    height: 5.2,
    arc: Math.PI * 0.62,
    accent: initialAccent,
    lean,
    includeLight: true,
    title: zone ? `${zone.name} Realm` : godId,
    subtitle: zone?.subtitle ?? '',
  })
  diorama.group.position.set(0, 2.75, 0)
  group.add(diorama.group)

  // Subtle peripheral pylons strictly at radius >= 9.0 along the flanks of the curved wall.
  const geos = []
  const mats = []
  const pillarGeo = new THREE.OctahedronGeometry(0.45, 0)
  geos.push(pillarGeo)
  const accentMat = new THREE.MeshStandardMaterial({
    color: initialAccent,
    emissive: initialAccent,
    emissiveIntensity: 0.72,
    roughness: 0.25,
    metalness: 0.35,
  })
  mats.push(accentMat)

  const pylons = []
  for (const side of [-1, 1]) {
    const a = Math.PI + side * 1.50
    const mesh = new THREE.Mesh(pillarGeo, accentMat)
    mesh.position.set(Math.sin(a) * 9.80, 2.4, Math.cos(a) * 9.80)
    mesh.scale.set(0.55, 2.3, 0.55)
    group.add(mesh)
    pylons.push(mesh)
  }

  let currentGod = godId
  let currentTheme = initialTheme
  let disposed = false

  return {
    group,
    diorama,
    radius: REALM_BACKDROP_RADIUS,
    setGod(nextGodId, nextSceneIndex = null) {
      if (disposed) return null
      currentGod = nextGodId
      const z = getZoneForGod(currentGod)
      const accent = z?.lighting?.[currentTheme] ?? '#8cf4ff'
      accentMat.color.set(accent)
      accentMat.emissive.set(accent)
      diorama.setAccent(accent)
      diorama.setTitle(z ? `${z.name} Realm` : currentGod, z?.subtitle ?? '')
      return diorama.setGod(currentGod, nextSceneIndex ?? z?.defaultScene ?? 4)
    },
    setTheme(nextTheme) {
      if (disposed) return
      currentTheme = normalizeTheme(nextTheme)
      const z = getZoneForGod(currentGod)
      const accent = z?.lighting?.[currentTheme] ?? '#8cf4ff'
      accentMat.color.set(accent)
      accentMat.emissive.set(accent)
      diorama.setAccent(accent)
    },
    setScene(index) {
      return diorama.setScene(index)
    },
    getInfo() {
      return diorama.getInfo()
    },
    update(time, frozen) {
      if (disposed || frozen) return
      pylons.forEach((p, i) => {
        p.position.y = 2.4 + Math.sin(time * 1.1 + i * Math.PI) * 0.14
        p.rotation.y = time * 0.35 * (i ? -1 : 1)
      })
    },
    dispose() {
      if (disposed) return
      disposed = true
      diorama.dispose()
      for (const g of geos) g.dispose()
      for (const m of mats) m.dispose()
    },
  }
}
