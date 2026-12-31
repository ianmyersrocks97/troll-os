// Swappable 10-Archetype 3D Props, Dynamic Tint/Decal Skinning, and tool_asset.json Resolver (Build Guide §5).
// Zero external requests, zero raw HTML injection, zero em-dashes.

import {ARCHETYPE_MAP, STARTER_TOOLS, resolveArchetypeId} from './sector-layout.js'

const TOOL_BY_ID = new Map(STARTER_TOOLS.map(t => [t.tool_id, t]))
const HEX_COLOR_RE = /^#[0-9a-fA-F]{6}$/

const STATUS_EMISSIVE = Object.freeze({
  IDLE: 0.14,
  RUNNING: 0.58,
  WAITING_FOR_USER: 0.72,
  DONE: 0.42,
})

const STATUS_TINT = Object.freeze({
  IDLE: null,
  RUNNING: '#FFC27A',
  WAITING_FOR_USER: '#FF6F91',
  DONE: '#6FF0DA',
})

function prefersReducedMotion() {
  try {
    return Boolean(globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches)
  } catch {
    return false
  }
}

export function resolveToolAsset(slotOrToolId) {
  if (typeof slotOrToolId === 'string') {
    const known = TOOL_BY_ID.get(slotOrToolId)
    if (known) return known
    return {
      tool_id: slotOrToolId,
      display_name: slotOrToolId,
      tier_2d: {icon_svg: 'assets/2d/icons/omni.svg', widget_component: 'OmniCompactTile', accent_color: '#B388FF'},
      tier_2_5d: {card_template: 'glass_depth_card', foreground_layer: 'assets/2_5d/omni_fg.png', background_layer: 'assets/2_5d/omni_bg.png', status_badge_style: 'pulse_dot'},
      tier_3d: {archetype_id: 'omni_terminal', fallback_archetype_id: 'omni_terminal', interaction_verb: 'channeling_tapping', decal_texture: 'assets/2d/icons/omni.svg'},
    }
  }
  const slot = slotOrToolId && typeof slotOrToolId === 'object' ? slotOrToolId : {}
  const known = typeof slot.tool_id === 'string' ? TOOL_BY_ID.get(slot.tool_id) : null
  const archId = resolveArchetypeId(slot.archetype_id ?? known?.archetype_id)
  const arch = ARCHETYPE_MAP[archId]
  const accent = HEX_COLOR_RE.test(slot.accent_color ?? '') ? slot.accent_color.toUpperCase() : (known?.accent_color ?? arch.defaultAccent)
  const label = typeof slot.custom_label === 'string' && slot.custom_label.trim() ? slot.custom_label.trim() : (known?.display_name ?? arch.label)
  return {
    tool_id: typeof slot.tool_id === 'string' ? slot.tool_id : 'omni_custom_tool',
    display_name: label,
    tier_2d: known ? {...known.tier_2d, accent_color: accent} : {
      icon_svg: `assets/2d/icons/${archId}.svg`,
      widget_component: 'OmniCompactTile',
      accent_color: accent,
    },
    tier_2_5d: known ? {...known.tier_2_5d} : {
      card_template: 'glass_depth_card',
      foreground_layer: `assets/2_5d/${archId}_fg.png`,
      background_layer: `assets/2_5d/${archId}_bg.png`,
      status_badge_style: 'pulse_dot',
    },
    tier_3d: {
      archetype_id: archId,
      fallback_archetype_id: 'omni_terminal',
      interaction_verb: arch.verb,
      decal_texture: known?.tier_3d?.decal_texture ?? `assets/2d/icons/${archId}.svg`,
    },
  }
}

function makeDecalTexture({THREE, doc, icon, label, status, accentColor}) {
  if (!doc || typeof doc.createElement !== 'function' || typeof THREE?.CanvasTexture !== 'function') return null
  let canvas
  try {
    canvas = doc.createElement('canvas')
    canvas.width = 256
    canvas.height = 128
  } catch {
    return null
  }
  const g = canvas?.getContext?.('2d')
  if (!g) return null
  const paint = ({nextIcon, nextLabel, nextStatus, nextAccent}) => {
    g.fillStyle = '#150E2A'
    g.fillRect(0, 0, 256, 128)
    g.strokeStyle = nextAccent || '#B388FF'
    g.lineWidth = 6
    g.strokeRect(3, 3, 250, 122)
    g.fillStyle = nextAccent || '#B388FF'
    g.font = '700 26px ui-monospace, monospace'
    g.textAlign = 'left'
    g.textBaseline = 'middle'
    g.fillText(String(nextIcon || '[O]'), 16, 40)
    g.fillStyle = '#FBF1E4'
    g.font = '700 22px system-ui, sans-serif'
    g.fillText(String(nextLabel || 'Tool').slice(0, 22), 16, 78, 224)
    g.fillStyle = '#C9B8CF'
    g.font = '600 16px ui-monospace, monospace'
    g.fillText(String(nextStatus || 'IDLE'), 16, 108, 224)
  }
  paint({nextIcon: icon, nextLabel: label, nextStatus: status, nextAccent: accentColor})
  const tex = new THREE.CanvasTexture(canvas)
  if ('SRGBColorSpace' in THREE) tex.colorSpace = THREE.SRGBColorSpace
  tex.userData = tex.userData || {}
  tex.userData.paint = paint
  return tex
}

