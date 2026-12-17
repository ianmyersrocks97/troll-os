# Owner settings in force (recorded by the conductor, verbatim owner words)

17 Dec 2026, Ian, T3 thread "Take Over HexGenieOS Build":

> Install all and I list all limitations, you my unload the gpu as it benefits your work.

Read as (conductor's interpretation; "list" taken as "lift"):

- INSTALL: approved. Each install is still pinned (version + hash), licence read, size and removal recorded.
- Stage gates: do not stop for owner review between stages. Gemini (Antigravity) review still gates every commit.
- R1-R7: stand as written in Build Prompt v2.
- GPU: local models may be unloaded when that helps the work; restore the prior LM Studio state afterwards.
- NOT assumed lifted (needs Ian's explicit word): paid spend, pushing or deploying, changing the live page, release signing.

17 Dec 2026 (later), Ian, T3 thread auditing the Gemini critique report:

> 1. No obs needed that is old. 2. All of the functionalities visually have been tested on phone and thinking can be outsourced. 3 yes it continues we are making genieos full standalone operating system.

Decisions (conductor's reading in brackets):

- D-OBS: OBS coexistence is no longer a requirement. [Drop OBS frame-drop and OBS-aware VRAM gates from the plan; the 13.4/16.3 GB OBS probe of 26 Nov is history, not a constraint.]
- D-PHONE: The visual functionality has been tested on Ian's phone. [Owner phone testing stands as the visual evidence; a missing attached Pixel does not block stages. Measured numbers such as frame times still need a device run when a gate asks for them.]
- D-THINK: Thinking can be outsourced. [Heavy reasoning may run on hosted models, so local VRAM does not have to hold a large model beside the renderer. Paid spend still needs Ian's word per the 17 Dec settings above.]
- D-OS: The Linux image track continues. HexGenieOS is a full standalone operating system, not only a web client. [Fedora bootc and Debian live-build work stays in scope alongside the web stages.]

Audit kept in ../GEMINI-AUDIT-20261217.md. Brief for Gemini in ../GEMINI-STATE-BRIEF-20261217.md.

## Owner rulings, 17 Dec 2026 (second message)

Ian said: "Yes bundle, hold apk checks for last, canceled, confirmed"

In answer to the four open questions put to him, in the order asked:

1. **Licence (Q-H): bundle.** His own two coach-app files (`portal-board-jelly.mjs`, `character-phone-sensor.mjs`, AGPL headers) may be bundled into the client. This covers the owner's own code only; third-party GPL/AGPL programs still run as separate processes and are never bundled.
2. **Phone: hold phone and APK checks for last.** Do not wait on the Pixel 10. Build on software checks, keep every phone-only item marked NOT_RUN, and do all phone and APK checks together at the end.
3. **Old Codex thread: cancelled.** Its 21 Dec auto-resume is off (Ian's statement; not verified by the conductor).
4. **Materials: confirmed.** Wood = "fire", Ice = "crystal" (so the six boards map Jelly, Pond, Paper, Quilt, Wood, Ice to jelly, water, paper, cloth, fire, crystal).

Conductor's reading, not Ian's words: the "(second message)" interpretations above. Still not lifted: paid spend, pushing or deploying, changing the live page, release signing.
