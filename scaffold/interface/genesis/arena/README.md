# Arcane Arena

A place of the Home Room with a page of its own: a city and a meadow, 24 gods with their spells, Genie who turns into whatever is needed, and monsters drawn in characters. Nothing here starts a job; it shows them.

    CITY_ROOT=D:/hive-work/city-pin-b42edd3 node arena/build-arena.mjs          # writes Arena.local.html (--check, --dev)
    node --test arena/logic.test.mjs arena/forge/forge.test.mjs arena/hero-city/hero.test.mjs

Open `Arena.local.html`, or `/arena` on the Coordinator. Only with the Coordinator: real jobs as fights, spoken chants, the graphics memory figure, Stop for HIVE. Without it every fight says that it is a rehearsal.

| File | What |
|---|---|
| main | connects everything, player input |
| stage, post, titan | drawing, corner shading from depth, bloom and tone, monsters as characters, and last the whole picture engraved in characters (the look of `spatial/ink.mjs`); giving the graphics card back |
| world, layout, pieces | land, blocks, destruction, `R` puts everything back |
| cast, brawler, genie-morph | gods as actors, 27 moves over their skeletons, Genie's forms |
| spell-fx, spell-fsm, gesture, senses | spells, prime / channel / release, hands, voice |
| director, theatre, clips, camera | which scene is on, how it is played, repeatable fights, shots |
| forge/, yard | building things on the processor, honest times, scaffolds |
| hero-city/ | the endless city; HexGenieOS only |
| ../genie/ | the Genie who is the menu: tap or `M` for his ring, hold for the favourite, drag to park |
| flat | the page without 3D: gods and spells to read, the ring, and that the fights need 3D |
| hive, book, sound | the wire to HIVE, the Grimoire, sounds made on the spot |

Same seed, same fight: `.replay.json` holds a god, a foe and a seed, nothing else is trusted from the file. A page script may call `pantheon.call(tool, args)`; the server checks the same rules again.
