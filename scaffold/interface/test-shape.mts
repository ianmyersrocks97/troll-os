import assert from 'node:assert/strict'
import {six,matchShape,wordGlyph} from './shape.mts'
const patterns=['000000','111111','001100','101010','100001','010010']
const table=patterns.map(s=>six(2,3,Array.from(s,Number)))
for(const [id,p] of patterns.entries()){
  assert.deepEqual([...table[id]],Array.from(p,Number))
  assert.equal(matchShape(table[id],table,[5,4,3,2,1,0],99),id)
}
assert.deepEqual([...six(1,1,[0.5])],Array(6).fill(0.5))
assert.deepEqual([...six(3,1,[0,1,0])],Array(6).fill(1/3))
assert.throws(()=>six(1,1,[NaN]))
assert.throws(()=>matchShape(table[0],table,Array(111).fill(0),0))
assert.equal(matchShape(table[0],table,[],99),99)
const all=Array<Float64Array>(110).fill(table[0])
const label={level:'genie',key:'forge'} as const
const read=(i:number)=>String.fromCharCode(wordGlyph(label,i,null,all,0)+17)
assert.equal(Array.from({length:7},(_,i)=>read(i)).join(''),'ForgeFo')
assert.equal(wordGlyph({...label,key:'private'},0,table[1],all,9),9)
assert.equal(wordGlyph(label,0,table[1],all,0),'F'.charCodeAt(0)-17)
assert.equal(matchShape(table[1],all,[10,7,8],0),7)
console.log('PASS six regions | shapes | ties | public read order | fallback')
