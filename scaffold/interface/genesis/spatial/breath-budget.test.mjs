import test from 'node:test'
import assert from 'node:assert/strict'
import {createBreathBudget, stepBreathe, LIFE_MS, SLEEP_MS} from './actor-clock.mjs'

test('on-time ambient frames keep their full visit, even after a short hitch', () => {
  const clock=createBreathBudget()
  for (const time of [0,84,165,250,380,510,595,715,840,930])
    assert.equal(clock.deadline(time,LIFE_MS,1,true),LIFE_MS)
})

test('a slow renderer fades smoothly to the same resting pose, then wakes normally', () => {
  const clock=createBreathBudget()
  let awake=LIFE_MS,level=0.6
  for(const time of [100,220,340]) assert.equal(clock.deadline(time,awake,level,true),LIFE_MS)
  awake=clock.deadline(460,awake,level,true)
  assert.equal(awake,460+SLEEP_MS*level)
  for(let now=460;now<=1660;now+=120){
    const previous=awake
    awake=clock.deadline(now,awake,level,true)
    assert.ok(awake<=previous)
    const next=stepBreathe({now,born:0,awake,level,dtMs:120})
    assert.ok(next<=level && next>=0)
    if(now===460) assert.equal(next,level)
    level=next
  }
  assert.equal(level,0)
  clock.reset()
  assert.equal(clock.deadline(1920,1920+LIFE_MS,0,true),1920+LIFE_MS)
})

test('entrances, gestures, camera moves and new visits break a run of slow breaths', () => {
  const clock=createBreathBudget()
  for (let now=0;now<=1800;now+=150)
    assert.equal(clock.deadline(now,LIFE_MS,1,now%450!==0),LIFE_MS)
  for(const time of [2100,2300,2500]) assert.equal(clock.deadline(time,LIFE_MS,1,true),LIFE_MS)
  clock.reset()
  assert.equal(clock.deadline(2640,LIFE_MS,1,true),LIFE_MS)
  // During a fade a deliberate performance still owns its timing.
  assert.equal(clock.deadline(2800,LIFE_MS,1,false),LIFE_MS)
})

test('command entry lets the idle pose rest before more keys arrive', () => {
  const clock = createBreathBudget()
  const now = 1000
  assert.equal(clock.deadline(now, LIFE_MS, 0, true, true), now)
  assert.equal(clock.deadline(now, LIFE_MS, 0.5, true, true), now + SLEEP_MS / 2)
  assert.equal(clock.deadline(now, now+40, 1, true, true), now+40)
  assert.equal(clock.deadline(now, LIFE_MS, 1, false, true), LIFE_MS)
  assert.equal(clock.deadline(now+1, LIFE_MS, 1, true, false), LIFE_MS)
})
