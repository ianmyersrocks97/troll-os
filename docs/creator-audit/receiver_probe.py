"""Quick synthetic check of the same concurrent recorder, including a deliberate receiver loss."""
import json, pathlib, sys, tempfile, time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import watch_trial as trial
def need(ok,why):
    if not ok:
        raise ValueError(why)


def main():
    scratch=trial.recording_folder()
    records=[]
    def record(**row):
        records.append(row)
    trial.log=record
    drills=[]
    for fault in [False,True]:
        records.clear()
        with tempfile.TemporaryDirectory(prefix='private-recorder-',dir=scratch) as t:
            state=trial.capture(pathlib.Path(t))
            p,rx=state[1:3]
            try:
                deadline=time.monotonic()+40
                while time.monotonic()<deadline and p.poll() is None and rx.poll() is None:
                    if any(r.get('event')=='received' and r['frame']>=96 for r in records):
                        break
                    time.sleep(.2)
                need(p.poll() is None and rx.poll() is None,'missing live receiver')
                if fault:
                    rx.terminate()
                    rx.wait(timeout=10)
                    at=trial.host_probe.utc()
                else:
                    at=None
                time.sleep(4)
            finally:
                trial.finish(state)
            file=next(r for r in records if r['event']=='recording_ended')
            receiver=next(r for r in records if r['event']=='receiver_ended')
            arrivals=[r['frame'] for r in records if r['event']=='received']
            published=[r['frame'] for r in records if r['event']=='frame']
            frames=int(file['streams']['streams'][0]['nb_read_frames'])
            dur=float(file['streams']['format']['duration'])
            need(frames==published[-1] and abs(frames-30*dur)<4 and arrivals and file['decode_rc']==0 and file['ffmpeg_rc']==0, 'recording mismatch')
            if fault:
                need(receiver['rc']!=0 and frames>arrivals[-1]+60,'recording did not continue')
            else:
                need(receiver['rc']==0 and arrivals[-1]==frames,'local receiver mismatch')
            drills.append(dict(drop_receiver=fault,receiver_loss_utc=at,start=records[0],end=file,receiver=receiver,
                          received=arrivals,encoded=published,pass_check=True))
    print(json.dumps(dict(mode='Two FFmpeg processes, private anonymous pipe, synthetic AV, no network or OBS',tests=drills),indent=2))


if __name__=="__main__":
    main()
