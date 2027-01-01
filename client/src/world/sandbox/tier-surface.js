// TIER_2D / TIER_2_5D Surface Renderer & 2D Slot Grid Customizer Panel (Build Guide §§4-6).
// No raw HTML injection, zero external requests, zero em-dashes.

import {RenderTier, TIER_NAMES} from './performance-governor.js'
import {ARCHETYPE_MAP, resolveArchetypeId} from './sector-layout.js'

const STATUS_LABELS = Object.freeze({
  IDLE: 'Idle',
  RUNNING: 'Running',
  WAITING_FOR_USER: 'Waiting',
  DONE: 'Done',
})

const TIER_CHOICES = Object.freeze([
  Object.freeze({value: 'AUTO', label: 'Auto'}),
  Object.freeze({value: RenderTier.TIER_3D, label: '3D'}),
  Object.freeze({value: RenderTier.TIER_2_5D, label: '2.5D'}),
  Object.freeze({value: RenderTier.TIER_2D, label: '2D'}),
])

function makeEl(doc, tagSpec, props = {}, ...kids) {
  const parts = tagSpec.split('.')
  const node = doc.createElement(parts[0])
  if (parts.length > 1) node.className = parts.slice(1).join(' ')
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue
    if (k.startsWith('--')) node.style?.setProperty?.(k, String(v))
    else if (k === 'disabled' || k === 'hidden' || k === 'selected' || k === 'checked') node[k] = Boolean(v)
    else if (/^(aria|role|data)/.test(k) || k === 'type' || k === 'value' || k === 'maxLength' || k === 'title') {
      node.setAttribute?.(k, String(v))
      if (k === 'value' || k === 'type' || k === 'title') node[k] = v
    } else if (k.startsWith('on') && typeof v === 'function') {
      node[k] = v
    } else {
      node[k] = v
    }
  }
  const flat = kids.flat().filter(k => k !== null && k !== undefined && k !== false)
  if (typeof node.append === 'function') {
    node.append(...flat)
  } else {
    for (const kid of flat) {
      node.appendChild(typeof kid === 'string' ? doc.createTextNode(kid) : kid)
    }
  }
  return node
}

function prefersReducedMotion() {
  try {
    return Boolean(globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches)
  } catch {
    return false
  }
}

export function buildTierControls({doc, governor, onSay, compact = false}) {
  const st = governor.getState()
  const wrapper = makeEl(doc, compact ? 'div.sb-tier-bar.compact' : 'div.sb-tier-bar', {role: 'group', 'aria-label': 'Visual Render Tier'})
  const row = makeEl(doc, 'div.row')

  for (const opt of TIER_CHOICES) {
    const allowed = governor.canSelectTier(opt.value)
    const active = st.userPreference === opt.value
    const btn = makeEl(
      doc,
      'button' + (active ? '.main' : ''),
      {
        type: 'button',
        disabled: !allowed,
        'aria-pressed': String(active),
        'data-tier-choice': String(opt.value),
        title: allowed ? `Use ${opt.label} visual tier` : (st.ceilingReason || 'Locked by hardware ceiling'),
        onclick: () => {
          const next = governor.setUserPreference(opt.value)
          if (next.isManualCapped && next.capReason) onSay?.(next.capReason, 4500)
          else onSay?.(`Visual tier set to ${opt.label} (active: ${next.activeTierName}).`, 2800)
        },
      },
      allowed ? opt.label : `${opt.label} (locked)`
    )
    row.append(btn)
  }

  wrapper.append(row)

  const metrics = []
  metrics.push(`Active: ${st.activeTierName}`)
  metrics.push(`Ceiling: ${TIER_NAMES[st.hardwareCeiling]}`)
  if (Number.isFinite(st.fps)) metrics.push(`${st.fps.toFixed(0)} FPS`)
  if (Number.isFinite(st.avgFrameMs)) metrics.push(`${st.avgFrameMs.toFixed(1)} ms`)
  wrapper.append(makeEl(doc, 'small.sb-metrics', {}, metrics.join(' | ')))

  if (st.isManualCapped && st.capReason) {
    wrapper.append(makeEl(doc, 'p.sb-cap-note', {role: 'status'}, st.capReason))
  } else if (st.hardwareCeiling < RenderTier.TIER_3D && st.ceilingReason) {
    wrapper.append(makeEl(doc, 'small.sb-cap-hint', {}, st.ceilingReason))
  }

  return wrapper
}

