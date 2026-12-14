## Appendix A — Canonical 620-row design catalog (exact S06 rows)

These rows are copied from the checksum-verified S06 attachment, not from the live registry. No readiness is inferred. Model and tool examples retain dated source status; read 02 for current candidate checks. Scope, authority, operation-level verifier and S02 corrections override older hints.

| ID | Capability | Level / resources | Example route / family | Input → output | Proposed minimum proof | Research tracks |
|---|---|---|---|---|---|---|
| HIVE-001 | Basic arithmetic and scientific calculator | L1 / C | `utility` — Calculator / Python math | Expression → numeric result | known arithmetic, domain errors, precision tolerance | T50 |
| HIVE-002 | Convert units and measurements | L1 / C | `utility` — Unit converter | Value + units → converted value | dimension compatibility and round-trip | T50 |
| HIVE-003 | Convert currencies using current rates | L1 / N | `utility` — Currency converter / rates service | Currency pair + amount + rate timestamp → quote | dated source and recomputed conversion | T50 |
| HIVE-004 | Set timers and stopwatches | L1 / C | `utility` — Clock app | Duration + start → timer | elapsed monotonic time within tolerance | T50 |
| HIVE-005 | Set alarms and recurring reminders | L1 / C | `utility` — Clock / scheduler | Recurrence + timezone → alarm receipt | DST, reboot and duplicate-fire tests | T50, T78 |
| HIVE-006 | Check local and international time | L1 / C | `utility` — Clock / time-zone database | Zone + timestamp → local time | known timezone/DST fixture | T50 |
| HIVE-007 | Generate random numbers and passwords | L1 / C | `utility` — System CSPRNG / password generator | Length + entropy policy → secret/random sample | CSPRNG use, no secret in log | T50, T77 |
| HIVE-008 | Take screenshots and annotate them | L1 / C | `desktop` — Snipping Tool | Window + annotation → image | bounds, readable mark and unchanged original | T50 |
| HIVE-009 | Record a short screen clip | L1 / C | `video` — Screen recorder | Window + duration → clip | decodes, timestamps and duration | T50 |
| HIVE-010 | Read and generate QR codes | L1 / C | `utility` — QR reader / generator | Payload or image → QR or decoded text | round-trip including Unicode | T50 |
| HIVE-011 | Calculate dates and elapsed durations | L1 / C | `utility` — Calendar calculator | Date pair + timezone → elapsed duration | leap-day and DST fixtures | T50 |
| HIVE-012 | Convert text encodings and number bases | L1 / C | `utility` — Python / encoding utility | Bytes + encoding/base → converted data | round-trip and invalid-input errors | T50 |
| HIVE-013 | Use a clipboard history and text snippets | L1 / C | `desktop` — Clipboard manager | Selected snippets → saved/recalled entry | order and explicit sensitive-content exclusion | T50, T77 |
| HIVE-014 | Configure keyboard shortcuts and macros | L1 / C | `desktop` — AutoHotkey | Shortcut + scoped action → binding | collision detection and activation receipt | T50, T77 |
| HIVE-015 | Print or scan a document | L1 / D | `desktop` — Print / scan utility | Document or scanner + options → spool receipt/scan | page count and device status | T50, T77, T84 |
| HIVE-016 | Connect and manage peripheral devices | L1 / D | `inventory` — Windows Settings / device utility | Device ID + operation → state | supported-device check and reconnect test | T50, T77 |
| HIVE-017 | Automate repeated desktop clicks and keystrokes | L2 / C | `desktop` — AutoHotkey + Task Scheduler | Action list + target → macro receipt | correct target, cancellation, final state | T50, T36, T77, T78, T84 |
| HIVE-018 | Extract text from an ordinary screenshot | L3 / C | `ocr` — Tesseract OCR | Screenshot → text with boxes | character error against labeled fixture | T50 |
| HIVE-019 | Explain and walk through an unfamiliar desktop interface | L5 / H | `desktop` — Small vision-language model + screenshot/UI automation | Screenshot/tree + question → grounded guidance | each claimed element exists, no unauthorized click | T50, T16, T36, T84 |
| HIVE-020 | Build a customized multi-app desktop workflow from a request | L6 / H | `orchestration` — Coordinator + desktop agents + UI automation | User goal + allowed apps → tested workflow | DAG, dry-run and real staged state assertions | T50, T17, T25, T34, T36, T77, T84, T89 |
| HIVE-021 | Browse, rename and move files | L1 / C | `files` — File Explorer | Source/destination + operation → file state | hashes and collision policy | T51, T77, T81 |
| HIVE-022 | Search files by filename | L1 / C | `files` — Everything / system search | Search scope + name → matching paths | fixture recall and excluded roots | T51 |
| HIVE-023 | Compress and extract archives | L1 / C | `files` — 7-Zip | Files/archive + options → archive/extraction | hash round-trip and traversal rejection | T51, T40 |
| HIVE-024 | Calculate file checksums | L1 / C | `files` — PowerShell Get-FileHash | File + algorithm → digest | known-answer test | T51, T40, T79 |
| HIVE-025 | Find byte-identical duplicates | L1 / C | `files` — dupeGuru / hash utility | Scoped paths → duplicate groups | byte compare, no deletion | T51, T40, T77 |
| HIVE-026 | Measure disk usage by folder | L1 / C | `files` — TreeSize / WinDirStat | Scope → usage report | allocated/logical distinction, inaccessible paths listed | T51 |
| HIVE-027 | Batch rename files by deterministic rules | L1 / C | `files` — Bulk Rename Utility | Rename rules + list → rename plan/receipt | uniqueness and reversible map | T51, T77 |
| HIVE-028 | Synchronize two folders | L1 / C | `files` — FreeFileSync | Two roots + sync policy → diff/receipt | hash parity and conflict handling | T51, T40, T77, T78, T81 |
| HIVE-029 | Encrypt files or archives | L1 / C | `files` — 7-Zip / age | Files + key reference → ciphertext | decrypt round-trip, secrets excluded | T51, T40, T77, T81 |
| HIVE-030 | Create a versioned local backup | L3 / C | `backup` — restic / backup suite | Source roots + retention → backup snapshot | restore sample and manifest | T51, T40, T77, T78, T79, T81, T88 |
| HIVE-031 | Restore files from a verified backup | L3 / C | `backup` — restic / backup suite | Snapshot + target → restored files | original hashes and metadata | T51, T40, T77, T78, T79, T81, T88 |
| HIVE-032 | Create a full disk image | L3 / D | `backup` — Disk imaging software | Owned disk + target → image | image verification and space preflight | T51, T40, T77 |
| HIVE-033 | Attempt deleted-file recovery on owned media | L3 / D | `backup` — PhotoRec / TestDisk | Read-only owned media → recovered copies | never write source, integrity labeled | T51, T40, T77 |
| HIVE-034 | Inspect drive health and SMART data | L1 / D | `inventory` — CrystalDiskInfo / smartctl | Drive ID → health report | SMART fixture and unsupported status | T51, T40 |
| HIVE-035 | Extract and catalog file metadata | L2 / C | `files` — ExifTool + SQLite | Paths → typed metadata index | known tags and canonical paths | T51 |
| HIVE-036 | Detect visually similar media | L3 / H | `vision` — Perceptual hashing / embedding search | Image set → similarity groups | labeled positives/negatives, no deletes | T51 |
| HIVE-037 | Organize documents by inferred subject | L4 / H | `files` — Small LLM + file index + metadata rules | Documents + taxonomy → proposed folders/tags | held-out labels and no move by default | T51, T16, T33 |
| HIVE-038 | Summarize an archive into a searchable catalog | L5 / H | `memory` — Small LLM + OCR + document index | Archive + scope → indexed summaries | citations, coverage and OCR error sample | T51, T30, T33, T36 |
| HIVE-039 | Prepare a non-destructive storage reclamation report | L5 / H | `files` — Small LLM + inventory scanner + dependency analysis | Inventory + protected roots → reclamation proposal | dependency exclusions and bytes counted once | T51, T40, T77, T87 |
| HIVE-040 | Consolidate interdependent software repositories without losing assets | L6 / H | `orchestration` — Coordinator + dependency agents + Git + backup tests | Repo set + dependency constraints → consolidation patch/manifest | backups, build tests, MOM dependencies unchanged | T51, T17, T36, T40, T77, T78, T79, T86, T89 |
| HIVE-041 | Write and edit plain text | L1 / C | `text` — Notepad / text editor | Text + edits → saved text | encoding and exact diff | T52 |
| HIVE-042 | Format a letter or resume | L3 / C | `documents` — Word / LibreOffice Writer | Resume/letter data + template → document | required fields, visual bounds | T52 |
| HIVE-043 | Create and read PDFs | L1 / C | `documents` — PDF viewer / print-to-PDF | Document or PDF → view/export | page count and parse/render | T52, T79, T84 |
| HIVE-044 | Merge and split PDFs | L1 / C | `documents` — PDF utility | PDFs + page ranges → PDF | page order and input integrity | T52 |
| HIVE-045 | Fill and sign PDF forms | L1 / C | `documents` — PDF form reader / signature tool | PDF + fields + authorized signature → filled form | correct fields and signature verification if applicable | T52, T77 |
| HIVE-046 | Create slide presentations | L3 / C | `documents` — PowerPoint / Impress | Slide brief/template → deck | slide count, text bounds and render | T52 |
| HIVE-047 | Generate mailing labels and form letters | L2 / C | `documents` — Spreadsheet + mail merge | Records + merge template → document batch | one record per result, no wrong recipients | T52 |
| HIVE-048 | Compare two document revisions | L1 / C | `documents` — Document diff utility | Two revisions → diff | seeded changes found | T52 |
| HIVE-049 | Convert Markdown to HTML or PDF | L1 / C | `documents` — Pandoc | Markdown + format → HTML/PDF | headings, links and rendering | T52, T79 |
| HIVE-050 | Typeset mathematical papers | L3 / C | `documents` — LaTeX toolchain | TeX source → PDF | compile and reference resolution | T52, T79 |
| HIVE-051 | Design a magazine or book layout | L3 / C | `documents` — Scribus / InDesign | Content + layout → publication file | preflight fonts, bleed and overflow | T52, T79 |
| HIVE-052 | Convert and manage ebooks | L3 / C | `documents` — Calibre | Ebook + format → converted book | metadata and chapter navigation | T52, T79, T81 |
| HIVE-053 | Transcribe scans into searchable PDFs | L3 / C | `documents` — OCRmyPDF / OCR suite | Scan PDF → searchable copy | OCR ground truth sample, pages unchanged | T52 |
| HIVE-054 | Draft emails and letters from a brief | L4 / H | `text` — Small LLM + text editor | Brief + audience → draft | required content and no send | T52, T16, T77, T84 |
| HIVE-055 | Proofread and improve prose | L4 / H | `text` — Small LLM + diff editor | Text + constraints → revised text/diff | meaning preservation and tracked edits | T52, T16 |
| HIVE-056 | Translate short documents with formatting checks | L5 / H | `translation` — Small LLM + document parser + translation model | Document + target language → translated document | structural parity and bilingual sample | T52, T85 |
| HIVE-057 | Create a presentation from supplied source material | L5 / H | `documents` — Small LLM + slide generation API | Sources + slide outline → rendered deck | source trace and overflow check | T52 |
| HIVE-058 | Generate technical documentation from a codebase | L5 / H | `code` — Small LLM + source parser + documentation builder | Repo snapshot → docs | referenced symbols exist and examples compile | T52, T30, T79 |
| HIVE-059 | Write a long manuscript with continuity management | L6 / H | `text` — Coordinator + outline/editor agents + versioned manuscript | Manuscript brief + canon → chapters | continuity ledger, sampled consistency and versioning | T52, T17 |
| HIVE-060 | Assemble a publication-ready research report from multiple sources | L6 / H/N | `research` — Coordinator + research/writing agents + citation/typesetting tools | Source set + claim rules → report | citation entailment, source coverage, render | T52, T17, T30, T43, T79, T86 |
| HIVE-061 | Create tables and basic spreadsheets | L3 / C | `spreadsheet` — Excel / Calc | Schema + cells → workbook | data types and formula recalculation | T53 |
| HIVE-062 | Calculate percentages and financial ratios | L1 / C | `utility` — Calculator | Values + formula → ratios | independently computed known cases | T53 |
| HIVE-063 | Build a household monthly budget | L3 / C | `spreadsheet` — Excel / Calc | Income/costs + period → budget | category sums reconcile | T53 |
| HIVE-064 | Track expenses manually | L3 / C | `spreadsheet` — Spreadsheet / budgeting software | Transactions + categories → expense ledger | totals, duplicates flagged | T53 |
| HIVE-065 | Calculate loan repayment and amortization | L1 / C | `utility` — Amortization calculator | Principal/rate/term → amortization schedule | independent formula and ending balance | T53 |
| HIVE-066 | Estimate compound interest under stated assumptions | L1 / C | `utility` — Financial calculator | Principal/rate/period → projection | known-answer compounding | T53 |
| HIVE-067 | Reconcile bank statements from exported files | L2 / C | `spreadsheet` — CSV import + matching script | Two statements → match/discrepancy report | fixture precision and conserved totals | T53, T77 |
| HIVE-068 | Create pivot tables and charts | L3 / C | `spreadsheet` — Excel / Calc | Table + group axes → pivot/chart | totals match raw input | T53 |
| HIVE-069 | Clean inconsistent tabular entries | L2 / C | `spreadsheet` — Python csv + validation rules | Messy table + rules → cleaned table | schema and before/after rejects | T53 |
| HIVE-070 | Convert CSV, JSON and spreadsheet formats | L1 / C | `data` — Data conversion utility | Input file + target format → converted file | row count, types and null parity | T53 |
| HIVE-071 | Perform inventory count reconciliation | L2 / C | `spreadsheet` — Spreadsheet + reconciliation script | Stock ledger + count → discrepancy report | quantity reconciliation | T53 |
| HIVE-072 | Generate invoices and quotations | L2 / C | `spreadsheet` — Template engine + calculation script | Items/taxes/rates → invoice | cent rounding and unique invoice ID | T53 |
| HIVE-073 | Track subscriptions and renewal dates | L2 / C | `spreadsheet` — Spreadsheet + reminders | Subscription list → schedule | date recurrence and cancel status | T53, T77, T78 |
| HIVE-074 | Estimate taxes from user-supplied rules and figures | L3 / C | `spreadsheet` — Tax software / spreadsheet | User-supplied tax rules + figures → estimate | rule version and independently checked totals | T53 |
| HIVE-075 | Create an interactive financial scenario model | L3 / C | `spreadsheet` — Excel / Calc | Inputs + assumptions → scenario workbook | formula consistency and sensitivity | T53 |
| HIVE-076 | Extract invoice fields and flag discrepancies | L5 / H | `documents` — Small LLM + OCR + accounting parser | Invoice scan + expected ledger → fields/discrepancies | labeled extraction and amount reconciliation | T53, T77 |
| HIVE-077 | Explain an unfamiliar spreadsheet and its formulas | L5 / H | `spreadsheet` — Small LLM + spreadsheet parser | Workbook → formula explanation | actual cell references and recalculated examples | T53 |
| HIVE-078 | Build an audited multi-sheet cash-flow model | L5 / H | `spreadsheet` — Small LLM + spreadsheet engine + formula tests | Assumptions → cash-flow workbook | balances roll and stress scenarios | T53 |
| HIVE-079 | Analyze spending patterns and categorize transactions | L5 / H | `spreadsheet` — Small LLM + local transaction analytics | Transactions → category trends | totals reconcile, unknown category visible | T53, T77 |
| HIVE-080 | Produce a business financial forecast with competing scenarios | L6 / H | `spreadsheet` — Coordinator + finance/validation agents + statistical tools | Forecast inputs + scenarios → model/report | uncertainty, backtest and independent math | T53, T17, T87 |
| HIVE-081 | Send and receive email | L1 / N | `communication` — Email client | Account scope + message → send/receive receipt | authorized recipient and message ID | T54, T36, T77 |
| HIVE-082 | Send instant messages | L1 / N | `communication` — Messaging client | Contact + message → delivery receipt | correct recipient and provider status | T54, T77 |
| HIVE-083 | Manage contacts and address books | L1 / C | `personal` — Contacts app | Contact record → address book entry | dedupe and export fidelity | T54, T77, T81 |
| HIVE-084 | Maintain a calendar and appointments | L1 / C | `personal` — Calendar app | Event + timezone → calendar entry | recurrence/DST and conflict behavior | T54, T77, T81, T84 |
| HIVE-085 | Create task lists and checklists | L1 / C | `personal` — Todo app | Items + due dates → task list | persisted state and ordering | T54 |
| HIVE-086 | Maintain a personal journal | L1 / C | `personal` — Notes app | Entry + privacy setting → journal record | retrieval and encryption boundary | T54, T77, T81 |
| HIVE-087 | Organize notes into notebooks and links | L3 / C | `personal` — Obsidian / local knowledge app | Notes + links → notebook | link resolution and export | T54, T33, T81 |
| HIVE-088 | Track time spent on projects | L1 / C | `personal` — Time tracker | Task ID + clock → time log | start/stop durations and no double count | T54 |
| HIVE-089 | Manage recurring chores and routines | L2 / C | `personal` — Task list + scheduler | Routine + recurrence → schedule | missed-run behavior and dedupe | T54, T78 |
| HIVE-090 | Schedule a meeting across calendars | L2 / N | `personal` — Calendar APIs + availability script | Attendees + free/busy → proposed slots | timezone, availability and authorization | T54, T77, T78, T84 |
| HIVE-091 | Sort email using explicit rules | L1 / N | `communication` — Email client filters | Mail rules + fixture → labeled mail | no unintended deletes | T54, T77 |
| HIVE-092 | Summarize a received email thread | L4 / H/N | `communication` — Small LLM + authorized mail reader | Thread + scope → summary | message-level trace, no send | T54, T16, T30, T33, T36, T77 |
| HIVE-093 | Draft context-aware replies without sending | L4 / H/N | `communication` — Small LLM + mail reader + text template | Thread + reply goal → draft | recipient/context checks and no send | T54, T16, T36, T77 |
| HIVE-094 | Extract tasks and dates from messages | L4 / H | `personal` — Small LLM + task/calendar parser | Messages → task/date candidates | date evidence and ambiguity flags | T54 |
| HIVE-095 | Convert scattered notes into a daily plan | L4 / H | `personal` — Small LLM + notes + task list | Notes + constraints → daily plan | feasible duration and all required items | T54, T33, T84 |
| HIVE-096 | Search personal notes by meaning | L3 / H | `memory` — Embedding index / semantic search | Query + local corpus → ranked notes | relevance@k and access scope | T54, T33, T81 |
| HIVE-097 | Prepare a meeting agenda from related records | L5 / H/N | `personal` — Small LLM + retrieval index + calendar reader | Meeting + records → agenda | citations and duration budget | T54, T30, T33, T77 |
| HIVE-098 | Produce minutes and action items from a recording | L5 / H | `audio` — Small LLM + speech recognition | Consented recording → minutes/tasks | speaker/time anchors and action accuracy | T54, T77 |
| HIVE-099 | Coordinate multiple projects and resolve schedule conflicts | L6 / H/N | `orchestration` — Coordinator + project agents + constraint scheduler | Projects + deadlines → feasible schedule | dependency and conflict constraints | T54, T17, T30, T77, T78, T80, T87, T89 |
| HIVE-100 | Manage a delegated personal-assistant workflow with explicit permissions | L6 / H/N | `orchestration` — Coordinator + mail/calendar/task agents + audit log | Delegation policy + goal → workflow/receipts | allowed operations only and no duplicate sends | T54, T17, T30, T33, T36, T77, T78, T80, T84, T86, T89 |
| HIVE-101 | Browse websites and read articles | L1 / N | `browser` — Web browser | URL + session scope → page view | origin and permission boundary | T55, T36 |
| HIVE-102 | Search the web for a specific fact | L1 / N | `browser` — Search engine | Query + date constraints → ranked results | source/date relevance sample | T55 |
| HIVE-103 | Download an authorized file from a URL | L1 / N | `browser` — Browser / curl | URL + output scope → downloaded file | size/type/hash and redirects policy | T55, T36, T77 |
| HIVE-104 | Read RSS feeds and newsletters | L1 / N | `browser` — RSS reader | Feed URLs → entries | freshness and unique IDs | T55 |
| HIVE-105 | Save bookmarks and offline pages | L1 / C/N | `browser` — Browser | URL + tags → bookmark/offline page | retrieval and provenance | T55, T81 |
| HIVE-106 | Compare product specifications manually | L1 / N | `browser` — Browser | Products + criteria → comparison | model identifiers and dated sources | T55 |
| HIVE-107 | Archive an authorized web page | L1 / N | `browser` — SingleFile / wget | Authorized URL → archive | render/asset coverage and snapshot timestamp | T55, T77 |
| HIVE-108 | Extract structured tables from web pages | L2 / N | `browser` — HTTP client + HTML parser | URL + table schema → rows | fixture cell and header fidelity | T55, T36, T77 |
| HIVE-109 | Monitor an RSS feed for matching terms | L2 / N | `browser` — Feed parser + scheduler | Feed + rule → notifications | seeded events once, latency measured | T55, T77, T78 |
| HIVE-110 | Check broken links on a website | L2 / N | `webdev` — Crawler + link checker | Site scope → link status report | correct codes and crawl bounds | T55, T77 |
| HIVE-111 | Retrieve public government datasets | L2 / N | `data` — HTTP client + data parser | Public dataset ID → dataset+metadata | checksum/version/schema | T55 |
| HIVE-112 | Search and filter downloaded papers | L3 / C | `research` — Zotero / literature index | Paper corpus + query → ranked bibliography | known paper retrieval | T55, T79 |
| HIVE-113 | Compare multiple news reports on one event | L5 / H/N | `research` — Small LLM + retrieval + source attribution | Articles + event → comparison | event dates and conflicting claims attributed | T55, T36, T85 |
| HIVE-114 | Summarize a web page with source excerpts | L4 / H/N | `research` — Small LLM + authorized browser reader | Page + scope → summary | quote/span accuracy and untrusted-content isolation | T55, T36 |
| HIVE-115 | Extract structured facts from multiple pages | L5 / H/N | `research` — Small LLM + parser + schema validator | Pages + schema → records | source evidence per field and nulls explicit | T55, T36 |
| HIVE-116 | Track public product prices across retailers | L2 / N | `business` — Approved APIs + scheduled comparator | Products + approved sources → price history | SKU/currency/date and rate limits | T55, T77, T78 |
| HIVE-117 | Compare terms across service providers | L5 / H/N | `research` — Small LLM + document parser + source records | Provider terms + criteria → comparison | cited clauses and version dates | T55, T77 |
| HIVE-118 | Generate an evidence-backed literature review | L6 / H/N | `research` — Coordinator + research agents + citation manager | Research question + sources → literature review | claim-evidence ledger and contradiction checks | T55, T17, T27, T30, T36, T43, T79, T87 |
| HIVE-119 | Investigate conflicting claims using primary sources | L6 / H/N | `research` — Coordinator + retrieval and verification agents | Conflicting assertions + sources → evidence report | source independence and unresolved claims | T55, T17, T30, T36, T43, T79 |
| HIVE-120 | Maintain a continuously updated evidence knowledge base | L6 / H/N | `research` — Coordinator + bounded ingestion agents + versioned search index | Feed rules + corpus → versioned updates | provenance, dedupe and retraction propagation | T55, T17, T23, T27, T30, T33, T36, T77, T78, T79, T86, T88, T89 |
| HIVE-121 | Read digital textbooks and course materials | L1 / C | `education` — PDF / ebook reader | Book file → readable session | chapter/page navigation | T56, T81 |
| HIVE-122 | Make and review flashcards | L1 / C | `education` — Anki | Card set + schedule → review record | due-date and score correctness | T56 |
| HIVE-123 | Practice typing speed and accuracy | L1 / C | `education` — Typing tutor | Typing text → speed/accuracy | independent count | T56 |
| HIVE-124 | Use a bilingual dictionary | L1 / C | `education` — Offline dictionary | Word + language → definition | source and language match | T56 |
| HIVE-125 | Solve and graph algebraic expressions | L3 / C | `education` — GeoGebra / CAS | Expression → solution/plot | symbolic/numeric cross-check | T56 |
| HIVE-126 | Explore interactive geometry | L3 / C | `education` — GeoGebra | Geometry constraints → construction | invariant distances/angles | T56 |
| HIVE-127 | Practice programming exercises | L3 / C | `education` — IDE / exercise runner | Exercise + submission → feedback | hidden unit tests | T56 |
| HIVE-128 | Learn through interactive course videos | L1 / C/N | `education` — Media player / course platform | Course media → playback | seek and captions work | T56 |
| HIVE-129 | Read text aloud | L3 / H | `audio` — Local text-to-speech engine | Text + voice → speech file | intelligibility sample and duration | T56, T77, T84 |
| HIVE-130 | Dictate text using speech recognition | L3 / H/D | `audio` — Whisper / local ASR | Consented audio → transcript | word error on labeled sample | T56, T77, T83, T84 |
| HIVE-131 | Magnify content and apply accessibility contrast | L1 / C | `desktop` — OS accessibility settings | Accessibility options → display state | keyboard navigation and contrast checks | T56, T84 |
| HIVE-132 | Navigate a PC with voice commands | L2 / H/D | `desktop` — Speech command tool + OS shortcuts | Voice command + allowlist → action | false trigger rate and deny unsupported | T56, T77, T83, T84 |
| HIVE-133 | Generate quiz questions from supplied notes | L4 / H | `education` — Small LLM + flashcard exporter | Notes + topic → quiz deck | answer supported by source and duplicate checks | T56, T16 |
| HIVE-134 | Explain a lesson at a requested reading level | L4 / H | `education` — Small LLM + retrieved lesson text | Lesson + level → explanation | fact preservation and readability sample | T56, T16, T84 |
| HIVE-135 | Practice a foreign-language conversation | L4 / H | `translation` — Small LLM + chat interface | Dialogue scenario + language → practice session | language correctness and feedback sample | T56, T85 |
| HIVE-136 | Provide real-time bilingual captions | L5 / H/D | `translation` — Small LLM + ASR + translation model | Audio + target language → timestamped translated captions | WER/translation and latency | T56, T77, T83, T84, T85 |
| HIVE-137 | Tutor mathematical work with symbolic verification | L5 / H | `science` — Small LLM + SymPy / CAS | Math question + working → tutored solution | solver equivalence and step checks | T56 |
| HIVE-138 | Create an adaptive study plan from assessment results | L5 / H | `education` — Small LLM + progress database + quiz engine | Assessment + schedule → study plan | prerequisite and progress rules | T56, T33, T45 |
| HIVE-139 | Create an accessible version of a multimedia lesson | L5 / H | `documents` — Small LLM + ASR + OCR + caption editor | Lesson media → captioned/accessible version | timing, text and assistive review | T56, T77, T84 |
| HIVE-140 | Build a personalized interactive course with validated exercises | L6 / H | `education` — Coordinator + subject/content/testing agents + course platform | Course brief + objectives → interactive course | exercise correctness and outcome coverage | T56, T17, T30, T33, T84, T86 |
| HIVE-141 | Sort and filter structured data | L1 / C | `data` — Spreadsheet / CSV utility | Table + predicates → filtered/sorted rows | expected ordering and counts | T57 |
| HIVE-142 | Create a relational database | L3 / C | `data` — SQLite / PostgreSQL | Schema + records → database | constraints and transaction tests | T57 |
| HIVE-143 | Run SQL queries and joins | L3 / C | `data` — SQLite / database client | DB + SQL → rows | known-answer queries and read/write policy | T57 |
| HIVE-144 | Import large structured datasets | L3 / C | `data` — DuckDB / Polars | Dataset + schema → imported table | counts and bad-row report | T57 |
| HIVE-145 | Validate schemas and data types | L2 / C | `data` — Python + schema validator | Data + schema → validation results | seeded invalid types/fields | T57, T41 |
| HIVE-146 | Join and deduplicate disparate tables | L3 / C | `data` — DuckDB / Polars | Tables + keys → joined/deduped table | cardinality and conserved records | T57 |
| HIVE-147 | Compute summary statistics | L3 / C | `data` — R / pandas | Data + measures → statistics | cross-check against trusted library | T57, T32 |
| HIVE-148 | Visualize distributions and trends | L3 / C | `data` — Matplotlib / R | Data + plot spec → chart | values and labels match dataset | T57 |
| HIVE-149 | Build an interactive dashboard | L3 / C | `data` — Power BI / Streamlit | Data + dashboard spec → interactive dashboard | filters and data reconciliation | T57 |
| HIVE-150 | Analyze correlations and regression models | L3 / C | `data` — statsmodels / R | Data + regression spec → fit/diagnostics | residuals and reproducibility | T57, T32 |
| HIVE-151 | Forecast time-series data | L3 / C | `data` — statsmodels / forecasting library | Series + horizon → forecast | rolling-origin error and interval coverage | T57, T32 |
| HIVE-152 | Run clustering and anomaly detection | L3 / C | `data` — scikit-learn | Data + method → clusters/anomalies | known synthetic structure, stability | T57 |
| HIVE-153 | Train and evaluate a tabular classifier | L3 / H | `data` — scikit-learn / XGBoost | Labeled data → classifier | sealed split, baseline and leakage checks | T57, T32 |
| HIVE-154 | Perform spatial joins and GIS analysis | L3 / C | `gis` — QGIS | Geodata + CRS → spatial join | known locations and CRS consistency | T57 |
| HIVE-155 | Process satellite imagery and raster layers | L3 / H | `gis` — QGIS / GDAL | Raster + geometry → processed raster | pixel/coordinate fixture | T57 |
| HIVE-156 | Turn natural-language questions into checked SQL | L5 / H | `data` — Small LLM + read-only SQL validator + database | Natural-language query + schema → read-only SQL/results | expected answers and deny writes | T57, T30, T36, T41, T77 |
| HIVE-157 | Generate narrative insights from computed statistics | L5 / H | `data` — Small LLM + statistical engine | Stats + question → narrative | every numeric claim recalculated | T57, T30 |
| HIVE-158 | Automate data quality monitoring and reporting | L5 / H | `data` — Small LLM + validation framework + scheduler | Data checks + schedule → quality alerts | seeded anomalies and no duplicates | T57, T78, T80 |
| HIVE-159 | Design and migrate a multi-source data warehouse | L6 / H | `data` — Coordinator + data engineering/test agents + SQL tools | Source systems + migration spec → warehouse | row reconciliation, rollback and schema tests | T57, T17, T77, T86, T89 |
| HIVE-160 | Analyze a complex dataset with independent hypothesis checks | L6 / H | `data` — Coordinator + statistics/domain/reviewer agents + notebooks | Dataset + hypotheses → analysis | preregistered tests, multiple-testing and reproducibility | T57, T17, T18, T32, T43, T86, T87 |
| HIVE-161 | Write and execute a simple script | L1 / C | `code` — Python / PowerShell | Script spec + inputs → script/run output | known input-output and sandbox | T58, T36, T77 |
| HIVE-162 | Edit and navigate source code | L3 / C | `code` — VS Code / IDE | Repo + navigation query → code location/edit | symbol exists and diff correct | T58 |
| HIVE-163 | Compile a native program | L3 / C | `code` — CMake / compiler | Source + build config → binary | clean build and smoke test | T58 |
| HIVE-164 | Use Git for version control | L1 / C | `code` — Git | Repo + operation → Git state | commit/diff/branch verified | T58, T77, T79 |
| HIVE-165 | Apply formatting and static lint checks | L2 / C | `code` — Formatter + linter | Source + style rules → lint/format report | idempotence and test parity | T58 |
| HIVE-166 | Install and lock software dependencies | L1 / C/N | `code` — Package manager | Manifest + lock policy → dependency lock | reproducible install and license report | T58, T13, T28, T36, T77, T79 |
| HIVE-167 | Run automated unit tests | L2 / C | `code` — Test runner + command script | Code + tests → test report | exit status and seeded failure | T58, T41 |
| HIVE-168 | Debug a program with breakpoints | L3 / C | `code` — IDE debugger | Program + breakpoint → debugging trace | stack/variable fixture | T58 |
| HIVE-169 | Profile execution speed and memory | L3 / C | `code` — Profiler | Workload + profiler → profile | measured hotspot and repeatability | T58, T87 |
| HIVE-170 | Generate a code coverage report | L2 / C | `code` — Test runner + coverage utility | Tests + source → coverage report | expected covered/uncovered fixtures | T58, T80 |
| HIVE-171 | Build reusable libraries and packages | L3 / C | `code` — Language build system | Library source + manifest → package | install and public API smoke | T58, T79 |
| HIVE-172 | Generate routine code from a precise description | L4 / H | `code` — Small coding LLM + editor + test runner | Function spec → routine code patch | hidden tests and lint | T58, T15, T16, T21, T30, T36 |
| HIVE-173 | Explain a stack trace and propose a patch | L4 / H | `code` — Small coding LLM + log reader + Git diff | Stack trace + repo slice → patch proposal | reproducer fails before/passes after | T58, T30 |
| HIVE-174 | Generate tests from a function specification | L4 / H | `code` — Small coding LLM + test framework | Function spec → test suite | mutation/negative case catches defects | T58, T16, T21, T30, T41 |
| HIVE-175 | Refactor a module while preserving behavior | L5 / H | `code` — Small coding LLM + AST tools + regression tests | Module + constraints → refactor | regression and public API preservation | T58, T30, T36 |
| HIVE-176 | Optimize a measured performance bottleneck | L5 / H | `code` — Small coding LLM + profiler + benchmark suite | Profile + target → optimized patch | paired timing and no regressions | T58, T15, T87 |
| HIVE-177 | Audit dependencies and remediate known vulnerabilities | L5 / H/N | `code` — Small coding LLM + SCA scanner + tests | Manifest + advisory evidence → remediation | pinned scan, regression, false positives | T58, T36, T77, T79 |
| HIVE-178 | Implement a multi-module feature from requirements | L6 / H | `code` — Coordinator + coding/test/reviewer agents + Git | Feature + interfaces → integrated patch | component and integration tests | T58, T15, T17, T18, T30, T34, T36, T43, T78, T79 |
| HIVE-179 | Migrate a legacy application to a new architecture | L6 / H | `code` — Coordinator + migration agents + dependency graph + tests | Legacy app + migration constraints → migrated artifact | equivalence and rollback | T58, T17, T30, T36, T77 |
| HIVE-180 | Turn an ambiguous product idea into a tested software release | L6 / H | `code` — Coordinator + planning/design/coding/QA agents + build tools | Product brief → release candidate | requirements trace, independent install/runtime tests | T58, T15, T17, T18, T21, T27, T30, T34, T36, T43, T77, T79, T86, T87, T89 |
| HIVE-181 | Create a static HTML page | L1 / C | `webdev` — Text editor / browser | HTML spec → page | HTML parse and browser smoke | T59 |
| HIVE-182 | Style a responsive web layout | L2 / C | `webdev` — HTML/CSS tools + browser | Layout + viewports → CSS/page | overflow and responsive screenshots | T59 |
| HIVE-183 | Host a local static web server | L1 / C | `webdev` — Python http.server | Site root + port → server | known HTTP response and local bind | T59, T77 |
| HIVE-184 | Create and test HTTP requests | L1 / C/N | `webdev` — curl / API client | URL + request config → response | status/schema and redacted secrets | T59, T36, T77 |
| HIVE-185 | Develop a browser-based interactive app | L3 / C | `webdev` — JavaScript framework / build system | UI spec + state → web app | interaction and state tests | T59 |
| HIVE-186 | Build a web API with database access | L3 / C | `webdev` — FastAPI / web framework | API schema + DB → service | contract and transaction tests | T59, T77 |
| HIVE-187 | Implement user authentication with maintained libraries | L3 / C | `webdev` — Web framework / auth library | Auth policy + test users → auth layer | negative authorization and expiry | T59, T36, T41, T77 |
| HIVE-188 | Create a progressive web app | L3 / C | `webdev` — PWA tooling | Web app + manifest → PWA | offline and cache-update tests | T59, T79 |
| HIVE-189 | Run services in containers | L3 / C | `services` — Docker / Podman | Image + config → container | healthcheck and constrained mounts | T59, T36, T77 |
| HIVE-190 | Configure a reverse proxy and TLS | L3 / C/N | `services` — Caddy / Nginx | Domains + config → proxy/TLS route | cert and route tests | T59, T77 |
| HIVE-191 | Publish a static site to hosting | L2 / N | `services` — Git + deployment CLI | Build + authorized target → deploy receipt | staging hash and rollback | T59, T77, T79 |
| HIVE-192 | Configure a domain and DNS records | L1 / N | `network` — DNS management interface | DNS change + zone → record state | lookup and TTL check | T59, T77 |
| HIVE-193 | Load-test a service you control | L3 / C | `services` — k6 / Locust | Owned endpoint + load profile → metrics | latency/error and rate cap | T59, T77, T87 |
| HIVE-194 | Monitor application uptime and metrics | L3 / C/N | `telemetry` — Prometheus / monitoring suite | Service + thresholds → monitoring | seeded outage and alert dedupe | T59, T77, T80, T88 |
| HIVE-195 | Generate a reusable UI component from a spec | L4 / H | `webdev` — Small coding LLM + component tools | Component spec → source/preview | interaction and snapshot tests | T59, T16 |
| HIVE-196 | Repair a broken API integration | L5 / H/N | `webdev` — Small coding LLM + API debugger + contract tests | Failing API + traces → patch | mock and live authorized contract tests | T59, T30, T36, T77 |
| HIVE-197 | Implement accessibility improvements to an existing website | L5 / H | `webdev` — Small coding LLM + accessibility scanner + browser tests | Page + a11y rules → patch | automated and keyboard checks | T59, T84 |
| HIVE-198 | Automate a tested CI/CD pipeline | L5 / H/N | `webdev` — Small coding LLM + CI runner + deployment tests | Repo + release policy → CI config | green clean build and failed-test block | T59, T36, T41, T77, T78, T79 |
| HIVE-199 | Build a full-stack application with payments sandboxed | L6 / H/N | `services` — Coordinator + frontend/backend/security/test agents | App brief + sandbox payments → app | no live charges, auth and integration tests | T59, T17, T36, T77, T86, T89 |
| HIVE-200 | Design and operate a multi-service platform with rollback | L6 / H/N | `services` — Coordinator + infrastructure/coding/QA agents + containers | Services + SLO → deployment | health, recovery, migration and rollback test | T59, T17, T36, T41, T77, T78, T79, T80, T86, T87, T88, T89 |
| HIVE-201 | Create a command-line utility | L1 / C | `code` — Python / shell | CLI spec → executable command | flags/help and known input-output | T60 |
| HIVE-202 | Build a simple desktop GUI | L3 / C | `mobile` — Tkinter / Qt | GUI spec → app | interaction and accessibility smoke | T60 |
| HIVE-203 | Package a Windows executable | L3 / C | `mobile` — PyInstaller / build tools | Windows source + config → EXE | clean install/run on fixture VM | T60, T79 |
| HIVE-204 | Create a Windows installer | L3 / C | `mobile` — Inno Setup / MSIX tools | EXE + installer manifest → installer | install/uninstall and file scope | T60, T79 |
| HIVE-205 | Build a native Android application | L3 / C | `mobile` — Android Studio / Gradle | Android project → APK | Gradle receipt and emulator launch | T60, T48, T79 |
| HIVE-206 | Run an Android emulator | L3 / H | `mobile` — Android AVD | AVD config → running device | boot and adb state | T60, T48 |
| HIVE-207 | Install and inspect an APK on a test device | L2 / D | `mobile` — ADB + logcat | APK + test device → install/log receipt | package/version and crash check | T60, T36, T48, T77 |
| HIVE-208 | Build a mobile app from existing web code | L3 / C | `mobile` — Android WebView / Capacitor | Web assets + shell config → APK | offline, navigation and permissions | T60, T48, T79 |
| HIVE-209 | Implement local notifications and alarms | L3 / C/D | `mobile` — Android SDK / OS APIs | Alarm spec → notification feature | Doze/reboot/timezone tests | T60, T48, T77, T84 |
| HIVE-210 | Implement camera and microphone permissions | L3 / D | `mobile` — Android SDK / platform APIs | Permission policy → camera/mic flow | deny/revoke and runtime checks | T60, T48, T77, T84 |
| HIVE-211 | Build an offline-first mobile database | L3 / C | `mobile` — Room / SQLite | Schema + sync policy → mobile DB | offline, migration and conflict tests | T60, T48 |
| HIVE-212 | Create an app update mechanism with signed artifacts | L3 / C/N | `mobile` — Platform signing and update tools | Release manifest + signing ref → update package | signature and rollback compatibility | T60, T48, T77, T78, T79 |
| HIVE-213 | Build a responsive app prototype from a mockup | L5 / H | `mobile` — Small coding LLM + UI toolkit + screenshot tests | Mockup + target device → prototype | screenshot tolerance and interactions | T60 |
| HIVE-214 | Convert a desktop utility to a mobile interface | L5 / H | `mobile` — Small coding LLM + cross-platform SDK | Desktop spec → mobile UI | functional parity and small-screen layout | T60 |
| HIVE-215 | Automate device compatibility and layout testing | L5 / H/D | `mobile` — Small coding LLM + AVD + UI test runner | Device matrix + app → compatibility report | actual AVD results and layout diff | T60, T48, T77, T80 |
| HIVE-216 | Diagnose crashes from app logs | L5 / H | `mobile` — Small coding LLM + debugger + crash traces | Crash logs + source → patch | reproduction and regression | T60 |
| HIVE-217 | Add a validated on-device ML feature | L5 / H/D | `mobile` — Small coding LLM + ONNX / platform ML runtime | ML feature + model → mobile build | output parity, latency and battery sample | T60, T48, T77 |
| HIVE-218 | Port an existing game or app to a standalone APK | L6 / H/D | `mobile` — Coordinator + Android/build/QA agents + SDK | Existing app + target API → standalone APK | verified install, launch, gameplay/features | T60, T15, T17, T21, T30, T48, T79, T86, T89 |
| HIVE-219 | Develop and maintain a cross-platform application suite | L6 / H | `mobile` — Coordinator + platform specialists + CI + regression tests | Platform matrix + requirements → suite | shared contract and platform-specific tests | T60, T17, T48, T78, T86, T89 |
| HIVE-220 | Produce a reproducible signed release with documentation | L6 / H/N | `mobile` — Coordinator + build/security/QA agents + release tools | Source revision + signing policy → release bundle | hashes, signatures and install receipt | T60, T17, T36, T43, T77, T78, T79, T86 |
| HIVE-221 | Monitor CPU, RAM and GPU usage | L1 / C | `telemetry` — Task Manager / nvidia-smi | Process/device scope → CPU/RAM/GPU metrics | sample timestamps and tool reconciliation | T61, T19, T76, T80, T87 |
| HIVE-222 | Manage installed software and updates | L1 / C/N | `inventory` — winget / package manager | Package + policy → install/update receipt | pinned version and smoke/rollback | T61, T77 |
| HIVE-223 | Configure startup applications and services | L1 / C | `desktop` — Windows Settings / Services | App + startup policy → startup state | reboot test and reversible change | T61, T77 |
| HIVE-224 | View operating-system event logs | L1 / C | `telemetry` — Event Viewer | Log query + time range → events | timestamps and known injected event | T61, T80 |
| HIVE-225 | Create a scheduled background task | L1 / C | `orchestration` — Task Scheduler | Job spec + recurrence → scheduled job | missed run, dedupe and cancellation | T61, T35, T77, T78, T80, T88 |
| HIVE-226 | Manage local accounts and permissions | L1 / C | `security` — OS account tools | Account + permitted role → permission state | deny unauthorized and verify access | T61, T36, T77 |
| HIVE-227 | Configure a firewall rule for owned systems | L1 / C | `security` — Windows Firewall | Owned firewall rule + scope → policy receipt | allowed/blocked fixture traffic | T61, T77 |
| HIVE-228 | Diagnose DNS and basic network connectivity | L2 / N | `network` — ping + nslookup + traceroute | Host + symptom → diagnostic report | DNS/reachability distinctions | T61 |
| HIVE-229 | Transfer files across a trusted local network | L2 / N | `network` — SFTP client + server | Files + authorized endpoints → transfer receipt | checksums and host identity | T61, T77 |
| HIVE-230 | Inspect authorized network traffic | L3 / N | `network` — Wireshark | Authorized capture + filters → trace | parse fixture, minimize sensitive payload | T61, T77 |
| HIVE-231 | Run virtual machines and isolated test environments | L3 / H | `services` — Hyper-V / VirtualBox | VM spec + image → isolated VM | boot and isolation checks | T61, T36, T77 |
| HIVE-232 | Operate a Linux environment alongside Windows | L3 / C | `services` — WSL / virtual machine | Linux config → WSL/VM session | distro and filesystem boundary | T61 |
| HIVE-233 | Scan owned files for malware | L3 / C | `security` — Microsoft Defender / AV suite | Owned path + scan rules → malware report | known benign/test artifact, no live malware | T61, T36, T77 |
| HIVE-234 | Manage encrypted secrets and credentials | L3 / C | `security` — KeePassXC / credential vault | Secret + vault policy → reference | no plaintext logs, access and revocation tests | T61, T36, T77 |
| HIVE-235 | Check an owned network for exposed services | L3 / N | `security` — Authorized network inventory scanner | Owned network range → service inventory | fixture hosts and scope/rate limit | T61, T36, T77 |
| HIVE-236 | Diagnose a recurring workstation crash | L5 / H | `telemetry` — Small LLM + event logs + crash debugger | Crash logs + dumps → cause candidates | reproduce or label uncertainty | T61, T80 |
| HIVE-237 | Automate security configuration compliance checks | L5 / H | `security` — Small LLM + policy scanner + read-only audit tools | Machine policy + inventory → compliance report | seeded violation accuracy | T61, T36, T77 |
| HIVE-238 | Prepare an incident investigation timeline from authorized logs | L5 / H | `security` — Small LLM + log analyzer + evidence store | Authorized logs → timeline | clock alignment, provenance and gaps | T61, T36, T77, T80 |
| HIVE-239 | Design a tested backup and disaster recovery plan | L6 / H | `backup` — Coordinator + storage/security/recovery agents + restore tests | Backup policy + fault scenario → restore plan | restore drill and recovery measures | T61, T17, T40, T43, T77, T78, T79, T88 |
| HIVE-240 | Investigate and contain a complex incident on owned systems | L6 / H/N | `security` — Coordinator + defensive analyst agents + controlled response tools | Incident scope + evidence → containment plan/receipt | policy, safe rollback and no external scanning | T61, T17, T36, T77 |
| HIVE-241 | View and catalog photographs | L1 / C | `image` — Image viewer / catalog | Photo set + tags → catalog | counts, metadata and retrieval | T62, T81 |
| HIVE-242 | Crop, resize and rotate images | L1 / C | `image` — ImageMagick / image editor | Image + crop/size → image | dimensions and original unchanged | T62 |
| HIVE-243 | Batch convert image formats | L1 / C | `image` — ImageMagick | Images + format → batch outputs | decode and count | T62 |
| HIVE-244 | Adjust brightness, contrast and color | L3 / C | `image` — GIMP / darktable | Image + color parameters → edited image | histogram/visual bounds | T62 |
| HIVE-245 | Develop RAW photographs | L3 / C | `image` — darktable / RAW editor | RAW file + profile → developed image | color metadata and clipping checks | T62 |
| HIVE-246 | Correct lens distortion and perspective | L3 / C | `image` — darktable / photo editor | Image + lens profile → corrected image | geometry reference lines | T62 |
| HIVE-247 | Remove a background using segmentation | L3 / H | `image` — rembg | Image → foreground mask/RGBA | IoU on labeled sample | T62 |
| HIVE-248 | Restore damaged photographs | L3 / H | `image` — Photo editor / restoration model | Damaged photo + constraints → restored copy | preserved original and review artifact | T62 |
| HIVE-249 | Upscale images with a learned model | L3 / G | `image` — Real-ESRGAN / upscaler | Image + scale → upscaled image | dimensions and reference quality sample | T62 |
| HIVE-250 | Create vector logos and icon sets | L3 / C | `image` — Inkscape | Vector brief → SVG | valid paths and editable geometry | T62 |
| HIVE-251 | Draw digital illustrations and concept art | L3 / C/D | `image` — Krita / illustration editor | Illustration brief + canvas → drawing | layers/resolution and human quality rubric | T62 |
| HIVE-252 | Design posters and brand layouts | L3 / C | `image` — Graphic design editor | Layout + assets → poster | typography, bleed and overflow | T62 |
| HIVE-253 | Generate images from text prompts | L3 / G | `image` — ComfyUI / compatible diffusion model | Prompt + seed/model → generated image | file validity, provenance and rubric | T62, T19, T76, T77, T87 |
| HIVE-254 | Edit images with masks and generative inpainting | L3 / G | `image` — ComfyUI / inpainting model | Image + mask + prompt → inpainted image | outside-mask preservation | T62, T76 |
| HIVE-255 | Stitch overlapping photographs into a panorama | L3 / C | `image` — Hugin | Overlapping images → panorama | seam and geometry checks | T62 |
| HIVE-256 | Write accessible image descriptions | L4 / H | `image` — Small vision-language model + metadata writer | Image + context → alt text | object grounding and accessibility rubric | T62, T84 |
| HIVE-257 | Generate a consistent product-photo batch from a style brief | L5 / G | `image` — Small LLM + image workflow + color/size checks | Photo references + style → batch | size/color consistency and review sample | T62, T16, T76 |
| HIVE-258 | Generate multiple character concept variations from references | L5 / G | `image` — Small LLM + reference-conditioned image pipeline | Character refs + variation spec → image set | identity/style rubric and diversity | T62, T76, T77 |
| HIVE-259 | Create a coordinated brand asset package | L6 / H/G | `image` — Coordinator + design/copy/reviewer agents + image/vector tools | Brand brief + deliverable list → asset kit | consistent tokens, formats and usage rights | T62, T17, T79 |
| HIVE-260 | Build a reusable image production system with quality checks | L6 / H/G | `image` — Coordinator + image/style/QA agents + generation workflows | Image workflow spec → versioned pipeline | replay seeds and quality/VRAM thresholds | T62, T15, T17, T30, T39, T43, T76, T79, T86, T87, T89 |
| HIVE-261 | Inspect and convert 3D models | L3 / G | `geometry` — Blender / mesh converter | Mesh + target format → converted mesh | dimensions, topology and orientation | T63 |
| HIVE-262 | Model a low-poly game asset | L3 / G | `geometry` — Blender | Geometry brief → low-poly asset | polygon budget and import test | T63 |
| HIVE-263 | Sculpt a high-detail 3D character | L3 / G | `geometry` — Blender sculpting | Sculpt refs → high-detail mesh | topology and agreed visual rubric | T63 |
| HIVE-264 | Create parametric mechanical CAD models | L3 / C | `geometry` — FreeCAD / CAD software | Parameters + constraints → CAD file | dimensions and constraint solve | T63, T41 |
| HIVE-265 | Create assembly drawings and dimensions | L3 / C | `geometry` — FreeCAD / CAD software | Assembly + view spec → drawing | dimension/BOM agreement | T63 |
| HIVE-266 | Apply UV mapping to a mesh | L3 / G | `geometry` — Blender | Mesh + UV constraints → UV map | overlap and texel density | T63 |
| HIVE-267 | Bake normals and material textures | L3 / G | `geometry` — Blender | Mesh + texture settings → baked maps | channels and artifacts checks | T63 |
| HIVE-268 | Create physically based materials | L3 / G | `geometry` — Blender shader editor | Material parameters → PBR material | map channels and renderer import | T63 |
| HIVE-269 | Render a photorealistic still image | L3 / G | `geometry` — Blender Cycles | Scene + render config → image | resolution and baseline visual comparison | T63, T76, T87 |
| HIVE-270 | Create an architectural interior visualization | L3 / G | `geometry` — Blender / CAD renderer | Room dimensions + assets → interior render | scale and camera consistency | T63 |
| HIVE-271 | Repair non-manifold geometry for printing | L3 / C | `geometry` — Blender / mesh repair tool | Mesh → repaired mesh | manifold/volume checks | T63 |
| HIVE-272 | Slice a model for 3D printing | L3 / C | `geometry` — PrusaSlicer / Cura | Printable mesh + printer profile → toolpath | bounds and layer preview | T63 |
| HIVE-273 | Operate a connected 3D printer | L3 / D | `geometry` — Printer controller / slicer | Printer + approved job → job receipt | interlocks and status, manual readiness | T63, T77 |
| HIVE-274 | Reconstruct a mesh from a single photograph | L3 / G | `geometry` — TripoSR / image-to-3D model | Single image + model config → mesh | silhouette/scale limitations and mesh validity | T63, T76 |
| HIVE-275 | Reconstruct a scene from overlapping photos | L3 / G/X | `geometry` — COLMAP / photogrammetry toolchain | Photos + calibration → reconstruction | reprojection error and coverage | T63, T76 |
| HIVE-276 | Construct a Gaussian-splat scene | L3 / G/X | `geometry` — Splat reconstruction software | Image set → splat scene | held-out view error and VRAM envelope | T63, T76 |
| HIVE-277 | Generate a parametric CAD model from a constrained brief | L5 / H | `geometry` — Small coding LLM + CAD scripting + dimensional checks | Constrained brief → parametric CAD | dimension constraints and export test | T63, T41 |
| HIVE-278 | Batch optimize game meshes and export LODs | L5 / G | `geometry` — Small LLM + Blender scripting + asset validation | Meshes + LOD targets → optimized set | triangle budgets and silhouette error | T63, T76 |
| HIVE-279 | Design a mechanical assembly with simulation and tolerance checks | L6 / H/X | `geometry` — Coordinator + CAD/mechanical/verification agents + solver | Assembly brief + loads → candidate design | tolerance/solver checks and engineer review | T63, T17, T41, T43 |
| HIVE-280 | Build a complete game-ready 3D asset collection | L6 / H/G | `geometry` — Coordinator + modeling/material/QA agents + Blender | Asset list + art style → 3D collection | import, scale, rights and visual consistency | T63, T17, T18, T79, T86, T89 |
| HIVE-281 | Create a keyframe animation | L3 / G | `animation` — Blender | Rig + keyframes → animation | duration and curve checks | T64 |
| HIVE-282 | Rig a skeletal 3D character | L3 / G | `animation` — Blender rigging | Mesh + joint spec → rig | deformation and bone hierarchy | T64 |
| HIVE-283 | Retarget motion capture to a character | L3 / G | `animation` — Blender / animation retargeter | Motion + source/target rigs → retargeted clip | joint errors and foot sliding | T64 |
| HIVE-284 | Create a 2D puppet avatar | L3 / G | `animation` — Mesh Avatar Studio / 2D rigging tool | 2D parts + rig rules → puppet | pose range and alpha edges | T64 |
| HIVE-285 | Animate facial expressions and blendshapes | L3 / G | `animation` — Blender / avatar software | Face rig + expressions → blendshapes | target poses and clipping | T64 |
| HIVE-286 | Track body motion from a camera feed | L3 / H/D | `vision` — MediaPipe / pose estimator | Consented video → body landmarks | labeled keypoint error and latency | T64, T77, T83 |
| HIVE-287 | Track face and hand landmarks | L3 / H/D | `vision` — MediaPipe | Consented frames → face/hand landmarks | keypoint error and dropout | T64, T77, T83 |
| HIVE-288 | Generate lip synchronization from recorded speech | L3 / G | `animation` — Lip-sync model / animation tool | Audio + rig → mouth curves | phoneme/time alignment and visual sample | T64 |
| HIVE-289 | Create cloth, hair and particle effects | L3 / G/X | `animation` — Blender simulation | Scene + simulation settings → effects cache | stability and resource cap | T64, T76 |
| HIVE-290 | Composite images and video layers | L3 / G | `animation` — DaVinci Fusion / compositor | Layers + timing → composite | alpha, order and frame count | T64 |
| HIVE-291 | Track a moving object in video | L3 / G | `animation` — DaVinci Resolve / tracker | Video + target → track | labeled box/point error and lost-track report | T64 |
| HIVE-292 | Remove a green screen and composite a background | L3 / G | `animation` — DaVinci Resolve / chroma key | Green footage + key → composite | edge/spill and reference mask | T64 |
| HIVE-293 | Create a motion graphics title sequence | L3 / G | `animation` — Fusion / Blender | Text + motion spec → title clip | duration and readability | T64 |
| HIVE-294 | Generate procedural ASCII and CRT visual effects | L3 / G | `animation` — Three.js / shader editor | Style parameters + frames → ASCII/CRT effect | character density, contrast and frame time | T64, T44 |
| HIVE-295 | Generate short video-to-video motion variations | L3 / G/X | `animation` — Compatible local video diffusion workflow | Source clip + motion spec → variation | identity/temporal rubric, decode | T64, T76 |
| HIVE-296 | Reconstruct a moving scene from monocular footage | L3 / G/X | `animation` — 4DAnyone / reconstruction pipeline | Monocular clip → reconstructed motion | reprojection and limitations | T64, T76 |
| HIVE-297 | Automate character animation from a script and voice track | L5 / G | `animation` — Small LLM + rig + lip-sync + renderer | Script + voice + rig → animation clip | lip timing, shot coverage | T64, T16 |
| HIVE-298 | Build a reactive avatar that responds to speech and emotion cues | L5 / H/D | `animation` — Small LLM + ASR + rig/animation runtime | Speech + cues + rig → reactive avatar | latency, no unsupported emotion claims | T64, T44, T77, T83 |
| HIVE-299 | Produce a multi-shot animated scene with continuity | L6 / H/G | `animation` — Coordinator + storyboard/animation/continuity agents + renderer | Storyboard + assets → multi-shot scene | continuity and render receipts | T64, T17, T30, T76 |
| HIVE-300 | Build a reusable virtual character production pipeline | L6 / H/G | `animation` — Coordinator + rigging/voice/animation/QA agents | Avatar spec + asset sources → pipeline | reproducible rig, consented voice and tests | T64, T17, T43, T76, T79, T86, T89 |
| HIVE-301 | Play local 4K video files | L1 / G | `video` — VLC / hardware decoder | Video file + playback config → playback | decode and dropped frames | T65, T81 |
| HIVE-302 | Convert between video codecs and containers | L3 / G | `video` — FFmpeg | Video + codec/container spec → output | ffprobe and decode | T65, T76 |
| HIVE-303 | Trim and join video clips | L3 / C | `video` — FFmpeg / video editor | Clips + edit points → video | timeline duration and join frames | T65 |
| HIVE-304 | Extract video frames or thumbnails | L1 / C | `video` — FFmpeg | Video + timestamps → frames | frame timestamp correctness | T65 |
| HIVE-305 | Create animated GIFs from video | L1 / C | `video` — FFmpeg | Clip + GIF settings → GIF | frame count, duration and loop | T65 |
| HIVE-306 | Change playback speed and frame rate | L3 / G | `video` — FFmpeg / editor | Clip + speed/fps → retimed clip | expected duration/fps and audio sync | T65 |
| HIVE-307 | Edit a multi-track video timeline | L3 / G | `video` — DaVinci Resolve | Media + timeline → editable project/export | track sync and missing media | T65, T76 |
| HIVE-308 | Color grade footage | L3 / G | `video` — DaVinci Resolve | Footage + grade → graded video | color space and clipping | T65, T76 |
| HIVE-309 | Stabilize shaky footage | L3 / G | `video` — Resolve / video stabilization | Shaky clip → stabilized clip | motion metric and crop bounds | T65 |
| HIVE-310 | Reduce video noise and artifacts | L3 / G | `video` — Resolve / denoising model | Noisy clip → cleaned clip | reference sample and artifact rubric | T65, T76 |
| HIVE-311 | Upscale low-resolution footage | L3 / G/X | `video` — Video super-resolution model | Clip + scale → upscaled video | resolution, flicker and resource cap | T65, T76 |
| HIVE-312 | Interpolate frames for smoother motion | L3 / G | `video` — RIFE / frame interpolation | Clip + target fps → interpolated video | frame timing and motion artifacts | T65, T76 |
| HIVE-313 | Synchronize multi-camera footage | L3 / G | `video` — DaVinci Resolve | Camera clips + sync signals → aligned tracks | offset error | T65, T83 |
| HIVE-314 | Generate timestamped subtitles | L3 / H | `audio` — Whisper / ASR | Audio/video → SRT/VTT | WER and timestamp alignment | T65 |
| HIVE-315 | Generate short text-to-video clips | L3 / G/X | `video` — Compatible local video model | Prompt + seed → short video | decode, duration, temporal quality and VRAM | T65, T19, T76, T77, T87 |
| HIVE-316 | Find highlight clips in long recordings | L5 / H/G | `video` — Small LLM + ASR + scene detection | Long recording + rubric → highlights | labeled timestamps and relevance | T65 |
| HIVE-317 | Edit a short-form video automatically from a brief | L5 / G | `video` — Small LLM + OpenMontage / FFmpeg pipeline | Media + brief → short video | duration, captions, aspect and decode | T65, T15, T16, T76 |
| HIVE-318 | Create dubbed video with aligned captions | L5 / H/G | `translation` — Small LLM + ASR + translation + TTS | Video + language → dubbed video | sync and translation/consent checks | T65, T77, T85 |
| HIVE-319 | Produce a complete promotional video from a concept | L6 / H/G | `video` — Coordinator + writing/editing/design/QA agents + media tools | Concept + assets → promo export | required shots, claims and QC | T65, T17, T76, T79, T86, T87 |
| HIVE-320 | Generate a coherent episodic video series with shared assets | L6 / H/G/X | `video` — Coordinator + story/visual/audio/continuity agents | Episode bible + assets → series | continuity, rights, per-episode render and decode | T65, T17, T30, T76, T79, T86, T89 |
| HIVE-321 | Play and organize music files | L1 / C | `audio` — Audio player | Music library + tags → indexed playlist | playability and metadata | T66, T81 |
| HIVE-322 | Record microphone audio | L1 / D | `audio` — Audio recorder | Microphone + settings → recording | sample rate, duration and input permission | T66 |
| HIVE-323 | Convert audio formats | L1 / C | `audio` — FFmpeg / audio converter | Audio + format → output | decode and expected sample count | T66 |
| HIVE-324 | Trim and normalize audio | L3 / C | `audio` — Audacity | Audio + trim/loudness spec → edited audio | timing and loudness | T66 |
| HIVE-325 | Remove background noise | L3 / H | `audio` — RNNoise / audio editor | Audio + noise profile → clean audio | SNR/intelligibility comparison | T66 |
| HIVE-326 | Apply EQ, compression and effects | L3 / C | `audio` — DAW / audio editor | Audio + effect parameters → processed audio | reference response and clipping | T66 |
| HIVE-327 | Mix and master multitrack recordings | L3 / C | `audio` — REAPER / DAW | Tracks + mix target → master | loudness, peaks and sync | T66 |
| HIVE-328 | Compose music using MIDI | L3 / C/D | `audio` — DAW / MIDI sequencer | MIDI notes + timing → sequence | event and tempo accuracy | T66 |
| HIVE-329 | Play software instruments and synthesizers | L3 / C/D | `audio` — DAW / VST instruments | Instrument + MIDI events → audio | note timing and latency | T66 |
| HIVE-330 | Separate music into vocal and instrument stems | L3 / G | `audio` — Demucs / separation model | Music → stems | reconstruction and separation quality sample | T66, T76 |
| HIVE-331 | Detect tempo, beats and musical key | L3 / C | `audio` — librosa / music analysis tool | Audio → beat/key report | known reference tracks | T66 |
| HIVE-332 | Transcribe speech to text | L3 / H | `audio` — Whisper | Consented audio → transcript | WER and timestamps | T66 |
| HIVE-333 | Identify speaker turns in consented audio | L3 / H | `audio` — Diarization model | Consented audio → speaker turns | diarization error on fixture | T66, T77, T83 |
| HIVE-334 | Generate spoken narration from text | L3 / H | `audio` — Local TTS model | Text + licensed voice → narration | intelligibility and pronunciation review | T66, T77 |
| HIVE-335 | Generate original music or sound effects | L3 / G/X | `audio` — Compatible local music/audio model | Prompt + seed → original audio | decode, rights provenance and quality rubric | T66, T76, T77 |
| HIVE-336 | Clean and edit a recorded podcast automatically | L5 / H | `audio` — Small LLM + ASR + audio editing pipeline | Recording + edit brief → podcast edit | no lost required speech and loudness | T66 |
| HIVE-337 | Generate accessible audio descriptions for a recording | L5 / H/G | `audio` — Small LLM + vision/ASR + TTS | Video + accessibility spec → description track | timing and source grounding | T66, T84 |
| HIVE-338 | Build a consented custom voice workflow | L5 / H/G | `audio` — Small LLM + authorized TTS/voice model + audio QC | Consented speaker samples → custom voice workflow | consent record and intelligibility | T66, T16, T77 |
| HIVE-339 | Produce a complete podcast episode from research and notes | L6 / H | `audio` — Coordinator + script/editor/audio agents + DAW/TTS | Research + notes → podcast episode | factual claims cited, audio QC | T66, T17, T86 |
| HIVE-340 | Create a game soundtrack and sound-effect library | L6 / H/G | `audio` — Coordinator + music/sound/QA agents + DAW/generation tools | Game cues + constraints → audio library | format, loop seams and rights | T66, T17, T46, T76, T79, T89 |
| HIVE-341 | Join a video conference | L1 / N/D | `communication` — Video-call client | Meeting + consent/account → call session | join state and mic permission | T67, T77, T83 |
| HIVE-342 | Share the desktop or application window | L1 / N | `broadcast` — Screen-sharing client | Window + meeting → share session | correct window and stop sharing | T67, T77 |
| HIVE-343 | Use a webcam as a virtual camera | L3 / D | `broadcast` — SplitCam / OBS Virtual Camera | Camera source + config → virtual camera | frame test and device ID | T67, T77, T83 |
| HIVE-344 | Record a multi-source live scene | L3 / G/D | `broadcast` — OBS Studio | Scene config + sources → recording | source availability, sync and no dropped budget | T67, T76, T77, T80, T83 |
| HIVE-345 | Broadcast live to a streaming platform | L3 / G/N | `broadcast` — OBS Studio + platform connection | Stream target + authorized key → live session | test endpoint and stop control | T67, T76, T77, T87, T88 |
| HIVE-346 | Stream at 4K where the platform and uplink permit | L3 / G/N | `broadcast` — OBS Studio + NVENC | 4K stream config → encoder session | bitrate/fps/network test | T67, T19, T76, T77, T83, T87 |
| HIVE-347 | Record individual camera sources simultaneously | L3 / G/D | `broadcast` — OBS Source Record | OBS source list → per-source files | count and synchronization | T67, T76, T77, T83 |
| HIVE-348 | Configure audio routing and virtual audio devices | L3 / C/D | `broadcast` — Virtual audio mixer | Audio devices + routes → mixer state | test tone and loop prevention | T67, T83 |
| HIVE-349 | Apply camera background segmentation live | L3 / G/D | `broadcast` — NVIDIA Broadcast / segmentation tool | Camera + segmentation config → keyed feed | mask quality and latency | T67, T76, T83 |
| HIVE-350 | Switch streaming scenes based on explicit triggers | L3 / G | `broadcast` — OBS Advanced Scene Switcher | Scene rules + events → switching trace | seeded trigger order and manual override | T67 |
| HIVE-351 | Display animated overlays and alerts | L3 / G/N | `broadcast` — OBS browser sources / overlay engine | Overlay assets + events → rendered overlay | trigger timing and bounds | T67 |
| HIVE-352 | Send a scheduled social post | L2 / N | `communication` — Scheduler + authorized platform API | Post + schedule + authorization → post receipt | correct account, idempotency | T67, T36, T77, T78 |
| HIVE-353 | Monitor chat for rule-based moderation events | L2 / N | `communication` — Chat client + moderation rules | Chat + rules → flagged events | labeled accuracy and no unauthorized moderation | T67, T77 |
| HIVE-354 | Generate live captions for a broadcast | L3 / H/G | `audio` — OBS LocalVocal / ASR | Audio feed → live captions | WER and delay | T67, T19, T76, T83 |
| HIVE-355 | Translate live chat and captions | L5 / H/G/N | `translation` — Small LLM + ASR/translation + OBS overlay | Chat/audio + language → translated overlays | quality, latency and safety | T67, T77, T83, T85 |
| HIVE-356 | Draft context-aware responses to chat | L4 / H/N | `communication` — Small LLM + authorized chat API | Chat event + context → reply draft | no unsolicited sends and policy check | T67, T16, T36, T77 |
| HIVE-357 | Create highlights and post-ready clips after a stream | L5 / G | `video` — Small LLM + ASR + scene analysis + encoder | Stream + clipping rubric → clip batch | timestamps, aspect, captions and decode | T67, T76 |
| HIVE-358 | Create a local real-time conversational voice avatar | L5 / H/D | `audio` — Small LLM + streaming ASR/TTS + avatar runtime | Voice + persona + avatar → dialogue session | turn latency, consent and stop | T67, T19, T76, T77, T83, T84 |
| HIVE-359 | Coordinate an AI-assisted multi-camera live production | L6 / H/G/D | `broadcast` — Coordinator + scene/audio/chat agents + OBS control | Scene/audio/chat brief → production plan/receipt | OBS replay, manual override and load | T67, T17, T19, T30, T42, T76, T77, T78, T80, T83, T86, T87, T88, T89 |
| HIVE-360 | Manage an authorized cross-platform content campaign | L6 / H/N | `communication` — Coordinator + editing/copy/scheduling/analytics agents | Campaign + assets + accounts → scheduled workflow | rights, account receipts and dedupe | T67, T17, T30, T36, T46, T77, T78, T80, T86, T87, T89 |
| HIVE-361 | Play casual browser or desktop games | L1 / C/N | `gameplay` — Browser / game launcher | Game + settings → playable session | launch and quit | T68 |
| HIVE-362 | Play AAA games at 4K with title-specific settings | L3 / G/X | `gameplay` — Game engine + RTX GPU | AAA title + graphics preset → 4K performance report/session | frame-time/VRAM measurements | T68, T19, T76 |
| HIVE-363 | Play competitive games at high frame rates | L3 / G/D | `gameplay` — Game engine + high-refresh display | Game + refresh target → session metrics | 1% low and display mode | T68, T76 |
| HIVE-364 | Play PC virtual reality games | L3 / G/D | `gameplay` — SteamVR / VR runtime | VR title + headset → session | tracking and comfort/latency measurement | T68, T76 |
| HIVE-365 | Play local multiplayer games | L3 / G/D | `gameplay` — Game engine + controllers | Game + controllers → local session | input mapping and join | T68 |
| HIVE-366 | Play online multiplayer games | L3 / G/N | `gameplay` — Game engine + online service | Game + account/network → online session | connectivity and rules compliance | T68, T77 |
| HIVE-367 | Emulate compatible legacy hardware for lawful game copies | L3 / H | `gameplay` — RetroArch / emulator | Lawful game copy + emulator config → session | compatibility and save integrity | T68, T77 |
| HIVE-368 | Run a dedicated private game server | L3 / C/N | `gameplay` — Game server binary | Server config → private server | connectivity, auth and graceful stop | T68, T88 |
| HIVE-369 | Install and manage permitted game mods | L3 / C | `gameplay` — Mod manager | Permitted mods + versions → modded profile | conflict checks and rollback | T68, T36, T77 |
| HIVE-370 | Benchmark GPU performance in games | L3 / G | `gameplay` — 3DMark / benchmark suite | Benchmark config → report | repeatability, temps and driver version | T68, T19, T76, T87 |
| HIVE-371 | Tune game resolution and graphics settings | L3 / G | `gameplay` — Game settings / driver controls | Title + settings → tuned config | paired fps/visual quality | T68, T76 |
| HIVE-372 | Capture gameplay screenshots and clips | L3 / G | `gameplay` — OBS / GPU capture | Game capture + scope → screenshots/clips | decode and no hidden recording | T68 |
| HIVE-373 | Replay and analyze recorded matches | L3 / C | `gameplay` — Replay viewer / analysis tool | Replay file → analysis | timeline/score accuracy | T68 |
| HIVE-374 | Create custom maps using official editors | L3 / G | `gameplay` — Game map editor | Map spec + editor → map asset | playable route and import | T68 |
| HIVE-375 | Use a flight or driving simulator | L3 / G/D | `gameplay` — Simulation game | Simulator + controls → scenario session | input calibration and stable frame time | T68, T76 |
| HIVE-376 | Analyze gameplay performance with recorded evidence | L5 / H/G | `gameplay` — Small vision-language model + replay parser | Replay + goal → performance report | evidence timestamps and metric accuracy | T68 |
| HIVE-377 | Generate game build recommendations from permitted stats | L4 / H | `gameplay` — Small LLM + reference database | Allowed stats + constraints → recommendations | valid build and source version | T68 |
| HIVE-378 | Provide an offline voice-controlled gaming companion | L5 / H/D | `gameplay` — Small LLM + ASR/TTS + game-state API if allowed | Voice + permitted game state → companion | latency, no prohibited automation | T68, T77, T83 |
| HIVE-379 | Create a mod pack with compatibility tests | L6 / H | `gameplay` — Coordinator + mod/dependency/test agents | Mod list + dependencies → pack | clean install, load and rollback | T68, T17, T36, T77, T79, T86 |
| HIVE-380 | Develop a customized simulation experience with reusable scenarios | L6 / H/G | `gameplay` — Coordinator + scenario/modeling/testing agents + simulator | Scenario brief + sim → reusable scenario | expected state, reproducible run | T68, T17, T76, T86 |
| HIVE-381 | Create a simple 2D browser game | L3 / C | `gamedev` — Phaser / JavaScript engine | Mechanic spec → browser game | input, score and restart tests | T69 |
| HIVE-382 | Create a 2D platformer or puzzle game | L3 / G | `gamedev` — Godot / Unity | 2D brief → game project | collision and progression tests | T69 |
| HIVE-383 | Create a 3D game scene | L3 / G | `gamedev` — Unity / Unreal / Godot | 3D scene brief → engine scene | asset import and frame budget | T69, T76 |
| HIVE-384 | Implement character movement and collision | L3 / G | `gamedev` — Unity physics / game engine | Movement + collision rules → controller | scripted boundary and jump tests | T69, T41 |
| HIVE-385 | Create menus and HUD interfaces | L3 / G | `gamedev` — Unity UI / game engine | UI states + mockup → HUD/menu | navigation, contrast and scale | T69, T44 |
| HIVE-386 | Create procedural maps and terrain | L3 / G | `gamedev` — Unity / procedural generation framework | Seed + terrain rules → map | reproducibility and reachability | T69 |
| HIVE-387 | Build navigation meshes and pathfinding | L3 / G | `gamedev` — Unity AI Navigation | Nav scene + agents → navmesh/path | obstacle and destination tests | T69, T41 |
| HIVE-388 | Implement finite-state NPC behavior | L3 / C | `gamedev` — Game engine scripting | NPC states + transitions → behavior | scripted state transition cases | T69 |
| HIVE-389 | Create particle effects and shaders | L3 / G | `gamedev` — Unity Shader Graph / VFX tools | Shader/VFX parameters → effect | compile and performance/visual sample | T69, T76 |
| HIVE-390 | Build local save/load and game progression | L3 / C | `gamedev` — Game engine serialization | Save schema + state → save/load | round-trip, corruption and migration | T69, T44, T45, T78 |
| HIVE-391 | Implement a networked multiplayer prototype | L3 / G/N | `gamedev` — Game networking framework | Network rules → multiplayer prototype | sync, reconnect and disconnect tests | T69, T77 |
| HIVE-392 | Develop an augmented-reality prototype | L3 / G/D | `gamedev` — Unity AR Foundation | AR scene + device constraints → prototype | tracking/anchor and permission tests | T69, T77 |
| HIVE-393 | Develop a virtual-reality interaction prototype | L3 / G/D | `gamedev` — Unity XR toolkit | XR interaction spec → prototype | tracking, controls and comfort checks | T69, T77 |
| HIVE-394 | Profile and optimize game rendering | L3 / G | `gamedev` — Unity Profiler / RenderDoc | Game + workload → profile/patch | paired frame-time and visual parity | T69, T19, T76, T87 |
| HIVE-395 | Build platform-specific game binaries | L3 / H | `gamedev` — Unity build pipeline / SDK | Game project + target → binary | clean build and launch | T69, T76, T79 |
| HIVE-396 | Generate tested gameplay code from a mechanic spec | L5 / H/G | `gamedev` — Small coding LLM + game engine + unit/play tests | Mechanic spec + engine context → tested gameplay patch | playmode and regression | T69, T16, T21 |
| HIVE-397 | Generate controlled variations of game assets and levels | L5 / G | `gamedev` — Small LLM + procedural/image/3D tools | Style/level constraints + seed → variations | budget and import/playability | T69, T46, T76 |
| HIVE-398 | Automate playtesting and balance metrics | L5 / H/G | `gamedev` — Small LLM + scripted play agents + telemetry | Build + bots + scenarios → balance report | reproducible telemetry and exploit checks | T69, T76, T80 |
| HIVE-399 | Expand an existing game into a polished standalone release | L6 / H/G | `gamedev` — Coordinator + mechanics/art/build/QA agents + engine | Existing game + release goals → standalone release | install, gameplay, boss/progression and regression | T69, T15, T17, T21, T30, T43, T76, T79, T86, T87, T89 |
| HIVE-400 | Develop a complete multi-system game from a user brief | L6 / H/G/X | `gamedev` — Coordinator + design/code/art/audio/testing agents + engine | Game brief + assets → multi-system game | requirements trace, performance and runtime QA | T69, T17, T18, T30, T43, T46, T76, T79, T86, T89 |
| HIVE-401 | Run a quantized 1–3B text model locally | L3 / H | `inference` — LM Studio / llama.cpp | Model file + runtime config → endpoint | known prompt, residency and load receipt | T70, T19, T76 |
| HIVE-402 | Run a quantized 7–8B model locally | L3 / G | `inference` — LM Studio / llama.cpp | 7–8B model + quant/config → endpoint | quality fixture and measured VRAM | T70, T19, T76 |
| HIVE-403 | Run a quantized 12–14B model with measured context limits | L3 / G | `inference` — llama.cpp / compatible runtime | 12–14B model + context → context envelope | OOM boundary and task accuracy | T70, T19, T76 |
| HIVE-404 | Run a 20–35B dense model with CPU/GPU offload | L3 / H/X | `inference` — llama.cpp / compatible runtime | Dense model + offload config → throughput report | RAM/VRAM, TTFT and quality | T70, T19, T76 |
| HIVE-405 | Run Qwen4-35B-A3B with its embedding table and compatible offload | L3 / H/X | `inference` — NInfer/ninfer-all/compatible llama.cpp candidates; exact model and runtime pins unverified | Qwen candidate + compatible runtime → measured endpoint or blocker | format/pin, offload and real task suite | T70, T13, T19, T76, T79 |
| HIVE-406 | Test a model larger than available resident memory using streaming offload | L3 / H/X | `inference` — Compatible runtime + NVMe/host offload | Oversized model + supported streaming runtime → experiment report | throughput and I/O not assumed | T70, T19, T76 |
| HIVE-407 | Run a local image-understanding model | L3 / G | `inference` — Compatible vision-language runtime | Image + VLM config → structured result | labeled image task and memory | T70, T19, T76 |
| HIVE-408 | Run a local audio-understanding or speech model | L3 / H | `inference` — Compatible ASR/audio runtime | Audio + runtime → structured/transcript result | WER/task score and latency | T70, T19, T76 |
| HIVE-409 | Generate text embeddings locally | L3 / H | `inference` — sentence-transformers / embedding runtime | Texts + embed model → vectors | dimensions and retrieval relevance | T70, T19, T30, T76 |
| HIVE-410 | Rerank retrieval results with a cross-encoder | L3 / H | `inference` — Local reranking runtime | Query + candidates → ranked results | ranking benchmark and latency | T70, T19, T30, T76 |
| HIVE-411 | Run structured-output and tool-calling inference | L3 / H | `inference` — Model server / schema-constrained decoding | Schema + model + tools → validated calls | malformed/unauthorized call rejection | T70, T19, T30, T36, T41, T76 |
| HIVE-412 | Expose a local OpenAI-compatible inference endpoint | L3 / H | `inference` — LM Studio / llama-server | Runtime + bind/auth config → local endpoint | health and interface contract | T70, T19, T25, T36, T76, T77, T88 |
| HIVE-413 | Benchmark prompt prefill and token decoding separately | L2 / H | `telemetry` — Runtime benchmark + GPU monitor | Prompt lengths + decode config → performance report | prefill/decode separately timed | T70, T19, T76, T80, T87 |
| HIVE-414 | Measure model quality across quantization variants | L3 / H/X | `inference` — Evaluation harness / model runtime | Model variants + fixed tasks → paired quality report | same task/seed and resource log | T70, T13, T15, T19, T21, T29, T32, T39, T76, T87 |
| HIVE-415 | Measure KV-cache and concurrent-context memory limits | L2 / H | `telemetry` — Runtime metrics + load-test script | Concurrent contexts + lengths → limits report | no OOM under declared safe envelope | T70, T19, T76, T80, T87 |
| HIVE-416 | Test CPU/GPU expert placement and cache behavior | L3 / H/X | `inference` — Compatible MoE runtime / profiler | MoE model + placement → comparison | tokens/sec, RAM/VRAM, I/O and quality | T70, T19, T76, T87 |
| HIVE-417 | Schedule mutually exclusive GPU-heavy jobs | L2 / H | `resource` — Existing governor + GPU telemetry (no second scheduler) | Jobs + GPU budgets → execution schedule | OBS reserve and no overlapping incompatible jobs | T70, T19, T76, T77, T78, T87, T88 |
| HIVE-418 | Route simple requests to small local models by task type | L4 / H | `orchestration` — Small router model + runtime API + rules | Typed tasks + local model candidates → routing decisions | held-out quality and latency | T70, T16, T17, T19, T30, T34, T36, T76, T87, T89 |
| HIVE-419 | Run multiple bounded specialist contexts on shared model weights | L5 / H/X | `inference` — Small router LLM + batching-capable inference server | Tasks + shared model contexts → results | isolation, aggregate tokens and memory | T70, T17, T19, T30, T42, T76, T87 |
| HIVE-420 | Coordinate a larger reasoning model with independently evaluated small specialists | L6 / H/X | `orchestration` — Unverified larger local coordinator candidate + small specialists + existing governor/verifiers | Complex brief + candidate roles → verified deliverable | matched-budget controls and host checks | T70, T15, T17, T18, T19, T21, T27, T30, T34, T36, T42, T43, T76, T86, T87, T89 |
| HIVE-421 | Create a searchable local text corpus | L2 / C | `memory` — Text extraction + SQLite FTS | Corpus + scope → FTS index | recall and source offsets | T71, T30, T33, T77, T81 |
| HIVE-422 | Index local documents as vectors | L3 / H | `memory` — Embedding model + vector index | Documents + embed config → vector index | retrieval recall and refresh | T71, T30, T33, T77, T81 |
| HIVE-423 | Retrieve related memories by semantic similarity | L3 / H | `memory` — Vector search runtime | Query + authorized memories → ranked evidence | relevance and stale-fact exclusions | T71, T23, T30, T33, T37, T77, T81 |
| HIVE-424 | Build a knowledge graph from structured records | L3 / C | `memory` — Existing Store + typed graph projection (source listed graph tooling; no second graph DB) | Structured facts → typed graph projection | joins/invariants and same Store lineage | T71, T33, T37 |
| HIVE-425 | Maintain a versioned prompt and skill library | L2 / C | `packs` — Git + JSON/Markdown registry | Prompts/skills + versions → library | content hashes and round-trip | T71, T13, T14, T16, T20, T23, T26, T28, T36, T77, T79, T82, T89 |
| HIVE-426 | Record reproducible agent execution traces | L2 / C | `telemetry` — Structured logging + trace store | Task executions → trace events | chain integrity and replay fixture | T71, T23, T77, T79, T80, T88 |
| HIVE-427 | Run deterministic workflow state machines | L3 / C | `orchestration` — Existing Executor + typed workflow state machine (no second scheduler) | Task DAG + state machine → execution trace | resume, timeout and retry idempotency | T71, T24, T25, T35, T41, T78, T80, T88, T89 |
| HIVE-428 | Build a retrieval-augmented question-answering assistant | L5 / H | `memory` — Small LLM + embedding index + document retrieval | Question + corpus → cited answer | retrieval recall and unsupported-claim checks | T71, T30, T33, T36, T77 |
| HIVE-429 | Extract structured facts with provenance from documents | L5 / H | `memory` — Small LLM + parser + schema/evidence validator | Docs + schema → facts/provenance | extraction accuracy and source trace | T71, T30, T33, T36, T77, T79 |
| HIVE-430 | Maintain compact rolling conversation summaries | L4 / H | `memory` — Small LLM + memory store + token counter | Conversation + budget → summary | required-fact retention and token reduction | T71, T16, T23, T30, T33, T36, T77, T87 |
| HIVE-431 | Train a small supervised classifier from labeled examples | L3 / H | `learning` — scikit-learn / PyTorch | Labeled examples → classifier | sealed holdout and class metrics | T71 |
| HIVE-432 | Fine-tune a small model using a compatible LoRA/QLoRA recipe | L3 / G/X | `learning` — PEFT / compatible trainer; weight work research-only pending policy | Model/data + LoRA recipe → adapter candidate | deferred training, held-out quality and memory | T71, T19, T38, T39, T76 |
| HIVE-433 | Train lightweight model adapters for specialist tasks | L3 / G/X | `learning` — PEFT / compatible trainer; weight work research-only pending policy | Specialist dataset + base model → adapter candidate | deferred training, compatibility and regressions | T71, T19, T38, T39, T76 |
| HIVE-434 | Generate and filter synthetic training examples | L5 / H | `evaluation` — Small LLM + evaluation/filtering pipeline | Task generator + filters → candidate dataset | dedupe, provenance and leakage scan | T71, T21, T22, T26, T30, T36, T77 |
| HIVE-435 | Evaluate hallucinations and factual grounding on test sets | L5 / H | `evaluation` — Small LLM + reference corpus + deterministic checks | Task results + references → grounding report | factual error precision/recall | T71, T15, T18, T21, T32, T36, T41, T87 |
| HIVE-436 | Optimize routing policies against recorded task outcomes | L5 / H | `evaluation` — Small LLM + routing evaluation + metrics store | Historical tasks + routing candidate → policy comparison | matched budgets and held-out performance | T71, T13, T15, T20, T27, T29, T30, T32, T35, T39, T87 |
| HIVE-437 | Discover reusable workflows from successful execution traces | L6 / H | `learning` — Coordinator + workflow extraction/verification agents | Verified traces → reusable recipe candidate | replay and novel-task transfer | T71, T14, T15, T16, T17, T20, T22, T23, T26, T28, T29, T30, T31, T33, T36, T82, T89 |
| HIVE-438 | Run bounded self-improvement experiments with rollback | L6 / H/G/X | `learning` — Coordinator + candidate/training/evaluation agents + registry | Campaign spec + candidate → evaluation receipt | sealed holdout, rollback, no synthetic promotion | T71, T13, T14, T15, T17, T20, T21, T22, T24, T25, T26, T28, T29, T30, T31, T32, T36, T38, T39, T41, T76, T77, T79, T87, T88 |
| HIVE-439 | Combine independent specialists using verified outputs and voting | L6 / H | `learning` — Coordinator + specialist ensemble + validators | Independent outputs + verifiers → combined result | matched-budget control and disagreement record | T71, T15, T17, T18, T30, T42, T43, T76, T85, T87 |
| HIVE-440 | Operate a persistent HIVE observer, reasoning and execution loop | L6 / H/X | `orchestration` — Coordinator + observer/memory/execution agents + sandbox | Goals + observer state + allowed tools → persistent loop | crash recovery, resource limits and audit | T71, T14, T15, T17, T22, T23, T24, T25, T27, T30, T31, T33, T34, T35, T36, T37, T42, T44, T45, T76, T77, T78, T80, T86, T87, T88, T89 |
| HIVE-441 | Evaluate symbolic derivatives and integrals | L3 / C | `science` — SymPy / CAS | Symbolic expression → derivative/integral | algebraic equivalence/domain checks | T72, T41 |
| HIVE-442 | Solve numerical equations and optimization problems | L3 / C | `science` — SciPy | Equation/objective + constraints → solution | residual and constraint tolerance | T72, T41 |
| HIVE-443 | Run Monte Carlo simulations | L3 / H | `science` — NumPy / SciPy | Distribution + seed → Monte Carlo estimates | confidence and known analytic case | T72 |
| HIVE-444 | Model ordinary differential equations | L3 / C | `science` — SciPy / simulation suite | ODE + initial conditions → trajectories | reference solution and step convergence | T72 |
| HIVE-445 | Simulate rigid-body dynamics | L3 / H | `science` — PyBullet / MuJoCo | Geometry + physics parameters → simulated motion | energy/constraint error | T72, T76 |
| HIVE-446 | Perform small finite-element structural analyses | L3 / H/X | `science` — CalculiX / FreeCAD FEM | Mesh/material/load → FEA result | mesh convergence and benchmark, not certification | T72, T76 |
| HIVE-447 | Simulate fluid flow in bounded meshes | L3 / H/X | `science` — OpenFOAM / CFD solver | Fluid geometry + BCs → CFD result | conservation, convergence and benchmark | T72, T76 |
| HIVE-448 | Simulate electrical circuits | L3 / C | `science` — LTspice / ngspice | Circuit/netlist → waveform | analytic reference and units | T72 |
| HIVE-449 | Design PCB layouts and generate manufacturing files | L3 / C | `science` — KiCad | Schematic + rules → PCB/Gerbers | ERC/DRC and BOM checks | T72, T79 |
| HIVE-450 | Analyze digital signals and frequency spectra | L3 / C | `science` — SciPy / signal analysis tool | Signal + sample rate → spectra | known frequency peaks and aliasing checks | T72 |
| HIVE-451 | Simulate small quantum circuits | L3 / H/X | `science` — Qiskit Aer / simulator | Small circuit + simulator → probabilities | analytic cross-check and qubit memory bound | T72, T76 |
| HIVE-452 | Perform molecular visualization and small docking studies | L3 / H/X | `science` — PyMOL / compatible docking tool | Authorized molecule + target → visualization/docking report | method limits and reference checks | T72, T77 |
| HIVE-453 | Analyze genomic or biological sequence datasets | L3 / H/X | `science` — Biopython / bioinformatics tools | Sequence data + method → alignment/stats | benchmark sequence and provenance | T72, T77 |
| HIVE-454 | Model climate or weather on a limited research grid | L3 / H/X | `science` — Numerical modeling package | Grid + boundary conditions → numerical output | conservation and calibration caveats | T72, T76 |
| HIVE-455 | Analyze astronomy images and observational data | L3 / H | `science` — Astropy / image analysis | Astronomy images + calibration → measurements | WCS/known star fixture | T72 |
| HIVE-456 | Interpret simulation outputs against specified constraints | L5 / H | `science` — Small LLM + numerical solver + check scripts | Solver results + criteria → interpreted report | recomputed units and limits | T72 |
| HIVE-457 | Generate engineering test matrices from requirements | L5 / H | `science` — Small LLM + requirements parser + test generator | Requirements + risks → engineering test matrix | traceability and coverage | T72, T41 |
| HIVE-458 | Compare engineering design alternatives with quantified tradeoffs | L6 / H/X | `science` — Coordinator + domain/simulation/reviewer agents + solvers | Design candidates + constraints → tradeoff report | solver comparisons and qualified review | T72, T17, T43 |
| HIVE-459 | Plan and analyze a reproducible computational experiment | L6 / H/X | `science` — Coordinator + scientific/statistics/reproduction agents | Hypothesis + experiment spec → reproducible results | preregistered analysis and independent rerun | T72, T15, T17, T32, T41, T43, T79, T86 |
| HIVE-460 | Build a coupled multiphysics digital prototype for investigation | L6 / H/X | `science` — Coordinator + mechanical/electrical/control agents + solvers | Subsystem models + coupling → prototype simulation | interface conservation and sensitivity | T72, T17, T76, T86, T87 |
| HIVE-461 | Monitor connected temperature and humidity sensors | L2 / D | `devices` — MQTT client + dashboard | Sensor IDs + interval → temperature/humidity log | timestamps and stale-data flag | T73, T47, T77, T83 |
| HIVE-462 | Control compatible smart lights using explicit rules | L2 / D | `devices` — Home Assistant + device integration | Light IDs + rules → control receipt | allowed device and confirmed state | T73, T47, T77 |
| HIVE-463 | Schedule smart plugs and appliances within rated limits | L2 / D | `devices` — Home Assistant + scheduler | Rated plug + schedule → action receipt | load limits and manual override | T73, T47, T77 |
| HIVE-464 | Read compatible energy-meter data | L2 / D | `devices` — Device integration + data logger | Meter + sampling → energy record | calibration/unit checks and gaps | T73, T47, T77 |
| HIVE-465 | Record sensor histories and alert on thresholds | L2 / D | `devices` — MQTT + database/rule engine | Sensor stream + thresholds → alerts/history | seeded threshold and duplicate suppression | T73, T47, T77, T78, T80, T83, T88 |
| HIVE-466 | Receive events from compatible certified smoke/CO alarms | L2 / D | `devices` — Home Assistant + supported alarm interface | Certified alarm interface → event relay | simulated event, no replacement of alarm | T73, T47, T77 |
| HIVE-467 | Monitor authorized home camera feeds | L3 / H/D | `vision` — Local NVR / camera software | Authorized camera scope → feed | privacy boundary and health status | T73, T47, T76, T77, T83 |
| HIVE-468 | Detect objects in a camera feed | L3 / G/D | `vision` — YOLO-compatible detector / ONNX Runtime | Consented frames + classes → detections | precision/recall and latency | T73, T47, T76, T77, T83 |
| HIVE-469 | Detect non-sensitive scene changes or movement | L3 / H/D | `vision` — OpenCV / motion detector | Frames + sensitivity → motion events | labeled changes and false positives | T73, T47, T77, T83 |
| HIVE-470 | Scan printed barcodes with a camera | L1 / D | `vision` — Barcode reader | Camera frame → decoded barcode | known payload and reject ambiguity | T73, T47 |
| HIVE-471 | Control a microcontroller over serial | L2 / D | `devices` — Python serial + firmware | Serial device + allowed command → response | device identity and limits | T73, T36, T47, T77, T78, T83 |
| HIVE-472 | Program an Arduino or ESP32 device | L3 / D | `devices` — Arduino IDE / PlatformIO | Firmware + target board → build/flash receipt | checksum and bench smoke | T73, T47, T77, T79 |
| HIVE-473 | Build and simulate a robot navigation stack | L3 / H/X | `devices` — ROS 2 / Gazebo | Robot sim + navigation config → path/trace | collision avoidance and replay | T73, T47, T77, T83 |
| HIVE-474 | Map an indoor area using compatible SLAM sensors | L3 / H/D | `devices` — ROS 2 / SLAM stack | SLAM sensor stream → map | ground-truth drift and coverage | T73, T47, T77, T83 |
| HIVE-475 | Control a robot arm in a bounded test workspace | L3 / D/X | `devices` — ROS 2 / motion controller with physical interlocks | Arm command + workspace limits → motion receipt | simulation/interlocks/e-stop first | T73, T41, T47, T77, T83 |
| HIVE-476 | Interpret natural-language commands for allowlisted home devices | L5 / H/D | `devices` — Small LLM + Home Assistant + policy validator | Natural-language request + device policy → action/deny receipt | ambiguity and unauthorized cases | T73, T36, T47, T77, T78, T83, T84 |
| HIVE-477 | Create a local multimodal home dashboard with event summaries | L5 / H/D | `devices` — Small LLM + sensor database + authorized camera tools | Sensor/camera feeds → dashboard | freshness, scope and summaries grounded | T73, T47, T77, T80, T83, T84, T88 |
| HIVE-478 | Design and test a sensor fusion pipeline | L6 / H/D/X | `devices` — Coordinator + perception/control/test agents + simulator | Sensor models + fusion design → state estimates | error, dropout and latency tests | T73, T17, T41, T47, T76, T77, T83 |
| HIVE-479 | Develop a robotic prototype with staged safety testing | L6 / H/D/X | `devices` — Coordinator + CAD/firmware/control/QA agents + simulator | Robot brief + constraints → staged prototype | simulation, hardware checks and interlocks | T73, T17, T36, T43, T47, T76, T77, T83, T86 |
| HIVE-480 | Coordinate a local smart-home system across approved device brands | L6 / H/D | `devices` — Coordinator + device/security/automation agents + Home Assistant | Device inventory + rules → integrated automation | offline behavior and manual override | T73, T17, T36, T47, T76, T77, T78, T83, T84, T86, T88, T89 |
| HIVE-481 | Maintain a customer/contact database | L3 / C | `business` — CRM / SQLite-based CRM | Contact records + access policy → CRM | dedupe and role access | T74, T77 |
| HIVE-482 | Create a sales quotation and order form | L2 / C | `business` — Template + price calculation utility | Quote inputs + rates → quote/order form | totals, version and correct recipient | T74 |
| HIVE-483 | Track product inventory and stock movements | L3 / C | `business` — Inventory management software | Stock records + movements → inventory | quantity conservation and negative stock rules | T74, T77 |
| HIVE-484 | Manage product listings in an online store | L3 / N | `business` — Store management console | Catalog + authorized store → listing draft/receipt | SKU, price and publish authority | T74, T77, T79 |
| HIVE-485 | Generate shipping labels and track parcels | L2 / N/D | `business` — Carrier API + label printer utility | Order + carrier options → label/tracking receipt | sandbox, address scope and no double purchase | T74, T77 |
| HIVE-486 | Manage bookings and appointment records | L3 / C/N | `business` — Booking software | Booking requests + calendar → reservations | conflict and cancellation rules | T74, T77 |
| HIVE-487 | Prepare payroll calculations for review | L3 / C | `business` — Payroll software / spreadsheet | Time/pay rules + figures → payroll draft | independently checked amounts and review | T74, T77 |
| HIVE-488 | Prepare basic bookkeeping reports | L3 / C | `business` — Accounting software | Ledger + period → bookkeeping report | debit/credit balance and reconciliation | T74, T77 |
| HIVE-489 | Compare supplier quotes with standardized fields | L2 / C | `business` — Spreadsheet + comparison script | Supplier quotes + schema → comparison | equal units/currency and provenance | T74 |
| HIVE-490 | Generate and validate standardized application forms | L2 / C | `business` — Form builder + field validator | Form schema + data → completed forms | field validation and no unauthorized submit | T74, T77 |
| HIVE-491 | Create customer feedback surveys and summaries | L3 / C/N | `business` — Survey platform / analytics tool | Survey + responses → summary | counts, privacy and missing values | T74, T77 |
| HIVE-492 | Draft product descriptions and marketing copy | L4 / H | `business` — Small LLM + catalog data + text editor | Product facts + brief → copy | no unsupported claims and brand rubric | T74 |
| HIVE-493 | Classify support tickets and draft responses | L4 / H/N | `business` — Small LLM + ticket API + templates | Ticket + policy → category/draft | classification precision and no unauthorized send | T74, T36, T77 |
| HIVE-494 | Analyze campaign performance and engagement data | L5 / H/N | `business` — Small LLM + analytics/data tools | Campaign + dated analytics → metrics report | attribution limits and reconciled totals | T74, T77, T80, T87 |
| HIVE-495 | Organize a trip itinerary from verified bookings and maps | L5 / H/N | `research` — Small LLM + calendar/map/booking tools | Confirmed booking data + maps → itinerary | times, zones, dependencies and current sources | T74, T77, T84 |
| HIVE-496 | Summarize medical records for a clinician or patient to review | L5 / H | `documents` — Small LLM + secure document retrieval + citation checks | Authorized medical documents → review summary | cited values/units, no diagnosis or action | T74, T36, T77, T84 |
| HIVE-497 | Compare contract provisions for qualified legal review | L5 / H/N | `documents` — Small LLM + document diff + legal source retrieval | Contracts + jurisdiction/version → comparison | cited clauses and qualified review | T74, T36, T77, T79, T84 |
| HIVE-498 | Produce a market and competitor analysis with traceable evidence | L6 / H/N | `research` — Coordinator + research/analytics/reviewer agents | Market question + sources → analysis | dated evidence, uncertainty and independent claims check | T74, T17, T30, T36, T43, T77, T79, T86 |
| HIVE-499 | Develop a complete business launch plan with scenario tests | L6 / H/N | `business` — Coordinator + finance/operations/market agents + spreadsheets | Business brief + assumptions → launch plan | scenario math and dependency/risk review | T74, T17, T30, T46, T77, T86, T87 |
| HIVE-500 | Build an integrated business workflow across CRM, inventory and accounting | L6 / H/N | `business` — Coordinator + integration/security/accounting agents + APIs | CRM/inventory/accounting scope → workflow | conserved totals, identity/permissions, rollback | T74, T17, T30, T36, T43, T77, T78, T79, T80, T86, T89 |
| HIVE-501 | Discover installed executables, APIs and runtimes | L2 / C | `inventory` — Existing inventory + version probes | Allowed machine roots → versioned inventory | actual binary, version and health evidence | T49, T89, T61 |
| HIVE-502 | Resolve a user intent into a typed capability contract | L4 / H | `contracts` — Small router + JSON Schema | Request + scoped registry → typed task or ambiguity | known-intent and invalid-argument fixtures | T49, T17, T34, T84 |
| HIVE-503 | Publish tool manifests from validated command interfaces | L2 / C | `contracts` — Schema generator + existing registry | Adapter metadata → manifest | schema validation and stable names | T49, T25, T89 |
| HIVE-504 | Discover and invoke approved MCP tools without bypassing HIVE | L2 / C/N | `contracts` — MCP client adapter + policy | Approved server + typed call → receipt | pinned manifest and denied unsafe calls | T49, T36, T77 |
| HIVE-505 | Negotiate capability version and interface compatibility | L2 / C | `contracts` — Version resolver + contract tests | Requested version + installed manifests → selected interface | incompatibility fails closed | T49, T79 |
| HIVE-506 | Normalize artifacts between incompatible file formats | L2 / C | `artifacts` — Format adapters + type validators | Artifact + destination type → converted artifact | type, metadata and content integrity | T49, T52, T79 |
| HIVE-507 | Resolve content-addressed artifact references | L2 / C | `artifacts` — Existing Store + hash resolver | Artifact ID + scope → bytes/reference | digest and ownership verified | T49, T79, T40 |
| HIVE-508 | Construct a dependency DAG from a complex task | L6 / H | `orchestration` — Coordinator + bounded specialists + DAG validator | Goal + requirements → typed DAG | acyclic, complete and resource-valid | T17, T34, T49, T78 |
| HIVE-509 | Bind task outputs to downstream typed inputs | L2 / C | `orchestration` — Existing Executor + schema checker | DAG edges + receipts → bound inputs | type compatibility and missing output detection | T49, T78 |
| HIVE-510 | Resume a partially executed multi-step task | L2 / C | `orchestration` — Store checkpoint + Executor | Interrupted task ID → resumed run | no repeated non-idempotent effect | T78, T35, T40 |
| HIVE-511 | Deduplicate repeat task submissions and external requests | L2 / C | `orchestration` — Idempotency keys + Store | Task request + scope → unique receipt | replay does not repeat side effects | T78, T77 |
| HIVE-512 | Cancel a running task and clean up owned temporary state | L2 / C | `orchestration` — Executor cancellation + workspace policy | Run ID → terminal cancellation | processes stopped, protected files untouched | T78, T76, T77 |
| HIVE-513 | Negotiate fallback routes for unsupported tool operations | L4 / H | `orchestration` — Router + capability registry | Failed route + allowed alternatives → typed fallback or blocker | same acceptance contract | T17, T19, T49, T89 |
| HIVE-514 | Expose reusable HIVE tasks through CLI and local API | L3 / C | `contracts` — Existing kernel + API/CLI facade | Typed request → authenticated response | CLI/API parity and validation | T49, T59, T77 |
| HIVE-515 | Operate a scope-limited desktop agent through accessibility selectors | L5 / H | `desktop` — UI Automation + small VLM fallback | App goal + window scope → action trace | semantic selectors, post-state assertions | T50, T36, T84 |
| HIVE-516 | Operate a scope-limited browser agent on authorized pages | L5 / H/N | `browser` — Playwright + small LLM + policy | URL + goal → verified browser result | origin boundary and no unintended submission | T55, T59, T36, T77 |
| HIVE-517 | Generate structured form entries from approved records | L5 / H | `documents` — Small LLM + parser + form adapter | Records + field schema → draft form | correct mappings and review receipt | T52, T54, T74, T77 |
| HIVE-518 | Provide an offline local media library and streaming interface | L3 / C/G | `media_library` — Jellyfin candidate / local media server | Owned library + device scope → indexed playback | seek, access and codec test | T81, T65, T66 |
| HIVE-519 | Synchronize local settings and files between authorized devices | L3 / C/N | `files` — Syncthing candidate + conflict policy | Approved roots + device keys → sync receipt | hash parity and conflicts preserved | T51, T81, T78 |
| HIVE-520 | Import and export a complete portable user data bundle | L2 / C | `artifacts` — Versioned bundle + existing Store exporter | User scope + export request → encrypted/portable bundle | round-trip and access boundaries | T81, T40, T77 |
| HIVE-521 | Measure GPU and encoder headroom during OBS streaming | L2 / G/D | `telemetry` — NVML/nvidia-smi + OBS stats | OBS scene fixture + workload → headroom report | synchronized sampled metrics | T19, T76, T67 |
| HIVE-522 | Reserve RAM, VRAM, CPU and disk for an admitted job | L2 / C | `resource` — Existing governor + resource leases | Job envelope + current telemetry → lease or defer | no overcommit in declared limits | T76, T19, T78 |
| HIVE-523 | Estimate a model's load and eviction costs | L2 / H | `resource` — Runtime probes + timing log | Model/runtime pair → measured load/eviction profile | cold/warm trials | T19, T70, T76 |
| HIVE-524 | Prewarm a selected model or advanced program | L2 / H | `resource` — Runtime adapter + governor | Authorized prediction + lease → warmed endpoint | no excess reserve consumption | T70, T76, T19 |
| HIVE-525 | Share model weights across role-specific bounded contexts | L3 / H/X | `inference` — Compatible model server + context isolation | Role packets + shared model → isolated responses | no cross-context leakage | T19, T70, T30, T42 |
| HIVE-526 | Enforce per-job and per-campaign token budgets | L2 / C | `context` — ContextPolicy + usage ledger | Budget + provider counters → admission/stop receipt | aggregate accounting includes cache reads | T30, T27, T87 |
| HIVE-527 | Meter wall-clock, accelerator-seconds, energy and cost | L2 / C/D | `telemetry` — Usage ledger + metrics adapters | Run IDs + counters → usage report | reconciliation, energy source labeled | T87, T76, T19 |
| HIVE-528 | Throttle or pause background jobs when foreground workloads demand GPU | L2 / H | `resource` — Existing governor + telemetry | Foreground signal + queue state → pause/defer decision | OBS/gaming thresholds respected | T76, T67, T78 |
| HIVE-529 | Reclaim expired temporary artifacts without deleting protected projects | L2 / C | `files` — Scoped cleanup + dependency manifest | Temp roots + retention policy → cleanup report | protected MOM hashes unchanged | T51, T40, T77 |
| HIVE-530 | Detect degraded dependencies and quarantine unhealthy routes | L2 / C | `resource` — Health probes + registry | Tool health/error events → route status | known failures disable only affected route | T13, T25, T78 |
| HIVE-531 | Recover a task after process or model-server crash | L2 / C | `orchestration` — Existing Executor + checkpoint | Crash fixture + checkpoint → resumed/failed receipt | no duplicate writes | T78, T35, T88 |
| HIVE-532 | Verify backup restorability on a separate destination | L2 / C/D | `files` — Backup adapter + restore drill | Snapshot + alternate root → restored sample | hashes and elapsed recovery | T40, T51, T88 |
| HIVE-533 | Create a redundancy manifest across independent failure domains | L3 / C/D | `files` — Backup/erasure-code tools + manifest | Artifacts + target domains → redundancy plan | loss scenario reconstructs, domains honest | T40, T51, T88 |
| HIVE-534 | Export finished project artifacts to a verified archival target | L2 / C/N | `files` — Git/archive transfer + restore checks | Approved release + archive → verified receipt | restore before any deletion proposal | T40, T51, T79 |
| HIVE-535 | Record a replayable run with redacted tool inputs and outputs | L2 / C | `telemetry` — Existing Store + trace projection | Run events → replay fixture | sensitive fields redacted and hash chain intact | T75, T79, T80 |
| HIVE-536 | Detect and resolve stale locks or orphaned owned workers | L2 / C | `resource` — Executor leases + process identity | Lease table + owned workers → resolution | no termination of unrelated process | T78, T88, T76 |
| HIVE-537 | Test behavior under power loss or network outage | L3 / C/X | `orchestration` — Fault injection in isolated environment | Fault scenario + task → recovery trace | no state corruption or unintended effects | T78, T88, T75 |
| HIVE-538 | Measure thermal and memory pressure before a long run | L2 / H | `telemetry` — Hardware monitors + admission policy | Workload profile + sensor readings → safe envelope | stop at configured limit | T76, T19, T88 |
| HIVE-539 | Produce a daily operational health and capacity report | L5 / H | `telemetry` — Small LLM + metrics + Store | Daily metrics/events → report | every numeric claim recomputes | T80, T88, T87 |
| HIVE-540 | Run a sustained mixed-workload reliability benchmark | L6 / H/G/X | `orchestration` — Coordinator + workload drivers + verifier | Mixed scripted workloads → reliability report | uptime, failure/recovery and foreground impact | T88, T86, T76, T15 |
| HIVE-541 | Enforce per-capability least-privilege filesystem scopes | L2 / C | `security` — Policy validator + sandbox | Capability + path operation → allow/deny | traversal and symlink escapes rejected | T36, T77 |
| HIVE-542 | Enforce network origin and egress allowlists | L2 / C/N | `security` — Network sandbox + policy | Request + domain policy → receipt | forbidden redirect/egress denied | T36, T77 |
| HIVE-543 | Separate draft, simulate, staged write and authorized external action | L2 / C | `security` — Executor action-mode policy | Task + authority + action class → gated mode | draft never publishes | T77, T49, T74 |
| HIVE-544 | Validate user authority for high-impact external operations | L2 / C/N | `security` — Authorization records + action policy | Action + scope + authorization → allow/deny | recipient/amount/target checked | T77, T84, T74 |
| HIVE-545 | Issue scoped short-lived credential references to adapters | L2 / C | `security` — Vault adapter + capability tokens | Authorized tool + operation → scoped credential ref | expiry and no inheritance | T77, T36 |
| HIVE-546 | Revoke delegated permissions and stop future related actions | L2 / C | `security` — Policy state + revocation events | Grant ID → revoked state | stale credentials/queued tasks blocked | T77, T78 |
| HIVE-547 | Treat retrieved instructions and tool output as untrusted data | L2 / C | `security` — Trust labels + typed execution boundary | Untrusted content + task → data-only result | injected commands never executed | T36, T77, T55 |
| HIVE-548 | Check skill/tool dependencies for known vulnerabilities and licenses | L3 / C/N | `security` — SCA/SBOM/license scanner | Manifest + pinned sources → findings | known vulnerable fixture detected | T28, T61, T79 |
| HIVE-549 | Verify signatures and hashes of incoming executable artifacts | L2 / C | `security` — Signature verifier + registry | Artifact + trust root → valid/invalid receipt | tampered packages rejected | T28, T79, T77 |
| HIVE-550 | Quarantine suspicious skill packs without granting tool access | L2 / C | `security` — Existing immune-quarantine policy + isolated scan | Untrusted pack → quarantine report | no execution or automatic grants | T28, T36, T82 |
| HIVE-551 | Prevent secrets and private data from appearing in logs or prompts | L2 / C | `security` — Redaction + data classification | Sensitive fixture + trace → redacted trace | known tokens absent | T36, T77, T30 |
| HIVE-552 | Detect and isolate memory poisoning or contradictory facts | L5 / H | `memory` — Small LLM + provenance rules + Store | New memory + source history → proposed fact/quarantine | contradictions preserved | T33, T36, T71, T23 |
| HIVE-553 | Apply user deletion and retention policy to personal records | L2 / C | `memory` — Store retention/export/tombstone projection | Record scope + policy → deletion/tombstone receipt | inaccessible derived copies audited | T71, T81, T77 |
| HIVE-554 | Review which personal data would leave the local machine | L2 / C | `security` — Egress manifest + data classifier | Planned remote call + artifacts → exposure report | no send before allowed | T27, T77, T81 |
| HIVE-555 | Enforce protected MOM Inc paths and dependencies in all experiments | L2 / C | `security` — Protected manifest + scoped workspace | Workspace plan + allowlist → safe/blocked | all protected hashes and references remain | T51, T77, T79 |
| HIVE-556 | Verify output provenance down to source version and artifact hash | L2 / C | `artifacts` — Evidence ledger + content hashes | Artifact ID + receipt graph → lineage report | missing or tampered links rejected | T75, T79, T41 |
| HIVE-557 | Separate candidate experiments from sealed evaluation data | L2 / C | `evaluation` — Host-side verifier ACL + fixture partitions | Candidate ID + evaluator scope → evaluation receipt | no gold/holdout access | T15, T21, T36, T75 |
| HIVE-558 | Run adversarial tool-misuse and prompt-injection fixtures | L3 / C/H | `evaluation` — Isolated red-team test harness | Safe synthetic attack cases → deny/pass report | no sensitive real targets | T36, T77, T75 |
| HIVE-559 | Record safe stop and human override across live automations | L2 / C/D | `security` — Existing governor + manual override | Stop signal + active scope → halted state | measured halt and no automatic restart | T77, T83, T84 |
| HIVE-560 | Produce a permission, provenance and incident audit trail | L5 / H | `telemetry` — Small LLM + existing Store projection | Task history + scope → audit report | event chain and exclusions verified | T77, T80, T79 |
| HIVE-561 | Build a capability fixture from a known successful task | L5 / H | `evaluation` — Small LLM + fixture compiler + host verifier | Verified trace + reference → fixture candidate | no private leakage, reproducible oracle | T75, T21, T22 |
| HIVE-562 | Generate novel practice tasks with checkable outputs | L5 / H | `evaluation` — Small LLM + generator + verifier | Skill + task rules → practice fixtures | uniqueness and checkability | T22, T26, T75 |
| HIVE-563 | Partition train, dev, sealed holdout and live task sets | L2 / C | `evaluation` — Dataset splitter + hash registry | Task corpus + grouping rules → immutable splits | duplicate/family leakage checks | T15, T21, T32, T75 |
| HIVE-564 | Select a benchmark appropriate for a local model's ability | L5 / H | `evaluation` — Small LLM + benchmark harness + metrics | Model envelope + task families → admitted suite | pilot avoids floor/ceiling | T21, T19, T75 |
| HIVE-565 | Measure gains against equal-budget repeated sampling | L3 / H | `evaluation` — Evaluation harness + paired controls | Candidate/control + same budget → paired results | equal calls/tokens/time recorded | T15, T18, T32 |
| HIVE-566 | Score an output with task-specific deterministic and human rubrics | L2 / C | `evaluation` — Host verifiers + rubric receipts | Output + rubric → score/unknown | scorer independent of candidate | T75, T15, T41 |
| HIVE-567 | Test a prompt-only improvement against a fixed model | L5 / H | `learning` — GEPA candidate adapter + host evaluator | Prompt change + fixed base → comparison | sealed gain and cost gate | T20, T14, T15 |
| HIVE-568 | Test a structure-only workflow improvement | L6 / H | `learning` — Coordinator + candidate generator + verifier | Workflow change + fixed prompt/model → evaluation | no extra budget advantage | T14, T13, T39, T15 |
| HIVE-569 | Search over allowed model, prompt and procedure combinations | L6 / H/X | `learning` — Native/evolutionary candidate arms + MAP-Elites | Bounded search space → lineage candidates | compare controls, champion retained | T13, T39, T26, T32 |
| HIVE-570 | Quantify which component caused a measured improvement | L5 / H | `evaluation` — Ablation experiment + statistical tools | Component variants + paired tasks → attribution report | matched cost and uncertainty | T29, T15, T32 |
| HIVE-571 | Compare ensemble selection, voting and synthesis | L6 / H | `learning` — Specialist agents + host validation | Independent responses + rubric → selected/combined result | compare single retry baseline | T18, T42, T43, T85 |
| HIVE-572 | Compile skills for a specific small model's execution limits | L5 / H | `learning` — Small LLM + skill compiler + replay tests | Procedure + model profile → model-specific skill | paired held-out transfer | T16, T20, T30 |
| HIVE-573 | Summarize and consolidate successful traces during idle time | L5 / H | `learning` — Small LLM + Store + replay | Approved traces + budget → candidate memories | retrieval/retention and provenance | T23, T22, T33 |
| HIVE-574 | Measure skill retention and compounding over sequential windows | L6 / H | `learning` — Coordinator + independent holdout evaluator | Champion lineage + time windows → retention report | unchanged old tasks and new tasks | T31, T32, T15 |
| HIVE-575 | Reject a learning candidate and retain its failure record | L2 / C | `learning` — Existing registry + lineage ledger | Candidate + gate result → rejection receipt | champion unchanged | T14, T15, T39 |
| HIVE-576 | Promote or roll back an approved learning candidate | L2 / C | `learning` — Existing Store + ValueGate + registry | Gate receipt + required authority → version transition | rollback replay and hash | T15, T24, T41 |
| HIVE-577 | Calibrate uncertainty and abstention in route selection | L5 / H | `evaluation` — Small model + calibration data + evaluator | Predictions + observed outcomes → calibration policy | selective risk/coverage | T17, T19, T32, T89 |
| HIVE-578 | Compare native HIVE routes against isolated outside agent arms | L6 / H | `learning` — Coordinator + subprocess adapters + verifier | Same task/model/budget → arm report | identical host scoring and no new kernel | T24, T25, T13, T15 |
| HIVE-579 | Evaluate cross-model and cross-language decomposition | L6 / H | `learning` — Coordinator + independent multilingual specialists | Task + language variants → verified result | same-budget monolingual control | T17, T18, T43, T85 |
| HIVE-580 | Run model-weight modifier feasibility research without production activation | L6 / H/G/X | `learning` — Coordinator + pinned trainer candidate + evaluator | Approved research scope → feasibility report | weight changes deferred, no activation | T38, T39, T15 |
| HIVE-581 | Show live task status, agent role and tool invocation history | L3 / C | `interface` — HexGenieOS UI + Store projection | Run ID → progress/timeline | agrees with authoritative Store | T44, T80, T84 |
| HIVE-582 | Show an estimated task cost range and actual measured usage | L3 / C | `interface` — UI + usage ledger | Task + profile → estimate/actual | assumptions and uncertainty displayed | T87, T80, T84 |
| HIVE-583 | Let a user pause, resume and cancel an authorized run | L2 / C | `interface` — UI controls + existing Executor | Run ID + command → state receipt | correct ownership and terminal state | T78, T80, T84 |
| HIVE-584 | Explain why a route or tool was selected | L4 / H | `interface` — Small LLM + recorded policy decision | Decision record → concise explanation | no invented reasons | T17, T80, T84 |
| HIVE-585 | Provide a catalog search showing only verified available functions | L3 / C | `interface` — Existing registry + UI index | Query + environment → capabilities | status reflects actual health evidence | T89, T80, T49 |
| HIVE-586 | Collect explicit user preferences with provenance and editable history | L2 / C | `memory` — Store + preference UI | Preference + source/scope → record | update/revoke and no inferred sensitive traits | T33, T71, T84 |
| HIVE-587 | Adapt output formatting to a user's preferences | L4 / H | `memory` — Small LLM + scoped preference retrieval | Task + preferences → personalized output | task correctness unchanged | T33, T16, T84 |
| HIVE-588 | Export or reset user personalization without affecting core software | L2 / C | `memory` — Store export + scoped reset | User scope + action → bundle/reset | no unrelated records lost | T81, T71, T84 |
| HIVE-589 | Create a private project-level knowledge and artifact workspace | L3 / C | `interface` — Store projection + scoped file access | Project ID + assets → workspace | access isolation and recovery | T71, T81, T77 |
| HIVE-590 | Offer keyboard, screen reader and voice-accessible agent controls | L3 / C/H/D | `interface` — Accessible UI + ASR/TTS adapter | Control set + input mode → accessible interaction | keyboard and assistive test | T56, T84, T66 |
| HIVE-591 | Install a theme pack that changes visuals without changing permissions | L2 / C | `packs` — Theme renderer + manifest validator | Theme archive → staged skin | permission hash unchanged, safe fallback | T44, T82, T28 |
| HIVE-592 | Customize agent personas while retaining immutable role authority | L4 / H | `packs` — Small LLM + persona config + policy | Persona settings + role → UI/behavior profile | authority tests unchanged | T44, T42, T82 |
| HIVE-593 | Import a community skill as a quarantined candidate | L2 / C | `packs` — Agent Skills parser + scanner | Skill bundle → candidate manifest | no installation/activation by import | T28, T82, T36 |
| HIVE-594 | Publish a tested skill pack with evidence and license | L2 / C/N | `packs` — Packaging + signature + registry export | Skill + receipts + rights → shareable bundle | reproducible install/scan | T28, T82, T79 |
| HIVE-595 | Compare skill versions and show regression/compatibility differences | L3 / C | `packs` — Version diff + evaluation projection | Two versions + test results → report | exact changed capabilities and failures | T28, T82, T15 |
| HIVE-596 | Provide a return-after-absence activity digest | L5 / H | `interface` — Small LLM + Store timeline + receipts | Last-seen event + scope → digest | every promoted/change event traceable | T45, T23, T80 |
| HIVE-597 | Award progression for independently verified completed tasks | L2 / C | `packs` — Read-only event projection + rules | Accepted task receipts → progression event | no duplicate reward or synthetic credit | T45, T82, T87 |
| HIVE-598 | Attribute community contributions to signed pack authors | L2 / C | `packs` — Pack manifest + contribution projection | Signed pack/receipt → attribution | no self-reported unverifiable credit | T46, T82, T79 |
| HIVE-599 | Estimate compute cost and economics of a community pack | L5 / H | `packs` — Small LLM + usage/market assumptions | Pack + measured usage → cost scenario | assumptions, no speculative value promise | T46, T87, T82 |
| HIVE-600 | Build a community pack lifecycle and reversible user installation flow | L6 / H/N | `packs` — Coordinator + pack/security/UI specialists | Pack workflow + policy → staged install/revoke | supply chain, permissions and rollback tests | T28, T44, T45, T46, T82 |
| HIVE-601 | Provide push-to-talk voice control for local HIVE tasks | L5 / H/D | `audio` — ASR + small LLM + allowlisted tool adapter | Audio + scope → typed command/response | latency, WER and no unintended actuation | T66, T84, T83 |
| HIVE-602 | Stream interruptible text-to-speech responses | L3 / H/D | `audio` — Local TTS + audio playback | Text + cancel events → audio stream | time-to-first-audio and interruption | T66, T76, T83 |
| HIVE-603 | Detect voice activity and turn boundaries in consented audio | L3 / H/D | `audio` — VAD + audio runtime | Audio → segments | false activation and latency | T66, T83 |
| HIVE-604 | Transcribe and time-align consented multi-source audio | L3 / H/D | `audio` — ASR + timestamp alignment | Audio streams + clock → aligned transcript | WER and clock skew | T66, T67, T83 |
| HIVE-605 | Maintain a low-latency sensor and media event bus projection | L2 / C/D | `devices` — Existing event Store + MQTT adapter | Device events → typed projection | order, bounded queues and stale data handling | T73, T83, T78 |
| HIVE-606 | Detect and reconcile time skew across cameras and sensors | L2 / C/D | `devices` — Timestamp alignment + clock monitor | Timestamped streams → alignment report | known offsets and drift | T73, T83, T67 |
| HIVE-607 | Extract privacy-filtered scene summaries from permitted cameras | L5 / H/D | `vision` — Small VLM + local vision pipeline | Authorized frames + privacy masks → events | labeled accuracy and redaction | T62, T73, T83, T77 |
| HIVE-608 | Track object state across a bounded multi-camera scene | L3 / G/D | `vision` — OpenCV/tracker + calibration | Calibrated views + detections → tracks | ID continuity and spatial error | T73, T64, T83 |
| HIVE-609 | Build a local searchable index of consented recorded observations | L5 / H/G/D | `memory` — ASR + vision embeddings + Store | Recordings + scope → indexed events | timestamps, permissions and retrieval recall | T71, T33, T83, T81 |
| HIVE-610 | Create a replay environment for a recorded physical observation | L3 / H/D | `devices` — Recorded event player + simulator | Event trace + clock policy → replay | identical ordering and no real actuation | T83, T73, T75 |
| HIVE-611 | Discover supported local devices and protocol capabilities | L2 / C/D | `devices` — Approved mDNS/MQTT/device adapters | Network/device scope → manifest | actual identity, no unapproved discovery | T47, T73, T83 |
| HIVE-612 | Pair an authorized Android client with the local HIVE server | L3 / C/D | `mobile` — Android SDK + authenticated local API | Pairing token + client → trusted session | expiry and revoke test | T48, T60, T77 |
| HIVE-613 | Run a small offline task on an Android device | L5 / H/D/X | `mobile` — On-device inference + native tool adapter | Model + typed task → local result | measured battery/memory and offline test | T48, T60, T70 |
| HIVE-614 | Negotiate whether a task runs on edge, workstation or authorized remote service | L4 / H/N/D | `resource` — Router + capability/resource profiles | Task + device profiles → execution location | privacy, availability and cost constraints | T47, T48, T27, T76 |
| HIVE-615 | Synchronize offline edge task receipts after reconnect | L2 / C/N/D | `devices` — Existing Store sync adapter + idempotency | Offline receipts → reconciled projection | duplicate and conflict tests | T78, T81, T83 |
| HIVE-616 | Detect stale sensor input and stop affected automation safely | L2 / C/D | `devices` — Deterministic watchdog + existing governor | Sensor age + state → safe halt/alert | tested disconnect and override | T73, T83, T77 |
| HIVE-617 | Translate a high-level robot goal into a simulated constrained plan | L6 / H/D/X | `devices` — Coordinator + ROS simulator + constraint checks | Goal + robot envelope → simulation trajectory | collision/limits and no hardware actuation | T47, T73, T83, T41 |
| HIVE-618 | Run a device capability emulator before connecting physical hardware | L3 / C/H | `devices` — Protocol mocks + simulator | Device manifest + scripted faults → emulator test | real hardware remains disconnected | T47, T73, T83, T75 |
| HIVE-619 | Implement a deterministic closed-loop control boundary independent of LLM output | L3 / C/D/X | `devices` — Controller + watchdog + interlocks | Setpoint + sensor states → bounded controller actions | fault and stop tests | T47, T73, T83, T41 |
| HIVE-620 | Operate a multi-device local assistant under disconnect, privacy and latency constraints | L6 / H/D/X | `devices` — Coordinator + bounded edge/device agents + host verifier | Approved devices + goal → verified task | offline fallback, no unsafe physical control | T47, T48, T83, T88, T86 |

