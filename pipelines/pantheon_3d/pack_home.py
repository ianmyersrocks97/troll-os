"""Pack the finished gods for the Home Room: body, moving face, the item each one carries, expression clips, breathing and walking.

  python pack_home.py [--check]      (numpy + Pillow; no Blender, no GPU, no network)

Reads output/pantheon_glb, writes spatial/<god>.glb, spatial/<god>-lean.glb and their pins in spatial/pack-lock.json.
Every bone rests unrotated, so all angles below are plain body axes in degrees: X- swings forward, Z+ lifts the left arm,
Z- lifts the right arm.
"""
import argparse
import hashlib
import io
import json
import math
import struct
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

import faces
from finish import HERE, OUT, read_glb, values

ROOM = HERE.parents[1] / "scaffold/interface/genesis/spatial"
SIZE = 2.02                                              # room units per metre: as tall as the carved figures they replace
QUALITY = (("full", "", "", 1024, 512), ("lean", "-lean", "_light", 512, 512))   # name, file ending, source ending, colour px, other pictures px
ITEM_PX = 512
STRIDE = 2.3 / SIZE                                      # metres per pair of steps: staging.mjs walks him 2.3 room units per loop
LIFT_FOOT = .12                                          # how high a planted walk swings its foot, in leg lengths
LIFT = .66                                               # below 1 opens the darkest colours: the room is dim and the engraving crushes blacks

STAND = {"L_UpperArm": (-3, 0, -24), "L_LowerArm": (-20, 0, 0), "R_UpperArm": (-8, 0, 20), "R_LowerArm": (-78, 32, 0),
         "L_UpperLeg": (-7, 6, 3), "L_LowerLeg": (9, 0, 0), "L_Foot": (-2, 6, 0), "R_UpperLeg": (1, -8, -2), "R_LowerLeg": (3, 0, 0), "R_Foot": (-4, -6, 0),
         "C_Spine": (1, 0, 1), "C_Chest": (-1, 0, 0), "C_Neck": (-1, 0, 0), "C_Head": (-1, 4, 0)}
# Expression -> what differs from STAND: the body half of it; FEEL below is the face. These are Poseidon's; his right fist keeps the trident.
POSEIDON = {
    "NEUTRAL": {},
    "JOY": {"L_UpperArm": (-12, 0, 52), "L_LowerArm": (-14, 0, 34), "C_Chest": (-7, 0, -3), "C_Head": (-9, 6, 4)},
    "ANGER": {"L_UpperArm": (-14, 0, -12), "L_LowerArm": (-66, -88, 0), "C_Spine": (9, 0, 0), "C_Chest": (7, -10, 0), "C_Head": (4, 8, 0), "L_UpperLeg": (-20, 6, 8), "L_LowerLeg": (22, 0, 0)},
    "SADNESS": {"L_UpperArm": (-6, 0, -34), "L_LowerArm": (-10, 0, 0), "C_Spine": (9, 0, 0), "C_Chest": (10, 0, 0), "C_Neck": (11, 0, 0), "C_Head": (17, 8, 0), "R_UpperArm": (-12, 0, 25)},
    "FEAR": {"L_UpperArm": (-44, 0, 0), "L_LowerArm": (-95, -100, 0), "C_Spine": (-9, -8, 0), "C_Chest": (-5, -8, 0), "C_Head": (2, 24, -6), "L_UpperLeg": (-18, 6, 3), "L_LowerLeg": (28, 0, 0), "R_UpperLeg": (-10, -8, -2), "R_LowerLeg": (24, 0, 0)},
    "LOVE": {"L_UpperArm": (-14, 0, -24), "L_LowerArm": (-104, -142, 0), "C_Head": (5, 0, 10), "C_Chest": (-3, 0, 2)},
    "CONFUSION": {"L_UpperArm": (-42, 0, -30), "L_LowerArm": (-128, -122, 0), "C_Head": (8, -10, 13), "C_Spine": (2, 0, -3)},
    "EXCITEMENT": {"L_UpperArm": (-8, 0, 104), "L_LowerArm": (-10, 0, 22), "C_Chest": (-10, 0, -4), "C_Head": (-14, 0, 3), "R_UpperArm": (-26, 0, 6), "R_LowerArm": (-92, 26, 0)},
    "CALM": {"L_UpperArm": (-26, 0, -14), "L_LowerArm": (-40, 0, 12), "C_Head": (5, 0, 0), "C_Chest": (-2, 0, 0)},
    "SHYNESS": {"L_UpperArm": (12, 0, -34), "L_LowerArm": (-30, 0, 0), "C_Spine": (4, 12, 0), "C_Chest": (4, 6, 0), "C_Head": (15, -32, -6), "L_UpperLeg": (-9, -8, 2)},
    "PRIDE": {"L_UpperArm": (22, 0, -2), "L_LowerArm": (-64, 0, -62), "C_Spine": (-3, 0, 0), "C_Chest": (-10, 0, 0), "C_Head": (-10, 10, 0)},
}

# Expression -> how much of each face shape (faces.py). Strong on purpose: on the stage a whole head is some thirty printed cells wide.
FEEL = {
    "NEUTRAL": {},
    "JOY": {"smile": 1, "open": .55, "blink": .22, "browUpL": .45, "browUpR": .45},
    "ANGER": {"browDown": 1, "frown": .7, "open": .25, "blink": .2},
    "SADNESS": {"browSad": 1, "frown": 1, "blink": .45},
    "FEAR": {"wide": 1, "browUpL": .7, "browUpR": .7, "browSad": .6, "open": .7, "frown": .5},
    "LOVE": {"smile": .85, "blink": .5, "browSad": .4},
    "CONFUSION": {"browUpL": 1, "browDown": .5, "frown": .45, "blink": .1},
    "EXCITEMENT": {"smile": 1, "open": 1, "wide": .8, "browUpL": 1, "browUpR": 1},
    "CALM": {"blink": .55, "smile": .35},
    "SHYNESS": {"smile": .5, "blink": .4, "browSad": .7},
    "PRIDE": {"smile": .5, "blink": .3, "browUpL": .5, "browUpR": .15},
}
ACTS, ITEM = ("WORK", "GIVE", "TAKE"), "the item"
FINE = {"full": .055, "lean": .11}                       # longest triangle edge near the eyes and mouth, in eye spans
MARKS = json.loads((HERE / "faces.json").read_text("utf8"))