function addPart(THREE, group, geometry, material, {x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0, shadow = true} = {}) {
  const mesh = new THREE.Mesh(geometry, material)
  mesh.position.set(x, y, z)
  if (rx || ry || rz) mesh.rotation.set(rx, ry, rz)
  mesh.castShadow = shadow
  mesh.receiveShadow = shadow
  group.add(mesh)
  return mesh
}

function buildSilhouette(THREE, archId, baseMat, accentMat, shadow) {
  const parts = new THREE.Group()
  const add = (geo, mat, opts) => addPart(THREE, parts, geo, mat, {...opts, shadow})
  const box = (w, h, d) => new THREE.BoxGeometry(w, h, d)

  if (archId === 'ledger_desk') {
    add(box(1.3, 0.08, 0.72), baseMat, {y: 0.78})
    add(box(0.08, 0.76, 0.62), baseMat, {x: -0.56, y: 0.38})
    add(box(0.08, 0.76, 0.62), baseMat, {x: 0.56, y: 0.38})
    add(box(0.42, 0.05, 0.3), accentMat, {x: -0.25, y: 0.85})
  } else if (archId === 'wall_board') {
    add(box(1.32, 0.92, 0.08), baseMat, {y: 1.25})
    add(box(1.16, 0.76, 0.05), accentMat, {y: 1.25, z: 0.04})
    add(box(0.08, 1.0, 0.08), baseMat, {x: -0.56, y: 0.5})
    add(box(0.08, 1.0, 0.08), baseMat, {x: 0.56, y: 0.5})
  } else if (archId === 'light_table') {
    add(box(1.24, 0.08, 0.82), baseMat, {y: 0.86, rx: 0.16})
    add(box(1.06, 0.04, 0.64), accentMat, {y: 0.91, rx: 0.16})
    add(box(0.1, 0.82, 0.62), baseMat, {x: -0.48, y: 0.41})
    add(box(0.1, 0.82, 0.62), baseMat, {x: 0.48, y: 0.41})
  } else if (archId === 'media_console') {
    add(box(1.4, 0.48, 0.46), baseMat, {y: 0.24})
    add(box(1.0, 0.58, 0.06), accentMat, {y: 0.84, z: -0.06})
    add(new THREE.CylinderGeometry(0.15, 0.15, 0.08, 12), accentMat, {x: -0.52, y: 0.24, z: 0.22, rx: Math.PI / 2})
    add(new THREE.CylinderGeometry(0.15, 0.15, 0.08, 12), accentMat, {x: 0.52, y: 0.24, z: 0.22, rx: Math.PI / 2})
  } else if (archId === 'craft_workbench') {
    add(box(1.45, 0.1, 0.72), baseMat, {y: 0.82})
    add(box(0.1, 0.8, 0.6), baseMat, {x: -0.62, y: 0.4})
    add(box(0.1, 0.8, 0.6), baseMat, {x: 0.62, y: 0.4})
    add(box(1.4, 0.42, 0.08), accentMat, {y: 1.18, z: -0.3})
  } else if (archId === 'bookshelf_nook') {
    add(box(1.0, 1.56, 0.36), baseMat, {y: 0.78})
    add(box(0.86, 0.22, 0.28), accentMat, {y: 0.42, z: 0.08})
    add(box(0.86, 0.22, 0.28), accentMat, {y: 0.86, z: 0.08})
    add(box(0.86, 0.22, 0.28), accentMat, {y: 1.28, z: 0.08})
  } else if (archId === 'comms_pedestal') {
    add(new THREE.CylinderGeometry(0.24, 0.34, 1.05, 10), baseMat, {y: 0.52})
    add(new THREE.OctahedronGeometry(0.22, 0), accentMat, {y: 1.32})
  } else if (archId === 'kitchen_counter') {
    add(box(1.36, 0.86, 0.68), baseMat, {y: 0.43})
    add(box(1.4, 0.06, 0.72), accentMat, {y: 0.89})
    add(box(0.32, 0.22, 0.06), accentMat, {x: 0.36, y: 1.04, z: -0.18})
  } else if (archId === 'archive_vault') {
    add(box(0.76, 1.36, 0.58), baseMat, {y: 0.68})
    add(box(0.6, 0.08, 0.06), accentMat, {y: 1.08, z: 0.29})
    add(box(0.6, 0.08, 0.06), accentMat, {y: 0.68, z: 0.29})
    add(box(0.6, 0.08, 0.06), accentMat, {y: 0.28, z: 0.29})
  } else {
    add(new THREE.CylinderGeometry(0.32, 0.42, 0.72, 12), baseMat, {y: 0.36})
    add(new THREE.IcosahedronGeometry(0.28, 1), accentMat, {y: 1.18})
  }
  return parts
}

