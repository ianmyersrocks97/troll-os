// Charter: 1A-5B, M1-M7, B1, B7, B21, R2, X51 (HANDSFREE_LEVEL = H3).
// Focus 13 — Local Files & Archives, Offline Office & Signing Studio,
// Encrypted Local Communications & Calendar (R2), and Offline Utilities,
// Pure-Python QR Preview, Isolated Focus Chronometer & RAM-Only Clipboard History.
// Pure browser ES module importing ONLY from './controls.mjs'.
// Offline-first on file://; zero remote assets, zero raw HTML injection, calm plain-text copy.
import { el, p, h, row, button, input, say } from './controls.mjs'

const OFFLINE = 'Offline on this device — coordinator unavailable.'
const FILES_DRY_RUN_NOTICE = 'Workspace-confined file tools — batch rename and folder sync default to non-destructive dry-run preview.'
const OFFICE_LOCAL_NOTICE = 'Local offline document studio — DOCX, PDF, OCR sidecars, and Ed25519 signatures stay on this device.'
const COMMS_OFFLINE_NOTICE = 'Email accounts and remote sync are off by default (R2) — local encrypted vault and offline drafts only; nothing is sent.'
const UTILS_OFFLINE_NOTICE = 'Offline utilities only — currency conversion uses user-supplied rates and QR preview runs locally with strict CSP.'
const CLIPBOARD_RAM_NOTICE = 'RAM-only clipboard history is off by default — never written to disk and excludes password-manager hints.'

function textNode(tag, text, attr = {}) {
  const node = el(tag, attr)
  node.textContent = String(text ?? '')
  return node
}

function attachFieldId(labelNode, id, opts = {}) {
  const kids = labelNode?._children ?? labelNode?.children ?? []
  let field = null
  for (let i = 0; i < kids.length; i++) {
    if (kids[i]?.tagName === 'INPUT') { field = kids[i]; break }
  }
  if (!field && typeof labelNode?.querySelector === 'function') {
    field = labelNode.querySelector('input')
  }
  if (field) {
    field.id = id
    if (opts.placeholder) field.placeholder = opts.placeholder
    if (opts.type) field.type = opts.type
  }
  return field
}

function getClient(opts) {
  return opts?.coordinator ?? opts?.client ?? null
}

function isClientLive(opts) {
  const c = getClient(opts)
  if (!c) return false
  return typeof c.isLive === 'function' ? !!c.isLive() : true
}

function resolveMethod(client, ...names) {
  if (!client || typeof client !== 'object') return null
  for (const name of names) {
    if (typeof client[name] === 'function') return client[name].bind(client)
  }
  return null
}

function notify(opts, msg) {
  const text = String(msg ?? '')
  if (typeof opts?.onStatus === 'function') opts.onStatus(text)
  say(text)
}

function shortHash(sha) {
  const s = String(sha ?? '').trim()
  if (!s) return 'none'
  return s.length > 12 ? s.slice(0, 12) : s
}

function renderMatrixAscii(matrix) {
  if (!Array.isArray(matrix) || !matrix.length) return ''
  const lines = []
  for (let r = 0; r < matrix.length; r++) {
    const rowVals = Array.isArray(matrix[r]) ? matrix[r] : []
    let line = ''
    for (let c = 0; c < rowVals.length; c++) {
      line += rowVals[c] ? '##' : '  '
    }
    lines.push(line)
  }
  return lines.join('\n')
}

// ---- Panel 1: Files, Duplicates, Archives, Dry-Run Rename/Sync & Backup Status ---------------------------

