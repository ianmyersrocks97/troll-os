// Intro Basics & focus_manifest.json Refocusing Engine (Build Guide §3 & §7).
// Tier 1 (sector layout & skill pinning) is reversible via 1-click Local Undo.
// Tier 2 (package pulls / OS installs) ALWAYS stops at Charter A9 preview (never auto-downloads, never voice/gesture approved).
// Zero network calls, zero em-dashes.

import {ARCHETYPE_MAP, SECTOR_PRESETS, resolveArchetypeId} from './sector-layout.js'

const PROFILE_RE = /^[a-z0-9_-]{2,40}$/
const PKG_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{1,95}$/
const SKILL_ID_RE = /^[a-z0-9_]{2,64}$/
const CONTROL_CHAR_RE = /[\x00-\x1f\x7f-\x9f\ufeff]/
const VALID_SOURCES = new Set(['flatpak', 'podman', 'distrobox', 'oci'])
const VALID_SCOPES = new Set(['broad', 'specific'])
const KNOWN_SECTORS = new Set(Object.keys(SECTOR_PRESETS))

export const INTRO_BASICS = Object.freeze([
  Object.freeze({id: 'family_schedule', label: 'Family Schedule', tool_id: 'family_calendar', sector: 'living_hub'}),
  Object.freeze({id: 'media_player', label: 'Media Player', tool_id: 'media_player', sector: 'living_hub'}),
  Object.freeze({id: 'quick_notes', label: 'Quick Notes', tool_id: 'quick_notes', sector: 'living_hub'}),
  Object.freeze({id: 'photo_viewer', label: 'Photo Viewer', tool_id: 'photo_viewer', sector: 'media_studio'}),
  Object.freeze({id: 'web_and_bills', label: 'Web & Bills', tool_id: 'trolley_custom_bill_tracker', sector: 'finance_hub'}),
  Object.freeze({id: 'creative_scratchpad', label: 'Creative Scratchpad', tool_id: 'creative_scratchpad', sector: 'media_studio'}),
])

export const ALLOWLISTED_PACKAGES = Object.freeze([
  Object.freeze({
    id: 'org.gnucash.GnuCash',
    source: 'flatpak',
    assigned_sector: 'finance_hub',
    archetype_prop: 'ledger_desk',
    keywords: Object.freeze(['budget', 'budgeting', 'finance', 'bill', 'bills', 'tax', 'taxes', 'money', 'expense']),
    skills: Object.freeze(['scan_receipt_to_budget']),
  }),
  Object.freeze({
    id: 'org.darktable.Darktable',
    source: 'flatpak',
    assigned_sector: 'media_studio',
    archetype_prop: 'light_table',
    keywords: Object.freeze(['photo', 'photos', 'vacation', 'picture', 'camera', 'raw', 'lightroom']),
    skills: Object.freeze(['batch_sort_vacation_photos']),
  }),
  Object.freeze({
    id: 'org.gimp.GIMP',
    source: 'flatpak',
    assigned_sector: 'media_studio',
    archetype_prop: 'light_table',
    keywords: Object.freeze(['draw', 'drawing', 'design', 'poster', 'art', 'paint', 'edit']),
    skills: Object.freeze(['quick_resize_for_sharing']),
  }),
  Object.freeze({
    id: 'org.videolan.VLC',
    source: 'flatpak',
    assigned_sector: 'media_studio',
    archetype_prop: 'media_console',
    keywords: Object.freeze(['video', 'movie', 'media', 'music', 'podcast', 'stream']),
    skills: Object.freeze(['open_local_media_playlist']),
  }),
  Object.freeze({
    id: 'org.libreoffice.LibreOffice',
    source: 'flatpak',
    assigned_sector: 'living_hub',
    archetype_prop: 'bookshelf_nook',
    keywords: Object.freeze(['homework', 'doc', 'docs', 'document', 'school', 'writing', 'notes', 'study', 'spreadsheet']),
    skills: Object.freeze(['summarize_homework_pdf']),
  }),
  Object.freeze({
    id: 'org.keepassxc.KeePassXC',
    source: 'flatpak',
    assigned_sector: 'finance_hub',
    archetype_prop: 'archive_vault',
    keywords: Object.freeze(['password', 'passwords', 'privacy', 'backup', 'vault', 'security', 'safe']),
    skills: Object.freeze(['check_backup_vault_status']),
  }),
  Object.freeze({
    id: 'org.mozilla.Thunderbird',
    source: 'flatpak',
    assigned_sector: 'living_hub',
    archetype_prop: 'comms_pedestal',
    keywords: Object.freeze(['email', 'mail', 'family', 'chat', 'comms', 'call', 'calendar']),
    skills: Object.freeze(['read_morning_family_schedule']),
  }),
  Object.freeze({
    id: 'org.blender.Blender',
    source: 'flatpak',
    assigned_sector: 'media_studio',
    archetype_prop: 'craft_workbench',
    keywords: Object.freeze(['3d', 'blender', 'model', 'diy', 'print', 'printing', 'craft', 'maker']),
    skills: Object.freeze(['preview_3d_part_dimensions']),
  }),
])

