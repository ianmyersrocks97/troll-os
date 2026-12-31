import test from 'node:test'
import assert from 'node:assert/strict'
import {RenderTier, createPerformanceGovernor} from '../src/world/sandbox/performance-governor.js'
import {createSectorLayoutStore} from '../src/world/sandbox/sector-layout.js'
import {createTierSurface, renderCustomizerPanel} from '../src/world/sandbox/tier-surface.js'

function createMockElement(tag) {
  const attrs = new Map()
  const styleProps = new Map()
  const node = {
    tagName: tag.toUpperCase(),
    className: '',
    textContent: '',
    hidden: false,
    disabled: false,
    value: '',
    children: [],
    style: {
      setProperty: (k, v) => styleProps.set(k, v),
      getPropertyValue: k => styleProps.get(k) ?? '',
    },
    get firstChild() { return node.children[0] ?? null },
    setAttribute(k, v) { attrs.set(k, String(v)) },
    getAttribute(k) { return attrs.get(k) ?? null },
    removeAttribute(k) { attrs.delete(k) },
    append(...kids) { node.children.push(...kids) },
    appendChild(kid) { node.children.push(kid); return kid },
    removeChild(kid) {
      const idx = node.children.indexOf(kid)
      if (idx >= 0) node.children.splice(idx, 1)
      return kid
    },
    replaceChildren(...kids) { node.children = [...kids] },
    getBoundingClientRect() { return {left: 0, top: 0, width: 200, height: 120} },
  }
  return node
}

function createMockDoc() {
  return {
    createElement: tag => createMockElement(tag),
    createTextNode: text => ({nodeType: 3, textContent: String(text), children: []}),
  }
}

function findAll(node, pred, out = []) {
  if (!node) return out
  if (Array.isArray(node)) {
    for (const n of node) findAll(n, pred, out)
    return out
  }
  if (pred(node)) out.push(node)
  if (Array.isArray(node.children)) {
    for (const child of node.children) findAll(child, pred, out)
  }
  return out
}

test('tier surface hides in 3D, renders 2.5D depth cards, 2D flat widgets, and enforces locked cap UI', () => {
  const doc = createMockDoc()
  const root = createMockElement('section')
  const gov = createPerformanceGovernor({bootCapabilities: {webgl2: true, deviceMemoryGb: 16, vramTotalGb: 8}})
  const layout = createSectorLayoutStore()
  const opened = []
  let brought = 0
  const surface = createTierSurface({
    root,
    doc,
    governor: gov,
    layoutStore: layout,
    onBringToLife: () => { brought++ },
    onOpenTool: slot => opened.push(slot.tool_id),
  })

  // TIER_3D hides overlay surface.
  surface.render()
  assert.equal(root.hidden, true)
  assert.equal(root.getAttribute('data-tier'), null)

  // Manual downgrade to 2.5D renders glass-depth cards.
  gov.setUserPreference(RenderTier.TIER_2_5D)
  surface.render()
  assert.equal(root.hidden, false)
  assert.equal(root.getAttribute('data-tier'), '2.5d')
  const cards = findAll(root, n => n.className === 'sb-card')
  assert.equal(cards.length, 6)
  // Clicking a card invokes onOpenTool without deleting or mutating layout.
  cards[0].onclick()
  assert.deepEqual(opened, ['family_calendar'])
  assert.equal(layout.getState().canUndo, false)

  // Status badge updates cleanly.
  surface.setToolStatus('family_calendar', 'RUNNING')
  const badges = findAll(root, n => n.getAttribute?.('data-status') === 'RUNNING')
  assert.equal(badges.length, 1)

  // Manual downgrade to 2D renders flat widgets.
  gov.setUserPreference(RenderTier.TIER_2D)
  surface.render()
  assert.equal(root.getAttribute('data-tier'), '2d')
  assert.equal(findAll(root, n => n.className === 'sb-tile').length, 6)

  // Bring to Life button works.
  const btl = findAll(root, n => n.tagName === 'BUTTON' && n.children.includes('Bring to Life'))[0]
  assert.ok(btl)
  btl.onclick()
  assert.equal(brought, 1)
})

