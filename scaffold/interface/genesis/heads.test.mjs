import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {cpSync, mkdtempSync, readFileSync, writeFileSync, rmSync, unlinkSync} from 'node:fs'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {buildHeads, checkProjection, parseGlb, project, headKey, readLock, COLS, ROWS} from './heads.mjs'

const CITY = process.env.CITY_ROOT || 'C:/Repos/hexgenie-city'
const sha = d => createHash('sha256').update(d).digest('hex')
const catalog = () => JSON.parse(readFileSync(join(CITY, 'src/scenes/characters/heads.json'))).heads
const stem = h => h.file.split('/').pop().replace(/\.glb$/, '')

// private copy of just the inputs, so mutations never touch the real City checkout
function sandbox() {
  const dir = mkdtempSync(join(tmpdir(), 'heads-'))
  cpSync(join(CITY, 'src/scenes/characters/heads.json'), join(dir, 'src/scenes/characters/heads.json'))
  cpSync(join(CITY, 'public/assets/characters/heads'), join(dir, 'public/assets/characters/heads'), {recursive: true})
  return dir
}
const mutate = (fn) => { const dir = sandbox(); try { fn(dir) } finally { rmSync(dir, {recursive: true, force: true}) } }

test('48 records with the contract shape, against the real files', () => {
  const heads = buildHeads(CITY)
  assert.equal(heads.length, 48)
  heads.forEach((h, i) => {
    assert.deepEqual(Object.keys(h), ['index', 'width', 'height', 'rows'])
    assert.equal(h.index, i)
    assert.ok(h.width >= 1 && h.width <= COLS && h.height >= 1 && h.height <= ROWS)
    assert.equal(h.rows.length, h.height)
    for (const r of h.rows) { assert.equal(r.length, h.width); assert.match(r, /^[ 1-9]+$/) }
    assert.ok(h.rows.some(r => /\S/.test(r)), 'not empty')
  })
  assert.equal(new Set(heads.map(h => h.rows.join('|'))).size, 48, 'every silhouette distinct')
  assert.equal(Math.max(...heads.map(h => h.width)), COLS)
})

test('JSON-serializable and deterministic', () => {
  const a = JSON.stringify(buildHeads(CITY))
  assert.equal(a, JSON.stringify(buildHeads(CITY)))
  assert.deepEqual(JSON.parse(a), buildHeads(CITY))
  assert.ok(a.length < 25000, 'compact')
})

test('index matches heads.json order, with anonymous keys and no names shipped', () => {
  const lock = readLock(), cat = catalog()
  assert.equal(lock.heads.length, 48)
  cat.forEach((h, i) => { assert.equal(lock.heads[i].index, i); assert.equal(lock.heads[i].key, headKey(stem(h))) })
  const text = readFileSync(new URL('./heads-lock.json', import.meta.url), 'utf8') + readFileSync(new URL('./heads.mjs', import.meta.url), 'utf8')
  for (const h of cat) for (const word of [stem(h), h.id, h.label, h.source]) assert.ok(!text.includes(word), 'leaked: ' + word)
  assert.equal(sha(readFileSync(join(CITY, 'src/scenes/characters/heads.json'))), lock.catalog)
})

test('lock pins the real GLB bytes', () => {
  const lock = readLock()
  catalog().forEach((h, i) => assert.equal(sha(readFileSync(join(CITY, 'public', h.file))), lock.heads[i].glb))
})

test('project: a known quad is a filled rectangle, nearer is denser', () => {
  const quad = z => ({pos: Float64Array.from([0, 0, z[0], 1, 0, z[1], 1, 1, z[1], 0, 1, z[0]]), idx: Uint32Array.from([0, 1, 2, 0, 2, 3])})
  const flat = project(quad([0, 0]))
  assert.equal(flat.width, 30); assert.equal(flat.height, 15)
  assert.ok(flat.rows.every(r => r === flat.rows[0] && !r.includes(' ')))
  const tilt = project(quad([0, 1]))   // right edge nearer than left
  assert.ok(tilt.rows[0][0] < tilt.rows[0].at(-1))
  assert.ok(tilt.rows[0][0] !== ' ')
})

test('mutation: changed GLB byte, missing file, extra file, swapped files all rejected', () => {
  mutate(dir => {
    const f = join(dir, 'public/assets/characters/heads', stem(catalog()[3]) + '.glb'), b = readFileSync(f)
    b[b.length - 20] ^= 1; writeFileSync(f, b)
    assert.throws(() => buildHeads(dir), /Input changed: head 3/)
  })
  mutate(dir => {
    unlinkSync(join(dir, 'public/assets/characters/heads', stem(catalog()[0]) + '.glb'))
    assert.throws(() => buildHeads(dir))
  })
  mutate(dir => {
    writeFileSync(join(dir, 'public/assets/characters/heads/extra.glb'), 'x')
    assert.throws(() => buildHeads(dir), /differ from catalog/)
  })
  mutate(dir => {
    const [a, b] = [0, 1].map(i => join(dir, 'public/assets/characters/heads', stem(catalog()[i]) + '.glb'))
    const x = readFileSync(a); writeFileSync(a, readFileSync(b)); writeFileSync(b, x)
    assert.throws(() => buildHeads(dir), /Input changed/)
  })
})

test('mutation: catalog edited or reordered is rejected', () => {
  mutate(dir => {
    const f = join(dir, 'src/scenes/characters/heads.json'), j = JSON.parse(readFileSync(f))
    j.heads.reverse(); writeFileSync(f, JSON.stringify(j))
    assert.throws(() => buildHeads(dir), /heads\.json/)
  })
  mutate(dir => {
    const f = join(dir, 'src/scenes/characters/heads.json'), j = JSON.parse(readFileSync(f))
    j.heads.pop(); writeFileSync(f, JSON.stringify(j))
    assert.throws(() => buildHeads(dir), /catalog mismatch/)
  })
})

test('mutation: projection responds to geometry; bad GLBs are refused', () => {
  const f = join(CITY, 'public', catalog()[2].file)
  const raw = readFileSync(f), mesh = parseGlb(raw), base = project(mesh).rows.join('|')
  const moved = {pos: Float64Array.from(mesh.pos), idx: mesh.idx}
  for (let k = 0; k < moved.pos.length; k += 3) if (moved.pos[k + 1] > 0.1) moved.pos[k] += 0.1
  assert.notEqual(project(moved).rows.join('|'), base, 'geometry edit changes the glyphs')
  assert.equal(project(parseGlb(raw)).rows.join('|'), base)
  assert.throws(() => parseGlb(Buffer.from('nope')), /GLB/)
  const bad = Buffer.from(raw); bad[0] ^= 0xff
  assert.throws(() => parseGlb(bad), /Not a GLB/)
  assert.throws(() => project({pos: new Float64Array(9), idx: Uint32Array.from([0, 1, 2])}), /Degenerate/)
})

test('mutation: tampered lock is rejected (rows hash, count)', () => {
  const lock = readLock()
  lock.heads[5].rows = '0'.repeat(64)
  assert.throws(() => checkProjection(CITY,lock), /Projection changed: head 5/)
  lock.heads.pop()
  assert.throws(() => checkProjection(CITY,lock), /Bad heads lock/)
})