const ALLOWLIST_BY_ID = new Map(ALLOWLISTED_PACKAGES.map(p => [p.id, p]))
const KITCHEN_KEYWORDS = new Set(['recipe', 'recipes', 'kitchen', 'cook', 'cooking', 'meal', 'meals', 'grocery', 'timer'])

export function acknowledgeIntroAction(actionName, now = () => globalThis.performance?.now?.() ?? Date.now()) {
  const start = now()
  const label = typeof actionName === 'string' && actionName.trim() ? actionName.trim().slice(0, 64) : 'action'
  const ackMs = Math.max(0, Math.round((now() - start) * 100) / 100)
  return Object.freeze({
    acknowledged: true,
    action: label,
    ackMs,
    withinBudget: ackMs < 100,
    cue: 'pulse_and_chime',
  })
}

function cleanPlain(value, maxLen, field) {
  if (typeof value !== 'string' || CONTROL_CHAR_RE.test(value)) {
    throw new Error(`Invalid ${field}.`)
  }
  const clean = value.replace(/\s+/g, ' ').trim()
  const codePointLen = [...clean].length
  if (codePointLen < 1 || codePointLen > maxLen) {
    throw new Error(`${field} must be 1 to ${maxLen} characters.`)
  }
  return clean
}

export function validateFocusManifest(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    throw new Error('focus_manifest must be an object.')
  }
  if (raw.manifest_version !== '1.0') {
    throw new Error('Unsupported manifest_version (expected 1.0).')
  }
  if (typeof raw.profile_id !== 'string' || !PROFILE_RE.test(raw.profile_id)) {
    throw new Error('Invalid profile_id.')
  }
  if (!VALID_SCOPES.has(raw.focus_scope)) {
    throw new Error('focus_scope must be broad or specific.')
  }
  const userIntent = cleanPlain(raw.user_intent, 280, 'user_intent')

  if (!Array.isArray(raw.sectors_promoted) || raw.sectors_promoted.length < 1) {
    throw new Error('sectors_promoted must contain at least one known sector.')
  }
  const promoted = []
  for (const s of raw.sectors_promoted) {
    if (typeof s !== 'string' || !KNOWN_SECTORS.has(s)) throw new Error(`Unknown promoted sector: ${String(s)}`)
    if (!promoted.includes(s)) promoted.push(s)
  }

  const hibernated = []
  if (!Array.isArray(raw.sectors_hibernated)) {
    throw new Error('sectors_hibernated must be an array.')
  }
  for (const s of raw.sectors_hibernated) {
    if (typeof s !== 'string' || !KNOWN_SECTORS.has(s)) throw new Error(`Unknown hibernated sector: ${String(s)}`)
    if (promoted.includes(s)) throw new Error(`Sector cannot be both promoted and hibernated: ${s}`)
    if (!hibernated.includes(s)) hibernated.push(s)
  }

  if (!Array.isArray(raw.packages_to_pull) || raw.packages_to_pull.length > 16) {
    throw new Error('packages_to_pull must be an array of at most 16 entries.')
  }
  const packages = raw.packages_to_pull.map(pkg => {
    if (!pkg || typeof pkg !== 'object' || Array.isArray(pkg)) throw new Error('Each package entry must be an object.')
    if (typeof pkg.id !== 'string' || !PKG_ID_RE.test(pkg.id)) throw new Error(`Invalid package id: ${String(pkg.id)}`)
    const allowlisted = ALLOWLIST_BY_ID.get(pkg.id)
    if (!allowlisted) throw new Error(`Package is not in allowlist: ${pkg.id}`)
    if (!VALID_SOURCES.has(pkg.source) || pkg.source !== allowlisted.source) {
      throw new Error(`Unsupported package source: ${String(pkg.source)}`)
    }
    if (typeof pkg.assigned_sector !== 'string' || !KNOWN_SECTORS.has(pkg.assigned_sector)) {
      throw new Error(`Unknown assigned_sector: ${String(pkg.assigned_sector)}`)
    }
    const archetype = pkg.archetype_prop
    if (typeof archetype !== 'string' || !Object.hasOwn(ARCHETYPE_MAP, archetype)) {
      throw new Error(`Unknown archetype_prop: ${String(archetype)}`)
    }
    return {
      id: pkg.id,
      source: pkg.source,
      assigned_sector: pkg.assigned_sector,
      archetype_prop: resolveArchetypeId(archetype),
    }
  })

  if (!Array.isArray(raw.trolley_pinned_skills) || raw.trolley_pinned_skills.length > 16) {
    throw new Error('trolley_pinned_skills must be an array of at most 16 items.')
  }
  const skills = []
  for (const sk of raw.trolley_pinned_skills) {
    if (typeof sk !== 'string' || !SKILL_ID_RE.test(sk)) throw new Error(`Invalid skill id: ${String(sk)}`)
    if (!skills.includes(sk)) skills.push(sk)
  }

  return {
    manifest_version: '1.0',
    profile_id: raw.profile_id,
    focus_scope: raw.focus_scope,
    user_intent: userIntent,
    sectors_promoted: promoted,
    sectors_hibernated: hibernated,
    packages_to_pull: packages,
    trolley_pinned_skills: skills,
  }
}

