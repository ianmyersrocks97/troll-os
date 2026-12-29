// Generate the Unity lookup from the same bitmap and routines as the web press.
import {createHash} from 'node:crypto'
import {writeFileSync} from 'node:fs'
import {encodeCatalog, materials} from '../../../../scaffold/interface/genesis/arena/ascii/semantic.mjs'
import {tonedPatterns} from '../../../../scaffold/interface/genesis/arena/ascii/profiles.mjs'
import {buildTypeCases} from '../../../../scaffold/interface/genesis/arena/ascii/type-cases.mjs'
import catalog from '../../../../scaffold/interface/genesis/arena/ascii/semantic-catalog.json' with {type:'json'}

const cases = buildTypeCases(encodeCatalog().atlas)
const patterns = tonedPatterns()
const tones = new Uint8Array(materials.length * 12)
for (let row = 0; row < materials.length; row++) {
  for (let index = 0; index < 12; index++) {
    tones[row * 12 + index] = patterns[(row * 32 + 1 + index) * 4 + 3]
  }
}
const source = createHash('sha256').update([catalog.atlas, ...materials.map(row => row.glyphs)].join('\n')).digest('hex')
writeFileSync(new URL('./SymbolsTypeCases.json', import.meta.url), JSON.stringify({
  source, cases: Buffer.from(cases).toString('base64'), tones: Buffer.from(tones).toString('base64')
}, null, 2) + '\n')