test('locked manual options are disabled and capReason is shown when hardwareCeiling is TIER_2D', () => {
  const doc = createMockDoc()
  const root = createMockElement('section')
  const gov = createPerformanceGovernor({
    bootCapabilities: {webgl2: false},
    initialPreference: RenderTier.TIER_3D,
  })
  const layout = createSectorLayoutStore()
  const surface = createTierSurface({root, doc, governor: gov, layoutStore: layout})
  surface.render()

  const btn3d = findAll(root, n => n.getAttribute?.('data-tier-choice') === '2')[0]
  const btn25d = findAll(root, n => n.getAttribute?.('data-tier-choice') === '1')[0]
  const btn2d = findAll(root, n => n.getAttribute?.('data-tier-choice') === '0')[0]
  assert.equal(btn3d.disabled, true)
  assert.equal(btn25d.disabled, true)
  assert.equal(btn2d.disabled, false)
  const capNotes = findAll(root, n => n.className === 'sb-cap-note')
  assert.equal(capNotes.length, 1)
  assert.match(capNotes[0].children[0], /WebGL2/)
})

test('customizer panel wires slot edits, 1-click Undo, and Bring to Life', () => {
  const doc = createMockDoc()
  const gov = createPerformanceGovernor({bootCapabilities: {webgl2: true}})
  const layout = createSectorLayoutStore()
  let brought = 0
  let exported = null
  const nodes = renderCustomizerPanel({
    layoutStore: layout,
    governor: gov,
    onBringToLife: () => { brought++ },
    onExport: m => { exported = m },
    doc,
  })
  const clearBtn = findAll(nodes, n => n.tagName === 'BUTTON' && n.children.includes('Clear'))[0]
  clearBtn.onclick()
  assert.equal(layout.getState().slots.length, 5)
  assert.equal(layout.getState().canUndo, true)

  const nodes2 = renderCustomizerPanel({
    layoutStore: layout,
    governor: gov,
    onBringToLife: () => { brought++ },
    onExport: m => { exported = m },
    doc,
  })
  const undoBtn = findAll(nodes2, n => n.tagName === 'BUTTON' && String(n.children[0]).startsWith('Undo'))[0]
  assert.equal(undoBtn.disabled, false)
  undoBtn.onclick()
  assert.equal(layout.getState().slots.length, 6)

  const exportBtn = findAll(nodes2, n => n.tagName === 'BUTTON' && n.children.includes('Export JSON'))[0]
  exportBtn.onclick()
  assert.equal(exported.sector_id, 'living_hub')
  const btlBtn = findAll(nodes2, n => n.tagName === 'BUTTON' && n.children.includes('Bring to Life'))[0]
  btlBtn.onclick()
  assert.equal(brought, 1)
})

test('autoCover=false keeps 2D canvas uncovered until overlay is opened manually', () => {
  const doc = createMockDoc()
  const root = createMockElement('section')
  const gov = createPerformanceGovernor({bootCapabilities: {webgl2: false}})
  const layout = createSectorLayoutStore()
  const surface = createTierSurface({root, doc, governor: gov, layoutStore: layout, autoCover: false})

  surface.render()
  assert.equal(root.hidden, true)
  assert.equal(surface.isOverlayOpen(), false)

  surface.setOverlayOpen(true)
  assert.equal(root.hidden, false)
  assert.equal(root.getAttribute('data-tier'), '2d')
  const backBtn = findAll(root, n => n.tagName === 'BUTTON' && n.children.includes('Back to 2D Canvas'))[0]
  assert.ok(backBtn)
  backBtn.onclick()
  assert.equal(root.hidden, true)
  assert.equal(surface.isOverlayOpen(), false)
})

test('M1: isHeadless keeps 2D card surface visible even when activeTier is TIER_3D', () => {
  const doc = createMockDoc()
  const root = createMockElement('section')
  const gov = createPerformanceGovernor({bootCapabilities: {webgl2: true, deviceMemoryGb: 16, vramTotalGb: 8}})
  const layout = createSectorLayoutStore()
  let headless = true
  const surface = createTierSurface({root, doc, governor: gov, layoutStore: layout, isHeadless: () => headless})

  surface.render()
  assert.equal(gov.getState().activeTier, RenderTier.TIER_3D)
  assert.equal(root.hidden, false)
  assert.equal(root.getAttribute('data-tier'), '2d')
  assert.ok(findAll(root, n => n.tagName === 'SMALL' && n.children.includes('GPU Released (Headless 2D View)')).length === 1)

  headless = false
  surface.render()
  assert.equal(root.hidden, true)
  assert.equal(root.getAttribute('data-tier'), null)
})
