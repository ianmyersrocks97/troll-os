// Live Playwright E2E integration for Focus 13 Genesis UI panels in real Chrome against
// the loopback HIVE Coordinator: exercises Files & Archives, Office & PDF Studio,
// Encrypted Mail & Calendar (R2 offline-first, including live vault unlock/lock, .ics import/export,
// consented minutes), and Utilities/QR/Chronometer/RAM Clipboard with strict assertions on real
// rendered responses, zero page/console errors, and HTTP 200 across all exercised /api/f13/* routes.
import { after, before, test } from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { closeSync, mkdirSync, mkdtempSync, openSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { cityRequire } from '../grid05a/build.mjs'

const REPO_ROOT = resolve(import.meta.dirname, '../../..')
const DBOS_PYTHON = 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'

async function startCoordinator(stateDir, token, readyName = 'ready-focus13.json') {
  mkdirSync(stateDir, { recursive: true })
  const logPath = join(stateDir, 'coordinator.log')
  const readyFile = join(stateDir, readyName)
  try { rmSync(readyFile, { force: true }) } catch {}
  const logFd = openSync(logPath, 'a')
  const child = spawn(
    DBOS_PYTHON,
    [
      '-B', '-m', 'scaffold.coordinator.server',
      '--state-dir', stateDir,
      '--host', '127.0.0.1',
      '--port', '0',
      '--token', token,
      '--ready-file', readyFile,
      '--no-dbos',
    ],
    { cwd: REPO_ROOT, env: { ...process.env }, stdio: ['ignore', logFd, logFd] },
  )
  closeSync(logFd)

  const deadline = Date.now() + 60000
  while (Date.now() < deadline) {
    if (child.exitCode !== null) {
      throw Error(`Coordinator exited early (${child.exitCode}):\n${readFileSync(logPath, 'utf8')}`)
    }
    try {
      const info = JSON.parse(readFileSync(readyFile, 'utf8'))
      if (info.baseUrl) {
        const res = await fetch(info.baseUrl + '/api/health', { headers: { 'X-HG-Token': token } })
        if (res.ok) return { child, baseUrl: info.baseUrl, launchUrl: info.launchUrl, token }
      }
    } catch {}
    await new Promise((r) => setTimeout(r, 120))
  }
  child.kill('SIGKILL')
  throw Error('Coordinator timed out waiting for ready-file:\n' + readFileSync(logPath, 'utf8'))
}

async function stopCoordinator(srv) {
  if (!srv?.child) return
  if (srv.child.exitCode === null) {
    await new Promise((resolveExit) => {
      srv.child.once('exit', () => resolveExit())
      srv.child.kill('SIGTERM')
      setTimeout(() => {
        if (srv.child.exitCode === null) srv.child.kill('SIGKILL')
        resolveExit()
      }, 4000)
    })
  }
}

async function rmDirRetry(dir) {
  for (let i = 0; i < 8; i++) {
    try { rmSync(dir, { recursive: true, force: true }); return } catch { await new Promise((r) => setTimeout(r, 150)) }
  }
}

let browser
before(async () => {
  browser = await cityRequire('playwright').chromium.launch({
    channel: 'chrome',
    args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions'],
  })
})
after(async () => { await browser?.close() })

test('Focus 13 Live Browser E2E: Full UI-to-API Roundtrip Across Files, Office, Encrypted Comms & Utils', async (t) => {
  const workDir = mkdtempSync(join(tmpdir(), 'hg-focus13-e2e-'))
  const stateDir = join(workDir, 'state')
  const f13Ws = join(stateDir, 'f13_workspace')
  mkdirSync(join(f13Ws, 'sync_src'), { recursive: true })
  mkdirSync(join(f13Ws, 'sync_dst'), { recursive: true })
  writeFileSync(join(f13Ws, 'sample.txt'), 'focus 13 live browser fixture\n', 'utf8')
  writeFileSync(join(f13Ws, 'sync_src', 'a.txt'), 'alpha sync content\n', 'utf8')

  const token = 'f13-secret-' + createHash('sha256').update(workDir).digest('hex').slice(0, 16)
  const srv = await startCoordinator(stateDir, token)
  t.after(async () => {
    await stopCoordinator(srv)
    await rmDirRetry(workDir)
  })

  const ctx = await browser.newContext({ viewport: { width: 1180, height: 820 } })
  t.after(async () => { await ctx.close() })
  const page = await ctx.newPage()
  page.setDefaultTimeout(35000)

  const pageErrors = []
  const failedApiResponses = []
  const okApiPaths = new Set()

  page.on('pageerror', (e) => pageErrors.push('pageerror: ' + e.message))
  page.on('console', (m) => { if (m.type() === 'error') pageErrors.push('console: ' + m.text()) })
  page.on('response', (res) => {
    const url = res.url()
    if (!url.includes('/api/f13/')) return
    const path = new URL(url).pathname
    if (res.status() === 200) okApiPaths.add(path)
    else failedApiResponses.push(`${res.status()} ${path}`)
  })

  await page.goto(srv.launchUrl)
  await page.waitForSelector('body[data-ready="true"]')

  // 1. Files panel: browse, checksum, duplicates, perceptual dedupe, archive, dry-run rename, dry-run sync, backup status
  await page.fill('#command', 'files')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgF13FilesBrowseBtn')
  await page.fill('#hgF13FilesPathInput', '.')
  await page.click('#hgF13FilesBrowseBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13FilesOut')?.textContent || '').includes('sample.txt'))
  await page.click('#hgF13FilesDupesBtn')
  await page.click('#hgF13FilesPerceptualBtn')
  await page.click('#hgF13FilesRenameBtn')
  await page.fill('#hgF13FilesPathInput', 'sample.txt')
  await page.click('#hgF13FilesChecksumBtn')
  await page.click('#hgF13FilesArchiveBtn')
  await page.fill('#hgF13FilesPathInput', 'sync_src')
  await page.fill('#hgF13FilesSyncDestInput', 'sync_dst')
  await page.click('#hgF13FilesSyncBtn')
  await page.click('#hgF13FilesBackupBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13FilesBackupOut')?.textContent || '').includes('restic-'))

  // 2. Office panel: create DOCX + read DOCX verifying real text + markdown->DOCX + mail-merge + create/inspect PDF
  await page.fill('#command', 'office')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgF13OfficeDocxCreateBtn')
  await page.fill('#hgF13OfficePathInput', 'live-brief.docx')
  await page.fill('#hgF13OfficeContentInput', 'Verified E2E Paragraph 9481')
  await page.click('#hgF13OfficeDocxCreateBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13OfficeOut')?.textContent || '').includes('DOCX Created'))
  await page.click('#hgF13OfficeDocxReadBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13OfficeOut')?.textContent || '').includes('Verified E2E Paragraph 9481'))
  await page.fill('#hgF13OfficePathInput', 'from-md.docx')
  await page.click('#hgF13OfficeMdDocxBtn')
  await page.fill('#hgF13OfficeTemplateInput', 'Hello {{name}}')
  await page.click('#hgF13OfficeMailMergeBtn')
  await page.fill('#hgF13OfficePathInput', 'live-report.pdf')
  await page.click('#hgF13OfficePdfCreateBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13OfficeOut')?.textContent || '').includes('PDF Created'))
  await page.click('#hgF13OfficePdfInspectBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13OfficeOut')?.textContent || '').includes('Pages: 1'))

  // 3. Comms panel: R2 notice, vault status, unlock vault, mail search, contacts filter, calendar, .ics import/export, consented minutes, lock vault
  await page.fill('#command', 'comms')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgF13CommsVaultUnlockBtn')
  await page.click('#hgF13CommsVaultStatusBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13CommsStatus')?.textContent || '').includes('vault status checked'))
  await page.waitForFunction(() => (document.getElementById('hgF13CommsOfflineNotice')?.textContent || '').includes('off by default (R2)'))
  await page.fill('#hgF13CommsPassphraseInput', 'e2e-focus13-vault-passphrase')
  await page.click('#hgF13CommsVaultUnlockBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13CommsVaultOut')?.textContent || '').includes('unlocked'))
  await page.click('#hgF13CommsMailGroupBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13CommsStatus')?.textContent || '').includes('Offline mail threads'))
  await page.fill('#hgF13CommsContactNameInput', 'Alex')
  await page.click('#hgF13CommsContactsBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13CommsStatus')?.textContent || '').includes('Local contacts loaded'))
  await page.click('#hgF13CommsIcsImportBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13CommsStatus')?.textContent || '').includes('.ics calendar imported'))
  await page.click('#hgF13CommsCalendarBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13CommsStatus')?.textContent || '').includes('Local calendar loaded'))
  await page.click('#hgF13CommsIcsExportBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13CommsCalendarOut')?.textContent || '').includes('Events: 1'))
  await page.fill('#hgF13CommsAgendaInput', 'Sprint Review')
  await page.click('#hgF13CommsMinutesBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13CommsCalendarOut')?.textContent || '').includes('Sprint Review'))
  await page.click('#hgF13CommsVaultLockBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13CommsVaultOut')?.textContent || '').includes('locked'))

  // 4. Utils panel: calc, units, timezone, date-diff, currency, QR SVG, chronometer, RAM clipboard toggle/push/clear
  await page.fill('#command', 'utils')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgF13UtilsCalcBtn')
  await page.click('#hgF13UtilsCalcBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13UtilsCalcOut')?.textContent || '').includes('14'))
  await page.click('#hgF13UtilsUnitBtn')
  await page.click('#hgF13UtilsTzBtn')
  await page.click('#hgF13UtilsDateBtn')
  await page.click('#hgF13UtilsCurrBtn')
  await page.click('#hgF13UtilsQrBtn')
  await page.click('#hgF13UtilsChronCreateBtn')
  await page.click('#hgF13UtilsClipToggleBtn')
  await page.fill('#hgF13UtilsClipPushInput', 'ephemeral ram snippet')
  await page.click('#hgF13UtilsClipPushBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13UtilsClipOut')?.textContent || '').includes('ephemeral ram snippet'))
  await page.click('#hgF13UtilsClipClearBtn')
  await page.waitForFunction(() => (document.getElementById('hgF13UtilsStatus')?.textContent || '').toLowerCase().includes('cleared'))

  assert.deepEqual(pageErrors, [], 'unexpected browser errors: ' + pageErrors.join('; '))
  assert.deepEqual(failedApiResponses, [], 'unexpected non-200 /api/f13/* responses: ' + failedApiResponses.join('; '))

  for (const expectedPath of [
    '/api/f13/files/browse',
    '/api/f13/files/checksum',
    '/api/f13/files/duplicates',
    '/api/f13/files/perceptual-duplicates',
    '/api/f13/files/zip/create',
    '/api/f13/files/rename/plan',
    '/api/f13/files/sync/plan',
    '/api/f13/files/status',
    '/api/f13/office/docx/create',
    '/api/f13/office/docx/read',
    '/api/f13/office/docx/from-markdown',
    '/api/f13/office/mail-merge',
    '/api/f13/office/pdf/create',
    '/api/f13/office/pdf/inspect',
    '/api/f13/comms/status',
    '/api/f13/comms/vault/unlock',
    '/api/f13/comms/mail/search',
    '/api/f13/comms/contacts',
    '/api/f13/comms/calendar/import-ics',
    '/api/f13/comms/calendar/events',
    '/api/f13/comms/calendar/export-ics',
    '/api/f13/comms/meetings/minutes',
    '/api/f13/comms/vault/lock',
    '/api/f13/utils/calc',
    '/api/f13/utils/units',
    '/api/f13/utils/timezone',
    '/api/f13/utils/date-diff',
    '/api/f13/utils/currency',
    '/api/f13/utils/qr',
    '/api/f13/utils/chronometer/create',
    '/api/f13/utils/clipboard/toggle',
    '/api/f13/utils/clipboard/push',
    '/api/f13/utils/clipboard/clear',
  ]) {
    assert.ok(okApiPaths.has(expectedPath), `expected live HTTP 200 on ${expectedPath}`)
  }
})