export function compileFocusManifest(userIntent, {profileId = 'home_primary', focusScope = 'specific'} = {}) {
  const intent = cleanPlain(userIntent, 280, 'user_intent')
  const words = new Set(intent.toLowerCase().match(/[a-z0-9]+/g) || [])
  const promoted = new Set()
  const packages = []
  const skills = new Set()

  for (const entry of ALLOWLISTED_PACKAGES) {
    if (entry.keywords.some(k => words.has(k))) {
      promoted.add(entry.assigned_sector)
      packages.push({
        id: entry.id,
        source: entry.source,
        assigned_sector: entry.assigned_sector,
        archetype_prop: entry.archetype_prop,
      })
      for (const sk of entry.skills) skills.add(sk)
    }
  }

  if ([...words].some(w => KITCHEN_KEYWORDS.has(w))) {
    promoted.add('kitchen_board')
    skills.add('voice_timer_and_recipe_readout')
  }

  if (promoted.size === 0) promoted.add('living_hub')
  const promotedList = [...promoted]
  const hibernatedList = [...KNOWN_SECTORS].filter(s => !promoted.has(s)).sort()

  return validateFocusManifest({
    manifest_version: '1.0',
    profile_id: PROFILE_RE.test(profileId) ? profileId : 'home_primary',
    focus_scope: VALID_SCOPES.has(focusScope) ? focusScope : 'specific',
    user_intent: intent,
    sectors_promoted: promotedList,
    sectors_hibernated: hibernatedList,
    packages_to_pull: packages,
    trolley_pinned_skills: [...skills],
  })
}

