import test from 'node:test'
import assert from 'node:assert/strict'
import {createSectorLayoutStore} from '../src/world/sandbox/sector-layout.js'
import {
  INTRO_BASICS,
  acknowledgeIntroAction,
  validateFocusManifest,
  compileFocusManifest,
  createFocusRefocusManager,
} from '../src/world/sandbox/focus-engine.js'

test('intro basics ship 6 starter entries and acknowledge within 100ms', () => {
  assert.equal(INTRO_BASICS.length, 6)
  const ack = acknowledgeIntroAction('open_calendar')
  assert.equal(ack.acknowledged, true)
  assert.equal(ack.withinBudget, true)
  assert.ok(ack.ackMs < 100)
})

test('compileFocusManifest matches Build Guide goals and validateFocusManifest rejects unsafe inputs', () => {
  const m = compileFocusManifest('Family budgeting, vacation photo cleanup, and light recipes')
  assert.equal(m.manifest_version, '1.0')
  assert.ok(m.sectors_promoted.includes('finance_hub'))
  assert.ok(m.sectors_promoted.includes('media_studio'))
  assert.ok(m.sectors_promoted.includes('kitchen_board'))
  assert.ok(m.packages_to_pull.some(p => p.id === 'org.gnucash.GnuCash'))
  assert.ok(m.packages_to_pull.some(p => p.id === 'org.darktable.Darktable'))
  assert.ok(m.trolley_pinned_skills.includes('voice_timer_and_recipe_readout'))

  const badCases = [
    null,
    {...m, manifest_version: '2.0'},
    {...m, profile_id: 'bad profile; rm -rf'},
    {...m, focus_scope: 'global'},
    {...m, user_intent: 'bad\x00intent'},
    {...m, user_intent: '\ufeffleading bom'},
    {...m, user_intent: '😀'.repeat(281)},
    {...m, sectors_promoted: []},
    {...m, sectors_hibernated: [m.sectors_promoted[0]]},
    {...m, packages_to_pull: [{id: 'bad;id$(whoami)', source: 'flatpak', assigned_sector: 'finance_hub', archetype_prop: 'ledger_desk'}]},
    {...m, packages_to_pull: [{id: 'com.evil.Miner', source: 'oci', assigned_sector: 'finance_hub', archetype_prop: 'ledger_desk'}]},
    {...m, packages_to_pull: [{id: 'org.gnucash.GnuCash', source: 'oci', assigned_sector: 'finance_hub', archetype_prop: 'ledger_desk'}]},
    {...m, packages_to_pull: [{id: 'org.gnucash.GnuCash', source: 'curl_sh', assigned_sector: 'finance_hub', archetype_prop: 'ledger_desk'}]},
    {...m, trolley_pinned_skills: ['bad-skill!']},
  ]
  for (const bad of badCases) {
    assert.throws(() => validateFocusManifest(bad))
  }

  // 280 emoji code points must pass (parity with Python len()), and hibernated list is sorted.
  const emojiOk = validateFocusManifest({...m, user_intent: '😀'.repeat(280)})
  assert.equal([...emojiOk.user_intent].length, 280)
  assert.deepEqual(m.sectors_hibernated, [...m.sectors_hibernated].sort())
})

test('refocus manager enforces Charter A9 on Tier 2 and persists 1-click Undo across reload', () => {
  const mem = new Map()
  const storage = {getItem: k => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, String(v))}
  const layout = createSectorLayoutStore({storage})
  const mgr = createFocusRefocusManager({layoutStore: layout, storage})
  const preview = mgr.previewFocus('family budgeting and vacation photos')
  assert.equal(preview.tier2_gate.requires_approval, true)
  assert.equal(preview.tier2_gate.can_approve_by_voice, false)
  assert.equal(preview.tier2_gate.can_approve_by_gesture, false)
  assert.equal(preview.tier2_gate.auto_download, false)
  assert.equal(preview.tier2_gate.rollback_boundary, 'atomic_sector_snapshot')
  // Preview never mutates state.
  assert.equal(mgr.getState().activeManifest, null)
  assert.equal(layout.getState().sector_id, 'living_hub')

  const applied = mgr.applySectorFocusTier1(preview.manifest)
  assert.equal(applied.applied, true)
  assert.equal(applied.canUndo, true)
  assert.equal(layout.getState().sector_id, preview.manifest.sectors_promoted[0])
  assert.ok(mgr.getState().pendingTier2Packages.length >= 2)

  // Reloading manager preserves undo stack and restores previous focus cleanly.
  const reloaded = createFocusRefocusManager({layoutStore: layout, storage})
  assert.equal(reloaded.getState().canUndo, true)
  assert.equal(reloaded.undoRefocus(), true)
  assert.equal(reloaded.getState().activeManifest, null)
  assert.equal(layout.getState().sector_id, 'living_hub')
  assert.equal(reloaded.undoRefocus(), false)
})
