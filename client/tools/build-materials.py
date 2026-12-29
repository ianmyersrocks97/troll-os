"""Compile the numbered structural patterns, world profiles, and type atlases."""
from pathlib import Path
import argparse
import base64
import hashlib
import json
import os
import re
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2] / 'scaffold/interface/genesis/arena/ascii'
FONT_SHA256 = '5590990c82e097397517f275f430af4546e1c45cff408bde4255dad142479dcb'
PITCH_RANGE = (.12, .264)
PITCH_CLASSES = {'Fine': (.12, .14), 'Medium': (.16, .21), 'Broad': (.22, .264)}
# Five groups of four per line in source order.
# 0 horizontal, 1 vertical, 2 stagger, 3 chevron, 4 weave, 5 scatter, 6 diagonal,
# 7 radial, 8 wave, 9 hanging, a cluster, b rising, c brace, d mirror, e branch, f sparse.
MOTIFS = """
2416 125a 4ac0 0344 47ed
0362 29a6 a470 7152 6dd7
1105 8e6e ba88 695a 8fa0
19a3 1199 de9f d715 19ee
889a 6f8b ae58 8797 be47
b6f7 047a 7e77 ab97 f7b0
2265 0846 8a40 1745 0464
4239 5444 1966 a46a 67c8
400c 5100 627d 9490 7475
11c5 2af4 1902 dc8e 8354
4b41 2271 0b31 5017 471c
7684 9757 97b7 491b 04d7
0942 706d d407 9117 3671
1aa5 e219 aa37 7d9a 10df
67c0 5a6e e485 477f 660c
"""
# Cells per metre. The pixel size of the individual type is independent.
TILE = [(4, 10), (10, 4), (7, 7), (7, 7), (8, 8), (13, 13), (8, 6), (5, 5),
        (5, 10), (12, 5), (8, 8), (8, 6), (5, 5), (6, 6), (9, 9), (14, 14)]