# Arm shapes the other gods share, for the left arm: (upper arm, lower arm). side() mirrors one for the right.
ARM = {
    "down": ((-3, 0, -24), (-20, 0, 0)), "low": ((-8, 0, -26), (-38, -8, 0)), "offer": ((-26, 0, -14), (-40, 0, 12)), "show": ((-8, 0, -18), (-88, -20, 0)),
    "raise": ((-38, 0, -4), (-104, -14, 0)), "open": ((-12, 0, 52), (-14, 0, 34)), "up": ((-8, 0, 104), (-10, 0, 22)), "wave": ((-10, 0, 56), (-20, 0, 74)),
    "shrug": ((-6, 0, -16), (-46, 0, 62)), "ward": ((-24, 0, 4), (-118, -6, 24)), "fist": ((-14, 0, -12), (-66, -88, 0)), "heart": ((-14, 0, -24), (-104, -142, 0)),
    "chin": ((-42, 0, -30), (-128, -122, 0)), "brow": ((-62, 0, -30), (-128, -112, 0)), "crown": ((0, 0, 62), (-24, 0, 108)), "belly": ((-4, 0, -30), (-72, -116, 0)),
    "hip": ((22, 0, -2), (-64, 0, -62)), "command": ((-46, 0, 40), (-22, 0, 4)), "cradle": ((-12, 0, -24), (-88, -46, 0)), "strum": ((-22, 0, -24), (-88, -98, 0)),
    "staff": ((-8, 0, -20), (-78, -32, 0)), "strike": ((-96, 0, 40), (-84, 0, 0)), "shoulder": ((-26, 0, -16), (-136, -18, 0)),
    "reach": ((-55, -10, -42), (-46, -12, -8)),
}
TROT = {"L_UpperLeg": (-52, 4, 2), "L_LowerLeg": (74, 0, 0), "L_Foot": (14, 0, 0)}
WIDE = {"L_UpperLeg": (-24, 8, 14), "L_LowerLeg": (26, 0, 0), "R_UpperLeg": (4, -8, -12), "R_LowerLeg": (8, 0, 0)}
# God -> his system's role in the room (None: a guide without a role), item, and expression -> (left arm, right arm, anything else).
# "planted": his walk keeps its feet on the floor (planted()). Only gods it clearly suits; long robes balloon.
# Items: either "stands" (upright in the right fist, foot on the ground; the number is how high the fist rides) or fixed to a hand:
# "grip" metres up the item, "reach" metres past the wrist, "aim" how it points while he rests. "twin" (from this height up, about this z)
# replaces the back half of a head by a mirror of its front half: the hammer was generated with a loose metal loop there.
# "level": at work it keeps pointing along "aim" however the arm turns. "tip": its working end, as parts of its width, height and depth.
GODS = {
    "poseidon": {"role": "image", "planted": True, "domain": "D08", "seed": "#81d3e4", "item": {"file": "trident", "name": "Trident", "stands": 1.25, "scale": (.4, .98, .4), "tip": (.5, .97, .5)}},
    "daedalus": {"role": "model3d", "domain": "D08", "seed": "#f4a862", "item": {"file": "compass", "name": "Compass", "hand": "R", "grip": .33, "reach": .1, "aim": (0, 0, 0), "level": True, "tip": (.5, 0, .5)}, "feel": {
        "NEUTRAL": ("down", "show", {}), "JOY": ("shrug", "raise", {}), "ANGER": ("fist", "show", {}), "SADNESS": ("down", "low", {}), "FEAR": ("ward", "ward", {}), "LOVE": ("heart", "belly", {}),
        "CONFUSION": ("crown", "show", {}), "EXCITEMENT": ("up", "up", {}), "CALM": ("offer", "low", {}), "SHYNESS": ("belly", "low", {}), "PRIDE": ("hip", "raise", {})}},
    "hermes": {"role": "device", "domain": "D09", "seed": "#e9ac69", "item": {"file": "caduceus", "name": "Caduceus", "hand": "R", "grip": .3, "reach": .08, "aim": (0, 0, 8), "level": True, "tip": (.5, .85, .5)}, "feel": {
        "NEUTRAL": ("down", "show", {}), "JOY": ("wave", "raise", {}), "ANGER": ("fist", "show", {}), "SADNESS": ("down", "low", {}), "FEAR": ("ward", "show", {}), "LOVE": ("heart", "show", {}),
        "CONFUSION": ("crown", "show", {}), "EXCITEMENT": ("up", "open", TROT), "CALM": ("offer", "show", {}), "SHYNESS": ("brow", "show", {}), "PRIDE": ("hip", "raise", {})}},
    "athena": {"role": "plan", "planted": True, "domain": "D07", "seed": "#acb8ff", "legs": .7, "item": {"file": "spear", "name": "Spear", "stands": 1.25, "scale": (.6, 1, .6), "tip": (.5, 1, .5)}, "feel": {
        "NEUTRAL": ("down", "staff", {}), "JOY": ("shrug", "staff", {}), "ANGER": ("command", "staff", WIDE), "SADNESS": ("down", "staff", {}), "FEAR": ("ward", "staff", {}), "LOVE": ("heart", "staff", {}),
        "CONFUSION": ("chin", "staff", {}), "EXCITEMENT": ("up", "raise", {}), "CALM": ("offer", "staff", {}), "SHYNESS": ("belly", "staff", {}), "PRIDE": ("hip", "staff", {})}},
    "hephaestus": {"role": "craft", "planted": True, "domain": "D08", "seed": "#ff8551", "item": {"file": "hammer", "name": "Hammer", "hand": "R", "grip": .22, "reach": .09, "aim": (0, 50, 10), "twin": (.6, .035), "tip": (.5, .85, .5)}, "feel": {
        "NEUTRAL": ("down", "show", {}), "JOY": ("open", "raise", {}), "ANGER": ("fist", "strike", WIDE), "SADNESS": ("down", "low", {}), "FEAR": ("ward", "ward", {}), "LOVE": ("heart", "belly", {}),
        "CONFUSION": ("crown", "low", {}), "EXCITEMENT": ("up", "up", TROT), "CALM": ("offer", "low", {}), "SHYNESS": ("brow", "low", {}), "PRIDE": ("hip", "shoulder", {})}},
    "apollo": {"role": "sound", "domain": "D01", "seed": "#efc16e", "item": {"file": "lyre", "name": "Lyre", "hand": "L", "grip": .16, "reach": .1, "aim": (0, -20, 0), "level": True}, "feel": {
        "NEUTRAL": ("cradle", "strum", {}), "JOY": ("cradle", "open", {}), "ANGER": ("cradle", "fist", {}), "SADNESS": ("cradle", "brow", {}), "FEAR": ("cradle", "ward", {}), "LOVE": ("cradle", "heart", {}),
        "CONFUSION": ("cradle", "shrug", {}), "EXCITEMENT": ("raise", "up", {}), "CALM": ("cradle", "down", {}), "SHYNESS": ("cradle", "chin", {}), "PRIDE": ("cradle", "hip", {})}},
    "hera": {"role": None, "place": "P10", "seed": "#c9a24b", "legs": .4, "item": {"file": "scepter", "name": "Scepter", "stands": 1.0, "scale": (.8, 1, .8), "tip": (.5, .87, .5)}, "feel": {
        "NEUTRAL": ("down", "staff", {}), "JOY": ("open", "staff", {}), "ANGER": ("command", "staff", {}), "SADNESS": ("down", "staff", {}), "FEAR": ("ward", "staff", {}), "LOVE": ("heart", "staff", {}),
        "CONFUSION": ("shrug", "staff", {}), "EXCITEMENT": ("up", "raise", {}), "CALM": ("belly", "staff", {}), "SHYNESS": ("chin", "staff", {}), "PRIDE": ("offer", "raise", {})}},
    "loki": {"role": None, "domain": "D01", "seed": "#a06bff", "item": {"file": "prism", "name": "Prism", "hand": "R", "grip": -.09, "reach": .1, "aim": (0, 0, -8), "level": True, "tip": (.5, .65, .5), "pivot": .22}, "feel": {
        "NEUTRAL": ("down", "show", {}), "JOY": ("open", "show", {}), "ANGER": ("fist", "fist", {}), "SADNESS": ("down", "low", {}), "FEAR": ("ward", "ward", {}), "LOVE": ("heart", "show", {}),
        "CONFUSION": ("shrug", "shrug", {}), "EXCITEMENT": ("up", "up", TROT), "CALM": ("offer", "show", {}), "SHYNESS": ("chin", "low", {}), "PRIDE": ("hip", "raise", {})}},
    "genie": {"role": None, "place": "P01", "seed": "#b79aff", "tail": True, "item": {"file": "lamp", "name": "Lamp", "hand": "R", "grip": -0.02, "reach": 0.1, "aim": (0, -25, 0), "level": True}, "feel": {
        "NEUTRAL": ("down", "show", {}), "JOY": ("open", "raise", {}), "ANGER": ("fist", "fist", {}), "SADNESS": ("down", "low", {}), "FEAR": ("ward", "ward", {}), "LOVE": ("heart", "show", {}),
        "CONFUSION": ("shrug", "show", {}), "EXCITEMENT": ("up", "up", {}), "CALM": ("offer", "show", {}), "SHYNESS": ("chin", "show", {}), "PRIDE": ("hip", "shoulder", {})}},
    "zeus": {"role": None, "place": "P01", "seed": "#f0c35a", "legs": .5, "item": {"file": "sceptre", "name": "Sceptre", "hand": "R", "grip": 0.35, "reach": 0.08, "aim": (0, 0, 10), "level": True, "tip": (.5, .92, .5)}, "feel": {
        "NEUTRAL": ("hip", "show", {}), "JOY": ("open", "show", {}), "ANGER": ("command", "strike", {}), "SADNESS": ("down", "low", {}), "FEAR": ("ward", "show", {}), "LOVE": ("heart", "low", {}),
        "CONFUSION": ("chin", "show", {}), "EXCITEMENT": ("up", "raise", {}), "CALM": ("offer", "low", {}), "SHYNESS": ("belly", "show", {}), "PRIDE": ("command", "raise", {})}},
    "brigid": {"role": None, "domain": "D02", "seed": "#ff9d5c", "legs": .6, "item": {"file": "quill", "name": "Quill", "hand": "R", "grip": 0.08, "reach": 0.09, "aim": (0, 0, -12), "level": True, "tip": (.5, 0, .5)}, "feel": {
        "NEUTRAL": ("down", "show", {}), "JOY": ("wave", "show", {}), "ANGER": ("fist", "low", {}), "SADNESS": ("belly", "low", {}), "FEAR": ("ward", "ward", {}), "LOVE": ("heart", "show", {}),
        "CONFUSION": ("brow", "show", {}), "EXCITEMENT": ("up", "open", {}), "CALM": ("offer", "raise", {}), "SHYNESS": ("chin", "low", {}), "PRIDE": ("hip", "show", {})}},
    "ganesh": {"role": None, "domain": "D07", "seed": "#e8b95e", "item": {"file": "abacus", "name": "Abacus", "hand": "L", "grip": -0.02, "reach": 0.11, "aim": (0, 15, 0), "level": True}, "feel": {
        "NEUTRAL": ("cradle", "show", {}), "JOY": ("cradle", "open", {}), "ANGER": ("cradle", "command", {}), "SADNESS": ("cradle", "down", {}), "FEAR": ("raise", "ward", {}), "LOVE": ("cradle", "heart", {}),
        "CONFUSION": ("cradle", "chin", {}), "EXCITEMENT": ("raise", "up", TROT), "CALM": ("cradle", "belly", {}), "SHYNESS": ("cradle", "brow", {}), "PRIDE": ("show", "hip", {})}},
    "thoth": {"role": None, "place": "P14", "seed": "#b9a4ff", "legs": .5, "item": {"file": "stylus", "name": "Stylus", "hand": "R", "grip": 0.5, "reach": 0.08, "aim": (0, 0, 12), "level": True, "tip": (.5, 1, .5)}, "feel": {
        "NEUTRAL": ("belly", "show", {}), "JOY": ("open", "raise", {}), "ANGER": ("fist", "raise", {}), "SADNESS": ("down", "low", {}), "FEAR": ("ward", "ward", {}), "LOVE": ("heart", "show", {}),
        "CONFUSION": ("crown", "show", {}), "EXCITEMENT": ("up", "show", {}), "CALM": ("offer", "show", {}), "SHYNESS": ("brow", "low", {}), "PRIDE": ("hip", "raise", {})}},
    "odin": {"role": None, "place": "P05", "seed": "#a78bff", "item": {"file": "hammer", "name": "Hammer", "stands": 1.1, "scale": (1, 1, 1), "tip": (.5, .85, .5)}, "feel": {
        "NEUTRAL": ("down", "staff", {}), "JOY": ("open", "staff", {}), "ANGER": ("command", "raise", WIDE), "SADNESS": ("belly", "staff", {}), "FEAR": ("ward", "staff", {}), "LOVE": ("heart", "staff", {}),
        "CONFUSION": ("crown", "staff", {}), "EXCITEMENT": ("up", "staff", {}), "CALM": ("offer", "staff", {}), "SHYNESS": ("brow", "staff", {}), "PRIDE": ("hip", "raise", {})}},
    "golem": {"role": None, "place": "P04", "seed": "#d29bff", "legs": .8, "item": {"file": "calipers", "name": "Calipers", "hand": "R", "grip": 0.12, "reach": 0.13, "aim": (0, 20, 0), "level": True, "tip": (.5, .97, .5)}, "feel": {
        "NEUTRAL": ("down", "low", {}), "JOY": ("shrug", "raise", {}), "ANGER": ("command", "strike", WIDE), "SADNESS": ("down", "down", {}), "FEAR": ("ward", "low", {}), "LOVE": ("heart", "low", {}),
        "CONFUSION": ("shrug", "low", {}), "EXCITEMENT": ("up", "raise", {}), "CALM": ("low", "low", {}), "SHYNESS": ("belly", "low", {}), "PRIDE": ("hip", "low", {})}},
    "pele": {"role": None, "domain": "D06", "seed": "#ff8140", "legs": .4, "item": {"file": "obsidian", "name": "Obsidian", "hand": "R", "grip": -0.04, "reach": 0.1, "aim": (0, 0, 0), "level": True}, "feel": {
        "NEUTRAL": ("hip", "show", {}), "JOY": ("up", "show", {}), "ANGER": ("command", "raise", {}), "SADNESS": ("low", "low", {}), "FEAR": ("ward", "raise", {}), "LOVE": ("heart", "belly", {}),
        "CONFUSION": ("chin", "show", {}), "EXCITEMENT": ("up", "up", {}), "CALM": ("offer", "offer", {}), "SHYNESS": ("belly", "show", {}), "PRIDE": ("hip", "up", {})}},
    "merlin": {"role": None, "domain": "D04", "seed": "#b083ff", "legs": .4, "item": {"file": "staff", "name": "Staff", "stands": 1.1, "scale": (1, 1, 1), "tip": (.5, .82, .5)}, "feel": {
        "NEUTRAL": ("belly", "staff", {}), "JOY": ("wave", "staff", {}), "ANGER": ("command", "staff", {}), "SADNESS": ("low", "staff", {}), "FEAR": ("ward", "raise", {}), "LOVE": ("heart", "staff", {}),
        "CONFUSION": ("brow", "staff", {}), "EXCITEMENT": ("open", "raise", {}), "CALM": ("offer", "staff", {}), "SHYNESS": ("chin", "staff", {}), "PRIDE": ("show", "staff", {})}},
    "iris": {"role": None, "domain": "D09", "seed": "#c59bff", "legs": .7, "item": {"file": "scroll", "name": "Scroll", "hand": "L", "grip": 0.05, "reach": 0.1, "aim": (0, 10, 0), "level": True}, "feel": {
        "NEUTRAL": ("show", "down", {}), "JOY": ("show", "wave", {}), "ANGER": ("show", "fist", {}), "SADNESS": ("low", "belly", {}), "FEAR": ("ward", "ward", {}), "LOVE": ("show", "heart", {}),
        "CONFUSION": ("show", "crown", {}), "EXCITEMENT": ("raise", "up", {}), "CALM": ("show", "offer", {}), "SHYNESS": ("show", "chin", {}), "PRIDE": ("show", "open", {})}},
    "sun_wukong": {"role": None, "planted": True, "domain": "D05", "seed": "#f2b84b", "item": {"file": "staff", "name": "Staff", "stands": 0.95, "scale": (1, 1, 1), "tip": (.5, 1, .5)}, "feel": {
        "NEUTRAL": ("hip", "staff", {}), "JOY": ("wave", "raise", {}), "ANGER": ("fist", "strike", WIDE), "SADNESS": ("down", "staff", {}), "FEAR": ("ward", "ward", {}), "LOVE": ("heart", "staff", {}),
        "CONFUSION": ("crown", "staff", {}), "EXCITEMENT": ("up", "raise", TROT), "CALM": ("offer", "staff", {}), "SHYNESS": ("brow", "staff", {}), "PRIDE": ("open", "shoulder", {})}},
    "anubis": {"role": None, "place": "P06", "seed": "#e3b355", "item": {"file": "scales", "name": "Scales", "hand": "R", "grip": 0.0, "reach": 0.1, "aim": (0, 0, 0), "level": True, "tip": (.5, .8, .5)}, "feel": {
        "NEUTRAL": ("down", "show", {}), "JOY": ("open", "show", {}), "ANGER": ("command", "show", WIDE), "SADNESS": ("low", "low", {}), "FEAR": ("ward", "show", {}), "LOVE": ("heart", "show", {}),
        "CONFUSION": ("chin", "show", {}), "EXCITEMENT": ("up", "offer", {}), "CALM": ("offer", "show", {}), "SHYNESS": ("belly", "show", {}), "PRIDE": ("hip", "offer", {})}},
    "cerberus": {"role": None, "place": "P10", "seed": "#b06bff", "item": {"file": "padlock", "name": "Padlock", "hand": "R", "grip": -0.02, "reach": 0.13, "aim": (0, 0, 0), "level": True, "tip": (.5, .35, .5)}, "feel": {
        "NEUTRAL": ("low", "show", {}), "JOY": ("open", "open", {}), "ANGER": ("fist", "strike", WIDE), "SADNESS": ("down", "low", {}), "FEAR": ("ward", "ward", {}), "LOVE": ("belly", "show", {}),
        "CONFUSION": ("shrug", "shrug", {}), "EXCITEMENT": ("up", "up", {}), "CALM": ("low", "low", {}), "SHYNESS": ("chin", "low", {}), "PRIDE": ("hip", "hip", {})}},
    "prometheus": {"role": None, "place": "P11", "seed": "#d38bff", "item": {"file": "flame", "name": "Flame", "hand": "R", "grip": -0.05, "reach": 0.1, "aim": (0, 0, 0), "level": True}, "feel": {
        "NEUTRAL": ("down", "show", {}), "JOY": ("show", "up", {}), "ANGER": ("fist", "raise", {}), "SADNESS": ("low", "low", {}), "FEAR": ("ward", "offer", {}), "LOVE": ("heart", "show", {}),
        "CONFUSION": ("chin", "raise", {}), "EXCITEMENT": ("up", "up", TROT), "CALM": ("offer", "show", {}), "SHYNESS": ("brow", "show", {}), "PRIDE": ("hip", "raise", {})}},
    "gaia": {"role": None, "place": "P07", "seed": "#8fcf7a", "legs": .4, "item": {"file": "drive", "name": "Drive", "hand": "L", "grip": -0.03, "reach": 0.1, "aim": (0, 15, 0), "level": True}, "feel": {
        "NEUTRAL": ("cradle", "offer", {}), "JOY": ("show", "open", {}), "ANGER": ("cradle", "ward", {}), "SADNESS": ("cradle", "low", {}), "FEAR": ("raise", "ward", {}), "LOVE": ("cradle", "heart", {}),
        "CONFUSION": ("cradle", "shrug", {}), "EXCITEMENT": ("raise", "up", {}), "CALM": ("show", "show", {}), "SHYNESS": ("cradle", "belly", {}), "PRIDE": ("show", "wave", {})}},
    "atlas": {"role": None, "place": "P12", "seed": "#9a7bff", "item": {"file": "globe", "name": "Globe", "hand": "R", "grip": -0.03, "reach": 0.13, "aim": (0, 0, 0), "level": True}, "feel": {
        "NEUTRAL": ("hip", "show", {}), "JOY": ("up", "raise", {}), "ANGER": ("fist", "show", WIDE), "SADNESS": ("down", "low", {}), "FEAR": ("command", "ward", {}), "LOVE": ("heart", "show", {}),
        "CONFUSION": ("crown", "show", {}), "EXCITEMENT": ("up", "up", {}), "CALM": ("offer", "show", {}), "SHYNESS": ("belly", "low", {}), "PRIDE": ("hip", "shoulder", {})}},
}


