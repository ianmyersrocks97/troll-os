// Every 3D model we have, as bodies for Trollie: writes repertoire-3d.json beside this file. Run it after a .glb came, went or changed.
//   node scaffold/interface/genesis/genie/bake-repertoire-3d.mjs
// The same models give the same file, byte for byte.
import {existsSync, readFileSync, readdirSync, writeFileSync} from 'node:fs'
import {basename, dirname, join, resolve} from 'node:path'
import {fileURLToPath} from 'node:url'
import {CATEGORIES, POINT_COUNT, nameOf, parseGlbTriangles, sampleTrianglesToModel3D, storedEntry} from './model3d-sampler.mjs'

const here = dirname(fileURLToPath(import.meta.url)), root = resolve(here, '../../../..')
export const OUT = join(here, 'repertoire-3d.json')
/** Outside this repository: the relics the gods carry. Another place: HEXGENIE_PANTHEON_GLB. */
export const RELICS = process.env.HEXGENIE_PANTHEON_GLB ?? 'D:/Repos/hexgenie-pantheon-sources/output/pantheon_glb'

const all = f => f.replace(/\.glb$/, '')
/** dir on disk, label in `source`, and what a file there is. light: the ending of the small twin, which goes before the big one. */
const SOURCES = [
  {dir: join(root, 'scaffold/interface/genesis/spatial'), label: 'spatial', light: '-lean', category: () => 'god'},
  {dir: join(root, 'client/src/world/sandbox/walkers'), label: 'sandbox/walkers', light: '-lean', category: () => 'walker', twin: 'skip'},
  {dir: join(root, 'scaffold/interface/genesis/arena/monsters'), label: 'arena/monsters', category: () => 'monster'},
  {dir: join(root, 'scaffold/interface/genesis/arena/bodies'), label: 'arena/bodies', category: id => /^(coach|foe)-/.exec(id)?.[1] ?? 'prop'},
  {dir: join(root, 'hexgenie-sandbox/assets/animations'), label: 'sandbox/animations', category: () => 'prop'},
  {dir: RELICS, label: 'pantheon_glb', light: '_light', category: () => 'item', only: /^item_/, outside: true},
]

/** Bakes all of it. before: the repertoire of last time. Returns {repertoire, skipped: [[file, why]], failed: [[file, why]], notes}. */
export function bakeRepertoire({before = null, sources = SOURCES} = {}) {
  const models = new Map(), skipped = [], failed = [], notes = []
  for (const s of sources) {
    if (!existsSync(s.dir)) {
      // The relics lie on one machine only. Elsewhere the ones baked there stay, so a new bake does not lose them.
      const kept = s.outside ? (before?.models ?? []).filter(m => m.source.startsWith(s.label + '/')) : []
      for (const m of kept) models.set(m.id, m)
      if (s.outside) notes.push(`${s.dir} is not here: kept ${kept.length} models of the last bake`); else failed.push([s.dir, 'folder is missing'])
      continue
    }
    const files = readdirSync(s.dir).filter(f => f.endsWith('.glb') && (!s.only || s.only.test(f))).sort(), there = new Set(files)
    for (const f of files) {
      const file = `${s.label}/${f}`, stem = all(f), plain = s.light && stem.endsWith(s.light) ? stem.slice(0, -s.light.length) : stem
      if (s.light && plain === stem && there.has(stem + s.light + '.glb')) { skipped.push([file, `same model as ${stem}${s.light}.glb`]); continue }
      let id = plain
      if (models.has(id)) { if (s.twin === 'skip') { skipped.push([file, `${id} is already there`]); continue } id = `${s.category(plain)}-${plain}` }
      try {
        const mesh = parseGlbTriangles(readFileSync(join(s.dir, f)))
        if (!mesh.triangleCount) { skipped.push([file, 'no triangles, only animation']); continue }
        const m = sampleTrianglesToModel3D({...mesh, id, name: nameOf(id), category: s.category(plain), source: file})
        if (Math.min(...m.aspect) < .004) { skipped.push([file, 'flat: a picture or a shadow, not a body']); continue }
        models.set(id, storedEntry(m))
      } catch (e) { failed.push([file, e.message]) }
    }
  }
  const list = [...models.values()], same = before && before.pointCount === POINT_COUNT && JSON.stringify(before.models) === JSON.stringify(list)
  return {repertoire: {version: 1, pointCount: POINT_COUNT, generatedAt: same ? before.generatedAt : new Date().toISOString(), models: list}, skipped, failed, notes}
}
/** One model a line, so a change shows which. */
export const writeRepertoire = ({models, ...head}) => JSON.stringify(head).slice(0, -1) + ',"models":[\n' + models.map(m => JSON.stringify(m)).join(',\n') + '\n]}\n'

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const before = existsSync(OUT) ? JSON.parse(readFileSync(OUT, 'utf8')) : null, {repertoire, skipped, failed, notes} = bakeRepertoire({before}), text = writeRepertoire(repertoire)
  writeFileSync(OUT, text)
  const tally = key => repertoire.models.reduce((t, m) => (t[m[key]] = (t[m[key]] ?? 0) + 1, t), {}), kinds = tally('category')
  console.log(`${repertoire.models.length} models, ${(text.length / 1024).toFixed(0)} KB: ${basename(OUT)}`)
  console.log('  ' + CATEGORIES.map(c => `${c} ${kinds[c] ?? 0}`).join(', '))
  console.log('  ' + Object.entries(tally('locomotion')).map(([k, n]) => `${k} ${n}`).join(', '))
  for (const n of notes) console.log('note: ' + n)
  for (const [f, why] of skipped) console.log(`skipped ${f}: ${why}`)
  for (const [f, why] of failed) console.error(`FAILED ${f}: ${why}`)
  if (failed.length) process.exitCode = 1
}