# Ten per line, for imported mesh names and the existing voxel and realm terminology.
ALIASES = """roof|shingles|clay tile,slate|slate tile,wood shingles,thatch|straw roof,corrugated iron|tin roof,brick|bricks|brickwork|red brick|masonry,cobble|cobblestone|cobbles|cobblestones|path,flagstone|paving|stone floor|pavement|paver,wall|stone wall|stone|ashlar|dressed stone|foundation|masonry wall,rock|boulder|rocks|boulders|fieldstone
plaster|stucco|tudor|plaster wall,log|logs|wood|timber|beam|post|truss|rafter|wooden|chair|table|stairs|stair|furniture|door,plank|planks|wooden floor|wood floor|floor|board|deck|floorboards|floorboard,parquet|herringbone,iron fence|fence|iron rail,chain link,window|lantern|lanterns|lit window,arch|archway,concrete|cement,vault|gothic vault
belly plates,dragon scales|dragon|scale,dragon wing,snake|reptile|scales,fish,fur|hair|monster fur|pelt,hide|coat|animal,feather|feathers|bird,plumage,insect|chitin|carapace
spider|arachnid,bone|bones|ribcage|skeleton,skull|cranium,muscle|flesh,amphibian,shell|turtle,quill|quills,tentacle|sucker,bat wing,iris|eye|eyes|eyeball
cliff|crag|mountain|mountains,basalt,strata|sediment,gravel|scree,sand|dunes|dune|sand dune,dry clay|clay,obsidian,magma|lava,amethyst|crystal|crystals|quartz|gem,moss|mossy rock
mud|mire,snow|snowdrift,ice|glacier,stalactite|stalagmite,pebble|pebbles|riverbed,coal|ore,sandstone,tundra|permafrost,sulfur,earth|dirt|soil|farmland|ground
tall grass|meadow|meadow grass|grass|blades,lawn|turf|short grass,leaves|leaf|foliage|tree|canopy|trees|forest|bush,conifer|pine|fir|spruce,bark|oak|trunk|tree trunk,birch,willow,vines|ivy|vine,fern,briar|bramble|thorns
wheat|grain,flowers|flower|wildflower|blossom,mushroom,lilypad|lily pad,cactus,autumn leaves,bamboo,kelp|seaweed,coral,branch|branches|twig
water|lake|pond|river,ocean|wave|waves|sea,waterfall,rapids|whitewater,rain,blizzard,fog|mist,smoke,cloud|clouds|cumulus|atmosphere,lightning
cauldron,puddle,oil,blood,slime|ooze,whirlpool|vortex,steam|geyser,frost,dew|dew drops,splash
campfire|fire|flame,dragon fire,ember|spark|embers|sparks,rune circle|magic circle,plasma|energy beam,forcefield|shield,portal,necrotic,halo,electric arc|tesla
gravity well,frost nova,poison gas,healing,afterimage,shockwave,stars|starfield,solar flare,ectoplasm,laser
chainmail|mail,scale mail,armor|armour|plate,rust|rusted iron,metal|steel|iron|blade metal,damascus,rivets|hull plating,diamond plate,gold|brass|filigree,copper|patina
chain|chains,barbed wire,sword|blade,gear|clockwork,grate|grating,bronze,chrome|mirror,wire mesh,molten metal,carbon fiber|carbon
burlap|cloth|fabric|character|robe|clothing,knit|wool,quilt|gambeson,silk|satin|curtain,velvet,plaid|tartan,straw|wicker,lace,leather|belt|boots,rag|rags|torn cloth
canvas|tent,rope|twine|hemp,carpet|rug,tapestry,denim,fur collar,bandage,spiderweb|web,fishing net|netting,paper|parchment|scroll
circuit|pcb,server rack,crt|scanline,hologram,glitch,cable|fiber optic,solar panel,vent,hazard stripes,nano armor
radar|sonar,waveform,data rain,laser grid,cryo pod,bulkhead,thruster,keypad|control panel,dial|tape reel,tv snow|tv static
books|bookcase|bookshelf|book,barrel,crate|box crate,coin|coins|treasure,honeycomb,bread,cheese,waffle,bottle,wax|candle
hay,firewood,ceramic|vase|pottery,stained glass,chalkboard,torn paper,cardboard,tire|tyre,sponge|pumice,bubble wrap
portcullis,spike trap,pressure plate,marble|pillar|column,bone wall,dungeon brick,pendulum,arrow slit,sarcophagus,torch|sconce
iron maiden,drain,rubble,hieroglyph,cell bars,pit,cage,altar,secret door,cobweb
potion,soul gem,spellbook,runic|runes|rune,coil,mercury|quicksilver,powder,astrolabe,hourglass,wax seal
incense,crystal ball,tarot,herbs,mortar|pestle,black flame,conduit|pipe,golem,scroll case,pentagram
ship hull,sail,rigging,ironclad,wheel,treads,trebuchet,battering ram,boiler,rail|tracks
aircraft,turbine,balloon,hovercraft,piston,porthole,wake,catapult,headlight,asphalt|road
biomechanical,hive wall,multi eye,void static,mycelium,exoskeleton,monolith,tendril,spore,corrosion
alien flora,floating liquid,mind wave,alien ribcage,shadow tendrils,mutated flesh,phase shift,mirror void,alien egg,nebula
halftone,speedlines,crosshatch,woodblock,stipple,watercolor,origami,paper fiber,crumpled paper,blueprint
pastel,charcoal,bayer|pixel art,impact frame,comic,newsprint,linocut,foil,tape,pop up book|tab hinge"""

