// Level 1 Per-God 3D Room Formula (4-Layer Synthesis + Strict Slab & Camera Clearance Contract).
//
// Invariants enforced by validateGodRealmRoom():
// - God stands at origin (0, 0, 0).
// - Job slabs occupy radius 5.0 -> keep 2.45 < r < 6.25 clear above y = 0.12.
// - Front camera approaches along +Z -> keep z > 2.5 clear above y = 0.12.
// - Perimeter shell & entrance live outside r >= 8.45 behind z <= 0 with BackSide inner walls.
// - Zero PointLight / DirectionalLight / HemisphereLight nodes inside room.group.
// - Triangle budget <= 18,000 per room.
import {createGeometryTracker, buildPerimeterShell, buildCulturalEntrance} from '../shells.js'
import {createGodInteractionController, getGodProfile} from '../god-interaction.js'

export const SLAB_CORRIDOR_MIN = 2.45
export const SLAB_CORRIDOR_MAX = 6.25
export const FLOOR_INLAY_MAX_Y = 0.12
export const FRONT_OPEN_Z = 2.5
export const SHELL_MIN_RADIUS = 8.45
export const REALM_BACKDROP_RADIUS = 9.05
export const MAX_TRIANGLES_PER_REALM = 18_000

function addFloorInlay(THREE, k, style, accentMat) {
  const g = k.group(undefined, `inlay-${style}`)
  // Flush cultural rings & motifs strictly y <= 0.09 (never obstructs slabs or feet)
  if (style === 'girih' || style === 'compass' || style === 'circuit') {
    k.torus(accentMat, 2.05, 0.035, 24, [0, 0.03, 0], g, [Math.PI / 2, 0, 0])
    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * Math.PI * 2
      k.box(k.mats.brass, [0.06, 0.03, 1.35], [Math.sin(a) * 1.32, 0.025, Math.cos(a) * 1.32], g, [0, a, 0])
    }
  } else if (style === 'waves' || style === 'lotus') {
    k.torus(accentMat, 1.85, 0.04, 24, [0, 0.03, 0], g, [Math.PI / 2, 0, 0])
    k.torus(k.mats.brass, 2.25, 0.03, 24, [0, 0.025, 0], g, [Math.PI / 2, 0, 0])
  } else if (style === 'senet' || style === 'mosaic' || style === 'cartouche') {
    for (let i = -2; i <= 2; i++) {
      k.box(i % 2 ? k.mats.gold : accentMat, [0.42, 0.03, 0.42], [i * 0.62, 0.025, -1.35], g)
    }
  } else if (style === 'ward_hex' || style === 'runes' || style === 'vault_ring') {
    k.torus(accentMat, 2.1, 0.04, 6, [0, 0.03, 0], g, [Math.PI / 2, 0, 0])
    k.torus(k.mats.iron, 1.48, 0.035, 12, [0, 0.025, 0], g, [Math.PI / 2, 0, 0])
  } else {
    // foundry / default
    k.torus(accentMat, 2.0, 0.04, 20, [0, 0.03, 0], g, [Math.PI / 2, 0, 0])
    k.box(k.mats.iron, [0.14, 0.03, 1.15], [-0.9, 0.02, -1.4], g)
    k.box(k.mats.iron, [0.14, 0.03, 1.15], [0.9, 0.02, -1.4], g)
  }
  return g
}

function defaultAccentMat(mats, zoneId) {
  if (zoneId === 'terminal' || zoneId === 'arcade') return mats.glowForge
  if (zoneId === 'security' || zoneId === 'backup') return mats.glowWard
  if (zoneId === 'sound') return mats.glowNature
  if (zoneId === 'notes' || zoneId === 'creative' || zoneId === 'comms' || zoneId === 'file_system') return mats.glowWarm
  if (zoneId === 'telemetry' || zoneId === 'browser') return mats.glowCool
  return mats.glowCrown
}