# God -> how the light around the item behaves, the seconds at which the item does its thing, and the keys of his task:
# (seconds, left arm, right arm, more). An arm is a shape from ARM, its own angles, or None for as he stands. More: bones; "knees" bends both
# legs over the soles; "item" turns the item about its own axes, "slide" moves it (metres), "size" stretches it; "face" is a FEEL or its shapes.
# The arm angles put the palm on a chosen spot for this body and this grip: after changing either, look at the task again.
WORK = {
    "poseidon": ("ripple", (1.1,), [
        (0, None, None, {}),
        (.3, ((-13, -23, -19), (-4, 33, -3)), ((-6, -1, -21), (-73, -29, 0)), {"C_Spine": (5, 0, 1), "C_Chest": (2, 0, 0), "C_Head": (5, 4, 0), "knees": 8, "face": "CALM"}),
        (.75, ((-19, -6, -39), (-61, -25, 23)), ((-74, -10, -15), (-51, -12, -4)), {"C_Spine": (-3, 0, 1), "C_Chest": (-10, 0, 0), "C_Head": (-10, 4, 0), "face": {"browUpL": .5, "browUpR": .5}}),
        (.88, ((-20, -6, -39), (-61, -26, 23)), ((-78, -12, -15), (-46, -8, -4)), {"C_Spine": (-3, 0, 1), "C_Chest": (-11, 0, 0), "C_Head": (-11, 4, 0), "face": {"browDown": .7}}),
        (1.1, ((-38, 1, -24), (-20, 5, 8)), ((-21, 2, -29), (-80, -12, -8)), {"C_Spine": (9, 0, 1), "C_Chest": (7, 0, 0), "C_Head": (3, 4, 0), "knees": 20, "face": "ANGER"}),
        (1.3, ((87, -5, 66), (-4, -22, 40)), ((-20, 2, -29), (-78, -10, -7)), {"C_Spine": (6, 0, 1), "C_Chest": (3, 0, 0), "C_Head": (-1, 4, 0), "knees": 11, "face": "ANGER"}),
        (1.55, ((83, -5, 68), (-4, -8, 25)), ((-10, 6, -31), (-88, -14, -11)), {"C_Spine": (6, 3.2, 1), "C_Chest": (2, 4.8, 0), "C_Head": (-3, 14, 0), "knees": 13, "face": {"browDown": .6}}),
        (2.1, ((83, -4, 68), (-4, -8, 26)), ((-4, 10, -34), (-92, -16, -10)), {"C_Spine": (2, 4.8, 1), "C_Chest": (-3, 7.2, 0), "C_Head": (-6, 18, 0), "knees": 5, "face": "PRIDE"}),
        (2.8, None, None, {})]),
    "daedalus": ("write", (.75, 2), [
        (0, None, None, {}),
        (.45, ((-25, -23, -44), (-58, -25, -28)), ((-65, -49, -13), (-91, -38, -19)), {"C_Spine": (5, 0, 1), "C_Chest": (5, 0, 0), "C_Head": (9, -2, 0), "face": "CALM"}),
        (.75, ((-34, -23, -49), (-40, -15, -18)), ((-49, -55, -23), (-96, -43, -23)), {"C_Spine": (7, 0, 1), "C_Chest": (7, 0, 0), "C_Head": (13, -2, 0), "knees": 5, "item": (0, 0, 10), "face": {"browDown": .5}}),
        (.95, ((-34, -23, -49), (-40, -15, -18)), ((-49, -55, -23), (-96, -43, -23)), {"C_Spine": (7, 0, 1), "C_Chest": (7, 0, 0), "C_Head": (13, -2, 0), "knees": 5, "item": (0, 40, 12), "face": {"browDown": .5}}),
        (1.4, ((-34, -23, -49), (-40, -15, -18)), ((-56, -59, -18), (-86, -40, -24)), {"C_Spine": (7, 0, 1), "C_Chest": (7, 0, 0), "C_Head": (14, 2, -4), "knees": 5, "item": (0, 200, 12), "face": {"browDown": .5}}),
        (2, ((-34, -23, -49), (-40, -15, -18)), ((-49, -55, -24), (-96, -43, -22)), {"C_Spine": (7, 0, 1), "C_Chest": (7, 0, 0), "C_Head": (13, -2, 0), "knees": 5, "item": (0, 360, 10), "face": {"browDown": .3, "smile": .3}}),
        (2.35, ((-6, -57, -14), (-61, -29, -8)), ((-47, -16, 2), (-95, -11, -1)), {"C_Spine": (1, 0, 1), "C_Chest": (-4, 0, 0), "C_Head": (5, 2, 0), "item": (0, 360, 0), "face": "JOY"}),
        (2.7, ((-5, -53, -15), (-63, -30, -8)), ((-47, -16, 2), (-95, -11, -1)), {"C_Spine": (1, 0, 1), "C_Chest": (-4, 0, 0), "C_Head": (5, 2, 0), "item": (0, 360, 0), "face": "PRIDE"}),
        (3.4, None, None, {"item": (0, 360, 0)})]),
    "hermes": ("sound", (1, 1.5), [
        (0, None, None, {}),
        (.4, "fist", ((-27, -9, 7), (-24, 6, 1)), {"C_Spine": (6, -5.6, 1), "C_Chest": (5, -8.4, 0), "C_Head": (3, 4, 0), "knees": 14, "face": {"browDown": .4, "smile": .4}}),
        (.75, ((27, 19, -10), (-113, -24, -18)), ((18, -20, 110), (-15, -6, 19)), {"C_Spine": (-3, 0, 1), "C_Chest": (-9, 0, 0), "C_Head": (-11, 4, 0), "item": (0, 180, 0), "face": "JOY"}),
        (1, ((21, 16, 20), (-106, -21, -4)), ((17, -69, 123), (-4, 14, -3)), {"C_Spine": (-3, 0, 1), "C_Chest": (-10, 0, 0), "C_Head": (-13, 4, 0), "item": (0, 360, 0), "face": "EXCITEMENT"}),
        (1.25, ((43, 26, -21), (-119, -31, -20)), ((-87, -35, 9), (-65, 8, -1)), {"C_Spine": (-2, -3.2, 1), "C_Chest": (-7, -4.8, 0), "C_Head": (-7, 4, 0), "item": (0, 360, 0), "face": "JOY"}),
        (1.5, ((16, 19, -35), (-58, -33, 18)), ((-40, -2, -16), (-110, -11, -19)), {"C_Spine": (9, 8, 1), "C_Chest": (5, 12, 0), "C_Head": (-3, 4, 0), "knees": 12, "item": (46, 360, 0), "face": "EXCITEMENT"}),
        (1.7, ((17, 18, -37), (-59, -35, 19)), ((-41, -2, -16), (-110, -11, -19)), {"C_Spine": (8, 7.2, 1), "C_Chest": (4, 10.8, 0), "C_Head": (-3, 4, 0), "knees": 10, "item": (40, 360, 0), "face": "JOY"}),
        (2.05, ((16, 17, -40), (-61, -37, 20)), ((-40, -1, -16), (-108, -10, -17)), {"C_Spine": (7, 6.8, 1), "C_Chest": (3, 10.2, 0), "C_Head": (-3, 4, 0), "knees": 9, "item": (40, 360, 0), "face": "JOY"}),
        (2.7, None, None, {"item": (0, 360, 0)})]),
    "athena": ("write", (.95, 2), [
        (0, None, None, {}),
        (.5, ((44, -13, -55), (-71, -70, 25)), ((-4, -1, -22), (-92, -57, -10)), {"C_Spine": (-1, -6.4, 1), "C_Chest": (-6, -9.6, 0), "C_Head": (1, 10, 0), "item": (-6, 0, 0), "face": {"browDown": .6}}),
        (.65, ((46, -13, -57), (-72, -71, 25)), ((-6, -1, -19), (-92, -58, -10)), {"C_Spine": (-1, -7.2, 1), "C_Chest": (-6, -10.8, 0), "C_Head": (1, 12, 0), "item": (-2, 0, 0), "face": {"browDown": .8}}),
        (.95, ((-1, -25, 14), (-28, -68, 11)), ((-26, -8, -9), (-72, -38, 1)), {"C_Spine": (7, 4, 1), "C_Chest": (4, 6, 0), "C_Head": (1, -4, 0), "knees": 12, "item": (82, 0, -6), "face": {"browDown": 1}}),
        (1.15, ((-1, -25, 14), (-27, -68, 10)), ((-24, -7, -11), (-73, -39, 0)), {"C_Spine": (6, 3.6, 1), "C_Chest": (3, 5.4, 0), "C_Head": (1, -6, 0), "knees": 9, "item": (78, 0, -5), "face": {"browDown": .7}}),
        (1.6, ((-4, -26, 16), (-26, -66, 11)), ((-22, -6, -13), (-74, -41, -1)), {"C_Spine": (7, 4.8, 1), "C_Chest": (3, 7.2, 0), "C_Head": (3, 2, 0), "knees": 9, "item": (84, 0, -16), "face": {"browDown": .7}}),
        (2, ((-8, -28, 19), (-26, -63, 10)), ((-20, -4, -15), (-79, -46, -1)), {"C_Spine": (6, 6.4, 1), "C_Chest": (3, 9.6, 0), "C_Head": (1, 8, 0), "knees": 9, "item": (80, 0, -28), "face": {"browDown": .7}}),
        (2.3, ((-6, -27, 19), (-26, -63, 9)), ((-20, -5, -15), (-76, -44, 0)), {"C_Spine": (5, 5.6, 1), "C_Chest": (1, 8.4, 0), "C_Head": (-1, 10, 0), "knees": 6, "item": (76, 0, -26), "face": "PRIDE"}),
        (3.2, None, None, {})]),
    "hephaestus": ("strike", (.9, 1.75), [
        (0, None, None, {}),
        (.45, ((-22, -12, -49), (-39, 18, 3)), ((-58, -3, 1), (-86, -10, -17)), {"C_Spine": (-2, -5.6, 1), "C_Chest": (-9, -8.4, 0), "C_Head": (5, 8, 0), "knees": 4, "R_Hand": (-12, 0, 0), "face": {"browDown": .7}}),
        (.65, ((-17, -11, -48), (-40, 16, 3)), ((-76, -8, -1), (-70, 3, -8)), {"C_Spine": (-3, -7.2, 1), "C_Chest": (-11, -10.8, 0), "C_Head": (5, 10, 0), "knees": 4, "R_Hand": (-18, 0, 0), "face": {"browDown": 1}}),
        (.9, ((-57, -14, -54), (-18, 37, -16)), ((-40, -10, -31), (-45, -18, -7)), {"C_Spine": (11, 5.6, 1), "C_Chest": (9, 8.4, 0), "C_Head": (3, -4, 0), "knees": 17, "R_Hand": (50, 0, 0), "face": "ANGER"}),
        (1.05, ((-60, -14, -57), (-11, 36, -5)), ((-29, -34, -19), (-68, -9, -10)), {"C_Spine": (9, 4, 1), "C_Chest": (6, 6, 0), "C_Head": (5, -4, 0), "knees": 11, "R_Hand": (34, 0, 0), "face": {"browDown": 1}}),
        (1.4, ((-41, -85, -30), (-4, 30, -37)), ((-62, -17, 2), (-77, 1, -2)), {"C_Spine": (-3, -7.2, 1), "C_Chest": (-11, -10.8, 0), "C_Head": (5, 10, 0), "knees": 4, "R_Hand": (-18, 0, 0), "face": {"browDown": 1}}),
        (1.52, ((-41, -89, -29), (-4, 30, -39)), ((-69, -18, 3), (-71, 6, -1)), {"C_Spine": (-3, -7.6, 1), "C_Chest": (-12, -11.4, 0), "C_Head": (5, 10, 0), "knees": 4, "R_Hand": (-20, 0, 0), "face": {"browDown": 1}}),
        (1.75, ((-81, -48, -59), (-10, 27, -25)), ((-38, -10, -30), (-47, -20, -6)), {"C_Spine": (13, 6.4, 1), "C_Chest": (10, 9.6, 0), "C_Head": (3, -4, 0), "knees": 20, "R_Hand": (52, 0, 0), "face": "ANGER"}),
        (1.92, ((-75, -42, -64), (-7, 28, -7)), ((-24, -39, -16), (-68, -5, -6)), {"C_Spine": (9, 4, 1), "C_Chest": (6, 6, 0), "C_Head": (7, -4, 0), "knees": 12, "R_Hand": (36, 0, 0), "face": {"browDown": .6}}),
        (2.3, ((-71, -54, -58), (-9, 26, -15)), ((-16, -32, -16), (-73, -8, -8)), {"C_Spine": (7, 2, 1), "C_Chest": (4, 3, 0), "C_Head": (11, -4, 0), "knees": 8, "R_Hand": (20, 0, 0), "face": "PRIDE"}),
        (3, None, None, {})]),
    "apollo": ("sound", (.7, 1.15, 1.6), [
        (0, None, None, {}),
        (.45, ((-27, 0, -48), (-41, -54, -26)), ((-69, 39, -49), (-41, -112, -40)), {"C_Spine": (1, 9.6, 1), "C_Chest": (-1, 14.4, 0), "C_Head": (5, 4, -4), "face": "CALM"}),
        (.7, ((-28, -3, -49), (-44, -55, -27)), ((-49, 54, -50), (-25, -125, -54)), {"C_Spine": (3, 10.4, 1), "C_Chest": (2, 15.6, 0), "C_Head": (8, 4, -6), "knees": 5, "face": "CALM"}),
        (.9, ((-23, -4, -45), (-52, -58, -25)), ((-59, 55, -57), (-30, -155, -86)), {"C_Spine": (2, 6, 1), "C_Chest": (0, 9, 0), "C_Head": (6, 2, -2), "knees": 2, "face": "LOVE"}),
        (1.15, ((-34, -7, -43), (-37, -53, -27)), ((-71, 51, -52), (-31, -143, -58)), {"C_Spine": (0, 10.4, 1), "C_Chest": (-3, 15.6, 0), "C_Head": (3, 0, 4), "knees": 5, "face": "LOVE"}),
        (1.35, ((-32, -7, -42), (-38, -53, -26)), ((-75, 55, -49), (-36, -143, -56)), {"C_Spine": (0, 9.6, 1), "C_Chest": (-4, 14.4, 0), "C_Head": (2, 0, 4), "face": "LOVE"}),
        (1.6, ((-30, -12, -44), (-46, -57, -24)), ((-53, 42, -45), (-26, -139, -48)), {"C_Spine": (5, 10.4, 1), "C_Chest": (3, 15.6, 0), "C_Head": (7, 4, -6), "knees": 8, "face": "JOY"}),
        (2, ((-15, 0, -32), (-56, -48, -8)), ((23, -28, 52), (-11, -34, 43)), {"C_Spine": (-2, 1.6, 1), "C_Chest": (-8, 2.4, 0), "C_Head": (-8, 0, -4), "face": "JOY"}),
        (2.35, ((-14, 0, -32), (-57, -49, -8)), ((21, -27, 53), (-10, -31, 42)), {"C_Spine": (-2, 1.2, 1), "C_Chest": (-8, 1.8, 0), "C_Head": (-9, 0, -5), "face": "LOVE"}),
        (3.1, None, None, {})]),
    "hera": ("glow", (1.15,), [
        (0, None, None, {}),
        (.5, ((-17, 9, -47), (-76, -20, -5)), ((-26, -17, -9), (-85, -48, 6)), {"C_Spine": (-1, 0, 1), "C_Chest": (-6, 0, 0), "C_Head": (-7, 0, 0), "item": (-6, 0, 0), "face": "PRIDE"}),
        (1.15, ((-37, 7, -51), (-65, -7, -5)), ((-22, -34, -4), (-69, -35, 5)), {"C_Spine": (5, 3.2, 1), "C_Chest": (2, 4.8, 0), "C_Head": (3, 0, 0), "knees": 5, "item": (58, 0, -10), "face": "CALM"}),
        (1.6, ((-39, 7, -50), (-68, -10, -7)), ((-23, -34, -3), (-69, -35, 5)), {"C_Spine": (4, 3.2, 1), "C_Chest": (1, 4.8, 0), "C_Head": (2, 0, 0), "knees": 4, "item": (52, 0, -8), "face": "CALM"}),
        (2.1, ((53, 4, 101), (-59, -4, -58)), ((-19, -21, -9), (-79, -41, 7)), {"C_Spine": (-1, 0, 1), "C_Chest": (-6, 0, 0), "C_Head": (-6, 4, 0), "item": (0, 0, 0), "face": "PRIDE"}),
        (3, None, None, {})]),
    "loki": ("orbit", (1.1,), [
        (0, None, None, {}),
        (.45, ((4, -25, -18), (-50, -16, 7)), ((-17, -5, -22), (-66, -2, -1)), {"C_Spine": (4, 0, 1), "C_Chest": (3, 0, 0), "C_Head": (3, -8, 0), "knees": 12, "face": {"smile": .8, "browUpL": .8}}),
        (.7, ((1, -20, -18), (-78, -27, 16)), ((-38, -10, -23), (-77, -10, -1)), {"C_Spine": (-1, 0, 1), "C_Chest": (-5, 0, 0), "C_Head": (-7, -10, 0), "face": {"smile": .9, "wide": .7, "browUpL": 1, "browUpR": 1}}),
        (.88, ((31, -1, 48), (-18, -46, 55)), ((-32, -9, -23), (-74, -7, -1)), {"C_Spine": (-2, 0, 1), "C_Chest": (-7, 0, 0), "C_Head": (-15, -14, 0), "item": (0, 0, 100), "slide": (0, .32, 0), "face": {"smile": .9, "wide": .7, "browUpL": 1, "browUpR": 1}}),
        (1.1, ((25, 3, 53), (-17, -41, 54)), ((-28, -8, -24), (-73, -5, 0)), {"C_Spine": (-2, 0, 1), "C_Chest": (-8, 0, 0), "C_Head": (-19, -14, 0), "item": (0, 0, 200), "slide": (0, .45, 0), "face": "EXCITEMENT"}),
        (1.32, ((29, 7, 47), (-20, -47, 58)), ((-30, -8, -24), (-76, -8, -1)), {"C_Spine": (-1, 0, 1), "C_Chest": (-6, 0, 0), "C_Head": (-13, -14, 0), "item": (0, 0, 300), "slide": (0, .3, 0), "face": "EXCITEMENT"}),
        (1.5, ((-21, 2, -41), (-79, -31, 18)), ((-30, -10, -25), (-84, -13, -2)), {"C_Spine": (2, 0, 1), "C_Chest": (-1, 0, 0), "C_Head": (-1, -10, 0), "knees": 4, "item": (0, 0, 360), "face": {"smile": 1}}),
        (1.65, ((-13, -3, -51), (-80, -33, 19)), ((-20, -8, -25), (-76, -7, 0)), {"C_Spine": (5, 0, 1), "C_Chest": (3, 0, 0), "C_Head": (4, -8, 0), "knees": 12, "item": (0, 0, 366), "face": {"smile": 1, "blink": .3}}),
        (2.1, "hip", ((-24, -11, -24), (-90, -1, -1)), {"C_Spine": (-2, 0, 1), "C_Chest": (-8, 0, 0), "C_Head": (-7, 10, 5), "item": (0, 0, 360), "face": {"smile": 1, "browUpL": 1, "blink": .3}}),
        (2.9, None, None, {"item": (0, 0, 360)})]),
    "genie": ("glow", (1.75,), [
        (0, None, None, {}),
        (.45, ((-71, -116, -15), (-47, 10, -42)), ((-42, 66, -58), (-4, 29, -45)), {"C_Spine": (4, -4, 1), "C_Chest": (3, -6, 0), "C_Head": (9, -14, 0), "item": (0, 0, 4), "face": {"smile": .5}}),
        (.7, ((-46, -143, 2), (-4, 30, -45)), ((-42, 68, -58), (-4, 31, -45)), {"C_Spine": (4, -4, 1), "C_Chest": (3, -6, 0), "C_Head": (10, -14, 3), "item": (0, 0, -5), "face": {"smile": .5}}),
        (.95, ((-62, -147, 5), (-4, 30, -45)), ((-42, 68, -58), (-4, 31, -45)), {"C_Spine": (4, -4, 1), "C_Chest": (3, -6, 0), "C_Head": (9, -14, -3), "item": (0, 0, 5), "face": {"smile": .6}}),
        (1.2, ((-45, -143, 2), (-4, 30, -45)), ((-42, 68, -58), (-4, 31, -45)), {"C_Spine": (4, -4, 1), "C_Chest": (3, -6, 0), "C_Head": (10, -14, 3), "item": (0, 0, -5), "face": {"smile": .6}}),
        (1.45, ((-61, -148, 5), (-4, 30, -45)), ((-42, 68, -58), (-4, 31, -45)), {"C_Spine": (5, -4, 1), "C_Chest": (4, -6, 0), "C_Head": (11, -14, 0), "item": (0, 0, 5), "face": {"smile": .7, "browUpL": .5, "browUpR": .5}}),
        (1.75, ((48, -39, 53), (-20, -2, 39)), ((-63, -21, -44), (-106, 18, -24)), {"C_Spine": (-3, 0, 1), "C_Chest": (-10, 0, 0), "C_Head": (-10, -10, 0), "face": "EXCITEMENT"}),
        (2.3, ((45, -40, 56), (-21, 3, 34)), ((-66, -21, -43), (-105, 20, -23)), {"C_Spine": (-3, 0, 1), "C_Chest": (-10, 0, 0), "C_Head": (-10, -8, 0), "face": "JOY"}),
        (3.1, None, None, {})]),
    "zeus": ("bolt", (.95,), [
        (0, None, None, {}),
        (.45, ((26, -2, -17), (-74, -55, -2)), ((-82, -9, 11), (-70, 11, -4)), {"C_Spine": (-2, -7.2, 1), "C_Chest": (-9, -10.8, 0), "C_Head": (1, 14, 0), "knees": 5, "item": (-16, 0, 0), "face": {"browDown": .8}}),
        (.7, ((11, -4, -8), (-68, -52, 0)), ((-94, -32, 15), (-41, 31, -2)), {"C_Spine": (-3, -8.8, 1), "C_Chest": (-11, -13.2, 0), "C_Head": (1, 18, 0), "knees": 6, "item": (-28, 0, 0), "face": {"browDown": 1}}),
        (.95, ((14, 15, -41), (-54, -36, 18)), ((-23, -24, 12), (-80, -43, -14)), {"C_Spine": (8, 8.8, 1), "C_Chest": (5, 13.2, 0), "C_Head": (-1, -10, 0), "knees": 16, "item": (76, 0, 8), "face": "ANGER"}),
        (1.12, ((19, 14, -42), (-56, -39, 20)), ((-23, -25, 12), (-79, -43, -15)), {"C_Spine": (6, 7.6, 1), "C_Chest": (3, 11.4, 0), "C_Head": (-1, -8, 0), "knees": 12, "item": (66, 0, 8), "face": "ANGER"}),
        (1.7, ((18, 13, -43), (-56, -40, 20)), ((-23, -25, 12), (-76, -42, -14)), {"C_Spine": (6, 7.6, 1), "C_Chest": (3, 11.4, 0), "C_Head": (-3, -8, 0), "knees": 12, "item": (68, 0, 8), "face": "ANGER"}),
        (2.6, None, None, {})]),
    "brigid": ("write", (.6, 1.45, 2.1), [
        (0, None, None, {}),
        (.4, ((-4, -21, -29), (-57, -40, -3)), ((-38, -33, -6), (-77, -27, 3)), {"C_Spine": (3, -2.4, 1), "C_Chest": (1, -3.6, 0), "C_Head": (3, -12, 0), "item": (0, 0, 0), "face": "CALM"}),
        (.6, ((-5, -22, -29), (-57, -40, -3)), ((-27, -33, -16), (-64, -8, 8)), {"C_Spine": (4, -2, 1), "C_Chest": (2, -3, 0), "C_Head": (6, -12, 0), "knees": 3, "item": (-16, 0, -14), "face": {"browDown": .3, "smile": .3}}),
        (.8, ((-7, -23, -29), (-55, -39, -4)), ((-32, -37, -23), (-81, -28, 2)), {"C_Spine": (4, -.8, 1), "C_Chest": (2, -1.2, 0), "C_Head": (4, -9, 0), "item": (-16, 0, 8), "face": {"browDown": .3, "smile": .3}}),
        (1, ((-11, -25, -29), (-52, -39, -4)), ((-22, -37, -30), (-76, -19, 3)), {"C_Spine": (4, .8, 1), "C_Chest": (2, 1.2, 0), "C_Head": (6, -5, 0), "item": (-16, 0, -14), "face": {"browDown": .3, "smile": .3}}),
        (1.2, ((-13, -28, -28), (-49, -38, -5)), ((-32, -45, -30), (-85, -35, -4)), {"C_Spine": (4, 2.4, 1), "C_Chest": (2, 3.6, 0), "C_Head": (4, -1, 0), "item": (-16, 0, 8), "face": {"browDown": .3, "smile": .4}}),
        (1.45, ((-17, -29, -28), (-46, -35, -5)), ((-23, -46, -37), (-76, -25, -1)), {"C_Spine": (4, 4, 1), "C_Chest": (2, 6, 0), "C_Head": (6, 2, 0), "item": (-16, 0, -14), "face": {"smile": .5}}),
        (1.8, ((-14, -26, -26), (-43, -31, -4)), ((-56, -44, -11), (-82, -17, -20)), {"C_Spine": (1, 3.2, 1), "C_Chest": (-3, 4.8, 0), "C_Head": (-1, 2, 0), "item": (-10, 0, 10), "face": {"smile": .6, "browUpL": .5, "browUpR": .5}}),
        (2.1, ((-17, -28, -26), (-47, -34, -6)), ((-23, -39, -22), (-74, -24, -19)), {"C_Spine": (5, 4.4, 1), "C_Chest": (3, 6.6, 0), "C_Head": (7, 3, 0), "knees": 4, "item": (-20, 0, -8), "face": "JOY"}),
        (2.4, ((-18, -11, -41), (-52, -28, 10)), ((-30, -26, -12), (-91, -25, -14)), {"C_Spine": (1, .8, 1), "C_Chest": (-4, 1.2, 0), "C_Head": (-1, 2, 0), "face": "LOVE"}),
        (3.2, None, None, {})]),
    "ganesh": ("orbit", (.75, 1.15, 1.55), [
        (0, None, None, {}),
        (.5, ((-42, -94, -7), (-27, -19, -13)), ((-83, 14, -36), (-13, -67, -27)), {"C_Spine": (3, 9.6, 1), "C_Chest": (1, 14.4, 0), "C_Head": (5, 8, 0), "item": (0, -12, 0), "face": {"browUpL": .4, "browUpR": .4}}),
        (.75, ((-41, -111, 2), (-17, -17, -11)), ((-99, 6, -49), (-4, 6, -15)), {"C_Spine": (4, 12, 1), "C_Chest": (2, 18, 0), "C_Head": (7, 8, 0), "item": (0, -14, 3), "face": "CALM"}),
        (.95, ((-39, -95, -4), (-24, -22, -11)), ((-64, 5, -48), (-41, -7, -24)), {"C_Spine": (3, 9.6, 1), "C_Chest": (1, 14.4, 0), "C_Head": (7, 8, 0), "item": (0, -12, 0), "face": "CALM"}),
        (1.15, ((-38, -109, 4), (-16, -17, -9)), ((-82, 5, -48), (-15, 9, -17)), {"C_Spine": (4, 12, 1), "C_Chest": (2, 18, 0), "C_Head": (8, 8, 0), "item": (0, -14, 3), "face": "CALM"}),
        (1.35, ((-34, -95, -1), (-23, -21, -8)), ((-53, 4, -46), (-39, -1, -23)), {"C_Spine": (3, 9.6, 1), "C_Chest": (1, 14.4, 0), "C_Head": (8, 8, 0), "item": (0, -12, 0), "face": "CALM"}),
        (1.55, ((-35, -106, 5), (-18, -18, -9)), ((-78, 3, -46), (-5, 14, -15)), {"C_Spine": (4, 12, 1), "C_Chest": (3, 18, 0), "C_Head": (9, 8, 0), "knees": 4, "item": (0, -14, 3), "face": {"smile": .6}}),
        (2, ((-31, -18, -15), (-84, -4, -11)), ((-31, -12, -24), (-54, -19, 6)), {"C_Spine": (-2, 0, 1), "C_Chest": (-8, 0, 0), "C_Head": (-7, 6, 0), "item": (0, 0, 0), "face": "JOY"}),
        (2.4, ((-33, -18, -14), (-84, -4, -11)), ((-33, -11, -22), (-53, -18, 5)), {"C_Spine": (-2, 0, 1), "C_Chest": (-8, 0, 0), "C_Head": (-7, 6, 0), "item": (0, 0, 0), "face": "JOY"}),
        (3.2, None, None, {})]),
    "thoth": ("write", (.8, 1.3, 1.95), [
        (0, None, None, {}),
        (.45, ((-31, -17, -27), (-30, 2, -13)), ((-34, -18, -5), (-81, -15, -7)), {"C_Spine": (1, 0, 1), "C_Chest": (-3, 0, 0), "C_Head": (-1, -8, 0), "item": (20, 0, -20), "face": {"browDown": .4}}),
        (.6, ((-31, -17, -27), (-29, 2, -13)), ((-48, -27, -2), (-68, -8, -9)), {"C_Spine": (1, 0, 1), "C_Chest": (-3, 0, 0), "C_Head": (-1, -10, 0), "item": (26, 0, -30), "face": {"browDown": .6}}),
        (.8, ((-31, -17, -27), (-36, -2, -13)), ((-27, -34, -3), (-41, 13, -11)), {"C_Spine": (4, 0, 1), "C_Chest": (2, 0, 0), "C_Head": (5, -8, 0), "knees": 4, "item": (64, 0, -28), "face": {"browDown": .6}}),
        (1, ((-31, -17, -27), (-32, 1, -13)), ((-32, -17, -4), (-67, -1, -12)), {"C_Spine": (2, 0, 1), "C_Chest": (-1, 0, 0), "C_Head": (1, -8, 0), "item": (40, 0, -42), "face": {"browDown": .6}}),
        (1.3, ((-46, -91, -19), (-5, 21, -18)), ((-29, -38, -13), (-76, -13, -15)), {"C_Spine": (3, 4.8, 1), "C_Chest": (0, 7.2, 0), "C_Head": (1, 2, 0), "item": (44, 0, -20), "face": {"browDown": .6}}),
        (1.55, ((-40, -88, -22), (-4, 20, -10)), ((-41, -34, -2), (-79, -14, -15)), {"C_Spine": (1, 3.2, 1), "C_Chest": (-3, 4.8, 0), "C_Head": (-1, 0, 0), "item": (24, 0, -28), "face": {"browDown": .4}}),
        (1.95, ((-38, -86, -21), (-9, 14, 4)), ((-19, -38, -4), (-53, 8, -12)), {"C_Spine": (5, 4, 1), "C_Chest": (3, 6, 0), "C_Head": (6, 0, 0), "knees": 5, "item": (66, 0, -30), "face": {"browDown": .6}}),
        (2.3, ((-21, -80, -22), (-5, 16, 24)), ((-14, -11, -3), (-97, -6, -29)), {"C_Spine": (0, 0, 1), "C_Chest": (-4, 0, 0), "C_Head": (7, 8, 0), "item": (8, 0, 0), "face": "CALM"}),
        (3.2, None, None, {})]),
    "odin": ("ripple", (.65, 1.15), [
        (0, None, None, {}),
        (.35, None, ((-20, -12, -18), (-83, -47, 0)), {"C_Spine": (-1, 0, 1), "C_Chest": (-5, 0, 0), "C_Head": (-4, 4, 0), "face": {"browDown": .5}}),
        (.65, None, ((-17, -22, -13), (-43, 0, 8)), {"C_Spine": (6, 0, 1), "C_Chest": (4, 0, 0), "C_Head": (5, 4, 0), "knees": 14, "face": {"browDown": 1}}),
        (.9, None, ((-10, -13, -10), (-97, -25, -17)), {"C_Spine": (0, 0, 1), "C_Chest": (-4, 0, 0), "C_Head": (-1, 4, 0), "knees": 2, "face": {"browDown": .7}}),
        (1.15, None, ((-17, -18, -12), (-63, 12, 3)), {"C_Spine": (8, 0, 1), "C_Chest": (5, 0, 0), "C_Head": (7, 4, 0), "knees": 17, "face": "ANGER"}),
        (1.45, ((-17, 2, -14), (-106, -125, -32)), ((-16, -18, -13), (-62, 13, 3)), {"C_Spine": (6, 0, 1), "C_Chest": (4, 0, 0), "C_Head": (9, 8, 0), "knees": 10, "face": "CALM"}),
        (1.8, "brow", ((-17, -18, -13), (-62, 13, 3)), {"C_Spine": (6, 0, 1), "C_Chest": (5, 0, 0), "C_Head": (12, 10, 4), "knees": 8, "face": {"blink": 1}}),
        (2.5, "brow", ((-16, -17, -13), (-62, 13, 3)), {"C_Spine": (5, 0, 1), "C_Chest": (4, 0, 0), "C_Head": (10, 6, 2), "knees": 7, "face": {"blink": 1, "smile": .3}}),
        (2.75, ((-30, -9, -53), (-69, -36, 18)), ((-6, -14, -22), (-80, -2, -2)), {"C_Spine": (1, 0, 1), "C_Chest": (-3, 0, 0), "C_Head": (-3, 4, 0), "knees": 3, "face": {"wide": .6, "browUpL": 1, "browUpR": 1}}),
        (3.6, None, None, {})]),
    "golem": ("strike", (1.4,), [
        (0, None, None, {}),
        (.6, ((-44, -15, -30), (-5, -6, 7)), ((-28, -2, -40), (-30, -7, 2)), {"C_Spine": (5, 0, 1), "C_Chest": (3, 0, 0), "C_Head": (7, -4, 0), "knees": 5, "size": (1.1, 1, 1), "face": {"browDown": .5}}),
        (1, ((-47, -15, -34), (-4, 2, 6)), ((-28, -3, -42), (-33, -8, 1)), {"C_Spine": (5, 0, 1), "C_Chest": (3, 0, 0), "C_Head": (9, -4, 0), "knees": 5, "size": (1.5, .94, 1), "face": {"browUpL": .5, "browUpR": .5}}),
        (1.15, ((-47, -15, -34), (-4, 2, 6)), ((-28, -3, -42), (-34, -9, 1)), {"C_Spine": (5, 0, 1), "C_Chest": (3, 0, 0), "C_Head": (9, -4, 0), "knees": 5, "size": (1.55, .93, 1), "face": {"browDown": .8}}),
        (1.4, ((-52, -14, -36), (-5, 1, 6)), ((-44, -2, -41), (-11, 3, 2)), {"C_Spine": (10, 0, 1), "C_Chest": (8, 0, 0), "C_Head": (11, -3, 0), "knees": 13, "size": (.7, 1.04, 1), "face": {"browDown": 1}}),
        (1.6, ((-46, -14, -34), (-8, -1, 6)), ((-35, -5, -38), (-23, 0, -2)), {"C_Spine": (8, 0, 1), "C_Chest": (5, 0, 0), "C_Head": (10, -3, 0), "knees": 9, "size": (.85, 1, 1), "face": {"browDown": .6}}),
        (2.2, ((-23, -4, -23), (-23, 1, 11)), ((-32, -32, -18), (-63, 0, 1)), {"C_Spine": (0, 0, 1), "C_Chest": (-4, 0, 0), "C_Head": (1, -12, 0), "knees": 2, "face": {"wide": .5}}),
        (2.7, ((-23, -4, -23), (-23, 1, 11)), ((-33, -33, -18), (-63, 0, 1)), {"C_Spine": (0, 0, 1), "C_Chest": (-4, 0, 0), "C_Head": (0, -12, 4), "knees": 2, "face": "PRIDE"}),
        (3.7, None, None, {})]),
    "pele": ("glow", (1.05,), [
        (0, None, None, {}),
        (.5, ((-26, -8, -25), (-50, -35, 5)), ((-27, 19, -19), (-44, -36, -1)), {"C_Spine": (9, 0, 1), "C_Chest": (8, 0, 0), "C_Head": (9, -4, 0), "knees": 20, "face": {"browDown": .6}}),
        (.68, ((-27, -8, -25), (-49, -35, 5)), ((-28, 19, -19), (-42, -36, -1)), {"C_Spine": (10, 0, 1), "C_Chest": (9, 0, 0), "C_Head": (10, -4, 0), "knees": 23, "face": {"browDown": .9}}),
        (1.05, ((-1, -12, 110), (-48, -13, 23)), ((6, -50, 127), (-9, 3, 24)), {"C_Spine": (-4, 0, 1), "C_Chest": (-12, 0, 0), "C_Head": (-15, -4, 0), "item": (0, 180, 0), "face": "EXCITEMENT"}),
        (1.25, ((-4, -2, 107), (-58, -17, 23)), ((-3, -30, 122), (-28, -9, 30)), {"C_Spine": (-3, 0, 1), "C_Chest": (-10, 0, 0), "C_Head": (-13, -4, 0), "knees": 3, "item": (0, 230, 0), "face": "EXCITEMENT"}),
        (1.9, ((-5, 1, 105), (-56, -16, 23)), ((-2, -32, 123), (-25, -7, 29)), {"C_Spine": (-3, 0, 1), "C_Chest": (-10, 0, 0), "C_Head": (-13, -4, 0), "knees": 2, "item": (0, 330, 0), "face": "JOY"}),
        (2.9, None, None, {"item": (0, 360, 0)})]),
    "merlin": ("orbit", (1, 1.7, 2.3), [
        (0, None, None, {}),
        (.4, ((-11, -14, -30), (-73, -28, -7)), ((-20, -5, -10), (-79, -31, 1)), {"C_Spine": (3, 0, 1), "C_Chest": (1, 0, 0), "C_Head": (3, -6, 0), "item": (17, 0, 0), "face": {"browDown": .5}}),
        (.65, ((-18, -10, -21), (-78, -30, -9)), ((-19, -11, -14), (-81, -37, 0)), {"C_Spine": (4, 2, 1), "C_Chest": (1, 3, 0), "C_Head": (2, -2, 3), "item": (2, 0, -19), "face": {"browDown": .5}}),
        (.83, ((-16, -7, -21), (-97, -46, -5)), ((-31, -11, -8), (-68, -25, 1)), {"C_Spine": (4, 1.2, 1), "C_Chest": (2, 1.8, 0), "C_Head": (2, -4, 0), "item": (-15, 0, 0), "face": {"browDown": .5}}),
        (1, ((-3, -8, -32), (-105, -60, -7)), ((-40, -8, -3), (-52, -11, 2)), {"C_Spine": (4, -1.6, 1), "C_Chest": (1, -2.4, 0), "C_Head": (2, -10, -3), "item": (2, 0, 12), "face": {"browDown": .5}}),
        (1.18, ((-14, -7, -31), (-76, -40, -12)), ((-27, 0, -14), (-73, -32, 4)), {"C_Spine": (4, 0, 1), "C_Chest": (1, 0, 0), "C_Head": (2, -6, 0), "item": (19, 0, 0), "face": {"browDown": .5}}),
        (1.36, ((-24, -6, -20), (-68, -33, -11)), ((-25, -6, -20), (-78, -41, 3)), {"C_Spine": (4, 2.4, 1), "C_Chest": (1, 3.6, 0), "C_Head": (2, -2, 3), "item": (2, 0, -21), "face": {"smile": .4}}),
        (1.53, ((-21, 0, -19), (-98, -47, -13)), ((-35, -9, -13), (-67, -26, 4)), {"C_Spine": (4, 1.2, 1), "C_Chest": (2, 1.8, 0), "C_Head": (1, -4, 0), "item": (-16, 0, 0), "face": {"smile": .4}}),
        (1.7, ((-11, -4, -29), (-112, -62, -15)), ((-45, -5, -7), (-52, -13, 3)), {"C_Spine": (4, -1.6, 1), "C_Chest": (1, -2.4, 0), "C_Head": (0, -10, -3), "item": (2, 0, 13), "face": {"smile": .5}}),
        (1.95, ((-30, -21, -33), (-87, -32, -3)), ((-36, -15, -23), (-76, -39, 2)), {"C_Spine": (0, 0, 1), "C_Chest": (-5, 0, 0), "C_Head": (-5, -8, 0), "item": (6, 0, 0), "face": {"wide": .5, "smile": .6}}),
        (2.3, ((-41, -20, -8), (-90, -9, -8)), ((-61, -19, -13), (-66, -29, -2)), {"C_Spine": (-2, 0, 1), "C_Chest": (-9, 0, 0), "C_Head": (-10, -10, 0), "face": "EXCITEMENT"}),
        (2.6, ((-41, -18, -7), (-92, -10, -9)), ((-57, -18, -14), (-70, -31, -2)), {"C_Spine": (-2, 0, 1), "C_Chest": (-8, 0, 0), "C_Head": (-9, -10, 0), "face": "JOY"}),
        (3.4, None, None, {})]),
    "iris": ("sound", (1.75,), [
        (0, None, None, {}),
        (.45, ((-31, -5, -28), (-54, -30, -13)), ((-66, 12, -42), (-57, -97, -31)), {"C_Spine": (3, 4.8, 1), "C_Chest": (1, 7.2, 0), "C_Head": (6, 10, 0), "item": (0, -12, 0), "face": "CALM"}),
        (.7, ((-32, -6, -28), (-54, -30, -13)), ((-66, 15, -45), (-47, -97, -39)), {"C_Spine": (3, 5.2, 1), "C_Chest": (2, 7.8, 0), "C_Head": (7, 10, 0), "item": (0, -12, 0), "face": "CALM"}),
        (1.05, ((-32, -7, -28), (-57, -31, -13)), ((-49, 11, -37), (-44, -97, -39)), {"C_Spine": (4, 5.2, 1), "C_Chest": (3, 7.8, 0), "C_Head": (10, 10, 0), "knees": 4, "item": (0, -12, 0), "face": {"smile": .4, "blink": .2}}),
        (1.4, ((-27, -2, -23), (-54, -27, -10)), ((-6, 2, -11), (-62, -123, -6)), {"C_Spine": (5, 6.4, 1), "C_Chest": (4, 9.6, 0), "C_Head": (3, 2, 0), "knees": 10, "item": (0, -5, 0), "face": {"smile": .6}}),
        (1.75, ((-8, 3, -18), (-96, -25, -2)), ((31, -79, 107), (-4, 27, -16)), {"C_Spine": (-3, -4, 1), "C_Chest": (-10, -6, 0), "C_Head": (-10, -10, 0), "item": (0, 0, -6), "face": "EXCITEMENT"}),
        (1.95, ((-7, 3, -19), (-96, -25, -2)), ((30, -71, 106), (-4, 27, -16)), {"C_Spine": (-2, -3.6, 1), "C_Chest": (-8, -5.4, 0), "C_Head": (-9, -10, 0), "item": (0, 0, 3), "face": "JOY"}),
        (2.3, ((-7, 3, -19), (-96, -25, -2)), ((30, -69, 105), (-4, 27, -16)), {"C_Spine": (-2, -3.6, 1), "C_Chest": (-8, -5.4, 0), "C_Head": (-10, -10, 0), "face": "JOY"}),
        (3.1, None, None, {})]),
    "sun_wukong": ("orbit", (1.65,), [
        (0, None, None, {}),
        (.35, "fist", ((-28, -15, -12), (-72, -30, -6)), {"C_Spine": (4, -4, 1), "C_Chest": (3, -6, 0), "C_Head": (1, 4, 0), "knees": 12, "item": (0, 0, 25), "face": {"browDown": .6, "smile": .5}}),
        (.6, ((-11, 11, -42), (-51, -66, 74)), ((-41, -17, -7), (-54, -16, -5)), {"C_Spine": (1, 3.2, 1), "C_Chest": (-1, 4.8, 0), "C_Head": (-1, 4, 0), "knees": 4, "item": (0, 0, -110), "face": "JOY"}),
        (1.3, ((-15, 7, -22), (-47, -61, 69)), ((-42, -20, -8), (-49, -13, -3)), {"C_Spine": (-1, 4, 1), "C_Chest": (-4, 6, 0), "C_Head": (-4, 4, 0), "knees": 2, "item": (0, 0, -690), "face": "EXCITEMENT"}),
        (1.45, ((-18, 11, -40), (-55, -69, 74)), ((-56, -27, -1), (-44, -12, -4)), {"C_Spine": (-1, 0, 1), "C_Chest": (-6, 0, 0), "C_Head": (-4, 4, 0), "knees": 2, "item": (0, 0, -722), "face": {"browDown": .8, "smile": .5}}),
        (1.65, ((119, 37, -65), (-110, 7, -48)), ((-21, -14, -16), (-54, -15, -5)), {"C_Spine": (8, -1.6, 1), "C_Chest": (6, -2.4, 0), "C_Head": (-1, 4, 0), "knees": 22, "item": (0, 0, -720), "face": "ANGER"}),
        (1.85, "hip", ((-15, -11, -15), (-52, -13, -5)), {"C_Spine": (5, 0, 1), "C_Chest": (2, 0, 0), "C_Head": (-1, 4, 0), "knees": 14, "item": (0, 0, -720), "face": {"browDown": .5, "smile": .8}}),
        (2.3, "hip", ((-10, -8, -15), (-51, -13, -3)), {"C_Spine": (0, 0, 1), "C_Chest": (-6, 0, 0), "C_Head": (-7, 12, 0), "knees": 5, "item": (0, 0, -720), "face": {"smile": 1, "browUpL": 1, "open": .3}}),
        (3, None, None, {"item": (0, 0, -720)})]),
    "anubis": ("glow", (2.15,), [
        (0, None, None, {}),
        (.5, ((-52, -45, -1), (-81, -11, -20)), ((-50, -11, -34), (-48, 18, -5)), {"C_Spine": (2, -5.6, 1), "C_Chest": (0, -8.4, 0), "C_Head": (5, -14, 0), "face": {"browDown": .4}}),
        (.75, ((-60, -71, 3), (-59, 1, -16)), ((-54, -12, -37), (-47, 19, -5)), {"C_Spine": (4, -7.2, 1), "C_Chest": (2, -10.8, 0), "C_Head": (8, -14, 0), "face": {"browDown": .5}}),
        (.95, ((-59, -62, 4), (-66, -4, -13)), ((-51, -11, -36), (-48, 19, -4)), {"C_Spine": (3, -6, 1), "C_Chest": (1, -9, 0), "C_Head": (8, -14, 0), "item": (0, 0, -15), "face": {"browDown": .5}}),
        (1.2, ((-5, -32, -31), (-55, -42, 29)), ((-43, -9, -35), (-58, 10, -1)), {"C_Spine": (3, -3.2, 1), "C_Chest": (1, -4.8, 0), "C_Head": (8, -18, -5), "item": (0, 0, -19), "face": {"browDown": .7}}),
        (1.5, ((0, -27, -26), (-43, -26, 23)), ((-42, -8, -35), (-62, 7, -1)), {"C_Spine": (3, -2.4, 1), "C_Chest": (1, -3.6, 0), "C_Head": (8, -18, 4), "item": (0, 0, 11), "face": {"browDown": .7}}),
        (1.8, ((-1, -27, -26), (-43, -26, 23)), ((-42, -8, -35), (-62, 7, -1)), {"C_Spine": (3, -2.4, 1), "C_Chest": (1, -3.6, 0), "C_Head": (8, -18, 0), "item": (0, 0, -5), "face": {"browDown": .5}}),
        (2.15, ((-1, -27, -27), (-45, -28, 24)), ((-41, -8, -35), (-62, 6, -1)), {"C_Spine": (2, -2, 1), "C_Chest": (-1, -3, 0), "C_Head": (7, -16, 0), "face": "CALM"}),
        (2.6, ((-2, -26, -25), (-43, -24, 23)), ((-35, -5, -40), (-82, -10, 0)), {"C_Spine": (0, 0, 1), "C_Chest": (-5, 0, 0), "C_Head": (-3, -4, 0), "face": "PRIDE"}),
        (3.5, None, None, {})]),
    "cerberus": ("strike", (.95,), [
        (0, None, None, {}),
        (.45, ((23, -21, 93), (-21, -19, 29)), ((-38, -94, -13), (-23, 4, -3)), {"C_Spine": (0, -2.4, 1), "C_Chest": (-5, -3.6, 0), "C_Head": (1, 0, 0), "knees": 4, "face": {"browDown": .7}}),
        (.65, ((20, -42, 99), (-11, -6, 18)), ((-32, -118, -3), (-10, 14, -4)), {"C_Spine": (-1, -3.2, 1), "C_Chest": (-7, -4.8, 0), "C_Head": (1, 0, 0), "knees": 4, "face": {"browDown": 1, "open": .3}}),
        (.95, ((-60, -115, 25), (-61, 54, 13)), ((-46, -124, -1), (-13, 15, 5)), {"C_Spine": (9, -4.8, 1), "C_Chest": (7, -7.2, 0), "C_Head": (1, 4, 0), "knees": 18, "size": (1, .9, 1), "face": "ANGER"}),
        (1.12, ((-62, -83, 22), (-78, 44, 0)), ((-43, -127, 0), (-9, 19, 3)), {"C_Spine": (7, -4, 1), "C_Chest": (4, -6, 0), "C_Head": (1, 4, 0), "knees": 12, "face": "ANGER"}),
        (1.6, "fist", ((-31, -79, -11), (-59, 1, 28)), {"C_Spine": (5, 3.2, 1), "C_Chest": (2, 4.8, 0), "C_Head": (-1, 4, 0), "knees": 8, "item": (0, 0, 7), "face": {"browDown": 1, "open": .6, "frown": .4}}),
        (1.8, "fist", ((-31, -79, -11), (-59, 1, 28)), {"C_Spine": (5, 3.2, 1), "C_Chest": (2, 4.8, 0), "C_Head": (-1, -6, 0), "knees": 8, "item": (0, 0, -7), "face": {"browDown": 1, "open": .3, "frown": .4}}),
        (2, "fist", ((-31, -79, -11), (-59, 1, 28)), {"C_Spine": (5, 3.2, 1), "C_Chest": (2, 4.8, 0), "C_Head": (-1, 6, 0), "knees": 8, "item": (0, 0, 4), "face": {"browDown": 1, "open": .6, "frown": .4}}),
        (2.9, None, None, {})]),
    "prometheus": ("glow", (1.35,), [
        (0, None, None, {}),
        (.45, ((-42, -69, -26), (-95, 26, -13)), ((-27, -21, -33), (-60, -20, -25)), {"C_Spine": (-1, 2.4, 1), "C_Chest": (-6, 3.6, 0), "C_Head": (-4, -4, 0), "size": .85, "face": {"browUpL": .4, "browUpR": .4}}),
        (.75, ((-44, -72, -24), (-90, 29, -11)), ((-27, -21, -33), (-59, -20, -25)), {"C_Spine": (-1, 2.4, 1), "C_Chest": (-7, 3.6, 0), "C_Head": (-5, -4, 0), "size": .75, "face": {"open": .3, "wide": .3, "browUpL": .5, "browUpR": .5}}),
        (1, ((-44, -64, -31), (-109, 20, -11)), ((-35, -21, -33), (-64, -25, -27)), {"C_Spine": (6, 2.4, 1), "C_Chest": (5, 3.6, 0), "C_Head": (5, -4, 0), "knees": 5, "size": 1.05, "face": {"open": .7, "browDown": .3}}),
        (1.35, ((-41, -57, -32), (-117, 14, -10)), ((-37, -20, -31), (-65, -25, -27)), {"C_Spine": (8, 2.4, 1), "C_Chest": (6, 3.6, 0), "C_Head": (4, -4, 0), "knees": 7, "size": 1.65, "face": {"open": .8, "wide": .5}}),
        (1.55, ((-47, -20, -62), (-91, -10, 3)), ((-37, -17, -29), (-68, -23, -25)), {"C_Spine": (4, 1.2, 1), "C_Chest": (1, 1.8, 0), "C_Head": (-1, -6, 0), "knees": 4, "size": 1.4, "face": "EXCITEMENT"}),
        (1.95, ((-30, -12, -48), (-86, -2, 15)), ((-47, -47, -1), (-91, 6, -2)), {"C_Spine": (-2, 0, 1), "C_Chest": (-8, 0, 0), "C_Head": (-9, -10, 0), "size": 1.55, "face": "JOY"}),
        (2.35, ((-30, -12, -48), (-86, -2, 15)), ((-51, -47, -1), (-89, 7, -2)), {"C_Spine": (-2, 0, 1), "C_Chest": (-8, 0, 0), "C_Head": (-9, -10, 0), "size": 1.35, "face": "PRIDE"}),
        (3.2, None, None, {})]),
    "gaia": ("glow", (.95,), [
        (0, None, None, {}),
        (.4, ((-1, -16, -35), (-70, -48, -18)), ((-40, -36, -2), (-83, -17, -14)), {"C_Spine": (1, 3.2, 1), "C_Chest": (-3, 4.8, 0), "C_Head": (1, 8, 0), "item": (0, -15, 0), "face": {"browUpL": .4, "browUpR": .4, "smile": .3}}),
        (.65, ((-1, -16, -35), (-70, -48, -18)), ((-42, -41, -1), (-74, -13, -14)), {"C_Spine": (1, 3.2, 1), "C_Chest": (-3, 4.8, 0), "C_Head": (1, 8, 0), "item": (0, -15, 0), "face": {"smile": .3}}),
        (.95, ((-7, -19, -37), (-68, -51, -20)), ((-48, 4, -30), (-53, -107, -27)), {"C_Spine": (6, 6.4, 1), "C_Chest": (5, 9.6, 0), "C_Head": (8, 8, 0), "knees": 8, "item": (-6, -15, 0), "face": {"blink": .8, "smile": .4}}),
        (1.6, ((-6, -19, -37), (-69, -51, -20)), ((-49, 4, -29), (-51, -107, -28)), {"C_Spine": (5, 6, 1), "C_Chest": (4, 9, 0), "C_Head": (8, 8, 0), "knees": 5, "item": (-3, -15, 0), "face": {"blink": 1, "smile": .5}}),
        (2.1, ((-27, -4, -23), (-103, -18, 0)), ((20, -14, 68), (-44, -58, 12)), {"C_Spine": (-2, 0, 1), "C_Chest": (-8, 0, 0), "C_Head": (-9, 6, 0), "face": "JOY"}),
        (2.5, ((-29, -5, -21), (-103, -18, 0)), ((20, -9, 67), (-46, -60, 12)), {"C_Spine": (-2, 0, 1), "C_Chest": (-8, 0, 0), "C_Head": (-9, 6, 0), "face": "LOVE"}),
        (3.4, None, None, {})]),
    "atlas": ("orbit", (.85,), [
        (0, None, None, {}),
        (.45, ((-32, -79, 1), (-67, 15, -13)), ((-38, -107, -10), (-4, 47, -12)), {"C_Spine": (2, -4, 1), "C_Chest": (0, -6, 0), "C_Head": (8, -6, 0), "face": {"browDown": .3}}),
        (.62, ((-31, -81, 2), (-68, 15, -14)), ((-39, -112, -10), (-4, 47, -12)), {"C_Spine": (2, -4.8, 1), "C_Chest": (0, -7.2, 0), "C_Head": (8, -6, 0), "item": (0, -8, 0), "face": {"browDown": .5}}),
        (.85, ((-41, -109, 10), (-34, 48, -1)), ((-39, -102, -10), (-4, 48, -12)), {"C_Spine": (4, -2.4, 1), "C_Chest": (2, -3.6, 0), "C_Head": (9, -6, 0), "knees": 4, "item": (0, 40, 0), "face": {"smile": .4}}),
        (1.05, ((-36, -12, -34), (-41, -16, 5)), ((-36, -91, -10), (-5, 49, -12)), {"C_Spine": (3, 0, 1), "C_Chest": (0, 0, 0), "C_Head": (9, -8, 0), "item": (0, 230, 0), "face": {"smile": .5}}),
        (1.6, ((-24, -4, -25), (-25, -5, 2)), ((-37, -85, -9), (-5, 49, -12)), {"C_Spine": (2, 0, 1), "C_Chest": (-1, 0, 0), "C_Head": (8, -10, 3), "item": (0, 540, 0), "face": "CALM"}),
        (2.4, ((-17, -4, -29), (-25, -5, 2)), ((-38, -75, -8), (-4, 49, -12)), {"C_Spine": (1, 0, 1), "C_Chest": (-3, 0, 0), "C_Head": (5, -8, 0), "item": (0, 690, 0), "face": "CALM"}),
        (3.4, None, None, {"item": (0, 720, 0)})]),
}
# Handing work over with the free arm, written for the left one: (seconds, arm, more). The other god's hand meets it from .6 to 1 s.
HAND_OVER = {
    "GIVE": [(0, None, {}), (.2, "low", {"C_Chest": (-3, -4, 0), "face": {"smile": .3}}), (.6, "reach", {"C_Spine": (5, -3, 1), "C_Chest": (4, -9, 0), "C_Head": (1, 4, 0), "knees": 5, "face": {"smile": .7, "browUpL": .3, "browUpR": .3}}),
             (1, "reach", {"C_Spine": (5, -3, 1), "C_Chest": (4, -9, 0), "C_Head": (3, 4, 0), "knees": 5, "face": {"smile": .8, "browUpL": .3, "browUpR": .3}}), (1.6, None, {})],
    "TAKE": [(0, None, {}), (.2, "low", {"C_Chest": (-3, -4, 0), "face": {"browUpL": .4, "browUpR": .4}}), (.6, "reach", {"C_Spine": (4, -3, 1), "C_Chest": (3, -9, 0), "C_Head": (3, 4, 0), "knees": 4, "face": {"browUpL": .5, "browUpR": .5, "smile": .3}}),
             (1, "reach", {"C_Spine": (4, -3, 1), "C_Chest": (3, -9, 0), "C_Head": (5, 4, 0), "knees": 4, "face": {"smile": .6}}), (1.3, "heart", {"C_Chest": (-3, 0, 0), "C_Head": (7, 4, 0), "face": {"smile": .8, "blink": .4}}), (1.6, None, {})],
}


