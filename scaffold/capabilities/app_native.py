"""Fixed Python and Windows utilities. Run only in-memory HIVE templates in disposable directories."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile

from .app_base import application_pack, bundle, checksum, cli_source, config, contents, emit, scale_cases, spec
from .buildkit import build_native, isolated, native_source, offline_env
from .core import Blocked, confined
from .platform_base import canonical, report

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    201:(("make a command line utility","create a cli calculator"),"Portable Python scale-and-offset utility with help, input bounds and isolated known-answer tests."),
    202:(("create a desktop calculator","build a desktop gui"),"Python desktop calculator. Tests labels, keyboard controls and error recovery in a hidden window. Uses Debian 13 GTK with a private software display on Linux, or a Tk desktop elsewhere."),
    203:(("build a windows executable","package an exe"),"Windows Go SDK only. Compiles a fixed scale-and-offset utility and tests locally. No clean-VM or installer certification."),
    204:(("build a windows installer","make a reversible portable installer"),"Portable Python installer for a HIVE-built Windows utility, limited to a new sibling folder. Install and uninstall tested only in disposable scratch, no registry changes or machine-wide installation."),
    216:(("diagnose an app crash","repair a numeric input crash"),"Reproduce and repair the known invalid-integer crash in a HIVE calculator template using a structured, sanitized incident. No imported code execution or private logs."),
}
EXE_README="""HIVE Scale for Windows

Inspect main.go before use. Run only tools you built yourself from your own reviewed files.
Use utility.exe --value 17 to evaluate the formula. Choose an integer from -100000 to 100000.
The executable is unsigned. This archive does not install software or change the registry.
"""

INSTALL_README="""HIVE portable utility for Windows

