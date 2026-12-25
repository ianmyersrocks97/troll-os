import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {GAMES} from './play-games.mjs'

// For each game: the ending that just meets a level, and the nearest one that does not.
const edge={
  match3:l=>[20,17,14,12,10].map(n=>[{target:12,progress:13,swaps:n},{target:12,progress:12,swaps:n+1}])[l-1],
  memory:l=>[18,16,14,13,12].map(n=>[{pairs:6,attempts:n},{pairs:6,attempts:n+1}])[l-1],
  odd:l=>[{answered:12,correct:7+l},{answered:12,correct:6+l}],
  blocks:l=>[30,26,22,19,16].map(n=>[{lines:4,pieces:n},{lines:3,pieces:n+1}])[l-1],
  brick:l=>[{bricksTotal:24,bricksLeft:0,lives:l},{bricksTotal:24,bricksLeft:0,lives:l-1}],
  pong:l=>[{player:5,cpu:5-l},{player:5,cpu:6-l}],
}
test('every level of the six games is met at its edge and missed one step short',()=>{
  assert.deepEqual(Object.keys(GAMES).sort(),Object.keys(edge).sort())
  for(const [id,g] of Object.entries(GAMES))for(let l=1;l<=(g.top??5);l++){
    const [met,missed]=edge[id](l).map(f=>g.score(f,l))
    assert.equal(met.correct,met.tried,id+' '+l)
    assert.ok(missed.correct>=0&&missed.correct<missed.tried*.8,id+' '+l+' missed')
    if(l>1)assert.notEqual(g.goal(l),g.goal(l-1))
  }
})
test('a game that got nowhere is still a run the server takes',()=>{
  for(const [id,f] of Object.entries({match3:{target:12,progress:0,swaps:20},memory:{pairs:0,attempts:18},odd:{answered:12,correct:0},
    blocks:{lines:0,pieces:9},brick:{bricksTotal:24,bricksLeft:24,lives:0},pong:{player:0,cpu:5}})){
    const s=GAMES[id].score(f,1)
    assert.ok(s.tried>=1&&s.correct===0,id)
  }
})
test('the games are in the list the engine keeps',()=>{
  const listed=JSON.parse(readFileSync(new URL('../../play/games.json',import.meta.url))).games
  for(const [id,g] of Object.entries(GAMES))assert.equal(listed.find(x=>x.id===id)?.name,g.name)
})
