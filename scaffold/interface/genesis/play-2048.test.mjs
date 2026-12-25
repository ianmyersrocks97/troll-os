import {test} from 'node:test'
import assert from 'node:assert/strict'
import {goal,best,result} from './play-2048.mjs'
import {VALUE,newGame,move} from './board-2048.mjs'

const holding=tier=>[[tier,1,0,0],[0,0,0,0],[0,0,0,0],[0,0,0,0]]
test('each level asks for a further tile, and only reaching it is a good run',()=>{
  assert.deepEqual([1,2,3,4,5].map(l=>VALUE[goal(l)]),[128,256,512,1024,2048])
  for(const level of [1,2,3,4,5]){
    const reached=result(holding(goal(level)),level)
    assert.equal(reached.correct,reached.tried)
    for(let tier=2;tier<goal(level);tier++){
      const short=result(holding(tier),level)
      assert.ok(short.correct>=1&&short.correct<short.tried*.8,'level '+level+', best '+VALUE[tier])
    }
  }
})
test('the copied rules slide, merge once and add a tile',()=>{
  const {game,changed}=move({board:[[2,2,3,0],[0,0,0,0],[0,0,0,0],[0,0,0,0]],score:0,moves:0,over:false},'left',()=>0)
  assert.equal(changed,true)
  assert.deepEqual(game.board[0].slice(0,2),[3,3])
  assert.equal(game.score,4)
  assert.equal(best(newGame(()=>0).board),2)
})
