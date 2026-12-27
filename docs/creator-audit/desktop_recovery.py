"""Extra guest drill. Require the isolated proof overlay, a loaded page and a latched STOP."""
from pathlib import Path
import os
import runpy
import sys
import time
import traceback
from types import SimpleNamespace


def require(condition, label):
    if not condition:
        raise RuntimeError(label)


def loaded(row):
    state=row["status"]
    return (row["uds"] is True and row["coordinator"]=="active" and row["sway"]=="active"
            and row["windows"]>0 and len(row["kiosk"])==1
            and row["desktop"]["WebKitWebProcess"]==1
            and state.get("live") is True and state.get("loaded") is True
            and state.get("failure") is False and state.get("fallback") is False)


def exercise(g):
    require(g.safe_trial(),"guard")
    # Use only the installed proof client's read-only snapshot method.
    call=runpy.run_path(str(g.LIB/"test/focus6_proof.py"))["journeys_call"]
    marker=Path("/var/lib/hexgenie/STOP")
    def stopped():
        row=call("GET","/api/snapshot") or {}
        return row.get("control_state",{}).get("stop_latched")
    def observe(tag):
        row=g.snapshot()
        g.emit(tag,**row,marker=marker.is_file(),latched=stopped(),loaded_ok=loaded(row))
        return row
    def sway_action(name):
        require(g.safe_trial() and name in ("hardware-stop.sh","kiosk-reload.sh"),"guard")
        rc,_=g.command("swaymsg","-s","/run/hexgenie/sway-ipc.sock","exec",str(g.LIB/name))
        require(rc==0,"sway action")
    def full():
        return loaded(g.snapshot())
    def restart(unit,tag):
        require(g.safe_trial() and unit in (g.SWAY,g.COORD),"guard")
        require(marker.is_file() and stopped() is True,"verify STOP before restart")
        old=g.service(unit,"MainPID")
        require(old.isdigit() and int(old)>1,"pre-restart identity")
        start=time.monotonic()
        rc,_=g.command("systemctl","restart",unit,timeout=120)
        require(rc==0 and g.command("systemctl","is-active",unit)[0]==0,"restart")
        def recovered():
            return (g.service(unit,"MainPID") not in ("","0",old) and full() and stopped() is True
                    and marker.is_file())
        ok=g.wait_for(recovered,120)
        g.emit(tag+"_elapsed",seconds=round(time.monotonic()-start,3),old_pid=old,ready=ok)
        row=observe(tag)
        require(ok and loaded(row) and marker.is_file() and stopped() is True,"recovery")
        return row
    require(g.wait_for(full,120),"initial")
    start=observe("healthy")
    require(not marker.exists() and stopped() is False,"initial STOP")
    # This is the deployed Sway exec handler. There is no key injection or STOP reset.
    sway_action("hardware-stop.sh")
    require(g.wait_for(lambda: marker.is_file() and stopped() is True,30),"latch")
    before=observe("latched")
    require(loaded(before) and before["kiosk"]==start["kiosk"],"ready before fault")
    require(g.exit_app(before["kiosk"][0],False),"kiosk identity")
    time.sleep(15)
    dead=observe("after_exit_15")
    if dead["windows"]==0 and not dead["kiosk"] and dead["sway"]=="active":
        sway_action("kiosk-reload.sh")
        time.sleep(45)
        observe("after_reload_request_45")
    else:
        g.emit("reload_request_skipped")
    # Recover the session and coordinator separately, preserving the existing marker.
    session=restart(g.SWAY,"session_restarted")
    require(session["kiosk"]!=start["kiosk"] and session["coordinator_pid"]==start["coordinator_pid"],
            "session isolation")
    controller=restart(g.COORD,"coordinator_restarted")
    require(controller["sway_pid"]==session["sway_pid"] and controller["kiosk"]==session["kiosk"],
            "coordinator isolation")
    # A successful reload of a live client must advance generation.
    old=controller["status"]["generation"]
    sway_action("kiosk-reload.sh")
    def new_generation():
        snap=g.snapshot()
        return loaded(snap) and snap["status"]["generation"]>old and snap["kiosk"]==controller["kiosk"]
    require(g.wait_for(new_generation,90),"live reload")
    observe("reloaded")
    time.sleep(20)
    last=observe("settled")
    require(loaded(last) and last["kiosk"]==controller["kiosk"] and marker.is_file()
            and stopped() is True,"settled")
    require(last["desktop"]["pipewire"]>0 and last["desktop"]["wireplumber"]>0,"sound processes")
    g.emit("finished")


if __name__=="__main__":
    root=Path("/run/credentials/hx-creator-audit.service")
    if (sys.platform!="linux" or os.geteuid()!=0 or os.environ.get("CREDENTIALS_DIRECTORY")!=str(root)
            or Path(__file__)!=root/"hx.recovery" or not (root/"hx.guest").is_file()):
        raise SystemExit("Guest proof required")
    g=SimpleNamespace(**runpy.run_path(str(root/"hx.guest")))
    if not g.safe_trial():
        raise SystemExit("Refusing non-proof environment")
    try:
        exercise(g)
    except Exception as exc:
        g.emit("lab_error",error=type(exc).__name__,line=traceback.extract_tb(exc.__traceback__)[-1].lineno)
    finally:
        if g.safe_trial():
            g.command("systemctl","--no-block","poweroff")
