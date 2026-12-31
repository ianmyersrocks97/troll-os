import test from 'node:test'
import assert from 'node:assert/strict'
import {PANTHEON_ROOMS, TRACK_A_STYLES, TRACK_B_SKINS, MORPH_ENTITIES} from './pantheon-styles.mjs'
import {GAME_LOOKS} from '../arena/materials/lbf-looks.mjs'
import {MORPH_CURSORS, cursorStyleFor, createMorphCursorState, paintMorphCursor} from './morph-cursors.mjs'
import {CROSSHAIR_STYLES, crosshairStyleFor, createMorphCrosshairState, paintMorphCrosshair} from './morph-crosshair.mjs'

function mockCanvas2D() {
  let ops = 0
  let nonFinite = false
  const check = args => {
    for (const v of args) {
      if (typeof v === 'number' && !Number.isFinite(v)) nonFinite = true
    }
  }
  const grad = {addColorStop() {}}
  const ctx = new Proxy({
    createRadialGradient(...a) { check(a); return grad },
    createLinearGradient(...a) { check(a); return grad },
    setLineDash() {},
  }, {
    get(target, prop) {
      if (prop in target) return target[prop]
      return (...args) => { ops++; check(args) }
    },
  })
  return {ctx, stats: () => ({ops, nonFinite}), reset() { ops = 0; nonFinite = false }}
}

test('all 13 morph cursors and 13 paired crosshairs are strictly 2D or 3D (no 2.5D) with clean OPS palette', () => {
  assert.equal(MORPH_CURSORS.length, 13)
  assert.equal(CROSSHAIR_STYLES.length, 13)
  assert.equal(new Set(MORPH_CURSORS.map(c => c.id)).size, 13)
  assert.deepEqual(MORPH_CURSORS.map(c => c.id), CROSSHAIR_STYLES.map(c => c.id))

  const dims = new Set(MORPH_CURSORS.map(c => c.dimension))
  assert.ok(dims.has('2D') && dims.has('3D'), 'Must span 2D and 3D')
  assert.ok(!dims.has('2.5D'), 'No 2.5D styles should remain — all volumetric styles are true 3D')

  // OPS generic matte toy-block guardrail (no Lego brand hexes)
  const opsCursor = cursorStyleFor('ops_toy_blocks')
  const opsCrosshair = crosshairStyleFor('ops_toy_blocks')
  assert.equal(opsCursor.id, 'snapping_block_swarm')
  assert.equal(opsCrosshair.id, 'snapping_block_swarm')
  assert.doesNotMatch(JSON.stringify([opsCursor, opsCrosshair]), /lego|b40000|0055bf|f2cd37|237841|f2f3f2|1b2a34|fe8a18|a0a5a9|582a12|6c6e68/i)
})

test('liquid, jelly, clay, paint, ink, and cord cursors physically stretch and drag along their 6-node spring chain', () => {
  for (const id of ['magnetic_ferrofluid', 'stepped_clay', 'chroma_key_gel', 'bleeding_ink_wash', 'living_paint_dab', 'braided_cord']) {
    const s = createMorphCursorState({style: id})
    assert.equal(s.style.dimension, '3D', `${id} must be 3D`)
    s.move(100, 100, 1 / 60)
    s.step(1 / 60)
    for (let i = 1; i <= 6; i++) {
      s.move(100 + i * 18, 100 + i * 4, 1 / 60)
      s.step(1 / 60)
    }
    assert.ok(s.stretch > 8, `${id} should stretch and drag behind fast motion (got ${s.stretch.toFixed(2)}px)`)
    assert.ok(s.dragNodes[5].x < s.x, `${id} tail node should lag behind head during rightward drag`)
    // Settles elastically back when stationary
    for (let i = 0; i < 90; i++) s.step(1 / 60)
    assert.ok(s.stretch < 1.5, `${id} should spring back smoothly at rest (got ${s.stretch.toFixed(2)}px)`)
  }
})