export function renderFilesPanel(opts = {}) {
  const section = el('section', {
    id: 'f13-files',
    'aria-label': 'Local Files, Archives, Dry-Run Operations and Backup Status',
  })

  const policyNotice = el('div', { id: 'hgF13FilesNotice', className: 'hold-frame' },
    textNode('strong', 'Confined Workspace Safety'),
    textNode('p', FILES_DRY_RUN_NOTICE, { className: 'quiet' }))

  const statusEl = el('div', { id: 'hgF13FilesStatus', 'aria-live': 'polite' })
  const outEl = el('div', { id: 'hgF13FilesOut', 'aria-live': 'polite' })
  const backupOut = el('div', { id: 'hgF13FilesBackupOut', 'aria-live': 'polite' })

  let pathDraft = ''
  const pathRow = input('Workspace path', '', (v) => { pathDraft = v }, 240)
  const pathInput = attachFieldId(pathRow, 'hgF13FilesPathInput', { placeholder: 'e.g. notes or report.txt' })

  let archiveOutDraft = 'bundle.zip'
  const archiveRow = input('Archive output path', 'bundle.zip', (v) => { archiveOutDraft = v }, 160)
  const archiveInput = attachFieldId(archiveRow, 'hgF13FilesArchiveOutInput', { placeholder: 'e.g. bundle.zip or bundle.tar.gz' })

  let prefixDraft = 'arch_'
  const prefixRow = input('Dry-run rename prefix', 'arch_', (v) => { prefixDraft = v }, 64)
  const prefixInput = attachFieldId(prefixRow, 'hgF13FilesRenamePrefixInput', { placeholder: 'e.g. arch_' })

  let syncDestDraft = 'mirror'
  const syncDestRow = input('Dry-run sync target', 'mirror', (v) => { syncDestDraft = v }, 160)
  const syncDestInput = attachFieldId(syncDestRow, 'hgF13FilesSyncDestInput', { placeholder: 'e.g. mirror' })

  function renderResult(title, lines, note = '') {
    if (note) {
      outEl.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of file results.', { className: 'quiet' })
      )
      return
    }
    const kids = [
      el('div', { className: 'hold-frame' },
        textNode('strong', title),
        ...lines.map((lineText) => textNode('p', lineText, { className: 'quiet' }))),
      textNode('p', 'End of file results.', { className: 'quiet' }),
    ]
    outEl.replaceChildren(...kids)
  }

  function renderBackup(res, note = '') {
    if (note) {
      backupOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of backup status.', { className: 'quiet' })
      )
      return
    }
    const resticInfo = res?.restic && typeof res.restic === 'object' ? res.restic : null
    const smartInfo = res?.smart && typeof res.smart === 'object' ? res.smart : null
    const state = String(
      res?.status ??
      (resticInfo ? (resticInfo.installed ? 'restic-ready' : 'restic-unavailable') : (res?.healthy === true ? 'healthy' : 'idle'))
    )
    const lastRun = String(res?.last_backup_at ?? res?.last_run ?? (smartInfo?.status ? 'SMART: ' + String(smartInfo.status) : 'none recorded'))
    const snapshots = Number.isFinite(Number(res?.snapshot_count)) ? Number(res.snapshot_count) : 0
    backupOut.replaceChildren(
      el('div', { className: 'hold-frame', 'data-backup-status': state },
        textNode('strong', 'Local Backup Status · ' + state),
        textNode('p', 'Snapshots: ' + String(snapshots) + ' · ' + lastRun, { className: 'quiet' })),
      textNode('p', 'End of backup status.', { className: 'quiet' })
    )
  }

  function currentPath() {
    return String(pathInput?.value ?? pathDraft ?? '').trim() || '.'
  }

  async function runFilesAction(methodNames, payloadFn, formatter, doneLabel) {
    const client = getClient(opts)
    const fn = resolveMethod(client, ...methodNames)
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderResult('', [], OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await fn(payloadFn())
      const formatted = formatter(res)
      renderResult(formatted.title, formatted.lines)
      statusEl.replaceChildren(textNode('p', doneLabel, { className: 'quiet' }))
      notify(opts, doneLabel)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderResult('', [], msg)
      notify(opts, msg)
    }
  }

  const browseBtn = button('Browse folder', () => runFilesAction(
    ['f13FilesBrowse', 'browseFiles'],
    () => ({ path: currentPath() }),
    (res) => {
      const entries = Array.isArray(res?.entries) ? res.entries : []
      return {
        title: 'Browse · ' + String(res?.path ?? currentPath()) + ' (' + String(entries.length) + ' items)',
        lines: entries.length
          ? entries.map((e) => String(e?.name ?? e?.path ?? e) + (e?.kind ? ' [' + String(e.kind) + ']' : ''))
          : ['No entries in folder.'],
      }
    },
    'Folder listing refreshed.'
  ))
  browseBtn.id = 'hgF13FilesBrowseBtn'

  const checksumBtn = button('Checksum file', () => runFilesAction(
    ['f13FilesChecksum', 'checksumFile'],
    () => ({ path: currentPath(), algorithm: 'sha256' }),
    (res) => ({
      title: 'Checksum · ' + String(res?.algorithm ?? 'sha256'),
      lines: [
        'Path: ' + String(res?.path ?? currentPath()),
        'Digest: ' + shortHash(res?.digest ?? res?.sha256),
        'Bytes: ' + String(res?.bytes ?? 0),
      ],
    }),
    'File checksum computed.'
  ))
  checksumBtn.id = 'hgF13FilesChecksumBtn'

  const dupesBtn = button('Find exact duplicates', () => runFilesAction(
    ['f13FilesDuplicates', 'findDuplicates'],
    () => ({ path: currentPath() }),
    (res) => {
      const groups = Array.isArray(res?.groups) ? res.groups : []
      return {
        title: 'Exact Duplicates (' + String(groups.length) + ' groups · read-only)',
        lines: groups.length
          ? groups.map((g, i) => 'Group ' + String(i + 1) + ': ' + (Array.isArray(g?.files) ? g.files.join(', ') : String(g)))
          : ['No exact duplicates found.'],
      }
    },
    'Duplicate scan completed (read-only).'
  ))
  dupesBtn.id = 'hgF13FilesDupesBtn'

  const perceptualBtn = button('Perceptual dedupe', () => runFilesAction(
    ['f13FilesPerceptualDedupe', 'perceptualDedupe'],
    () => ({ path: currentPath() }),
    (res) => {
      const groups = Array.isArray(res?.groups) ? res.groups : []
      return {
        title: 'Perceptual Dedupe (' + String(groups.length) + ' clusters · read-only)',
        lines: groups.length
          ? groups.map((g, i) => 'Cluster ' + String(i + 1) + ': ' + (Array.isArray(g?.files) ? g.files.join(', ') : String(g)))
          : ['No perceptually similar files found.'],
      }
    },
    'Perceptual deduplication scan completed (read-only).'
  ))
  perceptualBtn.id = 'hgF13FilesPerceptualBtn'

  const archiveBtn = button('Create ZIP/TAR archive', () => runFilesAction(
    ['f13FilesArchive', 'createArchive'],
    () => ({
      source_path: currentPath(),
      archive_path: String(archiveInput?.value ?? archiveOutDraft ?? 'bundle.zip').trim() || 'bundle.zip',
    }),
    (res) => ({
      title: 'Archive Created · ' + String(res?.archive_path ?? archiveOutDraft),
      lines: [
        'Members: ' + String(res?.member_count ?? 0),
        'Digest: ' + shortHash(res?.archive_sha256 ?? res?.sha256),
      ],
    }),
    'Archive created locally.'
  ))
  archiveBtn.id = 'hgF13FilesArchiveBtn'

  const renameBtn = button('Dry-run batch rename', () => runFilesAction(
    ['f13FilesRenameDryRun', 'planBatchRename'],
    () => ({
      path: currentPath(),
      prefix: String(prefixInput?.value ?? prefixDraft ?? ''),
      apply: false,
    }),
    (res) => {
      const plan = Array.isArray(res?.plan) ? res.plan : []
      return {
        title: 'Dry-Run Batch Rename (dry_run: ' + String(res?.dry_run !== false) + ' · ' + String(plan.length) + ' changes)',
        lines: plan.length
          ? plan.map((item) => String(item?.source ?? '') + ' -> ' + String(item?.target ?? ''))
          : ['No files would be renamed.'],
      }
    },
    'Dry-run batch rename plan generated (no files changed).'
  ))
  renameBtn.id = 'hgF13FilesRenameBtn'

  const syncBtn = button('Dry-run folder sync', () => runFilesAction(
    ['f13FilesSyncDryRun', 'planFolderSync'],
    () => ({
      source: currentPath(),
      destination: String(syncDestInput?.value ?? syncDestDraft ?? 'mirror').trim() || 'mirror',
      apply: false,
    }),
    (res) => {
      const actions = Array.isArray(res?.actions) ? res.actions : []
      return {
        title: 'Dry-Run Folder Sync (dry_run: ' + String(res?.dry_run !== false) + ' · ' + String(actions.length) + ' planned)',
        lines: actions.length
          ? actions.map((a) => String(a?.op ?? 'copy') + ': ' + String(a?.path ?? a))
          : ['Folders already aligned.'],
      }
    },
    'Dry-run folder sync preview generated (no files changed).'
  ))
  syncBtn.id = 'hgF13FilesSyncBtn'

  const backupBtn = button('Refresh backup status', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13FilesBackupStatus', 'getBackupStatus')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderBackup(null, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    try {
      renderBackup(await fn())
      const msg = 'Backup status refreshed.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderBackup(null, msg)
      notify(opts, msg)
    }
  })
  backupBtn.id = 'hgF13FilesBackupBtn'

  const live = isClientLive(opts)
  statusEl.replaceChildren(textNode('p', live ? 'Choose a local file utility action.' : OFFLINE, { className: 'quiet' }))
  renderResult('', [], live ? 'Ready for workspace file inspection.' : OFFLINE)
  renderBackup(null, live ? 'Press Refresh backup status to check local snapshots.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Local Files, Archives & Backup Status'),
      p('Browse workspace folders, verify checksums, detect duplicates, package archives, and preview renames or syncs safely.', 'quiet'),
      policyNotice,
      pathRow,
      archiveRow,
      prefixRow,
      syncDestRow,
      row(browseBtn, checksumBtn, dupesBtn, perceptualBtn),
      row(archiveBtn, renameBtn, syncBtn, backupBtn),
      statusEl,
      h('File Utility Output'),
      outEl,
      h('Backup Status'),
      backupOut
    )
    return [section]
  }

  return { panel }
}

// ---- Panel 2: Office Studio (DOCX, Markdown->DOCX, Mail-Merge, PDF, OCR Sidecar, Local Ed25519 Sign) -----

