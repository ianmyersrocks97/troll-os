// Intro Cinematic presented by the existing Trollie (`genie`) mascot handle.
// Styled after MOM Inc. Committee letterhead (CommitteeHud.cs):
// Paper #f5f4ed, Ink #172138, Violet #5c388f, Lilac #d1bdff, Faint #454d5c.
// 3 beats: (0) Welcome, (1) Solo Roguelite Rules, (2) Exact 3D Hanging ID Card -> Begin Solo Run.

import {createHauntBadgeViewer} from './haunt-badge-view.js'
import {INTRO_STORAGE_KEY} from './roguelite-director.js'

function hasSeenIntro(storage = globalThis.localStorage) {
  try { return storage?.getItem(INTRO_STORAGE_KEY) === '1' } catch { return false }
}

function markIntroSeen(storage = globalThis.localStorage) {
  try { storage?.setItem(INTRO_STORAGE_KEY, '1') } catch { /* ignore */ }
}

function el(tag, className, text) {
  const n = document.createElement(tag)
  if (className) n.className = className
  if (text !== undefined) n.textContent = text
  return n
}

export function createTrolleyCinematic({
  host = document.body,
  genie = null,
  imports,
  director,
  storage = globalThis.localStorage,
  onBeginRun,
  onExit,
  onCardChange,
} = {}) {
  let overlay = null
  let badgeViewer = null
  let beat = 0
  let open = false
  let keyHandler = null
  let beatNodes = null

  let paused = false

  function speakTrollie(line) {
    try {
      genie?.react?.('quip', {line})
    } catch { /* ignore */ }
  }

  function close() {
    if (!open) return
    open = false
    if (keyHandler) {
      removeEventListener('keydown', keyHandler, true)
      keyHandler = null
    }
    badgeViewer?.dispose()
    badgeViewer = null
    overlay?.remove()
    overlay = null
    beatNodes = null
  }

  function finish(skip = false) {
    markIntroSeen(storage)
    const chosenCard = director?.card
    close()
    onBeginRun?.({skipped: skip, card: chosenCard})
  }

  function renderBeat(nextBeat) {
    beat = Math.max(0, Math.min(2, nextBeat))
    if (!beatNodes) return
    const {stepLabel, heading, body, badgeHost, prevBtn, nextBtn, beginBtn, pips} = beatNodes
    pips.forEach((p, i) => p.setAttribute('aria-current', i === beat ? 'step' : 'false'))
    prevBtn.hidden = beat === 0
    nextBtn.hidden = beat === 2
    beginBtn.hidden = beat !== 2

    if (beat === 0) {
      stepLabel.textContent = 'MEMORANDUM 01 OF 03  |  WELCOME'
      heading.textContent = 'Welcome to the Horror Haunt Basement'
      body.replaceChildren(
        el('p', 'hh-cine-lead', 'Trollie here! You stepped straight under your starter home into the official non-AR Horror Haunt Basement.'),
        el('p', '', 'Every monster, ability, belief shout, profession power, bag item, shader preset, and ID card is imported 1:1 from Horror Haunt with zero edits.'),
        el('p', '', 'No phone tracking, no physical room scan, and no waiting on friends: just standard keyboard and mouse play inside a repeatable basement set.'),
      )
      badgeHost.hidden = true
      badgeViewer?.dispose()
      badgeViewer = null
      speakTrollie('Down the hatch! Welcome to the Horror Haunt Basement.')
    } else if (beat === 1) {
      stepLabel.textContent = 'MEMORANDUM 02 OF 03  |  SOLO ROGUELITE RULES'
      heading.textContent = 'How Your Solo Run Works'
      const list = el('ul', 'hh-cine-rules')
      const items = [
        'Each run pulls from all 34 unaltered Horror Haunt encounters (with virtual backup seats only for multi-player boss rules).',
        'Use WASD to move between the 7 room nodes, mouse to look, LMB to strike, Space to sidestep, E to search cabinets or interact, Q for your Belief Shout, and R for your Profession Power.',
        'Clear Rounds 1 to 3 and spend earned coins in the Breather Shop between rounds. Your coins, XP, and Belief Rank persist across basement runs.',
        'Press F8 anytime for the Visual Playtest Lab (all 18 HauntStyle presets, KidMode, Grain, any of 34 haunts, and instant Reset). Press ALL-STOP to freeze everything immediately.',
      ]
      for (const text of items) list.append(el('li', '', text))
      body.replaceChildren(list)
      badgeHost.hidden = true
      badgeViewer?.dispose()
      badgeViewer = null
      speakTrollie('Three rounds, breather shop, full visual lab, and ALL-STOP whenever you need it.')
    } else {
      stepLabel.textContent = 'MEMORANDUM 03 OF 03  |  CREDENTIAL ISSUED'
      heading.textContent = 'Your Official Horror Haunt ID Card'
      const st = director?.getState?.()
      const headNum = ((Number.isInteger(st?.card?.headIndex) ? st.card.headIndex : 0) % 67 + 67) % 67 + 1
      const idStr = `ID NO. #${String(headNum).padStart(3, '0')}`
      body.replaceChildren(
        el('p', 'hh-cine-meta', `${st?.card?.name || 'Hunter'} (${idStr})  |  ${st?.professionName || st?.card?.professionId || 'Profession'}  |  ${st?.beliefName || st?.card?.beliefId || 'Belief'}  |  Drag to swing, swipe or Space to flip`),
      )
      badgeHost.hidden = false
      if (!badgeViewer) {
        badgeViewer = createHauntBadgeViewer({
          container: badgeHost,
          imports,
          card: director?.card,
          showControls: true,
          onCardChange: next => {
            director?.setCard?.(next)
            onCardChange?.(next)
          },
        })
      } else {
        badgeViewer.resize()
      }
      speakTrollie('Here is your official hanging ID card. Ready to clock in?')
    }
  }

  function show({replay = false} = {}) {
    close()
    open = true
    const seen = hasSeenIntro(storage)

    overlay = el('div', 'hh-cine-overlay')
    overlay.setAttribute('role', 'dialog')
    overlay.setAttribute('aria-modal', 'true')
    overlay.setAttribute('aria-label', 'Trollie Basement Briefing')

    const sheet = el('div', 'hh-cine-sheet')
    const header = el('div', 'hh-cine-header')
    header.append(
      el('div', 'hh-cine-seal', 'MOM INC.  |  BASEMENT COMMITTEE BRIEFING'),
      el('div', 'hh-cine-badge-tag', 'PRESENTED BY TROLLIE'),
    )

    // Repeat visit fast-start bar when not explicitly replaying
    if (seen && !replay) {
      const fastCard = el('div', 'hh-cine-fast')
      fastCard.append(
        el('h2', 'hh-cine-title', 'Horror Haunt Basement Ready'),
        el('p', 'hh-cine-lead', 'Welcome back. Jump straight into your next solo roguelite run, or replay Trollie’s briefing and inspect your 3D ID card.'),
      )
      const actions = el('div', 'hh-cine-actions')
      const startNow = el('button', 'hh-btn hh-btn-primary', 'Start Solo Run')
      startNow.type = 'button'
      startNow.onclick = () => finish(false)
      const replayBtn = el('button', 'hh-btn', 'Replay Intro')
      replayBtn.type = 'button'
      replayBtn.onclick = () => show({replay: true})
      const backBtn = el('button', 'hh-btn', 'Exit to Home')
      backBtn.type = 'button'
      backBtn.onclick = () => { close(); onExit?.() }
      actions.append(startNow, replayBtn, backBtn)
      sheet.append(header, fastCard, actions)
      overlay.append(sheet)
      host.append(overlay)
      speakTrollie('Welcome back! Straight to the run, or want the full briefing again?')
      keyHandler = e => {
        if (e.code === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); onExit?.() }
        else if (e.code === 'Enter') {
          if (e.target && /^(BUTTON|INPUT|SELECT|TEXTAREA|A)$/.test(e.target.tagName)) return
          e.preventDefault(); e.stopPropagation(); finish(false)
        }
      }
      addEventListener('keydown', keyHandler, true)
      startNow.focus()
      return
    }

    const stepLabel = el('div', 'hh-cine-step')
    const heading = el('h2', 'hh-cine-title')
    const body = el('div', 'hh-cine-body')
    const badgeHost = el('div', 'hh-cine-badge-host')
    badgeHost.hidden = true

    const pipsWrap = el('div', 'hh-cine-pips')
    const pips = [0, 1, 2].map(i => {
      const p = el('span', 'hh-cine-pip')
      p.setAttribute('aria-label', `Step ${i + 1}`)
      pipsWrap.append(p)
      return p
    })

    const actions = el('div', 'hh-cine-actions')
    const skipBtn = el('button', 'hh-btn', 'Skip Intro (Esc)')
    skipBtn.type = 'button'
    skipBtn.onclick = () => finish(true)
    const prevBtn = el('button', 'hh-btn', 'Back')
    prevBtn.type = 'button'
    prevBtn.onclick = () => renderBeat(beat - 1)
    const nextBtn = el('button', 'hh-btn hh-btn-primary', 'Next')
    nextBtn.type = 'button'
    nextBtn.onclick = () => renderBeat(beat + 1)
    const beginBtn = el('button', 'hh-btn hh-btn-primary', 'Begin Solo Run')
    beginBtn.type = 'button'
    beginBtn.onclick = () => finish(false)
    actions.append(skipBtn, prevBtn, nextBtn, beginBtn)

    sheet.append(header, pipsWrap, stepLabel, heading, body, badgeHost, actions)
    overlay.append(sheet)
    host.append(overlay)

    beatNodes = {stepLabel, heading, body, badgeHost, prevBtn, nextBtn, beginBtn, pips}
    renderBeat(0)

    keyHandler = e => {
      if (e.code === 'Escape') { e.preventDefault(); e.stopPropagation(); finish(true) }
      else if (e.code === 'Enter') {
        if (e.target && /^(BUTTON|INPUT|SELECT|TEXTAREA|A)$/.test(e.target.tagName)) return
        e.preventDefault(); e.stopPropagation()
        if (beat < 2) renderBeat(beat + 1)
        else finish(false)
      } else if (e.code === 'ArrowRight') {
        e.preventDefault()
        if (beat < 2) renderBeat(beat + 1)
      } else if (e.code === 'ArrowLeft') {
        e.preventDefault()
        if (beat > 0) renderBeat(beat - 1)
      }
    }
    addEventListener('keydown', keyHandler, true)
    nextBtn.focus()
  }

  return {
    get isOpen() { return open },
    get beat() { return beat },
    get paused() { return paused },
    getBadgeViewer: () => badgeViewer,
    setPaused(on) { paused = Boolean(on); badgeViewer?.setPaused?.(paused) },
    hasSeen: () => hasSeenIntro(storage),
    show,
    replay: () => show({replay: true}),
    close,
    dispose: close,
  }
}
