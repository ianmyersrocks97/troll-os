import assert from 'node:assert/strict'
import {test} from 'node:test'
import {createPress} from './ink.mjs'

// A canvas that only holds words: every symbol is a full block, the scene is whatever `light` says.
let light = 0
const canvas = () => { const node = {width: 0, height: 0}, ctx = new Proxy({
  getImageData: (x, y, w, h) => ({data: new Uint8ClampedArray(w * h * 4).fill(node.scene ? light : 255)}),
  createImageData: (w, h) => ({data: new Uint8ClampedArray(w * h * 4)}),
}, {get: (o, k) => o[k] ?? (() => {}), set: () => true}); node.getContext = () => ctx; return node }

test('a part print reports the totals of the whole view', t => {
  const made = []
  globalThis.document = {createElement: () => { const c = canvas(); made.push(c); return c }}
  t.after(() => { delete globalThis.document })
  const press = createPress(canvas(), {v: 1, font: 'x', g: [], a: []})
  made[0].scene = true
  press.resize({cols: 4, rows: 2, cw: 6, ch: 9})
  const part = value => press.print({area: [1, 0, 2, 1], patch: new Uint32Array(54).fill(value)})
  const totals = ({used, distinct}) => [used, distinct]
  assert.deepEqual(totals(press.print()), [0, 1])
  assert.deepEqual(totals(part(0xffffffff)), [1, 2])
  assert.deepEqual(totals(part(0xff000000)), [0, 1])
  light = 255
  assert.equal(press.print().used, 8)
  assert.equal(part(0xff000000).used, 7)
})