def side(shape, arm):
    m = 1 if arm == "L" else -1
    return {f"{arm}_{part}": (x, m * y, m * z) for part, (x, y, z) in zip(("UpperArm", "LowerArm"), ARM.get(shape, shape))}


def poses(god):
    """Expression -> every bone's angles; NEUTRAL is how the god stands."""
    if god == "poseidon":
        return {name: {**STAND, **diff} for name, diff in POSEIDON.items()}
    made, legs = {}, GODS[god].get("legs", 1)
    for name, (left, right, more) in GODS[god]["feel"].items():
        bow = .6 if name == "SADNESS" else 1             # he has a beard to hide in; the others must keep their faces in view
        mood = {b: tuple(bow * a for a in v) for b, v in POSEIDON[name].items() if "Arm" not in b}
        made[name] = {**STAND, **mood, **more, **side(left, "L"), **side(right, "R")}
        if "tail" in GODS[god]:
            legs = 0                                     # both leg chains lie in one tail: they only ever move together
        made[name].update({b: tuple(legs * v for v in r) for b, r in made[name].items() if "Leg" in b or "Foot" in b})
    return made


def turn(x=0, y=0, z=0):
    """The quaternion three.js makes from Euler XYZ degrees."""
    (a, b, c), (d, e, f) = [[g(math.radians(v) / 2) for v in (x, y, z)] for g in (math.cos, math.sin)]
    return (d * b * c + a * e * f, a * e * c - d * b * f, a * b * f + d * e * c, a * b * c - d * e * f)