export function renderOfficePanel(opts = {}) {
  const section = el('section', {
    id: 'f13-office',
    'aria-label': 'Local Office, PDF, OCR Sidecar and Ed25519 Signing Studio',
  })

  const localNotice = el('div', { id: 'hgF13OfficeNotice', className: 'hold-frame' },
    textNode('strong', 'Offline Document Boundary'),
    textNode('p', OFFICE_LOCAL_NOTICE, { className: 'quiet' }))

  const statusEl = el('div', { id: 'hgF13OfficeStatus', 'aria-live': 'polite' })
  const outEl = el('div', { id: 'hgF13OfficeOut', 'aria-live': 'polite' })

  let docPathDraft = 'draft.docx'
  const docPathRow = input('Document path', 'draft.docx', (v) => { docPathDraft = v }, 200)
  const docPathInput = attachFieldId(docPathRow, 'hgF13OfficePathInput', { placeholder: 'e.g. draft.docx or doc.pdf' })

  let contentDraft = ''
  const contentRow = input('Document or Markdown text', '', (v) => { contentDraft = v }, 400)
  const contentInput = attachFieldId(contentRow, 'hgF13OfficeContentInput', { placeholder: 'Text or Markdown body' })

  let auxPathDraft = ''
  const auxRow = input('Template or secondary PDF path', '', (v) => { auxPathDraft = v }, 200)
  const auxInput = attachFieldId(auxRow, 'hgF13OfficeTemplateInput', { placeholder: 'e.g. template.docx or second.pdf' })

  function renderOfficeOut(title, lines, note = '') {
    if (note) {
      outEl.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of office output.', { className: 'quiet' })
      )
      return
    }
    outEl.replaceChildren(
      el('div', { className: 'hold-frame' },
        textNode('strong', title),
        ...lines.map((ln) => textNode('p', ln, { className: 'quiet' }))),
      textNode('p', 'End of office output.', { className: 'quiet' })
    )
  }

  function docPath() {
    return String(docPathInput?.value ?? docPathDraft ?? '').trim() || 'draft.docx'
  }
  function docContent() {
    return String(contentInput?.value ?? contentDraft ?? '')
  }
  function auxPath() {
    return String(auxInput?.value ?? auxPathDraft ?? '').trim()
  }

  async function runOffice(methodNames, payloadFn, formatter, doneMsg) {
    const client = getClient(opts)
    const fn = resolveMethod(client, ...methodNames)
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderOfficeOut('', [], OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    try {
      const rawRes = await fn(payloadFn())
      const res = (rawRes && typeof rawRes === 'object' && rawRes.result && typeof rawRes.result === 'object') ? rawRes.result : rawRes
      const fmt = formatter(res)
      renderOfficeOut(fmt.title, fmt.lines)
      statusEl.replaceChildren(textNode('p', doneMsg, { className: 'quiet' }))
      notify(opts, doneMsg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderOfficeOut('', [], msg)
      notify(opts, msg)
    }
  }

  const createDocxBtn = button('Create DOCX', () => runOffice(
    ['f13OfficeCreateDocx', 'createDocx'],
    () => ({ path: docPath(), text: docContent() }),
    (res) => ({
      title: 'DOCX Created · ' + String(res?.output_path ?? res?.path ?? docPath()),
      lines: [
        'Digest: ' + shortHash(res?.sha256),
        'Paragraphs: ' + String(res?.paragraph_count ?? (Array.isArray(res?.paragraphs) ? res.paragraphs.length : (res?.paragraphs ?? 1))),
      ],
    }),
    'DOCX document created locally.'
  ))
  createDocxBtn.id = 'hgF13OfficeDocxCreateBtn'

  const readDocxBtn = button('Read DOCX', () => runOffice(
    ['f13OfficeReadDocx', 'readDocx'],
    () => ({ path: docPath() }),
    (res) => ({
      title: 'DOCX Preview · ' + String(res?.path ?? res?.docx_path ?? docPath()),
      lines: [String(res?.text ?? res?.preview ?? 'Empty document.')],
    }),
    'DOCX document read locally.'
  ))
  readDocxBtn.id = 'hgF13OfficeDocxReadBtn'

  const mdDocxBtn = button('Markdown to DOCX', () => runOffice(
    ['f13OfficeMarkdownToDocx', 'markdownToDocx'],
    () => ({ path: docPath(), markdown: docContent() }),
    (res) => ({
      title: 'Markdown Converted to DOCX · ' + String(res?.output_path ?? res?.path ?? docPath()),
      lines: ['Digest: ' + shortHash(res?.sha256)],
    }),
    'Markdown converted to DOCX.'
  ))
  mdDocxBtn.id = 'hgF13OfficeMdDocxBtn'

  const mailMergeBtn = button('Local mail-merge', () => runOffice(
    ['f13OfficeMailMerge', 'runMailMerge'],
    () => ({ template_path: auxPath() || docPath(), output_dir: 'mail_merge_out' }),
    (res) => ({
      title: 'Local Mail-Merge Complete',
      lines: ['Generated: ' + String(res?.generated_count ?? res?.record_count ?? (Array.isArray(res?.outputs) ? res.outputs.length : 0)) + ' local documents'],
    }),
    'Offline mail-merge completed.'
  ))
  mailMergeBtn.id = 'hgF13OfficeMailMergeBtn'

  const pdfCreateBtn = button('Create PDF', () => runOffice(
    ['f13OfficeCreatePdf', 'createPdf'],
    () => ({ path: docPath(), text: docContent() }),
    (res) => ({
      title: 'PDF Created · ' + String(res?.output_path ?? res?.path ?? docPath()),
      lines: ['Pages: ' + String(res?.pages ?? res?.page_count ?? 1), 'Digest: ' + shortHash(res?.sha256)],
    }),
    'PDF created locally.'
  ))
  pdfCreateBtn.id = 'hgF13OfficePdfCreateBtn'

  const pdfInspectBtn = button('Inspect PDF', () => runOffice(
    ['f13OfficeInspectPdf', 'inspectPdf'],
    () => ({ path: docPath() }),
    (res) => ({
      title: 'PDF Metadata · ' + String(res?.path ?? res?.pdf_path ?? docPath()),
      lines: [
        'Pages: ' + String(res?.pages ?? res?.page_count ?? 0),
        'Digest: ' + shortHash(res?.sha256),
      ],
    }),
    'PDF inspected locally.'
  ))
  pdfInspectBtn.id = 'hgF13OfficePdfInspectBtn'

  const pdfMergeBtn = button('Merge PDFs', () => runOffice(
    ['f13OfficeMergePdf', 'mergePdf'],
    () => ({ inputs: [docPath(), auxPath()].filter(Boolean), output_path: 'merged.pdf' }),
    (res) => ({
      title: 'PDFs Merged · ' + String(res?.output_path ?? 'merged.pdf'),
      lines: ['Total pages: ' + String(res?.pages ?? res?.page_count ?? 0), 'Digest: ' + shortHash(res?.sha256)],
    }),
    'PDFs merged locally.'
  ))
  pdfMergeBtn.id = 'hgF13OfficePdfMergeBtn'

  const pdfSplitBtn = button('Split PDF', () => runOffice(
    ['f13OfficeSplitPdf', 'splitPdf'],
    () => ({ path: docPath(), page_range: '1', output_path: 'split-p1.pdf' }),
    (res) => ({
      title: 'PDF Split · ' + String(res?.output_path ?? res?.path ?? docPath()),
      lines: ['Parts created: ' + String(Array.isArray(res?.parts) ? res.parts.length : (res?.part_count ?? (res?.output_path ? 1 : 0)))],
    }),
    'PDF split locally.'
  ))
  pdfSplitBtn.id = 'hgF13OfficePdfSplitBtn'

  const ocrBtn = button('OCR sidecar', () => runOffice(
    ['f13OfficeOcrSidecar', 'ocrSidecar'],
    () => ({ path: docPath(), output_txt: docPath() + '.txt' }),
    (res) => ({
      title: 'OCR Sidecar · ' + String(res?.output_txt ?? res?.sidecar_path ?? docPath() + '.txt'),
      lines: ['Extracted text: ' + String(res?.text ?? res?.preview ?? '')],
    }),
    'Local OCR sidecar generated.'
  ))
  ocrBtn.id = 'hgF13OfficeOcrBtn'

  let signProposalDraft = ''
  const signProposalRow = input('T2 proposal ID (for local sign)', '', (v) => { signProposalDraft = v }, 120)
  const signProposalInput = attachFieldId(signProposalRow, 'hgF13OfficeSignProposalInput', { placeholder: 'Approved T2 proposal_id' })

  let signerLabelDraft = 'local-user'
  const signerLabelRow = input('User signer label (never release keys)', 'local-user', (v) => { signerLabelDraft = v }, 80)
  const signerLabelInput = attachFieldId(signerLabelRow, 'hgF13OfficeSignerLabelInput', { placeholder: 'local-user' })

  let signKeyDraft = ''
  const signKeyRow = input('User Ed25519 private key PEM (local only)', '', (v) => { signKeyDraft = v }, 512)
  const signKeyInput = attachFieldId(signKeyRow, 'hgF13OfficeSignKeyInput', { placeholder: 'Paste local Ed25519 PKCS#8 PEM key' })

  const signBtn = button('Sign locally (Ed25519)', () => runOffice(
    ['f13OfficeSignEd25519', 'signDocumentEd25519'],
    () => ({
      path: docPath(),
      proposal_id: String(signProposalInput?.value ?? signProposalDraft ?? '').trim(),
      signer_label: String(signerLabelInput?.value ?? signerLabelDraft ?? 'local-user').trim() || 'local-user',
      user_private_key_pem: String(signKeyInput?.value ?? signKeyDraft ?? ''),
    }),
    (res) => ({
      title: 'Local Ed25519 Signature · ' + String(res?.file_path ?? res?.path ?? docPath()),
      lines: [
        'Algorithm: ' + String(res?.algorithm ?? 'Ed25519'),
        'Document digest: ' + shortHash(res?.document_sha256 ?? res?.file_sha256 ?? res?.sha256),
        'Signature: ' + shortHash(res?.signature_b64 ?? res?.signature),
      ],
    }),
    'Document signed with local Ed25519 key.'
  ))
  signBtn.id = 'hgF13OfficeSignBtn'

  const live = isClientLive(opts)
  statusEl.replaceChildren(textNode('p', live ? 'Choose an offline document, PDF, OCR, or Ed25519 signing action.' : OFFLINE, { className: 'quiet' }))
  renderOfficeOut('', [], live ? 'Ready for local document operations.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Local Office, PDF, OCR & Ed25519 Signing'),
      p('Create or read DOCX, convert Markdown, run offline mail-merge, work with PDFs, extract OCR sidecars, and sign locally.', 'quiet'),
      localNotice,
      docPathRow,
      contentRow,
      auxRow,
      signProposalRow,
      signerLabelRow,
      signKeyRow,
      row(createDocxBtn, readDocxBtn, mdDocxBtn, mailMergeBtn),
      row(pdfCreateBtn, pdfInspectBtn, pdfMergeBtn, pdfSplitBtn),
      row(ocrBtn, signBtn),
      statusEl,
      h('Office Output'),
      outEl
    )
    return [section]
  }

  return { panel }
}