function disposeObjectTree(root) {
  const seenGeo = new Set()
  const seenMat = new Set()
  const seenTex = new Set()
  root?.traverse?.(node => {
    if (node.geometry && !seenGeo.has(node.geometry)) {
      seenGeo.add(node.geometry)
      node.geometry.dispose?.()
    }
    const mats = Array.isArray(node.material) ? node.material : (node.material ? [node.material] : [])
    for (const mat of mats) {
      if (seenMat.has(mat)) continue
      seenMat.add(mat)
      if (mat.map && !seenTex.has(mat.map)) {
        seenTex.add(mat.map)
        mat.map.dispose?.()
      }
      mat.dispose?.()
    }
  })
}

export function buildArchetypeProp({THREE, slot, status = 'IDLE', lean = false, glbRoot = null, doc = globalThis.document}) {
  const archId = resolveArchetypeId(slot?.archetype_id)
  const arch = ARCHETYPE_MAP[archId]
  const accentColor = HEX_COLOR_RE.test(slot?.accent_color ?? '') ? slot.accent_color.toUpperCase() : arch.defaultAccent
  const label = typeof slot?.custom_label === 'string' && slot.custom_label.trim() ? slot.custom_label.trim() : arch.label
  let curAccent = accentColor
  let curStatus = Object.hasOwn(STATUS_EMISSIVE, status) ? status : 'IDLE'

  const group = new THREE.Group()
  group.name = `sandbox-prop-${slot?.slot_index ?? 0}-${archId}`

  const baseMat = new THREE.MeshStandardMaterial({color: '#2F2544', roughness: 0.65, metalness: 0.18})
  const accentMat = new THREE.MeshStandardMaterial({
    color: accentColor,
    emissive: STATUS_TINT[curStatus] || accentColor,
    emissiveIntensity: STATUS_EMISSIVE[curStatus],
    roughness: 0.35,
    metalness: 0.25,
  })
  const tintMaterials = [accentMat]

  const body = glbRoot ?? buildSilhouette(THREE, archId, baseMat, accentMat, !lean)
  group.add(body)

  const decalTex = makeDecalTexture({THREE, doc, icon: arch.icon, label, status: curStatus, accentColor})
  const decalMat = new THREE.MeshBasicMaterial({color: decalTex ? '#FFFFFF' : accentColor, ...(decalTex ? {map: decalTex} : {}), side: THREE.DoubleSide})
  const decal = new THREE.Mesh(new THREE.PlaneGeometry(0.96, 0.48), decalMat)
  decal.position.set(0, 1.82, 0)
  group.add(decal)

  const meta = {
    slot_index: slot?.slot_index ?? 0,
    tool_id: slot?.tool_id ?? 'omni_custom_tool',
    archetype_id: archId,
    custom_label: label,
  }
  const hitbox = new THREE.Mesh(new THREE.BoxGeometry(1.5, 2.0, 1.0), new THREE.MeshBasicMaterial({visible: false}))
  hitbox.position.set(0, 1.0, 0)
  hitbox.userData.sandboxProp = meta
  group.add(hitbox)

  group.userData.tintMaterials = tintMaterials
  group.userData.decal = decal
  group.userData.hitbox = hitbox
  group.userData.archetypeId = archId

  function applySkin({accentColor: nextAccent, label: nextLabel, status: nextStatus} = {}) {
    const color = HEX_COLOR_RE.test(nextAccent ?? '') ? nextAccent.toUpperCase() : curAccent
    const safeLabel = typeof nextLabel === 'string' && nextLabel.trim() ? nextLabel.trim() : meta.custom_label
    curAccent = color
    if (nextStatus && Object.hasOwn(STATUS_EMISSIVE, nextStatus)) curStatus = nextStatus
    for (const mat of tintMaterials) {
      mat.color?.set?.(color)
      mat.emissive?.set?.(STATUS_TINT[curStatus] || color)
      mat.emissiveIntensity = STATUS_EMISSIVE[curStatus]
    }
    meta.custom_label = safeLabel
    if (decalTex?.userData?.paint) {
      decalTex.userData.paint({nextIcon: arch.icon, nextLabel: safeLabel, nextStatus: curStatus, nextAccent: color})
      decalTex.needsUpdate = true
    }
  }

  function pulse(timeSec) {
    const base = STATUS_EMISSIVE[curStatus]
    if (curStatus === 'RUNNING' || curStatus === 'WAITING_FOR_USER') {
      const wave = 0.5 + 0.5 * Math.sin(timeSec * (curStatus === 'WAITING_FOR_USER' ? 5.2 : 3.2))
      for (const mat of tintMaterials) mat.emissiveIntensity = base * (0.7 + 0.6 * wave)
    } else {
      for (const mat of tintMaterials) mat.emissiveIntensity = base
    }
  }

  function dispose() {
    group.parent?.remove?.(group)
    disposeObjectTree(group)
  }

  return {group, hitbox, applySkin, pulse, dispose, meta, getStatus: () => curStatus}
}

