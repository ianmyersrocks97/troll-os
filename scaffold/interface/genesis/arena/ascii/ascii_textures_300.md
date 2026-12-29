# Multiscale ASCII texture profiles

Edit this table to tune the 300 structural textures. The material numbers and names must
match [materials.md](materials.md), which owns the glyph strings and orientation rules.
Run `python -B client/tools/build-materials.py` to regenerate the catalogs. Add `--check`
to verify the checked-in bytes. The pinned local runtime supplies Pillow, NumPy, and fontTools.

Scale is the base cell pitch in world units. Fine profiles run from 0.12 to 0.14, medium
profiles from 0.16 to 0.21, and broad profiles from 0.22 to 0.264. Aspect X and Y multiply
the pitch along each surface axis. Both resulting pitches stay between 0.12 and 0.264, so
even the widest axis is at most 2.2 times the narrowest. Cell area stays close to scale squared.

Density is the fraction of world-anchored cells filled with ink. Aligned surfaces and dense
surfaces use 0.92 to 1.00 density, including all solid architecture and character materials.
Aligned surfaces use zero jitter so joins and seams stay regular. Variable surfaces such as
fog and water can leave more open cells. Jitter offsets ink reproducibly within each cell.

The generator keeps the bitmap in `semantic-catalog.json` and writes the vector bake to
`msdf-atlas.json`. The bake uses the pinned SIL Open Font License JetBrains Mono Bold
file selected by `HG_FONT`. Its linear RGB rows run from bottom to top, with tiles indexed
by ASCII code. Sample the tile-relative `bounds` rectangle. The median channel is 0.5
on the contour, with positive signed distance inside and `range` measured in atlas texels.

