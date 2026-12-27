"""Small refusal tests for the four-input rehearsal. No devices, FFmpeg or recording."""
import array
import math
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from four_input import FREQ, check_bus, identify, need, score_layout, score_picture


def reject(fn,*args):
    try:
        fn(*args)
    except RuntimeError:
        return
    raise ValueError("A damaged test passed "+fn.__name__)


def signal(route):
    data=array.array("h",[int(sum(2500*math.sin(2*math.pi*FREQ[ord(c)-65]*n/48000)
                                  for c in route)) for n in range(4800)])
    if sys.byteorder!="little":
        data.byteswap()
    return data.tobytes()


if __name__=="__main__":
    full=["ABCD"]*60+["A-CD"]*30+["BACD"]*90
    clip=full[30:150]
    score_layout(full,False)
    score_layout(clip,True)
    reject(score_layout,clip[:-1],True)
    reject(score_layout,clip+clip[-1:],True)
    reject(score_layout,clip[1:]+clip[:1],True)
    reject(score_layout,clip[:32]+["ABCD"]+clip[33:],True)
    reject(score_layout,full,True)
    reject(identify,bytes(3))
    reject(score_picture,bytes(43200*119),True)
    mix=signal("DE")
    check_bus(mix*10,1,"DE")
    reject(check_bus,mix*9,1,"DE")
    reject(check_bus,mix*11,1,"DE")
    reject(check_bus,bytes(len(mix)*10),1,"DE")
    for wrong in ("ADE","BDE","CDE","D","E"):
        reject(check_bus,mix*2+signal(wrong)+mix*7,1,"DE")
    for i,c in enumerate("ABCDE"):
        check_bus(signal(c)*10,1,c)
        reject(check_bus,signal(c)*10,1,"BCDEA"[i])
    need(len(clip)==120,"Unexpected fixture")
    print("Synthetic controls passed. 7 picture and timing refusals, 13 audio refusals and 6 good audio paths.")
