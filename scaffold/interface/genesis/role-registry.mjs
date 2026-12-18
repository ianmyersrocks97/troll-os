// Charter: 1A, 4B, M3, D-PANTHEON-ROSTER (HANDSFREE_LEVEL = H0).
// Extensible declarative Pantheon 6-role registry & 6 Forge workspaces.
// Adding a 7th+ role requires no hardcoded UI character branches; roles cannot grant membrane privilege.

export const PRESENTERS = Object.freeze(['butler', 'genie', 'pantheon'])
export const FORGE_WORKSPACES = Object.freeze(['map', 'forge', 'skills', 'resources', 'workorders', 'controls'])

const FORBIDDEN_IDS = new Set(['__proto__', 'constructor', 'prototype', 'all', 'system'])
const FORBIDDEN_SCOPES = new Set(['alter_membrane', 'bypass_egress', 'disable_stop', 'membrane.alter', 'egress.bypass', 'stop.disable'])
const FORBIDDEN_SCOPE_PREFIXES = ['membrane.', 'egress.']
const ID_RE = /^[a-z][a-z0-9_-]{1,31}$/
const TREE_RE = /^[a-z][a-z0-9._-]{1,47}$/
const SKIN_RE = /^[a-z0-9_-]{1,32}$/

const freezeRole = r => Object.freeze({
  id: r.id,
  display_name: r.display_name,
  title: r.title,
  skill_tree_id: r.skill_tree_id,
  theme_skin: r.theme_skin,
  default_pose: r.default_pose,
  allowed_scopes: Object.freeze([...r.allowed_scopes]),
  builtin: !!r.builtin,
})

export const LAUNCH_ROLES = Object.freeze([
  freezeRole({
    id: 'craft',
    display_name: 'Hephaestus',
    title: 'Builder & Forge',
    skill_tree_id: 'tree.craft',
    theme_skin: 'forge',
    default_pose: 'resting',
    allowed_scopes: ['forge.tile', 'adapter.build', 'ui.theme'],
    builtin: true,
  }),
  freezeRole({
    id: 'image',
    display_name: 'Poseidon',
    title: 'Photo & Color',
    skill_tree_id: 'tree.image',
    theme_skin: 'pond',
    default_pose: 'resting',
    allowed_scopes: ['photo.edit', 'photo.batch', 'photo.export'],
    builtin: true,
  }),
  freezeRole({
    id: 'model3d',
    display_name: 'Daedalus',
    title: '3D & Simulation',
    skill_tree_id: 'tree.model3d',
    theme_skin: 'crystal',
    default_pose: 'resting',
    allowed_scopes: ['mesh.inspect', 'scene.render'],
    builtin: true,
  }),
  freezeRole({
    id: 'plan',
    display_name: 'Athena',
    title: 'Planning & Verification',
    skill_tree_id: 'tree.plan',
    theme_skin: 'paper',
    default_pose: 'resting',
    allowed_scopes: ['task.plan', 'verify.run', 'regression.check'],
    builtin: true,
  }),
  freezeRole({
    id: 'device',
    display_name: 'Hermes',
    title: 'Devices & Continuity',
    skill_tree_id: 'tree.device',
    theme_skin: 'cloth',
    default_pose: 'resting',
    allowed_scopes: ['device.sync', 'handoff.prepare'],
    builtin: true,
  }),
  freezeRole({
    id: 'sound',
    display_name: 'Apollo',
    title: 'Voice & Audio',
    skill_tree_id: 'tree.sound',
    theme_skin: 'fire',
    default_pose: 'resting',
    allowed_scopes: ['audio.play', 'audio.edit', 'voice.route'],
    builtin: true,
  }),
])

const BUILTIN_IDS = new Set(LAUNCH_ROLES.map(r => r.id))

export function validateRoleDefinition(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw Error('Role definition must be an object')
  const id = typeof raw.id === 'string' ? raw.id.trim() : ''
  if (!ID_RE.test(id) || FORBIDDEN_IDS.has(id)) {
    throw Error('Role id must be 2-32 safe lowercase identifier characters')
  }
  const displayName = typeof raw.display_name === 'string' ? raw.display_name.trim() : ''
  if (!displayName || displayName.length > 40) throw Error('Role display_name must be 1-40 characters')
  const title = typeof raw.title === 'string' && raw.title.trim() ? raw.title.trim() : displayName
  if (title.length > 60) throw Error('Role title must be <= 60 characters')
  const skillTreeId = typeof raw.skill_tree_id === 'string' && raw.skill_tree_id.trim()
    ? raw.skill_tree_id.trim()
    : `tree.${id}`
  if (!TREE_RE.test(skillTreeId) || FORBIDDEN_IDS.has(skillTreeId)) throw Error('Invalid skill_tree_id')
  const themeSkin = typeof raw.theme_skin === 'string' && raw.theme_skin.trim() ? raw.theme_skin.trim() : 'violet'
  if (!SKIN_RE.test(themeSkin)) throw Error('Invalid theme_skin')
  const defaultPose = typeof raw.default_pose === 'string' && raw.default_pose.trim() ? raw.default_pose.trim() : 'resting'
  if (!SKIN_RE.test(defaultPose)) throw Error('Invalid default_pose')
  if (!Array.isArray(raw.allowed_scopes)) throw Error('Role allowed_scopes must be an array')
  const scopes = []
  const seen = new Set()
  for (const s of raw.allowed_scopes) {
    if (typeof s !== 'string' || !TREE_RE.test(s)) throw Error('Invalid scope entry: ' + s)
    if (FORBIDDEN_SCOPES.has(s) || FORBIDDEN_SCOPE_PREFIXES.some(p => s.startsWith(p))) {
      throw Error('M3 forbids roles from granting membrane/egress privilege: ' + s)
    }
    if (!seen.has(s)) { seen.add(s); scopes.push(s) }
  }
  return freezeRole({
    id,
    display_name: displayName,
    title,
    skill_tree_id: skillTreeId,
    theme_skin: themeSkin,
    default_pose: defaultPose,
    allowed_scopes: scopes,
    builtin: BUILTIN_IDS.has(id) || !!raw.builtin,
  })
}

export function createRoleRegistry(initialRoles = LAUNCH_ROLES) {
  const byId = Object.create(null)
  const order = []
  for (const r of LAUNCH_ROLES) {
    const clean = validateRoleDefinition(r)
    byId[clean.id] = clean
    order.push(clean.id)
  }
  const register = raw => {
    const clean = validateRoleDefinition(raw)
    if (Object.hasOwn(byId, clean.id) && byId[clean.id].builtin) {
      const curScopes = [...byId[clean.id].allowed_scopes].sort().join(',')
      const nextScopes = [...clean.allowed_scopes].sort().join(',')
      if (curScopes !== nextScopes) {
        throw Error('M3: cannot alter allowed_scopes of built-in role ' + clean.id)
      }
    }
    if (!Object.hasOwn(byId, clean.id)) order.push(clean.id)
    byId[clean.id] = clean
    return clean
  }
  if (Array.isArray(initialRoles)) {
    for (const r of initialRoles) {
      if (!r || !r.id) continue
      register(r)
    }
  }
  return {
    list() {
      return Object.freeze(order.map(id => byId[id]))
    },
    has(id) {
      return typeof id === 'string' && Object.hasOwn(byId, id)
    },
    get(id) {
      if (!this.has(id)) return null
      return byId[id]
    },
    register,
    sync(roles) {
      if (!Array.isArray(roles)) return this.list()
      for (const r of roles) this.register(r)
      return this.list()
    },
  }
}
