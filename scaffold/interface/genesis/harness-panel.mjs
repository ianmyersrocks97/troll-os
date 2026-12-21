// Charter: 1A-5B, M1-M7, X51, HV4-09 (HANDSFREE_LEVEL = H0, read-only).
// Sovereign Harness panel: safeguard telemetry + tamper-evident verification beside the loopback seat.
// Pure browser ES module importing ONLY from './controls.mjs'. Offline-first on file://: with no live
// Coordinator it shows clearly labelled demo data (never a real result). Zero timers, zero HTML sinks.
import { el, p, h, row, button, say } from './controls.mjs'

const POLICY = 'The harness audits model replies (refusal, sticky fallback, model mismatch) and verifies agent work against a frozen snapshot. It extends the loopback seat: its gateway listens on 127.0.0.1:8787 only, falls back to llama-swap on 127.0.0.1:8080, and keeps paid providers parked ($0). LiteLLM :4000 stays retired.'
const DEMO_NOTE = 'Demo data: the loopback Coordinator is not connected, so nothing below is a real result.'
const WATCHED = [['refusal', 'Refusal'], ['sticky_fallback', 'Sticky fallback'], ['model_mismatch', 'Model mismatch']]
const RECENT_MAX = 5

export const HARNESS_DEMO = Object.freeze({
  schema: 'hive.sovereign_harness.status/v1',
  source: 'demo',
  paid_usd: 0,
  profile: { listen: '127.0.0.1:8787', local_fallback: '127.0.0.1:8080', local_fallback_model: 'local-second', remote_egress: false },
  gateway: { status: 'ok', url: '127.0.0.1:8787', routes: ['/v1/chat/completions', '/v1/messages'], fallback_upstream: 'llama_swap', remote_egress: false },
  audit: {
    status: 'ALERT', records: 12, counts: { refusal: 1, sticky_fallback: 1, model_mismatch: 1 },
    recent: [
      { ts: 'demo-2', route: '/v1/messages', findings: ['sticky_fallback', 'model_mismatch'], request_model: 'claude-opus-4-7', response_model: 'claude-sonnet-4-6', local_fallback: null },
      { ts: 'demo-1', route: '/v1/messages', findings: ['refusal', 'upstream_error'], request_model: 'claude-opus-4-7', response_model: null, local_fallback: 'llama_swap' },
    ],
  },
  verifier: { status: 'NOT_RUN', reason: 'offline: the verifier has not been run here (demo data, not a result)' },
})

function textNode(tag, text, attr = {}) {
  const node = el(tag, attr)
  node.textContent = String(text ?? '')
  return node
}

function getClient(api) {
  return api?.coordinator ?? api?.client ?? null
}

function isLive(api) {
  const c = getClient(api)
  if (!c) return false
  return typeof c.isLive === 'function' ? !!c.isLive() : true
}

function statusMethod(api) {
  const c = getClient(api)
  return c && typeof c.sovereignHarnessStatus === 'function' ? c.sovereignHarnessStatus.bind(c) : null
}

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {})
const list = (v) => (Array.isArray(v) ? v : [])
const count = (v) => (Number.isInteger(v) && v >= 0 ? v : 0)

// Only the exact strings below are shown as verdicts; anything else is NOT_RUN (never a fabricated pass).
export function verifierVerdict(v) {
  const s = obj(v).status
  return s === 'PASS' || s === 'FAIL' ? s : 'NOT_RUN'
}

export function gatewayVerdict(g) {
  const s = obj(g).status
  return s === 'ok' || s === 'unreachable' || s === 'error' ? s : 'unknown'
}

function frame(id, attrs, title, lines) {
  return el('div', { id, className: 'hold-frame', ...attrs },
    textNode('strong', title),
    ...lines.map((ln) => textNode('p', ln, { className: 'quiet' })))
}

function gatewayFrame(status, demo) {
  const g = obj(status.gateway)
  const prof = obj(status.profile)
  const verdict = gatewayVerdict(g)
  const lines = []
  if (g.url) lines.push('Listens on: ' + String(g.url))
  if (list(g.routes).length) lines.push('Routes: ' + list(g.routes).map(String).join(', '))
  const fb = prof.local_fallback ?? g.fallback_upstream
  if (fb) lines.push('Local fallback: ' + String(fb) + (prof.local_fallback_model ? ' (' + String(prof.local_fallback_model) + ')' : ''))
  const egress = g.remote_egress ?? prof.remote_egress
  if (egress === false) lines.push('Paid / remote providers: parked (no remote call is made)')
  else if (egress === true) lines.push('Paid / remote providers: ENABLED (check the profile)')
  if (g.detail) lines.push('Detail: ' + String(g.detail))
  if (verdict === 'unreachable') lines.push('The harness gateway is optional; llama-swap and Strata keep serving without it.')
  return frame('hgHarnessGateway', { 'data-gateway-status': verdict },
    'Gateway health · ' + verdict + (demo ? ' (demo)' : ''), lines)
}

