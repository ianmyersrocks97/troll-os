import assert from 'node:assert/strict'
import {LetterPool, type Layout} from './letters.mts'

const unavailable: Layout = {
  key:'map', level:'genie',
  get positions(): never { throw Error('Disabled Letters sampled layout') }
}
for (const options of [undefined, null, {}, {lettersV1:false}, {lettersV1:'true' as unknown as boolean}]) {
  const pool = new LetterPool(32, options)
  assert(pool.start(1, unavailable, unavailable, true))
  assert.equal(pool.result, 'Map')
  assert.equal(pool.copies.length, 0)
}
const pool = new LetterPool(32, {lettersV1:true})
for (const [index,motion] of [false, 'true', 1, null, undefined].entries()) {
  assert(pool.start(index+1, unavailable, unavailable, motion as boolean))
  assert.equal(pool.result, 'Map')
  assert.equal(pool.copies.length, 0)
}
console.log('PASS Letters v1 defaults off, strict opt-in, reduced motion')
