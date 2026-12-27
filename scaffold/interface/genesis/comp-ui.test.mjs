import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'

import {createCoordinatorClient} from './coordinator-client.mjs'

const here = import.meta.dirname

function extractPlaceSet(src, name) {
  const m = src.match(new RegExp(`export const ${name}=new Set\\(\\[([^\\]]+)\\]\\)`))
  assert.ok(m, `could not find ${name} in places.mjs`)
  return new Set([...m[1].matchAll(/'([^']+)'/g)].map(x => x[1]))
}

test('Developer Mode hides inspector panels by default while keeping safety & core places visible', () => {
  const placesSrc = readFileSync(join(here, 'places.mjs'), 'utf8')
  const ALWAYS_VISIBLE_PLACES = extractPlaceSet(placesSrc, 'ALWAYS_VISIBLE_PLACES')
  const DEV_ONLY_PLACES = extractPlaceSet(placesSrc, 'DEV_ONLY_PLACES')

  for (const key of ['sensors', 'controls', 'control', 'profiles', 'files', 'work', 'voice', 'planning']) {
    assert.equal(ALWAYS_VISIBLE_PLACES.has(key), true, `${key} must always stay visible`)
    assert.equal(DEV_ONLY_PLACES.has(key), false, `${key} must not be hidden behind Developer Mode`)
  }
  for (const key of ['inspect', 'holding', 'models', 'projection', 'coverage', 'reforge', 'mesh', 'foundry', 'publish']) {
    assert.equal(DEV_ONLY_PLACES.has(key), true, `${key} should be gated behind Developer Mode`)
  }
  assert.match(placesSrc, /Developer Mode \(show inspector panels\)/)
  assert.match(placesSrc, /\.\.\.\(state\.devMode\?\[h\('Developer & Inspector'\),row\(\.\.\.devLinks\)\]:\[\]\)/)
  assert.match(placesSrc, /Resource profile/)
  assert.doesNotMatch(placesSrc, /\b(streak|countdown|badge-count)\b/i)
})

test('coordinator-client exposes /api/comp/* methods and stays dormant offline', async () => {
  const client = createCoordinatorClient({doc: null, loc: {protocol: 'file:', hostname: ''}})
  assert.equal(client.isLive(), false)
  for (const fn of ['planIntent', 'confirmIntent', 'compProfileStatus', 'switchCompProfile', 'listCompApps', 'compModelPacks', 'byokPreview']) {
    assert.equal(typeof client[fn], 'function', `missing ${fn}`)
  }
  await assert.rejects(() => client.planIntent('hello'), /Offline mode/)
})

test('main.mjs keeps closed-grammar STOP before the intent runner; approval needs a trusted key or pointer (A9)', () => {
  const mainSrc = readFileSync(join(here, 'main.mjs'), 'utf8'), runner = readFileSync(join(here, 'intent-runner.mjs'), 'utf8')
  const stopIdx = mainSrc.indexOf("if(key==='stop'||key==='cancel'||key==='pause')")
  const planIdx = mainSrc.indexOf('genieRunner.runIntent(typed)')
  assert.ok(stopIdx > 0 && planIdx > stopIdx, 'closed STOP command must execute before the runner plans')
  assert.match(runner, /if\(confirm\.disabled\|\|token!==epoch\|\|!e\.isTrusted\)return/)
  assert.match(runner, /confirmIntent\(proposal\.t2_proposal\.id,e\.detail===0\?'keyboard':'pointer',proposal\.plan_sha256\)/)
  assert.doesNotMatch(mainSrc + runner, /confirmIntent\([^)]*'voice'/)
  assert.match(mainSrc, /hg-focus-intent/)
})