export function createTierSurface({
  root,
  doc = globalThis.document,
  governor,
  layoutStore,
  autoCover = true,
  isHeadless = () => false,
  onBringToLife,
  onEnterBasement = null,
  onOpenTool,
  onCustomize,
  onSay,
} = {}) {
  const toolStatus = new Map()
  let manualOpen = false

  function getStatus(toolId) {
    const raw = toolStatus.get(toolId)
    return Object.hasOwn(STATUS_LABELS, raw) ? raw : 'IDLE'
  }

  function setToolStatus(toolId, status) {
    if (typeof toolId !== 'string' || !Object.hasOwn(STATUS_LABELS, status)) return
    toolStatus.set(toolId, status)
    render()
  }

  function attachParallax(card) {
    if (prefersReducedMotion()) return
    card.onpointermove = e => {
      const rect = card.getBoundingClientRect?.()
      if (!rect || rect.width <= 0 || rect.height <= 0) return
      const px = Math.max(-1, Math.min(1, ((e.clientX - rect.left) / rect.width - 0.5) * 2))
      const py = Math.max(-1, Math.min(1, ((e.clientY - rect.top) / rect.height - 0.5) * 2))
      card.style?.setProperty?.('--px', px.toFixed(3))
      card.style?.setProperty?.('--py', py.toFixed(3))
    }
    card.onpointerleave = () => {
      card.style?.setProperty?.('--px', '0')
      card.style?.setProperty?.('--py', '0')
    }
  }

  function renderSlotCard(slot, isParallax) {
    const arch = ARCHETYPE_MAP[resolveArchetypeId(slot.archetype_id)]
    const status = getStatus(slot.tool_id)
    const statusBadge = makeEl(
      doc,
      `span.sb-status.sb-status-${status.toLowerCase()}`,
      {'data-status': status},
      STATUS_LABELS[status]
    )
    const card = makeEl(
      doc,
      isParallax ? 'button.sb-card' : 'button.sb-tile',
      {
        type: 'button',
        '--sb-accent': slot.accent_color,
        'data-slot-index': String(slot.slot_index),
        'data-tool-id': slot.tool_id,
        'data-archetype-id': arch.id,
        onclick: () => onOpenTool?.(slot),
      },
      makeEl(doc, 'span.sb-icon', {'aria-hidden': 'true'}, arch.icon),
      makeEl(doc, 'strong.sb-label', {}, slot.custom_label),
      makeEl(doc, 'small.sb-arch', {}, arch.label),
      statusBadge
    )
    if (isParallax) attachParallax(card)
    return card
  }

  function render() {
    if (!root || !doc) return null
    const gov = governor.getState()
    const headless = Boolean(isHeadless?.())
    if (!headless && (gov.activeTier === RenderTier.TIER_3D || (!autoCover && !manualOpen))) {
      root.hidden = true
      root.removeAttribute?.('data-tier')
      return gov
    }

    const layout = layoutStore.getState()
    const isParallax = !headless && gov.activeTier === RenderTier.TIER_2_5D
    root.hidden = false
    root.setAttribute?.('data-tier', isParallax ? '2.5d' : '2d')
    root.setAttribute?.('data-sector', layout.sector_id)

    const sectorSel = makeEl(
      doc,
      'select.sb-sector-select',
      {
        'aria-label': 'Active Sandbox sector',
        onchange: e => {
          try {
            layoutStore.selectSector(e.target.value)
          } catch (err) {
            onSay?.(err.message, 4000)
          }
        },
      },
      ...layout.presets.map(p =>
        makeEl(doc, 'option', {value: p.sector_id, selected: p.sector_id === layout.sector_id}, p.label)
      )
    )

    const header = makeEl(
      doc,
      'header.sb-header',
      {},
      makeEl(
        doc,
        'div.sb-title-wrap',
        {},
        makeEl(doc, 'h2', {}, layout.label),
        makeEl(doc, 'small', {}, headless ? 'GPU Released (Headless 2D View)' : (isParallax ? '2.5D Card Depth View' : '2D Flat Widget View'))
      ),
      makeEl(
        doc,
        'div.row.sb-actions',
        {},
        sectorSel,
        makeEl(doc, 'button', {type: 'button', onclick: () => onCustomize?.()}, 'Customize 2D Grid'),
        onEnterBasement ? makeEl(doc, 'button', {type: 'button', onclick: () => onEnterBasement()}, 'Horror Haunt Basement') : null,
        !autoCover && manualOpen ? makeEl(doc, 'button', {type: 'button', onclick: () => { manualOpen = false; render() }}, 'Back to 2D Canvas') : null,
        makeEl(doc, 'button.main', {type: 'button', onclick: () => onBringToLife?.()}, 'Bring to Life')
      ),
      buildTierControls({doc, governor, onSay, compact: true})
    )

    const body = makeEl(
      doc,
      isParallax ? 'div.sb-cards' : 'div.sb-flat',
      {role: 'list', 'aria-label': `${layout.label} tools`},
      ...layout.slots.map(slot => renderSlotCard(slot, isParallax))
    )

    if (!layout.slots.length) {
      body.append(makeEl(doc, 'p.sb-empty', {}, 'No tools assigned yet. Open Customize 2D Grid to add tools.'))
    }

    if (typeof root.replaceChildren === 'function') {
      root.replaceChildren(header, body)
    } else {
      while (root.firstChild) root.removeChild(root.firstChild)
      root.appendChild(header)
      root.appendChild(body)
    }
    return gov
  }

  function setOverlayOpen(open) {
    manualOpen = Boolean(open)
    return render()
  }

  return {render, setToolStatus, getStatus, setOverlayOpen, isOverlayOpen: () => manualOpen}
}

