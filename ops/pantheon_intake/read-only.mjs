/** Feed inert Markdown chunks to the existing document boundary. Never evaluate it. */
import {intake} from '../../scaffold/interface/intake.mts'
import {readFileSync} from 'node:fs'
const input = readFileSync(0)
if (input.byteLength > 65536) throw new Error('input limit')
const text = new TextDecoder('utf-8', {fatal:true}).decode(input)
const reasons = new Set()
for (let i=0; i<text.length; i+=4000) {
  const result = intake('document', true, () => text.slice(i, i+4096))
  if (result.effects !== false || !result.flagged) throw new Error('untrusted boundary')
  reasons.add(result.reason)
}
process.stdout.write(JSON.stringify([...reasons].sort()))
