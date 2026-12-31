import test from 'node:test'
import assert from 'node:assert/strict'
import {
  ARCHETYPE_REGISTRY,
  ARCHETYPE_MAP,
  SECTOR_PRESETS,
  STARTER_TOOLS,
  resolveArchetypeId,
  validateSectorLayout,
  createSectorLayoutStore,
} from '../src/world/sandbox/sector-layout.js'

function memStorage() {
  const map = new Map()
  return {
    getItem: k => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => { map.set(k, String(v)) },
  }
}

test('ships all 10 core archetype props with unique IDs, verbs, and omni_terminal fallback', () => {
  const expected = [
    'ledger_desk', 'wall_board', 'light_table', 'media_console', 'craft_workbench',
    'bookshelf_nook', 'comms_pedestal', 'kitchen_counter', 'archive_vault', 'omni_terminal',
  ]
  assert.equal(ARCHETYPE_REGISTRY.length, 10)
  const ids = ARCHETYPE_REGISTRY.map(a => a.id)
  assert.deepEqual(new Set(ids), new Set(expected))
  for (const arch of ARCHETYPE_REGISTRY) {
    assert.ok(arch.label && arch.verb && arch.icon && arch.summary)
    assert.match(arch.defaultAccent, /^#[0-9A-Fa-f]{6}$/)
  }
  assert.equal(resolveArchetypeId('unknown_custom_prop'), 'omni_terminal')
  assert.equal(resolveArchetypeId('ledger_desk'), 'ledger_desk')
  assert.ok(ARCHETYPE_MAP.omni_terminal)
  assert.ok(STARTER_TOOLS.length >= 10)
})

test('all preset 3D slot anchors are collision-free (pairwise distance >= 2.4m)', () => {
  for (const preset of Object.values(SECTOR_PRESETS)) {
    assert.ok(preset.slot_count >= 4 && preset.slot_count <= 8, preset.sector_id)
    assert.equal(preset.anchors.length, preset.slot_count)
    for (let i = 0; i < preset.anchors.length; i++) {
      for (let j = i + 1; j < preset.anchors.length; j++) {
        const a = preset.anchors[i]
        const b = preset.anchors[j]
        const dist = Math.hypot(a.x - b.x, a.z - b.z)
        assert.ok(dist >= 2.4, `${preset.sector_id} slots ${i}/${j} too close: ${dist}`)
      }
    }
  }
})

test('validateSectorLayout accepts valid manifests and rejects malformed inputs', () => {
  const valid = validateSectorLayout({
    sector_id: 'living_hub',
    theme: 'warm_wood_modern',
    slots: [
      {slot_index: 1, tool_id: 'trolley_custom_bill_tracker', archetype_id: 'ledger_desk', accent_color: '#50e3c2', custom_label: 'Monthly Bills'},
      {slot_index: 0, tool_id: 'family_calendar', archetype_id: 'wall_board', accent_color: '#4a90e2', custom_label: 'Family Week'},
    ],
  })
  assert.deepEqual(valid.slots.map(s => s.slot_index), [0, 1])
  assert.equal(valid.slots[0].accent_color, '#4A90E2')

  // Fallback archetype allowed when requested.
  const fb = validateSectorLayout({
    sector_id: 'living_hub',
    theme: 'arcane',
    slots: [{slot_index: 0, tool_id: 'custom_widget', archetype_id: 'missing_mesh', accent_color: '#B388FF', custom_label: 'Widget'}],
  }, {allowFallbackArchetype: true})
  assert.equal(fb.slots[0].archetype_id, 'omni_terminal')

  const badCases = [
    null,
    {sector_id: 'BAD ID', theme: 'arcane', slots: []},
    {sector_id: 'living_hub', theme: 'unknown_theme', slots: [{slot_index: 0, tool_id: 'ok_id', archetype_id: 'omni_terminal', accent_color: '#FFFFFF', custom_label: 'Ok'}]},
    {sector_id: 'living_hub', theme: 'arcane', slots: [{slot_index: 0, tool_id: 'ok_id', archetype_id: 'bad_arch', accent_color: '#FFFFFF', custom_label: 'Ok'}]},
    {sector_id: 'living_hub', theme: 'arcane', slots: [
      {slot_index: 0, tool_id: 'a_b', archetype_id: 'omni_terminal', accent_color: '#FFFFFF', custom_label: 'A'},
      {slot_index: 0, tool_id: 'c_d', archetype_id: 'omni_terminal', accent_color: '#FFFFFF', custom_label: 'B'},
    ]},
    {sector_id: 'living_hub', theme: 'arcane', slots: [{slot_index: 8, tool_id: 'a_b', archetype_id: 'omni_terminal', accent_color: '#FFFFFF', custom_label: 'A'}]},
    {sector_id: 'living_hub', theme: 'arcane', slots: [{slot_index: 0, tool_id: 'a_b', archetype_id: 'omni_terminal', accent_color: 'blue', custom_label: 'A'}]},
    {sector_id: 'living_hub', theme: 'arcane', slots: [{slot_index: 0, tool_id: 'a_b', archetype_id: 'omni_terminal', accent_color: '#FFFFFF', custom_label: 'Bad\nLabel'}]},
    {sector_id: 'living_hub', theme: 'arcane', slots: Array.from({length: 9}, (_, i) => ({slot_index: i % 8, tool_id: 'a_b', archetype_id: 'omni_terminal', accent_color: '#FFFFFF', custom_label: 'A'}))},
  ]
  for (const bad of badCases) {
    assert.throws(() => validateSectorLayout(bad))
  }
})

test('store mutations persist and support 1-click Local Undo plus bringToLife anchors', () => {
  const storage = memStorage()
  const store = createSectorLayoutStore({storage})
  assert.equal(store.getState().canUndo, false)

  store.assignSlot(0, {tool_id: 'custom_budget', archetype_id: 'nonexistent', accent_color: '#112233', custom_label: 'Home Budget'})
  assert.equal(store.getState().slots.find(s => s.slot_index === 0).archetype_id, 'omni_terminal')
  assert.equal(store.getState().undoDepth, 1)

  store.swapSlots(0, 1)
  assert.equal(store.getState().slots.find(s => s.slot_index === 1).tool_id, 'custom_budget')
  assert.equal(store.getState().undoDepth, 2)

  store.setTheme('midnight_glass')
  assert.equal(store.emitManifest().theme, 'midnight_glass')

  store.clearSlot(5)
  assert.equal(store.getState().slots.some(s => s.slot_index === 5), false)

  store.resetSector()
  assert.equal(store.emitManifest().theme, 'warm_wood_modern')

  store.importManifest({
    sector_id: 'finance_hub',
    theme: 'steampunk',
    slots: [{slot_index: 0, tool_id: 'trolley_custom_bill_tracker', archetype_id: 'ledger_desk', accent_color: '#50E3C2', custom_label: 'Bills'}],
  })
  assert.equal(store.getState().sector_id, 'finance_hub')
  const live = store.bringToLife()
  assert.equal(live.manifest.sector_id, 'finance_hub')
  assert.equal(live.anchors.length, 1)
  assert.equal(live.anchors[0].verb, 'writing_sorting')
  assert.ok(Number.isFinite(live.anchors[0].x) && Number.isFinite(live.anchors[0].z))

  // Unwind all 6 mutations with undo().
  for (let i = 0; i < 6; i++) assert.equal(store.undo(), true)
  assert.equal(store.undo(), false)
  assert.equal(store.getState().sector_id, 'living_hub')
  assert.equal(store.getState().slots.find(s => s.slot_index === 0).tool_id, 'family_calendar')

  // Persistence survives fresh store instance.
  store.setTheme('arcane')
  const reloaded = createSectorLayoutStore({storage})
  assert.equal(reloaded.getState().theme, 'arcane')
})

test('corrupt saved sector_id/out-of-range slots fall back safely, import undo restores sector, and empty sector persists', () => {
  const corruptStorage = memStorage()
  corruptStorage.setItem('troll-os-sector-layout-v1', JSON.stringify({
    activeSector: 'finance_hub',
    sectors: {
      living_hub: {
        sector_id: 'constructor',
        theme: 'arcane',
        slots: [{slot_index: 0, tool_id: 'family_calendar', archetype_id: 'wall_board', accent_color: '#4A90E2', custom_label: 'Bad'}],
      },
      finance_hub: {
        sector_id: 'finance_hub',
        theme: 'arcane',
        slots: [{slot_index: 7, tool_id: 'family_calendar', archetype_id: 'wall_board', accent_color: '#4A90E2', custom_label: 'OOB'}],
      },
    },
  }))
  const recovered = createSectorLayoutStore({storage: corruptStorage})
  assert.equal(recovered.getState().sector_id, 'finance_hub')
  assert.ok(recovered.getState().slots.every(s => s.slot_index < 4))
  assert.equal(recovered.getState().anchors.length, 4)
  recovered.selectSector('living_hub')
  assert.equal(recovered.getState().sector_id, 'living_hub')
  assert.equal(recovered.getState().anchors.length, 6)

  // Undo of importManifest restores previous active sector AND target sector contents.
  const store = createSectorLayoutStore({storage: memStorage()})
  store.selectSector('living_hub')
  store.importManifest({
    sector_id: 'media_studio',
    theme: 'steampunk',
    slots: [{slot_index: 0, tool_id: 'photo_viewer', archetype_id: 'light_table', accent_color: '#FF9F68', custom_label: 'Imported'}],
  })
  assert.equal(store.getState().sector_id, 'media_studio')
  assert.equal(store.getState().theme, 'steampunk')
  assert.equal(store.undo(), true)
  assert.equal(store.getState().sector_id, 'living_hub')
  store.selectSector('media_studio')
  assert.equal(store.getState().theme, 'arcane')

  // Clearing all slots persists empty across reload.
  const emptyStorage = memStorage()
  const emptyStore = createSectorLayoutStore({initialSector: 'finance_hub', storage: emptyStorage})
  for (let i = 0; i < 4; i++) emptyStore.clearSlot(i)
  assert.equal(emptyStore.getState().slots.length, 0)
  const reloadedEmpty = createSectorLayoutStore({storage: emptyStorage})
  assert.equal(reloadedEmpty.getState().sector_id, 'finance_hub')
  assert.equal(reloadedEmpty.getState().slots.length, 0)
})
