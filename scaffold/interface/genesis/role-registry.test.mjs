// Charter: 1A, 4B, M3, D-PANTHEON-ROSTER.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {LAUNCH_ROLES, FORGE_WORKSPACES, PRESENTERS, createRoleRegistry} from './role-registry.mjs'

test('Launch roster exposes 6 Forge roles, 3 presenters, and 6 workspaces', () => {
  assert.deepEqual(PRESENTERS, ['butler', 'genie', 'pantheon'])
  assert.deepEqual(FORGE_WORKSPACES, ['map', 'forge', 'skills', 'resources', 'workorders', 'controls'])
  const reg = createRoleRegistry()
  const list = reg.list()
  assert.equal(list.length, 6)
  assert.deepEqual(list.map(r => r.id), ['craft', 'image', 'model3d', 'plan', 'device', 'sound'])
  assert.equal(LAUNCH_ROLES.length, 6)
  assert.throws(() => list.push({id: 'bad'}))
})

test('Declarative 7th+ role registers cleanly without code changes', () => {
  const reg = createRoleRegistry()
  const added = reg.register({
    id: 'audio-lab',
    display_name: 'Orpheus',
    title: 'Stem Mastering',
    skill_tree_id: 'tree.audio_lab',
    theme_skin: 'pond',
    default_pose: 'listening',
    allowed_scopes: ['audio.master', 'audio.export'],
  })
  assert.equal(added.id, 'audio-lab')
  assert.equal(added.builtin, false)
  assert.equal(reg.list().length, 7)
  assert.equal(reg.has('audio-lab'), true)
  assert.equal(reg.get('audio-lab').display_name, 'Orpheus')
})

test('M3 rejects prototype pollution ids and forbidden membrane scopes', () => {
  const reg = createRoleRegistry()
  for (const badId of ['__proto__', 'constructor', 'prototype', '../evil', 'A']) {
    assert.throws(() => reg.register({
      id: badId,
      display_name: 'Evil',
      title: 'Bad',
      skill_tree_id: 'tree.bad',
      allowed_scopes: ['photo.edit'],
    }))
  }
  assert.equal(reg.has('toString'), false)
  assert.equal(reg.get('toString'), null)
  for (const badScope of ['alter_membrane', 'bypass_egress', 'disable_stop', 'membrane.alter', 'membrane.custom', 'egress.bypass']) {
    assert.throws(() => reg.register({
      id: 'bad-role',
      display_name: 'Bad Scope',
      title: 'Bad Scope',
      skill_tree_id: 'tree.bad',
      allowed_scopes: [badScope],
    }))
  }
  assert.throws(() => reg.register({
    id: 'craft',
    display_name: 'Hephaestus',
    title: 'Tampered',
    skill_tree_id: 'tree.craft',
    allowed_scopes: ['forge.tile', 'admin.root'],
  }), /M3/)
  assert.throws(() => createRoleRegistry([{
    id: 'craft',
    display_name: 'Hephaestus',
    title: 'Tampered via ctor',
    skill_tree_id: 'tree.craft',
    allowed_scopes: ['forge.tile', 'admin.root'],
  }]), /M3/)
})