export function renderCustomizerPanel({
  layoutStore,
  governor,
  focusEngine = null,
  onBringToLife,
  onExport,
  onOpenCardDeck = null,
  onSay,
  doc = globalThis.document,
}) {
  const layout = layoutStore.getState()
  const slotByIndex = new Map(layout.slots.map(s => [s.slot_index, s]))

  const sectorSelect = makeEl(
    doc,
    'select',
    {
      'aria-label': 'Sector',
      onchange: e => {
        try {
          layoutStore.selectSector(e.target.value)
        } catch (err) {
          onSay?.(err.message, 4000)
        }
      },
    },
    ...layout.presets.map(p =>
      makeEl(doc, 'option', {value: p.sector_id, selected: p.sector_id === layout.sector_id}, `${p.label} (${p.slot_count} slots)`)
    )
  )

  const themeSelect = makeEl(
    doc,
    'select',
    {
      'aria-label': 'Sector visual style',
      onchange: e => {
        try {
          layoutStore.setTheme(e.target.value)
        } catch (err) {
          onSay?.(err.message, 4000)
        }
      },
    },
    ...layout.themes.map(t =>
      makeEl(doc, 'option', {value: t.id, selected: t.id === layout.theme}, t.label)
    )
  )

  const grid = makeEl(doc, 'div.sb-grid', {'aria-label': '2D Slot Grid Customizer'})

  for (let i = 0; i < layout.slot_count; i++) {
    const slot = slotByIndex.get(i) ?? null
    const toolSel = makeEl(
      doc,
      'select',
      {
        'aria-label': `Slot ${i + 1} tool`,
        onchange: e => {
          const val = e.target.value
          try {
            if (!val) layoutStore.clearSlot(i)
            else {
              const found = layout.tools.find(t => t.tool_id === val)
              layoutStore.assignSlot(i, {
                tool_id: val,
                archetype_id: found?.archetype_id ?? 'omni_terminal',
                accent_color: found?.accent_color ?? '#B388FF',
                custom_label: found?.display_name ?? 'Custom Tool',
              })
            }
          } catch (err) {
            onSay?.(err.message, 4000)
          }
        },
      },
      makeEl(doc, 'option', {value: '', selected: !slot}, '(Empty slot)'),
      ...layout.tools.map(t =>
        makeEl(doc, 'option', {value: t.tool_id, selected: slot?.tool_id === t.tool_id}, t.display_name)
      )
    )

    const labelInput = makeEl(doc, 'input', {
      type: 'text',
      maxLength: 48,
      value: slot?.custom_label ?? '',
      placeholder: 'Custom label',
      disabled: !slot,
      'aria-label': `Slot ${i + 1} label`,
      onchange: e => {
        if (!slot) return
        try {
          layoutStore.assignSlot(i, {...slot, custom_label: e.target.value})
        } catch (err) {
          onSay?.(err.message, 4000)
        }
      },
    })

    const colorInput = makeEl(doc, 'input', {
      type: 'color',
      value: slot?.accent_color ?? '#B388FF',
      disabled: !slot,
      'aria-label': `Slot ${i + 1} accent color`,
      onchange: e => {
        if (!slot) return
        try {
          layoutStore.assignSlot(i, {...slot, accent_color: e.target.value})
        } catch (err) {
          onSay?.(err.message, 4000)
        }
      },
    })

    const swapTarget = (i + 1) % layout.slot_count
    const archInfo = slot ? ARCHETYPE_MAP[resolveArchetypeId(slot.archetype_id)] : null
    const actions = makeEl(
      doc,
      'div.row',
      {},
      makeEl(
        doc,
        'button',
        {
          type: 'button',
          title: `Swap with slot ${swapTarget + 1}`,
          onclick: () => layoutStore.swapSlots(i, swapTarget),
        },
        `Swap -> #${swapTarget + 1}`
      ),
      makeEl(
        doc,
        'button',
        {
          type: 'button',
          disabled: !slot,
          onclick: () => layoutStore.clearSlot(i),
        },
        'Clear'
      )
    )

    grid.append(
      makeEl(
        doc,
        'div.sb-slot',
        {'data-slot-index': String(i), '--sb-accent': slot?.accent_color ?? 'var(--line)'},
        makeEl(doc, 'strong', {}, `Slot ${i + 1}` + (archInfo ? ` (${archInfo.label})` : ' (Open)')),
        toolSel,
        makeEl(doc, 'div.row', {}, labelInput, colorInput),
        actions
      )
    )
  }

  const controls = makeEl(
    doc,
    'div.row',
    {},
    makeEl(doc, 'button.main', {type: 'button', onclick: () => onBringToLife?.()}, 'Bring to Life'),
    makeEl(
      doc,
      'button',
      {
        type: 'button',
        disabled: !layout.canUndo,
        onclick: () => {
          const ok = layoutStore.undo()
          onSay?.(ok ? 'Undid last Sandbox layout change.' : 'Nothing to undo yet.', 2600)
        },
      },
      layout.canUndo ? `Undo (${layout.undoDepth})` : 'Undo'
    ),
    makeEl(doc, 'button', {type: 'button', onclick: () => layoutStore.resetSector()}, 'Reset Sector'),
    makeEl(doc, 'button', {type: 'button', onclick: () => onExport?.(layoutStore.emitManifest())}, 'Export JSON'),
    onOpenCardDeck ? makeEl(doc, 'button', {type: 'button', onclick: () => onOpenCardDeck()}, 'Open Card Deck') : null
  )

  const focusNodes = []
  if (focusEngine) {
    const fState = focusEngine.getState()
    const goalInput = makeEl(doc, 'input', {
      type: 'text',
      maxLength: 280,
      value: fState.activeManifest?.user_intent ?? '',
      placeholder: 'e.g. family budgeting, photos, recipes',
      'aria-label': 'Focus goal',
    })
    const previewOut = makeEl(doc, 'p.quiet', {role: 'status'}, fState.activeManifest
      ? `Active focus: ${fState.promotedSectors.join(', ')}. Pending Tier 2 packages: ${fState.pendingTier2Packages.length}.`
      : 'Type a goal and click Preview Focus Plan. Nothing downloads automatically.')
    let latestPreview = null
    const applyBtn = makeEl(doc, 'button.main', {
      type: 'button',
      disabled: true,
      onclick: () => {
        if (!latestPreview) return
        const res = focusEngine.applySectorFocusTier1(latestPreview.manifest)
        previewOut.textContent = `Applied Tier 1 focus (${res.promoted.join(', ')}). ${res.pending_tier2_packages.length} optional package(s) queued for tactile Plan Review.`
        onSay?.(`Focus applied to ${res.promoted.join(', ')} (reversible with Undo Focus).`, 3600)
      },
    }, 'Apply Sector Focus (Tier 1)')
    const previewBtn = makeEl(doc, 'button', {
      type: 'button',
      onclick: () => {
        try {
          latestPreview = focusEngine.previewFocus(goalInput.value || 'family schedule and notes')
          applyBtn.disabled = false
          previewOut.textContent = `${latestPreview.tier1_summary} ${latestPreview.tier2_gate.notice}`
        } catch (err) {
          latestPreview = null
          applyBtn.disabled = true
          previewOut.textContent = err.message
        }
      },
    }, 'Preview Focus Plan')
    const undoFocusBtn = makeEl(doc, 'button', {
      type: 'button',
      disabled: !fState.canUndo,
      onclick: () => {
        const ok = focusEngine.undoRefocus()
        onSay?.(ok ? 'Undid last focus change.' : 'Nothing to undo.', 2600)
      },
    }, 'Undo Focus')
    focusNodes.push(
      makeEl(doc, 'h3', {}, 'Set My Focus (Refocusing Engine)'),
      goalInput,
      makeEl(doc, 'div.row', {}, previewBtn, applyBtn, undoFocusBtn),
      previewOut
    )
  }

  return [
    'Sandbox',
    makeEl(doc, 'p', {}, 'Arrange tools in anchored 2D slots so every layout is collision-free, then click Bring to Life.'),
    makeEl(doc, 'h3', {}, 'Visual Render Tier'),
    buildTierControls({doc, governor, onSay}),
    makeEl(doc, 'h3', {}, 'Sector & Style'),
    makeEl(doc, 'div.row', {}, sectorSelect, themeSelect),
    makeEl(doc, 'h3', {}, '2D Slot Grid'),
    grid,
    controls,
    ...focusNodes,
  ]
}
