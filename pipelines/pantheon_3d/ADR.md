# Pantheon 3D: local image-to-GLB pipeline

Status: built 2026-12-23, uncommitted. Everything runs on this PC (RTX 5070 Ti, 16 GB). No API, no credits.

## Decisions

| Step | Choice | Why |
|---|---|---|
| Clean A-pose views | FLUX.2 Klein 4B (fp8) edits the board crop | The boards show half-hidden, posed figures; the mesh model needs a full body from several sides |
| Mesh and PBR | Pixal3D, multi-view, int8, in ComfyUI v0.47.5 | Takes several views and makes colour, metal and roughness maps within 16 GB |
| Size, origin, triangles, colour fixes | Blender 4.5, headless | Already installed |
| Skeleton and weights | `blender/skeleton.py`: one 22-bone skeleton, joints marked per god, weights by geometry | Same names and rest pose on every god, so one animation fits all; same result every run; no graphics card |
| Moving face | `face_marks.py` finds the face with MediaPipe FaceLandmarker (Apache-2.0); `faces.py` cuts the lip line, adds a mouth and teeth, and shapes nine moves | No marking by hand; one set of moves for every god, sized to each face; stays inside the 4 MiB pack limit |
| Checks | `finish.py` reads the finished GLB bytes | It does not trust what the exporter reported |

## Safety
- ComfyUI is a pinned copy beside Ian's own install, which is unchanged.
- Packages come from hash locks. Every model has a pinned SHA-256.
- The everyday local model is unloaded while a stage uses the card, then put back.

## Use

```
setup_env.ps1                                   # safe to repeat; --check changes nothing
generate_gods.py refs       --god loki          # board crop -> assets/pantheon_refs/<god>/{front,left,back}.png
generate_gods.py item-refs                      # item pictures
generate_gods.py mesh       --god loki          # -> work/<god>/mesh.glb
finish.py                   --god loki          # first pass: also renders raw_face.png
generate_gods.py face       --god loki          # clean face picture, projected on the next finish
generate_gods.py item-mesh
finish.py                                       # builds and checks everything -> output/pantheon_glb/
face_marks.py                                   # work/<god>/shots/face.png -> faces.json; look at work/<god>/marks.png
pack_home.py                                    # -> the Home Room packs, with moving faces
```

`face_marks.py` needs its own environment: `uv venv --python 3.12 <dir>`, then
`uv pip install --python <dir>/Scripts/python.exe --require-hashes --no-build -r requirements-faces.lock`. Its model is pinned by SHA-256;
the script names the download. Nothing else needs it: `faces.json` is kept with the code.

Run `generate_gods.py` with HIVE's Python (it starts the engine in its own). `gods.json` holds each god's crops,
description, items, height and system. Look at the views before meshing: a wrong view makes a wrong model.

## At work, and handing over (24 December)
Every Home Room pack has three more clips: `WORK`, his own task as a loop with the item's turning baked in, and `GIVE` and `TAKE`, 1.6 s with the
free arm. All start and end exactly as he stands. They add 37 to 50 kB to a pack; the largest pack is 2.99 MB.
- The keys are data: the `WORK` and `HAND_OVER` tables in `pack_home.py`. `act()` draws a smooth line through them, speeds up into a hit and stops there.
- The arm angles were solved once from where each palm has to be, for that body and that grip. Change a skeleton or a grip and they need another look.
- Items with `level` keep pointing the same way while the arm moves; the others turn with the hand. `pack.mjs` turns a staff about the fist.
- The 24 have no fingers, so a hand plucks, writes or rubs with the whole palm, and the abacus beads and lyre strings do not move by themselves.

## Fingers (27 December)
`make_god.py pack` ends with `fingers.py` (numpy only): it takes the finished full and lean pack and adds finger bones, so `pack_home.py` and the 48 packs
stay as they are. What it found is in the job's `fingers.json`.
- Found on the skin, no marks: how far each point is from the wrist along the skin, and where that map forks. Shortest and lowest fork = thumb; exactly
  four more = five fingers (`J_Bip_R_Thumb1..3`, `Index`, `Middle`, `Ring`, `Little`), anything else = a mitten (thumb and `Middle1..3`). No thumb to be sure
  of: the hand stays as it was and the record says why.
- The grip is the bones' rest pose, so no clip but GIVE and TAKE (free hand) has finger keys. Each joint closes until it touches the shaft, measured on the
  item 24 cm up or down from where the hand held it; the thumb is laid on from the other side. Skin may go 1.5 mm in.