test('every Pantheon Room, Track A filter, Track B skin, Morph Entity, and 27 Game Looks resolves cleanly', () => {
  for (let i = 0; i < 13; i++) {
    const expected = MORPH_CURSORS[i].id
    assert.equal(cursorStyleFor(PANTHEON_ROOMS[i].presetId).id, expected)
    assert.equal(cursorStyleFor(PANTHEON_ROOMS[i].roomCode).id, expected)
    assert.equal(cursorStyleFor(TRACK_A_STYLES[i].id).id, expected)
    assert.equal(cursorStyleFor(TRACK_B_SKINS[i].id).id, expected)
    assert.equal(cursorStyleFor(MORPH_ENTITIES[i].id).id, expected)
    assert.equal(crosshairStyleFor(PANTHEON_ROOMS[i].presetId).id, expected)
    // Composite Pantheon style state object
    assert.equal(cursorStyleFor({presetId: 'mixed', trackA: TRACK_A_STYLES[i].id, trackB: 'default', morphEntity: 'default'}).id, expected)
    assert.equal(cursorStyleFor({presetId: 'mixed', trackA: 'default', trackB: 'default', morphEntity: MORPH_ENTITIES[i].id}).id, expected)
  }
  for (const look of GAME_LOOKS) {
    const c = cursorStyleFor(look.id)
    const x = crosshairStyleFor(look.id)
    assert.ok(c && x && c.id === x.id, `Look ${look.id} should pair identically`)
  }
})

test('all 13 morph cursors render finite geometry across idle, motion/shake, click, and calm modes', () => {
  const {ctx, stats, reset} = mockCanvas2D()
  for (const spec of MORPH_CURSORS) {
    const s = createMorphCursorState({style: spec.id})
    // Idle
    s.move(200, 180, 1 / 60)
    s.step(1 / 60)
    reset()
    paintMorphCursor(ctx, s)
    assert.ok(stats().ops > 5 && !stats().nonFinite, `Idle failed for ${spec.id}`)

    // Fast motion + shake
    s.move(260, 195, 1 / 60)
    s.move(205, 170, 1 / 60)
    s.move(285, 210, 1 / 60)
    s.step(1 / 60)
    assert.ok(s.speed > 50, `Expected velocity on motion for ${spec.id}`)
    reset()
    paintMorphCursor(ctx, s)
    assert.ok(stats().ops > 5 && !stats().nonFinite, `Motion failed for ${spec.id}`)

    // Click impact
    s.press(285, 210)
    assert.equal(s.clickBurst, 1)
    reset()
    paintMorphCursor(ctx, s)
    assert.ok(stats().ops > 5 && !stats().nonFinite, `Click failed for ${spec.id}`)

    // Calm / reduced motion freezes trails & renders cleanly
    s.release()
    s.step(0.5, {calm: true})
    assert.equal(s.trail.length, 0)
    assert.equal(s.particles.length, 0)
    reset()
    paintMorphCursor(ctx, s, {calm: true})
    assert.ok(stats().ops > 5 && !stats().nonFinite, `Calm failed for ${spec.id}`)
  }
})

test('all 13 paired sandbox crosshairs gently expand on shoot, shift into alternate form & color on hit, and decay cleanly', () => {
  const {ctx, stats, reset} = mockCanvas2D()
  for (const spec of CROSSHAIR_STYLES) {
    const xh = createMorphCrosshairState({style: spec.id})
    assert.equal(xh.alternateFormActive, false)
    assert.equal(xh.currentColor, spec.accent)

    // Idle paint
    reset()
    paintMorphCrosshair(ctx, xh, 48, 48)
    assert.ok(stats().ops > 4 && !stats().nonFinite, `Crosshair idle failed for ${spec.id}`)

    // Shooting gently expands outward without flipping into hit alternate form
    xh.shoot(1.0)
    assert.ok(xh.expand > 0.4, `Shoot should expand crosshair for ${spec.id}`)
    assert.equal(xh.alternateFormActive, false)
    xh.sway(12, -8)
    xh.step(1 / 60)
    reset()
    paintMorphCrosshair(ctx, xh, 48, 48)
    assert.ok(stats().ops > 4 && !stats().nonFinite, `Crosshair shoot failed for ${spec.id}`)

    // Hitting target transforms into alternate form AND shifts color
    xh.hit({heavy: false, kill: false})
    assert.equal(xh.alternateFormActive, true)
    assert.equal(xh.currentColor, spec.hitColor)
    assert.notEqual(spec.hitColor, spec.accent, `Hit color should visually differ for ${spec.id}`)
    reset()
    paintMorphCrosshair(ctx, xh, 48, 48)
    assert.ok(stats().ops > 4 && !stats().nonFinite, `Crosshair hit failed for ${spec.id}`)

    // Heavy kill confirm
    xh.hit({heavy: true, kill: true})
    reset()
    paintMorphCrosshair(ctx, xh, 48, 48)
    assert.ok(stats().ops > 4 && !stats().nonFinite, `Crosshair kill failed for ${spec.id}`)

    // Decays smoothly back to idle
    for (let i = 0; i < 60; i++) xh.step(0.03)
    assert.equal(xh.alternateFormActive, false)
    assert.ok(xh.expand < 0.01)
  }
})