def feeling(rest, goal):
    """Stand, a small dip the other way, then the gesture, held from 0.6 s on."""
    keys = [(0, 0), (.17, -.14), (.42, 1.1), (.6, 1), (1, 1)]
    rows = [{b: tuple(s + k * (g - s) for s, g in zip(rest[b], goal[b])) for b in rest} for _, k in keys]
    return [t for t, _ in keys], rows, None


def mirrored(more):
    return {b: (v[0], -v[1], -v[2]) if b[1] == "_" else v for b, v in more.items()}


def curve(times, rows, hits, clock):
    """Smooth through every key without swinging past it; into a hit it speeds up and stops dead."""
    t, v = np.array(times, float), np.array(rows, float)
    gap = np.diff(t)[:, None]
    slope = np.diff(v, axis=0) / gap
    way = np.zeros_like(v)
    a, b = slope[:-1], slope[1:]
    way[1:-1] = np.where(a * b > 0, 2 * a * b / np.where(a * b > 0, a + b, 1), 0)
    arrive = way.copy()
    for i in (times.index(h) for h in hits):
        way[i], arrive[i] = 0, 1.9 * slope[i - 1]
    i = np.clip(np.searchsorted(t, clock, "right") - 1, 0, len(t) - 2)
    u, g = ((clock - t[i]) / gap[i, 0])[:, None], gap[i]
    return (v[i] * (1 + 2 * u) + g * way[i] * u) * (1 - u) ** 2 + (v[i + 1] * (3 - 2 * u) - g * arrive[i + 1] * (1 - u)) * u ** 2


