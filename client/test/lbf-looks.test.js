import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'

import {LBF_MANIFEST, LBF_SHADERS, LBF_TEXTURES} from '../../scaffold/interface/genesis/arena/materials/lbf-shader-pack.mjs'
import {
  GAME_LOOKS,
  NATIVE_LOOKS,
  LBF_LOOKS,
  LOOK_GROUPS,
  LOOK_IDS,
  DEFAULT_LOOK_ID,
  getLook,
  normalizeLookId,
  nextLookId,
  isNativeAsciiLook,
  clampLookAmt,
  clampLookSize,
  defaultLookSize,
  materialCellPx,
  materialGridCount,
  assembleLookFragment,
  passDeclaresAmt,
  readSavedLook,
  saveLook,
} from '../../scaffold/interface/genesis/arena/materials/lbf-looks.mjs'
import {createBlobMenuRegistry} from '../src/world/genie/menus.js'

const matDir = join(import.meta.dirname, '../../scaffold/interface/genesis/arena/materials')

test('registry exposes native Symbols/Engraved/Clean 3D plus all 24 Little Boyfriend APK filters (27 total)', () => {
  assert.equal(DEFAULT_LOOK_ID, 'ascii')
  assert.equal(NATIVE_LOOKS.length, 3)
  assert.equal(LBF_LOOKS.length, 24)
  assert.equal(GAME_LOOKS.length, 27)
  assert.equal(new Set(LOOK_IDS).size, 27)
  for (const m of LBF_MANIFEST.materials) {
    assert.ok(LOOK_IDS.includes(m.id), `missing LB material ${m.id}`)
  }
  assert.equal(isNativeAsciiLook('ascii'), true)
  assert.equal(isNativeAsciiLook('engraved'), true)
  assert.equal(isNativeAsciiLook('original'), false)
  assert.equal(isNativeAsciiLook('clay'), false)
  assert.equal(normalizeLookId('nonexistent'), 'ascii')
  assert.equal(getLook('clay').name, 'Claymation')
  assert.equal(nextLookId('ascii', 1), 'engraved')
  assert.equal(nextLookId('ascii', -1), LOOK_IDS.at(-1))
})

test('every LB pass shader assembles cleanly for both highp and mediump and every texture hash verifies on disk', () => {
  for (const look of LBF_LOOKS) {
    assert.ok(look.passes.length >= 1, look.id)
    for (const p of look.passes) {
      const hi = assembleLookFragment(p, {highp: true})
      const med = assembleLookFragment(p, {highp: false})
      assert.ok(hi.includes('void main()'), `${look.id}/${p.frag} missing main`)
      assert.ok(!med.includes('precision highp float;'), `${look.id}/${p.frag} leaked highp`)
      if (p.surf) {
        assert.ok(hi.includes('#define LBF_SURFACE 0'), `${look.id}/${p.frag} missing LBF_SURFACE 0`)
        assert.ok(hi.includes('vec3 shadeScreen()'), `${look.id}/${p.frag} missing surface_main`)
      }
    }
    for (const tex of look.textures) {
      const meta = LBF_TEXTURES[tex]
      assert.ok(meta, `missing LBF_TEXTURES entry for ${tex}`)
      const bytes = readFileSync(join(matDir, tex))
      assert.equal(bytes.length, meta.bytes, tex)
      assert.equal(createHash('sha256').update(bytes).digest('hex'), meta.sha256, tex)
    }
  }
  assert.equal(passDeclaresAmt(LBF_SHADERS['clay.glsl']), true)
  assert.equal(passDeclaresAmt(LBF_SHADERS['anime_cel.glsl']), false)
})

test('strength, material size, cell grid math, and localStorage persistence round-trip safely', () => {
  assert.equal(clampLookAmt(-1), 0)
  assert.equal(clampLookAmt(5), 2)
  assert.equal(clampLookAmt(NaN), 1)
  assert.equal(clampLookSize(0.01), 0.25)
  assert.equal(clampLookSize(99), 4)
  assert.equal(clampLookSize(NaN), 1)
  assert.equal(defaultLookSize('cardboard'), 0.5)
  assert.equal(defaultLookSize('corduroy'), 0.5)
  assert.equal(defaultLookSize('anime_cel'), 1)
  assert.equal(defaultLookSize('ascii'), 1)

  assert.equal(materialCellPx(8, 1080, 1), 8)
  assert.equal(materialCellPx(12, 1080, 1), 12)
  assert.equal(materialCellPx(8, 720, 2), 11)
  assert.equal(materialCellPx(8, 240, 0.25), 4)
  assert.equal(materialGridCount(1280, 8), 160)
  assert.equal(materialGridCount(1281, 8), 161)

  const mem = new Map()
  const store = {getItem: k => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v)}
  assert.deepEqual(readSavedLook(store), {id: 'ascii', amt: 1, size: 1})
  saveLook(store, {id: 'watercolor', amt: 1.35, size: 1.5})
  assert.deepEqual(readSavedLook(store), {id: 'watercolor', amt: 1.35, size: 1.5})
  mem.set('hexgenie-worldtree-look', '{broken json')
  assert.deepEqual(readSavedLook(store), {id: 'ascii', amt: 1, size: 1})
})

test('Trollie Arcane menu exposes all 27 looks with unique ids and invokes act.look / act.print', () => {
  const calls = []
  const act = new Proxy({}, {get: (_, k) => (...a) => calls.push([k, ...a].join(' '))})
  const state = {
    level: 'base', realmName: 'Zeus', home: false,
    theme: 'arcane', themes: [{id: 'arcane', label: 'Arcane'}, {id: 'steampunk', label: 'Steampunk'}],
    biomes: [{id: 'classic', name: 'Classic'}], biome: 'classic', night: false, stars: 0, mobs: 0, wanted: '☆☆☆☆☆',
    building: false, ascii: false, lookId: 'clay', looks: GAME_LOOKS, lookGroups: LOOK_GROUPS, chat: 'lots',
  }
  const reg = createBlobMenuRegistry({act, get: () => state, open: () => {}})
  // The same looks from the Genie's ring, one level down by kind, never more than a ring holds.
  const ring = reg.page('genie').groups[0].items.find(i => i.id === 'arcane').items(), deep = ring.flatMap(i => i.items ? i.items() : [i])
  assert.ok(ring.length <= 16 && ring.every(i => !i.items || i.items().length <= 16)); for (const l of GAME_LOOKS) if (!['ascii', 'engraved'].includes(l.id)) assert.ok(deep.some(i => i.id === 'look-' + l.id), l.id)
  assert.ok(ring.some(i => i.id === 'looks'), 'and the page with strength and size')
  const arcane = reg.page('arcane')
  const items = arcane.groups.flatMap(g => g.items)
  assert.equal(new Set(items.map(i => i.id)).size, items.length)
  // 2 themes + 2 native print modes + Clean 3D + 24 LB filters = 29 items
  assert.equal(items.length, 29)
  const clayItem = items.find(i => i.id === 'look-clay')
  assert.ok(clayItem && clayItem.on === true)
  clayItem.run()
  assert.ok(calls.includes('look clay'))
  for (const l of GAME_LOOKS) {
    if (l.id === 'ascii' || l.id === 'engraved') continue
    assert.ok(items.some(i => i.id === 'look-' + l.id), `missing menu item for ${l.id}`)
  }
})