function auditFrame(status, demo) {
  const a = obj(status.audit)
  const counts = obj(a.counts)
  const lines = WATCHED.map(([key, label]) => label + ': ' + count(counts[key]))
  if (Number.isInteger(a.records)) lines.push('Records read: ' + a.records)
  if (a.status === 'NOT_RUN') lines.push(String(a.reason || 'No harness telemetry yet.'))
  for (const r of list(a.recent).slice(0, RECENT_MAX)) {
    const rr = obj(r)
    const models = rr.request_model || rr.response_model
      ? ' · ' + String(rr.request_model ?? '?') + ' → ' + String(rr.response_model ?? '?') : ''
    const fb = rr.local_fallback ? ' · served by ' + String(rr.local_fallback) : ''
    lines.push(String(rr.route ?? 'route?') + ': ' + list(rr.findings).map(String).join(', ') + models + fb)
  }
  const flagged = WATCHED.some(([key]) => count(counts[key]) > 0)
  const verdict = a.status === 'NOT_RUN' ? 'NOT_RUN' : flagged ? 'findings' : 'clean'
  return frame('hgHarnessAudit', { 'data-audit-status': verdict },
    'Last audit findings · ' + verdict + (demo ? ' (demo)' : ''), lines)
}

function verifierFrame(status, demo) {
  const v = obj(status.verifier)
  // offline/demo data can never render a verdict: always NOT_RUN
  const verdict = demo ? 'NOT_RUN' : verifierVerdict(v)
  const lines = []
  if (verdict === 'FAIL' && list(v.failed_checks).length) lines.push('Failed checks: ' + list(v.failed_checks).map(String).join(', '))
  if (Number.isInteger(v.checks)) lines.push('Checks run: ' + v.checks)
  if (Number.isInteger(v.junit_executed)) lines.push('Tests executed (JUnit): ' + v.junit_executed)
  if (v.head) lines.push('HEAD: ' + String(v.head).slice(0, 12))
  if (v.verified_at) lines.push('Verified at: ' + String(v.verified_at))
  if (verdict === 'NOT_RUN') lines.push(String(v.reason || 'No verifier receipt yet.'))
  else if (v.reason) lines.push('Reason: ' + String(v.reason))
  return frame('hgHarnessVerifier', { 'data-verifier-status': verdict },
    'Frozen-snapshot verifier · ' + verdict + (demo ? ' (demo)' : ''), lines)
}

export function createHarnessPanel(api = {}) {
  const section = el('section', { id: 'hg-harness', 'data-harness-panel': 'status', 'aria-label': 'Sovereign Harness status' })
  const notice = el('div', { id: 'hgHarnessNotice', className: 'hold-frame' },
    textNode('strong', 'Harness policy'), textNode('p', POLICY, { className: 'quiet' }))
  const sourceEl = textNode('p', '', { id: 'hgHarnessSource', className: 'quiet', 'aria-live': 'polite' })
  const out = el('div', { id: 'hgHarnessOut', 'aria-live': 'polite' })

  function render(status, source) {
    const demo = source !== 'live'
    sourceEl.setAttribute('data-source', demo ? 'demo' : 'live')
    sourceEl.textContent = demo ? DEMO_NOTE + (source && source !== 'demo' ? ' (' + source + ')' : '') : 'Live · loopback Coordinator · paid_usd 0'
    out.replaceChildren(gatewayFrame(status, demo), auditFrame(status, demo), verifierFrame(status, demo))
  }

  async function refresh() {
    const fn = statusMethod(api)
    if (!(isLive(api) && fn)) {
      render(HARNESS_DEMO, 'demo')
      say('Sovereign Harness: showing demo data (Coordinator offline).')
      return
    }
    try {
      const res = await fn()
      if (!res || typeof res !== 'object') throw new Error('empty harness status')
      render(res, 'live')
      say('Sovereign Harness status refreshed.')
    } catch (e) {
      render(HARNESS_DEMO, 'Coordinator call failed: ' + String(e?.message ?? e).slice(0, 160))
      say('Sovereign Harness: Coordinator call failed; showing demo data.')
    }
  }

  const refreshBtn = button('Refresh harness status', refresh, 'primary')
  refreshBtn.id = 'hgHarnessRefresh'

  if (isLive(api) && statusMethod(api)) {
    sourceEl.setAttribute('data-source', 'live')
    sourceEl.textContent = 'Live Coordinator attached. Press Refresh to read the harness status.'
    out.replaceChildren(textNode('p', 'Not loaded yet.', { className: 'quiet' }))
  } else {
    render(HARNESS_DEMO, 'demo')
  }

  function panel() {
    section.replaceChildren(
      h('Sovereign Harness'),
      p('Gateway health, last audit findings and the frozen-snapshot verifier result, read-only.', 'quiet'),
      notice,
      row(refreshBtn),
      sourceEl,
      out
    )
    return [section]
  }

  return { panel, refresh }
}
