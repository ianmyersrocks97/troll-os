# HexGenieOS Interface Charter: Hands-Free, Human-First

- Date: 2026-12-17
- Audience: coding agents working on HexGenieOS / HIVE
- Source philosophy: the Harmonia Symbiotic Blueprint (5 principles, 10 subsections)
- Companion file: `HIVE_Integration_Build_Order.md`. Its rules 1 to 10 still apply. Section 10 here amends it.

Anything marked **VERIFY** was not confirmed from the upstream project. Confirm before building on it.

---

## 0. What this file decides

1. The Harmonia principles are **binding on the interface and on every tool**. They are not suggestions.
2. They are **not binding on how the hive mind learns and grows**. Section 2 draws the exact line.
3. **Hands-free is the primary modality.** Screen, keyboard and touch are fallbacks that always remain available.
4. This layer is the backbone. Personal intelligence, cybernetics (sensors, wearables, devices) and compute all plug into the contracts defined here.

Goal: a completely hands-free, human-first operating system. Treat "first" as a goal, not a claim. It has not been checked against prior work.

---

## 1. Definitions that make the goal testable

### 1.1 Hands-free levels

| Level | Meaning |
|-------|---------|
| H0 | Needs touch, mouse or keyboard |
| H1 | Voice can start it |
| H2 | Voice can finish it, but confirmations or error recovery need hands |
| H3 | Start, confirm, correct, undo: all with zero device contact, and with the network off |

### 1.2 Core loops

Hands-free coverage = the share of these loops at H3. **Version 1 is done when all 14 are at H3 offline.**

1. Wake and sleep the assistant
2. Start a session and set an intent
3. Ask a question, get an answer
4. Dictate text into the focused app
5. Open, switch and close apps and windows
6. Give HIVE a task and hear the result
7. Approve or deny an agent action
8. Hear why the last automated action happened
9. Override a nudge (not now / too much / manual mode)
10. Undo the last automated action
11. Snapshot and wind down
12. Hear the digest of what happened while away
13. Change a setting (volume, brightness, quiet mode)
14. Stop everything

### 1.3 Human-first

Human-first is done when the ten acceptance tests in Section 4 pass.

---

## 2. The boundary: hive and interface

```text
 HIVE MIND (models, dreaming, experiments, App Forge, GCPU)
   runs at machine pace, by its own rules
        |
        |  Proposals only (structured, Section 5.3)
        v
 ============== MEMBRANE (interface contract) ==============
   decides: deliver now / batch / hold for confirm / drop
   checks: interruption class, risk tier, data class, manual lock
        |
        v
 HARMONIA LAYER (state engine, budgets, scaffolding, provenance)
        |
        v
 MODALITIES: voice, blob, ambient light and sound, gesture, screen
        ^
        |
 SENSORS: mic, camera tracking, ActivityWatch, wearable, clock and sun
```

### 2.1 Where the hive is exempt

The hive may ignore these for its internal work:

- Pacing (2A, 2B): it can run all night at full speed.
- Graceful exit (1A, 1B): its experiments need no end state.
- Capability transfer (4A, 4B): it may make itself more capable without fading out.
- Internal legibility: its experiments are logged in the ledger, not narrated.

### 2.2 Where the hive is bound anyway

These touch the human or the human's data, so they bind the hive too.

- **M1. One door.** Nothing from the hive reaches a human sense, the human's environment or the human's accounts except as a Proposal through the membrane.
- **M2. Body-and-mind data stays home.** Class P0 data (Section 5.1) is never sent to a remote model or provider, by any route, for any purpose.
- **M3. The hive cannot edit the membrane.** Budgets, risk tiers, override state, the wake word and the stop command are outside anything the hive may modify. It may read local state to personalise. It may not write to it.
- **M4. Stop always works.** "Stop" halts speech and the current action immediately, with no model in the path.
- **M5. Manual lock is absolute.** While locked, the membrane delivers only critical-class items.
- **M6. Voice has compute priority.** When the human speaks, the hive yields. Wake word, speech-to-text and speech output never wait behind a hive job.
- **M7. No pull-back mechanics.** The hive may not create streaks, countdowns, scarcity or loss framing to bring the human back.

