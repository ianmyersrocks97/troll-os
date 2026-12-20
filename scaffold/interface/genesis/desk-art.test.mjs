// Focus 21 W1A: the normal desk build carries none of the optional Home Room art, by bytes.
// Pantheon.local.html, when built, is the positive control that the detector finds embedded art.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {existsSync, readFileSync, readdirSync} from 'node:fs'
import {join} from 'node:path'

const here = import.meta.dirname
const SP = join(here, 'spatial')
const ART = /\.(jpe?g|png|webp|gif|glb|gltf)$/i
const art = ['', 'boards', 'relief-sprites'].flatMap(dir =>
  readdirSync(join(SP, dir)).filter(n => ART.test(n)).map(n => join(SP, dir, n)))

// Embedded art appears either as base64 of the whole file or as raw bytes; probe several 3-byte-aligned windows.
function found(html, bytes) {
  const b64 = bytes.toString('base64')
  for (const at of [0, Math.floor(bytes.length / 6) * 3, Math.max(0, Math.floor((bytes.length - 96) / 3) * 3)]) {
    if (html.includes(b64.slice(at / 3 * 4, at / 3 * 4 + 128))) return true
    if (bytes.length > 64 && html.includes(bytes.subarray(at, at + 64).toString('latin1'))) return true
  }
  return false
}

test('Home Room art set is the expected 21 files', () => {
  assert.equal(art.length, 21)
})

test('normal desk HexGenieOS.html embeds none of the Home Room art', () => {
  const html = readFileSync(join(here, 'HexGenieOS.html')).toString('latin1')
  const leaked = art.filter(f => found(html, readFileSync(f)))
  assert.deepEqual(leaked, [])
  assert.ok(!html.includes('id="poseidon-full"') && !html.includes('id="relief-'))
})

test('detector finds every file in the local Home Room build (positive control)', {skip: !existsSync(join(here, 'Pantheon.local.html')) && 'Pantheon.local.html not built'}, () => {
  const html = readFileSync(join(here, 'Pantheon.local.html')).toString('latin1')
  assert.deepEqual(art.filter(f => !found(html, readFileSync(f))).map(f => f.slice(SP.length + 1)), [])
})