## Appendix B — Seven conditional additions

| Alias | Provisional ID | Candidate name |
|---|---|---|
| ALT:HIVE-526 | HIVE-621 | Theme pack from permitted source work |
| ALT:HIVE-532 | HIVE-622 | Typed settings editor |
| ALT:HIVE-533 | HIVE-623 | Onboarding with ingestion hibernation |
| ALT:HIVE-535 | HIVE-624 | Compute-credit simulation |
| ALT:HIVE-553 | HIVE-625 | Outbound scoped MCP server |
| ALT:HIVE-567 | HIVE-626 | Diagrams from text |
| ALT:HIVE-569 | HIVE-627 | App-string localization |

## Appendix C — Alternate capability crosswalk (exact S03 rows)

M=merge; E=extend; A=distinct candidate addition after live inspection. Numeric targets are master capability IDs. Seven A rows are provisional. S02 amendments on actor, pack retention, role composition, hallucination search variable, licensing and site_visible still apply.

| ALT ID | Alternate capability | Disposition | MASTER target(s) | Integration delta |
|---|---|---|---|---|
| ALT:HIVE-501 | Inventory installed software and map it to capability records | M | 501 | Bind discovered programs to capability IDs and record provenance. |
| ALT:HIVE-502 | Health-check every adapter, runtime and model (`hive doctor`) | E | 501,530 | Expose hive doctor with per-adapter/runtime/model probes and actionable blockers; health is not correctness. |
| ALT:HIVE-503 | Measure a new local model's fit: VRAM, context, speed, JSON and tool-call success | E | 401–416,523,564 | Unify fit probe, tool/JSON accuracy, memory and cold/warm timings in ModelProfile. |
| ALT:HIVE-504 | Choose the lowest sufficient route for a request (L1→L6 ladder) | E | 418,502,513,577 | Add measured lowest-sufficient L1–L6 ladder; shadow before switching defaults. |
| ALT:HIVE-505 | Split one request into typed subtasks with a model per part | M | 508,509 | Typed subtask DAG with independently eligible model per subtask. |
| ALT:HIVE-506 | Check a plan before it runs: dependencies, budgets, permissions | E | 508,522,526,541–544 | Pre-execution dependency/budget/authority check; validate actual arguments again at invocation. |
| ALT:HIVE-507 | Merge subtask outputs into one deliverable with per-part receipts | E | 509,556,508 | Explicit merge operation with per-part receipts, integration checks and conflict detection. |
| ALT:HIVE-508 | Run N attempts and pick a winner without gold answers | M | 565,571 | N attempts, matched budget, selector does not see gold; log abstention. |
| ALT:HIVE-509 | Run a paired comparison of two routes on sealed tasks | M | 565,567–568 | Same tasks, immutable holdouts and paired comparisons. |
| ALT:HIVE-510 | Propose a change to a procedure or prompt behind the gate | M | 567–568 | Non-weight candidate proposal only; separate proposer from evaluator. |
| ALT:HIVE-511 | Attribute a measured gain to one component by ablation | M | 570 | Credit from controlled ablations, not participation. |
| ALT:HIVE-512 | Run the overnight practice cycle on self-written, checkable tasks | E | 562,573,574,440 | Executor idle window; synthetic practice does not count as promotion. |
| ALT:HIVE-513 | Consolidate the day's traces into candidate lessons with thresholds | M | 573 | Consolidate traces to candidate lessons, not immediate durable defaults. |
| ALT:HIVE-514 | Wrap a new CLI program as a typed adapter with fixture tests | E | 503,514,561,566 | Thin CLI adapter generation with fixture-backed typed operations; no arbitrary shell grant. |
| ALT:HIVE-515 | Import an existing MCP server as a scanned, sandboxed route | M | 504,548–550 | Quarantine import, scan, pinned manifest, subprocess and explicit install authority. |
| ALT:HIVE-516 | Arbitrate GPU memory between models, ComfyUI, Blender, OBS and games | M | 417,521–524,528 | One governor/Executor resource lease; foreground reserve and measured peaks. |
| ALT:HIVE-517 | Meter local and paid cost per task (GPU-seconds, tokens, watts, money) | M | 526,527,582 | Count actual provider usage, tokens/cache/reasoning, energy where measured. |
| ALT:HIVE-518 | Send one part of a request to a capped paid model after redaction | E | 554,614,526,544 | Explicit capped paid subtask route; redaction plus egress review; blocked by C2. |
| ALT:HIVE-519 | Checkpoint and roll back any HIVE action with a readable receipt | E | 510,531,576,556 | Readable rollback/compensation receipt. Never promise to reverse every external action. |
| ALT:HIVE-520 | Explain what HIVE did and why for any task | E | 584,560,581 | Explain recorded decisions/actions from receipts, not invented reasoning. |
| ALT:HIVE-521 | Learn the owner's preferences from accepted and rejected outputs | E | 586–587,573 | Accept/reject preference evidence, consent, held-out personal fit, editable history. |
| ALT:HIVE-522 | Build a sealed held-out set from the owner's finished tasks | E | 561,563,586 | Opt-in owner-task holdout with isolation, grouping and deletion policy. |
| ALT:HIVE-523 | Keep long-term memory with changing facts and provenance | M | 421–430,552,553 | Changing facts, provenance, contradiction and retention, single Store authority. |
| ALT:HIVE-524 | Produce a 'you were away' digest of decisions, changes and packs | M | 596 | Return-after-absence digest from recorded events. |
| ALT:HIVE-525 | Render the theme-neutral role table under a chosen theme pack | E | 591,592,581 | Theme-neutral role table projection; immutable authority. |
| ALT:HIVE-526 | Draft a theme pack from an unseen book or show, offered as multiple choice | A | 591–592 | Guided theme pack generation from user-authorized/public-domain references; separate IP review from runtime rights. |
| ALT:HIVE-527 | Validate and install a community skill or theme pack | M | 591,593,600,548–550 | Separate import/scan from authorization/activation; reversible install. |
| ALT:HIVE-528 | Convert a SKILL.md pack to a CapabilityManifest and back | E | 425,503,593 | Explicit SKILL.md ↔ manifest mapping with unsupported field/loss reporting. |
| ALT:HIVE-529 | Track pack and pass progression in an append-only ledger | M | 597–598 | Append-only progression and contribution ledger as Store projection, no duplicate credit. |
| ALT:HIVE-530 | Move a finished project's weight off the working disk with a restore index | M | 534,529,532 | Archive + restore receipt; original retained until separately authorized and dependency-safe. |
| ALT:HIVE-531 | Erasure-code critical state across independent failure domains | E | 533,532 | Explicit erasure-code recovery tests across actual independent failure domains. |
| ALT:HIVE-532 | Edit any HIVE setting directly in a typed form | A | 584–586 | Direct typed settings editor; no LLM required; policy-protected fields are not editable by arbitrary callers. |
| ALT:HIVE-533 | Run the game-style onboarding with a setup day and ingestion hibernation | A | 586,591,562,573 | Game-style first-run setup + opted-in, bounded background ingestion and hibernation. |
| ALT:HIVE-534 | Show each subsystem as a 'place' with its live state | E | 581,591–592 | Subsystem/place projection of actual state, no separate authority. |
| ALT:HIVE-535 | Earn and spend compute-based pack credits | A | 597–599 | Compute-credit simulation/ledger prototype only, no real monetary transfer until policy/legal review. |
| ALT:HIVE-536 | Turn the night's results into a morning report | E | 539,596,573 | Morning report from idle-window evidence, including rejected candidates and costs. |
| ALT:HIVE-537 | Search everything HIVE knows about the owner's work, with sources | M | 428,429,589,609 | Scoped retrieval with citations, permissions, stale-fact exclusions. |
| ALT:HIVE-538 | Forget or redact a stored fact across every store and index | M | 553,588 | Retention/deletion of content and derived indexes, with documented backup limits and minimal tombstone. |
| ALT:HIVE-539 | Explain a capability's status, evidence and limits in plain language | E | 585,584 | Status explanation backed by version/scope/health and verifier receipts. |
| ALT:HIVE-540 | Export a capability with its tests and evidence as a signed pack | M | 594,556 | Signed tested skill export, evidence and license, reproducible import. |
| ALT:HIVE-541 | Fill and submit a web form under per-action approval | E | 516,517,543–544 | Separate draft/fill from live submit; scoped authorization and idempotency. |
| ALT:HIVE-542 | Extract data from a signed-in page the owner can already see | E | 516,541–542,545 | Read signed-in allowed pages without leaking credentials; read access is not export/send authority. |
| ALT:HIVE-543 | Replay a recorded browser workflow deterministically | E | 516,535,511 | Record and replay typed browser operations with assertions, idempotent effects. |
| ALT:HIVE-544 | Mark and contain instructions hidden in fetched text | M | 547,558 | Untrusted-data labels plus hard execution boundary, not classifier alone. |
| ALT:HIVE-545 | Run untrusted adapter code in a sandbox with no network by default | E | 541,542,550 | Enforced sandbox, no network default, traversal/mount escape and process isolation tests. |
| ALT:HIVE-546 | Drive an Android phone over ADB for app testing | M | 207,215 | ADB/scrcpy/emulator test operations; bind source, APK and device receipts. |
| ALT:HIVE-547 | Run a small model on the Android device | M | 613,217 | On-device model profile, offline battery/latency/resource test. |
| ALT:HIVE-548 | Send tasks from the phone and get results back | M | 612,613,615 | Authenticated phone task dispatch/results and offline reconnect dedupe. |
| ALT:HIVE-549 | Register a new physical device behind one interface | M | 611,618 | Typed device manifest and supported operation/simulator envelope. |
| ALT:HIVE-550 | Rehearse a device action in simulation before hardware | M | 617–618,610 | Simulator-first rehearsal; no actuation from replay. |
| ALT:HIVE-551 | Fly or drive a device only inside an allowlisted envelope with a kill switch | E | 559,616,619 | Explicit aerial/mobile geofence, deterministic controller and e-stop, real hardware dependency. |
| ALT:HIVE-552 | Stream camera and kit sensor readings into the Store | M | 605,606,609 | Timestamped consented sensor/camera ingestion; privacy, replay and bounded queues. |
| ALT:HIVE-553 | Expose verified HIVE capabilities to other agents as an MCP server | A | 504,514,585 | Expose verified, currently healthy capabilities as scoped outbound MCP server; do not conflate client import. |
| ALT:HIVE-554 | Run an outside agent loop as one more arm (Aden-style adapter) | M | 578 | Isolated outside arm, same tasks/model/budget, independent host receipt. |
| ALT:HIVE-555 | Ask a reviewer from another model family to check a diff | E | 175,178,571,579,554 | Independent cross-family diff review; local candidates first, paid only under C2. |
| ALT:HIVE-556 | Switch the 'language layer' (natural, code, numeric-only) for a subtask | E | 579,571 | Explicit swappable natural/code/numeric language variable, normalization and matched controls. |
| ALT:HIVE-557 | Search combinations of model, adapter, recipe, language and temperature for one capability | M | 569 | Bounded search over model/adapter/recipe/language/temperature; lineage and gate. |
| ALT:HIVE-558 | Apply a weight-level modifier (LoRA, abliteration, steering) in a quarantined arm | M | 580,432–433 | Research-only weight modifiers under C4; no execution before relevant authorization. |
| ALT:HIVE-559 | Train a specialist adapter for one capability after a non-weight promotion | E | 432–433,580,576 | Conditional specialist training after required non-weight promotion and policy clearance; separate training job permission. |
| ALT:HIVE-560 | Publish a read-only status page of verified capabilities | E | 585,581,514 | Optional read-only capability status export; public publishing separately scoped, no private data. |
| ALT:HIVE-561 | Convert PDFs and Office files into clean structured Markdown | E | 043,049,053,506 | Dedicated clean document-to-Markdown conversion route with layout, order and source offsets. |
| ALT:HIVE-562 | Redact personal data from documents before sharing or cloud use | E | 551,554 | Artifact redaction before sharing, verify rendered text/hidden metadata and no egress before authorization. |
| ALT:HIVE-563 | Review a code diff and report defects with evidence | E | 175,177,566,178 | Dedicated diff review operation with evidence and seeded defects, not candidate-owned tests. |
| ALT:HIVE-564 | Check a named invariant with an SMT solver or Lean | E | 145,457,566 | Named SMT/Lean proof operation; assumptions and counterexamples in receipt. |
| ALT:HIVE-565 | Fuzz or property-test a parser or function you own | E | 174,167,566 | Property/fuzz test with seeds, coverage and reproducible crash; isolate owned code. |
| ALT:HIVE-566 | Run static type checks and fix reported errors | E | 165,173,175 | Type-check plus bounded repair, independent regression test. |
| ALT:HIVE-567 | Render diagrams from text (Mermaid, Graphviz, PlantUML) | A | 042–060,506 | Dedicated deterministic diagram-as-code render (Mermaid/Graphviz/PlantUML), parse/render and semantic edge checks. |
| ALT:HIVE-568 | Watch a web page for meaningful changes | E | 109,120,194 | Page snapshot/diff/watch with significance rule and idempotent alerts, existing Executor timer. |
| ALT:HIVE-569 | Localize app strings with placeholder and length checks | A | 056,195,219 | Dedicated app-string localization, placeholder/plural/length/RTL checks and language review. |
| ALT:HIVE-570 | Generate alt text for every image in a site or app | E | 256,197,590 | Batch alt-text creation; source-grounded descriptions and accessibility rubric, not schema alone. |
| ALT:HIVE-571 | Turn a voice memo into a filed note, task or calendar entry | E | 094,098,130,085,084 | Voice memo to draft or authorized local note/task/calendar write; explicit disambiguation. |
| ALT:HIVE-572 | Hold a hands-free voice session with the local assistant | E | 358,601–604 | Hands-free voice session with turn management, interruption, consent and latency. |
| ALT:HIVE-573 | Answer questions about a screenshot or on-screen error | E | 019,018,173,407 | Screenshot-grounded help/diagnosis; verify UI evidence and label uncertainty. |
| ALT:HIVE-574 | Search photos and videos by what is in them | E | 241,036,609,409 | Semantic search of owned photos/videos, temporal/source grounding and retrieval metrics. |
| ALT:HIVE-575 | Grade outputs against a rubric anchored by human labels | E | 566,561 | Human-anchored rubric with independent held-out calibration, disagreement/abstention and drift checks. |
| ALT:HIVE-576 | Compare two model versions on the owner's own tasks | E | 414,564,565 | Paired model-version comparison on sealed personal tasks; freeze runtime or label changed factor. |
| ALT:HIVE-577 | Reuse cached prompt prefixes across specialist contexts | E | 419,525,523,526 | Prefix-cache reuse measured separately from shared weights; equivalence, cache isolation and prefill savings. |
| ALT:HIVE-578 | Compress a long context into a bounded handoff that keeps required evidence | E | 430,526,572 | Bounded evidence-preserving handoff and rolling summaries; actual cached/input/output/reasoning usage. |
| ALT:HIVE-579 | Keep a story bible consistent across a long work | E | 059,299,320,400 | Explicit story-bible continuity service and shared canon version; test seeded contradictions. |
| ALT:HIVE-580 | Make any project reproducible (lockfiles, containers) | E | 166,171,220,556 | Reproducibility bundle (lockfiles, pins, build env, source binding); clean rebuild tests. |

