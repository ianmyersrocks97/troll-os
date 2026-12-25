// HV4-09 Calm zero-idle-redraw contract. Node-only: mocks Canvas/DOM and the
// City renderer imports so the real engine.mjs can be exercised offline.
import {after, test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync, writeFileSync, mkdtempSync, rmSync} from 'node:fs'
import {join} from 'node:path'
import {tmpdir} from 'node:os'

const GEN = import.meta.dirname
const fileUrl = (p) => 'file:///' + p.replace(/\\/g, '/')
const TMP = mkdtempSync(join(tmpdir(), 'hg-calm-'))
after(() => rmSync(TMP, { recursive: true, force: true }))

writeFileSync(join(TMP, 'mock-grid.mjs'), `
export const layoutGrid = () => ({width:400,height:400,cw:10,ch:10,cols:40,rows:40})
export const atlas = {width:8,height:8,cols:1,rows:1,ramp:[],edges:[]}
export const stableGlyph = () => 1
export const variantOf = () => 0.1
export const ditherOf = () => 0.1
export const edgeId = () => 1
export const h01 = () => 0
`)
writeFileSync(join(TMP, 'mock-tokens.mjs'), `export const palette = { void: '#0a0a0a' }\n`)
writeFileSync(join(TMP, 'mock-materials.mjs'), `
export const MATERIALS = {
  jelly:{levels:['.:','o0','Q8','M@W']},
  water:{levels:['.:','-+','/\\\\','%#M']},
  paper:{levels:['.:','-+','/\\\\','%#M']},
  cloth:{levels:['.:','o0','Q8','M@W']},
  fire:{levels:['.:','o0','Q8','M@W']},
  crystal:{levels:['.:','o0','Q8','M@W']},
}
`)
const mock = (name) => fileUrl(join(TMP, 'mock-' + name + '.mjs'))