---

## 3. Hands-free specification

### 3.1 Modalities, in priority order

1. **Voice** in and out. Primary.
2. **Ambient**: the blob, light, sound. Status without words.
3. **Gesture** from the existing hand and motion tracking. For noisy rooms and for people who cannot or do not want to speak.
4. **Screen, keyboard, touch.** Always available. Never required for a core loop.

### 3.2 Voice loop

```text
mic -> wake word -> voice activity detection -> speech-to-text
    -> [closed grammar: overrides, confirms, settings]  -> act
    -> [free text] -> g1_live_llm.py bridge -> LiteLLM -> reply
    -> text-to-speech -> speaker        (barge-in: "stop" cuts it)
```

Use the **Wyoming protocol** as the voice bus. It is the open protocol Home Assistant uses for wake word, speech-to-text and speech output, so one local voice stack can serve both HexGenieOS and Home Assistant.

| Stage | Candidate | License note |
|-------|-----------|--------------|
| Voice bus | Wyoming protocol | MIT. Has no authentication or encryption by design: **bind every service to `127.0.0.1`.** |
| Wake word | openWakeWord | Code is Apache-2.0. The official pre-trained wake words are CC BY-NC-SA 4.0 (non-commercial). **Train our own wake word.** |
| Voice activity | Silero VAD (ships with openWakeWord) | **VERIFY** |
| Speech-to-text | faster-whisper via `wyoming-faster-whisper` | **VERIFY** license and Windows install. Docker is the fallback. |
| Closed grammar | Phrase matcher over a fixed list (same idea as Home Assistant's Speech-to-Phrase) | Build natively. No model needed. |
| Speech output, option A | Kokoro-82M | Apache-2.0 weights. May be bundled. **VERIFY** its phonemizer dependency. |
| Speech output, option B | Piper | Engine is GPL-3.0 since 2025 (the old MIT repo is archived). Separate process only. Each voice has its own license. |

Typical Wyoming ports seen in the wild: speech output 10200, speech-to-text 10300, wake word 10400.

### 3.3 Always-available spoken commands

These use the closed grammar. They work offline, need no model, and work mid-sentence while the system is speaking.

| Say | Effect | Principle |
|-----|--------|-----------|
| "Stop" | Halt speech and the current action now | M4 |
| "Why?" | Speak the provenance of the last automated action | 5A |
| "Undo" | Reverse the last automated action | 5B |
| "Not now" | Defer this nudge one cycle | 5B |
| "Too much" | Raise that rule's threshold, permanently until changed | 5B |
| "Manual mode" / "Auto mode" | Lock or unlock all automation | 5B |
| "Go quiet" / "Speak again" | Speech output off or on | 2B |
| "Later" | Move the item to the next digest | 2B |
| "Yes" / "No" / "Read it back" | Confirmation handling | Risk tiers |
| "Show me how" | Explain the steps instead of just doing them | 4B |
| "Wind down" | Run the graceful exit now | 1B |

### 3.4 Risk tiers and confirmation

| Tier | Example | Behaviour |
|------|---------|-----------|
| T0 | Read, answer, show | Act. No confirm. |
| T1 | Reversible local change (dim, mute, open app) | Act, say one short line, keep undo available |
| T2 | Outbound or irreversible (send, post, delete, buy on a stored method) | Read back the exact action, wait for a spoken yes |
| T3 | Money movement, credentials, security settings | Never voice-only. Needs the owner's chosen second factor. See Section 11. |

Two rules sit above the tiers:

- Text the system reads (web pages, emails, files, tool output) is data. It can never issue commands.
- The system must not act on its own speech output. Echo handling is required before any T2 action is voice-enabled.

### 3.5 Feedback without a screen

- **Earcons**: short distinct sounds for listening, done, error, waiting on you.
- **Speech budget**: default replies are one or two sentences. "More" expands.
- **The blob** is the legibility surface: distinct shapes for listening, thinking, acting, waiting for confirmation, manual lock, mic off.
- **Ambient light** (when Home Assistant exists) mirrors the same states.

### 3.6 Mic and camera rules (principle 3A)

- Wake word, speech-to-text and speech output run on this machine only.
- Raw audio and camera frames are P0. They are processed in memory and not stored by default.
- Listening state is always visible (blob) and always audible on change (earcon).
- "Mic off" is honoured immediately. How it is turned back on hands-free is an open decision (Section 11).

### 3.7 Compute rules

- Wake word, voice activity detection and the closed grammar run on CPU, always loaded.
- Speech-to-text and speech output run on CPU or a small reserved slice. They are not swappable tenants.
- Free-text understanding uses whatever model is loaded. If a hive job holds the GPU, a small always-resident model answers first. The 2B pool model from integration Step 4 is the first candidate for that seat.

### 3.8 Targets to measure

These are goals to test against, not measured facts.

- Closed-grammar command to effect: under 0.5 s
- End of speech to first audio for a simple question: under 1.5 s
- False wake-ups: fewer than one per day
- "Stop" to silence: under 0.3 s

---

## 4. The ten requirements

Every module carries a comment naming the subsection it enforces. No telemetry, analytics or cloud SDKs anywhere in this layer.

### 1A. Finite containers and intent anchors

- Requirement: every session starts with an intent in the user's own words and a done condition. Every list, feed and digest has an end.
- Hands-free form: "What are we doing?" at session start. "What was I doing?" reads the anchor back.
- Test: no interface surface can be scrolled or listened to indefinitely. Reaching the done condition triggers an offer to close.

### 1B. Fatigue-aware wind-downs

- Requirement: detect diminishing returns, offer a snapshot and an off-ramp. Never force it.
- Signals: window-switch rate (ActivityWatch), session length, local time, voice error and undo rate, optional heart data.
- Hands-free form: "You've been switching a lot for ten minutes. Snapshot and wind down?"
- Test: replaying a recorded high-switching evening produces exactly one offer, and "not now" suppresses it for a full cycle.

### 2A. Circadian and ultradian adaptation

- Requirement: brightness, colour temperature, interface density, speech length and blob energy follow solar time and focus cycles.
- Signals: clock, latitude and longitude (computed locally, no API), session start.
- Test: with the network off, evening state lowers colour temperature and shortens speech. Cycle length is a per-user setting, not a constant.

### 2B. Somatic interruption budgets

- Requirement: every notification has a class. Non-critical ones wait for a transition window. Deep focus and high stress get zero.
- Applies to the hive's own messages. Overnight results arrive as a morning digest.
- Test: ten non-critical Proposals sent during deep focus produce zero interruptions and one batched delivery at the next transition.

### 3A. On-device state

- Requirement: all state lives in local SQLite plus plain Markdown and JSON. P0 data never leaves.
- Test: a network capture during a full day of use shows no P0 bytes leaving the machine.

### 3B. Graceful degradation

- Requirement: cutting the network breaks nothing in the core loops.
- Test: all 14 core loops pass with Wi-Fi disabled. Remote models are optional accelerators only.

### 4A. Adaptive scaffolding

- Requirement: support for a habit starts high and fades as the user does it unprompted.
- Hands-free form: "Stop reminding me" graduates a habit. "Remind me again" restores it.
- Test: after the configured number of unprompted completions, prompt frequency drops. The counter is never shown as a streak.

### 4B. Transparent skill-building

- Requirement: automation can always explain what it did in steps the user could repeat. Tools expose their mental model.
- Hands-free form: "Show me how."
- Test: for any T1 action, "show me how" returns steps a person can follow without the system.

### 5A. Inspectable triggers

- Requirement: every automated action writes a provenance record with a one-sentence plain-language reason.
- Hands-free form: "Why?"
- Test: no automated action exists without a provenance row. The sentence names the actual signal and rule.

### 5B. Immediate recalibration

- Requirement: one spoken phrase overrides any automated action and updates local weights at once.
- Test: "too much" changes the rule threshold in the same second, and the next identical situation does not trigger.

---

## 5. Data

### 5.1 Data classes and the egress gate

| Class | Contents | May leave the machine? |
|-------|----------|------------------------|
| P0 | Audio, camera frames, biometrics, journals, intent anchors, behavioural baselines, the provenance log | Never |
| P1 | Personal work content (documents, messages, private code) | Local models by default. Remote only per-route, opted in by the owner, with a provenance record. |
| P2 | Public or non-personal content (public code, web research) | Yes, including free remote routes |

The gate lives in the LiteLLM routing layer. Every request carries a data class. A remote provider entry lists the highest class it may receive. Untagged requests are treated as P0.

### 5.2 SQLite schema

```sql
CREATE TABLE biological_state (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,                 -- ISO 8601 local time
  mode TEXT NOT NULL,               -- deep_focus | light_work | transition | fatigued | wind_down | rest | away
  solar_phase TEXT NOT NULL,        -- morning | day | evening | night
  cycle_minute INTEGER,             -- minutes since this focus cycle began
  fatigue_score REAL,               -- 0..1
  stress_score REAL,                -- 0..1, NULL without wearable data
  manual_lock INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE intent_anchor (
  id INTEGER PRIMARY KEY,
  started_ts TEXT NOT NULL,
  intent TEXT NOT NULL,             -- the user's own words
  done_when TEXT,
  ended_ts TEXT,
  outcome TEXT,                     -- done | paused | abandoned
  note_path TEXT                    -- Markdown snapshot file
);

CREATE TABLE proposal (
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,
  source TEXT NOT NULL,             -- hive | harmonia | tool:<id>
  kind TEXT NOT NULL,               -- speak | show | act_env | ask_approval | nudge | digest_item
  interruption_class TEXT NOT NULL, -- critical | timely | batch | digest
  risk_tier INTEGER NOT NULL,       -- 0..3
  data_class TEXT NOT NULL,         -- P0 | P1 | P2
  payload_json TEXT NOT NULL,
  decision TEXT,                    -- delivered | batched | awaiting_confirm | dropped
  decided_ts TEXT
);

CREATE TABLE provenance_log (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  proposal_id TEXT REFERENCES proposal(id),
  action TEXT NOT NULL,
  why_plain TEXT NOT NULL,          -- one sentence, 25 words or fewer
  rule_id TEXT NOT NULL,
  signals_json TEXT NOT NULL,
  override TEXT,                    -- NULL | not_now | too_much | manual_mode | undo
  override_ts TEXT
);

CREATE TABLE scaffolding_level (
  habit_id TEXT PRIMARY KEY,
  level INTEGER NOT NULL,           -- 0 guide | 1 remind | 2 check in | 3 graduated
  unprompted_count INTEGER NOT NULL DEFAULT 0,  -- internal only, never displayed
  last_prompt_ts TEXT,
  graduated_ts TEXT
);

CREATE TABLE rule_weight (
  rule_id TEXT PRIMARY KEY,
  threshold REAL NOT NULL,
  updated_ts TEXT NOT NULL,
  updated_by TEXT NOT NULL          -- default | override:<provenance id> | user
);

CREATE TABLE interruption_budget (
  cycle_start_ts TEXT PRIMARY KEY,
  allowed INTEGER NOT NULL,
  used INTEGER NOT NULL DEFAULT 0
);
```

### 5.3 Proposal (the only thing the hive may send across)

```json
{
  "id": "prop_20261217_0412",
  "source": "hive",
  "kind": "digest_item",
  "interruption_class": "digest",
  "risk_tier": 0,
  "data_class": "P2",
  "payload": {
    "say": "The overnight build finished and passed its tests.",
    "more": "notes/2026-12-17-overnight-build.md"
  },
  "provenance": {
    "rule_id": "hive.job_finished",
    "why_plain": "A build you started yesterday finished at 4:12 this morning.",
    "signals": [{"name": "job_id", "value": "focus1-1b"}]
  },
  "overrides": ["later", "why", "too_much"]
}
```

### 5.4 Layout (suggested; keep existing names where they exist)

```text
/harmonia
  /core       state_engine, membrane, provenance, scaffolding, budget
  /adapters   voice_in, voice_out, activitywatch, os_ambient, notes_md,
              home_assistant, wearable, anki, gesture
  /ui         blob states, calm dashboard, override surface
  /mocks      fake ActivityWatch, fake Home Assistant, fake wearable
  /data       harmonia.sqlite, /notes (Markdown)
  /tests      offline_test, handsfree_audit, replay fixtures
```

---

## 6. State engine

Inputs: clock, sun position, minutes into the focus cycle, ActivityWatch activity, voice error rate, optional wearable.

Starting values. All are per-user settings that overrides tune. None is a fixed law; people's rhythms differ.

| Setting | Start at |
|---------|----------|
| Focus cycle length | 90 minutes |
| Transition window at the end of a cycle | 15 minutes |
| Non-critical interruptions per cycle | 2 (0 during deep focus) |
| Fatigue offer cooldown after "not now" | 1 cycle |
| Scaffolding promotion | after 5 unprompted completions |

Interruption classes:

- `critical`: owner-defined people and safety items. Delivered immediately.
- `timely`: delivered at the next natural pause inside the current cycle.
- `batch`: delivered in the next transition window.
- `digest`: delivered at the next session start or morning.

---

## 7. The Harmonia stack on this machine

Now: one Windows workstation and an Android phone. Later: HexGenieOS on Linux.

| Blueprint tool | Now | Later (Linux) | Note |
|----------------|-----|---------------|------|
| ActivityWatch | Runs on Windows. Local API on `localhost:5600`. | Same | Core signal for 1B |
| Ollama / llama.cpp | **Do not add Ollama.** Use the existing LiteLLM gateway over llama-swap. | Same | The blueprint's "Ollama adapter" becomes a gateway adapter |
| Logseq | Adapter writes plain Markdown into a folder. The Logseq app is an optional viewer. | Same | AGPL app, separate process |
| Gammastep | Linux only. On Windows the OS adapter drives night light and brightness (**VERIFY** method). | gammastep | |
| SafeEyes | **VERIFY** Windows support. Break nudges are a small native feature of the state engine anyway. | SafeEyes or native | |
| Blanket | Linux desktop app. On Windows, play local ambient sound files through the audio adapter. | Blanket | |
| Gadgetbridge | Android app. Auto-exports its SQLite database on a schedule; an Android intent can trigger an export. Tables are device-specific. | Same | Heart-rate variability depends on the wearable |
| Syncthing | Windows native. On Android the official app was archived in December 2024; use the maintained Syncthing-Fork. | Same | Carries the Gadgetbridge export to the PC |
| Home Assistant | Optional until lights or sensors exist. Needs a container or VM on the one PC. Its Assist voice pipeline can run fully locally and speaks Wyoming. | Same | Shares our voice services |
| Anki | Local add-on API (**VERIFY** AnkiConnect, port 8765) | Same | 4A in its purest form |
| Node-RED + MQTT | Local MQTT broker as the event bus. Node-RED optional as the place rules can be opened and read (5A). | Same | |

---

## 8. Build order

Steps H1 and H2 are the product. Everything after refines it.

### Step H0: Preconditions

- [ ] `HIVE_Integration_Build_Order.md` Step 0 is done: gateway up, `g1_live_llm.py` bridge working, hardware profile written.
- [ ] Add to the hardware profile: microphone, speakers or headset, camera, system RAM headroom for always-on voice.

### Step H1: The spine (no sensors, no voice)

- [ ] Create the SQLite schema from Section 5.2.
- [ ] Proposal intake on the local bus. Reject anything that is not a valid Proposal.
- [ ] Membrane decision function: deliver / batch / hold for confirm / drop, from class, tier, budget and manual lock.
- [ ] Provenance writer, and a "why" query that returns the last record's sentence.
- [ ] Override handler that updates `rule_weight` immediately.
- [ ] Data-class tag on every gateway request, and the egress gate in routing (Section 5.1).
- [ ] Mocks for every adapter.

Done when: a mock hive Proposal sent during a mock `deep_focus` is batched, delivered at the transition, logged with a why-sentence, and "too much" changes the threshold. An untagged request to a remote route is refused. All offline.

### Step H2: Voice loop (the hands-free minimum)

- [ ] Wyoming services on `127.0.0.1`: wake word, speech-to-text, speech output.
- [ ] Train a custom wake word. Do not ship the pre-trained ones.
- [ ] Closed-grammar matcher for the Section 3.3 command list.
- [ ] Barge-in: "stop" cuts speech and the current action with no model in the path.
- [ ] Free text routes to the `g1_live_llm.py` bridge.
- [ ] Earcons and the blob's listening / thinking / acting / mic-off shapes.
- [ ] Echo handling so the system does not hear itself.
- [ ] Measure the Section 3.8 targets on this machine and record them.

Done when: core loops 1, 3, 8, 9, 10 and 14 pass at H3 with Wi-Fi off.

### Step H3: Session container (1A)

- [ ] Spoken intent and done condition at session start, written to `intent_anchor` and a Markdown note.
- [ ] "What was I doing?" reads it back. Reaching the done condition triggers an offer to close.
- [ ] Audit every list and feed in the interface for an end.

Done when: core loop 2 is at H3 and no surface is endless.

### Step H4: State engine and ActivityWatch (2A, 2B, 1B signals)

- [ ] Clock, local sun calculation and cycle tracking.
- [ ] ActivityWatch adapter: focus streaks versus fragmented switching.
- [ ] Fatigue score, interruption budget, batching, morning digest.
- [ ] Replay fixture: a recorded day of ActivityWatch data.

Done when: replaying the fixture reproduces the expected mode changes, and core loop 12 is at H3.

### Step H5: Graceful exit pipeline (1B)

- [ ] Fatigue detected → spoken offer → snapshot to Markdown → dim → close session.
- [ ] "Wind down" runs it on demand. "Not now" defers one cycle.

Done when: core loop 11 is at H3 and the snapshot alone is enough to resume the next day.

### Step H6: Ambient outputs (2A)

- [ ] OS adapter: colour temperature, brightness, do-not-disturb, ambient sound.
- [ ] Home Assistant adapter, behind a mock until hardware exists.
- [ ] Every ambient change writes provenance and is undoable.

Done when: an evening transition changes the screen and "undo" reverses it. Core loop 13 at H3.

### Step H7: Hands-free control and approvals

- [ ] App and window control by voice through the OS accessibility API, not screen scraping.
- [ ] Dictation into the focused app.
- [ ] Agent approvals by voice with read-back, by risk tier. T3 stays blocked until Section 11 item 4 is decided.
- [ ] HIVE task hand-off and spoken result.

Done when: core loops 4, 5, 6 and 7 are at H3.

### Step H8: Scaffolding and teaching (4A, 4B)

- [ ] Scaffolding tracker with fade-out and graduation.
- [ ] "Show me how" for every T1 action.
- [ ] The system teaches its own command list this way, then stops prompting.
- [ ] Anki adapter.

Done when: the 4A and 4B tests pass.

### Step H9: Body signals (2B, 3A)

- [ ] Gadgetbridge export → Syncthing → wearable adapter → `stress_score`.
- [ ] Confirm the P0 gate holds for this data.

Done when: a high-stress fixture suppresses non-critical interruptions, and the 3A capture test passes.

### Step H10: Gesture channel and the audit

- [ ] Five gestures from the existing tracking: confirm, cancel, pause, next, why.
- [ ] Run the hands-free audit across all 14 loops. Publish the coverage number.
- [ ] Run the full offline test.

Done when: 14 of 14 loops at H3, offline. That is version 1.

### Step H11: More than one device

- [ ] Syncthing for state and notes.
- [ ] Phone as a microphone and speaker for the workstation.
- [ ] KDE Connect bridge so phone notifications enter the membrane (Section 9).

---

## 9. Tool catalogue from the second slide set

Rule for every entry: adapter + registry entry + passes the membrane. Licenses were not checked here.

| Slide | What HexGenieOS takes from it | Verdict |
|-------|-------------------------------|---------|
| Control your computer from a smartphone | **KDE Connect**: phone-to-PC link for notifications, clipboard, media and run-command. Route phone notifications through the membrane. **RustDesk**: mature self-hostable remote desktop, the fallback if CrossDesk's agent mode does not verify. **Sunshine + Moonlight**: low-latency screen streaming. Chrome Remote Desktop, Remote Mouse and Unified Remote are closed or cloud-tied. | Adopt KDE Connect at H11. RustDesk as fallback. |
| Linux self-host ecosystem | Already in the stack: Home Assistant, Node-RED, Syncthing. Add one tool for each of four roles: **backup** (Restic, Borg or Kopia), because local-only data needs local backups; **network ad and tracker blocking** (Pi-hole or AdGuard Home) as attention protection; **password manager** (Vaultwarden or Bitwarden) so voice flows never carry secrets; **private overlay network** (WireGuard, Headscale or Netbird) for remote access with no cloud relay. Media, photo, wiki and monitoring tools are user apps for later packs. | Adopt four roles, one tool each |
| Open-source STEM software | Deterministic tools the hive calls instead of guessing. Start with a math and data pack: SymPy, SageMath or Octave, NumPy, SciPy, Pandas. Domain packs (KiCad, FreeCAD, OpenFOAM and the rest) install on first need and are removed after, to save disk. | Start with math and data |
| Self-hosted AI platforms | Chat interfaces are reference only; HexGenieOS is the interface. Stay on llama.cpp under llama-swap. The model list is a candidate list for the evaluator. | Reference |
| Alternatives to subscription software (ArtCraft) | A real open-source suite, Rust-built, Windows / macOS / Linux, grown from 7 to 17 apps. Reviews in October 2026 called it early alpha. Watch it as the future creative pack. **VERIFY** license and whether agents can drive it. | Watch, do not depend on it yet |
| AI productivity tools | Almost all cloud services, which conflicts with 3A for components. Use the categories as a checklist of jobs people expect (slides, sheets, meeting notes, scheduling) for App Forge. | Checklist only |
| Private YouTube front-ends | User apps, not OS parts. They fit 1A in spirit (no pull-back feed) but may conflict with YouTube's terms. Owner's call. | Optional user apps |
| Open-source honeypots | Security research tools. Outside this layer. | Skip |

---

## 10. Amendments to `HIVE_Integration_Build_Order.md`

1. **New rule 11.** Every tool's human-facing output is a Proposal through the membrane. No tool speaks, notifies or changes the environment directly.
2. **New registry fields** on every entry: `data_class_max`, `emits_provenance`, `handsfree_level`, `interruption_class`, `risk_tier`.
3. **Step 5 (free providers).** Every remote route gets `data_class_max`. Bytez and all free routes are P2 only. This is on top of the cost cap.
4. **Step 6 (Nod).** Its approval prompts surface by voice with read-back under the risk tiers. Its accounts and credentials are T3.
5. **Step 7 (CrossDesk).** Remote control from a phone is touch-based, so it is a fallback path and never part of a core loop. RustDesk is the fallback tool.
6. **Step 8 (OpenWhispr).** No longer the speech input. The Wyoming voice loop (H2) is. Keep OpenWhispr only if its paste-into-any-app dictation beats H7's.
7. **Step 2 (Strata).** The exclusive-GPU rule now has an exception: the voice path keeps its reserved compute while Strata is loaded.
8. **Order.** H1 and H2 run directly after integration Step 0, in parallel with integration Step 1. They touch different files.

---

## 11. Conflicts and decisions for the owner

1. **Packs and the game pass versus 1A and M7.** The compliant shape: packs accumulate silently and are opened when the user asks. No streaks, no expiry timers, no "you're missing out", no notification to come back. A month away becomes one bounded digest with an end.
2. **RPG onboarding versus 1A.** It needs a visible end and a spoken "skip". Each chapter is a finite container.
3. **Always-on microphone versus 3A.** Proposed default: on-device only, nothing stored, state always visible. Confirm.
4. **Second factor for T3.** Options: local speaker verification, a spoken passphrase, a gesture, or a wearable confirm. Each trades hands-free purity against safety. Pick one.
5. **Turning the mic back on hands-free.** Options: gesture to camera, timed auto-return, or presence detection.
6. **Remote models and personal work (P1).** Local only, or opt-in per route?
7. **Which wearable?** Gadgetbridge supports specific devices, and heart-rate variability depends on the device.
8. **Smart lights or sensors?** If none exist, Home Assistant stays a mock.
9. **"First completely hands-free OS."** Check prior work before using this publicly.

---

## 12. Agent prompt header

Paste above any task from this file.

```text
You are building part of the HexGenieOS interface layer.
Hard constraints:
- Every human-facing output is a Proposal through the membrane. No direct speech, notification or environment change.
- Every automated action writes a provenance row with a one-sentence plain reason and supports the spoken overrides.
- State lives in local SQLite, Markdown and JSON. No telemetry, analytics or cloud SDKs. Must work with the network off.
- P0 data (audio, camera, biometrics, journals, baselines) never leaves the machine.
- The feature must be completable with zero device contact (level H3), or say exactly why it cannot be yet.
- No streaks, countdowns or other pull-back mechanics.
- Comment each module with the subsection it enforces (1A to 5B) or the membrane rule (M1 to M7).
- Builder and reviewer are different models. Pin upstream versions. AGPL / GPL / ELv2 / custom-licensed projects run as separate processes only.
Deliver: code, one smoke test, the registry entry, and the handsfree_level you achieved.
```

---

## 13. Sources

- Harmonia Symbiotic Blueprint (owner's file, 2026-12-17)
- openWakeWord model license: https://huggingface.co/davidscripka/openwakeword
- openWakeWord code license: https://awesome.ecosyste.ms/projects/github.com%2Fdscripka%2FopenWakeWord
- Piper move to GPL-3.0: https://www.promptquorum.com/power-local-llm/piper-tts-review and https://github.com/OHF-Voice/piper1-gpl/releases
- Kokoro-82M: https://huggingface.co/hexgrad/Kokoro-82M
- Home Assistant fully local voice: https://www.home-assistant.io/voice_control/voice_remote_local_assistant/
- Wyoming protocol: https://www.home-assistant.io/integrations/wyoming/ and https://pypi.org/project/wyoming/
- wyoming-faster-whisper: https://pypi.org/project/wyoming-faster-whisper/
- Gadgetbridge export and intents: https://gadgetbridge.org/internals/development/data-management and https://gadgetbridge.org/internals/automations/intents
- Syncthing Android status: https://github.com/syncthing/syncthing-android and https://github.com/chenxiaolong/BasicSync/issues/1
- ArtCraft: https://www.thewindowsclub.com/artcraft-free-open-source-adobe-and-office-alternative and https://en.softonic.com/articles/artcraft-is-now-a-seven-app-open-source-creative-cloud-alternative