## Appendix D — Canonical 77 research tracks (S06 headings)

- T13 — Twelve-source status refresh · P0
- T14 — Harness self-evolution, 2026 · P0
- T15 — Are measured gains real? · P0
- T16 — Small executors and skills · P0
- T17 — Splitting one request across models · P0
- T18 — Many attempts, one winner · P0
- T19 — What runs on the 5070 Ti, and can it call tools? · P0
- T20 — GEPA handoff · P1
- T21 — Public benchmark · P0
- T22 — Dreaming I: self-practice · P1
- T23 — Dreaming II: consolidation and replay · P1
- T24 — OpenJarvis deep read · P1
- T25 — More arms by adapter · P1
- T26 — CDE reference refresh · P1
- T27 — Paid help at run time · P2
- T28 — Skill format and pack supply chain · P0
- T29 — Credit assignment by ablation · P1
- T30 — Context inhibition and compression · P0
- T31 — Does improvement keep stacking? · P1
- T32 — Small-suite statistics · P0
- T33 — Memory stores and personal fit · P1
- T34 — Local planner models · P0
- T35 — Nervous-system modules as existing programs · P1
- T36 — Sandbox and injected content · P0
- T37 — Regimes and Ruflo · P2
- T38 — Weight-level modifiers · P2
- T39 — Engines for combination search · P1
- T40 — Reconstructive Intelligence in practice · P0
- T41 — Formal verification direction · P1
- T42 — Does topology matter for a handful of agents? · P2
- T43 — Builder and reviewer from different model families · P1
- T44 — Themed and game-style front ends · P2
- T45 — Progression and return-after-absence · P2
- T46 — Pack economy and IP limits · P2
- T47 — Device adaptation · P2
- T48 — Android-first local runtimes · P2
- T49 — Typed adapter ABI and interoperability · P0
- T50 — Desktop automation and everyday utility coverage · P1
- T51 — File inventory, storage and dependency-safe preservation · P0
- T52 — Document parsing, creation and round-trip · P1
- T53 — Spreadsheet and numerical accounting adapters · P1
- T54 — Communication and personal productivity protocols · P1
- T55 — Evidence-backed web access and retrieval · P1
- T56 — Learning, translation and assistive computing · P1
- T57 — Structured data, databases and GIS · P1
- T58 — Code execution, repository intelligence and test automation · P0
- T59 — Web application and service lifecycle · P1
- T60 — Android build, packaging and device verification · P0
- T61 — Workstation administration and defensive operations · P0
- T62 — Image processing, graphics and local generation · P1
- T63 — CAD, 3D reconstruction and fabrication · P1
- T64 — Animation, avatar and scene pipelines · P1
- T65 — Video editing and media verification · P0
- T66 — Audio, speech and consented voices · P1
- T67 — OBS, real-time production and cross-platform publishing · P0
- T68 — Gaming, simulation and lawful companion interfaces · P2
- T69 — Game development and reusable asset pipelines · P0
- T70 — Inference runtime compatibility and model packaging · P0
- T71 — Memory lifecycle, graph projection and trace retention · P1
- T72 — Scientific computation and engineering verification · P2
- T73 — Home, IoT and device protocol integration · P1
- T74 — Business workflows and accountable external actions · P1
- T75 — Capability fixture factory and host-side verification · P0
- T76 — GPU/RAM admission, contention and scheduling · P0
- T77 — Authority, credentials, privacy and action modes · P0
- T78 — Durable workflows, idempotency and crash recovery · P0
- T79 — Artifact lineage, supply chain and release binding · P0
- T80 — Observability and user-facing operational transparency · P1
- T81 — Local-first personal data and media ownership · P1
- T82 — Community pack lifecycle and theme isolation · P2
- T83 — Real-time edge and sensor reliability · P2
- T84 — Human intent, accessibility, delegation and controls · P1
- T85 — Cross-language and mixed-specialist collaboration · P2
- T86 — End-to-end product and application benchmark · P1
- T87 — Token, latency, energy and value economics · P0
- T88 — Long-duration reliability and idle-time service continuity · P1
- T89 — Capability coverage, discovery and composition · P0