def act(rest, keys, hits=(), legs=1):
    """Keyed poses -> a clip that begins and ends as he stands: times, bone angles, hip dips, face, and the item's own (angles, metres, size)."""
    times, rows, own = [k[0] for k in keys], [], []
    for _, left, right, more in keys:
        knees = legs * more.get("knees", 0)              # bent so that the soles stay where they are
        row = {**rest, **(side(left, "L") if left else {}), **(side(right, "R") if right else {}), **{b: a for b, a in more.items() if b[1] == "_"}}
        for bone, k in (("UpperLeg", -1), ("LowerLeg", 2), ("Foot", -1)):
            for s in "LR":
                x, y, z = row[f"{s}_{bone}"]
                row[f"{s}_{bone}"] = (x + k * knees, y, z)
        size = more.get("size", 1)
        rows.append(row)
        own.append((*more.get("item", (0, 0, 0)), *more.get("slide", (0, 0, 0)), *(size if isinstance(size, tuple) else (size,) * 3), -.84 * (1 - math.cos(math.radians(knees)))))
    bones = list(dict.fromkeys(b for row in rows for b in row))
    clock = np.unique(np.round([*times, *np.arange(0, times[-1], 1 / 15)], 4))
    clock = clock[np.append(np.diff(clock) > .012, True) | np.isin(clock, times)]
    flat = curve(times, [[*(a for b in bones for a in row.get(b, (0, 0, 0))), *o] for row, o in zip(rows, own)], hits, clock)
    feel = [k[3].get("face", {}) for k in keys]
    face = times, [[(FEEL[f] if isinstance(f, str) else f).get(n, 0) for n in faces.SHAPES] for f in feel]
    return [float(t) for t in clock], [{b: tuple(r[3 * i:3 * i + 3]) for i, b in enumerate(bones)} for r in flat], [float(r[-1]) for r in flat], face, flat[:, -10:-1]