- Forearm and wrist turn in every clip so that the fist stands across the shaft (at most 120 and 60 degrees); what is left over, the item gives in.
- An item without a shaft (orb, book, drive) is held by a slightly curled hand under it.
- `extras.palm` and `extras.core` tell `pack.mjs` where the fist and the shaft's middle are. A pack without them stands as before.
- Limits: skin between two fingers that have grown together can go up to 8 mm in (Thor). A thick or twisted thing, like the snakes on Hermes' staff, gets a
  weak grip. The lean mesh is coarse at the hands and shows cracks, with or without fingers.
- A cape that has grown onto the elbow in the mesh rises with that arm (Skadi, EXCITEMENT). Tighter arm weights did not help; the mesh would have to be cut there.

## Limits
- Faces move (blink, brows, smile, frown, open mouth) only in the Home Room packs, not in the full `god_*.glb` files.
- A hive god painted without pupils gets them drawn before her face goes onto the mesh (`face_marks.py --eyes`); the 24 were not touched.
- The eyes are painted on, so they close but do not look around. Nothing speaks yet, so there is no lip-sync.
- Cloth is part of the body mesh and follows the bones; it does not simulate.
- All 24 are in the Home Room build (161 MB, opens in about 3 s). No Draco or Meshopt, because its loader rejects both. If opening ever gets slow,
  gzip the packs in the page first: about 30% smaller.
- The 24 installed gods still have one bone per hand; new packs get fingers (below).

## Tried and dropped: SkinTokens for the rig
It gave each god a different number of bones (76, then 40), many predicted joints were outside the body, and its weights tied capes to arms and
crushed several heads. Given a fixed skeleton it still failed on five of seven gods. The checks in `finish.py` were tightened because of this:
they test where each bone sits and what it moves, not only its name.

## Letting the hive make one (24 December)
`python -m scaffold.exec_graph run scaffold/exec_graph/examples/god.json --folder DIR --set name=... --set look=...` runs five steps with
`scaffold/exec_graph/god_driver.py` and `make_god.py`: pictures, somebody looks, meshes, body, pack. It stops after the pictures and prints a code;
look at `DIR/steps/n1_pictures/LOOK_AT_THIS.png`, then run `DIR/graph.json` again with `--set seen=CODE`. New words or a new seed need a new look.
- The new god borrows the pose, build, joints, gestures, grip and task of one of the 24 (`body`). So the item must be of the kind that god holds:
  `HOLDS` in `make_god.py` lists the kinds and bodies, and any other pair is refused. It gets no role and no place in the room.
- It keeps the colours that were asked for; the violet and gold rules in `optimize_glb.py` are for the 24.
- The borrowed joints fit him only roughly, so `onto_arm` in `skeleton.py` moves elbow and wrist to the middle of his own arm (first seen on Selene).
- His face picture is laid on as framed: `line_up` matches edges with a smeared bake and moved Selene's face 48 px down. Under the painted face the bump
  map is flattened and grey smears stop being metal, because the old face is baked into both. The 24 keep theirs.
- Leg weights in `skeleton.py`: the right leg used to wipe the left leg's share where both met, so the inner side of a left shoe followed the right foot. This is
  fixed for new bodies; the 24 finished ones are mended by `own_legs()` in `pack_home.py`.
- Look at `DIR/steps/n5_pack/LOOK_AT_THIS.png` before anybody installs the result: checks measure a god, they do not see him.
- It refuses to start while `modly-coordination.ndjson` shows somebody else on the graphics card, and writes its own start and end there.
- Everything stays in DIR: the result is two packs and their pins, not a change to the Home Room. Putting a god in the room is a reviewed change.
- `HIVE_PANTHEON_ART` is the folder with the 24 gods' pictures, `HIVE_PANTHEON_FACES` the Python of the face environment, with
  `face_landmarker.task` in that environment's top folder.

### From a plain wish (26 December)
`python -m scaffold.exec_graph wish "Make me ..." --folder DIR`: the prompt engine (`scaffold/prompt_ir/creation.py`) sorts the wish into must-haves in its own words, facts
the model adds, and open questions; it picks two or four legs; then HIVE's local model fills in the order (`IntentPlanner.fill`), the check judges it, a refused order goes
back with the reason (three tries), then the pictures are painted and the run stops for somebody to look. `DIR/wish.json` keeps every question and raw answer. `GUIDE` in
`god_driver.py` says what a painter needs in an order. Nobody edits an order: when it is no good, improve `GUIDE` or the check and start again from the wish.
Each prompt is worded for the model that reads it, from `scaffold/prompt_ir/fixtures/models.json`; what the painter was told is in the picture job's `words.json`. `--seed` is for
comparing two pictures.
`hem()` measures where a long robe ends, so `robe` in `MARKS` is only needed where it is wrong.

