# Model Scout: how it works, and the first real findings (27 Dec 2026)

The scout reads the ability list for rows that say they need an AI model, looks for models on
huggingface.co, rejects unsuitable ones by fixed rules, and offers at most three per need. No model was
downloaded or run for the first report; one trial followed (see Limits). "Found" does not mean "works".

## Scout a project without downloading models

Ask **Audit the tools on Troll OS** without an attachment to compare the 100
reference operations with the coordinator's actual tool registrations. This
checks handler identity, selected library requirements and specialist model
records. Each row includes its current ID and a next step. A registered tool
still needs a successful run before it can be treated as verified.

For a source audit, use **Add files** to select a Code folder under Downloads/HIVE or a project ZIP.
Say **Run a technology audit** or **What tools can we reuse here?** Review
the selected and skipped counts before approving. Results contains the Markdown
report for the 100 operations in the supplied historical 501 to 600 search map.
Those numbers refer to that document. The current catalog can assign other
numbers to the same operations. For a named search try **Scout this project
for SQLite**. This lists matching file locations without quoting the source.

The scan reads selected UTF-8 source and supported package manifests offline.
To compare several roots, put one folder per project inside a single source ZIP.
Explicit ZIPs can also include README.md, pins.yaml, package metadata, catalogs,
recipes, receipt metadata and model cache manifests. These are clues only.
A receipt in an attachment can be stale, copied or fabricated. It cannot promote
a result to Verified. Check its revision, environment and output separately.
It does not execute the project, import code, load weights, or replace a saved
code map. Keep snapshots under 1,000 files, 512 KiB each and 8 MiB total.
Remove secrets before selecting a project. The filter is a precaution. Hidden
folders, dependency trees and many configuration files are excluded.
A static match needs a runtime test on the same revision before it is verified.

## What to say

| Say or type | What happens |
|---|---|
| look for new models | Approval card, then the search. Sends only words from the ability list. |
| what models did you find | Short list. The saved report has the full cards. |
| why did you reject NAME | The rule that ruled it out. |
| try number 2 | Approval card with the exact model, revision and size. Then download to quarantine, file checks, offline test. |
| keep it | Second approval card. Only offered after a pass. |
| remove that model | Approval card. The previous choice comes back. |

Approvals are a click or a key. A voice cannot approve.

## First findings

60 public metadata requests, no account, no token. All sizes and hashes are the site's published numbers.
"Runs with what we have" means the file type fits the installed ONNX Runtime. It was not run.

| Need | Best candidate | Size | Licence | Exact revision | Needs a library? | Trial |
|---|---|---|---|---|---|---|
| HIVE-663 Spoken language | empiriolabsai/spoken-language-id (lighter: beshkenadze/whisper-base-language-id-onnx, 177 MB, MIT) | 2.17 GB | Apache-2.0 | `2a55b2ef340f5eeb7c43334888e754c379690600` | No | Not built |
| HIVE-664 Punctuation | Horizon-Labs/punctuation-restoration-small | 570 MB | Apache-2.0 | `23399c0377ed6202a3b8a79265087db6f92bafc8` | No | Ready |
| HIVE-665 Sound events | MIT/ast-finetuned-audioset-10-10-0.4593 | 330 MB | BSD-3-Clause | `f826b80d28226b62986cc218e5cec390b1096902` | PyTorch and Transformers | Not built |
| HIVE-666 Visual style | Xenova/clip-vit-base-patch32 | 580 MB | MIT, see note 1 | `6b7c523703ae26e39be4b03774966f8571c7f523` | No | Needs your pictures |
| HIVE-667 Depth order | onnx-community/depth-anything-v2-small | 94 MB | Apache-2.0 | `4472b7362082ad9968fee890ca0f1e5aca36b93d` | No | Needs your photos |
| HIVE-668 Names in notes | dslim/bert-base-NER | 412 MB | MIT | `d1a3e8f13f8c3566299d95fcfc9a8d2382a9affc` | No | Ready |
| HIVE-669 Inbox sorting | MoritzLaurer/mDeBERTa-v3-base-mnli-xnli (ranked second; the first, katanemo/bart-large-mnli, is 1.52 GB and little used) | 1.05 GB | MIT | `8adb042d524ecd5c26d3e3ba0e3fbcf7e2d0864c` | No | Ready |
| HIVE-670 Find a prop | onnx-community/grounding-dino-tiny-ONNX | 686 MB | Apache-2.0 | `ff690b0a8050566c290287545bd059350f3e9096` | No | Not built |
| HIVE-716 Find tables | TahaDouaji/detr-doc-table-detection | 159 MB | Apache-2.0 | `14ed1f62a7b71629c187634e565d7abe3273b2c6` | No | Ready |
| HIVE-717 Table structure | strangelab/table-transformer-structure-recognition-v1.1-all-fp16-onnx | 56 MB | MIT | `662b6214840f634f58e4d93b13ec09bad4bd8f68` | No | Passed 4 of 4 |
| HIVE-718 Handwriting | Xenova/trocr-small-handwritten | 239 MB | MIT, see note 1 | `02bea33ca09a70e2e2d91140a7e6e1a729606a5b` | No | Not built |
| HIVE-719 Chart values | google/deplot | 1.05 GB | Apache-2.0 | `6e76d62430da16986be3426bae32301fb9115397` | PyTorch and Transformers | Not built |
| HIVE-720 Exact passage | optimum/roberta-base-squad2 (lighter: onnx-community/tinyroberta-squad2-ONNX, 315 MB) | 475 MB | CC BY 4.0, credit needed | `db07770d7fa024df076e60947b445b0b3290f8eb` | No | Ready |