def look(name):
    """The face for one expression: it leads the body a little."""
    goal = [FEEL[name].get(n, 0) for n in faces.SHAPES]
    return [0, .1, .34, .5, 1], [[k * g for g in goal] for k in (0, 0, 1, 1, 1)]


def blinking():
    """Three blinks in the eight seconds of a breath, one of them double. Added on top of any expression."""
    keys = [(0, 0)]
    for t in (1.6, 4.3, 4.75, 7.0):
        keys += [(t, 0), (t + .08, 1), (t + .17, 1), (t + .3, 0)]
    keys.append((8, 0))
    return [t for t, _ in keys], [[v if n == "blink" else 0 for n in faces.SHAPES] for _, v in keys]


def breathing(tail=False):
    """Added on top of any pose. Every channel starts and ends at zero, so it can begin and stop anywhere."""
    times = [i / 6 for i in range(49)]                   # 8 s
    rows = []
    for t in times:
        a, b, c = (math.sin(2 * math.pi * t / p) for p in (4, 8, 8 / 3))
        rows.append({"C_Spine": (-.5 * a, 0, 1.1 * b), "C_Chest": (-2.0 * a, 1.2 * b, 0), "C_Neck": (.8 * a, 0, 0), "C_Head": (1.2 * a, 7 * b + 1.5 * c, -1.0 * b),
                     "L_Shoulder": (0, 0, 1.6 * a), "R_Shoulder": (0, 0, -1.6 * a), "L_UpperArm": (-2.2 * b, 0, 1.6 * a), "L_LowerArm": (-3 * a, 0, 0),
                     "L_Hand": (-4 * c, 0, 0), "R_UpperArm": (-.8 * a, 0, -.8 * a), "C_Hips": (0, 1.0 * b, 0),
                     **({f"{s}_{part}": (0, 0, k * b) for s in "LR" for part, k in (("UpperLeg", 2), ("LowerLeg", -5))} if tail else {})})
    return times, rows, None


def walking(rest, holds="R", legs=1, tail=False, keys=16):
    """One stride: left step, right step. The free arm swings, the other keeps the item steady. A tail trails behind instead."""
    times, rows, dips = [i / keys for i in range(keys + 1)], [], []
    free, way = ("L", 1) if holds == "R" else ("R", -1)
    x, y, z = rest[holds + "_UpperArm"]
    for t in times:
        s, c = math.sin(2 * math.pi * t), math.cos(2 * math.pi * t)
        w = s * way
        rows.append({**rest, free + "_UpperArm": (22 * w, 0, -24 * way), free + "_LowerArm": (-18 - 6 * w, 0, 0), holds + "_UpperArm": (x - 5 * w, y, z),
                     "L_UpperLeg": (-22 * legs * s - 3, 0, 1), "R_UpperLeg": (22 * legs * s - 3, 0, -1), "L_LowerLeg": (5 + 34 * legs * max(0, c), 0, 0), "R_LowerLeg": (5 + 34 * legs * max(0, -c), 0, 0),
                     "L_Foot": (9 * legs * s - 4, 0, 0), "R_Foot": (-9 * legs * s - 4, 0, 0), "C_Hips": (0, 5 * s, 0), "C_Spine": (2, -4 * s, 1.5 * c), "C_Chest": (0, -3 * s, 0)})
        if tail:
            rows[-1].update({f"{side_}_{part}": v for side_ in "LR" for part, v in (("UpperLeg", (14 + 2 * c, 0, 3 * s)), ("LowerLeg", (18 + 3 * s, 0, -6 * c)), ("Foot", (0, 0, 0)))}, C_Spine=(8, -2 * s, 0))
        dips.append((-.012 - .024 * abs(s)) * legs)
    return times, rows, dips


def fk(doc, local, hips=None):
    """World turn and place of every bone; local is {bone: matrix}, hips moves the hips' own place."""
    nodes, turned, at = doc["nodes"], {}, {}

    def go(i, turn_, spot):
        name = nodes[i].get("name", "").removeprefix("J_Bip_")
        offset = np.array(nodes[i].get("translation", (0, 0, 0)), float)
        at[name] = hips if name == "C_Hips" and hips is not None else spot + turn_ @ offset
        turned[name] = turn_ @ local.get(name, np.eye(3))
        for child in nodes[i].get("children", []):
            if nodes[child].get("name", "").startswith("J_Bip_"):
                go(child, turned[name], at[name])
    top = next(i for i, n in enumerate(nodes) if n.get("name") == "J_Bip_C_Hips")
    go(top, np.eye(3), np.zeros(3))
    return turned, at


def swing(a, b):
    """The smallest turn that takes direction a to direction b."""
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v = np.cross(a, b)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + a @ b)


def planted(doc, rest, holds, stride=STRIDE):
    """walking() with the legs solved again: the foot on the floor goes back exactly at walking pace, so it stays where it was put."""
    times, rows, dips = walking(rest, holds, keys=32)
    standing = {b: matrix(a) for b, a in rest.items()}
    stand, spot = fk(doc, standing)
    bone = {s: [np.array(next(n for n in doc["nodes"] if n.get("name") == f"J_Bip_{s}_{part}")["translation"]) for part in ("UpperLeg", "LowerLeg", "Foot")] for s in "LR"}
    hips = spot["C_Hips"]
    floor = min(spot["L_Foot"][1], spot["R_Foot"][1])
    paths, phases = {}, {}
    for s, strike in (("L", .25), ("R", .75)):                # walking()'s own heel strikes; each foot is down for half a stride
        u = (np.array(times[:-1]) - strike) % 1
        q = np.clip(u * 2 - 1, 0, 1)                          # 0..1 while it swings through, 0 while it is down
        leg = np.linalg.norm(bone[s][1]) + np.linalg.norm(bone[s][2])
        ahead = np.where(u < .5, stride * (.25 - u), stride * (-.25 + (1 - np.cos(np.pi * q)) / 4))
        x = .7 * spot[f"{s}_Foot"][0] + .3 * (hips[0] + bone[s][0][0])          # a little under the hips
        z = (hips[2] + bone[s][0][2] + spot[f"{s}_Foot"][2]) / 2
        paths[s] = np.stack([np.full(32, x), floor + LIFT_FOOT * leg * np.sin(np.pi * q), z + ahead], 1)
        phases[s] = q
    # standing, a leg often slants back to its foot; upright over a foot it is longer than needed, so he rises on it or he would walk squatting
    top = min(floor + .992 * (np.linalg.norm(bone[s][1]) + np.linalg.norm(bone[s][2])) - bone[s][0][1] for s in "LR")
    height = top + np.array(dips[:-1]) - max(dips)            # walking()'s bob, lower wherever a leg would not reach
    for s in "LR":
        socket, leg = bone[s][0], np.linalg.norm(bone[s][1]) + np.linalg.norm(bone[s][2])
        flat = np.hypot(paths[s][:, 0] - hips[0] - socket[0], paths[s][:, 2] - hips[2] - socket[2])
        height = np.minimum(height, paths[s][:, 1] + np.sqrt(np.maximum((.997 * leg) ** 2 - flat ** 2, 0)) - socket[1])
    for _ in range(3):                                        # round off the kinks without rising above a limit
        height = np.minimum(height, (np.roll(height, 1) + 2 * height + np.roll(height, -1)) / 4)
    made = []
    for f in range(32):
        local = {b: matrix(a) for b, a in rows[f].items() if "Leg" not in b and "Foot" not in b}
        pelvis = np.array((hips[0], height[f], hips[2]))
        turned, at = fk(doc, local, pelvis)
        row = {b: a for b, a in rows[f].items() if b in local}
        for s in "LR":
            _, thigh, shin = bone[s]
            a, b = np.linalg.norm(thigh), np.linalg.norm(shin)
            socket = at[f"{s}_UpperLeg"]
            to = paths[s][f] - socket
            d = min(max(np.linalg.norm(to), abs(a - b) + 1e-4), a + b - 1e-4)
            along = to / np.linalg.norm(to)
            pole = np.array((0, 0, 1.0)) - along * along[2]       # knees bend forward
            c = np.clip((a * a + d * d - b * b) / (2 * a * d), -1, 1)
            knee = a * (c * along + math.sqrt(1 - c * c) * pole / np.linalg.norm(pole))
            upper = swing(stand[f"{s}_UpperLeg"] @ thigh, knee) @ stand[f"{s}_UpperLeg"]
            lower = swing(upper @ shin, along * d - knee) @ upper
            foot = matrix((18 * math.sin(2 * math.pi * phases[s][f]), 0, 0)) @ stand[f"{s}_Foot"]      # toes down leaving, up landing
            row[f"{s}_UpperLeg"] = quaternion(turned["C_Hips"].T @ upper)
            row[f"{s}_LowerLeg"] = quaternion(upper.T @ lower)
            row[f"{s}_Foot"] = quaternion(lower.T @ foot)
        made.append(row)
    made.append(made[0])
    for name in (f"{s}_{p}" for s in "LR" for p in ("UpperLeg", "LowerLeg", "Foot")):
        for f in range(1, len(made)):                         # neighbouring keys on the same side of the quaternion
            if np.dot(made[f - 1][name], made[f][name]) < 0:
                made[f] = {**made[f], name: [-v for v in made[f][name]]}
    moved = [(0.0, float(h - hips[1]), 0.0) for h in height]
    return times, made, moved + moved[:1]


def matrix(angles):
    x, y, z, w = turn(*angles)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def quaternion(m):
    w = math.sqrt(max(0, 1 + m[0, 0] + m[1, 1] + m[2, 2])) / 2
    if w > 1e-3:
        return [float(v) for v in ((m[2, 1] - m[1, 2]) / 4 / w, (m[0, 2] - m[2, 0]) / 4 / w, (m[1, 0] - m[0, 1]) / 4 / w, w)]
    values_, vectors = np.linalg.eigh(m + m.T)           # half a turn: the axis is what the rotation leaves alone
    return [*(float(v) for v in vectors[:, -1]), 0.0]


