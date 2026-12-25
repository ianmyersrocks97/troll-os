import {test} from 'node:test'
import assert from 'node:assert/strict'
import {newSort,UNSURE} from './play-sort.mjs'
import {zip,crc32} from './photo-ops.mjs'

const picture=(name,type='jpeg')=>({file:{name},type})
test('every picture ends up in one folder, and every step can be taken back',()=>{
  const g=newSort()
  g.pictures.push(picture('a.jpg'),picture('b.PNG','png'),picture('../../c.jpeg'))
  assert.equal(g.place(0),false,'no pile yet')
  assert.equal(g.addPile('Keep'),'');assert.equal(g.addPile('Let go'),'')
  assert.ok(g.place(1)&&g.place(-1)&&g.place(0)&&g.done)
  assert.equal(g.place(0),false)
  assert.deepEqual(g.folders().map(f=>f.name),['Let go/a.jpg',UNSURE+'/b.png','Keep/c.jpg'])
  assert.ok(g.undo()&&!g.done)
  g.rest()
  assert.deepEqual([g.put,g.sorted],[[1,-1,-1],1])
  while(g.undo());
  assert.equal(g.at,0)
})
test('pile names stay safe, and a pile with pictures stays',()=>{
  const g=newSort()
  assert.equal(g.addPile(' Mr. Smith '),'')
  assert.equal(g.addPile('a/b\\c:..'),'')
  assert.deepEqual(g.piles,['Mr. Smith','abc'])
  for(const bad of ['','  ','ABC','not SURE','...','???','CON','con.1'])assert.notEqual(g.addPile(bad),'')
  g.pictures.push(picture('a.jpg'));g.place(1)
  assert.equal(g.dropPile(1),false)
  assert.equal(g.dropPile(0),true)
  assert.deepEqual([g.piles,g.put],[['abc'],[0]])
  for(let i=0;i<8;i++)assert.equal(g.addPile('p'+i),'')
  assert.match(g.addPile('ten'),/Nine/)
})
test('a file left on disk packs the same as its bytes',async()=>{
  const bytes=new Uint8Array([1,2,3,4,5]),when=new Date(2026,0,1)
  const flat=async parts=>Buffer.from(await new Blob(parts).arrayBuffer())
  assert.deepEqual(await flat(zip([{name:'K/a.jpg',data:new Blob([bytes]),size:5,crc:crc32(bytes)},{name:'b.jpg',bytes}],when)),
    await flat(zip([{name:'K/a.jpg',bytes},{name:'b.jpg',bytes}],when)))
})