1. The converted copy says MIT, but the original page (openai/clip-vit-base-patch32,
   microsoft/trocr-small-handwritten) states no licence. A person should check before anything ships.

Claims by the makers, not checked by us: dslim/bert-base-NER lists precision 0.92 and recall 0.93 on CoNLL-2003;
tinyroberta-squad2 lists F1 82.0 on SQuAD 2. The other rows list training data or nothing.

## The rules

- Out: no licence, unclear, non-commercial or AGPL; locked; no safetensors or ONNX; needs the makers' own code;
  no exact revision, size or SHA-256; too big for a 16 GB card; not for English; half of a picture-and-text model.
- A download needs a yes for that exact model, revision, files and sizes, and must leave 20 GB free (50 GB on C:).
- Every file is hashed after download and again before it is opened. A failed trial deletes the files.
- The trial runs in its own process that has given up the network, new programs and writing outside its folder.
- Pass: at least 80% of the small known-answer cases, and every case marked as a must. If another model is
  already in use, the new one may not lose any case the old one gets right.
- What is in use is worked out from a signed history. If that is edited, no scouted model is used.

## On Troll OS: the download service

The AI core has no network there. `troll-scout.service` (user `hxscout`) runs the same door code for it. It starts when asked,
ends by itself, and has no timer. It cannot see the person's files, the core's data or its token.

- **The yes comes from the owner, not from the core.** The owner is the first account the welcome screens made, written down once.
  Another account on the same PC gets nothing here, even while it is at the screen. Trollie's own window sends the exact words
  that were approved, and the service sees from the kernel which program and account is calling. A search yes lasts ten minutes.
  A download yes names the model, revision, size, SHA-256 and file list, lasts ten minutes and works once.
- **A download also asks for the owner's password** in the system's own window, which names that model and its size. It is
  asked every time. A plain search does not ask.
- **Locking the screen, switching user or logging out drops every unused yes.** The service looks again at the moment a yes is used.
- **Files:** only GGUF, safetensors or ONNX with a published SHA-256, plus five small settings files. At most 16 GB. On Troll OS a
  tenth of the drive stays free (2 to 20 GB). A file is moved to where the core can read it only after its hash was right. Only the
  core and the service can open that folder. The core copies it, checks the free space again while it copies, hashes it again,
  and the service deletes its own copy.
- **STOP, going offline or a crash** closes the connection, which ends the download and deletes what came in. Leftovers of a
  power cut are deleted at the next start.
- **Firewall:** this account may use the DNS servers this network handed out and https to public addresses, nothing else: nothing on the
  home network and not this PC's own addresses. A firewall
  sees numbers, not names, so the fixed list of hosts is enforced in the code only. Taken over, this service could still
  reach any public https address, or send data out through DNS.