| ID | Material | Pitch | Placement | Scale | Aspect X | Aspect Y | Density | Jitter |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 001 | Curved Clay Roof Shingles | Broad | Aligned | 0.228 | 1.05 | 0.95 | 0.994 | 0.000 |
| 002 | Slate Roof Tiles | Broad | Aligned | 0.230 | 1.06 | 0.94 | 0.993 | 0.000 |
| 003 | Wooden Shake Shingles | Broad | Aligned | 0.226 | 0.92 | 1.09 | 0.992 | 0.000 |
| 004 | Thatched Straw Roof | Broad | Aligned | 0.220 | 0.93 | 1.08 | 0.990 | 0.000 |
| 005 | Corrugated Metal Roof | Broad | Aligned | 0.234 | 0.89 | 1.12 | 0.993 | 0.000 |
| 006 | Running-Bond Red Brick | Medium | Aligned | 0.181 | 1.11 | 0.90 | 0.996 | 0.000 |
| 007 | Cobblestone Path | Medium | Aligned | 0.183 | 1.02 | 0.98 | 0.995 | 0.000 |
| 008 | Flagstone Paving | Medium | Aligned | 0.203 | 1.05 | 0.96 | 0.991 | 0.000 |
| 009 | Ashlar Cut Stone Wall | Medium | Aligned | 0.209 | 1.10 | 0.91 | 0.994 | 0.000 |
| 010 | Rough Fieldstone Wall | Medium | Aligned | 0.203 | 1.03 | 0.97 | 0.994 | 0.000 |
| 011 | Half-Timbered Tudor Plaster | Medium | Aligned | 0.210 | 1.03 | 0.97 | 0.948 | 0.000 |
| 012 | Timber Log Cabin Wall | Broad | Aligned | 0.255 | 1.03 | 0.97 | 0.969 | 0.000 |
| 013 | Wooden Plank Flooring | Broad | Aligned | 0.235 | 1.12 | 0.89 | 0.971 | 0.000 |
| 014 | Herringbone Parquet | Medium | Aligned | 0.179 | 0.96 | 1.05 | 0.997 | 0.000 |
| 015 | Wrought Iron Fence | Medium | Aligned | 0.183 | 0.88 | 1.14 | 0.995 | 0.000 |
| 016 | Chain-Link Fence | Medium | Aligned | 0.174 | 0.98 | 1.02 | 0.998 | 0.000 |
| 017 | Glowing Mullioned Window | Medium | Aligned | 0.200 | 0.95 | 1.05 | 0.993 | 0.000 |
| 018 | Stone Archway | Broad | Aligned | 0.239 | 0.96 | 1.04 | 0.989 | 0.000 |
| 019 | Cracked Concrete | Medium | Aligned | 0.204 | 1.01 | 0.99 | 0.957 | 0.000 |
| 020 | Gothic Ribbed Vault | Broad | Aligned | 0.251 | 0.95 | 1.05 | 0.986 | 0.000 |
| 021 | Dragon Belly Plates | Medium | Dense | 0.194 | 1.13 | 0.89 | 0.994 | 0.019 |
| 022 | Dragon Dorsal Scales | Medium | Dense | 0.188 | 0.97 | 1.03 | 0.998 | 0.033 |
| 023 | Dragon Wing Membrane | Medium | Dense | 0.208 | 1.08 | 0.92 | 0.972 | 0.078 |
| 024 | Snake / Reptile Scales | Fine | Dense | 0.126 | 0.97 | 1.03 | 0.999 | 0.033 |
| 025 | Fish Scales | Fine | Dense | 0.131 | 0.98 | 1.02 | 0.998 | 0.046 |
| 026 | Shaggy Monster Fur | Fine | Dense | 0.130 | 0.93 | 1.08 | 0.998 | 0.189 |
| 027 | Short Sleek Animal Coat | Fine | Dense | 0.122 | 0.99 | 1.02 | 0.994 | 0.156 |
| 028 | Bird Feathers (Wing) | Medium | Dense | 0.173 | 0.87 | 1.14 | 0.990 | 0.065 |
| 029 | Downy Plumage | Fine | Dense | 0.124 | 1.00 | 1.00 | 0.982 | 0.234 |
| 030 | Insect Chitin / Carapace | Medium | Dense | 0.183 | 1.04 | 0.96 | 0.989 | 0.039 |
| 031 | Spider / Arachnid Bristles | Fine | Dense | 0.123 | 0.98 | 1.03 | 0.992 | 0.202 |
| 032 | Bone / Ribcage | Medium | Dense | 0.193 | 0.91 | 1.10 | 0.987 | 0.019 |
| 033 | Skull / Cranium | Medium | Dense | 0.190 | 1.01 | 0.99 | 0.976 | 0.033 |
| 034 | Exposed Muscle Fibers | Fine | Dense | 0.136 | 0.89 | 1.13 | 0.996 | 0.052 |
| 035 | Slimy Amphibian Skin | Fine | Dense | 0.127 | 1.04 | 0.96 | 0.974 | 0.176 |
| 036 | Turtle / Tortoise Shell | Medium | Dense | 0.191 | 1.02 | 0.98 | 0.995 | 0.026 |
| 037 | Porcupine Quills | Fine | Dense | 0.127 | 0.95 | 1.06 | 0.993 | 0.150 |
| 038 | Tentacle Suckers | Medium | Dense | 0.173 | 0.99 | 1.01 | 0.994 | 0.046 |
| 039 | Bat Wing Leather | Medium | Dense | 0.201 | 1.05 | 0.95 | 0.982 | 0.052 |
| 040 | Eyeball / Iris | Fine | Dense | 0.126 | 1.00 | 1.00 | 0.998 | 0.000 |
| 041 | Jagged Cliff Face | Broad | Variable | 0.263 | 1.00 | 1.00 | 0.760 | 0.085 |
| 042 | Basalt Columns | Broad | Variable | 0.241 | 0.91 | 1.09 | 0.940 | 0.026 |
| 043 | Layered Sedimentary Rock | Broad | Variable | 0.245 | 1.07 | 0.93 | 0.860 | 0.033 |
| 044 | Loose Gravel / Scree | Fine | Variable | 0.126 | 1.02 | 0.98 | 0.870 | 0.254 |
| 045 | Sand Dunes | Fine | Variable | 0.129 | 1.08 | 0.94 | 0.670 | 0.124 |
| 046 | Cracked Desert Clay | Medium | Variable | 0.182 | 1.03 | 0.98 | 0.810 | 0.091 |
| 047 | Volcanic Obsidian | Medium | Variable | 0.196 | 0.96 | 1.05 | 0.710 | 0.052 |
| 048 | Glowing Magma Crust | Medium | Variable | 0.204 | 1.02 | 0.98 | 0.860 | 0.117 |
| 049 | Quartz / Crystal Cluster | Medium | Variable | 0.184 | 0.89 | 1.12 | 0.750 | 0.098 |
| 050 | Mossy Boulders | Medium | Variable | 0.197 | 1.03 | 0.97 | 0.790 | 0.156 |
| 051 | Wet Mud / Mire | Medium | Variable | 0.176 | 1.10 | 0.91 | 0.550 | 0.137 |
| 052 | Deep Snowdrift | Medium | Variable | 0.210 | 1.08 | 0.93 | 0.320 | 0.195 |
| 053 | Packed Ice / Glacier | Broad | Variable | 0.246 | 0.96 | 1.04 | 0.620 | 0.052 |
| 054 | Stalactites / Stalagmites | Broad | Variable | 0.237 | 0.90 | 1.11 | 0.790 | 0.085 |
| 055 | Pebble Riverbed | Fine | Variable | 0.129 | 1.04 | 0.97 | 0.920 | 0.280 |
| 056 | Coal / Ore Vein | Medium | Variable | 0.177 | 1.04 | 0.96 | 0.580 | 0.143 |
| 057 | Sandstone Arch | Broad | Variable | 0.241 | 0.96 | 1.04 | 0.680 | 0.046 |
| 058 | Permafrost / Tundra | Medium | Variable | 0.191 | 1.06 | 0.94 | 0.420 | 0.202 |
| 059 | Sulfur Vent Crust | Medium | Variable | 0.178 | 1.01 | 0.99 | 0.760 | 0.182 |
| 060 | Tilled Farmland Soil | Medium | Variable | 0.171 | 1.11 | 0.90 | 0.840 | 0.058 |
| 061 | Tall Meadow Grass | Fine | Variable | 0.137 | 0.88 | 1.14 | 0.940 | 0.215 |
| 062 | Short Lawn Turf | Fine | Variable | 0.120 | 1.00 | 1.00 | 0.970 | 0.247 |
| 063 | Broadleaf Forest Canopy | Fine | Variable | 0.139 | 1.02 | 0.98 | 0.880 | 0.267 |
| 064 | Pine / Conifer Needles | Fine | Variable | 0.126 | 0.96 | 1.05 | 0.940 | 0.176 |
| 065 | Rough Oak Tree Bark | Broad | Variable | 0.238 | 0.90 | 1.10 | 0.790 | 0.046 |
| 066 | Birch Tree Bark | Broad | Variable | 0.243 | 0.92 | 1.08 | 0.660 | 0.072 |
| 067 | Weeping Willow Fronds | Fine | Variable | 0.137 | 0.88 | 1.14 | 0.860 | 0.156 |
| 068 | Climbing Ivy / Vines | Fine | Variable | 0.134 | 0.90 | 1.12 | 0.910 | 0.182 |
| 069 | Fern Fronds | Fine | Variable | 0.130 | 0.93 | 1.07 | 0.890 | 0.130 |
| 070 | Thorny Bramble / Briars | Fine | Variable | 0.136 | 0.91 | 1.10 | 0.900 | 0.208 |
| 071 | Wheat / Grain Field | Fine | Variable | 0.140 | 0.86 | 1.16 | 0.950 | 0.137 |
| 072 | Wildflower Patch | Fine | Variable | 0.133 | 0.99 | 1.01 | 0.690 | 0.273 |
| 073 | Mushroom Cap | Medium | Variable | 0.177 | 1.04 | 0.96 | 0.780 | 0.169 |
| 074 | Lily Pads | Medium | Variable | 0.183 | 1.05 | 0.96 | 0.610 | 0.208 |
| 075 | Cactus Ribs | Medium | Variable | 0.189 | 0.85 | 1.17 | 0.850 | 0.033 |
| 076 | Fallen Autumn Leaves | Fine | Variable | 0.126 | 1.05 | 0.96 | 0.900 | 0.293 |
| 077 | Bamboo Stalks | Medium | Variable | 0.210 | 0.84 | 1.19 | 0.800 | 0.026 |
| 078 | Kelp / Seaweed | Fine | Variable | 0.134 | 0.90 | 1.12 | 0.880 | 0.189 |
| 079 | Coral Reef | Medium | Variable | 0.169 | 0.98 | 1.03 | 0.900 | 0.240 |
| 080 | Dead / Gnarled Branches | Medium | Variable | 0.197 | 0.89 | 1.13 | 0.690 | 0.085 |
| 081 | Calm Lake Ripples | Broad | Variable | 0.241 | 1.09 | 0.91 | 0.440 | 0.026 |
| 082 | Choppy Ocean Waves | Medium | Variable | 0.199 | 1.08 | 0.93 | 0.780 | 0.085 |
| 083 | Cascading Waterfall | Medium | Variable | 0.194 | 0.85 | 1.17 | 0.910 | 0.065 |
| 084 | River Rapids / Whitewater | Medium | Variable | 0.177 | 1.07 | 0.93 | 0.860 | 0.156 |
| 085 | Falling Rain | Fine | Variable | 0.129 | 0.94 | 1.08 | 0.550 | 0.156 |
| 086 | Heavy Blizzard Snow | Fine | Variable | 0.130 | 0.99 | 1.01 | 0.660 | 0.254 |
| 087 | Rolling Ground Fog | Broad | Variable | 0.258 | 1.02 | 0.98 | 0.330 | 0.227 |
| 088 | Chimney Smoke Plume | Broad | Variable | 0.249 | 0.94 | 1.06 | 0.580 | 0.189 |
| 089 | Cumulus Cloud Puff | Broad | Variable | 0.264 | 1.00 | 1.00 | 0.450 | 0.247 |
| 090 | Storm Lightning Bolt | Medium | Variable | 0.182 | 0.87 | 1.15 | 0.650 | 0.072 |
| 091 | Boiling Cauldron Liquid | Medium | Variable | 0.171 | 1.01 | 0.99 | 0.810 | 0.189 |
| 092 | Water Puddle Reflection | Medium | Variable | 0.181 | 1.12 | 0.89 | 0.480 | 0.052 |
| 093 | Oil Slick | Medium | Variable | 0.184 | 1.09 | 0.92 | 0.580 | 0.117 |
| 094 | Blood Splatter | Medium | Variable | 0.168 | 1.04 | 0.96 | 0.790 | 0.280 |
| 095 | Dripping Slime / Ooze | Medium | Variable | 0.178 | 0.88 | 1.13 | 0.720 | 0.143 |
| 096 | Whirlpool / Vortex | Medium | Variable | 0.202 | 1.02 | 0.98 | 0.810 | 0.058 |
| 097 | Steam / Geyser Vent | Medium | Variable | 0.207 | 0.90 | 1.11 | 0.480 | 0.202 |
| 098 | Frost / Window Rime | Fine | Variable | 0.129 | 0.98 | 1.02 | 0.750 | 0.182 |
| 099 | Dewdrops on Web | Fine | Variable | 0.123 | 1.02 | 0.98 | 0.490 | 0.240 |
| 100 | Splash Crown | Medium | Variable | 0.173 | 1.06 | 0.95 | 0.730 | 0.117 |
| 101 | Roaring Campfire | Medium | Variable | 0.172 | 0.87 | 1.15 | 0.910 | 0.189 |
| 102 | Dragon Fire Breath | Medium | Variable | 0.179 | 0.88 | 1.13 | 0.870 | 0.150 |
| 103 | Floating Embers / Sparks | Fine | Variable | 0.123 | 0.98 | 1.03 | 0.530 | 0.293 |
| 104 | Arcane Runic Circle | Medium | Variable | 0.179 | 1.00 | 1.00 | 0.960 | 0.000 |
| 105 | Plasma / Energy Beam | Medium | Variable | 0.194 | 1.13 | 0.88 | 0.820 | 0.033 |
| 106 | Forcefield / Hex Shield | Medium | Variable | 0.191 | 0.99 | 1.01 | 0.870 | 0.000 |
| 107 | Portal Vortex | Broad | Variable | 0.232 | 1.03 | 0.97 | 0.880 | 0.078 |
| 108 | Necrotic / Shadow Aura | Medium | Variable | 0.201 | 0.94 | 1.06 | 0.640 | 0.182 |
| 109 | Holy / Radiant Halo | Medium | Variable | 0.210 | 1.08 | 0.93 | 0.610 | 0.039 |
| 110 | Electric Arc / Tesla | Medium | Variable | 0.168 | 0.96 | 1.05 | 0.750 | 0.176 |
| 111 | Gravity Well Distortion | Broad | Variable | 0.249 | 1.02 | 0.98 | 0.550 | 0.078 |
| 112 | Frost Nova / Ice Ring | Medium | Variable | 0.179 | 1.04 | 0.97 | 0.850 | 0.104 |
| 113 | Poison Gas Cloud | Medium | Variable | 0.210 | 1.05 | 0.95 | 0.520 | 0.254 |
| 114 | Healing / Regen Motes | Fine | Variable | 0.127 | 0.98 | 1.02 | 0.430 | 0.234 |
| 115 | Teleportation Afterimage | Medium | Variable | 0.199 | 0.95 | 1.06 | 0.440 | 0.098 |
| 116 | Shockwave Ring | Medium | Variable | 0.208 | 1.07 | 0.93 | 0.760 | 0.026 |
| 117 | Cosmic / Starfield Void | Broad | Variable | 0.264 | 1.00 | 1.00 | 0.240 | 0.286 |
| 118 | Solar Flare | Broad | Variable | 0.244 | 1.05 | 0.96 | 0.700 | 0.130 |
| 119 | Ghostly Ectoplasm | Medium | Variable | 0.196 | 0.89 | 1.12 | 0.580 | 0.189 |
| 120 | Laser Sight / Beam | Medium | Variable | 0.176 | 1.16 | 0.86 | 0.870 | 0.000 |
| 121 | Chainmail Armor | Medium | Aligned | 0.178 | 0.99 | 1.01 | 0.999 | 0.000 |
| 122 | Scale Mail Armor | Medium | Aligned | 0.185 | 1.03 | 0.97 | 0.997 | 0.000 |
| 123 | Polished Plate Armor | Medium | Aligned | 0.201 | 1.05 | 0.95 | 0.986 | 0.000 |
| 124 | Rusted Iron | Fine | Variable | 0.134 | 1.02 | 0.98 | 0.760 | 0.227 |
| 125 | Brushed Steel | Fine | Variable | 0.140 | 1.15 | 0.87 | 0.640 | 0.013 |
| 126 | Damascus / Folded Steel | Medium | Variable | 0.180 | 1.09 | 0.91 | 0.790 | 0.052 |
| 127 | Riveted Hull Plating | Broad | Aligned | 0.248 | 1.06 | 0.94 | 0.997 | 0.000 |
| 128 | Diamond-Plate Steel | Medium | Aligned | 0.183 | 1.06 | 0.94 | 0.996 | 0.000 |
| 129 | Gold Filigree | Medium | Aligned | 0.176 | 1.00 | 1.00 | 0.983 | 0.000 |
| 130 | Copper Patina | Fine | Variable | 0.139 | 1.03 | 0.97 | 0.700 | 0.215 |
| 131 | Heavy Iron Chains | Medium | Aligned | 0.185 | 0.93 | 1.07 | 0.996 | 0.000 |
| 132 | Barbed Wire | Fine | Aligned | 0.137 | 1.11 | 0.90 | 0.991 | 0.000 |
| 133 | Sword Blade Edge | Medium | Aligned | 0.188 | 0.87 | 1.15 | 0.974 | 0.000 |
| 134 | Gear / Clockwork Teeth | Medium | Aligned | 0.174 | 0.98 | 1.02 | 0.998 | 0.000 |
| 135 | Grated Metal Floor | Medium | Aligned | 0.182 | 1.08 | 0.92 | 0.994 | 0.000 |
| 136 | Hammered Bronze | Medium | Variable | 0.172 | 1.02 | 0.99 | 0.790 | 0.111 |
| 137 | Chrome / Mirror Finish | Broad | Aligned | 0.241 | 1.04 | 0.96 | 0.947 | 0.000 |
| 138 | Wire Mesh Screen | Fine | Aligned | 0.126 | 1.00 | 1.00 | 0.999 | 0.000 |
| 139 | Molten Forged Metal | Medium | Variable | 0.191 | 1.08 | 0.92 | 0.810 | 0.091 |
| 140 | Anodized / Carbon Fiber | Fine | Variable | 0.136 | 1.02 | 0.98 | 0.980 | 0.000 |
| 141 | Burlap / Sackcloth | Medium | Dense | 0.184 | 1.00 | 1.00 | 0.998 | 0.019 |
| 142 | Knitted Wool Sweater | Medium | Dense | 0.184 | 0.95 | 1.05 | 0.997 | 0.026 |
| 143 | Quilted Gambeson | Medium | Dense | 0.190 | 1.00 | 1.00 | 0.993 | 0.019 |
| 144 | Silk / Satin Drapes | Medium | Dense | 0.187 | 0.89 | 1.12 | 0.976 | 0.058 |
| 145 | Velvet / Plush | Fine | Dense | 0.140 | 0.97 | 1.03 | 0.981 | 0.124 |
| 146 | Tartan / Plaid | Medium | Aligned | 0.191 | 1.01 | 0.99 | 0.998 | 0.000 |
| 147 | Woven Straw / Wicker | Medium | Aligned | 0.176 | 1.04 | 0.96 | 0.994 | 0.000 |
| 148 | Lace / Fishnet | Fine | Dense | 0.139 | 0.97 | 1.03 | 0.983 | 0.058 |
| 149 | Stitched Leather | Medium | Dense | 0.182 | 1.08 | 0.93 | 0.982 | 0.026 |
| 150 | Tattered / Ragged Cloth | Medium | Dense | 0.188 | 0.92 | 1.09 | 0.975 | 0.130 |
| 151 | Canvas Tent / Sail | Medium | Aligned | 0.191 | 0.99 | 1.01 | 0.989 | 0.000 |
| 152 | Rope / Hemp Twine | Fine | Dense | 0.137 | 0.92 | 1.09 | 0.996 | 0.026 |
| 153 | Carpet / Rug Pile | Fine | Dense | 0.140 | 1.01 | 0.99 | 0.995 | 0.111 |
| 154 | Tapestry / Embroidery | Medium | Aligned | 0.191 | 1.01 | 0.99 | 0.991 | 0.000 |
| 155 | Denim Twill | Medium | Dense | 0.175 | 1.03 | 0.97 | 0.994 | 0.026 |
| 156 | Fur-Trimmed Cloak Collar | Fine | Dense | 0.129 | 0.94 | 1.07 | 0.997 | 0.195 |
| 157 | Bandage / Mummy Wraps | Medium | Aligned | 0.180 | 1.10 | 0.91 | 0.990 | 0.000 |
| 158 | Spiderweb Silk | Fine | Dense | 0.134 | 0.99 | 1.01 | 0.964 | 0.085 |
| 159 | Netting / Fishing Net | Medium | Dense | 0.176 | 0.96 | 1.05 | 0.991 | 0.039 |
| 160 | Parchment / Scroll | Medium | Dense | 0.200 | 1.06 | 0.94 | 0.954 | 0.065 |
| 161 | PCB Circuit Board | Medium | Aligned | 0.175 | 1.03 | 0.97 | 0.993 | 0.000 |
| 162 | Server Rack LEDs | Medium | Aligned | 0.182 | 0.89 | 1.12 | 0.982 | 0.000 |
| 163 | CRT Scanlines | Fine | Aligned | 0.134 | 1.12 | 0.90 | 0.993 | 0.000 |
| 164 | Hologram Wireframe | Medium | Variable | 0.183 | 0.99 | 1.01 | 0.740 | 0.000 |
| 165 | Glitch / Data Corruption | Fine | Variable | 0.139 | 1.07 | 0.94 | 0.690 | 0.182 |
| 166 | Fiber Optic Cables | Fine | Aligned | 0.140 | 0.87 | 1.14 | 0.989 | 0.000 |
| 167 | Solar Panel Array | Broad | Aligned | 0.239 | 1.08 | 0.92 | 0.998 | 0.000 |
| 168 | Ventilation Louvers | Medium | Aligned | 0.188 | 1.13 | 0.89 | 0.990 | 0.000 |
| 169 | Hazard Stripes | Medium | Aligned | 0.210 | 1.05 | 0.95 | 0.996 | 0.000 |
| 170 | Hexagonal Nano-Armor | Medium | Aligned | 0.186 | 1.00 | 1.00 | 0.997 | 0.000 |
| 171 | Radar / Sonar Sweep | Medium | Variable | 0.200 | 1.01 | 0.99 | 0.650 | 0.019 |
| 172 | Audio Waveform | Medium | Variable | 0.177 | 1.08 | 0.93 | 0.820 | 0.000 |
| 173 | Matrix Data Rain | Fine | Variable | 0.137 | 0.88 | 1.14 | 0.840 | 0.065 |
| 174 | Laser Grid Security | Medium | Aligned | 0.184 | 1.00 | 1.00 | 0.990 | 0.000 |
| 175 | Cryo-Pod Frosted Glass | Medium | Aligned | 0.191 | 0.97 | 1.03 | 0.967 | 0.000 |
| 176 | Spaceship Bulkhead | Broad | Aligned | 0.254 | 1.03 | 0.96 | 0.990 | 0.000 |
| 177 | Exhaust Thruster Glow | Medium | Variable | 0.186 | 0.89 | 1.12 | 0.660 | 0.072 |
| 178 | Keypad / Control Panel | Medium | Aligned | 0.172 | 1.04 | 0.96 | 0.994 | 0.000 |
| 179 | Tape Reel / Analog Dial | Medium | Aligned | 0.177 | 1.03 | 0.98 | 0.991 | 0.000 |
| 180 | Static TV Snow | Fine | Variable | 0.121 | 1.01 | 1.00 | 0.890 | 0.286 |
| 181 | Bookshelf Spines | Medium | Aligned | 0.184 | 0.87 | 1.15 | 0.991 | 0.000 |
| 182 | Wooden Barrel Staves | Broad | Aligned | 0.243 | 0.92 | 1.08 | 0.983 | 0.000 |
| 183 | Shipping Crate | Broad | Aligned | 0.249 | 1.06 | 0.94 | 0.986 | 0.000 |
| 184 | Coin Pile / Treasure | Medium | Variable | 0.167 | 1.04 | 0.96 | 0.940 | 0.176 |
| 185 | Honeycomb | Medium | Variable | 0.177 | 1.00 | 1.00 | 0.980 | 0.019 |
| 186 | Bread Crust | Fine | Variable | 0.129 | 1.02 | 0.98 | 0.770 | 0.240 |
| 187 | Swiss Cheese | Medium | Variable | 0.172 | 1.04 | 0.96 | 0.740 | 0.143 |
| 188 | Waffle Grid | Medium | Aligned | 0.183 | 1.00 | 1.00 | 0.998 | 0.000 |
| 189 | Glass Bottle | Medium | Variable | 0.192 | 0.91 | 1.10 | 0.550 | 0.000 |
| 190 | Wax Candle Drip | Medium | Variable | 0.179 | 0.87 | 1.14 | 0.720 | 0.104 |
| 191 | Woven Hay Bale | Medium | Variable | 0.171 | 0.92 | 1.09 | 0.950 | 0.117 |
| 192 | Stacked Firewood | Broad | Variable | 0.239 | 1.10 | 0.91 | 0.800 | 0.085 |
| 193 | Ceramic Vase Glaze | Medium | Variable | 0.184 | 0.93 | 1.07 | 0.680 | 0.033 |
| 194 | Stained Glass | Broad | Aligned | 0.232 | 1.01 | 0.99 | 0.994 | 0.000 |
| 195 | Chalkboard Writing | Medium | Aligned | 0.186 | 1.05 | 0.95 | 0.966 | 0.000 |
| 196 | Torn Paper Edge | Medium | Dense | 0.183 | 1.08 | 0.93 | 0.966 | 0.130 |
| 197 | Cardboard Corrugation | Medium | Aligned | 0.179 | 0.90 | 1.11 | 0.990 | 0.000 |
| 198 | Rubber Tire Tread | Medium | Variable | 0.183 | 1.00 | 1.00 | 0.910 | 0.000 |
| 199 | Sponge / Pumice | Fine | Variable | 0.130 | 1.01 | 0.99 | 0.900 | 0.286 |
| 200 | Bubble Wrap | Medium | Variable | 0.167 | 1.03 | 0.98 | 0.950 | 0.026 |
| 201 | Portcullis Iron Grate | Broad | Aligned | 0.237 | 0.90 | 1.11 | 0.995 | 0.000 |
| 202 | Floor Spike Trap | Medium | Aligned | 0.189 | 0.88 | 1.14 | 0.993 | 0.000 |
| 203 | Pressure Plate Tile | Medium | Aligned | 0.210 | 1.04 | 0.96 | 0.986 | 0.000 |
| 204 | Crumbling Marble Pillar | Broad | Aligned | 0.240 | 0.91 | 1.10 | 0.978 | 0.000 |
| 205 | Catacomb Bone Wall | Medium | Aligned | 0.194 | 1.05 | 0.96 | 0.991 | 0.000 |
| 206 | Moss-Choked Dungeon Brick | Medium | Aligned | 0.188 | 1.10 | 0.91 | 0.993 | 0.000 |
| 207 | Swinging Pendulum Blade | Medium | Aligned | 0.198 | 0.89 | 1.12 | 0.981 | 0.000 |
| 208 | Arrow Slit Embrasure | Medium | Aligned | 0.187 | 0.86 | 1.16 | 0.977 | 0.000 |
| 209 | Sarcophagus Relief | Broad | Aligned | 0.241 | 1.04 | 0.96 | 0.985 | 0.000 |
| 210 | Torch Sconce Bracket | Medium | Aligned | 0.182 | 0.88 | 1.13 | 0.981 | 0.000 |
| 211 | Iron Maiden Interior | Medium | Aligned | 0.191 | 0.91 | 1.10 | 0.988 | 0.000 |
| 212 | Sewer Drain Grate | Medium | Aligned | 0.175 | 1.00 | 1.00 | 0.996 | 0.000 |
| 213 | Crumbling Rubble Pile | Medium | Variable | 0.168 | 1.02 | 0.98 | 0.910 | 0.221 |
| 214 | Ancient Hieroglyph Wall | Medium | Aligned | 0.205 | 0.98 | 1.02 | 0.990 | 0.000 |
| 215 | Dungeon Cell Bars | Medium | Aligned | 0.196 | 0.86 | 1.17 | 0.994 | 0.000 |
| 216 | Shattered Floor Pit | Broad | Aligned | 0.241 | 1.02 | 0.98 | 0.967 | 0.000 |
| 217 | Hanging Cage | Medium | Aligned | 0.192 | 0.89 | 1.13 | 0.994 | 0.000 |
| 218 | Altar Blood Channels | Medium | Aligned | 0.209 | 1.10 | 0.91 | 0.982 | 0.000 |
| 219 | Secret Door Seam | Broad | Aligned | 0.247 | 0.94 | 1.06 | 0.964 | 0.000 |
| 220 | Cobwebbed Corner | Fine | Dense | 0.137 | 0.96 | 1.05 | 0.966 | 0.163 |
| 221 | Swirling Mana Potion | Medium | Variable | 0.174 | 1.04 | 0.96 | 0.730 | 0.124 |
| 222 | Crystalline Soul Gem | Medium | Variable | 0.184 | 0.91 | 1.10 | 0.870 | 0.039 |
| 223 | Floating Spellbook Pages | Medium | Dense | 0.188 | 1.09 | 0.92 | 0.979 | 0.052 |
| 224 | Enchanted Glowing Runes | Medium | Aligned | 0.178 | 1.00 | 1.00 | 0.991 | 0.000 |
| 225 | Distillation Coil | Medium | Aligned | 0.182 | 0.92 | 1.09 | 0.994 | 0.000 |
| 226 | Mercury / Quicksilver Pool | Medium | Variable | 0.184 | 1.11 | 0.90 | 0.500 | 0.065 |
| 227 | Alchemical Powder Pile | Fine | Variable | 0.124 | 1.01 | 0.99 | 0.840 | 0.267 |
| 228 | Astrolabe / Armillary Rings | Medium | Aligned | 0.190 | 1.02 | 0.98 | 0.988 | 0.000 |
| 229 | Hourglass Sand Stream | Fine | Variable | 0.127 | 0.95 | 1.06 | 0.630 | 0.104 |
| 230 | Wax Seal Stamp | Medium | Aligned | 0.177 | 1.01 | 0.99 | 0.986 | 0.000 |
| 231 | Incense Smoke Ribbon | Medium | Variable | 0.178 | 0.88 | 1.13 | 0.510 | 0.182 |
| 232 | Crystal Ball Mist | Medium | Variable | 0.189 | 1.02 | 0.98 | 0.510 | 0.208 |
| 233 | Tarot / Arcane Card | Medium | Aligned | 0.180 | 0.95 | 1.05 | 0.986 | 0.000 |
| 234 | Dried Herb Bundle | Fine | Variable | 0.133 | 0.91 | 1.11 | 0.890 | 0.202 |
| 235 | Mortar & Pestle Stone | Medium | Variable | 0.192 | 1.03 | 0.97 | 0.790 | 0.046 |
| 236 | Cursed Black Flame | Medium | Variable | 0.192 | 0.86 | 1.16 | 0.790 | 0.163 |
| 237 | Aether Conduit Pipe | Medium | Aligned | 0.197 | 1.08 | 0.92 | 0.990 | 0.000 |
| 238 | Golem Core Matrix | Medium | Aligned | 0.187 | 1.00 | 1.00 | 0.990 | 0.000 |
| 239 | Scroll Case Cylinder | Medium | Aligned | 0.181 | 0.89 | 1.13 | 0.982 | 0.000 |
| 240 | Chalk Summoning Pentagram | Broad | Aligned | 0.235 | 1.02 | 0.98 | 0.986 | 0.000 |
| 241 | Wooden Ship Hull Planking | Broad | Aligned | 0.244 | 1.08 | 0.92 | 0.990 | 0.000 |
| 242 | Billowing Canvas Main Sail | Broad | Aligned | 0.231 | 0.98 | 1.02 | 0.985 | 0.000 |
| 243 | Ship Rigging & Ratlines | Medium | Aligned | 0.175 | 0.90 | 1.11 | 0.990 | 0.000 |
| 244 | Ironclad Battleship Plating | Broad | Aligned | 0.260 | 1.01 | 0.98 | 0.995 | 0.000 |
| 245 | Spoked Wagon Wheel | Broad | Aligned | 0.232 | 0.97 | 1.03 | 0.994 | 0.000 |
| 246 | Tank / Armored Treads | Medium | Aligned | 0.190 | 1.07 | 0.94 | 0.996 | 0.000 |
| 247 | Trebuchet Counterweight | Broad | Aligned | 0.243 | 1.02 | 0.98 | 0.986 | 0.000 |
| 248 | Battering Ram Head | Broad | Aligned | 0.238 | 1.05 | 0.95 | 0.989 | 0.000 |
| 249 | Steampunk Brass Boiler | Broad | Aligned | 0.244 | 1.08 | 0.92 | 0.990 | 0.000 |
| 250 | Train Rail Ties & Tracks | Broad | Aligned | 0.235 | 1.08 | 0.92 | 0.997 | 0.000 |
| 251 | Aircraft Riveted Fuselage | Broad | Aligned | 0.251 | 1.05 | 0.95 | 0.991 | 0.000 |
| 252 | Turbine / Jet Intake Fan | Medium | Aligned | 0.195 | 0.96 | 1.04 | 0.996 | 0.000 |
| 253 | Hot Air Balloon Envelope | Broad | Aligned | 0.246 | 0.93 | 1.07 | 0.990 | 0.000 |
| 254 | Hovercraft Rubber Skirt | Broad | Aligned | 0.235 | 1.08 | 0.92 | 0.983 | 0.000 |
| 255 | Mecha Hydraulic Piston | Medium | Aligned | 0.194 | 0.89 | 1.13 | 0.987 | 0.000 |
| 256 | Submarine Porthole | Broad | Aligned | 0.240 | 1.01 | 0.99 | 0.994 | 0.000 |
| 257 | Sailboat Wake / Foam | Fine | Variable | 0.140 | 1.10 | 0.91 | 0.670 | 0.169 |
| 258 | Catapult Torsion Rope | Medium | Aligned | 0.176 | 0.90 | 1.11 | 0.996 | 0.000 |
| 259 | Car Headlight Beam | Medium | Variable | 0.203 | 1.13 | 0.89 | 0.620 | 0.052 |
| 260 | Asphalt Road & Lane Lines | Medium | Aligned | 0.164 | 1.07 | 0.94 | 0.977 | 0.000 |
| 261 | Biomechanical Ribbing | Medium | Dense | 0.184 | 0.90 | 1.11 | 0.994 | 0.065 |
| 262 | Pulsing Alien Hive Wall | Medium | Dense | 0.197 | 1.01 | 0.99 | 0.994 | 0.150 |
| 263 | Eldritch Multi-Eye Mass | Medium | Dense | 0.177 | 1.00 | 1.00 | 0.995 | 0.202 |
| 264 | Void / Non-Euclidean Static | Fine | Variable | 0.131 | 0.97 | 1.03 | 0.660 | 0.267 |
| 265 | Bioluminescent Mycelium | Fine | Variable | 0.129 | 0.99 | 1.01 | 0.840 | 0.254 |
| 266 | Xenomorph / Chitin Exoskeleton | Medium | Dense | 0.183 | 0.97 | 1.03 | 0.995 | 0.085 |
| 267 | Floating Monolith Surface | Broad | Aligned | 0.258 | 0.98 | 1.02 | 0.972 | 0.000 |
| 268 | Flesh-Metal Tendril | Medium | Dense | 0.187 | 0.90 | 1.11 | 0.990 | 0.111 |
| 269 | Spore Sac Cluster | Fine | Variable | 0.139 | 0.98 | 1.02 | 0.780 | 0.221 |
| 270 | Acid-Etched Corrosion | Fine | Variable | 0.134 | 1.03 | 0.97 | 0.700 | 0.215 |
| 271 | Crystalline Alien Flora | Medium | Variable | 0.193 | 0.89 | 1.12 | 0.850 | 0.156 |
| 272 | Zero-G Floating Liquid | Medium | Variable | 0.191 | 1.04 | 0.96 | 0.620 | 0.117 |
| 273 | Telepathic Mind-Wave | Medium | Variable | 0.204 | 1.10 | 0.91 | 0.550 | 0.143 |
| 274 | Fossilized Alien Ribcage | Medium | Dense | 0.207 | 0.92 | 1.08 | 0.988 | 0.072 |
| 275 | Living Shadow Tendrils | Medium | Variable | 0.198 | 0.87 | 1.15 | 0.680 | 0.176 |
| 276 | Mutated Flesh Growth | Medium | Dense | 0.180 | 1.01 | 0.99 | 0.993 | 0.221 |
| 277 | Quantum Phase-Shift | Medium | Variable | 0.176 | 1.04 | 0.96 | 0.590 | 0.169 |
| 278 | Obsidian Mirror Void | Broad | Variable | 0.247 | 1.02 | 0.98 | 0.330 | 0.052 |
| 279 | Alien Egg / Pod | Medium | Dense | 0.206 | 0.96 | 1.04 | 0.982 | 0.078 |
| 280 | Star-Spawn Nebula Skin | Broad | Variable | 0.262 | 1.00 | 0.99 | 0.460 | 0.280 |
| 281 | Halftone Ben-Day Dots | Fine | Variable | 0.127 | 1.00 | 1.00 | 0.880 | 0.000 |
| 282 | Manga Speedlines | Medium | Variable | 0.174 | 0.86 | 1.16 | 0.840 | 0.026 |
| 283 | Crosshatch Pen Shading | Fine | Variable | 0.134 | 0.98 | 1.02 | 0.860 | 0.039 |
| 284 | Woodblock Print Grain | Medium | Variable | 0.182 | 0.87 | 1.16 | 0.780 | 0.078 |
| 285 | Stipple Ink Shading | Fine | Variable | 0.123 | 1.01 | 0.99 | 0.740 | 0.293 |
| 286 | Watercolor Pigment Bleed | Medium | Variable | 0.197 | 1.04 | 0.96 | 0.500 | 0.234 |
| 287 | Origami Fold Crease | Broad | Aligned | 0.238 | 1.00 | 1.00 | 0.978 | 0.000 |
| 288 | Ripped Paper Fiber Border | Fine | Dense | 0.133 | 1.08 | 0.93 | 0.980 | 0.189 |
| 289 | Crumpled Paper Facets | Broad | Dense | 0.227 | 1.02 | 0.98 | 0.982 | 0.137 |
| 290 | Blueprint Technical Grid | Medium | Aligned | 0.180 | 1.00 | 1.00 | 0.981 | 0.000 |
| 291 | Chalk Pastel Smudge | Fine | Variable | 0.140 | 1.04 | 0.96 | 0.590 | 0.169 |
| 292 | Charcoal Rubbing | Fine | Variable | 0.134 | 0.94 | 1.06 | 0.780 | 0.227 |
| 293 | Pixel-Art Bayer Dither | Fine | Aligned | 0.126 | 1.00 | 1.00 | 0.994 | 0.000 |
| 294 | Impact Frame Invert Burst | Broad | Variable | 0.233 | 1.04 | 0.96 | 0.860 | 0.033 |
| 295 | Comic Onomatopoeia Glow | Medium | Variable | 0.206 | 1.06 | 0.95 | 0.850 | 0.026 |
| 296 | Stained Newsprint | Fine | Dense | 0.124 | 1.03 | 0.97 | 0.989 | 0.176 |
| 297 | Linocut Gouge Marks | Medium | Variable | 0.178 | 0.91 | 1.10 | 0.790 | 0.072 |
| 298 | Embossed Foil Stamp | Medium | Aligned | 0.189 | 1.01 | 0.99 | 0.981 | 0.000 |
| 299 | Tape / Masking Strip | Medium | Aligned | 0.190 | 1.11 | 0.90 | 0.972 | 0.000 |
| 300 | Pop-Up Book Tab Hinge | Broad | Aligned | 0.234 | 0.93 | 1.08 | 0.990 | 0.000 |