class Pack:
    def __init__(self, doc, blob):
        self.doc, self.parts, self.size = doc, [], 0
        self.source = blob
        views, doc["bufferViews"] = doc["bufferViews"], []
        self.old = [self.view(blob[v.get("byteOffset", 0):][:v["byteLength"]], v.get("target")) for v in views]
        for a in doc["accessors"]:
            a["bufferView"] = self.old[a["bufferView"]]

    def view(self, data, target=None):
        self.doc["bufferViews"].append({"buffer": 0, "byteOffset": self.size, "byteLength": len(data), **({"target": target} if target else {})})
        data += b"\0" * (-len(data) % 4)
        self.parts.append(data)
        self.size += len(data)
        return len(self.doc["bufferViews"]) - 1

    def numbers(self, rows, kind, target=None):
        a = np.asarray(rows, "<f4")
        self.doc["accessors"].append({"bufferView": self.view(a.tobytes(), target), "componentType": 5126, "count": len(a), "type": kind,
                                      "min": np.atleast_1d(a.min(0)).tolist(), "max": np.atleast_1d(a.max(0)).tolist()})
        return len(self.doc["accessors"]) - 1

    def raw(self, a, kind, target=None):
        """Whole numbers: triangle corners and bone numbers."""
        code = {"u1": 5121, "u2": 5123}[a.dtype.str[1:]]
        self.doc["accessors"].append({"bufferView": self.view(a.tobytes(), target), "componentType": code, "count": len(a), "type": kind})
        return len(self.doc["accessors"]) - 1

    def shape(self, move):
        """A face shape: only the points it moves are stored."""
        on = np.flatnonzero(np.abs(move).max(1) > 2e-5).astype("<u2")
        self.doc["accessors"].append({"componentType": 5126, "count": len(move), "type": "VEC3", "min": move.min(0).tolist(), "max": move.max(0).tolist(), "sparse": {
            "count": len(on), "indices": {"bufferView": self.view(on.tobytes()), "componentType": 5123}, "values": {"bufferView": self.view(move[on].astype("<f4").tobytes())}}})
        return len(self.doc["accessors"]) - 1

    def clip(self, name, times, rows, dips=None, face=None, item=None):
        nodes = {ITEM if "item" in n.get("extras", {}) else n.get("name", "").removeprefix("J_Bip_"): i for i, n in enumerate(self.doc["nodes"])}
        clock, samplers, channels = self.numbers([[t] for t in times], "SCALAR"), [], []

        def track(bone, path, values_, kind, clock=clock):
            channels.append({"sampler": len(samplers), "target": {"node": nodes[bone], "path": path}})
            samplers.append({"input": clock, "output": self.numbers(values_, kind), "interpolation": "LINEAR"})
        ends = None
        spin = lambda v: v if len(v) == 4 else turn(*v)          # Euler degrees, or a quaternion (planted legs)
        for bone in rows[0]:
            if name in ACTS and all(r[bone] == rows[0][bone] for r in rows):      # held still: two keys are enough
                ends = self.numbers([[times[0]], [times[-1]]], "SCALAR") if ends is None else ends
                track(bone, "rotation", [spin(rows[0][bone])] * 2, "VEC4", ends)
            else:
                track(bone, "rotation", [spin(r[bone]) for r in rows], "VEC4")
        for path, values_ in (item or {}).items():
            track(ITEM, path, values_, "VEC4" if path == "rotation" else "VEC3")
        if dips:
            x, y, z = self.doc["nodes"][nodes["C_Hips"]]["translation"]
            track("C_Hips", "translation", [(x + d[0], y + d[1], z + d[2]) if isinstance(d, tuple) else (x, y + d, z) for d in dips], "VEC3")
        if face:
            track("guide-face-uv", "weights", [[w] for row in face[1] for w in row], "SCALAR", self.numbers([[t] for t in face[0]], "SCALAR"))
        self.doc.setdefault("animations", []).append({"name": name, "samplers": samplers, "channels": channels})

    def bytes(self):
        self.doc["buffers"] = [{"byteLength": self.size}]
        text = json.dumps(self.doc, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        return struct.pack("<4sIII4s", b"glTF", 2, 28 + len(text) + self.size, len(text), b"JSON") + text + struct.pack("<I4s", self.size, b"BIN\0") + b"".join(self.parts)


def shrink(jpeg, px, lift=1):
    out = io.BytesIO()
    Image.open(io.BytesIO(jpeg)).convert("RGB").resize((px, px), Image.LANCZOS).point([round(255 * (i / 255) ** lift) for i in range(256)] * 3).save(out, "JPEG", quality=88)
    return out.getvalue()


def piece(doc, blob, view):
    v = doc["bufferViews"][view]
    return blob[v.get("byteOffset", 0):][:v["byteLength"]]


def twin(item, blob, up, z):
    """The item's numbers with everything above `up` and behind `z` swapped for a mirror image of what is in front."""
    p = item["meshes"][0]["primitives"][0]
    rows = {k: np.array(values(item, blob, i), "<f4") for k, i in p["attributes"].items()}
    faces = np.array(values(item, blob, p["indices"])).astype("<u4").reshape(-1, 3)
    middle = rows["POSITION"][faces].mean(1)
    front = faces[(middle[:, 1] > up) & (middle[:, 2] > z)]
    n = len(rows["POSITION"])
    for k, v in rows.items():
        other = v.copy()
        if k in ("POSITION", "NORMAL", "TANGENT"):
            other[:, 2] = (2 * z if k == "POSITION" else 0) - other[:, 2]
        rows[k] = np.concatenate([v, other])
    faces = np.concatenate([faces[middle[:, 1] <= up], front, front[:, ::-1] + n])
    used, faces = np.unique(faces, return_inverse=True)
    return {k: v[used] for k, v in rows.items()}, faces.reshape(-1).astype("<u4")


def in_hand(doc, item, pose, own=(0, 0, 0), slide=(0, 0, 0), size=(1, 1, 1)):
    """Where the item sits under the hand bone so that it points along "aim" in this pose. "own" turns it in the fist (or about "pivot", metres
    up the item), "slide" moves it in the god's axes, "size" stretches it."""
    nodes, arm = doc["nodes"], item["hand"]
    index = {n.get("name", "").removeprefix("J_Bip_"): i for i, n in enumerate(nodes)}
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    turned, at = np.eye(3), index[arm + "_Hand"]
    along = np.array(nodes[at]["translation"])           # from elbow to wrist: the hand carries on the same way
    while at in parent:
        turned, at = matrix(pose.get(nodes[at].get("name", "").removeprefix("J_Bip_"), (0, 0, 0))) @ turned, parent[at]
    aim, spin = turned.T @ matrix(item["aim"]), matrix(own)
    pivot = np.array((0, item.get("pivot", item["grip"]), 0))
    spot = along / np.linalg.norm(along) * item["reach"] + turned.T @ slide + aim @ (pivot - (0, item["grip"], 0) - spin @ (pivot * size))
    return index[arm + "_Hand"], {"translation": [float(v) for v in spot], "rotation": quaternion(aim @ spin)}


def girth(doc, blob):
    """How far the body, cape and wings reach from the nearest bone, in metres."""
    skin, p = doc["skins"][0], doc["meshes"][0]["primitives"][0]["attributes"]
    bones = np.array([[-m[12], -m[13], -m[14]] for m in values(doc, blob, skin["inverseBindMatrices"])])
    points = np.array(values(doc, blob, p["POSITION"]))
    return round(float(np.linalg.norm(points[:, None] - bones[None], axis=2).min(1).max()), 3)


def front_of_face(doc, blob):
    """The part of the picture that paints the front of his head: [left, top, right, bottom], 0 to 1."""
    p = doc["meshes"][0]["primitives"][0]["attributes"]
    normal, uv, joint, weight = (np.array(values(doc, blob, p[k])) for k in ("NORMAL", "TEXCOORD_0", "JOINTS_0", "WEIGHTS_0"))
    head = [doc["nodes"][j]["name"] for j in doc["skins"][0]["joints"]].index("J_Bip_C_Head")
    on = (((joint == head) * weight).sum(1) > .9) & (normal[:, 2] > .6)
    low, high = np.percentile(uv[on], (2, 98), axis=0)
    return [round(float(x), 4) for x in np.clip((*low, *high), 0, 1)]


def drop(doc, gone):
    """Take accessors and their data out of the file."""
    keep = [i for i in range(len(doc["accessors"])) if i not in gone]
    doc["accessors"] = [doc["accessors"][i] for i in keep]
    for p in doc["meshes"][0]["primitives"]:
        p["attributes"] = {k: keep.index(i) for k, i in p["attributes"].items() if i in keep}
    for skin in doc["skins"]:
        skin["inverseBindMatrices"] = keep.index(skin["inverseBindMatrices"])


def moving_face(new, doc, old, blob, god, quality):
    """Swap the body's skin for the finer one, add the face shapes, and hang the mouth on the head bone."""
    p = old["meshes"][0]["primitives"][0]
    rows = {k: np.array(values(old, blob, p["attributes"][k])) for k in ("POSITION", "NORMAL", "TEXCOORD_0")}
    joint, weight = (np.array(values(old, blob, p["attributes"][k])) for k in ("JOINTS_0", "WEIGHTS_0"))
    bones = [old["nodes"][j]["name"].removeprefix("J_Bip_") for j in old["skins"][0]["joints"]]
    rows["WEIGHTS"] = np.zeros((len(joint), len(bones)))
    np.add.at(rows["WEIGHTS"], (np.arange(len(joint))[:, None], joint.astype(int)), weight)
    triangles = np.array(values(old, blob, p["indices"])).astype(int).reshape(-1, 3)
    rows, triangles, moves, (hollow, hollow_faces, teeth, tooth_faces) = faces.build(MARKS[god], rows, triangles, bones.index("C_Head"), FINE[quality], GODS[god].get("arched_teeth", False))
    best = np.argsort(-rows["WEIGHTS"], axis=1)[:, :4]
    share = np.take_along_axis(rows["WEIGHTS"], best, 1)
    skin = doc["meshes"][0]["primitives"][0]
    skin["attributes"] = {**{k: new.numbers(rows[k], "VEC2" if k == "TEXCOORD_0" else "VEC3", 34962) for k in ("POSITION", "NORMAL", "TEXCOORD_0")},
                          "JOINTS_0": new.raw(np.where(share > 0, best, 0).astype("u1"), "VEC4", 34962), "WEIGHTS_0": new.numbers(share / share.sum(1, keepdims=True), "VEC4", 34962)}
    skin["indices"] = new.raw(triangles.reshape(-1).astype("<u2"), "SCALAR", 34963)
    skin["targets"] = [{"POSITION": new.shape(moves[n])} for n in faces.SHAPES]
    doc["meshes"][0].update(weights=[0] * len(faces.SHAPES), extras={"targetNames": list(faces.SHAPES)})

    head = next(i for i, n in enumerate(doc["nodes"]) if n.get("name") == "J_Bip_C_Head")
    at = -np.array(values(old, blob, old["skins"][0]["inverseBindMatrices"])[bones.index("C_Head")])[12:15]
    parts = []
    for name, points, tri, colour in (("Mouth", hollow, hollow_faces, (.035, .006, .008, 1)), ("Teeth", teeth, tooth_faces, (.62, .56, .47, 1))):
        doc["materials"].append({"name": name, "doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": list(colour), "metallicFactor": 0, "roughnessFactor": .7}})
        parts.append({"attributes": {"POSITION": new.numbers(points - at, "VEC3", 34962), "NORMAL": new.numbers([(0, 0, 1)] * len(points), "VEC3", 34962)},
                      "indices": new.raw(np.array(tri).reshape(-1).astype("<u2"), "SCALAR", 34963), "material": len(doc["materials"]) - 1})
    doc["meshes"].append({"name": "Mouth", "primitives": parts})
    doc["nodes"].append({"name": "Mouth", "mesh": len(doc["meshes"]) - 1})
    doc["nodes"][head].setdefault("children", []).append(len(doc["nodes"]) - 1)


def pack(god, quality, source, px, other_px):
    me, name, feel = GODS[god], god.replace("_", " ").title(), poses(god)
    carry, rest = me["item"], feel["NEUTRAL"]
    doc, blob = read_glb(OUT / f"god_{god}{source}.glb")
    item, item_blob = read_glb(OUT / f"item_{god}_{carry['file']}{source}.glb")
    face, reach = front_of_face(doc, blob), girth(doc, blob)
    pictures = [shrink(piece(doc, blob, i["bufferView"]), px if k == 2 else other_px, LIFT if k == 2 else 1) for k, i in enumerate(doc["images"])]
    pictures += [shrink(piece(item, item_blob, i["bufferView"]), ITEM_PX) for i in item["images"]]
    old, skin = json.loads(json.dumps(doc)), doc["meshes"][0]["primitives"][0]
    drop(doc, {skin["indices"], *skin["attributes"].values()})          # moving_face writes these anew
    used = {a["bufferView"] for a in doc["accessors"]}
    keep = [i for i in range(len(doc["bufferViews"])) if i in used]
    doc["bufferViews"] = [doc["bufferViews"][i] for i in keep]
    for a in doc["accessors"]:
        a["bufferView"] = keep.index(a["bufferView"])
    new = Pack(doc, blob)

    # the item: its mesh, material and pictures behind the body's own
    shift, mesh = len(doc["accessors"]), item["meshes"][0]
    if "twin" in carry:
        rows, faces = twin(item, item_blob, *carry["twin"])
        for p in mesh["primitives"]:
            p["attributes"] = {k: new.numbers(v, f"VEC{v.shape[1]}", 34962) for k, v in rows.items()}
            p["indices"] = len(doc["accessors"])
            doc["accessors"].append({"bufferView": new.view(faces.tobytes(), 34963), "componentType": 5125, "count": len(faces), "type": "SCALAR"})
            p["material"] = 1
    else:
        for a in item["accessors"]:
            doc["accessors"].append({**a, "bufferView": new.view(piece(item, item_blob, a["bufferView"]), item["bufferViews"][a["bufferView"]].get("target"))})
        for p in mesh["primitives"]:
            p["attributes"] = {k: v + shift for k, v in p["attributes"].items()}
            p["indices"] += shift
            p["material"] = 1
    material, textures = item["materials"][0], len(doc["textures"])
    for holder in (material["normalTexture"], material["occlusionTexture"], *material["pbrMetallicRoughness"].values()):
        holder["index"] += textures
    doc["textures"] += [{**t, "source": t["source"] + len(doc["images"])} for t in item["textures"]]
    doc["images"] = [{"name": n, "mimeType": "image/jpeg", "bufferView": new.view(b)} for n, b in
                     zip([f"{w} {k}" for w in (name, carry["name"]) for k in ("normal", "surface", "colour")], pictures)]
    doc["materials"][0]["name"], material["name"] = f"{name} skin and cloth", f"{carry['name']} metal"
    doc["materials"].append(material)
    doc["meshes"][0]["name"], mesh["name"] = name, carry["name"]
    doc["meshes"].append(mesh)
    moving_face(new, doc, old, blob, god, quality)

    root = doc["nodes"][doc["scenes"][0]["nodes"][0]]
    body = next(n for n in doc["nodes"] if "mesh" in n)
    body.update(name="guide-face-uv", extras={"frontUV": face})
    space = doc["accessors"][mesh["primitives"][0]["attributes"]["POSITION"]]
    tip = [round(a + f * (b - a), 3) for f, a, b in zip(carry.get("tip", (.5, .5, .5)), space["min"], space["max"])]
    held = {"name": carry["name"], "mesh": 1, "scale": list(carry.get("scale", (1, 1, 1))), "extras": {"item": carry["file"], "tip": tip}}
    if "stands" in carry:
        held["extras"]["stands"], holder = carry["stands"], root
    else:
        hand, place = in_hand(doc, carry, rest)
        held.update(place)
        holder = doc["nodes"][hand]
    doc["nodes"].append(held)
    holder.setdefault("children", []).append(len(doc["nodes"]) - 1)
    kind, hits, keys = WORK[god]
    free = "L" if carry.get("hand", "R") == "R" else "R"
    root.update(name=name, scale=[SIZE] * 3, extras={
        "scene_id": f"{god}-workshop-portrait", "pantheon_id": god, "pantheon_role": me["role"], "slot_id": f"slot:domain:{me['domain']}" if "domain" in me else f"slot:place:{me['place']}",
        "zoom_min": "Z2", "zoom_max": "Z3", "girth": reach, "work": {"hit": list(hits), "kind": kind}, "free": free,
        "quality": quality, "interaction_zone": "workshop_portrait", "mock_mode": "presentational", "camera_anchor": [.5, .35], "subject_pivot": [.5, .5],
        "ui_left_safe": [0, 0, 1 / 12, 1], "ui_right_safe": [11 / 12, 0, 1 / 12, 1], "base16_palette_seed": me["seed"],
        "crops": {"micro": {"width": 24, "height": 24, "targetY": 1.93, "orthographicHeight": 4.2}, "watch": {"width": 20, "height": 12, "targetY": 2.9, "orthographicHeight": 2.2}},
        "beat_enter": 0, "beat_peak": 420, "beat_hold": 600, "beat_exit": 750, "visemes": ["rest"]})   # the mouth moves with expressions; nothing speaks yet
    for clip, goal in feel.items():
        new.clip(clip, *feeling(rest, goal), face=look(clip))
    new.clip("BREATHE", *breathing("tail" in me), face=blinking())
    holds = carry.get("hand", "R")
    new.clip("WALK", *(planted(doc, rest, holds) if me.get("planted") else walking(rest, holds, me.get("legs", 1), "tail" in me)))
    legs = 0 if "tail" in me else me.get("legs", 1)
    times, rows, dips, face, own = act(rest, keys, hits, legs)
    moves = {}
    if "stands" in carry:                                # pack.mjs puts it in the fist; only its turning and size are the clip's
        moves["rotation"] = [turn(*o[:3]) for o in own]
    else:
        put = [in_hand(doc, carry, row if carry.get("level") else rest, o[:3], o[3:6], o[6:])[1] for row, o in zip(rows, own)]
        moves = {path: [p[path] for p in put] for path in ("translation", "rotation")}
    if np.ptp(own[:, 6:]):
        moves["scale"] = own[:, 6:] * held["scale"]
    new.clip("WORK", times, rows, dips, face, moves)
    for clip, keys in HAND_OVER.items():
        keys = [(t, arm, None, more) if free == "L" else (t, None, arm, mirrored(more)) for t, arm, more in keys]
        times, rows, dips, face, _ = act(rest, keys, (), legs)
        new.clip(clip, times, rows, dips, face)
    doc["asset"] = {"version": "2.0", "generator": "hexGenieOS pack_home.py"}
    return new.bytes()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true", help="fail unless the packs on disk are exactly what this script makes")
    a = p.parse_args()
    path = ROOM / "pack-lock.json"
    lock = json.loads(path.read_text("utf8"))
    script = Path(__file__).read_bytes().replace(b"\r\n", b"\n")
    lock["source"] = {"file": "../../../../pipelines/pantheon_3d/pack_home.py", "sha256": hashlib.sha256(script).hexdigest()}
    made, lock["packs"] = {}, {}
    jobs = [(g, q) for g in GODS for q in QUALITY]
    with ProcessPoolExecutor(6) as pool:
        done = list(pool.map(pack, *zip(*[(g, quality, *rest) for g, (quality, _, *rest) in jobs])))
    for (god, (quality, ending, _, px, _)), data in zip(jobs, done):
        file = f"{god}{ending}.glb"
        made[ROOM / file] = data
        assert len(data) <= 4 * 1024 * 1024, f"{file} is {len(data)} bytes; the room accepts 4 MiB"
        lock["packs"][file] = {"god": god, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "quality": quality, "texturePixels": px}
        print(file, len(data), lock["packs"][file]["sha256"])
    made[path] = (json.dumps(lock, indent=2) + "\n").encode()
    for file, data in made.items():
        if a.check:
            if file.read_bytes().replace(b"\r\n", b"\n") != data.replace(b"\r\n", b"\n"):
                sys.exit(f"{file.name} differs: run pack_home.py")
        else:
            file.write_bytes(data)


if __name__ == "__main__":
    main()