- Any program running as the owner could ask for a search, just as it could use the owner's token. It cannot start a download
  without the password window, but it could open that window. Read the model name before typing.
- Taken over, the service could also still ask the system who is logged in and open more password windows. It can call nothing else there.
- Log: `journalctl -u troll-scout`, and `/var/lib/troll-scout/door/requests.jsonl` for the addresses.

## The first connected ability: HIVE-717, rebuild table structure

Attach one PNG or JPG picture of a table and say "Rebuild the table in this picture". The result is `table.html`
(joined cells stay joined) and `table-boxes.json` (the box of every cell). The model runs in the same sealed offline
process as a trial, and its files are hashed before every run. No model in use, a changed file or a changed history
means "needs an AI model" and nothing runs. Then the Scout lists it as a gap again.

Words come from the installed Tesseract reader. A cell it is not sure about stays empty and is marked.

Checked with the real model on 10 drawn pictures (`tools/check_table_reader.py`): 8 right, 2 wrong. In the Scout's own
"spanning" picture it also joined the first header cell with the cell below, so two values landed in one cell. In
another it missed a joined cell in the table body. The Scout's trial counts only rows, columns and "some joined cell",
so it did not see the first one. Real photos and scans of tables: NOT_RUN.

To connect another kept model: add its id to `CONNECTED`, write its ability with `connected.ask`, and change its
catalog row from "NOT READY: needs an AI model that is not installed" to "NEEDS A KEPT MODEL".

## Test with selected examples in Trollie

Ask "what models did you find". Pick a candidate number, then select a file named cases.json and 5 to 15 different pictures or clips. Say "try number 2 with my examples" using the actual number. Check the model, size, sample count and revision before confirming. The selected examples stay on the device. The temporary trial directory is cleared on completion. Keeping a passed model requires a second approval.

Use a JSON list with one object per example. Each filename must match one selected file. Add "capture_consent": true to each screen capture only if you have permission. The sound readers take 16-bit mono 16 kHz WAV files of 0.5 to 30 seconds. Give consent separately for each recording.

| Reader | One object in cases.json | Test after keeping |
|---|---|---|
| 663, language | {"audio":"a.wav","consent":true,"answer":"English"} | What language is this recording in with my consent |
| 665, sound | {"audio":"b.wav","consent":true,"answer":["Drum",null]} | Mark sounds in this recording with my consent |
| 670, prop | {"image":"c.jpg","query":"red mug","answer":[20,10,90,100]} | Find the red mug in this picture |
| 718, handwriting | {"image":"d.png","answer":"Meet me at five"} | Read this handwritten line |
| 719, chart | {"image":"e.png","answer":[["Month","Sales"],["Jan","2"],["Feb","3"]]} | Turn this chart into a table |

Use the model's exact labels. For language, include two languages and a mixed recording marked null. For sound, mark one label or null per second and include a quiet clip. For props use pixel corners [left,top,right,bottom] and include a picture without the object marked null. For charts include an ambiguous one marked null. Always check chart units and scales against the picture. These are estimates. No prediction authorizes a command.

Compatible ONNX formats include raw input_values audio classifiers, AST, one-query OWL-ViT and split TrOCR or Pix2Struct encoder and full-prefix decoder exports. Unsupported signatures fail the trial. Do not assume a model in the historical search table is compatible.

## Limits

- One real model has been through a trial, on 27 Dec 2026 with the owner's yes: HIVE-717, 56 MB, 4 of 4 cases right, offline,
  each under a second. The owner kept it the same day. The other trials were only tested with tiny hand-made models: NOT_RUN on real ones.
- The storage host names in `door.py` come from huggingface.co/docs/hub/en/models-downloading. They can change; a new one is
  refused, not followed.
- HIVE-663 through 670 and 716 through 720 now have adapters. Availability requires a compatible model that passed a trial and was kept on this machine. The original findings table above records the earlier search.
- The seal on the trial process covers Python. Native library code is held by the memory and process limits only.
- Your own examples go in `<state>/scout/samples/<need>/cases.json`:
  depth `[{"image": "a.jpg", "near_to_far": [[x, y], [x, y]]}]`,
  style `[{"image": "a.jpg", "labels": ["retro", "modern"], "answer": "retro"}]` (`null` when none fits).