### What nine more taught us (26 December)
The gods of the city adverts were made this way. What the engine cannot see for itself goes in `MARKS` in `make_god.py`, by name, after looking:
- A side view that strides gives the mesh four shoes (Thor). `TURN` asks for feet together, which works for most; where the legs still stride, `views` leaves the
  side view out of the mesh. Borrowers of Hephaestus and Iris get front and back only, like those two.
- Long clothes balloon at the knee when he walks: `robe`, how high they end and how much they swing. `joints`: where the lender's marks miss (Freya's ankles).
- Eyes landed on Freya's helmet, because the mesh's head is not where the picture has it. `onto_face` now finds eyes, nose and mouth in both and moves the picture;
  its log line says by how much. When they disagree it moves nothing, so look at the face; `face` moves it by hand (Thor's
  helmet hid his eyes from the finder).
- White clothes showed grey patches: cloth has an inner wall, and thinning the body out pushed it through the outer one. `one_sided` draws
  only the outside. Not for everybody: on boots and leather it opens cracks.
- No words put Janus' second face on the back of his head. `mend_back` edits the finished back view once more.
- `install_walkers.py GODS_DIR NAME...` puts lean packs in the walkers of the World Tree. That gives no seat, role or place in the Home Room.

## Animals, and photographs of real things (27 December)
A four-legged animal is made like a god up to the mesh, then goes its own way: `make_god.py animal_mesh` and `animal_body`, `examples/animal.json` for the hive.
- The mesher wants every view at one scale, but its cutter fills the frame with each. `one_scale()` measures the outlines first and gives the short ones more room.
- Nobody marks joints: `skeleton_animal.find()` finds them on the mesh or refuses, and then the step photographs the bare mesh so that a person can see why.
- `animal_pack.py` writes the .glb in numpy, 26 bones with STAND and WALK, both by formula: no captured motion in it. `blender/animal_shots.py` only takes the pictures.
- scipy is pinned with its hashes in `requirements-animal.lock`; it was already in the runtime.
- Pictures taken from slightly above give a body that leans: `settled()` puts it on its feet, up to 12 degrees. A tail that hangs to the floor counted as a fifth leg: `hangs_down()`, `part_tail()`.
- `cast` (0-99) asks for another mesh from the same approved pictures; it is no new picture, so the yes still holds. It cannot mend what the pictures disagree about.
- `make_god.shaft_in_the_fist()`: a strap on one side of a spear moved it out of the hand, because the packer trusted the bounding box.

The painter does not know every old thing by name. An order's item, or the being itself, may name a photograph: `item_picture`, `look_picture`. It lives outside this
repository in its own folder with a `source.json`: museum, object, page, licence, SHA-256 and in plain words what it shows. Without a free licence, or when a byte
differs, the order is refused. The prompt engine tells the painter what to take from the photograph; without one everything is as before.
On a day when others fill the PC's memory, `HIVE_COMFY_HEADROOM_GB=6` leaves card memory free and reads the models and a mesh's picture features (10 GB) from files. Slower, but it gets through.

### Mending pictures, checking views, an animal's face (run 4, 27 December)
- `earlier_picture` keeps an earlier run's pictures of the same being. For an animal the side view is the start for the other views; for a person only what is wrong is painted again, one part of
  one view at a time, and every other pixel stays byte for byte. `wrong` lets somebody who looked name a part ("back hand 1, front shoulder 1 gold cape"); 1 is on the left of the picture.
- `views.py` checks views without a model. Animals: ears, tail and height must agree between side, front and back; of six pictures of each side the ones that agree are kept.
- What a person's pictures get wrong is asked of a local model, `gemma-4-e4b-it-qat`. On 21 finished sets: hands mostly right, but it called some palms backs (anubis, gaia, hermes, janus, khepri, skadi);
  an item in two metals 4 of 4; the neck right on Bastet but false alarms on four who wear a headdress (anubis, thoth, ganesh, cerberus); a shoulder where cloth runs into skin never. `views.fade()`
  measures the last one, though not gold on fair skin: that has to be named. Nearly all of the 24 have palms behind.
- Of six mended pictures one is kept: a hand that the judge accepts and that keeps the outline best; a shoulder with the longest new hem, a neck with the most of its new colour, an item that lost its
  grey parts and changed least otherwise (`new_hem`, `new_colour`, `one_metal`). The judge called a half steel sistrum bronze and a mended neck wrong, so these three are measured. When none is good the step says so and stops.
- An animal's face: the painter fills both eyes, then the lips, with green, three pictures each; `face_dots.py` reads the places, takes the middle one and refuses when they differ by more than 3 % of the picture.
  Against the marks made by hand: eyes within 2.2 % on all four heads; mouth within .5 % on the two with a muzzle (anubis, cerberus). A beak and a trunk hide the mouth: thoth and ganesh are refused.