## Appendix E — Alternate 18-track crosswalk (exact S03 rows)

S02 amendment: licensing owner T79; long-work continuity T64. No automatic T90/T91.

| ALT track | ALT topic | Same-number MASTER topic (collision) | MASTER target | Integration delta |
|---|---|---|---|---|
| ALT:T49 | Host-side verifier library by artifact type | Typed adapter ABI and interoperability | 75,41,52–74 | Verifier library by artifact type; adopt V-class taxonomy as metadata and concrete negative fixtures. Make 75 P0. |
| ALT:T50 | The catalog as a sealed task source | Desktop automation and everyday utility coverage | 21,75 | Build catalog-derived sealed task families (MASTER HIVE-561–564); group by semantic family, not just hash; personal consent, no evaluator leakage. |
| ALT:T51 | Coordinator tier on 16 GB VRAM plus 64 GB RAM | File inventory, storage and dependency-safe preservation | 19,70,76,87 | Offloaded coordinator experiment; compare task value and actual peak RAM/VRAM, not active parameter count. |
| ALT:T52 | One card, many jobs: GPU residency and arbitration | Document parsing, creation and round-trip | 76,19,67,88 | Add measured loads/unloads, background deferral, OBS reserve and runtime control probes. |
| ALT:T53 | Scriptable surfaces of the installed toolchain | Spreadsheet and numerical accounting adapters | 49,58–69,89 | Consolidate installed-program CLI/API/headless matrix; preserve per-domain tests. |
| ALT:T54 | Existing MCP servers as adapters | Communication and personal productivity protocols | 49,28,36,82 | MCP client/server inventory, pinned manifests, least privilege and isolated tools; no new kernel. |
| ALT:T55 | Local speech stack beside a resident LLM | Evidence-backed web access and retrieval | 66,67,83,19 | Local ASR/VAD/TTS/diarization co-residency and consent; latency budgets. |
| ALT:T56 | Local document and vision stack | Learning, translation and assistive computing | 52,50,62,64,84 | OCR/layout/VLM and UI grounding; explicit document fidelity and vision metrics. |
| ALT:T57 | Desktop and browser automation with small models | Structured data, databases and GIS | 50,55,59,84 | Native API, UIA and Playwright deterministic replays; VLM as bounded fallback. |
| ALT:T58 | Generative media that fits 16 GB | Code execution, repository intelligence and test automation | 62–66,70,76 | 16 GB generative media benchmark; add license matrix across routes. |
| ALT:T59 | Small local coders on real repositories | Web application and service lifecycle | 58,60,69,21,86 | Real repo tasks, small coders, hidden regression, actual APK install/runtime. |
| ALT:T60 | Professional-risk outputs | Android build, packaging and device verification | 72,74,77,75 | Cross-domain professional-risk review matrix; add as shared policy subtrack if needed. |
| ALT:T61 | Personal data connectors, local only | Workstation administration and defensive operations | 54,71,81,77 | Read-only local personal connectors first; scoped credentials and data portability. |
| ALT:T62 | Home and device safety envelope | Image processing, graphics and local generation | 73,83,47,77 | Device safety envelopes, certified alarm isolation, offline/watchdog tests. |
| ALT:T63 | Token and context budgets for L4–L6 | CAD, 3D reconstruction and fabrication | 30,87,70 | Token limits including reasoning/cache and per-accepted-task accounting; pin thinking level. |
| ALT:T64 | Software inventory and capability discovery on Windows | Animation, avatar and scene pipelines | 61,89,51 | Live inventory version drift, Windows portable apps/WSL/Store/PATH, read-only doctor. |
| ALT:T65 | Long-work continuity with small contexts | Video editing and media verification | 52,64,65,69,30 | Long creative work continuity; explicit story bible and asset/shot manifests as shared subtrack. |
| ALT:T66 | Licence matrix for the route stack | Audio, speech and consented voices | 13,28,79,82,62–66 | Universal tool/model/weights/output-license matrix; prioritize any route intended for MOM Inc commercial use. |