const CITY = [
  ["from 'city/renderer/grid.ts'", `from '${mock('grid')}'`],
  ["from 'city/tokens/index.ts'", `from '${mock('tokens')}'`],
  ["from 'city/renderer/materials.ts'", `from '${mock('materials')}'`],
]
const PREP = {
  './scenery.mjs': null, // filled below
  './touch.mjs': null,   // filled below
}
function prep(name, extra){
  let src = readFileSync(join(GEN, name), 'utf8')
  for(const [a,b] of CITY) src = src.split(a).join(b)
  for(const [a,b] of Object.entries(extra||{})) src = src.split(a).join(b)
  src = src.replace(/from '\.\/([^']+)'/g, (m, p) => {
    const url = fileUrl(join(GEN, p))
    if (PREP['./'+p]) return `from '${PREP['./'+p]}'`
    return p.endsWith('.json') ? `from '${url}' with {type:'json'}` : `from '${url}'`
  })
  const out = join(TMP, 'prep-' + name.replace(/\//g, '-'))
  writeFileSync(out, src)
  return fileUrl(out)
}
PREP['./scenery.mjs'] = prep('scenery.mjs')
PREP['./touch.mjs'] = prep('touch.mjs')
const engineUrl = prep('engine.mjs', {
  './scenery.mjs': PREP['./scenery.mjs'],
  './touch.mjs': PREP['./touch.mjs'],
})

// ---- Browser/DOM mocks ----
let now = 1000
globalThis.performance = { now: () => now }
globalThis.devicePixelRatio = 1
globalThis.__PORTRAITS__ = []
globalThis.__HEADS__ = {}
globalThis.__ATLAS__ = 'data:image/png;base64,AAAA'
globalThis.__GLYPHS__ = ''
globalThis.matchMedia = () => ({matches: false, addEventListener(){}, remove(){}})
globalThis.ResizeObserver = class { observe(){} disconnect(){} }
let rafId = 0, rafCb = null
globalThis.requestAnimationFrame = (cb) => { rafId++; rafCb = cb; return rafId }
globalThis.cancelAnimationFrame = () => { rafCb = null; rafId = 0 }
function advance(ms){
  now += ms
  const cb = rafCb
  rafCb = null
  rafId = 0
  if (cb) cb(now)
}
const ctx = {
  drawImage(){}, getImageData(){ return { data: new Uint8ClampedArray(4) } }, putImageData(){},
  createLinearGradient(){ return { addColorStop(){} } },
  fillStyle:'', fillRect(){}, globalCompositeOperation:'', imageSmoothingQuality:'high',
  font:'', textBaseline:'', textAlign:'start', globalAlpha:1, shadowColor:'transparent', shadowBlur:0,
  fillText(){}, measureText(){ return { width: 0 } },
  createRadialGradient(){ return { addColorStop(){} } },
  save(){}, restore(){}, translate(){}, rotate(){}, scale(){}, setTransform(){}, transform(){},
  beginPath(){}, moveTo(){}, lineTo(){}, arc(){}, rect(){}, fill(){}, stroke(){}, clip(){},
}
function makeCanvas(){
  return { width:400, height:400, clientWidth:400, clientHeight:400, dataset:{}, getContext:() => ctx }
}
const document = {
  createElement(tag){
    if (tag === 'canvas') return makeCanvas()
    return { style:{}, setAttribute(){}, append(){}, textContent:'', className:'', hidden:false,
      addEventListener(){}, remove(){}, focus(){}, blur(){}, children:[], parentElement:null }
  },
}
globalThis.document = document
globalThis.Image = class { constructor(){ this.src = ''; this.decode = () => Promise.resolve() } }

// ---- Engine under test ----
const {engine: createEngine} = await import(engineUrl)
const makeSettings = (calm) => () => ({
  calm, reduced: false,
  look: { mood: 'violet', material: 'jelly', ramp: 'mixed' },
  contrast: false, meaning: null, page: '',
})
const noop = () => {}

test('calm:true draws freeze once the idle window passes (0 frames while idle)', async () => {
  const eng = await createEngine(makeCanvas(), makeSettings(true), noop, {clock: null, hold: null, calmIdleMs: 5})
  advance(10) // past the 5 ms idle window: one wake frame, then still
  assert.equal(eng.stats.draws, 1)
  assert.equal(eng.stats.idleStill, true)
  assert.equal(eng.stats.calm, true)
  const d1 = eng.stats.draws
  advance(10) // still idle: no new frames
  assert.equal(eng.stats.draws, d1)
  assert.equal(eng.stats.idleStill, true)
})

test('calm:true signal() and contact() wake one frame then return to idleStill', async () => {
  const eng = await createEngine(makeCanvas(), makeSettings(true), noop, {clock: null, hold: null, calmIdleMs: 5})
  advance(10)
  const before = eng.stats.draws // 1
  eng.signal('rest')
  advance(1)
  assert.ok(eng.stats.draws > before, 'signal increments draws')
  advance(10) // back past the idle window
  assert.equal(eng.stats.idleStill, true)
  assert.ok(eng.stats.draws > before, 'stays awake after signal')

  const before2 = eng.stats.draws
  eng.contact({type: 'down', x: 0, y: 0})
  advance(1)
  assert.ok(eng.stats.draws > before2, 'contact increments draws')
  eng.contact({type: 'up', x: 0, y: 0}) // release the pointer so the engine can idle again
  advance(10)
  assert.equal(eng.stats.idleStill, true)
})

test('calm:false animation continues normally', async () => {
  const eng = await createEngine(makeCanvas(), makeSettings(false), noop, {clock: null, hold: null, calmIdleMs: 5})
  assert.equal(eng.stats.calm, false)
  let d = eng.stats.draws
  for (let i = 0; i < 5; i++){
    advance(20) // above the ~16 ms frame threshold
    assert.ok(eng.stats.draws > d, 'calm:false keeps drawing frames')
    d = eng.stats.draws
  }
})

test('engine.stats exposes calm and idleStill', async () => {
  const engOn = await createEngine(makeCanvas(), makeSettings(true), noop, {clock: null, hold: null, calmIdleMs: 5})
  advance(10)
  assert.equal(engOn.stats.calm, true)
  assert.equal(engOn.stats.idleStill, true)
  const engOff = await createEngine(makeCanvas(), makeSettings(false), noop, {clock: null, hold: null, calmIdleMs: 5})
  advance(20)
  assert.equal(engOff.stats.calm, false)
})
