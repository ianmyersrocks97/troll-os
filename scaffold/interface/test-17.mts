import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {inspect,campaign} from './campaign.mts'
const run=replay(new URL('forge.json',import.meta.url),1797411607000)
assert.match(campaign(run.final),/Alpha #2/)
assert.match(campaign(run.final),/Failed attempts \/ 1/)
assert.match(inspect(run.final.tasks[0],true),/ILLUSTRATIVE/)
assert.match(inspect(run.final.tasks[0],false),/no object bytes/)
console.log('PASS 17 | attempts | milestones | illustrative fallback')