// ---- Panel 3: Encrypted Vault, Offline Mail Threads, Contacts, Calendar (.ics) & Consented Minutes (R2) --

export function renderCommsPanel(opts = {}) {
  const section = el('section', {
    id: 'f13-comms',
    'aria-label': 'Local Encrypted Communications, Contacts, Calendar and Consented Minutes',
  })

  const offlineNotice = el('div', { id: 'hgF13CommsOfflineNotice', className: 'hold-frame', 'data-r2-offline': 'true' },
    textNode('strong', 'R2 Offline-First Communications Policy'),
    textNode('p', COMMS_OFFLINE_NOTICE, { className: 'quiet' }))

  const statusEl = el('div', { id: 'hgF13CommsStatus', 'aria-live': 'polite' })
  const vaultOut = el('div', { id: 'hgF13CommsVaultOut', 'aria-live': 'polite' })
  const mailOut = el('div', { id: 'hgF13CommsMailOut', 'aria-live': 'polite' })
  const calOut = el('div', { id: 'hgF13CommsCalendarOut', 'aria-live': 'polite' })

  let passphraseDraft = ''
  const passphraseRow = input('Vault passphrase (local unlock)', '', (v) => { passphraseDraft = v }, 160)
  const passphraseInput = attachFieldId(passphraseRow, 'hgF13CommsPassphraseInput', { placeholder: 'Enter profile vault passphrase', type: 'password' })

  let contactQueryDraft = ''
  const contactRow = input('Contact filter', '', (v) => { contactQueryDraft = v }, 120)
  const contactInput = attachFieldId(contactRow, 'hgF13CommsContactNameInput', { placeholder: 'e.g. Alex' })

  const DEFAULT_SAMPLE_ICS = 'BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:f13-sample-1@local\nSUMMARY:Focus 13 Check-in\nDTSTART:20261220T100000Z\nDTEND:20261220T103000Z\nEND:VEVENT\nEND:VCALENDAR'
  let icsDraft = DEFAULT_SAMPLE_ICS
  const icsInput = el('textarea', { id: 'hgF13CommsIcsInput', rows: 4, value: DEFAULT_SAMPLE_ICS, placeholder: 'Paste VCALENDAR .ics text' })
  icsInput.value = DEFAULT_SAMPLE_ICS
  icsInput.oninput = () => { icsDraft = icsInput.value }
  const icsRow = el('label', { className: 'line' }, textNode('span', 'Calendar .ics text'), icsInput)

  let agendaDraft = ''
  const agendaRow = input('Meeting agenda topic', '', (v) => { agendaDraft = v }, 160)
  const agendaInput = attachFieldId(agendaRow, 'hgF13CommsAgendaInput', { placeholder: 'e.g. Weekly project check-in' })

  function renderVault(res, note = '') {
    if (note) {
      vaultOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of vault status.', { className: 'quiet' })
      )
      return
    }
    const unlocked = res?.unlocked === true
    const cipher = String(res?.cipher ?? 'AES-256-GCM')
    vaultOut.replaceChildren(
      el('div', { className: 'hold-frame', 'data-vault-unlocked': String(unlocked) },
        textNode('strong', 'Encrypted Local Vault · ' + (unlocked ? 'unlocked' : 'locked')),
        textNode('p', 'Cipher: ' + cipher + ' · Offline local storage only', { className: 'quiet' })),
      textNode('p', 'End of vault status.', { className: 'quiet' })
    )
  }

  function renderMail(res, note = '') {
    if (note) {
      mailOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of mail threads.', { className: 'quiet' })
      )
      return
    }
    const threads = Array.isArray(res?.threads)
      ? res.threads
      : (Array.isArray(res?.results) ? res.results : [])
    const kids = [
      el('div', { className: 'hold-frame', 'data-mail-offline': 'true' },
        textNode('strong', 'Offline Mail Threads (' + String(threads.length) + ')'),
        textNode('p', 'Sanitized plain-text preview only — zero remote images, zero external send.', { className: 'quiet' })),
    ]
    if (!threads.length) {
      kids.push(textNode('p', 'No offline mail threads loaded.', { className: 'quiet' }))
    } else {
      for (let i = 0; i < threads.length; i++) {
        const th = threads[i]
        const subj = String(th?.subject ?? 'Thread ' + String(i + 1))
        const preview = String(th?.sanitized_preview ?? th?.preview ?? '')
        const count = Number.isFinite(Number(th?.message_count)) ? Number(th.message_count) : 1
        kids.push(el('div', { className: 'hold-frame', 'data-thread-id': String(th?.thread_id ?? i) },
          textNode('strong', subj + ' (' + String(count) + ')'),
          textNode('p', preview || 'No sanitized preview text.', { className: 'quiet' })))
      }
    }
    kids.push(textNode('p', 'End of mail threads.', { className: 'quiet' }))
    mailOut.replaceChildren(...kids)
  }

  function renderCalendarAndPeople(title, items, note = '') {
    if (note) {
      calOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of schedule and contacts.', { className: 'quiet' })
      )
      return
    }
    const list = Array.isArray(items) ? items : []
    const kids = [
      el('div', { className: 'hold-frame' },
        textNode('strong', title + ' (' + String(list.length) + ')')),
    ]
    if (!list.length) {
      kids.push(textNode('p', 'No local entries recorded yet.', { className: 'quiet' }))
    } else {
      for (let i = 0; i < list.length; i++) {
        const it = list[i]
        const head = String(it?.summary ?? it?.name ?? it?.title ?? 'Entry ' + String(i + 1))
        const meta = String(it?.when ?? it?.email ?? it?.notes ?? it?.detail ?? '')
        kids.push(el('div', { className: 'hold-frame' },
          textNode('strong', head),
          textNode('p', meta || 'Local record', { className: 'quiet' })))
      }
    }
    kids.push(textNode('p', 'End of schedule and contacts.', { className: 'quiet' }))
    calOut.replaceChildren(...kids)
  }

  const vaultStatusBtn = button('Check vault status', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13CommsVaultStatus', 'getVaultStatus')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderVault(null, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    try {
      renderVault(await fn())
      const msg = 'Encrypted vault status checked.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderVault(null, msg)
      notify(opts, msg)
    }
  })
  vaultStatusBtn.id = 'hgF13CommsVaultStatusBtn'

  const vaultUnlockBtn = button('Unlock vault', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13CommsVaultUnlock', 'unlockVault')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderVault(null, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    const passphrase = String(passphraseInput?.value ?? passphraseDraft ?? '').trim()
    if (!passphrase) {
      const errMsg = 'Enter a vault passphrase first.'
      statusEl.replaceChildren(textNode('p', errMsg, { className: 'quiet' }))
      notify(opts, errMsg)
      return
    }
    try {
      const res = await fn({ passphrase })
      renderVault(res ?? { unlocked: true })
      const msg = 'Encrypted local vault unlocked.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderVault(null, msg)
      notify(opts, msg)
    }
  })
  vaultUnlockBtn.id = 'hgF13CommsVaultUnlockBtn'

  const vaultLockBtn = button('Lock vault', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13CommsVaultLock', 'lockVault')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await fn()
      renderVault(res ?? { unlocked: false })
      const msg = 'Encrypted local vault locked.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  vaultLockBtn.id = 'hgF13CommsVaultLockBtn'

  const mailGroupBtn = button('Group offline mail threads', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13CommsMailThreads', 'groupMailThreads')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderMail(null, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    try {
      renderMail(await fn())
      const msg = 'Offline mail threads grouped with sanitized plain-text preview.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderMail(null, msg)
      notify(opts, msg)
    }
  })
  mailGroupBtn.id = 'hgF13CommsMailGroupBtn'

  const contactsBtn = button('List local contacts', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13CommsContacts', 'listContacts')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderCalendarAndPeople('', [], OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    try {
      const q = String(contactInput?.value ?? contactQueryDraft ?? '').trim()
      const res = await fn({ query: q })
      renderCalendarAndPeople('Local Contacts', res?.contacts ?? [])
      const msg = 'Local contacts loaded.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderCalendarAndPeople('', [], msg)
      notify(opts, msg)
    }
  })
  contactsBtn.id = 'hgF13CommsContactsBtn'

  const calendarBtn = button('View local calendar', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13CommsCalendar', 'listCalendarEvents')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderCalendarAndPeople('', [], OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await fn()
      renderCalendarAndPeople('Local Calendar Events', res?.events ?? [])
      const msg = 'Local calendar loaded.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderCalendarAndPeople('', [], msg)
      notify(opts, msg)
    }
  })
  calendarBtn.id = 'hgF13CommsCalendarBtn'

  const icsImportBtn = button('Import .ics', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13CommsImportIcs', 'importIcs')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const icsText = String(icsInput?.value ?? icsDraft ?? DEFAULT_SAMPLE_ICS).trim() || DEFAULT_SAMPLE_ICS
      const res = await fn({ ics: icsText })
      renderCalendarAndPeople('Imported .ics Events', res?.events ?? [{ summary: 'Calendar .ics', detail: 'Imported count: ' + String(res?.imported_count ?? res?.imported ?? 0) }])
      const msg = 'Local .ics calendar imported.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  icsImportBtn.id = 'hgF13CommsIcsImportBtn'

  const icsExportBtn = button('Export .ics', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13CommsExportIcs', 'exportIcs')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await fn()
      const icsBody = String(res?.ics ?? '')
      const veventCount = (icsBody.match(/BEGIN:VEVENT/g) || []).length
      const summary = String(res?.path ?? (icsBody ? 'calendar.ics (' + String(icsBody.length) + ' chars)' : 'calendar.ics'))
      const count = res?.event_count ?? veventCount
      renderCalendarAndPeople('Exported .ics Calendar', [{ summary, detail: 'Events: ' + String(count) }])
      const msg = 'Local .ics calendar exported.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  icsExportBtn.id = 'hgF13CommsIcsExportBtn'

  const minutesBtn = button('Build consented minutes', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13CommsMeetingMinutes', 'generateConsentedMinutes')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    const topic = String(agendaInput?.value ?? agendaDraft ?? '').trim()
    if (!topic) {
      const errMsg = 'Enter a meeting agenda topic first.'
      statusEl.replaceChildren(textNode('p', errMsg, { className: 'quiet' }))
      notify(opts, errMsg)
      return
    }
    try {
      const res = await fn({ title: topic, transcript_or_notes: 'Consented local meeting notes for ' + topic, consent_recorded: true })
      const mins = res?.minutes && typeof res.minutes === 'object' ? res.minutes : res
      renderCalendarAndPeople('Consented Meeting Minutes', [{
        summary: String(mins?.title ?? res?.topic ?? topic),
        detail: String(mins?.summary ?? mins?.markdown ?? (typeof res?.minutes === 'string' ? res.minutes : 'Consented minutes recorded locally.')),
      }])
      const msg = 'Consented meeting minutes prepared locally.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  minutesBtn.id = 'hgF13CommsMinutesBtn'

  const live = isClientLive(opts)
  statusEl.replaceChildren(textNode('p', live ? 'Encrypted vault and offline communications tools ready.' : OFFLINE, { className: 'quiet' }))
  renderVault(null, live ? 'Vault status locked until checked.' : OFFLINE)
  renderMail(null, live ? 'Press Group offline mail threads for sanitized local previews.' : OFFLINE)
  renderCalendarAndPeople('', [], live ? 'Local contacts, calendar (.ics), and meeting minutes stay offline.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Encrypted Vault, Offline Mail & Calendar (R2)'),
      p('Local encrypted vault status, sanitized offline mail thread grouping, contacts, .ics calendar, and consented meeting minutes.', 'quiet'),
      offlineNotice,
      passphraseRow,
      row(vaultStatusBtn, vaultUnlockBtn, vaultLockBtn, mailGroupBtn),
      contactRow,
      icsRow,
      agendaRow,
      row(contactsBtn, calendarBtn, icsImportBtn, icsExportBtn, minutesBtn),
      statusEl,
      h('Encrypted Vault'),
      vaultOut,
      h('Offline Mail Threads'),
      mailOut,
      h('Contacts, Calendar & Minutes'),
      calOut
    )
    return [section]
  }

  return { panel }
}

// ---- Panel 4: Offline Utilities, QR SVG Preview, Isolated Focus Chronometer & RAM Clipboard --------------

export function renderUtilsPanel(opts = {}) {
  let clipEnabled = false
  let activeTimerId = ''

  const section = el('section', {
    id: 'f13-utils',
    'aria-label': 'Offline Utilities, QR Preview, Focus Chronometer and RAM Clipboard History',
  })

  const offlineNotice = el('div', { id: 'hgF13UtilsOfflineNotice', className: 'hold-frame' },
    textNode('strong', 'Offline Utilities Boundary'),
    textNode('p', UTILS_OFFLINE_NOTICE, { className: 'quiet' }))

  const clipNotice = el('div', { id: 'hgF13UtilsClipNotice', className: 'hold-frame', 'data-ram-only': 'true' },
    textNode('strong', 'RAM-Only TTL Clipboard Policy'),
    textNode('p', CLIPBOARD_RAM_NOTICE, { className: 'quiet' }))

  const statusEl = el('div', { id: 'hgF13UtilsStatus', 'aria-live': 'polite' })
  const calcOut = el('div', { id: 'hgF13UtilsCalcOut', 'aria-live': 'polite' })
  const qrOut = el('div', { id: 'hgF13UtilsQrOut', 'aria-live': 'polite' })
  const chronOut = el('div', { id: 'hgF13UtilsChronOut', 'aria-live': 'polite' })
  const clipOut = el('div', { id: 'hgF13UtilsClipOut', 'aria-live': 'polite', 'data-clipboard-enabled': 'false' })

  let calcDraft = '2 + 3 * 4'
  const calcRow = input('Calculator expression', '2 + 3 * 4', (v) => { calcDraft = v }, 200)
  const calcInput = attachFieldId(calcRow, 'hgF13UtilsCalcInput', { placeholder: 'e.g. sqrt(144) + 5' })

  let unitValDraft = '100'
  const unitValRow = input('Unit value', '100', (v) => { unitValDraft = v }, 32)
  const unitValInput = attachFieldId(unitValRow, 'hgF13UtilsUnitValInput')

  let unitFromDraft = 'C'
  const unitFromRow = input('From unit', 'C', (v) => { unitFromDraft = v }, 16)
  const unitFromInput = attachFieldId(unitFromRow, 'hgF13UtilsUnitFromInput')

  let unitToDraft = 'F'
  const unitToRow = input('To unit', 'F', (v) => { unitToDraft = v }, 16)
  const unitToInput = attachFieldId(unitToRow, 'hgF13UtilsUnitToInput')

  let tzDraft = '2026-12-19T12:00:00Z|UTC+02:00'
  const tzRow = input('Timezone (ISO|target_tz)', '2026-12-19T12:00:00Z|UTC+02:00', (v) => { tzDraft = v }, 96)
  const tzInput = attachFieldId(tzRow, 'hgF13UtilsTzInput')

  let dateStartDraft = '2026-12-01T00:00:00Z'
  const dateStartRow = input('Start ISO date', '2026-12-01T00:00:00Z', (v) => { dateStartDraft = v }, 40)
  const dateStartInput = attachFieldId(dateStartRow, 'hgF13UtilsDateStartInput')

  let dateEndDraft = '2026-12-19T00:00:00Z'
  const dateEndRow = input('End ISO date', '2026-12-19T00:00:00Z', (v) => { dateEndDraft = v }, 40)
  const dateEndInput = attachFieldId(dateEndRow, 'hgF13UtilsDateEndInput')

  let currAmtDraft = '100'
  const currAmtRow = input('Currency amount', '100', (v) => { currAmtDraft = v }, 32)
  const currAmtInput = attachFieldId(currAmtRow, 'hgF13UtilsCurrAmountInput')

  let currFromDraft = 'USD'
  const currFromRow = input('From currency', 'USD', (v) => { currFromDraft = v }, 8)
  const currFromInput = attachFieldId(currFromRow, 'hgF13UtilsCurrFromInput')

  let currToDraft = 'EUR'
  const currToRow = input('To currency', 'EUR', (v) => { currToDraft = v }, 8)
  const currToInput = attachFieldId(currToRow, 'hgF13UtilsCurrToInput')

  let currRatesDraft = '{"USD":1,"EUR":0.92}'
  const currRatesRow = input('User rates JSON', '{"USD":1,"EUR":0.92}', (v) => { currRatesDraft = v }, 240)
  const currRatesInput = attachFieldId(currRatesRow, 'hgF13UtilsCurrRatesInput')

  let qrDraft = 'HexGenieOS-Local'
  const qrRow = input('QR payload', 'HexGenieOS-Local', (v) => { qrDraft = v }, 120)
  const qrInput = attachFieldId(qrRow, 'hgF13UtilsQrInput', { placeholder: 'Text to encode offline' })

  let chronNameDraft = 'Focus Session'
  const chronNameRow = input('Chronometer session name', 'Focus Session', (v) => { chronNameDraft = v }, 80)
  const chronNameInput = attachFieldId(chronNameRow, 'hgF13UtilsChronNameInput')

  let clipPushDraft = ''
  const clipPushRow = input('RAM clipboard snippet', '', (v) => { clipPushDraft = v }, 240)
  const clipPushInput = attachFieldId(clipPushRow, 'hgF13UtilsClipPushInput', { placeholder: 'Opt-in RAM snippet' })

  function renderCalcOut(title, lines, note = '') {
    if (note) {
      calcOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of calculation output.', { className: 'quiet' })
      )
      return
    }
    calcOut.replaceChildren(
      el('div', { className: 'hold-frame' },
        textNode('strong', title),
        ...lines.map((ln) => textNode('p', ln, { className: 'quiet' }))),
      textNode('p', 'End of calculation output.', { className: 'quiet' })
    )
  }

  function renderQrOut(res, note = '') {
    if (note) {
      qrOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of QR preview.', { className: 'quiet' })
      )
      return
    }
    const r = res?.result ?? res ?? {}
    const version = String(r?.version ?? '1')
    const size = String(r?.matrix_size ?? 0)
    const ecc = String(r?.ecc ?? 'M')
    const digest = shortHash(r?.sha256)
    const strictCsp = r?.strict_csp !== false
    const ascii = renderMatrixAscii(r?.matrix)
    const kids = [
      el('div', { className: 'hold-frame', 'data-qr-version': version, 'data-strict-csp': String(strictCsp) },
        textNode('strong', 'Offline QR SVG Ready · Version ' + version + ' (' + size + 'x' + size + ', ECC ' + ecc + ')'),
        textNode('p', 'strict_csp: ' + String(strictCsp) + ' · SVG Digest: ' + digest, { className: 'quiet' })),
    ]
    if (ascii) {
      kids.push(textNode('pre', ascii, { className: 'quiet', 'aria-label': 'QR matrix preview' }))
    }
    kids.push(textNode('p', 'End of QR preview.', { className: 'quiet' }))
    qrOut.replaceChildren(...kids)
  }

  function renderChronOut(snap, note = '') {
    if (note) {
      chronOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of chronometer.', { className: 'quiet' })
      )
      return
    }
    const data = snap?.chronometer ?? snap ?? {}
    const timers = Array.isArray(data?.timers)
      ? data.timers
      : (snap?.timer ? [snap.timer] : [])
    if (timers.length && !activeTimerId) {
      activeTimerId = String(timers[0]?.timer_id ?? '')
    }
    const kids = [
      el('div', { className: 'hold-frame', 'data-chronometer-isolated': 'true' },
        textNode('strong', 'Focus Chronometer (' + String(timers.length) + ' active entries)'),
        textNode('p', 'Dedicated monotonic + wall-clock focus chronometer.', { className: 'quiet' })),
    ]
    if (!timers.length) {
      kids.push(textNode('p', 'No chronometer sessions created yet.', { className: 'quiet' }))
    } else {
      for (const tm of timers) {
        const tid = String(tm?.timer_id ?? 'chr')
        const name = String(tm?.name ?? tid)
        const st = String(tm?.status ?? 'idle')
        const elapsed = String(tm?.elapsed_seconds ?? 0)
        const laps = Number.isFinite(Number(tm?.lap_count)) ? Number(tm.lap_count) : 0
        kids.push(el('div', { className: 'hold-frame', 'data-timer-id': tid, 'data-status': st },
          textNode('strong', name + ' · ' + st),
          textNode('p', 'ID: ' + tid + ' · Elapsed: ' + elapsed + 's · Laps: ' + String(laps), { className: 'quiet' })))
      }
    }
    kids.push(textNode('p', 'End of chronometer.', { className: 'quiet' }))
    chronOut.replaceChildren(...kids)
  }

  function renderClipOut(res, note = '') {
    if (note) {
      clipOut.setAttribute('data-clipboard-enabled', String(clipEnabled))
      clipOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of clipboard history.', { className: 'quiet' })
      )
      return
    }
    const st = res?.clipboard ?? res ?? {}
    clipEnabled = st?.enabled === true
    clipOut.setAttribute('data-clipboard-enabled', String(clipEnabled))
    const ttl = Number.isFinite(Number(st?.ttl_seconds)) ? Number(st.ttl_seconds) : 300
    const entries = Array.isArray(st?.entries) ? st.entries : []
    const kids = [
      el('div', { className: 'hold-frame', 'data-ram-only': 'true', 'data-enabled': String(clipEnabled) },
        textNode('strong', 'RAM Clipboard History · ' + (clipEnabled ? 'enabled' : 'off (default)')),
        textNode('p', 'TTL: ' + String(ttl) + 's · Entries in RAM: ' + String(entries.length) + ' · Persisted to disk: false', { className: 'quiet' })),
    ]
    if (res?.result && res.result.recorded === false && res.result.reason) {
      kids.push(textNode('p', 'Skipped: ' + String(res.result.reason), { className: 'quiet' }))
    }
    if (!entries.length) {
      kids.push(textNode('p', clipEnabled ? 'No entries in RAM clipboard yet.' : 'Clipboard history is off by default.', { className: 'quiet' }))
    } else {
      for (const item of entries) {
        kids.push(el('div', { className: 'hold-frame', 'data-clip-id': String(item?.entry_id ?? '') },
          textNode('strong', String(item?.text ?? '')),
          textNode('p', 'Remaining TTL: ' + String(item?.remaining_seconds ?? ttl) + 's · RAM only', { className: 'quiet' })))
      }
    }
    kids.push(textNode('p', 'End of clipboard history.', { className: 'quiet' }))
    clipOut.replaceChildren(...kids)
  }

  const calcBtn = button('Evaluate', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13UtilsCalc', 'evalCalc')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderCalcOut('', [], OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    try {
      const expression = String(calcInput?.value ?? calcDraft ?? '').trim()
      const res = await fn({ expression })
      const r = res?.result ?? res ?? {}
      renderCalcOut('Calculator Result', [
        'Expression: ' + String(r?.expression ?? expression),
        'Exact: ' + String(r?.exact ?? r?.numeric ?? ''),
        'Numeric: ' + String(r?.numeric_str ?? r?.numeric ?? ''),
      ])
      const msg = 'Expression evaluated locally.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderCalcOut('', [], msg)
      notify(opts, msg)
    }
  })
  calcBtn.id = 'hgF13UtilsCalcBtn'

  const unitBtn = button('Convert units', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13UtilsUnits', 'convertUnits')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const value = Number(unitValInput?.value ?? unitValDraft)
      const from_unit = String(unitFromInput?.value ?? unitFromDraft ?? '').trim()
      const to_unit = String(unitToInput?.value ?? unitToDraft ?? '').trim()
      const res = await fn({ value, from_unit, to_unit })
      const r = res?.result ?? res ?? {}
      renderCalcOut('Unit Conversion', [
        String(r?.input_value ?? value) + ' ' + from_unit + ' = ' + String(r?.converted_value ?? '') + ' ' + to_unit,
      ])
      const msg = 'Units converted locally.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderCalcOut('', [], msg)
      notify(opts, msg)
    }
  })
  unitBtn.id = 'hgF13UtilsUnitBtn'

  const tzBtn = button('Convert timezone', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13UtilsTimezone', 'convertTimezone')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const raw = String(tzInput?.value ?? tzDraft ?? '').trim()
      const parts = raw.split('|')
      const iso_timestamp = (parts[0] || '').trim()
      const target_tz = (parts[1] || 'UTC').trim()
      const res = await fn({ iso_timestamp, target_tz })
      const r = res?.result ?? res ?? {}
      renderCalcOut('Timezone Conversion', [
        'Target: ' + String(r?.target_tz ?? target_tz),
        'Converted: ' + String(r?.converted_iso ?? ''),
      ])
      const msg = 'Timezone converted locally.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderCalcOut('', [], msg)
      notify(opts, msg)
    }
  })
  tzBtn.id = 'hgF13UtilsTzBtn'

  const dateBtn = button('Date difference', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13UtilsDateDiff', 'calcDateDiff')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const start_iso = String(dateStartInput?.value ?? dateStartDraft ?? '').trim()
      const end_iso = String(dateEndInput?.value ?? dateEndDraft ?? '').trim()
      const res = await fn({ start_iso, end_iso })
      const r = res?.result ?? res ?? {}
      renderCalcOut('Date Duration', [
        'Total days: ' + String(r?.total_days ?? 0),
        'Total hours: ' + String(r?.total_hours ?? 0),
      ])
      const msg = 'Date duration calculated locally.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderCalcOut('', [], msg)
      notify(opts, msg)
    }
  })
  dateBtn.id = 'hgF13UtilsDateBtn'

  const currBtn = button('Convert currency (offline rates)', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13UtilsCurrency', 'convertCurrencyOffline')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const amount = Number(currAmtInput?.value ?? currAmtDraft)
      const from_currency = String(currFromInput?.value ?? currFromDraft ?? '').trim().toUpperCase()
      const to_currency = String(currToInput?.value ?? currToDraft ?? '').trim().toUpperCase()
      const user_rates = JSON.parse(String(currRatesInput?.value ?? currRatesDraft ?? '{}'))
      const res = await fn({ amount, from_currency, to_currency, user_rates })
      const r = res?.result ?? res ?? {}
      renderCalcOut('Offline Currency Conversion', [
        String(r?.amount ?? amount) + ' ' + from_currency + ' = ' + String(r?.converted_amount ?? '') + ' ' + to_currency,
        'Provenance: ' + String(r?.provenance ?? 'user_supplied_rates_offline'),
      ])
      const msg = 'Currency converted using user-supplied offline rates.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderCalcOut('', [], msg)
      notify(opts, msg)
    }
  })
  currBtn.id = 'hgF13UtilsCurrBtn'

  const qrBtn = button('Generate offline QR SVG', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13UtilsQr', 'generateQrSvg')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderQrOut(null, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    try {
      const payload = String(qrInput?.value ?? qrDraft ?? '').trim()
      const res = await fn({ payload, ecc: 'M' })
      renderQrOut(res)
      const msg = 'Offline strict-CSP QR SVG generated.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderQrOut(null, msg)
      notify(opts, msg)
    }
  })
  qrBtn.id = 'hgF13UtilsQrBtn'

  async function runChronometer(action) {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13UtilsChronometerAction', 'chronometerAction')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderChronOut(null, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    try {
      const payload = action === 'create'
        ? { name: String(chronNameInput?.value ?? chronNameDraft ?? 'Focus Session').trim() || 'Focus Session', kind: 'stopwatch' }
        : { timer_id: activeTimerId }
      const res = await fn(action, payload)
      if (res?.timer?.timer_id) activeTimerId = String(res.timer.timer_id)
      renderChronOut(res)
      const msg = 'Chronometer action completed: ' + action + '.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderChronOut(null, msg)
      notify(opts, msg)
    }
  }

  const chronCreateBtn = button('New session', () => runChronometer('create'))
  chronCreateBtn.id = 'hgF13UtilsChronCreateBtn'
  const chronStartBtn = button('Start', () => runChronometer('start'))
  chronStartBtn.id = 'hgF13UtilsChronStartBtn'
  const chronPauseBtn = button('Pause', () => runChronometer('pause'))
  chronPauseBtn.id = 'hgF13UtilsChronPauseBtn'
  const chronResumeBtn = button('Resume', () => runChronometer('resume'))
  chronResumeBtn.id = 'hgF13UtilsChronResumeBtn'
  const chronLapBtn = button('Lap', () => runChronometer('lap'))
  chronLapBtn.id = 'hgF13UtilsChronLapBtn'
  const chronResetBtn = button('Reset', () => runChronometer('reset'))
  chronResetBtn.id = 'hgF13UtilsChronResetBtn'

  const clipToggleBtn = button('Toggle RAM clipboard history', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13UtilsClipboardToggle', 'toggleClipboard')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderClipOut(null, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await fn({ enabled: !clipEnabled, ttl_seconds: 300 })
      renderClipOut(res)
      const msg = 'RAM clipboard history is now ' + (clipEnabled ? 'enabled' : 'off') + '.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderClipOut(null, msg)
      notify(opts, msg)
    }
  })
  clipToggleBtn.id = 'hgF13UtilsClipToggleBtn'

  const clipPushBtn = button('Store in RAM', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13UtilsClipboardPush', 'pushClipboard')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    const text = String(clipPushInput?.value ?? clipPushDraft ?? '').trim()
    if (!text) {
      const errMsg = 'Enter a snippet before storing in RAM clipboard.'
      statusEl.replaceChildren(textNode('p', errMsg, { className: 'quiet' }))
      notify(opts, errMsg)
      return
    }
    try {
      const res = await fn({ text })
      renderClipOut(res)
      const msg = res?.result?.recorded === false
        ? 'Clipboard entry skipped (' + String(res?.result?.reason ?? 'disabled') + ').'
        : 'Snippet stored in RAM clipboard.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  clipPushBtn.id = 'hgF13UtilsClipPushBtn'

  const clipClearBtn = button('Clear RAM clipboard', async () => {
    const client = getClient(opts)
    const fn = resolveMethod(client, 'f13UtilsClipboardClear', 'clearClipboard')
    if (!(isClientLive(opts) && fn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await fn()
      renderClipOut(res)
      const msg = 'RAM clipboard history cleared.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  clipClearBtn.id = 'hgF13UtilsClipClearBtn'

  const live = isClientLive(opts)
  statusEl.replaceChildren(textNode('p', live ? 'Offline utilities ready on this device.' : OFFLINE, { className: 'quiet' }))
  renderCalcOut('', [], live ? 'Evaluate math, convert units, timezones, dates, or offline currency.' : OFFLINE)
  renderQrOut(null, live ? 'Enter a payload and press Generate offline QR SVG.' : OFFLINE)
  renderChronOut(null, live ? 'Create a focus chronometer session to track elapsed time and laps.' : OFFLINE)
  renderClipOut({ clipboard: { enabled: false, ttl_seconds: 300, entries: [] } })

  function panel() {
    section.replaceChildren(
      h('Offline Utilities, QR Preview, Chronometer & RAM Clipboard'),
      p('Deterministic local calculator, converters, strict-CSP QR preview, isolated focus chronometer, and opt-in RAM clipboard history.', 'quiet'),
      offlineNotice,
      calcRow,
      row(calcBtn),
      unitValRow,
      unitFromRow,
      unitToRow,
      row(unitBtn),
      tzRow,
      row(tzBtn),
      dateStartRow,
      dateEndRow,
      row(dateBtn),
      currAmtRow,
      currFromRow,
      currToRow,
      currRatesRow,
      row(currBtn),
      statusEl,
      h('Calculation & Converter Output'),
      calcOut,
      h('Offline QR SVG Preview'),
      qrRow,
      row(qrBtn),
      qrOut,
      h('Focus Chronometer'),
      chronNameRow,
      row(chronCreateBtn, chronStartBtn, chronPauseBtn, chronResumeBtn, chronLapBtn, chronResetBtn),
      chronOut,
      h('RAM-Only Clipboard History'),
      clipNotice,
      clipPushRow,
      row(clipToggleBtn, clipPushBtn, clipClearBtn),
      clipOut
    )
    return [section]
  }

  return { panel }
}

export const buildFilesPanel = renderFilesPanel
export const createFilesPanel = renderFilesPanel
export const buildOfficePanel = renderOfficePanel
export const createOfficePanel = renderOfficePanel
export const buildCommsPanel = renderCommsPanel
export const createCommsPanel = renderCommsPanel
export const buildUtilsPanel = renderUtilsPanel
export const createUtilsPanel = renderUtilsPanel