Inspect the included source before use. Run only installers you built yourself from your own reviewed files.
Requires Windows and Python 3.11 or newer. No administrator rights or registry entries are needed.
Unpack this file and the installer together into your own writable directory.
Run python -I installer.pyz --install to create HiveScale beside the installer.
Run HiveScale\\utility.exe --value 17 to calculate a value.
Run python -I installer.pyz --uninstall to remove the original, unmodified utility.
The installer refuses existing folders and preserves changed or unexpected files.
"""

INSTALL_SOURCE='''"""Install only the accompanying HIVE utility into a new adjacent directory."""
import argparse
import hashlib
import json
from pathlib import Path
import stat
import sys
import zipfile


def ordinary(p):
    info = p.lstat()
    linked = stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    return not linked and (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1)


def deploy():
    parser = argparse.ArgumentParser(description="Install or remove your own HIVE Scale build.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--install", action="store_true")
    mode.add_argument("--uninstall", action="store_true")
    options = parser.parse_args()
    archive = Path(sys.argv[0]).resolve(strict=True)
    folder = archive.parent / "HiveScale"
    target = folder / "utility.exe"
    with zipfile.ZipFile(archive) as source:
        if source.getinfo("utility.exe").file_size > 8 * 1024 * 1024:
            parser.error("Unexpected utility size.")
        payload = source.read("utility.exe")
        record = json.loads(source.read("manifest.json"))
    if hashlib.sha256(payload).hexdigest() != record["sha256"]:
        parser.error("The bundled utility failed its integrity check.")
    if options.install:
        if folder.exists() or folder.is_symlink():
            parser.error("HiveScale must be a new directory.")
        folder.mkdir()
        if not ordinary(folder):
            parser.error("Expected a local directory.")
        with target.open("xb") as dest:
            dest.write(payload)
        print("installed")
    else:
        if not folder.exists() or not ordinary(folder) or list(folder.iterdir()) != [target] or not ordinary(target):
            parser.error("The application directory is missing or has changed.")
        if target.stat().st_size != len(payload) or target.read_bytes() != payload:
            parser.error("The utility changed. Nothing was removed.")
        target.unlink()
        folder.rmdir()
        print("removed")


if __name__ == "__main__":
    deploy()
'''


def gui_source(cfg):
    prelude=cli_source(cfg).split('if __name__')[0].replace("Run with --help for usage.","Desktop edition.")
    if sys.platform == 'linux':
        from .app_gtk import CONTROLS
        return prelude+CONTROLS
    return prelude+'''import json
import tkinter as tk
from tkinter import ttk


def app(smoke=False):
    root = tk.Tk()
    root.withdraw()
    root.title("HIVE Scale")
    root.minsize(360, 246)
    root.columnconfigure(0, weight=1)
    panel = ttk.Frame(root, padding=24)
    panel.grid(row=0, column=0, sticky="ew")
    panel.columnconfigure((0, 1), weight=1)
    ttk.Label(panel, text="HIVE Scale", font=("TkDefaultFont", 18, "bold")).grid(row=0, column=0, columnspan=2, sticky="w")
    label = ttk.Label(panel, text="Whole number", underline=0)
    label.grid(row=1, column=0, columnspan=2, pady=(16, 4), sticky="w")
    field = ttk.Entry(panel, takefocus=True)
    field.grid(row=2, column=0, columnspan=2, sticky="ew", ipady=5)
    message = tk.StringVar(value="Ready")

    def submit(event=None):
        try:
            message.set("Result  " + str(calculate(int(field.get()))))
        except ValueError:
            message.set("Enter an integer from -100000 to 100000.")
        field.focus_set()

    def reset(event=None):
        field.delete(0, "end")
        message.set("Ready")
        field.focus_set()

    apply = ttk.Button(panel, text="Calculate", command=submit, takefocus=True)
    clear = ttk.Button(panel, text="Reset", command=reset, takefocus=True)
    apply.grid(row=3, column=0, pady=14, padx=(0, 5), sticky="ew", ipady=5)
    clear.grid(row=3, column=1, pady=14, padx=(5, 0), sticky="ew", ipady=5)
    ttk.Label(panel, textvariable=message, wraplength=320).grid(row=4, column=0, columnspan=2, sticky="w")
    root.bind("<Return>", submit)
    root.bind("<Escape>", reset)
    root.bind("<Alt-w>", lambda event: field.focus_set())
    field.focus_set()
    if smoke:
        field.insert(0, "17")
        apply.invoke()
        result = message.get()
        clear.invoke()
        empty = field.get() == "" and message.get() == "Ready"
        field.insert(0, "bad")
        apply.invoke()
        invalid = message.get().startswith("Enter an integer")
        keyboard = all(bool(root.bind(key)) for key in ("<Return>", "<Escape>", "<Alt-w>"))
        labels = [item["text"] for item in (label, apply, clear)]
        print(json.dumps(dict(result=result, empty=empty, invalid=invalid, keyboard=keyboard, labels=labels)))
        root.destroy()
    else:
        root.deiconify()
        root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Desktop scale calculator.")
    parser.add_argument("--self-test", action="store_true")
    app(parser.parse_args().self_test)
'''


def _python(root,name,*args):
    return isolated([sys.executable,"-I","-B",name,*args],root,offline_env(root),timeout=20)


def check_cli(cfg,root):
    checked=[]
    with tempfile.TemporaryDirectory(dir=root,prefix=".scale-") as tmp:
        scratch=Path(tmp)
        (scratch/"scale.py").write_bytes(cli_source(cfg).encode())
        help_text=_python(scratch,"scale.py","--help")
        if help_text.returncode or b"--value" not in help_text.stdout:
            raise ValueError("The generated utility did not provide the expected help text.")
        for case in scale_cases(cfg):
            got=_python(scratch,"scale.py","--value",str(case["value"]))
            if got.returncode or got.stdout.strip()!=str(case["expected"]).encode():
                raise ValueError("The generated utility failed its known-answer test.")
            checked.append({"value":case["value"],"result":int(got.stdout)})
        if not _python(scratch,"scale.py","--value","100001").returncode:
            raise ValueError("The generated utility did not enforce its input limit.")
    return checked


def _desktop(cfg,root):
    program=gui_source(cfg)
    with tempfile.TemporaryDirectory(dir=root,prefix=".gui-") as tmp:
        scratch=Path(tmp)
        (scratch/"desktop.py").write_bytes(program.encode())
        if sys.platform == "linux":
            from .app_gtk import smoke
            proc=smoke(scratch)
        else:
            proc=_python(scratch,"desktop.py","--self-test")
        if proc.returncode:
            if b"tkinter" in proc.stderr or b"TclError" in proc.stderr or b"Tcl/Tk" in proc.stderr:
                raise Blocked("The current Python runtime needs an available Tk desktop session.")
            raise ValueError("The desktop calculator could not complete its hidden interaction test.")
        evidence=json.loads(proc.stdout)
    return report(root,{"smoke":evidence,"visible":False},emit(root,"desktop.py",program))


def _check_installer(raw,binary,root):
    with tempfile.TemporaryDirectory(dir=root,prefix=".installer-") as tmp:
        scratch=Path(tmp)
        package=scratch/"installer.pyz"
        package.write_bytes(raw)
        target=scratch/"HiveScale"/"utility.exe"
        if _python(scratch,package.name,"--install").returncode or target.read_bytes()!=binary:
            raise ValueError("The portable installer failed its isolated copy check.")
        if not _python(scratch,package.name,"--install").returncode:
            raise ValueError("The portable installer accepted a duplicate install.")
        marker=target.parent/"unrelated.txt"
        marker.write_bytes(b"Keep")
        if not _python(scratch,package.name,"--uninstall").returncode or marker.read_bytes()!=b"Keep":
            raise ValueError("Uninstall did not preserve an unexpected file.")
        marker.unlink()
        if _python(scratch,package.name,"--uninstall").returncode or target.parent.exists() or package.read_bytes()!=raw:
            raise ValueError("Installation was not reversible.")
    return {"copy":True,"preserved_changes":True,"removed":True,"host_install":False}


def _windows(n,cfg,root):
    binary,program,smoke=build_native(cfg["multiplier"],cfg["offset"],root=root,windows=True)
    fields={"target":"windows","sha256":checksum(binary),"bytes":len(binary),"smoke_value":17,"smoke_result":smoke,
            "signature":False,"vm_tested":False}
    entries={"main.go":program,"utility.exe":binary}
    if n==203:
        return report(root,fields,emit(root,"windows.zip",bundle({**entries,"README.txt":EXE_README})))
    raw=bundle({**entries,"__main__.py":INSTALL_SOURCE,"manifest.json":canonical(fields)})
    evidence=_check_installer(raw,binary,root)
    return report(root,{**fields,"rehearsal":evidence},emit(root,"installer.pyz",raw),emit(root,"README.txt",INSTALL_README))


def _repair(data,root):
    import difflib
    if data.get("fixture") is not True or data.get("error")!="ValueError" or data.get("operation")!="read_integer":
        raise ValueError("Choose the supported invalid-number crash in the HIVE calculator template.")
    cfg=config(data)
    original='''def transform(raw):
    return int(raw) * (%d) + (%d)


if __name__ == "__main__":
    print(transform("not-a-number"))
'''%(cfg["multiplier"],cfg["offset"])
    updated=original.replace('    return int(raw)', '''    try:
        value = int(raw)
    except ValueError:
        return "Enter a whole number."
    return value''')
    with tempfile.TemporaryDirectory(dir=root,prefix=".crash-") as tmp:
        scratch=Path(tmp)
        path=scratch/"read_number.py"
        path.write_bytes(original.encode())
        failure=_python(scratch,path.name)
        if not failure.returncode or b"ValueError:" not in failure.stderr:
            raise ValueError("The selected crash did not reproduce.")
        path.write_bytes(updated.encode())
        fixed=_python(scratch,path.name)
        if fixed.returncode or fixed.stdout.strip()!=b"Enter a whole number.":
            raise ValueError("The recovery path failed.")
        path.write_bytes(updated.replace('"not-a-number"','"17"').encode())
        regression=_python(scratch,path.name)
        if regression.returncode or int(regression.stdout)!=17*cfg["multiplier"]+cfg["offset"]:
            raise ValueError("The fix changed valid integer input.")
    patch="".join(difflib.unified_diff(original.splitlines(True),updated.splitlines(True),"before.py","repaired.py"))
    return report(root,{"error":"ValueError","reproduced":True,"valid_result":int(regression.stdout),"fixed":True},
                  emit(root,"before.py",original),emit(root,"repaired.py",updated),emit(root,"repair.diff",patch))


def run(n,data,root):
    cfg=config(data)
    if n==201:
        return report(root,{"checks":check_cli(cfg,root),"flag":"--value","limit_tested":True},emit(root,"scale.py",cli_source(cfg)))
    if n==202:
        return _desktop(cfg,root)
    if n in (203,204):
        return _windows(n,cfg,root)
    if n==216:
        return _repair(data,root)
    raise ValueError("Unknown desktop application target.")


def example(n,root):
    return {**spec(),**({"fixture":True,"error":"ValueError","operation":"read_integer"} if n==216 else {})}


def verify(n,d,b,files,root):
    cfg=config(d)
    expected=17*cfg["multiplier"]+cfg["offset"]
    if n==201:
        return (files==["scale.py"] and confined(root,files[0]).read_bytes()==cli_source(cfg).encode()
                and b["flag"]=="--value" and b["limit_tested"] and b["checks"]==[{"value":x,"result":x*cfg["multiplier"]+cfg["offset"]}
                for x in (-17,0,17)])
    if n==202:
        return (files==["desktop.py"] and confined(root,files[0]).read_bytes()==gui_source(cfg).encode()
                and b=={"visible":False,"smoke":{"result":"Result  "+str(expected),"labels":["Whole number","Calculate","Reset"],
                                           "empty":True,"invalid":True,"keyboard":True}})
    if n in (203,204):
        names=["main.go","utility.exe"]+(["README.txt"] if n==203 else ["__main__.py","manifest.json"])
        entries=contents(root,files[0],names)
        program=entries["utility.exe"]
        if (not program.startswith(b"MZ") or len(program)!=b["bytes"] or checksum(program)!=b["sha256"]
                or entries["main.go"]!=native_source(cfg["multiplier"],cfg["offset"]).encode()
                or b["smoke_value"]!=17 or b["smoke_result"]!=expected or b["vm_tested"] or b["signature"]):
            return False
        if n==203:
            return files==["windows.zip"] and entries["README.txt"]==EXE_README.encode()
        return (files==["installer.pyz","README.txt"] and entries["__main__.py"]==INSTALL_SOURCE.encode() and
                confined(root,files[1]).read_bytes()==INSTALL_README.encode() and json.loads(entries["manifest.json"])==
                {k:v for k,v in b.items() if k!="rehearsal"} and
                b["rehearsal"]=={"copy":True,"preserved_changes":True,"removed":True,"host_install":False})
    if n==216:
        import difflib
        if files!=["before.py","repaired.py","repair.diff"]:
            return False
        before,fixed,patch=[confined(root,f).read_text(encoding="utf-8") for f in files]
        return (b=={"error":"ValueError","reproduced":True,"valid_result":expected,"fixed":True}
                and "except ValueError:" in fixed and "except ValueError:" not in before
                and patch=="".join(difflib.unified_diff(before.splitlines(True),fixed.splitlines(True),"before.py","repaired.py")))
    return False


TOOLS=application_pack(SPECS,run,example,verify)
