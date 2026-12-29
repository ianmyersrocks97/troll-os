import {keepOverlay} from '../../../../../scaffold/interface/genesis/arena/ascii/layers.mjs'
import {createArchitecture, FINISHES, PIECES, snapPlacement, snapshotSurface} from './architecture.js'
import {createWizardGestures, readWizardHand} from './gestures.js'
import {createWizardHand} from './hand.js'
import {createMagic} from './magic.js'
import {createWizardTargets} from './targets.js'

const TOOLS = ['palm', 'wand', 'hammer']
const RANGE = 20
const MAX_EDITS = 128
const WINDUP = .32
const clampAim = value => Math.max(-1, Math.min(1, value))

/** First-person wizard construction and spell systems. World units are metres. */
export function createWizard({THREE, scene, camera, onImpact = () => {}, onChange = () => {}, quality = 'high'}) {
  const low = quality === 'low' || quality === 'lean' || quality === 'mobile'
  const root = new THREE.Group()
  root.name = 'Wizard suite'
  scene.add(root)
  const resources = new Set()
  const architecture = createArchitecture(THREE, resources, low)
  const hand = createWizardHand(THREE, root, camera, low, resources)
  const magic = createMagic(THREE, root, resources, low)
  const targets = createWizardTargets(THREE, scene, camera, low)
  const history = [], occupied = new Set(), finishes = new Map()
  const construction = new THREE.Group()
  construction.name = 'Wizard construction'
  root.add(construction)
  const grid = architecture.grid
  grid.visible = false
  root.add(keepOverlay(grid))

  const ray = new THREE.Raycaster()
  const cursor = new THREE.Vector2(0, 0)
  const center = new THREE.Vector3(), forward = new THREE.Vector3()
  const a = new THREE.Vector3(), b = new THREE.Vector3(), castDirection = new THREE.Vector3()
  const pinch = new THREE.Vector3(), point = new THREE.Vector3(), edge = new THREE.Vector3(), down = new THREE.Vector3(0, -1, 0)
  let build = false, spells = false, tool = 'palm', piece = 'stairs', disposed = false
  let aim = null, surface = null, ghost = null
  let untilAim = 0, sinceHand = Infinity, tracking = null, time = 0
  let chargedBy = null, chargedUntil = 0, summonAfter = 0, flickAfter = 0, placeAfter = 0
  let paintAt = null, paintUntil = 0
  const ghosts = new Map()

  function cameraPose() {
    camera.getWorldPosition(center)
    camera.getWorldDirection(forward)
  }

  function target() {
    camera.updateWorldMatrix(true, false)
    ray.setFromCamera(cursor, camera)
    return targets.trace(ray.ray.origin, ray.ray.direction, RANGE)
  }

  function clearCharge() {
    chargedBy = null
    gestures.consumeCharge()
    magic.charge(false)
  }

  function setEnabled({build: nextBuild = build, spells: nextSpells = spells} = {}) {
    if (disposed) return
    const wasEnabled = root.visible
    build = Boolean(nextBuild)
    const wasSpells = spells
    spells = Boolean(nextSpells)
    construction.visible = build
    if (!build) {
      if (ghost) ghost.visible = false
      grid.visible = false
      surface = null
      aim = null
      paintAt = null
      magic.ribbon(a, b, null, center)
    }
    if (wasSpells && !spells) {
      gestures.reset()
      clearCharge()
      magic.stopSpells()
    }
    if (!build && !spells) {
      tracking = null
      sinceHand = Infinity
      magic.clearTransient()
    }
    root.visible = build || spells
    if (root.visible !== wasEnabled || build) targets.invalidate()
    untilAim = 0
    cameraPose()
    hand.update(0, {enabled: build || spells, hand: tracking, chosenTool: build ? tool : 'palm', charging: Boolean(chargedBy), working: false})
  }

  function setTool(next) {
    if (disposed || !TOOLS.includes(next)) return false
    tool = next
    if (build) {
      hand.update(0, {enabled: true, hand: tracking, chosenTool: tool, charging: Boolean(chargedBy), working: Boolean(surface || aim)})
      onChange(next[0].toUpperCase() + next.slice(1) + ' ready')
    }
    return true
  }

  function setPiece(next) {
    if (disposed || !PIECES.includes(next)) return false
    piece = next
    if (ghost) ghost.visible = false
    untilAim = 0
    if (build) onChange('Pattern selected · ' + next)
    return true
  }

  function setAim(x, y) {
    if (disposed || !Number.isFinite(x) || !Number.isFinite(y)) return false
    cursor.set(clampAim(x), clampAim(y))
    return true
  }

  function selectSurface() {
    if (!build || disposed) return null
    targets.invalidate()
    // A batten or narrow window muntin can sit in front of a usable wall.
    // Only look a few centimetres behind it, never through a separate room.
    let selected = null, nearest = Infinity
    camera.updateWorldMatrix(true, false)
    ray.setFromCamera(cursor, camera)
    targets.trace(ray.ray.origin, ray.ray.direction, RANGE, .06, false, hit => {
      nearest = Math.min(nearest, hit.distance)
      if (hit.distance - nearest > .38) return true
      const face = snapshotSurface(THREE, hit)
      if (face && (!selected || face.width * face.height > selected.width * selected.height)) selected = face
      return !!face && Math.min(face.width, face.height) >= .3
    })
    surface = selected
    if (!selected) {
      onChange('Aim at a wall or floor to change its finish')
      return null
    }
    if (ghost) ghost.visible = false
    grid.visible = false
    onChange('Surface selected')
    return {position: selected.center.clone(), normal: selected.normal.clone(), instanceId: selected.instanceId ?? null}
  }

  function cancelSurface() {
    if (!surface || disposed) return false
    surface = null
    untilAim = 0
    return true
  }

  function restyle(style) {
    if (!build || disposed || !FINISHES.includes(style) || !surface) return false
    if (history.length >= MAX_EDITS) { onChange('Undo an edit to make room for more'); return false }
    const selected = surface
    if (!selected.object.parent) { cancelSurface(); onChange('That surface moved. Select it again.'); return false }
    const key = [selected.object.uuid, ...selected.center.toArray().map(n => n.toFixed(2)),
      ...selected.normal.toArray().map(n => n.toFixed(3))].join(':')
    const previous = finishes.get(key)
    const group = architecture.finish(style, selected)
    group.userData.wizardIgnore = true
    previous?.removeFromParent()
    construction.add(group)
    finishes.set(key, group)
    history.push({kind: 'finish', key, group, previous})
    paintAt = selected.center.clone().addScaledVector(selected.normal, .15)
    paintUntil = time + .48
    magic.burst(selected.center, selected.normal, selected)
    hand.recoil()
    surface = null
    untilAim = 0
    onImpact(selected.center.clone())
    onChange('Applied ' + ({truss: 'king-post truss', timber: 'timber frame', plaster: 'lime plaster', stone: 'dressed ashlar'})[style])
    return true
  }

  function placement(hit) {
    cameraPose()
    // A ray into the last few centimetres of a tread can strike its riser.
    // Confirm the top belongs to that same instance before snapping furniture.
    if (hit && piece !== 'wall' && Math.abs(hit.normal.y) < .55) {
      point.copy(hit.point).addScaledVector(hit.normal, -.015)
      point.y += .16
      const top = targets.trace(point, down, .165, .001, true)
      if (top && top.object === hit.object && top.instanceId === hit.instanceId &&
          top.point.y - hit.point.y <= .10) hit = top
    }
    return snapPlacement(THREE, hit, piece, center)
  }

  function place() {
    if (!build || disposed || surface || time < placeAfter) return false
    if (history.length >= MAX_EDITS) { onChange('Undo an edit to make room for more'); return false }
    targets.invalidate()
    const hit = target()
    const snapped = placement(hit)
    if (!snapped) {
      onChange(piece === 'wall' ? 'Aim at a wall or floor' : 'Aim at a floor to place ' + piece)
      return false
    }
    const {position, yaw, key} = snapped
    if (occupied.has(key)) { onChange('That grid position is occupied'); return false }
    const group = architecture.build(piece, false)
    group.position.copy(position)
    group.rotation.y = yaw
    construction.add(group)
    targets.invalidate()
    occupied.add(key)
    history.push({kind: 'piece', key, group, piece})
    placeAfter = time + .18
    paintAt = hit.point.clone().addScaledVector(hit.normal, .13)
    paintUntil = time + .40
    magic.burst(hit.point, hit.normal)
    hand.recoil()
    onImpact(hit.point.clone())
    onChange('Placed ' + piece)
    return true
  }

  function undo() {
    if (disposed) return false
    const edit = history.pop()
    if (!edit) return false
    const {key, group, previous} = edit
    group.removeFromParent()
    if (edit.kind === 'piece') {
      occupied.delete(key)
    } else if (previous) {
      construction.add(previous)
      finishes.set(key, previous)
    } else {
      finishes.delete(key)
    }
    targets.invalidate()
    placeAfter = time
    untilAim = 0
    onChange('Undid ' + (edit.piece ?? 'surface finish'))
    return true
  }

  function summon() {
    if (disposed || !spells || time < summonAfter) return false
    cameraPose()
    targets.invalidate()
    const aimed = target()
    let hit = aimed?.normal.y > .55 && aimed.distance < 6 ? aimed : null
    if (!hit) {
      edge.set(forward.x, 0, forward.z).normalize()
      point.copy(center).addScaledVector(edge, 2.2).addScaledVector(down, -.20)
      hit = targets.trace(point, down, 11, .06, true)
    }
    if (!hit) { onChange('Find solid ground to summon boulders'); return false }
    magic.summon(hit.point, hit.normal)
    summonAfter = time + 1.15
    onChange('Boulders summoned')
    return true
  }

  function beginCharge(source) {
    if (disposed || !spells || chargedBy || time < flickAfter) return false
    chargedBy = source
    chargedUntil = time + 9
    magic.charge(true)
    onChange('Charge held · flick to cast')
    return true
  }

  function charge() {
    return beginCharge('control')
  }

  function release(handPose = null) {
    if (disposed || !spells || !chargedBy || time < flickAfter) return false
    cameraPose()
    hand.pinch(pinch, handPose?.pinchTip ?? tracking?.pinchTip)
    camera.updateWorldMatrix(true, false)
    const aimX = handPose ? clampAim(cursor.x + (.52 - handPose.point.x) * .45 + handPose.forward.x * .15) : cursor.x
    const aimY = handPose ? clampAim(cursor.y + (.50 - handPose.point.y) * .23 + (handPose.forward.y - .75) * .15) : cursor.y
    ray.setFromCamera(edge.set(aimX, aimY, 0), camera)
    const hit = targets.trace(ray.ray.origin, ray.ray.direction, RANGE)
    point.copy(hit?.point ?? ray.ray.at(16, point))
    castDirection.subVectors(point, pinch)
    if (castDirection.lengthSq() < .04 || castDirection.dot(forward) <= 0) castDirection.copy(forward)
    castDirection.normalize()
    const rocks = magic.countRocks()
    if (!magic.shoot(pinch, castDirection)) return false
    clearCharge()
    flickAfter = time + .38
    hand.recoil()
    onChange(rocks ? 'Boulder launched' : 'Arcane bolt launched')
    return true
  }

  function flick() {
    return release()
  }

  const gestures = createWizardGestures({onSummon: summon, onCharge: () => beginCharge('tracking'),
    onFlick: release, onCancel: () => { if (chargedBy === 'tracking') clearCharge() }})

  function landmarks(points, timeMs) {
    if (disposed || (!build && !spells)) return false
    tracking = Number.isFinite(timeMs) ? readWizardHand(points) : null
    sinceHand = tracking ? 0 : Infinity
    if (spells) gestures.sample(tracking, timeMs)
    return Boolean(tracking)
  }

  function update(dtSeconds) {
    if (disposed || !root.visible || !Number.isFinite(dtSeconds) || dtSeconds <= 0) return
    const dt = Math.min(.10, dtSeconds)
    time += dt
    sinceHand += dt
    targets.update(dt)
    if (tracking && sinceHand > WINDUP) {
      tracking = null
      gestures.reset()
    }
    if (chargedBy && time > chargedUntil) clearCharge()
    cameraPose()

    untilAim -= dt
    if (build && !surface && untilAim <= 0) {
      aim = target()
      untilAim = low ? .11 : .066
      if (!ghosts.has(piece)) {
        const preview = architecture.build(piece, true)
        preview.userData.wizardIgnore = true
        ghosts.set(piece, preview)
        root.add(keepOverlay(preview))
      }
      if (ghost) ghost.visible = false
      ghost = ghosts.get(piece)
      const snapped = placement(aim)
      ghost.visible = Boolean(snapped && !occupied.has(snapped.key))
      grid.visible = ghost.visible
      if (ghost.visible) {
        grid.position.copy(snapped.position)
        if (piece === 'wall' && Math.abs(aim.normal.y) < .55) {
          grid.position.y += 1.17
          grid.quaternion.setFromUnitVectors(down, aim.normal)
        } else {
          grid.rotation.set(0, snapped.yaw, 0)
        }
        ghost.position.copy(snapped.position)
        ghost.rotation.y = snapped.yaw
      }
    }
    const current = build && !chargedBy ? surface?.center ?? (paintAt && time < paintUntil ? paintAt : aim?.point) : null
    hand.update(dt, {enabled: build || spells, hand: tracking, chosenTool: build ? tool : 'palm',
      charging: Boolean(chargedBy), working: Boolean(current)})
    if (build && current) {
      hand.tips(a, b)
      magic.ribbon(a, b, current, center)
    } else magic.ribbon(a, b, null, center)
    if (chargedBy) hand.pinch(pinch, tracking?.pinchTip)
    magic.update(dt, center, forward, pinch, (from, direction, travel) => targets.trace(from, direction, travel, .002), onImpact)
  }

  function getState() {
    return {build, spells, tool, piece, tracking: Boolean(tracking), charging: Boolean(chargedBy),
      rocks: magic.countRocks(), projectiles: magic.countShots(), selected: Boolean(surface),
      placements: occupied.size, finishes: finishes.size, undoCount: history.length, disposed}
  }

  function dispose() {
    if (disposed) return
    setEnabled({build: false, spells: false})
    disposed = true
    root.removeFromParent()
    root.clear()
    for (const resource of resources) resource.dispose()
    resources.clear()
    history.length = 0
    occupied.clear()
    finishes.clear()
    ghosts.clear()
  }

  setEnabled()
  return {setEnabled, setTool, setPiece, setAim, update, landmarks, selectSurface, cancelSurface, restyle, place,
    undo, summon, charge, flick, dispose, getState}
}
