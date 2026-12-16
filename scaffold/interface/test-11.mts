import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {rank,book,recipeBook,card} from './recipes.mts'
assert.equal(rank(book)[0].name,'Replace exporter')
assert.equal(rank([...book,{...book[0],name:'Cheaper',cost:1}])[0].name,'Cheaper')
assert.match(recipeBook(),/cost unknown/)
assert.match(card({id:'fixture',scope:'synthetic',version:'1',steps:['audit'],seconds:1}),/cost \/ unknown/)
console.log('PASS 11 | fit before cost | unknown preserved')