export function createSectorPropStage({THREE, scene, origin = {x: 32, y: 4, z: 32}, lean = false, doc = globalThis.document}) {
  const root = new THREE.Group()
  root.name = 'sandbox-sector-props'
  root.position.set(origin.x, origin.y, origin.z)
  scene?.add?.(root)

  const slots = new Map()
  const statuses = new Map()
  let elapsed = 0

  function materialize({anchors} = {}) {
    const list = Array.isArray(anchors) ? anchors : []
    const keep = new Set()
    const instant = prefersReducedMotion()

    for (const anchor of list) {
      const idx = anchor.slot_index
      keep.add(idx)
      const archId = resolveArchetypeId(anchor.archetype_id)
      const status = statuses.get(anchor.tool_id) ?? 'IDLE'
      const existing = slots.get(idx)

      if (existing && existing.prop.meta.archetype_id === archId && existing.prop.meta.tool_id === anchor.tool_id) {
        existing.prop.applySkin({accentColor: anchor.accent_color, label: anchor.custom_label, status})
        existing.anchor = anchor
        existing.accent_color = anchor.accent_color
        existing.status = status
        existing.prop.group.position.set(anchor.x, anchor.y ?? 0, anchor.z)
        existing.prop.group.rotation.y = anchor.yaw ?? 0
        continue
      }

      if (existing) existing.prop.dispose()

      const prop = buildArchetypeProp({THREE, slot: anchor, status, lean, doc})
      prop.group.position.set(anchor.x, anchor.y ?? 0, anchor.z)
      prop.group.rotation.y = anchor.yaw ?? 0
      const startScale = instant ? 1 : 0.15
      prop.group.scale.set(startScale, startScale, startScale)
      root.add(prop.group)
      slots.set(idx, {prop, anchor, scale: startScale, accent_color: anchor.accent_color, status})
    }

    for (const [idx, entry] of [...slots.entries()]) {
      if (!keep.has(idx)) {
        entry.prop.dispose()
        slots.delete(idx)
      }
    }
    return getSnapshot()
  }

  function setPropStatus(toolId, status) {
    if (typeof toolId !== 'string' || !Object.hasOwn(STATUS_EMISSIVE, status)) return
    statuses.set(toolId, status)
    for (const entry of slots.values()) {
      if (entry.prop.meta.tool_id === toolId) {
        entry.status = status
        entry.prop.applySkin({accentColor: entry.accent_color, status})
      }
    }
  }

  function getHitboxes() {
    return [...slots.values()].map(entry => entry.prop.hitbox)
  }

  function getAnchorWorldPos(slotIndex) {
    const entry = slots.get(slotIndex)
    if (!entry) return null
    return {
      x: origin.x + entry.anchor.x,
      y: origin.y + (entry.anchor.y ?? 0),
      z: origin.z + entry.anchor.z,
      yaw: entry.anchor.yaw ?? 0,
    }
  }

  function getSnapshot() {
    return [...slots.values()]
      .sort((a, b) => a.anchor.slot_index - b.anchor.slot_index)
      .map(entry => ({
        slot_index: entry.anchor.slot_index,
        tool_id: entry.prop.meta.tool_id,
        archetype_id: entry.prop.meta.archetype_id,
        accent_color: entry.accent_color,
        custom_label: entry.prop.meta.custom_label,
        status: entry.status,
        scale: Math.round(entry.scale * 1000) / 1000,
      }))
  }

  function update(dt) {
    const step = Number.isFinite(dt) && dt > 0 ? Math.min(0.1, dt) : 0
    elapsed += step
    for (const entry of slots.values()) {
      if (entry.scale < 1) {
        entry.scale = Math.min(1, entry.scale + step * 4.5)
        entry.prop.group.scale.set(entry.scale, entry.scale, entry.scale)
      }
      entry.prop.pulse(elapsed)
    }
  }

  function dispose() {
    for (const entry of slots.values()) entry.prop.dispose()
    slots.clear()
    root.parent?.remove?.(root)
  }

  return {root, materialize, setPropStatus, getHitboxes, getAnchorWorldPos, getSnapshot, update, dispose}
}