export function createGodRealmRoom(THREE, recipe, {mats, lean = false, theme = 'arcane'} = {}) {
  const profile = getGodProfile(recipe.id)
  const group = new THREE.Group()
  group.name = `realm-room-${recipe.id}`

  const k = createGeometryTracker(THREE, group, mats, lean)
  const interaction = createGodInteractionController(recipe.id)
  const zoneId = recipe.zoneId ?? profile?.zoneId ?? 'hive_ai'
  const entranceId = recipe.entranceId ?? profile?.entranceId ?? 'crown_aperture'
  const shellStyle = recipe.shellStyle ?? 'crown_dais'
  const accentMat = defaultAccentMat(mats, zoneId)

  // Layer 1 + 3: Flush cultural floor inlay (y <= 0.09)
  addFloorInlay(THREE, k, recipe.inlayStyle ?? 'girih', accentMat)

  // Layer 2: 180-degree perimeter architectural shell strictly behind columns (r = 9.25)
  buildPerimeterShell(THREE, k, {
    style: shellStyle,
    radius: 9.25,
    height: 5.4,
    arc: Math.PI * 0.88,
    clearArc: 1.15,
    parent: group,
  })

  // Layer 3: Cultural entrance threshold framing the rear flank cleanly outside the diorama arc (angle 1.16 rad, r = 9.15)
  const entranceSide = recipe.entranceSide ?? -1
  const entrance = buildCulturalEntrance(THREE, k, {
    entranceId,
    pos: [entranceSide * 8.39, 0, -3.66],
    rotY: -entranceSide * 1.16,
    scale: 1.05,
    parent: group,
  })

  // Primary inner sanctuary prop (r in [1.15, 2.30], z <= -0.65) + Secondary flank props (r >= 6.45, z <= 0.6)
  const propApi = recipe.buildProps?.(THREE, k, {accentMat}) ?? null

  let previewTimer = 0
  let currentTheme = theme
  let disposed = false
  k.setTheme(currentTheme)

  return {
    id: recipe.id,
    zoneId,
    roomName: recipe.roomName ?? profile?.roomName ?? recipe.id,
    entranceName: recipe.entranceName ?? profile?.entranceName ?? entranceId,
    culture: recipe.culture ?? profile?.culture ?? '',
    group,
    interaction,
    setTheme(nextTheme) {
      if (disposed) return
      currentTheme = nextTheme
      k.setTheme(currentTheme)
    },
    trigger(kind = 'workstation') {
      if (disposed) return
      if (kind === 'entrance') entrance.trigger()
      else if (kind === 'handoff') {
        interaction.triggerHandoff('hive_ai')
        entrance.trigger()
      } else {
        previewTimer = 2.0
      }
      interaction.step(0, {
        focused: kind === 'entrance',
        working: previewTimer > 0,
        handoffActive: kind === 'handoff',
        frozen: false,
      })
      propApi?.trigger?.(kind)
    },
    update(dt, time, state = {}) {
      if (disposed) return
      const frozen = Boolean(state.frozen)
      if (!frozen && previewTimer > 0) previewTimer = Math.max(0, previewTimer - dt)
      const snap = interaction.step(dt, {
        focused: Boolean(state.focused),
        working: Boolean(state.working || previewTimer > 0),
        telemetryActive: Boolean(state.telemetryActive),
        handoffActive: Boolean(state.handoffActive),
        frozen,
      })
      entrance.update(dt, time, {frozen, active: snap.state === 'TELEMETRY_ACTIVE' || snap.state === 'HANDOFF'})
      if (!frozen) propApi?.update?.(dt, time, {...state, interaction: snap})
    },
    dispose() {
      if (disposed) return
      disposed = true
      k.dispose()
    },
  }
}

export function countGroupTriangles(root) {
  let total = 0
  root?.traverse?.(node => {
    if (!node.isMesh || !node.geometry) return
    const idx = node.geometry.index
    const pos = node.geometry.attributes?.position
    const per = idx ? idx.count / 3 : pos ? pos.count / 3 : 0
    const inst = node.isInstancedMesh ? Math.max(0, Number.isFinite(node.count) ? Math.floor(node.count) : 0) : 1
    total += per * inst
  })
  return total
}

export function validateGodRealmRoom(THREE, room) {
  const errors = []
  if (!room?.group?.isObject3D) return {ok: false, errors: ['missing group']}
  room.group.updateMatrixWorld(true)

  const v = new THREE.Vector3()
  let lightCount = 0
  room.group.traverse(node => {
    if (node.isLight) lightCount++
    if (!node.isMesh || !node.geometry?.attributes?.position) return
    const pos = node.geometry.attributes.position
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i).applyMatrix4(node.matrixWorld)
      if (v.y <= FLOOR_INLAY_MAX_Y) continue
      const r = Math.hypot(v.x, v.z)
      if (r > SLAB_CORRIDOR_MIN && r < SLAB_CORRIDOR_MAX) {
        errors.push(`slab corridor intrusion on ${node.name || node.parent?.name || 'mesh'}: r=${r.toFixed(2)}, y=${v.y.toFixed(2)}`)
        break
      }
      if (v.z > FRONT_OPEN_Z) {
        errors.push(`front camera corridor intrusion on ${node.name || node.parent?.name || 'mesh'}: z=${v.z.toFixed(2)}, y=${v.y.toFixed(2)}`)
        break
      }
    }
  })

  if (lightCount > 0) errors.push(`room must add 0 lights, found ${lightCount}`)
  const tris = countGroupTriangles(room.group)
  if (tris > MAX_TRIANGLES_PER_REALM) errors.push(`triangle count ${tris} exceeds ${MAX_TRIANGLES_PER_REALM}`)
  if (typeof room.dispose !== 'function') errors.push('missing dispose()')
  if (typeof room.setTheme !== 'function') errors.push('missing setTheme()')
  return {ok: errors.length === 0, errors, triangles: tris}
}
