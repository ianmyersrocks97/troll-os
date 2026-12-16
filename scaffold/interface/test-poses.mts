import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {golden} from './verify.mts'
import {snapshots} from './goldens.mts'
golden('desk.txt',snapshots)
assert.match(snapshots,/^[ -~\n]+$/)
assert.throws(()=>golden('desk.txt',snapshots.replace('"flags":2','"flags":4')),{code:'ERR_ASSERTION'})
console.log('PASS roster | captions | views | style mutation')
