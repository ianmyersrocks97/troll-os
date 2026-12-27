"""Confirm where a six-second synthetic camera clock ends on each CPU bench.

Do not apply this fixed sample count to other footage. Both sources here begin at PTS zero.
"""
import hashlib
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import timing_probe as fixture
from timing_probe import ff, lab, need

END = 6 * 48000


def exercise(folder, windows):
    src = folder/"clock.mp4"
    fixture.make(src)
    original = lab.sha(src)
    baseline = fixture.local_route(src,"Timed")
    exact = folder/"six-seconds.mov"
    ff("-xerror","-threads","2","-i",src,"-map","0:v:0","-map","0:a",
       "-c:v","dnxhd","-profile:v","dnxhr_hqx","-pix_fmt","yuv422p10le","-threads","2",
       "-fps_mode:v","passthrough","-timecode",fixture.TC,"-af",f"aresample=48000,atrim=end_sample={END}",
       "-c:a","pcm_s24le","-ar","48000","-map_metadata","-1","-map_chapters","-1",exact)
    before,after=(fixture.inspect(p,m) for p,m in ((baseline,"Timed"),(exact,"Exact")))
    for r in (before,after):
        need(r["frames"]==165 and r["timecodes"]==[fixture.TC] and r["timing_grid_preserved"]
             and r["rates"]==[48000,48000] and r["markers_within_2ms"], "Unexpected edit result")
    need(before["pts_list_sha256"]==after["pts_list_sha256"]
         and before["video_packets"]==after["video_packets"], "Timing correction changed picture")
    tails=[]
    for j in range(2):
        pcm, shortened=(lab.raw(p,"-map",f"0:a:{j}","-c:a","pcm_s24le","-f","s24le") for p in (baseline,exact))
        need(len(pcm)%3==0 and len(shortened)==END*3 and pcm[:len(shortened)]==shortened,
             "Unexpected duration or changed 24-bit audio prefix")
        tail=pcm[len(shortened):]
        peak=max((abs(int.from_bytes(tail[i:i+3],"little",signed=True))
                  for i in range(0,len(tail),3)),default=0)
        tails.append(dict(input_samples=len(pcm)//3,kept_samples=END,tail_samples=len(tail)//3,
                          tail_peak24=peak,prefix_matched=True,prefix_sha256=hashlib.sha256(shortened).hexdigest()))
    need(lab.sha(src)==original,"Changed source")
    return dict(routes=[before,after],tails=tails,source_sha256=original,
                tools={k:lab.sha(HERE/k) for k in ("timing_tail.py","timing_probe.py","four_input.py","media_probe.py","wsl_media.py")},
                scope="Generated six seconds only. Same compressed picture and complete 24-bit PCM prefix. No general trim rule.")


if __name__=="__main__":
    lab.main(exercise, __doc__)
