import test from 'node:test'
import assert from 'node:assert/strict'
import {ARCHETYPE_REGISTRY} from '../src/world/sandbox/sector-layout.js'
import {resolveToolAsset, buildArchetypeProp, createSectorPropStage} from '../src/world/sandbox/archetype-props.js'

function createFakeThree() {
  const stats = {geoDisposed: 0, matDisposed: 0}
  class Vec3 {
    constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z }
    set(x, y, z) { this.x = x; this.y = y; this.z = z; return this }
  }
  class Color {
    constructor(v = '#ffffff') { this.v = v }
    set(v) { this.v = v; return this }
  }
  class Obj {
    constructor() {
      this.children = []
      this.parent = null
      this.position = new Vec3()
      this.rotation = new Vec3()
      this.scale = new Vec3(1, 1, 1)
      this.userData = {}
    }
    add(...items) {
      for (const item of items) {
        item.parent = this
        this.children.push(item)
      }
    }
    remove(item) {
      const i = this.children.indexOf(item)
      if (i >= 0) { this.children.splice(i, 1); item.parent = null }
    }
    traverse(fn) {
      fn(this)
      for (const child of [...this.children]) child.traverse(fn)
    }
  }
  class Group extends Obj {}
  class Geo {
    constructor(...args) { this.args = args }
    dispose() { stats.geoDisposed++ }
  }
  class Mat {
    constructor(opts = {}) {
      Object.assign(this, opts)
      this.color = new Color(opts.color)
      this.emissive = new Color(opts.emissive)
    }
    dispose() { stats.matDisposed++ }
  }
  class Mesh extends Obj {
    constructor(geometry, material) {
      super()
      this.geometry = geometry
      this.material = material
    }
  }
  return {
    stats,
    DoubleSide: 2,
    Group,
    Mesh,
    BoxGeometry: Geo,
    CylinderGeometry: Geo,
    OctahedronGeometry: Geo,
    IcosahedronGeometry: Geo,
    PlaneGeometry: Geo,
    MeshStandardMaterial: Mat,
    MeshBasicMaterial: Mat,
  }
}

test('resolveToolAsset produces Build Guide tool_asset.json bundles with omni_terminal fallback', () => {
  const cal = resolveToolAsset('family_calendar')
  assert.equal(cal.tool_id, 'family_calendar')
  assert.equal(cal.tier_3d.archetype_id, 'wall_board')
  assert.equal(cal.tier_3d.fallback_archetype_id, 'omni_terminal')
  assert.ok(cal.tier_2d.icon_svg && cal.tier_2_5d.card_template)

  const custom = resolveToolAsset({
    tool_id: 'custom_synth',
    archetype_id: 'nonexistent_prop',
    accent_color: '#12ab34',
    custom_label: 'Custom Synth',
  })
  assert.equal(custom.tier_3d.archetype_id, 'omni_terminal')
  assert.equal(custom.tier_3d.interaction_verb, 'channeling_tapping')
  assert.equal(custom.tier_2d.accent_color, '#12AB34')
  assert.equal(custom.display_name, 'Custom Synth')
})

test('all 10 core archetypes build with tint materials, hitbox metadata, skinning, and clean disposal', () => {
  const THREE = createFakeThree()
  for (const arch of ARCHETYPE_REGISTRY) {
    const built = buildArchetypeProp({
      THREE,
      slot: {slot_index: 0, tool_id: `t_${arch.id}`, archetype_id: arch.id, accent_color: arch.defaultAccent, custom_label: arch.label},
      status: 'IDLE',
      doc: null,
    })
    assert.equal(built.group.userData.archetypeId, arch.id)
    assert.ok(built.group.userData.tintMaterials.length >= 1)
    assert.equal(built.hitbox.userData.sandboxProp.tool_id, `t_${arch.id}`)
    built.applySkin({accentColor: '#FF5500', label: 'Renamed', status: 'RUNNING'})
    assert.equal(built.getStatus(), 'RUNNING')
    assert.equal(built.meta.custom_label, 'Renamed')
    // Subsequent status-only update preserves renamed label and updated tint.
    built.applySkin({status: 'WAITING_FOR_USER'})
    assert.equal(built.getStatus(), 'WAITING_FOR_USER')
    assert.equal(built.meta.custom_label, 'Renamed')
    assert.equal(built.group.userData.tintMaterials[0].color.v, '#FF5500')
    built.dispose()
  }
  assert.ok(THREE.stats.geoDisposed >= 10)
  assert.ok(THREE.stats.matDisposed >= 20)
})

test('createSectorPropStage hot-skins in-place, hot-swaps replaced props, and disposes cleanly', () => {
  const THREE = createFakeThree()
  const scene = new THREE.Group()
  const stage = createSectorPropStage({THREE, scene, origin: {x: 32, y: 4, z: 32}, doc: null})

  const anchorsA = [
    {slot_index: 0, tool_id: 'family_calendar', archetype_id: 'wall_board', accent_color: '#4A90E2', custom_label: 'Week', x: -3, y: 0, z: -2, yaw: 0},
    {slot_index: 1, tool_id: 'media_player', archetype_id: 'media_console', accent_color: '#C084FC', custom_label: 'Music', x: 3, y: 0, z: -2, yaw: 0},
  ]
  stage.materialize({anchors: anchorsA})
  assert.equal(stage.getHitboxes().length, 2)
  assert.deepEqual(stage.getAnchorWorldPos(0), {x: 29, y: 4, z: 30, yaw: 0})
  const disposedAfterFirst = THREE.stats.geoDisposed

  // Hot-skin slot 0 without disposing/recreating mesh.
  stage.materialize({anchors: [{...anchorsA[0], accent_color: '#6FF0DA', custom_label: 'Updated'}, anchorsA[1]]})
  assert.equal(THREE.stats.geoDisposed, disposedAfterFirst)
  assert.equal(stage.getSnapshot()[0].custom_label, 'Updated')

  // Hot-swap slot 0 archetype + drop slot 1 -> both old meshes disposed.
  stage.materialize({anchors: [{slot_index: 0, tool_id: 'file_vault', archetype_id: 'archive_vault', accent_color: '#9FA8DA', custom_label: 'Vault', x: -3, y: 0, z: -2, yaw: 0}]})
  assert.equal(stage.getHitboxes().length, 1)
  assert.ok(THREE.stats.geoDisposed > disposedAfterFirst)

  // Scale-in tick completes smoothly.
  for (let i = 0; i < 20; i++) stage.update(0.05)
  assert.equal(stage.getSnapshot()[0].scale, 1)

  stage.setPropStatus('file_vault', 'WAITING_FOR_USER')
  assert.equal(stage.getSnapshot()[0].status, 'WAITING_FOR_USER')

  stage.dispose()
  assert.equal(stage.getHitboxes().length, 0)
  assert.equal(scene.children.length, 0)
})