export function createFocusRefocusManager({
  layoutStore,
  storage = null,
  storageKey = 'troll-os-focus-state-v1',
  onChange = null,
} = {}) {
  let activeManifest = null
  let promotedSectors = ['living_hub']
  let hibernatedSectors = []
  let pinnedSkills = []
  let pendingTier2Packages = []
  const undoStack = []

  function sanitizeSavedUndoEntry(entry) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) return null
    try {
      const savedManifest = entry.activeManifest === null ? null : validateFocusManifest(entry.activeManifest)
      const prevSector = typeof entry.prevSector === 'string' && KNOWN_SECTORS.has(entry.prevSector) ? entry.prevSector : 'living_hub'
      const savedPromoted = Array.isArray(entry.promotedSectors) && entry.promotedSectors.every(s => typeof s === 'string' && KNOWN_SECTORS.has(s)) && entry.promotedSectors.length >= 1
        ? [...entry.promotedSectors]
        : ['living_hub']
      const savedHibernated = Array.isArray(entry.hibernatedSectors) && entry.hibernatedSectors.every(s => typeof s === 'string' && KNOWN_SECTORS.has(s) && !savedPromoted.includes(s))
        ? [...entry.hibernatedSectors]
        : []
      const savedSkills = Array.isArray(entry.pinnedSkills) && entry.pinnedSkills.every(s => typeof s === 'string' && SKILL_ID_RE.test(s))
        ? [...entry.pinnedSkills]
        : []
      const savedPkgs = Array.isArray(entry.pendingTier2Packages)
        ? entry.pendingTier2Packages.filter(p => p && typeof p === 'object' && ALLOWLIST_BY_ID.has(p.id) && p.source === ALLOWLIST_BY_ID.get(p.id).source && KNOWN_SECTORS.has(p.assigned_sector) && Object.hasOwn(ARCHETYPE_MAP, p.archetype_prop)).map(p => ({id: p.id, source: p.source, assigned_sector: p.assigned_sector, archetype_prop: p.archetype_prop}))
        : []
      return {activeManifest: savedManifest, promotedSectors: savedPromoted, hibernatedSectors: savedHibernated, pinnedSkills: savedSkills, pendingTier2Packages: savedPkgs, prevSector}
    } catch {
      return null
    }
  }

  if (storage && typeof storage.getItem === 'function') {
    try {
      const saved = JSON.parse(storage.getItem(storageKey))
      if (saved?.activeManifest) {
        const clean = validateFocusManifest(saved.activeManifest)
        activeManifest = clean
        promotedSectors = clean.sectors_promoted
        hibernatedSectors = clean.sectors_hibernated
        pinnedSkills = clean.trolley_pinned_skills
        pendingTier2Packages = clean.packages_to_pull
      }
      if (Array.isArray(saved?.undoStack)) {
        for (const item of saved.undoStack.slice(-20)) {
          const cleanEntry = sanitizeSavedUndoEntry(item)
          if (cleanEntry) undoStack.push(cleanEntry)
        }
      }
    } catch {
      // Fail closed to default intro state.
    }
  }

  function persist() {
    if (!storage || typeof storage.setItem !== 'function') return
    try {
      storage.setItem(storageKey, JSON.stringify({activeManifest, undoStack: undoStack.slice(-20)}))
    } catch {
      // Session-only when storage is unavailable.
    }
  }

  function getState() {
    return {
      activeManifest,
      promotedSectors: [...promotedSectors],
      hibernatedSectors: [...hibernatedSectors],
      pinnedSkills: [...pinnedSkills],
      pendingTier2Packages: pendingTier2Packages.map(p => ({...p})),
      canUndo: undoStack.length > 0,
    }
  }

  function previewFocus(userIntent, opts = {}) {
    const manifest = compileFocusManifest(userIntent, opts)
    const count = manifest.packages_to_pull.length
    return {
      manifest,
      tier1_summary: `Promote ${manifest.sectors_promoted.join(', ')}; hibernate ${manifest.sectors_hibernated.join(', ') || 'none'}; pin ${manifest.trolley_pinned_skills.length} skill(s). Reversible via 1-click Undo.`,
      tier2_gate: {
        requires_approval: true,
        can_approve_by_voice: false,
        can_approve_by_gesture: false,
        auto_download: false,
        package_count: count,
        packages: manifest.packages_to_pull.map(p => ({...p})),
        rollback_boundary: 'atomic_sector_snapshot',
        notice: count
          ? `${count} optional package(s) require tactile Plan Review approval before anything is downloaded or installed.`
          : 'No extra packages needed for this focus.',
      },
    }
  }

  function applySectorFocusTier1(rawManifest) {
    const manifest = validateFocusManifest(rawManifest)
    undoStack.push({
      activeManifest,
      promotedSectors: [...promotedSectors],
      hibernatedSectors: [...hibernatedSectors],
      pinnedSkills: [...pinnedSkills],
      pendingTier2Packages: pendingTier2Packages.map(p => ({...p})),
      prevSector: layoutStore?.getState?.().sector_id ?? 'living_hub',
    })
    activeManifest = manifest
    promotedSectors = [...manifest.sectors_promoted]
    hibernatedSectors = [...manifest.sectors_hibernated]
    pinnedSkills = [...manifest.trolley_pinned_skills]
    // Tier 1 never installs or downloads packages; it only queues them for tactile Tier 2 Plan Review.
    pendingTier2Packages = manifest.packages_to_pull.map(p => ({...p}))
    if (layoutStore && manifest.sectors_promoted.length) {
      layoutStore.selectSector(manifest.sectors_promoted[0])
    }
    persist()
    onChange?.(getState())
    return {
      applied: true,
      promoted: [...promotedSectors],
      hibernated: [...hibernatedSectors],
      pinned_skills: [...pinnedSkills],
      pending_tier2_packages: pendingTier2Packages.map(p => ({...p})),
      canUndo: true,
    }
  }

  function undoRefocus() {
    const prev = undoStack.pop()
    if (!prev) return false
    activeManifest = prev.activeManifest
    promotedSectors = prev.promotedSectors
    hibernatedSectors = prev.hibernatedSectors
    pinnedSkills = prev.pinnedSkills
    pendingTier2Packages = prev.pendingTier2Packages
    if (layoutStore && prev.prevSector) {
      layoutStore.selectSector(prev.prevSector)
    }
    persist()
    onChange?.(getState())
    return true
  }

  return {previewFocus, applySectorFocusTier1, undoRefocus, getState}
}
