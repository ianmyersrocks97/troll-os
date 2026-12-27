"""Windows fallback rehearsal, never opens a real recording. Make an interrupted file from generated data."""
import json,subprocess,tempfile,hashlib,time
from pathlib import Path
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def ff(*args):
    return subprocess.run(['ffmpeg','-v','error','-nostdin','-n','-filter_threads','1',*args],stdin=subprocess.DEVNULL,
                           capture_output=True,check=True,text=True,timeout=180)
def inspect(path):
    d=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_entries','stream=codec_name,nb_read_frames,sample_rate:format=duration','-of','json',path],timeout=120))
    ff('-xerror','-i',path,'-map','0:v','-map','0:a','-f','null','-')
    d['sha256']=digest(path)
    d['bytes']=path.stat().st_size
    return d
time0=time.time()
evidence={'start_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'trial':'Generated Windows FFmpeg file. Truncated COPIED data at 77 percent.'}
with tempfile.TemporaryDirectory(prefix="hx-recovery-") as tmp:
    root=Path(tmp)
    src,broken,salvage,cut=[root/f for f in ['fixture.mkv','partial.mkv','recovered.mkv','cut.mp4']]
    ff('-f','lavfi','-i','testsrc2=size=1280x720:rate=30:duration=12',
       '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=12',
       '-f','lavfi','-i','sine=frequency=880:sample_rate=48000:duration=12',
       '-map','0:v','-map','1:a','-map','2:a','-c:v','libx264','-preset','ultrafast','-g','30',
       '-threads','2','-crf','23','-c:a','aac','-b:a','128k','-cluster_time_limit','1000',src)
    evidence['original']=inspect(src)
    broken.write_bytes(src.read_bytes()[:src.stat().st_size*77//100])
    original_broken=digest(broken)
    r=ff('-i',broken,'-map','0:v:0','-map','0:a?','-c','copy',salvage)
    evidence['remux_warnings']=r.stderr.replace(str(root),'<temp>')[:350]
    evidence['recovered']=inspect(salvage)
    ff('-ss','00:00:02','-i',salvage,'-t','4','-map','0:v:0','-map','0:a:0',
        '-c:v','libx264','-threads','2','-crf','18','-preset','medium','-pix_fmt','yuv420p','-c:a','aac',
        '-b:a','256k','-ar','48000','-movflags','+faststart',cut)
    evidence['trimmed_program_only']=inspect(cut)
    evidence['originals_untouched']=digest(src)==evidence['original']['sha256'] and original_broken==digest(broken)
    keep=evidence['recovered']['streams']
    trimmed=evidence['trimmed_program_only']['streams']
    evidence['pass']=(evidence['originals_untouched'] and [s['codec_name'] for s in keep]==['h264','aac','aac']
            and 180<int(keep[0]['nb_read_frames'])<360 and len(trimmed)==2 and trimmed[1]['codec_name']=='aac'
            and abs(int(trimmed[0]['nb_read_frames'])-120)<=1)
evidence['wall_seconds']=round(time.time()-time0,2)
print(json.dumps(evidence,indent=2))
raise SystemExit(0 if evidence['pass'] else 1)