- The same is done to the approved front picture, and `face_dots.fitted()` lays that face on the mesh's head by its eyes and mouth, as people have had it all along: the mesh's own face was a smear with
  drooping eyes. Too unlike to fit: the head keeps the face of the mesh.
- A muzzle ends just below its mouth, so the dark hollow behind the lips hung out under the chin; with `arched` it now goes back behind the throat (`faces.py`). The 48 packs do not use it and stay byte-identical.
- `onto_leg` in `blender/skeleton.py`: an ankle borrowed from a wider body moves into the being's own leg, with its toe, and the knee half as far. Bastet's stood beside her legs.

### Animals' faces, orange fur, and hands that bear a weight (run 5, 28 December)
- `animal_face.py` lays the approved front picture on a four-legged animal's head: `animal_body` builds him, photographs the head, finds eyes and nose in both, fits the picture and builds him again.
  Eyes and nose, not mouth: under a muzzle the painter's three mouths lie further apart than the 3 % that is allowed, the noses .5 %. No fit: he keeps the face of the mesh and does not blink.
  Colour, bumps and shine are put together once from the untouched bake, and how squarely the skin looks forward is taken over neighbouring triangles, or every triangle shows.
- He blinks: `faces.py` moves the skin above the eye down, as on a god. The green spot is only the iris; its slant is measured (`face_dots.level`) and the lids reach 1.6 times as wide.
- `optimize_glb.py`: what the generator did not call metal is not gold, whatever its colour, so orange fur gets its picture too; the edge runs out over a few dots. Only for beings the hive makes
  (`PANTHEON_OWN_COLOURS`): the finished gods are not touched. Check: `test_face_paint.py`, which needs Blender.
- GIVE and TAKE in `fingers.py`: the fingers shut and tighten before the arm lifts, the wrist gives in when the weight comes on and settles, the fingers let go one after another and the wrist comes up.
  Order, shares and angles were measured on three clips of Handcraft (github.com/kevintngo/handcraft @ af2c578e, MIT, Kevin Ngo): "Lift a case handle", "Cup a ball", "Offer a ring". No clip or code of it is in here. Its pace
  had to be shortened to .55: the room moves the parcel in .33 s. `WEIGHT` 0 to 1 is the one number between light and heavy. The page does not send a weight, so every pack carries one: .5.
- Open: an item is meshed from one front picture, so its depth is a guess. Bastet's sistrum is .78 m deep and .23 m wide.

## Adding or changing a god
Mark the nine joints in `gods.json` on the front view (body heights: x from the middle, z from the floor), run `finish.py`, then look at
`work/<god>/shots/` from all sides and `posed.png`. Extra geometry in front of or behind the body does not show from the front: Hephaestus first
came out with a second pair of boots because his side view disagreed with the front. Then run `face_marks.py` and `pack_home.py`.

Optional marks for bodies that are not plain people (all in `gods.json`):
- `gap`: a line between arm and body, when a hanging arm drags the leg or the dress (golem, pele, cerberus). `arm_reach`, `leg_reach`, `head_reach`,
  `hand_reach` and `snout` widen or narrow what a bone may move.
- `violet_skin`, `cloth`, `no_gold`: colour repairs for patches the mesher painted wrong.
- `face_by_hand`: a few measures for faces MediaPipe cannot find (golem, thoth, ganesh, anubis, cerberus). Only cerberus' middle head moves its face.
- `tail` in `pack_home.py`: no walking legs, the tail sways instead (genie).

A face shape never moves skin more than 4.8 cm; eyes drawn nearly shut (odin) get a minimum lift so "wide" still shows.
A long mesh run can fill Windows' memory commit; `generate_gods.py` then restarts the engine once and tries that god again.

## The walk (24 Dec)
Every god with feet walks a stride generated by NVIDIA MotionBricks (`walk.py` puts `walk_motionbricks.json` on his bones, numpy only). His legs are solved so
the foot that is down stays put, he lifts his feet at least .12 leg lengths and rises as far as his legs let him. The genie floats on our own `walking()`.
`bake_walk.py` makes the json from a lab folder outside the repository, seeded only with our own STAND and walking() poses: NVIDIA's sample clips are
evaluation-only and must never seed anything that ships.
A full step showed two faults in the bodies, both mended while packing. Long robes were tied to knee and shin and ballooned: `robe` in `pack_home.GODS`. The inner
half of the left leg followed the right one (Leg weights, above) and stretched like a web: `own_legs()`, for everybody with feet. It looked as if the legs had
grown together, but cutting them apart only tore legs and capes. Judge a walk from the side and from behind: from the front the web cannot be seen.
Bodies from the god-maker do not inherit `robe`. Check: `test_walk.py`.
