// The real page against a real coordinator: a finished Lantern Crossing is kept, and a ruled-out kind of game leaves the list.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {liveGenesis} from './live-genesis-helper.mjs'

const wins='rrrjrrrrrjrrrrrjrrrrrrrrr',falls='rrrrrr'
test('Lantern Crossing feeds the person\'s own progress, and they choose what to leave out',async t=>{
  const {page:p,navigate,faults,requests}=await liveGenesis(t)
  const runs=()=>requests.filter(([m,path])=>m==='POST'&&path==='/api/play/run').length
  const action=name=>p.getByRole('button',{name,exact:true}).click()
  const go=async moves=>{
    await p.locator('#crossing').focus()
    for(const c of moves)await p.keyboard.press(c==='r'?'ArrowRight':'ArrowUp')
  }
  const kept=text=>p.locator('#crossingKept').filter({hasText:text}).waitFor()
  await navigate('work')
  await action('Game level')
  await go(wins)
  await kept('Saved to your progress: 3 XP.')
  await action('Undo move')
  await action('Right')
  assert.match(await p.textContent('#preview'),/Crossing complete!/)
  await p.waitForTimeout(300)
  assert.equal(runs(),1,'winning again after undo is the same attempt')
  for(let i=0;i<4;i++){
    await action('Restart')
    await go(wins)
    await kept(i<3?'3 XP.':'Level 2 of planning is open.')
  }
  await action('Restart')
  await go(falls)
  assert.match(await p.textContent('#preview'),/Back at the start/)
  assert.equal(runs(),5)
  await go(wins)  // one fall makes it a weak run: the XP counts, nothing is lost
  await kept('3 XP.')

  await navigate('profiles')
  const box=p.locator('#playProgress')
  await box.getByText('XP so far: 18').waitFor()
  assert.match(await box.textContent(),/Planning: level 2 · 18 XP · 6 runs/)
  assert.match(await box.textContent(),/Your best at Lantern Crossing, level 1/)
  assert.match(await box.textContent(),/fit you: .*Hero City/)
  await box.getByLabel('Hand-eye coordination').check()
  await action('Save my choice')
  await p.waitForFunction(()=>!/fit you: .*Hero City/.test(document.querySelector('#playProgress').textContent))
  assert.match(await box.textContent(),/fit you: .*Lantern Crossing/)
  assert.equal(await box.getByLabel('Hand-eye coordination').isChecked(),true)
  await action('Enter guest sandbox')
  await box.getByText('Hidden while a guest is here.').waitFor()
  assert.doesNotMatch(await box.textContent(),/XP/)
  await action('Exit guest sandbox')
  await box.getByText('XP so far: 18').waitFor()
  assert.deepEqual(faults,[])
})