def registry():
    motifs = [''.join(row.split()) for row in MOTIFS.strip().splitlines()]
    names = [line.split(',') for line in ALIASES.strip().splitlines()]
    assert len(motifs) == 15 and all(len(row) == 20 for row in motifs)
    assert len(names) == 30 and all(len(row) == 10 for row in names)
    data = (ROOT / 'materials.md').read_text(encoding='utf-8')
    items = []
    for idx, label, parts in re.findall(r'^(\d+)\. \*\*(.+?)\*\*: (.+?) — ', data, re.M):
        i = int(idx) - 1
        assert i == len(items), (idx, label)
        symbols = ''.join(parts.split(chr(96))[1::2]).replace(' ', '')
        if i == 114:
            symbols += ' '
        assert 0 < len(symbols) <= 31 and symbols.isascii()
        style = int(motifs[i//20][i%20], 16)
        sx, sy = TILE[style]
        if i+1 in (6, 9, 127, 183, 203, 206, 244):
            sx, sy = 6, 4
        if i+1 in (44, 62, 125, 138, 145, 180, 281, 285, 296):
            sx, sy = 15, 14
        items.append(dict(name=label, glyphs=symbols, aliases=names[i//10][i%10].split('|'),
                          pattern=style, x=sx, y=sy))
    assert len(items) == 300
    return items

def profiles(entries):
    source = ROOT / 'ascii_textures_300.md'
    rows = [line.strip().strip('|').split('|') for line in source.read_text(encoding='utf-8').splitlines()
            if re.match(r'^\|\s*\d+\s*\|', line)]
    if len(rows) != len(entries):
        raise ValueError(f'Expected {len(entries)} material profiles, found {len(rows)} in {source.name}')
    for number, (entry, row) in enumerate(zip(entries, rows), 1):
        identity, name, pitch, placement, scale, ax, ay, density, jitter = (value.strip() for value in row)
        if int(identity) != number or name != entry['name']:
            raise ValueError(f'{source.name} row {number} must match materials.md: {entry["name"]}')
        scale, ax, ay, density, jitter = map(float, (scale, ax, ay, density, jitter))
        lo, hi = PITCH_CLASSES.get(pitch, (1, 0))
        if not (lo <= scale <= hi and .84 <= ax <= 1.19 and .84 <= ay <= 1.19
                and .96 <= ax * ay <= 1.04 and 0 <= density <= 1 and 0 <= jitter <= .45):
            raise ValueError(f'Material {number} profile is out of range')
        if not all(PITCH_RANGE[0] <= round(scale * axis, 6) <= PITCH_RANGE[1] for axis in (ax, ay)):
            raise ValueError(f'Material {number} exceeds the apparent pitch range after aspect')
        if placement not in ('Aligned', 'Dense', 'Variable'):
            raise ValueError(f'Material {number} has an unknown placement rule')
        if density < .92 and (placement != 'Variable' or entry['family'] == 4):
            raise ValueError(f'Material {number} needs density of at least .92')
        if placement == 'Aligned' and jitter != 0:
            raise ValueError(f'Material {number} must have zero jitter to hold its alignment')
        entry.update(glyphScale=scale, glyphAspect=[ax, ay], density=density, cellJitter=jitter)


def symbols(font_path):
    # Keep the original realm alphabets, their alpha marks and the one-based
    # catalog assignments together. Untagged architecture inherits stone.
    families = json.loads((ROOT / 'families.json').read_text(encoding='utf-8'))
    entries = registry()
    assigned = set()
    assert len(families) == 6
    for entry in entries:
        entry['family'] = 0
    for index, family in enumerate(families):
        assert index == family['id']
        assert len(family['ramp']) == 12 and len(family['edges']) == 4
        assert all(32 <= ord(c) <= 126 for c in family['ramp'] + family['edges'])
        for section in family.pop('entries'):
            first, last = section if isinstance(section, list) else (section, section)
            assert 1 <= first <= last <= len(entries)
            for number in range(first, last + 1):
                assert number not in assigned, number
                assigned.add(number)
                entries[number-1]['family'] = index
    profiles(entries)
    return dict(materials=entries, families=families, atlas=atlas(font_path))


def pinned_font():
    path = Path(os.getenv('HG_FONT', 'C:/lbf-work/lb016/tools/materials/fonts/JetBrainsMono-Bold.ttf'))
    if not path.is_file():
        raise SystemExit('Set HG_FONT to the pinned JetBrainsMono-Bold.ttf (SHA-256 ' + FONT_SHA256 + ').')
    if hashlib.sha256(path.read_bytes()).hexdigest() != FONT_SHA256:
        raise SystemExit(f'Font hash mismatch: {path}')
    return path


def atlas(path):
    font = ImageFont.truetype(str(path), 12)
    # First scanline is the bottom. Both engines decode one bit per pixel.
    bitmap = bytearray(256*12)
    for code in range(33, 127):
        tile = Image.new('L', (8, 12))
        left, top, right, bottom = font.getbbox(chr(code), anchor='ms')
        baseline = min(max(9, -top), 12-bottom)
        ImageDraw.Draw(tile).text((4, baseline), chr(code), font=font, anchor='ms', fill=255)
        for y in range(12):
            bits = sum((tile.getpixel((x, 11-y)) >= 94) << x for x in range(8))
            bitmap[(code//16*12+y)*16 + code%16] = bits
        assert any(bitmap[(code//16*12+y)*16+code%16] for y in range(12)), chr(code)
    return base64.b64encode(bitmap).decode('ascii')

if __name__ == '__main__':
    from build_msdf_atlas import build_msdf_atlas

    parser = argparse.ArgumentParser()
    parser.add_argument('--unity', type=Path, help='Export another copy to the specified VisualSuite package')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    font_path = pinned_font()
    catalog = json.dumps(symbols(font_path), separators=(',', ':')) + '\n'
    msdf = json.dumps(build_msdf_atlas(font_path), separators=(',', ':')) + '\n'
    targets = [(ROOT / 'semantic-catalog.json', catalog), (ROOT / 'msdf-atlas.json', msdf)]
    if args.unity:
        targets.append((args.unity / 'Runtime/Resources/HauntSemanticCatalog.json', catalog))
    for target, output in targets:
        if args.check:
            if not target.is_file() or target.read_bytes() != output.encode('utf-8'):
                raise SystemExit(f'Out of date: {target}')
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(output, encoding='utf-8', newline='\n')
        print(target, hashlib.sha256(output.encode()).hexdigest())
